#!/usr/bin/env bash
# M04 and M05 share the same two-wave fixture, Spark session and cleanup.
set -euo pipefail
cd "$(dirname "$0")/.."
exec ./scripts/check_lakehouse.sh
