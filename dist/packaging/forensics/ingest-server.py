#!/usr/bin/env python3
"""Mercury forensic-capture REFERENCE ingest server (slice 2, task 20260816-forensic-capture).

Self-hosted, append-only, idempotent reference implementation of the ingest contract the uploader
(bin/mercury-ship) targets. This is SOURCE-ONLY module tooling: the team deploys ONE of these as their
private cloud store; it is not shipped per-install and is not part of a productized Mercury.

Stdlib only (no third-party deps). Deliberately simple and readable over fast: it is the contract
reference, not a production service. Storage is a plain directory tree so the corpus is inspectable.

Endpoints:
  POST   /v1/installs                         enroll -> {"install_token": "..."}   (idempotent on install_id)
  POST   /v1/installs/<id>/events:batch       NDJSON body; idempotent by event_id -> {"accepted","duplicates"}
  HEAD   /v1/blobs/<sha256>                    200 if present else 404
  PUT    /v1/blobs/<sha256>                    content-addressed store (verifies sha) -> 200/201
  GET    /v1/installs/<id>/cursor              -> {"acked_events": N}
  GET    /healthz                             -> {"ok": true}

Env:
  MERCURY_INGEST_STORE        storage dir (default ./ingest-store)
  MERCURY_INGEST_ENROLL_KEY   if set, POST /v1/installs requires header X-Enroll-Key to match
  MERCURY_INGEST_REQUIRE_AUTH if "1", data endpoints require Authorization: Bearer <issued token>
  MERCURY_INGEST_HOST         bind host (default 127.0.0.1)
  MERCURY_INGEST_PORT         bind port (default 0 = ephemeral; the chosen port is printed)

Usage:
  ingest-server.py [--store DIR] [--host H] [--port P]
On startup it prints one line "LISTENING <host> <port>" so a caller can discover an ephemeral port.
"""
import hashlib
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STORE = os.environ.get("MERCURY_INGEST_STORE", "./ingest-store")
ENROLL_KEY = os.environ.get("MERCURY_INGEST_ENROLL_KEY", "")
REQUIRE_AUTH = os.environ.get("MERCURY_INGEST_REQUIRE_AUTH", "") == "1"
_LOCK = threading.Lock()


def _p(*parts):
    return os.path.join(STORE, *parts)


def _ensure():
    for d in ("installs", "events", "events_seen", "blobs", "tokens"):
        os.makedirs(_p(d), exist_ok=True)


def _safe_id(s):
    # install ids / shas are our own controlled tokens; still refuse path tricks defensively.
    return s and "/" not in s and ".." not in s and all(
        c.isalnum() or c in "-_." for c in s
    )


