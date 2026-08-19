# Deploying the Mercury forensic-capture ingest server (on-network / NAS)

This is the self-hosted store the uploader (`mercury-ship`) drains into. It is part of the **removable
forensic-capture module** — if you productize Mercury without the feature, none of this ships.

Recommended for a team on one network / VPN: run the reference server on your **Linux NAS** (or any
small always-on Linux box) and reach it from every Mercury install over your LAN or, better,
**Tailscale/WireGuard**. Blobs and the event index are plain files under one data directory, so the
corpus stays on-prem, there is zero egress cost, and training later is just reading the disk.

The server is `ingest-server.py` (python3 stdlib only — no third-party dependencies).

---

## What it stores

One data directory (mount it on your redundant NAS storage), laid out as:

    <data>/blobs/<sha256>            content-addressed raw blobs (transcripts, pane capture, git patches)
    <data>/events/<install>.ndjson  structured, auto-labeled events (append-only, deduped by event_id)
    <data>/events_seen/<install>.seen  dedup index
    <data>/installs/<install>.json  enrolled installs

Back up this one directory and you have backed up the entire corpus.

---

## Option A — Docker (portable: Synology, TrueNAS SCALE, plain Linux)

1. Copy this `packaging/forensics/` directory to the NAS (it has the `Dockerfile`,
   `docker-compose.yml`, and `ingest-server.py`).
2. Create a `.env` next to `docker-compose.yml` with a strong shared secret and the data path:

       MERCURY_INGEST_ENROLL_KEY=$(openssl rand -hex 24)
       INGEST_DATA=/volume1/mercury-ingest        # a path on your big NAS storage

3. Bring it up:

       docker compose up -d --build

4. Confirm it is healthy:

       curl -s http://<nas-host>:8787/healthz     # -> {"ok": true}

## Option B — systemd (plain Linux box, no Docker)

Use `mercury-ingest.service` (instructions in its header): copy `ingest-server.py` to
`/opt/mercury-ingest/`, create the data dir `/srv/mercury-ingest`, put
`MERCURY_INGEST_ENROLL_KEY=...` in `/etc/mercury-ingest.env` (chmod 600), then
`systemctl enable --now mercury-ingest`.

---

## Networking & TLS (keep it private)

Do **not** expose port 8787 to the public internet. Two good options:

- **Tailscale (recommended):** install Tailscale on the NAS and on each dev machine. Installs then
  reach the server at its Tailscale name, e.g. `http://nas.tailnet-name.ts.net:8787`. Traffic is
  encrypted by Tailscale (WireGuard); no certificates to manage. Optionally use `tailscale serve` to
  get an HTTPS front door.
- **LAN + reverse proxy:** if everything is on one LAN and you want TLS, front the server with Caddy
  (automatic local certs) and point installs at `https://<nas>`.

Auth is on by default in the provided configs (`MERCURY_INGEST_REQUIRE_AUTH=1`): enrollment requires
the shared `MERCURY_INGEST_ENROLL_KEY`, and every install then uses a per-install Bearer token.

---

## Point Mercury installs at it

On each machine, enroll once (the enroll key authorizes issuing a per-install token):

    MERCURY_TELEMETRY_ENROLL_KEY=<same secret> \
      mercury-forensics enroll --endpoint http://<nas-host-or-tailscale-name>:8787

Then confirm and drain:

    mercury-forensics status      # endpoint shown, enrolled: yes (token)
    mercury-forensics tick        # captures + uploads one pass (the live coordinator does this on a loop)

Verify server-side that the corpus is growing:

    ls <data>/blobs | head ; wc -l <data>/events/*.ndjson

The uploader is offline-tolerant and idempotent: if the NAS is down, installs keep capturing locally
and drain when it returns; re-sending never duplicates (content-addressed blobs + event_id dedup).

---

## Backups, retention, scaling

- **Backups:** snapshot/replicate the `<data>` directory to a second disk or offsite target. It is
  just files; a periodic `rsync`/NAS snapshot is enough.
- **Retention:** the corpus is meant to be permanent history + a training set — keep it. If you ever
  prune, prune by age at the blob/event level; nothing depends on deletion.
- **Scaling:** the flat-file event index is fine at team scale (a handful of installs). If event
  volume grows enough that queries feel slow, migrate the event index to Postgres/SQLite behind the
  same HTTP contract — the endpoints and on-disk blob layout do not change.

## Rotating the shared secret

Change `MERCURY_INGEST_ENROLL_KEY` on the server and re-enroll installs. Per-install tokens already
bound blast radius; a leaked enroll key only lets someone enroll a new install, not read the corpus
(the ingest plane has no read API on install tokens).

## Training export (later)

Today the corpus is directly readable on the NAS (`<data>/events` + `<data>/blobs`). Slice 5 adds a
first-class export CLI (dataset manifest joining turns + events + blob bundles per project/time-range)
so the training pipeline has a stable contract instead of reading the store's internals.
