"""Fetch the Windows developer SDKs for the optional native desktop host."""

from concurrent.futures import ThreadPoolExecutor
import argparse
import hashlib
from pathlib import Path
import os
import shutil
import subprocess
import sys
import zipfile

from tools.prepare_components import LOCAL, QT_URL, fetch

WEBVIEW = '1.0.4402.50'
MIA = '2.0.1'
QT_VERSION = '6.10.2'
QT_SOURCES = {
    'qtbase': 'aeb78d29291a2b5fd53cb55950f8f5065b4978c25fb1d77f627d695ab9adf21e',
    'qtdeclarative': 'a249914ff66cdcdbf0df8b5ffad997a2ee6dce01cc17d43c6cc56fdc1d0f4b0f',
    'qtmultimedia': '93f7ef0106fbd731165a2723f3e436c911fc5e6880f5bc987b55516c20833e2b',
    'qtsvg': 'f07ff80f38caf235187200345392ca7479445ddf49a36c3694cd52a735dad6e1',
    'qtshadertools': '18d9dbbc4f7e6e96e6ed89a9965dc032e2b58158b65156c035537826216716c9',
}


def source_archives():
    for module, checksum in QT_SOURCES.items():
        name = f'{module}-everywhere-src-{QT_VERSION}.tar.xz'
        yield f'https://download.qt.io/archive/qt/6.10/{QT_VERSION}/submodules/{name}', checksum
    yield ('https://ffmpeg.org/releases/ffmpeg-7.1.2.tar.xz',
           '089bc60fb59d6aecc5d994ff530fd0dcb3ee39aa55867849a2bbc4e555f9c304')
    yield ('https://zlib.net/fossils/zlib-1.3.1.tar.gz',
           '9a93b2b7dfdac77ceba5a558a580e74667dd6fede4585b91eefb60f03b72df23')


def release_sources(download=False):
    for url, expected in source_archives():
        path = LOCAL/url.rsplit('/', 1)[1]
        if download:
            fetch((url, path))
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f'Missing or invalid {path.name}. Run tools.prepare_desktop --sources.')
        yield path


def packages():
    yield f'https://codeload.github.com/Team-MiaCode/MiaCode/zip/refs/tags/{MIA}', LOCAL/f'MiaCode-{MIA}.zip'
    yield (f'https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/{WEBVIEW}/'
           f'microsoft.web.webview2.{WEBVIEW}.nupkg', LOCAL/f'webview2-{WEBVIEW}.zip')
    for component in ('qtbase', 'qtdeclarative', 'qtshadertools', 'qtmultimedia', 'qtsvg'):
        url = QT_URL.replace('qtbase-', component+'-')
        if component in ('qtshadertools', 'qtmultimedia'):
            url = url.replace('6102.win64', f'6102.addons.{component}.win64')
        yield url, LOCAL/(component+'.7z')


def install(item):
    url, target = item
    if target.suffix=='.zip' and (LOCAL/'desktop-sdk'/(target.stem+'.ready')).exists():
        return
    fetch(item)
    if target.suffix == '.zip':
        dest = LOCAL/'desktop-sdk'
        marker = dest/(target.stem+'.ready')
        if not marker.exists():
            with zipfile.ZipFile(target) as archive:
                archive.extractall(dest if 'MiaCode' in target.name else dest/target.stem)
            marker.touch()
        return
    if target.stem == 'qtbase' and (LOCAL/'qt/lib/Qt6Core.lib').is_file():
        return
    marker = LOCAL/'qt'/(target.stem+'.ready')
    if not marker.exists():
        seven = shutil.which('7z') or str(Path(os.environ['ProgramFiles'])/'7-Zip/7z.exe')
        subprocess.run([seven, 'x', '-y', '-bd', '-bso0', str(target), '-o'+str(LOCAL/'qt')], check=True)
        marker.touch()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--runtime', action='store_true', help='Also stage the portable CPython runtime')
    parser.add_argument('--sources', action='store_true', help='Fetch corresponding library sources for Releases')
    args = parser.parse_args()
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(install, packages()))
    if args.sources:
        list(release_sources(download=True))
    if args.runtime:
        if sys.version_info[:2] != (3,11):
            raise SystemExit('Please run the portable build with Python 3.11 x64')
        bundle = LOCAL/'python-3.11.9-embed-amd64.zip'
        fetch(('https://www.python.org/ftp/python/3.11.9/'+bundle.name, bundle))
        dest = LOCAL/'desktop-python'
        with zipfile.ZipFile(bundle) as z:
            z.extractall(dest)
        subprocess.run([sys.executable,'-m','pip','install','--only-binary=:all:','--no-compile',
                        '-r',str(LOCAL.parent/'requirements.txt'),'-c',str(LOCAL.parent/'desktop/runtime.txt'),
                        '--target',str(dest/'packages')], check=True)
