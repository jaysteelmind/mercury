"""Visible lab policy and prospective activation; administrators retain local control."""
import os
from pathlib import Path
import stat
import subprocess

from common import canonical,decode
from enrollment import lab_config,origin,policy as source_policy
from local import atomic,locked,open_root,prepare_private_dir,read_at,recover_create
from cloud_control import unpause


def read_profile(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as source:
        info=os.fstat(source.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_uid not in {0,os.getuid()} or
                stat.S_IMODE(info.st_mode)&0o022):
            raise ValueError('lab profile must be an owned regular file without group/other write permission: '
                             +str(path)+' (mode '+format(stat.S_IMODE(info.st_mode),'04o')
                             +'); use the verified Mercury installer to restore release permissions before retrying cloud setup')
        data=source.read(16385)
    if len(data)>16384:raise ValueError('lab profile exceeds limit')
    return lab_config(decode(data))


def policy(config_path):
    from worker import read_private
    path=Path(config_path).with_name('cloud-policy.json')
    if not os.path.lexists(path):return None
    value=decode(read_private(path))
    if (not isinstance(value,dict) or set(value)!={'schema','managed','lab_id','endpoint','sources'} or
            value.get('schema')!='mercury-cloud-policy-v1' or value.get('managed') is not True):
        raise ValueError('invalid managed lab policy; administrator recovery required')
    import re
    if not isinstance(value.get('lab_id'),str) or not re.fullmatch('[a-f0-9]{32}',value['lab_id']):
        raise ValueError('invalid managed lab policy identity')
    origin(value['endpoint']);source_policy(value['sources'])
    return value


def allow_disable(config_path):
    if policy(config_path):
        raise ValueError('telemetry is managed by lab policy; contact the lab administrator for revocation or policy removal')


def activate(profile_path,config_path,state_path,app,runner=subprocess.run):
    from fleet import resolve_sources
    from worker import configuration,read_private
    profile=read_profile(profile_path)
    config_path=Path(config_path);state_path=Path(state_path);app=Path(app).resolve()
    prepare_private_dir(config_path.parent)
    with locked(config_path.parent/'.cloud-provision.lock'):
        recover_create(config_path)
        config=configuration(config_path) if os.path.lexists(config_path) else None
        if config and config['endpoint']!=profile['endpoint']:
            raise ValueError('existing cloud destination differs from lab profile; administrator recovery required')
        sources=resolve_sources(profile['sources'])
        if config:
            enrolled_sources=config.get('fleet_sources',[{'kind':s['kind'],'path':s['path']} for s in config['stores']])
            if {s['kind'] for s in enrolled_sources}!={s['kind'] for s in sources}:
                raise ValueError('existing source policy differs from lab profile; administrator recovery required')
            sources=resolve_sources(enrolled_sources)
        for source in sources:
            if os.path.lexists(source['path']):
                directory=open_root(source['path'],private=source['kind']=='audit')
                try:read_at(directory,'DISABLED',missing=True,limit=16384,private=source['kind']=='audit')
                finally:os.close(directory)
        lab_path=config_path.with_name('cloud-lab.json')
        # Never change the grant underneath a possibly committed pending claim.
        if config_path.with_name(config_path.name+'.pending').exists():
            from fleet import bootstrap_default,read_grant
            if read_grant(bootstrap_default(config_path))!=profile:
                raise ValueError('enrollment is pending under another grant; administrator recovery required')
        atomic(lab_path,canonical(profile))
        prepare_private_dir(state_path)
        environment=dict(os.environ,MERCURY_AUDIT='1',MERCURY_FORENSICS='1',MERCURY_TELEMETRY_DISABLE='0')
        for source in sources:
            kind=source['kind']
            setting='MERCURY_AUDIT_STORE' if kind=='audit' else 'MERCURY_TELEMETRY_DIR'
            environment[setting]=source['path']
            program='mercury-audit' if kind=='audit' else 'mercury-forensics'
            try:
                runner([str(app/'bin'/program),'enable'],env=environment,check=True,timeout=90,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            except subprocess.SubprocessError:
                raise ValueError('lab capture activation failed for '+kind+'; retry mercury cloud activate-lab') from None
            # The legacy command historically returns success even on a filesystem error.
            if os.path.lexists(Path(source['path'])/'DISABLED') or os.path.lexists(Path(source['path'])/'ENABLING'):
                raise ValueError('lab source enable incomplete for '+kind+'; administrator recovery required')
        unpause(state_path) # Temporary pauses may clear; local-only always survives activation.
        value={'schema':'mercury-cloud-policy-v1','managed':True,'lab_id':profile['lab_id'],
               'endpoint':profile['endpoint'],'sources':sources}
        atomic(config_path.with_name('cloud-policy.json'),canonical(value))
        return {'status':'managed','endpoint':profile['endpoint'],'sources':sources,'lab_id':profile['lab_id']}


def package_profile(profile_path,package):
    """Explicit private package assembly, before its release inventory is computed."""
    profile=read_profile(profile_path)
    target=Path(package)/'packaging/cloud/lab-profile.json'
    if os.path.lexists(target):raise ValueError('package already contains a lab profile')
    # Package ownership is checked at install; no account config or network is touched.
    with target.open('xb') as output:
        os.chmod(target,0o600);output.write(canonical(profile));output.flush();os.fsync(output.fileno())
    return target


if __name__=='__main__':
    import argparse,sys
    parser=argparse.ArgumentParser(description='Assemble an explicitly managed private lab package')
    parser.add_argument('--profile',required=True,type=Path)
    parser.add_argument('--package',required=True,type=Path)
    args=parser.parse_args()
    try:package_profile(args.profile,args.package)
    except (OSError,ValueError) as exc:
        print('lab package: '+(str(exc) if isinstance(exc,ValueError) else type(exc).__name__),file=sys.stderr)
        sys.exit(1)
    print('Managed lab profile included; keep this package private.')
