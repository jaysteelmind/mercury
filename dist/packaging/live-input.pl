#!/usr/bin/env perl
# Internal finite key boundary. Screen observation and retry/settle waits belong
# to the caller, outside team.lock. This leaf owns the lock through one bounded
# tmux send. It does not authorize lifecycle exceptions or establish runtime proof.
use strict;
use warnings;
use FindBin qw($RealBin);
use Cwd qw(abs_path);
use Fcntl qw(F_GETFD F_SETFD FD_CLOEXEC);
use POSIX qw(setsid WNOHANG);
use IO::Select;
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC sleep);
require "$RealBin/live-admission.pl";

sub fail {die "input: $_[0]\n"}
sub send_key {
    my ($lock,@cmd)=@_;
    # Install before fork: TERM in the parent-side setup window must not leave
    # an unsupervised client holding the inherited lock or sending a late key.
    my $cancelled='';local $SIG{TERM}=sub{$cancelled='TERM'};local $SIG{INT}=sub{$cancelled='INT'};
    pipe(my $read,my $write) or fail('key pipe failed');
    my $pid=fork();defined($pid) or fail('key fork failed');
    if(!$pid) {
        setsid()>=0 or POSIX::_exit(127);
        $SIG{TERM}=$SIG{INT}=$SIG{ALRM}='DEFAULT';
        # A relative alarm survives exec. If the supervising parent is killed
        # uncatchably, the trusted short tmux client still cannot retain its
        # inherited lock forever. Normal supervision has the tighter 1s bound.
        alarm 2;
        close $read;open STDIN,'<','/dev/null';open STDOUT,'>&',$write;open STDERR,'>&',$write;close $write;
        # The parent retains the lock while waiting/cleaning up. Also retain its
        # description in the short client, so ordinary parent termination cannot
        # release it before that client has been cleaned up.
        my $flags=fcntl($lock,F_GETFD,0);defined($flags) or POSIX::_exit(127);
        fcntl($lock,F_SETFD,$flags & ~FD_CLOEXEC) or POSIX::_exit(127);
        exec {$cmd[0]} @cmd or POSIX::_exit(127);
    }
    close $write;
    my $select=IO::Select->new($read);my ($raw,$rc,$eof)=('',undef,0);my $end=clock_gettime(CLOCK_MONOTONIC)+1;
    while(!$cancelled && clock_gettime(CLOCK_MONOTONIC)<$end) {
        if(!$eof && $select->can_read(.01)) {
            my $n=sysread($read,my $b,8192);last unless defined($n);
            if($n){$raw.=$b;last if length($raw)>65536}else{$eof=1}
        }
        if(!defined($rc) && waitpid($pid,WNOHANG)==$pid){$rc=$?}
        last if defined($rc) && $eof;sleep .005 if $eof;
    }
    if($cancelled || !defined($rc) || !$eof) {
        kill 'TERM',-$pid;kill 'TERM',$pid unless defined $rc;sleep .02;
        kill 'KILL',-$pid;kill 'KILL',$pid unless defined $rc;
        waitpid($pid,0) unless defined $rc;close $read;
        fail($cancelled ? 'key interrupted; client cleaned up' : 'key timeout or oversized response; client cleaned up');
    }
    close $read;$rc==0 or fail('key client failed');
}

