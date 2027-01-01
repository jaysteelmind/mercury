"""Stopped single-agent project, old shutdown receipt and a different legacy handoff."""
import sys
sys.dont_write_bytecode = True
from restart_fixture import *
from hashlib import sha256

state=A/'state'
live=state/'live'
team=state/'team.json'
workflow=state/'workflow.json'
handoff=A/'HANDOFF.md'
t=jread(team)
t.update(revision=9,assignment_revision=2,mode_revision=2,phase='formed',work_mode='single',
         active_agent='claude-code',lead='codex',reviewer='claude-code')
team.write_text(json.dumps(t))
stop()
p=start('second')
check('normal relaunch',p.returncode==0,p.stderr)
if p.returncode: sys.exit(1)
r=jread(team)['roster']
w=jread(workflow)
w['task']=dict(id='current-task',launch=r['launch_id'],author='claude-code',request='Retain this work',status='active',resume_policy='automatic')
workflow.write_text(json.dumps(w))
handoff.write_text('protocol_version: 1\ntask_id: older-task\nfrom: codex\nto: codex\nstatus: in-progress\nnext: previous work\n')
old=handoff.read_bytes()
original=workflow.read_bytes()
oldteam=team.read_bytes()
exe=SHIM/'symi'
exe.write_text('#!/bin/sh\necho 2026.12.102\n')
exe.chmod(0o755)
def switch(tag):
    return start(tag,'--agents','symi,codex',MERCURY_SYMI_BIN=str(exe))
p=switch('no-proof')
check('stale shutdown alone is insufficient',p.returncode and not p.sk and oldteam==team.read_bytes() and workflow.read_bytes()==original,p.stderr)
(live/'session').unlink(missing_ok=True)
(live/'team-watch-launch').write_text(r['launch_id']+'\n')
(live/'roster.snapshot').write_text('roster 2\nleft claude-code claude 2\nright codex codex 2\n')
(live/'team-watch-launch').write_text('wrong-launch\n')
p=switch('stale-runtime')
check('unrelated launch marker refused',p.returncode and not p.sk and oldteam==team.read_bytes() and workflow.read_bytes()==original,p.stderr)
(live/'team-watch-launch').write_text(r['launch_id']+'\n')
assert not list(state.glob('restart-*'))
p=switch('carry')
check('switch with unfinished work',p.returncode==0,p.stderr)
if p.returncode: sys.exit(1)
t=jread(team)
check('explicit pair clears solo',t['active_agent']=='unassigned' and t['reviewer']=='symi' and t['lead']=='codex' and t['work_mode']=='dual',t)
def archived(raw):
    return state/('restart-'+sha256(raw).hexdigest())
check('both originals preserved privately',all(archived(x).read_bytes()==x and archived(x).stat().st_mode&0o777==0o600 for x in (original,old)))
check('legacy handoff unchanged',handoff.read_bytes()==old)
def wf(*args):
    return run(src/'bin/mercury-workflow',*args,env=penv(p,1))
panel=run('perl',src/'packaging/panel-state.pl',A,'alpha','mercury-alpha','%0','%1',live,t['roster']['launch_id'])
check('pending panel',panel.returncode==0 and json.loads(panel.stdout)['stage']=='INITIALIZING PROJECT',panel.stderr)
first=run(src/'bin/mercury-workflow','ready',env=penv(p,0))
check('both needed',first.returncode==0 and json.loads(first.stdout)['phase']!='ask-user',first.stderr)
ready=wf('ready')
check('incoming agent asks before work',ready.returncode==0 and json.loads(ready.stdout)['phase']=='ask-user',ready.stderr)
check('no automatic work',wf('gate').returncode!=0)
task=jread(workflow)['task']
check('paused with original task and author',task['id']=='current-task' and task['author']=='claude-code' and task['request']=='Retain this work' and task['status']=='paused',task)
handoff.write_bytes(old+b'external change\n')
args=['start','current-task','--operator-request','Please resume']
check('external edit preserved',wf(*args).returncode and handoff.read_bytes()==old+b'external change\n')
handoff.write_bytes(old)
saved=archived(original)
saved.write_bytes(b'damaged')
check('damaged checkpoint refuses resume',wf(*args).returncode and handoff.read_bytes()==old)
saved.write_bytes(original)
result=wf(*args)
check('explicit resume rebinds task',result.returncode==0 and wf('gate','current-task').returncode==0,result.stderr)
check('only correct task routed',b'task_id: current-task\n' in handoff.read_bytes() and b'to: codex\n' in handoff.read_bytes() and b'previous work' not in handoff.read_bytes())
check('history survives resume',archived(old).read_bytes()==old and archived(original).read_bytes()==original)
stop()
p=start('another','--agents','claude,codex')
check('current shutdown and matching task also switch',p.returncode==0,p.stderr)
if p.returncode==0:
    check('dual restored, new receipt required',jread(team)['active_agent']=='unassigned' and jread(workflow)['task']['status']=='paused' and not jread(workflow)['receipts'])
t=jread(team)
t.update(work_mode='single',active_agent='codex')
team.write_text(json.dumps(t))
stop()
p=start('again','--agents','claude,codex')
check('same pair clears solo',p.returncode==0 and jread(team)['work_mode']=='dual' and jread(team)['mode_revision']>t['mode_revision'],p.stderr)
print(fixture.passed,fixture.failed)
sys.exit(int(bool(fixture.failed)))
