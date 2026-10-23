"""Private local I/O used by archive staging and worker checkpoints."""
import os
import fcntl
import hashlib
from contextlib import contextmanager
from pathlib import Path
import stat
import tempfile


def check(fd, directory=False, private=True):
    info = os.fstat(fd)
    expected = 0o700 if directory else 0o600
    if (info.st_uid != os.getuid() or (stat.S_IMODE(info.st_mode) != expected if private else info.st_mode & 0o002) or
            (not stat.S_ISDIR(info.st_mode) if directory else not stat.S_ISREG(info.st_mode)) or
            (not directory and info.st_nlink != 1)):
        raise ValueError('archive path is not a private, owned regular file/directory')
    return info


def open_root(path, private=True):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try: check(fd, True, private)
    except Exception: os.close(fd); raise
    return fd


def open_at(root, path, missing=False, private=True):
    parts = path.split('/')
    if any(p in {'', '.', '..'} for p in parts): raise ValueError('unsafe relative path')
    directory = os.dup(root)
    try:
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            os.close(directory); directory = child
            check(directory, True, private)
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=directory)
        try: check(fd, private=private)
        except Exception: os.close(fd); raise
        return fd
    except FileNotFoundError:
        if missing: return None
        raise
    finally:
        os.close(directory)


def read_at(root, path, missing=False, limit=32*1024*1024, private=True):
    fd = open_at(root, path, missing, private)
    if fd is None: return None
    with os.fdopen(fd, 'rb') as source:
        data = source.read(limit+1)
        if len(data) > limit: raise ValueError('metadata exceeds the bounded reader limit')
        return data


def exists_at(root, name):
    try: os.stat(name, dir_fd=root, follow_symlinks=False); return True
    except FileNotFoundError: return False


def private_dir(path):
    path = Path(path)
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = open_root(path)
    os.close(fd)
    return path


def atomic(path, data):
    path = Path(path)
    directory = open_root(path.parent)
    name = None
    try:
        fd, name = tempfile.mkstemp(prefix='.write-', dir=path.parent)
        with os.fdopen(fd, 'wb') as output:
            output.write(data); output.flush(); os.fsync(output.fileno())
        os.replace(name, path); name = None
        os.fsync(directory)
    finally:
        if name is not None: os.unlink(name)
        os.close(directory)


def create(path,data):
    """Publish complete private bytes without replacing an existing identity."""
    path=Path(path)
    directory=open_root(path.parent)
    name=None
    try:
        fd,name=tempfile.mkstemp(prefix=create_prefix(path),dir=path.parent)
        with os.fdopen(fd,'wb') as output:
            output.write(data); output.flush(); os.fsync(output.fileno())
        os.link(name,path,follow_symlinks=False)
        os.unlink(name); name=None
        os.fsync(directory)
    finally:
        if name is not None: os.unlink(name)
        os.close(directory)


def create_prefix(path):
    return '.create-'+hashlib.sha256(Path(path).name.encode()).hexdigest()[:16]+'-'


def recover_create(path):
    """Finish an interrupted exclusive publication while holding the provisioning lock.

    Only remove its private staging link to the exact same inode. Other hardlinks
    remain errors; published bytes and identity are never replaced during recovery.
    """
    path=Path(path)
    directory=open_root(path.parent)
    fd=None
    try:
        try: fd=os.open(path.name,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW,dir_fd=directory)
        except FileNotFoundError: return
        info=os.fstat(fd)
        if info.st_nlink==1: check(fd); return
        if (info.st_nlink!=2 or info.st_uid!=os.getuid() or not stat.S_ISREG(info.st_mode) or
                stat.S_IMODE(info.st_mode)!=0o600):
            raise ValueError('credential publication has unexpected links or permissions')
        with os.scandir(directory) as entries:
            for entry in entries:
                if not entry.name.startswith(create_prefix(path)): continue
                other=entry.stat(follow_symlinks=False)
                if (other.st_dev,other.st_ino)!=(info.st_dev,info.st_ino): continue
                os.unlink(entry.name,dir_fd=directory)
                os.fsync(directory)
                check(fd)
                return
        raise ValueError('credential publication has an unrelated hardlink')
    finally:
        if fd is not None: os.close(fd)
        os.close(directory)


@contextmanager
def locked(path):
    path=Path(path)
    directory=open_root(path.parent)
    fd=None
    try:
        # macOS can return spurious ENOENT when openat(O_CREAT) races the first
        # creation. Separate exclusive creation from opening the existing inode.
        try:fd=os.open(path.name,os.O_RDWR|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=directory)
        except FileExistsError:fd=os.open(path.name,os.O_RDWR|os.O_NOFOLLOW,dir_fd=directory)
        check(fd)
        fcntl.flock(fd,fcntl.LOCK_EX)
        yield
    finally:
        if fd is not None: os.close(fd)
        os.close(directory)
