"""Local UI smoke test with an isolated project and a copy of the public index."""

import logging
import tempfile
import threading
import shutil
import wave
from pathlib import Path
from unittest.mock import patch
import numpy as np
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
from ndua import media, storage, studio
import app


def verify():
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    base = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        old = app.DATA, app.EXPORT
        app.DATA = Path(tmp) / 'data'
        app.EXPORT = Path(tmp) / 'exports'
        folder = app.DATA / 'demo'
        folder.mkdir(parents=True)
        lib = app.DATA / 'knowledge'
        lib.mkdir()
        for f in ('catalog.json', 'community.json'):
            shutil.copyfile(base / 'data/knowledge' / f, lib / f)
        shutil.copytree(
            base / 'data/knowledge/studies', lib / 'studies', ignore=shutil.ignore_patterns('loc_*')
        )
        (lib/'segments').mkdir()
        shutil.copyfile(base/'data/knowledge/segments/library.sqlite3', lib/'segments/library.sqlite3')
        audio = Path(tmp) / 'song.wav'
        with wave.open(str(audio), 'wb') as wav:
            wav.setparams((1, 2, 16000, 0, 'NONE', 'NONE'))
            t = np.arange(160000) / 16000
            wav.writeframes(
                (np.sin(t * 440 * 2 * np.pi) * np.exp(-8 * (t % 0.5)) * 13500)
                .astype('int16')
                .tobytes()
            )
        media.ff('-i', audio, folder / 'track.mp3')
        meta = media.analyze(folder)
        app.initialize(folder, 'Study session', meta)
        server = make_server('127.0.0.1', 0, app.app, threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={'width': 1540, 'height': 1040})
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.set_default_timeout(15000)
        try:
            page.goto(f'http://127.0.0.1:{server.server_port}/?id=demo')
            page.wait_for_selector('#title:text("Study session")')
            page.click('#knowledge')
            page.wait_for_selector('#kbEvents tr.hit')
            page.click('[data-tag="一笔画"]')
            page.fill('#kbQuery', 'Garakuta Doll Play')
            page.click('#kbGo')
            page.wait_for_selector('#kbView h3:text("Garakuta Doll Play")')
            page.wait_for_selector('#kbEvents tr.hit')
            assert '独立星头' in page.locator('.kbReason').inner_text()
            assert (
                page.locator('#kbEvents tr.hit').first.locator('td').nth(1).inner_text()
                == '8-5[4:1]'
            )
            assert page.locator('canvas.kbTiming').count() == 1
            page.click('#kbPin')
            page.wait_for_selector('#kbPins button')
            page.screenshot(path=str(base / '.local/knowledge.png'))
            page.fill('#kbQuery', '')
            page.click('[data-tag="扫键"]')
            page.select_option('#kbSource', 'maj')
            page.wait_for_selector('#kbView a:text("Majdata Net")')
            page.wait_for_selector('#kbEvents tr.hit')
            assert '邻键' in page.locator('.kbReason').inner_text()
            page.screenshot(path=str(base / '.local/knowledge-maj.png'))
            page.click('#kbBring')
            page.set_input_files(
                '#kbFile',
                dict(
                    name='demo.txt',
                    mimeType='text/plain',
                    buffer=b'&title=Study demo\n&lv_5=13\n&first=0\n&inote_5=(180){16}7,8,1,2,\nE',
                ),
            )
            page.click('#kbView button.primary')
            page.wait_for_selector('#kbView h3:text("Study demo")')
            page.wait_for_selector('#kbEvents tr.hit')
            page.click('#close')
            page.route('**/api/codex/models', lambda route: route.fulfill(json={
                'models': [dict(id='vision-only', label='Vision', vision=True, audio=False)]
            }))
            page.click('#models')
            page.select_option('#connection', 'codex')
            page.wait_for_selector('#codexChoice:enabled')
            page.click('#buttons .primary')
            page.click('#create')
            assert page.is_disabled('#audioShare') and not page.is_checked('#audioShare')
            assert page.is_checked('#imageShare')
            page.click('#close')
            page.click('#models')
            page.select_option('#connection', 'custom')
            page.fill('#base', 'http://127.0.0.1:1/v1')
            page.fill('#name', 'local-test')
            page.click('#buttons .primary')
            page.click('#create')
            assert page.input_value('#knowledgeMode') == 'local'
            assert page.is_enabled('#audioShare') and page.is_checked('#audioShare')
            assert page.is_checked('#imageShare')
            with patch.object(studio, 'launch') as launch:
                with page.expect_response(lambda r: r.url.endswith('demo/start')) as resp:
                    page.click('#buttons .primary')
                assert resp.value.ok, resp.value.text()
                job = launch.call_args.args[1]
                assert job['knowledge'] == 'local'
                assert job['audio'] and job['images']
                assert len(job['studyPins']) == 1
            assert not errors, errors
            print('PASS: official, fan, local, pins, launch')
        except Exception:
            print(errors, page.locator('body').inner_text()[-850:])
            page.screenshot(path=str(base / '.local/k-failed.png'))
            raise
        finally:
            browser.close()
            server.shutdown()
            server.server_close()
            app.DATA, app.EXPORT = old


if __name__ == '__main__':
    verify()
