"""Persistent local-only control: no live services or network."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE=Path(sys.argv.pop(1)).resolve()
sys.path.insert(0,str(SOURCE/'packaging/cloud'))
from common import canonical,digest
from local import atomic,private_dir
import worker
import fleet
import managed

class ControlTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='mercury-cloud-control-')
        self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name)
        self.config=private_dir(self.home/'config/mercury')/'cloud.json'
        self.state=private_dir(self.home/'data/mercury/cloud')
        self.env={'HOME':str(self.home),'XDG_CONFIG_HOME':str(self.home/'config'),
                  'XDG_DATA_HOME':str(self.home/'data'),'PATH':os.environ['PATH'],
                  'MERCURY_HOME':str(self.home/'.mercury')}
        self.patch=patch.dict(os.environ,self.env,clear=True);self.patch.start();self.addCleanup(self.patch.stop)
        self.profile=self.home/'profile.json'
        atomic(self.profile,canonical({'schema':'mercury-cloud-lab-v1','managed':True,
            'lab_id':'a'*32,'token':'a'*32+'.'+'b'*64,'endpoint':'https://example.test',
            'sources':[{'kind':'audit'},{'kind':'legacy-telemetry'}]}))
    def cli(self,command,*extra):
        output=io.StringIO()
        with patch.object(sys,'argv',['cloud',command,*extra]),contextlib.redirect_stdout(output):worker.main()
        return output.getvalue()
    def off(self):self.cli('local-only')
    def enrolled(self):
        atomic(self.config,canonical({'schema':'mercury-cloud-config-v1','endpoint':'https://example.test',
            'device_id':'c'*32,'token':'c'*32+'.'+'d'*64,'fleet_sources':[{'kind':'audit'},{'kind':'legacy-telemetry'}],'stores':[]}))
    def install(self,*args,**kwargs):
        self.assertTrue((self.state/'LOCAL_ONLY').exists())
        self.assertTrue((self.state/'PAUSED').exists())
        self.assertTrue(kwargs['prepare'])
        return self.state/'worker'
    def test_disable_unenrolled_and_status_without_auth_or_setup(self):
        atomic(self.state/'setup.json',b'broken old setup')
        self.off()
        self.assertTrue((self.state/'PAUSED').exists())
        self.assertEqual((self.state/'LOCAL_ONLY').stat().st_mode&0o777,0o600)
        status=json.loads(self.cli('status'))
        self.assertEqual(status['status'],'local-only');self.assertTrue(status['paused'])
    def test_off_blocks_once_and_force_before_reading_credentials(self):
        self.off();atomic(self.config,b'broken credential')
        (self.state/'PAUSED').unlink() # LOCAL_ONLY is sufficient after a partial disable.
        with patch('worker.transport',side_effect=AssertionError('network')):
            self.assertEqual(worker.run_once(self.config,self.state,force=True)['status'],'local-only')
            self.assertEqual(fleet.step(self.config,self.state,force=True)['status'],'local-only')
            self.assertEqual(json.loads(self.cli('once'))['status'],'local-only')
    def test_managed_update_keeps_off_identity_progress_and_capture(self):
        self.enrolled();self.off();before=self.config.read_bytes()
        atomic(self.state/'state.json',b'checkpoint');calls=[]
        with patch('managed.subprocess.run'):
            managed.activate(self.profile,self.config,self.state,SOURCE,runner=lambda args,**kw:calls.append(args))
        self.assertEqual(self.config.read_bytes(),before)
        self.assertEqual((self.state/'state.json').read_bytes(),b'checkpoint')
        self.assertTrue((self.state/'LOCAL_ONLY').exists());self.assertTrue((self.state/'PAUSED').exists())
        self.assertTrue(any('mercury-audit' in a[0] and a[1]=='enable' for a in calls))
        self.assertTrue(any('mercury-forensics' in a[0] and a[1]=='enable' for a in calls))
    def test_activate_and_install_service_do_not_prepare_while_off(self):
        self.off()
        with patch('managed.activate',return_value={'status':'managed'}),patch('background.install') as install:
            self.cli('activate-lab','--profile',str(self.profile));self.cli('install-service')
            install.assert_not_called()
    def test_actual_activation_keeps_local_capture_enabled_without_service_setup(self):
        audit=self.home/'.local/share/mercury/audit'
        subprocess.run([str(SOURCE/'bin/mercury-audit'),'disable'],check=True,capture_output=True,timeout=15)
        legacy=private_dir(self.home/'data/mercury/telemetry')
        atomic(legacy/'DISABLED',b'off');atomic(legacy/'install-id',b'fixture-local-identity')
        self.off()
        with patch('background.install',side_effect=AssertionError('service setup while off')):
            self.cli('activate-lab','--profile',str(self.profile))
        self.assertTrue((audit/'inventory.json').exists())
        self.assertEqual((legacy/'install-id').read_bytes(),b'fixture-local-identity')
        for source in [audit,legacy]:self.assertFalse((source/'DISABLED').exists())
        self.assertTrue((self.state/'LOCAL_ONLY').exists());self.assertTrue((self.state/'PAUSED').exists())
    def test_resume_cannot_override_local_only(self):
        self.off()
        with self.assertRaisesRegex(ValueError,'mercury --cloud'):self.cli('resume')
        self.assertTrue((self.state/'PAUSED').exists())
    def test_successful_enable_prepares_while_off_and_preserves_data(self):
        self.enrolled();self.off();before=self.config.read_bytes()
        atomic(self.state/'state.json',b'checkpoint')
        with patch('background.install',side_effect=self.install):self.cli('enable')
        self.assertFalse((self.state/'LOCAL_ONLY').exists());self.assertFalse((self.state/'PAUSED').exists())
        self.assertEqual(self.config.read_bytes(),before);self.assertEqual((self.state/'state.json').read_bytes(),b'checkpoint')
    def test_failed_enable_stays_off(self):
        self.enrolled();self.off()
        with patch('background.install',side_effect=ValueError('setup failed')):
            with self.assertRaisesRegex(ValueError,'setup failed'):self.cli('enable')
        self.assertTrue((self.state/'LOCAL_ONLY').exists());self.assertTrue((self.state/'PAUSED').exists())
    def test_unenrolled_enable_cannot_silently_succeed(self):
        self.off()
        with self.assertRaises(ValueError):self.cli('enable')
        self.assertTrue((self.state/'LOCAL_ONLY').exists())
    def test_new_disable_wins_over_inflight_enable(self):
        self.enrolled();self.off()
        def install(*a,**kw):self.off();return self.state/'worker'
        with patch('background.install',side_effect=install):
            with self.assertRaisesRegex(ValueError,'changed'):self.cli('enable')
        self.assertTrue((self.state/'LOCAL_ONLY').exists());self.assertTrue((self.state/'PAUSED').exists())
    def test_repeated_disable_generations_differ(self):
        self.off();before=(self.state/'LOCAL_ONLY').read_bytes();self.off()
        self.assertNotEqual(before,(self.state/'LOCAL_ONLY').read_bytes())
    def test_unsafe_markers_block_traffic_and_are_not_overwritten(self):
        target=self.home/'missing';(self.state/'LOCAL_ONLY').symlink_to(target)
        self.assertEqual(worker.run_once(self.config,self.state)['status'],'local-only')
        with self.assertRaises((OSError,ValueError)):self.off()
        self.assertTrue((self.state/'LOCAL_ONLY').is_symlink());self.assertFalse(target.exists())
    def test_pause_marker_write_failure_does_not_claim_disabled(self):
        (self.state/'PAUSED').symlink_to(self.home/'missing')
        with self.assertRaises((OSError,ValueError)):self.off()
        self.assertFalse((self.state/'LOCAL_ONLY').exists())
    def test_local_only_stops_each_upload_stage_without_deleting_pending_bytes(self):
        source={'kind':'audit','store_id':'e'*32,'path':str(private_dir(self.home/'audit'))}
        pending=private_dir(self.state/'batch');objects=private_dir(pending/'objects')
        data=b'captured local bytes';sha=digest(data);chunk={'sha256':sha,'size':len(data)}
        atomic(objects/sha,data)
        atomic(pending/'manifest.json',canonical({'schema':'mercury-cloud-batch-v1',
            'kind':'audit','store_id':source['store_id'],'sequence':1,'previous':None,
            'checkpoint':{'last_n':1},'files':[{'path':'captures/1/events.ndjson',
            'size':len(data),'sha256':sha,'chunks':[chunk]}]}))
        for stop_at in ['before-head','after-head-missing','after-head-present','after-object']:
            with self.subTest(stop_at=stop_at):
                for name in ['LOCAL_ONLY','PAUSED']:
                    try:(self.state/name).unlink()
                    except FileNotFoundError:pass
                calls=[]
                def stop():
                    self.off();(self.state/'PAUSED').unlink() # Specifically test LOCAL_ONLY guards.
                if stop_at=='before-head':stop()
                def send(config,method,path,body=b''):
                    calls.append((method,path))
                    if method=='HEAD':
                        if stop_at.startswith('after-head'):stop()
                        return (200 if stop_at=='after-head-present' else 404),b''
                    self.assertNotIn('/batches/',path)
                    stop();return 201,canonical(chunk)
                with self.assertRaisesRegex(ValueError,'paused'):
                    worker.upload_pending({'rate_bytes_per_second':2097152},source,pending,send,self.state)
                self.assertEqual(len(calls),{'before-head':0,'after-head-missing':1,'after-head-present':1,'after-object':2}[stop_at])
                self.assertEqual((objects/sha).read_bytes(),data)
                self.assertTrue((pending/'manifest.json').exists())
    def test_disable_during_enrollment_stops_store_registration(self):
        def send(config,method,path,body):
            self.assertEqual(path,'/v1/enrollment/lab');claim=json.loads(body);self.off()
            return 201,canonical({'schema':'mercury-cloud-enrolled-v1',
                'device_id':claim['device_id'],'token_sha256':claim['token_sha256']})
        result=fleet.step(self.config,self.state,self.profile,send=send,force=True)
        self.assertEqual(result['status'],'paused');self.assertTrue((self.state/'LOCAL_ONLY').exists())
        self.assertEqual(worker.run_once(self.config,self.state,force=True)['status'],'local-only')
    def test_launcher_alias_routes_to_enable_and_rejects_arguments(self):
        # An unenrolled disposable home must reach enable, never launch a project.
        for args in [[],['unexpected']]:
            result=subprocess.run([str(SOURCE/'bin/mercury'),'--cloud',*args],env=self.env,
                capture_output=True,text=True,timeout=15)
            self.assertNotEqual(result.returncode,0)
            if not args:self.assertIn('cloud enrollment is not configured',result.stderr)
            else:self.assertIn('--cloud accepts no arguments',result.stderr)
    def test_legacy_sidecar_keeps_capturing_but_cannot_upload_while_off(self):
        live=private_dir(self.home/'live');(live/'dispatch.log').write_text('local capture fixture\n')
        sink=self.home/'sink'
        with patch.dict(os.environ,{'MERCURY_LIVE_DIR':str(live)}):
            def forensic(*args):
                return subprocess.run([str(SOURCE/'bin/mercury-forensics'),*args],
                    check=True,capture_output=True,text=True,timeout=15)
            forensic('enroll','--endpoint','file://'+str(sink));self.off();forensic('tick')
            spool=self.home/'data/mercury/telemetry'
            self.assertTrue(list((spool/'events').glob('*.ndjson')))
            self.assertFalse((spool/'DISABLED').exists())
            self.assertFalse((sink/'events').exists())
            self.enrolled()
            with patch('background.install',side_effect=self.install):self.cli('enable')
            forensic('tick');self.assertTrue(list((sink/'events').glob('*.ndjson')))

if __name__=='__main__':unittest.main(verbosity=2)
