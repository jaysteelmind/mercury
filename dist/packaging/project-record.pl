#!/usr/bin/env perl
# One bounded lexical interpretation of project record headers. Semantic identity
# validation remains in mercury-resolve.sh. The brief after the first blank line
# is not parsed and is not subject to the header size limit.
package MercuryProjectRecord;
use strict;
use warnings;
use Fcntl qw(:DEFAULT O_NOFOLLOW O_NONBLOCK);
use Errno qw(ENOENT);
use Cwd qw(abs_path);
use File::Basename qw(dirname basename);
use File::Spec;

sub fail { die "mercury project record: $_[0]\n" }

sub identity_fail { die "mercury project identity: $_[0]\n" }
sub display_id {
    my ($id)=@_;return '<absent>' unless defined($id);
    return '<invalid>' if ref($id);
    my $s=substr($id,0,80);$s =~ s/([^\x20-\x7e])/sprintf('\\x{%02x}',ord($1))/ge;
    return "'$s".(length($id)>80 ? '...' : '')."'";
}
# Pure identity agreement for an already physical directory and a freshly read
# header. This is not layout, actor, format, readiness or mutation admission.
sub selected_id {
    my ($collab,$argument,$environment,$record)=@_;
    defined($collab) && !ref($collab) && $collab =~ m{\A/} && length($collab)<=4096
        && $collab !~ /[\x00-\x1f\x7f]/ or identity_fail('invalid physical collaboration');
    my ($id)=$collab =~ m{/([^/]+)\z};
    defined($id) && $id =~ /\A[a-z0-9][a-z0-9-]{0,39}\z/
        or identity_fail('invalid physical project ID '.display_id($id));
    for my $pair(['argument',$argument],['MERCURY_PROJECT_ID',$environment]){
        my ($name,$given)=@$pair;next if !defined($given) || (!ref($given) && $given eq '');
        !ref($given) && $given eq $id or identity_fail("$name ".display_id($given).
            ' differs from physical project ID '.display_id($id).
            ($name eq 'MERCURY_PROJECT_ID' ? '; restart Mercury to rebind this session' : ''));
    }
    if(defined($record)){
        ref($record) eq 'HASH' && ref($record->{fields}) eq 'HASH' or identity_fail('invalid record context');
        my $f=$record->{fields};
        if(exists($f->{project_id})){
            !ref($f->{project_id}) && defined($f->{project_id}) && $f->{project_id} eq $id
                or identity_fail('record project_id '.display_id($f->{project_id}).' differs from physical project ID '.display_id($id));
        }else{
            ($f->{record}//'') !~ /\A(?:project|mercury-project)\z/
                or identity_fail('project record is missing project_id for '.display_id($id));
        }
    }
    return $id;
}

# Bind a directory alias once at an entry boundary. A new project's ordinary
# missing suffix is permitted without creating it; dangling links and inspection
# errors are not absence. Never use this to resolve the record file itself.
sub canonical_directory {
    my ($path)=@_;
    defined($path) && !ref($path) && length($path)<=4096 && $path =~ m{\A/}
        && $path !~ /[\x00-\x1f\x7f]/ or fail('invalid directory path');
    $path =~ s{/+\z}{} if $path ne '/';
    $path='/' if $path eq '';
    my @tail;
    while(1){
        my @st=lstat($path);
        if(@st){
            my $physical=abs_path($path);
            defined($physical) && -d $physical or fail('cannot resolve directory');
            my $resolved=$physical.(@tail ? ($physical eq '/' ? '' : '/').join('/',@tail) : '');
            length($resolved)<=4096 && $resolved !~ /[\x00-\x1f\x7f]/ or fail('invalid resolved directory');
            return $resolved;
        }
        $! == ENOENT or fail('cannot inspect directory');
        my $part=basename($path);
        $part ne '.' && $part ne '..' && $part ne '/' or fail('ambiguous missing directory');
        unshift @tail,$part;
        $path=dirname($path);
    }
}

# read_header(PATH, OPTIONAL) -> undef only for an absent optional record, or
# {raw, fields}. Reject duplicate keys and malformed headers before returning any
# fields. Byte grammar matches the identity validator; CRLF/BOM are not normalized.
sub read_header {
    my ($path,$optional)=@_;
    defined($path) && !ref($path) or fail('invalid record path');
    my @before=lstat($path);
    if(!@before){return undef if $optional && $! == ENOENT; fail('cannot inspect record')}
    -f _ && !-l _ or fail('record is not a regular file');
    sysopen(my $fh,$path,O_RDONLY|O_NOFOLLOW|O_NONBLOCK) or fail('cannot open record');
    my @opened=stat($fh);
    @opened && -f $fh && $opened[0]==$before[0] && $opened[1]==$before[1] or fail('record changed while opening');
    my ($pending,$raw,$used,$done)=('','',0,0); my %fields;
    my $line=sub {
        my ($s,$bytes)=@_;
        # Same C-locale blank-line boundary as identity resolution. Controls in
        # a nonblank header line are forbidden, including tabs and CR.
        if($s =~ /\A[ \t\r\f\x0b]*\z/){$done=1;return}
        $used+=$bytes; $used<=65536 or fail('header exceeds 65536 bytes');
        $s !~ /[\x00-\x1f\x7f]/ or fail('control byte in header');
        $s =~ /\A([a-z0-9_]+):(.*)\z/s or fail('malformed header line');
        my ($key,$value)=($1,$2);
        !exists($fields{$key}) or fail("duplicate header key: $key");
        $value =~ s/\A +//;
        $fields{$key}=$value; $raw.=$s."\n";
    };
    while(!$done){
        my $n=sysread($fh,my $buf,4096); defined($n) or fail('cannot read record');
        if(!$n){$line->($pending,length($pending)) if length($pending);last}
        $pending.=$buf;
        while(!$done && (my $end=index($pending,"\n"))>=0){
            my $s=substr($pending,0,$end+1,'');chop $s;
            $line->($s,$end+1);
        }
        !$done && $used+length($pending)>65536 and fail('header exceeds 65536 bytes');
    }
    close($fh) or fail('cannot close record');
    length($raw) or fail('empty header');
    return {raw=>$raw,fields=>\%fields};
}

unless(caller){
    my ($cmd,$path,$key)=@ARGV;
    eval {
        defined($cmd) && defined($path) && ((($cmd eq 'header' || $cmd eq 'directory') && @ARGV==2) ||
            ($cmd eq 'field' && @ARGV==3 && $key =~ /\A[a-z0-9_]+\z/)) or fail('usage: project-record.pl directory DIR | header FILE | field FILE KEY');
        if($cmd eq 'directory'){
            print canonical_directory($path)."\n";
        }else{
            $path=File::Spec->rel2abs($path);
            my $dir=canonical_directory(dirname($path));
            my $r=read_header($dir.'/'.basename($path),0);
            print($cmd eq 'header' ? $r->{raw} : (($r->{fields}{$key}//'')."\n"));
        }
        1;
    } or do { print STDERR $@; exit 2 };
}
1;
