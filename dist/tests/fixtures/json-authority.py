"""Reuse decoded authority through real validators in both JSON::PP modes.

All records and the Perl environment are private fixtures; no runtime operations.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(sys.argv[1]).resolve()
DRIVER = r'''
use JSON::PP;
require "$ARGV[0]/packaging/live-admission.pl";
my ($k,$e)=MercuryRoster::kinds($ARGV[0]);die $e unless $k;
my $j=JSON::PP->new->canonical;
my $a=$j->decode(do{local $/;<STDIN>});my $before=$j->encode($a);my $out;
eval {
 my $op=$a->{op};
 if($op eq 'mode'){
  my $n=$j->decode('[7]')->[0];my $key="$n";
  my $flag_mode=$j->encode([$n]) eq '["7"]';
  die 'requested JSON mode not active' unless $ENV{PERL_JSON_PP_USE_B}=~/\A[01]\z/;
  die 'forced flag-based detection not active' if $ENV{PERL_JSON_PP_USE_B} eq '1' && !$flag_mode;
  # Older runtimes may already use flag-based detection in their default mode.
  $out={perl=>0+$],json_pp=>$JSON::PP::VERSION,mode=>$ENV{PERL_JSON_PP_USE_B},flag_detection=>!!$flag_mode};
 } elsif($op eq 'compare'){
  my $v=$a->{value};my $digest=MercuryAdmission::digest($v);
  my $copy=MercuryChange::copy($v);
  die 'copy differs' unless MercuryChange::same($v,$copy);
  die 'comparison/digest changed' unless MercuryAdmission::digest($v) eq $digest;
  $copy->{number}='7';die 'quoted number compared equal' if MercuryChange::same($v,$copy);
 } elsif($op eq 'integer'){
  for my $case(@{$a->{cases}}){die 'integer grammar changed' unless !!MercuryRoster::_int($case->{value}) == !!$case->{valid}}
 } elsif($op eq 'roster'){
  my $r=$a->{roster};
  for(1..3){my $error=MercuryRoster::validate($r,$k);die $error if defined $error}
 } elsif($op eq 'receipts'){
  my $reserve=MercuryRoster::reserve_change_attempt($a->{roster},$k,$a->{args});
  my $r=$reserve->{roster};my $saved=$j->encode($r);my $id=$reserve->{receipt}{attempt_id};
  die 'new reservation counters are not numbers' unless $j->encode([$r->{roster_revision},$r->{next_incarnation}{right}]) eq '[2,3]';
  my $m=MercuryRoster::reconcile_change_attempt($r,$k,$id);
  die 'reservation reconciliation' unless $m->{state} eq 'unpublished' && $j->encode($r) eq $saved;
  my $pub=MercuryRoster::publish_change_attempt($r,$k,{attempt_id=>$id,expect_revision=>2});
  die 'publication mutated reservation' unless $j->encode($r) eq $saved;
  my $p=$pub->{roster};my $published=$j->encode($p);
  die 'new publication revision is not a number' unless $j->encode([$p->{roster_revision}]) eq '[3]';
  $m=MercuryRoster::reconcile_change_attempt($p,$k,$id);
  my $again=MercuryRoster::publish_change_attempt($p,$k,{attempt_id=>$id,expect_revision=>2});
  die 'publication replay changed evidence' unless $m->{state} eq 'published' && $again->{replayed} && $j->encode($p) eq $published && MercuryChange::same($p,$again->{roster});
 } elsif($op eq 'launch'){
  my $r=MercuryChange::copy($a->{roster});MercuryRoster::begin_launch($r,'l-two');
  my $error=MercuryRoster::validate($r,$k);die $error if defined $error;
  die 'new launch counters are not numbers' unless $j->encode([$r->{roster_revision},$r->{next_incarnation}{left},$r->{next_incarnation}{right},$r->{seats}{left}{incarnation},$r->{seats}{right}{incarnation}]) eq '[2,3,3,2,2]';
 } elsif($op eq 'workflow'){
  my $w=$a->{workflow};my $digest=MercuryChange::workflow_authority_digest($w,'claude-code');
  for(1..2){MercuryWorkflowModel::check_state($w,'fixture',$a->{roster})}
  die 'workflow digest changed' unless MercuryChange::workflow_authority_digest($w,'claude-code') eq $digest;
 } elsif($op eq 'journal'){
  my $s=$a->{journal};my $store={id=>'fixture',identity=>$s->{collaboration},kinds=>$k};
  my $immutable=MercuryChange::immutable($s);my $digest=MercuryAdmission::digest($s);
  for(1..2){MercuryChange::validate($store,$s)}
  die 'journal validation changed evidence' unless MercuryChange::same($immutable,MercuryChange::immutable($s)) && MercuryAdmission::digest($s) eq $digest;
 } elsif($op eq 'delivery'){
  my $v=$a->{delivery};my $token=MercuryDelivery::encode_token($v);
  my $read=MercuryDelivery::decode_token($token);
  die 'decoded delivery changed' unless MercuryChange::same($v,$read) && MercuryDelivery::encode_token($read) eq $token;
  die 'repeated decode differs' unless MercuryChange::same($read,MercuryDelivery::decode_token($token));
 } else {die 'unknown fixture operation'}
 die 'operation mutated input JSON types or values' unless $j->encode($a) eq $before;
 $out={ok=>JSON::PP::true,%{$out//{}}};1;
} or $out={error=>"$@"};print $j->encode($out);
'''
passed = failed = 0
with tempfile.TemporaryDirectory(prefix='mercury-json-authority-') as td:
    env = dict(PATH='/usr/bin:/bin', HOME=td, TMPDIR=td, LANG='C.UTF-8',
               PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B', '0'))
    def check(name, label=None, **args):
        global passed, failed
        p = subprocess.run(['perl', '-e', DRIVER, str(ROOT)], input=json.dumps(dict(op=name, **args)),
                           text=True, capture_output=True, timeout=5, env=env)
        result = json.loads(p.stdout) if p.returncode == 0 else dict(error=p.stderr)
        if result.get('ok'):
            passed += 1
            print('PASS JSON-authority-'+(label or name), result if name == 'mode' else '', flush=True)
        else:
            failed += 1
            print('FAIL JSON-authority-'+(label or name), result, flush=True)
    check('mode')
    check('compare', value=dict(number=7, text='7', flag=True, empty=None))
    check('integer', cases=[dict(value=v, valid=ok) for v, ok in
          [(0, True), (7, True), (9999999999999999, True), ('7', True), ('07', False),
           ('1.5', False), (-1, False), (1.5, False), (None, False), (True, False), ([], False)]])
    roster = dict(schema=1, roster_revision=1,
        seats=dict(left=dict(participant='claude-code', kind='claude', incarnation=1),
                   right=dict(participant='codex', kind='codex', incarnation=1)),
        known=[dict(participant='claude-code', kind='claude'), dict(participant='codex', kind='codex')],
        next_incarnation=dict(left=2, right=2), receipts=[], launch_id='l-one', launches=['l-one'],
        binding=dict(mode='strict', since_launch='l-one', since_roster_revision=1))
    check('roster', roster=roster)
    check('receipts', roster=roster, args=dict(change_id='change-one', launch_id='l-one', seat='right',
          kind='antigravity', attempt_kind='initial', expect_revision=1))
    strings = json.loads(json.dumps(roster))
    strings['roster_revision'] = '1'
    strings['next_incarnation']['right'] = '2'
    strings['next_incarnation']['left'] = '2'
    check('receipts', label='receipts-string-counters', roster=strings,
          args=dict(change_id='change-one', launch_id='l-one', seat='right',
                    kind='antigravity', attempt_kind='initial', expect_revision='1'))
    check('launch', roster=roster)
    check('launch', label='launch-string-counters', roster=strings)
    workflow = dict(protocol_version=1, project_id='fixture', revision=4, launch='l-one', ready={},
                    receipts={}, receipt_assignments={}, asked=0, continued=1, standing_lead='codex',
                    task=None, sequence=1, delivery=dict(id='a'*64, to='codex', **{'from':'claude-code'},
                    kind='result', stage='accepted', implementer='codex', return_to='codex', progress_at=12))
    check('workflow', workflow=workflow, roster=roster)
    identity = dict(path=td, device=Path(td).stat().st_dev, inode=Path(td).stat().st_ino)
    journal = dict(schema=1, revision=1, change_id='change-one', project_id='fixture', collaboration=identity,
        source_app=dict(path=str(ROOT), device=ROOT.stat().st_dev, inode=ROOT.stat().st_ino), launch_id='l-one',
        seat='right', original_tuple=roster['seats']['right'], staying_tuple=roster['seats']['left'],
        target=dict(participant='antigravity', kind='antigravity'), operator_request='Fixture replacement',
        authority=dict(roster_revision=1, team_revision=2, assignment_revision=2, mode_revision=0,
                       work_mode='dual', active_agent='unassigned', lead='codex', reviewer='claude-code', workflow_revision=4),
        admission={k:hashlib.sha256(b'fixture').hexdigest() for k in
                   ('team','workflow','handoff','claims','plan','lifecycle','runtime')},
        phase='requested', attempts=[], current_attempt=None, conflict=None)
    check('journal', journal=journal)
    check('delivery', delivery=dict(schema=1, project_id='fixture', collaboration=identity, mode='strict',
          launch='l-one', seat='right', participant='codex', kind='codex', incarnation=1))
print(f'JSON authority: {passed} passed, {failed} failed', flush=True)
sys.exit(bool(failed))
