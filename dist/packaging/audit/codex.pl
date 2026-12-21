# 2026-10-06 — protocol_version: 1
# Shared, read-only Codex source selection for collection and audit-off boundaries.
use strict;
use warnings;
use Cwd ();
use Digest::SHA ();
use Fcntl qw(O_RDONLY O_NOFOLLOW O_NONBLOCK SEEK_SET);
use JSON::PP ();
my $CX_DIRECTORY = eval { Fcntl::O_DIRECTORY() } // 0;

sub codex_home {
  my $p = $ENV{CODEX_HOME} // (($ENV{HOME} // '/nonexistent') . '/.codex');
  return '/nonexistent/invalid-codex-home' unless $p =~ m{\A/} && $p !~ /[\x00-\x1f\x7f]/;
  return Cwd::abs_path($p) // $p;
}
sub codex_root_binding {
  my ($collab) = @_;
  return JSON::PP->new->canonical->encode({ root => codex_home() . '/sessions', paths => [claude_project_paths($collab)] });
}
sub codex_admission {
  my ($fh, $collab) = @_;
  my ($project) = $collab =~ m{([^/]+)\z};
  defined sysseek($fh, 0, SEEK_SET) or return { status => 'pending' };
  my $head = ''; my $limit = 65536;
  while (length($head) < $limit) {
    my $n = sysread($fh, my $p, $limit - length($head));
    return { status => 'pending' } unless defined $n;
    last unless $n; $head .= $p;
  }
  my ($meta, @identities, %owners, $closed); my $end = 0;
  # Do not guess from a cwd while startup context may still be incomplete or beyond the cap.
  for my $line ($head =~ /([^\n]*\n)/g) {
    $end += length $line;
    my $r = eval { JSON::PP->new->utf8->decode($line) };
    return { status => 'pending' } unless ref $r eq 'HASH';
    my $p = $r->{payload};
    if (!$meta) {
      return { status => 'other' } unless ($r->{type} // '') eq 'session_meta' && ref $p eq 'HASH';
      return { status => 'pending' } unless defined $p->{id} && !ref $p->{id} && $p->{id} =~ /\A[A-Za-z0-9_-]{1,128}\z/;
      $meta = $p; next;
    }
    next unless ($r->{type} // '') eq 'response_item' && ref $p eq 'HASH' && ($p->{type} // '') eq 'message';
    if (($p->{role} // '') eq 'user') { $closed = 1; last }
    next unless ($p->{role} // '') eq 'developer' && ref $p->{content} eq 'ARRAY';
    for my $b (@{ $p->{content} }) {
      next unless ref $b eq 'HASH' && defined $b->{text} && !ref $b->{text};
      for my $l (split /\n/, $b->{text}) {
        # Native JSON is decoded text; project paths are filesystem bytes, also in switch snapshots.
        utf8::encode($l);
        # agentchange S2d-2b: source-owner evidence is a DEDICATED line, never text inside the identity line:
        # exactly `MERCURY binding: participant=<id> incarnation=<n>`. Any other line starting with the marker is
        # malformed evidence and the source is refused; several binding lines must agree.
        if ($l =~ /\A[ \t]*MERCURY binding:/) {
          $l =~ /\A[ \t]*MERCURY binding: participant=([a-z][a-z0-9-]{0,39}) incarnation=([1-9][0-9]{0,15})\z/ or return { status => 'other' };
          $owners{"$1 $2"} = 1; next;   # the full (participant, incarnation) pair must agree across lines
        }
        next unless $l =~ /MERCURY identity:/;
        return { status => 'other' } unless $l =~ /\A[ \t]*MERCURY identity: project_id=\Q$project\E mode=\S+ collab=\Q$collab\E app=.*? launch_id=([A-Za-z0-9_-]+) record=/;
        push @identities, $1;
      }
    }
  }
  return { status => 'pending' } unless $closed;
  my %paths = map { $_ => 1 } claude_project_paths($collab);
  my ($binding, $launch, $why);
  if (@identities) {
    my %launches;
    $launches{$_} = 1 for @identities;
    return { status => 'other' } unless keys(%launches) == 1;
    ($launch) = keys %launches; $binding = 'exact'; $why = 'Mercury identity in the opening developer context';
  } else {
    return { status => 'other' } unless defined $meta->{cwd} && !ref $meta->{cwd};
    my $cwd = $meta->{cwd}; utf8::encode($cwd);
    return { status => 'other' } unless $paths{$cwd};
    $binding = 'heuristic'; $why = 'session_meta working directory matches the project';
  }
  # One consistent (participant, incarnation) binding, or none (legacy sources without a binding line).
  return { status => 'other' } if keys(%owners) > 1;
  my ($participant, $incarnation) = split / /, ((keys %owners)[0] // '');
  return { status => 'match', binding => $binding, evidence => $why, launch => $launch, session => $meta->{id},
    (defined $participant ? (participant => $participant, incarnation => 0 + $incarnation) : ()),
    fingerprint => Digest::SHA::sha256_hex(substr($head, 0, $end)) };
}
sub codex_rollouts {
  my ($collab, $store, $visit) = @_;
  # CODEX_HOME is an explicitly selected root; all components below it are pinned without following links.
  sysopen(my $home, codex_home(), O_RDONLY | $CX_DIRECTORY) or return;
  my @h = stat $home; return unless -d _ && $h[4] == $<;
  my @ss = defined $store ? stat($store) : ();
  my $walk; $walk = sub {
    my ($dh, $level, $rel, $root) = @_;
    chdir $dh or return; my @ds = stat '.';
    return if @ss && $ds[0] == $ss[0] && $ds[1] == $ss[1];
    opendir(my $d, '.') or return;
    my @names = sort grep { $level == 0 ? $_ eq 'sessions' : $level == 1 ? /\A\d{4}\z/ : $level < 4 ? /\A\d\d\z/ : /\Arollout-[^\/\x00-\x1f\x7f]+\.jsonl\z/ } readdir $d;
    closedir $d;
    for my $name (@names) {
      chdir $dh or return;
      my @l = lstat $name; next if !@l || -l _ || $l[4] != $<;
      my $path = length($rel) ? "$rel/$name" : $name;
      if ($level < 4) {
        next unless -d _;
        sysopen(my $sub, $name, O_RDONLY | O_NOFOLLOW | $CX_DIRECTORY) or next;
        my @s = stat $sub; next unless -d _ && $s[4] == $<;
        $walk->($sub, $level + 1, $level == 0 ? '' : $path, $level == 0 ? $sub : $root);
      } else {
        next unless -f _;
        sysopen(my $fh, $name, O_RDONLY | O_NOFOLLOW | O_NONBLOCK) or next;
        my @s = stat $fh; next unless -f _ && $s[4] == $<;
        my $binding = codex_admission($fh, $collab);
        $visit->({ root => $root, rel => $path, binding => $binding }, $fh, \@s);
      }
    }
  };
  $walk->($home, 0, '', undef);
}
1;
