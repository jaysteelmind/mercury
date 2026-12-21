#!/usr/bin/env perl
# 2026-10-02 — protocol_version: 1
# Mercury audit store, record contract (maudit-v1; packaging/audit/SCHEMA.md): canonical form, identities,
# validation against the closed vocabulary (registry.tsv) and day-file chain verification. Core Perl only.
#   audit.pl canon                          < JSON           canonical form of one JSON value
#   audit.pl genesis STORE_ID DAY                            genesis chain value of a day file
#   audit.pl event-id IDENTITY GENERATION START END DIGEST DISCRIMINATOR
#   audit.pl chain-hash PREV                < EVENT-JSON     chain hash of one event
#   audit.pl validate FILE...                                every line is a valid event (exit 1 on the first error)
#   audit.pl verify-chain STORE_ID DAY FILE                  canonical lines, chain links and increasing seq
use strict;
use warnings;
use B ();
use Digest::SHA qw(sha256_hex);
use Encode qw(encode decode);
use FindBin;
use JSON::PP ();

my $REGISTRY = "$FindBin::RealBin/registry.tsv";
my $json = JSON::PP->new->utf8->allow_nonref;

sub fail { print STDERR "audit: $_[0]\n"; exit 1 }

# ---- canonical form (SCHEMA.md §4) ----
sub is_bool { JSON::PP::is_bool($_[0]) }
sub is_num {
  my ($v) = @_; return 0 if ref $v || !defined $v;
  my $f = B::svref_2object(\$v)->FLAGS;
  return ($f & (B::SVp_IOK | B::SVp_NOK)) && !($f & B::SVp_POK) ? 1 : 0;
}
sub canon_str {
  my ($s) = @_; my %short = ("\"" => '\\"', "\\" => '\\\\', "\b" => '\\b', "\f" => '\\f', "\n" => '\\n', "\r" => '\\r', "\t" => '\\t');
  $s =~ s/(["\\\x00-\x1f])/$short{$1} \/\/ sprintf('\\u%04x', ord $1)/ge;
  return "\"$s\"";
}
sub canon {
  my ($v) = @_;
  return 'null' unless defined $v;
  return $v ? 'true' : 'false' if is_bool($v);
  if (ref $v eq 'ARRAY') { return '[' . join(',', map { canon($_) } @$v) . ']' }
  if (ref $v eq 'HASH') { return '{' . join(',', map { canon_str($_) . ':' . canon($v->{$_}) } sort keys %$v) . '}' }
  if (is_num($v)) { die "float value not allowed\n" unless "$v" =~ /\A-?(?:0|[1-9][0-9]*)\z/; return "$v" }
  return canon_str($v);
}
# Lossless UTF-8 (perl's internal encoder): strict Encode would substitute noncharacters such as U+FFFF.
sub enc { my ($s) = @_; utf8::encode($s); return $s }
sub canon_bytes { enc(canon($_[0])) }
sub genesis { sha256_hex(enc("maudit-v1 genesis\n$_[0]\n$_[1]")) }
sub chain_hash {
  my ($prev, $ev) = @_; my %e = %$ev; delete $e{hash};
  return sha256_hex(enc($prev) . "\n" . canon_bytes(\%e));
}
# Each field is length-prefixed (<decimal byte length>:<bytes>), so no value can shift into another field.
sub event_id {
  my ($identity, $gen, $start, $end, $digest, $disc) = @_;
  return sha256_hex('maudit-v1' . join('', map { my $b = enc($_); length($b) . ':' . $b } $identity, $gen, "$start-$end", $digest, $disc));
}
# Source fields that enter identities: non-empty, no control characters; generation is dev:inode:epoch.
sub identity_field_ok { my ($v) = @_; return defined $v && !ref $v && length $v && $v !~ /[\x00-\x1f\x7f]/ }
sub generation_ok { my ($v) = @_; return defined $v && !ref $v && $v =~ /\A(?:0|[1-9][0-9]*):(?:0|[1-9][0-9]*):(?:0|[1-9][0-9]*)\z/ }

# ---- exact number domain (SCHEMA §4): signed 64-bit integers only, checked on the JSON text itself before
# any decoding, so a lossy conversion can never turn a fraction or an out-of-range value into an integer ----
my $I64MAX = '9223372036854775807';
sub int_in_range {
  my ($t) = @_; my $neg = $t =~ s/\A-//; my $lim = $neg ? '9223372036854775808' : $I64MAX;
  return length($t) < length($lim) || (length($t) == length($lim) && $t le $lim);
}
sub number_tokens_ok {
  my ($text) = @_;
  (my $bare = $text) =~ s/"(?:[^"\\]|\\.)*"/""/gs;   # string contents are text, not numbers
  while ($bare =~ /(-?[0-9][0-9.eE+-]*)/g) {
    my $t = $1;
    $t =~ /\A-?(?:0|[1-9][0-9]*)\z/ or return "number $t is not an integer (only signed 64-bit integers are allowed)";
    int_in_range($t) or return "integer $t is outside the supported signed 64-bit range";
  }
  return '';
}
sub decode_exact {   # returns (ok, value, error); a valid JSON null decodes to (1, undef)
  my ($text) = @_;
  my $why = number_tokens_ok($text); return (0, undef, $why) if length $why;
  my $v; my $ok = eval { $v = $json->decode($text); 1 };
  return $ok ? (1, $v, '') : (0, undef, 'invalid JSON');
}

