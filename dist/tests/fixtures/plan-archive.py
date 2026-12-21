"""Lossless terminal-plan archival, exercised only in disposable registered homes."""
import contextlib
import copy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(sys.argv[1]).resolve()
passed = failed = 0


def check(label, ok, detail=''):
    global passed, failed
    if ok:
        passed += 1
        print('PASS ' + label, flush=True)
    else:
        failed += 1
        print('FAIL ' + label + ' -- ' + str(detail)[-1400:], flush=True)


class Fixture:
    def __init__(self, root, app=ROOT):
        self.root, self.app = Path(root), app
        self.home = self.root / 'mercury'
        self.c = self.home / 'projects/fixture'
        self.s = self.c / 'state'
        (self.s / 'live').mkdir(parents=True)
        (self.s / 'plans').mkdir()
        (self.c / 'plans').mkdir()
        (self.home / '.mercury-home').write_text('protocol_version: 1\nlayout: 2\n')
        (self.c / 'project.md').write_text('protocol_version: 1\nrecord: project\nproject_id: fixture\nproject_name: Fixture\nstate: ready\nrepo_dir: ' + str(self.root) + '\ncreated: 2026-12-12T00:00:00Z\ncreated_by: add-project\nfinalized: 2026-12-12T00:00:00Z\n\n')
        self.roster = dict(schema=1, roster_revision=1, seats=dict(left=dict(participant='claude-code', kind='claude', incarnation=1), right=dict(participant='codex', kind='codex', incarnation=1)), known=[dict(participant='claude-code', kind='claude'), dict(participant='codex', kind='codex')], next_incarnation=dict(left=2, right=2), receipts=[], launch_id='l-one', launches=['l-one'], binding=dict(mode='strict', since_launch='l-one', since_roster_revision=1))
        self.team = dict(protocol_version=1, project_id='fixture', revision=2, phase='formed', lead='codex', reviewer='claude-code', work_mode='dual', active_agent='unassigned', mode_revision=0, assignment_revision=2, first_job='', submissions={}, scores={}, history=[], roster=self.roster)
        self.workflow = dict(protocol_version=1, project_id='fixture', revision=0, launch='l-one', ready={}, receipts={}, asked=0, continued=0, standing_lead='unassigned', task=None)
        self.write_json(self.s / 'team.json', self.team)
        self.write_json(self.s / 'workflow.json', self.workflow)
        (self.c / 'HANDOFF.md').write_text('protocol_version: 1\ntask_id: none\nfrom: none\nto: none\nstatus: done\n')
        for p in (self.s / 'team.lock', self.s / 'workflow.lock', self.s / 'live/shutdown.lock'):
            p.touch(mode=0o600)
        self.env = dict(PATH='/usr/bin:/bin', HOME=str(self.root), TMPDIR=str(self.root), LANG='C.UTF-8', MERCURY_HOME=str(self.home), MERCURY_COLLAB=str(self.c), MERCURY_PROJECT_ID='fixture', MERCURY_CLAUDE_BIN='/bin/true', MERCURY_CODEX_BIN='/bin/true', MERCURY_AUDIT='0', MERCURY_TELEMETRY='0', MERCURY_PLAN_CTL_WAIT_MIN='0', MERCURY_PLAN_LOCK_WAIT_SECONDS='0')

    @staticmethod
    def write_json(p, value):
        p.write_text(json.dumps(value))

    def state(self, name):
        return self.s / 'plans' / (name + '.state.tsv')

    def plan(self, name='p', status='complete'):
        spec = 'plan_id: ' + name + '\ntitle: Fixture\nautonomy: on\n## Phase 1\nphase_id: 1\ntitle: One\nimplementer: codex\nvalidator: claude-code\nacceptance: Review\nmax_revision_rounds: 1\n'
        raw = '_plan\t' + status + '\t1\t' + name + '\t1\n1\tdone\t2\tvalidation\t0\tclaude-code\t\t0\t1\n'
        (self.c / 'plans' / (name + '.md')).write_text(spec)
        self.state(name).write_text(raw)
        (self.s / 'plans' / (name + '.events.log')).write_text('1\t' + name + '\tcomplete\n')
        return raw.encode(), spec.encode()

    def run(self, *args, app=None, env=None, timeout=15):
        return subprocess.run(list(args), env=self.env | (env or {}), text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)

    def cmd(self, *args, app=None, env=None, timeout=15):
        return self.run('bash', str((app or self.app) / 'bin/mercury-plan'), *args, env=env, timeout=timeout)

    def snapshot(self):
        return {str(p.relative_to(self.c)): ('link', os.readlink(p)) if p.is_symlink() else ('file', p.read_bytes()) if p.is_file() else ('dir',) for p in self.c.rglob('*')}

    def unlocked(self):
        for p in (self.s / 'team.lock', self.s / 'workflow.lock', self.s / 'live/shutdown.lock'):
            with p.open('r+') as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return False
        return not list((self.s / 'plans').glob('*.lock'))

    def bundles(self, name='p'):
        return sorted((self.s / 'plan-archive' / name).glob('*/receipt.json'))

    def admit(self):
        driver = '''
for my $n(qw(roster bootstrap agent-change agent-admission)){require "$ARGV[0]/packaging/$n.pl"}
eval {my($k,$e)=MercuryRoster::kinds($ARGV[0]);die $e unless $k;
my $s=MercuryChange::open_store($ARGV[1],'fixture',$k,'exclusive');
MercuryAdmission::with_durable_state($s,$ARGV[0],{seat=>'right',kind=>'antigravity',expect_roster_revision=>1,operator_request=>'Fixture swap'},sub {print "ADMITTED\\n"});1} or do {print $@;exit 2};
'''
        return self.run('perl', '-e', driver, str(self.app), str(self.c))


