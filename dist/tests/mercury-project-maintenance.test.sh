#!/usr/bin/env bash
# codex — 2026-09-18 — protocol_version: 1
# Same-record repair respects bound/custom sessions, runtime admission, modes and pending states.
set -uo pipefail
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
TEST_SHELL="${MERCURY_TEST_OLDBASH:-bash}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
H="$WORK/home"; R="$H/.mercury"; C="$R/projects/example"; mkdir -p "$C" "$R/projects/mercury" "$H/old" "$H/new" "$WORK/shim"
printf 'protocol_version: 1\nlayout: 2\n' > "$R/.mercury-home"
record() { printf 'protocol_version: 1\nrecord: project\nproject_id: %s\nproject_name: %s\nstate: ready\nrepo_dir: %s\ncreated: 2026-01-01T00:00:00Z\ncreated_by: init\nfinalized: 2026-01-01T00:00:00Z\nunknown_key: exact value\n\n# Body\nkeep me\n' "$1" "$1" "$2" > "$R/projects/$1/project.md"; }
record mercury '$MERCURY_HOME'; record example "$H/old"
cp "$C/project.md" "$WORK/original"
pass=0 fail=0
ok(){ printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no(){ printf 'FAIL %s\n  %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
run(){ env -i HOME="$H" PATH="$WORK/shim:$PATH" MERCURY_HOME="$R" MERCURY_COLLAB="$C" "$@" "$TEST_SHELL" "$ROOT/bin/mercury-project" set example repo "$H/new"; }
# A valid bound pane is evidence of the current binding even without a coordinator pid.
out="$(run MERCURY_AGENT=codex MERCURY_LAUNCH_ID=fixture MERCURY_SESSION=custom 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && cmp -s "$C/project.md" "$WORK/original" && ok M1-bound-pane-refused || no M1-bound-pane-refused "rc=$rc $out"
cp "$WORK/original" "$C/project.md"
cat > "$WORK/shim/tmux" <<'SH'
#!/usr/bin/env bash
case "$1" in
 has-session) exit 1;;
 list-sessions) echo operator-custom-session;;
 show-environment) printf 'MERCURY_COLLAB=%s\n' "$MTEST_COLLAB";;
esac
SH
chmod +x "$WORK/shim/tmux"
out="$(run MTEST_COLLAB="$C" 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && cmp -s "$C/project.md" "$WORK/original" && ok M2-custom-session-refused || no M2-custom-session-refused "rc=$rc $out"
cp "$WORK/original" "$C/project.md"
out="$(run MTEST_COLLAB="$WORK/foreign" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && ok M3-foreign-session-does-not-block || no M3-foreign-session-does-not-block "rc=$rc $out"
rm "$WORK/shim/tmux"; cp "$WORK/original" "$C/project.md"
mkdir -p "$C/state/live"
# Hold an already-admitted launch's runtime lock. Repair must refuse and retain the original.
perl -MFcntl=:flock -e 'open my $f,">",$ARGV[0] or die $!; flock($f,LOCK_EX) or die $!;open my $g,">",$ARGV[1] or die $!; close $g;sleep 10' "$C/state/live/launch.lock" "$WORK/held" & holder=$!
n=0; while [ ! -f "$WORK/held" ] && [ "$n" -lt 100 ]; do sleep .02; n=$((n+1)); done
out="$(run 2>&1)"; rc=$?
[ -f "$WORK/held" ] && [ "$rc" -ne 0 ] && cmp -s "$C/project.md" "$WORK/original" && ok M4-admitted-launch-refused || no M4-admitted-launch-refused "rc=$rc $out"
kill "$holder" 2>/dev/null; wait "$holder" 2>/dev/null
# Idle archived repair preserves its state, unknown key, body and file mode.
perl -i -pe 's/^state:.*/state: archived/' "$C/project.md"; chmod 640 "$C/project.md"
out="$(run 2>&1)"; rc=$?
mode="$(perl -e 'printf "%04o",(stat($ARGV[0]))[2]&07777' "$C/project.md")"
[ "$rc" -eq 0 ] && [ "$mode" = 0640 ] && grep -qx 'state: archived' "$C/project.md" && grep -qx 'unknown_key: exact value' "$C/project.md" && grep -qx 'keep me' "$C/project.md" && ok M5-archived-metadata-mode-preserved || no M5-archived-metadata-mode-preserved "rc=$rc mode=$mode $out"
printf '\nproject-maintenance: %d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
