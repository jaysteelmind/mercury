# 2026-10-05 — protocol_version: 1
# Audit phase 2: the Claude Code transcript collector (packaging/audit/collect.pl, parser "claude"). Synthetic
# transcripts in a private CLAUDE_CONFIG_DIR; private homes and stores; no agent CLIs.
import gzip, hashlib, json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

src = Path(sys.argv[1]); audit_bin = src / 'bin/mercury-audit'; store_pl = src / 'packaging/audit/store.pl'; lib = src / 'bin/mercury-audit-journal.sh'
passed = 0
def check(name, ok, detail=''):
    global passed
    if not ok: raise AssertionError(name + ': ' + str(detail)[:1500])
    passed += 1; print('PASS ' + name)

tmp = Path(tempfile.mkdtemp(prefix='mercury-audit-claude-')); os.chmod(tmp, 0o700)
HOME = tmp / 'h'; HOME.mkdir(mode=0o700); CFG = tmp / 'claude-config'
def env(**kw):
    e = {'HOME': str(HOME), 'PATH': os.environ['PATH'], 'LANG': 'C.UTF-8', 'CLAUDE_CONFIG_DIR': str(CFG)}; e.update(kw); return e
def enc(p): return str(p).replace('/', '-').replace('.', '-')
def project(name, repo=None):
    c = tmp / 'home' / 'projects' / name; (c / 'state/live').mkdir(parents=True)
    repo = repo or (tmp / 'repos' / name); repo.mkdir(parents=True, exist_ok=True)
    (c / 'project.md').write_text('protocol_version: 1\nrecord: project\nproject_id: %s\nrepo_dir: %s\n\n# body\n' % (name, repo))
    d = CFG / 'projects' / enc(repo); d.mkdir(parents=True, exist_ok=True)
    return c, repo, d
def collect(c, store, **kw):
    p = subprocess.run([str(audit_bin), 'collect', '--project', str(c)], capture_output=True, text=True, env=env(MERCURY_AUDIT_STORE=str(store), **kw), timeout=300)
    return p.returncode, p.stdout, p.stderr
def aud(store, *a): return subprocess.run([str(audit_bin), *map(str, a)], env=env(MERCURY_AUDIT_STORE=str(store)), capture_output=True, text=True, check=True)
def events(store):
    out = []
    for f in sorted((store / 'events').rglob('*.ndjson*')):
        data = gzip.decompress(f.read_bytes()) if f.suffix == '.gz' else f.read_bytes()
        out += [json.loads(l) for l in data.decode().splitlines() if l]
    return out
def tev(store, sid=None): return [e for e in events(store) if e['source']['kind'] == 'claude-jsonl' and (sid is None or e['session_id'] == sid)]
def content(store, e):
    if e['content']['complete_inline']: return (e['content']['inline'] or '').encode()
    b = e['content']['blob'][7:]; return gzip.decompress((store / 'blobs/sha256' / b[:2] / (b + '.gz')).read_bytes())
def raw_all(store): return b''.join(gzip.decompress(f.read_bytes()) for d in ('raw', 'blobs') for f in (store / d).rglob('*.gz'))
def verify(store): p = subprocess.run(['perl', str(store_pl), 'verify', str(store)], capture_output=True, text=True, env=env()); return p.returncode, p.stdout + p.stderr
def rec(t, **kw):
    r = {'type': t, 'timestamp': '2026-10-05T10:00:00.000Z', 'sessionId': kw.pop('sid', 's'), 'cwd': kw.pop('cwd', None), 'version': '2.0.0'}; r.update(kw); return r
def write(path, records, partial=None):
    with open(path, 'a') as f:
        for r in records: f.write(json.dumps(r) + '\n')
        if partial: f.write(partial)

