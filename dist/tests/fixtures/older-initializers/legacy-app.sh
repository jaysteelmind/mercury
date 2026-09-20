#!/usr/bin/env bash
# codex — 2026-09-18 — protocol_version: 1
# Source in a test, then create an isolated app with the real accepted pre-v2 initializer.
# The caller owns DST under its disposable WORK; never replaces or modifies the tested source.
mercury_test_legacy_app() { # SOURCE DST (absent)
  local src="$1" dst="$2" p
  [ ! -e "$dst" ] && [ ! -L "$dst" ] || return 1
  mkdir -p "$dst" || return 1
  for p in bin templates tests packaging install.sh PROTOCOL_VERSION .gitignore; do
    [ ! -e "$src/$p" ] || cp -pR "$src/$p" "$dst/" || return 1
  done
  cp -p "$src/tests/fixtures/older-initializers/s3a/mercury-init" "$dst/bin/mercury-init" || return 1
}
