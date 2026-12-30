"""Shared, local Mercury skills. The current Markdown file is the commit point."""
import argparse
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import unicodedata

GLOBAL, PROJECT = (Path(arg) / 'skills' for arg in sys.argv[1:3])
NAME = re.compile(r'[a-z][a-z0-9-]{0,47}')
LIMIT = 65536
READ = ('list', 'index', 'show', 'review', 'history')
ACTIONS = ('create', 'edit', 'propose', 'approve', 'reject', 'enable', 'disable',
           'delete', 'rollback', 'promote')
os.umask(0o077)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def directory(path, create=False):
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return False
    check(stat.S_ISDIR(mode), 'expected an unlinked directory at ' + str(path))
    return True


def read(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(fd)
        check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= LIMIT*8,
              'invalid skill file')
        return stream.read(LIMIT*8+1).decode('utf-8')


def save(path, text):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        try:
            temp.write(text.encode('utf-8'))
            temp.flush()
            os.fsync(temp.fileno())
            os.replace(temp.name, path)
        finally:
            if os.path.exists(temp.name):
                os.unlink(temp.name)


def validate(body):
    check(isinstance(body, str) and body.strip() and len(body.encode()) <= LIMIT,
          'supply 1 to 65536 bytes of UTF-8 Markdown')
    check(all(c in '\n\t\u200d' or unicodedata.category(c) not in ('Cc','Cf') for c in body),
          'remove control characters')
    return body


def parse(text):
    if text is None:
        return 0, 'absent', ''
    header, _, body = text.partition('\n')
    match = re.fullmatch(r'<!-- Mercury revision ([1-9][0-9]*) (enabled|disabled|deleted) -->', header)
    check(match, 'invalid skill revision')
    return int(match[1]), match[2], validate(body)


def summary(body):
    if not body:
        return ""
    return ' '.join(body.strip().splitlines()[0].split())[:100]


def current(folder):
    return parse(read(folder/'SKILL.md')) if directory(folder) else parse(None)


def entries(store, drafts=True):
    if not directory(store):
        return
    for folder in sorted(store.iterdir()):
        if not NAME.fullmatch(folder.name):
            continue
        try:
            rev, status, body = current(folder)
            pending = drafts and read(folder/'proposal.json') is not None
        except (OSError, ValueError):
            # Keep other skills available. A damaged override must not silently
            # switch the same name back to global instructions.
            rev, status, body, pending = 0, 'invalid', '', False
        yield folder.name, rev, status, body, pending


def counts(store):
    enabled = pending = 0
    for _, _, status, _, draft in entries(store):
        enabled += status == 'enabled'
        pending += draft
    return f'{enabled} enabled   {pending} pending'


def catalog(index, scope):
    active = {}
    for store, label in ((GLOBAL, 'global'), (PROJECT, 'project')):
        if scope and scope != label:
            continue
        for name, rev, status, body, pending in entries(store, drafts=not index):
            if index:
                if status == 'enabled':
                    active[name] = f'{name} [{label}] {summary(body)}'
                elif status == 'invalid':
                    active.pop(name, None)
                    print(f'mercury skills: skipping invalid {label} skill {name}', file=sys.stderr)
            elif status != 'absent' or pending:
                print(label, name, status, f'v{rev}', 'pending' if pending else '', summary(body))
    for name in sorted(active):
        print(active[name])


