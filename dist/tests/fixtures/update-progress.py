# 2026-10-14 — protocol_version: 1: source-update preparation without test suites.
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
        rc,out=self.terminal("echo 'UPDATE_PROGRESS phase=download'; echo 'UPDATE_PROGRESS phase=prepare'; echo 'ADDED private-detail'; echo 'INCLUDE many-files'; sleep 2.2; echo 'UPDATE PASS new_target=/tmp/versions/v9.0'")
        self.assertEqual(rc,0);self.assertIn('Downloading release',out)
        self.assertIn('Preparing update',out)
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
        shutil.copy2(SOURCE/'packaging/project-record.pl',self.candidate/'packaging/project-record.pl')
        for tool in ['mercury-update','mercury-update-session','mercury-resolve.sh','mercury-install-state.sh']:
            shutil.copy2(SOURCE/'bin'/tool,self.candidate/'bin'/tool)
        self.old=self.root/'versions/old';self.old.mkdir(parents=True);(self.root/'current').symlink_to(self.old)
        self.home=self.w/'workspace';self.home.mkdir();(self.home/'PROTOCOL_VERSION').write_text('1\n');(self.home/'STARTUP.md').write_text('fixture\n')
        launcher=self.candidate/'bin/mercury'
        launcher.write_text('''#!/bin/bash
set -eu
case "$2" in
status) sleep "${STATUS_DELAY:-0}"; echo 'STATUS result=stale';;
prepare) sleep "${PREPARE_DELAY:-0}"; while [ $# -gt 0 ]; do if [ "$1" = --output ]; then out="$2";break;fi;shift;done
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
    def test_source_preparation_obeys_normal_update_deadline(self):
        p=self.update('--timeout','1',extra={'PREPARE_DELAY':'30'})
        self.assertNotEqual(p.returncode,0)
        self.assertIn('UPDATE_TIMEOUT step=prepare',p.stdout+p.stderr)
        self.assertEqual((self.root/'current').resolve(),self.old)
        self.assertNotEqual(self.records()[1],'0')
    def test_source_role_check_obeys_comparison_deadline(self):
        (self.root/'update.conf').write_text(f'role=source\nsource={self.candidate}\n')
        p=subprocess.run(['bash',str(self.candidate/'bin/mercury-update'),'--check','--timeout','1',
            '--installed',str(self.root/'current'),'--workspace',str(self.home),'--project',str(self.w)],
            env={**self.env,'STATUS_DELAY':'2'},cwd=self.w,capture_output=True,text=True,timeout=10)
        self.assertEqual(p.returncode,3,p.stdout+p.stderr)
        self.assertIn('result=unverifiable',p.stdout)
        self.assertEqual((self.root/'current').resolve(),self.old)
        self.assertFalse(list(self.root.glob('update-run-*')))

class CloudAuthorization(unittest.TestCase):
    """Real updater + nested setsid wrappers, real /dev/tty, no real sudo."""
    def setUp(self):
        UpdaterIntegration.setUp(self)
        self.auth=self.w/'authorize.py'
        self.auth.write_text('''import json,os,subprocess,sys
sys.path.insert(0,sys.argv[1])
import provision
def runner(args,**kwargs):
    if args==['/usr/bin/sudo','-n','true']:
        return subprocess.CompletedProcess(args,0 if os.environ.get('AUTH_READY')=='1' else 1)
    assert args==['/usr/bin/sudo','-v'], args
    assert os.isatty(kwargs['stdin'].fileno())
    print('FOREGROUND_AUTH_PROMPT',flush=True)
    return subprocess.CompletedProcess(args,1 if os.environ.get('AUTH_DENY')=='1' else 0)
try:
    provision.authorize(runner)
except ValueError as exc:
    print(str(exc),flush=True)
    sys.exit(20 if type(exc).__name__=='AuthorizationRequired' else 1)
print('CLOUD_SETUP_READY',flush=True)
''')
        self.installer.write_text('''#!/bin/bash
set -eu
complete=0;activate=0
while [ $# -gt 0 ]; do
 case "$1" in
 --current-link) cur="$2";shift 2;;
 --install-dir) target="$2";shift 2;;
 --activate) activate=1;target="$2";shift 2;;
 --complete-cloud) complete=1;target="$2";shift 2;;
 *) shift;;esac
done
if [ "$complete" = 0 ]; then
 mkdir -p "$target";cp "$FIXTURE_INSTALLER" "$target/install.sh";chmod +x "$target/install.sh"
 ln -sfn "$target" "$cur"
 [ "$activate" = 0 ] || rm -f "$(dirname "$cur")/pending"
