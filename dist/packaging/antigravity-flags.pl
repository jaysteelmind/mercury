#!/usr/bin/env perl
# 2026-12-12 — protocol_version: 1: Antigravity CLI (agy 1.5.29) operator flags and launch argv (agentchange S3b).
# The Operator's MERCURY_ANTIGRAVITY_FLAGS, already split into literal words by bin/mercury's mercury_flag_argv
# (POSIX quoting, no expansion), arrive here NUL-separated on stdin. This is a finite table built from the S3a Q2
# observations of agy 1.5.29's parser (Go flag semantics): `-x` and `--x` are the same option; a value option takes
# `=value` or the next word; a boolean takes only `=true` / `=false`; there is no short clustering; names are
# case-sensitive; the first non-option word ends option parsing, and a subcommand word runs that subcommand.
# Everything not in the allow table is refused, in every form. agy validates no values, so Mercury checks them.
#
#   antigravity-flags.pl check                      < WORDS   -> the same words, NUL-separated (exit 0) or refusal
#   antigravity-flags.pl argv BIN PROMPT            < WORDS   -> the launch argv, NUL-separated
#   antigravity-flags.pl provenance                 < WORDS   -> "mode=<auto|accept-edits|unspecified> policy=<bypass|prompts>"
# A refusal prints one "mercury: ..." line on stderr and exits 2; nothing else is printed.
#
# Launch argv: env AGY_CLI_DISABLE_AUTO_UPDATE=true BIN [operator words] [--dangerously-skip-permissions] -i PROMPT.
#   - D2 (no-approval parity): --dangerously-skip-permissions is added unless the words already set it (any form)
#     or choose a --mode. An Operator --mode is kept, never forced back.
#   - AGY_CLI_DISABLE_AUTO_UPDATE=true is set for the agy process only (S3a Q9: only the value `true` disables the
#     background updater); the Operator's settings and installation are never touched.
#   - Every launch is a fresh conversation: all resume/continue forms are refused and nothing is recorded in the
#     conversation ledger (amendment §3).
#   - provenance reports the composed configuration (launch provenance, amendment §3a). It is not an observation of
#     agy's effective permission behaviour, and it does not qualify any configuration for automatic input.
use strict;
use warnings;

my %VALUE = (                       # allowed options that take a value => value check
    model      => sub { $_[0] =~ /\A[A-Za-z0-9][A-Za-z0-9._:\/ -]{0,127}\z/ },
    effort     => sub { $_[0] =~ /\A(?:none|low|medium|high|xhigh|max)\z/ },
    'log-file' => sub { length $_[0] && $_[0] !~ /\A-/ && $_[0] !~ /[\0\n]/ },
    mode       => sub { $_[0] =~ /\A(?:auto|accept-edits)\z/ },
);
my %BOOL = ('dangerously-skip-permissions' => 1);
my %REFUSED = (                     # known agy options refused in v1 => reason
    (map { $_ => 'it runs agy in print (non-interactive) mode; Mercury runs the interactive TUI' }
         qw(p print prompt input-format output-format json-schema print-timeout disable-slash-commands)),
    (map { $_ => 'the first prompt is Mercury\'s own (its onboarding prompt)' } qw(i prompt-interactive)),
    (map { $_ => 'it loads an existing conversation, whose project binding Mercury cannot verify; every Antigravity launch is a fresh conversation' }
         qw(r resume conversation c continue)),
    (map { $_ => 'it connects a remote agent or remote control' } qw(remote-agent remote-control)),
    (map { $_ => 'it redirects the workspace or project away from the bound repository' } qw(project new-project add-dir)),
    (map { $_ => 'it changes per-session settings, sandboxing or the agent, which are not qualified in v1' } qw(settings sandbox agent)),
    (map { $_ => 'it prints help or the version instead of starting the agent' } qw(h help v version)),
);

sub refuse { print STDERR "mercury: refusing MERCURY_ANTIGRAVITY_FLAGS: $_[0]\n"; exit 2 }

sub parse {
    my @w = @_; my (%seen, @out); my $i = 0;
    while ($i < @w) {
        my $word = $w[$i];
        refuse("'$word' is not an option (agy would treat it as an argument or a subcommand); only options are accepted")
            unless $word =~ /\A-/;
        refuse("'--' ends agy's options; nothing may follow it in a Mercury launch") if $word eq '--';
        refuse("'$word' is not a valid option form") if $word eq '-' || $word =~ /\A---/;
        my ($name, $eq, $val) = $word =~ /\A--?([^=]*)(=?)(.*)\z/s;
        refuse("'$word' is not a valid option form") unless length $name;
        if ($REFUSED{$name}) { refuse("'$word': $REFUSED{$name}") }
        if ($VALUE{$name}) {
            if (!$eq) {
                refuse("'$word' needs a value") if $i + 1 >= @w;
                $val = $w[++$i];
                refuse("'$word' needs a value (found '$val')") if $val =~ /\A-/;
            }
            refuse("--mode plan is not supported in v1 (a plan-mode pane cannot do the work it is given)") if $name eq 'mode' && $val eq 'plan';
            refuse("'$word': '$val' is not an accepted value for --$name") unless $VALUE{$name}->($val);
        } elsif ($BOOL{$name}) {
            refuse("'$word': a boolean option takes only =true or =false") if $eq && $val !~ /\A(?:true|false)\z/;
            $val = $eq ? $val : 'true';
        } else {
            refuse("'$word' is not an option Mercury supports for Antigravity (supported: --model, --effort, --log-file, --mode auto|accept-edits, --dangerously-skip-permissions)");
        }
        refuse("--$name is given more than once (which one agy uses is not established)") if $seen{$name}++;
        push @out, [$name, $val];
        $i++;
    }
    return \@out;
}

my $cmd = shift(@ARGV) // '';
my $in = do { local $/; <STDIN> } // '';
my @words = length $in ? split(/\0/, $in, -1) : ();
pop @words if @words && $words[-1] eq '' && $in =~ /\0\z/;
my $opts = parse(@words);
my %o = map { $_->[0] => $_->[1] } @$opts;
my $add_bypass = !exists $o{'dangerously-skip-permissions'} && !exists $o{mode};
if ($cmd eq 'check') {
    print "$_\0" for @words; exit 0;
} elsif ($cmd eq 'argv') {
    @ARGV == 2 or refuse('internal: argv needs BIN and PROMPT');
    my ($bin, $prompt) = @ARGV;
    $bin =~ m{\A/} or refuse('internal: the agy path must be absolute (resolved at preflight)');
    length $prompt or refuse('internal: empty onboarding prompt');
    print "$_\0" for ('env', 'AGY_CLI_DISABLE_AUTO_UPDATE=true', $bin, @words,
                      ($add_bypass ? '--dangerously-skip-permissions' : ()), '-i', $prompt);
    exit 0;
} elsif ($cmd eq 'provenance') {
    my $bypass = $add_bypass || ($o{'dangerously-skip-permissions'} // '') eq 'true';
    printf "mode=%s policy=%s\n", $o{mode} // 'unspecified', $bypass ? 'bypass' : 'prompts';
    exit 0;
}
refuse('internal: usage: antigravity-flags.pl check|argv BIN PROMPT|provenance');
