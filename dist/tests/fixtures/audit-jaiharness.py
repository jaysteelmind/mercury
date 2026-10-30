# 2026-10-06 — protocol_version: 1
# Synthetic native rollouts only. No real agent, user transcripts, or live store is used.
import gzip, hashlib, json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

SRC = Path(sys.argv[1]).resolve()
T = Path(tempfile.mkdtemp(prefix='mercury-audit-jaiharness-'))
H = T / 'home'; H.mkdir(); CFG = T / 'jaiharness'
E = dict(HOME=str(H), JAIHARNESS_HOME=str(CFG), PATH=os.environ['PATH'], LANG='C.UTF-8',
         MERCURY_DISABLE_LOCAL_PROFILE='1', MERCURY_TELEMETRY_DISABLE='1', MERCURY_FORENSICS='0')
passed = 0
def check(name, ok, detail=''):
    global passed
    if not ok: raise AssertionError(name + ': ' + str(detail)[:1800] + '; fixture=' + str(T))
    passed += 1; print('PASS ' + name, flush=True)
def run(*args, extra=None, rc=0):
    p = subprocess.run(list(map(str, args)), env=dict(E, **(extra or {})), capture_output=True, text=True, timeout=180)
    if rc is not None and p.returncode != rc: raise AssertionError((args, p.returncode, p.stdout, p.stderr, T))
    return p
def audit(store, *args, extra=None): return run(SRC/'bin/mercury-audit', *args, extra=dict(extra or {}, MERCURY_AUDIT_STORE=str(store)))
def collect(c, s, *args): return audit(s, 'collect', '--project', c, *args)
def project(name, repo=None):
    c = H/'.mercury/projects'/name; (c/'state').mkdir(parents=True)
    repo = repo or T/'repos'/name; repo.mkdir(parents=True, exist_ok=True)
    (c/'project.md').write_text(f'protocol_version: 1\nproject_id: {name}\nrepo_dir: {repo}\n\n')
    return c, repo
def rec(kind, payload): return dict(timestamp='2026-10-06T10:00:00.000Z', type=kind, payload=payload)
def msg(role, text, **kw): return rec('response_item', dict(type='message', role=role, content=[dict(type='input_text' if role!='assistant' else 'output_text', text=text)], **kw))
def output(text): return msg('assistant', text)
def identity(c, launch='launch-jaiharness'): return f'MERCURY identity: project_id={c.name} mode=self collab={c} app=/app session=s launch_id={launch} record={c}/project.md launch_name=Test launch_repo=/repo - project name and repo come from the record at use time'
def header(sid, repo, c=None):
    return [rec('session_meta', dict(id=sid, cwd=str(repo), cli_version='0.fixture'))] + ([msg('developer', identity(c))] if c else []) + [msg('user', 'INITIAL INPUT')]
def write(path, rows, mode='a'):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open(mode) as f:
        for r in rows: f.write(json.dumps(r, ensure_ascii=False) + '\n')
def rollout(name, rows, cfg=None):
    p=(cfg or CFG)/'sessions/2026/10/06'/('rollout-'+name+'.jsonl'); write(p, rows); return p
def events(s): return [json.loads(line) for p in sorted((s/'events').rglob('*.ndjson*')) for line in (gzip.decompress(p.read_bytes()) if p.suffix=='.gz' else p.read_bytes()).splitlines() if line]
def native(s, sid=None): return [e for e in events(s) if e['source']['kind']=='jaiharness-rollout' and (sid is None or e['session_id']==sid)]
def content(s,e):
    co=e['content']
    if co['complete_inline']: return co['inline'] or ''
    key=co['blob'][7:]; return gzip.decompress((s/'blobs/sha256'/key[:2]/(key+'.gz')).read_bytes()).decode()
def raw(s): return b''.join(gzip.decompress(p.read_bytes()) for d in ('raw','blobs') for p in (s/d).rglob('*.gz'))
def stored(s, text): return text.encode() in raw(s)
def clear_hints(c): (c/'state/audit/collector-state.json').unlink(missing_ok=True)
def verify(s): audit(s,'verify')

