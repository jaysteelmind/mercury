#!/usr/bin/env bash
# SHIPPED generic test of the forensic-capture MODULE supervisor + switch + live wiring
# (slice 2, task 20260816-forensic-capture). Proves the module is switchable, delegates capture+upload,
# and that the live-coordinator hook is guarded + removable (core Mercury does not depend on it).
set -uo pipefail
SELF_DIR="$(cd "$(dirname "$0")" && pwd)"
FOR_BIN="${MERCURY_FORENSICS_BIN:-$SELF_DIR/../bin/mercury-forensics}"
LIVE_SRC="${MERCURY_LIVE_SRC:-$SELF_DIR/../bin/mercury-live}"
[ -x "$FOR_BIN" ] || { printf 'FAIL mercury-forensics not found/executable at %s\n' "$FOR_BIN"; exit 2; }

PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); printf 'PASS %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf 'FAIL %s\n' "$1"; }
has() { case "$2" in *"$1"*) return 0 ;; *) return 1 ;; esac; }

TMP="$(mktemp -d)"; export HOME="$TMP/home"; mkdir -p "$HOME"
SPOOL="$TMP/telemetry"; SINK="$TMP/sink"; LIVE="$TMP/live"; mkdir -p "$SINK" "$LIVE"
printf 'dispatch line A\ndispatch line B\n' > "$LIVE/dispatch.log"
mf() { MERCURY_TELEMETRY_DIR="$SPOOL" MERCURY_LIVE_DIR="$LIVE" "$FOR_BIN" "$@"; }

# ---- tick captures locally; upload dormant until enrolled ----
mf tick >/dev/null 2>&1 && ok "tick-rc0" || bad "tick-rc0"
[ -n "$(find "$SPOOL/events" -type f 2>/dev/null)" ] && ok "tick-captures-locally" || bad "tick-captures-locally"
[ -z "$(find "$SINK" -type f 2>/dev/null)" ] && ok "tick-upload-dormant-unenrolled" || bad "tick-upload-dormant-unenrolled"

# ---- enroll through the module, then tick uploads ----
mf enroll --endpoint "file://$SINK" >/dev/null 2>&1 && ok "module-enroll" || bad "module-enroll"
[ -f "$SPOOL/config" ] && ok "module-enroll-writes-config" || bad "module-enroll-writes-config"
printf 'dispatch line C\n' >> "$LIVE/dispatch.log"
mf tick >/dev/null 2>&1
[ -n "$(find "$SINK/events" -type f 2>/dev/null)" ] && ok "tick-uploads-when-enrolled" || bad "tick-uploads-when-enrolled"

# ---- persisted switch: disable -> tick no-ops; enable -> resumes ----
mf disable >/dev/null 2>&1
[ -e "$SPOOL/DISABLED" ] && ok "disable-writes-flag" || bad "disable-writes-flag"
EV_BEFORE="$(cat "$SPOOL"/events/*.ndjson 2>/dev/null | wc -l | tr -d ' ')"
printf 'while disabled 1\nwhile disabled 2\n' >> "$LIVE/dispatch.log"
mf tick >/dev/null 2>&1
EV_AFTER="$(cat "$SPOOL"/events/*.ndjson 2>/dev/null | wc -l | tr -d ' ')"
[ "$EV_BEFORE" = "$EV_AFTER" ] && ok "disabled-tick-noop" || bad "disabled-tick-noop"
mf enable >/dev/null 2>&1
[ ! -e "$SPOOL/DISABLED" ] && ok "enable-clears-flag" || bad "enable-clears-flag"
mf tick >/dev/null 2>&1
EV_RESUME="$(cat "$SPOOL"/events/*.ndjson 2>/dev/null | wc -l | tr -d ' ')"
[ "$EV_RESUME" -gt "$EV_AFTER" ] && ok "enable-resumes-capture" || bad "enable-resumes-capture"

