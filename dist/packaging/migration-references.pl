#!/usr/bin/env perl
# 2026-09-20 — protocol_version: 1: bounded, reversible active-document reference maintenance.
# Internal to mercury-migrate: project records and layout journals are validated by the caller.
use strict;
use warnings;
use Digest::SHA qw(sha256_hex);
use JSON::PP;
use File::Basename qw(dirname);
use File::Temp qw(tempfile tempdir);
use Fcntl qw(:DEFAULT :mode :flock);
use POSIX qw(strftime);

my ($root, $action, @args) = @ARGV;
my (@projects, @journals);
while (@args) {
    my $kind = shift @args;
    if ($kind eq '--project') { push @projects, [splice @args, 0, 2] }
    elsif ($kind eq '--journal') { push @journals, shift @args }
    else { die "references: invalid internal argument\n" }
}
my $store = "$root/.migrate";
my $json = JSON::PP->new->canonical->pretty;
my @runtime_locks;
sub fail { die "mercury references: $_[0]\n" }
sub nofollow {
    my ($p, $file) = @_;
    fail("invalid path $p") unless $p =~ m{^/} && $p !~ m{(?:/\.\.?/|/\.\.?$|//|[\x00-\x1f\x7f])};
    my @parts = split m{/}, $p; shift @parts;
    my $cur = '';
    for my $i (0..$#parts) {
        $cur .= "/$parts[$i]";
        my @s = lstat $cur;
        fail("missing or linked path $cur") unless @s && !S_ISLNK($s[2]);
        fail("not a regular file: $cur") if $file && $i == $#parts && !S_ISREG($s[2]);
        fail("not a directory: $cur") if (!$file || $i < $#parts) && !S_ISDIR($s[2]);
    }
}
sub readfile {
    my ($p) = @_;
    nofollow($p, 1);
    open my $f, '<', $p or fail("read $p: $!"); binmode $f;
    local $/; my $text = <$f>; close $f or fail("close $p: $!"); return $text // '';
}
sub newfile {
    my ($p, $text, $mode) = @_;
    nofollow(dirname($p), 0);
    sysopen my $f, $p, O_WRONLY|O_CREAT|O_EXCL, $mode or fail("create $p: $!");
    binmode $f; print {$f} $text or fail("write $p: $!"); close $f or fail("close $p: $!");
    chmod $mode, $p or fail("chmod $p: $!");
}
sub state {
    my ($dir, $value) = @_;
    my ($f, $tmp) = tempfile('.state-XXXXXX', DIR=>$dir);
    print {$f} "$value\n" or fail("write state: $!"); close $f or fail("close state: $!");
    rename $tmp, "$dir/state" or fail("publish state: $!");
}
sub children {
    my ($p) = @_;
    return () unless -e $p || -l $p;
    nofollow($p, 0);
    opendir my $d, $p or fail("read directory $p: $!");
    my @names = grep { $_ ne '.' && $_ ne '..' } readdir $d;
    closedir $d or fail("close directory $p: $!");
    return sort @names;
}
sub acquire_runtime_locks {
    for my $c ($root, map { $_->[0] } @projects) {
        my $runtime = "$c/state/live";
        next unless -e $runtime || -l $runtime;
        nofollow($runtime, 0);
        my $p = "$runtime/launch.lock";
        sysopen my $lock, $p, O_CREAT|O_RDWR|O_NOFOLLOW, 0600 or fail("runtime lock $p: $!");
        flock $lock, LOCK_EX|LOCK_NB or fail("runtime lock held (launch in progress): $p");
        push @runtime_locks, $lock;
        for my $pidfile ("$runtime/mercury-live.pid", "$runtime/launch.claim/claim") {
            next unless -e $pidfile || -l $pidfile;
            my $text = readfile($pidfile);
            my ($pid) = $text =~ /^(?:pid: )?([0-9]+)\s*$/m;
            fail("a Mercury session is live in $c") if defined $pid && kill(0,$pid);
        }
    }
}
my %allowed;
for my $p (@projects) {
    my ($c, $repo) = @$p;
    if (!@journals) {
        my ($header) = split /\n\s*\n/, readfile("$c/project.md"), 2;
        fail('relocation map unavailable: migrated records exist without committed layout journals; restore the retained .migrate journals before reference maintenance')
            if $header =~ /^created_by: migrate$/m;
    }
    $allowed{"$c/project.md"} = 'record';
    for my $dir ('memory', 'tasks') {
        # Linked state directories are retained evidence, never write through them.
        next if -l "$c/$dir";
        for my $n (children("$c/$dir")) {
            next unless ($dir eq 'memory' && $n =~ /^(?:INDEX\.[a-z0-9-]+|ACTIVE)\.md$/) ||
                        ($dir eq 'tasks' && $n =~ /^BOARD\.[a-z0-9-]+\.md$/);
            $allowed{"$c/$dir/$n"} = 'document';
        }
    }
    $allowed{"$repo/README.md"} = 'document' if -d $repo && !-l $repo;
}
for my $agent ('jaiharness', 'claude-code') { $allowed{"$root/memory/INDEX.$agent.md"} = 'root-index' }
my @attempts = map { "$store/$_" } grep { /^references-\d{8}$/ } children($store);
my @active;
for my $dir (@attempts) {
    my $s = readfile("$dir/state");
    fail("unknown reference journal state in $dir") unless $s =~ /^(?:preparing|applying|applied|rolled-back)\n$/;
    push @active, $dir unless $s eq "rolled-back\n";
    fail("interrupted reference repair $dir; run mercury migrate references --rollback") if $s =~ /^(?:preparing|applying)\n$/ && $action ne 'rollback';
}
sub replace_checked {
    my ($p, $expected, $replacement, $mode, $uid, $gid) = @_;
    fail("document changed: $p") unless sha256_hex(readfile($p)) eq $expected;
    my @s = lstat $p;
    fail("document metadata changed: $p") unless ($s[2]&07777) == $mode && $s[4] == $uid && $s[5] == $gid && $s[3] == 1;
    nofollow(dirname($p), 0);
    my ($fh, $tmp) = tempfile('.mercury-reference-XXXXXX', DIR=>dirname($p));
    binmode $fh; print {$fh} $replacement or fail("write $tmp: $!"); close $fh or fail("close $tmp: $!");
    chmod $mode, $tmp or fail("chmod $tmp: $!");
    chown $uid, $gid, $tmp or fail("preserve ownership $tmp: $!");
    # Recheck at publication, including parent links. Other application writers must be stopped.
    nofollow($p, 1);
    if (sha256_hex(readfile($p)) ne $expected) { unlink $tmp; fail("document changed: $p") }
    rename $tmp, $p or fail("publish $p: $!");
}
if ($action eq 'rollback') {
    if (!@active) { print "REFERENCES_ROLLBACK PASS writes=0\n"; exit }
    acquire_runtime_locks();
    my $dir = $active[-1];
    # Preparing never changes a document: the complete plan is published before entering applying.
    if (readfile("$dir/state") eq "preparing\n") { state($dir,'rolled-back'); print "REFERENCES_ROLLBACK PASS journal=$dir (preparation only)\n"; exit }
    my $plan = eval { $json->decode(readfile("$dir/plan.json")) };
    fail("invalid reference journal $dir") unless ref($plan) eq 'HASH' && $plan->{format} eq 'mercury-references-v1' && $plan->{home} eq $root && ref($plan->{files}) eq 'ARRAY';
    my @restore; my @retained; my $i = 0;
    for my $r (@{$plan->{files}}) {
        fail("invalid reference journal entry") unless ref($r) eq 'HASH' && $allowed{$r->{path}} && $r->{number} == $i && $r->{before} =~ /^[a-f0-9]{64}$/ && $r->{after} =~ /^[a-f0-9]{64}$/ && $r->{mode} =~ /^\d+$/ && $r->{mode} <= 07777 && $r->{uid} =~ /^\d+$/ && $r->{gid} =~ /^\d+$/;
        my $before = readfile("$dir/$i.before");
        fail("reference preimage corrupted: $dir/$i.before") unless sha256_hex($before) eq $r->{before};
        my $now = eval { readfile($r->{path}) };
        if ($@ || (sha256_hex($now) ne $r->{before} && sha256_hex($now) ne $r->{after})) { push @retained, $r->{path} }
        elsif (sha256_hex($now) eq $r->{after}) { push @restore, [$r, $before] }
        $i++;
    }
    fail("newer or missing documents retained; original preimages in $dir; resolve before rollback:\n".join("\n",@retained)) if @retained;
    for my $v (reverse @restore) { my ($r,$before)=@$v; replace_checked($r->{path},$r->{after},$before,@$r{qw(mode uid gid)}) }
    state($dir, 'rolled-back'); print "REFERENCES_ROLLBACK PASS journal=$dir\n"; exit;
}

my (%maps, %ambiguous);
sub addmap {
    my ($old, $new) = @_;
    fail("conflicting relocations for $old") if exists $maps{$old} && $maps{$old} ne $new;
    $maps{$old} = $new;
}
for my $j (@journals) {
    my (%done, @prep);
    for my $line (split /\n/, readfile("$j/steps.tsv")) {
        my @v = split /\t/, $line, -1;
        $done{$v[1]}=1 if $v[0] eq 'DONE';
        push @prep, \@v if $v[0] eq 'PREP';
        fail("committed journal contains rollback rows: $j") if $v[0] eq 'UNDONE';
    }
    for my $v (@prep) {
        my (undef,$n,$op,$src,$dst,$label)=@$v;
        fail("incomplete committed layout journal: $j") unless $done{$n};
        if ($op eq 'copy' && $label =~ /^copy project ([a-z0-9-]+)$/ && $dst eq "$j/stage/$1") {
            my $c = "$root/projects/$1";
            next unless $allowed{"$c/project.md"};
            fail("old collaboration path reused: $src; resolve before reference repair") if -e $src || -l $src;
            addmap($src, $c);
            addmap("$src/projects", "$c/sessions") if -d "$c/sessions";
        } elsif ($op eq 'rename' && $label =~ /^stage self ([A-Za-z0-9_.-]+)$/ && $src eq "$root/$1" && $dst eq "$j/stage/mercury/$1") {
            addmap($src, "$root/projects/mercury/$1");
        } elsif ($op eq 'rename' && $label =~ /^stage archive ([A-Za-z0-9_.-]+)$/ && $src eq "$root/projects/$1" && $dst eq "$j/stage/mercury/sessions/$1") {
            addmap($src, "$root/projects/mercury/sessions/$1");
            $ambiguous{$src}=1 if -e $src || -l $src;
        }
    }
}
my @keys = sort { length($b)<=>length($a) || $a cmp $b } keys %maps;
my $pattern = join '|', map { quotemeta $_ } @keys;
my @changes; my $unresolved=0;
sub transform {
    my ($text, $kind, $path) = @_;
    if ($kind eq 'root-index') {
        # Only the exact neutral initializer shape is eligible; operator-added text is retained.
        return $text unless $maps{"$root/memory"} && $text =~ /\A# Memory index — (?:jaiharness|claude-code)\nprotocol_version: 1\ngenerated_by: mercury-init\nupdated: [^\n]+\n\nNo facts yet\.\n\z/;
        return "# Historical memory relocated\nprotocol_version: 1\ngenerated_by: mercury-migrate references\n\nThe home root is not a collaboration. Historical indexes and facts are in\n$root/projects/mercury/memory\nSelect that collaboration explicitly for recall:\nMERCURY_COLLAB='$root/projects/mercury' mercury memory recall <query>\n";
    }
    return $text unless @keys;
    my $header = $kind eq 'record'; my $provenance=0; my @out;
    for my $line (split /(?<=\n)/, $text) {
        if ($header) { push @out,$line; $header=0 if $line =~ /^\s*$/; next }
        if ($kind eq 'record' && $line =~ /^## /) { $provenance = $line =~ /^## Migrated\s*$/ }
        if ($provenance) { push @out,$line; next }
        if ($line =~ /(?:mercury-memory|mercury\s+memory)/ && $maps{"$root/memory"}) {
            # An inherited COLLAB overrides HOME. Correct old operational recall assignments explicitly.
            $line =~ s{\bMERCURY_HOME=(['"]?)\Q$root\E\1(?=\s)}{"MERCURY_COLLAB=".$1."$root/projects/mercury".$1}ge;
        }
        if ($line =~ /(?:mercury-memory|mercury\s+memory)/) {
            for my $old (@keys) {
                next unless $maps{$old} =~ m{^\Q$root\E/projects/[a-z0-9-]+$};
                $line =~ s{\bMERCURY_HOME=(['"]?)\Q$old\E\1(?=\s)}{'MERCURY_COLLAB='.$1.$maps{$old}.$1}ge;
            }
            for my $old ($root, @keys) {
                $line =~ s{(?<![\w./~-])\Q$old\E/bin/mercury-memory(?=\s|$|[`'"])}{mercury memory}g;
            }
            $line =~ s{(?<![\w./~-])(?:\./)?bin/mercury-memory(?=\s|$|[`'"])}{mercury memory}g;
        }
        $line =~ s{(?<![\w./~-])($pattern)(?=$|[/\s"'`<>\[\]():;,])(/[^\s"'`<>\[\]():;,]*)?}{
            my ($old,$suffix)=($1,$2//'');
            my ($start,$end)=($-[1],$+[0]);
            # Whitespace is prose unless the entire resulting target exists (paths may contain spaces).
            my $candidate=$maps{$old}.$suffix;
            my $punctuation='';
            while ($candidate =~ /[.!?]$/ && !-e $candidate && !-l $candidate) { $punctuation=chop($candidate).$punctuation }
            my $unsafe=$ambiguous{$old} || $suffix =~ m{(?:^|/)\.\.?(?:/|$)};
            my $quote=substr($line,$start-1,1);
            my $rest=substr($line,$end);
            $unsafe=1 if $quote =~ /["'`]/ && $rest =~ /^\s+[^\Q$quote\E]*\Q$quote\E/;
            if (!$unsafe && (-e $candidate || -l $candidate)) { $candidate.$punctuation }
            else { $unresolved++; print "UNRESOLVED file=$path old=$old$suffix target=$candidate\n"; $old.$suffix }
        }ge;
        push @out,$line;
    }
    return join '',@out;
}
for my $p (sort keys %allowed) {
    next unless -e $p || -l $p;
    if (-l $p) { print "UNRESOLVED linked-document=$p\n"; $unresolved++; next }
    my $before=readfile($p); my $after=transform($before,$allowed{$p},$p);
    next if $before eq $after;
    my @s=lstat $p;
    fail("document is not privately writable (owner/link count): $p") unless $s[4] == $> && $s[3] == 1 && -w $p && -w dirname($p);
    push @changes, {path=>$p, before=>sha256_hex($before), after=>sha256_hex($after), mode=>$s[2]&07777, uid=>$s[4],gid=>$s[5],number=>scalar @changes, original=>$before,replacement=>$after};
    print "REFERENCE_REPAIR file=$p\n";
}
print "REFERENCES_PLAN files=".scalar(@changes)." unresolved=$unresolved\n";
if ($action eq 'dry-run' || !@changes) { print "REFERENCES PASS writes=0 unresolved=$unresolved\n"; exit }
fail("invalid action") unless $action eq 'confirm';
nofollow($store,0);
acquire_runtime_locks();
my $sequence = @attempts ? substr($attempts[-1], -8) + 1 : 1;
fail('reference journal sequence exhausted') if $sequence > 99999999;
my $dir=sprintf('%s/references-%08d', $store, $sequence);
mkdir $dir, 0700 or fail("create $dir: $!");
print "REFERENCES_JOURNAL $dir\n";
state($dir,'preparing');
my @records;
for my $r (@changes) {
    newfile("$dir/$r->{number}.before",$r->{original},0600);
    newfile("$dir/$r->{number}.after",$r->{replacement},0600);
    push @records,{map { $_=>$r->{$_} } qw(path before after mode uid gid number)};
}
newfile("$dir/plan.json",$json->encode({format=>'mercury-references-v1',home=>$root,created=>strftime('%Y-%m-%dT%H:%M:%SZ',gmtime),files=>\@records}),0600);
state($dir,'applying');
for my $r (@changes) { replace_checked($r->{path},$r->{before},$r->{replacement},@$r{qw(mode uid gid)}) }
state($dir,'applied');
print "REFERENCES PASS repaired=".scalar(@changes)." unresolved=$unresolved journal=$dir\n";
