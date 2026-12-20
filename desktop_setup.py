"""Read-only, offline dependency discovery. Runs before the WebView or Flask starts."""
from importlib.util import find_spec
import json
import os
from pathlib import Path
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parent


def _installs(folder):
    """Limit discovery to the selected directory and named MiaCode packages."""
    yield folder
    if folder.is_dir():
        def version(path):
            return tuple(int(n) for n in re.findall(r'\d+', path.name.split('_win')[0]))
        yield from sorted((p for p in folder.glob('MiaCode*') if p.is_dir()), key=version, reverse=True)


def locate_mia(selection='', home=ROOT, legacy=''):
    """Return a matching executable and asset tree together, never mix releases."""
    if selection:
        candidates = [selection]
    else:
        candidates = [os.getenv('NDUA_MIACODE'), legacy, home, os.getenv('NDUA_TOOLS')]
    found = {}
    for value in filter(None, candidates):
        path = Path(value).expanduser().absolute()
        if path.is_file() and path.name.lower() != 'miacode.exe':
            continue
        for base in _installs(path):
            # Some packages put a bootstrapper next to assets and the CLI in app/.
            root = base.parent if base.is_file() else base
            files = [root / rel / 'MiaCode.exe' for rel in ('app', '', 'bin', 'bin/x64')]
            for exe in files:
                if not exe.is_file():
                    continue
                if not found:
                    found = {'exe': str(exe)}
                for parent in (exe.parent, exe.parent.parent):
                    for location in ('assets', 'resources/assets', 'resources', 'data/assets'):
                        assets = parent / location
                        if not assets.is_dir():
                            continue
                        skins = [assets / name for name in ('skin/skinDX', 'skin/skinSD', 'skin', 'skins/skinDX')]
                        for category in ('skin', 'skins'):
                            skins.extend(sorted((assets / category).glob('*')))
                        skin = next((d for d in skins if (d/'tap.png').is_file()), None)
                        if not skin:
                            continue
                        sound = next((d for d in (assets/'SFX', assets/'sfx', assets/'sounds')
                                      if (d/'answer.wav').is_file()), None)
                        match = dict(exe=str(exe), assets=str(assets), skin=str(skin),
                                     sound=str(sound or assets/'SFX'), sfx=bool(sound))
                        return match
    return found


def media_tools(home, mia, preferred=''):
    search = []
    if preferred:
        folder = Path(preferred)
        if folder.is_file():
            folder = folder.parent
        search.extend([folder, folder/'bin'])
    search.extend([home/'ffmpeg/bin', home/'ffmpeg', home])
    if mia.get('exe'):
        app = Path(mia['exe']).parent
        for base in (app, app.parent):
            search.extend(base/name for name in ('ffmpeg', 'ffmpeg/bin', 'app/ffmpeg', 'bin', 'tools/ffmpeg', ''))
    def locate(name):
        for folder in search:
            if (folder/(name+'.exe')).is_file():
                return str(folder/(name+'.exe'))
        return shutil.which(name) or ''
    return {name: locate(name) for name in ('ffmpeg', 'ffprobe')}


def inspect(home, selection='', preferred='', legacy=''):
    mia = locate_mia(selection, home, legacy)
    local = home/'.local'
    def file(key, default):
        return Path(os.getenv(key) or default).is_file()
    lyrics = Path(os.getenv('NDUA_LYRICS_MODEL') or local/'lyrics-small')
    stem_python = bool(file('NDUA_STEM_PYTHON', 'C:/ProgramData/anaconda3/envs/RLPlayground/python.exe')
                       or find_spec('torch'))
    needed = ('desktop_server.py','app.py','web/studio.html','web/studio.js','web/native.js',
              'web/field.js','ndua/studio.py','ndua/miacode.py')
    missing = [f for f in needed if not (home/f).is_file()]
    missing.extend(m for m in ('flask','werkzeug','numpy','scipy','PIL','requests') if not find_spec(m))
    return dict(mia=mia, missing=missing, **media_tools(home, mia, preferred),
                muri=file('NDUA_MIACODE_MURI',local/'muri/miacode_muri_dump.exe') and
                     file('NDUA_SLIDES',local/'miacode/assets/reference/slide_data.json'),
                maiplay=file('NDUA_MAIPLAY',local/'maiplay/Ndua.MaiPlay.dll') and
                        bool((local/'dotnet10/dotnet.exe').is_file() or shutil.which('dotnet')),
                segments=(home/'data/knowledge/segments/library.sqlite3').is_file(),
                stems=stem_python and file('NDUA_DEMUCS_WEIGHTS',local/'hdemucs_high_trained.pt'),
                six=stem_python and (local/'htdemucs_6s.th').is_file() and
                    (local/'target-stems/demucs/htdemucs.py').is_file(),
                lyrics=(local/'lyrics-site/faster_whisper/__init__.py').is_file() and
                       all((lyrics/name).is_file() for name in ('model.bin','config.json','tokenizer.json')))


if __name__ == '__main__':
    print(json.dumps(inspect(ROOT, *sys.argv[1:])))
