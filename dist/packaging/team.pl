#!/usr/bin/env perl
# 2026-09-21 — protocol_version: 1
# 2026-09-22 — protocol_version: 1: Operator may clear roles (set unassigned)
# One atomic state record; gated views provide procedural blindness, not an OS sandbox.
use strict;
use warnings;
use JSON::PP ();
use Encode qw(encode decode FB_CROAK);
use Fcntl qw(:DEFAULT :flock O_NOFOLLOW);
use File::Temp qw(tempfile);
use POSIX qw(strftime);
my ($collab, $id, $cmd, @args) = @ARGV;
$cmd //= 'status';
my $json = JSON::PP->new->utf8->canonical->pretty;
my @agents = qw(jaiharness claude-code);
my @criteria = qw(understanding correctness completeness verification maintainability);
my $actor = $ENV{MERCURY_AGENT} // '';
my $dir = "$collab/state";
my $path = "$dir/team.json";
sub fail { die "mercury team: $_[0]\n" }
sub agent { defined($_[0]) && !ref($_[0]) && ($_[0] eq 'jaiharness' || $_[0] eq 'claude-code') }
sub text_value {
    my ($v, $max) = @_;
    return defined($v) && !ref($v) && $v =~ /\S/ && length($v) <= $max && $v !~ /[\x00-\x08\x0b-\x1f\x7f-\x9f]/;
}
sub read_file {
    my ($file) = @_;
    -f $file && !-l $file or fail('input must be a regular file, not a link');
    sysopen(my $fh, $file, O_RDONLY|O_NOFOLLOW) or fail("cannot read $file: $!");
    binmode $fh;
    my $s = '';
    while (1) {
        my $n = read($fh, my $b, 8192); defined($n) or fail('read failed'); last unless $n;
        $s .= $b; length($s) <= 2097152 or fail('input too large');
    }
    close $fh; return $s;
}
sub decode_json {
    my $v = eval { $json->decode($_[0]) };
    !$@ && ref($v) eq 'HASH' or fail('invalid JSON object'); return $v;
}
sub initial {
    my ($lead, $reviewer, $job, $phase) = ('unassigned', 'unassigned', '', 'unassigned');
    if (-e "$dir/registration.json" || -l "$dir/registration.json") {
        my $r = decode_json(read_file("$dir/registration.json"));
        ($lead, $reviewer, $job) = @{$r}{qw(lead reviewer first_job)};
        text_value($job,12000) or fail('invalid registration first job');
        if (defined($lead) && $lead eq 'competition' && defined($reviewer) && $reviewer eq 'unassigned') {
            ($lead, $phase) = ('unassigned','submissions');
        } else {
            agent($lead) && agent($reviewer) && $lead ne $reviewer or fail('invalid initial roles');
            $phase = 'formed';
        }
    }
    return {protocol_version=>1, project_id=>$id, revision=>0, phase=>$phase,
        lead=>$lead, reviewer=>$reviewer, first_job=>$job, submissions=>{}, scores=>{}, history=>[]};
}
sub load_state {
    my $s = (-e $path || -l $path) ? decode_json(read_file($path)) : initial();
    # 2026-09-23 — protocol_version: 1: operational assignment leaves saved roles intact.
    $s->{work_mode}='dual' unless exists $s->{work_mode};
    $s->{active_agent}='unassigned' unless exists $s->{active_agent};
    $s->{mode_revision}=0 unless exists $s->{mode_revision};
    ($s->{protocol_version}//0)==1 && ($s->{project_id}//'') eq $id &&
      defined($s->{revision}) && $s->{revision} =~ /\A\d+\z/ &&
      ($s->{phase}//'') =~ /\A(?:unassigned|submissions|scoring|awaiting-operator|formed)\z/ &&
      ref($s->{submissions}) eq 'HASH' && ref($s->{scores}) eq 'HASH' && ref($s->{history}) eq 'ARRAY'
      or fail('invalid team state; restore it rather than restarting the competition');
    defined($s->{work_mode}) && !ref($s->{work_mode}) && defined($s->{active_agent}) && !ref($s->{active_agent}) &&
    defined($s->{mode_revision}) && !ref($s->{mode_revision}) &&
    ($s->{work_mode} eq 'dual' && $s->{active_agent} eq 'unassigned' ||
      $s->{work_mode} eq 'single' && agent($s->{active_agent}) && $s->{phase} =~ /\A(?:formed|unassigned)\z/) &&
      $s->{mode_revision} =~ /\A\d+\z/ && $s->{mode_revision}<=$s->{revision} &&
      ($s->{work_mode} eq 'dual' || $s->{mode_revision}>0)
      or fail('invalid operational assignment');
    if ($s->{phase} eq 'formed') {
        agent($s->{lead}) && agent($s->{reviewer}) && $s->{lead} ne $s->{reviewer} or fail('invalid team roles');
    } else {
        ($s->{lead}//'') eq 'unassigned' && ($s->{reviewer}//'') eq 'unassigned' or fail('premature team roles');
    }
    for my $a (keys %{$s->{submissions}}) {
        agent($a) && text_value($s->{submissions}{$a},100000) or fail('invalid stored submission');
    }
    for my $a (keys %{$s->{scores}}) {
        agent($a) && ref($s->{scores}{$a}) eq 'HASH' && ref($s->{scores}{$a}{ballot}) eq 'HASH'
          or fail('invalid stored evaluation');
        my $checked=ballot($s->{scores}{$a}{ballot});
        $json->encode($checked) eq $json->encode($s->{scores}{$a}) or fail('stored score totals do not match the evidence ballot');
    }
    my ($papers,$scores)=(scalar(keys %{$s->{submissions}}),scalar(keys %{$s->{scores}}));
    $scores==0 || $papers==2 or fail('scores without both submissions');
    $s->{phase} ne 'submissions' || ($papers<2 && $scores==0) or fail('invalid submission phase');
    $s->{phase} ne 'scoring' || ($papers==2 && $scores<2) or fail('invalid scoring phase');
    $s->{phase} ne 'awaiting-operator' || ($papers==2 && $scores==2) or fail('invalid decision phase');
    return $s;
}
sub view {
    my ($s) = @_;
    # Operational changes have an epoch, including A -> B -> A. Competition scores and
    # reaffirming unchanged roles must not invalidate loaded context or receipts.
    my ($prior,$epoch)=('',0);
    for my $h (@{$s->{history}}) {
        ref($h) eq 'HASH' or fail('invalid team history');
        my $sig=join('|',map {$h->{$_}//($_ eq 'work_mode'?'dual':'unassigned')} qw(lead reviewer work_mode active_agent));
        $epoch=$h->{revision} if $sig ne $prior && ($prior ne '' || ($h->{action}//'')=~/\A(?:set|decide|mode)\z/ || ($h->{phase}//'') eq 'formed');
        $prior=$sig;
    }
    $epoch=$s->{assignment_revision} if exists $s->{assignment_revision};
    defined($epoch) && !ref($epoch) && $epoch=~/\A\d+\z/ && $epoch<=$s->{revision} or fail('invalid assignment revision');
    return { (map {$_=>$s->{$_}} qw(protocol_version project_id revision phase lead reviewer work_mode active_agent mode_revision)), assignment_revision=>$epoch };
}
sub status {
    my ($s) = @_;
    my $v = view($s);
    $v->{submitted} = [sort keys %{$s->{submissions}}];
    $v->{scored} = [sort keys %{$s->{scores}}];
    $v->{authority} = 'state/team.json (initial defaults: state/registration.json)';
    print $json->encode($v);
}
sub ballot {
    my ($b) = @_;
    join(',',sort keys %$b) eq join(',',sort @agents) or fail('score both agents');
    my %totals;
    for my $a (@agents) {
        ref($b->{$a}) eq 'HASH' && join(',',sort keys %{$b->{$a}}) eq join(',',sort @criteria) or fail('use every rubric criterion exactly once');
        $totals{$a}=0;
        for my $k (@criteria) {
            my $v=$b->{$a}{$k};
            ref($v) eq 'HASH' && join(',',sort keys %$v) eq 'evidence,score' &&
              defined($v->{score}) && !ref($v->{score}) && $v->{score} =~ /\A[0-5]\z/ &&
              text_value($v->{evidence},12000) or fail('each criterion needs score 0..5 and nonempty evidence');
            $totals{$a} += $v->{score};
        }
    }
    my $winner=$totals{jaiharness}==$totals{'claude-code'} ? 'tie' : $totals{jaiharness}>$totals{'claude-code'} ? 'jaiharness' : 'claude-code';
    return {ballot=>$b, totals=>\%totals, winner=>$winner};
}
sub form_team {
    my ($s,$winner)=@_;
    $s->{phase}='formed'; $s->{lead}=$winner; $s->{reviewer}=$winner eq 'jaiharness' ? 'claude-code' : 'jaiharness';
}
my %commands = map {$_=>1} qw(status guide reveal submit score decide set mode);
$commands{$cmd} or fail('usage: mercury team status|guide|reveal|submit FILE|score FILE|decide AGENT|set AGENT|unassigned|mode single|jaiharness|claude-code|dual --expect-revision N --operator-request TEXT');
my $mutates = $cmd =~ /\A(?:submit|score|decide|set|mode)\z/;
@args == ($mutates ? ($cmd eq 'submit' || $cmd eq 'score' ? 1 : 5) : 0) or fail('wrong arguments; run mercury team guide');
-l $dir and fail('linked state directory');
# Read-only commands never allocate state.
if ($mutates && !-e $dir) { mkdir($dir,0700) or fail("cannot create state directory: $!") }
-e $dir && !-d $dir and fail('state is not a directory');
my $lock;
if ($mutates) {
    umask 0077;
    sysopen($lock,"$dir/team.lock",O_RDWR|O_CREAT|O_NOFOLLOW,0600) or fail("team lock: $!");
    -f $lock or fail('team lock is not regular');
    flock($lock,LOCK_EX) or fail('cannot lock team state');
}
my $s=load_state();
my $previous_assignment=join('|',map {$s->{$_}//''} qw(lead reviewer work_mode active_agent mode_revision));
$s->{assignment_revision}=view($s)->{assignment_revision};
if ($cmd eq 'status') { status($s); exit }
if ($cmd eq 'guide') {
    print encode('UTF-8', "Mercury competition and team guide\nPhase: $s->{phase}; revision: $s->{revision}\nFirst real task: $s->{first_job}\n");
    print <<'GUIDE';
Read project.md for the shared task, context and Operator hard rules. Both agents start unassigned.
During submissions independently investigate the first real task and develop the most complete
defensible solution: requirements, concrete changes/patch, evidence, failure cases, tests,
alternatives and remaining limitations. Use read-only investigation or your own isolated scratch;
do not edit the shared repo or create worktrees. Do not read the peer's pane, logs, notes, submission,
or state/team.json. This is procedural blindness within one OS account, not a security sandbox.
Save your solution in your own notes and run: mercury team submit /absolute/path/solution.md
Submissions are immutable. Tell your own log only that you submitted (no rationale or solution).
Use mercury team status; wait if the peer has not submitted. Once both exist: mercury team reveal
Independently evaluate BOTH solutions, including your own, without reading the peer's ballot.
Rubric: five equally weighted dimensions, integer 0..5 each (maximum 25):
understanding: task, constraints, assumptions and overlooked needs;
correctness: sound solution and risks addressed;
completeness: full scope and an actionable, integrated solution;
verification: evidence, failure-seeking tests and honest limitations;
maintainability: simplicity, durability and practical cost.
0 absent/unsupported; 1 major gaps; 2 partial; 3 adequate; 4 strong; 5 thorough and well evidenced.
Cite concrete passages/evidence per criterion. Do not reward length, confidence, speed or identity.
Write JSON with exactly jaiharness and claude-code keys; each contains all five criterion names,
each holding {"score": 0, "evidence": "specific reasons and evidence"}.
Commit once: mercury team score /absolute/path/scores.json
Log only the phase notice; ballots remain hidden until both are committed. Mercury derives each
winner from the totals. Agreement on the same non-tied winner forms the team automatically.
On tie or disagreement Claude, the bootstrap registrar, uses mercury team reveal to present both
evaluations and ask the Operator to choose; both wait. Then record their actual instruction:
mercury team decide jaiharness --expect-revision N --operator-request 'Operator chose Jaiharness because ...'
Never invent Operator approval. No unilateral winner, majority fiction, or endless debate.
After formation the lead coordinates implementation and the reviewer challenges and helps improve
it. Combine the best parts of BOTH solutions. Record a shared synthesis, acceptance criteria and
file claims in HANDOFF.md; resume normal collaboration and review, with no continued rivalry.
At any time, if the Operator explicitly requests a role change, either agent reads current status
and runs: mercury team set claude-code --expect-revision N --operator-request 'actual instruction'
This sets the complementary reviewer, ends any unfinished competition, and retains its evidence.
`set unassigned` clears both roles the same way. The Operator can also change roles on the
dashboard: Up/Down to the team row, Left/Right to choose, y to apply. Mercury then prompts both
agents with their new roles.
For a quick independent task, keep those roles and change the operational assignment:
mercury team mode single --expect-revision N --operator-request 'actual instruction'
Single defaults to the saved lead (Claude if unassigned). Use mode jaiharness or mode claude-code to
choose explicitly, and mode dual to restore normal lead/reviewer work. The dashboard team line
offers Single: Jaiharness, Single: Claude and Dual agents, alongside role choices. Confirm with y.
In single mode the selected agent works independently without peer review and can complete its
own task. The other agent must STAND DOWN: safely pause current work, release finished claims,
record unfinished work in its own log, then wait. Do not take over another agent's locks or shards.
Automatic handoff/review, peer wakes and plan walking are suspended; explicit document saving uses
the active agent. Both panes remain open. New mode notices wait for safe input if an agent is busy.
The mode persists until changed, including across launches. Dual restores the saved role pair;
recheck current HANDOFF and status before continuing, never replay completed tasks.
state/team.json is authoritative; do not hand-edit it or registration.json. project.md may summarize
the assignment by linking that authority. Historical roles do not override current team status.
Notify the peer via your own handoff log. Update the current HANDOFF with the baton holder's agreement,
finish or release outstanding file claims safely, and reread status before starting the next action.
Role changes never rewrite another agent's shards or silently transfer a file lock or active task.
GUIDE
    exit;
}
if ($cmd eq 'reveal') {
    keys(%{$s->{submissions}})==2 or fail('both submissions must be committed before reveal');
    my $v={submissions=>$s->{submissions}};
    $v->{scores}=$s->{scores} if keys(%{$s->{scores}})==2;
    print $json->encode($v); exit;
}
my $reason='';
if ($cmd eq 'submit' || $cmd eq 'score') {
    agent($actor) or fail('submit and score require the bound MERCURY_AGENT identity');
    my $bucket=$cmd eq 'submit' ? 'submissions' : 'scores';
    $s->{phase} eq ($cmd eq 'submit' ? 'submissions' : 'scoring') or fail('not the current competition phase');
    !exists($s->{$bucket}{$actor}) or fail('already committed; revisions are refused');
    my $input=read_file($args[0]);
    if ($cmd eq 'submit') {
        my $body;
        $body=eval { decode('UTF-8',$input,FB_CROAK) };
        !$@ && text_value($body,100000) or fail('submission must be UTF-8 text, at most 100000 characters');
        $s->{submissions}{$actor}=$body;
        $s->{phase}='scoring' if keys(%{$s->{submissions}})==2;
    } else {
        $s->{scores}{$actor}=ballot(decode_json($input));
        if (keys(%{$s->{scores}})==2) {
            my ($a,$b)=map {$s->{scores}{$_}{winner}} @agents;
            if ($a eq $b && agent($a)) {form_team($s,$a); $reason="Independent evaluations agree: $a"}
            else {$s->{phase}='awaiting-operator'; $reason='Independent evaluations tie or disagree'}
        }
    }
} else {
    my ($winner,$flag,$revision,$request,$instruction)=@args;
    my $clear = $cmd eq 'set' && defined($winner) && $winner eq 'unassigned';
    ($clear || agent($winner) || $cmd eq 'mode' && $winner =~ /\A(?:single|dual)\z/) && $flag eq '--expect-revision' && $revision =~ /\A\d+\z/ &&
      $request eq '--operator-request' && text_value($instruction,12000) or fail('supply agent, expected revision and actual Operator instruction');
    $revision == $s->{revision} or fail('team changed meanwhile; read status and reconsider the Operator request');
    $cmd ne 'decide' || $s->{phase} eq 'awaiting-operator' or fail('no competition decision is awaiting the Operator');
    !$actor || agent($actor) or fail('invalid agent identity');
    $reason=$instruction;
    if ($cmd eq 'mode') {
        $s->{phase} =~ /\A(?:formed|unassigned)\z/ or fail('finish team selection before changing operational mode');
        my $active=$winner eq 'single' ? (agent($s->{lead})?$s->{lead}:'claude-code') : $winner;
        @{$s}{qw(work_mode active_agent mode_revision)}=($winner eq 'dual'?'dual':'single',$winner eq 'dual'?'unassigned':$active,$s->{revision}+1);
    } elsif ($clear) { @{$s}{qw(phase lead reviewer)}=('unassigned','unassigned','unassigned') } else { form_team($s,$winner) }
}
$s->{assignment_revision}=$s->{revision}+1 if join('|',map {$s->{$_}//''} qw(lead reviewer work_mode active_agent mode_revision)) ne $previous_assignment;
$s->{revision}++;
push @{$s->{history}}, {revision=>$s->{revision}, action=>$cmd, author=>$actor||'operator',
    updated=>strftime('%Y-%m-%dT%H:%M:%SZ',gmtime), reason=>$reason, phase=>$s->{phase}, lead=>$s->{lead}, reviewer=>$s->{reviewer}, work_mode=>$s->{work_mode}, active_agent=>$s->{active_agent}};
my ($out,$stage)=tempfile('.team.XXXXXX',DIR=>$dir,UNLINK=>1);
my $encoded=$json->encode($s);
length($encoded)<=2097152 or fail('team history exceeds storage limit; retain it and ask the Operator to archive it');
binmode $out; print {$out} $encoded or fail('cannot write team state');
close $out or fail('cannot close team state');
rename($stage,$path) or fail("cannot publish team state: $!");
status($s);
