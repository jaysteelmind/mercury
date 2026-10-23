"""Fleet delivery with disposable homes, synthetic grants and isolated transports."""
import copy
import importlib
import json
import os
from pathlib import Path
import pwd
import re
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

SOURCE=Path(sys.argv.pop(1)).resolve()
sys.path.insert(0,str(SOURCE/'packaging/cloud'))
from common import canonical, digest
from local import atomic, private_dir


class Registry:
    def __init__(self): self.rows={};self.lock=threading.Lock();self.fail=False
    def device(self,key):
        with self.lock:return copy.deepcopy(self.rows.get(key))
    def register(self,key,value,previous):
        with self.lock:
            if self.fail:raise OSError('synthetic registry failure')
            if self.rows.get(key)!=previous:raise ValueError('changed registry')
            self.rows[key]=copy.deepcopy(value)


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='mercury-delivery-')
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.state=self.root/'controller'
        if not (SOURCE/'packaging/cloud/delivery.py').is_file():
            raise ModuleNotFoundError('fleet delivery implementation is absent')
        self.d=importlib.import_module('delivery');self.remote=importlib.import_module('delivery_remote')
        self.registry=Registry();self.now=2000000000;self.calls=[]
        self.value={'schema':'mercury-cloud-fleet-v1','endpoint':'https://fleet.example.test','targets':[]}
        self.actual={}
        for name in ['alpha','beta']:
            home=private_dir(self.root/name)
            self.value['targets'].append({'id':name,'host':name+'.example.test','user':'fixture',
                'home':str(home),'sources':[{'kind':'audit'}]})
            self.actual[name]={'user':'fixture','uid':os.getuid(),'home':str(home),'machine_id':digest(name.encode())}

    def send(self,target,request):
        self.calls.append((target['id'],request['action']))
        return self.remote.handle(request,actual=self.actual[target['id']])

    def apply(self,**kwargs):
        return self.d.apply(self.value,self.state,self.registry,'fixtureaccount','fixture-subscription',
                            send=kwargs.pop('send',self.send),now=kwargs.pop('now',self.now),**kwargs)

    def bootstrap(self,name='alpha'):
        return self.root/name/'.config/mercury/cloud-bootstrap.json'

    def only_alpha(self):self.value['targets']=self.value['targets'][:1]

    def test_plan_has_no_state_registry_or_remote_effects(self):
        result=self.d.plan(self.value)
        self.assertEqual(len(result['targets']),2)
        self.assertFalse(self.state.exists());self.assertEqual(self.calls,[]);self.assertEqual(self.registry.rows,{})
        self.assertFalse((self.root/'alpha/.config').exists())

    def test_invalid_inventory_is_rejected_before_side_effects(self):
        variants=[]
        for field,bad in [('host','-oProxyCommand=bad'),('host','x;touch /tmp/bad'),('user','$(id)'),
                          ('home','/home/a/../b'),('id','../escape'),('sources',[])]:
            value=copy.deepcopy(self.value);value['targets'][0][field]=bad;variants.append(value)
        value=copy.deepcopy(self.value);value['schema']='mercury-cloud-fleet-v2';variants.append(value)
        value=copy.deepcopy(self.value);value['targets'][0]['unexpected']=True;variants.append(value)
        value=copy.deepcopy(self.value);value['targets'][1]['id']='alpha';variants.append(value)
        value=copy.deepcopy(self.value);value['targets'][1]=dict(value['targets'][0],id='other');variants.append(value)
        for value in variants:
            with self.subTest(value=value),self.assertRaises(ValueError):
                self.d.apply(value,self.state,self.registry,'a','s',send=self.send,now=self.now)
        self.assertFalse(self.state.exists());self.assertEqual(self.registry.rows,{})

    def test_two_targets_receive_unique_private_grants_and_retry_preserves_bytes(self):
        result=self.apply()
        self.assertEqual([x['status'] for x in result['targets']],['delivered','delivered'])
        before=[self.bootstrap(n).read_bytes() for n in ['alpha','beta']]
        self.assertNotEqual(json.loads(before[0])['token'],json.loads(before[1])['token'])
        for name in ['alpha','beta']:
            self.assertEqual(self.bootstrap(name).stat().st_mode & 0o777,0o600)
            self.assertEqual(self.bootstrap(name).parent.stat().st_mode & 0o777,0o700)
        self.apply()
        self.assertEqual(before,[self.bootstrap(n).read_bytes() for n in ['alpha','beta']])
        self.assertEqual(len(self.registry.rows),2)

    def test_lost_reply_preserves_grant_and_redacts_exception(self):
        self.only_alpha()
        def lost(target,request):
            result=self.send(target,request)
            if request['action']=='deliver':raise OSError(request['grant']['token'])
            return result
        result=self.apply(send=lost);before=self.bootstrap().read_bytes()
        self.assertEqual(result['targets'][0]['status'],'failed')
        self.assertNotIn(json.loads(before)['token'],json.dumps(result))
        self.assertEqual(self.apply()['targets'][0]['status'],'delivered')
        self.assertEqual(before,self.bootstrap().read_bytes());self.assertEqual(len(self.registry.rows),1)

    def test_offline_probe_issues_nothing_and_other_target_continues(self):
        def partial(target,request):
            if target['id']=='alpha':raise OSError('offline')
            return self.send(target,request)
        result=self.apply(send=partial)
        self.assertEqual([x['status'] for x in result['targets']],['failed','delivered'])
        self.assertEqual(len(self.registry.rows),1);self.assertFalse(self.bootstrap().exists())
        self.apply();self.assertEqual(len(self.registry.rows),2)

    def test_account_home_mismatch_issues_nothing(self):
        self.only_alpha();self.actual['alpha']['home']=str(self.root/'wrong')
        self.assertEqual(self.apply()['targets'][0]['status'],'failed');self.assertEqual(self.registry.rows,{})

    def test_inventory_retarget_and_remote_machine_change_refused(self):
        self.only_alpha();self.apply();before=self.bootstrap().read_bytes()
        self.value['targets'][0]['host']='replacement.example.test'
        self.assertEqual(self.apply()['targets'][0]['status'],'failed')
        self.value['targets'][0]['host']='alpha.example.test';self.actual['alpha']['machine_id']='e'*64
        self.assertEqual(self.apply()['targets'][0]['status'],'failed')
        self.assertEqual(before,self.bootstrap().read_bytes());self.assertEqual(len(self.registry.rows),1)

    def test_aliases_for_same_account_refused_before_issuance(self):
        self.actual['beta']=copy.deepcopy(self.actual['alpha'])
        self.value['targets'][1]['home']=self.value['targets'][0]['home']
        self.assertTrue(all(x['status']=='failed' for x in self.apply()['targets']))
        self.assertEqual(self.registry.rows,{})

    def test_existing_enrollment_pause_and_checkpoint_preserved(self):
        self.only_alpha();private_dir(self.root/'alpha/.config');directory=private_dir(self.bootstrap().parent)
        config={'schema':'mercury-cloud-config-v1','device_id':'a'*32,'token':'a'*32+'.'+'b'*64,
                'endpoint':'https://existing.example.test','stores':[],'fleet_sources':[{'kind':'audit'}]}
        atomic(directory/'cloud.json',canonical(config))
        data=private_dir(self.root/'alpha/.local/share/mercury/cloud')
        atomic(data/'PAUSED',b'paused');atomic(data/'state.json',b'checkpoint')
        self.assertEqual(self.apply()['targets'][0]['status'],'preserved')
        self.assertEqual((directory/'cloud.json').read_bytes(),canonical(config))
        self.assertEqual((data/'state.json').read_bytes(),b'checkpoint');self.assertTrue((data/'PAUSED').exists())
        self.assertEqual(self.registry.rows,{});self.assertFalse(self.bootstrap().exists())

    def test_unmanaged_pending_or_different_grant_is_not_replaced(self):
        self.only_alpha();private_dir(self.root/'alpha/.config');directory=private_dir(self.bootstrap().parent)
        atomic(directory/'cloud.json.pending',b'pending')
        self.assertEqual(self.apply()['targets'][0]['error'],'pending-enrollment-conflict');self.assertEqual(self.registry.rows,{})
        (directory/'cloud.json.pending').unlink()
        from admin import issue_grant
        issue_grant(self.registry,self.value['endpoint'],[{'kind':'audit'}],self.bootstrap(),now=self.now)
        before=self.bootstrap().read_bytes()
        self.assertEqual(self.apply()['targets'][0]['error'],'unmanaged-remote-grant')
        self.assertEqual(self.bootstrap().read_bytes(),before);self.assertEqual(len(self.registry.rows),1)

    def test_symlink_and_unsafe_parent_are_refused(self):
        self.only_alpha();outside=private_dir(self.root/'outside')
        (self.root/'alpha/.config').symlink_to(outside,target_is_directory=True)
        self.assertEqual(self.apply()['targets'][0]['status'],'failed')
        self.assertEqual(list(outside.iterdir()),[]);self.assertEqual(self.registry.rows,{})
        (self.root/'alpha/.config').unlink();(self.root/'alpha/.config').mkdir(mode=0o777)
        (self.root/'alpha/.config').chmod(0o777)
        self.assertEqual(self.apply()['targets'][0]['status'],'failed');self.assertEqual(self.registry.rows,{})

    def test_hardlinked_grant_refused_without_clobber(self):
        self.only_alpha();self.apply();before=self.bootstrap().read_bytes()
        os.link(self.bootstrap(),self.root/'unrelated-link')
        self.assertEqual(self.apply()['targets'][0]['status'],'failed')
        self.assertEqual(self.bootstrap().read_bytes(),before)

    def test_expired_or_revoked_grant_never_rotates(self):
        self.only_alpha();self.apply(ttl=60);before=self.bootstrap().read_bytes()
        self.assertEqual(self.apply(now=self.now+61)['targets'][0]['status'],'failed')
        next(iter(self.registry.rows.values()))['enabled']=False
        self.assertEqual(self.apply()['targets'][0]['status'],'failed')
        self.assertEqual(self.bootstrap().read_bytes(),before);self.assertEqual(len(self.registry.rows),1)

    def test_absent_registry_after_local_save_recovers_same_identity(self):
        self.only_alpha();self.registry.fail=True
        self.assertEqual(self.apply()['targets'][0]['status'],'failed')
        local=list(self.state.rglob('cloud-bootstrap.json'));self.assertEqual(len(local),1)
        before=local[0].read_bytes();self.registry.fail=False
        self.assertEqual(self.apply()['targets'][0]['status'],'delivered')
        self.assertEqual(self.bootstrap().read_bytes(),before)

    def test_concurrent_controllers_share_one_grant(self):
        self.only_alpha()
        with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(lambda _:self.apply(),range(4)))
        self.assertTrue(all(r['targets'][0]['status']=='delivered' for r in results))
        self.assertEqual(len(self.registry.rows),1)

    def test_invalid_receipt_never_reports_delivery_success(self):
        self.only_alpha()
        def bad(target,request):
            result=self.send(target,request)
            if request['action']=='deliver':result['nonce']='f'*32
            return result
        self.assertEqual(self.apply(send=bad)['targets'][0]['status'],'failed')
        self.assertTrue(self.bootstrap().exists())
        self.assertEqual(self.apply()['targets'][0]['status'],'delivered')

    def test_embedded_remote_loads_under_isolated_python_with_empty_home(self):
        target=dict(self.value['targets'][0],user=pwd.getpwuid(os.getuid()).pw_name)
        request=self.d.request(target,'probe')
        env={'HOME':target['home'],'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'}
        result=subprocess.run(['/bin/sh','-c',self.d.remote_command()],input=canonical(request),
                              env=env,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr.decode())
        reply=json.loads(result.stdout);self.assertEqual(reply['state'],'empty')
        self.assertEqual(reply['nonce'],request['nonce']);self.assertLess(len(self.d.remote_command()),65536)

    def test_ssh_arguments_are_strict_and_contain_no_private_payload(self):
        target=self.value['targets'][0]
        argv=self.d.ssh_arguments(target)
        for option in ['BatchMode=yes','StrictHostKeyChecking=yes','ForwardAgent=no','ClearAllForwardings=yes']:
            self.assertIn(option,argv)
        self.assertIn('-T',argv);self.assertIn('-l',argv)
        self.assertNotIn(target['home'],' '.join(argv))
        self.assertNotIn('accept-new',' '.join(argv))

    def test_default_cli_plan_needs_no_azure_sdk_or_login(self):
        path=self.root/'inventory.json';path.write_bytes(canonical(self.value))
        result=subprocess.run([sys.executable,'-B',str(SOURCE/'packaging/cloud/admin.py'),
            '--account','fixtureaccount','--subscription','fixture-subscription','fleet',
            '--inventory',str(path),'--state',str(self.state)],
            env={'HOME':str(self.root),'PATH':'/usr/bin:/bin'},capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr.decode())
        self.assertEqual(json.loads(result.stdout)['status'],'planned');self.assertFalse(self.state.exists())

    def test_transport_bounds_output_and_never_exposes_child_diagnostics(self):
        target=self.value['targets'][0];payload=self.d.request(target,'probe')
        for program,error in [("import sys;sys.stderr.write('PRIVATE-TOKEN');sys.exit(23)",'ssh-exit-23'),
                              ("print('x'*70000)",'ssh-output-too-large'),
                              ("print('PRIVATE-TOKEN')",'invalid-ssh-response')]:
            with self.subTest(error=error),patch.object(self.d,'ssh_arguments',return_value=[sys.executable,'-I','-c',program]):
                with self.assertRaisesRegex(self.d.DeliveryError,'^'+error+'$'):
                    self.d.ssh(target,payload)

    def test_real_ssh_delivery_retry_and_untrusted_host_refusal(self):
        sshd='/usr/sbin/sshd'
        if not (os.access(sshd,os.X_OK) and shutil.which('ssh') and shutil.which('ssh-keygen')):
            self.skipTest('OpenSSH server/client unavailable')
        keys=private_dir(self.root/'keys');auth=[]
        for name in ['host','alpha','beta']:
            subprocess.run(['ssh-keygen','-q','-t','ed25519','-N','','-f',str(keys/name)],check=True,capture_output=True)
            if name!='host':
                auth.append('environment="HOME=%s",environment="PATH=/usr/bin:/bin" %s' %
                    (self.root/name,(keys/(name+'.pub')).read_text().strip()))
        (self.root/'authorized_keys').write_text('\n'.join(auth)+'\n')
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0));port=listener.getsockname()[1]
        ver=subprocess.run([sshd,'-V'],capture_output=True,text=True).stderr
        match=re.search(r'OpenSSH_(\d+)\.(\d+)',ver)
        penalties=['PerSourcePenalties no'] if match and tuple(map(int,match.groups()))>=(9,8) else []
        config=self.root/'sshd_config';log=self.root/'sshd.log'
        config.write_text('\n'.join([f'Port {port}','ListenAddress 127.0.0.1',f'HostKey {keys/"host"}',
            f'PidFile {self.root/"sshd.pid"}',f'AuthorizedKeysFile {self.root/"authorized_keys"}',
            'PermitUserEnvironment yes','StrictModes no','UsePAM no','PasswordAuthentication no',
            'KbdInteractiveAuthentication no',*penalties])+'\n')
        server=subprocess.Popen([sshd,'-D','-f',str(config),'-E',str(log)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        def stop():
            if server.poll() is None:server.terminate()
            server.wait(timeout=10)
        self.addCleanup(stop)
        for _ in range(100):
            if (self.root/'sshd.pid').exists() or server.poll() is not None:break
            time.sleep(.05)
        self.assertIsNone(server.poll(),log.read_text() if log.exists() else 'sshd failed')
        known=self.root/'known_hosts';known.write_text('[127.0.0.1]:%d %s' % (port,(keys/'host.pub').read_text()))
        client=self.root/'ssh_config'
        client.write_text(''.join(f'Host {name}.example.test\n HostName 127.0.0.1\n Port {port}\n IdentityFile {keys/name}\n'
            for name in ['alpha','beta'])+f'Host *\n IdentitiesOnly yes\n UserKnownHostsFile {known}\n GlobalKnownHostsFile /dev/null\n')
        wrapper=private_dir(self.root/'tools');realssh=shutil.which('ssh')
        (wrapper/'ssh').write_text('#!/bin/sh\nexec '+shlex.quote(realssh)+' -F '+shlex.quote(str(client))+' "$@"\n')
        (wrapper/'ssh').chmod(0o700)
        for target in self.value['targets']:target['user']=pwd.getpwuid(os.getuid()).pw_name
        with patch.dict(os.environ,{'PATH':str(wrapper)+':/usr/bin:/bin','HOME':str(self.root)}):
            # Unknown host keys cannot issue grants and do not alter known_hosts.
            pinned=known.read_bytes();known.write_bytes(b'')
            refused=self.apply(send=self.d.ssh)
            self.assertEqual([x['status'] for x in refused['targets']],['failed','failed'])
            self.assertEqual(self.registry.rows,{});self.assertEqual(known.read_bytes(),b'')
            known.write_bytes(pinned)
            result=self.apply(send=self.d.ssh)
            self.assertEqual([x['status'] for x in result['targets']],['delivered','delivered'],result)
            before=[self.bootstrap(n).read_bytes() for n in ['alpha','beta']]
            self.assertNotEqual(json.loads(before[0])['token'],json.loads(before[1])['token'])
            self.assertEqual(self.apply(send=self.d.ssh)['status'],'applied')
            self.assertEqual(before,[self.bootstrap(n).read_bytes() for n in ['alpha','beta']])
            self.assertEqual(len(self.registry.rows),2)


if __name__=='__main__':unittest.main(verbosity=2)