# ---- vocabulary ----
my (%reg, %label_type, %label_kinds, %link_type, %kind_requires, @actor_class);
sub load_registry {
  open my $f, '<:encoding(UTF-8)', $REGISTRY or fail("cannot read $REGISTRY: $!");
  while (<$f>) {
    chomp; next if /^#/ || !length;
    my ($type, $name, $vtype, $applies) = split /\t/;
    $reg{$type}{$name} = 1;
    if ($type eq 'label') { $label_type{$name} = $vtype; $label_kinds{$name} = { map { $_ => 1 } split /,/, $applies } }
    if ($type eq 'link') { $link_type{$name} = $vtype }
    if ($type eq 'actor-class') { $vtype =~ /\Apattern:(.+)\z/ or fail("bad actor-class row $name"); my $re = $1; push @actor_class, qr/\A(?:$re)\z/ }
    if ($type eq 'kind' && $vtype =~ /\Arequires:(\S+)\z/) { $kind_requires{$name} = $1 }
  }
}

# ---- validation (SCHEMA.md §1-§3) ----
my @ENVELOPE = qw(schema event_id seq ingested ts host home project_id task_id launch_id session_id actor role kind labels summary content links flags source prev hash);
my $HEX = qr/\A[0-9a-f]{64}\z/; my $TIME = qr/\A\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z\z/;
sub real_time {   # an actual UTC calendar time, not just digits in the right places
  my ($t) = @_; return 0 unless defined $t && !ref $t;
  my ($Y, $M, $D, $h, $m, $sec) = $t =~ /\A(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)\.\d{3}Z\z/ or return 0;
  return 0 unless $M >= 1 && $M <= 12 && $h < 24 && $m < 60 && $sec < 60 && $D >= 1;
  my @dim = (31, (($Y % 4 == 0 && $Y % 100 != 0) || $Y % 400 == 0) ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31);
  return $D <= $dim[$M - 1];
}
sub is_str { defined $_[0] && !ref $_[0] && !is_num($_[0]) }
# Inspect a copy: stringifying the caller's value would mark it as a string and change its canonical form.
sub is_int { my ($v) = @_; return 0 unless defined $v && is_num($v); my $s = "$v"; return $s =~ /\A-?(?:0|[1-9][0-9]*)\z/ }
sub no_floats {
  my ($v) = @_;
  if (ref $v eq 'HASH') { no_floats($_) for values %$v } elsif (ref $v eq 'ARRAY') { no_floats($_) for @$v }
  elsif (is_num($v) && "$v" !~ /\A-?(?:0|[1-9][0-9]*)\z/) { die "float value not allowed\n" }
}
sub check_event {
  my ($e) = @_;
  ref $e eq 'HASH' or die "not a JSON object\n";
  no_floats($e);
  my %want = map { $_ => 1 } @ENVELOPE;
  for (@ENVELOPE) { exists $e->{$_} or die "missing key $_\n" }
  for (keys %$e) { $want{$_} or die "unexpected key $_\n" }
  $e->{schema} eq 'maudit-v1' or die "schema must be maudit-v1\n";
  for (qw(event_id prev hash)) { is_str($e->{$_}) && $e->{$_} =~ $HEX or die "$_ must be 64 lowercase hex digits\n" }
  is_int($e->{seq}) && $e->{seq} >= 1 or die "seq must be an integer >= 1\n";
  is_str($e->{ingested}) && real_time($e->{ingested}) or die "ingested must be a real UTC millisecond timestamp\n";
  !defined $e->{ts} || (is_str($e->{ts}) && real_time($e->{ts})) or die "ts must be null or a real UTC millisecond timestamp\n";
  is_str($e->{host}) or die "host must be a string\n";
  for (qw(home project_id task_id launch_id session_id)) { !defined $e->{$_} || is_str($e->{$_}) or die "$_ must be a string or null\n" }
  is_str($e->{actor}) && ($reg{actor}{$e->{actor}} || grep { $e->{actor} =~ $_ } @actor_class) or die "unregistered actor\n";
  !defined $e->{role} || (is_str($e->{role}) && $e->{role} =~ /\A(?:lead|reviewer)\z/) or die "role must be lead, reviewer or null\n";
  is_str($e->{kind}) && $reg{kind}{$e->{kind}} or die "unregistered kind\n";
  is_str($e->{summary}) or die "summary must be a string\n";
  ref $e->{labels} eq 'HASH' or die "labels must be an object\n";
  for my $k (sort keys %{ $e->{labels} }) {
    my $t = $label_type{$k} // die "unregistered label $k\n";
    $label_kinds{$k}{'*'} || $label_kinds{$k}{ $e->{kind} } or die "label $k does not apply to kind $e->{kind}\n";
    my $v = $e->{labels}{$k}; next unless defined $v;
    if ($t eq 'string') { is_str($v) or die "label $k must be a string\n" }
    elsif ($t eq 'integer') { is_int($v) or die "label $k must be an integer\n" }
    elsif ($t eq 'boolean') { is_bool($v) or die "label $k must be a boolean\n" }
    elsif ($t =~ /\Aenum:(.*)\z/) { my %ok = map { $_ => 1 } split /\|/, $1; is_str($v) && $ok{$v} or die "label $k must be one of $1\n" }
  }
  my $c = $e->{content}; ref $c eq 'HASH' && join(',', sort keys %$c) eq 'blob,bytes,complete_inline,inline' or die "content must have exactly inline, blob, bytes, complete_inline\n";
  !defined $c->{inline} || is_str($c->{inline}) or die "content.inline must be a string or null\n";
  !defined $c->{blob} || (is_str($c->{blob}) && $c->{blob} =~ /\Asha256:[0-9a-f]{64}\z/) or die "content.blob must be null or sha256:<hex64>\n";
  is_int($c->{bytes}) && $c->{bytes} >= 0 or die "content.bytes must be an integer >= 0\n";
  is_bool($c->{complete_inline}) or die "content.complete_inline must be a boolean\n";
  # SCHEMA §1 content forms: none (null, null, 0, true); complete text (text, null, its length, true);
  # long text (a 4093-4096-byte prefix cut on a character boundary, blob, more than 4096, false);
  # binary (null, blob, more than 0, false).
  my $ilen = defined $c->{inline} ? length(enc($c->{inline})) : 0;
  $ilen <= 4096 or die "content.inline exceeds 4096 bytes\n";
  if (!defined $c->{inline} && !defined $c->{blob}) { $c->{bytes} == 0 && $c->{complete_inline} or die "content without text or blob must have bytes 0 and complete_inline true\n" }
  elsif (!defined $c->{inline}) { !$c->{complete_inline} && $c->{bytes} > 0 or die "binary content (blob only) must have bytes > 0 and complete_inline false\n" }
  elsif ($c->{complete_inline}) { !defined $c->{blob} && $ilen == $c->{bytes} or die "complete inline content has no blob and bytes equal to its length\n" }
  else {
    defined $c->{blob} or die "incomplete inline content needs a blob\n";
    $c->{bytes} > 4096 && $ilen >= 4093 or die "an incomplete preview must be the first 4093-4096 bytes of content longer than 4096 bytes\n";
  }
  ref $e->{links} eq 'HASH' or die "links must be an object\n";
  for (sort keys %{ $e->{links} }) {
    $reg{link}{$_} or die "unregistered link $_\n"; my $v = $e->{links}{$_}; next unless defined $v;
    is_str($v) or die "link $_ must be a string or null\n";
    if ($link_type{$_} eq 'event-id') { $v =~ $HEX or die "link $_ must be an event id (64 hex digits)\n" }
    else { $v =~ /\A[a-z0-9-]+:[^:\s]+:\S+\z/ or die "link $_ must be a namespaced native id (<source-kind>:<session>:<id>)\n" }
  }
  if (my $need = $kind_requires{ $e->{kind} }) { defined $e->{links}{$need} or die "kind $e->{kind} requires links.$need\n" }
  ref $e->{flags} eq 'ARRAY' or die "flags must be an array\n";
  my @f = @{ $e->{flags} }; for (@f) { is_str($_) && $reg{flag}{$_} or die "unregistered flag\n" }
  join("\n", @f) eq join("\n", sort { $a cmp $b } keys %{ { map { $_ => 1 } @f } }) or die "flags must be sorted and unique\n";
  my $s = $e->{source}; ref $s eq 'HASH' && join(',', sort keys %$s) eq 'coverage,digest,discriminator,format,generation,identity,kind,parser_version,range' or die "source must have exactly kind, identity, generation, range, digest, discriminator, format, parser_version, coverage\n";
  is_str($s->{kind}) && $reg{'source-kind'}{ $s->{kind} } or die "unregistered source kind\n";
  is_str($s->{coverage}) && $reg{coverage}{ $s->{coverage} } or die "unregistered coverage\n";
  for (qw(identity discriminator parser_version)) { is_str($s->{$_}) && identity_field_ok($s->{$_}) or die "source.$_ must be a non-empty string without control characters\n" }
  is_str($s->{generation}) && generation_ok($s->{generation}) or die "source.generation must be dev:inode:epoch\n";
  !defined $s->{format} || is_str($s->{format}) or die "source.format must be a string or null\n";
  ref $s->{range} eq 'ARRAY' && @{ $s->{range} } == 2 && is_int($s->{range}[0]) && is_int($s->{range}[1]) && 0 <= $s->{range}[0] && $s->{range}[0] <= $s->{range}[1] or die "source.range must be [start, end] with 0 <= start <= end\n";
  is_str($s->{digest}) && $s->{digest} =~ /\Asha256:[0-9a-f]{64}\z/ or die "source.digest must be sha256:<hex64>\n";
  event_id($s->{identity}, $s->{generation}, @{ $s->{range} }, $s->{digest}, $s->{discriminator}) eq $e->{event_id} or die "event_id does not match its source\n";
  return 1;
}

