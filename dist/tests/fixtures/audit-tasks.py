# Synthetic Mercury, Claude and Jaiharness evidence only; no live store or agent is used.
import gzip, hashlib, json, os, shutil, sqlite3, subprocess, sys, tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

S = Path(sys.argv[1]).resolve()
T = Path(tempfile.mkdtemp(prefix='mercury-audit-tasks-'))
H = T/'home'; H.mkdir(); C = H/'.mercury/projects/demo'; (C/'state/live').mkdir(parents=True)
R = T/'repo'; R.mkdir(); CFG = T/'jaiharness'; CC = T/'claude'
(C/'project.md').write_text(f'project_id: demo\nrepo_dir: {R}\n')
STORE = T/'store'; A = S/'bin/mercury-audit'
E = dict(HOME=str(H), PATH=os.environ['PATH'], LANG='C.UTF-8', PYTHONDONTWRITEBYTECODE='1',
         JAIHARNESS_HOME=str(CFG), CLAUDE_CONFIG_DIR=str(CC), MERCURY_AUDIT_STORE=str(STORE),
         MERCURY_FORENSICS='0', MERCURY_TELEMETRY_DISABLE='1')
passed = 0
def check(name, condition, detail=None):
    global passed
    if not condition: raise AssertionError(f'{name}: {str(detail)[:2000]}; fixture={T}')
    passed += 1; print('PASS '+name, flush=True)
def run(*args, extra=None, ok=True):
    p = subprocess.run(list(map(str,args)), env=dict(E, **(extra or {})), capture_output=True, text=True, timeout=90)
    if ok: assert p.returncode == 0, (args,p.returncode,p.stdout,p.stderr,T)
    return p
def audit(*args, **kw): return run(A,*args,**kw)
def collect(c=C): audit('collect','--project',c,'--seconds','300')
def query(*args, attributed=False):
    p = audit('query','--json','--limit','10000',*args,*(['--attribution'] if attributed else []))
    return [json.loads(l) for l in p.stdout.splitlines()]
def attrs(): return {x['event']['event_id']:x['attribution'] for x in query(attributed=True)}
def content(e):
    if e['content']['complete_inline']: return e['content']['inline'] or ''
    h = e['content']['blob'][7:]; return gzip.decompress((STORE/'blobs/sha256'/h[:2]/(h+'.gz')).read_bytes()).decode()
def events(): return query()
def find(kind, marker): return next(e for e in events() if e['kind']==kind and marker in content(e))
def attr(e): return json.loads(audit('attribution',e['event_id']).stdout)
def records(path, rows):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a') as f:
        for r in rows: f.write(json.dumps(r,ensure_ascii=False)+'\n')
def cx(kind, payload, ts='2026-10-06T10:00:00.000Z'): return dict(type=kind,payload=payload,timestamp=ts)
def msg(role,text): return cx('response_item',dict(type='message',role=role,content=[dict(type='input_text' if role!='assistant' else 'output_text',text=text)]))
def call(cid,marker): return cx('response_item',dict(type='function_call',name='exec_command',call_id=cid,arguments=json.dumps(dict(cmd='echo '+marker))))
def result(cid,marker): return cx('response_item',dict(type='function_call_output',call_id=cid,output=dict(exit_code=0,output=marker)))
def head(sid,c=C,repo=R):
    return [cx('session_meta',dict(id=sid,cwd=str(repo))),msg('developer',f'MERCURY identity: project_id={c.name} mode=self collab={c} app=/app session=m launch_id=launch-one record={c}/project.md launch_name=Test launch_repo={repo} - binding')]
def wake(task,agent='jaiharness',name=None,c=C):
    f=c/'state/inbox'/agent/(name or task+'.md');f.parent.mkdir(parents=True,exist_ok=True)
    fp=f'{task}|jaiharness|{agent}|ready|2026-10-06T10:00:00Z|1:1'
    f.write_text(f'# Mercury wake inbox\nprotocol_version: 1\ngenerated_by: mercury-live\ntarget_agent: {agent}\nexpected_handoff_fingerprint: {fp}\n\n## Instruction\nReview the recorded task.\n')
    return f'Mercury wake: read {f} and follow it only if still applicable.'
