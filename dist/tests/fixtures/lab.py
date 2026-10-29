"""Reusable lab enrollment and visible managed activation in isolated homes."""
import copy
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

SOURCE=Path(sys.argv.pop(1)).resolve()
sys.path.insert(0,str(SOURCE/'packaging/cloud'))
from common import canonical,digest
from local import atomic,private_dir
from service import Application

class Registry:
    def __init__(self):
        self.rows={}; self.labs={}; self.lock=threading.Lock()
    def device(self,key):
        with self.lock: return copy.deepcopy(self.rows.get(key))
    def lab(self,key):
        with self.lock: return copy.deepcopy(self.labs.get(key))
    def register_lab(self,key,value,previous):
        with self.lock:
            if self.labs.get(key)!=previous: raise ValueError('registry changed')
            self.labs[key]=copy.deepcopy(value)
    def replace_device(self,key,previous,value):
        with self.lock:
            if self.rows.get(key)!=previous:return False
            self.rows[key]=copy.deepcopy(value);return True

class LabCase(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='mercury-lab-')
        self.root=Path(self.temp.name);self.home=private_dir(self.root/'home')
        self.config=private_dir(self.home/'.config/mercury')/'cloud.json'
        self.bootstrap=self.config.with_name('cloud-bootstrap.json');self.state=self.home/'.local/share/mercury/cloud'
        self.registry=Registry();self.app=Application(self.registry)
        self.sources=[{'kind':'audit'},{'kind':'legacy-telemetry'}]
        self.endpoint='https://lab.example.test'
        self.env=patch.dict(os.environ,{'HOME':str(self.home),'XDG_CONFIG_HOME':str(self.home/'.config'),
            'XDG_DATA_HOME':str(self.home/'.local/share'),'MERCURY_AUDIT_STORE':str(self.home/'audit'),
            'MERCURY_HOME':str(self.home/'.mercury'),'MERCURY_COLLAB':'','MERCURY_REPO':str(self.home),
            'MERCURY_HOME_RESOLVED':str(self.home/'.mercury'),'MERCURY_WORKFLOW':'0','MERCURY_AGENT':''})
        self.env.start()
    def tearDown(self):self.env.stop();self.temp.cleanup()
    def grant(self):
        from admin import issue_lab
        return issue_lab(self.registry,self.endpoint,self.sources,self.bootstrap)
    def send(self,config,method,path,body=b''):
        codes=[]
        environ={'REQUEST_METHOD':method,'PATH_INFO':path,'QUERY_STRING':'','CONTENT_LENGTH':str(len(body)),
                 'wsgi.input':io.BytesIO(body),'HTTP_AUTHORIZATION':'Bearer '+config['token']}
        data=b''.join(self.app(environ,lambda s,h:codes.append(int(s.split()[0]))))
        return codes[0],data
    def claim(self,device='c'*32,secret='d'*64,grant=None):
        value=grant or json.loads(self.bootstrap.read_bytes())
        return self.send(value,'PUT','/v1/enrollment/lab',canonical({
            'schema':'mercury-cloud-lab-claim-v1','device_id':device,'token_sha256':digest(secret.encode())}))
    def step(self,send=None):
        from fleet import step
        return step(self.config,self.state,self.bootstrap,send=send or self.send,force=True)
