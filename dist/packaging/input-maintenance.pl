# One retained-input action in an owned, single-threaded helper. No new input,
# caller-supplied worker/proof/action or live scheduler is connected here.
package MercuryInputMaintenance;
use strict;
use warnings;
use JSON::PP ();
use Cwd qw(abs_path);
use File::Basename qw(dirname);
require(dirname(abs_path(__FILE__)).'/input-recovery.pl');
require(dirname(abs_path(__FILE__)).'/input-queue-bridge.pl');
sub fail {die "input-maintenance: $_[0]\n"}
sub same {MercuryInputState::same(@_)}
sub copy {MercuryInputState::copy($_[0])}
sub budget {MercuryInputBoundary::budget($_[0])}
sub result {
    my ($s,$status,$reason,$r)=@_;
    my $out={status=>$status,reason=>$reason,durable=>JSON::PP::false};
    if($r) {
        MercuryInputQueueStore::durable($r);$out->{durable}=JSON::PP::true;
        $out->{receipt}=$r;$out->{handle}=MercuryInputState::handle($r->{value},$s->{seat});
    }
    return $out;
}
sub ownership {
    my ($s,$self,$owner,$clock)=@_;budget($s);
    return {owned=>1} if same($self->{process},$owner);
    my $p=MercuryInputProcess::prove_absence($owner,$s->{deadline});budget($s);
    return {owned=>1,absence=>$p->{proof}} if $p->{status} eq 'absent' && $p->{clock}{id} eq $clock;
    return {owned=>0,result=>result($s,'owned-by-other','previous-input-owner-not-proved-absent')};
}
sub stable {
    my ($ctx,$expected)=@_;my $r=MercuryInputStore::stabilize($ctx);MercuryInputQueueStore::durable($r);
    same({map {$_=>$r->{$_}} qw(value identity)},{map {$_=>$expected->{$_}} qw(value identity)})
        or fail('maintenance-ledger-changed');return $r;
}
sub inspect {
    my ($s,$ctx,$handle)=@_;my $r=MercuryInputStore::read_current($ctx) or fail('input-runtime-uninitialized');
    MercuryInputBoundary::physical($s,$r->{value});my $seat=MercuryInputState::checked($r->{value},$s->{seat},$handle);
    return {out=>result($s,'launcher-reconciliation-required','retired-runtime-needs-launcher-reconciliation')}
        if $seat->{scope_state} ne 'tracked';
    my $a=$seat->{active};
    # This branch precedes all queue observation, including initialization checks.
    if($a && $a->{operation} && $a->{operation}{stage}=~/\A(?:issued|unknown|fenced|retiring)\z/) {
        return {recover=>1,handle=>copy($handle)};
    }
    my $self=MercuryInputBoundary::worker($s,$seat);my $branch;
    if(!$a) {$branch='queue'}
    elsif($a->{operation}) {
        $a->{operation}{stage} eq 'reserved' or fail('unexpected-retained-operation');$branch='withdraw';
    }elsif($a->{queue} && $a->{queue}{stage} eq 'awaiting-association') {$branch='associate'}
    elsif($a->{terminal}) {$branch=$a->{queue}?'finish':'complete'}
    elsif($self->{clock}{now}>=$a->{origin}{budget}{deadline}) {$branch='expire'}
    else {
        return {out=>result($s,'needs-worker','waiting-for-previous-input-attempt-to-time-out')};
    }
    if($a) {
        my $proof=ownership($s,$self,$a->{owner}{process},$seat->{clock_id});return {out=>$proof->{result}} unless $proof->{owned};
        $r=stable($ctx,$r);
        if($proof->{absence}) {
            $r=MercuryInputBoundary::event($s,$ctx,$r,{type=>'adopt',worker=>$self->{process},absence=>$proof->{absence}});
        }
        if($branch eq 'withdraw' || $branch eq 'expire' || $branch eq 'complete') {
            my $event={type=>$branch};$event->{clock}=$self->{clock} if $branch eq 'expire';
            $r=MercuryInputBoundary::event($s,$ctx,$r,$event);
            my $status={withdraw=>'withdrawn',expire=>'expired',complete=>'completed'}->{$branch};
            return {out=>result($s,$status,'retained-input-'.$status,$r)};
        }
    }
    # The team lock stays held; the inspection input context closes before the
    # bridge opens its own input -> one queue boundary. Recheck the exact seat and
    # physical anchors there while permitting unrelated queue-only arrivals.
    return {branch=>$branch,handle=>MercuryInputState::handle($r->{value},$s->{seat}),
        seat=>copy($r->{value}{seats}{$s->{seat}}),self=>$self};
}
sub queue_action {
    my ($s,$outer,$plan)=@_;
    my $r=MercuryInputQueueBridge::boundary($outer,$s->{seat},$s->{deadline},0,sub {
        my ($b)=@_;MercuryInputBoundary::check_context($s,$b->{input});
        MercuryInputBoundary::physical($s,$b->{ledger}{value});
        my $seat=MercuryInputState::checked($b->{ledger}{value},$s->{seat},$plan->{handle});
        same($seat,$plan->{seat}) or fail('maintenance-seat-changed');
        my @protected=grep {$_->{stage} ne 'unclaimed'} @{$b->{queue}{value}{rows}};
        @protected<=1 or fail('multiple-protected-rows-reconciliation-required');
        my $branch=$plan->{branch};my $a=$seat->{active};
        if($branch eq 'associate' || $branch eq 'finish') {
            $a && same($a->{owner}{process},$plan->{self}{process}) or fail('maintenance-owner-changed');
            my $p={row_id=>$a->{origin}{row_id},sequence=>$a->{sequence},nonce=>$a->{origin}{nonce}};
            $s->{changed}=1;
            # Reuse the bridge's exact publication ordering and crash barriers.
            if($branch eq 'associate') {MercuryInputQueueBridge::associate($b,$p)}
            else {MercuryInputQueueBridge::finish_body($b,$p)}
            return result($s,$branch eq 'associate'?'associated':'completed','retained-queue-'.$branch,$b->{ledger});
        }
        !$a && $branch eq 'queue' or fail('unexpected-queue-maintenance');
        my $row=$protected[0];return result($s,'idle','no-retained-input-action') unless $row;
        my $claim=$row->{claim};my $event;
        if($row->{stage} eq 'claimed') {
            my $self=$plan->{self};
            $self->{clock}{id} eq $claim->{created}{clock_id} && $self->{clock}{now}>=$claim->{created}{monotonic}
                or fail('claim-clock-reconciliation-required');
            my $proof=ownership($s,$self,$claim->{worker},$seat->{clock_id});return $proof->{result} unless $proof->{owned};
            $event={type=>'abandon',proof=>{kind=>$proof->{absence}?'absent':'same-worker',process=>copy($claim->{worker})}};
        }elsif($row->{stage} eq 'associated') {$event={type=>'drop-replay'}}
        else {fail('protected-row-reconciliation-required')}
        $event->{row_id}=$row->{item}{id};$event->{ledger}=$b->{ledger}{value};
        $event->{ledger_handle}=MercuryInputState::handle($b->{ledger}{value},$s->{seat});
        # Validate before marking a possible publication. High-water alone is
        # never enough to release a claimed row or relabel it as a replay.
        MercuryInputQueueModel::transition($b->{queue}{value},MercuryInputQueueModel::handle($b->{queue}{value}),$event);
        $s->{changed}=1;MercuryInputQueueBridge::queue_event($b,$event);
        my $status=$event->{type} eq 'abandon'?'claim-released':'replay-removed';
        my $out=result($s,$status,'retained-queue-'.$status,$b->{ledger});$out->{queue_receipt}=$b->{queue};return $out;
    });return MercuryInputBoundary::unwrap($s,$r);
}
sub maintain_once {
    my ($binding,$name,$handle,$pin,$end)=@_;my $arity=scalar(@_);
    return MercuryInputBoundary::run('maintenance',$binding,$name,$end,$arity,sub {
        my ($s)=@_;my $plan=MercuryInputBoundary::with_team($s,sub {
            my ($outer)=@_;my $p=MercuryInputBoundary::input($s,$outer,sub {inspect($s,$_[0],$handle)});
            return $p if $p->{out} || $p->{recover};return {out=>queue_action($s,$outer,$p)};
        });
        if($plan->{recover}) {
            # Every ordered descriptor is closed before actual native recovery.
            # No second phase, prepare, consume, input permission or clock reset.
            $s->{changed}=1;
            my $r=MercuryInputRecovery::recover_once($binding,$name,$plan->{handle},$pin,$s->{deadline});
            $s->{changed}=0 if $r->{status} eq 'refused';return $r;
        }
        return $plan->{out};
    },undef);
}
1;
