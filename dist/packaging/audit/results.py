#!/usr/bin/env python3
# 2026-10-06 — protocol_version: 1
# Versioned read projections. The caller pins/verifies the store; original evidence is never edited.
import json
import re
import shlex
from collections import Counter, defaultdict
import tasks

VERSION = 'check-review-v2'
STATUSES = {'attempted', 'observed', 'verified', 'claimed', 'conflicting'}
OUTCOMES = {'passed', 'failed', 'warnings', 'unknown', 'incomplete'}
DISPOSITIONS = {'open', 'accepted', 'rejected', 'deferred', 'resolved'}
VERDICTS = {'accepted', 'needs-revision', 'rejected', 'needs-validation', 'comment', 'in-progress'}


def decode(text):
    def unique(pairs):
        out = {}
        for k, v in pairs:
            if k in out:
                raise ValueError('duplicate field ' + k)
            out[k] = v
        return out
    def constant(value): raise ValueError('non-finite JSON number')
    try:
        value = json.loads(text, object_pairs_hook=unique, parse_constant=constant)
        pending = [value]
        while pending:
            item = pending.pop()
            if isinstance(item, str): item.encode('utf-8')
            elif isinstance(item, dict): pending.extend(item); pending.extend(item.values())
            elif isinstance(item, list): pending.extend(item)
        return value
    except (UnicodeError, RecursionError) as ex:
        raise ValueError('unsupported JSON text or nesting') from ex


def number(v):
    if type(v) is int and abs(v) < 2**31:
        return v
    if isinstance(v, str) and re.fullmatch(r'-?[0-9]{1,9}', v):
        return int(v)
    return None


def invocation(command):
    """Recognize one direct invocation, never shell evaluation, echo, cat or opaque wrappers."""
    if not isinstance(command, str) or re.search(r'[;&|<>$`()\n\r]', command):
        return None
    try:
        args = shlex.split(command)
    except ValueError:
        return None
    if args and args[0] == 'env':
        args = args[1:]
        while len(args) >= 2 and args[0] == '-u' and re.fullmatch('[A-Za-z_][A-Za-z0-9_]*', args[1]):
            args = args[2:]
    while args and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*=[^\n]*', args[0]):
        args = args[1:]
    if not args:
        return None
    if args[0].rsplit('/', 1)[-1] in ('bash', 'sh'):
        args = args[1:]
        if not args or args[0].startswith('-'):
            return None
    name = args[0].rsplit('/', 1)[-1]
    if re.fullmatch(r'mercury-[A-Za-z0-9_-]+\.test\.sh', name):
        return ('mercury-suite', name, 'exact-format')
    if name == 'mercury' and len(args) > 1:
        name, args = 'mercury-' + args[1], args[1:]
    if name == 'mercury-package' and len(args) > 1 and args[1] == 'build':
        return ('mercury-build', 'build', 'exact-format')
    if name in ('mercury-doctor', 'mercury-verify', 'mercury-check'):
        return ('mercury-doctor' if name.endswith('doctor') else 'mercury-verify', name, 'exact-format')
    if name in ('mercury-audit', 'mercury-memory') and len(args) > 1 and args[1] == 'verify':
        return (name + '-verify', name + ' verify', 'exact-format')
    if name in ('pytest', 'py.test') or (name in ('python', 'python3') and args[1:3] == ['-m', 'pytest']):
        return ('generic-suite', 'pytest', 'pattern')
    if name in ('python', 'python3', 'perl') and len(args) > 1 and re.search(r'mutat|mutant', args[1]):
        return ('mutation', args[1].rsplit('/', 1)[-1], 'pattern')
    return None


