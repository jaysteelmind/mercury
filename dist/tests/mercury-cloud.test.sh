#!/usr/bin/env bash
set -eu
TEST_DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHONDONTWRITEBYTECODE=1 python3 "$TEST_DIR/fixtures/cloud.py" "$TEST_DIR/.."
PYTHONDONTWRITEBYTECODE=1 python3 "$TEST_DIR/fixtures/fleet.py" "$TEST_DIR/.."
PYTHONDONTWRITEBYTECODE=1 python3 "$TEST_DIR/fixtures/lab.py" "$TEST_DIR/.."
PYTHONDONTWRITEBYTECODE=1 python3 "$TEST_DIR/fixtures/delivery.py" "$TEST_DIR/.."
PYTHONDONTWRITEBYTECODE=1 python3 "$TEST_DIR/fixtures/macos.py" "$TEST_DIR/.."
PYTHONDONTWRITEBYTECODE=1 python3 "$TEST_DIR/fixtures/turnkey.py" "$TEST_DIR/.."
PYTHONDONTWRITEBYTECODE=1 python3 "$TEST_DIR/fixtures/runtime.py" "$TEST_DIR/.."
PYTHONDONTWRITEBYTECODE=1 python3 "$TEST_DIR/fixtures/cloud-control.py" "$TEST_DIR/.."
