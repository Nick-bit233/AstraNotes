"""Loopback-only AstraNotes editor API and local project storage."""

import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import shutil
import subprocess
import threading
from urllib.parse import urlsplit
import uuid
import webbrowser
import zipfile

from flask import Flask, abort, jsonify, request, send_file
from werkzeug.exceptions import HTTPException

from ndua import agent, chart, media, studio, storage
from ndua.storage import required as read

ROOT = Path(__file__).resolve().parent
DATA, EXPORT = ROOT / 'data', ROOT / 'exports'
app = Flask(__name__, static_folder=None)
app.config.update(MAX_CONTENT_LENGTH=1024**3, TRUSTED_HOSTS=['127.0.0.1', 'localhost'])
app.json.ensure_ascii = False
lock = threading.RLock()


def write(folder, state, revision):
    storage.write(folder / 'project.json', dict(state=state, revision=revision))


def initialize(folder, name, meta, imported=None):
    if imported:
        state = chart.clean(dict(imported, title=name or imported['title']), meta['duration'])
        write(folder, state, 1)
        return
    state = chart.clean(
        dict(
            title=name,
            artist='',
            bpm=meta['bpm'],
            first=meta['first'],
            difficulty='Master',
            simai='',
        ),
        meta['duration'],
    )
    write(folder, state, 1)


def prepare():
    DATA.mkdir(exist_ok=True)
    EXPORT.mkdir(exist_ok=True)


def project(pid):
    if not re.fullmatch('demo|[a-f0-9]{12}', pid) or not (DATA / pid / 'project.json').is_file():
        abort(404)
    return DATA / pid


@app.before_request
def local_only():
    if request.method != 'GET' and (
        request.headers.get('X-NDUA') != '1'
        or (request.origin and request.origin != request.host_url.rstrip('/'))
    ):
        abort(403)


@app.after_request
def response_headers(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'"
    )
    response.headers['Cache-Control'] = 'no-store'
    return response


@app.errorhandler(Exception)
def handle_error(e):
    if isinstance(e, HTTPException):
        return jsonify(error='文件合计不能超过 1 GiB' if e.code == 413 else e.description), e.code
    if isinstance(e, (ValueError, KeyError, TypeError, OverflowError)):
        return jsonify(error=str(e) if isinstance(e, ValueError) else '请求参数有误'), 400
    if isinstance(e, subprocess.TimeoutExpired):
        return jsonify(error='外部工具运行超时，未修改工程'), 408
    app.logger.exception('本地操作失败')
    return jsonify(error='处理失败，请检查终端日志、磁盘空间与工具路径'), 500


@app.get('/')
@app.get('/<asset>')
def index(asset='studio.html'):
    if asset in ('edit', 'index.html'):
        asset = 'studio.html'
    if asset not in (
        'render.js',
        'positions.js',
        'logo.svg',
        'astra.webp',
        'studio.html',
        'onsets.html',
        'onsets.js',
        'studio.css',
        'studio.js',
        'sketch.js',
        'sketch.css',
        'field.js',
        'timeline.js',
        'native.js',
        'direct.js',
        'practice.js',
        'knowledge.js',
        'segments.js',
        'knowledge.css',
        'direct.css',
    ):
        abort(404)
    return send_file(ROOT / 'web' / asset, etag=False)


@app.get('/api/setup')
def setup():
    base, model, _, ready = agent.settings()
    projects = []
    for file in sorted(DATA.glob('*/project.json'), key=lambda f: f.stat().st_mtime, reverse=True):
        if not re.fullmatch('demo|[a-f0-9]{12}', file.parent.name):
            continue
        doc = read(file)['state']
        goal = studio.read(file.parent / 'goal.json', {})
        draft = goal.get('status')
        if draft == 'running':
            if not studio.running(file.parent):
                draft = 'interrupted'
            elif (file.parent / 'pause.request').exists():
                draft = 'pausing'
        projects.append(
            dict(
                id=file.parent.name,
                title=doc['title'],
                origin=goal.get('model'),
                draft=draft,
                difficulty=doc.get('difficulty'),
                modified=file.stat().st_mtime,
                bga=(file.parent / 'bg.jpg').is_file(),
                level=doc.get('level') or doc.get('masterLevel'),
            )
        )
    return jsonify(
        projects=projects,
        model=model,
        provider=urlsplit(base).hostname,
        ready=ready,
        muri=chart.muri_available(),
        editor=chart.EDITOR.is_file(),
    )


