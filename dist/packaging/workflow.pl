#!/usr/bin/env perl
# 2026-09-24 — protocol_version: 1
# Task authorization is separate from delivery. Only explicit receipts prove pickup.
use strict;
use warnings;
use JSON::PP ();
use Digest::SHA qw(sha256_hex);
use Fcntl qw(:DEFAULT :flock O_NOFOLLOW O_NONBLOCK);
use File::Temp qw(tempfile);
use POSIX qw(strftime);
use IO::Handle ();
use Time::HiRes qw(sleep);
my ($collab,$id,$cmd,@args)=@ARGV;
$cmd //= 'status';
my $json=JSON::PP->new->utf8->canonical->pretty;
my $launch=$ENV{MERCURY_LAUNCH_ID}//'';
my $actor=$ENV{MERCURY_AGENT}//'';
my $dir="$collab/state";
my $path="$dir/workflow.json";
sub fail {die "mercury workflow: $_[0]\n"}
sub agent {defined($_[0]) && !ref($_[0]) && $_[0] =~ /\A(?:jaiharness|claude-code)\z/}
sub text {defined($_[0]) && !ref($_[0]) && $_[0] =~ /\S/ && length($_[0])<16001 && $_[0] !~ /[\x00-\x08\x0b-\x1f\x7f]/}
sub token {defined($_[0]) && !ref($_[0]) && $_[0] =~ /\A[A-Za-z0-9][A-Za-z0-9._:-]{0,199}\z/}
sub read_file {
    my($p)=@_; -f $p && !-l $p or fail("regular file required: $p");
    sysopen(my $f,$p,O_RDONLY|O_NOFOLLOW|O_NONBLOCK) or fail("cannot read $p");
    -f $f or fail('not a regular file');
    my $v='';while(1){my $n=read($f,my $b,8192);defined($n) or fail('read failed');last unless $n;$v.=$b;length($v)<=2097152 or fail('file too large')}
    close $f;return $v;
}
sub decode {my $v=eval{$json->decode($_[0])}; !$@ && ref($v) eq 'HASH' or fail('invalid JSON object');return $v}
my $team=decode($ENV{MERCURY_WORKFLOW_TEAM}//'{}');
defined($team->{revision}) && defined($team->{work_mode}) or fail('missing team status');
token($launch) or fail('a bound launch is required');
!$actor || agent($actor) or fail('invalid agent identity');
my %commands=map {$_=>1} qw(status boot ready ask continue start pause complete gate ack received oriented sync review return transfer progress accept);
$commands{$cmd} or fail('usage: mercury workflow status|ready|start TASK --operator-request TEXT|pause|complete|ack REQUEST_ID|review|return|transfer|progress|accept --expect-request ID --artifact FILE (progress/transfer use --checkpoint FILE; return also --outcome accepted|needs-revision; transfer also --to AGENT)');
my $mutates=$cmd =~ /\A(?:boot|ready|ask|continue|start|pause|complete|ack|sync|review|return|transfer|progress|accept)\z/;
-l $dir and fail('linked state directory');
if ($mutates && !-e $dir){mkdir($dir,0700) or fail('cannot create state')}
sub lock_file {
    my($p,$mode)=@_;sysopen(my $f,$p,O_RDWR|O_CREAT|O_NOFOLLOW|O_NONBLOCK,0600) or fail("cannot open lock $p");
    -f $f or fail('invalid lock');my $until=time()+3;
    until(flock($f,$mode|LOCK_NB)){time()<$until or fail('workflow lock busy; retry');sleep .05}
    return $f;
}
my ($lock,$team_lock);
if($mutates){
    umask 0077;
    # One order for every managed transition: team then workflow. Team mutations never
    # acquire workflow.lock. Refresh the role snapshot only after holding the team lock.
    $team_lock=lock_file("$dir/team.lock",LOCK_SH);
    if(my $bin=$ENV{MERCURY_WORKFLOW_TEAM_BIN}){
        open(my $f,'-|',$bin,'status') or fail('cannot refresh team');local $/;my $v=<$f>;close($f) or fail('invalid team');$team=decode($v);
    }
    $lock=lock_file("$dir/workflow.lock",LOCK_EX);
}
my $s=(-e $path || -l $path)?decode(read_file($path)):{protocol_version=>1,project_id=>$id,revision=>0,launch=>'',ready=>{},receipts=>{},asked=>0,continued=>0,standing_lead=>'unassigned',task=>undef};
($s->{protocol_version}//0)==1 && ($s->{project_id}//'') eq $id && defined($s->{revision}) && $s->{revision}=~/\A\d+\z/ &&
 defined($s->{launch}) && !ref($s->{launch}) && ref($s->{ready}) eq 'HASH' && ref($s->{receipts}) eq 'HASH' &&
 defined($s->{asked}) && $s->{asked}=~/\A[01]\z/ && defined($s->{continued}) && $s->{continued}=~/\A[01]\z/ && defined($s->{standing_lead}) &&
 ($s->{standing_lead} eq 'unassigned' || agent($s->{standing_lead})) or fail('invalid workflow state');
for my $a(keys %{$s->{ready}}){agent($a) && defined($s->{ready}{$a}) && $s->{ready}{$a}=~/\A[a-f0-9]{64}\z/ or fail('invalid readiness')}
for my $a(keys %{$s->{receipts}}){agent($a) && !ref($s->{receipts}{$a}) && $s->{receipts}{$a}=~/\A[a-f0-9]{64}\z/ or fail('invalid receipt')}
$s->{receipt_assignments}//={};
ref($s->{receipt_assignments}) eq 'HASH' or fail('invalid receipt assignments');
for my $a(keys %{$s->{receipt_assignments}}){agent($a) && ($s->{receipt_assignments}{$a}//'')=~/\A[a-f0-9]{64}\z/ or fail('invalid receipt assignment')}
if(my $d=$s->{delivery}){
    ref($d) eq 'HASH' && ($d->{id}//'')=~/\A[a-f0-9]{64}\z/ && agent($d->{to}) && agent($d->{from}) &&
    ($d->{kind}//'')=~/\A(?:review|result|transfer|legacy)\z/ && ($d->{stage}//'')=~/\A(?:pending|acknowledged|working|accepted)\z/ &&
    ($d->{progress_at}//'')=~/\A\d+\z/ or fail('invalid delivery record');
    if($d->{kind} eq 'review' || $d->{kind} eq 'result'){
        agent($d->{implementer}) && agent($d->{return_to}) or fail('invalid review ownership');
        $d->{kind} ne 'review' || $d->{to} ne $d->{implementer} or fail('self review is invalid');
    }
}
if(exists $s->{sequence}){!ref($s->{sequence}) && $s->{sequence}=~/\A\d{1,12}\z/ or fail('invalid handoff sequence')}
if(my $last=$s->{last_transition}){ref($last) eq 'HASH' && agent($last->{actor}) && ($last->{command}//'')=~/\A(?:review|return|transfer|accept)\z/ &&
    ref($last->{options}) eq 'HASH' && ($last->{before}//'')=~/\A[a-f0-9]{64}\z/ && ($last->{after}//'')=~/\A[a-f0-9]{64}\z/ or fail('invalid transition receipt')}
if(my $p=$s->{projection}){ref($p) eq 'HASH' && ($p->{before}//'')=~/\A[a-f0-9]{64}\z/ && ($p->{after}//'')=~/\A[a-f0-9]{64}\z/ &&
    defined($p->{body}) && !ref($p->{body}) && length($p->{body})<=2097152 && sha256_hex($p->{body}) eq $p->{after} or fail('invalid handoff projection')}
if(defined $s->{task}){my $t=$s->{task};ref($t) eq 'HASH' && token($t->{id}) && text($t->{request}) && token($t->{launch}) &&
 ($t->{status}//'')=~/\A(?:active|paused|complete)\z/ && ($t->{resume_policy}//'')=~/\A(?:ask|automatic)\z/ or fail('invalid task authorization')}
sub required {return $team->{work_mode} eq 'single'?($team->{active_agent}):('jaiharness','claude-code')}
sub assignment {
    # Submissions and scores change revision without changing operational roles.
    return sha256_hex(join('|',map {$team->{$_}//''} qw(work_mode active_agent lead reviewer mode_revision assignment_revision)));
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
sub publish {
    my($p,$body)=@_;my($f,$tmp)=tempfile('.workflow.XXXXXX',DIR=>$p=~s{/[^/]+$}{}r,UNLINK=>0);
    chmod 0600,$tmp;binmode $f;
    eval {print $f $body or fail('write failed');$f->sync or fail('sync failed');close $f or fail('close failed');
          rename($tmp,$p) or fail('atomic publication failed');1} or do{my $e=$@;unlink $tmp;die $e};
}
sub save_state {publish($path,$json->encode($s))}
sub sync_projection {
    return unless my $p=$s->{projection};
    my $rid=sha256_hex(read_file("$collab/HANDOFF.md"));
    ($rid eq $p->{before} || $rid eq $p->{after}) or fail('handoff conflict: preserve external edit and resolve the pending transition');
    publish("$collab/HANDOFF.md",$p->{body}) unless $rid eq $p->{after};
    delete $s->{projection};save_state();
}
sub blocker {
    if(my $p=$s->{projection}){
        my $rid=eval{(handoff())[1]}//'';
        return {code=>($rid eq $p->{before} || $rid eq $p->{after})?'handoff-publication-pending':'handoff-conflict',
                detail=>'Pending handoff publication; coordinator will retry without overwriting external edits'};
    }
    if(!all_ready()){
        my @missing=grep{$s->{launch} ne $launch || ($s->{ready}{$_}//'') ne assignment()} required();
        return {code=>'assignment-unacknowledged',agents=>\@missing,detail=>'Waiting for assignment acknowledgement: '.join(', ',@missing)};
    }
    return undef if $s->{task} && $s->{task}{status} eq 'complete';
    return {code=>'task-not-authorized',detail=>'Waiting for the Operator task or resume instruction'} unless authorized();
    my($h,$rid)=eval{handoff()};return {code=>'handoff-invalid',detail=>'Cannot read a valid HANDOFF.md'} if $@;
    return {code=>'task-mismatch',detail=>'HANDOFF task does not match the authorized task'} if ($h->{plan_id}||$h->{task_id}||'') ne $s->{task}{id};
    return {code=>'task-completion-unrecorded',detail=>'HANDOFF says done; lead must record task completion (review results use workflow return)'} if ($h->{status}//'') eq 'done' && !$h->{plan_id};
    return {code=>'task-blocked',detail=>$h->{blocked_reason}||'Task explicitly blocked'} if ($h->{status}//'') eq 'blocked';
    if(my $d=$s->{delivery}){
        return {code=>'handoff-conflict',detail=>'HANDOFF changed outside its managed transition; reconcile ownership before continuing'} if $d->{kind} ne 'legacy' && $d->{id} ne $rid;
        if($d->{id} eq $rid && $d->{stage}=~/\A(?:acknowledged|working)\z/ &&
           ($s->{receipts}{$d->{to}}//'') eq $rid && ($s->{receipt_assignments}{$d->{to}}//'') eq assignment()){
            my $limit=$d->{stage} eq 'acknowledged'?120:1800;
            return {code=>'progress-stalled',agent=>$d->{to},detail=>'No checkpoint progress from '.$d->{to}.'; recovery is limited to the existing task'} if time()-$d->{progress_at}>=$limit;
        }
    }
    # Legacy owners may mark in-progress before a receipt existed, or update its
    # bytes after receipt. Keep that path observable until they adopt progress.
    if(($h->{status}//'') eq 'in-progress' && agent($h->{to}) &&
       (!$s->{delivery} || $s->{delivery}{kind} eq 'legacy' && $s->{delivery}{id} ne $rid)){
        my @st=stat("$collab/HANDOFF.md");
        return {code=>'progress-stalled',agent=>$h->{to},detail=>'Legacy in-progress handoff has no recent checkpoint from '.$h->{to}} if @st && time()-$st[9]>=1800;
    }
    return undef;
}
sub notice {
    return {kind=>'ask',agent=>leader()} if phase() eq 'ask-user';
    if(authorized()){
        my $b=blocker();
        return {kind=>'recovery',agent=>$b->{agent}} if $b && $b->{code} eq 'progress-stalled';
        return undef if $b;
        my $d=$s->{delivery};
        return {kind=>'ownership',agent=>$d->{to}} if $team->{work_mode} eq 'single' && $d && $d->{kind} eq 'transfer' && $d->{stage} eq 'pending' && $d->{to} eq $team->{active_agent};
    }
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
sub transport_blocks {
    my @blocks;my $live="$collab/state/live";return \@blocks if -l $live;
    for my $a(qw(jaiharness claude-code)){
        my $p="$live/delivery-blocked-$a";next unless -f $p && !-l $p && -s "$live/queued-$a-$launch.prompts";
        my $v=eval{read_file($p)};next if $@;chomp $v;my($l,$at,$reason)=split /\t/,$v;
        next unless defined($reason) && $l eq $launch && $at=~/\A\d+\z/ && time()-$at>=0 && time()-$at<15 && $reason=~/\A[a-z-]{1,60}\z/;
        push @blocks,{agent=>$a,reason=>$reason,observed=>0+$at};
    }
    return \@blocks;
}
sub view {
    my $v={ %$s,phase=>phase(),questioner=>leader(),notice=>notice(),blocker=>blocker(),transport_blocks=>transport_blocks(),assignment_id=>assignment(),required_agents=>[required()],team_revision=>$team->{revision},request_id=>eval{(handoff())[1]}//'' };
    if(my $d=$s->{delivery}){
        $v->{delivery}={%$d};
        $v->{delivery}{stage}='pending' if $d->{stage}=~/\A(?:acknowledged|working)\z/ &&
            (($s->{receipts}{$d->{to}}//'') ne $d->{id} || ($s->{receipt_assignments}{$d->{to}}//'') ne assignment());
    }
    return $v;
}
if($cmd eq 'status'){@args==0 or fail('status takes no arguments');print $json->encode(view());exit}
if($cmd eq 'gate'){
    @args<=1 or fail('gate takes at most one task');my $conflict=0;
    if(my $d=$s->{delivery}){$conflict=1 if $d->{kind} ne 'legacy' && $d->{stage} ne 'accepted' && $d->{id} ne (eval{(handoff())[1]}//'')}
    exit(authorized() && !$s->{projection} && !$conflict && (!@args || $s->{task}{id} eq $args[0])?0:1);
}
if($cmd eq 'oriented'){@args==1 && agent($args[0]) or fail('oriented requires an agent');exit($s->{launch} eq $launch && ($s->{ready}{$args[0]}//'') eq assignment()?0:1)}
if($cmd eq 'received'){@args==1 && agent($args[0]) or fail('received requires an agent');my($h,$rid)=handoff();exit(authorized() && !$s->{projection} && ($h->{to}//'') eq $args[0] && ($s->{receipts}{$args[0]}//'') eq $rid && ($s->{receipt_assignments}{$args[0]}//'') eq assignment()?0:1)}
sync_projection() if $mutates && $s->{projection};
my $changed=1;
if($cmd eq 'sync'){@args==0 && !$actor or fail('sync is coordinator-owned');$changed=0}
elsif($cmd eq 'boot'){
    @args==0 && !$actor or fail('boot is coordinator-owned');
    if($s->{launch} eq $launch){$changed=0}
    else{$s->{launch}=$launch;$s->{ready}={};$s->{receipts}={};$s->{receipt_assignments}={};$s->{asked}=0;$s->{continued}=0}
}else{
    $s->{launch} eq $launch or fail('stale launch; wait for the current coordinator');
    if($cmd eq 'ready'){
        agent($actor) or fail('only a bound agent may acknowledge its assignment');
        my $prior_lead=$s->{standing_lead};
        if(@args>=2 && $args[0] eq '--expect-assignment'){
            shift @args;shift(@args) eq assignment() or fail('stale assignment acknowledgement');
        }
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
        if($s->{task} && $s->{task}{id} ne $task){delete $s->{delivery};delete $s->{last_transition}}
        $s->{task}={id=>$task,request=>$opts{'--operator-request'},resume_policy=>$policy,status=>'active',launch=>$launch,author=>$actor||'operator'};
        $s->{receipts}={};$s->{receipt_assignments}={};$s->{asked}=1;$s->{continued}=all_ready()?1:0;
    }elsif($cmd eq 'pause' || $cmd eq 'complete'){
        @args==0 or fail('unexpected arguments');owner();$s->{task} or fail('no task');
        $cmd ne 'complete' || !$s->{delivery} || $s->{delivery}{kind} eq 'legacy' || $s->{delivery}{stage} eq 'accepted' or fail('managed review requires workflow accept after its result');
        $s->{task}{status}=$cmd eq 'pause'?'paused':'complete';$s->{asked}=1;
    }elsif($cmd eq 'ack'){
        @args==1 && $args[0]=~/\A[a-f0-9]{64}\z/ && agent($actor) or fail('ack requires a request ID and bound agent');
        authorized() && grep($_ eq $actor,required()) or fail('task is not authorized for this agent');
        my($h,$rid)=handoff();($h->{to}//'') eq $actor && ($h->{status}//'')=~/\A(?:ready|needs-validation|needs-revision)\z/ &&
          ($h->{plan_id}||$h->{task_id}||'') eq $s->{task}{id} && $rid eq $args[0] or fail('stale or unrelated handoff');
        my $repeat=($s->{receipts}{$actor}//'') eq $rid && ($s->{receipt_assignments}{$actor}//'') eq assignment();
        $changed=0 if $repeat && $s->{continued};$s->{receipts}{$actor}=$rid;$s->{receipt_assignments}{$actor}=assignment();$s->{continued}=1;
        if(!$s->{delivery} || $s->{delivery}{id} ne $rid){
            !$s->{delivery} || $s->{delivery}{kind} eq 'legacy' or fail('managed handoff changed outside workflow');
            $s->{delivery}={id=>$rid,kind=>'legacy',stage=>'pending',from=>agent($h->{from})?$h->{from}:($actor eq 'jaiharness'?'claude-code':'jaiharness'),to=>$actor,progress_at=>time()};
        }
        if(!$repeat){$s->{delivery}{stage}='acknowledged';$s->{delivery}{progress_at}=time()}
    }elsif($cmd =~ /\A(?:review|return|transfer|progress|accept)\z/){
        agent($actor) or fail('bound owner required');
        my %o;while(@args){my $k=shift @args;@args && $k=~/\A--(?:expect-request|artifact|checkpoint|outcome|to)\z/ && !exists($o{$k}) or fail('invalid transition options');$o{$k}=shift @args}
        my %allowed=map {$_=>1} ('--expect-request',($cmd eq 'progress' || $cmd eq 'transfer'?'--checkpoint':'--artifact'),($cmd eq 'return'?'--outcome':()),($cmd eq 'transfer'?'--to':()));
        keys(%o)==keys(%allowed) && !grep(!$allowed{$_},keys %o) or fail('missing or unexpected transition option');
        my($h,$rid)=handoff();
        if(my $last=$s->{last_transition}){
            if($last->{actor} eq $actor && $last->{command} eq $cmd && $last->{after} eq $rid &&
               $json->encode($last->{options}) eq $json->encode(\%o)){print $json->encode(view());exit}
        }
        authorized() && ($cmd eq 'transfer' || grep($_ eq $actor,required())) or fail('authorized active owner required');
        ($o{'--expect-request'}//'') eq $rid && ($h->{plan_id}||$h->{task_id}||'') eq $s->{task}{id} or fail('stale or unrelated handoff');
        !$h->{plan_id} or fail('plan handoffs use the plan coordinator transition contract');
        if(-e "$dir/active-plan" || -l "$dir/active-plan"){
            my $plan=read_file("$dir/active-plan");$plan=~s/\s+\z//;
            $plan ne $s->{task}{id} or fail('active plan owns its handoff transitions');
        }
        ($h->{to}//'') eq $actor or fail('only the existing handoff owner may transfer or return work');
        my $d=$s->{delivery};!$d || $d->{kind} eq 'legacy' || $d->{id} eq $rid or fail('managed handoff conflict');
        my $artifact=$o{'--artifact'}//$o{'--checkpoint'};
        defined($artifact) && !ref($artifact) && $artifact=~/\A[A-Za-z0-9_.-]+(?:\/[A-Za-z0-9_.-]+)*\z/ && !grep($_ eq '.' || $_ eq '..',split m{/},$artifact) or fail('artifact must be a safe collaboration-relative file');
        my $walk=$collab;for(split m{/},$artifact){$walk.="/$_";-l $walk and fail('linked artifact')}
        my $evidence=read_file($walk);length($evidence) or fail('empty checkpoint/artifact');
        if($cmd eq 'progress'){
            if((!$d || $d->{kind} eq 'legacy') && ($h->{status}//'') eq 'in-progress'){
                $d=$s->{delivery}={id=>$rid,kind=>'legacy',stage=>'acknowledged',from=>agent($h->{from})?$h->{from}:$actor,to=>$actor,progress_at=>time()}
                    unless $d && $d->{id} eq $rid;
                $s->{receipts}{$actor}=$rid;$s->{receipt_assignments}{$actor}=assignment();
            }
            $d && $d->{id} eq $rid && ($s->{receipts}{$actor}//'') eq $rid && ($s->{receipt_assignments}{$actor}//'') eq assignment() or fail('acknowledge the current request before progress');
            $d->{stage} ne 'accepted' or fail('task already accepted');
            if($d->{stage} eq 'working' && ($d->{checkpoint_hash}//'') eq sha256_hex($evidence)){$changed=0}
            else{$d->{stage}='working';$d->{checkpoint}=$artifact;$d->{checkpoint_hash}=sha256_hex($evidence);$d->{progress_at}=time()}
        }else{
            my($target,$status,$kind,$outcome,$implementer,$return_to);
            if($cmd eq 'review'){
                $team->{work_mode} eq 'dual' or fail('independent review requires dual mode');
                !$d || $d->{kind} ne 'review' or fail('review already pending; return its result first');
                ($h->{status}//'')=~/\A(?:ready|in-progress|needs-revision)\z/ or fail('implementation handoff required');
                $target=$actor eq 'jaiharness'?'claude-code':'jaiharness';$status='needs-validation';$kind='review';$implementer=$actor;$return_to=$actor;
            }elsif($cmd eq 'return' || $cmd eq 'accept'){
                my $solo=$cmd eq 'accept' && $team->{work_mode} eq 'single' && $actor eq $team->{active_agent};
                $d && $d->{id} eq $rid && ($solo || $d->{kind} eq ($cmd eq 'return'?'review':'result')) &&
                ($s->{receipts}{$actor}//'') eq $rid && ($s->{receipt_assignments}{$actor}//'') eq assignment() or fail('acknowledged review/result required');
                ($implementer,$return_to)=@{$d}{qw(implementer return_to)};
                if($cmd eq 'return'){
                    $outcome=$o{'--outcome'};$outcome=~/\A(?:accepted|needs-revision)\z/ or fail('invalid review outcome');
                    $actor ne $implementer or fail('cannot review own implementation');
                    $target=$return_to;$status=$outcome eq 'accepted'?'ready':'needs-revision';$kind='result';
                }else{
                    $solo || ($d->{outcome}//'') eq 'accepted' && $actor eq $return_to or fail('blocking revision must be resolved before acceptance');
                    $target=$actor;$status='done';$kind='result';$outcome=$solo?'single-agent':'accepted';$s->{task}{status}='complete';$s->{asked}=1;
                    ($implementer,$return_to)=($actor,$actor) if $solo;
                }
            }else{
                $target=$o{'--to'};agent($target) && $target ne $actor && grep($_ eq $target,required()) or fail('distinct active recipient required');
                my $solo=$team->{work_mode} eq 'single' && $target eq $team->{active_agent};
                $solo || !$d || $d->{kind} ne 'review' or fail('finish independent review before transferring task ownership');
                $solo || ($h->{status}//'') ne 'needs-validation' or fail('return the review before transferring ownership');
                ($h->{claimed_files}//'none')=~/\A(?:none|None|-)\z/ or fail('release the HANDOFF file claims before transfer');
                if(-d "$collab/locks"){-l "$collab/locks" and fail('linked lock directory');opendir(my $dh,"$collab/locks") or fail('cannot inspect claims');
                    for my $name(readdir $dh){next unless $name=~/\.lock\.md\z/;my $v=read_file("$collab/locks/$name");$v!~/^owner:\s*\Q$actor\E\s*$/m or fail('release owned edit claims before transfer')}closedir $dh}
                $status='ready';$kind='transfer';
            }
            agent($target) or fail('invalid transition recipient');
            my $seq=($s->{sequence}//0)+1;$s->{sequence}=$seq;
            my $body=read_file("$collab/HANDOFF.md");
            my %fields=(from=>$actor,to=>$target,status=>$status,updated=>strftime('%Y-%m-%dT%H:%M:%SZ',gmtime),handoff_sequence=>$seq,
                        handoff_kind=>$kind,artifacts=>$artifact,claimed_files=>'none');
            $fields{review_outcome}=$outcome if defined $outcome;
            for my $k(sort keys %fields){my $v=$fields{$k};if($body=~/^\Q$k\E:/m){$body=~s/^\Q$k\E:[^\n]*$/$k: $v/m}else{$body.="\n" unless $body=~/\n\z/;$body.="$k: $v\n"}}
            my $new=sha256_hex($body);
            my %evidence=($cmd eq 'return' || $cmd eq 'accept') && $d && ref($d->{evidence}) eq 'HASH'?%{$d->{evidence}}:();
            $evidence{$cmd eq 'review'?'implementation':$cmd eq 'return'?'review':$cmd eq 'accept'?'disposition':'checkpoint'}=$artifact;
            $s->{delivery}={id=>$new,kind=>$kind,stage=>$cmd eq 'accept'?'accepted':'pending',from=>$actor,to=>$target,progress_at=>time(),
                artifact=>$artifact,evidence=>\%evidence,assignment=>assignment(),(defined($implementer)?(implementer=>$implementer,return_to=>$return_to):()),(defined($outcome)?(outcome=>$outcome):())};
            $s->{receipts}={};$s->{receipt_assignments}={};$s->{continued}=1;
            $s->{projection}={before=>$rid,after=>$new,body=>$body};
            $s->{last_transition}={actor=>$actor,command=>$cmd,options=>\%o,before=>$rid,after=>$new};
        }
    }
}
if($changed){
    $s->{revision}++;$s->{updated}=strftime('%Y-%m-%dT%H:%M:%SZ',gmtime);$s->{updated_by}=$actor||'coordinator';
    save_state();
    sync_projection();
}
print $json->encode(view());
