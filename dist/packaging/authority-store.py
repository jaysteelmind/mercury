#!/usr/bin/env python3
"""External, non-authoritative storage preparation. This format can never grant work.

The four source observations are not an atomic or complete project snapshot.
Allocation is an observed file allocation, not a funded native service envelope.
A cold inspector cannot certify sync success, custody, or unused arena contents.
Use the packaged shell entry or python3 -I -B for isolated imports. observed_ns is
a boot-relative monotonic diagnostic, not wall time or comparable across reboots.
"""
import sys

if sys.version_info < (3, 8):
    sys.stderr.write('authority store: python3-version (3.8 or later required)\n')
    sys.exit(2)

import argparse
from contextlib import ExitStack
import errno
import hashlib
import json
import math
import os
import re
import stat
import time

FORMAT = 'mercury-authority-preparation-v1'
HEADER_LIMIT = 65536
# The existing parser can synthesize LF after an exactly-limit final line.
LEXICAL_HEADER_LIMIT = HEADER_LIMIT + 1
JSON_LIMIT = 2097152
SOURCE_LIMIT = LEXICAL_HEADER_LIMIT + 3 * JSON_LIMIT
MANIFEST_LIMIT = 16384
ARENA_SIZE = 33554432
BUFFER = 65536
MAX_INT = (1 << 63) - 1
SOURCES = ('project.md', 'state/team.json', 'state/workflow.json', 'state/agent-change.json')
LEAVES = {'preparation.json', 'source.bin', 'arena.bin'}
REGIONS = [dict(name=n, offset=o, bytes=b) for n, o, b in (
    ('ordinary', 0, 16777216), ('completion', 16777216, 4194304),
    ('recovery', 20971520, 4194304), ('control', 25165824, 4194304),
    ('capacity', 29360128, 4194304))]
monotonic = time.monotonic


class Refused(Exception):
    pass


def require(ok, reason):
    if not ok:
        raise Refused(reason)


class Budget:
    def __init__(self, seconds):
        self.end = monotonic() + seconds

    def check(self):
        require(monotonic() < self.end, 'deadline-exceeded')


def tick(budget):
    if budget is not None:
        budget.check()


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True,
                       allow_nan=False) + '\n').encode('ascii')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def integer(value, lower=0):
    return type(value) is int and lower <= value <= MAX_INT


def exact(value, keys):
    return type(value) is dict and set(value) == set(keys.split())


def duplicate_free(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'duplicate-json-key')
        result[key] = value
    return result


def json_integer(text):
    require(len(text) <= 128, 'json-number-bound')
    return int(text)


def json_float(text):
    require(len(text) <= 128, 'json-number-bound')
    value = float(text)
    require(math.isfinite(value), 'nonfinite-json-number')
    return value


def invalid_constant(_):
    raise Refused('nonfinite-json-number')


def decode(raw, limit, budget=None):
    require(len(raw) <= limit, 'json-size-bound')
    # Bound nesting before the recursive decoder, ignoring escaped string bytes.
    depth = 0
    quoted = escaped = False
    for i, byte in enumerate(raw):
        if i % 4096 == 0:
            tick(budget)
        if quoted:
            if escaped:
                escaped = False
            elif byte == 92:
                escaped = True
            elif byte == 34:
                quoted = False
        elif byte == 34:
            quoted = True
        elif byte in (91, 123):
            depth += 1
            require(depth <= 64, 'json-depth-bound')
        elif byte in (93, 125):
            depth -= 1
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=duplicate_free,
                           parse_int=json_integer, parse_float=json_float,
                           parse_constant=invalid_constant)
    except (ValueError, UnicodeError, RecursionError):
        raise Refused('invalid-json')
    require(type(value) is dict, 'json-object-required')
    return value


