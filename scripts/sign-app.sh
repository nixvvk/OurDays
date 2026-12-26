# Sourced by the Mac builder and packager. Never trace a signing identity.
set +x

configure_signing() {
    identity=${OURDAYS_SIGN_IDENTITY:-}
    profile=${OURDAYS_NOTARY_PROFILE:-}
    unset OURDAYS_SIGN_IDENTITY OURDAYS_NOTARY_PROFILE
    export -n identity profile
    if [[ -z "$identity" && -z "$profile" ]]; then
        return 0
    fi
    if [[ "$identity" != "Developer ID Application: "?* || -z "$profile" || "$1" == --rehearse ]]; then
        echo 'Signing requires a reviewed tag, Developer ID Application identity and notary profile.' >&2
        return 2
    fi
}

sign_app() {
    local bundle=$1 signer=$2
    local flags=(--force --options runtime --entitlements Resources/OurDays.entitlements)
    if [[ "$signer" != - ]]; then flags+=(--timestamp); fi
    # Apple diagnostics can include the certificate holder's name.
    codesign "${flags[@]}" --sign "$signer" "$bundle" >/dev/null 2>&1 || {
        echo 'Mac code signing failed. Check the local signing identity and keychain.' >&2
        return 1
    }
    codesign --verify --strict "$bundle" >/dev/null 2>&1 || {
        echo 'Mac signature verification failed.' >&2
        return 1
    }
}

# Send one file to Apple, wait for the answer and attach the ticket to the app or the disk image.
notarize() {
    if ! xcrun notarytool submit "$1" --keychain-profile "$profile" \
        --wait --output-format json 2>/dev/null | python3 -c '
import json, sys
sys.exit(0 if json.load(sys.stdin).get("status") == "Accepted" else 1)' 2>/dev/null; then
        echo 'Apple notarization failed or was not accepted. Check your notary history.' >&2
        return 1
    fi
    xcrun stapler staple "$2" >/dev/null 2>&1 || {
        echo 'Could not attach the Apple ticket.' >&2
        return 1
    }
}

# The usual Mac installer: a disk image with the app beside a link to Applications.
# Takes the app that package_mac has signed, and checks the copy inside the finished image.
disk_image() {
    local bundle=$1 workdir=$2
    local image="$workdir/candidate.dmg" mount="$workdir/mounted" inside failed=
    mkdir -p "$workdir/image" "$mount" || return 1
    ditto "$bundle" "$workdir/image/Our Days.app" || return 1
    ln -s /Applications "$workdir/image/Applications" || return 1
    hdiutil create -quiet -volname 'Our Days' -srcfolder "$workdir/image" -fs HFS+ -format UDZO "$image" || {
        echo 'Could not make the disk image.' >&2
        return 1
    }
    if [[ -n "$identity" ]]; then
        codesign --timestamp --sign "$identity" "$image" >/dev/null 2>&1 || {
            echo 'Signing the disk image failed.' >&2
            return 1
        }
        notarize "$image" "$image" || return 1
        spctl --assess --type open --context context:primary-signature "$image" >/dev/null 2>&1 || {
            echo 'Gatekeeper rejected the disk image.' >&2
            return 1
        }
    fi
    hdiutil attach -quiet -readonly -nobrowse -noautoopen -mountpoint "$mount" "$image" || {
        echo 'The disk image does not open.' >&2
        return 1
    }
    inside="$mount/Our Days.app"
    [[ $(readlink "$mount/Applications") == /Applications ]] || failed='The link to Applications is missing.'
    codesign --verify --strict "$inside" >/dev/null 2>&1 || failed='The app in the disk image failed verification.'
    if [[ -n "$identity" ]]; then
        xcrun stapler validate "$inside" >/dev/null 2>&1 || failed='The app in the disk image has no Apple ticket.'
    fi
    hdiutil detach -quiet "$mount" || hdiutil detach -quiet -force "$mount" || failed='The disk image stayed open.'
    if [[ -n "$failed" ]]; then
        echo "$failed" >&2
        return 1
    fi
    mv "$image" "$workdir/assets/OurDays-macOS-arm64.dmg"
}

package_mac() {
    local bundle=$1 workdir=$2
    local archive="$workdir/assets/OurDays-macOS-arm64.zip"
    local unpacked="$workdir/unpacked/Our Days.app"
    sign_app "$bundle" "${identity:--}" || return 1
    if [[ -n "$identity" ]]; then
        ditto -c -k --keepParent "$bundle" "$workdir/submission.zip" || return 1
        notarize "$workdir/submission.zip" "$bundle" || return 1
    fi
    # Validate exactly what a recipient extracts before adding it to assets.
    ditto -c -k --keepParent "$bundle" "$workdir/candidate.zip" || return 1
    ditto -x -k "$workdir/candidate.zip" "$workdir/unpacked" || return 1
    codesign --verify --strict "$unpacked" >/dev/null 2>&1 || {
        echo 'Extracted Mac signature failed verification.' >&2
        return 1
    }
    if [[ -n "$identity" ]]; then
        xcrun stapler validate "$unpacked" >/dev/null 2>&1 || {
            echo 'Extracted Mac ticket failed validation.' >&2
            return 1
        }
        spctl --assess --type execute "$unpacked" >/dev/null 2>&1 || {
            echo 'Gatekeeper rejected the extracted app.' >&2
            return 1
        }
    fi
    mv "$workdir/candidate.zip" "$archive"
}
