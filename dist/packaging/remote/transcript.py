"""Read visible messages from Mercury's launch-bound audit events."""

from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import gzip
import json
from pathlib import Path
import re
import threading

SOURCE_AGENTS = {"claude-jsonl": "claude-code", "symi-rollout": "symi", "codex-rollout": "codex"}
MESSAGE_KINDS = {"agent-message", "agent-input", "operator-prompt"}
READ_BYTES = 8 * 1024 * 1024
TEXT_BYTES = 64 * 1024


class Transcript:
    def __init__(self, store):
        self.store = Path(store)
        self.lock = threading.Lock()
        self.signature = None
        self.messages = {}

    def recent(self, home, project, launch):
        if not (home and project and launch) or (self.store / "DISABLED").exists():
            return {}
        today = datetime.now(timezone.utc).date()
        files = []
        for day in (today - timedelta(days=1), today):
            path = self.store / "events" / day.strftime("%Y/%m/%Y-%m-%d.ndjson")
            try:
                stat = path.stat()
                files.append((path, stat.st_ino, stat.st_mtime_ns, stat.st_size))
            except OSError:
                continue
        signature = tuple(files)
        with self.lock:
            if signature != self.signature:
                groups = defaultdict(lambda: deque(maxlen=80))
                for path, _, _, size in files:
                    self.collect(path, size, groups)
                self.messages = {key: list(events) for key, events in groups.items()}
                self.signature = signature
            return {agent: self.messages[home, project, launch, agent] for agent in SOURCE_AGENTS.values()
                    if (home, project, launch, agent) in self.messages}

    def collect(self, path, size, groups):
        try:
            with path.open("rb") as handle:
                if size > READ_BYTES:
                    handle.seek(size - READ_BYTES)
                    handle.readline()
                for line in handle.read(READ_BYTES).splitlines():
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(event, dict) or not isinstance(event.get("kind"), str):
                        continue
                    if event["kind"] not in MESSAGE_KINDS:
                        continue
                    source = event.get("source") or {}
                    source_kind = source.get("kind") if isinstance(source, dict) else None
                    role = SOURCE_AGENTS.get(source_kind) if isinstance(source_kind, str) else None
                    binding = (event.get("home"), event.get("project_id"), event.get("launch_id"))
                    if not role or not all(isinstance(value, str) and value for value in binding):
                        continue
                    text = self.visible_text(event.get("content"))
                    if text:
                        direction = "reply" if event["kind"] == "agent-message" else "prompt"
                        groups[(*binding, role)].append({"id": event.get("event_id"), "direction": direction,
                                                        "text": text})
        except OSError:
            pass

    def visible_text(self, content):
        if not isinstance(content, dict) or not isinstance(content.get("inline"), str):
            return ""
        text = content["inline"]
        blob = content.get("blob")
        if isinstance(blob, str) and re.fullmatch(r"sha256:[a-f0-9]{64}", blob):
            digest = blob.removeprefix("sha256:")
            try:
                with gzip.open(self.store / "blobs" / "sha256" / digest[:2] / (digest + ".gz"), "rb") as handle:
                    text = handle.read(TEXT_BYTES + 1)
                    text = text[:TEXT_BYTES].decode(errors="replace") + ("\n[…]" if len(text) > TEXT_BYTES else "")
            except (OSError, EOFError):
                pass
        # Some older Claude collectors store user text blocks as JSON.
        if text.startswith("{"):
            try:
                block = json.loads(text)
            except ValueError:
                return text
            if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
                return block["text"]
        return text
