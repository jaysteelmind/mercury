# 2026-10-14 — protocol_version: 1
"""Real terminal/log/deadline behavior in disposable update workers."""
import os, pty, select, signal, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path

SOURCE=Path(sys.argv.pop(1)).resolve()
HELPER=SOURCE/'bin/mercury-update-session'

class UpdateProgress(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='mercury-update-progress-')
        self.w=Path(self.tmp.name); self.root=self.w/'install'; self.root.mkdir()
        self.env=dict(HOME=str(self.w),PATH='/usr/bin:/bin',TERM='xterm',
                      MERCURY_UPDATE_PROGRESS_INTERVAL='1')
    def tearDown(self): self.tmp.cleanup()
    def terminal(self, script, verbose=False):
        master,slave=pty.openpty()
        env=dict(self.env,MERCURY_UPDATE_VERBOSE=str(int(verbose)))
        proc=subprocess.Popen(['perl',str(HELPER),'run',str(self.root),'bash','-c',script],
            env=env,stdin=subprocess.DEVNULL,stdout=slave,stderr=slave,start_new_session=True)
        os.close(slave); data=bytearray(); end=time.monotonic()+15
        try:
            while time.monotonic()<end:
                if select.select([master],[],[],.1)[0]:
                    try: chunk=os.read(master,65536)
                    except OSError: break
                    if not chunk: break
                    data.extend(chunk)
                elif proc.poll() is not None: break
            proc.wait(timeout=3)
        finally:
            if proc.poll() is None: os.killpg(proc.pid,signal.SIGKILL);proc.wait()
            os.close(master)
        return proc.returncode,data.decode(errors='replace')
    def records(self):
        dirs=list(self.root.glob('update-run-*')); self.assertEqual(len(dirs),1)
        d=dirs[0];self.assertEqual(d.stat().st_mode & 0o777,0o700)
        self.assertEqual((d/'output.log').stat().st_mode & 0o777,0o600)
        return (d/'output.log').read_text(),(d/'status').read_text().strip()
    def test_terminal_is_concise_and_details_survive(self):
        rc,out=self.terminal("echo 'UPDATE_PROGRESS phase=download'; echo 'ADDED private-detail'; echo 'INCLUDE many-files'; sleep 2.2; echo 'UPDATE PASS new_target=/tmp/versions/v9.0'")
        self.assertEqual(rc,0);self.assertIn('Downloading release',out)
        self.assertIn('still working',out);self.assertIn('Update complete',out)
        self.assertNotIn('ADDED private-detail',out);self.assertNotIn('INCLUDE many-files',out)
        log,status=self.records();self.assertIn('ADDED private-detail',log);self.assertEqual(status,'0')
    def test_verbose_terminal_keeps_raw_output(self):
        rc,out=self.terminal("echo 'ADDED verbose-detail'; echo 'UPDATE PASS new_target=/tmp/versions/v9.0'",True)
        self.assertEqual(rc,0);self.assertIn('ADDED verbose-detail',out)
        self.assertEqual(self.records()[1],'0')
    def test_failure_names_stage_and_keeps_log(self):
        rc,out=self.terminal("echo 'UPDATE_PROGRESS phase=verify'; echo 'mercury-update: checksum mismatch'; exit 7")
        self.assertEqual(rc,7);self.assertIn('Update failed',out);self.assertIn('checksum mismatch',out)
        self.assertIn('Details:',out);self.assertEqual(self.records()[1],'7')
    def test_nonterminal_contract_remains_raw(self):
        p=subprocess.run(['perl',str(HELPER),'run',str(self.root),'bash','-c',"echo 'UPDATE result=staged candidate=/test'; exit 0"],env=self.env,capture_output=True,text=True,timeout=8)
        self.assertEqual(p.returncode,0);self.assertIn('UPDATE result=staged candidate=/test',p.stdout)
        self.assertNotIn('Update complete',p.stdout)
    def test_noop_and_staged_are_not_reported_as_activation(self):
        rc,out=self.terminal("echo 'UPDATE result=staged candidate=/tmp/versions/v9.0'")
        self.assertEqual(rc,0);self.assertIn('staged',out.lower());self.assertNotIn('Update complete',out)
    def step(self, timeout, script):
        return subprocess.run(['perl',str(HELPER),'step',str(timeout),'probe','bash','-c',script],
            env=self.env,capture_output=True,text=True,timeout=12)
    def test_step_preserves_exit_status(self):
        p=self.step(4,'echo diagnostic; exit 7')
        self.assertEqual(p.returncode,7);self.assertIn('diagnostic',p.stdout)
    def test_timeout_kills_only_its_group_and_allows_cleanup(self):
        other=subprocess.Popen(['sleep','30'],env=self.env)
        child=self.w/'child';cleanup=self.w/'cleanup'
        script=f"trap 'echo cleaned > {cleanup}; exit 143' TERM; (trap '' TERM; exec sleep 30) & echo $! > {child}; wait"
        try:
            start=time.monotonic();p=self.step(1,script)
            self.assertEqual(p.returncode,124,p.stdout+p.stderr)
            self.assertLess(time.monotonic()-start,8)
            self.assertIn('timed out',p.stderr);self.assertTrue(cleanup.exists())
            self.assertIsNone(other.poll())
            pid=int(child.read_text());state=subprocess.run(['ps','-o','stat=','-p',str(pid)],capture_output=True,text=True).stdout.strip()
            self.assertTrue(not state or state.startswith('Z'),state)
        finally: other.terminate();other.wait()
    def test_invalid_deadline_does_not_execute(self):
        marker=self.w/'ran';p=self.step(0,f'touch {marker}')
        self.assertNotEqual(p.returncode,0);self.assertFalse(marker.exists())
    def test_log_open_is_inside_deadline(self):
        fifo=self.w/'blocked-log';os.mkfifo(fifo)
        p=subprocess.run(['perl',str(HELPER),'step-log','1','blocked-log',str(fifo),'true'],
            env=self.env,capture_output=True,text=True,timeout=8)
        self.assertEqual(p.returncode,124,p.stderr)
    def test_nested_gate_is_cleaned_up_on_build_timeout(self):
        import shlex
        child=self.w/'nested-child'
        gate=f"trap '' TERM; echo $$ > {shlex.quote(str(child))}; exec sleep 30"
        command=shlex.join(['env','MERCURY_UPDATE_STEP_KIND=smoke','perl',str(HELPER),'step','20','gate','bash','-c',gate])
        p=self.step(1,command);self.assertEqual(p.returncode,124,p.stderr)
        pid=int(child.read_text());state=subprocess.run(['ps','-o','stat=','-p',str(pid)],capture_output=True,text=True).stdout.strip()
        self.assertTrue(not state or state.startswith('Z'),state)