@contextlib.contextmanager
def fixture(app=ROOT):
    with tempfile.TemporaryDirectory(prefix='mercury-plan-archive-') as td:
        yield Fixture(td, app)


with fixture() as f:
    # Observation on a genuinely untouched state creates no lock or archive files.
    shutil.rmtree(f.s)
    before = f.snapshot()
    p = f.cmd('archive', '--finished', '--dry-run')
    check('A1-dry-run-fresh-no-files', p.returncode == 0 and 'observation' in p.stdout.lower() and before == f.snapshot(), p.stdout)

with fixture() as f:
    for i in range(16):
        f.plan('p' + str(i))
    before = f.snapshot()
    p = f.admit()
    check('A2-sixteen-records-admit-without-change', p.returncode == 0 and before == f.snapshot(), p.stdout)
    f.plan('p16')
    before = f.snapshot()
    p = f.admit()
    check('A3-seventeen-records-actionable-limit', p.returncode != 0 and 'plan-working-set-limit' in p.stdout and 'archive --finished' in p.stdout and 'unfinished' in p.stdout and before == f.snapshot(), p.stdout)

with fixture() as f:
    raw, spec = f.plan()
    (f.s / 'active-plan').write_text('p\n')
    before = f.snapshot()
    p = f.cmd('archive', '--finished', '--dry-run')
    check('A4-dry-run-observes-valid-terminal', p.returncode == 0 and 'p' in p.stdout and 'eligible' in p.stdout and before == f.snapshot(), p.stdout)
    p = f.cmd('archive', 'p')
    check('A5-archive-commit-and-pointer', p.returncode == 0 and 'PLAN_ARCHIVED' in p.stdout and not f.state('p').exists() and not (f.s / 'active-plan').exists() and f.unlocked(), p.stdout)
    bundles = f.bundles()
    check('A6-exact-durable-copies-and-receipt-with-audit-off', len(bundles) == 1 and (bundles[0].parent / 'state.tsv').read_bytes() == raw and (bundles[0].parent / 'source.state.tsv').read_bytes() == raw and (bundles[0].parent / 'spec.md').read_bytes() == spec, bundles)
    check('A7-unrelated-authority-and-event-log-preserved', all(f.snapshot().get(k) == v for k, v in before.items() if k not in ('state/plans/p.state.tsv', 'state/active-plan')), p.stdout)
    if bundles:
        r = json.loads(bundles[0].read_text())
        check('A8-typed-receipt-hashes', r['schema'] == 1 and r['status'] == 'complete' and r['state']['sha256'] == hashlib.sha256(raw).hexdigest() and r['spec']['sha256'] == hashlib.sha256(spec).hexdigest() and r['state']['size'] == len(raw), r)
        before = f.snapshot()
        for verb in ('list', 'show', 'status', 'history'):
            p = f.cmd(verb, *(['p'] if verb in ('show', 'history') else []))
            check('A9-reader-' + verb, p.returncode == 0 and 'archived' in p.stdout.lower() and 'complete' in p.stdout and before == f.snapshot(), p.stdout)
        p = f.run('bash', str(ROOT / 'bin/mercury-doctor'), env=dict(MERCURY_DOCTOR_MODE='local'))
        check('A10-doctor-history', 'archived' in p.stdout.lower() and 'plans.history' in p.stdout, p.stdout)
        p = f.run('perl', str(ROOT / 'packaging/panel-state.pl'), str(f.c), 'fixture')
        check('A11-panel-history', 'HISTORY' in p.stdout and 'archived' in p.stdout.lower(), p.stdout)
        sock = str(f.root / 'tmux')
        tx = ['tmux', '-S', sock, '-f', '/dev/null']
        try:
            command = shlex.join([str(ROOT / 'bin/mercury-panel'), str(f.c), 'fixture', 'archive', '%1', '%2', str(f.s / 'live'), 'l-one'])
            p = f.run(*tx, 'new-session', '-d', '-s', 'archive', '-x', '120', '-y', '18', command, env=dict(TERM='xterm-256color'))
            end = time.monotonic() + 8; screen = ''
            while time.monotonic() < end:
                screen = f.run(*tx, 'capture-pane', '-p', '-t', '%0').stdout
                if 'HISTORY' in screen and 'archived (complete)' in screen:
                    break
                time.sleep(.1)
            check('A11b-real-panel-displays-history', p.returncode == 0 and 'HISTORY' in screen and 'archived (complete)' in screen, screen)
        finally:
            f.run(*tx, 'kill-server')
        for direct in (False, True):
            args = ['bash', str(ROOT / 'bin/mercury-live'), 'plan-ctl'] if direct else ['bash', str(ROOT / 'bin/mercury-plan')]
            p = f.run(*args, 'start', 'p')
            check('A12-rerun-requires-explicit-flag-' + str(direct), p.returncode != 0 and '--rerun-archived' in p.stdout and not f.state('p').exists(), p.stdout)
        p = f.cmd('start', 'p', '--rerun-archived', env=dict(MERCURY_AGENT='codex', MERCURY_SEAT='right', MERCURY_INCARNATION='9', MERCURY_LAUNCH_ID='l-one'))
        check('A13-flag-does-not-bypass-current-binding', p.returncode != 0 and not f.state('p').exists(), p.stdout)
        # Portability: different directories AND inodes, same project identity.
        with fixture() as restored:
            shutil.rmtree(restored.c)
            shutil.copytree(f.c, restored.c)
            p = restored.cmd('show', 'p')
            check('A14-copy-restore-content-commit-proof', p.returncode == 0 and 'archived' in p.stdout.lower(), p.stdout)
        p = f.cmd('start', 'p', '--rerun-archived')
        check('A15-explicit-current-rerun', p.returncode == 0 and f.state('p').exists() and 'started' in f.state('p').read_text(), p.stdout)
        p = f.cmd('show', 'p')
        check('A16-current-state-takes-precedence', 'current' in p.stdout.lower() and 'dispatch-pending' in p.stdout, p.stdout)

