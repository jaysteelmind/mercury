"""Agent-change journal tests: isolated files, real flock/fsync, no agents or tmux."""
import copy
import concurrent.futures
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT=Path(sys.argv[1]).resolve()
passed=failed=0
DRIVER=r'''
use JSON::PP;
require $ARGV[0];
require "$ARGV[1]/packaging/roster.pl";
my($k,$e)=MercuryRoster::kinds($ARGV[1]);die $e unless $k;
my $j=JSON::PP->new->canonical;
my $in=$j->decode(do{local $/;<STDIN>});my $out;
eval {
 my $store=MercuryChange::open_store($in->{collab},'fixture',$k,$in->{op} eq 'read'?'shared':'exclusive');
 if($in->{op} eq 'read') {$out={record=>MercuryChange::read_current($store)}}
 elsif($in->{op} eq 'create') {$out=MercuryChange::create($store,$in->{record})}
 elsif($in->{op} eq 'update') {$out=MercuryChange::update($store,$in->{expect_change},$in->{expect_revision},$in->{record})}
 elsif($in->{op} eq 'reserve') {$out=MercuryChange::reserve_intent($store,$in->{roster})}
 elsif($in->{op} eq 'finish') {$out=MercuryChange::finish_before_stop($store,$in->{expect_change},$in->{expect_revision},$in->{phase},$in->{reason},$in->{roster})}
 elsif($in->{op} eq 'confirm') {$out=MercuryChange::confirm_reservation($store,$in->{roster})}
 else {die 'unknown op'}
 1;
} or $out={error=>"$@"};
print $j->encode($out);
'''


def check(label,ok,detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+label,flush=True)
    else:failed+=1;print('FAIL '+label+' -- '+str(detail)[-650:],flush=True)


def call(c,op,lib=None,**args):
    p=subprocess.run(['perl','-e',DRIVER,str(lib or ROOT/'packaging/agent-change.pl'),str(ROOT)],
        input=json.dumps(dict(collab=str(c),op=op,**args)),capture_output=True,text=True,timeout=8,
        env={'PERL_JSON_PP_USE_B':os.environ.get('PERL_JSON_PP_USE_B','0'),'PATH':'/usr/bin:/bin','HOME':str(c.parent),'LANG':'C.UTF-8'})
    if p.returncode:return {'error':p.stderr,'exit':p.returncode}
    return json.loads(p.stdout)


def roster():
    return dict(schema=1,roster_revision=1,seats=dict(
        left=dict(participant='claude-code',kind='claude',incarnation=1),
        right=dict(participant='codex',kind='codex',incarnation=1)),
        known=[dict(participant='claude-code',kind='claude'),dict(participant='codex',kind='codex')],
        next_incarnation=dict(left=2,right=2),receipts=[],launch_id='l-one',launches=['l-one'],
        binding=dict(mode='strict',since_launch='l-one',since_roster_revision=1))


def request(c,change='change-one'):
    r=roster();st=c.stat();app=ROOT.stat()
    return dict(schema=1,revision=1,change_id=change,project_id='fixture',
        collaboration=dict(path=str(c),device=st.st_dev,inode=st.st_ino),
        source_app=dict(path=str(ROOT),device=app.st_dev,inode=app.st_ino),
        launch_id='l-one',seat='right',original_tuple=r['seats']['right'],staying_tuple=r['seats']['left'],
        target=dict(participant='antigravity',kind='antigravity'),operator_request='Replace right with Antigravity',
        authority=dict(roster_revision=1,team_revision=2,assignment_revision=2,mode_revision=0,
            work_mode='dual',active_agent='unassigned',lead='codex',reviewer='claude-code',workflow_revision=4),
        admission={k:hashlib.sha256(b'fixture').hexdigest() for k in
            ('team','workflow','handoff','claims','plan','lifecycle','runtime')},
        phase='requested',attempts=[],current_attempt=None,conflict=None)


def files(c):
    return {str(p.relative_to(c)):(p.read_bytes(),p.stat().st_mode&0o777) for p in c.rglob('*') if p.is_file() and not p.is_symlink()}


