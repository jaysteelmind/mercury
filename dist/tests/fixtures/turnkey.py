"""Installer-owned service preparation; never changes real OS services."""
import os
import io
import json
from pathlib import Path
import subprocess
import shlex
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout
SOURCE=Path(sys.argv.pop(1)).resolve()
sys.path.insert(0,str(SOURCE/'packaging/cloud'))

class PrepareTests(unittest.TestCase):
    def test_minimal_perl_without_core_modules_is_prepared(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);bins=root/'bin';bins.mkdir()
            scripts={'uname':'printf Linux','id':'printf 0','perl':'exit 1',
                'apt-get':'if [ "$1" = install ]; then /bin/rm "$FIXTURE_BIN/perl"; /bin/ln -s "$REAL_PERL" "$FIXTURE_BIN/perl"; fi'}
            for name,body in scripts.items():
                file=bins/name;file.write_text('#!/bin/sh\n'+body+'\n');file.chmod(0o755)
            env={'PATH':str(bins),'HOME':str(root),'FIXTURE_BIN':str(bins),'REAL_PERL':shutil.which('perl')}
            command='. '+shlex.quote(str(SOURCE/'packaging/cloud/setup-tools.sh'))+'; mercury_setup_tools perl'
            result=subprocess.run(['/bin/bash','-c',command],env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertTrue((bins/'perl').is_symlink(),'minimal perl was mistaken for a complete core installation')
    def test_linux_prepares_linger_and_waits_for_user_bus(self):
        import provision
        calls=[];probes=0
        def runner(args,**kw):
            nonlocal probes
            calls.append(args)
            out='';rc=0
            if args[:3]==['loginctl','show-user',str(os.getuid())]:out='no\n' if calls.count(args)==1 else 'yes\n'
            if args[:3]==['systemctl','--user','show-environment']:
                probes+=1;rc=1 if probes<3 else 0
            return subprocess.CompletedProcess(args,rc,out,'')
        with patch.object(provision,'runtime_directory',return_value='/run/user/test'),patch.object(provision.time,'sleep'):
            provision.linux(runner)
        self.assertIn(['loginctl','enable-linger',str(os.getuid())],calls)
        self.assertGreaterEqual(probes,3)
        self.assertIn(['systemctl','start','user@'+str(os.getuid())+'.service'],calls)
    def test_denied_privilege_does_not_report_service_ready(self):
        import provision
        def runner(args,**kw):return subprocess.CompletedProcess(args,1,'','')
        with patch.object(provision,'authorize',side_effect=ValueError('permission denied')):
            with self.assertRaises(ValueError):provision.linux(runner)
    def test_existing_linux_setup_is_noninteractive(self):
        import provision
        calls=[]
        def runner(args,**kw):
            calls.append(args);return subprocess.CompletedProcess(args,0,'yes\n','')
        with patch.object(provision,'runtime_directory',return_value='/run/user/test'):
            provision.linux(runner)
        self.assertFalse(any('sudo' in a[0] or 'enable-linger' in a or 'start' in a for a in calls))
    def test_mac_setup_allows_normal_authorization(self):
        import provision
        calls=[]
        def runner(args,**kw):
            calls.append(args);return subprocess.CompletedProcess(args,1 if '-n' in args else 0,'','')
        with tempfile.TemporaryFile() as tty,patch.object(provision,'terminal',return_value=tty):
            provision.authorize(runner)
        self.assertEqual(calls,[['/usr/bin/sudo','-n','true'],['/usr/bin/sudo','-v']])
    def test_first_lock_creation_handles_macos_create_or_open_race(self):
        import local
        real_open=os.open
        def mac_open(path,flags,*args,**kwargs):
            if kwargs.get('dir_fd') is not None and flags&os.O_CREAT and not flags&os.O_EXCL:
                raise FileNotFoundError(2,'concurrent macOS create-or-open race')
            return real_open(path,flags,*args,**kwargs)
        with tempfile.TemporaryDirectory() as temporary,patch.object(local.os,'open',side_effect=mac_open):
            path=Path(temporary)/'worker.lock'
            with local.locked(path):self.assertTrue(path.exists())
            before=path.stat().st_ino
            with local.locked(path):self.assertEqual(path.stat().st_ino,before)
    def test_lock_refuses_symlink_and_preserves_target(self):
        import local
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);target=root/'target';target.write_text('keep')
            path=root/'worker.lock';path.symlink_to(target)
            with self.assertRaises(OSError):
                with local.locked(path):pass
            self.assertEqual(target.read_text(),'keep')
    def test_preparation_refuses_link_and_foreign_owner(self):
        import local
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);target=root/'target';target.mkdir(mode=0o755)
            link=root/'link';link.symlink_to(target,target_is_directory=True)
            with self.assertRaises((OSError,ValueError)):local.prepare_private_dir(link)
            self.assertEqual(target.stat().st_mode&0o777,0o755)
            uid=os.getuid()
            with patch.object(local.os,'getuid',return_value=uid+10000):
                with self.assertRaises(ValueError):local.prepare_private_dir(target)
            self.assertEqual(target.stat().st_mode&0o777,0o755)
    def test_preparation_uses_opened_directory_and_detects_replacement(self):
        import local
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);target=root/'target';target.mkdir(mode=0o755)
            outside=root/'outside';outside.mkdir(mode=0o755)
            sentinel=outside/'keep';sentinel.write_bytes(b'unchanged')
            original=target.stat();real_fchmod=os.fchmod
            def replaced(fd,mode):
                self.assertEqual((os.fstat(fd).st_dev,os.fstat(fd).st_ino),(original.st_dev,original.st_ino))
                target.rename(root/'held');target.symlink_to(outside,target_is_directory=True)
                real_fchmod(fd,mode)
            with patch.object(local.os,'fchmod',side_effect=replaced):
                with self.assertRaises((OSError,ValueError)):local.prepare_private_dir(target)
            self.assertEqual(outside.stat().st_mode&0o777,0o755)
            self.assertEqual(sentinel.read_bytes(),b'unchanged')
    def test_ordinary_private_dir_remains_strict(self):
        import local
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'state';path.mkdir(mode=0o755)
            with self.assertRaises(ValueError):local.private_dir(path)
            self.assertEqual(path.stat().st_mode&0o777,0o755)
    def test_no_terminal_has_clear_error(self):
        import provision
        def runner(args,**kw):return subprocess.CompletedProcess(args,1,'','')
        with patch.object(provision,'terminal',side_effect=OSError):
            with self.assertRaisesRegex(ValueError,'administrator'):provision.authorize(runner)

class SetupRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='mercury-setup-recovery-')
        self.root=Path(self.tmp.name);self.config=self.root/'cloud.json'
        self.config.write_bytes(b'credential sentinel');self.config.chmod(0o600)
        self.state=self.root/'state';self.state.mkdir(mode=0o700)
        self.profile=self.root/'lab.json'
        self.profile.write_text(json.dumps({'schema':'mercury-cloud-lab-v1','managed':True,
            'endpoint':'https://example.invalid','sources':[{'kind':'audit'}],
            'lab_id':'a'*32,'token':'a'*32+'.'+'b'*64}));self.profile.chmod(0o600)
        (self.state/'state.json').write_bytes(b'{"checkpoint":"preserved"}')
        (self.state/'state.json').chmod(0o600)
    def tearDown(self):self.tmp.cleanup()
    def invoke(self,command,install):
        import worker,managed,background
        args=['worker','--config',str(self.config),'--state',str(self.state),'--profile',str(self.profile),command]
        output=io.StringIO()
        with patch.object(sys,'argv',args),patch.object(managed,'activate',return_value={'status':'managed'}) as activate, \
             patch.object(background,'install',side_effect=install), \
             patch.object(worker,'configuration',return_value={'endpoint':'https://example.invalid','device_id':'test'}), \
             patch.object(managed,'policy',return_value=None),redirect_stdout(output):
            worker.main()
        return output.getvalue(),activate.call_count
    def unavailable(self,*args,**kwargs):
        import provision
        def runner(args,**kwargs):return subprocess.CompletedProcess(args,1)
        with patch.object(provision,'terminal',side_effect=OSError(6,'no controlling terminal')):
            provision.authorize(runner)
    def test_missing_terminal_is_durable_and_status_reports_setup_pending(self):
        with self.assertRaises(ValueError):self.invoke('activate-lab',self.unavailable)
        pending=self.state/'setup.json'
        self.assertTrue(pending.exists(),'authorization failure must retain a setup request')
        value=json.loads(pending.read_text())
        self.assertEqual(value['status'],'authorization-required')
        self.assertEqual(value['app'],str(SOURCE))
        self.assertEqual(pending.stat().st_mode&0o777,0o600)
        status,_=self.invoke('status',lambda *a,**k:self.fail('status installed a service'))
        self.assertEqual(json.loads(status)['setup']['status'],'authorization-required')
        self.assertEqual(self.config.read_bytes(),b'credential sentinel')
        self.assertEqual((self.state/'state.json').read_bytes(),b'{"checkpoint":"preserved"}')
    def test_foreground_completion_clears_only_setup_request(self):
        with self.assertRaises(ValueError):self.invoke('activate-lab',self.unavailable)
        output,count=self.invoke('complete-setup',lambda *a,**k:None)
        self.assertEqual(count,1)
        self.assertFalse((self.state/'setup.json').exists())
        self.assertEqual(self.config.read_bytes(),b'credential sentinel')
        self.assertEqual((self.state/'state.json').read_bytes(),b'{"checkpoint":"preserved"}')
    def test_completion_refuses_request_from_another_app_before_activation(self):
        from local import atomic
        with self.assertRaises(ValueError):self.invoke('activate-lab',self.unavailable)
        value=json.loads((self.state/'setup.json').read_text());value['app']='/different/app'
        atomic(self.state/'setup.json',json.dumps(value).encode())
        with self.assertRaisesRegex(ValueError,'another app'):self.invoke('complete-setup',lambda *a,**k:None)
        self.assertTrue((self.state/'setup.json').exists())
    def test_completion_refuses_changed_profile(self):
        with self.assertRaises(ValueError):self.invoke('activate-lab',self.unavailable)
        value=json.loads(self.profile.read_text());value['endpoint']='https://changed.invalid'
        self.profile.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError,'profile changed'):
            self.invoke('complete-setup',lambda *a,**k:self.fail('changed profile activated'))
    def test_denied_completion_preserves_pending_request(self):
        with self.assertRaises(ValueError):self.invoke('activate-lab',self.unavailable)
        before=(self.state/'setup.json').read_bytes()
        with self.assertRaisesRegex(ValueError,'denied'):
            self.invoke('complete-setup',lambda *a,**k:(_ for _ in ()).throw(ValueError('administrator authorization denied')))
        self.assertEqual((self.state/'setup.json').read_bytes(),before)
    def test_missing_pending_request_is_a_noop(self):
        output,count=self.invoke('complete-setup',lambda *a,**k:self.fail('unexpected install'))
        self.assertEqual(count,0)
        self.assertIn('no pending',output.lower())

if __name__=='__main__':unittest.main()
