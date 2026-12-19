"""Playwright regression for full-song playback, onboarding and interruptible chat."""
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

import app
from ndua import media, storage, studio
from tests.test_studio_v1 import META

SCORE = '(120){4}1b/2x,3h[4:2],6,8-4[4:2],,C,3w7[4:2],,,,7,8,1,2,' + ','*22 + '1/4,E'


def verify():
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    pause = threading.Event()
    sent = threading.Event()
    errors, calls = [], []

    def reply(role, context, *args):
        if context['prompt'] == '等待测试':
            sent.set()
            pause.wait(25)
        return dict(tool='rewrite', text=SCORE, comment='候选完成')

    with TemporaryDirectory() as scratch, sync_playwright() as pw, \
            patch.object(app, 'DATA', Path(scratch)), \
            patch.object(studio.agent, 'settings', return_value=('http://localhost','test',None,True)), \
            patch.object(studio.agent, 'complete', side_effect=reply) as llm:
        folder = app.DATA / 'demo'
        folder.mkdir()
        media.ff('-f', 'lavfi', '-i', 'sine=frequency=440:duration=23', folder / 'track.mp3')
        meta = dict(META, duration=23, first=.5, bpm=120, waveform=[60]*512)
        storage.write(folder/'analysis.json', meta)
        app.initialize(folder, 'Playback', meta)
        server = make_server('127.0.0.1', 0, app.app, threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch()
        p = browser.new_page(viewport=dict(width=1400, height=900))
        p.add_init_script("""{
            const start=AudioBufferSourceNode.prototype.start
            window.hits=0
            AudioBufferSourceNode.prototype.start=function(...args){
                window.hits++
                return start.apply(this,args)
            }
        }""")
        p.set_default_timeout(12000)
        p.on('pageerror', lambda e: errors.append(str(e)))
        p.on('request', lambda r: calls.append(r.url.split('/')[-1]) if r.method == 'POST' else None)
        shots = Path('.local/studio-v1')
        shots.mkdir(exist_ok=True, parents=True)
        def wait_audio(target):
            deadline = time.monotonic()+5
            while p.locator('#audio').evaluate('a=>a.currentTime') < target:
                assert time.monotonic() < deadline, p.inner_text('#clock')
                p.wait_for_timeout(40)
        try:
            p.goto(f'http://127.0.0.1:{server.server_port}/?id=demo')
            p.wait_for_selector('#welcome')
            p.wait_for_selector('#sourceName:text("空谱")')
            p.screenshot(path=shots/'welcome.png')
            assert not p.locator('button:text("对话改谱")').count()
            p.click('#startDraft')
            p.wait_for_selector('#heading:text("创作完整草稿")')
            p.fill('#brief','临时目标')
            p.click('#buttons .primary')
            p.select_option('#connection','env')
            p.click('#buttons .primary')
            p.wait_for_selector('#brief')
            assert p.input_value('#brief') == '临时目标'
            p.click('#close')
            p.click('#dismissWelcome')
            p.reload()
            p.wait_for_selector('#live')
            assert p.is_hidden('#welcome')
            p.click('#play')
            wait_audio(1)
            p.click('#play')
            assert p.evaluate('window.hits') == 0
            assert not calls and not llm.called, calls
            p.fill('#message','等待测试')
            p.click('#send')
            p.wait_for_selector('#turnPhase:text("等待模型回复")')
            assert sent.is_set()
            p.reload()
            p.wait_for_selector('#turnPhase:text("等待模型回复")')
            p.screenshot(path=shots/'progress.png')
            p.click('#stopTurn')
            p.wait_for_selector('#send:enabled')
            assert p.input_value('#message') == '等待测试'
            assert not studio.workspace(folder)['events']
            p.fill('#message','写一段')
            p.click('#send')
            pause.set()
            p.get_by_text('预览候选谱', exact=True).click()
            p.wait_for_selector('#sourceName:text("全曲实时")')
            assert len(studio.workspace(folder)['events']) == 1
            assert len(list((folder/'proposals').glob('*.json'))) == 1
            assert int(p.locator('#stats b').last.inner_text()) > 10
            assert not storage.required(folder/'project.json')['state']['simai']
            initial = calls.copy()
            p.click('#codeMode')
            assert '3w7' in p.inner_text('#source')
            p.click('#renderMode')
            wave = p.locator('#wave').bounding_box()
            def seek(t):
                p.mouse.click(wave['x']+wave['width']*t/23, wave['y']+25)
            seek(0)
            p.click('#play')
            wait_audio(.85)
            p.click('#play')
            if p.is_visible('#sfx'):
                assert p.evaluate('window.hits') >= 1
                p.click('#sfx')
            hits = p.evaluate('window.hits')
            seek(2.84)
            p.screenshot(path=shots/'realtime.png')
            p.click('#play')
            wait_audio(3.5)
            p.click('#play')
            assert p.evaluate('window.hits') == hits
            seek(18.25)
            p.select_option('#speed','0.75')
            p.click('#play')
            wait_audio(18.7)
            p.click('#play')
            p.click('#restore')
            p.wait_for_selector('#sourceName:text("空谱")')
            p.get_by_text('预览候选谱', exact=True).click()
            p.wait_for_selector('#sourceName:text("全曲实时")')
            assert initial == calls and calls.count('timeline') == 1 and llm.call_count == 2, calls
            assert not (folder/'renders').exists()
            p.locator('.decision').get_by_text('应用改稿').click()
            p.click('#buttons button:not(.primary)')
            assert storage.required(folder/'project.json')['revision'] == 1
            p.locator('.decision').get_by_text('应用改稿').click()
            p.click('#buttons .primary')
            p.wait_for_selector('#version:text("v2")')
            assert storage.required(folder/'project.json')['state']['simai'] == SCORE
            p.locator('.decision').get_by_text('撤销改稿').click()
            p.click('#buttons .primary')
            p.wait_for_selector('#version:text("v3")')
            assert not storage.required(folder/'project.json')['state']['simai']
            assert not errors, errors
            print('PASS: blank, welcome, model selection, reload, stop, retry, full candidate, seek, cache, apply, undo')
        except Exception:
            print(errors, calls, p.locator('body').inner_text()[-500:])
            p.screenshot(path=shots/'interaction-error.png')
            raise
        finally:
            pause.set()
            browser.close()
            server.shutdown()
            server.server_close()


if __name__ == '__main__':
    verify()
