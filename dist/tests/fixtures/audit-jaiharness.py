# 2026-11-04 — protocol_version: 1
# Synthetic native sessions only. No real agent, user transcripts, or live store is used.
#
# The jaiharness CLI stores one append-only logical JSONL log per session as a concatenation of
# independent Zstandard frames: <root>/sessions/<project>/<session>/session.jsonl.zstd. This fixture
# writes that format directly (one frame per append batch, exactly as the CLI does) so the collector is
# exercised against the real encoding rather than a plaintext stand-in.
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

# ---- the real on-disk format ----
def frame(data):
    p = subprocess.run(['zstd', '-c', '-q'], input=data, capture_output=True)
    if p.returncode != 0: raise AssertionError(('zstd', p.stderr, T))
    return p.stdout
def zstd_decode(data):
    if data[:4] != b'\x28\xb5\x2f\xfd': return data
    p = subprocess.run(['zstd', '-dc'], input=data, capture_output=True)
    return p.stdout if p.returncode == 0 else b''
def rows_bytes(rows): return ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows).encode()
def session_header(sid, cwd):
    return {'type': 'session', 'version': 0, 'id': sid, 'createdAt': 1793678895194,
            'cwd': cwd, 'delegationDepth': 0, 'agentPreset': 'auto'}
def append_to(path, *rows):
    """Append one durable batch: exactly one independent frame, as the CLI does."""
    with Path(path).open('ab') as f: f.write(frame(rows_bytes(rows)))
    return Path(path)
def session_path(name, cfg=None, slug='--home-forum3-.mercury--', compress=True):
    return (cfg or CFG)/'sessions'/slug/('session-' + name)/('session.jsonl.zstd' if compress else 'session.jsonl')
def rollout(name, rows, cfg=None, cwd=None, compress=True, slug='--home-forum3-.mercury--', sid=None):
    p = session_path(name, cfg, slug, compress)
    p.parent.mkdir(parents=True, exist_ok=True)
    header = {'type': 'session', 'version': 0, 'id': sid or ('session-' + name), 'createdAt': 1793678895194,
              'cwd': cwd or str(T/'repos'/'x'), 'delegationDepth': 0, 'agentPreset': 'auto'}
    seq = 0; out = [header]
    for r in rows:
        r = dict(r); r.setdefault('seq', seq); seq += 1; r.setdefault('time', 1793678907545 + seq); out.append(r)
    p.write_bytes(frame(rows_bytes(out)) if compress else rows_bytes(out))
    return p

# ---- the real record vocabulary ----
def spliced(text, kind='user'):
    return {'type': 'agent/inbox/spliced', 'data': {'target': 'next-turn', 'start': 0,
            'inserted': [{'content': [{'type': 'text', 'text': text}], 'source': {'kind': kind}, 'role': 'user'}]}}
def user(text): return {'type': 'user/message', 'data': {'content': [{'type': 'text', 'text': text}]}}
def assistant(text=None, reasoning=None, calls=()):
    blocks = []
    if reasoning is not None: blocks.append({'type': 'reasoning', 'text': reasoning})
    if text is not None: blocks.append({'type': 'text', 'text': text})
    for c in calls: blocks.append({'type': 'tool-call', 'id': c['callId'], 'name': c['name'], 'arguments': c['arguments']})
    return {'type': 'assistant/message', 'data': {'message': {'role': 'assistant', 'content': blocks}}}
def output(text): return assistant(text=text)
def tool_call(cid, name, args):
    return {'type': 'tool/call', 'data': {'callId': cid, 'name': name,
            'arguments': args if isinstance(args, str) else json.dumps(args)}}
def tool_result(cid, text):
    return {'type': 'tool/result', 'data': {'message': {'source': {'kind': 'tool', 'callId': cid},
            'content': [{'type': 'tool-result', 'toolCallId': cid, 'content': [{'type': 'text', 'text': text}]}]}}}
def identity(c, launch='launch-jaiharness'):
    return f'MERCURY identity: project_id={c.name} mode=self collab={c} app=/app session=s launch_id={launch} record={c}/project.md launch_name=Test launch_repo=/repo - project name and repo come from the record at use time'
def header(sid, repo, c=None):
    return ([spliced(identity(c))] if c else []) + [user('INITIAL INPUT')]

# ---- store readers ----
def events(s): return [json.loads(line) for p in sorted((s/'events').rglob('*.ndjson*')) for line in (gzip.decompress(p.read_bytes()) if p.suffix=='.gz' else p.read_bytes()).splitlines() if line]
def native(s, sid=None): return [e for e in events(s) if e['source']['kind']=='jaiharness-rollout' and (sid is None or e['session_id']==sid)]
def content(s,e):
    co=e['content']
    if co['complete_inline']: return co['inline'] or ''
    key=co['blob'][7:]; return gzip.decompress((s/'blobs/sha256'/key[:2]/(key+'.gz')).read_bytes()).decode()
def raw(s):
    out=b''
    for d in ('raw','blobs'):
        for p in (s/d).rglob('*.gz'):
            out += zstd_decode(gzip.decompress(p.read_bytes()))
    return out
def stored(s, text): return text.encode() in raw(s)
def clear_hints(c): (c/'state/audit/collector-state.json').unlink(missing_ok=True)
def verify(s): audit(s,'verify')