def journal(task,text,target='jaiharness',**labels):
    run('bash','-c','. "$1"; shift; c="$1"; shift; audit_journal "$c" mercury-wake --content "$1" "${@:2}"','_',S/'bin/mercury-audit-journal.sh',C,text,
        'wake_target='+target,'outcome=delivered',*[k+'='+v for k,v in labels.items()],extra={'MERCURY_TASK_ID':task,'MERCURY_LAUNCH_ID':'launch-one'})
def snapshot_bytes():
    return {str(p.relative_to(STORE)):hashlib.sha256(p.read_bytes()).hexdigest() for folder in ('events','commits','raw','blobs') for p in (STORE/folder).rglob('*') if p.is_file()}

WA= wake('task-A'); WB=wake('task-B')
P=CFG/'sessions/2026/10/06/rollout-main.jsonl'
records(P,head('native-main')+[msg('user',WA),call('slow','COMMAND-A')]); collect()
# The live baton has moved before the original command returns.
(C/'HANDOFF.md').write_text('task_id: task-B\nfrom: jaiharness\nto: claude-code\nstatus: ready\n')
records(P,[msg('user',WB),call('fast','COMMAND-B'),result('slow','LATE-RESULT-A'),result('fast','RESULT-B')])
review=C/'reviews/task-A/review.md';review.parent.mkdir(parents=True);review.write_text('# Review\n\ntask_id: task-A\nstatus: accepted\n\nEvidence follows.\n')
collect()
rows=query('--task','task-A')
check('a late result stays with its originating task after the baton moves',any('LATE-RESULT-A' in content(e) for e in rows),rows)
check('task queries contain the original command and review',any(e['kind']=='command' and 'COMMAND-A' in content(e) for e in rows) and any(e['kind']=='review' for e in rows))
check('the new task command does not leak into the previous task',not any('COMMAND-B' in content(e) for e in rows))
a=attr(find('tool-result','LATE-RESULT-A'));check('late-result evidence names the call and preserves its confidence',a['task_id']=='task-A' and a['method']=='call' and find('tool-call','COMMAND-A')['event_id'] in a['evidence'],a)
a=attr(find('command','COMMAND-A'));check('source-order fallback is explicitly inferred, never exact',a['task_id']=='task-A' and a['confidence']=='inferred',a)
check('the saved review has an explicit task association',attr(find('review','Evidence follows'))['confidence']=='explicit')
check('human timeline exposes task and confidence','task-A' in audit('timeline','--task','task-A').stdout and 'inferred' in audit('timeline','--task','task-A').stdout)
check('show preserves the event and adds a separate attribution', 'task attribution' in audit('show',find('tool-call','COMMAND-A')['event_id']).stdout)

# Native parent links distinguish a late old branch from a newer input.
sid='11111111-1111-1111-1111-111111111111';cd=CC/'projects'/str(R).replace('/','-'); cp=cd/(sid+'.jsonl')
CA=wake('task-A','claude-code','claude-A.md');CB=wake('task-B','claude-code','claude-B.md')
def cl(t,uid,parent,body,**kw): return dict(type=t,uuid=uid,parentUuid=parent,sessionId=sid,cwd=str(R),timestamp='2026-10-06T10:00:00.000Z',message=dict(role=t,content=body),**kw)
records(cp,[cl('user','pA',None,CA),cl('assistant','cA','pA',[dict(type='tool_use',id='claude-slow',name='Bash',input=dict(command='echo CLAUDE-A'))])]);collect()
records(cp,[cl('user','pB','cA',CB),cl('assistant','cB','pB',[dict(type='tool_use',id='claude-fast',name='Bash',input=dict(command='echo CLAUDE-B'))]),
            cl('user','rA','cB',[dict(type='tool_result',tool_use_id='claude-slow',content='CLAUDE-LATE-A')],toolUseResult=dict(stdout='CLAUDE-LATE-A',stderr='',exitCode=0)),
            cl('assistant','replyA','rA',[dict(type='text',text='CLAUDE-OLD-BRANCH')])]);collect()
