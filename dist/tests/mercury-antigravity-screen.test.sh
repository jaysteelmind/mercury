#!/usr/bin/env bash
# 2026-12-12 — protocol_version: 1: Antigravity screen recognition and qualification gate (agentchange S3c-1).
# SHIPPED hermetic test. Real redacted agy 1.5.29 screens (tests/fixtures/antigravity) plus synthetic variants;
# tmux shimmed; never a real agy. Proves:
#   S  packaging/antigravity-screen.pl classifies every fixture by its content (idle/draft/busy/trust/signin/
#      exit-hint/unknown, observed footer mode), and malformed variants are unknown, never idle;
#   Q  the qualification gate (amendment §3a): with the SHIPPED empty tuple set no antigravity pane is ever ready
#      (unqualified-screen-set) even on a real idle screen with launch provenance; each non-idle state gives its
#      reason (waiting-for-folder-trust, antigravity-signin, busy, draft-present, unknown-screen); the four
#      required controls run on a TEST COPY whose tuple block is edited (the shipped block stays empty):
#      (1) requested auto, observed unlabeled, not qualified -> never ready; (2) a qualified session switched to
#      plan -> never ready; (3) unchanged qualified mode -> ready; (4) a qualified bypass + mode -> ready;
#      provenance missing / linked / malformed / other policy -> never ready;
#   P  presence trigger by the registry glyph; shutdown probe never "interruptible" for antigravity;
#      claude/codex readiness unchanged; the suite gates publication.
set -uo pipefail
unset MERCURY_PROJECT MERCURY_REPO MERCURY_COLLAB MERCURY_HOME MERCURY_AGENT MERCURY_LAUNCH_ID
ROOT="${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
LIVE_SRC="$ROOT/bin/mercury-live"; CLS="$ROOT/packaging/antigravity-screen.pl"; FX="$ROOT/tests/fixtures/antigravity"
TEST_SHELL="${MERCURY_TEST_OLDBASH:-bash}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
pass=0 fail=0
ok() { pass=$((pass+1)); printf 'PASS %s\n' "$1"; }
no() { fail=$((fail+1)); printf 'FAIL %s%s\n' "$1" "${2:+ -- $2}"; }
t() { if eval "$2"; then ok "$1"; else no "$1" "${3:-}"; fi; }
[ -f "$CLS" ] && [ -d "$FX" ] || { no S0-classifier-and-fixtures-present; printf '\nantigravity-screen: %s passed, %s failed\n' "$pass" "$fail"; exit 1; }

# ---- S: classifier on real fixtures ----
cls() { perl "$CLS" < "$1"; }
bad=""
while read -r name want; do
  [ -n "$name" ] || continue
  got="$(cls "$FX/$name.txt")"; [ "$got" = "$want" ] || bad="$bad $name:[$got]"
