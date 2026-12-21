# Durable delivery bookkeeping only. Callers prove dispatch/inbox, worker absence
# and launcher observations. No tmux/input action or live caller is connected.
package MercuryInputQueueBridge;
use strict;
use warnings;
use JSON::PP ();
use File::Basename qw(dirname);
require(dirname(__FILE__).'/input-queue-store.pl');
sub fail {die "input-queue-bridge: $_[0]\n"}
sub exact {MercuryInputState::exact(@_)}
sub same {MercuryInputState::same(@_)}
sub digest {MercuryInputState::digest($_[0])}
sub durable {MercuryInputQueueStore::durable($_[0])}
sub unwrap {my ($r,$label)=@_;$r->{status} eq 'ok' or fail(($label//'queue').': '.$r->{reason});return $r->{result}}
sub marker {
    my ($v,$seat)=@_;my $m=$v->{seats}{$seat}{queue_bootstrap};
    $m && $m->{phase} eq 'initialized' or fail('input-unavailable-queue-bootstrap-'.$seat);return $m;
}
sub ready {
    my ($l,$seat,$q)=@_;my $m=marker($l->{value},$seat);
    $q or fail('initialized-queue-missing-'.$seat);durable($q);
    $q->{value}{phase} eq 'ready' && $q->{value}{queue_id} eq $m->{queue_id}
        && same($q->{value}{bootstrap},{map {$_=>$m->{$_}} qw(pending_sha256 ledger_sha256)})
        or fail('queue-bootstrap-reconciliation-required-'.$seat);
}
sub boundary {
    my ($outer,$seat,$end,$new,$code)=@_;
    return MercuryInputStore::with_existing_store($outer,$end,sub {
        my ($input)=@_;MercuryInputQueueModel::seat_ok($seat) or fail('invalid-seat');
        my $l=durable(MercuryInputStore::stabilize($input));
        marker($l->{value},$_) for $new?qw(left right):($seat);
        # The initialized marker precedes ready publication. A new start must
        # observe the partner's actual ready record as well. The input lock
        # excludes bootstrap/bridge changes; queue-only arrivals preserve ready.
        if($new) {
            for my $peer(grep {$_ ne $seat} qw(left right)) {
                unwrap(MercuryInputQueueStore::with_existing_queue($outer,$peer,$end,sub {
                    my ($q)=@_;MercuryInputQueueStore::read_current($q) or fail('initialized-queue-missing-'.$peer);
                    my $r=MercuryInputQueueStore::stabilize($q);ready($l,$peer,$r);return $r;
                }),$peer);
            }
        }
        return unwrap(MercuryInputQueueStore::with_existing_queue($outer,$seat,$end,sub {
            my ($queue)=@_;MercuryInputQueueStore::read_current($queue) or fail('initialized-queue-missing-'.$seat);
            my $q=MercuryInputQueueStore::stabilize($queue);ready($l,$seat,$q);
            return $code->({input=>$input,queue_context=>$queue,ledger=>$l,queue=>$q,seat=>$seat});
        }),$seat);
    });
}
sub ledger_event {
    my ($b,$event)=@_;$b->{ledger}=durable(MercuryInputStore::apply_event($b->{input},$b->{seat},
        MercuryInputState::handle($b->{ledger}{value},$b->{seat}),$event));
}
sub queue_event {
    my ($b,$event)=@_;my $q=$b->{queue};my $v=MercuryInputQueueModel::transition($q->{value},MercuryInputQueueModel::handle($q->{value}),$event);
    $b->{queue}=MercuryInputQueueStore::publish($b->{queue_context},$q->{identity},$v) unless same($q->{value},$v);
    durable($b->{queue});
}
sub seat {$_[0]{ledger}{value}{seats}{$_[0]{seat}}}
sub model_context {
    my ($b)=@_;my $a=seat($b)->{active};
    return (ledger=>$b->{ledger}{value},ledger_handle=>MercuryInputState::handle($b->{ledger}{value},$b->{seat}),worker=>$a->{owner}{process});
}
sub pointer {
    my ($p)=@_;exact($p,'row_id sequence nonce') && MercuryInputState::nonce($p->{row_id})
        && MercuryInputState::integer($p->{sequence},1) && MercuryInputState::nonce($p->{nonce}) or fail('invalid-episode-reference');
}
sub active {
    my ($b,$p)=@_;pointer($p);my $a=seat($b)->{active};
    $a && $a->{origin}{kind} eq 'delivery' && defined($a->{origin}{row_id}) && $a->{origin}{row_id} eq $p->{row_id}
        && $a->{sequence}==$p->{sequence} && $a->{origin}{nonce} eq $p->{nonce} or fail('queued-episode-reconciliation-required');return $a;
}
sub owned {
    my ($b,$r)=@_;exact($r,'episode worker absence') or fail('invalid-continuation');my $a=active($b,$r->{episode});
    MercuryInputState::process($r->{worker});
    if(!same($r->{worker},$a->{owner}{process})) {ledger_event($b,{type=>'adopt',worker=>$r->{worker},absence=>$r->{absence}})}
    return seat($b)->{active};
}
sub result {my ($b,$phase,$p)=@_;return {phase=>$phase,episode=>$p,ledger=>$b->{ledger},queue=>$b->{queue}}}
sub describe {
    my ($l,$name,$q,$clock)=@_;my $s=$l->{value}{seats}{$name};my $a=$s->{active};
    my @protected=grep {$_->{stage} ne 'unclaimed'} @{$q->{value}{rows}};
    @protected<=1 or fail('multiple-protected-rows-'.$name);
    my $v={phase=>$a?'in-flight':'idle',reason=>undef,row_id=>undef,age_seconds=>undef,
        in_flight=>$a?1:0,queued=>scalar(@{$q->{value}{rows}})-scalar(@protected)};
    if(my $r=$protected[0]) {
        my $c=$r->{claim};my $matches=$a && defined($a->{origin}{row_id}) && $a->{origin}{row_id} eq $r->{item}{id}
            && $a->{sequence}==$c->{sequence} && $a->{origin}{nonce} eq $c->{nonce} && $a->{origin_digest} eq $c->{origin_sha256};
        $v->{row_id}=$r->{item}{id};$v->{in_flight}=1+($a&&!$matches?1:0);
        if($clock->{id} eq $c->{created}{clock_id} && $clock->{now}>=$c->{created}{monotonic}) {$v->{age_seconds}=$clock->{now}-$c->{created}{monotonic}}
        $v->{phase}=$matches&&$r->{stage} eq 'associated'?'in-flight':'blocked';
        $v->{reason}=$matches?($r->{stage} eq 'claimed'?'queue-association-repair-required':undef):'claimed-row-reconciliation-required';
    }
    my ($in_flight,$queued)=(0+$v->{in_flight},0+$v->{queued});
    $v->{message}="$in_flight in flight + $queued queued";
    if($v->{row_id}) {
        my $age=defined($v->{age_seconds})?0+$v->{age_seconds}:undef;
        $v->{message}.='; row '.$v->{row_id}.'; age '.(defined($age)?$age.' seconds':'unavailable for this clock');
    }
    $v->{message}.='; '.$v->{reason}.'. Automatic input is paused.' if $v->{reason};return $v;
}
sub new_gate {
    my ($b,$r)=@_;MercuryInputState::observation_clock($r->{clock});
    my $view=describe($b->{ledger},$b->{seat},$b->{queue},$r->{clock});
    !grep {$_->{stage} ne 'unclaimed'} @{$b->{queue}{value}{rows}} or fail('claimed-row-reconciliation-required: '.$view->{message});
    MercuryInputState::checked($b->{ledger}{value},$b->{seat},$r->{predecessor});
    !seat($b)->{active} or fail('input-episode-pending');
    # Validate the actual captured start clock before the first publication.
    MercuryInputState::transition($b->{ledger}{value},$b->{seat},$r->{predecessor},
        {type=>'start',origin=>$r->{origin},worker=>$r->{worker},clock=>$r->{clock}});
}
sub associate {
    my ($b,$p)=@_;my $a=active($b,$p);
    queue_event($b,{type=>'associate',row_id=>$p->{row_id},model_context($b)});
    # QUEUE_BRIDGE_ASSOCIATION
    if($a->{queue}{stage} eq 'awaiting-association') {
        ledger_event($b,{type=>'associate',receipt=>{%$p,queue_sha256=>$b->{queue}{identity}{sha256}}});
    }
    # QUEUE_BRIDGE_RECEIPT
    return result($b,'associated',$p);
}
sub start_queued {
    my ($outer,$name,$end,$r)=@_;
    return boundary($outer,$name,$end,1,sub {
        my ($b)=@_;exact($r,'row_id row_sha256 predecessor origin worker clock') && MercuryInputState::hash_ok($r->{row_sha256}) or fail('invalid-queued-start');
        new_gate($b,$r);my $row=MercuryInputQueueModel::selected($b->{queue}{value},$r->{row_id});
        $row && digest($row->{item}) eq $r->{row_sha256} or fail('selected-row-changed');
        queue_event($b,{type=>'claim',row_id=>$r->{row_id},ledger=>$b->{ledger}{value},ledger_handle=>$r->{predecessor},origin=>$r->{origin},worker=>$r->{worker}});
        # QUEUE_BRIDGE_CLAIM
        ledger_event($b,{type=>'start',origin=>$r->{origin},worker=>$r->{worker},clock=>$r->{clock}});
        # QUEUE_BRIDGE_START
        return associate($b,{row_id=>$r->{row_id},sequence=>seat($b)->{active}{sequence},nonce=>$r->{origin}{nonce}});
    });
}
sub start_direct {
    my ($outer,$name,$end,$r)=@_;
    return boundary($outer,$name,$end,1,sub {
        my ($b)=@_;exact($r,'predecessor origin worker clock') or fail('invalid-direct-start');new_gate($b,$r);
        $r->{origin}{kind} ne 'delivery' || !defined($r->{origin}{row_id}) or fail('direct-start-cannot-acquire-row');
        ledger_event($b,{type=>'start',origin=>$r->{origin},worker=>$r->{worker},clock=>$r->{clock}});
        return result($b,'started',undef);
    });
}
sub repair {
    my ($outer,$name,$end,$r)=@_;
    return boundary($outer,$name,$end,0,sub {my ($b)=@_;owned($b,$r);return associate($b,$r->{episode})});
}
sub claimed_pointer {
    my ($b,$p)=@_;pointer($p);my $row=MercuryInputQueueModel::selected($b->{queue}{value},$p->{row_id});
    $row && $row->{claim} && $row->{claim}{sequence}==$p->{sequence} && $row->{claim}{nonce} eq $p->{nonce}
        or fail('claim-reference-mismatch');return $row;
}
sub release_claim {
    my ($outer,$name,$end,$r)=@_;
    return boundary($outer,$name,$end,0,sub {
        my ($b)=@_;exact($r,'episode proof') or fail('invalid-claim-release');claimed_pointer($b,$r->{episode});
        queue_event($b,{type=>'abandon',row_id=>$r->{episode}{row_id},ledger=>$b->{ledger}{value},
            ledger_handle=>MercuryInputState::handle($b->{ledger}{value},$name),proof=>$r->{proof}});
        return result($b,'unclaimed',$r->{episode});
    });
}
sub drop_replay {
    my ($outer,$name,$end,$r)=@_;
    return boundary($outer,$name,$end,0,sub {
        my ($b)=@_;exact($r,'episode') or fail('invalid-replay-reference');claimed_pointer($b,$r->{episode});
        queue_event($b,{type=>'drop-replay',row_id=>$r->{episode}{row_id},ledger=>$b->{ledger}{value},
            ledger_handle=>MercuryInputState::handle($b->{ledger}{value},$name)});
        return result($b,'replay-removed',$r->{episode});
    });
}
sub completed {
    my ($b,$p)=@_;pointer($p);my $out=seat($b)->{last_outcome};my $t=$b->{queue}{value}{terminal};
    $out && $out->{sequence}==$p->{sequence} && $out->{nonce} eq $p->{nonce} && defined($out->{row_id}) && $out->{row_id} eq $p->{row_id}
        && $t && same({map {$_=>$t->{$_}} qw(row_id sequence nonce)},$p)
        && $t->{terminal_sha256} eq digest({map {$_=>$out->{$_}} qw(status reason)})
        && !MercuryInputQueueModel::selected($b->{queue}{value},$p->{row_id}) or fail('terminal-reconciliation-required');
    return result($b,'completed',$p);
}
sub finish_body {
    my ($b,$p)=@_;my $a=active($b,$p);
    $a->{terminal} && !$a->{operation} or fail('episode-not-terminal');
    queue_event($b,{type=>'retire',row_id=>$p->{row_id},model_context($b)});
    # QUEUE_BRIDGE_ROW_RETIRED
    if($a->{queue}{stage} eq 'retiring') {ledger_event($b,{type=>'queue-ack',receipt=>{%$p,queue_sha256=>$b->{queue}{identity}{sha256}}})}
    # QUEUE_BRIDGE_ACK
    ledger_event($b,{type=>'complete'});
    # QUEUE_BRIDGE_COMPLETE
    return completed($b,$p);
}
sub finish {
    my ($outer,$name,$end,$r)=@_;
    return boundary($outer,$name,$end,0,sub {
        my ($b)=@_;exact($r,'episode worker absence') or fail('invalid-continuation');
        pointer($r->{episode});
        return completed($b,$r->{episode}) if seat($b)->{terminal_sequence}>=$r->{episode}{sequence};
        seat($b)->{scope_state} eq 'tracked' or fail('retired-runtime-needs-launcher-reconciliation');
        owned($b,$r);return finish_body($b,$r->{episode});
    });
}
# Launcher-only caller contract: the durable retirement proof establishes old
# target/owner death. No replacement worker lease or new input is created here.
sub finish_retired {
    my ($outer,$name,$end,$r)=@_;
    return boundary($outer,$name,$end,0,sub {
        my ($b)=@_;exact($r,'episode retirement_sha256') && MercuryInputState::hash_ok($r->{retirement_sha256}) or fail('invalid-retired-continuation');
        pointer($r->{episode});my $s=seat($b);
        if($s->{terminal_sequence}>=$r->{episode}{sequence}) {
            $s->{last_outcome} && ($s->{last_outcome}{retirement_sha256}//'') eq $r->{retirement_sha256} or fail('retirement-receipt-mismatch');
            return completed($b,$r->{episode});
        }
        $s->{scope_state} eq 'retired' && $s->{retirement} && digest($s->{retirement}) eq $r->{retirement_sha256} or fail('retirement-receipt-mismatch');
        return finish_body($b,$r->{episode});
    });
}
sub inspect {
    my ($outer,$end,$clock)=@_;
    return MercuryInputStore::with_existing_store($outer,$end,sub {
        my ($input)=@_;MercuryInputState::observation_clock($clock);my $l=durable(MercuryInputStore::stabilize($input));my %seats;my $complete=1;
        for my $name(qw(left right)) {
            my $m=$l->{value}{seats}{$name}{queue_bootstrap};
            if(!$m || $m->{phase} ne 'initialized') {
                $complete=0;
                $seats{$name}={phase=>'unavailable',reason=>'input-unavailable-queue-bootstrap',message=>'Automatic input is unavailable until both queues finish initialization.'};next;
            }
            $seats{$name}=unwrap(MercuryInputQueueStore::with_existing_queue($outer,$name,$end,sub {
                my ($s)=@_;
                if(!MercuryInputQueueStore::read_current($s)) {$complete=0;return {phase=>'unavailable',reason=>'initialized-queue-missing',message=>'Automatic input for this pane is paused because queue state is missing. Preserve the collaboration files for recovery.'}}
                my $q=MercuryInputQueueStore::stabilize($s);
                if($q->{value}{phase} eq 'pending' && $q->{value}{queue_id} eq $m->{queue_id} && digest($q->{value}) eq $m->{pending_sha256}) {
                    $complete=0;return {phase=>'unavailable',reason=>'input-unavailable-queue-bootstrap',message=>'Automatic input is unavailable until both queues finish initialization.'};
                }
                ready($l,$name,$q);return describe($l,$name,$q,$clock);
            }),$name);
        }
        if(!$complete) {
            for my $v(values %seats) {
                next if $v->{phase} eq 'unavailable';$v->{phase}='unavailable';
                $v->{reason}//='input-unavailable-queue-bootstrap';
                $v->{message}.='; automatic input is unavailable until both queues finish initialization.';
            }
        }
        return {initialization_complete=>$complete?JSON::PP::true:JSON::PP::false,seats=>\%seats};
    });
}
1;
