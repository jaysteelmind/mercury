#!/usr/bin/env perl
# Shell writers hold team.lock and check the agent-change gate. Bound callers
# additionally prove their current seat binding.
# Usage:
#   bound-exec.pl [--try] COLLAB -- COMMAND [ARGS...]   take state/team.lock SHARED, check the change gate and binding
#                                               (MercuryRoster::assert_bound) and exec COMMAND with the lock
#                                               descriptor inherited (MERCURY_TEAM_LOCK_FD), so the lock is
#                                               held until the writer exits; roster transitions (exclusive)
#                                               wait for it, and a transition that won first refuses it here.
#                                               --try refuses immediately when team.lock is busy.
#   bound-exec.pl --enter COLLAB FD             re-entry of a writer that inherited FD: retain EX or take SH
#                                               on that description and re-check the gate and binding under it;
#                                               exit 0 proceed, 1 FD is not team.lock (re-run via the first form),
#                                               2 refused.
# Lock order (S2 plan r3): home lock -> team.lock -> workflow.lock -> component locks. Writers must not
# daemonize while holding the descriptor. Orchestration contract, not an OS security boundary.
use strict;
use warnings;
use Cwd qw(abs_path);
use FindBin qw($RealBin);
use Fcntl qw(:DEFAULT :flock O_NOFOLLOW F_GETFD F_SETFD FD_CLOEXEC);
use JSON::PP ();
require "$RealBin/roster.pl";
require "$RealBin/bootstrap.pl";
require "$RealBin/agent-change.pl";
require "$RealBin/project-format.pl";

sub fail { print STDERR "mercury: $_[0]\n"; exit 2 }
sub check_format {
    my ($collab,$id)=@_;
    eval {MercuryProjectFormat::assert_project({collab=>$collab,project_id=>$id});1}
        or do {my $error=$@;chomp $error;fail($error)};
}
my $try = ($ARGV[0]//'') eq '--try';
shift @ARGV if $try;  # coordinator ticks skip a busy team lock instead of waiting

# enter_lock(COLLAB, FD|undef) -> handle holding team.lock SH or inherited EX with admission checked under it.
# With FD (re-entry of a writer that inherited a descriptor) the lock is taken on THAT open file description,
# so it lasts while the writer keeps it open; file identity alone is never accepted as proof of either the
# lock or the binding. Exit 1 when FD is not a descriptor of team.lock (the caller re-runs through the
# ordinary path), exit 2 on refusal.
sub enter_lock {
    my ($collab, $fd) = @_;
    $collab=eval {MercuryProjectFormat::canonical_collab($collab)};
    !$@ or do {my $error=$@;chomp $error;fail($error)};
    my $id=($collab =~ m{/([^/]+)/*\z})[0];
    check_format($collab,$id);
    my $state = "$collab/state";
    if (!-e $state && !-l $state && ($ENV{MERCURY_AGENT}//'') eq '') {
        mkdir($state,0700) || (-d $state && !-l $state) or fail('cannot create project state directory');
    }
    -d $state && !-l $state or fail('project state directory missing or linked');
    my $lock;
    if (defined $fd) {
        $fd =~ /\A\d{1,4}\z/ or exit 1;
        open($lock, '<&', $fd) or exit 1;
        my @a = stat($lock); my @b = lstat("$state/team.lock");
        @a && @b && -f _ && $a[0] == $b[0] && $a[1] == $b[1] or exit 1;
    } else {
        sysopen($lock, "$state/team.lock", O_RDWR|O_CREAT|O_NOFOLLOW, 0600) or fail("team lock: $!");
        -f $lock or fail('team lock is not regular');
    }
    # A nested writer may inherit EX from a controller/finalizer. Preserve that
    # stronger lock instead of silently downgrading its shared open description.
    my $exclusive;
    if (defined $fd) {
        local $ENV{MERCURY_TEAM_LOCK_FD}=$fd;
        $exclusive=MercuryBootstrap::inherited_ex_lock($collab);
    }
    if ($try) {
        flock($lock, LOCK_SH|LOCK_NB) or fail('team state busy') unless $exclusive;
    } else {
    flock($lock, LOCK_SH) or fail('cannot lock team state') unless $exclusive;
    }
    # Includes new-project mkdir/another writer winning between precheck and lock.
    check_format($collab,$id);
    my ($kinds, $kerr) = MercuryRoster::kinds(abs_path("$RealBin/.."));
    $kinds or fail("agent-kind registry: $kerr");
    my $store=MercuryChange::held_store($collab,$id,$kinds,$lock,$exclusive?'exclusive':'shared');
    MercuryChange::assert_mutation($store,'ordinary writer');
    return $lock if ($ENV{MERCURY_AGENT}//'') eq '';
    my $json = JSON::PP->new->utf8;
    my $read_json = sub {
        my ($p) = @_;
        return undef unless -e $p || -l $p;
        -f $p && !-l $p or fail("not a regular file: $p");
        open(my $f, '<:raw', $p) or fail("cannot read $p");
        local $/; my $v = eval { $json->decode(<$f> // '') }; close $f;
        ref($v) eq 'HASH' or fail("invalid JSON: $p");
        return $v;
    };
    my $roster;
    if (my $t = $read_json->("$state/team.json")) {
        if (exists $t->{roster}) {
            my $e = MercuryRoster::validate($t->{roster}, $kinds);
            !defined($e) or fail("invalid team roster: $e");
            $roster = $t->{roster};
        }
    }
    $roster //= MercuryRoster::default_roster($kinds);
    my $wl;
    if (my $w = $read_json->("$state/workflow.json")) { $wl = $w->{launch} }
    my ($ok, $why) = MercuryRoster::assert_bound($roster, { actor => $ENV{MERCURY_AGENT} // '', seat => $ENV{MERCURY_SEAT},
        incarnation => $ENV{MERCURY_INCARNATION}, launch => $ENV{MERCURY_LAUNCH_ID}, workflow_launch => $wl });
    $ok or fail("binding refused ($why); this agent is not the current occupant of its seat" .
        ($why eq 'restart-required' ? ' - restart Mercury' : ''));
    return $lock;
}

if (($ARGV[0] // '') eq '--enter') {
    my (undef, $collab, $fd) = @ARGV;
    defined($collab) && $collab =~ m{\A/} && defined($fd) or exit 1;
    enter_lock($collab, $fd);
    exit 0;
}

my ($collab, $sep, @cmd) = @ARGV;
defined($collab) && $collab =~ m{\A/} && ($sep // '') eq '--' && @cmd or fail('usage: bound-exec.pl COLLAB -- COMMAND [ARGS...]');
my $lock = enter_lock($collab, undef);

my $flags = fcntl($lock, F_GETFD, 0) or fail('cannot inspect team lock descriptor');
fcntl($lock, F_SETFD, $flags & ~FD_CLOEXEC) or fail('cannot retain team lock across exec');
$ENV{MERCURY_TEAM_LOCK_FD} = fileno($lock);
exec { $cmd[0] } @cmd or fail("cannot run $cmd[0]");
