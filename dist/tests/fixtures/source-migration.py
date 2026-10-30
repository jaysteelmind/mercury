# 2026-09-19 — protocol_version: 1: multi-project retention and source ship-set continuity.
from pathlib import Path
import subprocess, tempfile, os, stat, hashlib, json, time, shutil, sys, re
APP=Path(sys.argv[1]).resolve()
TEST_SHELL=sys.argv[2]
OUT=Path(sys.argv[3])
OUT.mkdir(parents=True,exist_ok=True)
passes=failures=0
def check(name, condition, detail=''):
    global passes,failures
    if condition:
        passes+=1; print('PASS '+name,flush=True)
    else:
        failures+=1; print('FAIL '+name+' '+str(detail),flush=True)
def measure(path, exclude=(), include_root=False):
    total=objects=0
    def walk(p):
        nonlocal total,objects
        st=p.lstat(); objects+=1
        if stat.S_ISREG(st.st_mode): total+=st.st_size
        elif stat.S_ISDIR(st.st_mode):
            for child in p.iterdir(): walk(child)
    if include_root: walk(path)
    else:
        for child in path.iterdir():
            if child.name not in exclude: walk(child)
    return total,objects
rows=[]
def tree(root,exclude=()):
    out={}
    for parent,ds,fs in os.walk(root,followlinks=False):
        relparent=Path(parent).relative_to(root)
        for name in list(ds)+fs:
            p=Path(parent)/name; rel=str(relparent/name)
            if rel in exclude:
                if name in ds: ds.remove(name)
                continue
            st=p.lstat(); mode=stat.S_IMODE(st.st_mode)
            if p.is_symlink(): out[rel]=['link',mode,os.readlink(p)]
            elif p.is_file(): out[rel]=['file',mode,hashlib.sha256(p.read_bytes()).hexdigest()]
            else: out[rel]=['dir',mode]
    return out
