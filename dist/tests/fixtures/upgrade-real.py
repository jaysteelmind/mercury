# 2026-09-20 — protocol_version: 1: real downloaded wrapper -> installer -> migration -> restart.
# 2026-09-20T19:25:00-05:00 — protocol_version: 1: permission-denied retained artifact through wrapper.
from pathlib import Path
import tempfile, subprocess, shutil, os, sys, hashlib, shlex
source, export, shell=Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3]
shell=shutil.which(shell) or shell
def snap(root):
    def content(p):
        if p.is_symlink():return os.readlink(p)
        if not p.is_file():return 'dir'
        try:return hashlib.sha256(p.read_bytes()).hexdigest()
        except PermissionError:
            s=p.lstat();return ('unreadable',s.st_dev,s.st_ino,s.st_size,s.st_uid,s.st_gid)
    return {str(p.relative_to(root)): (p.lstat().st_mode,content(p)) for p in root.rglob('*')}
def identity(p):
    s=p.lstat();return s.st_dev,s.st_ino,s.st_mode,s.st_uid,s.st_gid,s.st_size
def write(p,text,mode=0o644):
    p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text);p.chmod(mode)
with tempfile.TemporaryDirectory(prefix='mercury-upgrade-real-') as temp:
    w=Path(temp);h=w/'home';h.mkdir();root=h/'.mercury';dist=w/'download';shims=w/'shims';shims.mkdir()
    os.symlink(shell,shims/'bash')
    for name in ('claude','jaiharness'):write(shims/name,'#!/bin/sh\nexit 0\n',0o755)
    write(shims/'tmux','#!/bin/sh\nexec '+shlex.quote(shutil.which('tmux'))+' -S '+shlex.quote(str(w/'tmux.sock'))+' "$@"\n',0o755)
    env=dict(HOME=str(h),USER='upgrade-fixture',PATH=str(shims)+':/usr/bin:/bin',LANG='C',MERCURY_TELEMETRY_DISABLE='1',MERCURY_DISABLE_LOCAL_PROFILE='1')
    def run(args,extra=None,ok=True):
        p=subprocess.run(list(map(str,args)),env=dict(env,**(extra or {})),capture_output=True,text=True)
        if ok:assert p.returncode==0,p.stdout[-6000:]+p.stderr[-3000:]
        return p
    if not sys.argv[2]:
        export=w/'export'
        run([shell,source/'bin/mercury-package','build','--source',source,'--output',export])
    # Real pre-v2 initializer, with modern app payload exactly as in older initialized source homes.
    seed=w/'seed';shutil.copytree(export,seed,symlinks=True)
    shutil.copy2(source/'tests/fixtures/older-initializers/s3a/mercury-init',seed/'bin/mercury-init')
    run([shell,seed/'bin/mercury-init',root],{'MERCURY_SOURCE_ROOT':str(export),'MERCURY_HOME':str(root),'MERCURY_COLLAB':str(root)})
    original_handoff=(root/'HANDOFF.md').read_bytes()
    write(root/'notes/jaiharness/checkpoint.md','continue this project\n',0o600)
    before_note=snap(root/'notes')
    projects=[]
    for i in range(12):
        c=h/f'legacy collaboration {i}';repo=h/f'repositories/project {i}';repo.mkdir(parents=True)
        write(repo/'user-file','repository unchanged\n',0o640)
        write(c/'notes/checkpoint.md',f'project {i} next job\n',0o600)
        write(c/'HANDOFF.md',f'Operator job {i}\n')
        write(c/'state/conversations.tsv','historical native binding\n')
        write(c/'memory/INDEX.jaiharness.md',f'Current checkpoint: `{c}/notes/checkpoint.md`\n')
        write(repo/'README.md',f'Project evidence: `{c}/notes/checkpoint.md`\n')
        write(c/'projects/archive/manifest.md','session_id: archive\n')
        os.symlink('notes/checkpoint.md',c/'link')
        projects.append((c,repo,snap(c),snap(repo)))
    reg=h/'.config/mercury/projects.tsv';write(reg,''.join(f'Project {i}\t{c}\t{repo}\t\n' for i,(c,repo,_,_) in enumerate(projects)))
    run([shell,export/'install.sh','--install','--confirm','--workspace',root,'--project',root,'--version','before-upgrade'])
    old_current=(h/'.local/share/mercury/current').resolve()
    shutil.copytree(export,dist/'dist',symlinks=True)
    write(dist/'dist/tests/manual-upgrade-release-probe','new release\n')
    shutil.copy2(source/'packaging/frozen-repo/install.sh',dist/'install.sh')
    man=run([export/'bin/mercury-package','inventory',dist/'dist']).stdout
    write(dist/'RELEASE-MANIFEST.tsv',man)
    write(dist/'PROVENANCE.txt','version: v2026.9.20\ninventory_hash: '+hashlib.sha256(man.encode()).hexdigest()+'\n')
    artifact=root/'artifacts/jaiharness/broken-media-backup-validation.json'
    write(artifact,'{"private": "retained original"}\n',0o600)
    oracle=artifact.open('rb') # close_fds prevents child tools inheriting this independent oracle.
    artifact.chmod(0)
    assert not os.access(artifact,os.R_OK),'Run the permission fixture as an unprivileged user'
    original_artifact=identity(artifact)
    before=snap(h)
    p=run([shell,dist/'install.sh','--upgrade','--dry-run']);assert snap(h)==before and 'UPGRADE_DRY_RUN PASS' in p.stdout
    print('PASS real-wrapper-dry-run-zero-writes',flush=True)
    p=run([shell,dist/'install.sh','--upgrade']);assert 'UPGRADE COMPLETE' in p.stdout
    moved=root/'projects/mercury/artifacts/jaiharness'/artifact.name
    assert identity(moved)==original_artifact
    assert oracle.read()==b'{"private": "retained original"}\n'
    print('PASS unreadable-artifact-preserved-without-permission-or-owner-changes',flush=True)
    assert (root/'projects/mercury/HANDOFF.md').read_bytes()==original_handoff
    assert snap(root/'projects/mercury/notes')==before_note
    for i,(c,repo,old,repo_before) in enumerate(projects):
        dest=root/'projects'/f'project-{i}';after=snap(dest)
        mapped={('sessions'+k[len('projects'):] if k=='projects' or k.startswith('projects/') else k):v for k,v in old.items()}
        expected_index=f'Current checkpoint: `{dest}/notes/checkpoint.md`\n'
        mapped['memory/INDEX.jaiharness.md']=(mapped['memory/INDEX.jaiharness.md'][0],hashlib.sha256(expected_index.encode()).hexdigest())
        assert all(after.get(k)==v for k,v in mapped.items()),(i,mapped,after)
        expected_repo=dict(repo_before)
        expected_readme=f'Project evidence: `{dest}/notes/checkpoint.md`\n'
        expected_repo['README.md']=(repo_before['README.md'][0],hashlib.sha256(expected_readme.encode()).hexdigest())
        assert snap(repo)==expected_repo
        backups=list(h.glob(c.name+'.migrated-*'));assert len(backups)==1 and snap(backups[0])==old
    print('PASS real-upgrade-twelve-projects-preserves-history-and-repairs-current-links',flush=True)
    current=h/'.local/share/mercury/current'
    assert current.resolve()!=old_current and (old_current/'bin/mercury').exists()
    recoveries=list((h/'.local/share/mercury').glob('upgrade-*/old-current.txt'))
    assert any(p.read_text().strip()==str(old_current) for p in recoveries)
    who=run([current/'bin/mercury','whoami'],{'MERCURY_AGENT':'jaiharness','MERCURY_HOME':str(root),'MERCURY_COLLAB':str(root/'projects/project-0'),'MERCURY_PROJECT_ID':'project-0','MERCURY_REPO':str(projects[0][1])}).stdout
    assert 'record_project_id=project-0\n' in who and 'collab='+str(root/'projects/project-0')+'\n' in who,who
    print('PASS fresh-project-binding',flush=True)
    before=snap(root);installed=current.resolve()
    p=run([shell,dist/'install.sh','--upgrade']);assert snap(root)==before and current.resolve()==installed and 'Application already matches' in p.stdout
    print('PASS real-repeat-update-preserves-entire-home',flush=True)
    # Wrapper must reject edited payload before helper can mutate anything.
    with (dist/'dist/bin/mercury-upgrade').open('a') as f:f.write('\n# tampered\n')
    before=snap(h);p=run([shell,dist/'install.sh','--upgrade'],ok=False);assert p.returncode!=0 and snap(h)==before and 'integrity' in p.stderr
    print('PASS tampered-release-refused-before-upgrade',flush=True)
    run([current/'bin/mercury-migrate','references','--rollback'],{'MERCURY_HOME':str(root),'MERCURY_COLLAB':str(root)})
    # Exercise the actual layout rollback before application rollback, with exact custom data.
    run([current/'bin/mercury-migrate','layout','--rollback'],{'MERCURY_HOME':str(root),'MERCURY_COLLAB':str(root)})
    assert identity(artifact)==original_artifact
    oracle.seek(0);assert oracle.read()==b'{"private": "retained original"}\n';oracle.close()
    assert (root/'HANDOFF.md').read_bytes()==original_handoff and snap(root/'notes')==before_note
    for c,repo,old,repo_before in projects:assert snap(c)==old and snap(repo)==repo_before
    run([current/'bin/mercury-update','--rollback','--to',old_current,'--installed',current,'--workspace',root,'--bin-dir',h/'.local/bin'])
    assert current.resolve()==old_current
    print('PASS real-layout-then-application-rollback',flush=True)
print('7 passed, 0 failed',flush=True)
