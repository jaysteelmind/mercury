"""Read numeric usage from launch-bound audit captures and the active Codex rollout."""

from collections import defaultdict, OrderedDict
from datetime import datetime, timezone
from functools import lru_cache
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import threading
import time

RAW_LIMIT = 16 * 1024 * 1024
CODEX_TAIL = 4 * 1024 * 1024
TOTAL_WINDOW = 6 * 60 * 60


def number(value):
    return value if type(value) is int and 0 <= value < 2**53 else 0


def timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
        return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).timestamp()
    except (ValueError, OSError, OverflowError):
        return None


def json_lines(data):
    for line in data.splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            yield record


def counts(usage, keys):
    if not isinstance(usage, dict) or not any(type(usage.get(key)) is int for key in keys):
        return None
    return tuple(number(usage.get(key)) for key in keys)


def claude_observation(record):
    if (record.get("type") != "assistant" or record.get("isSidechain")
            or record.get("isMeta") or record.get("isApiErrorMessage")):
        return None
    message = record.get("message")
    if not isinstance(message, dict) or message.get("model") == "<synthetic>":
        return None
    usage = counts(message.get("usage"), ("input_tokens", "output_tokens", "cache_read_input_tokens",
                                           "cache_creation_input_tokens"))
    at = timestamp(record.get("timestamp"))
    if usage is None or at is None:
        return None
    return message.get("id") or record.get("requestId"), at, sum(usage), usage[2]


def merge_request(requests, key, at, total, cached):
    # A request can span several content blocks and appear in both telemetry sources.
    prior = requests.get(key)
    if prior:
        at = min(at, prior[0])
        if prior[1] > total:
            total, cached = prior[1:]
    requests[key] = (at, total, cached)


