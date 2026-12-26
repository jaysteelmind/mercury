#!/usr/bin/env perl
# Resolve a compatible Python, or bootstrap a pinned private runtime during installation only.
use strict;
use warnings;
use Cwd qw(abs_path);
use File::Basename qw(dirname);
use File::Spec ();
use File::Path qw(make_path remove_tree);
use File::Temp qw(tempdir);
use Fcntl qw(:DEFAULT :flock :mode);
use Digest::SHA;
use JSON::PP;
use POSIX qw(uname WNOHANG);
use Time::HiRes qw(time sleep);

sub fail { die "Mercury cloud runtime: $_[0]\n" }
sub which {
    my ($name)=@_;
    for my $dir (split /:/,$ENV{PATH}//'') { next unless length $dir;return "$dir/$name" if -f "$dir/$name" && -x _ }
    return;
}
sub probe {
    my ($python)=@_;return 0 unless -f $python && -x _;
    my $pid=fork();defined $pid or fail('cannot inspect Python');
    if (!$pid) {
        open STDOUT,'>','/dev/null';open STDERR,'>','/dev/null';
        exec $python,'-I','-B','-c','import sys,ssl,fcntl,hashlib,gzip,json,ctypes; assert sys.version_info >= (3,9)';exit 127;
    }
    my $end=time()+5;
    while (time()<$end) {if (waitpid($pid,WNOHANG)==$pid) {return $?==0} sleep .05}
    kill 'KILL',$pid;waitpid($pid,0);return 0;
}
sub private_dir {
    my ($path)=@_;
    make_path($path,{mode=>0700}) unless -e $path || -l $path;
    my @s=lstat $path;
    @s && S_ISDIR($s[2]) && $s[4]==$< && ($s[2]&0777)==0700 or fail('unsafe private runtime directory');
}
my $mode=shift(@ARGV)//'resolve';!@ARGV && ($mode eq 'resolve' || $mode eq 'ensure') or fail('expected resolve or ensure');
my ($os,undef,undef,undef,$arch)=uname();
my $key=lc($os).'-'.$arch;
my $metadata=dirname(abs_path(__FILE__)).'/runtime-pins.json';
open my $pins,'<',$metadata or fail('runtime pins missing');
my $assets=decode_json(do {local $/;<$pins>});close $pins;
my $asset=$assets->{$key};
my $base=length($ENV{XDG_DATA_HOME}//'') ? $ENV{XDG_DATA_HOME} : "$ENV{HOME}/.local/share";
$base =~ m{\A/} or fail('XDG_DATA_HOME must be absolute');
my $cache="$base/mercury/runtime";
my $target=$asset ? "$cache/$asset->{sha256}" : '';
if (length $target && (-e $target || -l $target)) {
    private_dir($cache);private_dir($target);
    my $python="$target/python/bin/python3";
    probe($python) or fail('cached runtime is damaged; retained for administrator inspection');
    print "$python\n";exit 0;
}
my $existing=which('python3');
# Dispatchers such as mise choose the interpreter from the invoked filename.
$existing=File::Spec->rel2abs($existing) if defined $existing;
# Apple's command-line-tools placeholder can open a GUI installer. Do not invoke that stub.
if ($existing && !($os eq 'Darwin' && abs_path($existing) eq '/usr/bin/python3' && !-d '/Library/Developer/CommandLineTools')) {
    if (probe($existing)) {print "$existing\n";exit 0}
}
$mode eq 'ensure' or fail('Python 3.9+ unavailable; run the Mercury installer to prepare its private runtime');
$asset or fail("no pinned Python runtime for $key");
$asset->{sha256} =~ /\A[0-9a-f]{64}\z/ && $asset->{url} =~ m{\Ahttps://[^\s]+\z} && $asset->{size}=~/\A[1-9][0-9]*\z/ or fail('invalid runtime pin');
if ($os eq 'Linux') {
    my $getconf=which('getconf') or fail('unsupported Linux C library: glibc required');
    open my $libc,'-|',$getconf,'GNU_LIBC_VERSION' or fail('cannot identify C library');
    my $version=<$libc>//'';close $libc;
    $?==0 && $version=~/glibc/ or fail('portable Python currently requires glibc Linux');
}
private_dir($cache);
sysopen my $lock,"$cache/.lock",O_RDWR|O_CREAT|O_NOFOLLOW,0600 or fail('cannot lock runtime');
my @s=stat $lock;
S_ISREG($s[2]) && $s[4]==$< && ($s[2]&0777)==0600 && $s[3]==1 or fail('unsafe runtime lock');
flock($lock,LOCK_EX) or fail('cannot own runtime lock');
if (-e $target || -l $target) {
    private_dir($target);probe("$target/python/bin/python3") or fail('cached runtime damaged');
    print "$target/python/bin/python3\n";exit 0;
}
my $curl=which('curl') or fail('HTTPS downloader missing; installer must prepare curl');
my $tar=which('tar') or fail('tar unavailable');
my $stage=tempdir('.fetch-XXXXXXXX',DIR=>$cache,CLEANUP=>1);
my $archive="$stage/python.tar.gz";
print STDERR "Mercury cloud setup: downloading pinned Python runtime for $key (SHA-256 verified).\n";
system($curl,'--fail','--location','--silent','--show-error','--proto','=https','--proto-redir','=https',
       '--connect-timeout','10','--max-time','60','--max-filesize',"$asset->{size}",'--output',$archive,$asset->{url})==0 or fail('runtime download failed; rerun install/update to retry');
open my $bytes,'<:raw',$archive or fail('runtime download missing');
my $sha=Digest::SHA->new(256)->addfile($bytes)->hexdigest;close $bytes;
$sha eq $asset->{sha256} && -s $archive==$asset->{size} or fail('runtime archive integrity mismatch');
# Verify the entire archive before extracting into a private staging directory.
open my $listing,'-|',$tar,'-tzf',$archive or fail('cannot inspect archive');
my $valid=1;my $count=0;
while (<$listing>) {chomp;$count++;$valid=0 if !m{\Apython/} || /[\x00-\x1f\x7f]/ || m{(?:\A|/)\.\.(?:/|\z)} }
close $listing;$?==0 && $valid && $count or fail('unsafe runtime archive layout');
system($tar,'-xzf',$archive,'-C',$stage)==0 or fail('cannot extract runtime');
unlink $archive or fail('cannot remove archive');
probe("$stage/python/bin/python3") or fail('downloaded Python cannot run on this OS');
rename $stage,$target or fail('cannot publish runtime');
print "$target/python/bin/python3\n";
