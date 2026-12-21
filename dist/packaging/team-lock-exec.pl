#!/usr/bin/env perl
# 2026-12-10 — protocol_version: 1: agentchange S2d-3 — run registration finalization under EXCLUSIVE team.lock.
# Usage:
#   team-lock-exec.pl --exclusive COLLAB -- COMMAND [ARGS...]
#       take state/team.lock EXCLUSIVE (lock order: home lock -> team.lock), admit the caller, and exec COMMAND with
#       the descriptor inherited (MERCURY_TEAM_LOCK_FD) so the lock is held through the whole finalization. A bound
#       caller (MERCURY_AGENT set) is admitted by the bootstrap predicate against the provisional roster
#       (MercuryRoster::assert_bootstrap); a provisional record without one refuses it with restart-required (B1).
#       All callers, including the Operator, check the agent-change gate under EX.
#   team-lock-exec.pl --enter COLLAB FD
#       re-entry: exit 0 when FD is a descriptor of state/team.lock holding the exclusive lock and the caller is
#       still admitted under it; 1 when FD is not such a descriptor (re-run through --exclusive); 2 refused.
# Orchestration contract, not an OS security boundary.
use strict;
use warnings;
use Cwd qw(abs_path);
use FindBin qw($RealBin);
use Fcntl qw(:DEFAULT :flock O_NOFOLLOW F_GETFD F_SETFD FD_CLOEXEC);
require "$RealBin/roster.pl";
require "$RealBin/bootstrap.pl";
require "$RealBin/agent-change.pl";
require "$RealBin/project-format.pl";

sub fail { print STDERR "mercury: $_[0]\n"; exit 2 }
sub canonical_collab {
    my $path=eval {MercuryProjectFormat::canonical_collab($_[0])};
    !$@ or do {my $error=$@;chomp $error;fail($error)};
    return $path;
}
sub check_format {
    my ($collab)=@_;
    eval {MercuryProjectFormat::assert_project({collab=>$collab,project_id=>($collab =~ m{/([^/]+)/*\z})[0]});1}
        or do {my $error=$@;chomp $error;fail($error)};
}

sub admit {   # change gate and optional bound caller under the held lock
    my ($collab,$lock) = @_;
    check_format($collab);
    my $actor = $ENV{MERCURY_AGENT} // '';
    my ($kinds, $kerr) = MercuryRoster::kinds(abs_path("$RealBin/.."));
    $kinds or fail("agent-kind registry: $kerr");
    my $id=($collab =~ m{/([^/]+)/*\z})[0];
    my $store=MercuryChange::held_store($collab,$id,$kinds,$lock,'exclusive');
    MercuryChange::assert_mutation($store,'registration finalization');
    return if $actor eq '';
    # r2 (R6): the bound caller's project and collaboration must be this target (its directory name is the project id).
    my ($tok, $twhy) = MercuryBootstrap::bound_target($collab, ($collab =~ m{/([^/]+)/*\z})[0]);
    $tok or fail("binding refused ($twhy); this agent is bound to another project");
    my $st = MercuryBootstrap::record_state($collab) // '';
    my ($pr, $perr) = MercuryBootstrap::read_provisional($collab, $kinds);
    !defined($perr) or fail("binding refused ($perr)");
    # A ready record whose provisional roster is gone: a concurrent recovery (any team command, e.g. the audit
    # observer's roster read) finished this adoption meanwhile. Nothing remains to write; the caller reports it.
    return if !$pr && $st eq 'ready';
    $pr or fail('binding refused (restart-required); this session predates the bootstrap roster - restart Mercury, or the Operator finalizes from the menu');
    $st eq 'provisional' || $st eq 'ready' or fail('binding refused (no bootstrap authority)');
    my ($ok, $why) = MercuryRoster::assert_bootstrap($pr, { actor => $actor, seat => $ENV{MERCURY_SEAT},
        incarnation => $ENV{MERCURY_INCARNATION}, launch => $ENV{MERCURY_LAUNCH_ID} });
    $ok or fail("binding refused ($why); this agent is not the current occupant of its seat" . ($why eq 'restart-required' ? ' - restart Mercury' : ''));
}

if (($ARGV[0] // '') eq '--enter') {
    my (undef, $collab, $fd) = @ARGV;
    defined($collab) && $collab =~ m{\A/} && defined($fd) or exit 1;
    $collab=canonical_collab($collab);
    check_format($collab);
    local $ENV{MERCURY_TEAM_LOCK_FD} = $fd;
    my $lock=MercuryBootstrap::inherited_ex_lock($collab) or exit 1;
    admit($collab,$lock);
    exit 0;
}
my ($mode, $collab, $sep, @cmd) = @ARGV;
($mode // '') eq '--exclusive' && defined($collab) && $collab =~ m{\A/} && ($sep // '') eq '--' && @cmd
  or fail('usage: team-lock-exec.pl --exclusive COLLAB -- COMMAND [ARGS...]');
$collab=canonical_collab($collab);
check_format($collab);
my $state = "$collab/state";
if (!-d $state && !-l $state && ($ENV{MERCURY_AGENT} // '') ne '') { fail('binding refused (restart-required); this session predates the bootstrap roster - restart Mercury, or the Operator finalizes from the menu') }
-d $state && !-l $state or fail('project state directory missing or linked');
umask 0077;
sysopen(my $lock, "$state/team.lock", O_RDWR|O_CREAT|O_NOFOLLOW, 0600) or fail("team lock: $!");
-f $lock or fail('team lock is not regular');
flock($lock, LOCK_EX) or fail('cannot lock team state');
admit($collab,$lock);
my $flags = fcntl($lock, F_GETFD, 0) or fail('cannot inspect team lock descriptor');
fcntl($lock, F_SETFD, $flags & ~FD_CLOEXEC) or fail('cannot retain team lock across exec');
$ENV{MERCURY_TEAM_LOCK_FD} = fileno($lock);
exec { $cmd[0] } @cmd or fail("cannot run $cmd[0]");
