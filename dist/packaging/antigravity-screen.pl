#!/usr/bin/env perl
# 2026-12-12 — protocol_version: 1: Antigravity CLI (agy 1.5.29) screen classifier (agentchange S3c-1).
#   antigravity-screen.pl < PLAIN_SCREEN   -> one line: "STATE MODE"
# STATE: idle | draft | busy | trust | signin | exit-hint | unknown.
# MODE (the observed footer mode, only for idle/draft): auto | accept-edits | plan | unlabeled | -.
# Built only from the S3a part 2 captures (fixtures-o1, accepted as partial evidence):
#   - the input box is the LAST pair of full-width rules (U+2500) directly above the footer; its first row starts
#     with `>`, continuation rows with two spaces. Earlier conversation turns use the same ruled shape, so only the
#     box directly above the footer counts;
#   - idle footer: `? for shortcuts` then, right-aligned, `<mode> · <model> · <effort>`, or `<model> · <effort>`
#     for the unlabeled mode (its name is unestablished and is never guessed);
#   - an empty input row is `>` alone or exactly the hint of the footer's mode;
#   - (r2, codex.s3c1-r1 F2) structure is checked whole: both box rules have the same width W (>= 20), the footer
#     line ends exactly at column W (it is right-aligned to the pane width), no box row is wider than W, the model
#     field is a plain name and the effort one of none|low|medium|high|xhigh|max;
#   - while the input holds text the footer has no `? for shortcuts`, only the mode field: a draft;
#   - busy: a `<braille spinner> Generating...` line. A footer `esc to cancel` without it (e.g. the slash-command
#     menu) is not proof of work and is `unknown`;
#   - the folder-trust dialog and the sign-in screen are their own states;
#   - `press ctrl+c again to exit` in the footer is the exit hint.
# Anything else, including any structure not seen in the captures, is `unknown`. The classifier only describes
# the screen; whether a state admits automatic input is the coordinator's qualification gate (bin/mercury-live).
use strict;
use warnings;
use utf8;
binmode STDIN, ':encoding(UTF-8)'; binmode STDOUT, ':encoding(UTF-8)';

