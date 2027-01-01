#!/usr/bin/env perl
# 2026-09-22 — protocol_version: 1
# Read-only dashboard snapshot. No pane scraping, inference calls or workflow writes.
use strict;
use warnings;
use utf8;
use JSON::PP ();
use Encode qw(decode);
use FindBin qw($RealBin);
use Cwd qw(realpath);
use File::Basename qw(dirname);
use Fcntl qw(:DEFAULT :mode O_NOFOLLOW O_NONBLOCK);
use IO::Select;
use POSIX qw(setsid WNOHANG);
use Time::HiRes qw(time sleep);
use Time::Local qw(timegm);
require "$RealBin/project-notice.pl";
require "$RealBin/project-format.pl";
my $watch=@ARGV && $ARGV[-1] eq '--watch' ? pop(@ARGV) : '';
@ARGV==2 || @ARGV==7 or die "usage: panel-state.pl COLLAB ID [SESSION CLAUDE_PANE CODEX_PANE LIVE_DIR LAUNCH_ID] [--watch]\n";
my ($collab,$id,$session,$claude_pane,$codex_pane,$live,$launch)=@ARGV;
$collab =~ m{^/} && $id =~ /^[a-z0-9][a-z0-9-]{0,39}$/ or die "invalid panel binding\n";
$live ||= "$collab/state/live";
my $app=dirname($RealBin); my $json=JSON::PP->new->utf8->canonical;
# 2026-12-09 — protocol_version: 1: agent-kind registry (agentchange S1).
my $KINDS=eval { require "$RealBin/agent-kinds.pl"; (MercuryAgentKinds::load_live("$app/bin/mercury-live"))[0] };
# agentchange S2d-2b: who sits where comes from the team roster (packaging/roster-ids.pl `seats`), in the
# historical display order (right seat first). An unreadable roster shows bare seats, never an assumed pair.
my @SEAT_INFO;
sub display_name {
 my($p,$kind,$seat)=@_;
 return uc($seat).' SEAT' unless $kind;
 my $base=ucfirst($kind);
 my $def=$KINDS && $KINDS->{$kind} ? $KINDS->{$kind}{participant} : '';
 return $p eq $def ? $base : "$base ($p)";
}
# Read once per snapshot (snapshot() clears it), so a running --watch observer follows every roster change.
sub seat_info {
 return @SEAT_INFO if @SEAT_INFO;
 my $out=command(.8,'perl',"$app/packaging/roster-ids.pl",$collab,'seats');
 my %row;for(split /\n/,$out//''){my($seat,$p,$k)=split ' ';$row{$seat}=[$p,$k] if defined($k) && $seat =~ /\A(?:left|right)\z/}
 for my $seat (qw(right left)) {
  my($p,$k)=$row{left} && $row{right} ? @{$row{$seat}} : ('','');
  # agentchange S3c-2: a seat whose kind has no transcript reader shows its input indicator as unsupported.
  push @SEAT_INFO,{seat=>$seat,participant=>$p,kind=>$k,name=>display_name($p,$k,$seat),
                   indicator=>(($k//'') ne '' && defined(&MercuryAgentKinds::input_observed) && !MercuryAgentKinds::input_observed($k)) ? 'unsupported' : ''};
 }
 return @SEAT_INFO;
}
sub seat_ids {return grep {$_ ne ''} map {$_->{participant}} seat_info()}
sub seat_key {my($i)=@_;return $i->{participant} ne '' ? $i->{participant} : $i->{seat}}
my %children;
END { kill 'TERM',-$_ for keys %children; }
$SIG{TERM}=$SIG{INT}=sub {exit 0};
$|=1;
sub text { my $s=defined($_[0])?$_[0]:''; $s=decode('UTF-8',$s) unless utf8::is_utf8($s); $s =~ s/[\x00-\x1f\x7f-\x9f]/ /g; return $s; }
sub signal_value { return {label=>$_[0],tone=>$_[1],detail=>$_[2]//''} }
sub last_input {
 return undef unless ($launch//'') ne '' && ($session//'') ne '' && $live eq "$collab/state/live";
 my $v=eval{$json->decode(readfile("$live/last-input.json",4096)//'')};
 return undef unless ref($v) eq 'HASH' && ($v->{protocol_version}//'') eq '1'
  && ($v->{collab}//'') eq $collab && ($v->{session}//'') eq $session && ($v->{launch_id}//'') eq $launch
  && scalar(grep {$_ eq ($v->{agent}//'')} seat_ids()) && ($v->{kind}//'') =~ /\A(?:Prompt|Handoff)\z/
  && ($v->{at}//'') =~ /\A\d+(?:\.\d+)?\z/ && $v->{at}<=time()+5;
 return {agent=>$v->{agent},kind=>$v->{kind}};
}
# Reads reject links (including state parents), devices, pipes and excessive files.
sub readfile {
 my ($path,$limit)=@_;$limit//=65536;
 return undef unless index($path,"$collab/")==0;
 my $parent=$path;
 while (length($parent)>=length($collab)) {return undef if -l $parent;last if $parent eq $collab;$parent=dirname($parent)}
 return undef unless -f $path;
 sysopen(my $f,$path,O_RDONLY|O_NOFOLLOW|O_NONBLOCK) or return undef;
 my @st=stat($f);return undef unless @st && S_ISREG($st[2]) && $st[7]<=$limit;
 my $data='';while(length($data)<=$limit){my $n=sysread($f,my $b,8192);return undef unless defined $n;last unless $n;$data.=$b}
 close $f;return length($data)<=$limit?$data:undef;
}
sub fields {
 my ($data)=@_;my %v;
 for(split /\n/,$data//'') { $v{$1}=text($2) if /^([a-z_]+):[ \t]*(.*?)\r?$/ && !exists $v{$1} }
 return \%v;
}
# Each external probe owns a private process group, a wall-time and output budget.
# Timeout kills only that probe and its children; never a coordinator/agent process.
sub command {
 my ($seconds,@args)=@_;pipe(my $r,my $w) or return undef;
 my $pid=fork();return undef unless defined $pid;
 if (!$pid) {
  setsid();close $r;open STDIN,'<','/dev/null';open STDERR,'>','/dev/null';open STDOUT,'>&',$w;close $w;
  delete @ENV{qw(GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES)};
  $ENV{GIT_OPTIONAL_LOCKS}=0;$ENV{GIT_TERMINAL_PROMPT}=0;
  exec {$args[0]} @args or POSIX::_exit(127);
 }
 close $w;$children{$pid}=1;my $sel=IO::Select->new($r);my $end=time()+$seconds;my $data='';my $eof=0;my $rc;
 while(time()<$end) {
  if (!$eof && $sel->can_read(.03)) {my $n=sysread($r,my $b,8192);last unless defined $n;if(!$n){$eof=1}else{$data.=$b;last if length($data)>2097152}}
  if (waitpid($pid,WNOHANG)==$pid) {$rc=$?;last if $eof}
  last if defined($rc) && $eof;
  sleep .01 if $eof;
 }
 if (!defined($rc) || !$eof || length($data)>2097152) {kill 'TERM',-$pid;sleep .02;kill 'KILL',-$pid;waitpid($pid,0) unless defined $rc;$data=undef}
 delete $children{$pid};close $r;return defined($data) && defined($rc) && $rc==0?$data:undef;
}
# 2026-09-23 — protocol_version: 1: read-only, bounded release status for this physical app.
sub app_file {
 my($path)=@_;return undef if -l $path || !-f $path;
 sysopen(my $f,$path,O_RDONLY|O_NOFOLLOW|O_NONBLOCK) or return undef;
 my @st=stat($f);return undef unless @st && S_ISREG($st[2]) && $st[7]<=16384;
 my $raw='';while(length($raw)<=16384){my $n=sysread($f,my $b,4096);return undef unless defined $n;last unless $n;$raw.=$b}
 close $f;return length($raw)<=16384?$raw:undef;
}
sub release_valid {return length($_[0]//'')<=64 && ($_[0]//'') =~ /\Av[0-9]+(?:\.[0-9]+){1,3}\z/}
sub release_compare {
 my($x,$y)=@_;my @x=split /\./,substr($x,1);my @y=split /\./,substr($y,1);
 # Mercury reset its date-based releases to v2.0, then v2.1 ... v2.9, v3.0.
 my $xd=@x>=3 && $x[0] =~ /^20\d\d$/;my $yd=@y>=3 && $y[0] =~ /^20\d\d$/;
 return $xd?-1:1 if $xd != $yd;
 for my $i (0..(@x>@y?$#x:$#y)) {
  my($a,$b)=($x[$i]//'0',$y[$i]//'0');s/^0+(?=\d)// for($a,$b);
  my $c=length($a)<=>length($b) || $a cmp $b;return $c if $c;
 }return 0;
}
# A main-only publication may have no tag. Read the advertised release
# from that exact object. This is display metadata, never install authority.
sub channel_release {
 my($channel,$head)=@_;
 my $raw;
 if($channel =~ m{\A(?:file://)?(/.*)\z}){
  $raw=command(2,'git','-C',$1,'cat-file','blob',"$head:PROVENANCE.txt");
 }elsif($channel =~ m{\A(?:https://github\.com/|git\@github\.com:|ssh://git\@github\.com/)([\w.-]+)/([\w.-]+?)(?:\.git)?/?\z}i){
  $raw=command(3,'curl','-q','-fsS','--max-time','2','--max-filesize','65536',
    "https://raw.githubusercontent.com/$1/$2/$head/PROVENANCE.txt");
 }
 return undef unless defined $raw && length($raw)<=65536 && $raw =~ /^protocol_version: 1$/m
  && $raw =~ /^inventory_hash: [0-9a-f]{64}$/m;
 my @v=$raw =~ /^version: (.*)$/mg;
 return @v==1 && release_valid($v[0])?$v[0]:undef;
}
my($update_key,$update_at,$update_cache)=('',0,undef);
sub mercury_update {
 my $u={label=>'unknown',tone=>'muted',current=>'unknown',latest=>'',checked_at=>int(time()),detail=>'Release status unavailable'};
 my $raw=app_file("$app/.mercury-install-root");return $u unless defined $raw;
 my %m;for(split /\n/,$raw){if(/^(protocol_version|release|version|channel_commit|current_link|source): (.*)$/){return $u if exists $m{$1};$m{$1}=$2}}
 return $u unless ($m{protocol_version}//'') eq '1';
 my $current=$m{release}//'';if(!$current){$current=$m{version}//'';$current =~ s/-[0-9a-f]{7,40}$//}
 return $u unless release_valid($current);$u->{current}=$current;
 my $link=$m{current_link}//'';
 $link=dirname(dirname($app)).'/current' if !$link && dirname($app) =~ m{/versions$};
 return $u unless $link =~ m{\A/} && $link !~ /[\x00-\x1f\x7f]/;
 my $conf=dirname($link).'/update.conf';my $config=app_file($conf);
 return $u if !defined($config) && (-e $conf || -l $conf);
 my %c;for(split /\n/,$config//''){if(/^(channel|ref|role|source)=(.*)$/){return $u if exists $c{$1};$c{$1}=$2}}
 my $active=realpath($link)//'';
 my $pending=dirname($link).'/pending';
 my $staged=-e $pending || -l $pending;
 my $key=join("\0",$raw,$config//'',$active,$staged);
 return {%$update_cache} if $watch && $key eq $update_key && time()>=$update_at && time()-$update_at<300 && $update_cache;
 ($update_key,$update_at)=($key,time());$update_cache=$u;
 my $channel=$c{channel}//'';my $ref=$c{ref}||'main';
 return $u if ($c{role}//'') !~ /^(?:|source|consumer)$/;
 # Source-role installs have no consumer channel. Their installed marker can identify the
 # distribution checkout used to install them; read that checkout's origin, never the project repo.
 if(!$channel && (!defined($config) || ($c{role}//'') eq 'source')) {
  my $source=$m{source}//'';
  if($source =~ m{\A/} && $source !~ /[\x00-\x1f\x7f]/ && -d $source){$channel=command(1,'git','-C',$source,'config','--get','remote.origin.url')//'';$channel =~ s/\s+$//}
 }
 return $u unless $channel =~ m{\A(?:/|(?:https?|ssh|git|file)://|[A-Za-z0-9_.-]+@[A-Za-z0-9.-]+:)} && $channel !~ /[\x00-\x1f\x7f]/ && $channel !~ m{://[^/]*@};
 return $u unless $ref =~ m{\A(?:refs/(?:heads|tags)/)?[A-Za-z0-9][A-Za-z0-9._/-]{0,199}\z} && $ref !~ /\.\.|\/\//;
 my @heads=$ref =~ m{^refs/} ? ($ref) : ("refs/heads/$ref","refs/tags/$ref");
 local @ENV{qw(GIT_ASKPASS SSH_ASKPASS GCM_INTERACTIVE)}=('/bin/false','/bin/false','Never');
 my @patterns=(@heads,(map {"$_^{}"} grep {m{^refs/tags/}} @heads),'refs/tags/v[0-9]*');
 my $out=command(3,'git','-C','/','-c','protocol.ext.allow=never','-c','credential.interactive=false','ls-remote','--exit-code','--',$channel,@patterns);
 return $u unless defined $out;
 my %refs;for(split /\n/,$out){if(/^([0-9a-f]{40}(?:[0-9a-f]{24})?)\t(refs\/\S+)$/){return $u if exists $refs{$2} && $refs{$2} ne $1;$refs{$2}=$1}}
 my($head,$head_ref);for(@heads){$head=$refs{"$_^{}"}//$refs{$_};if(defined $head){$head_ref=$_;last}}return $u unless defined $head;
 my @releases;
 for my $name(keys %refs){next unless $name =~ m{\Arefs/tags/(v[0-9.]+)\z};my $v=$1;next unless release_valid($v);push @releases,$v if ($refs{"$name^{}"}//$refs{$name}) eq $head}
 @releases=($1) if $head_ref =~ m{\Arefs/tags/(v[0-9.]+)\z} && release_valid($1);
 if(!@releases) {
  my $v=($m{channel_commit}//'') eq $head ? $current : channel_release($channel,$head);
  push @releases,$v if defined $v;
 }
 return $u unless @releases==1;
 my $latest=$releases[0];my $newer=release_compare($latest,$current)>0;
 $u->{commit}=$head;
 $u->{actionable}=JSON::PP::true if $newer && $active eq $app && !$staged &&
   ($c{channel}//'') ne '' && ($c{role}//'') ne 'source';
 if($newer && $active ne '' && $active ne $app && dirname($active) eq dirname($app)){
  my $other=app_file("$active/.mercury-install-root")//'';
  $u->{installed}=$latest if $other =~ /^channel_commit: \Q$head\E$/m && $other =~ /^release: \Q$latest\E$/m;
 }
 @{$u}{qw(label tone latest detail)}=($newer?'update now':'ok',$newer?'amber':'green',$latest,$newer?'A newer Mercury release is available':'Running Mercury is current or newer than this channel');
 return $u;
}
sub epoch {
 my ($s)=@_;return 0 unless ($s//'') =~ /^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(?:\.\d+)?(Z|[+-]\d\d:?\d\d)/;
 my ($y,$mo,$d,$h,$m,$sec,$z)=($1,$2,$3,$4,$5,$6,$7);my $t=eval{timegm($sec,$m,$h,$d,$mo-1,$y)};return 0 if $@;
 if ($z =~ /^([+-])(\d\d):?(\d\d)$/) {$t-=($1 eq '+'?1:-1)*($2*3600+$3*60)}return $t;
}
sub age {my $n=int(time()-($_[0]||time()));$n=0 if $n<0;return $n<60?"${n}s":$n<3600?int($n/60).'m':int($n/3600).'h'}
my @crc;
for my $i (0..255) {my $r=$i<<24;for(1..8){$r=(($r<<1)^(($r&0x80000000)?0x04c11db7:0))&0xffffffff}push @crc,$r}
sub checksum {
 my ($s)=@_;my $r=0;my @b=unpack('C*',$s);my $len=length($s);my $n=$len;
 while($n){push @b,$n&255;$n>>=8}for(@b){$r=(($r<<8)^$crc[(($r>>24)^$_)&255])&0xffffffff}
 return ((~$r)&0xffffffff).":$len";
}
sub fingerprint {
 my ($h,$raw)=@_;my $s=join('|',map {$h->{$_}//''} qw(task_id from to status updated));$s.='|'.checksum($raw//'');
 $s.='|'.join('|',map {$h->{$_}//''} qw(plan_id phase_id phase_generation phase_round phase_role expected_actor)) if $h->{plan_id};return $s;
}
my %gitcache;my ($repo_last,$git_at)=('',0);
sub git_state {
 my ($repo)=@_;
 return {label=>'UNAVAILABLE',tone=>'muted',branch=>'',changed=>0} unless $repo;
 if ($watch && $repo eq $repo_last && time()-$git_at<10){return {%gitcache}}
 $repo_last=$repo;$git_at=time();
 my $out=command(1.2,'git','--no-optional-locks','-c','core.fsmonitor=false','-c','core.untrackedCache=false','-C',$repo,'status','--porcelain=v1','-z','--branch');
 my $g={label=>'UNAVAILABLE',tone=>'muted',branch=>'',changed=>0,observed_at=>int(time())};
 if (defined $out) {
  my @rows=split /\0/,$out;my $head=shift(@rows)//'';$head =~ s/^## //;$head =~ s/\.\.\..*$//;
  $head =~ s/^(?:No commits yet on|Initial commit on) //;
  my ($count,$conflicts)=(0,0);
  while(@rows) {my $row=shift @rows;next unless length($row)>=3;$count++;my $xy=substr($row,0,2);$conflicts++ if $xy =~ /U/ || $xy eq 'AA' || $xy eq 'DD';shift @rows if $xy =~ /[RC]/}
  $g={label=>$conflicts?'CONFLICT':$count?"$count CHANGED":'CLEAN',tone=>$conflicts?'red':$count?'amber':'green',branch=>text($head),changed=>$count,conflicts=>$conflicts,observed_at=>int(time())};
 } elsif (-d $repo) {
  # A missing .git anywhere above the selected path is a valid non-Git project.
  my $p=realpath($repo);my $found=0;
  while($p){if(-e "$p/.git"){$found=1;last}last if $p eq '/';$p=dirname($p)}
  $g->{label}='NO GIT' unless $found;
 }
 %gitcache=%$g;return $g;
}
sub runtime {
 my %r=(coordinator=>signal_value('NOT OBSERVED','muted'),agents=>{map {seat_key($_)=>signal_value('NOT OBSERVED','muted')} seat_info()});
 return \%r unless defined($session) && $session ne '' && ($launch//'') ne '' && $claude_pane =~ /^%\d+$/ && $codex_pane =~ /^%\d+$/ && $live eq "$collab/state/live";
 my $binding=command(.7,'tmux','show-environment','-t',"=$session");
 my %e;for(split /\n/,$binding//''){$e{$1}=$2 if /^(MERCURY_[A-Z_]+)=(.*)$/}
 if (($e{MERCURY_COLLAB}//'') ne $collab || ($e{MERCURY_PROJECT_ID}//'') ne $id || ($e{MERCURY_LAUNCH_ID}//'') ne $launch) {
  $r{coordinator}=signal_value('BINDING UNAVAILABLE','amber');return \%r;
 }
 my $ps=command(.7,'ps','-axo','pid=,ppid=,stat=,comm=');my (%p,%kids);
 if(!defined($ps)){$r{coordinator}=signal_value('RUNTIME UNKNOWN','amber');return \%r;}
 for(split /\n/,$ps//''){if(/^\s*(\d+)\s+(\d+)\s+(\S+)\s+(.*)$/){$p{$1}=[$2,$3,$4];push @{$kids{$2}},$1}}
 # The two pane arguments are the left and right panes (historically named for the default pair).
 for my $si (seat_info()) {
  my $agent=seat_key($si);my $pane=$si->{seat} eq 'left'?$claude_pane:$codex_pane;my $v=command(.5,'tmux','display-message','-p','-t',$pane,'#{session_name}|#{pane_pid}|#{pane_dead}');
  if(!defined($v)){ $r{agents}{$agent}=signal_value('UNAVAILABLE','red');next }
  chomp $v;my ($s,$pid,$dead)=split /\|/,$v;
  if(($s//'') ne $session){$r{agents}{$agent}=signal_value('BINDING UNKNOWN','amber');next}
  if($dead || !exists($p{$pid//''})){$r{agents}{$agent}=signal_value('EXITED','red');next}
  my @walk=($pid);my ($found,$unknown)=(0,0);my %seen;
  for my $child (@walk) {
   next if $seen{$child}++;push @walk,@{$kids{$child}//[]};next if $p{$child}[1] =~ /Z/;
   if(-d '/proc') {
    if(open my $f,'<',"/proc/$child/environ") {my $buf='';read($f,$buf,131072);close $f;my %env=map {split /=/,$_,2} grep {/=/} split /\0/,$buf;
     $found=1 if ($env{MERCURY_AGENT}//'') eq $agent && ($env{MERCURY_COLLAB}//'') eq $collab && ($env{MERCURY_LAUNCH_ID}//'') eq $launch;
    } else {$unknown=1}
   } else {
    # On systems without /proc, exact executable names in this pane tree are the available proof.
    # The program comes from the agent-kind registry; an unreadable registry proves nothing.
    $found=1 if $KINDS && MercuryAgentKinds::kind_process_matches($KINDS,$si->{kind},$p{$child}[2]);
    $unknown=1;
   }
  }
  $r{agents}{$agent}=signal_value($found?'RUNNING':$unknown?'UNKNOWN':'EXITED',$found?'green':$unknown?'muted':'red');
 }
 my $inst=fields(readfile("$live/instance.md"));my $pid=readfile("$live/mercury-live.pid")//'';$pid =~ s/\s+//g;
 $r{coordinator}=signal_value('UNAVAILABLE','red');
 if ($pid =~ /^\d+$/ && exists($p{$pid}) && $p{$pid}[1] !~ /Z/ && ($inst->{pid}//'') eq $pid && ($inst->{collab}//'') eq $collab && ($inst->{session}//'') eq $session && ($inst->{launch_id}//'') eq $launch && $inst->{start}) {
  my $start=command(.5,'ps','-o','lstart=','-p',$pid);$start =~ s/^\s+|\s+$//g if defined $start;
  my $cmd=command(.5,'ps','-o','args=','-p',$pid);
  $r{coordinator}=signal_value('RUNNING','green','Process identity verified') if defined($start) && $start eq $inst->{start} && ($cmd//'') =~ m{(?:^|/)mercury-live\s+run(?:\s|$)};
 }
 return \%r;
}
sub project_notice {
 my ($s)=@_;my $notice=MercuryProjectNotice::describe($collab,$launch);
 if(length $notice){$s->{attention}=signal_value('PROJECT IDENTITY/FORMAT REFUSAL','amber',$notice);$s->{delivery}=signal_value('LAST AUTOMATIC REFUSAL','amber',$notice)}
 return $s;
}
sub project_unavailable {
 my ($why)=@_;$why=text(substr($why,0,500));
 # Discard all partially gathered data; never carry ready seats/history across
 # a late format refusal. These bare seat labels require no subprocess or file.
 return {protocol_version=>1,project_id=>$id,name=>'Project record unavailable',repo=>'',
  seats=>[map {{seat=>$_,participant=>'',kind=>'',name=>uc($_).' SEAT',indicator=>''}} qw(right left)],
  roles=>{map {$_=>'UNASSIGNED'} qw(right left)},team_detail=>'Project identity or format unavailable',
  task=>'Unavailable',stage=>'UNAVAILABLE',next=>'Operator',
  checks=>signal_value('UNAVAILABLE','muted'),review=>signal_value('UNAVAILABLE','muted'),
  delivery=>signal_value('UNAVAILABLE','amber'),attention=>signal_value('PROJECT IDENTITY/FORMAT REFUSAL','red',$why),
  coordinator=>signal_value('NOT OBSERVED','muted'),agents=>{map {$_=>signal_value('NOT OBSERVED','muted')} qw(right left)},
  git=>{label=>'UNAVAILABLE',tone=>'muted',branch=>'',changed=>0},observed_at=>int(time())};
}
sub present {
 my ($s)=@_;
 eval {MercuryProjectFormat::assert_project({collab=>$collab,project_id=>$id});1}
  or return project_unavailable($@);
 return project_notice($s);
}
sub snapshot {
 @SEAT_INFO=();   # one coherent roster read per snapshot (a running --watch follows roster changes)
 eval {MercuryProjectFormat::assert_project({collab=>$collab,project_id=>$id});1}
  or return project_unavailable($@);
 my $s={protocol_version=>1,project_id=>$id,name=>'Project record unavailable',repo=>'',roles=>{map {seat_key($_)=>'UNASSIGNED'} seat_info()},team_detail=>'Roles not recorded',task=>'No handoff recorded',stage=>'NO HANDOFF',next=>'Unassigned',checks=>signal_value('NOT RECORDED','muted','No structured check results recorded'),review=>signal_value('NOT RECORDED','muted'),delivery=>signal_value('NOT RECORDED','muted'),attention=>signal_value('NO ACTION REQUESTED','muted',''),observed_at=>int(time())};
 $s->{seats}=[map {{%$_}} seat_info()];   # every snapshot path, including early returns, names the seats
 $s->{mercury_update}=mercury_update();
 my $identity=command(1,'bash','-c',q{. "$1"; mercury_project_validate "$2" "$3" >/dev/null || exit 1
mercury_project_field "$2/project.md" project_name
mercury_project_field "$2/project.md" repo_dir
mercury_record_raw_field "$2/project.md" state},'mercury-panel',"$app/bin/mercury-resolve.sh",$collab,$id);
 if (defined $identity) {my @v=split /\n/,$identity,-1;if(@v==4){$s->{name}=text($v[0]);$s->{repo}=text($v[1]);$s->{record_state}=$v[2]}}
 if ($s->{name} eq 'Project record unavailable') {
  $s->{coordinator}=signal_value('NOT OBSERVED','muted');$s->{agents}={map {seat_key($_)=>signal_value('NOT OBSERVED','muted')} seat_info()};
  $s->{git}={label=>'UNAVAILABLE',tone=>'muted',branch=>'',changed=>0};
  $s->{attention}=signal_value('PROJECT RECORD UNAVAILABLE','red','Identity could not be validated');return present($s);
 }
 my $raw=readfile("$collab/HANDOFF.md");my $h=fields($raw);my $status=$h->{status}//'';
 my %stages=(ready=>'READY FOR PICKUP','in-progress'=>'WORK IN PROGRESS','needs-validation'=>'INDEPENDENT REVIEW','needs-revision'=>'REVISION REQUESTED',blocked=>'BLOCKED',done=>'DONE (RECORDED)');
 my %names=((map {seat_key($_)=>$_->{name}} seat_info()),operator=>'Operator');
 if((defined($raw) && !$stages{$status}) || (!defined($raw) && (-e "$collab/HANDOFF.md" || -l "$collab/HANDOFF.md"))) {$s->{attention}=signal_value('HANDOFF UNAVAILABLE','amber','Recorded workflow state could not be read')}
 if ($status && $stages{$status}) {
  $s->{task}=$h->{task}||$h->{task_id}||'Untitled task';$s->{stage}=$stages{$status};$s->{next}=$names{$h->{to}//''}//'Unassigned';
  $s->{checks}=signal_value('REPORTED','amber',$h->{verification}) if $h->{verification} && $h->{verification} ne 'pending';
  $s->{review}=signal_value('PENDING','amber','Independent review requested') if $status eq 'needs-validation';
  $s->{review}=signal_value('REVISION REQUESTED','amber','Changes requested by recorded handoff') if $status eq 'needs-revision';
  if($status eq 'blocked'){$s->{attention}=signal_value('BLOCKED','amber',$h->{blocked_reason}||$h->{next}||'Read the current handoff')}
  elsif($status eq 'needs-validation'){$s->{attention}=signal_value('REVIEW PENDING','amber',"$s->{next} owns the next action")}
  elsif(($h->{to}//'') eq 'operator'){$s->{attention}=signal_value($status eq 'done'?'WORK REPORTED DONE':'YOUR INPUT REQUESTED','amber',$h->{next}||'Read the recorded handoff')}
  if($status =~ /^(?:ready|needs-validation|needs-revision)$/ && exists $names{$h->{to}//''} && $h->{to} ne 'operator') {
   $s->{delivery}=signal_value('AWAITING PICKUP','amber',"To $s->{next}");
   my $ledger=readfile("$live/baton-ledger");
   if(defined $ledger){chomp $ledger;my @l=split /\t/,$ledger,-1;
    if(@l==6 && $l[0] eq fingerprint($h,$raw) && $l[1] eq $h->{to}) {
     $s->{delivery}=signal_value('PICKUP RECORDED','cyan',"$s->{next} acknowledged this handoff") if $l[5] eq 'pickup';
     $s->{delivery}=signal_value('SENT; AWAITING PICKUP','amber',"To $s->{next}".($l[3]=~/^\d+$/?' - sent '.age($l[3]).' ago':'')) if $l[5] eq 'sent';
    }
   }
  }
 }
 my $ct=fields(readfile("$collab/state/current-task.md"));
 if($ct->{summary} && epoch($ct->{updated})>epoch($h->{updated}) && (($ct->{handoff_task_id}//'') eq ($h->{task_id}//'') || !$h->{task_id})) {
  $s->{task}=$ct->{summary};$s->{stage}='NEW REQUEST';$s->{next}='Unassigned';$s->{checks}=signal_value('NOT RECORDED','muted');$s->{review}=signal_value('NOT RECORDED','muted');$s->{delivery}=signal_value('NOT ASSIGNED','muted');$s->{attention}=signal_value('NEW REQUEST','cyan','Previous handoff is separate; assignment not yet recorded');
 }
 my $state_safe=!-l "$collab/state";
 my $tv=$state_safe?command(.8,'perl',"$app/packaging/team.pl",$collab,$id,'status'):undef;
 my $team=defined($tv)?eval{$json->decode($tv)}:undef;
 if(ref($team) eq 'HASH' && ($team->{project_id}//'') eq $id) {
  $s->{work_mode}=$team->{work_mode}//'dual';$s->{active_agent}=$team->{active_agent}//'unassigned';
  if(($team->{phase}//'') eq 'formed') {for(map {seat_key($_)} seat_info()){$s->{roles}{$_}=($team->{lead}//'') eq $_?'LEAD':'REVIEWER'}$s->{team_detail}='Roles from Mercury team state'}
  elsif(($team->{phase}//'') =~ /^(submissions|scoring|awaiting-operator)$/) {
   my $phase=$team->{phase};$s->{stage}=$phase eq 'submissions'?'BLIND SUBMISSIONS':$phase eq 'scoring'?'INDEPENDENT SCORING':'COMPETITION DECISION';
   my $n=@{$phase eq 'submissions'?$team->{submitted}:$team->{scored}};
   $s->{team_detail}="$n/2 ".($phase eq 'submissions'?'submissions':'scores').' recorded';$s->{next}=$phase eq 'awaiting-operator'?'Operator':'Both agents';
   $s->{attention}=signal_value($phase eq 'awaiting-operator'?'YOUR DECISION NEEDED':'COMPETITION IN PROGRESS',$phase eq 'awaiting-operator'?'amber':'cyan',$s->{team_detail});
   $s->{checks}=signal_value('NOT RECORDED','muted');$s->{review}=signal_value('COMPETITION','cyan');$s->{delivery}=signal_value('INDEPENDENT PASSES','cyan');
  }
 } else {$s->{team_detail}='Team state unavailable';$s->{roles}={map {seat_key($_)=>'UNKNOWN'} seat_info()};$s->{attention}=signal_value('TEAM STATE UNAVAILABLE','amber','Inspect mercury team status')}
 # 2026-09-23 — protocol_version: 1: assignment is distinct from saved lead/reviewer roles.
 if(($s->{work_mode}//'') eq 'single') {
  my $active=$s->{active_agent};my $name=$names{$active}//$active;
  for(map {seat_key($_)} seat_info()){$s->{roles}{$_}=$_ eq $active?'SOLO':'STAND BY'}
  $s->{team_detail}="Single agent: $name; saved roles retained";$s->{next}=$name;
  $s->{stage}='SINGLE AGENT' if $s->{stage} =~ /REVIEW|PICKUP/;
  $s->{review}=signal_value('NOT REQUIRED','muted','Single-agent mode; no peer review requested');
  $s->{delivery}=signal_value('PAUSED FOR SOLO','muted','Automatic handoff and review plans are suspended');
  $s->{attention}=signal_value('SINGLE AGENT','cyan',"$name works independently; other agent standing down") if $s->{attention}{label} =~ /REVIEW|PICKUP/;
 }
 my $active=readfile("$collab/state/active-plan");$active =~ s/\s+$// if defined $active;
 # The bounded history reader never supplies current execution state. A missing
 # active pointer can still show the last archived plan as historical evidence.
 eval {
  require "$RealBin/plan-history.pl";
  my $history=MercuryPlanHistory::inspect({collab=>$collab,id=>$id},$active);
  my $detail=MercuryPlanHistory::describe($history);
  $s->{plan_history}=signal_value('HISTORY',$history->{history} =~ /damaged|prepared|unavailable/?'amber':'muted',text($detail)) if length $detail;
 };
 if(defined($active) && $active =~ /^[a-z0-9][a-z0-9-]{0,79}$/ && ($h->{plan_id}//'') eq $active && $s->{stage} ne 'NEW REQUEST') {
  my $plan=readfile("$collab/state/plans/$active.state.tsv")//'';my ($meta)=grep{/^_plan\t/}split /\n/,$plan;my @m=split /\t/,$meta//'';
  if(@m>=4 && $m[3] eq $active && $m[1] =~ /^(paused|aborted|complete|operator-review)$/){$s->{stage}='PLAN '.uc($m[1]);$s->{delivery}=signal_value('PARKED','muted');$s->{next}='Operator';$s->{attention}=signal_value($s->{stage},'muted','Automatic dispatch is parked')}
 }
 # Use the same authorization/progress diagnostics as the coordinator. A ledger
 # receipt alone does not prove that a review is progressing or roles are ready.
 if($launch && defined($tv) && -f "$collab/state/workflow.json") {
  local $ENV{MERCURY_WORKFLOW_TEAM}=$tv;local $ENV{MERCURY_LAUNCH_ID}=$launch;local $ENV{MERCURY_AGENT}='';
  my $wv=command(.8,'perl',"$app/packaging/workflow.pl",$collab,$id,'status');my $w=defined($wv)?eval{$json->decode($wv)}:undef;
  if(ref($w) eq 'HASH') {
   $s->{workflow}=$w;
   if(my $b=$w->{blocker}) {
    my %labels=('assignment-unacknowledged'=>'ASSIGNMENT PENDING','progress-stalled'=>'PROGRESS STALLED',
     'handoff-publication-pending'=>'HANDOFF RECOVERING','handoff-conflict'=>'HANDOFF CONFLICT',
     'task-mismatch'=>'TASK MISMATCH','task-not-authorized'=>'WAITING FOR TASK',
     'task-completion-unrecorded'=>'COMPLETION PENDING','task-blocked'=>'TASK BLOCKED','handoff-invalid'=>'HANDOFF INVALID');
    my $label=$labels{$b->{code}}//'WORKFLOW BLOCKED';my $tone=$b->{code} eq 'task-not-authorized'?'muted':'amber';
    $s->{delivery}=signal_value($label,$tone,$b->{detail});$s->{attention}=signal_value($label,$tone,$b->{detail});
   }elsif(my $d=$w->{delivery}) {
    $s->{delivery}=signal_value(uc($d->{stage}),'cyan',"$d->{kind}: ".($names{$d->{to}}//$d->{to}));
   }
   if(@{$w->{transport_blocks}//[]}) {
    my $detail=join('; ',map {"$_->{agent}: $_->{reason}"} @{$w->{transport_blocks}});
    $s->{delivery}=signal_value('INPUT BLOCKED','amber',$detail);
    $s->{attention}=signal_value('INPUT BLOCKED','amber',$detail) unless $w->{blocker};
   }
  }else{$s->{delivery}=signal_value('WORKFLOW UNAVAILABLE','amber','Inspect mercury workflow status')}
 }
 $s->{last_input}=last_input();
 my $rt=runtime();$s->{$_}=$rt->{$_} for qw(coordinator agents);
 if(my $w=$s->{workflow}) {
  for my $agent (@{$w->{required_agents}//[]}) {
   next if ($w->{ready}{$agent}//'') eq ($w->{assignment_id}//'-');
   my $health=$s->{agents}{$agent} or next;
   $s->{agents}{$agent}=signal_value('INITIALIZING','amber','Waiting for project initialization') if $health->{label} eq 'RUNNING';
  }
  if($w->{blocker} && ($w->{blocker}{code}//'') eq 'assignment-unacknowledged') {
   $s->{stage}='INITIALIZING PROJECT';
   $s->{attention}=signal_value('WAITING FOR PROJECT INITIALIZATION','amber',$w->{blocker}{detail});
  }
 }
 if($s->{coordinator}{tone} eq 'red'){$s->{attention}=signal_value('COORDINATOR UNAVAILABLE','red','Check the Mercury log pane')}
 for(map {seat_key($_)} seat_info()){if($s->{agents}{$_}{tone} eq 'red'){$s->{attention}=signal_value(uc($names{$_}).' '.$s->{agents}{$_}{label},'red','The agent process is not running; inspect its pane')}}
 $s->{git}=git_state($s->{repo});
 if(($s->{git}{conflicts}//0)>0 && $s->{attention}{tone} ne 'red'){$s->{attention}=signal_value('GIT CONFLICT','red','Unresolved paths in the repository')}
 if($s->{name} eq 'Project record unavailable'){$s->{repo}='';$s->{attention}=signal_value('PROJECT RECORD UNAVAILABLE','red','Identity could not be validated')}
 if(($s->{record_state}//'') eq 'provisional'){$s->{repo}||='Awaiting registration';$s->{stage}='REGISTRATION';$s->{attention}=signal_value('Awaiting registration','cyan','The selected agents interpret the registration request')}
 $s->{observed_at}=int(time());return present($s);
}
do {
 my $s=eval{snapshot()};
 if($s){print $json->encode($s)."\n"}else{print $json->encode({error=>'Snapshot unavailable',observed_at=>int(time())})."\n"}
 if($watch){my $i=$ENV{MERCURY_PANEL_STATE_INTERVAL}//3;$i=3 unless $i =~ /\A\d+(?:\.\d+)?\z/ && $i>=0.2 && $i<=10;sleep $i}
} while($watch);
