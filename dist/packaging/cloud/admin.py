"""Administrator-only enrollment, revocation and verified restore using Azure CLI login."""
import argparse
import json
import logging
from pathlib import Path
import re
import secrets
import sys
import time

from common import canonical, decode, digest
from local import atomic, create, locked, private_dir, recover_create
from enrollment import grant_config, lab_config, origin, policy
from worker import configuration, defaults, read_private


class Registry:
    def __init__(self,account,subscription):
        from azure.identity import AzureCliCredential
        from azure.storage.blob import BlobServiceClient
        if not re.fullmatch('[a-z0-9]{3,24}',account): raise ValueError('invalid storage account')
        self.client=BlobServiceClient('https://'+account+'.blob.core.windows.net',
            credential=AzureCliCredential(subscription=subscription),connection_timeout=5,read_timeout=30,retry_total=2)
        self.etags={}

    def device(self,key):
        return self.registry('devices',key)

    def lab(self,key):
        return self.registry('labs',key)

    def registry(self,category,key):
        from azure.core.exceptions import ResourceNotFoundError
        blob=self.client.get_blob_client('control',category+'/'+key+'.json')
        try:
            download=blob.download_blob(max_concurrency=1)
            if download.size>65536: raise ValueError('device registry exceeds limit')
            self.etags[(category,key)]=download.properties.etag
            return decode(download.readall())
        except ResourceNotFoundError:
            self.etags[(category,key)]=None
            return None

    def register(self,key,value,previous):
        self.write_registry('devices',key,value,previous)

    def register_lab(self,key,value,previous):
        self.write_registry('labs',key,value,previous)

    def write_registry(self,category,key,value,previous):
        from azure.core import MatchConditions
        blob=self.client.get_blob_client('control',category+'/'+key+'.json')
        if previous is None: blob.upload_blob(canonical(value),overwrite=False)
        else:
            blob.upload_blob(canonical(value),overwrite=True,etag=self.etags[(category,key)],match_condition=MatchConditions.IfNotModified)

    def archived(self,kind,device,source,category,key):
        from azure.core.exceptions import ResourceNotFoundError
        if not re.fullmatch('[a-f0-9]{32}',device): raise ValueError('invalid device')
        from common import hex64,store_id
        if kind not in {'audit','legacy-telemetry'} or not store_id(source) or category not in {'objects','batches'} or not hex64(key):
            raise ValueError('invalid archive object')
        blob=self.client.get_blob_client(kind,'/'.join(['devices',device,'stores',source,category,key]))
        try:
            download=blob.download_blob(max_concurrency=1)
            if download.size>4194304: raise ValueError('archive object exceeds limit')
            return download.readall()
        except ResourceNotFoundError: return None


def enroll(registry,endpoint,sources,config_path,rotate=False):
    config_path=Path(config_path)
    private_dir(config_path.parent)
    with locked(config_path.parent/'.cloud-provision.lock'):
        recover_create(config_path)
        return enroll_locked(registry,endpoint,sources,config_path,rotate)


def enroll_locked(registry,endpoint,sources,config_path,rotate=False):
    config_path=Path(config_path)
    private_dir(config_path.parent)
    if config_path.exists():
        config=configuration(config_path)
        if config['endpoint']!=endpoint.rstrip('/') or config['stores']!=sources:
            raise ValueError('existing enrollment has a different destination or stores; use a separate config and state')
    else:
        device=secrets.token_hex(16)
        config={'schema':'mercury-cloud-config-v1','endpoint':endpoint.rstrip('/'),'device_id':device,
                'token':device+'.'+secrets.token_hex(32),'stores':sources}
        # Saving first makes interrupted enrollment recoverable with the same device/credential.
        create(config_path,canonical(config))
        configuration(config_path)
    device=config['device_id']
    old=registry.device(device)
    if old is not None and old.get('enabled') is not True and not rotate:
        raise ValueError('device was revoked; explicit credential rotation is required to reactivate')
    if rotate:
        config['token']=device+'.'+secrets.token_hex(32)
        atomic(config_path,canonical(config))
    record={'schema':'mercury-cloud-device-v1','enabled':True,
            'token_sha256':digest(config['token'].split('.')[1].encode()),
            'stores':[{'kind':s['kind'],'store_id':s['store_id']} for s in sources]}
    if old is not None and old!=record and not rotate: raise ValueError('device registry differs; explicit rotation required')
    if old!=record: registry.register(device,record,old)
    return device


