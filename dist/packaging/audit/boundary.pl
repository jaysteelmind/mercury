#!/usr/bin/env perl
# 2026-10-05 — protocol_version: 1
# Mercury audit store, phase 1c-ii-b r2: boundary snapshots. A snapshot records, for one project at one moment,
# each content stream's dev:ino:size:full-SHA256 (all bytes before size) and each
# whole file's SHA-256. Switch transitions, a coordinator's off marks and the collector's closure of an unended
# off interval take one, so the collector can exclude off bytes and conservatively resolve uncertain file versions
# while audit was off (Operator decision: those are never collected). Read-only: nothing is written, every
# component below the project is entered without following links, and the store itself is never read.
#   boundary.pl [--store STORE] [--inbox DIR] COLLAB      prints the snapshot as one canonical JSON line
# As a library: boundary_snapshot($collab, $store_or_undef, $inbox_or_undef, $created_tree_optional).
# A creation receipt may omit the constructed tree, never independent transcript roots or an external
# inbox. Those get a real snapshot even when the project folder itself was just created.
use strict;
use warnings;
use Cwd ();
use Digest::SHA ();
use Fcntl qw(O_RDONLY O_NOFOLLOW O_NONBLOCK SEEK_SET);
use JSON::PP ();
use File::Basename ();
require(File::Basename::dirname(__FILE__) . '/jaiharness.pl');

my $B_O_DIRECTORY = eval { Fcntl::O_DIRECTORY() } // 0;

sub boundary_streams_of { my ($rel) = @_; return $rel =~ m{\A(?:state/live/(?:dispatch|panes)\.log|state/plans/[^/]+\.events\.log|log/handoff\.[^/]+\.md)\z} }
sub boundary_files_of { my ($rel) = @_; return $rel eq 'HANDOFF.md' || $rel eq 'project.md' || $rel =~ m{\A(?:reviews|notes|state/presence|locks)/} }

sub boundary_tail {   # Versioned fingerprint of ALL bytes before size; old tail-only marks are not proof.
  my ($fh, $size) = @_; my $left = $size; my $sha = Digest::SHA->new(256);
  defined sysseek($fh, 0, SEEK_SET) or return undef;
  while ($left) { my $n = sysread($fh, my $p, $left > 1048576 ? 1048576 : $left); return undef unless defined $n && $n > 0; $sha->add($p); $left -= $n }
  return 'full-' . $sha->hexdigest;
}

