"""Physical preparation only: disposable files, real allocations, injected I/O faults."""
import copy
import errno
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(sys.argv[1]).resolve()
BACKING = sys.argv[2] if len(sys.argv) > 2 else None
passed = failed = 0


def check(name, ok, detail=''):
    global passed, failed
    if ok:
        passed += 1
        print('PASS ' + name, flush=True)
    else:
        failed += 1
        print('FAIL ' + name + ' -- ' + str(detail)[-800:], flush=True)


MODULE = ROOT/'packaging/authority-store.py'
check('product module exists before behavior replay', MODULE.is_file())
if not MODULE.is_file():
    print('authority store: %d passed, %d failed' % (passed, failed))
    sys.exit(1)
spec = importlib.util.spec_from_file_location('authority_store_under_test', MODULE)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


with tempfile.TemporaryDirectory(prefix='mercury-authority-store-', dir=BACKING) as td:
    work = Path(td).resolve()
    (work/'home').mkdir()
    (work/'tmp').mkdir()
    env = dict(PATH='/usr/bin:/bin', HOME=str(work/'home'), TMPDIR=str(work/'tmp'),
               LANG='C', LC_ALL='C', PYTHONDONTWRITEBYTECODE='1')
    seq = 0

    def run(argv, extra=None):
        p = subprocess.Popen([str(x) for x in argv], env={**env, **(extra or {})},
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             start_new_session=True, preexec_fn=lambda: os.umask(0o077))
        try:
            out, err = p.communicate(timeout=25)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.communicate()
            raise AssertionError('owned test process exceeded timeout')
        return p.returncode, out, err

    def fixture():
        global seq
        seq += 1
        c = work/('case%d' % seq)/'fixture'
        c.parent.mkdir(mode=0o700)
        c.mkdir(mode=0o700)
        (c/'state').mkdir(mode=0o700)
        (c/'project.md').write_bytes(b'protocol_version: 1\nrecord: project\nproject_id: fixture\nstate: ready\n\nBody excluded.\n')
        (c/'state/team.json').write_bytes(b'{"protocol_version":1,"project_id":"fixture"}\n')
        (c/'state/workflow.json').write_bytes(b'{"phase":"idle"}\n')
        for f in [c/'project.md', c/'state/team.json', c/'state/workflow.json']: f.chmod(0o600)
        return c, work/('store%d' % seq)

    def snapshot(c):
        return {str(f.relative_to(c)): ('link', os.readlink(f)) if f.is_symlink()
                else ('file', f.read_bytes(), f.stat().st_mode) if f.is_file()
                else ('dir',) if f.is_dir() else ('special',)
                for f in c.rglob('*')}

    def prep(c, out, extra=None):
        rc, data, err = run([sys.executable, '-B', MODULE, 'prepare', '--collab', c,
                             '--project-id', 'fixture', '--output', out], extra)
        try:
            result = json.loads(data)
        except ValueError:
            result = {'invalid_output': (data+err).decode(errors='replace')}
        return rc, result

    def inspect(out):
        rc, data, err = run([sys.executable, '-B', MODULE, 'inspect', '--store', out])
        try:
            result = json.loads(data)
        except ValueError:
            result = {'invalid_output': (data+err).decode(errors='replace')}
        check('bounded inspector output', len(data) <= 4096)
        return rc, result

    def refusal(label, mutate, extra=None):
        c, out = fixture()
        mutate(c, out)
        before = snapshot(c)
        rc, result = prep(c, out, extra)
        check(label + ' refuses', rc == 2 and result.get('authority') is False, result)
        check(label + ' creates no output', not out.exists())
        check(label + ' preserves source', snapshot(c) == before)

    c, out = fixture()
    before = snapshot(c)
    rc, result = prep(c, out)
    check('ordinary physical prepare succeeds', rc == 0 and result.get('status') == 'prepared', result)
    check('returned success has no authority', result.get('authority') is False and result.get('grant_ceiling') == 0 and result.get('runtime_qualified') is False)
    check('live completion reports actual sync', result.get('sync_completed') is True)
    check('source stays byte and mode identical', snapshot(c) == before)
    manifest = json.loads((out/'preparation.json').read_bytes())
    check('fixed leaf set', {f.name for f in out.iterdir()} == {'preparation.json', 'source.bin', 'arena.bin'})
    check('exact directory and leaf modes', out.stat().st_mode & 0o777 == 0o700 and all(f.stat().st_mode & 0o777 == 0o600 for f in out.iterdir()))
    check('actual initialized allocation', (out/'arena.bin').stat().st_size == 33554432 and (out/'arena.bin').stat().st_blocks >= 65536)
    with (out/'arena.bin').open('rb') as f:
        check('whole initial arena is zero', all(block == bytes(len(block)) for block in iter(lambda: f.read(65536), b'')))
    regions = manifest['layout']['regions']
    check('separate regions tile arena', [(x['name'], x['offset'], x['bytes']) for x in regions] == [
        ('ordinary', 0, 16777216), ('completion', 16777216, 4194304), ('recovery', 20971520, 4194304),
        ('control', 25165824, 4194304), ('capacity', 29360128, 4194304)])
    check('native resource obligations remain unknown', manifest['obligations'] == dict(storage_bytes=33554432, measured_native=None, assumed_native=None))
    check('completion is not persisted sync certificate', manifest['completion'] == {'phase': 'manifest-written'})
    check('source raw bytes and explicit absence', (out/'source.bin').read_bytes() == (c/'project.md').read_bytes().split(b'\n\n')[0]+b'\n'+(c/'state/team.json').read_bytes()+(c/'state/workflow.json').read_bytes() and manifest['source']['entries'][3] == dict(path='state/agent-change.json', extent='file', present=False))
    store_before = snapshot(out)
    rc, result = inspect(out)
    check('cold inspector is observational', rc == 0 and result.get('sync_completed', 'missing') is None and result.get('authority') is False, result)
    check('cold inspection changes no bytes/modes', snapshot(out) == store_before)
    shutil.rmtree(c)
    rc, result = inspect(out)
    check('inspection does not open recorded project', rc == 0, result)
    copied = work/'copy'
    shutil.copytree(out, copied)
    rc, result = inspect(copied)
    check('copied identity refuses', rc == 2, result)
    renamed = work/'renamed'
    out.rename(renamed)
    rc, result = inspect(renamed)
    check('same-filesystem rename is explicitly not custody', rc == 0 and result['authority'] is False, result)
    out = renamed

    # Generate independent parser inputs and ask the existing Perl parser in one
    # process. New helper must match both refusal and exact returned lexical bytes.
    corpus = [b'k: v\n\nbody', b'k: v', b'k: v\n \t\r\f\v\nignored', b'k: v\r\n',
              b'k: v\nk: w\n', b'k:'+b'a'*65533+b'\n\n', b'k:'+b'a'*65534+b'\n\n',
              b'k:'+b'a'*65534, b'k:'+b'a'*65535, b'\n', b'\xef\xbb\xbfk: x\n', b'k:\t x\n']
    rng = random.Random(20261216)
    alphabet = b'abc_019 :\t\r\n\f\v\x00\x7f\xff'
    for i in range(240):
        raw = bytes(rng.choice(alphabet) for _ in range(rng.randrange(1, 100)))
        corpus.append(raw if i % 2 else b'field: '+raw)
    for i in range(64):
        lines = [b'key_' + str(j).encode() + b':' + b' ' * rng.randrange(4) +
                 bytes(rng.choice(b'abcdef :_019'+bytes([128, 255])) for _ in range(rng.randrange(40)))
                 for j in range(1 + i % 5)]
        corpus.append(b'\n'.join(lines) + [b'', b'\n', b'\n \t\r\f\v\nbody'][i % 3])
        if i % 2 == 0:
            corpus.append(b'\n'.join(lines + [lines[0]]) + b'\n\n')
    paths = []
    for i, raw in enumerate(corpus):
        p = work/('header-%d' % i);p.write_bytes(raw);paths.append(str(p))
    perl = 'require $ARGV[0]; shift @ARGV; for my $p(@ARGV){my $r=eval {MercuryProjectRecord::read_header($p,0)};print $@ ? "ERR\\n" : unpack("H*",$r->{raw})."\\n";}'
    rc, data, err = run(['perl', '-e', perl, ROOT/'packaging/project-record.pl', *paths])
    check('reference header corpus collected', rc == 0 and len(data.splitlines()) == len(corpus), err)
    for i, (raw, answer) in enumerate(zip(corpus, data.splitlines())):
        try:
            parsed = m.parse_header(raw)[0].hex().encode()
        except m.Refused:
            parsed = b'ERR'
        check('header differential %03d' % i, parsed == answer, (parsed[:80], answer[:80]))

    for key, value in [('project_id', b'other'), ('state', b'provisional'), ('protocol_version', b'2')]:
        refusal('record '+key, lambda c, o, k=key, v=value: (c/'project.md').write_bytes((c/'project.md').read_bytes().replace((k+': '+('fixture' if k == 'project_id' else 'ready' if k == 'state' else '1')).encode(), k.encode()+b': '+v)))
    refusal('environment identity mismatch', lambda c, o: None, {'MERCURY_PROJECT_ID': 'different'})
    for anchor in ['authority', 'authority-format.json']:
        refusal('format '+anchor, lambda c, o, a=anchor: (c/'state'/a).touch())
    refusal('header format declaration', lambda c, o: (c/'project.md').write_bytes(b'authority_format: root\n'+(c/'project.md').read_bytes()))
    bad = [b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":1e9999}', b'{"x":"\xff"}', b'[]', b'{"x":'+b'['*65+b'0'+b']'*65+b'}', b' '*2097153]
    for i, raw in enumerate(bad):
        refusal('invalid source JSON%d' % i, lambda c, o, r=raw: (c/'state/team.json').write_bytes(r))
    for kind in ['link', 'fifo', 'hardlink']:
        def special(c, o, kind=kind):
            f = c/'state/team.json';f.unlink()
            if kind == 'link': f.symlink_to(c/'project.md')
            elif kind == 'fifo': os.mkfifo(f)
            else: os.link(c/'project.md', f)
        refusal('special source '+kind, special)
    c, new = fixture();inside = c/'output';rc, result = prep(c, inside)
    check('output within source refuses before effect', rc == 2 and not inside.exists(), result)
    alias = work/'source-alias';alias.symlink_to(c)
    rc, result = prep(c, alias/'output')
    check('output alias overlap refuses', rc == 2 and not inside.exists(), result)
    existing = work/'existing';existing.mkdir();(existing/'keep').write_text('evidence')
    rc, result = prep(c, existing)
    check('existing output never overwritten', rc == 2 and (existing/'keep').read_text() == 'evidence' and len(list(existing.iterdir())) == 1)

    # Edit manifest in place, keeping real inode bindings, to exercise schema
    # refusal rather than accidentally testing only copied identity.
    original = (out/'preparation.json').read_bytes()
    mutations = [lambda v: v.update(authority=True), lambda v: v.update(grant_ceiling=1),
                 lambda v: v.update(extra='field'), lambda v: v.update(format='mercury-root-v1'),
                 lambda v: v['obligations'].update(measured_native={}),
                 lambda v: v['completion'].update(directory_synced=True),
                 lambda v: v['layout']['regions'][4].update(offset=0),
                 lambda v: v['source'].update(file='../project.md'),
                 lambda v: v['source']['entries'][0].update(offset=1),
                 lambda v: v['allocation'].update(blocks_512=1),
                 lambda v: v.update(grant_ceiling=False),
                 lambda v: v['obligations'].update(storage_bytes=33554432.0)]
    for i, mutation in enumerate(mutations):
        value = json.loads(original);mutation(value)
        (out/'preparation.json').write_bytes(m.encode(value))
        rc, result = inspect(out)
        check('manifest semantic refusal %d' % i, rc == 2, result)
    for i, raw in enumerate([original+b' ', b'{"format":1,"format":2}\n', b'x'*16385]):
        (out/'preparation.json').write_bytes(raw)
        rc, result = inspect(out)
        check('manifest encoding refusal %d' % i, rc == 2, result)
    for i, raw in enumerate([original[:100], b'', original+b' ']):
        (out/'preparation.json').write_bytes(raw)
        rc, result = inspect(out)
        check('partial manifest classified %d' % i, rc == 2 and result.get('status') == 'preparation-incomplete' and result.get('probable_untagged_preparation') is True, result)
    (out/'preparation.json').write_bytes(m.encode({'format':'foreign'}))
    rc, result = inspect(out)
    check('canonical foreign manifest stays refusal', rc == 2 and result.get('status') == 'refused' and not result.get('probable_untagged_preparation'), result)
    (out/'preparation.json').write_bytes(m.encode([]))
    rc, result = inspect(out)
    check('canonical foreign array stays refusal', rc == 2 and result.get('status') == 'refused' and not result.get('probable_untagged_preparation'), result)
    (out/'preparation.json').write_bytes(original)
    (out/'extra').touch();rc, result = inspect(out)
    check('extra store entry refused', rc == 2, result);(out/'extra').unlink()
    original_source = (out/'source.bin').read_bytes();(out/'source.bin').write_bytes(b'corrupt')
    rc, result = inspect(out);check('source corruption refused', rc == 2, result)
    (out/'source.bin').write_bytes(original_source)

    # Internal fault injection is explicitly at the module's os-call layer.
    # These calls touch only this test's new temporary directories.
    saved_env = dict(os.environ)
    os.environ.clear();os.environ.update(env)
    try:
        for stage in ['allocation', 'source-sync', 'arena-sync', 'manifest-sync', 'directory-sync']:
            c, dest = fixture();before = snapshot(c);calls = []
            real_sync = m.sync
            real_alloc = os.posix_fallocate
            def sync_fault(fd):
                name = Path(os.readlink('/proc/self/fd/%d' % fd)).name
                calls.append(name)
                hit = {'source-sync':'source.bin','arena-sync':'arena.bin','manifest-sync':'preparation.json','directory-sync':dest.name}.get(stage)
                if name == hit:raise OSError(errno.EIO, 'injected sync error')
                return real_sync(fd)
            def alloc_fault(*args):
                if stage == 'allocation':raise OSError(errno.ENOSPC, 'injected allocation failure')
                return real_alloc(*args)
            with patch.object(m, 'sync', sync_fault), patch.object(m.os, 'posix_fallocate', alloc_fault):
                result = m.prepare(str(c), 'fixture', str(dest))
            check(stage+' retains incomplete effects', result.get('status') == 'preparation-incomplete' and dest.is_dir(), result)
            check(stage+' failure stays sticky', result.get('sync_completed') is not True and len(calls) == len(set(calls)), calls)
            check(stage+' preserves source', snapshot(c) == before)
            rc, observation = inspect(dest)
            check(stage+' cold observation never certifies sync', observation.get('sync_completed', 'missing') is None and observation.get('authority') is False, observation)
        c, dest = fixture()
        with patch.object(m, 'monotonic', side_effect=[0, 100]):
            result = m.prepare(str(c), 'fixture', str(dest))
        check('expired before output creates nothing', result.get('status') == 'refused' and not dest.exists(), result)
        c, dest = fixture();expired = [False];real_sync = m.sync
        def expire_after_source_sync(fd):
            result = real_sync(fd)
            if Path(os.readlink('/proc/self/fd/%d' % fd)).name == 'source.bin':expired[0] = True
            return result
        with patch.object(m, 'monotonic', side_effect=lambda: 100 if expired[0] else 0), patch.object(m, 'sync', expire_after_source_sync):
            result = m.prepare(str(c), 'fixture', str(dest))
        check('expiry after source sync prevents next file creation', result.get('status') == 'preparation-incomplete' and not (dest/'arena.bin').exists(), result)
        c, dest = fixture();late = [False];real_sync = m.sync
        def late_sync(fd):
            result = real_sync(fd)
            if Path(os.readlink('/proc/self/fd/%d' % fd)).name == dest.name:late[0] = True
            return result
        with patch.object(m, 'monotonic', side_effect=lambda: 100 if late[0] else 0), patch.object(m, 'sync', late_sync):
            result = m.prepare(str(c), 'fixture', str(dest))
        check('late successful final sync is still complete', result.get('status') == 'prepared' and result.get('sync_completed') is True and result.get('deadline_exceeded') is True, result)
        c, dest = fixture();real_write = os.write;count = [0]
        def short_write(fd, data):
            count[0] += 1
            if count[0] == 1:raise InterruptedError(errno.EINTR, 'injected EINTR')
            return real_write(fd, data[:max(1, len(data)//2)])
        with patch.object(m.os, 'write', short_write):
            result = m.prepare(str(c), 'fixture', str(dest))
        check('short writes and wrapper EINTR complete correctly', result.get('status') == 'prepared' and count[0] > 512, result)
        c, dest = fixture();real_alloc = os.posix_fallocate
        def changed_source(fd, offset, size):
            result = real_alloc(fd, offset, size);(c/'state/team.json').write_bytes(b'{"changed":true}')
            return result
        with patch.object(m.os, 'posix_fallocate', changed_source):result = m.prepare(str(c), 'fixture', str(dest))
        check('post-allocation source change prevents complete manifest', result.get('status') == 'preparation-incomplete' and not (dest/'preparation.json').exists(), result)
    finally:
        os.environ.clear();os.environ.update(saved_env)

    c, dest = fixture()
    prefix = b'protocol_version: 1\nrecord: project\nproject_id: fixture\nstate: ready\npadding:'
    (c/'project.md').write_bytes(prefix + b'a' * (65536-len(prefix)))
    rc, result = prep(c, dest)
    check('maximum unterminated header preparation succeeds', rc == 0, result)
    if rc == 0:
        value = json.loads((dest/'preparation.json').read_bytes())
        check('maximum lexical header includes synthesized LF', value['source']['entries'][0]['bytes'] == 65537 and (dest/'source.bin').read_bytes()[:65537] == (c/'project.md').read_bytes()+b'\n')

    saved_env = dict(os.environ);os.environ.clear();os.environ.update(env)
    try:
        c, dest = fixture();real_write = os.write;attempts = [0]
        def interrupted_completion(fd, data):
            if Path(os.readlink('/proc/self/fd/%d' % fd)).name == 'preparation.json':
                attempts[0] += 1
                if attempts[0] > 20000:raise OSError(errno.EIO, 'stop deliberately weak loop')
                raise InterruptedError(errno.EINTR, 'completion interruption')
            return real_write(fd, data)
        with patch.object(m.os, 'write', interrupted_completion):
            result = m.prepare(str(c), 'fixture', str(dest))
        check('post-cutoff interrupted writes have finite call quota', result.get('status') == 'preparation-incomplete' and attempts[0] < 5000, (result, attempts))
        real_read = os.read;attempts = [0]
        def interrupted_read(fd, count):
            attempts[0] += 1
            if attempts[0] > 2000:raise OSError(errno.EIO, 'stop deliberately weak loop')
            raise InterruptedError(errno.EINTR, 'read interruption')
        with patch.object(m.os, 'read', interrupted_read):result = m.inspect(str(out))
        check('interrupted reads have finite call quota', result.get('status') == 'refused' and attempts[0] < 512, (result, attempts))
        for leaf in ['preparation.json', 'source.bin']:
            real_open = os.open;changed = [False];prior = (out/leaf).read_bytes()
            def mutate_after_read(path, flags, *args, **kwargs):
                fd = real_open(path, flags, *args, **kwargs)
                if path == 'arena.bin' and flags & os.O_ACCMODE == os.O_RDONLY and not changed[0]:
                    changed[0] = True
                    (out/leaf).write_bytes(prior+b' ')
                return fd
            with patch.object(m.os, 'open', mutate_after_read):result = m.inspect(str(out))
            check('inspection catches late '+leaf+' change', result.get('status') == 'refused', result)
            (out/leaf).write_bytes(prior)
    finally:
        os.environ.clear();os.environ.update(saved_env)

    # Abrupt real process death leaves physically recognizable untagged output.
    for leaf in ['source.bin', 'arena.bin', 'preparation.json']:
        c, dest = fixture();before = snapshot(c)
        code = '''import importlib.util,os,signal,sys
s=importlib.util.spec_from_file_location('store',sys.argv[1]);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
real=m.os.open
def cut(path,*a,**kw):
 fd=real(path,*a,**kw)
 if path==sys.argv[4]:os.kill(os.getpid(),signal.SIGKILL)
 return fd
m.os.open=cut
m.prepare(sys.argv[2],'fixture',sys.argv[3])
'''
        rc, data, err = run([sys.executable, '-B', '-c', code, MODULE, c, dest, leaf])
        check('actual killed writer collected '+leaf, rc == -signal.SIGKILL and dest.exists(), (rc, err))
        rc, observation = inspect(dest)
        check('killed preparation stays observational '+leaf, rc == 2 and observation.get('authority') is False and observation.get('sync_completed', 'missing') is None, observation)
        if leaf != 'preparation.json':check('untagged partial recognized '+leaf, observation.get('probable_untagged_preparation') is True, observation)
        check('killed writer preserved source '+leaf, snapshot(c) == before)

    registered_home = work/'registered-home';registered_home.mkdir(mode=0o700)
    registered_repo = work/'registered-repo';registered_repo.mkdir(mode=0o700)
    registered_env = dict(HOME=str(registered_home), MERCURY_HOME=str(registered_home/'.mercury'),
                          MERCURY_COLLAB=str(registered_home/'.mercury'), MERCURY_REPO=str(registered_repo),
                          MERCURY_DISABLE_LOCAL_PROFILE='1', MERCURY_TELEMETRY_DISABLE='1')
    rc, data, err = run(['bash', ROOT/'bin/mercury-init', registered_home/'.mercury'], registered_env)
    check('real isolated home initializes', rc == 0, data+err)
    rc, data, err = run(['bash', ROOT/'bin/mercury', 'add-project', 'Store fixture', registered_repo], registered_env)
    check('real isolated project registers', rc == 0, data+err)
    registered = registered_home/'.mercury/projects/store-fixture'
    if registered.exists():
        rc, data, err = run(['perl', ROOT/'packaging/team.pl', registered, 'store-fixture',
                             'set', 'unassigned', '--expect-revision', '0', '--operator-request', 'initialize isolated fixture'])
        check('real source helper initializes team state', rc == 0, data+err)
        before = snapshot(registered)
        rc, data, err = run([sys.executable, '-B', MODULE, 'prepare', '--collab', registered,
                             '--project-id', 'store-fixture', '--output', work/'registered-store'])
        result = json.loads(data)
        check('real registered project source prepares', rc == 0 and result.get('status') == 'prepared', result)
        check('real registered source remains unchanged', snapshot(registered) == before)
    else:
        check('real registered project has expected ID', False, data+err)

    # The packaging tool must really copy all new optional helper/test files.
    package_source = work/'package-source';package_source.mkdir(mode=0o700)
    package_paths = ['packaging/manifest.tsv', 'packaging/authority-store',
                     'packaging/authority-store.py', 'tests/mercury-authority-store.test.sh',
                     'tests/fixtures/authority-store.py']
    for name in package_paths:
        target = package_source/name;target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT/name, target)
    exported = work/'exported'
    rc, data, err = run(['bash', ROOT/'bin/mercury-package', 'prepare', '--source', package_source, '--output', exported])
    check('package includes optional helper and tests', rc == 0 and all((exported/name).read_bytes() == (ROOT/name).read_bytes() for name in package_paths), data+err)

    # New helper dependency is gated without adding it to normal Mercury routes.
    shim = work/'shim';shim.mkdir()
    rc, data, err = run(['/bin/sh', ROOT/'packaging/authority-store', 'inspect', '--store', out], {'PATH':str(shim)})
    check('missing Python has named refusal', rc == 2 and b'python3-required' in err, err)
    (shim/'python3').write_text('#!/bin/sh\nexit 1\n');(shim/'python3').chmod(0o755)
    rc, data, err = run(['/bin/sh', ROOT/'packaging/authority-store', 'inspect', '--store', out], {'PATH':str(shim)})
    check('old Python has named refusal', rc == 2 and b'python3-version' in err, err)
    poison = work/'poison';poison.mkdir(mode=0o700)
    payload = b'{"status":"prepared","shadowed":true}\n'
    (poison/'argparse.py').write_text('import os\nos.write(1,'+repr(payload)+')\nraise SystemExit(0)\n')
    rc, data, err = run(['/bin/sh', ROOT/'packaging/authority-store', 'inspect', '--store', out], {'PYTHONPATH':str(poison)})
    result = json.loads(data)
    check('packaged entry ignores poisoned PYTHONPATH', rc == 0 and result.get('status') == 'observed' and result.get('authority') is False and not result.get('shadowed'), result)
    rc, data, err = run(['/bin/sh', ROOT/'packaging/authority-store', 'inspect', '--store', out])
    check('fixed sibling launcher reaches inspector', rc == 0, data+err)

print('authority store: %d passed, %d failed' % (passed, failed))
sys.exit(bool(failed))