done <<'EOF'
idle-start-200x50 idle auto
idle-start-80x24 idle auto
idle-after-reply-200x50 idle auto
idle-after-tool-200x50 idle auto
mode-cycle-1-200x50 idle plan
mode-cycle-2-200x50 idle unlabeled
mode-cycle-3-200x50 idle accept-edits
mode-cycle-4-200x50 idle auto
draft-single-200x50 draft auto
draft-single-80x24 draft auto
draft-residual-line-200x50 draft auto
draft-two-lines-200x50 draft auto
busy-reply-200x50 busy -
busy-reply-80x24 busy -
busy-tool-200x50 busy -
trust-200x50 trust -
trust-80x24 trust -
signin-200x50 signin -
exit-hint-200x50 exit-hint -
slash-menu-80x24 unknown -
post-exit-200x50 unknown -
transient-after-enter-200x50 unknown -
EOF
t S1-real-fixtures-classified-by-content '[ -z "$bad" ]' "$bad"
# synthetic variants of the real idle screen: anything malformed is unknown, never idle
I="$FX/idle-start-200x50.txt"
v() { perl -CSD -Mutf8 -0777 -pe "$1" "$I" | perl "$CLS"; }
bad=""
chk() { [ "$2" = "$3" ] || bad="$bad $1:[$2]"; }
chk hint-of-other-mode "$(v 's/Auto mode: edits & safe commands auto-approved \(shift\+tab to cycle\)/Plan mode: research & plan only (shift+tab to cycle)/')" "unknown -"
chk extra-line-below-footer "$(v 's/\z/\nsomething else\n/')" "unknown -"
chk footer-without-mode "$(v 's/auto · Gemini 4 Neon · high//')" "unknown -"
chk footer-unknown-mode "$(v 's/auto · Gemini/yolo · Gemini/')" "unknown -"
chk missing-lower-rule "$(perl -CSD -Mutf8 -0777 -pe 's/\n─{20,}\n(\? for shortcuts)/\n$1/' "$I" | perl "$CLS")" "unknown -"
chk no-rules-at-all "$(perl -CSD -Mutf8 -0777 -pe 's/─{20,}/----/g' "$I" | perl "$CLS")" "unknown -"
chk row-without-glyph "$(v 's/\n> Auto mode/\n  Auto mode/')" "unknown -"
chk popup-line-inside-box "$(v 's/(\n> Auto mode[^\n]*)/$1\n│ Allow command? │/')" "unknown -"
chk empty-input "$(printf '' | perl "$CLS")" "unknown -"
chk spinner-anywhere-is-busy "$(v 's/\n> Auto mode/\n⣾ Generating...\n> Auto mode/')" "busy -"
chk esc-to-cancel-alone-not-proof-of-work "$(v 's/\? for shortcuts/esc to cancel/')" "unknown -"
chk trust-text-wins-over-idle-shape "$(v 's/\A/Do you trust the contents of this project?\n/')" "trust -"
chk shortcuts-footer-with-text "$(v 's/\n> Auto mode[^\n]*/\n> some text/')" "unknown -"
t S2-malformed-variants-never-idle '[ -z "$bad" ]' "$bad"
# r2 (codex.s3c1-r1 F2): footer fields and box geometry. mutl PERL-ON-@L writes a variant of the 200x50 idle
# screen; RB = indices of the box rules (the last two all-rule lines).
mutl() { perl -CSD -Mutf8 -e 'my @L = split /\n/, do { local $/; <STDIN> }; my @R = grep { $L[$_] =~ /\A\x{2500}{20,}\z/ } 0..$#L; my ($U,$D) = @R[-2,-1]; eval $ARGV[0]; die $@ if $@; print join("\n", @L), "\n"' "$1" < "$I"; }
mkdir -p "$WORK/mut"
mk_mut() { mutl "$2" > "$WORK/mut/$1.txt"; cmp -s "$WORK/mut/$1.txt" "$I" && echo "UNCHANGED $1"; }
unchanged=""
unchanged="$unchanged$(mk_mut no-model 's/auto \x{00b7} Gemini 4 Neon \x{00b7} high/auto \x{00b7}  \x{00b7} high/ for $L[-1]')"
unchanged="$unchanged$(mk_mut effort-nonsense 's/\x{00b7} high\z/\x{00b7} nonsense/ for $L[-1]')"
unchanged="$unchanged$(mk_mut upper-rule-199 '$L[$U] = "\x{2500}" x 199')"
unchanged="$unchanged$(mk_mut lower-rule-20 '$L[$D] = "\x{2500}" x 20')"
unchanged="$unchanged$(mk_mut both-rules-150 '$L[$U] = $L[$D] = "\x{2500}" x 150')"
unchanged="$unchanged$(mk_mut footer-short 'substr($L[-1], 0, 1) = ""')"
unchanged="$unchanged$(mk_mut row-wider-than-rules '$L[$U+1] = "> " . ("x" x 210)')"
unchanged="$unchanged$(mk_mut model-double-space 's/Gemini 4 Neon/Gemini  4 Neon/ for $L[-1]')"
t S3-geometry-and-footer-mutations-change-the-screen '[ -z "$unchanged" ]' "$unchanged"
bad=""; for m in "$WORK"/mut/*.txt; do o="$(perl "$CLS" < "$m")"; [ "$o" = "unknown -" ] || bad="$bad $(basename "$m" .txt):[$o]"; done
t S3-geometry-and-footer-mutations-are-unknown '[ -z "$bad" ]' "$bad"
t S2-variants-really-differ-from-the-fixture '! cmp -s <(perl -CSD -Mutf8 -0777 -pe "s/─{20,}/----/g" "$I") "$I" && ! cmp -s <(perl -CSD -Mutf8 -0777 -pe "s/\\n─{20,}\\n(\\? for shortcuts)/\\n\$1/" "$I") "$I"'

# ---- coordinator harness (function region at $WORK/bin with the real packaging tree beside it) ----
H="$WORK/home"; C="$WORK/collab"; LD="$WORK/live"; mkdir -p "$H" "$C/state" "$C/log" "$LD" "$WORK/bin"
ln -s "$ROOT/packaging" "$WORK/packaging"
FUNCS="$WORK/bin/live-functions.sh"
awk 'index($0, "case \"${1:-run}\"")==1 { exit } { print }' "$LIVE_SRC" | sed 's/^set -euo pipefail/# neutralized/' > "$FUNCS"
QUAL="$WORK/bin/live-qualified.sh"   # TEST COPY: the tuple block lists auto/bypass and accept-edits/bypass
sed "/^ANTIGRAVITY_QUALIFIED_TUPLES='\$/a\\
auto	bypass\\
accept-edits	bypass" "$FUNCS" > "$QUAL"
ROSTER=$'roster 1\nleft claude-code claude 1\nright antigravity antigravity 1'
run_live() { # FUNCTIONS SCRIPT
  env -i HOME="$H" PATH="$PATH" LANG=C.UTF-8 LC_ALL=C.UTF-8 MERCURY_HOME="$C" MERCURY_COLLAB="$C" \
    MERCURY_LIVE_DIR="$LD" MTEST_WORK="$WORK" MTEST_ROSTER="$ROSTER" "$TEST_SHELL" -c '
      set -u; source "$1" >/dev/null 2>&1
      rm -f "$MERCURY_LIVE_DIR/roster.snapshot"; ROSTER_ONESHOT_TEXT="$MTEST_ROSTER"
      CAPTURE="$MTEST_WORK/screen.txt"; : > "$MTEST_WORK/sends"
      tmux() { case "$1" in display-message) printf "0\n";; capture-pane) cat "$CAPTURE";; send-keys) printf "%s\n" "$*" >> "$MTEST_WORK/sends";; *) :;; esac; }
      fx() { cp "$2" "$CAPTURE"; }
      ready() { pane_ready_for_auto_input fixture-pane "$@"; printf "rc=%s reason=%s\n" "$?" "$PANE_READY_REASON"; }
      eval "$2"
    ' _ "$1" "$2" 2>&1
}
prov() { printf '%s\n' "$1" > "$LD/antigravity-provenance.antigravity"; }
r() { run_live "$1" "fx x '$FX/$2.txt'; ready antigravity" | tail -n 1; }

# ---- Q: shipped gate (empty set) ----
t Q0-shipped-tuple-block-is-empty '[ "$(awk "/^ANTIGRAVITY_QUALIFIED_TUPLES=\x27\$/{f=1;next} f&&/^\x27/{exit} f{print}" "$LIVE_SRC")" = "" ] && [ "$(grep -c "^ANTIGRAVITY_QUALIFIED_TUPLES=.\$" "$LIVE_SRC")" = 1 ]'
q0="$(run_live "$FUNCS" 'printf "%s" "$ANTIGRAVITY_QUALIFIED_TUPLES" | od -An -c | tr -d " "')"
t Q0-shipped-tuple-value-is-one-newline '[ "$q0" = "\\n" ]' "$q0"
prov "mode=unspecified policy=bypass"
bad=""; for f in idle-start-200x50 idle-start-80x24 idle-after-reply-200x50 mode-cycle-3-200x50 mode-cycle-4-200x50; do o="$(r "$FUNCS" "$f")"; [ "$o" = "rc=1 reason=unqualified-screen-set" ] || bad="$bad $f:[$o]"; done
t Q1-shipped-empty-set-never-ready-on-real-idle-screens '[ -z "$bad" ]' "$bad"
bad=""
for pair in trust-200x50:waiting-for-folder-trust trust-80x24:waiting-for-folder-trust signin-200x50:antigravity-signin \
  busy-reply-200x50:busy busy-tool-200x50:busy draft-single-200x50:draft-present draft-residual-line-200x50:draft-present \
  exit-hint-200x50:unknown-screen slash-menu-80x24:unknown-screen post-exit-200x50:unknown-screen transient-after-enter-200x50:unknown-screen; do
  o="$(r "$QUAL" "${pair%%:*}")"; [ "$o" = "rc=1 reason=${pair#*:}" ] || bad="$bad ${pair%%:*}:[$o]"
done
t Q2-non-idle-states-never-ready-with-reasons-even-when-qualified '[ -z "$bad" ]' "$bad"
t Q2-trust-sends-nothing '[ ! -s "$WORK/sends" ]'
# required controls (amendment §3a) on the test copy
t Q3-c1-requested-auto-observed-unlabeled-never-ready '[ "$(r "$QUAL" mode-cycle-2-200x50)" = "rc=1 reason=unqualified-screen-set" ]' "$(r "$QUAL" mode-cycle-2-200x50)"
t Q3-c2-qualified-session-switched-to-plan-never-ready '[ "$(r "$QUAL" mode-cycle-1-200x50)" = "rc=1 reason=unqualified-screen-set" ]'
t Q3-c3-unchanged-qualified-mode-ready '[ "$(r "$QUAL" idle-start-200x50)" = "rc=0 reason=idle" ] && [ "$(r "$QUAL" idle-start-80x24)" = "rc=0 reason=idle" ] && [ "$(r "$QUAL" mode-cycle-4-200x50)" = "rc=0 reason=idle" ]' "$(r "$QUAL" idle-start-200x50)"
t Q3-c4-qualified-bypass-and-mode-ready '[ "$(r "$QUAL" mode-cycle-3-200x50)" = "rc=0 reason=idle" ]' "$(r "$QUAL" mode-cycle-3-200x50)"
prov "mode=auto policy=prompts"
t Q4-other-policy-not-qualified '[ "$(r "$QUAL" idle-start-200x50)" = "rc=1 reason=unqualified-screen-set" ]'
rm -f "$LD/antigravity-provenance.antigravity"
t Q4-missing-provenance-never-ready '[ "$(r "$QUAL" idle-start-200x50)" = "rc=1 reason=unqualified-screen-set" ]'
printf 'mode=auto policy=bypass\n' > "$WORK/prov-target"; ln -s "$WORK/prov-target" "$LD/antigravity-provenance.antigravity"
t Q4-linked-provenance-never-ready '[ "$(r "$QUAL" idle-start-200x50)" = "rc=1 reason=unqualified-screen-set" ]'
rm -f "$LD/antigravity-provenance.antigravity"
bad=""
for bad_line in "policy=bypass" "mode=auto policy=yolo" "mode=plan policy=bypass" "mode=auto policy=bypass extra"; do
  prov "$bad_line"; o="$(r "$QUAL" idle-start-200x50)"
  [ "$o" = "rc=1 reason=unqualified-screen-set" ] || bad="$bad [$bad_line -> $o]"
done
t Q4-malformed-provenance-never-ready '[ -z "$bad" ]' "$bad"
prov "mode=auto policy=bypass"
# r2 (codex.s3c1-r1 F1): the whole provenance file is one record; positive control first
prov "mode=auto policy=bypass"
t Q4b-valid-record-positive-control '[ "$(r "$QUAL" idle-start-200x50)" = "rc=0 reason=idle" ]'
bad=""
pv_raw() { printf "$1" > "$LD/antigravity-provenance.antigravity"; o="$(r "$QUAL" idle-start-200x50)"; [ "$o" = "rc=1 reason=unqualified-screen-set" ] || bad="$bad [$2 -> $o]"; }
pv_raw 'mode=auto policy=bypass\nmode=auto policy=prompts\n' conflicting-second-record
pv_raw 'mode=auto policy=bypass\nanything else\n' trailing-text
pv_raw 'mode=auto policy=by\000pass\n' nul-inside-policy
pv_raw 'mode=auto policy=bypass\000\n' nul-at-end
pv_raw 'mode=auto policy=bypass\n\n' blank-second-line
pv_raw 'mode=auto policy=bypass' no-final-newline
pv_raw '' empty-file
t Q4b-whole-provenance-file-validated '[ -z "$bad" ]' "$bad"
prov "mode=auto policy=bypass"
bad=""; for m in "$WORK"/mut/*.txt; do o="$(run_live "$QUAL" "fx x '$m'; ready antigravity" | tail -n 1)"; [ "${o%% *}" = rc=1 ] || bad="$bad $(basename "$m" .txt):[$o]"; done
t Q7-geometry-and-footer-mutations-never-ready-even-when-qualified '[ -z "$bad" ]' "$bad"
t Q5-other-participant-provenance-not-used 'mv "$LD/antigravity-provenance.antigravity" "$LD/antigravity-provenance.codex"; [ "$(r "$QUAL" idle-start-200x50)" = "rc=1 reason=unqualified-screen-set" ]'
rm -f "$LD"/antigravity-provenance.*
mkdir -p "$WORK/nopkg/bin"; cp "$QUAL" "$WORK/nopkg/bin/live-functions.sh"; prov "mode=auto policy=bypass"
t Q6-missing-classifier-never-ready '[ "$(r "$WORK/nopkg/bin/live-functions.sh" idle-start-200x50)" = "rc=1 reason=unknown-screen" ]'

# ---- P: other consumers ----
o="$(run_live "$FUNCS" 'is_presence_trigger_line antigravity "12:00:01 [antigravity] > hello there" "12:00:01 [antigravity] > hello there"; printf "ag=%s\n" "$?"; is_presence_trigger_line antigravity "12:00:01 [antigravity] ❯ hello" "12:00:01 [antigravity] ❯ hello"; printf "ag-claude-glyph=%s\n" "$?"; is_presence_trigger_line claude-code "12:00:01 [claude-code] > hello" "12:00:01 [claude-code] > hello"; printf "claude-ag-glyph=%s\n" "$?"')"
t P1-presence-trigger-by-registry-glyph 'printf "%s\n" "$o" | grep -qx ag=0 && printf "%s\n" "$o" | grep -qx ag-claude-glyph=1 && printf "%s\n" "$o" | grep -qx claude-ag-glyph=1' "$(printf '%s' "$o" | tr '\n' ' ')"
o="$(run_live "$FUNCS" "fx x '$FX/busy-reply-200x50.txt'; pane_shutdown_interruptible fixture-pane antigravity; printf 'busy-int=%s\n' \"\$?\"")"
t P2-antigravity-shutdown-never-interruptible 'printf "%s\n" "$o" | grep -qx busy-int=1' "$o"
o="$(run_live "$FUNCS" 'printf "❯ \n" > "$CAPTURE"; ready claude-code')"
t P3-claude-readiness-unchanged '[ "$(printf "%s\n" "$o" | tail -n 1)" = "rc=0 reason=idle" ]' "$o"
t P4-suite-in-publication-gate 'grep -E "^[[:space:]]*local setup_tests=\(" "$ROOT/bin/mercury-package" | grep -qw mercury-antigravity-screen'

printf '\nantigravity-screen: %s passed, %s failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