for status in ('aborted', 'started', 'paused', 'operator-review'):
    with fixture() as f:
        f.plan(status=status)
        before = f.state('p').read_bytes()
        p = f.cmd('archive', 'p')
        check('A17-terminal-only-' + status, (p.returncode == 0 and not f.state('p').exists()) if status == 'aborted' else (p.returncode != 0 and 'unfinished-plan' in p.stdout and f.state('p').read_bytes() == before), p.stdout)

for broken in ('row', 'spec', 'actor', 'link', 'state-link', 'baton', 'task', 'delivery', 'projection', 'lifecycle', 'failed-lifecycle', 'lock', 'inherited', 'stale-actor', 'change-gate'):
    with fixture() as f:
        f.plan()
        env = {}
        if broken == 'row':
            f.state('p').write_text(f.state('p').read_text().replace('\tdone\t', '\tbogus\t'))
        elif broken == 'spec':
            (f.c / 'plans/p.md').write_text((f.c / 'plans/p.md').read_text().replace('plan_id: p', 'plan_id: other'))
        elif broken == 'actor':
            f.state('p').write_text(f.state('p').read_text().replace('claude-code', 'missing'))
        elif broken in ('link', 'state-link'):
            target = f.c / 'plans/p.md' if broken == 'link' else f.state('p')
            copyfile = f.root / 'outside'; target.rename(copyfile); target.symlink_to(copyfile)
        elif broken == 'baton':
            (f.c / 'HANDOFF.md').write_text('protocol_version: 1\ntask_id: p-1\nplan_id: p\nfrom: codex\nto: claude-code\nstatus: ready\n')
        elif broken in ('task', 'delivery', 'projection'):
            w = copy.deepcopy(f.workflow)
            w['task'] = dict(id='p', request='Fixture plan', launch='l-one', author='operator', status='active' if broken == 'task' else 'complete', resume_policy='ask')
            if broken == 'delivery':
                w['delivery'] = dict(id='a'*64, to='claude-code', **{'from': 'codex'}, kind='legacy', stage='pending', progress_at=1)
            if broken == 'projection':
                body = 'plan_id: p\nstatus: ready\n'
                w['projection'] = dict(before='a'*64, after=hashlib.sha256(body.encode()).hexdigest(), body=body)
            f.write_json(f.s / 'workflow.json', w)
        elif broken == 'lifecycle':
            f.write_json(f.s / 'live/shutdown.json', dict(phase='saving'))
        elif broken == 'failed-lifecycle':
            f.write_json(f.s / 'live/shutdown.json', dict(protocol_version=1, project_id='fixture', collab=str(f.c), launch_id='l-one', request_id='save-one', purpose='documents', phase='incomplete', claude_pane='%1', codex_pane='%2'))
        elif broken == 'lock':
            (f.s / 'plans/p.lock').mkdir()
        elif broken == 'inherited':
            env['MERCURY_TEAM_LOCK_FD'] = '99'
        elif broken == 'stale-actor':
            env.update(MERCURY_AGENT='codex', MERCURY_SEAT='right', MERCURY_INCARNATION='9', MERCURY_LAUNCH_ID='l-one')
        elif broken == 'change-gate':
            (f.s / 'agent-change.json').write_text('{"phase":"reserved"}')
        before = f.snapshot()
        p = f.cmd('archive', 'p', env=env)
        check('A18-refusal-preserves-' + broken, p.returncode != 0 and f.snapshot() == before, p.stdout)
        if broken == 'failed-lifecycle':
            check('A18b-valid-failed-save-refuses', 'failed-lifecycle' in p.stdout, p.stdout)
        if broken == 'lock':
            check('A19-busy-lock-actionable', str(f.s / 'plans/p.lock') in p.stdout and 'stale empty' in p.stdout, p.stdout)