class LabTests(LabCase):
    def test_lab_issue_is_private_idempotent_hash_only_and_revocation_sticky(self):
        lab=self.grant();raw=self.bootstrap.read_bytes()
        self.assertEqual(lab,self.grant());self.assertEqual(raw,self.bootstrap.read_bytes())
        self.assertEqual(self.bootstrap.stat().st_mode&0o777,0o600)
        self.assertNotIn(json.loads(raw)['token'],json.dumps(self.registry.labs))
        self.registry.labs[lab]['enabled']=False
        with self.assertRaises(ValueError):self.grant()
    def test_many_unique_devices_from_one_nonexpiring_lab_grant(self):
        lab=self.grant()
        with patch('enrollment.time.time',return_value=9999999999),ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(lambda n:self.claim(format(n,'032x'))[0],range(16)))
        self.assertEqual(results,[201]*16);self.assertEqual(len(self.registry.rows),16)
        self.assertTrue(all(r['lab_id']==lab for r in self.registry.rows.values()))
    def test_same_claim_concurrent_retry_is_idempotent(self):
        self.grant()
        with ThreadPoolExecutor(max_workers=8) as pool:results=list(pool.map(lambda n:self.claim()[0],range(8)))
        self.assertEqual(results.count(201),1);self.assertEqual(results.count(200),7)
        self.assertEqual(self.claim(secret='e'*64)[0],409)
    def test_revoked_lab_cannot_enroll_and_revoked_device_cannot_reactivate(self):
        lab=self.grant();self.assertEqual(self.claim()[0],201)
        self.registry.rows['c'*32]['enabled']=False
        self.assertEqual(self.claim()[0],401)
        self.registry.labs[lab]['enabled']=False
        self.assertEqual(self.claim('f'*32)[0],401)
    def test_grant_cannot_upload_or_add_stores_and_device_cannot_enroll(self):
        self.grant();value=json.loads(self.bootstrap.read_bytes())
        self.assertEqual(self.send(value,'PUT','/v1/enrollment/stores',canonical({'stores':[]}))[0],401)
        self.assertEqual(self.send(value,'PUT','/v1/stores/audit/store/objects/'+digest(b'x'),b'x')[0],401)
        self.assertEqual(self.claim()[0],201)
        self.assertEqual(self.claim('e'*32,grant={'token':'c'*32+'.'+'d'*64})[0],401)
    def test_device_hash_must_differ_from_lab_secret(self):
        self.grant();secret=json.loads(self.bootstrap.read_bytes())['token'].split('.')[1]
        self.assertEqual(self.claim(secret=secret)[0],400)
    def test_pending_identity_survives_offline_and_lost_ack(self):
        self.grant()
        def offline(*args):raise OSError('offline')
        self.assertEqual(self.step(offline)['status'],'retrying')
        pending=self.config.with_name('cloud.json.pending').read_bytes()
        def lost(*args):self.send(*args);raise OSError('lost')
        self.assertEqual(self.step(lost)['status'],'retrying')
        self.assertEqual(self.config.with_name('cloud.json.pending').read_bytes(),pending)
        before=copy.deepcopy(self.registry.rows)
        self.assertEqual(self.step()['status'],'enrolled');self.assertEqual(before,self.registry.rows)
        config=json.loads(self.config.read_bytes());grant=json.loads(self.bootstrap.read_bytes())
        self.assertNotEqual(config['device_id'],grant['lab_id']);self.assertNotEqual(config['token'],grant['token'])
    def test_two_installations_get_different_credentials(self):
        self.grant();self.step();first=json.loads(self.config.read_bytes())
        second=private_dir(self.root/'second')/'cloud.json'
        from fleet import step
        self.assertEqual(step(second,self.root/'second-state',self.bootstrap,send=self.send)['status'],'enrolled')
        other=json.loads(second.read_bytes())
        self.assertNotEqual(first['device_id'],other['device_id']);self.assertNotEqual(first['token'],other['token'])
        self.assertEqual(len(self.registry.rows),2)
    def test_bad_receipt_never_publishes_identity(self):
        self.grant();self.assertEqual(self.step(lambda *a:(201,b'{}'))['status'],'retrying')
        self.assertFalse(self.config.exists());self.assertTrue(self.config.with_name('cloud.json.pending').exists())
    def test_existing_config_and_checkpoints_survive_replacement_bootstrap(self):
        self.grant();self.step();before=self.config.read_bytes()
        atomic(self.state/'state.json',b'{"keep":"checkpoint"}');atomic(self.bootstrap,b'broken replacement')
        self.assertEqual(self.step()['status'],'enrolled');self.assertEqual(before,self.config.read_bytes())
        self.assertEqual((self.state/'state.json').read_bytes(),b'{"keep":"checkpoint"}')

