"""Cloud archive failure tests; temporary stores and synthetic bytes only."""
import hashlib
import base64
import fcntl
import gzip
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import subprocess
import shutil
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

SOURCE = Path(sys.argv.pop(1)).resolve()
sys.path.insert(0, str(SOURCE / 'packaging/cloud'))
from service import Application
from common import canonical, digest
from exporter import Pack, export_audit, export_legacy
from worker import run_once


class MemoryBackend:
    def __init__(self):
        self.devices, self.objects = {}, {}
        self.fail_writes = False
        self.lock = threading.Lock()

    def device(self, device): return self.devices.get(device)
    def get(self, *key): return self.objects.get(key)
    def put(self, *args):
        key, data = args[:-1], args[-1]
        with self.lock:
            if self.fail_writes: raise OSError('synthetic storage failure')
            if key in self.objects: return False
            self.objects[key] = data
            return True


class ReceiverTests(unittest.TestCase):
    def setUp(self):
        self.backend = MemoryBackend()
        self.device = 'a' * 32
        self.secret = 'b' * 64
        self.store = 'c' * 32
        self.token = self.device + '.' + self.secret
        self.backend.devices[self.device] = {
            'schema': 'mercury-cloud-device-v1', 'enabled': True,
            'token_sha256': digest(self.secret.encode()),
            'stores': [{'kind': 'audit', 'store_id': self.store}],
        }
        self.app = Application(self.backend)
        self.base = '/v1/stores/audit/' + self.store

    def request(self, method, path, body=b'', token='default', length=None):
        environ = {'REQUEST_METHOD': method, 'PATH_INFO': path, 'QUERY_STRING': '',
                   'CONTENT_TYPE': 'application/octet-stream',
                   'CONTENT_LENGTH': str(len(body) if length is None else length),
                   'wsgi.input': io.BytesIO(body)}
        if token == 'default': token = self.token
        if token is not None: environ['HTTP_AUTHORIZATION'] = 'Bearer ' + token
        status = []
        result = b''.join(self.app(environ, lambda s, h: status.append(int(s.split()[0]))))
        return status[0], json.loads(result) if result else None

    def upload(self, data=b'fixture archive chunk'):
        sha = digest(data)
        response = self.request('PUT', self.base + '/objects/' + sha, data)
        self.assertIn(response[0], [200,201])
        return {'sha256': sha, 'size': len(data)}

    def manifest(self, chunk=None, previous=None, sequence=1):
        chunk = chunk or self.upload()
        return {'schema': 'mercury-cloud-batch-v1', 'kind': 'audit', 'store_id': self.store,
                'sequence': sequence, 'previous': previous, 'checkpoint': {'last_n': sequence},
                'files': [{'path': 'captures/1/events.ndjson', 'size': chunk['size'],
                           'sha256': chunk['sha256'], 'chunks': [chunk]}]}

    def commit(self, manifest):
        body = canonical(manifest)
        return self.request('PUT', self.base + '/batches/' + digest(body), body)

    def test_every_data_route_requires_authentication(self):
        sha = digest(b'fixture')
        for method, path, body in [('PUT','/objects/'+sha,b'fixture'),
                                   ('HEAD','/objects/'+sha,b''),
                                   ('PUT','/batches/'+sha,b'{}'),
                                   ('GET','/batches/'+sha,b'')]:
            self.assertEqual(self.request(method, self.base+path, body, token=None)[0], 401)
        self.assertEqual(self.backend.objects, {})

    def test_unknown_predictable_and_revoked_tokens_are_denied(self):
        path = self.base + '/objects/' + digest(b'x')
        for token in ['bad', self.device+'.'+hashlib.sha256(('tok:'+self.device).encode()).hexdigest(), 'd'*32+'.'+self.secret]:
            self.assertEqual(self.request('PUT', path, b'x', token=token)[0], 401)
        self.backend.devices[self.device]['enabled'] = False
        self.assertEqual(self.request('PUT', path, b'x')[0], 401)

    def test_store_and_device_isolation(self):
        chunk = self.upload()
        other = 'd'*32
        self.backend.devices[other] = dict(self.backend.devices[self.device])
        path = self.base+'/objects/'+chunk['sha256']
        self.assertEqual(self.request('HEAD', path, token=other+'.'+self.secret)[0], 404)
        self.assertEqual(self.request('HEAD', path.replace(self.store,'e'*32))[0], 403)
        self.assertEqual(self.request('HEAD', path.replace('/audit/','/legacy-telemetry/'))[0], 403)

    def test_wrong_hash_and_truncated_body_write_nothing(self):
        path = self.base+'/objects/'+digest(b'good')
        self.assertEqual(self.request('PUT', path, b'bad')[0], 422)
        self.assertEqual(self.request('PUT', path, b'good', length=9)[0], 400)
        self.assertEqual(self.backend.objects, {})

    def test_oversize_rejected_before_read(self):
        self.assertEqual(self.request('PUT', self.base+'/objects/'+digest(b'x'), b'x', length=4194305)[0], 413)

    def test_identical_object_is_idempotent_and_conflict_fails(self):
        data = b'durable fixture'
        chunk = self.upload(data)
        self.assertEqual(self.request('PUT', self.base+'/objects/'+chunk['sha256'], data)[0], 200)
        self.assertEqual(len(self.backend.objects), 1)
        self.backend.objects[('audit', self.device, self.store, 'objects', chunk['sha256'])] = b'corruption'
        self.assertEqual(self.request('PUT', self.base+'/objects/'+chunk['sha256'], data)[0], 409)

    def test_missing_dependency_cannot_produce_receipt(self):
        chunk = {'sha256': digest(b'missing'), 'size':7}
        self.assertEqual(self.commit(self.manifest(chunk))[0], 409)
        self.assertFalse(any(k[3]=='batches' for k in self.backend.objects))

    def test_lost_response_replay_returns_same_receipt(self):
        manifest = self.manifest()
        first = self.commit(manifest)
        second = self.commit(manifest)
        self.assertEqual(first[0], 201)
        self.assertEqual(second[0], 200)
        self.assertEqual(first[1], second[1])
        self.assertEqual(first[1]['batch_id'], digest(canonical(manifest)))
        self.assertEqual(first[1]['device_id'], self.device)
        self.assertEqual(sum(k[3]=='batches' for k in self.backend.objects), 1)

    def test_chain_requires_existing_parent_and_next_sequence(self):
        first = self.manifest()
        self.commit(first)
        self.assertEqual(self.commit(self.manifest(previous='0'*64,sequence=2))[0], 409)
        parent = digest(canonical(first))
        self.assertEqual(self.commit(self.manifest(previous=parent,sequence=5))[0], 409)
        self.assertEqual(self.commit(self.manifest(previous=parent,sequence=2))[0], 201)

    def test_paths_duplicates_and_noncanonical_manifests_rejected(self):
        for path in ['../token', '/root/token', 'a/../b', 'a\\b', 'a//b']:
            manifest = self.manifest()
            manifest['files'][0]['path'] = path
            self.assertEqual(self.commit(manifest)[0], 422)
        manifest = self.manifest()
        manifest['files'].append(manifest['files'][0])
        self.assertEqual(self.commit(manifest)[0], 422)
        raw = b'{"schema":1,"schema":2}'
        self.assertEqual(self.request('PUT', self.base+'/batches/'+digest(raw),raw)[0], 422)

    def test_backend_failure_does_not_acknowledge(self):
        self.backend.fail_writes = True
        self.assertEqual(self.request('PUT',self.base+'/objects/'+digest(b'x'),b'x')[0],503)
        self.assertEqual(self.backend.objects,{})

    def test_concurrent_identical_writes_commit_once(self):
        data=b'concurrent immutable object'
        path=self.base+'/objects/'+digest(data)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(lambda _:self.request('PUT',path,data),range(4)))
        self.assertEqual(sorted(row[0] for row in results),[200,200,200,201])
        self.assertEqual(len(self.backend.objects),1)


class AuditFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='mercury-cloud-fixture-')
        self.root = Path(self.temp.name)
        self.store = self.root/'audit'
        self.env = {k:v for k,v in os.environ.items() if not k.startswith('MERCURY_')}
        self.env.update(HOME=str(self.root),MERCURY_AUDIT_NOW='2026-10-20T10:00:00.000Z')
        self.run_store('init',self.store)

    def tearDown(self): self.temp.cleanup()

    def run_store(self, *args, data=None, fault=None, day=None):
        env = dict(self.env)
        if fault: env['MERCURY_AUDIT_FAULT'] = fault
        if day: env['MERCURY_AUDIT_NOW'] = day
        return subprocess.run(['perl',str(SOURCE/'packaging/audit/store.pl'),*map(str,args)],
                              input=data,env=env,capture_output=True)

    def capture(self, data=b'fixture', start=0, fault=None, day=None, texts=None):
        item = {'source':{'kind':'dispatch-log','identity':'home=/fixture|stream=fixture',
                          'generation':'1:2:0','coverage':'append-stream','format':None,'parser_version':'fixture'},
                'range':[start,start+len(data)],'cursor':start+len(data),'raw_b64':base64.b64encode(data).decode(),
                'events':[{'discriminator':'record','ts':None,'home':'/fixture','project_id':'p',
                           'task_id':None,'launch_id':None,'session_id':None,'actor':'mercury','role':None,
                           'kind':'mercury-dispatch','labels':{},'summary':'fixture','text':data.decode(),
                           'links':{},'flags':[]}]}
        if texts is not None:
            prototype=item['events'][0]
            item['events']=[dict(prototype,discriminator=str(i),text=text) for i,text in enumerate(texts)]
        result=self.run_store('commit',self.store,'-',data=canonical(item)+b'\n',fault=fault,day=day)
        self.assertEqual(result.returncode,9 if fault else 0,result.stderr.decode())

    def pack(self):
        p=self.root/('pack-'+str(len(list(self.root.glob('pack-*')))))
        return Pack(p,128*1024*1024)

    def file_bytes(self, pack, path):
        item=next(x for x in pack.files if x['path']==path)
        return b''.join((pack.path/'objects'/x['sha256']).read_bytes() for x in item['chunks'])

