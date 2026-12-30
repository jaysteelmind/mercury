"""Read public Codex messages and resolve shared-server TUI rollouts, read-only."""

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import time

from usage import CODEX_TAIL, json_lines, timestamp


def _reader(database):
    # A sqlite3 context manager ends a transaction but leaves the connection open.
    return closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=.2))


def shared_server_client(pid):
    """A paused TUI cannot suspend work owned by the shared Codex daemon."""
    try:
        fields = Path('/proc', str(pid), 'stat').read_text().rsplit(')', 1)[1].split()
        started = time.time() - time.clock_gettime(time.CLOCK_BOOTTIME) + int(fields[19]) / os.sysconf('SC_CLK_TCK')
        database = Path.home() / '.codex/logs_2.sqlite'
        if not stat.S_ISREG(database.lstat().st_mode) or database.stat().st_uid != os.getuid():
            return False
        with _reader(database) as db:
            return db.execute('SELECT 1 FROM logs WHERE thread_id IS NULL AND process_uuid GLOB ? '
                              'AND ts>=? AND target=? AND feedback_log_body LIKE ? LIMIT 1',
                              (f'pid:{pid}:*', int(started), 'codex_tui::app::startup',
                               'connected app-server platform %')).fetchone() is not None
    except (OSError, ValueError, IndexError, sqlite3.Error):
        return False


def public_messages(path, since=0):
    """Never expose reasoning, tool calls, tool results, or instruction messages."""
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as reader:
            if not stat.S_ISREG(os.fstat(reader.fileno()).st_mode):
                return []
            size = reader.seek(0, 2)
            offset = max(0, size - CODEX_TAIL)
            reader.seek(offset)
            data = reader.read(CODEX_TAIL)
            if offset:
                data = data.partition(b'\n')[2]
            data = data[:data.rfind(b'\n') + 1]
    except OSError:
        return []
    messages = {}
    for record in json_lines(data):
        payload = record.get('payload')
        at = timestamp(record.get('timestamp'))
        if (record.get('type') != 'response_item' or not isinstance(payload, dict)
                or payload.get('type') != 'message' or payload.get('role') != 'assistant'
                or payload.get('phase') not in (None, 'commentary', 'final_answer')
                or payload.get('channel') not in (None, 'commentary', 'final')
                or at is None or at < since or not isinstance(payload.get('content'), list)):
            continue
        texts = [block['text'] for block in payload['content'] if isinstance(block, dict)
                 and block.get('type') == 'output_text' and isinstance(block.get('text'), str)]
        text = '\n'.join(texts).strip()
        if not text:
            continue
        identity = payload.get('id') or hashlib.sha256(json.dumps([at, text]).encode()).hexdigest()
        key = 'codex-' + str(identity)
        encoded = text.encode('utf-8')
        visible = encoded[:65536].decode(errors='replace') + ('\n[…]' if len(encoded) > 65536 else '')
        messages[key] = {'id': key, 'direction': 'reply', 'text': visible, 'at': at}
        if payload.get('phase') == 'commentary' or payload.get('channel') == 'commentary':
            messages[key]['progress'] = True
    return list(messages.values())[-80:]


def normalized(text):
    # Codex renders unordered list markers as bullets. Match only a line's
    # first marker followed by horizontal space, preserving inline hyphens.
    text = re.sub(r"(?m)^[ \t]*[-+*][ \t]+", "•", text)
    # tmux wraps words, and the TUI removes Markdown emphasis delimiters.
    return re.sub(r'\s+', '', text.translate(str.maketrans('', '', '`*_')))


def _visible_reply(text: str, visible: str) -> bool:
    """Match complete replies or long exact excerpts when the TUI clips or formats them.

    For each of at most 80 replies per candidate, sample 160 characters every 80.
    A continuous match of 239 normalized characters always contains a sample.
    Linear in reply length for a fixed pane size, with no fuzzy matching.
    """
    reply = normalized(text)
    if len(reply) < 80:
        return False
    if len(reply) <= 160:
        return reply in visible
    return reply[-160:] in visible or any(
        reply[start:start + 160] in visible for start in range(0, len(reply) - 160, 80)
    )


def resolve_index(home, cwd, screen):
    """Require unique public reply evidence in this pane, never cwd alone.

    Shared app-server clients hold no rollout descriptor. Use the native index
    only to find candidates; validate identity and visible content independently.
    Forks with the same visible history intentionally remain ambiguous.
    """
    if not screen or not cwd:
        return None
    index = home / 'state_5.sqlite'
    try:
        if not stat.S_ISREG(index.lstat().st_mode) or index.stat().st_uid != os.getuid():
            return None
        with _reader(index) as db:
            # A running project may be moved while the old path remains a symlink.
            # Resolve directory identity before filtering; never fall back to newest.
            directories = db.execute('SELECT DISTINCT cwd FROM threads WHERE archived=0 LIMIT 1025').fetchall()
            if len(directories) > 1024:
                return None
            aliases = [value for (value,) in directories if isinstance(value, str) and Path(value).is_absolute()
                       and Path(value).resolve() == Path(cwd).resolve()]
            if not aliases:
                return None
            slots = ','.join('?' for _ in aliases)
            rows = db.execute(f'SELECT id, rollout_path FROM threads WHERE cwd IN ({slots}) AND archived=0 LIMIT 33',
                              aliases).fetchall()
        if len(rows) > 32:
            return None
        visible = normalized(screen)
        matches = set()
        for native_id, filename in rows:
            path = Path(filename)
            if (not path.is_absolute() or not path.resolve().is_relative_to((home / 'sessions').resolve())
                    or path.is_symlink() or not path.name.startswith('rollout-') or path.suffix != '.jsonl'):
                continue
            try:
                with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as reader:
                    info = os.fstat(reader.fileno())
                    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
                        continue
                    meta = json.loads(reader.readline(1024 * 1024))
                payload = meta.get('payload', {})
                if (meta.get('type') != 'session_meta' or payload.get('id') != native_id
                        or payload.get('cwd') not in aliases):
                    continue
            except (OSError, ValueError, AttributeError):
                continue
            for message in reversed(public_messages(path)):
                if _visible_reply(message['text'], visible):
                    matches.add(path)
                    if len(matches) > 1:
                        return None
                    break
        return next(iter(matches)) if len(matches) == 1 else None
    except (OSError, ValueError, sqlite3.Error):
        return None
