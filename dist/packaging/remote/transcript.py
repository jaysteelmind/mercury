"""Read visible messages from Mercury's launch-bound audit events."""

from collections import Counter, OrderedDict, defaultdict, deque
from datetime import date, datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import threading
import uuid

from usage import json_lines, timestamp

SOURCE_AGENTS = {"claude-jsonl": "claude-code", "symi-rollout": "symi", "codex-rollout": "codex"}
PEER_AGENTS = frozenset(SOURCE_AGENTS.values())
MESSAGE_KINDS = {"agent-message", "agent-input", "operator-prompt"}
TEXT_BYTES = 64 * 1024
RECENT_MESSAGES = 80
RECENT_PEER_MESSAGES = 24
PEER_DISPATCH_SECONDS = 10
CLAUDE_TAIL_BYTES = 4 * 1024 * 1024
SWITCH_TAIL_BYTES = 4 * 1024 * 1024
# tmux SGR color changes, never arbitrary control strings.
SGR = re.compile(r"\x1b\[[0-9;]*m")
# Claude's dim, collapsed command count. Never skip arbitrary command output.
COMMAND_COUNT = re.compile(r"Ran [0-9]+ shell commands?")
CURRENT_QUESTION = "claude-current-question"
QUESTION_HINT = "Waiting for your answer — switch to Terminal to select or submit."


def question_fields(inputs):
    """Extract only public questions and option labels from AskUserQuestion."""
    questions = inputs.get("questions") if isinstance(inputs, dict) else None
    if not isinstance(questions, list):
        return {}
    fields = {}
    for item in questions:
        if not isinstance(item, dict) or not isinstance(item.get("question"), str) or not item["question"].strip():
            continue
        options = item.get("options")
        labels = []
        if isinstance(options, list):
            for option in options:
                if isinstance(option, dict) and isinstance(option.get("label"), str) and option["label"].strip():
                    labels.append(option["label"].strip())
        fields[item["question"]] = labels
    return fields


def question_text(fields):
    return "\n\n".join("\n".join([title.strip(), *("- " + label for label in labels)])
                       for title, labels in fields.items())


def question_answers(record, tool_id, fields):
    """Recover free text for the matching chooser. A default selection is not a typed message."""
    results = record.get("toolUseResult")
    answers = results.get("answers") if isinstance(results, dict) else None
    if not isinstance(answers, dict):
        return []
    blocks = record["message"]["content"]
    if not any(isinstance(b, dict) and b.get("type") == "tool_result" and not b.get("is_error")
               and b.get("tool_use_id") == tool_id for b in blocks):
        return []
    texts = []
    for title, labels in fields.items():
        answer = answers.get(title)
        if isinstance(answer, str) and answer.strip() and answer.strip() not in labels:
            texts.append(answer)
    return texts


def recent_messages(messages):
    order = lambda message: message.get("at") or 0
    chats = deque(maxlen=RECENT_MESSAGES)
    peers = deque(maxlen=RECENT_PEER_MESSAGES)
    for message in sorted(messages, key=order):
        (peers if message["direction"] == "peer" else chats).append(message)
    return sorted([*chats, *peers], key=order)


def _collector_utf8(text):
    """Some collectors decoded UTF-8 as Latin-1. Only use this for comparison."""
    if text.isascii():
        return text
    try:
        return text.encode("latin-1").decode("utf-8")
    except UnicodeError:
        return text


def _prompt_key(text):
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


def _echo_keys(message):
    """Yield (text, wrapped) comparison keys, preferring literal transcript text."""
    text = _prompt_key(message["text"])
    wrapped = False
    yield text, wrapped
    if not message.get("operator"):
        return
    # Claude encloses a whole paste in two marker lines with the same hex ID.
    opening, _, rest = text.partition("\n")
    marker = re.fullmatch(r'<pasted_content id="([0-9a-f]{4})">', opening)
    if marker:
        body, newline, closing = rest.rpartition("\n")
        if newline and closing == f'</pasted_content id="{marker[1]}">':
            text = body.strip()
            wrapped = True
            yield text, wrapped
    repaired = _collector_utf8(text)
    if repaired != text:
        yield repaired, wrapped


