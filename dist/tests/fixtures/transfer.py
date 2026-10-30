# 2026-09-27 — protocol_version: 1
"""Project export/import (P1): two disposable homes, a real Git repository, hostile archives."""
import hashlib, io, json, os, stat, subprocess, sys, tarfile, tempfile
from pathlib import Path
src = Path(sys.argv[1]).resolve(); passed = 0
def check(name, ok, detail=''):
    global passed
    assert ok, name + ': ' + str(detail)[-3000:]
    passed += 1; print('PASS ' + name, flush=True)

def tree(root, skip=()):
    """Exact lstat-level fingerprint of a directory: type, mode, content, link target."""
    out = {}
    for d, dirs, files in os.walk(root, followlinks=False):
        for n in sorted(dirs + files):
            p = Path(d) / n; rel = str(p.relative_to(root))
            if any(rel == s or rel.startswith(s + '/') for s in skip): continue
            st = p.lstat()
            if stat.S_ISLNK(st.st_mode): out[rel] = ('l', os.readlink(p))
            elif stat.S_ISDIR(st.st_mode): out[rel] = ('d', st.st_mode & 0o7777)
            elif stat.S_ISREG(st.st_mode): out[rel] = ('f', st.st_mode & 0o7777, hashlib.sha256(p.read_bytes()).hexdigest())
            else: out[rel] = ('special',)
    return out