my $held=0;
sub deliver {
    my ($confirm)=@_;
    my ($collab,$id,$token,$actor,$pane,$action,@values)=@ARGV;
    @ARGV>=7 && defined($action) or fail('usage: live-input.pl COLLAB ID TOKEN PARTICIPANT PANE text TEXT | keys C-m|C-u|C-e C-u');
    ($ENV{MERCURY_AGENT}//'') eq '' or fail('coordinator input is not a bound-agent route');
    ($ENV{MERCURY_TEAM_LOCK_FD}//'') eq '' or fail('input leaf must own its team lock');
    my @key;
    my $observed;
    my $chat=$action eq 'startup' || $action eq 'wake';
    if($chat) {
        ($actor eq 'symi' || ($actor eq 'antigravity' && $action eq 'wake')) &&
          @values==1 && length($values[0]) && length($values[0])<=65536 && $values[0]!~/[\x00-\x1f\x7f]/
          or fail('invalid chat line');
        # A paste containing CR becomes a newline in Symi. Wait outside
        # team.lock for the complete draft, then admit the recipient again.
        my $until=clock_gettime(CLOCK_MONOTONIC)+2;
        while (1) {
            open my $screen,'-|',$^X,"$RealBin/antigravity-screen.pl",$actor,$action,$pane,
                ($confirm ? @values : ()) or fail('screen unavailable');
            my $state=<$screen>//'';
            close($screen) or fail('screen unavailable');
            last if $state eq ($confirm ? "owned auto\n" : "idle auto\n");
            fail('waiting for empty chat') unless $confirm;
            fail('startup or wake text not confirmed; Enter withheld')
                unless $state eq "pending -\n" && clock_gettime(CLOCK_MONOTONIC)<$until;
            sleep .08;
        }
        $observed=clock_gettime(CLOCK_MONOTONIC);
        @key=$confirm ? ('C-m') : ('-l','--',$values[0].($actor eq 'symi' ? '' : "\r"));
    } elsif($action eq 'text') {
        @values==1 && length($values[0])>0 && length($values[0])<=65536 && $values[0]!~/\x00/
          or fail('invalid literal text');
        @key=('-l','--',$values[0]);
    } elsif($action eq 'keys') {
        (@values==1 && $values[0]=~/\A(?:C-m|C-u)\z/)
          || (@values==2 && $values[0] eq 'C-e' && $values[1] eq 'C-u') or fail('unsupported key operation');
        @key=@values;
    } else {fail('unsupported input action')}
    defined($pane) && $pane=~/\A%[0-9]+\z/ or fail('invalid pane');
    $id=MercuryProjectFormat::assert_project({collab=>$collab,project_id=>$id});
    my $app=abs_path("$RealBin/..");my ($k,$error)=MercuryRoster::kinds($app);$k or fail($error);
    my $store=MercuryChange::open_store($collab,$id,$k,'shared');
    # Untouched legacy state has no lock yet. Serialize first use, then check
    # again under that lock; a concurrently activated roster cannot inherit it.
    $store=MercuryChange::open_store($collab,$id,$k,'exclusive') unless $store->{lock};
    MercuryProjectFormat::assert_project({collab=>$collab,project_id=>$id});
    my $current=MercuryDelivery::check($store,$app,$token,$ENV{MERCURY_LAUNCH_ID}//'');
    $actor eq $current->{participant} or MercuryDelivery::fail(5,'input participant differs from captured recipient');
    ($chat ? $current->{kind} eq $actor : $current->{kind}=~/\A(?:claude|codex)\z/) or fail('unqualified-screen-set');
    my $left=length($ENV{MERCURY_LEFT_PANE}//'') ? $ENV{MERCURY_LEFT_PANE} : $ENV{MERCURY_CLAUDE_PANE}//'';
    my $right=length($ENV{MERCURY_RIGHT_PANE}//'') ? $ENV{MERCURY_RIGHT_PANE} : $ENV{MERCURY_CODEX_PANE}//'';
    $left=~/\A%[0-9]+\z/ && $right=~/\A%[0-9]+\z/ && $left ne $right
      or fail('missing or ambiguous launch pane binding');
    $pane eq ($current->{seat} eq 'left' ? $left : $right)
      or MercuryDelivery::fail(5,'input pane differs from captured seat');
    MercuryChange::locked($store,0);
    # Claim before typing. An empty redraw cannot prove the paste was lost.
    # Keep the pane blocked through errors and coordinator restarts.
    if ($actor eq 'symi' && $chat && !$confirm) {
        send_key($store->{lock},'tmux','set-option','-po','-t',$pane,'@mercury_symi_hold',"$$");
        $held=1;
    }
    fail('stale chat observation') if $chat && clock_gettime(CLOCK_MONOTONIC)-$observed > .25;
    send_key($store->{lock},'tmux','send-keys','-t',$pane,@key);
    if ($held && $confirm) {
        send_key($store->{lock},'tmux','set-option','-pu','-t',$pane,'@mercury_symi_hold');
        $held=0;
    }
}
my $rc=0;
eval {
    deliver(0);
    if ($ARGV[3] eq 'symi' && $ARGV[5] =~ /^(?:startup|wake)$/) {
        sleep .15;
        deliver(1);
    }
    1;
} or do {my $error=$@;$rc=$error=~/\A(?:delivery\[5\]:|mercury project (?:identity|format):)/ ? 5 : 2;print STDERR $error};
print STDERR "Mercury: Symi input paused. Check and clear the draft before resuming from a shell with tmux set-option -pu -t $ARGV[4] \@mercury_symi_hold\n" if $held;
exit $rc;