# JSON-native Unicode paths and filesystem byte paths must describe the same project.
UH=T/'café';UC=UH/'.mercury/projects/demo';(UC/'state').mkdir(parents=True)
UR=UH/'repo-中文';UR.mkdir();UG=UH/'配置';US=T/'unicode-store'
(UC/'project.md').write_text(f'protocol_version: 1\nproject_id: demo\nrepo_dir: {UR}\n\n')
UE={'HOME':str(UH),'JAIHARNESS_HOME':str(UG)}
UP=rollout('unicode-exact',header('unicode-exact',T/'elsewhere',UC)+[output('UNICODE-EXACT')],cfg=UG,cwd=str(T/'elsewhere'))
rollout('unicode-heuristic',header('unicode-heuristic',UR)+[output('UNICODE-HEURISTIC')],cfg=UG,cwd=str(UR))
rollout('unicode-foreign',header('unicode-foreign',UR,UC.parent/'other')+[output('UNICODE-FOREIGN-SECRET')],cfg=UG,cwd=str(UR))
audit(US,'collect','--project',UC,extra=UE)
check('Unicode home and collaboration paths admit exact native identities',any(e['labels']['binding']=='exact' and content(US,e)=='UNICODE-EXACT' for e in native(US,'session-unicode-exact')))
check('Unicode repository paths admit explicitly heuristic native identities',any(e['labels']['binding']=='heuristic' and content(US,e)=='UNICODE-HEURISTIC' for e in native(US,'session-unicode-heuristic')))
check('Unicode path matching still excludes foreign identities on the same repo',not stored(US,'UNICODE-FOREIGN-SECRET'))
audit(US,'register','--project',UC,'--pid',os.getpid(),extra=UE)
audit(US,'disable');append_to(UP,output('UNICODE-OFF-SECRET'));audit(US,'enable')
append_to(UP,output('UNICODE-ON-AFTER'));clear_hints(UC);audit(US,'collect','--project',UC,extra=UE)
check('Unicode sources retain strict off boundaries across shell environments',not stored(US,'UNICODE-OFF-SECRET') and stored(US,'UNICODE-ON-AFTER'))
# Both historical registry writers are accepted without guessing from whether a path exists.
registry=next((US/'projects').glob('*.json'));saved=json.loads(registry.read_bytes())
for encoding in ('latin1','utf8'):
    registry.write_bytes(json.dumps(saved,ensure_ascii=False).encode(encoding))
    before='UNICODE-BACKLOG-'+encoding;off='UNICODE-LEGACY-OFF-'+encoding;after='UNICODE-LEGACY-ON-'+encoding
    append_to(UP,output(before));audit(US,'disable');append_to(UP,output(off));audit(US,'enable');append_to(UP,output(after))
    clear_hints(UC);audit(US,'collect','--project',UC,extra=UE)
    check('Unicode '+encoding+' registry preserves backlog and excludes off activity',stored(US,before) and not stored(US,off) and stored(US,after))
audit(US,'offmark','--project',UC,'--action','start','--launch','unicode-env',extra=dict(UE,MERCURY_AUDIT='0'))
append_to(UP,output('UNICODE-ENV-OFF'))
audit(US,'offmark','--project',UC,'--action','stop','--launch','unicode-env',extra=dict(UE,MERCURY_AUDIT='0'))
append_to(UP,output('UNICODE-ENV-ON'));clear_hints(UC);audit(US,'collect','--project',UC,extra=UE)
check('Unicode sources also honor environment-off boundaries',not stored(US,'UNICODE-ENV-OFF') and stored(US,'UNICODE-ENV-ON'))
verify(US);check('Unicode source identities and evidence verify',True)

# Structured tool payloads and argv are decoded JSON text too, including wide characters.
SC,SR=project('structured');SS=T/'structured-store'
rollout('structured',header('structured',SR,SC)+[
    tool_call('structured','bash',{'command':['echo','中文 café 🚀']}),
    tool_result('structured','中文 café 🚀'),
    output('AFTER-STRUCTURED')],cwd=str(SR))
result=run(SRC/'bin/mercury-audit','collect','--project',SC,extra={'MERCURY_AUDIT_STORE':str(SS)},rc=None)
check('structured Unicode tool payloads never abort the collector',result.returncode==0,result.stderr)
se=native(SS,'session-structured')
check('structured arguments and results retain their Unicode values',any(e['kind']=='tool-call' and json.loads(content(SS,e))['command']==['echo','中文 café 🚀'] for e in se) and any(e['kind']=='tool-result' and content(SS,e)=='中文 café 🚀' for e in se))
check('structured shell argv and output produce justified Unicode derived events',any(e['kind']=='command' and json.loads(content(SS,e))==['echo','中文 café 🚀'] for e in se) and any(e['kind']=='command-output' and content(SS,e)=='中文 café 🚀' for e in se) and stored(SS,'AFTER-STRUCTURED'))
verify(SS);check('structured native events verify',True)

# The same source produces the same tool mappings regardless of collection boundaries.
def tool_view(store, sid):
    return [(e['kind'],e['actor'],e['labels'].get('tool'),e['labels'].get('exit_code'),content(store,e),e['links'].get('call_id')) for e in native(store,sid) if e['kind'] in ('tool-call','tool-result','command','command-output','file-edit')]
for lose in (False, True):
    sid='split-lost' if lose else 'split-kept';TC,TR=project(sid);TS=T/(sid+'-store');ONE=T/(sid+'-single')
    TP=rollout(sid,header(sid,TR,TC)+[
        tool_call('long-command','bash',{'command':'printf later'}),
        tool_call('plugin','ask_user_question',{'questions':[{'id':'q','question':'native plugin input'}]})],cwd=str(TR))
    collect(TC,TS);append_to(TP,output('A later pass before either tool finishes'));collect(TC,TS)
    if lose:
        clear_hints(TC)
        for cursor in (TS/'cursors').glob('*.json'):cursor.unlink()
        run(SRC/'packaging/audit/store.pl','seal',TS,extra={'MERCURY_AUDIT_NOW':'2099-01-01T00:00:00.000Z'})
        check('split call evidence is actually sealed',bool(list((TS/'events').rglob('*.gz'))))
    append_to(TP,tool_result('long-command','LATER-OUT 中文\n[exit code: 3]'),tool_result('plugin','LATER-PLUGIN'))
    collect(TC,TS);collect(TC,ONE)
    check('split tool mapping matches one pass '+sid,tool_view(TS,'session-'+sid)==tool_view(ONE,'session-'+sid),tool_view(TS,'session-'+sid))
    verify(TS);check('split tool evidence verifies '+sid,True)

