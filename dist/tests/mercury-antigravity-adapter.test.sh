#!/usr/bin/env bash
# 2026-12-12 — protocol_version: 1: Antigravity CLI adapter launch pieces (agentchange S3b).
# SHIPPED hermetic test. Stubs only: never runs a real agy, never signs in, never reads credentials.
# Proves:
#   A  the registry row (kind antigravity, participant antigravity, glyph `>`, process agy) loads in the shell and
#      Perl readers; process matching; D1 duplicate glyphs refused as a whole by both readers;
#   B  an antigravity pane is never ready for automatic input and never "interruptible" in S3b (no qualified
#      configuration exists: S3a part 2), while claude/codex readiness is unchanged; the launch boundary still
#      refuses a roster that seats antigravity (activation.pl scope);
#   C  the finite MERCURY_ANTIGRAVITY_FLAGS table (agy 1.5.29 Q2): allowed options, values, every refused form;
#   D  launch argv composition: D2 bypass default, Operator --mode kept, fresh-only, process-local update switch;
#   E  preflight: every result, scrubbed environment, the update switch reaching agy, `--version` alone;
#   F  executable identity recheck: same / swapped / rewritten / removed;
#   G  bin resolution in bin/mercury: generic default and override, trusted profile refusal, the default pair
#      untouched; the suite gates publication.
set -uo pipefail
unset MERCURY_PROJECT MERCURY_REPO MERCURY_COLLAB MERCURY_HOME MERCURY_AGENT MERCURY_LAUNCH_ID
ROOT="${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
LIVE_SRC="$ROOT/bin/mercury-live"; LAUNCHER="$ROOT/bin/mercury"
KINDS_PL="$ROOT/packaging/agent-kinds.pl"; FLAGS_PL="$ROOT/packaging/antigravity-flags.pl"; PRE_PL="$ROOT/packaging/antigravity-preflight.pl"
TEST_SHELL="${MERCURY_TEST_OLDBASH:-bash}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
pass=0 fail=0
ok() { pass=$((pass+1)); printf 'PASS %s\n' "$1"; }
no() { fail=$((fail+1)); printf 'FAIL %s%s\n' "$1" "${2:+ -- $2}"; }
t() { if eval "$2"; then ok "$1"; else no "$1" "${3:-}"; fi; }

H="$WORK/home"; C="$WORK/collab"; mkdir -p "$H" "$C/state" "$C/log" "$WORK/live"
FUNCS="$WORK/live-functions.sh"
awk 'index($0, "case \"${1:-run}\"")==1 { exit } { print }' "$LIVE_SRC" | sed 's/^set -euo pipefail/# neutralized/' > "$FUNCS"
run_live() { # FUNCTIONS SCRIPT [ROSTER-ROWS]
  env -i HOME="$H" PATH="$PATH" LANG=C.UTF-8 LC_ALL=C.UTF-8 MERCURY_HOME="$C" MERCURY_COLLAB="$C" \
    MERCURY_LIVE_DIR="$WORK/live" MTEST_WORK="$WORK" MTEST_ROSTER="${3:-}" "$TEST_SHELL" -c '
      set -u; source "$1" >/dev/null 2>&1
      rm -f "$MERCURY_LIVE_DIR/roster.snapshot"
      if [ -n "$MTEST_ROSTER" ]; then ROSTER_ONESHOT_TEXT="$MTEST_ROSTER"; fi
      CAPTURE="$MTEST_WORK/screen.txt"; SENDLOG="$MTEST_WORK/sends"; : > "$SENDLOG"
      tmux() { case "$1" in display-message) printf "0\n";; capture-pane) cat "$CAPTURE";; send-keys) printf "%s\n" "$*" >> "$SENDLOG";; *) :;; esac; }
      screen() { printf "%s\n" "$@" > "$CAPTURE"; }
      ready() { pane_ready_for_auto_input fixture-pane "$@"; printf "rc=%s reason=%s\n" "$?" "$PANE_READY_REASON"; }
      eval "$2"
    ' _ "$1" "$2" 2>&1
}
perl_load() { perl -e 'require $ARGV[0]; my ($k,$e)=MercuryAgentKinds::load_live($ARGV[1]); if($k){print join(",",map {"$_=".MercuryAgentKinds::participant_kind($k,$k->{$_}{participant})} sort keys %$k),"\n"}else{print "REFUSED $e\n"}' "$KINDS_PL" "$1" 2>&1; }
pmatch() { perl -e 'require $ARGV[0]; my ($k)=MercuryAgentKinds::load_live($ARGV[1]); print MercuryAgentKinds::process_matches($k,$ARGV[2],$ARGV[3]) ? "yes" : "no"' "$KINDS_PL" "$LIVE_SRC" "$1" "$2"; }