# JSON-native Unicode paths and filesystem byte paths must describe the same project.
UH=T/'café';UC=UH/'.mercury/projects/demo';(UC/'state').mkdir(parents=True)
UR=UH/'repo-中文';UR.mkdir();UG=UH/'配置';US=T/'unicode-store'
(UC/'project.md').write_text(f'protocol_version: 1\nproject_id: demo\nrepo_dir: {UR}\n\n')
UE={'HOME':str(UH),'JAIHARNESS_HOME':str(UG)}
UP=rollout('unicode-exact',header('unicode-exact',T/'elsewhere',UC)+[output('UNICODE-EXACT')],cfg=UG)
rollout('unicode-heuristic',header('unicode-heuristic',UR)+[output('UNICODE-HEURISTIC')],cfg=UG)
rollout('unicode-foreign',header('unicode-foreign',UR,UC.parent/'other')+[output('UNICODE-FOREIGN-SECRET')],cfg=UG)
audit(US,'collect','--project',UC,extra=UE)
check('Unicode home and collaboration paths admit exact native identities',any(e['labels']['binding']=='exact' and content(US,e)=='UNICODE-EXACT' for e in native(US,'unicode-exact')))
check('Unicode repository paths admit explicitly heuristic native identities',any(e['labels']['binding']=='heuristic' and content(US,e)=='UNICODE-HEURISTIC' for e in native(US,'unicode-heuristic')))
check('Unicode path matching still excludes foreign identities on the same repo',not stored(US,'UNICODE-FOREIGN-SECRET'))
audit(US,'register','--project',UC,'--pid',os.getpid(),extra=UE)
audit(US,'disable');write(UP,[output('UNICODE-OFF-SECRET')]);audit(US,'enable')
write(UP,[output('UNICODE-ON-AFTER')]);clear_hints(UC);audit(US,'collect','--project',UC,extra=UE)
check('Unicode sources retain strict off boundaries across shell environments',not stored(US,'UNICODE-OFF-SECRET') and stored(US,'UNICODE-ON-AFTER'))
# Both historical registry writers are accepted without guessing from whether a path exists.
registry=next((US/'projects').glob('*.json'));saved=json.loads(registry.read_bytes())
for encoding in ('latin1','utf8'):
    registry.write_bytes(json.dumps(saved,ensure_ascii=False).encode(encoding))
    before='UNICODE-BACKLOG-'+encoding;off='UNICODE-LEGACY-OFF-'+encoding;after='UNICODE-LEGACY-ON-'+encoding
    write(UP,[output(before)]);audit(US,'disable');write(UP,[output(off)]);audit(US,'enable');write(UP,[output(after)])
    clear_hints(UC);audit(US,'collect','--project',UC,extra=UE)
    check('Unicode '+encoding+' registry preserves backlog and excludes off activity',stored(US,before) and not stored(US,off) and stored(US,after))
audit(US,'offmark','--project',UC,'--action','start','--launch','unicode-env',extra=dict(UE,MERCURY_AUDIT='0'))
write(UP,[output('UNICODE-ENV-OFF')])
audit(US,'offmark','--project',UC,'--action','stop','--launch','unicode-env',extra=dict(UE,MERCURY_AUDIT='0'))
write(UP,[output('UNICODE-ENV-ON')]);clear_hints(UC);audit(US,'collect','--project',UC,extra=UE)
check('Unicode sources also honor environment-off boundaries',not stored(US,'UNICODE-ENV-OFF') and stored(US,'UNICODE-ENV-ON'))
verify(US);check('Unicode source identities and evidence verify',True)

# Structured tool payloads and argv are decoded JSON text too, including wide characters.
SC,SR=project('structured');SS=T/'structured-store'
rollout('structured',header('structured',SR,SC)+[
    rec('response_item',dict(type='function_call',name='functions.shell',call_id='structured',arguments={'command':['echo','中文 café 🚀']})),
    rec('response_item',dict(type='function_call_output',call_id='structured',output={'exit_code':0,'output':'中文 café 🚀'})),
    output('AFTER-STRUCTURED')])
result=run(SRC/'bin/mercury-audit','collect','--project',SC,extra={'MERCURY_AUDIT_STORE':str(SS)},rc=None)
check('structured Unicode tool payloads never abort the collector',result.returncode==0,result.stderr)
se=native(SS,'structured')
check('structured arguments and results retain their Unicode values',any(e['kind']=='tool-call' and json.loads(content(SS,e))=={'command':['echo','中文 café 🚀']} for e in se) and any(e['kind']=='tool-result' and json.loads(content(SS,e))=={'exit_code':0,'output':'中文 café 🚀'} for e in se))
check('structured shell argv and output produce justified Unicode derived events',any(e['kind']=='command' and json.loads(content(SS,e))==['echo','中文 café 🚀'] for e in se) and any(e['kind']=='command-output' and content(SS,e)=='中文 café 🚀' for e in se) and stored(SS,'AFTER-STRUCTURED'))
verify(SS);check('structured native events verify',True)