def issue_grant(registry,endpoint,sources,path,ttl=86400,now=None):
    endpoint=origin(endpoint); policy(sources)
    if type(ttl) is not int or not 60<=ttl<=604800: raise ValueError('grant lifetime must be 60 to 604800 seconds')
    now=int(time.time()) if now is None else now
    path=Path(path); private_dir(path.parent)
    with locked(path.parent/'.cloud-provision.lock'):
        recover_create(path)
        if path.exists():
            value=grant_config(decode(read_private(path)))
            if value['endpoint']!=endpoint or value['sources']!=sources:
                raise ValueError('existing grant destination or policy differs; use a new output file')
        else:
            device=secrets.token_hex(16)
            value={'schema':'mercury-cloud-grant-v1','device_id':device,
                   'endpoint':endpoint,'token':device+'.'+secrets.token_hex(32),
                   'expires_at':now+ttl,'sources':sources}
            create(path,canonical(value))
        device=value['device_id']; old=registry.device(device)
        grant={'sha256':digest(value['token'].split('.')[1].encode()),
               'expires_at':value['expires_at'],'claimed':False}
        record={'schema':'mercury-cloud-device-v1','enabled':True,'stores':[],
                'allowed_kinds':sorted({s['kind'] for s in sources}),'grant':grant}
        if old is not None:
            previous=old.get('grant',{})
            if (old.get('enabled') is not True or previous.get('sha256')!=grant['sha256'] or
                    previous.get('expires_at')!=grant['expires_at'] or old.get('allowed_kinds')!=record['allowed_kinds']):
                raise ValueError('grant registry differs or was revoked; issue a new grant')
            return device  # Never reset a claimed record or a rotated device credential.
        if value['expires_at']<=now: raise ValueError('grant expired before registration; issue a new grant')
        registry.register(device,record,None)
        return device