fi
exec "$AUTH_PYTHON" "$AUTH_SCRIPT" "$AUTH_MODULES"
''')
        self.env.update(AUTH_PYTHON=sys.executable,AUTH_SCRIPT=str(self.auth),
                        AUTH_MODULES=str(SOURCE/'packaging/cloud'),PYTHONDONTWRITEBYTECODE='1')
    tearDown=UpdateProgress.tearDown
    records=UpdateProgress.records
    update=UpdaterIntegration.update
    def interactive_update(self,extra=None,flags=(),defer=True):
        argv=['bash',str(self.candidate/'bin/mercury-update'),'--source',str(self.candidate),
              '--confirm',*(['--defer'] if defer else []),'--installed',str(self.root/'current'),'--workspace',str(self.home),
              '--bin-dir',str(self.w/'bins'),'--project',str(self.w),'--version','incoming',*flags]
        pid,fd=pty.fork()
        if pid==0:
            os.chdir(self.w);os.execve('/bin/bash',argv,{**self.env,**(extra or {})})
        data=bytearray();deadline=time.monotonic()+20
        try:
            while time.monotonic()<deadline:
                if select.select([fd],[],[],.1)[0]:
                    try:chunk=os.read(fd,65536)
                    except OSError:break
                    if not chunk:break
                    data.extend(chunk)
            else:os.kill(pid,signal.SIGTERM);self.fail('interactive update timed out')
        finally:os.close(fd)
        _,status=os.waitpid(pid,0)
        return os.waitstatus_to_exitcode(status),data.decode(errors='replace')
    def test_authorization_runs_in_foreground_after_nested_worker(self):
        rc,out=self.interactive_update()
        self.assertEqual(rc,0,out)
        self.assertEqual(out.count('FOREGROUND_AUTH_PROMPT'),1,out)
        self.assertIn('CLOUD_SETUP_READY',out)
        log,status=self.records()
        self.assertEqual(status,'20',log)
        self.assertNotIn('FOREGROUND_AUTH_PROMPT',log,'authorization must not run through logged worker')
    def test_no_terminal_leaves_updated_app_and_explicit_setup_pending(self):
        p=self.update('--version','incoming')
        self.assertEqual(p.returncode,20,p.stdout+p.stderr)
        self.assertEqual((self.root/'current').resolve(),self.root/'versions/incoming')
        self.assertIn('cloud setup',p.stdout.lower()+p.stderr.lower())
        self.assertNotIn('FOREGROUND_AUTH_PROMPT',p.stdout+p.stderr)
    def test_denied_foreground_authorization_is_not_success(self):
        rc,out=self.interactive_update({'AUTH_DENY':'1'})
        self.assertNotEqual(rc,0,out)
        self.assertIn('FOREGROUND_AUTH_PROMPT',out)
        self.assertNotIn('CLOUD_SETUP_READY',out)
        self.assertEqual((self.root/'current').resolve(),self.root/'versions/incoming')
    def test_existing_noninteractive_authorization_needs_no_foreground_prompt(self):
        rc,out=self.interactive_update({'AUTH_READY':'1'})
        self.assertEqual(rc,0,out)
        self.assertNotIn('FOREGROUND_AUTH_PROMPT',out)
        self.assertEqual(self.records()[1],'0')
    def test_already_current_update_retries_in_foreground(self):
        rc,out=self.interactive_update({'AUTH_READY':'1'});self.assertEqual(rc,0,out)
        target=self.root/'versions/incoming';(target/'bin').mkdir()
        (target/'packaging/cloud').mkdir(parents=True);(target/'packaging/cloud/lab-profile.json').write_text('{}')
        command=target/'bin/mercury-cloud'
        command.write_text('#!/bin/sh\nexec "$AUTH_PYTHON" "$AUTH_SCRIPT" "$AUTH_MODULES"\n');command.chmod(0o755)
        launcher=self.candidate/'bin/mercury'
        launcher.write_text(launcher.read_text().replace('STATUS result=stale','STATUS result=up-to-date'))
        rc,out=self.interactive_update()
        self.assertEqual(rc,0,out);self.assertEqual(out.count('FOREGROUND_AUTH_PROMPT'),1,out)
        self.assertEqual((self.root/'current').resolve(),target)
    def test_staged_activation_authorizes_outside_step(self):
        target=self.root/'versions/incoming';target.mkdir()
        (self.root/'pending').write_text('candidate='+str(target)+'\nexpected_current='+str(self.old)+'\ninventory_hash=fixture\n')
        rc,out=self.interactive_update(flags=['--activate-pending','--activate-now'])
        self.assertEqual(rc,0,out);self.assertEqual(out.count('FOREGROUND_AUTH_PROMPT'),1,out)
        self.assertFalse(list(self.root.glob('update-run-*')),'activation should only use step detachment')
    def test_rollback_authorizes_outside_step(self):
        target=self.root/'versions/incoming';target.mkdir()
        rc,out=self.interactive_update(flags=['--rollback','--to',str(target),'--activate-now'])
        self.assertEqual(rc,0,out);self.assertEqual(out.count('FOREGROUND_AUTH_PROMPT'),1,out)
        self.assertEqual((self.root/'current').resolve(),target)
    def test_normal_update_continues_checking_latest_after_pending_activation(self):
        target=self.root/'versions/incoming';(target/'bin').mkdir(parents=True)
        (target/'packaging/cloud').mkdir(parents=True);(target/'packaging/cloud/lab-profile.json').write_text('{}')
        command=target/'bin/mercury-cloud'
        command.write_text('#!/bin/sh\nexec "$AUTH_PYTHON" "$AUTH_SCRIPT" "$AUTH_MODULES"\n');command.chmod(0o755)
        (self.root/'pending').write_text('candidate='+str(target)+'\nexpected_current='+str(self.old)+'\ninventory_hash=fixture\n')
        launcher=self.candidate/'bin/mercury'
        launcher.write_text(launcher.read_text().replace("echo 'STATUS result=stale'", "touch \"$HOME/latest-checked\"; echo 'STATUS result=up-to-date'"))
        rc,out=self.interactive_update(defer=False)
        self.assertEqual(rc,0,out)
        self.assertTrue((self.w/'latest-checked').exists(),'authorization continuation skipped the rest of the update')
        self.assertEqual(out.count('FOREGROUND_AUTH_PROMPT'),1,out)

class NoSuiteUpdates(unittest.TestCase):
    """Real launcher, packager and installer; every development suite is a tripwire."""
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='mercury-update-no-tests-')
        self.w=Path(self.tmp.name);self.source=self.w/'source';self.source.mkdir()
        for directory in ('bin','templates','tests','packaging'):
            shutil.copytree(SOURCE/directory,self.source/directory)
        # 2026-10-15 — protocol_version: 1: a publishing home also has local-only
        # furniture. Released tests do not ship it, so supply non-executed markers.
        publisher=self.source/'packaging/frozen-repo';publisher.mkdir(exist_ok=True)
        for name in ('install.sh','pre-push'):
            marker=publisher/name
            if not marker.exists():marker.write_text('# publishing-home fixture marker; never executed\n')
        for name in ('install.sh','.gitignore','PROTOCOL_VERSION'):
            shutil.copy2(SOURCE/name,self.source/name)
        for name in ('STARTUP.md','PROTOCOL.md','README.md'):
            shutil.copy2(SOURCE/'templates/workspace/generic'/name,self.source/name)
        self.marker=self.w/'suite-executed'
        for test in (self.source/'tests').glob('*.test.sh'):
            test.write_text('#!/bin/sh\n# protocol_version: 1; deliberate failing test fixture.\n'
                            ': > "$SUITE_EXECUTED"\necho DEVELOPMENT_SUITE_RAN\nexit 91\n')
        self.install=self.w/'installation';self.old=self.install/'versions/old'
        self.old.mkdir(parents=True);self.current=self.install/'current';self.current.symlink_to(self.old)
        (self.old/'old-file').write_text('previous version retained\n')
        (self.source/'notes/operator').mkdir(parents=True)
        (self.source/'notes/operator/private.md').write_text('project context must stay local\n')
        self.env=dict(HOME=str(self.w/'home'),PATH='/usr/bin:/bin',TERM='xterm',
                      MERCURY_TELEMETRY_DISABLE='1',MERCURY_AUDIT='0',MERCURY_FORENSICS='0',
                      MERCURY_CLAUDE_BIN='/bin/true',MERCURY_CODEX_BIN='/bin/true',
                      SUITE_EXECUTED=str(self.marker),PYTHONDONTWRITEBYTECODE='1')
        Path(self.env['HOME']).mkdir()
    def tearDown(self):self.tmp.cleanup()
    def package(self,verb,output):
        return subprocess.run([str(self.source/'bin/mercury-package'),verb,'--source',str(self.source),'--output',str(output)],
            env=self.env,cwd=self.w,capture_output=True,text=True,timeout=30)
    def update(self,mode='explicit',*extra):
        source_args=['--source',str(self.source)] if mode=='explicit' else []
        if mode=='configured':
            (self.install/'update.conf').write_text(f'role=source\nsource={self.source}\n')
        confirmation=[] if '--dry-run' in extra else ['--confirm']
        return subprocess.run([str(self.source/'bin/mercury'),'--update','--defer',*confirmation,*source_args,
            '--installed',str(self.current),'--workspace',str(self.source),'--bin-dir',str(self.w/'user-bin'),
            '--project',str(self.w),'--version','incoming',*extra],env=self.env,cwd=self.w,
            capture_output=True,text=True,timeout=30)
    def test_all_source_routes_install_without_executing_suites(self):
        for mode in ('explicit','configured','automatic'):
            with self.subTest(mode=mode):
                if mode!='explicit':
                    self.tearDown();self.setUp()
                p=self.update(mode)
                self.assertEqual(p.returncode,0,(p.stdout+p.stderr)[-6000:])
                self.assertFalse(self.marker.exists(),'--update executed a development suite')
                self.assertNotIn('SMOKE_START',p.stdout+p.stderr)
                self.assertIn('UPDATE_PACKAGE mode=source-export',p.stdout)
                self.assertEqual(self.current.resolve(),self.install/'versions/incoming')
                self.assertTrue((self.current/'.mercury-install-root').is_file())
                self.assertFalse((self.current/'notes').exists())
                self.assertFalse((self.current/'packaging/frozen-repo').exists())
                self.assertEqual((self.old/'old-file').read_text(),'previous version retained\n')
                self.assertEqual((self.source/'notes/operator/private.md').read_text(),'project context must stay local\n')
                if mode=='automatic':self.assertIn('SOURCE_DEFAULT',p.stdout)
    def test_dry_run_plans_preparation_without_tests(self):
        p=self.update('explicit','--dry-run')
        self.assertEqual(p.returncode,0,p.stdout+p.stderr)
        self.assertIn('package prepare',p.stdout)
        self.assertNotIn('package build',p.stdout)
        self.assertFalse(self.marker.exists());self.assertEqual(self.current.resolve(),self.old)
    def test_prepare_skips_suites_but_explicit_build_still_runs_them(self):
        out=self.w/'prepared';p=self.package('prepare',out)
        self.assertEqual(p.returncode,0,(p.stdout+p.stderr)[-4000:])
        self.assertIn('PREPARE PASS',p.stdout);self.assertNotIn('SMOKE_START',p.stdout)
        self.assertFalse(self.marker.exists());self.assertFalse((out/'notes').exists())
        built=self.w/'built';p=self.package('build',built)
        self.assertNotEqual(p.returncode,0);self.assertTrue(self.marker.exists(),(p.stdout+p.stderr)[-4000:])
        self.assertIn('DEVELOPMENT_SUITE_RAN',p.stdout);self.assertFalse(built.exists())
    def test_prepare_retains_coverage_link_and_leak_refusals(self):
        for hazard in ('unclassified','external-link','private-content'):
            with self.subTest(hazard=hazard):
                if hazard=='unclassified':bad=self.source/'unclassified.txt';bad.write_text('unexpected\n')
                elif hazard=='external-link':bad=self.source/'bin/escape';bad.symlink_to('/etc/hosts')
                else:bad=self.source/'templates/private.md';bad.write_text('# Mercury '+ 'wake inbox\n')
                out=self.w/hazard;p=self.package('prepare',out)
                self.assertNotEqual(p.returncode,0);self.assertFalse(out.exists());self.assertFalse(self.marker.exists())
                expected={'unclassified':'COVERAGE FAIL','external-link':'LINK_REJECT','private-content':'LEAK_SCAN FAIL'}[hazard]
                self.assertIn(expected,p.stdout+p.stderr)
                bad.unlink()
    def test_installation_checks_still_refuse_broken_source(self):
        (self.source/'bin/mercury-live').unlink()
        p=self.update()
        self.assertNotEqual(p.returncode,0)
        self.assertIn('PREPARE PASS',p.stdout)
        self.assertEqual(self.current.resolve(),self.old)
        self.assertFalse(self.marker.exists());self.assertFalse((self.install/'versions/incoming').exists())
    def test_prepare_refuses_an_incomplete_copy(self):
        shim=Path(self.env['HOME'])/'.local/bin/cp';shim.parent.mkdir(parents=True)
        shim.write_text('#!/bin/sh\ncase "$*" in *TRANSFER-SHEET.md*) exit 73;;esac\nexec /bin/cp "$@"\n')
        shim.chmod(0o755)
        out=self.w/'incomplete';p=self.package('prepare',out)
        self.assertNotEqual(p.returncode,0,(p.stdout+p.stderr)[-1500:])
        self.assertFalse(out.exists());self.assertFalse(self.marker.exists())
        self.assertIn('COPY_FAIL',p.stdout+p.stderr)

unittest.main()
