#!/usr/bin/env perl
# Advisory automatic-refusal status outside project authority. Never admission.
package MercuryProjectNotice;
use strict;
use warnings;
use Cwd qw(abs_path);
use Digest::SHA qw(sha256_hex);
use Fcntl qw(:DEFAULT :flock :mode O_NOFOLLOW O_NONBLOCK);
use IO::Handle ();
use JSON::PP ();
use POSIX qw(strftime);
my $JSON=JSON::PP->new->utf8->canonical;
sub directory {
    my ($path,$create)=@_;my @s=lstat($path);
    if(!@s && $create){mkdir($path,0700) or return;@s=lstat($path)}
    @s && S_ISDIR($s[2]) && !S_ISLNK($s[2]) && $s[4]==$< or return;
    return $path;
}
sub location {
    my ($collab,$create)=@_;
    defined($collab) && $collab =~ m{\A/} && length($collab)<=4096 && $collab !~ /[\x00-\x1f\x7f]/ or return;
    my $home=abs_path($ENV{HOME}//'');defined($home) && -d $home or return;
    my $dir="$home/.cache/mercury/project-notices";
    # A diagnostic must never become a write inside the refused authority tree.
    index($dir.'/',$collab.'/')!=0 or return;
    my $path=$home;
    for my $part(qw(.cache mercury project-notices)){$path.='/'.$part;directory($path,$create) or return}
    return ($dir,$dir.'/'.sha256_hex($collab).'.json');
}
sub read_notice {
    my ($path,$collab)=@_;my @s=lstat($path);
    @s && S_ISREG($s[2]) && $s[4]==$< && $s[7]<=4096 or return;
    sysopen(my $h,$path,O_RDONLY|O_NOFOLLOW|O_NONBLOCK) or return;
    my @o=stat($h);@o && $o[0]==$s[0] && $o[1]==$s[1] or return;
    my $n=sysread($h,my $raw,4097);defined($n) && $n<=4096 or return;
    my $v=eval{$JSON->max_depth(4)->decode($raw)};
    ref($v) eq 'HASH' && ($v->{schema}//'') eq '1' && ($v->{project_key}//'') eq sha256_hex($collab)
      && defined($v->{reason}) && !ref($v->{reason}) && length($v->{reason})<=500 && $v->{reason}!~/[^\x20-\x7e]/
      && defined($v->{launch}) && !ref($v->{launch}) && length($v->{launch})<=128
      && defined($v->{at}) && !ref($v->{at}) && $v->{at}=~/\A[0-9]{1,12}\z/ or return;
    return $v;
}
sub record {
    my ($collab,$reason)=@_;
    defined($reason) && $reason =~ /mercury project (?:identity|format):/ or return;
    $reason=substr($reason,0,400);$reason =~ s/[^\x20-\x7e]/ /g;
    $reason.='; inspect the project conflict and restart Mercury' unless $reason =~ /restart Mercury/;
    my ($dir,$path)=location($collab,1);defined($path) or return;
    sysopen(my $lock,$path.'.lock',O_RDWR|O_CREAT|O_NOFOLLOW|O_NONBLOCK,0600) or return;
    my @s=stat($lock);@s && S_ISREG($s[2]) && $s[4]==$< or return;
    flock($lock,LOCK_EX|LOCK_NB) or return; # diagnostics never wait behind work
    my $launch=substr($ENV{MERCURY_LAUNCH_ID}//'',0,128);my $now=time();
    if(my $old=read_notice($path,$collab)){
        return if $old->{launch} eq $launch && ($old->{reason} eq $reason || $now-$old->{at}<60);
    }
    my $raw=$JSON->encode({schema=>1,project_key=>sha256_hex($collab),launch=>$launch,at=>$now,reason=>$reason})."\n";
    length($raw)<=4096 or return;
    my $tmp=$path.'.tmp.'.$$;
    sysopen(my $h,$tmp,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_NONBLOCK,0600) or return;
    my $ok=eval {
        print {$h} $raw or die 'notice write';$h->flush && $h->sync or die 'notice sync';close($h) or die 'notice close';
        rename($tmp,$path) or die 'notice replace';
        sysopen(my $d,$dir,O_RDONLY|O_NOFOLLOW|O_NONBLOCK) or die 'notice directory';$d->sync or die 'notice directory sync';1;
    };
    unlink($tmp) unless $ok;
    return;
}
sub describe {
    my ($collab,$launch)=@_;my (undef,$path)=location($collab,0);return '' unless defined $path;
    my $v=read_notice($path,$collab) or return '';
    return '' if defined($launch) && length($launch) && $v->{launch} ne $launch;
    return 'Last automatic refusal ('.strftime('%Y-%m-%d %H:%M:%S UTC',gmtime($v->{at})).'): '.$v->{reason};
}
unless(caller){
    my ($c,$verb,@args)=@ARGV;
    if(($verb//'') eq 'record' && @args==1){record($c,$args[0])}
    elsif(($verb//'') eq 'show' && !@args){my $s=describe($c,$ENV{MERCURY_LAUNCH_ID});print "$s\n" if length $s}
    else{die "usage: project-notice.pl PHYSICAL_COLLAB record REASON | show\n"}
}
1;
