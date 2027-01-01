# Quiescent agent-change admission. Ordinary workflow state is validated by its
# canonical model; a successful state check alone is not runtime/spawn authority.
package MercuryAdmission;
use strict;
use warnings;
use JSON::PP ();
use Digest::SHA qw(sha256_hex);
use File::Basename qw(dirname);
use Fcntl qw(:DEFAULT :flock :mode O_NOFOLLOW O_NONBLOCK);
use POSIX qw(setsid WNOHANG);
use IO::Select;
use Time::HiRes qw(time sleep clock_gettime CLOCK_MONOTONIC);
require(dirname(__FILE__).'/workflow-model.pl');
require(dirname(__FILE__).'/bootstrap.pl');
require(dirname(__FILE__).'/shutdown-model.pl');
require(dirname(__FILE__).'/plan-state.pl');
sub fail {die "agent change admission: $_[0]\n"}
# One monotonic validation budget covers all component waits, record scans and
# canonical subprocesses while team EX is held. The future controller must start
# this same scope immediately after its EX acquisition, including its own work.
# This is an internal scope, never an environment override. The final callback is
# a short journal commit, not permission for process/model waits under the lock.
our ($deadline,$plan_context);
sub monotonic {clock_gettime(CLOCK_MONOTONIC)}
sub admission_deadline {
    my $end=monotonic()+3;
    return defined($deadline) && $deadline<$end ? $deadline : $end;
}
sub check_budget {
    !defined($deadline) || monotonic()<$deadline or fail(
        'admission-budget-exhausted: '.(defined($plan_context)
          ? "plan-history-budget: inspecting plan $plan_context exceeded the shared budget. Use mercury plan archive --finished for finished plans; if few are eligible, inspect mercury plan validate $plan_context. Unfinished plans cannot be archived."
          : 'validation exceeded its shared time budget; no admission was granted. Inspect the busy state component before retrying.'));
}
sub workflow_quiescent {
    my ($input,$r,$id,$raw,$restart)=@_;
    ref($input) eq 'HASH' && ref($r) eq 'HASH' or fail('missing-workflow-authority');
    my $w=MercuryChange::copy($input);
    MercuryWorkflowModel::check_state($w,$id,$r);
    exists($r->{binding}) && ($w->{launch}//'') eq ($r->{launch_id}//'') or fail('workflow-launch-conflict');
    !$w->{projection} or fail('pending-projection');
    my $d=$w->{delivery};
    my $hold=$w->{task} && $w->{task}{status} ne 'complete';
    !$hold || $restart or fail('unfinished-task');
    if ($hold && $d && $d->{kind} ne 'legacy') {
        $d->{kind} eq 'transfer' && $d->{id} eq sha256_hex($raw)
            or fail('Finish the pending review or reconcile its handoff with the saved pair before changing agents.');
    }
    $hold || !$d || $d->{kind} eq 'legacy' || $d->{stage} eq 'accepted' or fail('unfinished-delivery');
    defined($raw) && !ref($raw) && length($raw)<=2097152 && $raw !~ /[\x00-\x08\x0b-\x1f\x7f]/ or fail('invalid-handoff');
    my %h;
    for(split /\n/,$raw){if(/^([a-z_]+):\s*(.*?)\s*$/){!exists($h{$1}) or fail('duplicate-handoff-field');$h{$1}=$2}}
    if ($hold) {
        !$w->{restart_hold} || $w->{restart_hold}{handoff} eq sha256_hex($raw)
            or fail('Handoff changed after an earlier switch. Reconcile it with the saved pair first.');
        !exists($h{plan_id}) or fail('Finish the plan with the saved pair before changing agents.');
        ($h{protocol_version}//'') eq '1' && MercuryWorkflowModel::token($h{task_id})
            && ($h{status}//'') =~ /\A(?:ready|in-progress|blocked|done|needs-validation|needs-revision)\z/
            && MercuryWorkflowModel::token($h{from}) && MercuryWorkflowModel::token($h{to})
            or fail('invalid-handoff');
        return {hold=>1};
    }
    my $plan=exists($h{plan_id});
    if($plan){
        MercuryPlanState::plan_id($h{plan_id}) && ($h{protocol_version}//'') eq '1'
          && ($h{phase_id}//'') =~ /\A[1-9][0-9]*\z/
          && (!exists($h{phase_generation}) || $h{phase_generation} =~ /\A[1-9][0-9]*\z/) or fail('invalid-plan-handoff');
    }
    # These are the non-actionable plan batons emitted by the actual control
    # writer, or left by the final validator for the walker. They do not complete
    # a workflow task or delivery: the independent quiescence checks above still
    # apply, and the durable plan snapshot below must contain no unfinished work.
    my $control=$plan && ($h{status}//'') =~ /\A(?:complete|aborted)\z/
      && ($h{from}//'') eq 'coordinator' && ($h{to}//'') eq 'Operator' && ($h{task_id}//'') eq $h{plan_id};
    my $result=$plan && ($h{status}//'') eq 'done' && ($h{to}//'') eq 'coordinator' && MercuryRoster::known($r,$h{from});
    (($h{status}//'') eq 'done' || $control) && MercuryWorkflowModel::token($h{task_id}) or fail('unfinished-handoff');
    my $neutral=$h{task_id} eq 'none' && ($h{to}//'') eq 'none' && !exists($h{plan_id});
    if($neutral){
        # mercury_write_clean_handoff names the creating tool, not a participant.
        # Recognize it only for an empty workflow and an unclaimed baseline.
        my $from=$h{from}//'';
        my $baseline=!$w->{task} && !$d && ($h{protocol_version}//'') eq '1'
          && $from =~ /\A(?:add-project|mercury-init|mercurynew)\z/
          && ($h{updated_by}//'') eq $from && exists($h{claimed_files}) && $h{claimed_files} eq ''
          && ($h{task}//'') eq "NO ACTIVE BATON. Follow STARTUP's no-baton instructions and await Operator direction.";
        $baseline || $from eq 'none' || $from eq 'operator' || MercuryRoster::known($r,$from)
          or fail('invalid-neutral-handoff');
    }
    elsif(!$control && !$result){
        MercuryRoster::known($r,$h{to}) && (($h{from}//'') eq 'operator' || MercuryRoster::known($r,$h{from})) or fail('invalid-handoff-owner');
    }
    if($w->{task}){($h{plan_id}||$h{task_id}) eq $w->{task}{id} or fail('handoff-task-conflict')}
    if($d && $d->{kind} ne 'legacy') {
        $w->{task} && $d->{id} eq sha256_hex($raw) or fail('handoff-conflict');
    }
    return {ok=>JSON::PP::true,workflow=>$w,handoff=>\%h,handoff_sha256=>sha256_hex($raw)};
}
# Internal durable-state transaction, not a public change constructor. The caller
# already owns team EX. Component locks stay held through the callback, so the
# eventual controller can close its journal gate before releasing them. Runtime,
# provider qualification and process proof are deliberately NOT supplied by this
# snapshot; a callback must not mistake it for permission to stop or spawn.
sub with_durable_state {
    my ($store,$app,$args,$next,$restart)=@_;
    local $deadline=admission_deadline();
    check_budget();
    MercuryChange::locked($store,1);
    ref($next) eq 'CODE' or fail('internal callback required');
    MercuryChange::keys_exact($args,'seat kind expect_roster_revision operator_request')
      && defined($args->{seat}) && !ref($args->{seat}) && $args->{seat} =~ /\A(?:left|right)\z/
      && defined($args->{kind}) && !ref($args->{kind})
      && MercuryChange::integer($args->{expect_roster_revision})
      && MercuryChange::scalar_text($args->{operator_request},16000) or fail('invalid-request');
    my $app_identity=MercuryChange::identity($app);
    my ($c,$id)=@{$store}{qw(collab id)};
    my ($home)=$c =~ m{\A(/.+)/projects/\Q$id\E\z};defined($home) or fail('invalid-project-location');
    my @inner;my @plans;my $out;
    eval {
        MercuryChange::assert_mutation($store,'change admission');
        push @inner,component_lock($store,"$c/state/workflow.lock");
        MercuryChange::directory($store,"$c/state/live");
        push @inner,component_lock($store,"$c/state/live/shutdown.lock");
        my %files;
        my $project=observe($store,'project.md',\%files);
        (MercuryBootstrap::record_state($c)//'') eq 'ready' or fail('project-not-ready');
        inspect($home,$c,$id,'bash','-c',q{. "$1"; mercury_home_marker_supported "$4" && mercury_project_validate "$2" "$3" "$4"},
            'mercury-admission',"$app/bin/mercury-resolve.sh",$c,$id,$home);
        my $pending="$c/state/".MercuryBootstrap::file();
        !-e $pending && !-l $pending or fail('pending-bootstrap');
        my $traw=observe($store,'state/team.json',\%files);
        my $team=MercuryChange::decode($traw);  # reject duplicates before canonical helpers
        my $r=MercuryChange::decode(inspect($home,$c,$id,$^X,"$app/packaging/team.pl",$c,$id,'roster-peek'));
        my $v=MercuryChange::decode(inspect($home,$c,$id,$^X,"$app/packaging/team.pl",$c,$id,'status'));
        exists($r->{binding}) && exists($team->{roster}) or fail('strict-roster-required');
        ($v->{phase}//'') =~ /\A(?:formed|unassigned)\z/ or fail('active-competition');
        $r->{roster_revision}==$args->{expect_roster_revision} or fail('roster-revision-conflict');
        my $kind=$args->{kind};my $k=$store->{kinds};exists($k->{$kind}) or fail('unknown-kind');
        my $old=$r->{seats}{$args->{seat}};my $stay=$r->{seats}{$args->{seat} eq 'left'?'right':'left'};
        $kind ne $old->{kind} or fail('same-kind');$kind ne $stay->{kind} or fail('duplicate-kind');
        my $wraw=observe($store,'state/workflow.json',\%files);
        my $w=MercuryChange::decode($wraw);
        my $hraw=observe($store,'HANDOFF.md',\%files);
        my $status=workflow_quiescent($w,$r,$id,$hraw,$restart && !length($ENV{MERCURY_AGENT}//''));
        my $hold=$status->{hold} ? {workflow=>sha256_hex($wraw),handoff=>sha256_hex($hraw)} : undef;
        my ($bound,$why)=MercuryBootstrap::bound_target($c,$id);$bound or fail($why);
        my $actor=$ENV{MERCURY_AGENT}//'';
        if(length $actor) {
            my ($ok,$reason)=MercuryRoster::assert_bound($r,{actor=>$actor,seat=>$ENV{MERCURY_SEAT},
                incarnation=>$ENV{MERCURY_INCARNATION},launch=>$ENV{MERCURY_LAUNCH_ID},workflow_launch=>$w->{launch}});
            $ok or fail($reason);
            $actor eq $stay->{participant} or fail('outgoing-caller');
            $v->{work_mode} ne 'single' || $v->{active_agent} eq $actor or fail('standby-caller');
        }
        my $claims=claim_snapshot($store,$r,$old->{participant});
        my $life=lifecycle_snapshot($store,\%files);
        my $plan=plan_snapshot($store,$app,$home,$r,\%files,\@plans);
        # These files/claims can be edited outside Mercury's locks. Recheck before
        # handing the transaction to the controller. Stop/publication must repeat
        # this check; a procedural claim is never an OS-level exclusion guarantee.
        for my $path(sort keys %files) {
            check_budget();
            my %again;observe_optional($store,$path,\%again);
            MercuryChange::same($files{$path},$again{$path}) or fail("changed-evidence: $path");
        }
        MercuryChange::same($plan->{state_names},[names($store,'state/plans',qr/\.state\.tsv\z/)]) or fail('plan-records-changed');
        my $current_claims=claim_snapshot($store,$r,$old->{participant});
        if(!MercuryChange::same($claims,$current_claims)) {
            my %before=map {$_->{path}=>$_} @$claims;my %after=map {$_->{path}=>$_} @$current_claims;
            my %all=(%before,%after);my @changed=grep {!MercuryChange::same($before{$_},$after{$_})} sort keys %all;
            fail('claims-changed: '.join(', ',map {"$_ [file]"} @changed).'. Review these claims with their owners before retrying.');
        }
        MercuryChange::locked($store,1);
        for my $i(0..$#inner) {
            my $path=$i==0?"$c/state/workflow.lock":"$c/state/live/shutdown.lock";
            MercuryChange::safe_path($store,$path);my @a=stat($inner[$i]);my @b=lstat($path);
            @a && @b && S_ISREG($b[2]) && $a[0]==$b[0] && $a[1]==$b[1] or fail('component-lock-identity-changed');
        }
        MercuryChange::same($app_identity,MercuryChange::identity($app)) or fail('source-app-changed');
        my $snapshot={ok=>JSON::PP::true,runtime_verified=>JSON::PP::false,project_id=>$id,
            collaboration=>$store->{identity},source_app=>$app_identity,launch_id=>$r->{launch_id},
            seat=>$args->{seat},original_tuple=>$old,staying_tuple=>$stay,
            target=>{kind=>$kind,participant=>$k->{$kind}{participant}},operator_request=>$args->{operator_request},
            authority=>{roster_revision=>0+$r->{roster_revision},team_revision=>0+$v->{revision},assignment_revision=>0+$v->{assignment_revision},
                mode_revision=>0+$v->{mode_revision},work_mode=>$v->{work_mode},active_agent=>$v->{active_agent},
                lead=>$v->{lead},reviewer=>$v->{reviewer},workflow_revision=>0+$w->{revision}},
            digests=>{team=>sha256_hex($traw),workflow=>MercuryChange::workflow_authority_digest($w,$stay->{participant}),
                handoff=>sha256_hex($hraw),claims=>digest($claims),plan=>digest($plan),lifecycle=>digest($life)},
            claims=>$claims,evidence=>\%files};
        check_budget();
        $out=$next->($snapshot,$hold);1;
    } or do {
        my $e=$@;my $cleanup='';eval {release_plans(\@plans);1} or $cleanup=$@;
        die $e.($cleanup ne ''?"cleanup: $cleanup":'');
    };
    release_plans(\@plans);return $out;
}
sub digest {sha256_hex(JSON::PP->new->utf8->canonical->encode($_[0]))}
sub component_lock {
    my ($store,$path)=@_;check_budget();MercuryChange::safe_path($store,$path);
    sysopen(my $h,$path,O_RDWR|O_CREAT|O_NOFOLLOW|O_NONBLOCK,0600) or fail('component-lock-unavailable');
    my @s=stat($h);@s && S_ISREG($s[2]) && $s[4]==$< or fail('unsafe-component-lock');
    my $end=monotonic()+2;
    until(flock($h,LOCK_EX|LOCK_NB)){check_budget();monotonic()<$end or fail('component-lock-busy');sleep .02}
    check_budget();return $h;
}
sub observe {
    my ($store,$relative,$files)=@_;check_budget();my $p="$store->{collab}/$relative";
    MercuryChange::safe_path($store,$p);
    my @a=lstat($p);my $raw=MercuryChange::read_file($store,$p);my @b=lstat($p);
    @a && @b && join(',',@a[0,1,2,4,7,9,10]) eq join(',',@b[0,1,2,4,7,9,10]) or fail("changed-evidence: $relative");
    $files->{$relative}={device=>0+$b[0],inode=>0+$b[1],mode=>0+$b[2],size=>0+$b[7],sha256=>sha256_hex($raw)};
    check_budget();
    return $raw;
}
sub observe_optional {
    my ($store,$relative,$files)=@_;check_budget();my $p="$store->{collab}/$relative";MercuryChange::safe_path($store,$p);
    if(!-e $p && !-l $p){$files->{$relative}=undef;return undef}
    return observe($store,$relative,$files);
}
sub names {
    my ($store,$relative,$pattern)=@_;check_budget();my $p="$store->{collab}/$relative";MercuryChange::safe_path($store,$p);
    return () unless -e $p;
    -d $p or fail("invalid-directory: $relative");
    opendir(my $d,$p) or fail("unreadable-directory: $relative");my @n;
    while(defined(my $name=readdir($d))){
        check_budget();next unless $name =~ /$pattern/;push @n,$name;
        if($relative eq 'state/plans'){@n<=16 or fail('plan-working-set-limit: more than 16 retained plan state records. Run mercury plan archive --finished; unfinished plans must be resolved and cannot be archived.')}
        else{@n<=256 or fail("too-many-records: $relative")}
    }
    closedir $d;check_budget();return sort @n;
}
sub claim_snapshot {
    my ($store,$r,$outgoing)=@_;my @result;
    for my $name(names($store,'locks',qr/\.lock\.md\z/)) {
        check_budget();
        my $field='file';
        eval {
            my %files;my $raw=observe($store,"locks/$name",\%files);my %h;
            $field='header';my $line=0;
            for(split /\n/,$raw) {
                ++$line;
                next if !%h && $_ eq '---';last if /^\s*$/ || $_ eq '---';
                /\A([a-z_]+):\s*(.*?)\s*\z/ or fail("invalid-claim-header: line $line");
                my ($key,$value)=($1,$2);!exists($h{$key}) or fail("invalid-claim-header: duplicate $key on line $line");$h{$key}=$value;
            }
            $field='protocol_version';($h{protocol_version}//'') eq '1' or fail('invalid-claim: expected 1');
            $field='task_id';MercuryWorkflowModel::token($h{task_id}) or fail('invalid-claim: expected task token');
            $field='owner';MercuryRoster::known($r,$h{owner}) or fail('invalid-claim: expected known participant');
            $field='repo';MercuryChange::scalar_text($h{repo},4096) && $h{repo} =~ m{\A/} or fail('invalid-claim: expected absolute repository path');
            $field='reason';MercuryChange::scalar_text($h{reason},4000) or fail('invalid-claim: expected nonempty reason');
            for(qw(created expires)){$field=$_;defined($h{$_}) && $h{$_} =~ /\A\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)\z/ or fail('invalid-claim-time: expected ISO timestamp')}
            $field='claims';
            defined($h{claims}) && $h{claims} =~ /\A\[\s*(.+?)\s*\]\z/ or fail('invalid-claim-paths: expected nonempty inline list');
            my $inner=$1;my @paths;
            if($inner =~ /\A"/){my $v=eval{JSON::PP->new->decode($h{claims})};ref($v) eq 'ARRAY' or fail('invalid-claim-paths: malformed quoted list');@paths=@$v}
            else{@paths=map{s/^\s+|\s+$//gr}split /,/,$inner}
            @paths or fail('invalid-claim-paths: empty list');
            for(@paths){MercuryChange::scalar_text($_,4096) && !m{\A/|(?:\A|/)\.\.(?:/|\z)} or fail('invalid-claim-paths: expected repository-relative paths without traversal')}
            $field='owner';$h{owner} ne $outgoing or fail('outgoing-claim: expiry does not release it');
            push @result,{path=>"locks/$name",owner=>$h{owner},%{$files{"locks/$name"}}};1;
        } or do {
            my $e=$@;$e =~ s/\s+\z//;$e =~ s/\Aagent change(?: admission)?: //;
            fail("locks/$name [$field]: $e. Have the claim owner correct this field, or move the claim out of locks/ after releasing it.");
        };
    }
    return \@result;
}
sub lifecycle_snapshot {
    my ($store,$files)=@_;my $raw=observe_optional($store,'state/live/shutdown.json',$files);
    return undef unless defined $raw;my $s=MercuryChange::decode($raw);
    my $k=$store->{kinds};my $why=MercuryShutdownModel::quiescence($s,$store->{id},$store->{collab},[$k->{claude}{participant},$k->{codex}{participant}]);
    fail($why) if defined $why;
    return $files->{'state/live/shutdown.json'};
}
sub plan_snapshot {
    my ($store,$app,$home,$r,$files,$locks)=@_;my ($c,$id)=@{$store}{qw(collab id)};
    my $active=observe_optional($store,'state/active-plan',$files);
    if(defined $active){$active =~ s/\s+\z//;plan_id($active) or fail('invalid-plan-pointer')}
    my @state_names=names($store,'state/plans',qr/\.state\.tsv\z/);
    my %ids=map {s/\.state\.tsv\z//r=>1} @state_names;
    $ids{$active}=1 if defined $active;my %evidence;
    for my $pid(sort keys %ids) {
        local $plan_context=$pid;check_budget();
        plan_id($pid) or fail('invalid-plan-id');my $lp="$c/state/plans/$pid.lock";
        MercuryChange::safe_path($store,$lp);MercuryChange::directory($store,"$c/state/plans");
        # Never reclaim a plan lock while holding team EX. An old walker might
        # hold it while waiting on team; bounded refusal avoids that inversion.
        mkdir($lp,0700) or fail('plan-lock-busy');my @ls=lstat($lp);push @$locks,[$lp,$ls[0],$ls[1]];
        my $raw=observe($store,"state/plans/$pid.state.tsv",$files);
        observe($store,"plans/$pid.md",$files);
        my $parsed=MercuryPlanState::parse($raw,$pid,sub {MercuryRoster::known($r,$_[0])},\&check_budget);
        my $valid=inspect($home,$c,$id,'bash',"$app/bin/mercury-plan",'validate',$pid);
        $valid =~ /PLAN_VALID plan_id=\Q$pid\E phases=([1-9][0-9]*) autonomy=(?:on|off)/ or fail('invalid-plan-spec');
        MercuryPlanState::terminal($parsed,$1,$pid);
        $evidence{$pid}={state=>$files->{"state/plans/$pid.state.tsv"},spec=>$files->{"plans/$pid.md"}};
    }
    return {active=>defined($active)?$files->{'state/active-plan'}:undef,plans=>\%evidence,state_names=>\@state_names};
}
sub plan_id {MercuryPlanState::plan_id($_[0])}
sub release_plans {
    my ($locks)=@_;my @errors;
    for my $x(reverse @$locks){my @s=lstat($x->[0]);
        if(!(@s && S_ISDIR($s[2]) && $s[0]==$x->[1] && $s[1]==$x->[2])){push @errors,"plan-lock-identity-changed: $x->[0]";next}
        rmdir($x->[0]) or push @errors,"cannot-release-plan-lock: $x->[0] ($!)";
    }
    @$locks=();fail(join('; ',@errors)) if @errors;
}
# Bounded read-only canonical helper, no provider probes or inherited user hooks.
# Each child owns a fresh process group so timeout cleanup cannot touch a session.
sub inspect {
    my ($home,$collab,$id,@cmd)=@_;
    check_budget();my $end=monotonic()+3;
    $end=$deadline if defined($deadline) && $deadline<$end;
    pipe(my $read,my $write) or fail('inspection-pipe');my $pid=fork();defined($pid) or fail('inspection-fork');
    if(!$pid){setsid();close $read;open STDIN,'<','/dev/null';open STDOUT,'>&',$write;open STDERR,'>&',$write;close $write;
        %ENV=(PATH=>'/usr/bin:/bin',HOME=>$ENV{HOME}//'/nonexistent',LC_ALL=>'C',MERCURY_HOME=>$home,MERCURY_COLLAB=>$collab,MERCURY_PROJECT_ID=>$id);
        exec {$cmd[0]} @cmd or POSIX::_exit(127)}
    close $write;my $sel=IO::Select->new($read);my ($raw,$rc,$eof)=('',undef,0);
    while(monotonic()<$end){
        if(!$eof && $sel->can_read(.02)){my $n=sysread($read,my $b,8192);last unless defined($n);if($n){$raw.=$b;last if length($raw)>2097152}else{$eof=1}}
        if(!defined($rc) && waitpid($pid,WNOHANG)==$pid){$rc=$?}last if defined($rc) && $eof;sleep .01 if $eof;
    }
    if(!defined($rc) || !$eof){
        # A nearly exhausted aggregate budget may expire before child setsid.
        # Signal the unreaped direct child too; its pid cannot have been reused.
        kill 'TERM',-$pid;kill 'TERM',$pid unless defined $rc;sleep .02;
        kill 'KILL',-$pid;kill 'KILL',$pid unless defined $rc;
        waitpid($pid,0) unless defined $rc;close $read;
        check_budget();fail('inspection-timeout-or-oversize');
    }
    close $read;check_budget();$rc==0 or fail("canonical inspection refused: $raw");return $raw;
}
1;
