"""Canonical coordination derivations and real CLI parity, disposable state only.

An optional MERCURY_COORDINATION_BASELINE points to a caller-supplied source freeze
for old/new command comparisons. Normal shipped tests need no archived source.
No providers, real panes, input senders, or host collaboration state are used.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

ROOT = Path(sys.argv[1]).resolve()
BASELINE = os.environ.get('MERCURY_COORDINATION_BASELINE')
passed = failed = 0
H = lambda s: hashlib.sha256(s.encode()).hexdigest()


def check(label, ok, detail=''):
    global passed, failed
    if ok:
        passed += 1
        print('PASS ' + label, flush=True)
    else:
        failed += 1
        print('FAIL ' + label + ' -- ' + str(detail)[-1200:], flush=True)


DRIVER = r'''
use strict;use warnings;use JSON::PP;
require "$ARGV[0]/packaging/team-model.pl";
require "$ARGV[0]/packaging/workflow-model.pl";
my $j=JSON::PP->new->utf8->canonical;
my $in=$j->decode(do{local $/;<STDIN>});
my ($k,$err)=MercuryRoster::kinds($ARGV[0]);die $err unless $k;
my $before=$j->encode($in);my $out={};
eval {
 my $n=MercuryTeamModel::normalize($in->{team},'fixture',$k);
 my $team_before=$j->encode($n);
 $out->{team}=MercuryTeamModel::status($n->{state},$n->{roster});
 $out->{competitors}=[MercuryTeamModel::competitors($n->{state},$n->{roster},$k)];
 my $w=$in->{workflow};MercuryWorkflowModel::check_state($w,'fixture',$n->{roster});
 my $normalized=$j->encode($in);
 my $c={state=>$w,team=>MercuryTeamModel::view($n->{state},$n->{roster}),
  roster=>$n->{roster},launch=>$in->{launch},handoff=>$in->{handoff},wall_now=>$in->{wall_now}};
 for my $op(qw(view authorized all_ready phase leader assignment required gate oriented received)) {
  my $value;my $ok=eval {
   if($op eq 'required'){$value=[MercuryWorkflowModel::required($c)]}
   elsif($op eq 'oriented' || $op eq 'received') {no strict 'refs';$value=&{"MercuryWorkflowModel::$op"}($c,$in->{agent})?1:0}
   elsif($op eq 'gate') {$value=MercuryWorkflowModel::gate($c,@{$in->{gate_args}//[]})?1:0}
   else {no strict 'refs';$value=&{"MercuryWorkflowModel::$op"}($c)}
   1;
  };
  $out->{$op}=$ok?{value=>$value}:{error=>"$@"};
 }
 $out->{derivations_unchanged}=($normalized eq $j->encode($in))?1:0;
 $out->{team_unchanged}=($team_before eq $j->encode($n))?1:0;
 1;
} or $out->{error}="$@";
$out->{input_unchanged}=($before eq $j->encode($in))?1:0;
print $j->encode($out);
'''


with tempfile.TemporaryDirectory(prefix='mercury-coordination-') as td:
    home = Path(td)
    c = home / 'fixture'
    (c / 'state').mkdir(parents=True)
    env = dict(PATH='/usr/bin:/bin', HOME=td, TMPDIR=td, LANG='C.UTF-8',
               PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B', '0'))

    def run(root, script, *args, extra=None):
        return subprocess.run(['perl', str(root / 'packaging' / script), str(c), 'fixture', *args],
                              env={**env, **(extra or {})}, capture_output=True, text=True, timeout=15)

    def model(t, w, body, now=10000, mtime=9990, agent='codex', gate_args=None):
        obs = {'body': body, 'mtime': mtime} if body is not None else {'error': 'mercury workflow: regular file required: ' + str(c / 'HANDOFF.md') + '\n'}
        p = subprocess.run(['perl', '-e', DRIVER, str(ROOT)], input=json.dumps(dict(
            team=t, workflow=w, handoff=obs, launch='l-one', agent=agent, wall_now=now,
            gate_args=gate_args or [])), env=env, capture_output=True, text=True, timeout=15)
        return json.loads(p.stdout) if p.returncode == 0 else {'error': p.stderr}

    team = dict(protocol_version=1, project_id='fixture', revision=0, phase='formed', lead='codex',
                reviewer='claude-code', first_job='', submissions={}, scores={}, history=[])
    workflow = dict(protocol_version=1, project_id='fixture', revision=0, launch='l-one', ready={},
                    receipts={}, receipt_assignments={}, asked=0, continued=0, standing_lead='unassigned', task=None)
    handoff = 'protocol_version: 1\ntask_id: fixture\nfrom: claude-code\nto: codex\nstatus: ready\n'
    assignment = H('dual|unassigned|codex|claude-code|0|0')
    active = copy.deepcopy(workflow)
    active.update(ready={a: assignment for a in ('codex', 'claude-code')},
                  task=dict(id='fixture', request='Fixture work', launch='l-one', resume_policy='ask', status='active', author='codex'))
    result = model(team, active, handoff)
    check('standalone-models-load-and-derive', 'error' not in result and result.get('gate', {}).get('value') == 1, result)
    if 'error' in result:
        print(f'{passed} passed; {failed} failed')
        raise SystemExit(1)

    def write(t, w, body, mtime=None):
        (c / 'state/team.json').write_text(json.dumps(t))
        (c / 'state/workflow.json').write_text(json.dumps(w))
        hp = c / 'HANDOFF.md'
        if body is None:
            hp.unlink(missing_ok=True)
        else:
            hp.write_text(body)
            if mtime is not None:
                os.utime(hp, (mtime, mtime))

    def cli(root, *args, actor=None, team_result=None):
        t = team_result if team_result is not None else run(root, 'team.pl', 'status')
        if t.returncode:
            return t
        e = dict(MERCURY_WORKFLOW_TEAM=t.stdout, MERCURY_LAUNCH_ID='l-one')
        if actor:
            e.update(MERCURY_AGENT=actor)
            roster = json.loads((c / 'state/team.json').read_text()).get('roster')
            if roster:
                seat, occupant = next((seat, occupant) for seat, occupant in roster['seats'].items() if occupant['participant'] == actor)
                e.update(MERCURY_SEAT=seat, MERCURY_INCARNATION=str(occupant['incarnation']))
        return run(root, 'workflow.pl', *args, extra=e)

    cases = []

    def case(name, t=team, w=active, body=handoff, agent='codex', **over):
        v = copy.deepcopy(w)
        v.update(over)
        cases.append((name, copy.deepcopy(t), v, body, agent))

    case('active')
    case('loading', w=workflow)
    case('one-ready', ready={'codex': assignment})
    case('ask', task=None)
    case('asked', task=None, asked=1)
    case('paused', task={**active['task'], 'status': 'paused'})
    case('complete', task={**active['task'], 'status': 'complete'})
    case('interactive-old-launch', task={**active['task'], 'launch': 'l-old'})
    case('automatic-old-launch', task={**active['task'], 'launch': 'l-old', 'resume_policy': 'automatic'})
    case('workflow-stale-launch', launch='l-old')
    for status in ('blocked', 'done', 'in-progress', 'needs-validation', 'needs-revision'):
        body = handoff.replace('status: ready', 'status: ' + status)
        case(status, body=body)
        case('automatic-' + status, body=body, task={**active['task'], 'launch': 'l-old', 'resume_policy': 'automatic'})
        case('plan-' + status, body=body + 'plan_id: fixture\n')
    case('other-task', body=handoff.replace('task_id: fixture', 'task_id: other'))
    for label, body in [('missing', None), ('duplicate', handoff + 'status: ready\n'), ('no-fields', 'not a handoff\n')]:
        case(label, body=body)
        case(label + '-loading', w=workflow, body=body)
        case(label + '-complete', body=body, task={**active['task'], 'status': 'complete'})
        case(label + '-automatic', body=body, task={**active['task'], 'launch': 'l-old', 'resume_policy': 'automatic'})
    projection = dict(before=H(handoff), after=H(handoff + 'updated: now\n'), body=handoff + 'updated: now\n')
    case('projection-before', projection=projection)
    case('projection-after', body=projection['body'], projection=projection)
    case('projection-conflict', body=handoff + '# external edit\n', projection=projection)
    delivery = dict(id=H(handoff), kind='result', stage='working', to='codex', implementer='codex',
                    return_to='codex', progress_at=1, **{'from': 'claude-code'})
    for stage in ('pending', 'acknowledged', 'working', 'accepted'):
        for receipt in ('current', 'old-request', 'old-assignment'):
            case('delivery-' + stage + '-' + receipt, delivery={**delivery, 'stage': stage},
                 receipts={'codex': H(handoff) if receipt != 'old-request' else H('old')},
                 receipt_assignments={'codex': assignment if receipt != 'old-assignment' else H('old-assignment')})
    case('managed-conflict', delivery={**delivery, 'id': H('changed')})
    case('accepted-conflict-gate-distinction', delivery={**delivery, 'stage': 'accepted', 'id': H('changed')})
    for who in ('codex', 'claude-code'):
        solo = {**team, 'revision': 3, 'work_mode': 'single', 'active_agent': who, 'mode_revision': 3}
        a = H('single|' + who + '|codex|claude-code|3|0')
        case('single-' + who, t=solo, ready={who: a}, agent=who)
        case('ownership-' + who, t=solo, ready={who: a}, agent=who,
             delivery={**delivery, 'kind': 'transfer', 'stage': 'pending', 'to': who})
    for phase in ('unassigned', 'submissions'):
        t = {**team, 'phase': phase, 'lead': 'unassigned', 'reviewer': 'unassigned'}
        a = H('dual|unassigned|unassigned|unassigned|0|0')
        case(phase, t=t, task=None, ready={p: a for p in ('codex', 'claude-code')})
        case(phase + '-standing', t=t, task=None, standing_lead='codex', ready={p: a for p in ('codex', 'claude-code')})
    history = [dict(revision=i, action='set', phase='formed', lead=lead, reviewer=peer, author='operator')
               for i, lead, peer in [(1, 'codex', 'claude-code'), (2, 'claude-code', 'codex'), (3, 'codex', 'claude-code')]]
    aba = {**team, 'revision': 3, 'history': history}
    case('aba-old-readiness', t=aba)
    case('aba-current', t=aba, ready={p: H('dual|unassigned|codex|claude-code|0|3') for p in ('codex', 'claude-code')})
    case('unchanged-roles', t={**team, 'revision': 4, 'history': history[:1] + [{**history[0], 'revision': 4}]})
    case('bad-history', t={**team, 'history': [dict(revision=0, author='unknown')]})
    case('bad-assignment-epoch', t={**team, 'assignment_revision': 1})
    case('numeric-strings', t={**team, 'revision': '4', 'mode_revision': '0', 'assignment_revision': '2'},
         revision='5', asked='1', continued='0')
    roster = dict(schema=1, roster_revision=3, seats=dict(left=dict(participant='alpha', kind='claude', incarnation=2),
                  right=dict(participant='zeta', kind='codex', incarnation=2)), next_incarnation=dict(left=3, right=3),
                  known=[dict(participant=p, kind=k) for p, k in [('claude-code', 'claude'), ('codex', 'codex'), ('alpha', 'claude'), ('zeta', 'codex')]],
                  receipts=[], launch_id='l-one', launches=['l-old', 'l-one'],
                  binding=dict(mode='strict', since_launch='l-old', since_roster_revision=1))
    nondefault = {**team, 'protocol_version': 2, 'roster': roster, 'lead': 'zeta', 'reviewer': 'alpha'}
    nw = copy.deepcopy(active)
    nw['ready'] = {p: H('dual|unassigned|zeta|alpha|0|0') for p in ('alpha', 'zeta')}
    nw['task']['author'] = 'zeta'
    nh = handoff.replace('claude-code', 'alpha').replace('codex', 'zeta')
    case('strict-nondefault', t=nondefault, w=nw, body=nh, agent='zeta')
    case('retired-terminal-evidence', t=nondefault, w=nw, body=nh, agent='zeta', delivery={**delivery, 'stage': 'accepted'})
    case('retired-live-owner', t=nondefault, w=nw, body=nh, agent='zeta', delivery=delivery)
    case('retired-readiness', t=nondefault, w=nw, body=nh, agent='zeta', ready={'codex': assignment})
    case('retired-complete-author', t=nondefault, w=nw, body=nh, agent='zeta', task={**active['task'], 'status': 'complete'})
    case('retired-active-author', t=nondefault, w=nw, body=nh, agent='zeta', task=active['task'])

    strict = copy.deepcopy(roster)
    strict['seats']['left']['participant'] = 'claude-code'
    strict['seats']['right']['participant'] = 'codex'
    strict['known'] = strict['known'][:2]
    case('strict-default-pair', t={**team, 'roster': strict})
    criteria = ('understanding', 'correctness', 'completeness', 'verification', 'maintainability')
    bal = {a: {k: dict(score=4, evidence='PRIVATE rubric evidence') for k in criteria} for a in ('codex', 'claude-code')}
    ballot_driver = r'''
use JSON::PP;require "$ARGV[0]/packaging/team-model.pl";
my $j=JSON::PP->new->canonical;my $b=$j->decode(do{local $/;<STDIN>});my $before=$j->encode($b);
my $v=MercuryTeamModel::ballot($b,'codex','claude-code');
print $j->encode({ballot=>$v,unchanged=>($before eq $j->encode($b))?1:0});
'''
    p = subprocess.run(['perl', '-e', ballot_driver, str(ROOT)], input=json.dumps(bal), env=env, capture_output=True, text=True)
    ballot = json.loads(p.stdout)
    check('ballot-pure-exact-totals', ballot['unchanged'] == 1 and ballot['ballot']['totals'] == {'codex': 20, 'claude-code': 20}
          and ballot['ballot']['winner'] == 'tie', ballot)
    papers = {a: 'PRIVATE submission for ' + a for a in bal}
    for phase, scores in [('scoring', {'codex': ballot['ballot']}), ('awaiting-operator', {a: ballot['ballot'] for a in bal})]:
        case('competition-' + phase, t={**team, 'phase': phase, 'lead': 'unassigned', 'reviewer': 'unassigned',
                                      'submissions': papers, 'scores': scores}, w=workflow)
    case('retained-competition', t={**nondefault, 'submissions': papers, 'scores': {'codex': ballot['ballot']}},
         w=nw, body=nh, agent='zeta')
    bad_ballot = copy.deepcopy(ballot['ballot'])
    bad_ballot['totals']['codex'] += 1
    case('invalid-stored-totals', t={**team, 'submissions': papers, 'scores': {'codex': bad_ballot}})
    case('competition-invalid-live-pair', t={**nondefault, 'phase': 'scoring', 'lead': 'unassigned', 'reviewer': 'unassigned',
                                          'submissions': papers, 'scores': {}}, w=nw, body=nh, agent='zeta')
    case('invalid-v1-nondefault', t={**nondefault, 'protocol_version': 1}, w=nw, body=nh, agent='zeta')
    case('invalid-v2-implicit', t={**team, 'protocol_version': 2})

    for name, t, w, body, agent in cases:
        write(t, w, body, mtime=1)
        before = {p.name: p.read_bytes() for p in (c / 'state').iterdir()}
        m = model(t, w, body, now=int(time.time()), mtime=1, agent=agent)
        tr = run(ROOT, 'team.pl', 'status')
        if tr.returncode == 0:
            check(name + '-team', m.get('team') == json.loads(tr.stdout), (m, tr.stderr))
            check(name + '-blind-status', 'PRIVATE' not in tr.stdout and set(json.loads(tr.stdout)) == {
                'protocol_version', 'project_id', 'revision', 'phase', 'lead', 'reviewer', 'work_mode',
                'active_agent', 'mode_revision', 'assignment_revision', 'submitted', 'scored', 'authority'}, tr.stdout)
        else:
            check(name + '-team-refusal', bool(m.get('error')), m)
        if BASELINE:
            old = run(Path(BASELINE), 'team.pl', 'status')
            check(name + '-baseline-team', (tr.returncode, tr.stdout, tr.stderr) == (old.returncode, old.stdout, old.stderr), (tr.stderr, old.stderr))
            old_team = old
        for cmd in [('status',), ('gate',), ('gate', 'other'), ('oriented', agent), ('received', agent)]:
            p = cli(ROOT, *cmd, team_result=tr)
            if cmd[0] == 'status':
                v = m.get('view', {})
                if p.returncode == 0:
                    actual = json.loads(p.stdout)
                    actual.pop('transport_blocks')
                    check(name + '-status', v.get('value') == actual, (v, actual))
                else:
                    check(name + '-status-refusal', bool(m.get('error') or v.get('error')), (m, p.stderr))
            else:
                v = model(t, w, body, agent=agent, gate_args=['other']) if cmd == ('gate', 'other') else m
                v = v.get(cmd[0], {})
                expected = 0 if v.get('value') else 1
                check(name + '-' + '-'.join(cmd), p.returncode == expected if 'value' in v else p.returncode != 0, (v, p.stderr, p.returncode))
            if BASELINE:
                old = cli(Path(BASELINE), *cmd, team_result=old_team)
                check(name + '-baseline-' + '-'.join(cmd),
                      (p.returncode, p.stdout, p.stderr) == (old.returncode, old.stdout, old.stderr), (p.stderr, old.stderr))
        check(name + '-no-writes', before == {p.name: p.read_bytes() for p in (c / 'state').iterdir()})
        check(name + '-pure', m.get('input_unchanged') == 1 and (m.get('error') or
              m.get('derivations_unchanged') == m.get('team_unchanged') == 1), m)

    # Explicit observations, independent of the machine's wall clock. Thresholds
    # diagnose progress only: neither elapsed time nor a status blocker grants work.
    for stage, limit in [('acknowledged', 120), ('working', 1800), ('legacy', 1800)]:
        for at in (1, 4000000000):
            for age in (-1000000000, -1, 0, limit - 1, limit, limit + 1, 1000000000):
                w = copy.deepcopy(active)
                body = handoff
                if stage == 'legacy':
                    body = handoff.replace('status: ready', 'status: in-progress')
                else:
                    w.update(delivery={**delivery, 'stage': stage, 'progress_at': at},
                             receipts={'codex': H(body)}, receipt_assignments={'codex': assignment})
                r = model(team, w, body, now=at + age, mtime=at)
                v = r['view']['value']
                check(f'explicit-time-{stage}-{at}-{age}',
                      (v['blocker'] or {}).get('code') == ('progress-stalled' if age >= limit else None)
                      and r['gate']['value'] == 1 and r['input_unchanged'] == 1, r)

    r = model(team, active, handoff + '# byte-only change\n')
    check('exact-original-byte-request-hash', r['view']['value']['request_id'] == H(handoff + '# byte-only change\n') != H(handoff), r)
    r = model(aba, active, handoff)
    check('epoch-invalidates-readiness', r['all_ready']['value'] == 0 and r['gate']['value'] == 0, r)
    r = model(team, {**active, 'receipts': {'codex': H(handoff)}, 'receipt_assignments': {'codex': H('old')}}, handoff)
    check('old-assignment-receipt-refused', r['received']['value'] == 0, r)
    r = model(team, {**active, 'task': {**active['task'], 'launch': 'l-old'}}, handoff)
    check('interactive-old-launch-not-authorized', r['gate']['value'] == 0, r)
    r = model(team, {**active, 'projection': projection}, handoff)
    check('pending-projection-closes-gate', r['gate']['value'] == 0, r)

    # Commands that mutate state must derive again after every change, including
    # handoff projection publication. Old/new runs use separate disposable state.
    def transitions(root):
        global c
        original = c
        c = Path(tempfile.mkdtemp(prefix='workflow-mutations-', dir=home)) / 'fixture'
        (c / 'state').mkdir(parents=True)
        write(team, workflow, handoff)
        (c / 'checkpoint.md').write_text('Fixture checkpoint\n')
        hashes = {}
        rows = []

        def normalize(v):
            if isinstance(v, dict):
                return {k: ('<wall-time>' if k in ('updated', 'progress_at') else normalize(x)) for k, x in v.items()}
            if isinstance(v, list):
                return [normalize(x) for x in v]
            return hashes.get(v, v) if isinstance(v, str) else v

        def step(*cmd, actor=None):
            before = (c / 'HANDOFF.md').read_text()
            hashes[H(before)] = H(re.sub(r'^updated:.*$', 'updated: <wall-time>', before, flags=re.M))
            p = cli(root, *cmd, actor=actor)
            body = (c / 'HANDOFF.md').read_text()
            hashes[H(body)] = H(re.sub(r'^updated:.*$', 'updated: <wall-time>', body, flags=re.M))
            check('mutation-' + root.name + '-' + cmd[0], p.returncode == 0, p.stderr)
            if p.returncode:
                return {}
            v = json.loads(p.stdout)
            rows.append((cmd[0], normalize(v), normalize(json.loads((c / 'state/workflow.json').read_text())),
                         re.sub(r'^updated:.*$', 'updated: <wall-time>', body, flags=re.M)))
            return v

        step('ready', actor='claude-code')
        v = step('ready', actor='codex')
        check('ready-refresh-' + root.name, v.get('phase') == 'ask-user', v)
        v = step('start', 'fixture', '--operator-request', 'Fixture work', actor='codex')
        check('start-refresh-' + root.name, v.get('phase') == 'active' and v.get('continued') == 1, v)
        v = step('ack', H(handoff), actor='codex')
        check('ack-refresh-' + root.name, v.get('delivery', {}).get('stage') == 'acknowledged', v)
        step('progress', '--expect-request', H(handoff), '--checkpoint', 'checkpoint.md', actor='codex')
        v = step('review', '--expect-request', H(handoff), '--artifact', 'checkpoint.md', actor='codex')
        check('review-published-refresh-' + root.name, v.get('request_id') == H((c / 'HANDOFF.md').read_text()) and
              v.get('delivery', {}).get('to') == 'claude-code' and not v.get('projection'), v)
        rid = H((c / 'HANDOFF.md').read_text())
        step('ack', rid, actor='claude-code')
        v = step('return', '--expect-request', rid, '--artifact', 'checkpoint.md', '--outcome', 'accepted', actor='claude-code')
        check('return-recipient-refresh-' + root.name, v.get('delivery', {}).get('to') == 'codex' and not v.get('receipts'), v)
        rid = H((c / 'HANDOFF.md').read_text())
        step('ack', rid, actor='codex')
        step('accept', '--expect-request', rid, '--artifact', 'checkpoint.md', actor='codex')
        c = original
        return rows

    current = transitions(ROOT)
    if BASELINE:
        old = transitions(Path(BASELINE))
        check('all-mutations-baseline-parity', current == old, (current, old))

    def team_transitions(root):
        global c
        original = c
        c = Path(tempfile.mkdtemp(prefix='team-mutations-', dir=home)) / 'fixture'
        (c / 'state').mkdir(parents=True)
        write({**team, 'phase': 'unassigned', 'lead': 'unassigned', 'reviewer': 'unassigned'}, workflow, handoff)
        rows = []
        commands = [('set', 'codex'), ('set', 'codex'), ('set', 'claude-code'), ('set', 'codex'),
                    ('mode', 'single'), ('mode', 'dual'), ('set', 'unassigned')]
        for rev, (cmd, target) in enumerate(commands):
            p = run(root, 'team.pl', cmd, target, '--expect-revision', str(rev), '--operator-request', 'Fixture role instruction')
            check('team-mutation-' + root.name + '-' + str(rev), p.returncode == 0, p.stderr)
            if p.returncode:
                continue
            stored = json.loads((c / 'state/team.json').read_text())
            for h in stored['history']:
                h['updated'] = '<wall-time>'
            rows.append((json.loads(p.stdout), stored))
        check('unchanged-and-aba-epochs-' + root.name, len(rows) == 7 and
              [row[0]['assignment_revision'] for row in rows[:4]] == [1, 1, 3, 4], rows)
        c = original
        return rows

    current_team = team_transitions(ROOT)
    if BASELINE:
        old_team = team_transitions(Path(BASELINE))
        check('team-mutations-baseline-parity', current_team == old_team, (current_team, old_team))

    write(team, active, handoff)
    w = {**active, 'projection': projection}
    write(team, w, handoff)
    p = cli(ROOT, 'sync')
    v = json.loads(p.stdout) if not p.returncode else {}
    check('pending-projection-sync-observes-new-bytes', p.returncode == 0 and v.get('request_id') == projection['after'] and
          not v.get('projection') and (c / 'HANDOFF.md').read_text() == projection['body'], (v, p.stderr))
    write(team, w, handoff + '# external edit\n')
    before = ((c / 'HANDOFF.md').read_bytes(), (c / 'state/workflow.json').read_bytes())
    p = cli(ROOT, 'ready', actor='codex')
    check('conflict-refuses-before-ready-mutation', p.returncode != 0 and before ==
          ((c / 'HANDOFF.md').read_bytes(), (c / 'state/workflow.json').read_bytes()), p.stderr)

    # The real live-side gates consume canonical command output. Only command
    # location is adapted to the disposable fixture; gate implementations stay
    # exactly those shipped in the selected source root. No sender is invoked.
    def live_decisions(root):
        prefix = (root / 'bin/mercury-live').read_text().split('case "${1:-run}"')[0]
        functions = home / 'live-functions'
        functions.write_text(prefix)
        script = r'''
export MERCURY_COLLAB="$2" MERCURY_HOME="$HOME/.mercury" MERCURY_LIVE_DIR="$2/state/live"
export MERCURY_PROJECT_ID=fixture MERCURY_FORENSICS=0 MERCURY_TELEMETRY_DISABLE=1
source "$1"
COLLAB="$2"; LIVE_DIR="$2/state/live"; ROOT="$3"
mkdir -p "$LIVE_DIR"
export MERCURY_WORKFLOW=1 MERCURY_LAUNCH_ID=l-one
workflow_command() {
  local team
  team="$(perl "$ROOT/packaging/team.pl" "$COLLAB" fixture status)" || return $?
  MERCURY_WORKFLOW_TEAM="$team" perl "$ROOT/packaging/workflow.pl" "$COLLAB" fixture "$@"
}
team_live_status() { perl "$ROOT/packaging/team.pl" "$COLLAB" fixture status; }
probe() { if "$@" >/dev/null 2>&1; then printf '0\n'; else printf '%s\n' "$?"; fi; }
probe workflow_delivery_gate assignment assignment codex
probe workflow_delivery_gate assignment assignment claude-code
probe workflow_delivery_gate handoff fixture codex -
probe workflow_delivery_gate handoff fixture claude-code -
probe workflow_delivery_gate handoff team:0:formed codex -
probe workflow_delivery_gate workflow workflow:l-one:0:ask codex -
probe workflow_delivery_gate workflow workflow:l-one:0:continue codex -
probe workflow_delivery_gate workflow workflow:l-one:0:recovery codex -
probe team_delivery_gate fixture handoff
probe team_delivery_gate team:0:formed handoff
probe team_delivery_gate team:99:formed handoff
fp="$(current_fingerprint)"
probe workflow_delivery_gate handoff fixture codex "$fp"
probe workflow_delivery_gate handoff fixture codex stale-fingerprint
'''
        return subprocess.run(['bash', '-c', script, 'fixture', str(functions), str(c), str(root)], env=env,
                              capture_output=True, text=True, timeout=30)

    for label, t, w, body in [('active', team, active, handoff), ('loading', team, workflow, handoff),
                             ('projection', team, {**active, 'projection': projection}, handoff),
                             ('receipted', team, {**active, 'receipts': {'codex': H(handoff)},
                              'receipt_assignments': {'codex': assignment}}, handoff),
                             ('stale-receipt', team, {**active, 'receipts': {'codex': H(handoff)},
                              'receipt_assignments': {'codex': H('old')}}, handoff)]:
        write(t, w, body)
        p = live_decisions(ROOT)
        codes = [int(x) for x in p.stdout.splitlines() if x.isdigit()]
        check('live-gate-' + label, p.returncode == 0 and len(codes) == 13 and codes[7] == 5 and
              codes[2] == (2 if label in ('loading', 'projection') else 5 if label == 'receipted' else 0) and
              codes[11] == codes[2] and codes[12] == (2 if label in ('loading', 'projection') else 5), (p.stdout, p.stderr))
        if BASELINE:
            old = live_decisions(Path(BASELINE))
            check('live-gate-baseline-' + label, (p.returncode, p.stdout) == (old.returncode, old.stdout), (p.stdout, old.stdout, old.stderr))

    # Read-only defaults synthesize no files, even with an entirely absent state dir.
    empty = home / 'empty' / 'fixture'
    empty.mkdir(parents=True)
    p = subprocess.run(['perl', str(ROOT / 'packaging/team.pl'), str(empty), 'fixture', 'status'], env=env, capture_output=True, text=True)
    q = subprocess.run(['perl', str(ROOT / 'packaging/workflow.pl'), str(empty), 'fixture', 'status'],
                       env={**env, 'MERCURY_WORKFLOW_TEAM': p.stdout, 'MERCURY_LAUNCH_ID': 'l-one'}, capture_output=True, text=True)
    check('read-only-defaults-create-nothing', p.returncode == q.returncode == 0 and not list(empty.iterdir()), (p.stderr, q.stderr))

print(f'{passed} passed; {failed} failed')
raise SystemExit(bool(failed))
