# 2026-09-20 — protocol_version: 1
from pathlib import Path
import os, sys, subprocess, tempfile, hashlib, json, fcntl
source, shell = Path(sys.argv[1]).resolve(), sys.argv[2]
passed = failed = 0

def check(name, ok, detail=''):
    global passed, failed
    print(('PASS ' if ok else 'FAIL ')+name, flush=True)
    if ok: passed += 1
    else: failed += 1; print(detail[-3000:])

def snapshot(root):
    return {str(p.relative_to(root)): (p.lstat().st_mode, os.readlink(p) if p.is_symlink() else hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else 'dir') for p in root.rglob('*')}

with tempfile.TemporaryDirectory(prefix='mercury-reference-test-') as tmp:
    h=Path(tmp); root=h/'.mercury'; old=h/'old collab'; repo=h/'project repo'; cfg=h/'.config/mercury'
    for d in (root/'memory/facts', root/'artifacts', old/'memory', old/'tasks', old/'state', cfg/'projects', repo): d.mkdir(parents=True,exist_ok=True)
    archive=root/'projects/mercury/memory';archive.mkdir(parents=True)
    (archive.parent/'manifest.md').write_text('session_id: mercury\n')
    (archive/'INDEX.jaiharness.md').write_text('historical session index\n')
    (root/'PROTOCOL_VERSION').write_text('1\n'); (root/'STARTUP.md').write_text('legacy\n')
    fact=root/'memory/facts/camera.md'; fact.write_text(f'Historical evidence {root}/artifacts/proof.json\n')
    (root/'artifacts/proof.json').write_text('{"retained": true}\n')
    (old/'state/conversations.tsv').write_text(f'old native binding\t{old}\n')
    (old/'tasks/BOARD.jaiharness.md').write_text(f'Read {root}/artifacts/proof.json\n')
    (old/'memory/INDEX.jaiharness.md').write_text(f'Read {root}/memory/facts/camera.md\nMERCURY_HOME={root} bin/mercury-memory recall "camco"\n')
    brief=cfg/'projects/alpha.md'
    brief.write_text(f'protocol_version: 1\nproject_id: alpha\nproject_name: Alpha\nrepo_dir: {repo}\ncollab_dir: {old}\ncreated: 2026-09-01T00:00:00Z\ncreated_by: mercury\n\n# Project Brief\nRead `{old}/memory/INDEX.jaiharness.md`.\nRead `{root}/artifacts/proof.json`.\nKeep `{old}-other/memory` alone.\n')
    with brief.open('a') as f:f.write(f'Current self: `{root}/projects/mercury/memory/INDEX.jaiharness.md`\n')
    (cfg/'projects.tsv').write_text(f'Alpha\t{old}\t{repo}\t{brief}\n')
    (repo/'README.md').write_text(f'Read `{old}/memory/INDEX.jaiharness.md` and `{root}/artifacts/proof.json`.\n')
    env=dict(HOME=str(h),USER='test',PATH='/usr/bin:/bin',MERCURY_HOME=str(root),MERCURY_COLLAB=str(root),MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_TELEMETRY_DISABLE='1')
    def run(*args):
        return subprocess.run([shell,str(source/'bin/mercury-migrate'),*args],env=env,text=True,capture_output=True)
    p=run('layout','--confirm')
    check('fixture-migrates',p.returncode==0,p.stdout+p.stderr)
    if p.returncode: sys.exit(1)
    c=root/'projects/alpha'; selfc=root/'projects/mercury'
    protected=[selfc/'memory/facts/camera.md',selfc/'artifacts/proof.json',c/'state/conversations.tsv']
    protected_before={str(p):p.read_bytes() for p in protected}
    original={str(p):p.read_bytes() for p in (c/'project.md',c/'memory/INDEX.jaiharness.md',c/'tasks/BOARD.jaiharness.md',repo/'README.md',root/'memory/INDEX.jaiharness.md')}
    before=snapshot(h); p=run('references','--dry-run')
    check('reference-preview-read-only-and-lists-documents',p.returncode==0 and snapshot(h)==before and str(repo/'README.md') in p.stdout and str(c/'project.md') in p.stdout,p.stdout+p.stderr)
    p=run('references','--confirm')
    check('reference-repair-applies',p.returncode==0 and 'REFERENCES PASS' in p.stdout,p.stdout+p.stderr)
    if p.returncode: sys.exit(1)
    check('brief-links-repaired-with-header-and-provenance-preserved',f'`{c}/memory/INDEX.jaiharness.md`' in (c/'project.md').read_text() and f'`{selfc}/artifacts/proof.json`' in (c/'project.md').read_text() and f'collab {old} retained' in (c/'project.md').read_text() and f'`{old}-other/memory`' in (c/'project.md').read_text() and (c/'project.md').read_bytes().split(b'\n\n')[0]==original[str(c/'project.md')].split(b'\n\n')[0])
    check('reused-archive-prefix-does-not-rewrite-current-collab',f'Current self: `{selfc}/memory/INDEX.jaiharness.md`' in (c/'project.md').read_text() and f'Current self: `{selfc}/sessions/mercury' not in (c/'project.md').read_text())
    check('repo-readme-and-board-repaired',str(selfc/'artifacts/proof.json') in (repo/'README.md').read_text() and str(selfc/'artifacts/proof.json') in (c/'tasks/BOARD.jaiharness.md').read_text())
    check('memory-command-overrides-inherited-collab-and-uses-installed-tool',f'MERCURY_COLLAB={selfc} mercury memory recall' in (c/'memory/INDEX.jaiharness.md').read_text())
    check('root-baseline-explains-relocation',str(selfc/'memory') in (root/'memory/INDEX.jaiharness.md').read_text() and 'No facts yet.' not in (root/'memory/INDEX.jaiharness.md').read_text())
    check('history-artifacts-native-bindings-byte-exact',all(p.read_bytes()==protected_before[str(p)] for p in protected))
    backup=next(h.glob('old collab.migrated-*'))
    check('retained-originals-not-rewritten',(backup/'memory/INDEX.jaiharness.md').read_bytes()==original[str(c/'memory/INDEX.jaiharness.md')])
    before=snapshot(h);p=run('references','--confirm')
    check('already-repaired-rerun-zero-writes',p.returncode==0 and snapshot(h)==before,p.stdout+p.stderr)
    p=run('layout','--rollback')
    check('layout-rollback-requires-reference-recovery',p.returncode!=0 and 'references' in p.stderr,p.stdout+p.stderr)
    p=run('references','--rollback')
    check('reference-rollback-restores-preimages',p.returncode==0 and all(Path(k).read_bytes()==v for k,v in original.items()),p.stdout+p.stderr)
    p=run('references','--confirm')
    check('can-repair-existing-v2-again',p.returncode==0,p.stdout+p.stderr)
    (repo/'README.md').write_text('new operator edits\n')
    p=run('references','--rollback')
    check('rollback-preserves-newer-edits',p.returncode!=0 and (repo/'README.md').read_text()=='new operator edits\n' and 'retained' in p.stderr,p.stdout+p.stderr)
    # Recover the later edit explicitly, then simulate a crash after the first atomic replacement.
    latest=max(root.glob('.migrate/references-*/plan.json'),key=lambda p:p.stat().st_mtime_ns)
    plan=json.loads(latest.read_text())
    readme=next(r for r in plan['files'] if r['path']==str(repo/'README.md'))
    (repo/'README.md').write_bytes((latest.parent/f"{readme['number']}.after").read_bytes())
    p=run('references','--rollback')
    check('rollback-retry-after-newer-edit-resolved',p.returncode==0,p.stdout+p.stderr)
    r=plan['files'][0]
    Path(r['path']).write_bytes((latest.parent/f"{r['number']}.after").read_bytes())
    (latest.parent/'state').write_text('applying\n')
    before=snapshot(h);p=run('references','--dry-run')
    check('interrupted-repair-refuses-rerun-without-writes',p.returncode!=0 and 'interrupted reference repair' in p.stderr and snapshot(h)==before,p.stdout+p.stderr)
    p=run('references','--rollback')
    check('partial-repair-rollback-restores-all-preimages',p.returncode==0 and all(Path(k).read_bytes()==v for k,v in original.items()),p.stdout+p.stderr)
    runtime=c/'state/live';runtime.mkdir()
    with (runtime/'launch.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        before=snapshot(h);p=run('references','--confirm')
        check('launch-lock-excludes-reference-writes',p.returncode!=0 and 'runtime lock held' in p.stderr and snapshot(h)==before,p.stdout+p.stderr)
    (runtime/'mercury-live.pid').write_text(str(os.getpid())+'\n')
    before=snapshot(h);p=run('references','--confirm')
    check('live-project-excludes-reference-writes',p.returncode!=0 and 'live' in p.stderr and snapshot(h)==before,p.stdout+p.stderr)
    (runtime/'mercury-live.pid').unlink()
    # A linked README is never followed; unresolved targets stay explicit and unchanged.
    outside=h/'outside.md';outside.write_bytes(original[str(repo/'README.md')])
    (repo/'README.md').unlink();(repo/'README.md').symlink_to(outside)
    with (c/'project.md').open('a') as f:f.write(f'\nMissing: `{root}/artifacts/no-such-file.json`\n')
    outside_before=outside.read_bytes();p=run('references','--confirm')
    check('symlink-document-retained-and-reported',p.returncode==0 and 'UNRESOLVED linked-document=' in p.stdout and outside.read_bytes()==outside_before,p.stdout+p.stderr)
    check('missing-target-not-invented',p.returncode==0 and 'UNRESOLVED file=' in p.stdout and f'{root}/artifacts/no-such-file.json' in (c/'project.md').read_text(),p.stdout+p.stderr)
    os.rename(root/'.migrate',h/'saved-journals')
    before=snapshot(h);p=run('references','--dry-run')
    check('missing-relocation-history-not-reported-clean',p.returncode!=0 and 'journals' in p.stderr and snapshot(h)==before,p.stdout+p.stderr)
    os.rename(h/'saved-journals',root/'.migrate')
    # A later interrupted rows-only migration must recover before older reference repairs.
    second=h/'second-collab';second.mkdir();(second/'HANDOFF.md').write_text('second project\n')
    (cfg/'projects.tsv').write_text(f'Beta\t{second}\t{repo}\t\n')
    shim=h/'shim/perl';shim.parent.mkdir()
    shim.write_text('#!/bin/sh\nfor arg do\ncase "$arg" in *"migrate verify copy beta:"*) exit 73;; esac\ndone\nexec /usr/bin/perl "$@"\n');shim.chmod(0o755)
    env['PATH']=str(shim.parent)+':/usr/bin:/bin'
    p=run('layout','--confirm')
    check('later-layout-fixture-interrupted',p.returncode!=0,p.stdout+p.stderr)
    env['PATH']='/usr/bin:/bin'
    before_document=(c/'project.md').read_bytes();p=run('layout','--rollback')
    check('later-partial-layout-recovers-without-reference-deadlock',p.returncode==0 and (root/'.mercury-home').exists() and (c/'project.md').read_bytes()==before_document,p.stdout+p.stderr)
print(f'{passed} passed, {failed} failed')
sys.exit(bool(failed))
