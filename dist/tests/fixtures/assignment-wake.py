"""Dashboard assignment confirmation reaches both inert agents on a private tmux server."""
import json, os, re, shlex, shutil, subprocess, sys, tempfile, time
from pathlib import Path

src = Path(sys.argv[1]).resolve()
passed = 0

def check(name, ok, detail=''):
    global passed
    assert ok, name + ': ' + str(detail)[-2000:]
    passed += 1
    print('PASS ' + name, flush=True)

with tempfile.TemporaryDirectory(prefix='mercury-assignment-wake-') as temp:
    home = Path(temp); tools = home/'tools'; tools.mkdir(); repo = home/'repo'; repo.mkdir()
    env = dict(HOME=temp, PATH=str(tools)+':/usr/bin:/bin', LANG='C.UTF-8', TERM='xterm-256color',
               SHELL='/bin/bash', MERCURY_DISABLE_LOCAL_PROFILE='1', MERCURY_TELEMETRY_DISABLE='1',
               MERCURY_FORENSICS='0', MERCURY_AUDIT='0', MERCURY_ATTACH='0', MERCURY_IDENTITY_FLAGS='0',
               MERCURY_AUTO_HANDOFF='0', MERCURY_INITIAL_SEND_SETTLE_SECONDS='0',
               MERCURY_LIVE_POLL_SECONDS='1', MERCURY_JAIHARNESS_SUBMIT_VERIFY_SECONDS='0.05',
               MERCURY_ASSIGNMENT_RETRY_SECONDS='1')
    def script(name, body):
        p = tools/name; p.write_text('#!/bin/sh\n'+body+'\n'); p.chmod(0o755); return str(p)
    script('tmux', 'exec '+shlex.quote(shutil.which('tmux'))+' -S '+shlex.quote(str(home/'tmux.sock'))+' -f /dev/null "$@"')
    agent = script('agent', 'exec /usr/bin/python3 '+shlex.quote(str(src/'tests/fixtures/workflow-agent.py'))+' "$@"')
    env.update(MERCURY_CLAUDE_BIN=agent, MERCURY_JAIHARNESS_BIN=agent)
    def run(*args, extra=None):
        return subprocess.run(args, env={**env, **(extra or {})}, text=True, capture_output=True, timeout=25)
    def must(*args, extra=None):
        p = run(*args, extra=extra); assert p.returncode == 0, (args, p.stdout, p.stderr); return p.stdout
    def wait(test, seconds=10):
        end = time.monotonic()+seconds
        while time.monotonic() < end:
            if test(): return True
            time.sleep(.1)
        return False
    def inputs(a):
        p = home/a/'inputs'; return p.read_text().splitlines() if p.exists() else []
    try:
        must(str(src/'bin/mercury-init'), str(home/'.mercury'))
        must(str(src/'bin/mercury'), 'add-project', 'Assignment', str(repo))
        collab = home/'.mercury/projects/assignment'
        binding = dict(MERCURY_HOME=str(home/'.mercury'), MERCURY_COLLAB=str(collab), MERCURY_PROJECT_ID='assignment')
        must(str(src/'bin/mercury-team'), 'set', 'jaiharness', '--expect-revision', '0', '--operator-request', 'Jaiharness leads.', extra=binding)
        must(str(src/'bin/mercury'), '--select', '3', '--session', 'assignment-test')
        check('both inert agents start', wait(lambda: all((home/a/'env').exists() for a in ['jaiharness','claude-code'])))
        agent_env = {a: json.loads((home/a/'env').read_text()) for a in ['jaiharness','claude-code']}
        panes = dict(line.split(' ', 1)[::-1] for line in must('tmux','list-panes','-t','assignment-test','-F','#{pane_id} #{pane_title}').splitlines())
        # Give the actual dashboard enough width for its confirmation text.
        must('tmux', 'resize-window', '-t', 'assignment-test', '-x', '190', '-y', '50')
        def shot(name): return must('tmux','capture-pane','-p','-t',panes[name])
        def wf(a, *args): return json.loads(must(str(src/'bin/mercury-workflow'), *args, extra=agent_env[a]))
        def state(): return wf('jaiharness','status')
        for a in agent_env:
            (home/a/'accept-role').touch()
            wf(a, 'ready')
        check('initial startup reaches idle', wait(lambda: state()['phase']=='waiting-user'))
        wf('jaiharness','start','finished','--operator-request','Finish the fixture task.')
        wf('jaiharness','complete')
        def picked(): return next((line for line in shot('mercury-panel').splitlines() if re.match(r'^[╭│╰+|]\[ *\d+\]',line)), '')
        def key(value): must('tmux','send-keys','-t',panes['mercury-panel'],value); time.sleep(.35)
        def choose(lead):
            key('Escape'); assert wait(lambda: not picked())
            for _ in range(10):
                key('Down')
                if 'JAI ' in picked(): break
            assert 'JAI ' in picked(), shot('mercury-panel')
            choice = 'Claude leads, Jaiharness reviews' if lead=='claude-code' else 'Jaiharness leads, Claude reviews'
            for _ in range(8):
                key('Right')
                if choice in picked(): break
            assert choice in picked(), shot('mercury-panel')
            confirmed = time.monotonic()
            key('y')
            assert wait(lambda: json.loads(must(str(src/'bin/mercury-team'),'status',extra=binding))['lead']==lead)
            return confirmed
        def acknowledged():
            s = state(); return all(s['ready'].get(a)==s['assignment_id'] for a in agent_env)
        (home/'claude-code/mode').write_text('restart-footer')
        check('current Claude update footer is visible', wait(lambda: '/restart to apply' in shot('claude-code')))
        before = {a: len(inputs(a)) for a in agent_env}
        started = choose('claude-code')
        check('dashboard Y wakes and acknowledges both idle agents with handoffs disabled', wait(acknowledged), state())
        check('both agents received the assignment without manual prompts', all(len(inputs(a))>before[a] for a in agent_env))
        print('Assignment acknowledgement seconds: '+str(round(time.monotonic()-started, 2)), flush=True)
        time.sleep(2); before = {a: len(inputs(a)) for a in agent_env}; time.sleep(3)
        check('acknowledgements stop retries and leave the completed task closed', acknowledged() and state()['task']['status']=='complete' and all(len(inputs(a))==before[a] for a in agent_env))
        (home/'jaiharness/mode').write_text('busy')
        must('tmux','send-keys','-t',panes['claude-code'],'-l','Keep my unsent draft')
        check('busy agent and operator draft are visible', wait(lambda: 'Working' in shot('jaiharness') and 'Keep my unsent draft' in shot('claude-code')))
        choose('jaiharness'); time.sleep(2)
        check('role changes preserve busy work and unsent drafts', not acknowledged() and 'Keep my unsent draft' in shot('claude-code') and all(len(inputs(a))==before[a] for a in agent_env))
        choose('claude-code')
        latest = state()['assignment_id']
        must('tmux','send-keys','-t',panes['claude-code'],'C-u')
        (home/'jaiharness/mode').write_text('idle')
        check('queued latest assignment reaches both agents when their prompts clear', wait(acknowledged) and state()['assignment_id']==latest, state())
        check('reassignment never creates or restarts work', state()['phase']=='waiting-user' and state()['task']['id']=='finished' and state()['task']['status']=='complete')
    finally:
        run('tmux','kill-server')
print(str(passed)+' passed, 0 failed')
