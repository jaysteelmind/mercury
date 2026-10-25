"""Private, resumable enrollment using one-time or reusable lab grants."""
import os
from pathlib import Path
import secrets
import time

from common import canonical, decode, digest, store_id
from enrollment import credential, grant_config, identities, policy
from local import atomic, create, exists_at, locked, open_root, private_dir, read_at, recover_create
import cloud_control


def bootstrap_default(config_path):
    bootstrap=Path(config_path).with_name('cloud-bootstrap.json')
    lab=Path(config_path).with_name('cloud-lab.json')
    # Explicit managed activation preserves old one-time files but selects the lab.
    # activate() refuses to replace the grant of an outstanding pending claim.
    return lab if lab.exists() else bootstrap


def read_grant(path):
    from worker import read_private
    return grant_config(decode(read_private(path)))


def paused(state_path):
    return cloud_control.paused(state_path) or os.environ.get('MERCURY_CLOUD_DISABLE')=='1'


def resolve_sources(sources):
    policy(sources)
    home=Path.home()
    data=Path(os.environ.get('XDG_DATA_HOME') or home/'.local/share')
    defaults={'audit':Path(os.environ.get('MERCURY_AUDIT_STORE') or home/'.local/share/mercury/audit'),
              'legacy-telemetry':Path(os.environ.get('MERCURY_TELEMETRY_DIR') or data/'mercury/telemetry')}
    return policy([dict(source,path=source.get('path') or str(defaults[source['kind']])) for source in sources])


def discover(sources):
    found=[]; waiting=[]
    for source in resolve_sources(sources):
        kind=source['kind']
        try: root=open_root(source['path'],private=kind=='audit')
        except FileNotFoundError:
            waiting.append(kind); continue
        try:
            if exists_at(root,'DISABLED') or (kind=='audit' and exists_at(root,'ENABLING')):
                waiting.append(kind); continue
            name='inventory.json' if kind=='audit' else 'install-id'
            raw=read_at(root,name,missing=True,limit=1048576,private=kind=='audit')
            if raw is None: waiting.append(kind); continue
            if kind=='audit':
                inventory=decode(raw)
                if not isinstance(inventory,dict) or inventory.get('schema')!='maudit-v1-inventory':
                    raise ValueError('invalid audit source inventory')
                identity=inventory.get('store_id')
            else: identity=raw.decode('ascii').strip()
            if not store_id(identity): raise ValueError('invalid fleet source identity')
            found.append(dict(source,store_id=identity))
        finally: os.close(root)
    identities([{'kind':s['kind'],'store_id':s['store_id']} for s in found])
    return found,waiting


def step(config_path,state_path,bootstrap_path=None,send=None,now=None,force=False):
    from worker import configuration, read_private, transport
    config_path=Path(config_path); state_path=Path(state_path)
    if cloud_control.local_only(state_path):return {'status':'local-only'}
    bootstrap_path=Path(bootstrap_path or bootstrap_default(config_path))
    if not config_path.exists() and not bootstrap_path.exists(): return {'status':'not-enrolled'}
    private_dir(config_path.parent)
    with locked(config_path.parent/'.cloud-provision.lock'):
        recover_create(config_path)
        config=configuration(config_path) if config_path.exists() else None
        if config is not None and 'fleet_sources' not in config: return {'status':'enrolled'}
        grant=read_grant(bootstrap_path) if config is None else None
        private_dir(state_path)
        status_path=state_path/'provision.json'
        previous=decode(read_private(status_path)) if status_path.exists() else {}
        now=int(time.time()) if now is None else now
        if paused(state_path):
            return {'status':'paused'}
        if not force and previous.get('next_retry',0)>now: return previous
        send=send or transport
        try:
            if config is None:
                sources=resolve_sources(grant['sources'])
                is_lab=grant['schema']=='mercury-cloud-lab-v1'
                pending_path=config_path.with_name(config_path.name+'.pending')
                recover_create(pending_path)
                fingerprint=digest(canonical(grant))
                if pending_path.exists():
                    pending=decode(read_private(pending_path))
                    if pending.get('grant_sha256')!=fingerprint:
                        raise ValueError('pending enrollment belongs to a different grant; administrator recovery required')
                    device,_=credential(pending.get('token'))
                    if not is_lab and device!=grant['device_id']: raise ValueError('pending enrollment identity differs')
                else:
                    device=secrets.token_hex(16) if is_lab else grant['device_id']
                    pending={'grant_sha256':fingerprint,'token':device+'.'+secrets.token_hex(32)}
                    create(pending_path,canonical(pending))
                secret_hash=digest(pending['token'].split('.')[1].encode())
                claim={'schema':'mercury-cloud-claim-v1','token_sha256':secret_hash}
                route='/v1/enrollment'
                if is_lab:
                    claim.update(schema='mercury-cloud-lab-claim-v1',device_id=device)
                    route='/v1/enrollment/lab'
                if paused(state_path): return {'status':'paused'}
                code,response=send(grant,'PUT',route,canonical(claim))
                if code not in {200,201}: raise ValueError('enrollment request failed: HTTP '+str(code))
                expected={'schema':'mercury-cloud-enrolled-v1','device_id':device,'token_sha256':secret_hash}
                if decode(response)!=expected: raise ValueError('invalid enrollment receipt')
                config={'schema':'mercury-cloud-config-v1','endpoint':grant['endpoint'],
                        'device_id':device,'token':pending['token'],'stores':[],
                        'fleet_sources':sources}
                create(config_path,canonical(config))
                pending_path.unlink()
            if paused(state_path): return {'status':'paused'}
            found,waiting=discover(config['fleet_sources'])
            stores=list(config['stores'])
            for source in found:
                existing=[s for s in stores if (s['kind'],s['path'])==(source['kind'],source['path'])]
                if existing and existing[0]['store_id']!=source['store_id']:
                    raise ValueError('fleet source identity changed; administrator recovery required')
                if source not in stores: stores.append(source)
            desired=identities([{'kind':s['kind'],'store_id':s['store_id']} for s in stores])
            if stores!=config['stores']:
                if paused(state_path): return {'status':'paused'}
                code,response=send(config,'PUT','/v1/enrollment/stores',canonical({'stores':desired}))
                if code!=200: raise ValueError('store enrollment failed: HTTP '+str(code))
                expected={'schema':'mercury-cloud-stores-v1','device_id':config['device_id'],'stores':desired}
                if decode(response)!=expected: raise ValueError('invalid store enrollment receipt')
                config['stores']=stores
                atomic(config_path,canonical(config))
            result={'status':'enrolled','device_id':config['device_id'],'waiting_sources':waiting,
                    'attempts':0,'next_retry':now+60}
        except (OSError,ValueError,KeyError,TypeError) as exc:
            attempt=previous.get('attempts',0)+1
            delay=min(900,5*2**min(attempt,8))
            result={'status':'retrying','attempts':attempt,'next_retry':now+delay//2+secrets.randbelow(max(1,delay//2)),
                    'error':str(exc) if isinstance(exc,ValueError) else type(exc).__name__}
        atomic(status_path,canonical(result))
        return result