# The same source produces the same tool mappings regardless of collection boundaries.
def tool_view(store, sid):
    return [(e['kind'],e['actor'],e['labels'].get('tool'),e['labels'].get('exit_code'),content(store,e),e['links'].get('call_id')) for e in native(store,sid) if e['kind'] in ('tool-call','tool-result','command','command-output','file-edit')]
for lose in (False, True):
    sid='split-lost' if lose else 'split-kept';TC,TR=project(sid);TS=T/(sid+'-store');ONE=T/(sid+'-single')
    TP=rollout(sid,header(sid,TR,TC)+[
        rec('response_item',dict(type='function_call',name='functions.exec_command',call_id='long-command',arguments='{"cmd":"printf later"}')),
        rec('response_item',dict(type='custom_tool_call',name='fixture_plugin',call_id='plugin',input='native plugin input'))])
    collect(TC,TS);write(TP,[output('A later pass before either tool finishes')]);collect(TC,TS)
    if lose:
        clear_hints(TC)
        for cursor in (TS/'cursors').glob('*.json'):cursor.unlink()
        run(SRC/'packaging/audit/store.pl','seal',TS,extra={'MERCURY_AUDIT_NOW':'2099-01-01T00:00:00.000Z'})
        check('split call evidence is actually sealed',bool(list((TS/'events').rglob('*.gz'))))
    write(TP,[rec('response_item',dict(type='function_call_output',call_id='long-command',output={'exit_code':3,'output':'LATER-OUT 中文'})),
              rec('response_item',dict(type='custom_tool_call_output',call_id='plugin',output='LATER-PLUGIN'))])
    collect(TC,TS);collect(TC,ONE)
    check('split tool mapping matches one pass '+sid,tool_view(TS,sid)==tool_view(ONE,sid),tool_view(TS,sid))
    verify(TS);check('split tool evidence verifies '+sid,True)

# A pass budget may divide native records too; the semantic events stay the same.
BC,BR=project('budget-tools');BS=T/'budget-tools-store';BO=T/'budget-tools-single'
BP=rollout('budget-tools',header('budget-tools',BR,BC)+[
    rec('response_item',dict(type='function_call',name='exec_command',call_id='budget-call',arguments='{"cmd":"echo budget"}')),
    output('separate the call and result '+'x'*1200),
    rec('response_item',dict(type='function_call_output',call_id='budget-call',output={'exit_code':0,'output':'BUDGET-TOOL-END'}))])
for _ in range(30):
    collect(BC,BS,'--budget','512');clear_hints(BC)
    if stored(BS,'BUDGET-TOOL-END'):break
collect(BC,BO)
check('small pass budgets and lost hints preserve native tool mappings',stored(BS,'BUDGET-TOOL-END') and tool_view(BS,'budget-tools')==tool_view(BO,'budget-tools'))

# Repeated native ids in another file or generation are not authority for this result.
IC,IR=project('lookup-isolation');IS=T/'lookup-isolation-store'
call=lambda cid: rec('response_item',dict(type='function_call',name='exec_command',call_id=cid,arguments='{"cmd":"echo evidence"}'))
result=lambda cid: rec('response_item',dict(type='function_call_output',call_id=cid,output={'exit_code':7,'output':'LOOKUP-RESULT-'+cid}))
IP=rollout('lookup-owner',header('reused-session',IR,IC)+[call('reused')]);collect(IC,IS)
other=rollout('lookup-other-file',header('reused-session',IR,IC)+[result('reused')]);collect(IC,IS)
orphan=[e for e in native(IS) if e['kind']=='tool-result' and 'lookup-other-file' in e['source']['identity']]
check('another rollout cannot lend a tool label through a reused native id',len(orphan)==1 and orphan[0]['labels'].get('tool') is None and not any(e['kind']=='command-output' and 'lookup-other-file' in e['source']['identity'] for e in native(IS)))
write(IP,header('reused-session',IR,IC)+[output('New generation beyond the old call position '+'x'*4096)],mode='w');collect(IC,IS)
write(IP,[result('reused')]);collect(IC,IS)
changed=[e for e in native(IS) if e['kind']=='tool-result' and 'lookup-owner' in e['source']['identity']]
check('a rewritten source generation cannot borrow an old tool call',len(changed)==1 and changed[0]['labels'].get('tool') is None)
audit(IS,'register','--project',IC,'--pid',os.getpid());audit(IS,'disable');write(IP,[call('off-call')]);audit(IS,'enable');write(IP,[result('off-call')]);clear_hints(IC);collect(IC,IS)
offresult=[e for e in native(IS) if e['kind']=='tool-result' and e['links'].get('call_id')=='jaiharness-rollout:reused-session:off-call']
check('a call excluded by audit off cannot supply tool attribution',len(offresult)==1 and offresult[0]['labels'].get('tool') is None and not any(e['kind']=='command-output' and e['links'].get('call_id')=='jaiharness-rollout:reused-session:off-call' for e in native(IS)))
verify(IS);check('unattributed results still preserve valid raw evidence',True)

