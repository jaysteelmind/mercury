"""Public agent list/status: isolated project, inert executable sentinels, no launch."""
import hashlib,json,os,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve();passed=failed=0

def check(label,ok,detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+label,flush=True)
    else:failed+=1;print('FAIL '+label+' -- '+str(detail)[-600:],flush=True)

with tempfile.TemporaryDirectory(prefix='mercury-agent-surfaces-') as td:
    home=Path(td);repo=home/'repo';repo.mkdir()
    env=dict(PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,USER='fixture',LANG='C.UTF-8',SHELL='/bin/bash',
        MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_TELEMETRY_DISABLE='1',MERCURY_FORENSICS='0',
        MERCURY_CLAUDE_BIN='/bin/true',MERCURY_CODEX_BIN='/bin/true')
    def run(*a,extra=None):return subprocess.run(a,env={**env,**(extra or {})},capture_output=True,text=True,timeout=45)
    assert run('bash',str(ROOT/'bin/mercury'),'init',str(home/'.mercury')).returncode==0
    assert run('bash',str(ROOT/'bin/mercury'),'add-project','Fixture',str(repo)).returncode==0
    c=home/'.mercury/projects/fixture'
    env.update(MERCURY_HOME=str(home/'.mercury'),MERCURY_COLLAB=str(c),MERCURY_PROJECT_ID='fixture')
    sentinel=home/'never-execute';sentinel.write_text('#!/bin/sh\necho invoked >> "$HOME/provider-was-run"\nexit 77\n');sentinel.chmod(0o755)
    env.update(MERCURY_SYMI_BIN=str(sentinel),MERCURY_CLAUDE_BIN=str(sentinel),MERCURY_CODEX_BIN=str(sentinel),MERCURY_ANTIGRAVITY_BIN=str(sentinel))
    def cmd(*a,extra=None):return run('bash',str(ROOT/'bin/mercury-agent'),*a,extra=extra)
    def files():return {str(p.relative_to(c)):(p.read_bytes(),p.stat().st_mode&0o777) for p in c.rglob('*') if p.is_file() and not p.is_symlink()}
    def value(p):
        try:return json.loads(p.stdout)
        except ValueError:return None
    before=files();p=cmd('status','--json')
    check('S1-empty-status',p.returncode==0 and value(p)==dict(project_id='fixture',status='none',change=None),p.stdout+p.stderr)
    check('S2-status-observation-allocates-nothing',files()==before)
    p=cmd('list','--json');rows=value(p)
    check('S3-list-stable-kind-order',p.returncode==0 and isinstance(rows,list) and [r['kind'] for r in rows]==['antigravity','claude','codex','symi'],p.stdout+p.stderr)
    rows=rows if isinstance(rows,list) else []
    by={r['kind']:r for r in rows}
    check('S4-list-identifies-active-seats',by.get('claude',{}).get('active_seat')=='left' and by.get('codex',{}).get('active_seat')=='right' and by.get('antigravity',{}).get('active_seat') is None,rows)
    check('S5-list-shows-presence-without-execution',len(rows)==4 and all(r.get('executable_present') is True for r in rows) and not (home/'provider-was-run').exists(),rows)
    native=home/'.local/share/symi/native/bin/symi'
    native.parent.mkdir(parents=True)
    native.symlink_to(sentinel)
    del env['MERCURY_SYMI_BIN']
    row=next(r for r in value(cmd('list','--json')) if r['kind']=='symi')
    check('native Symi detected without running it',row['executable']==str(sentinel) and row['support_reason']=='configuration-check-required' and not (home/'provider-was-run').exists(),row)
    env['MERCURY_SYMI_BIN']=str(sentinel)
    check('S6-antigravity-conditional',by.get('antigravity',{}).get('support_reason')=='configuration-check-required',rows)
    check('S7-list-observation-allocates-nothing',files()==before)
    p=cmd('list');check('S8-readable-text-list',p.returncode==0 and 'antigravity' in p.stdout and 'configuration-check-required' in p.stdout,p.stdout+p.stderr)
    p=cmd('list','--json',extra={'MERCURY_ANTIGRAVITY_BIN':str(home/'missing')});v=value(p)
    check('S9-missing-executable-reported',p.returncode==0 and isinstance(v,list) and v[0]['executable_present'] is False,p.stdout+p.stderr)
    p=run('bash',str(ROOT/'bin/mercury'),'agent','list','--json')
    check('S10-public-dispatch',p.returncode==0 and value(p)==rows,p.stdout+p.stderr)
    for args in [('status','extra'),('list','--json','--json'),('list','--force'),('change','right','antigravity')]:
        before=files();p=cmd(*args)
        check('S11-refuses-unsupported-grammar-'+'-'.join(args),p.returncode!=0 and files()==before,p.stdout+p.stderr)
    state=c/'state';state.mkdir(exist_ok=True);tp=state/'team.json';tp.write_text('{}')
    before=files();p=cmd('list','--json')
    check('S12-invalid-roster-refused-preserved',p.returncode!=0 and files()==before,p.stdout+p.stderr);tp.unlink()
    provisional=state/'roster.provisional.json';provisional.write_text('{}');before=files();p=cmd('list','--json')
    check('S13-pending-bootstrap-never-recovered',p.returncode!=0 and files()==before,p.stdout+p.stderr);provisional.unlink()
    jp=state/'agent-change.json';jp.write_text('{}');before=files();p=cmd('status','--json')
    check('S14-invalid-journal-reported-preserved',p.returncode!=0 and files()==before,p.stdout+p.stderr);jp.unlink()
    target=home/'linked-journal';target.write_text('{}');jp.symlink_to(target);before=target.read_bytes();p=cmd('status','--json')
    check('S15-linked-journal-refused-preserved',p.returncode!=0 and jp.is_symlink() and target.read_bytes()==before,p.stdout+p.stderr);jp.unlink()
    (state/'team.lock').touch(mode=0o600)
    a=ROOT.stat();b=c.stat()
    q=dict(schema=1,revision=1,change_id='change-one',project_id='fixture',
        collaboration=dict(path=str(c),device=b.st_dev,inode=b.st_ino),source_app=dict(path=str(ROOT),device=a.st_dev,inode=a.st_ino),
        launch_id='l-fixture',seat='right',original_tuple=dict(participant='codex',kind='codex',incarnation=1),
        staying_tuple=dict(participant='claude-code',kind='claude',incarnation=1),target=dict(participant='antigravity',kind='antigravity'),
        operator_request='Fixture replacement',authority=dict(roster_revision=1,team_revision=2,assignment_revision=2,mode_revision=0,
        work_mode='dual',active_agent='unassigned',lead='codex',reviewer='claude-code',workflow_revision=4),
        admission={k:hashlib.sha256(b'fixture').hexdigest() for k in ('team','workflow','handoff','claims','plan','lifecycle','runtime')},
        phase='requested',attempts=[],current_attempt=None,conflict=None)
    origin=state/'agent-changes/change-one/origin.json';origin.parent.mkdir(parents=True);origin.write_text(json.dumps(q));jp.write_text(json.dumps(q))
    before=files();p=cmd('status','--json')
    check('S16-current-journal-observed',p.returncode==0 and value(p)==dict(project_id='fixture',status='open',change=q),p.stdout+p.stderr)
    check('S17-open-status-never-repairs-or-advances',files()==before)
    p=cmd('status');check('S18-readable-current-status',p.returncode==0 and 'change-one' in p.stdout and 'requested' in p.stdout,p.stdout+p.stderr)
    check('S19-provider-never-executed',not (home/'provider-was-run').exists())
    # Shared validator dependencies must survive ordinary home scaffolding now,
    # even while full agent-change package/CLI integration is still pending.
    copied=home/'.mercury'
    p=run('bash',str(copied/'bin/mercury-workflow'),'status',extra={'MERCURY_LAUNCH_ID':'l-fixture'})
    check('S20-scaffolded-workflow-retains-model-dependencies',p.returncode==0 and isinstance(value(p),dict),p.stdout+p.stderr)
    lifecycle=dict(project_id='fixture',schema=2,request_id='retained',phase='complete',
        seats=dict(left=dict(participant='claude-code',pane='%1'),right=dict(participant='codex',pane='%2')))
    live=state/'live';live.mkdir(exist_ok=True);(live/'shutdown.json').write_text(json.dumps(lifecycle))
    p=run('perl',str(copied/'bin/mercury-shutdown'),'status',str(c),'fixture','retained')
    check('S21-scaffolded-lifecycle-retains-model-dependency',p.returncode==0 and value(p)==lifecycle,p.stdout+p.stderr)

print(f'agent-change surfaces: {passed} passed, {failed} failed',flush=True)
sys.exit(bool(failed))