def _next_block(lines: list[str], start: int) -> int:
    """Skip only whitespace and Claude's collapsed shell counts."""
    for index in range(start, len(lines)):
        line = lines[index]
        if not line.strip():
            continue
        if "\x1b[38;5;248mRan " in line and COMMAND_COUNT.fullmatch(SGR.sub("", line).strip()):
            continue
        return index
    return len(lines)


def _visible_answer(lines: list[str], start: int) -> str:
    """Read a completed white reply without the dim summary label."""
    if start >= len(lines) or not lines[start].startswith(("\x1b[38;5;231m\x1b[49m● ", "\x1b[38;5;231m● ")):
        return ""
    parts = []
    for index in range(start, len(lines)):
        row = lines[index]
        if not row.strip():
            # A clipped continuation line can end at the bottom of the pane.
            return " ".join(parts) if not row or index + 1 < len(lines) else ""
        if parts and not row.startswith("  "):
            break
        # A dim suffix is the terminal's expand hint.
        part = SGR.sub("", row.partition("\x1b[38;5;248m")[0]).strip()
        if not part or "\x1b" in part:
            break
        parts.append(part if parts else part.removeprefix("● "))
    return ""


def _prompt_block(frame: list[str], index: int) -> tuple[str, int]:
    """Join highlighted prompt rows until Claude clears the background."""
    parts = [SGR.sub("", frame[index]).strip().removeprefix("❯ ")]
    end = index + 1
    for pos in range(end, len(frame)):
        row = frame[pos]
        if not row.startswith("  ") or "\x1b[49m" in row or "\x1b[38;5;248m" in row:
            break
        parts.append(SGR.sub("", row))
        end += 1
    return " ".join(" ".join(parts).split()), _next_block(frame, end)


def _leading_summary(frame: list[str], messages: list[dict], prompt_id: str) -> str:
    """When the prompt scrolled off, require the next complete, unique public
    reply to be the first recorded answer to the latest operator prompt."""
    if not frame or not (text := _visible_answer(frame, 0)):
        return ""
    end = next((i for i, line in enumerate(frame) if not line.strip()), len(frame))
    if not " ".join(SGR.sub("", frame[end - 1]).split()).endswith("· summary"):
        return ""
    following = _visible_answer(frame, _next_block(frame, end))
    if not following:
        return ""
    turns = [row for row in messages if row["direction"] != "peer"]
    matches = [i for i, row in enumerate(turns) if row["direction"] == "reply"
               and " ".join(row["text"].split()) == following]
    if len(matches) == 1 and matches[0] > 0 and turns[matches[0] - 1].get("id") == prompt_id:
        return text
    return ""


def _matches_prompt(shown: str, prompt: str) -> bool:
    # Claude truncates queued prompts at the right edge. Require 32 visible
    # characters before accepting a prefix in place of a full match.
    return shown == prompt or (shown.endswith("…") and len(shown) >= 33 and prompt.startswith(shown[:-1]))