def workflow_digest(w,staying='claude-code'):
    w=copy.deepcopy(w)
    for k in ('revision','updated','updated_by'):w.pop(k,None)
    d=w.get('delivery')
    if isinstance(d,dict) and d.get('to')==staying and d.get('stage') in ('acknowledged','working'):
        d['stage']='acknowledged'
        for k in ('progress_at','checkpoint','checkpoint_hash'):d.pop(k,None)
    return hashlib.sha256(json.dumps(w,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()


def advance(c,s,phase):
    n=copy.deepcopy(s);n['revision']+=1;n['phase']=phase
    if phase in ('refused','cancelled'):n['outcome']=dict(reason='Fixture pre-stop '+phase,reservation_state='none')
    return call(c,'update',expect_change=s['change_id'],expect_revision=s['revision'],record=n)


with tempfile.TemporaryDirectory(prefix='mercury-change-journal-') as tmp:
    root=Path(tmp)
    # Faulted journal copies load their real sibling project predicate too.
    for name in ('project-format.pl','project-record.pl'):
        shutil.copy2(ROOT/'packaging'/name,root/name)
    def fresh(name):
        c=root/name/'fixture';c.mkdir(parents=True);return c
    c=fresh('empty');before=files(c);o=call(c,'read')
    check('J1-empty-status-does-not-create-files',o=={'record':None} and files(c)==before,o)
    c=fresh('create');s=request(c);o=call(c,'create',record=s)
    check('J2-create-publishes-request',o==s,o)
    o=call(c,'read');check('J3-read-roundtrip',o=={'record':s},o)
    paths=files(c)
    check('J4-owner-only-records',bool(paths) and all(mode==0o600 for _,mode in paths.values()),paths)
    check('J5-origin-retained',(c/'state/agent-changes/change-one/origin.json').is_file())
    before=files(c);o=call(c,'create',record=request(c,'change-two'))
    check('J6-open-change-blocks-second-controller',bool(o.get('error')) and files(c)==before,o)
    o=advance(c,s,'preflighted');wanted=copy.deepcopy(s);wanted.update(revision=2,phase='preflighted')
    check('J7-checked-transition',o==wanted,o)
    before=files(c);o=advance(c,s,'refused')
    check('J8-stale-update-preserves-bytes',bool(o.get('error')) and files(c)==before,o)
    bad=copy.deepcopy(wanted);bad.update(revision=3,operator_request='changed authority')
    o=call(c,'update',expect_change='change-one',expect_revision=2,record=bad)
    check('J9-immutable-request-preserved',bool(o.get('error')) and files(c)==before,o)
    o=call(c,'reserve',roster=roster())
    check('J10-reservation-intent-durable',o.get('phase')=='reserving' and o.get('current_attempt')=='change-one/right/2',o)
    saved=call(c,'read').get('record');before=files(c)
    o=call(c,'reserve',roster=roster())
    check('J11-repeat-intent-idempotent',o==saved and files(c)==before,o)
    o=call(c,'confirm',roster=roster())
    check('J12-intent-does-not-prove-reservation',bool(o.get('error')) and files(c)==before,o)
    r=roster()
    if saved and saved.get('attempts'):
        receipt=saved['attempts'][0]['reservation'];r['receipts']=[receipt]
        r['roster_revision']=2;r['next_incarnation']['right']=3
    o=call(c,'confirm',roster=r)
    check('J13-exact-roster-receipt-confirms',o.get('phase')=='reserved',o)
    before=files(c);o2=call(c,'confirm',roster=r)
    check('J14-confirm-replay-does-not-write',o2==o and not o.get('error') and files(c)==before,o2)

    for label,mut in [
        ('schema',lambda s:s.update(schema=2)),('extra-key',lambda s:s.update(force=True)),
        ('project',lambda s:s.update(project_id='other')),('seat',lambda s:s.update(seat='middle')),
        ('launch',lambda s:s.update(launch_id='')),('attempt',lambda s:s.update(current_attempt='other/right/7')),
        ('phase',lambda s:s.update(phase='done')),('target',lambda s:s['target'].update(kind='codex',participant='codex')),
        ('identity',lambda s:s['collaboration'].update(inode=1)),('bad-admission',lambda s:s['admission'].update(claims='missing'))]:
        c=fresh('bad-'+label);bad=request(c);mut(bad);o=call(c,'create',record=bad)
        check('J15-create-refuses-'+label,bool(o.get('error')) and not (c/'state/agent-change.json').exists(),o)

    for label,edit in [
        ('duplicate-key',lambda raw:raw.replace('"schema": 1','"schema": 1, "schema": 1')),
        ('escaped-duplicate',lambda raw:raw.replace('"schema": 1','"schema": 1, "sc\\u0068ema": 1')),
        ('nested-duplicate',lambda raw:raw.replace('"seat": "right"','"seat": "right"').replace('"kind": "antigravity"','"kind": "antigravity", "kind": "antigravity"')),
        ('unknown-field',lambda raw:raw.replace('"schema": 1','"schema": 1, "extra": true')),
        ('truncated',lambda raw:raw[:-3]),('oversize',lambda raw:raw+' '*2097153)]:
        c=fresh('read-'+label);s=request(c);call(c,'create',record=s)
        p=c/'state/agent-change.json';p.parent.mkdir(exist_ok=True);p.write_text(edit(json.dumps(s)))
        before=files(c);o=call(c,'read')
        check('J16-read-refuses-'+label,bool(o.get('error')) and files(c)==before,o)
    for label in ('current','origin','state','archive','change-dir'):
        c=fresh('link-'+label);s=request(c);call(c,'create',record=s)
        targets={'current':c/'state/agent-change.json','origin':c/'state/agent-changes/change-one/origin.json',
            'state':c/'state','archive':c/'state/agent-changes','change-dir':c/'state/agent-changes/change-one'}
        p=targets[label]
        if not p.exists():p.parent.mkdir(parents=True,exist_ok=True);p.write_text('{}')
        dest=root/('linked-'+label);p.rename(dest);p.symlink_to(dest,target_is_directory=dest.is_dir())
        o=call(c,'read');check('J17-read-refuses-linked-'+label,bool(o.get('error')),o)
    c=fresh('origin-conflict');s=request(c);call(c,'create',record=s)
    p=c/'state/agent-changes/change-one/origin.json';p.parent.mkdir(parents=True,exist_ok=True)
    bad=copy.deepcopy(s);bad['operator_request']='unrelated';p.write_text(json.dumps(bad))
    before=files(c);o=call(c,'read')
    check('J18-origin-conflict-preserved',bool(o.get('error')) and files(c)==before,o)
    c=fresh('terminal');s=request(c);call(c,'create',record=s);o=advance(c,s,'refused')
    check('J19-prestop-refusal-terminal',o.get('phase')=='refused',o)
    newer=request(c,'change-two');o=call(c,'create',record=newer)
    check('J20-new-change-retains-terminal-history',o==newer and (c/'state/agent-changes/change-one/final.json').is_file(),o)
    o=advance(c,newer,'cancelled');o=call(c,'create',record=request(c))
    check('J21-change-id-never-reused',bool(o.get('error')),o)

    # Real independent processes contend on the same team lock. Exactly one publishes.
    c=fresh('race');one=request(c);two=request(c,'change-two')
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        outcomes=list(pool.map(lambda x:call(c,'create',record=x),(one,two)))
    check('J22-two-controllers-one-winner',sum(not x.get('error') for x in outcomes)==1,outcomes)
    saved=call(c,'read').get('record')
    check('J23-race-winner-retained',saved in (one,two) and saved in outcomes,saved)

    c=fresh('locked');s=request(c);call(c,'create',record=s)
    with (c/'state/team.lock').open('r+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        before=files(c);o=call(c,'read')
        check('J24-status-respects-held-team-lock','team lock busy' in o.get('error','') and files(c)==before,o)

    source=ROOT/'packaging/agent-change.pl'
    if source.exists():
        raw=source.read_text()
        for label,marker,guard in [
            ('before-file-sync','# CHANGE_SYNC_FILE',"if ($p =~ m{/agent-change\\.json$}) { die \"injected file sync failure\\n\" }"),
            ('after-rename','# CHANGE_SYNC_DIR',"if ($p =~ m{/agent-change\\.json$}) { die \"injected directory sync failure\\n\" }")]:
            c=fresh('fault-'+label);s=request(c);call(c,'create',record=s)
            mutant=root/(label+'.pl');mutant.write_text(raw.replace(marker,marker+'\n    '+guard))
            newer=copy.deepcopy(s);newer.update(revision=2,phase='preflighted')
            o=call(c,'update',lib=mutant,expect_change=s['change_id'],expect_revision=1,record=newer)
            seen=call(c,'read')
            check('J25-'+label+'-reports-failure','injected' in o.get('error',''),o)
            check('J26-'+label+'-preserves-observable-state',seen.get('record')==(s if label=='before-file-sync' else newer),seen)

        # Crash after reserving intent's rename, before its directory durability barrier.
        c=fresh('crash-intent');s=request(c);call(c,'create',record=s);advance(c,s,'preflighted')
        mutant=root/'crash.pl';mutant.write_text(raw.replace('# CHANGE_SYNC_DIR',
            '# CHANGE_SYNC_DIR\n    if ($p =~ m{/agent-change\\.json$}) { require POSIX; POSIX::_exit(9) }'))
        o=call(c,'reserve',lib=mutant,roster=roster())
        check('J27-reservation-crash-exits-unsuccessfully',o.get('exit')==9,o)
        before=call(c,'read').get('record');o=call(c,'reserve',roster=roster())
        check('J28-restart-reuses-exact-intent',o==before and o.get('current_attempt')=='change-one/right/2',o)

        # A visible receipt after a failed sync is not success without renewed barriers.
        mutant=root/'barrier.pl';mutant.write_text(raw.replace('sub sync_path {',
            'sub sync_path { die "injected durability barrier failure\\n";'))
        o=call(c,'reserve',lib=mutant,roster=roster())
        check('J29-idempotent-intent-reconfirms-durability','injected durability barrier' in o.get('error',''),o)
    else:
        check('J25-J29-fault-injection-implementation-missing',False)

    # The internal team writer requires both the inherited exclusive lock and the
    # durable exact reservation intent. It never changes active membership.
    def writer_fixture(label):
        c=fresh('writer-'+label)/'fixture';(c/'state').mkdir(parents=True)
        (c/'project.md').write_text('project_id: fixture\nstate: ready\n\n')
        team=dict(protocol_version=1,project_id='fixture',revision=2,phase='formed',
            lead='codex',reviewer='claude-code',work_mode='dual',active_agent='unassigned',
            mode_revision=0,assignment_revision=2,first_job='',submissions={},scores={},history=[],roster=roster())
        workflow=dict(protocol_version=1,project_id='fixture',revision=4,launch='l-one',
            ready={},receipts={},asked=0,continued=0,standing_lead='codex',task=None)
        for name,record in [('team',team),('workflow',workflow)]:
            (c/f'state/{name}.json').write_text(json.dumps(record))
        q=request(c)
        for name in ('team','workflow'):
            q['admission'][name]=workflow_digest(workflow) if name=='workflow' else hashlib.sha256((c/f'state/{name}.json').read_bytes()).hexdigest()
        call(c,'create',record=q);advance(c,q,'preflighted');call(c,'reserve',roster=roster())
        return c,team

    def writer(c,script=None,inherited=True,shared=False,**extra):
        env={'PERL_JSON_PP_USE_B':os.environ.get('PERL_JSON_PP_USE_B','0'),'PATH':'/usr/bin:/bin','HOME':str(c.parent),'LANG':'C.UTF-8',**extra}
        with (c/'state/team.lock').open('r+') as lock:
            if inherited:
                fcntl.flock(lock,fcntl.LOCK_SH if shared else fcntl.LOCK_EX)
                env['MERCURY_TEAM_LOCK_FD']=str(lock.fileno())
            p=subprocess.run(['perl',str(script or ROOT/'packaging/team.pl'),str(c),'fixture','change-reserve',
                '--change','change-one','--expect-attempt','change-one/right/2','--expect-roster-revision','1'],
                env=env,capture_output=True,text=True,timeout=8,
                pass_fds=(lock.fileno(),) if inherited else ())
            return p
    c,t=writer_fixture('happy');p=writer(c)
    after=json.loads((c/'state/team.json').read_text())
    check('W1-team-writer-reserves-once',p.returncode==0 and after.get('roster',{}).get('roster_revision')==2,p.stdout+p.stderr)
    without_roster={k:v for k,v in after.items() if k!='roster'}
    check('W2-reservation-preserves-membership-and-roles',p.returncode==0 and after['roster']['seats']==t['roster']['seats']
        and without_roster=={k:v for k,v in t.items() if k!='roster'},after)
    before=(c/'state/team.json').read_bytes();p=writer(c)
    check('W3-team-reservation-replay-no-extra-incarnation',p.returncode==0 and (c/'state/team.json').read_bytes()==before,p.stderr)
    o=call(c,'confirm',roster=after['roster'])
    check('W4-journal-confirms-team-publication',o.get('phase')=='reserved',o)
    for label,kw in [('no-lock',dict(inherited=False)),('shared-lock',dict(shared=True)),('bound-agent',dict(MERCURY_AGENT='codex'))]:
        c,t=writer_fixture(label);before=(c/'state/team.json').read_bytes();p=writer(c,**kw)
        check('W5-writer-refuses-'+label,p.returncode!=0 and (c/'state/team.json').read_bytes()==before,p.stderr)
    for label,change in [('team-authority',lambda c:(c/'state/team.json').write_text((c/'state/team.json').read_text().replace('"revision": 2','"revision": 3'))),
        ('workflow-authority',lambda c:(c/'state/workflow.json').write_text((c/'state/workflow.json').read_text().replace('l-one','l-other'))),
        ('missing-intent',lambda c:(c/'state/agent-change.json').unlink())]:
        c,t=writer_fixture(label);change(c);before=(c/'state/team.json').read_bytes();p=writer(c)
        check('W6-writer-refuses-'+label,p.returncode!=0 and (c/'state/team.json').read_bytes()==before,p.stderr)
    # Kill after team rename; replay must confirm exact visible receipt without reuse.
    c,t=writer_fixture('crash');mutroot=root/'team-mutant';mutdir=mutroot/'packaging';mutdir.mkdir(parents=True)
    for name in ('team.pl','team-model.pl','roster.pl','bootstrap.pl','agent-change.pl','agent-kinds.pl','project-format.pl','project-record.pl'):
        if (ROOT/'packaging'/name).exists():shutil.copy2(ROOT/'packaging'/name,mutdir/name)
    (mutroot/'bin').mkdir();shutil.copy2(ROOT/'bin/mercury-live',mutroot/'bin/mercury-live')
    pth=mutdir/'team.pl';raw=pth.read_text();pth.write_text(raw.replace('# SYNC_POINT_DIR',
        '# SYNC_POINT_DIR\n    require POSIX; POSIX::_exit(9);'))
    p=writer(c,script=pth)
    check('W7-team-post-rename-crash-reports-failure',p.returncode==9,p.stderr)
    before=(c/'state/team.json').read_bytes();p=writer(c)
    after=json.loads((c/'state/team.json').read_text())
    check('W8-team-crash-replay-reconciles-exact-reservation',p.returncode==0 and (c/'state/team.json').read_bytes()==before
        and after['roster']['next_incarnation']['right']==3,p.stdout+p.stderr)

    def finish(c,phase,r,reason='Operator cancelled before stop'):
        j=call(c,'read').get('record') or request(c)
        return call(c,'finish',expect_change=j['change_id'],expect_revision=j['revision'],phase=phase,reason=reason,roster=r)
    for phase in ('refused','cancelled'):
        c,t=writer_fixture('finish-'+phase)
        o=finish(c,phase,t['roster'])
        check('F1-unreserved-intent-can-'+phase,o.get('phase')==phase and o.get('outcome',{}).get('reservation_state')=='unreserved',o)
        new=request(c,'change-two');o=call(c,'create',record=new)
        check('F1-'+phase+'-allows-new-change',o==new,o)
    c,t=writer_fixture('confirm-before-cancel');p=writer(c);r=json.loads((c/'state/team.json').read_text())['roster']
    before=files(c);o=finish(c,'cancelled',r)
    check('F1-receipt-exists-must-confirm-first',p.returncode==0 and 'confirm_reservation' in o.get('error','') and files(c)==before,o)
    call(c,'confirm',roster=r);before=(c/'state/team.json').read_bytes();o=finish(c,'cancelled',r)
    check('F1-reserved-cancel-keeps-burned-incarnation',o.get('phase')=='cancelled' and o.get('outcome',{}).get('reservation_state')=='reserved'
        and (c/'state/team.json').read_bytes()==before and r['next_incarnation']['right']==3,o)
    c,t=writer_fixture('diagnostic-confirm');p=writer(c);r=json.loads((c/'state/team.json').read_text())['roster']
    o=call(c,'reserve',roster=r)
    check('N1-replay-after-team-receipt-directs-confirmation',p.returncode==0 and 'confirm_reservation' in o.get('error',''),o)

    # Test a real progress update captured before gate publication. The gate now
    # refuses ordinary progress (strict quiescence); this remains only a projection
    # fixture, not a claim that an active task passes admission.
    c=fresh('progress')/'fixture';(c/'state').mkdir(parents=True);(c/'project.md').write_text('project_id: fixture\nstate: ready\n\n')
    _,t=writer_fixture('progress-team-template')
    (c/'state/team.json').write_text(json.dumps(t))
    body='protocol_version: 1\ntask_id: fixture-task\nfrom: codex\nto: claude-code\nstatus: in-progress\n'
    (c/'HANDOFF.md').write_text(body);rid=hashlib.sha256(body.encode()).hexdigest()
    assignment=hashlib.sha256(b'dual|unassigned|codex|claude-code|0|2').hexdigest()
    w=dict(protocol_version=1,project_id='fixture',revision=4,launch='l-one',
        ready={a:assignment for a in ('codex','claude-code')},receipts={'claude-code':rid},
        receipt_assignments={'claude-code':assignment},asked=1,continued=1,standing_lead='codex',
        task=dict(id='fixture-task',request='Fixture progress',launch='l-one',status='active',resume_policy='ask',author='codex'),
        delivery=dict(id=rid,kind='legacy',stage='acknowledged',to='claude-code',**{'from':'codex'},progress_at=1))
    (c/'state/workflow.json').write_text(json.dumps(w));s=request(c)
    s['admission']['team']=hashlib.sha256((c/'state/team.json').read_bytes()).hexdigest();s['admission']['workflow']=workflow_digest(w)
    note=c/'notes/claude-code/checkpoint.md';note.parent.mkdir(parents=True);note.write_text('Fixture checkpoint.\n')
    env={'PERL_JSON_PP_USE_B':os.environ.get('PERL_JSON_PP_USE_B','0'),'PATH':'/usr/bin:/bin','HOME':str(root),'LANG':'C.UTF-8','MERCURY_AGENT':'claude-code','MERCURY_SEAT':'left',
        'MERCURY_INCARNATION':'1','MERCURY_LAUNCH_ID':'l-one','MERCURY_WORKFLOW_TEAM':json.dumps(t)}
    p=subprocess.run(['perl',str(ROOT/'packaging/workflow.pl'),str(c),'fixture','progress','--expect-request',rid,
        '--checkpoint','notes/claude-code/checkpoint.md'],env=env,capture_output=True,text=True,timeout=8)
    after=json.loads((c/'state/workflow.json').read_text())
    check('F2-real-staying-progress-writes-checkpoint',p.returncode==0 and after['delivery']['stage']=='working' and after['revision']>w['revision'],p.stdout+p.stderr)
    check('F2-progress-preserves-authority-projection',workflow_digest(after)==workflow_digest(w),after)
    call(c,'create',record=s);advance(c,s,'preflighted');call(c,'reserve',roster=t['roster'])
    p=writer(c)
    check('F2-progress-before-gate-does-not-block-reservation',p.returncode==0,p.stdout+p.stderr)
    before=(c/'state/workflow.json').read_bytes()
    p=subprocess.run(['perl',str(ROOT/'packaging/workflow.pl'),str(c),'fixture','progress','--expect-request',rid,
        '--checkpoint','notes/claude-code/checkpoint.md'],env=env,capture_output=True,text=True,timeout=8)
    check('C1-open-gate-refuses-ordinary-progress',p.returncode!=0 and 'change-one' in p.stderr
        and (c/'state/workflow.json').read_bytes()==before,p.stdout+p.stderr)


    c,t=writer_fixture('stable-refusal-exit')
    wp=c/'state/workflow.json';wp.write_text(wp.read_text().replace('l-one','l-two'));p=writer(c)
    check('F1-stable-authority-refusal-is-observed',p.returncode!=0 and 'workflow changed' in p.stderr,p.stderr)
    o=finish(c,'refused',t['roster'],reason='Workflow launch changed before reservation')
    new=request(c,'change-two');o2=call(c,'create',record=new)
    check('F1-stable-refusal-can-close-and-admit-new-request',o.get('phase')=='refused' and o2==new,(o,o2))

    # Authority fields remain significant despite ignoring the owner's checkpoint.
    for label,mut in [
        ('launch',lambda x:x.update(launch='l-other')),
        ('task-status',lambda x:x['task'].update(status='complete')),
        ('delivery-owner',lambda x:x['delivery'].update(to='codex')),
        ('delivery-stage',lambda x:x['delivery'].update(stage='accepted')),
        ('delivery-request',lambda x:x['delivery'].update(id='0'*64)),
        ('readiness',lambda x:x['ready'].update(codex='0'*64)),
        ('projection',lambda x:x.update(projection={'before':'0'*64,'after':'1'*64,'body':'new'}))]:
        bad=copy.deepcopy(w);mut(bad)
        check('F2-projection-retains-'+label,workflow_digest(bad)!=workflow_digest(w),bad)
    foreign=copy.deepcopy(w);foreign['delivery']['to']='codex';foreign2=copy.deepcopy(foreign)
    foreign2['delivery'].update(checkpoint='notes/codex/new.md',checkpoint_hash='1'*64)
    check('F2-outgoing-checkpoint-is-not-permitted-drift',workflow_digest(foreign)!=workflow_digest(foreign2))
    # Verify the production projection, not only this fixture's independent oracle.
    perl=r' require $ARGV[0]; require $ARGV[1]; my $w=JSON::PP->new->decode(do{local $/;<STDIN>}); print MercuryChange::workflow_authority_digest($w,"claude-code"); '
    samples=[w,after,foreign,foreign2]
    for label,mut in [('task',lambda x:x['task'].update(status='complete')),('ready',lambda x:x['ready'].update(codex='0'*64)),('stage',lambda x:x['delivery'].update(stage='accepted'))]:
        x=copy.deepcopy(w);mut(x);samples.append(x)
    values=[]
    for x in samples:
        proc=subprocess.run(['perl','-MJSON::PP','-e',perl,str(ROOT/'packaging/roster.pl'),str(ROOT/'packaging/agent-change.pl')],input=json.dumps(x),text=True,capture_output=True,timeout=5)
        values.append(proc.stdout if proc.returncode==0 else proc.stderr)
    check('F2-production-projection-matches-independent-oracle',values==[workflow_digest(x) for x in samples],values)

    # Orphan origins are preserved and burn only their id; reads do not adopt them.
    c=fresh('orphan-origin');s=request(c);raw=(ROOT/'packaging/agent-change.pl').read_text()
    mutant=root/'orphan.pl';mutant.write_text(raw.replace('# CHANGE_SYNC_FILE',
        '# CHANGE_SYNC_FILE\n    if ($p =~ m{/agent-change\\.json$}) { die "injected before current publication\\n" }'))
    o=call(c,'create',lib=mutant,record=s);seen=call(c,'read')
    check('N2-orphan-origin-is-not-current','injected' in o.get('error','') and seen=={'record':None}
        and (c/'state/agent-changes/change-one/origin.json').is_file(),(o,seen))
    o=call(c,'create',record=s);new=request(c,'change-two');newout=call(c,'create',record=new)
    check('N2-orphan-id-burned-new-id-available','change id already used' in o.get('error','') and newout==new,(o,newout))

print(f'agent-change journal: {passed} passed, {failed} failed',flush=True)
sys.exit(bool(failed))
