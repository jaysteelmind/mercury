#!/usr/bin/env perl
# 2026-10-02 — protocol_version: 1
# Mercury audit store, phase 1b: the single writer (packaging/audit/SCHEMA.md; specification with revisions
# r1–r4 in the audit-store task notes). One commit authority per store (flock on a lock reached through
# the pinned root). Each capture commits raw evidence → blobs → event lines → a completion record (commit log)
# → the store-wide id and source indexes (+ progress marker) → the cursor cache; only the completion
# record makes a capture committed. Every mutating entry point runs the same validated recovery first. All
# I/O happens relative to the store root held open for the whole operation (no-follow, checked through
# opened handles; the working directory serves as openat); every opened file is checked (regular, owner,
# 0600, one link); every durability barrier is checked; completion records are validated against the events
# they commit, and a source's progress is its latest validated completion record, however old.
#   store.pl init STORE · commit STORE FILE|- · seal STORE · verify STORE · status STORE · progress STORE (identities on stdin)
# Test hooks (tests only): MERCURY_AUDIT_NOW fixes the clock; MERCURY_AUDIT_FAULT=after-raw|mid-line|
# after-events|after-commit|mid-index|after-seal-gz|after-seal-inventory exits at that step.
use strict;
use warnings;
use Cwd ();
use Digest::SHA qw(sha256_hex);
use Fcntl qw(:flock O_RDONLY O_WRONLY O_RDWR O_CREAT O_EXCL O_APPEND O_NOFOLLOW);
use File::Spec ();
use File::Temp ();
use FindBin;
use Storable ();
use IO::Compress::Gzip qw(gzip $GzipError);
use IO::Handle;
use IO::Uncompress::Gunzip qw(gunzip $GunzipError);
use JSON::PP ();
use MIME::Base64 qw(decode_base64);
use POSIX qw(strftime);
use Sys::Hostname qw(hostname);
use Time::HiRes ();
require "$FindBin::RealBin/audit.pl";

