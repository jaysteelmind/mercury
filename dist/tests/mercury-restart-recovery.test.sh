#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
exec python3 tests/fixtures/restart-recovery.py "$PWD"
