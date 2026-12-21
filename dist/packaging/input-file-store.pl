# Internal fixed-layout storage for the owned, single-threaded helper process.
# Trusted model codecs and callbacks are not runtime, bootstrap or input authority.
# No public caller-selected filenames, helper subprocesses or live callers.
package MercuryInputFileStore;
use strict;
use warnings;
use Fcntl qw(:DEFAULT :flock :mode O_NOFOLLOW O_NONBLOCK);
use Errno qw(ENOENT EAGAIN EWOULDBLOCK EINTR);
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC sleep alarm stat lstat);
use IO::Handle ();
use Cwd qw(abs_path);
use File::Basename qw(dirname);
use Scalar::Util qw(refaddr);
use JSON::PP ();
use Digest::SHA qw(sha256_hex);
require(dirname(abs_path(__FILE__)).'/input-state.pl');
require(dirname(abs_path(__FILE__)).'/project-format.pl');

my $JSON=JSON::PP->new->utf8->canonical;
my $MAX=524288;
my %OPEN;
my @ACTIVE;
my %LAYOUT=(
    ledger=>{record=>'input-state.json',lock=>'input-state.lock',stage=>'.input-state.stage'},
    'queue-left'=>{record=>'input-queue-left.json',lock=>'input-queue-left.lock',stage=>'.input-queue-left.stage'},
    'queue-right'=>{record=>'input-queue-right.json',lock=>'input-queue-right.lock',stage=>'.input-queue-right.stage'},
);
sub fail {die "input-store: $_[0]\n"}
sub now {clock_gettime(CLOCK_MONOTONIC)}
sub budget {now()<$_[0]{deadline} or fail('storage-deadline')}
sub same {MercuryInputState::same(@_)}
sub copy {MercuryInputState::copy($_[0])}

