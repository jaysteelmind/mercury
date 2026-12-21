#!/usr/bin/env perl
# 2026-12-09 — protocol_version: 1: agentchange S2d-2a — the team roster's participant ids for shell consumers.
# Usage: roster-ids.pl COLLAB active|known      ids separated by spaces (active: left then right seat;
#                                              known: in roster order)
#        roster-ids.pl COLLAB peer ID          the other active participant
#        roster-ids.pl COLLAB is-active|is-known ID   exit status only
#        roster-ids.pl COLLAB seats            one line per seat: SEAT PARTICIPANT KIND INCARNATION (left, then right)
# The roster comes from the canonical reader (packaging/team.pl `roster`), so every team-state rule applies
# here too: absent team state = the implicit default roster; malformed, unsupported or otherwise invalid
# team state (including a missing required roster or invalid live roles) fails closed (exit 2).
use strict;
use warnings;
use FindBin qw($RealBin);
use JSON::PP ();
sub fail { print STDERR "mercury roster: $_[0]\n"; exit 2 }
my ($collab, $what, $id) = @ARGV;
defined($collab) && defined($what) or fail('usage: roster-ids.pl COLLAB active|known|peer ID|is-active ID|is-known ID');
# Canonical team selection binds the physical project once and checks the
# original environment independently. An alias basename is not an expected ID.
open(my $h, '-|', 'perl', "$RealBin/team.pl", $collab, '', 'roster') or fail('cannot run the team roster reader');
local $/; my $out = <$h> // ''; close($h);
$? == 0 or fail('team roster unavailable (invalid or unreadable team state)');
my $r = eval { JSON::PP->new->utf8->decode($out) };
ref($r) eq 'HASH' && ref($r->{seats}) eq 'HASH' && ref($r->{known}) eq 'ARRAY' or fail('team roster unavailable');
my @active = map { $r->{seats}{$_}{participant} } qw(left right);
my @known = map { $_->{participant} } @{$r->{known}};
if ($what eq 'active') { print "@active\n"; exit 0 }
if ($what eq 'seats') { for my $s (qw(left right)) { print "$s $r->{seats}{$s}{participant} $r->{seats}{$s}{kind} $r->{seats}{$s}{incarnation}\n" } exit 0 }
if ($what eq 'known') { print "@known\n"; exit 0 }
my %is_active = map { $_ => 1 } @active; my %is_known = map { $_ => 1 } @known;
if ($what eq 'peer') { defined($id) && $is_active{$id} or exit 1; print((grep { $_ ne $id } @active)[0], "\n"); exit 0 }
if ($what eq 'is-active') { exit(defined($id) && $is_active{$id} ? 0 : 1) }
if ($what eq 'is-known') { exit(defined($id) && $is_known{$id} ? 0 : 1) }
fail('unknown query');
