"""Stage a development host or build versioned Windows x64 Release assets.

Only copy the allowlisted files below. Never package a working installation,
a WebView profile, a user's media, credentials, models or project databases.
"""
import argparse
import base64
import ctypes
import hashlib
from importlib.metadata import distributions
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tarfile
import tempfile
import zipfile

from tools.prepare_desktop import LOCAL, MIA, QT_SOURCES, QT_VERSION, WEBVIEW, release_sources

ROOT = LOCAL.parent
QT = Path(os.getenv('NDUA_QT', LOCAL/'qt'))
SDK = LOCAL/'desktop-sdk'
SRC = SDK/f'MiaCode-{MIA}'
VERSION = (ROOT/'desktop/VERSION').read_text('ascii').strip()
if not re.fullmatch(r'v[0-9]{3}(?:-[a-z0-9][a-z0-9.-]*)?', VERSION):
    raise ValueError('Invalid desktop/VERSION')
PREFIX = f'AstraNotes-{VERSION}'
DIST = ROOT/'dist'/VERSION
RUNTIME_FILES = ['app.py', 'desktop_server.py', 'desktop_setup.py', 'requirements.txt',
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
            '--no-opengl-sw', '--no-system-d3d-compiler', '--no-system-dxc-compiler',
            '--skip-plugin-types', 'qmltooling',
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


def python_runtime(dest):
    # Only include files from the official embedded runtime and the pinned wheels.
    runtime = LOCAL/'python-3.11.9-embed-amd64.zip'
    if hashlib.sha256(runtime.read_bytes()).hexdigest() != '009d6bf7e3b2ddca3d784fa09f90fe54336d5b60f0e0f305c37f400bf83cfd3b':
        raise ValueError('Unexpected embedded Python archive')
    with zipfile.ZipFile(runtime) as archive:
        archive.extractall(dest)
    (dest/'python311._pth').write_text('python311.zip\n.\npackages\n..\n', encoding='ascii')
    packages=LOCAL/'desktop-python/packages'
    installed=list(distributions(path=[str(packages)]))
    pins=(ROOT/'desktop/runtime.txt').read_text('utf8').splitlines()
    expected=sorted(line.lower() for line in pins if line and not line.startswith('#'))
    if sorted(f'{d.name.lower()}=={d.version}' for d in installed)!=expected:
        raise ValueError('Rebuild the desktop Python environment using desktop/runtime.txt')
    for dist in installed:
        for entry in dist.files:
            if ('..' in entry.parts or entry.is_absolute() or 'tests' in entry.parts
                    or entry.suffix in ('.whl','.pyc') or entry.name=='direct_url.json'):
                continue
            path=packages/entry
            if entry.hash:
                digest=base64.urlsafe_b64encode(hashlib.sha256(path.read_bytes()).digest())
                if entry.hash.mode!='sha256' or digest.decode().rstrip('=')!=entry.hash.value:
                    raise ValueError(f'Unexpected wheel file: {entry}')
            copy(path,dest/'packages'/entry)


def qt_notices(folder):
    # Keep attribution data and the actual license texts with the binaries.
    for module in QT_SOURCES:
        name=f'{module}-{QT_VERSION}'
        copy(QT/f'sbom/{name}.spdx',folder/f'{name}.spdx')
        source=LOCAL/f'{module}-everywhere-src-{QT_VERSION}.tar.xz'
        with tarfile.open(source,'r|xz') as archive, (folder/f'{name}-notices.txt').open('wb') as out:
            for member in archive:
                if not member.isfile():
                    continue
                rel=member.name.split('/',1)[-1]
                if rel.startswith('LICENSES/') and module=='qtbase' and rel.endswith('.txt'):
                    (folder/Path(rel).name).write_bytes(archive.extractfile(member).read())
                elif (rel.startswith('src/') and re.match(
                        r'(?i)^(qt_attribution\.json|copying|copyright|licen[cs]e|notice|ftl\.txt|ofl\.txt)',
                        Path(rel).name)):
                    out.write(b'\n\n---- '+rel.encode()+b' ----\n')
                    out.write(archive.extractfile(member).read())
    with os.add_dll_directory(str(QT/'bin')):
        codec=ctypes.CDLL(str(QT/'bin/avcodec-61.dll'))
        codec.avcodec_configuration.restype=codec.avcodec_license.restype=ctypes.c_char_p
        flags=codec.avcodec_configuration()
        if b'FFmpeg-n7.1.2' not in flags or b'LGPL' not in codec.avcodec_license():
            raise ValueError('Unexpected FFmpeg build, update source archives first')
        (folder/'FFmpeg-build.txt').write_bytes(codec.avcodec_license()+b'\n'+flags+b'\n')


def portable(dest):
    exe=(LOCAL/'desktop-build/AstraNotes.exe').read_bytes()
    if (b'bass.dll' in exe.lower() or b'bassmix.dll' in exe.lower()
            or 'Windows x64 portable - Qt Multimedia'.encode('utf-16le') not in exe
            or (VERSION+'\0').encode('utf-16le') not in exe):
        raise ValueError('Rebuild the matching desktop version with ASTRA_LOCAL_BASS=OFF')
    icon=(ROOT/'desktop/AstraNotes.ico').read_bytes()
    for index in range(struct.unpack_from('<H',icon,4)[0]):
        size,offset=struct.unpack_from('<II',icon,14+16*index)
        if icon[offset:offset+size] not in exe:
            raise ValueError('EXE icon is out of date. Rebuild the desktop host.')
    stage(dest)
    for path in application_files():
        copy(path, dest/path.relative_to(ROOT))
    copy(LOCAL/'muri/miacode_muri_dump.exe', dest/'.local/muri/miacode_muri_dump.exe')
    copy(SRC/'assets/reference/slide_data.json', dest/'.local/miacode/assets/reference/slide_data.json')
    # The native preview itself does not depend on a marker-dump executable.
    python_runtime(dest/'runtime')
    copy(ROOT/'desktop/LICENSE',dest/'LICENSE.txt')
    copy(ROOT/'desktop/VERSION',dest/'VERSION')
    copy(ROOT/'desktop/runtime.txt',dest/'notices/python-packages.txt')
    copy(ROOT/'THIRD_PARTY_NOTICES.md',dest/'THIRD_PARTY_NOTICES.md')
    qt_notices(dest/'notices/Qt')
    for name in ['LICENSE', 'THIRD_PARTY_NOTICES.md']:
        copy(SRC/name, dest/'notices'/('MiaCode-'+name))
    copy(SRC/'assets/fonts/MapleMono-OFL.txt', dest/'notices/MapleMono-OFL.txt')
    with tarfile.open(LOCAL/'ffmpeg-7.1.2.tar.xz') as ffmpeg:
        (dest/'notices/LGPL-2.1.txt').write_bytes(ffmpeg.extractfile('ffmpeg-7.1.2/COPYING.LGPLv2.1').read())
    with tarfile.open(LOCAL/'zlib-1.3.1.tar.gz') as zlib:
        (dest/'notices/zlib-LICENSE.txt').write_bytes(zlib.extractfile('zlib-1.3.1/LICENSE').read())
    for name in ['LICENSE.txt','NOTICE.txt']:
        copy(SDK/f'webview2-{WEBVIEW}'/name, dest/'notices'/('WebView2-'+name))
    copy(ROOT/'desktop/START.txt',dest/'使用说明.txt')
    subprocess.run([dest/'runtime/python.exe','-B','-c',
                    'import app, desktop_server; from ndua import budget; budget.skill(); print(app.ROOT)'],
                   cwd=dest, check=True)


def miacode_sources():
    # Only MiaCode's preview build and MuriDump are used. Never ship the full SDK
    # checkout, which also contains unrelated artwork and proprietary binaries.
    names = {'CMakeLists.txt','LICENSE','THIRD_PARTY_NOTICES.md',
             'cmake/MiaCodeModuleHelpers.cmake','cmake/MiaCodeModules.cmake',
             'cmake/MiaCodePreviewBuild.cmake','src/audio/PreviewAudioSettings.cpp',
             'src/audio/PreviewAudioSettings.h','resources/fonts.qrc',
             'resources/preview_judge_effects.qrc','assets/fonts/MapleMono-OFL.txt',
             'assets/fonts/MapleMonoNormalNL-CN-Regular.ttf','assets/fonts/XiaolaiMono-Regular.subset.ttf'}
    for folder in ('src/common','src/core','src/preview/runtime','src/preview/quick_scene'):
        names.update(p.relative_to(SRC).as_posix() for p in (SRC/folder).rglob('*')
                     if p.suffix in ('.h','.cpp','.vert','.frag'))
    names.update(p.relative_to(SRC).as_posix() for p in (SRC/'resources/preview/judge_effects').glob('judge_effect_*.png'))
    for name in (ROOT/'tools/muri_sources.txt').read_text('utf8').splitlines():
        if name:
            if (LOCAL/'miacode'/name).read_bytes()!=(SRC/name).read_bytes():
                raise ValueError(f'MuriDump uses a different source file: {name}')
            names.add(name)
    for name in sorted(names):
        yield SRC/name


def source_snapshot(out):
    files = ['desktop/CMakeLists.txt','desktop/main.cpp','desktop/stage.cpp','desktop/stage.h',
             'desktop/qt_audio.cpp','desktop/stage_audio.h','desktop/VERSION','desktop/LICENSE',
             'desktop/setup.cpp','desktop/setup.h','tests/test_desktop_setup.py',
             'desktop/AstraNotes.ico','desktop/AstraNotes.rc.in','desktop/runtime.txt','desktop/START.txt',
             'tools/build_desktop.cmd','tools/prepare_desktop.py','tools/package_desktop.py',
             'tools/build_muri.cmd','tools/build_preview.cmd','tools/preview_timeline.cpp',
             'tools/prepare_components.py','tools/muri_sources.txt','tests/desktop_smoke.py',
             'tools/__init__.py','tests/__init__.py',
             'Start-AstraNotes.cmd','docs/desktop.md','docs/release.md','THIRD_PARTY_NOTICES.md','README.md']
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for path in [*application_files(), *(ROOT/name for name in files), *miacode_sources()]:
            z.write(path,Path('AstraNotes')/path.relative_to(ROOT))
        z.writestr(f'AstraNotes/.local/desktop-sdk/MiaCode-{MIA}.ready','')
        for path in release_sources():
            z.write(path,Path('AstraNotes/.local')/path.name,compress_type=zipfile.ZIP_STORED)
        for module in QT_SOURCES:
            for ext in ('opt','summary'):
                path=QT/f'config_{module}.{ext}'
                z.write(path,Path('AstraNotes/build-info')/path.name)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def bundle():
    DIST.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=LOCAL) as tmp:
        dest=Path(tmp)/'AstraNotes'
        source=Path(tmp)/f'{PREFIX}-source.zip'
        source_snapshot(source)
        portable(dest)
        out=Path(tmp)/f'{PREFIX}-Windows-x64.zip'
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
            for f in sorted(dest.rglob('*')):
                # Some windeployqt versions collect this Windows system forwarder.
                if f.is_file() and f.name.lower() != 'icuuc.dll':
                    if (f.suffix.lower() in {'.log','.db','.sqlite','.key','.pfx','.wav','.mp3','.mp4','.pt','.th'}
                            or f.name.lower() in {'miacode.path','desktop-setup.json','.env'}
                            or (f.name.lower().startswith('bass') and f.suffix.lower()=='.dll')):
                        raise ValueError(f'Unexpected local file in release: {f.name}')
                    z.write(f, f.relative_to(dest.parent))
        for path in (out,source):
            with zipfile.ZipFile(path) as z:
                if damaged:=z.testzip():
                    raise RuntimeError(f'Damaged entry: {damaged}')
        sums=Path(tmp)/'SHA256SUMS.txt'
        sums.write_text(''.join(f'{digest(p)}  {p.name}\n' for p in (out,source)),encoding='ascii')
        notes=Path(tmp)/'RELEASE.md'
        notes.write_text((ROOT/'docs/release.md').read_text('utf8').replace('@VERSION@', VERSION),
                         encoding='utf8')
        for path in (out,source,sums,notes):
            path.replace(DIST/path.name)
            print(DIST/path.name)


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--stage', action='store_true')
    if parser.parse_args().stage:
        stage(LOCAL/'desktop')
    else:
        bundle()
