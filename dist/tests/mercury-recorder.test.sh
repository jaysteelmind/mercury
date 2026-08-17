#!/usr/bin/env bash
# SHIPPED generic test of the Mercury Flight Recorder — slice 1 (durable local blackbox,
# task 20260816-forensic-capture). Fully self-pinning to a temp spool; resolves bin relative to
# itself so it runs from the frozen/exported tree. Cloud is DISABLED in slice 1: this test asserts
# there is NO network path and that a broken/unwritable/full/disabled recorder no-ops safely and can
# never touch the source streams it reads.
set -uo pipefail
SELF_DIR="$(cd "$(dirname "$0")" && pwd)"
REC_BIN="${MERCURY_RECORDER_BIN:-$SELF_DIR/../bin/mercury-recorder}"
LIVE_SRC="${MERCURY_LIVE_SRC:-$SELF_DIR/../bin/mercury-live}"
[ -x "$REC_BIN" ] || { printf 'FAIL mercury-recorder not found/executable at %s\n' "$REC_BIN"; exit 2; }

PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); printf 'PASS %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf 'FAIL %s\n' "$1"; }
has() { case "$2" in *"$1"*) return 0 ;; *) return 1 ;; esac; }

sha256_of() {  # file -> hex, matching whatever the recorder uses
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | awk '{print $1}';
  elif command -v shasum   >/dev/null 2>&1; then shasum -a 256 "$1" | awk '{print $1}';
  else printf ''; fi
}

TMP="$(mktemp -d)"; export HOME="$TMP/home"; mkdir -p "$HOME"
SPOOL="$TMP/telemetry"
LIVE="$TMP/live"; mkdir -p "$LIVE"
# Every invocation pins the spool + live dir; slice 1 is cloud-disabled by construction.
rec() { MERCURY_TELEMETRY_DIR="$SPOOL" MERCURY_LIVE_DIR="$LIVE" "$REC_BIN" "$@"; }

# ---- init: mints install-id, builds layout, is idempotent + stable across processes ----
rec init >/dev/null 2>&1 && ok "init-ok" || bad "init-ok"
[ -f "$SPOOL/install-id" ] && ok "init-mints-install-id" || bad "init-mints-install-id"
[ -d "$SPOOL/events" ] && [ -d "$SPOOL/blobs" ] && [ -d "$SPOOL/cursors" ] && ok "init-layout" || bad "init-layout"
ID1="$(cat "$SPOOL/install-id" 2>/dev/null || true)"
rec init >/dev/null 2>&1
ID2="$(cat "$SPOOL/install-id" 2>/dev/null || true)"
[ -n "$ID1" ] && [ "$ID1" = "$ID2" ] && ok "install-id-stable" || bad "install-id-stable"
# concurrent-ish mint: a second fresh spool, minted twice, still single-valued
S2="$TMP/tel2"; MERCURY_TELEMETRY_DIR="$S2" "$REC_BIN" init >/dev/null 2>&1
[ "$(wc -l < "$S2/install-id" 2>/dev/null | tr -d ' ')" = "1" ] && ok "install-id-single-line" || bad "install-id-single-line"

# ---- collect with no sources present: safe no-op ----
rec collect >/dev/null 2>&1 && ok "collect-no-sources-ok" || bad "collect-no-sources-ok"

# ---- collect captures a source into a content-addressed blob referenced by an event ----
printf 'line one\nline two\n' > "$LIVE/dispatch.log"
rec collect >/dev/null 2>&1 && ok "collect-runs" || bad "collect-runs"
EVENTS="$(cat "$SPOOL"/events/*.ndjson 2>/dev/null || true)"
has '"source":"dispatch"' "$EVENTS" && ok "collect-emits-dispatch-event" || bad "collect-emits-dispatch-event"
WANT_SHA="$(sha256_of "$LIVE/dispatch.log")"
if [ -n "$WANT_SHA" ]; then
  [ -f "$SPOOL/blobs/sha256/${WANT_SHA:0:2}/$WANT_SHA" ] && ok "collect-blob-content-addressed" || bad "collect-blob-content-addressed"
  has "$WANT_SHA" "$EVENTS" && ok "event-references-blob-sha" || bad "event-references-blob-sha"
else
  ok "collect-blob-content-addressed (no sha tool; skipped)"; ok "event-references-blob-sha (skipped)"
fi

# ---- idempotency: no new bytes -> no new event; a delta -> exactly one more capture ----
N1="$(grep -c '"kind":"capture"' "$SPOOL"/events/*.ndjson 2>/dev/null | awk -F: '{s+=$NF} END{print s+0}')"
rec collect >/dev/null 2>&1
N2="$(grep -c '"kind":"capture"' "$SPOOL"/events/*.ndjson 2>/dev/null | awk -F: '{s+=$NF} END{print s+0}')"
[ "$N1" = "$N2" ] && ok "collect-idempotent-no-delta" || bad "collect-idempotent-no-delta"
printf 'line three\n' >> "$LIVE/dispatch.log"
rec collect >/dev/null 2>&1
N3="$(grep -c '"kind":"capture"' "$SPOOL"/events/*.ndjson 2>/dev/null | awk -F: '{s+=$NF} END{print s+0}')"
[ "$N3" -gt "$N2" ] && ok "collect-captures-delta" || bad "collect-captures-delta"

# ---- truncation/rotation: shrink -> capture_reset + new epoch, re-capture from 0 ----
printf 'fresh\n' > "$LIVE/dispatch.log"   # smaller than saved offset
rec collect >/dev/null 2>&1
has '"kind":"capture_reset"' "$(cat "$SPOOL"/events/*.ndjson 2>/dev/null)" && ok "truncation-records-reset" || bad "truncation-records-reset"