C, REPO, D = project('p1'); S = tmp / 'store'
SID = '11111111-1111-1111-1111-111111111111'
(C / 'state/conversations.tsv').write_text('# mercury conversations v1: native_id\tagent\tproject_id\tcollab\tlaunch_id\tcreated\n%s\tclaude-code\tp1\t%s\tl-exact\t2026-10-05T09:59:00Z\n' % (SID, C))
delivered = 'Please review the freeze now (a Mercury wake).'
subprocess.run(['bash', '-c', '. "$1"; audit_journal "$2" mercury-wake --content "$3" outcome=delivered wake_target=claude-code', '_', str(lib), str(C), delivered], env=env(), check=True)
T = D / (SID + '.jsonl'); cwd = str(REPO)
write(T, [
    rec('user', sid=SID, cwd=cwd, message={'role': 'user', 'content': 'Build the feature, please.'}, origin={'kind': 'human'}, promptSource='typed'),
    rec('user', sid=SID, cwd=cwd, message={'role': 'user', 'content': delivered}, origin={'kind': 'human'}, promptSource='typed'),
    rec('user', sid=SID, cwd=cwd, message={'role': 'user', 'content': 'Mercury wake: read /x/inbox/w.md and follow it only if still applicable.'}, origin={'kind': 'human'}, promptSource='typed'),
    rec('user', sid=SID, cwd=cwd, message={'role': 'user', 'content': '<task-notification>done</task-notification>'}, origin={'kind': 'task-notification'}, promptSource='system'),
    rec('assistant', sid=SID, cwd=cwd, message={'role': 'assistant', 'content': [
        {'type': 'thinking', 'thinking': 'I should read the file first.', 'signature': 'x'},
        {'type': 'thinking', 'thinking': '', 'signature': 'opaque'},
        {'type': 'redacted_thinking', 'data': 'zzz'},
        {'type': 'text', 'text': 'Reading the file now.'},
        {'type': 'tool_use', 'id': 'toolu_bash1', 'name': 'Bash', 'input': {'command': 'ls -la', 'description': 'list'}},
        {'type': 'tool_use', 'id': 'toolu_read1', 'name': 'Read', 'input': {'file_path': '/r/a.txt'}},
        {'type': 'tool_use', 'id': 'toolu_write1', 'name': 'Write', 'input': {'file_path': '/r/b.txt', 'content': 'B'}},
        {'type': 'tool_use', 'id': 'toolu_edit1', 'name': 'Edit', 'input': {'file_path': '/r/b.txt', 'old_string': 'B', 'new_string': 'C'}},
        {'type': 'tool_use', 'id': 'toolu_grep1', 'name': 'Grep', 'input': {'pattern': 'needle'}},
        {'type': 'tool_use', 'id': 'toolu_web1', 'name': 'WebFetch', 'input': {'url': 'https://example.org/x', 'prompt': 'p'}},
        {'type': 'tool_use', 'id': 'toolu_task1', 'name': 'Agent', 'input': {'prompt': 'sub task'}},
        {'type': 'tool_use', 'id': 'toolu_other1', 'name': 'TodoWrite', 'input': {'todos': []}}]}),
    rec('user', sid=SID, cwd=cwd, message={'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': 'toolu_bash1', 'content': 'total 0'}]}, toolUseResult={'stdout': 'total 0\n', 'stderr': '', 'exitCode': 0}),
    rec('user', sid=SID, cwd=cwd, message={'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': 'toolu_read1', 'content': [{'type': 'text', 'text': 'file body'}]}]}),
    rec('system', sid=SID, cwd=cwd, subtype='informational', content='compacted'),
    {'type': 'file-history-snapshot', 'snapshot': {}},
], partial='{"type":"assistant","timestamp":"2026-10-05T10:01:00.000Z","message":{"content":[{"type":"text","text":"not yet complete')
before_bytes = {p: p.read_bytes() for p in CFG.rglob('*') if p.is_file()}
rc, out, err = collect(C, S)
check('a pass over the project\'s transcripts succeeds', rc == 0, err)
rc, v = verify(S); check('every transcript event validates; the store verifies', rc == 0, v)
ev = tev(S, SID); kinds = [e['kind'] for e in ev]
def one(kind, **lab):
    m = [e for e in ev if e['kind'] == kind and all(e['labels'].get(k) == v for k, v in lab.items())]
    return m
