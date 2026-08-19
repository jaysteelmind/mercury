#!/usr/bin/env bash
# SHIPPED test of the reference ingest server + the uploader's REAL http transport, end to end
# (slice 2, task 20260816-forensic-capture). Spawns the reference server on an ephemeral port and
# drains a seeded spool into it via bin/mercury-ship, proving enroll -> blob PUT -> events:batch ->
# idempotent replay -> cursor. Skip-tolerant: if python3 or curl is unavailable, it passes trivially
# (this test is NOT in the package build gate; it is a source-tree integration test).
set -uo pipefail
SELF_DIR="$(cd "$(dirname "$0")" && pwd)"
SHIP_BIN="${MERCURY_SHIP_BIN:-$SELF_DIR/../bin/mercury-ship}"
SERVER="${MERCURY_INGEST_SERVER:-$SELF_DIR/../packaging/forensics/ingest-server.py}"

PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); printf 'PASS %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf 'FAIL %s\n' "$1"; }
has() { case "$2" in *"$1"*) return 0 ;; *) return 1 ;; esac; }
sha256_of() { if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1"|awk '{print $1}'; elif command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1"|awk '{print $1}'; else printf ''; fi; }

if ! command -v python3 >/dev/null 2>&1 || ! command -v curl >/dev/null 2>&1 || [ ! -f "$SERVER" ]; then
  printf 'SKIP ingest-server test (need python3 + curl + server; environment lacks one)\n'
  printf '\n== mercury-ingest-server shipped test: 0 passed, 0 failed (skipped) ==\n'; exit 0
fi

TMP="$(mktemp -d)"; export HOME="$TMP/home"; mkdir -p "$HOME"
SPOOL="$TMP/telemetry"; STORE="$TMP/store"; mkdir -p "$STORE"
ship() { MERCURY_TELEMETRY_DIR="$SPOOL" "$SHIP_BIN" "$@"; }

# ---- seed a spool (install-id + events + one referenced blob) ----
mkdir -p "$SPOOL/events" "$SPOOL/blobs/sha256"
printf 'test-install-http\n' > "$SPOOL/install-id"
MK="$TMP/mk"; printf 'end to end corpus bytes\n' > "$MK"; SHA="$(sha256_of "$MK")"
mkdir -p "$SPOOL/blobs/sha256/${SHA:0:2}"; cp "$MK" "$SPOOL/blobs/sha256/${SHA:0:2}/$SHA"
EV="$SPOOL/events/rec-2026-08-18T01.ndjson"
printf '{"schema":"mrec-v1","event_id":"test-install-http:panes:0:0-24","install_id":"test-install-http","source":"panes","kind":"capture","blob":"sha256:%s","bytes":24}\n' "$SHA" > "$EV"

# ---- start the reference server on an ephemeral port ----
PORTF="$TMP/port"; : > "$PORTF"
MERCURY_INGEST_STORE="$STORE" python3 "$SERVER" --host 127.0.0.1 --port 0 > "$PORTF" 2>/dev/null &
SRV_PID=$!
PORT=""; i=0
while [ "$i" -lt 50 ]; do
  PORT="$(sed -n 's/^LISTENING 127.0.0.1 //p' "$PORTF" 2>/dev/null)"
  [ -n "$PORT" ] && break
  i=$((i+1)); sleep 0.1 2>/dev/null || sleep 1
done
cleanup() { kill "$SRV_PID" 2>/dev/null || true; wait "$SRV_PID" 2>/dev/null || true; rm -rf "$TMP"; }
trap cleanup EXIT
if [ -z "$PORT" ]; then bad "server-started"; printf '\n== mercury-ingest-server shipped test: %s passed, %s failed ==\n' "$PASS" "$FAIL"; exit 1; fi
ok "server-started"
EP="http://127.0.0.1:$PORT"
has '"ok": true' "$(curl -s "$EP/healthz" 2>/dev/null)" && ok "healthz" || bad "healthz"

# ---- enroll (server issues a token) then drain over real http ----
ship enroll --endpoint "$EP" >/dev/null 2>&1 && ok "enroll-http" || bad "enroll-http"
grep -q '^token=' "$SPOOL/config" 2>/dev/null && ok "enroll-stores-token" || bad "enroll-stores-token"
ship drain >/dev/null 2>&1 && ok "drain-http-rc0" || bad "drain-http-rc0"

# ---- server stored the content-addressed blob + the event ----
[ -f "$STORE/blobs/$SHA" ] && ok "server-stored-blob" || bad "server-stored-blob"
has "test-install-http:panes:0:0-24" "$(cat "$STORE/events/test-install-http.ndjson" 2>/dev/null)" && ok "server-stored-event" || bad "server-stored-event"
# blob HEAD is 200
code="$(curl -s -o /dev/null -w '%{http_code}' -I "$EP/v1/blobs/$SHA" 2>/dev/null)"
[ "$code" = "200" ] && ok "blob-head-200" || bad "blob-head-200 ($code)"

# ---- idempotent replay: rewind cursor, drain again -> server dedups, no duplicate line ----
find "$SPOOL/ship/cursors" -type f -exec rm -f {} \; 2>/dev/null
ship drain >/dev/null 2>&1
n="$(grep -c 'test-install-http:panes:0:0-24' "$STORE/events/test-install-http.ndjson" 2>/dev/null | tr -d ' ')"
[ "$n" = "1" ] && ok "server-idempotent-replay" || bad "server-idempotent-replay (count=$n)"

# ---- cursor endpoint reports acked events ----
has '"acked_events": 1' "$(curl -s "$EP/v1/installs/test-install-http/cursor" 2>/dev/null)" && ok "cursor-endpoint" || bad "cursor-endpoint"

printf '\n== mercury-ingest-server shipped test: %s passed, %s failed ==\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
