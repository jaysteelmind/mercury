#!/usr/bin/env python3
"""Local HTTPS reverse-proxy backend for already-running Mercury tmux sessions."""

import argparse
import hashlib
import hmac
import json
import os
import re
import stat
import subprocess
import threading
import uuid
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

SEPARATOR = "\t"
AGENTS = ("symi", "claude-code", "codex")
ROLES = (*AGENTS, "mercury-panel", "mercury-live")
SHELLS = {"sh", "bash", "zsh", "fish", "dash", "ksh", "tcsh", "login"}
KEYS = {
    "Enter", "Escape", "Tab", "BTab", "BSpace", "DC", "Home", "End", "PPage", "NPage",
    "Up", "Down", "Left", "Right", "Space",
    *(f"F{number}" for number in range(1, 13)),
    *(f"C-{letter}" for letter in "abcdefghijklmnopqrstuvwxyz"),
}
MAX_FILE = 16 * 1024 * 1024


class RelayError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class TmuxError(Exception):
    pass


def read_lead(collab, roles):
    if collab:
        for name in ("team", "registration"):
            try:
                with open(Path(collab) / "state" / f"{name}.json", "rb") as handle:
                    record = json.loads(handle.read(65536))
                lead = record.get("lead")
                return lead if lead in roles and lead in AGENTS else None
            except (OSError, ValueError, AttributeError, TypeError):
                pass
    return None


