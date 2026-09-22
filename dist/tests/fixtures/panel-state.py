# codex — 2026-09-22 — protocol_version: 1
"""Read-only dashboard facts, isolation, stale evidence and bounded command probes."""
import hashlib,json,os,shlex,subprocess,sys,tempfile,time
from pathlib import Path
src=Path(sys.argv[1]).resolve(); passed=0

def check(name,ok,detail=''):
 global passed
 assert ok,name+': '+str(detail)[-2500:]
 passed+=1;print('PASS '+name,flush=True)
with tempfile.TemporaryDirectory(prefix='mercury-panel-state-') as temp:
 home=Path(temp);repo=home/'repo';repo.mkdir();tools=home/'tools';tools.mkdir()
 env=dict(HOME=temp,PATH=str(tools)+':/usr/bin:/bin',LANG='C.UTF-8',SHELL='/bin/bash',MERCURY_TELEMETRY_DISABLE='1',MERCURY_DISABLE_LOCAL_PROFILE='1')
 def run(*args,**kw):return subprocess.run(args,env=env,capture_output=True,text=True,timeout=12,**kw)
 def git(*args):
  p=run('git','-C',str(repo),*args);assert p.returncode==0,p.stderr;return p.stdout
 def state(*args):
  p=run('perl',str(src/'packaging/panel-state.pl'),str(collab),collab.name,*args)
  assert p.returncode==0,p.stderr
  return json.loads(p.stdout)
 def handoff(status='needs-validation',**extra):
  v=dict(protocol_version='1',task_id='work',task='Optimize scheduling',status=status,to='claude-code',**extra)
  hand.write_text(''.join(f'{k}: {v}\n' for k,v in v.items()))
 def snapshot():return {str(p.relative_to(collab)):hashlib.sha256(p.read_bytes()).hexdigest() for p in collab.rglob('*') if p.is_file() and not p.is_symlink()}
 p=run(str(src/'bin/mercury-init'),str(home/'.mercury'));assert p.returncode==0,p.stderr
 p=run(str(src/'bin/mercury'),'add-project','Sparkdev',str(repo));assert p.returncode==0,p.stderr
 collab=home/'.mercury/projects/sparkdev';hand=collab/'HANDOFF.md';st=collab/'state';st.mkdir(exist_ok=True)
 handoff();before=snapshot();s=state()
 check('snapshot uses authoritative identity',s['name']=='Sparkdev' and s['repo']==str(repo),s)
 check('review state has explicit owner and pending evidence',s['stage']=='INDEPENDENT REVIEW' and s['next']=='Claude' and s['review']['label']=='PENDING',s)
 check('missing checks never become passing',s['checks']['label']=='NOT RECORDED' and s['checks']['tone']=='muted',s)
 check('standalone runtime is unknown not falsely healthy',s['coordinator']['tone']!='green' and all(x['tone']!='green' for x in s['agents'].values()),s)
 check('non-Git projects supported',s['git']['label']=='NO GIT',s)
 check('snapshot writes no project state',before==snapshot())
 handoff(verification='38 passed, all good');s=state()
 check('prose verification stays an attributed report',s['checks']['label']=='REPORTED' and s['checks']['tone']=='amber' and '38 passed' in s['checks']['detail'],s)
 handoff('done',verification='38 passed');s=state()
 check('done does not imply independent review acceptance',s['review']['label']!='ACCEPTED' and s['checks']['tone']!='green',s)
 handoff('done',updated='2026-09-20T00:00:00Z')
 (st/'current-task.md').write_text('protocol_version: 1\nupdated: 2026-09-21T00:00:00Z\nsummary: Fix new regression\nhandoff_task_id: work\n')
 s=state();check('new prompt cannot inherit old DONE or test report',s['stage']=='NEW REQUEST' and s['task']=='Fix new regression' and s['checks']['label']=='NOT RECORDED',s)
 (st/'current-task.md').unlink();handoff('blocked',blocked_reason='Need baseline from Operator');s=state()
 check('blocked reason becomes attention',s['attention']['tone']=='amber' and 'baseline' in s['attention']['detail'],s)
 handoff();reg=dict(lead='competition',reviewer='unassigned',first_job='PRIVATE FIRST JOB')
 (st/'registration.json').write_text(json.dumps(reg));s=state()
 check('competition starts with unassigned roles',s['stage']=='BLIND SUBMISSIONS' and s['roles']['codex']=='UNASSIGNED' and s['roles']['claude-code']=='UNASSIGNED',s)
 team=dict(protocol_version=1,project_id='sparkdev',revision=1,phase='submissions',lead='unassigned',reviewer='unassigned',first_job='PRIVATE FIRST JOB',submissions={'codex':'SEALED MATERIAL'},scores={},history=[])
 (st/'team.json').write_text(json.dumps(team));s=state()
 check('public team status does not expose sealed material','SEALED' not in json.dumps(s) and 'PRIVATE FIRST JOB' not in json.dumps(s) and '1/2' in s['team_detail'],s)
 team.update(phase='formed',lead='codex',reviewer='claude-code');(st/'team.json').write_text(json.dumps(team));s=state()
 check('formed roles reflected without changing files',s['roles']=={'codex':'LEAD','claude-code':'REVIEWER'},s)
 (st/'team.json').write_text('{');s=state();check('invalid team status fails visibly',s['team_detail']=='Team state unavailable' and s['roles']['codex']=='UNKNOWN',s)
 (st/'team.json').unlink();(st/'registration.json').unlink()
 live=st/'live';live.mkdir(exist_ok=True)
 # Build real coordinator fingerprint using POSIX cksum, then introduce stale receipt.
 data=hand.read_bytes();p=subprocess.run(['cksum'],input=data,capture_output=True);crc,size=p.stdout.decode().split()[:2]
 fp=f'work||claude-code|needs-validation||{crc}:{size}'
 (live/'baton-ledger').write_text(f'{fp}\tclaude-code\t1\t{int(time.time())}\t0\tpickup\n');s=state()
 check('exact handoff receipt reports pickup',s['delivery']['label']=='PICKUP RECORDED',s)
 hand.write_text(hand.read_text().replace('Optimize scheduling','New task wording'));s=state()
 check('changed handoff invalidates old pickup receipt',s['delivery']['label']!='PICKUP RECORDED',s)
 (live/'baton-ledger').unlink()
 # Paused plan is deliberately parked, not a lost delivery.
 with hand.open('a') as f:f.write('plan_id: p1\n')
 (st/'active-plan').write_text('p1\n');(st/'plans').mkdir(exist_ok=True)
 (st/'plans/p1.state.tsv').write_text('_plan\tpaused\t1\tp1\t2026-09-21\n1\timpl-dispatched\t1\timplementation\t0\tcodex\t-\t0\t2026-09-21\n')
 s=state();check('paused plan is parked rather than delivery failure',s['stage']=='PLAN PAUSED' and s['delivery']['label']=='PARKED',s)
 git('init','-q');git('config','user.name','test');git('config','user.email','test@localhost');(repo/'one').write_text('one');git('add','one');git('commit','-qm','initial')
 index=repo/'.git/index';before_index=(index.read_bytes(),index.stat().st_mtime_ns)
 s=state();check('clean repository reports branch and zero changes',s['git']['label']=='CLEAN' and s['git']['changed']==0 and s['git']['branch'],s)
 check('Git observation does not refresh the index',(index.read_bytes(),index.stat().st_mtime_ns)==before_index)
 (repo/'one').write_text('two');(repo/'two\nlines').write_text('new');s=state()
 check('Git uses NUL-safe path counts',s['git']['changed']==2,s)
 # Renames consume two NUL fields but represent one changed path.
 git('mv','one','renamed');s=state();check('Git rename counts one path',s['git']['changed']==2,s)
 git('add','-A');git('commit','-qm','rename')
 git('checkout','-qb','left');(repo/'renamed').write_text('left');git('commit','-qam','left')
 git('checkout','-qb','right','HEAD~1');(repo/'renamed').write_text('right');git('commit','-qam','right')
 p=run('git','-C',str(repo),'merge','left');assert p.returncode!=0
 s=state();check('actual Git conflict is red attention',s['git']['conflicts']==1 and s['attention']['label']=='GIT CONFLICT' and s['attention']['tone']=='red',s)
 git('merge','--abort');(repo/'renamed').write_text('new change');(repo/'extra').write_text('new')
 env['GIT_DIR']='/wrong';env['GIT_WORK_TREE']='/wrong';s=state();check('inherited Git bindings cannot retarget status',s['git']['changed']==2,s);env.pop('GIT_DIR');env.pop('GIT_WORK_TREE')
 # External text is data; control bytes cannot escape the terminal.
 p=collab/'project.md';p.write_text(p.read_text().replace('Sparkdev','東京 $(touch NEVER)'))
 s=state();check('Unicode and shell syntax remain data','東京 $(touch NEVER)'==s['name'] and not (repo/'NEVER').exists(),s)
 hand.write_text('task_id: work\nstatus: blocked\ntask: bad\x1b[2J title\nblocked_reason: unsafe\x1b]2;title\x07\n');s=state()
 check('control characters stripped from status text','\x1b' not in json.dumps(s,ensure_ascii=False) and '\u001b' not in json.dumps(s),s)
 hand.unlink();os.mkfifo(hand);start=time.monotonic();s=state();check('FIFO is refused without blocking',time.monotonic()-start<4 and s['stage']=='NO HANDOFF',s);hand.unlink()
 hand.symlink_to(repo/'one');s=state();check('linked handoff not followed',s['stage']=='NO HANDOFF',s);hand.unlink()
 fake=tools/'git';fake.write_text('#!/bin/sh\nsleep 20\n');fake.chmod(0o755);start=time.monotonic();s=state();check('slow Git is bounded and marked unavailable',time.monotonic()-start<5 and s['git']['label']=='UNAVAILABLE',s)
 p.write_text('protocol_version: 999\n');s=state();check('invalid project never keeps previous identity',s['name']=='Project record unavailable' and s['repo']=='',s)
print(f'{passed} passed, 0 failed')