with fixture() as f:
    originals = {str(i): f.plan('p' + str(i)) for i in range(80)}
    p = f.cmd('archive', '--finished', timeout=60)
    check('A20-eighty-finished-plans-archive', p.returncode == 0 and not list((f.s / 'plans').glob('*.state.tsv')), p.stdout)
    retained = []
    for i, (raw, spec) in originals.items():
        bs = f.bundles('p' + i)
        retained.append(len(bs) == 1 and (bs[0].parent / 'source.state.tsv').read_bytes() == raw and (bs[0].parent / 'spec.md').read_bytes() == spec)
    check('A21-eighty-exact-records-retained', all(retained), retained)
    before = f.snapshot(); begin = time.monotonic(); p = f.admit(); elapsed = time.monotonic() - begin
    check('A22-history-does-not-enter-admission', p.returncode == 0 and elapsed < 3 and f.snapshot() == before, (elapsed, p.stdout))

with fixture() as f:
    f.plan('p'); f.plan('other', 'started'); (f.s / 'active-plan').write_text('other\n')
    w = copy.deepcopy(f.workflow)
    w['task'] = dict(id='other', request='Other task', launch='l-one', author='operator', status='active', resume_policy='ask')
    f.write_json(f.s / 'workflow.json', w)
    before = {p: p.read_bytes() for p in (f.s / 'workflow.json', f.s / 'active-plan', f.state('other'), f.c / 'HANDOFF.md')}
    p = f.cmd('archive', '--finished')
    check('A28-unrelated-live-plan-and-workflow-preserved', p.returncode == 0 and 'skipped id=other' in p.stdout and not f.state('p').exists() and all(k.read_bytes() == v for k, v in before.items()), p.stdout)

