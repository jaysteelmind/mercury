#!/usr/bin/env perl
# 2026-12-11 — protocol_version: 1: agentchange S2d-4 — launcher activation helpers (plan s2d4 r1-r3).
# Usage:
#   activation.pl gate APP_ROOT COLLAB
#       The older-coordinator gate (G). Exit 0 when no Mercury program of ANOTHER app root may be live for COLLAB;
#       exit 2 with the evidence and the remedy otherwise. Evidence: state/live/instance.md, and a scan of this
#       user's processes. A process counts only when its EXECUTED program position resolves to a Mercury script
#       (bin/mercury, bin/mercury-live, bin/mercury-audit, packaging/audit/collect.pl); the app root comes from that
#       script path, never from the interpreter. This app's own programs are ignored first. Another app's program is
#       refused when it is associated with COLLAB (or with all projects), and refused as UNRESOLVED when its project
#       cannot be established. Unrelated processes (unreadable environment, Mercury paths only as data) are ignored.
#   activation.pl scope APP_ROOT [--pre] < ROSTER_JSON
#       The S2d-4 scope check: the launch roster's seats must be the DEFAULT pair (participant and kind per seat).
#       Prints "LEFT_INCARNATION RIGHT_INCARNATION"; exit 2 with a named refusal otherwise.
#   activation.pl restart-scope APP_ROOT [--pre] < ROSTER_JSON
#       Additionally allow one published Antigravity seat. Before launch,
#       print left, right or none to select prerequisites and preflight.
# Orchestration contract, not an OS security boundary.
use strict;
use warnings;
use Cwd qw(abs_path);
use FindBin qw($RealBin);
use JSON::PP ();
require "$RealBin/roster.pl";

sub refuse { print STDERR "$_[0]\n"; exit 2 }
my $mode = shift // '';

