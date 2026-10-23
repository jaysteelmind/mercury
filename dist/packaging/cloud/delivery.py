"""Administrator fleet grant delivery through authenticated, noninteractive SSH."""
import base64
import os
from pathlib import Path
import re
import secrets
import selectors
import shlex
import signal
import subprocess
import time

from common import canonical, decode, digest
from enrollment import grant_config, origin, policy
from local import atomic, create, locked, open_root, private_dir, read_at, recover_create
from delivery_remote import SCHEMA, REPLY, LIMIT, identity


class DeliveryError(ValueError): pass


def inventory(value):
    if (not isinstance(value,dict) or set(value)!={'schema','endpoint','targets'} or
            value['schema']!='mercury-cloud-fleet-v1'):
        raise ValueError('invalid fleet inventory schema')
    endpoint=origin(value['endpoint']);targets=value['targets']
    if not isinstance(targets,list) or not 1<=len(targets)<=128: raise ValueError('invalid fleet target count')
    ids=set();destinations=set()
    for target in targets:
        if not isinstance(target,dict) or set(target)!={'id','host','user','home','sources'}:
            raise ValueError('invalid fleet target fields')
        for field,pattern in [('id',r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}'),
                ('host',r'[a-zA-Z0-9][a-zA-Z0-9._-]{0,252}'),('user',r'[a-zA-Z_][a-zA-Z0-9_.-]{0,63}')]:
            if not isinstance(target[field],str) or not re.fullmatch(pattern,target[field]):
                raise ValueError('invalid fleet '+field)
        home=target['home']
        if (not isinstance(home,str) or not home.startswith('/') or home=='/' or
                any(ord(c)<32 for c in home) or str(Path(home))!=home or '..' in Path(home).parts or
                home.startswith('//')): raise ValueError('invalid fleet home')
        policy(target['sources'])
        destination=(target['host'].lower(),target['user'],home)
        if target['id'] in ids or destination in destinations: raise ValueError('duplicate fleet target')
        ids.add(target['id']);destinations.add(destination)
    # Detach caller-owned objects before they become a persistent authority binding.
    return decode(canonical(dict(value,endpoint=endpoint)))


def plan(value):
    value=inventory(value)
    return {'schema':'mercury-cloud-fleet-result-v1','status':'planned','endpoint':value['endpoint'],
        'targets':[{'id':t['id'],'host':t['host'],'user':t['user'],
                    'destination':t['home']+'/.config/mercury/cloud-bootstrap.json'} for t in value['targets']]}


def request(target,action,**extra):
    return dict(schema=SCHEMA,nonce=secrets.token_hex(16),action=action,
                user=target['user'],home=target['home'],**extra)


def remote_command():
    source=Path(__file__).resolve().parent
    names=['common','local','enrollment','delivery_remote']
    bundle=base64.b64encode(canonical({n:(source/(n+'.py')).read_text() for n in names})).decode()
    loader=('import base64,json,sys,types; '
        'bundle=json.loads(base64.b64decode('+repr(bundle)+')); '
        'names='+repr(names)+'; '
        '\nfor name in names:\n'
        ' module=types.ModuleType(name);sys.modules[name]=module\n'
        ' exec(compile(bundle[name],"<mercury-"+name+">","exec"),module.__dict__)\n'
        'sys.modules["delivery_remote"].main()\n')
    command='python3 -I -B -c '+shlex.quote(loader)
    if len(command.encode())>LIMIT: raise DeliveryError('remote-program-too-large')
    return command


def ssh_arguments(target):
    return ['ssh','-T','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes',
        '-o','ForwardAgent=no','-o','ForwardX11=no','-o','ClearAllForwardings=yes',
        '-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-o','ServerAliveInterval=10',
        '-o','ServerAliveCountMax=2','-o','ControlMaster=no','-o','ControlPath=none',
        '-l',target['user'],'--',target['host'],remote_command()]