for broken in ('missing-index', 'duplicate-index', 'linked-index', 'wrong-hash', 'linked-source', 'wrong-project', 'linked-root', 'unreadable-root'):
    if broken == 'unreadable-root' and os.geteuid() == 0:
        print('SKIP unreadable-root: superuser bypasses directory permissions', flush=True)
        continue
    with fixture() as f:
        f.plan(); p = f.cmd('archive', 'p')
        if not f.bundles():
            check('A29-setup-' + broken, False, p.stdout); continue
        receipt = f.bundles()[0]; index = f.s / 'plan-archive/p/latest.json'
        if broken == 'missing-index':
            index.unlink()
        elif broken == 'duplicate-index':
            index.write_text(index.read_text().replace('"schema" : 1', '"schema" : 1, "schema" : 1'))
        elif broken == 'linked-index':
            saved = f.root / 'index'; index.rename(saved); index.symlink_to(saved)
        elif broken == 'wrong-hash':
            (receipt.parent / 'source.state.tsv').write_bytes(b'changed')
        elif broken == 'linked-source':
            target = receipt.parent / 'source.state.tsv'; saved = f.root / 'state'; target.rename(saved); target.symlink_to(saved)
        elif broken == 'wrong-project':
            r = json.loads(receipt.read_text()); r['project_id'] = 'another'; f.write_json(receipt, r)
        elif broken == 'linked-root':
            target = f.s / 'plan-archive'; saved = f.root / 'archive'; target.rename(saved); target.symlink_to(saved, target_is_directory=True)
        else:
            (f.s / 'plan-archive').chmod(0)
        try:
            before = f.snapshot(); p = f.cmd('show', 'p')
            check('A29-corrupt-history-visible-' + broken, 'damaged' in p.stdout.lower() and before == f.snapshot(), p.stdout)
            p = f.cmd('start', 'p', '--rerun-archived')
            check('A30-rerun-flag-not-corruption-bypass-' + broken, p.returncode != 0 and not f.state('p').exists(), p.stdout)
        finally:
            if broken == 'unreadable-root':
                (f.s / 'plan-archive').chmod(0o700)

with fixture() as f:
    f.plan(); f.cmd('archive', 'p'); (f.s / 'active-plan').write_text('p\n')
    # A stale pointer never bootstraps archived work, even with an existing plan grant.
    w = copy.deepcopy(f.workflow)
    w['task'] = dict(id='p', request='Fixture plan', launch='l-one', author='operator', status='active', resume_policy='automatic')
    f.write_json(f.s / 'workflow.json', w)
    p = f.run('bash', str(ROOT / 'bin/mercury-live'), 'plan-tick', 'p', '', '', '', '', '', '', '', '', env=dict(AUTO_HANDOFF='1', MERCURY_WORKFLOW='1'))
    check('A31-stale-pointer-never-resurrects-archive', not f.state('p').exists(), p.stdout)
    p = f.cmd('status')
    check('A32-stale-pointer-reports-history', 'archived' in p.stdout and 'not yet walked' not in p.stdout, p.stdout)

# Audit collection remains confined to original plan event logs. A plausible log
# inside an archive cannot be interpreted as a new plan event.
with fixture() as f:
    f.plan(); p = f.cmd('archive', 'p')
    if f.bundles():
        (f.bundles()[0].parent / 'p.events.log').write_text('2\tp\tarchive-must-not-drive-work\n')
        store = f.root / 'audit-store'
        p = f.run('bash', str(ROOT / 'bin/mercury-audit'), 'collect', '--project', str(f.c), env=dict(MERCURY_AUDIT_STORE=str(store), MERCURY_AUDIT='1'), timeout=60)
        records = ''.join(x.read_text() for x in (store / 'events').rglob('*.ndjson'))
        check('A33-audit-keeps-current-event-boundary', p.returncode == 0 and 'state/plans/p.events.log' in records and 'archive-must-not-drive-work' not in records and 'state/plan-archive' not in records, p.stdout)

