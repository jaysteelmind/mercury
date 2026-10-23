"""Export committed audit captures and complete legacy records without changing source stores."""
import copy
import fcntl
import gzip
import hashlib
import io
import os
from pathlib import Path
import re
import tempfile

from common import BatchCapacityError, CHUNK_BYTES, canonical, decode, digest, hex64, safe_path, store_id
from local import atomic, check, exists_at, open_at, open_root, private_dir, read_at


class SourceBusyError(ValueError):
    """The collector owns its lock; defer without treating it as a network failure."""


class Pack:
    def __init__(self, path, budget=256*1024*1024):
        self.path = private_dir(path)
        private_dir(self.path/'objects')
        self.files, self.paths, self.used = [], set(), 0
        self.budget = budget

    def add_stream(self, path, source):
        if path in self.paths: return
        if not safe_path(path): raise ValueError('unsafe archive path')
        chunks, size, sha = [], 0, hashlib.sha256()
        while True:
            data = source.read(CHUNK_BYTES)
            if not data: break
            sha.update(data); size += len(data)
            key = digest(data)
            dest = self.path/'objects'/key
            if not dest.exists():
                if self.used + len(data) > self.budget:
                    raise BatchCapacityError('staging budget reached; originals retained; increase staging_bytes')
                atomic(dest, data); self.used += len(data)
            elif dest.is_symlink() or digest(dest.read_bytes()) != key:
                raise ValueError('damaged staging object')
            chunks.append({'sha256': key, 'size': len(data)})
        self.files.append({'path': path, 'size': size, 'sha256': sha.hexdigest(), 'chunks': chunks})
        self.paths.add(path)

    def add_bytes(self, path, data):
        self.add_stream(path, io.BytesIO(data))


def segment_order(key):
    if not isinstance(key,str) or not re.fullmatch(r'\d{4}-\d\d-\d\d(?:~[1-9][0-9]*)?',key):
        raise ValueError('invalid audit segment')
    day, _, number = key.partition('~')
    return day, int(number or '1')


def object_copy(root, pack, kind, sha, expected):
    if not hex64(sha): raise ValueError('invalid evidence digest')
    logical = kind+'/'+sha+'.gz'
    if logical in pack.paths: return
    fd = open_at(root, '%s/sha256/%s/%s.gz' % (kind,sha[:2],sha))
    with os.fdopen(fd,'rb') as source:
        pack.add_stream(logical, source)
        source.seek(0)
        full, size = hashlib.sha256(), 0
        with gzip.GzipFile(fileobj=source) as plain:
            while True:
                data = plain.read(65536)
                if not data: break
                full.update(data); size += len(data)
        if full.hexdigest()!=sha or size!=expected: raise ValueError('evidence digest or length mismatch')


