# codex — 2026-09-21 — protocol_version: 1
"""Dashboard rendering on a private tmux server: identity, real handoff, sizes and terminal fallbacks."""
import hashlib, os, re, shlex, shutil, socket, subprocess, sys, tempfile, time, unicodedata
from pathlib import Path

src=Path(sys.argv[1]).resolve(); passed=0
def check(name,ok,detail=''):
 global passed
 assert ok,name+': '+str(detail)[-3500:]
 passed+=1; print('PASS '+name,flush=True)
def cells(s): return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in ('W','F') else 1 for c in s)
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
 try:
  p=run(str(src/'bin/mercury-init'),str(home/'.mercury'));assert p.returncode==0,p.stderr
  p=run(str(src/'bin/mercury'),'add-project','Sparkdev',str(repo));assert p.returncode==0,p.stderr
  collab=home/'.mercury/projects/sparkdev'; record=collab/'project.md';handoff=collab/'HANDOFF.md'
  handoff.write_text('protocol_version: 1\ntask_id: optimize\nfrom: codex\nto: claude-code\nstatus: needs-validation\ntask: Compare kernel scheduling approaches\n')
  files=[record,handoff]; before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
  command=shlex.join([str(src/'bin/mercury-panel'),str(collab),'sparkdev'])
  tx('new-session','-d','-s','dashboard','-x','80','-y','14',command)
  check('project-first headline with Mercury signature',wait(lambda:'Sparkdev' in shot() and 'powered by MERCURY' in shot()),shot())
  large=shot()
  logo=[line[2:].rstrip('│ ').rstrip() for line in large.splitlines() if re.search('[▀▄█]',line)]
  check('roomy headline uses two compact rows and under half the old area',len(logo)==2 and max(map(cells,logo))<=32,large)
  check('machine identity uses actual host',socket.gethostname() in large,large)
  check('repository remains visible',str(repo) in large,large)
  check('dashboard shows recorded task and review routing','Compare kernel scheduling approaches' in large and 'NEEDS VALIDATION' in large and 'CLAUDE CODE' in large,large)
  check('dashboard reads leave metadata unchanged',all(hashlib.sha256(p.read_bytes()).hexdigest()==before[str(p)] for p in files))
  color=tx('capture-pane','-e','-p','-t','%0')
  check('dark dashboard and burnt orange accents','48;2;11;17;26' in color and '38;2;204;85;0' in color,color)
  preview=os.environ.get('MERCURY_PANEL_PREVIEW_DIR')
  if preview:
   Path(preview).mkdir(parents=True,exist_ok=True);(Path(preview)/'dashboard-wide.txt').write_text(large);(Path(preview)/'dashboard-wide.ansi').write_text(color)
  tx('resize-window','-t','dashboard','-x','40','-y','7')
  check('compact dashboard retains headline, signature and host',wait(lambda:'Sparkdev' in shot() and 'powered by MERCURY' in shot() and socket.gethostname() in shot()),shot())
  compact=shot(); check('compact dashboard stays within seven rows',len(compact.splitlines())==7 and all(cells(s)<=40 for s in compact.splitlines()),compact)
  check('seven-row pane keeps the compact two-row headline',sum(bool(re.search('[▀▄█]',line)) for line in compact.splitlines())==2,compact)
  check('space reclaimed in short pane shows complete repository',str(repo) in ''.join(line.strip('│ ') for line in compact.splitlines()),compact)
  if preview:
   (Path(preview)/'dashboard-compact.txt').write_text(compact);(Path(preview)/'dashboard-compact.ansi').write_text(tx('capture-pane','-e','-p','-t','%0'))
  tx('resize-window','-t','dashboard','-x','80','-y','14')
  handoff.write_text('protocol_version: 1\ntask_id: optimize\nfrom: claude-code\nto: operator\nstatus: done\ntask: Kernel scheduling comparison complete\n')
  check('handoff refreshes without relaunch',wait(lambda:'Kernel scheduling comparison complete' in shot() and 'DONE' in shot() and 'OPERATOR' in shot()),shot())
  handoff.unlink()
  check('missing handoff does not invent activity',wait(lambda:'No handoff recorded' in shot() and 'Kernel scheduling' not in shot()),shot())
  record.write_text(record.read_text().replace('project_name: Sparkdev','project_name: 東京 $(touch NEVER)'))
  check('Unicode and shell-like names render as literal headline',wait(lambda:'東京 $(touch NEVER)' in shot()),shot())
  check('project data is not executed',not (home/'NEVER').exists() and not (src/'NEVER').exists())
  p=run(str(src/'bin/mercury-panel'),str(collab),'sparkdev',extra={'NO_COLOR':'1'})
  check('noninteractive output is plain and identifies host',p.returncode==0 and 'powered by MERCURY' in p.stdout and socket.gethostname() in p.stdout and '\x1b' not in p.stdout,p.stdout)
  # Test NO_COLOR and the ASCII fallback on the actual terminal, not merely redirected output.
  tx('respawn-pane','-k','-t','%0','env NO_COLOR=1 '+command)
  check('NO_COLOR terminal preserves text',wait(lambda:'powered by MERCURY' in shot()))
  color=tx('capture-pane','-e','-p','-t','%0');check('NO_COLOR disables styling','\x1b[' not in color,color)
  tx('respawn-pane','-k','-t','%0','env LANG=C LC_ALL=C '+command)
  check('ASCII terminal uses legible fallback',wait(lambda:'powered by MERCURY' in shot() and '+' in shot() and '╭' not in shot()),shot())
  tx('resize-window','-t','dashboard','-x','24','-y','5')
  check('very small terminal remains bounded',wait(lambda:len(shot().splitlines())==5 and all(cells(s)<=24 for s in shot().splitlines())),shot())
  check('panel never rewrites project metadata',record.read_text().count('project_name:')==1 and not handoff.exists())
 finally:
  run('tmux','-S',str(sock),'kill-server')
print(f'{passed} passed, 0 failed')
