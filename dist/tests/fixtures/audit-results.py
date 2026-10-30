# 2026-10-06 — protocol_version: 1; synthetic native runs and review documents only.
import gzip, hashlib, json, os, shutil, sqlite3, subprocess, sys, tempfile
from pathlib import Path

S=Path(sys.argv[1]).resolve(); T=Path(tempfile.mkdtemp(prefix='mercury-audit-results-'))
H=T/'home'; H.mkdir(); C=H/'.mercury/projects/demo'; (C/'state/live').mkdir(parents=True)
R=T/'repo'; R.mkdir(); CFG=T/'jaiharness'; CC=T/'claude'; STORE=T/'store'
(C/'project.md').write_text(f'project_id: demo\nrepo_dir: {R}\n')
E=dict(HOME=str(H),PATH=os.environ['PATH'],LANG='C.UTF-8',PYTHONDONTWRITEBYTECODE='1',JAIHARNESS_HOME=str(CFG),CLAUDE_CONFIG_DIR=str(CC),MERCURY_AUDIT_STORE=str(STORE),MERCURY_FORENSICS='0',MERCURY_TELEMETRY_DISABLE='1')
A=S/'bin/mercury-audit'; passed=0
def run(*args,ok=True,extra=None):
 p=subprocess.run(list(map(str,args)),env=dict(E,**(extra or {})),capture_output=True,text=True,timeout=120)
 if ok: assert p.returncode==0,(args,p.returncode,p.stdout,p.stderr,T)
 return p
def audit(*args,**kw):return run(A,*args,**kw)
def check(name,value,detail=None):
 global passed
 if not value:raise AssertionError(f'{name}: {detail}; fixture={T}')
 passed+=1;print('PASS '+name,flush=True)
def rows(command='checks',*args):return [json.loads(l) for l in audit(command,'--json',*args).stdout.splitlines()]
def one(cid):return next(x for x in rows() if x.get('native_call_id')==cid)
def collect():audit('collect','--project',C,'--seconds','300')
def records(path,items):
 path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('a') as f:
  for r in items:f.write(json.dumps(r,ensure_ascii=False)+'\n')
