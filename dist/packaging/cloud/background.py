"""Install an enrolled background worker independently of Mercury sessions."""
import os
from pathlib import Path
import subprocess
import sys

from common import digest
from local import atomic, private_dir


def quoted(value,expand=True):
    value=str(value)
    if any(ord(c)<32 for c in value): raise ValueError('control character in service path')
    value=value.replace('\\','\\\\').replace('"','\\"').replace('%','%%')
    return '"'+(value.replace('$','$$') if expand else value)+'"'


def install(config_path,state_path,runner=subprocess.run,bootstrap_path=None,prepare=False):
    config_path=Path(config_path).absolute()
    from fleet import bootstrap_default, read_grant
    bootstrap_path=Path(bootstrap_path or bootstrap_default(config_path)).absolute()
    if not config_path.exists() and not bootstrap_path.exists(): return None
    if not (sys.platform.startswith('linux') or sys.platform=='darwin'):
        raise ValueError('automatic service installation requires Linux systemd or managed macOS launchd')
    from worker import configuration
    if config_path.exists(): configuration(config_path)
    else: read_grant(bootstrap_path)
    state_path=private_dir(Path(state_path).absolute())
    source=Path(__file__).resolve().parent
    names=['common.py','local.py','cloud_control.py','exporter.py','worker.py','background.py','background_macos.py','enrollment.py','fleet.py','managed.py','provision.py']
    contents={name:(source/name).read_bytes() for name in names}
    version=digest(b''.join(name.encode()+b'\0'+contents[name] for name in names))
    release=private_dir(state_path/'worker/releases'/version)
    for name,data in contents.items():
        target=release/name
        if target.exists():
            from worker import read_private
            if read_private(target)!=data: raise ValueError('installed archive worker differs from its version')
        else: atomic(target,data)
    arguments=list(map(str,[Path(sys.executable).resolve(),release/'worker.py',
        '--config',config_path,'--state',state_path,'--bootstrap',bootstrap_path,'run']))
    if sys.platform=='darwin':
        from background_macos import activate
        environment={name:os.environ[name] for name in ['XDG_DATA_HOME','MERCURY_AUDIT_STORE','MERCURY_TELEMETRY_DIR'] if name in os.environ}
        activate(arguments,state_path,environment,runner,prepare=prepare)
        print('Mercury cloud daemon installed for this account; enrollment retries automatically. Check mercury cloud status.')
        return release
    if prepare:
        from provision import linux
        linux(runner)
    command=' '.join(map(quoted,arguments))
    source_environment=[quoted(name+'='+os.environ[name],expand=False)
                        for name in ['XDG_DATA_HOME','MERCURY_AUDIT_STORE','MERCURY_TELEMETRY_DIR'] if name in os.environ]
    unit='\n'.join(['[Unit]','Description=Mercury enrolled cloud archive worker',
        'After=network-online.target','StartLimitIntervalSec=0','','[Service]',
        'Type=simple','ExecStart='+command,'Restart=on-failure','RestartSec=30',
        'UMask=0077','Nice=10','CPUQuota=20%','MemoryMax=256M','NoNewPrivileges=yes',
        'Environment=PYTHONDONTWRITEBYTECODE=1 '+' '.join(source_environment),
        '','[Install]','WantedBy=default.target',''])
    unit_path=state_path/'mercury-cloud.service'
    atomic(unit_path,unit.encode())
    for arguments in [['link',str(unit_path)],['daemon-reload'],['enable','mercury-cloud.service'],['restart','mercury-cloud.service']]:
        runner(['systemctl','--user',*arguments],check=True,timeout=30)
    if prepare:
        runner(['systemctl','--user','is-active','--quiet','mercury-cloud.service'],check=True,timeout=10)
    print('Mercury cloud service installed; enrollment retries automatically. Check mercury cloud status.')
    return release
