# Pure strict-roster history summary and read model. No live consumer accepts
# this representation yet. Supplied roots/summary require complete source audit
# before canonical publication; a model result grants no action authority.
package MercuryRosterFrontier;
use strict;
use warnings;
use JSON::PP ();
use Storable ();
use POSIX ();
use File::Basename qw(dirname);
require(dirname(__FILE__).'/roster.pl');
require(dirname(__FILE__).'/history-index.pl');
my $J=JSON::PP->new->utf8->canonical;
my $MAX=9999999999999999;
my $SUMMARY_BYTES=65536;
my @SEATS=qw(left right);
my $RECEIPT='type change_id attempt_id attempt_kind launch_id seat base_revision result_revision base_tuple target_tuple';
my $HEAD='roster_revision seats known next_incarnation launch_id binding';
sub fail {die "roster-frontier: $_[0]\n"}
sub exact {MercuryInput::exact(@_)}
sub integer {MercuryInput::integer(@_)}
sub copy {Storable::dclone($_[0])}
sub same {$J->encode($_[0]) eq $J->encode($_[1])}
sub id {my($v)=@_;defined($v) && !ref($v) && $v=~/\A[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\z/}
sub identity {my($v)=@_;id($v) or fail('identifier');return "$v"}
sub legacy_int {my($v)=@_;MercuryRoster::_int($v)}
sub strict_binding {
    my($b)=@_;exact($b,'mode since_launch since_roster_revision') && ($b->{mode}//'') eq 'strict'
        && id($b->{since_launch}) && legacy_int($b->{since_roster_revision}) or fail('binding');
}
sub tuple {
    my($t,$k,$known,$candidate)=@_;
    MercuryRoster::_receipt_tuple($t,$k,$known,$candidate) or fail('receipt-tuple');
}
sub receipt {
    my($x,$k,$known,$counters,$revision)=@_;
    exact($x,$RECEIPT) or fail('receipt-fields');
    my($type,$attempt,$seat)=@{$x}{qw(type attempt_kind seat)};
    defined($type) && !ref($type) && $type=~/\A(?:reservation|publication)\z/ or fail('receipt-type');
    id($x->{change_id}) && id($x->{launch_id}) or fail('receipt-id');
    defined($attempt) && !ref($attempt) && $attempt=~/\A(?:initial|retry|relaunch-previous|relaunch-incoming|revert)\z/ or fail('attempt-kind');
    defined($seat) && !ref($seat) && ($seat eq 'left' || $seat eq 'right') or fail('receipt-seat');
    tuple($x->{base_tuple},$k,$known,0);tuple($x->{target_tuple},$k,$known,$type eq 'reservation');
    my($n,$base,$next)=($x->{target_tuple}{incarnation},$x->{base_tuple}{incarnation},$counters->{$seat});
    $n>$base && $n<$next or fail('receipt-incarnation');
    my($aid,$cid)=@{$x}{qw(attempt_id change_id)};
    defined($aid) && !ref($aid) && $aid eq "$cid/$seat/$n" or fail('attempt-id');
    my($br,$rr)=@{$x}{qw(base_revision result_revision)};
    legacy_int($br) && legacy_int($rr) && $rr==$br+1 && $rr<=$revision or fail('receipt-revision');
}
# Legacy equality observes scalars after validation. Reapply its numeric and
# identifier reads to private comparisons: Storable need not retain dual flags.
sub same_tuple {
    my($a,$b)=map {copy($_)} @_;
    $a->{incarnation}>=1 && $b->{incarnation}>=1 or fail('receipt-tuple');
    return same($a,$b);
}
sub same_receipt {
    my($a,$b)=map {copy($_)} @_;
    for my $x($a,$b) {
        MercuryRoster::_change_id($x->{change_id}) && MercuryRoster::launch_ok($x->{launch_id}) or fail('receipt-id');
        $x->{base_revision}>=0 && $x->{result_revision}>=0
            && $x->{base_tuple}{incarnation}>=1 && $x->{target_tuple}{incarnation}>=1 or fail('receipt-integer');
    }
    return same($a,$b);
}
sub empty_fold {return {reserved=>{},published=>{},active=>{},changes=>{},burned=>{left=>0,right=>0},previous=>0,last_change=>undef}}
sub add {_add($_[0],$_[1],\&same_tuple,\&same_receipt)}
sub _add {
    my($s,$x,$tuple_equal,$receipt_equal)=@_;my($br,$rr)=@{$x}{qw(base_revision result_revision)};
    $br >= $s->{previous} or fail('receipt-order');
    my($aid,$cid,$seat)=($x->{attempt_id},identity($x->{change_id}),$x->{seat});
    my $n=$x->{target_tuple}{incarnation};my $active_key=identity($x->{launch_id}).'/'.$seat;
    !exists($s->{active}{$active_key}) || $tuple_equal->($s->{active}{$active_key},$x->{base_tuple}) or fail('base-continuity');
    if($x->{type} eq 'reservation') {
        !exists($s->{reserved}{$aid}) or fail('duplicate-reservation');
        $n>$s->{burned}{$seat} or fail('burn-reuse');
        if(my $first=$s->{changes}{$cid}) {
            defined($s->{last_change}) && identity($s->{last_change}) eq $cid or fail('closed-run');
            $first->{seat} eq $seat && $x->{attempt_kind} ne 'initial' or fail('run-identity');
            my $want=$x->{attempt_kind}=~/\A(?:revert|relaunch-previous)\z/?$first->{base_tuple}:$first->{target_tuple};
            $want->{kind} eq $x->{target_tuple}{kind} && $want->{participant} eq $x->{target_tuple}{participant} or fail('recovery-target');
        }else {
            $x->{attempt_kind} eq 'initial' && $x->{base_tuple}{kind} ne $x->{target_tuple}{kind} or fail('initial-attempt');
            $s->{changes}{$cid}=copy($x);
        }
        $s->{last_change}=$x->{change_id};$s->{burned}{$seat}=0+$n;
        $s->{reserved}{$aid}=copy($x);$s->{active}{$active_key}=copy($x->{base_tuple});
    }else {
        my $p=$s->{reserved}{$aid} or fail('publication-reservation');
        !exists($s->{published}{$aid}) or fail('duplicate-publication');
        my $pr=$p->{result_revision};
        my $want={%$p,type=>'publication',base_revision=>$p->{result_revision},result_revision=>$pr+1};
        $receipt_equal->($want,$x) or fail('publication-match');
        $s->{published}{$aid}=copy($x);$s->{active}{$active_key}=copy($x->{target_tuple});
    }
    $s->{previous}=0+$rr;
}
sub summary_shape {_summary_shape($_[0],0)}
sub _summary_shape {
    my($s,$canonical)=@_;
    length($J->encode($s))<=$SUMMARY_BYTES or fail('summary-bytes');
    exact($s,'schema launch_count receipt_count change_count binding since_in_prefix boundary_launch active burned previous last_change first_last_change last_receipt obligations') or fail('summary-fields');
    integer($s->{schema},$canonical?2:1,$canonical?2:1) or fail('summary-schema');
    integer($s->{$_},0,$MAX) or fail('summary-integer') for qw(launch_count receipt_count change_count previous);
    exact($s->{active},'left right') && exact($s->{burned},'left right') && ref($s->{obligations}) eq 'ARRAY'
        && JSON::PP::is_bool($s->{since_in_prefix}) or fail('summary-shape');
    integer($s->{burned}{$_},0,$MAX) or fail('summary-burn') for @SEATS;
    strict_binding($s->{binding});
    if($s->{launch_count}) {
        id($s->{boundary_launch}) or fail('summary-boundary');
        identity($s->{boundary_launch}) ne identity($s->{binding}{since_launch}) || $s->{since_in_prefix} or fail('summary-since');
    }else {
        !defined($s->{boundary_launch}) && !$s->{since_in_prefix} && !$s->{receipt_count} or fail('summary-empty-launches');
    }
    if(!$s->{receipt_count}) {
        !$s->{change_count} && !$s->{previous} && !defined($s->{last_change}) && !defined($s->{first_last_change})
            && !defined($s->{last_receipt}) && !@{$s->{obligations}}
            && !grep {defined($s->{active}{$_}) || $s->{burned}{$_}} @SEATS or fail('summary-empty-receipts');
    }else {
        $s->{change_count}>=1 && $s->{change_count}<=$s->{receipt_count} && id($s->{last_change})
            && ref($s->{first_last_change}) eq 'HASH' && ref($s->{last_receipt}) eq 'HASH' or fail('summary-receipts');
    }
}
sub demand {
    my($s,$tail)=@_;my(%launch,%changes);
    for my $v(@{$tail->{launches}}) {my $id=identity($v);!$launch{$id}++ or fail('tail-launch-duplicate')}
    my $boundary=defined($s->{boundary_launch})?identity($s->{boundary_launch}):undef;
    !defined($boundary) || !exists($launch{$boundary}) or fail('tail-launch-boundary-reused');
    for my $x(@{$tail->{receipts}}) {
        ref($x) eq 'HASH' && id($x->{launch_id}) && id($x->{change_id}) or fail('tail-receipt-id');
        my $launch=identity($x->{launch_id});
        exists($launch{$launch}) || defined($boundary) && $launch eq $boundary or fail('tail-launch');
        $changes{identity($x->{change_id})}=1 if ($x->{type}//'') eq 'reservation';
    }
    delete $changes{identity($s->{last_change})} if defined($s->{last_change});
    return {launches=>[sort keys %launch],changes=>[sort keys %changes]};
}

# Canonical types are checked before any legacy grammar/comparison reads. A
# public entry chooses this policy; callers cannot supply a validation flag.
sub _canonical_perl_version {$]}
sub _canonical_runtime {
    _canonical_perl_version()>=5.036 or fail('canonical-runtime: Perl 5.36 or newer required');
}
sub _canonical_text {MercuryInput::string($_[0]) or fail('canonical-string')}
sub _canonical_integer {integer($_[0],0,$MAX) or fail('canonical-integer')}
sub _canonical_tuple {
    my($t)=@_;exact($t,'participant kind incarnation') or fail('canonical-tuple');
    _canonical_text($t->{$_}) for qw(participant kind);_canonical_integer($t->{incarnation});
}
sub _canonical_binding {
    my($b)=@_;exact($b,'mode since_launch since_roster_revision') or fail('canonical-binding');
    _canonical_text($b->{$_}) for qw(mode since_launch);_canonical_integer($b->{since_roster_revision});
}
sub _canonical_receipt {
    my($x)=@_;exact($x,$RECEIPT) or fail('canonical-receipt');
    _canonical_text($x->{$_}) for qw(type change_id attempt_id attempt_kind launch_id seat);
    _canonical_integer($x->{$_}) for qw(base_revision result_revision);
    _canonical_tuple($x->{$_}) for qw(base_tuple target_tuple);
}
sub _canonical_head {
    my($h)=@_;exact($h,$HEAD) or fail('head-fields');
    _canonical_integer($h->{roster_revision});_canonical_text($h->{launch_id});_canonical_binding($h->{binding});
    exact($h->{seats},'left right') && exact($h->{next_incarnation},'left right') && ref($h->{known}) eq 'ARRAY' or fail('canonical-head');
    for my $seat(@SEATS) {_canonical_tuple($h->{seats}{$seat});_canonical_integer($h->{next_incarnation}{$seat})}
    for my $p(@{$h->{known}}) {exact($p,'participant kind') or fail('canonical-known');_canonical_text($p->{$_}) for qw(participant kind)}
}
sub _canonical_arguments {
    my($a)=@_;_canonical_head($a->{head});my $s=$a->{summary};
    exact($s,'schema launch_count receipt_count change_count binding since_in_prefix boundary_launch active burned previous last_change first_last_change last_receipt obligations') or fail('summary-fields');
    integer($s->{schema},2,2) or fail('summary-schema');
    _canonical_binding($s->{binding});_canonical_integer($s->{$_}) for qw(launch_count receipt_count change_count previous);
    exact($s->{active},'left right') && exact($s->{burned},'left right') && ref($s->{obligations}) eq 'ARRAY'
        && JSON::PP::is_bool($s->{since_in_prefix}) or fail('canonical-summary');
    _canonical_text($s->{$_}) for grep {defined($s->{$_})} qw(boundary_launch last_change);
    for my $seat(@SEATS) {_canonical_integer($s->{burned}{$seat});_canonical_tuple($s->{active}{$seat}) if defined($s->{active}{$seat})}
    _canonical_receipt($s->{$_}) for grep {defined($s->{$_})} qw(first_last_change last_receipt);
    for my $o(@{$s->{obligations}}) {
        exact($o,'participant kind candidate') && JSON::PP::is_bool($o->{candidate}) or fail('canonical-obligation');
        _canonical_text($o->{$_}) for qw(participant kind);
    }
    _canonical_text($_) for @{$a->{tail}{launches}};_canonical_receipt($_) for @{$a->{tail}{receipts}};
}
sub _project_text {
    my($v)=@_;
    # Check the original decoded type before stringification. Literal "Inf" is
    # an ID; a nonfinite numeric ID has no portable canonical projection.
    MercuryInput::string($v) || POSIX::isfinite($v) or fail('nonfinite-id');
    return join('',$v);
}
sub _project_integer {
    my($v)=@_;my $n=0+$v;my $check=$n;
    join('',$check) eq join('',$v) or fail('integer-projection');
    _canonical_integer($n);return $n;
}
sub _project_tuple {
    my($t)=@_;return {participant=>_project_text($t->{participant}),kind=>_project_text($t->{kind}),incarnation=>_project_integer($t->{incarnation})};
}
sub _project_receipt {
    my($x)=@_;return {
        (map {$_=>_project_text($x->{$_})} qw(type change_id attempt_id attempt_kind launch_id seat)),
        (map {$_=>_project_integer($x->{$_})} qw(base_revision result_revision)),
        (map {$_=>_project_tuple($x->{$_})} qw(base_tuple target_tuple)),
    };
}

# Offline legacy projection, not migration eligibility. The owner must establish
# both-mode source/projection agreement, no current unpublished reservation and
# all other quiescence/audit/publication requirements. No live format is written.
sub project_legacy {
    _canonical_runtime();
    @_==1 && exact($_[0],'roster kinds launch_cut receipt_cut') or fail('summary-arguments');
    my $a=$_[0];my($r,$k)=@{$a}{qw(roster kinds)};
    my $e=MercuryRoster::validate(copy($r),$k);!defined($e) or fail('source-roster: '.$e);
    exists($r->{binding}) or fail('strict-source-required');
    my $b=$r->{binding};my $n={schema=>1,roster_revision=>_project_integer($r->{roster_revision}),
        launch_id=>_project_text($r->{launch_id}),launches=>[map {_project_text($_)} @{$r->{launches}}],
        binding=>{mode=>_project_text($b->{mode}),since_launch=>_project_text($b->{since_launch}),since_roster_revision=>_project_integer($b->{since_roster_revision})},
        seats=>{map {$_=>_project_tuple($r->{seats}{$_})} @SEATS},
        next_incarnation=>{map {$_=>_project_integer($r->{next_incarnation}{$_})} @SEATS},
        known=>[map {{participant=>_project_text($_->{participant}),kind=>_project_text($_->{kind})}} @{$r->{known}}],
        receipts=>[map {_project_receipt($_)} @{$r->{receipts}}]};
    # Derive schema2 directly. The unused schema1 summary size is not a gate.
    my $out=_summarize({%$a,roster=>$n},1);my($lc,$rc)=@{$a}{qw(launch_cut receipt_cut)};
    $out->{head}={map {$_=>$n->{$_}} split / /,$HEAD};
    $out->{tail}={launches=>[$lc<@{$n->{launches}}?@{$n->{launches}}[$lc..$#{$n->{launches}}]:()],
        receipts=>[$rc<@{$n->{receipts}}?@{$n->{receipts}}[$rc..$#{$n->{receipts}}]:()]};
    _canonical_arguments($out);
    return $out;
}

# summarize({roster,kinds,launch_cut,receipt_cut}) -> {summary,launch_keys,change_keys}
# Offline pure derivation, not an archive or a source-coverage/durability receipt.
sub summarize {
    @_==1 && exact($_[0],'roster kinds launch_cut receipt_cut') or fail('summary-arguments');
    return _summarize($_[0],0);
}
sub _summarize {
    my($input,$canonical)=@_;my $a=copy($input);my($r,$k,$lc,$rc)=@{$a}{qw(roster kinds launch_cut receipt_cut)};
    my $e=MercuryRoster::validate(copy($r),$k);!defined($e) or fail('source-roster: '.$e);
    exists($r->{binding}) or fail('strict-source-required');
    integer($lc,0,scalar(@{$r->{launches}})) && integer($rc,0,scalar(@{$r->{receipts}})) or fail('cut');
    my @launches=$lc?@{$r->{launches}}[0..$lc-1]:();my @rows=$rc?@{$r->{receipts}}[0..$rc-1]:();
    my %launch=map {identity($_)=>1} @launches;my(%obligations,$s);$s=empty_fold();
    my($tuple_equal,$receipt_equal)=$canonical?(\&same,\&same):(\&same_tuple,\&same_receipt);
    for my $x(@rows) {
        $launch{identity($x->{launch_id})} or fail('prefix-launch-coverage');_add($s,$x,$tuple_equal,$receipt_equal);
        for my $field(qw(base_tuple target_tuple)) {
            my $t=$x->{$field};my $candidate=$field eq 'target_tuple' && $x->{type} eq 'reservation';
            my $key=$t->{participant}.'|'.$t->{kind};
            $obligations{$key}//={participant=>$t->{participant},kind=>$t->{kind},candidate=>JSON::PP::true};
            $obligations{$key}{candidate}=JSON::PP::false unless $candidate;
        }
    }
    my $boundary=@launches?$launches[-1]:undef;
    my $summary={schema=>$canonical?2:1,launch_count=>0+$lc,receipt_count=>0+$rc,change_count=>scalar(keys %{$s->{changes}}),
        binding=>copy($r->{binding}),since_in_prefix=>$launch{identity($r->{binding}{since_launch})}?JSON::PP::true:JSON::PP::false,
        boundary_launch=>$boundary,active=>{map {$_=>defined($boundary)?$s->{active}{identity($boundary).'/'.$_}:undef} @SEATS},
        burned=>$s->{burned},previous=>$s->{previous},last_change=>$s->{last_change},
        first_last_change=>defined($s->{last_change})?$s->{changes}{identity($s->{last_change})}:undef,
        last_receipt=>@rows?$rows[-1]:undef,obligations=>[map {$obligations{$_}} sort keys %obligations]};
    _summary_shape($summary,$canonical);
    my $tail={launches=>[$lc<@{$r->{launches}}?@{$r->{launches}}[$lc..$#{$r->{launches}}]:()],
        receipts=>[$rc<@{$r->{receipts}}?@{$r->{receipts}}[$rc..$#{$r->{receipts}}]:()]};
    demand($summary,$tail);
    return {summary=>copy($summary),launch_keys=>[sort keys %launch],change_keys=>[sort keys %{$s->{changes}}]};
}

# verify({head,summary,tail,roots,binding,proofs,limits,kinds}) -> read-model data.
# Limits are the owner's remaining allowance, not permission to reset a nested
# budget. Any failed call must terminate that attempt. No cache survives a call.
sub preflight {
    my($a)=@_;my($tail,$limits,$proofs)=@{$a}{qw(tail limits proofs)};
    exact($limits,'queries pages bytes launches receipts tail_bytes') or fail('limits');
    integer($limits->{$_},0,2147483647) or fail('limits') for qw(queries pages bytes launches receipts tail_bytes);
    exact($tail,'launches receipts') && ref($tail->{launches}) eq 'ARRAY' && ref($tail->{receipts}) eq 'ARRAY' or fail('tail');
    @{$tail->{$_}}<=$limits->{$_} or fail('budget-'.$_) for qw(launches receipts);
    length($J->encode($tail))<=$limits->{tail_bytes} or fail('budget-tail_bytes');
    length($J->encode($a->{summary}))<=$SUMMARY_BYTES or fail('summary-bytes');
    exact($proofs,'launches changes') or fail('roots-proofs');
    my($queries,$pages,$bytes)=(0,0,0);
    for my $domain(qw(launches changes)) {
        ref($proofs->{$domain}) eq 'HASH' or fail('proof-keys');
        $queries+=keys(%{$proofs->{$domain}});$queries<=$limits->{queries} or fail('budget-queries');
        for my $p(values %{$proofs->{$domain}}) {
            exact($p,'pages values') && ref($p->{pages}) eq 'ARRAY' && @{$p->{pages}}<=9
                && ref($p->{values}) eq 'ARRAY' && @{$p->{values}}<=1 or fail('proof-shape');
            $pages+=@{$p->{pages}};$pages<=$limits->{pages} or fail('budget-pages');
            for my $raw(@{$p->{pages}},@{$p->{values}}) {
                MercuryHistoryIndex::bytes($raw) or fail('proof-bytes');$bytes+=length($raw);
                $bytes<=$limits->{bytes} or fail('budget-bytes');
            }
        }
    }
}
sub verify {
    @_==1 && exact($_[0],'head summary tail roots binding proofs limits kinds') or fail('arguments');
    return _verify($_[0],0);
}
sub verify_canonical {
    _canonical_runtime();
    @_==1 && exact($_[0],'head summary tail roots binding proofs limits kinds') or fail('arguments');
    return _verify($_[0],1);
}
sub _verify {
    my($input,$canonical)=@_;
    # Refuse excessive supplied work before duplicating caller-owned proof data.
    # Raw I/O/decode bounds and the whole-process ceiling still belong upstream.
    preflight($input);
    my($tuple_equal,$receipt_equal)=$canonical?(\&same,\&same):(\&same_tuple,\&same_receipt);
    my $a=copy($input);my($h,$s,$tail,$roots,$binding,$proofs,$limits,$k)=@{$a}{qw(head summary tail roots binding proofs limits kinds)};
    _canonical_arguments($a) if $canonical;
    exact($limits,'queries pages bytes launches receipts tail_bytes') or fail('limits');
    integer($limits->{$_},0,2147483647) or fail('limits') for qw(queries pages bytes launches receipts tail_bytes);
    exact($tail,'launches receipts') && ref($tail->{launches}) eq 'ARRAY' && ref($tail->{receipts}) eq 'ARRAY' or fail('tail');
    my $stats={queries=>0,pages=>0,page_bytes=>0,value_bytes=>0,launches=>scalar(@{$tail->{launches}}),receipts=>scalar(@{$tail->{receipts}}),tail_bytes=>length($J->encode($tail))};
    $stats->{$_}<=$limits->{$_} or fail('budget-'.$_) for qw(launches receipts tail_bytes);
    _summary_shape($s,$canonical);exact($h,$HEAD) or fail('head-fields');
    strict_binding($h->{binding});same($h->{binding},$s->{binding}) or fail('binding-changed');
    exact($binding,'schema project_id collaboration_sha256') or fail('proof-binding');
    MercuryHistoryIndex::binding({%$binding,domain=>'launches'});
    exact($roots,'launches changes') && exact($proofs,'launches changes') or fail('roots-proofs');
    MercuryHistoryIndex::descriptor($roots->{$_},1) for qw(launches changes);
    $roots->{launches}{count}==$s->{launch_count} && $roots->{changes}{count}==$s->{change_count} or fail('root-count');
    my $q=demand($s,$tail);$stats->{queries}=@{$q->{launches}}+@{$q->{changes}};
    $stats->{queries}<=$limits->{queries} or fail('budget-queries');
    my($pages,$bytes)=(0,0);
    for my $domain(qw(launches changes)) {
        ref($proofs->{$domain}) eq 'HASH' && same([sort keys %{$proofs->{$domain}}],$q->{$domain}) or fail('proof-keys');
        for my $key(@{$q->{$domain}}) {
            my $p=$proofs->{$domain}{$key};
            exact($p,'pages values') && ref($p->{pages}) eq 'ARRAY' && @{$p->{pages}}<=9
                && ref($p->{values}) eq 'ARRAY' && @{$p->{values}}<=1 or fail('proof-shape');
            $pages+=@{$p->{pages}};
            for my $raw(@{$p->{pages}},@{$p->{values}}) {MercuryHistoryIndex::bytes($raw) or fail('proof-bytes');$bytes+=length($raw)}
        }
    }
    $pages<=$limits->{pages} or fail('budget-pages');$bytes<=$limits->{bytes} or fail('budget-bytes');
    # Validate ordinary head grammar with only the allocations whose membership
    # is supplied by the audited boundary or must be proved by this call.
    my @allocated;my %seen;
    for my $id(($s->{since_in_prefix}?($s->{binding}{since_launch}):()),
               (defined($s->{boundary_launch})?($s->{boundary_launch}):()),@{$tail->{launches}}) {
        push @allocated,$id unless $seen{identity($id)}++;
    }
    @allocated && identity($h->{launch_id}) eq identity(@{$tail->{launches}}?$tail->{launches}[-1]:$s->{boundary_launch}) or fail('current-launch');
    $s->{since_in_prefix} || grep {identity($_) eq identity($h->{binding}{since_launch})} @{$tail->{launches}} or fail('binding-membership');
    my $plain={%$h,schema=>1,launches=>\@allocated,receipts=>[]};
    my $error=MercuryRoster::validate(copy($plain),$k);!defined($error) or fail('head-roster: '.$error);
    my %known=map {$_->{participant}=>$_->{kind}} @{$h->{known}};my %obligations;
    for my $o(@{$s->{obligations}}) {
        exact($o,'participant kind candidate') && JSON::PP::is_bool($o->{candidate}) or fail('summary-obligation');
        tuple({participant=>$o->{participant},kind=>$o->{kind},incarnation=>1},$k,\%known,$o->{candidate});
        my $key=$J->encode([$o->{participant},$o->{kind}]);!$obligations{$key}++ or fail('summary-obligation-duplicate');
    }
    for my $seat(@SEATS) {
        my($burn,$next)=($s->{burned}{$seat},$h->{next_incarnation}{$seat});$burn<$next or fail('summary-burn-counter');
        if(defined($s->{active}{$seat})) {
            ref($s->{active}{$seat}) eq 'HASH' or fail('receipt-tuple');
            tuple(copy($s->{active}{$seat}),$k,\%known,0);my $n=$s->{active}{$seat}{incarnation};
            $s->{launch_count} && $n<=$burn or fail('summary-active');
        }
    }
    if($s->{receipt_count}) {
        my($first,$last)=@{$s}{qw(first_last_change last_receipt)};
        # Preserve retained scalar flags across legacy numeric validation.
        receipt(copy($_),$k,\%known,$h->{next_incarnation},$h->{roster_revision}) for ($first,$last);
        my($fr,$lr,$fn,$ln)=($first->{result_revision},$last->{result_revision},$first->{target_tuple}{incarnation},$last->{target_tuple}{incarnation});
        $first->{type} eq 'reservation' && $first->{attempt_kind} eq 'initial'
            && $first->{base_tuple}{kind} ne $first->{target_tuple}{kind}
            && identity($first->{change_id}) eq identity($s->{last_change}) && identity($last->{change_id}) eq identity($s->{last_change})
            && $first->{seat} eq $last->{seat} && $fr<=$s->{previous} && $lr==$s->{previous}
            && $fn<=$s->{burned}{$first->{seat}} && $ln==$s->{burned}{$last->{seat}} or fail('summary-receipt-consistency');
        my $want=$last->{attempt_kind}=~/\A(?:revert|relaunch-previous)\z/?$first->{base_tuple}:$first->{target_tuple};
        $want->{kind} eq $last->{target_tuple}{kind} && $want->{participant} eq $last->{target_tuple}{participant} or fail('summary-recovery-target');
        if(identity($last->{launch_id}) eq identity($s->{boundary_launch})) {
            my $active=$last->{$last->{type} eq 'reservation'?'base_tuple':'target_tuple'};
            same($s->{active}{$last->{seat}},$active) or fail('summary-boundary-active');
        }
    }
    my $fold=empty_fold();$fold->{burned}=copy($s->{burned});$fold->{previous}=$s->{previous};$fold->{last_change}=$s->{last_change};
    $fold->{changes}{identity($s->{last_change})}=copy($s->{first_last_change}) if defined($s->{last_change});
    for my $seat(@SEATS) {$fold->{active}{identity($s->{boundary_launch}).'/'.$seat}=copy($s->{active}{$seat}) if defined($s->{active}{$seat})}
    if($s->{last_receipt} && $s->{last_receipt}{type} eq 'reservation') {$fold->{reserved}{$s->{last_receipt}{attempt_id}}=copy($s->{last_receipt})}
    for my $x(@{$tail->{receipts}}) {receipt($x,$k,\%known,$h->{next_incarnation},$h->{roster_revision});_add($fold,$x,$tuple_equal,$receipt_equal)}
    for my $seat(@SEATS) {
        my $key=identity($h->{launch_id}).'/'.$seat;
        !exists($fold->{active}{$key}) || $tuple_equal->($fold->{active}{$key},$h->{seats}{$seat}) or fail('current-active-tuple');
    }
    for my $domain(qw(launches changes)) {
        for my $key(@{$q->{$domain}}) {
            # Do not catch or wrap shared decoder/deadline exceptions.
            my $r=MercuryHistoryIndex::verify({binding=>{%$binding,domain=>$domain eq 'launches'?'launches':'first-changes'},
                root=>$roots->{$domain},key=>$key,proof=>$proofs->{$domain}{$key}});
            !$r->{found} or fail('prefix-identity-reused');
            $stats->{$_}+=$r->{stats}{$_} for qw(pages page_bytes value_bytes);
        }
    }
    return {demand=>$q,stats=>$stats,frontier=>{map {$_=>$fold->{$_}} qw(burned previous last_change)}};
}
1;
