#!/usr/bin/env perl
# Explicit, lossless archival of terminal current state. Never run by admission.
package MercuryPlanArchive;
use strict;
use warnings;
no warnings 'once';
use File::Basename qw(dirname);
use Cwd qw(abs_path);
use Fcntl qw(:DEFAULT :mode O_NOFOLLOW O_NONBLOCK);
use IO::Handle ();
use JSON::PP ();
use Digest::SHA qw(sha256_hex);
require(dirname(__FILE__).'/plan-history.pl');
require(dirname(__FILE__).'/agent-admission.pl');
my $JSON=JSON::PP->new->utf8->canonical->pretty;
sub fail {die "plan archive: $_[0]\n"}
sub observation {
    my ($s,$path,$files)=@_;return MercuryAdmission::observe_optional($s,$path,$files);
}
sub required {
    my ($s,$path,$files)=@_;my $raw=observation($s,$path,$files);defined($raw) or fail("missing current evidence: $path");return $raw;
}
sub handoff {
    my ($raw)=@_;defined($raw) && $raw !~ /[\x00-\x08\x0b-\x1f\x7f]/ or fail('invalid handoff');my %h;
    for(split /\n/,$raw){if(/^([a-z_]+):\s*(.*?)\s*$/){!exists($h{$1}) or fail('duplicate handoff field');$h{$1}=$2}}
    MercuryWorkflowModel::token($h{task_id}) && ($h{status}//'') =~ /\A(?:ready|in-progress|needs-validation|blocked|needs-revision|done|complete|aborted)\z/ or fail('invalid handoff authority');
    !exists($h{plan_id}) || MercuryPlanState::plan_id($h{plan_id}) or fail('invalid handoff plan id');
    return \%h;
}
sub authority {
    my ($s,$app,$home,$pid,$files,$dry)=@_;my ($c,$id)=@{$s}{qw(collab id)};
    required($s,'project.md',$files);(MercuryBootstrap::record_state($c)//'') eq 'ready' or fail('project-not-ready');
    MercuryAdmission::inspect($home,$c,$id,'bash','-c',q{. "$1"; mercury_home_marker_supported "$4" && mercury_project_validate "$2" "$3" "$4"},
      'mercury-archive',"$app/bin/mercury-resolve.sh",$c,$id,$home);
    my $pending='state/'.MercuryBootstrap::file();!defined(observation($s,$pending,$files)) or fail('pending-bootstrap');
    my $team_raw=observation($s,'state/team.json',$files);MercuryChange::decode($team_raw) if defined $team_raw;
    my $r=MercuryChange::decode(MercuryAdmission::inspect($home,$c,$id,$^X,"$app/packaging/team.pl",$c,$id,'roster-peek'));
    my $v=MercuryChange::decode(MercuryAdmission::inspect($home,$c,$id,$^X,"$app/packaging/team.pl",$c,$id,'status'));
    ($v->{phase}//'') =~ /\A(?:formed|unassigned)\z/ or fail('active-competition');
    my $wr=observation($s,'state/workflow.json',$files);my $w;
    if(defined($wr)){$w=MercuryChange::decode($wr);MercuryWorkflowModel::check_state($w,$id,$r)}
    !exists($r->{binding}) || $w && ($w->{launch}//'') eq ($r->{launch_id}//'') or fail('workflow-launch-conflict');
    my ($ok,$why)=MercuryBootstrap::bound_target($c,$id);$ok or fail($why);
    my $actor=$ENV{MERCURY_AGENT}//'';my $actor_record={participant=>'operator',seat=>'operator',incarnation=>0,launch=>$w?$w->{launch}:''};
    if(length $actor){
        ($ok,$why)=MercuryRoster::assert_bound($r,{actor=>$actor,seat=>$ENV{MERCURY_SEAT},incarnation=>$ENV{MERCURY_INCARNATION},launch=>$ENV{MERCURY_LAUNCH_ID},workflow_launch=>$w?$w->{launch}:undef});
        $ok or fail("binding refused: $why");
        ($v->{work_mode}//'dual') ne 'single' || ($v->{active_agent}//'') eq $actor or fail('standby-caller');
        my ($seat)=grep {$r->{seats}{$_}{participant} eq $actor} qw(left right);
        $actor_record={participant=>$actor,seat=>$seat,incarnation=>0+$r->{seats}{$seat}{incarnation},launch=>$r->{launch_id}//''};
    }
    my $hr=required($s,'HANDOFF.md',$files);my $h=handoff($hr);
    if(MercuryAdmission::lifecycle_snapshot($s,$files)){
        my $life=MercuryChange::decode(required($s,'state/live/shutdown.json',$files));
        $life->{phase} ne 'incomplete' or fail('failed-lifecycle: inspect the incomplete save/exit before archiving plans');
    }
    if($dry){
        my $jr=observation($s,'state/agent-change.json',$files);
        if(defined $jr){my $j=MercuryChange::validate($s,MercuryChange::decode($jr));MercuryChange::terminal($j) or fail('agent change is open')}
    }
    return ($r,$actor_record,$w,$h);
}
sub workflow_free {
    my ($pid,$w,$h)=@_;
    my $same=($h->{plan_id}//'') eq $pid || $h->{task_id} eq $pid;
    !$same || $h->{status} =~ /\A(?:done|complete|aborted)\z/ or fail("same-plan-baton: finish or explicitly cancel plan $pid through workflow before archiving");
    if($w){
        my $same_task=$w->{task} && $w->{task}{id} eq $pid;
        !$same_task || $w->{task}{status} eq 'complete' or fail("same-plan-task: finish or explicitly cancel plan $pid before archiving");
        !($same_task || $same) || !$w->{delivery} || $w->{delivery}{stage} eq 'accepted' or fail('same-plan-delivery');
        if(my $p=$w->{projection}){my $ph=handoff($p->{body});
            !($same_task || $same || ($ph->{plan_id}//'') eq $pid || $ph->{task_id} eq $pid) or fail('same-plan-pending-projection');
        }
    }
    return 1;
}
sub recheck {
    my ($s,$files)=@_;
    for my $p(sort keys %$files){my %now;observation($s,$p,\%now);MercuryChange::same($files->{$p},$now{$p}) or fail("changed-evidence: $p")}
}
sub write_copy {
    my ($s,$path,$raw)=@_;MercuryChange::safe_path($s,$path);
    sysopen(my $h,$path,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_NONBLOCK,0600) or fail("cannot create archive copy: $!");
    binmode $h;print {$h} $raw or fail('cannot write archive copy');$h->flush && $h->sync or fail('cannot sync archive copy');
    close($h) or fail('cannot close archive copy');
}
sub new_id {
    sysopen(my $h,'/dev/urandom',O_RDONLY) or fail('cannot read archive randomness');
    read($h,my $raw,16)==16 or fail('cannot read archive randomness');close $h;return unpack('H*',$raw);
}
sub archive_one {
    my ($c,$id,$app,$home,$k,$pid,$dry,$starting)=@_;
    MercuryPlanState::plan_id($pid) or fail('invalid plan id');
    $id=MercuryProjectFormat::assert_project({collab=>$c,project_id=>$id});
    my $probe={collab=>$c,id=>$id,kinds=>$k};MercuryChange::identity($c);
    my $source="state/plans/$pid.state.tsv";
    MercuryPlanHistory::exists_path($probe,"$c/$source") or fail("no current state: $pid; inspect mercury plan history $pid");
    my $s=$dry?$probe:MercuryChange::open_store($c,$id,$k,'exclusive');
    local $MercuryAdmission::deadline=MercuryAdmission::admission_deadline();
    local $MercuryAdmission::plan_context=$pid;
    my (@locks,$life,$bundle,$pointer_removed,$renamed);my $out;
    eval {
        MercuryAdmission::check_budget();
        MercuryProjectFormat::assert_project({collab=>$c,project_id=>$id});
        MercuryAdmission::check_budget();
        MercuryChange::assert_mutation($s,'plan archive') unless $dry;
        if(!$dry){
            MercuryChange::directory($s,"$c/state/live");
            $life=MercuryAdmission::component_lock($s,"$c/state/live/shutdown.lock");
        }
        my $lp="$c/state/plans/$pid.lock";MercuryChange::safe_path($s,$lp);
        my $busy="plan-lock-busy: $lp. Let a live operation finish. If it persists after Mercury is stopped, inspect and remove only a confirmed stale empty lock before retrying.";
        if($dry){!-e $lp or fail($busy)}
        else{mkdir($lp,0700) or fail($busy);my @st=lstat($lp);push @locks,[$lp,$st[0],$st[1]]}
        my %files;my ($r,$actor,$w,$h)=authority($s,$app,$home,$pid,\%files,$dry);
        my $raw=required($s,$source,\%files);
        !defined($starting) || MercuryChange::same($starting,$files{$source}) or fail("starting-state-changed: $pid; new state left alone");
        my $spec=required($s,"plans/$pid.md",\%files);
        my $parsed=MercuryPlanState::parse($raw,$pid,sub {MercuryRoster::known($r,$_[0])},\&MercuryAdmission::check_budget);
        $parsed->{status} =~ /\A(?:complete|aborted)\z/ or fail("unfinished-plan: $pid");
        workflow_free($pid,$w,$h);
        my $valid=MercuryAdmission::inspect($home,$c,$id,'bash',"$app/bin/mercury-plan",'validate',$pid);
        $valid =~ /PLAN_VALID plan_id=\Q$pid\E phases=([1-9][0-9]*) autonomy=(?:on|off)/ or fail('invalid-plan-spec');
        my $terminal=MercuryPlanState::terminal($parsed,$1,$pid);
        my $active=observation($s,'state/active-plan',\%files);
        if(defined $active){$active =~ s/\s+\z//;MercuryPlanState::plan_id($active) or fail('invalid active-plan pointer')}
        # Old incomplete attempts remain readable in history. A valid index is
        # required when one exists, but an unindexed preparation may be retried
        # explicitly: the current state is still the sole source of new bytes.
        my $dir="$c/state/plan-archive/$pid";my $old;
        if(MercuryPlanHistory::exists_path($s,"$dir/latest.json")){$old=MercuryPlanHistory::read_index($s,$pid)}
        my $prior=$old?$old->{prior_committed}:undef;
        if($old){
            my $last=MercuryPlanHistory::receipt($s,$pid,$old->{last_attempt});$prior=$old->{last_attempt} if $last->{committed};
            if(defined($prior)){MercuryPlanHistory::receipt($s,$pid,$prior)->{committed} or fail('prior archive is not committed')}
        }
        recheck($s,\%files);
        if($dry){$out="PLAN_ARCHIVE eligible id=$pid status=$terminal (observation only; real run rechecks under locks)\n"}
        else{
            my $app_identity=MercuryChange::identity($app);my $a=new_id();$bundle="$dir/$a";
            MercuryChange::directory($s,"$c/state/plan-archive");MercuryChange::directory($s,$dir);
            # Fresh id plus O_EXCL copies, never overwrite a prior attempt.
            mkdir($bundle,0700) or fail('archive id collision');MercuryChange::sync_path($s,$dir);
            write_copy($s,"$bundle/state.tsv",$raw);write_copy($s,"$bundle/spec.md",$spec);
            MercuryChange::sync_path($s,$bundle);
            # ARCHIVE_COPIES
            my $receipt={schema=>1,project_id=>$id,plan_id=>$pid,archive_id=>$a,prepared_at=>0+time(),status=>$terminal,
              state=>{sha256=>sha256_hex($raw),size=>length($raw)},spec=>{sha256=>sha256_hex($spec),size=>length($spec)},
              provenance=>{collaboration=>$s->{identity},source_app=>$app_identity,state_path=>$source,spec_path=>"plans/$pid.md",
                state_identity=>$files{$source},spec_identity=>$files{"plans/$pid.md"},actor=>$actor}};
            write_copy($s,"$bundle/receipt.json",$JSON->encode($receipt));MercuryChange::sync_path($s,$bundle);
            # ARCHIVE_RECEIPT
            MercuryChange::write_file($s,"$dir/latest.json",{schema=>1,project_id=>$id,plan_id=>$pid,last_attempt=>$a,prior_committed=>$prior});
            # ARCHIVE_PLAN_INDEX
            MercuryChange::write_file($s,"$c/state/plan-archive/latest.json",{schema=>1,project_id=>$id,plan_id=>$pid,last_attempt=>$a});
            # ARCHIVE_PROJECT_INDEX
            recheck($s,\%files);MercuryChange::locked($s,1);MercuryChange::assert_mutation($s,'plan archive');
            MercuryChange::same($app_identity,MercuryChange::identity($app)) or fail('source app changed');
            my @a=stat($life);my @b=lstat("$c/state/live/shutdown.lock");
            @a && @b && S_ISREG($b[2]) && $a[0]==$b[0] && $a[1]==$b[1] or fail('lifecycle lock identity changed');
            my @pl=lstat($lp);@pl && S_ISDIR($pl[2]) && $pl[0]==$locks[0][1] && $pl[1]==$locks[0][2] or fail('plan lock identity changed');
            MercuryPlanHistory::receipt($s,$pid,$receipt->{archive_id});
            # ARCHIVE_RECHECK
            MercuryAdmission::check_budget();
            # Commit boundary: no deadline exception after the first mutation.
            if(defined($active) && $active eq $pid){
                unlink("$c/state/active-plan") or fail('cannot remove terminal active pointer');$pointer_removed=1;
                MercuryChange::sync_path($s,"$c/state");
            }
            # ARCHIVE_POINTER
            MercuryChange::safe_path($s,"$bundle/source.state.tsv");!-e "$bundle/source.state.tsv" or fail('archive destination exists');
            rename("$c/$source","$bundle/source.state.tsv") or fail("cannot archive current state: $!");$renamed=1;
            # ARCHIVE_RENAME
            MercuryChange::sync_path($s,"$c/state/plans");
            # ARCHIVE_SOURCE_SYNC
            MercuryChange::sync_path($s,$bundle);
            # ARCHIVE_DEST_SYNC
            $out="PLAN_ARCHIVED id=$pid status=$terminal archive=$a path=$bundle\n";
        }
        1;
    } or do {
        my $e=$@;my $cleanup='';eval{MercuryAdmission::release_plans(\@locks);1} or $cleanup=$@;
        if($renamed || $pointer_removed){die "plan archive: partial/uncertain archive outcome; inspect $bundle; current pointer or state changed. $e$cleanup"}
        die $e.$cleanup;
    };
    eval{MercuryAdmission::release_plans(\@locks);1} or die "plan archive: ".($renamed?'partial/uncertain archive outcome; inspect '.$bundle.'; ':'').$@;
    return $out;
}
sub enumerate {
    my ($c)=@_;
    local $MercuryAdmission::deadline=MercuryAdmission::admission_deadline();my $s={collab=>$c};my $dir="$c/state/plans";
    return () unless MercuryPlanHistory::exists_path($s,$dir);
    opendir(my $d,$dir) or fail('cannot read current plans');my @ids;
    my $end=MercuryAdmission::monotonic()+3;
    while(defined(my $n=readdir($d))){
        MercuryAdmission::monotonic()<$end or fail('current-plan enumeration timeout');
        next unless $n =~ /\.state\.tsv\z/;$n =~ s/\.state\.tsv\z//;MercuryPlanState::plan_id($n) or fail('invalid current plan filename');
        my %files;observation($s,"state/plans/$n.state.tsv",\%files);
        push @ids,[$n,$files{"state/plans/$n.state.tsv"}];@ids<=100000 or fail('current-plan enumeration limit; archive individual ids');
    }
    closedir $d;return sort {$a->[0] cmp $b->[0]} @ids;
}
unless(caller){
    my ($c,$id,@args)=@ARGV;my $rc=0;
    eval {
        !length($ENV{MERCURY_TEAM_LOCK_FD}//'') or fail('inherited lock entry refused; archive owns team EX without an upgrade');
        $id=MercuryProjectFormat::assert_project({collab=>$c,project_id=>$id});
        my ($home)=$c =~ m{\A(/.+)/projects/\Q$id\E\z};defined($home) or fail('invalid project location');
        my $app=abs_path(dirname(__FILE__).'/..');my ($k,$error)=MercuryRoster::kinds($app);$k or fail($error);
        @args>=1 && @args<=2 or fail('usage: archive PLAN_ID | --finished [--dry-run]');
        my $bulk=$args[0] eq '--finished';my $dry=@args==2 && $args[1] eq '--dry-run';
        @args==1 || $bulk && $dry or fail('usage: archive PLAN_ID | --finished [--dry-run]');
        my @ids=$bulk?enumerate($c):([$args[0],undef]);
        print "PLAN_ARCHIVE dry-run observation only; no locks taken; real run rechecks each plan\n" if $dry;
        my ($done,$skipped,$blocked)=(0,0,0);
        for my $entry(@ids){
            my ($pid,$starting)=@$entry;
            eval{print archive_one($c,$id,$app,$home,$k,$pid,$dry,$starting);++$done;1} or do {
                my $e=$@;$e =~ s/\s+\z//;
                if($bulk && $e =~ /unfinished-plan:/){++$skipped;print "PLAN_ARCHIVE skipped id=$pid $e\n"}
                else{++$blocked;$rc=2;print STDERR "PLAN_ARCHIVE blocked id=$pid $e\n"}
            };
            # All handles and per-plan locks have left scope here. Every next
            # record re-proves the original caller, gate and current authority.
        }
        print "PLAN_ARCHIVE summary processed=$done skipped=$skipped blocked=$blocked\n" if $bulk;
        1;
    } or do {print STDERR $@;$rc=2};exit $rc;
}
1;