# The Claude Code transcript folders of a project: ~/.claude/projects/<encoded path> (CLAUDE_CONFIG_DIR when set) for the
# project's collab and its repo_dir (from project.md), each path encoded as Claude Code does ("/" and "." become "-").
sub claude_project_paths {
  my ($collab) = @_; my %paths = ($collab => 1);
  local $/ = "\n";
  if (open(my $pm, '<', "$collab/project.md")) {
    while (<$pm>) {
      if (/^repo_dir:[ \t]*(\S.*?)[ \t]*$/) {
        my $repo = $1; my $home = $ENV{HOME} // '';
        $repo =~ s{\A\$HOME(?=/|\z)}{$home}; $repo =~ s{\A~(?=/|\z)}{$home};
        $paths{$repo} = 1 if $repo =~ m{\A/}; last;
      }
      last if /^\s*$/;
    }
  }
  return sort keys %paths;
}
sub claude_dirs {
  my ($collab) = @_; my %paths = map { $_ => 1 } claude_project_paths($collab);
  my $base = ($ENV{CLAUDE_CONFIG_DIR} // (($ENV{HOME} // '/nonexistent') . '/.claude')) . '/projects';
  my %d; for my $p (keys %paths) { (my $e = $p) =~ s{[/.]}{-}g; $d{$e} = "$base/$e" }
  return map { [$_, $d{$_}] } sort keys %d;
}
# Empty source folders must be distinguishable from folders not yet bound to this project.
# A provisional project's repository can be attached later; it gets its own first observation.
sub boundary_roots {
  my ($collab, $inbox) = @_; my $ib = $inbox // "$collab/state/inbox";
  return { (map { ("claude=$_->[0]/" => $_->[1]) } claude_dirs($collab)),
    'jaiharness=' => jaiharness_root_binding($collab),
    'inbox/' => Cwd::abs_path($ib) // $ib };
}
# Test membership through the opened directories, not the inbox spelling: an override can name a
# symlink to a different tree. Failure to prove membership keeps the real snapshot (fail closed).
sub boundary_inside_root {
  my ($dir, $root) = @_; my @r = stat $root; return 0 unless @r;
  my $at = $dir;
  for (1 .. 1024) {
    chdir $at or return 0;
    my @s = stat '.'; return 0 unless @s;
    return 1 if $s[0] == $r[0] && $s[1] == $r[1];
    sysopen(my $up, '..', O_RDONLY | $B_O_DIRECTORY) or return 0;
    my @p = stat $up; return 0 unless @p;
    return 0 if $p[0] == $s[0] && $p[1] == $s[1];
    $at = $up;
  }
  return 0;
}
sub boundary_snapshot {
  my ($collab, $store, $inbox, $created_tree) = @_;

  my %snap = (streams => {}, files => {}, roots => boundary_roots($collab, $inbox));
  sysopen(my $root, $collab, O_RDONLY | $B_O_DIRECTORY) or return \%snap;
  my @sst = defined $store ? stat($store) : ();
  my $walk; $walk = sub {   # (dirfh, rel) — no links, owned by this account, never into the store
    my ($dh, $rel) = @_;
    chdir $dh or return;
    my @here = stat '.'; return if @sst && $here[0] == $sst[0] && $here[1] == $sst[1];
    opendir(my $d, '.') or return; my @e = sort grep { !/\A\.\.?\z/ } readdir $d; closedir $d;
    for my $e (@e) {
      chdir $dh or return;
      my @l = lstat $e or next; next if -l _;
      my $r = $rel eq '' ? $e : "$rel/$e";
      if (-d _) { next unless $l[4] == $<; sysopen(my $sub, $e, O_RDONLY | O_NOFOLLOW | $B_O_DIRECTORY) or next; $walk->($sub, $r); next }
      next unless -f _;
      my $is_s = boundary_streams_of($r); my $is_f = boundary_files_of($r);
      next unless $is_s || $is_f;
      sysopen(my $f, $e, O_RDONLY | O_NOFOLLOW | O_NONBLOCK) or next; my @s = stat $f; next unless -f _;
      if ($is_s) { my $t = boundary_tail($f, $s[7]); $snap{streams}{$r} = "$s[0]:$s[1]:$s[7]:" . ($t // 'unreadable') }
      else { my $sha = Digest::SHA->new(256); $sha->addfile($f); $snap{files}{$r} = $sha->hexdigest }
    }
  };
  for my $top ($created_tree ? () : qw(HANDOFF.md project.md state log reviews notes locks)) {
    chdir $root or last;
    my @l = lstat $top or next; next if -l _;
    if (-d _) { sysopen(my $d, $top, O_RDONLY | O_NOFOLLOW | $B_O_DIRECTORY) or next; $walk->($d, $top) }
    elsif (-f _ && boundary_files_of($top)) { sysopen(my $f, $top, O_RDONLY | O_NOFOLLOW | O_NONBLOCK) or next; my $sha = Digest::SHA->new(256); $sha->addfile($f); $snap{files}{$top} = $sha->hexdigest }
  }
  my $ib = $inbox // "$collab/state/inbox";   # inbox records: "inbox/<agent>/<file>"
  if (sysopen(my $ih, $ib, O_RDONLY | $B_O_DIRECTORY)) {
    my $d;
    if ((!$created_tree || !boundary_inside_root($ih, $root)) && chdir($ih) && opendir($d, '.')) {
      for my $a (sort grep { !/\A\./ } readdir $d) {
        chdir $ih; my @l = lstat $a; next if !@l || -l _ || !-d _;
        sysopen(my $ad, $a, O_RDONLY | O_NOFOLLOW | $B_O_DIRECTORY) or next; chdir $ad or next;
        opendir(my $fd, '.') or next;
        for my $f (sort grep { /\.md\z/ && !/\A\./ } readdir $fd) {
          my @x = lstat $f; next if !@x || -l _ || !-f _;
          sysopen(my $fh, $f, O_RDONLY | O_NOFOLLOW | O_NONBLOCK) or next; my $sha = Digest::SHA->new(256); $sha->addfile($fh); $snap{files}{"inbox/$a/$f"} = $sha->hexdigest;
        }
      }
    }
  }
  for my $cd (claude_dirs($collab)) {   # transcripts: streams "claude=<dir>/<file>" (read-only; only this project's folders)
    my ($name, $path) = @$cd;
    sysopen(my $dh, $path, O_RDONLY | $B_O_DIRECTORY) or next; chdir $dh or next;
    opendir(my $d, '.') or next;
    for my $f (sort grep { /\A[^.][^\/]*\.jsonl\z/ } readdir $d) {
      my @l = lstat $f; next if !@l || -l _ || !-f _;
      sysopen(my $fh, $f, O_RDONLY | O_NOFOLLOW | O_NONBLOCK) or next; my @s = stat $fh;
      my $t = boundary_tail($fh, $s[7]); $snap{streams}{"claude=$name/$f"} = "$s[0]:$s[1]:$s[7]:" . ($t // 'unreadable');
    }
  }
  jaiharness_rollouts($collab, $store, sub {
    my ($s, $fh, $st) = @_;
    # Candidate metadata prevents later header completion/rebinding from admitting unknown-age bytes.
    # Only an admitted project's body is hashed. Other bodies are never read for a boundary.
    my $digest = $s->{binding}{status} eq 'match' ? boundary_tail($fh, $st->[7]) : undef;
    $snap{streams}{"jaiharness=$s->{home}/sessions/$s->{rel}"} = "$st->[0]:$st->[1]:$st->[7]:" . ($digest // 'unreadable');
  });
  chdir '/';
  return \%snap;
}

unless (caller) {
  my ($store, $inbox);
  while (@ARGV && $ARGV[0] =~ /\A--(store|inbox)\z/) { my $o = shift; my $v = shift; if ($o eq '--store') { $store = $v } else { $inbox = $v } }
  @ARGV == 1 or do { print STDERR "usage: boundary.pl [--store STORE] [--inbox DIR] COLLAB\n"; exit 2 };
  print JSON::PP->new->canonical->encode(boundary_snapshot($ARGV[0], $store, $inbox)), "\n";
}
1;
