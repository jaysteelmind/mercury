#!/usr/bin/env bash
# 2026-12-09 — protocol_version: 1: agent-kind registry (agentchange S1).
# 2026-12-12 — agentchange S3b: the antigravity row joins the registry; glyphs are unique across kinds (D1), so K2/K7
# include duplicate-glyph refusals and the K7 heavy-angle case now uses a glyph no other kind has.
# SHIPPED hermetic test. Program behaviour in the coordinator is selected by agent KIND from the
# agent-kind registry block in bin/mercury-live, not by participant name. Proves: the shipped registry loads in the
# shell and Perl readers with identical validation; an invalid registry is refused as a whole and
# then no pane is ever considered ready for automatic input; glyphs come from the registry (mutating
# a glyph changes readiness, so the data is load-bearing); the readiness checks (Codex working line,
# Claude feedback footer) and the Codex submit settle follow the kind under a different participant id.
# This is NOT complete participant decoupling: the wake/submission helpers still name participants
# (agentchange S2). Registry validation is byte-defined and locale-independent: both readers refuse
# the same Unicode whitespace, invisible and malformed-UTF-8 glyphs under C and UTF-8 locales (K7).
# Temp HOME/COLLAB, tmux shimmed, never this host's runtime.
set -uo pipefail
unset MERCURY_PROJECT MERCURY_REPO MERCURY_COLLAB MERCURY_HOME MERCURY_AGENT MERCURY_LAUNCH_ID
ROOT="${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
LIVE_SRC="${MERCURY_LIVE_SRC:-$ROOT/bin/mercury-live}"
PERL_READER="$ROOT/packaging/agent-kinds.pl"
TEST_SHELL="${MERCURY_TEST_OLDBASH:-bash}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
pass=0 fail=0
ok() { pass=$((pass+1)); printf 'PASS %s\n' "$1"; }
no() { fail=$((fail+1)); printf 'FAIL %s%s\n' "$1" "${2:+ -- $2}"; }
for f in "$LIVE_SRC" "$PERL_READER"; do [ -f "$f" ] || { printf 'FAIL missing %s\n' "$f"; exit 2; }; done

H="$WORK/home"; C="$WORK/collab"; mkdir -p "$H" "$C/state" "$C/log" "$WORK/live"
FUNCS="$WORK/live-functions.sh"
awk 'index($0, "case \"${1:-run}\"")==1 { exit } { print }' "$LIVE_SRC" \
  | sed 's/^set -euo pipefail/# neutralized for hermetic sourcing/' > "$FUNCS"
REGISTRY="$FUNCS"   # the shipped registry block, as every harness that extracts this region sees it

# run_live FUNCTIONS SCRIPT — source a coordinator function region with a tmux shim and run SCRIPT.
# $CAPTURE is the screen tmux returns; $SENDLOG records keys sent.
run_live() {
  local reg="$1" script="$2"
  local loc="${MTEST_LOCALE:-C.UTF-8}"
  env -i HOME="$H" PATH="$PATH" LANG="$loc" LC_ALL="$loc" MERCURY_HOME="$C" MERCURY_COLLAB="$C" \
    MERCURY_LIVE_DIR="$WORK/live" MTEST_WORK="$WORK" \
    "$TEST_SHELL" -c '
      set -u; source "$1" >/dev/null 2>&1
      rm -f "$MERCURY_LIVE_DIR/roster.snapshot"   # each run reads its own registry (agentchange S2b roster)
      CAPTURE="$MTEST_WORK/screen.txt"; SENDLOG="$MTEST_WORK/sends"; : > "$SENDLOG"
      tmux() { case "$1" in display-message) printf "0\n";; capture-pane) cat "$CAPTURE";; send-keys) printf "%s\n" "$*" >> "$SENDLOG";; *) :;; esac; }
      screen() { printf "%s\n" "$@" > "$CAPTURE"; }
      ready() { pane_ready_for_auto_input fixture-pane "$@"; printf "rc=%s reason=%s\n" "$?" "$PANE_READY_REASON"; }
      eval "$2"
    ' _ "$reg" "$script" 2>&1
}
registry_with() { # NAME SED-EXPR — the function region with its registry block edited (rows are anchored)
  sed "$2" "$FUNCS" > "$WORK/$1.sh"; printf '%s\n' "$WORK/$1.sh"
}
perl_load() { perl -e 'require $ARGV[0]; my ($k,$e)=MercuryAgentKinds::load_live($ARGV[1]); if($k){print join(",",map {"$_=".MercuryAgentKinds::participant_kind($k,$k->{$_}{participant})} sort keys %$k),"\n"}else{print "REFUSED $e\n"}' "$PERL_READER" "$1" 2>&1; }

