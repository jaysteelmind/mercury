# 2026-12-09 — protocol_version: 1: team roster model (agentchange S2a).
# Who sits in which seat. A seat (left/right) is a pane locator; a participant is a coordination identity
# bound to one kind (the CLI program, from the S1 agent-kind registry in bin/mercury-live). The roster
# lives in state/team.json under team.lock and is owned by packaging/team.pl. An absent roster is the
# implicit default (left = claude's default participant, right = codex's), which is today's pair; read
# paths synthesise it and nothing is written for an untouched project.
# Membership is decided per record (S2 plan r2 P1): live roles and new actions need an ACTIVE participant;
# retained evidence (history, completed competition, terminal workflow records) needs a KNOWN one.
# Incarnations: per-seat counters reserved under the lock and never reused. A launch reserves and activates
# both seats at once (begin_launch); `binding` marks strict mode and is never removed (S2 plan r2 P2).
package MercuryRoster;
use strict;
use warnings;
use File::Basename qw(dirname);
use JSON::PP ();

our @SEATS = qw(left right);
our %DEFAULT_SEAT_KIND = (left => 'claude', right => 'codex');
my $ID_RE = qr/\A[a-z][a-z0-9-]{0,39}\z/;
my $LAUNCH_RE = qr/\A[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\z/;
my %KEYS = map { $_ => 1 } qw(schema roster_revision seats known next_incarnation receipts launch_id binding launches initial_left initial_right);

# Match a scalar copy: regex on an aliased JSON number can mark the caller's
# value as text in JSON::PP's flag-based number detection. Keep the old grammar.
sub _int { my ($v)=@_; defined($v) && !ref($v) && $v =~ /\A(?:0|[1-9][0-9]{0,15})\z/ }

# kinds(APP_ROOT) -> (registry hashref, undef) or (undef, error). APP_ROOT holds bin/mercury-live.
sub kinds {
    my ($app) = @_;
    my $reader = "$app/packaging/agent-kinds.pl";
    -f $reader or return (undef, 'agent-kind registry reader missing');
    my $ok = eval { require $reader; 1 };
    $ok or return (undef, 'agent-kind registry reader failed to load');
    my ($k, $e) = MercuryAgentKinds::load_live("$app/bin/mercury-live");
    return $k ? ($k, undef) : (undef, $e // 'agent-kind registry unavailable');
}

# default_roster(KINDS) -> the implicit roster (a fresh copy).
sub default_roster {
    my ($k) = @_;
    my %seat = map { $_ => { participant => $k->{$DEFAULT_SEAT_KIND{$_}}{participant}, kind => $DEFAULT_SEAT_KIND{$_}, incarnation => 0 } } @SEATS;
    return {
        schema => 1, roster_revision => 0, seats => \%seat,
        known => [ map { { participant => $seat{$_}{participant}, kind => $seat{$_}{kind} } } @SEATS ],
        next_incarnation => { map { $_ => 1 } @SEATS },
        receipts => [],
    };
}

# An initial choice has no outgoing participant or replacement receipt.
sub pair_ok {
    my ($left,$right)=@_;
    return defined($left) && defined($right) && !ref($left) && !ref($right)
        && $left =~ /\A(?:claude|antigravity|symi)\z/ && $right =~ /\A(?:codex|antigravity|symi)\z/
        && $left ne $right && !($left eq 'antigravity' && $right eq 'symi');
}

sub initial_pair {
    my ($k,$pair)=@_;
    my ($left,$right)=split /,/, $pair, 2;
    pair_ok($left,$right) or die "invalid initial pair";
    my $r=default_roster($k);
    for my $side (@SEATS) {
        my $kind=$side eq 'left' ? $left : $right;
        next if $kind eq $DEFAULT_SEAT_KIND{$side};
        my $p={kind=>$kind,participant=>$k->{$kind}{participant}};
        $r->{"initial_$side"}=$kind;
        $r->{known}[$side eq 'left'?0:1]=$p;
        $r->{seats}{$side}={%$p,incarnation=>0};
    }
    return $r;
}

# default_ids(KINDS) -> the default participant ids in seat order.
sub default_ids { my ($k) = @_; return map { $k->{$DEFAULT_SEAT_KIND{$_}}{participant} } @SEATS }

# Reserved ids (agentchange S2d-2c): fixed audit actors and role/registration sentinels. A participant id is recorded
# as an audit actor, so it may never equal one of them.
our %RESERVED_ID = map { $_ => 1 } qw(operator mercury tool unknown unassigned competition);

# validate(ROSTER, KINDS) -> undef when valid, else the reason. The roster is refused as a whole.
my $validate_change_receipts;
sub validate {
    my ($r, $k) = @_;
    ref($r) eq 'HASH' or return 'roster is not an object';
    for (keys %$r) { $KEYS{$_} or return "unknown roster field $_" }
    _int($r->{schema}) && $r->{schema} == 1 or return 'unsupported roster schema';
    _int($r->{roster_revision}) or return 'invalid roster revision';
    ref($r->{known}) eq 'ARRAY' && @{$r->{known}} or return 'invalid known participants';
    # A kind's registry participant id is that kind's compatibility identity: it never names another kind.
    my %reserved = map { $k->{$_}{participant} => $_ } keys %$k;
    my %known;
    for my $p (@{$r->{known}}) {
        ref($p) eq 'HASH' && join(',', sort keys %$p) eq 'kind,participant' or return 'invalid known participant';
        defined($p->{participant}) && !ref($p->{participant}) && $p->{participant} =~ $ID_RE or return 'invalid participant id';
        defined($p->{kind}) && !ref($p->{kind}) && $k->{$p->{kind}} or return 'unknown agent kind';
        !$RESERVED_ID{$p->{participant}} or return 'reserved participant id';
        !exists($known{$p->{participant}}) or return 'duplicate known participant';
        !exists($reserved{$p->{participant}}) || $reserved{$p->{participant}} eq $p->{kind} or return 'compatibility participant id reassigned to another kind';
        $known{$p->{participant}} = $p->{kind};
    }
    ref($r->{seats}) eq 'HASH' && join(',', sort keys %{$r->{seats}}) eq join(',', sort @SEATS) or return 'roster seats must be exactly left and right';
    ref($r->{next_incarnation}) eq 'HASH' && join(',', sort keys %{$r->{next_incarnation}}) eq join(',', sort @SEATS) or return 'invalid incarnation counters';
    my $strict = exists $r->{binding};
    my (%pid, %pkind);
    for my $seat (@SEATS) {
        my $s = $r->{seats}{$seat};
        ref($s) eq 'HASH' && join(',', sort keys %$s) eq 'incarnation,kind,participant' or return "invalid $seat seat";
        defined($s->{participant}) && !ref($s->{participant}) && exists($known{$s->{participant}}) or return "$seat seat participant is not known";
        defined($s->{kind}) && !ref($s->{kind}) && $s->{kind} eq $known{$s->{participant}} or return "$seat seat kind does not match its participant";
        !$pid{$s->{participant}}++ or return 'one participant in both seats';
        !$pkind{$s->{kind}}++ or return 'one kind in both seats';
        my $n = $r->{next_incarnation}{$seat};
        _int($n) && $n >= 1 or return "invalid $seat incarnation counter";
        _int($s->{incarnation}) && $s->{incarnation} < $n or return "$seat incarnation is not below its counter";
        !$strict || $s->{incarnation} >= 1 or return "$seat seat has no strict incarnation";
    }
    if ($strict) {
        my $b = $r->{binding};
        my $revision=$r->{roster_revision};
        ref($b) eq 'HASH' && join(',', sort keys %$b) eq 'mode,since_launch,since_roster_revision' && ($b->{mode} // '') eq 'strict'
          && defined($b->{since_launch}) && !ref($b->{since_launch}) && $b->{since_launch} =~ $LAUNCH_RE
          && _int($b->{since_roster_revision}) && $b->{since_roster_revision} <= $revision or return 'invalid roster binding';
        defined($r->{launch_id}) && !ref($r->{launch_id}) && $r->{launch_id} =~ $LAUNCH_RE or return 'strict roster without a launch';
        # Every launch id ever allocated (never reused; begin-launch refuses any of them).
        ref($r->{launches}) eq 'ARRAY' && @{$r->{launches}} or return 'strict roster without its launch record';
        my %seen;
        for (@{$r->{launches}}) { defined($_) && !ref($_) && $_ =~ $LAUNCH_RE && !$seen{$_}++ or return 'invalid launch record' }
        $seen{$r->{launch_id}} && $seen{$b->{since_launch}} or return 'launch record misses the current or first launch';
        $r->{launches}[-1] eq $r->{launch_id} or return 'current launch is not the latest allocated';
    } else {
        !exists($r->{launch_id}) && !exists($r->{launches}) or return 'launch without a strict binding';
    }
    my @initial=grep {exists $r->{$_}} qw(initial_left initial_right);
    if (@initial) {
        $strict && pair_ok($r->{initial_left}//'claude',$r->{initial_right}//'codex')
          && !(grep {my $v=$r->{$_}; !defined($v) || ref($v) || $v !~ /\A(?:symi|antigravity)\z/ || ($known{$v}//'') ne $v} @initial)
          && $r->{binding}{since_roster_revision} == 1 && $r->{binding}{since_launch} eq $r->{launches}[0]
          or return 'invalid initial participant';
    }
    ref($r->{receipts}) eq 'ARRAY' or return 'invalid roster receipts';
    return $validate_change_receipts->($r, $k, \%known);
}

# Typed evidence for S4. A reservation burns a number but never activates its target;
# publication is a separate atomic roster write. Intent/journal records do not belong here.
my @RECEIPT_KEYS = sort qw(type change_id attempt_id attempt_kind launch_id seat base_revision result_revision base_tuple target_tuple);
my %ATTEMPT_KIND = map { $_ => 1 } qw(initial retry relaunch-previous relaunch-incoming revert);
sub _same { my $j=JSON::PP->new->canonical; return $j->encode($_[0]) eq $j->encode($_[1]) }
sub _copy { return JSON::PP->new->decode(JSON::PP->new->encode($_[0])) }
sub _change_id { defined($_[0]) && !ref($_[0]) && $_[0] =~ /\A[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\z/ }
sub _receipt_tuple {
    my ($t,$k,$known,$candidate)=@_;
    return 0 unless ref($t) eq 'HASH' && join(',',sort keys %$t) eq 'incarnation,kind,participant';
    return 0 unless defined($t->{kind}) && !ref($t->{kind}) && $k->{$t->{kind}}
      && defined($t->{participant}) && !ref($t->{participant}) && $t->{participant} =~ $ID_RE
      && _int($t->{incarnation}) && $t->{incarnation} >= 1;
    return exists($known->{$t->{participant}}) ? $known->{$t->{participant}} eq $t->{kind}
      : $candidate && $t->{participant} eq $k->{$t->{kind}}{participant};
}
$validate_change_receipts=sub {
    my ($r,$k,$known)=@_;
    return undef unless @{$r->{receipts}};
    return 'change receipts without strict binding' unless exists $r->{binding};
    # Only validate invokes this private closure, after checking unique launch IDs.
    my %allocated_launch=map {$_=>1} @{$r->{launches}//[]};
    my (%reserved,%published,%active,%burned,%changes); my ($previous,$last_change)=(0,'');
    for my $x (@{$r->{receipts}}) {
        ref($x) eq 'HASH' && join(',',sort keys %$x) eq join(',',@RECEIPT_KEYS) or return 'invalid change receipt fields';
        defined($x->{type}) && !ref($x->{type}) && $x->{type} =~ /\A(?:reservation|publication)\z/ or return 'invalid change receipt type';
        _change_id($x->{change_id}) or return 'invalid change receipt id';
        defined($x->{attempt_kind}) && !ref($x->{attempt_kind}) && $ATTEMPT_KIND{$x->{attempt_kind}} or return 'invalid change attempt kind';
        defined($x->{seat}) && !ref($x->{seat}) && ($x->{seat} eq 'left' || $x->{seat} eq 'right') or return 'invalid change receipt seat';
        launch_ok($x->{launch_id}) && $allocated_launch{$x->{launch_id}} or return 'invalid change receipt launch';
        _receipt_tuple($x->{base_tuple},$k,$known,0) or return 'invalid change receipt base tuple';
        _receipt_tuple($x->{target_tuple},$k,$known,$x->{type} eq 'reservation') or return 'invalid change receipt target tuple';
        my $n=$x->{target_tuple}{incarnation};
        $n > $x->{base_tuple}{incarnation} && $n < $r->{next_incarnation}{$x->{seat}} or return 'invalid change receipt incarnation';
        defined($x->{attempt_id}) && !ref($x->{attempt_id}) && $x->{attempt_id} eq "$x->{change_id}/$x->{seat}/$n" or return 'invalid change attempt id';
        _int($x->{base_revision}) && _int($x->{result_revision})
          && $x->{result_revision} == $x->{base_revision}+1 && $x->{result_revision} <= $r->{roster_revision}
          && $x->{base_revision} >= $previous or return 'invalid change receipt revision';
        my $key="$x->{launch_id}/$x->{seat}";
        if (exists $active{$key} && !_same($active{$key},$x->{base_tuple})) { return 'change receipt base continuity conflict' }
        if ($x->{type} eq 'reservation') {
            !exists($reserved{$x->{attempt_id}}) or return 'duplicate change reservation';
            $n > ($burned{$x->{seat}}//0) or return 'change reservation reuses an incarnation';
            my $first=$changes{$x->{change_id}};
            if ($first) {
                $last_change eq $x->{change_id} or return 'change id reopens a closed receipt run';
                $first->{seat} eq $x->{seat} or return 'change id belongs to another seat';
                $x->{attempt_kind} ne 'initial' or return 'change already has its initial attempt';
                my $want=$x->{attempt_kind} =~ /\A(?:revert|relaunch-previous)\z/
                  ? $first->{base_tuple} : $first->{target_tuple};
                $want->{kind} eq $x->{target_tuple}{kind} && $want->{participant} eq $x->{target_tuple}{participant}
                  or return 'recovery target differs from original change';
            } else {
                $x->{attempt_kind} eq 'initial' or return 'first change attempt must be initial';
                $x->{base_tuple}{kind} ne $x->{target_tuple}{kind} or return 'initial change must replace the kind';
                $changes{$x->{change_id}}=$x;
            }
            $last_change=$x->{change_id};
            $burned{$x->{seat}}=$n;
            $reserved{$x->{attempt_id}}=$x;
            $active{$key}=$x->{base_tuple};
        } else {
            my $p=$reserved{$x->{attempt_id}} or return 'change publication without reservation';
            !$published{$x->{attempt_id}}++ or return 'duplicate change publication';
            my $want={%$p,type=>'publication',base_revision=>$p->{result_revision},result_revision=>$p->{result_revision}+1};
            _same($want,$x) or return 'change publication differs from reservation';
            $active{$key}=$x->{target_tuple};
        }
        $previous=$x->{result_revision};
    }
    # A later begin-launch can advance both seats without a change receipt. Within the
    # current launch, the last recorded active tuple must still be the one in the roster.
    for my $seat (@SEATS) {
        my $key="$r->{launch_id}/$seat";
        !exists($active{$key}) || _same($active{$key},$r->{seats}{$seat}) or return 'change receipt active tuple conflict';
    }
    return undef;
};

# Model operations return NEW rosters; they perform no I/O or actor admission. The
# controller must validate its phase/receipt under team.lock, and only team.pl may
# publish the returned record. These operations alone do not authorize a swap.
sub _change_input {
    my ($r,$k)=@_; my $e=validate($r,$k); die "agent change: $e\n" if defined $e;
    exists $r->{binding} or die "agent change: strict binding required\n";
}
sub reserve_change_attempt {
    my ($r,$k,$a)=@_; _change_input($r,$k);
    ref($a) eq 'HASH' or die "agent change: invalid reservation arguments\n";
    my %allowed=map {$_=>1} qw(change_id launch_id seat kind participant attempt_kind expect_revision);
    !grep {!$allowed{$_}} keys %$a or die "agent change: unknown reservation argument\n";
    _change_id($a->{change_id}) or die "agent change: invalid change id\n";
    defined($a->{launch_id}) && !ref($a->{launch_id}) && $a->{launch_id} eq $r->{launch_id} or die "agent change: other launch\n";
    my ($expect,$revision)=($a->{expect_revision},$r->{roster_revision});
    _int($expect) && $expect == $revision or die "agent change: stale roster revision\n";
    my $seat=$a->{seat}//'';
    !ref($seat) && ($seat eq 'left' || $seat eq 'right') or die "agent change: invalid seat\n";
    my $kind=$a->{kind}//'';
    !ref($kind) && $k->{$kind} or die "agent change: unknown kind\n";
    $r->{seats}{$seat eq 'left'?'right':'left'}{kind} ne $kind or die "agent change: duplicate kind\n";
    defined($a->{attempt_kind}) && !ref($a->{attempt_kind}) && $ATTEMPT_KIND{$a->{attempt_kind}} or die "agent change: invalid attempt kind\n";
    my $n=$r->{next_incarnation}{$seat};$n=0+$n;
    $n < 9999999999999999 && $revision < 9999999999999999 or die "agent change: counter exhausted\n";
    my $participant=$a->{participant}//$k->{$kind}{participant};
    my $target={participant=>$participant,kind=>$kind,incarnation=>0+$n};
    my %known=map {$_->{participant}=>$_->{kind}} @{$r->{known}};
    _receipt_tuple($target,$k,\%known,1) or die "agent change: invalid target participant\n";
    my $x={type=>'reservation',change_id=>$a->{change_id},attempt_id=>"$a->{change_id}/$seat/$n",
      attempt_kind=>$a->{attempt_kind},launch_id=>$a->{launch_id},seat=>$seat,
      base_revision=>0+$revision,result_revision=>$revision+1,
      base_tuple=>_copy($r->{seats}{$seat}),target_tuple=>$target};
    # Arithmetic assignment also gives legacy digit-string counters numeric JSON
    # types; Perl's string increment can retain a text flag in JSON::PP.
    my $new=_copy($r);$new->{roster_revision}=$revision+1;$new->{next_incarnation}{$seat}=$n+1;
    push @{$new->{receipts}},$x;
    _change_input($new,$k);
    return {roster=>$new,receipt=>_copy($x)};
}
# Observation only. Historical evidence is useful for diagnostics but cannot be used
# as activation authority: reconcile/publish below still require the exact current revision.
sub lookup_change_attempt {
    my ($r,$k,$id)=@_; _change_input($r,$k);
    defined($id) && !ref($id) && $id =~ m{\A[A-Za-z0-9][A-Za-z0-9._:-]{0,127}/(?:left|right)/[1-9][0-9]{0,15}\z}
      or die "agent change: invalid attempt id\n";
    my ($reserved,$published);
    for my $x (@{$r->{receipts}}) {
        next unless $x->{attempt_id} eq $id;
        if ($x->{type} eq 'reservation') {$reserved=$x} else {$published=$x}
    }
    return {state=>'unknown'} unless $reserved;
    my $last=$published//$reserved;
    my $current=$last->{launch_id} eq $r->{launch_id} && $last->{result_revision} == $r->{roster_revision};
    return {state=>($published?'published':'unpublished').($current?'':'-superseded'),receipt=>_copy($last)};
}
sub reconcile_change_attempt {
    my ($r,$k,$id)=@_; _change_input($r,$k);
    defined($id) && !ref($id) or die "agent change: invalid attempt id\n";
    my ($reserved,$published);
    for my $x (@{$r->{receipts}}) {
        next unless $x->{attempt_id} eq $id;
        if ($x->{type} eq 'reservation') {$reserved=$x} else {$published=$x}
    }
    $reserved or die "agent change: attempt not reserved\n";
    $reserved->{launch_id} eq $r->{launch_id} or die "agent change: other launch\n";
    my $last=$published//$reserved;
    $last->{result_revision} == $r->{roster_revision} or die "agent change: attempt is not current\n";
    my $tuple=$published?$published->{target_tuple}:$reserved->{base_tuple};
    _same($tuple,$r->{seats}{$reserved->{seat}}) or die "agent change: active tuple conflict\n";
    return {state=>$published?'published':'unpublished',receipt=>_copy($last)};
}
sub publish_change_attempt {
    my ($r,$k,$a)=@_;_change_input($r,$k);
    ref($a) eq 'HASH' && join(',',sort keys %$a) eq 'attempt_id,expect_revision' or die "agent change: invalid publication arguments\n";
    my $match=reconcile_change_attempt($r,$k,$a->{attempt_id});my $x=$match->{receipt};
    my ($expect,$revision)=($a->{expect_revision},$r->{roster_revision});
    _int($expect) or die "agent change: invalid expected revision\n";
    if ($match->{state} eq 'published') {
        $expect == $x->{base_revision} or die "agent change: stale roster revision\n";
        return {roster=>_copy($r),receipt=>$x,replayed=>JSON::PP::true};
    }
    $expect == $revision or die "agent change: stale roster revision\n";
    $revision < 9999999999999999 or die "agent change: counter exhausted\n";
    my $seat=$x->{seat};my $kind=$x->{target_tuple}{kind};
    $r->{seats}{$seat eq 'left'?'right':'left'}{kind} ne $kind or die "agent change: duplicate kind\n";
    my $new=_copy($r);my $receipt={%$x,type=>'publication',base_revision=>0+$revision,result_revision=>$revision+1};
    $new->{roster_revision}=$revision+1;$new->{seats}{$seat}=_copy($receipt->{target_tuple});
    push @{$new->{known}},{participant=>$receipt->{target_tuple}{participant},kind=>$kind}
      unless known($new,$receipt->{target_tuple}{participant});
    push @{$new->{receipts}},$receipt;
    _change_input($new,$k);
    return {roster=>$new,receipt=>_copy($receipt),replayed=>JSON::PP::false};
}

# nondefault(ROSTER, KINDS) -> true when any known participant is not a default id with its default kind.
sub nondefault {
    my ($r, $k) = @_;
    my %def = map { $k->{$_}{participant} => $_ } values %DEFAULT_SEAT_KIND;
    for my $p (@{$r->{known}}) { return 1 unless exists($def{$p->{participant}}) && $def{$p->{participant}} eq $p->{kind} }
    for my $seat (@SEATS) { return 1 unless $r->{seats}{$seat}{kind} eq $DEFAULT_SEAT_KIND{$seat} }
    return 0;
}

sub active_ids { my ($r) = @_; return map { $r->{seats}{$_}{participant} } @SEATS }
sub active { my ($r, $id) = @_; return defined($id) && !ref($id) && scalar(grep { $_ eq $id } active_ids($r)) }
sub known { my ($r, $id) = @_; return defined($id) && !ref($id) && scalar(grep { $_->{participant} eq $id } @{$r->{known}}) }
sub seat_of { my ($r, $id) = @_; for (@SEATS) { return $_ if $r->{seats}{$_}{participant} eq ($id // '') } return undef }
# peer(ROSTER, ID) -> the other active participant, or undef when ID is not active.
sub peer { my ($r, $id) = @_; my $s = seat_of($r, $id); return undef unless $s; return $r->{seats}{ $s eq 'left' ? 'right' : 'left' }{participant} }
sub launch_ok { defined($_[0]) && !ref($_[0]) && $_[0] =~ $LAUNCH_RE }
sub launch_used { my ($r, $l) = @_; return scalar grep { $_ eq $l } @{$r->{launches} // []} }

# begin_launch(ROSTER, LAUNCH) -> reserves and activates both seats' next incarnations in one step
# (caller holds team.lock exclusive and publishes atomically). Writes `binding` the first time.
sub begin_launch {
    my ($r, $launch) = @_;
    for my $seat (@SEATS) {
        my $n = 0+$r->{next_incarnation}{$seat};
        $r->{seats}{$seat}{incarnation} = $n;
        $r->{next_incarnation}{$seat} = $n + 1;
    }
    $r->{roster_revision}=$r->{roster_revision}+1;
    $r->{launch_id} = $launch;
    push @{$r->{launches}}, $launch;
    $r->{binding} //= { mode => 'strict', since_launch => $launch, since_roster_revision => $r->{roster_revision} };
    return $r;
}

# assert_bound(ROSTER, CTX) -> (1, 'unbound'|'legacy'|'strict') or (0, reason). The one binding predicate
# (S2 plan r2 P2/P3, r3): CTX = {actor, seat, incarnation, launch, workflow_launch} from MERCURY_AGENT,
# MERCURY_SEAT, MERCURY_INCARNATION, MERCURY_LAUNCH_ID and the workflow state's launch. Callers hold the
# relevant lock through their write. Orchestration contract, not an OS security boundary.
#  - no actor: the Operator / coordinator route (the caller decides what that route may do);
#  - both modes need a valid nonempty workflow launch (missing/empty -> no-workflow-authority);
#  - legacy (no `binding`, before the first S2 launch): an active participant whose launch equals the
#    workflow launch. Any supplied seat/incarnation must match;
#  - strict: the exact tuple. No incarnation -> restart-required (old-launch pane after activation).
sub assert_bound {
    my ($r, $c) = @_;
    my $actor = $c->{actor} // '';
    return (1, 'unbound') if $actor eq '';
    my $seat = seat_of($r, $actor);
    return (0, 'inactive-participant') unless defined $seat;
    my ($cs, $ci, $cl, $wl) = map { $c->{$_} } qw(seat incarnation launch workflow_launch);
    return (0, 'wrong-seat') if defined($cs) && $cs ne '' && $cs ne $seat;
    my $want = $r->{seats}{$seat}{incarnation};
    # Workflow state is the second launch authority in both modes: missing or empty -> refused. A missing
    # workflow cannot be told apart from lost authority; first-contact/import sessions reach their bound
    # registration writes through the S2d bootstrap/adoption transaction, not through this predicate.
    return (0, 'no-workflow-authority') unless defined($wl) && !ref($wl) && $wl ne '';
    if (!exists $r->{binding}) {
        return (0, 'stale-incarnation') if defined($ci) && $ci ne '' && !($ci =~ /\A\d+\z/ && $ci == $want);
        return (0, 'other-launch') unless defined($cl) && $cl eq $wl;
        return (1, 'legacy');
    }
    return (0, 'restart-required') unless defined($ci) && $ci ne '';
    return (0, 'wrong-seat') unless defined($cs) && $cs eq $seat;
    return (0, 'stale-incarnation') unless $ci =~ /\A[1-9][0-9]{0,15}\z/ && $ci == $want;
    return (0, 'other-launch') unless defined($cl) && $cl eq $r->{launch_id} && $wl eq $r->{launch_id};
    return (1, 'strict');
}

# assert_bootstrap(PROVISIONAL_ROSTER, CTX) -> (1, 'unbound'|'bootstrap') or (0, reason). agentchange S2d-3 (S2 plan r3
# P4): during a provisional project's bootstrap phase the bound registration writers (finalize/import) are admitted
# by project, seat, incarnation and the provisional roster's launch_id only; no workflow launch exists yet.
sub assert_bootstrap {
    my ($r, $c) = @_;
    my $actor = $c->{actor} // '';
    return (1, 'unbound') if $actor eq '';
    my $seat = seat_of($r, $actor);
    return (0, 'inactive-participant') unless defined $seat;
    my ($cs, $ci, $cl) = map { $c->{$_} } qw(seat incarnation launch);
    return (0, 'wrong-seat') if defined($cs) && $cs ne '' && $cs ne $seat;
    return (0, 'restart-required') unless defined($ci) && $ci ne '';
    return (0, 'wrong-seat') unless defined($cs) && $cs eq $seat;
    return (0, 'stale-incarnation') unless $ci =~ /\A[1-9][0-9]{0,15}\z/ && $ci == $r->{seats}{$seat}{incarnation};
    return (0, 'other-launch') unless defined($cl) && defined($r->{launch_id}) && $cl eq $r->{launch_id};
    return (1, 'bootstrap');
}

1;
