#!/usr/bin/env bash
# SHIPPED test of the inline emit library (slice 3, task 20260816-forensic-capture).
# The library is sourced into hot-path scripts, so its ONE non-negotiable property is: m_emit can
# NEVER abort, hang, or emit stray bytes into a caller running `set -euo pipefail`. This test proves
# that under adversarial conditions (before init, unset env, in command substitution, unwritable
# spool, junk args) the calling shell SURVIVES, and that events carry the expanded training envelope
# with a deterministic auto-label (closed outcome vocabulary).
set -uo pipefail
SELF_DIR="$(cd "$(dirname "$0")" && pwd)"
LIB="${MERCURY_EMIT_LIB:-$SELF_DIR/../bin/mercury-emit.sh}"
REGISTRY="${MERCURY_LABEL_REGISTRY:-$SELF_DIR/../packaging/forensics/label-registry.tsv}"
[ -f "$LIB" ] || { printf 'FAIL emit lib not found at %s\n' "$LIB"; exit 2; }

PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); printf 'PASS %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf 'FAIL %s\n' "$1"; }
has() { case "$2" in *"$1"*) return 0 ;; *) return 1 ;; esac; }

TMP="$(mktemp -d)"; export HOME="$TMP/home"; mkdir -p "$HOME"
# 2026-10-04 — protocol_version: 1: this suite tests the legacy spool path, which (since the A5 cut-over and the
# Operator's off decision) is used only in an install without the audit module. The library is therefore tested
# from a copy without the module beside it; the audit route is covered by tests/mercury-audit-collect.test.sh.
if [ -z "${MERCURY_EMIT_LIB:-}" ]; then mkdir -p "$TMP/legacy-bin"; cp "$LIB" "$TMP/legacy-bin/mercury-emit.sh"; LIB="$TMP/legacy-bin/mercury-emit.sh"; fi
SPOOL="$TMP/telemetry"

# Run a snippet under a FRESH `set -euo pipefail` shell that sources the lib; success = it prints the
# sentinel and exits 0 (i.e. m_emit did not kill the strict caller).
survives() { # name, snippet
  local out rc
  out="$(MERCURY_TELEMETRY_DIR="$SPOOL" bash -c "set -euo pipefail; . '$LIB' 2>/dev/null || true; $2; echo __SURVIVED__" 2>/dev/null)"; rc=$?
  if [ "$rc" -eq 0 ] && has "__SURVIVED__" "$out"; then ok "$1"; else bad "$1 (rc=$rc out=$out)"; fi
}

survives "survive-before-init"        "m_emit live dispatch live.test success"
survives "survive-unset-identity-env" "unset MERCURY_SESSION_ID MERCURY_LAUNCH_ID MERCURY_AGENT MERCURY_TASK_ID; m_emit live dispatch live.test blocked"
survives "survive-in-cmd-subst"       "x=\$(m_emit live dispatch live.test retried); echo \"[\$x]\""
survives "survive-empty-args"         "m_emit"
survives "survive-partial-args"       "m_emit live"
survives "survive-junk-kv"            "m_emit live dispatch live.test success 'msg=a\"b	c' weird"
survives "survive-unwritable-spool"   "export MERCURY_TELEMETRY_DIR='$TMP/ro'; mkdir -p \$MERCURY_TELEMETRY_DIR; chmod 0555 \$MERCURY_TELEMETRY_DIR; m_emit live dispatch live.test degraded"
# HOME unset must not crash (spool path derives from it)
survives "survive-unset-home"         "unset HOME; m_emit live dispatch live.test success"

# ---- zero stdout / zero stderr (hooks land inside command-substituted functions) ----
. "$LIB" 2>/dev/null || true
export MERCURY_TELEMETRY_DIR="$SPOOL"
OUT="$(m_emit live dispatch live.hygiene success 2>"$TMP/err")";
[ -z "$OUT" ] && ok "m_emit-silent-stdout" || bad "m_emit-silent-stdout (got '$OUT')"
[ ! -s "$TMP/err" ] && ok "m_emit-silent-stderr" || bad "m_emit-silent-stderr"

# ---- the event landed in the spool with the expanded envelope + auto-label ----
EVENTS="$(cat "$SPOOL"/events/*.ndjson 2>/dev/null || true)"
has '"schema":"mforensic-v1"' "$EVENTS" && ok "envelope-schema" || bad "envelope-schema"
has '"event_type":"live.hygiene"' "$EVENTS" && ok "envelope-event-type" || bad "envelope-event-type"
has '"outcome":"success"' "$EVENTS" && ok "envelope-auto-label" || bad "envelope-auto-label"
has '"capture_point":"dispatch"' "$EVENTS" && ok "envelope-capture-point" || bad "envelope-capture-point"
has '"subsystem":"live"' "$EVENTS" && ok "envelope-subsystem" || bad "envelope-subsystem"

