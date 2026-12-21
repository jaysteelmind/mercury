# Pure ordinary-input ledger. No locks, disk writes, tmux commands, process
# observations or authority grants. Storage must durably commit each returned
# state before acting on it. The wrapper must prove every supplied observation.
package MercuryInputState;
use strict;
use warnings;
use JSON::PP ();
use Digest::SHA qw(sha256_hex);
use File::Basename qw(dirname);
require(dirname(__FILE__).'/input-transport.pl');
require(dirname(__FILE__).'/input-request-model.pl');
require(dirname(__FILE__).'/lifecycle-model.pl');

my $JSON=JSON::PP->new->utf8->canonical;
my $MAX_BYTES=524288;
my $MAX_COUNTER=9007199254740991;
sub fail { die "input-state: $_[0]\n" }
sub exact { MercuryInput::exact(@_) }
sub same { $JSON->encode($_[0]) eq $JSON->encode($_[1]) }
sub copy { $JSON->decode($JSON->encode($_[0])) }
sub digest { sha256_hex($JSON->encode($_[0])) }
sub integer { MercuryInput::integer($_[0],$_[1]//0,$_[2]//$MAX_COUNTER) }
sub number { MercuryLifecycle::number($_[0]) }
sub plain { MercuryInput::plain(@_) }
sub nonce { MercuryInput::nonce($_[0]) }
sub hash_ok { MercuryInput::string($_[0]) && $_[0]=~/\A[a-f0-9]{64}\z/ }
sub id { plain($_[0],64) && $_[0]=~/\A[a-z][a-z0-9-]*\z/ }
sub physical { MercuryLifecycle::physical($_[0]) }
sub process { MercuryInput::process($_[0]) }
sub bounded { length($JSON->encode($_[0]))<=$MAX_BYTES or fail('record-too-large') }
sub clock {
    my ($c,$b,$live)=@_;
    exact($c,'id now') && plain($c->{id},200) && number($c->{now}) or fail('invalid-clock');
    $c->{id} eq $b->{clock_id} && $c->{now}>=$b->{started} or fail('clock-changed');
    !$live || $c->{now}<$b->{deadline} or fail('episode-expired');
}
sub validate_origin {
    my ($o)=@_;
    ref($o) eq 'HASH' or fail('invalid-origin');
    my $kind=$o->{kind}//'';
    my $keys='kind nonce token tuple dispatch payload budget limits ';
    $keys.=$kind eq 'delivery' ? 'inbox row_id' : $kind eq 'goal-resume' ? 'policy' : fail('disabled-episode-kind');
    exact($o,$keys) && nonce($o->{nonce}) && plain($o->{token},16384) or fail('invalid-origin-fields');
    my $t=$o->{tuple};
    exact($t,'participant kind incarnation') && id($t->{participant}) && id($t->{kind}) && integer($t->{incarnation},1) or fail('invalid-recipient');
    my $d=$o->{dispatch};
    my $version=eval {MercuryInputRequestModel::validate($d)};
    !$@ or fail('invalid-dispatch');
    $version==1 || $kind eq 'delivery' && defined($o->{inbox}) or fail('typed-delivery-inbox-required');
    my $b=$o->{budget};
    exact($b,'clock_id started deadline') && plain($b->{clock_id},200) && number($b->{started}) && number($b->{deadline})
        && $b->{deadline}>$b->{started} && $b->{deadline}<=$b->{started}+10 or fail('invalid-episode-budget');
    exact($o->{limits},'text submit') or fail('invalid-retry-limits');
    for(qw(text submit)) { integer($o->{limits}{$_},1,16) or fail('invalid-retry-limits') }
    MercuryInput::validate_intent({epoch=>0,nonce=>'0'x32,action=>'text',values=>[$o->{payload}]});
    if($kind eq 'goal-resume') {
        $t->{kind} eq 'codex' && $o->{payload} eq '/goal resume' or fail('invalid-goal-payload');
        my $p=$o->{policy};
        exact($p,'enabled cooldown screen_sha256') && JSON::PP::is_bool($p->{enabled}) && $p->{enabled}
            && number($p->{cooldown}) && $p->{cooldown}<=86400 && hash_ok($p->{screen_sha256}) or fail('invalid-goal-policy');
    }else {
        !defined($o->{row_id}) || nonce($o->{row_id}) or fail('invalid-row-id');
        if(defined(my $in=$o->{inbox})) {
            exact($in,'path sha256') && plain($in->{path},512) && hash_ok($in->{sha256})
                && $in->{path}=~m{\Astate/inbox/\Q$t->{participant}\E/[A-Za-z0-9][A-Za-z0-9._-]*\.md\z} or fail('invalid-inbox');
        }
    }
    return $o;
}
sub operation_intent {
    my ($a)=@_;my $o=$a->{operation} or fail('no-operation');
    return {epoch=>$o->{epoch},nonce=>$o->{nonce},
        action=>$o->{step} eq 'text'?'text':'keys',
        values=>$o->{step} eq 'text'?[$a->{origin}{payload}]:['C-m']};
}
sub validate_terminal {
    my ($t)=@_;
    exact($t,'status reason') && ($t->{status}//'')=~/\A(?:transport-completed|partial|unissued|no-effect|prior-effect-unknown)\z/
        && plain($t->{reason},240) or fail('invalid-terminal-outcome');
}
sub validate_active {
    my ($a,$s,$ledger)=@_;
    exact($a,'sequence origin origin_digest scope_digest owner step attempts issued used_nonces used_buffers operation queue terminal')
        && integer($a->{sequence},1) && $a->{sequence}==$s->{sequence} or fail('invalid-active-episode');
    my $o=validate_origin($a->{origin});
    hash_ok($a->{origin_digest}) && $a->{origin_digest} eq digest($o) or fail('origin-digest-mismatch');
    hash_ok($a->{scope_digest}) && $a->{scope_digest} eq digest($s->{scope}) or fail('runtime-scope-changed');
    $o->{budget}{clock_id} eq $s->{clock_id} or fail('episode-runtime-clock-mismatch');
    exact($a->{owner},'process generation') && integer($a->{owner}{generation},1) or fail('invalid-owner');
    process($a->{owner}{process});
    ($a->{step}//'')=~/\A(?:text|submit|terminal)\z/ && exact($a->{attempts},'text submit')
        && exact($a->{issued},'text submit') or fail('invalid-episode-step');
    for(qw(text submit)) {
        integer($a->{attempts}{$_},0,$o->{limits}{$_}) && integer($a->{issued}{$_},0,$a->{attempts}{$_}) or fail('invalid-attempt-count');
    }
    my $total=$a->{attempts}{text}+$a->{attempts}{submit};
    for my $key(qw(used_nonces used_buffers)) {
        my $v=$a->{$key};ref($v) eq 'ARRAY' && @$v==$total && @$v<=32 or fail('invalid-operation-history');
        my %seen;for(@$v) { nonce($_) && !$seen{$_}++ or fail('reused-operation-identity') }
    }
    ($a->{step} ne 'text' || !$a->{attempts}{submit}) && ($a->{step} ne 'submit' || $a->{attempts}{text}>0)
        or fail('invalid-step-history');
    if(defined(my $op=$a->{operation})) {
        exact($op,'epoch nonce buffer_nonce step stage fence') && integer($op->{epoch},0,2147483646)
            && $op->{epoch}==$s->{epoch} && nonce($op->{nonce}) && nonce($op->{buffer_nonce})
            && $op->{nonce} ne $op->{buffer_nonce} && $op->{step} eq $a->{step}
            && $op->{step}=~/\A(?:text|submit)\z/
            && ($op->{stage}//'')=~/\A(?:reserved|issued|unknown|fenced|retiring)\z/
            && $total>0 && $op->{nonce} eq $a->{used_nonces}[-1] && $op->{buffer_nonce} eq $a->{used_buffers}[-1]
            or fail('invalid-operation');
        $op->{stage} eq 'reserved' || $a->{issued}{$op->{step}}>0 or fail('issued-history-missing');
        if($op->{stage}=~/\A(?:fenced|retiring)\z/) {
            my $f=$op->{fence};exact($f,'raw status') && plain($f->{raw},100) or fail('invalid-fence');
            my $out=MercuryInput::outcome(operation_intent($a),$f->{raw});
            $out->{status} ne 'unknown' && $out->{status} eq $f->{status} or fail('unacknowledged-fence');
        }else { !defined($op->{fence}) or fail('unexpected-fence') }
    }
    my $queued=$o->{kind} eq 'delivery' && defined($o->{row_id});
    if($queued) {
        my $q=$a->{queue};exact($q,'row_id stage receipt') && $q->{row_id} eq $o->{row_id}
            && ($q->{stage}//'')=~/\A(?:awaiting-association|associated|retiring|acked)\z/ or fail('invalid-queue-state');
        if($q->{stage} eq 'awaiting-association') { !defined($q->{receipt}) && !defined($a->{operation}) && !$total or fail('input-before-association') }
        else { receipt($a,$q->{receipt}) }
        !defined($a->{terminal}) || $q->{stage}=~/\A(?:retiring|acked)\z/ or fail('terminal-row-not-retiring');
        defined($a->{terminal}) || $q->{stage}=~/\A(?:awaiting-association|associated)\z/ or fail('row-retired-before-terminal');
    }else { !defined($a->{queue}) or fail('unexpected-queue-row') }
    if(defined($a->{terminal})) {
        $a->{step} eq 'terminal' && !defined($a->{operation}) or fail('terminal-with-pending-input');
        validate_terminal($a->{terminal});
        my $status=$a->{terminal}{status};
        $status ne 'transport-completed' || $a->{issued}{submit}>0 or fail('completion-without-submit');
        $status ne 'partial' || $a->{issued}{text}>0 or fail('partial-without-text');
        $status ne 'unissued' || !$a->{issued}{text} && !$a->{issued}{submit} or fail('issued-is-not-unissued');
        $status ne 'no-effect' || $a->{issued}{text}>0 && !$a->{issued}{submit} or fail('invalid-no-effect-history');
        $status ne 'prior-effect-unknown' || $a->{issued}{text}+$a->{issued}{submit}>0
            && $s->{scope_state} eq 'retired' && $s->{retirement}{operation}
            && $s->{retirement}{operation}{stage}=~/\A(?:issued|unknown)\z/ or fail('unknown-without-retirement');
    }else { $a->{step} ne 'terminal' or fail('missing-terminal-outcome') }
    if($s->{scope_state} eq 'retired') {
        $a->{terminal} && !$a->{operation} && same($s->{retirement}{episode},episode_summary($a))
            or fail('retired-runtime-active-input');
    }
    if($o->{kind} eq 'goal-resume') {
        same($s->{goal_cooldown},{clock_id=>$o->{budget}{clock_id},eligible_at=>$o->{budget}{started}+$o->{policy}{cooldown},sequence=>$a->{sequence}})
            or fail('goal-cooldown-lost');
    }
    if($o->{kind} eq 'delivery' && defined($o->{inbox})) {
        my $want='Mercury wake: read '.$ledger->{collaboration}{path}.'/'.$o->{inbox}{path}.' and follow it only if still applicable. This was auto-submitted by mercury-live; Operator should not forward or resend it.';
        $o->{payload} eq $want or fail('wake-inbox-mismatch');
    }
}
sub receipt {
    my ($a,$r)=@_;
    exact($r,'row_id sequence nonce queue_sha256') && nonce($r->{row_id}) && integer($r->{sequence},1)
        && $r->{row_id} eq $a->{origin}{row_id} && $r->{sequence}==$a->{sequence}
        && ($r->{nonce}//'') eq $a->{origin}{nonce} && hash_ok($r->{queue_sha256}) or fail('queue-receipt-mismatch');
}
sub episode_summary {
    my ($a)=@_;return undef unless $a;
    return {sequence=>$a->{sequence},nonce=>$a->{origin}{nonce},origin_digest=>$a->{origin_digest},owner=>copy($a->{owner})};
}
sub absence {
    my ($a,$identity,$generation)=@_;
    exact($a,defined($generation)?'state identity generation':'state identity') && ($a->{state}//'') eq 'absent'
        && same($a->{identity},$identity) or fail('process-not-proved-absent');
    !defined($generation) || integer($a->{generation},1) && $a->{generation}==$generation or fail('worker-generation-mismatch');
}
sub observation_clock {
    my ($c)=@_;
    exact($c,'id now') && plain($c->{id},200) && number($c->{now}) or fail('invalid-observation-clock');
}
sub validate_retirement {
    my ($r)=@_;
    exact($r,'scope clock_id observed_clock proof episode operation') && plain($r->{clock_id},200) or fail('invalid-runtime-retirement');
    MercuryInput::validate_scope($r->{scope});observation_clock($r->{observed_clock});
    my $p=$r->{proof};
    exact($p,'owner stage scope_sha256 target_state process worker evidence_sha256')
        && ($p->{owner}//'') eq 'launcher-boot' && ($p->{stage}//'') eq 'before-begin-launch'
        && hash_ok($p->{scope_sha256}) && $p->{scope_sha256} eq digest($r->{scope})
        && ($p->{target_state}//'') eq 'gone' && hash_ok($p->{evidence_sha256}) or fail('invalid-runtime-death-proof');
    absence($p->{process},$r->{scope}{process});
    if(my $a=$r->{episode}) {
        exact($a,'sequence nonce origin_digest owner') && integer($a->{sequence},1) && nonce($a->{nonce})
            && hash_ok($a->{origin_digest}) && exact($a->{owner},'process generation')
            && integer($a->{owner}{generation},1) or fail('invalid-retired-episode');
        process($a->{owner}{process});absence($p->{worker},$a->{owner}{process},$a->{owner}{generation});
    }else { !defined($r->{episode}) && !defined($p->{worker}) or fail('unexpected-retired-worker') }
    if(defined(my $o=$r->{operation})) {
        $r->{episode} && exact($o,'sha256 epoch nonce step stage fence_status') && hash_ok($o->{sha256})
            && integer($o->{epoch},0,2147483646) && nonce($o->{nonce}) && ($o->{step}//'')=~/\A(?:text|submit)\z/
            && ($o->{stage}//'')=~/\A(?:reserved|issued|unknown|fenced|retiring)\z/ or fail('invalid-retired-operation');
        if($o->{stage}=~/\A(?:fenced|retiring)\z/) {
            ($o->{fence_status}//'')=~/\A(?:completed|no-effect)\z/ or fail('invalid-retired-fence');
        }else { !defined($o->{fence_status}) or fail('unexpected-retired-fence') }
    }
    return $r;
}
sub validate {
    my ($v)=@_;bounded($v);
    exact($v,'schema record project_id collaboration app revision seats') && integer($v->{schema},1,1)
        && ($v->{record}//'') eq 'input-state' && id($v->{project_id}) && integer($v->{revision},1)
        && exact($v->{seats},'left right') or fail('invalid-ledger');
    physical($v->{collaboration});physical($v->{app});
    my (%targets,%processes,%queues);
    for my $seat(qw(left right)) {
        my $s=$v->{seats}{$seat};
        exact($s,'revision sequence terminal_sequence scope clock_id scope_state retirement epoch active last_outcome goal_cooldown queue_bootstrap')
            && integer($s->{revision},1,$v->{revision}) && integer($s->{sequence}) && integer($s->{terminal_sequence})
            && integer($s->{epoch},0,2147483647) && plain($s->{clock_id},200)
            && ($s->{scope_state}//'')=~/\A(?:tracked|retired)\z/ or fail('invalid-seat');
        MercuryInput::validate_scope($s->{scope});
        $s->{scope}{seat} eq $seat && $s->{scope}{project_id} eq $v->{project_id} or fail('scope-binding-mismatch');
        my $target=digest({map {$_=>$s->{scope}{$_}} qw(socket server pane)});
        !$targets{$target}++ or fail('duplicate-seat-target');
        !$processes{digest($s->{scope}{process})}++ or fail('duplicate-seat-process');
        validate_retirement($s->{retirement}) if defined $s->{retirement};
        if($s->{scope_state} eq 'retired') {
            $s->{retirement} && same($s->{retirement}{scope},$s->{scope}) && $s->{retirement}{clock_id} eq $s->{clock_id}
                or fail('retired-scope-mismatch');
        }
        $s->{sequence}==$s->{terminal_sequence}+(defined($s->{active})?1:0) or fail('invalid-sequence-order');
        if(defined(my $q=$s->{queue_bootstrap})) {
            exact($q,'phase queue_id pending_sha256 ledger_sha256') && plain($q->{phase},16)
                && $q->{phase}=~/\A(?:reserved|initialized)\z/ && nonce($q->{queue_id})
                && hash_ok($q->{pending_sha256}) && !$queues{$q->{queue_id}}++ or fail('invalid-queue-bootstrap');
            if($q->{phase} eq 'reserved') {
                !defined($q->{ledger_sha256}) && !$s->{sequence} && !$s->{epoch} && !$s->{active}
                    or fail('input-before-queue-initialization');
            }else {hash_ok($q->{ledger_sha256}) or fail('missing-queue-initialization-receipt')}
        }
        if(defined(my $g=$s->{goal_cooldown})) {
            exact($g,'clock_id eligible_at sequence') && plain($g->{clock_id},200) && number($g->{eligible_at})
                && integer($g->{sequence},1,$s->{sequence}) && $g->{clock_id} eq $s->{clock_id} or fail('invalid-goal-cooldown');
        }
        if(defined(my $out=$s->{last_outcome})) {
            exact($out,'sequence nonce kind status reason inbox row_id retirement_sha256') && integer($out->{sequence},1)
                && $out->{sequence}==$s->{terminal_sequence} && nonce($out->{nonce})
                && ($out->{kind}//'')=~/\A(?:delivery|goal-resume)\z/ or fail('invalid-last-outcome');
            validate_terminal({status=>$out->{status},reason=>$out->{reason}});
            !defined($out->{row_id}) || nonce($out->{row_id}) or fail('invalid-last-row');
            !defined($out->{inbox}) || plain($out->{inbox},512) && $out->{inbox}=~m{\Astate/inbox/[a-z][a-z0-9-]*/[A-Za-z0-9][A-Za-z0-9._-]*\.md\z} or fail('invalid-last-inbox');
            $out->{kind} ne 'goal-resume' || !defined($out->{row_id}) && !defined($out->{inbox}) or fail('goal-retired-a-row');
            !defined($out->{retirement_sha256}) || hash_ok($out->{retirement_sha256}) or fail('invalid-retirement-receipt');
            $out->{status} ne 'prior-effect-unknown' || defined($out->{retirement_sha256}) or fail('unknown-retirement-receipt-missing');
        }else { !$s->{terminal_sequence} or fail('lost-terminal-outcome') }
        validate_active($s->{active},$s,$v) if defined $s->{active};
    }
    return $v;
}
sub decode {
    my ($raw)=@_;
    defined($raw) && !ref($raw) && length($raw)<=$MAX_BYTES or fail('record-too-large');
    my $v=eval { MercuryChange::decode($raw) };
    !$@ or fail('invalid-or-duplicate-json');return validate($v);
}
sub initialize {
    my ($b,$scopes,$clock_id)=@_;
    exact($b,'project_id collaboration app') && exact($scopes,'left right') && plain($clock_id,200) or fail('invalid-initialization');
    my $v={schema=>1,record=>'input-state',%{copy($b)},revision=>1,seats=>{}};
    for(qw(left right)) {
        $v->{seats}{$_}={revision=>1,sequence=>0,terminal_sequence=>0,scope=>copy($scopes->{$_}),clock_id=>$clock_id,
            scope_state=>'tracked',retirement=>undef,epoch=>0,
            active=>undef,last_outcome=>undef,goal_cooldown=>undef,queue_bootstrap=>undef};
    }
    return validate($v);
}
sub seat {
    my ($v,$name)=@_;validate($v);
    defined($name) && !ref($name) && $name=~/\A(?:left|right)\z/ or fail('invalid-seat-name');return $v->{seats}{$name};
}
sub handle {
    my ($v,$name)=@_;my $s=seat($v,$name);my $a=$s->{active};
    return {binding_digest=>digest({map {$_=>$v->{$_}} qw(project_id collaboration app)}),seat=>$name,scope_digest=>digest($s->{scope}),clock_id=>$s->{clock_id},
        revision=>$s->{revision},sequence=>$s->{sequence},nonce=>$a?$a->{origin}{nonce}:undef,
        generation=>$a?$a->{owner}{generation}:0};
}
sub checked {
    my ($v,$name,$h)=@_;my $s=seat($v,$name);
    exact($h,'binding_digest seat scope_digest clock_id revision sequence nonce generation') && same($h,handle($v,$name)) or fail('stale-episode-handle');return $s;
}
sub intent {
    my ($v,$name,$h)=@_;my $s=checked($v,$name,$h);my $a=$s->{active};
    $a && $a->{operation} && $a->{operation}{stage} eq 'issued' or fail('operation-not-issued');
    return copy(operation_intent($a));
}
sub wait_budget {
    my ($v,$name,$h,$c,$seconds)=@_;my $s=checked($v,$name,$h);my $a=$s->{active} or fail('no-active-episode');
    number($seconds) or fail('invalid-wait');clock($c,$a->{origin}{budget},0);
    my $remaining=$a->{origin}{budget}{deadline}-$c->{now};$remaining=0 if $remaining<0;
    return {seconds=>$seconds<$remaining?$seconds:$remaining,deadline=>$a->{origin}{budget}{deadline}};
}
sub terminal {
    my ($a,$status,$reason)=@_;
    $a->{step}='terminal';$a->{terminal}={status=>$status,reason=>$reason};
    $a->{queue}{stage}='retiring' if $a->{queue};
}
# Recovery-only boot decisions. The launcher must independently prove target
# quiescence, exact process absence and the OS clock identity. Neither a foreign
# clock string nor a lost client supplies that proof; no process is signalled here.
sub retire_runtime {
    my ($s,$e)=@_;
    exact($e,'type clock proof') && $s->{scope_state} eq 'tracked' or fail('runtime-already-retired');
    observation_clock($e->{clock});my $a=$s->{active};my $op=$a?$a->{operation}:undef;
    if($a) {
        clock($e->{clock},$a->{origin}{budget},0) if $e->{clock}{id} eq $s->{clock_id};
        !$a->{queue} || $a->{queue}{stage} ne 'awaiting-association' or fail('queue-association-pending');
    }
    my $r={scope=>copy($s->{scope}),clock_id=>$s->{clock_id},observed_clock=>copy($e->{clock}),proof=>copy($e->{proof}),
        episode=>episode_summary($a),operation=>$op?{sha256=>digest($op),epoch=>$op->{epoch},nonce=>$op->{nonce},
            step=>$op->{step},stage=>$op->{stage},fence_status=>$op->{fence}?$op->{fence}{status}:undef}:undef};
    validate_retirement($r);$s->{retirement}=$r;$s->{scope_state}='retired';
    if($a && !$a->{terminal}) {
        my $status=$a->{step} eq 'submit'?'partial':$a->{issued}{text}?'no-effect':'unissued';
        if($op && $op->{stage}=~/\A(?:issued|unknown)\z/) {$status='prior-effect-unknown'}
        elsif($op && $op->{fence} && $op->{fence}{status} eq 'completed') {
            $status=$op->{step} eq 'text'?'partial':'transport-completed';
        }
        $a->{operation}=undef;terminal($a,$status,'runtime-retired');
    }
}
# Whole-launch replacement: both old seats are retired and every old queue row
# has been acknowledged before a fresh owned runtime can receive any input. App
# identity may change on update; project/collaboration and sequence history cannot.
sub bind_runtime {
    my ($old,$q)=@_;validate($old);
    exact($q,'revision binding scopes clock proofs') && integer($q->{revision},1) && $q->{revision}==$old->{revision}
        && exact($q->{binding},'project_id collaboration app') && exact($q->{scopes},'left right')
        && exact($q->{proofs},'left right') or fail('invalid-boot-binding');
    observation_clock($q->{clock});
    $q->{binding}{project_id} eq $old->{project_id} && same($q->{binding}{collaboration},$old->{collaboration})
        or fail('boot-project-binding-changed');
    physical($q->{binding}{app});my $v=copy($old);
    for my $name(qw(left right)) {
        my $s=$v->{seats}{$name};my $p=$q->{proofs}{$name};my $scope=$q->{scopes}{$name};
        $s->{scope_state} eq 'retired' && !$s->{active} or fail('old-runtime-not-retired');
        exact($p,'retirement_sha256 scope_sha256 clock_id slot ownership evidence_sha256')
            && ($p->{retirement_sha256}//'') eq digest($s->{retirement}) && ($p->{scope_sha256}//'') eq digest($scope)
            && plain($p->{clock_id},200) && $p->{clock_id} eq $q->{clock}{id}
            && ($p->{slot}//'') eq '0:idle:-' && ($p->{ownership}//'') eq 'fresh-owned'
            && hash_ok($p->{evidence_sha256}) or fail('fresh-runtime-not-proved');
        my $c=$s->{retirement}{observed_clock};
        # A second reboot may interrupt retirement before rebinding. Proven
        # old-target death remains valid; fresh ownership/slot evidence must
        # belong to the current boot. Only same-clock times are comparable.
        $q->{clock}{id} ne $c->{id} || $q->{clock}{now}>=$c->{now} or fail('boot-observation-clock-changed');
        MercuryInput::validate_scope($scope);
        MercuryInput::runtime_guard($scope) ne MercuryInput::runtime_guard($s->{scope}) or fail('cannot-reset-same-target');
        $s->{revision}<$MAX_COUNTER or fail('revision-exhausted');
        if(my $g=$s->{goal_cooldown}) {
            # Foreign-clock cooldowns are elapsed, only at this proved boot
            # boundary. Same-clock reservations remain byte-for-byte unchanged.
            if($g->{clock_id} ne $q->{clock}{id}) {$g->{clock_id}=$q->{clock}{id};$g->{eligible_at}=$q->{clock}{now}}
        }
        $s->{scope}=copy($scope);$s->{clock_id}=$q->{clock}{id};$s->{scope_state}='tracked';$s->{epoch}=0;$s->{revision}++;
    }
    $v->{revision}<$MAX_COUNTER or fail('revision-exhausted');$v->{revision}++;$v->{app}=copy($q->{binding}{app});
    return validate($v);
}
sub transition {
    my ($old,$name,$h,$e)=@_;checked($old,$name,$h);
    ref($e) eq 'HASH' && plain($e->{type},40) or fail('invalid-event');
    my $v=copy($old);my $s=$v->{seats}{$name};my $a=$s->{active};my $type=$e->{type};
    if($type eq 'queue-reserve') {
        exact($e,'type queue_id pending_sha256') && nonce($e->{queue_id}) && hash_ok($e->{pending_sha256})
            && !$s->{queue_bootstrap} && !$s->{sequence} && !$s->{epoch} && !$a && $s->{scope_state} eq 'tracked'
            or fail('queue-bootstrap-not-fresh');
        $s->{queue_bootstrap}={phase=>'reserved',queue_id=>$e->{queue_id},pending_sha256=>$e->{pending_sha256},ledger_sha256=>undef};
    }elsif($type eq 'queue-confirm') {
        my $q=$s->{queue_bootstrap};
        exact($e,'type queue_id pending_sha256 ledger_sha256') && $q && $q->{phase} eq 'reserved'
            && nonce($e->{queue_id}) && $e->{queue_id} eq $q->{queue_id}
            && hash_ok($e->{pending_sha256}) && $e->{pending_sha256} eq $q->{pending_sha256}
            && hash_ok($e->{ledger_sha256}) && $e->{ledger_sha256} eq digest($old)
            or fail('queue-bootstrap-receipt-mismatch');
        $q->{phase}='initialized';$q->{ledger_sha256}=$e->{ledger_sha256};
    }elsif($type eq 'start') {
        exact($e,'type origin worker clock') && !$a && $s->{scope_state} eq 'tracked' or fail('seat-not-idle');
        my $o=validate_origin($e->{origin});process($e->{worker});clock($e->{clock},$o->{budget},1);
        $e->{clock}{id} eq $s->{clock_id} or fail('runtime-clock-changed');
        # A start uses its captured original start; callers cannot postpone the
        # beginning of a lease or cooldown by submitting a historical timestamp.
        $e->{clock}{now}==$o->{budget}{started} or fail('start-clock-mismatch');
        $s->{sequence}<$MAX_COUNTER or fail('sequence-exhausted');
        $s->{epoch}<2147483647 or fail('input-epoch-exhausted');
        if($o->{kind} eq 'goal-resume') {
            my $g=$s->{goal_cooldown};
            !$g || $g->{clock_id} eq $e->{clock}{id} && $e->{clock}{now}>=$g->{eligible_at} or fail('goal-cooldown-pending');
            $s->{goal_cooldown}={clock_id=>$e->{clock}{id},eligible_at=>$o->{budget}{started}+$o->{policy}{cooldown},sequence=>$s->{sequence}+1};
        }
        $s->{sequence}++;
        my $q=$o->{kind} eq 'delivery' && defined($o->{row_id})?{row_id=>$o->{row_id},stage=>'awaiting-association',receipt=>undef}:undef;
        $s->{active}={sequence=>$s->{sequence},origin=>copy($o),origin_digest=>digest($o),scope_digest=>digest($s->{scope}),owner=>{process=>copy($e->{worker}),generation=>1},
            step=>'text',attempts=>{text=>0,submit=>0},issued=>{text=>0,submit=>0},used_nonces=>[],used_buffers=>[],operation=>undef,queue=>$q,terminal=>undef};
    }elsif($type eq 'retire-runtime') {retire_runtime($s,$e)}
    else {
        $a or fail('no-active-episode');
        $s->{scope_state} eq 'tracked' || $type eq 'queue-ack' || $type eq 'complete' or fail('runtime-retired-no-input');
        my $op=$a->{operation};
        if($type eq 'associate' || $type eq 'queue-ack') {
            exact($e,'type receipt') && $a->{queue} or fail('no-associated-queue');receipt($a,$e->{receipt});
            my $q=$a->{queue};
            $q->{stage} eq ($type eq 'associate'?'awaiting-association':'retiring') or fail('queue-transition-order');
            $q->{stage}=$type eq 'associate'?'associated':'acked';$q->{receipt}=copy($e->{receipt});
        }elsif($type eq 'reserve') {
            exact($e,'type nonce buffer_nonce clock') && !$op && !$a->{terminal}
                && nonce($e->{nonce}) && nonce($e->{buffer_nonce}) && $e->{nonce} ne $e->{buffer_nonce} or fail('cannot-reserve-operation');
            !$a->{queue} || $a->{queue}{stage} eq 'associated' or fail('queue-association-pending');
            clock($e->{clock},$a->{origin}{budget},1);
            $s->{epoch}<2147483647 or fail('input-epoch-exhausted');
            !grep {$_ eq $e->{nonce}} @{$a->{used_nonces}} or fail('reused-operation-nonce');
            !grep {$_ eq $e->{buffer_nonce}} @{$a->{used_buffers}} or fail('reused-buffer-nonce');
            my $step=$a->{step};$a->{attempts}{$step}<$a->{origin}{limits}{$step} or fail('retry-limit');
            $a->{attempts}{$step}++;push @{$a->{used_nonces}},$e->{nonce};push @{$a->{used_buffers}},$e->{buffer_nonce};
            $a->{operation}={epoch=>$s->{epoch},nonce=>$e->{nonce},buffer_nonce=>$e->{buffer_nonce},step=>$step,stage=>'reserved',fence=>undef};
        }elsif($type eq 'issue') {
            exact($e,'type clock') && $op && $op->{stage} eq 'reserved' or fail('operation-already-consumed');
            clock($e->{clock},$a->{origin}{budget},1);$op->{stage}='issued';$a->{issued}{$op->{step}}++;
        }elsif($type eq 'withdraw') {
            exact($e,'type') && $op && $op->{stage} eq 'reserved' or fail('issued-operation-not-withdrawable');$a->{operation}=undef;
        }elsif($type eq 'recovery-reserve') {
            exact($e,'type') && !$a->{terminal} && $op
                && $op->{stage}=~/\A(?:issued|unknown|fenced|retiring)\z/ or fail('invalid-recovery-stage');
            # Only the common revision epilogue changes. This is a durable
            # observation generation, not input permission or a made-up receipt.
        }elsif($type eq 'observe') {
            exact($e,'type raw') && MercuryInput::string($e->{raw}) && length($e->{raw})<=1024
                && $op && $op->{stage}=~/\A(?:issued|unknown)\z/ or fail('invalid-observation-stage');
            my $out=MercuryInput::outcome(operation_intent($a),$e->{raw});
            if($out->{status} eq 'unknown') {$op->{stage}='unknown'}
            else {$op->{stage}='fenced';$op->{fence}={raw=>$e->{raw},status=>$out->{status}}}
        }elsif($type eq 'retire') {
            exact($e,'type') && $op && $op->{stage} eq 'fenced' or fail('no-acknowledged-fence');$op->{stage}='retiring';
        }elsif($type eq 'retired') {
            exact($e,'type raw') && $op && $op->{stage} eq 'retiring' or fail('missing-durable-retirement-intent');
            MercuryInput::string($e->{raw}) && $e->{raw} eq sprintf('%d:idle:-',$op->{epoch}+1) or fail('retirement-not-acknowledged');
            $s->{epoch}=$op->{epoch}+1;$a->{operation}=undef;
            if($op->{fence}{status} eq 'completed') {
                if($op->{step} eq 'text') {$a->{step}='submit'}
                else {terminal($a,'transport-completed','tmux-completed-and-fenced')}
            }
        }elsif($type eq 'expire') {
            exact($e,'type clock') && !$op && !$a->{terminal} or fail('pending-operation-must-settle');
            clock($e->{clock},$a->{origin}{budget},0);
            $e->{clock}{now}>=$a->{origin}{budget}{deadline} or fail('episode-not-expired');
            !$a->{queue} || $a->{queue}{stage} eq 'associated' or fail('queue-association-pending');
            terminal($a,$a->{step} eq 'submit'?'partial':$a->{issued}{text}?'no-effect':'unissued','episode-expired');
        }elsif($type eq 'complete') {
            exact($e,'type') && $a->{terminal} && !$op or fail('episode-not-terminal');
            !$a->{queue} || $a->{queue}{stage} eq 'acked' or fail('durable-queue-ack-required');
            my $o=$a->{origin};$s->{terminal_sequence}=$a->{sequence};
            $s->{last_outcome}={sequence=>$a->{sequence},nonce=>$o->{nonce},kind=>$o->{kind},%{$a->{terminal}},
                inbox=>$o->{kind} eq 'delivery' && $o->{inbox}?$o->{inbox}{path}:undef,
                row_id=>$a->{queue}?$a->{queue}{row_id}:undef,
                retirement_sha256=>$s->{scope_state} eq 'retired'?digest($s->{retirement}):undef};
            $s->{active}=undef;
        }elsif($type eq 'adopt') {
            exact($e,'type absence worker') && exact($e->{absence},'process state')
                && ($e->{absence}{state}//'') eq 'absent' && same($e->{absence}{process},$a->{owner}{process}) or fail('old-owner-not-proved-absent');
            process($e->{worker});!same($e->{worker},$a->{owner}{process}) or fail('cannot-adopt-self');
            $a->{owner}{generation}<$MAX_COUNTER or fail('owner-generation-exhausted');
            $a->{owner}={process=>copy($e->{worker}),generation=>$a->{owner}{generation}+1};
        }else {fail('unsupported-event')}
    }
    $s->{revision}<$MAX_COUNTER && $v->{revision}<$MAX_COUNTER or fail('revision-exhausted');
    $s->{revision}++;$v->{revision}++;return validate($v);
}
1;