# A pass budget may divide native records too; the semantic events stay the same.
BC,BR=project('budget-tools');BS=T/'budget-tools-store';BO=T/'budget-tools-single'
BP=rollout('budget-tools',header('budget-tools',BR,BC)+[
    tool_call('budget-call','bash',{'command':'echo budget'}),
    output('separate the call and result '+'x'*1200),
    tool_result('budget-call','BUDGET-TOOL-END')],cwd=str(BR))
for _ in range(30):
    collect(BC,BS,'--budget','512');clear_hints(BC)
    if stored(BS,'BUDGET-TOOL-END'):break
collect(BC,BO)
check('small pass budgets and lost hints preserve native tool mappings',stored(BS,'BUDGET-TOOL-END') and tool_view(BS,'session-budget-tools')==tool_view(BO,'session-budget-tools'))

# Repeated native ids in another file or generation are not authority for this result.
IC,IR=project('lookup-isolation');IS=T/'lookup-isolation-store'
call=lambda cid: tool_call(cid,'bash',{'command':'echo evidence'})
result=lambda cid: tool_result(cid,'LOOKUP-RESULT-'+cid+'\n[exit code: 7]')
IP=rollout('lookup-owner',header('reused-session',IR,IC)+[call('reused')],cwd=str(IR),sid='session-reused-session');collect(IC,IS)
other=rollout('lookup-other-file',header('reused-session',IR,IC)+[result('reused')],cwd=str(IR),sid='session-reused-session');collect(IC,IS)
orphan=[e for e in native(IS) if e['kind']=='tool-result' and 'lookup-other-file' in e['source']['identity']]
check('another session cannot lend a tool label through a reused native id',len(orphan)==1 and orphan[0]['labels'].get('tool') is None and not any(e['kind']=='command-output' and 'lookup-other-file' in e['source']['identity'] for e in native(IS)))
IP.write_bytes(frame(rows_bytes([session_header('session-reused-session',str(IR))]+header('reused-session',IR,IC)+[output('New generation beyond the old call position '+'x'*4096)])));collect(IC,IS)
append_to(IP,result('reused'));collect(IC,IS)
changed=[e for e in native(IS) if e['kind']=='tool-result' and 'lookup-owner' in e['source']['identity']]
check('a rewritten source generation cannot borrow an old tool call',len(changed)==1 and changed[0]['labels'].get('tool') is None)
audit(IS,'register','--project',IC,'--pid',os.getpid());audit(IS,'disable');append_to(IP,call('off-call'));audit(IS,'enable');append_to(IP,result('off-call'));clear_hints(IC);collect(IC,IS)
offresult=[e for e in native(IS) if e['kind']=='tool-result' and e['links'].get('call_id')=='jaiharness-rollout:session-reused-session:off-call']
check('a call excluded by audit off cannot supply tool attribution',len(offresult)==1 and offresult[0]['labels'].get('tool') is None and not any(e['kind']=='command-output' and e['links'].get('call_id')=='jaiharness-rollout:session-reused-session:off-call' for e in native(IS)))
verify(IS);check('unattributed results still preserve valid raw evidence',True)

# Removing durable evidence must pause, not silently invent a tool mapping or advance past the result.
DC,DR=project('damaged-call');DS=T/'damaged-call-store';DP=rollout('damaged-call',header('damaged-call',DR,DC)+[call('damaged')],cwd=str(DR));collect(DC,DS)
ce=next(e for e in native(DS) if e['kind']=='tool-call');key=ce['source']['digest'][7:];rawpath=DS/'raw/sha256'/key[:2]/(key+'.gz');evidence=rawpath.read_bytes()
append_to(DP,output('Advance source progress beyond the call'));collect(DC,DS);rawpath.unlink();append_to(DP,result('damaged'));clear_hints(DC)
bad=run(SRC/'bin/mercury-audit','collect','--project',DC,extra={'MERCURY_AUDIT_STORE':str(DS)},rc=None)
check('missing earlier call evidence refuses collection without storing the result',bad.returncode!=0 and not stored(DS,'LOOKUP-RESULT-damaged'))
rawpath.write_bytes(evidence);rawpath.chmod(0o600);collect(DC,DS)
check('repairing call evidence allows an exact retry with the tool and exit code',any(e['kind']=='command-output' and e['labels'].get('tool')=='bash' and e['labels'].get('exit_code')==7 for e in native(DS)))
verify(DS);check('the repaired cross-pass evidence verifies',True)

# The durable lookup validates the evidence, and only considers earlier captures of that session.
def lookup(store, q):
    return subprocess.run([str(SRC/'packaging/audit/store.pl'),'jaiharness-calls',str(store)],input=json.dumps(q),env=E,capture_output=True,text=True,timeout=60)
se=next(e for e in native(SS,'session-structured') if e['kind']=='tool-call')
query=dict(identity=se['source']['identity'],generation=se['source']['generation'],before=se['source']['range'][1],session_id='session-structured',call_ids=['structured'])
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
data=day.read_bytes();assert b'"tool":"bash"' in data
day.write_bytes(data.replace(b'"tool":"bash"',b'"tool":"basH"',1))
bad=lookup(hashbroken,query)
check('a changed call whose original hash is kept is refused',bad.returncode!=0 and 'hash differs' in bad.stderr,bad.stderr)
LC,LR=project('long-tool');LS=T/'long-tool-store';LP=rollout('long-tool',header('long-tool',LR,LC)+[tool_call('long','ask_user_question',{'questions':[{'id':'q','question':'x'*7000}]})],cwd=str(LR));collect(LC,LS)
le=next(e for e in native(LS) if e['kind']=='tool-call');key=le['content']['blob'][7:];blob=LS/'blobs/sha256'/key[:2]/(key+'.gz');old=blob.read_bytes();blob.unlink()
q=dict(identity=le['source']['identity'],generation=le['source']['generation'],before=le['source']['range'][1],session_id='session-long-tool',call_ids=['long']);bad=lookup(LS,q)
check('a missing call payload blob refuses durable attribution',bad.returncode!=0 and 'blob missing' in bad.stderr,bad.stderr)
blob.write_bytes(old);blob.chmod(0o600);good=lookup(LS,q)
check('restored full call evidence resumes lookup',good.returncode==0 and json.loads(good.stdout)['calls']['long']['tool']=='ask_user_question')

