"""Plan walker/change admission ordering, with deterministic disposable barriers."""
import copy, fcntl, hashlib, json, os, shutil, signal, subprocess, sys, tempfile, time
from pathlib import Path

ROOT=Path(sys.argv[1]).resolve(); passed=failed=0
def check(label,ok,detail=''):
    global passed,failed
    if ok: passed+=1; print('PASS '+label,flush=True)
    else: failed+=1; print('FAIL '+label+' -- '+str(detail)[-600:],flush=True)

with tempfile.TemporaryDirectory(prefix='mercury-change-walker-') as td:
    h=Path(td); mh=h/'mercury'; c=mh/'projects/fixture'; s=c/'state'; live=s/'live'
    for p in (live,s/'plans',c/'plans',c/'log'): p.mkdir(parents=True,exist_ok=True)
    (mh/'.mercury-home').write_text('protocol_version: 1\nlayout: 2\n')
    (c/'project.md').write_text('protocol_version: 1\nrecord: project\nproject_id: fixture\nproject_name: Fixture\nstate: ready\nrepo_dir: '+td+'\ncreated: 2026-12-12T00:00:00Z\ncreated_by: add-project\nfinalized: 2026-12-12T00:00:00Z\n\n')
    env=dict(PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',MERCURY_COLLAB=str(c),MERCURY_HOME=str(mh),
        MERCURY_PROJECT_ID='fixture',MERCURY_LAUNCH_ID='l-one',MERCURY_WORKFLOW='0',MERCURY_FORENSICS='0',
        MERCURY_AUDIT='0',MERCURY_TELEMETRY_DISABLE='1',MERCURY_AUTO_HANDOFF='1',HANDOFF_STABLE_SECONDS='0',
        HANDOFF_STABLE_TRIES='1',PLAN_LOCK_WAIT_SECONDS='5')
    roster=dict(schema=1,roster_revision=1,seats=dict(left=dict(participant='claude-code',kind='claude',incarnation=1),right=dict(participant='codex',kind='codex',incarnation=1)),
        known=[dict(participant='claude-code',kind='claude'),dict(participant='codex',kind='codex')],next_incarnation=dict(left=2,right=2),receipts=[],launch_id='l-one',launches=['l-one'],binding=dict(mode='strict',since_launch='l-one',since_roster_revision=1))
    team=dict(protocol_version=1,project_id='fixture',revision=2,phase='formed',lead='codex',reviewer='claude-code',work_mode='dual',active_agent='unassigned',mode_revision=0,assignment_revision=2,first_job='',submissions={},scores={},history=[],roster=roster)
    (s/'team.json').write_text(json.dumps(team)); (s/'team.lock').touch(mode=0o600)
    for a in ('codex','claude-code'): (c/'log'/('handoff.'+a+'.md')).touch()
    (c/'plans/walk.md').write_text('plan_id: walk\ntitle: Walk\nautonomy: on\n## Phase 1\nphase_id: 1\ntitle: Work\nimplementer: claude-code\nvalidator: codex\nacceptance: review\nmax_revision_rounds: 2\n')
    (s/'active-plan').write_text('walk\n')
    neutral='protocol_version: 1\ntask_id: none\nfrom: none\nto: none\nstatus: done\n'
    st=c.stat(); ap=ROOT.stat(); digest=hashlib.sha256(b'fixture').hexdigest()
    request=dict(schema=1,revision=1,change_id='walker-change',project_id='fixture',collaboration=dict(path=str(c),device=st.st_dev,inode=st.st_ino),
        source_app=dict(path=str(ROOT),device=ap.st_dev,inode=ap.st_ino),launch_id='l-one',seat='right',original_tuple=roster['seats']['right'],staying_tuple=roster['seats']['left'],
        target=dict(participant='antigravity',kind='antigravity'),operator_request='Fixture change',authority=dict(roster_revision=1,team_revision=2,assignment_revision=2,mode_revision=0,work_mode='dual',active_agent='unassigned',lead='codex',reviewer='claude-code',workflow_revision=0),
        admission={k:digest for k in ('team','workflow','handoff','claims','plan','lifecycle','runtime')},phase='requested',attempts=[],current_attempt=None,conflict=None)
    jp=s/'agent-change.json'; origin=s/'agent-changes/walker-change/origin.json';origin.parent.mkdir(parents=True);origin.write_text(json.dumps(request))
    funcs=h/'functions.sh'; funcs.write_text((ROOT/'bin/mercury-live').read_text().split('case "${1:-run}"')[0])
    def reset(phase=None):
        for p in (s/'plans').glob('walk.*'):
            if p.is_dir(): shutil.rmtree(p)
            else: p.unlink()
        (c/'HANDOFF.md').write_text(neutral)
        if jp.exists(): jp.unlink()
        if phase:
            q=copy.deepcopy(request);q['phase']=phase
            if phase!='requested':q['revision']=2
            if phase=='cancelled':q['outcome']=dict(reason='Fixture cancel',reservation_state='none')
            jp.write_text('{}' if phase=='invalid' else json.dumps(q))
    def snapshot():
        return {str(p.relative_to(c)):p.read_bytes() for p in [c/'HANDOFF.md',s/'team.json',s/'active-plan',*(s/'plans').glob('*.tsv')]}
    def start(body='',root=ROOT):
        f=funcs
        if root!=ROOT:
            f=root/'functions.sh';f.write_text((root/'bin/mercury-live').read_text().split('case "${1:-run}"')[0])
        return subprocess.Popen(['/bin/bash','-c','. "$1"; LIVE_SELF_DIR="$2"; '+body+'; phase_walker_tick',
            'fixture',str(f),str(root/'bin')],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
    def finish(p,timeout=8):
        try: out,err=p.communicate(timeout=timeout);return p.returncode,out+err
        except subprocess.TimeoutExpired:
            os.killpg(p.pid,signal.SIGKILL);out,err=p.communicate();return 124,out+err
    def wait_file(path,p):
        end=time.monotonic()+5
        while not path.exists() and p.poll() is None and time.monotonic()<end:time.sleep(.01)
        return path.exists() and p.poll() is None
    for phase in ('requested','preflighted','invalid'):
        reset(phase);before=snapshot();code,out=finish(start(':'))
        check('W1-open-change-parks-'+phase,code==0 and snapshot()==before,out)
        log=(live/'dispatch.log').read_text() if (live/'dispatch.log').exists() else ''
        check('W13-open-change-refusal-observable-'+phase,'walker-refused plan=walk' in log and ('change' in log or 'journal' in log),log)
        (live/'dispatch.log').unlink(missing_ok=True)
    for phase in (None,'cancelled'):
        reset(phase);code,out=finish(start(':'))
        check('W2-normal-walker-'+str(phase),code==0 and 'status: ready' in (c/'HANDOFF.md').read_text() and (s/'plans/walk.state.tsv').exists(),out)
        check('W11-normal-walker-releases-plan-lock-'+str(phase),not (s/'plans/walk.lock').exists(),out)
    # The stable snapshot wait is outside team. Admission can finish while the
    # walker is waiting, and the resumed walker must inspect the new journal.
    reset();ready=h/'snapshot-ready';go=h/'snapshot-go'
    barrier='read_stable_handoff_snapshot() { cp "$COLLAB/HANDOFF.md" "$1"; touch "$HOME/snapshot-ready"; while [ ! -e "$HOME/snapshot-go" ]; do sleep .01; done; }'
    p=start(barrier);waiting=wait_file(ready,p);before=snapshot();got=False
    with (s/'team.lock').open('r+') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);got=True
        except BlockingIOError: pass
        if got: jp.write_text(json.dumps(request))
    go.touch();code,out=finish(p)
    check('W3-snapshot-wait-outside-team-lock',waiting and got,out)
    check('W4-admission-before-walker-prevents-write',code==0 and snapshot()==before,out)
    # The opposite ordering: the actual plan critical section already holds SH.
    # Its barrier is inserted only in the isolated test source, never production.
    reset();root=h/'held-source';shutil.copytree(ROOT/'bin',root/'bin');shutil.copytree(ROOT/'packaging',root/'packaging')
    codefile=root/'bin/mercury-live';code=codefile.read_text();anchor='acquire_plan_lock() {';assert code.count(anchor)==1
    code=code.replace(anchor,anchor+'\n  touch "$HOME/plan-entered"; while [ ! -e "$HOME/plan-go" ]; do sleep .01; done')
    codefile.write_text(code);p=start(':',root);waiting=wait_file(h/'plan-entered',p);excluded=False
    with (s/'team.lock').open('r+') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: excluded=True
    (h/'plan-go').touch();rc,out=finish(p)
    check('W5-walker-holds-team-before-plan',waiting and excluded and rc==0,out)
    # A busy plan is skipped immediately, not held across an ordinary five-second
    # component-lock wait while blocking every team transition.
    reset();(s/'plans/walk.lock').mkdir();before=snapshot();started=time.monotonic();rc,out=finish(start(':'),timeout=2)
    check('W6-busy-plan-is-nonblocking',rc==0 and time.monotonic()-started<2 and snapshot()==before,out)
    log=(live/'dispatch.log').read_text() if (live/'dispatch.log').exists() else ''
    check('W14-busy-plan-refusal-observable','walker-refused plan=walk' in log and 'plan state busy' in log,log)
    (live/'dispatch.log').unlink(missing_ok=True)
    reset();ready.unlink();go.unlink();p=start(barrier);waiting=wait_file(ready,p);before=snapshot()
    with (s/'team.lock').open('r+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX);go.touch();rc,out=finish(p,timeout=2)
    check('W7-busy-team-after-observation-is-nonblocking',waiting and rc==0 and snapshot()==before,out)
    log=(live/'dispatch.log').read_text() if (live/'dispatch.log').exists() else ''
    check('W15-busy-team-refusal-observable','walker-refused plan=walk' in log and 'team state busy' in log,log)
    # State selected before the lock is only a hint. A control can remove the
    # active pointer while stable observation is in flight.
    reset();ready.unlink();go.unlink();p=start(barrier);waiting=wait_file(ready,p)
    (s/'active-plan').write_text('');before=snapshot();go.touch();rc,out=finish(p)
    check('W8-active-plan-rechecked-after-lock',waiting and rc==0 and snapshot()==before,out)
    (s/'active-plan').write_text('walk\n')
    # The new CLI continuation is not an alternate ungated entry.
    reset('requested');before=snapshot()
    p=subprocess.run(['bash',str(ROOT/'bin/mercury-live'),'plan-tick','walk',*(['']*8)],env=env,capture_output=True,text=True,timeout=5)
    check('W9-direct-tick-still-gated',p.returncode!=0 and 'walker-change' in p.stderr and snapshot()==before,p.stdout+p.stderr)
    # Removing just the ordinary predicate from an isolated source copy lets the
    # open-journal walker mutate. This controls for unrelated fixture refusals.
    mutant=h/'mutant-source';shutil.copytree(ROOT/'bin',mutant/'bin');shutil.copytree(ROOT/'packaging',mutant/'packaging')
    helper=mutant/'packaging/bound-exec.pl';code=helper.read_text();anchor="    MercuryChange::assert_mutation($store,'ordinary writer');";assert code.count(anchor)==1
    helper.write_text(code.replace(anchor,'    # test mutant: omitted admission'))
    reset('requested');before=snapshot();rc,out=finish(start(':',mutant))
    check('W10-negative-control-gateless-walker-writes',rc==0 and snapshot()!=before,out)
    reset();(c/'log/handoff.claude-code.md').unlink();rc,out=finish(start(':'))
    check('W12-missing-participant-log-does-not-leak-lock',rc==0 and not (s/'plans/walk.lock').exists(),out)
    # Repeated refusals coalesce in the long-lived watcher. A new reason logs
    # immediately; a successful tick resets the previous refusal state.
    reset('requested'); (live/'dispatch.log').unlink(missing_ok=True)
    body='phase_walker_tick; phase_walker_tick; PHASE_WALKER_REFUSAL_AT=$((SECONDS - 61)); phase_walker_tick'
    rc,out=finish(start(body));log=(live/'dispatch.log').read_text() if (live/'dispatch.log').exists() else ''
    check('W16-identical-refusals-rate-limited',rc==0 and log.count('walker-refused')==2,log+out)
    reset('requested');(live/'dispatch.log').unlink(missing_ok=True)
    body='phase_walker_tick; rm "$COLLAB/state/agent-change.json"; mkdir "$COLLAB/state/plans/walk.lock"; phase_walker_tick'
    rc,out=finish(start(body));log=(live/'dispatch.log').read_text() if (live/'dispatch.log').exists() else ''
    check('W17-changed-refusal-logs-immediately',rc==0 and log.count('walker-refused')==2 and 'plan state busy' in log,log+out)
    reset('requested');(live/'dispatch.log').unlink(missing_ok=True)
    body='phase_walker_tick; cp "$COLLAB/state/agent-change.json" "$HOME/journal"; rm "$COLLAB/state/agent-change.json"; phase_walker_tick; cp "$HOME/journal" "$COLLAB/state/agent-change.json"'
    rc,out=finish(start(body));log=(live/'dispatch.log').read_text() if (live/'dispatch.log').exists() else ''
    check('W18-success-resets-refusal',rc==0 and log.count('walker-refused')==2,log+out)
    reset('requested')
    body=r'''dispatch_log() {
      perl -MFcntl=:flock -e 'open my $f,"+<",$ARGV[0] or exit 2; flock($f,LOCK_EX|LOCK_NB) or exit 3' "$COLLAB/state/team.lock" && touch "$HOME/log-outside-lock"
    }'''
    rc,out=finish(start(body))
    check('W19-refusal-logging-outside-team-lock',rc==0 and (h/'log-outside-lock').exists(),out)
    # A noisy unexpected child error is bounded and sanitized by the parent.
    reset();root=h/'noisy-source';shutil.copytree(ROOT/'bin',root/'bin');shutil.copytree(ROOT/'packaging',root/'packaging')
    (root/'packaging/bound-exec.pl').write_text('print STDERR "bad\\t\\n\\e" . "x" x 1000; exit 2;\n')
    (live/'dispatch.log').unlink(missing_ok=True);before=snapshot();rc,out=finish(start(':',root))
    log=(live/'dispatch.log').read_text() if (live/'dispatch.log').exists() else ''
    check('W20-child-error-bounded-single-line',rc==0 and before==snapshot() and len(log)<350 and len(log.splitlines())==1 and log.count('\t')==1 and '\x1b' not in log,log+out)
print(f'agent-change walker: {passed} passed, {failed} failed',flush=True)
sys.exit(bool(failed))
