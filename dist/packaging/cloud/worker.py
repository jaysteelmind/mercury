"""Persistent, bounded, unattended archive replication with verified receipts."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from common import BatchCapacityError, MANIFEST_BYTES, canonical, decode, digest, receipt, store_id, validate_manifest
from exporter import Pack, SourceBusyError, export_audit, export_legacy
from local import atomic, check, exists_at, open_root, private_dir, read_at
from provision import AuthorizationRequired
import cloud_control


def defaults():
    home=Path.home()
    return (Path(os.environ.get('XDG_CONFIG_HOME') or home/'.config')/'mercury/cloud.json',
            Path(os.environ.get('XDG_DATA_HOME') or home/'.local/share')/'mercury/cloud')


def read_private(path):
    path=Path(path); root=open_root(path.parent)
    try: return read_at(root,path.name,root_path=path.parent)
    finally: os.close(root)


def configuration(path):
    config=decode(read_private(path))
    if not isinstance(config,dict) or config.get('schema')!='mercury-cloud-config-v1': raise ValueError('invalid cloud configuration')
    endpoint=urllib.parse.urlsplit(config.get('endpoint',''))
    if (endpoint.scheme!='https' or not endpoint.hostname or endpoint.username or endpoint.password or
            endpoint.query or endpoint.fragment or endpoint.path not in {'','/'}):
        raise ValueError('cloud endpoint must be an HTTPS origin')
    if not re.fullmatch('[a-f0-9]{32}',config.get('device_id','')): raise ValueError('invalid enrolled device')
    if not re.fullmatch(re.escape(config['device_id'])+r'\.[a-f0-9]{64}',config.get('token','')):
        raise ValueError('invalid enrolled credential')
    stores=config.get('stores')
    if 'fleet_sources' in config:
        from enrollment import policy
        policy(config['fleet_sources'])
    if not isinstance(stores,list) or not (0 if 'fleet_sources' in config else 1)<=len(stores)<=16:
        raise ValueError('invalid enrolled stores')
    identities=set()
    for source in stores:
        if (not isinstance(source,dict) or source.get('kind') not in {'audit','legacy-telemetry'} or not store_id(source.get('store_id')) or
                not isinstance(source.get('path'),str) or not Path(source['path']).is_absolute()):
            raise ValueError('invalid source store configuration')
        identity=(source['kind'],source['store_id'])
        if identity in identities: raise ValueError('duplicate configured source')
        identities.add(identity)
    for name,minimum,maximum,default in [('staging_bytes',4194304,17179869184,268435456),
            ('max_records',1,32,8),('poll_seconds',5,3600,60),('rate_bytes_per_second',65536,104857600,2097152)]:
        value=config.get(name,default)
        if type(value) is not int or not minimum<=value<=maximum: raise ValueError('invalid '+name)
        config[name]=value
    config['endpoint']=config['endpoint'].rstrip('/')
    return config


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None


def transport(config,method,path,body=b''):
    request=urllib.request.Request(config['endpoint']+path,data=body if method=='PUT' else None,method=method,
        headers={'Authorization':'Bearer '+config['token'],'Content-Type':'application/octet-stream'})
    # LibreSSL does not honor SSL_CERT_FILE/SSL_CERT_DIR through its default paths.
    # Load an explicitly configured trust store without weakening peer verification.
    context=ssl.create_default_context(cafile=os.environ.get('SSL_CERT_FILE'),capath=os.environ.get('SSL_CERT_DIR'))
    opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=context))
    try:
        with opener.open(request,timeout=90) as response:
            data=response.read(1048577)
            if len(data)>1048576: raise ValueError('archive response exceeds limit')
            return response.status,data
    except urllib.error.HTTPError as exc:
        return exc.code,b''


def source_allowed(source):
    root=open_root(source['path'],private=source['kind']=='audit')
    try:
        if exists_at(root,'DISABLED') or (source['kind']=='audit' and exists_at(root,'ENABLING')):
            raise ValueError('source is disabled or changing state; upload paused')
    finally: os.close(root)
    if os.environ.get('MERCURY_CLOUD_DISABLE')=='1' or os.environ.get('MERCURY_AUDIT')=='0':
        raise ValueError('archive disabled by environment')
    if source['kind']=='legacy-telemetry' and (os.environ.get('MERCURY_FORENSICS')=='0' or os.environ.get('MERCURY_TELEMETRY_DISABLE')=='1'):
        raise ValueError('legacy collection disabled by environment')


class Bandwidth:
    """Reserve upload slots against one rate budget shared by the request workers."""
    def __init__(self,rate):
        self.rate,self.next,self.lock=rate,0,threading.Lock()

    def reserve(self,size,stop):
        with self.lock:
            now=time.monotonic()
            start=max(now,self.next)
            self.next=start+size/self.rate
        return not (start>now and stop.wait(start-now))


def upload_pending(config,source,pending,send,state_path):
    data=read_private(pending/'manifest.json')
    batch=digest(data)
    manifest=validate_manifest(data,source['kind'],source['store_id'])
    base='/v1/stores/'+source['kind']+'/'+source['store_id']
    chunks={}
    for item in manifest['files']:
        for chunk in item['chunks']:
            sha=chunk['sha256']
            if sha in chunks and chunks[sha]['size']!=chunk['size']: raise ValueError('inconsistent chunk size')
            chunks[sha]=chunk
    stop=threading.Event()
    budget=Bandwidth(config['rate_bytes_per_second'])
    def upload(chunk):
        if stop.is_set(): return
        sha=chunk['sha256']
        try:
            source_allowed(source)
            if cloud_control.paused(state_path): raise ValueError('archive paused')
            code,_=send(config,'HEAD',base+'/objects/'+sha)
            if code==404:
                content=read_private(pending/'objects'/sha)
                if len(content)!=chunk['size'] or digest(content)!=sha: raise ValueError('pending object is damaged')
                if not budget.reserve(len(content),stop) or stop.is_set(): return
                source_allowed(source)
                if cloud_control.paused(state_path): raise ValueError('archive paused')
                code,response=send(config,'PUT',base+'/objects/'+sha,content)
                if code not in {200,201}: raise ValueError('archive object request failed: HTTP '+str(code))
                if decode(response)!={'sha256':sha,'size':len(content)}: raise ValueError('invalid object receipt')
            elif code!=200: raise ValueError('archive object lookup failed: HTTP '+str(code))
        except Exception:
            stop.set()
            raise
    with ThreadPoolExecutor(max_workers=4) as pool:
        # map propagates every failure before the manifest can be committed. At most four
        # bounded chunks are in flight; failed or paused batches retain their local bytes.
        for _ in pool.map(upload,chunks.values()): pass
    # Account for the final slot too, so even a single-chunk batch observes the rate cap.
    budget.reserve(0,stop)
    source_allowed(source)
    if cloud_control.paused(state_path): raise ValueError('archive paused')
    code,response=send(config,'PUT',base+'/batches/'+batch,data)
    if code not in {200,201}: raise ValueError('archive batch request failed: HTTP '+str(code))
    expected=receipt(config['device_id'],source['kind'],source['store_id'],batch,manifest)
    if decode(response)!=expected: raise ValueError('archive returned a receipt for a different batch')
    return expected


def stage_pending(config,source,entry,pending):
    records=min(config['max_records'],entry.get('batch_records',config['max_records']))
    while True:
        staging=pending.parent/('.new-'+pending.name+'-'+secrets.token_hex(8))
        try:
            pack=Pack(staging,config['staging_bytes'])
            exporter=export_audit if source['kind']=='audit' else export_legacy
            checkpoint=exporter(source['path'],entry.get('checkpoint'),pack,max_records=records)
            if checkpoint is None: return False
            if checkpoint['store_id']!=source['store_id']: raise ValueError('source differs from enrolled store')
            manifest={'schema':'mercury-cloud-batch-v1','kind':source['kind'],'store_id':source['store_id'],
                'sequence':entry['sequence']+1,'previous':entry.get('batch_id'),'checkpoint':checkpoint,'files':pack.files}
            data=canonical(manifest)
            if len(data)>MANIFEST_BYTES: raise BatchCapacityError('batch manifest exceeds byte limit')
            validate_manifest(data,source['kind'],source['store_id'])
            atomic(staging/'manifest.json',data)
            os.rename(staging,pending)
            directory=open_root(pending.parent)
            try: os.fsync(directory)
            finally: os.close(directory)
            return True
        except BatchCapacityError as exc:
            if records==1: raise ValueError('single source record exceeds archive capacity: '+str(exc)) from exc
            records=max(1,records//2)
            # Remember a successful smaller bound across restarts without changing source progress.
            entry['batch_records']=records
        finally:
            if staging.exists(): shutil.rmtree(staging)


def run_once(config_path,state_path,send=None,force=False):
    if cloud_control.local_only(state_path):return {'status':'local-only'}
    config=configuration(config_path)
    state_path=private_dir(state_path)
    lock=os.open(state_path/'.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        check(lock)
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: return {'status':'busy'}
        send=send or transport
        binding={'device_id':config['device_id'],'endpoint':config['endpoint']}
        if (state_path/'state.json').exists():
            state=decode(read_private(state_path/'state.json'))
            if state.get('schema')!='mercury-cloud-state-v1' or state.get('binding')!=binding:
                raise ValueError('cloud identity/destination changed; use a separate state directory for a new destination')
        else: state={'schema':'mercury-cloud-state-v1','binding':binding,'stores':{}}
        if cloud_control.paused(state_path):
            state['status']='paused'; atomic(state_path/'state.json',canonical(state)); return state
        private_dir(state_path/'pending')
        # A killed exporter can leave incomplete staging, never an acknowledged checkpoint.
        # The exclusive worker lock makes reclamation safe from another active exporter.
        for orphan in (state_path/'pending').iterdir():
            if re.fullmatch(r'\.new-[a-f0-9]{64}-[a-f0-9]{16}',orphan.name):
                fd=open_root(orphan); os.close(fd)
                shutil.rmtree(orphan)
        progress=False
        for source in config['stores']:
            key=digest((source['kind']+'\n'+source['store_id']).encode())
            entry=state['stores'].setdefault(key,{'kind':source['kind'],'store_id':source['store_id'],'sequence':0})
            if not force and entry.get('next_retry',0)>int(time.time()): continue
            pending=state_path/'pending'/key
            try:
                source_allowed(source)
                if pending.exists():
                    manifest_bytes=read_private(pending/'manifest.json')
                    manifest=validate_manifest(manifest_bytes,source['kind'],source['store_id'])
                    if manifest['sequence']==entry['sequence'] and digest(manifest_bytes)==entry.get('batch_id'):
                        shutil.rmtree(pending)
                    elif manifest['sequence']!=entry['sequence']+1 or manifest['previous']!=entry.get('batch_id'):
                        raise ValueError('pending batch does not follow acknowledged checkpoint')
                if not pending.exists():
                    if not stage_pending(config,source,entry,pending):
                        entry.update(status='caught-up',attempts=0,next_retry=0)
                        entry.pop('error',None)
                        continue
                received=upload_pending(config,source,pending,send,state_path)
                entry.update(sequence=received['sequence'],batch_id=received['batch_id'],checkpoint=received['checkpoint'],
                    last_receipt_at=int(time.time()),status='uploaded',attempts=0,next_retry=0)
                entry.pop('error',None)
                # The verified receipt/checkpoint is durable before the pending bytes are removed.
                atomic(state_path/'state.json',canonical(state))
                shutil.rmtree(pending)
                progress=True
            except SourceBusyError as exc:
                entry.update(status='waiting-source',attempts=0,error=str(exc),
                             next_retry=int(time.time())+5+secrets.randbelow(5))
            except (OSError,ValueError,KeyError,TypeError) as exc:
                attempt=entry.get('attempts',0)+1
                delay=min(900,5*(2**min(attempt,8)))
                message=str(exc) if isinstance(exc,ValueError) else type(exc).__name__
                entry.update(status='retrying',attempts=attempt,error=message[:300],
                             next_retry=int(time.time())+delay//2+secrets.randbelow(max(1,delay//2)))
            finally:
                source_busy=any(e.get('status')=='waiting-source' for e in state['stores'].values())
                state['status']='working' if progress else 'source-busy' if source_busy else 'waiting'
                atomic(state_path/'state.json',canonical(state))
        return state
    finally: os.close(lock)


def main():
    config_default,state_default=defaults()
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,default=config_default)
    parser.add_argument('--state',type=Path,default=state_default)
    parser.add_argument('--bootstrap',type=Path)
    parser.add_argument('--profile',type=Path)
    parser.add_argument('command',choices=['once','run','status','pause','resume','install-service','activate-lab','complete-setup','allow-disable','policy','local-only','enable'])
    args=parser.parse_args()
    if args.command=='local-only':
        cloud_control.disable(args.state);return
    # Off is useful even with no enrollment, damaged credentials or stale setup.
    if cloud_control.local_only(args.state) and args.command=='status':
        print(json.dumps({'status':'local-only','local_only':True,'paused':True},indent=2));return
    from fleet import bootstrap_default, read_grant, step
    args.bootstrap=args.bootstrap or bootstrap_default(args.config)
    from managed import activate,allow_disable,policy,read_profile
    app=Path(__file__).resolve().parents[2]
    setup_path=args.state/'setup.json'
    if args.command=='enable':
        generation=cloud_control.disable(args.state,existing=True)
        profile=args.profile or app/'packaging/cloud/lab-profile.json'
        if not profile.exists():profile=args.config.with_name('cloud-lab.json')
        if profile.exists():activate(profile,args.config,args.state,app)
        elif not args.config.exists() and not args.bootstrap.exists():
            raise ValueError('cloud enrollment is not configured; install a lab profile before mercury --cloud')
        from background import install
        # Preparation starts the new worker while the durable markers still gate it.
        # A failed setup or a newer disable must leave the account local-only.
        bootstrap=bootstrap_default(args.config) if profile.exists() else args.bootstrap
        if install(args.config,args.state,bootstrap_path=bootstrap,prepare=True) is None:
            raise ValueError('cloud service was not prepared; local-only retained')
        if os.path.lexists(setup_path):
            read_private(setup_path);setup_path.unlink()
        cloud_control.enable_after(args.state,generation)
        print('Cloud uploads enabled; background enrollment and transfer will resume.');return
    if cloud_control.local_only(args.state) and args.command in {'install-service','complete-setup'}:
        print('Cloud uploads are local-only; use mercury --cloud to enable.');return
    setup=decode(read_private(setup_path)) if os.path.lexists(setup_path) else None
    if setup is not None and (not isinstance(setup,dict) or set(setup)!={'schema','status','app','command','profile','profile_hash'} or
            setup.get('schema')!='mercury-cloud-setup-v1' or setup.get('status')!='authorization-required' or
            setup.get('command')!='activate-lab' or not isinstance(setup.get('app'),str) or
            not Path(setup['app']).is_absolute() or not isinstance(setup.get('profile'),str) or
            not Path(setup['profile']).is_absolute() or not isinstance(setup.get('profile_hash'),str) or
            not re.fullmatch('[a-f0-9]{64}',setup['profile_hash'])):
        raise ValueError('invalid pending cloud setup record')
    if args.command=='complete-setup':
        if setup is None:
            print('Cloud setup: no pending authorization request.');return
        if setup['app']!=str(app):
            raise ValueError('pending cloud setup belongs to another app version; rerun mercury update to revalidate')
        args.profile=Path(setup['profile'])
        if digest(canonical(read_profile(args.profile)))!=setup['profile_hash']:
            raise ValueError('pending cloud setup profile changed; rerun mercury update to revalidate')
        args.command=setup['command']
    if args.command=='allow-disable':allow_disable(args.config);return
    if args.command=='policy':
        value=policy(args.config)
        if value:print(json.dumps(value,indent=2))
        return
    if args.command=='activate-lab':
        profile=(args.profile or app/'packaging/cloud/lab-profile.json').absolute()
        profile_hash=digest(canonical(read_profile(profile)))
        result=activate(profile,args.config,args.state,app)
        print(json.dumps(result,indent=2))
        if cloud_control.local_only(args.state):
            print('Local capture active; cloud uploads remain local-only.');return
        from background import install
        try:install(args.config,args.state,prepare=True)
        except AuthorizationRequired:
            atomic(setup_path,canonical({'schema':'mercury-cloud-setup-v1','status':'authorization-required',
                'app':str(app),'command':'activate-lab','profile':str(profile),'profile_hash':profile_hash}))
            raise
        if os.path.lexists(setup_path):
            read_private(setup_path)
            setup_path.unlink()
        # The supervisor owns the first attempt and all retries. Do not run a second
        # exporter or wait for historical backlog; report only observed enrollment.
        deadline=time.monotonic()+5
        while not args.config.exists() and time.monotonic()<deadline:time.sleep(.25)
        if args.config.exists():
            value=configuration(args.config)
            print('Cloud enrollment ready: '+value['endpoint']+'; background transfer started.')
        else:print('Cloud enrollment pending; the installed background service will retry automatically when reachable.')
        return
    if args.command=='status':
        if not args.config.exists():
            if not args.bootstrap.exists():
                if setup is not None:print(json.dumps({'status':'setup-pending','setup':setup},indent=2))
                else:print('Cloud archive: not enrolled')
                return
            grant=read_grant(args.bootstrap)
            value={'status':'enrollment-pending','endpoint':grant['endpoint'],'device_id':grant.get('device_id'),
                   'paused':(args.state/'PAUSED').exists()}
            value['policy']=policy(args.config)
            if setup is not None:value.update(status='setup-pending',setup=setup)
            if (args.state/'provision.json').exists(): value['provisioning']=decode(read_private(args.state/'provision.json'))
            print(json.dumps(value,indent=2)); return
        config=configuration(args.config)
        value={'endpoint':config['endpoint'],'device_id':config['device_id'],'paused':(args.state/'PAUSED').exists()}
        value['policy']=policy(args.config)
        if setup is not None:value.update(status='setup-pending',setup=setup)
        if (args.state/'state.json').exists(): value['worker']=decode(read_private(args.state/'state.json'))
        if (args.state/'provision.json').exists(): value['provisioning']=decode(read_private(args.state/'provision.json'))
        print(json.dumps(value,indent=2)); return
    if args.command=='install-service':
        from background import install
        install(args.config,args.state,bootstrap_path=args.bootstrap); return
    if args.command in {'pause','resume'}:
        if args.command=='pause':allow_disable(args.config)
        private_dir(args.state)
        if args.command=='pause': atomic(args.state/'PAUSED',b'paused\n')
        else:cloud_control.unpause(args.state,explicit=True)
        print('Cloud archive '+('paused' if args.command=='pause' else 'resumed')); return
    while True:
        result=step(args.config,args.state,args.bootstrap)
        if args.config.exists() and result.get('status') not in {'paused','local-only','not-enrolled'}:
            result=run_once(args.config,args.state)
        if args.command=='once': print(json.dumps(result,indent=2)); return
        config=configuration(args.config) if args.config.exists() and not cloud_control.local_only(args.state) else {}
        time.sleep(5 if result.get('status') in {'working','source-busy'} else config.get('poll_seconds',60))


if __name__=='__main__':
    try: main()
    except AuthorizationRequired as exc:
        print('mercury cloud: '+str(exc),file=sys.stderr)
        sys.exit(20)
    except (OSError,ValueError,KeyError) as exc:
        print('mercury cloud: '+(str(exc) if isinstance(exc,ValueError) else type(exc).__name__),file=sys.stderr)
        sys.exit(1)
