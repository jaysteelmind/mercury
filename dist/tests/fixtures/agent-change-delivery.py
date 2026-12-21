"""Exact delivery provenance and change gate, using real canonical state readers."""
import base64,copy,fcntl,hashlib,json,os,shutil,subprocess,sys,tempfile,time
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve();passed=failed=0
def check(label,ok,detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+label,flush=True)
    else:failed+=1;print('FAIL '+label+' -- '+str(detail)[-700:],flush=True)
with tempfile.TemporaryDirectory(prefix='mercury-delivery-admission-') as td:
    h=Path(td);c=h/'fixture';s=c/'state';s.mkdir(parents=True);(s/'team.lock').touch(mode=0o600)
    env=dict(PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',MERCURY_LAUNCH_ID='l-one')
    r=dict(schema=1,roster_revision=1,seats=dict(left=dict(participant='claude-code',kind='claude',incarnation=1),right=dict(participant='codex',kind='codex',incarnation=1)),
        known=[dict(participant='claude-code',kind='claude'),dict(participant='codex',kind='codex')],next_incarnation=dict(left=2,right=2),receipts=[],launch_id='l-one',launches=['l-one'],binding=dict(mode='strict',since_launch='l-one',since_roster_revision=1))
    t=dict(protocol_version=1,project_id='fixture',revision=2,phase='formed',lead='codex',reviewer='claude-code',work_mode='dual',active_agent='unassigned',mode_revision=0,assignment_revision=2,first_job='',submissions={},scores={},history=[],roster=r)
    w=dict(protocol_version=1,project_id='fixture',revision=0,launch='l-one',ready={},receipts={},asked=0,continued=0,standing_lead='unassigned',task=None)
    def save(): (s/'team.json').write_text(json.dumps(t));(s/'workflow.json').write_text(json.dumps(w))
    save()
    def run(verb,arg,extra=None):return subprocess.run(['perl',str(ROOT/'packaging/live-admission.pl'),str(c),'fixture',verb,arg],env={**env,**(extra or {})},text=True,capture_output=True,timeout=6)
    def snapshot():return {str(p.relative_to(c)):p.read_bytes() for p in c.rglob('*') if p.is_file()}
    p=run('capture','codex');token=p.stdout.strip()
    check('D1-capture-current-tuple',p.returncode==0 and bool(token),p.stdout+p.stderr)
    before=snapshot();p=run('check',token)
    check('D2-current-tuple-check-read-only',p.returncode==0 and snapshot()==before,p.stdout+p.stderr)
    p=run('capture','codex',{'MERCURY_LAUNCH_ID':'l-old'})
    check('D3-stale-coordinator-cannot-capture',p.returncode==5 and 'launch' in p.stderr,p.stdout+p.stderr)
    for actor in ('antigravity','missing'):
        p=run('capture',actor);check('D4-inactive-candidate-'+actor,p.returncode==5 and 'participant' in p.stderr,p.stderr)
    # The same participant returning to the same seat is a different recipient.
    t['roster']['seats']['right']['incarnation']=3;t['roster']['next_incarnation']['right']=4;t['roster']['roster_revision']=3;save()
    p=run('check',token);check('D5-a-b-a-stale-incarnation',p.returncode==5 and 'tuple' in p.stderr,p.stderr)
    newer=run('capture','codex').stdout.strip();p=run('check',newer)
    check('D6-new-incarnation-accepted',p.returncode==0 and newer!=token,p.stderr)
    p=run('check',newer,{'MERCURY_LAUNCH_ID':'l-old'});check('D7-current-token-does-not-authorize-old-coordinator',p.returncode==5 and 'launch' in p.stderr,p.stderr)
    # Unrelated staying-seat identity remains exactly the same.
    stay=run('capture','claude-code').stdout.strip();t['roster']['seats']['right']['incarnation']=4;t['roster']['next_incarnation']['right']=5;t['roster']['roster_revision']=4;save()
    p=run('check',stay);check('D8-unrelated-seat-revision-not-retargeting',p.returncode==0,p.stderr)
    # A valid open request parks check but can still describe the recipient for
    # queue provenance. It never grants permission to deliver while open.
    st=c.stat();ap=ROOT.stat();digest=hashlib.sha256(b'fixture').hexdigest()
    q=dict(schema=1,revision=1,change_id='delivery-change',project_id='fixture',collaboration=dict(path=str(c),device=st.st_dev,inode=st.st_ino),source_app=dict(path=str(ROOT),device=ap.st_dev,inode=ap.st_ino),launch_id='l-one',seat='right',original_tuple=t['roster']['seats']['right'],staying_tuple=t['roster']['seats']['left'],target=dict(participant='antigravity',kind='antigravity'),operator_request='Fixture change',authority=dict(roster_revision=4,team_revision=2,assignment_revision=2,mode_revision=0,work_mode='dual',active_agent='unassigned',lead='codex',reviewer='claude-code',workflow_revision=0),admission={k:digest for k in ('team','workflow','handoff','claims','plan','lifecycle','runtime')},phase='requested',attempts=[],current_attempt=None,conflict=None)
    origin=s/'agent-changes/delivery-change/origin.json';origin.parent.mkdir(parents=True);origin.write_text(json.dumps(q));jp=s/'agent-change.json';jp.write_text(json.dumps(q))
    current=run('capture','codex');p=run('check',current.stdout.strip())
    check('D9-open-change-capture-is-not-delivery',current.returncode==0 and p.returncode==2 and 'delivery-change' in p.stderr,p.stderr)
    jp.write_text('{}');p=run('capture','codex');check('D10-malformed-gate-refuses-capture',p.returncode==2 and 'agent change' in p.stderr,p.stderr)
    jp.unlink()
    for bad in ('','legacy queue without tuple',token+'x',base64.urlsafe_b64encode(b'{}').decode().rstrip('=')):
        p=run('check',bad);check('D11-missing-or-invalid-provenance-'+str(len(bad)),p.returncode==5 and 'provenance' in p.stderr,p.stderr)
    (s/'team.json').write_text('{bad');p=run('capture','codex');check('D12-invalid-roster-is-not-default',p.returncode==2,p.stderr);save()
    (s/'workflow.json').write_text(json.dumps({**w,'launch':'l-two'}));p=run('capture','codex')
    check('D13-workflow-launch-conflict',p.returncode==5 and 'launch' in p.stderr,p.stderr);save()
    (s/'workflow.json').unlink();p=run('capture','codex');check('D14-strict-missing-workflow-refuses',p.returncode==2,p.stderr);save()
    # Genuine untouched legacy state is distinct from strict state. It cannot
    # carry a token into the first strict launch even with the same names.
    (s/'team.json').unlink();(s/'workflow.json').unlink();legacy=run('capture','codex',{'MERCURY_LAUNCH_ID':''})
    p=run('check',legacy.stdout.strip(),{'MERCURY_LAUNCH_ID':''});check('D15-explicit-legacy-token',legacy.returncode==0 and p.returncode==0,p.stderr)
    save();p=run('check',legacy.stdout.strip());check('D16-legacy-token-not-promoted-to-strict',p.returncode==5,p.stderr)
    # Metadata changes do not retarget a participant; only its exact identity
    # and the independent coordinator/workflow launch authority matter here.
    current=run('capture','codex').stdout.strip();w['revision']=4;save();p=run('check',current)
    check('D17-workflow-metadata-does-not-change-recipient',p.returncode==0,p.stderr)
    (s/'workflow.json').write_text('{bad');p=run('capture','codex');check('D18-malformed-workflow-refuses',p.returncode==2 and 'JSON' in p.stderr,p.stderr);save()
    (s/'team.json').write_text('{"roster":null,"roster":'+json.dumps(t['roster'])+'}')
    p=run('capture','codex');check('D19-duplicate-team-key-refuses',p.returncode==2 and 'duplicate' in p.stderr,p.stderr);save()
    # Deterministic race: a check waiting behind publication must read the new
    # tuple under its lock. The barrier exists only in this isolated source.
    root=h/'race-source';shutil.copytree(ROOT/'packaging',root/'packaging');shutil.copytree(ROOT/'bin',root/'bin')
    helper=root/'packaging/live-admission.pl';code=helper.read_text();anchor="        my $exclusive=MercuryBootstrap::inherited_ex_lock($collab);";assert code.count(anchor)==1
    ready=h/'before-lock';code=code.replace(anchor,'        open(my $notice, ">'+str(ready)+'") or die $!;close $notice;\n'+anchor);helper.write_text(code)
    with (s/'team.lock').open('r+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        child=subprocess.Popen(['perl',str(helper),str(c),'fixture','check',current],env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        until=time.monotonic()+2
        while not ready.exists() and child.poll() is None and time.monotonic()<until:time.sleep(.01)
        waiting=ready.exists() and child.poll() is None
        t['roster']['seats']['right']['incarnation']=5;t['roster']['next_incarnation']['right']=6;t['roster']['roster_revision']=5;save()
    out,err=child.communicate(timeout=6)
    check('D20-waiting-check-reads-published-tuple',waiting and child.returncode==5 and 'tuple' in err,out+err)
    # Real queue functions retain the captured tuple; the input endpoint is an
    # inert recorder. These controls do not claim final-keystroke serialization.
    live=s/'live';live.mkdir();funcs=h/'functions.sh';funcs.write_text((ROOT/'bin/mercury-live').read_text().split('case "${1:-run}"')[0])
    queue=live/'queued-codex.prompts';sent=h/'sent'
    shellenv={**env,'MERCURY_HOME':str(c),'MERCURY_COLLAB':str(c),'MERCURY_PROJECT_ID':'fixture','MERCURY_WORKFLOW':'0','MERCURY_AUDIT':'0','MERCURY_FORENSICS':'0','MERCURY_LIVE_DIR':str(live)}
    def shell(body,extra=None):return subprocess.run(['bash','-c','. "$1"; LIVE_SELF_DIR="$2"; '+body,'fixture',str(funcs),str(ROOT/'bin')],env={**shellenv,**(extra or {})},capture_output=True,text=True,timeout=10)
    send='send_prompt_to_agent() { printf "%s\\n" "${7:-missing}" >> "$HOME/sent"; LAST_INBOX_FILE=""; return 0; }; '
    token=run('capture','codex').stdout.strip()
    p=shell('queue_prompt codex payload - fixture handoff "$TOKEN"',{'TOKEN':token})
    check('Q1-queue-persists-original-tuple',p.returncode==0 and queue.read_text()=='-\tfixture\thandoff\t'+token+'\tpayload\n',p.stdout+p.stderr)
    # A tuple captured before a failed send must survive an incarnation change
    # before queue append, rather than being silently refreshed at append time.
    t['roster']['seats']['right']['incarnation']=6;t['roster']['next_incarnation']['right']=7;t['roster']['roster_revision']=6;save()
    queue.unlink();p=shell('queue_prompt codex payload - fixture handoff "$TOKEN"',{'TOKEN':token})
    check('Q2-append-does-not-retarget-old-attempt',p.returncode==0 and token in queue.read_text(),p.stdout+p.stderr)
    p=shell(send+'flush_agent_queue codex')
    check('Q3-stale-incarnation-retired-without-send',p.returncode==0 and not sent.exists() and not queue.read_text(),p.stdout+p.stderr)
    sent.unlink(missing_ok=True);token=run('capture','codex').stdout.strip()
    p=shell('queue_prompt codex payload - fixture handoff "$TOKEN"',{'TOKEN':token});jp.write_text(json.dumps(q));before=queue.read_bytes()
    p=shell(send+'flush_agent_queue codex')
    check('Q4-open-change-parks-queued-work',p.returncode==0 and not sent.exists() and queue.read_bytes()==before,p.stdout+p.stderr);jp.unlink()
    p=shell(send+'flush_agent_queue codex')
    check('Q5-current-queue-passes-same-tuple',p.returncode==0 and sent.exists() and sent.read_text()==token+'\n' and not queue.read_text(),p.stdout+p.stderr)
    sent.unlink(missing_ok=True);queue.write_text('-\tlegacy\thandoff\tpayload\n');p=shell(send+'flush_agent_queue codex')
    check('Q6-legacy-row-never-guesses-provenance',p.returncode==0 and not sent.exists() and not queue.read_text(),p.stdout+p.stderr)
    p=shell('queue_prompt codex payload - fixture handoff "$TOKEN"',{'TOKEN':token})
    replacement='-\treplacement\thandoff\t'+token+'\tnew payload\n'
    p=shell('send_prompt_to_agent() { printf "%s" "$REPLACEMENT" > "$(queue_file codex)"; LAST_INBOX_FILE=""; return 0; }; flush_agent_queue codex',{'REPLACEMENT':replacement})
    check('Q7-retirement-preserves-concurrent-replacement',p.returncode==0 and queue.read_text()==replacement,p.stdout+p.stderr)
    queue.write_text(replacement)
    p=shell('send_prompt_to_agent() { [ ! -d "$(queue_lock_dir codex)" ] || touch "$HOME/queue-lock-during-send"; LAST_INBOX_FILE=""; return 0; }; flush_agent_queue codex')
    check('Q8-send-does-not-hold-queue-state-lock',p.returncode==0 and not (h/'queue-lock-during-send').exists(),p.stdout+p.stderr)
    # A priority prepend moves the in-flight row; it must still be retired once.
    for priority in ('team:9:formed','workflow:continue'):
        queue.write_text('');sent.unlink(missing_ok=True)
        p=shell('queue_prompt codex "handoff payload" - fixture handoff "$TOKEN"',{'TOKEN':token})
        assert p.returncode==0,p.stderr
        p=shell('send_prompt_to_agent() { printf "%s|%s\\n" "$4" "$2" >> "$HOME/sent"; queue_prompt codex "priority notice" - "$PRIORITY" handoff "$TOKEN"; LAST_INBOX_FILE=""; return 0; }; flush_agent_queue codex',{'TOKEN':token,'PRIORITY':priority})
        expected='-\t'+priority+'\thandoff\t'+token+'\tpriority notice\n'
        check('Q11-prepend-retains-priority-retires-delivered-'+priority,p.returncode==0 and queue.read_text()==expected,p.stdout+p.stderr+queue.read_text())
        p=shell('send_prompt_to_agent() { printf "%s|%s\\n" "$4" "$2" >> "$HOME/sent"; LAST_INBOX_FILE=""; return 0; }; flush_agent_queue codex; flush_agent_queue codex')
        check('Q12-prepend-delivers-original-once-'+priority,p.returncode==0 and sent.read_text().splitlines()==['fixture|handoff payload',priority+'|priority notice'] and queue.read_text()=='',p.stdout+p.stderr+sent.read_text())
    # Capture failure must leave a diagnostic even for a non-reconciled peer wake.
    queue.unlink(missing_ok=True);sent.unlink(missing_ok=True)
    p=shell(send+'deliver_or_queue_prompt codex peer payload - peer peer',{'MERCURY_LAUNCH_ID':'l-stale'})
    log=(live/'dispatch.log').read_text() if (live/'dispatch.log').exists() else ''
    check('Q13-capture-failure-is-observable',p.returncode!=0 and not queue.exists() and not sent.exists() and 'capture-failed agent=codex' in log and 'launch conflict' in log,p.stdout+p.stderr+log[-500:])
    # Match bytes literally and remove only one row, not all identical retries.
    row='-\tfixture\thandoff\t'+token+'\tpayload\\with\\slashes\tand tab'
    queue.write_text('priority\n'+row+'\n'+row+'\ntrailing\n')
    p=shell('retire_queue_entry codex "$ROW" drained delivered',{'ROW':row})
    check('Q14-retirement-removes-one-exact-row',p.returncode==0 and queue.read_text()=='priority\n'+row+'\ntrailing\n',p.stdout+p.stderr+queue.read_text())
    for keep in (True,False):
        old=t['roster']['seats']['right']['incarnation'];new=old+1
        next_team=copy.deepcopy(t);next_team['roster']['seats']['right']['incarnation']=new
        next_team['roster']['next_incarnation']['right']=new+1;next_team['roster']['roster_revision']+=1
        source=(ROOT/'bin/mercury-live').read_text().split('case "${1:-run}"')[0]
        if not keep:
            anchor='  queue_prompt "$agent" "$prompt" "$expected_fp" "$cap_key" "$transport" "$tuple" || return 1'
            assert source.count(anchor)==1;source=source.replace(anchor,anchor.replace(' "$tuple"',''))
        funcs.write_text(source);queue.unlink(missing_ok=True)
        p=shell('send_prompt_to_agent() { printf "%s" "$NEW_TEAM" > "$COLLAB/state/team.json"; return 2; }; deliver_or_queue_prompt codex race payload - race handoff',{'NEW_TEAM':json.dumps(next_team)})
        encoded=queue.read_text().split('\t')[3] if queue.exists() else ''
        try: queued=json.loads(base64.urlsafe_b64decode(encoded+'='*((-len(encoded))%4)))
        except (ValueError,TypeError):queued={}
        label='Q9-failed-send-keeps-original-tuple' if keep else 'Q10-negative-control-refreshes-after-failed-send'
        check(label,p.returncode==0 and queued.get('incarnation')==(old if keep else new),p.stdout+p.stderr)
        t=next_team
    funcs.write_text((ROOT/'bin/mercury-live').read_text().split('case "${1:-run}"')[0])
print(f'agent-change delivery admission: {passed} passed, {failed} failed',flush=True)
sys.exit(bool(failed))
