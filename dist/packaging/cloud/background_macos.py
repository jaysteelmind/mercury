"""Manage an account-scoped launchd daemon with explicit installer authorization."""
import os
from pathlib import Path
import plistlib
import pwd
import re
import secrets
import stat
import subprocess

from local import atomic,locked

DAEMONS=Path('/Library/LaunchDaemons')


def read_existing(path,expected):
    parent=path.parent
    if parent.resolve()!=parent: raise ValueError('linked LaunchDaemons directory refused')
    info=parent.stat()
    if info.st_uid!=0 or not stat.S_ISDIR(info.st_mode) or info.st_mode&0o022:
        raise ValueError('unsafe LaunchDaemons directory')
    try:fd=os.open(path,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW)
    except FileNotFoundError:return None
    except OSError:raise ValueError('unsafe existing launchd definition') from None
    with os.fdopen(fd,'rb') as source:
        info=os.fstat(source.fileno())
        if (info.st_uid!=0 or not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode)!=0o644 or
                info.st_nlink!=1):raise ValueError('unsafe existing launchd definition')
        raw=source.read(65537)
    if len(raw)>65536:raise ValueError('existing launchd definition exceeds limit')
    try:
        value=plistlib.loads(raw);args=value['ProgramArguments'];wanted=expected['ProgramArguments']
        old=Path(args[1]);new=Path(wanted[1])
        if (not isinstance(args,list) or len(args)!=len(wanted) or
                not isinstance(args[0],str) or not Path(args[0]).is_absolute() or
                any(ord(c)<32 for c in args[0]) or old.name!='worker.py' or
                old.parent.parent!=new.parent.parent or not re.fullmatch('[a-f0-9]{64}',old.parent.name)):
            raise ValueError('foreign launchd definition')
        # An owned definition may reference an interpreter removed by an OS/package
        # upgrade, or a one-time grant superseded by this account's lab policy.
        normalized=list(args);normalized[:2]=wanted[:2]
        grants={str(Path(wanted[3]).with_name(name)) for name in ['cloud-bootstrap.json','cloud-lab.json']}
        if args[7] in grants and wanted[7] in grants:normalized[7]=wanted[7]
        environment=dict(value['EnvironmentVariables'])
        desired=expected['EnvironmentVariables']
        for name in ['XDG_DATA_HOME','MERCURY_AUDIT_STORE','MERCURY_TELEMETRY_DIR']:
            if name in environment:
                entry=environment[name]
                if (not isinstance(entry,str) or any(ord(c)<32 for c in entry) or
                        (entry and not Path(entry).is_absolute())):
                    raise ValueError('foreign launchd definition')
            environment.pop(name,None)
            if name in desired:environment[name]=desired[name]
        value=dict(value,ProgramArguments=normalized,EnvironmentVariables=environment)
        if value!=expected:raise ValueError('foreign launchd definition')
    except (ValueError,TypeError,KeyError,IndexError,plistlib.InvalidFileException):
        raise ValueError('foreign launchd definition') from None
    return raw


def activate(arguments,state,environment,runner=subprocess.run,prepare=False):
    uid=os.getuid();user=pwd.getpwuid(uid).pw_name
    if uid==0 or user=='root':raise ValueError('cloud daemon must run as a non-root account')
    label='org.mercury.cloud.uid'+str(uid);target='system/'+label;path=DAEMONS/(label+'.plist')
    definition={'Label':label,'UserName':user,'ProgramArguments':arguments,
        'EnvironmentVariables':dict(environment,HOME=str(Path.home()),PYTHONDONTWRITEBYTECODE='1',
                                    PATH='/usr/bin:/bin:/usr/sbin:/sbin'),
        'RunAtLoad':True,'KeepAlive':True,'ThrottleInterval':30,'Umask':0o077,
        'ProcessType':'Background','LowPriorityIO':True,'Nice':10,
        'StandardOutPath':'/dev/null','StandardErrorPath':'/dev/null'}
    raw=plistlib.dumps(definition,sort_keys=True)
    def run(args):
        return runner(['/usr/bin/sudo','-n',*map(str,args)],check=True,capture_output=True,timeout=30)
    def loaded():
        result=runner(['/bin/launchctl','print',target],capture_output=True,timeout=30)
        if result.returncode not in (0,113):raise ValueError('cannot inspect existing cloud daemon')
        return result.returncode==0
    with locked(state/'.launchd-install.lock'):
        old=read_existing(path,definition);was_loaded=loaded()
        if was_loaded and old is None:raise ValueError('unmanaged cloud daemon already loaded')
        if was_loaded and old==raw:return
        if prepare:
            from provision import authorize
            authorize(runner)
        try:run(['/usr/bin/true'])
        except (OSError,subprocess.SubprocessError):
            raise ValueError('managed macOS service installation requires existing noninteractive sudo access') from None
        source=state/'mercury-cloud.plist';backup=state/'mercury-cloud.previous.plist'
        atomic(source,raw)
        if old is not None:atomic(backup,old)
        stage=DAEMONS/('.'+label+'.'+secrets.token_hex(16)+'.stage')
        if stage.exists() or stage.is_symlink():raise ValueError('launchd staging path already exists')
        publication_attempted=False
        try:
            run(['/usr/bin/install','-o','root','-g','wheel','-m','0644',source,stage])
            if was_loaded:
                run(['/bin/launchctl','bootout',target])
            publication_attempted=True
            run(['/bin/mv','-f',stage,path])
            run(['/bin/launchctl','bootstrap','system',path])
            if not loaded():raise ValueError('cloud daemon did not load')
        except (OSError,ValueError,subprocess.SubprocessError):
            try:
                # A timed-out command may have committed; restore the previous definition
                # whenever publication was attempted, even without a successful local reply.
                if publication_attempted:
                    if loaded():run(['/bin/launchctl','bootout',target])
                    if old is None:run(['/bin/rm','-f',path])
                    else:
                        run(['/usr/bin/install','-o','root','-g','wheel','-m','0644',backup,stage])
                        run(['/bin/mv','-f',stage,path])
                if was_loaded and not loaded():
                    run(['/bin/launchctl','bootstrap','system',path])
                run(['/bin/rm','-f',stage])
            except (OSError,ValueError,subprocess.SubprocessError):
                raise ValueError('cloud daemon installation failed and automatic rollback failed; previous runtime retained') from None
            raise ValueError('cloud daemon installation failed; previous definition and service restored') from None