# Relative, single-component operations are anchored to already-open directory
# handles. The original cwd is restored even on exceptions. No caller-supplied
# relative filename is accepted. Use this internal API in the owned helper process.
sub at {
    my ($dir,$code)=@_;
    sysopen(my $saved,'.',O_RDONLY|O_NOFOLLOW|O_NONBLOCK) or fail('cwd-unavailable');
    my ($out,$error);my $pending=0;my $phase={body=>0};my $handler=$SIG{ALRM};
    ref($handler) eq 'CODE' or fail('storage-boundary-required');
    {
        # A deadline during restoration must be delivered after cwd is restored.
        # This does not change the timer or extend the original deadline.
        local $SIG{ALRM}=sub {if($phase->{body}) {$handler->('ALRM')} else {$pending=1}};
        eval {
            local $phase->{body}=1;
            chdir($dir) or fail('directory-unavailable');$out=$code->();1;
        } or $error=$@;
        chdir($saved) or fail('cwd-restore-failed');close($saved) or fail('cwd-close-failed');
    }
    $handler->('ALRM') if $pending;
    die $error if defined $error;return $out;
}
sub info {
    my ($fh)=@_;my @s=stat($fh);@s or fail('descriptor-unavailable');
    return {device=>0+$s[0],inode=>0+$s[1],mode=>0+$s[2],links=>0+$s[3],uid=>0+$s[4],size=>0+$s[7],mtime=>0+$s[9],ctime=>0+$s[10]};
}
sub named {
    my ($name)=@_;my @s=lstat($name);
    if(!@s) {return undef if $! == ENOENT;fail('path-unavailable')}
    return {device=>0+$s[0],inode=>0+$s[1],mode=>0+$s[2],links=>0+$s[3],uid=>0+$s[4],size=>0+$s[7],mtime=>0+$s[9],ctime=>0+$s[10]};
}
sub identity_matches {
    my ($a,$b)=@_;
    return $a && $b && $a->{device}==$b->{device} && $a->{inode}==$b->{inode};
}
sub regular {
    my ($i,$private)=@_;
    $i && S_ISREG($i->{mode}) && $i->{uid}==$< && $i->{links}==1 or fail('unsafe-regular-file');
    !$private || ($i->{mode}&07777)==0600 or fail('unsafe-private-file-mode');
}
sub directory {
    my ($name)=@_;
    sysopen(my $h,$name,O_RDONLY|O_NOFOLLOW|O_NONBLOCK) or fail('directory-open-failed');
    my $i=info($h);S_ISDIR($i->{mode}) && $i->{uid}==$< or fail('unsafe-directory');return $h;
}
sub file {
    my ($name,$flags,$private)=@_;
    sysopen(my $h,$name,$flags|O_NOFOLLOW|O_NONBLOCK,0600) or fail('file-open-failed');
    regular(info($h),$private);return $h;
}
sub exclusive {
    my ($held,$name,$private)=@_;
    my $a=info($held);my $b=named($name);regular($a,$private);regular($b,$private);
    identity_matches($a,$b) or fail('lock-identity-changed');
    my $probe=file($name,O_RDONLY,$private);
    identity_matches(info($probe),$b) or fail('lock-identity-changed');
    # Never upgrade a caller's shared descriptor. An independent SH probe must
    # first prove that an EX holder exists, then EX on that exact description is
    # a no-op only for the real holder (the inherited-lock pattern used elsewhere).
    if(flock($probe,LOCK_SH|LOCK_NB)) {close($probe);fail('exclusive-lock-required')}
    ($! == EAGAIN || $! == EWOULDBLOCK) or fail('lock-probe-failed');close($probe) or fail('lock-probe-close-failed');
    flock($held,LOCK_EX|LOCK_NB) or fail('exclusive-lock-required');
}
sub sync_handle {
    my ($s,$h)=@_;budget($s);$h->sync or fail('durability-barrier-failed');budget($s);
}
sub own {
    my ($s,$name,$h)=@_;$s->{$name}=$h;push @{$s->{owned}},$h;return $h;
}
sub registration {
    my ($s)=@_;
    ref($s) eq 'HASH' or fail('closed-or-foreign-context');
    my $r=$OPEN{refaddr($s)};
    $r && $r->{owner_pid}==$$ && $s->{owner_pid}==$$ or fail('closed-or-foreign-context');
    !defined($r->{nested_failure}) or fail('nested-storage-failure: '.$r->{nested_failure});
    $s->{layout} eq $r->{layout} && same($s->{paths},$LAYOUT{$r->{layout}})
        && refaddr($s->{validate})==refaddr($r->{validate}) && same($s->{deadline},$r->{deadline})
        or fail('storage-context-changed');
    if($r->{binding}) {
        same({map {$_=>$s->{$_}} qw(collab project_id identity)},$r->{binding})
            or fail('storage-binding-changed');
    }
    return $r;
}
# Called relative to the retained state directory. Owned SH is private: checking
# it must never reacquire SH (or downgrade EX) after a callback loses a lock.
sub check_team {
    my ($s)=@_;my $r=registration($s);my $h=$r->{team};
    defined($h) && defined(fileno($h)) && fileno($h)==$r->{team_fd} or fail('team-context-changed');
    my $a=info($h);my $b=named('team.lock');regular($a,0);regular($b,0);
    identity_matches($a,$r->{team_identity}) && identity_matches($a,$b) or fail('lock-identity-changed');
    if($r->{owns_team}) { !defined($s->{team}) or fail('team-context-changed') }
    else {
        ref($s->{team}) && refaddr($s->{team})==refaddr($h) or fail('team-context-changed');
        exclusive($h,'team.lock',0);
    }
}
# This check is also valid before live/component descriptors exist. Conversion
# must hold team EX; an owned queue's SH or a borrowed EX excludes it throughout.
sub check_anchors {
    my ($s)=@_;budget($s);
    my $r=registration($s);
    my $root=directory($s->{collab});identity_matches(info($root),info($s->{root})) or fail('collaboration-identity-changed');
    identity_matches(info($root),$r->{root_identity}) or fail('collaboration-identity-changed');
    (abs_path($s->{collab})//'') eq $s->{collab} or fail('collaboration-path-changed');
    at($root,sub {
        my $state=directory('state');identity_matches(info($state),info($s->{state})) or fail('state-directory-changed');
        identity_matches(info($state),$r->{state_identity}) or fail('state-directory-changed');
        at($state,sub {check_team($s)});
        close($state) or fail('directory-close-failed');
    });
    close($root) or fail('directory-close-failed');budget($s);
}
sub check_paths {
    my ($s)=@_;check_anchors($s);
    at($s->{state},sub {
        my $live=directory('live');identity_matches(info($live),info($s->{live})) or fail('live-directory-changed');
        at($live,sub {exclusive($s->{lock},$s->{paths}{lock},1)});
        close($live) or fail('directory-close-failed');
    });budget($s);
}
sub context {
    my ($s,$expected)=@_;
    my $registered=registration($s);
    $registered->{phase} eq 'active' or fail('storage-opening-context');
    !defined($expected) || $s->{layout} eq $expected or fail('wrong-storage-context');
    !defined($s->{nested_failure}) or fail('nested-storage-failure: '.$s->{nested_failure});
    check_paths($s);
}
sub assert_unlocked {
    # Inherited contexts count too: a fork may still hold their lock descriptions.
    !@ACTIVE && !keys(%OPEN) or fail('active-storage-context');return 1;
}
sub sole_existing_ledger {
    my ($s)=@_;context($s,'ledger');my $r=$OPEN{refaddr($s)};
    $r->{existing} && $r->{owner_pid}==$$ && @ACTIVE==1
        && refaddr($ACTIVE[0])==refaddr($s) && keys(%OPEN)==1
        or fail('sole-existing-ledger-context-required');
    same($s->{deadline},$r->{deadline}) or fail('storage-deadline-changed');
    return $r->{deadline};
}
# Internal request inspection may borrow the existing ledger alone, or that
# ledger followed by exactly its selected existing queue. Return the registered
# deadline before any path checks, so callers establish the timer first.
sub request_deadline {
    my ($s,$seat,$q)=@_;
    defined($seat) && !ref($seat) && $seat=~/\A(?:left|right)\z/ or fail('invalid-request-seat');
    my @want=($s,defined($q)?($q):());
    @ACTIVE==@want && keys(%OPEN)==@want or fail('request-context-order');
    my $end;
    for my $n(0..$#want) {
        my $v=$want[$n];ref($v) eq 'HASH' or fail('registered-request-context-required');
        my $r=$OPEN{refaddr($v)};
        $r && $r->{existing} && $r->{owner_pid}==$$ && $v->{owner_pid}==$$
            && refaddr($ACTIVE[$n])==refaddr($v) && $r->{layout} eq ($n?'queue-'.$seat:'ledger')
            && $v->{layout} eq $r->{layout} && same($v->{deadline},$r->{deadline})
            or fail('registered-request-context-required');
        $end=$r->{deadline} if !defined($end) || $r->{deadline}<$end;
    }
    return $end;
}
sub request_context {
    my ($s,$seat,$q)=@_;my $end=request_deadline(@_);context($s,'ledger');
    if(defined($q)) {
        context($q,'queue-'.$seat);
        refaddr($q->{validate})==refaddr(\&MercuryInputQueueModel::validate)
            && $s->{project_id} eq $q->{project_id} && same($s->{identity},$q->{identity})
            or fail('request-queue-binding-mismatch');
        for(qw(root state live)) {identity_matches(info($s->{$_}),info($q->{$_})) or fail('request-queue-path-mismatch')}
    }
    return $end;
}
sub open_locked {
    my ($s,$outer,$existing)=@_;
    my $r=registration($s);
    $r->{phase} eq 'opening' && !$r->{entered}++ or fail('storage-opening-required');
    budget($s);
    ref($outer) eq 'HASH' && MercuryInputState::id($outer->{id}) or fail('invalid-storage-binding');
    my $borrowed=$s->{layout} eq 'ledger' || exists($outer->{mode}) || exists($outer->{lock});
    if($borrowed) {
        ($outer->{mode}//'') eq 'exclusive' && ref($outer->{lock}) && defined(fileno($outer->{lock}))
            or fail('exclusive-team-context-required');
    }
    my $inherited=$ENV{MERCURY_TEAM_LOCK_FD}//'';
    !length($inherited) || $borrowed && $inherited=~/\A\d{1,4}\z/ && $inherited>2
        && $inherited==fileno($outer->{lock}) or fail('inherited-team-context-mismatch');
    MercuryInputState::physical($outer->{identity});
    $outer->{collab} eq $outer->{identity}{path} && (abs_path($outer->{collab})//'') eq $outer->{collab} or fail('invalid-collaboration');
    $s->{collab}=$outer->{collab};$s->{project_id}=$outer->{id};$s->{identity}=copy($outer->{identity});
    $r->{binding}=copy({map {$_=>$s->{$_}} qw(collab project_id identity)});
    # No known workflow/plan/component lock may precede owned entry. This is a
    # trusted caller precondition; the registry detects only its own contexts.
    MercuryProjectFormat::assert_project({collab=>$s->{collab},project_id=>$s->{project_id}}) unless $borrowed;
    budget($s);
    my $root=own($s,'root',directory($s->{collab}));
    identity_matches(info($root),$outer->{identity}) or fail('collaboration-identity-changed');
    $r->{root_identity}=info($root);
    my $state=own($s,'state',at($root,sub {directory('state')}));
    $r->{state_identity}=info($state);
    at($state,sub {
        if($borrowed) {$r->{team}=$outer->{lock};$s->{team}=$outer->{lock};exclusive($r->{team},'team.lock',0)}
        else {
            $r->{owns_team}=1;$r->{team}=file('team.lock',O_RDONLY,0);
            # INPUT_STORE_TEAM_WAIT
            until(flock($r->{team},LOCK_SH|LOCK_NB)) {
                ($! == EAGAIN || $! == EWOULDBLOCK || $! == EINTR) or fail('team-lock-failed');
                budget($s);my $left=$s->{deadline}-now();sleep($left<.01?$left:.01);
            }
        }
        $r->{team_fd}=fileno($r->{team});$r->{team_identity}=info($r->{team});
    });
    check_anchors($s);
    # One borrowed-boundary check, including a queue nested beneath a ledger.
    # The ledger's earlier check is retained; there is no extra owned precheck.
    MercuryProjectFormat::assert_project({collab=>$s->{collab},project_id=>$s->{project_id}});
    check_anchors($s);
    at($state,sub {
        budget($s);
        if(!named('live')) {
            !$existing or fail('input-runtime-uninitialized');
            $s->{layout} eq 'ledger' or fail('queue-runtime-uninitialized');
            mkdir('live',0700) or fail('live-directory-create-failed');
        }
        # A prior writer may have died after mkdir but before syncing its parent.
        # Mere visibility of live cannot establish that its directory entry is durable.
        sync_handle($s,$state);
    });
    my $live=own($s,'live',at($state,sub {directory('live')}));
    at($live,sub {
        budget($s);my $exists=named($s->{paths}{lock});my $h;
        if(!$exists) {
            !$existing or fail('input-runtime-uninitialized');
            !named($s->{paths}{record}) && !named($s->{paths}{stage}) or fail('ledger-without-persistent-lock');
            sysopen($h,$s->{paths}{lock},O_RDWR|O_CREAT|O_EXCL|O_NOFOLLOW|O_NONBLOCK,0600) or fail('input-lock-create-failed');
            chmod(0600,$h) or fail('input-lock-mode-failed');
            regular(info($h),1);own($s,'lock',$h);
            sync_handle($s,$h);sync_handle($s,$live);
        }else {$h=own($s,'lock',file($s->{paths}{lock},O_RDWR,1))}
        until(flock($h,LOCK_EX|LOCK_NB)) {
            ($! == EAGAIN || $! == EWOULDBLOCK || $! == EINTR) or fail('input-lock-failed');
            budget($s);my $left=$s->{deadline}-now();sleep($left<.01?$left:.01);
        }
    });
    check_paths($s);
    if($existing) {
        at($live,sub {
            named($s->{paths}{record}) or fail('input-runtime-uninitialized');
            my $h=file($s->{paths}{record},O_RDONLY,1);
            identity_matches(info($h),named($s->{paths}{record})) or fail('record-identity-changed');
            close($h) or fail('record-close-failed');
        });
    }
}
# The deadline is absolute monotonic time, inherited from before the outer lock.
# Signals interrupt controlled slow IO; no subprocess or age-based lock takeover
# is used. Kernel-uninterruptible IO still requires host/filesystem qualification.
sub with_file {
    my ($layout,$outer,$requested,$validate,$code)=@_;
    return _with_file($layout,$outer,$requested,$validate,$code,0);
}
sub with_existing_ledger {
    my ($outer,$requested,$code)=@_;
    return _with_file('ledger',$outer,$requested,\&MercuryInputState::validate,$code,1);
}
sub with_existing_file {
    my ($layout,$outer,$requested,$validate,$code)=@_;
    return _with_file($layout,$outer,$requested,$validate,$code,1);
}
sub _with_file {
    my ($layout,$outer,$requested,$validate,$code,$existing)=@_;
    my $started=now();my $old_alarm=alarm(0);my $old_until=$old_alarm>0?$started+$old_alarm:undef;
    my $s={owned=>[],owner_pid=>$$,maybe_published=>0,in_body=>0};my ($value,$error);my $expired=0;
    {
        # Localization unwinds with eval, closing the tiny gap between the body
        # returning and timer cancellation. A late signal records expiry instead
        # of throwing outside our cleanup and losing the classified result.
        local $SIG{ALRM}=sub {$expired=1;fail('storage-deadline') if $s->{in_body}};
        eval {
            local $s->{in_body}=1;
            MercuryInputState::number($requested) && ref($code) eq 'CODE' && ref($validate) eq 'CODE'
                && defined($layout) && !ref($layout) && exists($LAYOUT{$layout}) or fail('invalid-storage-boundary');
            $layout ne 'ledger' || refaddr($validate)==refaddr(\&MercuryInputState::validate)
                or fail('ledger-codec-required');
            $s->{layout}=$layout;$s->{paths}=copy($LAYOUT{$layout});$s->{validate}=$validate;
            my $end=$requested<$started+3?$requested:$started+3;
            $end=$old_until if defined($old_until) && $old_until<$end;
            for my $r(values %OPEN) {
                $r->{owner_pid}==$$ or fail('foreign-storage-context');
                $r->{phase} eq 'active' or fail('storage-opening-recursion');
                $end=$r->{deadline} if $r->{deadline}<$end;
            }
            $s->{deadline}=$end;budget($s);alarm($end-now());
            for my $parent(@ACTIVE) {
                context($parent);
                !defined($parent->{nested_failure}) or fail('nested-storage-failure: '.$parent->{nested_failure});
                $parent->{layout} eq 'ledger' && $layout ne $parent->{layout} or fail('storage-lock-order');
                ref($outer) eq 'HASH' && ($outer->{collab}//'') eq $parent->{collab}
                    && ($outer->{id}//'') eq $parent->{project_id} && same($outer->{identity},$parent->{identity})
                    && ($outer->{mode}//'') eq 'exclusive' && ref($outer->{lock})
                    && refaddr($outer->{lock})==refaddr($parent->{team}) or fail('nested-storage-binding-mismatch');
            }
            $OPEN{refaddr($s)}={phase=>'opening',layout=>$layout,validate=>$validate,existing=>$existing,owner_pid=>$$,deadline=>$end};
            open_locked($s,$outer,$existing);
            registration($s);
            $OPEN{refaddr($s)}{phase}='active';push @ACTIVE,$s;
            $value=$code->($s);registration($s);budget($s);alarm(0);1;
        } or $error=$@;
        alarm(0);my $r=delete $OPEN{refaddr($s)};@ACTIVE=grep {refaddr($_)!=refaddr($s)} @ACTIVE;
        for my $h(reverse @{$s->{owned}}) {
            if(defined(fileno($h)) && !close($h)) {$error//='input-store: descriptor-close-failed'}
        }
        if($r && $r->{owns_team} && defined($r->{team}) && defined(fileno($r->{team})) && !close($r->{team})) {
            $error//='input-store: team-close-failed';
        }
    }
    $error='input-store: storage-deadline'.(defined($error)?'; caught: '.$error:'') if $expired;
    $error//='input-store: nested-storage-failure: '.$s->{nested_failure} if defined($s->{nested_failure});
    # A callback cannot swallow a failed nested storage operation and report the
    # enclosing boundary as successful, or continue publishing through it.
    if(defined($error)) {
        $_->{nested_failure}//=substr($error,0,240) for grep {$_->{owner_pid}==$$} @ACTIVE;
        $_->{nested_failure}//=substr($error,0,240) for grep {$_->{owner_pid}==$$} values %OPEN;
    }
    if(defined $old_until) {
        my $left=$old_until-now();
        if($left>0) {alarm($left)}
        elsif(ref($SIG{ALRM}) eq 'CODE') {$SIG{ALRM}->('ALRM')}
        elsif(($SIG{ALRM}//'DEFAULT') ne 'IGNORE') {kill('ALRM',$$) or fail('outer-alarm-delivery-failed')}
    }
    if(defined $error) {
        $error=~s/[\x00-\x1f\x7f]/ /g;
        return {status=>$s->{maybe_published}?'uncertain':'refused',reason=>substr($error,0,240)};
    }
    return {status=>'ok',result=>$value};
}
sub validate_binding {
    my ($s,$v)=@_;$s->{validate}->($v);
    $v->{project_id} eq $s->{project_id} && same($v->{collaboration},$s->{identity}) or fail('ledger-binding-mismatch');
}
sub read_current {
    my ($s)=@_;context($s);
    return at($s->{live},sub {
        my $before=named($s->{paths}{record});
        if(!$before) {
            !$OPEN{refaddr($s)}{existing} or fail('input-runtime-uninitialized');return undef;
        }
        regular($before,1);
        my $h=file($s->{paths}{record},O_RDONLY,1);my $begin=info($h);
        identity_matches($begin,$before) && $begin->{size}<=$MAX or fail('unsafe-or-oversized-record');
        my $raw='';while(1) {
            budget($s);my $n=sysread($h,my $part,8192);defined($n) or fail('record-read-failed');last unless $n;
            $raw.=$part;length($raw)<=$MAX or fail('oversized-record');
        }
        my $end=info($h);close($h) or fail('record-close-failed');
        my $after=named($s->{paths}{record});
        same($begin,$end) && same($end,$after) && length($raw)==$begin->{size} or fail('record-changed-during-read');
        my $v=MercuryChange::decode($raw);validate_binding($s,$v);context($s);
        return {value=>$v,identity=>{%$end,sha256=>sha256_hex($raw)}};
    });
}
sub stabilize {
    my ($s)=@_;my $r=read_current($s);$r or fail('input-runtime-uninitialized');
    at($s->{live},sub {
        my $h=file($s->{paths}{record},O_RDONLY,1);identity_matches(info($h),$r->{identity}) or fail('record-identity-changed');
        sync_handle($s,$h);close($h) or fail('record-close-failed');sync_handle($s,$s->{live});
    });
    my $again=read_current($s);$again && same($again,$r) or fail('record-changed-during-stabilization');
    return {%$r,durable=>JSON::PP::true};
}
sub clear_stage {
    my ($s)=@_;budget($s);
    my $n=named($s->{paths}{stage});return unless $n;regular($n,1);
    my $h=file($s->{paths}{stage},O_RDONLY,1);
    identity_matches(info($h),$n) && same(named($s->{paths}{stage}),$n) or fail('stage-identity-changed');
    # This single reserved path contains unpublished bytes only. The persistent
    # input lock excludes a live writer. Partial bytes from a killed writer need
    # no JSON interpretation; linked, shared or unowned objects are never removed.
    budget($s);unlink($s->{paths}{stage}) or fail('stage-cleanup-failed');close($h) or fail('stage-close-failed');
}
sub publish {
    my ($s,$expected,$v)=@_;context($s);validate_binding($s,$v);
    my $raw=$JSON->encode($v);length($raw)<=$MAX or fail('record-too-large');
    return at($s->{live},sub {
        clear_stage($s);budget($s);
        sysopen(my $out,$s->{paths}{stage},O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_NONBLOCK,0600) or fail('stage-create-failed');
        chmod(0600,$out) or fail('stage-mode-failed');regular(info($out),1);
        my $offset=0;while($offset<length($raw)) {
            # INPUT_STORE_STAGE_WRITE
            budget($s);my $n=syswrite($out,$raw,length($raw)-$offset,$offset);defined($n) && $n>0 or fail('stage-write-failed');$offset+=$n;
        }
        # INPUT_STORE_FILE_SYNC
        sync_handle($s,$out);
        # INPUT_STORE_BEFORE_COMMIT_CHECK
        context($s);
        my $current=read_current($s);
        same($current?$current->{identity}:undef,$expected) or fail('record-compare-conflict');
        my $staged=info($out);
        regular($staged,1);same(named($s->{paths}{stage}),$staged) && $staged->{size}==length($raw) or fail('stage-changed-before-publication');
        budget($s);
        # Set BEFORE rename: a signal between the syscall and its return must
        # never classify a possibly published record as a clean refusal.
        # An inner queue publication is an effect of its enclosing ledger boundary.
        $_->{maybe_published}=1 for grep {$_->{owner_pid}==$$} @ACTIVE;
        # INPUT_STORE_RENAME
        rename($s->{paths}{stage},$s->{paths}{record}) or fail('record-publication-unacknowledged');
        # INPUT_STORE_AFTER_RENAME
        # INPUT_STORE_DIR_SYNC
        sync_handle($s,$s->{live});context($s);
        my $published=info($out);
        same(named($s->{paths}{record}),$published) && identity_matches($published,$staged) or fail('published-record-identity-changed');
        close($out) or fail('published-record-close-failed');
        return {value=>copy($v),identity=>{%$published,sha256=>sha256_hex($raw)},durable=>JSON::PP::true};
    });
}
1;
