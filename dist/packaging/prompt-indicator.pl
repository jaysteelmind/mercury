#!/usr/bin/env perl
# Observe submitted inputs, independently of audit capture and peer notifications.
# Only launch-bound metadata is retained; transcript text is never copied to state.
use strict;
use warnings;
use FindBin qw($RealBin);
use JSON::PP ();
use Fcntl qw(:DEFAULT :flock SEEK_SET SEEK_END);
use Time::HiRes qw(time sleep);
use Time::Local qw(timegm);
use Digest::SHA qw(sha256_hex);
require "$RealBin/audit/boundary.pl";

# --support KIND (agentchange S3c-2): `supported` when this indicator reads KIND's native transcripts, else
# `unsupported` (antigravity: no transcript reader in v1). Needs no launch binding.
if(($ARGV[0]//'') eq '--support'){
  require "$RealBin/agent-kinds.pl";
  print MercuryAgentKinds::input_observed($ARGV[1]) ? "supported\n" : "unsupported\n"; exit 0;
}
my $collab=$ENV{MERCURY_COLLAB}//'';
my $launch=$ENV{MERCURY_LAUNCH_ID}//'';
my $session=$ENV{MERCURY_SESSION}//'';
my $live=$ENV{MERCURY_LIVE_DIR}//"$collab/state/live";
exit 0 unless $collab =~ m{\A/} && $launch =~ /\A[A-Za-z0-9_-]{1,128}\z/ && length($session)
  && $live eq "$collab/state/live";
my $json=JSON::PP->new->utf8->canonical;
my $mode=shift(@ARGV)//'--watch';
$mode =~ /\A--(?:once|watch|handoff)\z/ or die "usage: prompt-indicator.pl --watch|--once|--handoff AGENT\n";
# agentchange S2d-2b: transcripts are read per KIND (their formats); each kind's input is reported for the
# roster participant running that kind. Only ACTIVE participants are recorded; an unreadable roster records
# nothing (fail closed).
# Membership is re-read on every observation cycle (refresh_roster); a source admitted for a participant that
# is no longer the one running its kind is dropped, so old handles never stay authoritative.
my (%KIND_PARTICIPANT,%ACTIVE);
# Legacy identity lines carry no participant: such a source belongs to its kind's default participant.
my %DEFAULT_PARTICIPANT;
{ require "$RealBin/agent-kinds.pl"; my ($k)=MercuryAgentKinds::load_live("$RealBin/../bin/mercury-live");
  %DEFAULT_PARTICIPANT=map {$_=>$k->{$_}{participant}} keys %{$k||{}}; }
my $latest;
my %sources;
sub refresh_roster {
  my %m;
  if(open(my $h,'-|','perl',"$RealBin/roster-ids.pl",$collab,'seats')){
    while(my $l=<$h>){my(undef,$p,$k)=split ' ',$l;$m{$k}=$p if defined $k}
    close $h; %m=() if $? || keys(%m)!=2;
  }
  my $changed=join(',',map {"$_=$m{$_}"} sort keys %m) ne join(',',map {"$_=$KIND_PARTICIPANT{$_}"} sort keys %KIND_PARTICIPANT);
  %KIND_PARTICIPANT=%m;%ACTIVE=map {$_=>1} values %m;
  for my $id (keys %sources){delete $sources{$id} unless ($KIND_PARTICIPANT{$sources{$id}{kind}}//'') eq $sources{$id}{agent}}
  # A pending (unpersisted) marker for a participant that is no longer active is never published.
  $latest=undef if $latest && !$ACTIVE{$latest->{agent}};
  return $changed;
}
my $launch_start;
if($launch =~ /\Al-(\d{4})(\d\d)(\d\d)T(\d\d)(\d\d)(\d\d)Z-/){
  $launch_start=eval{timegm($6,$5,$4,$3,$2-1,$1)};
}

sub regular {
  my ($path)=@_;
  # Explicit native roots may be selected by environment, but child links are not followed.
  my $parent=$path;
  while(length($parent)>1){return if -l $parent;$parent=File::Basename::dirname($parent)}
  sysopen(my $f,$path,O_RDONLY|O_NOFOLLOW|O_NONBLOCK) or return;
  my @s=stat $f;return unless -f $f && $s[4]==$<;
  return $f;
}
sub small_json {
  my ($path)=@_;my $f=regular($path) or return;
  return if -s $f>4096;
  local $/;my $r=eval{$json->decode(<$f>//'')};return ref($r) eq 'HASH'?$r:undef;
}
sub stamp {
  my ($s)=@_;return unless defined($s) && !ref($s) &&
    $s =~ /\A(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(\.\d+)?Z\z/;
  my ($y,$m,$d,$h,$mi,$se,$frac)=($1,$2,$3,$4,$5,$6,$7//0);
  my $t=eval{timegm($se,$mi,$h,$d,$m-1,$y)+$frac};
  return if $@ || !defined($t) || $t>time()+5;
  return $t;
}
sub generated {
  my ($text)=@_;
  return $text =~ /\A\s*(?:Mercury (?:wake:|automated handoff:|peer update|peer reconcile:|observer update:|presence:|update:)|You are [a-z][a-z0-9-]{0,39} in the Mercury collaboration\.)/;
}
sub offer {
  my ($agent,$kind,$at,$event)=@_;
  return unless defined($at) && !ref($at) && $at =~ /\A\d+(?:\.\d+)?\z/ && $at<=time()+5
    && $ACTIVE{$agent} && $kind =~ /\A(?:Prompt|Handoff)\z/;
  return if !defined($launch_start) || $at<$launch_start;
  return if $latest && $at<=$latest->{at};
  $latest={protocol_version=>1,collab=>$collab,session=>$session,launch_id=>$launch,
           agent=>$agent,kind=>$kind,at=>0+$at,event=>$event};
}
sub persist {
  return unless $latest && -d $live;
  for my $path ($collab,"$collab/state",$live){return if -l $path}
  # An old coordinator must not replace a newer launch's display state.
  if(my $f=regular("$live/instance.md")){
    my $n=0;while(<$f>){last if ++$n>30;return if /^launch_id: (.*)/ && $1 ne $launch}
  }
  sysopen(my $lock,"$live/last-input.lock",O_RDWR|O_CREAT|O_NOFOLLOW|O_NONBLOCK,0600) or return;
  return unless -f $lock;
  my $locked=eval{local $SIG{ALRM}=sub{die "lock timeout\n"};alarm 1;flock($lock,LOCK_EX) or die "lock\n";alarm 0;1};alarm 0;
  return unless $locked;
  my $old=small_json("$live/last-input.json");
  return if $old && ($old->{launch_id}//'') eq $launch && ($old->{session}//'') eq $session
    && ($old->{collab}//'') eq $collab && defined($old->{at}) && !ref($old->{at})
    && $old->{at}=~/\A\d+(?:\.\d+)?\z/ && $old->{at}>=$latest->{at} && $old->{at}<=time()+5;
  my $tmp="$live/.last-input.$$";
  sysopen(my $f,$tmp,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW,0600) or return;
  if(print($f $json->encode($latest)."\n") && close($f)){rename($tmp,"$live/last-input.json") or unlink $tmp}
  else{close $f;unlink $tmp}
}
sub record {
  my ($source,$line,$offset)=@_;
  my $r=eval{$json->decode($line)};return unless ref($r) eq 'HASH';
  my $at=stamp($r->{timestamp});return unless defined $at;
  my $text;
  if($source->{kind} eq 'codex'){
    my $p=$r->{payload};return unless ($r->{type}//'') eq 'event_msg' && ref($p) eq 'HASH';
    if(($p->{type}//'') eq 'user_message'){$text=$p->{message}}
    elsif(($p->{type}//'') eq 'item_completed'){
      my $item=$p->{item};return unless ref($item) eq 'HASH' && ($item->{type}//'') eq 'UserMessage'
        && ref($item->{content}) eq 'ARRAY';
      my @blocks=@{$item->{content}};
      return if grep {ref($_) ne 'HASH' || ($_->{type}//'') !~ /\A(?:text|image|localImage)\z/} @blocks;
      $text=join("\n",map {($_->{type}//'') eq 'text'?($_->{text}//''):''} @blocks);
    }else{return}
  }else{
    return unless ($r->{type}//'') eq 'user' && !$r->{isMeta} && !$r->{isSidechain}
      && ($r->{sessionId}//'') eq $source->{session};
    return unless ref($r->{origin}) eq 'HASH' && ($r->{origin}{kind}//'') eq 'human'
      && ($r->{promptSource}//'') =~ /\A(?:typed|suggestion_accepted)\z/;
    my $m=$r->{message};return unless ref($m) eq 'HASH';$text=$m->{content};
    if(ref($text) eq 'ARRAY'){
      return if grep {ref($_) ne 'HASH' || ($_->{type}//'') !~ /\A(?:text|image)\z/} @$text;
      $text=join("\n",map {($_->{type}//'') eq 'text'?($_->{text}//''):''} @$text);
    }
  }
  return unless defined($text) && !ref($text) && !generated($text);
  offer($source->{agent},'Prompt',$at,sha256_hex($source->{id}.':'.$offset));
}
sub read_source {
  my ($s)=@_;my $f=$s->{file};my @st=stat $f;return unless @st;
  if(!defined($s->{offset}) || $st[7]<$s->{offset}){
    $s->{offset}=$st[7]>1048576?$st[7]-1048576:0;$s->{buffer}='';$s->{skip}=$s->{offset}>0;
  }
  defined(sysseek($f,$s->{offset},SEEK_SET)) or return;
  my $n=sysread($f,my $chunk,1048576);return unless $n;
  $s->{offset}+=$n;$s->{buffer}.=$chunk;
  while($s->{buffer}=~s/\A([^\n]*\n)//){
    my $line=$1;if($s->{skip}){$s->{skip}=0;next}
    record($s,$line,$s->{offset}-length($s->{buffer}));
  }
  # Discard an oversized record through its newline, never parse its suffix.
  if(length($s->{buffer})>2097152){$s->{buffer}='';$s->{skip}=1}
}
# admit(ID, KIND, SESSION, FH, OWNER): OWNER is the participant the source's own evidence names (the Claude
# ledger row; the Codex identity line, or the default codex participant for legacy lines without one). It is
# admitted only while OWNER is the participant currently running KIND; a source is never reassigned.
sub admit {
  my ($id,$kind,$sid,$fh,$owner)=@_;my @st=stat $fh;
  my $agent=$KIND_PARTICIPANT{$kind} or return;
  return unless defined($owner) && $owner eq $agent;
  my $old=$sources{$id};
  return if $old && $old->{device}==$st[0] && $old->{inode}==$st[1];
  $sources{$id}={id=>$id,agent=>$agent,kind=>$kind,session=>$sid,file=>$fh,device=>$st[0],inode=>$st[1]};
}
sub discover {
  # Claude's minted/resumed conversation ledger is exact; cwd alone is not a binding.
  if(my $f=regular("$collab/state/conversations.tsv")){
    my %sessions;while(<$f>){my($id,$agent,undef,undef,$l)=split /\t/;
      $sessions{$id}=$agent if defined($l) && $l eq $launch && defined($agent) && $agent =~ /\A[a-z][a-z0-9-]{0,39}\z/
        && $id=~/\A[A-Za-z0-9_-]{1,128}\z/;
    }
    for my $dir(claude_dirs($collab)){for my $sid(keys %sessions){
      my $path="$dir->[1]/$sid.jsonl";my $fh=regular($path) or next;
      admit($path,'claude',$sid,$fh,$sessions{$sid});
    }}
  }
  codex_rollouts($collab,undef,sub{
    my($s,$fh)=@_;my $b=$s->{binding};return unless ($b->{status}//'') eq 'match'
      && ($b->{binding}//'') eq 'exact' && ($b->{launch}//'') eq $launch;
    # Subagents may inherit the same developer identity. Only the interactive CLI
    # session represents the Operator's pane; delegated input is not a prompt.
    defined(sysseek($fh,0,SEEK_SET)) or return;
    sysread($fh,my $head,65536) or return;
    my ($line)=$head=~/\A([^\n]*\n)/;
    my $meta=eval{$json->decode($line//'')};return unless ref($meta) eq 'HASH'
      && ref($meta->{payload}) eq 'HASH' && !ref($meta->{payload}{source})
      && ($meta->{payload}{source}//'') eq 'cli';
    admit('codex:'.$s->{rel},'codex',$b->{session},$fh,$b->{participant}//$DEFAULT_PARTICIPANT{codex});   # kind codex
  });
}
if($mode eq '--handoff'){
  refresh_roster();
  my $agent=shift(@ARGV)//'';my $at=@ARGV?shift(@ARGV):time();
  offer($agent,'Handoff',$at,'delivery');persist();exit;
}
my $last_discovery=0;
while(1){
  # A roster change (or failure/recovery) takes effect now: stale sources are dropped and discovery reruns.
  $last_discovery=0 if refresh_roster();
  if(time()-$last_discovery>=5){
    # The supervised observer cannot block the coordinator or the dashboard.
    eval{local $SIG{ALRM}=sub{die "discovery budget\n"};alarm 2;discover();alarm 0};alarm 0;
    $last_discovery=time();
  }
  read_source($_) for values %sources;
  persist();last if $mode eq '--once';sleep 1;
}