# ---- K1: the shipped registry loads in both readers and maps the existing pair ----
out="$(run_live "$REGISTRY" '
  agent_kinds_load && printf "list=%s\n" "$AGENT_KINDS_LIST"
  participant_kind_into k claude-code && printf "claude-code=%s\n" "$k"
  participant_kind_into k codex && printf "codex=%s\n" "$k"
  participant_kind_into k gemini || printf "gemini=none\n"
  kind_participant_into p claude && printf "claude=%s\n" "$p"
  kind_get g claude glyph && printf "claude-glyph=%s\n" "$g"
  kind_get g codex glyph && printf "codex-glyph=%s\n" "$g"
  kind_get g nokind glyph || printf "nokind=none\n"')"
{ printf '%s\n' "$out" | grep -qx 'list=claude codex antigravity symi' && printf '%s\n' "$out" | grep -qx 'claude-code=claude' &&
  printf '%s\n' "$out" | grep -qx 'codex=codex' && printf '%s\n' "$out" | grep -qx 'gemini=none' &&
  printf '%s\n' "$out" | grep -qx 'claude=claude-code' && printf '%s\n' "$out" | grep -qx 'claude-glyph=❯' &&
  printf '%s\n' "$out" | grep -qx 'codex-glyph=›' && printf '%s\n' "$out" | grep -qx 'nokind=none'; } \
  && ok K1-shell-registry-maps-existing-pair || no K1-shell-registry-maps-existing-pair "$(printf '%s' "$out" | tr '\n' ' ')"
[ "$(perl_load "$LIVE_SRC")" = "antigravity=antigravity,claude=claude,codex=codex,symi=symi" ] && ok K1-perl-registry-maps-existing-pair \
  || no K1-perl-registry-maps-existing-pair "$(perl_load "$LIVE_SRC")"

# ---- K2: an invalid registry is refused as a whole by both readers ----
k2_bad=0
while IFS='|' read -r name expr; do
  reg="$(registry_with "$name" "$expr")"
  if cmp -s "$reg" "$FUNCS"; then k2_bad=1; no "K2-case-did-not-edit-registry-$name"; continue; fi
  s="$(run_live "$reg" 'agent_kinds_load && printf "LOADED\n" || printf "REFUSED\n"' | tail -n 1)"
  p="$(perl_load "$reg")"
  if [ "$s" != REFUSED ] || [ "${p%% *}" != REFUSED ]; then k2_bad=1; no "K2-refuse-$name" "shell=$s perl=$p"; fi
done <<'CASES'
glyph-metachar|s/^codex	glyph	.*/codex	glyph	*/
glyph-space|s/^codex	glyph	.*/codex	glyph	a b/
glyph-slash|s/^codex	glyph	.*/codex	glyph	\//
process-space|s/^codex	process	.*/codex	process	co dex/
kind-uppercase|s/^codex	glyph/Codex	glyph/
unknown-field|/^codex	process	codex$/a\codex	color	red
duplicate-field|/^codex	process	codex$/a\codex	glyph	»
duplicate-participant|s/^codex	participant	.*/codex	participant	claude-code/
participant-invalid|s/^codex	participant	.*/codex	participant	Codex!/
missing-field|/^codex	process/d
two-columns|s/^codex	glyph	.*/codex	glyph/
four-columns|s/^codex	glyph	.*/codex	glyph	x	y/
empty-value|s/^codex	glyph	.*/codex	glyph	/
no-rows|/^[a-z]*	\(participant\|glyph\|process\)	/d
duplicate-glyph|s/^codex	glyph	.*/codex	glyph	❯/
CASES
[ "$k2_bad" = 0 ] && ok K2-invalid-registries-refused-by-both-readers
reg="$(registry_with absent "/^AGENT_KINDS_REGISTRY='\$/,/^'\$/d")"
s="$(run_live "$reg" 'agent_kinds_load && printf "LOADED\n" || printf "REFUSED\n"' | tail -n 1)"
p="$(perl_load "$reg")"
[ "$s" = REFUSED ] && [ "${p%% *}" = REFUSED ] && ok K2-missing-registry-refused || no K2-missing-registry-refused "shell=$s perl=$p"

