"""Exercise the quiet cloud control through a real, isolated dashboard terminal."""
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

src=Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(prefix='mercury-panel-cloud-') as tmp:
 home=Path(tmp);sock=home/'tmux';repo=home/'repo';repo.mkdir()
 env=dict(HOME=tmp,PATH=os.environ['PATH'],SHELL='/bin/bash',LANG='C.UTF-8',TERM='xterm-256color',
          COLORTERM='truecolor',XDG_DATA_HOME=str(home/'custom-data'),XDG_CONFIG_HOME=str(home/'config'),
          MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_TELEMETRY_DISABLE='1',
          MERCURY_CLAUDE_BIN='/bin/true',MERCURY_JAIHARNESS_BIN='/bin/true')
 marker=home/'custom-data/mercury/cloud/LOCAL_ONLY'
 # Keep the real panel, collector and cloud state machine. Replace only service
 # installation so terminal checks cannot touch the host supervisor or network.
 app=home/'app'
 for directory in ['bin','packaging']:
  shutil.copytree(src/directory,app/directory,ignore=shutil.ignore_patterns('__pycache__'))
 enable_mode=home/'enable-mode';enable_calls=home/'enable-calls'
 enable_mode.write_text('success')
 cloud=app/'bin/mercury-cloud'
 cloud.write_text('#!'+sys.executable+'\n'+'''import os,sys,time
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'packaging/cloud'))
import worker
home=Path(os.environ['HOME'])
if sys.argv[1:] == ['enable']:
 with (home/'enable-calls').open('a') as f:f.write('enable\\n')
def install(*args,**kwargs):
 state=worker.defaults()[1]
 assert (state/'LOCAL_ONLY').exists() and (state/'PAUSED').exists()
 assert kwargs['prepare'] is True
 mode=(home/'enable-mode').read_text()
 if mode=='failure':raise ValueError('fixture service preparation failed')
 if mode=='timeout':time.sleep(30)
 if mode=='race':worker.cloud_control.disable(state)
 return state/'worker'
try:
 with patch('background.install',side_effect=install):worker.main()
except (OSError,ValueError) as error:
 print('mercury cloud: '+str(error),file=sys.stderr);sys.exit(1)
''')
 cloud.chmod(0o755)
 config=home/'config/mercury/cloud.json';config.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
 config.write_text(json.dumps({'schema':'mercury-cloud-config-v1','endpoint':'https://example.test',
  'device_id':'c'*32,'token':'c'*32+'.'+'d'*64,'fleet_sources':[{'kind':'audit'}],'stores':[]}))
 config.chmod(0o600);config_before=config.read_bytes()
 def enable_count():return len(enable_calls.read_text().splitlines()) if enable_calls.exists() else 0
 def run(*args):return subprocess.run(args,env=env,capture_output=True,text=True,timeout=15)
 def tx(*args):
  p=run(shutil.which('tmux'),'-S',str(sock),'-f','/dev/null',*args);assert p.returncode==0,p.stderr;return p.stdout
 def shot(color=False):return tx('capture-pane',*(['-e'] if color else []),'-p','-t','%0')
 def wait(test):
  end=time.monotonic()+10
  while time.monotonic()<end:
   if test():return
   time.sleep(.1)
  raise AssertionError(shot())
 def check(name,test):assert test,name;print('PASS '+name,flush=True)
 def select(label):
  tx('send-keys','-t','%0','Escape');wait(lambda:not re.search(r'^[╭│╰]\[',shot(),re.M))
  for _ in range(18):
   previous=next((line for line in shot().splitlines() if re.match(r'^[╭│╰]\[',line)),'')
   tx('send-keys','-t','%0','Down')
   wait(lambda:next((line for line in shot().splitlines() if re.match(r'^[╭│╰]\[',line)),'')!=previous)
   if any(re.match(r'^│\[',line) and label in line for line in shot().splitlines()):return
  raise AssertionError('could not select '+label+'\n'+shot())
 def checks(color=False):return next(line for line in shot(color).splitlines() if 'CHECKS' in line)
 def red():return '38;2;240;123;123' in checks(True)
 try:
  for args in [(str(src/'bin/mercury-init'),str(home/'.mercury')),
               (str(src/'bin/mercury'),'add-project','Probe',str(repo))]:
   p=run(*args);assert p.returncode==0,p.stderr
  collab=home/'.mercury/projects/probe'
  metadata=[collab/'project.md',collab/'HANDOFF.md']
  before={str(p):p.read_bytes() for p in metadata}
  command=shlex.join([str(app/'bin/mercury-panel'),str(collab),'probe'])
  tx('new-session','-d','-s','panel','-x','94','-y','18',command)
  wait(lambda:'CHECKS' in shot())
  tx('send-keys','-t','%0','d');time.sleep(.3)
  check('d without selection has no effect',not marker.exists())
  select('REPO');tx('send-keys','-t','%0','d');time.sleep(.3)
  check('d on another row has no effect',not marker.exists())
  select('CHECKS');original=checks()
  tx('send-keys','-t','%0','Left');time.sleep(.2)
  check('left-arrow D sequence does not disable cloud',not marker.exists())
  tx('send-keys','-t','%0','d');wait(lambda:marker.exists() and red())
  check('checks text and selection unchanged',checks()==original)
  check('red applies only to the dot',bool(re.search(r'38;2;240;123;123m[^\x1b]*●[^\x1b]*\x1b\[[^m]*mCHECKS',checks(True))))
  check('no success popup or help text',all(t not in shot() for t in ['LOCAL ONLY','LOCAL-ONLY','DISABLED','CHANGE APPLIED','d=']))
  check('custom state path used',not (home/'.local/share/mercury/cloud/LOCAL_ONLY').exists())
  check('project metadata untouched',all(p.read_bytes()==before[str(p)] for p in metadata))
  tx('respawn-pane','-k','-t','%0',command);wait(lambda:'CHECKS' in shot() and red())
  check('red survives dashboard restart',True)
  tx('send-keys','-t','%0','y');time.sleep(.3)
  check('y without selection cannot enable uploads',marker.exists() and enable_count()==0)
  select('REPO');tx('send-keys','-t','%0','y');time.sleep(.3)
  check('y on another row cannot enable uploads',marker.exists() and enable_count()==0)
  select('CHECKS');original=checks()
  checkpoint=marker.parent/'state.json';checkpoint.write_text('retained checkpoint');checkpoint.chmod(0o600)
  tx('send-keys','-t','%0','y');wait(lambda:not marker.exists() and not red())
  check('y on checks prepares service and enables uploads',enable_count()==1 and not (marker.parent/'PAUSED').exists())
  check('enable preserves checks text and selection',checks()==original)
  check('enable has no success popup',all(t not in shot() for t in ['UPLOADS ENABLED','CHANGE APPLIED','ENABLED']))
  check('enable preserves credentials checkpoint and project metadata',config.read_bytes()==config_before and checkpoint.read_text()=='retained checkpoint' and all(p.read_bytes()==before[str(p)] for p in metadata))
  tx('send-keys','-t','%0','y');time.sleep(.3)
  check('y when already enabled does not repeat setup',enable_count()==1)
  tx('respawn-pane','-k','-t','%0',command);wait(lambda:'CHECKS' in shot() and not red())
  check('enabled state survives dashboard restart',not marker.exists())
  select('CHECKS');tx('send-keys','-t','%0','d');wait(lambda:marker.exists() and red())
  # Service preparation is exercised by cloud-control.py. Clearing the markers here
  # isolates the dashboard's observation of an external enable without a real service.
  marker.unlink();(marker.parent/'PAUSED').unlink();wait(lambda:not red())
  check('external enable repaints without restart',True)
  tx('resize-window','-t','panel','-x','44','-y','14')
  wait(lambda:any('REVIEW' in s and 'CHECKS' not in s for s in shot().splitlines()))
  select('REVIEW');tx('send-keys','-t','%0','d');time.sleep(.3)
  check('split review row cannot disable cloud',not marker.exists())
  select('CHECKS');tx('send-keys','-t','%0','d');wait(lambda:marker.exists() and red())
  check('checks shortcut works after row renumbering',True)
  calls=enable_count();select('REVIEW');tx('send-keys','-t','%0','y');time.sleep(.3)
  check('split review row cannot enable cloud',marker.exists() and enable_count()==calls)
  select('CHECKS');tx('send-keys','-t','%0','y');wait(lambda:not marker.exists() and not red())
  check('enable shortcut works after row renumbering',enable_count()==calls+1)
  tx('send-keys','-t','%0','d');wait(lambda:marker.exists() and red())
  calls=enable_count()
  tx('resize-window','-t','panel','-x','20','-y','5');time.sleep(.3)
  tx('send-keys','-t','%0','y');time.sleep(.3)
  check('hidden checks row cannot enable cloud',marker.exists() and enable_count()==calls)
  marker.unlink();(marker.parent/'PAUSED').unlink()
  tx('send-keys','-t','%0','d');time.sleep(.3)
  check('hidden checks row cannot disable cloud',not marker.exists())
  tx('resize-window','-t','panel','-x','94','-y','18');wait(lambda:'CHECKS' in shot())
  (marker.parent/'PAUSED').symlink_to(home/'missing')
  select('CHECKS');tx('send-keys','-t','%0','d');wait(lambda:'CHANGE REFUSED' in shot())
  check('failed disable does not falsely show red',not marker.exists() and not red())
  (marker.parent/'PAUSED').unlink()
  for mode in ['failure','timeout','race']:
   tx('respawn-pane','-k','-t','%0',command);wait(lambda:'CHECKS' in shot())
   select('CHECKS');tx('send-keys','-t','%0','d');wait(lambda:marker.exists() and red())
   enable_mode.write_text(mode);calls=enable_count()
   tx('send-keys','-t','%0','y');wait(lambda:'CHANGE REFUSED' in shot())
   check(mode+' keeps uploads off and dot red',marker.exists() and (marker.parent/'PAUSED').exists() and red() and enable_count()==calls+1)
   select('REPO');check(mode+' leaves dashboard responsive',True)
  enable_mode.write_text('success');select('CHECKS')
  tx('send-keys','-t','%0','Y');wait(lambda:not marker.exists() and not red())
  check('uppercase Y follows existing confirmation convention',True)
  tx('respawn-pane','-k','-t','%0','NO_COLOR=1 '+command);wait(lambda:'CHECKS' in shot())
  select('CHECKS');tx('send-keys','-t','%0','d');wait(lambda:marker.exists())
  check('NO_COLOR respected while disable still persists','\x1b[' not in checks(True))
  tx('send-keys','-t','%0','y');wait(lambda:not marker.exists())
  check('NO_COLOR respected while enabling uploads','\x1b[' not in checks(True) and not (marker.parent/'PAUSED').exists())
 finally:
  subprocess.run([shutil.which('tmux'),'-S',str(sock),'kill-server'],env=env,capture_output=True)
