# Shared current-plan state grammar for admission and lossless archival.
package MercuryPlanState;
use strict;
use warnings;
sub fail {die "plan state: $_[0]\n"}
sub plan_id {defined($_[0]) && !ref($_[0]) && $_[0] =~ /\A[A-Za-z0-9._-]{1,200}\z/ && $_[0] ne '.' && $_[0] ne '..'}
# Current coordinator writes use ISO local timestamps. Retain the integer form
# accepted by older admission readers, without accepting arbitrary date text.
sub timestamp {
    my ($v)=@_;return 0 unless defined($v) && !ref($v);
    return 1 if $v =~ /\A[0-9]+\z/;
    return 0 unless $v =~ /\A([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(?:Z|[+-](?:[01][0-9]|2[0-3]):?[0-5][0-9])\z/;
    my ($y,$m,$d,$h,$min,$sec)=($1,$2,$3,$4,$5,$6);
    return 0 unless $m>=1 && $m<=12 && $h<=23 && $min<=59 && $sec<=59;
    my @days=(31,($y%400==0 || $y%4==0 && $y%100!=0)?29:28,31,30,31,30,31,31,30,31,30,31);
    return $d>=1 && $d<=$days[$m-1];
}
sub parse {
    my ($raw,$pid,$known,$budget)=@_;my (%rows,$meta);
    plan_id($pid) && defined($raw) && !ref($raw) && length($raw)<=2097152 or fail('invalid-plan-state');
    for(split /\n/,$raw) {
        $budget->() if $budget;
        my @f=split /\t/,$_,-1;
        if(($f[0]//'') eq '_plan'){
            @f==5 && !$meta && $f[1] =~ /\A(?:started|paused|operator-review|complete|aborted)\z/
              && $f[2] =~ /\A[1-9][0-9]*\z/ && $f[3] eq $pid && timestamp($f[4]) or fail('invalid-plan-meta');$meta=\@f;
        }else{
            @f==9 && $f[0] =~ /\A[1-9][0-9]*\z/ && !exists($rows{$f[0]})
              && $f[1] =~ /\A(?:pending|dispatch-pending|impl-dispatched|awaiting-validation|done|operator-review)\z/
              && $f[2] =~ /\A[0-9]+\z/ && $f[3] =~ /\A(?:implementation|validation)\z/
              && $f[4] =~ /\A[0-9]+\z/ && $f[7] =~ /\A[0-9]+\z/ && timestamp($f[8])
              && ($f[1] eq 'pending' && $f[5] eq '' || $known->($f[5])) or fail('invalid-plan-row');$rows{$f[0]}=\@f;
        }
    }
    $meta && exists($rows{$meta->[2]}) or fail('invalid-plan-state');
    return {status=>$meta->[1],active=>$meta->[2],rows=>\%rows};
}
sub terminal {
    my ($s,$n,$pid)=@_;my $rows=$s->{rows};
    defined($n) && $n =~ /\A[1-9][0-9]*\z/ && $s->{active}<=$n && !grep {$_>$n} keys %$rows or fail('invalid-plan-position');
    if($s->{status} eq 'complete'){keys(%$rows)==$n && !grep {$_->[1] ne 'done'} values %$rows or fail('invalid-plan-completion')}
    elsif($s->{status} ne 'aborted'){fail("unfinished-plan: $pid")}
    return $s->{status};
}
1;
