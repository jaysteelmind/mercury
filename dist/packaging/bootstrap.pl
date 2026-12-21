#!/usr/bin/env perl
# 2026-12-10 — protocol_version: 1: agentchange S2d-3 — the provisional bootstrap roster (S2 plan r3 P4, B1/B2).
# A provisional project's launch authority before registration is `state/roster.provisional.json`: the roster schema
# plus `phase: bootstrap` (strict binding, written by team.pl begin-launch under team.lock). Finalization adopts it:
# record -> ready, team.json roster, workflow launch, then the file is removed. Shared by team.pl, workflow.pl and
# team-lock-exec.pl. Orchestration contract, not an OS security boundary.
package MercuryBootstrap;
use strict;
use warnings;
use Fcntl qw(:DEFAULT :flock O_NOFOLLOW);
use JSON::PP ();

our $FILE = 'roster.provisional.json';
sub file { return $FILE }

# record_state(COLLAB) -> the project record's `state:` header value, or undef.
sub record_state {
    my ($collab) = @_;
    my $p = "$collab/project.md";
    return undef if -l $p || !-f $p;
    open(my $f, '<', $p) or return undef;
    while (my $l = <$f>) { last if $l =~ /^\s*$/; return $1 if $l =~ /^state:[ \t]*(\S+)[ \t]*$/ }
    return undef;
}

# record_field(COLLAB, NAME) -> a header field of the project record (e.g. created_by), or undef. r4 (R5b).
sub record_field {
    my ($collab, $name) = @_;
    my $p = "$collab/project.md";
    return undef if -l $p || !-f $p;
    open(my $f, '<', $p) or return undef;
    while (my $l = <$f>) { last if $l =~ /^\s*$/; return $1 if $l =~ /^\Q$name\E:[ \t]*(\S+)[ \t]*$/ }
    return undef;
}

# read_provisional(COLLAB, KINDS) -> (undef, undef) absent; (ROSTER_WITHOUT_PHASE, undef, RAW) valid; (undef, reason) invalid.
sub read_provisional {
    my ($collab, $kinds) = @_;
    my $p = "$collab/state/$FILE";
    return (undef, undef) unless -e $p || -l $p;
    return (undef, 'provisional roster is not a regular file') if -l $p || !-f $p;
    open(my $f, '<:raw', $p) or return (undef, "cannot read provisional roster: $!");
    local $/; my $raw = <$f> // ''; close $f;
    my $pr = eval { JSON::PP->new->utf8->decode($raw) };
    return (undef, 'provisional roster is not a JSON object') unless ref($pr) eq 'HASH';
    return (undef, 'provisional roster is not in the bootstrap phase') unless ($pr->{phase} // '') eq 'bootstrap';
    my %r = %$pr; delete $r{phase};
    my $e = MercuryRoster::validate(\%r, $kinds);
    return (undef, "invalid provisional roster: $e") if defined $e;
    return (undef, 'provisional roster is not strict') unless ref($r{binding}) eq 'HASH';
    return (\%r, undef, $pr);
}

# inherited_ex_lock(COLLAB) -> the handle of MERCURY_TEAM_LOCK_FD when it is a descriptor of state/team.lock whose
# open file description holds the EXCLUSIVE lock; else undef. Called only by the internal (class I) continuation routes.
# r2 (R1): it never changes an inherited lock's mode. An INDEPENDENT open file description first probes with
# LOCK_SH|LOCK_NB: success proves no exclusive holder exists (the inherited descriptor holds at most a shared lock, or
# none), so undef is returned without touching it. Only when some description holds EX is LOCK_EX|LOCK_NB applied to the
# inherited one: a no-op for that holder, and a plain refusal (nothing held to convert) for any other description.
sub inherited_ex_lock {
    my ($collab) = @_;
    my $fd = $ENV{MERCURY_TEAM_LOCK_FD} // '';
    return undef unless $fd =~ /\A\d{1,4}\z/ && $fd > 2;
    my $h;
    open($h, '+<&=', $fd) or open($h, '<&=', $fd) or return undef;
    my $lp = "$collab/state/team.lock";
    my @a = stat($h); my @b = lstat($lp);
    return undef unless @a && @b && -f _ && $a[0] == $b[0] && $a[1] == $b[1];
    sysopen(my $probe, $lp, O_RDONLY | O_NOFOLLOW) or return undef;
    my @c = stat($probe);
    return undef unless @c && $c[0] == $b[0] && $c[1] == $b[1];
    if (flock($probe, LOCK_SH | LOCK_NB)) { close $probe; return undef }
    close $probe;
    return flock($h, LOCK_EX | LOCK_NB) ? $h : undef;
}

# bound_target(COLLAB, ID) -> (1) when the caller is unbound or bound to exactly this project (MERCURY_PROJECT_ID = ID
# and MERCURY_COLLAB resolves to COLLAB); else (0, 'other-project'). r2 (R6): checked before any bootstrap publication.
sub bound_target {
    my ($collab, $id) = @_;
    return (1) if ($ENV{MERCURY_AGENT} // '') eq '';
    my $pid = $ENV{MERCURY_PROJECT_ID} // ''; my $bc = $ENV{MERCURY_COLLAB} // '';
    return (0, 'other-project') unless $pid ne '' && defined($id) && $pid eq $id && $bc ne '';
    require Cwd;
    my ($x, $y) = (Cwd::abs_path($bc), Cwd::abs_path($collab));
    return (0, 'other-project') unless defined($x) && defined($y) && $x eq $y;
    return (1);
}

# same(A, B) -> the two rosters are identical (canonical JSON).
sub same { my $j = JSON::PP->new->canonical; return $j->encode($_[0]) eq $j->encode($_[1]) }

1;
