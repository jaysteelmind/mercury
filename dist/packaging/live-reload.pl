#!/usr/bin/env perl
# Mercury live reload protocol 1
# A stable parent in the live pane owns the two coordinator children.
# Only the installed sibling selected by the confirmed update can take over.
use strict;
use warnings;
use Cwd qw(realpath);
use File::Basename qw(dirname basename);
use File::Temp qw(tempdir tempfile);
use File::Path qw(remove_tree);
use Fcntl qw(:DEFAULT :flock :mode);
use FindBin qw($RealBin);
use IO::Socket::UNIX;
use IO::Select;
use JSON::PP;
use POSIX qw(WNOHANG);
use Time::HiRes qw(sleep clock_gettime CLOCK_MONOTONIC);
my $app=realpath("$RealBin/..");
my $versions=dirname($app);
my $root=dirname($versions);
my $link="$root/current";
my $key='@mercury_reload';
sub now {clock_gettime(CLOCK_MONOTONIC)}
sub capture {
 my @cmd=@_;
 open my $f,'-|',@cmd or die "cannot run $cmd[0]\n";
 local $/;my $out=<$f>//'';close $f or die "$cmd[0] failed\n";
 $out=~s/\n\z//;return $out;
}
sub read_file {
 my($path)=@_;
 sysopen(my $f,$path,O_RDONLY|O_NOFOLLOW|O_NONBLOCK) or die "cannot read $path\n";
 my @st=stat($f);S_ISREG($st[2]) && $st[7]<=16384 or die "invalid file $path\n";
 local $/;my $data=<$f>//'';length($data)<=16384 or die "oversized file\n";return $data;
}
sub fields {
 my %m;
 for(split /\n/,read_file(shift)){
  next unless /^([a-z_]+): (.*)$/;
  die "duplicate field\n" if exists $m{$1};$m{$1}=$2;
 }
 return \%m;
}
sub marker {
 my($dir)=@_;my $m=fields("$dir/.mercury-install-root");
 ($m->{protocol_version}//'') eq '1' && ($m->{state_schema}//'') eq '1' &&
 ($m->{current_link}//'') eq $link && ($m->{version}//'') eq basename($dir)
 or die "incompatible installation\n";
 return $m;
}
sub target {
 my($commit,$release)=@_;
 my $to=realpath($link)//'';
 -l $link && $to ne $app && dirname($to) eq $versions && basename($versions) eq 'versions'
  or die "active version changed\n";
 my $m=marker($to);
 $commit=~/\A[0-9a-f]{40}(?:[0-9a-f]{24})?\z/ && $release=~/\Av[0-9]+(?:\.[0-9]+){1,3}\z/ &&
 ($m->{channel_commit}//'') eq $commit && ($m->{release}//'') eq $release or die "unexpected release\n";
 return $to;
}
my $mode=shift;
if($mode eq 'request'){
 alarm 145;
 my($commit,$release,@binding)=@ARGV;
 my $to=target($commit,$release);
 my $path=capture('tmux','show-options','-qv','-t',$ENV{TMUX_PANE},$key);
 $path =~ m{\A/tmp/mercury-live-[a-zA-Z0-9_]+/control\z} && -S $path && -O $path or die "no reload host\n";
 my $s=IO::Socket::UNIX->new(Peer=>$path) or die "reload unavailable\n";
 print $s encode_json([$commit,$release,@binding,$app,$ENV{TMUX_PANE}]),"\n";
 my $line=<$s>//'';
 $line eq "ok\n" && target($commit,$release) eq $to or exit 1;
 print "$to\n";exit 0;
}
die "invalid action\n" unless $mode eq 'host';
my ($collab,$project,$session,$left,$right,$live,$launch,$pane)=
 @ENV{qw(MERCURY_COLLAB MERCURY_PROJECT_ID MERCURY_SESSION MERCURY_LEFT_PANE MERCURY_RIGHT_PANE MERCURY_LIVE_DIR MERCURY_LAUNCH_ID TMUX_PANE)};
my $dir=tempdir('mercury-live-XXXXXXXX',DIR=>'/tmp',CLEANUP=>0);
my $server=IO::Socket::UNIX->new(Local=>"$dir/control",Listen=>1) or die "cannot create control socket\n";
my $select=IO::Select->new($server);
my $owner=$$;
END {remove_tree($dir) if defined $owner && $$==$owner}
my $serial=0;
$ENV{MERCURY_SESSION_ID}||='s-'.POSIX::strftime('%Y%m%dT%H%M%SZ',gmtime)."-$$";
sub start {
 my($tree,$gate)=@_;
 my $work="$dir/".++$serial;mkdir $work,0700 or die "cannot create worker directory\n";
 my $pid=fork();defined $pid or die "fork failed\n";
 if(!$pid){
  alarm 0;
  $SIG{$_}='DEFAULT' for qw(INT TERM HUP PIPE ALRM);
  exec "$tree/bin/mercury-live",'run','managed',$work,$gate or POSIX::_exit(127);
 }
 return ($pid,$work);
}
my($pid,$work)=start($app,'');
my ($sid,$switched);
eval {
 $sid=capture('tmux','display-message','-p','-t',$pane,'#{session_id}');
 $sid=~/\A\$\d+\z/ or die "invalid session\n";
 capture('tmux','set-option','-t',$sid,$key,"$dir/control");
};
warn $@ if $@;
sub lock_path {
 my($path,$mode)=@_;
 sysopen(my $f,$path,O_CREAT|O_RDWR|O_NOFOLLOW|O_NONBLOCK,0600) or die "lock unavailable\n";
 my @s=stat($f);
 S_ISREG($s[2]) && $s[4]==$< && flock($f,$mode|LOCK_NB) or die "operation in progress\n";
 return $f;
}
sub verify_session {
 my($panel,$expected,$tree)=@_;$expected//=$pid;$tree//=$app;
 my $inst=fields("$live/instance.md");
 read_file("$live/mercury-live.pid") eq "$expected\n" && ($inst->{pid}//'') eq $expected &&
 ($inst->{launch_id}//'') eq $launch && ($inst->{session}//'') eq $session &&
 ($inst->{collab}//'') eq $collab && ($inst->{app}//'') eq "$tree/bin" &&
 $live eq "$collab/state/live" && realpath($live) eq $live or die "session changed\n";
 my $env=capture('tmux','show-environment','-t',$sid);
 my %vars=map {split /=/,$_,2} grep {/=/} split /\n/,$env;
 for([MERCURY_APP=>$tree],[MERCURY_LAUNCH_ID=>$launch],[MERCURY_PROJECT_ID=>$project],[MERCURY_COLLAB=>$collab]){
  ($vars{$_->[0]}//'') eq $_->[1] or die "session binding changed\n";
 }
 my %panes=map {split / /,$_,2} split /\n/,capture('tmux','list-panes','-t',$pane,'-F','#{pane_id} #{pane_pid} #{pane_dead} #{session_id}');
 my %seen;
 for($left,$right,$pane,$panel){
  !$seen{$_}++ && ($panes{$_}//'')=~/\A\d+ 0 \Q$sid\E\z/ or die "pane unavailable\n";
 }
 return join('|',@panes{$left,$right,$pane,$panel});
}
sub publish {
 my($file,$data)=@_;
 my($f,$tmp)=tempfile('.reload-XXXXXXXX',DIR=>$live);
 print $f $data or die "write failed\n";
 close $f && rename($tmp,"$live/$file") or die "cannot publish $file\n";
}
sub alive {
 my($p)=@_;return waitpid($p,WNOHANG)==0;
}
sub until_ready {
 my($file,$child,$seconds)=@_;
 my $end=now()+$seconds;
 while(!-d $file){
  die "worker pause refused\n" if -d "$work/switch/refused";
  now()<$end && alive($child) or die "coordinator unavailable at ".basename($file)."\n";
  sleep .05;
 }
}
sub switch_version {
 my($conn)=@_;
 local $SIG{ALRM}=sub{die "reload timed out\n"};alarm 3;
 my $line='';while(length($line)<4096 && $line!~/\n/){sysread($conn,my $buf,4096) or die "missing request\n";$line.=$buf}
 my $req=decode_json($line);ref($req) eq 'ARRAY' && @$req==11 && !grep {ref || !defined} @$req or die "invalid request\n";
 my($commit,$release,@binding)=@$req;
 my $panel=pop @binding;
 encode_json(\@binding) eq encode_json([$collab,$project,$session,$left,$right,$live,$launch,$app]) or die "wrong launch\n";
 alarm 90;
 my $panes=verify_session($panel);
 my $install=lock_path("$root/.install.lock",LOCK_EX);
 my $to=target($commit,$release);
 marker($app);
 my $hash=marker($to)->{inventory_hash}//'';
 $hash=~/\A[0-9a-f]{64}\z/ && capture("$app/bin/mercury-package",'hash','--skip-marker',$to)=~/^inventory_hash=\Q$hash\E$/m
  or die "inventory changed\n";
 read_file("$to/PROTOCOL_VERSION") eq read_file("$app/PROTOCOL_VERSION") &&
 read_file("$to/packaging/live-reload.pl")=~/^# Mercury live reload protocol 1$/m or die "restart required\n";
 capture('perl','-c',"$to/bin/mercury-panel");
 my $gate="$work/switch";
 mkdir $gate or die "switch in progress\n";
 my($next,$nextdir)=start($to,$gate);
 my ($team,$shutdown,$launchlock,$metadata,$changed,$claimed);
 alarm 60;
 my $ok=eval {
  until_ready("$nextdir/ready",$next,10);
  mkdir "$gate/request" or die "request failed\n";
  until_ready("$gate/paused",$pid,32);
  $team=lock_path("$collab/state/team.lock",LOCK_SH);
  $shutdown=lock_path("$live/shutdown.lock",LOCK_EX);
  $launchlock=lock_path("$live/launch.lock",LOCK_EX);
  mkdir "$live/mercury-live.instance.lock" or die "coordinator busy\n";$claimed=1;
  verify_session($panel) eq $panes && target($commit,$release) eq $to &&
    read_file("$nextdir/roster") eq read_file("$live/roster.snapshot") or die "binding or roster changed\n";
  if(-e "$live/shutdown.json" || -l "$live/shutdown.json"){
   system("$app/bin/mercury-shutdown",'active',$collab,$project,$launch)==256 or die "shutdown in progress\n";
  }
  $metadata=read_file("$live/instance.md");
  my $start=capture('ps','-o','lstart=','-p',$next);$start=~s/^\s+//;length $start or die "missing process\n";
  $changed=1;capture('tmux','set-environment','-t',$sid,'MERCURY_APP',$to);
  publish('instance.md',"pid: $next\ncollab: $collab\nsession: $session\nlaunch_id: $launch\nstart: $start\napp: $to/bin\n");
  publish('mercury-live.pid',"$next\n");
  mkdir "$gate/verify" or die "verify failed\n";
  until_ready("$nextdir/verified",$next,5);
  alive($next) && alive($pid) && -d "$gate/paused" or die "worker exited\n";
  mkdir "$gate/go" or die "startup failed\n";
  until_ready("$nextdir/running",$next,8);
  # A launch is still provisional during this grace period. The new
  # workers exist but cannot dispatch, and the original ones are parked.
  my $end=now()+2;
  while(now()<$end){
   alive($next) && alive($pid) or die "coordinator startup failed\n";
   sleep .05;
  }
  my @workers=split /\n/,read_file("$nextdir/workers");
  @workers && !grep {!/\A[1-9][0-9]*\z/} @workers or die "invalid worker set\n";
  my %seen;
  for(split /\n/,capture('ps','-o','pid=,ppid=,stat=','-p',join(',',@workers))){
   $seen{$1}=1 if /^\s*(\d+)\s+\Q$next\E\s+[RSI]/;
  }
  @workers==keys(%seen) && !grep {!$seen{$_}} @workers or die "worker startup failed\n";
  verify_session($panel,$next,$to) eq $panes or die "session changed during startup\n";
  target($commit,$release) eq $to && alive($next) && alive($pid) or die "coordinator lost\n";
  alarm 0;
  mkdir "$gate/commit" or die "commit failed\n";
  1;
 };
 my $error=$@;alarm 0;
 if(!$ok){
  if(alive($next)){
   kill 'TERM',$next;
   my $limit=now()+.5;
   while(alive($next) && now()<$limit){sleep .02}
   if(alive($next)){kill 'KILL',$next;waitpid($next,0)}
  }
  if($changed){
   eval {capture('tmux','set-environment','-t',$sid,'MERCURY_APP',$app)};warn $@ if $@;
   eval {publish('instance.md',$metadata);publish('mercury-live.pid',"$pid\n")};warn $@ if $@;
  }
  rmdir "$live/mercury-live.instance.lock" if $claimed;
  mkdir "$gate/abort";
  die $error;
 }
 rmdir "$live/mercury-live.instance.lock";
 $switched=1;my $previous=$pid;
 ($pid,$work,$app)=($next,$nextdir,$to);
 my $until=now()+4;
 while(alive($previous) && now()<$until){sleep .05}

 print $conn "ok\n";
}
$SIG{PIPE}='IGNORE';
for(qw(INT TERM HUP)){ $SIG{$_}=sub{kill 'TERM',$pid if alive($pid);exit 0} }
while(alive($pid)){
 next unless $select->can_read(.5);
 my $conn=$server->accept or next;
 eval {switch_version($conn)};
 alarm 0;warn "Mercury reload deferred: $@" if $@;
 close $conn;
}
# Never silently drop a live pane after an unexpected post-commit exit.
if($switched && -f "$live/mercury-live.pid" && read_file("$live/mercury-live.pid") eq "$pid\n"){
 warn "Mercury coordinator stopped after reload. Automatic handoffs are paused. Save agent work and reopen this project.\n";
 while(-e "$live/mercury-live.pid" && read_file("$live/mercury-live.pid") eq "$pid\n"){sleep 2}
}