def ssh(target,payload):
    data=canonical(payload)
    if len(data)>LIMIT: raise DeliveryError('request-too-large')
    process=subprocess.Popen(ssh_arguments(target),stdin=subprocess.PIPE,stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,start_new_session=True)
    selector=selectors.DefaultSelector();output=bytearray();total=0;offset=0
    deadline=time.monotonic()+90;completed=False
    try:
        for stream,events in [(process.stdin,selectors.EVENT_WRITE),(process.stdout,selectors.EVENT_READ),(process.stderr,selectors.EVENT_READ)]:
            os.set_blocking(stream.fileno(),False);selector.register(stream,events)
        while selector.get_map():
            remaining=deadline-time.monotonic()
            if remaining<=0: raise DeliveryError('ssh-timeout')
            for key,_ in selector.select(min(remaining,1)):
                stream=key.fileobj
                if stream is process.stdin:
                    try: offset+=os.write(stream.fileno(),data[offset:offset+16384])
                    except BrokenPipeError: offset=len(data)
                    if offset==len(data): selector.unregister(stream);stream.close()
                else:
                    chunk=os.read(stream.fileno(),16384)
                    if not chunk: selector.unregister(stream);stream.close();continue
                    total+=len(chunk)
                    if total>LIMIT: raise DeliveryError('ssh-output-too-large')
                    if stream is process.stdout: output.extend(chunk)
        code=process.wait(timeout=max(0.01,deadline-time.monotonic()))
        if code: raise DeliveryError('ssh-exit-'+str(code))
        try:
            reply=decode(output);completed=True;return reply
        except (ValueError,UnicodeError): raise DeliveryError('invalid-ssh-response') from None
    finally:
        selector.close()
        if not completed or process.poll() is None:
            try:os.killpg(process.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            process.wait(timeout=5)
        for stream in [process.stdin,process.stdout,process.stderr]:
            if not stream.closed: stream.close()


def received(reply,payload):
    if (not isinstance(reply,dict) or reply.get('schema')!=REPLY or reply.get('nonce')!=payload['nonce']):
        raise DeliveryError('invalid-receipt')
    actual=identity(reply.get('identity'))
    if (actual['user'],actual['home'])!=(payload['user'],payload['home']):
        raise DeliveryError('wrong-remote-account')
    if 'identity' in payload and actual!=payload['identity']: raise DeliveryError('remote-identity-changed')
    fields={'schema','nonce','identity','state'}
    state=reply.get('state')
    if state=='grant':
        fields|={'device_id','grant_sha256','expires_at','pending'}
        if (type(reply.get('expires_at')) is not int or type(reply.get('pending')) is not bool or
                not isinstance(reply.get('grant_sha256'),str) or not re.fullmatch('[a-f0-9]{64}',reply['grant_sha256'])):
            raise DeliveryError('invalid-receipt')
    elif state=='enrolled':
        fields|={'device_id','endpoint'};origin(reply.get('endpoint'))
    elif state not in {'empty','pending'}: raise DeliveryError('invalid-receipt')
    if state in {'grant','enrolled'} and (not isinstance(reply.get('device_id'),str) or
            not re.fullmatch('[a-f0-9]{32}',reply['device_id'])): raise DeliveryError('invalid-receipt')
    if set(reply)!=fields: raise DeliveryError('invalid-receipt')
    return reply


def read(path,missing=False):
    root=open_root(Path(path).parent)
    try:return read_at(root,Path(path).name,missing=missing,limit=1024*1024)
    finally:os.close(root)


def failure(target,exc):
    # Only our own static error codes are printable, never registry/SSH exception text.
    return {'id':target['id'],'status':'failed','error':str(exc) if type(exc) is DeliveryError else type(exc).__name__}


def apply(value,state,registry,account,subscription,send=None,ttl=86400,now=None):
    value=inventory(value)
    if type(ttl) is not int or not 60<=ttl<=604800: raise ValueError('invalid grant lifetime')
    send=send or ssh;state=private_dir(Path(state));result=plan(value);result['status']='applied'
    outcomes={};probes={}
    with locked(state/'.fleet-delivery.lock'):
        path=state/'bindings.json';raw=read(path,missing=True)
        bindings=decode(raw) if raw is not None else {'schema':'mercury-cloud-fleet-bindings-v1','targets':{}}
        if bindings.get('schema')!='mercury-cloud-fleet-bindings-v1' or not isinstance(bindings.get('targets'),dict):
            raise ValueError('invalid controller binding state')
        seen={}
        # Probe all identities before issuing. Duplicate SSH aliases must not create grants.
        for target in value['targets']:
            key=target['id']
            try:
                payload=request(target,'probe');probe=received(send(target,payload),payload)
                binding={'target':target,'endpoint':value['endpoint'],'account':account,
                         'subscription':subscription,'identity':probe['identity']}
                old=bindings['targets'].get(key)
                if old is not None and old!=binding: raise DeliveryError('target-binding-changed')
                for other,prior in bindings['targets'].items():
                    if other!=key and prior['identity']==probe['identity']: raise DeliveryError('duplicate-remote-account')
                fingerprint=digest(canonical(probe['identity']))
                if fingerprint in seen:
                    outcomes[seen[fingerprint]]={'id':seen[fingerprint],'status':'failed','error':'duplicate-remote-account'}
                    raise DeliveryError('duplicate-remote-account')
                seen[fingerprint]=key;probes[key]=(probe,binding)
            except Exception as exc:outcomes[key]=failure(target,exc)
        for target in value['targets']:
            key=target['id']
            if key in outcomes:continue
            try:
                probe,binding=probes[key]
                if probe['state']=='enrolled':
                    bindings['targets'][key]=binding;atomic(path,canonical(bindings))
                    outcomes[key]={'id':key,'status':'preserved','device_id':probe['device_id'],'endpoint':probe['endpoint']}
                    continue
                if probe['state']=='pending': raise DeliveryError('pending-enrollment-conflict')
                targetdir=private_dir(state/'targets'/key);grantpath=targetdir/'cloud-bootstrap.json'
                # The issuer's lock also protects recovery of interrupted local publication.
                with locked(targetdir/'.cloud-provision.lock'):
                    recover_create(grantpath);saved=read(grantpath,missing=True)
                if probe['state']=='grant' and (saved is None or digest(saved)!=probe['grant_sha256']):
                    raise DeliveryError('unmanaged-remote-grant')
                bindings['targets'][key]=binding;atomic(path,canonical(bindings))
                from admin import issue_grant
                instant=int(time.time()) if now is None else now
                device=issue_grant(registry,value['endpoint'],target['sources'],grantpath,ttl,instant)
                raw=read(grantpath);grant=grant_config(decode(raw));record=registry.device(device)
                instant=int(time.time()) if now is None else now
                if record is None or record.get('enabled') is not True: raise DeliveryError('grant-not-enabled')
                claimed=record.get('grant',{}).get('claimed') is True
                if claimed and (probe['state']!='grant' or not probe['pending']): raise DeliveryError('claimed-grant-recovery-required')
                if grant['expires_at']<=instant and not claimed: raise DeliveryError('grant-expired')
                payload=request(target,'deliver',grant=grant,identity=probe['identity'])
                reply=received(send(target,payload),payload)
                if reply['state']=='grant' and reply['grant_sha256']==digest(raw) and reply['device_id']==device:
                    outcomes[key]={'id':key,'status':'delivered','device_id':device,'grant_sha256':digest(raw)}
                elif reply['state']=='enrolled' and reply['device_id']==device and reply['endpoint']==value['endpoint']:
                    outcomes[key]={'id':key,'status':'preserved','device_id':device,'endpoint':reply['endpoint']}
                else: raise DeliveryError('delivery-not-confirmed')
            except Exception as exc:outcomes[key]=failure(target,exc)
        result['targets']=[outcomes[t['id']] for t in value['targets']]
        if any(x['status']=='failed' for x in result['targets']):result['status']='incomplete'
        atomic(state/'last-result.json',canonical(result))
        return result
