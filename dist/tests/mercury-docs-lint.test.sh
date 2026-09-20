#!/usr/bin/env bash
# codex — 2026-09-19 — protocol_version: 1: canonical state documentation lives in templates.
# claude-code — 2026-09-11 — protocol_version: 1
# S2 docs anchoring lint (20260827-project-home-layout S2 / D-5): the shipped agent-facing docs name locations
# through the binding variables, never through `$MERCURY_HOME` (whose meaning S3 changes) or bare relative
# paths that only resolve under one cwd. Rules — L1: STARTUP/PROTOCOL/README open with the legend
# (`REPO = $MERCURY_REPO`, `COLLAB = $MERCURY_COLLAB`, `APP = $MERCURY_APP`); L2: `MERCURY_HOME` appears only on a
# line that calls it a `legacy alias`; L3: `notes/` and `locks/` are written `$MERCURY_COLLAB/notes/...`,
# `bin/mercury-memory` is `$MERCURY_APP/bin/mercury-memory` (or the `mercury memory` verb); L4: the root docs
# and their workspace-template pair are byte-identical. RED on the pre-S2 docs by construction.
set -uo pipefail
ROOT="${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
pass=0 fail=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s\n  %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
T="$ROOT/templates/workspace/generic"
# an ARRAY, never a word-split string: a supported source/install prefix may contain spaces (codex N1)
DOCS=("$ROOT/STARTUP.md" "$ROOT/PROTOCOL.md" "$ROOT/README.md" "$T/STARTUP.md" "$T/PROTOCOL.md" "$T/README.md" "$ROOT/templates/transfer/TRANSFER-SHEET.md" "$T/locks/README.md" "$T/tasks/README.md")
for d in "${DOCS[@]}"; do [ -f "$d" ] || no "docs-present" "missing $d"; done
# L1 legend
for d in "$ROOT/STARTUP.md" "$ROOT/PROTOCOL.md" "$ROOT/README.md"; do
  n="${d#$ROOT/}"
  if grep -q 'REPO = `\$MERCURY_REPO`' "$d" && grep -q 'COLLAB = `\$MERCURY_COLLAB`' "$d" && grep -q 'APP = `\$MERCURY_APP`' "$d"; then ok "L1-legend-$n"; else no "L1-legend-$n" "no REPO/COLLAB/APP legend"; fi
done
# L2 MERCURY_HOME only as a declared legacy alias
for d in "${DOCS[@]}"; do
  n="${d#$ROOT/}"; bad="$(grep -n 'MERCURY_HOME' "$d" | grep -v 'legacy alias' || true)"
  [ -z "$bad" ] && ok "L2-no-mercury-home-anchor-$n" || no "L2-no-mercury-home-anchor-$n" "$(printf '%s' "$bad" | head -n 3 | cut -c1-120 | tr '\n' '|')"
done
# L3 bare relative paths
for d in "${DOCS[@]}"; do
  n="${d#$ROOT/}"
  bad="$(perl -ne 'print "$.: $_" if /(?<!\$MERCURY_COLLAB\/)(?<![\w\/.-])(notes|locks)\// || /(?<!\$MERCURY_APP\/)(?<![\w\/.-])bin\/mercury-memory/' "$d" 2>/dev/null || true)"
  [ -z "$bad" ] && ok "L3-anchored-paths-$n" || no "L3-anchored-paths-$n" "$(printf '%s' "$bad" | head -n 3 | cut -c1-120 | tr '\n' '|')"
done
# codex — 2026-09-18T20:01:52-05:00 — protocol_version: 1: L5 canonical repository binding, no retired alias guidance.
for d in "${DOCS[@]}"; do
  n="${d#$ROOT/}"
  bad="$(grep -nE '\$MERCURY_PROJECT([^A-Z_]|$)|\$MERCURY_PROJECT_BRIEF([^A-Z_]|$)' "$d" || true)"
  [ -z "$bad" ] && ok "L5-canonical-repo-$n" || no "L5-canonical-repo-$n" "$bad"
done
# L4 root/template lockstep
for f in STARTUP.md PROTOCOL.md README.md; do
  cmp -s "$ROOT/$f" "$T/$f" && ok "L4-pair-lockstep-$f" || no "L4-pair-lockstep-$f" "root and template differ"
done
# L6 usage guidance names canonical exports and distinguishes older input compatibility.
usage="$(sed -n '/^usage() {/,/^}/p' "$ROOT/bin/mercury")"
if printf '%s\n' "$usage" | grep -q 'MERCURY_REPO and MERCURY_COLLAB are the canonical repository and collaboration bindings' &&
   ! printf '%s\n' "$usage" | grep -q 'MERCURY_HOME and MERCURY_PROJECT are canonical'; then
  ok L6-usage-canonical-bindings
else no L6-usage-canonical-bindings 'usage teaches obsolete canonical bindings'; fi
if printf '%s\n' "$usage" | grep -q 'An explicit MERCURY_REPO/MERCURY_COLLAB' &&
   printf '%s\n' "$usage" | grep -q 'MERCURY_PROJECT is also accepted as an older input alias'; then
  ok L6-usage-input-compatibility
else no L6-usage-input-compatibility 'usage lacks canonical input plus compatibility guidance'; fi
# Current operational guidance must never offer the retired three-argument form.
for d in "$ROOT/templates/workspace/generic/STARTUP.md" "$ROOT/templates/workspace/generic/README.md"; do
 if grep -q 'add-project "<name>" "<collab_dir>"' "$d"; then no "L7-no-retired-registration-${d##*/}"; else ok "L7-no-retired-registration-${d##*/}"; fi
done
if printf '%s\n' "$usage" | grep -q 'add-project <name> <collab> <repo>'; then no L7-no-retired-registration-usage; else ok L7-no-retired-registration-usage; fi
# codex — 2026-09-18 — protocol_version: 1: usable default home and home-target semantics.
for d in "$ROOT/README.md" "$ROOT/STARTUP.md" "$ROOT/packaging/installed-command-contract.md"; do
 if grep -q 'Plain init creates a v2 home' "$d"; then ok "L8-default-v2-${d##*/}"; else no "L8-default-v2-${d##*/}" 'missing default initialization guidance'; fi
done
if printf '%s' "$usage" | grep -q 'plain init creates a v2 home' && ! printf '%s' "$usage" | grep -q 'default: the collab'; then ok L8-init-home-usage; else no L8-init-home-usage 'initializer targets a home, not the project collab'; fi
printf '\ndocs-lint: %d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
