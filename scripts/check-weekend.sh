#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
# Invoke the Apple toolchain from a native shell even if Node uses Rosetta.
swift build --product WeekendChecks
node scripts/check-weekend.mjs "$(swift build --show-bin-path)/WeekendChecks"
