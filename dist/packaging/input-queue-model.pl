# Pure queue decisions. No file IO, locks, process observations or input authority.
# The bridge must prove bootstrap, durability, ownership and dispatch observations.
package MercuryInputQueueModel;
use strict;
use warnings;
use JSON::PP ();
use Encode qw(encode FB_CROAK);
use File::Basename qw(dirname);
require(dirname(__FILE__).'/input-state.pl');
my $JSON=JSON::PP->new->utf8->canonical;
my $MAX=524288;
my $HEADROOM=8192;
my $COUNTER=9007199254740991;
sub fail {die "input-queue: $_[0]\n"}
sub exact {MercuryInputState::exact(@_)}
sub same {MercuryInputState::same(@_)}
sub copy {MercuryInputState::copy($_[0])}
sub digest {MercuryInputState::digest($_[0])}
sub integer {MercuryInputState::integer(@_)}
sub plain {MercuryInputState::plain(@_)}
sub nonce {MercuryInputState::nonce($_[0])}
sub hash_ok {MercuryInputState::hash_ok($_[0])}
sub seat_ok {MercuryInput::string($_[0]) && $_[0]=~/\A(?:left|right)\z/}
sub prompt {
    my ($value)=@_;
    MercuryInput::string($value) && length($value)>0 && $value!~/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]/
        or fail('invalid-original-prompt');
    my $bytes=eval {encode('UTF-8',"$value",FB_CROAK)};
    !$@ && length($bytes)<=65536 or fail('original-prompt-too-large-or-invalid');
}
sub item {
    my ($v)=@_;
    exact($v,'id launch_id token tuple dispatch prompt') && nonce($v->{id})
        && MercuryInput::string($v->{launch_id}) && MercuryRoster::launch_ok($v->{launch_id})
        && plain($v->{token},16384) or fail('invalid-row');
    my $t=$v->{tuple};
    exact($t,'participant kind incarnation') && MercuryInputState::id($t->{participant})
        && MercuryInputState::id($t->{kind}) && integer($t->{incarnation},1) or fail('invalid-row-recipient');
    my $d=$v->{dispatch};
    eval {MercuryInputRequestModel::validate($d);1} or fail('invalid-row-dispatch');
    prompt($v->{prompt});return $v;
}
sub predecessor {
    my ($h,$seat)=@_;
    exact($h,'binding_digest seat scope_digest clock_id revision sequence nonce generation')
        && hash_ok($h->{binding_digest}) && seat_ok($h->{seat}) && $h->{seat} eq $seat && hash_ok($h->{scope_digest})
        && plain($h->{clock_id},200) && integer($h->{revision},1) && integer($h->{sequence},0,$COUNTER-1)
        && !defined($h->{nonce}) && integer($h->{generation},0,0) or fail('invalid-claim-predecessor');
}
sub row {
    my ($r,$seat)=@_;
    exact($r,'item stage claim') && plain($r->{stage},16) && $r->{stage}=~/\A(?:unclaimed|claimed|associated)\z/ or fail('invalid-row-stage');
    item($r->{item});
    if($r->{stage} eq 'unclaimed') {!defined($r->{claim}) or fail('unclaimed-row-has-claim')}
    else {
        my $c=$r->{claim};
        exact($c,'sequence nonce origin_sha256 row_sha256 predecessor worker created') && integer($c->{sequence},1)
            && nonce($c->{nonce}) && hash_ok($c->{origin_sha256}) && hash_ok($c->{row_sha256})
            && $c->{row_sha256} eq digest($r->{item}) or fail('invalid-row-claim');
        predecessor($c->{predecessor},$seat);MercuryInputState::process($c->{worker});
        exact($c->{created},'clock_id monotonic') && plain($c->{created}{clock_id},200)
            && $c->{created}{clock_id} eq $c->{predecessor}{clock_id}
            && MercuryInputState::number($c->{created}{monotonic}) or fail('invalid-claim-display-clock');
        $c->{sequence}==$c->{predecessor}{sequence}+1 or fail('invalid-claim-sequence');
    }
}
sub initial_value {
    my ($b,$seat,$id)=@_;
    return {schema=>1,record=>'input-queue',%{copy($b)},seat=>$seat,queue_id=>$id,revision=>1,
        phase=>'pending',bootstrap=>undef,rows=>[],terminal=>undef};
}
sub binding {my ($v)=@_;return {map {$_=>$v->{$_}} qw(project_id collaboration seat queue_id)}}
sub validate {
    my ($v)=@_;
    length($JSON->encode($v))<=$MAX or fail('oversized-queue-record');
    exact($v,'schema record project_id collaboration seat queue_id revision phase bootstrap rows terminal')
        && integer($v->{schema},1,1) && plain($v->{record},32) && $v->{record} eq 'input-queue'
        && MercuryInputState::id($v->{project_id}) && seat_ok($v->{seat}) && nonce($v->{queue_id})
        && integer($v->{revision},1) && plain($v->{phase},16) && $v->{phase}=~/\A(?:pending|ready)\z/
        && ref($v->{rows}) eq 'ARRAY' && @{$v->{rows}}<=64 or fail('invalid-queue-record');
    MercuryInputState::physical($v->{collaboration});
    if($v->{phase} eq 'pending') {
        $v->{revision}==1 && !defined($v->{bootstrap}) && !@{$v->{rows}} && !defined($v->{terminal})
            or fail('pending-queue-has-work');
    }else {
        my $b=$v->{bootstrap};
        exact($b,'pending_sha256 ledger_sha256') && hash_ok($b->{pending_sha256}) && hash_ok($b->{ledger_sha256})
            && $v->{revision}>1 or fail('invalid-bootstrap-receipt');
        my $initial=initial_value({map {$_=>$v->{$_}} qw(project_id collaboration)},$v->{seat},$v->{queue_id});
        $b->{pending_sha256} eq digest($initial) or fail('bootstrap-binding-mismatch');
    }
    my %seen;
    for my $r(@{$v->{rows}}) {row($r,$v->{seat});!$seen{$r->{item}{id}}++ or fail('duplicate-row-id')}
    if(defined(my $t=$v->{terminal})) {
        exact($t,'row_id sequence nonce origin_sha256 row_sha256 terminal_sha256')
            && nonce($t->{row_id}) && integer($t->{sequence},1) && nonce($t->{nonce})
            && hash_ok($t->{origin_sha256}) && hash_ok($t->{row_sha256}) && hash_ok($t->{terminal_sha256})
            or fail('invalid-terminal-tombstone');
        for my $r(@{$v->{rows}}) {
            $r->{item}{id} ne $t->{row_id} || $r->{stage} ne 'unclaimed' or fail('retired-row-reintroduced');
        }
    }
    return $v;
}
sub initialize {
    my ($b,$seat,$id)=@_;
    exact($b,'project_id collaboration') && MercuryInputState::id($b->{project_id}) && seat_ok($seat) && nonce($id)
        or fail('invalid-queue-initialization');
    MercuryInputState::physical($b->{collaboration});return validate(initial_value($b,$seat,$id));
}
sub decode {
    my ($raw)=@_;
    defined($raw) && !ref($raw) && length($raw)<=$MAX or fail('oversized-queue-record');
    my $v=eval {MercuryChange::decode($raw)};!$@ or fail('invalid-or-duplicate-json');return validate($v);
}
sub handle {validate($_[0]);return {binding_sha256=>digest(binding($_[0])),revision=>$_[0]{revision}}}
sub checked {
    my ($v,$h)=@_;validate($v);
    exact($h,'binding_sha256 revision') && same($h,handle($v)) or fail('stale-queue-handle');
}
sub selected {
    my ($v,$id)=@_;nonce($id) or fail('invalid-row-id');
    for my $r(@{$v->{rows}}) {return $r if $r->{item}{id} eq $id}return undef;
}
sub ledger {
    my ($v,$e)=@_;my $l=$e->{ledger};
    my $s=MercuryInputState::checked($l,$v->{seat},$e->{ledger_handle});
    $l->{project_id} eq $v->{project_id} && same($l->{collaboration},$v->{collaboration}) or fail('foreign-ledger');
    return ($l,$s);
}
sub active {
    my ($v,$e)=@_;my ($l,$s)=ledger($v,$e);my $a=$s->{active};
    $a && $a->{origin}{kind} eq 'delivery' && defined($a->{origin}{row_id})
        && $a->{origin}{row_id} eq $e->{row_id} or fail('no-matching-queued-episode');
    MercuryInputState::process($e->{worker});same($e->{worker},$a->{owner}{process}) or fail('stale-queue-worker');
    return ($l,$s,$a);
}
sub matching_claim {
    my ($v,$r,$e,$a)=@_;my $c=$r->{claim};
    $c && $a->{sequence}==$c->{sequence} && $a->{origin}{nonce} eq $c->{nonce}
        && $a->{origin_digest} eq $c->{origin_sha256}
        && $e->{ledger_handle}{binding_digest} eq $c->{predecessor}{binding_digest}
        && $e->{ledger_handle}{scope_digest} eq $c->{predecessor}{scope_digest}
        && $e->{ledger_handle}{clock_id} eq $c->{predecessor}{clock_id} or fail('queue-association-mismatch');
}
sub coalesces {
    return MercuryInputRequestModel::coalesces(@_);
}
sub transition {
    my ($old,$h,$e)=@_;checked($old,$h);
    ref($e) eq 'HASH' && plain($e->{type},40) or fail('invalid-queue-event');
    my $v=copy($old);my $type=$e->{type};
    if($type eq 'ready') {
        exact($e,'type proof') && $v->{phase} eq 'pending' or fail('queue-already-initialized');
        my $p=$e->{proof};
        exact($p,'queue_id pending_sha256 ledger_sha256') && nonce($p->{queue_id}) && $p->{queue_id} eq $v->{queue_id}
            && hash_ok($p->{pending_sha256}) && $p->{pending_sha256} eq digest($v) && hash_ok($p->{ledger_sha256}) or fail('bootstrap-proof-mismatch');
        $v->{phase}='ready';$v->{bootstrap}={map {$_=>$p->{$_}} qw(pending_sha256 ledger_sha256)};
    }else {
        $v->{phase} eq 'ready' or fail('input-queue-uninitialized');
        if($type eq 'enqueue') {
            exact($e,'type item handoff_coalesce') && JSON::PP::is_bool($e->{handoff_coalesce}) or fail('invalid-enqueue');
            my $i=item($e->{item});
            !selected($v,$i->{id}) && (!$v->{terminal} || $v->{terminal}{row_id} ne $i->{id}) or fail('row-id-already-used');
            my @keep=grep {$_->{stage} ne 'unclaimed' || !coalesces($i,$_->{item},$e->{handoff_coalesce})} @{$v->{rows}};
            my $r={item=>copy($i),stage=>'unclaimed',claim=>undef};
            if(MercuryInputRequestModel::priority($i->{dispatch})) {unshift @keep,$r}else {push @keep,$r}
            @keep<=64 or fail('input-queue-full');$v->{rows}=\@keep;
            # Leave room for the single protected claim and its terminal metadata.
            # Enqueue never consumes the bytes needed to retire existing work.
            length($JSON->encode($v))<=$MAX-$HEADROOM or fail('input-queue-full');
        }elsif($type eq 'claim') {
            exact($e,'type row_id ledger ledger_handle origin worker') or fail('invalid-claim-event');
            my $r=selected($v,$e->{row_id}) or fail('selected-row-missing');
            !grep {$_->{stage} ne 'unclaimed'} @{$v->{rows}} or fail('queue-claim-pending');
            my ($l,$s)=ledger($v,$e);!$s->{active} && $s->{scope_state} eq 'tracked' or fail('input-seat-not-idle');
            my $o=MercuryInputState::validate_origin($e->{origin});my $i=$r->{item};
            $o->{kind} eq 'delivery' && defined($o->{row_id}) && $o->{row_id} eq $i->{id}
                && $o->{token} eq $i->{token} && same($o->{tuple},$i->{tuple}) && same($o->{dispatch},$i->{dispatch})
                && $s->{scope}{launch_id} eq $i->{launch_id} && (defined($o->{inbox}) || $o->{payload} eq $i->{prompt})
                or fail('row-origin-mismatch');
            MercuryInputState::process($e->{worker});
            MercuryInputState::transition($l,$v->{seat},$e->{ledger_handle},
                {type=>'start',origin=>$o,worker=>$e->{worker},clock=>{id=>$o->{budget}{clock_id},now=>$o->{budget}{started}}});
            $r->{stage}='claimed';$r->{claim}={sequence=>$s->{sequence}+1,nonce=>$o->{nonce},origin_sha256=>digest($o),
                row_sha256=>digest($i),predecessor=>copy($e->{ledger_handle}),worker=>copy($e->{worker}),
                created=>{clock_id=>$o->{budget}{clock_id},monotonic=>$o->{budget}{started}}};
        }elsif($type eq 'associate') {
            exact($e,'type row_id ledger ledger_handle worker') or fail('invalid-association-event');
            my $r=selected($v,$e->{row_id}) or fail('selected-row-missing');
            my ($l,$s,$a)=active($v,$e);matching_claim($v,$r,$e,$a);
            $a->{queue}{stage}=~/\A(?:awaiting-association|associated)\z/ or fail('episode-already-terminal');
            return $v if $r->{stage} eq 'associated';$r->{stage}='associated';
        }elsif($type eq 'abandon') {
            exact($e,'type row_id ledger ledger_handle proof') or fail('invalid-abandon-event');
            my $r=selected($v,$e->{row_id}) or fail('selected-row-missing');
            $r->{stage} eq 'claimed' or fail('cannot-abandon-associated-row');
            my ($l,$s)=ledger($v,$e);my $c=$r->{claim};my $p=$e->{proof};
            !$s->{active} && exact($p,'kind process') && plain($p->{kind},16) && $p->{kind}=~/\A(?:same-worker|absent)\z/
                && same($p->{process},$c->{worker}) or fail('unstarted-claim-not-proved');
            unless(same($e->{ledger_handle},$c->{predecessor})) {
                my $out=$s->{last_outcome};my @binding=qw(binding_digest seat scope_digest clock_id);
                # A later high-water alone cannot prove this claim never started.
                # Retain the row unless the exact consumed sequence still names
                # a different episode and row, with the original worker absent.
                $p->{kind} eq 'absent' && $s->{scope_state} eq 'tracked'
                    && same({map {$_=>$e->{ledger_handle}{$_}} @binding},{map {$_=>$c->{predecessor}{$_}} @binding})
                    && $e->{ledger_handle}{revision}>$c->{predecessor}{revision}
                    && $out && $out->{sequence}==$c->{sequence} && $out->{nonce} ne $c->{nonce}
                    && (!defined($out->{row_id}) || $out->{row_id} ne $e->{row_id})
                    or fail('claimed-row-reconciliation-required');
            }
            $r->{stage}='unclaimed';$r->{claim}=undef;
        }elsif($type eq 'retire') {
            exact($e,'type row_id ledger ledger_handle worker') or fail('invalid-retirement-event');
            my ($l,$s,$a)=active($v,$e);
            $a->{terminal} && !$a->{operation} && $a->{queue}{stage}=~/\A(?:retiring|acked)\z/ or fail('ledger-not-terminal');
            my $r=selected($v,$e->{row_id});
            my $want={row_id=>$e->{row_id},sequence=>$a->{sequence},nonce=>$a->{origin}{nonce},
                origin_sha256=>$a->{origin_digest},terminal_sha256=>digest($a->{terminal})};
            if(!$r) {
                my $t=$v->{terminal};$t && same({map {$_=>$t->{$_}} keys %$want},$want) or fail('missing-retirement-tombstone');
                return $v;
            }
            $r->{stage} eq 'associated' && $a->{queue}{stage} eq 'retiring' or fail('row-not-associated-for-retirement');
            matching_claim($v,$r,$e,$a);
            !$v->{terminal} || $v->{terminal}{sequence}<$a->{sequence} or fail('terminal-sequence-not-advancing');
            $v->{terminal}={%$want,row_sha256=>$r->{claim}{row_sha256}};
            $v->{rows}=[grep {$_->{item}{id} ne $e->{row_id}} @{$v->{rows}}];
        }elsif($type eq 'drop-replay') {
            exact($e,'type row_id ledger ledger_handle') or fail('invalid-replay-drop');
            my $r=selected($v,$e->{row_id}) or fail('selected-row-missing');my ($l,$s)=ledger($v,$e);
            my $out=$s->{last_outcome};my $c=$r->{claim};
            if($r->{stage} eq 'claimed' && $c->{sequence}<=$s->{terminal_sequence}) {
                fail($out && $out->{sequence}==$c->{sequence} && $out->{nonce} ne $c->{nonce}
                    ? 'claimed-row-sequence-consumed-by-other-episode' : 'claimed-row-reconciliation-required');
            }
            $r->{stage} eq 'associated' && $c->{sequence}<=$s->{terminal_sequence} or fail('row-not-below-highwater');
            if($out && $out->{sequence}==$c->{sequence}) {
                $out->{nonce} eq $c->{nonce} && defined($out->{row_id}) && $out->{row_id} eq $e->{row_id}
                    or fail('replay-outcome-mismatch');
            }
            $v->{rows}=[grep {$_->{item}{id} ne $e->{row_id}} @{$v->{rows}}];
        }elsif($type eq 'drop') {
            exact($e,'type row_id row_sha256 reason') && hash_ok($e->{row_sha256}) && plain($e->{reason},240) or fail('invalid-row-drop');
            my $r=selected($v,$e->{row_id}) or fail('selected-row-missing');
            $r->{stage} eq 'unclaimed' && digest($r->{item}) eq $e->{row_sha256} or fail('protected-or-changed-row');
            $v->{rows}=[grep {$_->{item}{id} ne $e->{row_id}} @{$v->{rows}}];
        }else {fail('unsupported-queue-event')}
    }
    $v->{revision}<$COUNTER or fail('queue-revision-exhausted');$v->{revision}++;
    length($JSON->encode($v))<=$MAX or fail('input-queue-full');return validate($v);
}
1;
