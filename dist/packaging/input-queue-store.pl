# Typed queue storage and durable initialization. No launcher/provider authority
# or live caller. The caller must prove fresh-runtime/old-state prerequisites.
package MercuryInputQueueStore;
use strict;
use warnings;
use File::Basename qw(dirname);
require(dirname(__FILE__).'/input-store.pl');
require(dirname(__FILE__).'/input-queue-model.pl');
sub fail {die "input-queue-store: $_[0]\n"}
sub same {MercuryInputState::same(@_)}
sub digest {MercuryInputState::digest($_[0])}
sub context {
    my ($s)=@_;MercuryInputFileStore::context($s);
    $s->{layout}=~/\Aqueue-(?:left|right)\z/ or fail('queue-context-required');
    return substr($s->{layout},6);
}
sub value_seat {
    my ($s,$v)=@_;my $seat=context($s);MercuryInputQueueModel::validate($v);
    $v->{seat} eq $seat or fail('queue-seat-mismatch');
}
sub durable {my ($r)=@_;$r && $r->{durable} or fail('durable-observation-required');return $r}
sub with_queue {
    my ($outer,$seat,$end,$code)=@_;
    my $layout=MercuryInputQueueModel::seat_ok($seat)?'queue-'.$seat:'';
    return MercuryInputFileStore::with_file($layout,$outer,$end,\&MercuryInputQueueModel::validate,$code);
}
sub with_existing_queue {
    my ($outer,$seat,$end,$code)=@_;
    my $layout=MercuryInputQueueModel::seat_ok($seat)?'queue-'.$seat:'';
    return MercuryInputFileStore::with_existing_file($layout,$outer,$end,\&MercuryInputQueueModel::validate,$code);
}
sub read_current {
    my ($s)=@_;context($s);my $r=MercuryInputFileStore::read_current($s);
    value_seat($s,$r->{value}) if $r;return $r;
}
sub stabilize {
    my ($s)=@_;context($s);my $r=durable(MercuryInputFileStore::stabilize($s));
    value_seat($s,$r->{value});return $r;
}
sub publish {
    my ($s,$expected,$v)=@_;value_seat($s,$v);
    return durable(MercuryInputFileStore::publish($s,$expected,$v));
}
sub enqueue {
    my ($outer,$seat,$end,$id,$item,$coalesce)=@_;
    return with_existing_queue($outer,$seat,$end,sub {
        my ($s)=@_;read_current($s) or fail('input-queue-uninitialized');
        my $r=stabilize($s);my $v=$r->{value};
        MercuryInputState::nonce($id) && $v->{queue_id} eq $id or fail('queue-identity-mismatch');
        my $next=MercuryInputQueueModel::transition($v,MercuryInputQueueModel::handle($v),
            {type=>'enqueue',item=>$item,handoff_coalesce=>$coalesce});
        return publish($s,$r->{identity},$next);
    });
}
# Caller already owns the real team/input locks. The same absolute deadline is
# inherited by the queue boundary. Every publication is marked in both contexts.
sub bootstrap {
    my ($input,$outer,$seat,$end,$id)=@_;MercuryInputStore::context($input);
    my $ledger=durable(MercuryInputStore::stabilize($input));
    return with_queue($outer,$seat,$end,sub {
        my ($queue)=@_;
        my $pending=MercuryInputQueueModel::initialize(
            {map {$_=>$ledger->{value}{$_}} qw(project_id collaboration)},$seat,$id);
        my $hash=digest($pending);my $q=read_current($queue);
        $q=stabilize($queue) if $q;
        my $marker=$ledger->{value}{seats}{$seat}{queue_bootstrap};
        if(!$marker) {
            !$q or fail('orphan-queue-without-initialization-marker');
            $ledger=durable(MercuryInputStore::apply_event($input,$seat,MercuryInputState::handle($ledger->{value},$seat),
                {type=>'queue-reserve',queue_id=>$id,pending_sha256=>$hash}));
            $marker=$ledger->{value}{seats}{$seat}{queue_bootstrap};
            # QUEUE_BOOTSTRAP_RESERVED
        }
        $marker->{queue_id} eq $id && $marker->{pending_sha256} eq $hash or fail('queue-identity-mismatch');
        if($marker->{phase} eq 'reserved') {
            if(!$q) {$q=publish($queue,undef,$pending)}
            else {same($q->{value},$pending) or fail('reserved-queue-not-pending')}
            durable($q);
            # QUEUE_BOOTSTRAP_PENDING
            $ledger=durable(MercuryInputStore::apply_event($input,$seat,MercuryInputState::handle($ledger->{value},$seat),
                {type=>'queue-confirm',queue_id=>$id,pending_sha256=>$hash,ledger_sha256=>digest($ledger->{value})}));
            $marker=$ledger->{value}{seats}{$seat}{queue_bootstrap};
            # QUEUE_BOOTSTRAP_INITIALIZED
        }
        $q or fail('initialized-queue-missing');
        my $proof={pending_sha256=>$hash,ledger_sha256=>$marker->{ledger_sha256}};
        if($q->{value}{phase} eq 'pending') {
            same($q->{value},$pending) or fail('initialized-queue-not-pending');
            my $next=MercuryInputQueueModel::transition($q->{value},MercuryInputQueueModel::handle($q->{value}),
                {type=>'ready',proof=>{queue_id=>$id,%$proof}});
            $q=publish($queue,$q->{identity},$next);
            # QUEUE_BOOTSTRAP_READY
        }
        $q->{value}{queue_id} eq $id && same($q->{value}{bootstrap},$proof) or fail('queue-bootstrap-receipt-mismatch');
        return {ledger=>$ledger,queue=>$q};
    });
}
1;
