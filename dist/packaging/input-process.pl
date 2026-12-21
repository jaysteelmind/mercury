# Actual local observations for an owned single-threaded input helper. Linux
# only; no caller-selected proc root, subprocess, mutation or ownership takeover.
# Absence is an observation, not permission to adopt a ledger or retire a runtime.
package MercuryInputProcess;
use strict;
use warnings;
use JSON::PP ();
use Fcntl qw(:DEFAULT :mode O_NOFOLLOW O_NONBLOCK);
use Errno qw(ENOENT ESRCH);
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC alarm);
use Cwd qw(abs_path);
use File::Basename qw(dirname);
require(dirname(abs_path(__FILE__)).'/input-state.pl');
sub fail {die "input-process: $_[0]\n"}
sub now {clock_gettime(CLOCK_MONOTONIC)}
sub budget {now()<$_[0]{deadline} or fail('process-observation-deadline')}
sub same {MercuryInputState::same(@_)}
sub pid_ok {MercuryInputState::integer($_[0],1,2147483647)}
sub meta {
    my (@s)=@_;return undef unless @s;
    return {device=>0+$s[0],inode=>0+$s[1],mode=>0+$s[2],links=>0+$s[3],uid=>0+$s[4]};
}
sub directory {
    my ($path,$uid,$optional)=@_;my @s=lstat($path);
    if(!@s) {return undef if $optional && $! == ENOENT;fail('process-directory-unavailable')}
    S_ISDIR($s[2]) && $s[4]==$uid or fail('unsafe-process-directory');
    # /proc's link count follows process population. It is not an identity
    # attribute and can change while unrelated processes start or exit.
    my $identity=meta(@s);delete($identity->{links});return $identity;
}
sub bytes {
    my ($s,$path,$maximum,$uid,$optional)=@_;budget($s);
    if(!sysopen(my $fh,$path,O_RDONLY|O_NOFOLLOW|O_NONBLOCK)) {
        return undef if $optional && $! == ENOENT;fail('process-file-unavailable');
    }else {
        my @before=stat($fh);
        @before && S_ISREG($before[2]) && $before[4]==$uid && $before[3]==1 or fail('unsafe-process-file');
        # INPUT_PROCESS_READ
        my $raw='';while(1) {
            budget($s);my $n=sysread($fh,my $part,1024);defined($n) or fail('process-read-failed');last unless $n;
            $raw.=$part;length($raw)<=$maximum or fail('oversized-process-observation');
        }
        my @after=stat($fh);close($fh) or fail('process-close-failed');my @named=lstat($path);
        if(!@named && $optional && $! == ENOENT) {return undef}
        same(meta(@before),meta(@after)) && same(meta(@after),meta(@named)) or fail('process-file-changed');
        budget($s);return $raw;
    }
}
sub namespace {
    my ($s,$pid,$kind,$optional)=@_;budget($s);
    my $path='/proc/'.sprintf('%d',0+$pid).'/ns/'.$kind;my $raw=readlink($path);
    if(!defined($raw)) {return undef if $optional && $! == ENOENT;fail('process-namespace-unavailable')}
    $raw=~/\A\Q$kind\E:\[((?:0|[1-9][0-9]{0,19}))\]\z/ or fail('invalid-process-namespace');
    return "$1";
}
sub domain {
    my ($s)=@_;budget($s);$^O eq 'linux' or fail('input-runtime-platform-unqualified');
    my $root=directory('/proc',0,0);(abs_path('/proc')//'') eq '/proc' or fail('proc-root-unqualified');
    my $self=readlink('/proc/self');defined($self) && $self eq sprintf('%d',0+$$) or fail('proc-pid-namespace-mismatch');
    # A proc mount for an ancestor PID namespace can happen to give this helper
    # the same numeric PID. NSpid must expose exactly our one namespace, not a
    # chain whose first and last numbers merely happen to match.
    my $status=bytes($s,'/proc/'.sprintf('%d',0+$$).'/status',32768,$<,0);
    my @lines=$status=~/^NSpid:[ \t]+([^\n]+)\n/gm;
    @lines==1 or fail('proc-pid-namespace-mismatch');my @pids=split /[ \t]+/,$lines[0];
    @pids==1 && $pids[0] eq sprintf('%d',0+$$) or fail('proc-pid-namespace-mismatch');
    my $boot=bytes($s,'/proc/sys/kernel/random/boot_id',128,0,0);
    $boot=~/\A([a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12})\n?\z/ or fail('invalid-boot-identity');
    my $id="$1";my $pidns=namespace($s,$$,'pid',0);my $timens=namespace($s,$$,'time',0);
    same($root,directory('/proc',0,0)) or fail('proc-root-changed');budget($s);
    return {id=>'linux:'.$id.':pidns:'.$pidns.':timens:'.$timens,pidns=>$pidns,timens=>$timens};
}
sub parse_stat {
    my ($raw,$pid)=@_;pid_ok($pid) && defined($raw) && !ref($raw) && length($raw)<=8192 && $raw!~/\x00/
        && $raw=~/\A([0-9]+) \(/ && $1 eq sprintf('%d',0+$pid) or fail('invalid-process-stat');
    my $last=rindex($raw,') ');$last>=0 or fail('invalid-process-stat');
    my @fields=split /\s+/,substr($raw,$last+2);
    @fields>=20 && $fields[0]=~/\A[A-Za-z]\z/ && $fields[19]=~/\A(?:0|[1-9][0-9]{0,19})\z/ or fail('invalid-process-stat');
    for(@fields[1..$#fields]) {/\A-?[0-9]+\z/ or fail('invalid-process-stat')}
    return {ticks=>''.$fields[19],native_state=>''.$fields[0]};
}
sub missing {
    my ($pid)=@_;
    # ENOENT alone could be a restricted/unavailable proc view. Signal zero does
    # not deliver a signal; only ESRCH corroborates absence in this PID namespace.
    my $exists=kill(0,0+$pid);my $error=0+$!;
    !$exists && $error==ESRCH or fail('process-presence-unavailable');return undef;
}
sub process {
    my ($s,$pid,$d)=@_;my $path='/proc/'.sprintf('%d',0+$pid);budget($s);
    my $before=directory($path,$<,1);return missing($pid) unless $before;
    my @observations;
    for(1..2) {
        my $raw=bytes($s,$path.'/stat',8192,$<,1);return missing($pid) unless defined($raw);
        push @observations,parse_stat($raw,$pid);
    }
    $observations[0]{ticks} eq $observations[1]{ticks} or fail('process-changed-during-observation');
    my $pidns=namespace($s,$pid,'pid',1);return missing($pid) unless defined($pidns);
    my $timens=namespace($s,$pid,'time',1);return missing($pid) unless defined($timens);
    $pidns eq $d->{pidns} && $timens eq $d->{timens} or fail('process-clock-domain-changed');
    my $after=directory($path,$<,1);return missing($pid) unless $after;
    same($before,$after) or fail('process-directory-changed');budget($s);
    return {process=>{pid=>0+$pid,start=>$d->{id}.':start:'.$observations[1]{ticks}},native_state=>$observations[1]{native_state}};
}
sub observe {
    my ($s,$pid)=@_;pid_ok($pid) or fail('invalid-process-pid');
    my $before=domain($s);my $p=process($s,$pid,$before);my $after=domain($s);
    same($before,$after) or fail('process-clock-domain-changed');
    return {status=>'observed',state=>$p?'present':'absent',clock=>{id=>$after->{id},now=>now()},
        process=>$p?$p->{process}:undef,native_state=>$p?$p->{native_state}:undef};
}
sub boundary {
    my ($requested,$code)=@_;my $start=now();my $old_alarm=alarm(0);my $old_end=$old_alarm>0?$start+$old_alarm:undef;
    my $s={in_body=>0};my ($out,$error);my $expired=0;
    {
        local $SIG{ALRM}=sub {$expired=1;fail('process-observation-deadline') if $s->{in_body}};
        eval {
            local $s->{in_body}=1;MercuryInputState::number($requested) && ref($code) eq 'CODE' or fail('invalid-process-boundary');
            $s->{deadline}=$requested<$start+1?$requested:$start+1;
            $s->{deadline}=$old_end if defined($old_end) && $old_end<$s->{deadline};budget($s);
            alarm($s->{deadline}-now());$out=$code->($s);budget($s);alarm(0);1;
        } or $error=$@;
        alarm(0);
    }
    $error='input-process: process-observation-deadline' if $expired;
    if(defined($old_end)) {
        my $remaining=$old_end-now();
        if($remaining>0) {alarm($remaining)}
        elsif(ref($SIG{ALRM}) eq 'CODE') {$SIG{ALRM}->('ALRM')}
        elsif(($SIG{ALRM}//'DEFAULT') ne 'IGNORE') {kill('ALRM',$$) or fail('outer-alarm-delivery-failed')}
    }
    if(defined($error)) {
        $error=~s/[\x00-\x1f\x7f]/ /g;
        $out={status=>'unavailable',reason=>'input-process-observation-unavailable',detail=>substr($error,0,240)};
    }
    return {%$out,observation_only=>JSON::PP::true,durable=>JSON::PP::false};
}
sub sample {my ($pid,$end)=@_;return boundary($end,sub {observe($_[0],$pid)})}
sub sample_self {return sample(0+$$,$_[0])}
sub prove_absence {
    my ($expected,$end)=@_;
    return boundary($end,sub {
        my ($s)=@_;MercuryInputState::process($expected);
        my $old=$expected->{start};
        $old=~/\A(linux:[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}:pidns:(?:0|[1-9][0-9]{0,19}):timens:(?:0|[1-9][0-9]{0,19})):start:(?:0|[1-9][0-9]{0,19})\z/
            or fail('unqualified-process-identity');
        my $old_domain="$1";my $r=observe($s,$expected->{pid});
        # A foreign boot/namespace is not evidence that a process elsewhere died.
        # Launcher reboot/host ownership proof remains a separate integration task.
        $old_domain eq $r->{clock}{id} or fail('process-clock-domain-changed');
        return {status=>'present',clock=>$r->{clock},process=>$r->{process},native_state=>$r->{native_state}}
            if $r->{process} && same($expected,$r->{process});
        return {status=>'absent',clock=>$r->{clock},proof=>{state=>'absent',process=>MercuryInputState::copy($expected)},
            evidence=>{kind=>$r->{process}?'process-replaced':'process-missing',observed=>$r->{process}}};
    });
}
1;
