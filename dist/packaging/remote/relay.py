#!/usr/bin/env python3
"""Local HTTPS reverse-proxy backend for already-running Mercury tmux sessions."""

import argparse
import base64
import binascii
import difflib
import errno
import fcntl
import hashlib
import heapq
import hmac
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from bisect import bisect_right
from contextlib import ExitStack, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import chain
from pathlib import Path
from socketserver import ThreadingMixIn, UnixStreamServer
from urllib.parse import parse_qs, quote, urlsplit

from cutoff import BUDGET_START, Cutoff, OPTION as CUTOFF_OPTION, REASONS as CUTOFF_REASONS, valid_limits
from transcript import CURRENT_QUESTION, QUESTION_HINT, Transcript
from process_guard import ProcessGuard, process_record, OPTION as PAUSED_PROCESSES, ERROR_OPTION as PAUSE_ERROR
from usage import Usage, merge_request, timestamp, TOTAL_WINDOW

SEPARATOR = "\t"
AGENTS = ("symi", "claude-code", "codex")
INTERVENTION = re.compile(r"\[\[MERCURY:(?:(ALARM|ALERT)\]\] ([^\r\n]{1,180})|CLEAR\]\])(?:\r?\n|\Z)")


def latest_intervention(session_id, role, messages, since, previous=None):
    """Fold bounded public messages into one event per role. O(messages) time, O(1) state.

    Keep a clear watermark when older records reappear. The two transcript sources may
    give the same event different IDs, so identify it by its launch, author, time and line.
    """
    latest = previous if previous and previous[0] >= since else None
    for message in messages:
        at = message.get("at")
        if (message.get("direction") != "reply" or message.get("embedded") or message.get("id") == CURRENT_QUESTION
                or type(at) not in (int, float) or at < since or (latest and at < latest[0])):
            continue
        match = INTERVENTION.match(message["text"])
        if not match:
            continue
        level, text = match.groups()
        if level is None:
            latest = (at, None)
        elif text.isprintable() and text.strip():
            key = json.dumps([session_id, role, float(at), level, text]).encode()
            latest = (at, {"level": level, "role": role, "text": text.strip(),
                           "id": hashlib.sha256(key).hexdigest()})
    return latest


