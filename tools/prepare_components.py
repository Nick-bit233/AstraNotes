"""Fetch only the explicitly requested public dependencies. No project media is read."""

import argparse
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import os
import shutil
import subprocess
import tempfile

import requests

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / '.local'
QT_URL = 'https://download.qt.io/online/qtsdkrepository/windows_x86/desktop/qt6_6102/qt6_6102/qt.qt6.6102.win64_msvc2022_64/6.10.2-0-202601261212qtbase-Windows-Windows_11_24H2-MSVC2022-Windows-Windows_11_24H2-X86_64.7z'
WEIGHT_URL = 'https://download.pytorch.org/torchaudio/models/hdemucs_high_trained.pt'
SOURCE_URL = 'https://raw.githubusercontent.com/Team-MiaCode/MiaCode/2.0.1/'


def fetch(item):
    url, target = item
    if target.is_file():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(url, stream=True, timeout=(15, 120)) as r:
        r.raise_for_status()
        with tempfile.TemporaryDirectory(dir=target.parent) as d:
            tmp = Path(d) / 'part'
            with tmp.open('wb') as stream:
                for data in r.iter_content(262144):
                    stream.write(data)
            if not tmp.stat().st_size:
                raise ValueError('下载为空 ' + url)
            tmp.replace(target)
    print('Ready', target.relative_to(ROOT), flush=True)


def install(args):
    if args.weights:
        fetch((WEIGHT_URL, LOCAL / 'hdemucs_high_trained.pt'))
    if args.source:
        names = Path(__file__).with_name('muri_sources.txt').read_text('utf8').splitlines()
        targets = []
        for name in names:
            if not name:
                continue
            if (
                not (
                    name.startswith(('src/', 'assets/reference/', 'resources/'))
                    or name == 'LICENSE'
                )
                or '..' in name
                or '\\' in name
            ):
                raise ValueError('无效依赖路径')
            target = LOCAL / 'miacode' / name
            bundled = LOCAL / 'desktop-sdk/MiaCode-2.0.1' / name
            if bundled.is_file() and not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(bundled, target)
            targets.append((SOURCE_URL + name, target))
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(fetch, targets))
    if args.qt:
        path = LOCAL / 'qtbase.7z'
        fetch((QT_URL, path))
        if not (LOCAL / 'qt/lib/Qt6Core.lib').is_file():
            seven = shutil.which('7z') or str(
                Path(os.getenv('ProgramFiles', 'C:/Program Files')) / '7-Zip/7z.exe'
            )
            subprocess.run([seven, 'x', '-y', str(path), '-o' + str(LOCAL / 'qt')], check=True)
    if args.build:
        if os.name != 'nt':
            raise ValueError('内置构建脚本要求 Windows x64 和 MSVC')
        subprocess.run([str(ROOT / 'tools/build_muri.cmd')], check=True, cwd=ROOT)
    if args.check:
        import sys

        sys.path.insert(0, str(ROOT))
        from ndua import chart, stems, hands

        test = chart.native_analysis('(120){4}1/3/6,,,8,\nE', 0)
        if 'MultiTouch' not in [x['kind'] for x in test['visible_panel_entries']]:
            raise ValueError('检查器未返回三押')
        print('MiaCode MuriDump OK', len(hands.paths()), 'paths')
        if stems.available():
            subprocess.run(
                [
                    str(stems.PYTHON),
                    '-B',
                    '-c',
                    'import torch,torchaudio;print("HDemucs",torch.__version__,torchaudio.__version__,"cuda",torch.cuda.is_available())',
                ],
                check=True,
            )
        else:
            print('HDemucs optional weights or Python environment not found')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ('source', 'qt', 'build', 'weights', 'check'):
        cli.add_argument('--' + name, action='store_true')
    install(cli.parse_args())
