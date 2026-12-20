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
from ndua import conductor, media, storage, studio, turns
from tests.test_conductor import READ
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
            p.wait_for_selector('#heading:text("生成全曲草稿")')
            assert p.inner_text('#modal strong') == '关闭软件窗口不会终止任务'
            assert p.is_checked('#audioShare') and p.is_checked('#imageShare')
            p.uncheck('#audioShare')
            p.uncheck('#imageShare')
            p.fill('#brief','临时目标')
            p.click('#buttons .primary')
            p.select_option('#connection','env')
            p.click('#buttons .primary')
            p.wait_for_selector('#brief')
            assert p.input_value('#brief') == '临时目标'
            assert not p.is_checked('#audioShare') and not p.is_checked('#imageShare')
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
            p.click('#pin')
            p.click('#scope')
            p.click('#buttons .primary')
            assert p.locator('#attachments button').count()==2
            p.fill('#message','等待测试')
            p.click('#send')
            p.wait_for_selector('#turnPhase:text("等待模型回复")')
            assert sent.is_set()
            assert {'cursor','at','selection','selectedBars'} <= llm.call_args.args[1].keys()
            p.reload()
            p.wait_for_selector('#turnPhase:text("等待模型回复")')
            p.screenshot(path=shots/'progress.png')
            p.click('#stopTurn')
            p.wait_for_selector('#send:enabled')
            assert p.input_value('#message') == '等待测试'
            assert p.locator('#attachments button').count()==2
            p.locator('#attachments button').first.click()
            p.locator('#attachments button').first.click()
            assert not studio.workspace(folder)['events']
            p.fill('#message','写一段')
            p.click('#send')
            pause.set()
            p.get_by_text('预览候选谱', exact=True).click()
            assert not {'at','cursor','selection','selectedBars'} & llm.call_args.args[1].keys()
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
            p.locator('.decision').get_by_text('应用候选谱').click()
            assert '当前版本 v1' in p.inner_text('#modal')
            p.click('#buttons button:not(.primary)')
            assert storage.required(folder/'project.json')['revision'] == 1
            p.locator('.decision').get_by_text('应用候选谱').click()
            p.click('#buttons .primary')
            p.wait_for_selector('#version:text("v2")')
            assert storage.required(folder/'project.json')['state']['simai'] == SCORE
            p.locator('.decision').get_by_text('撤销改稿').click()
            p.click('#buttons .primary')
            p.wait_for_selector('#version:text("v3")')
            assert not storage.required(folder/'project.json')['state']['simai']
            # Recover an orphaned draft in a fresh browser session, including
            # the original Codex model, without sending any external requests.
            draft=conductor.new_session('draft-model','auto','test',connection='codex')
            draft.update(revision=3)
            storage.write(folder/'goal.json',draft)
            def wait_for_cancel(role, context, config, *args, **kwargs):
                assert config[1]=='draft-model'
                deadline=time.monotonic()+15
                while time.monotonic()<deadline:
                    turns.check()
                    time.sleep(.025)
                raise AssertionError('model was not interrupted')
            llm.side_effect=wait_for_cancel
            with patch.object(conductor,'require_tools'), \
                    patch.object(conductor.perception, 'listen', return_value=({}, [], None)):
                p.evaluate('sessionStorage.clear()')
                p.reload()
                p.wait_for_selector('#mission .interrupted')
                p.click('#missionNote:text("继续创作")')
                assert 'draft-model' in p.inner_text('#resumeSummary')
                p.click('#buttons .primary')
                p.wait_for_selector('#mission .requestAge')
                p.click('#missionNote:text("暂停创作")')
                p.wait_for_selector('#mission .pausing')
                p.reload()
                p.click('#mission button:text("中断本次请求")')
                p.click('#buttons .primary')
                p.wait_for_selector('#mission .paused')
                assert storage.required(folder/'goal.json')['actions'][0]['failure']=='interrupted'
                p.reload()
                llm.side_effect=None
                llm.return_value=READ
                p.click('#missionNote:text("继续创作")')
                p.select_option('#mode','review')
                p.click('#buttons .primary')
                p.wait_for_selector('#mission .review')
                resumed=storage.required(folder/'goal.json')
                assert resumed['id']==draft['id'] and resumed['stage']=='plan'
                assert len(resumed['actions'])==2
            assert not errors, errors
            print('PASS: playback, chat, apply, undo, recover draft, pause, interrupt, resume after reload')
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