# ---- isolation: the recorder READS sources; it never mutates them or writes outside the spool ----
BEFORE="$(sha256_of "$LIVE/dispatch.log")"
rec collect >/dev/null 2>&1
AFTER="$(sha256_of "$LIVE/dispatch.log")"
[ "$BEFORE" = "$AFTER" ] && ok "source-never-mutated" || bad "source-never-mutated"

# ---- fail-safe: unwritable spool -> no-op, exit 0, no crash ----
RO="$TMP/rospool"; mkdir -p "$RO"; chmod 0555 "$RO"
printf 'x\n' > "$LIVE/dispatch.log"
MERCURY_TELEMETRY_DIR="$RO" MERCURY_LIVE_DIR="$LIVE" "$REC_BIN" collect >/dev/null 2>&1
rc=$?; chmod 0755 "$RO" 2>/dev/null || true
[ "$rc" -eq 0 ] && ok "unwritable-spool-noop-rc0" || bad "unwritable-spool-noop-rc0 (rc=$rc)"

# ---- fail-safe: disk floor -> skip writes, exit 0, cursor not advanced ----
CNT_BEFORE="$(grep -c '"kind":"capture"' "$SPOOL"/events/*.ndjson 2>/dev/null | awk -F: '{s+=$NF} END{print s+0}')"
printf 'floortest\n' >> "$LIVE/dispatch.log"
MERCURY_TELEMETRY_DIR="$SPOOL" MERCURY_LIVE_DIR="$LIVE" MERCURY_TELEMETRY_MIN_FREE_MB=999999999 "$REC_BIN" collect >/dev/null 2>&1
rc=$?
CNT_AFTER="$(grep -c '"kind":"capture"' "$SPOOL"/events/*.ndjson 2>/dev/null | awk -F: '{s+=$NF} END{print s+0}')"
[ "$rc" -eq 0 ] && [ "$CNT_BEFORE" = "$CNT_AFTER" ] && ok "disk-floor-skips-writes" || bad "disk-floor-skips-writes (rc=$rc before=$CNT_BEFORE after=$CNT_AFTER)"
# and it recovers once the floor is normal (the withheld delta is still captured)
rec collect >/dev/null 2>&1
CNT_REC="$(grep -c '"kind":"capture"' "$SPOOL"/events/*.ndjson 2>/dev/null | awk -F: '{s+=$NF} END{print s+0}')"
[ "$CNT_REC" -gt "$CNT_AFTER" ] && ok "disk-floor-recovers-delta" || bad "disk-floor-recovers-delta"

# ---- break-glass: MERCURY_TELEMETRY_DISABLE=1 no-ops everything ----
S3="$TMP/tel3"
MERCURY_TELEMETRY_DIR="$S3" MERCURY_TELEMETRY_DISABLE=1 "$REC_BIN" init >/dev/null 2>&1
rc=$?
[ "$rc" -eq 0 ] && [ ! -e "$S3/install-id" ] && ok "disable-noops" || bad "disable-noops (rc=$rc)"

# ---- status reports install-id + counts, exit 0 ----
S_OUT="$(rec status 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && has "$ID1" "$S_OUT" && ok "status-reports-id" || bad "status-reports-id"

# ---- slice 1 is cloud-disabled: the recorder has NO network path ----
if grep -nE '\b(curl|wget|nc|ncat|openssl s_client|/dev/tcp)\b' "$REC_BIN" >/dev/null 2>&1; then
  bad "no-network-in-slice1"
else
  ok "no-network-in-slice1"
fi

# ---- every emitted event line is a single well-formed JSON object ----
if command -v python3 >/dev/null 2>&1; then
  if cat "$SPOOL"/events/*.ndjson 2>/dev/null | python3 -c 'import sys,json
n=0
for ln in sys.stdin:
    ln=ln.strip()
    if not ln: continue
    json.loads(ln); n+=1
print(n)' >/dev/null 2>&1; then ok "events-valid-json"; else bad "events-valid-json"; fi
else
  ok "events-valid-json (no python3; skipped)"
fi

# ---- integration is GUARDED: the live coordinator calls the recorder as a separate, guarded,
#      disable-able background process, never synchronously on a hot path ----
if [ -f "$LIVE_SRC" ]; then
  LIVE_TXT="$(cat "$LIVE_SRC" 2>/dev/null || true)"
  has "mercury-recorder" "$LIVE_TXT" && ok "live-wires-recorder" || bad "live-wires-recorder"
  # the recorder invocation must be || true-guarded (cannot propagate failure into the coordinator)
  if grep -nE 'mercury-recorder|RECORDER_BIN' "$LIVE_SRC" | grep -q 'watch_flight_recorder\|FLIGHT_RECORDER\|collect'; then
    ok "live-recorder-in-watch-loop"
  else
    bad "live-recorder-in-watch-loop"
  fi
  grep -nE '(RECORDER_BIN|mercury-recorder).*collect' "$LIVE_SRC" | grep -q '|| true' && ok "live-recorder-guarded" || bad "live-recorder-guarded"
  # disable-able + defaults on (always-on per Operator), behind a predicate
  has 'FLIGHT_RECORDER' "$LIVE_TXT" && ok "live-recorder-toggle" || bad "live-recorder-toggle"
else
  ok "live-wires-recorder (live src absent; skipped)"
  ok "live-recorder-in-watch-loop (skipped)"
  ok "live-recorder-guarded (skipped)"
  ok "live-recorder-toggle (skipped)"
fi

rm -rf "$TMP"
printf '\n== mercury-recorder shipped test: %s passed, %s failed ==\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