def _header(raw, final):
    used = 0
    fields = {}
    lexical = []
    start = 0
    while start < len(raw):
        end = raw.find(b'\n', start)
        if end < 0 and not final:
            require(used + len(raw) - start <= HEADER_LIMIT, 'header-size-bound')
            return None
        line = raw[start:] if end < 0 else raw[start:end]
        count = len(line) + (end >= 0)
        if re.fullmatch(br'[ \t\r\f\v]*', line):
            require(bool(lexical), 'empty-header')
            return b''.join(lexical), fields
        used += count
        require(used <= HEADER_LIMIT, 'header-size-bound')
        require(not re.search(br'[\x00-\x1f\x7f]', line), 'header-control-byte')
        match = re.fullmatch(br'([a-z0-9_]+):(.*)', line)
        require(match is not None, 'malformed-header-line')
        key = match[1].decode('ascii')
        require(key not in fields, 'duplicate-header-key')
        fields[key] = match[2].lstrip(b' ').decode('latin1')
        lexical.append(line + b'\n')
        if end < 0:
            break
        start = end + 1
    if not final:
        return None
    require(bool(lexical), 'empty-header')
    return b''.join(lexical), fields


def parse_header(raw):
    """Existing Perl grammar: lexical bytes may end in a synthesized LF."""
    return _header(raw, True)


def identity(st, full=False):
    result = dict(dev=st.st_dev, ino=st.st_ino, size=st.st_size)
    if full:
        result.update(mtime_ns=st.st_mtime_ns, ctime_ns=st.st_ctime_ns)
    require(all(integer(v) for v in result.values()), 'identity-range')
    return result


def pair(st):
    return dict(dev=st.st_dev, ino=st.st_ino)


def owned(st, directory=False, private=False):
    require((stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode)), 'ordinary-file-required')
    require(st.st_uid == os.geteuid() and not st.st_mode & 0o022, 'unsafe-owner-or-mode')
    if not directory:
        require(st.st_nlink == 1, 'multiple-file-links')
    if private:
        require(stat.S_IMODE(st.st_mode) == (0o700 if directory else 0o600), 'store-mode')


def physical(path):
    require(isinstance(path, str) and path.startswith('/') and len(os.fsencode(path)) <= 4096
            and not re.search(r'[\x00-\x1f\x7f]', path), 'invalid-absolute-path')
    require(not any(p in ('.', '..') for p in path.split('/')), 'dot-path-component')
    result = os.path.realpath(path)
    require(len(os.fsencode(result)) <= 4096 and not re.search(r'[\x00-\x1f\x7f]', result), 'invalid-physical-path')
    return result


def open_directory(path):
    """Walk already physical components without following newly substituted links."""
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        for component in path.split('/'):
            if component:
                next_fd = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
                os.close(fd)
                fd = next_fd
        return fd
    except BaseException:
        os.close(fd)
        raise


def held_directory(stack, path, private=False):
    fd = open_directory(path)
    stack.callback(os.close, fd)
    owned(os.fstat(fd), directory=True, private=private)
    return fd


def recheck_directory(path, fd):
    other = open_directory(path)
    try:
        require(pair(os.fstat(other)) == pair(os.fstat(fd)), 'directory-identity-changed')
        owned(os.fstat(other), directory=True)
    finally:
        os.close(other)


def exists_at(fd, name):
    try:
        os.stat(name, dir_fd=fd, follow_symlinks=False)
        return True
    except FileNotFoundError:
        return False