C,R=project('one'); S=T/'store'
delivered='Review this synthetic candidate.'
run('bash','-c','. "$1"; audit_journal "$2" mercury-wake --content "$3" wake_target=jaiharness', '_', SRC/'bin/mercury-audit-journal.sh',C,delivered)
P=rollout('exact',header('exact',T/'different-cwd',C)+[
    user(delivered), user('Mercury wake: read /fixture/wake.md and follow it only if still applicable.'),
    output('Unicode output: café 中文 🚀'), assistant(reasoning='Synthetic analysis block'),
    assistant(reasoning='Synthetic summary'),
    tool_call('exec1','bash',{'command':'printf fixture','workdir':'/r'}),
    tool_result('exec1','fixture\n'),
    tool_call('edit1','edit',{'file_path':'/r/a','old_string':'','new_string':'test'}),
    tool_result('edit1','Success'),
    tool_call('js1','job_output',{'job_id':'bash-1'}),
    {'type':'future_type','data':{'value':'UNKNOWN RAW'}},
],cwd=str(T/'different-cwd'))
partial_frame=frame(b'{malformed}\n'+json.dumps(output('PARTIAL OUTPUT')).encode())
with P.open('ab') as f:f.write(partial_frame[:-3])   # a torn frame: the writer never leaves a half line in a complete one
before={str(p):p.read_bytes() for p in CFG.rglob('*') if p.is_file()}
collect(C,S); ev=native(S,'session-exact')
check('native Jaiharness records are collected',bool(ev))
verify(S); check('native events validate against the store contract',True)
def kinds(k): return [e for e in ev if e['kind']==k]
check('exact developer identity binds the launch even with a different cwd',all(e['labels']['binding']=='exact' and e['launch_id']=='launch-jaiharness' for e in ev))
check('generic user input is never asserted to be human',not kinds('operator-prompt') and any(content(S,e)=='INITIAL INPUT' for e in kinds('agent-input')))
check('journal digest and wake form classify Mercury inputs',[content(S,e) for e in kinds('mercury-wake')]==[delivered,'Mercury wake: read /fixture/wake.md and follow it only if still applicable.'])
check('injected developer context is a startup document',any(content(S,e)==identity(C) for e in kinds('startup-doc')))
check('assistant output keeps exact Unicode',any(content(S,e)=='Unicode output: café 中文 🚀' for e in kinds('agent-message')))
rr=kinds('agent-reasoning')
check('reasoning distinguishes exposed text and summary',[e['labels']['reasoning_exposure'] for e in rr]==['plain','plain'] and content(S,rr[0])=='Synthetic analysis block' and content(S,rr[1])=='Synthetic summary')
calls={e['labels']['tool']:e for e in kinds('tool-call')};results=kinds('tool-result')
check('native calls and results remain linked by namespaced call id',len(calls)==3 and len(results)==2 and results[0]['links']['call_id']==calls['bash']['links']['call_id']=='jaiharness-rollout:session-exact:exec1')
derived={e['kind']:e for e in ev if 'derived_from' in e['links']}
check('shell calls and edit calls have justified derived events',set(derived)=={'command','command-output','file-edit'} and content(S,derived['command'])=='printf fixture' and derived['command']['links']['derived_from']==calls['bash']['event_id'])
check('a non-shell tool stays a tool call instead of being presented as a shell command',not any(e['links'].get('derived_from')==calls['job_output']['event_id'] for e in kinds('command')))
check('a successful command states no exit status rather than inventing zero',derived['command-output']['labels'].get('exit_code') is None and content(S,derived['command-output'])=='fixture\n')
check('unknown records are retained as unclassified',len(kinds('unclassified'))>=1 and stored(S,'UNKNOWN RAW'))
check('partial final JSON waits',not stored(S,'PARTIAL OUTPUT'))
check('native files are read-only',{str(p):p.read_bytes() for p in CFG.rglob('*') if p.is_file()}==before)
n=len(events(S));collect(C,S);check('repeated collection is idempotent',len(events(S))==n)
with P.open('ab') as f:f.write(partial_frame[-3:])
collect(C,S);check('completed final JSON is collected once',sum(content(S,e)=='PARTIAL OUTPUT' for e in native(S,'session-exact'))==1)

