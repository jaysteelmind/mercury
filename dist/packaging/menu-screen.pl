# 2026-09-29 — protocol_version: 1
# Shared Mercury screen primitives (menu design language): colours, safe clipping, the wordmark header,
# rules, rows, buttons, footers and the raw terminal. Used by bin/mercury-import-ui. The launcher menu and
# the registration form keep their own key loops; their look is the reference these primitives follow.
package MercuryScreen;
use strict;
use warnings;
use utf8;
use POSIX qw(:termios_h);

our ($orange, $muted, $reset, $unicode) = ('', '', '', 0);
our ($height, $width) = (24, 80);

sub init_style {
  $unicode = (($ENV{LC_ALL} || $ENV{LC_CTYPE} || $ENV{LANG} || '') =~ /utf-?8/i) ? 1 : 0;
  ($orange, $muted, $reset) = ('', '', '');
  if (!$ENV{NO_COLOR} && ($ENV{TERM} || 'dumb') ne 'dumb') {
    my $term = ($ENV{COLORTERM} || '') . ':' . ($ENV{TERM} || '');
    $orange = $term =~ /truecolor|24bit|-direct/ ? "\e[1;38;2;204;85;0m" : $term =~ /256color/ ? "\e[1;38;5;166m" : "\e[1;33m";
    ($muted, $reset) = ("\e[2m", "\e[0m");
  }
}

# Terminal size from the given tty handle (stty reads the same tty even when stdout is captured).
sub dimensions {
  my ($tty) = @_;
  my $pid = open my $size, '-|';
  if (defined($pid) && !$pid) { open STDIN, '<&', $tty or exit 1; open STDERR, '>', '/dev/null'; exec 'stty', 'size'; exit 1 }
  if (defined $pid) { my $s = <$size> // ''; close $size; ($height, $width) = ($1, $2) if $s =~ /^(\d+)\s+(\d+)/ && $1 > 0 && $2 > 0 }
}

# Terminal-safe, width-bounded text: every C0/C1 control (including ESC) becomes a space.
sub safe { my ($s) = @_; $s //= ''; $s =~ s/[\x00-\x1f\x7f-\x9f]/ /g; return $s }
sub cells { my ($c) = @_; return $c =~ /\p{M}/ ? 0 : $c =~ /\p{East_Asian_Width=Wide}|\p{East_Asian_Width=Fullwidth}/ ? 2 : 1 }
sub clip {
  my ($s) = @_; $s = safe($s);
  my ($out, $n) = ('', 0); my $limit = $width > 1 ? $width - 1 : 1;
  for my $c (split //, $s) { my $w = cells($c); last if $n + $w > $limit; $out .= $c; $n += $w }
  return $out;
}
# Wrap long text (paths, messages) into width-bounded lines with an indent, never dropping content.
sub wrap {
  my ($indent, $s) = @_; $s = safe($s);
  my $limit = ($width > 1 ? $width - 1 : 1) - length($indent); $limit = 8 if $limit < 8;
  my @out;
  while (length $s) { my ($part, $n) = ('', 0);
    while (length $s) { my $c = substr($s, 0, 1); my $w = cells($c); last if $n + $w > $limit && length $part; $part .= $c; $n += $w; substr($s, 0, 1) = '' }
    push @out, $indent . $part }
  return @out ? @out : ($indent);
}
sub line { my ($s, $color) = @_; return ($color // '') . clip($s) . $reset }

# The Mercury header: wordmark, tagline, rule, then the muted screen title (with an optional right label).
sub header {
  my ($title, $right) = @_;
  my @h;
  if ($unicode && $width >= 30 && $height >= 18) {
    push @h, map { line('  ' . $_, $orange) } ('╔╦╗╔═╗╦═╗╔═╗╦ ╦╦═╗╦ ╦', '║║║║╣ ╠╦╝║  ║ ║╠╦╝╚╦╝', '╩ ╩╚═╝╩╚═╚═╝╚═╝╩╚═ ╩');
  } else { push @h, line('  MERCURY', $orange) }
  push @h, line('  For real engineers that code without limits') if $height >= 14;
  push @h, line(rule(), $muted) if $height >= 10;
  my $t = '  ' . $title;
  if (defined $right && length $right) {
    my $gap = $width - 2 - length($t) - length($right); $t .= ' ' x ($gap > 2 ? $gap : 2) . $right;
  }
  push @h, line($t, $muted);
  return @h;
}
sub rule { return '  ' . (($unicode ? '─' : '-') x ($width > 48 ? 46 : $width > 3 ? $width - 3 : 1)) }
sub pointer { return $unicode ? '›' : '>' }
sub row {
  my ($focused, $label) = @_;
  return line(($focused ? '  ' . pointer() . '  ' : '     ') . $label, $focused ? $orange : '');
}
sub button {
  my ($focused, $label, $disabled) = @_;
  my $b = '[ ' . $label . ' ]';
  return $muted . $b . $reset if $disabled;
  return $focused ? $orange . pointer() . ' ' . $b . $reset : '  ' . $b;
}
# A field shown as [value] with a reverse-video cursor while focused.
sub field {
  my ($label, $value, $focused, $cursor) = @_;
  my $room = $width - length($label) - 8; $room = 8 if $room < 8;
  my $start = $cursor - $room + 1; $start = 0 if $start < 0 || !$focused;
  my $shown = safe(substr($value, $start, $room)); $shown .= ' ' x ($room - length $shown) if length $shown < $room;
  if ($focused) { my $p = $cursor - $start; $p = length($shown) - 1 if $p >= length $shown; substr($shown, $p, 1) = "\e[7m" . substr($shown, $p, 1) . "\e[27m" }
  return ($focused ? $orange : '') . '  ' . $label . ' [' . $shown . ']' . $reset;
}

# Raw terminal ownership: enter/leave the alternate screen with bracketed paste, and fully restore.
my ($tty, $saved, $raw, $active);
sub open_tty {
  open $tty, '+<', '/dev/tty' or return;
  binmode $tty; my $fd = fileno $tty;
  $saved = POSIX::Termios->new; $saved->getattr($fd) or return;
  $raw = POSIX::Termios->new; $raw->getattr($fd);
  $raw->setlflag($raw->getlflag & ~(ICANON | ECHO | ISIG | IEXTEN));
  $raw->setiflag($raw->getiflag & ~(ICRNL | IXON));
  $raw->setcc(VMIN, 1); $raw->setcc(VTIME, 0);
  return $tty;
}
sub enter { return if $active; $raw->setattr(fileno $tty, TCSANOW); print STDERR "\e[?1049h\e[?25l\e[?2004h\e[H\e[2J"; $active = 1; flush_input() }
sub leave { return unless $active; print STDERR "\e[?2004l\e[?25h\e[?1049l"; $saved->setattr(fileno $tty, TCSANOW); $active = 0 }
sub flush_input { POSIX::tcflush(fileno $tty, POSIX::TCIFLUSH()) if $tty }
sub tty { return $tty }
# Paint over the previous frame (home, each line cleared to its end, then the rest below): a full-screen
# clear before every frame flickers. The alternate screen is cleared once, on enter.
sub draw { print STDERR "\e[H", join("\e[K\n", @_), "\e[K\e[J" }

1;
