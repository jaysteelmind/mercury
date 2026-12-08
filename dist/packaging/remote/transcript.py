"""Read visible messages from Mercury's launch-bound audit events."""

from collections import defaultdict, deque
from datetime import date, datetime, timezone
import gzip
import json
from pathlib import Path
import re
import threading

SOURCE_AGENTS = {"claude-jsonl": "claude-code", "symi-rollout": "symi", "codex-rollout": "codex"}
MESSAGE_KINDS = {"agent-message", "agent-input", "operator-prompt"}
TEXT_BYTES = 64 * 1024


class Transcript:
    def __init__(self, store):
        self.store = Path(store)
        self.lock = threading.Lock()
        self.files = {}

    def recent(self, home, project, launch, created):
        if not (home and project and launch) or (self.store / "DISABLED").exists():
            return {}
        try:
            first_day = datetime.fromtimestamp(int(created), timezone.utc).date()
        except (OverflowError, OSError, TypeError, ValueError):
            return {}
        days = {}
        for path in self.store.glob("events/*/*/*.ndjson*"):
            if not path.name.endswith((".ndjson", ".ndjson.gz")):
                continue
            try:
                day = date.fromisoformat(path.name.split(".", 1)[0])
            except ValueError:
                continue
            if day >= first_day and (day not in days or path.suffix == ".ndjson"):
                days[day] = path
        binding = (home, project, launch)
        result = defaultdict(lambda: deque(maxlen=80))
        with self.lock:
            for path in sorted(days.values(), key=lambda path: path.name):
                for role, events in self.read_file(path, binding).items():
                    result[role].extend(events)
        return {role: list(events) for role, events in result.items()}

    def read_file(self, path, binding):
        key = (path, binding)
        archive = path.suffix == ".gz"
        try:
            stat = path.stat()
            signature = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
            previous, offset, groups = self.files.get(key, (None, 0, None))
            if signature == previous:
                return groups
            if archive or previous is None or previous[0] != stat.st_ino or stat.st_size <= previous[2]:
                groups = defaultdict(lambda: deque(maxlen=80))
                offset = 0
            else:
                groups = defaultdict(lambda: deque(maxlen=80), {role: events.copy() for role, events in groups.items()})
            opener = gzip.open if archive else open
            with opener(path, "rb") as handle:
                if offset:
                    handle.seek(offset)
                for line in handle:
                    if not line.endswith(b"\n"):
                        break
                    offset += len(line)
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
                    if not role or binding != (event.get("home"), event.get("project_id"), event.get("launch_id")):
                        continue
                    text = self.visible_text(event.get("content"))
                    if text:
                        direction = "reply" if event["kind"] == "agent-message" else "prompt"
                        groups[role].append({"id": event.get("event_id"), "direction": direction, "text": text})
            self.files[key] = (signature, offset, groups)
            return groups
        except (OSError, EOFError):
            return self.files.get(key, (None, 0, {}))[2]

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
