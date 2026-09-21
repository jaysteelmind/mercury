# codex — 2026-09-21 — protocol_version: 1
"""Run the real smoke orchestration against deterministic, isolated test commands."""
from pathlib import Path
import os,subprocess,sys,tempfile
src=Path(sys.argv[1]);text=(src/'bin/mercury-package').read_text();passed=0
start=text.index('run_generic_smoke() {');end=text.index('\ncmd_classify()',start)
# Include the progress runner when present; baseline still exercises the old orchestration.
if 'smoke_step() {' in text:start=text.index('smoke_step() {')
with tempfile.TemporaryDirectory(prefix='mercury-smoke-progress-') as tmp:
 root=Path(tmp);export=root/'export';(export/'bin').mkdir(parents=True);(export/'tests').mkdir()
 launcher=export/'bin/mercury';launcher.write_text('#!/bin/sh\necho "COMMAND $*"\n[ "$1" != "${FAIL_STEP:-none}" ]\n');launcher.chmod(0o755)
 suites='handoff plan walker plan-control emit recorder ship forensics workspace install-update first-contact import package-docs'.split()
 for name in suites:
  p=export/f'tests/mercury-{name}.test.sh';p.write_text(f'#!/bin/sh\necho fixture-{name}\n[ "{name}" != "${{FAIL_STEP:-none}}" ]\n')
 script=root/'run.sh';script.write_text('#!/bin/bash\nset -eu\n'+text[start:end]+'\nrun_generic_smoke "$1" "$2"\n')
 def run(fail='none'):
  return subprocess.run(['bash',str(script),str(export),str(root/'smoke')],env=dict(HOME=tmp,PATH='/usr/bin:/bin',FAIL_STEP=fail),capture_output=True,text=True)
 def check(name,ok,detail):
  global passed
  assert ok,name+': '+detail[-2000:]
  passed+=1;print('PASS '+name,flush=True)
 p=run();check('all gates still run',p.returncode==0 and all((root/f'smoke/mercury-{s}.test.txt').exists() for s in suites),p.stdout+p.stderr)
 check('progress announces slow gate before completion','SMOKE_START step=mercury-first-contact' in p.stdout and 'SMOKE_DONE step=mercury-first-contact status=0 elapsed_seconds=' in p.stdout,p.stdout)
 check('static checks have progress','SMOKE_START step=check' in p.stdout and 'SMOKE_START step=doctor' in p.stdout,p.stdout)
 for failure in ['--check','doctor','handoff','first-contact']:
  p=run(failure);check('failure remains blocking '+failure,p.returncode!=0 and 'GENERIC_SMOKE FAIL' in p.stdout,p.stdout+p.stderr)
  check('failed step visible '+failure,'status=1 elapsed_seconds=' in p.stdout,p.stdout)
print(f'{passed} passed, 0 failed')