class Transcript:
    def __init__(self, store):
        self.store = Path(store)
        self.lock = threading.Lock()
        self.files = {}
        self.prompt_lock = threading.Lock()
        self.prompts = OrderedDict()
        self.visible_answers = OrderedDict()

    def remember_prompt(self, session, pane, text, sent_at):
        key = (session, pane)
        prompt = {"id": "remote-" + uuid.uuid4().hex, "direction": "prompt", "operator": True,
                  "text": text, "at": sent_at}
        with self.prompt_lock:
            self.prompts.setdefault(key, deque(maxlen=RECENT_MESSAGES)).append(prompt)
            self.prompts.move_to_end(key)
            if len(self.prompts) > 64:
                self.prompts.popitem(last=False)

    def with_sent_prompts(self, messages, session, pane):
        with self.prompt_lock:
            sent = list(self.prompts.get((session, pane), ()))
        if not sent:
            return messages

        available = {prompt["id"]: prompt for prompt in sent}
        by_text = defaultdict(list)
        for prompt in sent:
            text = _prompt_key(prompt["text"])
            by_text[text, False].append(prompt)
            by_text[text, True].append(prompt)
            # Claude records each tab as four spaces regardless of column.
            # Only a complete paste envelope may use this extra comparison key.
            if "\t" in text:
                by_text[text.replace("\t", "    "), True].append(prompt)
        merged = []
        for message in messages:
            at = message.get("at")
            if message["direction"] == "prompt" and at is not None:
                for key in _echo_keys(message):
                    candidates = (prompt for prompt in by_text.get(key, ())
                                  if prompt["id"] in available and prompt["at"] <= at + 3
                                  and prompt["at"] >= message.get("askedAt", at - 120))
                    match = min(candidates, key=lambda prompt: abs(at - prompt["at"]), default=None)
                    if match:
                        message = available.pop(match["id"])
                        break
            merged.append(message)
        merged.extend(available.values())
        return recent_messages(merged)

    def screen_answers(self, messages, pane, scope):
        """Remember only rendered excerpts tied to operator turns in this launch and audit interval."""
        prompts = [(row["id"], " ".join(row["text"].split())) for row in reversed(messages)
                   if row["direction"] == "prompt" and row.get("operator")
                   and isinstance(row.get("id"), str) and (row.get("at") or 0) >= scope[2]]
        if not prompts:
            return {}
        # Only the rendered viewport can supply a missing reply. Never inspect
        # reasoning blocks, scrape tool rows or turn screen text into alerts.
        frame = pane["screen"].splitlines()[-pane["height"]:]
        found = {}
        markers = [i for i, line in enumerate(frame) if "\x1b[48;5;236m❯ " in line]
        if not markers:
            excerpt = _leading_summary(frame, messages, prompts[0][0])
            if excerpt and len(excerpt.encode("utf-8")) <= TEXT_BYTES:
                found[scope, prompts[0][0]] = excerpt
        # Consume matches newest first, once each, even for identical questions.
        for index in reversed(markers):
            shown, start = _prompt_block(frame, index)
            match = next((i for i, (_, text) in enumerate(prompts) if _matches_prompt(shown, text)), None)
            if match is not None:
                mid, _ = prompts[match]
                prompts = prompts[match + 1:]
                excerpt = _visible_answer(frame, start)
                if excerpt and len(excerpt.encode("utf-8")) <= TEXT_BYTES:
                    found[scope, mid] = excerpt
        with self.prompt_lock:
            self.visible_answers.update(found)
            while len(self.visible_answers) > RECENT_MESSAGES:
                self.visible_answers.popitem(last=False)
            return {mid: text for (key, mid), text in self.visible_answers.items() if key == scope}

    def conversation_view(self, messages, pane, session, since):
        """Filter after audit/native deduplication, leaving signals and asset discovery intact.

        At most 80 prompt comparisons per visible row and one reverse pass over
        the bounded transcript. Memory is linear in the frame and recent text.
        Keep at most 80 prompt-bound excerpts across panes, scoped by launch and
        audit boundary. A matching public transcript always replaces its excerpt.
        """
        answers = {}
        if since is not None and pane["role"] == "claude-code":
            answers = self.screen_answers(messages, pane, (session, pane["id"], since))
        # Walk backward so each prompt sees just the replies in its own turn.
        result = []
        replies = []
        for row in reversed(messages):
            text = row["text"]
            if answers and row["direction"] == "reply":
                replies.append(" ".join(text.split()))
            if row["direction"] == "prompt":
                excerpt = answers.get(row.get("id"))
                if excerpt and not any(reply.startswith(excerpt) for reply in replies):
                    result.append({"id": "terminal-" + row["id"], "direction": "reply", "text": excerpt, "at": None})
                replies.clear()
            if row.get("progress") and not (text.startswith("[[MERCURY:") or "?" in text or "？" in text):
                continue
            result.append(row)
        return result[::-1]

    def native_since(self, created):
        """Use the recorded enable boundary, skipping any interval with audit disabled."""
        if os.environ.get("MERCURY_AUDIT") == "0" or any(
            os.path.lexists(self.store / name) for name in ("DISABLED", "ENABLING")
        ):
            return None
        history = self.store / "switches.ndjson"
        if not os.path.lexists(history):
            return int(created)
        try:
            with os.fdopen(os.open(history, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as handle:
                info = os.fstat(handle.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
                    return None
                end = handle.seek(0, os.SEEK_END)
                offset = max(0, end - SWITCH_TAIL_BYTES)
                handle.seek(offset)
                if offset:
                    handle.readline(SWITCH_TAIL_BYTES)
                data = handle.read(SWITCH_TAIL_BYTES)
                if not data.endswith(b"\n"):
                    return None
                line = data.splitlines()[-1]
            entry = json.loads(line)
            if entry.get("action") != "enable" or entry.get("boundary") != "after-enable":
                return None
            enabled = timestamp(entry.get("ts"))
            boundary = self.store / "enable-boundaries" / (hashlib.sha256(line).hexdigest() + ".json")
            info = boundary.lstat()
            if enabled is None or not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
                return None
            return max(int(created), enabled, info.st_mtime)
        except (OSError, ValueError, IndexError, AttributeError):
            return None

    @staticmethod
    def claude_messages(reader, native_id, since, wake_digests):
        size = reader.seek(0, os.SEEK_END)
        offset = max(0, size - CLAUDE_TAIL_BYTES)
        reader.seek(offset)
        data = reader.read(CLAUDE_TAIL_BYTES)
        if offset:
            data = data.partition(b"\n")[2]
        if not data.endswith(b"\n"):
            data = data.rpartition(b"\n")[0]
        messages = OrderedDict()
        pending = None
        operator_turn = False
        for record in json_lines(data):
            if (record.get("sessionId") != native_id or record.get("isSidechain") or record.get("isMeta")
                    or record.get("isApiErrorMessage")):
                continue
            at = timestamp(record.get("timestamp"))
            message = record.get("message")
            record_id = record.get("uuid")
            if at is None or at < since or not isinstance(record_id, str):
                continue
            attachment = record.get("attachment")
            if (record.get("type") == "attachment" and isinstance(attachment, dict)
                    and attachment.get("type") == "queued_command" and attachment.get("humanTurn") is True
                    and attachment.get("commandMode") == "prompt" and attachment.get("origin") == {"kind": "human"}
                    and isinstance(attachment.get("prompt"), str)):
                # Claude stores human corrections sent during a tool run as attachments.
                # Read the original prompt, never its rendered system-reminder wrapper.
                record = {**record, "type": "user", "origin": {"kind": "human"}, "promptSource": "typed"}
                message = {"content": attachment["prompt"]}
            if not isinstance(message, dict):
                continue
            content = message.get("content")
            direction = "reply"
            asked_at = None
            if record.get("type") == "assistant" and message.get("model") != "<synthetic>" and isinstance(content, list):
                pending = None
                blocks = []
                for index, block in enumerate(content):
                    text = None
                    if isinstance(block, dict) and block.get("type") == "text":
                        text = block.get("text")
                    elif (isinstance(block, dict) and block.get("type") == "tool_use"
                          and block.get("name") == "AskUserQuestion" and isinstance(block.get("id"), str)
                          and block["id"]):
                        fields = question_fields(block.get("input"))
                        if fields:
                            text = question_text(fields)
                            pending = (block["id"], fields, f"claude-{record_id}-{index}", at)
                    blocks.append(text)
            elif record.get("type") == "user" and pending and isinstance(content, list):
                tool_id, fields, _, asked_at = pending
                pending = None
                direction = "prompt"
                blocks = question_answers(record, tool_id, fields) if wake_digests is not None else []
            elif (record.get("type") == "user" and isinstance(content, str) and wake_digests is not None
                  and record.get("promptSource") in ("typed", "suggestion_accepted")
                  and isinstance(record.get("origin"), dict) and record["origin"].get("kind") == "human"
                  and not content.startswith(("Mercury wake: read ", "You are claude-code in the Mercury collaboration."))
                  and hashlib.sha256(content.encode("utf-8", "replace")).hexdigest().encode() not in wake_digests):
                direction = "prompt"
                pending = None
                blocks = [content]
            else:
                continue
            first_visible = True
            if direction == "prompt" and blocks:
                operator_turn = True
            for index, text in enumerate(blocks):
                if not isinstance(text, str) or not text.strip():
                    continue
                key = f"claude-{record_id}-{index}"
                encoded = text.encode("utf-8", "replace")
                if len(encoded) > TEXT_BYTES:
                    text = encoded[:TEXT_BYTES].decode(errors="replace") + "\n[…]"
                messages[key] = {"id": key, "direction": direction, "operator": direction == "prompt", "text": text, "at": at}
                # Claude may start another tool immediately after addressing
                # the operator. Keep text explicitly attributed to the main thread.
                if (direction == "reply" and not operator_turn and record.get("isSidechain") is not False
                        and content[index].get("type") == "text"
                        and message.get("stop_reason") == "tool_use"):
                    messages[key]["progress"] = True
                if direction == "reply" and (not first_visible or content[index].get("type") != "text"):
                    messages[key]["embedded"] = True
                first_visible = False
                if asked_at is not None:
                    messages[key]["askedAt"] = asked_at
            if message.get("stop_reason") == "end_turn":
                operator_turn = False
        if pending:
            messages[pending[2]]["id"] = CURRENT_QUESTION
        return list(messages.values())[-RECENT_MESSAGES:]

    @staticmethod
    def claude_question(screen):
        """Expose only the visible question chooser, which may not be logged until answered."""
        lines = screen.splitlines()
        start = next((i for i, line in enumerate(lines) if re.match(r"^\s*Ask\s*·\s*\S", line)), None)
        end = next((i for i, line in enumerate(lines) if "esc to cancel" in line.lower()
                    and any(label in line.lower() for label in ("enter to confirm", "enter to select", "enter to submit"))), None)
        if start is None or end is None or end <= start:
            return None
        body = "\n".join(line.strip().removeprefix("│").strip() for line in lines[start:end]).strip()
        if len(body) > TEXT_BYTES:
            return None
        # The first-observed timestamp would be misleading: the chooser doesn't expose one.
        return {"id": CURRENT_QUESTION, "direction": "reply", "at": None,
                "text": QUESTION_HINT + "\n\n" + body}

    @staticmethod
    def with_native_messages(messages, native):
        if not native:
            return messages
        duplicates = Counter((message["direction"], message["at"], message["text"]) for message in native)
        merged = []
        for message in messages:
            key = (message["direction"], message.get("at"), message["text"])
            if message["direction"] == "prompt" and not duplicates[key]:
                key = (message["direction"], message.get("at"), _collector_utf8(message["text"]))
            if duplicates[key]:
                duplicates[key] -= 1
            else:
                merged.append(message)
        merged.extend(native)
        return recent_messages(merged)

    @staticmethod
    def peer_message(sender, recipient, text, at):
        if (not isinstance(sender, str) or not isinstance(recipient, str) or sender not in PEER_AGENTS
                or recipient not in PEER_AGENTS or sender == recipient or not text or at is None):
            return None
        key = json.dumps([sender, recipient, at, text])
        return {"id": "peer-" + hashlib.sha256(key.encode()).hexdigest(), "direction": "peer",
                "from": sender, "to": recipient, "text": text, "at": at}

    @classmethod
    def handoff_message(cls, document, since):
        fields = dict(re.findall(r"^(from|to|updated|task|next|blocked_reason):[ \t]*([^\r\n]*)", document, re.M))
        at = timestamp(fields.get("updated"))
        if at is None or at < since:
            return None
        lines = (fields.get(name, "").strip() for name in ("task", "next", "blocked_reason"))
        text = "\n".join(dict.fromkeys(line for line in lines if line))
        return cls.peer_message(fields.get("from"), fields.get("to"), text, at)

    @staticmethod
    def add_recent_messages(messages, extra):
        unique = {message["id"]: message for message in [*messages, *extra] if message.get("id")}
        remaining = [message for message in messages if not message.get("id")]
        return recent_messages([*remaining, *unique.values()])

    def audit_peer_message(self, event, source, launch, since):
        labels = event.get("labels")
        if not isinstance(labels, dict):
            return None
        if event["kind"] == "baton" and source == "collab-snapshot" and labels.get("path") == "HANDOFF.md":
            if not event.get("launch_id") or event["launch_id"] == launch:
                return self.handoff_message(self.visible_text(event.get("content")), since)
        if event["kind"] == "mercury-wake" and source == "mercury-journal" and event.get("launch_id") == launch:
            label = labels.get("label")
            outcome = labels.get("outcome")
            if (not isinstance(label, str) or not label.startswith("peer update from ")
                    or not (outcome == "inbox-written" or outcome == "delivered" and not labels.get("path"))):
                return None
            sender = label.removeprefix("peer update from ")
            prefix = f"Mercury peer update from {sender} log: "
            prompt = self.visible_text(event.get("content"))
            if prompt.startswith(prefix):
                text, separator, _ = prompt[len(prefix):].rpartition(" Read ")
                if separator:
                    at = timestamp(event.get("ts")) or timestamp(event.get("ingested"))
                    if at is not None and at >= since:
                        return self.peer_message(sender, labels.get("wake_target"), text.strip(), at)
        return None

    def _collect_peer_record(self, event, source, binding, groups):
        """Keep only dated handoff lines and exact launch-bound suppression receipts."""
        launch, since = binding
        labels = event.get("labels")
        if not isinstance(labels, dict) or event.get("launch_id") not in (None, launch):
            return
        if source == "collab-snapshot" and event["kind"] == "handoff":
            line = self.visible_text(event.get("content"))
            stamp, _, rest = line.partition(" ")
            author, _, text = rest.partition(": ")
            at = timestamp(stamp)
            if (author in PEER_AGENTS and labels.get("path") == f"log/handoff.{author}.md"
                    and at is not None and at >= since and text.strip()
                    and not text.lstrip().startswith("PRESENCE ") and "\n" not in text.strip()):
                groups["notes"].append((author, at, text.strip()))
        elif (source == "mercury-journal" and event["kind"] == "mercury-dispatch"
              and event.get("launch_id") == launch and labels.get("outcome") == "assignment-suppressed"):
            # The dispatch journal has a fixed route and transport but no note ID.
            route = re.fullmatch(r"assignment-suppressed agent=([a-z-]+) label=peer update from ([a-z-]+) transport=peer",
                                 self.visible_text(event.get("content")))
            at = timestamp(event.get("ts"))
            if route and at is not None and at >= since:
                recipient, author = route.groups()
                if author in PEER_AGENTS and recipient in PEER_AGENTS and author != recipient:
                    groups["suppressed"].append((author, at, recipient))

    @classmethod
    def _suppressed_notes(cls, result):
        """Join across audit days and ingestion order, rejecting ambiguous pairings.

        Each deque holds at most 80 records. Scan at most 80 x 80 pairs and count
        matches on both sides. Timestamps are UTC seconds, allowing one short poll delay.
        """
        notes = set(result.get("notes", ()))
        receipts = set(result.get("suppressed", ()))
        pairs = [(note, receipt) for note in notes for receipt in receipts
                 if note[0] == receipt[0] and 0 <= receipt[1] - note[1] <= PEER_DISPATCH_SECONDS]
        note_counts = Counter(note for note, _ in pairs)
        receipt_counts = Counter(receipt for _, receipt in pairs)
        for note, receipt in sorted(pairs):
            if note_counts[note] != 1 or receipt_counts[receipt] != 1:
                continue
            author, at, text = note
            recipient = receipt[2]
            # Existing clients render the body and route without a delivery field.
            peer = cls.peer_message(author, recipient, "**Peer note · Automatic delivery suppressed**\n\n" + text, at)
            peer["delivery"] = "suppressed"
            yield peer

    def recent(self, home, project, launch, created):
        if not (home and project and launch) or (self.store / "DISABLED").exists():
            return {}, {}
        try:
            since = int(created)
            first_day = datetime.fromtimestamp(since, timezone.utc).date()
        except (OverflowError, OSError, TypeError, ValueError):
            return {}, {}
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
        result = defaultdict(lambda: deque(maxlen=RECENT_MESSAGES))
        usage = defaultdict(dict)
        with self.lock:
            for path in sorted(days.values(), key=lambda path: path.name):
                groups, digests = self.read_file(path, binding, since)
                for role, events in groups.items():
                    result[role].extend(events)
                for role, refs in digests.items():
                    usage[role].update(refs)
        suppressed = list(self._suppressed_notes(result))
        conversations = {}
        for role in PEER_AGENTS:
            peers = list(result.get("peer:" + role, ()))
            peers.extend(peer for peer in suppressed if role in (peer["from"], peer["to"]))
            messages = self.add_recent_messages(result.get(role, ()), peers)
            if messages:
                conversations[role] = messages
        return conversations, usage

    def read_file(self, path, binding, since):
        key = (path, binding)
        archive = path.suffix == ".gz"
        try:
            stat = path.stat()
            signature = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
            previous, offset, groups, digests = self.files.get(key, (None, 0, None, None))
            if signature == previous:
                return groups, digests
            if archive or previous is None or previous[0] != stat.st_ino or stat.st_size <= previous[2]:
                groups = defaultdict(lambda: deque(maxlen=RECENT_MESSAGES))
                digests = defaultdict(dict)
                offset = 0
            else:
                groups = defaultdict(lambda: deque(maxlen=RECENT_MESSAGES),
                                     {role: events.copy() for role, events in groups.items()})
                digests = defaultdict(dict, {role: refs.copy() for role, refs in digests.items()})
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
                    source = event.get("source") or {}
                    source_kind = source.get("kind") if isinstance(source, dict) else None
                    role = SOURCE_AGENTS.get(source_kind) if isinstance(source_kind, str) else None
                    if binding[:2] != (event.get("home"), event.get("project_id")):
                        continue
                    if not role:
                        if event["kind"] in ("handoff", "mercury-dispatch"):
                            self._collect_peer_record(event, source_kind, (binding[2], since), groups)
                            continue
                        peer = self.audit_peer_message(event, source_kind, binding[2], since)
                        if peer:
                            groups["peer:" + peer["from"]].append(peer)
                            groups["peer:" + peer["to"]].append(peer)
                        continue
                    if binding[2] != event.get("launch_id"):
                        continue
                    digest = source.get("digest")
                    if isinstance(digest, str) and digest.startswith("sha256:"):
                        digests[role][digest[7:]] = None
                    kind = event["kind"]
                    # Claude's collector marks skills and internal tool instructions
                    # as agent-input. Human turns have explicit operator provenance.
                    if role == "claude-code" and kind == "agent-input":
                        continue
                    if (role == "claude-code" and kind == "tool-call" and isinstance(event.get("labels"), dict)
                            and event["labels"].get("tool") == "AskUserQuestion"):
                        try:
                            fields = question_fields(json.loads(self.visible_text(event.get("content"))))
                            text = question_text(fields)
                        except ValueError:
                            continue
                        kind = "agent-message"
                    elif kind in MESSAGE_KINDS:
                        text = self.visible_text(event.get("content"))
                    else:
                        continue
                    if text:
                        direction = "reply" if kind == "agent-message" else "prompt"
                        groups[role].append({"id": event.get("event_id"), "direction": direction, "text": text,
                                             **({"embedded": True} if event["kind"] == "tool-call" else {}),
                                             "operator": kind == "operator-prompt",
                                             "at": timestamp(event.get("ts")) or timestamp(event.get("ingested"))})
            self.files[key] = (signature, offset, groups, digests)
            return groups, digests
        except (OSError, EOFError):
            return self.files.get(key, (None, 0, {}, {}))[2:]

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