# Removing durable evidence must pause, not silently invent a tool mapping or advance past the result.
DC,DR=project('damaged-call');DS=T/'damaged-call-store';DP=rollout('damaged-call',header('damaged-call',DR,DC)+[call('damaged')]);collect(DC,DS)
ce=next(e for e in native(DS) if e['kind']=='tool-call');key=ce['source']['digest'][7:];rawpath=DS/'raw/sha256'/key[:2]/(key+'.gz');evidence=rawpath.read_bytes()
write(DP,[output('Advance source progress beyond the call')]);collect(DC,DS);rawpath.unlink();write(DP,[result('damaged')]);clear_hints(DC)
bad=run(SRC/'bin/mercury-audit','collect','--project',DC,extra={'MERCURY_AUDIT_STORE':str(DS)},rc=None)
check('missing earlier call evidence refuses collection without storing the result',bad.returncode!=0 and not stored(DS,'LOOKUP-RESULT-damaged'))
rawpath.write_bytes(evidence);rawpath.chmod(0o600);collect(DC,DS)
check('repairing call evidence allows an exact retry with the tool and exit code',any(e['kind']=='command-output' and e['labels'].get('tool')=='exec_command' and e['labels'].get('exit_code')==7 for e in native(DS)))
verify(DS);check('the repaired cross-pass evidence verifies',True)

# The durable lookup validates the evidence, and only considers earlier captures of that session.
def lookup(store, q):
    return subprocess.run([str(SRC/'packaging/audit/store.pl'),'jaiharness-calls',str(store)],input=json.dumps(q),env=E,capture_output=True,text=True,timeout=60)
se=next(e for e in native(SS,'structured') if e['kind']=='tool-call')
query=dict(identity=se['source']['identity'],generation=se['source']['generation'],before=se['source']['range'][1],session_id='structured',call_ids=['structured'])
found=lookup(SS,query)
check('the durable lookup identifies its committed call event',found.returncode==0 and json.loads(found.stdout)['calls']['structured']['event_id']==se['event_id'])
earlier=lookup(SS,dict(query,before=0));foreign=lookup(SS,dict(query,session_id='foreign'))
check('future captures and other native sessions cannot establish a call',earlier.returncode==foreign.returncode==0 and json.loads(earlier.stdout)['calls']==json.loads(foreign.stdout)['calls']=={})
broken=T/'contract-broken';shutil.copytree(SS,broken)
day=next((broken/'events').rglob('*.ndjson'));rows=[json.loads(x) for x in day.read_text().splitlines()]
next(e for e in rows if e['event_id']==se['event_id'])['labels']['invented_label']='not in the contract'
canon=lambda v:json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'))
prev=rows[0]['prev'];offset=0;ends={};starts={}
for e in rows:
    e['prev']=prev;starts[e['seq']]=prev;plain={k:v for k,v in e.items() if k!='hash'};e['hash']=hashlib.sha256((prev+'\n'+canon(plain)).encode()).hexdigest();prev=e['hash'];line=(canon(e)+'\n').encode();offset+=len(line);ends[e['seq']]=(offset,prev)
day.write_bytes(b''.join((canon(e)+'\n').encode() for e in rows))
commits=next((broken/'commits').rglob('*.log'));records=[json.loads(x) for x in commits.read_text().splitlines()]
for r in records:
    r['day_len'],r['terminal']=ends[r['last_seq']]
    if r['first_seq'] is not None:r['prev_terminal']=starts[r['first_seq']]