# ---- A: registry ----
out="$(run_live "$FUNCS" 'agent_kinds_load && printf "list=%s\n" "$AGENT_KINDS_LIST"; kind_get g antigravity glyph && printf "glyph=%s\n" "$g"; kind_get p antigravity process && printf "process=%s\n" "$p"; kind_get q antigravity participant && printf "participant=%s\n" "$q"')"
t A1-shell-registry-has-antigravity '[ "$out" = "$(printf "list=claude codex antigravity symi\nglyph=>\nprocess=agy\nparticipant=antigravity")" ]' "$out"
t A1-perl-registry-has-antigravity '[ "$(perl_load "$LIVE_SRC")" = "antigravity=antigravity,claude=claude,codex=codex,symi=symi" ]' "$(perl_load "$LIVE_SRC")"
r=""; for c in "/home/u/.local/bin/agy --dangerously-skip-permissions -i hi" "agy" "/usr/local/bin/agy"; do r="$r$(pmatch antigravity "$c")"; done
for c in "node agy.js" "/usr/bin/bagy" "/usr/bin/agyx" "claude --resume x" "codex" "bash -c agy"; do r="$r$(pmatch antigravity "$c")"; done
t A2-process-match-agy '[ "$r" = "yesyesyesnononononono" ]' "$r"
t A2-existing-kinds-do-not-match-agy '[ "$(pmatch claude-code /usr/bin/agy)$(pmatch codex /usr/bin/agy)" = nono ]'
dup="$WORK/dup.sh"; sed 's/^antigravity	glyph	>$/antigravity	glyph	›/' "$FUNCS" > "$dup"
grep -q '^antigravity	glyph	›$' "$dup" || cp "$FUNCS" "$dup"
s="$(run_live "$dup" 'agent_kinds_load && echo LOADED || echo REFUSED' | tail -n 1)"
t A3-duplicate-glyph-refused-by-both-readers '[ "$s" = REFUSED ] && [ "$(perl_load "$dup" | cut -d" " -f1)" = REFUSED ] && grep -q "^antigravity	glyph	›$" "$dup"' "shell=$s perl=$(perl_load "$dup")"

# ---- B: never ready, launch boundary ----
ROSTER_AG=$'roster 1\nleft claude-code claude 1\nright antigravity antigravity 1'
out="$(run_live "$FUNCS" 'screen "> " "────" "? for shortcuts      auto · Gemini 4 Neon · high"; ready antigravity; pane_shutdown_interruptible fixture-pane antigravity; echo "interruptible=$?"; screen "❯ "; ready claude-code' "$ROSTER_AG")"
# S3c-1: antigravity readiness goes through its qualification gate; this malformed screen is unknown-screen
t B1-antigravity-never-ready 'printf "%s\n" "$out" | grep -qx "rc=1 reason=unknown-screen"' "$out"
t B1-antigravity-never-interruptible 'printf "%s\n" "$out" | grep -qx "interruptible=1"' "$out"
t B1-claude-still-ready-beside-it 'printf "%s\n" "$out" | grep -q "^rc=0 "' "$out"
out2="$(run_live "$FUNCS" 'screen "›"; ready codex; screen "❯"; ready claude-code')"
t B2-default-pair-readiness-unchanged '[ "$(printf "%s\n" "$out2" | grep -c "^rc=0 ")" = 2 ]' "$out2"
sc="$(printf '{"seats":{"left":{"participant":"claude-code","kind":"claude"},"right":{"participant":"antigravity","kind":"antigravity"}}}' | perl "$ROOT/packaging/activation.pl" scope "$ROOT" --pre 2>&1)"; rc=$?
t B3-launch-boundary-refuses-antigravity-seat '[ "$rc" -ne 0 ] && printf "%s" "$sc" | grep -q "default pair"' "$rc $sc"
sd="$(printf '{"seats":{"left":{"participant":"claude-code","kind":"claude"},"right":{"participant":"codex","kind":"codex"}}}' | perl "$ROOT/packaging/activation.pl" scope "$ROOT" --pre 2>&1)"
t B3-default-pair-scope-ok '[ "$sd" = ok ]' "$sd"

