#!/usr/bin/env perl
# 2026-10-29 — protocol_version: 1: rename the codex agent identity to jaiharness in existing collaborations.
# 2026-11-15 — protocol_version: 1: the retired identities (codex, jaiharness) are renamed to symi.
# Usage: agent-rename.pl ROOT dry-run|confirm|rollback --project DIR ...
# Agent-owned shards and inbox move to the new name; exact agent values (and keys) in the team, workflow
# and registration state and the HANDOFF routing fields are rewritten. Free text, logs, notes, memory
# facts and audit history keep their historical wording. Ephemeral live-session files for the old name are
# removed. Confirm writes a journal (preimages + renames) under ROOT/.migrate/agents-<ts>/ first; rollback
# restores the latest journal. The caller holds the home lock and has refused live sessions.
use strict;
use warnings;
use JSON::PP;
use File::Copy qw(copy);
use File::Path qw(make_path remove_tree);
use POSIX qw(strftime);

my @OLD = ('codex', 'jaiharness');   # retired agent identities, oldest first
my $NEW = 'symi';
my %OLD = map { $_ => 1 } @OLD;
my $OLDRE = join '|', map { quotemeta } @OLD;
my ($root, $action, @rest) = @ARGV;
die "usage: agent-rename.pl ROOT dry-run|confirm|rollback --project DIR ...\n"
  unless defined $action && $action =~ /\A(?:dry-run|confirm|rollback)\z/;
my @projects;
while (@rest) { my $f = shift @rest; die "unexpected argument: $f\n" unless $f eq '--project' && @rest; push @projects, shift @rest }

sub say_ { print "MIGRATE_AGENTS @_\n" }
sub slurp { my $p = shift; open my $h, '<:raw', $p or die "read $p: $!\n"; local $/; my $t = <$h>; close $h; $t }
sub spew {
  my ($p, $t) = @_;
  my $tmp = "$p.agent-rename.$$";
  open my $h, '>:raw', $tmp or die "write $tmp: $!\n"; print $h $t or die "write $tmp: $!\n"; close $h or die "close $tmp: $!\n";
  my $mode = (stat $p)[2]; chmod($mode & 07777, $tmp) if defined $mode;
  rename $tmp, $p or die "rename $tmp: $!\n";
}

sub rename_value {
  my $x = shift;
  if (ref $x eq 'HASH') { return { map { (($OLD{$_} ? $NEW : $_) => rename_value($x->{$_})) } keys %$x } }
  if (ref $x eq 'ARRAY') { return [ map { rename_value($_) } @$x ] }
  return (defined $x && !ref $x && $OLD{$x}) ? $NEW : $x;
}

# Exactly what mercury-init writes for a new agent shard, or an empty directory.
sub neutral {
  my $p = shift;
  return 0 if -l $p;
  if (-d $p) { opendir my $h, $p or return 0; return !grep { !/\A\.\.?\z/ } readdir $h }
  return 0 unless -f $p && -s $p < 512;
  my $t = slurp($p);
  return $t =~ /\A# Memory index \x{e2}\x{80}\x{94} \Q$NEW\E\nprotocol_version: 1\ngenerated_by: mercury-init\nupdated: [^\n]*\n\nNo facts yet\.\n\z/
      || $t =~ /\A# Handoff log \x{e2}\x{80}\x{94} \Q$NEW\E\nprotocol_version: 1\ngenerated_by: mercury-init\ncreated: [^\n]*\n\z/;
}

# The plan for one collaboration: [kind, path, target-or-content].
sub plan_for {
  my $d = shift;
  my @plan;
  my @moves = map { ("memory/INDEX.$_.md", "log/handoff.$_.md", "tasks/BOARD.$_.md", "notes/$_", "artifacts/$_", "state/inbox/$_") } @OLD;
  if (opendir my $rh, "$d/reviews") {
    for my $task (sort grep { !/\A\./ } readdir $rh) {
      opendir my $th, "$d/reviews/$task" or next;
      push @moves, map { "reviews/$task/$_" } sort grep { /\A(?:$OLDRE)\./ } readdir $th;
    }
  }
  my %target;
  for my $rel (@moves) {
    next unless -e "$d/$rel" || -l "$d/$rel";
    die "refusing: $d/$rel is a symbolic link\n" if -l "$d/$rel";
    (my $to = $rel) =~ s/(\A|\/|\.)(?:$OLDRE)(?=\.|\/|\z)/$1$NEW/g;
    # Two retired identities with state in one collaboration would merge into one shard; refuse instead.
    die "refusing: both $d/$target{$to} and $d/$rel would become $d/$to\n" if exists $target{$to};
    $target{$to} = $rel;
    if (-e "$d/$to" || -l "$d/$to") {
      # A newer Mercury may already have generated an untouched neutral shard or an empty directory.
      die "refusing: both $d/$rel and $d/$to exist\n" unless neutral("$d/$to");
      push @plan, [-d "$d/$to" ? 'rmdir' : 'drop', $to];
    }
    push @plan, ['move', $rel, $to];
  }
  my $json = JSON::PP->new->utf8->canonical->pretty;
  for my $rel ('state/team.json', 'state/workflow.json', 'state/registration.json') {
    next unless -f "$d/$rel" && !-l "$d/$rel";
    my $raw = slurp("$d/$rel");
    my $data = eval { decode_json($raw) } or die "refusing: $d/$rel is not valid JSON\n";
    my $out = $json->encode(rename_value($data));
    push @plan, ['rewrite', $rel, $out] if $json->encode($data) ne $out;
  }
  if (-f "$d/HANDOFF.md" && !-l "$d/HANDOFF.md") {
    my $raw = slurp("$d/HANDOFF.md");
    (my $out = $raw) =~ s/^((?:from|to|updated_by):[ \t]*)(?:$OLDRE)[ \t]*$/$1$NEW/mg;
    push @plan, ['rewrite', 'HANDOFF.md', $out] if $out ne $raw;
  }
  if (opendir my $lh, "$d/state/live") {
    push @plan, map { ['remove', "state/live/$_"] } sort grep { /(?:\A|[-.])(?:$OLDRE)(?:[-.]|\z)/ && -f "$d/state/live/$_" && !-l "$d/state/live/$_" } readdir $lh;
  }
  return @plan;
}

