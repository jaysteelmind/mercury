# 2026-10-03 — protocol_version: 1
# mercury-audit-journal.sh - the audit producer journal (phase 1c; SOURCED, not executed).
#
# Mercury's own transitions (wakes, deliveries, queue changes, dispatch decisions, baton-ledger rows, presence
# briefs, locks, launches) are recorded at the moment they happen as one canonical JSON record each, appended
# to <collab>/state/audit/journal.ndjson. The collector (bin/mercury-audit) later commits the journal into the
# local audit store (packaging/audit/store.pl). Nothing here is ever uploaded.
#
# Sourcing sites use the same guard as mercury-emit.sh, so a missing or broken file is a silent no-op:
#     [ -f "$DIR/mercury-audit-journal.sh" ] && . "$DIR/mercury-audit-journal.sh" 2>/dev/null || true
#     type audit_journal >/dev/null 2>&1 || audit_journal() { :; }
#
# STRUCTURALLY NON-BLOCKING: audit_journal runs in one isolating subshell (set +eu, all output to /dev/null,
# stdin closed unless content is given), so it can never abort or emit bytes into a caller running
# `set -euo pipefail`, nor change the caller's result. The writer is bounded as a whole (alarm 5 s; on expiry
# it exits at once, failure reporting included), and every open is non-blocking, so a FIFO never waits.
# PRIVATE I/O: below the project directory every component (state/, audit/, journal-content/) is entered
# without following links; audit/ and journal-content/ must be 0700 and owned by this account; every file
# (journal, failure counter, sidecars) is checked through its handle: regular, owned, 0600, one link.
# RECORDS: one canonical record of at most 64 KiB per line. Larger content goes first to a verified sidecar
# (journal-content/<sha256>.bin); a record still too large (oversized labels or context) is kept whole in
# journal-content/<sha256>.record.json and the line names it. An existing sidecar is reused only if its bytes
# match; a mismatching one is kept aside, never trusted or destroyed.
# FRAMING: if the journal does not end on a line boundary (a torn earlier append), the record is written
# after a newline, so it is always its own line; a torn append is terminated where possible and its bytes are
# kept as evidence. Producers hold a short flock on the journal for the boundary check and the append (within
# the 5 s bound), so the check never sees another producer's append in progress. A failure appends one byte to journal-failures where that is safe; the collector reports
# the count as health and a gap. The journal never waits for the store, its lock, the collector or the network.
#
# Switches: MERCURY_AUDIT=0, or a <store>/DISABLED file written by `mercury-audit disable`, turn the journal
# off (store: ${MERCURY_AUDIT_STORE:-$HOME/.local/share/mercury/audit}).
#
# usage: audit_journal COLLAB KIND [--content TEXT | --content-file FILE] [key=value ...]
#   KIND: mercury-wake | mercury-dispatch | queue | baton | presence | lock | launch | resume | check | session-start
#   keys: lowercase [a-z][a-z0-9_]*; values are strings. Launch, session, task and agent context come from
#   MERCURY_LAUNCH_ID, MERCURY_SESSION_ID, MERCURY_TASK_ID and MERCURY_AGENT.

audit_store_dir() { printf '%s' "${MERCURY_AUDIT_STORE:-${HOME:-/nonexistent}/.local/share/mercury/audit}"; }
audit_enabled() {
  [ "${MERCURY_AUDIT:-1}" = "0" ] && return 1
  [ -e "$(audit_store_dir)/DISABLED" ] && return 1
  return 0
}

