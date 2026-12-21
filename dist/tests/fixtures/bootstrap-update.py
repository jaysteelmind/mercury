# 2026-09-19 — protocol_version: 1: disposable one-command transition acceptance.
import os, sys, tempfile, shutil, subprocess, hashlib, json, fcntl, re
from pathlib import Path
app, script, bundle, old = map(lambda x: Path(x).resolve(), sys.argv[1:])
assert script.is_file(), 'root update.sh must exist'
with tempfile.TemporaryDirectory(prefix='mercury-bootstrap-test-') as tmp:
    w=Path(tmp); h=w/'home'; h.mkdir(); root=h/'.mercury'; root.mkdir()
    (h/'.local/bin').mkdir(parents=True)
    for agent in ('claude','codex'):
        (h/'.local/bin'/agent).symlink_to('/bin/true')
    recovery=h/'mercury-recovery-20260919-one-command'
    shutil.copytree(bundle,recovery,ignore=shutil.ignore_patterns('upgrade-state.json','before.json','*.log','*.lock','HANDOFF.before-resume.md'))
    # The source fixture is the complete candidate app, not the active source/home.
    prefix=h/'.local/share/mercury'; previous=prefix/'versions'/old.name
    shutil.copytree(old,previous,symlinks=True); (prefix/'current').symlink_to(previous)
    (prefix/'update.conf').write_text(f'role=source\nsource={root}\n')
    # Legacy scaffold from the historical initializer, with explicit disposable bindings.
    env={'HOME':str(h),'USER':os.environ.get('USER','tester'),'PATH':'/usr/bin:/bin','MERCURY_HOME':str(root),
         'MERCURY_DISABLE_LOCAL_PROFILE':'1','MERCURY_TELEMETRY_DISABLE':'1','TMUX_TMPDIR':str(w)}
    init=w/'old-app'; shutil.copytree(recovery/'app/bin',init/'bin')
    shutil.copy2(recovery/'app/tests/fixtures/older-initializers/s3a/mercury-init',init/'bin/mercury-init')
    p=subprocess.run(['bash',str(init/'bin/mercury-init'),str(root)],env=dict(env,MERCURY_SOURCE_ROOT=str(recovery/'app')),capture_output=True,text=True)
    assert p.returncode==0,p.stdout+p.stderr
    shutil.copytree(recovery/'app',root,dirs_exist_ok=True)
    shutil.copy2(script,root/'update.sh')
    checkpoint='notes/codex/20260919-restart-continuation.md'
    (root/checkpoint).parent.mkdir(parents=True,exist_ok=True)
    (root/checkpoint).write_bytes((recovery/'AGENT-CONTINUATION.md').read_bytes())
    for agent in ('codex','claude-code'):
        (root/f'memory/INDEX.{agent}.md').write_text(checkpoint+'\n')
    baton=re.sub(r'/home/[^/\s]+/\.mercury\b',lambda _:str(root),(recovery/'HANDOFF.after-restart.md').read_text())
    (recovery/'HANDOFF.after-restart.md').write_text(baton)
    (root/'artifacts/sentinel').write_bytes(b'preserve me\x00\xff')
    original_baton=b'protocol_version: 1\r\ntask: original continuation\r\n'
    (root/'HANDOFF.md').write_bytes(original_baton)
    retained=(root/'artifacts/sentinel').read_bytes()
    def run(*args):
        return subprocess.run(['bash',str(root/'update.sh'),*args],env=env,cwd=root,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    def check(name,yes,detail=''):
        print(('PASS ' if yes else 'FAIL ')+name,flush=True)
        assert yes,detail
    # Refuse inherited active pane and pin drift before creating a baseline/updating.
    p=subprocess.run(['bash',str(root/'update.sh')],env=dict(env,TMUX='active'),capture_output=True,text=True)
    check('active-pane refusal',p.returncode!=0 and not (recovery/'before.json').exists(),p.stdout+p.stderr)
    launch=root/'bin/mercury'; good=launch.read_bytes(); launch.write_bytes(good+b'\n# drift\n')
    p=run(); check('pin drift refusal',p.returncode!=0 and not (recovery/'before.json').exists() and (prefix/'current').resolve()==previous,p.stdout)
    launch.write_bytes(good)
    subprocess.run(['tmux','new-session','-d','-s','mercury-fixture','sleep 30'],env=env,check=True)
    try:
        p=run();check('live session refusal',p.returncode!=0 and not (recovery/'before.json').exists(),p.stdout)
    finally:subprocess.run(['tmux','kill-server'],env=env,check=True)
    saved=(root/checkpoint).read_bytes();(root/checkpoint).write_text('stale checkpoint')
    subprocess.run(['tmux','new-session','-d','-s','custom-project','sleep 30'],env=env,check=True)
    subprocess.run(['tmux','set-environment','-t','=custom-project','MERCURY_COLLAB',str(root)],env=env,check=True)
    try:
        p=run();check('custom named Mercury session refusal',p.returncode!=0 and 'Mercury is still open' in p.stdout and not (recovery/'before.json').exists(),p.stdout)
    finally:subprocess.run(['tmux','kill-server'],env=env,check=True)
    orphan=prefix/'versions/orphan/bin/mercury-live';orphan.parent.mkdir(parents=True)
    orphan.write_text('#!/usr/bin/env bash\ntrap "exit 0" TERM\nwhile :; do sleep 0.1; done\n')
    worker=subprocess.Popen(['bash',str(orphan),'run'],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    unrelated=subprocess.Popen(['sleep','60'],env=env)
    p=run();check('stale continuation refuses before update',p.returncode!=0 and not (recovery/'before.json').exists() and (prefix/'current').resolve()==previous,p.stdout)
    try:
        worker.wait(timeout=5)
        check('orphan stopped; unrelated process kept',unrelated.poll() is None)
    finally:
        if worker.poll() is None:worker.terminate();worker.wait()
        unrelated.terminate();unrelated.wait()
    (root/checkpoint).write_bytes(saved)
    if os.environ.get('MERCURY_TEST_BOOTSTRAP_PREFLIGHT_ONLY')=='1':
        print('Preflight-only checks complete',flush=True);sys.exit(0)
    lock=(root/'.mercury-home.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX)
    try:
        p=run()
        check('pause at migration lock retains recovery',p.returncode!=0 and (recovery/'before.json').is_file() and json.loads((recovery/'upgrade-state.json').read_text())['phase']=='installed',p.stdout)
    finally:fcntl.flock(lock,fcntl.LOCK_UN);lock.close()
    original_baseline=(recovery/'before.json').read_bytes()
    (root/'log/late-note.md').write_text('Work saved while upgrade was paused\n')
    p=run(); print(p.stdout,flush=True)
    if p.returncode:
        for logfile in recovery.glob('*.log'):
            print(str(logfile)+'\n'+logfile.read_text(),flush=True)
    check('one invocation completes',p.returncode==0 and 'UPGRADE COMPLETE' in p.stdout,p.stdout)
    check('original baseline retained after refresh',(recovery/'before.json').read_bytes()==original_baseline)
    check('new installed app', (prefix/'current').resolve()!=previous)
    collab=root/'projects/mercury'
    check('retained artifact', (collab/'artifacts/sentinel').read_bytes()==retained)
    check('paused work retained',(collab/'log/late-note.md').read_text()=='Work saved while upgrade was paused\n')
    check('ready continuation', 'task_id: 20260919-live-transition-validation' in (collab/'HANDOFF.md').read_text())
    check('original baton kept byte-exact', (recovery/'HANDOFF.before-resume.md').read_bytes()==original_baton)
    check('checkpoint discoverable', (collab/checkpoint).is_file())
    baseline=(recovery/'before.json').read_bytes(); handoff=(collab/'HANDOFF.md').read_bytes(); current=(prefix/'current').resolve()
    p=run();check('completed rerun is no-op',p.returncode==0 and 'already complete' in p.stdout and (recovery/'before.json').read_bytes()==baseline and (collab/'HANDOFF.md').read_bytes()==handoff and (prefix/'current').resolve()==current,p.stdout)
    statefile=recovery/'upgrade-state.json';state=json.loads(statefile.read_text());state['phase']='migrated';statefile.write_text(json.dumps(state))
    (collab/'HANDOFF.md').write_text('new work after interruption\n')
    p=run();check('continuation retry preserves late edit',p.returncode!=0 and 'Handoff was edited' in p.stdout and (collab/'HANDOFF.md').read_text()=='new work after interruption\n',p.stdout)
    (collab/'HANDOFF.md').write_bytes(handoff)
    p=run();check('interrupted continuation resumes',p.returncode==0 and (collab/'HANDOFF.md').read_bytes()==handoff and (recovery/'before.json').read_bytes()==baseline,p.stdout)
    p=subprocess.run([str(prefix/'current/bin/mercury'),'--update','--help'],env=env,capture_output=True,text=True)
    check('installed --update route',p.returncode==0 and 'mercury update' in p.stdout,p.stdout+p.stderr)
