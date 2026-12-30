# 2026-09-22 — protocol_version: 1
"""Many Mercury identities, one checkout; disposable HOME, private tmux, inert agents."""
import concurrent.futures, hashlib, json, os, re, shlex, shutil, subprocess, sys, tempfile, time
from pathlib import Path

src=Path(sys.argv[1]).resolve(); passed=0
def check(name,ok,detail=''):
 global passed
 assert ok,name+': '+str(detail)[-3000:]
 passed+=1;print('PASS '+name,flush=True)
def snapshot(root):
 return {str(p.relative_to(root)):('link',os.readlink(p)) if p.is_symlink() else ('file',hashlib.sha256(p.read_bytes()).hexdigest()) if p.is_file() else ('dir',) for p in root.rglob('*')}
def fields(path):return dict(line.split(': ',1) for line in path.read_text().split('\n\n',1)[0].splitlines() if ': ' in line)
with tempfile.TemporaryDirectory(prefix='mercury-shared-repo-') as temp:
 h=Path(temp);home=h/'.mercury';projects=home/'projects';repo=h/'projects/sample';repo.mkdir(parents=True)
 (repo/'keep.txt').write_bytes(b'shared repository\x00preserve exactly');repo_before=snapshot(repo)
 tools=h/'tools';tools.mkdir();sock=h/'tmux.sock';tmux=shutil.which('tmux');assert tmux
 def script(name,body):
  p=tools/name;p.write_text(body);p.chmod(0o755);return str(p)
 script('tmux','#!/bin/sh\nexec '+shlex.quote(tmux)+' -S '+shlex.quote(str(sock))+' -f /dev/null "$@"\n')
 agent=script('agent','''#!/usr/bin/env python3
import json,os,time
from pathlib import Path
c=Path(os.environ['MERCURY_COLLAB'])
(c/'state'/('agent-'+os.environ['MERCURY_AGENT']+'.json')).write_text(json.dumps({'cwd':os.getcwd(),'env':{k:v for k,v in os.environ.items() if k.startswith('MERCURY_')}}))
while True:time.sleep(600)
''')
 live=script('mercury-live','''#!/usr/bin/env python3
import json,os,time
from pathlib import Path
p=Path(os.environ['MERCURY_LIVE_DIR']);p.mkdir(parents=True,exist_ok=True)
(p/'fixture-binding.json').write_text(json.dumps({k:v for k,v in os.environ.items() if k.startswith('MERCURY_')}))
while True:time.sleep(600)
''')
 env=dict(HOME=temp,PATH=str(tools)+':/usr/bin:/bin',SHELL='/bin/bash',LANG='C.UTF-8',TERM='xterm-256color',NO_COLOR='1',MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_TELEMETRY_DISABLE='1',MERCURY_ATTACH='0',MERCURY_INITIAL_SEND_SETTLE_SECONDS='0',MERCURY_LAUNCH_CLAIM_WAIT_SECONDS='0',MERCURY_CLAUDE_BIN=agent,MERCURY_CODEX_BIN=agent,MERCURY_LIVE_BIN=live)
 def run(*args,extra=None):return subprocess.run(['bash',str(src/'bin/mercury'),*args],env={**env,**(extra or {})},cwd=h,input='',capture_output=True,text=True,timeout=30)
 def tx(*args):return subprocess.run([str(tools/'tmux'),*args],env=env,cwd=h,capture_output=True,text=True,timeout=10)
 def wait(test):
  end=time.monotonic()+10
  while time.monotonic()<end:
   if test():return True
   time.sleep(.1)
  return False
 def bound(id,**extra):return dict(MERCURY_HOME=str(home),MERCURY_COLLAB=str(projects/id),MERCURY_PROJECT_ID=id,MERCURY_AGENT='codex',**extra)
 def boot(id):
  # agentchange S2d-3 (B1/B2): bound registration needs the provisional bootstrap roster the activated launcher (S2d-4)
  # creates; the pane then carries its launch, seat and incarnation.
  p=subprocess.run(['perl',str(src/'packaging/team.pl'),str(projects/id),id,'begin-launch','--launch','l-'+id,'--expect-roster-revision','0'],env=env,capture_output=True,text=True,timeout=30)
  assert p.returncode==0,p.stderr
  return dict(MERCURY_LAUNCH_ID='l-'+id,MERCURY_SEAT='right',MERCURY_INCARNATION='1')
 def selector(name):
  p=run('--dry-run');assert p.returncode==0,p.stderr
  match=re.search(r'^\s*(?:[›>]\s*)?(\d+)\. '+re.escape(name)+r'\s*$',p.stderr,re.M)
  assert match,p.stderr
  return match[1]
 def dossier(name):
  p=h/(name+'.md')
  p.write_text(f'mercury_transfer_version: 1\nproject_name: {name}\nrepo_dir: {repo}\ncollab_dir: {h}/ignored\ncreated: 2026-09-22T00:00:00Z\nsource: fixture\n\n'+''.join('## '+heading+'\nfixture\n\n' for heading in ('Mission','First Job','Repo State','Completed Work','In-Flight / Next Steps','Decisions','Risks & Known Issues','Verification','References')))
  return str(p)
 try:
  p=run('init',str(home));check('initialize disposable home',p.returncode==0,p.stderr)
  for dep in ('skills.py','live-reload.pl','restart-change.pl','agent-change-cli.pl','manifest.tsv','installed-command-contract.md'):
   check('new source home preserves '+dep,(home/'packaging'/dep).is_file() and
         (home/'packaging'/dep).read_bytes()==(src/'packaging'/dep).read_bytes())
  helper=home/'packaging/panel-state.pl'
  check('new source home preserves dashboard helper',helper.is_file() and helper.read_bytes()==(src/'packaging/panel-state.pl').read_bytes())
  kinds=home/'packaging/agent-kinds.pl'
  check('new source home carries the agent-kind registry reader',kinds.is_file() and kinds.read_bytes()==(src/'packaging/agent-kinds.pl').read_bytes())
  roster=home/'packaging/roster.pl'
  check('new source home carries the team roster model',roster.is_file() and roster.read_bytes()==(src/'packaging/roster.pl').read_bytes())
  bexec=home/'packaging/bound-exec.pl'
  check('new source home carries the bound-writer helper',bexec.is_file() and bexec.read_bytes()==(src/'packaging/bound-exec.pl').read_bytes())
  rids=home/'packaging/roster-ids.pl'
  check('new source home carries the roster id reader',rids.is_file() and rids.read_bytes()==(src/'packaging/roster-ids.pl').read_bytes())
  helper=home/'packaging/prompt-indicator.pl'
  check('new source home preserves prompt indicator helper',helper.is_file() and helper.read_bytes()==(src/'packaging/prompt-indicator.pl').read_bytes() and os.access(helper,os.X_OK)==os.access(src/'packaging/prompt-indicator.pl',os.X_OK))
  before=snapshot(home);p=run('init',str(home),'--refresh')
  check('new source home refresh validates without drift or writes',p.returncode==0 and snapshot(home)==before,p.stdout+p.stderr)
  for name in ('sample-ui','sample-mcp','sample memory'):
   p=run('add-project',name,str(repo));check('register shared repo '+name,p.returncode==0,p.stdout+p.stderr)
  ids=('sample-ui','sample-mcp','sample-memory')
  check('spaces in display name do not merge project identity',fields(projects/'sample-memory/project.md')['project_name']=='sample memory')
  check('shared repo projects have independent collaboration baselines',all((projects/id/'HANDOFF.md').is_file() and (projects/id/'memory/INDEX.codex.md').is_file() for id in ids))
  before=snapshot(projects)
  p=run('add-project','sample-ui',str(repo));check('same project id still refuses without changing records',p.returncode!=0 and snapshot(projects)==before,p.stderr)
  alias=h/'sample-link';alias.symlink_to(repo,target_is_directory=True)
  p=run('add-project','sample-alias',str(alias));check('physical path alias can belong to another project',p.returncode==0,p.stderr)
  locator=fields(projects/'sample-alias/project.md')['repo_dir'].replace('$HOME',str(h))
  check('alias resolves to shared repo without deduplicating the project',Path(locator).resolve()==repo)
  with concurrent.futures.ThreadPoolExecutor(2) as pool:
   results=list(pool.map(lambda name:run('add-project',name,str(repo)),('sample-parallel-one','sample-parallel-two')))
  check('concurrent distinct projects may register the same repo',all(p.returncode==0 for p in results),'\n'.join(p.stderr for p in results))
  with concurrent.futures.ThreadPoolExecutor(2) as pool:
   results=list(pool.map(lambda _:run('add-project','sample-one-id',str(repo)),range(2)))
  check('concurrent same-id registration still has exactly one winner',sum(p.returncode==0 for p in results)==1)
  p=run('add-project','--provisional','sample-onboarding');assert p.returncode==0,p.stderr
  c=projects/'sample-onboarding';(c/'memory/kept.txt').write_text('onboarding history')
  p=run('add-project','sample onboarding',str(repo),extra=bound(c.name,MERCURY_FIRST_CONTACT='1',**boot(c.name)))
  check('bound onboarding finalizes in place on shared repo',p.returncode==0 and fields(c/'project.md')['state']=='ready' and (c/'memory/kept.txt').read_text()=='onboarding history',p.stderr)
  p=run('add-project','--provisional','sample-import');assert p.returncode==0,p.stderr
  c=projects/'sample-import';d=dossier('sample import');before=snapshot(projects)
  p=run('import','--dry-run','--finalize',c.name,d)
  check('shared-repo import dry-run is read-only',p.returncode==0 and snapshot(projects)==before,p.stderr)
  p=run('import',d,extra=bound(c.name,MERCURY_IMPORT_MODE='1',**boot(c.name)))
  check('bound import finalizes independently on shared repo',p.returncode==0 and (c/'imports/sample-import-dossier.md').read_bytes()==Path(d).read_bytes(),p.stderr)
  d=dossier('sample imported direct');p=run('import',d)
  check('unbound import creates another shared-repo project',p.returncode==0 and (projects/'sample-imported-direct/project.md').is_file(),p.stderr)
  other=h/'other';other.mkdir();p=run('add-project','sample-rebind',str(other));assert p.returncode==0,p.stderr
  peer_before=snapshot(projects/'sample-ui');rec=projects/'sample-rebind/project.md';body=rec.read_text().split('\n\n',1)[1]
  p=run('project','set','sample-rebind','repo',str(alias))
  check('existing project can switch to shared repo without changing peer or brief',p.returncode==0 and snapshot(projects/'sample-ui')==peer_before and rec.read_text().split('\n\n',1)[1]==body,p.stderr)
  before=snapshot(projects);p=run('doctor','--all')
  check('doctor accepts shared repositories without duplicate warnings',p.returncode==0 and 'records.duplicate' not in p.stdout and all('PASS record.'+id+' ' in p.stdout for id in ids) and snapshot(projects)==before,p.stdout+p.stderr)
  for label,path in (('home',home),('collab',projects/'sample-ui'),('missing',h/'missing')):
   before=snapshot(projects);p=run('add-project','bad-'+label,str(path))
   check('shared-repo support preserves '+label+' guard',p.returncode!=0 and snapshot(projects)==before,p.stderr)
  # Distinct teams and histories remain keyed by project, never by repo path.
  for id,lead in (('sample-ui','codex'),('sample-mcp','claude-code')):
   # Prelaunch role setup is the Operator's (unbound) route: no agent is running yet (agentchange S2c).
   p=run('team','set',lead,'--expect-revision','0','--operator-request','Operator assigns '+lead+' to '+id,extra={**bound(id),'MERCURY_AGENT':''})
   check('set independent team '+id,p.returncode==0,p.stdout+p.stderr)
   (projects/id/'memory/fixture.txt').write_text(id+' private history')
  p=run('team','status',extra=bound('sample-memory'))
  check('third project does not inherit its repo peers team',p.returncode==0 and json.loads(p.stdout)['phase']=='unassigned',p.stderr)
  for id,name in zip(ids,('sample-ui','sample-mcp','sample memory')):
   p=run('--select',selector(name));check('launch independent shared-repo session '+id,p.returncode==0,p.stdout+p.stderr)
   c=projects/id
   check('both agents and coordinator start for '+id,wait(lambda:all((c/'state'/('agent-'+a+'.json')).is_file() for a in ('codex','claude-code')) and (c/'state/live/fixture-binding.json').is_file()))
   for a in ('codex','claude-code'):
    actual=json.loads((c/'state'/('agent-'+a+'.json')).read_text());e=actual['env']
    check(id+' '+a+' receives own identity and common repo',actual['cwd']==str(repo) and e['MERCURY_PROJECT_ID']==id and e['MERCURY_COLLAB']==str(c) and e['MERCURY_REPO']==str(repo) and e['MERCURY_LIVE_DIR']==str(c/'state/live'),e)
   p=run('whoami',extra=bound(id))
   check('whoami keeps project identity '+id,p.returncode==0 and 'project_name='+name+'\n' in p.stdout and 'collab='+str(c)+'\n' in p.stdout and 'repo='+str(repo)+'\n' in p.stdout,p.stdout+p.stderr)
  p=tx('list-sessions','-F','#{session_name}')
  check('three shared-repo sessions coexist',p.returncode==0 and all('mercury-'+id in p.stdout.splitlines() for id in ids),p.stdout)
  ledgers={id:(projects/id/'state/conversations.tsv').read_text().splitlines() for id in ids}
  conversation_ids=[rows[-1].split('\t')[0] for rows in ledgers.values()]
  check('native conversations have distinct project-scoped ledger rows',len(set(conversation_ids))==3 and all(rows[-1].split('\t')[2:4]==[id,str(projects/id)] for id,rows in ledgers.items()))
  p=run('--select',selector('sample-mcp'),extra={'MERCURY_CLAUDE_FLAGS':'--resume '+conversation_ids[0]})
  check('same repo does not authorize another projects native conversation',p.returncode!=0 and 'not recorded for project' in p.stderr,p.stderr)
  # Deleting the idle UI history must be allowed while its repo peer remains live.
  p=tx('kill-session','-t','=mercury-sample-ui');assert p.returncode==0,p.stderr
  peer_before={id:snapshot(projects/id) for id in ids[1:]}
  p=run('project','rename','sample-ui','Sample frontend')
  check('rename is independent of live repo peer',p.returncode==0,p.stderr)
  p=run('project','delete','sample-ui','--confirm')
  check('delete removes only selected Mercury history',p.returncode==0 and not (projects/'sample-ui').exists(),p.stdout+p.stderr)
  check('delete preserves shared repository and peer histories',snapshot(repo)==repo_before and all(snapshot(projects/id)==peer_before[id] for id in ids[1:]))
  check('delete leaves other shared-repo sessions alive',all(tx('has-session','-t','=mercury-'+id).returncode==0 for id in ids[1:]))
 finally:tx('kill-server')
print(f'{passed} passed, 0 failed')