a=attr(find('tool-result','CLAUDE-LATE-A'));check('Claude result follows its call rather than its newer message parent',a['task_id']=='task-A' and a['confidence']=='linked',a)
a=attr(find('agent-message','CLAUDE-OLD-BRANCH'));check('Claude response follows its explicit parent branch',a['task_id']=='task-A' and a['confidence']=='linked',a)
check('Claude new prompt does not inherit the old parent task',attr(find('tool-call','CLAUDE-B'))['task_id']=='task-B')
records(cp,[cl('user','array-prompt','cB',[dict(type='text',text=CA)]),cl('assistant','array-call','array-prompt',[dict(type='tool_use',id='array-call',name='Bash',input=dict(command='echo CLAUDE-ARRAY-A'))])]);collect()
check('Claude text-block input supplies the same committed prompt evidence',attr(find('tool-call','CLAUDE-ARRAY-A'))['task_id']=='task-A')
records(cp,[cl('user','array-unknown','array-call',[dict(type='text',text='an unrelated instruction')]),cl('assistant','array-unknown-call',None,[dict(type='tool_use',id='array-unknown-call',name='Bash',input=dict(command='echo CLAUDE-ARRAY-UNKNOWN'))])]);collect()
check('an unbound Claude text-block prompt clears prior inferred context',attr(find('tool-call','CLAUDE-ARRAY-UNKNOWN'))['task_id'] is None)

# Unknown prompts, quotations and missing origins cannot borrow a previous task.
records(P,[msg('user','Explain this example:\n```\ntask_id: fake-task\n```'),call('unknown','UNKNOWN-CONTEXT'),result('missing','ORPHAN-RESULT')]);collect()
for kind,mark in [('tool-call','UNKNOWN-CONTEXT'),('tool-result','ORPHAN-RESULT')]:
    a=attr(find(kind,mark));check(mark+' remains explicitly unknown',a['task_id'] is None and a['confidence']=='unknown',a)
records(cp,[cl('user','valid-again',None,CA),cl('assistant','missing-parent','absent-parent',[dict(type='text',text='CLAUDE-MISSING-PARENT')])]);collect()
check('a missing explicit parent is not replaced by nearby task context',attr(find('agent-message','CLAUDE-MISSING-PARENT'))['task_id'] is None)
records(P,[msg('user',WA),call('missing','FUTURE-CALL')]);collect()
check('a later call cannot retroactively claim an earlier orphan result',attr(find('tool-result','ORPHAN-RESULT'))['task_id'] is None)

# Reused calls in another source/generation do not join through session id alone.
# Put the new result after the old call's physical offset. Otherwise the earlier-call guard can
# accidentally conceal a missing source/generation guard in a deliberately broken reader.
other=CFG/'sessions/2026/10/06/rollout-other.jsonl';records(other,head('native-main')+[msg('user','no known task'),msg('assistant','padding '*600),result('slow','OTHER-FILE-RESULT')]);collect()
check('another source cannot borrow a task via the same session and call id',attr(find('tool-result','OTHER-FILE-RESULT'))['task_id'] is None)
P.write_text('');records(P,head('native-main')+[msg('user',WB),msg('assistant','padding '*600),result('slow','REPLACED-SOURCE-RESULT')]);collect()
check('a new source generation cannot borrow an earlier call task',attr(find('tool-result','REPLACED-SOURCE-RESULT'))['task_id'] is None)

