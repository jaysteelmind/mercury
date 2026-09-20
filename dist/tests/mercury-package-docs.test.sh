#!/usr/bin/env bash
# codex — 2026-09-19 — protocol_version: 1: workspace documents must not change the application ship-set.
set -uo pipefail
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
TEST_SHELL="${MERCURY_TEST_OLDBASH:-bash}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/home" "$WORK/source" "$WORK/repo"
pass=0; fail=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s\n%s\n' "$1" "${2:-}"; fail=$((fail+1)); }
run() { env -i HOME="$WORK/home" TMPDIR="$WORK" USER=mercury-docs-test PATH=/usr/bin:/bin \
  MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 \
  MERCURY_HOME="$WORK/home/.mercury" MERCURY_COLLAB="$WORK/home/.mercury" MERCURY_REPO="$WORK/repo" \
  "$TEST_SHELL" "$@"; }
for p in bin templates tests packaging install.sh PROTOCOL_VERSION .gitignore; do
  cp -pR "$ROOT/$p" "$WORK/source/" || exit 2
done
mkdir -p "$WORK/source/locks" "$WORK/source/tasks"
for d in locks tasks; do
  printf 'PRIVATE workspace instructions for %s\n' "$d" > "$WORK/source/$d/README.md"
done
cp -pR "$WORK/source" "$WORK/migrated"
mkdir -p "$WORK/migrated/projects/mercury"
mv "$WORK/migrated/locks" "$WORK/migrated/tasks" "$WORK/migrated/projects/mercury/"

out="$(run "$ROOT/bin/mercury-package" classify --source "$WORK/source" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && ok classification-complete || no classification-complete "$out"
for d in locks tasks; do
  if printf '%s\n' "$out" | awk -F '\t' -v p="$d/README.md" '$1=="ship" && $2==p {found=1} END {exit !found}'; then
    no "workspace-$d-readme-is-private"
  else ok "workspace-$d-readme-is-private"; fi
  printf '%s\n' "$out" | awk -F '\t' -v p="templates/workspace/generic/$d/README.md" '$1=="ship" && $2==p {found=1} END {exit !found}' \
    && ok "canonical-$d-template-shipped" || no "canonical-$d-template-shipped"
done
out="$(run "$ROOT/bin/mercury-package" compare --source "$WORK/source" --reference "$WORK/migrated" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s\n' "$out" | grep -q 'COMPARE result=same' \
  && ok moving-workspace-documents-preserves-package || no moving-workspace-documents-preserves-package "$out"
printf 'Another private edit\n' >> "$WORK/source/locks/README.md"
out="$(run "$ROOT/bin/mercury-package" compare --source "$WORK/source" --reference "$WORK/migrated" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && ok private-edits-do-not-trigger-update || no private-edits-do-not-trigger-update "$out"
printf 'Changed application template\n' >> "$WORK/migrated/templates/workspace/generic/locks/README.md"
out="$(run "$ROOT/bin/mercury-package" compare --source "$WORK/source" --reference "$WORK/migrated" 2>&1)"; rc=$?
[ "$rc" -eq 1 ] && printf '%s\n' "$out" | grep -q 'templates/workspace/generic/locks/README.md' \
  && ok template-change-triggers-update || no template-change-triggers-update "$out"

out="$(run "$WORK/source/bin/mercury-init" "$WORK/home/.mercury" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && ok fresh-home-initializes || no fresh-home-initializes "$out"
out="$(run "$WORK/source/bin/mercury" add-project Docs "$WORK/repo" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && ok fresh-project-initializes || no fresh-project-initializes "$out"
for d in locks tasks; do
  cmp -s "$WORK/source/templates/workspace/generic/$d/README.md" "$WORK/home/.mercury/projects/docs/$d/README.md" \
    && ok "fresh-project-gets-$d-template" || no "fresh-project-gets-$d-template"
done
printf '%s passed, %s failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
