"""Exercise the actual Studio route and the assembled local database without a model."""

import logging
import wave
import numpy as np
from ndua import media
from pathlib import Path
import shutil
import tempfile
import threading
from unittest.mock import patch
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
import app


def verify():
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    root = Path(__file__).resolve().parents[1]
    output = root / '.local' / 'SegmentLibrary'
    output.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as tmp, patch.object(
        app, 'DATA', Path(tmp)
    ), sync_playwright() as pw:
        dst = app.DATA / 'demo'
        dst.mkdir()
        audio = Path(tmp) / 'example.wav'
        with wave.open(str(audio), 'wb') as wav:
            wav.setparams((1, 2, 16000, 0, 'NONE', 'NONE'))
            t = np.arange(160000) / 16000
            wav.writeframes((np.sin(880 * np.pi * t) * np.exp(-8 * (t % .5)) * 12000).astype('<i2').tobytes())
        media.ff('-i', audio, dst / 'track.mp3')
        app.initialize(dst, 'Segment study', media.analyze(dst))
        lib = app.DATA / 'knowledge'
        (lib / 'segments').mkdir(parents=True)
        for name in ['catalog.json', 'community.json', 'segments/library.sqlite3']:
            shutil.copyfile(root / 'data/knowledge' / name, lib / name)
        shutil.copytree(
            root / 'data/knowledge/studies', lib / 'studies', ignore=shutil.ignore_patterns('loc_*')
        )
        server = make_server('127.0.0.1', 0, app.app, threaded=False)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={'width': 1500, 'height': 1000})
        page.set_default_timeout(11000)
        errors = []
        page.on('pageerror', lambda ex: errors.append(str(ex)))
        page.on(
            'response',
            lambda r: (
                errors.append(f'{r.url} {r.status}')
                if r.status >= 400 and 'knowledge' in r.url
                else None
            ),
        )
        try:
            page.goto(f'http://127.0.0.1:{server.server_port}/?id=demo')
            page.click('#knowledge')
            page.wait_for_selector('#kbEvents tr.hit')
            page.click('#kb [data-view=segments]')
            page.wait_for_selector('#sgDetail .sgTable tr.hit')
            page.click('#sgReset')
            page.select_option('#sgTag', '错位')
            page.wait_for_selector('#sgWeakLabel input')
            page.wait_for_selector('#sgList .kbEntry')
            original = page.locator('#sgPager strong').inner_text()
            page.check('#sgWeak')
            page.wait_for_function(
                "value => document.querySelector('#sgPager strong')?.innerText && document.querySelector('#sgPager strong').innerText !== value",
                arg=original,
            )
            page.click('#sgReset')
            assert not page.is_checked('#sgWeak')
            page.select_option('#sgDifficulty', 'expert')
            page.click('#sgGo')
            page.wait_for_selector('#sgList button:has-text("EXPERT")')
            page.select_option('#sgDifficulty', 'master')
            page.select_option('#sgTag', '一笔画')
            page.fill('#sgSearch', 'Garakuta Doll Play')
            page.click('#sgGo')
            page.wait_for_selector('#sgDetail h3:text("Garakuta Doll Play")')
            assert '一笔画' in page.inner_text('#sgDetail .kbReason')
            page.wait_for_selector('#sgDetail canvas.sgCurve')
            assert page.input_value('#sgDetail .kbBar input').startswith('B')
            page.click('#sgPin')
            page.wait_for_selector('#kbPins button')
            page.click('#sgReset')
            page.fill('#sgShape', '1V35')
            page.click('#sgGo')
            page.wait_for_selector('#sgDetail .kbReason:has-text("1V35")')
            page.select_option('#sgOrder', 'random')
            page.wait_for_selector('#sgDetail .sgTable tr.hit')
            before = page.inner_text('#sgList')
            page.click('#sgGo')
            page.wait_for_selector('#sgDetail .sgTable tr.hit')
            assert page.inner_text('#sgList') != before
            page.screenshot(path=output / 'search.png')
            page.click('#kb [data-view=guide]')
            page.wait_for_selector('#sgGuide article')
            assert page.locator('#sgGuide article').count() == 13
            page.screenshot(path=output / 'guide.png')
            page.locator('#sgGuide button.secondary').filter(has_text='→').first.click()
            page.wait_for_selector('#sgDetail .sgTable tr.hit')
            page.click('#sgReset')
            page.select_option('#sgOrder', 'relevance')
            page.select_option('#sgTag', '交互')
            page.select_option('#sgTag', '位移交互')
            page.wait_for_selector('#sgDetail .kbReason:has-text("位移交互")')
            page.click('#kb [data-view=catalog]')
            page.wait_for_selector('#kbEvents tr.hit')
            assert not errors, errors
            print('Studio verified: catalog, tags, study, geometry, pin, random, 13 forms, combos')
        except Exception:
            print('JS', errors, 'body', page.locator('body').inner_text()[-850:])
            page.screenshot(path=output / 'error.png')
            raise
        finally:
            browser.close()
            server.shutdown()
            server.server_close()


if __name__ == '__main__':
    verify()
