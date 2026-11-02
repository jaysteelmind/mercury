#!/usr/bin/env bash
# 2026-11-02 — protocol_version: 1: hermetic runner for shipped tests in the build gate.
# A live Mercury session writes runtime state under the real home continuously (the coordinator's
# state/live/panes.log, the agent host's state/<agent>-home/, the audit collector's state/audit/), so a
# shipped test's real-state immutability guard would trip on a live home and the gate could never pass
# while Mercury is running. Pinning HOME to the fresh-install fake home keeps the guard meaningful — a
# pin leak still writes there and is caught — and the gate green.
# usage: mercury-smoke.sh FAKE_HOME TEST_PATH [ENV=VAL ...]
set -uo pipefail
[ "$#" -ge 2 ] || { printf 'usage: mercury-smoke.sh FAKE_HOME TEST_PATH [ENV=VAL ...]\n' >&2; exit 2; }
fake_home="$1"; test_path="$2"; shift 2
[ -d "$fake_home" ] || { printf 'mercury-smoke: missing fake home %s\n' "$fake_home" >&2; exit 2; }
[ -f "$test_path" ] || { printf 'mercury-smoke: missing test %s\n' "$test_path" >&2; exit 2; }
exec env -u MERCURY_WORKFLOW -u MERCURY_PROFILE -u MERCURY_DEFAULT_PROFILE -u MERCURY_VERIFY_MODE \
  -u MERCURY_DOCTOR_MODE -u MERCURY_TRUSTED_CLAUDE_BIN -u MERCURY_TRUSTED_JAIHARNESS_BIN \
  -u MERCURY_SOURCE_ROOT \
  HOME="$fake_home" MERCURY_PROJECTS_FILE="$fake_home/.config/mercury/projects.tsv" \
  MERCURY_PROJECT_BRIEF_DIR="$fake_home/.config/mercury/projects" \
  MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_VERIFY_STRICT_EXPORT=1 \
  "$@" bash "$test_path"
