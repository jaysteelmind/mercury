"""Read numeric usage from launch-bound audit captures and the active Codex rollout."""

from collections import defaultdict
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


class Usage:
    def __init__(self, audit_store):
        self.store = Path(audit_store)
        self.codex_cache = {}
        self.audit_cache = {}
        self.audit_lock = threading.Lock()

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
            at = timestamp(record.get("timestamp"))
            if role == "symi" and type(record.get("time")) is int and 0 <= record["time"] < 2**53:
                at = record["time"] / 1000
            if at is None:
                continue
            if role == "claude-code" and record.get("type") == "assistant":
                message = record.get("message")
                if not isinstance(message, dict):
                    continue
                usage = counts(message.get("usage"), ("input_tokens", "output_tokens", "cache_read_input_tokens",
                                                       "cache_creation_input_tokens"))
                request = message.get("id") or record.get("requestId")
            elif role == "symi" and record.get("type") == "assistant/message":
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

    def audited(self, role, digests, launch, created):
        if not digests or role not in ("claude-code", "symi"):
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
                    prior = requests.get(key)
                    if not prior or total >= prior[1]:
                        # Claude can log multiple content blocks from the same request.
                        requests[key] = (min(at, prior[0]) if prior else at, total, cached)
                seen.add(digest)
            if not requests:
                return None
            now = time.time()
            recent = [(total, cached) for at, total, cached in requests.values() if now - 60 < at <= now]
            return {"total": sum(total for _, total, _ in requests.values()),
                    "cached": sum(cached for _, _, cached in requests.values()),
                    "perMinute": sum(total for total, _ in recent),
                    "cachedPerMinute": sum(cached for _, cached in recent),
                    "source": "Audit"}

    def codex(self, launch, pane, pane_pid, screen=None):
        now = time.time()
        key = (launch, pane)
        previous = self.codex_cache.get(key)
        if previous is not None and now - previous[0] < 4:
            return previous[1]
        path = self.codex_rollout(pane_pid, screen)
        usage = self.codex_usage(path, now) if path else None
        if len(self.codex_cache) >= 64:
            self.codex_cache.clear()
        self.codex_cache[key] = (now, usage)
        return usage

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
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as handle:
                if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                    return None
                size = handle.seek(0, 2)
                clipped = size > CODEX_TAIL
                handle.seek(max(0, size - CODEX_TAIL))
                if clipped:
                    handle.readline(CODEX_TAIL)
                data = handle.read(CODEX_TAIL)
        except OSError:
            return None
        last = None
        baseline = 0 if not clipped else None
        for record in json_lines(data[:data.rfind(b"\n") + 1]):
            payload = record.get("payload")
            if record.get("type") != "event_msg" or not isinstance(payload, dict) or payload.get("type") != "token_count":
                continue
            info = payload.get("info")
            if not isinstance(info, dict):
                continue
            tokens = info.get("total_token_usage")
            totals = counts(tokens, ("total_tokens", "cached_input_tokens"))
            if totals is None:
                continue
            at = timestamp(record.get("timestamp"))
            if at is not None and at <= now - 60:
                baseline = totals[0]
            last = totals
        if last is None:
            return None
        total, cached = last
        return {"total": total, "cached": cached, "perMinute": max(0, total - baseline) if baseline is not None else None,
                "source": "Codex rollout"}