# ---- C: flags table ----
fl() { local cmd="$1"; shift; printf '%s\0' "$@" | perl "$FLAGS_PL" "$cmd" 2>"$WORK/fl.err" | tr '\0' '|'; return "${PIPESTATUS[1]}"; }
acc=0; for v in "" "--model=gemini-4-neon" "-model gemini-4-neon" "--effort high" "-effort=xhigh" "--log-file /tmp/agy.log" \
  "--mode auto" "--mode=accept-edits" "-mode auto" "--dangerously-skip-permissions" "-dangerously-skip-permissions=true" \
  "--dangerously-skip-permissions=false --mode auto" "--model m --effort low --mode auto --dangerously-skip-permissions"; do
  # shellcheck disable=SC2086
  if [ -z "$v" ]; then printf '' | perl "$FLAGS_PL" check >/dev/null 2>&1 || { acc=1; echo "refused empty"; }
  else fl check $v >/dev/null || { acc=1; echo "refused: $v"; }; fi
done
t C1-allowed-vectors-accepted '[ "$acc" = 0 ]'
ref=0; while IFS= read -r v; do
  [ -n "$v" ] || continue
  eval "set -- $v"
  if fl check "$@" >/dev/null; then ref=1; echo "accepted: $v"; elif ! grep -q '^mercury: refusing MERCURY_ANTIGRAVITY_FLAGS' "$WORK/fl.err"; then ref=1; echo "bad message: $v"; fi
done <<'EOF'
-p hi
--print
--prompt=x
--input-format text
--output-format=json
--json-schema x
--print-timeout 5
--disable-slash-commands
-i hello
--prompt-interactive=hello
-r abc
--resume abc
--resume=abc
--conversation=abc
-conversation abc
-c
--continue
-c=true
--continue=false
--remote-agent x
--remote-control
--project p
--new-project
--add-dir /tmp
-add-dir=/tmp
--settings '{}'
--sandbox
--agent x
--mode plan
--mode=plan
-mode plan
--mode bogus
--mode
--effort bogus
--effort
--model
--model --effort
--model=
--log-file
--log-file -x
--help
-h
--version
--model a --model b
--mode auto --mode=auto
--dangerously-skip-permissions --dangerously-skip-permissions=true
--dangerously-skip-permissions false
--dangerously-skip-permissions=yes
--
-- --model x
--model x models
models
login
update
-
---model x
--Model x
-MODEL x
--unknown
-x
-cr
--model x extra
EOF
t C2-refused-vectors-refused-with-message '[ "$ref" = 0 ]'

