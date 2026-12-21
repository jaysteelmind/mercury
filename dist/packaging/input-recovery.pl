# One retained-operation recovery attempt in an owned single-threaded helper.
# No inherited ordered locks, competing reaper, background clients or live caller.
# This settles existing durable intent; it never grants or sends new input.
package MercuryInputRecovery;
use strict;
use warnings;
use JSON::PP ();
use Fcntl qw(:DEFAULT :flock O_NOFOLLOW O_NONBLOCK);
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC);
use Cwd qw(abs_path);
use File::Basename qw(dirname);
require(dirname(abs_path(__FILE__)).'/input-boundary.pl');
require(dirname(abs_path(__FILE__)).'/input-server-image.pl');
sub fail {die "input-recovery: $_[0]\n"}
sub now {clock_gettime(CLOCK_MONOTONIC)}
sub same {MercuryInputState::same(@_)}
sub copy {MercuryInputState::copy($_[0])}
sub budget {now()<$_[0]{deadline} or fail('recovery-deadline')}
sub window_target {$_[0]{session}.':'.$_[0]{window}}
sub pane_target {window_target($_[0]).'.'.$_[0]{pane}}
sub physical {MercuryInputBoundary::physical(@_)}
sub worker {MercuryInputBoundary::worker(@_)}
sub eligible {
    my ($seat)=@_;my $a=$seat->{active};
    $seat->{scope_state} eq 'tracked' && $a && !$a->{terminal} && $a->{operation}
        && $a->{operation}{stage}=~/\A(?:issued|unknown|fenced|retiring)\z/ or fail('retained-operation-required');
}
sub locked {MercuryInputBoundary::locked(@_)}
sub event {MercuryInputBoundary::event(@_)}
sub reserve {
    my ($s,$handle,$pin)=@_;
    return locked($s,sub {
        my ($ctx)=@_;my $r=MercuryInputStore::read_current($ctx) or fail('input-runtime-uninitialized');
        physical($s,$r->{value});my $seat=MercuryInputState::checked($r->{value},$s->{seat},$handle);eligible($seat);
        my $self=worker($s,$seat);$s->{clock_id}=$seat->{clock_id};
        MercuryInputServerImage::validate_pin($pin);
        same($pin->{server},$seat->{scope}{server}) && $pin->{clock_id} eq $seat->{clock_id} or fail('server-image-scope-mismatch');
        if(!same($self->{process},$seat->{active}{owner}{process})) {
            my $proof=MercuryInputProcess::prove_absence($seat->{active}{owner}{process},$s->{deadline});
            $proof->{status} eq 'absent' && $proof->{clock}{id} eq $seat->{clock_id} or fail('recovery-owner-not-proved-absent');
            $r=event($s,$ctx,$r,{type=>'adopt',absence=>$proof->{proof},worker=>$self->{process}});
        }
        $seat=$r->{value}{seats}{$s->{seat}};
        if($seat->{active}{operation}{stage} eq 'fenced') {
            $r=event($s,$ctx,$r,{type=>'retire'});
            # RECOVERY_RETIRING_DURABLE
        }
        $r=event($s,$ctx,$r,{type=>'recovery-reserve'});
        $s->{reserved}={handle=>MercuryInputState::handle($r->{value},$s->{seat}),seat=>copy($r->{value}{seats}{$s->{seat}}),receipt=>$r};
        # RECOVERY_RESERVED
        return $r;
    });
}
sub check_socket {
    my ($s,$scope)=@_;budget($s);my $p=$scope->{socket};my $parent=dirname($p->{path});
    (abs_path($parent)//'') eq $parent or fail('socket-parent-not-physical');
    my $dir=sub {
        my ($i)=@_;$i && Fcntl::S_ISDIR($i->{mode}) && $i->{uid}==$< && !($i->{mode}&077) or fail('socket-parent-not-private-owned-directory');
        return {map {$_=>$i->{$_}} qw(device inode mode uid)};
    };
    if(!$s->{parent}) {$s->{parent}=MercuryInputFileStore::directory($parent)}
    my $i=$dir->(MercuryInputFileStore::info($s->{parent}));
    $s->{parent_identity}//=$i;
    same($i,$s->{parent_identity}) && same($dir->(MercuryInputFileStore::named($parent)),$i) or fail('socket-parent-changed');
    my $n=MercuryInputFileStore::named($p->{path});
    $n && Fcntl::S_ISSOCK($n->{mode}) && $n->{uid}==$< && $n->{links}==1
        && MercuryInputFileStore::identity_matches($n,$p) or fail('socket-identity-unavailable');budget($s);
}
sub close_socket {
    my ($s)=@_;
    if($s->{parent} && defined(fileno($s->{parent}))) {close($s->{parent}) or fail('socket-parent-close-failed')}
    delete $s->{parent};
}
sub query {
    my ($s,$image,$scope,$request)=@_;budget($s);MercuryInputFileStore::assert_unlocked();check_socket($s,$scope);
    my $r=MercuryInputServerImage::client($image,$scope->{socket}{path},$request->{argv},[],$request->{stdin_bytes});
    $r->{status} eq 'ok' or fail('recovery-client-unavailable-'.$request->{argv}[0]);
    length($r->{output})<=65536 or fail('recovery-output-oversized');check_socket($s,$scope);budget($s);return $r->{output};
}
sub read_query {my ($s,$image,$scope,@argv)=@_;return query($s,$image,$scope,{argv=>\@argv,stdin_bytes=>undef})}
sub hooks {
    my ($s,$image,$scope)=@_;
    for my $q(['global-session','-g'],['global-window','-gw'],['session','-t',$scope->{session}],
        ['window','-w','-t',window_target($scope)],['pane','-p','-t',pane_target($scope)]) {
        my ($name,@args)=@$q;my $raw=read_query($s,$image,$scope,'show-hooks',@args);
        eval {MercuryInput::qualification({version=>'3.5a',hooks=>[$raw,'','','',''],shadows=>['','','','']});1}
            or fail('input-hook-unqualified scope='.$name);
    }
}
sub metadata {
    my ($s,$image,$scope)=@_;
    my $raw=read_query($s,$image,$scope,'display-message','-p','-t',pane_target($scope),
        '#{pid}|#{session_id}|#{session_created}|#{window_id}|#{pane_id}|#{pane_pid}|#{pane_dead}|#{version}');
    $raw=~/\A([1-9][0-9]{0,9})\|(\$[0-9]{1,10})\|([1-9][0-9]{0,15})\|(@[0-9]{1,10})\|(%[0-9]{1,10})\|([1-9][0-9]{0,9})\|([01])\|3\.5a\n\z/
        or fail('invalid-retained-metadata');
    my $m={server_pid=>0+$1,session=>$2,created=>0+$3,window=>$4,pane=>$5,pane_pid=>0+$6,dead=>0+$7};
    same({map {$_=>$m->{$_}} qw(server_pid session created window pane pane_pid)},
        {server_pid=>$scope->{server}{pid},session=>$scope->{session},created=>$scope->{created},window=>$scope->{window},pane=>$scope->{pane},pane_pid=>$scope->{process}{pid}})
        or fail('retained-runtime-mismatch');
    if(!$m->{dead}) {
        my $p=MercuryInputProcess::sample($scope->{process}{pid},$s->{deadline});
        $p->{status} eq 'observed' && $p->{state} eq 'present' && same($p->{process},$scope->{process})
            && $p->{clock}{id} eq $s->{clock_id} && $p->{native_state}!~/[ZXx]/ or fail('retained-live-process-unavailable');
    }
    return $m;
}
sub slot {
    my ($s,$image,$scope)=@_;my $option=MercuryInput::option_name($scope);
    for my $q(['-g'],['-gw'],['-w','-t',window_target($scope)],['-p','-t',pane_target($scope)]) {
        read_query($s,$image,$scope,'show-options','-qv',@$q,$option) eq '' or fail('input-slot-shadowed');
    }
    my $raw=read_query($s,$image,$scope,'show-options','-qv','-t',$scope->{session},$option);
    $raw=~s/\n\z//;MercuryInput::parse_state($raw);return $raw;
}
sub matching_slot {
    my ($op,$raw)=@_;my $v=MercuryInput::parse_state($raw);my ($e,$n)=@$op{qw(epoch nonce)};
    if($op->{stage} eq 'retiring') {
        $raw eq sprintf('%d:idle:-',$e+1) || $raw eq $op->{fence}{raw} or fail('retiring-slot-mismatch');
    }else {
        ($v->{epoch}==$e && (($v->{phase} eq 'idle' && $v->{nonce} eq '-') || ($v->{phase}=~/\A(?:prepared|admitted|completed)\z/ && $v->{nonce} eq $n)))
            || ($v->{epoch}==$e+1 && $v->{phase}=~/\Arevoked-(?:none|admitted|completed)\z/ && $v->{nonce} eq $n)
            or fail('retained-slot-mismatch');
    }
}
sub native {
    my ($s,$pin)=@_;MercuryInputFileStore::assert_unlocked();!@{$s->{ordered}} or fail('ordered-locks-retained');
    my $seat=$s->{reserved}{seat};my $scope=$seat->{scope};my $a=$seat->{active};my $op=$a->{operation};
    check_socket($s,$scope);
    my $r=MercuryInputServerImage::with_pin($pin,$s->{deadline},sub {
        my ($image)=@_;hooks($s,$image,$scope);my $first=metadata($s,$image,$scope);
        my $before=slot($s,$image,$scope);matching_slot($op,$before);
        my $intent=MercuryInputState::operation_intent($a);
        my $request=$op->{stage} eq 'retiring'?MercuryInput::retire($scope,$intent):MercuryInput::revoke($scope,$intent);
        query($s,$image,$scope,$request);
        # RECOVERY_ACTION_RETURNED
        my $after=slot($s,$image,$scope);matching_slot($op,$after);
        same($first,metadata($s,$image,$scope)) or fail('retained-metadata-changed');
        if($op->{stage} eq 'retiring') {$after eq sprintf('%d:idle:-',$op->{epoch}+1) or fail('retirement-not-acknowledged')}
        budget($s);return $after;
    });
    $r->{status} eq 'ok' or fail($r->{detail}//'recovery-native-unavailable');
    check_socket($s,$scope);close_socket($s);budget($s);return $r->{result};
}
sub publish_observation {
    my ($s,$raw)=@_;
    return locked($s,sub {
        my ($ctx)=@_;my $r=MercuryInputStore::read_current($ctx);physical($s,$r->{value});
        my $saved=$s->{reserved};my $seat=MercuryInputState::checked($r->{value},$s->{seat},$saved->{handle});
        same($seat,$saved->{seat}) or fail('reserved-seat-changed');
        my $self=worker($s,$seat);same($self->{process},$seat->{active}{owner}{process}) or fail('recovery-owner-changed');
        check_socket($s,$seat->{scope});close_socket($s);budget($s);
        my $retiring=$seat->{active}{operation}{stage} eq 'retiring';
        # RECOVERY_BEFORE_PUBLICATION
        $r=event($s,$ctx,$r,{type=>$retiring?'retired':'observe',raw=>$raw});
        # RECOVERY_OBSERVATION_DURABLE
        my $status=$retiring?'retiring-acknowledged':$r->{value}{seats}{$s->{seat}}{active}{operation}{stage} eq 'fenced'?'fenced':'unknown';
        return {status=>$status,handle=>MercuryInputState::handle($r->{value},$s->{seat}),receipt=>$r,
            reason=>$status eq 'unknown'?'input-outcome-unknown':'retained-operation-observed'};
    });
}
sub recover_once {
    my ($binding,$name,$handle,$pin,$requested)=@_;my $arity=scalar(@_);
    return MercuryInputBoundary::run('recovery',$binding,$name,$requested,$arity,sub {
        my ($s)=@_;reserve($s,$handle,$pin);my $raw=native($s,$pin);return publish_observation($s,$raw);
    },\&close_socket);
}
1;