# ---- identity is threaded from env + spool ----
MERCURY_TELEMETRY_DIR="$SPOOL" MERCURY_AGENT=claude-code MERCURY_SESSION_ID=s-test MERCURY_TASK_ID=T-1 \
  bash -c ". '$LIB'; m_emit plan plan-event plan.phase-dispatched success actor=claude-code" 2>/dev/null
LAST="$(cat "$SPOOL"/events/*.ndjson 2>/dev/null | tail -1)"
has '"agent":"claude-code"' "$LAST" && ok "identity-agent" || bad "identity-agent"
has '"session_id":"s-test"' "$LAST" && ok "identity-session" || bad "identity-session"
has '"task_id":"T-1"' "$LAST" && ok "identity-task" || bad "identity-task"
has '"install_id":"' "$LAST" && ok "identity-install" || bad "identity-install"

# ---- closed outcome vocabulary: known label flagged trusted, unknown flagged untrusted ----
MERCURY_TELEMETRY_DIR="$SPOOL" bash -c ". '$LIB'; m_emit live dispatch live.k needs_info" 2>/dev/null
has '"outcome":"needs_info","label_known":true' "$(cat "$SPOOL"/events/*.ndjson 2>/dev/null | tail -1)" && ok "vocab-known-trusted" || bad "vocab-known-trusted"
MERCURY_TELEMETRY_DIR="$SPOOL" bash -c ". '$LIB'; m_emit live dispatch live.k bogus_outcome" 2>/dev/null
has '"label_known":false' "$(cat "$SPOOL"/events/*.ndjson 2>/dev/null | tail -1)" && ok "vocab-unknown-flagged" || bad "vocab-unknown-flagged"

# ---- every emitted line is valid JSON ----
if command -v python3 >/dev/null 2>&1; then
  cat "$SPOOL"/events/*.ndjson 2>/dev/null | python3 -c 'import sys,json
[json.loads(l) for l in sys.stdin if l.strip()]' >/dev/null 2>&1 && ok "events-valid-json" || bad "events-valid-json"
else ok "events-valid-json (no python3; skipped)"; fi

# ---- the stub pattern: absent lib -> m_emit is a guaranteed no-op, caller survives ----
STUBOUT="$(bash -c 'set -euo pipefail
  [ -f /no/such/mercury-emit.sh ] && . /no/such/mercury-emit.sh 2>/dev/null || true
  type m_emit >/dev/null 2>&1 || m_emit() { :; }
  m_emit anything at all here
  echo __STUB_SURVIVED__' 2>/dev/null)"
has "__STUB_SURVIVED__" "$STUBOUT" && ok "stub-noop-survives" || bad "stub-noop-survives"

# ---- label registry exists and every outcome it names is in the closed vocabulary ----
VOCAB="success validated needs_info asked_operator blocked refused retried fell_back degraded suppressed superseded deferred recovered gave_up rolled_back noop"
if [ -f "$REGISTRY" ]; then
  ok "registry-present"
  badlabel=""
  while IFS=$'\t' read -r subsystem cp etype outcomes note; do
    case "$subsystem" in ''|'#'*) continue ;; esac
    for o in $outcomes; do
      case " $VOCAB " in *" $o "*) : ;; *) badlabel="$badlabel $etype:$o" ;; esac
    done
  done < "$REGISTRY"
  [ -z "$badlabel" ] && ok "registry-outcomes-in-vocab" || bad "registry-outcomes-in-vocab ($badlabel)"
else
  bad "registry-present"; bad "registry-outcomes-in-vocab"
fi

# ---- HOOK-DRIFT GATE: every registered capture point must still have a live m_emit hook in bin/.
#      A deleted/renamed hook fails the build (this test runs in the package smoke gate). ----
BIN_DIR="$SELF_DIR/../bin"
if [ -f "$REGISTRY" ] && [ -d "$BIN_DIR" ]; then
  drift=""
  while IFS=$'\t' read -r subsystem cp etype outcomes note; do
    case "$subsystem" in ''|'#'*) continue ;; esac
    [ -n "$etype" ] || continue
    if grep -rhE 'm_emit' "$BIN_DIR" 2>/dev/null | grep -qF "\"$etype\""; then :; else drift="$drift $etype"; fi
  done < "$REGISTRY"
  [ -z "$drift" ] && ok "hook-drift-none" || bad "hook-drift-none (unhooked:$drift)"
else
  bad "hook-drift-none (registry or bin dir missing)"
fi

rm -rf "$TMP"
printf '\n== mercury-emit shipped test: %s passed, %s failed ==\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