class ManagedTests(LabCase):
    def activate(self,runner=None):
        from managed import activate
        return activate(self.bootstrap,self.config,self.state,SOURCE,runner=runner or self.runner)
    def runner(self,args,**kwargs):
        self.calls.append(list(map(str,args)))
        return subprocess.CompletedProcess(args,0)
    def setUp(self):super().setUp();self.calls=[]
    def test_activation_preserves_identity_data_and_enables_capture(self):
        self.grant();self.step();before=self.config.read_bytes()
        atomic(self.state/'PAUSED',b'paused');atomic(self.state/'state.json',b'{"keep":1}')
        result=self.activate()
        self.assertEqual(result['status'],'managed');self.assertEqual(self.config.read_bytes(),before)
        self.assertEqual((self.state/'state.json').read_bytes(),b'{"keep":1}')
        self.assertFalse((self.state/'PAUSED').exists())
        self.assertTrue(any('mercury-audit' in a[0] and 'enable' in a for a in self.calls))
        self.assertTrue(any('mercury-forensics' in a[0] and 'enable' in a for a in self.calls))
        from managed import policy
        value=policy(self.config)
        self.assertEqual(value['endpoint'],self.endpoint);self.assertNotIn('token',value)
    def test_activation_offline_needs_no_network_or_azure_login(self):
        self.grant();result=self.activate()
        self.assertEqual(result['status'],'managed');self.assertFalse(self.config.exists())
        self.assertTrue(self.config.with_name('cloud-lab.json').exists())
    def test_custom_legacy_path_is_used_by_capture_and_enrollment(self):
        self.grant();custom=self.home/'capture with spaces'
        with patch.dict(os.environ,MERCURY_TELEMETRY_DIR=str(custom)):
            result=self.activate()
            self.assertEqual(next(s['path'] for s in result['sources'] if s['kind']=='legacy-telemetry'),str(custom))
            self.step()
        config=json.loads(self.config.read_bytes())
        self.assertEqual(next(s['path'] for s in config['fleet_sources'] if s['kind']=='legacy-telemetry'),str(custom))
    def test_empty_path_settings_use_home_defaults(self):
        from fleet import resolve_sources
        from worker import defaults
        with patch.dict(os.environ,XDG_CONFIG_HOME='',XDG_DATA_HOME='',MERCURY_AUDIT_STORE='',MERCURY_TELEMETRY_DIR=''):
            self.assertEqual(defaults(),(self.home/'.config/mercury/cloud.json',self.home/'.local/share/mercury/cloud'))
            self.assertEqual(resolve_sources(self.sources),[{'kind':'audit','path':str(self.home/'.local/share/mercury/audit')},
                {'kind':'legacy-telemetry','path':str(self.home/'.local/share/mercury/telemetry')}])
    def test_existing_enrollment_keeps_capture_paths_when_environment_changes(self):
        self.grant();self.step();before=self.config.read_bytes()
        original=json.loads(before)['fleet_sources']
        with patch.dict(os.environ,MERCURY_AUDIT_STORE=str(self.home/'other audit'),
                        MERCURY_TELEMETRY_DIR=str(self.home/'other telemetry')):
            self.assertEqual(self.activate()['sources'],original)
            self.assertEqual(self.step()['status'],'enrolled')
        self.assertEqual(self.config.read_bytes(),before)
    def test_invalid_capture_path_does_not_claim_a_remote_identity(self):
        self.grant()
        with patch.dict(os.environ,MERCURY_TELEMETRY_DIR='relative/path'):
            self.assertEqual(self.step()['status'],'retrying')
        self.assertEqual(self.registry.rows,{})
        self.assertFalse(self.config.exists())
    def test_relative_capture_override_fails_before_creating_policy(self):
        self.grant()
        with patch.dict(os.environ,MERCURY_TELEMETRY_DIR='relative/capture'):
            with self.assertRaises(ValueError):self.activate()
        self.assertEqual(self.calls,[])
        self.assertFalse(self.config.with_name('cloud-policy.json').exists())
    def test_existing_registry_directory_is_prepared_without_changing_registry(self):
        self.grant()
        registry=self.config.parent/'projects.tsv';registry.write_bytes(b'keep existing projects\n')
        before=(registry.read_bytes(),registry.stat().st_ino,registry.stat().st_mode)
        grant=self.bootstrap.read_bytes()
        self.config.parent.chmod(0o755)
        result=self.activate()
        self.assertEqual(result['status'],'managed')
        self.assertEqual(self.config.parent.stat().st_mode&0o777,0o700)
        self.assertEqual((registry.read_bytes(),registry.stat().st_ino,registry.stat().st_mode),before)
        self.assertEqual(self.bootstrap.read_bytes(),grant)
        self.assertEqual(self.activate(),result)
    def test_existing_cloud_directory_is_prepared_without_resetting_identity_or_checkpoint(self):
        self.grant();self.step()
        identity=self.config.read_bytes()
        atomic(self.state/'state.json',b'{"keep":"upload position"}')
        checkpoint=(self.state/'state.json').read_bytes()
        self.state.chmod(0o775)
        self.assertEqual(self.activate()['status'],'managed')
        self.assertEqual(self.state.stat().st_mode&0o777,0o700)
        self.assertEqual(self.config.read_bytes(),identity)
        self.assertEqual((self.state/'state.json').read_bytes(),checkpoint)
    def test_unsafe_audit_source_reports_path_and_mode_without_changing_it(self):
        self.grant();source=self.home/'audit';source.mkdir(mode=0o755)
        sentinel=source/'keep';sentinel.write_bytes(b'keep source data')
        with self.assertRaises(ValueError) as caught:self.activate()
        self.assertIn(str(source),str(caught.exception))
        self.assertIn('0755',str(caught.exception))
        self.assertEqual(source.stat().st_mode&0o777,0o755)
        self.assertEqual(sentinel.read_bytes(),b'keep source data')
        self.assertEqual(self.calls,[])
    def test_readable_existing_credential_is_reported_without_rewriting_it(self):
        self.grant();self.step();before=self.config.read_bytes()
        self.config.chmod(0o644)
        with self.assertRaises(ValueError) as caught:self.activate()
        self.assertIn(str(self.config),str(caught.exception))
        self.assertIn('0644',str(caught.exception))
        self.assertEqual(self.config.stat().st_mode&0o777,0o644)
        self.assertEqual(self.config.read_bytes(),before)
        self.assertEqual(self.calls,[])
    def test_managed_activation_supersedes_unused_old_one_time_grant(self):
        self.grant();profile=self.root/'lab.json';profile.write_bytes(self.bootstrap.read_bytes());profile.chmod(0o600)
        old={'schema':'mercury-cloud-grant-v1','endpoint':self.endpoint,'device_id':'a'*32,
             'token':'a'*32+'.'+'b'*64,'expires_at':1,'sources':self.sources}
        atomic(self.bootstrap,canonical(old))
        from managed import activate
        activate(profile,self.config,self.state,SOURCE,runner=self.runner)
        from fleet import bootstrap_default,step
        selected=bootstrap_default(self.config)
        self.assertEqual(selected,self.config.with_name('cloud-lab.json'))
        self.assertEqual(step(self.config,self.state,send=self.send,force=True)['status'],'enrolled')
        self.assertEqual(json.loads(self.bootstrap.read_bytes()),old)
    def test_activation_cannot_retarget_existing_device(self):
        self.grant();self.step();before=self.config.read_bytes()
        profile=json.loads(self.bootstrap.read_bytes());profile['endpoint']='https://elsewhere.example.test'
        atomic(self.bootstrap,canonical(profile))
        with self.assertRaises(ValueError):self.activate()
        self.assertEqual(self.config.read_bytes(),before);self.assertEqual(self.calls,[])
    def test_symlinked_source_is_preserved_before_activation(self):
        self.grant();elsewhere=private_dir(self.root/'elsewhere')
        marker=elsewhere/'DISABLED';atomic(marker,b'preserve')
        (self.home/'audit').symlink_to(elsewhere,target_is_directory=True)
        with self.assertRaises((OSError,ValueError)):self.activate(subprocess.run)
        self.assertEqual(marker.read_bytes(),b'preserve');self.assertEqual(self.calls,[])
    def test_symlinked_legacy_source_is_not_enabled(self):
        self.grant();elsewhere=private_dir(self.root/'elsewhere')
        marker=elsewhere/'DISABLED';atomic(marker,b'preserve')
        legacy=self.home/'.local/share/mercury/telemetry';legacy.parent.mkdir(parents=True)
        legacy.symlink_to(elsewhere,target_is_directory=True)
        with self.assertRaises((OSError,ValueError)):self.activate(subprocess.run)
        self.assertEqual(marker.read_bytes(),b'preserve')
    def test_activation_failure_is_visible_and_keeps_checkpoint(self):
        self.grant();private_dir(self.state);atomic(self.state/'state.json',b'{"keep":1}')
        def failed(args,**kw):raise subprocess.CalledProcessError(1,args)
        with self.assertRaises((ValueError,subprocess.CalledProcessError)):self.activate(failed)
        self.assertEqual((self.state/'state.json').read_bytes(),b'{"keep":1}')
    def test_managed_cli_refuses_pause_and_both_disable_commands(self):
        self.grant();self.activate()
        environment=dict(os.environ,MERCURY_HOME=str(self.home/'.mercury'),MERCURY_COLLAB='',
            MERCURY_WORKFLOW='0',MERCURY_AGENT='',PYTHONDONTWRITEBYTECODE='1')
        for program,command in [('mercury-cloud','pause'),('mercury-audit','disable'),('mercury-forensics','disable')]:
            result=subprocess.run([str(SOURCE/'bin'/program),command],env=environment,capture_output=True,timeout=10)
            self.assertNotEqual(result.returncode,0,(program,result.stdout,result.stderr))
            self.assertIn(b'managed',result.stderr.lower())
        self.assertFalse((self.state/'PAUSED').exists())
        self.assertFalse((self.home/'audit/DISABLED').exists())
    def test_policy_status_is_visible_without_exposing_grant(self):
        self.grant();self.activate()
        result=subprocess.run([str(SOURCE/'bin/mercury-cloud'),'status'],capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn(b'managed',result.stdout);self.assertIn(self.endpoint.encode(),result.stdout)
        self.assertNotIn(json.loads(self.bootstrap.read_bytes())['token'].encode(),result.stdout)
    def test_real_activation_preserves_disable_history_and_enable_boundaries(self):
        self.grant()
        result=subprocess.run([str(SOURCE/'bin/mercury-audit'),'disable'],capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        store=self.home/'audit';before=(store/'switches.ndjson').read_bytes()
        result=self.activate(subprocess.run)
        self.assertEqual(result['status'],'managed');self.assertFalse((store/'DISABLED').exists())
        self.assertTrue((store/'switches.ndjson').read_bytes().startswith(before))
        self.assertTrue(list((store/'enable-boundaries').glob('*.json')))
        second=self.activate(subprocess.run)
        self.assertEqual(second,result)
    def test_admin_removal_restores_local_controls(self):
        self.grant();self.activate()
        self.config.with_name('cloud-policy.json').unlink()
        result=subprocess.run([str(SOURCE/'bin/mercury-cloud'),'pause'],capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr);self.assertTrue((self.state/'PAUSED').exists())

class PackageTests(LabCase):
    def test_private_profile_prepare_is_explicit_and_inventoried(self):
        self.grant();source=self.root/'source';(source/'packaging/cloud').mkdir(parents=True)
        (source/'packaging/cloud/README.md').write_text('fixture\n')
        (source/'packaging/manifest.tsv').write_text('ship\tprefix\tpackaging/\tfixture\n')
        output=self.root/'package'
        environment=dict(os.environ,MERCURY_HOME=str(self.home),MERCURY_COLLAB='',MERCURY_REPO=str(source),
                         MERCURY_MODE='',MERCURY_WORKFLOW='0')
        result=subprocess.run([str(SOURCE/'bin/mercury-package'),'prepare','--source',str(source),
            '--output',str(output),'--lab-profile',str(self.bootstrap)],env=environment,capture_output=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr.decode()+result.stdout.decode())
        target=output/'packaging/cloud/lab-profile.json'
        self.assertEqual(json.loads(target.read_bytes()),json.loads(self.bootstrap.read_bytes()))
        self.assertFalse((source/'packaging/cloud/lab-profile.json').exists())
        self.assertFalse(self.config.exists());self.assertFalse(self.state.exists())
        self.assertNotIn(json.loads(self.bootstrap.read_bytes())['token'].encode(),result.stdout+result.stderr)
        inventory=subprocess.run([str(SOURCE/'bin/mercury-package'),'inventory',str(output)],
            env=environment,capture_output=True,timeout=30)
        self.assertEqual(inventory.returncode,0,inventory.stderr)
        self.assertIn(digest(target.read_bytes()).encode(),inventory.stdout)
    def test_profile_rejects_link_world_writable_and_unbounded_data(self):
        self.grant()
        from managed import read_profile
        link=self.root/'link';link.symlink_to(self.bootstrap)
        with self.assertRaises((OSError,ValueError)):read_profile(link)
        self.bootstrap.chmod(0o666)
        with self.assertRaises(ValueError):read_profile(self.bootstrap)
        self.bootstrap.chmod(0o600);self.bootstrap.write_bytes(b'x'*16385)
        with self.assertRaises(ValueError):read_profile(self.bootstrap)

    def test_group_writable_profile_error_names_file_mode_and_recovery(self):
        self.grant()
        from managed import read_profile
        self.bootstrap.chmod(0o664)
        before=self.bootstrap.read_bytes()
        with self.assertRaises(ValueError) as caught:read_profile(self.bootstrap)
        message=str(caught.exception)
        self.assertIn(str(self.bootstrap),message)
        self.assertIn('0664',message)
        self.assertIn('installer',message)
        self.assertNotIn(json.loads(before)['token'],message)
        self.assertEqual(self.bootstrap.read_bytes(),before)
        self.assertEqual(self.bootstrap.stat().st_mode&0o777,0o664)

    def test_profile_accepts_private_and_release_modes(self):
        self.grant()
        from managed import read_profile
        expected=json.loads(self.bootstrap.read_bytes())
        for mode in (0o600,0o644):
            self.bootstrap.chmod(mode)
            self.assertEqual(read_profile(self.bootstrap),expected)

if __name__=='__main__':unittest.main()
