# Pure transition for an Operator-requested change at a fresh launch.
# Caller owns exclusion, validates runtime quiescence and publishes records.
package MercuryRestart;
use strict;
use warnings;
use File::Basename ();
use Storable qw(dclone);
use POSIX qw(strftime);
require(File::Basename::dirname(__FILE__).'/team-model.pl');
require(File::Basename::dirname(__FILE__).'/workflow-model.pl');

sub matches {
    my ($a,$b)=@_;
    return defined($a) && !ref($a) && defined($b) && !ref($b) && $a eq $b;
}

sub prepare {
    my ($input,$k)=@_;
    my $a=dclone($input);
    my ($id,$seat,$kind,$launch,$w,$d)=@$a{qw(id seat kind launch workflow shutdown)};
    my $model=MercuryTeamModel::normalize($a->{team},$id,$k);
    my ($t,$r)=@$model{qw(state roster)};
    MercuryTeamModel::view($t,$r);
    MercuryWorkflowModel::check_state($w,$id,$r);
    exists $r->{binding} && matches($w->{launch},$r->{launch_id}) &&
      matches($a->{expect},$r->{roster_revision}) or die "stale or unbound launch\n";
    MercuryRoster::launch_ok($launch) && !MercuryRoster::launch_used($r,$launch)
      or die "fresh launch required\n";
    $t->{phase} =~ /\A(?:formed|unassigned)\z/ or die "finish team selection\n";
    if (my $hold=$a->{hold}) {
        $w->{task} && $w->{task}{status} ne 'complete' && !$w->{projection}
            && (!$w->{delivery} || $w->{delivery}{kind} =~ /\A(?:legacy|transfer)\z/)
            or die "cannot checkpoint this workflow\n";
        $w->{restart_hold}=$hold;
        $w->{task}{status}='paused';
        $w->{task}{resume_policy}='ask';
        delete @$w{qw(delivery last_transition)};
    }
    (!defined($w->{task}) || $a->{hold} || $w->{task}{status} eq 'complete') &&
      (!exists($w->{delivery}) || matches($w->{delivery}{stage},'accepted')) && !exists($w->{projection})
      or die "finish outstanding work before changing agents\n";
    my %expected=(protocol_version=>1,schema=>2,purpose=>'shutdown',phase=>'complete',
      project_id=>$id,collab=>$a->{collab},launch_id=>$r->{launch_id},team_revision=>$t->{revision});
    # A regular relaunch can leave the prior shutdown receipt behind. Accept
    # only a recorded predecessor, with the same assignment and uninterrupted
    # seat incarnations. The launcher also checks the last runtime snapshot.
    my $elapsed=0;
    if ($a->{stopped_snapshot} && ref($d) eq 'HASH' && !matches($d->{launch_id},$r->{launch_id})) {
        my @history=@{$r->{launches}};
        while (@history && !matches($history[-1],$d->{launch_id})) { pop @history; ++$elapsed }
        @history or die "shutdown launch is not in this project history\n";
        $expected{launch_id}=$history[-1];
    }
    ref($d) eq 'HASH' && !grep {!matches($d->{$_},$expected{$_})} keys %expected
      or die "matching completed shutdown required\n";
    ($d->{completed_at}//'') =~ /\A[1-9][0-9]*(?:\.[0-9]+)?\z/ && !exists($d->{worker_pid})
      && ($d->{terminated_processes}//'') =~ /\A[1-9][0-9]*\z/ && $d->{terminated_processes}>=2
      && ($d->{deadline_mono}//'') =~ /\A[0-9]+(?:\.[0-9]+)?\z/
      && ($d->{audit_drain}//'') =~ /\A(?:pending|finished)\z/
      or die "unfinished shutdown\n";
    my $defaults=MercuryRoster::default_roster($k);
    for my $side (qw(left right)) {
        my $s=$r->{seats}{$side};
        matches($s->{participant},$k->{$s->{kind}}{participant}) &&
          ($s->{kind} eq 'antigravity' || $s->{kind} eq 'symi' || $s->{kind} eq $defaults->{seats}{$side}{kind})
          or die "unsupported seat configuration\n";
        my $prior=$d->{seats}{$side};
        matches($s->{participant},$prior->{participant}) && $s->{incarnation}>$elapsed &&
            matches($s->{incarnation}-$elapsed,$prior->{incarnation}) or die "shutdown seat mismatch\n";
    }
    matches($seat,'left') || matches($seat,'right') or die "invalid seat\n";
    my $old=$r->{seats}{$seat};
    my $other=$seat eq 'left'?'right':'left';
    my %desired=map {$_=>$r->{seats}{$_}{kind}} qw(left right);
    !matches($kind,$old->{kind}) or die "unchanged seat\n";
    $desired{$seat}=$kind;
    my @changes=([$seat,$kind,$launch]);
    if (defined(my $to=$a->{move_to})) {
        my ($second,$next)=split /:/,$to,2;
        matches($second,$other) or die "invalid second seat\n";
        if (!defined $next) {
            matches($old->{kind},'antigravity') && matches($kind,$defaults->{seats}{$seat}{kind})
                or die "invalid Antigravity move\n";
            $next='antigravity';
        }
        !matches($next,$desired{$other}) or die "unchanged second seat\n";
        $desired{$other}=$next;
        push @changes,[$other,$next,"$launch-move"];
    }
    MercuryRoster::pair_ok(@desired{qw(left right)}) or die "invalid agent pair\n";
    # Restore a seat before reusing its participant. Never expose an intermediate roster.
    matches($kind,$r->{seats}{$other}{kind}) and die "outgoing participant still active\n";
    MercuryRoster::begin_launch($r,$launch);
    for my $step (@changes) {
        my ($seat,$kind,$change)=@$step;
        my $old=$r->{seats}{$seat};
        my $outgoing=$old->{participant};
        my $incoming=$k->{$kind}{participant};
        my $reservation=MercuryRoster::reserve_change_attempt($r,$k,{
            launch_id=>$launch,change_id=>$change,seat=>$seat,kind=>$kind,
            attempt_kind=>'initial',expect_revision=>$r->{roster_revision}});
        $r=$t->{roster}=MercuryRoster::publish_change_attempt($reservation->{roster},$k,{
            attempt_id=>$reservation->{receipt}{attempt_id},expect_revision=>$reservation->{roster}{roster_revision}})->{roster};
        $t->{protocol_version}=2;
        $t->{mode_revision}=$t->{revision}+1 if $t->{active_agent} eq $outgoing;
        for (qw(lead reviewer active_agent)) { $t->{$_}=$incoming if $t->{$_} eq $outgoing }
        if ($a->{dual} && $t->{work_mode} eq 'single') {
            @$t{qw(work_mode active_agent mode_revision)}=('dual','unassigned',$t->{revision}+1);
        }
        $t->{assignment_revision}=$t->{revision}=$t->{revision}+1;
        push @{$t->{history}}, {action=>'restart-change',author=>'operator',
            updated=>strftime('%Y-%m-%dT%H:%M:%SZ',gmtime), reason=>"Restart $launch replaces $outgoing with $incoming in $seat",
            map {$_=>$t->{$_}} qw(revision phase lead reviewer work_mode active_agent)};
        $w->{standing_lead}='unassigned' if $w->{standing_lead} eq $outgoing;
    }
    @$w{qw(launch ready receipts receipt_assignments asked continued revision)}=($launch,{},{},{},0,0,$w->{revision}+1);
    MercuryTeamModel::normalize($t,$id,$k);
    MercuryTeamModel::view($t,$r);
    MercuryWorkflowModel::check_state($w,$id,$r);
    return {team=>$t,workflow=>$w};
}
1;
