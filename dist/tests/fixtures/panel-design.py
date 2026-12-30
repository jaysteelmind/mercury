# 2026-09-23 — protocol_version: 1: numbered physical lines and selection contrast
# 2026-09-22 — protocol_version: 1: original small project name, compact body
"""Dashboard rendering on a private tmux server: identity, real handoff, sizes and terminal fallbacks."""
import hashlib, json, os, re, shlex, shutil, socket, subprocess, sys, tempfile, time, unicodedata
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
 def footer(text):return (frame(text) or [''])[-1]
 def numbered(text):return [int(m[1]) for line in frame(text) if (m:=re.match(r'^[╭│╰+|][ \[]*(\d+)[ \]]+',line))]
 def selected(text):return [int(m[1]) for line in frame(text) if (m:=re.match(r'^[╭│╰+|]\[ *(\d+)\]',line))]
 def together(text,*labels):return any(all(label in line for label in labels) for line in text.splitlines())
 try:
  p=run(str(src/'bin/mercury-init'),str(home/'.mercury'));assert p.returncode==0,p.stderr
  p=run(str(src/'bin/mercury'),'add-project','Sparkdev',str(repo));assert p.returncode==0,p.stderr
  collab=home/'.mercury/projects/sparkdev'; record=collab/'project.md';handoff=collab/'HANDOFF.md'
  handoff.write_text('protocol_version: 1\ntask_id: optimize\nfrom: codex\nto: claude-code\nstatus: needs-validation\ntask: Compare kernel scheduling approaches\n')
  files=[record,handoff]; before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
  live=collab/'state/live';live.mkdir(parents=True,exist_ok=True)
  launch='l-20261122T000000Z-1'
  command=shlex.join([str(src/'bin/mercury-panel'),str(collab),'sparkdev','dashboard','%1','%2',str(live),launch])
  tx('new-session','-d','-s','dashboard','-x','94','-y','18',command)
  check('project-first headline with Mercury signature',wait(lambda:'Sparkdev' in shot() and 'powered by MERCURY' in shot()),shot())
  check('skills shortcut visible',wait(lambda:'Skills' in shot()),shot())
  tx('send-keys','-t','%0','s')
  check('skills manager opens',wait(lambda:'Project skills' in shot() and 'Global skills' in shot()),shot())
  tx('send-keys','-t','%0','q','Enter')
  check('skills manager returns',wait(lambda:'powered by MERCURY' in shot()),shot())
  large=shot()
  check('project name appears only in the small header',large.count('Sparkdev')==1 and frame(large)[0].startswith('╭  1  Sparkdev · ') and frame(large)[1].startswith('│  2  REPO '),large)
  check('dashboard has no enlarged lettering',not re.search(r'[▀-▟]',large),large)
  check('wide dashboard uses eight rows without section or padding rows',len(frame(large))==8 and not any('CURRENT WORK' in line or 'TEAM / HANDOFF' in line or re.fullmatch(r'│\s*│',line) for line in frame(large)),large)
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
  check('all visible lines carry consecutive numbers including both frame edges',numbered(large)==list(range(1,len(frame(large))+1)),large)
  tx('send-keys','-t','%0','Down')
  check('Down highlights only number one on the top line',wait(lambda:selected(shot())==[1]),shot())
  color=tx('capture-pane','-e','-p','-t','%0')
  check('selected number has a stronger background than its softly highlighted line','48;2;77;214;208' in color.splitlines()[0] and '48;2;24;38;56' in color.splitlines()[0],color)
  check('selected line keeps regular font weight',not weighted(color),color)
  preview=os.environ.get('MERCURY_PANEL_PREVIEW_DIR')
  if preview:
   Path(preview).mkdir(parents=True,exist_ok=True)
   (Path(preview)/'dashboard-selected.txt').write_text(shot())
   (Path(preview)/'dashboard-selected.ansi').write_text(color)

  tx('send-keys','-t','%0','Down')
  check('Down moves the number and line highlight to line two',wait(lambda:selected(shot())==[2]),shot())
  color=tx('capture-pane','-e','-p','-t','%0')
  check('previous line loses both selection backgrounds',all(code not in color.splitlines()[0] for code in ['48;2;77;214;208','48;2;24;38;56']),color)
  tx('send-keys','-t','%0','Escape');assert wait(lambda:not selected(shot()))
  if preview:
   (Path(preview)/'dashboard-wide.txt').write_text(shot());(Path(preview)/'dashboard-wide.ansi').write_text(tx('capture-pane','-e','-p','-t','%0'))
  tx('resize-window','-t','dashboard','-x','110','-y','26')
  check('tall pane does not stretch the dashboard box',wait(lambda:len(frame(shot()))==8 and cells(frame(shot())[0])==109),shot())
  tx('resize-window','-t','dashboard','-x','44','-y','14')
  check('narrow pane splits fields that do not fit',wait(lambda:'CHECKS NOT RECORDED' in shot() and 'REVIEW PENDING' in shot() and not together(shot(),'CHECKS','REVIEW')),shot())
  narrow=shot()
  check('narrow pane retains both complete agent health labels',all(together(narrow,a,'UNASSIGNED','NOT OBSERVED') for a in ('CODEX','CLAUDE')),narrow)
  check('narrow pane keeps handoff and fits terminal',all(s in narrow for s in ('HANDOFF','AWAITING PICKUP','powered by MERCURY')) and len(frame(narrow))<=14 and all(cells(s)<=44 for s in narrow.splitlines()),narrow)
  tx('send-keys','-t','%0','Up','Up')
  check('batched Up keys use the visible numbered layout after hints change',wait(lambda:selected(shot())==[len(frame(shot()))-1]),shot())
  tx('send-keys','-t','%0','Escape');assert wait(lambda:not selected(shot()))
  check('narrow split fields have distinct consecutive line numbers',numbered(narrow)==list(range(1,len(frame(narrow))+1)),narrow)
  tx('send-keys','-t','%0','Down');assert wait(lambda:selected(shot())==[1])
  count=len(frame(shot()))
  for number in range(2,count+1):
   tx('send-keys','-t','%0','Down')
   check('narrow navigation highlights exactly physical line '+str(number),wait(lambda:selected(shot())==[number]),shot())
  tx('send-keys','-t','%0','Down')
  check('numbered last line wraps to first line',wait(lambda:selected(shot())==[1]),shot())
  tx('send-keys','-t','%0','Escape');assert wait(lambda:not selected(shot()))
  tx('resize-window','-t','dashboard','-x','94','-y','18')
  check('widening keeps the small header and clears rows below footer',wait(lambda:len(frame(shot()))==8 and frame(shot())[1].startswith('│  2  REPO ') and together(shot(),'CHECKS','REVIEW')),shot())
  tx('resize-window','-t','dashboard','-x','94','-y','10')
  check('ten-row pane keeps small identity and complete status',wait(lambda:len(frame(shot()))==8 and 'Sparkdev' in shot() and all(label in shot() for label in ('CODEX','CLAUDE','HANDOFF','CHECKS','REVIEW','powered by MERCURY'))),shot())
  tx('resize-window','-t','dashboard','-x','94','-y','9')
  check('shorter pane retains complete status',wait(lambda:len(frame(shot()))==8 and all(label in shot() for label in ('CODEX','CLAUDE','HANDOFF','CHECKS','REVIEW'))),shot())
  tx('resize-window','-t','dashboard','-x','94','-y','8')
  check('eight-row wide pane retains team, handoff and evidence',wait(lambda:all(x in shot() for x in ('CODEX','CLAUDE','HANDOFF','CHECKS','REVIEW','powered by MERCURY')) and len(frame(shot()))==8),shot())
  indicator=live/'last-input.json'
  def input_marker(agent,kind):
   indicator.write_text(json.dumps(dict(protocol_version=1,collab=str(collab),session='dashboard',launch_id=launch,agent=agent,kind=kind,at=time.time())))
  input_marker('codex','Prompt')
  check('Prompt suffix follows Codex health without growing eight-line menu',wait(lambda:re.search(r'CODEX .*?NOT OBSERVED Prompt',shot()) and shot().count('Prompt')==1 and len(frame(shot()))==8),shot())
  input_marker('claude-code','Handoff')
  check('Handoff moves to Claude and clears previous Prompt',wait(lambda:re.search(r'CLAUDE .*?NOT OBSERVED Handoff',shot()) and 'Prompt' not in shot() and shot().count('Handoff')==1 and len(frame(shot()))==8),shot())
  check('input label retains regular weight',not weighted(tx('capture-pane','-e','-p','-t','%0')))
  if preview:(Path(preview)/'dashboard-handoff.txt').write_text(shot())
  indicator.unlink()
  check('removing indicator clears stale labels without restarting',wait(lambda:'Handoff' not in shot() and 'Prompt' not in shot()),shot())
  tx('resize-window','-t','dashboard','-x','80','-y','8')
  check('eighty-column baseline retains both agents',wait(lambda:all(x in shot() for x in ('CODEX','CLAUDE'))),shot())
  for agent,kind in [('codex','Prompt'),('claude-code','Handoff')]:
   input_marker(agent,kind)
   # Allow the bounded collector to publish a fresh snapshot, even when its
   # process probes take longer than one polling interval.
   time.sleep(4)
   check('optional '+kind+' cannot displace agent status at eighty columns',all(x in shot() for x in ('CODEX','CLAUDE')) and len(frame(shot()))==8 and all(cells(s)<=80 for s in shot().splitlines()),shot())
  indicator.unlink()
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
  check('record rename refreshes the small project header',wait(lambda:frame(shot())[0].startswith('╭  1  Atlas · ') and 'Sparkdev' not in shot() and len(frame(shot()))==8),shot())
  long_name='WideProjectNameThatDoesNotFitTheBanner'
  record.write_text(record.read_text().replace('project_name: Atlas','project_name: '+long_name))
  check('long name stays literal in the small header',wait(lambda:long_name in frame(shot())[0] and 'Atlas' not in shot() and len(frame(shot()))==8),shot())
  record.write_text(record.read_text().replace('project_name: '+long_name,'project_name: 東京 $(touch NEVER)'))
  check('Unicode and shell-like names render as literal headline',wait(lambda:'東京 $(touch NEVER)' in shot()),shot())
  check('Unicode name keeps the compact frame',len(frame(shot()))==8 and not re.search(r'[▀-▟]',shot()),shot())
  check('project data is not executed',not (home/'NEVER').exists() and not (src/'NEVER').exists())
  p=run(str(src/'bin/mercury-panel'),str(collab),'sparkdev',extra={'NO_COLOR':'1'})
  check('noninteractive output is plain and identifies host',p.returncode==0 and 'powered by MERCURY' in p.stdout and socket.gethostname() in p.stdout and '\x1b' not in p.stdout,p.stdout)
  record.write_text(record.read_text().replace('project_name: 東京 $(touch NEVER)','project_name: Sparkdev'))
  check('ordinary name returns without an enlarged heading',wait(lambda:frame(shot())[0].startswith('╭  1  Sparkdev · ') and len(frame(shot()))==8),shot())
  # Cover actual fallback output; clearing TMUX selects the basic ANSI palette.
  for mode,prefix,marker in (
   ('256-color','env COLORTERM= TERM=xterm-256color ','38;5;166'),
   ('basic-color','env -u TMUX COLORTERM= TERM=xterm ','\x1b[33m')):
   tx('respawn-pane','-k','-t','%0',prefix+command)
   check(mode+' dashboard renders its palette',wait(lambda:marker in tx('capture-pane','-e','-p','-t','%0') and 'Sparkdev' in shot() and len(frame(shot()))==8),shot())
   check(mode+' dashboard uses regular weight throughout',not weighted(tx('capture-pane','-e','-p','-t','%0')))
  # Test NO_COLOR and the ASCII fallback on the actual terminal, not merely redirected output.
  tx('respawn-pane','-k','-t','%0','env NO_COLOR=1 '+command)
  check('NO_COLOR terminal preserves small identity and text',wait(lambda:'powered by MERCURY' in shot() and 'Sparkdev' in shot() and len(frame(shot()))==8))
  color=tx('capture-pane','-e','-p','-t','%0');check('NO_COLOR disables styling','\x1b[' not in color,color)
  tx('send-keys','-t','%0','Down')
  check('NO_COLOR selected number is visible with brackets',wait(lambda:selected(shot())==[1]) and '\x1b[' not in tx('capture-pane','-e','-p','-t','%0'),shot())
  tx('respawn-pane','-k','-t','%0','env LANG=C LC_ALL=C '+command)
  check('ASCII terminal uses legible fallback',wait(lambda:'powered by MERCURY' in shot() and '+' in shot() and '╭' not in shot() and len(frame(shot()))==8),shot())
  tx('resize-window','-t','dashboard','-x','24','-y','5')
  check('very small terminal remains bounded',wait(lambda:len(shot().splitlines())==5 and all(cells(s)<=24 for s in shot().splitlines())),shot())
  check('panel never rewrites project metadata',record.read_text().count('project_name:')==1 and not handoff.exists())
  # A stalled collector leaves the UI responsive and cannot advertise old green health as fresh.
  app=home/'stalled-app';(app/'bin').mkdir(parents=True);(app/'packaging').mkdir()
  shutil.copy2(src/'bin/mercury-panel',app/'bin/mercury-panel')
  snapshot={'protocol_version':1,'project_id':'sparkdev','name':'Sparkdev','repo':str(repo),'task':'Collecting diagnostics','stage':'WORK IN PROGRESS','next':'Codex','coordinator':{'label':'RUNNING','tone':'green'},'agents':{},'roles':{},'checks':{'label':'NOT RECORDED','tone':'muted'},'review':{'label':'PENDING','tone':'amber'},'attention':{'label':'NO ACTION REQUESTED','tone':'muted','detail':''},'git':{'label':'NO GIT','tone':'muted','branch':''}}
  import json
  snapshot['mercury_update']={'current':'v2.0','latest':'v2.0','label':'ok','tone':'green','checked_at':int(time.time())}
  payload=json.dumps(snapshot)
  (app/'packaging/panel-state.pl').write_text("$|=1; print q{"+payload+"}.chr(10); sleep 600;\n")
  # Version belongs to the physical running app, independent of project/env/current symlink.
  marker=app/'.mercury-install-root'
  marker.write_text('protocol_version: 1\nversion: v2.0-abcdef0\nrelease: v2.0\n')
  other=home/'other-app';other.mkdir();(other/'.mercury-install-root').write_text('protocol_version: 1\nrelease: v9.9\n')
  current=home/'current';current.symlink_to(app,target_is_directory=True)
  version_command=shlex.join([str(current/'bin/mercury-panel'),str(collab),'sparkdev'])
  tx('resize-window','-t','dashboard','-x','80','-y','14')
  tx('respawn-pane','-k','-t','%0','env MERCURY_APP='+shlex.quote(str(other))+' '+version_command)
  check('footer shows the actual running release',wait(lambda:'powered by MERCURY v2.0' in shot()) and 'v9.9' not in shot(),shot())
  check('footer includes current release status on line eight',len(frame(shot()))==8 and 'v2.0' in footer(shot()) and 'ok' in footer(shot()),shot())
  if preview:
   (Path(preview)/'dashboard-current.txt').write_text(shot());(Path(preview)/'dashboard-current.ansi').write_text(tx('capture-pane','-e','-p','-t','%0'))
  snapshot['mercury_update'].update(latest='v2.1',label='update now',tone='amber',checked_at=int(time.time()))
  payload=json.dumps(snapshot);(app/'packaging/panel-state.pl').write_text("$|=1; print q{"+payload+"}.chr(10); sleep 600;\n")
  tx('respawn-pane','-k','-t','%0',version_command)
  check('new release status is visible on the footer',wait(lambda:'v2.0' in footer(shot()) and 'Update available' in footer(shot())),shot())
  if preview:
   (Path(preview)/'dashboard-update.txt').write_text(shot());(Path(preview)/'dashboard-update.ansi').write_text(tx('capture-pane','-e','-p','-t','%0'))
  tx('resize-window','-t','dashboard','-x','40','-y','7')
  check('narrow footer keeps complete running version and update status',wait(lambda:'v2.0' in footer(shot()) and 'Update available' in footer(shot()) and all(cells(line)<=40 for line in shot().splitlines())),shot())
  if preview:
   (Path(preview)/'dashboard-update-compact.txt').write_text(shot());(Path(preview)/'dashboard-update-compact.ansi').write_text(tx('capture-pane','-e','-p','-t','%0'))
  tx('send-keys','-t','%0','Up','Right')
  check('release status leaves the existing footer exit selector available',wait(lambda:'Exit requires a live Mercury' in shot() or 'CONTROL UNAVAILABLE' in shot()),shot())
  tx('send-keys','-t','%0','Escape')
  tx('resize-window','-t','dashboard','-x','80','-y','14')
  calls=home/'update-calls'
  updater=app/'bin/mercury-update'
  updater.write_text('#!/bin/sh\nprintf "%s %s %s\\n" "$*" "$MERCURY_PANEL_COMMIT" "${MERCURY_AGENT-unbound}" >> '+shlex.quote(str(calls))+'\nsleep 1\nexit 0\n')
  updater.chmod(0o755)
  snapshot['mercury_update'].update(actionable=True,commit='a'*40)
  payload=json.dumps(snapshot);(app/'packaging/panel-state.pl').write_text("$|=1; print q{"+payload+"}.chr(10); sleep 600;\n")
  bound=version_command+' session %1 %2 '+shlex.quote(str(collab/'state/live'))+' panel-test'
  tx('respawn-pane','-k','-t','%0','env MERCURY_AGENT=codex '+bound)
  check('update offered on bound footer',wait(lambda:'Update available' in footer(shot())),shot())
  tx('send-keys','-t','%0','Up','Left')
  check('left still offers exit',wait(lambda:'Exit MERCURY' in footer(shot())),shot())
  tx('send-keys','-t','%0','Escape');time.sleep(.4)
  tx('send-keys','-t','%0','Up','Right')
  check('right offers non-stopping release',wait(lambda:'Update Mercury' in footer(shot()) and 'v2.1' in footer(shot())) and not calls.exists(),shot())
  tx('send-keys','-t','%0','y','y')
  check('update starts without blocking dashboard',wait(lambda:'Updating' in footer(shot())),shot())
  tx('send-keys','-t','%0','Up')
  check('new version is distinguished from running version',wait(lambda:'v2.0' in footer(shot()) and 'v2.1' in footer(shot()) and 'new sessions' in footer(shot())),shot())
  check('one confirmed activation with no agent identity',calls.read_text().splitlines()==['--activate-now '+'a'*40+' unbound'],calls.read_text())
  snapshot['mercury_update'].pop('actionable');snapshot['mercury_update'].pop('commit')
  for label,values in [('wrong running release',{'current':'v9.9','checked_at':int(time.time())}),('expired check',{'current':'v2.0','checked_at':int(time.time())-400}),('future timestamp',{'current':'v2.0','checked_at':int(time.time())+3600})]:
   snapshot['mercury_update'].update(label='ok',tone='green',**values)
   payload=json.dumps(snapshot);(app/'packaging/panel-state.pl').write_text("$|=1; print q{"+payload+"}.chr(10); sleep 600;\n")
   tx('respawn-pane','-k','-t','%0',version_command)
   check(label+' cannot report ok in the footer',wait(lambda:'unknown' in footer(shot()) and 'ok' not in footer(shot())),shot())
  current.unlink();current.symlink_to(other,target_is_directory=True)
  tx('resize-window','-t','dashboard','-x','32','-y','6')
  check('running version stays pinned after another install becomes current',wait(lambda:'MERCURY v2.0' in shot() and len(shot().splitlines())==6),shot())
  tx('resize-window','-t','dashboard','-x','24','-y','5')
  check('tiny fallback retains the release label',wait(lambda:'MERCURY v2.0' in shot() and all(cells(x)<=24 for x in shot().splitlines())),shot())
  marker.write_text('protocol_version: 1\nversion: v2026.9.23.3-abcdef0\nrelease: v2026.9.23.3\n')
  p=run(str(app/'bin/mercury-panel'),str(collab),'sparkdev')
  check('legacy release label remains readable','MERCURY v2026.9.23.3' in p.stdout,p.stdout)
  marker.write_text('protocol_version: 1\nversion: v2.0-abcdef0\n')
  p=run(str(app/'bin/mercury-panel'),str(collab),'sparkdev')
  check('legacy marker without release strips only the commit suffix','MERCURY v2.0' in p.stdout and 'abcdef0' not in p.stdout,p.stdout)
  marker.write_text('protocol_version: 1\nrelease: v2.0\x1b[2J\n')
  p=run(str(app/'bin/mercury-panel'),str(collab),'sparkdev')
  check('invalid release metadata is not printed as a version','MERCURY unknown' in p.stdout and '\x1b' not in p.stdout,p.stdout)
  marker.unlink();os.mkfifo(marker)
  start=time.monotonic();p=run(str(app/'bin/mercury-panel'),str(collab),'sparkdev')
  check('nonregular version marker cannot hang the dashboard',time.monotonic()-start<4 and 'MERCURY unknown' in p.stdout,p.stdout)
  marker.unlink();marker.symlink_to(other/'.mercury-install-root')
  p=run(str(app/'bin/mercury-panel'),str(collab),'sparkdev')
  check('linked version metadata is not followed','MERCURY unknown' in p.stdout and 'v9.9' not in p.stdout,p.stdout)
  marker.unlink();p=run(str(app/'bin/mercury-panel'),str(collab),'sparkdev')
  check('uninstalled source identifies itself as dev','MERCURY dev' in p.stdout,p.stdout)
  # 2026-11-22 — protocol_version: 1: a source-built snapshot is labelled by build date and still fits.
  marker.write_text('protocol_version: 1\nversion: update-20261122201751-none\nrelease: none\n')
  tx('resize-window','-t','dashboard','-x','40','-y','7')
  tx('respawn-pane','-k','-t','%0',shlex.join([str(app/'bin/mercury-panel'),str(collab),'sparkdev']))
  check('narrow footer keeps the complete source build label',wait(lambda:'build 2026-11-22' in footer(shot()) and 'unknown' not in footer(shot()) and all(cells(line)<=40 for line in shot().splitlines())),shot())
  tx('resize-window','-t','dashboard','-x','24','-y','5')
  check('tiny fallback keeps the build label legible',wait(lambda:'build 2026' in shot() and all(cells(x)<=24 for x in shot().splitlines())),shot())
  stalled=shlex.join([str(app/'bin/mercury-panel'),str(collab),'sparkdev'])
  marker.write_text('protocol_version: 1\nrelease: v2.0\n')
  snapshot['mercury_update'].update(latest='v2.0',label='ok',tone='green',checked_at=int(time.time()))
  payload=json.dumps(snapshot);(app/'packaging/panel-state.pl').write_text("$|=1; print q{"+payload+"}.chr(10); sleep 600;\n")
  tx('resize-window','-t','dashboard','-x','80','-y','14')
  tx('respawn-pane','-k','-t','%0',stalled)
  check('collector starts with a labelled process observation',wait(lambda:'COORDINATOR RUNNING' in shot()),shot())
  deadline=time.monotonic()+14
  while time.monotonic()<deadline and 'STATUS STALE' not in shot():time.sleep(.2)
  check('stalled collector becomes visibly stale','STATUS STALE' in shot(),shot())
  check('stale release observation cannot keep reporting ok','unknown' in footer(shot()) and 'ok' not in footer(shot()),shot())
  color=tx('capture-pane','-e','-p','-t','%0')
  check('stale observations lose green healthy styling','38;2;109;204;151' not in color,color)
  tx('resize-window','-t','dashboard','-x','40','-y','7')
  check('collector stall does not block resize',wait(lambda:len(shot().splitlines())==7 and 'STATUS STALE' in shot()),shot())

 finally:
  run('tmux','-S',str(sock),'kill-server')
print(f'{passed} passed, 0 failed')