# Conflicting delivery evidence is kept ambiguous; no closest-timestamp guessing.
same='REUSED-DELIVERY';journal('task-X',same);journal('task-Y',same)
records(P,[msg('user',same),call('ambiguous','AMBIGUOUS-CALL')]);collect()
a=attr(find('tool-call','AMBIGUOUS-CALL'));check('conflicting prompt associations remain ambiguous',a['task_id'] is None and a['confidence']=='ambiguous' and a['candidates']==['task-X','task-Y'],a)
# A review's quoted task is not metadata; two actual header declarations are ambiguous.
rp=C/'reviews/review-no-task.md';rp.write_text('# Review\n\nThe example is:\n```\ntask_id: fake-task\n```\n');collect()
check('task-looking review body text is never metadata',attr(find('review','The example is:'))['task_id'] is None)
rp.write_text('# Review\n\ntask_id: task-X\ntask_id: task-Y\n\nCONFLICTING-REVIEW\n');collect()
a=attr(find('review','CONFLICTING-REVIEW'));check('contradictory review headers retain both candidates',a['confidence']=='ambiguous' and a['candidates']==['task-X','task-Y'],a)

# Read only committed evidence: neither native paths nor inbox references are live file reads.
missing=C/'state/inbox/jaiharness/never-collected.md';missing.write_text('task_id: DO-NOT-READ-LIVE\n')
records(P,[msg('user',f'Mercury wake: read {missing} and follow it only if still applicable.'),call('no-proof','NO-COMMITTED-INBOX')])
saved=missing.read_bytes();missing.unlink();collect();missing.write_bytes(saved)
check('a live inbox that was never committed cannot establish attribution',attr(find('tool-call','NO-COMMITTED-INBOX'))['task_id'] is None)
missing.unlink()
foreign=H/'.mercury/projects/foreign';(foreign/'state').mkdir(parents=True);(foreign/'project.md').write_text('project_id: foreign\nrepo_dir: /absent\n')
wf=wake('task-FOREIGN',c=foreign);collect(foreign)
records(P,[msg('user',wf),call('foreign','FOREIGN-INBOX-REFERENCE')]);collect()
check('a committed inbox from another project never lends attribution',attr(find('tool-call','FOREIGN-INBOX-REFERENCE'))['task_id'] is None)
same_project=T/'another-home/projects/demo';(same_project/'state').mkdir(parents=True);(same_project/'project.md').write_text('project_id: demo\nrepo_dir: /absent\n')
wh=wake('task-OTHER-HOME',c=same_project);collect(same_project)
records(P,[msg('user',wh),call('home','OTHER-HOME-INBOX-REFERENCE')]);collect()
check('the same project id in another home does not share task evidence',attr(find('tool-call','OTHER-HOME-INBOX-REFERENCE'))['task_id'] is None)
journal('task-OTHER-AGENT','DELIVERY-TO-CLAUDE-ONLY',target='claude-code')
records(P,[msg('user','DELIVERY-TO-CLAUDE-ONLY'),call('recipient-only','OTHER-AGENT-DELIVERY')]);collect()
check('a delivery to another agent does not supply exact prompt evidence',attr(find('tool-call','OTHER-AGENT-DELIVERY'))['task_id'] is None)

# A later capture of a missing inbox enriches history without changing any original event.
later=C/'state/inbox/jaiharness/later.md';prompt=f'Mercury wake: read {later} and follow it only if still applicable.'
records(P,[msg('user',prompt),call('later','LATER-EVIDENCE')]);collect();target=find('tool-call','LATER-EVIDENCE');before_event=target.copy()
check('attribution initially states missing evidence',attr(target)['task_id'] is None)
wake('task-LATER',name='later.md');collect();a=attr(target)
check('later committed evidence enriches an existing event',a['task_id']=='task-LATER' and a['confidence']=='inferred',a)
check('enrichment preserves the original event and hash',find('tool-call','LATER-EVIDENCE')==before_event)

# JSON permits a bare carriage return as whitespace; only LF delimits collector records.
cr=CFG/'sessions/2026/10/06/rollout-cr.jsonl';cr.parent.mkdir(parents=True,exist_ok=True)
cr.write_bytes(b''.join(json.dumps(r).encode().replace(b',',b',\r ',1)+b'\n' for r in head('native-cr')+[msg('user',WA),call('cr','CARRIAGE-RETURN-CALL')]))
collect();check('native record positions use the collector LF framing',attr(find('tool-call','CARRIAGE-RETURN-CALL'))['task_id']=='task-A')

