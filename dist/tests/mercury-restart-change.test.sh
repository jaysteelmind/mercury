#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
exec perl -Ipackaging - <<'PERL'
use strict;
use warnings;
use Test::More;
use Storable qw(dclone);
use Cwd qw(abs_path);
require(abs_path('packaging/restart-change.pl'));
my ($k)=MercuryRoster::kinds(abs_path('.'));
my $r=MercuryRoster::begin_launch(MercuryRoster::default_roster($k),'old');
my $t={protocol_version=>1,project_id=>'alpha',revision=>1,phase=>'formed',lead=>'codex',reviewer=>'claude-code',
 history=>[],submissions=>{},scores=>{},roster=>$r};
my $w={protocol_version=>1,project_id=>'alpha',revision=>7,launch=>'old',ready=>{'claude-code'=>'a'x64,codex=>'a'x64},
 receipts=>{},asked=>1,continued=>1,standing_lead=>'codex',
 task=>{id=>'old-task',request=>'done',launch=>'old',status=>'complete',resume_policy=>'ask',author=>'claude-code'}};
sub shutdown_record {
 my ($s)=@_;
 return {protocol_version=>1,schema=>2,purpose=>'shutdown',phase=>'complete',project_id=>'alpha',collab=>'/c',
 launch_id=>$s->{roster}{launch_id},team_revision=>$s->{revision},seats=>dclone($s->{roster}{seats}),completed_at=>1,terminated_processes=>4,deadline_mono=>20,audit_drain=>"finished"};
}
my $a={team=>$t,workflow=>$w,shutdown=>shutdown_record($t),id=>'alpha',collab=>'/c',launch=>'new',seat=>'left',kind=>'antigravity',expect=>1};
my $orig=dclone($a);
sub change {MercuryRestart::prepare($_[0],$k)}
my $v=change($a);
is_deeply($a,$orig,'inputs preserved');
my $new=$v->{team};
is($new->{reviewer},'antigravity','review role follows seat');
is($new->{lead},'codex','lead unchanged');
is($new->{protocol_version},2,'older launchers fenced');
is($new->{assignment_revision},2,'assignment advanced');
is_deeply([map {$_->{type}} @{$new->{roster}{receipts}}],[qw(reservation publication)],'paired receipts');
is($new->{roster}{launch_id},'new','new launch');
is($new->{roster}{seats}{right}{incarnation},2,'survivor rebound');
is_deeply($v->{workflow}{ready},{},'no inherited readiness');
is_deeply($v->{workflow}{task},$w->{task},'terminal evidence preserved');
my $move={%$a,team=>$new,workflow=>$v->{workflow},shutdown=>shutdown_record($new),
 launch=>'move',expect=>$new->{roster}{roster_revision},seat=>'left',kind=>'claude',move_to=>'right'};
my $m=change($move);
is_deeply([@{$m->{team}}{qw(lead reviewer)}],[qw(antigravity claude-code)],'both roles follow seats');
is(scalar @{$m->{team}{roster}{receipts}},6,'both changes have paired receipts');
is($m->{team}{roster}{launch_id},'move','one launch for both changes');
ok(!eval {change({%$move,move_to=>'left'});1},'invalid move refused');
for my $case (
 ['missing teardown evidence',sub {delete $_[0]{shutdown}{terminated_processes}}],
 ['live task',sub {$_[0]{workflow}{task}{status}='active'}],
 ['paused',sub {$_[0]{workflow}{task}{status}='paused'}],
 ['delivery',sub {$_[0]{workflow}{delivery}={stage=>'pending'}}],
 ['projection',sub {$_[0]{workflow}{projection}={}}],
 ['stale',sub {$_[0]{expect}=0}],['reuse',sub {$_[0]{launch}='old'}],
 ['wrong project',sub {$_[0]{shutdown}{collab}='/other'}],
 ['stale workflow',sub {$_[0]{workflow}{launch}='older'}],
 ['other shutdown',sub {$_[0]{shutdown}{launch_id}='other'}],
 ['documents only',sub {$_[0]{shutdown}{purpose}='documents'}],
 ['incomplete',sub {$_[0]{shutdown}{phase}='closing'}],
 ['seat mismatch',sub {$_[0]{shutdown}{seats}{right}{incarnation}++}],
 ['team changed',sub {$_[0]{shutdown}{team_revision}++}],
 ['unsupported',sub {$_[0]{kind}='gemini'}],
 ['unchanged',sub {$_[0]{kind}='claude'}],
 ['competition',sub {$_[0]{team}{phase}='submissions';@{$_[0]{team}}{qw(lead reviewer)}=('unassigned')x2}],
) {
 my $b=dclone($a);$case->[1]->($b);my $before=dclone($b);
 eval {change($b)};ok($@,"refuse $case->[0]");is_deeply($b,$before,'refusal leaves inputs untouched');
}
my $back=change({%$a,team=>$new,workflow=>$v->{workflow},shutdown=>shutdown_record($new),
 launch=>'restore',expect=>$new->{roster}{roster_revision},kind=>'claude'});
is($back->{team}{reviewer},'claude-code','restore original');
ok(MercuryRoster::known($back->{team}{roster},'antigravity'),'retired identity retained');
is(scalar @{$back->{team}{roster}{receipts}},4,'restore appends history');
my $right=change({%$a,seat=>'right'});
is($right->{team}{lead},'antigravity','right replacement');
is($right->{workflow}{standing_lead},'unassigned','retired standing lead cleared');
done_testing;
PERL
