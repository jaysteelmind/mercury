#!/usr/bin/env perl
# 2026-09-21 — protocol_version: 1
# 2026-09-22 — protocol_version: 1: Operator may clear roles (set unassigned)
# 2026-12-09 — protocol_version: 1: team roster (agentchange S2a, packaging/roster.pl). Participant ids come
# from the roster, not a fixed pair: live roles need an ACTIVE participant, retained competition evidence a
# KNOWN one. A state that knows any nondefault participant is written as protocol_version 2 (older
# team.pl refuses it) and never lowered. `roster` reads it; `begin-launch` (Operator/launcher only)
# reserves and activates both seats' incarnations and bumps only roster_revision.
# One atomic state record; gated views provide procedural blindness, not an OS sandbox.
use strict;
use warnings;
use JSON::PP ();
use Digest::SHA qw(sha256_hex);
use Encode qw(encode decode FB_CROAK);
use Fcntl qw(:DEFAULT :flock O_NOFOLLOW F_GETFD F_SETFD FD_CLOEXEC);
use File::Temp qw(tempfile);
use File::Spec;
use IO::Handle;
use POSIX qw(strftime);
use FindBin qw($RealBin);
require "$RealBin/roster.pl";
require "$RealBin/team-model.pl";
require "$RealBin/bootstrap.pl";
require "$RealBin/agent-change.pl";
require "$RealBin/project-format.pl";
my ($collab, $id, $cmd, @args) = @ARGV;
sub check_format {
    my $checked=eval {MercuryProjectFormat::assert_project({collab=>$collab,project_id=>$id})};
    !$@ or do {print STDERR $@;exit 2};
    return $checked;
}
$collab=eval {MercuryProjectFormat::canonical_collab($collab)};
!$@ or do {print STDERR $@;exit 2};
$id=check_format();
$cmd //= 'status';
my $json = JSON::PP->new->utf8->canonical->pretty;
my ($KINDS,$kinds_error) = MercuryRoster::kinds(File::Spec->catdir($RealBin,'..'));
my $R;   # the roster in force (stored, or the implicit default)
my $actor = $ENV{MERCURY_AGENT} // '';
my $dir = "$collab/state";
my $path = "$dir/team.json";
sub fail { die "mercury team: $_[0]\n" }
$KINDS or fail("agent-kind registry: $kinds_error");
sub agent { $R && MercuryRoster::active($R,$_[0]) }
sub known_agent { $R && MercuryRoster::known($R,$_[0]) }
# The competition's own pair: fixed at the first submission (stored when not the default pair). Before any
# paper or score exists it is the current active pair; with evidence and no stored pair, the default pair.
sub competitors {return MercuryTeamModel::competitors($_[0],$R,$KINDS)}
sub text_value {return MercuryTeamModel::text_value(@_)}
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
    my $s;
    if (-e $path || -l $path) { $s=decode_json(read_file($path)); ref($s->{roster}//{}) eq 'HASH' or fail('invalid team roster') }
    else { $R=MercuryRoster::default_roster($KINDS); $s=initial() }
    my $n=MercuryTeamModel::normalize($s,$id,$KINDS);
    $R=$n->{roster};return $n->{state};
}
sub view {return MercuryTeamModel::view($_[0],$R)}
sub status {print $json->encode(MercuryTeamModel::status($_[0],$R))}
sub ballot {return MercuryTeamModel::ballot(@_)}
sub form_team {
    my ($s,$winner)=@_;
    $s->{phase}='formed'; $s->{lead}=$winner; $s->{reviewer}=MercuryRoster::peer($R,$winner) // fail('lead is not an active participant');
}
# roster-peek (agentchange S3c-2 r2): the roster for OPTIONAL diagnostics. It never waits on team.lock and never
# recovers a pending bootstrap adoption: pending (or a lock it would need) fails at once and nothing is written.
my %commands = map {$_=>1} qw(status guide reveal submit score decide set mode roster roster-peek restart-change begin-launch complete-bootstrap change-reserve);
my $dual=$cmd =~ /^(?:restart-change|begin-launch)$/ && @args>4 && $args[-1] eq '--dual';
pop @args if $dual;
my $initial_pair;
if ($cmd eq 'begin-launch' && @args==5 && $args[-1] =~ /\A--initial-pair=([a-z]+,[a-z]+)\z/) {
    $initial_pair=$1; pop @args;
}
my $move_to;
if ($cmd eq 'restart-change' && @args==5 && $args[-1] =~ /\A(?:left|right)(?::[a-z]+)?\z/) {
    $move_to=pop @args;
}
my $compact=$cmd eq 'roster-peek' && @args==1 && $args[0] eq '--compact';
@args=() if $compact;
my $roster_output=$compact ? JSON::PP->new->utf8->canonical : $json;
$commands{$cmd} or fail('usage: mercury team status|guide|reveal|roster|submit FILE|score FILE|decide AGENT|set AGENT|unassigned|mode single|AGENT|dual --expect-revision N --operator-request TEXT|begin-launch --launch ID --expect-roster-revision N');
my $mutates = $cmd =~ /\A(?:submit|score|decide|set|mode|restart-change|begin-launch|change-reserve)\z/;
@args == ($mutates ? ($cmd eq 'submit' || $cmd eq 'score' ? 1 : $cmd eq 'change-reserve' ? 6 : $cmd =~ /^(begin-launch|restart-change)$/ ? 4 : 5) : 0) or fail('wrong arguments; run mercury team guide');
$cmd ne 'change-reserve' || !$actor or fail('change-reserve is internal to the controller');
-l $dir and fail('linked state directory');
# Read-only commands never allocate state.
if ($mutates && !-e $dir) { mkdir($dir,0700) or fail("cannot create state directory: $!") }
-e $dir && !-d $dir and fail('state is not a directory');
# agentchange S2d-3 (S2 plan r3 P4, B1/B2): the bootstrap phase. A PROVISIONAL record's launch authority is the
# provisional roster (begin-launch writes it; roster reads it). A READY record that still has a provisional roster is
# an unfinished adoption: any team command recovers it first, under exclusive team.lock (B2). `complete-bootstrap` is
# the internal (I) continuation of finalization: only on an inherited, verified exclusive team.lock descriptor.
# r2: the inherited descriptor is examined only on that internal route (R1: an ordinary caller's inherited SHARED lock is
# never touched); phase and pending state are read only AFTER the lock is held (R2); the caller and the requested verb
# are admitted before any recovery publication (R4), including the bound caller's project (R6).
my $ppath = "$dir/" . MercuryBootstrap::file();
my ($rstate, $pending);
sub refresh_phase { $rstate = MercuryBootstrap::record_state($collab) // ''; $pending = $rstate eq 'ready' && (-e $ppath || -l $ppath) }
my $lock;
sub take_lock {   # BLOCK: wait; otherwise LOCK_NB (returns 0 when it would wait)
    my ($block)=@_;
    umask 0077;
    sysopen($lock,"$dir/team.lock",O_RDWR|O_CREAT|O_NOFOLLOW,0600) or fail("team lock: $!");
    -f $lock or fail('team lock is not regular');
    if(flock($lock, $block ? LOCK_EX : LOCK_EX|LOCK_NB)){
        check_format();return 1;
    }
    $block and fail('cannot lock team state');
    close $lock; undef $lock; return 0;
}
if ($cmd eq 'restart-change') {require "$RealBin/agent-admission.pl"}
if ($cmd eq 'complete-bootstrap' || $cmd eq 'change-reserve') {
    $lock = MercuryBootstrap::inherited_ex_lock($collab) or fail('complete-bootstrap is internal to finalization: it requires the inherited exclusive team lock');
    check_format();
} elsif ($cmd eq 'restart-change') {
    take_lock(0) or fail('team busy; retry after shutdown');
    no warnings 'once';
    $MercuryAdmission::deadline=MercuryAdmission::admission_deadline();
} elsif ($mutates) {
    take_lock(1);
} elsif ($cmd eq 'roster-peek' && (-e $ppath || -l $ppath)) {
    fail('roster unavailable: a bootstrap adoption is pending (roster-peek never recovers it)');
} elsif (-e $ppath || -l $ppath) {
    # A read that may have to recover a pending adoption. A caller that passes a team lock of its own (a bound writer
    # holding it shared) must not wait on itself: it tries once, and a pending adoption it cannot take is refused below.
    take_lock(!defined $ENV{MERCURY_TEAM_LOCK_FD});
}
refresh_phase();
if ($initial_pair) {
    !$actor && !$pending && ($rstate eq 'ready' || $rstate eq 'provisional')
      or fail('initial pair requires a fresh project');
    for my $file ($path,$ppath,"$dir/workflow.json","$dir/live/shutdown.json") {
        !-e $file && !-l $file or fail('project already has launch or team state');
    }
}
if ($cmd eq 'restart-change') {
    !$actor && !$pending && $rstate eq 'ready' or fail('Operator restart requires a ready project');
}
if ($cmd eq 'change-reserve') {
    $rstate eq 'ready' && !$pending or fail('change-reserve requires a ready project without pending bootstrap');
}
if ($cmd eq 'complete-bootstrap') {
    $pending or fail('no pending bootstrap adoption (the record is not ready with a provisional roster)');
}
if ($pending && $cmd eq 'roster-peek') { fail('roster unavailable: a bootstrap adoption is pending (roster-peek never recovers it)') }
if ($pending && !$lock) {
    take_lock(!defined $ENV{MERCURY_TEAM_LOCK_FD})
      or fail('a bootstrap adoption is pending and the team lock is held by this caller; run any team command outside it to complete the adoption');
    refresh_phase();
}
if (($mutates && $cmd ne 'change-reserve') || $pending || $cmd eq 'complete-bootstrap') {
    my $store=MercuryChange::held_store($collab,$id,$KINDS,$lock,'exclusive');
    MercuryChange::assert_mutation($store,"team $cmd");
}
sub crash_after { my ($n)=@_; if (($ENV{MERCURY_BOOTSTRAP_CRASH_AFTER}//'') eq $n) { print STDERR "mercury team: crash injected after step $n\n"; exit 9 } }
sub sync_dir { sysopen(my $dh,$dir,O_RDONLY|O_NOFOLLOW) or fail('cannot open state directory for sync'); $dh->sync or fail('state directory sync failed'); close $dh }
sub write_durable {   # PATH, BYTES: staged, synced, renamed, directory synced
    my ($p,$bytes)=@_;
    my ($out,$stage)=tempfile('.team.XXXXXX',DIR=>$dir,UNLINK=>1);
    binmode $out; print {$out} $bytes or fail('cannot write state');
    $out->flush && $out->sync or fail('cannot sync state'); close $out or fail('cannot close state');
    rename($stage,$p) or fail("cannot publish state: $!"); sync_dir();
}
if ($rstate eq 'provisional') {
    if ($cmd eq 'roster' || $cmd eq 'roster-peek') {
        my ($pr,$perr)=MercuryBootstrap::read_provisional($collab,$KINDS); !defined($perr) or fail($perr);
        my %r = $pr ? (%$pr, phase=>'bootstrap') : (%{MercuryRoster::default_roster($KINDS)}, implicit=>JSON::PP::true);
        print $roster_output->encode(\%r); exit;
    }
    if ($cmd eq 'begin-launch') {
        # The provisional launch (U: the launcher/Operator only): the same transition as a registered launch, written to
        # the provisional roster; team.json is never written before registration.
        !$actor or fail('begin-launch is reserved for the launcher; a bound agent may not run it');
        my ($lf,$launch,$ef,$expect)=@args;
        $lf eq '--launch' && MercuryRoster::launch_ok($launch) && $ef eq '--expect-roster-revision' && defined($expect) && $expect =~ /\A\d+\z/
          or fail('supply --launch ID and --expect-roster-revision N');
        my ($pr,$perr)=MercuryBootstrap::read_provisional($collab,$KINDS); !defined($perr) or fail($perr);
        $pr //= $initial_pair ? MercuryRoster::initial_pair($KINDS,$initial_pair) : MercuryRoster::default_roster($KINDS);
        $expect == $pr->{roster_revision} or fail('roster changed meanwhile; read mercury team roster and retry');
        !MercuryRoster::launch_used($pr,$launch) or fail('launch id already used; every launch needs a new id');
        my $n=MercuryRoster::begin_launch($pr,$launch);
        my $e=MercuryRoster::validate($n,$KINDS); !defined($e) or fail("roster invariant: $e");
        my %out=(%$n, phase=>'bootstrap');
        write_durable($ppath, JSON::PP->new->utf8->canonical->pretty->encode(\%out));
        print $json->encode(\%out); exit;
    }
}
# prior_team_conflict(PROVISIONAL_ROSTER) -> undef when state/team.json is valid team state of this project (load_state)
# carrying exactly that roster; else the reason.
sub prior_team_conflict {
    my ($pr)=@_;
    return 'team state is a link or not a regular file' if -l $path || !-f $path;
    my $t=eval { my $x=load_state(); view($x); $x };   # r3: the complete ordinary reader (history, assignment revision)
    return 'existing team state is invalid ('.(($@//'')=~s/\Amercury team: //r=~s/\s+\z//r).')' unless $t;
    return 'team state exists and does not carry this launch\'s provisional roster' unless exists $t->{roster} && MercuryBootstrap::same($t->{roster},$pr);
    return undef;
}
# record_barrier(): r3 (R5a/R5b) — every adoption attempt (first finalization, a finalizer retry, or a team command's
# recovery) first re-establishes the step-2 durability it builds on: the ready record's content and its directory entry,
# and for an import the placed provenance copy's content and the imports/ entry. A failing barrier refuses before any
# publication or cleanup, so the provisional roster (the recovery evidence) is kept.
sub record_barrier {
    my $syn=sub { my ($p,$what)=@_; sysopen(my $h,$p,O_RDONLY|O_NOFOLLOW) or fail("bootstrap adoption: cannot open $what for sync ($!); the provisional roster is kept");
        $h->sync or fail("bootstrap adoption: $what could not be confirmed durable ($!); the provisional roster is kept"); close $h };
    # r4 (R5b): whether this transaction is an import comes from the validated ready record (created_by: import), not
    # from what happens to be on disk. An import REQUIRES its provenance: imports/ a real directory and the copy a regular
    # file; missing, linked or nonregular evidence is a named refusal, preserved as found. A registration has none.
    my $copy="$collab/imports/$id-dossier.md";
    if ((MercuryBootstrap::record_field($collab,'created_by')//'') eq 'import') {
        -d "$collab/imports" && !-l "$collab/imports"
          or fail("bootstrap adoption: this import's provenance directory $collab/imports is missing, linked or not a directory; nothing was adopted (the provisional roster and all evidence are kept as found)");
        -f $copy && !-l $copy
          or fail("bootstrap adoption: this import's provenance copy $copy is missing, linked or not a regular file; nothing was adopted (the provisional roster and all evidence are kept as found)");
        $syn->($copy,'the import provenance copy'); $syn->("$collab/imports",'the imports directory');
    }
    $syn->("$collab/project.md",'the ready project record');
    $syn->($collab,'the project directory');
}
# complete_bootstrap(): steps 3-5 of the finalization transition (S2 plan r3 P4), idempotent, under the exclusive lock.
sub complete_bootstrap {
    my ($pr,$perr)=MercuryBootstrap::read_provisional($collab,$KINDS);
    !defined($perr) or fail("pending bootstrap: $perr");
    $pr or fail('no provisional roster to adopt');
    record_barrier();
    # 3. team.json: the registration's initial state plus the provisional roster (phase dropped), or a matching one.
    if (-e $path || -l $path) {
        # r2 (R3): a prior team state is accepted only when it is complete, valid, this project's own (the normal
        # validator), and carries exactly this transaction's roster.
        my $why=prior_team_conflict($pr);
        !defined($why) or fail("bootstrap adoption conflict: $why (nothing was overwritten; the provisional roster is kept)");
    } else {
        $R=$pr; my $s0=initial(); $s0->{roster}=$pr;
        $s0->{protocol_version}=2 if MercuryRoster::nondefault($pr,$KINDS);
        write_durable($path, $json->encode($s0));
    }
    crash_after(3);
    # 4. workflow state for the same launch: the internal workflow route on this descriptor.
    my $flags=fcntl($lock,F_GETFD,0); fcntl($lock,F_SETFD,$flags & ~FD_CLOEXEC) or fail('cannot pass the team lock');
    local $ENV{MERCURY_TEAM_LOCK_FD}=fileno($lock);
    system($^X,"$RealBin/workflow.pl",$collab,$id,'adopt-launch')==0 or fail('bootstrap adoption: the workflow launch could not be adopted (the provisional roster is kept)');
    crash_after(4);
    # 5. only when record, team roster and workflow launch are verified consistent is the provisional roster removed.
    # The workflow state was validated in full by adopt-launch just now (and cannot change: its writers need team.lock).
    my $w=eval { decode_json(read_file("$dir/workflow.json")) } // {};
    (MercuryBootstrap::record_state($collab)//'') eq 'ready' && !defined(prior_team_conflict($pr)) && ($w->{launch}//'') eq $pr->{launch_id}
      or fail('bootstrap adoption could not be verified; the provisional roster is kept');
    unlink($ppath) or fail("cannot remove the adopted provisional roster: $!"); sync_dir();
    crash_after(5);
}
# admit_bootstrap(): R4/R6 — the caller and verb of a command that would recover (or continue) a pending adoption are
# admitted under the held lock before anything is published: a launcher-only verb from a bound agent, a caller bound to
# another project, or a stale/foreign binding of the transaction's roster is refused with the records unchanged.
sub admit_bootstrap {
    !($cmd eq 'begin-launch' && $actor ne '') or fail('begin-launch is reserved for the launcher; a bound agent may not run it');
    my ($tok,$twhy)=MercuryBootstrap::bound_target($collab,$id);
    $tok or fail("binding refused ($twhy); this agent is bound to another project");
    my ($pr,$perr)=MercuryBootstrap::read_provisional($collab,$KINDS);
    !defined($perr) or fail("pending bootstrap: $perr");
    $pr or fail('no provisional roster to adopt');
    my ($ok,$why)=MercuryRoster::assert_bootstrap($pr,{actor=>$actor,seat=>$ENV{MERCURY_SEAT},incarnation=>$ENV{MERCURY_INCARNATION},launch=>$ENV{MERCURY_LAUNCH_ID}});
    $ok or fail("binding refused ($why); this agent is not the current occupant of its seat".($why eq 'restart-required'?' - restart Mercury':''));
}
if ($pending) { admit_bootstrap(); complete_bootstrap() }
if ($cmd eq 'complete-bootstrap') { print "mercury team: bootstrap adopted\n"; exit }
my $s=load_state();
# agentchange S2c: a bound caller (MERCURY_AGENT set) of a team mutation must be the exact current binding
# (MercuryRoster::assert_bound), checked while this command holds team.lock exclusively through its
# publication. Workflow writers hold team.lock shared, so the workflow launch read here cannot change.
if ($mutates && $actor ne '') {
    my $wl;
    my $wp="$dir/workflow.json";
    if (-e $wp || -l $wp) {
        my $w=decode_json(read_file($wp));
        $wl=$w->{launch};
    }
    my ($ok,$why)=MercuryRoster::assert_bound($R,{actor=>$actor,seat=>$ENV{MERCURY_SEAT},incarnation=>$ENV{MERCURY_INCARNATION},
        launch=>$ENV{MERCURY_LAUNCH_ID},workflow_launch=>$wl});
    $ok or fail("binding refused ($why); this agent is not the current occupant of its seat".($why eq 'restart-required'?' - restart Mercury':''));
}
my $previous_assignment=join('|',map {$s->{$_}//''} qw(lead reviewer work_mode active_agent mode_revision));
$s->{assignment_revision}=view($s)->{assignment_revision} unless $cmd eq 'change-reserve';
if ($cmd eq 'status') { status($s); exit }
if ($cmd eq 'roster' || $cmd eq 'roster-peek') {
    my %r=%$R; $r{implicit}=JSON::PP::true unless exists $s->{roster};
    print $roster_output->encode(\%r); exit;
}
sub publish {
    my ($s)=@_;
    # The version fence: knowing any nondefault participant makes the state protocol 2 (never lowered).
    $s->{protocol_version}=2 if MercuryRoster::nondefault($R,$KINDS);
    my ($out,$stage)=tempfile('.team.XXXXXX',DIR=>$dir,UNLINK=>1);
    my $encoded=$json->encode($s);
    length($encoded)<=2097152 or fail('team history exceeds storage limit; retain it and ask the Operator to archive it');
    # Durable publication: the staged bytes reach storage before the rename, and the directory entry after
    # it, before success is reported (incarnation reservations must never be lost and reused). A failure
    # before the rename publishes nothing; after it the state is visible but unconfirmed, so the command
    # fails and the next allocation conservatively skips past it.
    binmode $out; print {$out} $encoded or fail('cannot write team state');
    # SYNC_POINT_FILE
    $out->flush && $out->sync or fail('cannot sync team state');
    close $out or fail('cannot close team state');
    rename($stage,$path) or fail("cannot publish team state: $!");
    # SYNC_POINT_DIR
    sysopen(my $dh,$dir,O_RDONLY|O_NOFOLLOW) or fail('team state published but its directory cannot be opened for sync; not confirmed durable');
    $dh->sync or fail('team state published but not confirmed durable (directory sync failed)');
    close $dh;
}
if ($cmd eq 'change-reserve') {
    # The controller has already durably journaled the exact intent under this EX
    # lock. No active tuple, role, task or workflow projection changes at reservation.
    require "$RealBin/agent-change.pl";
    my ($cf,$change,$af,$attempt,$ef,$expect)=@args;
    $cf eq '--change' && $af eq '--expect-attempt' && $ef eq '--expect-roster-revision'
      && MercuryRoster::_int($expect) or fail('invalid internal reservation arguments');
    my $store=MercuryChange::inherited_store($collab,$id,$KINDS);
    my $journal=MercuryChange::read_current($store) or fail('no durable change intent');
    $journal->{change_id} eq $change && ($journal->{current_attempt}//'') eq $attempt
      && $journal->{phase} =~ /\A(?:reserving|reserved)\z/ or fail('reservation intent is not current');
    my $receipt=$journal->{attempts}[0]{reservation};
    $expect == $receipt->{base_revision} && $R->{launch_id} eq $journal->{launch_id} or fail('reservation authority conflict');
    my $a=$journal->{authority};my $v=view($s);
    for my $key(qw(assignment_revision mode_revision work_mode active_agent lead reviewer)) {
        my ($actual,$expected)=($v->{$key},$a->{$key});
        ($actual//'') eq ($expected//'') or fail('team assignment changed after admission');
    }
    $s->{revision}==$a->{team_revision} or fail('team revision changed after admission');
    MercuryChange::workflow_authority_digest(MercuryChange::decode(MercuryChange::read_file($store,"$dir/workflow.json")),
        $journal->{staying_tuple}{participant}) eq $journal->{admission}{workflow}
      or fail('workflow changed after admission');
    MercuryChange::reconfirm($store,$journal);
    my $match=MercuryRoster::lookup_change_attempt($R,$KINDS,$attempt);
    if($match->{state} eq 'unpublished' && MercuryChange::same($match->{receipt},$receipt)) {
        # A prior rename may have succeeded even if its sync/result failed. Reconfirm
        # both barriers before reporting an idempotent reservation; never allocate again.
        MercuryChange::sync_path($store,$path);MercuryChange::sync_path($store,$dir);
        print $json->encode($receipt);exit;
    }
    $match->{state} eq 'unknown' && $journal->{phase} eq 'reserving' or fail('reservation receipt conflict');
    sha256_hex(MercuryChange::read_file($store,$path)) eq $journal->{admission}{team}
      or fail('team changed after admission');
    my $result=MercuryRoster::reserve_change_attempt($R,$KINDS,{change_id=>$change,launch_id=>$journal->{launch_id},
        seat=>$journal->{seat},%{$journal->{target}},attempt_kind=>'initial',expect_revision=>$expect});
    MercuryChange::same($result->{receipt},$receipt) or fail('roster reservation differs from journal intent');
    $R=$s->{roster}=$result->{roster};publish($s);
    print $json->encode($receipt);exit;
}
if ($cmd eq 'restart-change') {
    require Cwd;
    MercuryAdmission::check_budget();
    require "$RealBin/restart-change.pl";
    my ($launch,$expect,$seat,$kind)=@args;
    my $store=MercuryChange::held_store($collab,$id,$KINDS,$lock,'exclusive');
    MercuryAdmission::with_durable_state($store,Cwd::abs_path("$RealBin/.."),{
        seat=>$seat,kind=>$kind,expect_roster_revision=>$expect,operator_request=>defined($move_to)?"set $seat to $kind and $move_to":"--replace-seat $seat $kind"
    },sub {
        my ($snapshot,$hold)=@_;
        if (defined $move_to) {
            my $other=$snapshot->{staying_tuple}{participant};
            !grep {$_->{owner} eq $other} @{$snapshot->{claims}}
                or fail('Release edit claims on both seats before changing the pair.');
        }
        my $checked=sub {
            my ($name)=@_;
            my %seen;
            my $bytes=MercuryAdmission::observe($store,$name,\%seen);
            MercuryChange::same($seen{$name},$snapshot->{evidence}{$name}) or fail("changed evidence: $name");
            return MercuryChange::decode($bytes);
        };
        my $shutdown=$checked->('state/live/shutdown.json');
        my $stopped=0;
        if (($shutdown->{launch_id}//'') ne $R->{launch_id}) {
            my $snapshot="roster $R->{roster_revision}\n";
            for my $side (qw(left right)) {
                my $seat=$R->{seats}{$side};
                $snapshot.=join(' ',$side,@$seat{qw(participant kind incarnation)})."\n";
            }
            my $watch=MercuryAdmission::observe_optional($store,'state/live/team-watch-launch',{});
            my $last=MercuryAdmission::observe_optional($store,'state/live/roster.snapshot',{});
            my $session=MercuryAdmission::observe($store,'state/live/session',{});
            my $owner=MercuryAdmission::observe($store,'state/live/launch.claim/claim',{});
            ($watch//'') eq "$R->{launch_id}\n" && ($last//'') eq $snapshot &&
              $session =~ /\A([A-Za-z0-9_.-]+)\n\z/ && $owner =~ /^session: \Q$1\E$/m
                or fail('Cannot confirm the last launch stopped. Open the saved pair and use Mercury shutdown before switching.');
            $stopped=1;
        }
        my $pair=MercuryRestart::prepare({
            team=>$checked->('state/team.json'),workflow=>$checked->('state/workflow.json'),
            shutdown=>$shutdown,stopped_snapshot=>$stopped,hold=>$hold,collab=>$collab,id=>$id,
            launch=>$launch,expect=>$expect,seat=>$seat,kind=>$kind,move_to=>$move_to,dual=>$dual
        },$KINDS);
        my $claim=MercuryAdmission::observe($store,'state/live/launch.claim/claim',{});
        my $parent=getppid();
        $claim =~ /^pid: \Q$parent\E$/m && $claim =~ /^launch_id: \Q$launch\E$/m
          or fail('launcher claim mismatch');
        for my $name(qw(instance.md mercury-live.pid)) {
            !-e "$dir/live/$name" && !-l "$dir/live/$name" or fail('runtime still present');
        }
        # The reset is valid under both rosters. Keep the old launch until
        # workflow boot, so a failure before team publication permits retry.
        my $bridge=$pair->{workflow};
        $bridge->{launch}=$R->{launch_id};
        MercuryWorkflowModel::check_state($bridge,$id,$R);
        my $bytes=$json->encode($bridge);
        length($bytes)<=2097152 && length($json->encode($pair->{team}))<=2097152 or fail('state size limit');
        MercuryAdmission::check_budget();
        if ($hold) {
            # Never overwrite an existing checkpoint. A retry reuses identical bytes.
            for my $field (qw(workflow handoff)) {
                my $name=$field eq 'workflow'?'state/workflow.json':'HANDOFF.md';
                my $raw=MercuryAdmission::observe($store,$name,{});
                sha256_hex($raw) eq $hold->{$field} or fail("changed evidence: $name");
                my $dest="$dir/restart-$hold->{$field}";
                my ($out,$tmp)=tempfile('.restart.XXXXXX',DIR=>$dir,UNLINK=>1);
                binmode $out;
                print {$out} $raw or fail('checkpoint write failed');
                $out->flush && $out->sync && close($out) or fail('checkpoint sync failed');
                link($tmp,$dest) || (!-l $dest && -f $dest && MercuryChange::read_file($store,$dest) eq $raw)
                    or fail('checkpoint collision');
                unlink($tmp) or fail('cannot finish checkpoint');
                sync_dir();
            }
        }
        write_durable("$dir/workflow.json",$bytes);
        $R=$pair->{team}{roster};
        publish($pair->{team});
    },1);
    print $json->encode($R); exit;
}
if ($cmd eq 'begin-launch') {
    # A new Mercury launch: reserve and activate both seats' next incarnations in one transition. The
    # launcher/Operator route only (U); only explicit pair selection changes a saved solo mode.
    !$actor or fail('begin-launch is reserved for the launcher; a bound agent may not run it');
    my ($lf,$launch,$ef,$expect)=@args;
    $lf eq '--launch' && MercuryRoster::launch_ok($launch) && $ef eq '--expect-roster-revision' && defined($expect) && $expect =~ /\A\d+\z/
      or fail('supply --launch ID and --expect-roster-revision N');
    $expect == $R->{roster_revision} or fail('roster changed meanwhile; read mercury team roster and retry');
    !MercuryRoster::launch_used($R,$launch) or fail('launch id already used; every launch needs a new id');
    if ($initial_pair) {
        $s->{phase} eq 'unassigned' or fail('existing assignment requires the saved pair');
        $R=MercuryRoster::initial_pair($KINDS,$initial_pair);
    }
    if ($dual && $s->{work_mode} eq 'single') {
        $s->{phase} =~ /^(?:formed|unassigned)$/ or fail('finish team selection before changing operational mode');
        $s->{work_mode}='dual'; $s->{active_agent}='unassigned';
        $s->{mode_revision}=$s->{assignment_revision}=++$s->{revision};
        push @{$s->{history}}, {action=>'mode',author=>'operator',updated=>strftime('%Y-%m-%dT%H:%M:%SZ',gmtime),
            reason=>'Explicit pair selection', map {$_=>$s->{$_}} qw(revision phase lead reviewer work_mode active_agent)};
    }
    $s->{roster}=MercuryRoster::begin_launch($R,$launch);
    my $e=MercuryRoster::validate($s->{roster},$KINDS); !defined($e) or fail("roster invariant: $e");
    publish($s);
    print $json->encode($s->{roster}); exit;
}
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
Write JSON with exactly codex and claude-code keys; each contains all five criterion names,
each holding {"score": 0, "evidence": "specific reasons and evidence"}.
Commit once: mercury team score /absolute/path/scores.json
Log only the phase notice; ballots remain hidden until both are committed. Mercury derives each
winner from the totals. Agreement on the same non-tied winner forms the team automatically.
On tie or disagreement Claude, the bootstrap registrar, uses mercury team reveal to present both
evaluations and ask the Operator to choose; both wait. Then record their actual instruction:
mercury team decide codex --expect-revision N --operator-request 'Operator chose Codex because ...'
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
Single defaults to the saved lead (Claude if unassigned). Use mode codex or mode claude-code to
choose explicitly, and mode dual to restore normal lead/reviewer work. The dashboard team line
offers Single: Codex, Single: Claude and Dual agents, alongside role choices. Confirm with y.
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
    if ($cmd eq 'submit' && !keys %{$s->{submissions}}) {
        # The first paper fixes the competition's pair: the current active participants. The default pair is
        # implicit (not written), so default projects keep their exact pre-roster state.
        my @pair=sort(MercuryRoster::active_ids($R));
        if (join(',',@pair) eq join(',',sort(MercuryRoster::default_ids($KINDS)))) { delete $s->{competition} }
        else { $s->{competition}={participants=>\@pair} }
    }
    {my %pair=map {$_=>1} competitors($s); $pair{$actor} or fail('not a participant of this competition')}
    if ($cmd eq 'submit') {
        my $body;
        $body=eval { decode('UTF-8',$input,FB_CROAK) };
        !$@ && text_value($body,100000) or fail('submission must be UTF-8 text, at most 100000 characters');
        $s->{submissions}{$actor}=$body;
        $s->{phase}='scoring' if keys(%{$s->{submissions}})==2;
    } else {
        $s->{scores}{$actor}=ballot(decode_json($input),competitors($s));
        if (keys(%{$s->{scores}})==2) {
            my ($a,$b)=map {$s->{scores}{$_}{winner}} competitors($s);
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
        my $active=$winner eq 'single' ? (agent($s->{lead})?$s->{lead}:$R->{seats}{left}{participant}) : $winner;
        @{$s}{qw(work_mode active_agent mode_revision)}=($winner eq 'dual'?'dual':'single',$winner eq 'dual'?'unassigned':$active,$s->{revision}+1);
    } elsif ($clear) { @{$s}{qw(phase lead reviewer)}=('unassigned','unassigned','unassigned') } else { form_team($s,$winner) }
}
$s->{assignment_revision}=$s->{revision}+1 if join('|',map {$s->{$_}//''} qw(lead reviewer work_mode active_agent mode_revision)) ne $previous_assignment;
$s->{revision}++;
push @{$s->{history}}, {revision=>$s->{revision}, action=>$cmd, author=>$actor||'operator',
    updated=>strftime('%Y-%m-%dT%H:%M:%SZ',gmtime), reason=>$reason, phase=>$s->{phase}, lead=>$s->{lead}, reviewer=>$s->{reviewer}, work_mode=>$s->{work_mode}, active_agent=>$s->{active_agent}};
publish($s);
status($s);
