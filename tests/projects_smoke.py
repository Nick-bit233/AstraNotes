"""Three entry points and selected-scope chat in a fresh temporary workspace."""
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from unittest.mock import patch
import wave

import numpy as np
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

import app
from ndua import storage, studio
from tests.test_studio_v1 import SCORE


def verify():
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    with TemporaryDirectory() as temp, sync_playwright() as pw, \
            patch.object(app, 'DATA', Path(temp)/'data'), \
            patch.object(app, 'EXPORT', Path(temp)/'exports'), \
            patch.object(studio.agent, 'settings', return_value=('http://localhost','test',None,True)), \
            patch.object(studio.conductor, 'require_tools'), patch.object(studio, 'launch') as launch, \
            patch.object(studio.agent, 'complete',return_value=dict(tool='answer',comment='已查看选区')) as llm:
        app.prepare()
        assert not list(app.DATA.iterdir())
        server = make_server('127.0.0.1', 0, app.app, threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        root = f'http://127.0.0.1:{server.server_port}/'
        track = Path(temp)/'Song.wav'
        with wave.open(str(track),'wb') as f:
            f.setparams((1,2,16000,0,'NONE','NONE'))
            t = np.arange(192000)/16000
            f.writeframes((np.sin(440*2*np.pi*t)*np.exp(-8*(t%.5))*12500).astype('<i2').tobytes())
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={'width':1366,'height':850})
        errors = []
        requests = []
        page.on('request',lambda r: requests.append(r.post_data_json) if r.url.endswith('/turn') else None)
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.set_default_timeout(60000)
        shots = Path('.local/studio-v1')
        shots.mkdir(exist_ok=True,parents=True)
        try:
            page.goto(root)
            page.wait_for_selector('#openProject[title="本机暂无工程"]:disabled')
            assert page.title() == 'AstraNotes · 制谱工作台'
            assert page.locator('button:visible').count()==3
            for selector in ('.homeBrand img', '.homeArt img'):
                assert page.locator(selector).evaluate('img => img.complete && img.naturalWidth > 0')
            page.screenshot(path=shots/'home.png')
            page.set_viewport_size(dict(width=390,height=800))
            assert page.evaluate('document.body.scrollWidth<=innerWidth')
            page.screenshot(path=shots/'mobile.png')
            page.set_viewport_size(dict(width=1366,height=850))
            page.click('#import')
            page.set_input_files('input[name=music]',track)
            page.click('#buttons .primary')
            page.wait_for_selector('#title:text("Song")')
            page.click('#homeLink')
            page.click('#fromChart')
            page.set_input_files('input[name=music]',track)
            page.fill('textarea[name=simai]','&title=Test Song\n&first=1\n&lv_5=12\n&inote_5='+SCORE)
            page.click('#buttons .primary')
            page.wait_for_selector('#title:text("Test Song")')
            source = app.DATA/page.url.split('id=')[1]
            before = storage.required(source/'project.json')
            assert before['state']['simai']==SCORE, repr(before['state']['simai'])
            page.click('#bar')
            page.select_option('#scopeMode','combo')
            assert page.input_value('#a')=='1'
            page.fill('#b','4')
            page.screenshot(path=shots/'combo.png')
            page.click('#buttons .primary')
            assert page.locator('#attachments button').count()==0
            page.click('#scope')
            assert page.input_value('#scopeMode')=='combo' and page.input_value('#b')=='4'
            page.click('#buttons .primary')
            assert 'C1–C4' in page.inner_text('#attachments')
            page.select_option('#engine','llm')
            page.fill('#message','检查所选音符')
            page.click('#send')
            page.wait_for_selector('article p:text("已查看选区")')
            assert llm.call_args.args[1]['selection']['notes'][-1][-1]=='4'
            assert 'at' not in requests[-1] and 'cursor' not in llm.call_args.args[1]
            assert page.locator('#attachments button').count()==0
            page.screenshot(path=shots/'studio.png')
            page.click('#scope')
            page.select_option('#scopeMode','beat')
            page.fill('#a','B2:1.5')
            page.fill('#b','B2:2')
            page.click('#buttons .primary')
            assert 'B2:1.5' in page.inner_text('#bar')
            page.click('#sources')
            assert page.input_value('#toolA')=='B2:1.5'
            # A short selection only limits an explicit range audition.
            page.locator('#listenBox audio').evaluate('a => a.play()')
            page.wait_for_function("""() => {
                const a = document.querySelector('#listenBox audio')
                return !a.paused && a.currentTime > 4.25
            }""",timeout=3000)
            page.click('#close')
            page.fill('#message','再看这一拍')
            page.click('#send')
            page.wait_for_selector('article p:text("已查看选区") >> nth=1')
            assert llm.call_args.args[1]['history'][-1]['selection']['end']=='C4'
            assert requests[-1]['selection']==['B2:1.5','B2:2']
            assert 'at' not in requests[-1]
            page.click('#pin')
            page.click('#scope')
            page.click('#buttons .primary')
            assert page.locator('#attachments button').count()==2
            page.locator('#attachments button').filter(has_text='范围').click()
            page.fill('#message','只看当前位置')
            page.click('#send')
            page.wait_for_selector('#send:enabled')
            assert requests[-1]['at']==3.5 and 'selection' not in requests[-1]
            assert llm.call_args.args[1]['cursor']=='B2:1.5'
            assert page.locator('#attachments button').count()==0

            # Navigation and tool selections must not silently attach to chat.
            page.click('#pin')
            page.locator('#attachments button').filter(has_text='位置').click()
            box = page.locator('#wave').bounding_box()
            page.mouse.move(box['x']+15, box['y']+10)
            page.mouse.down()
            page.mouse.move(box['x']+box['width']*.65,box['y']+10)
            page.mouse.up()
            page.fill('#message','从整体判断哪里需要改')
            page.press('#message','Enter')
            page.wait_for_selector('#send:enabled')
            assert not {'at','start','end','selection'} & requests[-1].keys()
            assert not {'at','cursor','selectedBars','selection'} & llm.call_args.args[1].keys()
            assert page.locator('.user small').last.inner_text()=='v1'
            page.click('#create')
            assert page.inner_text('#buttons .primary')=='创建副本并启动'
            assert page.is_checked('#audioShare') and page.is_checked('#imageShare')
            page.uncheck('#audioShare')
            page.select_option('#supervise','review')
            page.click('#buttons .primary')
            page.wait_for_selector('#title:text("草稿副本")')
            assert launch.call_args.args[1]['mode']=='review'
            assert not launch.call_args.args[1]['audio'] and launch.call_args.args[1]['images']
            assert storage.required(source/'project.json')==before
            assert len(studio.workspace(source)['events'])==4
            page.click('#homeLink')
            page.click('#openProject')
            page.locator('#openList .project').filter(has_text='Test Song').last.click()
            page.wait_for_selector('article p:text("已查看选区") >> nth=1')
            assert page.locator('.user small').last.inner_text()=='v1'

            # An editor update must not prevent any of the home actions from
            # being wired up. Simulate a missing module during navigation.
            blocked = []
            def block_editor(route):
                blocked.append(route.request.url)
                route.abort()
            page.route('**/direct.js',block_editor)
            page.click('#homeLink')
            page.wait_for_selector('#openProject:enabled',timeout=5000)
            assert not blocked and page.locator('#home button svg').count()==6
            page.click('#openProject')
            page.locator('#openList .project').filter(has_text='Test Song').last.click()
            page.wait_for_selector('#bootIssue.failed',timeout=5000)
            assert blocked and page.is_enabled('#openProject')
            page.unroute('**/direct.js',block_editor)
            page.get_by_role('link',name='重新加载').click()
            page.wait_for_selector('article p:text("已查看选区") >> nth=1',timeout=8000)

            # Only a successful, empty project list should look like a new install.
            page.route('**/api/setup',lambda route:route.fulfill(status=503,json={'error':'unavailable'}),times=1)
            page.click('#homeLink')
            page.wait_for_selector('#bootIssue.failed',timeout=5000)
            assert '工程列表' in page.inner_text('#bootMessage')
            page.click('#import')
            page.wait_for_selector('input[name=music]')
            page.click('#close')
            page.get_by_role('link',name='重新加载').click()
            page.wait_for_selector('#openProject:enabled',timeout=5000)
            assert not page.is_visible('#bootIssue')
            # Recovery must also work without the entry script's JS handlers.
            page.route('**/studio.js',lambda route:route.abort(),times=1)
            page.reload()
            page.get_by_role('link',name='重新加载').click(timeout=10000)
            page.wait_for_selector('#openProject:enabled',timeout=5000)
            assert storage.required(source/'project.json')==before
            assert not errors, errors
            print('PASS: projects, chat, fork, reopen, home with editor offline, setup and module retries')
        except Exception:
            page.screenshot(path=shots/'error.png')
            print(errors,page.locator('body').inner_text()[-600:])
            raise
        finally:
            browser.close()
            server.shutdown()
            server.server_close()


if __name__ == '__main__':
    verify()
