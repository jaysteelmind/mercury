#!/usr/bin/env perl
# 2026-10-04 — protocol_version: 1
# Mercury audit store, phase 1c-ii-a: the collector. One bounded pass over one bound project: enumerate its
# sources, ask the writer for each source's authoritative progress (store.pl progress), build captures within
# a byte and time budget (round robin, resumed at the next pass), and hand them to the single writer
# (store.pl commit). Nothing is ever uploaded. Specification: the "Phase 1c-ii plan" section (and its r1
# revision) of the audit-store 1c notes.
#   collect.pl --project COLLAB --store STORE [--budget BYTES] [--seconds N]
# Exit: 0 pass done (or nothing to do, or another pass of this project is running); 1 the store could not
# report progress or refused the commit (retried next pass, nothing advanced); 2 usage.
# PRIVATE I/O: the project directory and an explicitly configured inbox root are the authorized roots. Below
# them every component is entered one at a time, never through a link, and must belong to this account; every
# file is opened without following links and must be a regular file. A linked or foreign component is reported
# as unsafe health and is neither read nor written through.
# ONE PASS PER PROJECT: a pass holds <store>/.collect-<project hash>.lock for its whole progress/read/commit
# cycle; a second pass of the same project exits at once. Different projects run concurrently.
# Test hook (tests only): MERCURY_AUDIT_COLLECT_PAUSE=after-progress|after-read:READY:RELEASE pauses there.
use strict;
use warnings;
use Cwd ();
use Digest::SHA qw(sha256_hex);
use Fcntl qw(:flock O_RDONLY O_RDWR O_WRONLY O_CREAT O_EXCL O_NOFOLLOW O_NONBLOCK SEEK_SET);
use File::Temp ();
use FindBin;
use IO::Uncompress::Gunzip qw(gunzip);
use JSON::PP ();
use MIME::Base64 qw(encode_base64 decode_base64);
use POSIX qw(strftime);
use Time::HiRes ();
use Time::Local qw(timegm);
require "$FindBin::RealBin/audit.pl";
require "$FindBin::RealBin/codex.pl";

my %opt = (budget => 8 << 20, seconds => 10);
while (@ARGV) {
  my $a = shift;
  if ($a eq '--observe-only') { $opt{observe_only} = 1; next }
  if ($a =~ /\A--(project|store|budget|seconds|creation-policy)\z/ && @ARGV) { $opt{$1} = shift } else { print STDERR "usage: collect.pl --project COLLAB --store STORE [--budget BYTES] [--seconds N]\n"; exit 2 }
}
defined $opt{project} && defined $opt{store} or do { print STDERR "usage: collect.pl --project COLLAB --store STORE\n"; exit 2 };
my $STORE_PL = $ENV{MERCURY_AUDIT_STORE_PL} // "$FindBin::RealBin/store.pl";
my $LIBDIR = $FindBin::RealBin;
my $CHUNK = 1 << 20;   # at most this many bytes per capture
my $PARSER = 'collect-3-codex-2';
my $T0;
my $J = JSON::PP->new->utf8->canonical;
my $JR = JSON::PP->new->utf8;
my $O_DIRECTORY = eval { Fcntl::O_DIRECTORY() } // 0;
my %JKINDS = map { $_ => 1 } qw(mercury-wake mercury-dispatch queue baton presence lock launch resume check session-start);
sub pause_at { my ($p) = @_; my ($pt, $ready, $release) = split /:/, $ENV{MERCURY_AUDIT_COLLECT_PAUSE} // '', 3; return unless defined $release && $pt eq $p;
  if (open my $r, '>', $ready) { close $r } my $n = 0; while (!-e $release) { select undef, undef, undef, 0.02; last if ++$n > 3000 } }