commits.write_text(''.join(canon(r)+'\n' for r in records))
bad=lookup(broken,query)
check('recomputed hashes do not make a contract-invalid call trustworthy',bad.returncode!=0 and 'unregistered label' in bad.stderr,bad.stderr)
hashbroken=T/'hash-broken';shutil.copytree(SS,hashbroken);day=next((hashbroken/'events').rglob('*.ndjson'))
data=day.read_bytes();assert b'"tool":"functions.shell"' in data
day.write_bytes(data.replace(b'"tool":"functions.shell"',b'"tool":"functions.she11"',1))
bad=lookup(hashbroken,query)
check('a changed call whose original hash is kept is refused',bad.returncode!=0 and 'hash differs' in bad.stderr,bad.stderr)
LC,LR=project('long-tool');LS=T/'long-tool-store';LP=rollout('long-tool',header('long-tool',LR,LC)+[rec('response_item',dict(type='custom_tool_call',name='long_plugin',call_id='long',input='x'*7000))]);collect(LC,LS)
le=next(e for e in native(LS) if e['kind']=='tool-call');key=le['content']['blob'][7:];blob=LS/'blobs/sha256'/key[:2]/(key+'.gz');old=blob.read_bytes();blob.unlink()
q=dict(identity=le['source']['identity'],generation=le['source']['generation'],before=le['source']['range'][1],session_id='long-tool',call_ids=['long']);bad=lookup(LS,q)
check('a missing call payload blob refuses durable attribution',bad.returncode!=0 and 'blob missing' in bad.stderr,bad.stderr)
blob.write_bytes(old);blob.chmod(0o600);good=lookup(LS,q)
check('restored full call evidence resumes lookup',good.returncode==0 and json.loads(good.stdout)['calls']['long']['tool']=='long_plugin')

C,R=project('one'); S=T/'store'
delivered='Review this synthetic candidate.'
run('bash','-c','. "$1"; audit_journal "$2" mercury-wake --content "$3" wake_target=jaiharness', '_', SRC/'bin/mercury-audit-journal.sh',C,delivered)
P=rollout('exact',header('exact',T/'different-cwd',C)+[
    msg('user',delivered), msg('user','Mercury wake: read /fixture/wake.md and follow it only if still applicable.'),
    output('Unicode output: café 中文 🚀'), msg('assistant','Synthetic analysis block',channel='analysis'),
    rec('response_item',dict(type='reasoning',summary=[dict(type='summary_text',text='Synthetic summary')],encrypted_content='opaque-summary-fixture')),
    rec('response_item',dict(type='reasoning',summary=[],encrypted_content='opaque-only-fixture')),
    rec('response_item',dict(type='function_call',name='functions.exec_command',call_id='exec1',arguments=json.dumps(dict(cmd='printf fixture',workdir='/r')))),
    rec('response_item',dict(type='function_call_output',call_id='exec1',output='Chunk ID: fixture\nWall time: 0.1 seconds\nProcess exited with code 0\nFinal output:\nfixture\n')),
    rec('response_item',dict(type='custom_tool_call',name='apply_patch',call_id='edit1',input='*** Begin Patch\n*** Add File: /r/a\n+test\n*** End Patch')),
    rec('response_item',dict(type='custom_tool_call_output',call_id='edit1',output='Success')),
    rec('response_item',dict(type='function_call',name='functions.exec',call_id='js1',arguments='{"code":"await tools.exec_command({cmd: \'pwd\'})"}')),
    rec('event_msg',dict(type='agent_message',message='MIRROR ONLY')),
    rec('turn_context',dict(cwd=str(R))), rec('compacted',dict(message='fixture context')),
    rec('world_state',dict(full=True,state={})), rec('future_type',dict(value='UNKNOWN RAW')),
    rec('response_item',dict(type='future_item',value='UNKNOWN ITEM')),
])
with P.open('a') as f:f.write('{malformed}\n'+json.dumps(output('PARTIAL OUTPUT'))[:-3])
before={str(p):p.read_bytes() for p in CFG.rglob('*') if p.is_file()}
collect(C,S); ev=native(S,'exact')
check('native Jaiharness records are collected',bool(ev))
verify(S); check('native events validate against the store contract',True)
def kinds(k): return [e for e in ev if e['kind']==k]
check('exact developer identity binds the launch even with a different cwd',all(e['labels']['binding']=='exact' and e['launch_id']=='launch-jaiharness' for e in ev))
check('generic user input is never asserted to be human',not kinds('operator-prompt') and any(content(S,e)=='INITIAL INPUT' for e in kinds('agent-input')))
check('journal digest and wake form classify Mercury inputs',[content(S,e) for e in kinds('mercury-wake')]==[delivered,'Mercury wake: read /fixture/wake.md and follow it only if still applicable.'])
check('developer context is a startup document',any(content(S,e)==identity(C) for e in kinds('startup-doc')))
check('assistant output keeps exact Unicode',any(content(S,e)=='Unicode output: café 中文 🚀' for e in kinds('agent-message')))
rr=kinds('agent-reasoning')
check('reasoning distinguishes exposed text, summary and opaque encrypted content',[e['labels']['reasoning_exposure'] for e in rr]==['plain','summary','encrypted'] and content(S,rr[0])=='Synthetic analysis block' and content(S,rr[1])=='Synthetic summary' and rr[2]['content']['bytes']==0)
check('opaque reasoning bytes remain raw evidence',stored(S,'opaque-only-fixture'))
calls={e['labels']['tool']:e for e in kinds('tool-call')};results=kinds('tool-result')
check('native calls and results remain linked by namespaced call id',len(calls)==3 and len(results)==2 and results[0]['links']['call_id']==calls['functions.exec_command']['links']['call_id']=='jaiharness-rollout:exact:exec1')
derived={e['kind']:e for e in ev if 'derived_from' in e['links']}
check('shell calls and patch calls have justified derived events',set(derived)=={'command','command-output','file-edit'} and content(S,derived['command'])=='printf fixture' and derived['command']['links']['derived_from']==calls['functions.exec_command']['event_id'])
check('JavaScript orchestration stays a tool call instead of being presented as a shell command',not any(e['links'].get('derived_from')==calls['functions.exec']['event_id'] for e in kinds('command')))
check('command output includes the native exit status',derived['command-output']['labels'].get('exit_code')==0 and content(S,derived['command-output'])=='fixture\n')
check('mirror events are retained without doubling assistant output',stored(S,'MIRROR ONLY') and not any(content(S,e)=='MIRROR ONLY' for e in kinds('agent-message')))
check('unknown and malformed records are retained as unclassified',len(kinds('unclassified'))>=7 and stored(S,'{malformed}'))
check('partial final JSON waits',not stored(S,'PARTIAL OUTPUT'))
check('native files are read-only',{str(p):p.read_bytes() for p in CFG.rglob('*') if p.is_file()}==before)
n=len(events(S));collect(C,S);check('repeated collection is idempotent',len(events(S))==n)
with P.open('a') as f:f.write(json.dumps(output('PARTIAL OUTPUT'))[-3:]+'\n')
collect(C,S);check('completed final JSON is collected once',sum(content(S,e)=='PARTIAL OUTPUT' for e in native(S,'exact'))==1)

