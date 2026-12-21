import os
"""Agent-change durable receipt contract. Pure roster transitions; no real home or agent.

The caller of these model operations must hold team.lock and publish team.json.
These tests establish the receipt model, not controller admission or process safety.
"""
import copy
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(sys.argv[1]).resolve()
passed = failed = 0
PERL = r'''
require $ARGV[0];
my ($k,$ke)=MercuryRoster::kinds($ARGV[1]); die $ke unless $k;
my $j=JSON::PP->new->canonical;
my $in=$j->decode(do {local $/;<STDIN>});
my $r=$in->{roster}; my $out;
eval {
 if($in->{op} eq 'validate') { $out={error=>MercuryRoster::validate($r,$k)} }
 elsif($in->{op} eq 'reserve') { $out=MercuryRoster::reserve_change_attempt($r,$k,$in->{args}) }
 elsif($in->{op} eq 'publish') { $out=MercuryRoster::publish_change_attempt($r,$k,$in->{args}) }
 elsif($in->{op} eq 'lookup') { $out=MercuryRoster::lookup_change_attempt($r,$k,$in->{args}{attempt_id}) }
 elsif($in->{op} eq 'reconcile') { $out=MercuryRoster::reconcile_change_attempt($r,$k,$in->{args}{attempt_id}) }
 else {die 'unknown operation'}
 1;
} or $out={error=>"$@"};
print $j->encode({result=>$out,input_after=>$r});
'''


def call(op, roster, **args):
    p = subprocess.run(
        ['perl', '-MJSON::PP', '-e', PERL, str(ROOT/'packaging/roster.pl'), str(ROOT)],
        input=json.dumps(dict(op=op, roster=roster, args=args)), text=True,
        capture_output=True, timeout=10, env={'PERL_JSON_PP_USE_B':os.environ.get('PERL_JSON_PP_USE_B','0'),'PATH': '/usr/bin:/bin', 'HOME': '/nonexistent'})
    if p.returncode:
        return {'error': p.stderr}, None
    out = json.loads(p.stdout)
    return out['result'], out['input_after']


def check(label, ok, detail=''):
    global passed, failed
    if ok:
        passed += 1
        print('PASS '+label, flush=True)
    else:
        failed += 1
        print('FAIL '+label+' -- '+str(detail)[-900:], flush=True)


def base():
    return dict(schema=1, roster_revision=1,
        seats=dict(left=dict(participant='claude-code', kind='claude', incarnation=1),
                   right=dict(participant='codex', kind='codex', incarnation=1)),
        known=[dict(participant='claude-code', kind='claude'), dict(participant='codex', kind='codex')],
        next_incarnation=dict(left=2, right=2), receipts=[], launch_id='l-one', launches=['l-one'],
        binding=dict(mode='strict', since_launch='l-one', since_roster_revision=1))


def reserve(r, change='change-one', kind='antigravity', attempt_kind='initial', **over):
    a=dict(change_id=change, launch_id='l-one', seat='right', kind=kind,
           attempt_kind=attempt_kind, expect_revision=r['roster_revision'])
    a.update(over)
    return call('reserve', r, **a)


def publish(r, attempt, **over):
    a=dict(attempt_id=attempt, expect_revision=r['roster_revision'])
    a.update(over)
    return call('publish', r, **a)


r0=base()
out, unchanged=reserve(r0)
check('C1-reservation-available', not out.get('error'), out)
check('C1-reservation-keeps-input-immutable', unchanged == r0, unchanged)

# Use the contract's expected shape to keep every test independent even on a missing implementation.
reservation=dict(type='reservation', change_id='change-one', attempt_id='change-one/right/2',
    attempt_kind='initial', launch_id='l-one', seat='right', base_revision=1, result_revision=2,
    base_tuple=copy.deepcopy(r0['seats']['right']),
    target_tuple=dict(participant='antigravity',kind='antigravity',incarnation=2))
r1=copy.deepcopy(r0);r1['roster_revision']=2;r1['next_incarnation']['right']=3
r1['receipts']=[reservation]
check('C1-reservation-exact-state', out.get('roster') == r1 and out.get('receipt') == reservation, out)
v,_=call('validate',r1)
check('C1-reserved-candidate-need-not-be-active-or-known', v.get('error') is None,v)
o,_=call('reconcile',r1,attempt_id=reservation['attempt_id'])
check('C1-reservation-is-unpublished',o.get('state')=='unpublished',o)