sub lines_of {
  my ($file) = @_; open my $f, '<:raw', $file or fail("cannot read $file: $!");
  local $/; my $all = <$f>; length $all or return ();
  $all =~ /\n\z/ or fail("$file: last line is incomplete");
  return split /\n/, $all, -1;
}

# Command line (only when run directly; packaging/audit/store.pl loads the functions above).
unless (caller) {
my $cmd = shift // '';
if ($cmd eq 'canon') { local $/; my $in = <STDIN>; my ($ok, $v, $why) = decode_exact($in); $ok or fail($why); my $c = eval { canon_bytes($v) } // fail($@ =~ s/\n//r); print $c, "\n" }
elsif ($cmd eq 'genesis' && @ARGV == 2) { print genesis(@ARGV), "\n" }
elsif ($cmd eq 'event-id' && @ARGV == 6) {
  my @a = map { my $x = $_; utf8::decode($x); $x } @ARGV;
  identity_field_ok($a[0]) && generation_ok($a[1]) && $a[2] =~ /\A[0-9]+\z/ && $a[3] =~ /\A[0-9]+\z/ && $a[4] =~ /\Asha256:[0-9a-f]{64}\z/ && identity_field_ok($a[5]) or fail('invalid identity fields (see SCHEMA.md section 3)');
  print event_id(@a), "\n";
}
elsif ($cmd eq 'chain-hash' && @ARGV == 1) { local $/; my $in = <STDIN>; my ($ok, $v, $why) = decode_exact($in); $ok or fail($why); print chain_hash($ARGV[0], $v), "\n" }
elsif ($cmd eq 'validate' && @ARGV) {
  load_registry();
  for my $file (@ARGV) {
    my @l = lines_of($file); pop @l;
    for my $i (0 .. $#l) {
      my ($ok, $e, $why) = decode_exact($l[$i]); $ok or fail("$file line " . ($i + 1) . ": $why");
      eval { check_event($e) } or fail("$file line " . ($i + 1) . ': ' . ($@ =~ s/\n\z//r));
    }
  }
}
elsif ($cmd eq 'verify-chain' && @ARGV == 3) {
  my ($store, $day, $file) = @ARGV;
  my @l = lines_of($file); pop @l;
  my ($prev, $seq) = (genesis($store, $day), 0);
  for my $i (0 .. $#l) {
    my $n = $i + 1;
    my ($ok, $e, $why) = decode_exact($l[$i]); $ok or fail("$file line $n: $why");
    ref $e eq 'HASH' or fail("$file line $n: not an object");
    my $c = eval { canon_bytes($e) } // fail("$file line $n: " . ($@ =~ s/\n\z//r));
    $c eq $l[$i] or fail("$file line $n: not in canonical form");
    for (qw(prev hash)) { is_str($e->{$_}) && $e->{$_} =~ $HEX or fail("$file line $n: $_ is not 64 hex digits") }
    $e->{prev} eq $prev or fail("$file line $n: chain broken (prev does not match the previous event)");
    chain_hash($prev, $e) eq $e->{hash} or fail("$file line $n: chain broken (hash does not match the event)");
    is_int($e->{seq}) && $e->{seq} > $seq or fail("$file line $n: seq does not increase");
    ($prev, $seq) = ($e->{hash}, $e->{seq});
  }
  print scalar(@l), " events, terminal hash $prev\n";
}
else { print STDERR "usage: audit.pl canon | genesis STORE DAY | event-id I G S E D X | chain-hash PREV | validate FILE... | verify-chain STORE DAY FILE\n"; exit 2 }
}
1;
