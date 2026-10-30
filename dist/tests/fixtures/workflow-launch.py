# 2026-09-24 — protocol_version: 1
"""Real returning-project launch, inert agents, private tmux, no model/API calls."""
import json, os, re, shlex, shutil, subprocess, sys, tempfile, time
from pathlib import Path
src=Path(sys.argv[1]).resolve();passed=0
def check(name,ok,detail=''):
    global passed
    assert ok,name+': '+str(detail)[-2000:]
    passed+=1;print('PASS '+name,flush=True)
with tempfile.TemporaryDirectory(prefix='mercury-workflow-launch-') as td:
    h=Path(td);tools=h/'tools';tools.mkdir();socket=h/'tmux.sock';repo=h/'repo';repo.mkdir()
    env=dict(HOME=td,PATH=str(tools)+':/usr/bin:/bin',LANG='C.UTF-8',TERM='xterm-256color',SHELL='/bin/bash',
        MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_TELEMETRY_DISABLE='1',MERCURY_FORENSICS='0',
        MERCURY_ATTACH='0',MERCURY_IDENTITY_FLAGS='0',MERCURY_INITIAL_SEND_SETTLE_SECONDS='0',
        MERCURY_LIVE_POLL_SECONDS='1',MERCURY_BATON_RECONCILE_SECONDS='1',
        MERCURY_BATON_BACKOFF_BASE_SECONDS='1',MERCURY_BATON_BACKOFF_MAX_SECONDS='2',
        MERCURY_HANDOFF_STABLE_SECONDS='0',MERCURY_JAIHARNESS_SUBMIT_VERIFY_SECONDS='0.05')
    env['MERCURY_ASSIGNMENT_RETRY_SECONDS']='1'
    def script(name,text):
        p=tools/name;p.write_text('#!/bin/sh\n'+text+'\n');p.chmod(0o755);return str(p)
    script('tmux','if [ "$1" = send-keys ]; then printf "%s\\n" "$*" >> '+shlex.quote(str(h/'keys'))+'; fi\nexec '+shlex.quote(shutil.which('tmux'))+' -S '+shlex.quote(str(socket))+' -f /dev/null "$@"')
    agent=src/'tests/fixtures/workflow-agent.py'
    stub=script('agent','exec /usr/bin/python3 '+shlex.quote(str(agent))+' "$@"')
    env.update(MERCURY_CLAUDE_BIN=stub,MERCURY_JAIHARNESS_BIN=stub)
    def run(*args,extra=None):return subprocess.run(args,env={**env,**(extra or {})},capture_output=True,text=True,timeout=25)
    def must(*args,extra=None):
        p=run(*args,extra=extra);assert p.returncode==0,(args,p.stdout,p.stderr);return p.stdout
    def wait(fn,secs=12):
        end=time.monotonic()+secs
        while time.monotonic()<end:
            if fn():return True
            time.sleep(.1)
        return False
    def inputs(a):
        p=h/a/'inputs';lines=p.read_text().splitlines() if p.exists() else []
        # jaiharness's first submitted input is its launch prompt (the bootstrap), not a wake.
        b=h/a/'bootstrap'
        if a=='jaiharness' and lines and b.exists() and lines[0]==b.read_text():lines=lines[1:]
        return lines
    try:
        must(str(src/'bin/mercury-init'),str(h/'.mercury'))
        must(str(src/'bin/mercury'),'add-project','Wake',str(repo))
        c=h/'.mercury/projects/wake';live=c/'state/live';live.mkdir(parents=True,exist_ok=True)
        binding=dict(MERCURY_HOME=str(h/'.mercury'),MERCURY_COLLAB=str(c),MERCURY_PROJECT_ID='wake')
        must(str(src/'bin/mercury-team'),'set','jaiharness','--expect-revision','0','--operator-request','Jaiharness leads.',extra=binding)
        (c/'HANDOFF.md').write_text('task_id: unfinished\nfrom: jaiharness\nto: claude-code\nstatus: needs-validation\nupdated: before-launch\n')
        (live/'queued-claude-code.prompts').write_text('-\told\tpeer\tObsolete review request\n')
        must(str(src/'bin/mercury'),'--select','3','--session','workflow-test')
        check('both inert agents started',wait(lambda:all((h/a/'env').exists() for a in ['jaiharness','claude-code'])))
        agent_env={a:json.loads((h/a/'env').read_text()) for a in ['jaiharness','claude-code']}
        check('launcher binds lifecycle to both agents',all(e.get('MERCURY_WORKFLOW')=='1' for e in agent_env.values()))
        check('feedback popups disabled only for Claude',agent_env['claude-code'].get('CLAUDE_CODE_SEND_FEEDBACK')=='0' and agent_env['claude-code'].get('CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY')=='1' and 'CLAUDE_CODE_SEND_FEEDBACK' not in agent_env['jaiharness'])
        # jaiharness receives its bootstrap from the coordinator once its CLI reads Ready.
        check('jaiharness launch prompt typed once ready',wait(lambda:all((h/a/'bootstrap').exists() for a in agent_env)),
              sorted(x.name for x in live.iterdir())+[run('tmux','capture-pane','-p','-t',pid).stdout for pid in run('tmux','list-panes','-a','-F','#{pane_id}').stdout.split()])
        check('bootstrap explicitly excludes user task classification',all('not an Operator task' in (h/a/'bootstrap').read_text() for a in agent_env))
        time.sleep(3)
        check('old pending review and queue do not wake during loading',not inputs('jaiharness') and not inputs('claude-code'),[inputs(a) for a in agent_env])
        def wf(a,*args):return must(str(src/'bin/mercury-workflow'),*args,extra=agent_env[a])
        wf('jaiharness','ready');time.sleep(1)
        check('first ready agent does not ask early',not inputs('jaiharness'))
        wf('claude-code','ready')
        check('lead receives one startup question',wait(lambda:(h/'jaiharness/accepted').exists()),run('tmux','capture-pane','-p','-t','workflow-test').stdout)
        time.sleep(3)
        check('reviewer stays quiet and question is not repeated',len(inputs('jaiharness'))==1 and not inputs('claude-code'),[inputs(a) for a in agent_env])
        (h/'claude-code/mode').write_text('busy')
        wf('jaiharness','start','unfinished','--operator-request','Finish the pending task.')
        time.sleep(3)
        check('authorized handoff waits for busy reviewer',not inputs('claude-code'))
        (h/'claude-code/mode').write_text('idle')
        check('reviewer receives authorized handoff',wait(lambda:len(inputs('claude-code'))>=1))
        check('missing explicit receipt causes retry',wait(lambda:len(inputs('claude-code'))>=2))
        (h/'claude-code/accept').touch()
        check('reviewer can accept exact request',wait(lambda:(h/'claude-code/accepted').exists()))
        time.sleep(2);count=len(inputs('claude-code'));time.sleep(3)
        check('receipt ends repeated delivery',len(inputs('claude-code'))==count,inputs('claude-code'))
        with (c/'log/handoff.claude-code.md').open('a') as f:f.write('claude-code: no objection; waiting\n')
        time.sleep(2)
        check('routine acknowledgement does not wake lead',len(inputs('jaiharness'))==1)
        (h/'jaiharness/accept').touch()
        (c/'HANDOFF.md').write_text('task_id: unfinished\nfrom: claude-code\nto: jaiharness\nstatus: needs-revision\nupdated: review-return\n')
        check('reviewer findings return automatically to lead',wait(lambda:'ack ' in (h/'jaiharness/accepted').read_text()))
        wf('jaiharness','complete');before={a:len(inputs(a)) for a in agent_env};time.sleep(3)
        check('completion stops all work wakes',all(len(inputs(a))==before[a] for a in agent_env))
        # Managed review with real idle chrome, a missed role acknowledgement, and a
        # successful return to its original owner despite changed standing roles.
        (c/'HANDOFF.md').write_text('protocol_version: 1\ntask_id: managed\nfrom: operator\nto: jaiharness\nstatus: in-progress\nclaimed_files: none\n')
        for a in agent_env:
            (c/'notes'/a).mkdir(parents=True,exist_ok=True)
            (c/'notes'/a/'review.md').write_text('Independent evidence and checkpoint.\n')
        wf('jaiharness','start','managed','--operator-request','Implement and review this task.')
        state=json.loads(wf('jaiharness','status'))
        (h/'claude-code/mode').write_text('feedback');time.sleep(.4)
        (h/'claude-code/ignore-enter').touch()
        (h/'claude-code/drop-enter').touch()
        result=json.loads(wf('jaiharness','review','--expect-request',state['request_id'],'--artifact','notes/jaiharness/review.md'))
        rid=result['request_id']
        check('pending review dismisses only the optional feedback dialog',wait(lambda:(h/'claude-code/feedback-dismissed').exists()))
        check('stranded Mercury draft is removed without submitting it',wait(lambda:(h/'claude-code/cleared-wake').exists(),18))
        (h/'claude-code/ignore-enter').unlink()
        check('managed review reaches idle Claude with update and context footers',wait(lambda:rid in (h/'claude-code/accepted').read_text()))
        check('Claude wake survives a lost Enter in the real terminal', (h/'claude-code/dropped-enter').exists() and not (h/'claude-code/drop-enter').exists())
        (h/'claude-code/accept-role').touch()
        old={a:len(inputs(a)) for a in agent_env}
        rev=json.loads(must(str(src/'bin/mercury-team'),'status',extra=binding))['revision']
        must(str(src/'bin/mercury-team'),'set','claude-code','--expect-revision',str(rev),'--operator-request','Claude leads now.',extra=binding)
        check('missed role acknowledgement retries beyond the old dispatch cap',wait(lambda:len(inputs('jaiharness'))>=old['jaiharness']+4,18))
        (h/'jaiharness/accept-role').touch()
        check('acknowledging changed roles restores active workflow',wait(lambda:json.loads(wf('jaiharness','status'))['phase']=='active'))
        # Re-acknowledgement must bind to the new assignment epoch.
        check('pending review obtains receipt under the new roles',wait(lambda:run(str(src/'bin/mercury-workflow'),'received','claude-code',extra=agent_env['claude-code']).returncode==0))
        returned=json.loads(wf('claude-code','return','--expect-request',rid,'--artifact','notes/claude-code/review.md','--outcome','accepted'))
        check('passing review returns automatically to its existing task owner',wait(lambda:returned['request_id'] in (h/'jaiharness/accepted').read_text()))
        wf('jaiharness','accept','--expect-request',returned['request_id'],'--artifact','notes/jaiharness/review.md')
        time.sleep(2);before={a:len(inputs(a)) for a in agent_env};time.sleep(3)
        check('completed review and role acknowledgements leave both agents quiet',all(len(inputs(a))==before[a] for a in agent_env))
    finally:
        if sys.exc_info()[0]:
            print('KEYS: '+(h/'keys').read_text() if (h/'keys').exists() else 'no keys')
        run('tmux','kill-server')
print(str(passed)+' passed, 0 failed')
