import os
"""Quiescent durable-state admission; no real session or provider."""
import copy,hashlib,json,subprocess,sys,tempfile,fcntl,time,shutil
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve();passed=failed=0
DRIVER=r'''
use JSON::PP;
require "$ARGV[0]/packaging/roster.pl";
require "$ARGV[0]/packaging/agent-change.pl";
require "$ARGV[0]/packaging/agent-admission.pl";
my $j=JSON::PP->new;my $in=$j->decode(do{local $/;<STDIN>});my $out;
eval {$out=MercuryAdmission::workflow_quiescent($in->{workflow},$in->{roster},'fixture',$in->{handoff});1}
 or $out={error=>"$@"};print $j->canonical->encode($out);
'''
def check(label,ok,detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+label,flush=True)
    else:failed+=1;print('FAIL '+label+' -- '+str(detail)[-600:],flush=True)
def call(w,h,r=None):
    p=subprocess.run(['perl','-e',DRIVER,str(ROOT)],input=json.dumps(dict(workflow=w,handoff=h,roster=r or roster)),
        text=True,capture_output=True,timeout=8,env={'PERL_JSON_PP_USE_B':os.environ.get('PERL_JSON_PP_USE_B','0'),'PATH':'/usr/bin:/bin','HOME':'/nonexistent'})
    return json.loads(p.stdout) if p.returncode==0 else {'error':p.stderr}
roster=dict(schema=1,roster_revision=1,seats=dict(left=dict(participant='claude-code',kind='claude',incarnation=1),right=dict(participant='codex',kind='codex',incarnation=1)),
    known=[dict(participant='claude-code',kind='claude'),dict(participant='codex',kind='codex')],next_incarnation=dict(left=2,right=2),receipts=[],launch_id='l-one',launches=['l-one'],
    binding=dict(mode='strict',since_launch='l-one',since_roster_revision=1))
w=dict(protocol_version=1,project_id='fixture',revision=0,launch='l-one',ready={},receipts={},asked=0,continued=0,standing_lead='unassigned',task=None)
neutral='protocol_version: 1\ntask_id: none\nfrom: none\nto: none\nstatus: done\n'
o=call(w,neutral);check('A1-neutral-project-quiescent',o.get('ok') is True,o)
# Exercise the actual neutral writer, including its non-participant origins.
for origin in ('mercury-init','mercurynew','add-project'):
    generated=subprocess.check_output(['bash','-c',
        'source "$1"; mercury_write_clean_handoff /dev/stdout /repo /collab "$2"',
        'fixture',ROOT/'bin/mercury-workspace.sh',origin],text=True)
    o=call(w,generated)
    check('A1-generated-'+origin,o.get('ok') is True,o)
for label,bad in [
    ('unknown',generated.replace('add-project','other-tool')),
    ('missing-writer',generated.replace('updated_by: add-project','')),
    ('wrong-writer',generated.replace('updated_by: add-project','updated_by: mercury-init')),
    ('wrong-version',generated.replace('protocol_version: 1','protocol_version: 2')),
    ('not-neutral',generated.replace('to: none','to: codex')),
    ('unfinished',generated.replace('status: done','status: in-progress')),
    ('claim',generated.replace('claimed_files:','claimed_files: tracked.txt')),
    ('task',generated.replace('task: NO ACTIVE BATON','task: continue work')),
    ('duplicate',generated+'from: add-project\n')]:
    o=call(w,bad)
    check('A1-reject-'+label,'error' in o,o)
legacy='task_id: earlier\nfrom: claude-code\nto: codex\nstatus: done\n'
o=call(w,legacy);check('A2-legacy-done-with-no-task-quiescent',o.get('ok') is True,o)
complete=copy.deepcopy(w);complete['task']=dict(id='earlier',request='Earlier authorized work',launch='l-one',status='complete',resume_policy='ask',author='codex')
o=call(complete,legacy);check('A3-complete-task-quiescent',o.get('ok') is True,o)
accepted=copy.deepcopy(complete);accepted['delivery']=dict(id=hashlib.sha256(legacy.encode()).hexdigest(),kind='result',stage='accepted',
    to='codex',**{'from':'claude-code'},implementer='codex',return_to='codex',progress_at=0,outcome='accepted')