def export_audit(path, cursor, pack, max_records=32):
    root = open_root(path)
    lock, opened = None, {}
    selected = []
    try:
        lock = open_at(root,'.lock')
        try: fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
        except BlockingIOError: raise SourceBusyError('audit writer is busy; retry later')
        if exists_at(root,'DISABLED') or exists_at(root,'ENABLING'):
            raise ValueError('audit is disabled or changing state; uploads paused')
        inventory_bytes = read_at(root,'inventory.json')
        inventory = decode(inventory_bytes)
        source_id = inventory.get('store_id')
        if inventory.get('schema')!='maudit-v1-inventory' or not store_id(source_id):
            raise ValueError('invalid audit inventory')
        if cursor and cursor.get('store_id')!=source_id: raise ValueError('audit store identity changed')
        initial = cursor or {'store_id':source_id,'last_n':0,'last_seq':0,'segment':None,
                            'event_offset':0,'log_offset':0}
        if initial['segment'] and initial['segment'] not in inventory['days']:
            raise ValueError('previous audit segment disappeared')
        for key in sorted(inventory['days'],key=segment_order):
            if initial['segment'] and segment_order(key)<segment_order(initial['segment']): continue
            year,month=key.split('~')[0].split('-')[:2]
            logfd=open_at(root,'commits/%s/%s/%s.log'%(year,month,key),missing=True)
            if logfd is None:
                if key==initial['segment']: raise ValueError('previous completion log disappeared')
                continue
            with os.fdopen(logfd,'rb') as log:
                if key==initial['segment']:
                    log.seek(initial['anchor_start'])
                    anchor=log.read(initial['log_offset']-initial['anchor_start'])
                    if digest(anchor)!=initial['anchor_sha256']: raise ValueError('previous completion record changed')
                    log.seek(initial['log_offset'])
                    start=initial['event_offset']
                else: start=0
                while len(selected)<max_records:
                    at=log.tell(); line=log.readline(4*1024*1024+1)
                    if len(line)>4*1024*1024: raise ValueError('completion record exceeds bounded metadata limit')
                    if not line.endswith(b'\n'): break
                    record=decode(line)
                    if record.get('key')!=key: raise ValueError('completion segment mismatch')
                    if key not in opened:
                        day=inventory['days'][key]
                        sealed=day.get('state')=='sealed'
                        rel='events/%s/%s/%s.ndjson%s'%(year,month,key,'.gz' if sealed else '')
                        fd=open_at(root,rel)
                        opened[key]=(os.fdopen(fd,'rb'),sealed,day)
                    selected.append((key,record,line,at,log.tell(),start))
                    start=record['day_len']
                if len(selected)>=max_records: break
        fcntl.flock(lock,fcntl.LOCK_UN); os.close(lock); lock=None
        if not selected: return None
        # Every source descriptor/boundary is pinned. Compression, staging and validation happen unlocked.
        streams={}
        last=dict(initial)
        raw_refs,blob_refs={},{}
        for key,(file,sealed,day) in opened.items():
            if sealed:
                full=hashlib.sha256()
                for data in iter(lambda:file.read(65536),b''): full.update(data)
                if full.hexdigest()!=day.get('sha256'): raise ValueError('sealed segment digest mismatch')
                file.seek(0); streams[key]=gzip.GzipFile(fileobj=file)
            else: streams[key]=file
        for key,record,line,at,end,start in selected:
            if record['n']!=last['last_n']+1 or record['day_len']<start:
                raise ValueError('completion sequence or range mismatch')
            previous=(last.get('terminal') if key==last['segment'] else
                      digest(('maudit-v1 genesis\n'+source_id+'\n'+key).encode()))
            if record['prev_terminal']!=previous: raise ValueError('completion chain mismatch')
            stream=streams[key]; stream.seek(start)
            position=start; sequence=last['last_seq']; ids=record['ids']
            with tempfile.TemporaryFile() as events:
                for event_id in ids:
                    remaining=record['day_len']-position
                    raw=stream.readline(min(remaining+1,2*1024*1024+1))
                    if not raw.endswith(b'\n') or not 0<len(raw)<=remaining:
                        raise ValueError('committed event is incomplete or too large')
                    event=decode(raw)
                    if canonical(event)+b'\n'!=raw: raise ValueError('event is not canonical')
                    if event['event_id']!=event_id or event['seq']!=sequence+1 or event['prev']!=previous:
                        raise ValueError('event identity, sequence or chain mismatch')
                    expected=digest(previous.encode()+b'\n'+canonical({k:v for k,v in event.items() if k!='hash'}))
                    if event['hash']!=expected: raise ValueError('event digest mismatch')
                    src=event['source']; span=src['range']
                    if not isinstance(span,list) or len(span)!=2 or not all(type(n) is int for n in span) or not 0<=span[0]<=span[1]:
                        raise ValueError('invalid raw evidence range')
                    rawsha=src['digest']
                    if not isinstance(rawsha,str) or not rawsha.startswith('sha256:') or not hex64(rawsha[7:]):
                        raise ValueError('invalid raw evidence digest')
                    if record['identity'] is not None and (src['identity'],src['generation'],span,rawsha)!=(record['identity'],record['capture_generation'],record['range'],record['digest']):
                        raise ValueError('completion source claim mismatch')
                    raw_refs[rawsha[7:]]=span[1]-span[0]
                    content=event['content']
                    if content['blob'] is not None:
                        ref=content['blob']
                        if not isinstance(ref,str) or not ref.startswith('sha256:') or not hex64(ref[7:]): raise ValueError('invalid blob digest')
                        blob_refs[ref[7:]]=content['bytes']
                    events.write(raw); position+=len(raw); sequence=event['seq']; previous=event['hash']
                if position!=record['day_len'] or (sequence,previous)!=(record['last_seq'],record['terminal']):
                    raise ValueError('completion boundary mismatch')
                if record['first_seq']!=(last['last_seq']+1 if ids else None): raise ValueError('first sequence mismatch')
                events.seek(0); pack.add_stream('captures/%s/events.ndjson'%record['n'],events)
            if record['digest'] is not None:
                ref=record['digest']; span=record['range']
                if not isinstance(ref,str) or not ref.startswith('sha256:') or not hex64(ref[7:]): raise ValueError('invalid completion digest')
                raw_refs[ref[7:]]=span[1]-span[0]
            pack.add_bytes('captures/%s/commit.json'%record['n'],line)
            last={'store_id':source_id,'last_n':record['n'],'last_seq':sequence,'segment':key,
                  'event_offset':position,'log_offset':end,'terminal':previous,
                  'anchor_start':at,'anchor_sha256':digest(line)}
        for sha,size in raw_refs.items(): object_copy(root,pack,'raw',sha,size)
        for sha,size in blob_refs.items(): object_copy(root,pack,'blobs',sha,size)
        pack.add_bytes('meta/inventory.json',inventory_bytes)
        return last
    finally:
        if lock is not None: os.close(lock)
        for file,_,_ in opened.values(): file.close()
        os.close(root)