def summaries(text):
    """Counts are runner reports, never totals synthesized by adding nested suite footers."""
    lines = re.sub(r'\x1b\[[0-9;]*m', '', text.replace('\r\n', '\n')).splitlines()
    out = []
    for n, line in enumerate(lines):
        m = re.fullmatch(r'(?:== )?(?:[A-Za-z0-9_. -]{1,100}: )?([0-9]{1,18}) passed, ([0-9]{1,18}) failed(?:, ([0-9]{1,18}) skipped)?(?: ==)?', line)
        if m:
            out.append(dict(format='suite', line=n + 1, counts=dict(passed=int(m[1]), failed=int(m[2]), skipped=int(m[3] or 0))))
            continue
        m = re.fullmatch(r'=+ ([0-9A-Za-z ,]+) in [0-9.]+s =+', line)
        if m:
            parts = m[1].split(', '); counts = dict(passed=0, failed=0, skipped=0)
            valid = True
            for part in parts:
                mm = re.fullmatch(r'([0-9]{1,18}) (passed|failed|skipped)', part)
                if not mm:
                    valid = False; break
                counts[mm[2]] += int(mm[1])
            if valid:
                out.append(dict(format='generic-suite', line=n + 1, counts=counts))
    return out, lines


def parse_output(text, family=None):
    sums, lines = summaries(text)
    nonempty = [l for l in lines if l]
    result = dict(summaries=sums, counts=None, outcome='unknown', complete=False, conflict=False)
    last = nonempty[-1] if nonempty else ''
    m = re.fullmatch(r"verified ([0-9]{1,18}) events in ([0-9]{1,18}) segments \(self-consistency against the store's own records\)", last)
    if m and family in (None, 'mercury-audit-verify'):
        counts = dict(events=int(m[1]), segments=int(m[2]))
        result.update(counts=counts, summaries=[dict(format='audit-verify', counts=counts)], outcome='passed', complete=True)
        return result
    if family == 'mercury-memory-verify':
        facts = [re.fullmatch(r'ok: memory facts=([0-9]{1,18})', l) for l in lines]
        facts = [m for m in facts if m]
        if len(facts) == 1 and last == 'ok: generated active memory valid':
            counts = dict(facts=int(facts[0][1]))
            result.update(counts=counts, summaries=[dict(format='memory-verify', counts=counts)], outcome='passed', complete=True)
        return result
    if family == 'mercury-build' or any(l.startswith('SMOKE_START step=') for l in lines):
        starts, dones = [], []
        for l in lines:
            m = re.fullmatch(r'SMOKE_START step=(\S+) log=.+', l)
            if m: starts.append(m[1])
            m = re.fullmatch(r'SMOKE_DONE step=(\S+) status=([0-9]{1,18}) elapsed_seconds=([0-9]{1,18})', l)
            if m: dones.append((m[1], int(m[2])))
        footer = nonempty[-1] if nonempty else ''
        if starts or dones or footer in ('BUILD PASS', 'BUILD FAIL'):
            unique = len(starts) == len(set(starts)) and len(dones) == len({d[0] for d in dones})
            match = starts == [d[0] for d in dones]
            counts = dict(passed=sum(code == 0 for _, code in dones), failed=sum(code != 0 for _, code in dones), skipped=0)
            result.update(counts=counts, summaries=[dict(format='build-gates', counts=counts, gates=[dict(name=n, exit_code=c) for n,c in dones])],
                          complete=bool(starts) and unique and match and footer in ('BUILD PASS', 'BUILD FAIL'),
                          conflict=not unique or (footer == 'BUILD PASS' and counts['failed'] > 0),
                          outcome='passed' if footer == 'BUILD PASS' else 'failed' if footer == 'BUILD FAIL' else 'unknown')
            return result
    if family == 'mercury-doctor':
        found = [re.fullmatch(r'SUMMARY doctor pass=([0-9]{1,18}) warn=([0-9]{1,18}) fail=([0-9]{1,18}) .+', l) for l in lines]
        found = [m for m in found if m]
        if len(found) == 1:
            m = found[0]; counts = dict(passed=int(m[1]), warnings=int(m[2]), failed=int(m[3]), skipped=0)
            observed = Counter(l.split(' ', 1)[0] for l in lines if re.match(r'^(PASS|WARN|FAIL) ', l))
            result.update(counts=counts, summaries=[dict(format='doctor', counts=counts)], complete=bool(nonempty) and nonempty[-1].startswith('SUMMARY doctor '),
                          conflict=any(observed[k] != counts[v] for k,v in [('PASS','passed'),('WARN','warnings'),('FAIL','failed')]),
                          outcome='failed' if counts['failed'] else 'warnings' if counts['warnings'] else 'passed')
        return result
    if family == 'mercury-verify':
        m = re.fullmatch(r'Mercury .+ verification (passed|failed: ([0-9]{1,18}) issue\(s\)) \(profile=[^\n]+\)\.', nonempty[-1] if nonempty else '')
        if m:
            failed = int(m[2] or 0)
            result.update(counts=dict(passed=sum(l.startswith('ok: ') for l in lines), failed=failed, skipped=0),
                          outcome='failed' if m[2] else 'passed', complete=True,
                          conflict=sum(l.startswith('FAIL: ') for l in lines) != failed)
            result['summaries'] = [dict(format='verify', counts=result['counts'])]
        return result
    mutants = []
    for l in lines:
        try: obj = decode(l)
        except ValueError: continue
        if isinstance(obj, dict) and isinstance(obj.get('name'), str) and type(obj.get('caught')) is bool and number(obj.get('rc')) is not None:
            mutants.append(obj)
    if mutants:
        counts = dict(caught=sum(m['caught'] for m in mutants), escaped=sum(not m['caught'] for m in mutants))
        result.update(counts=counts, summaries=[dict(format='mutation', counts=counts)], outcome='failed' if counts['escaped'] else 'passed', complete=True,
                      conflict=len(mutants) != len({m['name'] for m in mutants}))
        return result
    if len(sums) == 1:
        s = sums[0]; counts = s['counts']; observed = Counter(l.split(' ', 1)[0] for l in lines if re.match(r'^(PASS|FAIL|SKIP) ', l))
        conflict = bool(observed) and (observed['PASS'] != counts['passed'] or observed['FAIL'] != counts['failed'] or observed['SKIP'] != counts['skipped'])
        result.update(counts=counts, outcome='failed' if counts['failed'] else 'passed', complete=s['line'] == len(lines) or (bool(nonempty) and lines[s['line']-1] == nonempty[-1]), conflict=conflict)
    return result