o=call(accepted,legacy);check('A4-accepted-result-retained',o.get('ok') is True,o)
for state in ('active','paused'):
    bad=copy.deepcopy(complete);bad['task']['status']=state;o=call(bad,legacy)
    check('A5-'+state+'-task-blocks','unfinished-task' in o.get('error',''),o)
for stage in ('pending','acknowledged','working'):
    bad=copy.deepcopy(accepted);bad['delivery']['stage']=stage;o=call(bad,legacy)
    check('A6-accepted-outcome-'+stage+'-still-unfinished','unfinished-delivery' in o.get('error',''),o)
for label,bad in [('ready',legacy.replace('status: done','status: ready')),('missing-status',legacy.replace('status: done\n','')),
    ('duplicate-status',legacy+'status: done\n'),('wrong-task',legacy.replace('earlier','other')),
    ('invalid-owner',legacy.replace('to: codex','to: missing')),('missing-task',legacy.replace('task_id: earlier\n',''))]:
    o=call(complete,bad);check('A7-handoff-refuses-'+label,bool(o.get('error')),o)
o=call(accepted,legacy+'updated: changed\n');check('A8-managed-handoff-hash-conflict','handoff-conflict' in o.get('error',''),o)
for label,mut in [('version',lambda x:x.update(protocol_version=99)),('project',lambda x:x.update(project_id='other')),
    ('invalid-ready',lambda x:x['ready'].update(missing='0'*64)),('invalid-author',lambda x:x['task'].update(author='missing')),
    ('invalid-receipt',lambda x:x['receipts'].update(missing='0'*64)),('wrong-launch',lambda x:x.update(launch='l-other'))]:
    bad=copy.deepcopy(complete);mut(bad);o=call(bad,legacy)
    check('A9-workflow-refuses-'+label,bool(o.get('error')),o)
