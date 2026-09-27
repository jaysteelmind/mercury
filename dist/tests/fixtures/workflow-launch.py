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
        MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_TELEMETRY_DISABLE='1',MERCURY_FORENSICS='0',MERCURY_NETWORK='0',
        MERCURY_ATTACH='0',MERCURY_IDENTITY_FLAGS='0',MERCURY_INITIAL_SEND_SETTLE_SECONDS='0',
        MERCURY_LIVE_POLL_SECONDS='1',MERCURY_BATON_RECONCILE_SECONDS='1',
        MERCURY_BATON_BACKOFF_BASE_SECONDS='1',MERCURY_BATON_BACKOFF_MAX_SECONDS='2',
        MERCURY_HANDOFF_STABLE_SECONDS='0',MERCURY_CODEX_SUBMIT_VERIFY_SECONDS='0.05')
    def script(name,text):
        p=tools/name;p.write_text('#!/bin/sh\n'+text+'\n');p.chmod(0o755);return str(p)
    script('tmux','if [ "$1" = send-keys ]; then printf "%s\\n" "$*" >> '+shlex.quote(str(h/'keys'))+'; fi\nexec '+shlex.quote(shutil.which('tmux'))+' -S '+shlex.quote(str(socket))+' -f /dev/null "$@"')
    agent=src/'tests/fixtures/workflow-agent.py'
    stub=script('agent','exec /usr/bin/python3 '+shlex.quote(str(agent))+' "$@"')
    env.update(MERCURY_CLAUDE_BIN=stub,MERCURY_CODEX_BIN=stub)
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
        p=h/a/'inputs';return p.read_text().splitlines() if p.exists() else []
    try:
        must(str(src/'bin/mercury-init'),str(h/'.mercury'))
        must(str(src/'bin/mercury'),'add-project','Wake',str(repo))
        c=h/'.mercury/projects/wake';live=c/'state/live';live.mkdir(parents=True,exist_ok=True)
        binding=dict(MERCURY_HOME=str(h/'.mercury'),MERCURY_COLLAB=str(c),MERCURY_PROJECT_ID='wake')
        must(str(src/'bin/mercury-team'),'set','codex','--expect-revision','0','--operator-request','Codex leads.',extra=binding)
        (c/'HANDOFF.md').write_text('task_id: unfinished\nfrom: codex\nto: claude-code\nstatus: needs-validation\nupdated: before-launch\n')
        (live/'queued-claude-code.prompts').write_text('-\told\tpeer\tObsolete review request\n')
        must(str(src/'bin/mercury'),'--select','3','--session','workflow-test')
        check('both inert agents started',wait(lambda:all((h/a/'env').exists() for a in ['codex','claude-code'])))
        agent_env={a:json.loads((h/a/'env').read_text()) for a in ['codex','claude-code']}
        check('launcher binds lifecycle to both agents',all(e.get('MERCURY_WORKFLOW')=='1' for e in agent_env.values()))
        check('bootstrap explicitly excludes user task classification',all('not an Operator task' in (h/a/'bootstrap').read_text() for a in agent_env))
        time.sleep(3)
        check('old pending review and queue do not wake during loading',not inputs('codex') and not inputs('claude-code'),[inputs(a) for a in agent_env])
        def wf(a,*args):return must(str(src/'bin/mercury-workflow'),*args,extra=agent_env[a])
        wf('codex','ready');time.sleep(1)
        check('first ready agent does not ask early',not inputs('codex'))
        wf('claude-code','ready')
        check('lead receives one startup question',wait(lambda:(h/'codex/accepted').exists()),run('tmux','capture-pane','-p','-t','workflow-test').stdout)
        time.sleep(3)
        check('reviewer stays quiet and question is not repeated',len(inputs('codex'))==1 and not inputs('claude-code'),[inputs(a) for a in agent_env])
        (h/'claude-code/mode').write_text('busy')
        wf('codex','start','unfinished','--operator-request','Finish the pending task.')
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
        check('routine acknowledgement does not wake lead',len(inputs('codex'))==1)
        (h/'codex/accept').touch()
        (c/'HANDOFF.md').write_text('task_id: unfinished\nfrom: claude-code\nto: codex\nstatus: needs-revision\nupdated: review-return\n')
        check('reviewer findings return automatically to lead',wait(lambda:'ack ' in (h/'codex/accepted').read_text()))
        wf('codex','complete');before={a:len(inputs(a)) for a in agent_env};time.sleep(3)
        check('completion stops all work wakes',all(len(inputs(a))==before[a] for a in agent_env))
    finally:
        if sys.exc_info()[0]:
            print('KEYS: '+(h/'keys').read_text() if (h/'keys').exists() else 'no keys')
        run('tmux','kill-server')
print(str(passed)+' passed, 0 failed')