umask 077;
my $O_DIRECTORY = eval { Fcntl::O_DIRECTORY() } // 0;
my $FAULT = $ENV{MERCURY_AUDIT_FAULT} // '';
my $jout = JSON::PP->new->utf8->canonical;
sub die_msg { print STDERR "audit store: $_[0]\n"; exit($_[1] // 1) }
sub unsafe { die_msg("unsafe: $_[0] (the store is left as it is; fix its permissions or location)", 3) }
sub damaged { die_msg("damaged: $_[0] (nothing was changed; run verify)", 6) }
sub dec { my ($text, $what) = @_; my ($ok, $v, $why) = decode_exact($text); $ok or damaged("$what: $why"); return $v }
sub key8 { my ($s) = @_; return sha256_hex(enc($s)) }   # identities are hashed as UTF-8 bytes

# ---- time ----
sub now_epoch {
  if (my $t = $ENV{MERCURY_AUDIT_NOW}) {
    my ($Y, $M, $D, $h, $m, $s, $ms) = $t =~ /\A(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)\.(\d{3})Z\z/ or die_msg('bad MERCURY_AUDIT_NOW');
    require Time::Local; return Time::Local::timegm($s, $m, $h, $D, $M - 1, $Y) + $ms / 1000;
  }
  return Time::HiRes::time();
}
sub stamp { my ($t) = @_; return strftime('%Y-%m-%dT%H:%M:%S', gmtime(int $t)) . sprintf('.%03dZ', int(($t - int $t) * 1000)) }
sub day_of { strftime('%Y-%m-%d', gmtime(int $_[0])) }

# ---- segment keys: YYYY-MM-DD or YYYY-MM-DD~N ----
sub key_day { (split /~/, $_[0])[0] }
sub key_seg { my @p = split /~/, $_[0]; return $p[1] // 1 }
sub key_cmp { key_day($_[0]) cmp key_day($_[1]) || key_seg($_[0]) <=> key_seg($_[1]) }
sub key_dirs { my ($y, $m) = split /-/, key_day($_[0]); return ($y, $m) }

# ---- pinned, checked I/O: the root is held open for the whole operation ----
my ($STORE, $ROOTH);
sub check_handle {
  my ($h, $what, $want_dir) = @_;
  my @s = stat($h) or unsafe("$what cannot be inspected");
  if ($want_dir) { -d _ or unsafe("$what is not a directory"); ($s[2] & 07777) == 0700 or unsafe(sprintf('%s has mode %04o, not 0700', $what, $s[2] & 07777)) }
  else {
    -f _ or unsafe("$what is not a regular file");
    ($s[2] & 07777) == 0600 or unsafe(sprintf('%s has mode %04o, not 0600', $what, $s[2] & 07777));
    $s[3] == 1 or unsafe("$what has more than one link (a hard-link alias)");
  }
  $s[4] == $< or unsafe("$what is not owned by this account");
  return @s;
}
sub open_dir_nofollow {
  my ($name, $what, $create) = @_;
  my $h;
  unless (sysopen $h, $name, O_RDONLY | O_NOFOLLOW | $O_DIRECTORY) {
    if ($!{ENOENT} && $create) { mkdir $name, 0700 or die_msg("cannot create $what: $!"); sync_dir_here(); sysopen $h, $name, O_RDONLY | O_NOFOLLOW | $O_DIRECTORY or die_msg("cannot open $what: $!") }
    elsif ($!{ENOENT}) { return undef }
    else { unsafe("$what is a symbolic link or not a directory") }
  }
  check_handle($h, $what, 1);
  return $h;
}
sub hold_root {
  my ($root) = @_;
  my @s = lstat $root or die_msg("no audit store at $root"); -l _ and unsafe("$root is a symbolic link");
  $STORE = Cwd::abs_path($root);
  $ROOTH = open_dir_nofollow($STORE, "the store $STORE", 0) or die_msg("no audit store at $root");
}
sub pin {   # pin(create?, components...) relative to the held root → 1, or undef if a component is missing
  my ($create, @comp) = @_;
  chdir $ROOTH or die_msg("cannot enter the store: $!");
  my $path = '';
  for my $c (@comp) {
    $path .= "/$c";
    my $h = open_dir_nofollow($c, "store folder $path", $create) or return undef;
    chdir $h or die_msg("cannot enter $path: $!");
  }
  return 1;
}
sub sync_fh { my ($h, $what) = @_; $h->sync or die_msg("cannot make $what durable: $!", 7) }
sub sync_dir_here { sysopen my $d, '.', O_RDONLY | $O_DIRECTORY or die_msg("cannot open a folder to make it durable: $!", 7); sync_fh($d, 'a folder entry'); close $d }
sub read_leaf {
  my ($name) = @_;
  sysopen my $f, $name, O_RDONLY | O_NOFOLLOW or do { return undef if $!{ENOENT}; unsafe("$name is a symbolic link or unreadable") };
  check_handle($f, $name, 0);
  local $/; binmode $f; my $d = <$f>; close $f; return $d // '';
}
sub size_leaf { my ($name) = @_; sysopen my $f, $name, O_RDONLY | O_NOFOLLOW or do { return undef if $!{ENOENT}; unsafe("$name is a symbolic link or unreadable") }; my @s = check_handle($f, $name, 0); close $f; return $s[7] }
sub append_leaf {
  my ($name, $data, $what) = @_;
  my $new = !defined size_leaf($name);
  sysopen my $f, $name, O_WRONLY | O_APPEND | O_CREAT | O_NOFOLLOW, 0600 or unsafe("cannot append to $what: $!");
  check_handle($f, $what, 0); binmode $f;
  print {$f} $data or die_msg("append to $what failed: $!", 7); sync_fh($f, $what); close $f or die_msg("append to $what failed: $!", 7);
  sync_dir_here() if $new;
}
sub write_atomic_leaf {
  my ($name, $data, $what) = @_;
  my $tmp = ".tmp.$$." . int(rand(1e9));
  sysopen my $f, $tmp, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600 or die_msg("cannot write $what: $!", 7);
  binmode $f; print {$f} $data or die_msg("write of $what failed: $!", 7); sync_fh($f, $what); close $f or die_msg("write of $what failed: $!", 7);
  rename $tmp, $name or die_msg("cannot place $what: $!", 7); sync_dir_here();
}
sub truncate_leaf {
  my ($name, $len, $what) = @_;
  sysopen my $f, $name, O_RDWR | O_NOFOLLOW or unsafe("cannot open $what: $!");
  check_handle($f, $what, 0); truncate $f, $len or die_msg("cannot truncate $what: $!", 7); sync_fh($f, $what); close $f;
}
sub unlink_leaf { my ($name) = @_; unlink $name or die_msg("cannot remove $name: $!", 7); sync_dir_here() }
sub at { my ($create, $comp, $code) = @_; pin($create, @$comp) or return undef; return $code->() }

# ---- objects (content-addressed, gzip'd) ----
sub store_object {
  my ($kind, $bytes) = @_;
  my $hex = sha256_hex($bytes);
  at(1, [$kind, 'sha256', substr($hex, 0, 2)], sub {
    return if defined size_leaf("$hex.gz");
    my $gz; gzip(\$bytes => \$gz) or die_msg("gzip failed: $GzipError"); write_atomic_leaf("$hex.gz", $gz, "$kind object");
  });
  return $hex;
}
my @OBJ_LAST;   # the last object read: every event of one capture names the same raw evidence
sub object_bytes {
  my ($kind, $hex) = @_; return undef unless defined $hex && $hex =~ /\A[0-9a-f]{64}\z/;
  return $OBJ_LAST[2] if @OBJ_LAST && $OBJ_LAST[0] eq $kind && $OBJ_LAST[1] eq $hex;
  my $gz = at(0, [$kind, 'sha256', substr($hex, 0, 2)], sub { read_leaf("$hex.gz") }); defined $gz or return undef;
  my $out; gunzip(\$gz => \$out) or return undef; @OBJ_LAST = ($kind, $hex, $out); return $out;
}
sub keep_aside {
  my ($name, $bytes) = @_;
  at(1, ['recovered'], sub { my $n = $name; $n .= '.' . int(rand(1e9)) while defined size_leaf($n); write_atomic_leaf($n, $bytes, "recovered $name") });
}

# ---- inventory, day files, commit logs, cursors, id index, progress ----
sub inventory { my $d = at(0, [], sub { read_leaf('inventory.json') }); defined $d or die_msg("not an audit store: $STORE"); return dec($d, 'inventory') }
sub save_inventory { my ($inv) = @_; at(0, [], sub { write_atomic_leaf('inventory.json', $jout->encode($inv), 'the inventory') }) }
sub progress { my $d = at(0, [], sub { read_leaf('progress.json') }); return defined $d ? dec($d, 'progress') : { indexed => 0 } }
sub save_progress { my ($p) = @_; at(0, [], sub { write_atomic_leaf('progress.json', $jout->encode($p), 'the progress marker') }) }
sub day_name { "$_[0].ndjson" . ($_[1] ? '.gz' : '') }
sub read_day_plain { my ($k) = @_; my ($y, $m) = key_dirs($k); return at(0, ['events', $y, $m], sub { read_leaf(day_name($k, 0)) }) }
sub read_day_gz { my ($k) = @_; my ($y, $m) = key_dirs($k); return at(0, ['events', $y, $m], sub { read_leaf(day_name($k, 1)) }) }
sub read_day_any {   # the segment's history, sealed or open
  my ($inv, $k) = @_;
  if (($inv->{days}{$k}{state} // '') eq 'sealed') { my $gz = read_day_gz($k); defined $gz or return undef; my $o; gunzip(\$gz => \$o) or return undef; return $o }
  return read_day_plain($k);
}
sub raw_log { my ($k) = @_; my ($y, $m) = key_dirs($k); return at(0, ['commits', $y, $m], sub { read_leaf("$k.log") }) // '' }
sub commit_log_lines { my ($k) = @_; my $d = raw_log($k); my $keep = rindex($d, "\n") + 1; return ([map { dec($_, "commit log $k") } grep { length } split /\n/, substr($d, 0, $keep)], $keep, length $d) }
sub cursor_name { key8($_[0]) . '.json' }
sub read_cursor { my ($id) = @_; my $d = at(0, ['cursors'], sub { read_leaf(cursor_name($id)) }); return defined $d ? dec($d, 'cursor') : undef }
sub write_cursor { my ($c) = @_; at(1, ['cursors'], sub { write_atomic_leaf(cursor_name($c->{identity}), $jout->encode($c), 'a cursor') }) }
# The id index: fixed-width records (64 hex digits and a newline). A torn trailing fragment can only be an
# uncommitted index append (the index is written after the completion record); it is trimmed, and the
# completion records beyond the progress marker re-add their ids.
my %BUCKET;
sub bucket {
  my ($b) = @_;
  return $BUCKET{$b} if $BUCKET{$b};
  my $d = at(1, ['ids'], sub { read_leaf("$b.idx") }) // '';
  my $whole = length($d) - length($d) % 65;
  if ($whole < length $d) { at(1, ['ids'], sub { truncate_leaf("$b.idx", $whole, 'the id index') }); $d = substr($d, 0, $whole) }
  my %h; for (my $i = 0; $i < length $d; $i += 65) { my $r = substr($d, $i, 65); $r =~ /\A([0-9a-f]{64})\n\z/ or damaged("the id index bucket $b is malformed"); $h{$1} = 1 }
  return $BUCKET{$b} = \%h;
}
sub id_known { my ($id) = @_; return bucket(substr($id, 0, 2))->{$id} }
sub index_ids {
  my (@ids) = @_; my %by;
  push @{ $by{ substr($_, 0, 2) } }, $_ for grep { !id_known($_) } @ids;
  for my $b (sort keys %by) {
    my $data = join('', map { "$_\n" } @{ $by{$b} });
    if ($FAULT eq 'mid-index') { at(1, ['ids'], sub { append_leaf("$b.idx", substr($data, 0, 32), 'the id index') }); exit 9 }
    at(1, ['ids'], sub { append_leaf("$b.idx", $data, 'the id index') }); bucket($b)->{$_} = 1 for @{ $by{$b} };
  }
}
# The source index: one fixed-width record per source identity (its UTF-8 key hash and the number of its first
# completion record, 20 digits), appended after the completion record like the id index, and caught up the same
# way. It is derived (verify rebuilds it from the completion records) and says whether, and from which record
# on, the store holds history for an identity, so progress can be found however old it is.
my %SOURCES;
sub source_bucket {
  my ($b) = @_;
  return $SOURCES{$b} if $SOURCES{$b};
  my $d = at(1, ['sources'], sub { read_leaf("$b.idx") }) // '';
  my $whole = length($d) - length($d) % 86;
  if ($whole < length $d) { at(1, ['sources'], sub { truncate_leaf("$b.idx", $whole, 'the source index') }); $d = substr($d, 0, $whole) }
  my %h; for (my $i = 0; $i < length $d; $i += 86) { my $r = substr($d, $i, 86); $r =~ /\A([0-9a-f]{64}) ([0-9]{20})\n\z/ && !$h{$1} or damaged("the source index bucket $b is malformed"); $h{$1} = 0 + $2 }
  return $SOURCES{$b} = \%h;
}
sub source_first { my ($id) = @_; my $k = key8($id); return source_bucket(substr($k, 0, 2))->{$k} }
sub index_source {
  my ($id, $n) = @_;
  return if defined source_first($id);
  my $k = key8($id);
  at(1, ['sources'], sub { append_leaf(substr($k, 0, 2) . '.idx', sprintf("%s %020d\n", $k, $n), 'the source index') });
  source_bucket(substr($k, 0, 2))->{$k} = $n;
}

# ---- source progress (cursor) rule ----
sub gen_parts { my ($g) = @_; return defined $g ? split(/:/, $g) : () }
sub next_progress {   # (base generation, base offset | undef), capture generation, capture end → (generation, offset), or () on a contradiction
  # The epoch is the identity's generation counter (SCHEMA: it increments on every truncation or replacement), so
  # it alone orders generations: an earlier epoch is a stale retry whatever its dev:inode, and a different file
  # claiming the current epoch contradicts the established generation.
  my ($bg, $bo, $cg, $end) = @_;
  return ($cg, $end) unless defined $bg;
  return ($bg, $bo > $end ? $bo : $end) if $bg eq $cg;
  my $be = (gen_parts($bg))[2]; my $ce = (gen_parts($cg))[2];
  return ($bg, $bo) if $ce < $be;
  return ($cg, $end) if $ce > $be;
  return ();
}

# ---- completion records: schema and consistency with the events they commit ----
my @REC_KEYS = qw(base_cursor base_generation capture_generation cursor day_len digest first_seq generation identity ids key known last_seq n prev_terminal range terminal);
sub die_rec { die "$_[0]\n" }
sub check_record_shape {
  my ($r, $where) = @_;
  ref $r eq 'HASH' && join(',', sort keys %$r) eq join(',', @REC_KEYS) or die_rec("$where: not a completion record");
  is_int($r->{n}) && $r->{n} >= 1 && is_int($r->{day_len}) && $r->{day_len} >= 0 && is_int($r->{last_seq}) && $r->{last_seq} >= 0 or die_rec("$where: bad counters");
  ref $r->{ids} eq 'ARRAY' && !grep { !defined || !/\A[0-9a-f]{64}\z/ } @{ $r->{ids} } or die_rec("$where: bad ids");
  $r->{terminal} =~ /\A[0-9a-f]{64}\z/ && $r->{prev_terminal} =~ /\A[0-9a-f]{64}\z/ or die_rec("$where: bad terminal");
  ref $r->{known} eq 'ARRAY' && !grep { !identity_field_ok($_) } @{ $r->{known} } or die_rec("$where: bad known evidence");
  if (defined $r->{identity}) {
    identity_field_ok($r->{identity}) or die_rec("$where: bad identity");
    ref $r->{range} eq 'ARRAY' && @{ $r->{range} } == 2 && is_int($r->{range}[0]) && is_int($r->{range}[1]) && $r->{range}[0] >= 0 && $r->{range}[0] <= $r->{range}[1] or die_rec("$where: bad range");
    generation_ok($r->{capture_generation}) && generation_ok($r->{generation}) && is_int($r->{cursor}) && $r->{digest} =~ /\Asha256:[0-9a-f]{64}\z/ or die_rec("$where: bad source progress");
    defined $r->{base_generation} ? generation_ok($r->{base_generation}) && is_int($r->{base_cursor}) : !defined $r->{base_cursor} or die_rec("$where: bad base progress");
    @{ $r->{ids} } + @{ $r->{known} } > 0 or die_rec("$where: a source record without any event has no evidence");
    my ($g, $o) = next_progress($r->{base_generation}, $r->{base_cursor}, $r->{capture_generation}, $r->{range}[1]);
    defined $g && $g eq $r->{generation} && $o == $r->{cursor} or die_rec("$where: its cursor is not justified by its captured range and the previous progress");
  } else {
    !defined $r->{base_generation} && !defined $r->{base_cursor} && !@{ $r->{known} } or die_rec("$where: a record without a source claims source progress");
  }
}
# The ids of the already-committed events a no-new-event record names as its evidence: recomputed from its own
# source claim, so they exist only if that exact claim (identity, generation, range, digest) was committed.
sub known_ids { my ($r) = @_; return map { event_id($r->{identity}, $r->{capture_generation}, @{ $r->{range} }, $r->{digest}, $_) } @{ $r->{known} } }
sub check_record_slice {   # the events between the previous record's end and this record's end ($data may start at $base)
  my ($k, $r, $prev_rec, $prev_last_seq, $data, $store_id, $base) = @_;
  $base //= 0;
  my $from = $prev_rec ? $prev_rec->{day_len} : 0;
  my $where = "commit record $r->{n} of $k";
  $from >= $base && $r->{day_len} >= $from && $r->{day_len} <= $base + length $data or die_rec("$where: day_len outside the segment");
  # the slice is used in place when it is the whole of $data (streaming verify), and its lines are visited one at a time
  my $sref = ($from == $base && $r->{day_len} - $from == length $data) ? \$_[4] : \substr($data, $from - $base, $r->{day_len} - $from);
  length($$sref) == 0 || substr($$sref, -1) eq "\n" or die_rec("$where: does not end at a line boundary");
  my $count = 0; $count++ while $$sref =~ /[^\n]+/g;
  $count == @{ $r->{ids} } or die_rec("$where: commits " . scalar(@{ $r->{ids} }) . ' events but its interval holds ' . $count);
  my $prev_t = $prev_rec ? $prev_rec->{terminal} : genesis($store_id, $k);
  $r->{prev_terminal} eq $prev_t or die_rec("$where: its previous terminal does not match");
  my ($t, $seq) = ($prev_t, $prev_last_seq);
  my $i = -1; pos($$sref) = 0;
  while ($$sref =~ /([^\n]+)/g) {
    my $line = $1; $i++;
    my ($eok, $e, $ewhy) = decode_exact($line); $eok or die_rec("$where event " . ($i + 1) . ": $ewhy");
    $e->{event_id} eq $r->{ids}[$i] or die_rec("$where: event " . ($i + 1) . ' is not the one it names');
    $e->{prev} eq $t && $e->{seq} == $seq + 1 or die_rec("$where: event " . ($i + 1) . ' does not continue the chain or sequence');
    if (defined $r->{identity}) {   # the record's source claim is exactly the source of the events it commits
      my $s = ref $e->{source} eq 'HASH' ? $e->{source} : {};
      my $sr = ref $s->{range} eq 'ARRAY' && @{ $s->{range} } == 2 ? $s->{range} : [-1, -1];
      ($s->{identity} // '') eq $r->{identity} && ($s->{generation} // '') eq $r->{capture_generation} && ($s->{digest} // '') eq $r->{digest}
        && is_int($sr->[0]) && is_int($sr->[1]) && $sr->[0] == $r->{range}[0] && $sr->[1] == $r->{range}[1]
        or die_rec("$where: its source claim differs from the source of event " . ($i + 1));
    }
    ($t, $seq) = ($e->{hash}, $e->{seq});
  }
  $r->{terminal} eq $t && $r->{last_seq} == $seq or die_rec("$where: its terminal or last_seq does not match its events");
  ($count ? (defined $r->{first_seq} && $r->{first_seq} == $prev_last_seq + 1) : !defined $r->{first_seq}) or die_rec("$where: first_seq does not match its events");
}

# ---- init / open ----
sub cmd_init {
  my ($root) = @_;
  if (-e $root || -l $root) { open_store($root, LOCK_SH); return }
  mkdir $root, 0700 or die_msg("cannot create $root: $!"); hold_root($root);
  at(0, [], sub { mkdir $_, 0700 or die_msg("cannot create $_: $!") for qw(events raw blobs cursors commits ids sources recovered); sync_dir_here() });
  open my $r, '<:raw', '/dev/urandom' or die_msg("no random source: $!"); read $r, my $rb, 16; close $r;
  save_inventory({ schema => 'maudit-v1-inventory', store_id => unpack('H*', $rb), created => stamp(now_epoch()), last_seq => 0, last_n => 0, days => {} });
  save_progress({ indexed => 0 });
  at(0, [], sub { sysopen my $l, '.lock', O_RDWR | O_CREAT | O_EXCL | O_NOFOLLOW, 0600 or die_msg("cannot create lock: $!"); close $l; sync_dir_here() });
}
# The lock is taken through the held root before any metadata is read: a writer replaces files such as the
# inventory atomically, so reading them unlocked could see a replaced (unlinked) file and refuse a healthy store.
# Writers take it exclusively; verify and status take it shared.
sub open_store { my ($root, $mode) = @_; hold_root($root); take_lock($mode); inventory(); pin(1, $_) for qw(events raw blobs cursors commits ids sources recovered) }
my $LOCK;
sub take_lock {
  my ($mode, $read_only) = @_;
  pin(0);
  sysopen $LOCK, '.lock', ($read_only ? O_RDONLY : O_RDWR | O_CREAT) | O_NOFOLLOW, 0600 or unsafe("cannot open the store lock: $!");
  check_handle($LOCK, 'the store lock', 0);
  local $SIG{ALRM} = sub { die_msg('another writer holds the store for more than 60 s', 4) };
  alarm 60; flock($LOCK, $mode) or die_msg("cannot lock: $!"); alarm 0;
  if ($STORE ne '.') {
    my @held = stat $ROOTH; my @current = lstat $STORE;
    @current && $held[0] == $current[0] && $held[1] == $current[1]
      or die_msg('audit history changed while waiting, retry',4);
  }
}

# ---- sealing ----
sub open_key { my ($inv) = @_; my @o = sort { key_cmp($a, $b) } grep { $inv->{days}{$_}{state} eq 'open' } keys %{ $inv->{days} }; return $o[-1] }
sub latest_key { my ($inv) = @_; my @k = sort { key_cmp($a, $b) } keys %{ $inv->{days} }; return $k[-1] }
sub seal_key {   # only after recover_all: the plain file holds exactly the committed history
  my ($inv, $k) = @_;
  my ($y, $m) = key_dirs($k);
  my $plain = read_day_plain($k) // '';
  my @l = grep { length } split /\n/, $plain;
  my ($logs) = commit_log_lines($k);
  my $gz; gzip(\$plain => \$gz) or die_msg("gzip failed: $GzipError");
  at(0, ['events', $y, $m], sub { write_atomic_leaf(day_name($k, 1), $gz, "the sealed day $k") });
  exit 9 if $FAULT eq 'after-seal-gz';
  my $last = @l ? dec($l[-1], "day $k") : undef;
  $inv->{days}{$k} = { state => 'sealed', count => scalar @l, terminal => ($last ? $last->{hash} : genesis($inv->{store_id}, $k)), file => "events/$y/$m/" . day_name($k, 1), sha256 => sha256_hex($gz) };
  $inv->{last_seq} = $logs->[-1]{last_seq} if @$logs && $logs->[-1]{last_seq} > $inv->{last_seq};
  $inv->{last_n} = $logs->[-1]{n} if @$logs && $logs->[-1]{n} > $inv->{last_n};
  save_inventory($inv);
  exit 9 if $FAULT eq 'after-seal-inventory';
  at(0, ['events', $y, $m], sub { unlink_leaf(day_name($k, 0)) });
}

# ---- recovery: one validated path before every mutation ----
my @HEALTH;
sub recover_all {
  my ($inv) = @_;
  my $key = open_key($inv);
  if (defined $key) {
    my ($y, $m) = key_dirs($key);
    my ($logs, $clen, $ctotal) = commit_log_lines($key);
    if ($ctotal > $clen) {   # a commit-log tail without its newline
      my $frag = substr(raw_log($key), $clen);
      my ($ok, $r) = decode_exact($frag);
      my $data = read_day_plain($key) // '';
      my $prev = @$logs ? $logs->[-1] : undef;
      my $valid = $ok && eval { check_record_shape($r, 'torn record'); check_record_slice($key, $r, $prev, $prev ? $prev->{last_seq} : prior_last_seq($inv, $key), $data, $inv->{store_id}); 1 };
      if ($valid) { at(0, ['commits', $y, $m], sub { append_leaf("$key.log", "\n", "the commit log of $key") }); ($logs) = commit_log_lines($key) }
      else { keep_aside("$key.log.torn", $frag); at(0, ['commits', $y, $m], sub { truncate_leaf("$key.log", $clen, "the commit log of $key") }) }
    }
    my $L = @$logs ? $logs->[-1]{day_len} : 0;
    my $D = at(0, ['events', $y, $m], sub { size_leaf(day_name($key, 0)) }) // 0;
    $D < $L and damaged("the committed history of $key is shorter than its completion record ($D < $L bytes)");
    if ($D > $L) {
      my $data = read_day_plain($key); my $tail = substr($data, $L);
      for my $l (grep { length } split /\n/, $tail) { my ($ok, $e) = decode_exact($l); damaged("$key holds an event after its last completion record that the index already names") if $ok && ref $e eq 'HASH' && defined $e->{event_id} && $e->{event_id} =~ /\A[0-9a-f]{64}\z/ && id_known($e->{event_id}) }
      keep_aside("$key\@$L.bytes", $tail); at(0, ['events', $y, $m], sub { truncate_leaf(day_name($key, 0), $L, "the day file $key") });
      push @HEALTH, { disc => "recovered-tail\@$key:$L:" . sha256_hex($tail), state => 'ok', detail => 'moved ' . ($D - $L) . " uncommitted bytes after offset $L of $key to recovered/" };
    }
  }
  for my $k (sort { key_cmp($a, $b) } keys %{ $inv->{days} }) {   # interrupted or conflicting seals
    my $e = $inv->{days}{$k};
    my ($plain, $gz) = (read_day_plain($k), read_day_gz($k));
    if ($e->{state} eq 'sealed') {
      defined $gz && sha256_hex($gz) eq $e->{sha256} or damaged("the sealed archive of $k is missing or does not match the inventory");
      next unless defined $plain;
      my $out; gunzip(\$gz => \$out);
      unless (defined $out && $out eq $plain) {
        keep_aside("$k.ndjson.conflict", $plain);
        push @HEALTH, { disc => "seal-conflict\@$k:" . sha256_hex($plain), state => 'unhealthy', detail => "the leftover plain file of sealed $k differed from its committed archive; it was kept in recovered/" };
      }
      my ($y, $m) = key_dirs($k); at(0, ['events', $y, $m], sub { unlink_leaf(day_name($k, 0)) });
    } elsif (defined $gz) {
      my $out; my $same = defined $plain && gunzip(\$gz => \$out) && $out eq $plain;
      if ($same) { seal_key($inv, $k); $inv = inventory() }
      else { keep_aside("$k.ndjson.gz.uncommitted", $gz); my ($y, $m) = key_dirs($k); at(0, ['events', $y, $m], sub { unlink_leaf(day_name($k, 1)) }) }
    }
  }
  # Completion records beyond the progress marker (any segment) and in the recent window are validated before
  # they are trusted; their ids are indexed and the cursor cache is brought up to them.
  my $prog = progress();
  my @keys = sort { key_cmp($a, $b) } keys %{ $inv->{days} };
  my (@window, %seen_key);
  for my $i (reverse 0 .. $#keys) {
    my $k = $keys[$i];
    my ($logs) = commit_log_lines($k);
    my $recent = $i >= $#keys - 1;
    next unless @$logs;
    if ($recent || $logs->[-1]{n} > $prog->{indexed}) {
      my $data = read_day_any($inv, $k) // damaged("the history of $k is missing");
      my $prev_last = prior_last_seq($inv, $k);
      for my $j (0 .. $#$logs) {
        my $r = $logs->[$j];
        eval { check_record_shape($r, "a commit record of $k");   # never interpolate a field before its type is checked
          check_record_slice($k, $r, $j ? $logs->[$j - 1] : undef, $j ? $logs->[$j - 1]{last_seq} : $prev_last, $data, $inv->{store_id}) if $recent || $r->{n} > $prog->{indexed}; 1 } or damaged($@ =~ s/\n\z//r);
      }
      unshift @window, @$logs;
    }
    last if !$recent && $logs->[0]{n} <= $prog->{indexed};
  }
  my @todo = sort { $a->{n} <=> $b->{n} } grep { $_->{n} > $prog->{indexed} } @window;
  if (@todo) {
    index_ids(map { @{ $_->{ids} } } @todo);
    defined $_->{identity} and index_source($_->{identity}, $_->{n}) for @todo;
    $prog->{indexed} = $todo[-1]{n}; save_progress($prog);
  }
  for my $r (@window) { id_known($_) or damaged("commit record $r->{n} names evidence that was never committed") for defined $r->{identity} ? known_ids($r) : () }
  # The cursor cache is derived: an identity whose latest record in the window is not exactly what its cache
  # names is rebuilt from that record, validated together with its base against the identity's prior history.
  my %latest; $latest{ $_->{identity} } = $_ for grep { defined $_->{identity} } sort { $a->{n} <=> $b->{n} } @window;
  for my $id (sort keys %latest) {
    my $c = read_cursor($id); my $r = $latest{$id};
    next if cache_matches($inv, $c, $id) && $c->{n} == $r->{n};
    rebuild_cursor($inv, $id);
  }
  return inventory();
}
sub prior_last_seq {   # last_seq of the segment before $k (0 for the first)
  my ($inv, $k) = @_;
  my @before = grep { key_cmp($_, $k) < 0 } sort { key_cmp($a, $b) } keys %{ $inv->{days} };
  for my $p (reverse @before) { my ($l) = commit_log_lines($p); return $l->[-1]{last_seq} if @$l }
  return 0;
}

# ---- authoritative source progress: an identity's latest completion record, validated, wherever it is ----
sub find_source_record {   # the latest record of $id numbered below $before → ($record, $key, $records of that segment, $index), or ()
  my ($inv, $id, $before) = @_;
  my $first = source_first($id);
  return () if !defined $first || (defined $before && $first >= $before);
  for my $k (sort { key_cmp($b, $a) } keys %{ $inv->{days} }) {
    my ($logs) = commit_log_lines($k);
    for my $j (reverse 0 .. $#$logs) {
      my $r = $logs->[$j];
      next if ref $r ne 'HASH' || (defined $before && $r->{n} >= $before) || !defined $r->{identity} || ref $r->{identity} || $r->{identity} ne $id;
      return ($r, $k, $logs, $j);
    }
    last if @$logs && ref $logs->[0] eq 'HASH' && $logs->[0]{n} <= $first;
  }
  damaged('the source index names a source whose completion records are missing');
}
sub validate_source_record {   # shape, the exact events it commits, its evidence, and its base against the identity's prior record
  my ($inv, $k, $logs, $j) = @_;
  my $r = $logs->[$j];
  eval {
    check_record_shape($_, "a commit record of $k") for $j ? ($logs->[$j - 1], $r) : ($r);
    my $data = read_day_any($inv, $k) // die_rec("the history of $k is missing");
    check_record_slice($k, $r, $j ? $logs->[$j - 1] : undef, $j ? $logs->[$j - 1]{last_seq} : prior_last_seq($inv, $k), $data, $inv->{store_id});
    id_known($_) or die_rec("commit record $r->{n} of $k names evidence that was never committed") for known_ids($r);
    my $raw = object_bytes('raw', substr($r->{digest}, 7));
    defined $raw && 'sha256:' . sha256_hex($raw) eq $r->{digest} && length($raw) == $r->{range}[1] - $r->{range}[0] or die_rec("commit record $r->{n} of $k names raw evidence that is missing or does not match");
    my ($p) = find_source_record($inv, $r->{identity}, $r->{n});
    ($p ? defined $r->{base_generation} && $r->{base_generation} eq $p->{generation} && $r->{base_cursor} == $p->{cursor} : !defined $r->{base_generation})
      or die_rec("commit record $r->{n} of $k starts from source progress that its source's history does not show");
    1;
  } or damaged($@ =~ s/\n\z//r);
  return $r;
}
sub cache_matches {   # a cursor cache entry that names its record exactly
  my ($inv, $c, $id) = @_;
  return 0 unless ref $c eq 'HASH' && defined $c->{key} && !ref $c->{key} && $inv->{days}{ $c->{key} } && is_int($c->{n}) && is_int($c->{offset}) && generation_ok($c->{generation});
  my ($logs) = commit_log_lines($c->{key});
  my ($r) = grep { ref $_ eq 'HASH' && is_int($_->{n}) && $_->{n} == $c->{n} } @$logs;
  return $r && defined $r->{identity} && !ref $r->{identity} && $r->{identity} eq $id && ($r->{generation} // '') eq $c->{generation} && is_int($r->{cursor}) && $r->{cursor} == $c->{offset};
}
sub source_progress {   # → (generation, offset) or (undef, undef) for a source with no committed history
  my ($inv, $id) = @_;
  my $c = read_cursor($id);
  return ($c->{generation}, $c->{offset}) if cache_matches($inv, $c, $id);
  return rebuild_cursor($inv, $id);
}
sub rebuild_cursor {
  my ($inv, $id) = @_;
  my ($r, $k, $logs, $j) = find_source_record($inv, $id, undef);
  return (undef, undef) unless $r;
  validate_source_record($inv, $k, $logs, $j);
  write_cursor({ identity => $id, generation => $r->{generation}, offset => $r->{cursor}, n => $r->{n}, key => $k });
  return ($r->{generation}, $r->{cursor});
}

# ---- commit ----
# The audit policy a collector based its classification on: the SHA-256 of the switch history's complete lines,
# plus whether the off marker exists. Computed by the writer under its exclusive lock, which switches also take,
# so a pass that read an obsolete switch state can never commit (exit 8; nothing changed, the pass is retried).
sub policy_now {
  my $h = at(0, [], sub { read_leaf('switches.ndjson') }) // '';
  my $complete = substr($h, 0, rindex($h, "\n") + 1);
  my $off = at(0, [], sub { my @l = lstat 'DISABLED'; @l || lstat('ENABLING') ? 1 : 0 });
  return sha256_hex($complete) . ($off ? ':disabled' : ':enabled');
}
sub cmd_commit {
  my ($root, $file, $policy) = @_;
  my $in;   # the capture input is resolved against the caller's directory, before entering the store
  if ($file eq '-') { $in = \*STDIN } else { open $in, '<', File::Spec->rel2abs($file) or die_msg("cannot read $file: $!") }
  open_store($root, LOCK_EX);
  if (defined $policy && policy_now() ne $policy) { print STDERR "audit store: the audit switch changed during this collector pass; nothing was committed (retry)\n"; exit 8 }
  my $inv = inventory(); load_registry();
  $inv = recover_all($inv);
  my $key = open_key($inv);
  my ($last_seq, $last_n, $terminal) = ($inv->{last_seq}, $inv->{last_n}, undef);
  if (defined $key) { my ($logs) = commit_log_lines($key); if (@$logs) { ($last_seq, $last_n, $terminal) = ($logs->[-1]{last_seq}, $logs->[-1]{n}, $logs->[-1]{terminal}) } }
  my $host = hostname();
  my %run;
  my $commit_capture = sub {
    my ($c, $events, $known, $bg, $bo, $g, $o) = @_;
    my $t = now_epoch(); my $day = day_of($t);
    my $latest = latest_key($inv);
    my $target;
    if (defined $key) { $target = key_day($key) lt $day ? $day : $key }
    elsif (defined $latest) { $target = key_day($latest) lt $day ? $day : key_day($latest) . '~' . (key_seg($latest) + 1) }
    else { $target = $day }
    if (defined $key && $target ne $key) { seal_key($inv, $key); $inv = inventory(); ($key, $terminal) = (undef, undef) }
    my ($y, $m) = key_dirs($target);
    unless (defined $key) {
      $key = $target; $inv->{days}{$key} = { state => 'open', file => "events/$y/$m/" . day_name($key, 0) }; save_inventory($inv);
      at(1, ['events', $y, $m], sub { append_leaf(day_name($key, 0), '', "the day file $key") }); at(1, ['commits', $y, $m], sub { 1 });
    }
    my $prev_t = $terminal // genesis($inv->{store_id}, $key);
    my $buf = ''; my @ids;
    my $first = $last_seq + 1;
    for my $e (@$events) {
      $e->{seq} = ++$last_seq; $e->{ingested} = stamp($t); $e->{host} = $host;
      $e->{prev} = $terminal // genesis($inv->{store_id}, $key); $e->{hash} = '0' x 64;
      eval { check_event({ %$e }) } or die_msg('invalid event from collector: ' . ($@ =~ s/\n\z//r), 5);
      $e->{hash} = chain_hash($e->{prev}, $e); $terminal = $e->{hash}; push @ids, $e->{event_id};
      $buf .= canon_bytes($e) . "\n";
    }
    $terminal //= $prev_t;
    if (length $buf) {
      at(0, ['events', $y, $m], sub {
        if ($FAULT eq 'mid-line') { append_leaf(day_name($key, 0), substr($buf, 0, int(length($buf) / 2) + 1), 'the day file'); exit 9 }
        append_leaf(day_name($key, 0), $buf, "the day file $key");
      });
    }
    exit 9 if $FAULT eq 'after-events';
    my $day_len = at(0, ['events', $y, $m], sub { size_leaf(day_name($key, 0)) });
    my $rec = { n => ++$last_n, key => $key, day_len => $day_len, first_seq => (@ids ? $first : undef), last_seq => $last_seq, terminal => $terminal, prev_terminal => $prev_t, ids => \@ids, known => [@{ $known || [] }],
      identity => undef, capture_generation => undef, range => undef, digest => undef, base_generation => undef, base_cursor => undef, generation => undef, cursor => undef };
    if ($c) {
      @$rec{qw(identity capture_generation range digest base_generation base_cursor generation cursor)} = ($c->{source}{identity}, $c->{source}{generation}, [@{ $c->{range} }], $c->{digest}, $bg, $bo, $g, $o);
    }
    # The record being written is held to the same rules recovery and verify apply; one that would fail them is
    # never acknowledged (its event bytes stay uncommitted and the next recovery sets them aside).
    eval { check_record_shape($rec, 'the new completion record'); 1 } or die_msg('refusing to commit: ' . ($@ =~ s/\n\z//r), 5);
    at(0, ['commits', $y, $m], sub { append_leaf("$key.log", canon_bytes($rec) . "\n", "the commit log of $key") });
    exit 9 if $FAULT eq 'after-commit';
    index_ids(@ids); index_source($rec->{identity}, $last_n) if $c; save_progress({ indexed => $last_n });
    write_cursor({ identity => $rec->{identity}, generation => $rec->{generation}, offset => $rec->{cursor}, n => $last_n, key => $key }) if $c;
  };
  for my $h (@HEALTH) {
    my $digest = 'sha256:' . store_object('raw', '');
    my $id = "store=$inv->{store_id}|component=writer";
    my $e = envelope({ source => { kind => 'store', identity => $id, generation => '0:0:0', coverage => 'producer-journal', format => undef, parser_version => 'store-1b-r2' }, range => [0, 0] }, $digest,
      { discriminator => $h->{disc}, ts => undef, home => undef, project_id => undef, task_id => undef, launch_id => undef, session_id => undef, actor => 'mercury', role => undef, kind => 'health',
        labels => { component => 'writer', state => $h->{state}, detail => $h->{detail} }, summary => 'audit store recovery', text => undef, links => {}, flags => [] });
    next if id_known($e->{event_id}) || $run{ $e->{event_id} }++;
    $commit_capture->(undef, [$e]);
  }
  my $n = 0;
  while (my $line = <$in>) {
    next unless $line =~ /\S/; $n++;
    chomp $line; my ($dok, $c, $why) = decode_exact($line); $dok or die_msg("capture $n: $why", 5);
    ref $c eq 'HASH' && ref $c->{source} eq 'HASH' && ref $c->{range} eq 'ARRAY' && @{ $c->{range} } == 2 or die_msg("capture $n: missing source or range", 5);
    my ($s, $e) = @{ $c->{range} };
    is_int($s) && is_int($e) && 0 <= $s && $s <= $e or die_msg("capture $n: invalid range", 5);
    $c->{cursor} //= $e; is_int($c->{cursor}) && $c->{cursor} == $e or die_msg("capture $n: the cursor must equal the end of the captured range", 5);
    generation_ok($c->{source}{generation}) && identity_field_ok($c->{source}{identity}) or die_msg("capture $n: invalid source identity or generation", 5);
    my $raw = decode_base64($c->{raw_b64} // '');
    length($raw) == $e - $s or die_msg("capture $n: raw length does not match its range", 5);
    ref $c->{events} eq 'ARRAY' && @{ $c->{events} } or die_msg("capture $n: a capture must carry at least one event (its evidence)", 5);
    my ($bg, $bo) = source_progress($inv, $c->{source}{identity});
    my ($g, $o) = next_progress($bg, $bo, $c->{source}{generation}, $e);
    defined $g or die_msg("capture $n: generation $c->{source}{generation} claims the current epoch of a different file than $bg", 5);
    my $digest = 'sha256:' . store_object('raw', $raw); $c->{digest} = $digest;
    exit 9 if $FAULT eq 'after-raw';
    # Duplicates are suppressed within the capture; across captures (this invocation included) the index decides,
    # since each capture's ids are indexed before the next is read, so a repeat names them as its evidence.
    my (@evs, @known, %in_capture);
    for my $p (@{ $c->{events} }) {
      my $ev = envelope($c, $digest, $p);
      next if $in_capture{ $ev->{event_id} }++;
      if (id_known($ev->{event_id})) { push @known, $ev->{source}{discriminator} } else { push @evs, $ev }
    }
    $commit_capture->($c, \@evs, \@known, $bg, $bo, $g, $o);
  }
  print "committed $n captures; last seq $last_seq\n";
}
sub envelope {
  my ($c, $digest, $p) = @_;
  my $s = $c->{source};
  my $bytes = defined $p->{text_b64} ? decode_base64($p->{text_b64}) : defined $p->{text} ? enc($p->{text}) : '';
  my $is_text = do { my $t = $bytes; utf8::decode($t) };
  my ($inline, $blob, $complete);
  if (!defined $p->{text} && !defined $p->{text_b64}) { ($inline, $blob, $complete) = (undef, undef, JSON::PP::true) }
  elsif ($is_text) {
    $inline = preview($bytes); utf8::decode($inline);
    $complete = length($bytes) <= 4096 ? JSON::PP::true : JSON::PP::false;
    $blob = $complete ? undef : 'sha256:' . store_object('blobs', $bytes);
  } else { ($inline, $complete, $blob) = (undef, JSON::PP::false, 'sha256:' . store_object('blobs', $bytes)) }
  my $e = { schema => 'maudit-v1', ts => $p->{ts}, home => $p->{home}, project_id => $p->{project_id}, task_id => $p->{task_id},
    launch_id => $p->{launch_id}, session_id => $p->{session_id}, actor => $p->{actor}, role => $p->{role}, kind => $p->{kind},
    labels => $p->{labels} || {}, summary => $p->{summary} // '', content => { inline => $inline, blob => $blob, bytes => length($bytes), complete_inline => $complete },
    links => $p->{links} || {}, flags => [sort @{ $p->{flags} || [] }],
    source => { kind => $s->{kind}, identity => $s->{identity}, generation => $s->{generation}, range => [@{ $c->{range} }], digest => $digest,
      discriminator => $p->{discriminator}, format => $s->{format}, parser_version => $s->{parser_version}, coverage => $s->{coverage} } };
  $e->{event_id} = event_id($s->{identity}, $s->{generation}, @{ $c->{range} }, $digest, $p->{discriminator});
  return $e;
}
sub preview {
  my ($bytes) = @_; return $bytes if length $bytes <= 4096;
  my $cut = substr($bytes, 0, 4096); $cut = substr($cut, 0, -1) while length $cut && !utf8::decode(my $tmp = $cut);
  return $cut;
}

# ---- verify ----
# Called only while holding the pinned store's exclusive writer lock. Check
# complete records before normal recovery can discard an incomplete append.
# A torn append alone still belongs to the normal crash recovery path.
# Mixed evidence and index loss cannot be corrected by rebuilding the index.
# Preserve the entire store under its original lock. Publish a separate verified
# history in one exchange, so there is never a missing or half-created store.
sub preserve_history {
  my ($inv,$lost) = @_;
  return unless $^O eq 'linux' && defined $ENV{HOME} && $ENV{HOME} =~ m{\A/};
  my $parent = Cwd::abs_path("$ENV{HOME}/.local/share/mercury") // return;
  return unless $STORE eq "$parent/audit" && ($inv->{store_id}//'') =~ /\A[0-9a-f]{32}\z/;
  my $exchange = eval { require 'syscall.ph'; &SYS_renameat2 };
  defined $exchange or die_msg('atomic history preservation unavailable', 6);
  sysopen(my $dir,$parent,O_RDONLY|O_NOFOLLOW|$O_DIRECTORY) or unsafe('cannot open audit parent');
  my @dir = stat $dir;
  -d _ && $dir[4] == $< && !($dir[2] & 0002) or unsafe('unsafe audit parent');
  # Linux home directories often inherit a user-private primary group and umask 002.
  if ($dir[2] & 0020) {
    my ($user,undef,undef,$primary) = getpwuid($<);
    my ($group,undef,undef,$members) = getgrgid($dir[5]);
    defined $user && defined $group && $group eq $user && $dir[5] == $primary &&
      !grep { $_ ne $user } split /\s+/, ($members//'') or unsafe('shared audit parent');
    setpwent();
    while (my @pw = getpwent()) { unsafe('shared audit group') if $pw[3] == $primary && $pw[2] != $< }
    endpwent();
  }
  my $idle = sub {
    at(0,['live'],sub {
      opendir(my $dh,'.') or unsafe('cannot inspect registered collectors');
      for my $name (grep { /\A[0-9a-f]{16}\.json\z/ } readdir $dh) {
        my $live = dec(read_leaf($name),'live registration');
        my $pid = $live->{pid} // '';
        $pid =~ /\A[1-9][0-9]*\z/ && !kill(0,$pid) && $!{ESRCH}
          or die_msg('close running Mercury sessions before audit recovery',4);
      }
    });
  };
  $idle->();
  pin(0);
  lstat 'ENABLING' and die_msg('finish the audit enable transition before recovery',4);
  my $self = "$FindBin::RealBin/$FindBin::RealScript";
  my $box = File::Temp::tempdir('audit.preserved-XXXXXXXX',DIR=>$parent,CLEANUP=>0);
  my $stage = "$box/store";
  my $relative = substr($stage,length($parent)+1);
  system('perl',$self,'init',$stage)==0 or die_msg('cannot initialize new history',7);
  my $new = open_dir_nofollow($stage,'staged store',0);
  # Preserve opt-out and observation boundaries. Never inherit old evidence,
  # indexes, collector progress, or an already bound participant identity.
  for my $sub ('','projects','enable-boundaries') {
    next unless pin(0, length($sub) ? ($sub) : ());
    my @files = qw(DISABLED switches.ndjson);
    if (length $sub) {
      opendir(my $d,'.') or unsafe('cannot read audit settings');
      @files = grep { /\A[0-9a-f]+\.json\z/ } readdir $d;
      chdir $new or unsafe('staged store');
      mkdir $sub,0700 or die_msg('cannot stage settings',7);
      sync_dir_here();
    }
    for my $name (@files) {
      pin(0, length($sub) ? ($sub) : ()) or unsafe('missing audit settings');
      my $bytes = read_leaf($name) // next;
      length($bytes) == size_leaf($name) or unsafe('incomplete audit setting');
      chdir $new or unsafe('staged store');
      if (length $sub) { chdir $sub or unsafe('staged settings') }
      write_atomic_leaf($name,$bytes,'audit setting');
    }
  }
  chdir $new or unsafe('staged store');
  write_atomic_leaf('previous-store',"$relative\n",'gap notice');
  my $detail = "Audit gap. Evidence for committed record $lost is missing or inconsistent. Previous store $inv->{store_id} preserved at $relative";
  my $cap = {source=>{kind=>'store',identity=>"store=$inv->{store_id}|component=recovery",generation=>'0:0:0',
    coverage=>'producer-journal',format=>undef,parser_version=>'store-recovery-1'},range=>[0,0],raw_b64=>'',
    events=>[{discriminator=>'gap-1',ts=>undef,home=>undef,project_id=>undef,task_id=>undef,launch_id=>undef,session_id=>undef,
      actor=>'mercury',role=>undef,kind=>'gap',labels=>{gap_reason=>'inaccessible',gap_bytes=>undef,detail=>$detail},
      summary=>'Audit gap after loss of committed evidence',text=>$detail,links=>{},flags=>[]}]};
  my $pid = open(my $w,'|-') // die_msg('cannot start gap writer',7);
  unless ($pid) { open STDOUT,'>','/dev/null' or exit 1; exec 'perl',$self,'commit',$stage,'-'; exit 1 }
  print {$w} $jout->encode($cap),"\n" or die_msg('cannot write gap',7);
  close $w or die_msg('cannot commit gap',7);
  my $child = fork() // die_msg('cannot start verification',7);
  unless ($child) { open STDOUT,'>','/dev/null' or exit 1; exec 'perl',$self,'verify',$stage; exit 1 }
  waitpid($child,0)==$child && $?==0 or die_msg('new audit history failed verification',7);
  my $container = open_dir_nofollow($box,'preservation directory',0);
  $container->sync && $dir->sync or die_msg('cannot sync preservation folder',7);
  $idle->();
  chdir $dir or unsafe('audit parent');
  my $same = sub {
    my ($h,$path) = @_;
    my @a = stat $h; my @b = lstat $path;
    @a && @b && -d _ && $a[0]==$b[0] && $a[1]==$b[1] or unsafe('audit directory changed');
  };
  $same->($ROOTH,'audit'); $same->($new,$relative);
  exit 9 if $FAULT eq 'before-exchange';
  my ($oldname,$newname) = ('audit','store');
  alarm 0;
  syscall($exchange,fileno($dir),$oldname,fileno($container),$newname,2)==0
    or die_msg("cannot atomically preserve audit history: $!",7);
  $container->sync && $dir->sync or die_msg('cannot confirm audit exchange durability',7);
  return $relative;
}

sub repair_malformed_ids {
  my %broken;
  at(0, ['ids'], sub {
    for my $b (map { sprintf '%02x', $_ } 0 .. 255) {
      my $data = read_leaf("$b.idx") // next;
      length($data) == size_leaf("$b.idx") or die_msg("short read of ID bucket $b", 7);
      for (my $i = 0; $i + 65 <= length $data; $i += 65) {
        next if substr($data, $i, 65) =~ /\A[0-9a-f]{64}\n\z/;
        $broken{$b} = sha256_hex($data);
        last;
      }
    }
  });
  return unless keys %broken;
  my $archive = cmd_verify(undef, undef, \%broken);
  return $archive if defined $archive;
  return scalar keys %broken;
}
sub cmd_verify {
  my ($root, $reader_fd, $repair) = @_;
  my (%replacement, $lost);
  # The reader supplies its already pinned root descriptor. Never reopen its original pathname.
  # Both entry points share contract, object, link, record and index checks. The internal reader view
  # alone ignores an uncommitted open-segment tail and an incomplete final completion line.
  my $committed_only = defined $reader_fd;
  if ($committed_only) {
    open($ROOTH, "<&", $reader_fd) or unsafe("cannot duplicate reader store root");
    check_handle($ROOTH, "reader store root", 1); chdir $ROOTH or unsafe("cannot enter reader store root");
    $STORE = ".";
  } elsif (!$repair) { hold_root($root) }
  unless ($repair) { take_lock(LOCK_SH, 1); load_registry() }
  my @bad;
  require File::Find;
  File::Find::find({ no_chdir => 1, wanted => sub {
    my @s = lstat $_; return push @bad, "$_: vanished" unless @s;
    return push @bad, "$_: symbolic link" if -l _;
    return push @bad, "$_: not owned by this account" if $s[4] != $<;
    if (-d _) { push @bad, sprintf('%s: mode %04o', $_, $s[2] & 07777) if ($s[2] & 07777) != 0700 }
    elsif (-f _) { push @bad, sprintf('%s: mode %04o', $_, $s[2] & 07777) if ($s[2] & 07777) != 0600; push @bad, "$_: more than one link" if $s[3] != 1 }
    else { push @bad, "$_: not a regular file or directory" }
  } }, $STORE);
  if (@bad) { print STDERR "audit store: verify failed:\n", map { "  $_\n" } @bad; exit 1 }
  my $inv = inventory();
  my %listed = map { $inv->{days}{$_}{file} => $_ } keys %{ $inv->{days} };
  File::Find::find({ no_chdir => 1, wanted => sub { return unless -f $_ && /\.ndjson(?:\.gz)?\z/; my $r = substr($_, length("$STORE/")); push @bad, "$r: day file not in the inventory" unless $listed{$r} } }, "$STORE/events");
  my $tmpd = File::Temp::tempdir('mercury-audit-verify-XXXXXX', TMPDIR => 1, CLEANUP => 1); chmod 0700, $tmpd;
  my $spool = sub { my ($set, $id, $what) = @_; my $b = substr($id, 0, 2); open my $f, '>>', "$tmpd/$set-$b" or die_msg("verify scratch: $!"); print {$f} "$id\t$what\n" or die_msg("verify scratch: $!"); close $f or die_msg("verify scratch: $!") };
  my %objects;
  my $checked_object = sub {
    my ($kind, $digest) = @_; my $key = "$kind:$digest";
    return $objects{$key} if exists $objects{$key};
    my $hex = substr($digest, 7); my $fh;
    at(0, [$kind, 'sha256', substr($hex, 0, 2)], sub {
      sysopen($fh, "$hex.gz", O_RDONLY | O_NOFOLLOW) or do { undef $fh; return if $!{ENOENT}; unsafe("cannot open $kind evidence: $!") };
      check_handle($fh, "$kind evidence", 0); 1;
    });
    return $objects{$key} = undef unless $fh;
    my $z = IO::Uncompress::Gunzip->new($fh);
    return $objects{$key} = undef unless $z;
    my $sha = Digest::SHA->new(256); my ($total, $head) = (0, '');
    while (1) {
      my $n = $z->read(my $part, 65536);
      return $objects{$key} = undef if !defined $n || $n < 0;
      last unless $n;
      $sha->add($part); $total += $n;
      $head .= substr($part, 0, 4097 - length($head)) if $kind eq 'blobs' && length($head) < 4097;
    }
    # Retain only verified metadata. Neither a full raw object nor a full blob stays in memory.
    return $objects{$key} = { digest => "sha256:" . $sha->hexdigest, bytes => $total,
      ($kind eq 'blobs' ? (preview => preview($head)) : ()) };
  };
  my ($seq, $events, $lastn, $rec_last_seq) = (0, 0, 0, 0);
  my $torn_open = 0; # derivative indexes can be ahead of the reader's complete-record boundary
  my %first;      # identity → its first completion record, as the source index must hold it
  my %progress;   # identity → [generation, offset] recomputed from all completion records in order
  for my $k (sort { key_cmp($a, $b) } keys %{ $inv->{days} }) {
    my $d = $inv->{days}{$k}; my $sealed = $d->{state} eq 'sealed';
    # Streaming (phase 1d): the segment is read line by line (a sealed archive through a gunzip stream), and each
    # completion record is checked against the slice it commits, so memory is bounded by one record's slice.
    my ($y, $m) = key_dirs($k); my $fh;
    at(0, ['events', $y, $m], sub { sysopen($fh, day_name($k, $sealed), O_RDONLY | O_NOFOLLOW) or undef $fh; check_handle($fh, "the day file $k", 0) if $fh; 1 });
    unless ($fh) { push @bad, "$k: day file missing"; next }
    my $getline;
    if ($sealed) {
      my $sha = Digest::SHA->new(256); $sha->addfile($fh); $sha->hexdigest eq ($d->{sha256} // '') or push @bad, "$k: sealed file does not match the inventory";
      seek($fh, 0, 0) or do { push @bad, "$k: cannot reread the sealed file"; next };
      my $z = IO::Uncompress::Gunzip->new($fh) or do { push @bad, "$k: corrupt gzip"; next };
      $getline = sub { my ($buf, $want) = @_; my $got = 0;   # exactly $want bytes (fewer at the end)
        $$buf = "\0" x $want;   # allocated once; filled from 1 MiB reads (large gunzip reads are memory-hungry)
        while ($got < $want) { my $ask = $want - $got; $ask = 1 << 20 if $ask > 1 << 20;
          my $n = $z->read(my $part, $ask); if (!defined $n || $n < 0) { push @bad, "$k: corrupt gzip"; last } last if $n == 0;
          substr($$buf, $got, $n, $part); $got += $n }
        substr($$buf, $got) = '' if $got < $want;
        return $got };
    } else { $getline = sub { my ($buf, $want) = @_; my $got = 0; $$buf = '';
        while ($got < $want) { my $n = read($fh, $$buf, $want - $got, $got); last unless $n; $got += $n }
        return $got } }
    # the commit log is read one record at a time too (records list their event ids, so they grow with the segment)
    my $lh; at(0, ['commits', $y, $m], sub { sysopen($lh, "$k.log", O_RDONLY | O_NOFOLLOW) or undef $lh; check_handle($lh, "the commit log of $k", 0) if $lh; 1 });
    my $next_rec = sub {   # the next complete, decodable record; a torn tail and unreadable lines are reported
      return undef unless $lh;
      while (defined(my $l = <$lh>)) {
        unless ($l =~ s/\n\z//) {
          if ($committed_only && !$sealed) { $torn_open = 1 }
          else { push @bad, "$k: commit log has a torn tail" }
          return undef;
        }
        next unless length $l;
        my ($ok, $r) = decode_exact($l); return $r if $ok;
        push @bad, "$k: unreadable completion record";
      }
      return undef;
    };
    my ($pos, $n, $count, $stop, $lastl) = (0, 0, 0, 0, undef);
    my $prev = genesis($inv->{store_id}, $k);
    my $line_check = sub {   # one line of the segment, in order
      my ($line) = @_; $n++;
      if ($line eq "\n") { push @bad, "$k: empty line"; return }
      (my $text = $line) =~ s/\n\z//;
      return if $stop;
      my ($ok, $e, $why) = decode_exact($text); unless ($ok) { push @bad, "$k line $n: $why"; $stop = 1; return }
      canon_bytes($e) eq $text or do { push @bad, "$k line $n: not canonical"; $stop = 1; return };
      eval { check_event($e); 1 } or do { push @bad, "$k line $n: " . ($@ =~ s/\n\z//r); $stop = 1; return };
      $e->{prev} eq $prev && chain_hash($prev, $e) eq $e->{hash} or do { push @bad, "$k line $n: chain broken"; $stop = 1; return };
      $e->{seq} > $seq or do { push @bad, "$k line $n: seq does not increase"; $stop = 1; return };
      ($prev, $seq) = ($e->{hash}, $e->{seq}); $events++; $count++;
      $spool->('id', $e->{event_id}, "$k:$n");
      for my $ln (qw(derived_from corrects parent launch wake)) { my $t = $e->{links}{$ln}; $spool->('link', $t, "$k:$n $ln") if defined $t }
      my $raw = $checked_object->('raw', $e->{source}{digest});
      if (!defined $raw) { push @bad, "$k line $n: raw evidence missing" }
      elsif ($raw->{digest} ne $e->{source}{digest} || $raw->{bytes} != $e->{source}{range}[1] - $e->{source}{range}[0]) { push @bad, "$k line $n: raw evidence does not match" }
      if (my $b = $e->{content}{blob}) {
        my $bytes = $checked_object->('blobs', $b);
        if (!defined $bytes) { push @bad, "$k line $n: blob missing" }
        elsif ($bytes->{digest} ne $b || $bytes->{bytes} != $e->{content}{bytes}) { push @bad, "$k line $n: blob does not match" }
        elsif (defined $e->{content}{inline}) { enc($e->{content}{inline}) eq $bytes->{preview} or push @bad, "$k line $n: preview differs from its blob" }
      }
    };
    my $lastc = '';
    my $read = sub { my ($buf, $want) = @_; my $got = $getline->($buf, $want); $pos += $got; $lastc = substr($$buf, -1) if $got; return $got };
    my $short = 0;
    my ($prevrec, $slice) = (undef, '');   # one slice buffer, reused for every record
    while (defined(my $r = $next_rec->())) {   # each completion record matches exactly the events it commits, and its source progress
      my $pr = $prevrec; $prevrec = $r;
      my $err; eval { check_record_shape($r, "commit record of $k"); 1 } or $err = $@;
      if ($err) { chomp $err; push @bad, $err; next }
      my $base = $pos;
      $read->(\$slice, $r->{day_len} - $pos) if $r->{day_len} > $pos;   # one read of exactly this record's slice
      $slice = '' if $r->{day_len} <= $base;
      $short = 1 if $pos < $r->{day_len};
      eval { check_record_slice($k, $r, $pr, $rec_last_seq, $slice, $inv->{store_id}, $base); 1 } or $err = $@;
      pos($slice) = 0; while ($slice =~ /\G([^\n]*\n|[^\n]+\z)/gc) { $line_check->($1) }
      if ($err) { chomp $err; push @bad, $err; next }
      $r->{n} > $lastn or push @bad, "$k: commit log numbers do not increase"; $lastn = $r->{n}; $rec_last_seq = $r->{last_seq};
      if (defined $r->{identity}) {
        my $p = $progress{ $r->{identity} };
        my ($pg, $po) = $p ? @$p : (undef, undef);
        (defined $pg ? (defined $r->{base_generation} && $r->{base_generation} eq $pg && $r->{base_cursor} == $po) : !defined $r->{base_generation}) or push @bad, "$k: commit record $r->{n} starts from source progress that differs from the previous record's";
        my $raw = $checked_object->('raw', $r->{digest});
        $spool->('link', $_, "$k commit record $r->{n} known evidence") for known_ids($r);
        $first{ $r->{identity} } //= $r->{n};
        # Only a validated completion record can establish evidence loss.
        if ($repair && !$lost && (!defined $raw || $raw->{digest} ne $r->{digest})) {
          my $again = object_bytes('raw', substr($r->{digest},7));
          $lost = $r->{n} if !defined $again || 'sha256:'.sha256_hex($again) ne $r->{digest};
        }
        defined $raw && $raw->{digest} eq $r->{digest} && $raw->{bytes} == $r->{range}[1] - $r->{range}[0] or push @bad, "$k: commit record $r->{n} names raw evidence that is missing or of the wrong length";
        $progress{ $r->{identity} } = [$r->{generation}, $r->{cursor}];
      }
    }
    my $committed = $pos; my $beyond = 0; my $carry = '';
    while ((!$committed_only || $sealed) && (my $got = $read->(\$slice, 1 << 20)) > 0) {   # bytes beyond the last record (uncommitted), in blocks
      $beyond += $got; $slice = $carry . $slice; my $cut = rindex($slice, "\n"); $carry = substr($slice, $cut + 1); $slice = substr($slice, 0, $cut + 1);
      pos($slice) = 0; while ($slice =~ /\G([^\n]*\n)/gc) { $line_check->($1) }
    }
    $line_check->($carry) if length $carry;
    if ($beyond) { push @bad, "$k: $beyond bytes beyond the last completion record (an unrecovered write; a commit recovers it)" }
    elsif ($short) { push @bad, "$k: committed history is shorter than its completion record" }
    if (length $lastc && $lastc ne "\n") { push @bad, "$k: the last line has no newline" }
    if ($sealed) { $d->{count} == $n && $d->{terminal} eq $prev or push @bad, "$k: count or terminal hash differs from the inventory" }
  }
  my $prog = progress();
  my $spooled = 0;
  for my $b (map { sprintf '%02x', $_ } 0 .. 255) {
    my %seen;
    if (open my $f, '<', "$tmpd/id-$b") {
      while (<$f>) {
        chomp; my ($id, $where) = split /\t/;
        push @bad, "duplicate event id $id ($seen{$id} and $where)" if $seen{$id};
        $seen{$id} //= $where; $spooled++;
      }
      close $f or die_msg("verify scratch: $!");
    } elsif (!$!{ENOENT}) { die_msg("verify scratch: $!") }
    my $idx = at(0, ['ids'], sub { read_leaf("$b.idx") }) // '';
    my $fix = $repair && exists $repair->{$b};
    $fix || length($idx) % 65 == 0 or push @bad, "id index bucket $b has a torn tail";
    my %ix;
    for (my $i = 0; $i + 65 <= length $idx; $i += 65) {
      my $r = substr($idx, $i, 65);
      if ($r =~ /\A([0-9a-f]{64})\n\z/) { $ix{$1} = 1 }
      elsif (!$fix) { push @bad, "id index bucket $b is malformed"; last }
    }
    if ($fix) {
      # Never discard a valid but unexplained ID or infer an empty history.
      keys %seen or push @bad, "no committed events for malformed bucket $b";
      my $data = join('', map { "$_\n" } sort keys %seen);
      $replacement{$b} = sha256_hex($data);
      open my $out, '>:raw', "$tmpd/rebuild-$b" or die_msg("verify scratch: $!");
      print {$out} $data or die_msg("verify scratch: $!");
      close $out or die_msg("verify scratch: $!");
    } else {
      $ix{$_} or push @bad, "id index is missing committed event $_" for sort keys %seen;
    }
    # Extra ids may belong to the ignored torn final record. They grant no visibility or link targets;
    # committed ids must still be present, and malformed index entries remain errors.
    unless ($torn_open) { $seen{$_} or push @bad, "id index names $_, which is not a committed event" for sort keys %ix }
    if (open my $f, '<', "$tmpd/link-$b") { while (<$f>) { chomp; my ($id, $where) = split /\t/; push @bad, "link target $id does not exist ($where)" unless $seen{$id} } }
  }
  my %want; $want{ key8($_) } = $first{$_} for keys %first;
  for my $b (map { sprintf '%02x', $_ } 0 .. 255) {
    my $idx = at(0, ['sources'], sub { read_leaf("$b.idx") }) // '';
    length($idx) % 86 == 0 or push @bad, "source index bucket $b has a torn tail";
    for (my $i = 0; $i + 86 <= length $idx; $i += 86) {
      my $r = substr($idx, $i, 86);
      unless ($r =~ /\A([0-9a-f]{64}) ([0-9]{20})\n\z/) { push @bad, "source index bucket $b is malformed"; last }
      my ($h, $n) = ($1, 0 + $2);
      if (!exists $want{$h}) {
        next if $torn_open && $n > $lastn; # a source first appearing in the ignored final record
        push @bad, "source index names a source without completion records ($h)";
      }
      elsif (!defined $want{$h}) { push @bad, "source index names a source twice ($h)" }
      elsif ($want{$h} != $n) { push @bad, "source index gives the wrong first record for $h" }
      $want{$h} = undef;
    }
  }
  defined $want{$_} and push @bad, "source index is missing source $_" for sort keys %want;
  if ($lost && @bad) {
    my $archive = preserve_history($inv,$lost);
    return $archive if defined $archive;
  }
  if (@bad) { print STDERR "audit store: verify failed:\n", map { "  $_\n" } @bad; exit 1 }
  if ($repair) {
    $events == $spooled && is_int($prog->{indexed}) && $prog->{indexed} == $lastn &&
      is_int($inv->{last_n}) && $inv->{last_n} <= $lastn && is_int($inv->{last_seq}) && $inv->{last_seq} <= $seq
      or damaged('inconsistent audit progress during ID repair');
    alarm 0; # Finish durable writes once verification has succeeded.
    # Each replacement is individually durable. An interrupted repair can
    # replay the remaining buckets from the same verified completion records.
    for my $b (sort keys %replacement) {
      open my $in, '<:raw', "$tmpd/rebuild-$b" or die_msg("verify scratch: $!");
      my $data = do { local $/; <$in> };
      close $in or die_msg("verify scratch: $!");
      defined $data && sha256_hex($data) eq $replacement{$b} or die_msg("invalid repair scratch", 7);
      my $old = at(0, ['ids'], sub { read_leaf("$b.idx") });
      defined $old && sha256_hex($old) eq $repair->{$b} or damaged("ID bucket $b changed during verification");
      keep_aside("ids-$b.idx", $old);
      at(0, ['ids'], sub {
        write_atomic_leaf("$b.idx", $data, "ID bucket $b");
        (read_leaf("$b.idx") // '') eq $data or die_msg("cannot confirm repaired bucket $b", 7);
        return 1;
      }) or die_msg("cannot reach ID bucket $b", 7);
      delete $BUCKET{$b};
    }
    return;
  }
  print "verified $events events in " . scalar(keys %{ $inv->{days} }) . " segments (self-consistency against the store's own records)\n";
}
# progress: the collector's cursor source. For each identity on stdin (one per line, UTF-8), the latest completion
# record of that source, validated as for a receipt (source_progress), or nulls for a source with no history.
sub cmd_progress {
  my ($root) = @_;
  open_store($root, LOCK_EX); load_registry();
  my $inv = recover_all(inventory());
  binmode STDOUT;
  # Commit logs do not change during this loop (only cursor caches may be rebuilt), so their reads are shared.
  my %memo; my $orig = \&commit_log_lines;
  no warnings 'redefine'; local *commit_log_lines = sub { my ($k) = @_; my $m = $memo{$k} //= [$orig->($k)]; return @$m };
  while (my $line = <STDIN>) {
    chomp $line; next unless length $line;
    my $id = $line; utf8::decode($id) or do { print $jout->encode({ identity => undef, error => 'not UTF-8' }), "\n"; next };
    identity_field_ok($id) or do { print $jout->encode({ identity => $id, error => 'invalid identity' }), "\n"; next };
    my ($g, $o) = source_progress($inv, $id);
    my $out = { identity => $id, generation => $g, offset => $o, range => undef, digest => undef };
    if (defined $g) {
      my $c = read_cursor($id);
      my ($logs) = commit_log_lines($c->{key});
      my ($r) = grep { ref $_ eq 'HASH' && is_int($_->{n}) && $_->{n} == $c->{n} } @$logs;
      @$out{qw(range digest)} = ([@{ $r->{range} }], $r->{digest}) if $r;
    }
    print $jout->encode($out), "\n";
  }
}
sub cmd_status {
  my ($root) = @_; open_store($root, LOCK_SH); my $inv = inventory();
  my @d = sort { key_cmp($a, $b) } keys %{ $inv->{days} };
  printf "store %s: %d segments (%d sealed), open %s\n", $inv->{store_id}, scalar @d, scalar(grep { $inv->{days}{$_}{state} eq 'sealed' } @d), open_key($inv) // 'none';
}

# Internal collector lookup. Only completed captures of the exact native source/generation and
# session, preceding this read, can supply a tool name. No transcript or collector hint is authority.
sub cmd_codex_calls {
  my ($root) = @_;
  my $input = ''; while (length($input) <= 1048576) { my $n = sysread(STDIN, my $b, 65536); defined $n or die_msg('cannot read call lookup'); last unless $n; $input .= $b }
  length($input) <= 1048576 or die_msg('call lookup is too large', 2);
  my ($ok, $q) = decode_exact($input);
  $ok && ref $q eq 'HASH' && identity_field_ok($q->{identity}) && generation_ok($q->{generation}) && is_int($q->{before}) && $q->{before} >= 0 &&
    defined $q->{session_id} && !ref $q->{session_id} && $q->{session_id} =~ /\A[A-Za-z0-9_-]{1,128}\z/ &&
    ref $q->{call_ids} eq 'ARRAY' && @{ $q->{call_ids} } <= 10000 && !grep { !defined $_ || ref $_ || !/\A[A-Za-z0-9_-]{1,256}\z/ } @{ $q->{call_ids} }
    or die_msg('invalid call lookup', 2);
  open_store($root, LOCK_EX); load_registry(); my $inv = recover_all(inventory());
  # A cold lookup walks older captures. Share immutable segment reads while holding the store lock.
  my %logs_cache; my ($day_key, $day_data); my ($logs_orig, $day_orig) = (\&commit_log_lines, \&read_day_any);
  no warnings 'redefine';
  local *commit_log_lines = sub { my ($k) = @_; my $m = $logs_cache{$k} //= [$logs_orig->($k)]; return @$m };
  local *read_day_any = sub { my ($i, $k) = @_; if (!defined $day_key || $day_key ne $k) { $day_key = $k; $day_data = $day_orig->($i, $k) } return $day_data };
  my %wanted = map { ("codex-rollout:$q->{session_id}:$_" => $_) } @{ $q->{call_ids} }; my %found;
  my $before;
  while (keys %wanted) {
    my ($r, $k, $logs, $j) = find_source_record($inv, $q->{identity}, $before); last unless $r;
    validate_source_record($inv, $k, $logs, $j); $before = $r->{n};
    next unless $r->{capture_generation} eq $q->{generation} && $r->{range}[1] <= $q->{before};
    my $data = read_day_any($inv, $k); my $start = $j ? $logs->[$j - 1]{day_len} : 0;
    my (@events, %derived);
    for my $line (grep { length } split /\n/, substr($data, $start, $r->{day_len} - $start)) {
      my $e = dec($line, 'call evidence');
      eval {
        canon_bytes($e) eq $line or die "noncanonical call evidence\n";
        check_event($e); chain_hash($e->{prev}, $e) eq $e->{hash} or die "call evidence hash differs\n";
        if (my $blob = $e->{content}{blob}) {
          my $b = object_bytes('blobs', substr($blob, 7));
          defined $b && 'sha256:' . sha256_hex($b) eq $blob && length($b) == $e->{content}{bytes} or die "call evidence blob missing or changed\n";
          !defined $e->{content}{inline} || enc($e->{content}{inline}) eq preview($b) or die "call evidence preview differs\n";
        }
        1;
      } or damaged($@ =~ s/\n\z//r);
      next unless $e->{source}{kind} eq 'codex-rollout' && ($e->{session_id} // '') eq $q->{session_id};
      push @events, $e;
      if ($e->{kind} eq 'command' || $e->{kind} eq 'file-edit') { $derived{ $e->{links}{derived_from} } = $e->{kind} if defined $e->{links}{derived_from} }
    }
    for my $e (reverse @events) {
      next unless $e->{kind} eq 'tool-call' && defined $e->{links}{call_id} && exists $wanted{ $e->{links}{call_id} };
      my $call = delete $wanted{ $e->{links}{call_id} };
      $found{$call} = { tool => $e->{labels}{tool}, kind => $derived{ $e->{event_id} }, event_id => $e->{event_id} };
    }
  }
  print $jout->encode({ calls => \%found }), "\n";
}

# ---- participant vocabulary (agentchange S2d-2c) ----
# The boundary is one committed `vocabulary` event of the store's own source "store=<id>|component=vocabulary".
# Its seq divides the history: every native-source event after it carries ownership labels (SCHEMA.md §2).
# Ownership of a native source within one (home, project) is the labels of its FIRST committed post-boundary event
# in that scope, with that event's original roster_proof; nothing else (hints, today's roster) decides it.
sub vocab_identity { "store=$_[0]{store_id}|component=vocabulary" }
sub slice_events {   # the validated events a validated record commits
  my ($inv, $r, $k, $logs, $j) = @_;
  # Validation reads counters in string contexts; it gets its own decoding of the log so a scan's shared records
  # keep their exact JSON number types for the records validated after them.
  ($logs) = commit_log_lines($k); $r = $logs->[$j];
  validate_source_record($inv, $k, $logs, $j);
  my $data = read_day_any($inv, $k); my $start = $j ? $logs->[$j - 1]{day_len} : 0; my @out;
  for my $line (grep { length } split /\n/, substr($data, $start, $r->{day_len} - $start)) {
    my $e = dec($line, 'ownership evidence');
    eval { canon_bytes($e) eq $line or die "noncanonical evidence\n"; check_event($e); chain_hash($e->{prev}, $e) eq $e->{hash} or die "evidence hash differs\n"; 1 } or damaged($@ =~ s/\n\z//r);
    push @out, $e;
  }
  return @out;
}
# scan_source(INV, FROM, ID, AFTER_SEQ, CB): the completion records of source ID that end after AFTER_SEQ, in commit
# order from segment FROM on, each validated exactly as validate_source_record does, with its events validated, then
# CB->(record, [events]) (true stops). Linear: each segment's log is decoded once and its data read once; the base
# of each record is checked against the source's previous record carried forward (one backward lookup, for the
# first). Validation works on private copies, so shared records keep their exact JSON number types.
sub scan_source {
  my ($inv, $from, $id, $after, $cb) = @_;
  my ($prev, $started);
  for my $k (sort { key_cmp($a, $b) } keys %{ $inv->{days} }) {
    next if defined $from && key_cmp($k, $from) < 0;
    my ($logs) = commit_log_lines($k); my $data;
    for my $j (0 .. $#$logs) {
      my $x = $logs->[$j];
      next unless ref $x eq 'HASH' && defined $x->{identity} && !ref $x->{identity} && $x->{identity} eq $id && is_int($x->{last_seq}) && $x->{last_seq} > $after;
      my $r = Storable::dclone($x); my $pr = $j ? Storable::dclone($logs->[$j - 1]) : undef;
      unless ($started++) { my ($p) = find_source_record($inv, $id, $r->{n}); $prev = $p ? Storable::dclone($p) : undef }
      $data //= read_day_any($inv, $k) // damaged("the history of $k is missing");
      my @events;
      eval {
        check_record_shape($_, "a commit record of $k") for ($pr // ()), $r;
        check_record_slice($k, $r, $pr, $pr ? $pr->{last_seq} : prior_last_seq($inv, $k), $data, $inv->{store_id});
        id_known($_) or die_rec("commit record $r->{n} of $k names evidence that was never committed") for known_ids($r);
        my $raw = object_bytes('raw', substr($r->{digest}, 7));
        defined $raw && 'sha256:' . sha256_hex($raw) eq $r->{digest} && length($raw) == $r->{range}[1] - $r->{range}[0] or die_rec("commit record $r->{n} of $k names raw evidence that is missing or does not match");
        ($prev ? defined $r->{base_generation} && $r->{base_generation} eq $prev->{generation} && $r->{base_cursor} == $prev->{cursor} : !defined $r->{base_generation})
          or die_rec("commit record $r->{n} of $k starts from source progress that its source's history does not show");
        my $start = $pr ? $pr->{day_len} : 0;
        for my $line (grep { length } split /\n/, substr($data, $start, $r->{day_len} - $start)) {
          my $e = dec($line, 'ownership evidence');
          canon_bytes($e) eq $line or die "noncanonical evidence\n"; check_event($e); chain_hash($e->{prev}, $e) eq $e->{hash} or die "evidence hash differs\n";
          push @events, $e;
        }
        1;
      } or damaged($@ =~ s/\n\z//r);
      $prev = Storable::dclone($x);
      return 1 if $cb->($r, \@events);
    }
  }
  return 0;
}
sub find_boundary {   # → (the validated boundary event, its segment key), or ()
  my ($inv) = @_;
  my $id = vocab_identity($inv); my $first = source_first($id); return () unless defined $first;
  my ($r, $k, $logs, $j) = find_source_record($inv, $id, $first + 1); return () unless $r;
  for my $e (slice_events($inv, $r, $k, $logs, $j)) { return ($e, $k) if $e->{kind} eq 'vocabulary' }
  damaged('the vocabulary boundary source does not commit its boundary event');
}
sub cmd_vocabulary_boundary {
  my ($root) = @_;
  open_store($root, LOCK_EX); load_registry();
  my $result = repair_malformed_ids();
  if (defined $result && $result =~ m{^audit\.preserved-}) {
    exec 'perl', "$FindBin::RealBin/$FindBin::RealScript", 'vocabulary-boundary', $STORE or
    die_msg('cannot open recovered store',7);
  }
  my $inv = recover_all(inventory());
  my ($b) = find_boundary($inv);
  print $jout->encode($b ? { event_id => $b->{event_id}, seq => $b->{seq} } : { event_id => undef }), "\n";
}
sub cmd_ensure_vocabulary_boundary {   # synchronous and idempotent: the writer's lock serializes commits, the event id dedupes
  my ($root) = @_;
  my $self = "$FindBin::RealBin/$FindBin::RealScript";
  my $look = sub { my $o = `perl \Q$self\E vocabulary-boundary \Q$root\E`; $? and die_msg('cannot read the vocabulary boundary', 6); my $v = eval { $jout->decode($o) }; ref $v eq 'HASH' or damaged('boundary lookup'); return $v->{event_id} };
  my $id = $look->();
  unless (defined $id) {
    my $inv0 = do { hold_root($root); my $i = inventory(); $i };   # the store id only (no lock is taken here)
    my $cap = { source => { kind => 'store', identity => vocab_identity($inv0), generation => '0:0:0', coverage => 'producer-journal', format => undef, parser_version => 'store-vocab-1' },
      range => [0, 0], raw_b64 => '', events => [{ discriminator => 'participants-1', ts => undef, home => undef, project_id => undef, task_id => undef, launch_id => undef, session_id => undef,
        actor => 'mercury', role => undef, kind => 'vocabulary', labels => {}, summary => 'participant vocabulary boundary (participants-1)', text => '{"vocabulary":"participants-1"}', links => {}, flags => [] }] };
    my $pid = open(my $w, '|-') // die_msg('cannot start the writer', 7);
    if (!$pid) { open STDOUT, '>', '/dev/null'; exec 'perl', $self, 'commit', $root, '-'; exit 1 }
    print {$w} $jout->encode($cap), "\n"; close $w; $? and die_msg('the writer refused the vocabulary boundary (exit ' . ($? >> 8) . ')', 7);
    $id = $look->();
  }
  defined $id or damaged('the vocabulary boundary was committed but cannot be found');
  print "$id\n";
}
sub find_event_in_source {   # the validated event $eid committed by source $id after seq $after (from segment $from), or undef
  my ($inv, $from, $after, $id, $eid) = @_; my $found;
  scan_source($inv, $from, $id, $after, sub { my ($r, $evs) = @_; for (@$evs) { if ($_->{event_id} eq $eid) { $found = $_; return 1 } } return 0 });
  return $found;
}
sub cmd_source_owners {
  my ($root) = @_;
  my $in = do { local $/; <STDIN> // '' }; length($in) <= 4194304 or die_msg('owner lookup is too large', 2);
  my ($ok, $q) = decode_exact($in);
  $ok && ref $q eq 'HASH' && is_str($q->{home}) && is_str($q->{project_id}) && ref $q->{identities} eq 'ARRAY' && @{ $q->{identities} } <= 100000 &&
    !grep { !identity_field_ok($_) } @{ $q->{identities} } or die_msg('invalid owner lookup', 2);
  my $rid = defined $q->{roster_identity} ? $q->{roster_identity} : undef; !defined $rid || identity_field_ok($rid) or die_msg('invalid owner lookup', 2);
  open_store($root, LOCK_EX); load_registry(); my $inv = recover_all(inventory());
  my ($b, $bkey) = find_boundary($inv); my %out;
  my $owner_of = sub {   # the ownership a same-scope post-boundary event establishes, or undef when it is not in scope
    my ($id, $e) = @_;
    return undef unless $e->{seq} > $b->{seq} && ($e->{home} // '') eq $q->{home} && ($e->{project_id} // '') eq $q->{project_id};
    my $l = $e->{labels};
    return { event_id => $e->{event_id}, participant => undef, incarnation => undef, participant_evidence => 'unestablished', preempted => JSON::PP::true } unless defined $l->{participant_evidence};
    my $o = { event_id => $e->{event_id}, participant => $l->{participant}, incarnation => $l->{incarnation}, participant_evidence => $l->{participant_evidence}, roster_proof => $e->{links}{roster_proof} };
    if (defined $o->{participant}) {   # the original proof: a same-scope roster event committed earlier that knows the participant
      my $pf = defined $o->{roster_proof} && defined $rid ? find_event_in_source($inv, $bkey, $b->{seq}, $rid, $o->{roster_proof}) : undef;
      my $text = !$pf ? undef : $pf->{content}{complete_inline} ? enc($pf->{content}{inline} // '') : defined $pf->{content}{blob} ? object_bytes('blobs', substr($pf->{content}{blob}, 7)) : undef;
      my $r = defined $text ? eval { JSON::PP->new->decode($text) } : undef;
      $pf && $pf->{kind} eq 'roster' && $pf->{seq} < $e->{seq} && ($pf->{home} // '') eq $q->{home} && ($pf->{project_id} // '') eq $q->{project_id} &&
        ref $r eq 'HASH' && ref $r->{known} eq 'ARRAY' && grep { ref $_ eq 'HASH' && ($_->{participant} // '') eq $o->{participant} } @{ $r->{known} }
        or damaged("the ownership of $id names roster proof that does not establish $o->{participant}");
    }
    return $o;
  };
  if ($b) {
    # One forward pass from the boundary's segment: the FIRST same-scope post-boundary event of the source decides.
    # No derived pointer is consulted, so nothing but committed order can select the establishing event.
    for my $id (@{ $q->{identities} }) {
      next unless defined source_first($id);
      scan_source($inv, $bkey, $id, $b->{seq}, sub { my ($r, $evs) = @_;
        for my $e (@$evs) { my $o = $owner_of->($id, $e) or next; $out{$id} = $o; return 1 }
        return 0 });
    }
  }
  my @known = grep { /\A[0-9a-f]{64}\z/ && id_known($_) } @{ ref $q->{ids} eq 'ARRAY' ? $q->{ids} : [] };
  print $jout->encode({ boundary => ($b ? $b->{event_id} : undef), owners => \%out, known_ids => \@known }), "\n";
}

my $cmd = shift // '';
if ($cmd eq 'init' && @ARGV == 1) { cmd_init(@ARGV) }
elsif ($cmd eq 'commit' && @ARGV == 2) { cmd_commit(@ARGV) }
elsif ($cmd eq 'commit' && @ARGV == 4 && $ARGV[2] eq '--policy') { cmd_commit($ARGV[0], $ARGV[1], $ARGV[3]) }
elsif ($cmd eq 'seal' && @ARGV == 1) {
  open_store($ARGV[0], LOCK_EX); load_registry();
  my $inv = recover_all(inventory());
  my $k = open_key($inv); seal_key($inv, $k) if $k && key_day($k) lt day_of(now_epoch());
}
elsif ($cmd eq 'update-id-index' && @ARGV == 1) {
  hold_root($ARGV[0]);
  take_lock(LOCK_EX | LOCK_NB, 1);
  local $SIG{ALRM} = sub { die_msg('audit verification deferred to launch', 4) };
  alarm 15;
  load_registry();
  my $count = repair_malformed_ids();
  alarm 0;
  if ($count && $count =~ m{^audit\.preserved-}) { print "AUDIT gap: previous history preserved at $count\n" }
  elsif ($count) { print "AUDIT repaired $count ID index buckets, originals in recovered/\n" }
}
elsif ($cmd eq 'verify' && @ARGV == 1) { cmd_verify(@ARGV) }
elsif ($cmd eq 'verify-committed-fd' && @ARGV == 1 && $ARGV[0] =~ /\A[0-9]+\z/) { cmd_verify(undef, $ARGV[0]) }
elsif ($cmd eq 'creation-policy' && @ARGV == 1) { open_store($ARGV[0], LOCK_SH); print inventory()->{store_id}, '/', policy_now(), "\n" }
elsif ($cmd eq 'status' && @ARGV == 1) { cmd_status(@ARGV) }
elsif ($cmd eq 'progress' && @ARGV == 1) { cmd_progress(@ARGV) }
elsif ($cmd eq 'codex-calls' && @ARGV == 1) { cmd_codex_calls(@ARGV) }
elsif ($cmd eq 'vocabulary-boundary' && @ARGV == 1) { cmd_vocabulary_boundary(@ARGV) }
elsif ($cmd eq 'ensure-vocabulary-boundary' && @ARGV == 1) { cmd_ensure_vocabulary_boundary(@ARGV) }
elsif ($cmd eq 'source-owners' && @ARGV == 1) { cmd_source_owners(@ARGV) }
else { print STDERR "usage: store.pl init|commit|seal|verify|status|progress STORE [FILE|-]\n"; exit 2 }
