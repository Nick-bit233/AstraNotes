"""Draw on the real canvas and inspect Chat Completions requests on loopback."""
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from unittest.mock import patch

from PIL import Image
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

import app
from ndua import agent, media, storage, studio
from tests.test_studio_v1 import META


def verify():
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    errors, calls = [], []
    score = '(120){4}1,2,3,4,5,6,7,8,1,2,3,4,5,6,7,8,E'

    class Model(BaseHTTPRequestHandler):
        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            parts = request['messages'][1]['content']
            calls.append((json.loads(parts[0]['text']), [p['image_url']['url'] for p in parts[1:]]))
            # First return an extra note at B5:1, just beyond the requested end.
            result = (dict(tool='rewrite', text=score[:-1]+'5,E') if len(calls) == 1 else
                      dict(tool='search', query='test') if len(calls) == 2 else
                      dict(tool='rewrite', text=score, comment='已根据草图写好候选谱'))
            data = json.dumps(dict(choices=[dict(message=dict(content=json.dumps(result)))]))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(data.encode())

    with TemporaryDirectory() as tmp, sync_playwright() as pw, \
            ThreadingHTTPServer(('127.0.0.1', 0), Model) as model, \
            patch.object(app, 'DATA', Path(tmp)), \
            patch.object(agent, 'settings', return_value=(
                f'http://127.0.0.1:{model.server_port}/v1', 'sketch-test', None, True)):
        folder = app.DATA / 'demo'
        folder.mkdir()
        meta = dict(META, duration=25, first=.5, bpm=120, waveform=[60]*512)
        storage.write(folder/'analysis.json', meta)
        media.ff('-f', 'lavfi', '-i', 'sine=frequency=440:duration=25', folder/'track.mp3')
        app.initialize(folder, 'Sketch', meta)
        server = make_server('127.0.0.1', 0, app.app, threaded=True)
        for service in (server, model):
            threading.Thread(target=service.serve_forever, daemon=True).start()
        browser = pw.chromium.launch()
        p = browser.new_page(viewport=dict(width=1366, height=768))
        p.on('pageerror', lambda e: errors.append(str(e)))
        p.set_default_timeout(8000)
        shots = Path('.local/studio-v1')
        shots.mkdir(exist_ok=True, parents=True)

        def draw(points):
            r = p.locator('#skCanvas').bounding_box()
            for i, (x, y) in enumerate(points):
                p.mouse.move(r['x']+x*r['width'], r['y']+y*r['height'], steps=6 if i else 1)
                if not i:
                    p.mouse.down()
            p.mouse.up()

        try:
            p.goto(f'http://127.0.0.1:{server.server_port}/?id=demo')
            p.click('#sketch')
            assert p.inner_text('#skRange') == 'B1:1 → B2:1'
            p.click('#buttons .primary')
            assert '笔迹' in p.inner_text('#error')
            draw([(.335,.105), (.34,.28), (.46,.46), (.69,.55), (.895,.66)])
            draw([(.843,.57), (.895,.66), (.79,.685)])
            p.click('#skColors button:nth-child(2)')
            p.select_option('#skWidth', '18')
            for x, y in [(.1,.66), (.225,.77), (.335,.895)]:
                draw([(x,y)])
            p.keyboard.press('Control+z')
            assert p.is_enabled('#skRedo')
            p.click('#skRedo')
            p.fill('#skNote','蓝线是右手滑动轨迹，粉点是左手跟鼓点。')
            p.click('#skAdd')
            assert p.input_value('#skBar') == '2'
            p.click('#skSpan button[value="0.5"]')
            draw([(.15,.5),(.78,.21)])
            p.click('#skAdd')
            assert p.inner_text('#skRange') == 'B2:3 → B3:1'
            draw([(.5,.5)])
            p.click('#skClear')
            assert p.is_disabled('#skClear')
            p.click('#skUndo')
            p.click('#skAdd')
            p.click('#skSpan button[value="2"]')
            assert p.inner_text('#skRange') == 'B3:1 → B5:1'
            draw([(.34,.895),(.105,.66),(.105,.34),(.34,.105)])
            p.fill('#skNote','顺时针')
            p.locator('#skThumbs button').first.click()
            assert '蓝线' in p.input_value('#skNote')
            p.wait_for_function("document.querySelector('#skSpan [aria-pressed=true]').value === '1'")
            p.wait_for_timeout(170)  # Finish the active tab color transition for the screenshot.
            p.screenshot(path=shots/'sketch.png')
            p.click('#buttons .primary')
            p.click('#attachments .skDetach')
            assert not p.locator('#attachments button').count()
            p.reload()
            p.click('#sketch')
            assert p.locator('#skThumbs button').count() == 4
            p.locator('#skThumbs button').last.click()
            p.click('#skSpan button[value="1"]')
            for _ in range(6):
                p.click('#skAdd')
                draw([(.5,.5)])
            assert p.is_disabled('#skAdd')
            for _ in range(6):
                p.click('#skRemove')
            p.click('#skSpan button[value="2"]')
            p.click('#buttons .primary')
            assert not calls
            p.select_option('#engine','llm')
            p.screenshot(path=shots/'sketch-attach.png')
            p.click('#send')
            p.wait_for_selector('.warning:text("范围外")')
            assert p.is_visible('#attachments .skDetach')
            assert not p.locator('.decision').count()
            p.click('#send')
            p.wait_for_selector('.decision')
            assert len(calls) == 3
            ctx, images = calls[0]
            assert not ctx['renderVision'] and len(images) == len(set(images)) == 4
            assert images == calls[1][1] == calls[2][1] and calls[2][0]['toolResults'][0]['tool'] == 'search'
            assert [r['start'] for r in ctx['sketches']] == ['B1:1','B2:1','B2:3','B3:1']
            assert ctx['sketches'][-1]['description'] == '顺时针'
            assert ctx['sketches'][-1]['end'] == 'B5:1'
            png = Image.open(BytesIO(base64.b64decode(images[0].split(',')[1]))).convert('RGB')
            assert png.size == (784,784)
            colors = {rgb for _, rgb in png.getcolors(png.width * png.height)}
            assert (89,236,255) in colors and (255,136,188) in colors
            assert not p.locator('#attachments button').count()
            assert not storage.required(folder/'project.json')['state']['simai']
            assert 'base64' not in str(studio.workspace(folder))
            p.locator('.skHistory summary').last.click()
            assert '顺时针' in p.locator('.skHistory').last.inner_text()
            p.locator('.decision').get_by_text('应用候选谱').click()
            p.click('#buttons .primary')
            p.wait_for_selector('#version:text("v2")')
            assert storage.required(folder/'project.json')['state']['simai'] == score
            assert not errors, errors
            print('PASS: sketch drawing, ranges, persistence, limit, model images, tools and apply')
        except Exception:
            print(errors, p.locator('body').inner_text()[-750:])
            p.screenshot(path=shots/'sketch-error.png')
            raise
        finally:
            browser.close()
            server.shutdown()
            server.server_close()
            model.shutdown()


if __name__ == '__main__':
    verify()