for label,sh in [('source-migration',TEST_SHELL)]:
    with tempfile.TemporaryDirectory(prefix='mercury-source-rehearsal-') as temp:
        w=Path(temp); h=w/'home'; root=h/'.mercury'; c=h/'old-collab'; repo=h/'repo'; repo.mkdir(parents=True)
        tmp=w/'tmp'; tmp.mkdir(); old=w/'old-app/bin'; old.mkdir(parents=True)
        for name in ['mercury-resolve.sh','mercury-workspace.sh','mercury-install-state.sh']:
            shutil.copy2(APP/'bin'/name,old/name)
        shutil.copy2(APP/'tests/fixtures/older-initializers/s3a/mercury-init',old/'mercury-init')
        env={'HOME':str(h),'PATH':'/usr/bin:/bin','TMPDIR':str(tmp),'USER':'mercury-rehearsal','MERCURY_DISABLE_LOCAL_PROFILE':'1','MERCURY_TELEMETRY_DISABLE':'1','MERCURY_SOURCE_ROOT':str(APP),'MERCURY_HOME':str(root),'MERCURY_COLLAB':str(root),'MERCURY_CLAUDE_BIN':'/bin/true','MERCURY_JAIHARNESS_BIN':'/bin/true'}
        def run(name,args,extra=None):
            start=time.monotonic(); p=subprocess.run([sh,*map(str,args)],env=dict(env,**(extra or {})),text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
            (OUT/f'{label}.{name}.log').write_text(p.stdout)
            return p.returncode,p.stdout,round(time.monotonic()-start,3)
        for dest in [root,c]:
            rc,out,_=run('init-'+dest.name,[old/'mercury-init',dest]); assert rc==0,out
        # The seed initializer alone needs a source hint. Installed commands must resolve their own tools.
        env.pop('MERCURY_SOURCE_ROOT')
        def write(p,data):
            p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(data if isinstance(data,bytes) else data.encode())
        for rel in ['packaging/frozen-repo/install.sh','packaging/frozen-repo/pre-push','.git/retained','local-profile/retained','verification/baseline','unknown-root.txt','.unknown-root','notes/jaiharness/retained','reviews/retained','plans/retained','imports/retained','tasks/BOARD.jaiharness.md']:
            write(root/rel,'retained '+rel+'\n')
        # The fixture owns these local-only canaries; classify them explicitly so the real
        # packager can compare the source ship-set before/after migration without a stub.
        with (root/'packaging/manifest.tsv').open('a') as f:
            for rel in ('verification/baseline','unknown-root.txt','.unknown-root','imports/retained'):
                f.write(f'local-state\texact\t{rel}\tfixture retention canary\n')
        nested=root/'artifacts/old-home/state/live'; write(nested/'mercury-live.pid','42424242\n'); write(nested/'launch.claim/claim','pid: 42424242\n')
        write(root/'artifacts/old-home/bin/mercury','# inert historical source fixture\n')
        write(root/'artifacts/large/binary',bytes(range(256))*4096)
        os.symlink('../large/binary',root/'artifacts/old-home/data-link')
        for home in [root,c]:
            write(home/'state/conversations.tsv',f'# mercury conversations v1: native_id\tagent\tproject_id\tcollab\tlaunch_id\tcreated\n11111111-2222-4333-8444-555555555555\tjaiharness\tmercury\t{home}\told\t2026-09-01T00:00:00Z\n')
            write(home/'sessions/old-session/manifest.md','# Mercury session archive\nsession_id: old-session\n')
            write(home/'projects/old-project-archive/manifest.md','# Mercury session archive\nsession_id: old-project-archive\n')
            write(home/'notes/empty-canary','content survives\n'); (home/'notes/empty-dir').mkdir()
        write(c/'bin/mercury', '# drifted old clone, retained only in backup\n')
        cfg=h/'.config/mercury'; brief=cfg/'projects/alpha.md'
        write(brief,f'protocol_version: 1\nproject_id: alpha\nproject_name: Alpha\nrepo_dir: {repo}\ncollab_dir: {c}\ncreated: 2026-09-01T00:00:00Z\ncreated_by: mercury\n\n# Alpha brief\n\n## First Job\nkeep the project context\n')
        write(cfg/'projects.tsv',f'# Mercury projects\nAlpha\t{c}\t{repo}\t{brief}\n')
        write(cfg/'projects.tsv',(cfg/'projects.tsv').read_text()+f'Absent\t{h}/absent\t{h}/absent-repo\t\n')
        # Independent repositories plus small legacy collaboration trees: no application clones
        # are necessary in a project's collab. Exercise many rows, spaces, hidden/binary files,
        # empty directories, modes, links and historical sessions without writing outside w.
        extras=[]
        for i in range(int(os.environ.get('MERCURY_TEST_PROJECT_COUNT','12'))):
            ident=f'project-{i:02d}'; extra=h/f'collaboration {i}'; project=h/f'repository {i}'
            for base in (extra,project):
                write(base/'nested/payload.bin',bytes(range(256))+ident.encode())
                write(base/'.private','retained '+ident+'\n'); (base/'.private').chmod(0o600)
                (base/'empty directory').mkdir(); os.symlink('nested/payload.bin',base/'payload-link')
            write(extra/'notes/checkpoint.md','Continue '+ident+' after restart\n')
            write(extra/'projects/archive/manifest.md','# Mercury session archive\nsession_id: archive\n')
            write(extra/'state/conversations.tsv','# historical native ids stay historical\n')
            with (cfg/'projects.tsv').open('a') as f: f.write(f'{ident}\t{extra}\t{project}\t\n')
            extras.append((ident,extra,project,tree(extra),tree(project)))
        retention=os.environ.get('MERCURY_TEST_RETENTION_TOOL')
        evidence=w/'retention.json'
        def retention_check(action):
            args=[sys.executable,retention,action,str(evidence)]
            if action=='capture': args += list(map(str,[root,cfg/'projects.tsv',cfg/'projects']))
            p=subprocess.run(args,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
            check('runbook-retention-'+action,p.returncode==0,p.stdout)
        if retention: retention_check('capture')
        old_app=os.environ.get('MERCURY_TEST_WINDOW_OLD_APP')
        installed=None
        if old_app:
            prefix=w/'install'; previous=prefix/'versions'/Path(old_app).name; previous.parent.mkdir(parents=True)
            shutil.copytree(old_app,previous,symlinks=True)
            os.symlink(previous,prefix/'current')
            user_bin=w/'user-bin'
            update_args=['--installed',prefix/'current','--bin-dir',user_bin,'--workspace',root,'--project',root]
            initial_tree=tree(root,('.migrate','.mercury-home.lock'))
            rc,out,_=run('window-update',[previous/'bin/mercury','update','--confirm','--source',APP,*update_args,'--version','s6-window'])
            assert rc==0,out
            if (prefix/'pending').exists():
                rc,out,_=run('window-activate',[previous/'bin/mercury','update','--activate-pending',*update_args]); assert rc==0,out
            installed=(prefix/'current').resolve()
            check('window-installed-new-version',installed!=previous and (installed/'bin/mercury-migrate').read_bytes()==(APP/'bin/mercury-migrate').read_bytes())
            check('window-update-preserves-legacy-source',tree(root,('.migrate','.mercury-home.lock'))==initial_tree)
            # The rest of this rehearsal now executes the newly installed command, including layout rollback.
            command=installed/'bin/mercury'
        else: command=APP/'bin/mercury'
        root_ex=('.mercury/.migrate','.mercury/.mercury-home.lock')
        before=tree(h,root_ex); artifact_before=tree(root/'artifacts'); art_inode=(root/'artifacts').stat().st_ino
        clone_names=['bin','templates','tests','packaging','install.sh','README.md','STARTUP.md','PROTOCOL.md','PROTOCOL_VERSION','.gitignore','.git','local-profile','verification','unknown-root.txt','.unknown-root']
        app_before={k:v for k,v in tree(root).items() if k.split('/')[0] in clone_names}
        legacy_before=tree(c)
        def ship_tree(home):
            rc,out,_=run('ship-'+home.name,[APP/'bin/mercury-package','classify','--source',home])
            paths={line.split('\t')[1] for line in out.splitlines() if line.startswith('ship\t')}
            assert rc==0 and 'bin/mercury' in paths and 'templates/workspace/generic/locks/README.md' in paths,out
            snapshot=tree(home)
            return {p:snapshot.get(p) for p in paths}
        ship_before=ship_tree(root)
        rc,out,_=run('legacy-launch',[command,'--select','1','--dry-run']); assert rc!=0 and 'migrate layout' in out and tree(h,root_ex)==before
        rc,plan,plan_s=run('dry',[command,'migrate','layout','--dry-run']); assert rc==0,plan; assert tree(h,root_ex)==before
        check('dry-run-zero-writes', tree(h,root_ex)==before and not (root/'.migrate').exists())
        def fields(prefix):
            line=next((x for x in plan.splitlines() if x.startswith(prefix)), '')
            return {k:int(v) for k,v in re.findall(r'(\w+)=(\d+)',line)}
        clones='bin templates tests packaging install.sh README.md STARTUP.md PROTOCOL.md PROTOCOL_VERSION .gitignore'.split()
        full=measure(c); retained=measure(c,clones)
        moved=[measure(root/x,include_root=True) for x in 'HANDOFF.md log memory notes reviews artifacts tasks locks state sessions plans imports'.split() if (root/x).exists()]
        moved += [measure(x,include_root=True) for x in (root/'projects').iterdir()]
        mv=tuple(map(sum,zip(*moved)))
        expected={'copy_input_file_bytes':full[0],'copy_input_objects':full[1],'retained_copy_file_bytes':retained[0],'retained_copy_objects':retained[1]}
        check('full-copy-and-filtered-copy-size',fields('SIZE project=alpha ')==expected, fields('SIZE project=alpha '))
        check('absent-copy-zero-baseline-excluded',fields('SIZE project=absent ')==dict.fromkeys(expected,0))
        self_expected={'moved_file_bytes':mv[0],'moved_objects':mv[1]}
        check('self-size-links-not-followed',fields('SIZE self ')==self_expected, fields('SIZE self '))
        extra_sizes=[measure(extra) for _,extra,_,_,_ in extras]
        totals=dict(expected,**self_expected)
        for key in ('copy_input_file_bytes','retained_copy_file_bytes'): totals[key]+=sum(x[0] for x in extra_sizes)
        for key in ('copy_input_objects','retained_copy_objects'): totals[key]+=sum(x[1] for x in extra_sizes)
        check('size-totals-exact',fields('SIZE total ')==totals)
        check('sizes-described-logical-not-reserved','logical regular-file bytes' in plan and 'not a reservation' in plan)
        has_size=bool(fields('SIZE total '))
        # A clone excluded from retained state is STILL copied initially: failed enumeration must refuse.
        unreadable=c/'bin/unreadable'; unreadable.mkdir(); write(unreadable/'payload','must enumerate')
        unreadable.chmod(0)
        try:
            rc,out,_=run('unreadable',[command,'migrate','layout','--dry-run'])
            check('unreadable-copy-input-refuses',rc!=0 and 'cannot measure' in out,out)
            check('unreadable-no-journal',not (root/'.migrate').exists())
        finally: unreadable.chmod(0o755); shutil.rmtree(unreadable)
        # Deterministically substitute only sizing lstat st_dev; no mount or host mutations.
        shim=h/'.local/bin/perl'; shim.parent.mkdir(parents=True,exist_ok=True)
        write(shim, '#!'+sys.executable+'\n'+
            'import os,sys\na=sys.argv[1:]\n'+
            "if '-e' in a and 'mercury migration sizing' in a[a.index('-e')+1]:\n"+
            " i=a.index('-e')+1; open(os.environ['SIZE_GATE'],'w').write('hit'); a[i]=\"BEGIN { *CORE::GLOBAL::lstat = sub (_) { my @s = CORE::lstat($_[0]); $s[0] += 1 if $_[0] eq $ENV{SIZE_CROSS_DEVICE}; return @s; }; }\\n\"+a[i]\n"+
            "os.execv('/usr/bin/perl',['perl',*a])\n")
        shim.chmod(0o755)
        gate=w/'size-gate'
        for action in ['--dry-run','--confirm']:
            rc,out,_=run('cross-device-'+action[2:],[command,'migrate','layout',action],{'SIZE_GATE':str(gate),'SIZE_CROSS_DEVICE':str(root/'artifacts')})
            check('cross-device-refuses-'+action,rc!=0 and 'cross-filesystem' in out and gate.exists(),out)
            check('cross-device-zero-writes-'+action,not (root/'.migrate').exists() and not (root/'.mercury-home.lock').exists())
            if action=='--confirm' and rc==0:
                rc,out,_=run('undo-missing-guard',[command,'migrate','layout','--rollback']); assert rc==0,out
                shutil.rmtree(root/'.migrate'); (root/'.mercury-home.lock').unlink()
        shim.unlink(); shim.parent.rmdir(); shim.parent.parent.rmdir()
        check('preflight-probes-retained',tree(h,root_ex)==before)

        free=os.statvfs(root); available=free.f_bavail*free.f_frsize
        rc,out,confirm_s=run('confirm',[command,'migrate','layout','--confirm']); assert rc==0,out
        after=tree(root); assert app_before=={k:v for k,v in after.items() if k.split('/')[0] in clone_names}
        moved=root/'projects/mercury'
        check('source-package-unchanged-after-migration',ship_tree(root)==ship_before)
        many_ok=True; identity_ok=True
        for ident,extra,project,collab_before,repo_before in extras:
            dest=root/'projects'/ident
            mapped={('sessions/'+k[len('projects/'):] if k.startswith('projects/') else 'sessions' if k=='projects' else k):v for k,v in collab_before.items()}
            dest_tree=tree(dest)
            backups=list(h.glob(extra.name+'.migrated-*'))
            many_ok &= tree(project)==repo_before and all(dest_tree.get(k)==v for k,v in mapped.items())
            many_ok &= len(backups)==1 and tree(backups[0])==collab_before
            rc,observed,_=run('whoami-'+ident,[command,'whoami'],{'MERCURY_AGENT':'jaiharness','MERCURY_COLLAB':str(dest),'MERCURY_PROJECT_ID':ident,'MERCURY_REPO':str(project)})
            identity_ok &= rc==0 and f'record_project_id={ident}\n' in observed and f'repo={project}\n' in observed and f'collab={dest}\n' in observed
        check('many-project-files-and-originals-retained',many_ok,f'{len(extras)} additional projects')
        check('many-project-fresh-bindings-resolve',identity_ok)
        after_noop=tree(h,root_ex)
        rc,out,_=run('repeat-migration',[command,'migrate','layout','--confirm'])
        check('repeat-migration-is-zero-write',rc==0 and 'NOTHING to migrate' in out and tree(h,root_ex)==after_noop,out)
        if installed:
            # A subsequent application replacement on the already-migrated multi-project home
            # must leave every project object alone. Reuse the verified export, not a stub.
            state_before_update=tree(root,('.migrate','.mercury-home.lock'))
            next_version=prefix/'versions/s6-repeat'
            next_payload=w/'repeat-export'
            shutil.copytree(installed,next_payload,ignore=shutil.ignore_patterns('.mercury-install-root'))
            rc,out,_=run('v2-application-update',[next_payload/'install.sh','--install','--confirm','--source',next_payload,
                '--install-dir',next_version,'--current-link',prefix/'current','--bin-dir',user_bin,
                '--workspace',root,'--project',root,'--version','s6-repeat'])
            check('window-update-v2-preserves-all-projects',rc==0 and (prefix/'current').resolve()==next_version and tree(root,('.migrate','.mercury-home.lock'))==state_before_update,out)
            rc,out,_=run('v2-repeat-update',[next_version/'bin/mercury','update','--confirm','--source',APP,*update_args])
            check('window-repeated-update-preserves-all-projects',rc==0 and tree(root,('.migrate','.mercury-home.lock'))==state_before_update,out)
        check('artifacts-same-inode-retained',tree(moved/'artifacts')==artifact_before and (moved/'artifacts').stat().st_ino==art_inode)
        if retention: retention_check('migrated')
        payload=moved/'artifacts/large/binary'; original=payload.read_bytes(); payload.write_bytes(b'broken')
        check('artifact-loss-mutation-detected',tree(moved/'artifacts')!=artifact_before)
        if retention:
            p=subprocess.run([sys.executable,retention,'migrated',str(evidence)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
            check('runbook-mutation-detected',p.returncode!=0)
        payload.write_bytes(original)
        assert (root/'artifacts').is_dir() and not list((root/'artifacts').iterdir())
        backups=list(h.glob('old-collab.migrated-*')); assert len(backups)==1 and tree(backups[0])==legacy_before
        assert not (root/'projects/alpha/bin').exists() and (root/'projects/alpha/sessions/old-project-archive/manifest.md').exists()
        assert (moved/'sessions/old-project-archive/manifest.md').exists() and (moved/'state/conversations.tsv').read_bytes()==(backups[0]/'state/conversations.tsv').read_bytes().replace(str(c).encode(),str(root).encode())
        rc,out,_=run('v2-launch',[command,'--select','1','--dry-run']); assert rc==0 and f'collab={moved}' in out,out
        rc,out,_=run('whoami',[command,'whoami'],{'MERCURY_AGENT':'jaiharness','MERCURY_COLLAB':str(moved),'MERCURY_PROJECT_ID':'mercury','MERCURY_REPO':str(root)}); assert rc==0 and str(moved/'project.md') in out,out
        rc,out,rollback_s=run('rollback',[command,'migrate','layout','--rollback']); assert rc==0,out
        restored=tree(h,root_ex)
        if restored!=before:
            (OUT/f'{label}.rollback-diff.json').write_text(json.dumps({k:[before.get(k),restored.get(k)] for k in set(before)|set(restored) if before.get(k)!=restored.get(k)},indent=2))
        check('rollback-byte-mode-link-path-exact',restored==before,'rollback differs')
        if retention: retention_check('restored')
        if installed:
            rc,out,_=run('window-version-rollback',[installed/'bin/mercury','update','--rollback','--to',previous,*update_args])
            check('window-rollback-old-version-after-layout',rc==0 and (prefix/'current').resolve()==previous and not (prefix/'pending').exists(),out)
            check('window-both-rollback-legs-retain-home',tree(h,root_ex)==before)

        row={'shell':label,'dry_run_zero_write':True,'dry_run_reports_sizes':has_size,'root_app_and_unknowns_retained':True,'root_artifacts_moved_same_inode_no_duplicate':True,'legacy_original_byte_exact':True,'self_launch_and_whoami':True,'rollback_byte_exact_excluding_journal_lock':True,'plan_seconds':plan_s,'confirm_seconds':confirm_s,'rollback_seconds':rollback_s,'available_bytes_fixture_filesystem':available,'synthetic_artifact_payload_bytes':1048576}
        rows.append(row);print(json.dumps(row),flush=True)
(OUT/'results.json').write_text(json.dumps(rows,indent=2)+'\n')

print(f'{passes} passed, {failures} failed')
sys.exit(bool(failures))