# ---- the switches: an off audit collects nothing ----
exit(exists $opt{'creation-policy'} ? 9 : 0) if ($ENV{MERCURY_AUDIT} // '1') eq '0';
my $STORE = $opt{store};
exit(exists $opt{'creation-policy'} ? 9 : 0) if -e "$STORE/DISABLED" || -l "$STORE/DISABLED";   # while audit is off nothing is collected (the boundaries are recorded by the switch)
exit(exists $opt{'creation-policy'} ? 9 : 0) if -e "$STORE/ENABLING" || -l "$STORE/ENABLING";
system('perl', $STORE_PL, 'init', $STORE) == 0 or do { print STDERR "audit collect: the store is not usable\n"; exit 1 };

# ---- pinned roots ----
sub open_dir { my ($name) = @_; sysopen(my $d, $name, O_RDONLY | O_NOFOLLOW | $O_DIRECTORY) or return; my @s = stat $d; return @s && -d _ && $s[4] == $< ? ($d, @s) : () }
sub slurp_here { my ($leaf) = @_; sysopen(my $f, $leaf, O_RDONLY | O_NOFOLLOW | O_NONBLOCK) or return undef; my @s = stat $f; -f _ or return undef; local $/; binmode $f; my $d = <$f>; return $d // '' }
my ($STOREH, @STORE_ST) = open_dir($STORE); $STOREH or do { print STDERR "audit collect: the store is a link or not a folder\n"; exit 1 };
my $ROOTH; sysopen($ROOTH, $opt{project}, O_RDONLY | $O_DIRECTORY) or exit 0;   # the project root is the authorized root
my $COLLAB = Cwd::abs_path($opt{project}) // exit 0;
chdir $STOREH or exit 1;
my $STORE_ID = do { my $i = eval { $JR->decode(slurp_here('inventory.json') // '') }; ref $i eq 'HASH' ? $i->{store_id} : undef } // exit 1;
my ($HOME, $PROJECT) = $COLLAB =~ m{\A(.*)/projects/([^/]+)\z} ? ($1, $2) : ($COLLAB, (split m{/}, $COLLAB)[-1]);
my $PKEY = substr(sha256_hex(do { my $b = $COLLAB; utf8::encode($b); $b }), 0, 16);

# ---- this project is known to the store (every switch snapshots every known project, running or not) ----
{ chdir $STOREH; mkdir 'projects', 0700 unless lstat 'projects';
  my ($pd) = open_dir('projects');
  if ($pd && chdir $pd) { my @a = stat '.'; if (($a[2] & 07777) == 0700 && !lstat "$PKEY.json") {
    my $tmp = ".$PKEY.json.$$";
    if (sysopen(my $f, $tmp, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600)) { print {$f} $J->encode({ collab => $COLLAB, inbox => $ENV{MERCURY_INBOX_DIR} // '', codex_home => codex_home() }); close $f and rename $tmp, "$PKEY.json" or unlink $tmp }
  } }
}
# ---- one pass per project ----
my $LOCK;
{ chdir $STOREH or exit 1; sysopen($LOCK, ".collect-$PKEY.lock", O_RDWR | O_CREAT | O_NOFOLLOW, 0600) or exit 1;
  my @s = stat $LOCK; -f _ && $s[3] == 1 && $s[4] == $< && ($s[2] & 07777) == 0600 or exit 1;
  flock($LOCK, LOCK_EX | LOCK_NB) or do { print STDERR "audit register: another collection pass holds the project boundary; retry registration\n" if $opt{observe_only}; exit($opt{observe_only} ? 1 : 0) }; }

# A root is excluded if it is the store or lies anywhere beneath it: walk up from the root's own handle by "..",
# comparing each directory with the store's, until the filesystem root (descriptor-based; no path is resolved).
sub under_store {
  my ($rooth) = @_; chdir $rooth or return 1;
  for (1 .. 4096) { my @h = stat '.'; return 1 if !@h || ($h[0] == $STORE_ST[0] && $h[1] == $STORE_ST[1]); my @u = stat '..'; return 0 if !@u || ($u[0] == $h[0] && $u[1] == $h[1]); chdir '..' or return 1 }
  return 1;
}
# ---- pinned I/O below an authorized root ----
my @UNSAFE;   # unsafe conditions observed this pass
sub pin {   # pin(rooth, components) → 1 with the cwd there, 0 if a component is missing, undef (and an unsafe note) if unsafe
  my ($rooth, @c) = @_; chdir $rooth or return undef;
  my $path = '';
  for my $c (@c) {
    $path .= ($path eq '' ? '' : '/') . $c;
    my @l = lstat $c;
    return 0 if !@l && $!{ENOENT};
    if (!@l || -l _ || !-d _ || $l[4] != $<) { push @UNSAFE, "$path is a link, not a folder, or not owned by this account; it is not collected"; return undef }
    my ($d) = open_dir($c); $d or do { push @UNSAFE, "$path cannot be opened safely; it is not collected"; return undef };
    chdir $d or return undef;
  }
  return 1;
}
sub open_rel {   # (rooth, rel) → (status, fh, stat): ok | missing | unsafe
  my ($rooth, $rel) = @_; my @c = split m{/}, $rel; my $leaf = pop @c;
  my $p = pin($rooth, @c); return ('missing') if defined $p && !$p; return ('unsafe') unless $p;
  my @l = lstat $leaf; return ('missing') if !@l && $!{ENOENT};
  my $why = !@l ? 'cannot be inspected' : -l _ ? 'is a link' : !-f _ ? 'is not a regular file' : '';
  if ($why) { push @UNSAFE, "$rel $why; it is not collected"; return ('unsafe') }
  sysopen(my $f, $leaf, O_RDONLY | O_NOFOLLOW | O_NONBLOCK) or do { push @UNSAFE, "$rel cannot be opened (unreadable); it is not collected"; return ('unsafe') };
  my @s = Time::HiRes::stat($f); -f _ or do { push @UNSAFE, "$rel is not a regular file; it is not collected"; return ('unsafe') };
  return ('ok', $f, @s);
}
sub walk {   # regular files below rooth/rel (no links, never into the store), as relative paths
  my ($rooth, $rel, $out) = @_;
  my $p = pin($rooth, split m{/}, $rel); return unless $p;
  my @here = stat '.'; return if @here && $here[0] == $STORE_ST[0] && $here[1] == $STORE_ST[1];
  opendir(my $d, '.') or return; my @e = sort grep { !/\A\.\.?\z/ } readdir $d; closedir $d;
  my @sub;
  for my $e (@e) { my @l = lstat $e or next; next if -l _; if (-d _) { push @sub, $e } elsif (-f _) { push @$out, "$rel/$e" } }
  walk($rooth, "$rel/$_", $out) for @sub;
}
sub read_range {
  my ($fh, $from, $len) = @_; my $buf = ''; sysseek($fh, $from, SEEK_SET) or return undef;
  while (length($buf) < $len) { my $n = sysread($fh, my $part, $len - length $buf); return undef unless defined $n; last if $n == 0; $buf .= $part }
  return $buf;
}

# ---- the registry: only labels that apply to a kind, with values of the right type ----
my (%LTYPE, %LKINDS);
chdir $LIBDIR; for (split /\n/, slurp_here('registry.tsv') // '') {
  next if /\A#/ || !length; my ($type, $name, $vt, $applies) = split /\t/;
  next unless defined $applies && $type eq 'label';
  $LTYPE{$name} = $vt; $LKINDS{$name}{$_} = 1 for split /,/, $applies;
}
sub labels_for {
  my ($kind, %l) = @_; my %out;
  for my $k (sort keys %l) {
    my $t = $LTYPE{$k} or next; $LKINDS{$k}{'*'} || $LKINDS{$k}{$kind} or next;
    my $v = $l{$k}; next unless defined $v && !ref $v;
    if ($t eq 'integer') { next unless $v =~ /\A-?(?:0|[1-9][0-9]{0,17})\z/; $out{$k} = 0 + $v }
    elsif ($t =~ /\Aenum:(.*)\z/) { my %ok = map { $_ => 1 } split /\|/, $1; $out{$k} = $v if $ok{$v} }
    elsif ($t eq 'string') { $out{$k} = "$v" }
  }
  return \%out;
}
sub stamp { my ($t) = @_; return strftime('%Y-%m-%dT%H:%M:%S', gmtime int $t) . sprintf('.%03dZ', int(($t - int $t) * 1000)) }
sub textp { my ($b) = @_; my $t = $b; return utf8::decode($t) ? (text => $t) : (text_b64 => encode_base64($b, '')) }
sub summary { my ($b) = @_; my $t = $b; utf8::decode($t) or return 'binary bytes'; $t =~ s/[\x00-\x1f\x7f]+/ /g; return length($t) > 120 ? substr($t, 0, 117) . '...' : $t }
sub ev {
  my (%a) = @_;
  return { discriminator => $a{disc}, ts => $a{ts}, home => $HOME, project_id => $PROJECT, task_id => $a{task_id}, launch_id => $a{launch_id}, session_id => $a{session_id},
    actor => $a{actor} // 'mercury', role => undef, kind => $a{kind}, labels => labels_for($a{kind}, %{ $a{labels} || {} }), summary => $a{summary} // '',
    (defined $a{content} ? textp($a{content}) : ()), links => $a{links} || {}, flags => [] };
}

# ---- derived collector state: hints only, bound to this store ----
my $AUDIT_SAFE = defined pin($ROOTH, 'state', 'audit');   # missing is fine (created when needed)
my $STATE = {};
if ($AUDIT_SAFE && pin($ROOTH, 'state', 'audit')) {
  my @a = stat '.';
  if (($a[2] & 07777) == 0700) { $STATE = eval { $JR->decode(slurp_here('collector-state.json') // '') } // {} }
  else { $AUDIT_SAFE = 0; push @UNSAFE, 'state/audit is not a private (0700) folder; nothing in it is collected' }
}
$STATE = {} unless ref $STATE eq 'HASH' && ($STATE->{store_id} // '') eq $STORE_ID;   # hints of another store mean nothing here
$STATE->{store_id} = $STORE_ID;   # every part of the hints is checked for its shape; a malformed part is discarded
for (qw(snap stream unsafe defer)) { $STATE->{$_} = {} unless ref $STATE->{$_} eq 'HASH' }
for (keys %{ $STATE->{defer} }) { delete $STATE->{defer}{$_} unless ($STATE->{defer}{$_} // '') =~ /\A[0-9]{1,6}\z/ }
for my $t (qw(snap stream)) { for (keys %{ $STATE->{$t} }) { delete $STATE->{$t}{$_} unless ref $STATE->{$t}{$_} eq 'HASH' } }
for (qw(rr streak)) { $STATE->{$_} = 0 unless defined $STATE->{$_} && !ref $STATE->{$_} && $STATE->{$_} =~ /\A[0-9]{1,9}\z/ }

# ---- off intervals (Operator decision: what is written while audit is off is never collected) ----
sub epoch_of { my ($t) = @_; my @p = ($t // '') =~ /\A(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(?:\.(\d{3}))?Z\z/ or return undef; my $e = eval { timegm($p[5], $p[4], $p[3], $p[2], $p[1] - 1, $p[0]) }; return defined $e ? $e + ($p[6] // 0) / 1000 : undef }
# Boundary marks of this project, in time order (the boundary contract, 1c-ii-b r2): a switch records a boundary
# snapshot of every known project (disable opens an off interval, enable closes it); a coordinator running while audit
# is off records its own at start and stop (state/audit/off.ndjson). Only complete, newline-terminated lines of the
# exact record form count, the same rule as the switch command (a torn tail is damaged evidence, never a boundary).
require "$LIBDIR/boundary.pl";
my (@MARKS, $POLICY, %POLICY_COUNTS);
sub snapshot_ok { my ($s) = @_; return ref $s eq 'HASH' && ref $s->{streams} eq 'HASH' && ref $s->{files} eq 'HASH' }
sub complete_lines { my ($d) = @_; $d //= ''; my $c = substr($d, 0, rindex($d, "\n") + 1); return ($c, grep { length } split /\n/, $c) }
sub switch_record {   # a complete switch-history line → its record, or undef
  my ($line) = @_; my $r = eval { $JR->decode($line) };
  return undef unless ref $r eq 'HASH' && !grep({ !/\A(?:action|pid|ts|projects|boundary)\z/ } keys %$r);
  return undef unless defined $r->{action} && !ref $r->{action} && $r->{action} =~ /\A(?:enable|disable)\z/ && defined $r->{pid} && !ref $r->{pid} && $r->{pid} =~ /\A[0-9]+\z/;
  return undef unless defined $r->{ts} && !ref $r->{ts} && $r->{ts} =~ /\A\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{3})?Z\z/;
  my $ts = $r->{ts} =~ /\.\d{3}Z\z/ ? $r->{ts} : ($r->{ts} =~ s/Z\z/.000Z/r); return undef unless real_time($ts);
  return undef if exists $r->{projects} && ref $r->{projects} ne 'HASH';
  return undef if exists $r->{boundary} && (($r->{action} // '') ne 'enable' || ($r->{boundary} // '') ne 'after-enable');
  $r->{ts_ms} = $ts; return $r;
}
sub this_project { my ($pp) = @_; return undef unless ref $pp eq 'HASH'; for my $k (keys %$pp) { my $r = Cwd::abs_path($k) // $k; return $pp->{$k} if $r eq $COLLAB && snapshot_ok($pp->{$k}) } return undef }
{ chdir $STOREH; my $raw = slurp_here('switches.ndjson') // ''; my ($complete, @lines) = complete_lines($raw);
  $POLICY = sha256_hex($complete) . ':enabled';   # the writer refuses the commit if this changed meanwhile (B1)
  # A durable observation's guarded policy identifies exactly which switch records preceded it.
  # This orders an observation before a later disable without trusting wall-clock timestamps.
  my $prefix = Digest::SHA->new(256); my $count = 0;
  $POLICY_COUNTS{$prefix->clone->hexdigest . ':enabled'} = 0;
  for my $line ($complete =~ /([^\n]*\n)/g) {
    $prefix->add($line); ++$count if $line ne "\n";
    $POLICY_COUNTS{$prefix->clone->hexdigest . ':enabled'} = $count;
  }
  for my $i (0 .. $#lines) {
    my $r = switch_record($lines[$i]) or next;
    if (($r->{boundary} // '') eq 'after-enable') {
      my $key = sha256_hex($lines[$i]); my ($ok, $f) = open_rel($STOREH, "enable-boundaries/$key.json");
      my $end = $ok eq 'ok' ? eval { local $/; $JR->decode(<$f>) } : undef;
      if (ref $end ne 'HASH' || ($end->{switch} // '') ne $key || ref $end->{projects} ne 'HASH') {
        # A later disable cancels an incomplete enable. Keep the original off interval open until
        # a valid closing boundary; never let an interrupted action strand collection forever.
        # Damaged/missing evidence is retained, and the uncertain interval is skipped conservatively.
        my $cancelled = grep { my $later = switch_record($_); $later && $later->{action} eq 'disable' } @lines[$i + 1 .. $#lines];
        if ($cancelled) { push @UNSAFE, "an incomplete audit enable at $r->{ts} was cancelled; its off interval is kept open"; next }
        print STDERR "audit collect: enable boundary is incomplete; retry mercury audit enable\n"; fail_pass("enable boundary is incomplete; retry mercury audit enable");
      }
      $r->{projects} = $end->{projects};
    }
    my $snapshot = this_project($r->{projects});
    # Unknown projects have no proven pre-disable backlog. An empty start keeps every existing byte
    # excluded through a real enable snapshot, or a durable first observation if the project was unseen.
    # This also dominates a later coordinator start mark taken while the global switch was already off.
    $snapshot //= { streams => {}, files => {} } if $r->{action} eq 'disable';
    my $t = epoch_of($r->{ts_ms}); push @MARKS, [$t, $r->{action} eq 'disable' ? 'start' : 'end', $snapshot, "the audit $r->{action} at $r->{ts}", "global", undef, "switch:$i"];
  }
}

# This internal attestation comes only from Mercury's successful creation/publication path. The token
# was read before construction; the store writer checks the same policy again at commit. No persisted
# empty boundary is trusted if a switch occurred while staging or publication was in flight.
exit 9 if exists $opt{'creation-policy'} && $opt{'creation-policy'} ne "$STORE_ID/$POLICY";

# ---- sources ----
my @SRC;
sub stream { my ($rel, $skind, $cov, $parser, %x) = @_; push @SRC, { id => "home=$COLLAB|stream=$rel", root => $ROOTH, rel => $rel, skind => $skind, coverage => $cov, parser => $parser, mode => 'stream', %x } }
if ($AUDIT_SAFE) {
  stream('state/audit/journal.ndjson', 'mercury-journal', 'producer-journal', 'journal');
  stream('state/audit/journal-failures', 'mercury-journal', 'producer-journal', 'failures');
  stream('state/audit/off.ndjson', 'mercury-journal', 'producer-journal', 'offlog');
}
stream('state/live/dispatch.log', 'dispatch-log', 'append-stream', 'dispatch');
stream('state/live/panes.log', 'panes-log', 'append-stream', 'panes');
{ my @f; walk($ROOTH, 'state/plans', \@f); stream($_, 'plan-log', 'append-stream', 'plan') for grep { m{\Astate/plans/[^/]+\.events\.log\z} } @f }
{ my @f; walk($ROOTH, 'log', \@f); for (grep { m{\Alog/handoff\.[^/]+\.md\z} } @f) { my ($agent) = m{handoff\.([^/]+)\.md\z}; stream($_, 'collab-snapshot', 'append-stream', 'handoff', agent => $agent) } }
push @SRC, { id => "store=$STORE_ID|stream=switches.ndjson", root => $STOREH, rel => 'switches.ndjson', skind => 'store', coverage => 'producer-journal', parser => 'switches', mode => 'stream' };
# the inbox: the project's own, or an explicitly configured root (separately authorized; pinned below it)
my ($INBOXH, $INBOX_REL);
if (defined $ENV{MERCURY_INBOX_DIR}) { $INBOX_REL = ''; sysopen($INBOXH, $ENV{MERCURY_INBOX_DIR}, O_RDONLY | $O_DIRECTORY) or undef $INBOXH }
else { $INBOXH = $ROOTH; $INBOX_REL = 'state/inbox' }
undef $INBOXH if $INBOXH && $INBOX_REL eq '' && under_store($INBOXH);   # never the store or its exports
if ($INBOXH) {
  my @f;
  if ($INBOX_REL eq '') { chdir $INBOXH; if (opendir(my $d, '.')) { my @a = sort grep { !/\A\./ } readdir $d; closedir $d; for my $a (@a) { chdir $INBOXH; my @l = lstat $a; next if !@l || -l _ || !-d _; walk($INBOXH, $a, \@f) } } }
  else { walk($INBOXH, $INBOX_REL, \@f) }
  for my $rel (@f) {
    my ($agent, $b) = $rel =~ m{([^/]+)/([^/]+\.md)\z} or next; next if $b =~ /\A\./;
    push @SRC, { id => "home=$COLLAB|inbox=$agent/$b", root => $INBOXH, rel => $rel, skind => 'mercury-inbox', coverage => 'immutable-record', parser => 'inbox', mode => 'record', agent => $agent };
  }
}
{ my @f; for my $rel ('HANDOFF.md', 'project.md') { my ($st) = open_rel($ROOTH, $rel); push @f, $rel if $st eq 'ok' } walk($ROOTH, $_, \@f) for qw(reviews notes state/presence locks);
  for my $rel (@f) {
    my $kind = $rel eq 'HANDOFF.md' ? 'baton' : $rel =~ m{\Areviews/} ? 'review' : $rel =~ m{\Astate/presence/} ? 'presence' : $rel =~ m{\Alocks/} ? 'lock' : 'file-snapshot';
    push @SRC, { id => "home=$COLLAB|snapshot=$rel", root => $ROOTH, rel => $rel, skind => 'collab-snapshot', coverage => 'observed-snapshot', parser => 'snapshot', mode => 'snapshot', kind => $kind };
  }
}
# Claude Code transcripts (phase 2): only this project's folders (boundary.pl claude_dirs), read-only, never written;
# each folder is an authorized root, and below it nothing is followed through a link.
my %CLAUDE_BIND;   # session id → [binding, evidence, launch id]
my %LEDGER_AGENTS;   # session id → { participant named by a ledger row → 1 } (agentchange S2d-2c ownership evidence)
{ my %ledger;
  if (pin($ROOTH, 'state')) { for (split /\n/, slurp_here('conversations.tsv') // '') { next if /\A#/; my ($nid, $agent, undef, undef, $launch) = split /\t/; next unless defined $nid && length $nid; $LEDGER_AGENTS{$nid}{$agent} = 1 if defined $agent && length $agent; $ledger{$nid} = $launch if defined $launch && ($agent // '') eq 'claude-code' } }
  my %paths = map { $_ => 1 } claude_project_paths($COLLAB);
  for my $cd (claude_dirs($COLLAB)) {
    my ($name, $path) = @$cd; my $dh; sysopen($dh, $path, O_RDONLY | $O_DIRECTORY) or next;
    my @st = stat $dh; next unless @st && $st[4] == $< && !under_store($dh);
    chdir $dh or next; opendir(my $d, '.') or next; my @f = sort grep { /\A[^.][^\/]*\.jsonl\z/ } readdir $d; closedir $d;
    for my $f (@f) {
      my ($sid) = $f =~ /\A(.+)\.jsonl\z/;
      my ($ok, $fh) = open_rel($dh, $f); next unless $ok eq 'ok';
      unless ($CLAUDE_BIND{$sid}) {
        if (defined $ledger{$sid}) { $CLAUDE_BIND{$sid} = ['exact', 'state/conversations.tsv records this session', $ledger{$sid}] }
        else {
          my $head = read_range($fh, 0, 65536) // ''; my $cwd;
          for my $l (split /\n/, $head) { my $r = eval { JSON::PP->new->decode($l) }; if (ref $r eq 'HASH' && defined $r->{cwd} && !ref $r->{cwd}) { $cwd = $r->{cwd}; last } }
          $CLAUDE_BIND{$sid} = defined $cwd && $paths{$cwd} ? ['heuristic', "the session works in $cwd", undef] : ['unmatched', 'no ledger entry; working directory ' . ($cwd // 'unknown') . ' is not this project', undef];
        }
      }
      push @SRC, { id => "claude=$name|session=$sid", root => $dh, rel => $f, ivkey => "claude=$name/$f", skind => 'claude-jsonl', coverage => 'append-stream', parser => 'claude', mode => 'stream', session => $sid };
    }
  }
}
codex_rollouts($COLLAB, $STORE, sub {
  my ($s) = @_;
  if ($s->{binding}{status} eq 'pending') { push @UNSAFE, "Codex $s->{rel}: opening header incomplete, unsupported, or larger than 64 KiB; deferred"; return }
  return unless $s->{binding}{status} eq 'match';
  push @SRC, { %$s, id => "home=$COLLAB|codex=" . codex_home() . "/sessions/$s->{rel}", ivkey => "codex=$s->{rel}",
    skind => 'codex-rollout', coverage => 'append-stream', parser => 'codex', mode => 'stream' };
});
# ---- participant ownership (agentchange S2d-2c; SCHEMA.md §2) ----
# Before the store's vocabulary boundary collection is unchanged (v1), except that a source whose own evidence names
# a non-default participant is deferred, never attributed under v1 rules. After it, every event of a native source
# (Claude transcript, Codex rollout) or handoff shard carries the source's ownership: the committed ownership of its
# first post-boundary event in this (home, project), or — for a source with none — first admission against the
# project's roster, proven by a committed roster event (roster_proof). Hints never decide ownership.
my %LEGACY = (codex => 'codex', claude => 'claude-code');   # each kind's historic compatibility participant
my $DEFER_MAX = 30;   # passes a new source waits for a readable roster before it is admitted unestablished (terminal)
sub store_query {
  my ($cmd, $q) = @_;
  my $in = File::Temp->new(UNLINK => 1); binmode $in; print {$in} $J->encode($q); close $in or return undef;
  my $pid = open(my $kid, '-|') // return undef;
  if (!$pid) { open STDIN, '<', $in->filename or exit 1; open STDERR, '>', '/dev/null'; exec 'perl', $STORE_PL, $cmd, $STORE; exit 1 }
  local $/; my $out = <$kid>; close $kid; return undef if $?;
  my $v = eval { $JR->decode($out // '') }; return ref $v eq 'HASH' ? $v : undef;
}
my $ROSTER_ID = "home=$COLLAB|roster=state/team.json";
# Committed ownership is authoritative metadata, read once for every enumerated owned source before the reading
# budget starts: each writer query opens and recovers the whole store, so one query per captured source (seconds each
# on a large store) would otherwise exhaust the pass before later sources, and a single pass could miss them.
# r2 (R3): the lookup is batched within the writer's input contract (store.pl source-owners: at most 4 MiB and 100,000
# identities per request) and the ownership maps are merged; no enumerated source is dropped. A failed batch fails the
# lookup as a whole. MERCURY_AUDIT_OWNER_BATCH_IDS (tests only) lowers the per-request identity count.
my %OWN_ASKED = map { $_->{id} => 1 } grep { owned_kind($_) } @SRC;
sub owners_query {
  my (@ids) = @_;
  my $max_ids = ($ENV{MERCURY_AUDIT_OWNER_BATCH_IDS} // '') =~ /\A[1-9][0-9]{0,5}\z/ ? $ENV{MERCURY_AUDIT_OWNER_BATCH_IDS} : 50000;
  $max_ids = 50000 if $max_ids > 50000;
  my $max_bytes = 3500000;   # under the writer's 4,194,304-byte cap, leaving room for the fixed fields
  my $base = { home => $HOME, project_id => $PROJECT, roster_identity => $ROSTER_ID };
  my $fixed = length($J->encode({ %$base, identities => [] }));
  my (@batches, @cur); my $bytes = $fixed;
  for my $id (@ids) {
    my $n = length($J->encode([$id])) - 1;   # the encoded identity plus its separator
    if (@cur && (@cur >= $max_ids || $bytes + $n > $max_bytes)) { push @batches, [@cur]; @cur = (); $bytes = $fixed }
    push @cur, $id; $bytes += $n;
  }
  push @batches, [@cur];   # always at least one request (it also reports the boundary)
  my $out;
  for my $b (@batches) {
    my $r = store_query('source-owners', { %$base, identities => $b }) // return undef;
    if (!$out) { $out = { %$r, owners => { %{ $r->{owners} // {} } } } }
    else {
      return undef unless ($r->{boundary} // '') eq ($out->{boundary} // '');   # the store changed between batches: retry the pass
      $out->{owners}{$_} = $r->{owners}{$_} for keys %{ $r->{owners} // {} };
    }
  }
  return $out;
}
my $OWN0 = owners_query(sort keys %OWN_ASKED) // fail_pass('cannot read the store vocabulary boundary');
my $BOUNDARY = $OWN0->{boundary};
sub read_roster {   # the project's roster in force (team.json, or the provisional bootstrap roster), or undef
  my $pid = open(my $kid, '-|');
  if (defined $pid && !$pid) { open STDERR, '>', '/dev/null'; exec 'perl', "$LIBDIR/../team.pl", $COLLAB, $PROJECT, 'roster'; exit 1 }
  return defined $pid ? do { local $/; my $o = <$kid>; close $kid; $? ? undef : eval { $JR->decode($o // '') } } : undef;
}
# agentchange S2d-4 (plan r2 R2, C): every collection entry (the CLI collect, a direct collect.pl, the observe-only
# register/created routes) first ensures the boundary for a project whose roster has entered strict binding, so no
# bound source is ever collected without it. Writer-serialized and idempotent; if it cannot be established, this
# project's pass is refused (named), never collected without it.
# r2 (R1): only a SUCCESSFUL roster read without `binding` proves a not-yet-activated project. An unreadable or invalid
# roster leaves activation unknown: the pass is refused before any content is admitted (never collected under the
# pre-boundary rules), and retried once the team state is readable again.
if (!defined $BOUNDARY) {
  my $r0 = read_roster();
  ref $r0 eq 'HASH' && ref $r0->{seats} eq 'HASH'
    or fail_pass('cannot establish whether this project is activated (its roster cannot be read); nothing was collected - repair the team state and retry');
  if (ref $r0->{binding} eq 'HASH') {
    my $pid = fork() // fail_pass('cannot establish the vocabulary boundary for this activated project');
    if (!$pid) { open STDOUT, '>', '/dev/null'; open STDERR, '>', '/dev/null'; exec 'perl', $STORE_PL, 'ensure-vocabulary-boundary', $STORE; exit 1 }
    waitpid($pid, 0); $? == 0 or fail_pass('cannot establish the vocabulary boundary for this activated project');
    $OWN0 = owners_query(sort keys %OWN_ASKED) // fail_pass('cannot read the store vocabulary boundary');
    $BOUNDARY = $OWN0->{boundary};
    defined $BOUNDARY or fail_pass('the vocabulary boundary for this activated project was not found after it was established');
  }
}
$PARSER = 'collect-4-participants-1' if defined $BOUNDARY;
my ($ROSTER, $ROSTER_NEEDED);   # ROSTER_NEEDED: this pass admitted a source against the current roster
if (defined $BOUNDARY) {
  my $r = read_roster();
  if (ref $r eq 'HASH' && ref $r->{known} eq 'ARRAY' && ref $r->{seats} eq 'HASH') {
    my %k = map { ($_->{participant} => $_->{kind}) } grep { ref $_ eq 'HASH' && defined $_->{participant} && defined $_->{kind} } @{ $r->{known} };
    my $obs = { roster_revision => $r->{roster_revision}, known => [map { { participant => $_->{participant}, kind => $_->{kind} } } @{ $r->{known} }],
      active => { map { my $x = $r->{seats}{$_}; ($_ => { participant => $x->{participant}, kind => $x->{kind}, incarnation => $x->{incarnation} }) } qw(left right) } };
    my $content = $J->encode($obs); my $disc = 'roster=' . sha256_hex($content);
    $ROSTER = { known => \%k, content => $content, disc => $disc, id => event_id($ROSTER_ID, '0:0:0', 0, 0, 'sha256:' . sha256_hex(''), $disc),
      # A roster that has never entered strict binding predates activation for this project: only then may a
      # Claude session without a ledger row be the historic participant's (r2 §3).
      activated => (ref $r->{binding} eq 'HASH' ? 1 : 0) };
  }
}
sub owned_kind { my ($s) = @_; return $s->{parser} eq 'claude' ? 'claude' : $s->{parser} eq 'codex' ? 'codex' : $s->{parser} eq 'handoff' ? '*' : undef }
sub first_admission {   # → (participant, evidence, incarnation) from the source's own evidence, or () when none is established
  my ($s) = @_;
  if ($s->{parser} eq 'codex') { my $b = $s->{binding} || {}; return defined $b->{participant} ? ($b->{participant}, 'binding', $b->{incarnation}) : ($LEGACY{codex}, 'legacy-default', undef) }
  if ($s->{parser} eq 'claude') {
    my @a = sort keys %{ $LEDGER_AGENTS{ $s->{session} } || {} };
    return ($a[0], 'ledger', undef) if @a == 1;
    return () if @a > 1;
    return $ROSTER->{activated} ? () : ($LEGACY{claude}, 'legacy-default', undef);
  }
  return ($s->{agent}, 'shard', undef) if $s->{parser} eq 'handoff';
  return ();
}
my %OWNER;
sub owner_of {   # → undef (v1: before the boundary), 'defer', or the ownership hash
  my ($s) = @_;
  my $kind = owned_kind($s) // return undef;
  return $OWNER{ $s->{id} } if exists $OWNER{ $s->{id} };
  unless (defined $BOUNDARY) {   # v1, but never v1 attribution of a non-default participant's own evidence
    my $nondefault = $s->{parser} eq 'codex' ? defined $s->{binding}{participant} && $s->{binding}{participant} ne $LEGACY{codex}
                   : $s->{parser} eq 'claude' ? scalar(grep { $_ ne $LEGACY{claude} } keys %{ $LEDGER_AGENTS{ $s->{session} } || {} }) : 0;
    return $OWNER{ $s->{id} } = $nondefault ? 'defer' : undef;
  }
  my $o = $OWN_ASKED{ $s->{id} } ? $OWN0 : store_query('source-owners', { home => $HOME, project_id => $PROJECT, identities => [$s->{id}], roster_identity => $ROSTER_ID }) // fail_pass('cannot read committed source ownership');
  if (my $c = $o->{owners}{ $s->{id} }) { delete $STATE->{defer}{ $s->{id} }; return $OWNER{ $s->{id} } = $c }
  unless ($ROSTER) {
    return $OWNER{ $s->{id} } = 'defer' if ++$STATE->{defer}{ $s->{id} } <= $DEFER_MAX;
    delete $STATE->{defer}{ $s->{id} }; return $OWNER{ $s->{id} } = { participant => undef, participant_evidence => 'unestablished' };
  }
  delete $STATE->{defer}{ $s->{id} };
  my ($who, $how, $inc) = first_admission($s);
  if (defined $who && defined $ROSTER->{known}{$who} && ($kind eq '*' || $ROSTER->{known}{$who} eq $kind)) {
    $ROSTER_NEEDED = 1;
    return $OWNER{ $s->{id} } = { participant => $who, incarnation => $inc, participant_evidence => $how, roster_proof => $ROSTER->{id} };
  }
  return $OWNER{ $s->{id} } = { participant => undef, participant_evidence => 'unestablished' };
}
sub apply_owner {   # actors keep their meanings; only agent-authored events take the owner (or unknown)
  my ($s, $o, $e) = @_;
  $e->{labels}{participant_evidence} = $o->{participant_evidence};
  if (defined $o->{participant}) { $e->{labels}{participant} = $o->{participant}; $e->{links}{roster_proof} = $o->{roster_proof} }
  $e->{labels}{incarnation} = 0 + $o->{incarnation} if defined $o->{incarnation} && defined $o->{participant};
  my $agent = $s->{parser} eq 'handoff' ? 1 : ($e->{actor} // '') =~ /\A(?:claude-code|codex)\z/;
  $e->{actor} = $o->{participant} // 'unknown' if $agent;
  if ($e->{kind} eq 'mercury-wake') { if (defined $o->{participant}) { $e->{labels}{wake_target} = $o->{participant} } else { delete $e->{labels}{wake_target} } }
}

my %WAKE;   # content digests of Mercury's own deliveries (state/audit/wake-digests, written by the journal)
if ($AUDIT_SAFE && pin($ROOTH, 'state', 'audit')) { $WAKE{$_} = 1 for grep { /\A[0-9a-f]{64}\z/ } split /\n/, slurp_here('wake-digests') // '' }
# streams this project has committed before (kept in the store itself), so a vanished one is noticed
my $KNOWN_ID = "home=$COLLAB|component=collector|known-streams";
sub cond_id { my ($text) = @_; my $b = $text; utf8::encode($b); return "home=$COLLAB|component=collector|condition=" . substr(sha256_hex($b), 0, 16) }

# ---- authoritative progress from the writer ----
sub progress_all {   # the identities go through a private temporary file, so neither pipe can fill and block
  my (@ids) = @_; my %p;
  my $in = File::Temp->new(UNLINK => 1); binmode $in;
  for (@ids) { my $b = $_; utf8::encode($b); print {$in} "$b\n" }
  close $in or return undef;
  my $pid = open(my $kid, '-|') // return undef;
  if (!$pid) { open STDIN, '<', $in->filename or exit 1; exec 'perl', $STORE_PL, 'progress', $STORE; exit 1 }
  local $/; my $out = <$kid>; close $kid;
  return undef if $?;
  for (split /\n/, $out // '') { my $row = eval { $JR->decode($_) } or next; $p{ $row->{identity} } = $row if defined $row->{identity} }
  return \%p;
}
sub raw_object {   # an immutable, content-addressed raw object of this store (read-only)
  my ($digest) = @_; my ($hex) = ($digest // '') =~ /\Asha256:([0-9a-f]{64})\z/ or return undef;
  my $p = pin($STOREH, 'raw', 'sha256', substr($hex, 0, 2)); return undef unless $p;
  my $gz = slurp_here("$hex.gz") // return undef;
  my $out; gunzip(\$gz => \$out) or return undef; return sha256_hex($out) eq $hex ? $out : undef;
}
sub save_state {   # derived hints and status; private, atomic, through the pinned project root only
  return if exists $opt{'creation-policy'} && !$STATE->{streak};   # a successful creation receipt lives in the store, not the neutral new collab
  return unless $AUDIT_SAFE;
  chdir $ROOTH or return;
  for my $c ('state', 'audit') { mkdir $c, 0700 unless lstat $c; my ($d) = open_dir($c); $d or return; chdir $d or return }
  my @a = stat '.'; return unless ($a[2] & 07777) == 0700;
  my $tmp = ".collector-state.$$";
  sysopen(my $f, $tmp, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600) or return;
  print {$f} $J->encode($STATE); close $f or do { unlink $tmp; return };
  rename $tmp, 'collector-state.json' or unlink $tmp;
}
sub fail_pass { my ($why) = @_; print STDERR "audit register: $why; retry registration\n" if $opt{observe_only}; $STATE->{streak}++; $STATE->{last_error} = $why; save_state(); exit 1 }
if ($AUDIT_SAFE && pin($ROOTH, 'state', 'audit')) {
  my ($complete, @lines) = complete_lines(slurp_here('off.ndjson'));
  my $off_row = -1;
  for (@lines) {
    ++$off_row;
    my $r = eval { $JR->decode($_) };
    next unless ref $r eq 'HASH' && !grep({ !/\A(?:action|launch_id|snapshot|ts|scope)\z/ } keys %$r) && defined $r->{action} && !ref $r->{action} && $r->{action} =~ /\A(?:start|stop|created)\z/;
    next unless defined $r->{ts} && !ref $r->{ts} && real_time($r->{ts}) && snapshot_ok($r->{snapshot});
    next if exists $r->{scope} && (!defined $r->{scope} || ref $r->{scope} || $r->{scope} !~ /\A(?:global|launch)\z/);
    # Global start/stop marks describe coordinator activity, not a change to the global switch.
    next if ($r->{scope} // '') eq 'global';
    my $l = defined $r->{launch_id} && !ref $r->{launch_id} ? $r->{launch_id} : '';
    if ($r->{action} eq 'created') {
      my $t = epoch_of($r->{ts}); my $scope = "creation=$l:$r->{ts}";
      push @MARKS, [$t, 'start', {streams => {}, files => {}}, 'project construction overlapped audit off or has uncertain audit state', $scope],
                   [$t, 'end', $r->{snapshot}, 'project construction ended', $scope, undef, "offmark:$off_row"];
      next;
    }
    push @MARKS, [epoch_of($r->{ts}), $r->{action} eq 'start' ? 'start' : 'end', $r->{snapshot}, "the launch $l ran while audit was off", "launch=$l", !exists $r->{scope}, "offmark:$off_row"];
  }
}
# Each authority closes only its own intervals. File order, rather than timestamp sorting, also
# preserves a start/stop pair in the same millisecond. Union their exclusions below; a global enable
# cannot close an environment-off launch, and a coordinator stop can never close a global disable.
my @START_IDS = map { open_id($_) } grep { $_->[1] eq 'start' } @MARKS;
my $PROG = progress_all((map { $_->{id} } @SRC), $KNOWN_ID, @START_IDS, map { "$_:project-tree-v2" } @START_IDS)
  // fail_pass('the store could not report progress (busy or unusable)');
pause_at('after-progress');
sub observed_before_disable {
  my ($start, $next) = @_; return unless $next->[4] eq 'global';
  my ($row) = ($next->[6] // '') =~ /\Aswitch:(\d+)\z/; return unless defined $row;
  my $id = open_id($start); my $raw = raw_object(($PROG->{$id} // {})->{digest});
  my $m = defined $raw ? eval { $JR->decode($raw) } : undef;
  return unless ref $m eq 'HASH' && snapshot_ok($m->{snapshot});
  if (exists $m->{creation_policy} && ($m->{creation_scope} // '') ne 'project-tree') {
    # An old unscoped claim alone cannot close the independent-source interval.
    $raw = raw_object(($PROG->{"$id:project-tree-v2"} // {})->{digest});
    $m = defined $raw ? eval { $JR->decode($raw) } : undef;
    return unless ref $m eq 'HASH' && snapshot_ok($m->{snapshot}) && ($m->{repairs} // '') eq $id;
  }
  my $policy = $m->{observed_policy};
  if (!defined $policy && defined $m->{creation_policy} && !ref $m->{creation_policy}) {
    ($policy) = $m->{creation_policy} =~ /\A\Q$STORE_ID\E\/([0-9a-f]{64}:enabled)\z/;
  }
  return unless defined $policy && !ref $policy && exists $POLICY_COUNTS{$policy} && $POLICY_COUNTS{$policy} <= $row;
  return $m->{snapshot};
}
my (@INTERVALS, %OPEN);
for my $m (@MARKS) {
  my $scope = $m->[4];
  if ($m->[1] eq 'start') {
    if ($OPEN{$scope}) {
      my $end = observed_before_disable($OPEN{$scope}, $m);
      if ($end) { my $old = delete $OPEN{$scope}; push @INTERVALS, [$old, $end, 'observation:' . open_id($old)] }
    }
    $OPEN{$scope} //= $m if $m->[2];
  }
  elsif ($OPEN{$scope} && $m->[2]) { push @INTERVALS, [delete($OPEN{$scope}), $m->[2], $m->[6]] }
}
# Reuse the published r3 global/legacy marker identities. New launch markers carry their scope so
# two starts in the same millisecond cannot accidentally share evidence.
sub open_id { my ($m) = @_; return "home=$COLLAB|component=collector|off-open=" . sprintf('%.3f', $m->[0]) .
  ($m->[4] eq 'global' || $m->[5] ? '' : ':' . sha256_hex($m->[4])) }
sub resolution_id { my ($start, $rel) = @_; return "home=$COLLAB|component=collector|off-range=" . sha256_hex($J->encode([$start->[0], $rel, $start->[2]{streams}{$rel},
  ($start->[4] eq 'global' || $start->[5] ? () : $start->[4])])) }
my @MARK;
my ($OBSERVED, $REPAIRED_CREATION);
for my $scope (sort keys %OPEN) {
  my $start = $OPEN{$scope}; my $id = open_id($start);
  my $raw = raw_object(($PROG->{$id} // {})->{digest});
  my $m = defined $raw ? eval { $JR->decode($raw) } : undef;
  my $endp;
  if (ref $m eq 'HASH' && snapshot_ok($m->{snapshot}) && exists $m->{creation_policy} && ($m->{creation_scope} // '') ne 'project-tree') {
    # The rejected unscoped receipt proves only that the project tree was constructed. Preserve it,
    # but never reuse its empty external boundary. A companion receipt fixes the cutoff durably.
    my $repair_id = "$id:project-tree-v2";
    my $rp = progress_all($repair_id) // fail_pass('the store could not report creation repair progress');
    my $rr = raw_object(($rp->{$repair_id} // {})->{digest});
    my $repair = defined $rr ? eval { $JR->decode($rr) } : undef;
    if (ref $repair eq 'HASH' && snapshot_ok($repair->{snapshot}) && ($repair->{repairs} // '') eq $id) { $endp = $repair->{snapshot} }
    else {
      fail_pass('an existing creation repair is unusable') if defined(($rp->{$repair_id} // {})->{digest});
      $endp = $REPAIRED_CREATION //= boundary_snapshot($COLLAB, $STORE, $ENV{MERCURY_INBOX_DIR}, 1);
      my $text = $J->encode({ repairs => $id, snapshot => $endp, observed_policy => $POLICY }); utf8::decode($text);
      push @MARK, [$repair_id, $text, 'an unscoped creation receipt was restricted to the project tree; independent sources have unknown age at first observation'];
    }
  }
  elsif (ref $m eq 'HASH' && snapshot_ok($m->{snapshot})) { $endp = $m->{snapshot} }
  else {
    $endp = $OBSERVED //= boundary_snapshot($COLLAB, $STORE, $ENV{MERCURY_INBOX_DIR}, exists $opt{'creation-policy'});
    my $text = $J->encode({ start => $start->[0], snapshot => $endp, observed_policy => $POLICY, (exists $opt{'creation-policy'} ? (creation_policy => $opt{'creation-policy'}, creation_scope => 'project-tree') : ()) }); utf8::decode($text);
    push @MARK, [$id, $text, exists $opt{'creation-policy'} ? "project tree construction began empty; independent sources were observed; audit stayed on throughout publication" :
      "an off interval without a recorded end ($start->[3]) is closed at its first observation; existing content has uncertain age"];
  }
  push @INTERVALS, [$start, $endp, "observation:$id"];
}
# A repository or inbox first attached after an off interval was not observed by its closing snapshot.
# Close that root separately. An empty but already observed folder remains eligible for later writes.
# These companion records live in the store, not collector hints, and commit under the same policy guard.
my $ROOTS = boundary_roots($COLLAB, $ENV{MERCURY_INBOX_DIR});
my (@ROOT_REPAIR, %ROOT_IDS);
for my $iv (@INTERVALS) {
  my $end = $iv->[1];
  for my $prefix (sort keys %$ROOTS) {
    next if ref $end->{roots} eq 'HASH' && ($end->{roots}{$prefix} // '') eq $ROOTS->{$prefix};
    # The original opening mark can later be paired with a real enable. Its earlier first-observation
    # cutoff must never replace that later close. Record order distinguishes equal timestamps too.
    my $id = resolution_id($iv->[0], 'root:' . $J->encode([$prefix, $ROOTS->{$prefix}, $iv->[2], sha256_hex($J->encode($end))]));
    push @ROOT_REPAIR, [$iv, $prefix, $id]; $ROOT_IDS{$id} = 1;
  }
}
if (%ROOT_IDS) {
  my $more = progress_all(keys %ROOT_IDS) // fail_pass('the store could not report source-root progress');
  my ($observed, %saved);
  for my $r (@ROOT_REPAIR) {
    my ($iv, $prefix, $id) = @$r; my $end;
    if (exists $saved{$id}) { $end = $saved{$id} }
    else {
      my $raw = raw_object(($more->{$id} // {})->{digest});
      my $m = defined $raw ? eval { $JR->decode($raw) } : undef;
      if (ref $m eq 'HASH' && snapshot_ok($m->{snapshot})) { $end = $m->{snapshot} }
      else {
        fail_pass('an existing source-root observation is unusable') if defined(($more->{$id} // {})->{digest});
        $observed //= boundary_snapshot($COLLAB, $STORE, $ENV{MERCURY_INBOX_DIR});
        $end = { map { my $kind = $_; $kind => { map { $_ => $observed->{$kind}{$_} } grep { index($_, $prefix) == 0 } keys %{ $observed->{$kind} } } } qw(streams files) };
        my $text = $J->encode({ snapshot => $end, root => $prefix, binding => $ROOTS->{$prefix} }); utf8::decode($text);
        push @MARK, [$id, $text, 'a newly bound source root has unknown age at first observation after audit off'];
      }
      $saved{$id} = $end;
    }
    # A changed inbox binding uses the same logical source names. Its former folder is not evidence
    # about the newly authorized one. Leave every other root's original boundary unchanged.
    for my $kind (qw(streams files)) {
      delete $iv->[1]{$kind}{$_} for grep { index($_, $prefix) == 0 } keys %{ $iv->[1]{$kind} };
      $iv->[1]{$kind}{$_} = $end->{$kind}{$_} for keys %{ $end->{$kind} };
    }
  }
}
# A saved first-observation boundary can itself need a durable resolution after a source rewrite.
# Query these identities for every interval, including the ones resolved from open markers above.
my @RESOLVE;
for my $iv (@INTERVALS) {
  my %paths = map { $_ => 1 } (keys %{ $iv->[0][2]{streams} }, keys %{ $iv->[1]{streams} });
  push @RESOLVE, map { resolution_id($iv->[0], $_) } keys %paths;
  push @RESOLVE, map { resolution_id($iv->[0], "file:$_") } grep { !exists $iv->[1]{files}{$_} } keys %{ $iv->[0][2]{files} };
}
if (@RESOLVE) { my $more = progress_all(@RESOLVE) // fail_pass('the store could not report interval progress'); $PROG->{$_} = $more->{$_} for keys %$more }
# per source: the stream intervals (verified against the actual bytes when collected) and excluded file versions
my (%STREAM_IV, %EXCL, %MISSING_FILES);
for my $iv (@INTERVALS) {
  my ($st, $endp) = @$iv;
  my %paths = map { $_ => 1 } (keys %{ $st->[2]{streams} }, keys %{ $endp->{streams} });
  push @{ $STREAM_IV{$_} }, [$st->[2]{streams}{$_}, $endp->{streams}{$_}, $st->[3], resolution_id($st, $_)] for keys %paths;
  for my $f (keys %{ $endp->{files} }) { my $d = $endp->{files}{$f}; $EXCL{$f}{$d} = 1 if ($st->[2]{files}{$f} // '') ne $d }   # produced while off
  for my $f (grep { !exists $endp->{files}{$_} } keys %{ $st->[2]{files} }) { $MISSING_FILES{$f}{ resolution_id($st, "file:$f") } = $st->[2]{files}{$f} }
}
sub stream_range {   # source versions are evidence, never permission to recapture ambiguous off bytes
  my ($fh, $dev, $ino, $size, $S, $E, $why, $rid) = @_;
  my ($sd, $si, $ss, $st) = ($S // '') =~ /\A(\d+):(\d+):(\d+):((?:full-)?[0-9a-f]{64}|unreadable)\z/;
  my ($ed, $ei, $es, $et) = ($E // '') =~ /\A(\d+):(\d+):(\d+):((?:full-)?[0-9a-f]{64}|unreadable)\z/;
  if (defined $ed && "$ed:$ei" ne "$dev:$ino" && (!defined $sd || "$sd:$si" ne "$dev:$ino")) { return undef }
  # If the end was missing, old-format, or has been partly rewritten, the first observation closes the
  # uncertain interval conservatively. Save that exact bound in the store, so later appends resume and
  # losing local hints cannot either expose the off version or extend the exclusion indefinitely.
  my $saved = raw_object(($PROG->{$rid} // {})->{digest});
  my $resolved = defined $saved ? eval { $JR->decode($saved) } : undef;
  if (ref $resolved eq 'HASH' && defined $resolved->{end}) {
    ($ed, $ei, $es, $et) = $resolved->{end} =~ /\A(\d+):(\d+):(\d+):(full-[0-9a-f]{64}|unreadable)\z/;
    return undef if defined $ed && "$ed:$ei" ne "$dev:$ino";
  } elsif (!defined $ed || "$ed:$ei" ne "$dev:$ino" || $es > $size || $et !~ /\Afull-/ || (boundary_tail($fh, $es) // '') ne $et) {
    ($ed, $ei, $es, $et) = ($dev, $ino, $size, boundary_tail($fh, $size) // 'unreadable');
    my $text = $J->encode({ end => "$ed:$ei:$es:$et" }); utf8::decode($text);
    push @MARK, [$rid, $text, 'an incomplete or changed off boundary was closed conservatively at first observation'];
    $why .= '; uncertain bytes through first observation are excluded';
  }
  return undef unless defined $es;
  $es = $size if $es > $size;
  if (defined $ss && "$sd:$si" eq "$dev:$ino" && $ss <= $es && $st =~ /\Afull-/ && (boundary_tail($fh, $ss) // '') eq $st) { return ["$dev:$ino", $ss, $es, $why] }
  return ["$dev:$ino", 0, $es, defined $S ? "$why; the pre-disable prefix could not be proven unchanged" : "unknown age at first observation after $why"];
}
my $KNOWN = do { my $raw = raw_object(($PROG->{$KNOWN_ID} // {})->{digest}); my $l = defined $raw ? eval { $JR->decode($raw) } : undef; ref $l eq 'ARRAY' ? $l : [] };
my %PRESENT = map { $_->{rel} => 1 } grep { $_->{mode} eq 'stream' && $_->{root} == $ROOTH } @SRC;
my %SKIND = (journal => 'mercury-journal', failures => 'mercury-journal', offlog => 'mercury-journal', dispatch => 'dispatch-log', panes => 'panes-log', plan => 'plan-log', handoff => 'collab-snapshot');
my @GONE;
for my $rel (@$KNOWN) {   # known streams not enumerated now: missing (a disappeared gap) or unsafe (health only)
  next if $PRESENT{$rel} || !defined $rel || $rel !~ m{\A(?:state|log)/};
  my ($agent) = $rel =~ m{\Alog/handoff\.([^/]+)\.md\z};
  my $parser = $rel =~ m{\Astate/audit/journal\.ndjson\z} ? 'journal' : $rel =~ m{journal-failures\z} ? 'failures' : $rel =~ m{off\.ndjson\z} ? 'offlog' : $rel =~ m{dispatch\.log\z} ? 'dispatch'
    : $rel =~ m{panes\.log\z} ? 'panes' : $rel =~ m{\Astate/plans/} ? 'plan' : 'handoff';
  push @GONE, { id => "home=$COLLAB|stream=$rel", root => $ROOTH, rel => $rel, skind => $SKIND{$parser}, coverage => ($SKIND{$parser} eq 'mercury-journal' ? 'producer-journal' : 'append-stream'), parser => $parser, mode => 'stream', agent => $agent };
}
if (@GONE) { my $more = progress_all(map { $_->{id} } @GONE) // {}; $PROG->{$_} = $more->{$_} for keys %$more; push @SRC, @GONE }

# ---- captures ----
# The source-reading budget starts after authoritative metadata is ready. Otherwise a slow progress
# check can exhaust every pass before the first source, silently preventing collection indefinitely.
$T0 = Time::HiRes::time();
my @CAP; my $USED = 0; my $now = Time::HiRes::time(); my %NEWHINT; my %NEWSTREAM;
sub capture {
  my ($s, $gen, $from, $raw, $events) = @_;
  return unless @$events;
  return if $s->{deferred};
  if (owned_kind($s)) {
    my $o = owner_of($s);
    if (defined $o && !ref $o) { $s->{deferred} = 1; return }
    if (ref $o) { apply_owner($s, $o, $_) for @$events }
  } elsif (defined $BOUNDARY && $ROSTER && ($s->{parser} // '') ne 'roster' && index($s->{id}, "home=$COLLAB|") == 0) {
    # Records of the project's own sources name participants (fingerprints, review authors, headers): each links
    # the roster observation committed before it, so v2 accepts only ids that roster lists (r3 §2).
    for my $e (@$events) {
      $e->{links}{roster_proof} = $ROSTER->{id};
      if ($e->{kind} eq 'review' && ($s->{rel} // '') =~ m{/([a-z][a-z0-9-]{0,39})\.[^/]*\z} && $1 ne 'operator' && defined $ROSTER->{known}{$1}) {
        $e->{labels}{participant} = $1; $e->{labels}{participant_evidence} = 'path';
      }
    }
  }
  push @CAP, { source => { kind => $s->{skind}, identity => $s->{id}, generation => $gen, coverage => $s->{coverage}, format => undef, parser_version => $PARSER },
    range => [$from, $from + length $raw], raw_b64 => encode_base64($raw, ''), events => $events, cursor => $from + length $raw };
  $USED += length $raw;
}
sub gap_capture {   # a coverage gap, committed at the start of the source's next generation (a zero-byte range)
  my ($s, $gen, $reason, $detail) = @_;
  capture($s, $gen, 0, '', [ev(disc => "gap=$reason", kind => 'gap', labels => { gap_reason => $reason, detail => $detail }, summary => "coverage gap ($reason) in $s->{id}")]);
}
sub sidecar { my ($rel) = @_; my ($st, $f) = open_rel($ROOTH, "state/audit/$rel"); return undef unless $st eq 'ok'; local $/; binmode $f; my $d = <$f>; return $d // '' }
sub ctx_ok { my ($v) = @_; return 1 unless defined $v; return is_str($v) && length($v) <= 512 && $v !~ /[\x00-\x1f\x7f]/ }   # strings only (the contract's is_str: no numbers)
sub journal_events {   # one journal line → its event: the record's own kind and context, or unclassified with a reason
  my ($line, $n, $pre) = @_;
  my $bad = sub { return ev(disc => "part=$n", kind => 'unclassified', summary => "unusable journal line: $_[0] (kept verbatim)", content => $line) };   # the reason is the summary (detail does not apply to unclassified)
  my $r = eval { $JR->decode($line) };
  return $bad->('not a complete JSON record') unless ref $r eq 'HASH';
  return $bad->('not an mjournal-v1 record') unless ($r->{schema} // '') eq 'mjournal-v1';
  my %links;
  if (defined $r->{record_file}) {   # the whole record was kept in a sidecar: retain it in the store as its own capture
    return $bad->('a whole-record sidecar with an invalid name') unless !ref $r->{record_file} && $r->{record_file} =~ m{\Ajournal-content/[0-9a-f]{64}\.record\.json\z};
    my $full = sidecar($r->{record_file});
    return $bad->('the whole-record sidecar is missing or does not match its digest') unless defined $full && sha256_hex($full) eq ($r->{record_sha256} // '');
    my $f = eval { $JR->decode($full) };
    return $bad->('the whole-record sidecar is not a record') unless ref $f eq 'HASH';
    my $sid = "home=$COLLAB|stream=state/audit/$r->{record_file}";
    my $e = ev(disc => 'record', kind => 'file-snapshot', labels => { path => "state/audit/$r->{record_file}", bytes => length $full }, summary => 'whole journal record (sidecar)', content => $full);
    push @$pre, { source => { kind => 'mercury-journal', identity => $sid, generation => '0:0:0', coverage => 'immutable-record', format => undef, parser_version => $PARSER },
      range => [0, length $full], raw_b64 => encode_base64($full, ''), events => [$e], cursor => length $full };
    $links{parent} = event_id($sid, '0:0:0', 0, length $full, 'sha256:' . sha256_hex($full), 'record');
    $r = $f;
  }
  my $kind = $r->{kind};
  return $bad->('an unsupported journal kind') unless defined $kind && !ref $kind && $JKINDS{$kind};
  return $bad->('labels that are not an object') if defined $r->{labels} && ref $r->{labels} ne 'HASH';
  for my $k (qw(launch_id session_id task_id)) { return $bad->("a malformed $k") unless ctx_ok($r->{$k}) }
  return $bad->('a malformed ts') if defined $r->{ts} && !(!ref $r->{ts} && real_time($r->{ts}));
  my %l = %{ $r->{labels} || {} };
  $l{bytes} = $r->{content_bytes} if defined $r->{content_bytes} && !ref $r->{content_bytes};
  my $content;
  if (defined $r->{content}) { return $bad->('malformed content') if ref $r->{content}; $content = $r->{content}; utf8::encode($content) }
  elsif (defined $r->{content_b64}) { return $bad->('malformed content_b64') if ref $r->{content_b64}; $content = decode_base64($r->{content_b64}) }
  if (defined $r->{content_file}) {
    my $c = !ref $r->{content_file} && $r->{content_file} =~ m{\Ajournal-content/[0-9a-f]{64}\.bin\z} ? sidecar($r->{content_file}) : undef;
    if (defined $c && sha256_hex($c) eq ($r->{content_sha256} // '')) { $content = $c } else { $l{detail} = 'the content sidecar is missing or does not match its digest' }
  }
  return ev(disc => "part=$n", kind => $kind, ts => $r->{ts}, launch_id => $r->{launch_id}, session_id => $r->{session_id}, task_id => $r->{task_id},
    actor => 'mercury', labels => \%l, links => \%links, summary => "$kind" . (defined $l{outcome} && !ref $l{outcome} ? " $l{outcome}" : ''), content => $content);
}
# ---- Claude Code transcript records → labeled events (phase 2; specification: the audit-store phase 2 notes) ----
my %DERIVED = (Bash => 'command', Read => 'file-read', Write => 'file-write', Edit => 'file-edit', MultiEdit => 'file-edit', NotebookEdit => 'file-edit',
  Grep => 'search', Glob => 'search', WebFetch => 'web-fetch', WebSearch => 'web-search', Task => 'subagent', Agent => 'subagent');
sub cj { my ($v) = @_; my $t = JSON::PP->new->canonical->encode($v); return $t }   # canonical JSON text of a native value
sub claude_events {
  my ($s, $chunk, $gen, $from) = @_;
  my $digest = 'sha256:' . sha256_hex($chunk); my $to = $from + length $chunk;
  my $eid = sub { event_id($s->{id}, $gen, $from, $to, $digest, $_[0]) };
  my ($binding, $evidence, $launch) = @{ $CLAUDE_BIND{ $s->{session} } || ['unmatched', 'unknown', undef] };
  my %ctx = (session_id => $s->{session}, launch_id => $launch);
  my %bl = (binding => $binding, binding_evidence => $evidence);
  my @out; my $n = 0;
  for my $line (split /\n/, $chunk) {
    $n++; next unless length $line;
    my $r = eval { JSON::PP->new->decode($line) };
    my $ts = ref $r eq 'HASH' && defined $r->{timestamp} && !ref $r->{timestamp} && real_time($r->{timestamp}) ? $r->{timestamp} : undef;
    my %c = (%ctx, ts => $ts);
    unless (ref $r eq 'HASH' && defined $r->{type} && !ref $r->{type}) { push @out, ev(disc => "part=$n", kind => 'unclassified', %c, summary => 'unreadable transcript line (kept verbatim)', content => $line, labels => {%bl}); next }
    my $type = $r->{type}; my $m = ref $r->{message} eq 'HASH' ? $r->{message} : {};
    my $cont = $m->{content};
    if ($type eq 'user' && defined $cont && !ref $cont) {   # a prompt: the Operator's, Mercury's, or other input
      my $b = $cont; utf8::encode($b); my $d = sha256_hex($b);
      my $human = ref $r->{origin} eq 'HASH' && ($r->{origin}{kind} // '') eq 'human' && ($r->{promptSource} // '') =~ /\A(?:typed|suggestion_accepted)\z/;
      my $mercury = $WAKE{$d} || $cont =~ /\AMercury wake: read / || $cont =~ /\AYou are (?:claude-code|codex) in the Mercury collaboration\./;
      my ($kind, $actor, $why) = $mercury ? ('mercury-wake', 'mercury', 'delivered by Mercury (journal digest or Mercury prompt form)')
        : $human ? ('operator-prompt', 'operator', 'the transcript records human typed input (origin human) that is not a Mercury delivery')
        : ('agent-input', 'unknown', 'input whose origin is not established as the Operator or Mercury');
      push @out, ev(disc => "part=$n", kind => $kind, actor => $actor, %c, labels => { %bl, ($kind eq 'mercury-wake' ? (wake_target => 'claude-code') : ()) }, summary => summary($b), content => $b);
      next;
    }
    if (($type eq 'user' || $type eq 'assistant') && ref $cont eq 'ARRAY') {
      my $k = 0;
      for my $blk (@$cont) {
        $k++; next unless ref $blk eq 'HASH'; my $bt = $blk->{type} // '';
        if ($bt eq 'tool_use' && defined $blk->{id} && !ref $blk->{id} && $blk->{id} =~ /\A[A-Za-z0-9_-]{1,128}\z/) {
          my $tool = defined $blk->{name} && !ref $blk->{name} ? $blk->{name} : 'unknown'; my $in = ref $blk->{input} eq 'HASH' ? $blk->{input} : {};
          my $cd = "call=$blk->{id}";
          push @out, ev(disc => $cd, kind => 'tool-call', actor => 'claude-code', %c, labels => { %bl, tool => $tool, (defined $r->{cwd} && !ref $r->{cwd} ? (cwd => $r->{cwd}) : ()) }, summary => "$tool " . summary(cj($in)), content => cj($in));
          if (my $dk = $DERIVED{$tool}) {
            $dk = 'web-fetch' if $dk eq 'web-search';
            my %dl = (%bl, tool => $tool);
            $dl{cwd} = $r->{cwd} if $dk eq 'command' && defined $r->{cwd} && !ref $r->{cwd};
            $dl{path} = $in->{file_path} // $in->{notebook_path} if $dk =~ /\Afile-/ && !ref($in->{file_path} // $in->{notebook_path} // []);
            $dl{pattern} = $in->{pattern} // $in->{query} if $dk eq 'search' || ($tool eq 'WebSearch' && defined $in->{query});
            $dl{url} = $in->{url} if $dk eq 'web-fetch' && defined $in->{url} && !ref $in->{url};
            my $text = $dk eq 'command' && defined $in->{command} && !ref $in->{command} ? $in->{command} : cj($in);
            push @out, ev(disc => "$cd#derived=$dk", kind => $dk, actor => 'claude-code', %c, labels => \%dl, links => { derived_from => $eid->($cd) }, summary => summary($text), content => $text);
          }
          next;
        }
        if ($bt eq 'tool_result' && defined $blk->{tool_use_id} && !ref $blk->{tool_use_id} && $blk->{tool_use_id} =~ /\A[A-Za-z0-9_-]{1,128}\z/) {
          my $rd = "result=$blk->{tool_use_id}";
          my $text = ref $blk->{content} ? cj($blk->{content}) : ($blk->{content} // '');
          push @out, ev(disc => $rd, kind => 'tool-result', actor => 'tool', %c, labels => {%bl}, summary => summary($text), content => $text);
          my $tu = ref $r->{toolUseResult} eq 'HASH' ? $r->{toolUseResult} : undef;
          if ($tu && exists $tu->{stdout}) {   # a Bash result
            my $out = join('', map { defined $tu->{$_} && !ref $tu->{$_} ? $tu->{$_} : '' } qw(stdout stderr));
            my %ol = (%bl, tool => 'Bash'); $ol{exit_code} = $tu->{exitCode} if defined $tu->{exitCode} && !ref $tu->{exitCode} && $tu->{exitCode} =~ /\A-?[0-9]+\z/;
            push @out, ev(disc => "$rd#derived=command-output", kind => 'command-output', actor => 'tool', %c, labels => \%ol, links => { derived_from => $eid->($rd) }, summary => summary($out), content => $out);
          }
          next;
        }
        if ($type eq 'assistant' && $bt eq 'text') { my $t = $blk->{text} // ''; push @out, ev(disc => "part=$n.$k", kind => 'agent-message', actor => 'claude-code', %c, labels => {%bl}, summary => summary($t), content => (ref $t ? cj($t) : $t)); next }
        if ($type eq 'assistant' && ($bt eq 'thinking' || $bt eq 'redacted_thinking')) {
          my $t = $bt eq 'thinking' && defined $blk->{thinking} && !ref $blk->{thinking} ? $blk->{thinking} : '';
          my $exp = $bt eq 'redacted_thinking' ? 'redacted' : length $t ? 'plain' : 'encrypted';
          push @out, ev(disc => "part=$n.$k", kind => 'agent-reasoning', actor => 'claude-code', %c, labels => { %bl, reasoning_exposure => $exp }, summary => ($exp eq 'plain' ? summary($t) : "reasoning ($exp)"), content => ($exp eq 'plain' ? $t : undef));
          next;
        }
        push @out, ev(disc => "part=$n.$k", kind => ($type eq 'user' ? 'agent-input' : 'unclassified'), actor => 'unknown', %c, labels => {%bl}, summary => "$type $bt block", content => cj($blk));
      }
      next;
    }
    push @out, ev(disc => "part=$n", kind => 'unclassified', actor => 'unknown', %c, labels => {%bl}, summary => "transcript record: $type", content => $line);
  }
  return \@out;
}
# Codex native records remain byte-exact in each capture. These events interpret only established fields;
# unknown/mirror records stay unclassified and do not duplicate the canonical response items.
sub committed_codex_calls {
  my ($s, $gen, $from, $ids) = @_;
  my $in = File::Temp->new(UNLINK => 1); binmode $in;
  print {$in} $J->encode({ identity => $s->{id}, generation => $gen, before => $from, session_id => $s->{binding}{session}, call_ids => $ids });
  close $in or fail_pass('cannot prepare the committed Codex call lookup');
  my $pid = open(my $kid, '-|') // fail_pass('cannot start the committed Codex call lookup');
  if (!$pid) { open STDIN, '<', $in->filename or exit 1; exec 'perl', $STORE_PL, 'codex-calls', $STORE; exit 1 }
  local $/; my $out = <$kid>; close $kid;
  my $r = !$? ? eval { $JR->decode($out // '') } : undef;
  ref $r eq 'HASH' && ref $r->{calls} eq 'HASH' or fail_pass('the store could not verify committed Codex calls (retried)');
  return $r->{calls};
}
sub codex_events {
  my ($s, $chunk, $gen, $from) = @_;
  if (($s->{calls_generation} // '') ne $gen) { $s->{calls} = {}; $s->{calls_generation} = $gen }
  # Fetch all unresolved results in this chunk together. A local hint cannot establish attribution.
  my %missing;
  for my $line (split /\n/, $chunk) {
    my $r = eval { $JR->decode($line) }; next unless ref $r eq 'HASH' && ($r->{type} // '') eq 'response_item' && ref $r->{payload} eq 'HASH';
    my $p = $r->{payload}; next unless ($p->{type} // '') =~ /\A(?:function_call_output|custom_tool_call_output)\z/;
    my $call = $p->{call_id}; next unless defined $call && !ref $call && $call =~ /\A[A-Za-z0-9_-]{1,256}\z/;
    $missing{$call} = 1 unless exists $s->{calls}{$call};
  }
  if (keys %missing) {
    my $known = committed_codex_calls($s, $gen, $from, [sort keys %missing]);
    $s->{calls}{$_} = $known->{$_} // {} for keys %missing;
  }
  my $binding = $s->{binding};
  my %ctx = (session_id => $binding->{session}, launch_id => $binding->{launch});
  my %labels = (binding => $binding->{binding}, binding_evidence => $binding->{evidence});
  my $eid = sub { event_id($s->{id}, $gen, $from, $from + length($chunk), 'sha256:' . sha256_hex($chunk), $_[0]) };
  my $bytes = sub { my $v = $_[0]; utf8::encode($v); return $v };
  my $text_blocks = sub {
    my ($v) = @_; return undef unless ref $v eq 'ARRAY';
    my @text;
    for my $b (@$v) {
      return undef unless ref $b eq 'HASH' && defined $b->{type} && !ref $b->{type} &&
        $b->{type} =~ /\A(?:input_text|output_text|text|summary_text|reasoning_text)\z/ && defined $b->{text} && !ref $b->{text};
      push @text, $b->{text};
    }
    return join '', @text;
  };
  my (@out, $n);
  for my $line (split /\n/, $chunk) {
    ++$n; next unless length $line;
    my $r = eval { $JR->decode($line) };
    my $ts = ref $r eq 'HASH' && defined $r->{timestamp} && !ref $r->{timestamp} && real_time($r->{timestamp}) ? $r->{timestamp} : undef;
    my $disc = "part=$n";
    my $emit = sub { my (%v) = @_; push @out, ev(%ctx, ts => $ts, disc => $disc, actor => 'codex',
      labels => { %labels, %{ delete($v{labels}) || {} } }, %v) };
    my $unknown = sub { $emit->(kind => 'unclassified', summary => 'native Codex record (kept verbatim)', content => $line) };
    unless (ref $r eq 'HASH' && ($r->{type} // '') eq 'response_item' && ref $r->{payload} eq 'HASH') { $unknown->(); next }
    my $p = $r->{payload}; my $type = $p->{type} // '';
    if ($type eq 'message') {
      my $text = $text_blocks->($p->{content});
      unless (defined $text && defined $p->{role} && !ref $p->{role}) { $unknown->(); next }
      my $b = $bytes->($text);
      if ($p->{role} eq 'user') {
        my $wake = $WAKE{sha256_hex($b)} || $text =~ /\AMercury wake: read / || $text =~ /\AYou are codex in the Mercury collaboration\./;
        $emit->(kind => $wake ? 'mercury-wake' : 'agent-input', actor => $wake ? 'mercury' : 'unknown',
          labels => $wake ? {wake_target => 'codex'} : {}, content => $b, summary => summary($b));
      } elsif ($p->{role} eq 'developer' || $p->{role} eq 'system') { $emit->(kind => 'startup-doc', content => $b, summary => summary($b)) }
      elsif ($p->{role} eq 'assistant') {
        my $analysis = ($p->{channel} // '') eq 'analysis';
        $emit->(kind => $analysis ? 'agent-reasoning' : 'agent-message', labels => $analysis ? {reasoning_exposure => 'plain'} : {}, content => $b, summary => summary($b));
      } else { $unknown->() }
      next;
    }
    if ($type eq 'reasoning') {
      my $summary = $text_blocks->($p->{summary}); my $plain = $text_blocks->($p->{content});
      my ($text, $exposure) = defined $summary && length $summary ? ($summary, 'summary') : defined $plain && length $plain ? ($plain, 'plain') :
        defined $p->{encrypted_content} && !ref $p->{encrypted_content} && length $p->{encrypted_content} ? (undef, 'encrypted') : (undef, undef);
      unless (defined $exposure) { $unknown->(); next }
      my $b = defined $text ? $bytes->($text) : undef;
      $emit->(kind => 'agent-reasoning', labels => {reasoning_exposure => $exposure}, content => $b, summary => defined $b ? summary($b) : 'reasoning (encrypted)');
      next;
    }
    my $call = $p->{call_id};
    unless (defined $call && !ref $call && $call =~ /\A[A-Za-z0-9_-]{1,256}\z/) { $unknown->(); next }
    my %links = (call_id => "codex-rollout:$binding->{session}:$call");
    if ($type eq 'function_call' || $type eq 'custom_tool_call') {
      my $tool = $p->{name}; unless (defined $tool && !ref $tool && length $tool) { $unknown->(); next }
      my $input = $type eq 'function_call' ? $p->{arguments} : $p->{input};
      my $b = !defined $input ? '' : ref $input ? $bytes->(cj($input)) : $bytes->($input);
      my $args = ref $input eq 'HASH' ? $input : !ref $input && defined $input ? eval { JSON::PP->new->decode($input) } : undef;
      my ($kind, $body, %derived);
      if ($tool =~ /\A(?:functions\.)?(?:exec_command|shell_command|shell)\z/ && ref $args eq 'HASH') {
        my $cmd = $args->{cmd} // $args->{command};
        if (defined $cmd && !ref $cmd) { ($kind, $body) = ('command', $bytes->($cmd)) }
        elsif (ref $cmd eq 'ARRAY') { ($kind, $body) = ('command', $bytes->(cj($cmd))) }
        $derived{cwd} = $args->{workdir} if defined $args->{workdir} && !ref $args->{workdir};
      } elsif ($tool =~ /\A(?:functions\.)?apply_patch\z/) { ($kind, $body) = ('file-edit', $b) }
      $s->{calls}{$call} = { tool => $tool, kind => $kind };
      $disc .= "#call=$call";
      $emit->(kind => 'tool-call', labels => {tool => $tool}, links => \%links, content => $b, summary => "$tool " . summary($b));
      if ($kind) { $emit->(disc => "$disc#derived=$kind", kind => $kind, labels => {tool => $tool, %derived}, links => {%links, derived_from => $eid->($disc)}, content => $body, summary => summary($body)) }
      next;
    }
    if ($type eq 'function_call_output' || $type eq 'custom_tool_call_output') {
      my $v = $p->{output}; my $b = !defined $v ? '' : ref $v ? $bytes->(cj($v)) : $bytes->($v);
      my $call_info = $s->{calls}{$call} // {}; my $tool = $call_info->{tool};
      $disc .= "#result=$call";
      $emit->(kind => 'tool-result', actor => 'tool', labels => {tool => $tool}, links => \%links, content => $b, summary => summary($b));
      if (($call_info->{kind} // '') eq 'command') {
        my ($code, $out);
        my $parsed = ref $v eq 'HASH' ? $v : !ref $v && defined $v ? eval { JSON::PP->new->decode($v) } : undef;
        if (ref $parsed eq 'HASH' && defined $parsed->{exit_code} && !ref $parsed->{exit_code} && $parsed->{exit_code} =~ /\A-?\d{1,9}\z/ && defined $parsed->{output} && !ref $parsed->{output}) { ($code, $out) = ($parsed->{exit_code}, $bytes->($parsed->{output})) }
        elsif ($b =~ /\AChunk ID: [^\n]*\n.{0,2048}?\nProcess exited with code (-?\d{1,9})\nFinal output:\n(.*)\z/s) { ($code, $out) = ($1, $2) }
        if (defined $code) { $emit->(disc => "$disc#derived=command-output", kind => 'command-output', actor => 'tool', labels => {tool => $tool, exit_code => $code}, links => {%links, derived_from => $eid->($disc)}, content => $out, summary => summary($out)) }
      }
      next;
    }
    $unknown->();
  }
  return \@out;
}
sub line_events {
  my ($s, $chunk, $pre, $gen, $from) = @_;
  return claude_events($s, $chunk, $gen, $from) if $s->{parser} eq 'claude';
  return codex_events($s, $chunk, $gen, $from) if $s->{parser} eq 'codex';
  if ($s->{parser} eq 'panes') { return [ev(disc => 'part=1', kind => 'pane-raw', actor => 'unknown', labels => { bytes => length $chunk }, summary => 'pane output', content => $chunk)] }
  if ($s->{parser} eq 'failures') {
    return [ev(disc => 'part=1', kind => 'gap', labels => { gap_reason => 'store-unwritable', detail => length($chunk) . ' journal write(s) failed in this interval (their records are missing)' }, summary => 'journal write failures'),
            ev(disc => 'part=2', kind => 'health', labels => { component => 'journal', state => 'unhealthy', detail => length($chunk) . ' journal write(s) failed' }, summary => 'journal write failures')];
  }
  my @out; my $n = 0;
  for my $line (split /\n/, $chunk) {
    $n++; next unless length $line;
    if ($s->{parser} eq 'journal') { push @out, journal_events($line, $n, $pre) }
    elsif ($s->{parser} eq 'dispatch') { my ($msg) = $line =~ /\A[^\t]*\t(.*)\z/s; my ($tok) = ($msg // $line) =~ /\A(\S+)/; push @out, ev(disc => "part=$n", kind => 'mercury-dispatch', labels => { outcome => $tok }, summary => summary($msg // $line), content => $line) }
    elsif ($s->{parser} eq 'plan') { push @out, ev(disc => "part=$n", kind => 'mercury-dispatch', labels => { outcome => 'plan' }, summary => summary($line), content => $line) }
    elsif ($s->{parser} eq 'handoff') { my $a = $s->{agent} // ''; push @out, ev(disc => "part=$n", kind => 'handoff', actor => ($a =~ /\A(?:claude-code|codex)\z/ ? $a : 'unknown'), labels => { path => $s->{rel} }, summary => summary($line), content => $line) }
    elsif ($s->{parser} eq 'switches') {
      my $r = switch_record($line); my ($act, $ts) = $r ? ($r->{action}, $r->{ts_ms}) : ();
      if ($r) {
        push @out, ev(disc => "part=$n", kind => 'gap', ts => $ts, labels => { gap_reason => 'audit-off', detail => $act eq 'disable' ? 'audit was turned off (mercury audit disable): nothing is journaled until it is enabled' : 'audit was turned back on (mercury audit enable): the off interval ends here' }, summary => "audit ${act}d", content => $line);
      } else { push @out, ev(disc => "part=$n", kind => 'unclassified', summary => 'a damaged switch-history line (kept verbatim)', content => $line) }
    }
    elsif ($s->{parser} eq 'offlog') {
      my $r = eval { $JR->decode($line) };
      my $ok = ref $r eq 'HASH' && ($r->{action} // '') =~ /\A(?:start|stop|created)\z/ && ctx_ok($r->{launch_id});
      push @out, $ok ? ev(disc => "part=$n", kind => 'gap', ts => (defined $r->{ts} && !ref $r->{ts} && real_time($r->{ts}) ? $r->{ts} : undef), launch_id => $r->{launch_id},
                          labels => { gap_reason => 'audit-off', detail => $r->{action} eq "created" ? "project construction overlapped audit off or its audit state was uncertain" : "a coordinator recorded audit off ($r->{action})" }, summary => "audit-off boundary ($r->{action})", content => $line)
                     : ev(disc => "part=$n", kind => 'unclassified', summary => 'a damaged off-interval line (kept verbatim)', content => $line);
    }
  }
  return \@out;
}
sub do_stream {
  my ($s) = @_;
  my ($st, $fh, @stt) = open_rel($s->{root}, $s->{rel});
  my $p = $PROG->{ $s->{id} } // {};
  if ($st eq 'missing') {   # a committed stream that is gone: one disappeared gap (generation 0:0:<next epoch>)
    return unless defined $p->{generation};
    my ($d, $i, $e) = split /:/, $p->{generation};
    return if "$d:$i" eq '0:0';   # already reported
    gap_capture($s, '0:0:' . ($e + 1), 'disappeared', 'the source is gone; bytes written to it after the last capture are not collected');
    return;
  }
  return unless $st eq 'ok';
  if ($s->{parser} eq 'codex') {
    # Recheck the opened source, including same-inode rewrites after enumeration.
    $s->{binding} = codex_admission($fh, $COLLAB);
    return unless $s->{binding}{status} eq 'match';
    $s->{calls} = {};
  }
  my ($cap_start, $used_start) = (scalar(@CAP), $USED);
  $NEWSTREAM{ $s->{rel} } = 1 if $s->{root} == $ROOTH;
  my ($dev, $ino, $size, $ctime) = @stt[0, 1, 7, 10];
  my ($epoch, $from) = (0, 0);
  if (defined $p->{generation}) {
    my ($d, $i, $e) = split /:/, $p->{generation};
    $epoch = $e; $from = $p->{offset};
    if ("$d:$i" eq '0:0') { $epoch = $e + 1; $from = 0 }   # came back after a disappeared gap: a new epoch from its start
    elsif ("$d:$i" ne "$dev:$ino") { $epoch = $e + 1; $from = 0; gap_capture($s, "$dev:$ino:$epoch", 'rotated', "the source was replaced (inode $i became $ino); bytes written to the old file after the last capture are not collected") }
    elsif ($size < $from) { $epoch = $e + 1; $from = 0; gap_capture($s, "$dev:$ino:$epoch", 'truncated', "the source shrank from $p->{offset} to $size bytes; bytes beyond the last capture may be missing") }
    elsif (ref $p->{range} eq 'ARRAY' && $p->{range}[1] == $p->{offset} && $p->{range}[1] > $p->{range}[0]) {
      # Are the bytes before the cursor still the ones committed? Re-hashed whenever the file changed (its ctime and
      # size, bound to this store's committed digest), so an in-place rewrite of any size is noticed.
      my $h = $STATE->{stream}{ $s->{id} };
      unless (ref $h eq 'HASH' && $h->{ctime} eq "$ctime" && $h->{size} == $size && $h->{digest} eq ($p->{digest} // '')) {
        my ($a, $b) = @{ $p->{range} }; my $have = read_range($fh, $a, $b - $a);
        if (!defined $have || 'sha256:' . sha256_hex($have) ne ($p->{digest} // '')) {
          $epoch = $e + 1; $from = 0;
          gap_capture($s, "$dev:$ino:$epoch", 'unknown', 'the bytes before the cursor changed in place (rewritten, or truncated and regrown); the replaced bytes are not collected');
        } elsif ($size == $from) { $NEWHINT{"stream:$s->{id}"} = { ctime => "$ctime", size => $size, digest => $p->{digest} } }
      }
    }
  }
  my $content = $s->{parser} =~ /\A(?:dispatch|panes|plan|handoff|claude|codex)\z/;   # project content; never the store's or Mercury's own audit files
  my @rg = $content ? sort { $a->[1] <=> $b->[1] } grep { defined } map { stream_range($fh, $dev, $ino, $size, @$_) } @{ $STREAM_IV{ $s->{ivkey} // $s->{rel} } || [] } : ();
  my $gen = "$dev:$ino:$epoch";
  while (1) {
    @rg = grep { $_->[2] > $from } @rg;
    my $lim = @rg && $rg[0][1] > $from ? $rg[0][1] : $size; $lim = $size if $lim > $size;
    if (@rg && $rg[0][1] <= $from) {   # inside an off interval: a new epoch starts where it ends; those bytes are never read
      my ($x, $a, $b, $why) = @{ shift @rg }; $b = $size if $b > $size;
      $epoch++; $gen = "$dev:$ino:$epoch";
      capture($s, $gen, $b, '', [ev(disc => "gap=audit-off\@$from-$b", kind => 'gap', labels => { gap_reason => 'audit-off', gap_bytes => $b - $from, detail => "bytes $from-$b excluded under the audit-off policy ($why)" }, summary => "audit off: bytes $from-$b not collected")]);
      $from = $b; next;
    }
    last unless read_chunks($s, $fh, \$from, $lim, $size, $gen) && $from >= $lim && $lim < $size && @rg;
  }
  if ($s->{deferred}) {   # ownership cannot be decided in this pass: nothing of it is committed, the cursor stays
    splice @CAP, $cap_start; $USED = $used_start; delete $NEWHINT{"stream:$s->{id}"};
    push @UNSAFE, "$s->{id}: source ownership not established yet (non-default participant before the vocabulary boundary, or roster unreadable); deferred";
    return;
  }
  if ($s->{parser} eq 'codex') {
    pause_at('after-codex-read');
    my @after = Time::HiRes::stat($fh); my $binding = codex_admission($fh, $COLLAB);
    unless (join('/', @after[0,1,7,9,10]) eq join('/', @stt[0,1,7,9,10]) &&
        $binding->{status} eq 'match' && $binding->{fingerprint} eq $s->{binding}{fingerprint}) {
      splice @CAP, $cap_start; $USED = $used_start; delete $NEWHINT{"stream:$s->{id}"};
    }
  }
}
sub read_chunks {   # capture whole lines from $$fromref up to $lim (a range boundary or the end); 1 if it reached $lim
  my ($s, $fh, $fromref, $lim, $size, $gen) = @_; my $from = $$fromref;
  while ($from < $lim && $USED < $opt{budget} && Time::HiRes::time() - $T0 < $opt{seconds}) {
    my $want = $lim - $from; $want = $CHUNK if $want > $CHUNK;
    my $room = $opt{budget} - $USED; $want = $room if $want > $room;   # the pass budget bounds each chunk too
    my $raw = read_range($fh, $from, $want) // do { $$fromref = $from; return 0 };
    unless ($s->{parser} eq 'failures' || ($from + length($raw) == $lim && $lim < $size)) {   # a range boundary is a hard cut
      my $cut = rindex($raw, "\n");
      if ($cut < 0 && !$USED && $want < $CHUNK && $from + $want < $lim) {   # a budget smaller than one line: widen to a chunk
        $want = $lim - $from; $want = $CHUNK if $want > $CHUNK;
        $raw = read_range($fh, $from, $want) // do { $$fromref = $from; return 0 }; $cut = rindex($raw, "\n");
      }
      if ($cut < 0) {
        $$fromref = $from;
        return 0 if $from + length($raw) >= $lim;   # a partial last line waits for its newline
        return 0 if length($raw) < $CHUNK;          # cut by the pass budget: the line is taken at a later pass
      } else { $raw = substr($raw, 0, $cut + 1) }   # otherwise an over-long line is taken in chunk-sized parts
    }
    my @pre; my $evs = line_events($s, $raw, \@pre, $gen, $from);
    push @CAP, @pre; capture($s, $gen, $from, $raw, $evs);
    $from += length $raw;
  }
  $$fromref = $from;
  return $from >= $lim;
}
sub do_whole {   # immutable records and observed snapshots: the whole file, once per version
  my ($s) = @_;
  my ($st, $fh, @stt) = open_rel($s->{root}, $s->{rel});
  return unless $st eq 'ok';
  my ($dev, $ino, $size) = @stt[0, 1, 7];
  my $p = $PROG->{ $s->{id} } // {};
  my $meta = join '/', $size, "$stt[9]", "$stt[10]", $ino;
  my $h = $STATE->{snap}{ $s->{id} };
  return if ref $h eq 'HASH' && $h->{meta} eq $meta && defined $p->{digest} && $h->{digest} eq $p->{digest};   # this store holds this version
  if ($size > $CHUNK * 8) { push @UNSAFE, "$s->{rel} is larger than " . ($CHUNK * 8) . " bytes and is not collected as a snapshot yet"; return }
  my $raw = read_range($fh, 0, $size) // return;
  pause_at('after-read');
  my @after = Time::HiRes::stat($fh);
  return unless join('/', $after[7], "$after[9]", "$after[10]", $after[1]) eq $meta && length($raw) == $size;   # changed while read: next pass
  my $digest = 'sha256:' . sha256_hex($raw);
  my $xkey = $s->{mode} eq 'record' ? "inbox/$s->{agent}/" . ($s->{rel} =~ m{([^/]+)\z})[0] : $s->{rel};
  for my $rid (keys %{ $MISSING_FILES{$xkey} // {} }) {
    my $saved = raw_object(($PROG->{$rid} // {})->{digest});
    my $r = defined $saved ? eval { $JR->decode($saved) } : undef;
    if (ref $r eq 'HASH' && ($r->{excluded} // '') =~ /\A[0-9a-f]{64}\z/) { $EXCL{$xkey}{$r->{excluded}} = 1 }
    elsif ($MISSING_FILES{$xkey}{$rid} ne substr($digest, 7)) {
      $EXCL{$xkey}{ substr($digest, 7) } = 1;
      my $text = $J->encode({ excluded => substr($digest, 7) }); utf8::decode($text);
      push @MARK, [$rid, $text, 'the first version of a known snapshot missing at enable is conservatively excluded'];
    }
  }
  if ($EXCL{$xkey}{ substr($digest, 7) }) {   # a version produced while audit was off: never collected, marked once (B4)
    my $empty = 'sha256:' . sha256_hex('');
    my ($pd, $pi, $pe) = split /:/, $p->{generation} // '';
    $NEWHINT{"snap:$s->{id}"} = { meta => $meta, digest => $empty };
    return if ref $p->{range} eq 'ARRAY' && $p->{range}[0] == 0 && $p->{range}[1] == 0 && "$pd:$pi" eq "$dev:$ino" && ($p->{digest} // '') eq $empty;
    capture($s, "$dev:$ino:" . (defined $p->{generation} ? $pe + 1 : 0), 0, '', [ev(disc => 'gap=audit-off', kind => 'gap', labels => { gap_reason => 'audit-off', detail => "a version of $s->{rel} excluded under the audit-off policy (an off boundary or uncertain first observation)" }, summary => "audit off: a version of $s->{rel} not collected")]);
    return;
  }
  if (defined $p->{digest} && $p->{digest} eq $digest) { $NEWHINT{"snap:$s->{id}"} = { meta => $meta, digest => $digest }; return }
  return if $USED + length($raw) > $opt{budget} && @CAP;
  $NEWHINT{"snap:$s->{id}"} = { meta => $meta, digest => $digest };   # applied only once this pass's commit has succeeded
  my $epoch = defined $p->{generation} ? (split /:/, $p->{generation})[2] + 1 : 0;
  my ($kind, %l);
  if ($s->{mode} eq 'record') { ($kind, %l) = defined $p->{generation} ? ('file-snapshot', path => $s->{rel}) : ('mercury-wake', path => $s->{rel}, wake_target => $s->{agent}) }
  else {
    $kind = $s->{kind}; %l = (path => $s->{rel}, bytes => $size);
    if ($kind eq 'baton') { for my $f (qw(status to from)) { $l{"baton_$f"} = $1 if $raw =~ /^$f:[ \t]*(\S[^\n]*?)[ \t]*$/m } }
    if ($kind eq 'lock') { $l{lock_name} = $s->{rel}; $l{lock_action} = 'observed' }
  }
  capture($s, "$dev:$ino:$epoch", 0, $raw, [ev(disc => 'record', kind => $kind, actor => ($s->{mode} eq 'record' ? 'mercury' : 'unknown'), labels => \%l, summary => "$kind $s->{rel}", content => $raw)]);
}

# round robin over the sources, resumed where the last pass stopped
my $n = @SRC; my $start = $n ? $STATE->{rr} % $n : 0; my $next = $start;
for my $k (0 .. $n - 1) {
  last if $opt{observe_only};   # registration establishes metadata evidence, never captures project content
  last if $USED >= $opt{budget} || Time::HiRes::time() - $T0 >= $opt{seconds};
  my $s = $SRC[($start + $k) % $n]; $next = ($start + $k + 1) % $n;
  if ($s->{mode} eq 'stream') { do_stream($s) } else { do_whole($s) }
}
$STATE->{rr} = $next;

# the known-streams record: the set of this project's streams, kept in the store (one version per change)
{ my %all = map { $_ => 1 } (grep { defined && m{\A(?:state|log)/} } @$KNOWN), keys %NEWSTREAM;
  my $list = $J->encode([sort keys %all]);
  if (keys %all && $list ne $J->encode([sort grep { defined } @$KNOWN])) {
    my $e = defined(($PROG->{$KNOWN_ID} // {})->{generation}) ? (split /:/, $PROG->{$KNOWN_ID}{generation})[2] + 1 : 0;
    push @CAP, { source => { kind => 'store', identity => $KNOWN_ID, generation => "0:0:$e", coverage => 'producer-journal', format => undef, parser_version => $PARSER },
      range => [0, length $list], raw_b64 => encode_base64($list, ''), cursor => length $list,
      events => [ev(disc => 'record', kind => 'health', labels => { component => 'collector', state => 'ok', detail => scalar(keys %all) . ' known streams of this project' }, summary => 'collector known streams')] };
  }
}
for my $m (@MARK) {   # closing, skip and environment-off markers: store records, so they survive collector-state loss
  my $raw = $m->[1]; utf8::encode($raw);
  push @CAP, { source => { kind => 'store', identity => $m->[0], generation => '0:0:0', coverage => 'producer-journal', format => undef, parser_version => $PARSER },
    range => [0, length $raw], raw_b64 => encode_base64($raw, ''), cursor => length $raw,
    events => [ev(disc => 'marker=' . sha256_hex($raw), kind => 'health', labels => { component => 'collector', state => 'ok', detail => $m->[2] }, summary => 'collector off-interval marker')] };
}
# health: each condition with its own identity, once per day (also without collector state); recovery
my $DAY = strftime('%Y-%m-%d', gmtime);
my %seen;
my @NEWC = grep { !$seen{$_}++ && !exists $PROG->{ cond_id($_) } } @UNSAFE;
if (@NEWC) { my $more = progress_all(map { cond_id($_) } @NEWC) // {}; $PROG->{$_} = $more->{$_} for keys %$more }
my @HEALTH; %seen = ();
for my $u (grep { !$seen{$_}++ } @UNSAFE) {
  my $k = "$DAY:" . sha256_hex(do { my $b = $u; utf8::encode($b); $b });
  my $last = ($PROG->{ cond_id($u) } // {})->{digest} // '';
  my $raw = "$DAY $u"; utf8::encode($raw);
  push @HEALTH, [$k, ($u =~ /larger than/ ? 'lagging' : 'unsafe'), $u, cond_id($u), $raw] unless $STATE->{unsafe}{$k} || $last eq 'sha256:' . sha256_hex($raw);
}
if ($STATE->{streak}) { my $d = "the collector recovered after $STATE->{streak} failed pass(es): " . ($STATE->{last_error} // 'unknown'); my $raw = stamp($now) . " $d"; utf8::encode($raw); push @HEALTH, ["recovered@" . stamp($now), 'lagging', $d, "home=$COLLAB|component=collector", $raw] }
for my $h (@HEALTH) {
  push @CAP, { source => { kind => 'store', identity => $h->[3], generation => '0:0:0', coverage => 'producer-journal', format => undef, parser_version => $PARSER },
    range => [0, length $h->[4]], raw_b64 => encode_base64($h->[4], ''), cursor => length $h->[4],
    events => [ev(disc => "health=$h->[0]", kind => 'health', labels => { component => 'collector', state => $h->[1], detail => $h->[2] }, summary => "collector health: $h->[1]")] };
}

# ---- hand the captures to the single writer ----
# After the boundary the current roster observation is committed (once per distinct roster) before the pass's
# records, so journal/review participant names and new owners have earlier committed proof.
if ($ROSTER && @CAP) {
  my $k = store_query('source-owners', { home => $HOME, project_id => $PROJECT, identities => [], ids => [$ROSTER->{id}] }) // fail_pass('cannot read the store');
  unless (grep { $_ eq $ROSTER->{id} } @{ $k->{known_ids} || [] }) {
    my $s = { id => $ROSTER_ID, skind => 'collab-snapshot', coverage => 'observed-snapshot', parser => 'roster' };
    capture($s, '0:0:0', 0, '', [ev(disc => $ROSTER->{disc}, kind => 'roster', actor => 'mercury', summary => 'project roster observed for participant attribution', content => $ROSTER->{content})]);
    unshift @CAP, pop @CAP;
  }
}
if (@CAP) {
  chdir $LIBDIR;
  my $pid = open(my $w, '|-') // fail_pass('cannot start the writer');
  if (!$pid) { open STDOUT, '>', '/dev/null'; open STDERR, '>', '/dev/null'; exec 'perl', $STORE_PL, 'commit', $STORE, '-', '--policy', $POLICY; exit 1 }
  print {$w} $J->encode($_), "\n" for @CAP;
  close $w;
  fail_pass(($? >> 8) == 8 ? 'the audit switch changed during the pass (nothing committed; retried)' : 'the writer refused or failed (exit ' . ($? >> 8) . ')') if $?;
}
$STATE->{unsafe}{ $_->[0] } = 1 for grep { $_->[0] !~ /\Arecovered@/ } @HEALTH;
for (keys %NEWHINT) { my ($t, $id) = /\A(snap|stream):(.*)\z/s; $STATE->{$t}{$id} = $NEWHINT{$_} }
$STATE->{streak} = 0; delete $STATE->{last_error};
$STATE->{last_pass} = stamp($now); $STATE->{last_captures} = scalar @CAP; $STATE->{last_bytes} = $USED; $STATE->{sources} = $n;
save_state();
exit 0;