O,OR=project('other',R)
rollout('foreign',header('foreign',R,O)+[output('FOREIGN-SECRET')],cwd=str(R))
rollout('heuristic',header('heuristic',R)+[output('HEURISTIC-OK')],cwd=str(R))
rollout('quoted',header('quoted',OR.parent/'elsewhere')+[user(identity(C)),output('QUOTED-SECRET')],cwd=str(OR.parent/'elsewhere'))
rollout('conflict',[spliced(identity(C)+'\n'+identity(O)),user('CONFLICT-SECRET')],cwd=str(R))
rollout('oversize',[spliced('x'*70000+'\n'+identity(O)),user('OVERSIZE-SECRET')],cwd=str(R))
rollout('oversize-owned',[spliced('x'*70000),user('OVERSIZE-OWNED-CAPPED')],cwd=str(R))
# A linked file, a FIFO and a linked directory all sit where a real session would, and none may be read.
linked=T/'linked.jsonl'
linked.write_bytes(frame(rows_bytes([session_header('session-linked',str(R))]+header('linked',R,C)+[output('LINK-SECRET')])))
linkdir=CFG/'sessions/--home-forum3-.mercury--/session-linked';linkdir.mkdir(parents=True)
(linkdir/'session.jsonl.zstd').symlink_to(linked)
fifodir=CFG/'sessions/--home-forum3-.mercury--/session-fifo';fifodir.mkdir(parents=True)
os.mkfifo(fifodir/'session.jsonl.zstd')
linked_dir=CFG/'sessions/--home-forum3-.mercury--/session-linked-dir';linked_dir.symlink_to(P.parent,target_is_directory=True)
collect(C,S)
check('foreign Mercury identity wins over the same repository cwd',not stored(S,'FOREIGN-SECRET'))
check('unbound matching cwd is explicitly heuristic',any(e['labels']['binding']=='heuristic' and e['launch_id'] is None for e in native(S,'session-heuristic')))
check('a user quotation cannot bind a foreign session',not stored(S,'QUOTED-SECRET'))
check('conflicting identities and oversized incomplete headers fail closed',not stored(S,'CONFLICT-SECRET') and not stored(S,'OVERSIZE-SECRET'))
check('even an owned header beyond the fixed bound is deferred with health evidence',not stored(S,'OVERSIZE-OWNED-CAPPED') and any(e['kind']=='health' and 'oversize-owned' in str(e['labels']) for e in events(S)))
check('linked files/directories and FIFO never contribute native bytes',not stored(S,'LINK-SECRET') and len([e for e in native(S) if e['kind']=='agent-message' and content(S,e)=='HEURISTIC-OK'])==1)

