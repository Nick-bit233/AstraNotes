"""MiaCode 2.0.1 CLI adapter. All public times are in the song's clock."""

import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid

from . import chart, turns

EXE = Path(os.getenv('NDUA_MIACODE', chart.TOOLS / 'MiaCode_2.0.1_win_x64' / 'app' / 'MiaCode.exe'))
FPS, SIZE = 30, 640
VERSION = 1
gate = threading.Lock()
DIFFICULTIES = ('Easy', 'Basic', 'Advanced', 'Expert', 'Master', 'Re:Master', 'Original')


def available():
    return EXE.is_file() and all(shutil.which(cmd) for cmd in ('ffmpeg', 'ffprobe'))


def run(cmd, cwd, timeout=40):
    env = {
        k: v
        for k, v in os.environ.items()
        if not any(x in k.upper() for x in ('API_KEY', 'AUTH_TOKEN', 'PASSWORD', 'SECRET'))
    }
    env.update(MIACODE_LOG_DIR=str(cwd), MIACODE_DEBUG='0')
    proc = turns.run(
        cmd,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=timeout,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    if proc.returncode:
        reason = proc.stderr.decode('utf8', 'replace').strip()[-450:]
        raise ValueError(
            f'{Path(cmd[0]).name} 退出码 {proc.returncode}。{reason or "没有可用输出"}'
        )
    return proc.stdout


def validate(path, frames):
    # Fail closed if an update changes the lead-in, frame rate or output format.
    data = run(
        [
            'ffprobe',
            '-v',
            'error',
            '-show_entries',
            'stream=codec_name,codec_type,width,height,nb_frames,avg_frame_rate,duration',
            '-of',
            'json',
            path,
        ],
        path.parent,
    )
    streams = json.loads(data)['streams']
    video = next((s for s in streams if s['codec_type'] == 'video'), {})
    sound = next((s for s in streams if s['codec_type'] == 'audio'), {})
    if (
        video.get('codec_name') != 'h264'
        or video.get('avg_frame_rate') != f'{FPS}/1'
        or (video.get('width'), video.get('height')) != (SIZE, SIZE)
        or int(video.get('nb_frames', 0)) != frames
        or sound.get('codec_name') != 'aac'
        or abs(float(sound.get('duration', 0)) - frames / FPS) > 0.08
    ):
        raise ValueError('MiaCode 产物帧数、格式或音轨异常。已拒绝发布，请核对版本。')


def snippet(raw, state, anchor, slot=None):
    slot = slot or chart.LEVELS[state['difficulty']][0]
    text, first = chart.source(raw, slot, anchor)
    return chart.maidata(
        dict(state, simai=text, first=first, difficulty=DIFFICULTIES[slot - 1]), 600
    )


def media_key(folder):
    paths = [EXE] + [folder / n for n in ('track.mp3', 'pv.mp4', 'bg.jpg')]
    return [
        VERSION,
        FPS,
        SIZE,
        str(EXE),
        *[[p.stat().st_size, p.stat().st_mtime_ns] if p.is_file() else None for p in paths],
    ]


def read_record(folder):
    try:
        return json.loads((folder / 'index.json').read_text(encoding='utf8'))
    except (OSError, ValueError):
        return {}


def render_source(folder, work, text, slot, start, count):
    (work / 'maidata.txt').write_text(text, encoding='utf8')
    for name in ('track.mp3', 'bg.jpg', 'pv.mp4'):
        source = folder / name
        if source.is_file():
            # Work in isolation. No editor cache or config is created in the real project.
            shutil.copyfile(source, work / name)
    data = run(
        [
            str(EXE),
            '--export-video',
            '--chart',
            str(work / 'maidata.txt'),
            '--difficulty',
            str(slot),
            '--resolution',
            str(SIZE),
            '--fps',
            str(FPS),
            '--start',
            f'{start/FPS:.8f}',
            '--duration',
            f'{count/FPS:.8f}',
            '--output',
            str(work / 'source.mp4'),
        ],
        work,
        timeout=max(150, int(count / FPS) + 60),
    ).decode('utf8', 'replace')
    n = re.search(r'(?m)^noteCount=(\d+)', data)
    if not n or int(n[1]) < 1 or 'skinLoaded=1' not in data:
        raise ValueError('MiaCode 未加载音符或皮肤，未返回空白预览')
    lead = 2 * FPS if start == 0 else 3 * FPS // 2
    validate(work / 'source.mp4', count + lead)
    return dict(start=start, count=count, lead=lead, notes=int(n[1]))


def extract(folder, index, start, count):
    """Select by absolute frame index. The output timeline always starts at zero."""
    name = f'f{start}.png' if count == 1 else f'v{start}-{count}.mp4'
    out = folder / name
    if out.is_file() and out.stat().st_size > 0:
        return out, True
    offset = index['lead'] + start - index['start']
    tmp = folder / ('temp-' + uuid.uuid4().hex + '-' + name)
    if count == 1:
        try:
            import cv2
        except ImportError:
            run(
                [
                    'ffmpeg',
                    '-nostdin',
                    '-y',
                    '-v',
                    'error',
                    '-ss',
                    f'{offset/FPS:.9f}',
                    '-i',
                    folder / 'source.mp4',
                    '-frames:v',
                    '1',
                    tmp,
                ],
                folder,
            )
        else:
            cap = cv2.VideoCapture(str(folder / 'source.mp4'), cv2.CAP_FFMPEG)
            try:
                cap.set(cv2.CAP_PROP_POS_FRAMES, offset)
                ok, pixels = cap.read()
                if not ok or abs(cap.get(cv2.CAP_PROP_POS_FRAMES) - offset - 1) > 0.1:
                    raise ValueError('视频解码或帧定位失败')
                ok, buf = cv2.imencode('.png', pixels, [cv2.IMWRITE_PNG_COMPRESSION, 2])
                if not ok:
                    raise ValueError('帧编码失败')
                tmp.write_bytes(buf.tobytes())
            finally:
                cap.release()
    else:
        # Avoid stream copy: a key-frame seek would leak the frozen glyph or a previous beat.
        run(
            [
                'ffmpeg',
                '-nostdin',
                '-y',
                '-v',
                'error',
                '-i',
                folder / 'source.mp4',
                '-vf',
                f'trim=start_frame={offset}:end_frame={offset+count},setpts=PTS-STARTPTS',
                '-af',
                f'atrim=start={offset/FPS:.9f}:end={(offset+count)/FPS:.9f},asetpts=PTS-STARTPTS',
                '-c:v',
                'libx264',
                '-r',
                str(FPS),
                '-fps_mode',
                'cfr',
                '-bf',
                '0',
                '-preset',
                'veryfast',
                '-crf',
                '16',
                '-pix_fmt',
                'yuv420p',
                '-c:a',
                'aac',
                '-b:a',
                '192k',
                '-movflags',
                '+faststart',
                tmp,
            ],
            folder,
            timeout=90,
        )
        validate(tmp, count)
    if not tmp.exists() or not tmp.stat().st_size:
        raise ValueError('目标帧不存在')
    tmp.replace(out)
    return out, False


def preview(
    folder, meta, state, kind, at, seconds=4, raw='', anchor=0, *, prewarm=False, slot=None
):
    start_clock = time.perf_counter()
    if not available():
        raise ValueError('缺少 MiaCode 2.0.1、FFmpeg 或 FFprobe，参见设置')
    at = float(at)
    if kind not in ('frame', 'clip') or not 0 <= at < meta['duration']:
        raise ValueError('请指定曲内时间与 frame / clip')
    if not 0 < float(seconds) <= (600 if prewarm else 15):
        raise ValueError('每段视频需在 0 至 15 秒之间')
    folder = Path(folder).resolve()
    limit = math.ceil(meta['duration'] * FPS - 1e-6)
    start = min(limit - 1, math.floor(at * FPS + 0.5))
    count = 1 if kind == 'frame' else min(limit - start, max(2, round(float(seconds) * FPS)))
    if kind == 'clip' and count < 2:
        raise ValueError('曲尾不足两帧，请提前一些')
    slot = int(slot) if raw and slot else chart.LEVELS[state['difficulty']][0]
    if not 1 <= slot <= 7:
        raise ValueError('Simai 难度槽应在 1–7 之间')
    text = (
        snippet(raw, state, float(anchor), slot) if raw else chart.maidata(state, meta['duration'])
    )
    chart.safe(
        chart.body(state, meta['duration']) if not raw else chart.source(raw, slot, anchor)[0]
    )
    cache = folder / 'renders'
    cache.mkdir(exist_ok=True)
    if not gate.acquire(timeout=165):
        raise ValueError('渲染队列繁忙，请稍后重试')
    try:
        turns.check()
        key = media_key(folder)
        # In 2.0.1 a partial export advances the PV through the 1.5s frozen preroll.
        # Reuse only zero-origin footage with video; no shifts of the user's media.
        seek_from_zero = (folder / 'pv.mp4').is_file()
        for path in sorted(
            cache.glob('*/index.json'), key=lambda p: p.stat().st_mtime, reverse=True
        ):
            dest = path.parent
            idx = read_record(dest)
            if (
                (not seek_from_zero or idx.get('start') == 0)
                and idx.get('media') == key
                and idx.get('slot') == slot
                and idx.get('text') == text
                and idx['start'] <= start
                and idx['start'] + idx['count'] >= start + count
                and (dest / 'source.mp4').is_file()
                and (dest / 'source.mp4').stat().st_size == idx['bytes']
            ):
                reused = True
                break
        else:
            reused = False
            # Reuse a short window for neighbouring frame/clip queries. Never key solely on time.
            begin = 0 if seek_from_zero else max(0, start - 2 * FPS)
            length = min(limit - begin, max(8 * FPS, start + count - begin))
            dest = cache / uuid.uuid4().hex
            with tempfile.TemporaryDirectory(dir=cache) as tmp:
                work = Path(tmp)
                idx = render_source(folder, work, text, slot, begin, length)
                if media_key(folder) != key:
                    raise ValueError('渲染期间媒体发生变化，请重新请求')
                dest.mkdir()
                (work / 'source.mp4').replace(dest / 'source.mp4')
                idx.update(
                    media=key, slot=slot, text=text, bytes=(dest / 'source.mp4').stat().st_size
                )
                (dest / 'index.json').write_text(
                    json.dumps(idx, ensure_ascii=False), encoding='utf8'
                )
        out, hit = extract(dest, idx, start, count)
        return dict(
            kind=kind,
            requested=at,
            start=round(start / FPS, 6),
            duration=round(count / FPS, 6),
            frame=start,
            frames=count,
            fps=FPS,
            difficulty=DIFFICULTIES[slot - 1],
            notes=idx['notes'],
            source='snippet' if raw else 'project',
            renderer='MiaCode',
            cache='exact' if hit else 'window' if reused else 'cold',
            elapsed=round(time.perf_counter() - start_clock, 3),
            file=out.name,
            take=dest.name,
            url=f'/api/render/{folder.name}/{dest.name}/{out.name}',
        )
    finally:
        gate.release()


def main():
    parser = argparse.ArgumentParser(
        description='Render an AstraNotes project with MiaCode and return JSON'
    )
    parser.add_argument('project', type=Path)
    parser.add_argument('--at', type=float, required=True)
    parser.add_argument('--seconds', type=float)
    parser.add_argument('--simai', type=Path, help='UTF-8 maidata or Simai body')
    parser.add_argument('--first', type=float, default=0)
    parser.add_argument(
        '--difficulty', choices=DIFFICULTIES, help='Select difficulty for a supplied Simai file'
    )
    parser.add_argument('--prewarm', action='store_true')
    args = parser.parse_args()
    folder = args.project.resolve()
    record = json.loads((folder / 'project.json').read_text(encoding='utf8'))
    meta = json.loads((folder / 'analysis.json').read_text(encoding='utf8'))
    state = record['state']
    if args.difficulty and not args.simai:
        parser.error('--difficulty requires --simai')
    raw = args.simai.read_text(encoding='utf-8-sig') if args.simai else ''
    item = preview(
        folder,
        meta,
        state,
        'clip' if args.seconds is not None else 'frame',
        args.at,
        args.seconds if args.seconds is not None else 4,
        raw,
        args.first,
        prewarm=args.prewarm,
        slot=DIFFICULTIES.index(args.difficulty) + 1 if args.difficulty else None,
    )
    item.update(
        path=str(folder / 'renders' / item['take'] / item['file']), revision=record['revision']
    )
    print(json.dumps(item))


if __name__ == '__main__':
    main()