bad=copy.deepcopy(complete);bad['projection']=dict(before='0'*64,after=hashlib.sha256(b'body').hexdigest(),body='body')
o=call(bad,legacy);check('A10-pending-projection-blocks','pending-projection' in o.get('error',''),o)
retired=copy.deepcopy(roster);retired['known'].append(dict(participant='zeta',kind='codex'));retired['seats']['right']['participant']='zeta'
o=call(accepted,legacy,retired);check('A11-terminal-history-may-name-retired-participant',o.get('ok') is True,o)
# The workflow writer must honor a closed gate, even if it was already waiting
# for team.lock when admission published the request. Fixtures are disposable.
with tempfile.TemporaryDirectory(prefix='mercury-admission-gate-') as td:
    c=Path(td)/'fixture';(c/'state').mkdir(parents=True)
    (c/'project.md').write_text('project_id: fixture\nstate: ready\n\n')
    team=dict(protocol_version=1,project_id='fixture',revision=2,phase='formed',lead='codex',reviewer='claude-code',
        work_mode='dual',active_agent='unassigned',mode_revision=0,assignment_revision=2,first_job='',submissions={},scores={},history=[],roster=roster)
    (c/'state/team.json').write_text(json.dumps(team));(c/'HANDOFF.md').write_text(neutral)
    wp=c/'state/workflow.json';wp.write_text(json.dumps(w));lp=c/'state/team.lock';lp.touch(mode=0o600)
    (c/'state/workflow.lock').touch(mode=0o600)
    cs=c.stat();a=ROOT.stat()
    request=dict(schema=1,revision=1,change_id='change-one',project_id='fixture',
        collaboration=dict(path=str(c),device=cs.st_dev,inode=cs.st_ino),source_app=dict(path=str(ROOT),device=a.st_dev,inode=a.st_ino),
        launch_id='l-one',seat='right',original_tuple=roster['seats']['right'],staying_tuple=roster['seats']['left'],
        target=dict(participant='antigravity',kind='antigravity'),operator_request='Fixture replacement',
        authority=dict(roster_revision=1,team_revision=2,assignment_revision=2,mode_revision=0,work_mode='dual',
            active_agent='unassigned',lead='codex',reviewer='claude-code',workflow_revision=0),
        admission={k:hashlib.sha256(b'fixture').hexdigest() for k in ('team','workflow','handoff','claims','plan','lifecycle','runtime')},
        phase='requested',attempts=[],current_attempt=None,conflict=None)
    env=dict(PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),PATH='/usr/bin:/bin',HOME=td,LANG='C.UTF-8',MERCURY_AGENT='codex',MERCURY_SEAT='right',
        MERCURY_INCARNATION='1',MERCURY_LAUNCH_ID='l-one',MERCURY_WORKFLOW_TEAM=json.dumps(team))
    def wf(cmd,actor='codex',wait=True,program=None):
        e={**env,'MERCURY_AGENT':actor,'MERCURY_SEAT':'left' if actor=='claude-code' else 'right'}
        args=['perl',str(program or ROOT/'packaging/workflow.pl'),str(c),'fixture',cmd]
        return subprocess.run(args,env=e,capture_output=True,text=True,timeout=8) if wait else subprocess.Popen(args,env=e,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    create=r'''use JSON::PP;for my $name(qw(roster bootstrap agent-change)){require "$ARGV[0]/packaging/$name.pl"}
        my($k,$e)=MercuryRoster::kinds($ARGV[0]);die $e unless $k;
        my $store=MercuryChange::inherited_store($ARGV[1],'fixture',$k);
        my $q=JSON::PP->new->decode(do{local $/;<STDIN>});MercuryChange::create($store,$q);'''
    # The isolated source copy signals immediately before lock acquisition; no
    # scheduler timing or production fault switch is used as the race barrier.
    fixture_app=Path(td)/'app';pkg=fixture_app/'packaging';pkg.mkdir(parents=True)
    for name in ('workflow.pl','workflow-model.pl','agent-change.pl','roster.pl','bootstrap.pl','agent-kinds.pl','project-format.pl','project-record.pl'):
        shutil.copy2(ROOT/'packaging'/name,pkg/name)
    (fixture_app/'bin').mkdir();shutil.copy2(ROOT/'bin/mercury-live',fixture_app/'bin/mercury-live')
    ready=Path(td)/'before-team-lock';program=pkg/'workflow.pl';code=program.read_text()
    anchor='$team_lock=lock_file("$dir/team.lock",LOCK_SH);'
    assert code.count(anchor)==1
    code=code.replace(anchor,'open(my $notice, ">' + str(ready) + '") or die $!; print {$notice} "before-lock"; close $notice;\n    '+anchor)
    program.write_text(code)
    # Admission owns EX first; a waiting ready writer cannot slip past publication.
    with lp.open('r+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX);pending=wf('ready',wait=False,program=program)
        until=time.monotonic()+5
        while not ready.exists() and pending.poll() is None and time.monotonic()<until:time.sleep(.01)
        check('A12-workflow-writer-waits-on-admission-lock',ready.exists() and pending.poll() is None)
        p=subprocess.run(['perl','-e',create,str(ROOT),str(c)],env={**env,'MERCURY_TEAM_LOCK_FD':str(lock.fileno())},
            input=json.dumps(request),text=True,capture_output=True,pass_fds=(lock.fileno(),),timeout=8)
        check('A13-gate-created-under-exclusive-lock',p.returncode==0,p.stderr)
    out,err=pending.communicate(timeout=8)
    check('A14-waiting-writer-rechecks-gate-after-lock',pending.returncode!=0 and 'change-one' in err and json.loads(wp.read_text())==w,out+err)
    for cmd,actor in [('ready','codex'),('ready','claude-code'),('boot',''),('sync','')]:
        before=wp.read_bytes();p=wf(cmd,actor)
        check('A15-open-gate-refuses-'+cmd+'-'+(actor or 'coordinator'),p.returncode!=0 and 'change-one' in p.stderr and wp.read_bytes()==before,p.stdout+p.stderr)
    p=wf('status');check('A16-workflow-status-remains-read-only',p.returncode==0,p.stdout+p.stderr)
    jp=c/'state/agent-change.json';good=jp.read_bytes();jp.write_text('{}');before=wp.read_bytes();p=wf('ready')
    check('A17-malformed-gate-fails-closed',p.returncode!=0 and wp.read_bytes()==before,p.stdout+p.stderr)
    q=json.loads(good);q.update(revision=2,phase='cancelled',outcome=dict(reason='Fixture cancellation',reservation_state='none'));jp.write_text(json.dumps(q))
    p=wf('ready');check('A18-terminal-gate-allows-ordinary-workflow',p.returncode==0 and json.loads(wp.read_text())['ready'].get('codex'),p.stdout+p.stderr)
print(f'agent-change admission: {passed} passed, {failed} failed',flush=True)
sys.exit(bool(failed))