# ---- D: argv composition and provenance ----
BINP=/opt/agy/bin/agy; P='Mercury onboarding: read the handoff.'
a="$(fl argv "$BINP" "$P" < /dev/null)"; a="$(printf '' | perl "$FLAGS_PL" argv "$BINP" "$P" | tr '\0' '|')"
t D1-default-adds-bypass-and-update-switch '[ "$a" = "env|AGY_CLI_DISABLE_AUTO_UPDATE=true|$BINP|--dangerously-skip-permissions|-i|$P|" ]' "$a"
a="$(printf '%s\0' --mode accept-edits | perl "$FLAGS_PL" argv "$BINP" "$P" | tr '\0' '|')"
t D2-operator-mode-kept-no-bypass-added '[ "$a" = "env|AGY_CLI_DISABLE_AUTO_UPDATE=true|$BINP|--mode|accept-edits|-i|$P|" ]' "$a"
a="$(printf '%s\0' --model m --dangerously-skip-permissions | perl "$FLAGS_PL" argv "$BINP" "$P" | tr '\0' '|')"
t D3-operator-bypass-not-duplicated '[ "$a" = "env|AGY_CLI_DISABLE_AUTO_UPDATE=true|$BINP|--model|m|--dangerously-skip-permissions|-i|$P|" ]' "$a"
a="$(printf '%s\0' --dangerously-skip-permissions=false | perl "$FLAGS_PL" argv "$BINP" "$P" | tr '\0' '|')"
t D4-operator-bypass-false-respected '[ "$a" = "env|AGY_CLI_DISABLE_AUTO_UPDATE=true|$BINP|--dangerously-skip-permissions=false|-i|$P|" ]' "$a"
pv() { printf '%s\0' "$@" | perl "$FLAGS_PL" provenance; }
p1="$(printf '' | perl "$FLAGS_PL" provenance)|$(pv --mode auto)|$(pv --mode auto --dangerously-skip-permissions)|$(pv --dangerously-skip-permissions=false)"
t D5-provenance-is-composed-configuration '[ "$p1" = "mode=unspecified policy=bypass|mode=auto policy=prompts|mode=auto policy=bypass|mode=unspecified policy=prompts" ]' "$p1"
printf '' | perl "$FLAGS_PL" argv agy "$P" >/dev/null 2>&1; r1=$?; printf '' | perl "$FLAGS_PL" argv "$BINP" "" >/dev/null 2>&1; r2=$?
printf '%s\0' --resume x | perl "$FLAGS_PL" argv "$BINP" "$P" > "$WORK/argv.out" 2>/dev/null; r3=$?
t D6-relative-bin-empty-prompt-and-refused-flags-produce-no-argv '[ "$r1" = 2 ] && [ "$r2" = 2 ] && [ "$r3" = 2 ] && [ ! -s "$WORK/argv.out" ]'
# the composed argv runs: the stub sees the update switch, the flags and the prompt exactly, and nothing else
mkdir -p "$WORK/run"; STUBRUN="$WORK/run/agy"
cat > "$STUBRUN" <<'EOS'
#!/usr/bin/env bash
{ printf 'switch=%s\n' "${AGY_CLI_DISABLE_AUTO_UPDATE-unset}"; printf 'arg=%s\n' "$@"; } > "$(dirname "$0")/seen"
EOS
chmod +x "$STUBRUN"
mapfile -d '' -t ARGV < <(printf '%s\0' --model 'a b' | perl "$FLAGS_PL" argv "$STUBRUN" "two words; \$HOME")
"${ARGV[@]}"
t D7-composed-argv-reaches-agy-literally '[ "$(cat "$WORK/run/seen")" = "$(printf "switch=true\narg=--model\narg=a b\narg=--dangerously-skip-permissions\narg=-i\narg=two words; \$HOME")" ]' "$(cat "$WORK/run/seen" 2>/dev/null)"
t D8-no-ledger-row-written '[ ! -e "$C/state/conversations.tsv" ]'

