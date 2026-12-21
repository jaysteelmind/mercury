# 2026-09-21 — protocol_version: 1
"""Durable competition transitions through the real bound launcher; disposable HOME."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

src = Path(sys.argv[1]).resolve()
passed = 0
def check(name, ok, detail=''):
    global passed
    assert ok, name + ': ' + str(detail)[-2500:]
    passed += 1
    print('PASS ' + name, flush=True)

with tempfile.TemporaryDirectory(prefix='mercury-team-') as tmp:
    h = Path(tmp)
    env = dict(HOME=tmp, PATH='/usr/bin:/bin', SHELL='/bin/bash',
               MERCURY_DISABLE_LOCAL_PROFILE='1', MERCURY_TELEMETRY_DISABLE='1',
               MERCURY_CLAUDE_BIN='/bin/true', MERCURY_CODEX_BIN='/bin/true')
    def run(*args, agent='codex', data=None, extra=None):
        return subprocess.run(['bash', str(src/'bin/mercury'), *args], text=True,
            input=data, capture_output=True, env={**env, 'MERCURY_AGENT':agent, **(extra or {})}, cwd=h, timeout=30)
    p = run('init', str(h/'.mercury'))
    check('initialize disposable home', p.returncode == 0, p.stderr)
    repo = h/'repo'; repo.mkdir()
    p = run('add-project', 'Contest', str(repo), agent='')
    check('create project', p.returncode == 0, p.stderr)
    c = next(x for x in (h/'.mercury/projects').iterdir() if x.name != 'mercury' and (x/'project.md').exists())
    env.update(MERCURY_HOME=str(h/'.mercury'), MERCURY_COLLAB=str(c), MERCURY_PROJECT_ID=c.name)
    # 2026-12-09 — protocol_version: 1: agents act within a running launch's workflow authority (agentchange S2c).
    env.update(MERCURY_LAUNCH_ID='l-team')
    (c/'state').mkdir(exist_ok=True)
    (c/'state/workflow.json').write_text(json.dumps({'protocol_version':1,'project_id':c.name,'revision':0,'launch':'l-team',
        'ready':{},'receipts':{},'asked':0,'continued':0,'standing_lead':'unassigned','task':None}))
    p=run('team','status')
    check('legacy project keeps prior roles without guessing',p.returncode==0 and json.loads(p.stdout)['phase']=='unassigned' and not (c/'state/team.json').exists(),p.stderr)
    req = dict(project_name='Contest', repo_dir=str(repo), first_job='Find and solve the first real defect.',
               investigation_dir='read ./notes', reference_url='', special_instructions='Preserve data.',
               lead='competition', reviewer='unassigned')
    (c/'state').mkdir(exist_ok=True)
    (c/'state/registration.json').write_text(json.dumps(req))
    p = subprocess.run(['perl', str(src/'bin/mercury-register-form'), 'validate'],
                       input=json.dumps(req), capture_output=True, text=True, env=env)
    check('competition accepted without assigned roles', p.returncode == 0 and json.loads(p.stdout)==req, p.stderr)
    original = (c/'project.md').read_bytes()
    def team(*args, **kw): return run('team', *args, **kw)
    def status():
        p = team('status'); check('status succeeds', p.returncode == 0, p.stderr)
        return json.loads(p.stdout)
    s = status()
    check('initial competition unassigned and read-only', s['phase']=='submissions' and s['lead']=='unassigned' and s['revision']==0 and not (c/'state/team.json').exists())
    p = team('guide')
    check('guide names rubric and first real task', p.returncode==0 and req['first_job'] in p.stdout and 'completeness' in p.stdout and 'Operator' in p.stdout, p.stderr)
    paper = h/'paper.md'; paper.write_text('SECRET CODEX SOLUTION: concrete patch and failure-seeking tests.')
    p = team('submit', str(paper))
    check('first blind submission accepted', p.returncode==0, p.stderr)
    check('status hides blind content', 'SECRET' not in team('status').stdout)
    p = team('reveal')
    check('early reveal blocked', p.returncode!=0 and 'SECRET' not in p.stdout)
    before = (c/'state/team.json').read_bytes()
    check('submission cannot be revised', team('submit', str(paper)).returncode!=0 and (c/'state/team.json').read_bytes()==before)
    criteria = ['understanding','correctness','completeness','verification','maintainability']
    def ballot(winner):
        return {a:{k:dict(score=(5 if a==winner else 3), evidence=f'{a} {k}: specific observed evidence.') for k in criteria} for a in ['codex','claude-code']}
    score = h/'score.json'; score.write_text(json.dumps(ballot('codex')))
    check('score before both submissions refused', team('score',str(score)).returncode!=0)
    paper.write_text('SECRET CLAUDE SOLUTION: independent complete proposal.')
    check('other agent commits independently', team('submit',str(paper),agent='claude-code').returncode==0)
    p = team('reveal')
    check('both submissions released together', 'SECRET CODEX' in p.stdout and 'SECRET CLAUDE' in p.stdout and p.returncode==0)
    bad = ballot('codex'); bad['codex']['correctness']['score']=6
    score.write_text(json.dumps(bad))
    check('rubric out of range rejected', team('score',str(score)).returncode!=0)
    bad = ballot('codex'); bad['codex']['correctness']['evidence']=''
    score.write_text(json.dumps(bad))
    check('scores need evidence', team('score',str(score)).returncode!=0)
    score.write_text(json.dumps(ballot('codex')))
    check('first independent score accepted', team('score',str(score)).returncode==0)
    check('early ballot hidden from counterpart', 'specific observed evidence' not in team('reveal',agent='claude-code').stdout)
    check('same agent cannot replace score', team('score',str(score)).returncode!=0)
    check('second agreeing score forms team', team('score',str(score),agent='claude-code').returncode==0)
    s = status()
    check('consensus sets correct permanent roles', s['phase']=='formed' and s['lead']=='codex' and s['reviewer']=='claude-code')
    check('state private and record context untouched', (c/'state/team.json').stat().st_mode & 0o777 == 0o600 and (c/'project.md').read_bytes()==original)
    check('completed competition never reopens', team('submit',str(paper)).returncode!=0)
    check('stale role change refuses', team('set','claude-code','--expect-revision','0','--operator-request','Swap roles').returncode!=0)
    p = team('set','claude-code','--expect-revision',str(s['revision']),'--operator-request','Please swap lead and reviewer.')
    check('Operator verbal reassignment persists', p.returncode==0 and status()['lead']=='claude-code', p.stderr)
    stored=json.loads((c/'state/team.json').read_text())
    check('reassignment retains both submissions and scores', len(stored['submissions'])==2 and len(stored['scores'])==2 and 'Please swap' in stored['history'][-1]['reason'])
    check('foreign project binding refused', team('status',extra={'MERCURY_PROJECT_ID':'foreign'}).returncode!=0)
    saved=(c/'state/team.json').read_bytes()
    corrupt=json.loads(saved); corrupt['scores']['codex']['totals']['codex']=100
    (c/'state/team.json').write_text(json.dumps(corrupt))
    check('corrupt scores refuse rather than restart',team('status').returncode!=0)
    (c/'state/team.json').write_bytes(saved)

    # 2026-09-23 — protocol_version: 1: operational mode preserves permanent roles.
    check('legacy teams default to dual mode',status().get('work_mode')=='dual' and status().get('active_agent')=='unassigned')
    def mode(value):
        return team('mode',value,'--expect-revision',str(status()['revision']),'--operator-request','Use this assignment for a quick task.')
    p=mode('single');s=status()
    check('single mode defaults to the recorded lead',p.returncode==0 and s['work_mode']=='single' and s['active_agent']=='claude-code',p.stderr)
    check('single mode retains lead and reviewer',s['lead']=='claude-code' and s['reviewer']=='codex')
    before=(c/'state/team.json').read_bytes()
    check('stale mode change refuses without writes',team('mode','codex','--expect-revision','0','--operator-request','switch').returncode!=0 and (c/'state/team.json').read_bytes()==before)
    check('mode requires actual Operator text',team('mode','dual','--expect-revision',str(s['revision']),'--operator-request',' ').returncode!=0)
    p=mode('codex');s=status();check('reviewer can work alone without changing saved roles',p.returncode==0 and s['active_agent']=='codex' and s['lead']=='claude-code')
    p=mode('dual');s=status();check('dual mode restores the saved role pair',p.returncode==0 and s['work_mode']=='dual' and s['active_agent']=='unassigned' and s['reviewer']=='codex')
    data=json.loads((c/'state/team.json').read_text());check('mode audit records selected agent and preserves competition',data['history'][-2]['active_agent']=='codex' and len(data['submissions'])==2 and len(data['scores'])==2)
    saved=(c/'state/team.json').read_bytes()
    for values in [dict(work_mode='single',active_agent='invalid'),dict(work_mode='dual',active_agent='codex'),dict(work_mode='invalid'),dict(work_mode=None),dict(work_mode='single',active_agent='codex',mode_revision=0)]:
        data=json.loads(saved);data.update(values);(c/'state/team.json').write_text(json.dumps(data));check('invalid operational mode fails closed '+str(values),team('status').returncode!=0)
    (c/'state/team.json').write_bytes(saved)
    team('set','unassigned','--expect-revision',str(status()['revision']),'--operator-request','Clear roles.')
    p=mode('single');s=status();check('unassigned single default is Claude without assigning roles',p.returncode==0 and s['active_agent']=='claude-code' and s['phase']=='unassigned')
    mode('dual')

    # Separate projects cover disagreement, ties and overriding an unfinished competition.
    for kind in ['disagree','tie','override','race']:
        env.pop('MERCURY_COLLAB'); env.pop('MERCURY_PROJECT_ID')
        r=h/kind; r.mkdir(); p=run('add-project',kind,str(r),agent='')
        check('create '+kind,p.returncode==0,p.stderr)
        c=h/'.mercury/projects'/kind
        env.update(MERCURY_COLLAB=str(c),MERCURY_PROJECT_ID=kind)
        (c/'state').mkdir(exist_ok=True)
        (c/'state/workflow.json').write_text(json.dumps({'protocol_version':1,'project_id':kind,'revision':0,'launch':'l-team',
            'ready':{},'receipts':{},'asked':0,'continued':0,'standing_lead':'unassigned','task':None}))
        (c/'state').mkdir(exist_ok=True)
        (c/'state/registration.json').write_text(json.dumps({**req,'project_name':kind,'repo_dir':str(r)}))
        check('competition cannot silently switch to solo',team('mode','single','--expect-revision','0','--operator-request','Solo').returncode!=0)
        if kind=='race':
            def concurrent(command,file):
                processes=[subprocess.Popen(['bash',str(src/'bin/mercury'),'team',command,str(file)],
                    env={**env,'MERCURY_AGENT':a},cwd=h,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for a in ['codex','claude-code']]
                for proc in processes:
                    out,err=proc.communicate(timeout=30)
                    check('concurrent '+command+' succeeds',proc.returncode==0,err)
            concurrent('submit',paper)
            score.write_text(json.dumps(ballot('claude-code')))
            concurrent('score',score)
            check('concurrent commits retain both agents and correct result',status()['lead']=='claude-code' and status()['revision']==4)
            continue
        if kind!='override':
            for a in ['codex','claude-code']:
                check(kind+' submit '+a,team('submit',str(paper),agent=a).returncode==0)
                b=ballot('codex' if a=='codex' else 'claude-code')
                if kind=='tie': b['claude-code']=b['codex']
                (h/(a+'.json')).write_text(json.dumps(b))
            for a in ['codex','claude-code']:
                check(kind+' score '+a,team('score',str(h/(a+'.json')),agent=a).returncode==0)
            s=status(); check(kind+' requires Operator',s['phase']=='awaiting-operator' and s['lead']=='unassigned')
            check('unexplained decision refuses',team('decide','codex').returncode!=0)
            p=team('decide','codex','--expect-revision',str(s['revision']),'--operator-request','I choose Codex after reading both evaluations.')
        else:
            p=team('set','claude-code','--expect-revision','0','--operator-request','Skip the contest; Claude leads.')
        check(kind+' Operator decision accepted',p.returncode==0 and status()['phase']=='formed',p.stderr)
    # A linked state destination must never be followed or clobbered.
    target=h/'sentinel'; target.write_text('unchanged')
    (c/'state/team.json').unlink(); (c/'state/team.json').symlink_to(target)
    check('symlink state refused',team('status').returncode!=0 and target.read_text()=='unchanged')
print(f'{passed} passed, 0 failed')