class ExportTests(AuditFixture):
    def test_uncommitted_tail_is_never_exported(self):
        self.capture(b'committed')
        self.capture(b'uncommitted',start=9,fault='after-events')
        pack=self.pack()
        cursor=export_audit(self.store,None,pack)
        self.assertEqual(cursor['last_n'],1)
        self.assertIn(b'committed',self.file_bytes(pack,'captures/1/events.ndjson'))
        self.assertNotIn('raw/'+digest(b'uncommitted')+'.gz',[x['path'] for x in pack.files])

    def test_completion_is_authority_even_when_indexes_are_stale(self):
        self.capture(b'after commit',fault='after-commit')
        pack=self.pack()
        self.assertEqual(export_audit(self.store,None,pack)['last_n'],1)

    def test_incremental_export_and_sealing(self):
        self.capture(b'first')
        pack=self.pack()
        cursor=export_audit(self.store,None,pack)
        self.capture(b'second',start=5,day='2026-10-21T01:00:00.000Z')
        second=self.pack()
        updated=export_audit(self.store,cursor,second)
        self.assertEqual(updated['last_n'],2)
        self.assertIn('captures/2/events.ndjson',[x['path'] for x in second.files])
        self.assertNotIn('captures/1/events.ndjson',[x['path'] for x in second.files])
        self.assertIsNone(export_audit(self.store,updated,self.pack()))

    def test_data_copy_runs_outside_source_lock(self):
        self.capture(b'lock fixture')
        pack=self.pack()
        add=pack.add_stream
        def checked(*args,**kwargs):
            with (self.store/'.lock').open('rb') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                fcntl.flock(lock,fcntl.LOCK_UN)
            return add(*args,**kwargs)
        pack.add_stream=checked
        export_audit(self.store,None,pack)

    def test_disabled_and_linked_evidence_refused(self):
        self.capture(b'private')
        (self.store/'DISABLED').touch(mode=0o600)
        with self.assertRaises(ValueError): export_audit(self.store,None,self.pack())
        (self.store/'DISABLED').unlink()
        raw=next((self.store/'raw').rglob('*.gz'))
        raw.unlink()
        raw.symlink_to('/etc/passwd')
        with self.assertRaises((ValueError,OSError)): export_audit(self.store,None,self.pack())

    def test_large_content_is_chunked_without_loss(self):
        data=b'x'*(5*1024*1024)
        pack=self.pack()
        pack.add_stream('blob/large',io.BytesIO(data))
        self.assertEqual(len(pack.files[0]['chunks']),2)
        self.assertEqual(self.file_bytes(pack,'blob/large'),data)
        self.assertEqual(pack.files[0]['sha256'],digest(data))

    def test_legacy_partial_line_waits_for_completion(self):
        legacy=self.root/'legacy'
        (legacy/'events').mkdir(parents=True,mode=0o700)
        (legacy/'install-id').write_text('fixture-install\n')
        event=legacy/'events/rec-fixture.ndjson'
        complete=canonical({'schema':'mrec-v1','event_id':'first','blob':None})+b'\n'
        event.write_bytes(complete+b'{"unfinished":')
        for p in [legacy,legacy/'events']: p.chmod(0o700)
        for p in [legacy/'install-id',event]: p.chmod(0o600)
        pack=self.pack()
        cursor=export_legacy(legacy,None,pack)
        self.assertEqual(cursor['files']['rec-fixture.ndjson']['offset'],len(complete))
        self.assertIsNone(export_legacy(legacy,cursor,self.pack()))

    def test_existing_legacy_permissions_do_not_require_source_rewrites(self):
        legacy=self.root/'legacy-permissions'
        (legacy/'events').mkdir(parents=True)
        (legacy/'install-id').write_text('fixture-install\n')
        event=legacy/'events/rec.ndjson'
        event.write_bytes(canonical({'schema':'mforensic-v1','v':1,'seq':1,'elapsed':1.25})+b'\n')
        legacy.chmod(0o775); (legacy/'events').chmod(0o775)
        (legacy/'install-id').chmod(0o664); event.chmod(0o664)
        cursor=export_legacy(legacy,None,self.pack())
        self.assertEqual(cursor['files']['rec.ndjson']['offset'],event.stat().st_size)
        self.assertEqual(event.stat().st_mode & 0o777,0o664)

    def test_oversized_legacy_record_is_reported_not_silently_skipped(self):
        legacy=self.root/'legacy-large'
        (legacy/'events').mkdir(parents=True,mode=0o700); legacy.chmod(0o700)
        (legacy/'install-id').write_text('fixture-install\n'); (legacy/'install-id').chmod(0o600)
        event=legacy/'events/rec.ndjson'
        event.write_bytes(canonical({'event_id':'big','text':'x'*(2*1024*1024)})+b'\n'); event.chmod(0o600)
        with self.assertRaisesRegex(ValueError,'exceeds'): export_legacy(legacy,None,self.pack())


class LegacyIdentityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='mercury-legacy-identity-')
        self.root = Path(self.temp.name)
        self.store = self.root/'legacy'
        (self.store/'events').mkdir(parents=True, mode=0o700)
        self.store.chmod(0o700)
        (self.store/'install-id').write_text('identity-fixture\n')
        (self.store/'install-id').chmod(0o600)
        self.event = self.store/'events/rec.ndjson'
        self.lines = [canonical({'event_id': str(n)})+b'\n' for n in range(3)]
        self.event.write_bytes(b''.join(self.lines)); self.event.chmod(0o600)
        self.inode = self.event.stat().st_ino
        self.number = 0

    def tearDown(self): self.temp.cleanup()

    def export(self, cursor=None, device=11, inode=None, birth=1000.125, limit=2, birth_ns=None):
        import exporter
        original = exporter.check
        file_inode = self.inode
        class Info:
            def __init__(self, info): self.info = info
            def __getattr__(self, name):
                if name == 'st_dev': return device
                if name == 'st_ino': return file_inode if inode is None else inode
                if name == 'st_birthtime':
                    if birth is None: raise AttributeError(name)
                    return birth
                if name == 'st_birthtime_ns':
                    if birth_ns is None: raise AttributeError(name)
                    return birth_ns
                return getattr(self.info, name)
        def checked(fd, *args, **kwargs):
            info = original(fd, *args, **kwargs)
            return Info(info) if info.st_ino == file_inode else info
        self.number += 1
        pack = Pack(self.root/('pack-'+str(self.number)))
        with patch.object(exporter, 'check', checked):
            result = export_legacy(self.store, cursor, pack, max_records=limit)
        records = []
        for item in pack.files:
            if item['path'].endswith('.ndjson'):
                records.append(b''.join((pack.path/'objects'/c['sha256']).read_bytes() for c in item['chunks']))
        return result, records

    def legacy_cursor(self):
        cursor, _ = self.export()
        # An existing installation has no historical birth time in its cursor.
        cursor['files']['rec.ndjson']['generation'] = '11:'+str(self.inode)
        return cursor

    def test_remount_skips_acknowledged_bytes_and_exports_only_tail(self):
        cursor, _ = self.export()
        after, records = self.export(cursor, device=12)
        self.assertEqual(records, self.lines[2:])
        self.assertEqual(after['files']['rec.ndjson']['offset'], self.event.stat().st_size)

    def test_old_device_inode_cursor_migrates_without_replay(self):
        cursor = self.legacy_cursor()
        saved = canonical(cursor)
        after, records = self.export(cursor, device=12)
        self.assertEqual(records, self.lines[2:])
        self.assertEqual(canonical(cursor), saved, 'export must not mutate the acknowledged cursor')
        self.assertIsNone(self.export(after, device=13)[0])

    def test_caught_up_old_cursor_does_not_create_empty_migration_batch(self):
        cursor, _ = self.export(limit=3)
        cursor['files']['rec.ndjson']['generation'] = '11:'+str(self.inode)
        self.assertEqual(self.export(cursor, device=12), (None, []))

    def test_no_birth_time_platform_still_survives_device_change(self):
        cursor, _ = self.export(birth=None)
        self.assertEqual(self.export(cursor, device=12, birth=None)[1], self.lines[2:])

    def test_python_birth_nanosecond_field_addition_does_not_change_identity(self):
        cursor, _ = self.export()
        after, records = self.export(cursor, device=12, birth_ns=1000125000000)
        self.assertEqual(records, self.lines[2:])
        self.assertEqual(after['files']['rec.ndjson']['generation'], cursor['files']['rec.ndjson']['generation'])

    def test_replacement_inode_exports_from_zero(self):
        cursor, _ = self.export()
        self.assertEqual(self.export(cursor, inode=self.inode+1, limit=3)[1], self.lines)

    def test_same_inode_different_birth_time_is_a_replacement(self):
        cursor, _ = self.export()
        self.assertEqual(self.export(cursor, birth=1001.125, limit=3)[1], self.lines)

    def test_old_cursor_replacement_inode_is_not_migrated(self):
        cursor = self.legacy_cursor()
        self.assertEqual(self.export(cursor, device=12, inode=self.inode+1, limit=3)[1], self.lines)

    def test_remount_does_not_hide_truncation(self):
        cursor = self.legacy_cursor()
        self.event.write_bytes(self.lines[0])
        with self.assertRaisesRegex(ValueError, 'truncated'): self.export(cursor, device=12)

    def test_remount_does_not_hide_changed_acknowledged_anchor(self):
        cursor = self.legacy_cursor()
        self.event.write_bytes(self.lines[0]+self.lines[1].replace(b'1', b'x')+self.lines[2])
        with self.assertRaisesRegex(ValueError, 'history changed'): self.export(cursor, device=12)

    def test_append_changes_timestamps_but_preserves_generation(self):
        cursor, _ = self.export(limit=3)
        generation = cursor['files']['rec.ndjson']['generation']
        extra = canonical({'event_id': 'append'})+b'\n'
        with self.event.open('ab') as f: f.write(extra)
        after, records = self.export(cursor, device=12)
        self.assertEqual(records, [extra])
        self.assertEqual(after['files']['rec.ndjson']['generation'], generation)

    def test_multifile_remount_continues_one_file_and_exports_replacement(self):
        other = self.store/'events/z.ndjson'
        other.write_bytes(canonical({'event_id': 'old-other'})+b'\n'); other.chmod(0o600)
        cursor, _ = self.export(limit=32)
        extra = canonical({'event_id': 'append'})+b'\n'
        with self.event.open('ab') as f: f.write(extra)
        replacement = self.root/'replacement'
        fresh = canonical({'event_id': 'new-other'})+b'\n'
        replacement.write_bytes(fresh); replacement.chmod(0o600)
        os.replace(replacement, other)
        after, records = self.export(cursor, device=12, limit=32)
        self.assertEqual(records, [extra, fresh])
        self.assertEqual(after['files']['rec.ndjson']['offset'], self.event.stat().st_size)
        self.assertEqual(after['files']['z.ndjson']['offset'], len(fresh))


