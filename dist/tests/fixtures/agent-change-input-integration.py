"""Caller provenance survives UI waits; real admission/leaf with an inert key endpoint."""
import copy,fcntl,hashlib,json,os,shlex,shutil,subprocess,sys,tempfile,time
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve();passed=failed=0
def check(label,ok,detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+label,flush=True)
    else:failed+=1;print('FAIL '+label+' -- '+str(detail)[-1000:],flush=True)
with tempfile.TemporaryDirectory(prefix='mercury-input-integration-') as td:
    h=Path(td);mh=h/'mercury';c=mh/'projects/fixture';s=c/'state';live=s/'live';live.mkdir(parents=True)
    (mh/'.mercury-home').write_text('protocol_version: 1\nlayout: 2\n')
    (c/'project.md').write_text('protocol_version: 1\nrecord: project\nproject_id: fixture\nproject_name: Fixture\nstate: ready\nrepo_dir: '+td+'\ncreated: 2026-12-12T00:00:00Z\ncreated_by: add-project\nfinalized: 2026-12-12T00:00:00Z\n\n')
    (s/'team.lock').touch(mode=0o600)
    env=dict(PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',MERCURY_HOME=str(mh),MERCURY_COLLAB=str(c),MERCURY_PROJECT_ID='fixture',MERCURY_LAUNCH_ID='l-one',MERCURY_WORKFLOW='0',MERCURY_FORENSICS='0',MERCURY_AUDIT='0',MERCURY_LEFT_PANE='%1',MERCURY_RIGHT_PANE='%2',MERCURY_AUTO_INPUT='1')
    roster=dict(schema=1,roster_revision=1,seats=dict(left=dict(participant='claude-code',kind='claude',incarnation=1),right=dict(participant='codex',kind='codex',incarnation=1)),known=[dict(participant='claude-code',kind='claude'),dict(participant='codex',kind='codex')],next_incarnation=dict(left=2,right=2),receipts=[],launch_id='l-one',launches=['l-one'],binding=dict(mode='strict',since_launch='l-one',since_roster_revision=1))
    team=dict(protocol_version=1,project_id='fixture',revision=2,phase='formed',lead='codex',reviewer='claude-code',work_mode='dual',active_agent='unassigned',mode_revision=0,assignment_revision=2,first_job='',submissions={},scores={},history=[],roster=roster)
    workflow=dict(protocol_version=1,project_id='fixture',revision=0,launch='l-one',ready={},receipts={},asked=0,continued=0,standing_lead='unassigned',task=None)
    def save(): (s/'team.json').write_text(json.dumps(team));(s/'workflow.json').write_text(json.dumps(workflow))
    def advance(seat='right'):
        with (s/'team.lock').open('r+') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            roster['seats'][seat]['incarnation']+=1;roster['next_incarnation'][seat]+=1;roster['roster_revision']+=1;save()
    save()
    def capture(actor='codex'):
        p=subprocess.run(['perl',str(ROOT/'packaging/live-admission.pl'),str(c),'fixture','capture',actor],env=env,text=True,capture_output=True,timeout=5)
        assert p.returncode==0,p.stderr
        return p.stdout.strip()
    token=capture();claude=capture('claude-code')
    tools=h/'tools';tools.mkdir();endpoint=tools/'tmux';sent=h/'sent'
    endpoint.write_text('''#!/usr/bin/python3
import fcntl,json,os,sys
from pathlib import Path
h=Path(os.environ['HOME']);c=Path(os.environ['MERCURY_COLLAB'])
with (c/'state/team.lock').open('r+') as lock:
    held=True
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);held=False
    except BlockingIOError:pass
    with (h/'sent').open('a') as f:f.write(json.dumps(dict(argv=sys.argv[1:],held=held))+'\\n')
args=sys.argv[1:]
if '-l' in args:
    idx=args.index('-l')+1
    if args[idx]=='--':idx+=1
    (h/'draft').write_text(args[idx])
elif 'C-m' in args or 'C-u' in args:(h/'draft').write_text('')
''');endpoint.chmod(0o700)
    env['PATH']=str(tools)+':/usr/bin:/bin'
    funcs=h/'functions.sh'
    # Stub only UI observations/ordinary workflow routing. The admission capture,
    # check and final key leaf are production code, never shell stubs.
    prelude=r'''
export PATH="$HOME/tools:/usr/bin:/bin"
CODEX_SUBMIT_SETTLE_SECONDS=0; CODEX_SUBMIT_VERIFY_SECONDS=0; CODEX_SUBMIT_RETRY_SECONDS=0; AUTO_DISPATCH_CAP=0
prompt_transport_allowed() { return 0; }; workflow_delivery_gate() { return 0; }; team_delivery_gate() { return 0; }
shutdown_active() { return 1; }; pane_accepts_input() { return 0; }; pane_looks_busy() { return 1; }
resolve_agent_pane() { if [ "$1" = codex ]; then echo %2; else echo %1; fi; }
pane_ready_for_auto_input() {
  if [ -s "$HOME/draft" ]; then PANE_READY_REASON=exact-wake-draft; else PANE_READY_REASON=empty-prompt; fi
  return 0
}
pane_has_generated_prompt_draft() { return 1; }
sleep() { :; }
'''
    def start(body,extra=None,root=ROOT):
        funcs.write_text((root/'bin/mercury-live').read_text().split('case "${1:-run}"')[0])
        return subprocess.Popen(['/bin/bash','-c','. "$1"; LIVE_SELF_DIR="$2"; '+prelude+'\n'+body,'fixture',str(funcs),str(root/'bin')],env={**env,'TOKEN':token,'CLAUDE_TOKEN':claude,**(extra or {})},text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    def finish(p):
        try:out,err=p.communicate(timeout=8);return p.returncode,out+err
        except subprocess.TimeoutExpired:p.kill();out,err=p.communicate();return 124,out+err
    def run(body,**kw):return finish(start(body,**kw))
    def reset():
        for p in (sent,h/'draft',live/'claude-wake-draft.json',live/'claude-feedback-dismissed'):p.unlink(missing_ok=True)
    def rows():return [json.loads(line) for line in sent.read_text().splitlines()] if sent.exists() else []
    def held():return bool(rows()) and all(row['held'] for row in rows())
    for actor in ('codex','claude-code'):
        reset();rc,out=run('send_prompt_to_agent '+actor+' payload test key - workflow')
        check('C1-current-direct-'+actor,rc==0 and held() and any('C-m' in row['argv'] for row in rows()),(rc,out,rows()))
    stale=token;advance();token=capture()
    reset();rc,out=run('send_prompt_to_agent codex payload test key - workflow "$STALE"',extra={'STALE':stale})
    check('C2-supplied-stale-token-refuses-all-keys',rc!=0 and not rows(),(rc,out,rows()))
    reset();rc,out=run('send_prompt_to_agent_locked codex payload test key - workflow "$STALE"',extra={'STALE':stale})
    check('C3-locked-entry-also-consumes-supplied-token',rc!=0 and not rows(),(rc,out,rows()))
    reset();rc,out=run('submit_text_to_agent codex %2 payload "$STALE"',extra={'STALE':stale})
    check('C4-low-level-submit-cannot-recapture-stale-token',rc!=0 and not rows(),(rc,out,rows()))
    # Open journal must stop direct sends before either keys or a draft record.
    st=c.stat();ap=ROOT.stat();digest=hashlib.sha256(b'fixture').hexdigest()
    q=dict(schema=1,revision=1,change_id='input-change',project_id='fixture',collaboration=dict(path=str(c),device=st.st_dev,inode=st.st_ino),source_app=dict(path=str(ROOT),device=ap.st_dev,inode=ap.st_ino),launch_id='l-one',seat='right',original_tuple=copy.deepcopy(roster['seats']['right']),staying_tuple=copy.deepcopy(roster['seats']['left']),target=dict(participant='antigravity',kind='antigravity'),operator_request='Fixture change',authority=dict(roster_revision=roster['roster_revision'],team_revision=2,assignment_revision=2,mode_revision=0,work_mode='dual',active_agent='unassigned',lead='codex',reviewer='claude-code',workflow_revision=0),admission={k:digest for k in ('team','workflow','handoff','claims','plan','lifecycle','runtime')},phase='requested',attempts=[],current_attempt=None,conflict=None)
    jp=s/'agent-change.json';origin=s/'agent-changes/input-change/origin.json';origin.parent.mkdir(parents=True);origin.write_text(json.dumps(q));jp.write_text(json.dumps(q))
    for actor in ('codex','claude-code'):
        reset();rc,out=run('send_prompt_to_agent '+actor+' payload test key - workflow')
        check('C5-open-change-blocks-direct-'+actor,rc!=0 and not rows() and not (live/'claude-wake-draft.json').exists(),(rc,out,rows()))
    jp.unlink()
    # Actual submit's settle wait is outside team, then Enter uses the old tuple.
    barrier=r'''sleep() { touch "$HOME/settling"; while [ ! -e "$HOME/settled" ]; do command sleep .01; done; }
submit_text_to_agent codex %2 payload "$TOKEN"'''
    def race(root=ROOT):
        reset()
        for p in (h/'settling',h/'settled'):p.unlink(missing_ok=True)
        p=start(barrier,root=root);until=time.monotonic()+4
        while not (h/'settling').exists() and p.poll() is None and time.monotonic()<until:time.sleep(.01)
        waiting=(h/'settling').exists() and p.poll() is None;unlocked=False
        try:advance();unlocked=True
        except BlockingIOError:pass
        (h/'settled').touch();rc,out=finish(p)
        return waiting,unlocked,rc,out
    waiting,unlocked,rc,out=race()
    check('C6-text-settle-wait-releases-team',waiting and unlocked,(rc,out,rows()))
    check('C7-publication-between-text-and-enter-stops-enter',rc!=0 and len(rows())==1 and '-l' in rows()[0]['argv'] and held(),(rc,out,rows()))
    token=capture()
    # Retry and destructive clear branches must use the caller's original token.
    for goal in (False,True):
        for maxtries in (0,1):
            reset();name='goal' if goal else 'generated'
            body=('pane_has_codex_goal_resume_draft() { return 0; }; ensure=ensure_codex_goal_resume_submitted' if goal else 'pane_has_generated_prompt_draft() { return 0; }; ensure=ensure_codex_generated_prompt_submitted')
            rc,out=run(body+'; CODEX_SUBMIT_RETRY_COUNT='+str(maxtries)+'; "$ensure" codex %2 "$STALE"',extra={'STALE':stale})
            check('C8-stale-'+name+('-clear' if maxtries==0 else '-retry'),rc!=0 and not rows(),(rc,out,rows()))
    for goal in (False,True):
        for maxtries in (0,1):
            reset();name='goal' if goal else 'generated'
            body=('pane_has_codex_goal_resume_draft() { return 0; }; ensure=ensure_codex_goal_resume_submitted' if goal else 'pane_has_generated_prompt_draft() { return 0; }; ensure=ensure_codex_generated_prompt_submitted')
            rc,out=run(body+'; CODEX_SUBMIT_RETRY_COUNT='+str(maxtries)+'; "$ensure" codex %2 "$TOKEN"')
            check('C15-current-'+name+('-clear' if maxtries==0 else '-retry'),rc==1 and held() and len(rows())==maxtries+1 and rows()[-1]['argv'][-1]=='C-u',(rc,out,rows()))
    reset();rc,out=run('dismiss_claude_feedback claude-code %1 "" "$CLAUDE_TOKEN"')
    check('C16-current-feedback-uses-leaf',rc==0 and held() and rows()[0]['argv'][-3:]==['-l','--','0'],(rc,out,rows()))
    reset();rc,out=run('pane_codex_goal_blocked_resume_ready() { return 0; }; pane_has_codex_goal_resume_draft() { return 1; }; maybe_resume_codex_goal codex %2 "$TOKEN"')
    check('C17-current-goal-resume-uses-leaf',rc==0 and held() and len(rows())==2 and rows()[0]['argv'][-1]=='/goal resume',(rc,out,rows()))
    # Claude's exact wake retry also keeps its original token across screen wait.
    reset();(h/'settling').unlink(missing_ok=True);(h/'settled').unlink(missing_ok=True)
    body=r'''sleep() { touch "$HOME/settling"; while [ ! -e "$HOME/settled" ]; do command sleep .01; done; }
submit_claude_wake claude-code %1 'Mercury wake: read /fixture/inbox.md' key workflow - "$CLAUDE_TOKEN"'''
    p=start(body);until=time.monotonic()+4
    while not (h/'settling').exists() and p.poll() is None and time.monotonic()<until:time.sleep(.01)
    waiting=(h/'settling').exists() and p.poll() is None;advance('left');(h/'settled').touch();rc,out=finish(p)
    check('C18-claude-wake-publication-stops-enter',waiting and rc!=0 and len(rows())==1 and held() and '-l' in rows()[0]['argv'],(rc,out,rows()))
    claude=capture('claude-code')
    reset();oldclaude=claude;advance('left');claude=capture('claude-code')
    rc,out=run('dismiss_claude_feedback claude-code %1 "" "$STALE"',extra={'STALE':oldclaude})
    check('C9-feedback-dismissal-retains-token',rc!=0 and not rows(),(rc,out,rows()))
    wake='Mercury wake: read /fixture/inbox.md and follow it only if still applicable.'
    def remember(tok):
        return run('remember_claude_wake %1 "$WAKE" "$RECORD_TOKEN"',extra={'WAKE':wake,'RECORD_TOKEN':tok})
    reset();rc,out=remember(oldclaude);assert rc==0,(rc,out);(h/'draft').write_text(wake)
    rc,out=run('cleanup_claude_wake',extra={'WAKE':wake})
    check('C10-old-owned-draft-cannot-clear-new-incarnation',rc==0 and not rows(),(rc,out,rows()))
    reset();rc,out=remember(claude);assert rc==0,(rc,out);(h/'draft').write_text(wake)
    rc,out=run('cleanup_claude_wake')
    check('C11-current-owned-draft-clears-through-leaf',rc==0 and held() and rows()[0]['argv'][-2:]==['C-e','C-u'] and not (live/'claude-wake-draft.json').exists(),(rc,out,rows()))
    reset();rc,out=remember(claude);before=(live/'claude-wake-draft.json').read_bytes()
    rc,out=run('forget_claude_wake "$STALE"',extra={'STALE':oldclaude})
    check('C12-old-forget-cannot-remove-new-record',(live/'claude-wake-draft.json').exists() and (live/'claude-wake-draft.json').read_bytes()==before,(rc,out))
    # No generic low-level entry can mint new authority for an omitted token.
    reset();rc,out=run('submit_text_to_agent codex %2 payload')
    check('C13-missing-low-level-token-refuses',rc!=0 and not rows(),(rc,out,rows()))
    reset();rc,out=remember(claude);record=live/'claude-wake-draft.json';v=json.loads(record.read_text());v['version']=1;v.pop('tuple');record.write_text(json.dumps(v));(h/'draft').write_text(wake)
    rc,out=run('cleanup_claude_wake')
    check('C19-old-format-record-grants-no-clear-authority',rc==0 and not rows() and (h/'draft').read_text()==wake,(rc,out,rows()))
    reset();rc,out=run('send_prompt_to_agent codex payload test key - workflow ""')
    check('C20-explicit-empty-token-is-not-recaptured',rc!=0 and not rows(),(rc,out,rows()))
    # Shell routing separates stale recipient authority from workflow/assignment
    # suppression, while preserving the Perl helper's public exit-five contract.
    def dispatch_text():
        return (live/'dispatch.log').read_text() if (live/'dispatch.log').exists() else ''
    for point in ('early', 'key', 'verify'):
        reset(); (live/'dispatch.log').unlink(missing_ok=True)
        body='live_delivery_capture() { printf "%s\\n" "$STALE"; }; '
        if point == 'key': body+='live_delivery_check() { return 0; }; '
        if point == 'verify':
            body='live_delivery_capture() { printf "%s\\n" "$TOKEN"; }; ensure_codex_generated_prompt_submitted() { live_input_key codex %2 "$STALE" keys C-m; }; '
        rc,out=run(body+'deliver_or_queue_prompt codex test payload - key workflow',extra={'STALE':stale})
        log=dispatch_text()
        check('C21-stale-direct-reason-'+point,rc==0 and 'stale-recipient agent=codex' in log and 'assignment-suppressed' not in log and (point=='verify' or not rows()),(rc,out,log,rows()))
    for point in ('early', 'key'):
        reset();(live/'dispatch.log').unlink(missing_ok=True)
        (live/'queued-codex.prompts').unlink(missing_ok=True)
        body='queue_prompt codex payload - key workflow "$STALE"; '
        if point=='key':body+='live_delivery_check() { return 0; }; '
        rc,out=run(body+'flush_agent_queue codex',extra={'STALE':stale})
        log=dispatch_text();qfile=live/'queued-codex.prompts'
        check('C22-stale-queued-reason-'+point,rc==0 and 'stale-recipient agent=codex' in log and 'assignment-suppressed' not in log and not rows() and (not qfile.exists() or not qfile.read_text()),(rc,out,log))
    reset();(live/'dispatch.log').unlink(missing_ok=True)
    rc,out=run('workflow_delivery_gate() { return 5; }; deliver_or_queue_prompt codex test payload - key workflow')
    log=dispatch_text()
    check('C23-real-assignment-suppression-keeps-reason',rc==0 and 'assignment-suppressed' in log and 'stale-recipient' not in log and not rows(),(rc,out,log))
    reset();rc,out=run('live_delivery_check "$STALE"',extra={'STALE':stale})
    check('C24-stale-check-shell-code',rc==6 and not rows(),(rc,out))
    reset();rc,out=run('live_input_key codex %2 "$STALE" keys C-m',extra={'STALE':stale})
    check('C25-stale-key-shell-code',rc==6 and not rows(),(rc,out))
    for reason in ('stale-recipient', 'walker-refused'):
        rc,out=run('m_dispatch_outcome '+reason)
        check('C26-refusal-telemetry-is-blocked-'+reason,rc==0 and out=='blocked',(rc,out))
    # A narrow original-token mutant should submit Enter after the same race.
    root=h/'mutant';shutil.copytree(ROOT/'bin',root/'bin');shutil.copytree(ROOT/'packaging',root/'packaging')
    codefile=root/'bin/mercury-live';code=codefile.read_text();anchor='  live_input_key "$agent" "$pane" "$tuple" keys C-m || return $?'
    if anchor in code:
        codefile.write_text(code.replace(anchor,'  tuple="$(live_delivery_capture "$agent")" || return $?\n'+anchor,1))
        waiting,unlocked,rc,out=race(root)
        check('C14-negative-control-recaptured-enter-crosses-incarnation',waiting and unlocked and rc==0 and len(rows())==2 and 'C-m' in rows()[-1]['argv'],(rc,out,rows()))
    else:check('C14-negative-control-recaptured-enter-crosses-incarnation',False,'caller leaf not implemented')
print(f'agent-change input integration: {passed} passed, {failed} failed',flush=True)
sys.exit(bool(failed))