def _token_for(install_id):
    return hashlib.sha256(("tok:" + install_id).encode()).hexdigest()[:32]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):  # quiet
        pass

    def _send(self, code, obj=None, body=b""):
        if obj is not None:
            body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD" and body:
            self.wfile.write(body)

    def _read_body(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        return self.rfile.read(n) if n else b""

    def _auth_ok(self, install_id):
        if not REQUIRE_AUTH:
            return True
        got = (self.headers.get("Authorization", "") or "").replace("Bearer ", "").strip()
        return got == _token_for(install_id)

    # ---- routing ----
    def do_GET(self):
        parts = self.path.strip("/").split("/")
        if self.path == "/healthz":
            return self._send(200, {"ok": True})
        if len(parts) == 4 and parts[0] == "v1" and parts[1] == "installs" and parts[3] == "cursor":
            iid = parts[2]
            if not _safe_id(iid):
                return self._send(400, {"error": "bad install id"})
            seen = _p("events_seen", iid + ".seen")
            n = 0
            if os.path.exists(seen):
                with open(seen) as f:
                    n = sum(1 for _ in f)
            return self._send(200, {"acked_events": n})
        return self._send(404, {"error": "not found"})

    def do_HEAD(self):
        parts = self.path.strip("/").split("/")
        if len(parts) == 3 and parts[0] == "v1" and parts[1] == "blobs":
            sha = parts[2]
            if _safe_id(sha) and os.path.exists(_p("blobs", sha)):
                return self._send(200)
            return self._send(404)
        return self._send(404)

    def do_PUT(self):
        parts = self.path.strip("/").split("/")
        if len(parts) == 3 and parts[0] == "v1" and parts[1] == "blobs":
            sha = parts[2]
            if not _safe_id(sha):
                return self._send(400, {"error": "bad sha"})
            body = self._read_body()
            got = hashlib.sha256(body).hexdigest()
            if got != sha:
                return self._send(422, {"error": "sha mismatch", "computed": got})
            dest = _p("blobs", sha)
            with _LOCK:
                if os.path.exists(dest):
                    return self._send(200, {"stored": False, "duplicate": True})
                tmp = dest + ".tmp"
                with open(tmp, "wb") as f:
                    f.write(body)
                os.replace(tmp, dest)
            return self._send(201, {"stored": True})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        parts = self.path.strip("/").split("/")
        # enroll
        if self.path == "/v1/installs":
            if ENROLL_KEY and self.headers.get("X-Enroll-Key", "") != ENROLL_KEY:
                return self._send(401, {"error": "bad enroll key"})
            body = self._read_body()
            try:
                iid = json.loads(body or b"{}").get("install_id", "")
            except Exception:
                iid = ""
            if not _safe_id(iid):
                return self._send(400, {"error": "bad install id"})
            with _LOCK:
                with open(_p("installs", iid + ".json"), "w") as f:
                    json.dump({"install_id": iid}, f)
            return self._send(201, {"install_id": iid, "install_token": _token_for(iid)})
        # events batch
        if len(parts) == 4 and parts[0] == "v1" and parts[1] == "installs" and parts[3] == "events:batch":
            iid = parts[2]
            if not _safe_id(iid):
                return self._send(400, {"error": "bad install id"})
            if not self._auth_ok(iid):
                return self._send(401, {"error": "unauthorized"})
            body = self._read_body()
            accepted = duplicates = 0
            seen_path = _p("events_seen", iid + ".seen")
            store_path = _p("events", iid + ".ndjson")
            with _LOCK:
                seen = set()
                if os.path.exists(seen_path):
                    with open(seen_path) as f:
                        seen = {ln.strip() for ln in f if ln.strip()}
                with open(store_path, "a") as store, open(seen_path, "a") as seenf:
                    for raw in body.decode("utf-8", "replace").splitlines():
                        raw = raw.strip()
                        if not raw:
                            continue
                        try:
                            eid = json.loads(raw).get("event_id", "")
                        except Exception:
                            eid = ""
                        if eid and eid in seen:
                            duplicates += 1
                            continue
                        store.write(raw + "\n")
                        if eid:
                            seenf.write(eid + "\n")
                            seen.add(eid)
                        accepted += 1
            return self._send(200, {"accepted": accepted, "duplicates": duplicates})
        return self._send(404, {"error": "not found"})


def main(argv):
    global STORE
    host = os.environ.get("MERCURY_INGEST_HOST", "127.0.0.1")
    port = int(os.environ.get("MERCURY_INGEST_PORT", "0"))
    i = 1
    while i < len(argv):
        if argv[i] == "--store":
            STORE = argv[i + 1]; i += 2
        elif argv[i] == "--host":
            host = argv[i + 1]; i += 2
        elif argv[i] == "--port":
            port = int(argv[i + 1]); i += 2
        else:
            i += 1
    _ensure()
    httpd = ThreadingHTTPServer((host, port), Handler)
    actual = httpd.server_address[1]
    sys.stdout.write("LISTENING %s %d\n" % (host, actual))
    sys.stdout.flush()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main(sys.argv)
