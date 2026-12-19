"""Fetch the Windows developer SDKs for the optional native desktop host."""

from concurrent.futures import ThreadPoolExecutor
import argparse
from pathlib import Path
import os
import shutil
import subprocess
import sys
import zipfile

from tools.prepare_components import LOCAL, QT_URL, fetch

WEBVIEW = '1.0.4402.50'
MIA = '2.0.1'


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
    args = parser.parse_args()
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(install, packages()))
    if args.runtime:
        if sys.version_info[:2] != (3,11):
            raise SystemExit('Please run the portable build with Python 3.11 x64')
        bundle = LOCAL/'python-3.11.9-embed-amd64.zip'
        fetch(('https://www.python.org/ftp/python/3.11.9/'+bundle.name, bundle))
        dest = LOCAL/'desktop-python'
        with zipfile.ZipFile(bundle) as z:
            z.extractall(dest)
        subprocess.run([sys.executable,'-m','pip','install','--only-binary=:all:','--no-compile',
                        '-r',str(LOCAL.parent/'requirements.txt'),'--target',str(dest/'packages')], check=True)