@app.post('/api/import')
def create():
    music = request.files.get('music')
    if not music:
        raise ValueError('请选择音乐文件')
    score = request.files.get('chart')
    # Multipart textarea fields use CRLF on the wire. Uploaded files stay verbatim.
    raw = request.form.get('simai', '').replace('\r\n', '\n')
    if score and raw.strip():
        raise ValueError('请选择上传谱面或粘贴正文其中一种')
    if score:
        data = score.read(600001)
        if len(data) > 600000:
            raise ValueError('谱面文件不能超过 600 KB')
        try:
            raw = data.decode('utf-8-sig')
        except UnicodeDecodeError as exc:
            raise ValueError('请使用 UTF-8 编码的谱面文件') from exc
    imported = None
    if score or raw.strip() or request.form.get('mode') == 'chart':
        imported = chart.import_score(raw, request.form.get('slot'), request.form.get('first'),
                                      Path(music.filename).stem)
    folder = DATA / uuid.uuid4().hex[:12]
    folder.mkdir()
    try:
        media.convert(folder, music, request.files.get('bga'))
        meta = media.analyze(folder)
        name = request.form.get('title', '').strip()
        initialize(folder, name or (imported or {}).get('title') or Path(music.filename).stem,
                   meta, imported)
    except Exception:
        # This is a new, uncommitted import. Only remove files created by this request.
        for item in folder.iterdir():
            if item.is_file():
                item.unlink()
        folder.rmdir()
        raise
    return jsonify(id=folder.name)


@app.get('/api/project/<pid>')
def load_project(pid):
    folder = project(pid)
    return jsonify(**read(folder / 'project.json'), meta=read(folder / 'analysis.json'))


@app.get('/media/<pid>/<name>')
def serve_media(pid, name):
    if name not in ('track.mp3', 'pv.mp4', 'bg.jpg'):
        abort(404)
    path = project(pid) / name
    if not path.is_file():
        abort(404)
    return send_file(path, conditional=True, etag=False)


@app.post('/api/project/<pid>/<action>')
def operate(pid, action):
    folder = project(pid)
    meta = read(folder / 'analysis.json')
    req = request.get_json()
    state = chart.clean(req['state'], meta['duration'])
    if action == 'save':
        with lock:
            studio.assert_editable(folder, req)
            revision = read(folder / 'project.json')['revision']
            studio.archive_manual(folder)
            write(folder, state, revision + 1)
        return jsonify(revision=revision + 1)
    if action == 'check':
        result = chart.check(state, meta['duration'])
        studio.score_index(folder, meta, state).diagnostics(result.get('muri'))
        return jsonify(result)
    if action == 'export':
        studio.require_revision(folder, req)
        check = chart.check(state, meta['duration'])
        if check['errors']:
            raise ValueError('请先处理语法问题。' + ' / '.join(check['errors'][:3]))
        return jsonify(**export_project(folder, state, meta['duration']), check=check)
    if action == 'text':
        return jsonify(text=chart.maidata(state, meta['duration']))
    abort(404)


def export_project(folder, state, duration):
    uid = datetime.now().strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:6]
    out = EXPORT / uid
    out.mkdir()
    path = out / 'maidata.txt'
    path.write_bytes(chart.maidata(state, duration).encode('utf8'))
    with zipfile.ZipFile(EXPORT / (uid + '.zip'), 'x') as archive:
        archive.write(path, path.name)
        for name in ('track.mp3', 'bg.jpg', 'pv.mp4'):
            if (folder / name).is_file():
                shutil.copyfile(folder / name, out / name)
                archive.write(out / name, name)
    return dict(id=uid, path=str(path))


def exported(uid):
    if (
        not re.fullmatch(r'\d{8}-\d{6}-[a-f0-9]{6}', uid)
        or not (EXPORT / uid / 'maidata.txt').is_file()
    ):
        abort(404)
    return EXPORT / uid


@app.get('/api/download/<uid>')
def download(uid):
    return send_file(exported(uid).with_suffix('.zip'), as_attachment=True, etag=False)


@app.post('/api/open/<uid>/<target>')
def open_artifact(uid, target):
    out = exported(uid)
    if target == 'folder':
        subprocess.Popen(['explorer.exe', str(out)])
    elif target == 'editor' and chart.EDITOR.is_file():
        subprocess.Popen([str(chart.EDITOR), str(out / 'maidata.txt')], cwd=chart.EDITOR.parent)
    else:
        abort(404)
    return jsonify(ok=True)


studio.register(app, project, write, lock, lambda: DATA)


if __name__ == '__main__':
    args = argparse.ArgumentParser()
    args.add_argument('--port', type=int, default=8765)
    args.add_argument('--open', action='store_true')
    opts = args.parse_args()
    prepare()
    if opts.open:
        threading.Timer(1, webbrowser.open, args=[f'http://127.0.0.1:{opts.port}/']).start()
    app.run('127.0.0.1', opts.port, threaded=True, debug=False, use_reloader=False)
