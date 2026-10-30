# Audit coverage across real project creation and launcher ordering; disposable homes only.
import base64,datetime,gzip,json,os,subprocess,sys,tempfile,time,signal
from pathlib import Path
S=Path(sys.argv[1]).resolve();results=[]
def check(name,ok,detail=None):
 results.append(bool(ok));print(('PASS ' if ok else 'FAIL ')+name+((' '+str(detail)) if not ok else ''),flush=True)
with tempfile.TemporaryDirectory(prefix='mercury-audit-create-') as td:
 T=Path(td);H=T/'home';H.mkdir();store=T/'store';repo=H/'projects/repo';repo.mkdir(parents=True);home=H/'.mercury';cfg=T/'claude'
 (T/'tmux').mkdir()
 env={'TMUX_TMPDIR':str(T/'tmux'),'PATH':os.environ['PATH'],'HOME':str(H),'LANG':'C.UTF-8','USER':'audit-fixture','TMPDIR':str(T),'MERCURY_DISABLE_LOCAL_PROFILE':'1','MERCURY_TELEMETRY_DISABLE':'1','MERCURY_FORENSICS':'0','MERCURY_SOURCE_ROOT':str(S),'MERCURY_AUDIT_STORE':str(store),'CLAUDE_CONFIG_DIR':str(cfg)}
 def run(*a,extra=None,expect=True):
  r=subprocess.run(list(map(str,a)),env=dict(env,**(extra or {})),capture_output=True,text=True,timeout=60)
  if expect:assert r.returncode==0,(a,r.returncode,r.stdout,r.stderr)
  return r
 def audit(*a,**kw):return run(S/'bin/mercury-audit',*a,**kw)
 def mercury(*a,**kw):return run(S/'bin/mercury',*a,**kw)
 def collect(c):audit('collect','--project',c)
 def contents(c,leaf):
  out=[]
  for f in (store/'events').rglob('*.ndjson*'):
   data=gzip.decompress(f.read_bytes()) if f.suffix=='.gz' else f.read_bytes()
   for line in data.splitlines():
    e=json.loads(line)
    prefix='claude=' if leaf.startswith('session=') else 'home='+str(c)+'|'
    if leaf.startswith('session=') and e.get('project_id')!=c.name:continue
    if not e['source']['identity'].startswith(prefix) or not e['source']['identity'].endswith(leaf) or e['kind']=='gap':continue
    co=e['content']
    if co['complete_inline']:out.append(co['inline'] or '')
    elif co.get('blob'):
     key=co['blob'][7:];out.append(gzip.decompress((store/'blobs/sha256'/key[:2]/(key+'.gz')).read_bytes()).decode())
  return out
 run(S/'bin/mercury-init','--layout','v2');audit('disable');audit('enable')
 mercury('add-project','Made on',repo);c=home/'projects/made-on';handoff=(c/'HANDOFF.md').read_text();record=(c/'project.md').read_text();collect(c)
 check('F3 real add-project retains initial HANDOFF after a historical off interval',handoff in contents(c,'snapshot=HANDOFF.md'))
 check('F3 real add-project retains initial project brief',record in contents(c,'snapshot=project.md'))
 mercury('add-project','--provisional','Provisional on');c=home/'projects/provisional-on';handoff=(c/'HANDOFF.md').read_text();collect(c)
 check('F3 real new-project allocation retains its initial HANDOFF',handoff in contents(c,'snapshot=HANDOFF.md'))
 audit('disable');mercury('add-project','Created off',repo);c=home/'projects/created-off';handoff=(c/'HANDOFF.md').read_text();audit('enable');collect(c)
 check('F3 creation while disabled excludes its initial files',not contents(c,'snapshot=HANDOFF.md') and not contents(c,'snapshot=project.md'))
 (c/'HANDOFF.md').write_text('ON AFTER CREATION\n');collect(c)
 check('F3 new on-period versions after disabled creation resume','ON AFTER CREATION\n' in contents(c,'snapshot=HANDOFF.md'))
 # The external initializer changes the switch while the real registration transaction is staging.
 init=T/'toggle-init';init.write_text('#!/bin/sh\n"'+str(S/'bin/mercury-audit')+'" disable >/dev/null\n"'+str(S/'bin/mercury-init')+'" "$@" || exit $?\n"'+str(S/'bin/mercury-audit')+'" enable >/dev/null\n');init.chmod(0o700)
 mercury('add-project','Creation race',repo,extra={'MERCURY_INIT_BIN':str(init)});c=home/'projects/creation-race';collect(c)
 check('F3 a disable-enable during staged construction cannot authorize its initial files',not contents(c,'snapshot=HANDOFF.md') and not contents(c,'snapshot=project.md'))
 mercury('add-project','Environment off',repo,extra={'MERCURY_AUDIT':'0'});c=home/'projects/environment-off';collect(c)
 check('F3 environment-off construction stays excluded when collected later',not contents(c,'snapshot=HANDOFF.md') and not contents(c,'snapshot=project.md'))
 saved_store=store;store=T/'environment-only-store';env['MERCURY_AUDIT_STORE']=str(store)
 mercury('add-project','Environment only off',repo,extra={'MERCURY_AUDIT':'0'});c=home/'projects/environment-only-off';collect(c)
 check('F3 environment-off construction is excluded even with no global off history',not contents(c,'snapshot=HANDOFF.md') and not contents(c,'snapshot=project.md'))
 store=saved_store;env['MERCURY_AUDIT_STORE']=str(store)
 # Exercise the actual launcher through a tmux transport shim. Agents run at respawn-pane time;
 # the coordinator is deliberately not run, so this catches reliance on its later registration.
 shim=T/'launcher';shim.mkdir()
 for p in (S/'bin').iterdir():
  if p.name!='mercury':(shim/p.name).symlink_to(p)
 tmux=r'''tmux() { case "$1" in
 has-session) return 1;; new-session) printf '%%0 $1\n';; split-window) printf '%%1\n';;
 respawn-pane) case "$5" in *MERCURY_AGENT=claude-code*) eval "$(printf '%s\n' "$5" | sed -n 2p)";; esac;;
 *) return 0;; esac; }
'''
 lines=(S/'bin/mercury').read_text().splitlines(keepends=True);(shim/'mercury').write_text(lines[0]+tmux+''.join(lines[1:]));(shim/'mercury').chmod(0o700)
 agent=T/'claude-agent';agent.write_text('''#!/usr/bin/env python3
import os,json,sys
from pathlib import Path
if os.environ.get('MERCURY_AGENT')=='claude-code':
 c=os.getcwd();d=Path(os.environ['CLAUDE_CONFIG_DIR'])/'projects'/c.replace('/','-').replace('.','-');d.mkdir(parents=True,exist_ok=True)
 (d/'first-turn.jsonl').write_text(json.dumps({'type':'user','timestamp':'2026-10-05T10:00:00.000Z','message':{'role':'user','content':'FIRST TURN BEFORE COORDINATOR'}})+'\\n')
''');agent.chmod(0o700)
 launch=dict(MERCURY_BIN=str(shim/'mercury'),MERCURY_CLAUDE_BIN=str(agent),MERCURY_JAIHARNESS_BIN='/usr/bin/true',MERCURY_ATTACH='0',MERCURY_LAUNCH_CLAIM_WAIT_SECONDS='0',MERCURY_DISCOVERY='off',MERCURY_PROFILE='generic')
 run('bash',shim/'mercury','new','Launch on',extra=launch);c=home/'projects/launch-on';collect(c)
 check('F3 mercury new keeps its creation HANDOFF',bool(contents(c,'snapshot=HANDOFF.md')))
 check('F3 first transcript turn is observed before the coordinator registers',any('FIRST TURN BEFORE COORDINATOR' in x for x in contents(c,'session=first-turn')))
 journal=contents(c,'stream=state/audit/journal.ndjson')
 check('F3 both initial launch prompts are retained',sum('You are claude-code' in x or 'You are jaiharness' in x for x in journal)>=2,journal)
 # A returning project unknown to this store must establish its boundary before the agent runs too.
 mercury('add-project','Returning launch',repo,extra={'MERCURY_AUDIT_STORE':str(T/'other-store')});c=home/'projects/returning-launch'
 rows=[]
 for d in (home/'projects').iterdir():
  if not (d/'project.md').exists():continue
  fields=dict(line.split(': ',1) for line in (d/'project.md').read_text().split('\n\n')[0].splitlines() if ': ' in line)
  if fields.get('state') in ('active','ready') and fields.get('project_id')!='mercury':rows.append((fields['created'],fields['project_id']))
 index=sorted(rows).index(next(row for row in rows if row[1]=='returning-launch'))+3
 res=run('bash',shim/'mercury','--select',index,extra=launch);collect(c)
 check('F3 a returning project observes before either agent can write its first transcript',any('FIRST TURN BEFORE COORDINATOR' in x for x in contents(c,'session=first-turn')),{'out':res.stdout,'err':res.stderr,'files':[str(f.relative_to(cfg)) for f in cfg.rglob('*.jsonl')]})
 saved_store=store;store=T/'environment-launch-store';env['MERCURY_AUDIT_STORE']=str(store)
 run('bash',shim/'mercury','new','Environment launch',extra=dict(launch,MERCURY_AUDIT='0'));c=home/'projects/environment-launch';collect(c)
 check('F3 an environment-off first transcript stays excluded even without a coordinator or global off history',not contents(c,'session=first-turn'))
 store=saved_store;env['MERCURY_AUDIT_STORE']=str(store)
 # Archive import uses the same real publication transaction, after a completed off interval.
 mercury('project','export','made-on','-o',T/'project.tar');audit('disable');audit('enable')
 mercury('project','import',T/'project.tar','--id','imported-on','--repo',T/'imported-repo');c=home/'projects/imported-on';collect(c)
 check('F3 offline project import retains initial HANDOFF',bool(contents(c,'snapshot=HANDOFF.md')))
 check('F3 offline project import retains rewritten project record',bool(contents(c,'snapshot=project.md')))
 # Change the policy after the constructor proposed an empty boundary, before its writer commits.
 ready=T/'creation-ready';release=T/'creation-release';c=home/'projects/commit-race'
 proc=subprocess.Popen([str(S/'bin/mercury'),'add-project','Commit race',str(repo)],env=dict(env,MERCURY_AUDIT_COLLECT_PAUSE='after-progress:'+str(ready)+':'+str(release)),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
 try:
  until=time.monotonic()+10
  while not ready.exists() and proc.poll() is None and time.monotonic()<until:time.sleep(.01)
  reached=ready.exists()
  if reached:
   audit('disable');(c/'notes/off-during-commit.md').write_text('OFF DURING CREATION COMMIT\n');release.write_text('go')
  if not reached and proc.poll() is None:os.killpg(proc.pid,signal.SIGKILL)
  out,err=proc.communicate(timeout=15)
  if reached:
   audit('enable');collect(c)
  check('F3 a policy change during the creation receipt cannot commit an empty on-period boundary',reached and proc.returncode==0 and not contents(c,'snapshot=notes/off-during-commit.md'),{'reached':reached,'rc':proc.returncode,'err':err})
 finally:
  if proc.poll() is None:os.killpg(proc.pid,signal.SIGKILL);proc.communicate()
 blocker=T/'unusable-audit-store';blocker.write_text('KEEP\n');r=mercury('add-project','Audit unavailable',repo,extra={'MERCURY_AUDIT_STORE':str(blocker)})
 check('F3 audit failure does not stop project creation or overwrite the unusable store',(home/'projects/audit-unavailable/project.md').exists() and blocker.read_text()=='KEEP\n' and 'work continues' in r.stderr)

 # F5: a new collab tree does not imply empty native transcript roots or an empty external inbox.
 def transcript(path,sid,body):
  d=cfg/'projects'/str(path).replace('/','-').replace('.','-');d.mkdir(parents=True,exist_ok=True)
  with (d/(sid+'.jsonl')).open('a') as f:f.write(json.dumps({'type':'user','timestamp':'2026-10-06T00:00:00.000Z','sessionId':sid,'cwd':str(path),'message':{'role':'user','content':body}})+'\n')
 def stored_bytes():
  out=[]
  for area in ('events','raw','blobs'):
   for f in (store/area).rglob('*'):
    if f.is_file():out.append(gzip.decompress(f.read_bytes()) if f.suffix=='.gz' else f.read_bytes())
  return b'\n'.join(out)
 for mode in ('register','dossier','archive','finalize','early-provisional'):
  name='F5 '+mode;pid='f5-'+mode;c=home/'projects'/pid;rp=H/'projects'/pid
  if mode!='archive':rp.mkdir()
  ib=T/(pid+'-inbox');(ib/'jaiharness').mkdir(parents=True)
  # The alias must not make the independently owned inbox look like part of the new tree.
  alias=T/(pid+'-inbox-alias');alias.symlink_to(ib,target_is_directory=True);env['MERCURY_INBOX_DIR']=str(alias)
  transcript(rp,'older','F5-UNKNOWN-PRE-'+mode)
  if mode=='early-provisional':mercury('add-project','--provisional',name)
  audit('disable')
  secrets=['F5-SECRET-'+mode+'-'+part for part in ('new','append','collab','inbox')]
  transcript(rp,'off',secrets[0]);transcript(rp,'older',secrets[1]);transcript(c,'collab-old',secrets[2]);(ib/'jaiharness/old.md').write_text(secrets[3]+'\n')
  audit('enable')
  if mode=='register':mercury('add-project',name,rp)
  elif mode in ('finalize','early-provisional'):
   if mode=='finalize':mercury('add-project','--provisional',name)
   mercury('add-project','--finalize',pid,name,rp)
  elif mode=='archive':mercury('project','import',T/'project.tar','--id',pid,'--repo',rp)
  else:
   dossier=T/'external-dossier.md'
   dossier.write_text('mercury_transfer_version: 1\nproject_name: '+name+'\nrepo_dir: '+str(rp)+'\ncollab_dir: '+str(c)+'\ncreated: 2026-08-05T12:00:00Z\nsource: synthetic session\n\n'+''.join('## '+h+'\nSynthetic context.\n\n' for h in ('Mission','First Job','Repo State','Completed Work','In-Flight / Next Steps','Decisions','Risks & Known Issues','Verification','References')))
   mercury('import',dossier)
  collect(c);data=stored_bytes()
  for part,secret in zip(('new repo transcript','append to older transcript','collab transcript root','external inbox'),secrets):
   check('F5 '+mode+' excludes prior '+part,secret.encode() not in data)
  check('F5 '+mode+' keeps the newly constructed project record',bool(contents(c,'snapshot=project.md')))
  transcript(rp,'after','F5-AFTER-NEW-'+mode);transcript(rp,'older','F5-AFTER-APPEND-'+mode);(ib/'jaiharness/new.md').write_text('F5-AFTER-INBOX-'+mode+'\n')
  hint=c/'state/audit/collector-state.json'
  if hint.exists():hint.unlink()
  (ib/'jaiharness/old.md').chmod(0o600);collect(c);data=stored_bytes()
  check('F5 '+mode+' resumes new and appended external content after creation',all(('F5-AFTER-'+kind+'-'+mode).encode() in data for kind in ('NEW','APPEND','INBOX')))
  check('F5 '+mode+' exclusions survive lost hints and metadata changes',all(s.encode() not in data for s in secrets))
  env.pop('MERCURY_INBOX_DIR')
 # A newly constructed inbox really is inside the tree; do not over-exclude it while fixing F5.
 init=T/'inbox-init';init.write_text('#!/bin/sh\n"'+str(S/'bin/mercury-init')+'" "$@" || exit $?\nmkdir -p "$1/state/inbox/jaiharness"\nprintf "F5-INTERNAL-INBOX-ON\\n" > "$1/state/inbox/jaiharness/new.md"\n');init.chmod(0o700)
 mercury('add-project','F5 Internal',repo,extra={'MERCURY_INIT_BIN':str(init)});collect(home/'projects/f5-internal')
 check('F5 a newly constructed internal inbox stays eligible',b'F5-INTERNAL-INBOX-ON' in stored_bytes())

 # An override spelled inside the new tree may actually point outside; classify its opened directory.
 ib=T/'escaped-inbox';(ib/'jaiharness').mkdir(parents=True);audit('disable');(ib/'jaiharness/old.md').write_text('F5-SYMLINK-OFF\n');audit('enable')
 c=home/'projects/f5-escaped';env['MERCURY_INBOX_DIR']=str(c/'state/inbox')
 init=T/'escaped-init';init.write_text('#!/bin/sh\n"'+str(S/'bin/mercury-init')+'" "$@" || exit $?\nmkdir -p "$1/state"\nln -s "'+str(ib)+'" "$1/state/inbox"\n');init.chmod(0o700)
 mercury('add-project','F5 Escaped',repo,extra={'MERCURY_INIT_BIN':str(init)});collect(c)
 check('F5 an inbox override inside the project spelling cannot hide an external symlink target',b'F5-SYMLINK-OFF' not in stored_bytes())
 (ib/'jaiharness/new.md').write_text('F5-SYMLINK-ON\n');collect(c)
 check('F5 the authorized external inbox still collects later records',b'F5-SYMLINK-ON' in stored_bytes())
 env.pop('MERCURY_INBOX_DIR')
 # Conversely, an outside alias to a newly constructed internal inbox must keep its initial record.
 c=home/'projects/f5-internal-alias';alias=T/'internal-inbox-alias';alias.symlink_to(c/'state/inbox',target_is_directory=True);env['MERCURY_INBOX_DIR']=str(alias)
 init=T/'alias-init';init.write_text('#!/bin/sh\n"'+str(S/'bin/mercury-init')+'" "$@" || exit $?\nmkdir -p "$1/state/inbox/jaiharness"\nprintf "F5-INTERNAL-ALIAS-ON\\n" > "$1/state/inbox/jaiharness/new.md"\n');init.chmod(0o700)
 mercury('add-project','F5 Internal Alias',repo,extra={'MERCURY_INIT_BIN':str(init)});collect(c)
 check('F5 an alias to a constructed internal inbox retains its initial content',b'F5-INTERNAL-ALIAS-ON' in stored_bytes())
 env.pop('MERCURY_INBOX_DIR')
 audit('verify')
 # An unscoped receipt from the rejected r5 writer must not remain a blanket exemption.
 # Seed that historical record through the actual store writer, without collecting any source bytes.
 store=T/'legacy-receipt-store';env['MERCURY_AUDIT_STORE']=str(store)
 c=home/'projects/f5-legacy';rp=H/'projects/f5-legacy';rp.mkdir()
 ib=T/'legacy-inbox';(ib/'jaiharness').mkdir(parents=True);env['MERCURY_INBOX_DIR']=str(ib)
 transcript(rp,'older','F5-LEGACY-UNKNOWN');audit('disable')
 secrets=['F5-LEGACY-OFF-'+k for k in ('new','append','collab','inbox')]
 transcript(rp,'off',secrets[0]);transcript(rp,'older',secrets[1]);transcript(c,'collab-old',secrets[2]);(ib/'jaiharness/old.md').write_text(secrets[3]+'\n')
 audit('enable');c.mkdir();(c/'HANDOFF.md').write_text('F5 LEGACY INITIAL HANDOFF\n');(c/'project.md').write_text('project_id: f5-legacy\nrepo_dir: '+str(rp)+'\nstate: ready\n')
 switch=json.loads((store/'switches.ndjson').read_text().splitlines()[0]);epoch=datetime.datetime.fromisoformat(switch['ts'].replace('Z','+00:00')).timestamp()
 identity='home='+str(c)+'|component=collector|off-open='+format(epoch,'.3f')
 raw=json.dumps({'start':epoch,'snapshot':{'streams':{},'files':{}},'creation_policy':'historical-creation-token'}).encode()
 event={'discriminator':'record','ts':None,'home':str(home),'project_id':c.name,'task_id':None,'launch_id':None,'session_id':None,'actor':'mercury','role':None,'kind':'health','labels':{},'summary':'legacy creation receipt','text':'legacy creation receipt','links':{},'flags':[]}
 cap={'source':{'kind':'store','identity':identity,'generation':'0:0:0','coverage':'producer-journal','format':None,'parser_version':'legacy-test'},'range':[0,len(raw)],'raw_b64':base64.b64encode(raw).decode(),'events':[event],'cursor':len(raw)}
 committed=subprocess.run(['perl',str(S/'packaging/audit/store.pl'),'commit',str(store),'-'],input=json.dumps(cap)+'\n',env=env,capture_output=True,text=True,timeout=60)
 assert committed.returncode==0,committed.stderr
 collect(c);data=stored_bytes()
 for part,secret in zip(('new transcript','appended transcript','collab transcript','external inbox'),secrets):
  check('F5 a legacy receipt excludes prior '+part,secret.encode() not in data)
 check('F5 repairing a legacy receipt preserves its project-tree proof','F5 LEGACY INITIAL HANDOFF\n' in contents(c,'snapshot=HANDOFF.md'))
 transcript(rp,'older','F5-LEGACY-AFTER-APPEND');transcript(rp,'after','F5-LEGACY-AFTER-NEW');(ib/'jaiharness/new.md').write_text('F5-LEGACY-AFTER-INBOX\n')
 hint=c/'state/audit/collector-state.json'
 if hint.exists():hint.unlink()
 collect(c);data=stored_bytes()
 check('F5 a repaired legacy receipt resumes external collection after hint loss',all(('F5-LEGACY-AFTER-'+k).encode() in data for k in ('APPEND','NEW','INBOX')))
 check('F5 a repaired legacy receipt keeps the original off bytes excluded',all(s.encode() not in data for s in secrets))
 audit('verify')
 # A source root may also be attached through an inbox override after the project was constructed.
 env.pop('MERCURY_INBOX_DIR');mercury('add-project','F5 Later Inbox',rp);c=home/'projects/f5-later-inbox'
 env['MERCURY_INBOX_DIR']=str(ib);collect(c)
 check('F5 an inbox bound after construction excludes its unknown-age files',secrets[3].encode() not in stored_bytes())
 (ib/'jaiharness/later.md').write_text('F5-LATE-BOUND-INBOX-AFTER\n');collect(c)
 check('F5 an inbox bound later still collects subsequent records',b'F5-LATE-BOUND-INBOX-AFTER' in stored_bytes())
 (c/'state/audit/collector-state.json').unlink();collect(c)
 check('F5 the late inbox boundary survives loss of collector hints',secrets[3].encode() not in stored_bytes())
 audit('verify')
 transcript(rp,'older','F5-SECOND-ON-BACKLOG')
 audit('disable')
 second_off=['F5-SECOND-OFF-'+k for k in ('NEW','CHANGED','REPO')]
 (ib/'jaiharness/second-off.md').write_text(second_off[0]+'\n');(ib/'jaiharness/old.md').write_text(second_off[1]+'\n');transcript(rp,'older',second_off[2])
 audit('enable');collect(c);data=stored_bytes()
 for kind,secret in zip(('new inbox record','changed inbox record','repo append'),second_off):
  check('F5 a later off interval excludes its '+kind,secret.encode() not in data)
 check('F5 uncollected on-period backlog survives the later disable',b'F5-SECOND-ON-BACKLOG' in data)
 (ib/'jaiharness/second-on.md').write_text('F5-SECOND-ON-INBOX\n');transcript(rp,'older','F5-SECOND-ON-REPO')
 (c/'state/audit/collector-state.json').unlink();collect(c);data=stored_bytes()
 check('F5 activity resumes after the later off interval',all(('F5-SECOND-ON-'+k).encode() in data for k in ('INBOX','REPO')))
 check('F5 later exclusions survive hint loss instead of reusing an earlier cutoff',all(s.encode() not in data for s in second_off))
 audit('verify')
 # Slow metadata verification must not consume every pass's source-reading budget forever.
 (c/'notes/after-slow-metadata.md').write_text('F5-CONTENT-AFTER-SLOW-METADATA\n')
 ready=T/'slow-metadata-ready';release=T/'slow-metadata-release'
 proc=subprocess.Popen(['perl',str(S/'packaging/audit/collect.pl'),'--store',str(store),'--project',str(c),'--seconds','0.3'],env=dict(env,MERCURY_AUDIT_COLLECT_PAUSE='after-progress:'+str(ready)+':'+str(release)),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
 try:
  until=time.monotonic()+10
  while not ready.exists() and proc.poll() is None and time.monotonic()<until:time.sleep(.01)
  reached=ready.exists();time.sleep(.4);release.write_text('go');out,err=proc.communicate(timeout=30)
  check('F5 slow boundary metadata does not starve subsequent source capture',reached and proc.returncode==0 and b'F5-CONTENT-AFTER-SLOW-METADATA' in stored_bytes(),{'reached':reached,'rc':proc.returncode,'err':err})
 finally:
  if proc.poll() is None:os.killpg(proc.pid,signal.SIGKILL);proc.communicate()
 audit('verify')
print(str(sum(results))+' passed, '+str(len(results)-sum(results))+' failed')
sys.exit(0 if all(results) else 1)
