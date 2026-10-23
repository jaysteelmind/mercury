"""Bounded enrollment protocol shared by the administrator, receiver and client."""
import hmac
import re
import time
import urllib.parse

from common import digest, hex64, store_id

KINDS = {'audit', 'legacy-telemetry'}


def origin(value):
    if not isinstance(value,str) or any(ord(c)<33 for c in value):
        raise ValueError('invalid enrollment endpoint')
    url=urllib.parse.urlsplit(value)
    if (url.scheme!='https' or not url.hostname or url.username or url.password or
            url.query or url.fragment or url.path not in {'','/'}):
        raise ValueError('enrollment endpoint must be an HTTPS origin')
    url.port  # Reject invalid port syntax before persisting a grant.
    return value.rstrip('/')


def policy(sources):
    if not isinstance(sources,list) or not 1<=len(sources)<=16:
        raise ValueError('invalid fleet source policy')
    seen=set()
    for source in sources:
        if not isinstance(source,dict) or set(source)-{'kind','path'} or source.get('kind') not in KINDS:
            raise ValueError('invalid fleet source policy')
        path=source.get('path')
        if path is not None and (not isinstance(path,str) or not path.startswith('/') or
                any(ord(c)<32 for c in path)):
            raise ValueError('fleet source path must be absolute')
        key=(source['kind'],path)
        if key in seen: raise ValueError('duplicate fleet source policy')
        seen.add(key)
    return sources


def credential(token):
    match=re.fullmatch(r'([a-f0-9]{32})\.([a-f0-9]{64})',token if isinstance(token,str) else '')
    if not match: raise ValueError('invalid enrollment credential')
    return match.groups()


def grant_config(value):
    if isinstance(value,dict) and value.get('schema')=='mercury-cloud-lab-v1':
        return lab_config(value)
    if not isinstance(value,dict) or value.get('schema')!='mercury-cloud-grant-v1':
        raise ValueError('invalid fleet grant')
    origin(value.get('endpoint'))
    device,_=credential(value.get('token'))
    if device!=value.get('device_id') or type(value.get('expires_at')) is not int:
        raise ValueError('invalid fleet grant identity or expiry')
    policy(value.get('sources'))
    return value


def lab_config(value):
    if (not isinstance(value,dict) or set(value)!={'schema','lab_id','endpoint','token','sources','managed'} or
            value.get('schema')!='mercury-cloud-lab-v1' or value.get('managed') is not True):
        raise ValueError('invalid managed lab profile')
    origin(value.get('endpoint'))
    lab,_=credential(value.get('token'))
    if lab!=value.get('lab_id'): raise ValueError('invalid lab identity')
    policy(value.get('sources'))
    return value


def identities(stores):
    if not isinstance(stores,list) or len(stores)>16: raise ValueError('invalid enrollment stores')
    seen=set()
    for source in stores:
        if (not isinstance(source,dict) or set(source)!={'kind','store_id'} or
                source.get('kind') not in KINDS or not store_id(source.get('store_id'))):
            raise ValueError('invalid enrollment store')
        key=(source['kind'],source['store_id'])
        if key in seen: raise ValueError('duplicate enrollment store')
        seen.add(key)
    return sorted(stores,key=lambda row:(row['kind'],row['store_id']))


def matches(actual,expected):
    return isinstance(actual,str) and hmac.compare_digest(actual,expected)


class EnrollmentError(Exception):
    def __init__(self,status,message): self.status,self.message=status,message


