#!/usr/bin/env bash
# codex — 2026-09-22 — protocol_version: 1: multiple projects may share a repository.
# codex — 2026-09-18T18:20:56-05:00 — protocol_version: 1: F3 source host uses shared default.
# codex — 2026-09-18 — protocol_version: 1
# S5: actual copied homes and record repair. Every write stays in a private temporary HOME.
set -uo pipefail
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
TEST_SHELL="${MERCURY_TEST_OLDBASH:-bash}"
WORK="$(mktemp -d)"
# codex — 2026-09-21 — protocol_version: 1: never inspect the live host tmux server.
real_tmux="$(command -v tmux)"; mkdir -p "$WORK/tools"
printf '#!/bin/sh\nexec "%s" -S "%s" "$@"\n' "$real_tmux" "$WORK/tmux.sock" > "$WORK/tools/tmux"
chmod +x "$WORK/tools/tmux"; export PATH="$WORK/tools:$PATH"
trap '"$real_tmux" -S "$WORK/tmux.sock" kill-server 2>/dev/null || true; rm -rf "$WORK"' EXIT
A="$WORK/home A"; B="$WORK/home B"; HA="$A/.mercury"; HB="$B/.mercury"
mkdir -p "$A/repositories/portable" "$A/repositories/moved" "$B/repositories/portable" "$B/repos/repaired" "$B/repos/other"
pass=0 fail=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s\n  %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
run() { local h="$1" root; shift; if [ "$h" = "$A" ]; then root="$HA"; else root="$HB"; fi; env -i HOME="$h" PATH="$PATH" TMPDIR="$WORK" MERCURY_HOME="$root" MERCURY_COLLAB="$root" MERCURY_SOURCE_ROOT="$ROOT" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 "$TEST_SHELL" "$ROOT/bin/mercury" "$@"; }
ins() { env -i HOME="$B" PATH="$PATH" TMPDIR="$WORK" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 "$TEST_SHELL" "$ROOT/install.sh" --from-home "$HB" "$@"; }
field() { sed -n "s/^$2: //p" "$1/project.md" | head -n 1; }
snap() { perl -MFile::Find -MDigest::SHA=sha256_hex -e 'my $r=shift;my @o;find({no_chdir=>1,wanted=>sub{my $p=$File::Find::name;my @st=lstat($p);my $mode=sprintf("%04o",$st[2]&07777);my $n=substr($p,length($r));return if $n eq "/.mercury-home.lock"; if(-l $p){push @o,"$n $mode L ".readlink($p)}elsif(-f _){open my $f,"<",$p or die $!;binmode $f;local $/;push @o,"$n $mode F ".sha256_hex(<$f>)}else{push @o,"$n $mode D"}}},$r);print join("\n",sort @o)' "$1"; }
run "$A" init "$HA" --layout v2 > "$WORK/init.log" 2>&1 || { cat "$WORK/init.log"; exit 1; }
run "$A" add-project Portable "$A/repositories/portable" > "$WORK/register.log" 2>&1 || { cat "$WORK/register.log"; exit 1; }
run "$A" add-project Moved "$A/repositories/moved" > "$WORK/register.log" 2>&1 || { cat "$WORK/register.log"; exit 1; }
# Fixtures exercise literal locators, exact body/ledger preservation and every specified exclusion.
perl -i -pe 's{^repo_dir: .*}{repo_dir: \$HOME/repositories/portable}' "$HA/projects/portable/project.md"
printf '\n## User note\nretain-%s\n' "$$" >> "$HA/projects/moved/project.md"
mkdir -p "$HA/projects/moved/state/live" "$HA/projects/moved/notes" "$HA/.migrate/old" "$HA/local-profile"
printf '%s\n' "$$" > "$HA/projects/moved/state/live/mercury-live.pid"
printf 'foreign-runtime\n' > "$HA/projects/moved/state/live/launch.lock"
printf 'do not copy\n' > "$HA/.migrate/old/journal"; printf 'exit 99\n' > "$HA/local-profile/env"
printf 'native binding at %s\n' "$HA/projects/moved" > "$HA/projects/moved/state/native-ledger"
printf 'context-%s\n' "$$" > "$HA/projects/moved/notes/retained"
mkdir -p "$HA/projects/moved/state/live/launch.claim" "$HA/projects/moved/notes/empty directory"
printf 'pid: %s\n' "$$" > "$HA/projects/moved/state/live/launch.claim/claim"
ln -s retained "$HA/projects/moved/notes/context-link"
chmod 640 "$HA/projects/moved/notes/retained"
source_before="$(snap "$HA")"
rsync -a --exclude 'projects/*/state/live/' --exclude '.migrate/' --exclude 'local-profile/' "$HA/" "$HB/" || exit 1
[ ! -e "$HB/projects/moved/state/live" ] && [ ! -e "$HB/.migrate" ] && [ ! -e "$HB/local-profile" ] && ok P1-exclusions || no P1-exclusions
# Hide A's repo to model an unavailable source disk without deleting anything.
mv "$A/repositories/moved" "$A/repositories/moved-away"
before="$(snap "$HB")"
out="$(ins --dry-run 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(snap "$HB")" = "$before" ] && printf '%s' "$out" | grep -q needs-repo && ok P2-from-home-plan-zero-write || no P2-from-home-plan-zero-write "rc=$rc $out"
# A copied home outside the installed launcher default must be refused explicitly, not installed silently.
cp -pR "$HB" "$B/wrong-home"
before="$(snap "$B")"
out="$(env -i HOME="$B" PATH="$PATH" TMPDIR="$WORK" MERCURY_TELEMETRY_DISABLE=1 "$TEST_SHELL" "$ROOT/install.sh" --from-home "$B/wrong-home" --dry-run 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ "$(snap "$B")" = "$before" ] && printf '%s' "$out" | grep -q 'launcher' && ok P2b-wrong-launch-home-refused || no P2b-wrong-launch-home-refused "rc=$rc $out"
# codex — 2026-09-18 — protocol_version: 1: reviewer F-A/F-B regression cases.
# A state-only copied home needs an explicit application export, even for a plan.
mv "$HB/bin" "$WORK/copied-bin"; mv "$HB/packaging" "$WORK/copied-packaging"
for mode in plan confirm; do
 before="$(snap "$B")"
 if [ "$mode" = plan ]; then out="$(ins --dry-run 2>&1)"; else out="$(ins --install --confirm 2>&1)"; fi; rc=$?
 [ "$rc" -ne 0 ] && [ "$(snap "$B")" = "$before" ] && printf '%s' "$out" | grep -q 'application files.*--source' && ok "P2c-state-only-$mode-refused-zero-write" || no "P2c-state-only-$mode-refused-zero-write" "rc=$rc $out"
