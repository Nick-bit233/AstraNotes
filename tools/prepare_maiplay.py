"""Build the local read-only MaiPlay bridge. No chart, player or audio is needed."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

from .prepare_components import LOCAL, ROOT, fetch

VERSION = '0.2.2'
ARCHIVE = LOCAL / f'MaiPlay-{VERSION}.zip'
URL = f'https://codeload.github.com/Rvosy/MaiPlay/zip/refs/tags/v{VERSION}'


def sources(folder):
    """Compile only Core. Preserve source locations across sorting and split stars."""
    prefix = f'MaiPlay-{VERSION}/src/MaiPlay.Core/'
    with zipfile.ZipFile(ARCHIVE) as archive:
        for entry in archive.namelist():
            if not (entry.startswith(prefix) and entry.endswith('.cs')):
                continue
            name = entry[len(prefix):]
            if not all(part.isidentifier() or part.replace('.', '').isidentifier()
                       for part in name.split('/')):
                raise ValueError('无效的 MaiPlay 源码路径')
            code = archive.read(entry).decode('utf-8-sig')
            if name == 'Charts/Chart.cs':
                anchor = 'public int Id { get; init; }'
                if code.count(anchor) != 1:
                    raise ValueError('MaiPlay ChartNote 结构不匹配')
                code = code.replace(anchor, anchor + '\n    public int SourceOffset { get; init; }')
            elif name == 'Charts/SimaiParser.cs':
                if code.count('Source = source') != 2:
                    raise ValueError('MaiPlay SimaiParser 结构不匹配')
                code = code.replace('Source = source', 'SourceOffset = begin, Source = source')
            dest = folder / 'Core' / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(code, encoding='utf8')


def build(offline=False):
    if not ARCHIVE.is_file():
        if offline:
            raise FileNotFoundError(ARCHIVE)
        fetch((URL, ARCHIVE))
    sdk = LOCAL / 'dotnet10' / ('dotnet.exe' if os.name == 'nt' else 'dotnet')
    dotnet = str(sdk) if sdk.is_file() else shutil.which('dotnet')
    if not dotnet:
        raise ValueError('请先安装 .NET 10 SDK')
    env = dict(os.environ, DOTNET_CLI_HOME=str(LOCAL / 'cli'), DOTNET_NOLOGO='1',
               DOTNET_CLI_TELEMETRY_OPTOUT='1', DOTNET_GENERATE_ASPNET_CERTIFICATE='false')
    with tempfile.TemporaryDirectory(dir=LOCAL) as tmp:
        folder = Path(tmp)
        sources(folder)
        for name in ('Ndua.MaiPlay.csproj', 'Program.cs'):
            shutil.copyfile(ROOT / 'tools/maiplay' / name, folder / name)
        # The bridge uses only the SDK and Core. Do not restore third-party packages.
        subprocess.run(
            [dotnet, 'publish', 'Ndua.MaiPlay.csproj', '-c', 'Release', '--source', str(folder),
             '-p:NuGetAudit=false', '-p:UseSharedCompilation=false', '-o', str(LOCAL / 'maiplay')],
            check=True, cwd=folder, env=env,
        )
    with zipfile.ZipFile(ARCHIVE) as archive:
        for name in ('LICENSE', 'THIRD-PARTY-NOTICES.md'):
            (LOCAL / 'maiplay' / name).write_bytes(archive.read(f'MaiPlay-{VERSION}/{name}'))


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--offline', action='store_true', help='仅使用已下载的源码包')
    build(cli.parse_args().offline)