class WorkerTests(AuditFixture):
    def setUp(self):
        super().setUp()
        self.capture(b'background fixture')
        self.backend=MemoryBackend()
        self.device='1'*32; self.secret='2'*64
        sid=json.loads((self.store/'inventory.json').read_text())['store_id']
        self.backend.devices[self.device]={'schema':'mercury-cloud-device-v1','enabled':True,
            'token_sha256':digest(self.secret.encode()),'stores':[{'kind':'audit','store_id':sid}]}
        self.app=Application(self.backend)
        self.cfg=self.root/'cloud.json'
        self.cfg.write_bytes(canonical({'schema':'mercury-cloud-config-v1','endpoint':'https://fixture.invalid',
            'device_id':self.device,'token':self.device+'.'+self.secret,
            'stores':[{'kind':'audit','store_id':sid,'path':str(self.store)}]}))
        self.cfg.chmod(0o600)
        self.state=self.root/'cloud-state'
        self.lost=False; self.wrong=False; self.offline=False

    def transport(self, config,method,path,body=b''):
        if self.offline: raise OSError('fixture offline')
        environ={'REQUEST_METHOD':method,'PATH_INFO':path,'QUERY_STRING':'',
                 'CONTENT_LENGTH':str(len(body)),'wsgi.input':io.BytesIO(body),
                 'HTTP_AUTHORIZATION':'Bearer '+config['token']}
        status=[]
        data=b''.join(self.app(environ,lambda s,h:status.append(int(s.split()[0]))))
        if method=='PUT' and '/batches/' in path:
            if self.lost: self.lost=False; raise OSError('fixture lost acknowledgement')
            if self.wrong: data=b'{"schema":"forged-receipt"}'
        return status[0],data

    def once(self): return run_once(self.cfg,self.state,self.transport,force=True)
    def entry(self): return next(iter(json.loads((self.state/'state.json').read_bytes())['stores'].values()))

    def test_offline_and_lost_ack_resume_without_cursor_loss(self):
        self.offline=True; self.once()
        self.assertEqual(self.entry().get('sequence',0),0)
        self.offline=False; self.lost=True; self.once()
        self.assertEqual(self.entry().get('sequence',0),0)
        self.once()
        self.assertEqual(self.entry()['checkpoint']['last_n'],1)
        self.assertEqual(sum(k[3]=='batches' for k in self.backend.objects),1)

    def test_invalid_receipt_cannot_advance_cursor(self):
        self.wrong=True; self.once()
        self.assertEqual(self.entry().get('sequence',0),0)
        self.wrong=False; self.once()
        self.assertEqual(self.entry()['sequence'],1)

    def test_upload_overlaps_at_most_four_requests_and_commits_after_dependencies(self):
        self.capture(b'more parallel chunks',start=40)
        ready=threading.Event(); excess=threading.Event(); release=threading.Event()
        lock=threading.Lock()
        active=0; peak=0
        def send(config,method,path,body=b''):
            nonlocal active,peak
            if '/objects/' not in path:
                self.assertEqual(active,0)
                return self.transport(config,method,path,body)
            with lock:
                active+=1; peak=max(peak,active)
                if active==4: ready.set()
                if active>4: excess.set()
            try:
                if method=='HEAD' and not release.wait(3): raise ValueError('request overlap deadline')
                return self.transport(config,method,path,body)
            finally:
                with lock: active-=1
        with ThreadPoolExecutor(max_workers=1) as runner:
            future=runner.submit(run_once,self.cfg,self.state,send,True)
            try:
                self.assertTrue(ready.wait(2),'four object requests should overlap')
                self.assertFalse(excess.wait(.1),'no fifth request may start while four are in flight')
            finally: release.set()
            future.result()
        self.assertEqual(self.entry()['sequence'],1)
        self.assertGreaterEqual(peak,4)
        self.assertLessEqual(peak,4)

    def test_parallel_object_failure_preserves_pending_until_receipt(self):
        failed=threading.Event()
        def send(config,method,path,body=b''):
            if method=='PUT' and '/objects/' in path and not failed.is_set():
                failed.set()
                return 503,b''
            return self.transport(config,method,path,body)
        run_once(self.cfg,self.state,send,force=True)
        self.assertTrue(failed.is_set())
        self.assertEqual(self.entry()['sequence'],0)
        self.assertFalse(any(key[3]=='batches' for key in self.backend.objects))
        self.once()
        self.assertEqual(self.entry()['sequence'],1)
        self.assertEqual(sum(key[3]=='batches' for key in self.backend.objects),1)

    def test_parallel_uploads_share_one_bandwidth_budget(self):
        from worker import Bandwidth
        waits=[]
        class Stop:
            def wait(self,delay): waits.append(delay); return False
        with patch('worker.time.monotonic',return_value=100):
            budget=Bandwidth(1024)
            with ThreadPoolExecutor(max_workers=4) as pool:
                self.assertTrue(all(pool.map(lambda _:budget.reserve(1024,Stop()),range(4))))
            self.assertTrue(budget.reserve(0,Stop()))
        self.assertEqual(sorted(waits),[1,2,3,4])

    def test_dense_captures_reduce_batch_size_without_loss_or_early_checkpoint(self):
        for capture in range(2):
            self.capture(('dense-'+str(capture)).encode(),start=20+capture*7,
                         texts=[('capture-%s-event-%s:'%(capture,event))+'x'*5000 for event in range(130)])
        self.lost=True; self.once()
        self.assertFalse(self.lost,'a smaller valid batch must reach the receiver')
        self.assertEqual(self.entry()['sequence'],0,'lost receipt must retain the source checkpoint')
        self.once()
        self.assertEqual(self.entry()['checkpoint']['last_n'],2)
        self.once()
        self.assertEqual(self.entry()['checkpoint']['last_n'],3)
        manifests=[json.loads(value) for key,value in self.backend.objects.items() if key[3]=='batches']
        self.assertEqual(len(manifests),2)
        self.assertTrue(all(len(m['files'])<=256 for m in manifests))
        blobs={f['path'] for m in manifests for f in m['files'] if f['path'].startswith('blobs/')}
        self.assertEqual(len(blobs),260)
        self.assertFalse(any(p.name.startswith('.new-') for p in (self.state/'pending').iterdir()))

    def test_single_capture_over_limit_is_explicit_and_does_not_loop_or_skip(self):
        self.once()
        self.capture(b'single dense',start=20,texts=['event-%s:'%event+'x'*5000 for event in range(260)])
        self.once()
        self.assertEqual(self.entry()['checkpoint']['last_n'],1)
        self.assertEqual(self.entry()['sequence'],1)
        self.assertIn('single source record',self.entry()['error'])

    def test_pause_and_audit_off_stop_network(self):
        self.offline=True; self.once(); self.offline=False
        (self.state/'PAUSED').touch(mode=0o600)
        self.once(); self.assertEqual(self.backend.objects,{})
        (self.state/'PAUSED').unlink()
        (self.store/'DISABLED').touch(mode=0o600)
        self.once(); self.assertEqual(self.backend.objects,{})

    def test_changed_pending_manifest_does_not_advance_checkpoint(self):
        self.offline=True; self.once()
        pending=next((self.state/'pending').glob('*/manifest.json'))
        manifest=json.loads(pending.read_bytes()); manifest['sequence']=3
        pending.write_bytes(canonical(manifest))
        self.offline=False; self.once()
        self.assertEqual(self.entry()['sequence'],0)
        self.assertEqual(self.backend.objects,{})

    def test_second_worker_does_not_race(self):
        self.once()
        with (self.state/'.lock').open('rb') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            result=self.once()
            self.assertEqual(result['status'],'busy')

    def test_busy_collector_defers_promptly_without_exponential_network_backoff(self):
        self.once()
        acknowledged=self.entry()['checkpoint']
        self.capture(b'after contention',start=40)
        with (self.store/'.lock').open('rb') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with patch('worker.time.time',return_value=1000):
                for _ in range(12):
                    result=self.once()
                    entry=self.entry()
                    self.assertEqual(entry['checkpoint'],acknowledged)
                    self.assertEqual(entry['sequence'],1)
                    self.assertEqual(entry['status'],'waiting-source')
                    self.assertEqual(entry['attempts'],0)
                    self.assertLessEqual(entry['next_retry'],1010)
                    self.assertEqual(result['status'],'source-busy')
        self.once()
        self.assertEqual(self.entry()['checkpoint']['last_n'],2)
        self.assertEqual(self.entry()['status'],'uploaded')

    def test_credentials_are_not_in_archive_or_status(self):
        self.once()
        for value in self.backend.objects.values(): self.assertNotIn(self.secret.encode(),value)
        self.assertNotIn(self.secret,(self.state/'state.json').read_text())

    def test_killed_staging_is_reclaimed_before_retry(self):
        self.offline=True; self.once()
        orphan=self.state/'pending'/('.new-'+'a'*64+'-'+'b'*16)
        orphan.mkdir(mode=0o700)
        (orphan/'partial').write_bytes(b'partial copy')
        self.offline=False; self.once()
        self.assertFalse(orphan.exists())
        self.assertEqual(self.entry()['sequence'],1)

    @patch('sys.platform','linux')
    def test_installed_worker_survives_source_removal_and_preserves_pause(self):
        from background import install
        self.offline=True; self.once()
        (self.state/'PAUSED').touch(mode=0o600)
        before=(self.state/'state.json').read_bytes()
        calls=[]
        def runner(args,**kwargs):
            calls.append(args)
            return subprocess.CompletedProcess(args,0)
        with patch.dict(os.environ,HOME=str(self.root)):
            release=install(self.cfg,self.state,runner=runner)
        unit=(self.state/'mercury-cloud.service').read_text()
        self.assertNotIn(self.secret,unit)
        self.assertIn('MemoryMax=256M',unit)
        self.assertNotIn(str(SOURCE),unit)
        result=subprocess.run([sys.executable,str(release/'worker.py'),'--config',str(self.cfg),
                               '--state',str(self.state),'once'],capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr.decode())
        self.assertEqual(json.loads(result.stdout)['status'],'paused')
        self.assertTrue((self.state/'PAUSED').exists())
        self.assertEqual(json.loads(before)['stores'],self.entry_state()['stores'])
        self.assertTrue(any('restart' in command for command in calls))

    def entry_state(self): return json.loads((self.state/'state.json').read_bytes())

    def test_unenrolled_install_has_no_service_side_effect(self):
        from background import install
        calls=[]
        self.assertIsNone(install(self.root/'absent.json',self.state,runner=lambda *a,**k:calls.append(a)))
        self.assertFalse(self.state.exists())
        self.assertEqual(calls,[])

    def test_public_cli_reports_unenrolled_without_creating_a_store(self):
        env=dict(self.env,XDG_CONFIG_HOME=str(self.root/'config'),XDG_DATA_HOME=str(self.root/'data'))
        result=subprocess.run([str(SOURCE/'bin/mercury'),'cloud','status'],env=env,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr.decode())
        self.assertIn(b'not enrolled',result.stdout)
        self.assertFalse((self.root/'data/mercury/cloud').exists())

    def test_initialized_home_has_working_cloud_command_without_enrollment(self):
        home=self.root/'initialized'
        env=dict(self.env,XDG_CONFIG_HOME=str(self.root/'config'),XDG_DATA_HOME=str(self.root/'data'),
                 MERCURY_TELEMETRY_DISABLE='1',MERCURY_CLAUDE_BIN='/bin/true',MERCURY_JAIHARNESS_BIN='/bin/true')
        result=subprocess.run([str(SOURCE/'bin/mercury'),'init',str(home)],env=env,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr.decode())
        result=subprocess.run([str(home/'bin/mercury'),'cloud','status'],env=env,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr.decode())
        self.assertIn(b'not enrolled',result.stdout)
        self.assertFalse((self.root/'config/mercury/cloud.json').exists())
        self.assertFalse((self.root/'config/systemd/user/mercury-cloud.service').exists())
        self.assertFalse((self.root/'data/mercury/cloud').exists())

    def test_public_cli_does_not_modify_its_installed_snapshot(self):
        installed=self.root/'installed'
        (installed/'bin').mkdir(parents=True)
        shutil.copy2(SOURCE/'bin/mercury-cloud',installed/'bin/mercury-cloud')
        modules=installed/'packaging/cloud';modules.mkdir(parents=True)
        for path in (SOURCE/'packaging/cloud').iterdir():
            if path.is_file():shutil.copy2(path,modules/path.name)
        before={str(p.relative_to(installed)) for p in installed.rglob('*')}
        env=dict(self.env,XDG_CONFIG_HOME=str(self.root/'config'),XDG_DATA_HOME=str(self.root/'data'))
        env.pop('PYTHONDONTWRITEBYTECODE',None);env.pop('PYTHONPYCACHEPREFIX',None)
        result=subprocess.run([str(installed/'bin/mercury-cloud'),'status'],env=env,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr.decode())
        self.assertIn(b'not enrolled',result.stdout)
        self.assertEqual({str(p.relative_to(installed)) for p in installed.rglob('*')},before)

    def test_python_cache_is_excluded_from_release_payload(self):
        tree=self.root/'package-source'
        cache=tree/'packaging/cloud/__pycache__';cache.mkdir(parents=True)
        (cache/'worker.cpython-313.pyc').write_bytes(b'generated cache fixture')
        for name in ['packaging/manifest.tsv','templates/workspace/generic/packaging/manifest.tsv']:
            with self.subTest(manifest=name):
                shutil.copy2(SOURCE/name,tree/'packaging/manifest.tsv')
                result=subprocess.run([str(SOURCE/'bin/mercury-package'),'classify','--source',str(tree)],
                                      env=self.env,capture_output=True)
                self.assertEqual(result.returncode,0,result.stderr.decode())
                self.assertIn(b'local-state\tpackaging/cloud/__pycache__/worker.cpython-313.pyc\t',result.stdout)

    def test_restore_verifies_bytes_and_refuses_corruption(self):
        from restore import restore
        self.once()
        entry=self.entry()
        source=json.loads(self.cfg.read_bytes())['stores'][0]
        def get(category,key): return self.backend.get('audit',self.device,source['store_id'],category,key)
        restored=restore(get,entry['batch_id'],'audit',source['store_id'],self.root/'restored')
        self.assertEqual(restored['batches'],1)
        files=list((self.root/'restored').rglob('*.ndjson'))
        self.assertEqual(len(files),1)
        self.assertIn(b'background fixture',files[0].read_bytes())
        chunk=next(k for k in self.backend.objects if k[3]=='objects')
        self.backend.objects[chunk]=b'corrupted'
        with self.assertRaises(ValueError): restore(get,entry['batch_id'],'audit',source['store_id'],self.root/'bad-restore')
        self.assertFalse((self.root/'bad-restore').exists())

    def test_restore_will_not_overwrite_existing_directory(self):
        from restore import restore
        target=self.root/'existing'; target.mkdir(); (target/'keep').write_text('keep')
        with self.assertRaises((ValueError,FileExistsError)):
            restore(lambda *args:None,'a'*64,'audit','b'*32,target)
        self.assertEqual((target/'keep').read_text(),'keep')

    def test_enrollment_retry_preserves_device_and_revocation_needs_explicit_rotation(self):
        from admin import enroll
        class Registry:
            def __init__(self): self.rows={}
            def device(self,key): return self.rows.get(key)
            def register(self,key,value,previous):
                if self.rows.get(key)!=previous: raise ValueError('registry changed')
                self.rows[key]=value
        registry=Registry()
        cfg=json.loads(self.cfg.read_bytes()); self.cfg.unlink()
        one=enroll(registry,cfg['endpoint'],cfg['stores'],self.cfg)
        first=self.cfg.read_bytes()
        self.assertEqual(one,enroll(registry,cfg['endpoint'],cfg['stores'],self.cfg))
        self.assertEqual(first,self.cfg.read_bytes())
        saved=json.loads(first)
        self.assertNotIn(saved['token'],json.dumps(registry.rows))
        self.assertEqual(self.cfg.stat().st_mode & 0o777,0o600)
        registry.rows[one]['enabled']=False
        with self.assertRaisesRegex(ValueError,'revoked'): enroll(registry,cfg['endpoint'],cfg['stores'],self.cfg)
        self.assertEqual(one,enroll(registry,cfg['endpoint'],cfg['stores'],self.cfg,rotate=True))
        self.assertNotEqual(first,self.cfg.read_bytes())
        self.assertTrue(registry.rows[one]['enabled'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
