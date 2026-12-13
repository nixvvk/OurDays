#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-}" in
    ""|--service) ;;
    *) echo "Usage: bash scripts/check-weekend.sh [--service]" >&2; exit 2 ;;
esac
# Invoke the Apple toolchain from a native shell even if Node uses Rosetta.
swift build --product WeekendChecks
client="$(swift build --show-bin-path)/WeekendChecks"
if [[ "${1:-}" == --service ]]; then
    python3 scripts/check-weekend-service.py "$client"
else
    node scripts/check-weekend.mjs "$client"
fi