publication={**copy.deepcopy(reservation),'type':'publication','base_revision':2,'result_revision':3}
r2=copy.deepcopy(r1);r2['roster_revision']=3;r2['seats']['right']=publication['target_tuple']
r2['known'].append(dict(participant='antigravity',kind='antigravity'));r2['receipts'].append(publication)
o,u=publish(r1,reservation['attempt_id'])
check('C1-publication-exact-state',o.get('roster')==r2 and o.get('receipt')==publication,o)
check('C1-publication-keeps-input-immutable',u==r1,u)
o,_=call('reconcile',r2,attempt_id=reservation['attempt_id'])
check('C1-exact-publication-reconciles',o.get('state')=='published',o)
o,u=publish(r2,reservation['attempt_id'],expect_revision=2)
check('C1-repeat-publication-is-idempotent',o.get('roster')==r2 and o.get('replayed') is True,o)
check('C1-repeat-keeps-input-immutable',u==r2,u)

# C1 original counterexample: an earlier successful attempt does not publish a pending revert.
rev={**copy.deepcopy(reservation),'attempt_id':'change-one/right/3','attempt_kind':'revert',
     'base_revision':3,'result_revision':4,'base_tuple':copy.deepcopy(r2['seats']['right']),
     'target_tuple':dict(participant='codex',kind='codex',incarnation=3)}
r3=copy.deepcopy(r2);r3['roster_revision']=4;r3['next_incarnation']['right']=4;r3['receipts'].append(rev)
o,_=reserve(r2,kind='codex',attempt_kind='revert')
check('C1-revert-reserves-new-incarnation',o.get('roster')==r3,o)
o,_=call('reconcile',r3,attempt_id=rev['attempt_id'])
check('C1-old-publication-does-not-publish-revert',o.get('state')=='unpublished',o)
o,_=call('reconcile',r3,attempt_id=reservation['attempt_id'])
check('C1-old-attempt-is-not-current',bool(o.get('error')),o)

# Two failed relaunches burn their numbers without changing the active participant.
last=r3
for n in (4,5):
    o,_=reserve(last,kind='codex',attempt_kind='relaunch-previous')
    rr={**copy.deepcopy(rev),'attempt_id':f'change-one/right/{n}',
        'attempt_kind':'relaunch-previous','base_revision':n,'result_revision':n+1,
        'target_tuple':dict(participant='codex',kind='codex',incarnation=n)}
    want=copy.deepcopy(last);want['roster_revision']=n+1;want['next_incarnation']['right']=n+1
    want['receipts'].append(rr)
    check(f'C1-failed-relaunch-{n}-never-reuses-incarnation',o.get('roster')==want,o)
    last=want
o,_=publish(last,'change-one/right/3')
check('C1-superseded-revert-cannot-publish',bool(o.get('error')),o)
o,_=call('reconcile',last,attempt_id='change-one/right/5')
check('C1-current-relaunch-remains-unpublished',o.get('state')=='unpublished',o)
o,_=publish(last,'change-one/right/5')
check('C1-current-relaunch-publishes-once',not o.get('error') and o.get('roster',{}).get('seats',{}).get('right',{}).get('incarnation')==5,o)

for label, args in [
    ('stale-revision',dict(expect_revision=0)),('other-launch',dict(launch_id='l-old')),
    ('unknown-kind',dict(kind='bogus')),('duplicate-kind',dict(kind='claude')),
    ('unknown-attempt-kind',dict(attempt_kind='force')),('wrong-seat',dict(seat='middle')),
    ('bad-change-id',dict(change_id='../other'))]:
    o,u=reserve(r0,**args)
    check('C1-reserve-refuses-'+label,bool(o.get('error')) and u==r0,o)

for label, mutate in [
    ('unknown-type',lambda r:r['receipts'][0].update(type='intent')),
    ('duplicate-reservation',lambda r:r['receipts'].append(copy.deepcopy(r['receipts'][0]))),
    ('wrong-attempt-id',lambda r:r['receipts'][0].update(attempt_id='change-one/right/77')),
    ('future-result',lambda r:r['receipts'][0].update(result_revision=77)),
    ('bad-base-tuple',lambda r:r['receipts'][0]['base_tuple'].update(kind='antigravity')),
    ('same-incarnation',lambda r:r['receipts'][0]['target_tuple'].update(incarnation=1)),
    ('unreserved-incarnation',lambda r:r['next_incarnation'].update(right=2)),
    ('foreign-launch',lambda r:r['receipts'][0].update(launch_id='l-unknown')),
    ('extra-field',lambda r:r['receipts'][0].update(success=True)),
    ('missing-field',lambda r:r['receipts'][0].pop('base_tuple'))]:
    bad=copy.deepcopy(r1);mutate(bad)
    o,_=call('validate',bad)
    check('C1-schema-refuses-'+label,bool(o.get('error')),o)

