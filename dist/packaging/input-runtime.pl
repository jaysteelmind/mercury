# Issued live-preparation samples for an owned, single-threaded helper. Queries
# can execute tmux hooks; this is neither read-only observation nor permission to
# send input. No live caller is connected. Recovery of retained operations uses
# a separate boundary and must not inherit this route's live-pane/idle-slot gate.
package MercuryInputRuntime;
use strict;
use warnings;
use JSON::PP ();
use Fcntl qw(:DEFAULT :mode O_NOFOLLOW O_NONBLOCK);
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC alarm);
use Cwd qw(abs_path);
use File::Basename qw(dirname);
require(dirname(abs_path(__FILE__)).'/input-queue-bridge.pl');
require(dirname(abs_path(__FILE__)).'/input-server-image.pl');
require(dirname(abs_path(__FILE__)).'/live-admission.pl');
require(dirname(abs_path(__FILE__)).'/input-request.pl');
my $APP=abs_path(dirname(__FILE__).'/..');
sub fail {die "input-runtime: $_[0]\n"}
sub now {clock_gettime(CLOCK_MONOTONIC)}
sub same {MercuryInputState::same(@_)}
sub copy {MercuryInputState::copy($_[0])}
sub digest {MercuryInputState::digest($_[0])}
sub window_target {$_[0]{session}.':'.$_[0]{window}}
sub pane_target {window_target($_[0]).'.'.$_[0]{pane}}
sub budget {now()<$_[0]{deadline} or fail('runtime-sample-deadline')}
sub clip {
    my ($s,$end)=@_;MercuryInputState::number($end) or fail('invalid-runtime-deadline');
    $s->{deadline}=$end if $end<$s->{deadline};budget($s);alarm($s->{deadline}-now());
}
sub boundary {
    my ($body)=@_;my $start=now();my $old=alarm(0);my $old_end=$old>0?$start+$old:undef;
    my $s={deadline=>$start+1,in_body=>0,owned=>[],files=>[],directories=>[],observations=>{}};my ($out,$error);my $expired=0;
    {
        local $SIG{ALRM}=sub {$expired=1;fail('runtime-sample-deadline') if $s->{in_body}};
        eval {
            local $s->{in_body}=1;
            clip($s,defined($old_end)?$old_end:$s->{deadline});
            $out=$body->($s);budget($s);alarm(0);1;
        } or $error=$@;
        alarm(0);
        for my $h(reverse @{$s->{owned}}) {
            if(defined(fileno($h)) && !close($h)) {$error//="input-runtime: authority-close-failed\n"}
        }
        if($s->{parent} && defined(fileno($s->{parent}))) {
            close($s->{parent}) or $error//="input-runtime: socket-parent-close-failed\n";
        }
    }
    $error='input-runtime: runtime-sample-deadline'.(defined($error)?'; caught: '.$error:'') if $expired;
    if(defined($old_end)) {
        my $left=$old_end-now();
        if($left>0) {alarm($left)}
        elsif(ref($SIG{ALRM}) eq 'CODE') {$SIG{ALRM}->('ALRM')}
        elsif(($SIG{ALRM}//'DEFAULT') ne 'IGNORE') {kill('ALRM',$$) or fail('outer-alarm-delivery-failed')}
    }
    if(defined($error)) {
        $error=~s/[\x00-\x1f\x7f]/ /g;
        $out={status=>'unavailable',reason=>'input-runtime-unavailable',detail=>substr($error,0,240)};
        $out->{reason}='input-pane-in-mode' if $error=~/\binput-pane-in-mode:/;
    }
    return {%$out,authority=>'none',durable=>JSON::PP::false};
}
sub dir_identity {
    my (@st)=@_;@st && S_ISDIR($st[2]) && $st[4]==$< && !($st[2]&077)
        or fail('socket-parent-not-private-owned-directory');
    return {device=>0+$st[0],inode=>0+$st[1],mode=>0+$st[2],uid=>0+$st[4]};
}
sub check_socket {
    my ($s,$scope)=@_;budget($s);my $p=$scope->{socket};my $parent=dirname($p->{path});
    (abs_path($parent)//'') eq $parent or fail('socket-parent-not-physical');
    if(!$s->{parent}) {
        sysopen(my $fh,$parent,O_RDONLY|O_NOFOLLOW|O_NONBLOCK) or fail('socket-parent-open-failed');
        $s->{parent}=$fh;$s->{parent_identity}=dir_identity(stat($fh));
    }
    same(dir_identity(stat($s->{parent})),$s->{parent_identity})
        && same(dir_identity(lstat($parent)),$s->{parent_identity}) or fail('socket-parent-changed');
    my @st=lstat($p->{path});@st && S_ISSOCK($st[2]) && $st[4]==$< && $st[3]==1
        && $st[0]==$p->{device} && $st[1]==$p->{inode} or fail('socket-identity-unavailable');
    budget($s);
}
sub worker {
    my ($s,$seat)=@_;my $a=$seat->{active};
    my $self=MercuryInputProcess::sample_self($s->{deadline});
    $self->{status} eq 'observed' && $self->{state} eq 'present'
        && same($self->{process},$a->{owner}{process}) && $self->{clock}{id} eq $seat->{clock_id}
        or fail('current-worker-or-clock-mismatch');
    MercuryInputState::clock($self->{clock},$a->{origin}{budget},1);return $self;
}
sub queues {
    my ($s,$ctx,$outer,$l,$name,$h)=@_;my $a=$l->{value}{seats}{$name}{active};
    for my $n(qw(left right)) {
        MercuryInputQueueBridge::marker($l->{value},$n);
        # The generic queue writer can create a fresh persistent lock. A live
        # sampler must never repair missing initialized storage. Ordered input
        # locking excludes cooperative bootstrap/removal during these checks.
        MercuryInputFileStore::at($ctx->{live},sub {
            for my $suffix(qw(json lock)) {
                my $i=MercuryInputFileStore::named('input-queue-'.$n.'.'.$suffix);
                $i or fail('initialized-queue-storage-missing-'.$n);
                MercuryInputFileStore::regular($i,1);
            }
        });
        my $r=MercuryInputQueueStore::with_existing_queue($outer,$n,$s->{deadline},sub {
            my ($q)=@_;MercuryInputQueueStore::read_current($q) or fail('initialized-queue-missing-'.$n);
            my $record=MercuryInputQueueStore::stabilize($q);MercuryInputQueueBridge::ready($l,$n,$record);
            if($n eq $name) {
                my @protected=grep {$_->{stage} ne 'unclaimed'} @{$record->{value}{rows}};
                if($a->{queue}) {
                    @protected==1 && $protected[0]{stage} eq 'associated' && $a->{queue}{stage} eq 'associated'
                        && $protected[0]{item}{id} eq $a->{origin}{row_id} or fail('queue-association-reconciliation-required');
                    my $row=$protected[0];
                    MercuryInputQueueModel::matching_claim($record->{value},$row,{ledger_handle=>$h},$a);
                    my ($i,$o)=($row->{item},$a->{origin});
                    $i->{token} eq $o->{token} && same($i->{tuple},$o->{tuple}) && same($i->{dispatch},$o->{dispatch})
                        && $i->{launch_id} eq $l->{value}{seats}{$name}{scope}{launch_id}
                        && (defined($o->{inbox}) || $i->{prompt} eq $o->{payload}) or fail('queue-origin-mismatch');
                    # The model validates the retained receipt. New unclaimed
                    # arrivals can change the file hash without changing this row.
                }else {!@protected or fail('claimed-row-reconciliation-required')}
            }
            return 1;
        });
        $r->{status} eq 'ok' or fail('queue-unavailable-'.$n.': '.$r->{reason});
    }
}
sub query {
    my ($s,$image,$ctx,$scope,@args)=@_;budget($s);check_socket($s,$scope);
    my $r=MercuryInputServerImage::client($image,$scope->{socket}{path},\@args,[$ctx->{team},$ctx->{lock}]);
    $r->{status} eq 'ok' or fail('tmux-query-unavailable-'.$args[0]);
    length($r->{output})<=65536 or fail('tmux-query-oversized');
    check_socket($s,$scope);budget($s);return $r->{output};
}
sub hooks {
    my ($s,$image,$ctx,$scope)=@_;my @evidence;
    for my $q(['global-session','-g'],['global-window','-gw'],['session','-t',$scope->{session}],
              ['window','-w','-t',window_target($scope)],['pane','-p','-t',pane_target($scope)]) {
        my ($name,@args)=@$q;my $raw=query($s,$image,$ctx,$scope,'show-hooks',@args);
        for my $line(split /\n/,$raw) {
            my $ok=eval {MercuryInput::qualification({version=>'3.5a',hooks=>[$line,'','','',''],shadows=>['','','','']});1};
            if(!$ok) {
                my ($hook)=$line=~/\A([a-z][a-z0-9-]{0,80})(?:\[| |$)/;
                fail('input-hook-unqualified scope='.$name.' hook='.($hook//'malformed'));
            }
        }
        push @evidence,{scope=>$name,sha256=>digest($raw)};
    }
    return \@evidence;
}
sub metadata {
    my ($s,$image,$ctx,$scope)=@_;
    # A bare pane ID can resolve into a grouped viewer session and execute its
    # uninspected hooks. Keep every targeted query in the captured session.
    my $raw=query($s,$image,$ctx,$scope,'display-message','-p','-t',pane_target($scope),
        '#{pid}|#{session_id}|#{session_created}|#{window_id}|#{pane_id}|#{pane_pid}|#{pane_dead}|#{window_linked}|#{session_grouped}|#{session_group_size}|#{pane_in_mode}|#{pane_mode}|#{version}');
    $raw=~/\A([1-9][0-9]{0,9})\|(\$[0-9]{1,10})\|([1-9][0-9]{0,15})\|(@[0-9]{1,10})\|(%[0-9]{1,10})\|([1-9][0-9]{0,9})\|([01])\|([01])\|([01])\|(|[1-9][0-9]{0,9})\|([01])\|([a-z0-9_-]{0,80})\|3\.5a\n\z/
        or fail('invalid-native-metadata');
    my $m={server_pid=>0+$1,session=>$2,created=>0+$3,window=>$4,pane=>$5,pane_pid=>0+$6,dead=>0+$7,linked=>0+$8,grouped=>0+$9,group_size=>length($10)?0+$10:0,in_mode=>0+$11,pane_mode=>$12};
    ($m->{in_mode}?length($m->{pane_mode})>0:$m->{pane_mode} eq '') or fail('invalid-native-mode-metadata');
    !$m->{in_mode} or fail('input-pane-in-mode: Mercury waits while an agent pane mode is active. Leave copy, scroll or the other pane mode to resume input.');
    ($m->{grouped}?$m->{group_size}>0:$m->{group_size}==0) or fail('invalid-native-group-metadata');
    # tmux retains a one-member group after the viewer is removed. It has no
    # alternate session context; refusing it would make this diagnostic's
    # recovery advice ineffective. Both metadata reads include the member count.
    $m->{group_size}<=1 or fail('input-session-grouped: grouped views pause automatic input. Remove the grouped viewer session when safe, then use plain tmux attach-session to the existing Mercury session.');
    !$m->{linked} or fail('linked-window-unqualified');!$m->{dead} or fail('pane-not-live');
    same({map {$_=>$m->{$_}} qw(server_pid session created window pane pane_pid dead linked)},
        {server_pid=>$scope->{server}{pid},session=>$scope->{session},created=>$scope->{created},window=>$scope->{window},
         pane=>$scope->{pane},pane_pid=>$scope->{process}{pid},dead=>0,linked=>0}) or fail('native-runtime-mismatch');
    my $p=MercuryInputProcess::sample($scope->{process}{pid},$s->{deadline});
    $p->{status} eq 'observed' && $p->{state} eq 'present' && $p->{native_state}!~/[ZXx]/
        && same($p->{process},$scope->{process}) && $p->{clock}{id} eq $s->{clock_id} or fail('pane-process-unavailable');
    return $m;
}

# Fresh canonical authority for the strict issued-input route. The lexical
# reader uses the runtime owner deadline and never accepts a supplied verdict.
my $current_provenance=sub {
    my ($s,$ctx,$outer,$l,$name)=@_;
    my $seat=$l->{value}{seats}{$name};my $origin=$seat->{active}{origin};
    my $wanted=MercuryDelivery::decode_token($origin->{token});
    MercuryChange::locked($outer,0);MercuryChange::assert_mutation($outer,'ordinary delivery');
    MercuryInputFileStore::request_context($ctx,$name,undef);budget($s);
    my $app=MercuryInputRequest::own($s,MercuryInputFileStore::directory($APP));
    MercuryInputFileStore::identity_matches(MercuryInputFileStore::info($app),$l->{value}{app})
      or fail('runtime-authority-app-mismatch');
    my $bin=MercuryInputRequest::directory($s,$app,'bin','dir:app-bin');
    my ($k,$error)=MercuryAgentKinds::load_source(MercuryInputRequest::observe($s,$bin,'mercury-live','app/bin/mercury-live',1,0));
    $k && same($k,$outer->{kinds}) or fail('runtime-authority-registry-unavailable-or-changed');
    MercuryInputRequest::project(MercuryInputRequest::observe($s,$ctx->{root},'project.md','project.md',1,0),$ctx->{project_id});
    my $raw=MercuryChange::decode(MercuryInputRequest::observe($s,$ctx->{state},'team.json','state/team.json',1,0));
    my $workflow=MercuryChange::decode(MercuryInputRequest::observe($s,$ctx->{state},'workflow.json','state/workflow.json',1,0));
    my $provisional=MercuryInputRequest::observe($s,$ctx->{state},'roster.provisional.json','state/roster.provisional.json',0,0);
    !defined($provisional) or fail('runtime-authority-provisional-adoption-pending');
    ref($raw->{roster}) eq 'HASH' && ref($raw->{roster}{binding}) eq 'HASH'
      or fail('runtime-authority-explicit-strict-roster-required');
    my $n=MercuryTeamModel::normalize($raw,$ctx->{project_id},$k);
    MercuryTeamModel::view($n->{state},$n->{roster});
    MercuryChange::read_current($outer);
    # Preserve the independent parent-side MercuryRoster::validate, including
    # receipts, through roster_seat; normalization is not its replacement.
    MercuryDelivery::roster_seat($outer,$n->{roster},$wanted->{participant});
    my $current=MercuryDelivery::provenance($outer,$n->{roster},$workflow,$wanted->{participant},$seat->{scope}{launch_id});
    same($wanted,$current) or fail('delivery tuple is no longer current');
    MercuryInputRequest::verify($s,$ctx,$name,undef,$l);budget($s);
    return $current;
};
sub qualify_issue {
    my ($ctx,$name,$handle,$pin)=@_;
    return boundary(sub {
        my ($s)=@_;MercuryInputStore::context($ctx);clip($s,$ctx->{deadline});
        !length($ENV{MERCURY_AGENT}//'') or fail('bound-agent-cannot-qualify-input');
        my $l=MercuryInputStore::read_current($ctx) or fail('input-runtime-uninitialized');
        MercuryInputStore::validate_binding($ctx,$l->{value});
        my $seat=MercuryInputState::checked($l->{value},$name,$handle);my $a=$seat->{active};
        $seat->{scope_state} eq 'tracked' && $a && !$a->{terminal} && $a->{operation}
            && $a->{operation}{stage} eq 'issued' or fail('current-issued-operation-required');
        same(MercuryChange::identity($APP),$l->{value}{app}) or fail('runtime-app-mismatch');
        clip($s,$a->{origin}{budget}{deadline});worker($s,$seat);$s->{clock_id}=$seat->{clock_id};
        my ($k,$err)=MercuryRoster::kinds($APP);$k or fail('runtime-kind-registry-unavailable');
        my $outer=MercuryChange::held_store($ctx->{collab},$ctx->{project_id},$k,$ctx->{team},'exclusive');
        queues($s,$ctx,$outer,$l,$name,$handle);
        my $stable=MercuryInputStore::stabilize($ctx);MercuryInputQueueStore::durable($stable);
        same({map {$_=>$l->{$_}} qw(value identity)},{map {$_=>$stable->{$_}} qw(value identity)})
            or fail('issued-ledger-changed');
        # All fresh canonical reads occur after the stabilized issued record.
        my $current=$current_provenance->($s,$ctx,$outer,$l,$name);
        $current->{mode} eq 'strict' && $current->{seat} eq $name
            && same({map {$_=>$current->{$_}} qw(participant kind incarnation)},$a->{origin}{tuple})
            && $current->{kind}=~/\A(?:claude|codex)\z/ or fail('strict-current-recipient-required');
        MercuryInputServerImage::validate_pin($pin);
        same($pin->{server},$seat->{scope}{server}) && $pin->{clock_id} eq $seat->{clock_id} or fail('server-image-scope-mismatch');
        check_socket($s,$seat->{scope});
        my $native=MercuryInputServerImage::with_pin($pin,$s->{deadline},sub {
            my ($image)=@_;my $scope=$seat->{scope};my $hooks=hooks($s,$image,$ctx,$scope);
            my $first=metadata($s,$image,$ctx,$scope);my $option=MercuryInput::option_name($scope);
            for my $q(['global-session','-g'],['global-window','-gw'],['window','-w','-t',window_target($scope)],['pane','-p','-t',pane_target($scope)]) {
                my ($label,@args)=@$q;
                query($s,$image,$ctx,$scope,'show-options','-qv',@args,$option) eq '' or fail('input-slot-shadowed scope='.$label);
            }
            my $raw=query($s,$image,$ctx,$scope,'show-options','-qv','-t',$scope->{session},$option);
            $raw=~s/\n\z//;my $slot=MercuryInput::parse_state($raw);
            same($slot,{epoch=>$a->{operation}{epoch},phase=>'idle',nonce=>'-'}) or fail('input-slot-reconciliation-required');
            same($first,metadata($s,$image,$ctx,$scope)) or fail('runtime-metadata-changed');
            return {metadata=>$first,hooks=>$hooks,slot=>$slot,image=>copy($pin->{image})};
        });
        $native->{status} eq 'ok' or fail($native->{detail}//'native-runtime-unavailable');
        check_socket($s,$seat->{scope});worker($s,$seat);
        # RUNTIME_FINAL_LEDGER
        my $last=MercuryInputStore::read_current($ctx);
        $last && same($last->{identity},$l->{identity}) && same($last->{value},$l->{value}) or fail('issued-ledger-changed');
        MercuryInputState::checked($last->{value},$name,$handle);budget($s);
        return {status=>'sampled',handle=>copy($handle),scope_sha256=>digest($seat->{scope}),clock_id=>$seat->{clock_id},evidence=>$native->{result}};
    });
}
1;
