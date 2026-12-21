"""Current-launch input provenance and menu state, without live agents or an audit store."""
import datetime, json, os, subprocess, sys, tempfile, time
from pathlib import Path

src = Path(sys.argv[1]).resolve()
passed = 0
def check(name, ok, detail=''):
    global passed
    assert ok, f'{name}: {detail}'
    passed += 1
    print('PASS ' + name, flush=True)

with tempfile.TemporaryDirectory(prefix='mercury-input-') as tmp:
    home = Path(tmp).resolve()
    env = dict(HOME=str(home), PATH='/usr/bin:/bin', LANG='C.UTF-8',
               MERCURY_TELEMETRY_DISABLE='1', MERCURY_DISABLE_LOCAL_PROFILE='1')
    def run(*args):
        p = subprocess.run(args, env=env, capture_output=True, text=True, timeout=15)
        assert p.returncode == 0, p.stderr
        return p.stdout
    run(str(src/'bin/mercury-init'), str(home/'.mercury'))
    repo = home/'repo'; repo.mkdir()
    run(str(src/'bin/mercury'), 'add-project', 'Example', str(repo))
    collab = home/'.mercury/projects/example'
    live = collab/'state/live'; live.mkdir(parents=True, exist_ok=True)
    launch = 'l-' + datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-1'
    env.update(MERCURY_COLLAB=str(collab), MERCURY_PROJECT_ID='example',
               MERCURY_LAUNCH_ID=launch, MERCURY_SESSION='example', MERCURY_LIVE_DIR=str(live),
               MERCURY_AUDIT='0', MERCURY_WORKFLOW='1', MERCURY_PRESENCE_LISTENER='0')
    helper = src/'packaging/prompt-indicator.pl'
    def poll(): run('perl', str(helper), '--once')
    def mark(): return json.loads((live/'last-input.json').read_text())
    def at(): return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')
    def append(path, record):
        with path.open('a') as f: f.write(json.dumps(record)+'\n')
    def codex(text, timestamp=None):
        return dict(timestamp=timestamp or at(), type='event_msg', payload=dict(type='user_message', message=text))
    cxdir = home/'.codex/sessions/2026/11/22'; cxdir.mkdir(parents=True)
    cx = cxdir/'rollout-example.jsonl'
    append(cx, dict(type='session_meta', payload=dict(id='cx', cwd=str(repo), source='cli')))
    append(cx, dict(type='response_item', payload=dict(type='message', role='developer', content=[dict(type='input_text', text=f'MERCURY identity: project_id=example mode=normal collab={collab} app=/app launch_id={launch} record={collab}/project.md')])) )
    append(cx, dict(type='response_item', payload=dict(type='message', role='user', content=[])))
    cldir = home/'.claude/projects'/str(repo).replace('/', '-').replace('.', '-')
    cldir.mkdir(parents=True); cl = cldir/'claude-session.jsonl'; cl.touch()
    (collab/'state/conversations.tsv').write_text(f'claude-session\tclaude-code\texample\t{collab}\t{launch}\t{at()}\n')
    def claude(text, **extra):
        return dict(type='user', sessionId='claude-session', timestamp=at(), message=dict(content=text), origin=dict(kind='human'), promptSource='typed', **extra)
    poll()
    check('startup does not invent input', not (live/'last-input.json').exists())
    append(cx, codex('You are codex in the Mercury collaboration. Read /app/STARTUP.md'))
    append(cx, codex('Mercury wake: read /inbox/wake.md and follow it only if still applicable.'))
    append(cl, claude('Mercury wake: read /inbox/wake.md'))
    poll(); check('bootstraps and automated wakes are not Prompt', not (live/'last-input.json').exists())
    resumed=claude('history from an earlier launch');resumed['timestamp']='2020-01-01T00:00:00Z'
    append(cl,resumed);poll()
    check('resumed Claude conversation does not replay earlier launch prompts', not (live/'last-input.json').exists())
    time.sleep(.02); append(cx, codex('please continue')); poll()
    check('Codex submission records Prompt with audit and presence disabled', mark()['agent']=='codex' and mark()['kind']=='Prompt', mark())
    time.sleep(.02); append(cl, claude('please continue')); poll()
    check('prompt moves to Claude', mark()['agent']=='claude-code' and mark()['kind']=='Prompt', mark())
    time.sleep(.02); append(cx, codex('please continue')); poll()
    check('identical repeated prompt moves back to Codex', mark()['agent']=='codex', mark())
    time.sleep(.02); append(cl,claude('switch agents'));poll()
    time.sleep(.02)
    append(cx,dict(timestamp=at(),type='event_msg',payload=dict(type='item_completed',
        item=dict(type='UserMessage',id='new-native-input',content=[dict(type='text',text='please continue',text_elements=[])]))))
    poll()
    check('current Codex UserMessage submission moves the indicator',mark()['agent']=='codex',mark())
    before=(live/'last-input.json').read_bytes()
    child=cxdir/'rollout-child.jsonl'
    head=cx.read_text().splitlines()[:3]
    metadata=json.loads(head[0]);metadata['payload']['source']={'subagent':{'parent_thread_id':'cx'}}
    child.write_text(json.dumps(metadata)+'\n'+'\n'.join(head[1:])+'\n')
    time.sleep(.02);append(child,codex('internal subagent assignment'));poll()
    check('Codex subagent input cannot masquerade as an Operator prompt',before==(live/'last-input.json').read_bytes())
    old = at(); time.sleep(.02)
    run('perl', str(helper), '--handoff', 'claude-code')
    check('delivered handoff moves the single marker', mark()['agent']=='claude-code' and mark()['kind']=='Handoff', mark())
    before = (live/'last-input.json').read_bytes()
    append(cx, codex('delayed observation', old)); poll()
    check('late observation of older prompt cannot replace handoff', before==(live/'last-input.json').read_bytes())
    append(cl, claude('not a direct prompt', isMeta=True))
    append(cl, claude('sidechain input', isSidechain=True))
    append(cl, dict(type='user', timestamp=at(), message=dict(content=[dict(type='tool_result',content='output')])) )
    poll(); check('tool results and internal messages cannot move marker', before==(live/'last-input.json').read_bytes())
    append(cx, codex('future', '2099-01-01T00:00:00Z')); poll()
    check('invalid future timestamps cannot pin the marker', before==(live/'last-input.json').read_bytes())
    time.sleep(.02); append(cl, claude('new request')); poll()
    check('human prompt replaces Handoff', mark()['kind']=='Prompt' and mark()['agent']=='claude-code', mark())
    check('indicator stores no prompt text', 'new request' not in (live/'last-input.json').read_text())
    # Exercise the production send path, with terminal I/O replaced by inert outcomes.
    functions=home/'functions'
    functions.write_text((src/'bin/mercury-live').read_text().split('case "${1:-run}"')[0])
    harness='''
source "$1"
LIVE_SELF_DIR="$2/bin"
workflow_delivery_gate() { return 0; }
team_delivery_gate() { return 0; }
shutdown_active() { return 1; }
resolve_agent_pane() { echo %1; }
pane_looks_busy() { [ "$scenario" = busy ]; }
maybe_resume_codex_goal() { :; }
reserve_auto_send() { return 0; }
compact_prompts_enabled() { return 0; }
write_inbox_prompt_file() { echo /inbox/test.md; }
pane_accepts_input() { return 0; }
tmux() { return 0; }
# Indicator metadata unit; transport authority is tested in agent-change-input-integration.
live_delivery_capture() { echo fixture-token; }
live_delivery_check() { return 0; }
live_input_key() { local pane="$2"; shift 3; local action="$1"; shift; if [ "$action" = text ]; then tmux send-keys -t "$pane" -l "$1"; else tmux send-keys -t "$pane" "$@"; fi; }
submit_text_to_agent() {
  [ "$scenario" != failure ] || return 1
  record_submission_time
}
ensure_codex_generated_prompt_submitted() {
  if [ "$scenario" = concurrent ]; then
    sleep .03
    perl "$LIVE_SELF_DIR/../packaging/prompt-indicator.pl" --handoff claude-code
  fi
  return 0
}
audit_journal() { :; }
CODEX_SUBMIT_VERIFY_SECONDS=0
scenario="$3"
HANDOFF_AUTO_INPUT=1
[ "$scenario" != inbox ] || HANDOFF_AUTO_INPUT=0
if send_prompt_to_agent_locked codex test test "${5:-handoff:fixture}" - "${4:-handoff}"; then :; else :; fi
'''
    for scenario in ['busy','failure','inbox']:
        before=(live/'last-input.json').read_bytes()
        run('bash','-c',harness,'test',str(functions),str(src),scenario)
        check(scenario+' delivery cannot show Handoff', before==(live/'last-input.json').read_bytes())
    before=(live/'last-input.json').read_bytes()
    run('bash','-c',harness,'test',str(functions),str(src),'success','assignment')
    check('role notification is not a task handoff', before==(live/'last-input.json').read_bytes())
    run('bash','-c',harness,'test',str(functions),str(src),'success','handoff','team:5:formed')
    check('legacy team notification is not a task handoff', before==(live/'last-input.json').read_bytes())
    run('bash','-c',harness,'test',str(functions),str(src),'success')
    check('production delivery records Handoff only after successful submission', mark()['agent']=='codex' and mark()['kind']=='Handoff')
    run('bash','-c',harness,'test',str(functions),str(src),'concurrent')
    check('slow verification cannot overwrite a more recent delivery',mark()['agent']=='claude-code',mark())
    # Collector must bind the metadata independently of inherited environment.
    args = [str(collab), 'example', 'example', '%1', '%2', str(live), launch]
    def state(a=args): return json.loads(run('perl', str(src/'packaging/panel-state.pl'), *a))
    check('collector exposes the current launch marker', state().get('last_input',{}).get('kind')=='Handoff')
    saved = (live/'last-input.json').read_text()
    for field, value in [('launch_id','old-launch'), ('session','other'), ('collab','/other'), ('agent','other'), ('kind','made-up')]:
        bad=json.loads(saved);bad[field]=value;(live/'last-input.json').write_text(json.dumps(bad))
        check('collector rejects mismatched '+field, not state().get('last_input'))
    (live/'last-input.json').write_text(saved)
    check('unbound collector has no marker', not state([str(collab),'example']).get('last_input'))
    other=home/'metadata';other.write_text(saved);(live/'last-input.json').unlink();(live/'last-input.json').symlink_to(other)
    check('collector refuses linked marker', not state().get('last_input'))
    (live/'last-input.json').unlink()
    # Real observer loop handles partial records and never replays old content on redraw/restart.
    watcher=subprocess.Popen(['perl',str(helper),'--watch'],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    try:
        end=time.monotonic()+5
        while time.monotonic()<end and not (live/'last-input.json').exists():time.sleep(.05)
        check('observer starts independently of disabled presence and audit', (live/'last-input.json').exists())
        before=(live/'last-input.json').read_bytes()
        time.sleep(.02); partial=json.dumps(codex('partial submission'))
        with cx.open('a') as f:f.write(partial[:len(partial)//2])
        time.sleep(1.2)
        check('partial native record does not count as submitted input', before==(live/'last-input.json').read_bytes())
        with cx.open('a') as f:f.write(partial[len(partial)//2:]+'\n')
        end=time.monotonic()+4
        while time.monotonic()<end and mark()['agent']!='codex':time.sleep(.05)
        check('completed native record updates in the running observer',mark()['agent']=='codex' and mark()['kind']=='Prompt')
        before=(live/'last-input.json').read_bytes();time.sleep(1.2)
        check('idle observation does not rewrite or move marker',before==(live/'last-input.json').read_bytes())
    finally:
        watcher.terminate();_,errors=watcher.communicate(timeout=3)
        check('observer has no parser warnings',not errors,errors)
    (live/'last-input.json').unlink()
    env['MERCURY_LAUNCH_ID']='different-launch';poll()
    check('old-launch native sessions cannot seed a new launch', not (live/'last-input.json').exists())
print(f'{passed} passed, 0 failed')
