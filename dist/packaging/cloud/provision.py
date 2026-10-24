"""Prepare account supervision during explicit installation, with normal OS authorization."""
import os
from pathlib import Path
import stat
import subprocess
import time


class AuthorizationRequired(ValueError):
    """Setup can continue in a foreground process with a controlling terminal."""


def terminal():
    return open('/dev/tty','r+b',buffering=0)


def authorize(runner=subprocess.run):
    if runner(['/usr/bin/sudo','-n','true'],capture_output=True,timeout=10).returncode==0:return
    print('Mercury cloud setup needs administrator authorization to install the account background service.',flush=True)
    try:
        tty=terminal()
    except OSError:
        raise AuthorizationRequired('cloud setup pending: administrator authorization needs a foreground terminal; run mercury cloud complete-setup') from None
    with tty:
        try:result=runner(['/usr/bin/sudo','-v'],stdin=tty,stdout=tty,stderr=tty,timeout=60)
        except (OSError,subprocess.SubprocessError):
            raise ValueError('administrator authorization interrupted; cloud setup incomplete') from None
    if result.returncode:raise ValueError('administrator authorization denied; cloud setup incomplete')


def privileged(arguments,runner):
    if runner(arguments,capture_output=True,timeout=15).returncode==0:return
    authorize(runner)
    if runner(['/usr/bin/sudo','-n',*arguments],capture_output=True,timeout=20).returncode:
        raise ValueError('OS refused Mercury background service preparation')


def runtime_directory():
    path=Path('/run/user')/str(os.getuid())
    info=path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)!=0o700:
        raise ValueError('unsafe systemd user runtime directory')
    return str(path)


def linux(runner=subprocess.run):
    uid=str(os.getuid())
    def linger():
        result=runner(['loginctl','show-user',uid,'--property=Linger','--value'],capture_output=True,text=True,timeout=10)
        return result.returncode==0 and result.stdout.strip()=='yes'
    if not linger():
        print('Mercury cloud setup: enabling the account service to continue after logout.',flush=True)
        privileged(['loginctl','enable-linger',uid],runner)
        if not linger():raise ValueError('systemd did not enable account lingering')
    try:os.environ['XDG_RUNTIME_DIR']=runtime_directory()
    except FileNotFoundError:pass
    # Ignore inherited bus addresses belonging to another session/account.
    os.environ.pop('DBUS_SESSION_BUS_ADDRESS',None)
    def ready():
        return runner(['systemctl','--user','show-environment'],capture_output=True,timeout=5).returncode==0
    if not ready():
        privileged(['systemctl','start','user@'+uid+'.service'],runner)
        for attempt in range(20):
            try:os.environ['XDG_RUNTIME_DIR']=runtime_directory()
            except FileNotFoundError:pass
            if ready():break
            time.sleep(.25)
        else:raise ValueError('systemd user manager did not become ready')