# ---- E: preflight ----
S="$WORK/stubs"; mkdir -p "$S"
mk() { printf '#!/usr/bin/env bash\n%s\n' "$2" > "$S/$1"; chmod +x "$S/$1"; }
mk ok-agy 'echo "env=$(env | grep -E "^(MERCURY|CLAUDE|CODEX|GEMINI|GOOGLE)" | tr "\n" ,)home=$HOME pwd=$(pwd) args=$* switch=${AGY_CLI_DISABLE_AUTO_UPDATE-unset} homefiles=$(ls -A "$HOME" | wc -l)" > "'"$WORK"'/pre.seen"; [ "${AGY_CLI_DISABLE_AUTO_UPDATE-}" = true ] || touch "'"$WORK"'/UPDATED"; echo 1.5.29'
mk new-agy 'echo 1.6.0'
mk junk-agy 'echo "Antigravity CLI version one"'
mk fail-agy 'echo 1.5.29; exit 3'
mk slow-agy 'sleep 30; echo 1.5.29'
printf 'not a script' > "$S/noexec-agy"; chmod -x "$S/noexec-agy"
PERL="$(command -v perl)"
pre() { MERCURY_X=1 CLAUDE_X=1 GEMINI_API_KEY=x GOOGLE_X=1 "$PERL" "$PRE_PL" preflight "$@" 2>&1; }
o="$(pre "$S/ok-agy")"; rc=$?
t E1-ok-and-identity '[ "$rc" = 0 ] && [ "$(printf "%s\n" "$o" | head -n1)" = "ok 1.5.29" ] && printf "%s\n" "$o" | sed -n 2p | grep -Eq "^identity	$S/ok-agy	([0-9]+	){6}[0-9a-f]{64}	1.5.29$"' "$o"
seen="$(cat "$WORK/pre.seen" 2>/dev/null)"
t E2-scrubbed-env-empty-temp-home-and-cwd-version-alone 'printf "%s" "$seen" | grep -q "^env=home=/" && printf "%s" "$seen" | grep -q " args=--version switch=true homefiles=0$" && h="${seen#*home=}" && h="${h%% *}" && printf "%s" "$seen" | grep -q " pwd=$h " && [ ! -e "$h" ]' "$seen"
t E3-update-switch-reaches-agy '[ ! -e "$WORK/UPDATED" ]'
t E4-missing '[ "$(pre "$S/none-agy")" = missing ] && [ "$(PATH=/nonexistent pre agy-not-on-path)" = missing ]'
t E4-not-executable '[ "$(pre "$S/noexec-agy")" = not-executable ] && [ "$(pre "$S")" = not-executable ]'
t E4-unqualified-version '[ "$(pre "$S/new-agy")" = "unqualified 1.6.0" ]'
t E4-unparseable '[ "$(pre "$S/junk-agy")" = unparseable ]'
t E4-failed-rc '[ "$(pre "$S/fail-agy")" = "failed 3" ]'
t0=$(date +%s); o="$(pre "$S/slow-agy" 2)"; t1=$(date +%s)
t E4-timeout-bounded '[ "$o" = timeout ] && [ $((t1 - t0)) -le 6 ]' "$o $((t1-t0))s"
ln -s "$S/ok-agy" "$S/link-agy"; o="$(PATH="$S" pre link-agy | head -n1)"; id="$(PATH="$S" pre link-agy | sed -n 2p)"
t E5-path-search-resolves-to-real-file '[ "$o" = "ok 1.5.29" ] && printf "%s" "$id" | grep -q "^identity	$S/ok-agy	"' "$o $id"
o="$(PATH=":.:relative" "$PERL" -e 'chdir $ARGV[0]; exec $^X, $ARGV[1], "preflight", "ok-agy"' "$S" "$PRE_PL")"
t E5-empty-or-relative-path-entries-not-searched '[ "$o" = missing ]' "$o"

# ---- F: identity recheck ----
cp "$S/ok-agy" "$S/id-agy"; id="$(pre "$S/id-agy" | sed -n 2p)"
chk() { printf '%s\n' "$1" | perl "$PRE_PL" check; }
t F1-same '[ "$(chk "$id")" = same ]'
cp "$S/new-agy" "$S/id-agy.new"; mv "$S/id-agy.new" "$S/id-agy"
t F2-swapped-executable-is-changed '[ "$(chk "$id")" = changed ]'
cp "$S/ok-agy" "$S/id2-agy"; id2="$(pre "$S/id2-agy" | sed -n 2p)"; sleep 1; printf '\n# rewritten\n' >> "$S/id2-agy"
t F3-rewritten-in-place-is-changed '[ "$(chk "$id2")" = changed ]'
rm -f "$S/id2-agy"
t F4-removed-is-missing '[ "$(chk "$id2")" = missing ]'
t F5-garbage-record-is-invalid '[ "$(chk "identity	relative	1	2	3	4	5	6	$(printf "%064d" 0)	1.5.29")" = invalid ] && [ "$(chk "")" = invalid ]'
cp "$S/ok-agy" "$S/id3-agy"; id3="$(pre "$S/id3-agy" | sed -n 2p)"; chmod -x "$S/id3-agy"
t F6-no-longer-executable-is-changed '[ "$(chk "$id3")" = changed ]'