done
before="$(snap "$B")"; out="$(ins --source "$ROOT" --dry-run 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(snap "$B")" = "$before" ] && printf '%s' "$out" | grep -Fq "FROM_HOME_APPLICATION source=$ROOT" && ok P2d-explicit-application-plan || no P2d-explicit-application-plan "rc=$rc $out"
mv "$WORK/copied-bin" "$HB/bin"; mv "$WORK/copied-packaging" "$HB/packaging"
mkdir -p "$B/.local/share/mercury/versions/previous"
ln -s "$B/.local/share/mercury/versions/previous" "$B/.local/share/mercury/current"
before="$(snap "$B")"; out="$(ins --dry-run 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(snap "$B")" = "$before" ] && printf '%s' "$out" | grep -Fq "FROM_HOME_APPLICATION source=$HB" && printf '%s' "$out" | grep -q 'existing installation.*older.*--source' && ok P2e-existing-application-selection-visible || no P2e-existing-application-selection-visible "rc=$rc $out"
rm "$B/.local/share/mercury/current"
# The internal preparation is also tested directly so record behavior has fast, isolated failures.
out="$(env -i HOME="$B" PATH="$PATH" MERCURY_HOME="$HB" MERCURY_COLLAB="$HB" "$TEST_SHELL" "$ROOT/bin/mercury-project" prepare-home --confirm 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(field "$HB/projects/moved" state)" = needs-repo ] && [ "$(field "$HB/projects/portable" state)" = ready ] && ok P3-adopt-parks-only-missing || no P3-adopt-parks-only-missing "rc=$rc $out"
[ "$(field "$HB/projects/mercury" repo_dir)" = '$MERCURY_HOME' ] && [ "$(field "$HB/projects/portable" repo_dir)" = '$HOME/repositories/portable' ] && ok P4-locators || no P4-locators
cmp -s "$HA/projects/moved/notes/retained" "$HB/projects/moved/notes/retained" && cmp -s "$HA/projects/moved/state/native-ledger" "$HB/projects/moved/state/native-ledger" && ok P5-context-and-historical-bindings || no P5-context-and-historical-bindings
before="$(snap "$HB")"; out="$(run "$B" doctor --all 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(snap "$HB")" = "$before" ] && printf '%s' "$out" | grep -q 'needs-repo.*project set moved repo' && ok P6-doctor-all-read-only-action || no P6-doctor-all-read-only-action "rc=$rc $out"
created="$(field "$HB/projects/moved" created)"; sed '1,/^$/d' "$HB/projects/moved/project.md" > "$WORK/body"
out="$(run "$B" project set moved repo "$B/repos/repaired" 2>&1)"; rc=$?
sed '1,/^$/d' "$HB/projects/moved/project.md" > "$WORK/body-after"
[ "$rc" -eq 0 ] && [ "$(field "$HB/projects/moved" state)" = ready ] && [ "$(field "$HB/projects/moved" created)" = "$created" ] && cmp -s "$WORK/body" "$WORK/body-after" && ok P7-repair-same-record-body || no P7-repair-same-record-body "rc=$rc $out"
before="$(snap "$HB")"; out="$(run "$B" project set moved repo "$B/repos/repaired" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(snap "$HB")" = "$before" ] && ok P8-idempotent-repair || no P8-idempotent-repair "rc=$rc $out"
for kind in missing nested id; do
 case "$kind" in missing) id=moved; path="$B/absent";; nested) id=moved; path="$HB/projects/portable";; id) id=../escape; path="$B/repos/other";; esac
 before="$(snap "$HB")"; out="$(run "$B" project set "$id" repo "$path" 2>&1)"; rc=$?
 [ "$rc" -ne 0 ] && [ "$(snap "$HB")" = "$before" ] && ok "P9-refuse-$kind-zero-write" || no "P9-refuse-$kind-zero-write" "rc=$rc $out"
