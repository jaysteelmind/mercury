# 2026-12-09 — protocol_version: 1: agent-kind registry reader (agentchange S1).
# Perl reader for the agent-kind registry block in bin/mercury-live (the single source of the data;
# its shell reader is agent_kinds_load there). Both apply the same validation; an invalid or missing
# registry is refused as a whole (fail closed). Validation is defined on bytes (the file is read raw,
# never decoded), so it matches the shell reader, which validates under LC_ALL=C. Glyph rules: see the
# registry header in bin/mercury-live.
package MercuryAgentKinds;
use strict;
use warnings;

our @FIELDS=qw(participant glyph process);
my $C=qr/[\x80-\xbf]/;
our $GLYPH_UTF8=qr/\A(?:[\x21-\x7e]|[\xc2-\xdf]$C|\xe0[\xa0-\xbf]$C|[\xe1-\xec\xee\xef]$C$C|\xed[\x80-\x9f]$C|\xf0[\x90-\xbf]$C$C|[\xf1-\xf3]$C$C$C|\xf4[\x80-\x8f]$C$C)+\z/;
our $GLYPH_BAD=qr/\xc2[\x80-\xa0]|\xe1\x9a\x80|\xe1\xa0\x8e|\xe2\x80[\x80-\x8f]|\xe2\x80[\xa8-\xaf]|\xe2\x81[\x9f-\xaf]|\xe3\x80\x80|\xef\xbb\xbf/;

# load_live(PATH to bin/mercury-live) -> ({kind => {field => value}}, undef) or (undef, error)
sub load_live {
 my ($path)=@_;
 open(my $fh,'<:raw',$path) or return (undef,"cannot read agent-kind registry");
 my $all=do { local $/; <$fh> };
 close $fh;
 return (undef,"cannot read agent-kind registry") unless defined $all;
 return load_source($all);
}

# Parse already observed source bytes; bounded/anchored readers own their IO.
sub load_source {
 my ($all)=@_;
 return (undef,"cannot read agent-kind registry") unless defined($all) && !ref($all);
 # A NUL byte anywhere refuses the registry: bash drops NUL while parsing the coordinator, so the
 # shell reader refuses any NUL-containing source too (same rule, checked on its raw file).
 return (undef,"agent-kind registry source contains a NUL byte") if index($all,"\0")>=0;
 my ($in,$text,$closed)=(0,undef,0);
 for my $line (split /(?<=\n)/,$all) {
  $line =~ s/\r?\n\z//;
  if (!$in) { if ($line eq "AGENT_KINDS_REGISTRY='") { return (undef,"duplicate agent-kind registry") if defined $text; $in=1; $text='' } next }
  if ($line eq "'") { $in=0; $closed=1; next }
  $text.="$line\n";
 }
 return (undef,"agent-kind registry unavailable") unless defined $text && $closed && !$in;
 return load_text($text);
}

# load_text(TEXT) -> ({kind => {field => value}}, undef) or (undef, error)
sub load_text {
 my ($text)=@_;
 return (undef,"agent-kind registry is not bytes") if utf8::is_utf8($text) && !utf8::downgrade($text,1);
 my (%k,%participant,%glyph);my %field=map {$_=>1} @FIELDS;
 for my $line (split /\n/,$text) {
  $line =~ s/\r\z//;
  next if $line eq '' || $line =~ /^#/;
  my @c=split /\t/,$line,-1;
  return (undef,"malformed registry row") unless @c==3;
  my ($kind,$f,$v)=@c;
  return (undef,"invalid kind name") unless $kind =~ /\A[a-z][a-z0-9]{0,23}\z/;
  return (undef,"unknown registry field") unless $field{$f};
  return (undef,"empty registry value") unless length $v;
  return (undef,"duplicate registry field") if exists $k{$kind}{$f};
  if ($f eq 'participant') {
   return (undef,"invalid participant id") unless $v =~ /\A[a-z][a-z0-9-]{0,39}\z/;
   return (undef,"duplicate participant id") if $participant{$v}++;
  } elsif ($f eq 'glyph') {
   return (undef,"invalid glyph") unless $v =~ $GLYPH_UTF8 && $v !~ $GLYPH_BAD;
   return (undef,"invalid glyph") if $v =~ /[\[\]\\.^\$*+?(){}|\/]/;
   return (undef,"duplicate glyph") if $glyph{$v}++;   # D1: glyphs are unique across kinds
  } elsif ($f eq 'process') {
   return (undef,"invalid process pattern") unless $v =~ /\A[A-Za-z0-9_.-]+\z/;
  }
  $k{$kind}{$f}=$v;
 }
 return (undef,"empty agent-kind registry") unless %k;
 for my $kind (keys %k) { for (@FIELDS) { return (undef,"incomplete registry kind") unless exists $k{$kind}{$_} } }
 return (\%k,undef);
}

# input_observed(KIND) -> true when Mercury reads this kind's native transcripts: the prompt indicator and audit
# capture exist only for claude and codex (agentchange S3c-2). Every other kind, antigravity included, is shown as
# unsupported on those surfaces rather than silently absent.
our %INPUT_OBSERVED = (claude => 1, codex => 1);
sub input_observed { return $INPUT_OBSERVED{$_[0] // ''} ? 1 : 0 }

# participant_kind(REGISTRY, PARTICIPANT) -> kind or undef
sub participant_kind {
 my ($k,$p)=@_;
 for (sort keys %$k) { return $_ if $k->{$_}{participant} eq $p }
 return undef;
}

# kind_process_matches(REGISTRY, KIND, COMMAND) -> true when COMMAND's executable basename is KIND's program
# (agentchange S2d-2b: callers that know the seat's kind need not map through a default participant).
sub kind_process_matches {
 my ($k,$kind,$cmd)=@_;
 return 0 unless defined($kind) && $k->{$kind} && defined $cmd;
 my $name=quotemeta $k->{$kind}{process};
 return $cmd =~ m{(?:^|/)$name(?:$|[- ])} ? 1 : 0;
}

# process_matches(REGISTRY, PARTICIPANT, COMMAND) -> true when COMMAND's executable basename is the
# participant's kind program (NAME, or a NAME- / NAME<space> prefix such as a platform-suffixed binary).
sub process_matches {
 my ($k,$p,$cmd)=@_;
 my $kind=participant_kind($k,$p);
 return 0 unless defined $kind && defined $cmd;
 my $name=quotemeta $k->{$kind}{process};
 return $cmd =~ m{(?:^|/)$name(?:$|[- ])} ? 1 : 0;
}

1;
