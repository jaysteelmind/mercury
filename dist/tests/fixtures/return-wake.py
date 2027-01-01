# 2026-12-31 — protocol_version: 1
"""Managed review round trip with an initially clipped return wake."""
import json, shlex, shutil, subprocess, sys, tempfile, time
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
        MERCURY_HANDOFF_STABLE_SECONDS='0',MERCURY_CODEX_SUBMIT_VERIFY_SECONDS='0.05')
    env['MERCURY_ASSIGNMENT_RETRY_SECONDS']='1'
    def script(name,text):
        p=tools/name;p.write_text('#!/bin/sh\n'+text+'\n');p.chmod(0o755);return str(p)
    script('tmux','if [ "$1" = send-keys ]; then printf "%s\\n" "$*" >> '+shlex.quote(str(h/'keys'))+'; fi\nexec '+shlex.quote(shutil.which('tmux'))+' -S '+shlex.quote(str(socket))+' -f /dev/null "$@"')
    agent=src/'tests/fixtures/workflow-agent.py'
    stub=script('agent','exec /usr/bin/python3 '+shlex.quote(str(agent))+' "$@"')
    symi=script('symi','if [ "$1" = --version ]; then echo 2026.12.102; exit; fi\ntmux resize-window -x 92 -y 50\nexec /usr/bin/python3 '+shlex.quote(str(agent))+' "$@"')
    env.update(MERCURY_SYMI_BIN=symi,MERCURY_CODEX_BIN=stub)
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
        must(str(src/'bin/mercury'),'--select','3','--agents','symi,codex','--session','workflow-test')
        check('narrow startup waits without claiming',wait(lambda:'widen the Symi pane' in
              run('tmux','capture-pane','-p','-J','-t','%3').stdout,15)
              and not list(live.glob('startup-*')) and not inputs('symi'))
        must('tmux','resize-window','-x','202','-y','50')
        check('startup submitted once',wait(lambda:len(inputs('symi'))==1,20))
        agents=['symi','codex']
        ae={a:json.loads((h/a/'env').read_text()) for a in agents}
        def wf(a,*args):
            return json.loads(must(str(src/'bin/mercury-workflow'),*args,extra=ae[a]))
        for a in agents:
            (h/a/'accept').touch()
            (c/'notes'/a).mkdir(parents=True,exist_ok=True)
            (c/'notes'/a/'work.md').write_text('Test evidence.\n')
            wf(a,'ready','--lead','symi')
        check('Symi startup question',wait(lambda:(h/'symi/accepted').exists(),18))
        (c/'HANDOFF.md').write_text('protocol_version: 1\ntask_id: test\nfrom: operator\nto: symi\nstatus: in-progress\nclaimed_files: none\n')
        start=wf('symi','start','test','--operator-request','Test managed review.')
        (h/'codex/mode').write_text('busy')
        time.sleep(.4)
        review=wf('symi','review','--expect-request',start['request_id'],'--artifact','notes/symi/work.md')
        rid=review['request_id']
        check('busy reviewer left alone',wait(lambda:(live/'dispatch.log').exists() and 'queued agent=codex' in (live/'dispatch.log').read_text(),15) and not inputs('codex'))
        (h/'codex/mode').write_text('idle')
        check('Codex acknowledges queued review',wait(lambda:(h/'codex/accepted').exists() and rid in (h/'codex/accepted').read_text(),20))
        # The last two visible rows cannot prove the full notice at this width.
        must('tmux','resize-window','-x','92','-y','50')
        time.sleep(.5)
        (h/'symi/mode').write_text('hidden')
        before=len(inputs('symi'))
        ret=wf('codex','return','--expect-request',rid,'--artifact','notes/codex/work.md','--outcome','accepted')
        answer=ret['request_id']
        block=live/'delivery-blocked-symi'
        check('narrow pane reports how to recover',wait(lambda:block.exists() and 'widen-pane' in block.read_text(),18))
        check('clipped return never typed',len(list((c/'state/inbox/symi').glob('*.md')))==1 and
              (h/'keys').read_text().count(' and follow if current.')==1)
        must('tmux','resize-window','-x','202','-y','50')
        check('unconfirmed text reaches editor',wait(lambda:(h/'symi/unconfirmed').exists(),18))
        check('pause after missing confirmation',wait(lambda:'symi-input-paused' in block.read_text() if block.exists() else False,15))
        # The operator clears the draft. Reconciliation must not type it back.
        must('tmux','send-keys','-t','%0','C-u')
        (h/'symi/mode').write_text('idle')
        time.sleep(6)
        check('no repeated text or Enter after deletion',len(inputs('symi'))==before and
              len(list((c/'state/inbox/symi').glob('*.md')))==2)
        must('tmux','set-option','-pu','-t','%0','@mercury_symi_hold')
        check('Symi acknowledges exact return after widening',wait(lambda:answer in (h/'symi/accepted').read_text(),18),(live/'dispatch.log').read_text()[-600:])
        wf('symi','accept','--expect-request',answer,'--artifact','notes/symi/work.md')
        time.sleep(4)
        check('accepted review stops retries',len(inputs('symi'))==before+1 and len(inputs('codex'))==1)
        wf('symi','complete')
        for a in agents: (h/a/'accept-role').touch()
        rev=wf('codex','status')['team_revision']
        must(str(src/'bin/mercury-team'),'set','codex','--expect-revision',str(rev),'--operator-request','Swap roles.',extra=binding)
        def oriented():
            state=wf('codex','status')
            return all(state['ready'].get(a)==state['assignment_id'] for a in agents)
        check('both agents acknowledge changed roles',wait(oriented,30))
        (c/'HANDOFF.md').write_text('protocol_version: 1\ntask_id: swapped\nfrom: operator\nto: codex\nstatus: in-progress\nclaimed_files: none\n')
        start=wf('codex','start','swapped','--operator-request','Test reverse review.')
        before=len(inputs('symi'))
        (h/'symi/accept').unlink()
        review=wf('codex','review','--expect-request',start['request_id'],'--artifact','notes/codex/work.md')
        rid=review['request_id']
        check('missed Symi receipt retries',wait(lambda:len(inputs('symi'))>=before+2,24))
        check('stale acknowledgement refused',run(str(src/'bin/mercury-workflow'),'ack',answer,extra=ae['symi']).returncode!=0)
        (h/'symi/accept').touch()
        check('Symi acknowledges current request',wait(lambda:rid in (h/'symi/accepted').read_text(),20))
        ret=wf('symi','return','--expect-request',rid,'--artifact','notes/symi/work.md','--outcome','needs-revision')
        check('revision returns to Codex',wait(lambda:ret['request_id'] in (h/'codex/accepted').read_text(),20))
        check('revision cannot be accepted as completed',run(str(src/'bin/mercury-workflow'),'accept','--expect-request',ret['request_id'],'--artifact','notes/codex/work.md',extra=ae['codex']).returncode!=0)
    finally:
        if sys.exc_info()[0]:
            print((h/'keys').read_text()[-1100:] if (h/'keys').exists() else 'no keys')
            if (live/'dispatch.log').exists():print((live/'dispatch.log').read_text()[-650:])
        run('tmux','kill-server')