# ---- F (r2, codex.s3b-r1-review F1): no sleep, no size change; mode; validated record ----
cp "$S/ok-agy" "$S/same-agy"; chmod 0700 "$S/same-agy"; ids="$(pre "$S/same-agy" | sed -n 2p)"
python3 -c 'import sys; p=sys.argv[1]; b=open(p,"rb").read(); n=b.replace(b"echo 1.5.29", b"echo 1.6.00"); assert len(n)==len(b) and n!=b; f=open(p,"r+b"); f.write(n); f.close()' "$S/same-agy"
t F7-same-second-same-size-rewrite-is-changed '[ "$(chk "$ids")" = changed ]' "$(chk "$ids")"
cp "$S/ok-agy" "$S/mode-agy"; chmod 0700 "$S/mode-agy"; idm="$(pre "$S/mode-agy" | sed -n 2p)"; chmod 0755 "$S/mode-agy"
t F8-executable-preserving-chmod-is-changed '[ "$(chk "$idm")" = changed ]' "$(chk "$idm")"
cp "$S/ok-agy" "$S/rec-agy"; idr="$(pre "$S/rec-agy" | sed -n 2p)"
t F9-unchanged-control-still-same '[ "$(chk "$idr")" = same ]' "$idr"
bad_ver="$(printf '%s' "$idr" | awk -F'\t' -v OFS='\t' '{$NF="not-a-version"; print}')"
unq_ver="$(printf '%s' "$idr" | awk -F'\t' -v OFS='\t' '{$NF="1.6.0"; print}')"
bad_sha="$(printf '%s' "$idr" | awk -F'\t' -v OFS='\t' '{$(NF-1)="xyz"; print}')"
short="$(printf '%s' "$idr" | cut -f1-8)"
t F10-malformed-or-unqualified-record-is-invalid '[ "$(chk "$bad_ver")" = invalid ] && [ "$(chk "$unq_ver")" = invalid ] && [ "$(chk "$bad_sha")" = invalid ] && [ "$(chk "$short")" = invalid ]' "$(chk "$bad_ver") $(chk "$unq_ver") $(chk "$bad_sha") $(chk "$short")"

# ---- E (r2, F2): one deadline across output and exit ----
mk eof-hang-agy 'sleep 2; exec 1>&-; sleep 30'
mk eof-late-agy 'echo 1.5.29; sleep 2.4; exec 1>&-; sleep 2; exit 0'
t0=$(date +%s%N); o="$(pre "$S/eof-hang-agy" 3)"; t1=$(date +%s%N); ms=$(( (t1 - t0) / 1000000 ))
t E6-delayed-eof-then-hang-times-out-on-the-original-deadline '[ "$o" = timeout ] && [ "$ms" -lt 3800 ]' "$o ${ms}ms"
t0=$(date +%s%N); o="$(pre "$S/eof-late-agy" 4)"; t1=$(date +%s%N); ms=$(( (t1 - t0) / 1000000 ))
t E7-delayed-eof-late-exit-cannot-extend-the-allowance '[ "$o" = timeout ] && [ "$ms" -lt 4800 ]' "$o ${ms}ms"

# ---- E (r2, F3): cancelling preflight stops and reaps its probe and removes its HOME ----
for sig in TERM INT HUP; do
  rec="$WORK/cancel-$sig.rec"; rm -f "$rec"
  mk cancel-agy 'echo "$$ $HOME" > "'"$rec"'"; exec sleep 30'
  # a background job inherits SIGINT ignored; restore default dispositions so each signal really reaches the helper
  "$PERL" -e '$SIG{$_}="DEFAULT" for qw(INT TERM HUP); exec @ARGV' "$PERL" "$PRE_PL" preflight "$S/cancel-agy" 60 > "$WORK/cancel.out" 2>&1 & hp=$!
  t0=$(date +%s)
  for _ in $(seq 1 100); do [ -s "$rec" ] && break; sleep 0.05; done
  read -r cpid chome < "$rec" 2>/dev/null || { cpid=""; chome=""; }
  kill -"$sig" "$hp"; wait "$hp"; hrc=$?
  for _ in $(seq 1 40); do kill -0 "$cpid" 2>/dev/null || break; sleep 0.05; done
  alive=no; [ -n "$cpid" ] && kill -0 "$cpid" 2>/dev/null && alive=yes
  t "E8-cancel-$sig-stops-probe-and-removes-home" '[ $(( $(date +%s) - t0 )) -lt 20 ] && [ -n "$cpid" ] && [ "$alive" = no ] && [ -n "$chome" ] && [ ! -e "$chome" ] && [ "$hrc" -ne 0 ] && ! grep -q "^ok" "$WORK/cancel.out"' "pid=$cpid alive=$alive home=$chome rc=$hrc"
  [ "$alive" = yes ] && kill -KILL "$cpid" 2>/dev/null