class Mercury:
    def __init__(self, socket, exports):
        self.prefix = ["tmux", "-u", "-S", socket] if socket else ["tmux", "-u"]
        self.exports = exports
        self.input_lock = threading.Lock()

    def tmux(self, *args, payload=None):
        try:
            result = subprocess.run(
                [*self.prefix, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                encoding="utf-8", errors="replace", input=payload, timeout=3, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise RelayError(503, "tmux is unavailable") from error
        if result.returncode:
            raise TmuxError(result.stderr.strip())
        return result.stdout

    def environment(self, session, key):
        try:
            return self.tmux("show-environment", "-t", session, key).rstrip("\n").removeprefix(key + "=")
        except TmuxError:
            return ""

    def inventory(self):
        try:
            rows = self.tmux("list-sessions", "-F", SEPARATOR.join(
                ("#{session_id}", "#{session_name}", "#{session_created}"))).splitlines()
        except TmuxError as error:
            if "no server running" in str(error) or "No such file or directory" in str(error):
                return {}
            raise RelayError(503, "Could not list tmux sessions") from error
        sessions = {}
        for row in rows:
            fields = row.split(SEPARATOR)
            if len(fields) != 3:
                continue
            target, name, created = fields
            if self.environment(target, "MERCURY_SESSION") != name:
                continue
            launch = self.environment(target, "MERCURY_LAUNCH_ID")
            key = f"{target}:{created}:{launch}"
            sessions[key] = {"id": key, "target": target, "name": name,
                             "project": self.environment(target, "MERCURY_PROJECT_NAME")}
        return sessions

    def get_session(self, key):
        if not re.fullmatch(r"\$[0-9]+:[0-9]+:[A-Za-z0-9_+.:@-]*", key):
            raise RelayError(404, "Mercury session is no longer available")
        target, created, launch = key.split(":", 2)
        try:
            current = self.tmux("display-message", "-p", "-t", target,
                                SEPARATOR.join(("#{session_id}", "#{session_name}", "#{session_created}")))
            current_id, name, current_created = current.rstrip("\n").split(SEPARATOR)
        except (TmuxError, ValueError):
            raise RelayError(404, "Mercury session is no longer available") from None
        if (current_id != target or current_created != created
                or self.environment(target, "MERCURY_SESSION") != name
                or self.environment(target, "MERCURY_LAUNCH_ID") != launch):
            raise RelayError(404, "Mercury session is no longer available")
        return {"id": key, "target": target, "name": name}

    def panes(self, session):
        fields = ("pane_id", "pane_left", "pane_top", "pane_width", "pane_height", "cursor_x",
                  "cursor_y", "pane_dead", "pane_current_command")
        fields = [f"#{{{field}}}" for field in fields]
        # The CLI may change its tmux title. Match the launcher binding without
        # transferring its command (which may also contain the startup prompt).
        fields.extend(f"#{{m:*MERCURY_AGENT={role} *,#{{pane_start_command}}}}" for role in AGENTS)
        fields.append("#{pane_title}")
        rows = self.tmux("list-panes", "-t", f"{session['target']}:=agents",
                         "-F", SEPARATOR.join(fields)).split("\n")
        panes = []
        for row in rows:
            parts = row.split(SEPARATOR, len(fields) - 1)
            if len(parts) != len(fields):
                continue
            pane, left, top, width, height, x, y, dead, command, *binding, title = parts
            role = next((role for role, matched in zip(AGENTS, binding) if matched == "1"), None)
            if not role and title in ROLES:
                role = title
            panes.append(dict(id=pane, left=int(left), top=int(top), width=int(width), height=int(height),
                              x=int(x), y=int(y), dead=dead == "1", command=command, role=role))
        panes.sort(key=lambda pane: (pane["top"], pane["left"]))
        peer = "symi" if any(pane["role"] == "symi" for pane in panes) else "codex"
        if peer == "codex" and len(panes) >= 2 and "symi" in panes[1]["command"].lower():
            peer = "symi"
        for index, pane in enumerate(panes):
            role = pane["role"]
            if role is None and len(panes) == 4:
                role = ("claude-code", peer, "mercury-panel", "mercury-live")[index]
            pane["role"] = role or "terminal"
            pane["status"] = ("Exited" if pane["dead"] else "Shell" if pane["command"] in SHELLS
                              else "Running")
        return panes

    def snapshot(self, session, history, pane_id):
        views = self.panes(session)
        if pane_id and not any(pane["id"] == pane_id for pane in views):
            raise RelayError(404, "Pane is no longer available")
        for pane in views:
            if not pane_id or pane_id == pane["id"]:
                args = ("-S", "-300") if history else ()
                pane["screen"] = self.tmux("capture-pane", "-p", "-e", "-t", pane["id"], *args)
        roles = {pane["role"] for pane in views}
        collab = self.environment(session["target"], "MERCURY_COLLAB")
        lead = read_lead(collab, roles)
        preferred = lead or next((agent for agent in AGENTS if agent in roles), None)
        return {"panes": views, "lead": lead, "preferred": preferred}

    def send(self, session, pane_id, event):
        if not isinstance(event, dict):
            raise RelayError(400, "Expected a terminal input object")
        text, key = event.get("text"), event.get("key")
        enter = event.get("enter", False)
        if isinstance(text, str) and key is None and isinstance(enter, bool) and 0 < len(text) <= 8192:
            if any((ord(char) < 32 and char not in "\t\n\r") or ord(char) == 127 for char in text):
                raise RelayError(400, "Use the key controls for terminal shortcuts")
        elif not (text is None and enter is False and isinstance(key, str) and key in KEYS):
            raise RelayError(400, "Unsupported terminal input")
        with self.input_lock:
            if not any(pane["id"] == pane_id and not pane["dead"] for pane in self.panes(session)):
                raise RelayError(404, "Pane is no longer available")
            try:
                if text is not None:
                    # Pass literal input over stdin so tmux's command parser never sees it.
                    buffer = "mercury-remote-" + uuid.uuid4().hex
                    self.tmux("load-buffer", "-b", buffer, "-", payload=text)
                    try:
                        self.tmux("paste-buffer", "-r", "-d", "-b", buffer, "-t", pane_id)
                    except TmuxError:
                        self.tmux("delete-buffer", "-b", buffer)
                        raise
                    if enter:
                        self.tmux("send-keys", "-t", pane_id, "Enter")
                else:
                    self.tmux("send-keys", "-t", pane_id, key)
            except TmuxError:
                raise RelayError(409, "tmux could not send input to the pane") from None

    def asset_roots(self, session):
        roots = list(self.exports.get(session["name"], []))
        collab = self.environment(session["target"], "MERCURY_COLLAB")
        if collab:
            artifacts = Path(collab) / "artifacts"
            if artifacts.is_dir() and not artifacts.is_symlink() and artifacts not in roots:
                roots.insert(0, artifacts)
        return {hashlib.sha256(os.fsencode(root)).hexdigest()[:24]: root for root in roots}


def components(path):
    parts = path.split("/") if path else []
    if len(parts) > 32 or any(not part or part.startswith(".") or "\x00" in part for part in parts):
        raise RelayError(404, "File is unavailable")
    return parts


@contextmanager
def open_asset(root, parts, directory):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    descriptor = None
    try:
        descriptor = os.open(root, flags | os.O_DIRECTORY)
        for index, part in enumerate(parts):
            want_dir = directory or index < len(parts) - 1
            child = os.open(part, flags | (os.O_DIRECTORY if want_dir else 0), dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
    except OSError as error:
        if descriptor is not None:
            os.close(descriptor)
        raise RelayError(404, "File is unavailable") from error
    try:
        yield descriptor
    finally:
        os.close(descriptor)


def browse(roots, path):
    parts = components(path)
    if not parts:
        return {"entries": [{"name": root.name, "path": root_id, "directory": True}
                            for root_id, root in roots.items()]}
    if parts[0] not in roots:
        raise RelayError(404, "Asset folder is unavailable")
    with open_asset(roots[parts[0]], parts[1:], True) as folder:
        entries = []
        for name in sorted(os.listdir(folder), key=str.casefold):
            if name.startswith("."):
                continue
            try:
                name.encode("utf-8")
                info = os.stat(name, dir_fd=folder, follow_symlinks=False)
            except (OSError, UnicodeError):
                continue
            directory = stat.S_ISDIR(info.st_mode)
            if directory or stat.S_ISREG(info.st_mode):
                entries.append({"name": name, "path": f"{path}/{name}", "directory": directory,
                                "size": None if directory else info.st_size})
        entries.sort(key=lambda item: not item["directory"])
        return {"entries": entries[:2000], "truncated": len(entries) > 2000}


def asset_bytes(roots, path):
    parts = components(path)
    if len(parts) < 2 or parts[0] not in roots:
        raise RelayError(404, "File is unavailable")
    with open_asset(roots[parts[0]], parts[1:], False) as descriptor:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise RelayError(404, "File is unavailable")
        if info.st_size > MAX_FILE:
            raise RelayError(413, "File exceeds the 16 MB preview limit")
        with os.fdopen(descriptor, "rb", closefd=False) as file:
            data = file.read(MAX_FILE + 1)
        if len(data) > MAX_FILE:
            raise RelayError(413, "File exceeds the 16 MB preview limit")
        return data


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def send_data(self, code, data, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, code, value):
        self.send_data(code, json.dumps(value, ensure_ascii=True).encode(), "application/json")

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def log_request(self, code="-", size="-"):
        # Keep host-local file names, session IDs and query values out of logs.
        pass

    def dispatch(self, method):
        relay = self.server.mercury
        try:
            expected = b"Bearer " + self.server.token
            provided = self.headers.get("Authorization", "").encode("utf-8")
            if not hmac.compare_digest(provided, expected):
                raise RelayError(401, "Check the host access token")
            url = urlsplit(self.path)
            query = parse_qs(url.query, max_num_fields=8)
            def value(name):
                return query.get(name, [""])[0]
            route = (method, url.path)
            if route == ("GET", "/v1/sessions"):
                sessions = [{field: session[field] for field in ("id", "name", "project")}
                            for session in relay.inventory().values()]
                self.send_json(200, {"sessions": sessions})
                return
            if route not in {("GET", "/v1/snapshot"), ("POST", "/v1/input"),
                             ("GET", "/v1/assets"), ("GET", "/v1/file")}:
                raise RelayError(404, "Mercury Remote endpoint is unavailable")
            session = relay.get_session(value("session"))
            if route == ("GET", "/v1/snapshot"):
                self.send_json(200, relay.snapshot(session, value("history") == "1", value("pane")))
            elif route == ("POST", "/v1/input"):
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 65536:
                    raise RelayError(400, "Invalid input size")
                relay.send(session, value("pane"), json.loads(self.rfile.read(size)))
                self.send_json(200, {"ok": True})
            elif route == ("GET", "/v1/assets"):
                self.send_json(200, browse(relay.asset_roots(session), value("path")))
            else:
                self.send_data(200, asset_bytes(relay.asset_roots(session), value("path")),
                               "application/octet-stream")
        except RelayError as error:
            self.send_json(error.status, {"error": str(error)})
        except TmuxError:
            self.send_json(404, {"error": "Mercury's agents window or pane is no longer available"})
        except ValueError:
            self.send_json(400, {"error": "Malformed request"})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--socket", help="optional absolute tmux socket path")
    parser.add_argument("--token-file", type=Path, required=True)
    parser.add_argument("--assets", action="append", default=[], metavar="SESSION=/DIRECTORY")
    args = parser.parse_args()
    try:
        with args.token_file.open("rb") as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid():
                parser.error("the token file must be a private (0600) regular file owned by this user")
            token = handle.read(256).strip()
        if not re.fullmatch(rb"[A-Za-z0-9_+/=-]{32,128}", token):
            parser.error("the token file must contain a 32–128 character random token")
        exports = {}
        for mapping in args.assets:
            name, equals, path = mapping.partition("=")
            if not name or not equals or not Path(path).is_absolute():
                parser.error("--assets expects SESSION=/absolute/path")
            root = Path(path).resolve(strict=True)
            if not root.is_dir() or root.parent == root:
                parser.error("--assets must point at a specific existing directory")
            exports.setdefault(name, []).append(root)
    except OSError as error:
        parser.error(str(error))
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.mercury = Mercury(args.socket, exports)
        server.token = token
        print(f"Mercury Remote listening on http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