@contextlib.contextmanager
def locked(store, name, create):
    check(directory(store, create), 'skill not found')
    folder = store/name
    check(directory(folder, create), 'skill not found')
    fd = os.open(folder, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield folder
    finally:
        os.close(fd)


def commit(folder, status, body):
    previous = read(folder/'SKILL.md')
    rev, _, _ = parse(previous)
    if rev:
        directory(folder/'history', True)
        archive = folder/'history'/f'{rev}.md'
        check(read(archive) in (None, previous), 'revision conflict')
        save(archive, previous)
    save(folder/'SKILL.md', f'<!-- Mercury revision {rev+1} {status} -->\n{validate(body)}')
    print(folder.name, status, f'v{rev+1}')


def revision(folder, number):
    check(directory(folder/'history'), 'revision not found')
    rev, status, body = parse(read(folder/'history'/f'{number}.md'))
    check(rev == number and rev > 0 and status != 'deleted', 'revision unavailable')
    return status, body


def execute(action, name=None, scope=None, value=None, content=None):
    if action in ('index','list'):
        return catalog(action == 'index', scope)
    check(name and NAME.fullmatch(name), 'use a lowercase skill name with letters, digits or hyphens')
    if action in ACTIONS and action != 'propose':
        check(not os.environ.get('MERCURY_AGENT'), 'Operator only. Agents may use propose.')
    store = GLOBAL if scope == 'global' else PROJECT
    if action == 'show' and not scope:
        for root in (PROJECT, GLOBAL):
            if directory(root):
                _, status, body = current(root/name)
                if status == 'enabled':
                    return print(body)
        raise ValueError('no enabled skill with this name')
    if action in ('create','edit','propose'):
        if content is None:
            if sys.stdin.isatty():
                print('Enter Markdown, then Ctrl-D on a new line.')
            content = sys.stdin.buffer.read(LIMIT+1).decode('utf-8')
        content = validate(content.replace('\r\n', '\n'))
    with locked(store, name, action in ('create','propose')) as folder:
        rev, status, body = current(folder)
        exists = status in ('enabled','disabled')
        proposal = folder/'proposal.json'
        if action == 'propose':
            check(read(proposal) is None, 'review the pending proposal first')
            save(proposal, json.dumps(dict(base=rev, body=content), ensure_ascii=False))
            return print('pending Operator review')
        if action in ('review','approve','reject'):
            raw = read(proposal)
            check(raw is not None, 'no pending proposal')
            if action == 'reject':
                proposal.unlink()
                return print('rejected')
            draft = json.loads(raw)
            check(isinstance(draft,dict) and draft.get('base') == rev, 'stale proposal, reject and resubmit')
            proposed = validate(draft.get('body'))
            token = hashlib.sha256(raw.encode()).hexdigest()[:16]
            if action == 'review':
                print('Approval code', token)
                return print(proposed)
            check(value == token, 'use the exact code from review')
            commit(folder, 'enabled', proposed)
            proposal.unlink()
            return
        if action == 'create':
            check(not exists and read(proposal) is None, 'already exists or awaiting review')
            return commit(folder, 'enabled', content)
        if action == 'history':
            if rev > 1:
                check(directory(folder/'history'), 'missing history')
            for i in range(1, rev):
                old, state, text = parse(read(folder/'history'/f'{i}.md'))
                check(old == i, 'missing revision')
                print(old, state, summary(text))
            return print(rev, status, summary(body))
        if action == 'rollback':
            check(value and re.fullmatch('[1-9][0-9]*',value) and int(value)<rev, 'choose a prior revision')
            return commit(folder, *revision(folder, int(value)))
        check(exists, 'skill not found')
        if action == 'show':
            return print(body)
        if action == 'promote':
            check(store == PROJECT and status == 'enabled', 'promote an enabled project skill')
            with locked(GLOBAL, name, True) as target:
                check(current(target)[0] == 0 and read(target/'proposal.json') is None,
                      'global skill or proposal already exists')
                return commit(target, 'enabled', body)
        if action == 'edit':
            return commit(folder, status, content)
        target = {'delete':'deleted','enable':'enabled','disable':'disabled'}[action]
        check(status != target, 'already '+target)
        commit(folder, target, body)


def page(text):
    import textwrap
    width, height = shutil.get_terminal_size()
    lines = []
    for line in text.splitlines():
        lines.extend(textwrap.wrap(line, max(10, width-2), replace_whitespace=False) or [''])
    size = max(1, height-2)
    for offset in range(0, len(lines), size):
        print('\033[2J\033[H'+'\n'.join(lines[offset:offset+size]))
        if offset + size < len(lines) and input('Enter for more, q to cancel > ').strip() == 'q':
            return False
    return True


def display(*args):
    import io
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        execute(*args)
    text = out.getvalue()
    if page(text or 'No skills yet.'):
        return text


def manager():
    check(sys.stdin.isatty() and sys.stdout.isatty(), 'manage requires a terminal')
    scope = 'project'
    commands = {'1':'list','2':'show','3':'create','4':'edit','5':'review',
                '6':'enable','7':'disable','8':'promote','9':'history','d':'delete'}
    while True:
        print('\033[2J\033[HMercury Skills    '+PROJECT.parent.name)
        print('[p] Project skills   '+counts(PROJECT))
        print('[g] Global skills    '+counts(GLOBAL)+'    [q] Back')
        print('1 Browse    2 Read    3 Create    4 Edit    5 Review')
        print('6 Enable    7 Disable    8 Promote    9 History / restore    d Delete')
        key = input(scope+' > ').strip().lower()
        if key == 'q':
            return
        if key in ('p','g'):
            scope = 'project' if key == 'p' else 'global'
            continue
        if key not in commands:
            continue
        try:
            action = commands[key]
            name = None if key == '1' else input('Skill name > ').strip()
            if action in ('create','edit'):
                if action == 'edit' and display('show', name, scope) is None:
                    continue
                print('Enter full Markdown. Finish with a single dot on a line.')
                lines = []
                while True:
                    line = input()
                    if line == '.':
                        break
                    lines.append(line)
                if input('Save? [y/N] ').lower() == 'y':
                    execute(action, name, scope, content='\n'.join(lines))
            elif action == 'review':
                try:
                    text = display('review', name, scope)
                except ValueError as exc:
                    print(exc)
                    text = ''
                if text is None:
                    continue
                choice = input('Approve [a], reject [r], Enter to leave pending > ')
                if choice == 'a' and text:
                    execute('approve', name, scope, text.splitlines()[0].split()[-1])
                elif choice == 'r':
                    execute('reject', name, scope)
            elif action == 'history':
                if display(action, name, scope) is not None:
                    version = input('Restore revision number or Enter to cancel > ')
                    if version:
                        execute('rollback', name, scope, version)
            elif action in READ:
                display(action, name, scope)
            elif input(f'{action.capitalize()} {scope} skill {name}? [y/N] ').lower() == 'y':
                execute(action, name, scope)
        except (ValueError, OSError) as exc:
            print('Skills error -', exc)
        input('Enter to return > ')


def main():
    parser = argparse.ArgumentParser(prog='mercury skills [--project-id ID]',
        description='Browse both scopes with list. Show reads the enabled project override first.',
        epilog='Create, edit and propose read Markdown from stdin. Approve takes the code from review. Rollback takes a revision number. Writes default to the bound project.')
    flags = parser.add_mutually_exclusive_group()
    for label in ('project','global'):
        flags.add_argument('--'+label, action='store_const', const=label, dest='scope')
    parser.add_argument('command', choices=READ+ACTIONS+('manage',), nargs='?', default='list')
    parser.add_argument('name', nargs='?')
    parser.add_argument('value', nargs='?')
    args = parser.parse_args(sys.argv[3:])
    check((args.command in ('list','index','manage')) == (args.name is None), 'check command and skill name')
    check((args.command in ('approve','rollback')) == (args.value is not None), 'check approval code or revision')
    if args.command == 'manage':
        return manager()
    execute(args.command, args.name, args.scope, args.value)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as exc:
        print('mercury skills:', exc, file=sys.stderr)
        sys.exit(2)
    except (EOFError, KeyboardInterrupt):
        sys.exit(1)
