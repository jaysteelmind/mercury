"""Account-local upload controls, independent of collection and credentials."""
import os
from pathlib import Path
import re
import secrets

from local import atomic,locked,open_root,private_dir,read_at


def local_only(state):
    # Malformed and dangling markers also stop traffic; writers validate them.
    return os.path.lexists(Path(state)/'LOCAL_ONLY')


def paused(state):
    return local_only(state) or os.path.lexists(Path(state)/'PAUSED')


def _read(state,name):
    root=open_root(state)
    try:return read_at(root,name,missing=True,limit=1024,root_path=state)
    finally:os.close(root)


def _generation(state):
    value=_read(state,'LOCAL_ONLY')
    if value is not None and not re.fullmatch(b'[a-f0-9]{64}\n',value):
        raise ValueError('invalid local-only marker; restore the owned cloud state')
    return value


def _sync(state):
    root=open_root(state)
    try:os.fsync(root)
    finally:os.close(root)


def disable(state,existing=False):
    state=private_dir(state)
    with locked(state/'.cloud-mode.lock'):
        previous=_generation(state);_read(state,'PAUSED')
        # Unique generations also prevent ABA if an enable/disable cycle completes
        # while an older enable is still preparing its service.
        generation=previous if existing and previous is not None else (secrets.token_hex(32)+'\n').encode()
        atomic(state/'LOCAL_ONLY',generation)
        atomic(state/'PAUSED',b'local-only\n') # Also stop an already-running older worker.
        return generation


def enable_after(state,expected):
    state=private_dir(state)
    with locked(state/'.cloud-mode.lock'):
        if _generation(state)!=expected:
            raise ValueError('cloud mode changed during setup; local-only retained; retry mercury --cloud')
        if _read(state,'PAUSED') is not None:(state/'PAUSED').unlink()
        # LOCAL_ONLY remains authoritative until service preparation has succeeded.
        (state/'LOCAL_ONLY').unlink();_sync(state)


def unpause(state,explicit=False):
    state=private_dir(state)
    with locked(state/'.cloud-mode.lock'):
        if local_only(state):
            if explicit:raise ValueError('local-only mode requires mercury --cloud to enable uploads')
            _generation(state);_read(state,'PAUSED')
            atomic(state/'PAUSED',b'local-only\n')
        elif _read(state,'PAUSED') is not None:
            (state/'PAUSED').unlink();_sync(state)
