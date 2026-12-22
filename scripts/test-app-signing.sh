#!/bin/bash
# Run after build-app.sh. Use only a local ad hoc build and fake Apple services.
set -euo pipefail
cd "$(dirname "$0")/.."
app="build/Our Days.app"
codesign --verify --strict "$app"
codesign -dvv "$app" 2>&1 | grep 'flags=.*runtime' >/dev/null
codesign -d --entitlements :- "$app" 2>/dev/null | python3 -c '
import plistlib, sys
assert plistlib.loads(sys.stdin.buffer.read()) == {"com.apple.security.personal-information.photos-library": True}'
echo 'Ad hoc runtime and Photos entitlement passed'

source scripts/sign-app.sh
unset OURDAYS_SIGN_IDENTITY OURDAYS_NOTARY_PROFILE
root=$(mktemp -d "$PWD/build/sign-test.XXXXXXXX")
trap 'rm -rf "$root"' EXIT
mkdir "$root/assets"
ditto "$app" "$root/Our Days.app"
app="$root/Our Days.app"
configure_signing --rehearse
xcrun strip -S "$app/Contents/MacOS/OurDays"
package_mac "$app" "$root"
test -s "$root/assets/OurDays-macOS-arm64.zip"
codesign -dvv "$root/unpacked/Our Days.app" 2>&1 | grep 'flags=.*runtime' >/dev/null
echo 'Ad hoc packaging passed'

# No certificate, keychain or network. A synthetic ticket tests ZIP ordering.
codesign() {
    if [[ $1 == --verify ]]; then return 0; fi
    echo "$identity" >&2
    [[ "$*" == *"--options runtime"* && "$*" == *"--timestamp"* &&
       "$*" == *"--sign $identity "* && $scenario != signing ]]
}
xcrun() {
    case "$1 $2" in
        'notarytool submit')
            [[ -s "$3" && "$*" == *"--keychain-profile ourdays-notary --wait --output-format json" ]] || return 1
            if [[ $scenario == rejected ]]; then echo '{"status":"Invalid"}'
            else echo '{"status":"Accepted"}'; fi
            [[ $scenario != network ]] ;;
        'stapler staple') [[ $scenario != staple ]] && touch "$3/ticket" ;;
        'stapler validate') [[ $scenario != validate && -f "$3/ticket" ]] ;;
        *) return 1 ;;
    esac
}
spctl() { [[ $scenario != gatekeeper && -f "$4/ticket" ]]; }
export OURDAYS_SIGN_IDENTITY='Developer ID Application: Example'
if (configure_signing example) 2>/dev/null; then exit 1; fi
export OURDAYS_NOTARY_PROFILE=ourdays-notary
if (configure_signing --rehearse) 2>/dev/null; then exit 1; fi
configure_signing example
for scenario in signing network rejected staple validate gatekeeper success; do
    work="$root/$scenario"
    mkdir -p "$work/assets" "$work/Our Days.app"
    if output=$(package_mac "$work/Our Days.app" "$work" 2>&1); then
        [[ $scenario == success && -s "$work/assets/OurDays-macOS-arm64.zip" ]]
    else
        [[ $scenario != success && ! -e "$work/assets/OurDays-macOS-arm64.zip" ]]
    fi
    [[ "$output" != *"$identity"* ]]
done
echo 'Signing configuration, acceptance, failure paths and log checks passed'
