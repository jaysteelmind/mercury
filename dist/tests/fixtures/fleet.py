"""Managed fleet enrollment: synthetic grants, sources and in-memory registry only."""
import copy
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import ssl
from wsgiref.simple_server import make_server, WSGIRequestHandler
import unittest
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

SOURCE = Path(sys.argv.pop(1)).resolve()
sys.path.insert(0, str(SOURCE/'packaging/cloud'))
from common import canonical, digest
from local import atomic, private_dir
from service import Application


class Registry:
    def __init__(self):
        self.rows = {}
        self.objects = {}
        self.lock = threading.Lock()
        self.fail = False

    def device(self, key):
        with self.lock: return copy.deepcopy(self.rows.get(key))

    def get(self,*key): return self.objects.get(key)

    def put(self,*args):
        key,data=args[:-1],args[-1]
        with self.lock:
            if key in self.objects: return False
            self.objects[key]=data
            return True

    def register(self, key, value, previous):
        if not self.replace_device(key, previous, value): raise ValueError('registry changed')

    def replace_device(self, key, previous, value):
        with self.lock:
            if self.fail: raise OSError('synthetic offline registry')
            if self.rows.get(key) != previous: return False
            self.rows[key] = copy.deepcopy(value)
            return True


class FleetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='mercury-fleet-')
        self.root = Path(self.temp.name)
        self.config = private_dir(self.root/'config')/'cloud.json'
        self.bootstrap = self.config.with_name('cloud-bootstrap.json')
        self.state = self.root/'state'
        self.audit = self.root/'audit'
        self.legacy = self.root/'legacy'
        self.registry = Registry()
        self.app = Application(self.registry)
        self.endpoint = 'https://fleet.example.test'
        self.sources = [{'kind':'audit','path':str(self.audit)},
                        {'kind':'legacy-telemetry','path':str(self.legacy)}]
        self.now = 2000000000

    def tearDown(self): self.temp.cleanup()

    def grant(self, **kwargs):
        from admin import issue_grant
        return issue_grant(self.registry, self.endpoint, self.sources,
                           self.bootstrap, now=self.now, **kwargs)

    def send(self, config, method, path, body=b''):
        environ = {'REQUEST_METHOD':method, 'PATH_INFO':path, 'QUERY_STRING':'',
                   'CONTENT_LENGTH':str(len(body)), 'wsgi.input':io.BytesIO(body),
                   'HTTP_AUTHORIZATION':'Bearer '+config['token']}
        codes = []
        data = b''.join(self.app(environ, lambda status, headers:codes.append(int(status.split()[0]))))
        return codes[0], data

    def step(self, send=None, now=None):
        from fleet import step
        with patch('enrollment.time.time', return_value=now or self.now):
            return step(self.config,self.state,self.bootstrap,send=send or self.send,
                        now=now or self.now,force=True)

    def store(self, kind='audit'):
        target = private_dir(self.audit if kind=='audit' else self.legacy)
        if kind=='audit': atomic(target/'inventory.json',canonical({'schema':'maudit-v1-inventory','store_id':'a'*32}))
        else: atomic(target/'install-id',b'b'*32+b'\n')

    def claim(self, grant, secret='c'*64):
        return self.send(grant,'PUT','/v1/enrollment',canonical({
            'schema':'mercury-cloud-claim-v1','token_sha256':digest(secret.encode())}))

    def test_issuer_retry_preserves_private_grant_and_never_resets_claim(self):
        device = self.grant()
        first = self.bootstrap.read_bytes()
        self.assertEqual(device,self.grant())
        self.assertEqual(first,self.bootstrap.read_bytes())
        grant = json.loads(first)
        self.assertNotIn(grant['token'],json.dumps(self.registry.rows))
        self.assertEqual(self.bootstrap.stat().st_mode & 0o777,0o600)
        self.assertEqual(self.step()['status'],'enrolled')
        record = self.registry.device(device)
        self.assertEqual(device,self.grant())
        self.assertEqual(record,self.registry.device(device))

    def test_claim_replay_expiry_revocation_and_data_credential_separation(self):
        device = self.grant(ttl=60)
        grant = json.loads(self.bootstrap.read_bytes())
        with patch('enrollment.time.time',return_value=self.now):
            first = self.claim(grant)
            self.assertEqual(first[0],201)
            self.assertEqual(self.claim(grant)[0],200)
            self.assertEqual(self.claim(grant,'d'*64)[0],409)
        with patch('enrollment.time.time',return_value=self.now+120):
            self.assertEqual(self.claim(grant)[1],first[1])
        # A bootstrap bearer cannot add stores or upload data after being consumed.
        self.assertEqual(self.send(grant,'PUT','/v1/enrollment/stores',canonical({'stores':[]}))[0],401)
        record = self.registry.rows[device]
        record['enabled'] = False
        with patch('enrollment.time.time',return_value=self.now): self.assertEqual(self.claim(grant)[0],401)

    def test_expired_unused_grant_does_not_register(self):
        device = self.grant(ttl=60)
        before = self.registry.device(device)
        with patch('enrollment.time.time',return_value=self.now+60):
            self.assertEqual(self.claim(json.loads(self.bootstrap.read_bytes()))[0],403)
        self.assertEqual(before,self.registry.device(device))

    def test_replica_race_binds_one_credential(self):
        self.grant()
        grant = json.loads(self.bootstrap.read_bytes())
        with patch('enrollment.time.time',return_value=self.now), ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda n:self.claim(grant,format(n,'064x'))[0],range(8)))
        self.assertEqual(results.count(201),1)
        self.assertEqual(results.count(409),7)

    def test_offline_then_lost_ack_uses_same_private_device_secret(self):
        self.grant()
        def offline(*args): raise OSError('offline')
        self.assertEqual(self.step(offline)['status'],'retrying')
        self.assertFalse(self.config.exists())
        def lost(*args):
            self.send(*args)
            raise OSError('reply lost')
        self.assertEqual(self.step(lost)['status'],'retrying')
        record = copy.deepcopy(self.registry.rows)
        self.assertEqual(self.step()['status'],'enrolled')
        self.assertEqual(self.registry.rows,record)
        config = json.loads(self.config.read_bytes())
        self.assertNotEqual(config['token'],json.loads(self.bootstrap.read_bytes())['token'])
        self.assertNotIn(config['token'],json.dumps(self.step()))

    def test_fresh_install_and_late_sources_enroll_without_resetting_checkpoints(self):
        device = self.grant()
        self.assertEqual(self.step()['status'],'enrolled')
        self.assertEqual(json.loads(self.config.read_bytes())['stores'],[])
        atomic(self.state/'state.json',b'{"checkpoint":"preserve"}')
        self.store()
        self.step()
        self.assertEqual(len(json.loads(self.config.read_bytes())['stores']),1)
        self.store('legacy-telemetry')
        self.step()
        config = json.loads(self.config.read_bytes())
        self.assertEqual(len(config['stores']),2)
        self.assertEqual(len(self.registry.rows[device]['stores']),2)
        self.assertEqual((self.state/'state.json').read_bytes(),b'{"checkpoint":"preserve"}')

    def test_store_registration_is_additive_and_restricted_to_authorized_kinds(self):
        self.sources = self.sources[:1]
        device = self.grant()
        self.store()
        self.step()
        config = json.loads(self.config.read_bytes())
        before = self.registry.device(device)
        self.assertEqual(self.send(config,'PUT','/v1/enrollment/stores',canonical({'stores':[]}))[0],200)
        self.assertEqual(before,self.registry.device(device))
        denied = {'stores':[{'kind':'legacy-telemetry','store_id':'b'*32}]}
        self.assertEqual(self.send(config,'PUT','/v1/enrollment/stores',canonical(denied))[0],403)
        self.assertEqual(before,self.registry.device(device))

    def test_pause_prevents_enrollment_and_existing_config_wins_over_new_grant(self):
        self.grant()
        private_dir(self.state); atomic(self.state/'PAUSED',b'paused')
        before = copy.deepcopy(self.registry.rows)
        self.assertEqual(self.step()['status'],'paused')
        self.assertFalse(self.config.exists())
        self.assertEqual(before,self.registry.rows)
        (self.state/'PAUSED').unlink()
        self.step()
        first = self.config.read_bytes()
        atomic(self.bootstrap,b'not a valid grant')
        self.step()
        self.assertEqual(first,self.config.read_bytes())

    def test_concurrent_local_enrollment_uses_one_identity(self):
        self.grant()
        with ThreadPoolExecutor(max_workers=8) as pool: list(pool.map(lambda _:self.step(),range(8)))
        self.step()
        from worker import configuration
        config = configuration(self.config)
        self.assertEqual(self.registry.rows[config['device_id']]['token_sha256'],digest(config['token'].split('.')[1].encode()))

    def test_invalid_receipt_never_activates_configuration(self):
        self.grant()
        result = self.step(lambda *args:(201,b'{}'))
        self.assertEqual(result['status'],'retrying')
        self.assertFalse(self.config.exists())

    def test_insecure_grant_and_symlink_source_fail_without_network(self):
        self.grant()
        self.bootstrap.chmod(0o644)
        calls=[]
        with self.assertRaises(ValueError): self.step(lambda *args:calls.append(args))
        self.assertEqual(calls,[])
        self.bootstrap.chmod(0o600)
        self.step()
        other=private_dir(self.root/'other')
        self.audit.symlink_to(other,target_is_directory=True)
        result=self.step(lambda *args:calls.append(args))
        self.assertEqual(result['status'],'retrying')
        self.assertEqual(calls,[])

    @patch('sys.platform','linux')
    def test_service_installs_offline_and_copies_complete_enrollment_runtime(self):
        self.grant()
        from background import install
        calls=[]
        release=install(self.config,self.state,bootstrap_path=self.bootstrap,
                        runner=lambda *a,**k:calls.append(a))
        self.assertTrue((release/'fleet.py').is_file())
        self.assertTrue((release/'enrollment.py').is_file())
        self.assertFalse(self.config.exists())
        self.assertIn('--bootstrap',(self.state/'mercury-cloud.service').read_text())
        self.assertEqual(len(calls),4)
        env={k:v for k,v in os.environ.items() if not k.startswith('MERCURY_')}
        env['HOME']=str(self.root)
        out=subprocess.run([sys.executable,'-B',str(release/'worker.py'),'--config',str(self.config),
            '--state',str(self.state),'--bootstrap',str(self.bootstrap),'status'],env=env,capture_output=True)
        self.assertEqual(out.returncode,0,out.stderr.decode())
        self.assertIn(b'pending',out.stdout)
        self.assertNotIn(json.loads(self.bootstrap.read_bytes())['token'].encode(),out.stdout+out.stderr)

    def test_no_trust_file_means_no_service_or_configuration(self):
        from background import install
        calls=[]
        self.assertIsNone(install(self.config,self.state,bootstrap_path=self.bootstrap,
                                 runner=lambda *a,**k:calls.append(a)))
        self.assertEqual(calls,[])
        self.assertFalse(self.state.exists())

    def test_lost_store_receipt_replays_without_losing_sources(self):
        device=self.grant(); self.step(); self.store()
        def lost(*args):
            self.send(*args)
            raise OSError('reply lost')
        self.assertEqual(self.step(lost)['status'],'retrying')
        self.assertEqual(json.loads(self.config.read_bytes())['stores'],[])
        self.assertEqual(len(self.registry.rows[device]['stores']),1)
        self.assertEqual(self.step()['status'],'enrolled')
        self.assertEqual(len(json.loads(self.config.read_bytes())['stores']),1)

    def test_changed_grant_after_offline_attempt_cannot_replace_pending_identity(self):
        self.grant()
        def offline(*args): raise OSError('offline')
        self.step(offline)
        grant=json.loads(self.bootstrap.read_bytes())
        grant['endpoint']='https://another.example.test'
        atomic(self.bootstrap,canonical(grant))
        calls=[]
        result=self.step(lambda *args:calls.append(args))
        self.assertEqual(result['status'],'retrying')
        self.assertEqual(calls,[])
        self.assertFalse(self.config.exists())

    def test_grant_never_bypasses_revocation_or_credential_rotation(self):
        device=self.grant(); self.step(); self.store()
        self.registry.rows[device]['enabled']=False
        self.assertEqual(self.step()['status'],'retrying')
        self.assertEqual(json.loads(self.config.read_bytes())['stores'],[])
        self.assertEqual(self.registry.rows[device]['stores'],[])
        with self.assertRaisesRegex(ValueError,'revoked'): self.grant()
        self.registry.rows[device].update(enabled=True,token_sha256=digest(b'rotated'))
        grant=json.loads(self.bootstrap.read_bytes())
        with patch('enrollment.time.time',return_value=self.now): self.assertEqual(self.claim(grant)[0],409)

    @patch('sys.platform','linux')
    def test_service_environment_does_not_clear_bytecode_protection(self):
        self.grant()
        from background import install
        with patch.dict(os.environ,{'HOME':str(self.root)},clear=True):
            install(self.config,self.state,bootstrap_path=self.bootstrap,runner=lambda *a,**k:None)
        unit=(self.state/'mercury-cloud.service').read_text()
        self.assertNotIn('\nEnvironment=\n',unit)
        self.assertIn('PYTHONDONTWRITEBYTECODE=1',unit)

    @patch('sys.platform','linux')
    def test_service_preserves_custom_capture_path(self):
        self.grant()
        from background import install,quoted
        custom=str(self.root/'capture space $variable %specifier')
        with patch.dict(os.environ,MERCURY_TELEMETRY_DIR=custom):
            install(self.config,self.state,bootstrap_path=self.bootstrap,runner=lambda *a,**k:None)
        unit=(self.state/'mercury-cloud.service').read_text()
        self.assertIn(quoted('MERCURY_TELEMETRY_DIR='+custom,expand=False),unit)

    def test_actual_https_cli_enrollment_upload_receipt_and_restore(self):
        from restore import restore
        class Quiet(WSGIRequestHandler):
            def log_message(self,*args): pass
        reachable=threading.Event();reachable.set()
        def receiver(environ,start):
            if reachable.is_set():return self.app(environ,start)
            start('503 Service Unavailable',[('Content-Length','0')]);return [b'']
        server=make_server('127.0.0.1',0,receiver,handler_class=Quiet)
        self.addCleanup(server.server_close)
        self.endpoint='https://localhost:'+str(server.server_port)
        cert,key=self.root/'cert.pem',self.root/'key.pem'
        made=subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
            '-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost',
            '-keyout',str(key),'-out',str(cert)],capture_output=True)
        self.assertEqual(made.returncode,0,made.stderr.decode())
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); context.load_cert_chain(cert,key)
        server.socket=context.wrap_socket(server.socket,server_side=True)
        thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
        self.addCleanup(lambda:(server.shutdown(),thread.join()))
        from worker import transport
        probe={'endpoint':self.endpoint,'token':'synthetic'}
        with patch.dict(os.environ,{},clear=True),self.assertRaises(urllib.error.URLError):
            transport(probe,'GET','/healthz')
        with patch.dict(os.environ,SSL_CERT_FILE=str(cert)):
            self.assertEqual(transport(probe,'GET','/healthz')[0],200)
        # Real source initialization/capture, with all bindings in a temporary home.
        env={k:v for k,v in os.environ.items() if not k.startswith('MERCURY_')}
        env.update(HOME=str(self.root),SSL_CERT_FILE=str(cert),NO_PROXY='localhost,127.0.0.1')
        command=['perl',str(SOURCE/'packaging/audit/store.pl')]
        initialized=subprocess.run([*command,'init',str(self.audit)],env=env,capture_output=True)
        self.assertEqual(initialized.returncode,0,initialized.stderr.decode())
        import base64
        raw=b'fleet HTTPS fixture'
        capture={'source':{'kind':'dispatch-log','identity':'fixture','generation':'1:2:0',
            'coverage':'append-stream','format':None,'parser_version':'fixture'},
            'range':[0,len(raw)],'cursor':len(raw),'raw_b64':base64.b64encode(raw).decode(),
            'events':[{'discriminator':'record','ts':None,'home':'/fixture','project_id':'p',
                'task_id':None,'launch_id':None,'session_id':None,'actor':'mercury','role':None,
                'kind':'mercury-dispatch','labels':{},'summary':'fixture','text':raw.decode(),
                'links':{},'flags':[]}]}
        committed=subprocess.run([*command,'commit',str(self.audit),'-'],input=canonical(capture)+b'\n',env=env,capture_output=True)
        self.assertEqual(committed.returncode,0,committed.stderr.decode())
        private_dir(self.legacy);private_dir(self.legacy/'events')
        atomic(self.legacy/'install-id',b'b'*32+b'\n')
        records=[canonical({'schema':'mrec-v1','event_id':name,'blob':None})+b'\n' for name in ['first','after-restart']]
        event=self.legacy/'events/fixture.ndjson';atomic(event,records[0])
        self.now=__import__('time').time().__int__()
        device=self.grant()
        out=subprocess.run([str(SOURCE/'bin/mercury-cloud'),'--config',str(self.config),
            '--state',str(self.state),'--bootstrap',str(self.bootstrap),'once'],env=env,capture_output=True,timeout=30)
        self.assertEqual(out.returncode,0,out.stderr.decode())
        self.assertTrue((self.state/'state.json').exists(),out.stdout.decode()+out.stderr.decode())
        state=json.loads((self.state/'state.json').read_bytes())
        entry=next(s for s in state['stores'].values() if s['kind']=='audit')
        self.assertEqual(entry['status'],'uploaded',out.stdout.decode())
        result=restore(lambda category,sha:self.registry.get('audit',device,entry['store_id'],category,sha),
            entry['batch_id'],'audit',entry['store_id'],self.root/'restore')
        self.assertEqual(result['batches'],1)
        self.assertTrue(any(raw in p.read_bytes() for p in (self.root/'restore').rglob('*.ndjson')))
        config=json.loads(self.config.read_bytes())
        self.assertNotIn(config['token'].encode(),out.stdout+out.stderr)
        # Exercise the installed worker as a detached process through an outage and
        # restart. Supervisor commands are mocked to preserve the real host service.
        config['poll_seconds']=5;atomic(self.config,canonical(config));identity=self.config.read_bytes()
        from background import install
        with patch('sys.platform','linux'):
            release=install(self.config,self.state,bootstrap_path=self.bootstrap,runner=lambda *a,**k:None)
        self.assertEqual(self.config.read_bytes(),identity)
        with event.open('ab') as output:output.write(records[1])
        reachable.clear()
        worker_command=[sys.executable,'-B',str(release/'worker.py'),'--config',str(self.config),
                        '--state',str(self.state),'--bootstrap',str(self.bootstrap),'run']
        def launch():
            process=subprocess.Popen(worker_command,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
            def stop():
                if process.poll() is None:
                    process.terminate()
                    try:process.wait(timeout=5)
                    except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)
            self.addCleanup(stop)
            return process,stop
        def wait_for(process,predicate):
            deadline=time.monotonic()+25
            while time.monotonic()<deadline:
                self.assertIsNone(process.poll(),'detached worker exited')
                latest=json.loads((self.state/'state.json').read_bytes())
                row=next(s for s in latest['stores'].values() if s['kind']=='legacy-telemetry')
                if predicate(row):return row
                time.sleep(.1)
            self.fail('detached worker did not reach expected checkpoint: '+repr(row))
        process,stop=launch()
        interrupted=wait_for(process,lambda row:row['status']=='retrying')
        self.assertEqual(interrupted['sequence'],1)
        self.assertTrue(list((self.state/'pending').glob('*/manifest.json')))
        stop();reachable.set()
        process,stop=launch()
        resumed=wait_for(process,lambda row:row['sequence']==2)
        stop()
        self.assertEqual(self.config.read_bytes(),identity)
        restored=self.root/'legacy-restore'
        result=restore(lambda category,sha:self.registry.get('legacy-telemetry',device,'b'*32,category,sha),
            resumed['batch_id'],'legacy-telemetry','b'*32,restored)
        self.assertEqual(result['batches'],2)
        recovered=b''.join(p.read_bytes() for p in restored.rglob('*.ndjson'))
        for record in records:self.assertEqual(recovered.count(record),1)
        self.assertEqual(event.read_bytes(),b''.join(records))


    def test_pause_during_claim_stops_next_network_request(self):
        self.grant(); self.store(); calls=[]
        def pause_after_claim(config,method,path,body=b''):
            calls.append(path); result=self.send(config,method,path,body)
            if path=='/v1/enrollment': atomic(self.state/'PAUSED',b'paused')
            return result
        self.assertEqual(self.step(pause_after_claim)['status'],'paused')
        self.assertEqual(calls,['/v1/enrollment'])
        self.assertTrue(self.config.exists())
        first=json.loads(self.config.read_bytes())['token']
        (self.state/'PAUSED').unlink(); self.step()
        self.assertEqual(json.loads(self.config.read_bytes())['token'],first)
        self.assertEqual(len(json.loads(self.config.read_bytes())['stores']),1)

    def test_killed_pending_publication_recovers_same_credential_automatically(self):
        self.grant()
        script="""
import sys,os
sys.path.insert(0,sys.argv[1])
import local,fleet
original=local.os.link
def killed(*args,**kwargs):
    original(*args,**kwargs)
    os._exit(9)
local.os.link=killed
fleet.step(sys.argv[2],sys.argv[3],sys.argv[4])
"""
        child=subprocess.run([sys.executable,'-B','-c',script,str(SOURCE/'packaging/cloud'),
            str(self.config),str(self.state),str(self.bootstrap)],capture_output=True,timeout=10)
        self.assertEqual(child.returncode,9,child.stderr.decode())
        pending=self.config.with_name('cloud.json.pending')
        token=json.loads(pending.read_bytes())['token']
        self.assertEqual(pending.stat().st_nlink,2)
        self.assertEqual(self.step()['status'],'enrolled')
        self.assertEqual(json.loads(self.config.read_bytes())['token'],token)
        self.assertFalse(pending.exists())

    def test_recovery_keeps_rejecting_unrelated_credential_hardlinks(self):
        self.grant()
        def offline(*args): raise OSError('offline')
        self.step(offline)
        pending=self.config.with_name('cloud.json.pending')
        os.link(pending,self.root/'unexpected-link')
        calls=[]
        self.assertEqual(self.step(lambda *args:calls.append(args))['status'],'retrying')
        self.assertEqual(calls,[])


if __name__=='__main__': unittest.main(verbosity=2)