# ---- K3: a refused registry means no pane is ever ready for automatic input ----
reg="$(registry_with dup '/^codex	process	codex$/a\codex	glyph	»')"
out="$(run_live "$reg" 'screen "›"; ready codex; screen "❯"; ready claude-code')"
[ "$(printf '%s\n' "$out" | grep -c '^rc=1 ')" = 2 ] && ! printf '%s\n' "$out" | grep -q '^rc=0' \
  && ok K3-invalid-registry-never-ready || no K3-invalid-registry-never-ready "$(printf '%s' "$out" | tr '\n' ' ')"
out="$(run_live "$REGISTRY" 'screen "›"; ready codex; screen "❯"; ready claude-code; screen "›"; ready gemini')"
{ [ "$(printf '%s\n' "$out" | sed -n 1p)" = "rc=0 reason=idle" ] && [ "$(printf '%s\n' "$out" | sed -n 2p)" = "rc=0 reason=idle" ] &&
  printf '%s\n' "$out" | sed -n 3p | grep -q '^rc=1 '; } \
  && ok K3-shipped-registry-ready-and-unknown-participant-refused || no K3-shipped-registry-ready-and-unknown-participant-refused "$(printf '%s' "$out" | tr '\n' ' ')"

# ---- K4: glyphs are load-bearing registry data ----
reg="$(registry_with glyph 's/^codex	glyph	.*/codex	glyph	»/')"
out="$(run_live "$reg" 'screen "›"; ready codex; screen "»"; ready codex; screen "» drafted text"; ready codex')"
{ [ "$(printf '%s\n' "$out" | sed -n 1p)" = "rc=1 reason=no-prompt-glyph" ] && [ "$(printf '%s\n' "$out" | sed -n 2p)" = "rc=0 reason=idle" ] &&
  [ "$(printf '%s\n' "$out" | sed -n 3p)" = "rc=1 reason=operator-draft" ]; } \
  && ok K4-readiness-uses-registry-glyph || no K4-readiness-uses-registry-glyph "$(printf '%s' "$out" | tr '\n' ' ')"
out="$(run_live "$reg" 'screen "» mercury wake: x"; pane_has_generated_prompt_draft fixture-pane codex; printf "draft-old=%s\n" "$?"
  is_presence_trigger_line codex "12:00:01 [codex] » hello there" "12:00:01 [codex] » hello there"; printf "trigger-new=%s\n" "$?"
  is_presence_trigger_line codex "12:00:01 [codex] › hello there" "12:00:01 [codex] › hello there"; printf "trigger-old=%s\n" "$?"')"
{ printf '%s\n' "$out" | grep -qx 'trigger-new=0' && printf '%s\n' "$out" | grep -qx 'trigger-old=1'; } \
  && ok K4-presence-trigger-uses-registry-glyph || no K4-presence-trigger-uses-registry-glyph "$(printf '%s' "$out" | tr '\n' ' ')"
out="$(run_live "$REGISTRY" '
  is_presence_trigger_line codex "12:00:01 [codex] › hello there" "12:00:01 [codex] › hello there"; printf "codex=%s\n" "$?"
  is_presence_trigger_line claude-code "12:00:01 [claude-code] ❯ hello there" "12:00:01 [claude-code] ❯ hello there"; printf "claude=%s\n" "$?"
  is_presence_trigger_line claude-code "12:00:01 [claude-code] › hello there" "12:00:01 [claude-code] › hello there"; printf "cross=%s\n" "$?"
  is_presence_trigger_line gemini "12:00:01 [gemini] › hello there" "12:00:01 [gemini] › hello there"; printf "unknown=%s\n" "$?"')"
{ printf '%s\n' "$out" | grep -qx 'codex=0' && printf '%s\n' "$out" | grep -qx 'claude=0' &&
  printf '%s\n' "$out" | grep -qx 'cross=1' && printf '%s\n' "$out" | grep -qx 'unknown=1'; } \
  && ok K4-presence-trigger-existing-pair-unchanged || no K4-presence-trigger-existing-pair-unchanged "$(printf '%s' "$out" | tr '\n' ' ')"

# ---- K5: per-kind behaviour follows the kind, not the participant name ----
# Codex working line above the prompt blocks input only for the codex kind.
reg="$(registry_with renamed 's/^codex	participant	codex$/codex	participant	zeta/')"
working='• Working (12s • esc to interrupt)'
out="$(run_live "$reg" "screen '$working' '›'; ready zeta; participant_kind_into k codex || printf 'codex-unbound\n'")"
{ printf '%s\n' "$out" | grep -qx 'rc=1 reason=agent-working' && printf '%s\n' "$out" | grep -qx 'codex-unbound'; } \
  && ok K5-codex-behaviour-follows-kind-under-other-participant || no K5-codex-behaviour-follows-kind-under-other-participant "$(printf '%s' "$out" | tr '\n' ' ')"
