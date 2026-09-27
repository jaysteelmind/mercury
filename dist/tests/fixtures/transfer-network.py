"""Active discovery, SSH/SCP boundary and real checkpoint on a private tmux server."""
import importlib.util,json,os,pathlib,pty,re,select,shlex,shutil,socket,subprocess,sys,tempfile,time
sys.dont_write_bytecode=True
P=pathlib.Path;app=P(sys.argv[1]).resolve();passed=0

def check(name,ok,detail=''):
 global passed
 assert ok,name+': '+str(detail)[-3500:]
 passed+=1;print('PASS '+name,flush=True)
def wait(test,seconds=8):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  if test():return True
  time.sleep(.1)
 return False
with tempfile.TemporaryDirectory(prefix='mercury-transfer-network-') as td:
 t=P(td);a=t/'source';b=t/'destination';a.mkdir();b.mkdir();tools=t/'tools';tools.mkdir();sock=t/'tmux.sock'
 tmux=shutil.which('tmux');advertisers=[];ui=None
 def script(name,body):
  p=tools/name;p.write_text(body);p.chmod(0o755);return str(p)
 script('tmux','#!/bin/sh\nexec '+shlex.quote(tmux)+' -S '+shlex.quote(str(sock))+' -f /dev/null "$@"\n')
 def env(h):return dict(HOME=str(h),LOGNAME='fixture',PATH=str(tools)+':/usr/bin:/bin',SHELL='/bin/bash',LANG='C.UTF-8',TERM='xterm-256color',MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_NETWORK='0',MERCURY_TELEMETRY_DISABLE='1',MERCURY_FORENSICS='0',MERCURY_SHUTDOWN_MESSAGE_SECONDS='.01',MERCURY_CLAUDE_BIN='/bin/true',MERCURY_CODEX_BIN='/bin/true')
 def run(h,*args,extra=None,timeout=35):return subprocess.run(list(map(str,args)),env={**env(h),**(extra or {})},text=True,capture_output=True,timeout=timeout)
 def mercury(h,*args,extra=None,timeout=35):return run(h,app/'bin/mercury',*args,extra=extra,timeout=timeout)
 def tx(*args):
  p=run(a,tools/'tmux',*args);assert p.returncode==0,p.stderr;return p.stdout.strip()
 try:
  for h in (a,b):
   p=mercury(h,'init');check('initialize '+h.name,p.returncode==0,p.stderr)
  repo=a/'projects/Research';repo.mkdir(parents=True);(repo/'research.md').write_text('human research in progress\n')
  p=mercury(a,'add-project','Research',repo);check('register source project',p.returncode==0,p.stderr)
  c=a/'.mercury/projects/research';live=c/'state/live';live.mkdir(parents=True)
  # Bind a private, idle session. Discovery never uses the external LAN in this test.
  pane=tx('new-session','-d','-s','transfer-source','-x','120','-y','40','-P','-F','#{pane_id}','sleep 600')
  binding={'MERCURY_HOME':str(a/'.mercury'),'MERCURY_COLLAB':str(c),'MERCURY_PROJECT_ID':'research','MERCURY_APP':str(app),'MERCURY_SESSION':'transfer-source','MERCURY_LAUNCH_ID':'l-transfer-test'}
  for k,v in binding.items():tx('set-environment','-t','=transfer-source',k,v)
  with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
  network={'MERCURY_NETWORK':'1','MERCURY_DISCOVERY_INTERFACE':'127.0.0.1','MERCURY_DISCOVERY_PORT':str(port)}
  for _ in range(2):advertisers.append(subprocess.Popen([str(app/'bin/mercury-transfer'),'advertise'],env={**env(a),**network},stdout=subprocess.PIPE,stderr=subprocess.PIPE))
  check('active instance identity initialized',wait(lambda:(a/'.mercury/.transfer/instance.json').is_file()))
  p=mercury(b,'transfer','discover','--seconds','1.5',extra=network);check('real multicast query succeeds',p.returncode==0,p.stderr)
  peers=json.loads(p.stdout);check('duplicate advertisers produce one server',len(peers)==1,peers)
  check('hostname label automatic',peers[0]['name']=='mercury-'+socket.gethostname().split('.')[0],peers)
  check('discovery does not expose project catalog','projects' not in peers[0])
  # SSH stub is an authenticated-transport boundary fixture: exact fixed remote command, JSON stdin.
  transport_log=t/'transport.jsonl'
  script('ssh','''#!/usr/bin/env python3
import json,os,subprocess,sys
from pathlib import Path
args=sys.argv[1:]
assert args[-1]=='exec "$HOME/.local/bin/mercury" transfer rpc',args
assert args[-2]=='fixture@127.0.0.1',args
request=json.load(sys.stdin)
with Path('''+repr(str(transport_log))+''').open('a') as f:f.write(json.dumps({'tool':'ssh','args':args,'request':request})+'\\n')
env='''+repr(env(a))+'''
p=subprocess.run(['''+repr(str(app/'bin/mercury'))+''','transfer','rpc'],env=env,input=json.dumps(request),text=True,capture_output=True)
sys.stdout.write(p.stdout);sys.stderr.write(p.stderr);sys.exit(p.returncode)
''')
  script('scp','''#!/usr/bin/env python3
import json,shutil,sys
from pathlib import Path
args=sys.argv[1:]
assert args[-2].startswith('fixture@127.0.0.1:.mercury/.transfer/exports/'),args
relative=args[-2].split(':',1)[1]
assert '..' not in Path(relative).parts
with Path('''+repr(str(transport_log))+''').open('a') as f:f.write(json.dumps({'tool':'scp','args':args})+'\\n')
shutil.copyfile(Path('''+repr(str(a))+''')/relative,args[-1])
''')
  p=mercury(b,'transfer','pull','127.0.0.1','research','--user','fixture')
  check('running project cannot be copied without checkpoint',p.returncode!=0 and 'live session' in p.stderr,p.stderr)
  # Turn the two panes into actual inert terminal agents that receive and acknowledge saves.
  cp=pane;dp=tx('split-window','-h','-t',cp,'-P','-F','#{pane_id}','sleep 600')
  tx('set-option','-t','transfer-source','@mercury_claude_pane',cp);tx('set-option','-t','transfer-source','@mercury_codex_pane',dp)
  for agent,pane in [('claude-code',cp),('codex',dp)]:
   control=t/agent;control.mkdir();(control/'mode').write_text('auto')
   pane_env={**binding,**env(a),'MERCURY_AGENT':agent,'TMUX':str(sock)+',0,0'}
   cmd=shlex.join(['env',*[k+'='+v for k,v in pane_env.items()],'python3',str(app/'tests/fixtures/shutdown-agent.py'),agent,str(control)])
   tx('respawn-pane','-k','-t',pane,cmd)
  p=run(a,app/'bin/mercury-team','set','codex','--expect-revision','0','--operator-request','Set fixture lead',extra=binding);check('form checkpoint team',p.returncode==0,p.stderr)
  check('source agents ready',wait(lambda:'gpt-test ready' in tx('capture-pane','-p','-t',dp)))
  # An incompatible project must be refused BEFORE asking the lead to close it.
  (repo/'outside-data').symlink_to(a/'outside');(a/'outside').write_text('external human data')
  p=mercury(b,'transfer','pull','127.0.0.1','research','--user','fixture','--checkpoint',timeout=60)
  check('dependency preflight refuses before saving or closing source',p.returncode!=0 and 'external' in p.stderr.lower() and 'Saving and closing' not in p.stderr and run(a,tools/'tmux','has-session','-t','=transfer-source').returncode==0 and not list((c/'notes/codex').glob('shutdown-*.md')),p.stderr)
  (repo/'outside-data').unlink()
  p=run(a,sys.executable,'-m','venv','--without-pip','--symlinks',repo/'.venv')
  check('create venv for authenticated transfer',p.returncode==0,p.stderr)
  # Exercise the actual discovery picker, authenticated catalog, checkpoint and SCP in one flow.
  master,slave=pty.openpty()
  def child():os.setsid();import fcntl,termios;fcntl.ioctl(slave,termios.TIOCSCTTY,0)
  ui=subprocess.Popen([str(app/'bin/mercury'),'import'],env={**env(b),**network},stdin=slave,stdout=slave,stderr=slave,preexec_fn=child);os.close(slave)
  transcript=b'';data=b''
  for prompt,reply in [('Choose source','1'),('Choose project','1'),('Import project?','y')]:
   end=time.monotonic()+10
   while time.monotonic()<end and prompt.encode() not in data:
    if select.select([master],[],[],.1)[0]:
     try:chunk=os.read(master,65536);data+=chunk;transcript+=chunk
     except OSError:break
   check('discovered import prompt '+prompt,prompt.encode() in data,data)
   os.write(master,(reply+'\n').encode());data=b''
  end=time.monotonic()+60
  while time.monotonic()<end and ui.poll() is None:
   if select.select([master],[],[],.1)[0]:
    try:transcript+=os.read(master,65536)
    except OSError:break
  ui.wait(timeout=5);os.close(master)
  check('SSH checkpoint, SCP download and import complete through discovered picker',ui.returncode==0,transcript)
  check('discovery flow needs no username port or destination questions',all(x not in transcript for x in (b'SSH username',b'SSH port',b'Repository destination [')),transcript)
  dest=b/'.mercury/projects/research'
  check('actual lead checkpoint transferred',list((dest/'notes/codex').glob('shutdown-*.md')))
  check('repository copied with full contents',(b/'projects/Research/research.md').read_text()=='human research in progress\n')
  check('network copy retains venv and reports recreation',(b/'projects/Research/.venv/pyvenv.cfg').read_bytes()==(repo/'.venv/pyvenv.cfg').read_bytes() and (b/'projects/Research/.venv/bin/python').is_symlink() and b'Recreate these Python environments' in transcript,transcript)
  check('source repository retained',(repo/'research.md').is_file())
  check('source session saved and closed',run(a,tools/'tmux','has-session','-t','=transfer-source').returncode!=0)
  check('advertisement ends with source session',wait(lambda:all(p.poll() is not None for p in advertisers)))
  p=mercury(b,'transfer','discover','--seconds','.5',extra=network);check('closed Mercury disappears',p.returncode==0 and json.loads(p.stdout)==[],p.stderr)
  events=[json.loads(x) for x in transport_log.read_text().splitlines()]
  check('SSH authenticates before data transfer',events[0]['tool']=='ssh' and events[0]['request']['op']=='catalog')
  check('SCP is used and completed export cache released',any(x['tool']=='scp' for x in events) and events[-1]['request']['op']=='release')
  # Offline UI shares the verified importer and exits cancellation without a provisional project.
  before={x.name for x in (b/'.mercury/projects').iterdir()}
  master,slave=pty.openpty()
  ui=subprocess.Popen([str(app/'bin/mercury'),'--select','1'],env={**env(b),**network},stdin=slave,stdout=slave,stderr=slave,preexec_fn=child);os.close(slave)
  data=b'';end=time.monotonic()+8
  while time.monotonic()<end and b'Choose an action:' not in data:
   if select.select([master],[],[],.2)[0]:
    try:data+=os.read(master,65536)
    except OSError:break
  check('startup option one opens server picker',b'IMPORT A MERCURY PROJECT' in data and b'Choose an action:' in data,data)
  os.write(master,b'q\n');ui.wait(timeout=5);os.close(master)
  check('cancel creates no project/session',ui.returncode==130 and {x.name for x in (b/'.mercury/projects').iterdir()}==before)
  archive=t/'menu.mercury';p=mercury(a,'export','research','--output',archive)
  check('offline menu archive prepared',p.returncode==0,p.stderr)
  agent=script('agent','''#!/usr/bin/env python3
import json,os,sys
from pathlib import Path
args=sys.argv[1:]
if '--version' in args:print('inert fixture');sys.exit(0)
if args[-2:]==['debug','prompt-input']:
 content=[]
 values=[a.split('=',1)[1] for i,a in enumerate(args) if i and args[i-1] in ('-c','--config') and a.startswith('developer_instructions=')]
 if values:
  try:value=json.loads(values[-1])
  except ValueError:value=values[-1]
  content.append({'type':'input_text','text':value})
 content.append({'type':'input_text','text':'<skills_instructions>fixture</skills_instructions>'})
 print(json.dumps([{'type':'message','role':'developer','content':content}]))
 sys.exit(0)
control=Path(os.environ['HOME'])/os.environ['MERCURY_AGENT'];control.mkdir(exist_ok=True)
(control/'native-argv.json').write_text(json.dumps(args))
os.execv(sys.executable,[sys.executable,'''+repr(str(app/'tests/fixtures/workflow-agent.py'))+''',*args])
''')
  launch={**env(b),**network,'MERCURY_NETWORK':'0','MERCURY_ATTACH':'0','MERCURY_IDENTITY_FLAGS':'1','MERCURY_INITIAL_SEND_SETTLE_SECONDS':'0','MERCURY_LIVE_POLL_SECONDS':'1','MERCURY_CODEX_SUBMIT_VERIFY_SECONDS':'.05','MERCURY_CLAUDE_BIN':agent,'MERCURY_CODEX_BIN':agent}
  master,slave=pty.openpty()
  ui=subprocess.Popen([str(app/'bin/mercury'),'--select','1','--session','imported-menu'],env=launch,stdin=slave,stdout=slave,stderr=slave,preexec_fn=child);os.close(slave)
  data=b''
  for prompt,reply in [('Choose an action:','f'),('Project archive:',str(archive)),('Repository destination',''),('Project id',''),('Repository destination',str(b/'projects/menu-repo')),('Project id','menu-import'),('Import project?','y')]:
   end=time.monotonic()+10
   while time.monotonic()<end and prompt.encode() not in data:
    if select.select([master],[],[],.2)[0]:
     try:data+=os.read(master,65536)
     except OSError:break
   check('menu prompt '+prompt,prompt.encode() in data,data)
   os.write(master,(reply+'\n').encode());data=b''
  end=time.monotonic()+25
  while time.monotonic()<end and ui.poll() is None:
   if select.select([master],[],[],.2)[0]:
    try:data+=os.read(master,65536)
    except OSError:break
  ui.wait(timeout=5);os.close(master)
  check('menu imports and launches selected project',ui.returncode==0 and (b/'.mercury/projects/menu-import/project.md').is_file(),data)
  check('both agents orient in imported project',wait(lambda:all((b/x/'env').is_file() for x in ('codex','claude-code'))))
  agent_env={x:json.loads((b/x/'env').read_text()) for x in ('codex','claude-code')}
  check('launch has destination identity and repository',all(e['MERCURY_PROJECT_ID']=='menu-import' and e['MERCURY_REPO']==str(b/'projects/menu-repo') for e in agent_env.values()),agent_env)
  for name in ('claude-code','codex'):
   args=json.loads((b/name/'native-argv.json').read_text())
   if name=='claude-code':
    text=args[args.index('--append-system-prompt')+1]
    raw=args[args.index('--settings')+1]
    settings=json.loads(raw if raw.lstrip().startswith('{') else P(raw).read_text())['attribution']
    check('imported Claude native attribution stays disabled',settings.get('commit')=='' and settings.get('pr')=='' and settings.get('sessionUrl') is False,settings)
   else:text=json.loads(next(x.split('=',1)[1] for x in args if x.startswith('developer_instructions=')))
   check(name+' imported native identity and human credit', 'project_id=menu-import mode=project' in text and 'MERCURY human-only credit:' in text and 'MERCURY human-only credit:' in args[-1],text)
  for x,e in agent_env.items():
   p=run(b,app/'bin/mercury-workflow','ready',extra=e);check(x+' finishes orientation',p.returncode==0,p.stderr)
  check('preserved lead gets startup question',wait(lambda:(b/'codex/accepted').exists()))
  time.sleep(2)
  check('reviewer stays quiet after import',not (b/'claude-code/inputs').exists() and len((b/'codex/inputs').read_text().splitlines())==1)
  print(f'TRANSFER NETWORK PASS {passed} checks')
 finally:
  if ui and ui.poll() is None:ui.terminate();ui.wait(timeout=5)
  for proc in advertisers:
   if proc.poll() is None:proc.terminate()
   proc.communicate(timeout=5)
  subprocess.run([str(tools/'tmux'),'kill-server'],env=env(a),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