def wrapper_text(value, depth=0):
    """Retain searchable reports from opaque tool wrappers without trusting their claimed exit."""
    if depth > 6: return ''
    if isinstance(value, str):
        try: parsed = decode(value)
        except ValueError: return value
        if isinstance(parsed, (dict,list)): return wrapper_text(parsed, depth+1)
        return value
    if isinstance(value, list): return '\n'.join(wrapper_text(x,depth+1) for x in value)
    if isinstance(value, dict):
        if isinstance(value.get('output'), str): return value['output']
        if value.get('type') == 'text' and isinstance(value.get('text'), str): return wrapper_text(value['text'],depth+1)
        if isinstance(value.get('content'), list): return wrapper_text(value['content'],depth+1)
    return ''


def result_payload(e, raw_record, text, native_execution=True):
    """Separate the native execution envelope from stdout; output text cannot override its exit."""
    partial = False; pid = None; code = None
    if not native_execution:
        return dict(text=wrapper_text(text), code=None, pid=None, partial=True)
    if e['source']['kind'] == 'claude-jsonl':
        tu = raw_record.get('toolUseResult')
        blocks = raw_record.get('message', {}).get('content', [])
        matches = [b for b in blocks if isinstance(b, dict) and b.get('type') == 'tool_result'] if isinstance(blocks, list) else []
        if isinstance(tu, dict) and len(matches) == 1 and isinstance(tu.get('stdout'), str):
            text = tu['stdout'] + (tu.get('stderr') if isinstance(tu.get('stderr'), str) else '')
            code = number(tu.get('exitCode')); partial = bool(tu.get('interrupted') or tu.get('truncated'))
    else:
        try: obj = decode(text)
        except ValueError: obj = None
        if isinstance(obj, dict) and isinstance(obj.get('output'), str):
            text = obj['output']; code = number(obj.get('exit_code')); pid = number(obj.get('session_id'))
            partial = bool(obj.get('truncated') or obj.get('interrupted')) or (type(obj.get('original_token_count')) is int and type(obj.get('output_tokens')) is int and obj['original_token_count'] > obj['output_tokens'])
        else:
            m = re.fullmatch(r'Chunk ID: [^\n]*\n.{0,2048}?\nProcess exited with code (-?[0-9]+)\nFinal output:\n(.*)', text, re.S)
            if m: code, text = number(m[1]), m[2]
            else:
                m = re.fullmatch(r'Chunk ID: [^\n]*\n.{0,2048}?\nProcess running with session ID ([0-9]+)\n(?:Final output|Output):\n(.*)', text, re.S)
                if m: pid, text = number(m[1]), m[2]
    if re.search(r'(?m)^Warning: truncated output|^.{0,40}[0-9]+ tokens truncated', text): partial = True
    if '\r' in text.replace('\r\n', '') or '\x1b' in re.sub(r'\x1b\[[0-9;]*m', '', text): partial = True
    return dict(text=text, code=code, pid=pid, partial=partial)