class UpdaterIntegration(unittest.TestCase):
    # Run the actual updater against deliberately slow/failing candidate commands.
    tearDown=UpdateProgress.tearDown
    records=UpdateProgress.records
    def setUp(self):
        UpdateProgress.setUp(self)
        self.candidate=self.w/'candidate';(self.candidate/'bin').mkdir(parents=True)
        (self.candidate/'packaging').mkdir();(self.candidate/'packaging/manifest.tsv').write_text('fixture\n')
        for tool in ['mercury-update','mercury-update-session','mercury-resolve.sh','mercury-install-state.sh']:
            shutil.copy2(SOURCE/'bin'/tool,self.candidate/'bin'/tool)
        self.old=self.root/'versions/old';self.old.mkdir(parents=True);(self.root/'current').symlink_to(self.old)
        self.home=self.w/'workspace';self.home.mkdir();(self.home/'PROTOCOL_VERSION').write_text('1\n');(self.home/'STARTUP.md').write_text('fixture\n')
        launcher=self.candidate/'bin/mercury'
        launcher.write_text('''#!/bin/bash
set -eu
case "$2" in
status) sleep "${STATUS_DELAY:-0}"; echo 'STATUS result=stale';;
build) while [ $# -gt 0 ]; do if [ "$1" = --output ]; then out="$2";break;fi;shift;done
 mkdir -p "$out";cp "$FIXTURE_INSTALLER" "$out/install.sh";;
esac
''');launcher.chmod(0o755)
        self.installer=self.candidate/'install.sh'
        self.installer.write_text('''#!/bin/bash
set -eu
while [ $# -gt 0 ]; do case "$1" in --current-link) cur="$2";shift 2;;--install-dir) target="$2";shift 2;;*) shift;;esac;done
mkdir -p "$target";ln -sfn "$target" "$cur"
echo 'installer failed after activation' >&2
exit 7
''');self.installer.chmod(0o755)
        self.env.update(FIXTURE_INSTALLER=str(self.installer),MERCURY_TELEMETRY_DISABLE='1',MERCURY_AUDIT='0')
    def update(self,*args,extra=None):
        return subprocess.run(['bash',str(self.candidate/'bin/mercury-update'),'--source',str(self.candidate),'--confirm','--defer',
            '--installed',str(self.root/'current'),'--workspace',str(self.home),'--bin-dir',str(self.w/'bins'),'--project',str(self.w),*args],
            env={**self.env,**(extra or {})},cwd=self.w,capture_output=True,text=True,timeout=15)
    def test_real_updater_status_deadline(self):
        p=self.update('--timeout','1',extra={'STATUS_DELAY':'30'})
        self.assertNotEqual(p.returncode,0);self.assertIn('UPDATE_TIMEOUT step=compare',p.stdout+p.stderr)
        self.assertEqual((self.root/'current').resolve(),self.old)
        self.assertNotEqual(self.records()[1],'0')
    def test_deferred_failure_log_reports_actual_current(self):
        p=self.update('--timeout','10','--version','incoming')
        self.assertNotEqual(p.returncode,0);self.assertEqual((self.root/'current').resolve(),self.root/'versions/incoming',p.stdout+p.stderr)
        self.assertIn('current now points to',p.stdout+p.stderr);self.assertNotIn('current remained',p.stdout+p.stderr)
        self.assertIn('installer failed after activation',self.records()[0])
    def test_source_role_check_obeys_comparison_deadline(self):
        (self.root/'update.conf').write_text(f'role=source\nsource={self.candidate}\n')
        p=subprocess.run(['bash',str(self.candidate/'bin/mercury-update'),'--check','--timeout','1',
            '--installed',str(self.root/'current'),'--workspace',str(self.home),'--project',str(self.w)],
            env={**self.env,'STATUS_DELAY':'2'},cwd=self.w,capture_output=True,text=True,timeout=10)
        self.assertEqual(p.returncode,3,p.stdout+p.stderr)
        self.assertIn('result=unverifiable',p.stdout)
        self.assertEqual((self.root/'current').resolve(),self.old)
        self.assertFalse(list(self.root.glob('update-run-*')))

unittest.main()
