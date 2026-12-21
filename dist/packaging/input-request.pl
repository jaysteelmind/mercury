# Read-only current-request inspection for an owned, existing input context.
# No caller verdict, publication, native client, provider probe or live caller.
package MercuryInputRequest::Refusal;
use overload '""'=>sub {"input-request: $_[0]{reason}\n"},fallback=>1;
package MercuryInputRequest;
use strict;
use warnings;
use JSON::PP ();
use Digest::SHA qw(sha256_hex);
use Fcntl qw(:DEFAULT O_NOFOLLOW O_NONBLOCK);
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC alarm time);
use Cwd qw(abs_path);
use File::Basename qw(dirname);
require(dirname(abs_path(__FILE__)).'/input-queue-store.pl');
require(dirname(abs_path(__FILE__)).'/input-process.pl');
require(dirname(abs_path(__FILE__)).'/live-admission.pl');
require(dirname(abs_path(__FILE__)).'/team-model.pl');
require(dirname(abs_path(__FILE__)).'/agent-kinds.pl');
my $APP=abs_path(dirname(__FILE__).'/..');
sub stop {my ($status,$reason,%details)=@_;die bless({status=>$status,reason=>$reason,%details},'MercuryInputRequest::Refusal')}
sub fail {stop('unavailable',@_)}
sub description {
    my ($r)=@_;my $detail=$r->{reason};
    # Stringify a copy so diagnostic formatting cannot alter JSON scalar flags.
    for(qw(record component bytes limit)) {if(exists($r->{$_})) {my $value=$r->{$_};$detail.=' '.$_.'='.$value}}
    return $detail;
}
sub now {clock_gettime(CLOCK_MONOTONIC)}
sub same {MercuryInputState::same(@_)}
sub copy {MercuryInputState::copy($_[0])}
sub deadline {fail('request-deadline',component=>$_[0]{component}//'context')}
sub budget {now()<$_[0]{deadline} or deadline($_[0])}
sub clip {
    my ($s,$end)=@_;MercuryInputState::number($end) or fail('invalid-request-deadline');
    $s->{deadline}=$end if $end<$s->{deadline};budget($s);alarm($s->{deadline}-now());
}
sub own {my ($s,$h)=@_;push @{$s->{owned}},$h;return $h}
sub dir_identity {my ($i)=@_;return {map {$_=>$i->{$_}} qw(device inode mode uid)}}
sub directory {
    my ($s,$parent,$name,$key)=@_;budget($s);
    return MercuryInputFileStore::at($parent,sub {
        my $before=MercuryInputFileStore::named($name);
        my $h=own($s,MercuryInputFileStore::directory($name));my $i=dir_identity(MercuryInputFileStore::info($h));
        $before && same($i,dir_identity($before)) or fail('request-directory-replaced');
        $s->{observations}{$key}=$i;push @{$s->{directories}},{parent=>$parent,name=>$name,handle=>$h,identity=>$i};return $h;
    });
}
sub observe {
    my ($s,$dir,$name,$key,$required,$private,$max)=@_;$max//=2097152;$s->{component}=$key;budget($s);
    return MercuryInputFileStore::at($dir,sub {
        my $before=MercuryInputFileStore::named($name);
        if(!$before) {
            !$required or fail('request-record-missing');$s->{observations}{$key}=undef;
            push @{$s->{files}},{dir=>$dir,name=>$name,identity=>undef};return undef;
        }
        MercuryInputFileStore::regular($before,$private);
        $before->{size}<=$max or fail('request-record-too-large',record=>$key,bytes=>$before->{size},limit=>$max);
        my $h=own($s,MercuryInputFileStore::file($name,O_RDONLY,$private));my $begin=MercuryInputFileStore::info($h);
        same($before,$begin) or fail('request-record-replaced');
        my $raw='';
        # INPUT_REQUEST_READ
        while(1) {
            budget($s);my $n=sysread($h,my $part,8192);defined($n) or fail('request-read-failed');last unless $n;
            $raw.=$part;length($raw)<=$max or fail('request-record-too-large',record=>$key,bytes=>length($raw),limit=>$max);
        }
        my $end=MercuryInputFileStore::info($h);close($h) or fail('request-read-close-failed');
        same($begin,$end) && same($end,MercuryInputFileStore::named($name)) && length($raw)==$begin->{size}
            or fail('request-record-changed');
        $s->{observations}{$key}={%$end,sha256=>sha256_hex($raw)};
        push @{$s->{files}},{dir=>$dir,name=>$name,identity=>$end};budget($s);return $raw;
    });
}
sub project {
    my ($raw,$id)=@_;my %h;
    for(split /\n/,$raw) {
        s/\r\z//;last if /\A[ \t]*\z/;
        /\A([a-z_]+):[ \t]*(.*?)[ \t]*\z/ or fail('invalid-project-header');
        !exists($h{$1}) or fail('duplicate-project-header');$h{$1}=$2;
    }
    ($h{protocol_version}//'') eq '1' && ($h{record}//'') eq 'project' && ($h{project_id}//'') eq $id
        or fail('invalid-project-binding');
    ($h{state}//'') eq 'ready' or stop('waiting','project-not-ready');
}
sub exclusion {
    my ($s,$ctx,$store)=@_;
    my $raw=observe($s,$ctx->{state},'agent-change.json','state/agent-change.json',0,0);
    if(defined($raw)) {
        my $change=MercuryChange::validate($store,MercuryChange::decode($raw));
        my $history=directory($s,$ctx->{state},'agent-changes','dir:agent-changes');
        my $dir=directory($s,$history,$change->{change_id},'dir:change-origin');
        my $origin=MercuryChange::decode(observe($s,$dir,'origin.json','change-origin.json',1,0));
        MercuryChange::checked_origin($store,$change,$origin);
        eval {MercuryChange::ordinary_state($change,'ordinary input');1} or stop('waiting','agent-change-open');
    }
    $raw=observe($s,$ctx->{live},'exit-preemption.json','state/live/exit-preemption.json',0,1);
    if(defined($raw)) {MercuryLifecycle::validate_latch(MercuryChange::decode($raw));stop('waiting','exit-preemption-present')}
    $raw=observe($s,$ctx->{live},'shutdown.json','state/live/shutdown.json',0,0);
    if(defined($raw)) {
        my $k=$store->{kinds};my $why=MercuryShutdownModel::quiescence(MercuryChange::decode($raw),$store->{id},$store->{collab},[$k->{claude}{participant},$k->{codex}{participant}]);
        if(defined($why)) {$why=~/\Aunfinished-/ ? stop('waiting','lifecycle-active') : fail('invalid-lifecycle')}
    }
}
sub managed {
    my ($c,$who,$d,$h,$hash,$kind,$seq)=@_;my $w=$c->{state};
    ($h->{to}//'') eq $who && ($h->{task_id}//'') eq ($w->{task}{id}//'')
        or stop('obsolete','handoff-recipient-or-task-changed');
    ($h->{status}//'') ne 'blocked' or stop('waiting','task-blocked');
    ($h->{status}//'')=~/\A(?:ready|needs-validation|needs-revision)\z/
        or stop('obsolete','handoff-not-actionable');
    my $delivery=$w->{delivery};
    if($kind eq 'legacy') {
        !$delivery || $delivery->{kind} eq 'legacy' or stop('obsolete','managed-handoff-cannot-downgrade');
        !exists($h->{handoff_kind}) && !exists($h->{handoff_sequence}) or stop('unsupported','legacy-handoff-has-managed-fields');
        if($delivery && $delivery->{id} eq $hash) {
            $delivery->{to} eq $who && $delivery->{from} eq ($h->{from}//'') or stop('obsolete','handoff-owner-changed');
        }
    }else {
        $delivery && $delivery->{id} eq $hash && $delivery->{kind} eq $kind && $delivery->{to} eq $who
            && $delivery->{from} eq ($h->{from}//'') && ($h->{handoff_kind}//'') eq $kind
            or stop('obsolete','managed-handoff-changed');
        my $hs=MercuryInputRequestModel::counter($h->{handoff_sequence});my $ws=MercuryInputRequestModel::counter($w->{sequence});
        $hs==$ws && (!defined($seq) || $seq==$hs) or stop('obsolete','handoff-sequence-changed');
        if($kind eq 'review') {
            $delivery->{from} eq $delivery->{implementer} && $delivery->{return_to} eq $delivery->{implementer}
                or fail('invalid-review-owner');
        }elsif($kind eq 'result') {
            $delivery->{to} eq $delivery->{return_to} && ($delivery->{outcome}//'')=~/\A(?:accepted|needs-revision)\z/
                && ($h->{review_outcome}//'') eq $delivery->{outcome} or fail('invalid-result-owner');
        }
    }
    MercuryWorkflowModel::received($c,$who) and stop('obsolete','request-already-received');
}
sub eligible {
    my ($c,$d,$who,$plan,$h,$hash)=@_;my ($w,$team)=@{$c}{qw(state team)};my $r=$d->{route};my $i=$d->{identity};
    $d->{assignment} eq MercuryWorkflowModel::assignment($c) or stop('obsolete','assignment-changed');
    if($r eq 'assignment') {
        MercuryWorkflowModel::oriented($c,$who) and stop('obsolete','assignment-already-ready');return;
    }
    if($r ne 'workflow-ask') {
        !($h->{plan_id}//'') && !(defined($plan) && $w->{task} && $w->{task}{id} eq $plan)
            or stop('unsupported','unsupported-plan-route');
        $w->{task} && $w->{task}{status} ne 'complete' or stop($w->{task}?'obsolete':'waiting',$w->{task}?'task-complete':'task-not-authorized');
        $w->{task}{status} eq 'active' && MercuryWorkflowModel::all_ready($c) or stop('waiting','task-or-assignment-not-ready');
    }
    grep($_ eq $who,MercuryWorkflowModel::required($c)) or stop('obsolete','participant-not-required');
    if($r=~/\Aworkflow-/) {
        MercuryInputRequestModel::counter($w->{revision})==$i->{revision} or stop('obsolete','workflow-revision-changed');
        my $notice=MercuryWorkflowModel::notice($c);my $kind=substr($r,9);
        $notice && $notice->{kind} eq $kind && $notice->{agent} eq $who or stop('obsolete','workflow-notice-changed');
        if($r eq 'workflow-ownership') {
            $hash eq $i->{request_sha256} or stop('obsolete','handoff-bytes-changed');
            managed($c,$who,$d,$h,$hash,'transfer',undef);
        }
        return;
    }
    if($r eq 'competition') {
        $team->{work_mode} eq 'dual' && $team->{phase} eq $i->{phase}
            && MercuryInputRequestModel::counter($team->{revision})==$i->{revision} or stop('obsolete','competition-changed');
        MercuryWorkflowModel::gate($c) or stop('waiting','workflow-gate-closed');return;
    }
    $hash eq $i->{request_sha256} && ($h->{task_id}//'') eq $i->{task_id} or stop('obsolete','handoff-bytes-or-task-changed');
    ($h->{status}//'') ne 'blocked' or stop('waiting','task-blocked');
    MercuryWorkflowModel::gate($c,$i->{task_id}) or stop('waiting','workflow-gate-closed');
    managed($c,$who,$d,$h,$hash,$i->{delivery_kind},$i->{sequence});
}
sub queue {
    my ($s,$ctx,$name,$paired,$l,$h,$o,$instruction,$active)=@_;
    $s->{component}='selected-queue';
    my $inspect=sub {
        my ($q)=@_;MercuryInputFileStore::request_context($ctx,$name,$q);
        my $r=MercuryInputQueueStore::read_current($q);$r or fail('request-queue-missing');
        my $v=$r->{value};my $m=$l->{value}{seats}{$name}{queue_bootstrap};
        $m && $m->{phase} eq 'initialized' && $v->{phase} eq 'ready' && $v->{queue_id} eq $m->{queue_id}
            && same($v->{bootstrap},{map {$_=>$m->{$_}} qw(pending_sha256 ledger_sha256)}) or fail('request-queue-uninitialized');
        my @protected=grep {$_->{stage} ne 'unclaimed'} @{$v->{rows}};
        my $selected;
        if(defined($o->{row_id})) {
            $selected=MercuryInputQueueModel::selected($v,$o->{row_id});
            return {refusal=>{status=>'obsolete',reason=>'queued-request-absent'}} unless $selected;
            my $item=$selected->{item};
            same($item->{tuple},$o->{tuple}) && same($item->{dispatch},$o->{dispatch}) && $item->{token} eq $o->{token}
                && $item->{launch_id} eq $l->{value}{seats}{$name}{scope}{launch_id} && $item->{prompt} eq $instruction
                or fail('request-queue-origin-mismatch');
            if($active) {
                @protected==1 && $selected->{stage} eq 'associated' && $active->{queue} && $active->{queue}{stage} eq 'associated'
                    or fail('request-queue-association-required');
                MercuryInputQueueModel::matching_claim($v,$selected,{ledger_handle=>$h},$active);
            }else {
                return {refusal=>{status=>'waiting',reason=>'queue-claim-pending'}} if @protected || $selected->{stage} ne 'unclaimed';
            }
        }else {return {refusal=>{status=>'waiting',reason=>'queue-claim-pending'}} if @protected}
        # Queue-only arrivals may replace the queue file. Compare selected row
        # and immutable bootstrap identity, not unrelated arrival bytes/inodes.
        return {queue=>{queue_id=>$v->{queue_id},bootstrap=>$v->{bootstrap},row_sha256=>$selected?MercuryInputState::digest($selected):undef}};
    };
    my $result;
    if(defined($paired)) {$result=$inspect->($paired)}
    else {
        my $outer={collab=>$ctx->{collab},id=>$ctx->{project_id},identity=>$ctx->{identity},mode=>'exclusive',lock=>$ctx->{team}};
        my $r=MercuryInputQueueStore::with_existing_queue($outer,$name,$s->{deadline},$inspect);
        $r->{status} eq 'ok' or fail('request-queue-unavailable');$result=$r->{result};
    }
    if(my $r=$result->{refusal}) {stop($r->{status},$r->{reason})}
    $s->{observations}{queue}=$result->{queue};
}
sub verify {
    my ($s,$ctx,$name,$paired,$ledger)=@_;$s->{component}='final-recheck';budget($s);
    # INPUT_REQUEST_BEFORE_RECHECK
    for my $f(@{$s->{files}}) {
        MercuryInputFileStore::at($f->{dir},sub {same(MercuryInputFileStore::named($f->{name}),$f->{identity}) or fail('request-record-changed')});budget($s);
    }
    for my $d(@{$s->{directories}}) {
        same(dir_identity(MercuryInputFileStore::info($d->{handle})),$d->{identity}) or fail('request-directory-changed');
        MercuryInputFileStore::at($d->{parent},sub {
            my $i=MercuryInputFileStore::named($d->{name});$i && same(dir_identity($i),$d->{identity}) or fail('request-directory-changed');
        });budget($s);
    }
    same(MercuryChange::identity($APP),$ledger->{value}{app}) or fail('request-app-changed');
    MercuryInputFileStore::request_context($ctx,$name,$paired);
    MercuryInputFileStore::at($ctx->{live},sub {
        my $i={%{$ledger->{identity}}};delete $i->{sha256};same($i,MercuryInputFileStore::named('input-state.json')) or fail('request-ledger-changed');
    });budget($s);
}
sub inspect {
    my ($ctx,$name,$h,$proposal,$stage,$paired)=@_;
    my $start=now();my $old=alarm(0);my $old_end=$old>0?$start+$old:undef;
    my $s={deadline=>$start+3,in_body=>0,owned=>[],files=>[],directories=>[],observations=>{}};my ($out,$error);my $expired=0;
    {
        local $SIG{ALRM}=sub {$expired=1;deadline($s) if $s->{in_body}};
        eval {
            local $s->{in_body}=1;clip($s,defined($old_end)?$old_end:$s->{deadline});
            clip($s,MercuryInputFileStore::request_deadline($ctx,$name,$paired));$s->{valid_context}=1;
            MercuryInputFileStore::request_context($ctx,$name,$paired);
            my $l=MercuryInputStore::read_current($ctx);$l or fail('request-ledger-missing');
            MercuryInputStore::validate_binding($ctx,$l->{value});
            my $seat=MercuryInputState::checked($l->{value},$name,$h);my $a=$seat->{active};
            $seat->{scope_state} eq 'tracked' or stop('waiting','input-scope-retired');
            my $o;
            if(defined($stage)) {
                defined($stage) && !ref($stage) && $stage=~/\A(?:ready|reserved|issued)\z/ && $a && !$a->{terminal}
                    && ($stage eq 'ready'?!$a->{operation}:$a->{operation} && $a->{operation}{stage} eq $stage) or fail('request-operation-stage-mismatch');
                $o=$a->{origin};
            }else {!$a or stop('waiting','input-episode-pending');$o=MercuryInputState::validate_origin($proposal)}
            $o->{kind} eq 'delivery' or stop('unsupported','unsupported-goal-route');
            MercuryInputRequestModel::validate($o->{dispatch})==2 or stop('unsupported','legacy-request-unverifiable');
            now()<$o->{budget}{deadline} or stop('obsolete','request-budget-expired');clip($s,$o->{budget}{deadline});
            my $self=MercuryInputProcess::sample_self($s->{deadline});
            $self->{status} eq 'observed' && $self->{state} eq 'present' && $self->{clock}{id} eq $seat->{clock_id}
                && (!defined($stage) || same($self->{process},$a->{owner}{process})) or fail('request-worker-or-clock-unavailable');
            MercuryInputState::clock($self->{clock},$o->{budget},1);
            my $app=own($s,MercuryInputFileStore::directory($APP));
            same(MercuryChange::identity($APP),$l->{value}{app}) && MercuryInputFileStore::identity_matches(MercuryInputFileStore::info($app),$l->{value}{app}) or fail('request-app-mismatch');
            $s->{observations}{'anchor:app'}=dir_identity(MercuryInputFileStore::info($app));
            for(qw(root state live team lock)) {$s->{observations}{'anchor:'.$_}=dir_identity(MercuryInputFileStore::info($ctx->{$_}))}
            my $bin=directory($s,$app,'bin','dir:app-bin');
            my ($k,$why)=MercuryAgentKinds::load_source(observe($s,$bin,'mercury-live','app/bin/mercury-live',1,0));
            $k or fail('request-registry-unavailable');
            my $store={collab=>$ctx->{collab},id=>$ctx->{project_id},identity=>$ctx->{identity},kinds=>$k};
            project(observe($s,$ctx->{root},'project.md','project.md',1,0),$ctx->{project_id});
            my $raw_team=MercuryChange::decode(observe($s,$ctx->{state},'team.json','state/team.json',1,0));
            my $w=MercuryChange::decode(observe($s,$ctx->{state},'workflow.json','state/workflow.json',1,0));
            my $body=observe($s,$ctx->{root},'HANDOFF.md','HANDOFF.md',1,0);
            my $provisional=observe($s,$ctx->{state},'roster.provisional.json','state/roster.provisional.json',0,0);
            if(defined($provisional)) {MercuryChange::decode($provisional);stop('waiting','provisional-adoption-pending')}
            $s->{component}='canonical-authority';
            ref($raw_team->{roster}) eq 'HASH' && ref($raw_team->{roster}{binding}) eq 'HASH' or fail('explicit-strict-roster-required');
            my $normalized=MercuryTeamModel::normalize($raw_team,$ctx->{project_id},$k);my $r=$normalized->{roster};
            my $team=MercuryTeamModel::view($normalized->{state},$r);
            MercuryWorkflowModel::check_state($w,$ctx->{project_id},$r);
            my $c={state=>$w,team=>$team,roster=>$r,launch=>$seat->{scope}{launch_id},wall_now=>time(),
                handoff=>{body=>$body,mtime=>$s->{observations}{'HANDOFF.md'}{mtime}}};
            my ($handoff,$hash)=MercuryWorkflowModel::handoff($c);
            $r->{launch_id} eq $c->{launch} && $w->{launch} eq $c->{launch} or stop('obsolete','request-launch-changed');
            my $who=$r->{seats}{$name}{participant};
            my $b=MercuryDelivery::provenance($store,$r,$w,$who,$c->{launch});MercuryInputRequestModel::binding($b);
            my $token=MercuryDelivery::decode_token($o->{token});
            same($b,$token) && same($o->{tuple},{map {$_=>$b->{$_}} qw(participant kind incarnation)}) or stop('obsolete','request-provenance-changed');
            exclusion($s,$ctx,$store);
            my $plan=observe($s,$ctx->{state},'active-plan','state/active-plan',0,0,4096);
            if(defined($plan)) {$plan=~s/\s+\z//;MercuryPlanState::plan_id($plan) or fail('invalid-active-plan-pointer')}
            eligible($c,$o->{dispatch},$who,$plan,$handoff,$hash);
            my $render=MercuryInputRequestModel::render($o->{dispatch},$b);
            my $expected=MercuryInputRequestModel::inbox_bytes($o->{dispatch},$b);
            my $in=$o->{inbox};$in && $o->{payload} eq MercuryInputRequestModel::wake_payload($b,$in->{path}) or fail('request-wake-mismatch');
            my $inbox=directory($s,$ctx->{state},'inbox','dir:inbox');my $recipient=directory($s,$inbox,$who,'dir:inbox-recipient');
            my ($base)=$in->{path}=~m{/([^/]+)\z};
            my $bytes=observe($s,$recipient,$base,'request-inbox',1,1,65536);
            sha256_hex($bytes) eq $in->{sha256} && $bytes eq $expected or fail('request-inbox-mismatch');
            queue($s,$ctx,$name,$paired,$l,$h,$o,$render->{instruction},defined($stage)?$a:undef);
            $s->{observations}{origin_sha256}=MercuryInputState::digest($o);
            verify($s,$ctx,$name,$paired,$l);budget($s);
            $out={status=>'current',reason=>'current-request',observations=>$s->{observations}};alarm(0);1;
        } or $error=$@;
        alarm(0);
        for my $h(reverse @{$s->{owned}}) {
            if(defined(fileno($h)) && !close($h)) {$error//=bless({status=>'unavailable',reason=>'request-close-failed'},'MercuryInputRequest::Refusal')}
        }
    }
    $error=bless({status=>'unavailable',reason=>'request-deadline',component=>$s->{component}//'context'},'MercuryInputRequest::Refusal') if $expired;
    if(defined($error)) {
        $out=ref($error) eq 'MercuryInputRequest::Refusal'?{%$error}:{status=>'unavailable',reason=>'request-state-unavailable'};
        $ctx->{nested_failure}//='input-request: '.description($out) if $s->{valid_context} && $out->{status} eq 'unavailable';
    }
    if(defined($old_end)) {
        my $left=$old_end-now();
        if($left>0) {alarm($left)}
        elsif(ref($SIG{ALRM}) eq 'CODE') {$SIG{ALRM}->('ALRM')}
        elsif(($SIG{ALRM}//'DEFAULT') ne 'IGNORE') {kill('ALRM',$$) or fail('outer-alarm-delivery-failed')}
    }
    return {%$out,authority=>'none',durable=>JSON::PP::false};
}
sub candidate {my ($ctx,$name,$h,$o,$q)=@_;return inspect($ctx,$name,$h,$o,undef,$q)}
sub active {my ($ctx,$name,$h,$stage)=@_;return inspect($ctx,$name,$h,undef,$stage,undef)}
1;
