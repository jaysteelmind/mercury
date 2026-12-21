import sys
sys.dont_write_bytecode = True
import activation_fixture as fixture
from activation_fixture import *
import atexit
atexit.register(shutil.rmtree,T)
agy=SHIM/'agy'
agy.write_text(f'#!/bin/sh\ntouch "{T}/probed"\necho 1.5.29\n')
agy.chmod(0o755)
A=mkrecord('alpha','Alpha',T/'repos/alpha')
sel=menu_index('alpha')
def start(tag,*args,**env):
    return launch(tag,'--select',sel,*args,env=env)
def stop():
    t=jread(A/'state/team.json')
    r=t['roster']
    seats={side:dict(participant=s['participant'],incarnation=s['incarnation'],pane='%'+str(i))
           for i,(side,s) in enumerate(r['seats'].items())}
    record=dict(schema=2,protocol_version=1,purpose='shutdown',phase='complete',request_id='exit-test',
                project_id='alpha',collab=str(A),launch_id=r['launch_id'],team_revision=t['revision'],seats=seats,completed_at=1,terminated_processes=4,deadline_mono=20,audit_drain="finished")
    (A/'state/live/shutdown.json').write_text(json.dumps(record))
def assert_launch(p,side):
    check('launched '+side,p.returncode==0,p.stderr)
    i=int(side=='right')
    e=penv(p,i)
    check('binding',e.get('MERCURY_AGENT')=='antigravity' and e.get('MERCURY_SEAT')==side,e)
    check('Antigravity YOLO',pane(p,i)[-4:-1]==[str(agy),'--dangerously-skip-permissions','-i'] and
          e.get('AGY_CLI_DISABLE_AUTO_UPDATE')=='true' and '-i' in pane(p,i),pane(p,i))
    check('prompt',bool(p.sk) and 'You are antigravity' in pane(p,i)[-1] and 'MERCURY binding: participant=antigravity' in pane(p,i)[-1])
    check('peer',penv(p,1-i).get('MERCURY_AGENT')==('codex' if i==0 else 'claude-code'))
p=start('first')
check('initial',p.returncode==0,p.stderr)
(A/'HANDOFF.md').write_text('protocol_version: 1\ntask_id: none\nfrom: none\nto: none\nstatus: done\n')
check('default launch never probes agy',not (T/'probed').exists())
