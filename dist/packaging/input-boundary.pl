# Internal owned boundary for retained-input maintenance and native recovery.
# Existing paths only; one deadline precedes every ordered lock. No live caller.
package MercuryInputBoundary;
use strict;
use warnings;
use JSON::PP ();
use Fcntl qw(:DEFAULT :flock O_NOFOLLOW O_NONBLOCK);
use Errno qw(EAGAIN EWOULDBLOCK EINTR);
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC alarm sleep);
use Cwd qw(abs_path);
use File::Basename qw(dirname);
require(dirname(abs_path(__FILE__)).'/input-store.pl');
require(dirname(abs_path(__FILE__)).'/input-process.pl');
my $APP=abs_path(dirname(__FILE__).'/..');
sub fail {die "input-boundary: $_[0]\n"}
sub now {clock_gettime(CLOCK_MONOTONIC)}
sub same {MercuryInputState::same(@_)}
sub copy {MercuryInputState::copy($_[0])}
sub budget {now()<$_[0]{deadline} or fail('retained-input-deadline')}
sub own {
    my ($s,$h)=@_;push @{$s->{ordered}},$h;return $h;
}
sub close_ordered {
    my ($s)=@_;my $error;
    for my $h(reverse @{$s->{ordered}}) {
        if(defined(fileno($h)) && !close($h)) {$error//='ordered-lock-close-failed'}
    }
    $s->{ordered}=[];fail($error) if defined($error);
}
sub physical {
    my ($s,$v)=@_;budget($s);
    same(MercuryChange::identity($APP),$v->{app}) or fail('retained-app-mismatch');
    same($v->{collaboration},$s->{binding}{collaboration}) && $v->{project_id} eq $s->{binding}{project_id}
        or fail('retained-binding-mismatch');budget($s);
}
sub worker {
    my ($s,$seat)=@_;
    my $r=MercuryInputProcess::sample_self($s->{deadline});
    $r->{status} eq 'observed' && $r->{state} eq 'present' && $r->{clock}{id} eq $seat->{clock_id}
        && $r->{native_state}!~/[ZXx]/ or fail('retained-worker-or-clock-unavailable');
    # A stale original deadline does not prohibit recovery; clock reversal does.
    MercuryInputState::clock($r->{clock},$seat->{active}{origin}{budget},0) if $seat->{active};return $r;
}
sub anchors {
    my ($ctx)=@_;my %out;
    for my $name(qw(root state live team lock)) {
        my $i=MercuryInputFileStore::info($ctx->{$name});
        $out{$name}={map {$_=>$i->{$_}} qw(device inode mode uid)};
        # Directory link counts change when unrelated collaboration directories
        # are added. Only regular lock files require a stable single link.
        $out{$name}{links}=$i->{links} if $name eq 'team' || $name eq 'lock';
    }
    return \%out;
}
sub with_team {
    my ($s,$code)=@_;budget($s);MercuryInputFileStore::assert_unlocked();
    my $b=$s->{binding};my $path=$b->{collaboration}{path};
    my $root=own($s,MercuryInputFileStore::directory($path));
    same(MercuryChange::identity($path),$b->{collaboration})
        && MercuryInputFileStore::identity_matches(MercuryInputFileStore::info($root),$b->{collaboration})
        or fail('retained-collaboration-changed');
    my $state=own($s,MercuryInputFileStore::at($root,sub {MercuryInputFileStore::directory('state')}));
    my $team=own($s,MercuryInputFileStore::at($state,sub {MercuryInputFileStore::file('team.lock',O_RDWR,1)}));
    # INPUT_BOUNDARY_TEAM_WAIT
    until(flock($team,LOCK_EX|LOCK_NB)) {
        ($! == EAGAIN || $! == EWOULDBLOCK || $! == EINTR) or fail('retained-team-lock-failed');
        budget($s);my $left=$s->{deadline}-now();sleep($left<.01?$left:.01);
    }
    budget($s);
    MercuryInputFileStore::at($state,sub {MercuryInputFileStore::exclusive($team,'team.lock',1)});
    my $outer=MercuryChange::held_store($path,$b->{project_id},{},$team,'exclusive');
    $s->{root}=$root;$s->{state}=$state;
    my $result=$code->($outer);
    close_ordered($s);MercuryInputFileStore::assert_unlocked();budget($s);return $result;
}
sub check_context {
    my ($s,$ctx)=@_;my $current=anchors($ctx);
    MercuryInputFileStore::identity_matches(MercuryInputFileStore::info($s->{state}),MercuryInputFileStore::info($ctx->{state}))
        && MercuryInputFileStore::identity_matches(MercuryInputFileStore::info($s->{root}),MercuryInputFileStore::info($ctx->{root}))
        or fail('retained-directory-changed');
    !defined($s->{anchors}) || same($s->{anchors},$current) or fail('retained-storage-replaced');
    $s->{anchors}//=$current;budget($s);
}
sub unwrap {
    my ($s,$r)=@_;$s->{changed}=1 if $r->{status} eq 'uncertain';
    $r->{status} eq 'ok' or fail($r->{reason}//'retained-store-unavailable');budget($s);return $r->{result};
}
sub input {
    my ($s,$outer,$code)=@_;
    my $r=MercuryInputStore::with_existing_store($outer,$s->{deadline},sub {
        my ($ctx)=@_;check_context($s,$ctx);return $code->($ctx);
    });return unwrap($s,$r);
}
sub locked {
    my ($s,$code)=@_;return with_team($s,sub {input($s,$_[0],$code)});
}
sub event {
    my ($s,$ctx,$record,$type)=@_;
    my $v=MercuryInputState::transition($record->{value},$s->{seat},MercuryInputState::handle($record->{value},$s->{seat}),$type);
    # A throw can lose the storage return after rename. Keep a conservative
    # retained result from before the publication attempt until final cleanup.
    $s->{changed}=1;
    my $r=MercuryInputStore::publish($ctx,$record->{identity},$v);
    my $stable=MercuryInputStore::stabilize($ctx);
    $r->{durable} && $stable->{durable} && same($r,$stable) or fail('retained-publication-not-stable');
    return $stable;
}
sub run {
    my ($label,$binding,$name,$requested,$arity,$body,$cleanup)=@_;
    my $start=now();my $old=alarm(0);my $old_end=$old>0?$start+$old:undef;
    my $s={ordered=>[],changed=>0,in_body=>0};my ($out,$error);my $expired=0;
    {
        local $SIG{ALRM}=sub {$expired=1;fail('retained-input-deadline') if $s->{in_body}};
        eval {
            local $s->{in_body}=1;
            $arity==5 && MercuryInputState::number($requested) or fail('invalid-retained-boundary');
            $s->{deadline}=$requested<$start+3?$requested:$start+3;
            $s->{deadline}=$old_end if defined($old_end) && $old_end<$s->{deadline};budget($s);alarm($s->{deadline}-now());
            MercuryInputFileStore::assert_unlocked();
            !length($ENV{MERCURY_AGENT}//'') or fail('bound-agent-cannot-maintain-input');
            MercuryInputState::exact($binding,'project_id collaboration') && MercuryInputState::id($binding->{project_id})
                && defined($name) && !ref($name) && $name=~/\A(?:left|right)\z/ or fail('invalid-retained-binding');
            MercuryInputState::physical($binding->{collaboration});$s->{binding}=copy($binding);$s->{seat}=$name;
            !length($ENV{MERCURY_TEAM_LOCK_FD}//'') or fail('inherited-team-context-refused');
            MercuryProjectFormat::assert_project({collab=>$binding->{collaboration}{path},project_id=>$binding->{project_id}});
            budget($s);
            $out=$body->($s);
            budget($s);alarm(0);1;
        } or $error=$@;
        alarm(0);
        eval {$cleanup->($s) if $cleanup;1} or $error//=$@;
        eval {close_ordered($s);1} or $error//=$@;
    }
    $error='input-boundary: retained-input-deadline'.(defined($error)?'; caught: '.$error:'') if $expired;
    if(defined($old_end)) {
        my $left=$old_end-now();
        if($left>0) {alarm($left)}
        elsif(ref($SIG{ALRM}) eq 'CODE') {$SIG{ALRM}->('ALRM')}
        elsif(($SIG{ALRM}//'DEFAULT') ne 'IGNORE') {kill('ALRM',$$) or fail('outer-alarm-delivery-failed')}
    }
    if(defined($error)) {
        $error=~s/[\x00-\x1f\x7f]/ /g;
        return {status=>$s->{changed}?'uncertain':'refused',reason=>'input-'.$label.'-unavailable',detail=>substr($error,0,240),authority=>'none',durable=>JSON::PP::false};
    }
    return {%$out,authority=>'none'};
}
1;