def baton(task, status='ready', target='jaiharness', cleared=False):
    fp=f'{task}|jaiharness|{target}|{status}|2026-10-06T10:00:00Z|1:1'
    text='prior: \nnew: '+('(cleared)' if cleared else fp+'\t'+target+'\t1\t0\t0\tsent')
    run('bash','-c','. "$1"; audit_journal "$2" baton --content "$3" outcome="$4" baton_to="$5"','_',S/'bin/mercury-audit-journal.sh',C,text,
        'ledger-cleared' if cleared else 'ledger-sent',target,extra={'MERCURY_TASK_ID':task,'MERCURY_LAUNCH_ID':'launch-one'})
    return json.loads((C/'state/audit/journal.ndjson').read_text().splitlines()[-1])
def after(r,seconds=1):
    return (datetime.fromisoformat(r['ts'].replace('Z','+00:00'))+timedelta(seconds=seconds)).isoformat(timespec='milliseconds').replace('+00:00','Z')
def at(row,t): row['timestamp']=t;return row
j=baton('task-BATON');records(P,[at(msg('user','BATON-PROMPT'),after(j)),at(call('baton','BATON-CALL'),after(j))]);collect()
a=attr(find('agent-input','BATON-PROMPT'));check('baton fallback is a labeled inference within the same launch',a['task_id']=='task-BATON' and a['confidence']=='inferred' and a['method']=='baton-interval',a)
j=baton('task-BATON',cleared=True);records(P,[at(msg('user','CLEARED-BATON-PROMPT'),after(j)),call('cleared','CLEARED-BATON-CALL')]);collect()
check('cleared baton cannot lend its old task even if the journal context still names it',attr(find('tool-call','CLEARED-BATON-CALL'))['task_id'] is None)
j=baton('task-DONE',status='done');records(P,[at(msg('user','DONE-BATON-PROMPT'),after(j)),call('done','DONE-BATON-CALL')]);collect()
check('a completed baton does not imply a new prompt belongs to the finished task',attr(find('tool-call','DONE-BATON-CALL'))['task_id'] is None)
j=baton('task-REVIEWER',target='claude-code');records(P,[at(msg('user','OTHER-RECIPIENT-PROMPT'),after(j)),call('recipient','OTHER-RECIPIENT-CALL')]);collect()
check('baton inference respects the recorded recipient',attr(find('tool-call','OTHER-RECIPIENT-CALL'))['task_id'] is None)
j=baton('task-CLOCK');records(P,[at(msg('user','MISSING-CLOCK-PROMPT'),None),call('noclock','MISSING-CLOCK-CALL')]);collect()
check('missing source time is not replaced by ingestion time for baton inference',attr(find('tool-call','MISSING-CLOCK-CALL'))['task_id'] is None)
records(P,[msg('user',WA),cx('event_msg',dict(type='task_started',turn_id='new-turn')),call('new-turn','NEW-TURN-NO-PROMPT')]);collect()
check('a new native turn without its input cannot inherit the previous prompt',attr(find('tool-call','NEW-TURN-NO-PROMPT'))['task_id'] is None)
records(P,[msg('user',WA),cx('response_item',dict(type='message',role='user',content=[dict(type='input_image',image_url='fixture')])),call('image','UNCLASSIFIED-USER-BOUNDARY')]);collect()
check('an unclassified native user record clears previous inferred context',attr(find('tool-call','UNCLASSIFIED-USER-BOUNDARY'))['task_id'] is None)
records(P,[msg('user',WA)])
with P.open('a') as f:f.write('{damaged native record}\n')
records(P,[call('damaged-context','AFTER-DAMAGED-RECORD')]);collect()
check('damaged native context is a barrier to source-order inference',attr(find('tool-call','AFTER-DAMAGED-RECORD'))['task_id'] is None)

