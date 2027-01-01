#!/usr/bin/env perl
# 2026-12-12 — protocol_version: 1: Antigravity CLI preflight and executable identity (agentchange S3b).
#
#   antigravity-preflight.pl preflight BIN [TIMEOUT_SECONDS]
#       Resolves BIN (a path, or a name searched on the caller's PATH), records the executable's identity, runs
#       `BIN --version` ALONE and checks that the identity did not change while it ran. Output, one line:
#         ok VERSION | missing | not-executable | timeout | failed RC | unparseable | unqualified VERSION | changed
#       and, only after `ok`, a second line:
#         identity<TAB>PATH<TAB>DEV<TAB>INO<TAB>SIZE<TAB>MODE<TAB>MTIME<TAB>CTIME<TAB>SHA256<TAB>VERSION
#       The SHA-256 of the file's bytes and its mode are part of the identity, so a same-size rewrite or a chmod
#       within the same second (whole-second timestamps unchanged) is still a change (r2, codex.s3b-r1 F1).
#       Exit 0 only for ok.
#   antigravity-preflight.pl check < IDENTITY_LINE
#       Re-checks a recorded identity (before spawn, and again before the pane can first become ready):
#       prints `same` (exit 0), or `changed` / `missing` / `invalid` (exit 1). A record whose fields are not all
#       well-formed, or whose version is not the qualified one, is `invalid` and never `same`.
#
# The version probe never makes a model call, signs in, onboards or probes authentication: it is `--version` alone
# (S3a Q2: --version short-circuits and validates nothing else), run with a scrubbed environment (no Mercury,
# Claude, Codex, Gemini or Google variables; HOME and the working directory are a fresh empty temporary folder
# that is removed afterwards), stdin from /dev/null, in its own process group, under a timeout (default 15 s), and
# with AGY_CLI_DISABLE_AUTO_UPDATE=true (S3a Q9: only `true` disables the background updater). One deadline covers
# reading the output and waiting for the exit (closing stdout early never extends it). On the deadline, and on
# TERM/INT/HUP while the probe runs, its process group is killed and reaped and its temporary HOME is removed
# before the helper exits (r2, F2/F3).
# Versions other than the qualified one are refused (Operator decision O2). An identity that cannot be established
# is never treated as unchanged.
use strict;
use warnings;
use Cwd qw(abs_path);
use File::Temp qw(tempdir);
use File::Path qw(remove_tree);
use POSIX qw(:sys_wait_h setpgid);
use Digest::SHA;
use Time::HiRes qw(time);

my %qualified = map { $_ => 1 } qw(1.5.29 1.6.1);
my $LIMIT = 4096;

sub ident {   # PATH -> [dev, ino, size, mode, mtime, ctime, sha256] of the regular file, or undef
    my @s = CORE::stat($_[0]) or return undef;
    -f _ or return undef;
    my $sha = eval { Digest::SHA->new(256)->addfile($_[0], 'b')->hexdigest } or return undef;
    my @t = CORE::stat($_[0]) or return undef;     # the bytes hashed must belong to the same unchanged file
    return undef unless join(',', @s[0, 1, 2, 7, 9, 10]) eq join(',', @t[0, 1, 2, 7, 9, 10]);
    return [@s[0, 1, 7], $s[2] & 07777, @s[9, 10], $sha];
}
sub out { print "$_[0]\n"; exit($_[0] =~ /\Aok / ? 0 : 1) }

my $cmd = shift(@ARGV) // '';
# Reuse bounded executable probing and revalidation, never the other CLI's flags.
if ($cmd eq 'symi') {
    %qualified = map { $_ => 1 } qw(2026.12.101 2026.12.102 2026.12.103);
    $cmd = shift(@ARGV) // '';
}
if ($cmd eq 'check') {
    my $line = <STDIN> // ''; chomp $line;
    my @f = split /\t/, $line, -1;
    (@f == 10 && $f[0] eq 'identity' && $f[1] =~ m{\A/} && !grep { !/\A[0-9]{1,20}\z/ } @f[2 .. 7])
        && $f[8] =~ /\A[0-9a-f]{64}\z/ && $qualified{$f[9]} or out('invalid');
    -e $f[1] or out('missing');
    my $now = ident($f[1]) or out('changed');
    my $real = abs_path($f[1]) // '';
    out('changed') unless $real eq $f[1] && join("\t", @$now) eq join("\t", @f[2 .. 8]) && -x $f[1];
    print "same\n"; exit 0;
}
$cmd eq 'preflight' && (@ARGV == 1 || @ARGV == 2) or do { print STDERR "usage: antigravity-preflight.pl preflight BIN [TIMEOUT] | check < IDENTITY\n"; exit 2 };
my ($bin, $timeout) = @ARGV;
$timeout //= 15;
$timeout =~ /\A[1-9][0-9]{0,3}\z/ or do { print STDERR "antigravity-preflight: invalid timeout\n"; exit 2 };