if ($mode eq 'scope' || $mode eq 'restart-scope') {
    my @pair;
    my ($app, $pre) = @ARGV; $pre = defined($pre) && $pre eq '--pre';   # --pre: the roster before begin-launch (no incarnation yet)
    my ($kinds, $kerr) = MercuryRoster::kinds(abs_path("$RealBin/.."));
    $kinds or refuse("agent-kind registry: $kerr");
    local $/; my $raw = <STDIN> // '';
    my $r = eval { JSON::PP->new->utf8->decode($raw) };
    ref $r eq 'HASH' && ref $r->{seats} eq 'HASH' or refuse('the launch roster could not be read');
    my $d = MercuryRoster::default_roster($kinds);
    my @inc;
    for my $seat (qw(left right)) {
        my ($a, $b) = ($r->{seats}{$seat} // {}, $d->{seats}{$seat});
        my $kind=$a->{kind}//'';
        push @pair,$kind;
        if ($mode eq 'restart-scope' && $kind =~ /\A(?:antigravity|symi)\z/ &&
            ($a->{participant}//'') eq $kind && exists $r->{binding}) {
            my @pub=grep {$_->{type} eq 'publication' && $_->{seat} eq $seat} @{$r->{receipts}};
            (@pub ? $pub[-1]{target_tuple}{participant} : $r->{"initial_$seat"}//'') eq $kind
              or refuse('missing restart receipt');
        } else {
        ($a->{participant} // '') eq $b->{participant} && ($a->{kind} // '') eq $b->{kind}
          or refuse("this launcher runs the default pair (claude-code left, codex right); the roster puts '"
                    . ($a->{participant} // '?') . "' in the $seat seat - agent change arrives with the swap controller (nothing was launched)");
        }
        next if $pre;
        ($a->{incarnation} // '') =~ /\A[1-9][0-9]{0,15}\z/ or refuse("the launch roster has no incarnation for the $seat seat");
        push @inc, $a->{incarnation};
    }
    MercuryRoster::pair_ok(@pair) or refuse("invalid agent pair");
    if ($mode eq 'restart-scope' && $pre) {print join(',',@pair),"\n";exit 0}
    print $pre ? "ok\n" : "@inc\n"; exit 0;
}

$mode eq 'gate' && @ARGV == 2 or refuse('usage: activation.pl gate APP_ROOT COLLAB | scope APP_ROOT < ROSTER');
my ($app, $collab) = @ARGV;
my $APP = abs_path($app) // refuse("cannot resolve the app root $app");
my $COLLAB = abs_path($collab) // refuse("cannot resolve the collaboration $collab");
my $SCRIPT_RE = qr{\A(.+)/(bin/mercury|bin/mercury-live|bin/mercury-audit|packaging/audit/collect\.pl)\z};

sub slurp { my ($p) = @_; open(my $f, '<:raw', $p) or return undef; local $/; my $v = <$f>; close $f; return $v }
sub lstart { my ($pid) = @_; my $s = `ps -o lstart= -p $pid 2>/dev/null`; $s //= ''; $s =~ s/\A\s+|\s+\z//g; return $s }
sub same_path { my ($x) = @_; my $y = defined($x) && $x ne '' ? abs_path($x) : undef; return defined($y) && $y eq $COLLAB }

# The executed program of an argv: the script itself, or the first non-option operand of an interpreter (perl, bash,
# sh, dash, env — env's assignments and -u/-C operands are skipped). `perl -e`, `bash -c` run no script file.
my $darwin = $^O eq 'darwin';
sub program {
    my (@a) = @_;
    while (@a) {
        my $b = (split m{/}, $a[0])[-1] // '';
        $b = 'perl' if $darwin && $b =~ /\Aperl[0-9]+(?:\.[0-9]+)*\z/;
        if ($b eq 'env') {
            shift @a;
            while (@a) {
                if ($a[0] =~ /\A-(?:u|C|S)\z/) { splice(@a, 0, 2); next }
                if ($a[0] =~ /\A-/ || $a[0] =~ /\A[A-Za-z_][A-Za-z0-9_]*=/) { shift @a; next }
                last;
            }
            next;
        }
        if ($b =~ /\A(?:perl|bash|sh|dash)\z/) {
            shift @a;
            while (@a && $a[0] =~ /\A-/) {
                return () if $a[0] =~ /\A-(?:e|E|c)\z/ || ($b eq 'perl' && $a[0] =~ /\A-[a-zA-Z]*[eE]/) || ($b ne 'perl' && $a[0] =~ /\A-[a-zA-Z]*c/);
                if ($a[0] eq '--') { shift @a; last }
                shift @a;
            }
            return @a ? ($a[0], @a[1 .. $#a]) : ();
        }
        return @a;
    }
    return ();
}

my (@refuse, @unresolved);
my $uid = $<;
# Darwin exposes the process table via ps. Keep its flattened command lines
# separate from Linux's NUL-delimited argv. Never log a command or environment.
my %commands;
sub mac_table {
    my $err = 'unresolved: cannot inspect the macOS process list for older Mercury sessions (nothing was launched)';
    open my $ps, '-|', '/bin/ps', '-Aww', '-o', 'uid=,pid=,state=,command=' or refuse($err);
    while (<$ps>) {
        chomp;
        /^\s*(\d+)\s+(\d+)\s+(\S+)(?:\s+(.*))?\z/ or refuse($err);
        next if $1 != $uid || $3 =~ /^Z/;
        $commands{$2} = $4 // '';
    }
    close($ps) && exists $commands{$$} or refuse($err);
}
sub mac_cwd {
    my ($pid) = @_;
    open my $f, '-|', '/usr/sbin/lsof', '-nP', '-a', '-p', $pid, '-d', 'cwd', '-Fn' or return;
    my $cwd;
    while (<$f>) { chomp; $cwd=$1 if m{\An(/.+)\z} }
    close($f) or return;
    return $cwd;
}
sub mac_binding {
    my ($pid) = @_;
    # Only inspect an identified older Mercury program. Strip the command
    # before looking for a binding so arguments cannot impersonate one.
    open my $f, '-|', '/bin/ps', '-wwE', '-p', $pid, '-o', 'command=' or return;
    my $line=<$f>; close($f) && defined $line or return;
    $line =~ s/^\s*\Q$commands{$pid}\E\s+// or return;
    my %binding;
    while ($line =~ /(?:^| )(MERCURY_COLLAB|MERCURY_LIVE_DIR)=(.*?)(?= [A-Za-z_][A-Za-z0-9_]*=|$)/g) {
        return if exists $binding{$1};
        $binding{$1}=$2;
    }
    my $path=$binding{MERCURY_COLLAB};
    $path=$1 if !defined($path) && ($binding{MERCURY_LIVE_DIR}//'') =~ m{\A(.+)/state/live/*\z};
    return unless defined $path && $path =~ m{\A/} && -d $path;
    return same_path($path) ? 'this' : 'other';
}
sub mac_program {
    my ($pid) = @_;
    my $cmd=$commands{$pid};
    return unless $cmd =~ m{(?:^|/)(?:mercury(?:-live|-audit)?|collect\.pl)(?:\s|\z)};
    my @tokens=split /\s+/, $cmd;
    my ($first,@args) = program(@tokens) or return;
    my $prefix = @tokens - @args - 1;
    # Rejoin spaces in a script pathname up to its known basename. A path
    # appearing later as data cannot resolve as the executed program.
    my $tail=$cmd;
    $tail =~ s/\A(?:\S+\s+){$prefix}// if $prefix;
    return unless $tail =~ m{\A((?:.*?/)?(?:mercury(?:-live|-audit)?|collect\.pl))(?:\s+(.*))?\z};
    my ($file,$args)=($1,$2//'');
    my $cwd;
    if ($file !~ m{\A/}) {
        return if !$prefix && $file =~ /\s/ && $first !~ m{/};
        $cwd=mac_cwd($pid);
        unless (defined $cwd) {
            push @unresolved, "pid $pid: cannot resolve the working directory of a possible Mercury program"
                if $file =~ m{(?:^|/)(?:bin/mercury(?:-live|-audit)?|packaging/audit/collect\.pl)\z} || $file =~ /\A(?:mercury(?:-live|-audit)?|collect\.pl)\z/;
            return;
        }
    }
    my @rest=split /\s+/, $args;
    if ($args =~ /(?:^|\s)--project(?:\s+(.+?))?(?=\s+--|\z)/) {
        my $project=$1//'';
        $cwd //= mac_cwd($pid) unless $project =~ m{\A/};
        my $path=$project =~ m{\A/} ? $project : defined($cwd) ? "$cwd/$project" : '';
        @rest=(($rest[0]//''),'--project',(-d $path && length $project ? $path : ''));
    }
    return ($cwd,$file,@rest);
}

# ---- the process scan ----
my @pids;
if ($darwin) {
    mac_table(); @pids=keys %commands;
} else {
    opendir(my $pd, '/proc') or refuse('unresolved: /proc is not readable, so an older Mercury cannot be ruled out (nothing was launched)');
    @pids=grep { /\A[0-9]+\z/ } readdir $pd;
    closedir $pd;
}
for my $pid (@pids) {
    next if $pid == $$;
    my ($cwd,$prog,@rest);
    if ($darwin) {
        ($cwd,$prog,@rest)=mac_program($pid) or next;
    } else {
        my @st = lstat("/proc/$pid") or next;
        next unless $st[4] == $uid;
        my $cl = slurp("/proc/$pid/cmdline"); next unless defined $cl && length $cl;
        ($prog,@rest) = program(split /\0/, $cl) or next;
        $cwd = readlink("/proc/$pid/cwd");
    }
    my $path = $prog =~ m{\A/} ? $prog : defined($cwd) ? "$cwd/$prog" : undef;
    next unless defined $path;
    my $real = abs_path($path); next unless defined $real && -f $real;
    $real =~ $SCRIPT_RE or next;
    my ($root, $which) = ($1, $2);
    my $rr = abs_path($root) // $root;
    next if $rr eq $APP;   # this app's own programs (the launcher, its helpers, its coordinator and collectors)
    # Another app root: establish its project.
    my $assoc;   # 'this' | 'other' | 'all' | undef (unknown)
    my %opt; for my $i (0 .. $#rest) { $opt{project} = $rest[$i + 1] if $rest[$i] eq '--project' && defined $rest[$i + 1] }
    if ($which eq 'packaging/audit/collect.pl' || $which eq 'bin/mercury-audit') {
        my $sub = $which eq 'bin/mercury-audit' ? ($rest[0] // '') : 'collect';
        if ($darwin && defined $opt{project} && !length $opt{project}) { push @unresolved, "pid $pid: cannot resolve older collector project"; next }
        if (defined $opt{project}) {
            my $pp = $opt{project} =~ m{\A/} ? $opt{project} : defined($cwd) ? "$cwd/$opt{project}" : undef;
            $assoc = !defined($pp) ? undef : same_path($pp) ? 'this' : 'other';
        } elsif ($sub eq 'collect') { $assoc = 'all' }
        else { next }   # a non-collecting audit command names no project
    }
    if (!defined $assoc && $darwin) { $assoc=mac_binding($pid) }
    elsif (!defined $assoc) {
        my $env = slurp("/proc/$pid/environ");
        if (defined $env) {
            my %e = map { /\A([^=]+)=(.*)\z/s ? ($1 => $2) : () } split /\0/, $env;
            my $c = $e{MERCURY_COLLAB}; $c = $1 if !defined($c) && defined($e{MERCURY_LIVE_DIR}) && $e{MERCURY_LIVE_DIR} =~ m{\A(.+)/state/live/*\z};
            $assoc = defined($c) && $c ne '' ? (same_path($c) ? 'this' : 'other') : undef;
        }
    }
    next if defined($assoc) && $assoc eq 'other';
    my $desc = "pid $pid ($root/$which" . (defined $opt{project} ? " --project $opt{project}" : '') . ')';
    if (!defined $assoc) { push @unresolved, "$desc: a Mercury program of another app version whose project cannot be established" }
    else { push @refuse, "$desc: a Mercury program of another app version is live for " . ($assoc eq 'all' ? 'all projects' : 'this project') }
}
# ---- the coordinator's instance metadata ----
my $inst = "$COLLAB/state/live/instance.md";
if (-e $inst || -l $inst) {
    my $t = -f $inst && !-l $inst ? slurp($inst) : undef;
    my %m = map { /\A([a-z_]+):[ \t]*(.*?)[ \t]*\z/ ? ($1 => $2) : () } split /\n/, ($t // '');
    if (!defined $t || ($m{pid} // '') !~ /\A[1-9][0-9]*\z/) {
        push @unresolved, "$inst is unreadable or malformed (if no Mercury is running for this project, remove it)";
    } elsif ($darwin ? exists $commands{$m{pid}} : -e "/proc/$m{pid}") {
        my $now = lstart($m{pid});
        if (($m{start} // '') eq '' || $now eq '') { push @unresolved, "$inst names live pid $m{pid} whose start time cannot be compared" }
        elsif ($now eq $m{start}) {
            # r2 (R2): the current-app exemption needs a POSITIVE identity: a nonempty absolute app path. A missing, blank or
            # relative value would otherwise resolve against this process's cwd; it is unresolved instead.
            my $ap = $m{app} // '';
            # r3 (R2b): validate the NORMALIZED root too - `/bin` or `/bin///` would strip to '' (cwd again).
            my $root = $ap =~ s{/bin/*\z}{}r;
            my $ia = $ap =~ m{\A/} && $root =~ m{\A/.} ? abs_path($root) : undef;
            if (!defined $ia) { push @unresolved, "$inst names live coordinator pid $m{pid} without a resolvable app identity (app: '$ap')" }
            elsif ($ia ne $APP) { push @refuse, "$inst: live coordinator pid $m{pid} of another app version ($ia)" }
        }
        # a different start time: that pid was reused; the metadata is stale, not evidence
    }
}
if (@refuse || @unresolved) {
    my $msg = join("\n", 'mercury: activation refused - an older Mercury may be live for this project (nothing was launched):',
        (map { "  older: $_" } @refuse), (map { "  unresolved: $_" } @unresolved),
        '  Stop that Mercury (or wait for it to finish), then launch again.');
    refuse($msg);
}
exit 0;
