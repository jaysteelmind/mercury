# 2026-10-14 — protocol_version: 1
"""Exercise real package orchestration with isolated, deterministic gate commands."""
from pathlib import Path
import os,re,shutil,subprocess,sys,tempfile,unittest
src=Path(sys.argv.pop(1)).resolve();text=(src/'bin/mercury-package').read_text()
start=text.index('smoke_step() {');end=text.index('\ncmd_classify()',start)
suites=['mercury-'+n for n in 'handoff plan walker plan-control emit recorder ship forensics'.split()]
suites+=re.search(r'local setup_tests=\(([^)]+)\)',text)[1].split()
class PackageProgress(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(prefix='mercury-smoke-progress-');self.root=Path(self.tmp.name)
  self.export=self.root/'export';(self.export/'bin').mkdir(parents=True);(self.export/'tests').mkdir()
  shutil.copy2(src/'bin/mercury-update-session',self.export/'bin/mercury-update-session')
  # The gate runs the guarded shipped tests through this runner (it pins HOME); the fixture export must
  # carry it or every guarded step fails with status 127.
  shutil.copy2(src/'bin/mercury-smoke.sh',self.export/'bin/mercury-smoke.sh')
  launcher=self.export/'bin/mercury';launcher.write_text('#!/bin/sh\necho "COMMAND $*"\n[ "$1" != "${FAIL_STEP:-none}" ]\n');launcher.chmod(0o755)
  for name in suites:
   p=self.export/f'tests/{name}.test.sh';p.write_text('#!/bin/sh\n'+f'echo fixture-{name}\n'+f'if [ "{name}" = "$SLOW_STEP" ]; then sleep "$DELAY"; fi\n'+f'if [ "{name}" = "$FAIL_STEP" ]; then echo FIRST_FAILURE_DETAIL; seq 1 150; exit 1; fi\n')
  self.script=self.root/'run.sh';self.script.write_text('#!/bin/bash\nset -eu\nSCRIPT_DIR="$1/bin"\n'+text[start:end]+'\nrun_generic_smoke "$1" "$2"\n')
 def tearDown(self): self.tmp.cleanup()
 def run_gate(self,fail='none',slow='none',delay='0',timeout='10'):
  return subprocess.run(['bash',str(self.script),str(self.export),str(self.root/'smoke')],env=dict(HOME=str(self.root),PATH='/usr/bin:/bin',FAIL_STEP=fail,SLOW_STEP=slow,DELAY=delay,MERCURY_PACKAGE_TEST_TIMEOUT=timeout,MERCURY_UPDATE_PROGRESS_INTERVAL='1'),capture_output=True,text=True,timeout=20)
 def test_all_gates_and_static_checks_run(self):
  p=self.run_gate();self.assertEqual(p.returncode,0,p.stdout+p.stderr)
  self.assertTrue(all((self.root/f'smoke/{s}.test.txt').exists() for s in suites))
  self.assertIn('SMOKE_START step=check',p.stdout);self.assertIn('SMOKE_START step=doctor',p.stdout)
 def test_failure_stops_before_next_gate_and_keeps_full_diagnostic(self):
  p=self.run_gate(fail='mercury-first-contact');self.assertNotEqual(p.returncode,0)
  self.assertIn('GENERIC_SMOKE FAIL',p.stdout);self.assertIn('status=1 elapsed_seconds=',p.stdout)
  self.assertIn('FIRST_FAILURE_DETAIL',p.stdout);self.assertNotIn('SMOKE_START step=mercury-import ',p.stdout)
 def test_cloud_failure_blocks_release(self):
  p=self.run_gate(fail='mercury-cloud');self.assertNotEqual(p.returncode,0)
  self.assertIn('GENERIC_SMOKE FAIL step=mercury-cloud',p.stdout)
  self.assertIn('FIRST_FAILURE_DETAIL',p.stdout);self.assertNotIn('GENERIC_SMOKE PASS',p.stdout)
 def test_missing_cloud_suite_blocks_release(self):
  (self.export/'tests/mercury-cloud.test.sh').unlink(missing_ok=True)
  p=self.run_gate();self.assertNotEqual(p.returncode,0)
  self.assertIn('GENERIC_SMOKE FAIL step=mercury-cloud',p.stdout)
  self.assertNotIn('GENERIC_SMOKE PASS',p.stdout)
 def test_static_failure_stops_before_tests(self):
  for failure in ['--check','doctor']:
   with self.subTest(failure=failure):
    p=self.run_gate(fail=failure);self.assertNotEqual(p.returncode,0)
    self.assertIn('GENERIC_SMOKE FAIL',p.stdout);self.assertNotIn('SMOKE_START step=mercury-handoff',p.stdout)
 def test_heartbeat_before_completion(self):
  p=self.run_gate(slow='mercury-handoff',delay='2.2');self.assertEqual(p.returncode,0,p.stdout+p.stderr)
  out=p.stdout+p.stderr;self.assertIn('SMOKE_WAIT step=mercury-handoff',out)
 def test_deadline_stops_build(self):
  p=self.run_gate(slow='mercury-handoff',delay='30',timeout='1')
  self.assertNotEqual(p.returncode,0);self.assertIn('status=124',p.stdout)
  self.assertIn('timed out',p.stdout);self.assertNotIn('SMOKE_START step=mercury-plan ',p.stdout)
 def test_missing_gate_is_blocking(self):
  (self.export/'tests/mercury-handoff.test.sh').unlink()
  p=self.run_gate();self.assertNotEqual(p.returncode,0);self.assertIn('GENERIC_SMOKE FAIL',p.stdout)
  self.assertIn('shipped handoff test missing:',p.stdout);self.assertIn('mercury-handoff.test.sh',p.stdout)
  self.assertNotIn('SMOKE_START step=mercury-plan ',p.stdout)
unittest.main()
