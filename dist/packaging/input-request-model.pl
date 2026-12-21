# Pure request wire format and deterministic text. Values are untrusted proposals:
# rendering proves no current task, receipt, physical binding or input authority.
# The actual checker must read canonical state and compare these bytes itself.
package MercuryInputRequestModel;
use strict;
use warnings;
use JSON::PP ();
use Digest::SHA qw(sha256_hex);
use Encode qw(encode FB_CROAK LEAVE_SRC);
use File::Basename qw(dirname);
require(dirname(__FILE__).'/input-transport.pl');
my $JSON=JSON::PP->new->utf8->canonical;
my $TEXT=JSON::PP->new->canonical;
my $COUNTER=9007199254740991;
sub fail {die "input-request-model: $_[0]\n"}
sub exact {MercuryInput::exact(@_)}
sub integer {MercuryInput::integer($_[0],$_[1]//0,$_[2]//$COUNTER)}
sub plain {MercuryInput::plain(@_)}
sub hash_ok {MercuryInput::string($_[0]) && $_[0]=~/\A[a-f0-9]{64}\z/}
sub id {plain($_[0],40) && $_[0]=~/\A[a-z][a-z0-9-]*\z/}
sub same {$JSON->encode($_[0]) eq $JSON->encode($_[1])}
sub counter {
    # Canonical legacy counters may be decimal text. Normalize a private scalar
    # only when deriving a new descriptor; never change the retained record.
    my $v=$_[0];return $v if integer($v);
    MercuryInput::string($v) && $v=~/\A(?:0|[1-9][0-9]{0,15})\z/ or fail('invalid-canonical-counter');
    my $n=0+$v;integer($n) or fail('invalid-canonical-counter');return $n;
}
sub validate {
    my ($d)=@_;
    # Exact retained v1 shape, for recovery/retirement. Never infer an upgrade.
    if(exact($d,'fingerprint cap transport')) {
        hash_ok($d->{fingerprint}) && plain($d->{cap},2048) && plain($d->{transport},64)
            or fail('invalid-legacy-dispatch');return 1;
    }
    exact($d,'schema route assignment identity') && integer($d->{schema},2,2)
        && plain($d->{route},32) && hash_ok($d->{assignment}) or fail('invalid-typed-dispatch');
    my ($r,$i)=@{$d}{qw(route identity)};
    if($r eq 'handoff') {
        exact($i,'task_id request_sha256 delivery_kind sequence') && plain($i->{task_id},200)
            && $i->{task_id}=~/\A[A-Za-z0-9][A-Za-z0-9._:-]*\z/ && hash_ok($i->{request_sha256})
            && plain($i->{delivery_kind},16) && $i->{delivery_kind}=~/\A(?:legacy|review|result|transfer)\z/
            or fail('invalid-handoff-identity');
        ($i->{delivery_kind} eq 'legacy' ? !defined($i->{sequence}) : integer($i->{sequence}))
            or fail('invalid-handoff-sequence');
    }elsif($r eq 'workflow-ask' || $r eq 'workflow-continue') {
        exact($i,'revision') && integer($i->{revision}) or fail('invalid-notice-identity');
    }elsif($r eq 'workflow-ownership') {
        exact($i,'revision request_sha256') && integer($i->{revision}) && hash_ok($i->{request_sha256})
            or fail('invalid-ownership-identity');
    }elsif($r eq 'assignment') {
        exact($i,'') or fail('invalid-assignment-identity');
    }elsif($r eq 'competition') {
        exact($i,'revision phase') && integer($i->{revision}) && plain($i->{phase},32)
            && $i->{phase}=~/\A(?:submissions|scoring|awaiting-operator)\z/ or fail('invalid-competition-identity');
    }else {fail('unsupported-request-route')}
    return 2;
}
sub binding {
    my ($b)=@_;
    exact($b,'schema project_id collaboration mode launch seat participant kind incarnation')
        && integer($b->{schema},1,1) && plain($b->{project_id},40) && $b->{project_id}=~/\A[a-z0-9][a-z0-9-]*\z/
        && plain($b->{mode},16) && $b->{mode} eq 'strict'
        && plain($b->{launch},128) && $b->{launch}=~/\Al-[A-Za-z0-9._-]+\z/
        && plain($b->{seat},8) && $b->{seat}=~/\A(?:left|right)\z/
        && id($b->{participant}) && id($b->{kind}) && integer($b->{incarnation},1) or fail('invalid-request-binding');
    my $p=$b->{collaboration};
    exact($p,'path device inode') && plain($p->{path},4096) && $p->{path}=~m{\A/}
        && $p->{path}!~m{//|/(?:\.|\.\.)(?:/|$)|/$} && $p->{path}!~/[\x7f-\x9f]/
        && integer($p->{device},0,1e16-1) && integer($p->{inode},1,1e16-1) or fail('invalid-collaboration-binding');
    my $bytes=eval {encode('UTF-8',$p->{path},FB_CROAK|LEAVE_SRC)};
    !$@ && length($bytes)<=4096 or fail('invalid-collaboration-encoding');return $b;
}
sub render {
    my ($d,$b)=@_;validate($d)==2 or fail('legacy-request-unverifiable');binding($b);
    my ($r,$i)=@{$d}{qw(route identity)};
    # The path is quoted data, never interpolated into a shell command.
    my $where='Use the Mercury collaboration '.$TEXT->encode($b->{collaboration}{path}).'. ';
    my $instruction;
    if($r eq 'handoff') {
        $instruction='Read its current HANDOFF.md for task '.$i->{task_id}.'. Run mercury workflow ack '.$i->{request_sha256}.
            '; continue this existing task only if that acknowledgement succeeds and current roles permit it.';
    }elsif($r eq 'workflow-ownership') {
        $instruction='Read its current HANDOFF.md and workflow status. Run mercury workflow ack '.$i->{request_sha256}.
            '; take ownership of the existing authorized task only if that acknowledgement succeeds and current roles permit it.';
    }elsif($r eq 'workflow-ask') {
        $instruction='Run mercury workflow ask; only if it succeeds, ask the Operator what is next or whether to finish the pending task. This notice supplies no new task grant.';
    }elsif($r eq 'workflow-continue') {
        $instruction='Run mercury workflow continue; only if it succeeds, resume the existing authorized task under the current roles and handoff.';
    }elsif($r eq 'assignment') {
        $instruction='Read mercury team status and the current project context. Run mercury workflow ready --expect-assignment '.$d->{assignment}.
            '; only if it succeeds, follow those roles. In single mode, the inactive participant must stand down. Read workflow status for task authority.';
    }else {
        $instruction='Run mercury team status and mercury team guide. The expected revision is '.sprintf('%d',$i->{revision}).
            ' and phase is '.$i->{phase}.'. Act only within the current authorized competition phase and your missing submission or score. Keep blind material private; follow the guide when awaiting an Operator decision.';
    }
    $instruction=$where.$instruction;
    my $digest=sha256_hex($JSON->encode({schema=>2,dispatch=>$d,provenance=>$b}));
    my $inbox="# Mercury wake inbox\nprotocol_version: 2\ngenerated_by: mercury-live\n".
        "project_id: $b->{project_id}\nlaunch_id: $b->{launch}\ntarget_agent: $b->{participant}\n".
        "route: $r\nrequest_binding: $digest\noperator_action_required: no\n\n## Instruction\n$instruction\n";
    return {instruction=>$instruction,inbox=>$inbox,request_binding=>$digest,authority=>'none'};
}
sub inbox_bytes {my $r=render(@_);return encode('UTF-8',$r->{inbox},FB_CROAK|LEAVE_SRC)}
sub wake_payload {
    my ($b,$path)=@_;binding($b);
    plain($path,512) && $path=~m{\Astate/inbox/\Q$b->{participant}\E/[A-Za-z0-9][A-Za-z0-9._-]*\.md\z}
        or fail('invalid-inbox-path');
    return 'Mercury wake: read '.$b->{collaboration}{path}.'/'.$path.
        ' and follow it only if still applicable. This was auto-submitted by mercury-live; Operator should not forward or resend it.';
}
sub coalesces {
    my ($incoming,$old,$handoff)=@_;
    my $a=$incoming->{dispatch};my $b=$old->{dispatch};my $av=validate($a);my $bv=validate($b);
    return 0 if $av!=$bv;
    if($av==1) {
        return $b->{cap}=~/\Aworkflow:/ if $a->{cap}=~/\Aworkflow:/;
        return $b->{cap}=~/\Ateam:/ if $a->{cap}=~/\Ateam:/;
        return $handoff && $a->{transport} eq 'handoff' && $b->{transport} eq 'handoff'
            && $a->{fingerprint} eq $b->{fingerprint};
    }
    # Retain distinct revisions until the actual checker proves obsolescence.
    # A different prompt cannot evict a canonical row merely by copying its ID.
    return 0 if $a->{route} eq 'handoff' && !$handoff;
    return same($a,$b) && same({map {$_=>$incoming->{$_}} qw(launch_id token tuple prompt)},
                              {map {$_=>$old->{$_}} qw(launch_id token tuple prompt)});
}
sub priority {
    my ($d)=@_;return $d->{cap}=~/\A(?:workflow|team):/ if validate($d)==1;
    return $d->{route} ne 'handoff';
}
1;
