#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
swift build -c release --product OurDays
bin=$(swift build -c release --show-bin-path)
app="build/Our Days.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources" build/OurDays.iconset
swift scripts/icon.swift build/OurDays.iconset
iconutil -c icns build/OurDays.iconset -o "$app/Contents/Resources/OurDays.icns"
install -m 755 "$bin/OurDays" "$app/Contents/MacOS/OurDays"
install -m 644 Resources/Info.plist "$app/Contents/Info.plist"
plutil -lint "$app/Contents/Info.plist"
codesign --force --sign - "$app"
codesign --verify --strict "$app"
printf 'Ready at %s/%s\n' "$PWD" "$app"
