#!/usr/bin/env python3
"""Make the Windows ZIP and its checksum from a finished `dotnet publish` folder.

    python3 scripts/package-windows.py --published build/windows --out build/assets

Adds the licence of Our Days, the guide, and Microsoft's notices from the exact runtime packs of this build.
Writes OurDays-Windows-x64.zip and SHA256SUMS-Windows.txt. It does not sign, tag or publish anything.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'windows/Desktop/obj/project.assets.json'
NAME = 'OurDays-Windows-x64.zip'
SUMS = 'SHA256SUMS-Windows.txt'
NOTICES = (('netcore.app.runtime', ('LICENSE.TXT', 'THIRD-PARTY-NOTICES.TXT')),
           ('netcore.app.host', ('LICENSE.TXT', 'THIRD-PARTY-NOTICES.TXT')),
           ('windowsdesktop.app.runtime', ('LICENSE',)))


def sdk_packs():
    """The packs that come with the SDK itself. On Windows the host pack is there and is not downloaded."""
    root = os.environ.get('DOTNET_ROOT')
    program = shutil.which('dotnet')
    folder = Path(root) if root else Path(program).resolve().parent if program else None
    return folder / 'packs' if folder else None


def notices(assets, sdk):
    """The name in the ZIP and the file of every notice, from the packs that this build used."""
    folders = [Path(p) for p in assets['packageFolders']]
    packs = {item['name'].lower(): item['version'] for framework in assets['project']['frameworks'].values()
             for item in framework.get('downloadDependencies', [])}
    host, runtime = 'microsoft.netcore.app.host.win-x64', 'microsoft.netcore.app.runtime.win-x64'
    if host not in packs and sdk:
        folders.append(sdk)
        packs[host] = packs.get(runtime, '')  # the SDK brings the host of the same version as its runtime
    found = []
    for family, files in NOTICES:
        pack = f'microsoft.{family}.win-x64'
        version = re.fullmatch(r'\[([0-9.]+), *\1\]', packs.get(pack, ''))
        if not version:
            raise SystemExit('Missing exact SDK pack version for ' + pack)
        for filename in files:
            names = (pack, 'Microsoft.NETCore.App.Host.win-x64') if pack == host else (pack,)
            source = next((p for root in folders for name in names
                           if (p := root / name / version[1] / filename).is_file()), None)
            if not source:
                raise SystemExit('Missing runtime notice for ' + pack)
            found.append((f'{family}-{filename.lower().removesuffix(".txt")}.txt', source))
    return found


def package(published, out, assets_file=ASSETS, sdk=None):
    program = published / 'OurDays.exe'
    if not program.is_file() or not program.stat().st_size:
        raise SystemExit('OurDays.exe is missing or empty in ' + str(published))
    others = sorted(p.name for p in published.iterdir() if p != program)
    if others:
        raise SystemExit('Expected one file, OurDays.exe. Also found: ' + ', '.join(others))
    files = [('OurDays.exe', program), ('LICENSE.txt', ROOT / 'LICENSE'), ('Readme.txt', ROOT / 'windows/README.md'),
             *notices(json.loads(assets_file.read_text(encoding='utf-8-sig')), sdk)]
    out.mkdir(parents=True, exist_ok=True)
    target = out / NAME
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, source in files:
            archive.write(source, name)
    with zipfile.ZipFile(target) as archive:
        if archive.testzip():
            raise SystemExit('The ZIP is damaged')
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    (out / SUMS).write_text(f'{digest}  {NAME}\n', encoding='utf-8', newline='\n')
    return digest


def main():
    parser = argparse.ArgumentParser(description='Make the Windows ZIP from a finished dotnet publish folder.')
    parser.add_argument('--published', type=Path, required=True, metavar='DIR', help='the output folder of dotnet publish')
    parser.add_argument('--out', type=Path, required=True, metavar='DIR', help='where the ZIP and its checksum go')
    options = parser.parse_args()
    print(package(options.published, options.out, sdk=sdk_packs()), NAME)


if __name__ == '__main__':
    sys.exit(main())