ROLES = (*AGENTS, "mercury-panel", "mercury-live")
SHELLS = {"sh", "bash", "zsh", "fish", "dash", "ksh", "tcsh", "login"}
AGENT_PROCESSES = {"claude-code": {"claude", "claude-code"}, "codex": {"codex"}, "symi": {"symi"}}
CLAUDE_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
KEYS = {
    "Enter", "Escape", "Tab", "BTab", "BSpace", "DC", "Home", "End", "PPage", "NPage",
    "Up", "Down", "Left", "Right", "Space",
    *(f"F{number}" for number in range(1, 13)),
    *(f"C-{letter}" for letter in "abcdefghijklmnopqrstuvwxyz"),
}
MAX_FILE = 16 * 1024 * 1024
MAX_UPLOAD_BODY = 4 * ((MAX_FILE + 2) // 3) + 128 * 1024
MAX_DOWNLOAD = 64 * 1024 * 1024
MAX_DIFF = 256 * 1024
MAX_REVIEW_SOURCE = 1024 * 1024


class RelayError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class TmuxError(Exception):
    pass


def assignment_from_record(record, roles):
    lead = record.get("lead")
    active = record.get("active_agent") if record.get("work_mode") == "single" else lead
    valid = lambda role: role if role in AGENTS and role in roles else None
    return {
        "lead": valid(lead), "taskAgent": valid(active), "reviewer": valid(record.get("reviewer")),
        "workMode": "single" if record.get("work_mode") == "single" else "dual",
        "revision": record.get("revision"), "phase": record.get("phase"),
    }


def read_team_record(collab, name):
    if collab:
        try:
            with open_asset(Path(collab), ["state", f"{name}.json"], False) as fd:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_size > 2 * 1024 * 1024:
                    return None
                with os.fdopen(fd, "rb", closefd=False) as handle:
                    record = json.loads(handle.read(2 * 1024 * 1024 + 1))
            if isinstance(record, dict):
                return record
        except (OSError, RelayError, ValueError):
            pass
    return None


def read_assignment(collab, roles):
    record = read_team_record(collab, "team")
    if record is None:
        record = read_team_record(collab, "registration")
    return assignment_from_record(record or {}, roles)


def assignment_timeline(record, registration):
    def chat_roles(entry):
        team = assignment_from_record(entry, AGENTS)
        if team["workMode"] == "single":
            return {"lead": team["taskAgent"], "reviewer": None}
        return {"lead": team["lead"], "reviewer": team["reviewer"]}

    # Registration holds the initial assignment, followed by timestamped team changes.
    changes = {}
    history = record.get("history")
    if isinstance(history, list):
        for entry in history:
            at = timestamp(entry.get("updated")) if isinstance(entry, dict) else None
            if at is not None:
                changes[at] = chat_roles(entry)
    times = sorted(changes)
    return times, [chat_roles(registration or {}), *(changes[at] for at in times)]


def report_wrapped_agents(panes):
    wrapped = [pane for pane in panes if pane["status"] == "Shell" and pane["role"] in AGENT_PROCESSES]
    if not wrapped:
        return
    try:
        rows = subprocess.check_output(["ps", "-eo", "pid=,ppid=,pgid=,tpgid=,stat=,comm="],
                                       text=True, timeout=2, stderr=subprocess.DEVNULL).splitlines()
    except (OSError, subprocess.SubprocessError):
        return
    children = {}
    for row in rows:
        fields = row.split(maxsplit=5)
        if len(fields) == 6:
            pid, parent, group, foreground, state, command = fields
            children.setdefault(parent, []).append((pid, group == foreground and foreground != "-1",
                                                    state, command))
    for pane in wrapped:
        descendants = children.get(pane["pid"], []).copy()
        for pid, foreground, state, command in descendants:
            descendants.extend(children.get(pid, ()))
            if not foreground or state.startswith(("Z", "T", "t")):
                continue
            match = command in AGENT_PROCESSES[pane["role"]]
            if pane["role"] == "symi" and command in {"node", "bun"}:
                try:
                    with Path("/proc", pid, "cmdline").open("rb") as process:
                        args = process.read(4096).split(b"\0", 2)
                    match = len(args) == 3 and args[1].rsplit(b"/", 1)[-1] == b"symi.mjs"
                except OSError:
                    continue
            if match:
                pane.update(status="Running", command=command)
                break


def active_claude_id(config, session, pane, project):
    """A restarted Claude may have a new native ID within the same Mercury launch."""
    root = int(pane["pid"])
    candidates = [root]
    try:
        children = Path(f"/proc/{root}/task/{root}/children").read_text().split()
        candidates.extend(map(int, children))
    except (OSError, ValueError):
        pass
    matches = []
    for pid in candidates:
        proc = process_record(pid)
        if (not proc or proc["uid"] != os.getuid() or proc["command"] not in AGENT_PROCESSES["claude-code"]
                or (pid != root and proc["parent"] != root)):
            continue
        try:
            with open_asset(config, ["sessions", f"{pid}.json"], False) as fd:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_size > 65536:
                    continue
                record = json.loads(os.read(fd, 65536))
            if (not isinstance(record, dict) or record.get("pid") != pid or record.get("procStart") != proc["start"]
                    or record.get("kind") != "interactive"
                    or not re.fullmatch(re.escape(session["name"]) + r":@\d+\." + re.escape(pane["id"]),
                                        str(record.get("tmux")))
                    or not CLAUDE_ID.fullmatch(str(record.get("sessionId")))):
                continue
            env = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
            if (f"MERCURY_LAUNCH_ID={session['launch']}".encode() not in env
                    or f"MERCURY_PROJECT_ID={project}".encode() not in env
                    or f"TMUX_PANE={pane['id']}".encode() not in env):
                continue
            matches.append(record["sessionId"])
        except (OSError, ValueError, RelayError):
            continue
    return matches[0] if len(matches) == 1 else None


def coordinator_paused(collab):
    try:
        with open_asset(Path(collab), ["state", "live", "mercury-live.pid"], False) as descriptor:
            pid = os.read(descriptor, 32).decode("ascii").strip()
        if not pid.isdecimal():
            return False
        with Path("/proc", pid, "status").open() as status:
            return any(re.match(r"^State:\s+[Tt]\b", line) for line in status)
    except (OSError, RelayError, UnicodeError):
        return False


class Mercury:
    def __init__(self, socket, exports, audit_store, cutoff_path):
        self.prefix = ["tmux", "-u", "-S", socket] if socket else ["tmux", "-u"]
        self.exports = exports
        self.input_lock = threading.Lock()
        self.upload_slot = threading.BoundedSemaphore(1)
        self.signal_lock = threading.Lock()
        self.interventions = {}
        self.published_notes = {}  # Same lock, one immutable snapshot per live session.
        # Single use, in memory only. All access under input_lock, at most one outstanding offer per pane.
        self.voice_offers = {}
        self.transcripts = Transcript(audit_store)
        self.usage = Usage(audit_store)
        self.cutoff = Cutoff(cutoff_path)
        self.process_guard = ProcessGuard(self.tmux)
        self.review_cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "mercury-remote" / "reviews"

    def tmux(self, *args, payload=None):
        try:
            result = subprocess.run(
                [*self.prefix, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                encoding="utf-8", errors="replace", input=payload, timeout=3, check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise RelayError(503, "The relay timed out waiting for tmux. Check the host.") from error
        except OSError as error:
            if error.errno in (errno.EMFILE, errno.ENFILE):
                raise RelayError(503, "Too many open files on the relay host. Check the relay and host limits.") from error
            raise RelayError(503, "tmux is unavailable") from error
        if result.returncode:
            raise TmuxError(result.stderr.strip())
        return result.stdout

    def environment(self, session, key):
        try:
            return self.tmux("show-environment", "-t", session, key).rstrip("\n").removeprefix(key + "=")
        except TmuxError:
            return ""

    def project_label(self, session):
        # A bound record can be finalized or renamed after launch. Read it only
        # for the UI session list, never in the cutoff watchdog.
        target = session["target"]
        collab = Path(self.environment(target, "MERCURY_COLLAB"))
        project = self.environment(target, "MERCURY_PROJECT_ID")
        if project and collab.name == project and collab.parent.name == "projects":
            label = self.project_field(collab, "project_name", project).strip()
            if label:
                return label
        label = session["project"].strip()
        if label:
            return label
        repo = Path(self.environment(target, "MERCURY_REPO") or self.environment(target, "MERCURY_PROJECT"))
        return repo.name if repo.is_absolute() and repo != collab else ""

    @staticmethod
    def project_field(collab, field, expected_id=""):
        record = Path(collab) / "project.md"
        if not record.is_absolute() or record.is_symlink() or not record.is_file():
            return ""
        resolver = Path(__file__).resolve().parents[2] / "bin/mercury-resolve.sh"
        command = ('. "$1" || exit 1\n'
                   'if [[ -n "$4" && "$(mercury_project_field "$2" project_id)" != "$4" ]]; then exit 0; fi\n'
                   'mercury_project_field "$2" "$3"')
        try:
            result = subprocess.run(
                ["bash", "--noprofile", "--norc", "-c", command, "mercury-remote",
                 str(resolver), str(record), field, expected_id],
                capture_output=True, text=True, timeout=2, check=True,
            )
            return result.stdout.rstrip("\n")
        except (OSError, subprocess.SubprocessError, UnicodeError) as error:
            print(f"Mercury project field {field} unavailable: {type(error).__name__}", file=sys.stderr, flush=True)
            return ""

    def project_directory(self, session, collab=None):
        target = session["target"]
        if collab is None:
            collab = self.environment(target, "MERCURY_COLLAB")
        repo = self.environment(target, "MERCURY_REPO") or self.environment(target, "MERCURY_PROJECT")
        # Registration can finalize in place after launch, when the tmux binding still points at the record folder.
        if not repo or repo == collab:
            repo = self.project_field(collab, "repo_dir") or repo
        repo = repo or collab
        return Path(repo) if repo.startswith("/") and Path(repo).is_dir() else None

    def conversation(self, session):
        target = session["target"]
        return self.transcripts.recent(self.environment(target, "MERCURY_HOME"),
                                       self.environment(target, "MERCURY_PROJECT_ID"),
                                       session["launch"], session["created"])

    def live_transcript_since(self, session, collab):
        since = self.transcripts.native_since(session["created"])
        if since is None or not collab or not Path(collab).is_absolute() or not session["launch"]:
            return None
        if self.environment(session["target"], "MERCURY_AUDIT") == "0":
            return None
        try:
            if os.path.lexists(Path(collab) / "state/audit/off.ndjson"):
                with open_asset(Path(collab), ["state", "audit", "off.ndjson"], False) as descriptor:
                    info = os.fstat(descriptor)
                    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_size > MAX_FILE:
                        return None
                    with os.fdopen(descriptor, "rb", closefd=False) as handle:
                        for line in handle:
                            record = json.loads(line)
                            if (record.get("scope") == "launch" and record.get("launch_id") == session["launch"]
                                    and record.get("action") in {"start", "stop"}):
                                return None
            return since
        except (OSError, ValueError, AttributeError, RelayError):
            return None

    def live_handoff(self, collab, since):
        if since is not None:
            try:
                with open_asset(Path(collab), ["HANDOFF.md"], False) as descriptor:
                    info = os.fstat(descriptor)
                    if stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and info.st_size <= MAX_DIFF:
                        with os.fdopen(descriptor, "rb", closefd=False) as handle:
                            body = handle.read(MAX_DIFF).decode("utf-8", "replace")
                        return self.transcripts.handoff_message(body, since)
            except (OSError, RelayError):
                pass
        return None

    def live_claude(self, session, pane, collab, since, *, messages=False, metering=True):
        target = session["target"]
        if since is None:
            return [], {}
        try:
            project = self.environment(target, "MERCURY_PROJECT_ID")
            if not project:
                return [], {}
            with open_asset(Path(collab), ["state", "conversations.tsv"], False) as descriptor:
                info = os.fstat(descriptor)
                if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_size > 1024 * 1024:
                    return [], {}
                with os.fdopen(descriptor, "rb", closefd=False) as handle:
                    rows = handle.read(1024 * 1024).decode().splitlines()
            ids = {row[0] for line in rows if len(row := line.split("\t")) == 6
                   and row[1:5] == ["claude-code", project, collab, session["launch"]]
                   and CLAUDE_ID.fullmatch(row[0])}
            config = self.environment(target, "CLAUDE_CONFIG_DIR") or os.environ.get("CLAUDE_CONFIG_DIR")
            config = Path(config) if config else Path.home() / ".claude"
            if not config.is_absolute():
                return [], {}
            projects = config / "projects"
            active = active_claude_id(config, session, pane, project)
            if len(ids) != 1:
                ids.clear()  # Do not guess between ambiguous registrations.
            if active:
                ids.add(active)
            if messages:
                wake_digests = set()
                if os.path.lexists(Path(collab) / "state/audit/wake-digests"):
                    wake_digests = None
                    try:
                        with open_asset(Path(collab), ["state", "audit", "wake-digests"], False) as descriptor:
                            info = os.fstat(descriptor)
                            if stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and info.st_size < MAX_FILE:
                                with os.fdopen(descriptor, "rb", closefd=False) as handle:
                                    data = handle.read(MAX_FILE)
                                    if len(data) < MAX_FILE:
                                        wake_digests = set(data.splitlines())
                    except (OSError, RelayError):
                        pass
            replies, requests = [], {}
            for native_id in sorted(ids):
                paths = list(projects.glob(f"*/{native_id}.jsonl"))
                if len(paths) != 1:
                    continue
                path = paths[0]
                try:
                    with open_asset(projects, [path.parent.name, path.name], False) as descriptor:
                        info = os.fstat(descriptor)
                        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
                            continue
                        with os.fdopen(descriptor, "rb", closefd=False) as handle:
                            if metering:
                                for key, usage in self.usage.claude_requests(handle, native_id, since).items():
                                    merge_request(requests, key, *usage)
                            if messages:
                                batch = self.transcripts.claude_messages(handle, native_id, since, wake_digests)
                                if active and active != native_id:
                                    batch = [row for row in batch if row["id"] != CURRENT_QUESTION]
                                replies = self.transcripts.add_recent_messages(replies, batch)
                except (OSError, RelayError):
                    continue
            return replies, requests
        except (OSError, ValueError, AttributeError, RelayError):
            return [], {}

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
                             "created": created, "launch": launch,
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
        return {"id": key, "target": target, "name": name, "launch": launch, "created": created}

    def panes(self, session):
        fields = ("pane_id", "pane_left", "pane_top", "pane_width", "pane_height", "cursor_x",
                  "cursor_y", "pane_dead", "pane_current_command", "alternate_on",
                  "mouse_any_flag", "mouse_sgr_flag", "pane_mode", "pane_input_off", "pane_pid")
        fields = [f"#{{{field}}}" for field in fields]
        fields.extend((f"#{{{CUTOFF_OPTION}}}", f"#{{{BUDGET_START}}}", f"#{{{PAUSE_ERROR}}}"))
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
            (pane, left, top, width, height, x, y, dead, command, alternate, mouse, sgr, mode,
             input_off, pid, reason, budget_start, pause_error, *binding, title) = parts
            role = next((role for role, matched in zip(AGENTS, binding) if matched == "1"), None)
            if not role and title in ROLES:
                role = title
            panes.append(dict(id=pane, left=int(left), top=int(top), width=int(width), height=int(height),
                              x=int(x), y=int(y), dead=dead == "1", command=command, role=role,
                              mode=mode, inputOff=input_off == "1", pid=pid,
                              cutoffReason=reason if reason in CUTOFF_REASONS else None,
                              cutoffPauseError=pause_error == "1",
                              cutoffBudgetStart=0,
                              mouseScroll=alternate == mouse == sgr == "1"))
        panes.sort(key=lambda pane: (pane["top"], pane["left"]))
        peer = "symi" if any(pane["role"] == "symi" for pane in panes) else "codex"
        if peer == "codex" and len(panes) >= 2 and "symi" in panes[1]["command"].lower():
            peer = "symi"
        for index, pane in enumerate(panes):
            role = pane["role"]
            if role is None and len(panes) == 4:
                role = ("claude-code", peer, "mercury-panel", "mercury-live")[index]
            pane["role"] = role or "terminal"
            pane["status"] = ("Exited" if pane["dead"] else
                              "Input locked" if pane["inputOff"] and pane["cutoffPauseError"] else
                              "Frozen" if pane["inputOff"] and pane["cutoffReason"] else
                              "Shell" if pane["command"] in SHELLS
                              else "Running")
        return panes

    @staticmethod
    def capture_start(pane, history):
        # In a mouse-driven alternate screen the app owns its scrollback.
        # tmux -S - would splice pre-launch shell output above the live frame,
        # trapping wheel gestures in unrelated history before they reach Codex.
        return ("-S", "-") if history and not pane["mouseScroll"] else ()

    def reflowed_screen(self, pane, history):
        target = ("-t", pane["id"])
        start = self.capture_start(pane, history)
        cursor_row = str(pane["y"])
        marker = "mercury-remote-" + uuid.uuid4().hex
        result = self.tmux(
            "capture-pane", "-peJ", *target, *start, ";",
            "display-message", "-p", marker, ";",
            "capture-pane", "-pJ", *target, *start, "-E", cursor_row, ";",
            "display-message", "-p", marker, ";",
            "capture-pane", "-pJ", *target, "-S", cursor_row, "-E", cursor_row,
        )
        screen, prefix, row = result.split(marker + "\n")
        # Compare the text through the cursor row with that row on its own.
        # Their difference is the portion of the same line that tmux joined.
        prefix = prefix.removesuffix("\n")
        last = prefix.rsplit("\n", 1)[-1]
        row_text = row.removesuffix("\n")
        cursor = None
        if last.endswith(row_text):
            cursor = {"row": prefix.count("\n"), "column": len(last) - len(row_text) + pane["x"]}
        pane.update(screen=screen, reflow=True, cursor=cursor)

    def terminal_echo(self, session, pane_id, history):
        # tmux accepts input before the pane has a chance to repaint.
        time.sleep(0.016)
        pane = next((pane for pane in self.panes(session) if pane["id"] == pane_id and not pane["dead"]), None)
        if pane:
            self.reflowed_screen(pane, history)
            return {key: pane[key] for key in ("id", "screen", "reflow", "cursor", "height", "x", "y")}
        return None

    def snapshot(self, session, history, pane_id, reflow=""):
        views = self.panes(session)
        if pane_id and not any(pane["id"] == pane_id for pane in views):
            raise RelayError(404, "Pane is no longer available")
        report_wrapped_agents(views)
        history_panes = set(reflow.split(","))
        for pane in views:
            if not pane_id or pane_id == pane["id"]:
                if reflow:
                    scrollback = pane["id"] in history_panes or (reflow == "agents" and pane["role"] in AGENTS)
                    self.reflowed_screen(pane, scrollback)
                else:
                    args = self.capture_start(pane, history)
                    pane["screen"] = self.tmux("capture-pane", "-p", "-e", "-t", pane["id"], *args)
        roles = {pane["role"] for pane in views}
        collab = self.environment(session["target"], "MERCURY_COLLAB")
        record = read_team_record(collab, "team")
        registration = read_team_record(collab, "registration") if reflow or record is None else None
        team = assignment_from_record((registration if record is None else record) or {}, roles)
        lead, task_agent = team["lead"], team["taskAgent"]
        preferred = task_agent or next((agent for agent in AGENTS if agent in roles), None)
        result = {"panes": views, "lead": lead, "preferred": preferred, "taskAgent": task_agent, "team": team,
                  "dashboard": True, "signals": self.signals(session)}
        if reflow:
            conversations, usage_sources = self.conversation(session)
            assignment_times, assignments = assignment_timeline(record or {}, registration)
            since = self.live_transcript_since(session, collab)
            handoff = self.live_handoff(collab, since)
            for pane in views:
                if "screen" in pane and pane["role"] in AGENTS:
                    role = pane["role"]
                    messages = conversations.get(role, [])
                    native, usage = self.agent_data(session, pane, usage_sources, messages=True, collab=collab, since=since)
                    if native:
                        messages = self.transcripts.with_native_messages(messages, native)
                    if handoff and role in (handoff["from"], handoff["to"]):
                        messages = self.transcripts.add_recent_messages(messages, (handoff,))
                    messages = self.transcripts.with_sent_prompts(messages, session["id"], pane["id"])
                    messages = self.transcripts.conversation_view(messages, pane, session["id"], since)
                    if role == "claude-code" and since is not None:
                        question = self.current_claude_question(pane, native)
                        if question:
                            messages = [row for row in messages if row.get("id") != CURRENT_QUESTION]
                            messages.append(question)
                    if messages or native:
                        pane["messages"] = [
                            {**message, **assignments[bisect_right(assignment_times, message["at"])]}
                            if type(message.get("at")) in (float, int) else message
                            for message in messages
                        ]
                    if usage is not None:
                        pane["usage"] = usage
            repo = self.project_directory(session, collab)
            if repo:
                result["projectPath"] = str(repo)
        if reflow == "voice":
            for pane in views:
                if pane.get("screen") and pane["role"] in ("claude-code", "codex"):
                    self.offer_voice(session, pane)
        for pane in views:
            pane.pop("pid")
            if pane["role"] in AGENTS:
                pane["usageWindowSeconds"] = TOTAL_WINDOW
                pane["cutoffLimits"] = self.cutoff.limits(pane["role"])
                if "screen" in pane and reflow:
                    meters = self.cutoff.meters(pane["role"], pane.get("usage"), pane["cutoffBudgetStart"])
                    pane["usageMeters"] = meters
                    pane["cutoffWillRenew"] = False
        return result

    def codex_screen(self, pane):
        return self.tmux("capture-pane", "-p", "-J", "-t", pane["id"])

    def agent_data(self, session, pane, sources, *, messages=False, collab=None, since=None, metering=True):
        """Use the same verified provider records for the toolbar and the host watchdog."""
        role = pane["role"]
        if role == "codex":
            from codex_native import public_messages
            path = self.usage.codex_rollout(pane["pid"], self.codex_screen(pane))
            replies = public_messages(path, since) if messages and path and since is not None else []
            return replies, self.usage.codex(path) if metering else None
        replies, native = [], {}
        if role == "claude-code":
            if not messages:
                collab = self.environment(session["target"], "MERCURY_COLLAB")
                since = self.live_transcript_since(session, collab)
            replies, native = self.live_claude(session, pane, collab, since, messages=messages, metering=metering)
        if not metering:
            return replies, None
        return replies, self.usage.audited(role, sources.get(role, {}), session["id"], session["created"], native)

    def read_usage(self, session, pane, sources):
        return self.agent_data(session, pane, sources)[1]

    def interrupt(self, pane):
        target = ("-t", pane["id"])
        shortcut = "Escape" if pane["role"] in AGENTS else "C-c"
        if pane["mode"] in ("copy-mode", "view-mode"):
            self.tmux("send-keys", *target, "-X", "cancel", ";", "send-keys", *target, shortcut)
        elif pane["mode"]:
            raise RelayError(409, "Close the pane's tmux menu before stopping it")
        else:
            self.tmux("send-keys", *target, shortcut)

    def freeze_agent(self, pane, reason):
        target = ("-t", pane["id"])
        self.tmux("set-option", "-p", *target, CUTOFF_OPTION, reason)
        try:
            if not pane["inputOff"]:
                try:
                    self.interrupt(pane)
                    time.sleep(.05)  # Allow the normal Stop shortcut to be handled first.
                finally:
                    self.tmux("select-pane", "-d", *target)
        finally:
            try:
                self.process_guard.pause(pane["id"], pane["pid"])
                self.tmux("set-option", "-pu", *target, PAUSE_ERROR)
            except (OSError, ValueError) as error:
                self.tmux("set-option", "-p", *target, PAUSE_ERROR, "1")
                raise RelayError(503, "Input is locked, but the host could not suspend all pane processes. " + str(error)) from error

    def guard_usage(self, session):
        panes = [pane for pane in self.panes(session) if pane["role"] in AGENTS and not pane["dead"]]
        if not panes:
            return
        _, sources = self.conversation(session)
        readings = {pane["id"]: (pane["pid"], pane["cutoffBudgetStart"], self.read_usage(session, pane, sources))
                    for pane in panes}
        with self.input_lock:
            for pane in self.panes(self.get_session(session["id"])):
                available = readings.get(pane["id"])
                if pane["dead"] or not available or available[:2] != (pane["pid"], pane["cutoffBudgetStart"]):
                    continue
                try:
                    usage = available[2]
                    budget_start = self.current_budget_start(pane, usage)
                    if pane["cutoffReason"]:
                        self.freeze_agent(pane, pane["cutoffReason"])
                    elif not pane["inputOff"]:
                        reason = self.cutoff.exceeded(pane["role"], usage, budget_start)
                        if reason:
                            self.freeze_agent(pane, reason)
                except TmuxError:
                    continue
                except RelayError as error:
                    print(f"Knight Capital Cutoff pane check failed: {error}", file=sys.stderr, flush=True)

    def signals(self, session):
        with self.signal_lock:
            events = self.interventions.get(session["id"], {})
        return sorted((event for _, event in events.values() if event),
                      key=lambda event: event["level"] != "ALARM")

    def sample_signals(self, session):
        """Use only provider records for interventions and asset access."""
        collab = self.environment(session["target"], "MERCURY_COLLAB")
        since = self.live_transcript_since(session, collab)
        current = {}
        notes = {}
        claude = None
        if since is not None:
            with self.signal_lock:
                prior = self.interventions.get(session["id"], {})
            conversations, sources = self.conversation(session)
            for pane in self.panes(session):
                role = pane["role"]
                if role not in AGENTS:
                    continue
                native, _ = self.agent_data(session, pane, sources, messages=True, collab=collab,
                                            since=since, metering=False)
                messages = self.transcripts.with_native_messages(conversations.get(role, []), native)
                notes.update(referenced_notes(Path(collab), role, messages, since))
                latest = latest_intervention(session["id"], role, messages, since, prior.get(role))
                if latest:
                    current[role] = latest
                if role == "claude-code" and not pane["dead"] and not pane["mode"] and native:
                    claude = pane, messages
        with self.signal_lock:
            self.interventions[session["id"]] = current
            self.published_notes[session["id"]] = notes
        # A rendered summary may scroll away between client refreshes. Keep
        # it display-only and sample after publishing signals and asset grants.
        if claude:
            pane, messages = claude
            messages = self.transcripts.with_sent_prompts(messages, session["id"], pane["id"])
            screen = self.tmux("capture-pane", "-peJ", "-t", pane["id"])
            self.transcripts.screen_answers(messages, {**pane, "screen": screen}, (session["id"], pane["id"], since))

    def watch_signals(self, done):
        # Independent of cutoff enforcement. Retain only the active launch IDs.
        while not done.is_set():
            try:
                sessions = self.inventory()
                with self.signal_lock:
                    for key in self.interventions.keys() - sessions.keys():
                        del self.interventions[key]
                        self.published_notes.pop(key, None)
                for session in sessions.values():
                    try:
                        self.sample_signals(session)
                    except TmuxError:
                        continue
                    except (RelayError, OSError, ValueError) as error:
                        print(f"Intervention sample unavailable: {type(error).__name__}", file=sys.stderr)
            except (RelayError, TmuxError, OSError, ValueError) as error:
                print(f"Intervention inventory unavailable: {type(error).__name__}", file=sys.stderr)
            done.wait(4)

    def watch_usage(self, done, interval=3):
        while not done.is_set():
            try:
                for session in self.inventory().values():
                    try:
                        self.guard_usage(session)
                    except TmuxError:
                        continue  # Session or pane closed during sampling.
                    except RelayError as error:
                        print(f"Knight Capital Cutoff session check failed: {error}", file=sys.stderr, flush=True)
            except RelayError as error:
                print(f"Knight Capital Cutoff check failed: {error}", file=sys.stderr, flush=True)
            except (OSError, ValueError, TmuxError) as error:
                print(f"Knight Capital Cutoff check failed: {type(error).__name__}", file=sys.stderr, flush=True)
            done.wait(interval)

    def current_budget_start(self, pane, reading):
        # Retain the wire field for older clients, but totals always cover six hours.
        return 0

    def set_cutoff(self, session, pane_id, event):
        if not isinstance(event, dict):
            raise RelayError(400, "Expected a Knight Capital Cutoff request")
        action = event.get("action")
        if action not in ("save", "freeze", "resume") or (action == "save" and not valid_limits(event)):
            raise RelayError(400, "Enter whole-token levels from 1 to 10 billion. Use 0 to skip a yellow warning.")
        with self.input_lock:
            pane = next((pane for pane in self.panes(session) if pane["id"] == pane_id
                         and pane["role"] in AGENTS and not pane["dead"]), None)
            if pane is None:
                raise RelayError(404, "Agent pane is no longer available")
            self.voice_offers.pop(pane_id, None)
            role = pane["role"]
            target = ("-t", pane["id"])
            if action == "freeze" and pane["inputOff"] and not pane["cutoffReason"]:
                raise RelayError(409, "Input to this pane is already disabled in tmux")
            if action == "freeze" and not pane["inputOff"]:
                self.freeze_agent(pane, "manual")
            if action == "save":
                try:
                    self.cutoff.save(role, event)
                except OSError:
                    raise RelayError(503, "Could not save the cutoff limits on this Mercury host") from None
            if action == "save" or (action == "resume" and pane["cutoffReason"]):
                _, sources = self.conversation(session)
                reading = self.read_usage(session, pane, sources)
                budget_start = self.current_budget_start(pane, reading)
                reason = self.cutoff.exceeded(role, reading, budget_start)
                if action == "save" and reason and not pane["inputOff"]:
                    self.freeze_agent(pane, reason)
                if action == "resume":
                    rate = self.cutoff.rate(role, reading)
                    if self.cutoff.rate_reason(role, reading):
                        raise RelayError(409, "Wait for the 60-second token rate to fall below the cutoff or raise the rate limit.")
                    if (reason == "total" or pane["cutoffReason"] != "manual") and rate is None:
                        raise RelayError(409, "Wait for the host to recover usage data before resuming.")
                    if reason == "total":
                        raise RelayError(409, "Wait for the six-hour token total to fall below the cutoff or raise that limit.")
                    commands = ["set-option", "-pu", *target, BUDGET_START, ";"]
                    try:
                        self.process_guard.resume(pane["id"])
                    except (OSError, ValueError) as error:
                        raise RelayError(503, "The host could not resume the suspended pane processes.") from error
                    self.tmux(*commands, "set-option", "-pu", *target, CUTOFF_OPTION, ";",
                              "set-option", "-pu", *target, PAUSED_PROCESSES, ";",
                              "set-option", "-pu", *target, PAUSE_ERROR, ";", "select-pane", "-e", *target)
            return {"ok": True}

    def dashboard_binding(self, session, panes):
        panel = next((pane for pane in panes if pane["role"] == "mercury-panel" and not pane["dead"]), None)
        if not panel:
            raise RelayError(404, "The Mercury dashboard pane is no longer available")
        launch = self.tmux("display-message", "-p", "-t", panel["id"], "#{pane_start_command}").strip()
        try:
            words = shlex.split(launch)
            if len(words) == 1:
                words = shlex.split(words[0])
        except ValueError as error:
            raise RelayError(409, "Could not identify this Mercury dashboard") from error
        path = next((Path(word) for word in words if word.startswith("/") and word.endswith("/bin/mercury-panel")), None)
        data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
        installs = (data / "mercury/versions").resolve()
        root = path.resolve().parent.parent if path else None
        if not root or (root != Path(__file__).resolve().parents[2] and root.parent != installs):
            raise RelayError(409, "Could not identify the installed Mercury dashboard")
        target = session["target"]
        collab = Path(self.environment(target, "MERCURY_COLLAB"))
        project = self.environment(target, "MERCURY_PROJECT_ID")
        if not collab.is_absolute() or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", project) or (
            collab.name != project or collab.parent.name != "projects"
        ):
            raise RelayError(409, "This session is not bound to a Mercury project dashboard")
        env = {key: value for key, value in os.environ.items()
               if not key.startswith("MERCURY_") and key not in ("TMUX", "TMUX_PANE")}
        env.update(MERCURY_HOME=str(collab.parent.parent), MERCURY_COLLAB=str(collab), MERCURY_PROJECT_ID=project)
        socket = self.tmux("display-message", "-p", "-t", panel["id"], "#{socket_path}").strip()
        if socket:
            env["TMUX"] = f"{socket},0,0"
        arguments = [str(collab), project]
        by_role = {pane["role"]: pane["id"] for pane in panes}
        peer = by_role.get("symi") or by_role.get("codex")
        if by_role.get("claude-code") and peer and session["launch"]:
            arguments += [session["name"], by_role["claude-code"], peer, str(collab / "state/live"), session["launch"]]
        return root, arguments, env

    def dashboard_command(self, command, env):
        try:
            result = subprocess.run(command, env=env, capture_output=True, timeout=6, check=False)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise RelayError(503, "Mercury dashboard command unavailable or timed out") from error
        if result.returncode:
            message = result.stderr.decode("utf-8", "replace").partition("\n")[0].removeprefix("mercury team: ")
            raise RelayError(409, message or "Mercury refused the dashboard request")
        try:
            record = json.loads(result.stdout)
        except ValueError as error:
            raise RelayError(503, "Mercury returned unreadable dashboard state") from error
        if not isinstance(record, dict):
            raise RelayError(503, "Mercury returned invalid dashboard state")
        return record

    def dashboard(self, session):
        panes = self.panes(session)
        root, arguments, env = self.dashboard_binding(session, panes)
        record = self.dashboard_command(["perl", str(root / "packaging/panel-state.pl"), *arguments], env)
        if record.get("project_id") != arguments[1] or record.get("error"):
            raise RelayError(409, "Mercury dashboard state is unavailable for this project")
        fields = ("name", "repo", "task", "stage", "next", "checks", "review", "delivery", "attention", "coordinator", "agents", "git")
        result = {field: record[field] for field in fields if field in record}
        if (result.get("coordinator") or {}).get("label") == "RUNNING" and coordinator_paused(arguments[0]):
            result["coordinator"] = {"label": "PAUSED", "tone": "amber",
                                     "detail": "Team settings can be saved. Automatic handoffs are paused."}
        roles = {pane["role"] for pane in panes}
        team = read_assignment(arguments[0], roles)
        if team["revision"] is None:
            status = self.dashboard_command([str(root / "bin/mercury-team"), "status"], env)
            team = assignment_from_record(status, roles)
        result["team"] = team
        return result

    def set_team(self, session, event):
        panes = self.panes(session)
        roles = {pane["role"] for pane in panes if not pane["dead"] and pane["role"] in AGENTS}
        root, arguments, env = self.dashboard_binding(session, panes)
        if not isinstance(event, dict):
            raise RelayError(400, "Choose a Mercury team setting")
        operation, value, revision = event.get("operation"), event.get("value"), event.get("revision")
        if type(revision) is not int or revision < 0 or not isinstance(value, str):
            raise RelayError(400, "Choose a Mercury team setting")
        if operation == "mode" and (value in roles or (value == "dual" and len(roles) >= 2)):
            command = "mode"
        elif operation == "lead" and value in roles:
            current = read_assignment(arguments[0], roles)
            if current["workMode"] != "dual":
                raise RelayError(409, "Enable both agents before changing the lead")
            command = "set"
        else:
            raise RelayError(400, "Choose an available Mercury agent")
        result = self.dashboard_command(
            [str(root / "bin/mercury-team"), command, value, "--expect-revision", str(revision),
             "--operator-request", "Operator changed the Mercury team from Mercury Remote."],
            env,
        )
        return assignment_from_record(result, roles)

    def sync(self, session):
        clients = self.tmux("list-clients", "-t", session["target"], "-F", "#{client_tty}\t#{client_control_mode}")
        count = 0
        for entry in clients.splitlines():
            tty, _, control = entry.partition("\t")
            if tty.startswith("/dev/") and control == "0":
                try:
                    self.tmux("refresh-client", "-t", tty)
                    count += 1
                except TmuxError:
                    pass
        return {"redrawnClients": count}

    def provisional_review(self, session):
        # A provisional launch can have a live task before it has a registered
        # Git root. Never let handoff text alone grant access to a checkout.
        raw = self.tmux("show-options", "-qv", "-t", session["target"], "@mercury-remote-review").strip()
        if not raw or not session["launch"]:
            return None
        try:
            binding = json.loads(raw)
        except ValueError:
            raise RelayError(409, "Invalid session review settings") from None
        if not isinstance(binding, dict) or binding.get("launch") != session["launch"]:
            return None
        if (not all(isinstance(binding.get(key), str) and binding[key]
                    for key in ("root", "id", "branch", "base", "parent"))
                or not Path(binding["root"]).is_absolute()
                or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", binding["base"])):
            raise RelayError(409, "Incomplete session review settings")
        return binding

    def review_selection(self, session, scope, context=""):
        if scope not in ("", "parent", "task", "branch", "uncommitted"):
            raise RelayError(400, "Choose This task, Whole branch, or Uncommitted")
        collab = self.environment(session["target"], "MERCURY_COLLAB")
        project = self.project_directory(session, collab)
        binding = self.provisional_review(session) if collab and project == Path(collab) else None
        if binding:
            project = Path(binding["root"])
        task = None
        branch = ""
        if binding or scope in ("task", "branch", "uncommitted"):
            workflow = read_team_record(collab, "workflow") or {}
            candidate = workflow.get("task") or binding
            if isinstance(candidate, dict) and candidate.get("launch") == session["launch"]:
                fields = {}
                try:
                    with open_asset(Path(collab), ["HANDOFF.md"], False) as fd:
                        info = os.fstat(fd)
                        if not stat.S_ISREG(info.st_mode) or info.st_size > 2 * 1024 * 1024:
                            raise RelayError(409, "Task handoff is too large to read")
                        with os.fdopen(fd, "rb", closefd=False) as handle:
                            for line in handle.read(2 * 1024 * 1024).decode("utf-8").splitlines():
                                key, sep, value = line.partition(":")
                                if sep and key in ("task_id", "plan_id", "working_tree", "branch", "review_base"):
                                    if key in fields:
                                        raise RelayError(409, "Task handoff has duplicate review fields")
                                    fields[key] = value.strip()
                except (OSError, UnicodeError):
                    pass
                except RelayError as error:
                    if error.status != 404:
                        raise
                task_id = fields.get("plan_id") or fields.get("task_id")
                if task_id and task_id == candidate.get("id"):
                    recorded = fields.get("review_base", "")
                    if binding and task_id == binding["id"]:
                        recorded = binding["base"]
                    task = {**candidate, "review_base": recorded}
                    worktree = fields.get("working_tree")
                    if worktree:
                        original = GitReview(project)
                        target = GitReview(Path(worktree)) if Path(worktree).is_absolute() else None
                        if target is None or target.common_directory() != original.common_directory():
                            raise RelayError(409, "The task worktree does not belong to this Mercury repository")
                        project = target.root
                    branch = fields.get("branch", "").split(" ", 1)[0]
        try:
            review = GitReview(project)
        except RelayError as error:
            if error.status in (404, 409):
                raise RelayError(409, "This session has no Git worktree. Register the checkout or configure a session review in the relay setup guide.") from error
            raise
        active = review.git("rev-parse", "--abbrev-ref", "HEAD").decode().strip()
        if binding and active != binding["branch"]:
            raise RelayError(409, "The review checkout changed branches. Update the session review settings")
        if task and branch and branch != active:
            raise RelayError(409, "The task worktree changed branches. Refresh Mercury's task handoff before reviewing")
        if scope == "task":
            if not task or not branch or active == "HEAD":
                raise RelayError(409, "This task has no verified branch baseline. Choose Whole branch or Uncommitted")
            explicit = task.get("review_base")
            start, _ = review.branch_start(active)
            base = explicit or start
            if not base or not re.fullmatch(r"[0-9a-f]{40,64}", base):
                raise RelayError(409, "Task branch start is unavailable. Record review_base as a full starting commit in HANDOFF.md, or choose another scope")
            try:
                review.git("merge-base", "--is-ancestor", base, review.head)
            except RelayError:
                raise RelayError(409, "The task baseline is no longer an ancestor of this branch. Update review_base after the rebase") from None
            parent = f"Task {task['id']} · {'recorded base' if explicit else 'branch start'} {base[:8]}"
        elif scope == "branch":
            source = binding["parent"] if binding else review.branch_start(active)[1]
            try:
                if not source or source == "HEAD" or source == active:
                    raise RelayError(409, "No recorded parent branch")
                ref = review.git("rev-parse", "--verify", "--end-of-options", source + "^{commit}").decode().strip()
                base = review.git("merge-base", review.head, ref).decode().strip()
                parent = source
            except RelayError:
                if binding:
                    raise RelayError(409, "The configured parent branch is unavailable") from None
                parent, base = review.comparison_base("parent")
        else:
            parent, base = review.comparison_base("parent" if scope == "parent" else "")
        identity = hashlib.sha256(json.dumps([str(review.root), active, base,
            task.get("id") if task else None, session["launch"], scope]).encode()).hexdigest()
        if context and context != identity:
            raise RelayError(409, "The task, branch, or comparison baseline changed. Refresh Code Changes")
        return review, parent, base, identity

    def inspect_changes(self, session, path, scope, context=""):
        review, parent, base, identity = self.review_selection(session, scope, context)
        result = review.inspect(path, resolved=(parent, base))
        result.update(scope=scope, context=identity, project=str(review.root))
        return result

    def prepare_review(self, session, path, scope="parent", context=""):
        review, parent, base, _ = self.review_selection(session, scope, context)
        project = review.root
        files = review.changes(base)
        compared = review.editable_comparison(files, path, base)
        if not compared:
            message = "This file has no supported text diff" if path else f"No reviewable text changes against {parent}"
            raise RelayError(404, message)
        selected, original, deleted = compared
        suffix = Path(selected).suffix[:16]
        baseline_name = f"Base {base[:8]}{suffix}"
        snapshots = {baseline_name: original}
        if deleted:
            snapshots[f"Deleted{suffix}"] = b""
        folder = save_review(self.review_cache, snapshots)
        remaining = sorted(name for name in files if name != selected)
        return {"project": str(project), "parent": parent, "selected": selected,
                "files": [selected, *remaining[:499]], "more": len(files) > 500,
                "original": str(folder / baseline_name),
                "modified": str(folder / f"Deleted{suffix}" if deleted else review.root / selected)}

    def current_claude_question(self, pane, native):
        for row in reversed(native):
            if row.get("id") == CURRENT_QUESTION:
                return {**row, "text": QUESTION_HINT + "\n\n" + row["text"]}
        return self.transcripts.claude_question(self.tmux("capture-pane", "-p", "-J", "-t", pane["id"]))

    def claude_suggestion(self, pane, rows):
        """Only recognize Claude's dim suggestion between the two input rules."""
        y = pane["y"]
        if not 0 < y < len(rows) - 1 or not all(
                re.fullmatch("─{4,}", rows[i].rstrip()) for i in (y - 1, y + 1)):
            return False
        # Claude may draw the cursor as the first suggestion character in reverse
        # video. The remaining text must all be faint, with no typed prefix.
        styled = self.tmux("capture-pane", "-p", "-e", "-t", pane["id"]).splitlines()
        if y >= len(styled):
            return False
        match = re.fullmatch(
            r"(?:\x1b\[39m)?❯\xa0(?:\x1b\[7m([^\x1b])\x1b\[0;2m|\x1b\[2m)([^\x1b]+)\x1b\[0m",
            styled[y])
        return match is not None and rows[y] == "❯\xa0" + (match[1] or "") + match[2]

    def voice_state(self, session, pane):
        """Require the agent's empty input line at the live cursor. Reject drafts and terminal menus."""
        report_wrapped_agents([pane])
        role = pane["role"]
        if (role not in ("claude-code", "codex") or pane["command"] not in AGENT_PROCESSES[role]
                or pane["status"] != "Running" or pane["inputOff"] or pane["cutoffReason"] or pane["mode"]):
            return None
        screen = self.tmux("capture-pane", "-p", "-t", pane["id"])
        rows = screen.splitlines()
        prompt = "❯" if role == "claude-code" else "›"
        y = pane["y"]
        if y >= len(rows) or pane["x"] != 2:
            return None
        line = rows[y].strip()
        if line != prompt and not (role == "codex" and line == "› Ask Codex to do anything"):
            if role != "claude-code" or not self.claude_suggestion(pane, rows):
                return None
        if y + 1 < len(rows) and rows[y + 1].strip().strip("─━═-"):
            return None
        if any(marker in screen.lower() for marker in (
                "esc to cancel", "esc to interrupt", "enter to confirm", "esc to stop", "ctrl+c to interrupt")):
            return None
        return (session["id"], pane["pid"], role, pane["command"], y, hashlib.sha256(screen.encode()).digest())

    def offer_voice(self, session, pane):
        with self.input_lock:
            now = time.monotonic()
            self.voice_offers = {key: item for key, item in self.voice_offers.items() if item[0] > now}
            state = self.voice_state(session, pane)
            if state is not None:
                token = uuid.uuid4().hex
                self.voice_offers[pane["id"]] = (now + 60, token, state)
                pane["voiceOffer"] = token

    def send_attachments(self, session, pane_id, body):
        """Validate a single bounded message before writing any files.

        Up to 8 files, 16 MiB combined. Linear time and memory in payload bytes.
        Keep network reads and file writes outside the terminal input lock. A
        failed send removes only this request's newly created files.
        """
        if (not isinstance(body, dict) or set(body) != {"text", "files", "role"}
                or body["role"] not in AGENTS or not isinstance(body["text"], str)):
            raise RelayError(400, "Expected a chat message and files")
        files = body["files"]
        if not isinstance(files, list) or not 1 <= len(files) <= 8:
            raise RelayError(400, "Attach between one and eight files")
        decoded = {}
        remaining = MAX_FILE
        for index, item in enumerate(files, 1):
            if not isinstance(item, dict) or set(item) != {"name", "data"} or not isinstance(item["data"], str):
                raise RelayError(400, "Invalid attachment")
            name = item["name"]
            if (not isinstance(name, str) or not name.strip() or not name.isprintable() or len(name) > 255
                    or "/" in name or "\\" in name or name in (".", "..")):
                raise RelayError(400, "Choose a plain filename")
            try:
                data = base64.b64decode(item["data"], validate=True)
            except (ValueError, binascii.Error) as error:
                raise RelayError(400, "Invalid attachment data") from error
            if not data:
                raise RelayError(400, "Empty attachment")
            if len(data) > remaining:
                raise RelayError(413, "Attach nonempty files totaling at most 16 MiB")
            remaining -= len(data)
            # Only literal filename characters go into the generated chat paths.
            safe = re.sub(r"[^A-Za-z0-9._-]", "_", name)
            decoded[f"{index}-{safe[-150:]}"] = data
        collab = Path(self.environment(session["target"], "MERCURY_COLLAB"))
        if not collab.is_absolute() or not str(collab).isprintable():
            raise RelayError(409, "This session has no attachment directory")
        folder = "upload-" + uuid.uuid4().hex
        directory = collab / "artifacts" / folder
        paths = "\n".join(str(directory / name) for name in decoded)
        prompt = "Read the attached files on this host:\n" + paths
        if body["text"].strip():
            prompt += "\n\n" + body["text"]
        if len(prompt) > 8192:
            raise RelayError(413, "Shorten the message to leave space for attachment paths")
        try:
            with open_asset(collab, [], True) as root:
                try:
                    os.mkdir("artifacts", 0o700, dir_fd=root)
                except FileExistsError:
                    pass
            with open_asset(collab, ["artifacts"], True) as parent:
                with ExitStack() as rollback:
                    os.mkdir(folder, 0o700, dir_fd=parent)
                    rollback.callback(os.rmdir, folder, dir_fd=parent)
                    with open_asset(folder, [], True, parent=parent) as dest, ExitStack() as files_on_error:
                        for name, data in decoded.items():
                            fd = os.open(name, os.O_WRONLY | os.O_EXCL | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=dest)
                            files_on_error.callback(os.unlink, name, dir_fd=dest)
                            with os.fdopen(fd, "wb") as output:
                                output.write(data)
                        self.send(session, pane_id, {"text": prompt, "paste": True, "enter": True}, attachment_role=body["role"])
                        files_on_error.pop_all()
                    rollback.pop_all()
        except OSError as error:
            raise RelayError(503, "Could not save attachments. Check the host’s disk and permissions.") from error

    def send(self, session, pane_id, event, *, attachment_role=None):
        if not isinstance(event, dict):
            raise RelayError(400, "Expected a terminal input object")
        voice = event.get("voice")
        if "voice" in event:
            message = event.get("message")
            if (set(event) != {"voice", "message"} or not isinstance(voice, str) or not voice
                    or not isinstance(message, str) or not 0 < len(message) <= 500
                    or not message.isprintable() or not message.strip() or message.lstrip().startswith(("/", "!", "$"))):
                raise RelayError(400, "Voice input requires a short, single-line chat message")
            event = {"text": message, "paste": True, "enter": True}
        text, key, scroll = event.get("text"), event.get("key"), event.get("scroll")
        enter = event.get("enter", False)
        paste = event.get("paste", False)
        steps = event.get("steps")
        interrupt = event.get("interrupt", False)
        if interrupt is not False:
            if (interrupt is not True or scroll is not None or text is not None or key is not None
                    or steps is not None or enter is not False or paste is not False):
                raise RelayError(400, "Unsupported interrupt input")
        elif scroll is not None:
            if (scroll not in ("up", "down") or type(steps) is not int or not 1 <= steps <= 8
                    or text is not None or key is not None or enter is not False or paste is not False):
                raise RelayError(400, "Unsupported scroll input")
        elif (isinstance(text, str) and key is None and isinstance(enter, bool)
              and isinstance(paste, bool) and 0 < len(text) <= 8192):
            if any((ord(char) < 32 and char not in "\t\n\r") or ord(char) == 127 for char in text):
                raise RelayError(400, "Use the key controls for terminal shortcuts")
        elif not (text is None and enter is False and paste is False and isinstance(key, str) and key in KEYS):
            raise RelayError(400, "Unsupported terminal input")
        with self.input_lock:
            if attachment_role:
                self.get_session(session["id"])
            pane = next((pane for pane in self.panes(session) if pane["id"] == pane_id and not pane["dead"]), None)
            if pane is None:
                raise RelayError(404, "Pane is no longer available")
            if attachment_role:
                report_wrapped_agents([pane])
                if (pane["role"] != attachment_role or pane["status"] != "Running" or pane["inputOff"] or pane["mode"]
                        or pane["command"] not in AGENT_PROCESSES[pane["role"]] | {"node", "bun"}):
                    raise RelayError(409, "Choose a running agent in Conversation before sending files")
            offer = self.voice_offers.pop(pane_id, None)
            if voice and (not offer or offer[1] != voice or offer[0] <= time.monotonic()
                          or offer[2] != self.voice_state(session, pane)):
                raise RelayError(409, "The agent or prompt changed. Ask for status before trying again.")
            if pane["cutoffReason"] and scroll is None:
                if interrupt:
                    return
                raise RelayError(409, "This agent is frozen by the Knight Capital Cutoff")
            try:
                if interrupt:
                    self.interrupt(pane)
                elif scroll is not None:
                    if not pane["mouseScroll"]:
                        raise RelayError(409, "Pane is no longer handling scroll gestures")
                    code = 64 if scroll == "up" else 65
                    x, y = max(1, pane["width"] // 2), max(1, pane["height"] // 2)
                    wheel = f"\x1b[<{code};{x};{y}M".encode("ascii")
                    self.tmux("send-keys", "-H", "-t", pane_id, *(f"{byte:02x}" for byte in wheel * steps))
                elif text is not None:
                    # A Conversation submit pastes and presses Enter, which can
                    # accidentally answer a chooser. Manual terminal keys stay available.
                    if enter and pane["role"] == "claude-code":
                        collab = self.environment(session["target"], "MERCURY_COLLAB")
                        since = self.live_transcript_since(session, collab)
                        native, _ = self.live_claude(session, pane, collab, since, messages=True)
                        if self.current_claude_question(pane, native):
                            raise RelayError(409, "Claude is asking a question. Answer or cancel it in Terminal first.")
                    # Pass literal input over stdin so tmux's command parser never sees it.
                    buffer = "mercury-remote-" + uuid.uuid4().hex
                    self.tmux("load-buffer", "-b", buffer, "-", payload=text)
                    try:
                        flags = "-rdp" if paste else "-rd"
                        self.tmux("paste-buffer", flags, "-b", buffer, "-t", pane_id)
                    except TmuxError:
                        self.tmux("delete-buffer", "-b", buffer)
                        raise
                    if enter:
                        sent_at = time.time()
                        self.tmux("send-keys", "-t", pane_id, "Enter")
                        if pane["role"] in AGENTS and text.strip():
                            self.transcripts.remember_prompt(session["id"], pane_id, text, sent_at)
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

    def document_review(self, session, scope):
        if scope not in ("task", "session", "project"):
            raise RelayError(400, "Choose This task, This session, or Project")
        review, label, base, _ = self.review_selection(session, "task" if scope == "task" else "uncommitted")
        return review, label, base

    def pinned_documents(self, session):
        """Combine operator pins with public documents under the author's own notes directory."""
        with self.signal_lock:
            files = self.published_notes.get(session["id"], {}).copy()
        raw = self.tmux("show-options", "-qv", "-t", session["target"], "@mercury-remote-documents")
        if not raw.strip():
            return files
        try:
            paths = json.loads(raw)
            if not isinstance(paths, list) or len(paths) > 128:
                raise ValueError
            for name in paths:
                if not isinstance(name, str) or not name.startswith("/") or not document_kind(name):
                    raise ValueError
                name.encode("utf-8")
                components(name[1:])
                files[pin_key(name)] = Path(name)
            return files
        except (ValueError, RelayError, RecursionError) as error:
            raise RelayError(409, "Check the session's @mercury-remote-documents file list") from error

    def documents(self, session, scope, kind, order="", reference=""):
        if kind and kind not in DOCUMENT_TYPES and kind != "other":
            raise RelayError(400, "Unknown document type")
        roots = self.asset_roots(session)
        origins = dict(roots)
        lookup = reference
        if reference:
            reference = reference.removeprefix("./")
            if not reference or len(reference) > 4096 or reference == "/":
                raise RelayError(400, "Invalid document reference")
            collab = self.environment(session["target"], "MERCURY_COLLAB")
            lookup = str(Path.home()) + reference[1:] if reference.startswith("~/") else reference
            # Only the known workspace prefix can contain hidden components.
            prefix = collab.rstrip("/") + "/" if collab and collab.startswith("/") else ""
            if prefix and lookup.startswith(prefix):
                if not components(lookup[len(prefix):]):
                    raise RelayError(400, "Invalid document reference")
            else:
                components(lookup.removeprefix("/"))
        since = int(session["created"]) if scope == "session" else 0
        notice = ""
        task = None
        if scope == "task":
            collab = self.environment(session["target"], "MERCURY_COLLAB")
            task = task_assets(read_team_record(collab, "workflow"), session, collab)
        sources = [shared_documents(roots, task)]
        if scope != "task":
            pins = self.pinned_documents(session)
            origins.update({key: path.parent for key, path in pins.items()})
            sources.append(pinned_entries(pins))
        try:
            review, label, base = self.document_review(session, scope)
            origins[project_key(review.root)] = review.root
            names = review.changes(base) if scope == "task" else review.document_paths()
            sources.append(project_documents(review, roots, names, task))
            if scope == "task":
                notice = label
        except RelayError as error:
            if error.status != 409:
                raise
            reason = str(error).replace("Choose Whole branch or Uncommitted", "Choose This session or Project")
            notice = reason.rstrip(".") + ". Showing shared files only."
        # Match only authorized entries. A reference never becomes a path to open.
        def refers_to(entry):
            key, relative = entry["path"].split("/", 1)
            full = str(origins[key] / relative)
            return full == lookup if lookup.startswith("/") else full.endswith("/" + lookup)

        matches = (entry for source in sources for entry in source
                   if entry["modified"] >= since and (not kind or entry["kind"] == kind)
                   and (not reference or refers_to(entry)))
        return {**rank_assets(matches, order), "scope": scope, "notice": notice, "reference": reference}

    def read_document(self, session, path, scope, download):
        parts = components(path)
        roots = self.asset_roots(session)
        if parts and parts[0].startswith("pinned-"):
            pin = self.pinned_documents(session).get(parts[0])
            if not pin or parts[1:] != [pin.name]:
                raise RelayError(404, "Shared document is unavailable")
            return read_asset(Path("/"), pin.parts[1:], MAX_DOWNLOAD if download else MAX_FILE)
        if parts and parts[0].startswith("project-"):
            review, _, _ = self.document_review(session, scope)
            relative = "/".join(parts[1:])
            if (parts[0] != project_key(review.root) or not document_kind(relative)
                    or relative not in review.document_paths(relative)):
                raise RelayError(404, "Project document is unavailable")
            roots = {parts[0]: review.root}
        return asset_bytes(roots, path, MAX_DOWNLOAD if download else MAX_FILE)


def components(path):
    parts = path.split("/") if path else []
    if len(parts) > 32 or any(not part or part.startswith(".") or "\x00" in part for part in parts):
        raise RelayError(404, "File is unavailable")
    return parts


@contextmanager
def open_asset(root, parts, directory, *, parent=None):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    descriptor = None
    try:
        descriptor = os.open(root, flags | os.O_DIRECTORY, dir_fd=parent)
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


def rank_assets(entries, order, folders=False):
    """Rank before limiting. For n matches and k=2001, use O(n log k) time
    and O(k) additional space. Test both ends of a listing larger than k.
    """
    order = order or ("name-asc" if folders else "newest")
    if order not in ("name-asc", "name-desc", "oldest", "newest"):
        raise RelayError(400, "Choose a name or modified date sort")
    reverse = order in ("name-desc", "newest")

    def key(entry):
        value = entry["name"].casefold() if order.startswith("name") else entry["modified"]
        return (entry["directory"] == reverse, value, entry["path"])

    select = heapq.nlargest if reverse else heapq.nsmallest
    page = select(2001, entries, key=key)
    return {"entries": page[:2000], "truncated": len(page) > 2000, "order": order}


def browse(roots, path, order=""):
    parts = components(path)
    if not parts:
        entries = []
        for root_id, root in roots.items():
            with open_asset(root, (), True) as fd:
                entries.append({"name": root.name, "path": root_id, "directory": True,
                                "modified": os.fstat(fd).st_mtime})
        return rank_assets(entries, order, folders=True)
    if parts[0] not in roots:
        raise RelayError(404, "Asset folder is unavailable")
    with open_asset(roots[parts[0]], parts[1:], True) as folder:
        entries = []
        for name in os.listdir(folder):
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
                                "size": None if directory else info.st_size, "modified": info.st_mtime})
        return rank_assets(entries, order, folders=True)


def asset_bytes(roots, path, limit=MAX_FILE):
    parts = components(path)
    if len(parts) < 2 or parts[0] not in roots:
        raise RelayError(404, "File is unavailable")
    return read_asset(roots[parts[0]], parts[1:], limit)


def read_asset(root, parts, limit):
    """Read validated path components below a trusted directory without following links."""
    with open_asset(root, parts, False) as descriptor:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise RelayError(404, "File is unavailable")
        if info.st_size <= limit:
            with os.fdopen(descriptor, "rb", closefd=False) as file:
                data = file.read(limit + 1)
            if len(data) <= limit:
                return data
        raise RelayError(413, "File exceeds the 64 MB download limit" if limit == MAX_DOWNLOAD
                         else "File exceeds the 16 MB preview limit. Use Download instead.")


DOCUMENT_TYPES = {
    "markdown": ("md", "mdx", "markdown", "mdown"),
    "pdf": ("pdf",),
    "image": ("png", "jpg", "jpeg", "gif", "webp", "heic", "tif", "tiff", "bmp", "svg"),
    "office": ("doc", "docx", "ppt", "pptx", "xls", "xlsx", "odt", "ods", "odp", "pages", "numbers", "key"),
    "text": ("txt", "rtf", "rst", "tex", "csv", "tsv", "html", "htm", "adoc"),
}
DOCUMENT_SUFFIXES = {"." + ext: kind for kind, extensions in DOCUMENT_TYPES.items() for ext in extensions}


def is_utf8(name):
    try:
        name.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def document_kind(name):
    return DOCUMENT_SUFFIXES.get(Path(name).suffix.lower())


def pin_key(name):
    return "pinned-" + hashlib.sha256(name.encode()).hexdigest()[:24]


def _listed_notes(text, heading):
    """Only a contiguous list of backticked basenames below the author's notes path."""
    if "/`:" not in text:
        return
    listing = allow_gap = False
    fence = None
    for raw in text.splitlines():
        line = raw.strip()
        if fence:
            if line.startswith(fence) and not line.strip(fence[0]):
                fence = None
            continue
        if line.startswith(("```", "~~~")):
            fence = line[:len(line) - len(line.lstrip(line[0]))]
            listing = allow_gap = False
            continue
        if allow_gap and not line:
            allow_gap = False
            continue
        allow_gap = False
        if listing:
            # Exactly one filename per bullet, no folder, link target or prose.
            item = re.fullmatch(r"[-*+] +`([^`/\\]{1,4096})`", line)
            if item:
                yield item[1]
                continue
        listing = allow_gap = not line.startswith(">") and heading.search(line) is not None


def referenced_notes(collab, role, messages, since):
    """Index explicit first-party note paths in recent public replies, never arbitrary chat paths.

    Linear in the bounded transcript tail. Keep the newest 128 unique paths per author.
    Listing and reading reopen from / with O_NOFOLLOW at every component.
    """
    folder = collab / "notes" / role
    if role not in AGENTS or not collab.is_absolute() or ".." in collab.parts:
        return {}
    prefixes = [str(folder), "notes/" + role, "./notes/" + role]
    if folder.is_relative_to(Path.home()):
        prefixes.append("~/" + str(folder.relative_to(Path.home())))
    roots = "(?:" + "|".join(re.escape(prefix) for prefix in prefixes) + ")/"
    # A heading ends with the exact backticked directory followed by a colon.
    heading = re.compile(r"(?<!\S)`" + roots + r"`:$")
    pattern = re.compile(
        r"[`]" + roots + r"([^`\r\n]{1,4096})[`]" +
        r"""|(?<![^\s'"\[(<])""" + roots + r"""([^\s`'"<>()[\]]{1,4096})""")
    files = {}
    for message in reversed(messages):
        if (message["direction"] != "reply" or (message.get("at") or 0) < since
                or message.get("id") == CURRENT_QUESTION or message.get("embedded")):
            continue
        text = message["text"]
        direct = (match[1] or match[2].rstrip(".,;:!?") for match in pattern.finditer(text))
        for relative in chain(direct, _listed_notes(text, heading)):
            # A .key file can be a private key as well as a Keynote document.
            if not document_kind(relative) or relative.lower().endswith(".key") or not relative.isprintable():
                continue
            try:
                path = folder.joinpath(*components(relative))
                files[pin_key(str(path))] = path
            except (RelayError, UnicodeEncodeError):
                continue  # Hidden paths, traversal and invalid Unicode never become pins.
            if len(files) == 128:
                return files
    return files


def project_key(root):
    # A separate namespace keeps allowlisted project documents out of the unrestricted folder API.
    return "project-" + hashlib.sha256(os.fsencode(root)).hexdigest()[:24]


def task_assets(workflow, session, collab):
    """Only associate shared files with a task by a launch-bound ID or explicit delivery evidence."""
    task = (workflow or {}).get("task")
    if not isinstance(task, dict) or task.get("launch") != session["launch"] or not task.get("id"):
        return "", set()
    delivery = workflow.get("delivery") or {}
    evidence = delivery.get("evidence") if isinstance(delivery, dict) else None
    paths = list(evidence.values()) if isinstance(evidence, dict) else []
    if isinstance(delivery, dict):
        paths.append(delivery.get("artifact"))
    return task["id"], {Path(collab) / name for name in paths if isinstance(name, str)}


def included_shared_file(task, root, relative):
    if task is None:
        return True
    task_id, evidence = task
    return bool(task_id) and (root / relative in evidence or task_id in relative.parts or task_id == relative.stem)


def document_entry(key, root, relative, info):
    return {"name": relative.name, "path": f"{key}/{relative}",
            "folder": str(Path(root.name) / relative.parent), "modified": info.st_mtime,
            "size": info.st_size, "kind": document_kind(relative) or "other", "directory": False}


def pinned_entries(pins):
    """List live metadata for the exact files shared with this session."""
    for key, path in pins.items():
        try:
            with open_asset(Path("/"), path.parts[1:], False) as fd:
                info = os.fstat(fd)
                if stat.S_ISREG(info.st_mode):
                    yield document_entry(key, path.parent, Path(path.name), info)
        except RelayError as error:
            if error.status != 404:
                raise
            # Missing or rotated files must not hide the rest of the list.


def shared_documents(roots, task):
    """Walk configured exports only, with the same no-follow opens and depth limit as previews."""
    def walk(key, root, parts):
        with open_asset(root, parts, True) as fd, os.scandir(fd) as entries:
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                try:
                    entry.name.encode("utf-8")
                    info = entry.stat(follow_symlinks=False)
                    relative = Path(*parts, entry.name)
                    if stat.S_ISDIR(info.st_mode) and len(parts) < 30 and root / relative not in roots.values():
                        yield from walk(key, root, relative.parts)
                    elif stat.S_ISREG(info.st_mode) and included_shared_file(task, root, relative):
                        yield document_entry(key, root, relative, info)
                except (FileNotFoundError, PermissionError, UnicodeEncodeError):
                    continue  # Rotated files and names the JSON API cannot represent.
                except RelayError as error:
                    if error.status != 404:
                        raise
                    # A child directory disappeared or was replaced by a link.
    for key, root in roots.items():
        yield from walk(key, root, ())


def project_documents(review, shared, names, task):
    """Use one Git listing per worktree. Only stat candidate document paths, never their contents.
    For n names and k <= 2001 displayed rows, selection is O(n log k) with O(k) ranked rows
    plus Git's listing. Test that the newest results survive truncation regardless of directory order.
    """
    key = project_key(review.root)
    nested = set(shared.values())
    for name in names:
        if not document_kind(name):
            continue
        relative = Path(name)
        parts = relative.parts
        if relative.is_absolute() or len(parts) > 31 or any(p.startswith(".") for p in parts):
            continue
        full = review.root / relative
        export = next((parent for parent in full.parents if parent in nested), None)
        if export and included_shared_file(task, export, full.relative_to(export)):
            continue
        try:
            with open_asset(review.root, parts, False) as fd:
                info = os.fstat(fd)
                if stat.S_ISREG(info.st_mode):
                    yield document_entry(key, review.root, relative, info)
        except RelayError as error:
            if error.status != 404:
                raise
            # Deleted files and symlinks have no readable document in this worktree.


class GitReview:
    diff_flags = ("--no-ext-diff", "--no-textconv", "--no-renames", "--no-color", "--no-relative",
                  "--ignore-submodules=dirty")

    def __init__(self, root):
        if not root:
            raise RelayError(404, "This session has no Git project to review")
        self.root = root.resolve()
        top = Path(os.fsdecode(self.git("rev-parse", "--show-toplevel").removesuffix(b"\n")))
        if top.resolve() != self.root:
            raise RelayError(404, "The Mercury project must point to the Git worktree root")
        self.head = self.git("rev-parse", "--verify", "HEAD").strip().decode("ascii")

    def git(self, *arguments):
        # Read the session's working tree without running external diff drivers.
        environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        environment.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0")
        try:
            result = subprocess.run(
                ["git", "--no-pager", "--literal-pathspecs", "-C", str(self.root),
                 "-c", "core.fsmonitor=false", "-c", "core.bigFileThreshold=1m", *arguments],
                capture_output=True, env=environment, timeout=5, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise RelayError(503, "Git is unavailable or the review timed out") from error
        if result.returncode:
            raise RelayError(409, "Git could not read the project history or working tree")
        return result.stdout

    def common_directory(self):
        return Path(os.fsdecode(self.git("rev-parse", "--path-format=absolute", "--git-common-dir").strip())).resolve()

    def branch_start(self, branch):
        if branch == "HEAD":
            return None, None
        try:
            entries = self.git("reflog", "show", "--format=%H%x09%gs", "refs/heads/" + branch).decode().splitlines()
        except RelayError:
            return None, None
        for entry in reversed(entries):
            commit, _, message = entry.partition("\t")
            if message.startswith("branch: Created from "):
                return commit, message.removeprefix("branch: Created from ")
        return None, None

    def document_paths(self, path=None):
        arguments = ("--", path) if path else ()
        data = self.git("ls-files", "-z", "--cached", "--others", "--exclude-standard", *arguments)
        return (os.fsdecode(name) for name in data.split(b"\0") if name and is_utf8(name))

    def changes(self, base=None):
        tracked = self.git("diff", *self.diff_flags, "--name-status", "-z", base or self.head, "--")
        fields = tracked.decode("utf-8", "replace").split("\0")
        files = {name: status for status, name in zip(fields[::2], fields[1::2])}
        untracked = self.git("ls-files", "--others", "--exclude-standard", "-z").decode("utf-8", "replace")
        for name in untracked.split("\0"):
            if name:
                files[name] = "M" if files.get(name) == "D" else files.get(name, "?")
        return files

    def source(self, path, limit):
        with open_asset(self.root, path.split("/"), False) as descriptor:
            info = os.fstat(descriptor)
            if not stat.S_ISREG(info.st_mode):
                raise RelayError(404, "This file cannot be reviewed")
            if info.st_size > limit:
                raise RelayError(413, "This file is too large to preview")
            with os.fdopen(descriptor, "rb", closefd=False) as file:
                data = file.read(limit + 1)
        if len(data) > limit:
            raise RelayError(413, "This file is too large to preview")
        return data

    def comparison_base(self, against):
        if against == "parent":
            try:
                return self.parent_base()
            except RelayError as error:
                if error.status != 409:
                    raise
        return "Git HEAD", self.head

    def github_branch(self):
        try:
            branch = self.git("symbolic-ref", "--quiet", "--short", "HEAD").decode("utf-8").strip()
        except (RelayError, UnicodeError):
            return None
        if not branch:
            return None
        remotes = []
        for key in (f"branch.{branch}.pushRemote", "remote.pushDefault", f"branch.{branch}.remote"):
            try:
                remote = self.git("config", "--get", key).decode("utf-8").strip()
                if remote and remote != "." and not remote.startswith("-"):
                    remotes.append(remote)
            except (RelayError, UnicodeError):
                continue
        for remote in dict.fromkeys([*remotes, "origin", "upstream"]):
            try:
                address = self.git("remote", "get-url", "--push", remote).decode("utf-8").strip()
                if address.startswith("git@github.com:"):
                    path = address.removeprefix("git@github.com:")
                else:
                    url = urlsplit(address)
                    if url.hostname != "github.com" or url.scheme not in ("https", "ssh", "git"):
                        continue
                    path = url.path.lstrip("/")
                project = path.rstrip("/").removesuffix(".git")
                if re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", project) and project.split("/")[1] not in (".", ".."):
                    return f"https://github.com/{project}/tree/{quote(branch, safe='/')}"
            except (RelayError, ValueError):
                continue
        return None

    def inspect(self, path, against="", resolved=None):
        parent, base = resolved or self.comparison_base(against)
        files = self.changes(base)
        if not path:
            entries = [{"path": name, "status": files[name]} for name in sorted(files)[:500]]
            return {"files": entries, "truncated": len(files) > len(entries), "base": parent,
                    "githubURL": self.github_branch()}
        if path not in files:
            raise RelayError(404, "This file is no longer in the working tree changes")
        if files[path] == "?":
            data = self.source(path, MAX_DIFF)
            if b"\0" in data:
                return {"diff": "Binary file", "truncated": False, "base": parent}
            content = data.decode("utf-8", "replace")
            lines = content.splitlines(keepends=True)
            if lines and not lines[-1].endswith("\n"):
                lines[-1] += "\n"
            diff = "".join(difflib.unified_diff([], lines, fromfile="/dev/null", tofile=f"b/{path}"))
            if lines and not content.endswith("\n"):
                diff += "\\ No newline at end of file\n"
            diff = diff.encode()
        else:
            diff = self.git("diff", *self.diff_flags, base, "--", path)
        return {"diff": diff[:MAX_DIFF].decode("utf-8", "replace"), "truncated": len(diff) > MAX_DIFF, "base": parent}

    def parent_base(self):
        refs = set(self.git("for-each-ref", "--format=%(refname)", "refs/remotes").decode().splitlines())
        for remote in ("upstream", "origin"):
            for branch in ("HEAD", "main", "master"):
                ref = f"refs/remotes/{remote}/{branch}"
                if ref in refs:
                    parent = self.git("rev-parse", "--symbolic-full-name", ref).decode().strip()
                    base = self.git("merge-base", self.head, ref).decode().strip()
                    return parent.removeprefix("refs/remotes/"), base
        active = self.git("rev-parse", "--abbrev-ref", "HEAD").decode().strip()
        local = set(self.git("for-each-ref", "--format=%(refname:short)", "refs/heads").decode().splitlines())
        for branch in ("main", "master"):
            if branch in local and branch != active:
                base = self.git("merge-base", self.head, "refs/heads/" + branch).decode().strip()
                return branch, base
        raise RelayError(409, "Mercury could not find the parent branch. Configure the project's upstream or origin remote.")

    def editable_comparison(self, files, selected, base):
        if selected and selected not in files:
            raise RelayError(404, "This file is no longer changed against the parent branch")
        candidates = []
        for name in ([selected] if selected else files):
            if name.lower().endswith(".code-workspace"):
                continue  # VS Code opens its workspace manifests as workspaces rather than files.
            status = files[name]
            try:
                info = (self.root / name).lstat()
            except FileNotFoundError:
                if status == "D":
                    candidates.append((0, name))
            except OSError:
                continue
            else:
                if stat.S_ISREG(info.st_mode) and info.st_size <= MAX_REVIEW_SOURCE:
                    candidates.append((info.st_mtime_ns, name))
        for _, name in sorted(candidates, reverse=True):
            status = files[name]
            try:
                deleted = status == "D"
                current = b"" if deleted else self.source(name, MAX_REVIEW_SOURCE)
                if b"\0" in current:
                    continue
                previous = b""
                if status not in ("A", "?"):
                    object_name = f"{base}:{name}"
                    if int(self.git("cat-file", "-s", object_name)) > MAX_REVIEW_SOURCE:
                        continue
                    previous = self.git("cat-file", "blob", object_name)
            except RelayError:
                continue
            if b"\0" not in previous and previous != current:
                return name, previous, deleted
        return None


def save_review(cache, snapshots):
    try:
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = cache.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise RelayError(503, "Mercury's review cache must be private to the host user")
        # Allow a review to be reopened without retaining an unbounded number of snapshots.
        cutoff = time.time() - 2 * 86400
        for entry in cache.glob("review-*"):
            try:
                info = entry.lstat()
                if stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and info.st_mtime < cutoff:
                    shutil.rmtree(entry)
            except OSError:
                pass
        folder = Path(tempfile.mkdtemp(prefix="review-", dir=cache))
        for name, contents in snapshots.items():
            file = folder / name
            with file.open("xb") as output:
                output.write(contents)
            file.chmod(0o400)
        return folder
    except OSError as error:
        raise RelayError(503, "Mercury could not save this review on the host") from error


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

    def address_string(self):
        return self.client_address[0] if isinstance(self.client_address, tuple) else "local proxy"

    def authorize(self):
        if self.server.tailscale_users is not None:
            logins = self.headers.get_all("Tailscale-User-Login", [])
            allowed = self.server.tailscale_users
            if len(logins) != 1 or not logins[0].strip() or (allowed and logins[0] not in allowed):
                raise RelayError(403, "Sign into Tailscale with an account authorized on this Mercury host")
        else:
            expected = b"Bearer " + self.server.token
            provided = self.headers.get("Authorization", "").encode("utf-8")
            if not hmac.compare_digest(provided, expected):
                raise RelayError(401, "Check the host access token")

    def read_input(self, limit=65536):
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size <= limit:
            raise RelayError(400, "Invalid input size")
        return json.loads(self.rfile.read(size))

    def dispatch(self, method):
        relay = self.server.mercury
        try:
            self.authorize()
            url = urlsplit(self.path)
            query = parse_qs(url.query, max_num_fields=8)
            def value(name):
                return query.get(name, [""])[0]
            route = (method, url.path)
            if route == ("GET", "/v1/sessions"):
                sessions = [{"id": session["id"], "name": session["name"],
                             "project": relay.project_label(session), "signals": relay.signals(session)}
                            for session in relay.inventory().values()]
                self.send_json(200, {"sessions": sessions})
                return
            if route not in {("GET", "/v1/snapshot"), ("POST", "/v1/input"), ("POST", "/v1/cutoff"),
                             ("GET", "/v1/assets"), ("GET", "/v1/file"), ("GET", "/v1/changes"),
                             ("POST", "/v1/review"), ("GET", "/v1/dashboard"), ("POST", "/v1/dashboard"),
                             ("POST", "/v1/sync"), ("POST", "/v1/attachments")}:
                raise RelayError(404, "Mercury Remote endpoint is unavailable")
            if method == "POST" and self.server.tailscale_users is not None and (
                self.headers.get("Origin") is not None or
                self.headers.get_content_type() != "application/json"
            ):
                raise RelayError(403, "Send this request from Mercury Remote")
            session = relay.get_session(value("session"))
            if route == ("GET", "/v1/snapshot"):
                self.send_json(200, relay.snapshot(
                    session, value("history") == "1", value("pane"), value("reflow")
                ))
            elif route == ("POST", "/v1/attachments"):
                if not relay.upload_slot.acquire(blocking=False):
                    raise RelayError(429, "Another upload is in progress. Try again shortly.")
                try:
                    relay.send_attachments(session, value("pane"), self.read_input(MAX_UPLOAD_BODY))
                finally:
                    relay.upload_slot.release()
                self.send_json(200, {"ok": True})
            elif route == ("POST", "/v1/input"):
                event = self.read_input()
                pane_id = value("pane")
                relay.send(session, pane_id, event)
                response = {"ok": True}
                echo = event.get("echo")
                if echo in ("visible", "history"):
                    try:
                        response["pane"] = relay.terminal_echo(session, pane_id, echo == "history")
                    except (RelayError, TmuxError, ValueError):
                        pass  # The pane can exit while redrawing. The input was already accepted.
                self.send_json(200, response)
            elif route == ("POST", "/v1/cutoff"):
                self.send_json(200, relay.set_cutoff(session, value("pane"), self.read_input()))
            elif route == ("GET", "/v1/dashboard"):
                self.send_json(200, relay.dashboard(session))
            elif route == ("POST", "/v1/dashboard"):
                self.send_json(200, relay.set_team(session, self.read_input()))
            elif route == ("POST", "/v1/sync"):
                self.send_json(200, relay.sync(session))
            elif route == ("GET", "/v1/assets"):
                if value("scope"):
                    self.send_json(200, relay.documents(session, value("scope"), value("kind"),
                                                        value("order"), value("reference")))
                else:
                    self.send_json(200, browse(relay.asset_roots(session), value("path"), value("order")))
            elif route == ("GET", "/v1/changes"):
                self.send_json(200, relay.inspect_changes(session, value("path"), value("base"), value("context")))
            elif route == ("POST", "/v1/review"):
                self.send_json(200, relay.prepare_review(session, value("path"), value("base") or "parent", value("context")))
            else:
                self.send_data(200, relay.read_document(session, value("path"), value("scope"), value("download") == "1"),
                               "application/octet-stream")
        except RelayError as error:
            self.send_json(error.status, {"error": str(error)})
        except TmuxError:
            self.send_json(404, {"error": "Mercury's agents window or pane is no longer available"})
        except ValueError:
            self.send_json(400, {"error": "Malformed request"})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass


class ThreadingUnixServer(ThreadingMixIn, UnixStreamServer):
    daemon_threads = True


@contextmanager
def private_listener(path):
    # A private directory prevents ordinary local users from bypassing Serve and setting their own identity.
    parent = path.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.getuid() or parent.st_mode & 0o077:
        raise ValueError("the listen socket must be in a private (0700) directory owned by this user")
    with (path.parent / (path.name + ".lock")).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("the Mercury relay is already listening on this socket") from None
        try:
            old_socket = path.lstat()
        except FileNotFoundError:
            pass
        else:
            if not stat.S_ISSOCK(old_socket.st_mode) or old_socket.st_uid != os.getuid():
                raise ValueError("the listen socket path already exists and is not an owned socket")
            path.unlink()
        try:
            with ThreadingUnixServer(str(path), Handler) as server:
                path.chmod(0o600)
                yield server
        finally:
            path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--socket", help="optional absolute tmux socket path")
    auth = parser.add_mutually_exclusive_group(required=True)
    auth.add_argument("--listen-unix", type=Path, help="private Unix socket for Tailscale Serve")
    auth.add_argument("--token-file", type=Path, help="legacy loopback relay sign-in")
    parser.add_argument("--tailscale-user", action="append", default=[],
                        help="optionally restrict Serve to this Tailscale login (repeat for additional accounts)")
    parser.add_argument("--audit-store", type=Path, default=os.environ.get(
        "MERCURY_AUDIT_STORE", str(Path.home() / ".local/share/mercury/audit")
    ))
    parser.add_argument("--assets", action="append", default=[], metavar="SESSION=/DIRECTORY")
    args = parser.parse_args()
    if args.listen_unix and not args.listen_unix.is_absolute():
        parser.error("--listen-unix expects an absolute socket path")
    if args.tailscale_user and not args.listen_unix:
        parser.error("--tailscale-user requires --listen-unix")
    if any(not user.strip() or user != user.strip() for user in args.tailscale_user):
        parser.error("--tailscale-user expects an exact Tailscale login")
    try:
        token = None
        if args.token_file:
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
        listener = (private_listener(args.listen_unix) if args.listen_unix else
                    ThreadingHTTPServer(("127.0.0.1", args.port), Handler))
        with listener as server:
            cutoff_path = (args.listen_unix or args.token_file).parent / "cutoff-limits.json"
            server.mercury = Mercury(args.socket, exports, args.audit_store, cutoff_path)
            server.tailscale_users = frozenset(args.tailscale_user) if args.listen_unix else None
            server.token = token
            endpoint = f"unix:{args.listen_unix}" if args.listen_unix else f"http://127.0.0.1:{server.server_port}"
            print(f"Mercury Remote listening on {endpoint}", flush=True)
            done = threading.Event()
            watchdog = threading.Thread(target=server.mercury.watch_usage, args=(done,), daemon=True)
            watchdog.start()
            threading.Thread(target=server.mercury.watch_signals, args=(done,), daemon=True).start()
            try:
                server.serve_forever()
            finally:
                done.set()
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