# Claude feedback footer is a Claude-kind screen; the claude participant renamed keeps the handling.
reg="$(registry_with crenamed 's/^claude	participant	claude-code$/claude	participant	alpha/')"
out="$(run_live "$reg" "screen '❯ ' '1 to review · 2 to send · 0 to dismiss'; ready alpha")"
printf '%s\n' "$out" | grep -qx 'rc=1 reason=claude-feedback-draft' \
  && ok K5-claude-feedback-follows-kind || no K5-claude-feedback-follows-kind "$(printf '%s' "$out" | tr '\n' ' ')"
# Codex submit settles before Enter; the claude kind does not (keys recorded, settle stubbed).
# Both participants renamed: the settle must follow the codex KIND (zeta), not the name "codex".
reg="$(registry_with both 's/^codex	participant	codex$/codex	participant	zeta/; s/^claude	participant	claude-code$/claude	participant	alpha/')"
out="$(run_live "$reg" '
  live_input_key() { local pane="$2"; shift 3; local action="$1"; shift; if [ "$action" = text ]; then tmux send-keys -t "$pane" -l "$1"; else tmux send-keys -t "$pane" "$@"; fi; }
  codex_submit_settle_seconds() { printf "SETTLE\n" >> "$SENDLOG"; printf 0; }
  submit_text_to_agent zeta fixture-pane hi fixture-token; printf "MARK-ZETA\n" >> "$SENDLOG"
  submit_text_to_agent alpha fixture-pane hi fixture-token; submit_text_to_agent codex fixture-pane hi fixture-token; cat "$SENDLOG"')"
[ "$(printf '%s\n' "$out" | grep -E '^(SETTLE|MARK-ZETA)$' | tr '\n' ' ')" = "SETTLE MARK-ZETA " ] \
  && ok K5-codex-settle-follows-kind || no K5-codex-settle-follows-kind "$(printf '%s' "$out" | tr '\n' ' ')"

# ---- K6: dashboard process fallback reads the registry ----
grep -q 'agent-kinds.pl' "$ROOT/packaging/panel-state.pl" && ! grep -q '(?:codex|claude)' "$ROOT/packaging/panel-state.pl" \
  && ok K6-panel-process-fallback-uses-registry || no K6-panel-process-fallback-uses-registry
out="$(perl -e 'require $ARGV[0]; my ($k)=MercuryAgentKinds::load_live($ARGV[1]);
  for (["codex","/usr/bin/codex"],["codex","codex-x86_64"],["claude-code","/home/u/.local/bin/claude"],["claude-code","codex"],["codex","notcodex"]) {
    print "$_->[0] $_->[1] ",(MercuryAgentKinds::process_matches($k,$_->[0],$_->[1])?1:0),"\n" }' "$PERL_READER" "$LIVE_SRC" 2>&1)"
[ "$(printf '%s\n' "$out" | awk '{print $3}' | tr -d '\n')" = 11100 ] \
  && ok K6-process-match-semantics || no K6-process-match-semantics "$(printf '%s' "$out" | tr '\n' ' ')"

# ---- K7: glyph validation is byte-defined and identical in both readers, in any locale ----
# glyph_registry NAME HEX — the function region with the codex glyph replaced by the given bytes.
glyph_registry() {
  perl -pe 'BEGIN{$g=pack("H*",shift @ARGV)} s/^codex\tglyph\t.*$/codex\tglyph\t$g/' "$2" "$FUNCS" > "$WORK/g-$1.sh"
  printf '%s\n' "$WORK/g-$1.sh"
}
k7_bad=0
while read -r name hex expect; do
  [ -n "$name" ] || continue
  reg="$(glyph_registry "$name" "$hex")"
  if cmp -s "$reg" "$FUNCS"; then k7_bad=1; no "K7-case-did-not-edit-registry-$name"; continue; fi
  p="$(perl_load "$reg")"; p="${p%% *}"; [ "$p" = REFUSED ] || p=LOADED
  for loc in C C.UTF-8; do
    s="$(MTEST_LOCALE=$loc run_live "$reg" 'agent_kinds_load && printf "LOADED\n" || printf "REFUSED\n"' | tail -n 1)"
    r="$(MTEST_LOCALE=$loc run_live "$reg" 'screen "❯"; ready claude-code' | tail -n 1)"
    if [ "$s" != "$expect" ] || [ "$p" != "$expect" ]; then k7_bad=1; no "K7-$name-$loc" "expect=$expect shell=$s perl=$p"; fi
    # never ready; bash 3.2 stops parsing a source at a NUL, so nothing (not even readiness) is defined
    if [ "$expect" = REFUSED ] && { [ "${r%% *}" = rc=0 ] || [ -z "$r" ]; }; then k7_bad=1; no "K7-$name-$loc-other-participant-ready" "$r"; fi
    if [ "$expect" = LOADED ] && [ "$r" != "rc=0 reason=idle" ]; then k7_bad=1; no "K7-$name-$loc-valid-not-ready" "$r"; fi
  done
