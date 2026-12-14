#!/bin/bash
# Prepare local candidates. Never create a tag, push, upload, or publish.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $(uname -s) != Darwin || $(uname -m) != arm64 || $# -ne 1 ]]; then
    echo "Use an Apple Silicon Mac and pass a reviewed preview tag or --rehearse." >&2
    exit 2
fi
rev=$(git rev-parse --verify HEAD)
if [[ "$1" == --rehearse ]]; then
    label="rehearsal"
elif [[ "$1" =~ ^v0\.1\.0-preview\.([1-9][0-9]*)$ ]]; then
    label="$1"
    if [[ $(git rev-parse --verify "refs/tags/$label^{commit}") != "$rev" ]] || [[ -n $(git status --porcelain) ]]; then
        echo "Check out the exact reviewed tag in a clean checkout." >&2
        exit 2
    fi
else
    echo "Expected v0.1.0-preview.N or --rehearse." >&2
    exit 2
fi
mkdir -p build
work=$(mktemp -d "$PWD/build/$label.XXXXXXXX")
mkdir "$work/source" "$work/assets" "$work/windows"
git archive "$rev" | tar -xf - -C "$work/source"
cd "$work/source"
if [[ "$label" != rehearsal ]]; then
    grep -Fq "<Version>${label#v}</Version>" windows/Desktop/Desktop.csproj
    [[ $(plutil -extract CFBundleVersion raw Resources/Info.plist) == "${label##*.}" ]]
    [[ $(plutil -extract CFBundleShortVersionString raw Resources/Info.plist) == 0.1.0 ]]
fi
swift run ImportChecks
dotnet run --project windows/Checks
bash scripts/build-app.sh
app="build/Our Days.app"
lipo -verify_arch arm64 "$app/Contents/MacOS/OurDays"
ditto -c -k --keepParent "$app" "$work/assets/OurDays-macOS-arm64.zip"
ditto -x -k "$work/assets/OurDays-macOS-arm64.zip" "$work/unpacked"
codesign --verify --strict "$work/unpacked/Our Days.app"
dotnet publish windows/Desktop -c Release -r win-x64 --self-contained true \
    -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true \
    -p:EnableCompressionInSingleFile=true -p:DebugType=none -o "$work/windows"
# Include the upstream notices for the exact packs used by the self-contained build.
python3 - "$work/windows" <<'PY'
import json
from pathlib import Path
import re
import shutil
import sys
assets = json.loads(Path('windows/Desktop/obj/project.assets.json').read_text(encoding='utf-8-sig'))
folders = [Path(p) for p in assets['packageFolders']]
packs = {item['name'].lower(): item['version'] for framework in assets['project']['frameworks'].values()
         for item in framework.get('downloadDependencies', [])}
for family, files in [('netcore.app.runtime', ['LICENSE.TXT', 'THIRD-PARTY-NOTICES.TXT']),
                      ('netcore.app.host', ['LICENSE.TXT', 'THIRD-PARTY-NOTICES.TXT']),
                      ('windowsdesktop.app.runtime', ['LICENSE'])]:
    name = 'microsoft.' + family + '.win-x64'
    match = re.fullmatch(r'\[([0-9.]+), *\1\]', packs.get(name, ''))
    if not match:
        raise SystemExit('Missing exact SDK pack version for ' + name)
    for filename in files:
        paths = [root / name / match[1] / filename for root in folders]
        original = next((p for p in paths if p.is_file()), None)
        if not original:
            raise SystemExit('Missing runtime notice for ' + name)
        dest = Path(sys.argv[1]) / (family + '-' + filename.lower().removesuffix('.txt') + '.txt')
        shutil.copyfile(original, dest)
PY
cp LICENSE "$work/windows/LICENSE.txt"
cp windows/README.md "$work/windows/Readme.txt"
cd "$work/windows"
test -s OurDays.exe
zip -q "$work/assets/OurDays-Windows-x64.zip" OurDays.exe LICENSE.txt Readme.txt netcore.*.txt windowsdesktop.*.txt
cd "$work/assets"
unzip -tq OurDays-Windows-x64.zip
shasum -a 256 ./*.zip > SHA256SUMS.txt
shasum -a 256 -c SHA256SUMS.txt
printf '%s %s\n' "$label" "$rev" > ../revision.txt
echo "$label packages at $work/assets"
echo "Mac ad hoc signature. Windows unsigned. No publishing performed."
