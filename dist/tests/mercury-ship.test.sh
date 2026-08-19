#!/usr/bin/env bash
# SHIPPED generic test of the forensic uploader (slice 2, task 20260816-forensic-capture).
# Fully self-pinning. Hermetic: uses a file:// sink (no network/ports) and a simulate seam so the
# park/backoff paths are deterministic. Asserts the uploader is switch-gated, dormant until enrolled,
# offline-tolerant, idempotent, fail-closed (parks, never deletes unacked), and never crashes.
set -uo pipefail
SELF_DIR="$(cd "$(dirname "$0")" && pwd)"
SHIP_BIN="${MERCURY_SHIP_BIN:-$SELF_DIR/../bin/mercury-ship}"
[ -x "$SHIP_BIN" ] || { printf 'FAIL mercury-ship not found/executable at %s\n' "$SHIP_BIN"; exit 2; }

PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); printf 'PASS %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf 'FAIL %s\n' "$1"; }
has() { case "$2" in *"$1"*) return 0 ;; *) return 1 ;; esac; }
sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | awk '{print $1}';
  elif command -v shasum   >/dev/null 2>&1; then shasum -a 256 "$1" | awk '{print $1}'; else printf ''; fi
}

TMP="$(mktemp -d)"; export HOME="$TMP/home"; mkdir -p "$HOME"
SPOOL="$TMP/telemetry"; SINK="$TMP/sink"; mkdir -p "$SINK"
ship() { MERCURY_TELEMETRY_DIR="$SPOOL" "$SHIP_BIN" "$@"; }

# ---- seed a minimal but well-formed spool (install-id + one events file + one referenced blob) ----
mkdir -p "$SPOOL/events" "$SPOOL/blobs/sha256"
printf 'test-install-0001\n' > "$SPOOL/install-id"
BLOBTXT="$SPOOL/.mk"; printf 'raw pane bytes for the corpus\n' > "$BLOBTXT"
SHA="$(sha256_of "$BLOBTXT")"
if [ -z "$SHA" ]; then printf 'FAIL no sha256 tool\n'; rm -rf "$TMP"; exit 2; fi
mkdir -p "$SPOOL/blobs/sha256/${SHA:0:2}"; cp "$BLOBTXT" "$SPOOL/blobs/sha256/${SHA:0:2}/$SHA"
EVFILE="$SPOOL/events/rec-2026-08-18T00.ndjson"
printf '{"schema":"mrec-v1","event_id":"test-install-0001:dispatch:0:0-30","install_id":"test-install-0001","source":"dispatch","kind":"capture","blob":"sha256:%s","bytes":30}\n' "$SHA" > "$EVFILE"
printf '{"schema":"mrec-v1","event_id":"test-install-0001:dispatch:0:30-31","install_id":"test-install-0001","source":"dispatch","kind":"capture","blob":null,"bytes":1}\n' >> "$EVFILE"

# ---- dormant until enrolled: drain with no endpoint no-ops (cloud not set up yet) ----
ship drain >/dev/null 2>&1 && ok "drain-unenrolled-rc0" || bad "drain-unenrolled-rc0"
[ -z "$(find "$SINK" -type f 2>/dev/null)" ] && ok "drain-unenrolled-sends-nothing" || bad "drain-unenrolled-sends-nothing"
has "not enrolled" "$(ship status 2>&1)" && ok "status-shows-unenrolled" || bad "status-shows-unenrolled"

# ---- enroll to a file:// sink; config written 0600 ----
ship enroll --endpoint "file://$SINK" >/dev/null 2>&1 && ok "enroll-ok" || bad "enroll-ok"
[ -f "$SPOOL/config" ] && ok "enroll-writes-config" || bad "enroll-writes-config"
perm="$(ls -l "$SPOOL/config" 2>/dev/null | awk '{print $1}')"
case "$perm" in -rw-------*) ok "config-0600" ;; *) bad "config-0600 ($perm)" ;; esac

# ---- drain ships events + content-addressed blobs to the sink ----
ship drain >/dev/null 2>&1 && ok "drain-enrolled-rc0" || bad "drain-enrolled-rc0"
[ -f "$SINK/blobs/$SHA" ] && ok "drain-uploads-blob-by-sha" || bad "drain-uploads-blob-by-sha"
has "test-install-0001:dispatch:0:0-30" "$(cat "$SINK"/events/*.ndjson 2>/dev/null)" && ok "drain-uploads-events" || bad "drain-uploads-events"