def claim_lab(backend,token,body):
    try:
        lab,secret=credential(token)
        if (not isinstance(body,dict) or set(body)!={'schema','device_id','token_sha256'} or
                body.get('schema')!='mercury-cloud-lab-claim-v1' or not hex64(body.get('token_sha256')) or
                not isinstance(body.get('device_id'),str) or not re.fullmatch('[a-f0-9]{32}',body['device_id'])):
            raise ValueError('invalid claim')
    except ValueError: raise EnrollmentError(400,'invalid lab enrollment claim')
    device=body['device_id']
    for _ in range(3):
        parent=backend.lab(lab)
        if (not isinstance(parent,dict) or parent.get('schema')!='mercury-cloud-lab-registry-v1' or
                parent.get('enabled') is not True or not matches(parent.get('token_sha256'),digest(secret.encode()))):
            raise EnrollmentError(401,'invalid or revoked lab grant')
        if device==lab or matches(parent['token_sha256'],body['token_sha256']):
            raise EnrollmentError(400,'device identity and credential must differ from lab grant')
        old=backend.device(device)
        receipt={'schema':'mercury-cloud-enrolled-v1','device_id':device,'token_sha256':body['token_sha256']}
        if old is not None:
            if (old.get('schema')!='mercury-cloud-device-v1' or old.get('lab_id')!=lab or
                    not matches(old.get('token_sha256'),body['token_sha256'])):
                raise EnrollmentError(409,'device identity already bound')
            if old.get('enabled') is not True: raise EnrollmentError(401,'device revoked')
            return 200,receipt
        value={'schema':'mercury-cloud-device-v1','enabled':True,'lab_id':lab,
               'token_sha256':body['token_sha256'],'stores':[], 'allowed_kinds':parent['allowed_kinds']}
        if backend.replace_device(device,None,value): return 201,receipt
    raise EnrollmentError(409,'enrollment registry changed; retry')


def claim(backend,token,body):
    try:
        device,secret=credential(token)
        if (not isinstance(body,dict) or set(body)!={'schema','token_sha256'} or
                body.get('schema')!='mercury-cloud-claim-v1' or not hex64(body.get('token_sha256'))):
            raise ValueError('invalid claim')
    except ValueError: raise EnrollmentError(400,'invalid enrollment claim')
    # One grant reserves one device ID. Consumption and activation share one CAS.
    for _ in range(3):
        old=backend.device(device)
        grant=old.get('grant',{}) if isinstance(old,dict) else {}
        if (not old or old.get('schema')!='mercury-cloud-device-v1' or old.get('enabled') is not True or
                not matches(grant.get('sha256'),digest(secret.encode()))):
            raise EnrollmentError(401,'invalid or revoked enrollment grant')
        receipt={'schema':'mercury-cloud-enrolled-v1','device_id':device,'token_sha256':body['token_sha256']}
        if grant.get('claimed') is True:
            if not matches(old.get('token_sha256'),body['token_sha256']):
                raise EnrollmentError(409,'grant already bound to another credential')
            return 200,receipt
        if grant.get('expires_at',0)<=int(time.time()): raise EnrollmentError(403,'enrollment grant expired')
        if matches(grant['sha256'],body['token_sha256']): raise EnrollmentError(400,'device credential must differ from grant')
        updated=dict(old,token_sha256=body['token_sha256'],grant=dict(grant,claimed=True))
        if backend.replace_device(device,old,updated): return 201,receipt
    raise EnrollmentError(409,'enrollment registry changed; retry')


def add_stores(backend,token,body):
    try:
        device,secret=credential(token)
        if not isinstance(body,dict) or set(body)!={'stores'}: raise ValueError('invalid store request')
        requested=identities(body['stores'])
    except ValueError: raise EnrollmentError(400,'invalid store enrollment')
    for _ in range(3):
        old=backend.device(device)
        if (not isinstance(old,dict) or old.get('schema')!='mercury-cloud-device-v1' or
                old.get('enabled') is not True or not matches(old.get('token_sha256'),digest(secret.encode()))):
            raise EnrollmentError(401,'invalid device credential')
        if any(s['kind'] not in old.get('allowed_kinds',[]) for s in requested):
            raise EnrollmentError(403,'store kind is not authorized')
        merged=identities(old.get('stores',[])+[s for s in requested if s not in old.get('stores',[])])
        result={'schema':'mercury-cloud-stores-v1','device_id':device,'stores':merged}
        if merged==old.get('stores'): return 200,result
        if backend.replace_device(device,old,dict(old,stores=merged)): return 200,result
    raise EnrollmentError(409,'enrollment registry changed; retry')