# A launch-bound check uses the current visible pane only. Never use history
# or a matching footer from a different session, launch or copy-mode pane.
my ($kind,$purpose,$pane,$expected)=@ARGV;
if (length($pane//'')) {
    my $launch=$ENV{MERCURY_LAUNCH_ID}//'';
    length($launch) && $pane =~ /\A%\d+\z/ or exit 1;
    alarm 3;
    open my $meta,'-|','tmux','display-message','-p','-t',$pane,
        '#{pane_id}:#{pane_pid}:#{pane_dead}:#{pane_in_mode}:#{@mercury_input}' or exit 1;
    my $line=<$meta>//''; close $meta or exit 1;
    $line =~ /\A\Q$pane\E:(\d+):0:0:\Q$launch:$kind:$pane\E:\1\n\z/ or exit 1;
    open STDIN,'-|','tmux','capture-pane','-p','-t',$pane or exit 1;
    binmode STDIN, ':encoding(UTF-8)';
}
my %HINT = (
    'auto'         => 'Auto mode: edits & safe commands auto-approved (shift+tab to cycle)',
    'plan'         => 'Plan mode: research & plan only (shift+tab to cycle)',
    'accept-edits' => 'Accept-edits mode: file edits auto-approved (shift+tab to cycle)',
);
my $screen=do { local $/; <STDIN> } // '';
if (length($pane//'')) {close STDIN or exit 1; alarm 0}
my @lines = map { my $l = $_; $l =~ s/\s+\z//; $l } split /\n/, $screen;
pop @lines while @lines && $lines[-1] eq '';
sub say_ { print "$_[0] $_[1]\n"; exit 0 }
my $all = join "\n", @lines;
say_('unknown', '-') unless @lines;
if ($all =~ /^\s*Do you trust the contents of this project\?\s*$/m) { say_('trust', '-') }
if ($all =~ /You are currently not signed in|^\s*\S\s+Signing in\.\.\.\s*$/m) { say_('signin', '-') }

my $rule = qr/\A\x{2500}{20,}\z/;
if (($kind//'') eq 'symi') {
    # Symi shows only the last two rows at the end of a long draft. Never
    # authorize Return from a suffix. Account for tmux trimming a wrap space.
    my @raw=split /\n/,$screen;
    if (defined $expected) {
        utf8::decode($expected) or exit 1;
        my $rows=@raw>=4 && $raw[-4] =~ $rule ? 1 : 2;
        say_('unknown','-') unless @raw>=3+$rows && $raw[-3-$rows] =~ $rule;
        my @box=@raw[-2-$rows..-3];
        say_('pending','-') if $rows==1 && !length($box[0]) && $raw[-4] eq $raw[-2] && $raw[-1] =~ / · Ready\z/;
        say_('draft','-') if grep { !length } @box;
        say_('draft','-') unless length($expected) &&
            (join('',@box) eq $expected || join(' ',@box) eq $expected);
        # Apply the same startup, footer and dialog checks as before typing.
        splice @raw,-2-$rows,$rows,'';
        $all=join "\n",@raw;
    }
    # Symi replaces the initial context label with used / capacity after
    # the first turn. Narrow layouts compact both the label and the meter.
    my $tokens=qr/[0-9]+(?:\.[0-9])?[KM]?/;
    my $empty_context=qr/(?:context|ctx) —|—(?: \/ |\/)$tokens/;
    my $meter=qr/(?:$empty_context|context [0-9]+%|~$tokens \/ $tokens|~[0-9]+% ctx)/;
    say_('unknown','-') unless @raw>=4 && $raw[-4] =~ $rule && $raw[-2] eq $raw[-4]
        && $raw[-1] =~ /\A.+ · $meter · Ready\z/;
    say_('draft','-') if length $raw[-3];
    # The inline slash menu can appear above a Ready editor.
    say_('unknown','-') if @raw>=5 && $raw[-5] =~ m{^\s*/.* · ↑/↓};
    my $fresh=$all =~ /^Welcome to SYMI CLI$/m && $all =~ /^New session · Local workspace$/m;
    say_('unknown','-') if $purpose eq 'startup' && (!$fresh ||
        $all !~ /^New session · Local workspace\n(?:\n|\/models change model · \/work view activity\n)*\x{2500}{20,}\n\n\x{2500}{20,}\n[^\n]+\z/m);
    say_('unknown','-') if $purpose eq 'wake' && $fresh && $all =~ / · (?:$empty_context) · Ready\z/;
    say_(defined($expected)?'owned':'idle','auto');
}
say_('unknown','-') if defined($kind) && ($kind ne 'antigravity' || $purpose ne 'wake'
    || $all =~ /^\s*┃\s*esc to dismiss/im);
my $footer = $lines[-1];
my $f = $footer; $f =~ s/\A\s+//;
my $spin = qr/\A\s*[\x{2800}-\x{28FF}]\s+Generating\.\.\.\z/;
say_('busy', '-') if grep { $_ =~ $spin } @lines;
say_('exit-hint', '-') if $f =~ /\Apress ctrl\+c again to exit(?:\s{2,}.*)?\z/;
my ($right, $shortcuts);
if ($f =~ /\A\? for shortcuts(?:\s{2,}(.+))?\z/) { ($right, $shortcuts) = ($1 // '', 1) }
elsif ($footer =~ /\A\s{2,}(\S.*)\z/ && $f !~ /\A(?:esc to cancel|press ctrl)/) { ($right, $shortcuts) = ($1, 0) }
else { say_('unknown', '-') }
my @parts = split / \x{00b7} /, $right, -1;
my $mode;
if (@parts == 3 && $parts[0] =~ /\A(auto|accept-edits|plan)\z/) { $mode = $1; shift @parts }
elsif (@parts == 2 && $parts[0] !~ /\A(?:auto|accept-edits|plan)\z/) { $mode = 'unlabeled' }
else { say_('unknown', '-') }
my ($model, $effort) = @parts;
say_('unknown', '-') unless $model =~ /\A[A-Za-z0-9](?:[A-Za-z0-9._()-]| (?! ))*[A-Za-z0-9)]\z/ && length($model) <= 64
    && $effort =~ /\A(?:none|low|medium|high|xhigh|max)\z/;

# the box directly above the footer
my $i = $#lines - 1;
say_('unknown', '-') unless $i >= 2 && $lines[$i] =~ $rule;
my @box;
for (my $j = $i - 1; $j >= 0; $j--) {
    last if $lines[$j] =~ $rule;
    unshift @box, $lines[$j];
    say_('unknown', '-') if $j == 0;
}
my $j0 = $i - @box - 1;    # the upper rule
my $w = length $lines[$i];
say_('unknown', '-') unless $j0 >= 0 && length($lines[$j0]) == $w && length($footer) == $w && !grep { length($_) > $w } @box;
say_('unknown', '-') unless @box && $box[0] =~ /\A>(?: (.*))?\z/;
my $row = $1 // '';
for (@box[1 .. $#box]) { say_('unknown', '-') unless /\A  \S/ || $_ eq '' }
my $empty = @box == 1 && ($row eq '' || (exists $HINT{$mode} && $row eq $HINT{$mode}));
# a hint of ANOTHER mode in the input row is inconsistent with the footer: never idle
say_('unknown', '-') if @box == 1 && grep { $row eq $HINT{$_} && $_ ne $mode } keys %HINT;
# an empty box shows `? for shortcuts`; a box holding text does not
say_('unknown', '-') if $empty != $shortcuts;
say_($empty ? 'idle' : 'draft', $mode);