# ---- env master switch off -> tick no-ops ----
printf 'env off line\n' >> "$LIVE/dispatch.log"
EV_B="$(cat "$SPOOL"/events/*.ndjson 2>/dev/null | wc -l | tr -d ' ')"
MERCURY_TELEMETRY_DIR="$SPOOL" MERCURY_LIVE_DIR="$LIVE" MERCURY_FORENSICS=0 "$FOR_BIN" tick >/dev/null 2>&1
EV_A="$(cat "$SPOOL"/events/*.ndjson 2>/dev/null | wc -l | tr -d ' ')"
[ "$EV_B" = "$EV_A" ] && ok "env-switch-off-noop" || bad "env-switch-off-noop"

# ---- status + removal help ----
S="$(mf status 2>&1)"
has "MODULE" "$S" && has "switch:" "$S" && ok "status-reports-switch" || bad "status-reports-switch"
has "REMOVE" "$(mf remove-help 2>&1)" && ok "remove-help-present" || bad "remove-help-present"

# ---- live coordinator hook: delegates to the module, guarded + REMOVABLE ----
if [ -f "$LIVE_SRC" ]; then
  L="$(cat "$LIVE_SRC" 2>/dev/null || true)"
  has "mercury-forensics" "$L" && ok "live-references-module" || bad "live-references-module"
  has "run_forensics_module" "$L" && ok "live-has-wrapper" || bad "live-has-wrapper"
  # the module run invocation must be || true-guarded
  grep -nE 'FORENSICS_BIN".*run|mercury-forensics.*run' "$LIVE_SRC" | grep -q '|| true' && ok "live-module-guarded" || bad "live-module-guarded"
  # REMOVABILITY: registration is gated on the module binary existing, so deleting it disables cleanly
  grep -q '\[ -x "\$FORENSICS_BIN" \]' "$LIVE_SRC" && ok "live-gated-on-module-presence" || bad "live-gated-on-module-presence"
  # the master switch is the toggle
  has 'MERCURY_FORENSICS' "$L" && ok "live-master-switch" || bad "live-master-switch"
  # the old slice-1 direct wiring is gone (fully delegated)
  has 'watch_flight_recorder' "$L" && bad "live-old-wiring-removed" || ok "live-old-wiring-removed"
else
  for n in live-references-module live-has-wrapper live-module-guarded live-gated-on-module-presence live-master-switch live-old-wiring-removed; do ok "$n (live src absent; skipped)"; done
fi

# ---- the launcher exposes the module as `mercury forensics ...` (delegates to the module bin) ----
LAUNCHER="$SELF_DIR/../bin/mercury"
if [ -f "$LAUNCHER" ]; then
  grep -qE '^  forensics\)' "$LAUNCHER" && grep -q 'bin/mercury-forensics' "$LAUNCHER" && ok "launcher-forensics-subcommand" || bad "launcher-forensics-subcommand"
else
  ok "launcher-forensics-subcommand (launcher absent; skipped)"
fi

# ---- the module must survive `mercury init --refresh` (which REMOVEs managed/bin + managed/packaging
#      then re-applies the scaffold). The emit lib + reference server + label registry are not
#      template-sourced, so mercury-init must explicitly stage them or an update would wipe them. ----
INIT_SRC="$SELF_DIR/../bin/mercury-init"
if [ -f "$INIT_SRC" ]; then
  grep -q 'mercury-emit.sh' "$INIT_SRC" && ok "refresh-preserves-emit-lib" || bad "refresh-preserves-emit-lib"
  grep -q 'packaging/forensics' "$INIT_SRC" && ok "refresh-preserves-forensics-tooling" || bad "refresh-preserves-forensics-tooling"
else
  ok "refresh-preserves-emit-lib (init absent; skipped)"; ok "refresh-preserves-forensics-tooling (skipped)"
fi

rm -rf "$TMP"
printf '\n== mercury-forensics shipped test: %s passed, %s failed ==\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
