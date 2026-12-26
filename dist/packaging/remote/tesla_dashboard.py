"""Publish an optional parked-car dashboard to a new private static directory.

For a handful of hosts and sessions, poll each inventory once and each session once.
Process one bounded snapshot at a time, retaining only display fields. Time is linear
in bytes read, space is one snapshot plus the summaries. Integer ratios are capped.
A failed poll must remove previously published live data on the next refresh.
"""

import argparse
from contextlib import ExitStack
import hashlib
from http.client import HTTPException, HTTPSConnection
import json
from pathlib import Path
import re
import sys
import tempfile
import time
from urllib.parse import urlencode, urlsplit

from relay import AGENTS, CURRENT_QUESTION

# Same punctuation rule as Conversation. Ignore URL query separators.
QUESTION = re.compile(r"[?？][*_~]*(?:\s|$)")
MAX_RESPONSE = 16 * 1024 * 1024
REFRESH_SECONDS = 15
STATUS = {"Running", "Exited", "Shell", "Frozen", "Input locked"}
ROOT = Path(__file__).resolve().parent
READ_ERRORS = (HTTPException, OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError)


def relay_address(value):
    """Accept an HTTPS origin only. Never let a browser select an upstream."""
    url = urlsplit(value)
    if (url.scheme != "https" or not url.hostname or url.username is not None or
            url.path not in ("", "/") or url.query or url.fragment or url.port == 0):
        raise ValueError("Expected https://host:port")
    return url.hostname, url.port or 443


def _read(address, route):
    host, port = address
    connection = HTTPSConnection(host, port, timeout=6)
    try:
        connection.request("GET", "/v1/" + route)
        with connection.getresponse() as response:
            if response.status != 200:
                raise OSError(f"Relay returned HTTP {response.status}")
            data = response.read(MAX_RESPONSE + 1)
            if len(data) > MAX_RESPONSE:
                raise ValueError("Oversized relay response")
            return json.loads(data)
    finally:
        connection.close()


def _meter(reading):
    value, limit = reading.get("value"), reading.get("max")
    if type(value) is not int or type(limit) is not int or value < 0 or limit <= 0:
        return None
    level = reading.get("level")
    return {"percent": min(100, value * 100 // limit),
            "level": level if level in ("green", "yellow", "red") else "unknown"}


def _agent(pane, include_replies):
    messages = pane.get("messages", [])
    last = next((m for m in reversed(messages) if m["direction"] != "peer"), None)
    question = bool(last and last["direction"] == "reply" and
                    (last.get("id") == CURRENT_QUESTION or QUESTION.search(last["text"])))
    meters = pane.get("usageMeters", {})
    status = pane["status"]
    result = {"role": pane["role"], "status": status if status in STATUS else "Unknown",
              "question": question, "total": _meter(meters.get("total", {})),
              "rate": _meter(meters.get("rate", {}))}
    if include_replies:
        reply = next((m for m in reversed(messages) if m["direction"] == "reply"), None)
        if reply and reply.get("id") != CURRENT_QUESTION and isinstance(reply["text"], str):
            text = reply["text"].strip()
            result["reply"] = text[:420] + ("…" if len(text) > 420 else "")
    return result


def _session(address, session, include_replies):
    identifier = session["id"]
    name = session.get("project") or session["name"]
    if not isinstance(identifier, str) or not isinstance(name, str):
        raise ValueError("Invalid session")
    snapshot = _read(address, "snapshot?" + urlencode({"session": identifier, "reflow": "visible"}))
    agents = [_agent(pane, include_replies) for pane in snapshot["panes"] if pane["role"] in AGENTS]
    lead = snapshot.get("taskAgent") or snapshot.get("lead")
    levels = {event["level"] for event in snapshot.get("signals", [])}
    # Keep selection stable across inventory changes without publishing the launch ID.
    key = hashlib.sha256(json.dumps([address, identifier]).encode()).hexdigest()
    return {"key": key, "name": name[:80], "host": address[0].split(".")[0],
            "lead": lead if lead in AGENTS else None, "agents": agents,
            "signal": next((level for level in ("ALARM", "ALERT") if level in levels), None)}


def _collect(addresses, include_replies):
    sessions = []
    failures = 0
    started = int(time.time())
    for address in addresses:
        try:
            inventory = _read(address, "sessions")["sessions"]
            if not isinstance(inventory, list):
                raise ValueError("Invalid inventory")
        except READ_ERRORS as error:
            failures += 1
            print(f"Dashboard refresh failed on {address[0]} ({type(error).__name__}). Check the relay and Tailscale.",
                  file=sys.stderr, flush=True)
            continue
        for session in inventory:
            try:
                sessions.append(_session(address, session, include_replies))
            except READ_ERRORS as error:
                failures += 1
                print(f"Session unavailable on {address[0]} ({type(error).__name__}). Retrying next refresh.",
                      file=sys.stderr, flush=True)
    return {"updated": started, "sessions": sessions, "failures": failures}


def _publish(site, data):
    with tempfile.NamedTemporaryFile(dir=site, delete=False) as handle:
        path = Path(handle.name)
        try:
            handle.write(json.dumps(data).encode())
            handle.flush()
            path.replace(site / "status.json")
        finally:
            path.unlink(missing_ok=True)


def main():
    """Run explicitly in the foreground. No inbound listener or control API."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--relay", required=True, action="append", type=relay_address, help="Tailscale HTTPS origin")
    parser.add_argument("--site", required=True, type=Path, help="new directory under a private parent")
    parser.add_argument("--include-replies", action="store_true", help="publish up to 420 characters per agent")
    args = parser.parse_args()
    site = args.site
    try:
        with ExitStack() as cleanup:
            site.mkdir(mode=0o700)
            cleanup.callback(site.rmdir)
            sources = [ROOT / "tesla" / name for name in ("index.html", "dashboard.js", "dashboard.css")]
            sources.append(ROOT / "apple/Web/mark.svg")
            for source in sources:
                target = site / source.name
                cleanup.callback(target.unlink, missing_ok=True)
                target.write_bytes(source.read_bytes())
            cleanup.callback((site / "status.json").unlink, missing_ok=True)
            while True:
                _publish(site, _collect(dict.fromkeys(args.relay), args.include_replies))
                time.sleep(REFRESH_SECONDS)
    except KeyboardInterrupt:
        return
    except OSError as error:
        parser.error(f"Cannot publish to {site}. Use a fresh private directory. {error}")


if __name__ == "__main__":
    main()