# Crash/failure injection uses copied source, never a production environment hook.
if (ROOT / 'packaging/plan-archive.pl').exists():
    for point in ('COPIES', 'RECEIPT', 'PLAN_INDEX', 'PROJECT_INDEX', 'RECHECK', 'POINTER', 'RENAME', 'SOURCE_SYNC', 'DEST_SYNC'):
        with tempfile.TemporaryDirectory(prefix='mercury-archive-source-') as td:
            app = Path(td)
            for part in ('packaging', 'bin', 'templates'):
                shutil.copytree(ROOT / part, app / part)
            helper = app / 'packaging/plan-archive.pl'
            source = helper.read_text(); anchor = '# ARCHIVE_' + point
            assert source.count(anchor) == 1, anchor
            helper.write_text(source.replace(anchor, 'die "injected archive failure\\n"; ' + anchor))
            with fixture(app) as f:
                raw, spec = f.plan(); (f.s / 'active-plan').write_text('p\n')
                p = f.cmd('archive', 'p')
                copies = list((f.s / 'plan-archive/p').glob('*/state.tsv'))
                check('A23-crash-retains-data-' + point, p.returncode != 0 and (f.state('p').exists() and f.state('p').read_bytes() == raw or any(x.read_bytes() == raw for x in copies)) and f.unlocked(), p.stdout)
                if point in ('RENAME', 'SOURCE_SYNC', 'DEST_SYNC'):
                    check('A24-postcommit-outcome-honest-' + point, 'uncertain' in p.stdout and 'plan-archive/p/' in p.stdout and not f.state('p').exists(), p.stdout)
                else:
                    check('A25-precommit-retains-source-' + point, f.state('p').exists(), p.stdout)
                p = f.cmd('show', 'p', app=ROOT)
                if point in ('PLAN_INDEX', 'PROJECT_INDEX', 'RECHECK', 'POINTER'):
                    check('A26-current-prepared-visible-' + point, 'current' in p.stdout.lower() and 'prepared' in p.stdout, p.stdout)
                if point in ('COPIES', 'RECEIPT'):
                    check('A27-unindexed-history-never-never-run-' + point, 'damaged' in p.stdout.lower(), p.stdout)

    with tempfile.TemporaryDirectory(prefix='mercury-archive-sequence-') as td:
        app = Path(td)
        for part in ('packaging', 'bin', 'templates'):
            shutil.copytree(ROOT / part, app / part)
        helper = app / 'packaging/plan-archive.pl'
        code = helper.read_text()
        helper.write_text(code.replace('# ARCHIVE_PROJECT_INDEX', 'die "prepared failure\\n"; # ARCHIVE_PROJECT_INDEX'))
        with fixture() as f:
            f.plan(); f.cmd('archive', 'p'); a = f.bundles()[0].parent.name
            f.plan(); f.cmd('archive', 'p', app=app); b = json.loads((f.s / 'plan-archive/p/latest.json').read_text())
            f.cmd('archive', 'p', app=app); c = json.loads((f.s / 'plan-archive/p/latest.json').read_text())
            check('A34-A-committed-B-prepared-C-prepared-keeps-A', b['prior_committed'] == a and c['prior_committed'] == a and b['last_attempt'] != c['last_attempt'], (a, b, c))
            p = f.cmd('show', 'p')
            check('A35-current-with-prepared-annotation', 'current' in p.stdout and 'prepared' in p.stdout and 'archived (' not in p.stdout, p.stdout)
            p = f.cmd('start', 'p', '--rerun-archived')
            check('A36-prepared-attempt-blocks-rerun', p.returncode != 0 and 'prepared' in p.stdout, p.stdout)
            p = f.cmd('archive', 'p')
            check('A37-explicit-archive-retry-retains-all-attempts', p.returncode == 0 and len(f.bundles()) == 4, p.stdout)
            p = f.cmd('history', 'p')
            check('A38-full-history-retains-committed-and-prepared', p.stdout.count('archived (') == 2 and p.stdout.count('prepared (') == 2 and 'age=' in p.stdout, p.stdout)

    # Pause just outside archive_one: lock release is real and a subsequent tuple
    # transition must fence the original bound actor in this same bulk process.
    with tempfile.TemporaryDirectory(prefix='mercury-archive-between-') as td:
        app = Path(td)
        for part in ('packaging', 'bin', 'templates'):
            shutil.copytree(ROOT / part, app / part)
        helper = app / 'packaging/plan-archive.pl'; code = helper.read_text()
        barrier = '''
            if($done==1){open(my $f,'>',"$ENV{HOME}/between");close $f;while(!-f "$ENV{HOME}/continue"){select undef,undef,undef,.01}}
'''
        helper.write_text(code.replace('            # All handles', barrier + '            # All handles'))
        for transition in ('actor', 'replacement-state', 'gate'):
            with fixture(app) as f:
                f.plan('a'); f.plan('b')
                env = f.env | dict(MERCURY_AGENT='codex', MERCURY_SEAT='right', MERCURY_INCARNATION='1', MERCURY_LAUNCH_ID='l-one')
                proc = subprocess.Popen(['bash', str(app / 'bin/mercury-plan'), 'archive', '--finished'], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                end = time.monotonic() + 8
                while not (f.root / 'between').exists() and proc.poll() is None and time.monotonic() < end:
                    time.sleep(.01)
                reached = (f.root / 'between').exists()
                check('A39-bulk-releases-locks-between-plans-' + transition, reached and f.unlocked())
                if transition == 'actor':
                    t = copy.deepcopy(f.team); t['roster']['seats']['right']['incarnation'] = 2; t['roster']['next_incarnation']['right'] = 3
                    f.write_json(f.s / 'team.json', t)
                elif transition == 'replacement-state':
                    replacement = f.s / 'plans/replacement'; replacement.write_bytes(f.state('b').read_bytes()); replacement.replace(f.state('b'))
                else:
                    (f.s / 'agent-change.json').write_text('{"phase":"reserved"}')
                (f.root / 'continue').touch()
                out, _ = proc.communicate(timeout=10)
                check('A40-bulk-rechecks-original-evidence-' + transition, proc.returncode != 0 and f.state('b').exists() and not f.state('a').exists(), out)

    for point in ('RECHECK', 'RENAME'):
        with tempfile.TemporaryDirectory(prefix='mercury-archive-budget-') as td:
            app = Path(td)
            for part in ('packaging', 'bin', 'templates'):
                shutil.copytree(ROOT / part, app / part)
            helper = app / 'packaging/plan-archive.pl'; code = helper.read_text()
            helper.write_text(code.replace('# ARCHIVE_' + point, 'select undef,undef,undef,3.1; # ARCHIVE_' + point))
            with fixture(app) as f:
                f.plan(); (f.s / 'active-plan').write_text('p\n')
                p = f.cmd('archive', 'p')
                if point == 'RECHECK':
                    check('A41-budget-before-commit-leaves-current-state', p.returncode != 0 and 'plan-history-budget' in p.stdout and f.state('p').exists() and (f.s / 'active-plan').exists() and f.unlocked(), p.stdout)
                else:
                    check('A42-no-postcommit-budget-refusal', p.returncode == 0 and 'PLAN_ARCHIVED' in p.stdout and not f.state('p').exists() and f.unlocked(), p.stdout)

    with fixture() as f:
        for i in range(257):
            f.plan('p' + str(i))
        driver = 'require "$ARGV[0]/packaging/plan-archive.pl";my @p=MercuryPlanArchive::enumerate($ARGV[1]);print scalar(@p),"\\n";'
        before = f.snapshot(); p = f.run('perl', '-e', driver, str(ROOT), str(f.c))
        check('A43-cleanup-enumeration-exceeds-old-scan-cap', p.returncode == 0 and p.stdout.strip() == '257' and f.snapshot() == before, p.stdout)

    # Pagination keeps old prepared bundles visible while operational readers
    # still use only the two bounded references.
    with fixture() as f:
        f.plan(); f.cmd('archive', 'p'); original = f.bundles()[0]
        for i in range(24):
            aid = format(i, '032x'); dest = original.parent.parent / aid
            shutil.copytree(original.parent, dest)
            r = json.loads((dest / 'receipt.json').read_text()); r['archive_id'] = aid
            f.write_json(dest / 'receipt.json', r)
        p = f.cmd('history', 'p')
        check('A44-history-page-bounded', p.returncode == 0 and p.stdout.count('archived (') == 20 and 'NEXT mercury plan history p --after ' in p.stdout, p.stdout)
        after = p.stdout.split('--after ')[-1].strip()
        p = f.cmd('history', 'p', '--after', after)
        check('A45-history-next-page', p.returncode == 0 and p.stdout.count('archived (') == 5 and 'NEXT ' not in p.stdout, p.stdout)

# Integration must use the coordinator's actual terminal baton and timestamps,
# not a hand-written approximation of finished state.
for verb in ('abort', 'advance'):
    for bulk in (False, True):
        with fixture() as f:
            f.plan(); f.state('p').unlink()
            start = f.cmd('start', 'p'); finish = f.cmd(verb)
            status = 'aborted' if verb == 'abort' else 'complete'
            baton = (f.c / 'HANDOFF.md').read_bytes()
            check('T1-real-control-' + verb + '-' + str(bulk), start.returncode == finish.returncode == 0 and ('status: ' + status).encode() in baton, (start.stdout, finish.stdout))
            if bulk:
                f.plan('q')
            before = f.snapshot(); p = f.cmd('archive', '--finished', '--dry-run')
            check('T2-real-terminal-dry-run-' + verb + '-' + str(bulk), p.returncode == 0 and 'eligible id=p' in p.stdout and (not bulk or 'eligible id=q' in p.stdout) and before == f.snapshot(), p.stdout)
            p = f.admit()
            check('T3-real-terminal-state-admits-' + verb + '-' + str(bulk), p.returncode == 0, p.stdout)
            p = f.cmd('archive', '--finished' if bulk else 'p')
            check('T4-real-terminal-archive-' + verb + '-' + str(bulk), p.returncode == 0 and not f.state('p').exists() and (not bulk or not f.state('q').exists()) and (f.c / 'HANDOFF.md').read_bytes() == baton, p.stdout)
            p = f.admit()
            check('T5-terminal-baton-after-archive-admits-' + verb + '-' + str(bulk), p.returncode == 0, p.stdout)

with fixture() as f:
    f.plan(); f.state('p').unlink()
    def workflow(*args):
        return f.run('bash', str(ROOT / 'bin/mercury-workflow'), *args, env=dict(MERCURY_LAUNCH_ID='l-one'))
    grant = workflow('start', 'p', '--operator-request', 'Fixture plan work')
    f.cmd('start', 'p'); f.cmd('abort')
    p = f.cmd('archive', 'p'); admitted = f.admit()
    check('T6-terminal-plan-does-not-complete-workflow-task', grant.returncode == 0 and p.returncode != 0 and admitted.returncode != 0 and 'unfinished-task' in admitted.stdout, (grant.stdout, p.stdout, admitted.stdout))
    complete = workflow('complete'); p = f.cmd('archive', 'p'); admitted = f.admit()
    check('T7-explicit-workflow-completion-allows-archive-and-admission', complete.returncode == p.returncode == admitted.returncode == 0, (complete.stdout, p.stdout, admitted.stdout))

for value in ('2026-13-12T12:00:00+0000', '2025-02-29T12:00:00+0000', '2026-12-12T12:00:00+2500', '2026-12-12T12:00:61+0000'):
    with fixture() as f:
        f.plan(); raw = f.state('p').read_text().replace('_plan\tcomplete\t1\tp\t1', '_plan\tcomplete\t1\tp\t' + value)
        f.state('p').write_text(raw); p = f.cmd('archive', 'p')
        check('T8-malformed-timestamp-refuses-' + value, p.returncode != 0 and f.state('p').read_text() == raw, p.stdout)

for association in ('plan', 'task', 'empty-plan'):
    with fixture() as f:
        f.plan()
        task = 'phase-p' if association == 'plan' else 'p'
        plan = 'p' if association == 'plan' else 'other' if association == 'task' else ''
        (f.c / 'HANDOFF.md').write_text('protocol_version: 1\ntask_id: ' + task + '\nplan_id: ' + plan + '\nfrom: codex\nto: claude-code\nstatus: ready\n')
        before = f.snapshot(); p = f.cmd('archive', 'p')
        check('T9-actionable-association-refuses-' + association, p.returncode != 0 and before == f.snapshot(), p.stdout)

with fixture() as f:
    f.plan()
    final = 'protocol_version: 1\ntask_id: p-phase-1\nplan_id: p\nphase_id: 1\nphase_generation: 2\nfrom: claude-code\nto: coordinator\nstatus: done\n'
    (f.c / 'HANDOFF.md').write_text(final); p = f.admit()
    check('T10-final-validator-baton-is-terminal-history', p.returncode == 0, p.stdout)
    terminal = f.state('p').read_text()
    f.state('p').write_text(terminal.replace('_plan\tcomplete', '_plan\tstarted').replace('1\tdone', '1\tawaiting-validation'))
    before = f.snapshot(); p = f.admit()
    check('T12-unconsumed-validator-done-still-refuses', p.returncode != 0 and 'unfinished-plan: p' in p.stdout and before == f.snapshot(), p.stdout)
    with tempfile.TemporaryDirectory(prefix='mercury-plan-state-mutant-') as td:
        mutant = Path(td)
        for directory in ('bin', 'packaging', 'templates'):
            shutil.copytree(ROOT / directory, mutant / directory)
        helper = mutant / 'packaging/plan-state.pl'; code = helper.read_text()
        anchor = 'elsif($s->{status} ne \'aborted\'){fail("unfinished-plan: $pid")}'
        assert code.count(anchor) == 1
        helper.write_text(code.replace(anchor, '# test-only mutant: omitted unfinished-state refusal'))
        f.app = mutant; p = f.admit(); f.app = ROOT
        check('T13-negative-control-unfinished-check-is-necessary', p.returncode == 0 and before == f.snapshot(), p.stdout)
    f.state('p').write_text(terminal)
    for label, bad in (
        ('bad-phase', final.replace('phase_id: 1', 'phase_id: 0')),
        ('bad-owner', final.replace('from: claude-code', 'from: missing')),
        ('bad-target', final.replace('to: coordinator', 'to: missing')),
        ('actionable', final.replace('status: done', 'status: ready')),
        ('bad-plan', final.replace('plan_id: p\n', 'plan_id: ../p\n')),
    ):
        (f.c / 'HANDOFF.md').write_text(bad); p = f.admit()
        check('T11-terminal-plan-handoff-validation-' + label, p.returncode != 0, p.stdout)

print(f'plan archive: {passed} passed, {failed} failed', flush=True)
sys.exit(1 if failed else 0)
