"""Receive an authorized grant over SSH; no Azure or installed Mercury dependency."""
import os
from pathlib import Path
import pwd
import re
import subprocess
import sys

from common import canonical, decode, digest
from enrollment import credential, grant_config, origin
from local import check, create, exists_at, locked, open_root, private_dir, read_at, recover_create

SCHEMA='mercury-cloud-delivery-v1'
REPLY='mercury-cloud-delivery-reply-v1'
LIMIT=65536


def account():
    home=str(Path.home())
    if os.environ.get('XDG_CONFIG_HOME',home+'/.config')!=home+'/.config':
        raise ValueError('custom XDG config is unsupported')
    if sys.platform.startswith('linux'):
        machine=Path('/etc/machine-id').read_bytes().strip()
    elif sys.platform=='darwin':
        result=subprocess.run(['/usr/sbin/ioreg','-rd1','-c','IOPlatformExpertDevice'],
                              check=True,capture_output=True,timeout=10)
        if len(result.stdout)>LIMIT: raise ValueError('machine identity output exceeds limit')
        values=re.findall(rb'"IOPlatformUUID"\s*=\s*"([^"\r\n]*)"',result.stdout)
        if len(values)!=1 or not re.fullmatch(rb'[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}',values[0]):
            raise ValueError('machine identity unavailable or ambiguous')
        machine=values[0].replace(b'-',b'').lower()
    else: raise ValueError('unsupported machine platform')
    if not re.fullmatch(b'[a-f0-9]{32}',machine): raise ValueError('machine identity unavailable')
    return {'user':pwd.getpwuid(os.getuid()).pw_name,'uid':os.getuid(),
            'home':home,'machine_id':digest(machine)}


def identity(value):
    if (not isinstance(value,dict) or set(value)!={'user','uid','home','machine_id'} or
            not isinstance(value['user'],str) or type(value['uid']) is not int or value['uid']<0 or
            not isinstance(value['home'],str) or not value['home'].startswith('/') or
            not isinstance(value['machine_id'],str) or not re.fullmatch('[a-f0-9]{64}',value['machine_id'])):
        raise ValueError('invalid remote identity')
    return value


def directory(home,make=False):
    # Check every user-controlled parent, including the normally nonprivate .config.
    if str(home.resolve())!=str(home): raise ValueError('linked home refused')
    fd=open_root(home,private=False)
    try:
        if os.fstat(fd).st_mode & 0o022: raise ValueError('unsafe home permissions')
    finally: os.close(fd)
    path=home
    for name in ['.config','mercury']:
        path=path/name
        if make:
            try: path.mkdir(mode=0o700)
            except FileExistsError: pass
        try: fd=open_root(path,private=name=='mercury')
        except FileNotFoundError: return None
        try:
            if os.fstat(fd).st_mode & 0o022: raise ValueError('unsafe config parent permissions')
        finally: os.close(fd)
    return path


def inspect(path):
    root=open_root(path)
    try:
        if exists_at(root,'cloud.json'):
            value=decode(read_at(root,'cloud.json',limit=LIMIT))
            device,_=credential(value.get('token'))
            if value.get('schema')!='mercury-cloud-config-v1' or value.get('device_id')!=device:
                raise ValueError('invalid existing enrollment')
            return {'state':'enrolled','device_id':device,'endpoint':origin(value.get('endpoint'))}
        pending=exists_at(root,'cloud.json.pending')
        if pending: read_at(root,'cloud.json.pending',limit=LIMIT)
        raw=read_at(root,'cloud-bootstrap.json',missing=True,limit=LIMIT)
        if raw is not None:
            value=grant_config(decode(raw))
            return {'state':'grant','device_id':value['device_id'],'grant_sha256':digest(raw),
                    'expires_at':value['expires_at'],'pending':pending}
        return {'state':'pending' if pending else 'empty'}
    finally: os.close(root)


def handle(request,actual=None):
    if not isinstance(request,dict): raise ValueError('invalid delivery request')
    action=request.get('action')
    fields={'schema','nonce','action','user','home'} | ({'grant','identity'} if action=='deliver' else set())
    if (set(request)!=fields or request.get('schema')!=SCHEMA or action not in {'probe','deliver'} or
            not isinstance(request.get('nonce'),str) or not re.fullmatch('[a-f0-9]{32}',request['nonce'])):
        raise ValueError('invalid delivery request')
    actual=identity(actual if actual is not None else account())
    if (request['user'],request['home'])!=(actual['user'],actual['home']):
        raise ValueError('remote account or home differs')
    if action=='deliver' and identity(request['identity'])!=actual:
        raise ValueError('remote identity changed')
    reply={'schema':REPLY,'nonce':request['nonce'],'identity':actual}
    path=directory(Path(actual['home']),make=action=='deliver')
    if path is None: return dict(reply,state='empty')
    with locked(path/'.cloud-provision.lock'):
        for name in ['cloud.json','cloud.json.pending','cloud-bootstrap.json']:recover_create(path/name)
        current=inspect(path)
        if action=='probe': return dict(reply,**current)
        grant=grant_config(request['grant']);raw=canonical(grant)
        if current['state']=='enrolled':
            if current['device_id']!=grant['device_id'] or current['endpoint']!=grant['endpoint']:
                raise ValueError('existing enrollment differs')
            return dict(reply,**current)
        if current['state']=='pending': raise ValueError('pending enrollment has no matching grant')
        if current['state']=='grant':
            if current['grant_sha256']!=digest(raw): raise ValueError('existing grant differs')
        else: create(path/'cloud-bootstrap.json',raw)
        return dict(reply,**inspect(path))


def main():
    try:
        raw=sys.stdin.buffer.read(LIMIT+1)
        if len(raw)>LIMIT: raise ValueError('delivery request exceeds limit')
        result=handle(decode(raw))
        sys.stdout.buffer.write(canonical(result)+b'\n')
    except Exception:
        # Neither raw payloads nor exception messages are safe remote diagnostics.
        sys.stderr.write('Mercury grant delivery refused; check account, identity and private config state.\n')
        sys.exit(1)


if __name__=='__main__': main()