if ($action eq 'rollback') {
  opendir my $mh, "$root/.migrate" or die "no journals under $root/.migrate\n";
  my ($j) = reverse sort grep { /\Aagents-\d/ } readdir $mh;
  die "no agent-rename journal under $root/.migrate\n" unless $j;
  $j = "$root/.migrate/$j";
  my $state = -f "$j/state" ? slurp("$j/state") : '';
  if ($state =~ /rolled-back/) { say_ "ROLLBACK nothing journal=$j state=rolled-back"; exit 0 }
  my $rows = decode_json(slurp("$j/journal.json"));
  for my $row (reverse @$rows) {
    my ($kind, $d, $rel, $arg) = @$row;
    if ($kind eq 'move') { rename "$d/$arg", "$d/$rel" or die "restore $d/$rel: $!\n" if -e "$d/$arg" && !-e "$d/$rel" }
    elsif ($kind eq 'rewrite') { copy("$j/$arg", "$d/$rel") or die "restore $d/$rel: $!\n" }
    elsif ($kind eq 'remove' || $kind eq 'drop') { copy("$j/$arg", "$d/$rel") or die "restore $d/$rel: $!\n" if -f "$j/$arg" }
    elsif ($kind eq 'rmdir') { mkdir "$d/$rel" or die "restore $d/$rel: $!\n" unless -d "$d/$rel" }
  }
  spew("$j/state", "rolled-back\n");
  say_ "ROLLBACK PASS journal=$j restored=" . scalar(@$rows);
  exit 0;
}

my @all;
for my $d (@projects) { push @all, map { [$_->[0], $d, @$_[1 .. $#$_]] } plan_for($d) }
for my $p (@all) { say_ "PLAN $p->[0] $p->[1]/$p->[2]" . ($p->[0] eq 'move' ? " -> $p->[3]" : '') }
if (!@all) { say_ "NOTHING to migrate (no @OLD agent state)"; say_ uc($action eq 'dry-run' ? 'DRY_RUN' : 'CONFIRM') . " PASS writes=0"; exit 0 }
if ($action eq 'dry-run') { say_ "DRY_RUN PASS writes=0 planned=" . scalar(@all); exit 0 }

my $j = "$root/.migrate/agents-" . strftime('%Y%m%dT%H%M%SZ', gmtime) . "-$$";
make_path("$j/preimages", { mode => 0700 });
my (@journal, $n);
for my $p (@all) {
  my ($kind, $d, $rel, $arg) = @$p;
  if ($kind eq 'move' || $kind eq 'rmdir') { push @journal, [$kind, $d, $rel, $arg] }
  else {
    my $pre = 'preimages/' . (++$n);
    copy("$d/$rel", "$j/$pre") or die "preimage $d/$rel: $!\n";
    push @journal, [$kind, $d, $rel, $pre];
  }
}
spew("$j/journal.json", JSON::PP->new->utf8->canonical->encode(\@journal));
spew("$j/state", "prepared\n");
for my $p (@all) {
  my ($kind, $d, $rel, $arg) = @$p;
  if ($kind eq 'move') {
    my ($parent) = "$d/$arg" =~ m{\A(.*)/[^/]+\z};
    make_path($parent) unless -d $parent;
    rename "$d/$rel", "$d/$arg" or die "move $d/$rel: $!\n";
  }
  elsif ($kind eq 'rewrite') { spew("$d/$rel", $arg) }
  elsif ($kind eq 'rmdir') { rmdir "$d/$rel" or die "remove $d/$rel: $!\n" }
  else { unlink "$d/$rel" or die "remove $d/$rel: $!\n" }
}
spew("$j/state", "committed\n");
say_ "CONFIRM PASS journal=$j changed=" . scalar(@all);
