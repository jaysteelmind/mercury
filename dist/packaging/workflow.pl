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
use FindBin qw($RealBin);
use File::Spec;
require "$RealBin/roster.pl";
require "$RealBin/bootstrap.pl";
require "$RealBin/workflow-model.pl";
require "$RealBin/agent-change.pl";
require "$RealBin/project-format.pl";
my ($collab,$id,$cmd,@args)=@ARGV;
sub check_format {
    my $checked=eval {MercuryProjectFormat::assert_project({collab=>$collab,project_id=>$id})};
    !$@ or do {print STDERR $@;exit 2};
    return $checked;
}
$collab=eval {MercuryProjectFormat::canonical_collab($collab)};
!$@ or do {print STDERR $@;exit 2};
$id=check_format();
$cmd //= 'status';
my $json=JSON::PP->new->utf8->canonical->pretty;
my $launch=$ENV{MERCURY_LAUNCH_ID}//'';
my $actor=$ENV{MERCURY_AGENT}//'';
my $dir="$collab/state";
my $path="$dir/workflow.json";
sub fail {die "mercury workflow: $_[0]\n"}
# 2026-12-09 — protocol_version: 1: agentchange S2d-1. Participants come from the team roster (S2 plan r2 P1):
# agent() = ACTIVE (live fields, new actions, non-terminal ownership); known_agent() = ever on the roster
# (retained terminal evidence: receipts, accepted delivery ownership, last transition).
my ($R,$workflow_kinds);
sub agent {defined($_[0]) && !ref($_[0]) && $R && MercuryRoster::active($R,$_[0])}
sub known_agent {defined($_[0]) && !ref($_[0]) && $R && MercuryRoster::known($R,$_[0])}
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
# check_state(S): the complete workflow-state validator (schema, project identity, participants), shared by every command
# and by adopt-launch's acceptance of a prior adoption (r2 R3). Needs $R (the roster in force).
sub check_state { MercuryWorkflowModel::check_state($_[0],$id,$R) }
# 2026-12-10 — protocol_version: 1: agentchange S2d-3 (B2). `adopt-launch` (class I) is the internal continuation of an
# admitted finalization: only on an inherited descriptor of state/team.lock holding the EXCLUSIVE lock, only for a
# pending bootstrap transaction (ready record; provisional roster in the bootstrap phase whose roster equals
# team.json's), it takes workflow.lock alone, re-validates a bound caller against that roster, and creates the workflow
# state for the roster's launch - or accepts a matching prior adoption. Anything else is a named conflict.
if (($cmd//'') eq 'adopt-launch') {
    my $h=MercuryBootstrap::inherited_ex_lock($collab) or fail('adopt-launch is internal to finalization: it requires the inherited exclusive team lock');
    check_format();
    my ($kinds,$kerr)=MercuryRoster::kinds(File::Spec->catdir($RealBin,'..')); $kinds or fail("agent-kind registry: $kerr");
    my $store=MercuryChange::held_store($collab,$id,$kinds,$h,'exclusive');
    MercuryChange::assert_mutation($store,'workflow adopt-launch');
    (MercuryBootstrap::record_state($collab)//'') eq 'ready' or fail('adopt-launch: the project record is not ready');
    my ($pr,$perr)=MercuryBootstrap::read_provisional($collab,$kinds); !defined($perr) or fail("adopt-launch: $perr"); $pr or fail('adopt-launch: no pending bootstrap');
    my $jr=JSON::PP->new->utf8;
    my $rd=sub { my ($p)=@_; open(my $f,'<:raw',$p) or return undef; local $/; my $v=eval{$jr->decode(<$f>//'')}; return ref($v) eq 'HASH'?$v:undef };
    -f "$dir/team.json" && !-l "$dir/team.json" or fail('adopt-launch: team state is missing, linked or not a regular file');
    my $t=$rd->("$dir/team.json") or fail('adopt-launch: team state is missing or invalid');
    ref($t->{roster}) eq 'HASH' && MercuryBootstrap::same($t->{roster},$pr) or fail('adopt-launch: team roster does not match the pending bootstrap');
    my $AR=$t->{roster};
    my $L=$AR->{launch_id};
    umask 0077;
    sysopen(my $wl,"$dir/workflow.lock",O_RDWR|O_CREAT|O_NOFOLLOW|O_NONBLOCK,0600) or fail('cannot open workflow lock');
    my $until=time()+3; until(flock($wl,LOCK_EX|LOCK_NB)){time()<$until or fail('workflow lock busy; retry');sleep .05}
    my ($tok,$twhy)=MercuryBootstrap::bound_target($collab,$id); $tok or fail("binding refused ($twhy); this agent is bound to another project");
    if ($actor ne '') {
        my ($ok,$why)=MercuryRoster::assert_bound($AR,{actor=>$actor,seat=>$ENV{MERCURY_SEAT},incarnation=>$ENV{MERCURY_INCARNATION},launch=>$launch,workflow_launch=>$L});
        $ok or fail("binding refused ($why); this agent is not the current occupant of its seat");
    }
    if (-e $path || -l $path) {
        # r2 (R3): a prior adoption must be complete, valid workflow state of THIS project (check_state, the normal
        # validator; regular file, no link) for this launch, with no task or delivery. Anything else is kept and named.
        -f $path && !-l $path or fail('adoption conflict: existing workflow state is a link or not a regular file (kept)');
        $R=$AR;
        my $w=eval { my $v=decode(read_file($path)); check_state($v); $v };
        $w or fail('adoption conflict: existing workflow state is invalid ('.(($@//'')=~s/\Amercury workflow: //r=~s/\s+\z//r).') (kept)');
        ($w->{launch}//'') eq $L && !defined($w->{task}) && !defined($w->{delivery})
          or fail("adoption conflict: existing workflow state belongs to launch '".($w->{launch}//'')."' or carries a task/delivery (kept)");
        exit 0;   # a matching prior adoption
    }
    my $s={protocol_version=>1,project_id=>$id,revision=>0,launch=>$L,ready=>{},receipts=>{},asked=>0,continued=>0,standing_lead=>'unassigned',task=>undef};
    my ($out,$stage)=tempfile('.workflow.XXXXXX',DIR=>$dir,UNLINK=>1);
    binmode $out; print {$out} $json->encode($s) or fail('cannot write workflow state');
    $out->flush && $out->sync or fail('cannot sync workflow state'); close $out or fail('cannot close workflow state');
    rename($stage,$path) or fail("cannot publish workflow state: $!");
    sysopen(my $dh,$dir,O_RDONLY|O_NOFOLLOW) or fail('cannot open state directory'); $dh->sync or fail('state directory sync failed');
    exit 0;
}
my $team=decode($ENV{MERCURY_WORKFLOW_TEAM}//'{}');
defined($team->{revision}) && defined($team->{work_mode}) or fail('missing team status');
token($launch) or fail('a bound launch is required');
my %commands=map {$_=>1} qw(status boot ready ask continue start pause complete gate ack received oriented sync review return transfer progress accept);
$commands{$cmd} or fail('usage: mercury workflow status|ready|start TASK --operator-request TEXT|pause|complete|ack REQUEST_ID|review|return|transfer|progress|accept --expect-request ID --artifact FILE (progress/transfer use --checkpoint FILE; return also --outcome accepted|needs-revision; transfer also --to AGENT)');
# agentchange S2c: boot and sync are the coordinator's (matrix U); a bound caller is refused before any lock
# or write, including handoff projection recovery.
!($actor ne '' && $cmd =~ /\A(?:boot|sync)\z/) or fail("$cmd is coordinator-owned");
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
    check_format();
    if(my $bin=$ENV{MERCURY_WORKFLOW_TEAM_BIN}){
        open(my $f,'-|',$bin,'status') or fail('cannot refresh team');local $/;my $v=<$f>;close($f) or fail('invalid team');$team=decode($v);
    }
    $lock=lock_file("$dir/workflow.lock",LOCK_EX);
}
{
    my ($kinds,$kerr)=MercuryRoster::kinds(File::Spec->catdir($RealBin,'..'));
    $kinds or fail("agent-kind registry: $kerr");
    $workflow_kinds=$kinds;
    my $tp="$dir/team.json";
    if(-e $tp || -l $tp){
        my $ts=decode(read_file($tp));
        if(exists $ts->{roster}){my $e=MercuryRoster::validate($ts->{roster},$kinds);!defined($e) or fail("invalid team roster: $e");$R=$ts->{roster}}
    }
    $R//=MercuryRoster::default_roster($kinds);
}
!$actor || agent($actor) or fail('invalid agent identity');
my $s=(-e $path || -l $path)?decode(read_file($path)):{protocol_version=>1,project_id=>$id,revision=>0,launch=>'',ready=>{},receipts=>{},asked=>0,continued=>0,standing_lead=>'unassigned',task=>undef};
check_state($s);
if($mutates){
    my $store=MercuryChange::held_store($collab,$id,$workflow_kinds,$team_lock,'shared');
    MercuryChange::assert_mutation($store,"workflow $cmd");
}
# 2026-12-09 — protocol_version: 1: agentchange S2c. A bound caller (MERCURY_AGENT set) of a workflow
# mutation must be the exact current binding (MercuryRoster::assert_bound), checked here while team.lock
# (shared) and workflow.lock (exclusive) are held through publication, and before any write, including
# handoff projection recovery. The roster is read from team state under the same team lock.
if($mutates && $actor ne ''){
    my ($ok,$why)=MercuryRoster::assert_bound($R,{actor=>$actor,seat=>$ENV{MERCURY_SEAT},incarnation=>$ENV{MERCURY_INCARNATION},
        launch=>$launch,workflow_launch=>$s->{launch}});
    $ok or fail("binding refused ($why); this agent is not the current occupant of its seat".($why eq 'restart-required'?' - restart Mercury':''));
}
# Never cache derived context across mutations or projection publication. These
# ordinary CLI observations remain diagnostic on unlocked read-only commands.
# Captured read errors are consumed only by model paths that need the handoff.
sub decision_context {
    my ($observe)=@_;
    my $c={state=>$s,team=>$team,roster=>$R,launch=>$launch};
    if($observe){
        my $body=eval{read_file("$collab/HANDOFF.md")};my $error=$@;
        my @st=stat("$collab/HANDOFF.md");
        $c->{handoff}=$error?{error=>$error}:{body=>$body,mtime=>(@st?$st[9]:undef)};
        $c->{wall_now}=time();
    }
    return $c;
}
sub required {return MercuryWorkflowModel::required(decision_context(0))}
sub assignment {return MercuryWorkflowModel::assignment(decision_context(0))}
sub all_ready {return MercuryWorkflowModel::all_ready(decision_context(0))}
sub leader {return MercuryWorkflowModel::leader(decision_context(0))}
sub owner {(!$actor || $actor eq leader()) or fail('only the current lead, active agent or Operator may control the task')}
sub authorized {return MercuryWorkflowModel::authorized(decision_context(1))}
sub phase {return MercuryWorkflowModel::phase(decision_context(1))}
sub handoff {return MercuryWorkflowModel::handoff(decision_context(1))}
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
# A pair change never grants authority. Only a subsequent explicit task
# decision may replace the old handoff, through the normal projection journal.
sub resolve_restart {
    my ($task,$status)=@_;
    my $hold=$s->{restart_hold} or return;
    my $before=sha256_hex(read_file("$collab/HANDOFF.md"));
    $before eq $hold->{handoff} or fail('handoff changed after the switch; reconcile the saved checkpoint before continuing');
    for my $field (qw(workflow handoff)) {
        my $digest=$hold->{$field};
        sha256_hex(read_file("$dir/restart-$digest")) eq $digest or fail('restart checkpoint changed');
    }
    my $target=leader();
    my $body="protocol_version: 1\ntask_id: $task\nfrom: operator\nto: $target\nstatus: $status\n".
        "claimed_files: none\nartifacts: state/restart-$hold->{workflow}, state/restart-$hold->{handoff}\n".
        "next: Read the current workflow request. Prior records are context only.\n".
        "updated: ".strftime('%Y-%m-%dT%H:%M:%SZ',gmtime)."\n";
    $s->{projection}={before=>$before,after=>sha256_hex($body),body=>$body};
    delete $s->{restart_hold};
}
sub blocker {return MercuryWorkflowModel::blocker(decision_context(1))}
sub notice {return MercuryWorkflowModel::notice(decision_context(1))}
sub transport_blocks {
    my @blocks;my $live="$collab/state/live";return \@blocks if -l $live;
    for my $a(MercuryRoster::active_ids($R)){
        my $p="$live/delivery-blocked-$a";next unless -f $p && !-l $p && -s "$live/queued-$a-$launch.prompts";
        my $v=eval{read_file($p)};next if $@;chomp $v;my($l,$at,$reason)=split /\t/,$v;
        next unless defined($reason) && $l eq $launch && $at=~/\A\d+\z/ && time()-$at>=0 && time()-$at<15 && $reason=~/\A[a-z-]{1,60}\z/;
        push @blocks,{agent=>$a,reason=>$reason,observed=>0+$at};
    }
    return \@blocks;
}
sub view {my $v=MercuryWorkflowModel::view(decision_context(1));$v->{transport_blocks}=transport_blocks();return $v}
if($cmd eq 'status'){@args==0 or fail('status takes no arguments');print $json->encode(view());exit}
if($cmd eq 'gate'){exit(MercuryWorkflowModel::gate(decision_context(1),@args)?0:1)}
if($cmd eq 'oriented'){exit(MercuryWorkflowModel::oriented(decision_context(0),@args)?0:1)}
if($cmd eq 'received'){exit(MercuryWorkflowModel::received(decision_context(1),@args)?0:1)}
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
        resolve_restart($task,'in-progress');
        $s->{task}={id=>$task,request=>$opts{'--operator-request'},resume_policy=>$policy,status=>'active',launch=>$launch,author=>$actor||'operator'};
        $s->{receipts}={};$s->{receipt_assignments}={};$s->{asked}=1;$s->{continued}=all_ready()?1:0;
    }elsif($cmd eq 'pause' || $cmd eq 'complete'){
        @args==0 or fail('unexpected arguments');owner();$s->{task} or fail('no task');
        $cmd ne 'complete' || !$s->{delivery} || $s->{delivery}{kind} eq 'legacy' || $s->{delivery}{stage} eq 'accepted' or fail('managed review requires workflow accept after its result');
        resolve_restart($s->{task}{id},'done') if $cmd eq 'complete';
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
            $s->{delivery}={id=>$rid,kind=>'legacy',stage=>'pending',from=>agent($h->{from})?$h->{from}:MercuryRoster::peer($R,$actor),to=>$actor,progress_at=>time()};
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
                $target=MercuryRoster::peer($R,$actor);$status='needs-validation';$kind='review';$implementer=$actor;$return_to=$actor;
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