done

# ---- G: bin/mercury launcher pieces ----
LF="$WORK/launcher-pieces.sh"
{ printf 'SOURCE_ROOT=%q\nquote() { printf "%%q" "$1"; }\n' "$ROOT"
  sed -n '/^GENERIC_ANTIGRAVITY_BIN=/p;/^TRUSTED_ANTIGRAVITY_BIN=/p' "$LAUNCHER"
  awk '/^mercury_flag_argv\(\) \{/,/^}/' "$LAUNCHER"
  awk '/^# BEGIN antigravity launcher pieces/,/^# END antigravity launcher pieces/' "$LAUNCHER"; } > "$LF"
lp() { env -i PATH="$PATH" HOME="$H" "$@" bash -c 'source "$1"; shift; eval "$1"' _ "$LF" "${LP_SCRIPT}" 2>&1; }
LP_SCRIPT='mercury_antigravity_bin_into b generic && echo "$b"'
t G1-generic-default-agy '[ "$(lp)" = agy ] && [ "$(lp MERCURY_ANTIGRAVITY_BIN=/x/agy)" = /x/agy ]' "$(lp)"
LP_SCRIPT='mercury_antigravity_bin_into b trusted && echo "$b"'
o="$(lp)"; rc=$?
t G2-trusted-without-bin-refused 'printf "%s" "$o" | grep -q "trusted antigravity launcher is not configured" && [ "$(lp MERCURY_TRUSTED_ANTIGRAVITY_BIN=/t/agy)" = /t/agy ]' "$o"
LP_SCRIPT='mercury_antigravity_argv "$AGY" "hello" | tr "\0" "|"'
o="$(lp AGY=/opt/agy MERCURY_ANTIGRAVITY_FLAGS="--model 'a b' --mode auto")"
t G3-flags-from-env-composed '[ "$o" = "env|AGY_CLI_DISABLE_AUTO_UPDATE=true|/opt/agy|--model|a b|--mode|auto|-i|hello|" ]' "$o"
LP_SCRIPT='mercury_antigravity_argv "$AGY" "hello" > "$OUTF"'
o="$(lp AGY=/opt/agy OUTF="$WORK/g3.out" MERCURY_ANTIGRAVITY_FLAGS='--log-file $HOME/x')"; rc=$?
t G3-shell-expansion-refused '[ "$rc" = 2 ] && [ ! -s "$WORK/g3.out" ] && printf "%s" "$o" | grep -q "MERCURY_ANTIGRAVITY_FLAGS contains shell expansion"' "$o"
o="$(lp AGY=/opt/agy OUTF="$WORK/g3b.out" MERCURY_ANTIGRAVITY_FLAGS='--resume abc')"; rc=$?
t G3-refused-flag-refused '[ "$rc" = 2 ] && printf "%s" "$o" | grep -q "refusing MERCURY_ANTIGRAVITY_FLAGS" && [ ! -s "$WORK/g3b.out" ]' "$rc $o"
LP_SCRIPT='mercury_antigravity_preflight "$AGY"'
t G4-preflight-wrapper '[ "$(lp AGY="$S/ok-agy" | head -n1)" = "ok 1.5.29" ] && [ "$(lp AGY="$S/new-agy")" = "unqualified 1.6.0" ]'
# The restart launcher now calls preflight. A default launch must never probe agy.
t G5-default-launch-skips-antigravity 'bash "$ROOT/tests/mercury-restart-launch.test.sh"'
t G5-default-pair-flags-untouched 'grep -q "CLAUDE_FLAGS=\"\${MERCURY_CLAUDE_FLAGS:---dangerously-skip-permissions}\"" "$LAUNCHER" && grep -q "CODEX_FLAGS=\"\${MERCURY_CODEX_FLAGS:---dangerously-bypass-approvals-and-sandbox}\"" "$LAUNCHER"'
t G6-suite-in-publication-gate 'grep -E "^[[:space:]]*local setup_tests=\(" "$ROOT/bin/mercury-package" | grep -qw mercury-antigravity-adapter'

printf '\nantigravity-adapter: %s passed, %s failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
