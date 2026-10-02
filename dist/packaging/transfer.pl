#!/usr/bin/env perl
# 2026-09-27 — protocol_version: 1
# Project export/import archive core. The archive is a standard POSIX tar:
#   mercury-export/header.json   (first)  source identity, exclusions, activity flag
#   repo/..., collab/...                  repository folder and Mercury history
#   mercury-export/manifest.json (last)   type/mode/size/sha256 of every member as written
# Export never modifies the source; hashes are taken from the bytes actually streamed, so a
# file changing during the copy yields a self-consistent archive. Import accepts only this
# structure, never follows or creates a path through an archive symlink, and writes into a
# fresh staging directory that the caller publishes.
use strict;
use warnings;
use Digest::SHA ();
use Fcntl qw(:DEFAULT :mode);
use JSON::PP ();
use POSIX ();
use File::Temp ();

my $FORMAT = 1;
my $BLOCK = 512;
my $json = JSON::PP->new->utf8->canonical;
sub fail { print STDERR "mercury transfer: $_[0]\n"; exit 2 }
sub warnx { print STDERR "mercury transfer: warning: $_[0]\n" }

# ---------------------------------------------------------------- tar writing
sub octal { my ($v, $len) = @_; return sprintf('%0*o', $len - 1, $v) . "\0" }
sub pax_record {
  my ($k, $v) = @_; my $body = " $k=$v\n"; my $n = length($body) + 1;
  $n++ while length("$n$body") > $n; return "$n$body";
}
sub header_block {
  my (%h) = @_;
  my $b = pack('a100 a8 a8 a8 a12 a12 a8 a1 a100 a6 a2 a32 a32 a8 a8 a155 a12',
    $h{name}, octal($h{mode}, 8), octal(0, 8), octal(0, 8), octal($h{size}, 12), octal($h{mtime}, 12),
    ' ' x 8, $h{type}, $h{link} // '', "ustar\0", '00', '', '', octal(0, 8), octal(0, 8), '', '');
  my $sum = unpack('%32C*', $b);
  substr($b, 148, 8) = sprintf('%06o', $sum) . "\0 ";
  return $b;
}
my ($out, $tmp_out) = (undef, undef);
END { unlink $tmp_out if defined $tmp_out }
sub emit { my $d = $_[0]; my $o = 0; while ($o < length $d) { my $n = syswrite($out, $d, length($d) - $o, $o); defined $n or fail("write failed: $!"); $o += $n } }
sub pad { my $n = $_[0] % $BLOCK; emit("\0" x ($BLOCK - $n)) if $n }
sub member_header {
  my (%h) = @_;
  my $pax = '';
  # Names/targets that do not fit ustar or are not plain ASCII travel in a PAX record.
  $pax .= pax_record('path', $h{name}) if length($h{name}) > 99 || $h{name} =~ /[^\x20-\x7e]/;
  $pax .= pax_record('linkpath', $h{link}) if defined $h{link} && (length($h{link}) > 99 || $h{link} =~ /[^\x20-\x7e]/);
  $pax .= pax_record('size', $h{size}) if $h{size} > 8589934591;
  if (length $pax) {
    emit(header_block(name => 'PaxHeader', mode => 0644, size => length($pax), mtime => $h{mtime}, type => 'x'));
    emit($pax); pad(length $pax);
  }
  my %u = %h;
  for my $k (qw(name link)) { next unless defined $u{$k}; $u{$k} = substr($u{$k}, 0, 99) if length($u{$k}) > 99; $u{$k} =~ s/[^\x20-\x7e]/_/g }
  $u{size} = 0 if $u{size} > 8589934591;
  emit(header_block(%u));
}
sub add_bytes {
  my ($name, $bytes, $entries) = @_;
  member_header(name => $name, mode => 0644, size => length($bytes), mtime => time, type => '0');
  emit($bytes); pad(length $bytes);
  $entries->{$name} = { type => 'file', mode => 0644, size => length($bytes), sha256 => Digest::SHA::sha256_hex($bytes) } if $entries;
}

my (@changed, @own_file);
sub export_tree {
  my ($label, $root, $skip, $entries, $warn) = @_;
  my @stack = ('');
  while (@stack) {
    my $rel = pop @stack;
    my $path = $rel eq '' ? $root : "$root/$rel";
    my $name = $rel eq '' ? $label : "$label/$rel";
    my @st = lstat($path) or fail("cannot read $path: $!");
    my $mode = $st[2] & 07777;
    if ($mode & 07000) { $warn->("special permission bits dropped: $name"); $mode &= 0777 }
    if (S_ISLNK($st[2])) {
      my $t = readlink($path); defined $t or fail("cannot read link $path: $!");
      member_header(name => $name, mode => 0777, size => 0, mtime => $st[9], type => '2', link => $t);
      $entries->{$name} = { type => 'link', target => $t };
    } elsif (S_ISDIR($st[2])) {
      member_header(name => "$name/", mode => $mode, size => 0, mtime => $st[9], type => '5');
      $entries->{$name} = { type => 'dir', mode => $mode };
      opendir(my $d, $path) or fail("cannot list $path: $!");
      my @kids = sort grep { $_ ne '.' && $_ ne '..' } readdir($d); closedir $d;
      for my $k (reverse @kids) { my $r = $rel eq '' ? $k : "$rel/$k"; push @stack, $r unless $skip->($r, "$root/$r") }
    } elsif (S_ISREG($st[2])) {
      next if @own_file && $st[0] == $own_file[0] && $st[1] == $own_file[1];
      sysopen(my $f, $path, O_RDONLY | O_NOFOLLOW) or fail("cannot read $path: $!");
      my $size = (stat($f))[7];
      member_header(name => $name, mode => $mode, size => $size, mtime => $st[9], type => '0');
      my ($sha, $left) = (Digest::SHA->new(256), $size);
      while ($left > 0) {
        my $n = sysread($f, my $buf, $left > 1048576 ? 1048576 : $left);
        defined $n or fail("read failed: $path: $!");
        if ($n == 0) { $buf = "\0" x ($left > 1048576 ? 1048576 : $left); $n = length $buf }
        $sha->add($buf); emit($buf); $left -= $n;
      }
      my @after = stat($f); close $f; pad($size);
      my @now = lstat($path);
      if (!@now || $now[7] != $size || $now[9] != $st[9] || $after[7] != $size) { $warn->("changed during the copy: $name"); push @changed, $name }
      $entries->{$name} = { type => 'file', mode => $mode, size => $size, sha256 => $sha->hexdigest };
    } else {
      $warn->("skipped special file (fifo/socket/device): $name");
    }
  }
}

# What an export copies: the repository minus exclusions, and Mercury history minus machine runtime.
# Shared by export and by the size shown in project lists.
sub skip_rules {
  my ($exclude_file) = @_;
  my (%exact, @prefix, @names);
  if (open my $x, '<', $exclude_file) {
    local $/ = "\0";
    while (my $e = <$x>) { chomp $e; next if $e eq ''; if ($e =~ s{^\*/}{}) { push @names, $e } elsif ($e =~ m{/$}) { push @prefix, $e } else { $exact{$e} = 1 } }
  }
  my %name = map { $_ => 1 } @names;
  my $skip_repo = sub {
    my ($r) = @_;
    return 1 if $exact{$r};
    for my $p (@prefix) { return 1 if "$r/" eq $p || index($r, $p) == 0 }
    my ($base) = $r =~ m{([^/]+)\z};
    return $name{$base} ? 1 : 0;
  };
  # Machine runtime never travels: only roles/registration survive from state/, no claims from locks/.
  my $skip_collab = sub {
    my ($r) = @_;
    return 1 if $r =~ m{\A\.(?:record|import|delete)} ;
    return 1 if $r =~ m{\Astate/(.+)\z} && $1 !~ m{\A(?:team|registration)\.json\z};
    return 1 if $r =~ m{\Alocks/.};
    return 0;
  };
  return ($skip_repo, $skip_collab);
}
# Bytes an export would copy, in KiB (rounded up). Any unreadable directory or file fails, so callers
# can report the size as unknown instead of guessing.
sub cmd_size {
  my ($repo, $collab, $exclude_file) = @_;
  my ($skip_repo, $skip_collab) = skip_rules($exclude_file);
  my $bytes = 0;
  for ([$repo, $skip_repo], [$collab, $skip_collab]) {
    my ($root, $skip) = @$_; my @stack = ('');
    while (@stack) {
      my $rel = pop @stack; my $path = $rel eq '' ? $root : "$root/$rel";
      my @st = lstat($path) or fail("cannot read $path: $!");
      if (S_ISDIR($st[2])) {
        opendir(my $d, $path) or fail("cannot list $path: $!");
        for my $k (grep { $_ ne '.' && $_ ne '..' } readdir $d) { my $r = $rel eq '' ? $k : "$rel/$k"; push @stack, $r unless $skip->($r) }
        closedir $d;
      } elsif (S_ISREG($st[2])) { -r $path or fail("cannot read $path"); $bytes += $st[7] }
    }
  }
  print int(($bytes + 1023) / 1024), "\n";
}

sub cmd_export {
  my ($repo, $collab, $header_file, $exclude_file, $dest) = @_;
  my $header = $json->decode(do { local $/; open my $h, '<', $header_file or fail($!); <$h> });
  my ($skip_repo, $skip_collab) = skip_rules($exclude_file);
  if ($dest eq '-') { open($out, '>&', \*STDOUT) or fail($!) }
  else {
    !-e $dest && !-l $dest or fail("destination exists: $dest");
    my ($dir, $base) = $dest =~ m{\A(.*/)?([^/]+)\z} or fail("invalid destination: $dest");
    $dir //= './';
    for (1 .. 100) {
      my $cand = sprintf('%s.%s.%06d', $dir, $base, int rand 1000000);
      if (sysopen($out, $cand, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600)) { $tmp_out = $cand; last }
      $!{EEXIST} or fail("cannot write beside $dest: $!");
    }
    defined $tmp_out or fail("cannot create a private file beside $dest");
    @own_file = (stat $out)[0, 1];
  }
  binmode $out;
  my %entries;
  my $warn = \&warnx;
  add_bytes('mercury-export/header.json', $json->encode($header), undef);
  export_tree('repo', $repo, $skip_repo, \%entries, $warn);
  export_tree('collab', $collab, $skip_collab, \%entries, $warn);
  add_bytes('mercury-export/manifest.json', $json->encode({ format => $FORMAT, entries => \%entries, changed => \@changed }), undef);
  emit("\0" x ($BLOCK * 2));
  close $out or fail("close failed: $!");
  publish_file($tmp_out, $dest) if defined $tmp_out;
}
# Create-only publication of a finished private file. Filesystems without hard links get an
# exclusive-create copy instead; neither path can replace or remove a file someone else placed.
sub publish_file {
  my ($tmp, $dest) = @_;
  if (!link($tmp, $dest)) {
    $!{EEXIST} and fail("destination appeared during the export and was kept: $dest");
    sysopen(my $o, $dest, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600) or fail("cannot create $dest: $!");
    open(my $i, '<', $tmp) or fail($!); binmode $i; binmode $o;
    while (1) { my $n = sysread($i, my $b, 1048576); defined $n or fail("read failed: $!"); last unless $n; my $o2 = 0; while ($o2 < $n) { my $w = syswrite($o, $b, $n - $o2, $o2); defined $w or fail("write failed: $!"); $o2 += $w } }
    close $o or fail("close failed: $!");
  }
  unlink $tmp; undef $tmp_out;
}

# ---------------------------------------------------------------- tar reading
my $in;
sub read_exact {
  my ($n) = @_; my $buf = '';
  while (length($buf) < $n) { my $r = sysread($in, $buf, $n - length($buf), length $buf); defined $r or fail("read failed: $!"); fail('archive is truncated') if $r == 0 }
  return $buf;
}
sub skip_pad { my $n = $_[0] % $BLOCK; read_exact($BLOCK - $n) if $n }
sub parse_octal { my $v = $_[0]; $v =~ s/[\0 ]+\z//; $v =~ s/\A\s+//; return 0 if $v eq ''; $v =~ /\A[0-7]+\z/ or fail('corrupt tar header'); return oct $v }
sub next_member {
  my %pax;
  while (1) {
    my $b = read_exact($BLOCK);
    return undef if $b eq "\0" x $BLOCK;
    my @f = unpack('a100 a8 a8 a8 a12 a12 a8 a1 a100 a6 a2 a32 a32 a8 a8 a155', $b);
    my $sum = parse_octal($f[6]); my $c = $b; substr($c, 148, 8) = ' ' x 8;
    $sum == unpack('%32C*', $c) or fail('corrupt tar header checksum');
    my ($name, $mode, $size, $mtime, $type, $link, $magic, $prefix) = @f[0, 1, 4, 5, 7, 8, 9, 15];
    s/\0.*\z//s for $name, $link, $prefix, $magic;
    $name = "$prefix/$name" if $magic eq 'ustar' && $prefix ne '';
    $size = parse_octal($size);
    if ($type eq 'x') {
      $size <= 1048576 or fail('oversized tar extension');
      my $data = read_exact($size); skip_pad($size);
      while (length $data) {
        $data =~ s/\A(\d+) // or fail('corrupt tar extension');
        my $rec = substr($data, 0, $1 - length($1) - 1, ''); $rec =~ s/\n\z// or fail('corrupt tar extension');
        my ($k, $v) = split /=/, $rec, 2; $pax{$k} = $v;
      }
      next;
    }
    $name = $pax{path} if exists $pax{path};
    $link = $pax{linkpath} if exists $pax{linkpath};
    $size = $pax{size} if exists $pax{size} && $pax{size} =~ /\A\d+\z/;
    return { name => $name, mode => parse_octal($mode) & 07777, size => $size, mtime => parse_octal($mtime), type => $type, link => $link };
  }
}
sub read_body { my ($m, $max) = @_; $m->{size} <= $max or fail("oversized $m->{name}"); my $d = read_exact($m->{size}); skip_pad($m->{size}); return $d }

sub text_ok { my ($v, $max) = @_; defined $v && !ref $v && length($v) <= $max && $v !~ /[\x00-\x1f\x7f]/ }
sub check_header {
  my ($h) = @_;
  ($h->{kind} // '') eq 'mercury-project-export' or fail('not a Mercury project export (wrong kind)');
  for my $k (qw(project_id project_name repo_name source_host source_user)) { text_ok($h->{$k}, 256) && length $h->{$k} or fail("invalid export header field: $k") }
  text_ok($h->{source_repo}, 4096) or fail('invalid export header field: source_repo');
  defined $h->{created} && !ref $h->{created} && $h->{created} =~ /\A\d+\z/ or fail('invalid export header field: created');
  JSON::PP::is_bool($h->{active}) or fail('invalid export header field: active');
  for my $k (qw(excluded git_external)) {
    ref $h->{$k} eq 'ARRAY' or fail("invalid export header field: $k");
    text_ok($_, 4096) or fail("invalid export header field: $k") for @{$h->{$k}};
  }
}
# Receiver policy, independent of what the producer chose to send: Mercury history installs no
# links, and from state/ and locks/ only the role and registration records. Everything else is
# verified against the manifest and discarded, so copied authorization or runtime never arrives.
sub installed {
  my ($n, $type) = @_;
  return 1 unless $n =~ m{\Acollab/};
  return 0 if $type eq 'link';
  return $type eq 'dir' if $n eq 'collab/state' || $n eq 'collab/locks';
  return $type eq 'file' && $n =~ m{\Acollab/state/(?:team|registration)\.json\z} if $n =~ m{\Acollab/state/};
  return 0 if $n =~ m{\Acollab/locks/};
  return 1;
}
sub cmd_extract {
  my ($src, $stage) = @_;
  if ($src eq '-') { open($in, '<&', \*STDIN) or fail($!) } else { sysopen($in, $src, O_RDONLY) or fail("cannot read $src: $!") }
  binmode $in;
  -d $stage && !-l $stage or fail('staging directory missing');
  my $m = next_member() or fail('empty archive');
  $m->{name} eq 'mercury-export/header.json' && $m->{type} =~ /\A[0\0]\z/ or fail('not a Mercury project export (missing header)');
  my $header_bytes = read_body($m, 1048576);
  my $header = eval { $json->decode($header_bytes) }; ref $header eq 'HASH' or fail('invalid export header');
  ($header->{format} // '') eq $FORMAT or fail('unsupported export format ' . ($header->{format} // 'none') . '; update Mercury on both computers');
  check_header($header);
  my (%seen, @dirs, @symlinks, %got, $manifest, @dropped);
  while (my $e = next_member()) {
    my $n = $e->{name}; $n =~ s{/+\z}{} if $e->{type} eq '5';
    if ($n eq 'mercury-export/manifest.json') {
      $e->{type} =~ /\A[0\0]\z/ or fail('invalid manifest member');
      $manifest = eval { $json->decode(read_body($e, 536870912)) }; ref $manifest eq 'HASH' or fail('invalid manifest');
      next_member() and fail('data after manifest');
      last;
    }
    length($n) && $n !~ m{\A/} && $n !~ m{\0} or fail("unsafe member name: $n");
    my @parts = split m{/}, $n, -1;
    for (@parts) { $_ ne '' && $_ ne '.' && $_ ne '..' or fail("unsafe member name: $n") }
    $parts[0] eq 'repo' || $parts[0] eq 'collab' or fail("unexpected member outside repo/ and collab/: $n");
    !$seen{$n}++ or fail("duplicate member: $n");
    for my $i (1 .. $#parts) { my $p = join "/", @parts[0 .. $i - 1]; ($got{$p} ? $got{$p}{type} : "") eq "dir" or fail("member is not inside an archived directory (link or missing parent): $n") }
    my $path = "$stage/$n";
    my $keep = installed($n, $e->{type} eq '5' ? 'dir' : $e->{type} eq '2' ? 'link' : 'file');
    for my $i (1 .. $#parts) { my $p = join "/", @parts[0 .. $i - 1]; $keep = 0 if $got{$p}{dropped} }
    push @dropped, $n unless $keep;
    if ($e->{type} eq '5') {
      $e->{mode} & 07000 and fail("special permission bits: $n");
      if ($keep) { mkdir($path, 0700) or fail("cannot create $n: $!"); push @dirs, [$path, $e->{mode}, $e->{mtime}] }
      $got{$n} = { type => 'dir', mode => $e->{mode}, ($keep ? () : (dropped => 1)) };
    } elsif ($e->{type} eq '0' || $e->{type} eq "\0") {
      $e->{mode} & 07000 and fail("special permission bits: $n");
      my $f;
      if ($keep) { sysopen($f, $path, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600) or fail("cannot create $n: $!") }
      my ($sha, $left) = (Digest::SHA->new(256), $e->{size});
      while ($left > 0) { my $chunk = read_exact($left > 1048576 ? 1048576 : $left); $sha->add($chunk); my $o = 0; while ($f && $o < length $chunk) { my $w = syswrite($f, $chunk, length($chunk) - $o, $o); defined $w or fail("write failed: $!"); $o += $w } $left -= length $chunk }
      skip_pad($e->{size});
      if ($f) { close $f or fail("close failed: $!"); chmod($e->{mode} & 0777, $path); utime($e->{mtime}, $e->{mtime}, $path) }
      $got{$n} = { type => 'file', mode => $e->{mode}, size => $e->{size}, sha256 => $sha->hexdigest };
    } elsif ($e->{type} eq '2') {
      length $e->{link} or fail("empty link target: $n");
      push @symlinks, [$path, $e->{link}] if $keep; $got{$n} = { type => 'link', target => $e->{link} };
    } else {
      fail("unsupported member type (hard link, device or other): $n");
    }
  }
  defined $manifest or fail('archive is missing its manifest (truncated or not a Mercury export)');
  my $want = $manifest->{entries}; ref $want eq 'HASH' or fail('invalid manifest');
  keys(%$want) == keys(%got) or fail('manifest does not match archive contents');
  for my $n (keys %got) {
    my ($g, $w) = ($got{$n}, $want->{$n}); ref $w eq 'HASH' or fail("manifest does not list $n");
    for my $k (grep { $_ ne 'dropped' } keys %$g) { defined $w->{$k} && "$w->{$k}" eq "$g->{$k}" or fail("content verification failed: $n") }
  }
  $got{repo} && $got{repo}{type} eq 'dir' && $got{collab} && $got{collab}{type} eq 'dir' or fail('archive lacks repo/ or collab/');
  -f "$stage/collab/project.md" && !-l "$stage/collab/project.md" or fail('archive lacks the project record');
  for my $j (grep { -e "$stage/collab/state/$_" } qw(team.json registration.json)) {
    my $v = eval { $json->decode(do { local $/; open my $f, '<', "$stage/collab/state/$j" or die; <$f> }) };
    ref $v eq 'HASH' or fail("invalid collaboration state record: state/$j");
  }
  # Links last: no extraction step ever resolved a path through them.
  for (@symlinks) { symlink($_->[1], $_->[0]) or fail("cannot create link: $!") }
  for (sort { length($b->[0]) <=> length($a->[0]) } @dirs) { utime($_->[2], $_->[2], $_->[0]); chmod($_->[1], $_->[0]) }
  my @abs = sort map { $_->[0] =~ s{\A\Q$stage\E/}{}r } grep { $_->[1] =~ m{\A/} } @symlinks;
  $header->{absolute_links} = \@abs;
  $header->{changed} = ref $manifest->{changed} eq 'ARRAY' ? [grep { defined $_ && !ref $_ } @{$manifest->{changed}}] : [];
  $header->{dropped} = [sort @dropped];
  $header->{files} = scalar grep { $_->{type} eq 'file' } values %got;
  my $bytes = 0; $bytes += $_->{size} // 0 for values %got; $header->{bytes} = $bytes;
  open my $h, '>', "$stage/header.json" or fail($!); print $h $json->encode($header); close $h or fail($!);
}

# ---------------------------------------------------------------- placement
# Directories are published with the kernel's no-replace rename: it fails if anything, even an empty
# directory, already has the name, so publication never overwrites or removes another writer's entry.
use Config ();
my %RENAMEAT2 = (x86_64 => 316, aarch64 => 276, riscv64 => 276, i386 => 353, i686 => 353, arm => 382, ppc64le => 357, ppc64 => 357, s390x => 347);
sub rename_noreplace {
  my ($from, $to) = @_; my ($f, $t) = ($from, $to);   # syscall needs writable scalars
  if ($^O eq 'linux') {
    my ($arch) = $Config::Config{archname} =~ /\A([a-z0-9_]+?)(?:-|\z)/;
    my $nr = $RENAMEAT2{$arch // ''} // fail("no create-only rename for architecture $Config::Config{archname}");
    return syscall($nr, -100, $f, -100, $t, 1) == 0;               # AT_FDCWD, RENAME_NOREPLACE
  }
  if ($^O eq 'darwin') { return syscall(488, -2, $f, -2, $t, 4) == 0 }  # renameatx_np, RENAME_EXCL
  fail("no create-only rename on $^O");
}
# move SRC DEST IDENTITY [RECORD_SHA]: create-only rename (never onto an existing path), then verify that the
# moved object is the expected directory: dev:inode, and its project.md SHA-256 when given. Exit 0 moved and
# verified; 1 nothing moved; 3 not the expected object, moved back to SRC; 4 not the expected object and SRC
# is occupied meanwhile, so it was left at DEST.
sub cmd_move {
  my ($src, $dest, $want, $sha) = @_;
  rename_noreplace($src, $dest) or exit 1;
  my @s = lstat($dest);
  my $ok = @s && !-l _ && -d _ && "$s[0]:$s[1]" eq $want;
  if ($ok && defined $sha && length $sha) {
    require Digest::SHA; my $f = "$dest/project.md";
    $ok = !-l $f && -f $f && (eval { Digest::SHA->new(256)->addfile($f)->hexdigest } // '') eq $sha;
  }
  exit 0 if $ok;
  exit(rename_noreplace($dest, $src) ? 3 : 4);
}
# safe-remove [--check] DIR: delete DIR without ever leaving it, as the guarded project delete does. Refuse
# when anything is mounted at or below it (Linux mountinfo: a same-filesystem bind mount has no device
# boundary), when DIR is a link, when the tree crosses a filesystem boundary, or when a folder in it is not
# writable. Links inside are removed, never followed. --check only inspects. Exit 0 done (or safe); 2
# refused before anything was removed; 3 deletion incomplete (what remains is still at DIR).
sub tree_problem {
  my ($dir) = @_;
  my @base = lstat($dir) or return "cannot inspect $dir: $!";
  return "$dir is a link" if -l _;
  return undef unless -d _;
  if (-e '/proc/self/mountinfo') {
    open my $m, '<', '/proc/self/mountinfo' or return "cannot inspect mounts: $!";
    while (<$m>) {
      my $p = (split / /)[4]; $p =~ s/\\([0-7]{3})/chr(oct($1))/ge;
      return "mounted content at $p (unmount it first)" if $p eq $dir || index($p, "$dir/") == 0;
    }
  }
  my $problem;
  require File::Find;
  File::Find::find({ no_chdir => 1, follow => 0, wanted => sub {
    return if $problem;
    my @s = lstat($_) or do { $problem = "cannot inspect $_: $!"; return };
    return if -l _;
    if ($s[0] != $base[0]) { $problem = "another filesystem is mounted at $_ (unmount it first)"; return }
    $problem = "folder not writable: $_" if -d _ && (!-r _ || !-w _ || !-x _);
  } }, $dir);
  return $problem;
}
sub cmd_safe_remove {
  my $check = @_ && $_[0] eq '--check' ? shift : 0; my ($dir) = @_;
  if (my $p = tree_problem($dir)) { print STDERR "mercury transfer: $p\n"; exit 2 }
  exit 0 if $check || !-e $dir;
  my @base = lstat($dir);
  require File::Find;
  eval { File::Find::finddepth({ no_chdir => 1, follow => 0, wanted => sub {
    my @s = lstat($_) or die "changed during deletion: $_: $!\n";
    if (-l _) { unlink($_) or die "unlink $_: $!\n"; return }
    die "filesystem boundary at $_\n" if $s[0] != $base[0];
    if (-d _) { rmdir($_) or die "rmdir $_: $!\n" } else { unlink($_) or die "unlink $_: $!\n" }
  } }, $dir) };
  if ($@ || -e $dir) { my $e = $@ || 'not empty'; chomp $e; print STDERR "mercury transfer: deletion incomplete ($e); what remains is at $dir\n"; exit 3 }
  exit 0;
}
sub cmd_place {
  my ($src, $dest) = @_;
  -d $src && !-l $src or fail("staged tree missing: $src");
  return if rename_noreplace($src, $dest);
  my $err = "$!";
  if ($!{EXDEV}) {
    my ($parent) = $dest =~ m{\A(.*)/[^/]+\z};
    my $tmp = File::Temp::tempdir('.mercury-import-XXXXXX', DIR => $parent, CLEANUP => 0);
    return if system('cp', '-a', '--', "$src/.", "$tmp/") == 0 && rename_noreplace($tmp, $dest);
    $err = $!{EEXIST} ? "$!" : "copy failed: $!";
    system('rm', '-rf', '--', $tmp);
  }
  $err =~ /exists/i and fail("destination exists and was kept: $dest");
  $!{ENOSYS} || $!{EINVAL} and fail("this filesystem cannot publish without overwriting: $dest ($err)");
  fail("cannot place $dest: $err");
}

# ---------------------------------------------------------------- discovery
# A querying computer sends a padded query; each running Mercury answers it directly. Each responder
# limits reply size/rate; LAN broadcast fanout can still produce multiple replies. Answers carry no
# project names, and the querier takes the address from the packet, never from the reply text.
use IO::Socket::INET ();
use IO::Select ();
my $QUERY = 'MERCURY-DISCOVER 1 ';
sub discovery_executable {
  my ($name) = @_;
  for my $dir (split /:/, $ENV{PATH} // '') {
    my $file = (length $dir ? $dir : '.') . "/$name";
    return $file if -f $file && -x $file;
  }
  return;
}
# Interface/status commands are read-only, but a stopped daemon or a wrapper must not hang the menu.
sub discovery_command {
  my (@args) = @_;
  pipe(my $reader, my $writer) or fail("cannot read discovery command: $!");
  my $pid = fork(); defined $pid or fail("cannot start discovery command: $!");
  if (!$pid) {
    POSIX::setpgid(0, 0); close $reader;
    open(STDIN, '<', '/dev/null') or POSIX::_exit(127);
    open(STDOUT, '>&', $writer) or POSIX::_exit(127); close $writer;
    open(STDERR, '>', '/dev/null') or POSIX::_exit(127);
    exec { $args[0] } @args or POSIX::_exit(127);
  }
  close $writer;
  my ($running, $status, $eof, $out) = (1, 0, 0, '');
  my $stop = sub { kill 'KILL', -$pid; if ($running) { kill 'KILL', $pid; waitpid($pid, 0); $running = 0 } };
  local $SIG{INT} = sub { $stop->(); exit 130 };
  local $SIG{TERM} = sub { $stop->(); exit 143 };
  local $SIG{HUP} = sub { $stop->(); exit 129 };
  require Time::HiRes;
  my $deadline = Time::HiRes::time() + 5;
  my $sel = IO::Select->new($reader);
  while (Time::HiRes::time() < $deadline) {
    if (!$eof && $sel->can_read(0.05)) {
      my $n = sysread($reader, my $part, 65536);
      last unless defined $n;
      if (!$n) { $eof = 1; $sel->remove($reader); close $reader }
      else { $out .= $part; last if length($out) > 4 * 1024 * 1024 }
    }
    if ($running && waitpid($pid, POSIX::WNOHANG()) == $pid) { $status = $?; $running = 0 }
    return ($status == 0, $out) if !$running && $eof;
    Time::HiRes::sleep(0.01) if $eof;
  }
  $stop->(); close $reader unless $eof;
  return (0, '');
}
sub discovery_ipv4 {
  my ($ip) = @_;
  return 0 if !defined $ip || ref $ip || $ip !~ /\A(?:[0-9]{1,3}\.){3}[0-9]{1,3}\z/;
  return !grep { $_ > 255 || (length($_) > 1 && /^0/) } split /\./, $ip;
}
sub discovery_targets {
  my ($network) = @_;
  $network =~ /\A(?:auto|tailscale|lan)\z/ or fail('invalid discovery network; use --network auto, tailscale or lan');
  if (length($ENV{MERCURY_DISCOVERY_ADDRS} // '')) {
    return ('custom', split /,/, $ENV{MERCURY_DISCOVERY_ADDRS});
  }
  my $port = $ENV{MERCURY_DISCOVERY_PORT} // 49733;
  $port =~ /\A[0-9]{1,5}\z/ && $port > 0 && $port < 65536 or fail('invalid discovery UDP port');
  my $tailscale = discovery_executable('tailscale');
  $network = $tailscale ? 'tailscale' : 'lan' if $network eq 'auto';
  my %addresses;
  if ($network eq 'tailscale') {
    my $advice = 'Start/sign in to Tailscale, choose --network lan explicitly, or use import --from user@host.';
    $tailscale or fail("Tailscale is not installed or not on PATH. $advice");
    my ($ok, $text) = discovery_command($tailscale, 'status', '--json');
    $ok or fail("cannot read Tailscale status (command failed, timed out, or returned too much data). $advice");
    my $state = eval { $json->decode($text) };
    ref($state) eq 'HASH' && !ref($state->{BackendState}) && ($state->{BackendState} // '') eq 'Running'
      && (!defined($state->{Peer}) || ref($state->{Peer}) eq 'HASH')
      or fail("Tailscale is not running or returned an unsupported status. $advice");
    my %self;
    if (ref($state->{Self}) eq 'HASH' && ref($state->{Self}{TailscaleIPs}) eq 'ARRAY') {
      $self{$_} = 1 for grep { discovery_ipv4($_) } @{$state->{Self}{TailscaleIPs}};
    }
    my $ipv6_only = 0;
    for my $peer (values %{$state->{Peer} // {}}) {
      next unless ref($peer) eq 'HASH' && JSON::PP::is_bool($peer->{Online}) && $peer->{Online}
        && ref($peer->{TailscaleIPs}) eq 'ARRAY';
      my @ips = grep { discovery_ipv4($_) && !/^0\./ && !/^(?:22[4-9]|23[0-9]|24[0-9]|25[0-5])\./ } @{$peer->{TailscaleIPs}};
      $ipv6_only++ if !@ips && grep { !ref($_) && /:/ } @{$peer->{TailscaleIPs}};
      $addresses{$_} = 1 for grep { !$self{$_} } @ips;
    }
    warnx('IPv6-only Tailscale peers cannot be discovered by this IPv4 responder') if $ipv6_only;
  } else {
    my @nets;   # [address, netmask] of each active broadcast-capable interface, for the subnet sweep
    if (my $ifconfig = discovery_executable('ifconfig')) {
      my ($ok, $text) = discovery_command($ifconfig);
      if ($ok) {
        for my $block (split /(?=^\S)/m, $text) {
          next unless $block =~ /\bUP\b/ && $block =~ /\bBROADCAST\b/ && $block !~ /\bLOOPBACK\b/;
          $addresses{$1} = 1 while $block =~ /(?:\bbroadcast\s+|\bBcast:)([0-9.]+)/g;
          while ($block =~ /\binet\s+(?:addr:)?([0-9.]+)\s+.*?(?:\bnetmask\s+|\bMask:)(0x[0-9a-fA-F]{8}|[0-9.]+)/g) {
            my ($a, $m) = ($1, $2);
            $m = join '.', unpack 'C4', pack 'N', hex $m if $m =~ /\A0x/i;
            push @nets, [$a, $m];
          }
        }
      }
    }
    if (!keys %addresses && (my $ip = discovery_executable('ip'))) {
      my ($ok, $text) = discovery_command($ip, '-4', '-o', 'addr', 'show', 'up');
      for my $line ($ok ? split /\n/, $text : ()) {
        next unless $line =~ /\binet\s+([0-9.]+)\/([0-9]{1,2})\s+brd\s+([0-9.]+)/;
        $addresses{$3} = 1;
        push @nets, [$1, join '.', unpack 'C4', pack 'N', ($2 ? (0xffffffff << (32 - $2)) & 0xffffffff : 0)];
      }
    }
    delete $addresses{$_} for grep { !discovery_ipv4($_) } keys %addresses;
    keys %addresses or fail('no active LAN broadcast addresses found with ifconfig or ip; use import --from user@host');
    # Replies to a broadcast query match no connection-tracking entry, so an importing computer whose
    # firewall denies unsolicited input drops them. Querying each address of a small subnet directly gets
    # replies that do match. Larger subnets (more than 1022 addresses) are only broadcast.
    my %sweep;
    for (@nets) {
      my ($a, $m) = @$_;
      next unless discovery_ipv4($a) && discovery_ipv4($m);
      my ($ai, $mi) = map { unpack 'N', pack 'C4', split /\./ } $a, $m;
      my $host = ~$mi & 0xffffffff;
      next if $host & ($host + 1);                 # not a contiguous netmask: never swept
      next unless $host >= 3 && $host <= 1023;     # /30 .. /22: at most 1022 addresses, checked before enumerating
      my $net = $ai & $mi; my $last = $net | $host;
      for my $h ($net + 1 .. $last - 1) { $sweep{join '.', unpack 'C4', pack 'N', $h} = 1 }
    }
    delete $sweep{$_} for keys %addresses, map { $_->[0] } @nets;   # never query this computer's own addresses
    return ($network, (map { "$_:$port" } sort keys %addresses), (map { "sweep:$_:$port" } sort keys %sweep));
  }
  return ($network, map { "$_:$port" } sort keys %addresses);
}
sub cmd_respond {
  my ($port, $parent, $lockfile, $template) = @_;
  my $reply = eval { $json->decode($template) }; ref $reply eq 'HASH' or fail('invalid responder identity');
  open(my $lock, '>>', $lockfile) or fail("cannot open $lockfile: $!");
  my $alive = sub { kill(0, $parent) && getppid() != 1 };
  # One responder per Mercury home; a waiting one takes over when the holder's session ends.
  until (flock($lock, Fcntl::LOCK_EX() | Fcntl::LOCK_NB())) { exit 0 unless $alive->(); sleep 1 }
  my $sock;
  until ($sock = IO::Socket::INET->new(LocalAddr => '0.0.0.0', LocalPort => $port, Proto => 'udp', ReuseAddr => 1, ReusePort => 1)) {
    warnx("discovery cannot listen on UDP port $port ($!); retrying"); for (1 .. 30) { exit 0 unless $alive->(); sleep 1 }
  }
  my $sel = IO::Select->new($sock); my ($window, $sent) = (time, 0);
  while ($alive->()) {
    next unless $sel->can_read(1);
    my $peer = $sock->recv(my $buf, 2048); defined $peer or next;
    next unless length($buf) >= 512 && length($buf) <= 1024 && $buf =~ /\A\Q$QUERY\E([A-Za-z0-9]{8,64}) *\z/;
    ($window, $sent) = (time, 0) if time != $window;
    next if ++$sent > 20;
    my $out = $json->encode({ %$reply, nonce => $1 });
    length($out) < 512 or next;
    $sock->send($out, 0, $peer);
  }
}
# discover-stream: one JSON line per newly validated computer as it answers, then a final
# {"done":1,...} line. Same loop, checks, retry schedule and bounds as discover.
sub cmd_discover_stream { $| = 1; cmd_discover(@_, sub { print $json->encode($_[0]), "\n" }) }
sub cmd_discover {
  my $emit = ref $_[-1] eq 'CODE' ? pop : undef;
  my ($seconds, $local, @addrs) = @_;
  my $network = 'custom';
  if (@addrs && $addrs[0] eq '--network') {
    @addrs == 2 or fail('invalid discovery network arguments');
    ($network, @addrs) = discovery_targets($addrs[1]);
  }
  my $sock = IO::Socket::INET->new(LocalAddr => '0.0.0.0', Proto => 'udp', Broadcast => 1) or fail("cannot open a UDP socket: $!");
  my $nonce = join '', map { sprintf '%02x', int rand 256 } 1 .. 12;
  my $query = $QUERY . $nonce; $query .= ' ' x (512 - length $query);
  my (@dest, @sweep, %allowed, @queried);
  for (@addrs) {
    my ($s, $h, $p) = /\A(sweep:)?([0-9.]+):([0-9]{1,5})\z/ or next;
    next unless discovery_ipv4($h) && $p > 0 && $p < 65536;
    my $ip = Socket::inet_aton($h) or next;
    push @{ $s ? \@sweep : \@dest }, Socket::pack_sockaddr_in($p, $ip); $allowed{$h} = 1; push @queried, "$h:$p";
  }
  require Time::HiRes;
  my $sel = IO::Select->new($sock); my $start = Time::HiRes::time(); my ($next, %seen, @found) = (0);
  while ((@dest || @sweep) && (my $now = Time::HiRes::time()) < $start + $seconds) {
    if ($now >= $start + $next && $next <= 1.5) {
      $sock->send($query, 0, $_) for @dest;
      if ($next == 0 || $next == 1) { $sock->send($query, 0, $_) for @sweep }   # the sweep is sent twice
      $next += 0.5;
    }
    next unless $sel->can_read(0.1);
    my $peer = $sock->recv(my $buf, 2048); defined $peer && length $buf < 2048 or next;
    my $r = eval { $json->decode($buf) }; ref $r eq 'HASH' or next;
    ($r->{mercury} // '') eq 'here' && ($r->{v} // '') eq '1' && ($r->{nonce} // '') eq $nonce or next;
    next if grep { !text_ok($r->{$_}, 128) || !length $r->{$_} } qw(instance user host);
    next unless defined $r->{ssh_port} && !ref $r->{ssh_port} && $r->{ssh_port} =~ /\A\d{1,5}\z/ && $r->{ssh_port} > 0 && $r->{ssh_port} < 65536;
    my ($pport, $paddr) = Socket::unpack_sockaddr_in($peer);
    my $address = Socket::inet_ntoa($paddr);
    next if $network eq 'tailscale' && !$allowed{$address};
    next if $r->{instance} eq $local || $seen{$r->{instance}}++;
    push @found, { instance => $r->{instance}, user => $r->{user}, host => $r->{host}, ip => $address, ssh_port => 0 + $r->{ssh_port} };
    $emit->({ %{ $found[-1] }, network => $network }) if $emit;
  }
  if ($emit) { print $json->encode({ done => 1, network => $network, found => scalar @found, queried => scalar @queried }), "\n"; return }
  print $json->encode({ network => $network, computers => \@found, queried => \@queried }), "\n";
}

my $cmd = shift // '';
if ($cmd eq 'export') { cmd_export(@ARGV) }
elsif ($cmd eq 'extract') { cmd_extract(@ARGV) }
elsif ($cmd eq 'place' && @ARGV == 2) { cmd_place(@ARGV) }
elsif ($cmd eq 'move' && (@ARGV == 3 || @ARGV == 4)) { cmd_move(@ARGV) }
elsif ($cmd eq 'safe-remove' && (@ARGV == 1 || (@ARGV == 2 && $ARGV[0] eq '--check'))) { cmd_safe_remove(@ARGV) }
elsif ($cmd eq 'respond' && @ARGV == 4) { cmd_respond(@ARGV) }
elsif ($cmd eq 'size' && @ARGV == 3) { cmd_size(@ARGV) }
elsif ($cmd eq 'discover' && @ARGV >= 2) { cmd_discover(@ARGV) }
elsif ($cmd eq 'discover-stream' && @ARGV >= 2) { cmd_discover_stream(@ARGV) }
else { fail('usage: transfer.pl export REPO COLLAB HEADER EXCLUDES DEST | extract SRC STAGE | place SRC DEST') }
