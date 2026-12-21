"""Refusal-only project format boundary; all state and commands are disposable."""
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time

src = Path(sys.argv[1]).resolve()
passed = failed = 0


def check(label, ok, detail=''):
    global passed, failed
    if ok:
        passed += 1
        print('PASS ' + label, flush=True)
    else:
        failed += 1
        print('FAIL ' + label + ' -- ' + str(detail)[-900:], flush=True)


with tempfile.TemporaryDirectory(prefix='mercury-format-') as td:
    root = Path(td).resolve()
    (root/'home').mkdir()
    (root/'tmp').mkdir()
    base = dict(HOME=str(root/'home'), TMPDIR=str(root/'tmp'), PATH='/usr/bin:/bin',
                LANG='C', LC_ALL='C', PYTHONDONTWRITEBYTECODE='1')
    seq = 0

    def run(argv, extra=None, fds=()):
        p = subprocess.Popen(list(map(str, argv)), env={**base, **(extra or {})},
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             start_new_session=True, pass_fds=fds, text=True)
        try:
            out, err = p.communicate(timeout=12)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.communicate()
            raise AssertionError('owned fixture helper timed out: ' + str(argv[:3]))
        return subprocess.CompletedProcess(argv, p.returncode, out, err)

    def fixture(state=True):
        global seq
        seq += 1
        c = root/('p' + str(seq))/'fixture'
        c.mkdir(parents=True)
        if state:
            (c/'state').mkdir()
        return c

    def snapshot(c):
        return {str(f.relative_to(c)): ('link', os.readlink(f)) if f.is_symlink()
                else ('file', f.read_bytes()) if f.is_file() else ('dir',) if f.is_dir() else ('special',)
                for f in c.rglob('*')}

    def gate(c, extra=None):
        return run(['perl', '-e', 'require $ARGV[0]; MercuryProjectFormat::assert_legacy({collab=>$ARGV[1],project_id=>"fixture"}); print "legacy\\n";',
                    src/'packaging/project-format.pl', c], extra)

    def header(c, raw):
        (c/'project.md').write_bytes(raw)

    def anchor(c, kind):
        s = c/'state'
        if kind == 'record':
            header(c, b'state: ready\nauthority_format: root\n\n')
        elif kind == 'record-empty':
            header(c, b'authority_format:\n\n')
        elif kind == 'record-duplicate':
            header(c, b'state: ready\nauthority_format: legacy\nauthority_format: root\n\n')
        elif kind == 'authority-dir':
            (s/'authority').mkdir()
        elif kind == 'authority-file':
            (s/'authority').write_bytes(b'')
        elif kind == 'authority-link':
            (s/'authority').symlink_to(c/'missing')
        elif kind == 'marker-dir':
            (s/'authority-format.json').mkdir()
        elif kind == 'marker-link':
            (s/'authority-format.json').symlink_to(c/'missing')
        elif kind == 'marker-fifo':
            os.mkfifo(s/'authority-format.json')
        else:
            (s/'authority-format.json').write_bytes(b'' if kind == 'marker-empty' else b'{"unknown":')

    def route(c, name, extra=None):
        child = ['sh', '-c', 'printf ran > "$1/child-ran"', '_', c]
        if name in ('unbound', 'bound', 'try'):
            args = ['perl', src/'packaging/bound-exec.pl']
            if name == 'try':
                args += ['--try']
            env = dict(MERCURY_AGENT='codex', MERCURY_LAUNCH_ID='l-one') if name == 'bound' else {}
            return run(args + [c, '--'] + child, {**env, **(extra or {})})
        if name == 'exclusive':
            return run(['perl', src/'packaging/team-lock-exec.pl', '--exclusive', c, '--'] + child, extra)
        if name.startswith('team-'):
            cmd = name[5:]
            tail = ['claude-code', '--expect-revision', '0', '--operator-request', 'fixture'] if cmd == 'set' else []
            return run(['perl', src/'packaging/team.pl', c, 'fixture', cmd] + tail, extra)
        cmd = name[9:]
        team = dict(revision=0, work_mode='dual', phase='unassigned', lead='unassigned',
                    reviewer='unassigned', active_agent='unassigned', mode_revision=0)
        return run(['perl', src/'packaging/workflow.pl', c, 'fixture', cmd],
                   {'MERCURY_LAUNCH_ID': 'l-two', 'MERCURY_WORKFLOW_TEAM': json.dumps(team), **(extra or {})})

    kinds = ['record', 'record-empty', 'record-duplicate', 'authority-dir', 'authority-file',
             'authority-link', 'marker-dir', 'marker-link', 'marker-fifo', 'marker-empty', 'marker-invalid']
    routes = ['unbound', 'bound', 'try', 'exclusive', 'team-status', 'team-roster-peek', 'team-set',
              'workflow-status', 'workflow-boot', 'workflow-adopt-launch']
    for mode in ('0', '1'):
        env = {'PERL_JSON_PP_USE_B': mode}
        for kind in kinds:
            c = fixture(); anchor(c, kind); before = snapshot(c)
            p = gate(c, env)
            check(mode + ' API refuses ' + kind, p.returncode != 0 and 'project format' in p.stderr, p.stderr)
            check(mode + ' API preserves ' + kind, snapshot(c) == before)
            for name in routes:
                p = route(c, name, env)
                check(mode + ' ' + name + ' refuses ' + kind,
                      p.returncode == 2 and 'project format' in p.stderr, p.stdout + p.stderr)
                check(mode + ' ' + name + ' preserves ' + kind, snapshot(c) == before)

    for state in (False, True):
        c = fixture(state)
        before = snapshot(c); p = gate(c)
        check('new/legacy API permits state=' + str(state), p.returncode == 0 and p.stdout == 'legacy\n', p.stderr)
        check('API creates nothing state=' + str(state), snapshot(c) == before)
        p = route(c, 'unbound')
        check('unbound bootstrap remains usable state=' + str(state), p.returncode == 0 and (c/'child-ran').exists(), p.stderr)
    c = fixture(False); header(c, b'authority_format: root\n\n')
    before = snapshot(c); p = route(c, 'unbound')
    check('record fence precedes mkdir', p.returncode != 0 and snapshot(c) == before, p.stderr)
    for name in ('exclusive', 'team-status', 'team-roster-peek', 'team-set', 'workflow-status', 'workflow-boot'):
        c = fixture(); p = route(c, name)
        check('legacy positive ' + name, p.returncode == 0, p.stdout+p.stderr)

    # Both entrypoints must use the same lexical record reader. Body text never
    # becomes a header, and parser refusals never produce a partial usable header.
    cases = [
        ('ordinary', b'state: ready\n\nbody\n', True, True),
        ('unknown-field', b'custom_key: value\n\n', True, True),
        ('body-marker', b'state: ready\n \t\n authority_format: root\n', True, True),
        ('no-final-newline', b'state: ready', True, True),
        ('format', b'state: ready\nauthority_format: root\n\n', True, False),
        ('empty-format', b'authority_format: \n\n', True, False),
        ('duplicate', b'state: ready\nstate: ready\n\n', False, False),
        ('crlf', b'state: ready\r\n\r\n', False, False),
        ('bom', b'\xef\xbb\xbfstate: ready\n\n', False, False),
        ('nul', b'state: ready\x00\n\n', False, False),
        ('tab-value', b'state:\tready\n\n', False, False),
        ('malformed', b'state ready\n\n', False, False),
        ('empty', b'\n', False, False),
        ('over-bound', b'x: '+b'a'*65536+b'\n\n', False, False),
        ('exact-bound', b'x:'+b'a'*65533+b'\n\n', True, True),
        ('one-over-bound', b'x:'+b'a'*65534+b'\n\n', False, False),
        ('large-body', b'state: ready\n\n'+b'x'*2000000, True, True),
    ]
    for label, raw, parse_ok, legacy_ok in cases:
        c = fixture(); header(c, raw); before = snapshot(c)
        direct = run(['perl', src/'packaging/project-record.pl', 'header', c/'project.md'])
        shell = run(['bash', '-c', 'source "$1"; mercury_record_header "$2"', '_', src/'bin/mercury-resolve.sh', c/'project.md'])
        field = run(['bash', '-c', 'source "$1"; mercury_project_field "$2" state', '_', src/'bin/mercury-resolve.sh', c/'project.md'])
        p = gate(c)
        check('shared parser parity ' + label, (direct.returncode == 0) == parse_ok and
              (shell.returncode == 0) == parse_ok and direct.stdout == shell.stdout, direct.stderr+shell.stderr)
        check('gate header interpretation ' + label, (p.returncode == 0) == legacy_ok, p.stderr)
        check('field does not hide parser refusal ' + label, (field.returncode == 0) == parse_ok and (parse_ok or field.stdout == ''), field.stderr)
        check('header read-only ' + label, snapshot(c) == before)
    for kind in ('record-link', 'record-fifo', 'state-link', 'state-file'):
        c = fixture(); target = c
        if kind == 'record-link': (c/'project.md').symlink_to(c/'absent')
        elif kind == 'record-fifo': os.mkfifo(c/'project.md')
        elif kind == 'state-link': (c/'state').rmdir(); (c/'state').symlink_to(c/'absent')
        elif kind == 'state-file': (c/'state').rmdir(); (c/'state').write_bytes(b'x')
        p = gate(target)
        check('invalid component refuses ' + kind, p.returncode != 0 and 'project format' in p.stderr, p.stderr)

    # Ordinary linked homes and moved home roots are aliases of the same project.
    # Helpers bind the physical collaboration once; internal links stay refused.
    for kind in ('home', 'home-root', 'ancestor', 'collaboration'):
        case=fixture(False); home=case/'real/home'; home.mkdir(parents=True)
        if kind == 'home-root':
            store=case/'store';store.mkdir();(home/'.mercury').symlink_to(store)
        else:
            store=home/'.mercury';store.mkdir()
        c=store/'projects/fixture';(c/'state').mkdir(parents=True)
        c=c.resolve()
        if kind == 'home':
            alias=case/'home-link';alias.symlink_to(home);logical=alias/'.mercury/projects/fixture';logical_home=alias
        elif kind == 'home-root':
            logical=home/'.mercury/projects/fixture';logical_home=home
        elif kind == 'ancestor':
            alias=case/'ancestor';alias.symlink_to(case/'real');logical=alias/'home/.mercury/projects/fixture';logical_home=alias/'home'
        else:
            logical=store/'projects/alias';logical.symlink_to(c);logical_home=home
        record=(f'protocol_version: 1\nrecord: project\nproject_id: fixture\nproject_name: Fixture\nstate: ready\nrepo_dir: {root}\ncreated: 2026-01-01T00:00:00Z\ncreated_by: init\nfinalized: 2026-01-01T00:00:00Z\n\n').encode()
        header(c,record)
        env={'HOME':str(logical_home),'MERCURY_COLLAB':str(logical),'MERCURY_PROJECT_ID':'fixture'}
        p=run(['bash','-c','source "$1"; mercury_resolve; printf "%s\\n" "$COLLAB"','_',src/'bin/mercury-resolve.sh'],env)
        check('linked '+kind+' shell resolves physical collaboration',p.returncode==0 and p.stdout.strip()==str(c),p.stdout+p.stderr)
        p=run(['bash','-c','source "$1"; mercury_resolve; printf "%s\\n" "$COLLAB"','_',src/'bin/mercury-resolve.sh'],{'HOME':str(logical_home)})
        check('linked '+kind+' default home resolves physically',p.returncode==0 and p.stdout.strip()==str(store.resolve()),p.stdout+p.stderr)
        p=run(['bash','-c','source "$1"; mercury_project_validate "$2" fixture && mercury_record_header "$2/project.md"','_',src/'bin/mercury-resolve.sh',logical],env)
        check('linked '+kind+' identity/header parity',p.returncode==0 and p.stdout.encode()==record.split(b'\n\n')[0]+b'\n',p.stdout+p.stderr)
        for name in ['team-status','team-roster-peek','workflow-boot','bound','unbound','try','exclusive','team-set']:
            p=route(logical,name,dict(env,MERCURY_LAUNCH_ID='l-one'))
            check('linked '+kind+' legacy '+name,p.returncode==0,p.stdout+p.stderr)
        check('linked '+kind+' writers use physical state',(c/'state/team.json').is_file() and (c/'state/workflow.json').is_file() and (c/'child-ran').is_file())
        (c/'state/team.lock').touch(exist_ok=True)
        for helper,mode in [('bound-exec.pl',fcntl.LOCK_SH),('team-lock-exec.pl',fcntl.LOCK_EX)]:
            with (c/'state/team.lock').open('r+') as lock:
                fcntl.flock(lock,mode)
                p=run(['perl',src/'packaging'/helper,'--enter',logical,str(lock.fileno())],dict(env,MERCURY_TEAM_LOCK_FD=str(lock.fileno())),(lock.fileno(),))
                check('linked '+kind+' inherited '+helper,p.returncode==0,p.stderr)
        for internal in ['state-link','record-link','authority-link','marker-link']:
            if internal=='state-link':
                (c/'state').rename(c/'saved-state');(c/'state').symlink_to(c/'saved-state')
            elif internal=='record-link':
                (c/'project.md').rename(c/'saved-record');(c/'project.md').symlink_to(c/'saved-record')
            else:anchor(c,internal)
            before=snapshot(c)
            for name in ['unbound','exclusive','team-status','workflow-boot']:
                p=route(logical,name,env)
                check('linked '+kind+' refuses internal '+internal+' '+name,p.returncode==2 and 'project format' in p.stderr and snapshot(c)==before,p.stderr)
            if internal=='state-link':(c/'state').unlink();(c/'saved-state').rename(c/'state')
            elif internal=='record-link':(c/'project.md').unlink();(c/'saved-record').rename(c/'project.md')
            else:(c/'state'/('authority' if internal=='authority-link' else 'authority-format.json')).unlink()

    # Missing ordinary suffixes remain valid bootstrap paths. A dangling alias or
    # alias loop is an inspection error, never evidence of a new empty project.
    c=fixture(False);home=c/'real';home.mkdir();alias=c/'linked';alias.symlink_to(home)
    for suffix in ['new','new/nested']:
        p=run(['bash','-c','source "$1"; mercury_resolve; printf "%s\\n" "$COLLAB"','_',src/'bin/mercury-resolve.sh'],{'MERCURY_COLLAB':str(alias/suffix)})
        check('linked missing suffix '+suffix,p.returncode==0 and p.stdout.strip()==str(home/suffix) and not (home/suffix).exists(),p.stdout+p.stderr)
    for kind in ['dangling','loop']:
        q=c/kind;q.symlink_to(c/'absent' if kind=='dangling' else q)
        p=route(q/'project','unbound')
        check('invalid alias refuses '+kind,p.returncode==2 and 'project format' in p.stderr,p.stderr)

    (home/'ordinary-file').write_text('fixture')
    for value in [home/'ordinary-file',home/'ordinary-file/child',alias/'missing/../new',str(home)+'/control\nname']:
        before=snapshot(c)
        p=run(['perl',src/'packaging/project-record.pl','directory',value])
        check('directory resolver refuses invalid path '+repr(str(value)),p.returncode==2 and p.stdout=='' and snapshot(c)==before,p.stderr)
    nested=home/'nested';nested.mkdir();(c/'to-nested').symlink_to(nested)
    p=run(['perl',src/'packaging/project-record.pl','directory',c/'to-nested/..'])
    check('directory dotdot follows physical link semantics',p.returncode==0 and p.stdout.strip()==str(home),p.stdout+p.stderr)
    header(home,b'state: ready\n\n');(home/'record-link').symlink_to(home/'project.md')
    p=run(['perl',src/'packaging/project-record.pl','header',alias/'record-link'])
    check('record CLI does not follow file alias',p.returncode==2 and p.stdout=='' and 'regular file' in p.stderr,p.stderr)
    p=run(['perl',src/'packaging/project-record.pl','header',os.path.relpath(alias/'project.md')])
    check('record CLI retains relative path support',p.returncode==0 and p.stdout=='state: ready\n',p.stderr)

    for helper, flag, lock_mode in [('bound-exec.pl', '--enter', fcntl.LOCK_SH),
                                    ('bound-exec.pl', '--enter', fcntl.LOCK_EX),
                                    ('team-lock-exec.pl', '--enter', fcntl.LOCK_EX)]:
        c = fixture()
        with (c/'state/team.lock').open('w+') as lock:
            fcntl.flock(lock, lock_mode)
            env = {'MERCURY_TEAM_LOCK_FD': str(lock.fileno())}
            args = ['perl', src/'packaging'/helper, flag, c, str(lock.fileno())]
            p = run(args, env, (lock.fileno(),))
            check('legacy reentry ' + helper + str(lock_mode), p.returncode == 0, p.stderr)
            anchor(c, 'authority-dir'); before = snapshot(c)
            p = run(args, env, (lock.fileno(),))
            check('fenced reentry ' + helper + str(lock_mode), p.returncode == 2 and 'project format' in p.stderr and snapshot(c) == before, p.stderr)
            q = run(['python3', '-c', 'import fcntl,sys; f=open(sys.argv[1],"r+"); fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)', c/'state/team.lock'])
            check('reentry retains original lock ' + helper + str(lock_mode), q.returncode != 0)
    c = fixture()
    with (c/'state/team.lock').open('w+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        start = time.monotonic(); p = route(c, 'try')
        check('--try busy is bounded and never executes child', p.returncode != 0 and 'busy' in p.stderr and time.monotonic()-start < 2 and not (c/'child-ran').exists(), p.stderr)
        anchor(c, 'authority-dir'); p = route(c, 'try')
        check('--try fenced busy never falls through', p.returncode != 0 and 'project format' in p.stderr and not (c/'child-ran').exists(), p.stderr)

    # A wrapper in the test process pauses after the real first format check.
    # The parent publishes a marker while holding the real exclusive team lock;
    # no production environment hook or sleep-based race is needed.
    race = r'''
use strict; use warnings; use FindBin ();
my ($pkg,$collab,$ready,$go,$helper,@args)=@ARGV;
$FindBin::RealBin=$pkg;
require "$pkg/project-format.pl";
my $name=MercuryProjectFormat->can('assert_project') ? 'assert_project' : 'assert_legacy';
my $real=MercuryProjectFormat->can($name); my $calls=0;
{ no warnings 'redefine'; no strict 'refs'; *{'MercuryProjectFormat::'.$name}=sub {
    my $r=$real->(@_);
    if(++$calls==1){open(my $f,'>',$ready) or die $!;close $f;
        open(my $g,'<',$go) or die $!;my $v=<$g>;close $g;}
    return $r;
}; }
@ARGV=@args; do "$pkg/$helper"; die $@ if $@;
'''
    for replacement in ['alias-retarget', 'physical-substitution']:
        for helper in ['bound-exec.pl', 'team-lock-exec.pl', 'team.pl', 'workflow.pl']:
            case=fixture(False);c=case/'original/fixture';other=case/'other/fixture'
            (c/'state').mkdir(parents=True);(other/'state').mkdir(parents=True)
            logical=case/'alias';logical.symlink_to(c)
            ready=case/'ready';go=case/'go';os.mkfifo(go)
            child=[str(logical),'--','sh','-c','touch "$1/child-ran"','_',str(c)]
            if helper=='team-lock-exec.pl':child=['--exclusive']+child
            elif helper=='team.pl':child=[str(logical),'fixture','set','claude-code','--expect-revision','0','--operator-request','fixture']
            elif helper=='workflow.pl':child=[str(logical),'fixture','boot']
            team=dict(revision=0,work_mode='dual',phase='unassigned',lead='unassigned',reviewer='unassigned',active_agent='unassigned',mode_revision=0)
            p=subprocess.Popen(['perl','-e',race,str(src/'packaging'),str(logical),str(ready),str(go),helper]+child,
                               env=dict(base,MERCURY_LAUNCH_ID='l-two',MERCURY_WORKFLOW_TEAM=json.dumps(team)),
                               stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
            reached=False
            try:
                until=time.monotonic()+4
                while not ready.exists() and p.poll() is None and time.monotonic()<until:time.sleep(.01)
                if ready.exists():
                    reached=True
                    with (c/'state/team.lock').open('w+') as lock:
                        fcntl.flock(lock,fcntl.LOCK_EX)
                        if replacement=='alias-retarget':
                            logical.unlink();logical.symlink_to(other);anchor(c,'authority-dir')
                        else:
                            c.rename(case/'saved');c.symlink_to(other)
                        with go.open('w') as out:out.write('continue\n')
                    out,err=p.communicate(timeout=5)
                else:out,err=p.communicate(timeout=1)
                check(replacement+' keeps physical binding '+helper,reached and p.returncode==2 and 'project format' in err,err)
                check(replacement+' no authority/child effects '+helper,
                      reached and not any(case.rglob('team.json')) and not any(case.rglob('workflow.json')) and not any(case.rglob('child-ran')))
            finally:
                if p.poll() is None:os.killpg(p.pid,signal.SIGKILL);p.communicate()

    for absent, helper in [(False, 'bound-exec.pl'), (True, 'bound-exec.pl'),
                           (False, 'team-lock-exec.pl'), (False, 'team.pl'),
                           (True, 'team.pl'), (False, 'workflow.pl'), (True, 'workflow.pl')]:
        c = fixture(not absent); ready = c/'ready'; go = c/'go'; os.mkfifo(go)
        child = [str(c), '--', 'sh', '-c', 'touch "$1/child-ran"', '_', str(c)]
        if helper == 'team-lock-exec.pl': child = ['--exclusive'] + child
        elif helper == 'team.pl': child = [str(c), 'fixture', 'set', 'claude-code', '--expect-revision', '0', '--operator-request', 'fixture']
        elif helper == 'workflow.pl': child = [str(c), 'fixture', 'boot']
        team = dict(revision=0, work_mode='dual', phase='unassigned', lead='unassigned', reviewer='unassigned', active_agent='unassigned', mode_revision=0)
        p = subprocess.Popen(['perl', '-e', race, str(src/'packaging'), str(c), str(ready), str(go),
                              helper] + child,
                             env=dict(base, MERCURY_LAUNCH_ID='l-two', MERCURY_WORKFLOW_TEAM=json.dumps(team)), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        try:
            until = time.monotonic()+4
            while not ready.exists() and p.poll() is None and time.monotonic()<until: time.sleep(.01)
            if ready.exists():
                (c/'state').mkdir(exist_ok=True)
                with (c/'state/team.lock').open('w+') as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX); anchor(c, 'authority-dir')
                    with go.open('w') as out: out.write('continue\n')
                out, err = p.communicate(timeout=5)
            else:
                out, err = p.communicate(timeout=1)
            check('lock-held recheck ' + helper + ' state-absent=' + str(absent),
                  p.returncode != 0 and 'project format' in err and not (c/'child-ran').exists() and ready.exists()
                  and not (c/'state/team.json').exists() and not (c/'state/workflow.json').exists(), err)
        finally:
            if p.poll() is None: os.killpg(p.pid, signal.SIGKILL); p.communicate()

    c = fixture(); p = route(c, 'workflow-boot', {'MERCURY_LAUNCH_ID': 'l-one'})
    check('bound positive workflow fixture', p.returncode == 0, p.stderr)
    p = route(c, 'bound')
    check('legacy bound child still executes', p.returncode == 0 and (c/'child-ran').exists(), p.stderr)
    anchor(c, 'authority-dir')
    for helper in ('bound-exec.pl', 'team-lock-exec.pl'):
        p = run(['perl', src/'packaging'/helper, '--enter', c, '999'])
        check('fenced invalid fd cannot request legacy fallback ' + helper, p.returncode == 2 and 'project format' in p.stderr, p.stderr)

    # Field reads now refuse malformed records. Diagnostic callers must preserve
    # the reason and continue inspecting the rest of the registry under set -e.
    c = fixture(); header(c, b'state: ready\nstate: ready\n\n')
    p = run(['bash', '-c', 'source "$1"; mercury_project_validate "$2"', '_', src/'bin/mercury-resolve.sh', c])
    check('validator preserves stdout diagnostic contract', p.returncode != 0 and 'duplicate' in p.stdout, p.stdout+p.stderr)
    domain = root/'diagnostic-home'; (domain/'projects').mkdir(parents=True)
    shutil.copytree(c, domain/'projects/broken')
    p = run(['bash', '-c', 'source "$1"; mercury_record_invalid "$2"', '_', src/'bin/mercury-resolve.sh', domain])
    check('invalid record enumeration keeps reason', 'broken\t' in p.stdout and 'duplicate' in p.stdout, p.stdout+p.stderr)
    (domain/'.mercury-home').write_text('protocol_version: 1\nlayout: 2\n')
    for ident in ('mercury', 'z-good'):
        d=domain/'projects'/ident;d.mkdir()
        (d/'project.md').write_text(f'protocol_version: 1\nrecord: project\nproject_id: {ident}\nproject_name: Fixture\nstate: ready\nrepo_dir: {root}\ncreated: 2026-01-01T00:00:00Z\ncreated_by: init\nfinalized: 2026-01-01T00:00:00Z\n\n')
    registry=root/'diagnostic-registry.tsv';registry.write_text(f'Legacy Row\t{root}/legacy-collab\t{root}\t\n')
    p = run(['bash', src/'bin/mercury-doctor'], dict(MERCURY_HOME=str(domain), MERCURY_COLLAB=str(domain), MERCURY_PROJECTS_FILE=str(registry),
            MERCURY_DISABLE_LOCAL_PROFILE='1', MERCURY_DOCTOR_MODE='generic', MERCURY_TELEMETRY_DISABLE='1',
            MERCURY_CLAUDE_BIN='/bin/true', MERCURY_CODEX_BIN='/bin/true'))
    check('doctor reports invalid record', 'FAIL record.broken' in p.stdout and 'duplicate' in p.stdout, p.stdout+p.stderr)
    check('doctor continues after malformed record', 'PASS record.z-good' in p.stdout and 'records.layout' in p.stdout, p.stdout+p.stderr)
    check('doctor retains later legacy-registry warning', 'WARN registry.legacy' in p.stdout, p.stdout+p.stderr)

    # Installed-copy parity is exercised by the existing initializer with a fresh
    # HOME and explicit target; no host installation or live source launch.
    target = root/'installed'
    p = run(['bash', src/'bin/mercury-init', target, '--layout', 'v2'])
    check('disposable initializer succeeds', p.returncode == 0, p.stdout+p.stderr)
    for name in ('project-record.pl', 'project-format.pl'):
        dst = target/'packaging'/name
        check('initializer copies ' + name, dst.is_file() and dst.read_bytes() == (src/'packaging'/name).read_bytes())
    if (target/'packaging/project-format.pl').is_file():
        saved = src
        try:
            src = target
            c = fixture(); anchor(c, 'authority-dir'); p = route(c, 'unbound')
            check('copied helper refuses new format', p.returncode != 0 and 'project format' in p.stderr and not (c/'child-ran').exists(), p.stderr)
        finally:
            src = saved

print(f'project-format: {passed} passed, {failed} failed', flush=True)
sys.exit(1 if failed else 0)