O,OR=project('other',R)
rollout('foreign',header('foreign',R,O)+[output('FOREIGN-SECRET')])
rollout('heuristic',header('heuristic',R)+[output('HEURISTIC-OK')])
rollout('quoted',header('quoted',OR.parent/'elsewhere')+[msg('user',identity(C)),output('QUOTED-SECRET')])
rollout('conflict',header('conflict',R)[:1]+[msg('developer',identity(C)+'\n'+identity(O)),msg('user','CONFLICT-SECRET')])
large=rollout('oversize',header('oversize',R)[:1]+[msg('developer','x'*70000+'\n'+identity(O)),msg('user','OVERSIZE-SECRET')])
rollout('oversize-owned',header('oversize-owned',R,C)[:2]+[msg('developer','x'*70000),msg('user','OVERSIZE-OWNED-CAPPED')])
linked=T/'linked.jsonl';write(linked,header('linked',R,C)+[output('LINK-SECRET')]); (P.parent/'rollout-link.jsonl').symlink_to(linked)
os.mkfifo(P.parent/'rollout-fifo.jsonl')
linked_dir=CFG/'sessions/2026/10/07';linked_dir.symlink_to(P.parent,target_is_directory=True)
collect(C,S)
check('foreign Mercury identity wins over the same repository cwd',not stored(S,'FOREIGN-SECRET'))
check('unbound matching cwd is explicitly heuristic',any(e['labels']['binding']=='heuristic' and e['launch_id'] is None for e in native(S,'heuristic')))
check('a user quotation cannot bind a foreign session',not stored(S,'QUOTED-SECRET'))
check('conflicting identities and oversized incomplete headers fail closed',not stored(S,'CONFLICT-SECRET') and not stored(S,'OVERSIZE-SECRET'))
check('even an owned header beyond the fixed bound is deferred with health evidence',not stored(S,'OVERSIZE-OWNED-CAPPED') and any(e['kind']=='health' and 'oversize-owned' in str(e['labels']) for e in events(S)))
check('linked files/directories and FIFO never contribute native bytes',not stored(S,'LINK-SECRET') and len([e for e in native(S) if e['kind']=='agent-message' and content(S,e)=='HEURISTIC-OK'])==1)