my $path;
if (length($bin) && index($bin, '/') >= 0) { $path = $bin }
elsif (length $bin) {
    for my $d (split /:/, $ENV{PATH} // '', -1) {
        next unless length $d && $d =~ m{\A/};    # an empty or relative PATH entry is never searched
        if (-e "$d/$bin") { $path = "$d/$bin"; last }
    }
}
out('missing') unless defined $path && -e $path;
my $real = abs_path($path);
out('missing') unless defined $real && -e $real;
out('not-executable') unless -f $real && -x $real;
my $before = ident($real) or out('not-executable');

my ($tmp, $pid);
sub reap {    # stop and reap the owned probe group, remove the owned temporary HOME; idempotent
    if ($pid) { kill 'KILL', -$pid; kill 'KILL', $pid; waitpid($pid, 0); $pid = undef }
    if (defined $tmp) { remove_tree($tmp); $tmp = undef }
}
for my $sig (qw(TERM INT HUP)) {
    my $n = { TERM => 15, INT => 2, HUP => 1 }->{$sig};
    $SIG{$sig} = sub { reap(); exit(128 + $n) } unless ($SIG{$sig} // '') eq 'IGNORE';
}
END { reap() }
$tmp = tempdir('mercury-agy-preflight.XXXXXX', TMPDIR => 1, CLEANUP => 0);
chmod 0700, $tmp;
pipe(my $r, my $w) or do { reap(); out('failed spawn') };
pipe(my $sr, my $sw) or do { reap(); out('failed spawn') };
# The probe runs under a small supervisor that leads the process group: it waits for agy, reports agy's exit
# status on its own pipe, and then stays alive until the helper kills the group. Because the group leader is alive
# until then, killing the group can never reach an unrelated process that reused an id.
$pid = fork();
defined $pid or do { reap(); out('failed spawn') };
if ($pid == 0) {
    $SIG{$_} = 'DEFAULT' for qw(TERM INT HUP);
    close $r; close $sr;
    setpgid(0, 0);
    my $gc = fork();
    defined $gc or POSIX::_exit(125);
    if ($gc == 0) {
        close $sw;
        open(STDIN, '<', '/dev/null'); open(STDOUT, '>&', $w); open(STDERR, '>', '/dev/null');
        chdir $tmp or POSIX::_exit(126);
        %ENV = (HOME => $tmp, PATH => '/usr/bin:/bin', LANG => 'C.UTF-8', TMPDIR => $tmp, AGY_CLI_DISABLE_AUTO_UPDATE => 'true');
        exec { $real } $real, '--version' or POSIX::_exit(127);
    }
    close $w;
    waitpid($gc, 0);
    syswrite($sw, "$?\n"); close $sw;
    select(undef, undef, undef, 3600) while 1;    # held until the helper kills the group
}
close $w; close $sw;
my ($buf, $timed_out, $eof, $status, $sbuf) = ('', 0, 0, undef, '');
my $deadline = time + $timeout;      # ONE deadline for reading the output and for agy's exit
my $rin = '';
vec($rin, fileno($r), 1) = 1; vec($rin, fileno($sr), 1) = 1;
while (1) {
    last if $eof && defined $status;
    my $left = $deadline - time;
    if ($left <= 0) { $timed_out = 1; last }
    my $n = select(my $rout = $rin, undef, undef, $left);
    next unless $n > 0;
    if (!$eof && vec($rout, fileno($r), 1)) {
        my $got = sysread($r, my $chunk, 4096);
        if (!$got) { $eof = 1; vec($rin, fileno($r), 1) = 0 } else { $buf .= $chunk if length($buf) < $LIMIT }
    }
    if (!defined $status && vec($rout, fileno($sr), 1)) {
        my $got = sysread($sr, my $chunk, 64);
        if ($got) { $sbuf .= $chunk; $status = $1 if $sbuf =~ /\A([0-9]+)\n/ }
        else { $status = -1 }    # the supervisor vanished: never a success
        vec($rin, fileno($sr), 1) = 0;
    }
}
close $r; close $sr;
reap();    # kill the whole probe group (supervisor still alive) and reap it; remove HOME
out('timeout') if $timed_out;
out('failed spawn') if $status < 0;
out('failed ' . ($status & 127 ? 'signal ' . ($status & 127) : $status >> 8)) if $status;
my ($first) = split /\n/, $buf, 2; $first //= ''; $first =~ s/\r\z//;
out('unparseable') unless $first =~ /\A([0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,6})\z/;
my $version = $1;
out("unqualified $version") unless $qualified{$version};
my $after = ident($real);
out('changed') unless $after && join("\t", @$after) eq join("\t", @$before) && (abs_path($path) // '') eq $real;
print "ok $version\n";
print join("\t", 'identity', $real, @$before, $version), "\n";
exit 0;
