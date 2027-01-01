# Shared canonical workflow-state validation, extracted without changing membership rules.
package MercuryWorkflowModel;
use strict;
use warnings;
use Digest::SHA qw(sha256_hex);
use File::Basename ();
require(File::Basename::dirname(__FILE__).'/roster.pl');
sub fail {die "mercury workflow: $_[0]\n"}
sub text {defined($_[0]) && !ref($_[0]) && $_[0] =~ /\S/ && length($_[0])<16001 && $_[0] !~ /[\x00-\x08\x0b-\x1f\x7f]/}
sub token {defined($_[0]) && !ref($_[0]) && $_[0] =~ /\A[A-Za-z0-9][A-Za-z0-9._:-]{0,199}\z/}
# Preserve the existing field grammar without marking decoded numbers as text.
sub matches {my ($value,$pattern)=@_;defined($value) && $value =~ $pattern}
sub check_state {
    my ($s,$id,$R)=@_;
    my $agent=sub {defined($_[0]) && !ref($_[0]) && $R && MercuryRoster::active($R,$_[0])};
    my $known=sub {defined($_[0]) && !ref($_[0]) && $R && MercuryRoster::known($R,$_[0])};
    ($s->{protocol_version}//0)==1 && ($s->{project_id}//'') eq $id && matches($s->{revision},qr/\A\d+\z/) &&
     defined($s->{launch}) && !ref($s->{launch}) && ref($s->{ready}) eq 'HASH' && ref($s->{receipts}) eq 'HASH' &&
     matches($s->{asked},qr/\A[01]\z/) && matches($s->{continued},qr/\A[01]\z/) && defined($s->{standing_lead}) &&
     ($s->{standing_lead} eq 'unassigned' || $agent->($s->{standing_lead})) or fail('invalid workflow state');
    for my $a(keys %{$s->{ready}}){$agent->($a) && defined($s->{ready}{$a}) && $s->{ready}{$a}=~/\A[a-f0-9]{64}\z/ or fail('invalid readiness')}
    for my $a(keys %{$s->{receipts}}){$known->($a) && !ref($s->{receipts}{$a}) && $s->{receipts}{$a}=~/\A[a-f0-9]{64}\z/ or fail('invalid receipt')}
    $s->{receipt_assignments}//={};
    ref($s->{receipt_assignments}) eq 'HASH' or fail('invalid receipt assignments');
    for my $a(keys %{$s->{receipt_assignments}}){$known->($a) && ($s->{receipt_assignments}{$a}//'')=~/\A[a-f0-9]{64}\z/ or fail('invalid receipt assignment')}
    if(my $d=$s->{delivery}){
        # An accepted (terminal) delivery is retained evidence (known ids); any other stage is live (active ids).
        my $member=(ref($d) eq 'HASH' && ($d->{stage}//'') eq 'accepted')?$known:$agent;
        ref($d) eq 'HASH' && ($d->{id}//'')=~/\A[a-f0-9]{64}\z/ && $member->($d->{to}) && $member->($d->{from}) &&
        ($d->{kind}//'')=~/\A(?:review|result|transfer|legacy)\z/ && ($d->{stage}//'')=~/\A(?:pending|acknowledged|working|accepted)\z/ &&
        matches($d->{progress_at},qr/\A\d+\z/) or fail('invalid delivery record');
        if($d->{kind} eq 'review' || $d->{kind} eq 'result'){
            $member->($d->{implementer}) && $member->($d->{return_to}) or fail('invalid review ownership');
            $d->{kind} ne 'review' || $d->{to} ne $d->{implementer} or fail('self review is invalid');
        }
    }
    if(exists $s->{sequence}){!ref($s->{sequence}) && matches($s->{sequence},qr/\A\d{1,12}\z/) or fail('invalid handoff sequence')}
    if(my $last=$s->{last_transition}){ref($last) eq 'HASH' && $known->($last->{actor}) && ($last->{command}//'')=~/\A(?:review|return|transfer|accept)\z/ &&
        ref($last->{options}) eq 'HASH' && ($last->{before}//'')=~/\A[a-f0-9]{64}\z/ && ($last->{after}//'')=~/\A[a-f0-9]{64}\z/ or fail('invalid transition receipt')}
    if(my $p=$s->{projection}){ref($p) eq 'HASH' && ($p->{before}//'')=~/\A[a-f0-9]{64}\z/ && ($p->{after}//'')=~/\A[a-f0-9]{64}\z/ &&
        defined($p->{body}) && !ref($p->{body}) && length($p->{body})<=2097152 && sha256_hex($p->{body}) eq $p->{after} or fail('invalid handoff projection')}
    if(defined $s->{task}){my $t=$s->{task};ref($t) eq 'HASH' && token($t->{id}) && text($t->{request}) && token($t->{launch}) &&
     ($t->{status}//'')=~/\A(?:active|paused|complete)\z/ && ($t->{resume_policy}//'')=~/\A(?:ask|automatic)\z/ or fail('invalid task authorization');
     # The task author (written by start: the bound participant or 'operator') follows the task's lifecycle:
     # a live (active/paused) task needs an ACTIVE author, a complete one may keep a KNOWN retired author. Every
     # shipped writer records it, so a missing author is invalid (no legacy form to accept).
     # A stopped restart keeps the historic author while work is held.
     my $hold=$s->{restart_hold};
     if ($hold) {
         ref($hold) eq 'HASH' && $t->{status} eq 'paused' && $t->{resume_policy} eq 'ask' &&
           !$s->{delivery} && !$s->{projection} &&
           !grep { !matches($hold->{$_},qr/\A[a-f0-9]{64}\z/) } qw(workflow handoff)
           or fail('invalid restart checkpoint');
     }
     my $au=$t->{author};
     defined($au) && !ref($au) && ($au eq 'operator' || ($t->{status} eq 'complete' || $hold ? $known->($au) : $agent->($au))) or fail('invalid task author')}
}
# Derivations consume current validated state, team projection, roster and launch.
# HANDOFF is an observation: {body => original bytes, mtime => observed wall time}
# or {error => captured read failure}. Parse lazily so unrelated decisions keep
# their old short circuits. wall_now is supplied by the caller, never read here.
# These results are not locks, authority receipts or input admission.
sub _agent {my ($c,$a)=@_;defined($a) && !ref($a) && MercuryRoster::active($c->{roster},$a)}
sub required {
    my ($c)=@_;my ($team,$R)=@{$c}{qw(team roster)};return $team->{work_mode} eq 'single'?($team->{active_agent}):MercuryRoster::active_ids($R)}
sub assignment {
    my ($c)=@_;my ($team)=@{$c}{qw(team)};
    # Submissions and scores change revision without changing operational roles.
    return sha256_hex(join('|',map {$team->{$_}//''} qw(work_mode active_agent lead reviewer mode_revision assignment_revision)));
}
sub all_ready {
    my ($c)=@_;my ($s,$launch)=@{$c}{qw(state launch)};return 0 unless $s->{launch} eq $launch;for my $a(required($c)){return 0 unless ($s->{ready}{$a}//'') eq assignment($c)}return 1}
sub leader {
    my ($c)=@_;my ($s,$team,$R)=@{$c}{qw(state team roster)};return $team->{active_agent} if $team->{work_mode} eq 'single';return $team->{lead} if _agent($c,$team->{lead});return $s->{standing_lead} if _agent($c,$s->{standing_lead});return $R->{seats}{left}{participant}}
sub authorized {
    my ($c)=@_;my ($s,$launch)=@{$c}{qw(state launch)};
    return 0 unless all_ready($c);my $t=$s->{task};return 0 unless $t && $t->{status} eq 'active';
    if($t->{launch} ne $launch && $t->{resume_policy} eq 'automatic'){
        my($h)=handoff($c);
        return 0 if ($h->{plan_id}||$h->{task_id}||'') eq $t->{id} &&
            (($h->{status}//'') eq 'blocked' || ($h->{status}//'') eq 'done' && !$h->{plan_id});
    }
    return $t->{launch} eq $launch || $t->{resume_policy} eq 'automatic';
}
sub phase {
    my ($c)=@_;my ($s)=@{$c}{qw(state)};return 'loading' unless all_ready($c);return 'active' if authorized($c);return $s->{asked}?'waiting-user':'ask-user'}
sub handoff {
    my ($c)=@_;
    my $o=$c->{handoff};
    die $o->{error} if exists $o->{error};
    my $body=$o->{body};my %h;
    for(split /\n/,$body){if(/^([a-z_]+):\s*(.*?)\s*$/){fail('duplicate handoff field') if exists $h{$1};$h{$1}=$2}}
    return(\%h,sha256_hex($body));
}
sub blocker {
    my ($c)=@_;my ($s,$launch)=@{$c}{qw(state launch)};
    if(my $p=$s->{projection}){
        my $rid=eval{(handoff($c))[1]}//'';
        return {code=>($rid eq $p->{before} || $rid eq $p->{after})?'handoff-publication-pending':'handoff-conflict',
                detail=>'Pending handoff publication; coordinator will retry without overwriting external edits'};
    }
    if(!all_ready($c)){
        my @missing=grep{$s->{launch} ne $launch || ($s->{ready}{$_}//'') ne assignment($c)} required($c);
        return {code=>'assignment-unacknowledged',agents=>\@missing,detail=>'Waiting for assignment acknowledgement: '.join(', ',@missing)};
    }
    return undef if $s->{task} && $s->{task}{status} eq 'complete';
    return {code=>'task-not-authorized',detail=>'Waiting for the Operator task or resume instruction'} unless authorized($c);
    my($h,$rid)=eval{handoff($c)};return {code=>'handoff-invalid',detail=>'Cannot read a valid HANDOFF.md'} if $@;
    return {code=>'task-mismatch',detail=>'HANDOFF task does not match the authorized task'} if ($h->{plan_id}||$h->{task_id}||'') ne $s->{task}{id};
    return {code=>'task-completion-unrecorded',detail=>'HANDOFF says done; lead must record task completion (review results use workflow return)'} if ($h->{status}//'') eq 'done' && !$h->{plan_id};
    return {code=>'task-blocked',detail=>$h->{blocked_reason}||'Task explicitly blocked'} if ($h->{status}//'') eq 'blocked';
    if(my $d=$s->{delivery}){
        return {code=>'handoff-conflict',detail=>'HANDOFF changed outside its managed transition; reconcile ownership before continuing'} if $d->{kind} ne 'legacy' && $d->{id} ne $rid;
        if($d->{id} eq $rid && $d->{stage}=~/\A(?:acknowledged|working)\z/ &&
           ($s->{receipts}{$d->{to}}//'') eq $rid && ($s->{receipt_assignments}{$d->{to}}//'') eq assignment($c)){
            my $limit=$d->{stage} eq 'acknowledged'?120:1800;
            return {code=>'progress-stalled',agent=>$d->{to},detail=>'No checkpoint progress from '.$d->{to}.'; recovery is limited to the existing task'} if $c->{wall_now}-$d->{progress_at}>=$limit;
        }
    }
    # Legacy owners may mark in-progress before a receipt existed, or update its
    # bytes after receipt. Keep that path observable until they adopt progress.
    if(($h->{status}//'') eq 'in-progress' && _agent($c,$h->{to}) &&
       (!$s->{delivery} || $s->{delivery}{kind} eq 'legacy' && $s->{delivery}{id} ne $rid)){
        my $mtime=$c->{handoff}{mtime};
        return {code=>'progress-stalled',agent=>$h->{to},detail=>'Legacy in-progress handoff has no recent checkpoint from '.$h->{to}} if defined($mtime) && $c->{wall_now}-$mtime>=1800;
    }
    return undef;
}
sub notice {
    my ($c)=@_;my ($s,$team)=@{$c}{qw(state team)};
    return {kind=>'ask',agent=>leader($c)} if phase($c) eq 'ask-user';
    if(authorized($c)){
        my $b=blocker($c);
        return {kind=>'recovery',agent=>$b->{agent}} if $b && $b->{code} eq 'progress-stalled';
        return undef if $b;
        my $d=$s->{delivery};
        return {kind=>'ownership',agent=>$d->{to}} if $team->{work_mode} eq 'single' && $d && $d->{kind} eq 'transfer' && $d->{stage} eq 'pending' && $d->{to} eq $team->{active_agent};
    }
    if(authorized($c) && !$s->{continued}){
        my($h)=handoff($c);my $who=leader($c);
        if(($h->{plan_id}||$h->{task_id}||'') eq $s->{task}{id}){
            # Actionable handoffs use their own acknowledged delivery, including reviews.
            return undef if $team->{work_mode} ne 'single' && ($h->{status}//'')=~/\A(?:ready|needs-validation|needs-revision)\z/;
            $who=$h->{to} if ($h->{status}//'') eq 'in-progress' && _agent($c,$h->{to});
        }
        $who=$team->{active_agent} if $team->{work_mode} eq 'single';
        return {kind=>'continue',agent=>$who};
    }
    return undef;
}
sub view {
    my ($c)=@_;my ($s,$team)=@{$c}{qw(state team)};
    my $v={ %$s,phase=>phase($c),questioner=>leader($c),notice=>notice($c),blocker=>blocker($c),assignment_id=>assignment($c),required_agents=>[required($c)],team_revision=>$team->{revision},request_id=>eval{(handoff($c))[1]}//'' };
    if(my $d=$s->{delivery}){
        $v->{delivery}={%$d};
        $v->{delivery}{stage}='pending' if $d->{stage}=~/\A(?:acknowledged|working)\z/ &&
            (($s->{receipts}{$d->{to}}//'') ne $d->{id} || ($s->{receipt_assignments}{$d->{to}}//'') ne assignment($c));
    }
    return $v;
}
sub gate {
    my ($c,@tasks)=@_;my $s=$c->{state};
    @tasks<=1 or fail('gate takes at most one task');my $conflict=0;
    if(my $d=$s->{delivery}){$conflict=1 if $d->{kind} ne 'legacy' && $d->{stage} ne 'accepted' && $d->{id} ne (eval{(handoff($c))[1]}//'')}
    return authorized($c) && !$s->{projection} && !$conflict && (!@tasks || $s->{task}{id} eq $tasks[0])?1:0;
}
sub oriented {
    my ($c,@agents)=@_;my $s=$c->{state};
    @agents==1 && _agent($c,$agents[0]) or fail('oriented requires an agent');
    return $s->{launch} eq $c->{launch} && ($s->{ready}{$agents[0]}//'') eq assignment($c)?1:0;
}
sub received {
    my ($c,@agents)=@_;my $s=$c->{state};
    @agents==1 && _agent($c,$agents[0]) or fail('received requires an agent');
    my($h,$rid)=handoff($c);
    return authorized($c) && !$s->{projection} && ($h->{to}//'') eq $agents[0] && ($s->{receipts}{$agents[0]}//'') eq $rid && ($s->{receipt_assignments}{$agents[0]}//'') eq assignment($c)?1:0;
}
1;
