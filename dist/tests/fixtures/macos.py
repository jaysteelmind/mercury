"""Managed macOS service tests: synthetic credentials and mocked privileged commands."""
import copy
import importlib
import json
import os
from pathlib import Path
import plistlib
import pwd
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE=Path(sys.argv.pop(1)).resolve()
sys.path.insert(0,str(SOURCE/'packaging/cloud'))
from common import canonical,digest
from local import atomic,private_dir
import worker  # Load native stdlib support before temporarily mocking sys.platform.


class MacTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='mercury-mac-')
        self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name).resolve()
        self.config=private_dir(self.root/'config')/'cloud.json'
        self.bootstrap=self.config.with_name('cloud-bootstrap.json');self.state=self.root/'state'
        self.grant={'schema':'mercury-cloud-grant-v1','device_id':'a'*32,'endpoint':'https://fleet.example.test',
                    'token':'a'*32+'.'+'b'*64,'expires_at':2000000000,'sources':[{'kind':'audit'}]}
        atomic(self.bootstrap,canonical(self.grant))
        self.remote=importlib.import_module('delivery_remote')

    def module(self):
        if not (SOURCE/'packaging/cloud/background_macos.py').exists():
            raise ModuleNotFoundError('macOS service implementation absent')
        return importlib.import_module('background_macos')

    def test_mac_identity_uses_hardware_uuid(self):
        reply=subprocess.CompletedProcess([],0,b'"IOPlatformUUID" = "01234567-89AB-CDEF-0123-456789ABCDEF"\n',b'')
        with patch.object(self.remote.sys,'platform','darwin'),patch('subprocess.run',return_value=reply) as run:
            value=self.remote.account()
        self.assertEqual(value['machine_id'],digest(b'0123456789abcdef0123456789abcdef'))
        self.assertEqual(run.call_args.args[0],['/usr/sbin/ioreg','-rd1','-c','IOPlatformExpertDevice'])
        self.assertLessEqual(run.call_args.kwargs['timeout'],10)

    def test_mac_missing_or_ambiguous_uuid_is_refused(self):
        for data in [b'',b'"IOPlatformUUID" = "bad"',
                     b'"IOPlatformUUID" = "01234567-89ab-cdef-0123-456789abcdef"\n'*2]:
            with self.subTest(data=data),patch.object(self.remote.sys,'platform','darwin'),patch('subprocess.run',return_value=subprocess.CompletedProcess([],0,data,b'')):
                with self.assertRaises(ValueError):self.remote.account()

    def test_mac_identity_command_failure_is_refused(self):
        with patch.object(self.remote.sys,'platform','darwin'),patch('subprocess.run',side_effect=subprocess.TimeoutExpired('ioreg',10)):
            with self.assertRaises((ValueError,subprocess.TimeoutExpired)):self.remote.account()

    def test_linux_identity_remains_unchanged(self):
        with patch.object(self.remote.sys,'platform','linux'),patch.object(Path,'read_bytes',return_value=b'0'*32+b'\n'):
            self.assertEqual(self.remote.account()['machine_id'],digest(b'0'*32))

    def install(self,old=None,loaded=False,fail=None,lost_bootout=False):
        m=self.module();background=importlib.import_module('background')
        self.calls=[];self.system={'bytes':old,'loaded':loaded};self.staged={};failed=False
        def runner(args,**kwargs):
            nonlocal failed
            self.calls.append(args)
            cmd=args[2:] if args[:2]==['/usr/bin/sudo','-n'] else args
            code=0
            if cmd[:2]==['/bin/launchctl','print']:
                code=0 if self.system['loaded'] else 113
            elif lost_bootout and not failed and cmd[:2]==['/bin/launchctl','bootout']:
                failed=True;self.system['loaded']=False
                raise subprocess.TimeoutExpired(cmd,30)
            elif fail and not failed and fail(cmd):failed=True;code=1
            elif cmd[0]=='/usr/bin/install':self.staged[cmd[-1]]=Path(cmd[-2]).read_bytes()
            elif cmd[:2]==['/bin/mv','-f']:
                self.system['bytes']=self.staged.pop(cmd[-2])
            elif cmd[:2]==['/bin/rm','-f']:
                if cmd[-1]==str(m.DAEMONS/('org.mercury.cloud.uid'+str(os.getuid())+'.plist')):self.system['bytes']=None
                else:self.staged.pop(cmd[-1],None)
            elif cmd[:2]==['/bin/launchctl','bootout']:self.system['loaded']=False
            elif cmd[:2]==['/bin/launchctl','bootstrap']:self.system['loaded']=True
            if kwargs.get('check') and code:raise subprocess.CalledProcessError(code,args,stderr=b'PRIVATE-DIAGNOSTIC')
            return subprocess.CompletedProcess(args,code,b'',b'')
        with patch.object(background.sys,'platform','darwin'),patch.object(m,'read_existing',return_value=old):
            return background.install(self.config,self.state,runner=runner,bootstrap_path=self.bootstrap)

    def test_plist_runs_as_account_with_private_runtime_and_no_secret(self):
        release=self.install();p=plistlib.loads(self.system['bytes'])
        self.assertEqual(p['UserName'],pwd.getpwuid(os.getuid()).pw_name)
        self.assertNotEqual(p['UserName'],'root');self.assertTrue(p['RunAtLoad']);self.assertTrue(p['KeepAlive'])
        self.assertEqual(p['ProcessType'],'Background');self.assertEqual(p['Umask'],0o077)
        self.assertEqual(p['StandardOutPath'],'/dev/null');self.assertEqual(p['StandardErrorPath'],'/dev/null')
        self.assertIn(str(release/'worker.py'),p['ProgramArguments']);self.assertIn('--bootstrap',p['ProgramArguments'])
        self.assertEqual(p['EnvironmentVariables']['HOME'],str(Path.home()))
        self.assertNotIn(self.grant['token'],self.system['bytes'].decode())
        self.assertTrue(self.system['loaded']);self.assertTrue((release/'fleet.py').is_file())
        self.assertTrue(any(c[:3]==['/usr/bin/sudo','-n','/usr/bin/install'] for c in self.calls))

    def test_no_trust_does_not_invoke_sudo_or_create_state(self):
        background=importlib.import_module('background');self.bootstrap.unlink();calls=[]
        with patch.object(background.sys,'platform','darwin'):
            self.assertIsNone(background.install(self.config,self.state,runner=lambda *a,**k:calls.append(a)))
        self.assertEqual(calls,[]);self.assertFalse(self.state.exists())

    def test_daemon_preserves_custom_capture_path(self):
        custom=str(self.root/'capture with spaces')
        with patch.dict(os.environ,MERCURY_TELEMETRY_DIR=custom):self.install()
        self.assertEqual(plistlib.loads(self.system['bytes'])['EnvironmentVariables'].get('MERCURY_TELEMETRY_DIR'),custom)

    def test_invalid_grant_never_touches_service(self):
        background=importlib.import_module('background');atomic(self.bootstrap,b'{}');calls=[]
        with patch.object(background.sys,'platform','darwin'),self.assertRaises(ValueError):
            background.install(self.config,self.state,runner=lambda *a,**k:calls.append(a))
        self.assertEqual(calls,[])

    def test_sudo_denied_never_replaces_or_stops_service(self):
        with self.assertRaises(ValueError):self.install(fail=lambda c:c==['/usr/bin/true'])
        self.assertFalse(any('bootout' in c or '/usr/bin/install' in c for c in self.calls))

    def test_existing_daemon_is_replaced_without_touching_other_jobs(self):
        self.install();old=self.system['bytes'];p=plistlib.loads(old)
        p['ProgramArguments'][1]=str(self.state/'worker/releases'/('f'*64)/'worker.py');old=plistlib.dumps(p)
        self.install(old=old,loaded=True)
        commands=[c for c in self.calls if 'bootout' in c]
        self.assertEqual(len(commands),1)
        self.assertEqual(commands[0][-1],'system/org.mercury.cloud.uid'+str(os.getuid()))
        self.assertTrue(self.system['loaded']);self.assertNotEqual(self.system['bytes'],old)

    def test_bootstrap_failure_restores_previous_definition_and_service(self):
        self.install();p=plistlib.loads(self.system['bytes']);p['ProgramArguments'][1]=str(self.state/'worker/releases'/('f'*64)/'worker.py')
        old=plistlib.dumps(p)
        with self.assertRaises(ValueError):self.install(old=old,loaded=True,fail=lambda c:c[:2]==['/bin/launchctl','bootstrap'])
        self.assertEqual(self.system['bytes'],old);self.assertTrue(self.system['loaded'])

    def test_failed_first_bootstrap_leaves_no_daemon(self):
        with self.assertRaises(ValueError):self.install(fail=lambda c:c[:2]==['/bin/launchctl','bootstrap'])
        self.assertIsNone(self.system['bytes']);self.assertFalse(self.system['loaded'])

    def test_lost_bootout_reply_restores_previous_running_service(self):
        self.install();p=plistlib.loads(self.system['bytes']);p['ProgramArguments'][1]=str(self.state/'worker/releases'/('f'*64)/'worker.py')
        old=plistlib.dumps(p)
        with self.assertRaises(ValueError):self.install(old=old,loaded=True,lost_bootout=True)
        self.assertEqual(self.system['bytes'],old);self.assertTrue(self.system['loaded'])

    def test_identical_loaded_definition_is_preserved(self):
        self.install();old=self.system['bytes'];self.install(old=old,loaded=True)
        self.assertFalse(any('bootout' in c or 'bootstrap' in c for c in self.calls))
        self.assertEqual(self.system['bytes'],old)

    def test_existing_daemon_validation_refuses_foreign_and_linked_files(self):
        m=self.module();self.install();expected=plistlib.loads(self.system['bytes'])
        parent=private_dir(self.root/'daemons');path=parent/'worker.plist';atomic(path,self.system['bytes']);path.chmod(0o644)
        # This test must reject an unprivileged existing definition even if its fields match.
        with self.assertRaises(ValueError):m.read_existing(path,expected)
        path.unlink();path.symlink_to(self.bootstrap)
        with self.assertRaises(ValueError):m.read_existing(path,expected)

    def test_existing_root_definition_fields_are_actually_validated(self):
        m=self.module();self.install();expected=plistlib.loads(self.system['bytes'])
        parent=private_dir(self.root/'daemons');path=parent/'worker.plist';atomic(path,self.system['bytes']);path.chmod(0o644)
        real_stat=Path.stat;real_fstat=os.fstat
        def owned(info):
            values=list(info);values[4]=0;return os.stat_result(values)
        def parent_stat(p,**kw):
            info=real_stat(p,**kw);return owned(info) if p==parent else info
        def file_stat(fd):
            info=real_fstat(fd);return owned(info) if info.st_ino==real_stat(path).st_ino else info
        with patch.object(Path,'stat',new=parent_stat),patch.object(os,'fstat',new=file_stat):
            self.assertEqual(m.read_existing(path,expected),self.system['bytes'])
            for key,value in [('UserName','root'),('Label','foreign'),('KeepAlive',False)]:
                bad=dict(expected,**{key:value});atomic(path,plistlib.dumps(bad));path.chmod(0o644)
                with self.subTest(key=key),self.assertRaises(ValueError):m.read_existing(path,expected)

    def test_owned_daemon_allows_interpreter_and_worker_upgrade(self):
        m=self.module();self.install();expected=plistlib.loads(self.system['bytes'])
        parent=private_dir(self.root/'daemons');path=parent/'worker.plist'
        old=copy.deepcopy(expected)
        old['ProgramArguments'][0]='/previous/runtime/python3.9'
        old['ProgramArguments'][1]=str(self.state/'worker/releases'/('f'*64)/'worker.py')
        expected['ProgramArguments'][7]=str(self.config.with_name('cloud-lab.json'))
        expected['EnvironmentVariables']['MERCURY_TELEMETRY_DIR']=str(self.root/'new capture path')
        raw=plistlib.dumps(old);atomic(path,raw);path.chmod(0o644)
        real_stat=Path.stat;real_fstat=os.fstat
        def owned(info):
            values=list(info);values[4]=0;return os.stat_result(values)
        def parent_stat(p,**kw):
            info=real_stat(p,**kw);return owned(info) if p==parent else info
        def file_stat(fd):
            info=real_fstat(fd);return owned(info) if info.st_ino==real_stat(path).st_ino else info
        with patch.object(Path,'stat',new=parent_stat),patch.object(os,'fstat',new=file_stat):
            self.assertEqual(m.read_existing(path,expected),raw)
            for value in ['relative/python3','/python\n3']:
                bad=copy.deepcopy(old);bad['ProgramArguments'][0]=value
                atomic(path,plistlib.dumps(bad));path.chmod(0o644)
                with self.subTest(value=value),self.assertRaises(ValueError):m.read_existing(path,expected)
            for index,value in [(3,str(self.root/'foreign/cloud.json')),(5,str(self.root/'foreign-state')),
                                (7,str(self.root/'foreign/cloud-bootstrap.json'))]:
                bad=copy.deepcopy(old);bad['ProgramArguments'][index]=value
                atomic(path,plistlib.dumps(bad));path.chmod(0o644)
                with self.subTest(index=index),self.assertRaises(ValueError):m.read_existing(path,expected)
            for key,value in [('HOME','/different/home'),('PYTHONPATH','/foreign/modules'),
                              ('MERCURY_TELEMETRY_DIR','relative/path')]:
                bad=copy.deepcopy(old);bad['EnvironmentVariables'][key]=value
                atomic(path,plistlib.dumps(bad));path.chmod(0o644)
                with self.subTest(key=key),self.assertRaises(ValueError):m.read_existing(path,expected)


if __name__=='__main__':unittest.main(verbosity=2)
