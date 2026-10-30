# 2026-09-24 — protocol_version: 1
"""Startup authorization and review delivery, isolated from the live collaboration."""
import hashlib, json, os, subprocess, sys, tempfile
from pathlib import Path
src = Path(sys.argv[1]).resolve()
passed = 0
def check(label, value, detail=''):
    global passed
    assert value, label + ': ' + str(detail)[-3000:]
    passed += 1
    print('PASS ' + label, flush=True)
check('workflow command ships', (src/'bin/mercury-workflow').is_file())
with tempfile.TemporaryDirectory(prefix='mercury-workflow-') as td:
    home=Path(td); repo=home/'repo'; repo.mkdir()
    env=dict(HOME=td,PATH='/usr/bin:/bin',SHELL='/bin/bash',LANG='C.UTF-8',
             MERCURY_FORENSICS='0',MERCURY_TELEMETRY_DISABLE='1',MERCURY_DISABLE_LOCAL_PROFILE='1')
    def run(*args, extra=None):
        return subprocess.run(args, env={**env,**(extra or {})}, capture_output=True,text=True,timeout=20)
    def must(*args, extra=None):
        p=run(*args,extra=extra); assert p.returncode==0,(args,p.stdout,p.stderr); return p.stdout
    must(str(src/'bin/mercury-init'),str(home/'.mercury'))
    must(str(src/'bin/mercury'),'add-project','Workflow',str(repo))
    c=home/'.mercury/projects/workflow'
    bound=dict(MERCURY_HOME=str(home/'.mercury'),MERCURY_COLLAB=str(c),MERCURY_PROJECT_ID='workflow',
               MERCURY_LAUNCH_ID='l-one',MERCURY_WORKFLOW='1')
    def team(*args):return run(str(src/'bin/mercury-team'),*args,extra=bound)
    assert team('set','jaiharness','--expect-revision','0','--operator-request','Jaiharness leads.').returncode==0
    def work(*args,agent=None,extra=None):
        e={**bound,**(extra or {})}
        if agent: e['MERCURY_AGENT']=agent
        return run(str(src/'bin/mercury'),'workflow',*args,extra=e)
    def state():
        p=work('status');assert p.returncode==0,p.stderr;return json.loads(p.stdout)
    def ready(agent):
        p=work('ready',agent=agent);assert p.returncode==0,p.stderr
    def baton(status='needs-validation',to='claude-code',task='task-one',updated='one'):
        (c/'HANDOFF.md').write_text('protocol_version: 1\ntask_id: '+task+'\nfrom: jaiharness\nto: '+to+'\nstatus: '+status+'\nupdated: '+updated+'\n')
        return hashlib.sha256((c/'HANDOFF.md').read_bytes()).hexdigest()
    baton()
    check('status is read-only before boot',state()['phase']=='loading' and not (c/'state/workflow.json').exists())
    check('boot succeeds',work('boot').returncode==0)
    check('old task cannot run on launch',work('gate','task-one').returncode!=0)
    ready('jaiharness')
    check('lead waits for reviewer readiness',work('ask',agent='jaiharness').returncode!=0)
    ready('claude-code')
    check('both ready produces one lead question',state()['phase']=='ask-user' and work('ask',agent='claude-code').returncode!=0)
    check('lead claims question once',work('ask',agent='jaiharness').returncode==0 and work('ask',agent='jaiharness').returncode!=0)
    check('ordinary startup mention cannot authorize',work('gate','task-one').returncode!=0)
    check('actual request required',work('start','task-one','--operator-request',' ',agent='jaiharness').returncode!=0)
    check('reviewer cannot silently activate a task',work('start','task-one','--operator-request','Finish it.',agent='claude-code').returncode!=0)
    check('operator task activates workflow',work('start','task-one','--operator-request','Finish the pending task.',agent='jaiharness').returncode==0)
    check('only authorized task runs',work('gate','task-one').returncode==0 and work('gate','different-task').returncode!=0)
    rev=json.loads(team('status').stdout)['revision']
    assert team('set','jaiharness','--expect-revision',str(rev),'--operator-request','Keep Jaiharness as lead.').returncode==0
    check('unchanged roles preserve readiness after team audit update',work('gate','task-one').returncode==0)
    rid=baton()
    (c/'log/handoff.claude-code.md').write_text('claude-code: startup read task-one\n')
    check('log mention is not pickup',work('received','claude-code').returncode!=0)
    check('wrong actor or revision cannot acknowledge',work('ack',rid,agent='jaiharness').returncode!=0 and work('ack','0'*64,agent='claude-code').returncode!=0)
    check('explicit reviewer receipt stops retries',work('ack',rid,agent='claude-code').returncode==0 and work('received','claude-code').returncode==0)
    newer=baton(updated='two')
    check('new revision requires new receipt',work('received','claude-code').returncode!=0 and work('ack',rid,agent='claude-code').returncode!=0)
    check('repeated receipt is idempotent',work('ack',newer,agent='claude-code').returncode==0 and work('ack',newer,agent='claude-code').returncode==0)
    check('coordinator restart preserves ready and authorization',work('boot').returncode==0 and state()['phase']=='active')
    bound['MERCURY_LAUNCH_ID']='l-two'
    check('new launch parks interactive task',work('boot').returncode==0 and work('gate','task-one').returncode!=0)
    check('stale agent cannot write readiness',work('ready',agent='jaiharness',extra={'MERCURY_LAUNCH_ID':'l-one'}).returncode!=0)
    ready('jaiharness');ready('claude-code')
    check('returning unfinished project asks to resume',state()['phase']=='ask-user' and state()['task']['id']=='task-one')
    check('explicit automatic resume policy accepted',work('start','task-one','--operator-request','Continue this task across restarts.','--resume-policy','automatic',agent='jaiharness').returncode==0)
    bound['MERCURY_LAUNCH_ID']='l-three';assert work('boot').returncode==0
    ready('jaiharness');ready('claude-code')
    check('authorized autonomy resumes only its saved task',state()['phase']=='active' and work('gate','different-task').returncode!=0)
    baton(status='in-progress',to='jaiharness')
    check('saved in-progress task has one continuation notice',state()['notice']['kind']=='continue' and state()['notice']['agent']=='jaiharness')
    check('only its owner can claim automatic continuation',work('continue',agent='claude-code').returncode!=0 and work('continue',agent='jaiharness').returncode==0 and work('continue',agent='jaiharness').returncode!=0)
    for stop in ['done','blocked']:
        baton(status=stop,to='jaiharness')
        bound['MERCURY_LAUNCH_ID']='l-stop-'+stop;assert work('boot').returncode==0
        ready('jaiharness');ready('claude-code')
        check(stop+' checkpoint prevents automatic restart',work('gate','task-one').returncode!=0 and state()['notice']['kind']=='ask')
    baton(status='in-progress',to='jaiharness')
    check('pause prevents work',work('pause',agent='jaiharness').returncode==0 and work('gate','task-one').returncode!=0)
    bound['MERCURY_LAUNCH_ID']='l-four';assert work('boot').returncode==0
    ready('jaiharness');ready('claude-code')
    check('paused automatic work stays paused on restart',state()['phase']=='ask-user' and work('gate','task-one').returncode!=0)
    assert work('start','task-one','--operator-request','Finish it.',agent='jaiharness').returncode==0
    check('complete returns to waiting',work('complete',agent='jaiharness').returncode==0 and state()['phase']=='waiting-user' and work('gate','task-one').returncode!=0)
    # Exact production shell functions exercise quiet observer paths and event-driven dispatch.
    functions=home/'functions.sh';functions.write_text((src/'bin/mercury-live').read_text().split('case "${1:-run}"')[0])
    def shell(body):
        return run('/bin/bash','-c','. "$1"; LIVE_SELF_DIR="$2"; '+body,'test',str(functions),str(src/'bin'),extra=bound)
    p=shell('if is_presence_trigger_line claude-code "19:39:10 [claude-code] ❯ "; then exit 9; fi')
    check('empty NBSP prompt is not user input',p.returncode==0,p.stderr)
    p=shell('draft_checks=0; pane_has_generated_prompt_draft() { draft_checks=$((draft_checks+1)); [ "$draft_checks" = 1 ]; }; pane_accepts_input() { return 0; }; jaiharness_submit_retry_seconds() { echo 0; }; tmux() { echo UNWANTED; }; ensure_jaiharness_generated_prompt_submitted "%1"')
    check('submission verification never presses Enter after draft disappeared',p.returncode==0 and 'UNWANTED' not in p.stdout,p.stdout+p.stderr)
    p=shell('deliver_or_queue_prompt() { echo UNWANTED; }; dispatch_peer_update jaiharness "jaiharness: ready and waiting"; dispatch_presence_marker_if_any jaiharness "jaiharness: PRESENCE op-prompt: startup | baton=task-one/done" 1')
    check('routine logs and presence markers do not wake',p.returncode==0 and 'UNWANTED' not in p.stdout,p.stdout+p.stderr)
    # A previously queued observer message is dropped even with no actionable task.
    live=c/'state/live';live.mkdir(exist_ok=True)
    (live/'queued-claude-code.prompts').write_text('-\tpresence:old\tpresence\told task context\n')
    p=shell('send_prompt_to_agent() { echo UNWANTED; }; flush_agent_queue claude-code')
    check('legacy observer backlog stays parked',p.returncode==0 and 'UNWANTED' not in p.stdout and 'old task context' in (live/'queued-claude-code.prompts').read_text(),p.stdout+p.stderr)
    current_queue=live/('queued-claude-code-'+bound['MERCURY_LAUNCH_ID']+'.prompts')
    current_queue.write_text('-\tpresence:old\tpresence\told task context\n')
    p=shell('send_prompt_to_agent() { echo UNWANTED; }; flush_agent_queue claude-code')
    check('current queue rejects observer payloads',p.returncode==0 and 'UNWANTED' not in p.stdout and not current_queue.read_text(),p.stdout+p.stderr)
    p=shell('queue_prompt claude-code one same-request attempt-1 handoff; queue_prompt claude-code two same-request attempt-2 handoff')
    check('busy-pane retries coalesce one request',p.returncode==0 and len(current_queue.read_text().splitlines())==1,p.stdout+p.stderr)
    assert work('start','task-one','--operator-request','Review the task.',agent='jaiharness').returncode==0
    rid=baton(updated='three')
    p=shell('resolve_agent_pane() { echo "%1"; }; deliver_or_queue_prompt() { printf "%s\\n" "$3"; }; HANDOFF_STABLE_SECONDS=0; dispatch_baton "$COLLAB/HANDOFF.md" "$(current_fingerprint)"')
    check('lead handoff sends explicit receipt command',p.returncode==0 and 'workflow ack '+rid in p.stdout,p.stdout+p.stderr)
    p=shell('baton_picked_up "$(current_fingerprint)" claude-code 0')
    check('coordinator does not accept incidental log mention',p.returncode!=0,p.stdout+p.stderr)
    assert work('ack',rid,agent='claude-code').returncode==0
    p=shell('baton_picked_up "$(current_fingerprint)" claude-code 0')
    check('coordinator recognizes explicit request receipt',p.returncode==0,p.stdout+p.stderr)
    p=shell('workflow_delivery_gate handoff current claude-code')
    check('already acknowledged queued delivery is suppressed',p.returncode==5,p.stdout+p.stderr)
    # Team mode and changed roles cannot silently use old readiness receipts.
    rev=json.loads(team('status').stdout)['revision']
    assert team('mode','jaiharness','--expect-revision',str(rev),'--operator-request','Work solo.').returncode==0
    check('changed assignment invalidates old readiness',work('gate','task-one').returncode!=0)
    ready('jaiharness')
    check('single active agent needs only its own readiness',work('gate','task-one').returncode==0)
    check('standby agent cannot acknowledge',work('ack',rid,agent='claude-code').returncode!=0)
    baton(status='in-progress',to='jaiharness')
    bound['MERCURY_LAUNCH_ID']='l-early';assert work('boot').returncode==0
    assert work('start','task-one','--operator-request','Finish it while loading.',agent='jaiharness').returncode==0
    ready('jaiharness')
    check('task assigned while loading gets continuation after readiness',state()['notice']['kind']=='continue')
    assert work('start','task-one','--operator-request','Continue this task automatically.','--resume-policy','automatic',agent='jaiharness').returncode==0
    baton(to='claude-code')
    bound['MERCURY_LAUNCH_ID']='l-solo-resume';assert work('boot').returncode==0;ready('jaiharness')
    check('saved solo continuation reaches active agent despite parked review',state()['notice'] and state()['notice']['agent']=='jaiharness' and state()['notice']['kind']=='continue')
    (c/'HANDOFF.md').write_text('task_id: phase-task\nplan_id: task-one\nphase_id: phase1\nfrom: jaiharness\nto: coordinator\nstatus: done\n')
    check('completed child phase does not revoke autonomous parent plan',work('gate','task-one').returncode==0)
    # Invalid/linked state must never grant work or overwrite a target.
    path=c/'state/workflow.json';saved=path.read_bytes();path.write_text('{}')
    check('invalid workflow state fails closed',work('gate','task-one').returncode!=0 and work('boot').returncode!=0)
    path.unlink();target=home/'sentinel';target.write_text('preserve');path.symlink_to(target)
    check('linked workflow state refused',work('boot').returncode!=0 and target.read_text()=='preserve')
    # Returning unfinished competition waits for authorization, then resumes both passes.
    c=home/'.mercury/projects/contest';repo2=home/'contest';repo2.mkdir()
    must(str(src/'bin/mercury'),'add-project','Contest',str(repo2))
    bound.update(MERCURY_COLLAB=str(c),MERCURY_PROJECT_ID='contest',MERCURY_LAUNCH_ID='l-contest')
    (c/'state').mkdir(exist_ok=True)
    (c/'state/live').mkdir(exist_ok=True)
    req=dict(project_name='Contest',repo_dir=str(repo2),first_job='Investigate the first task.',investigation_dir='',reference_url='',special_instructions='',lead='competition',reviewer='unassigned')
    (c/'state/registration.json').write_text(json.dumps(req));assert work('boot').returncode==0
    ready('jaiharness');ready('claude-code')
    p=shell('deliver_or_queue_prompt() { echo DELIVER; }; poll_team_state; poll_team_state')
    check('returning competition stays quiet before authorization','DELIVER' not in p.stdout,p.stdout+p.stderr)
    assert work('start','contest-task','--operator-request','Finish the competition.',agent='claude-code').returncode==0
    p=shell('deliver_or_queue_prompt() { echo DELIVER; }; poll_team_state; poll_team_state')
    check('authorizing pending competition wakes both once',p.returncode==0 and p.stdout.count('DELIVER')==2,p.stdout+p.stderr)
    paper=home/'paper';paper.write_text('Independent submission.')
    assert run(str(src/'bin/mercury-team'),'submit',str(paper),extra={**bound,'MERCURY_AGENT':'jaiharness'}).returncode==0
    check('competition submission preserves oriented readiness',work('gate','contest-task').returncode==0)
print(str(passed)+' passed, 0 failed')