MEMBERS = None   # the Membership of the snapshot being resolved (set by resolve)


def base(e, attribution, rid):
    return dict(version=VERSION, id=rid, event_id=e['event_id'], seq=e['seq'], home=e['home'], project_id=e['project_id'],
                task=attribution.get(e['event_id'], tasks.answer()), actor=MEMBERS.actor(e) if MEMBERS else e['actor'], ts=e['ts'] or e['ingested'], evidence=[e['event_id']])


def visible_lines(text):
    fence = None
    for n, line in enumerate(text.splitlines(), 1):
        m = re.match(r'^\s*(`{3,}|~{3,})', line)
        if m:
            token = m[1]
            if fence is None: fence = token[0], len(token)
            elif token[0] == fence[0] and len(token) >= fence[1]: fence = None
            continue
        if fence is None and not re.match(r'^\s*(>|    |\t)', line):
            yield n, line


def review_blocks(text):
    # An embedded example inside a longer/other fence is data, not a review declaration.
    fence = None; body = None; out = []
    for line in text.splitlines():
        m = re.match(r'^ {0,3}(`{3,}|~{3,})(.*)$', line)
        if fence is None:
            if m:
                fence = m[1][0], len(m[1])
                body = [] if line.rstrip() == '```mercury-review' else None
        elif m and m[1][0] == fence[0] and len(m[1]) >= fence[1] and not m[2].strip():
            if body is not None: out.append('\n'.join(body))
            fence = None; body = None
        elif body is not None:
            body.append(line)
    if body is not None: out.append(None)  # a recognized but unfinished record is explicitly invalid
    return out


