#!/usr/bin/env perl
# Read-only, bounded archive indexes. History supplies no execution authority.
package MercuryPlanHistory;
use strict;
use warnings;
use File::Basename qw(dirname);
use Fcntl qw(:mode);
use Errno qw(ENOENT);
use Digest::SHA qw(sha256_hex);
use JSON::PP ();
use Time::HiRes ();
require(dirname(__FILE__).'/project-format.pl');
require(dirname(__FILE__).'/roster.pl');
require(dirname(__FILE__).'/agent-change.pl');
require(dirname(__FILE__).'/plan-state.pl');
sub fail {die "plan history: $_[0]\n"}
sub aid {defined($_[0]) && !ref($_[0]) && $_[0] =~ /\A[a-f0-9]{32}\z/}
sub exists_path {
    my ($s,$p)=@_;MercuryChange::safe_path($s,$p);
    my @st=lstat($p);return 1 if @st;
    $! == ENOENT or fail("cannot inspect history path $p: $!");
    return 0;
}
sub read_json {MercuryChange::decode(MercuryChange::read_file($_[0],$_[1]))}
sub hash_fields {
    my ($x)=@_;return MercuryChange::keys_exact($x,'sha256 size') && MercuryChange::integer($x->{size}) && $x->{size}<=2097152
      && defined($x->{sha256}) && !ref($x->{sha256}) && $x->{sha256} =~ /\A[a-f0-9]{64}\z/;
}
sub provenance_identity {
    my ($x)=@_;return MercuryChange::keys_exact($x,'path device inode') && MercuryChange::scalar_text($x->{path},4096)
      && $x->{path} =~ m{\A/} && MercuryChange::integer($x->{device}) && MercuryChange::integer($x->{inode});
}
sub receipt {
    my ($s,$pid,$a)=@_;MercuryPlanState::plan_id($pid) && aid($a) or fail('invalid archive reference');
    my $dir="$s->{collab}/state/plan-archive/$pid/$a";
    my $r=read_json($s,"$dir/receipt.json");
    MercuryChange::keys_exact($r,'schema project_id plan_id archive_id prepared_at status state spec provenance')
      && MercuryChange::integer($r->{schema}) && $r->{schema}==1 && ($r->{project_id}//'') eq $s->{id}
      && ($r->{plan_id}//'') eq $pid && ($r->{archive_id}//'') eq $a
      && MercuryChange::integer($r->{prepared_at}) && ($r->{status}//'') =~ /\A(?:complete|aborted)\z/
      && hash_fields($r->{state}) && hash_fields($r->{spec}) or fail('invalid archive receipt');
    my $p=$r->{provenance};
    MercuryChange::keys_exact($p,'collaboration source_app state_path spec_path state_identity spec_identity actor')
      && provenance_identity($p->{collaboration}) && provenance_identity($p->{source_app})
      && ($p->{state_path}//'') eq "state/plans/$pid.state.tsv" && ($p->{spec_path}//'') eq "plans/$pid.md" or fail('invalid archive provenance');
    for(qw(state_identity spec_identity)){
        my $x=$p->{$_};MercuryChange::keys_exact($x,'device inode mode size sha256') && hash_fields({map {$_=>$x->{$_}} qw(size sha256)}) or fail('invalid archive file provenance');
        for(qw(device inode mode)){MercuryChange::integer($x->{$_}) or fail('invalid archive file identity')}
    }
    my $actor=$p->{actor};
    MercuryChange::keys_exact($actor,'participant seat incarnation launch') && defined($actor->{participant}) && !ref($actor->{participant})
      && $actor->{participant} =~ /\A(?:operator|[a-z][a-z0-9-]{0,39})\z/ && defined($actor->{seat}) && !ref($actor->{seat})
      && $actor->{seat} =~ /\A(?:left|right|operator)\z/ && MercuryChange::integer($actor->{incarnation})
      && defined($actor->{launch}) && !ref($actor->{launch}) && length($actor->{launch})<=200 or fail('invalid archive actor provenance');
    # Content proof is portable across copies and restores. Historical device,
    # inode and absolute path observations are never current authority.
    for my $name(qw(state spec)){
        my $path="$dir/".($name eq 'state'?'state.tsv':'spec.md');
        my $raw=MercuryChange::read_file($s,$path);
        length($raw)==$r->{$name}{size} && sha256_hex($raw) eq $r->{$name}{sha256} or fail("damaged archive $name copy");
    }
    my $committed=0;
    if(exists_path($s,"$dir/source.state.tsv")){
        my $raw=MercuryChange::read_file($s,"$dir/source.state.tsv");
        length($raw)==$r->{state}{size} && sha256_hex($raw) eq $r->{state}{sha256} or fail('damaged archive commit proof');
        $committed=1;
    }
    return {archive_id=>$a,plan_id=>$pid,status=>$r->{status},committed=>$committed,prepared_at=>$r->{prepared_at},path=>$dir,receipt=>$r};
}
sub read_index {
    my ($s,$pid)=@_;MercuryPlanState::plan_id($pid) or fail('invalid plan id');
    my $dir="$s->{collab}/state/plan-archive/$pid";
    return undef unless exists_path($s,$dir);
    my $i=read_json($s,"$dir/latest.json");
    MercuryChange::keys_exact($i,'schema project_id plan_id last_attempt prior_committed')
      && MercuryChange::integer($i->{schema}) && $i->{schema}==1 && ($i->{project_id}//'') eq $s->{id}
      && ($i->{plan_id}//'') eq $pid && aid($i->{last_attempt})
      && (!defined($i->{prior_committed}) || aid($i->{prior_committed}) && $i->{prior_committed} ne $i->{last_attempt}) or fail('invalid archive index');
    return $i;
}
sub project_index {
    my ($s)=@_;my $dir="$s->{collab}/state/plan-archive";
    return undef unless exists_path($s,$dir);
    my $i=read_json($s,"$dir/latest.json");
    MercuryChange::keys_exact($i,'schema project_id plan_id last_attempt') && MercuryChange::integer($i->{schema}) && $i->{schema}==1
      && ($i->{project_id}//'') eq $s->{id} && MercuryPlanState::plan_id($i->{plan_id}) && aid($i->{last_attempt}) or fail('invalid project archive index');
    return $i;
}
sub checked_context {
    my ($s)=@_;ref($s) eq 'HASH' or fail('invalid history context');
    my $id=MercuryProjectFormat::assert_project({collab=>$s->{collab},project_id=>$s->{id}});
    return {%$s,id=>$id};
}
sub inspect {
    my ($s,$pid)=@_;my $out={history=>'none',current=>0};
    eval {$s=checked_context($s);1} or do {
        my $e=$@;$e =~ s/[\x00-\x1f\x7f]/ /g;
        return {history=>'unavailable',current=>0,error=>substr($e,0,500)};
    };
    eval {
        if(!defined($pid) || $pid eq ''){my $i=project_index($s);return $out unless $i;$pid=$i->{plan_id}}
        MercuryPlanState::plan_id($pid) or fail('invalid plan id');$out->{plan_id}=$pid;
        my $current="$s->{collab}/state/plans/$pid.state.tsv";
        if(exists_path($s,$current)){
            my $raw=MercuryChange::read_file($s,$current);$out->{current}=1;
            $out->{status}=($raw =~ /^_plan\t([^\t\n]+)\t/m)?$1:'invalid';
        }
        my $i=read_index($s,$pid);return $out unless $i;
        $out->{index}=$i;my $last=receipt($s,$pid,$i->{last_attempt});$out->{last}=$last;
        if(defined($i->{prior_committed})){
            $out->{committed}=receipt($s,$pid,$i->{prior_committed});
            $out->{committed}{committed} or fail('prior archive is not committed');
        }
        if($last->{committed}){$out->{committed}=$last;$out->{history}='archived'}
        else{$out->{history}='prepared'}
        1;
    } or do {my $e=$@;$e =~ s/\s+\z//;$out->{history}='damaged';$out->{error}=$e};
    return $out;
}
sub describe {
    my ($o)=@_;return '' if $o->{history} eq 'none';
    return "history unavailable: $o->{error}" if $o->{history} eq 'unavailable';
    my $prefix=$o->{current}?"current ($o->{status}); ":'';
    return $prefix."damaged history: $o->{error}" if $o->{history} eq 'damaged';
    my $last=$o->{last};my $age=time()-$last->{prepared_at};$age=0 if $age<0;
    return $prefix."archive attempt prepared id=$last->{archive_id} age=${age}s; inspect mercury plan history $o->{plan_id}" if $o->{history} eq 'prepared';
    return $prefix."archived ($last->{status}) id=$last->{archive_id}";
}
sub assert_start {
    my ($s,$pid,$flag)=@_;defined($flag) && $flag ne '' && $flag ne '--rerun-archived' and fail('unknown start option');
    my $o=inspect($s,$pid);
    $o->{history} ne 'unavailable' or fail(describe($o));
    $o->{history} ne 'damaged' && $o->{history} ne 'prepared' or fail(describe($o).'; inspect/retry archive before starting');
    $o->{history} ne 'archived' || ($flag//'') eq '--rerun-archived'
      or fail("plan $pid is archived; inspect mercury plan history $pid; explicit rerun: mercury plan start $pid --rerun-archived");
    return 1;
}
sub history {
    my ($s,$pid,$after)=@_;MercuryPlanState::plan_id($pid) && (!defined($after) || aid($after)) or fail('invalid history arguments');
    $s=checked_context($s);
    my $dir="$s->{collab}/state/plan-archive/$pid";
    return "PLAN_HISTORY id=$pid none\n" unless exists_path($s,$dir);
    opendir(my $d,$dir) or fail('cannot read history directory');
    # Retain only the next page in memory, including when old history is large.
    # Enumeration itself has a finite elapsed budget; operational readers never
    # use this full history path.
    my $end=Time::HiRes::clock_gettime(Time::HiRes::CLOCK_MONOTONIC())+3;my @page;
    while(defined(my $n=readdir($d))){
        Time::HiRes::clock_gettime(Time::HiRes::CLOCK_MONOTONIC())<$end or fail('history enumeration timeout; inspect archive directory');
        next if $n eq '.' || $n eq '..' || $n eq 'latest.json';aid($n) or fail('unexpected archive entry');next if defined($after) && $n le $after;
        push @page,$n;@page=sort @page;pop @page if @page>21;
    }
    closedir $d;my $more=@page>20;pop @page if $more;my $text="PLAN_HISTORY id=$pid\n";
    for my $a(@page){
        my $r=eval{receipt($s,$pid,$a)};
        if(!$r){my $e=$@;$e =~ s/\s+/ /g;$text.="  damaged or incomplete attempt=$a path=$dir/$a ($e)\n";next}
        my $age=time()-$r->{prepared_at};$age=0 if $age<0;
        $text.='  '.($r->{committed}?'archived':'prepared')." ($r->{status}) id=$a age=${age}s path=$r->{path}\n";
    }
    $text.="NEXT mercury plan history $pid --after $page[-1]\n" if $more;
    return $text;
}
unless(caller){
    my ($c,$id,$cmd,$pid,@args)=@ARGV;my $rc=0;
    eval {
        $id=MercuryProjectFormat::assert_project({collab=>$c,project_id=>$id});
        MercuryChange::identity($c);my $s={collab=>$c,id=>$id};
        if($cmd eq 'describe'){!@args or fail('unexpected arguments');my $o=inspect($s,$pid);my $text=describe($o);$o->{history} ne 'unavailable' or fail($text);print "PLAN_HISTORY id=".($o->{plan_id}//'?')." $text\n" if length $text}
        elsif($cmd eq 'assert-start'){@args<=1 or fail('unexpected start arguments');assert_start($s,$pid,$args[0])}
        elsif($cmd eq 'history'){@args==0 || @args==2 && $args[0] eq '--after' or fail('usage: history PLAN_ID [--after ARCHIVE_ID]');print history($s,$pid,$args[1])}
        else{fail('unknown history operation')}
        1;
    } or do {print STDERR $@;$rc=2};exit $rc;
}
1;
