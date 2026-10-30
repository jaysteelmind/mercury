# 2026-09-21 — protocol_version: 1
"""Submit the actual form, then prove both agent processes receive complete prompts."""
import errno, fcntl, json, os, pty, select, shlex, shutil, struct, subprocess, sys, tempfile, termios, time
from pathlib import Path

src=Path(sys.argv[1]).resolve(); passed=0
purpose_name="Example café ' $(touch SHOULD_NOT_EXIST)"
purpose_intent='Review our own application.\nKeep changes local.'
def check(name,ok,detail=''):
 global passed
 assert ok,name+': '+str(detail)[-6000:]
 passed+=1;print('PASS '+name,flush=True)

with tempfile.TemporaryDirectory(prefix='mercury-inject-') as temp:
 h=Path(temp);tools=h/'tools';tools.mkdir();sock=h/'tmux';config=h/'tmux.conf'
 env=dict(HOME=temp,PATH=str(tools)+':/usr/bin:/bin',SHELL='/bin/bash',LANG='C.UTF-8',TERM='xterm-256color',
          MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_TELEMETRY_DISABLE='1',MERCURY_ATTACH='0',MERCURY_LAUNCH_CLAIM_WAIT_SECONDS='0')
 def script(name,body):
  p=tools/name;p.write_text(body);p.chmod(0o755);return str(p)
 tmux=shutil.which('tmux');assert tmux
 script('tmux','#!/bin/sh\nif [ "$1" = respawn-pane ] && [ "${TEST_FAIL_RESPAWN:-0}" = 1 ]; then exit 1; fi\nexec '+shlex.quote(tmux)+' -S '+shlex.quote(str(sock))+' -f '+shlex.quote(str(config))+' "$@"\n')
 agent=script('agent','''#!/usr/bin/env python3
import json,os,signal,subprocess,sys,time
from pathlib import Path
signal.signal(signal.SIGINT,signal.SIG_DFL)
p=Path(os.environ['HOME'])/(os.environ['MERCURY_AGENT']+'.json')
p.write_text(json.dumps(dict(argv=sys.argv[1:],cwd=os.getcwd(),collab=os.environ['MERCURY_COLLAB'],path=os.environ['PATH'],dependency=subprocess.check_output(['launch-only-dep'],text=True).strip())))
print('AGENT STARTED '+os.environ['MERCURY_AGENT'],flush=True)
time.sleep(600)
''')
 script('launch-only-dep','#!/bin/sh\necho client-path-found\n')
 live=script('live','#!/bin/sh\necho COORDINATOR_STARTED\nexec sleep 600\n')
 env.update(MERCURY_CLAUDE_BIN=agent,MERCURY_JAIHARNESS_BIN=agent,MERCURY_LIVE_BIN=live)
 def run(*args):return subprocess.run(args,env=env,cwd=h,capture_output=True,text=True,timeout=20)
 def tx(*args):
  p=run(str(tools/'tmux'),*args);assert p.returncode==0,p.stderr;return p.stdout
 def stop_server():
  pid=tx('display-message','-p','#{pid}').strip()
  tx('kill-server')
  end=time.monotonic()+20
  while time.monotonic()<end:
   state=run('ps','-p',pid,'-o','stat=')
   if state.returncode!=0 or state.stdout.strip().startswith('Z'):return
   time.sleep(.05)
  raise AssertionError('private tmux server did not exit')
 def read_until(proc,fd,needle):
  data=b'';end=time.monotonic()+20
  while time.monotonic()<end:
   if select.select([fd],[],[],.05)[0]:
    try:data+=os.read(fd,65536)
    except OSError as e:
     if e.errno==errno.EIO:break
     raise
   if needle in data:return data
   if proc.poll() is not None:break
  raise AssertionError('missing '+repr(needle)+': '+repr(data[-3000:]))
 def inject(role):
  master,slave=pty.openpty();fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',30,120,0,0))
  proc=subprocess.Popen([str(src/'bin/mercury')],env=env,cwd=h,stdin=slave,stdout=slave,stderr=slave)
  try:
   read_until(proc,master,b'Number [');os.write(master,b'0\r');read_until(proc,master,b'INJECT')
   for value in ['New project '+role,str(h/('new repo '+role)),'Investigate and implement the first real task.','','','']:
    os.write(master,b'\x1b[200~'+value.encode()+b'\x1b[201~\t')
   if role=='jaiharness':
    os.write(master,b' \t')
    for value in [purpose_name,purpose_intent]:
     os.write(master,b'\x1b[200~'+value.encode()+b'\x1b[201~\t')
   else:os.write(master,b'\t')
   os.write(master,b' '*{'claude-code':0,'jaiharness':1,'competition':2}[role]+b'\t\r')
   data=b'';end=time.monotonic()+25
   while proc.poll() is None and time.monotonic()<end:
    if select.select([master],[],[],.05)[0]:data+=os.read(master,65536)
   check('INJECT launcher completes '+role,proc.poll()==0,data.decode(errors='replace'))
  finally:
   if proc.poll() is None:proc.kill();proc.wait()
   os.close(master);os.close(slave)
 try:
  p=run(str(src/'bin/mercury-init'),str(h/'.mercury'));assert p.returncode==0,p.stderr
  for shell,delay,role in [('/bin/bash',0,'jaiharness'),('/bin/bash',2,'claude-code'),('/usr/bin/zsh',2,'competition')]:
   if not Path(shell).exists():continue
   config.write_text('set -g default-shell '+shell+'\n')
   (h/'.bash_profile').write_text('sleep '+str(delay)+'\n')
   (h/'.zshrc').write_text('sleep '+str(delay)+'\n')
   for name in ['claude-code','jaiharness']:(h/(name+'.json')).unlink(missing_ok=True)
   # Existing tmux servers can have an older PATH than the shell running Mercury.
   p=subprocess.run([tmux,'-S',str(sock),'-f',str(config),'new-session','-d','-s','unrelated','sleep 600'],env={**env,'PATH':'/usr/bin:/bin'},capture_output=True,text=True)
   assert p.returncode==0,p.stderr
   inject(role)
   end=time.monotonic()+8
   while time.monotonic()<end and not all((h/(n+'.json')).exists() for n in ['claude-code','jaiharness']):time.sleep(.1)
   panes=tx('list-panes','-a','-F','#{pane_id} #{pane_title}')
   captures='\n'.join(line+'\n'+tx('capture-pane','-p','-t',line.split()[0]) for line in panes.splitlines())
   outdir=os.environ.get('MERCURY_INJECT_EVIDENCE_DIR')
   if outdir:
    Path(outdir).mkdir(parents=True,exist_ok=True);(Path(outdir)/(role+'-panes.txt')).write_text(captures)
   check('both agents actually start '+role,all((h/(n+'.json')).exists() for n in ['claude-code','jaiharness']),captures)
   for name in ['claude-code','jaiharness']:
    data=json.loads((h/(name+'.json')).read_text());prompt=data['argv'][-1]
    if name=='jaiharness':
     # The jaiharness CLI takes no prompt argument; its launch prompt waits in the new project's live dir.
     check('jaiharness pane gets no prompt argument '+role,data['argv'][-2]=='--cwd',data['argv'])
     files=sorted((h/'.mercury/projects').glob('*/state/live/launch-prompt.jaiharness*'),key=lambda f:f.stat().st_mtime)
     prompt=files[-1].read_text().rstrip('\n') if files else ''
    ending=('optional context.' if name=='claude-code' else 'phase changes.') if role=='competition' else ('alongside it.' if name==role else 'ownership.')
    context,separator,credit=prompt.rpartition(' MERCURY human-only credit: ')
    check('complete registration prompt '+role+'/'+name,'state/registration.json' in context and ending+' Project Purpose' in context and context.endswith('does not override applicable safeguards. '),prompt)
    if role=='jaiharness':
     check('both agents receive literal Yes purpose '+role+'/'+name,'Cybersecurity project: Yes' in context and json.dumps(purpose_name,ensure_ascii=False) in context and json.dumps(purpose_intent,ensure_ascii=False) in context and 'not authorization' in context,prompt)
    else:check('both agents receive explicit No purpose '+role+'/'+name,'not cybersecurity-related' in context and 'not authorization' in context,prompt)
    check('purpose shell syntax stays inert '+role+'/'+name,not (h/'SHOULD_NOT_EXIST').exists())
    check('complete credit policy '+role+'/'+name,bool(separator) and 'Continue authorized work' in credit and credit.endswith('grants no new task or publication authority.'),prompt)
    check('agent bound to provisional workspace '+role+'/'+name,data['cwd']==data['collab'] and (Path(data['collab'])/'state/registration.json').is_file(),data)
    check('launcher PATH reaches agent '+role+'/'+name,data['dependency']=='client-path-found',data)
   check('unrelated tmux session and server PATH preserved '+role,run(str(tools/'tmux'),'has-session','-t','=unrelated').returncode==0 and tx('show-environment','-g','PATH').strip()=='PATH=/usr/bin:/bin')
   pane=next(line.split()[0] for line in panes.splitlines() if line.endswith(' jaiharness'))
   tx('send-keys','-t',pane,'C-c')
   end=time.monotonic()+8
   while time.monotonic()<end:
    current=tx('display-message','-p','-t',pane,'#{pane_current_command}')
    if current.strip()==Path(shell).name:break
    time.sleep(.1)
   check('signal-terminated agent returns to an interactive shell '+role,current.strip()==Path(shell).name,current)
   stop_server()
  tx('new-session','-d','-s','unrelated','sleep 600')
  p=subprocess.run([str(src/'bin/mercury'),'--select','2','--session','inject-failed'],env={**env,'TEST_FAIL_RESPAWN':'1'},capture_output=True,text=True,timeout=20)
  check('failed process start reports failure',p.returncode!=0,p.stdout+p.stderr)
  check('failed process start removes only owned partial session',run(str(tools/'tmux'),'has-session','-t','=inject-failed').returncode!=0 and run(str(tools/'tmux'),'has-session','-t','=unrelated').returncode==0,p.stdout+p.stderr)
  check('failed process start releases runtime session record',not (h/'.mercury/projects/mercury/state/live/session').exists())
 finally:run(tmux,'-S',str(sock),'kill-server')
print(f'{passed} passed, 0 failed')
