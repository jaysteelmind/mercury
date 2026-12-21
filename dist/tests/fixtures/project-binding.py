"""Selected authority identity; every path, home and command is disposable."""
from pathlib import Path
import fcntl,json,os,signal,subprocess,sys,tempfile,time
src=Path(sys.argv[1]).resolve();passed=failed=0

def check(name,ok,detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+name,flush=True)
    else:failed+=1;print('FAIL '+name+' '+str(detail)[-700:],flush=True)

with tempfile.TemporaryDirectory(prefix='mercury-binding-') as td:
    root=Path(td).resolve();(root/'home').mkdir();(root/'tmp').mkdir();seq=0
    base=dict(PATH='/usr/bin:/bin',HOME=str(root/'home'),TMPDIR=str(root/'tmp'),LANG='C',LC_ALL='C',PYTHONDONTWRITEBYTECODE='1',MERCURY_LAUNCH_ID='l-one',MERCURY_TELEMETRY_DISABLE='1',MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_FORENSICS='0',MERCURY_CLAUDE_BIN='/bin/true',MERCURY_CODEX_BIN='/bin/true')
    team=dict(revision=0,work_mode='dual',phase='unassigned',lead='unassigned',reviewer='unassigned',active_agent='unassigned',mode_revision=0)
    workflow=dict(protocol_version=1,project_id='fixture',revision=0,launch='l-one',ready={},receipts={},asked=0,continued=0,standing_lead='unassigned',task=None)
    def run(args,env=None,fds=()):
        q=subprocess.Popen(list(map(str,args)),env={**base,**(env or {})},stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True,pass_fds=fds)
        try:out,err=q.communicate(timeout=25)
        except subprocess.TimeoutExpired:os.killpg(q.pid,signal.SIGKILL);q.communicate();raise AssertionError('owned fixture timed out')
        return subprocess.CompletedProcess(args,q.returncode,out,err)
    def fixture():
        global seq
        seq+=1;h=root/('case'+str(seq));c=h/'.mercury/projects/fixture';(c/'state').mkdir(parents=True)
        (h/'.mercury/.mercury-home').write_text('protocol_version: 1\nlayout: 2\n')
        record=f'protocol_version: 1\nrecord: project\nproject_id: fixture\nproject_name: Fixture\nstate: ready\nrepo_dir: {root}\ncreated: 2026-01-01T00:00:00Z\ncreated_by: init\nfinalized: 2026-01-01T00:00:00Z\n\n'
        (c/'project.md').write_text(record);(c/'state/workflow.json').write_text(json.dumps(workflow));alias=c.parent/'alias';alias.symlink_to(c)
        return h,c,alias
    def snapshot(c):
        return {str(f.relative_to(c)):['link',os.readlink(f)] if f.is_symlink() else ['file',f.read_bytes()] if f.is_file() else ['dir'] for f in c.rglob('*')}
    def argv(c,name,arg='fixture'):
        child=['sh','-c','touch "$1/child-ran"','_',str(c)]
        if name in ['bound','unbound']:return ['perl',src/'packaging/bound-exec.pl',c,'--']+child
        if name=='exclusive':return ['perl',src/'packaging/team-lock-exec.pl','--exclusive',c,'--']+child
        if name=='team-set':return ['perl',src/'packaging/team.pl',c,arg,'set','claude-code','--expect-revision','0','--operator-request','fixture']
        if name=='workflow-boot':return ['perl',src/'packaging/workflow.pl',c,arg,'boot']
        if name.startswith('public-'):return ['bash',src/'bin'/('mercury-'+name[7:]),'status' if name!='public-agent' else 'list']
        return ['bash','-c','source "$1"; mercury_resolve || exit $?; mercury_selected_project_id "$2"','_',src/'bin/mercury-resolve.sh',arg]
    routes=['selected','unbound','bound','exclusive','team-set','workflow-boot','public-team','public-workflow','public-agent']
    for mode in ['0','1']:
        for linked in [False,True]:
            for given in ['', 'fixture','alias','other']:
                for name in routes:
                    h,c,alias=fixture();target=alias if linked else c
                    env=dict(HOME=str(h),MERCURY_HOME=str(h/'.mercury'),MERCURY_COLLAB=str(target),MERCURY_PROJECT_ID=given,PERL_JSON_PP_USE_B=mode,MERCURY_WORKFLOW_TEAM=json.dumps(team))
                    if name=='bound':env['MERCURY_AGENT']='codex'
                    before=snapshot(c);q=run(argv(target,name),env);ok=given in ['', 'fixture']
                    label=f'{mode} linked={linked} id={given!r} {name}'
                    check(label,(q.returncode==0) if ok else (q.returncode==2 and 'project identity' in q.stderr),q.stdout+q.stderr)
                    if not ok:
                        check(label+' unchanged',snapshot(c)==before)
                        check(label+' restart guidance',given in q.stderr and 'fixture' in q.stderr and 'restart Mercury' in q.stderr,q.stderr)
            for arg in ['alias','other']:
                for name in ['selected','team-set','workflow-boot']:
                    h,c,alias=fixture();target=alias if linked else c;before=snapshot(c)
                    q=run(argv(target,name,arg),dict(MERCURY_HOME=str(h/'.mercury'),MERCURY_COLLAB=str(target),MERCURY_PROJECT_ID='fixture',MERCURY_WORKFLOW_TEAM=json.dumps(team)))
                    check(f'{mode} explicit argument {arg} {name} linked={linked}',q.returncode==2 and 'project identity' in q.stderr and snapshot(c)==before,q.stderr)
    for name in ['selected','team-set','workflow-boot']:
        h,c,alias=fixture();q=run(argv(alias,name,''),dict(MERCURY_COLLAB=str(alias),MERCURY_WORKFLOW_TEAM=json.dumps(team)))
        check('absent argument derives physical id '+name,q.returncode==0 and (name!='selected' or q.stdout=='fixture\n'),q.stderr)
    for value in ['bad\nvalue','bad\x1bvalue','x'*5000,'0']:
        h,c,alias=fixture();before=snapshot(c);q=run(argv(alias,'unbound'),dict(MERCURY_PROJECT_ID=value))
        check('bounded literal identity diagnostic '+repr(value[:10]),q.returncode==2 and 'restart Mercury' in q.stderr and len(q.stderr)<400 and '\x1b' not in q.stderr and q.stderr.count('\n')==1 and snapshot(c)==before,q.stderr)
    h,c,alias=fixture()
    q=run(['bash','-c','source "$1"; mercury_resolve || exit $?; mercury_selected_project_id fixture; rc=$?; printf "%s\\n" "$MERCURY_PROJECT_ID"; exit "$rc"','_',src/'bin/mercury-resolve.sh'],dict(MERCURY_COLLAB=str(alias),MERCURY_PROJECT_ID='alias'))
    check('selected refusal never relabels environment',q.returncode==2 and q.stdout=='alias\n',q.stdout+q.stderr)
    for label,record,ok in [('legacy','project_name: Historical\nstate: ready\n\n',True),('missing',None,True),('wrong','project_id: other\nstate: ready\n\n',False),('empty','project_id:\nstate: ready\n\n',False),('modern-missing','record: project\nstate: ready\n\n',False),('duplicate','project_id: fixture\nproject_id: fixture\n\n',False)]:
        for name in ['selected','unbound','exclusive','team-set','workflow-boot']:
            h,c,alias=fixture()
            if record is None:(c/'project.md').unlink()
            else:(c/'project.md').write_text(record)
            before=snapshot(c);q=run(argv(alias,name),dict(MERCURY_COLLAB=str(alias),MERCURY_WORKFLOW_TEAM=json.dumps(team)))
            check('record '+label+' '+name,q.returncode==0 if ok else q.returncode==2 and snapshot(c)==before,q.stderr)
    for helper,lockmode in [('bound-exec.pl',fcntl.LOCK_SH),('bound-exec.pl',fcntl.LOCK_EX),('team-lock-exec.pl',fcntl.LOCK_EX)]:
        h,c,alias=fixture()
        with (c/'state/team.lock').open('w+') as lock:
            fcntl.flock(lock,lockmode);before=snapshot(c)
            env=dict(MERCURY_PROJECT_ID='alias',MERCURY_AGENT='codex',MERCURY_COLLAB=str(alias),MERCURY_TEAM_LOCK_FD=str(lock.fileno()))
            q=run(['perl',src/'packaging'/helper,'--enter',alias,str(lock.fileno())],env,(lock.fileno(),))
            check('stale inherited '+helper+str(lockmode),q.returncode==2 and 'restart Mercury' in q.stderr and snapshot(c)==before,q.stderr)
            q=run(['python3','-c','import fcntl,sys; f=open(sys.argv[1],"r+");fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)',c/'state/team.lock'])
            check('stale refusal retains inherited lock '+helper+str(lockmode),q.returncode!=0)
    # Deterministic record edit between the first real check and team lock.
    wrapper=r'''use strict;use warnings;use FindBin ();my($pkg,$ready,$go,$helper,@args)=@ARGV;$FindBin::RealBin=$pkg;require "$pkg/project-format.pl";my $real=\&MercuryProjectFormat::assert_project;my $n=0;{no warnings 'redefine';*MercuryProjectFormat::assert_project=sub {my $r=$real->(@_);if(++$n==1){open(my $f,'>',$ready) or die $!;close $f;open(my $g,'<',$go) or die $!;<$g>;close $g;}return $r;};}@ARGV=@args;do "$pkg/$helper";die $@ if $@;'''
    for name in ['unbound','exclusive','team-set','workflow-boot']:
        h,c,alias=fixture();ready=h/'ready';go=h/'go';os.mkfifo(go);args=argv(alias,name);helper=Path(args[1]).name;before_work=(c/'state/workflow.json').read_bytes()
        q=subprocess.Popen(['perl','-e',wrapper,str(src/'packaging'),str(ready),str(go),helper]+list(map(str,args[2:])),env=dict(base,MERCURY_WORKFLOW_TEAM=json.dumps(team)),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
        try:
            until=time.monotonic()+4
            while not ready.exists() and q.poll() is None and time.monotonic()<until:time.sleep(.01)
            reached=ready.exists()
            if reached:
                with (c/'state/team.lock').open('w+') as lock:
                    fcntl.flock(lock,fcntl.LOCK_EX);(c/'project.md').write_text('project_id: other\n\n')
                    with go.open('w') as out:out.write('continue\n')
            out,err=q.communicate(timeout=5)
            check('fresh locked identity '+name,reached and q.returncode==2 and 'project identity' in err,err)
            check('fresh locked identity no effects '+name,reached and not (c/'child-ran').exists() and not (c/'state/team.json').exists() and (c/'state/workflow.json').read_bytes()==before_work)
        finally:
            if q.poll() is None:os.killpg(q.pid,signal.SIGKILL);q.communicate()
    # Count the complete entry operation: precheck, locked entry check, and the
    # borrowed store's own check. Keep this overlap visible in the work budget.
    counter=r'''use strict;use warnings;use FindBin ();my($pkg,$helper,@args)=@ARGV;$FindBin::RealBin=$pkg;require "$pkg/project-format.pl";my $real=\&MercuryProjectRecord::read_header;{no warnings 'redefine';*MercuryProjectRecord::read_header=sub {print STDERR "HEADER_READ\n";return $real->(@_);};}@ARGV=@args;do "$pkg/$helper";die $@ if $@;'''
    for name in ['unbound','exclusive','team-set','workflow-boot']:
        h,c,alias=fixture();args=argv(c,name)
        q=run(['perl','-e',counter,src/'packaging',Path(args[1]).name]+args[2:],dict(MERCURY_WORKFLOW_TEAM=json.dumps(team)))
        check('three headers for entry and borrowed store '+name,q.returncode==0 and q.stderr.count('HEADER_READ\n')==3,q.stderr)
    # Neutral routes preserve historical diagnostic and new-selection semantics.
    legacy=root/'legacy-bound';legacy.mkdir();(legacy/'project.md').write_text(f'protocol_version: 1\nproject_name: Historical\nrepo_dir: {root}\ncollab_dir: {legacy}\n\n')
    stale=dict(MERCURY_HOME=str(legacy),MERCURY_COLLAB=str(legacy),MERCURY_PROJECT_ID='historical')
    q=run(['bash',src/'bin/mercury','whoami'],dict(stale,MERCURY_AGENT='codex'))
    check('legacy diagnostic remains neutral',q.returncode==0 and 'record_source=record-legacy\n' in q.stdout,q.stdout+q.stderr)
    q=run(['bash',src/'bin/mercury-init','--layout','v2']);check('disposable neutral initializer',q.returncode==0,q.stderr)
    q=run(['bash',src/'bin/mercury','--select','2','--dry-run'],dict(stale,MERCURY_ATTACH='0'))
    check('new selection ignores stale inherited identity',q.returncode==0 and 'collab='+str(root/'home/.mercury/projects/mercury')+'\n' in q.stdout,q.stdout+q.stderr)
    # Go through activation, workflow boot and actual pane construction as well.
    # The shim records startup payloads and never starts a provider or a server.
    stub=root/'stubs';stub.mkdir();payload=root/'pane-payloads'
    (stub/'tmux').write_text('''#!/bin/bash
case "$1" in
  has-session|show-environment) exit 1 ;;
  new-session) echo '%0' ;;
  split-window) echo '%1' ;;
  respawn-pane) printf '%s\\n' "$5" >> "$BINDING_PAYLOADS" ;;
  send-keys) printf '%s\\n' "$*" >> "$BINDING_PAYLOADS" ;;
  -V) echo 'tmux 3.4' ;;
esac
''');(stub/'tmux').chmod(0o755)
    for given in ['', 'mercury', 'historical']:
        payload.write_text('');selected=root/'home/.mercury/projects/mercury'
        env=dict(stale,MERCURY_PROJECT_ID=given,MERCURY_AGENT='codex',MERCURY_SEAT='left',MERCURY_INCARNATION='999',MERCURY_ATTACH='0',MERCURY_IDENTITY_FLAGS='0',MERCURY_LAUNCH_CLAIM_WAIT_SECONDS='0',PATH=str(stub)+':/usr/bin:/bin',BINDING_PAYLOADS=str(payload))
        q=run(['bash',src/'bin/mercury','--select','2'],env)
        check('fresh activation ignores inherited identity '+repr(given),q.returncode==0,q.stdout+q.stderr)
        check('fresh activation starts selected panes '+repr(given),'MERCURY_PROJECT_ID=mercury' in payload.read_text() and 'MERCURY_PROJECT_ID=historical' not in payload.read_text())
        records=[]
        for name in ['team','workflow']:
            f=selected/('state/'+name+'.json');records.append(json.loads(f.read_text()).get('project_id') if f.exists() else None)
        check('fresh activation stores selected identity '+repr(given),records==['mercury','mercury'],records)
print(f'project-binding: {passed} passed, {failed} failed',flush=True)
sys.exit(1 if failed else 0)