done <<'CASES'
nbsp c2a0 REFUSED
nel c285 REFUSED
c1-control c29b REFUSED
ogham-space e19a80 REFUSED
mongolian-vs e1a08e REFUSED
en-space e28082 REFUSED
zero-width-space e2808b REFUSED
rlm e2808f REFUSED
line-separator e280a8 REFUSED
narrow-nbsp e280af REFUSED
math-space e2819f REFUSED
word-joiner e281a0 REFUSED
ideographic-space e38080 REFUSED
bom efbbbf REFUSED
nbsp-suffix e280bac2a0 REFUSED
tab-inside 3e093e REFUSED
nul-inside 3e003c REFUSED
del 7f REFUSED
invalid-byte ff REFUSED
lone-continuation 80 REFUSED
truncated e280 REFUSED
overlong c0af REFUSED
surrogate eda080 REFUSED
above-max f4908080 REFUSED
guillemet c2bb LOADED
heavy-arrow e29ea4 LOADED
duplicate-of-claude e29daf REFUSED
duplicate-of-antigravity 3e REFUSED
two-glyphs 3ee280ba LOADED
astral f09f9a80 LOADED
CASES
[ "$k7_bad" = 0 ] && ok K7-glyph-validation-identical-in-both-readers-and-locales

# ---- K9: a NUL byte anywhere in the coordinator source refuses the registry in both readers ----
# Bash drops NUL while parsing the file, so the shell checks the raw source file it was read from.
k9_bad=0
for where in opening-line closing-line comment-before comment-after; do
  case "$where" in
    opening-line) expr='s/^AGENT_KINDS_REGISTRY=\x27$/AGENT_KINDS_REGISTRY=\x27\x00/' ;;
    closing-line) expr='s/^\x27$/\x27\x00/' ;;
    comment-before) expr='s/^(# BEGIN agent-kind registry)$/$1 \x00/' ;;
    comment-after) expr='s/^(# END agent-kind registry)$/$1 \x00/' ;;
  esac
  reg="$WORK/nul-$where.sh"; perl -pe "$expr" "$FUNCS" > "$reg"
  perl -e 'local $/; open my $f,"<:raw",$ARGV[0]; exit(((<$f>)=~tr/\0//)==1?0:1)' "$reg" || { k9_bad=1; no "K9-case-did-not-insert-one-nul-$where"; continue; }
  p="$(perl_load "$reg")"; p="${p%% *}"; [ "$p" = REFUSED ] || p=LOADED
  s="$(run_live "$reg" 'agent_kinds_load && printf "LOADED\n" || printf "REFUSED\n"' | tail -n 1)"
  r="$(run_live "$reg" 'screen "❯"; ready claude-code' | tail -n 1)"
  if [ "$s" != REFUSED ] || [ "$p" != REFUSED ] || [ "${r%% *}" = rc=0 ] || [ -z "$r" ]; then k9_bad=1; no "K9-nul-$where" "shell=$s perl=$p ready=$r"; fi
done
[ "$k9_bad" = 0 ] && ok K9-nul-in-source-refused-by-both-readers

# ---- K10: sourcing the function region again in the same shell keeps the registry valid ----
out="$(run_live "$REGISTRY" 'agent_kinds_load; source "$1" >/dev/null 2>&1; agent_kinds_load && printf "LOADED\n" || printf "REFUSED\n"' 2>&1 | tail -n 1)"
[ "$out" = LOADED ] && ok K10-registry-survives-a-second-source || no K10-registry-survives-a-second-source "$out"

# ---- K8: this contract gates publication ----
grep -E '^[[:space:]]*local setup_tests=\(' "$ROOT/bin/mercury-package" | grep -qw 'mercury-agent-kinds' \
  && ok K8-registry-suite-in-publication-gate || no K8-registry-suite-in-publication-gate

printf '\nagent-kinds: %s passed, %s failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