done
mkdir -p "$HB/projects/moved/state/live"; printf '%s\n' "$$" > "$HB/projects/moved/state/live/mercury-live.pid"
before="$(snap "$HB")"; out="$(run "$B" project set moved repo "$B/repos/other" 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ "$(snap "$HB")" = "$before" ] && ok P10-no-live-rebind || no P10-no-live-rebind "rc=$rc $out"
rm -rf "$HB/projects/moved/state/live"
# Fail actual record publication: original record/context retained, retry succeeds.
mkdir -p "$B/.local/bin"; real_perl="$(command -v perl)"
printf '#!/usr/bin/env bash\nfor arg in "$@"; do case "$arg" in *"# S5 publish"*) : > "$S5_GATE"; exit 73;; esac; done\nexec "%s" "$@"\n' "$real_perl" > "$B/.local/bin/perl"; chmod +x "$B/.local/bin/perl"
before="$(snap "$HB")"; out="$(env -i HOME="$B" PATH="$PATH" MERCURY_HOME="$HB" MERCURY_COLLAB="$HB" MERCURY_DISABLE_LOCAL_PROFILE=1 S5_GATE="$WORK/gate" "$TEST_SHELL" "$ROOT/bin/mercury" project set moved repo "$B/repos/other" 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ -f "$WORK/gate" ] && [ "$(snap "$HB")" = "$before" ] && ok P11-publication-failure-retains || no P11-publication-failure-retains "rc=$rc $out"
rm "$B/.local/bin/perl"
out="$(run "$B" project set moved repo "$B/repos/other" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && ok P12-retry || no P12-retry "$out"
[ "$(snap "$HA")" = "$source_before" ] && ok P13-source-context-unchanged || no P13-source-context-unchanged
# A valid header-only record and unknown metadata remain repairable and byte-preserved.
cp "$HB/projects/moved/project.md" "$WORK/with-body"
sed '/^$/,$d' "$WORK/with-body" > "$HB/projects/moved/project.md"
printf 'custom_key: preserve this exactly\n' >> "$HB/projects/moved/project.md"
out="$(run "$B" project set moved repo "$B/repos/repaired" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && grep -qx 'custom_key: preserve this exactly' "$HB/projects/moved/project.md" && ok P13b-header-only-record || no P13b-header-only-record "rc=$rc $out"
sed '/^repo_dir:/d; s/^state:.*/state: needs-repo/' "$HB/projects/moved/project.md" > "$WORK/no-repo"
cp "$WORK/no-repo" "$HB/projects/moved/project.md"
out="$(run "$B" project set moved repo "$B/repos/other" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(field "$HB/projects/moved" state)" = ready ] && [ -n "$(field "$HB/projects/moved" repo_dir)" ] && ok P13c-needs-repo-without-locator || no P13c-needs-repo-without-locator "rc=$rc $out"
cp "$WORK/with-body" "$HB/projects/moved/project.md"
# Doctor detects path problems without rewriting records or stopping at the first missing repository.
cp "$HB/projects/moved/project.md" "$WORK/doctor-record"
S5_DUP="$B/repositories/portable" perl -i -pe 's/^repo_dir:.*/repo_dir: $ENV{S5_DUP}/' "$HB/projects/moved/project.md"
before="$(snap "$HB")"; out="$(run "$B" doctor --all 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(snap "$HB")" = "$before" ] && ! printf '%s' "$out" | grep -q 'records.duplicate' && ok P13d-doctor-shared-repo || no P13d-doctor-shared-repo "rc=$rc $out"
cp "$WORK/doctor-record" "$HB/projects/moved/project.md"
mv "$B/repos/other" "$B/repos/other-away"
before="$(snap "$HB")"; out="$(run "$B" doctor --all 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(snap "$HB")" = "$before" ] && printf '%s' "$out" | grep -q 'resolution=missing.*project set moved repo' && printf '%s' "$out" | grep -q 'record.portable' && ok P13e-doctor-missing-ready || no P13e-doctor-missing-ready "rc=$rc $out"
mv "$B/repos/other-away" "$B/repos/other"
# A malformed destination refuses before installation creates an app or changes context.
cp "$HB/projects/moved/project.md" "$WORK/saved-record"
printf 'state: ready\n' | cat - "$WORK/saved-record" > "$HB/projects/moved/project.md"
before="$(snap "$B")"; out="$(ins --install --confirm --version malformed 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ "$(snap "$B")" = "$before" ] && ok P14-invalid-destination-zero-write || no P14-invalid-destination-zero-write "rc=$rc $out"
cp "$WORK/saved-record" "$HB/projects/moved/project.md"
# Real source-home -> verified package -> immutable installed version, using all production commands.
# This can be disabled only for quick local iteration; acceptance runs leave it enabled.
if [ "${MERCURY_TEST_SKIP_INSTALL:-0}" != 1 ]; then
 # Return one record to a valid missing-repo source state so the REAL installer must park it.
 S5_MISSING="$B/unavailable-repo" perl -i -pe 's/^repo_dir:.*/repo_dir: $ENV{S5_MISSING}/' "$HB/projects/moved/project.md"
 cp "$HB/projects/moved/project.md" "$WORK/pre-install-record"
 perl -i -pe 's/^state:.*/state: needs-repo/' "$HB/projects/moved/project.md"
 before="$(snap "$HB")"
 cp "$WORK/pre-install-record" "$HB/projects/moved/project.md"
 out="$(ins --install --confirm --version portable > "$WORK/install.log" 2>&1)"; rc=$?
 if [ "$rc" -eq 0 ] && [ -x "$B/.local/bin/mercury" ] && [ "$(snap "$HB")" = "$before" ]; then ok P15-real-from-home-install
 else no P15-real-from-home-install "rc=$rc $(cat "$WORK/install.log")"; fi
 out="$(env -i HOME="$B" PATH="$PATH" MERCURY_HOME="$HB" MERCURY_COLLAB="$HB" MERCURY_DISABLE_LOCAL_PROFILE=1 "$B/.local/bin/mercury" doctor --all 2>&1)"; rc=$?
 [ "$rc" -eq 0 ] && printf '%s' "$out" | grep -q 'record.portable' && ok P16-installed-doctor || no P16-installed-doctor "rc=$rc $out"
 [ ! -e "$B/.local/share/mercury/versions/portable/projects" ] && cmp -s "$HB/projects/moved/state/native-ledger" "$HA/projects/moved/state/native-ledger" && ok P17-installed-app-separate-from-context || no P17-installed-app-separate-from-context
 # Installed fresh launch selection must use the transferred destination without inherited bindings.
 for select in 2 3; do
  if [ "$select" = 2 ]; then id=mercury; binding=self; else id=portable; binding=project; fi
  out="$(env -i HOME="$B" PATH="$PATH" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 "$B/.local/bin/mercury" --select "$select" --dry-run 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && printf '%s\n' "$out" | grep -Fx "collab=$HB/projects/$id" && printf '%s\n' "$out" | grep -Fx "binding=$binding" && ok "P17b-installed-launch-$binding" || no "P17b-installed-launch-$binding" "rc=$rc $out"
 done
 # Reuse the verified app payload for installer failure/retry without another build. All fixture copies
 # remain under WORK; the installed candidate is never edited.
 cp -pR "$B/.local/share/mercury/versions/portable" "$WORK/export"
 rm -f "$WORK/export/.mercury-install-root"
 cp "$WORK/export/bin/mercury-doctor" "$WORK/doctor-original"
 { head -n 1 "$WORK/doctor-original"; printf 'exit 71 # S5 candidate-health failure fixture\n'; tail -n +2 "$WORK/doctor-original"; } > "$WORK/export/bin/mercury-doctor"
 perl -i -pe 's/^state:.*/state: ready/' "$HB/projects/moved/project.md"
 cp "$HB/projects/moved/project.md" "$WORK/before-failed-install"
 perl -i -pe 's/^state:.*/state: needs-repo/' "$HB/projects/moved/project.md"
 expected="$(snap "$HB")"; cp "$WORK/before-failed-install" "$HB/projects/moved/project.md"
 oldcurrent="$(readlink "$B/.local/share/mercury/current")"
 ins --install --confirm --source "$WORK/export" --version bad-health > "$WORK/bad-health.log" 2>&1; rc=$?
 [ "$rc" -ne 0 ] && [ "$(field "$HB/projects/moved" state)" = needs-repo ] && [ "$(snap "$HB")" = "$expected" ] && [ "$(readlink "$B/.local/share/mercury/current")" = "$oldcurrent" ] && [ ! -e "$B/.local/share/mercury/versions/bad-health" ] && ok P18-install-failure-retains-preparation-and-context || no P18-install-failure-retains-preparation-and-context "rc=$rc $(tail -n 10 "$WORK/bad-health.log")"
 cp -p "$WORK/doctor-original" "$WORK/export/bin/mercury-doctor"
 mv "$HB/bin" "$WORK/state-only-bin"; mv "$HB/packaging" "$WORK/state-only-packaging"
 ins --install --confirm --source "$WORK/export" --version recovered > "$WORK/recovered.log" 2>&1; rc=$?
 mv "$WORK/state-only-bin" "$HB/bin"; mv "$WORK/state-only-packaging" "$HB/packaging"
 [ "$rc" -eq 0 ] && [ "$(snap "$HB")" = "$expected" ] && ok P19-install-retry || no P19-install-retry "rc=$rc $(tail -n 8 "$WORK/recovered.log")"
 out="$(run "$B" project set moved repo "$B/repos/repaired" 2>&1)"; rc=$?
 out="$(env -i HOME="$B" PATH="$PATH" MERCURY_HOME="$HB" MERCURY_COLLAB="$HB/projects/moved" MERCURY_PROJECT_ID=moved MERCURY_PROJECT_NAME=Old MERCURY_PROJECT="$A/repositories/moved" MERCURY_AGENT=codex MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 "$B/.local/bin/mercury" whoami 2>&1)"; rc2=$?
 [ "$rc" -eq 0 ] && [ "$rc2" -eq 0 ] && printf '%s\n' "$out" | grep -Fx "repo=$B/repos/repaired" && printf '%s\n' "$out" | grep -Fx "collab=$HB/projects/moved" && ok P20-destination-identity-ignores-old-repo || no P20-destination-identity-ignores-old-repo "rc=$rc/$rc2 $out"
fi
printf '\nportability: %d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