__AUDIT_JOURNAL_PL='
use strict; use warnings;
use Fcntl qw(O_RDONLY O_WRONLY O_RDWR O_CREAT O_APPEND O_EXCL O_NOFOLLOW O_NONBLOCK SEEK_SET);
use Digest::SHA qw(sha256_hex);
use MIME::Base64 qw(encode_base64);
use POSIX qw(strftime);
use Time::HiRes qw(time);
my ($collab, $kind, $cmode, $carg, @kv) = @ARGV;   # cmode: none | stdin | file (carg: the file)
my $O_DIRECTORY = eval { Fcntl::O_DIRECTORY() } // 0;
# The deadline covers everything, failure reporting included: on expiry the writer exits at once.
$SIG{ALRM} = sub { POSIX::_exit(0) }; alarm 5;
my $AUDH;   # the pinned audit directory, once reached
sub leaf_ok { my ($fh) = @_; my @s = stat $fh; return @s && -f _ && $s[3] == 1 && $s[4] == $< && ($s[2] & 07777) == 0600 }
sub fail {   # count the failure where that is safe (pinned, regular, private, one link, never blocking), then stop
  if ($AUDH && chdir $AUDH and sysopen(my $f, "journal-failures", O_WRONLY | O_CREAT | O_APPEND | O_NOFOLLOW | O_NONBLOCK, 0600)) { syswrite $f, "x" if leaf_ok($f) }
  POSIX::_exit(0);
}
sub enter {   # one directory component from the current directory: never a link, a directory owned by this account
  my ($name, $private) = @_;
  my $d;
  unless (sysopen $d, $name, O_RDONLY | O_NOFOLLOW | $O_DIRECTORY) {
    $!{ENOENT} or fail();
    mkdir($name, 0700) or $!{EEXIST} or fail();   # another producer may have just created it: reopen and check it
    sysopen($d, $name, O_RDONLY | O_NOFOLLOW | $O_DIRECTORY) or fail();
  }
  my @s = stat $d; @s && -d _ && $s[4] == $< or fail(); !$private || ($s[2] & 07777) == 0700 or fail();
  chdir $d or fail(); return $d;
}
# content first, resolved against the caller (before entering the project): byte for byte
my $content;
if ($cmode eq "stdin") { local $/; binmode STDIN; $content = <STDIN> // "" }
elsif ($cmode eq "file") {
  sysopen my $cf, $carg, O_RDONLY | O_NOFOLLOW | O_NONBLOCK or exit 0;
  my @s = stat $cf; @s && -f _ or exit 0;
  local $/; binmode $cf; $content = <$cf> // "";
}
defined $collab && length $collab or exit 0;
chdir $collab or exit 0;   # the project directory itself is Mercury-bound; everything below it is pinned
enter("state", 0); $AUDH = enter("audit", 1);
my %KINDS = map { $_ => 1 } qw(mercury-wake mercury-dispatch queue baton presence lock launch resume check session-start);
defined $kind && $KINDS{$kind} or fail();
# the canonical string form of the audit contract (packaging/audit/audit.pl canon_str), so records are canonical
my %SHORT = ("\"" => "\\\"", "\\" => "\\\\", "\b" => "\\b", "\f" => "\\f", "\n" => "\\n", "\r" => "\\r", "\t" => "\\t");
sub js { my ($s) = @_; $s =~ s/(["\\\x00-\x1f])/$SHORT{$1} \/\/ sprintf("\\u%04x", ord $1)/ge; return "\"$s\"" }
sub str { my ($b) = @_; my $t = $b; return utf8::decode($t) ? (js($b), 1) : (js(encode_base64($b, "")), 0) }
sub obj { my ($h) = @_; return "{" . join(",", map { js($_) . ":" . $h->{$_} } sort keys %$h) . "}" }
sub sidecar {   # bytes → "journal-content/<sha256><suffix>", a verified private file; a mismatching one is kept aside
  my ($bytes, $suffix) = @_;
  enter("journal-content", 1);
  my $name = sha256_hex($bytes) . $suffix;
  if (lstat $name) {
    my $good = 0;
    if (-f _ && !-l _ && sysopen(my $e, $name, O_RDONLY | O_NOFOLLOW | O_NONBLOCK)) {
      if (leaf_ok($e) && (stat $e)[7] == length $bytes) { local $/; binmode $e; my $have = <$e> // ""; $good = $have eq $bytes }
    }
    unless ($good) { rename $name, sprintf("%s.mismatch-%d-%d", $name, time, $$) or fail() }
    if ($good) { chdir $AUDH or fail(); return "journal-content/$name" }
  }
  my $tmp = ".$name.$$";
  sysopen my $s, $tmp, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600 or fail();
  my $off = 0; while ($off < length $bytes) { my $w = syswrite $s, $bytes, 1 << 20, $off; defined $w && $w > 0 or do { unlink $tmp; fail() }; $off += $w }
  close $s or do { unlink $tmp; fail() }; rename $tmp, $name or do { unlink $tmp; fail() };
  chdir $AUDH or fail(); return "journal-content/$name";
}
my (%labels, %b64);
for my $a (@kv) {
  my ($k, $v) = $a =~ /\A([a-z][a-z0-9_]*)=(.*)\z/s or next;
  my ($j, $ok) = str($v); $labels{$k} = $j; $b64{$k} = "true" unless $ok;
}
my $t = time;
my %rec = (schema => js("mjournal-v1"), kind => js($kind), ts => js(strftime("%Y-%m-%dT%H:%M:%S", gmtime int $t) . sprintf(".%03dZ", int(($t - int $t) * 1000))),
  pid => 0 + $$, labels => obj(\%labels), labels_b64 => obj(\%b64));
for my $e ([launch_id => "MERCURY_LAUNCH_ID"], [session_id => "MERCURY_SESSION_ID"], [task_id => "MERCURY_TASK_ID"], [agent => "MERCURY_AGENT"], [home => "MERCURY_HOME_RESOLVED"]) {
  my $v = $ENV{ $e->[1] }; $rec{ $e->[0] } = defined $v && length $v ? (str($v))[0] : "null";
}
$rec{$_} = "null" for qw(content content_b64 content_file content_bytes content_sha256 record_file record_bytes record_sha256);
if (defined $content) {
  my ($j, $ok) = str($content);
  $rec{ $ok ? "content" : "content_b64" } = $j;
  $rec{content_bytes} = length $content; $rec{content_sha256} = js(sha256_hex($content));
}
my $MAX = 65536;
my $line = obj(\%rec) . "\n";
if (length($line) > $MAX && defined $content) {   # large content: a verified sidecar first, then a record that names it
  $rec{content} = $rec{content_b64} = "null"; $rec{content_file} = js(sidecar($content, ".bin"));
  $line = obj(\%rec) . "\n";
}
if (length($line) > $MAX) {   # still too large (oversized labels or context): the whole record goes to a sidecar
  my $full = obj(\%rec);
  my %stub = map { $_ => "null" } keys %rec;
  @stub{qw(schema kind ts pid)} = @rec{qw(schema kind ts pid)}; $stub{labels} = $stub{labels_b64} = "{}";
  $stub{record_file} = js(sidecar($full, ".record.json")); $stub{record_bytes} = length $full; $stub{record_sha256} = js(sha256_hex($full));
  $line = obj(\%stub) . "\n";
}
# Publication: one append of one whole record. A journal that does not end on a line boundary (a torn earlier
# append) gets a newline first, so this record is always its own line; a torn append of ours is terminated
# where possible. Torn bytes stay in the journal as evidence.
sysopen my $f, "journal.ndjson", O_RDWR | O_CREAT | O_APPEND | O_NOFOLLOW | O_NONBLOCK, 0600 or fail();
leaf_ok($f) or fail();
# Producers serialize the boundary check with their append. The wait is bounded well inside the hard deadline,
# so contention fails observably (the counter) instead of silently at the alarm.
{ my $until = time + 3; until (flock($f, 6)) { fail() if time >= $until; select undef, undef, undef, 0.02 } }   # 6 = LOCK_EX|LOCK_NB
my $size = (stat $f)[7];
my $buf = $line;
if ($size > 0) { my $last = ""; sysseek($f, $size - 1, SEEK_SET) && sysread($f, $last, 1) == 1 or fail(); $buf = "\n" . $line if $last ne "\n" }
my $w = syswrite $f, $buf;
unless (defined $w && $w == length $buf) { syswrite $f, "\n" if defined $w && $w > 0; fail() }
close $f or fail();
# The deliveries of Mercury are also listed by digest, so a collector can tell a Mercury wake from an Operator prompt
# when both arrive through the pane as typed text (phase 2). Best effort: the record above is the evidence.
if ($kind eq "mercury-wake" && defined $content && sysopen(my $wd, "wake-digests", O_WRONLY | O_CREAT | O_APPEND | O_NOFOLLOW | O_NONBLOCK, 0600)) { syswrite $wd, sha256_hex($content) . "\n" if leaf_ok($wd) }
exit 0;
'

__audit_journal_impl() {
  audit_enabled || return 0
  local collab="${1:-}" kind="${2:-}"; shift 2 2>/dev/null || return 0
  [ -n "$collab" ] || return 0
  if [ "${1:-}" = "--content" ]; then
    local content="${2:-}"; shift 2 2>/dev/null || shift
    printf '%s' "$content" | perl -e "$__AUDIT_JOURNAL_PL" "$collab" "$kind" stdin - "$@"
  elif [ "${1:-}" = "--content-file" ]; then   # a file's bytes exactly (no command substitution, which drops final newlines)
    local cfile="${2:-}"; shift 2 2>/dev/null || shift
    perl -e "$__AUDIT_JOURNAL_PL" "$collab" "$kind" file "$cfile" "$@" </dev/null
  else
    perl -e "$__AUDIT_JOURNAL_PL" "$collab" "$kind" none - "$@" </dev/null
  fi
  return 0
}

# PUBLIC entry point. Structurally cannot abort, hang (bounded) or leak output into the caller.
audit_journal() {
  ( set +eu 2>/dev/null; __audit_journal_impl "$@" ) >/dev/null 2>&1 </dev/null || true
  return 0
}