def review_rows(e, text, attribution):
    path = e['labels'].get('path', '')
    if MEMBERS and MEMBERS.after(e):
        # v2: the complete participant id that begins the file name, committed by the collector with its proof.
        m = re.search(r'/([a-z][a-z0-9-]{0,39})\.[^/]*\Z', path)
        author = m[1] if m and e['labels'].get('participant') == m[1] and e['labels'].get('participant_evidence') == 'path' and MEMBERS.ok(e, m[1]) else None
    else:   # v1 (records before the participant vocabulary boundary)
        path_author = re.search(r'/(codex|claude-code)[._-]', path)
        author = path_author[1] if path_author else None
    rows = []
    def add(kind, data, tag):
        row = base(e, attribution, e['event_id'] + ':' + tag)
        row.update(record=kind, author=author, author_basis='path' if author else 'unknown', review_id=path, state='recorded', verification='reported')
        row.update(data); rows.append(row)
    blocks = review_blocks(text)
    if blocks:
        for n, b in enumerate(blocks):
            try:
                if b is None: raise ValueError('unterminated review block')
                obj = decode(b)
                if not isinstance(obj, dict) or obj.get('schema') != 'mercury-review-v1' or not tasks.task_id(obj.get('review_id')):
                    raise ValueError('invalid review schema or id')
                if set(obj) - {'schema','review_id','author','verdict','findings','dispositions','supersedes'}: raise ValueError('unsupported review fields')
                who = obj.get('author')
                if not isinstance(who, str) or not re.fullmatch(r'[^\x00-\x1f\x7f]{1,128}', who): raise ValueError('missing or invalid author')
                if author and author != who: raise ValueError('declared author conflicts with document path')
                if obj.get('verdict') not in VERDICTS: raise ValueError('invalid verdict')
                findings, dispositions, supersedes = obj.get('findings', []), obj.get('dispositions', []), obj.get('supersedes', [])
                if not all(isinstance(v, list) for v in (findings, dispositions, supersedes)): raise ValueError('review lists required')
                if not all(tasks.task_id(v) for v in supersedes) or obj['review_id'] in supersedes: raise ValueError('invalid supersession')
                seen = set()
                for f in findings:
                    if not isinstance(f, dict) or not tasks.task_id(f.get('id')) or f['id'] in seen or f.get('severity') not in ('P0','P1','P2','P3','note') or not isinstance(f.get('title'), str) or not f['title'].strip(): raise ValueError('invalid or duplicate finding')
                    if set(f) - {'id','severity','title'}: raise ValueError('unsupported finding fields')
                    seen.add(f['id'])
                for d in dispositions:
                    if not isinstance(d, dict) or not tasks.task_id(d.get('review_id')) or not tasks.task_id(d.get('finding_id')) or d.get('action') not in DISPOSITIONS or not isinstance(d.get('reason'), str): raise ValueError('invalid disposition')
                    if set(d) - {'review_id','finding_id','action','reason'}: raise ValueError('unsupported disposition fields')
                if MEMBERS and MEMBERS.after(e) and not MEMBERS.ok(e, who):
                    # v2: a declared author is a claim; without committed roster proof it is not attribution.
                    common = dict(author=None, author_basis='unproven', declared_author=who, review_id=obj['review_id'])
                else:
                    common = dict(author=who, author_basis='declared', review_id=obj['review_id'])
                add('review', dict(common, verdict=obj['verdict'], supersedes=supersedes), str(n)+':review')
                for i, f in enumerate(findings): add('finding', dict(common, finding_id=f['id'], severity=f['severity'], title=f['title']), str(n)+':finding:'+str(i))
                for i, d in enumerate(dispositions): add('disposition', dict(common, finding_id=d['finding_id'], target_review=d['review_id'], action=d['action'], reason=d['reason'], relation='unresolved'), str(n)+':disposition:'+str(i))
            except (ValueError, TypeError) as ex:
                add('invalid-review', dict(state='invalid', reason=str(ex)), str(n)+':invalid')
        return rows
    # Legacy forms are strict heading/header grammars, not an NLP verdict inferred from prose.
    header = tasks.headers(text)
    statuses = header.get('status', [])
    for value in header.get('task_id', []):
        m = re.search(r' · status: \*\*([a-z-]+)\*\*', value)
        if m: statuses.append(m[1])
    if len(statuses) == 1 and statuses[0] in VERDICTS:
        add('review', dict(verdict=statuses[0], supersedes=[]), 'legacy-review')
    for n, line in visible_lines(text):
        m = re.fullmatch(r'#{2,4} ([A-Z][A-Z0-9_-]{0,63}) (?:—|-) (P[0-3]): (.+)', line)
        if m:
            add('finding', dict(finding_id=m[1], severity=m[2], title=m[3]), 'finding:'+str(n)); continue
        m = re.fullmatch(r'#{2,4} ([A-Z][A-Z0-9_-]{0,63}) disposition: (accepted|rejected|deferred|resolved)(?: and (implemented))?', line)
        if m:
            add('disposition', dict(finding_id=m[1], action=m[2], implementation_claim=bool(m[3]), target_review=None, reason=line, relation='unresolved'), 'disposition:'+str(n))
    return rows


