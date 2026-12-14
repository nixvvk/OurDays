#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
export OURDAYS_JOURNEY=1
bash scripts/check-weekend.sh --service
