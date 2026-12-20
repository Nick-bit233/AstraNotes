"""Local integration test of HTTP model transport, human review, renderer and export."""

import json
import logging
import tempfile
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import numpy as np
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

import app
from ndua import chart, media, studio


def verify():
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    with tempfile.TemporaryDirectory() as scratch, sync_playwright() as pw:
        root = Path(scratch)
        old = app.DATA, app.EXPORT
        app.DATA = root / 'data'
        app.EXPORT = root / 'exports'
        app.EXPORT.mkdir()
        folder = app.DATA / 'demo'
        folder.mkdir(parents=True)
        track = root / 'test.wav'
        with wave.open(str(track), 'wb') as f:
            f.setnchannels(1)
            f.setframerate(16000)
            f.setsampwidth(2)
            t = np.arange(64000) / 16000
            f.writeframes(
                (np.sin(440 * 2 * np.pi * t) * np.exp(-8 * (t % 0.5)) * 16000).astype('<i2').tobytes()
            )
        media.ff('-i', track, folder / 'track.mp3')
        meta = media.analyze(folder)
        app.initialize(folder, 'Test', meta)
        server = make_server('127.0.0.1', 0, app.app, threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        calls = []
        conversations = []
        sample = '(120){4}1,2,7,8,\nE'

        class Model(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                req = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                message = req['messages'][1]['content']
                obj = json.loads(message[0]['text'] if isinstance(message, list) else message)
                if 'prompt' in obj:
                    conversations.append(obj)
                else:
                    calls.append((obj, message))
                if 'prompt' in obj:
                    action = dict(tool='rewrite', text=sample, comment='独立对话候选')
                elif len(calls) == 1:
                    action = dict(
                        action='understand', bpm=120, first=1, summary='source', observations='hear'
                    )
                elif len(calls) <= 3:
                    action = dict(
                        action='plan',
                        bpm=120,
                        level='12',
                        first=1,
                        summary='my plan',
                        segments=[dict(name='intro', start=1, end=3, intent='call')],
                    )
                elif len(calls) == 4:
                    action = dict(action='write', text=sample, summary='writer', inspect=[1, 1.5])
                elif len(calls) == 5:
                    action = dict(action='accept', summary='checked', satisfied=True)
                else:
                    action = dict(action='finish', summary='complete', level='12', satisfied=True)
                body = json.dumps(
                    {
                        'model': 'test',
                        'choices': [
                            {'message': {'content': json.dumps(action)}, 'finish_reason': 'stop'}
                        ],
                    }
                ).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        model = HTTPServer(('127.0.0.1', 0), Model)
        threading.Thread(target=model.serve_forever, daemon=True).start()
        browser = pw.chromium.launch()
        t = browser.new_page(viewport={'width': 1440, 'height': 900})
        errors = []
        t.on('pageerror', lambda e: errors.append(e.stack or str(e)))
        t.set_default_timeout(30000)
        try:
            t.goto(f'http://127.0.0.1:{server.server_port}/')
            t.click('#openProject')
            t.click('#content .project')
            t.click('#models')
            t.select_option('#connection', 'custom')
            t.fill('#base', f'http://127.0.0.1:{model.server_port}/v1')
            t.fill('#name', 'test')
            t.click('#buttons .primary')
            t.click('#create')
            t.select_option('#supervise', 'review')
            assert t.is_checked('#audioShare') and t.is_checked('#imageShare')
            t.click('#buttons .primary')
            t.wait_for_selector('#missionNote:text("审核与反馈")')
            pid = t.url.split('?id=')[1]
            dest = app.DATA / pid

            def checkpoint(phase, n):
                deadline = time.monotonic() + 100
                while time.monotonic() < deadline:
                    j = studio.read(dest / 'goal.json')
                    if j['status'] == 'paused':
                        raise AssertionError(j['error'])
                    if j['status'] == 'review' and j['checkpoint'] == phase and len(calls) == n:
                        break
                    t.wait_for_timeout(100)
                else:
                    raise AssertionError('missing review ' + phase)
                t.wait_for_selector('#missionNote:text("审核与反馈")')
                t.wait_for_selector(
                    f'#mission[data-actions="{n}"] #missionNote:enabled:text("审核与反馈")'
                )
                t.wait_for_timeout(100)

            def accept(feedback=''):
                t.click('#missionNote:text("审核与反馈")')
                if feedback:
                    t.select_option('#decision', 'revise', timeout=6000)
                    t.fill('#feedback', feedback)
                t.click('#buttons .primary')
                t.wait_for_selector('dialog', state='hidden')

            checkpoint('understand', 1)
            t.fill('#message', '按我指定的风格改写这个小节')
            t.click('#send')
            t.get_by_text('独立对话候选', exact=False).last.wait_for()
            t.get_by_text('另存为独立工程', exact=True).last.wait_for()
            assert len(conversations) == 1 and 'plan' not in conversations[0]
            assert conversations[0]['prompt'] == '按我指定的风格改写这个小节'
            assert not t.locator('dialog:visible').count()
            assert not studio.read(dest / 'goal.json')['feedback']
            assert not studio.read(dest / 'project.json')['state']['simai']
            accept()
            checkpoint('plan', 2)
            accept('user adjustment')
            checkpoint('plan', 3)
            assert calls[2][0]['feedback'][-1]['note'] == 'user adjustment'
            accept()
            checkpoint('review', 5)
            assert any(x.get('type') == 'image_url' for x in calls[4][1])
            assert any(x.get('type') == 'input_audio' for x in calls[4][1])
            accept()
            checkpoint('final', 6)
            accept()
            t.wait_for_selector('#mission .complete')
            assert studio.read(dest / 'project.json')['state']['simai'] == sample
            assert studio.read(dest / 'goal.json')['final']['satisfied'] is True
            t.click('#edit')
            assert t.input_value('#scoreText') == sample
            t.click('#close')
            t.click('#export')
            t.wait_for_selector('#zip', timeout=12000)
            result = next(app.EXPORT.glob('*/maidata.txt')).read_bytes().decode('utf8')
            assert result.endswith(sample)
            assert not errors, errors
            print(
                'PASS: real local tools, stage approvals, plan rejection/feedback, audio + visual review and exact export.'
            )
        except Exception:
            print(t.locator('body').inner_text()[-650:], errors, len(calls))
            t.screenshot(path='data/review-smoke-failure.png')
            raise
        finally:
            browser.close()
            server.shutdown()
            server.server_close()
            model.shutdown()
            model.server_close()
            app.DATA, app.EXPORT = old


if __name__ == '__main__':
    verify()
