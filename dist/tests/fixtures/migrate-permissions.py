# 2026-09-20T19:20:00-05:00 — protocol_version: 1: real permission failures in private homes.
from pathlib import Path
import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile

source, shell = Path(sys.argv[1]).resolve(), sys.argv[2]
passed = failed = 0


def check(name, condition, detail=''):
    global passed, failed
    print(('PASS ' if condition else 'FAIL ') + name, flush=True)
    if condition:
        passed += 1
    else:
        failed += 1
        print(detail[-2500:], flush=True)


def identity(p):
    s = p.lstat()
    return s.st_dev, s.st_ino, s.st_mode, s.st_uid, s.st_gid, s.st_size


def snapshot(root):
    result = {}
    def walk(p):
        s = p.lstat()
        value = None
        if stat.S_ISLNK(s.st_mode):
            value = os.readlink(p)
        elif stat.S_ISREG(s.st_mode):
            try:
                value = hashlib.sha256(p.read_bytes()).hexdigest()
            except PermissionError:
                value = 'unreadable'
        result[str(p.relative_to(root))] = identity(p), value
        if stat.S_ISDIR(s.st_mode):
            try:
                children = list(p.iterdir())
            except PermissionError:
                return
            for child in children:
                walk(child)
    walk(root)
    return result


with tempfile.TemporaryDirectory(prefix='mercury-permissions-') as temp:
    w = Path(temp)
    for case in ('retained', 'interrupted', 'copied-file', 'blocked-directory', 'fifo', 'archive-fifo', 'unwritable-home', 'unwritable-moved-directory'):
        h = w / case
        root = h / '.mercury'
        root.mkdir(parents=True)
        (root / 'PROTOCOL_VERSION').write_text('1\n')
        (root / 'STARTUP.md').write_text('legacy workspace\n')
        env = dict(HOME=str(h), USER='mercury-permissions', PATH='/usr/bin:/bin',
                   MERCURY_HOME=str(root), MERCURY_COLLAB=str(root),
                   MERCURY_DISABLE_LOCAL_PROFILE='1', MERCURY_TELEMETRY_DISABLE='1')
        def run(mode):
            return subprocess.run([shell, str(source / 'bin/mercury-migrate'), 'layout', mode],
                                  env=env, capture_output=True, text=True)
        artifact = root / 'artifacts/jaiharness/broken-media-backup-validation.json'
        artifact.parent.mkdir(parents=True)
        payload = b'{"retained": "private original bytes"}\n'
        artifact.write_bytes(payload)
        # Keep an open read descriptor as an independent content oracle. The migration cannot
        # inherit it; it only sees the permission-denied pathname, as on Monster.
        with artifact.open('rb') as oracle:
            artifact.chmod(0)
            if os.access(artifact, os.R_OK):
                raise RuntimeError('Run this suite as an unprivileged user; permission denial is required')
            original = identity(artifact)
            blocked = None
            if case == 'copied-file':
                c = h / 'external'
                c.mkdir()
                os.rename(artifact, c / artifact.name)
                artifact = c / artifact.name
                cfg = h / '.config/mercury'
                cfg.mkdir(parents=True)
                (cfg / 'projects.tsv').write_text(f'External\t{c}\t{h}/repo\t\n')
            elif case in ('unwritable-home', 'unwritable-moved-directory'):
                blocked = root if case == 'unwritable-home' else root / 'artifacts'
                blocked.chmod(0o555)
            elif case == 'blocked-directory':
                blocked = root / 'artifacts/sealed'
                blocked.mkdir()
                (blocked / 'hidden').write_text('must not be skipped\n')
                blocked.chmod(0)
            elif case in ('fifo', 'archive-fifo', 'unwritable-home', 'unwritable-moved-directory'):
                parent = root / 'artifacts'
                if case == 'archive-fifo':
                    parent = root / 'projects/history'
                    parent.mkdir(parents=True)
                    (parent / 'manifest.md').write_text('session_id: history\n')
                os.mkfifo(parent / 'pipe')
            else:
                # A link to an unreadable directory outside the move must not be followed.
                blocked = h / 'outside'
                blocked.mkdir()
                blocked.chmod(0)
                os.symlink(str(blocked), root / 'artifacts/outside-link')
            try:
                before = snapshot(h)
                p = run('--dry-run')
                if case not in ('retained', 'interrupted'):
                    diagnostic = 'unsupported object type' if 'fifo' in case else 'cannot'
                    check(case + '-dry-run-refuses-zero-writes', p.returncode != 0 and
                          diagnostic in p.stderr and snapshot(h) == before, p.stdout + p.stderr)
                    p = run('--confirm')
                    check(case + '-confirm-refuses-zero-writes', p.returncode != 0 and
                          snapshot(h) == before, p.stdout + p.stderr)
                    continue
                check(case + '-dry-run-permits-zero-writes', p.returncode == 0 and
                      snapshot(h) == before, p.stdout + p.stderr)
                if p.returncode:
                    continue
                if case == 'interrupted':
                    shim = h / '.local/bin/perl'
                    shim.parent.mkdir(parents=True)
                    shim.write_text('#!/bin/sh\nfor arg do\ncase "$arg" in *"migrate publish self:"*) exit 73;; esac\ndone\nexec /usr/bin/perl "$@"\n')
                    shim.chmod(0o755)
                    env['PATH'] = str(shim.parent) + ':/usr/bin:/bin'
                p = run('--confirm')
                if case == 'interrupted':
                    check('interrupted-after-state-move', p.returncode != 0 and not artifact.exists(), p.stdout + p.stderr)
                    shim.unlink()
                else:
                    dest = root / 'projects/mercury/artifacts/jaiharness' / artifact.name
                    check('migration-retains-inode-mode-owner-size', p.returncode == 0 and
                          dest.exists() and identity(dest) == original, p.stdout + p.stderr)
                    check('migration-keeps-symlink-target', os.readlink(dest.parent.parent / 'outside-link') == str(blocked))
                p = run('--rollback')
                check(case + '-rollback-restores-original', p.returncode == 0 and
                      'MIGRATE_ROLLBACK PASS journal=' in p.stdout and artifact.exists() and
                      identity(artifact) == original, p.stdout + p.stderr)
                oracle.seek(0)
                check(case + '-original-content-unchanged', oracle.read() == payload)
            finally:
                if blocked is not None:
                    blocked.chmod(0o700)

print(f'permissions: {passed} passed, {failed} failed', flush=True)
sys.exit(bool(failed))
