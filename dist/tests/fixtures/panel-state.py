# 2026-09-22 — protocol_version: 1
"""Read-only dashboard facts, isolation, stale evidence and bounded command probes."""
import hashlib,json,os,select,shlex,shutil,subprocess,sys,tempfile,time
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
 team.update(work_mode='single',active_agent='claude-code',mode_revision=1);(st/'team.json').write_text(json.dumps(team));s=state()
 check('single assignment marks active and standby agents',s['roles']=={'codex':'STAND BY','claude-code':'SOLO'} and s.get('work_mode')=='single',s)
 check('single assignment suspends review and automatic handoff',s['review']['label']=='NOT REQUIRED' and s['delivery']['label']=='PAUSED FOR SOLO' and s['next']=='Claude',s)
 team.update(work_mode='dual',active_agent='unassigned');(st/'team.json').write_text(json.dumps(team));s=state()
 check('dual assignment restores role and review display',s['roles']=={'codex':'LEAD','claude-code':'REVIEWER'} and s['review']['label']=='PENDING',s)
 (st/'team.json').write_text('{');s=state();check('invalid team status fails visibly',s['team_detail']=='Team state unavailable' and s['roles']=={'right':'UNKNOWN','left':'UNKNOWN'},s)  # agentchange S2d-2b: an unreadable roster names seats, never an assumed pair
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
 # 2026-09-23 — protocol_version: 1: compare the physical app with its own release channel.
 install=home/'installation';app=install/'versions/v2.3';app.mkdir(parents=True)
 for folder in ['bin','packaging']:shutil.copytree(src/folder,app/folder)
 marker=app/'.mercury-install-root';config=install/'update.conf';current=install/'current';current.symlink_to(app,target_is_directory=True)
 channel=home/'channel with spaces';channel.mkdir()
 def release_git(*args):
  p=run('/usr/bin/git','-C',str(channel),*args);assert p.returncode==0,p.stderr;return p.stdout.strip()
 release_git('init','-q','-b','main');release_git('config','user.name','fixture');release_git('config','user.email','fixture@localhost')
 def release(version):
  (channel/'version').write_text(version);release_git('add','version');release_git('commit','-qm',version)
  release_git('tag','-a',version,'-m',version)
 def installed(version):marker.write_text('protocol_version: 1\nrelease: '+version+'\ncurrent_link: '+str(current)+'\nsource: '+str(channel)+'\n')
 def configure(ref='main',target=None):config.write_text('channel='+str(target or channel)+'\nref='+ref+'\n')
 def update_state():
  p=run('perl',str(app/'packaging/panel-state.pl'),str(collab),collab.name);assert p.returncode==0,p.stderr
  return json.loads(p.stdout).get('mercury_update',{})
 release('v2.3');initial=release_git('rev-parse','HEAD');installed('v2.3');configure()
 baseline={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for root in [install,channel,collab] for p in root.rglob('*') if p.is_file() and not p.is_symlink()}
 u=update_state();check('matching running and channel releases show ok',u.get('label')=='ok' and u.get('current')==u.get('latest')=='v2.3',u)
 observed={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for root in [install,channel,collab] for p in root.rglob('*') if p.is_file() and not p.is_symlink()}
 check('release observation writes no install, repository or project files',observed==baseline)
 other=install/'versions/v9.9';other.mkdir();(other/'.mercury-install-root').write_text('protocol_version: 1\nrelease: v9.9\n')
 current.unlink();current.symlink_to(other,target_is_directory=True)
 env.update(MERCURY_APP=str(other),MERCURY_CURRENT_LINK=str(home/'wrong/current'),MERCURY_UPDATE_FROM=str(repo))
 release('v2.4');release_git('tag','v99.9',initial);release_git('branch','stable')
 u=update_state();check('new channel head shows update now despite another current installation',u.get('label')=='update now' and u.get('current')=='v2.3' and u.get('latest')=='v2.4',u)
 check('unrelated higher tags and selected project do not choose the release',u.get('latest')!='v99.9' and u.get('latest')=='v2.4',u)
 for key in ['MERCURY_APP','MERCURY_CURRENT_LINK','MERCURY_UPDATE_FROM']:env.pop(key)
 installed('v2.4');u=update_state();check('updated running release becomes ok',u.get('label')=='ok',u)
 installed('v2.9');release('v3.0');u=update_state();check('decimal version rollover is newer',u.get('label')=='update now' and u.get('latest')=='v3.0',u)
 installed('v2026.9.23.3');u=update_state();check('decimal releases supersede old date-numbered releases',u.get('label')=='update now',u)
 installed('v3.1');u=update_state();check('older channel release never recommends a downgrade',u.get('label')=='ok',u)
 installed('v2.3');configure('stable');u=update_state();check('configured branch selects its own tagged head',u.get('label')=='update now' and u.get('latest')=='v2.4',u)
 configure('v2.3');u=update_state();check('configured annotated release tag is resolved correctly',u.get('label')=='ok' and u.get('latest')=='v2.3',u)
 configure();release_git('tag','v99.8');u=update_state();check('ambiguous release tags cannot invent an available version',u.get('label')=='unknown',u);release_git('tag','-d','v99.8')
 configure();(channel/'version').write_text('unreleased');release_git('commit','-qam','unreleased')
 u=update_state();check('untagged branch head is unknown rather than current',u.get('label')=='unknown',u)
 # A main-only release has no matching remote tag.
 (channel/'PROVENANCE.txt').write_text('protocol_version: 1\nversion: v3.1\ninventory_hash: '+'a'*64+'\n')
 release_git('add','PROVENANCE.txt');release_git('commit','-qm','main-only')
 head=release_git('rev-parse','HEAD')
 current.unlink();current.symlink_to(app,target_is_directory=True)
 u=update_state();check('untagged main resolves a release at the exact head',u.get('latest')=='v3.1' and u.get('commit')==head and u.get('actionable'),u)
 (install/'pending').write_text('candidate=test\n')
 check('pending release cannot be silently activated',not update_state().get('actionable'))
 env.update(MERCURY_PANEL_COMMIT=head,MERCURY_PANEL_RELEASE='v3.1')
 def panel_refusal(reason):
  p=run('bash',str(app/'bin/mercury-update'),'--activate-now','--dry-run')
  check('updater rechecks '+reason,p.returncode!=0 and reason in p.stderr,p.stderr+p.stdout)
 panel_refusal('pending release')
 (install/'pending').unlink()
 current.unlink();current.symlink_to(other,target_is_directory=True)
 check('inactive panel cannot update a different installation',not update_state().get('actionable'))
 panel_refusal('running version changed')
 env.pop('MERCURY_PANEL_COMMIT');env.pop('MERCURY_PANEL_RELEASE')
 configure(target=home/'offline');u=update_state();check('unreachable repository never reports ok',u.get('label')=='unknown',u)
 configure(ref='--upload-pack=unsafe');u=update_state();check('invalid channel ref is treated as data',u.get('label')=='unknown',u)
 configure(target='ext::touch '+str(home/'EXECUTED'));u=update_state();check('external remote commands are refused',u.get('label')=='unknown' and not (home/'EXECUTED').exists(),u)
 release_git('reset','--hard','v3.0');release_git('remote','add','origin',str(channel));config.write_text('role=source\nsource='+str(home/'unrelated-source')+'\n')
 u=update_state();check('source-role install observes its recorded distribution origin',u.get('label')=='update now' and u.get('latest')=='v3.0',u)
 config.unlink();config.symlink_to(home/'missing-config');u=update_state();check('linked channel config cannot silently use another channel',u.get('label')=='unknown',u);config.unlink();configure()
 marker.unlink();os.mkfifo(marker);start=time.monotonic();u=update_state();check('nonregular install marker cannot block a version check',time.monotonic()-start<4 and u.get('label')=='unknown',u);marker.unlink();installed('v2.3')
 refs=home/'remote-refs';refs.write_text(run('/usr/bin/git','ls-remote',str(channel)).stdout);calls=home/'remote-calls'
 fake=tools/'git';fake.write_text('#!/bin/sh\ncase " $* " in *" ls-remote "*) echo probe >> '+shlex.quote(str(calls))+'; cat '+shlex.quote(str(refs))+';; *) exec /usr/bin/git "$@";; esac\n');fake.chmod(0o755)
 watcher=subprocess.Popen(['perl',str(app/'packaging/panel-state.pl'),str(collab),collab.name,'--watch'],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
 try:
  def next_update():
   assert select.select([watcher.stdout],[],[],10)[0],'collector stalled'
   return json.loads(watcher.stdout.readline())['mercury_update']
  u=next_update();v=next_update()
  check('watcher caches release probes between dashboard refreshes',u['label']==v['label']=='update now' and calls.read_text().splitlines()==['probe'],(u,v))
  configure('v2.3');v=next_update();check('channel changes invalidate cached status',v['label']=='ok' and v['latest']=='v2.3' and len(calls.read_text().splitlines())==2,v)
  configure(target='ext::bad');v=next_update();check('invalid new channel cannot reuse a previous ok result',v['label']=='unknown' and v['latest']=='',v)
 finally:watcher.terminate();watcher.communicate(timeout=3)
 configure();fake.write_text('#!/bin/sh\ncase " $* " in *" ls-remote "*) sleep 20;; *) exec /usr/bin/git "$@";; esac\n')
 start=time.monotonic();u=update_state();check('slow release network probe is bounded and unknown',time.monotonic()-start<5.5 and u.get('label')=='unknown',u)
 fake=tools/'git';fake.write_text('#!/bin/sh\nsleep 20\n');fake.chmod(0o755);start=time.monotonic();s=state();check('slow Git is bounded and marked unavailable',time.monotonic()-start<5 and s['git']['label']=='UNAVAILABLE',s)
 p.write_text('protocol_version: 999\n');s=state();check('invalid project never keeps previous identity',s['name']=='Project record unavailable' and s['repo']=='',s)
print(f'{passed} passed, 0 failed')
