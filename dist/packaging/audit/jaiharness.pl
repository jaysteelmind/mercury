# 2026-11-04 — protocol_version: 1
# Shared, read-only Jaiharness source selection for collection and audit-off boundaries.
#
# The jaiharness CLI stores one append-only logical JSONL log per session as a concatenation of
# independent Zstandard frames: <root>/sessions/<project>/<session>/session.jsonl.zstd (or
# session.jsonl when compression is disabled). Frames are appended and never rewritten, so a
# frame-aligned compressed byte range is a stable append-stream range and the compressed bytes are
# the verbatim raw source. See @jai-ai/jai-session-persistence-jsonl (installed tree) for the format.
use strict;
use warnings;
use Cwd ();
use Digest::SHA ();
use Fcntl qw(O_RDONLY O_NOFOLLOW O_NONBLOCK SEEK_SET);
use JSON::PP ();
my $CX_DIRECTORY = eval { Fcntl::O_DIRECTORY() } // 0;
my $ZSTD_MAGIC = "\x28\xb5\x2f\xfd";

# Every root that may hold this project's sessions, in precedence order, deduplicated by real path.
# Derivation is deterministic from COLLAB and the environment, so a boundary snapshot taken from a
# plain shell and a collector pass taken from the coordinator agree without a registry round-trip.
sub jaiharness_homes {
  my ($collab) = @_;
  my @cand;
  push @cand, $ENV{JAI_HOME} if defined $ENV{JAI_HOME} && $ENV{JAI_HOME} =~ m{\A/};
  push @cand, "$collab/state/jaiharness-home" if defined $collab && length $collab;
  push @cand, $ENV{JAIHARNESS_HOME} if defined $ENV{JAIHARNESS_HOME} && $ENV{JAIHARNESS_HOME} =~ m{\A/};
  push @cand, (($ENV{HOME} // '/nonexistent') . '/.jai');
  my (%seen, @out);
  for my $p (@cand) {
    next if $p =~ /[\x00-\x1f\x7f]/;
    my $a = Cwd::abs_path($p);
    next unless defined $a && $a =~ m{\A/};
    # Only a root that exists can hold sessions. Keeping absent candidates out of the list also keeps
    # the root binding stable across shells whose HOME differs (a boundary snapshot and a collector
    # pass must agree, or every off interval would look like a newly bound root).
    next unless -d $a;
    next if $seen{$a}++;
    push @out, $a;
  }
  return @out;
}
sub jaiharness_home {   # the primary root (registry and single-root callers)
  my ($collab) = @_;
  my @h = jaiharness_homes($collab);
  return @h ? $h[0] : '/nonexistent/invalid-jaiharness-home';
}
sub jaiharness_root_binding {
  my ($collab) = @_;
  return JSON::PP->new->canonical->encode({ roots => [jaiharness_homes($collab)], paths => [claude_project_paths($collab)] });
}

# Complete Zstandard frames in $bytes, as [start, end) pairs. Stops at the first incomplete frame:
# a torn tail is never guessed at. Skippable frames are stepped over.
sub zstd_frames {
  # Frame boundaries of a concatenation of independent Zstandard frames (RFC 8878). Returns
  # (\@frames, $error): each frame is [start, end) in the given bytes, and only a complete frame is
  # reported. $error names the first structural problem found, so a caller can report it instead of
  # waiting for a frame that will never arrive.
  my ($b) = @_;
  my @f; my $p = 0; my $n = length $b;
  while ($p + 4 <= $n) {
    my $magic = substr($b, $p, 4);
    # Skippable frames: magic 0x184D2A50..0x184D2A5F (little endian), then a 4-byte payload size.
    if (substr($magic, 1, 3) eq "\x2a\x4d\x18" && ord(substr($magic, 0, 1)) >= 0x50 && ord(substr($magic, 0, 1)) <= 0x5f) {
      last if $p + 8 > $n;
      my $sz = unpack('V', substr($b, $p + 4, 4));
      last if $p + 8 + $sz > $n;
      $p += 8 + $sz; next;
    }
    return (\@f, 'bad-magic') unless $magic eq $ZSTD_MAGIC;
    my $q = $p + 4;
    last if $q >= $n;
    my $fhd = ord(substr($b, $q, 1)); $q++;
    my $fcs_flag = ($fhd >> 6) & 3;
    my $single = ($fhd >> 5) & 1;
    my $checksum = ($fhd >> 2) & 1;
    my $did_flag = $fhd & 3;
    # Bit 3 is reserved and must be 0. Bit 4 is "unused": RFC 8878 says a decoder shall not interpret it,
    # so it is ignored here rather than refused, and a future writer that sets it still decodes.
    return (\@f, 'reserved-descriptor') if $fhd & 0x08;
    $q++ unless $single;                                  # window descriptor
    $q += (0, 1, 2, 4)[$did_flag];                        # dictionary id
    # Frame_Content_Size is one byte only for a single-segment frame with flag 0; otherwise 0, 2, 4 or 8.
    $q += $fcs_flag == 0 ? ($single ? 1 : 0) : (0, 2, 4, 8)[$fcs_flag];
    last if $q > $n;
    my $complete = 0;
    while (1) {
      last if $q + 3 > $n;                                # torn inside a block header: not a frame yet
      my $v = unpack('V', substr($b, $q, 3) . "\x00"); $q += 3;
      my $last = $v & 1; my $btype = ($v >> 1) & 3; my $bsize = $v >> 3;
      return (\@f, 'reserved-block') if $btype == 3;
      $q += ($btype == 1) ? 1 : $bsize;
      last if $q > $n;
      if ($last) { $complete = 1; last }
    }
    last unless $complete;
    $q += 4 if $checksum;
    last if $q > $n;
    push @f, [$p, $q]; $p = $q;
  }
  return (\@f, undef);
}

# Decompress a frame-aligned chunk. Returns ($text, undef) or (undef, reason). The zstd CLI verifies
# each frame's content checksum, so a corrupt frame refuses instead of yielding wrong bytes.
sub jaiharness_decode {
  my ($bytes, $cap, $truncate_ok) = @_;
  return ($bytes, undef) unless length $bytes && substr($bytes, 0, 4) eq $ZSTD_MAGIC;
  # The compressed bytes reach the decoder over a pipe, so session content never touches a temporary
  # file. A separate writer process feeds stdin while this one reads stdout: neither pipe can fill and
  # block the other, whatever the ratio between the compressed and decoded sizes.
  pipe(my $in_r, my $in_w) or return (undef, 'no-pipe');
  my $wpid = fork();
  if (!defined $wpid) { close $in_r; close $in_w; return (undef, 'no-fork') }
  if (!$wpid) {
    close $in_r;
    my $off = 0;
    while ($off < length $bytes) {
      my $n = syswrite($in_w, $bytes, length($bytes) - $off, $off);
      last unless defined $n && $n > 0;
      $off += $n;
    }
    close $in_w; exit 0;
  }
  close $in_w;
  my $pid = open(my $kid, '-|');
  if (!defined $pid) { close $in_r; waitpid($wpid, 0); return (undef, 'no-zstd') }
  if (!$pid) { open STDIN, '<&', $in_r or exit 127; open STDERR, '>', '/dev/null'; exec 'zstd', '-dc'; exit 127 }
  close $in_r;
  binmode $kid;
  my $out = ''; my $over = 0;
  while (1) {
    my $n = sysread($kid, my $buf, 65536);
    last unless defined $n && $n > 0;
    $out .= $buf;
    if (length($out) > $cap) { $over = 1; last }
  }
  close $kid;   # an early close sends SIGPIPE to the decoder; its status is meaningless then
  my $status = $?;
  waitpid($wpid, 0);   # the writer ends when the decoder stops reading, so this cannot outlast it
  if ($over) {
    return (substr($out, 0, $cap), 'truncated') if $truncate_ok;
    return (undef, 'oversize');
  }
  return (undef, 'no-zstd') if $status == 127 << 8;
  return (undef, 'corrupt') if $status != 0;
  return ($out, undef);
}

sub jaiharness_admission {
  my ($fh, $collab) = @_;
  my ($project) = $collab =~ m{([^/]+)\z};
  defined sysseek($fh, 0, SEEK_SET) or return { status => 'pending' };
  my $head = ''; my $limit = 65536;
  while (length($head) < $limit) {
    my $n = sysread($fh, my $p, $limit - length($head));
    return { status => 'pending' } unless defined $n;
    last unless $n; $head .= $p;
  }
  my $text;
  if (substr($head, 0, 4) eq $ZSTD_MAGIC) {
    my ($f, $err) = zstd_frames($head);
    return { status => 'pending' } unless @$f;
    # The bound is on the decoded opening context, not on compressed bytes: a frame's ratio varies.
    my $why;
    ($text, $why) = jaiharness_decode(substr($head, 0, $f->[-1][1]), $limit, 1);
    # A missing decoder is not an incomplete header: say which one it is, so the health record is true.
    return { status => 'unsafe', why => 'the zstd CLI is not available, so the compressed session log cannot be decoded' } if !defined $text && ($why // '') eq 'no-zstd';
    return { status => 'pending' } unless defined $text;
  } else {
    $text = $head;
  }
  my ($meta, @identities, $closed);
  # Do not guess from a cwd while startup context may still be incomplete or beyond the cap.
  for my $line ($text =~ /([^\n]*\n)/g) {
    my $r = eval { JSON::PP->new->utf8->decode($line) };
    return { status => 'pending' } unless ref $r eq 'HASH';
    my $t = $r->{type} // '';
    my $d = $r->{data};
    if (!$meta) {
      # Current form: the immutable header is the one record whose fields are not wrapped in "data".
      # Legacy form: a session_meta record with the same id/cwd fields.
      my $h;
      if ($t eq 'session') { $h = ref $d eq 'HASH' ? $d : $r }
      elsif ($t eq 'session_meta' && ref $r->{payload} eq 'HASH') { $h = $r->{payload} }
      else { return { status => 'other' } }
      return { status => 'pending' } unless defined $h->{id} && !ref $h->{id} && $h->{id} =~ /\A[A-Za-z0-9_-]{1,128}\z/;
      $meta = $h; next;
    }
    if ($t eq 'user/message') { $closed = 1; last }
    # Legacy form: response_item messages carry the developer context and the closing user turn.
    if ($t eq 'response_item' && ref $r->{payload} eq 'HASH' && ($r->{payload}{type} // '') eq 'message') {
      my $p = $r->{payload};
      my $role = $p->{role} // '';
      if ($role eq 'user') { $closed = 1; last }
      next unless $role eq 'developer' || $role eq 'system';
      for my $b (@{ ref $p->{content} eq 'ARRAY' ? $p->{content} : [] }) {
        next unless ref $b eq 'HASH' && defined $b->{text} && !ref $b->{text};
        for my $l (split /\n/, $b->{text}) {
          utf8::encode($l);
          next unless $l =~ /MERCURY identity:/;
          return { status => 'other' } unless $l =~ /\A[ \t]*MERCURY identity: project_id=\Q$project\E mode=\S+ collab=\Q$collab\E app=.*? launch_id=([A-Za-z0-9_-]+) record=/;
          push @identities, $1;
        }
      }
      next;
    }
    # Only the injected developer context binds exactly. A user message may quote an identity, so it
    # is never evidence of which project this session belongs to.
    next unless $t eq 'agent/inbox/spliced' && ref $d eq 'HASH' && ref $d->{inserted} eq 'ARRAY';
    for my $it (@{ $d->{inserted} }) {
      next unless ref $it eq 'HASH' && ref $it->{content} eq 'ARRAY';
      my $src = $it->{source};
      next unless ref $src eq 'HASH' && ($src->{kind} // '') eq 'user';
      for my $b (@{ $it->{content} }) {
        next unless ref $b eq 'HASH' && defined $b->{text} && !ref $b->{text};
        for my $l (split /\n/, $b->{text}) {
          # Native JSON is decoded text; project paths are filesystem bytes, also in switch snapshots.
          utf8::encode($l);
          next unless $l =~ /MERCURY identity:/;
          return { status => 'other' } unless $l =~ /\A[ \t]*MERCURY identity: project_id=\Q$project\E mode=\S+ collab=\Q$collab\E app=.*? launch_id=([A-Za-z0-9_-]+) record=/;
          push @identities, $1;
        }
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
    ($launch) = keys %launches; $binding = 'exact'; $why = 'Mercury identity in the injected developer context';
  } else {
    return { status => 'other' } unless defined $meta->{cwd} && !ref $meta->{cwd};
    my $cwd = $meta->{cwd}; utf8::encode($cwd);
    return { status => 'other' } unless $paths{$cwd};
    $binding = 'heuristic'; $why = 'session working directory matches the project';
  }
  # The binding evidence itself, so a rewrite between enumeration and use is noticed.
  my $cwd_b = $meta->{cwd} // ''; utf8::encode($cwd_b);   # decoded text → the filesystem bytes it names
  my $fp = Digest::SHA::sha256_hex(join("\x00", $meta->{id}, $cwd_b, @identities));
  return { status => 'match', binding => $binding, evidence => $why, launch => $launch, session => $meta->{id}, fingerprint => $fp };
}

sub jaiharness_rollouts {
  # Returns the directory handles it opened: a visited source is opened through its root, so the caller
  # must keep them alive for as long as it uses the visited entries.
  my ($collab, $store, $visit) = @_;
  my @keep;
  # Every root is an explicitly selected tree; all components below it are pinned without following links.
  for my $home_path (jaiharness_homes($collab)) {
    sysopen(my $home, $home_path, O_RDONLY | $CX_DIRECTORY) or next;
    my @h = stat $home; next unless -d _ && $h[4] == $<;
    my @ss = defined $store ? stat($store) : ();
    my $walk; $walk = sub {
      my ($dh, $level, $rel, $root) = @_;
      chdir $dh or return; my @ds = stat '.';
      return if @ss && $ds[0] == $ss[0] && $ds[1] == $ss[1];
      opendir(my $d, '.') or return;
      my @names = sort grep { !/\A\./ && !/[\x00-\x1f\x7f]/ } readdir $d;
      closedir $d;
      for my $name (@names) {
        chdir $dh or return;
        next if $level == 0 && $name ne 'sessions';
        my @l = lstat $name; next if !@l || -l _ || $l[4] != $<;
        my $path = length($rel) ? "$rel/$name" : $name;
        if (-d _) {
          next if $level >= 5;
          sysopen(my $sub, $name, O_RDONLY | O_NOFOLLOW | $CX_DIRECTORY) or next;
          my @s = stat $sub; next unless -d _ && $s[4] == $<;
          push @keep, $sub;
          $walk->($sub, $level + 1, $level == 0 ? '' : $path, $level == 0 ? $sub : $root);
        } elsif (-f _ && ($name =~ /\Arollout-[^\/]+\.jsonl\z/ || $name =~ /\Asession\.jsonl(?:\.zstd)?\z/)) {
          sysopen(my $fh, $name, O_RDONLY | O_NOFOLLOW | O_NONBLOCK) or next;
          my @s = stat $fh; next unless -f _ && $s[4] == $<;
          my $binding = jaiharness_admission($fh, $collab);
          $visit->({ root => $root, rel => $path, home => $home_path, binding => $binding }, $fh, \@s);
        }
      }
    };
    $walk->($home, 0, '', undef);
    push @keep, $home;
  }
  return @keep;
}
1;
