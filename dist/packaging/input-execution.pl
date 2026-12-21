# One reserved ordinary operation in an owned, single-threaded helper. The caller
# retains team EX/input EX while this entry derives and rechecks the actual
# request. Draft readiness is observed outside those locks and remains a residual
# provider race.
# No live caller is connected; no raw permission, action or payload is accepted.
package MercuryInputExecution;
use strict;
use warnings;
use JSON::PP ();
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC alarm);
use Cwd qw(abs_path);
use File::Basename qw(dirname);
require(dirname(abs_path(__FILE__)).'/input-runtime.pl');
require(dirname(abs_path(__FILE__)).'/input-request.pl');
my $APP=abs_path(dirname(__FILE__).'/..');
sub fail {die "input-execution: $_[0]\n"}
sub now {clock_gettime(CLOCK_MONOTONIC)}
sub same {MercuryInputState::same(@_)}
sub budget {now()<$_[0]{deadline} or fail('execution-deadline')}
sub clip {
    my ($s,$end)=@_;MercuryInputState::number($end) or fail('invalid-execution-deadline');
    $s->{deadline}=$end if $end<$s->{deadline};budget($s);alarm($s->{deadline}-now());
}
sub current {
    my ($s,$ctx,$name,$handle,$expected)=@_;
    clip($s,MercuryInputFileStore::sole_existing_ledger($ctx));
    my $l=MercuryInputStore::read_current($ctx) or fail('input-runtime-uninitialized');
    MercuryInputStore::validate_binding($ctx,$l->{value});
    same(MercuryChange::identity($APP),$l->{value}{app}) or fail('execution-app-mismatch');
    my $seat=MercuryInputState::checked($l->{value},$name,$handle);my $a=$seat->{active};
    $seat->{scope_state} eq 'tracked' && $a && !$a->{terminal} && $a->{operation}
        && $a->{operation}{stage} eq $expected or fail('current-'.$expected.'-operation-required');
    clip($s,$a->{origin}{budget}{deadline});
    my $self=MercuryInputRuntime::worker($s,$seat);budget($s);
    return ($l,$seat,$self);
}
sub current_request {
    my ($s,$ctx,$name,$handle,$stage)=@_;budget($s);
    my $r=MercuryInputRequest::active($ctx,$name,$handle,$stage);
    if($r->{status} ne 'current' || ref($r->{observations}) ne 'HASH') {
        fail('request-not-current: '.MercuryInputRequest::description($r));
    }
    if(exists($s->{request_observations})) {
        same($s->{request_observations},$r->{observations}) or fail('request-observations-changed');
    }else {$s->{request_observations}=MercuryInputState::copy($r->{observations})}
    # The retained set is only a comparison baseline. Every call above performs
    # actual reads and policy evaluation inside the original owned boundary.
    budget($s);
}
sub execute_reserved {
    my ($ctx,$name,$handle,$pin)=@_;
    my $start=now();my $old=alarm(0);my $old_end=$old>0?$start+$old:undef;
    my $s={deadline=>$start+3,in_body=>0,changed=>0};my ($out,$error);my $expired=0;
    {
        local $SIG{ALRM}=sub {$expired=1;fail('execution-deadline') if $s->{in_body}};
        eval {
            local $s->{in_body}=1;
            clip($s,defined($old_end)?$old_end:$s->{deadline});
            clip($s,MercuryInputFileStore::sole_existing_ledger($ctx));$s->{valid_context}=1;
            !length($ENV{MERCURY_AGENT}//'') or fail('bound-agent-cannot-execute-input');
            MercuryChange::fresh_decode_scope(sub {
            my ($l,$seat,$self)=current($s,$ctx,$name,$handle,'reserved');
            MercuryInputServerImage::validate_pin($pin);
            same($pin->{server},$seat->{scope}{server}) && $pin->{clock_id} eq $seat->{clock_id}
                or fail('server-image-scope-mismatch');
            current_request($s,$ctx,$name,$handle,'reserved');
            # Before even roster inspection, commit the one-time dispatch claim.
            # A failure around publication may have committed; never retry it here.
            budget($s);$s->{changed}=1;
            my $published=MercuryInputStore::apply_event($ctx,$name,$handle,{type=>'issue',clock=>$self->{clock}});
            MercuryInputQueueStore::durable($published);
            my $stable=MercuryInputStore::stabilize($ctx);MercuryInputQueueStore::durable($stable);
            same($published,$stable) or fail('issued-publication-changed');
            my $issued=MercuryInputState::handle($stable->{value},$name);
            $s->{handle}=$issued;$s->{receipt}=$stable;
            my $sample=MercuryInputRuntime::qualify_issue($ctx,$name,$issued,$pin);
            $sample->{status} eq 'sampled' or fail($sample->{detail}//$sample->{reason}//'runtime-unavailable');
            my $scope=$stable->{value}{seats}{$name}{scope};
            my $a=$stable->{value}{seats}{$name}{active};
            my $intent=MercuryInputState::operation_intent($a);
            my $check=sub {
                my ($fresh)=current($s,$ctx,$name,$issued,'issued');
                same({map {$_=>$fresh->{$_}} qw(value identity)},
                     {map {$_=>$stable->{$_}} qw(value identity)}) or fail('issued-ledger-changed');
                MercuryInputRuntime::check_socket($s,$scope);budget($s);
            };
            $check->();
            current_request($s,$ctx,$name,$issued,'issued');
            my $native=MercuryInputServerImage::with_pin($pin,$s->{deadline},sub {
                my ($image)=@_;
                my $send=sub {
                    my ($request)=@_;$check->();
                    current_request($s,$ctx,$name,$issued,'issued');
                    my $r=MercuryInputServerImage::client($image,$scope->{socket}{path},
                        $request->{argv},[$ctx->{team},$ctx->{lock}],$request->{stdin_bytes});
                    $check->();$r->{status} eq 'ok' or fail('native-client-unavailable');return $r->{output};
                };
                $send->(MercuryInput::prepare($scope,$intent));
                # A successful prepare return does not establish that its guard
                # matched. Consume checks the exact prepared slot again server-side.
                my $raw=$send->(MercuryInput::consume($scope,$intent,$a->{operation}{buffer_nonce}));
                $raw eq "ADMITTED\n" || $raw eq "REFUSED\n" or fail('native-admission-unavailable');
                return $raw eq "ADMITTED\n"?'admitted':'refused';
            });
            $native->{status} eq 'ok' or fail($native->{detail}//'native-execution-unavailable');
            $check->();budget($s);
            $out={status=>'pending-reconciliation',handle=>$issued,receipt=>$stable,admission=>$native->{result}};
            });
            alarm(0);1;
        } or $error=$@;
        alarm(0);
        if($s->{parent} && defined(fileno($s->{parent}))) {
            close($s->{parent}) or $error//="input-execution: socket-parent-close-failed\n";
        }
    }
    $error='input-execution: execution-deadline'.(defined($error)?'; caught: '.$error:'') if $expired;
    if(defined($error)) {
        $error=~s/[\x00-\x1f\x7f]/ /g;
        # A caller that catches the result cannot publish through a failed inner
        # boundary. The enclosing store owns and unwinds the borrowed descriptors.
        $ctx->{nested_failure}//=substr($error,0,240) if $s->{valid_context};
        $out={status=>$s->{changed}?'uncertain':'refused',reason=>substr($error,0,240)};
        $out->{handle}=$s->{handle} if $s->{handle};$out->{receipt}=$s->{receipt} if $s->{receipt};
    }
    if(defined($old_end)) {
        my $left=$old_end-now();
        if($left>0) {alarm($left)}
        elsif(ref($SIG{ALRM}) eq 'CODE') {$SIG{ALRM}->('ALRM')}
        elsif(($SIG{ALRM}//'DEFAULT') ne 'IGNORE') {kill('ALRM',$$) or fail('outer-alarm-delivery-failed')}
    }
    return {%$out,authority=>'none'};
}
1;