def read_leaf(directory, name, limit, budget, header=False, optional=False, private=False):
    tick(budget)
    try:
        before = os.stat(name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        require(optional, 'missing-file')
        return None
    owned(before, private=private)
    require(header or before.st_size <= limit, 'file-size-bound')
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=directory)
    try:
        require(identity(os.fstat(fd), True) == identity(before, True), 'file-changed-at-open')
        raw = bytearray()
        read_calls = 0
        call_limit = 4 * (limit // (4096 if header else BUFFER) + 1) + 64
        while True:
            read_calls += 1
            require(read_calls <= call_limit, 'read-call-bound')
            tick(budget)
            try:
                chunk = os.read(fd, min(4096 if header else BUFFER, limit + 1 - len(raw)))
            except InterruptedError:
                continue
            raw.extend(chunk)
            if header:
                parsed = _header(bytes(raw), not chunk)
                if parsed is not None:
                    data = parsed[0]
                    break
            else:
                require(len(raw) <= limit, 'file-size-bound')
                if not chunk:
                    data = bytes(raw)
                    break
            require(len(raw) <= limit, 'file-size-bound')
        after = os.fstat(fd)
        named = os.stat(name, dir_fd=directory, follow_symlinks=False)
        require(identity(before, True) == identity(after, True) == identity(named, True), 'file-changed-during-read')
        owned(named, private=private)
        return data, identity(after, True)
    finally:
        os.close(fd)


def capture(collab, directory, state, project_id, budget):
    tick(budget)
    require(not exists_at(state, 'authority') and not exists_at(state, 'authority-format.json'), 'authority-format-present')
    entries = []
    data = bytearray()
    for path in SOURCES:
        is_header = path == 'project.md'
        parent = directory if is_header else state
        name = path.rsplit('/', 1)[-1]
        value = read_leaf(parent, name, HEADER_LIMIT + 4096 if is_header else JSON_LIMIT,
                          budget, header=is_header, optional=not is_header)
        row = dict(path=path, extent='header' if is_header else 'file', present=value is not None)
        if value is not None:
            raw, file_identity = value
            if is_header:
                fields = parse_header(raw[:-1] if len(raw) == LEXICAL_HEADER_LIMIT else raw)[1]
                require(fields.get('protocol_version') == '1' and fields.get('record') == 'project'
                        and fields.get('state') == 'ready', 'ready-project-record-required')
                require(fields.get('project_id') == project_id, 'record-project-id-conflict')
                require('authority_format' not in fields, 'authority-format-present')
                require(len(raw) <= LEXICAL_HEADER_LIMIT, 'header-size-bound')
            else:
                decode(raw, JSON_LIMIT, budget)
            row.update(offset=len(data), bytes=len(raw), sha256=digest(raw), identity=file_identity)
            data.extend(raw)
        entries.append(row)
    require(len(data) <= SOURCE_LIMIT, 'source-size-bound')
    recheck_directory(collab, directory)
    require(pair(os.stat('state', dir_fd=directory, follow_symlinks=False)) == pair(os.fstat(state)), 'state-identity-changed')
    owned(os.stat('state', dir_fd=directory, follow_symlinks=False), directory=True)
    return bytes(data), entries


def write_all(fd, raw, budget):
    offset = 0
    calls = 0
    while offset < len(raw):
        calls += 1
        require(calls <= len(raw) + 64, 'write-call-bound')
        tick(budget)
        try:
            used = os.write(fd, memoryview(raw)[offset:offset + BUFFER])
        except InterruptedError:
            continue
        require(used > 0, 'zero-length-write')
        offset += used


def sync(fd):
    # CPython retries EINTR internally. Any error delivered to Python is sticky;
    # this layer never retries it. Injected InterruptedError is a wrapper fault.
    if stat.S_ISDIR(os.fstat(fd).st_mode):
        os.fsync(fd)
    else:
        os.fdatasync(fd)


def create_leaf(stack, directory, name):
    fd = os.open(name, os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC,
                 0o600, dir_fd=directory)
    stack.callback(os.close, fd)
    owned(os.fstat(fd), private=True)
    return fd


def entry_names(directory):
    names = set()
    with os.scandir(directory) as it:
        for entry in it:
            names.add(entry.name)
            require(len(names) <= 3 and entry.name in LEAVES, 'unexpected-store-entry')
    return names


def validate_manifest(value):
    pending = [value]
    while pending:
        item = pending.pop()
        if type(item) is dict:
            pending.extend(item.values())
        elif type(item) is list:
            pending.extend(item)
        else:
            require(item is None or type(item) in (str, bool) or integer(item), 'manifest-scalar-type')
    require(exact(value, 'format authority grant_ceiling runtime_qualified coverage project store source layout allocation obligations completion'), 'manifest-fields')
    require(value['format'] == FORMAT and value['authority'] is False and value['runtime_qualified'] is False
            and type(value['grant_ceiling']) is int and value['grant_ceiling'] == 0
            and value['coverage'] == 'four-file-observation', 'non-authoritative-format-required')
    project = value['project']
    require(exact(project, 'id collaboration dev ino state_dev state_ino') and isinstance(project['id'], str)
            and re.fullmatch(r'[a-z0-9][a-z0-9-]{0,39}', project['id']) is not None, 'project-shape')
    path = project['collaboration']
    require(isinstance(path, str) and path.startswith('/') and len(path.encode('utf-8')) <= 4096
            and not re.search(r'[\x00-\x1f\x7f]', path) and path.rsplit('/', 1)[-1] == project['id'], 'recorded-project-path')
    require(all(integer(project[k]) for k in ('dev', 'ino', 'state_dev', 'state_ino')), 'project-identity')
    require(exact(value['store'], 'dev ino') and all(integer(x) for x in value['store'].values()), 'store-identity')
    require(encode(value['layout']) == encode(dict(file='arena.bin', bytes=ARENA_SIZE, page_size=4096, regions=REGIONS)), 'layout-shape')
    require(value['obligations'] == dict(storage_bytes=ARENA_SIZE, measured_native=None, assumed_native=None), 'unknown-native-obligations-required')
    require(value['completion'] == {'phase': 'manifest-written'}, 'completion-is-not-sync-certificate')
    allocation = value['allocation']
    require(exact(allocation, 'method dev ino size blocks_512 observed_ns scope')
            and allocation['method'] == 'posix_fallocate' and allocation['scope'] == 'allocated-file-only'
            and all(integer(allocation[k]) for k in ('dev', 'ino', 'size', 'blocks_512', 'observed_ns'))
            and allocation['size'] == ARENA_SIZE and allocation['blocks_512'] >= ARENA_SIZE // 512, 'allocation-observation')
    source = value['source']
    require(exact(source, 'file identity bytes sha256 entries') and source['file'] == 'source.bin'
            and integer(source['bytes']) and source['bytes'] <= SOURCE_LIMIT, 'source-shape')
    require(exact(source['identity'], 'dev ino size') and all(integer(x) for x in source['identity'].values())
            and source['identity']['size'] == source['bytes'], 'source-file-identity')
    require(isinstance(source['sha256'], str) and re.fullmatch('[0-9a-f]{64}', source['sha256']), 'source-digest')
    entries = source['entries']
    require(type(entries) is list and len(entries) == 4, 'source-entry-bound')
    offset = 0
    for index, (name, row) in enumerate(zip(SOURCES, entries)):
        require(type(row) is dict and type(row.get('present')) is bool, 'source-entry-shape')
        require(row.get('path') == name and row.get('extent') == ('header' if index == 0 else 'file'), 'source-entry-name')
        keys = 'path extent present' + (' offset bytes sha256 identity' if row['present'] else '')
        require(exact(row, keys) and (index != 0 or row['present']), 'source-entry-fields')
        if not row['present']:
            continue
        require(integer(row['offset']) and row['offset'] == offset and integer(row['bytes'])
                and row['bytes'] <= (LEXICAL_HEADER_LIMIT if index == 0 else JSON_LIMIT), 'source-entry-range')
        require(isinstance(row['sha256'], str) and re.fullmatch('[0-9a-f]{64}', row['sha256']), 'source-entry-digest')
        require(exact(row['identity'], 'dev ino size mtime_ns ctime_ns')
                and all(integer(x) for x in row['identity'].values()), 'source-entry-identity')
        if index:
            require(row['identity']['size'] == row['bytes'], 'source-entry-size')
        offset += row['bytes']
    require(offset == source['bytes'], 'source-packed-length')


def observation(status, **fields):
    return dict(status=status, authority=False, grant_ceiling=0, runtime_qualified=False,
                sync_completed=None, **fields)


def inspect_directory(directory, budget):
    names = entry_names(directory)
    if 'preparation.json' not in names:
        probable = bool(names) and names <= {'source.bin', 'arena.bin'}
        for name in names:
            st = os.stat(name, dir_fd=directory, follow_symlinks=False)
            owned(st, private=True)
            probable = probable and st.st_size <= (ARENA_SIZE if name == 'arena.bin' else SOURCE_LIMIT)
        return observation('preparation-incomplete', reason='missing-manifest',
                           probable_untagged_preparation=probable)
    require(names == LEAVES, 'missing-store-leaf')
    raw, manifest_identity = read_leaf(directory, 'preparation.json', MANIFEST_LIMIT, budget, private=True)
    try:
        value = decode(raw, MANIFEST_LIMIT, budget)
        require(encode(value) == raw, 'noncanonical-manifest')
    except Refused as error:
        # Recognize only the fixed private bounded shape. This is a probability
        # label, not ownership or permission to repair/delete a foreign folder.
        if str(error) in ('deadline-exceeded', 'json-object-required'):
            raise
        for name in ('source.bin', 'arena.bin'):
            tick(budget)
            st = os.stat(name, dir_fd=directory, follow_symlinks=False)
            owned(st, private=True)
            require(st.st_size <= (SOURCE_LIMIT if name == 'source.bin' else ARENA_SIZE), 'partial-store-size-bound')
        require(identity(os.stat('preparation.json', dir_fd=directory, follow_symlinks=False), True)
                == manifest_identity, 'partial-manifest-changed')
        return observation('preparation-incomplete', reason='incomplete-manifest',
                           probable_untagged_preparation=True)
    validate_manifest(value)
    require(value['store'] == pair(os.fstat(directory)), 'store-identity-changed')
    source, source_identity = read_leaf(directory, 'source.bin', SOURCE_LIMIT, budget, private=True)
    require({k: source_identity[k] for k in ('dev', 'ino', 'size')} == value['source']['identity'], 'source-identity-changed')
    require(len(source) == value['source']['bytes'] and digest(source) == value['source']['sha256'], 'source-hash-mismatch')
    for row in value['source']['entries']:
        if row['present']:
            tick(budget)
            require(digest(source[row['offset']:row['offset'] + row['bytes']]) == row['sha256'], 'source-entry-hash-mismatch')
    # Never read the arena contents or follow project paths from the manifest.
    arena = os.open('arena.bin', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=directory)
    try:
        tick(budget)
        st = os.fstat(arena)
        owned(st, private=True)
        named = os.stat('arena.bin', dir_fd=directory, follow_symlinks=False)
        owned(named, private=True)
        require(identity(st, True) == identity(named, True), 'arena-changed')
        a = value['allocation']
        require(identity(st) == {k: a[k] for k in ('dev', 'ino', 'size')}
                and st.st_blocks == a['blocks_512'] and st.st_blocks >= ARENA_SIZE // 512, 'allocation-changed-or-unsupported-backing')
    finally:
        os.close(arena)
    require(entry_names(directory) == names, 'store-entries-changed')
    for name, before in [('preparation.json', manifest_identity), ('source.bin', source_identity)]:
        after = os.stat(name, dir_fd=directory, follow_symlinks=False)
        owned(after, private=True)
        require(identity(after, True) == before, 'store-file-changed-after-read')
    return observation('observed', coverage='four-file-observation', arena_bytes=ARENA_SIZE,
                       source_bytes=len(source), completion='manifest-written')


def error_code(error):
    if isinstance(error, Refused):
        return str(error)
    if isinstance(error, OSError):
        return 'filesystem-' + errno.errorcode.get(error.errno, 'error').lower()
    return 'unsupported-or-invalid-input'


def inspect(store):
    try:
        budget = Budget(3)
        budget.check()
        path = physical(store)
        with ExitStack() as stack:
            directory = held_directory(stack, path, private=True)
            result = inspect_directory(directory, budget)
            recheck_directory(path, directory)
            budget.check()
            return result
    except (Refused, OSError, ValueError, TypeError, OverflowError) as error:
        return observation('refused', reason=error_code(error))


def prepare(collab, project_id, output):
    created = False
    try:
        budget = Budget(10)
        budget.check()
        require(sys.platform == 'linux' and hasattr(os, 'posix_fallocate'), 'unsupported-allocation-platform')
        collab = physical(collab)
        require(isinstance(project_id, str) and re.fullmatch(r'[a-z0-9][a-z0-9-]{0,39}', project_id)
                and os.path.basename(collab) == project_id, 'selected-project-id-conflict')
        require(os.environ.get('MERCURY_PROJECT_ID', '') in ('', project_id), 'environment-project-id-conflict')
        # The final component must be absent; realpath must not follow a final alias.
        physical(output)  # validates the caller spelling, including dot suffixes
        parent = physical(os.path.dirname(output))
        name = os.path.basename(output)
        require(name not in ('', '.', '..'), 'invalid-output-name')
        output = os.path.join(parent, name)
        require(os.path.commonpath((collab, output)) not in (collab, output), 'output-source-overlap')
        with ExitStack() as stack:
            directory = held_directory(stack, collab)
            state = os.open('state', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=directory)
            stack.callback(os.close, state)
            owned(os.fstat(state), directory=True)
            parent_fd = held_directory(stack, parent)
            require(not exists_at(parent_fd, name), 'output-already-exists')
            source, entries = capture(collab, directory, state, project_id, budget)
            require((source, entries) == capture(collab, directory, state, project_id, budget), 'source-changed')
            recheck_directory(parent, parent_fd)
            budget.check()
            os.mkdir(name, 0o700, dir_fd=parent_fd)
            created = True
            store = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=parent_fd)
            stack.callback(os.close, store)
            owned(os.fstat(store), directory=True, private=True)
            sync(parent_fd)
            budget.check()
            source_fd = create_leaf(stack, store, 'source.bin')
            write_all(source_fd, source, budget)
            budget.check()
            sync(source_fd)
            budget.check()
            arena = create_leaf(stack, store, 'arena.bin')
            budget.check()
            os.posix_fallocate(arena, 0, ARENA_SIZE)
            zero = bytes(BUFFER)
            for _ in range(ARENA_SIZE // BUFFER):
                write_all(arena, zero, budget)
            budget.check()
            sync(arena)
            st = os.fstat(arena)
            require(st.st_size == ARENA_SIZE and st.st_blocks >= ARENA_SIZE // 512, 'allocation-insufficient-or-unsupported-backing')
            require((source, entries) == capture(collab, directory, state, project_id, budget), 'source-changed')
            recheck_directory(parent, parent_fd)
            recheck_directory(output, store)
            manifest = dict(format=FORMAT, authority=False, grant_ceiling=0, runtime_qualified=False,
                            coverage='four-file-observation',
                            project=dict(id=project_id, collaboration=collab, **pair(os.fstat(directory)),
                                         state_dev=os.fstat(state).st_dev, state_ino=os.fstat(state).st_ino),
                            store=pair(os.fstat(store)),
                            source=dict(file='source.bin', identity=identity(os.fstat(source_fd)),
                                        bytes=len(source), sha256=digest(source), entries=entries),
                            layout=dict(file='arena.bin', bytes=ARENA_SIZE, page_size=4096, regions=REGIONS),
                            allocation=dict(method='posix_fallocate', **identity(st), blocks_512=st.st_blocks,
                                            observed_ns=time.monotonic_ns(), scope='allocated-file-only'),
                            obligations=dict(storage_bytes=ARENA_SIZE, measured_native=None, assumed_native=None),
                            completion=dict(phase='manifest-written'))
            validate_manifest(manifest)
            raw = encode(manifest)
            require(len(raw) <= MANIFEST_LIMIT, 'manifest-size-bound')
            budget.check()  # last cutoff before the completion record is written
            manifest_fd = create_leaf(stack, store, 'preparation.json')
            write_all(manifest_fd, raw, None)
            sync(manifest_fd)
            sync(store)
            result = inspect_directory(store, None)
            require(result['status'] == 'observed', 'final-inspection-incomplete')
            recheck_directory(parent, parent_fd)
            recheck_directory(output, store)
            result.update(status='prepared', sync_completed=True, deadline_exceeded=monotonic() >= budget.end)
            return result
    except (Refused, OSError, ValueError, TypeError, OverflowError) as error:
        return observation('preparation-incomplete' if created else 'refused',
                           reason=error_code(error), retained=created)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refused('invalid-command-arguments')


def main():
    try:
        parser = Parser(description=__doc__)
        commands = parser.add_subparsers(dest='command', required=True)
        p = commands.add_parser('prepare')
        for option in ('collab', 'project-id', 'output'):
            p.add_argument('--' + option, required=True)
        p = commands.add_parser('inspect')
        p.add_argument('--store', required=True)
        args = parser.parse_args()
        result = prepare(args.collab, args.project_id, args.output) if args.command == 'prepare' else inspect(args.store)
    except (Refused, ValueError, OSError) as error:
        result = observation('refused', reason=error_code(error))
    raw = encode(result)
    require(len(raw) <= 4096, 'diagnostic-size-bound')
    sys.stdout.buffer.write(raw)
    return 0 if result['status'] in ('prepared', 'observed') else 2


if __name__ == '__main__':
    sys.exit(main())
