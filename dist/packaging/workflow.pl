#!/usr/bin/env perl
# codex — 2026-09-24 — protocol_version: 1
# Task authorization is separate from delivery. Only explicit receipts prove pickup.
use strict;
use warnings;
use JSON::PP ();
use Digest::SHA qw(sha256_hex);
use Fcntl qw(:DEFAULT :flock O_NOFOLLOW);
use File::Temp qw(tempfile);
use POSIX qw(strftime);
my ($collab,$id,$cmd,@args)=@ARGV;
$cmd //= 'status';
my $json=JSON::PP->new->utf8->canonical->pretty;
my $launch=$ENV{MERCURY_LAUNCH_ID}//'';
my $actor=$ENV{MERCURY_AGENT}//'';
my $dir="$collab/state";
my $path="$dir/workflow.json";
sub fail {die "mercury workflow: $_[0]\n"}
sub agent {defined($_[0]) && !ref($_[0]) && $_[0] =~ /\A(?:codex|claude-code)\z/}
sub text {defined($_[0]) && !ref($_[0]) && $_[0] =~ /\S/ && length($_[0])<16001 && $_[0] !~ /[\x00-\x08\x0b-\x1f\x7f]/}
sub token {defined($_[0]) && !ref($_[0]) && $_[0] =~ /\A[A-Za-z0-9][A-Za-z0-9._:-]{0,199}\z/}
sub read_file {
    my($p)=@_; -f $p && !-l $p or fail("regular file required: $p");
    sysopen(my $f,$p,O_RDONLY|O_NOFOLLOW) or fail("cannot read $p");
    my $v='';while(1){my $n=read($f,my $b,8192);defined($n) or fail('read failed');last unless $n;$v.=$b;length($v)<=2097152 or fail('file too large')}
    close $f;return $v;
}
sub decode {my $v=eval{$json->decode($_[0])}; !$@ && ref($v) eq 'HASH' or fail('invalid JSON object');return $v}
my $team=decode($ENV{MERCURY_WORKFLOW_TEAM}//'{}');
defined($team->{revision}) && defined($team->{work_mode}) or fail('missing team status');
token($launch) or fail('a bound launch is required');
!$actor || agent($actor) or fail('invalid agent identity');
my %commands=map {$_=>1} qw(status boot ready ask continue start pause complete gate ack received);
$commands{$cmd} or fail('usage: mercury workflow status|ready [--lead AGENT]|ask|start TASK --operator-request TEXT [--resume-policy ask|automatic]|pause|complete|ack REQUEST_ID');
my $mutates=$cmd =~ /\A(?:boot|ready|ask|continue|start|pause|complete|ack)\z/;
-l $dir and fail('linked state directory');
if ($mutates && !-e $dir){mkdir($dir,0700) or fail('cannot create state')}
my $lock;
if($mutates){umask 0077;sysopen($lock,"$dir/workflow.lock",O_RDWR|O_CREAT|O_NOFOLLOW,0600) or fail('cannot open lock');-f $lock or fail('invalid lock');flock($lock,LOCK_EX) or fail('cannot lock')}
my $s=(-e $path || -l $path)?decode(read_file($path)):{protocol_version=>1,project_id=>$id,revision=>0,launch=>'',ready=>{},receipts=>{},asked=>0,continued=>0,standing_lead=>'unassigned',task=>undef};
($s->{protocol_version}//0)==1 && ($s->{project_id}//'') eq $id && defined($s->{revision}) && $s->{revision}=~/\A\d+\z/ &&
 defined($s->{launch}) && !ref($s->{launch}) && ref($s->{ready}) eq 'HASH' && ref($s->{receipts}) eq 'HASH' &&
 defined($s->{asked}) && $s->{asked}=~/\A[01]\z/ && defined($s->{continued}) && $s->{continued}=~/\A[01]\z/ && defined($s->{standing_lead}) &&
 ($s->{standing_lead} eq 'unassigned' || agent($s->{standing_lead})) or fail('invalid workflow state');
for my $a(keys %{$s->{ready}}){agent($a) && defined($s->{ready}{$a}) && $s->{ready}{$a}=~/\A[a-f0-9]{64}\z/ or fail('invalid readiness')}
for my $a(keys %{$s->{receipts}}){agent($a) && !ref($s->{receipts}{$a}) && $s->{receipts}{$a}=~/\A[a-f0-9]{64}\z/ or fail('invalid receipt')}
if(defined $s->{task}){my $t=$s->{task};ref($t) eq 'HASH' && token($t->{id}) && text($t->{request}) && token($t->{launch}) &&
 ($t->{status}//'')=~/\A(?:active|paused|complete)\z/ && ($t->{resume_policy}//'')=~/\A(?:ask|automatic)\z/ or fail('invalid task authorization')}
sub required {return $team->{work_mode} eq 'single'?($team->{active_agent}):('codex','claude-code')}
sub assignment {
    # Submissions and scores change revision without changing operational roles.
    return sha256_hex(join('|',map {$team->{$_}//''} qw(work_mode active_agent lead reviewer mode_revision)));
}
sub all_ready {return 0 unless $s->{launch} eq $launch;for my $a(required()){return 0 unless ($s->{ready}{$a}//'') eq assignment()}return 1}
sub leader {return $team->{active_agent} if $team->{work_mode} eq 'single';return $team->{lead} if agent($team->{lead});return $s->{standing_lead} if agent($s->{standing_lead});return 'claude-code'}
sub owner {(!$actor || $actor eq leader()) or fail('only the current lead, active agent or Operator may control the task')}
sub authorized {
    return 0 unless all_ready();my $t=$s->{task};return 0 unless $t && $t->{status} eq 'active';
    if($t->{launch} ne $launch && $t->{resume_policy} eq 'automatic'){
        my($h)=handoff();
        return 0 if ($h->{plan_id}||$h->{task_id}||'') eq $t->{id} &&
            (($h->{status}//'') eq 'blocked' || ($h->{status}//'') eq 'done' && !$h->{plan_id});
    }
    return $t->{launch} eq $launch || $t->{resume_policy} eq 'automatic';
}
sub phase {return 'loading' unless all_ready();return 'active' if authorized();return $s->{asked}?'waiting-user':'ask-user'}
sub handoff {
    my $body=read_file("$collab/HANDOFF.md");my %h;
    for(split /\n/,$body){if(/^([a-z_]+):\s*(.*?)\s*$/){fail('duplicate handoff field') if exists $h{$1};$h{$1}=$2}}
    return(\%h,sha256_hex($body));
}
sub notice {
    return {kind=>'ask',agent=>leader()} if phase() eq 'ask-user';
    if(authorized() && !$s->{continued}){
        my($h)=handoff();my $who=leader();
        if(($h->{plan_id}||$h->{task_id}||'') eq $s->{task}{id}){
            # Actionable handoffs use their own acknowledged delivery, including reviews.
            return undef if $team->{work_mode} ne 'single' && ($h->{status}//'')=~/\A(?:ready|needs-validation|needs-revision)\z/;
            $who=$h->{to} if ($h->{status}//'') eq 'in-progress' && agent($h->{to});
        }
        $who=$team->{active_agent} if $team->{work_mode} eq 'single';
        return {kind=>'continue',agent=>$who};
    }
    return undef;
}
sub view {return { %$s,phase=>phase(),questioner=>leader(),notice=>notice(),required_agents=>[required()],team_revision=>$team->{revision},request_id=>eval{(handoff())[1]}//'' }}
if($cmd eq 'status'){@args==0 or fail('status takes no arguments');print $json->encode(view());exit}
if($cmd eq 'gate'){@args<=1 or fail('gate takes at most one task');exit(authorized() && (!@args || $s->{task}{id} eq $args[0])?0:1)}
if($cmd eq 'received'){@args==1 && agent($args[0]) or fail('received requires an agent');my($h,$rid)=handoff();exit(authorized() && ($h->{to}//'') eq $args[0] && ($s->{receipts}{$args[0]}//'') eq $rid?0:1)}
my $changed=1;
if($cmd eq 'boot'){
    @args==0 && !$actor or fail('boot is coordinator-owned');
    if($s->{launch} eq $launch){$changed=0}
    else{$s->{launch}=$launch;$s->{ready}={};$s->{receipts}={};$s->{asked}=0;$s->{continued}=0}
}else{
    $s->{launch} eq $launch or fail('stale launch; wait for the current coordinator');
    if($cmd eq 'ready'){
        agent($actor) && grep($_ eq $actor,required()) or fail('only an active bound agent may mark readiness');
        my $prior_lead=$s->{standing_lead};
        if(@args){@args==2 && $args[0] eq '--lead' && agent($args[1]) or fail('ready accepts --lead AGENT for a documented standing assignment');
            (!agent($team->{lead}) || $team->{lead} eq $args[1]) or fail('standing lead conflicts with team status');
            ($s->{standing_lead} eq 'unassigned' || $s->{standing_lead} eq $args[1] || agent($team->{lead})) or fail('agents disagree about the standing lead');
            $s->{standing_lead}=$args[1];
        }
        $changed=0 if ($s->{ready}{$actor}//'') eq assignment() && $prior_lead eq $s->{standing_lead};
        $s->{ready}{$actor}=assignment();
    }elsif($cmd eq 'ask'){
        @args==0 or fail('ask takes no arguments');owner();exit 3 unless phase() eq 'ask-user';$s->{asked}=1;
    }elsif($cmd eq 'continue'){
        @args==0 && agent($actor) or fail('continue requires a bound agent');my $n=notice();
        exit 3 unless $n && $n->{kind} eq 'continue' && $n->{agent} eq $actor;
        $s->{continued}=1;
    }elsif($cmd eq 'start'){
        owner();my($task,%opts);$task=shift @args;token($task) or fail('valid task ID required');
        while(@args){my $k=shift @args;@args && ($k eq '--operator-request' || $k eq '--resume-policy') && !exists $opts{$k} or fail('invalid start options');$opts{$k}=shift @args}
        text($opts{'--operator-request'}) or fail('record the actual Operator instruction');
        my $policy=$opts{'--resume-policy'}//'ask';$policy=~/\A(?:ask|automatic)\z/ or fail('invalid resume policy');
        !$s->{task} || $s->{task}{status} ne 'active' || $s->{task}{id} eq $task or fail('pause or complete the current task before replacing it');
        $s->{task}={id=>$task,request=>$opts{'--operator-request'},resume_policy=>$policy,status=>'active',launch=>$launch,author=>$actor||'operator'};
        $s->{receipts}={};$s->{asked}=1;$s->{continued}=all_ready()?1:0;
    }elsif($cmd eq 'pause' || $cmd eq 'complete'){
        @args==0 or fail('unexpected arguments');owner();$s->{task} or fail('no task');$s->{task}{status}=$cmd eq 'pause'?'paused':'complete';$s->{asked}=1;
    }elsif($cmd eq 'ack'){
        @args==1 && $args[0]=~/\A[a-f0-9]{64}\z/ && agent($actor) or fail('ack requires a request ID and bound agent');
        authorized() && grep($_ eq $actor,required()) or fail('task is not authorized for this agent');
        my($h,$rid)=handoff();($h->{to}//'') eq $actor && ($h->{status}//'')=~/\A(?:ready|needs-validation|needs-revision)\z/ &&
          ($h->{plan_id}||$h->{task_id}||'') eq $s->{task}{id} && $rid eq $args[0] or fail('stale or unrelated handoff');
        $changed=0 if ($s->{receipts}{$actor}//'') eq $rid && $s->{continued};$s->{receipts}{$actor}=$rid;$s->{continued}=1;
    }
}
if($changed){
    $s->{revision}++;$s->{updated}=strftime('%Y-%m-%dT%H:%M:%SZ',gmtime);$s->{updated_by}=$actor||'coordinator';
    my($f,$tmp)=tempfile('.workflow.XXXXXX',DIR=>$dir,UNLINK=>0);chmod 0600,$tmp;print $f $json->encode($s) or fail('write failed');close $f or fail('close failed');
    rename($tmp,$path) or do{unlink $tmp;fail('atomic state publication failed')};
}
print $json->encode(view());