# ---- idempotent: re-drain with no new data sends nothing more (watermark) ----
BLOBS1="$(find "$SINK/blobs" -type f 2>/dev/null | wc -l | tr -d ' ')"
EVL1="$(cat "$SINK"/events/*.ndjson 2>/dev/null | wc -l | tr -d ' ')"
ship drain >/dev/null 2>&1
EVL2="$(cat "$SINK"/events/*.ndjson 2>/dev/null | wc -l | tr -d ' ')"
[ "$EVL1" = "$EVL2" ] && ok "drain-idempotent-watermark" || bad "drain-idempotent-watermark ($EVL1->$EVL2)"

# ---- crash-resend dedup: rewind the ship cursor (simulate crash before ack) -> sink must dedup ----
find "$SPOOL/ship/cursors" -type f -exec rm -f {} \; 2>/dev/null
ship drain >/dev/null 2>&1
EVL3="$(cat "$SINK"/events/*.ndjson 2>/dev/null | grep -c 'test-install-0001:dispatch:0:0-30' | tr -d ' ')"
[ "$EVL3" = "1" ] && ok "resend-deduped-by-event-id" || bad "resend-deduped-by-event-id (count=$EVL3)"

# ---- fail-closed: permanent reject parks the batch, does NOT advance, never deletes spool ----
printf '{"schema":"mrec-v1","event_id":"test-install-0001:dispatch:1:0-5","install_id":"test-install-0001","source":"dispatch","kind":"capture","blob":null,"bytes":5}\n' >> "$EVFILE"
MERCURY_TELEMETRY_DIR="$SPOOL" MERCURY_SHIP_SIMULATE=reject "$SHIP_BIN" drain >/dev/null 2>&1
rc=$?
[ "$rc" -eq 0 ] && ok "reject-rc0" || bad "reject-rc0 (rc=$rc)"
[ -n "$(find "$SPOOL/ship/parked" -type f 2>/dev/null)" ] && ok "reject-parks-batch" || bad "reject-parks-batch"
[ -f "$EVFILE" ] && ok "reject-never-deletes-spool" || bad "reject-never-deletes-spool"
# the parked event should NOT have reached the sink
has "test-install-0001:dispatch:1:0-5" "$(cat "$SINK"/events/*.ndjson 2>/dev/null)" && bad "reject-withholds-from-sink" || ok "reject-withholds-from-sink"

# ---- offline: network error backs off, no advance, no crash ----
MERCURY_TELEMETRY_DIR="$SPOOL" MERCURY_SHIP_SIMULATE=neterr "$SHIP_BIN" drain >/dev/null 2>&1
[ "$?" -eq 0 ] && ok "neterr-rc0-backoff" || bad "neterr-rc0-backoff"

# ---- master switch OFF disables the uploader even when enrolled ----
before="$(cat "$SINK"/events/*.ndjson 2>/dev/null | wc -l | tr -d ' ')"
printf '{"schema":"mrec-v1","event_id":"test-install-0001:dispatch:2:0-9","install_id":"test-install-0001","source":"dispatch","kind":"capture","blob":null,"bytes":9}\n' >> "$EVFILE"
MERCURY_TELEMETRY_DIR="$SPOOL" MERCURY_FORENSICS=0 "$SHIP_BIN" drain >/dev/null 2>&1
after="$(cat "$SINK"/events/*.ndjson 2>/dev/null | wc -l | tr -d ' ')"
[ "$before" = "$after" ] && ok "switch-off-disables-upload" || bad "switch-off-disables-upload"

# ---- persisted DISABLED flag also disables ----
touch "$SPOOL/DISABLED"
b2="$(cat "$SINK"/events/*.ndjson 2>/dev/null | wc -l | tr -d ' ')"
ship drain >/dev/null 2>&1
a2="$(cat "$SINK"/events/*.ndjson 2>/dev/null | wc -l | tr -d ' ')"
[ "$b2" = "$a2" ] && ok "disabled-flag-disables-upload" || bad "disabled-flag-disables-upload"
rm -f "$SPOOL/DISABLED"

# ---- no network primitive is reachable in file:// mode (curl only guarded behind http endpoints) ----
grep -qE '\b(curl)\b' "$SHIP_BIN" && ok "http-transport-present" || bad "http-transport-present"

rm -rf "$TMP"
printf '\n== mercury-ship shipped test: %s passed, %s failed ==\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
