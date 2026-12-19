"""Exercise the real workbench over loopback with an isolated project and fake model."""

import logging
from pathlib import Path
import tempfile
import threading
from unittest.mock import patch

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
import numpy as np

import app
from ndua import listening, media, storage, timbre
from tests.test_onsets import job


def run():
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    errors = []
    with tempfile.TemporaryDirectory() as tmp, patch.object(
        app, 'DATA', Path(tmp)
    ), sync_playwright() as pw:
        project = app.DATA / 'demo'
        project.mkdir()
        wav = app.DATA / 'audio.wav'
        t = np.arange(8 * 16000) / 16000
        timbre.write_audio(wav, 0.3 * np.sin(440 * 2 * np.pi * t) * np.exp(-5 * (t % 0.5)))
        media.ff('-i', wav, project / 'track.mp3')
        meta = media.analyze(project)
        meta.update(first=0, bpm=120, duration=8)
        storage.write(project / 'analysis.json', meta)
        app.initialize(project, '采音测试', meta)
        j = job(project)
        timbre.write_audio(
            listening.session_dir(project, j) / 'target.wav',
            0.4 * np.sin(330 * 2 * np.pi * t) * np.exp(-6 * (t % 0.5)),
        )
        listening.lock(project, j)
        # Opening an archived project must recover the same reference.
        (project / 'sampling-reference.json').unlink()
        j.update(status='stopped', stage='select')
        storage.write(project / 'goal.json', j)
        initial = storage.required(project / 'project.json')
        server = make_server('127.0.0.1', 0, app.app, threaded=True)
        # Join outstanding spectrum/FFmpeg requests before Windows removes the audio.
        server.daemon_threads = False
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={'width': 1440, 'height': 960})
        page.on('pageerror', lambda err: errors.append(str(err)))
        url = f'http://127.0.0.1:{server.server_port}'
        try:
            with patch(
                'ndua.agent.settings', return_value=('http://127.0.0.1', 'test-model', '', True)
            ), patch(
                'ndua.agent.complete',
                return_value=dict(rows=[[2, 16, 0, 4, 6]], summary='补齐弱起'),
            ) as model:
                page.goto(url + '/?id=demo')
                page.wait_for_selector('#onsets')
                page.wait_for_selector('#title:text("采音测试")')
                with page.expect_popup() as new:
                    page.click('#onsets')
                p = new.value
                p.on('pageerror', lambda err: errors.append(str(err)))
                p.set_default_timeout(45000)
                p.wait_for_selector('#ready:text("就绪")')
                p.wait_for_selector('#mode button:text("工程参考 8")')
                p.click('#play')
                p.wait_for_selector('#play:text("暂停")')
                p.click('#play')
                p.locator('#lanes canvas').first.click(position=dict(x=250, y=40))
                p.wait_for_selector('#mode button:text("工程参考 9")')
                p.wait_for_selector('#status:text("已存入工程")')
                p.reload()
                p.wait_for_selector('#mode button:text("工程参考 9")')
                p.fill('#lo', '2')
                p.fill('#hi', '2')
                p.fill('#ask', '补齐漏音')
                p.click('#suggest')
                p.wait_for_selector('#summary:text("补齐弱起")')
                assert model.call_args.args[1]['instruction'] == '补齐漏音'
                ref = project / 'sampling-reference.json'
                assert len(storage.required(ref)['work']['points']) == 9
                p.click('#accept')
                p.wait_for_selector('#status:text("已存入工程")')
                assert len(storage.required(ref)['work']['points']) == 10
                p.click('#undo')
                p.wait_for_selector('#status:text("已存入工程")')
                assert len(storage.required(ref)['work']['points']) == 9
                p.click('#redo')
                p.wait_for_selector('#status:text("已存入工程")')
                assert len(storage.required(ref)['work']['points']) == 10
                p.click('#source button:text("原混")')
                p.wait_for_selector('#ready:text("就绪")')
                with p.expect_download() as download:
                    p.click('#save')
                assert download.value.suggested_filename.endswith('.json')
                assert storage.required(project / 'project.json') == initial
                assert not errors, errors
                print('Browser check OK', p.title(), p.locator('#status').inner_text())
        except Exception:
            print('Page errors', errors)
            for current in page.context.pages:
                print(current.url, current.locator('body').inner_text()[:600])
            raise
        finally:
            browser.close()
            server.shutdown()
            thread.join()
            server.server_close()


if __name__ == '__main__':
    run()
