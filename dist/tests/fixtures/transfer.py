"""Behavior-level transfer tests. Disposable homes, private tmux, no real network peers."""
import copy, hashlib, importlib.util, io, json, os, pathlib, shutil, subprocess, sys, tarfile, tempfile, time
sys.dont_write_bytecode=True
P=pathlib.Path
app=P(sys.argv[1]).resolve(); passed=0

def check(label, ok, detail=''):
 global passed
 assert ok, label+': '+str(detail)[-3000:]
 passed+=1;print('PASS '+label,flush=True)

def digest(root):
 return {str(p.relative_to(root)):('L',os.readlink(p)) if p.is_symlink() else ('F',hashlib.sha256(p.read_bytes()).hexdigest(),p.stat().st_mode&0o777) if p.is_file() else ('D',p.stat().st_mode&0o777) for p in root.rglob('*')}

with tempfile.TemporaryDirectory(prefix='mercury-transfer-') as tmp:
 t=P(tmp);a=t/'source user';b=t/'destination user';a.mkdir();b.mkdir();tools=t/'tools';tools.mkdir()
 tmux=shutil.which('tmux');sock=t/'tmux.sock'
 (tools/'tmux').write_text('#!/bin/sh\nexec '+str(tmux)+' -S '+str(sock)+' -f /dev/null "$@"\n');(tools/'tmux').chmod(0o755)
 def env(h):return dict(HOME=str(h),PATH=str(tools)+':/usr/bin:/bin',SHELL='/bin/bash',LANG='C.UTF-8',TERM='xterm-256color',MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_FORENSICS='0',MERCURY_TELEMETRY_DISABLE='1',MERCURY_NETWORK='0',MERCURY_CLAUDE_BIN='/bin/true',MERCURY_CODEX_BIN='/bin/true',PYTHONDONTWRITEBYTECODE='1',GIT_AUTHOR_NAME='Test Human',GIT_AUTHOR_EMAIL='human@example.test',GIT_COMMITTER_NAME='Test Human',GIT_COMMITTER_EMAIL='human@example.test')
 def run(h,*args):return subprocess.run([str(app/'bin/mercury'),*map(str,args)],env=env(h),cwd=h,text=True,capture_output=True,timeout=40)
 def git(*args):return subprocess.check_output(['git','-C',str(repo),*args],env=env(a),text=True).strip()
 for h in (a,b):
  p=run(h,'init');check('initialize '+h.name,p.returncode==0,p.stderr)
  check('new home carries transfer tooling',(h/'.mercury/bin/mercury-transfer').is_file() and (h/'.mercury/packaging/transfer.py').is_file())
 repo=a/'nonstandard/my app';repo.mkdir(parents=True)
 git('init','-b','main');(repo/'tracked').write_text('original\n');(repo/'.gitignore').write_text('ignored\n');git('add','.');git('commit','-m','Initial human work')
 (repo/'tracked').write_text('staged\n');git('add','tracked');(repo/'tracked').write_text('unstaged\n')
 (repo/'untracked').write_bytes(b'\x00unfinished\xff');(repo/'ignored').write_text('ignored work');(repo/'.env').write_text('EXAMPLE=fixture\n');(repo/'empty').mkdir();(repo/'link').symlink_to('tracked');(repo/'script').write_text('#!/bin/sh\nexit 0\n');(repo/'script').chmod(0o751)
 os.link(repo/'untracked',repo/'hardlink')
 (repo/'empty/data').write_text('linked directory contents')
 (repo/'alias').symlink_to('empty');(repo/'chain').symlink_to('alias/data')
 p=run(a,'add-project','My project',repo);check('register source',p.returncode==0,p.stderr)
 collab=a/'.mercury/projects/my-project';(collab/'notes/codex').mkdir(parents=True,exist_ok=True);(collab/'notes/codex/kept.md').write_text('unfinished task and human decisions\n')
 (collab/'state').mkdir(exist_ok=True);(collab/'state/workflow.json').write_text('{"task":{"status":"active","resume_policy":"automatic"}}')
 (collab/'state/workflow.json').chmod(0o600)
 (collab/'state/inbox/codex').mkdir(parents=True);(collab/'state/inbox/codex/old.md').write_text('old wake')
 (collab/'state/live').mkdir();(collab/'state/live/mercury-live.pid').write_text('99999999\n')
 (repo/'absolute-chain').symlink_to(repo/'alias/data')
 (repo/'project-context').symlink_to(collab/'notes/codex/kept.md')
 (collab/'state/note-link').symlink_to('../notes/codex/kept.md')
 # A real Python venv includes external interpreter links and internal aliases.
 p=subprocess.run([sys.executable,'-m','venv','--without-pip','--symlinks',str(repo/'.venv')],env=env(a),text=True,capture_output=True)
 check('create real source virtual environment',p.returncode==0,p.stderr)
 (repo/'.venv/bin/local-tool').write_text('#!'+str(repo/'.venv/bin/python')+'\n# human local tool\n')
 # The destination need not have the source runtime installed to preserve its files.
 absent=repo/'custom environment';(absent/'bin').mkdir(parents=True)
 (absent/'pyvenv.cfg').write_text('home = /opt/mercury-fixture-missing\nversion = 3.99\n')
 (absent/'bin/python').symlink_to('/opt/mercury-fixture-missing/python3.99')
 (absent/'bin/python3').symlink_to('python')
 runtime=t/'external-bin/python3.99';runtime.parent.mkdir()
 runtime.write_text('#!/bin/sh\ntouch '+str(t/'unexpected-execution')+'\n');runtime.chmod(0o751)
 (absent/'bin/python3.99').symlink_to(runtime)
 runtime_before=(runtime.read_bytes(),runtime.stat())
 p=run(a,'transfer','catalog');check('catalog command exists',p.returncode==0,p.stderr)
 catalog=json.loads(p.stdout);check('catalog has only registered user projects',[x['id'] for x in catalog['projects']]==['my-project'],catalog)
 archive=t/'project.mercury';before=digest(repo);history=digest(collab);status=git('status','--porcelain=v1');head=git('rev-parse','HEAD')
 p=run(a,'export','my-project','--output',archive);check('export complete snapshot',p.returncode==0,p.stdout+p.stderr)
 check('source repository and history retained',digest(repo)==before and digest(collab)==history)
 dest=b/'projects/my app';b_before=digest(b)
 p=run(b,'import',archive,'--dry-run');check('import preview',p.returncode==0,p.stdout+p.stderr)
 check('preview writes nothing',digest(b)==b_before)
 plan=json.loads(p.stdout);check('default repo is receiving home/projects',plan['repo']==str(dest),plan)
 check('preview identifies environments needing recreation',plan.get('python_environments')==['.venv','custom environment'],plan)
 p=run(b,'import',archive);check('import archive',p.returncode==0,p.stdout+p.stderr)
 result=json.loads(p.stdout);target=b/'.mercury/projects/my-project'
 expected={**before,'absolute-chain':('L','alias/data'),'project-context':('L',os.path.relpath(target/'notes/codex/kept.md',dest))}
 check('repo bytes modes and link chains preserved',digest(dest)==expected)
 check('absolute and cross-root links remain usable',(dest/'absolute-chain').read_text()=='linked directory contents' and (dest/'project-context').read_bytes()==(collab/'notes/codex/kept.md').read_bytes())
 check('symlink modification time preserved',(dest/'link').lstat().st_mtime_ns==(repo/'link').lstat().st_mtime_ns)
 check('hardlinks preserved',(dest/'untracked').stat().st_ino==(dest/'hardlink').stat().st_ino)
 check('project history retained',(target/'notes/codex/kept.md').read_bytes()==(collab/'notes/codex/kept.md').read_bytes())
 check('runtime starts fresh',not (target/'state/workflow.json').exists() and not (target/'state/inbox').exists() and not (target/'state/live').exists())
 check('old execution state retained as inert evidence',list((target/'imports').glob('*/source-state/workflow.json')))
 preserved=next((target/'imports').glob('*/source-state/workflow.json'))
 check('inert history retains original permissions',preserved.stat().st_mode&0o777==0o600)
 check('relocated state links still reach their original data',(preserved.parent/'note-link').read_bytes()==(collab/'notes/codex/kept.md').read_bytes())
 check('new record points to receiving repository','repo_dir: $HOME/projects/my app\n' in (target/'project.md').read_text())
 check('destination brief explains preserved environment portability','Recreate these Python environments before using them on this computer' in (target/'project.md').read_text())
 check('missing runtime is preserved without dereferencing',(dest/'custom environment/bin/python').is_symlink() and not (dest/'custom environment/bin/python').exists())
 check('external runtime never executed or modified',not (t/'unexpected-execution').exists() and runtime.read_bytes()==runtime_before[0] and runtime.stat().st_mtime_ns==runtime_before[1].st_mtime_ns and runtime.stat().st_mode==runtime_before[1].st_mode)
 new_status=subprocess.check_output(['git','-C',str(dest),'status','--porcelain=v1'],env=env(b),text=True).strip()
 check('Git staging and dirty state unchanged',new_status==status)
 check('Git commit retained',subprocess.check_output(['git','-C',str(dest),'rev-parse','HEAD'],text=True).strip()==head)
 p=run(b,'doctor','--all');check('imported record passes existing validator',p.returncode==0,p.stdout+p.stderr)
 after=digest(b);p=run(b,'import',archive);check('duplicate import refuses without changes',p.returncode!=0 and digest(b)==after,p.stderr)
 p=run(b,'import',archive,'--id','second','--repo',dest);check('existing repo never merged',p.returncode!=0 and digest(b)==after,p.stderr)
 p=run(b,'import',archive,'--id','second','--repo',b/'projects/custom');check('explicit separate import',p.returncode==0,p.stderr)
 (repo/'external').symlink_to(a/'outside');(a/'outside').write_text('outside project')
 p=run(a,'export','my-project','--output',t/'external.mercury');check('external dependency diagnosed before success',p.returncode!=0 and 'external' in p.stderr.lower() and not (t/'external.mercury').exists(),p.stderr);(repo/'external').unlink()
 git('config','core.worktree',str(repo))
 p=run(a,'export','my-project','--output',t/'git-pointer.mercury')
 check('absolute Git worktree binding refuses before successful snapshot',p.returncode!=0 and 'worktree' in p.stderr.lower() and not (t/'git-pointer.mercury').exists(),p.stdout+p.stderr)
 git('config','--unset','core.worktree')
 (repo/'.git/worktrees/external').mkdir(parents=True);(repo/'.git/worktrees/external/gitdir').write_text('/outside/.git')
 p=run(a,'export','my-project','--output',t/'git-external.mercury')
 check('primary checkout with external worktrees refuses',p.returncode!=0 and 'worktree' in p.stderr.lower(),p.stdout+p.stderr)
 shutil.rmtree(repo/'.git/worktrees')
 # Strict extraction must reject payload paths escaping the project; no partial registration.
 with tarfile.open(archive,'r:*') as tf:members=[(x,tf.extractfile(x).read() if x.isfile() else None) for x in tf]
 malicious=t/'evil.mercury'
 with tarfile.open(malicious,'w') as tf:
  for m,body in members:tf.addfile(m,io.BytesIO(body) if body is not None else None)
  m=tarfile.TarInfo('../escape');m.size=3;tf.addfile(m,io.BytesIO(b'bad'))
 before_b=digest(b);p=run(b,'import',malicious,'--id','evil');check('traversal rejected without destination writes',p.returncode!=0 and digest(b)==before_b and not (t/'escape').exists(),p.stderr)
 damaged=t/'damaged.mercury'
 with tarfile.open(damaged,'w') as tf:
  for m,body in members:
   if m.name=='repo/tracked':body=b'x'*len(body)
   tf.addfile(m,io.BytesIO(body) if body is not None else None)
 p=run(b,'import',damaged,'--id','damaged');check('hash mismatch rejected',p.returncode!=0 and digest(b)==before_b,p.stderr)
 hostile=t/'hostile-link.mercury'
 with tarfile.open(hostile,'w') as tf:
  for m,body in members:
   m=copy.copy(m)
   if m.name=='manifest.json':
    data=json.loads(body);data['entries']['repo/link']['target']='/etc/passwd';body=json.dumps(data).encode();m.size=len(body)
   elif m.name=='repo/link':m.linkname='/etc/passwd'
   tf.addfile(m,io.BytesIO(body) if body is not None else None)
 p=run(b,'import',hostile,'--id','hostile','--repo',b/'projects/hostile','--dry-run')
 check('forged link destination rejected without writes',p.returncode!=0 and digest(b)==before_b,p.stdout+p.stderr)
 for label,entry,target_value in [('runtime flag on arbitrary link','repo/link','/usr/bin/python3'),('runtime flag pointing to unrelated file','repo/.venv/bin/python','/etc/passwd')]:
  forged=t/(label.replace(' ','-')+'.mercury')
  with tarfile.open(forged,'w') as tf:
   for m,body in members:
    m=copy.copy(m)
    if m.name=='manifest.json':
     data=json.loads(body);data['entries'][entry].update(target=target_value,resolved=target_value,runtime='python');body=json.dumps(data).encode();m.size=len(body)
    elif m.name==entry:m.linkname=target_value
    tf.addfile(m,io.BytesIO(body) if body is not None else None)
  p=run(b,'import',forged,'--id','forged','--repo',b/'projects/forged','--dry-run')
  check(label+' rejected without writes',p.returncode!=0 and digest(b)==before_b,p.stdout+p.stderr)
 nested=t/'runtime-link-traversal.mercury';child='repo/.venv/bin/python/overwrite'
 with tarfile.open(nested,'w') as tf:
  for m,body in members:
   m=copy.copy(m)
   if m.name=='manifest.json':
    data=json.loads(body);data['entries'][child]=copy.deepcopy(data['entries']['repo/tracked']);body=json.dumps(data).encode();m.size=len(body)
   tf.addfile(m,io.BytesIO(body) if body is not None else None)
  body=next(body for m,body in members if m.name=='repo/tracked');m=tarfile.TarInfo(child);m.size=len(body);tf.addfile(m,io.BytesIO(body))
 p=run(b,'import',nested,'--id','nested','--repo',b/'projects/nested')
 check('payload cannot traverse an accepted runtime link',p.returncode!=0 and digest(b)==before_b,p.stdout+p.stderr)
 mixed=t/'mixed-runtime-link.mercury'
 with tarfile.open(mixed,'w') as tf:
  for m,body in members:
   m=copy.copy(m)
   if m.name=='manifest.json':
    data=json.loads(body);data['entries']['repo/custom environment/bin/python3.99']['hardlink']='repo/../../../source user/outside';body=json.dumps(data).encode();m.size=len(body)
   tf.addfile(m,io.BytesIO(body) if body is not None else None)
 outside_before=(a/'outside').stat()
 p=run(b,'import',mixed,'--id','mixed','--repo',b/'projects/mixed')
 check('mixed symbolic and hardlink metadata cannot touch external files',p.returncode!=0 and digest(b)==before_b and (a/'outside').stat().st_mode==outside_before.st_mode,p.stdout+p.stderr)
 invalid=t/'invalid-record.mercury'
 bad_record=next(body for m,body in members if m.name=='collab/project.md').replace(b'protocol_version: 1',b'protocol_version: 9')
 with tarfile.open(invalid,'w') as tf:
  for m,body in members:
   if m.name=='manifest.json':
    data=json.loads(body);entry=data['entries']['collab/project.md'];entry['sha256']=hashlib.sha256(bad_record).hexdigest();entry['size']=len(bad_record);body=json.dumps(data).encode();m=tarfile.TarInfo(m.name);m.size=len(body)
   elif m.name=='collab/project.md':body=bad_record
   tf.addfile(m,io.BytesIO(body) if body is not None else None)
 p=run(b,'import',invalid,'--id','bad-record','--repo',b/'projects/bad-record','--dry-run')
 check('preview rejects unsupported project record without destination writes',p.returncode!=0 and digest(b)==before_b,p.stdout+p.stderr)
 # Discovery packets are untrusted and expiry/dedup must work independently of networking.
 spec=importlib.util.spec_from_file_location('transfer',app/'packaging/transfer.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
 pkt={'protocol':'mercury-discovery-v1','instance':'a'*32,'name':'mercury-spider','user':'ice','port':22,'kind':'offer','nonce':'test'}
 check('valid discovery packet',mod.parse_offer(json.dumps(pkt).encode(),'192.0.2.5','test')['host']=='192.0.2.5')
 pkt['name']='bad\x1b[2J';check('terminal escape in announcement rejected',mod.parse_offer(json.dumps(pkt).encode(),'192.0.2.5','test') is None)
 pkt['name']='mercury-spider';pkt['nonce']='old';check('stale discovery response ignored',mod.parse_offer(json.dumps(pkt).encode(),'192.0.2.5','test') is None)
 # An existing empty directory is still somebody else's destination.
 one=t/'publish-one';two=t/'publish-two';one.mkdir();two.mkdir();(one/'keep').write_text('retained')
 try:mod.publish(one,two);refused=False
 except OSError:refused=True
 check('atomic publication refuses even an empty existing destination',refused and (one/'keep').read_text()=='retained' and list(two.iterdir())==[])
 # A formed team must remain valid even when the destination id changes.
 bound={**env(a),'MERCURY_HOME':str(a/'.mercury'),'MERCURY_COLLAB':str(collab),'MERCURY_PROJECT_ID':'my-project'}
 p=subprocess.run([str(app/'bin/mercury-team'),'set','codex','--expect-revision','0','--operator-request','Use the existing lead for transfer checks'],env=bound,text=True,capture_output=True)
 check('form source team',p.returncode==0,p.stderr)
 teamarchive=t/'team.mercury';p=run(a,'export','my-project','--output',teamarchive);check('export formed team',p.returncode==0,p.stderr)
 p=run(b,'import',teamarchive,'--id','renamed','--repo',b/'projects/renamed');check('import under different project id',p.returncode==0,p.stderr)
 bound={**env(b),'MERCURY_HOME':str(b/'.mercury'),'MERCURY_COLLAB':str(b/'.mercury/projects/renamed'),'MERCURY_PROJECT_ID':'renamed'}
 p=subprocess.run([str(app/'bin/mercury-team'),'status'],env=bound,text=True,capture_output=True)
 check('team roles survive destination id mapping',p.returncode==0 and json.loads(p.stdout)['lead']=='codex',p.stderr)
 # Interrupted two-root publication is recoverable and detects tampered retained stages.
 script=t/'interrupt.py';script.write_text("import importlib.util,sys\nfrom pathlib import Path\nspec=importlib.util.spec_from_file_location('transfer',sys.argv[1]);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)\norig=m.publish\ndef publish(self,target):\n if self.name.startswith('.transfer-'):raise OSError('injected publication interruption')\n return orig(self,target)\nm.publish=publish\nm.import_project(Path(sys.argv[2]),Path(sys.argv[3]),'interrupted',sys.argv[4])\n")
 p=subprocess.run(['python3',str(script),str(app/'packaging/transfer.py'),str(b/'.mercury'),str(teamarchive),str(b/'projects/interrupted')],env=env(b),text=True,capture_output=True)
 check('interrupted publish retains repository but no ready project',p.returncode!=0 and (b/'projects/interrupted').is_dir() and not (b/'.mercury/projects/interrupted').exists(),p.stderr)
 journals=[x for x in (b/'.mercury/.transfer/imports').glob('*/journal.json') if json.loads(x.read_text())['plan']['id']=='interrupted'];check('recovery journal retained',len(journals)==1)
 token=journals[0].parent.name;retained=b/'projects/interrupted/tracked';saved=retained.read_bytes();retained.write_text('new local edit')
 p=run(b,'transfer','recover',token)
 check('recovery refuses edited retained files without publishing',p.returncode!=0 and not (b/'.mercury/projects/interrupted').exists() and retained.read_text()=='new local edit',p.stderr)
 retained.write_bytes(saved)
 p=run(b,'transfer','recover',token);check('resume interrupted publication',p.returncode==0 and (b/'.mercury/projects/interrupted/project.md').is_file(),p.stderr)
 # Content can change after initial archive verification; extraction must check it again.
 script=t/'changed-archive.py';script.write_text("import importlib.util,sys,io\nfrom pathlib import Path\nspec=importlib.util.spec_from_file_location('transfer',sys.argv[1]);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)\noriginal=m.extract\ndef extract(tf,manifest,members,*roots):\n old=tf.extractfile\n tf.extractfile=lambda member: io.BytesIO(b'changed!') if member.name=='repo/tracked' else old(member)\n return original(tf,manifest,members,*roots)\nm.extract=extract\nm.import_project(Path(sys.argv[2]),Path(sys.argv[3]),'changed-archive',sys.argv[4])\n")
 p=subprocess.run(['python3',str(script),str(app/'packaging/transfer.py'),str(b/'.mercury'),str(teamarchive),str(b/'projects/changed-archive')],env={**env(b),'PYTHONDONTWRITEBYTECODE':'1'},text=True,capture_output=True)
 check('changed archive during extraction never publishes',p.returncode!=0 and 'archive changed during extraction' in p.stderr and not (b/'projects/changed-archive').exists() and not (b/'.mercury/projects/changed-archive').exists(),p.stderr)
 print(f'TRANSFER PASS {passed} checks')