with tempfile.TemporaryDirectory(prefix='mercury-transfer-') as temp:
    t = Path(temp)
    tools = t / 'tools'; tools.mkdir()
    # No agent CLIs or tmux: export/import must not need them.
    for name in ('tmux', 'claude', 'jaiharness'):
        p = tools / name; p.write_text('#!/bin/sh\necho "unexpected $0" >&2\nexit 97\n'); p.chmod(0o755)
    # MERCURY_TEST_OLDBASH (e.g. bash 3.2.57) replaces every bash, including env-bash shebangs.
    if os.environ.get("MERCURY_TEST_OLDBASH"): (tools / "bash").symlink_to(os.environ["MERCURY_TEST_OLDBASH"])
    base = dict(PATH=str(tools) + ':/usr/bin:/bin', SHELL='/bin/bash', LANG='C.UTF-8', TERM='xterm-256color',
                MERCURY_DISABLE_LOCAL_PROFILE='1', MERCURY_TELEMETRY_DISABLE='1', MERCURY_FORENSICS='0',
                GIT_AUTHOR_NAME='T', GIT_AUTHOR_EMAIL='t@example.invalid', GIT_COMMITTER_NAME='T',
                GIT_COMMITTER_EMAIL='t@example.invalid', GIT_CONFIG_NOSYSTEM='1')
    homes = {}
    for who in ('alice', 'bob'):
        h = t / who; h.mkdir(); homes[who] = h
    def env(who, **extra): return {**base, 'HOME': str(homes[who]), 'MERCURY_HOST_LABEL': who + '-host', **extra}
    def mercury(who, *args, stdin=None, extra=None, binary=False):
        return subprocess.run([str(tools / 'bash') if (tools / 'bash').exists() else 'bash', str(src / 'bin/mercury'), *args], env=env(who, **(extra or {})), cwd=str(homes[who]),
                              input=stdin, capture_output=True, text=not binary, timeout=60)
    def git(repo, *args, who='alice'):
        return subprocess.run(['git', '-C', str(repo), *args], env=env(who), capture_output=True, text=True, check=True).stdout
    for who in ('alice', 'bob'):
        p = mercury(who, 'init', str(homes[who] / '.mercury')); check(who + ' home initialized', p.returncode == 0, p.stderr)

    # Source repository: every Git state the Operator relies on, plus ignored files (decision D3).
    repo = homes['alice'] / 'work' / 'app'; repo.mkdir(parents=True)
    git(repo, 'init', '-q', '-b', 'main')
    (repo / '.gitignore').write_text('.env\nnode_modules/\n.venv/\n*.log\n')
    (repo / 'README.md').write_text('hello\n'); (repo / 'run.sh').write_text('#!/bin/sh\necho run\n'); (repo / 'run.sh').chmod(0o755)
    (repo / 'dir with space').mkdir(); (repo / 'dir with space' / 'naïve.txt').write_text('unicode\n')
    (repo / 'tracked.log').write_text('kept because tracked\n')
    git(repo, 'add', '-A'); git(repo, 'add', '-f', 'tracked.log'); git(repo, 'commit', '-q', '-m', 'first')
    (repo / 'README.md').write_text('hello\nstashed\n'); git(repo, 'stash', '-q')
    (repo / 'staged.txt').write_text('staged\n'); git(repo, 'add', 'staged.txt')
    (repo / 'README.md').write_text('hello\nunstaged edit\n')
    (repo / 'untracked.txt').write_text('new file\n')
    (repo / '.env').write_text('SECRET=1\n'); (repo / 'debug.log').write_text('noise\n')
    (repo / 'node_modules' / 'pkg').mkdir(parents=True); (repo / 'node_modules' / 'pkg' / 'index.js').write_text('x')
    (repo / '.venv' / 'bin').mkdir(parents=True); (repo / '.venv' / 'bin' / 'python').symlink_to('/usr/bin/python3')
    (repo / 'link-rel').symlink_to('README.md'); (repo / 'link-abs').symlink_to('/etc/hostname')
    (repo / 'empty-dir').mkdir()
    os.mkfifo(repo / 'a-fifo')
    status_before = git(repo, 'status', '--porcelain=v1', '--untracked-files=all')
    stash_before = git(repo, 'stash', 'list'); head_before = git(repo, 'rev-parse', 'HEAD')

    p = mercury('alice', 'add-project', 'Example App', str(repo)); check('source project registered', p.returncode == 0, p.stderr)
    c = homes['alice'] / '.mercury/projects/example-app'
    check('source collab exists', (c / 'project.md').is_file(), list((homes['alice'] / '.mercury/projects').iterdir()))
    for rel, text in [('HANDOFF.md', 'baton history\n'), ('notes/claude-code/plan.md', 'plan\n'), ('memory/facts/f.md', 'fact\n'),
                      ('log/handoff.jaiharness.md', 'log\n'), ('state/team.json', json.dumps({'project_id': 'example-app', 'lead': 'jaiharness', 'reviewer': 'claude-code', 'revision': 3})),
                      ('state/registration.json', '{"name":"Example App"}'),
                      ('state/conversations.tsv', 'native-1\tjaiharness\n'), ('state/inbox/jaiharness/w.md', 'wake\n'),
                      ("state/live/mercury-live.pid", str(os.getpid()) + "\n"), ('locks/t--area.lock.md', 'claim\n')]:
        f = c / rel; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(text)
    def workflow(who, collab, launch, *args, agent=None):
        e = {'MERCURY_HOME': str(homes[who] / '.mercury'), 'MERCURY_COLLAB': str(collab), 'MERCURY_PROJECT_ID': collab.name,
             'MERCURY_LAUNCH_ID': launch, 'MERCURY_WORKFLOW': '1'}
        if agent: e['MERCURY_AGENT'] = agent
        return mercury(who, 'workflow', *args, extra=e)
    def team_status(who, collab):
        return json.loads(subprocess.run([str(src / 'bin/mercury-team'), 'status'], env=env(who, MERCURY_HOME=str(homes[who] / '.mercury'), MERCURY_COLLAB=str(collab), MERCURY_PROJECT_ID=collab.name), capture_output=True, text=True).stdout)
    (c / 'state/team.json').unlink(); (c / 'state/registration.json').unlink()
    p = subprocess.run([str(src / 'bin/mercury-team'), 'set', 'jaiharness', '--expect-revision', '0', '--operator-request', 'Jaiharness leads.'],
                       env=env('alice', MERCURY_HOME=str(homes['alice'] / '.mercury'), MERCURY_COLLAB=str(c), MERCURY_PROJECT_ID='example-app'), capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    for a in [('boot',), ('ready', 'jaiharness'), ('ready', 'claude-code'), ('ask', 'jaiharness')]:
        q = workflow('alice', c, 'l-src', a[0], agent=a[1] if len(a) > 1 else None); assert q.returncode == 0, (a, q.stderr)
    q = workflow('alice', c, 'l-src', 'start', 'task-one', '--operator-request', 'Keep going.', '--resume-policy', 'automatic', agent='jaiharness')
    assert q.returncode == 0, q.stderr
    (c / 'HANDOFF.md').write_text('protocol_version: 1\ntask_id: task-one\nfrom: jaiharness\nto: claude-code\nstatus: needs-validation\nupdated: one\n')
    (c / 'state/active-plan').write_text('plan-one\n'); (c / 'state/plans').mkdir(exist_ok=True); (c / 'state/plans/plan-one.state.tsv').write_text('step\trunning\n')
    (c / 'plans').mkdir(exist_ok=True); (c / 'plans/plan-one.md').write_text('# plan\n')
    q = workflow('alice', c, 'l-src2', 'boot'); assert q.returncode == 0, q.stderr
    for a in ('jaiharness', 'claude-code'): assert workflow('alice', c, 'l-src2', 'ready', agent=a).returncode == 0
    check('source really holds an automatically resuming authorized task', json.loads(workflow('alice', c, 'l-src2', 'status').stdout)['phase'] == 'active' and workflow('alice', c, 'l-src2', 'gate', 'task-one').returncode == 0)
    source_repo_tree = tree(repo); source_collab_tree = tree(c)

    # ---- export ----
    archive = t / 'example.tar'
    p = mercury('alice', 'project', 'export', 'example-app', '-o', str(archive))
    check('export succeeds without agent CLIs or tmux', p.returncode == 0 and archive.is_file(), p.stderr)
    check('export reports the fifo it skipped', 'a-fifo' in p.stderr, p.stderr)
    check('export leaves source repository byte-identical', tree(repo) == source_repo_tree)
    check('export leaves source collaboration byte-identical', tree(c) == source_collab_tree)
    check('source Git state unchanged', git(repo, 'status', '--porcelain=v1', '--untracked-files=all') == status_before)
    listing = subprocess.run(['tar', '-tf', str(archive)], capture_output=True, text=True)
    names = listing.stdout.splitlines()
    check('archive is a standard tar readable by system tar', listing.returncode == 0 and names, listing.stderr)
    check('header first and manifest last', names[0] == 'mercury-export/header.json' and names[-1] == 'mercury-export/manifest.json', names[:2] + names[-2:])
    check('tracked file matching an ignore pattern is kept', 'repo/tracked.log' in names, names)
    check('ignored files are excluded (D3)', not any(n.startswith(('repo/.env', 'repo/node_modules', 'repo/.venv', 'repo/debug.log')) for n in names), names)
    check('Git storage, untracked, staged and symlinks included', all(('repo/' + x) in names for x in ('.git/HEAD', 'untracked.txt', 'staged.txt', 'link-rel', 'link-abs', 'dir with space/naïve.txt')), names)
    check('runtime state excluded', not any(n != 'collab/locks/' and n.startswith(('collab/state/live', 'collab/state/inbox', 'collab/locks/', 'collab/state/workflow.json', 'collab/state/conversations.tsv')) for n in names), names)
    check('collaboration documentation included', all(('collab/' + x) in names for x in ('project.md', 'HANDOFF.md', 'notes/claude-code/plan.md', 'memory/facts/f.md', 'log/handoff.jaiharness.md', 'state/team.json')), names)
    with tarfile.open(archive) as tf:
        header = json.load(tf.extractfile('mercury-export/header.json'))
    check('header records source and flags the active session (D2)', header.get('project_id') == 'example-app' and header.get('source_host') == 'alice-host' and header.get('active') is True, header)
    check('header lists excluded paths for recreation', {'.env', 'node_modules/', '.venv/', 'debug.log'} <= set(header.get('excluded', [])), header)

    p = mercury('alice', 'project', 'export', 'mercury', '-o', str(t / 'self.tar'))
    check('self record cannot be exported', p.returncode != 0 and not (t / 'self.tar').exists(), p.stderr)
    p = mercury('alice', 'project', 'export', 'missing', '-o', str(t / 'missing.tar'))
    check('unknown project refused', p.returncode != 0 and not (t / 'missing.tar').exists(), p.stderr)
    p = mercury('alice', 'project', 'export', 'example-app', '-o', str(archive))
    check('export never overwrites an existing file', p.returncode != 0, p.stderr)

    # ---- import ----
    bob = homes['bob']; bh = bob / '.mercury'
    p = mercury('bob', 'project', 'import', str(archive), '--dry-run')
    check('dry run plans without writing', p.returncode == 0 and 'IMPORT_PLAN' in p.stdout and not (bh / 'projects/example-app').exists() and not (bob / 'projects').exists(), p.stdout + p.stderr)
    p = mercury('bob', 'project', 'import', str(archive))
    check('import succeeds', p.returncode == 0 and 'IMPORT_OK' in p.stdout, p.stdout + p.stderr)
    dr = bob / 'projects' / 'app'; dc = bh / 'projects' / 'example-app'
    check('repository lands in ~/projects/<folder>', dr.is_dir() and (dr / 'README.md').read_text() == 'hello\nunstaged edit\n')
    check('Git status, stash and HEAD identical', git(dr, 'status', '--porcelain=v1', '--untracked-files=all', who='bob') == status_before.replace('?? a-fifo\n', '')
          and git(dr, 'stash', 'list', who='bob') == stash_before and git(dr, 'rev-parse', 'HEAD', who='bob') == head_before,
          git(dr, 'status', '--porcelain=v1', '--untracked-files=all', who='bob'))
    check('modes and symlinks preserved verbatim', (dr / 'run.sh').stat().st_mode & 0o777 == 0o755 and os.readlink(dr / 'link-rel') == 'README.md' and os.readlink(dr / 'link-abs') == '/etc/hostname')
    check('empty directory preserved', (dr / 'empty-dir').is_dir())
    check('ignored files absent at destination', not any((dr / x).exists() or (dr / x).is_symlink() for x in ('.env', 'node_modules', '.venv', 'debug.log')))
    check('import summary lists excluded files and absolute links', '.env' in p.stdout + p.stderr and 'link-abs' in p.stdout + p.stderr, p.stdout + p.stderr)
    check('import warns the source was active during the copy', 'active' in (p.stdout + p.stderr).lower(), p.stdout + p.stderr)
    rec = (dc / 'project.md').read_text(); hdr = rec.split('\n\n', 1)[0]
    check('record finalized at destination', 'state: ready' in hdr and 'created_by: import' in hdr and 'repo_dir: $HOME/projects/app' in hdr and 'project_id: example-app' in hdr and 'project_name: Example App' in hdr, hdr)
    check('record body notes the transfer and paused start', 'alice-host' in rec.split('\n\n', 1)[1] and 'ask' in rec.split('\n\n', 1)[1].lower(), rec)
    check('documentation copied exactly', all((dc / x).read_text() == (c / x).read_text() for x in ('HANDOFF.md', 'notes/claude-code/plan.md', 'memory/facts/f.md', 'log/handoff.jaiharness.md')))
    team = json.loads((dc / 'state/team.json').read_text())
    check('roles retained with destination project id', team.get('lead') == 'jaiharness' and team.get('project_id') == 'example-app', team)
    check('workflow authorization, plan pointer and plan state not imported', not any((dc / x).exists() for x in ('state/workflow.json', 'state/active-plan', 'state/plans')) and (dc / 'plans/plan-one.md').is_file() and (dc / 'HANDOFF.md').read_text() == (c / 'HANDOFF.md').read_text())
    for a in [('boot',), ('ready', 'jaiharness'), ('ready', 'claude-code')]:
        q = workflow('bob', dc, 'l-dst', a[0], agent=a[1] if len(a) > 1 else None); assert q.returncode == 0, (a, q.stderr)
    st = json.loads(workflow('bob', dc, 'l-dst', 'status').stdout)
    check('destination asks once instead of resuming the copied task', st['phase'] == 'ask-user' and not st.get('task') and workflow('bob', dc, 'l-dst', 'gate', 'task-one').returncode != 0 and (st.get('notice') or {}).get('kind') != 'continue', st)
    check('copied actionable baton cannot pass the delivery gate', workflow('bob', dc, 'l-dst', 'gate', 'task-one').returncode != 0)
    check('roles survive the import', team_status('bob', dc).get('lead') == 'jaiharness', team_status('bob', dc))
    check('explicit local authorization still works', workflow('bob', dc, 'l-dst', 'ask', agent='jaiharness').returncode == 0 and workflow('bob', dc, 'l-dst', 'start', 'task-one', '--operator-request', 'Resume here.', agent='jaiharness').returncode == 0 and workflow('bob', dc, 'l-dst', 'gate', 'task-one').returncode == 0)
    check('no runtime state imported', not any((dc / x).exists() for x in ('state/live/mercury-live.pid', 'state/inbox', 'state/conversations.tsv', 'locks/t--area.lock.md')))
    check('no staging left behind', not [x for x in (bh / 'projects').iterdir() if x.name.startswith('.')] and not [x for x in (bob / 'projects').iterdir() if x.name.startswith('.')])
    p = mercury('bob', 'project', 'rename', 'example-app', 'Renamed')
    check('imported record is a valid managed project', p.returncode == 0, p.stderr)

    # ---- collisions: never merge or overwrite ----
    before = tree(dr); before_c = tree(dc)
    p = mercury('bob', 'project', 'import', str(archive))
    alt_r = bob / 'projects' / 'app-from-alice-host'; alt_c = bh / 'projects' / 'example-app-from-alice-host'
    check('second import gets -from-<host> names', p.returncode == 0 and alt_r.is_dir() and alt_c.is_dir(), p.stdout + p.stderr)
    check('first import untouched by the second', tree(dr) == before and tree(dc) == before_c)
    p = mercury('bob', 'project', 'import', str(archive), '--id', 'example-app')
    check('explicit existing id refused', p.returncode != 0 and tree(dc) == before_c, p.stderr)
    custom = bob / 'elsewhere' / 'mine'
    p = mercury('bob', 'project', 'import', str(archive), '--id', 'third', '--repo', str(dr))
    check('explicit existing repository refused', p.returncode != 0 and not (bh / 'projects/third').exists() and tree(dr) == before, p.stderr)
    p = mercury('bob', 'project', 'import', str(archive), '--id', 'third', '--repo', str(custom))
    check('explicit destination honored', p.returncode == 0 and (custom / 'README.md').is_file() and f'repo_dir: $HOME/elsewhere/mine' in (bh / 'projects/third/project.md').read_text(), p.stdout + p.stderr)

    # ---- streaming: export -o - | import - ----
    ex = subprocess.run([str(tools / 'bash') if (tools / 'bash').exists() else 'bash', str(src / 'bin/mercury'), 'project', 'export', 'example-app', '-o', '-'], env=env('alice'), cwd=str(homes['alice']), capture_output=True, timeout=60)
    check('export streams to stdout', ex.returncode == 0 and ex.stdout[:512].find(b'mercury-export/header.json') == 0, ex.stderr)
    p = mercury('bob', 'project', 'import', '-', '--id', 'streamed', '--repo', str(bob / 'projects/streamed'), stdin=ex.stdout, binary=True)
    check('import reads a stream from stdin', p.returncode == 0 and (bob / 'projects/streamed/README.md').is_file(), p.stderr)

    # ---- F4: a file changing during export: archive stays internally valid, change is reported ----
    import threading, time
    big = repo / 'big.bin'
    with big.open('wb') as f: f.truncate(64 * 1024 * 1024)
    out = t / 'changing.tar'; done = threading.Event()
    def shrink():
        while not done.is_set():
            if any(x.name.startswith('.changing.tar.') and x.stat().st_size > (4 << 20) for x in t.iterdir()): big.write_bytes(b'shrunk'); return
            time.sleep(0.001)
    th = threading.Thread(target=shrink); th.start()
    p = mercury('alice', 'project', 'export', 'example-app', '-o', str(out)); done.set(); th.join()
    check('export of a changing file completes', p.returncode == 0, p.stderr)
    q = mercury('bob', 'project', 'import', str(out), '--id', 'changing', '--repo', str(bob / 'projects/changing'))
    check('archive of a changing file validates internally', q.returncode == 0, q.stderr)
    check('change during copy is reported honestly', 'big.bin' in q.stdout and 'changed during the copy' in q.stdout and 'big.bin' in p.stderr, (p.stderr, q.stdout))
    big.unlink()

    # ---- F5: history stored outside the folder is never reported as copied ----
    wt = homes['alice'] / 'work' / 'wt'
    git(repo, 'worktree', 'add', '-q', str(wt), '-b', 'wtb')
    p = mercury('alice', 'add-project', 'Worktree', str(wt)); assert p.returncode == 0, p.stderr
    p = mercury('alice', 'project', 'export', 'worktree', '-o', str(t / 'wt.tar'))
    check('worktree export warns that Git history stays behind', p.returncode == 0 and 'Git history' in p.stderr, p.stderr)
    q = mercury('bob', 'project', 'import', str(t / 'wt.tar'))
    check('import says Git history was not included', q.returncode == 0 and 'Git history' in q.stdout and 'Git history' in (bh / 'projects/worktree/project.md').read_text(), q.stdout)

    # ---- F5: failed record placement leaves no repository or record; concurrent names never clobber ----
    (bh / 'projects').chmod(0o555)
    try:
        s0 = tree(bob / 'projects')
        p = mercury('bob', 'project', 'import', str(archive), '--id', 'blocked', '--repo', str(bob / 'projects/blocked'))
        check('record placement failure removes nothing it did not create and registers nothing', p.returncode != 0 and not (bob / 'projects/blocked').exists() and tree(bob / 'projects') == s0, p.stderr)
    finally:
        (bh / 'projects').chmod(0o755)
    procs = [subprocess.Popen([str(tools / 'bash') if (tools / 'bash').exists() else 'bash', str(src / 'bin/mercury'), 'project', 'import', str(archive), '--id', 'race', '--repo', str(bob / 'projects/race')],
                              env=env('bob', MERCURY_TRANSACTION_WAIT_SECONDS='20'), cwd=str(bob), stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(3)]
    codes = [x.wait(timeout=120) for x in procs]
    check('concurrent same-name imports: exactly one wins, others refuse', sorted(codes)[0] == 0 and codes.count(0) == 1 and (bob / 'projects/race/README.md').is_file(), codes)

    # ---- damaged and hostile archives leave nothing behind ----
    def snapshot(): return (tree(bh / 'projects'), tree(bob / 'projects'), sorted(os.listdir(bob)))
    def refused(name, data, *extra):
        f = t / (name.replace(' ', '-') + '.tar'); f.write_bytes(data); s = snapshot()
        p = mercury('bob', 'project', 'import', str(f), '--id', 'evil', '--repo', str(bob / 'projects/evil'), *extra)
        check(name + ' refused with nothing written', p.returncode != 0 and snapshot() == s and not (t / 'escaped').exists(), (p.stdout, p.stderr))
    raw = archive.read_bytes()
    i = raw.find(b'hello\nunstaged edit\n'); bad = bytearray(raw); bad[i] ^= 1
    refused('corrupted content', bytes(bad))
    refused('truncated stream', raw[:len(raw) // 2])
    refused('empty input', b'')

    def craft(members, header_over=None, manifest_over=None, drop_manifest=False):
        """Build a well-formed-looking export (valid hashes) containing a hostile structure."""
        buf = io.BytesIO(); entries = {}
        hdr = dict(header); hdr.update(header_over or {})
        with tarfile.open(fileobj=buf, mode='w', format=tarfile.PAX_FORMAT) as tf:
            def add(info, data=None):
                tf.addfile(info, io.BytesIO(data) if data is not None else None)
            hb = json.dumps(hdr).encode(); hi = tarfile.TarInfo('mercury-export/header.json'); hi.size = len(hb); add(hi, hb)
            for info, data in members:
                if data is not None: info.size = len(data)
                add(info, data)
                e = {'type': {tarfile.REGTYPE: 'file', tarfile.DIRTYPE: 'dir', tarfile.SYMTYPE: 'link'}.get(info.type, 'other'), 'mode': info.mode}
                if data is not None: e.update(size=len(data), sha256=hashlib.sha256(data).hexdigest())
                if info.type == tarfile.SYMTYPE: e['target'] = info.linkname
                entries[info.name] = e
            if not drop_manifest:
                m = {'format': hdr.get('format'), 'entries': entries}; m.update(manifest_over or {})
                mb = json.dumps(m).encode(); mi = tarfile.TarInfo('mercury-export/manifest.json'); mi.size = len(mb); add(mi, mb)
        return buf.getvalue()
    def reg(name, data=b'x'): i = tarfile.TarInfo(name); i.mode = 0o644; return (i, data)
    def d(name): i = tarfile.TarInfo(name); i.type = tarfile.DIRTYPE; i.mode = 0o755; return (i, None)
    def ln(name, target): i = tarfile.TarInfo(name); i.type = tarfile.SYMTYPE; i.linkname = target; return (i, None)
    rec_bytes = (c / 'project.md').read_bytes()
    minimal = [d('repo'), d('collab'), reg('collab/project.md', rec_bytes)]
    refused('parent traversal', craft(minimal + [reg('repo/../../escaped')]))
    refused('absolute member', craft(minimal + [reg(str(t / 'escaped'))]))
    refused('member below a symlink', craft(minimal + [ln('repo/out', str(t)), reg('repo/out/escaped')]))
    refused('link created through an earlier link', craft(minimal + [ln('repo/out', str(t)), ln('repo/out/escaped', 'x')]))
    refused('unknown root', craft(minimal + [reg('elsewhere/file')]))
    hl = tarfile.TarInfo('repo/hard'); hl.type = tarfile.LNKTYPE; hl.linkname = 'collab/project.md'
    refused('hard link member', craft(minimal + [(hl, None)]))
    dev = tarfile.TarInfo('repo/dev'); dev.type = tarfile.CHRTYPE; dev.devmajor = 1; dev.devminor = 3
    refused('device member', craft(minimal + [(dev, None)]))
    refused('duplicate member', craft(minimal + [reg('repo/a', b'1'), reg('repo/a', b'2')]))
    refused('missing manifest', craft(minimal, drop_manifest=True))
    refused('unsupported format version', craft(minimal, header_over={'format': 999}))
    refused('manifest lists an absent file', craft(minimal, manifest_over={'entries': {'repo/ghost': {'type': 'file', 'size': 1, 'sha256': '0' * 64, 'mode': 420}}}))
    refused('missing project record', craft([d('repo'), d('collab'), reg('repo/x')]))
    refused('setuid mode', craft(minimal + [(lambda i: (setattr(i[0], 'mode', 0o4755), i)[1])(reg('repo/suid'))]))

    # ---- jaiharness P1 review R1-R6/N1: receiver-side policy and races (tests-first) ----
    def fault_perl(script):
        """Put a perl wrapper first on PATH that runs SCRIPT (python) then the real perl, unmodified."""
        w = tools / 'perl'
        w.write_text('#!/usr/bin/python3\nimport os,sys\nfrom pathlib import Path\nargs=sys.argv[1:]\n' + script + '\nos.execv("/usr/bin/perl",["perl"]+args)\n'); w.chmod(0o755)
    def clear_fault(): (tools / 'perl').unlink()
    # R1: an archive link at a control path must never be followed while rewriting metadata.
    for variant, target in (('absolute', None), ('relative', '../../ext-state')):
        ext = (bh / 'ext-state') if target else (t / 'ext-state'); ext.mkdir(exist_ok=True)
        (ext / 'team.json').write_text('{"project_id":"human-original","sentinel":"keep"}')
        before_ext = (ext / 'team.json').read_bytes()
        data = craft(minimal + [ln('collab/state', target or str(ext))])
        f = t / ('state-link-' + variant + '.tar'); f.write_bytes(data)
        for extra in (['--dry-run'], []):
            q = mercury('bob', 'project', 'import', str(f), '--id', 'linked-' + variant, '--repo', str(bob / 'projects' / ('linked-' + variant)), *extra)
            check('R1 ' + variant + ' state link ' + ('dry-run' if extra else 'import') + ' never writes through the link', (ext / 'team.json').read_bytes() == before_ext, (q.stdout, q.stderr))
        dcol = bh / 'projects' / ('linked-' + variant)
        check('R1 ' + variant + ' state link is isolated: import succeeds without it and says so', q.returncode == 0 and not (dcol / 'state').is_symlink() and not (dcol / 'state').exists() and 'collab/state' in q.stdout, (q.stdout, q.stderr))
    f = t / 'history-link.tar'; f.write_bytes(craft(minimal + [d('collab/notes'), ln('collab/notes/elsewhere', '/etc'), reg('collab/notes/n.md', b'note')]))
    q = mercury('bob', 'project', 'import', str(f), '--id', 'history-link', '--repo', str(bob / 'projects/history-link'))
    hl = bh / 'projects/history-link/notes'
    check('R1 links inside Mercury history are never installed', q.returncode == 0 and (hl / 'n.md').is_file() and not (hl / 'elsewhere').is_symlink() and 'collab/notes/elsewhere' in q.stdout, (q.stdout, q.stderr))
    refused('linked project record', craft([d('repo'), d('collab'), ln('collab/project.md', str(c / 'project.md'))]))

    # R4: a crafted archive carrying automatic authorization, plan and runtime state arrives inert.
    wf = (c / 'state/workflow.json').read_bytes()
    team_b = (c / 'state/team.json').read_bytes()
    runtime = craft(minimal + [d('collab/state'), reg('collab/state/team.json', team_b), reg('collab/state/workflow.json', wf),
                               reg('collab/state/active-plan', b'plan-one\n'), d('collab/state/plans'), reg('collab/state/plans/plan-one.state.tsv', b'step\trunning\n'),
                               d('collab/state/inbox'), reg('collab/state/inbox/w.md', b'wake'), reg('collab/state/conversations.tsv', b'n\tjaiharness\n'),
                               d('collab/locks'), reg('collab/locks/x.lock.md', b'claim'),
                               reg('collab/HANDOFF.md', b'protocol_version: 1\ntask_id: task-one\nfrom: jaiharness\nto: claude-code\nstatus: needs-validation\nupdated: one\n')])
    f = t / 'runtime.tar'; f.write_bytes(runtime)
    q = mercury('bob', 'project', 'import', str(f), '--id', 'crafted', '--repo', str(bob / 'projects/crafted'))
    cr = bh / 'projects/crafted'
    check('R4 crafted runtime archive imports without its runtime state', q.returncode == 0 and (cr / 'state/team.json').is_file() and not any((cr / x).exists() for x in ('state/workflow.json', 'state/active-plan', 'state/plans', 'state/inbox', 'state/conversations.tsv', 'locks/x.lock.md')), (q.stdout, q.stderr))
    for a in [('boot',), ('ready', 'jaiharness'), ('ready', 'claude-code')]:
        r = workflow('bob', cr, 'l-crafted', a[0], agent=a[1] if len(a) > 1 else None); assert r.returncode == 0, (a, r.stderr)
    st = json.loads(workflow('bob', cr, 'l-crafted', 'status').stdout)
    check('R4 crafted automatic authorization cannot resume', st['phase'] != 'active' and (st.get('notice') or {}).get('kind') != 'continue' and workflow('bob', cr, 'l-crafted', 'gate', 'task-one').returncode != 0, st)
    refused('invalid team state schema', craft(minimal + [d('collab/state'), reg('collab/state/team.json', b'[1,2]')]))

    # R2: a file that appears at the output path during export is never deleted.
    out2 = t / 'arrival.tar'
    fault_perl("if len(args)>2 and args[0].endswith('/packaging/transfer.pl') and args[1]=='export': Path(" + repr(str(out2)) + ").write_text('independent arrival\\n')")
    try:
        p = mercury('alice', 'project', 'export', 'example-app', '-o', str(out2))
        check('R2 export refuses an output that appeared meanwhile and keeps it', p.returncode != 0 and out2.read_text() == 'independent arrival\n', p.stderr)
    finally: clear_fault()
    check('R2 no private export temp left beside the output', not [x for x in t.iterdir() if x.name.startswith('.arrival.tar')])
    # R2: an arrival while the export is already writing is kept too (create-only publication).
    big2 = repo / 'big2.bin'
    with big2.open('wb') as f: f.truncate(64 * 1024 * 1024)
    out3 = t / 'late.tar'; done = threading.Event()
    def arrive():
        while not done.is_set():
            if any(x.name.startswith('.late.tar.') for x in t.iterdir()): out3.write_text('late arrival\n'); return
            time.sleep(0.001)
    th = threading.Thread(target=arrive); th.start()
    p = mercury('alice', 'project', 'export', 'example-app', '-o', str(out3)); done.set(); th.join(); big2.unlink()
    check('R2 arrival during export is kept and the export refuses', p.returncode != 0 and out3.read_text() == 'late arrival\n' and not [x for x in t.iterdir() if x.name.startswith('.late.tar.')], p.stderr)

    # R3: an empty directory arriving at the repository destination is never replaced.
    arr = bob / 'projects/arrival'
    fault_perl("if len(args)>=3 and args[0].endswith('/packaging/transfer.pl') and args[1]=='place' and args[2].endswith('/repo'): os.mkdir(" + repr(str(arr)) + ", 0o700)")
    try:
        p = mercury('bob', 'project', 'import', str(archive), '--id', 'arrival', '--repo', str(arr))
        check('R3 repository destination arrival is kept, nothing registered', p.returncode != 0 and arr.is_dir() and arr.stat().st_mode & 0o777 == 0o700 and not list(arr.iterdir()) and not (bh / 'projects/arrival').exists(), p.stderr)
    finally: clear_fault()
    # R3: record placement failing after the repository is visible keeps the repository and later edits.
    late = bob / 'projects/late'
    fault_perl("if len(args)>=3 and args[0].endswith('/packaging/transfer.pl') and args[1]=='place' and args[2].endswith('/collab'):\n    Path(" + repr(str(late)) + ",'late-human.txt').write_text('mine')\n    os.mkdir(args[3]); Path(args[3],'intruder').write_text('theirs')")
    try:
        p = mercury('bob', 'project', 'import', str(archive), '--id', 'late', '--repo', str(late))
        check('R3 failed record placement keeps the visible repository and its late edit', p.returncode != 0 and (late / 'late-human.txt').read_text() == 'mine' and (late / 'README.md').is_file() and str(late) in p.stderr + p.stdout, (p.stdout, p.stderr))
        check('N4 a kept repository is not contradicted by "nothing was installed"', 'IMPORT_RETAINED' in p.stdout and 'nothing was installed' not in p.stdout + p.stderr, (p.stdout, p.stderr))
        check('R3 failed record placement registers nothing and keeps the other writer', (bh / 'projects/late/intruder').read_text() == 'theirs' and not (bh / 'projects/late/project.md').exists())
    finally: clear_fault()

    # RC1: an empty directory appearing at the record destination just before placement is never replaced.
    rdest = bh / 'projects/replaced'; rrepo = bob / 'projects/replaced-repo'
    fault_perl("if len(args)>=3 and args[0].endswith('/packaging/transfer.pl') and args[1]=='place' and args[2].endswith('/collab'):\n    os.mkdir(args[3], 0o700); Path(" + repr(str(t / 'rc1-inode')) + ").write_text(str(os.stat(args[3]).st_ino))")
    try:
        p = mercury('bob', 'project', 'import', str(archive), '--id', 'replaced', '--repo', str(rrepo))
        ino = int((t / 'rc1-inode').read_text())
        check('RC1 record destination arrival keeps its identity and nothing is registered', p.returncode != 0 and rdest.is_dir() and rdest.stat().st_ino == ino and not list(rdest.iterdir()) and rdest.stat().st_mode & 0o777 == 0o700, (p.stdout, p.stderr))
        check('RC1 repository already placed is kept and reported', (rrepo / 'README.md').is_file() and 'IMPORT_RETAINED' in p.stdout, p.stdout)
    finally: clear_fault()

    # RC1 across filesystems: the copy branch publishes create-only too (skipped without a second mount).
    shm = Path('/dev/shm')
    if shm.is_dir() and os.access(shm, os.W_OK) and shm.stat().st_dev != bob.stat().st_dev:
        xdir = Path(tempfile.mkdtemp(prefix='mercury-xfs-', dir=shm))
        try:
            p = mercury('bob', 'project', 'import', str(archive), '--id', 'xfs', '--repo', str(xdir / 'repo'))
            check('cross-filesystem import places the repository', p.returncode == 0 and (xdir / 'repo/README.md').is_file() and not [x for x in xdir.iterdir() if x.name.startswith('.mercury-import-')], p.stderr)
            fault_perl("if len(args)>=3 and args[0].endswith('/packaging/transfer.pl') and args[1]=='place' and args[2].endswith('/repo'): os.mkdir(args[3], 0o700)")
            try:
                p = mercury('bob', 'project', 'import', str(archive), '--id', 'xfs2', '--repo', str(xdir / 'repo2'))
                check('cross-filesystem arrival is kept and the hidden copy removed', p.returncode != 0 and not list((xdir / 'repo2').iterdir()) and not [x for x in xdir.iterdir() if x.name.startswith('.mercury-import-')] and not (bh / 'projects/xfs2').exists(), p.stderr)
            finally: clear_fault()
        finally:
            subprocess.run(['rm', '-rf', str(xdir)])
    else:
        print('SKIP cross-filesystem placement (no second writable filesystem)', flush=True)

    # RC2: an export saved inside the project never captures its own private output.
    for label, target in (('repository', repo / 'backup.tar'), ('collaboration', c / 'notes' / 'backup.tar')):
        p = mercury('alice', 'project', 'export', 'example-app', '-o', str(target))
        names = subprocess.run(['tar', '-tf', str(target)], capture_output=True, text=True).stdout.splitlines()
        check('RC2 export into the ' + label + ' folder excludes its own private file', p.returncode == 0 and names and not any('.backup.tar.' in n for n in names) and 'backup.tar' not in p.stderr, (p.stderr, [n for n in names if 'backup' in n]))
        q = mercury('bob', 'project', 'import', str(target), '--id', 'inside-' + label[:4], '--repo', str(bob / 'projects' / ('inside-' + label[:4])))
        check('RC2 export from inside the ' + label + ' folder round-trips', q.returncode == 0 and (bob / 'projects' / ('inside-' + label[:4]) / 'README.md').is_file(), q.stderr)
        target.unlink()

    # R5: destinations resolving into the Mercury home are refused before anything is placed.
    (bob / 'linkparent').symlink_to(bh / 'projects', target_is_directory=True)
    for label, dest in (('dotdot', str(bob) + '/projects/../.mercury/projects/accidental'), ('symlinked parent', str(bob / 'linkparent/accidental'))):
        s0 = snapshot()
        p = mercury('bob', 'project', 'import', str(archive), '--id', 'accidental-id', '--repo', dest)
        check('R5 ' + label + ' destination inside the record tree refused', p.returncode != 0 and snapshot() == s0 and not (bh / 'projects/accidental').exists() and not (bh / 'projects/accidental-id').exists(), p.stdout + p.stderr)
    (bob / 'linkparent').unlink()

    # R6: a registered subfolder of a Git repository keeps Git's ignore rules and says where history is.
    outer = homes['alice'] / 'work' / 'outer'; (outer / 'child').mkdir(parents=True)
    git(outer, 'init', '-q', '-b', 'main'); (outer / '.gitignore').write_text('*.log\n')
    (outer / 'child' / 'keep.txt').write_text('k'); (outer / 'child' / 'should-stay.log').write_text('s')
    p = mercury('alice', 'add-project', 'Child', str(outer / 'child')); assert p.returncode == 0, p.stderr
    p = mercury('alice', 'project', 'export', 'child', '-o', str(t / 'child.tar'))
    names = subprocess.run(['tar', '-tf', str(t / 'child.tar')], capture_output=True, text=True).stdout.splitlines()
    check('R6 Git subfolder applies enclosing ignore rules', p.returncode == 0 and 'repo/keep.txt' in names and 'repo/should-stay.log' not in names, (p.stderr, names))
    check('R6 Git subfolder reports history in the enclosing folder', 'Git history' in p.stderr and str(outer) in p.stderr, p.stderr)

    # N1: header schema.
    refused('wrong archive kind', craft(minimal, header_over={'kind': 'unrelated-archive'}))
    refused('control characters in header text', craft(minimal, header_over={'project_name': 'x\x1b[2Jy'}))
    refused('wrong header field type', craft(minimal, header_over={'excluded': 'not-a-list'}))

    # ---- non-Git folder: default exclusions ----
    plain = homes['alice'] / 'work' / 'plain'; (plain / 'node_modules').mkdir(parents=True)
    (plain / 'keep.txt').write_text('keep'); (plain / '.env').write_text('S=1'); (plain / 'node_modules' / 'm.js').write_text('m')
    (plain / '__pycache__').mkdir(); (plain / '__pycache__' / 'c.pyc').write_bytes(b'c')
    p = mercury('alice', 'add-project', 'Plain', str(plain)); assert p.returncode == 0, p.stderr
    p = mercury('alice', 'project', 'export', 'plain', '-o', str(t / 'plain.tar'))
    names = subprocess.run(['tar', '-tf', str(t / 'plain.tar')], capture_output=True, text=True).stdout.splitlines()
    check('non-Git folder excludes default dependency/secret paths', p.returncode == 0 and 'repo/keep.txt' in names and not any(n.startswith(('repo/.env', 'repo/node_modules', 'repo/__pycache__')) for n in names), (p.stderr, names))

print(str(passed) + ' passed, 0 failed')