# File identity is checked at actual use, not trusted from enumeration or an inode cache.
race=rollout('race',header('race',R,C)+[output('RACE-OURS')],cwd=str(R)); ready=T/'ready';release=T/'release'
proc=subprocess.Popen([str(SRC/'bin/mercury-audit'),'collect','--project',str(C)],env=dict(E,MERCURY_AUDIT_STORE=str(S),MERCURY_AUDIT_COLLECT_PAUSE=f'after-progress:{ready}:{release}'),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
for _ in range(1000):
    if ready.exists() or proc.poll() is not None:break
    time.sleep(.01)
check('race fixture reaches the source-use pause',ready.exists())
race.write_bytes(frame(rows_bytes([session_header('session-race',str(R))]+header('race',R,O)+[output('RACE-FOREIGN')])));release.touch();out,err=proc.communicate(timeout=60)
check('a same-inode foreign rewrite after enumeration is refused',proc.returncode==0 and not stored(S,'RACE-FOREIGN'),err)

# Switch from a normal shell must still snapshot the registered custom JAIHARNESS_HOME.
audit(S,'register','--project',C,'--pid',os.getpid())
append_to(P,output('PRE-OFF-BACKLOG'));audit(S,'disable',extra={'JAIHARNESS_HOME':str(T/'different-default')})
append_to(P,output('GLOBAL-OFF-SECRET'));new_off=rollout('new-off',header('new-off',R,C)+[output('NEW-OFF-SECRET')],cwd=str(R))
late=session_path('late');late.parent.mkdir(parents=True,exist_ok=True)
late.write_bytes(frame(rows_bytes([{'type':'session','version':0,'id':'session-late','createdAt':1793678895194,'cwd':str(R),'delegationDepth':0,'agentPreset':'auto'}])))
late_identity=frame(rows_bytes([dict(spliced(identity(C)),seq=0,time=1793678907546)]))
late.write_bytes(late.read_bytes()+late_identity[:-3])
audit(S,'enable',extra={'JAIHARNESS_HOME':str(T/'different-default')})
append_to(P,output('GLOBAL-ON-AFTER'));clear_hints(C);collect(C,S)
check('custom-home switching preserves the uncollected pre-off prefix',stored(S,'PRE-OFF-BACKLOG'))
check('off-period native appends and entirely new sessions never enter raw evidence',not stored(S,'GLOBAL-OFF-SECRET') and not stored(S,'NEW-OFF-SECRET'))
check('new on-period activity after enable is collected',stored(S,'GLOBAL-ON-AFTER'))
late.write_bytes(late.read_bytes()+late_identity[-3:])
append_to(late,user('LATE-UNKNOWN-PREFIX'));collect(C,S)
check('a header completed after enable cannot admit its uncertain older bytes',not stored(S,'LATE-UNKNOWN-PREFIX'))
append_to(late,output('LATE-ON-AFTER'));clear_hints(C);collect(C,S)
check('late header recovery resumes new activity durably',stored(S,'LATE-ON-AFTER'))

audit(S,'offmark','--project',C,'--action','start','--launch','env-off',extra={'MERCURY_AUDIT':'0'})
append_to(P,output('ENV-OFF-SECRET'));audit(S,'disable');audit(S,'enable');append_to(P,output('ENV-STILL-OFF-SECRET'))
audit(S,'offmark','--project',C,'--action','stop','--launch','env-off',extra={'MERCURY_AUDIT':'0'})
append_to(P,output('ENV-ON-AFTER'));clear_hints(C);collect(C,S)
check('environment-off survives an intervening global enable',not stored(S,'ENV-OFF-SECRET') and not stored(S,'ENV-STILL-OFF-SECRET') and stored(S,'ENV-ON-AFTER'))
verify(S);check('the native store still verifies after all source and policy transitions',True)

# Actual constructor: project-tree birth is not a claim that native sessions began empty.
S2=T/'creation-store'; creation_home=T/'creation-home';creation_home.mkdir();home=creation_home/'.mercury';repo=T/'existing-repo';repo.mkdir()
run(SRC/'bin/mercury-init','--layout','v2',home,extra={'HOME':str(creation_home)})
audit(S2,'disable');Q=rollout('old-at-creation',header('creation',repo)+[output('CREATION-OFF-SECRET')],cwd=str(repo));audit(S2,'enable')
run(SRC/'bin/mercury','add-project','Native project',repo,extra={'HOME':str(creation_home),'MERCURY_HOME':str(home),'MERCURY_AUDIT_STORE':str(S2)})
NC=home/'projects/native-project';collect(NC,S2)
check('real add-project excludes existing off-period repo sessions',not stored(S2,'CREATION-OFF-SECRET'))
check('real creation retains the new Mercury project record',stored(S2,'project_id: native-project'))
append_to(Q,output('CREATION-ON-AFTER'));clear_hints(NC);collect(NC,S2)
check('the created project captures later native activity',stored(S2,'CREATION-ON-AFTER'))
verify(S2);check('created-project native store verifies',True)

# A different repo attached later must not inherit the earlier repo's empty source boundary.
rebound=T/'rebound-repo';rebound.mkdir();audit(S2,'disable')
B=rollout('rebound',header('rebound',rebound)+[output('REBIND-OFF-SECRET')],cwd=str(rebound));audit(S2,'enable')
(NC/'project.md').write_text(f'protocol_version: 1\nproject_id: {NC.name}\nrepo_dir: {rebound}\n\n')
collect(NC,S2);check('repository rebinding cannot expose older native content',not stored(S2,'REBIND-OFF-SECRET'))
append_to(B,output('REBIND-ON-AFTER'));clear_hints(NC);collect(NC,S2)
check('repository rebinding resumes later native output',stored(S2,'REBIND-ON-AFTER'))

# A rewrite during the source read cannot commit either version with stale launch evidence.
RC,RR=project('read-race');RS=T/'read-race-store';RP=rollout('read-race',header('read-race',RR,RC)+[output('READ-RACE-OLD')],cwd=str(RR))
ready=T/'read-ready';release=T/'read-release'
proc=subprocess.Popen([str(SRC/'bin/mercury-audit'),'collect','--project',str(RC)],env=dict(E,MERCURY_AUDIT_STORE=str(RS),MERCURY_AUDIT_COLLECT_PAUSE=f'after-jaiharness-read:{ready}:{release}'),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
for _ in range(1000):
    if ready.exists() or proc.poll() is not None:break
    time.sleep(.01)
check('mid-read fixture reaches the captured-source pause',ready.exists())
RP.write_bytes(frame(rows_bytes([session_header('session-read-race',str(RR))]+header('read-race',RR,O)+[output('READ-RACE-FOREIGN')])));release.touch();out,err=proc.communicate(timeout=60)
check('changed native input is retried, never committed with stale binding',proc.returncode==0 and not stored(RS,'READ-RACE-OLD') and not stored(RS,'READ-RACE-FOREIGN'),err)
RP.write_bytes(frame(rows_bytes([session_header('session-read-race',str(RR))]+header('read-race',RR,RC)+[output('READ-RACE-RECOVERED')])));collect(RC,RS)
check('a stable native version collects after the race',stored(RS,'READ-RACE-RECOVERED'))

# Call/result records arriving in different passes retain their native correlation without guessing tool type.
append_to(RP,tool_call('split','bash',{'command':'printf split'}));collect(RC,RS)
append_to(RP,tool_result('split','SPLIT-RESULT'));clear_hints(RC);collect(RC,RS)
pair=[e for e in native(RS,'session-read-race') if e['kind'] in ('tool-call','tool-result') and e['links'].get('call_id')=='jaiharness-rollout:session-read-race:split']
check('call/result correlation survives separate passes and lost hints',len(pair)==2 and {e['kind'] for e in pair}=={'tool-call','tool-result'})
huge='HUGE-NATIVE-BODY-'+'x'*(1100000)
append_to(RP,output(huge),output('AFTER-HUGE-RECORD'));collect(RC,RS)
check('overlong JSONL is retained without blocking later records',stored(RS,'HUGE-NATIVE-BODY-') and stored(RS,'AFTER-HUGE-RECORD'))
verify(RS);check('chunked and raced source evidence still verifies',True)

# Unknown preexisting projects are excluded when their first observation follows an off period.
US=T/'unknown-store';audit(US,'disable');UC,UR=project('unknown');UP=rollout('unknown',header('unknown',UR,UC)+[output('UNKNOWN-OFF-SECRET')],cwd=str(UR));audit(US,'enable')
collect(UC,US);check('a project first seen after enable excludes its preexisting native data',not stored(US,'UNKNOWN-OFF-SECRET'))
append_to(UP,output('UNKNOWN-ON-AFTER'));clear_hints(UC);collect(UC,US)
check('first-observation exclusions do not disable subsequent native capture',stored(US,'UNKNOWN-ON-AFTER'))
verify(US);check('unknown-project native store verifies',True)

# A pass that runs out of budget resumes at the source it could not read. A stream ahead of the native
# session that keeps growing must not starve it: every pass would otherwise start over at the same place.
FC,FR=project('fair');FS=T/'fair-store'
(FC/'state/live').mkdir(parents=True,exist_ok=True)
# Fixed-width lines keep the budget cut off a line boundary, so the pass never ends exactly at the budget.
LINE='2026-11-04T10:00:00\t'+'z'*186+'\n'
DL=FC/'state/live/dispatch.log';DL.write_text(LINE*1000)
rollout('fair',header('fair',FR,FC)+[output('FAIR-NATIVE-EVENT')],cwd=str(FR))
passes=0
while passes<15:
    passes+=1
    with DL.open('a') as f: f.write(LINE*1000)
    collect(FC,FS,'--budget','200000')
    if stored(FS,'FAIR-NATIVE-EVENT'):break
check('a growing stream ahead of the native session does not starve it',stored(FS,'FAIR-NATIVE-EVENT'),passes)
verify(FS);check('the fairness store verifies',True)
# ---- frame shapes the current writer does not produce, but the scanner must still walk ----
# The walker is the evidence-path primitive: a mis-cut chunk is fed to zstd and the source is lost.
import struct
def hand_frame(desc, fcs, data, wd=b'\x00'):
    out = struct.pack('<I', 0xFD2FB528) + bytes([desc])
    if not (desc >> 5) & 1: out += wd
    out += fcs
    out += struct.pack('<I', (1 | (0 << 1) | (len(data) << 3)))[:3] + data
    return out
def skippable(payload, kind=0):
    return struct.pack('<I', 0x184D2A50 + kind) + struct.pack('<I', len(payload)) + payload
def hand_rows(desc, rows):
    data = rows_bytes(rows)
    flag = (desc >> 6) & 3; single = (desc >> 5) & 1
    if flag == 0: fcs = struct.pack('<B', len(data)) if single else b''
    elif flag == 1: fcs = struct.pack('<H', len(data) - 256)   # a 2-byte field holds the size minus 256
    elif flag == 2: fcs = struct.pack('<I', len(data))
    else: fcs = struct.pack('<Q', len(data))
    return hand_frame(desc, fcs, data)
def zstd_counts(p):
    for line in subprocess.run(['zstd','-l',str(p)],capture_output=True,text=True).stdout.splitlines():
        f = line.split()
        if len(f) >= 2 and f[0].isdigit() and f[1].isdigit(): return int(f[0]), int(f[1])
    return None

WC,WR=project('walk');WS=T/'walk-store'
WP=session_path('walk');WP.parent.mkdir(parents=True,exist_ok=True)
pad='W'*300
WP.write_bytes(b''.join([
    frame(rows_bytes([session_header('session-walk',str(WR))]+header('walk',WR,WC))),
    skippable(b'note',0),
    hand_rows(0x40,[output('WALK-FCS2 '+pad)]),
    skippable(b'note',0xf),
    hand_rows(0x80,[output('WALK-FCS4')]),
    hand_rows(0xc0,[output('WALK-FCS8')]),
    frame(rows_bytes([output('WALK-END')]))]))
collect(WC,WS)
frames,skips=zstd_counts(WP)
check('the scanner walks every documented frame shape, including skippable frames',
      frames-skips==5 and skips==2 and all(stored(WS,m) for m in ('WALK-FCS2','WALK-FCS4','WALK-FCS8','WALK-END')),(frames,skips))

# A frame without a content checksum has nothing after its blocks, so a cut inside the block header
# leaves no trailing bytes to notice: only an explicit completeness flag keeps it out of the walk.
def frame_nocheck(data):
    p = subprocess.run(['zstd','-c','-q','--no-check'], input=data, capture_output=True)
    if p.returncode != 0: raise AssertionError(('zstd --no-check', p.stderr, T))
    return p.stdout
# Bit 4 of the frame header descriptor is "unused": RFC 8878 says a decoder shall not interpret it, and
# zstd decodes such a frame, so the walker must not refuse it. Bit 3 is reserved and is refused.
UP=session_path('unused');UP.parent.mkdir(parents=True,exist_ok=True)
UP.write_bytes(frame(rows_bytes([session_header('session-unused',str(WR))]+header('unused',WR,WC))))
collect(WC,WS)
UP.write_bytes(UP.read_bytes()+hand_rows(0x90,[output('UNUSED-BIT-EVENT')]))
collect(WC,WS)
check('the unused frame-header bit is ignored, not refused',stored(WS,'UNUSED-BIT-EVENT'))
RP2=session_path('reserved');RP2.parent.mkdir(parents=True,exist_ok=True)
RP2.write_bytes(frame(rows_bytes([session_header('session-reserved',str(WR))]+header('reserved',WR,WC))))
collect(WC,WS)
RP2.write_bytes(RP2.read_bytes()+hand_rows(0x88,[output('RESERVED-BIT-EVENT')]))
collect(WC,WS)
check('a reserved frame-header bit is refused and reported',
      not stored(WS,'RESERVED-BIT-EVENT') and any(e['kind']=='health' and 'reserved-descriptor' in str(e['labels']) for e in events(WS)))

TP=session_path('torn');TP.parent.mkdir(parents=True,exist_ok=True)
# The torn frame sits beyond the 64 KiB admission window, so the read path (not admission) decides.
TP.write_bytes(frame(rows_bytes([session_header('session-torn',str(WR))]+header('torn',WR,WC))))
for i in range(40): append_to(TP,output('TORN-FILLER-%02d '%i+'f'*2000))
collect(WC,WS)
full=frame_nocheck(rows_bytes([output('TORN-BLOCK-HEADER')]))
TP.write_bytes(TP.read_bytes()+full[:7])
collect(WC,WS)
check('a frame torn inside its block header is not taken as complete',not stored(WS,'TORN-BLOCK-HEADER'))
TP.write_bytes(TP.read_bytes()+full[7:])
collect(WC,WS)
check('the completed frame is collected once its bytes arrive',stored(WS,'TORN-BLOCK-HEADER'))
verify(WS);check('the frame-shape store verifies',True)

# A single frame whose decoded text exceeds the cap must not freeze the session behind it.
OC,OR=project('oversize');OS=T/'oversize-store'
OP=session_path('oversize');OP.parent.mkdir(parents=True,exist_ok=True)
OP.write_bytes(frame(rows_bytes([session_header('session-oversize',str(OR))]+header('oversize',OR,OC))))
collect(OC,OS)
append_to(OP,output('OVERSIZE-BEFORE'))
append_to(OP,tool_result('big','y'*(9<<20)))
append_to(OP,output('OVERSIZE-AFTER'))
collect(OC,OS)
check('a frame larger than the decode cap does not stall the session',stored(OS,'OVERSIZE-BEFORE') and stored(OS,'OVERSIZE-AFTER'))
check('the oversized frame is reported rather than silently dropped',any(e['kind']=='health' and 'oversized session frame' in e['summary'] for e in native(OS)))
verify(OS);check('the oversize store verifies',True)

# A single frame larger than a chunk is taken whole rather than stalling the source behind it.
LC,LR=project('largeframe');LS=T/'largeframe-store'
LP=session_path('largeframe');LP.parent.mkdir(parents=True,exist_ok=True)
LP.write_bytes(frame(rows_bytes([session_header('session-largeframe',str(LR))]+header('largeframe',LR,LC))))
collect(LC,LS)
append_to(LP,output('LARGE-FRAME-BEFORE'))
append_to(LP,tool_result('big',os.urandom(2<<20).hex()))   # incompressible: the frame stays larger than a chunk
append_to(LP,output('LARGE-FRAME-AFTER'))
collect(LC,LS)
check('a compressed frame larger than a chunk is taken whole',stored(LS,'LARGE-FRAME-BEFORE') and stored(LS,'LARGE-FRAME-AFTER'))
verify(LS);check('the large-frame store verifies',True)

# A missing decoder is a named condition, never an empty session.
NC,NR=project('nozstd');NS=T/'nozstd-store'
rollout('nozstd',header('nozstd',NR,NC)+[output('NO-ZSTD-SECRET')],cwd=str(NR))
nostd=T/'bin-nozstd';nostd.mkdir()
for tool in ('bash','perl','dirname','pwd','cat','gzip','sh','env','sed','awk','grep'):
    src=shutil.which(tool)
    if src:(nostd/tool).symlink_to(src)
r=audit(NS,'collect','--project',NC,extra={'PATH':str(nostd)})
check('a missing zstd decoder fails closed and names the cause',
      r.returncode==0 and not stored(NS,'NO-ZSTD-SECRET') and any(e['kind']=='health' and 'zstd CLI is not available' in str(e['labels']) for e in events(NS)),r.stderr)

# The launcher sets JAI_HOME=<collab>/state/jaiharness-home; both that and an explicit JAI_HOME are roots.
JC,JR=project('jaihome');JS=T/'jaihome-store'
rollout('jaihome',header('jaihome',JR,JC)+[output('JAI-HOME-EVENT')],cfg=JC/'state/jaiharness-home',cwd=str(JR))
audit(JS,'collect','--project',JC,extra={'JAIHARNESS_HOME':str(T/'absent-home')})
check('the per-project JAI_HOME home is discovered without JAIHARNESS_HOME',stored(JS,'JAI-HOME-EVENT'))
JC3=T/'jaihome-env'
rollout('jaihome-env',header('jaihome-env',JR,JC)+[output('JAI-HOME-ENV-EVENT')],cfg=JC3,cwd=str(JR))
audit(JS,'collect','--project',JC,extra={'JAI_HOME':str(JC3),'JAIHARNESS_HOME':str(T/'absent-home')})
check('an explicit JAI_HOME is discovered',stored(JS,'JAI-HOME-ENV-EVENT'))
check('each home is a distinct source identity',len({e['source']['identity'] for e in native(JS)})>=2)
verify(JS);check('the multi-home store verifies',True)

# compression: 'none' writes a plain session.jsonl, which is collected identically.
PC,PR=project('plain');PS=T/'plain-store'
rollout('plain',header('plain',PR,PC)+[output('PLAIN-JSONL-EVENT')],cwd=str(PR),compress=False)
collect(PC,PS)
check('an uncompressed session.jsonl is collected identically',stored(PS,'PLAIN-JSONL-EVENT'))
verify(PS);check('the plain store verifies',True)

# A frame that straddles an audit-off boundary cannot be decoded, so it is skipped and recorded as a gap.
TC,TR=project('straddle');TS=T/'straddle-store'
TP2=session_path('straddle');TP2.parent.mkdir(parents=True,exist_ok=True)
TP2.write_bytes(frame(rows_bytes([session_header('session-straddle',str(TR))]+header('straddle',TR,TC))))
collect(TC,TS)
full=frame(rows_bytes([output('STRADDLE-OFF-SECRET')]))
TP2.write_bytes(TP2.read_bytes()+full[:7])
audit(TS,'disable')
TP2.write_bytes(TP2.read_bytes()+full[7:])
audit(TS,'enable')
append_to(TP2,output('STRADDLE-ON-AFTER'))
clear_hints(TC);collect(TC,TS)
check('a frame straddling an audit-off boundary is skipped and recorded as a gap',
      not stored(TS,'STRADDLE-OFF-SECRET') and stored(TS,'STRADDLE-ON-AFTER') and any(e['kind']=='gap' for e in native(TS)))
verify(TS);check('the straddle store verifies',True)

# The spliced inbox carries the identity line and, in a real launch, the bootstrap text. The rule is
# the same one the Claude collector applies: a Mercury delivery is a wake, not a startup document.
BC,BR=project('bootstrap');BS=T/'bootstrap-store'
BP=session_path('bootstrap');BP.parent.mkdir(parents=True,exist_ok=True)
BP.write_bytes(frame(rows_bytes([session_header('session-bootstrap',str(BR)),
    spliced('You are jaiharness in the Mercury collaboration. Follow STARTUP.md.'),
    spliced(identity(BC)), user('BOOTSTRAP-INPUT')])))
collect(BC,BS)
check('a spliced Mercury bootstrap is a wake, not a startup document',
      any(content(BS,e).startswith('You are jaiharness in the Mercury collaboration.') for e in native(BS) if e['kind']=='mercury-wake')
      and any(content(BS,e)==identity(BC) for e in native(BS) if e['kind']=='startup-doc'))
verify(BS);check('the bootstrap store verifies',True)

print(f'{passed} passed, 0 failed',flush=True)
shutil.rmtree(T)