# Reused native call ids disagree rather than picking the newest/nearest call.
records(P,[msg('user',WA),call('duplicate','DUPLICATE-A'),msg('user',WB),call('duplicate','DUPLICATE-B'),result('duplicate','DUPLICATE-RESULT')]);collect()
a=attr(find('tool-result','DUPLICATE-RESULT'));check('reused calls from different tasks are ambiguous',a['confidence']=='ambiguous' and a['candidates']==['task-A','task-B'],a)
check('ambiguous associations can be listed without claiming a task',all(x['attribution']['confidence']=='ambiguous' for x in query('--task-confidence','ambiguous',attributed=True)) and bool(query('--task-confidence','ambiguous',attributed=True)))
bad=audit('query','--task-confidence','invented',ok=False);check('an unknown confidence filter is rejected',bad.returncode==2 and not bad.stdout)

# Private, rebuildable interpretations are not authority over raw evidence.
before=snapshot_bytes();baseline=attrs()
db=sqlite3.connect(str(STORE/'index/audit.sqlite'))
db.execute("UPDATE task_attribution SET task_id='forged-task',interpretation='{}'");db.commit();db.close()
check('cached attribution cannot invent a task',not query('--task','forged-task') and attrs()==baseline)
shutil.rmtree(STORE/'index');audit('index','--rebuild')
check('rebuilding the index yields identical attributions',attrs()==baseline)
check('attribution changes no raw, events, commits or blobs',snapshot_bytes()==before)
run('perl',S/'packaging/audit/store.pl','seal',STORE,extra={'MERCURY_AUDIT_NOW':'2030-01-02T00:00:00.000Z'})
check('sealed history gives the same attributions',attrs()==baseline)
original={json.loads(line)['event_id']:line.decode() for p in (STORE/'events').rglob('*.ndjson*') for line in (gzip.decompress(p.read_bytes()) if p.suffix=='.gz' else p.read_bytes()).splitlines()}
check('normal JSON queries remain canonical original records',all(original[json.loads(line)['event_id']]==line for line in audit('query','--json','--limit','10000').stdout.splitlines()))
audit('verify');check('original store verifies after all enrichment',True)

# No original input is read to rebuild attribution, including text written while off.
baton('task-BEFORE-OFF');collect()
audit('register','--project',C,'--pid',os.getpid());audit('disable')
records(P,[msg('user',wake('task-OFF')),call('off-call','OFF-PERIOD-TASK-DATA')]);audit('enable')
records(P,[call('post-off-missing-input','ON-COMMAND-WITH-EXCLUDED-INPUT'),result('off-call','ON-RESULT-WITH-EXCLUDED-CALL')]);collect()
check('off-period task evidence is never admitted on a later read',not query('--task','task-OFF'))
check('an audit-off source interruption cannot retain inferred input context',attr(find('tool-call','ON-COMMAND-WITH-EXCLUDED-INPUT'))['task_id'] is None)
check('a result of an excluded call stays unknown',attr(find('tool-result','ON-RESULT-WITH-EXCLUDED-CALL'))['task_id'] is None)
now=datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
records(P,[at(msg('user','POST-OFF-UNBOUND-INPUT'),now),at(call('post-off','POST-OFF-UNBOUND-CALL'),now)]);collect()
check('baton inference never bridges a recorded audit-off gap',attr(find('tool-call','POST-OFF-UNBOUND-CALL'))['task_id'] is None)
raw=next((STORE/'raw').rglob('*.gz'));backup=raw.read_bytes();raw.unlink()
bad=audit('query','--json','--attribution',ok=False)
check('damaged committed evidence prevents attributed reads',bad.returncode!=0 and not bad.stdout)
raw.write_bytes(backup);raw.chmod(0o600);audit('verify')
check('repair restores readable attribution',bool(attrs()))
print(f'{passed} passed, 0 failed')
shutil.rmtree(T)
