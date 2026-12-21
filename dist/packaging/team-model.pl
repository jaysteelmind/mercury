# Canonical team derivations. No files, environment, locks or publication here.
# A projection is diagnostic data, never proof of a current locked assignment.
package MercuryTeamModel;
use strict;
use warnings;
use JSON::PP ();
use Storable ();
use File::Basename ();
require(File::Basename::dirname(__FILE__).'/roster.pl');
my $json=JSON::PP->new->utf8->canonical->pretty;
my @criteria=qw(understanding correctness completeness verification maintainability);
sub fail {die "mercury team: $_[0]\n"}
sub text_value {
    my ($v, $max) = @_;
    return defined($v) && !ref($v) && $v =~ /\S/ && length($v) <= $max && $v !~ /[\x00-\x08\x0b-\x1f\x7f-\x9f]/;
}
sub competitors {
    my ($s,$R,$KINDS)=@_; my $c=$s->{competition};
    return @{$c->{participants}} if $c;
    return sort(MercuryRoster::active_ids($R)) unless keys(%{$s->{submissions}}) || keys(%{$s->{scores}});
    return sort(MercuryRoster::default_ids($KINDS));
}
sub _roster {
    my ($s,$KINDS)=@_;my $R;
    my $v=$s->{protocol_version}//0;
    if (exists $s->{roster}) {
        my $e=MercuryRoster::validate($s->{roster},$KINDS); !defined($e) or fail("invalid team roster: $e");
        $R=$s->{roster};
    } else { $R=MercuryRoster::default_roster($KINDS) }
    my $nd=MercuryRoster::nondefault($R,$KINDS);
    ($v==1 && !$nd) || ($v==2 && $nd && exists $s->{roster}) or fail('invalid team state; restore it rather than restarting the competition');
    return $R;
}
# Normalize a private working copy. Defaults and validation retain the CLI's
# historical grammar and JSON flags; the supplied decoded record is untouched.
sub normalize {
    my ($raw,$id,$KINDS)=@_;
    my $s=Storable::dclone($raw);
    ref($s->{roster}//{}) eq 'HASH' or fail('invalid team roster');
    my $R=_roster($s,$KINDS);
    # 2026-09-23 — protocol_version: 1: operational assignment leaves saved roles intact.
    $s->{work_mode}='dual' unless exists $s->{work_mode};
    $s->{active_agent}='unassigned' unless exists $s->{active_agent};
    $s->{mode_revision}=0 unless exists $s->{mode_revision};
    # Textual validation must not change numeric JSON flags in retained state.
    my ($revision,$mode_revision)=@{$s}{qw(revision mode_revision)};
    ($s->{project_id}//'') eq $id &&
      defined($revision) && $revision =~ /\A\d+\z/ &&
      ($s->{phase}//'') =~ /\A(?:unassigned|submissions|scoring|awaiting-operator|formed)\z/ &&
      ref($s->{submissions}) eq 'HASH' && ref($s->{scores}) eq 'HASH' && ref($s->{history}) eq 'ARRAY'
      or fail('invalid team state; restore it rather than restarting the competition');
    defined($s->{work_mode}) && !ref($s->{work_mode}) && defined($s->{active_agent}) && !ref($s->{active_agent}) &&
    defined($s->{mode_revision}) && !ref($s->{mode_revision}) &&
    ($s->{work_mode} eq 'dual' && $s->{active_agent} eq 'unassigned' ||
      $s->{work_mode} eq 'single' && MercuryRoster::active($R,$s->{active_agent}) && $s->{phase} =~ /\A(?:formed|unassigned)\z/) &&
      $mode_revision =~ /\A\d+\z/ && $s->{mode_revision}<=$s->{revision} &&
      ($s->{work_mode} eq 'dual' || $s->{mode_revision}>0)
      or fail('invalid operational assignment');
    if ($s->{phase} eq 'formed') {
        MercuryRoster::active($R,$s->{lead}) && MercuryRoster::active($R,$s->{reviewer}) && $s->{lead} ne $s->{reviewer} or fail('invalid team roles');
    } else {
        ($s->{lead}//'') eq 'unassigned' && ($s->{reviewer}//'') eq 'unassigned' or fail('premature team roles');
    }
    if (exists $s->{competition}) {
        my $c=$s->{competition};
        ref($c) eq 'HASH' && join(',',keys %$c) eq 'participants' && ref($c->{participants}) eq 'ARRAY' && @{$c->{participants}}==2 &&
          $c->{participants}[0] lt $c->{participants}[1] && MercuryRoster::known($R,$c->{participants}[0]) && MercuryRoster::known($R,$c->{participants}[1])
          or fail('invalid competition participants');
    }
    my %pair=map {$_=>1} competitors($s,$R,$KINDS);
    # A competition in progress needs its pair active; completed evidence only needs it known (retained as is).
    my $live=$s->{phase} =~ /\A(?:submissions|scoring|awaiting-operator)\z/;
    for my $a (keys %pair) { ($live ? MercuryRoster::active($R,$a) : MercuryRoster::known($R,$a)) or fail('competition participant is not '.($live?'active':'known')) }
    for my $a (keys %{$s->{submissions}}) {
        $pair{$a} && text_value($s->{submissions}{$a},100000) or fail('invalid stored submission');
    }
    for my $a (keys %{$s->{scores}}) {
        $pair{$a} && ref($s->{scores}{$a}) eq 'HASH' && ref($s->{scores}{$a}{ballot}) eq 'HASH'
          or fail('invalid stored evaluation');
        my $checked=_ballot($s->{scores}{$a}{ballot},competitors($s,$R,$KINDS));
        $json->encode($checked) eq $json->encode($s->{scores}{$a}) or fail('stored score totals do not match the evidence ballot');
    }
    my ($papers,$scores)=(scalar(keys %{$s->{submissions}}),scalar(keys %{$s->{scores}}));
    $scores==0 || $papers==2 or fail('scores without both submissions');
    $s->{phase} ne 'submissions' || ($papers<2 && $scores==0) or fail('invalid submission phase');
    $s->{phase} ne 'scoring' || ($papers==2 && $scores<2) or fail('invalid scoring phase');
    $s->{phase} ne 'awaiting-operator' || ($papers==2 && $scores==2) or fail('invalid decision phase');
    return {state=>$s,roster=>$R};
}
sub view {
    my ($s,$R) = @_;
    # Operational changes have an epoch, including A -> B -> A. Competition scores and
    # reaffirming unchanged roles must not invalidate loaded context or receipts.
    my ($prior,$epoch)=('',0);
    for my $h (@{$s->{history}}) {
        ref($h) eq 'HASH' or fail('invalid team history');
        # Retained evidence: participant-bearing fields name known participants (or their sentinels);
        # older entries may omit fields. Never rewritten.
        !defined($h->{author}) || $h->{author} eq 'operator' || MercuryRoster::known($R,$h->{author}) or fail('team history names an unknown author');
        for my $f (qw(lead reviewer active_agent)) { !defined($h->{$f}) || $h->{$f} eq 'unassigned' || MercuryRoster::known($R,$h->{$f}) or fail("team history names an unknown $f") }
        my $sig=join('|',map {$h->{$_}//($_ eq 'work_mode'?'dual':'unassigned')} qw(lead reviewer work_mode active_agent));
        $epoch=$h->{revision} if $sig ne $prior && ($prior ne '' || ($h->{action}//'')=~/\A(?:set|decide|mode)\z/ || ($h->{phase}//'') eq 'formed');
        $prior=$sig;
    }
    $epoch=$s->{assignment_revision} if exists $s->{assignment_revision};
    my $checked_epoch=$epoch;
    defined($epoch) && !ref($epoch) && $checked_epoch=~/\A\d+\z/ && $epoch<=$s->{revision} or fail('invalid assignment revision');
    return { (map {$_=>$s->{$_}} qw(protocol_version project_id revision phase lead reviewer work_mode active_agent mode_revision)), assignment_revision=>$epoch };
}
sub status {
    my ($s,$R) = @_;
    my $v = view($s,$R);
    $v->{submitted} = [sort keys %{$s->{submissions}}];
    $v->{scored} = [sort keys %{$s->{scores}}];
    $v->{authority} = 'state/team.json (initial defaults: state/registration.json)';
    return $v;
}
# Public ballot derivation is read-only. The normalizer uses _ballot on its own
# copy so legacy stored numeric flags are compared exactly as the old CLI did.
sub ballot {my ($bal,@agents)=@_;return _ballot(Storable::dclone($bal),@agents)}
sub _ballot {
    my ($bal,@agents) = @_;
    join(',',sort keys %$bal) eq join(',',sort @agents) or fail('score both agents');
    my %totals;
    for my $a (@agents) {
        ref($bal->{$a}) eq 'HASH' && join(',',sort keys %{$bal->{$a}}) eq join(',',sort @criteria) or fail('use every rubric criterion exactly once');
        $totals{$a}=0;
        for my $k (@criteria) {
            my $v=$bal->{$a}{$k};
            ref($v) eq 'HASH' && join(',',sort keys %$v) eq 'evidence,score' &&
              defined($v->{score}) && !ref($v->{score}) && $v->{score} =~ /\A[0-5]\z/ &&
              text_value($v->{evidence},12000) or fail('each criterion needs score 0..5 and nonempty evidence');
            $totals{$a} += $v->{score};
        }
    }
    # Default pair order (codex, claude-code) is kept so stored default ballots re-verify byte-identically.
    my ($x,$y)=sort { ($b eq 'codex') <=> ($a eq 'codex') || $a cmp $b } @agents;
    my $winner=$totals{$x}==$totals{$y} ? 'tie' : $totals{$x}>$totals{$y} ? $x : $y;
    return {ballot=>$bal, totals=>\%totals, winner=>$winner};
}
1;