# Different change ids cannot reuse a burned seat incarnation either.
bad=copy.deepcopy(r1)
again={**copy.deepcopy(reservation),'change_id':'change-two','attempt_id':'change-two/right/2',
       'base_revision':2,'result_revision':3}
bad['receipts'].append(again);bad['roster_revision']=3
o,_=call('validate',bad)
check('C1-schema-refuses-incarnation-reuse-across-changes',bool(o.get('error')),o)

for label, mutate in [
    ('publication-without-reservation',lambda r:r['receipts'].pop(0)),
    ('duplicate-publication',lambda r:r['receipts'].append(copy.deepcopy(r['receipts'][-1]))),
    ('publication-other-target',lambda r:r['receipts'][-1]['target_tuple'].update(participant='codex',kind='codex')),
    ('publication-wrong-base-revision',lambda r:r['receipts'][-1].update(base_revision=1)),
    ('publication-wrong-kind',lambda r:r['receipts'][-1].update(attempt_kind='retry'))]:
    bad=copy.deepcopy(r2);mutate(bad)
    o,_=call('validate',bad)
    check('C1-schema-refuses-'+label,bool(o.get('error')),o)

o,_=call('validate',r0)
check('C1-existing-empty-receipts-still-valid',o.get('error') is None,o)
# Reviewed O1/O2: attempt labels bind to the ORIGINAL change intent, not the current occupant.
for label, r, args in [
    ('first-revert',r0,dict(kind='codex',attempt_kind='revert')),
    ('first-retry',r0,dict(attempt_kind='retry')),
    ('same-kind-initial',r0,dict(kind='codex')),
    ('second-initial',r1,dict()),
    ('retry-targets-previous',r1,dict(kind='codex',attempt_kind='retry')),
    ('relaunch-incoming-targets-previous',r2,dict(kind='codex',attempt_kind='relaunch-incoming')),
    ('revert-targets-incoming',r2,dict(attempt_kind='revert')),
    ('relaunch-previous-targets-incoming',r2,dict(attempt_kind='relaunch-previous')),
    ('same-change-other-seat',r1,dict(seat='left'))]:
    o,u=reserve(r,**args)
    check('O1-O2-refuses-'+label,bool(o.get('error')) and u==r,o)

# A new change can supersede a previous receipt run; the old id cannot then be reused.
new,_=reserve(r2,change='change-two',kind='codex')
check('O2-new-change-allowed',not new.get('error'),new)
if new.get('roster'):
    o,u=reserve(new['roster'],attempt_kind='retry')
    check('O2-old-change-id-cannot-reopen',bool(o.get('error')) and u==new['roster'],o)
else:
    check('O2-old-change-id-cannot-reopen',False,new)
for action in ('retry','relaunch-incoming'):
    o,_=reserve(r1,attempt_kind=action)
    check('O1-correct-'+action+'-allowed',not o.get('error'),o)

# Whole-history validation rejects tampering even without going through reserve.
for label, mutate in [
    ('initial-relabelled',lambda r:r['receipts'][0].update(attempt_kind='revert')),
    ('wrong-recovery-direction',lambda r:r['receipts'][-1].update(attempt_kind='retry'))]:
    bad=copy.deepcopy(r3);mutate(bad)
    o,_=call('validate',bad)
    check('O1-history-refuses-'+label,bool(o.get('error')),o)

# O4: diagnostic lookup is read-only; superseded evidence never grants publication.
for r, attempt, state in [(r0,'missing/right/2','unknown'),
    (r1,'change-one/right/2','unpublished'),(r2,'change-one/right/2','published'),
    (r3,'change-one/right/2','published-superseded'),(last,'change-one/right/3','unpublished-superseded')]:
    o,u=call('lookup',r,attempt_id=attempt)
    check('O4-lookup-'+state,o.get('state')==state and u==r,o)

# O3: digit-string inputs must not leak string incarnations/revisions into new evidence.
numeric=base();numeric['next_incarnation']['right']='2';numeric['roster_revision']='1'
o,_=reserve(numeric)
x=o.get('receipt',{})
check('O3-constructed-fields-are-JSON-numbers',
    all(type(v) is int for v in (x.get('target_tuple',{}).get('incarnation'),
        x.get('base_revision'),x.get('result_revision'),o.get('roster',{}).get('next_incarnation',{}).get('right'))),o)
print(f'agent-change receipts: {passed} passed, {failed} failed',flush=True)
sys.exit(bool(failed))
