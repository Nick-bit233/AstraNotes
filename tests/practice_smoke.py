"""Offline end-to-end check with an isolated synthetic score. Never lists other projects."""

import argparse
import logging
import shutil
import tempfile
import threading
import wave
from pathlib import Path

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
import numpy as np
import app
from ndua import storage, media, stems, maiplay


def verify(audio=None, shots=None):
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        old = app.DATA, app.EXPORT
        app.DATA = Path(tmp) / 'data'
        app.EXPORT = Path(tmp) / 'exports'
        folder = app.DATA / 'demo'
        folder.mkdir(parents=True)
        if audio:
            for name in ('track.mp3', 'analysis.json', 'bg.jpg'):
                if (audio / name).exists():
                    shutil.copy2(audio / name, folder / name)
            shutil.copytree(audio / 'stems', folder / 'stems')
            index = storage.read(folder / 'stems/index.json')
            index['source'] = stems.signature(folder)
            storage.write(folder / 'stems/index.json', index)
        else:
            raw = Path(tmp) / 'test.wav'
            t = np.arange(16 * 16000) / 16000
            with wave.open(str(raw), 'wb') as f:
                f.setparams((1, 2, 16000, 0, 'NONE', 'NONE'))
                f.writeframes(
                    (np.sin(t * 440 * 2 * np.pi) * np.exp(-8 * (t % 0.5)) * 18000)
                    .astype('<i2')
                    .tobytes()
                )
            media.ff('-i', raw, folder / 'track.mp3')
            media.analyze(folder)
            d = folder / 'stems'
            d.mkdir()
            for name in stems.STEMS:
                shutil.copyfile(raw, d / (name + '.wav'))
            np.savez(d / 'features.npz', **{name: np.zeros((2, 3200)) for name in stems.STEMS})
            storage.write(d / 'index.json', dict(source=stems.signature(folder)))
        sample = '(150){4}7/2,6,3,8,7h[2:1]/2,4,2-6-8[4:2],6,8,7,2w6[4:2],,,,1/2/5,6,2h[2:2]/6,3,7,4,1q5[2:1],,,,7/3,8,1,2,\nE'
        app.write(
            folder,
            dict(
                title='AstraNotes · Motion study',
                designer='test',
                artist='AstraNotes',
                difficulty='Master',
                level='13',
                first=1.2,
                bpm=150,
                simai=sample,
            ),
            1,
        )
        server = make_server('127.0.0.1', 0, app.app, threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        browser = pw.chromium.launch()
        t = browser.new_page(viewport={'width': 1440, 'height': 960})
        errors = []
        t.on(
            'response',
            lambda response: (
                print(response.status, response.url, flush=True)
                if 'stem/' in response.url
                else None
            ),
        )
        t.on(
            'requestfailed',
            lambda req: print(req.failure, req.url, flush=True) if 'stem/' in req.url else None,
        )
        t.on('pageerror', lambda e: errors.append(str(e)))
        t.set_default_timeout(20000)
        try:
            t.goto('http://127.0.0.1:' + str(server.server_port) + '/?id=demo&at=1')
            t.wait_for_selector('#title:text("AstraNotes · Motion study")')
            t.click('#motion')
            t.fill('#toolA', '1')
            t.fill('#toolB', '12')
            if maiplay.available():
                assert t.input_value('#handEngine') == 'maiplay'
                assert not t.is_visible('#startL')
                t.click('#simulate')
                t.wait_for_selector('.motionList button', timeout=120000)
                assert 'Critical Perfect' in t.inner_text('.motionLegend')
                assert 'MaiPlay' in t.inner_text('.motionLegend')
                t.locator('.motionPeaks button').first.click()
                assert float(t.input_value('.motionSide input[type=range]')) > 1
                t.check('#risksOnly')
                assert t.locator('.motionList button.warn').count() >= 1
                t.uncheck('#risksOnly')
                if shots:
                    t.screenshot(path=str(shots / 'maiplay.png'))
                t.click('#allSong')
                t.click('#simulate')
                t.wait_for_selector('.motionList button')
                assert 'MaiPlay' in t.inner_text('.motionLegend')
                t.select_option('#handEngine', 'estimate')
                t.fill('#toolA', '1')
                t.fill('#toolB', '12')
            t.fill('#startL', '6')
            t.fill('#startR', '3')
            t.click('#simulate')
            t.wait_for_selector('.motionList button')
            assert t.locator('.motionList button').count() >= 20
            t.check('#risksOnly')
            assert t.locator('.motionList button.warn').count() >= 1
            t.uncheck('#risksOnly')
            t.locator('.motionList button').nth(7).click()
            t.wait_for_timeout(360)
            if shots:
                t.screenshot(path=str(shots / 'hands.png'))
            t.click('#allSong')
            t.click('#simulate')
            t.wait_for_selector('.motionList button')
            t.click('#close')
            t.click('#sources')
            t.click('[data-source=drums]')

            def wait_audio():
                for _ in range(80):
                    if t.locator('#listenBox audio').evaluate('(a)=>a.readyState>=1'):
                        return
                    t.wait_for_timeout(100)
                raise AssertionError('missing stem')

            wait_audio()
            assert t.input_value('#toolB') == '曲末'
            t.click('#listenBox button:has-text("从起点试听")')
            audio_element = t.locator('#listenBox audio')
            t.wait_for_function("""() => {
                const a = document.querySelector('#listenBox audio')
                return !a.paused && a.currentTime > 1.3
            }""", timeout=8000)
            before_switch = audio_element.evaluate('a => a.currentTime')
            t.click('[data-source=bass]')
            t.wait_for_function("""previous => {
                const a = document.querySelector('#listenBox audio')
                return a.currentSrc.endsWith('/stem/bass') && a.readyState >= 2 &&
                       !a.paused && a.currentTime > previous + 0.1
            }""", arg=before_switch, timeout=8000)
            # Native controls used to pause at every timeupdate past the
            # implicit 16-beat stop, including when pressing Play again.
            audio_element.evaluate('a => {a.pause(); a.currentTime=10}')
            audio_element.evaluate('a => a.play()')
            t.wait_for_function("""() => {
                const a = document.querySelector('#listenBox audio')
                return !a.paused && a.currentTime > 10.65
            }""", timeout=4000)
            t.click('[data-source=vocals]')
            t.wait_for_function("""() => {
                const a = document.querySelector('#listenBox audio')
                return a.currentSrc.endsWith('/stem/vocals') && !a.paused && a.currentTime>11
            }""",timeout=4000)
            t.fill('#toolA','3')
            t.fill('#toolB','3.6')
            t.click('#listenBox button:has-text("从起点试听")')
            t.wait_for_function("""() => {
                const a = document.querySelector('#listenBox audio')
                return a.paused && Math.abs(a.currentTime-3)<.01
            }""", timeout=4000)
            audio_element.evaluate('a => a.play()')
            t.wait_for_function("""() => {
                const a = document.querySelector('#listenBox audio')
                return !a.paused && a.currentTime > 4
            }""", timeout=4000)
            t.check('#listenBox input[type=checkbox]')
            t.wait_for_timeout(1800)
            assert audio_element.evaluate('a => !a.paused && a.currentTime>=3 && a.currentTime<4.1')
            audio_element.evaluate('a => {a.currentTime=10}')
            t.wait_for_function("""() => {
                const a = document.querySelector('#listenBox audio')
                return !a.paused && a.currentTime > 10.65
            }""", timeout=4000)
            assert not t.is_checked('#listenBox input[type=checkbox]')
            if shots:
                t.screenshot(path=str(shots / 'stems.png'))
            t.click('#listenBox button:has-text("引用此刻")')
            t.wait_for_selector('#attachments button')
            assert not errors, errors
            assert storage.read(folder / 'project.json')['state']['simai'] == sample
            print(
                'PASS: on-demand occupancy, interval selection, risks, full chart, stem switching, playback and timestamp citation'
            )
        except Exception:
            print(
                t.evaluate(
                    "()=>{const x=document.querySelector('#listenBox audio');return [x?.src,x?.readyState,x?.error?.message]}"
                ),
                errors,
                t.locator('body').inner_text()[-700:],
            )
            raise
        finally:
            browser.close()
            server.shutdown()
            server.server_close()
            app.DATA, app.EXPORT = old


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('--audio', type=Path)
    cli.add_argument('--shots', type=Path)
    args = cli.parse_args()
    verify(args.audio, args.shots)
