"""Exercise the real WebView2, Qt Quick surface and Qt audio on synthetic material."""

import json
from pathlib import Path
import os
import subprocess
import tempfile
import zipfile
import sys

from PIL import Image, ImageChops, ImageStat

import app
from desktop_setup import locate_mia, media_tools
from ndua import media, storage
from tools.package_desktop import LOCAL, ROOT, VERSION, portable

SCORE = '(120){4}1/3,2h[4:2],7,8-4[4:2],,C,3w7[4:2],,,,7,8,1,2,E'
CHECK_RUNTIME = """
import app
from ndua import chart, hands, media, storage
from pathlib import Path
assert app.ROOT == Path.cwd()
app.prepare()
media.ff('-f','lavfi','-i','sine=frequency=440:duration=8',app.DATA/'test-input.mp3')
with (app.DATA/'test-input.mp3').open('rb') as stream:
    result = app.app.test_client().post('/api/import', data={'music':(stream,'demo.mp3')},
                                        headers={'X-NDUA':'1'})
assert result.status_code == 200, result.data
record = storage.required(app.DATA/result.json['id']/'project.json')
assert record['state']['simai'] == ''
assert hands.paths()
report = chart.native_analysis('(120){4}1/3/6,,,8,E',0)
assert any(item['kind']=='MultiTouch' for item in report['visible_panel_entries'])
print('PASS: packaged Python, audio import, blank project, MuriDump')
"""


def verify():
    if len(sys.argv)>1:
        target=Path(tempfile.mkdtemp(prefix='desktop-zip-桌面 测试-',dir=LOCAL))
        with zipfile.ZipFile(sys.argv[1]) as kit:
            assert kit.read('AstraNotes/VERSION').decode('ascii').strip()==VERSION
            assert kit.read('AstraNotes/LICENSE.txt')==(ROOT/'desktop/LICENSE').read_bytes()
            for item in ('THIRD_PARTY_NOTICES.md','使用说明.txt','notices/MiaCode-LICENSE',
                         'notices/Qt/LGPL-3.0-only.txt','notices/LGPL-2.1.txt','imageformats/qico.dll'):
                assert kit.getinfo('AstraNotes/'+item).file_size, item
            for name in kit.namelist():
                name=name.lower()
                assert not name.startswith(('astranotes/data/', 'astranotes/exports/',
                                            'astranotes/.local/webview-profile/'))
                assert not name.endswith(('miacode.path','desktop-setup.json','.env','.mp3','.mp4','.pt','.th'))
                assert not (Path(name).name.startswith('bass') and name.endswith('.dll'))
            kit.extractall(target)
        dest=target/'AstraNotes'
    else:
        dest=Path(tempfile.mkdtemp(prefix='desktop-smoke-',dir=LOCAL))
        portable(dest)
    print(dest,flush=True)
    (dest/'.smoke-workspace').touch()
    folder=dest/'data/demo'
    folder.mkdir(parents=True)
    media.ff('-f','lavfi','-i','anullsrc=r=44100:cl=stereo','-t','12',folder/'track.mp3')
    media.ff('-f','lavfi','-i','color=c=0x22dd88:s=256x192:r=24','-t','12',
             '-c:v','libx264','-pix_fmt','yuv420p',folder/'pv.mp4')
    meta=dict(duration=12,first=.1,bpm=120,waveform=[30]*512,cuts=[],bga=True)
    storage.write(folder/'analysis.json',meta)
    app.initialize(folder,'Native Test',meta)
    state=storage.required(folder/'project.json')['state']
    state['simai']=SCORE
    app.write(folder,state,1)
    cid='a'*32
    (folder/'proposals').mkdir()
    storage.write(folder/'proposals'/(cid+'.json'), dict(state=dict(state,simai=''), revision=1))
    event=dict(engine='local',action='rewrite',at=9.5,revision=1,trace=[],proposal=cid,reply='Test')
    storage.write(folder/'studio.json',dict(memory='',disabled=[],events=[event]))
    original=[(folder/name).read_bytes() for name in ('project.json','studio.json')]
    env={k:v for k,v in os.environ.items() if not k.startswith(('NDUA_', 'PYTHON', 'QT_','QML_'))}
    env['NDUA_MIACODE']=os.environ['NDUA_MIACODE']
    env['PATH']=os.environ['SystemRoot']+'\\System32;'+os.environ['SystemRoot']
    tools=media_tools(dest,locate_mia(env['NDUA_MIACODE']))
    media_env={**env,'PATH':env['PATH']+';'+str(Path(tools['ffmpeg']).parent)}
    subprocess.run([dest/'runtime/python.exe','-B','-c',CHECK_RUNTIME],cwd=dest,
                   env=media_env,timeout=60,check=True)
    proc=subprocess.run([str(dest/'AstraNotes.exe'),'--smoke'],cwd=dest,env=env,timeout=65)
    for name in ('smoke-error.txt','desktop-server.log','smoke-engine.log'):
        if (dest/name).exists():print(name,(dest/name).read_text('utf8',errors='replace')[-700:])
    assert proc.returncode==0,hex(proc.returncode & 0xffffffff)
    clocks=[json.loads(line) for line in (dest/'smoke.jsonl').read_text('utf8').splitlines()]
    times=[c['at'] for c in clocks if c.get('playing') and c['session']=='demo:1']
    empty=[c['at'] for c in clocks if c.get('playing') and c['session']=='demo:2']
    print('frames',len(times),'last',times[-1:] or clocks[:2])
    assert not [c for c in clocks if c.get('error')]
    assert len(times)>10 and times[-1]>1 and not clocks[-1]['playing']
    assert len(empty)>10 and 10.0<empty[-1]<10.8,empty[-3:]
    assert clocks[-1]['session']=='demo:3'
    steps=[c['at'] for c in clocks if c['session']=='demo:1' and not c['playing']]
    assert abs(steps[-1]-steps[-2]-1/30)<.0001,steps
    frame=Image.open(dest/'native.png').convert('RGB')
    paused=Image.open(dest/'paused.png').convert('RGB')
    blank=Image.open(dest/'empty.png').convert('RGB')
    r,g,b=blank.getpixel((blank.width//2,blank.height//2))
    assert g>r and g>b,(r,g,b)
    assert max(ImageStat.Stat(frame).stddev)>12
    assert ImageChops.difference(frame,paused).getbbox()
    assert not (folder/'renders').exists()
    assert original==[(folder/name).read_bytes() for name in ('project.json','studio.json')]
    assert '/timeline.js' not in (dest/'desktop-server.log').read_text('utf8')
    log=(dest/'smoke-engine.log').read_text('utf8')
    for rate,lower in [('1',0),('0.5',9400)]:
        played=[int(line.split()[-1]) for line in log.splitlines()
                if line.startswith('music '+rate+' ') and int(line.split()[-1])>=lower]
        assert len(played)>=3 and played[-1]-played[0]>350,played
    assert 'sfx "' in log, log[-1000:]
    assert not list(dest.glob('bass*.dll'))
    print('PASS: window icon, Qt Quick, WebView2, music, SFX, video, pause, step, empty candidate, 0.5x, restore')


if __name__=='__main__':
    verify()