def cycle_nodes(edges):
    # Iterative Kosaraju traversal is O(vertices + edges), including branching acyclic histories.
    nodes = set(edges); reverse = defaultdict(list)
    for a, targets in edges.items():
        for b in targets: nodes.add(b); reverse[b].append(a)
    seen = set(); order = []
    for start in sorted(nodes, key=repr):
        stack = [(start, False)]
        while stack:
            node, finished = stack.pop()
            if finished: order.append(node); continue
            if node in seen: continue
            seen.add(node); stack.append((node, True))
            stack.extend((target, False) for target in edges.get(node, []))
    seen = set(); cyclic = set()
    for start in reversed(order):
        if start in seen: continue
        members = set(); stack = [start]; seen.add(start)
        while stack:
            node = stack.pop(); members.add(node)
            for target in reverse.get(node, []):
                if target not in seen: seen.add(target); stack.append(target)
        if len(members) > 1 or start in edges.get(start, []): cyclic.update(members)
    return cyclic


def resolve(store, attribution):
    global MEMBERS
    groups = defaultdict(list); checks = []; reviews = []; last = None; raw_rows = []
    MEMBERS = tasks.Membership()
    for key in store.segments():
        for _, _, e in store.lines(key):
            kind, sk = e['kind'], e['source']['kind']
            if kind in ('roster', 'vocabulary'):
                MEMBERS.observe(e, tasks.text_content(store, e))
            if kind == 'review' and sk == 'collab-snapshot':
                reviews.extend(review_rows(e, tasks.text_content(store, e), attribution))
            if kind in ('agent-message', 'review'):
                text = tasks.text_content(store, e)
                for n, line in visible_lines(text):
                    stripped = re.sub(r'^(?:Tests: |Checks: |Build: )', '', line)
                    parsed = parse_output(stripped)
                    reported = re.fullmatch(r'(?:All |The )?(?:tests?|checks?|build) (?:have )?(passed|failed|pass|fail)\.', line, re.I)
                    if parsed['summaries'] or reported:
                        row = base(e, attribution, e['event_id'] + ':claim:' + str(n))
                        row.update(record='check', native_call_id=None, command=None, family='agent-claim', recognition='claim', name='reported check', status='claimed', outcome=parsed['outcome'] if not reported else 'passed' if reported[1].lower() in ('pass','passed') else 'failed', counts=parsed['counts'], summaries=parsed['summaries'], counts_basis='agent-reported', reason='reported text, not execution evidence', claim=line)
                        checks.append(row)
            if sk not in tasks.NATIVE or kind not in ('tool-call', 'tool-result'):
                continue
            s=e['source']; capture=(s['identity'],s['generation'],tuple(s['range']),s['digest'])
            if capture != last:
                raw = store.obj('raw', s['digest'])
                if raw is None: raise ValueError('missing recognition evidence')
                raw_rows = tasks.native_records(raw); last = capture
            meta=tasks.metadata(e,raw_rows); found=tasks.locate(e,raw_rows)
            if meta['invalid'] or len(found)!=1: continue
            groups[tasks.group(e)].append((meta['position'],e,meta,found[0][1],tasks.text_content(store,e)))
    for entries in groups.values():
        calls=defaultdict(list); processes=defaultdict(list); runs=[]
        for position,e,m,raw,text in sorted(entries,key=lambda item:(item[0],item[1]['seq'])):
            cid=m.get('call')
            if not cid: continue
            if e['kind']=='tool-call':
                try: args=decode(text)
                except ValueError: args={}
                if not isinstance(args,dict):args={}
                tool=e['labels'].get('tool',''); tool=tool[10:] if tool.startswith('functions.') else tool
                command=args.get('command') if tool=='Bash' else args.get('cmd',args.get('command'))
                direct=tool in ('Bash','exec_command','shell_command','shell') and isinstance(command,str)
                run=dict(e=e,cid=cid,command=command if direct else None,invocation=invocation(command) if direct else None,chunks=[],evidence=[e['event_id']],conflict=False,altered=False,seen=set(),tool=tool,args=args)
                if tool=='write_stdin':
                    matches=processes.get(number(args.get('session_id')),[])
                    if len(matches)==1:
                        run=matches[0];run['evidence'].append(e['event_id']);run['altered'] |= args.get('chars','') != ''
                    else:
                        for old in matches:old['conflict']=True
                        runs.append(run)
                else:runs.append(run)
                calls[cid].append((position,run))
                continue
            prior=calls.get(cid,[])
            candidates=[run for _,run in prior]
            ordered=len(prior)==1 and prior[0][0]<position
            known_execution=ordered and candidates[0]['tool'] in ('Bash','exec_command','shell_command','shell','write_stdin')
            out=result_payload(e,raw,text,known_execution)
            if ordered:run=candidates[0]
            else:
                for candidate in candidates:candidate['conflict']=True
                run=dict(e=e,cid=cid,command=None,invocation=None,chunks=[],evidence=[],conflict=bool(candidates),altered=False,seen=set(),tool='',args={});runs.append(run)
            run['evidence'].append(e['event_id'])
            signature=(cid,json.dumps(out,sort_keys=True))
            if signature in run['seen']:continue
            run['seen'].add(signature);run['chunks'].append(out)
            if out['code'] is None and out['pid'] is not None:
                live=processes[out['pid']]
                if all(x is not run for x in live):live.append(run)
                if len(live)>1:
                    for old in live:old['conflict']=True
            if out['code'] is not None:
                for pid in list(processes):processes[pid]=[x for x in processes[pid] if x is not run]
        for run in runs:
            inv=run['invocation']; parsed=parse_output(''.join(c['text'] for c in run['chunks']),inv[0] if inv else None)
            if not inv and not parsed['summaries']:continue
            codes=[c['code'] for c in run['chunks'] if c['code'] is not None]
            exit_code=codes[-1] if len(codes)==1 else None
            partial=run['altered'] or any(c['partial'] for c in run['chunks'])
            conflict=run['conflict'] or len(codes)>1 or parsed['conflict'] or (exit_code is not None and parsed['complete'] and ((parsed['outcome'] in ('passed','warnings')) != (exit_code==0)))
            status='conflicting' if conflict else 'attempted' if not run['chunks'] else 'verified' if inv and inv[2]=='exact-format' and parsed['complete'] and exit_code is not None and not partial else 'observed'
            outcome=parsed['outcome']
            if status=='attempted' or conflict:outcome='unknown'
            elif exit_code is None and any(c['pid'] is not None for c in run['chunks']):outcome='incomplete'
            elif partial:outcome='incomplete'
            elif exit_code is None:outcome='unknown'
            elif not parsed['complete']:outcome='failed' if exit_code is not None and exit_code!=0 else 'unknown'
            row=base(run['e'],attribution,run['e']['event_id'])
            row.update(record='check',native_call_id=run['cid'],command=run['command'],family=inv[0] if inv else 'output',name=inv[1] if inv else 'unclassified output',recognition=inv[2] if inv else 'pattern',status=status,outcome=outcome,reported_outcome=parsed['outcome'],counts=parsed['counts'],summaries=parsed['summaries'],counts_basis='runner-reported',exit_code=exit_code,evidence=sorted(set(run['evidence'])),reason='matching supported invocation, complete output and exit' if status=='verified' else 'conflicting evidence' if conflict else 'attempt only' if status=='attempted' else 'reported output lacks exact, complete execution evidence')
            checks.append(row)
    # References are scoped and explicit. Review decisions never certify that an implementation is fixed.
    def scope(row):return row['home'],row['project_id'],row['task']['task_id']
    findings=defaultdict(list); documents=defaultdict(list)
    for row in reviews:
        if row['record']=='finding':findings[(*scope(row),row['review_id'],row['finding_id'])].append(row)
        if row['record']=='review':documents[(*scope(row),row['review_id'])].append(row)
    supersession = defaultdict(list)
    for row in reviews:
        if row['record']!='review' or not row['task']['task_id']:continue
        key=(*scope(row),row['review_id'])
        if len(documents[key]) != 1: continue
        for prior in row.get('supersedes',[]):
            target=(*scope(row),prior); refs=documents.get(target,[])
            if len(refs)==1 and refs[0]['author']==row['author']:supersession[key].append(target)
    cyclic=cycle_nodes(supersession)
    for row in reviews:
        if (*scope(row),row['review_id']) in cyclic:row['state']='ambiguous';row['reason']='cyclic supersession'
    for row in reviews:
        if row['record']=='disposition' and row.get('target_review') and row['task']['task_id']:
            refs=findings.get((*scope(row),row['target_review'],row['finding_id']),[])
            unique_document = len(documents.get((*scope(row),row['target_review']),[])) <= 1
            row['relation']='matched' if len(refs)==1 and unique_document else 'ambiguous' if refs else 'unresolved'
            row['targets']=[r['id'] for r in refs]
        if row['record']=='review' and row['task']['task_id']:
            for prior in row.get('supersedes',[]):
                refs=documents.get((*scope(row),prior),[])
                if len(documents[(*scope(row),row['review_id'])])==1 and len(refs)==1 and refs[0]['author']==row['author'] and (*scope(row),row['review_id']) not in cyclic and (*scope(row),prior) not in cyclic:
                    for old in reviews:
                        if scope(old)==scope(row) and old['review_id']==prior:
                            old['state']='superseded';old.setdefault('superseded_by',[]).append(row['id'])
                else:row.setdefault('unresolved_supersedes',[]).append(prior)
    return sorted(checks,key=lambda r:(r['seq'],r['id'])), sorted(reviews,key=lambda r:(r['seq'],r['id']))


