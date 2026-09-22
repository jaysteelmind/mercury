# codex — 2026-09-22 — protocol_version: 1: smaller solid-letter project headline, compact body
"""Dashboard rendering on a private tmux server: identity, real handoff, sizes and terminal fallbacks."""
import hashlib, os, re, shlex, shutil, socket, subprocess, sys, tempfile, time, unicodedata
from pathlib import Path

src=Path(sys.argv[1]).resolve(); passed=0
def check(name,ok,detail=''):
 global passed
 assert ok,name+': '+str(detail)[-3500:]
 passed+=1; print('PASS '+name,flush=True)
def cells(s): return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in ('W','F') else 1 for c in s)
def weighted(text):
 # RGB/indexed colour components are data, not bold/faint SGR attributes.
 for sequence in re.findall(r'\x1b\[([0-9;]*)m',text):
  codes=[int(s or 0) for s in sequence.split(';')];i=0
  while i<len(codes):
   if codes[i] in (38,48) and i+1<len(codes) and codes[i+1] in (2,5):i+=5 if codes[i+1]==2 else 3
   else:
    if codes[i] in (1,2):return True
    i+=1
 return False
with tempfile.TemporaryDirectory(prefix='mercury-dashboard-') as temp:
 home=Path(temp); sock=home/'tmux'; repo=home/'sparkdev';repo.mkdir()
 env=dict(HOME=temp,PATH='/usr/bin:/bin',SHELL='/bin/bash',LANG='C.UTF-8',TERM='xterm-256color',COLORTERM='truecolor',MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_TELEMETRY_DISABLE='1',MERCURY_CLAUDE_BIN='/bin/true',MERCURY_CODEX_BIN='/bin/true')
 def run(*args,extra=None): return subprocess.run(args,env={**env,**(extra or {})},capture_output=True,text=True,timeout=15)
 def tx(*args):
  p=run('tmux','-S',str(sock),'-f','/dev/null',*args);assert p.returncode==0,p.stderr;return p.stdout
 def wait(test):
  end=time.monotonic()+8
  while time.monotonic()<end:
   if test():return True
   time.sleep(.1)
  return False
 def shot():return tx('capture-pane','-p','-t','%0')
 def frame(text):return [line for line in text.splitlines() if line.strip()]
 def together(text,*labels):return any(all(label in line for label in labels) for line in text.splitlines())
 try:
  p=run(str(src/'bin/mercury-init'),str(home/'.mercury'));assert p.returncode==0,p.stderr
  p=run(str(src/'bin/mercury'),'add-project','Sparkdev',str(repo));assert p.returncode==0,p.stderr
  collab=home/'.mercury/projects/sparkdev'; record=collab/'project.md';handoff=collab/'HANDOFF.md'
  handoff.write_text('protocol_version: 1\ntask_id: optimize\nfrom: codex\nto: claude-code\nstatus: needs-validation\ntask: Compare kernel scheduling approaches\n')
  files=[record,handoff]; before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
  command=shlex.join([str(src/'bin/mercury-panel'),str(collab),'sparkdev'])
  tx('new-session','-d','-s','dashboard','-x','94','-y','18',command)
  check('project-first headline with Mercury signature',wait(lambda:'Sparkdev' in shot() and 'powered by MERCURY' in shot()),shot())
  large=shot()
  spark_lines=('▄▀▀ █▀▄ ▄▀▄ █▀▄ █▄▀ █▀▄ ██▀ █ █',
               '▄▄▀ █▀  █▀█ █▀▄ █▀▄ █▄▀ █▄▄ ▀▄▀')
  check('project name restores the complete two-row solid-letter headline',all(line in large for line in spark_lines),large)
  check('project lettering is one row shorter with readable spacing',sum(bool(re.search(r'[▀▄█]',line)) for line in frame(large))==2 and all(cells(line)==31 for line in spark_lines),large)
  check('wide dashboard uses ten rows without section or padding rows',len(frame(large))==10 and not any('CURRENT WORK' in line or 'TEAM / HANDOFF' in line or re.fullmatch(r'│\s*│',line) for line in frame(large)),large)
  check('wide dashboard pairs stage with handoff',together(large,'NEXT Claude','HANDOFF','AWAITING PICKUP'),large)
  check('wide dashboard pairs check and review labels',together(large,'CHECKS NOT RECORDED','REVIEW PENDING'),large)
  check('wide dashboard pairs attention label with explanation',together(large,'◆ REVIEW PENDING','Claude owns the next action'),large)
  check('machine identity uses actual host',socket.gethostname() in large,large)
  check('repository remains visible',str(repo) in large,large)
  check('dashboard shows recorded task and review routing','Compare kernel scheduling approaches' in large and 'INDEPENDENT REVIEW' in large and 'Claude' in large,large)
  check('dashboard reads leave metadata unchanged',all(hashlib.sha256(p.read_bytes()).hexdigest()==before[str(p)] for p in files))
  color=tx('capture-pane','-e','-p','-t','%0')
  check('truecolor dashboard uses regular weight throughout',not weighted(color),color)
  check('review uses labelled amber indicator','38;2;240;189;101' in color and 'PENDING' in large,color)
  check('attention uses a highlighted background','48;2;41;34;24' in color,color)
  check('dark dashboard and burnt orange accents','48;2;11;17;26' in color and '38;2;204;85;0' in color,color)
  preview=os.environ.get('MERCURY_PANEL_PREVIEW_DIR')
  if preview:
   Path(preview).mkdir(parents=True,exist_ok=True);(Path(preview)/'dashboard-wide.txt').write_text(large);(Path(preview)/'dashboard-wide.ansi').write_text(color)
  tx('resize-window','-t','dashboard','-x','110','-y','26')
  check('tall pane does not stretch the dashboard box',wait(lambda:len(frame(shot()))==10 and cells(frame(shot())[0])==109),shot())
  tx('resize-window','-t','dashboard','-x','44','-y','14')
  check('narrow pane splits fields that do not fit',wait(lambda:'CHECKS NOT RECORDED' in shot() and 'REVIEW PENDING' in shot() and not together(shot(),'CHECKS','REVIEW')),shot())
  narrow=shot()
  check('narrow pane retains both complete agent health labels',all(together(narrow,a,'UNASSIGNED','NOT OBSERVED') for a in ('CODEX','CLAUDE')),narrow)
  check('narrow pane keeps handoff and fits terminal',all(s in narrow for s in ('HANDOFF','AWAITING PICKUP','powered by MERCURY')) and len(frame(narrow))<=14 and all(cells(s)<=44 for s in narrow.splitlines()),narrow)
  tx('resize-window','-t','dashboard','-x','94','-y','18')
  check('widening restores headline and clears rows below footer',wait(lambda:len(frame(shot()))==10 and all(line in shot() for line in spark_lines) and together(shot(),'CHECKS','REVIEW')),shot())
  tx('resize-window','-t','dashboard','-x','94','-y','10')
  check('ten-row pane fits enlarged identity and complete status',wait(lambda:len(frame(shot()))==10 and all(line in shot() for line in spark_lines) and all(label in shot() for label in ('CODEX','CLAUDE','HANDOFF','CHECKS','REVIEW','powered by MERCURY'))),shot())
  tx('resize-window','-t','dashboard','-x','94','-y','9')
  check('shorter pane clears large heading without sacrificing status',wait(lambda:len(frame(shot()))==8 and all(line not in shot() for line in spark_lines) and all(label in shot() for label in ('CODEX','CLAUDE','HANDOFF','CHECKS','REVIEW'))),shot())
  tx('resize-window','-t','dashboard','-x','94','-y','8')
  check('eight-row wide pane retains team, handoff and evidence',wait(lambda:all(x in shot() for x in ('CODEX','CLAUDE','HANDOFF','CHECKS','REVIEW','powered by MERCURY')) and len(frame(shot()))==8),shot())
  tx('resize-window','-t','dashboard','-x','40','-y','7')
  check('compact dashboard retains headline, signature and host',wait(lambda:'Sparkdev' in shot() and 'powered by MERCURY' in shot() and socket.gethostname() in shot()),shot())
  compact=shot(); check('compact dashboard stays within seven rows',len(compact.splitlines())==7 and all(cells(s)<=40 for s in compact.splitlines()),compact)
  check('compact pane prioritizes task and labelled attention',all(x in compact for x in ('TASK','NEXT','REVIEW')),compact)
  check('compact pane retains repository label','REPO' in compact,compact)
  if preview:
   (Path(preview)/'dashboard-compact.txt').write_text(compact);(Path(preview)/'dashboard-compact.ansi').write_text(tx('capture-pane','-e','-p','-t','%0'))
  tx('resize-window','-t','dashboard','-x','32','-y','6')
  check('six-row pane retains attention and footer without scrolling',wait(lambda:len(frame(shot()))<=6 and 'Sparkdev' in shot() and 'powered by MERCURY' in shot() and 'REVIEW PENDING' in shot()),shot())
  tx('resize-window','-t','dashboard','-x','80','-y','14')
  handoff.write_text('protocol_version: 1\ntask_id: optimize\nfrom: claude-code\nto: operator\nstatus: done\ntask: Kernel scheduling comparison complete\nverification: 38 checks passed; newer code needs verification\nnext: Verify changed code before accepting the recorded handoff\n')
  check('handoff refreshes without relaunch',wait(lambda:'Kernel scheduling comparison complete' in shot() and 'DONE' in shot() and 'Operator' in shot()),shot())
  check('reported evidence keeps its qualification and detail','CHECKS REPORTED' in shot() and '38 checks passed; newer code needs verification' in shot(),shot())
  check('long attention explanation gets a separate row',all(x in shot() for x in ('WORK REPORTED DONE','Verify changed code before accepting the recorded handoff')) and not together(shot(),'WORK REPORTED DONE','Verify changed code'),shot())
  handoff.unlink()
  check('missing handoff does not invent activity',wait(lambda:'No handoff recorded' in shot() and 'Kernel scheduling' not in shot()),shot())
  record.write_text(record.read_text().replace('project_name: Sparkdev','project_name: Atlas'))
  atlas_lines=('▄▀▄ ▀█▀ █   ▄▀▄ ▄▀▀','█▀█  █  █▄▄ █▀█ ▄▄▀')
  check('record rename refreshes the large project headline',wait(lambda:'Atlas' in shot() and all(line in shot() for line in atlas_lines) and not any(line in shot() for line in spark_lines)),shot())
  long_name='WideProjectNameThatDoesNotFitTheBanner'
  record.write_text(record.read_text().replace('project_name: Atlas','project_name: '+long_name))
  check('long name stays literal without partial or stale large letters',wait(lambda:long_name in shot() and not any(line in shot() for line in atlas_lines) and len(frame(shot()))==8),shot())
  record.write_text(record.read_text().replace('project_name: '+long_name,'project_name: 東京 $(touch NEVER)'))
  check('Unicode and shell-like names render as literal headline',wait(lambda:'東京 $(touch NEVER)' in shot()),shot())
  check('unsupported names clear the large heading',len(frame(shot()))==8 and not any(line in shot() for line in atlas_lines),shot())
  check('project data is not executed',not (home/'NEVER').exists() and not (src/'NEVER').exists())
  p=run(str(src/'bin/mercury-panel'),str(collab),'sparkdev',extra={'NO_COLOR':'1'})
  check('noninteractive output is plain and identifies host',p.returncode==0 and 'powered by MERCURY' in p.stdout and socket.gethostname() in p.stdout and '\x1b' not in p.stdout,p.stdout)
  record.write_text(record.read_text().replace('project_name: 東京 $(touch NEVER)','project_name: Sparkdev'))
  check('supported name restores large heading',wait(lambda:all(line in shot() for line in spark_lines)),shot())
  # Cover actual fallback output; clearing TMUX selects the basic ANSI palette.
  for mode,prefix,marker in (
   ('256-color','env COLORTERM= TERM=xterm-256color ','38;5;166'),
   ('basic-color','env -u TMUX COLORTERM= TERM=xterm ','\x1b[33m')):
   tx('respawn-pane','-k','-t','%0',prefix+command)
   check(mode+' dashboard renders its palette',wait(lambda:marker in tx('capture-pane','-e','-p','-t','%0') and all(line in shot() for line in spark_lines)),shot())
   check(mode+' dashboard uses regular weight throughout',not weighted(tx('capture-pane','-e','-p','-t','%0')))
  # Test NO_COLOR and the ASCII fallback on the actual terminal, not merely redirected output.
  tx('respawn-pane','-k','-t','%0','env NO_COLOR=1 '+command)
  check('NO_COLOR terminal preserves large identity and text',wait(lambda:'powered by MERCURY' in shot() and all(line in shot() for line in spark_lines)))
  color=tx('capture-pane','-e','-p','-t','%0');check('NO_COLOR disables styling','\x1b[' not in color,color)
  tx('respawn-pane','-k','-t','%0','env LANG=C LC_ALL=C '+command)
  check('ASCII terminal uses legible fallback',wait(lambda:'powered by MERCURY' in shot() and '+' in shot() and '╭' not in shot() and not any(line in shot() for line in spark_lines)),shot())
  tx('resize-window','-t','dashboard','-x','24','-y','5')
  check('very small terminal remains bounded',wait(lambda:len(shot().splitlines())==5 and all(cells(s)<=24 for s in shot().splitlines())),shot())
  check('panel never rewrites project metadata',record.read_text().count('project_name:')==1 and not handoff.exists())
  # A stalled collector leaves the UI responsive and cannot advertise old green health as fresh.
  app=home/'stalled-app';(app/'bin').mkdir(parents=True);(app/'packaging').mkdir()
  shutil.copy2(src/'bin/mercury-panel',app/'bin/mercury-panel')
  snapshot={'protocol_version':1,'project_id':'sparkdev','name':'Sparkdev','repo':str(repo),'task':'Collecting diagnostics','stage':'WORK IN PROGRESS','next':'Codex','coordinator':{'label':'RUNNING','tone':'green'},'agents':{},'roles':{},'checks':{'label':'NOT RECORDED','tone':'muted'},'review':{'label':'PENDING','tone':'amber'},'attention':{'label':'NO ACTION REQUESTED','tone':'muted','detail':''},'git':{'label':'NO GIT','tone':'muted','branch':''}}
  import json
  payload=json.dumps(snapshot)
  (app/'packaging/panel-state.pl').write_text("$|=1; print q{"+payload+"}.chr(10); sleep 600;\n")
  stalled=shlex.join([str(app/'bin/mercury-panel'),str(collab),'sparkdev'])
  tx('resize-window','-t','dashboard','-x','80','-y','14')
  tx('respawn-pane','-k','-t','%0',stalled)
  check('collector starts with a labelled process observation',wait(lambda:'COORDINATOR RUNNING' in shot()),shot())
  deadline=time.monotonic()+14
  while time.monotonic()<deadline and 'STATUS STALE' not in shot():time.sleep(.2)
  check('stalled collector becomes visibly stale','STATUS STALE' in shot(),shot())
  color=tx('capture-pane','-e','-p','-t','%0')
  check('stale observations lose green healthy styling','38;2;109;204;151' not in color,color)
  tx('resize-window','-t','dashboard','-x','40','-y','7')
  check('collector stall does not block resize',wait(lambda:len(shot().splitlines())==7 and 'STATUS STALE' in shot()),shot())

 finally:
  run('tmux','-S',str(sock),'kill-server')
print(f'{passed} passed, 0 failed')