class Usage:
    def __init__(self, audit_store):
        self.store = Path(audit_store)
        self.claude_files = OrderedDict()
        self.claude_lock = threading.Lock()
        self.audit_cache = {}
        self.audit_lock = threading.Lock()
        self.codex_reader = CodexUsageReader()

    @lru_cache(maxsize=128)
    def capture(self, role, digest):
        if not re.fullmatch(r"[a-f0-9]{64}", digest):
            return ()
        path = self.store / "raw" / "sha256" / digest[:2] / (digest + ".gz")
        try:
            with gzip.open(path, "rb") as handle:
                data = handle.read(RAW_LIMIT + 1)
            if role == "symi" and len(data) <= RAW_LIMIT and not data.lstrip().startswith(b"{"):
                result = subprocess.run(["bash", "-c", "set -o pipefail; zstd -dc | head -c 16777217"], input=data,
                                        capture_output=True, timeout=3, check=True)
                data = result.stdout
        except (OSError, EOFError, subprocess.SubprocessError):
            return ()
        if len(data) > RAW_LIMIT:
            return ()
        observations = []
        for index, record in enumerate(json_lines(data)):
            if role == "claude-code":
                observation = claude_observation(record)
                if observation:
                    key, at, total, cached = observation
                    observations.append((key if isinstance(key, str) else (digest, index), at, total, cached))
                continue
            at = timestamp(record.get("timestamp"))
            if role == "symi" and type(record.get("time")) is int and 0 <= record["time"] < 2**53:
                at = record["time"] / 1000
            if at is None:
                continue
            if role == "symi" and record.get("type") == "assistant/message":
                payload = record.get("data")
                if not isinstance(payload, dict):
                    continue
                usage = counts(payload.get("usage"), ("uncachedInputTokens", "outputTokens", "cacheReadTokens",
                                                     "cacheWriteTokens"))
                # Captures can overlap. The same native record must count once,
                # regardless of which compressed capture contains it.
                request = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
            else:
                continue
            if usage is not None:
                fresh, output, cached, cache_write = usage
                observations.append((request if isinstance(request, str) else (digest, index),
                                     at, fresh + output + cached + cache_write, cached))
        return tuple(observations)

    def claude_requests(self, handle, native_id, since):
        """Read complete records from the verified launch transcript, independently of the chat tail."""
        with self.claude_lock:
            info = os.fstat(handle.fileno())
            key = (native_id, since, info.st_dev, info.st_ino)
            size, mtime, offset, requests = self.claude_files.pop(key, (0, 0, 0, {}))
            if info.st_size < size or (info.st_size == size and info.st_mtime_ns != mtime):
                offset, requests = 0, {}
            handle.seek(offset)
            while line := handle.readline(RAW_LIMIT + 1):
                oversized = len(line) > RAW_LIMIT
                while line and not line.endswith(b"\n") and len(line) > RAW_LIMIT:
                    line = handle.readline(RAW_LIMIT + 1)
                if not line.endswith(b"\n"):
                    break  # Retry a partially written record on the next poll.
                offset = handle.tell()
                if oversized or b'"usage"' not in line:
                    continue
                for record in json_lines(line):
                    if record.get("sessionId") != native_id:
                        continue
                    observation = claude_observation(record)
                    if observation and isinstance(observation[0], str) and observation[0] and observation[1] >= since:
                        merge_request(requests, *observation)
            self.claude_files[key] = (info.st_size, info.st_mtime_ns, offset, requests)
            while len(self.claude_files) > 64:
                self.claude_files.popitem(last=False)
            return requests.copy()

    def audited(self, role, digests, launch, created, native=None):
        if (not digests and not native) or role not in ("claude-code", "symi"):
            return None
        start = int(created)
        with self.audit_lock:
            if (launch, role) not in self.audit_cache and len(self.audit_cache) >= 64:
                self.audit_cache.clear()
            seen, requests = self.audit_cache.setdefault((launch, role), (set(), {}))
            for digest in digests:
                if digest in seen:
                    continue
                for key, at, total, cached in self.capture(role, digest):
                    if at < start:
                        continue
                    merge_request(requests, key, at, total, cached)
                seen.add(digest)
            if native:
                # Keep live data out of the audit cache so disabling native access takes effect immediately.
                requests = requests.copy()
                for key, observation in native.items():
                    merge_request(requests, key, *observation)
            if not requests:
                return None
            now = time.time()
            recent = [(total, cached) for at, total, cached in requests.values() if now - 60 < at <= now]
            window = [(total, cached) for at, total, cached in requests.values() if now - TOTAL_WINDOW < at <= now]
            return {"total": sum(total for total, _ in window),
                    "cached": sum(cached for _, cached in window),
                    "perMinute": sum(total for total, _ in recent),
                    "cachedPerMinute": sum(cached for _, cached in recent),
                    "source": "Claude transcript + audit" if native else "Audit"}

    def codex(self, path):
        return self.codex_reader.read(path, time.time()) if path else None

    @staticmethod
    def codex_rollout(pane_pid, screen=None):
        if not pane_pid.isdecimal():
            return None
        root = (Path.home() / ".codex" / "sessions").resolve()
        try:
            output = subprocess.check_output(["ps", "-e", "-o", "pid=,ppid=,comm="],
                                             text=True, timeout=2, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return None
        children = defaultdict(list)
        commands = {}
        for row in output.splitlines():
            fields = row.split(maxsplit=2)
            if len(fields) == 3:
                pid, ppid, command = fields
                children[ppid].append((pid, command))
                commands[pid] = command
        descendants = [(pane_pid, commands.get(pane_pid))]
        found = set()
        clients = []
        for pid, command in descendants:
            descendants.extend(children[pid])
            if command == "codex":
                clients.append(pid)
                for descriptor in Path("/proc", pid, "fd").glob("*"):
                    try:
                        path = descriptor.readlink()
                        if path.is_relative_to(root) and path.name.startswith("rollout-") and path.suffix == ".jsonl":
                            found.add(path)
                    except OSError:
                        pass
        # If multiple rollouts are open, avoid attributing a subagent's totals to the pane.
        if found:
            return next(iter(found)) if len(found) == 1 else None
        if screen is not None and len(clients) == 1:
            from codex_native import resolve_index
            try:
                cwd = Path("/proc", clients[0], "cwd").readlink()
                return resolve_index(root.parent, cwd, screen)
            except OSError:
                pass
        return None

    @staticmethod
    def codex_usage(path, now):
        return CodexUsageReader().read(path, now)


class CodexUsageReader:
    """Incrementally read cumulative counters; retain request deltas for six hours."""
    def __init__(self):
        self.files = OrderedDict()
        self.lock = threading.Lock()

    def read(self, path, now):
        with self.lock:
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(fd, "rb") as handle:
                    info = os.fstat(handle.fileno())
                    if not stat.S_ISREG(info.st_mode):
                        return None
                    identity = (info.st_dev, info.st_ino)
                    state = self.files.get(path)
                    if (state is None or state["identity"] != identity or info.st_size < state["offset"]
                            or info.st_size == state["offset"] and info.st_mtime_ns != state["mtime"]):
                        state = {"identity": identity, "offset": 0, "mtime": 0, "last": None, "events": []}
                    handle.seek(state["offset"])
                    while True:
                        line = handle.readline(RAW_LIMIT + 1)
                        if not line:
                            break
                        if len(line) > RAW_LIMIT:
                            # Refuse incomplete accounting instead of skipping an oversized record.
                            self.files.pop(path, None)
                            return None
                        if not line.endswith(b"\n"):
                            break  # Retry the partial record on the next poll.
                        state["offset"] = handle.tell()
                        for record in json_lines(line):
                            payload = record.get("payload")
                            if (record.get("type") != "event_msg" or not isinstance(payload, dict)
                                    or payload.get("type") != "token_count"):
                                continue
                            usage = payload.get("info")
                            totals = counts(usage.get("total_token_usage"), ("total_tokens", "cached_input_tokens")) if isinstance(usage, dict) else None
                            at = timestamp(record.get("timestamp"))
                            if totals is None or at is None:
                                continue
                            previous = state["last"] or (0, 0)
                            # A native counter reset begins a fresh sequence, not a negative delta.
                            delta = tuple(value - old if value >= old else value for value, old in zip(totals, previous))
                            state["last"] = totals
                            state["events"].append((at, *delta))
                    state["mtime"] = info.st_mtime_ns
            except OSError:
                return None
            state["events"] = [event for event in state["events"] if event[0] > now - TOTAL_WINDOW]
            self.files[path] = state
            self.files.move_to_end(path)
            while len(self.files) > 64:
                self.files.popitem(last=False)
            if state["last"] is None:
                return None
            window = [(total, cached) for at, total, cached in state["events"] if at <= now]
            recent = [total for at, total, _ in state["events"] if now - 60 < at <= now]
            return {"total": sum(total for total, _ in window), "cached": sum(cached for _, cached in window),
                    "perMinute": sum(recent), "source": "Codex rollout"}