def issue_lab(registry,endpoint,sources,path):
    endpoint=origin(endpoint); policy(sources)
    path=Path(path); private_dir(path.parent)
    with locked(path.parent/'.cloud-provision.lock'):
        recover_create(path)
        if path.exists():
            value=lab_config(decode(read_private(path)))
            if value['endpoint']!=endpoint or value['sources']!=sources:
                raise ValueError('existing lab destination or policy differs; use a new output file')
        else:
            lab=secrets.token_hex(16)
            value={'schema':'mercury-cloud-lab-v1','lab_id':lab,'endpoint':endpoint,
                   'token':lab+'.'+secrets.token_hex(32),'sources':sources,'managed':True}
            create(path,canonical(value))
        lab=value['lab_id'];old=registry.lab(lab)
        record={'schema':'mercury-cloud-lab-registry-v1','enabled':True,
                'token_sha256':digest(value['token'].split('.')[1].encode()),
                'allowed_kinds':sorted({s['kind'] for s in sources})}
        if old is not None and old!=record: raise ValueError('lab registry differs or was revoked; issue a new lab grant')
        if old is None:registry.register_lab(lab,record,None)
        return lab


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--account',required=True)
    parser.add_argument('--subscription',required=True)
    commands=parser.add_subparsers(dest='command',required=True)
    lab=commands.add_parser('lab',help='issue a reusable, revocable lab enrollment profile')
    lab.add_argument('--endpoint',required=True)
    lab.add_argument('--sources',type=Path,required=True)
    lab.add_argument('--output',type=Path,required=True)
    revoke_lab=commands.add_parser('revoke-lab',help='stop new enrollments; existing devices remain independently revocable')
    revoke_lab.add_argument('--lab',required=True)
    fleet=commands.add_parser('fleet',help='plan or apply private per-account grant delivery over SSH')
    fleet.add_argument('--inventory',type=Path,required=True)
    fleet.add_argument('--state',type=Path,required=True,help='private persistent controller state; preserve between runs')
    fleet.add_argument('--apply',action='store_true',help='contact targets and issue/deliver grants; default only plans')
    fleet.add_argument('--ttl-seconds',type=int,default=86400)
    grant=commands.add_parser('grant',help='issue a distinct one-time enrollment file for one managed machine')
    grant.add_argument('--endpoint',required=True)
    grant.add_argument('--sources',type=Path,required=True,help='JSON policy array: kind and optional absolute client path')
    grant.add_argument('--output',type=Path,required=True)
    grant.add_argument('--ttl-seconds',type=int,default=86400)
    enrollment=commands.add_parser('enroll')
    enrollment.add_argument('--endpoint',required=True)
    enrollment.add_argument('--sources',type=Path,required=True,help='JSON array of kind, store_id, and absolute path for each authorized store')
    enrollment.add_argument('--config',type=Path,default=defaults()[0])
    enrollment.add_argument('--rotate',action='store_true')
    revoke=commands.add_parser('revoke'); revoke.add_argument('--device',required=True)
    restoration=commands.add_parser('restore')
    for name in ['device','kind','store','batch']: restoration.add_argument('--'+name,required=True)
    restoration.add_argument('--destination',type=Path,required=True)
    args=parser.parse_args()
    if args.command=='fleet':
        from delivery import inventory,plan,apply
        with args.inventory.open('rb') as source:
            raw=source.read(1048577)
        if len(raw)>1048576: raise ValueError('fleet inventory exceeds limit')
        value=inventory(decode(raw))
        result=(apply(value,args.state,Registry(args.account,args.subscription),args.account,args.subscription,
                      ttl=args.ttl_seconds) if args.apply else plan(value))
        print(json.dumps(result,indent=2))
        if result['status']=='incomplete':sys.exit(1)
        return
    registry=Registry(args.account,args.subscription)
    if args.command=='lab':
        lab=issue_lab(registry,args.endpoint,decode(args.sources.read_bytes()),args.output)
        print(json.dumps({'lab_id':lab,'profile':str(args.output),'status':'lab-issued'}))
    elif args.command=='revoke-lab':
        if not re.fullmatch('[a-f0-9]{32}',args.lab): raise ValueError('invalid lab')
        previous=registry.lab(args.lab)
        if previous is None: raise ValueError('lab not found')
        registry.register_lab(args.lab,dict(previous,enabled=False),previous)
        print('Lab enrollment revoked; existing devices and archives retained.')
    elif args.command=='grant':
        device=issue_grant(registry,args.endpoint,decode(args.sources.read_bytes()),args.output,args.ttl_seconds)
        print(json.dumps({'device_id':device,'grant_file':str(args.output),'status':'grant-issued'}))
    elif args.command=='enroll':
        device=enroll(registry,args.endpoint,decode(args.sources.read_bytes()),args.config,args.rotate)
        print(json.dumps({'device_id':device,'config':str(args.config),'status':'enrolled'}))
    elif args.command=='revoke':
        if not re.fullmatch('[a-f0-9]{32}',args.device): raise ValueError('invalid device')
        previous=registry.device(args.device)
        if previous is None: raise ValueError('device not found')
        updated=dict(previous,enabled=False); registry.register(args.device,updated,previous)
        print('Device revoked; archived data retained.')
    else:
        from restore import restore
        result=restore(lambda category,key:registry.archived(args.kind,args.device,args.store,category,key),
            args.batch,args.kind,args.store,args.destination)
        print(json.dumps(result))


if __name__=='__main__':
    logging.getLogger('azure').setLevel(logging.ERROR)
    try: main()
    except Exception as exc:
        # SDK failures may contain response data. Never log credentials or data bodies.
        print('mercury cloud admin: '+(str(exc) if isinstance(exc,ValueError) else type(exc).__name__),file=sys.stderr)
        sys.exit(1)