check('a typed human prompt is an operator-prompt (actor operator)', [content(S, e) for e in one('operator-prompt')] == [b'Build the feature, please.'] and one('operator-prompt')[0]['actor'] == 'operator', kinds)
mw = [content(S, e) for e in one('mercury-wake')]
check('a typed prompt that is a journaled Mercury delivery is a mercury-wake, not the Operator', delivered.encode() in mw, mw)
check('the Mercury wake-line form is a mercury-wake too', any(c.startswith(b'Mercury wake: read ') for c in mw), mw)
check('a task notification is agent-input', [content(S, e) for e in one('agent-input')][:1] == [b'<task-notification>done</task-notification>'], kinds)
r = one('agent-reasoning')
check('reasoning: plain text kept, an empty signed block is encrypted, a redacted block is redacted (nothing inferred)', [e['labels']['reasoning_exposure'] for e in r] == ['plain', 'encrypted', 'redacted']
      and content(S, r[0]) == b'I should read the file first.' and r[1]['content']['bytes'] == 0 and r[2]['content']['bytes'] == 0, [e['labels'] for e in r])
check('assistant text is an agent-message (actor claude-code)', [content(S, e) for e in one('agent-message')] == [b'Reading the file now.'] and one('agent-message')[0]['actor'] == 'claude-code')
calls = {e['labels']['tool']: e for e in one('tool-call')}
check('every tool use is a tool-call with its tool name', sorted(calls) == sorted(['Bash', 'Read', 'Write', 'Edit', 'Grep', 'WebFetch', 'Agent', 'TodoWrite']), sorted(calls))
der = {e['kind']: e for e in ev if 'derived_from' in e['links']}
check('derived kinds: command, file-read, file-write, file-edit, search, web-fetch, subagent, command-output', sorted(der) == sorted(['command', 'file-read', 'file-write', 'file-edit', 'search', 'web-fetch', 'subagent', 'command-output']), sorted(der))
check('a derived event links to its generic event (derived_from resolves to that tool-call)', der['command']['links']['derived_from'] == calls['Bash']['event_id'] and content(S, der['command']) == b'ls -la' and der['command']['labels']['cwd'] == cwd, der['command'])
check('derived labels: paths, pattern, url', der['file-read']['labels']['path'] == '/r/a.txt' and der['file-edit']['labels']['path'] == '/r/b.txt' and der['search']['labels']['pattern'] == 'needle' and der['web-fetch']['labels']['url'] == 'https://example.org/x', [der[k]['labels'] for k in ('file-read', 'search', 'web-fetch')])
res = one('tool-result')
co = der['command-output']
check('tool results are tool-results; a Bash result also gives a command-output with its exit code', len(res) == 2 and co['labels'].get('exit_code') == 0 and content(S, co) == b'total 0\n' and co['links']['derived_from'] in {e['event_id'] for e in res}, [e['labels'] for e in res])
check('discriminators follow the contract (call=, result=, #derived=)', {e['source']['discriminator'] for e in ev} >= {'call=toolu_bash1', 'call=toolu_bash1#derived=command', 'result=toolu_bash1', 'result=toolu_bash1#derived=command-output'})
check('other records are unclassified, never dropped', len(one('unclassified')) >= 2, kinds)
check('exact binding from the conversation ledger: launch id and session id', all(e['labels']['binding'] == 'exact' and e['launch_id'] == 'l-exact' and e['session_id'] == SID for e in ev))
check('the partial last line waits', not any(b'not yet complete' in content(S, e) for e in ev))
check('the agent folder is never written', {p: p.read_bytes() for p in CFG.rglob('*') if p.is_file()} == before_bytes)
n = len(events(S)); collect(C, S)
check('re-collection adds nothing', len(events(S)) == n)
with open(T, 'a') as f: f.write('"}]}}\n')
collect(C, S)
check('the completed line is collected once', sum(1 for e in tev(S, SID) if e['kind'] == 'agent-message') == 2)
# binding: heuristic and unmatched; other projects never opened
H2 = '22222222-2222-2222-2222-222222222222'; U2 = '33333333-3333-3333-3333-333333333333'
write(D / (H2 + '.jsonl'), [rec('user', sid=H2, cwd=cwd, message={'role': 'user', 'content': 'heuristic prompt'}, origin={'kind': 'human'}, promptSource='typed')])
write(D / (U2 + '.jsonl'), [rec('user', sid=U2, cwd='/elsewhere', message={'role': 'user', 'content': 'unmatched prompt'}, origin={'kind': 'human'}, promptSource='typed')])
O, OREPO, OD = project('other'); write(OD / 'secret.jsonl', [rec('user', sid='o', cwd=str(OREPO), message={'role': 'user', 'content': 'OTHER-PROJECT-SECRET'}, origin={'kind': 'human'}, promptSource='typed')])
collect(C, S)
check('a session working in the project\'s repo without a ledger entry is heuristic, with no launch id', all(e['labels']['binding'] == 'heuristic' and e['launch_id'] is None for e in tev(S, H2)) and tev(S, H2))
check('a session in the project\'s folder working elsewhere is unmatched, never attached', all(e['labels']['binding'] == 'unmatched' and e['launch_id'] is None for e in tev(S, U2)) and tev(S, U2))
check('another project\'s transcript folder is never opened', b'OTHER-PROJECT-SECRET' not in raw_all(S))
# safety: a linked transcript is unsafe, never read
outside = tmp / 'outside.jsonl'; outside.write_text(json.dumps(rec('user', message={'role': 'user', 'content': 'LINKED-SECRET'})) + '\n')
(D / '44444444-4444-4444-4444-444444444444.jsonl').symlink_to(outside)
collect(C, S)
check('a linked transcript is never read', b'LINKED-SECRET' not in raw_all(S))
# the off policy covers transcripts
aud(S, 'register', '--project', C, '--pid', os.getpid())
aud(S, 'disable'); write(T, [rec('user', sid=SID, cwd=cwd, message={'role': 'user', 'content': 'OFF-PERIOD-PROMPT'}, origin={'kind': 'human'}, promptSource='typed')])
aud(S, 'enable'); write(T, [rec('user', sid=SID, cwd=cwd, message={'role': 'user', 'content': 'after enable prompt'}, origin={'kind': 'human'}, promptSource='typed')])
collect(C, S)
check('a transcript written while audit is off is never collected; what follows the enable is', b'OFF-PERIOD-PROMPT' not in raw_all(S) and any(content(S, e) == b'after enable prompt' for e in tev(S, SID)))
rc, v = verify(S); check('the store verifies at the end', rc == 0, v)
# the launcher journals both launch prompts before handing them to the agents
launcher = (src / 'bin/mercury').read_text()
# Check actual ordering on both seats, independent of branch length.
dispatches = list(re.finditer(r'(?m)^[ \t]*(?:launch_\w+_pane|submit_pane_command) "\$(CLAUDE|CODEX)_PANE"', launcher))
check('all three dispatch paths per seat are covered',
      sorted(m[1] for m in dispatches) == ['CLAUDE'] * 3 + ['CODEX'] * 3)
before_dispatch = launcher[launcher.index('tmux select-pane -t "$LIVE_PANE" -T mercury-live'):dispatches[0].start()]
for prompt, target in [('P_CLAUDE', 'LEFT_AGENT'), ('P_CODEX', 'RIGHT_AGENT')]:
    expected = f'audit_journal "$COLLAB" mercury-wake --content "${prompt}" outcome=launch-prompt wake_target="${target}"'
    check(f'journal {prompt} before any agent dispatch', expected in before_dispatch.splitlines())
wd = (C / 'state/audit/wake-digests').read_text().split()
check('a journaled delivery is listed by its content digest for the collector', hashlib.sha256(delivered.encode()).hexdigest() in wd, wd)
print(str(passed) + ' passed, 0 failed')
shutil.rmtree(tmp, ignore_errors=True)
