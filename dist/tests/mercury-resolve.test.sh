#!/usr/bin/env bash
# 2026-09-21T03:57:23.180920+00:00 — protocol_version: 1: numeric menu selector alignment.
# 2026-09-19 — protocol_version: 1: fixture state READMEs come from canonical templates.
# 2026-09-18T21:09:00-05:00 — protocol_version: 1: operational v2 coverage
# 2026-09-18 — protocol_version: 1: record-based operational fixtures
# 2026-09-18T20:26:51-05:00 — protocol_version: 1: new-project admission and retained recovery coverage
# 2026-09-18 — protocol_version: 1: S6b shared-default fixture/documentation alignment.
# 2026-09-11 — protocol_version: 1
# S3a (20260827-project-home-layout S3, first cut; task 20260909-easy-updates): ONE shared resolver
# (bin/mercury-resolve.sh, a sibling library located by BASH_SOURCE) gives every consumer the same three
# anchors — the running APP tree, the HOME root and the SELECTED COLLAB — with one precedence and one default;
# every internal delegation passes both names explicitly; emitted launches keep HOME=COLLAB (the layout split
# is S3b/S3c). Hermetic: temp HOME, disposable app copies (spaces in the path, symlinked entry points, a fake
# app whose tools only echo their binding), workspaces scaffolded by the real initializer; dry-run and
# read-only commands only; nothing may fall back to the real home.
set -uo pipefail
unset MERCURY_PROJECT MERCURY_REPO MERCURY_COLLAB MERCURY_HOME MERCURY_SOURCE_ROOT MERCURY_LIVE_DIR MERCURY_SESSION MERCURY_LAUNCH_ID MERCURY_IDENTITY_LINE
unset MERCURY_PROJECT_ID MERCURY_AGENT MERCURY_SEAT MERCURY_INCARNATION
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
TEST_SHELL="${MERCURY_TEST_OLDBASH:-bash}"
case "$TEST_SHELL" in */*) TEST_SHELL="$(cd "$(dirname "$TEST_SHELL")" && pwd)/$(basename "$TEST_SHELL")" ;; esac
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
pass=0 fail=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s\n  %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
H="$WORK/home"; mkdir -p "$H/.config/mercury" "$H/.local/bin" "$WORK/tmp" "$WORK/rA" "$WORK/rB" "$WORK/elsewhere" "$WORK/plain"
REG="$H/.config/mercury/projects.tsv"
# v2 records are the launch authority; explicit legacy bound-helper fixtures remain where tested.
env -u MERCURY_HOME -u MERCURY_COLLAB HOME="$H" MERCURY_SOURCE_ROOT="$ROOT" "$ROOT/bin/mercury-init" --layout v2 >/dev/null 2>&1
for pair in 'Alpha rA' 'Bravo rB'; do
  set -- $pair
  env -u MERCURY_HOME -u MERCURY_COLLAB HOME="$H" MERCURY_DISABLE_LOCAL_PROFILE=1 "$ROOT/bin/mercury" add-project "$1" "$WORK/$2" >/dev/null 2>&1
done
: > "$REG"

MERCURY_HOME="$H/root" MERCURY_COLLAB="$H/root" "$ROOT/bin/mercury-init" >/dev/null 2>&1
# a disposable copy of the app tree under a path WITH SPACES, and a symlink farm pointing into it
APP="$WORK/app with spaces"; mkdir -p "$APP/locks" "$APP/tasks"; cp -R "$ROOT/bin" "$ROOT/templates" "$ROOT/packaging" "$ROOT/tests" "$APP/"
for f in install.sh PROTOCOL_VERSION README.md STARTUP.md PROTOCOL.md .gitignore; do cp "$ROOT/$f" "$APP/$f" 2>/dev/null; done
LINKS="$WORK/links"; mkdir -p "$LINKS"; for t in mercury mercury-doctor mercury-session mercury-memory mercury-live; do ln -s "$APP/bin/$t" "$LINKS/$t"; done
# a fake app whose tools only report the binding they were given
FAKE="$WORK/fakeapp"; mkdir -p "$FAKE/bin"; cp -R "$ROOT/templates" "$FAKE/"
for t in mercury-doctor mercury-verify mercury-session mercurynew mercury-plan mercury-forensics mercury-memory mercury-live mercury-init mercury-recorder; do
  printf '#!/usr/bin/env bash\nprintf "ARM_ROUTED %s HOME=%%s COLLAB=%%s cwd=%%s args=%%s\\n" "${MERCURY_HOME-<unset>}" "${MERCURY_COLLAB-<unset>}" "$PWD" "$*"\n' "$t" > "$FAKE/bin/$t"; chmod +x "$FAKE/bin/$t"
done
cp "$ROOT/bin/mercury" "$FAKE/bin/mercury"; cp "$ROOT/bin/mercury-install-state.sh" "$ROOT/bin/mercury-workspace.sh" "$FAKE/bin/" 2>/dev/null; [ -f "$ROOT/bin/mercury-resolve.sh" ] && cp "$ROOT/bin/mercury-resolve.sh" "$FAKE/bin/"
mkdir -p "$FAKE/packaging"; cp "$ROOT/packaging/project-record.pl" "$FAKE/packaging/"
tmux_shim="$H/.local/bin/tmux"; printf '#!/usr/bin/env bash\nexit 0\n' > "$tmux_shim"; chmod +x "$tmux_shim"
base() { env -u MERCURY_HOME -u MERCURY_COLLAB -u MERCURY_PROJECT -u MERCURY_REPO -u MERCURY_SOURCE_ROOT -u TMUX HOME="$H" USER=tester TMPDIR="$WORK/tmp" PATH="$H/.local/bin:$PATH" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_PROJECTS_FILE="$REG" MERCURY_TELEMETRY_DISABLE=1 MERCURY_CLAUDE_BIN=/bin/true MERCURY_CODEX_BIN=/bin/true "$@"; }
snapshot() { (cd "$1" && find . -print 2>/dev/null | LC_ALL=C sort); }

# ---- R1: an explicit COLLAB without any marker routes a bound helper; an explicit COLLAB beats a poisoned HOME ----
# (S3b moved session archives to <collab>/sessions/; the routing contract under test is unchanged)
out="$(base MERCURY_COLLAB="$WORK/plain" "$TEST_SHELL" "$ROOT/bin/mercury-session" --dry-run archive 2>&1)"
printf '%s' "$out" | grep -q "dest=$WORK/plain/sessions/" && ok R1-explicit-collab-without-marker-routes || no R1-explicit-collab-without-marker-routes "$(printf '%s' "$out" | head -n 1)"
out="$(base MERCURY_HOME=/nonexistent/poisoned MERCURY_COLLAB="$H/.mercury/projects/alpha" "$TEST_SHELL" "$ROOT/bin/mercury-session" --dry-run archive 2>&1)"
printf '%s' "$out" | grep -q "dest=$H/.mercury/projects/alpha/sessions/" && ok R1-explicit-collab-beats-poisoned-home || no R1-explicit-collab-beats-poisoned-home "$(printf '%s' "$out" | head -n 1)"
[ ! -e /nonexistent ] && ok R1-poisoned-home-never-created || no R1-poisoned-home-never-created

# ---- R2: HOME != COLLAB != APP with an unrelated cwd: writes land only in the selected collab; both names propagate ----
before_root="$(snapshot "$H/root")"; before_app="$(snapshot "$APP")"
out="$(cd "$WORK/elsewhere" && base MERCURY_HOME="$H/root" MERCURY_COLLAB="$H/.mercury/projects/alpha" MERCURY_MEMORY_BIN="$ROOT/bin/mercury-memory" "$TEST_SHELL" "$ROOT/bin/mercury-memory" recall --packet --limit 1 fixture 2>&1)"; rc=$?
pkt="$(printf '%s\n' "$out" | tail -n 1)"
{ [ "$rc" -eq 0 ] && [ -f "$pkt" ] && case "$pkt" in "$H/.mercury/projects/alpha/state/recall/"*) true ;; *) false ;; esac && [ "$(snapshot "$H/root")" = "$before_root" ] && [ "$(snapshot "$APP")" = "$before_app" ]; } \
  && ok R2-write-lands-only-in-selected-collab || no R2-write-lands-only-in-selected-collab "rc=$rc pkt=[$pkt]"
out="$(cd "$WORK/elsewhere" && base MERCURY_HOME="$H/root" MERCURY_COLLAB="$H/.mercury/projects/alpha" MERCURY_SOURCE_ROOT="$FAKE" "$TEST_SHELL" "$FAKE/bin/mercury" memory recall fixture 2>&1)"
printf '%s' "$out" | grep -q "^ARM_ROUTED mercury-memory HOME=$H/root COLLAB=$H/.mercury/projects/alpha " && ok R2-launcher-arm-passes-root-and-collab-explicitly || no R2-launcher-arm-passes-root-and-collab-explicitly "$(printf '%s' "$out" | head -n 1)"

# ---- R3: bound command vs new selection: inherited env routes a bound helper, never picks the menu project ----
out="$(base MERCURY_HOME="$H/.mercury/projects/bravo" MERCURY_COLLAB="$H/.mercury/projects/bravo" MERCURY_SOURCE_ROOT="$FAKE" MERCURY_ATTACH=0 "$TEST_SHELL" "$FAKE/bin/mercury" --select 3 --dry-run 2>/dev/null)"
printf '%s\n' "$out" | grep -q "^collab=$H/.mercury/projects/alpha$" && ok R3-new-selection-ignores-inherited-binding || no R3-new-selection-ignores-inherited-binding "$(printf '%s\n' "$out" | grep '^collab=')"
out="$(base MERCURY_HOME="$H/.mercury/projects/bravo" MERCURY_COLLAB="$H/.mercury/projects/bravo" MERCURY_SOURCE_ROOT="$FAKE" "$TEST_SHELL" "$FAKE/bin/mercury" sessions 2>&1)"
printf '%s' "$out" | grep -q "^ARM_ROUTED mercury-session HOME=$H/.mercury/projects/bravo COLLAB=$H/.mercury/projects/bravo " && ok R3-bound-command-follows-inherited-binding || no R3-bound-command-follows-inherited-binding "$(printf '%s' "$out" | head -n 1)"

# ---- R4: every direct launcher arm and every transitive delegation passes BOTH names (root + collab) ----
arms_ok=1; arms_out=""
for spec in "doctor|mercury-doctor" "--check|mercury-verify" "sessions|mercury-session" "plan list|mercury-plan" "forensics status|mercury-forensics" "new --dry-run|mercurynew" "resume x|mercury-session" "memory verify|mercury-memory"; do
  cmd="${spec%%|*}"; want="${spec#*|}"
  # shellcheck disable=SC2086
  aout="$(base MERCURY_HOME="$H/root" MERCURY_COLLAB="$H/.mercury/projects/alpha" MERCURY_SOURCE_ROOT="$FAKE" "$TEST_SHELL" "$FAKE/bin/mercury" $cmd 2>&1)"
  printf '%s\n' "$aout" | grep -q "^ARM_ROUTED $want HOME=$H/root COLLAB=$H/.mercury/projects/alpha " || { arms_ok=0; arms_out="$arms_out [$cmd -> $(printf '%s' "$aout" | head -n 1 | cut -c1-100)]"; }
done
[ "$arms_ok" = 1 ] && ok R4-direct-arms-pass-both-names || no R4-direct-arms-pass-both-names "$arms_out"
# transitive: session -> doctor + memory; mercurynew refuses legacy archive/reset; plan -> live; doctor -> verify + memory; live region -> memory
t_ok=1; t_out=""
aout="$(base MERCURY_HOME="$H/root" MERCURY_COLLAB="$H/.mercury/projects/alpha" MERCURY_LIVE_DIR="$WORK/live4" MERCURY_DOCTOR_BIN="$FAKE/bin/mercury-doctor" MERCURY_MEMORY_BIN="$FAKE/bin/mercury-memory" "$TEST_SHELL" "$ROOT/bin/mercury-session" archive --name t 2>&1; cat "$H/.mercury/projects/alpha/sessions"/*-t/live/doctor.txt 2>/dev/null)"
printf '%s\n' "$aout" | grep -q "^ARM_ROUTED mercury-doctor HOME=$H/root COLLAB=$H/.mercury/projects/alpha " || { t_ok=0; t_out="$t_out [session->doctor: $(printf '%s' "$aout" | grep ARM_ROUTED | head -n 1 | cut -c1-100)]"; }
rm -rf "$H/.mercury/projects/alpha/sessions"
aout="$(base MERCURY_HOME="$H/root" MERCURY_COLLAB="$H/.mercury/projects/alpha" MERCURY_LIVE_DIR="$WORK/live4" MERCURY_SESSION_BIN="$FAKE/bin/mercury-session" "$TEST_SHELL" "$ROOT/bin/mercurynew" --dry-run 2>&1)"
{ printf '%s' "$aout" | grep -q 'would launch Mercury with --select 0'; } && ! printf '%s' "$aout" | grep -q ARM_ROUTED || { t_ok=0; t_out="$t_out [new refusal: $(printf '%s' "$aout" | head -n 1 | cut -c1-100)]"; }
aout="$(base MERCURY_HOME="$H/root" MERCURY_COLLAB="$H/.mercury/projects/alpha" MERCURY_LIVE_BIN="$FAKE/bin/mercury-live" "$TEST_SHELL" "$ROOT/bin/mercury-plan" pause fixture 2>&1)"
printf '%s\n' "$aout" | grep -q "^ARM_ROUTED mercury-live HOME=$H/root COLLAB=$H/.mercury/projects/alpha " || { t_ok=0; t_out="$t_out [plan->live: $(printf '%s' "$aout" | head -n 1 | cut -c1-100)]"; }
aout="$(base MERCURY_HOME="$H/root" MERCURY_COLLAB="$H/.mercury/projects/alpha" MERCURY_MEMORY_BIN="$FAKE/bin/mercury-memory" MERCURY_VERIFY_BIN="$FAKE/bin/mercury-verify" "$TEST_SHELL" "$ROOT/bin/mercury-doctor" 2>&1)"
{ [ "$(printf '%s\n' "$aout" | grep -c 'ARM_ROUTED')" -ge 1 ] && [ "$(printf '%s\n' "$aout" | grep 'ARM_ROUTED' | grep -vc "HOME=$H/root COLLAB=$H/.mercury/projects/alpha ")" -eq 0 ]; } || { t_ok=0; t_out="$t_out [doctor->memory/verify: $(printf '%s\n' "$aout" | grep ARM_ROUTED | head -n 2 | cut -c1-90 | tr '\n' '|')]"; }
FUNCS="$WORK/live-functions.sh"; awk '/^case /{exit} {print}' "$ROOT/bin/mercury-live" | sed 's/^set -euo pipefail/# neutralized/' > "$FUNCS"
aout="$(cd "$WORK" && env -i HOME="$H" PATH="$PATH" MERCURY_HOME="$H/root" MERCURY_COLLAB="$H/.mercury/projects/alpha" MERCURY_LIVE_DIR="$WORK/live4" MERCURY_MEMORY_BIN="$FAKE/bin/mercury-memory" MERCURY_MEMORY_RECALL_ON_TASK=1 bash -c 'source "$1" >/dev/null 2>&1; mkdir -p "$LIVE_DIR"; write_task_recall_packet "fixture summary"' _ "$FUNCS" 2>&1)"
printf '%s\n' "$aout" | grep -q "ARM_ROUTED mercury-memory HOME=$H/root COLLAB=$H/.mercury/projects/alpha " || { t_ok=0; t_out="$t_out [live->memory: $(printf '%s' "$aout" | head -n 1 | cut -c1-100)]"; }
[ "$t_ok" = 1 ] && ok R4-transitive-delegations-pass-both-names || no R4-transitive-delegations-pass-both-names "$t_out"

# ---- R5: spaces in the app path and symlinked entry points resolve the real app tree ----
out="$(base MERCURY_ATTACH=0 "$TEST_SHELL" "$LINKS/mercury" --select 3 --dry-run 2>/dev/null)"
printf '%s\n' "$out" | grep -q "^app=$APP$" && ok R5-symlinked-launcher-resolves-app-with-spaces || no R5-symlinked-launcher-resolves-app-with-spaces "$(printf '%s\n' "$out" | grep '^app=')"
out="$(base MERCURY_HOME="$H/.mercury/projects/alpha" MERCURY_COLLAB="$H/.mercury/projects/alpha" "$TEST_SHELL" "$LINKS/mercury-doctor" 2>&1)"; rc=$?
{ [ "$rc" -eq 0 ] && ! printf '%s' "$out" | grep -qi 'missing'; } && ok R5-symlinked-doctor-finds-siblings || no R5-symlinked-doctor-finds-siblings "rc=$rc $(printf '%s' "$out" | grep -i 'FAIL\|missing' | head -n 2 | tr '\n' ' ')"
out="$(base MERCURY_HOME="$H/.mercury/projects/alpha" MERCURY_COLLAB="$H/.mercury/projects/alpha" MERCURY_LIVE_DIR="$WORK/live5" MERCURY_DOCTOR_BIN="$FAKE/bin/mercury-doctor" MERCURY_MEMORY_BIN="$FAKE/bin/mercury-memory" "$TEST_SHELL" "$LINKS/mercury-session" --dry-run archive 2>&1)"
printf '%s' "$out" | grep -q "dest=$H/.mercury/projects/alpha/sessions/" && ok R5-symlinked-session-routes-collab || no R5-symlinked-session-routes-collab "$(printf '%s' "$out" | head -n 1)"

# ---- R6: the coordinator's extracted function region without the sibling library: explicit binding only, no guessed default ----
EXTRACT="$WORK/extract"; mkdir -p "$EXTRACT"; awk '/^case /{exit} {print}' "$ROOT/bin/mercury-live" | sed 's/^set -euo pipefail/# neutralized/' > "$EXTRACT/funcs.sh"
out="$(cd "$WORK" && env -i HOME="$H" PATH="$PATH" MERCURY_HOME="$H/.mercury/projects/alpha" MERCURY_COLLAB="$H/.mercury/projects/alpha" MERCURY_LIVE_DIR="$WORK/live6" bash -c 'source "$1" >/dev/null 2>&1 || exit 9; printf "COLLAB=%s\n" "$COLLAB"' _ "$EXTRACT/funcs.sh" 2>&1)"
[ "$out" = "COLLAB=$H/.mercury/projects/alpha" ] && ok R6-extraction-without-sibling-uses-explicit-binding || no R6-extraction-without-sibling-uses-explicit-binding "$out"
before_home="$(snapshot "$H")"
out="$(cd "$WORK" && env -i HOME="$H" PATH="$PATH" bash -c 'source "$1" >/dev/null 2>&1; printf "rc=%s COLLAB=%s\n" "$?" "${COLLAB-<unset>}"' _ "$EXTRACT/funcs.sh" 2>&1)"
{ printf '%s' "$out" | grep -q 'COLLAB=<unset>\|COLLAB=$' || printf '%s' "$out" | grep -qv "COLLAB=$H/collab"; } && ! printf '%s' "$out" | grep -q "COLLAB=$H/collab" && [ "$(snapshot "$H")" = "$before_home" ] \
  && ok R6-extraction-without-binding-guesses-no-default || no R6-extraction-without-binding-guesses-no-default "$out"

# ---- R7: resolving never writes; the recorder stays unbound without an explicit binding ----
before_home="$(snapshot "$H")"; before_app="$(snapshot "$APP")"
base MERCURY_ATTACH=0 "$TEST_SHELL" "$APP/bin/mercury" --select 3 --dry-run >/dev/null 2>&1
base MERCURY_HOME="$H/.mercury/projects/alpha" MERCURY_COLLAB="$H/.mercury/projects/alpha" "$TEST_SHELL" "$APP/bin/mercury-session" --dry-run archive >/dev/null 2>&1
base MERCURY_AGENT=codex MERCURY_HOME="$H/.mercury/projects/alpha" MERCURY_COLLAB="$H/.mercury/projects/alpha" "$TEST_SHELL" "$APP/bin/mercury" whoami >/dev/null 2>&1
{ [ "$(snapshot "$H")" = "$before_home" ] && [ "$(snapshot "$APP")" = "$before_app" ]; } && ok R7-resolving-writes-nothing || no R7-resolving-writes-nothing "$(diff <(printf '%s\n' "$before_home") <(snapshot "$H") | head -n 4 | tr '\n' ' ')"
out="$(base "$TEST_SHELL" "$APP/bin/mercury-recorder" status 2>&1)"
{ ! printf '%s' "$out" | grep -q "$H/collab\|$H/.mercury"; } && ok R7-recorder-stays-unbound-without-binding || no R7-recorder-stays-unbound-without-binding "$(printf '%s' "$out" | head -n 3 | tr '\n' ' ')"

# ---- R8: ONE default for every tool: source and installed apps both select $HOME/.mercury ----
out="$(base "$TEST_SHELL" "$APP/bin/mercury-session" --dry-run archive 2>&1)"
printf '%s' "$out" | grep -q "dest=$H/.mercury/sessions/" && ok R8-source-tree-default-is-dot-mercury || no R8-source-tree-default-is-dot-mercury "$(printf '%s' "$out" | head -n 1)"
INST="$WORK/installed app"; mkdir -p "$INST"; cp -R "$APP/bin" "$APP/templates" "$APP/packaging" "$INST/"; printf 'version: fixture\n' > "$INST/.mercury-install-root"
out="$(base "$TEST_SHELL" "$INST/bin/mercury-session" --dry-run archive 2>&1)"
printf '%s' "$out" | grep -q "dest=$H/.mercury/sessions/" && ok R8-installed-app-default-is-dot-mercury || no R8-installed-app-default-is-dot-mercury "$(printf '%s' "$out" | head -n 1)"
out="$(base "$TEST_SHELL" "$INST/bin/mercury-memory" recall --limit 1 fixture 2>&1; echo "rc=$?")"
{ ! printf '%s' "$out" | grep -q "$H/collab"; } && ok R8-installed-memory-default-is-dot-mercury || no R8-installed-memory-default-is-dot-mercury "$(printf '%s' "$out" | tail -n 2 | tr '\n' ' ')"

# ---- R9: the sibling library and the grep gate (every consumer sources it; no private defaults; both names on every prefix) ----
LIB="$ROOT/bin/mercury-resolve.sh"
if [ -f "$LIB" ]; then
  out="$(cd "$WORK" && env -i HOME="$H" PATH="$PATH" bash -c 'source "$1" && declare -F mercury_resolve >/dev/null && declare -F mercury_resolve_app >/dev/null && echo defined' _ "$LIB" 2>&1)"
  [ "$out" = defined ] && ok R9-library-sources-silently-and-defines-resolver || no R9-library-sources-silently-and-defines-resolver "$out"
  out="$(cd "$WORK/elsewhere" && env -i HOME="$H" PATH="$PATH" MERCURY_HOME="$H/root" MERCURY_COLLAB="$H/.mercury/projects/alpha" bash -c 'source "$1"; mercury_resolve; printf "%s|%s|%s\n" "$MERCURY_HOME_RESOLVED" "$COLLAB" "$MERCURY_APP_RESOLVED"' _ "$APP/bin/mercury-resolve.sh" 2>&1)"
  [ "$out" = "$H/root|$H/.mercury/projects/alpha|$APP" ] && ok R9-resolver-contract-root-collab-app || no R9-resolver-contract-root-collab-app "$out"
  out="$(cd "$WORK/elsewhere" && env -i HOME="$H" PATH="$PATH" bash -c 'source "$1"; mercury_resolve; printf "%s|%s\n" "$MERCURY_HOME_RESOLVED" "$COLLAB"' _ "$INST/bin/mercury-resolve.sh" 2>&1)"
  [ "$out" = "$H/.mercury|$H/.mercury" ] && ok R9-resolver-default-from-app-marker || no R9-resolver-default-from-app-marker "$out"
else
  no R9-library-present "missing $LIB"; no R9-resolver-contract-root-collab-app "missing $LIB"; no R9-resolver-default-from-app-marker "missing $LIB"
fi
CONSUMERS="bin/mercury bin/mercury-live bin/mercury-doctor bin/mercury-init bin/mercurynew bin/mercury-memory bin/mercury-session bin/mercury-package bin/mercury-verify bin/mercury-plan bin/mercury-release bin/mercury-update bin/mercury-recorder install.sh"
missing=""; for f in $CONSUMERS; do grep -q 'mercury-resolve.sh' "$ROOT/$f" || missing="$missing $f"; done
[ -z "$missing" ] && ok R9-every-consumer-sources-the-resolver || no R9-every-consumer-sources-the-resolver "$missing"
priv="$(cd "$ROOT" && grep -ln 'MERCURY_HOME:-\${MERCURY_COLLAB\|MERCURY_COLLAB:-\${MERCURY_HOME' $CONSUMERS 2>/dev/null | grep -v 'mercury-resolve.sh' | tr '\n' ' ')"
[ -z "$priv" ] && ok R9-no-private-default-outside-the-library || no R9-no-private-default-outside-the-library "$priv"
bare="$(cd "$ROOT" && grep -nE '(^|[^A-Za-z_])MERCURY_HOME="\$[A-Za-z_]*"' $CONSUMERS | grep -v 'MERCURY_COLLAB=' | grep -v 'transitional-exception' | tr '\n' ' ')"
[ -z "$bare" ] && ok R9-grep-gate-no-bare-home-prefix || no R9-grep-gate-no-bare-home-prefix "$(printf '%s' "$bare" | cut -c1-300)"

# ---- R10 (codex R1): the release SOURCE is the explicit HOME root, never the collab; overrides and unbound controls ----
mkrel() { # DIR NAME [bin-less] -> a fixture source root whose launcher reports which root ran, then stops (exit 23)
  local d="$1" n="$2" binless="${3:-}"; mkdir -p "$d/packaging/frozen-repo" "$d/bin"
  cp "$ROOT/packaging/frozen-repo/install.sh" "$ROOT/packaging/frozen-repo/pre-push" "$d/packaging/frozen-repo/" 2>/dev/null
  printf 'ship\tprefix\tbin/\tfixture\n' > "$d/packaging/manifest.tsv"
  if [ -z "$binless" ]; then printf '#!/usr/bin/env bash\nprintf "PKG-STATUS-%s %%s\\n" "$*"\nexit 23\n' "$n" > "$d/bin/mercury"; chmod +x "$d/bin/mercury"; else rm -rf "$d/bin"; fi
}
RA="$H/rootA"; RB="$H/rootB"; RC="$H/rootC"; mkrel "$RA" A; mkrel "$RB" B; mkrel "$RC" C; DIST="$WORK/dist"; mkdir -p "$DIST"; git -C "$DIST" init -q 2>/dev/null; git -C "$DIST" symbolic-ref HEAD refs/heads/main; printf 'fixture\n' > "$DIST/README.md"; git -C "$DIST" -c user.name=t -c user.email=t@t add README.md; git -C "$DIST" -c user.name=t -c user.email=t@t commit -qm fixture
rel() { base "$@" "$TEST_SHELL" "$ROOT/bin/mercury-release" --dry-run --dist "$DIST" 2>&1; }
out="$(rel MERCURY_HOME="$RA" MERCURY_COLLAB="$RB")"
printf '%s' "$out" | grep -q 'PKG-STATUS-A' && ! printf '%s' "$out" | grep -q 'PKG-STATUS-B' && ok R10-release-source-is-explicit-home-root || no R10-release-source-is-explicit-home-root "$(printf '%s' "$out" | grep -o 'PKG-STATUS-[A-C]\|source mercury missing[^:]*' | head -n 2 | tr '\n' ' ')"
mkrel "$RB" B binless
out="$(rel MERCURY_HOME="$RA" MERCURY_COLLAB="$RB")"
printf '%s' "$out" | grep -q 'PKG-STATUS-A' && ok R10-release-ignores-binless-collab || no R10-release-ignores-binless-collab "$(printf '%s' "$out" | head -n 1 | cut -c1-140)"
out="$(rel MERCURY_HOME="$RA" MERCURY_COLLAB="$RB" MERCURY_RELEASE_SOURCE="$RC")"
printf '%s' "$out" | grep -q 'PKG-STATUS-C' && ok R10-release-explicit-source-override-wins || no R10-release-explicit-source-override-wins "$(printf '%s' "$out" | head -n 1 | cut -c1-140)"
out="$(rel MERCURY_COLLAB="$RA")"
printf '%s' "$out" | grep -q 'PKG-STATUS-A' && ok R10-release-legacy-collab-only-fallback || no R10-release-legacy-collab-only-fallback "$(printf '%s' "$out" | head -n 1 | cut -c1-140)"
out="$(rel)"; rc=$?
{ [ "$rc" -ne 0 ] && ! printf '%s' "$out" | grep -q 'PKG-STATUS' && printf '%s' "$out" | grep -qi 'source'; } && ok R10-release-unbound-refuses-without-default || no R10-release-unbound-refuses-without-default "rc=$rc $(printf '%s' "$out" | head -n 1 | cut -c1-120)"
mkrel "$RB" B
out="$(base MERCURY_HOME="$RA" MERCURY_COLLAB="$RB" "$TEST_SHELL" "$ROOT/bin/mercury" release --dry-run --dist "$DIST" 2>&1)"
printf '%s' "$out" | grep -q 'PKG-STATUS-A' && ! printf '%s' "$out" | grep -q 'PKG-STATUS-B' && ok R10-launcher-release-arm-uses-home-root || no R10-launcher-release-arm-uses-home-root "$(printf '%s' "$out" | grep -o 'PKG-STATUS-[A-C]' | head -n 2 | tr '\n' ' ') $(printf '%s' "$out" | tail -n 1 | cut -c1-100)"

# ---- R11 (codex R2a): doctor --project changes the selected collab/runtime, never the supplied ROOT ----
aout="$(base MERCURY_HOME="$H/.mercury" MERCURY_COLLAB="$H/.mercury/projects/alpha" MERCURY_MEMORY_BIN="$FAKE/bin/mercury-memory" MERCURY_VERIFY_BIN="$FAKE/bin/mercury-verify" "$TEST_SHELL" "$ROOT/bin/mercury-doctor" --project Bravo 2>&1)"
{ [ "$(printf '%s\n' "$aout" | grep -c 'ARM_ROUTED')" -ge 1 ] && [ "$(printf '%s\n' "$aout" | grep 'ARM_ROUTED' | grep -vc "HOME=$H/.mercury COLLAB=$H/.mercury/projects/bravo ")" -eq 0 ] && printf '%s\n' "$aout" | grep -q "collab=$H/.mercury/projects/bravo"; } \
  && ok R11-doctor-project-keeps-root-selects-collab || no R11-doctor-project-keeps-root-selects-collab "$(printf '%s\n' "$aout" | grep 'ARM_ROUTED' | head -n 2 | cut -c1-100 | tr '\n' '|')"

# ---- R12 (codex R2b/c): symlinked entry points of plan, init and the installer resolve their real siblings ----
LINKS2="$WORK/links2"; mkdir -p "$LINKS2"; for t in mercury-plan mercury-init; do ln -s "$APP/bin/$t" "$LINKS2/$t"; done; ln -s "$APP/install.sh" "$LINKS2/install.sh"
out="$(base MERCURY_HOME="$H/cNew" MERCURY_COLLAB="$H/cNew" "$TEST_SHELL" "$LINKS2/mercury-init" --dry-run 2>&1)"; rc=$?
{ [ "$rc" -eq 0 ] && ! printf '%s' "$out" | grep -q 'No such file' && [ ! -e "$H/cNew" ]; } && ok R12-symlinked-init-finds-sibling-and-templates || no R12-symlinked-init-finds-sibling-and-templates "rc=$rc $(printf '%s' "$out" | head -n 1 | cut -c1-140)"
out="$(base MERCURY_HOME="$H/.mercury/projects/alpha" MERCURY_COLLAB="$H/.mercury/projects/alpha" "$TEST_SHELL" "$LINKS2/mercury-plan" init r12plan 2>&1)"; rc=$?
{ [ "$rc" -eq 0 ] && [ -f "$H/.mercury/projects/alpha/plans/r12plan.md" ]; } && ok R12-symlinked-plan-finds-template-in-app || no R12-symlinked-plan-finds-template-in-app "rc=$rc $(printf '%s' "$out" | head -n 1 | cut -c1-140)"
out="$(base MERCURY_HOME="$H/.mercury/projects/alpha" MERCURY_COLLAB="$H/.mercury/projects/alpha" MERCURY_LIVE_DIR="$WORK/live12" "$TEST_SHELL" "$LINKS2/mercury-plan" pause r12plan 2>&1)"
# the real engine answers (the plan is not active): a missing/unreachable engine prints a launcher error instead
printf '%s' "$out" | grep -q 'plan-ctl: no active plan' && ok R12-symlinked-plan-finds-engine-in-app || no R12-symlinked-plan-finds-engine-in-app "$(printf '%s' "$out" | head -n 1 | cut -c1-140)"
out="$(base "$TEST_SHELL" "$LINKS2/install.sh" --dry-run 2>&1)"
{ ! printf '%s' "$out" | grep -q 'No such file'; } && ok R12-symlinked-installer-finds-siblings || no R12-symlinked-installer-finds-siblings "$(printf '%s' "$out" | grep 'No such file' | head -n 1 | cut -c1-140)"

# ---- R13 (codex R3): the registration continuity note names THIS session's COLLAB, never the root ----
mkdir -p "$WORK/rG"
out="$(base MERCURY_HOME="$H/root" MERCURY_COLLAB="$H/.mercury/projects/alpha" MERCURY_PROJECT="$WORK/rA" MERCURY_REPO="$WORK/rA" "$TEST_SHELL" "$ROOT/bin/mercury" add-project Gamma "$WORK/rG" 2>&1)"; rc=$?
{ [ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q "in $H/.mercury/projects/alpha\." && ! printf '%s' "$out" | grep -q "in $H/root\."; } && ok R13-registration-note-names-session-collab || no R13-registration-note-names-session-collab "rc=$rc $(printf '%s' "$out" | grep -o 'Keep this session[^.]*\.' | head -n 1 | cut -c1-140)"

printf '\nresolve: %d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