def cx(kind,payload):return dict(type=kind,payload=payload,timestamp='2026-10-06T12:00:00.000Z')
def msg(role,text):return cx('response_item',dict(type='message',role=role,content=[dict(type='input_text' if role!='assistant' else 'output_text',text=text)]))
def call(cid,cmd,tool='exec_command',args=None):return cx('response_item',dict(type='function_call',name=tool,call_id=cid,arguments=json.dumps(args or dict(cmd=cmd))))
def result(cid,out,code=0,**kw):return cx('response_item',dict(type='function_call_output',call_id=cid,output=dict(output=out,exit_code=code,**kw)))
def head(sid):return [cx('session_meta',dict(id=sid,cwd=str(R))),msg('developer',f'MERCURY identity: project_id=demo mode=self collab={C} app=/app session=m launch_id=l record={C}/project.md launch_name=Demo launch_repo={R} - binding')]
w=C/'state/inbox/jaiharness/task.md';w.parent.mkdir(parents=True);w.write_text('# Mercury wake inbox\nprotocol_version: 1\ngenerated_by: mercury-live\ntarget_agent: jaiharness\nexpected_handoff_fingerprint: check-task|jaiharness|jaiharness|ready|t|1:1\n\n## Instruction\nRun checks.\n')
P=CFG/'sessions/2026/10/06/rollout-checks.jsonl';suite='bash tests/mercury-workspace.test.sh'
good='PASS alpha\nPASS beta\n\n2 passed, 0 failed\n'; bad='PASS alpha\nFAIL beta\n\n1 passed, 1 failed\n'
records(P,head('native-checks')+[msg('user',f'Mercury wake: read {w} and follow it only if still applicable.'),call('pass',suite),result('pass',good)])
collect();q=audit('checks','--json',ok=False)
check('complete matching Mercury check output is searchable',q.returncode==0,q.stderr)
# Exercise an ordinary installed invocation without the harness's bytecode opt-out.
# Release smoke tests must not add interpreter caches to the exported product tree.
probe=T/'reader-code';shutil.copytree(S/'packaging/audit',probe,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
probe_env={k:v for k,v in E.items() if k!='PYTHONDONTWRITEBYTECODE'}
probe_run=subprocess.run(['python3',str(probe/'index.py'),'--store',str(STORE),'checks','--json'],env=probe_env,capture_output=True,text=True,timeout=120)
check('read commands do not write interpreter caches into installed code',probe_run.returncode==0 and not list(probe.rglob('__pycache__')),probe_run.stderr)
x=one('pass');check('a supported completed check is verified from output and exit',x['status']=='verified' and x['outcome']=='passed',x)
check('runner counts are separate searchable data',x['counts']==dict(passed=2,failed=0,skipped=0) and x['counts_basis']=='runner-reported',x)
check('check retains originating task and confidence',x['task']['task_id']=='check-task' and x['task']['confidence']=='inferred',x)
check('native mirrors and derived events count one run',len(rows())==1)

records(P,[call('attempt',suite),call('fail',suite),result('fail',bad,1),call('contradiction',suite),result('contradiction',good,2),
 call('missing-summary',suite),result('missing-summary','PASS alpha\n'),call('missing-exit',suite),result('missing-exit',good,None),
 call('counts-conflict',suite),result('counts-conflict','FAIL alpha\n2 passed, 0 failed\n'),
 call('truncated',suite),result('truncated',good,0,original_token_count=10000,output_tokens=100),
 call('echo','printf "2 passed, 0 failed\\n"'),result('echo','2 passed, 0 failed\n'),
 call('read-log','cat tests/mercury-workspace.test.sh'),result('read-log',good),
 call('compound',suite+'; true'),result('compound',good),
 call('pytest','pytest tests/'),result('pytest','================ 3 passed, 1 skipped in 0.04s ================\n'),
 msg('assistant','Tests: 99 passed, 0 failed\nThe build passed.\n'),
 msg('assistant','```\nTests: 888 passed, 0 failed\n```\n> Tests: 777 passed, 0 failed\n')]);collect()
check('attempt without a result is never called successful',one('attempt')['status']=='attempted' and one('attempt')['outcome']=='unknown')
check('failure counts and nonzero exit agree on failed outcome',one('fail')['status']=='verified' and one('fail')['outcome']=='failed')
check('a success footer cannot override a nonzero exit',one('contradiction')['status']=='conflicting')
check('missing summary leaves counts and outcome unknown',one('missing-summary')['counts'] is None and one('missing-summary')['status']=='observed' and one('missing-summary')['outcome']=='unknown')
check('a footer without an exit cannot be verified',one('missing-exit')['status']=='observed')
check('missing exit leaves the actual outcome unknown',one('missing-exit')['outcome']=='unknown')
check('contradictory assertion lines invalidate summary counts',one('counts-conflict')['status']=='conflicting')
check('known truncation never verifies a run',one('truncated')['status']=='observed')
for cid in ('echo','read-log','compound'):
 check(cid+' output cannot prove execution of a check',one(cid)['status']=='observed')
check('generic runner patterns remain labeled pattern recognition',one('pytest')['recognition']=='pattern' and one('pytest')['status']=='observed')
claims=rows('checks','--status','claimed');check('agent reported counts stay claims',any(x['counts'] and x['counts']['passed']==99 for x in claims))
check('quoted check examples are not agent success claims',not any(x['counts'] and x['counts']['passed'] in (777,888) for x in claims))
check('status and count filters can search failures',{x['native_call_id'] for x in rows('checks','--status','verified','--failed-at-least','1')}=={'fail'})
check('task filter follows derived associations',any(x.get('native_call_id')=='pass' for x in rows('checks','--task','check-task')))

# Later results and bounded polling use actual execution identity, not the current task.
records(P,[call('late',suite),call('async',suite),result('async','PASS alpha\n',None,session_id=77),call('other',suite),result('other',bad,1)]);collect()
check('a running execution remains incomplete',one('async')['outcome']=='incomplete')
records(P,[msg('user','a new unbound task'),call('poll','',tool='write_stdin',args=dict(session_id=77,chars='')),result('poll','PASS beta\n2 passed, 0 failed\n'),result('late',good)])
collect();check('late completion retains original task evidence',one('late')['status']=='verified' and one('late')['task']['task_id']=='check-task')
check('polling completes one original execution with combined output',one('async')['status']=='verified' and one('async')['counts']['passed']==2)
check('polling and native mirrors do not multiply check rows',not any(x.get('native_call_id')=='poll' for x in rows()))
records(P,[call('edited',suite),result('edited','PASS alpha\n',None,session_id=78),call('edit-poll','',tool='write_stdin',args=dict(session_id=78,chars='echo changed\n')),result('edit-poll','PASS beta\n2 passed, 0 failed\n')]);collect()
check('input injected into a running shell prevents verified completion',one('edited')['status']!='verified')
other=CFG/'sessions/2026/10/06/rollout-other.jsonl';records(other,head('native-checks')+[call('foreign-poll','',tool='write_stdin',args=dict(session_id=77,chars='')),result('foreign-poll',bad,1)]);collect()
check('other native sources cannot poll another check',one('async')['status']=='verified' and one('async')['outcome']=='passed')
records(P,[call('reused',suite),call('reused','bash tests/mercury-import.test.sh'),result('reused',good)]);collect()
check('reused call ids do not select a convenient command',all(x['status']!='verified' for x in rows() if x.get('native_call_id')=='reused'))

build='SMOKE_START step=a log=/tmp/a\nSMOKE_DONE step=a status=0 elapsed_seconds=1\nSMOKE_START step=b log=/tmp/b\nSMOKE_DONE step=b status=0 elapsed_seconds=2\nBUILD PASS\n'
records(P,[call('build','bin/mercury-package build --source /source --output /out'),result('build',build),
 call('build-bad','bin/mercury-package build'),result('build-bad',build.replace('step=b status=0','step=b status=1')),
 call('build-partial','bin/mercury-package build'),result('build-partial','SMOKE_START step=a log=/tmp/a\nBUILD PASS\n'),
 call('doctor','bin/mercury-doctor --profile generic'),result('doctor','PASS foo fine\nWARN bar wait\nSUMMARY doctor pass=1 warn=1 fail=0 collab=/demo\n'),
 call('verify','bin/mercury-verify'),result('verify','ok: first\nok: next\nMercury generic verification passed (profile=generic).\n'),
 call('multiple',suite),result('multiple','1 passed, 0 failed\n2 passed, 0 failed\n'),
 call('mutations','python3 run-mutants.py'),result('mutations','{"name":"guard-a","rc":1,"caught":true}\n{"name":"guard-b","rc":0,"caught":false}\n',1)]);collect()
check('build counts refer to unique completed gates',one('build')['status']=='verified' and one('build')['counts']==dict(passed=2,failed=0,skipped=0))
check('a failed build gate cannot hide behind BUILD PASS',one('build-bad')['status']=='conflicting')
check('an unfinished build gate is incomplete evidence',one('build-partial')['status']!='verified')
check('doctor warnings remain separate from failures',one('doctor')['status']=='verified' and one('doctor')['outcome']=='warnings' and one('doctor')['counts']['warnings']==1)
check('verification output and exit support a verified check',one('verify')['status']=='verified' and one('verify')['outcome']=='passed')
check('multiple nested summaries are retained without invented totals',one('multiple')['counts'] is None and len(one('multiple')['summaries'])==2)
check('mutation reports retain caught and escaped separately as observations',one('mutations')['status']=='observed' and one('mutations')['counts']['caught']==1 and one('mutations')['counts']['escaped']==1)
records(P,[call('audit-verify','bin/mercury audit verify'),result('audit-verify',"verified 40 events in 2 segments (self-consistency against the store's own records)\n"),
 call('memory-verify','bin/mercury memory verify'),result('memory-verify','ok: memory facts=12\nok: generated active memory valid\n'),
 call('collision-a',suite),result('collision-a','PASS alpha\n',None,session_id=90),call('collision-b',suite),result('collision-b','PASS alpha\n',None,session_id=90),call('collision-poll','',tool='write_stdin',args=dict(session_id=90,chars='')),result('collision-poll',good),
 call('blob',suite),result('blob','large diagnostic '+('x'*50000)+'\n'+good),result('pass',good),
 call('wrapped','',tool='functions.exec',args=dict(code='opaque wrapper')),
 cx('response_item',dict(type='function_call_output',call_id='wrapped',output=dict(content=[dict(type='text',text=json.dumps(dict(exit_code=0,output=good)))])))]);collect()
check('store verification reports retain event and segment counts',one('audit-verify')['status']=='verified' and one('audit-verify')['counts']==dict(events=40,segments=2))
check('memory verification keeps fact counts distinct from assertions',one('memory-verify')['status']=='verified' and one('memory-verify')['counts']==dict(facts=12))
check('concurrent reuse of a process session cannot verify either command',one('collision-a')['status']=='conflicting' and one('collision-b')['status']=='conflicting')
check('whole blob output participates in recognition',one('blob')['status']=='verified' and one('blob')['counts']['passed']==2)
check('a duplicate native result does not add a second run or conflicting exit',one('pass')['status']=='verified' and len([x for x in rows() if x.get('native_call_id')=='pass'])==1)
check('opaque tool wrappers expose reported counts without invented execution proof',one('wrapped')['status']=='observed' and one('wrapped')['counts']['passed']==2 and one('wrapped')['exit_code'] is None)
records(P,[call('nested-failure',suite),result('nested-failure','1 passed, 1 failed\n2 passed, 0 failed\n'),call('oversized-count',suite),result('oversized-count',('9'*5000)+' passed, 0 failed\n')]);collect()
check('unsupported numeric counts cannot poison the reader',one('oversized-count')['status']=='observed' and one('oversized-count')['counts'] is None)
check('nested reported failures remain searchable without adding totals',any(x.get('native_call_id')=='nested-failure' for x in rows('checks','--failed-at-least','1')) and one('nested-failure')['counts'] is None)

# Claude output needs its original native call too; derived command/output is not a second run.
sid='11111111-1111-1111-1111-111111111111';cp=CC/'projects'/str(R).replace('/','-')/(sid+'.jsonl')
records(cp,[dict(type='assistant',uuid='ccall',sessionId=sid,cwd=str(R),message=dict(content=[dict(type='tool_use',id='claude-check',name='Bash',input=dict(command=suite))])),dict(type='user',uuid='cres',sessionId=sid,cwd=str(R),message=dict(content=[dict(type='tool_result',tool_use_id='claude-check',content=good)]),toolUseResult=dict(stdout=good,stderr='',exitCode=0))]);collect()
check('Claude native checks are recognized once with the actual exit',one('claude-check')['status']=='verified' and len([x for x in rows() if x.get('native_call_id')=='claude-check'])==1)
records(cp,[dict(type='assistant',uuid='same-record',sessionId=sid,cwd=str(R),message=dict(content=[dict(type='tool_use',id='same-record',name='Bash',input=dict(command=suite)),dict(type='tool_result',tool_use_id='same-record',content=good)]),toolUseResult=dict(stdout=good,stderr='',exitCode=0))]);collect()
check('a call and result in the same native record cannot prove execution order',all(x['status']!='verified' for x in rows() if x.get('native_call_id')=='same-record'))

def review(file,body):
 f=C/'reviews/check-task'/file;f.parent.mkdir(parents=True,exist_ok=True);f.write_text(body)
def block(obj):return '```mercury-review\n'+json.dumps(obj)+'\n```\n'
r1=dict(schema='mercury-review-v1',review_id='review-A',author='claude-code',verdict='needs-revision',findings=[dict(id='F1',severity='P1',title='Lost results')])
review('claude-code.review.md','task_id: check-task\n\n'+block(r1))
r2=dict(schema='mercury-review-v1',review_id='reply-A',author='jaiharness',verdict='comment',dispositions=[dict(review_id='review-A',finding_id='F1',action='accepted',reason='Will repair')])
review('jaiharness.reply.md','task_id: check-task\n\n'+block(r2))
review('claude-code.legacy.md','<!-- claude-code — 2026-10-06 — protocol_version: 1 -->\n# Review\n\ntask_id: check-task · status: **needs-revision**\n\n### C1 — P2: old result loses its task\nEvidence.\n\n```\n### FAKE — P1: quoted example\n```\n')
review('jaiharness.legacy.md','task_id: check-task\n\n## F5 disposition: accepted and implemented\nAn assertion only.\n')
collect();rv=rows('reviews')
check('structured review verdict is recorded with its author',any(x['record']=='review' and x['review_id']=='review-A' and x['verdict']=='needs-revision' and x['author']=='claude-code' for x in rv))
f=next(x for x in rv if x['record']=='finding' and x['finding_id']=='F1');check('findings are searchable with severity and original evidence',f['severity']=='P1' and bool(f['evidence']))
d=next(x for x in rv if x['record']=='disposition' and x['finding_id']=='F1');check('disposition links to the specific finding without claiming a fix',d['relation']=='matched' and d['action']=='accepted' and d['verification']=='reported',d)
check('legacy finding headings are recognized conservatively',any(x['record']=='finding' and x['finding_id']=='C1' for x in rv))
check('quoted findings are ignored',not any(x.get('finding_id')=='FAKE' for x in rv))
check('legacy accepted and implemented stays a reported disposition',any(x.get('finding_id')=='F5' and x.get('verification')=='reported' and x.get('relation')=='unresolved' for x in rv))
check('finding filters include its dispositions',len(rows('reviews','--finding','F1'))==2)
check('review filters can search author and disposition',len(rows('reviews','--author','jaiharness','--disposition','accepted'))==2)
review('claude-code.quoted.md','task_id: check-task\n\n````markdown\n'+block(dict(r1,review_id='quoted-review'))+'````\n')
review('claude-code.unterminated.md','task_id: check-task\nstatus: accepted\n\n```mercury-review\n'+json.dumps(dict(r1,review_id='unfinished-review'))+'\n')
collect();rv=rows('reviews')
check('a structured review quoted inside an example is not a decision',not any(x.get('review_id')=='quoted-review' for x in rv))
check('an unfinished structured review cannot fall back to header approval',any(x['record']=='invalid-review' and x['event_id'] for x in rv) and not any(x.get('review_id','').endswith('claude-code.unterminated.md') and x.get('verdict')=='accepted' for x in rv))
review('claude-code.next.md','task_id: check-task\n\n'+block(dict(schema='mercury-review-v1',review_id='review-B',author='claude-code',verdict='accepted',supersedes=['review-A'])))
review('jaiharness.unknown.md','task_id: check-task\n\n'+block(dict(r2,review_id='reply-unknown',dispositions=[dict(review_id='missing-review',finding_id='F1',action='resolved',reason='claimed done')])))
review('jaiharness.malformed.md','task_id: check-task\n\n```mercury-review\n{"schema":"mercury-review-v1","review_id":"bad","verdict":"accepted","verdict":"needs-revision"}\n```\n')
collect();rv=rows('reviews')
check('explicit supersession preserves earlier findings as historical',any(x.get('review_id')=='review-A' and x['record']=='finding' and x['state']=='superseded' for x in rv))
check('missing finding target never silently closes another review',any(x.get('review_id')=='reply-unknown' and x.get('relation')=='unresolved' for x in rv))
check('malformed or duplicate fields cannot manufacture acceptance',any(x['record']=='invalid-review' for x in rv) and not any(x.get('review_id')=='bad' and x.get('verdict')=='accepted' for x in rv))
review('claude-code.cycle-one.md','task_id: check-task\n\n'+block(dict(r1,review_id='cycle-one',supersedes=['cycle-two'])))
review('claude-code.cycle-two.md','task_id: check-task\n\n'+block(dict(r1,review_id='cycle-two',supersedes=['cycle-one'])))
review('jaiharness.extra-field.md','task_id: check-task\n\n'+block(dict(schema='mercury-review-v1',review_id='extra-field',author='jaiharness',verdict='accepted',status='rejected')))
review('bad-unicode.md','task_id: check-task\n\n'+block(dict(schema='mercury-review-v1',review_id='bad-unicode',author='\ud800',verdict='accepted')))
review('claude-code.isolated.md','task_id: check-task\n\n'+block(dict(r1,review_id='isolated-A')))
review('jaiharness.override.md','task_id: check-task\n\n'+block(dict(schema='mercury-review-v1',review_id='override',author='jaiharness',verdict='accepted',supersedes=['isolated-A'])))
collect();rv=rows('reviews')
check('cyclic supersession stays ambiguous rather than hiding both reviews',all(x['state']=='ambiguous' for x in rv if x.get('review_id') in ('cycle-one','cycle-two')))
check('unknown structured fields cannot hide a contradictory decision',not any(x.get('review_id')=='extra-field' and x.get('verdict')=='accepted' for x in rv))
check('invalid Unicode in structured metadata becomes a diagnostic',not any(x.get('review_id')=='bad-unicode' and x.get('verdict')=='accepted' for x in rv))
check('one author cannot silently supersede another authors review',all(x['state']=='recorded' for x in rv if x.get('review_id')=='isolated-A'))
foreign=H/'.mercury/projects/foreign';(foreign/'reviews/check-task').mkdir(parents=True);(foreign/'project.md').write_text('project_id: foreign\nrepo_dir: /absent\n')
(foreign/'reviews/check-task/jaiharness.reply.md').write_text('task_id: check-task\n\n'+block(dict(r2,review_id='foreign-reply')))
audit('collect','--project',foreign,'--seconds','300')
check('review links never cross project boundaries',any(x.get('review_id')=='foreign-reply' and x.get('relation')=='unresolved' for x in rows('reviews')))
for i in range(45):
 review('claude-code.dag-'+str(i)+'.md','task_id: check-task\n\n'+block(dict(schema='mercury-review-v1',review_id='dag-'+str(i),author='claude-code',verdict='comment',supersedes=['dag-'+str(n) for n in range(max(0,i-2),i)])))
collect()
try:
 p=subprocess.run([str(A),'reviews','--json'],env=E,capture_output=True,text=True,timeout=15)
 fast=p.returncode==0 and any(json.loads(l).get('review_id')=='dag-44' and json.loads(l)['state']=='recorded' for l in p.stdout.splitlines())
except subprocess.TimeoutExpired:fast=False
check('a small branching supersession history has bounded traversal',fast)
review('claude-code.indented-example.md','task_id: check-task\n\n   ````markdown\n'+block(dict(r1,review_id='indented-example'))+'   ````\n')
review('claude-code.duplicate-target.md','task_id: check-task\n\n'+block(dict(r1,review_id='duplicate-target')))
for n in (1,2):
 review('claude-code.duplicate-'+str(n)+'.md','task_id: check-task\n\n'+block(dict(r1,review_id='duplicate-id',supersedes=['duplicate-target'])))
collect();rv=rows('reviews')
check('indented example fences cannot declare a review',not any(x.get('review_id')=='indented-example' for x in rv))
check('duplicate review identities cannot supersede a unique prior review',all(x['state']=='recorded' for x in rv if x.get('review_id')=='duplicate-target'))

# Off-period evidence cannot be reconstructed by the new view.
audit('register','--project',C,'--pid',os.getpid());audit('disable')
records(P,[call('off-check',suite+' OFF-PERIOD-CHECK'),result('off-check',good)])
audit('enable');records(P,[result('off-check',good)]);collect()
check('off-period commands remain excluded from check recognition',not rows('checks','--text','OFF-PERIOD-CHECK'))
check('a result with an excluded origin cannot become verified',all(x['status']!='verified' for x in rows() if x.get('native_call_id')=='off-check'))

def evidence_hashes():return {str(p.relative_to(STORE)):hashlib.sha256(p.read_bytes()).hexdigest() for folder in ('events','commits','raw','blobs') for p in (STORE/folder).rglob('*') if p.is_file()}
before=evidence_hashes();expected=rows();reviews=rows('reviews')
db=sqlite3.connect(STORE/'index/audit.sqlite');db.execute("UPDATE check_results SET payload='{}'");db.execute("UPDATE review_results SET payload='{}'");db.commit();db.close()
check('cache poisoning cannot forge results or decisions',rows()==expected and rows('reviews')==reviews)
shutil.rmtree(STORE/'index');audit('index','--rebuild');check('rebuilds reproduce results and reviews',rows()==expected and rows('reviews')==reviews)
check('recognition never changes canonical evidence',evidence_hashes()==before)
summary=json.loads(audit('checks','--summary','--json').stdout);check('summary counts attempts once and keeps claims distinct',summary['records']==len(expected) and summary['statuses']['claimed']>=1)
check('human check output identifies verification status','verified' in audit('checks','--text','mercury-workspace').stdout)
check('review state filters expose ambiguous supersession',all(x['state']=='ambiguous' for x in rows('reviews','--state','ambiguous')) and bool(rows('reviews','--state','ambiguous')))
for args in [('query','--status','verified'),('checks','--finding','F1'),('reviews','--family','mercury-suite')]:
 p=audit(*args,ok=False);check('unsupported filter '+args[0]+' '+args[1]+' is not silently ignored',p.returncode==2 and not p.stdout)
for args in [('checks','--status','invented'),('reviews','--disposition','invented')]:
 p=audit(*args,ok=False);check('invalid '+args[1]+' filter is refused',p.returncode==2 and not p.stdout)
raw=next((STORE/'raw').rglob('*.gz'));saved=raw.read_bytes();raw.unlink();p=audit('checks','--json',ok=False)
check('damaged original evidence refuses recognized results',p.returncode!=0 and not p.stdout);raw.write_bytes(saved);raw.chmod(0o600)
audit('verify');check('original store verifies after recognition',True)
print(f'{passed} passed, 0 failed');shutil.rmtree(T)
