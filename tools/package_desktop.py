"""Stage a development host or produce a clean, isolated Windows x64 test kit.

Only copy the allowlisted files below. Never package a working installation,
a WebView profile, a user's media, credentials, models or project databases.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

from tools.prepare_desktop import LOCAL, MIA, WEBVIEW

ROOT = LOCAL.parent
QT = Path(os.getenv('NDUA_QT', LOCAL/'qt'))
SDK = LOCAL/'desktop-sdk'
SRC = SDK/f'MiaCode-{MIA}'
DIST = ROOT/'dist'
RUNTIME_FILES = ['app.py', 'desktop_server.py', 'requirements.txt',
                 'ndua/segment_labels.json', 'ndua/hand_profile.json',
                 'skills/maimai-rhythm-design/SKILL.md',
                 'skills/maimai-rhythm-design/references/sources.md']


def application_files():
    yield from (ROOT/name for name in RUNTIME_FILES)
    for mask in ('web/*.js','web/*.html','web/*.css','web/*.svg','web/*.webp','ndua/*.py'):
        yield from ROOT.glob(mask)


def copy(source, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, dest)


def stage(dest):
    dest.mkdir(exist_ok=True, parents=True)
    exe = dest/'AstraNotes.exe'
    copy(LOCAL/'desktop-build/AstraNotes.exe', exe)
    args = [QT/'bin/windeployqt.exe', '--release', '--no-translations', '--no-compiler-runtime',
            '--no-opengl-sw', '--no-system-d3d-compiler',
            '--verbose', '0', exe]
    env = {**os.environ, 'PATH':str(QT/'bin')+os.pathsep+os.environ['PATH']}
    subprocess.run(args, env=env, check=True)
    crt = Path(os.environ.get('VCToolsRedistDir',''))/'x64/Microsoft.VC143.CRT'
    if not crt.is_dir():
        paths = [Path(os.environ[key])/'Microsoft Visual Studio/2022'
                 for key in ('ProgramFiles','ProgramFiles(x86)')]
        candidates = [d for base in paths for d in base.glob('*/VC/Redist/MSVC/*/x64/Microsoft.VC143.CRT')]
        if not candidates:
            raise RuntimeError('MSVC x64 redistributable not found. Run from a VS 2022 developer prompt.')
        # Build Tools and Community may both be installed. Compare the
        # redistributable versions rather than sorting installation paths.
        crt = max(candidates, key=lambda path: tuple(map(int, path.parents[1].name.split('.'))))
    for dll in crt.glob('*.dll'):
        copy(dll, dest/dll.name)
    if not (dest/'Qt6Quick.dll').exists():
        raise RuntimeError('Qt Quick is missing from deployment')
    if dest == LOCAL/'desktop' and os.getenv('NDUA_MIACODE'):
        (dest/'miacode.path').write_text(os.environ['NDUA_MIACODE'], encoding='utf8')


def portable(dest):
    stage(dest)
    for path in application_files():
        copy(path, dest/path.relative_to(ROOT))
    copy(LOCAL/'muri/miacode_muri_dump.exe', dest/'.local/muri/miacode_muri_dump.exe')
    copy(SRC/'assets/reference/slide_data.json', dest/'.local/miacode/assets/reference/slide_data.json')
    # The native preview itself does not depend on a marker-dump executable.
    shutil.copytree(LOCAL/'desktop-python', dest/'runtime',
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.whl', 'bin', 'Scripts'))
    (dest/'runtime/python311._pth').write_text('python311.zip\n.\npackages\n..\n', encoding='ascii')
    for name in ['LICENSE', 'THIRD_PARTY_NOTICES.md']:
        copy(SRC/name, dest/'notices'/('MiaCode-'+name))
    copy(SRC/'assets/fonts/MapleMono-OFL.txt', dest/'notices/MapleMono-OFL.txt')
    copy(SRC/'third_party/soundtouch/COPYING.TXT', dest/'notices/LGPL-2.1.txt')
    copy(SRC/'third_party/miniz/LICENSE', dest/'notices/miniz-LICENSE')
    copy(SRC/'third_party/QtAVPlayer/LICENSE', dest/'notices/QtAVPlayer-LICENSE')
    for path in (SRC/'licenses').glob('*.txt'):
        copy(path, dest/'notices'/path.name)
    for name in ['LICENSE.txt','NOTICE.txt']:
        copy(SDK/f'webview2-{WEBVIEW}'/name, dest/'notices'/('WebView2-'+name))
    copy(ROOT/'docs/desktop.md',dest/'使用说明.md')
    subprocess.run([dest/'runtime/python.exe','-B','-c',
                    'import app, desktop_server; from ndua import budget; budget.skill(); print(app.ROOT)'],
                   cwd=dest, check=True)


def source_snapshot():
    # Local AstraNotes code only. External sources, SDKs and runtime libraries
    # have separate terms and are resolved by the prepare scripts.
    files = ['desktop/CMakeLists.txt','desktop/main.cpp','desktop/stage.cpp','desktop/stage.h',
             'tools/build_desktop.cmd','tools/prepare_desktop.py','tools/package_desktop.py',
             'tools/build_muri.cmd','tools/build_preview.cmd','tools/preview_timeline.cpp',
             'tools/prepare_components.py','tools/muri_sources.txt','tests/desktop_smoke.py',
             'tools/__init__.py','tests/__init__.py',
             'Start-AstraNotes.cmd','docs/desktop.md','README.md']
    out=DIST/'AstraNotes-desktop-source.zip'
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for path in [*application_files(), *(ROOT/name for name in files)]:
            z.write(path,Path('AstraNotes')/path.relative_to(ROOT))
    print(out)


def bundle():
    DIST.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=LOCAL) as tmp:
        dest=Path(tmp)/'AstraNotes'
        portable(dest)
        out=DIST/'AstraNotes-Windows-x64-test.zip'
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
            for f in sorted(dest.rglob('*')):
                # Some windeployqt versions collect this Windows system forwarder.
                if f.is_file() and f.name.lower() != 'icuuc.dll':
                    z.write(f, f.relative_to(dest.parent))
        print(out)
    source_snapshot()


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--stage', action='store_true')
    if parser.parse_args().stage:
        stage(LOCAL/'desktop')
    else:
        bundle()