def render(db, cmd, args, dump):
    table='check_results' if cmd=='checks' else 'review_results'
    rows=[decode(r[0]) for r in db.execute('SELECT payload FROM '+table+' ORDER BY seq,id')]
    filters={'status':'status','outcome':'outcome','family':'family','finding':'finding_id','review':'review_id','author':'author','disposition':'action','verdict':'verdict','record':'record','state':'state'}
    def matches(row):
        if args.get('project') and row['project_id']!=args['project']:return False
        if args.get('task') and row['task']['task_id']!=args['task']:return False
        if args.get('task-confidence') and row['task']['confidence']!=args['task-confidence']:return False
        if args.get('since') and row['ts']<args['since']:return False
        if any(args.get(k) and row.get(v)!=args[k] for k,v in filters.items()):return False
        if args.get('text') and args['text'].casefold() not in json.dumps(row,ensure_ascii=False).casefold():return False
        if 'failed-at-least' in args:
            counts = [row.get('counts') or {}] + [s['counts'] for s in row.get('summaries', [])]
            if not any(c.get('failed', -1) >= int(args['failed-at-least']) for c in counts): return False
        return True
    rows=[r for r in rows if matches(r)]
    if args.get('summary'):
        result=dict(records=len(rows),statuses=dict(Counter(r.get('status',r.get('state')) for r in rows)),outcomes=dict(Counter(r.get('outcome',r.get('record')) for r in rows)),counts_note='record counts only; nested assertion totals are not added')
        print(dump(result));return
    for row in rows[:int(args.get('limit') or 1000)]:
        if args.get('json'):print(dump(row));continue
        if cmd=='checks':
            print('%s %s [%s] %s counts=%s task=%s [%s] evidence=%s' % (row['status'],row['outcome'],row['recognition'],json.dumps(row['name']),dump(row['counts']),row['task']['task_id'] or '-',row['task']['confidence'],row['event_id']))
        else:
            print('%s %s %s %s %s author=%s evidence=%s' % (row['record'],json.dumps(row['review_id']),json.dumps(row.get('finding_id','')),row.get('action',row.get('verdict',row.get('severity',''))),row['state'],json.dumps(row['author']),row['event_id']))