# File identity is checked at actual use, not trusted from enumeration or an inode cache.
race=rollout('race',header('race',R,C)+[output('RACE-OURS')]); ready=T/'ready';release=T/'release'
proc=subprocess.Popen([str(SRC/'bin/mercury-audit'),'collect','--project',str(C)],env=dict(E,MERCURY_AUDIT_STORE=str(S),MERCURY_AUDIT_COLLECT_PAUSE=f'after-progress:{ready}:{release}'),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
for _ in range(1000):
    if ready.exists() or proc.poll() is not None:break
    time.sleep(.01)
check('race fixture reaches the source-use pause',ready.exists())
write(race,header('race',R,O)+[output('RACE-FOREIGN')],mode='w');release.touch();out,err=proc.communicate(timeout=60)
check('a same-inode foreign rewrite after enumeration is refused',proc.returncode==0 and not stored(S,'RACE-FOREIGN'),err)

# Switch from a normal shell must still snapshot the registered custom JAIHARNESS_HOME.
audit(S,'register','--project',C,'--pid',os.getpid())
write(P,[output('PRE-OFF-BACKLOG')]);audit(S,'disable',extra={'JAIHARNESS_HOME':str(T/'different-default')})
write(P,[output('GLOBAL-OFF-SECRET')]);new_off=rollout('new-off',header('new-off',R,C)+[output('NEW-OFF-SECRET')])
late=rollout('late',header('late',R,C)[:1]);late.write_text(late.read_text()+json.dumps(msg('developer',identity(C)))[:-3])
audit(S,'enable',extra={'JAIHARNESS_HOME':str(T/'different-default')})
write(P,[output('GLOBAL-ON-AFTER')]);clear_hints(C);collect(C,S)
check('custom-home switching preserves the uncollected pre-off prefix',stored(S,'PRE-OFF-BACKLOG'))
check('off-period native appends and entirely new rollouts never enter raw evidence',not stored(S,'GLOBAL-OFF-SECRET') and not stored(S,'NEW-OFF-SECRET'))
check('new on-period activity after enable is collected',stored(S,'GLOBAL-ON-AFTER'))
with late.open('a') as f:f.write(json.dumps(msg('developer',identity(C)))[-3:]+'\n')
write(late,[msg('user','LATE-UNKNOWN-PREFIX')]);collect(C,S)
check('a header completed after enable cannot admit its uncertain older bytes',not stored(S,'LATE-UNKNOWN-PREFIX'))
write(late,[output('LATE-ON-AFTER')]);clear_hints(C);collect(C,S)
check('late header recovery resumes new activity durably',stored(S,'LATE-ON-AFTER'))

audit(S,'offmark','--project',C,'--action','start','--launch','env-off',extra={'MERCURY_AUDIT':'0'})
write(P,[output('ENV-OFF-SECRET')]);audit(S,'disable');audit(S,'enable');write(P,[output('ENV-STILL-OFF-SECRET')])
audit(S,'offmark','--project',C,'--action','stop','--launch','env-off',extra={'MERCURY_AUDIT':'0'})
write(P,[output('ENV-ON-AFTER')]);clear_hints(C);collect(C,S)
check('environment-off survives an intervening global enable',not stored(S,'ENV-OFF-SECRET') and not stored(S,'ENV-STILL-OFF-SECRET') and stored(S,'ENV-ON-AFTER'))
verify(S);check('the native store still verifies after all source and policy transitions',True)

# Actual constructor: project-tree birth is not a claim that native rollouts began empty.
S2=T/'creation-store'; creation_home=T/'creation-home';creation_home.mkdir();home=creation_home/'.mercury';repo=T/'existing-repo';repo.mkdir()
run(SRC/'bin/mercury-init','--layout','v2',home,extra={'HOME':str(creation_home)})
audit(S2,'disable');Q=rollout('old-at-creation',header('creation',repo)+[output('CREATION-OFF-SECRET')]);audit(S2,'enable')
run(SRC/'bin/mercury','add-project','Native project',repo,extra={'HOME':str(creation_home),'MERCURY_HOME':str(home),'MERCURY_AUDIT_STORE':str(S2)})
NC=home/'projects/native-project';collect(NC,S2)
check('real add-project excludes existing off-period repo rollouts',not stored(S2,'CREATION-OFF-SECRET'))
check('real creation retains the new Mercury project record',stored(S2,'project_id: native-project'))
write(Q,[output('CREATION-ON-AFTER')]);clear_hints(NC);collect(NC,S2)
check('the created project captures later native activity',stored(S2,'CREATION-ON-AFTER'))
verify(S2);check('created-project native store verifies',True)

# A different repo attached later must not inherit the earlier repo's empty source boundary.
rebound=T/'rebound-repo';rebound.mkdir();audit(S2,'disable')
B=rollout('rebound',header('rebound',rebound)+[output('REBIND-OFF-SECRET')]);audit(S2,'enable')
(NC/'project.md').write_text(f'protocol_version: 1\nproject_id: {NC.name}\nrepo_dir: {rebound}\n\n')
collect(NC,S2);check('repository rebinding cannot expose older native content',not stored(S2,'REBIND-OFF-SECRET'))
write(B,[output('REBIND-ON-AFTER')]);clear_hints(NC);collect(NC,S2)
check('repository rebinding resumes later native output',stored(S2,'REBIND-ON-AFTER'))

# A rewrite during the source read cannot commit either version with stale launch evidence.
RC,RR=project('read-race');RS=T/'read-race-store';RP=rollout('read-race',header('read-race',RR,RC)+[output('READ-RACE-OLD')])
ready=T/'read-ready';release=T/'read-release'
proc=subprocess.Popen([str(SRC/'bin/mercury-audit'),'collect','--project',str(RC)],env=dict(E,MERCURY_AUDIT_STORE=str(RS),MERCURY_AUDIT_COLLECT_PAUSE=f'after-jaiharness-read:{ready}:{release}'),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
for _ in range(1000):
    if ready.exists() or proc.poll() is not None:break
    time.sleep(.01)
check('mid-read fixture reaches the captured-source pause',ready.exists())
write(RP,header('read-race',RR,O)+[output('READ-RACE-FOREIGN')],mode='w');release.touch();out,err=proc.communicate(timeout=60)
check('changed native input is retried, never committed with stale binding',proc.returncode==0 and not stored(RS,'READ-RACE-OLD') and not stored(RS,'READ-RACE-FOREIGN'),err)
write(RP,header('read-race',RR,RC)+[output('READ-RACE-RECOVERED')],mode='w');collect(RC,RS)
check('a stable native version collects after the race',stored(RS,'READ-RACE-RECOVERED'))

# Call/result records arriving in different passes retain their native correlation without guessing tool type.
write(RP,[rec('response_item',dict(type='function_call',name='functions.exec_command',call_id='split',arguments='{"cmd":"printf split"}'))]);collect(RC,RS)
write(RP,[rec('response_item',dict(type='function_call_output',call_id='split',output='SPLIT-RESULT'))]);clear_hints(RC);collect(RC,RS)
pair=[e for e in native(RS,'read-race') if e['kind'] in ('tool-call','tool-result') and e['links'].get('call_id')=='jaiharness-rollout:read-race:split']
check('call/result correlation survives separate passes and lost hints',len(pair)==2 and {e['kind'] for e in pair}=={'tool-call','tool-result'})
huge='HUGE-NATIVE-BODY-'+'x'*(1100000)
write(RP,[output(huge),output('AFTER-HUGE-RECORD')]);collect(RC,RS)
check('overlong JSONL is retained without blocking later records',stored(RS,'HUGE-NATIVE-BODY-') and stored(RS,'AFTER-HUGE-RECORD'))
verify(RS);check('chunked and raced source evidence still verifies',True)

# Unknown preexisting projects are excluded when their first observation follows an off period.
US=T/'unknown-store';audit(US,'disable');UC,UR=project('unknown');UP=rollout('unknown',header('unknown',UR,UC)+[output('UNKNOWN-OFF-SECRET')]);audit(US,'enable')
collect(UC,US);check('a project first seen after enable excludes its preexisting native data',not stored(US,'UNKNOWN-OFF-SECRET'))
write(UP,[output('UNKNOWN-ON-AFTER')]);clear_hints(UC);collect(UC,US)
check('first-observation exclusions do not disable subsequent native capture',stored(US,'UNKNOWN-ON-AFTER'))
verify(US);check('unknown-project native store verifies',True)
print(f'{passed} passed, 0 failed',flush=True)
shutil.rmtree(T)
