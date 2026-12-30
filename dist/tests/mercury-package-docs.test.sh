#!/usr/bin/env bash
# 2026-09-19 — protocol_version: 1: workspace documents must not change the application ship-set.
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
mkdir -p "$WORK/source/skills/example"
printf 'private global instructions\n' >"$WORK/source/skills/example/SKILL.md"
cp -pR "$WORK/source" "$WORK/migrated"
mkdir -p "$WORK/migrated/projects/mercury"
mv "$WORK/migrated/locks" "$WORK/migrated/tasks" "$WORK/migrated/projects/mercury/"

out="$(run "$ROOT/bin/mercury-package" classify --source "$WORK/source" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && ok classification-complete || no classification-complete "$out"
printf '%s\n' "$out" | awk -F '\t' '$1=="local-state" && $2=="skills/example/SKILL.md" {found=1} END {exit !found}' \
  && ok global-skills-stay-private || no global-skills-stay-private ""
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

# Discovery keeps a persistent kernel lock in the source home. It is local state,
# must survive packaging unchanged, and must not make an otherwise valid update unverifiable.
out="$(run "$ROOT/bin/mercury-package" prepare --source "$WORK/source" --output "$WORK/prepared" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && ok discovery-baseline-installation-prepared || no discovery-baseline-installation-prepared "$out"
lock="$WORK/source/.discovery.lock"
printf 'discovery lock sentinel\n' > "$lock"
lock_inode="$(perl -e 'print((lstat($ARGV[0]))[1])' "$lock")"
for manifest in packaging/manifest.tsv templates/workspace/generic/packaging/manifest.tsv; do
  out="$(run "$ROOT/bin/mercury-package" classify --source "$WORK/source" --manifest "$WORK/source/$manifest" 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && printf '%s\n' "$out" | awk -F '\t' '$1=="local-state" && $2==".discovery.lock" {found=1} END {exit !found}' \
    && ok "discovery-lock-local-state-$manifest" || no "discovery-lock-local-state-$manifest" "$out"
done
out="$(run "$ROOT/bin/mercury-package" compare --source "$WORK/source" --reference "$WORK/migrated" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s\n' "$out" | grep -q 'COMPARE result=same' \
  && ok discovery-lock-does-not-trigger-update || no discovery-lock-does-not-trigger-update "$out"
out="$(run "$ROOT/bin/mercury-package" prepare --source "$WORK/source" --output "$WORK/prepared-with-lock" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$WORK/prepared-with-lock/bin/mercury" ] && [ ! -e "$WORK/prepared-with-lock/.discovery.lock" ] \
  && ok discovery-lock-excluded-from-installation || no discovery-lock-excluded-from-installation "$out"
out="$(run "$ROOT/bin/mercury-package" status --source "$WORK/source" --installed "$WORK/prepared" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s\n' "$out" | grep -q 'STATUS result=up-to-date' \
  && ok discovery-lock-does-not-refuse-source-update || no discovery-lock-does-not-refuse-source-update "$out"
[ "$(cat "$lock")" = 'discovery lock sentinel' ] && [ "$(perl -e 'print((lstat($ARGV[0]))[1])' "$lock")" = "$lock_inode" ] \
  && ok discovery-lock-content-and-inode-preserved || no discovery-lock-content-and-inode-preserved
# Only the exact known runtime file is exempt; nearby unknown files still fail closed.
printf 'unclassified\n' > "$WORK/source/.discovery.lock.extra"
out="$(run "$ROOT/bin/mercury-package" status --source "$WORK/source" --installed "$WORK/migrated" 2>&1)"; rc=$?
[ "$rc" -eq 3 ] && printf '%s\n' "$out" | grep -q 'UNCLASSIFIED.*\.discovery.lock.extra' \
  && ok discovery-lock-lookalike-refused || no discovery-lock-lookalike-refused "$out"
rm "$WORK/source/.discovery.lock.extra"
rm "$lock"

# The agent scheduler also keeps a local lock inside the source home. Exclude only
# this known file, preserve its inode, and retain refusal of nearby unknown state.
mkdir -p "$WORK/source/.claude"
scheduler_lock="$WORK/source/.claude/scheduled_tasks.lock"
printf 'private scheduler lock sentinel\n' > "$scheduler_lock"
scheduler_inode="$(perl -e 'print((lstat($ARGV[0]))[1])' "$scheduler_lock")"
for manifest in packaging/manifest.tsv templates/workspace/generic/packaging/manifest.tsv; do
  out="$(run "$ROOT/bin/mercury-package" classify --source "$WORK/source" --manifest "$WORK/source/$manifest" 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && printf '%s\n' "$out" | awk -F '\t' '$1=="local-state" && $2==".claude/scheduled_tasks.lock" {found=1} END {exit !found}' \
    && ok "scheduler-lock-local-state-$manifest" || no "scheduler-lock-local-state-$manifest" "$out"
done
out="$(run "$ROOT/bin/mercury-package" compare --source "$WORK/source" --reference "$WORK/migrated" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s\n' "$out" | grep -q 'COMPARE result=same' \
  && ok scheduler-lock-does-not-trigger-update || no scheduler-lock-does-not-trigger-update "$out"
out="$(run "$ROOT/bin/mercury-package" prepare --source "$WORK/source" --output "$WORK/prepared-with-scheduler" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -f "$WORK/prepared-with-scheduler/bin/mercury" ] && [ ! -e "$WORK/prepared-with-scheduler/.claude" ] \
  && ok scheduler-lock-excluded-from-installation || no scheduler-lock-excluded-from-installation "$out"
out="$(run "$ROOT/bin/mercury-package" status --source "$WORK/source" --installed "$WORK/prepared" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && printf '%s\n' "$out" | grep -q 'STATUS result=up-to-date' \
  && ok scheduler-lock-does-not-refuse-source-update || no scheduler-lock-does-not-refuse-source-update "$out"
[ "$(cat "$scheduler_lock")" = 'private scheduler lock sentinel' ] && [ "$(perl -e 'print((lstat($ARGV[0]))[1])' "$scheduler_lock")" = "$scheduler_inode" ] \
  && ok scheduler-lock-content-and-inode-preserved || no scheduler-lock-content-and-inode-preserved
for nearby in scheduled_tasks.lock.extra settings.json; do
  printf 'unclassified private state\n' > "$WORK/source/.claude/$nearby"
  out="$(run "$ROOT/bin/mercury-package" status --source "$WORK/source" --installed "$WORK/prepared" 2>&1)"; rc=$?
  [ "$rc" -eq 3 ] && printf '%s\n' "$out" | grep -Fq "UNCLASSIFIED" && printf '%s\n' "$out" | grep -Fq ".claude/$nearby" \
    && ok "scheduler-nearby-file-refused-$nearby" || no "scheduler-nearby-file-refused-$nearby" "$out"
  out="$(run "$ROOT/bin/mercury-package" classify --source "$WORK/source" --manifest "$WORK/source/templates/workspace/generic/packaging/manifest.tsv" 2>&1)"; rc=$?
  [ "$rc" -ne 0 ] && printf '%s\n' "$out" | awk -F '\t' -v p=".claude/$nearby" '$1=="UNCLASSIFIED" && $2==p {found=1} END {exit !found}' \
    && ok "scheduler-template-nearby-file-refused-$nearby" || no "scheduler-template-nearby-file-refused-$nearby" "$out"
  rm "$WORK/source/.claude/$nearby"
done
rm "$scheduler_lock"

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
[ "$fail" -eq 0 ] || exit 1
exec python3 "$ROOT/tests/fixtures/package-classification.py" "$ROOT"