def legacy_generation(info):
    # Device numbers can change on remount. Birth time also distinguishes inode
    # reuse where available; ctime/mtime would change on ordinary appends.
    birth = getattr(info, 'st_birthtime', None)
    # Use the same float representation on Python versions with and without _ns.
    stamp = '-' if birth is None else float(birth).hex()
    return 'inode-v2:%s:%s' % (info.st_ino, stamp)


def legacy_continuation(saved, generation, inode):
    if saved == generation: return True
    # Old cursors have no birth time. Migrate only a matching inode; the caller
    # must still verify the acknowledged length and anchor before using its offset.
    old = re.fullmatch(r'[0-9]+:([0-9]+)', saved)
    return old is not None and int(old.group(1)) == inode


def export_legacy(path,cursor,pack,max_records=32):
    # Legacy captures predate private audit permissions. Read owned, non-world-writable
    # originals through pinned descriptors without chmod or rewriting their contents.
    root=open_root(path,private=False)
    try:
        if exists_at(root,'DISABLED'): raise ValueError('legacy collection disabled; uploads paused')
        iid=read_at(root,'install-id',private=False).decode().strip()
        if not store_id(iid): raise ValueError('invalid legacy install identity')
        if cursor and cursor.get('store_id')!=iid: raise ValueError('legacy store identity changed')
        updated=copy.deepcopy(cursor) if cursor else {'store_id':iid,'files':{}}
        eventdir=os.open('events',os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=root)
        try: check(eventdir,True,private=False); names=sorted(os.listdir(eventdir))
        finally: os.close(eventdir)
        count=0; blobs=set()
        for name in names:
            if not name.endswith('.ndjson') or '/' in name: continue
            fd=open_at(root,'events/'+name,private=False)
            with os.fdopen(fd,'rb') as source:
                stat=check(source.fileno(),private=False); generation=legacy_generation(stat)
                saved=updated['files'].get(name)
                if saved and legacy_continuation(saved['generation'],generation,stat.st_ino):
                    if stat.st_size<saved['offset']: raise ValueError('legacy file was truncated')
                    source.seek(saved['anchor_start'])
                    if digest(source.read(saved['offset']-saved['anchor_start']))!=saved['anchor_sha256']:
                        raise ValueError('legacy history changed behind its checkpoint')
                    source.seek(saved['offset'])
                    saved['generation']=generation
                while count<max_records and source.tell()<stat.st_size:
                    start=source.tell(); line=source.readline(min(stat.st_size-start+1,2*1024*1024+1))
                    if len(line)>2*1024*1024: raise ValueError('legacy record exceeds bounded reader limit')
                    if not line.endswith(b'\n') or source.tell()>stat.st_size: break
                    value=decode(line,integers_only=False)
                    if not isinstance(value,dict) or not (value.get('event_id') or
                            (value.get('schema')=='mforensic-v1' and value.get('v')==1 and type(value.get('seq')) is int)):
                        raise ValueError('invalid legacy event')
                    ref=value.get('blob')
                    if ref:
                        if not isinstance(ref,str) or not ref.startswith('sha256:') or not hex64(ref[7:]): raise ValueError('invalid legacy blob')
                        blobs.add(ref[7:])
                    key=digest((name+'\n'+generation).encode())
                    pack.add_bytes('legacy/'+key+'/'+str(start)+'.ndjson',line)
                    pack.add_bytes('legacy/'+key+'/source.json',canonical({'name':name,'generation':generation}))
                    updated['files'][name]={'generation':generation,'offset':source.tell(),'anchor_start':start,'anchor_sha256':digest(line)}
                    count+=1
            if count>=max_records: break
        if not count: return None
        for sha in blobs:
            fd=open_at(root,'blobs/sha256/'+sha[:2]+'/'+sha,private=False)
            with os.fdopen(fd,'rb') as blob:
                full=hashlib.sha256()
                for data in iter(lambda:blob.read(65536),b''): full.update(data)
                if full.hexdigest()!=sha: raise ValueError('legacy blob digest mismatch')
                blob.seek(0); pack.add_stream('blobs/'+sha,blob)
        pack.add_bytes('meta/install-id',iid.encode()+b'\n')
        return updated
    finally: os.close(root)
