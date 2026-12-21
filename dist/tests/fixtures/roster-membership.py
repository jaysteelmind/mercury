"""Receipt membership semantics and total launch-array growth; no live state."""
from pathlib import Path
import json,os,subprocess,sys,tempfile

ROOT=Path(sys.argv[1]).resolve()
DRIVER=r'''
use strict;use warnings;use JSON::PP ();use Storable qw(dclone);
require $ARGV[0];
my ($k,$why)=MercuryRoster::kinds($ARGV[1]);die $why unless $k;
my $json=JSON::PP->new->utf8->canonical;my @checks;my @growth;
sub check {my ($name,$ok,$detail)=@_;push @checks,{name=>$name,ok=>$ok?JSON::PP::true:JSON::PP::false,detail=>$detail}}
sub roster {
    my ($launches,$receipts)=@_;my $r=MercuryRoster::default_roster($k);
    MercuryRoster::begin_launch($r,'l-current');
    $r->{launches}=[(map {'l-old-'.$_} 1..$launches),'l-current'];
    my $base={%{$r->{seats}{right}}};
    for my $i(0..$receipts-1) {
        my $n=$i+2;my $id='change-'.$i;
        push @{$r->{receipts}},{type=>'reservation',change_id=>$id,attempt_id=>"$id/right/$n",
            attempt_kind=>'initial',launch_id=>'l-current',seat=>'right',base_revision=>$i+1,result_revision=>$i+2,
            base_tuple=>{%$base},target_tuple=>{participant=>$k->{antigravity}{participant},kind=>'antigravity',incarnation=>$n}};
    }
    $r->{roster_revision}=$receipts+1;$r->{next_incarnation}{right}=$receipts+2;return $r;
}
sub validate {MercuryRoster::validate($_[0],$k)}
my $r=roster(6,6);
check('empty-receipts',!defined(validate(roster(6,0))));
check('implicit-default-roster',!defined(validate(MercuryRoster::default_roster($k))));
check('current-receipt-launch',!defined(validate($r)));
for my $launch(qw(l-old-1 l-old-3 l-old-6 l-current)) {
    my $v=dclone($r);$v->{receipts}[-1]{launch_id}=$launch;
    check('allocated-launch-'.$launch,!defined(validate($v)));
}
my $mixed=dclone($r);
for my $i(0..5) {$mixed->{receipts}[$i]{launch_id}=$mixed->{launches}[$i]}
check('multiple-historical-launches',!defined(validate($mixed)));
for my $case(
    ['absent','l-missing'],['bad-syntax','bad/launch'],['null',undef],
    ['array',[]],['object',{}],['boolean',JSON::PP::true]) {
    my ($label,$launch)=@$case;my $v=dclone($r);$v->{receipts}[-1]{launch_id}=$launch;
    my $error=validate($v);
    check('receipt-launch-refuses-'.$label,defined($error) && $error eq 'invalid change receipt launch',$error);
}
for my $case(
    ['duplicate',sub {push @{$_[0]{launches}},'l-current'},'invalid launch record'],
    ['empty',sub {$_[0]{launches}=[]},'strict roster without its launch record'],
    ['bad-type',sub {$_[0]{launches}[0]={}},'invalid launch record'],
    ['bad-syntax',sub {$_[0]{launches}[0]='bad/launch'},'invalid launch record'],
    ['missing-current',sub {$_[0]{launch_id}='l-missing'},'launch record misses the current or first launch'],
    ['missing-first',sub {$_[0]{binding}{since_launch}='l-missing'},'launch record misses the current or first launch'],
    ['order',sub {unshift @{$_[0]{launches}},pop @{$_[0]{launches}}},'current launch is not the latest allocated']) {
    my ($label,$change,$want)=@$case;my $v=dclone($r);$change->($v);my $error=validate($v);
    check('allocation-refuses-'.$label,defined($error) && $error eq $want,$error);
}
my $legacy=dclone($r);delete @{$legacy}{qw(binding launch_id launches)};
check('non-strict-receipts-refuse-before-index',(validate($legacy)//'') eq 'change receipts without strict binding');
for my $case(['number-number',7,7],['number-string',7,'7'],['string-number','7',7],['string-string','7','7']) {
    my ($label,$allocated,$used)=@$case;my $v=dclone($r);$v->{launches}[0]=$allocated;$v->{receipts}[-1]{launch_id}=$used;
    my $error=validate($v);my $after=$json->encode($v);my $again=validate($v);
    check('scalar-membership-'.$label,!defined($error) && !defined($again),$error);
    check('scalar-repeat-bytes-'.$label,$json->encode($v) eq $after);
}
for my $case(['first','l-old-1',1],['current','l-current',1],['unused','l-unused',0]) {
    check('allocation-anti-reuse-'.$case->[0],MercuryRoster::launch_used($r,$case->[1])==$case->[2]);
}
my $changing=dclone($r);$changing->{receipts}[0]{launch_id}='l-old-1';
check('fresh-index-initial',!defined(validate($changing)));
shift @{$changing->{launches}};
check('fresh-index-removal',(validate($changing)//'') eq 'invalid change receipt launch');
unshift @{$changing->{launches}},'l-old-1';
check('fresh-index-restored',!defined(validate($changing)));
my $other=dclone($changing);$other->{launches}[0]='l-other';
check('fresh-index-other-roster',(validate($other)//'') eq 'invalid change receipt launch');
$other->{receipts}[0]{launch_id}='l-other';
check('fresh-index-other-roster-repaired',!defined(validate($other)));
my $empty_first=roster(2,0);validate($empty_first);
my $after_empty=roster(2,2);$after_empty->{launches}[0]='l-new';$after_empty->{receipts}[0]{launch_id}='l-new';
check('empty-call-does-not-prime-index',!defined(validate($after_empty)));

{
    package MercuryFixture::Launches;
    sub TIEARRAY {bless {values=>$_[1],fetches=>0,sizes=>0,throw_after=>$_[2]},$_[0]}
    sub FETCHSIZE {$_[0]{sizes}++;scalar @{$_[0]{values}}}
    sub FETCH {my ($s,$i)=@_;$s->{fetches}++;die "fixture-array-interrupted\n" if defined($s->{throw_after}) && $s->{fetches}>$s->{throw_after};return $s->{values}[$i]}
    sub STORE {$_[0]{values}[$_[1]]=$_[2]}
}
my $interrupted=roster(6,6);my @throws;tie @throws,'MercuryFixture::Launches',$interrupted->{launches},2;
$interrupted->{launches}=\@throws;my $exception;eval {validate($interrupted);1} or $exception="$@";
check('validation-exception-propagates',defined($exception) && $exception=~/fixture-array-interrupted/,$exception);
check('fresh-index-after-exception',!defined(validate($other)));

check('receipt-helper-not-exported',!defined(MercuryRoster->can('validate_change_receipts')));
my $direct=roster(6,6);push @{$direct->{launches}},'l-current';
my %known=map {$_->{participant}=>$_->{kind}} @{$direct->{known}};my $direct_error;
eval {MercuryRoster::validate_change_receipts($direct,$k,\%known);1} or $direct_error="$@";
check('receipt-helper-direct-call-unsupported',defined($direct_error) && $direct_error=~/Undefined subroutine/,$direct_error);
check('canonical-entry-still-rejects-unvalidated-launches',(validate($direct)//'') eq 'invalid launch record');

for my $shape([1024,64],[2048,128],[4096,256],[4096,0]) {
    my ($prior,$receipts)=@$shape;my $v=roster($prior,$receipts);my @counted;
    my $counter=tie @counted,'MercuryFixture::Launches',$v->{launches},undef;$v->{launches}=\@counted;
    my $error=validate($v);my $launches=$prior+1;my $ceiling=4*($launches+$receipts+1);
    my $row={launches=>$launches,receipts=>$receipts,fetches=>$counter->{fetches},ceiling=>$ceiling,error=>$error};push @growth,$row;
    check("growth-valid-$prior-$receipts",!defined($error),$row);
    check("growth-linear-$prior-$receipts",$counter->{fetches}<=$ceiling,$row);
}
print $json->encode({checks=>\@checks,growth=>\@growth}),"\n";
'''

with tempfile.TemporaryDirectory(prefix='mercury-roster-membership-test-') as td:
    env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'))
    r=subprocess.run(['perl','-e',DRIVER,str(ROOT/'packaging/roster.pl'),str(ROOT)],env=env,text=True,capture_output=True,timeout=45)
    if r.returncode or r.stderr:
        print('FAIL fixture-execution -- '+r.stderr[-1200:])
        print('0 passed; 1 failed')
        raise SystemExit(1)
    result=json.loads(r.stdout)
passed=failed=0
for row in result['checks']:
    if row['ok']:
        passed+=1;print('PASS '+row['name'])
    else:
        failed+=1;print('FAIL '+row['name']+' -- '+json.dumps(row['detail'],sort_keys=True))
print('growth observations: '+json.dumps(result['growth'],sort_keys=True))
print(f'{passed} passed; {failed} failed',flush=True)
raise SystemExit(bool(failed))
