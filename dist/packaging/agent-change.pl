# Agent-change durable journal. No process control, roster writes or task grants.
# Every access holds team.lock; team.pl remains the only roster publisher.
package MercuryChange;
use strict;
use warnings;
use JSON::PP ();
use Storable ();
use Digest::SHA qw(sha256_hex);
use Fcntl qw(:DEFAULT :flock :mode O_NOFOLLOW O_NONBLOCK);
use Cwd qw(abs_path);
use File::Basename qw(dirname);
use File::Spec;
use File::Temp qw(tempfile);
use IO::Handle ();
use Time::HiRes qw(time sleep);
require(File::Spec->rel2abs(dirname(__FILE__)).'/project-format.pl');

my $JSON=JSON::PP->new->utf8->canonical->pretty;
my $MAX=2097152;
my $DECODE={};
sub fail {die "agent change: $_[0]\n"}
sub same {MercuryRoster::_same(@_)}
sub copy {MercuryRoster::_copy($_[0])}
sub integer {MercuryRoster::_int($_[0])}
sub keys_exact {ref($_[0]) eq 'HASH' && join(',',sort keys %{$_[0]}) eq join(',',sort split / /,$_[1])}
sub scalar_text {defined($_[0]) && !ref($_[0]) && $_[0] =~ /\S/ && length($_[0]) <= $_[1] && $_[0] !~ /[\x00-\x08\x0b-\x1f\x7f]/}
# Retain every authority field, including task, delivery identity/owner, launch,
# assignment/readiness and projections. Only a staying owner's acknowledged/working
# checkpoint is permitted drift. This projection is not a workflow validator or gate.
sub workflow_authority_digest {
    my ($w,$staying)=@_;
    ref($w) eq 'HASH' && defined($staying) && !ref($staying) or fail('invalid workflow authority input');
    my $v=copy($w);delete @{$v}{qw(revision updated updated_by)};
    my $d=$v->{delivery};
    if(ref($d) eq 'HASH' && ($d->{to}//'') eq $staying && ($d->{stage}//'') =~ /\A(?:acknowledged|working)\z/) {
        $d->{stage}='acknowledged';delete @{$d}{qw(progress_at checkpoint checkpoint_hash)};
    }
    return sha256_hex(JSON::PP->new->utf8->canonical->encode($v));
}
sub identity {
    my ($p)=@_;my @s=lstat($p);
    @s && S_ISDIR($s[2]) && (abs_path($p)//'') eq $p or fail('physical directory required');
    return {path=>$p,device=>0+$s[0],inode=>0+$s[1]};
}
sub safe_path {
    my ($store,$p)=@_;my $root=$store->{collab};
    ($p eq $root || index($p,"$root/")==0) && $p !~ m{/(?:\.|\.\.)(?:/|$)} or fail('path outside collaboration');
    my $x=$p;
    while(1){-l $x and fail('linked journal path');last if $x eq $root;$x=dirname($x)}
}
sub sync_path {
    my ($store,$p)=@_;safe_path($store,$p);
    sysopen(my $h,$p,O_RDONLY|O_NOFOLLOW|O_NONBLOCK) or fail("cannot open durability barrier: $!");
    $h->sync or fail("durability barrier failed: $!");close($h) or fail('cannot close durability barrier');
}
sub directory {
    my ($store,$p)=@_;safe_path($store,$p);
    return if -d $p;
    !-e $p or fail('journal directory is not a directory');
    mkdir($p,0700) or fail("cannot create journal directory: $!");
    sync_path($store,dirname($p));
}
sub open_store {
    my ($collab,$id,$kinds,$mode)=@_;
    $mode eq 'shared' || $mode eq 'exclusive' or fail('invalid lock mode');
    $id=MercuryProjectFormat::assert_project({collab=>$collab,project_id=>$id});
    # The physical context survives acquisition; never resolve an alias here.
    my $store={collab=>$collab,id=>$id,kinds=>$kinds,mode=>$mode,identity=>identity($collab)};
    my $dir="$collab/state";safe_path($store,$dir);
    if (!-e $dir && $mode eq 'shared') {return $store}
    directory($store,$dir) if $mode eq 'exclusive';
    -d $dir or fail('state is not a directory');
    my $lp="$dir/team.lock";safe_path($store,$lp);
    if (!-e $lp && $mode eq 'shared') {
        !-e "$dir/agent-change.json" && !-l "$dir/agent-change.json" or fail('journal without team lock');
        return $store;
    }
    sysopen(my $h,$lp,($mode eq 'exclusive'?O_RDWR|O_CREAT:O_RDONLY)|O_NOFOLLOW|O_NONBLOCK,0600)
      or fail("cannot open team lock: $!");
    my @s=stat($h);@s && S_ISREG($s[2]) && $s[4]==$< or fail('unsafe team lock');
    my $end=time()+3;
    until(flock($h,($mode eq 'exclusive'?LOCK_EX:LOCK_SH)|LOCK_NB)){time()<$end or fail('team lock busy');sleep .02}
    MercuryProjectFormat::assert_project({collab=>$collab,project_id=>$id});
    $store->{lock}=$h;return $store;
}
# Internal team writer only: never convert a caller's shared lock to exclusive.
sub inherited_store {
    my ($collab,$id,$kinds)=@_;
    my $h=MercuryBootstrap::inherited_ex_lock($collab) or fail('inherited exclusive team lock required');
    my $store={collab=>$collab,id=>$id,kinds=>$kinds,mode=>'exclusive',identity=>identity($collab),lock=>$h};
    locked($store,1);
    # A conforming converter takes team EX. This borrowed team EX excludes it;
    # a component-only lock must never be passed as this authority context.
    $store->{id}=MercuryProjectFormat::assert_project({collab=>$collab,project_id=>$id});
    return $store;
}
# In-process callers that already acquired team.lock pass their own handle. Unlike
# inherited_store this is not an entry point for an environment-supplied descriptor;
# the module caller owns lock acquisition and mode, avoiding any reacquisition below
# workflow/component locks. File/collaboration identity is still checked on access.
sub held_store {
    my ($collab,$id,$kinds,$handle,$mode)=@_;
    $mode eq 'shared' || $mode eq 'exclusive' or fail('invalid held lock mode');
    my $store={collab=>$collab,id=>$id,kinds=>$kinds,mode=>$mode,identity=>identity($collab),lock=>$handle};
    locked($store,0);
    # The caller retains team SH/EX, excluding a conforming team-EX converter.
    # No reacquisition/upgrade below inner locks, and no new deadline or cache.
    $store->{id}=MercuryProjectFormat::assert_project({collab=>$collab,project_id=>$id});
    return $store;
}
sub locked {
    my ($store,$write)=@_;
    !$write || $store->{mode} eq 'exclusive' or fail('exclusive team lock required');
    my $h=$store->{lock} or fail('team lock required');
    safe_path($store,"$store->{collab}/state/team.lock");
    my @a=stat($h);my @b=lstat("$store->{collab}/state/team.lock");
    @a && @b && S_ISREG($b[2]) && $a[0]==$b[0] && $a[1]==$b[1] or fail('team lock identity changed');
    same(identity($store->{collab}),$store->{identity}) or fail('collaboration identity changed');
}
sub read_file {
    my ($store,$p)=@_;safe_path($store,$p);
    sysopen(my $h,$p,O_RDONLY|O_NOFOLLOW|O_NONBLOCK) or fail("cannot read journal file: $!");
    my @s=stat($h);@s && S_ISREG($s[2]) && $s[4]==$< && $s[7]<=$MAX or fail('unsafe or oversized journal file');
    my $raw='';while(1){my $n=read($h,my $b,8192);defined($n) or fail('journal read failed');last unless $n;$raw.=$b;length($raw)<=$MAX or fail('journal file too large')}
    close $h;return $raw;
}
# Only decoded syntax is reused. Callers still read files and validate all current
# state. Serialized values keep retained memory bounded and never escape by reference.
sub fresh_decode_scope {
    my ($body)=@_;@_==1 && ref($body) eq 'CODE' or fail('invalid-decode-scope');
    local $DECODE->{active}={owner=>$$,entries=>{},order=>[],bytes=>0};
    return $body->();
}
sub decode_scope {
    my ($body)=@_;@_==1 && ref($body) eq 'CODE' or fail('invalid-decode-scope');
    return $body->() if $DECODE->{active} && $DECODE->{active}{owner}==$$;
    return fresh_decode_scope($body);
}
sub decode {
    my ($raw)=@_;my $s=$DECODE->{active};
    return _decode($raw) unless $s && $s->{owner}==$$ && defined($raw) && !ref($raw) && !utf8::is_utf8($raw);
    my $key=sha256_hex($raw);my $prior=$s->{entries}{$key};
    return Storable::thaw($prior->{value}) if $prior && $prior->{raw} eq $raw;
    # Native format preserves NV flags; the portable format can thaw floats as
    # strings. These private bytes never leave this process or outlive the scope.
    my $v=_decode($raw);my $saved=Storable::freeze($v);my $bytes=length($raw)+length($saved);
    return $v if $bytes>8388608;
    if($prior) {
        $s->{bytes}-=$prior->{bytes};delete $s->{entries}{$key};
        @{$s->{order}}=grep {$_ ne $key} @{$s->{order}};
    }
    while(@{$s->{order}}>=16 || $s->{bytes}+$bytes>8388608) {
        my $old=shift @{$s->{order}};my $entry=delete $s->{entries}{$old};$s->{bytes}-=$entry->{bytes};
    }
    $s->{entries}{$key}={raw=>$raw,value=>$saved,bytes=>$bytes};push @{$s->{order}},$key;$s->{bytes}+=$bytes;
    return $v;
}
# Explicit fresh parsing for owners whose accounting excludes ambient cache
# serialization. Preserve the caller's existing scope and use the same grammar.
sub decode_uncached { @_==1 or fail('uncached-decode-arguments');return _decode($_[0]); }
sub _decode {
    my ($raw)=@_;
    my $v=eval{$JSON->max_depth(64)->decode($raw)};
    !$@ && ref($v) eq 'HASH' or fail('invalid journal JSON object');
    # JSON::PP keeps the last duplicate key. After its grammar validation, scan the
    # same token stream to reject duplicates, including escaped spellings and nesting.
    my @stack;
    while($raw =~ /\G\s*("|[{}\[\]:,]|[^{}\[\]:,"\s]+)/gcs) {
        my $t=$1;
        if($t eq '"') {
            # Grammar is already validated. Find an unescaped closing quote
            # without one regex backtracking frame per character. Only keys
            # need a token copy and a second decode for escape equivalence.
            my $start=pos($raw)-1;my $end=$start+1;
            while(1) {
                my $quote=index($raw,'"',$end);
                $quote>=0 or fail('invalid journal JSON object');
                my $back=$quote-1;
                $back-- while $back>$start && substr($raw,$back,1) eq '\\';
                $end=$quote+1;
                last if ($quote-1-$back)%2==0;
            }
            pos($raw)=$end;
            if($raw =~ /\G(?=\s*:)/gc) {
                my $key=$JSON->decode(substr($raw,$start,$end-$start));
                my $seen=$stack[-1];
                ref($seen) eq 'HASH' && !exists($seen->{$key}) or fail('duplicate journal JSON key');
                $seen->{$key}=1;
            }
        }elsif($t eq '{'){push @stack,{}}
        elsif($t eq '['){push @stack,undef}
        elsif($t eq '}' || $t eq ']'){pop @stack}
    }
    return $v;
}
sub _tuple {
    my ($t,$k)=@_;
    no warnings 'once';
    return 0 unless keys_exact($t,'participant kind incarnation') && scalar_text($t->{participant},40)
      && $t->{participant} =~ /\A[a-z][a-z0-9-]*\z/ && !$MercuryRoster::RESERVED_ID{$t->{participant}}
      && defined($t->{kind}) && !ref($t->{kind}) && exists($k->{$t->{kind}})
      && integer($t->{incarnation}) && $t->{incarnation}>0;
    for my $kind(keys %$k){return 0 if $k->{$kind}{participant} eq $t->{participant} && $kind ne $t->{kind}}
    return 1;
}
sub validate {
    my ($store,$s)=@_;my $k=$store->{kinds};
    ref($s) eq 'HASH' or fail('invalid journal fields');
    my %fields=%$s;delete $fields{outcome};
    keys_exact(\%fields,'schema revision change_id project_id collaboration source_app launch_id seat original_tuple staying_tuple target operator_request authority admission phase attempts current_attempt conflict') or fail('invalid journal fields');
    integer($s->{schema}) && $s->{schema}==1 or fail('unsupported journal schema');
    integer($s->{revision}) && $s->{revision}>0 or fail('invalid journal revision');
    MercuryRoster::_change_id($s->{change_id}) or fail('invalid change id');
    ($s->{project_id}//'') eq $store->{id} or fail('journal belongs to another project');
    same($s->{collaboration},$store->{identity}) or fail('journal collaboration identity conflict');
    my $app=$s->{source_app};keys_exact($app,'path device inode') && scalar_text($app->{path},4096)
      && $app->{path} =~ m{\A/} && integer($app->{device}) && integer($app->{inode}) && $app->{inode}>0 or fail('invalid source app identity');
    MercuryRoster::launch_ok($s->{launch_id}) or fail('invalid journal launch');
    defined($s->{seat}) && !ref($s->{seat}) && $s->{seat} =~ /\A(?:left|right)\z/ or fail('invalid journal seat');
    _tuple($s->{original_tuple},$k) && _tuple($s->{staying_tuple},$k) or fail('invalid original/staying tuple');
    my ($old,$stay,$target)=@{$s}{qw(original_tuple staying_tuple target)};
    $old->{participant} ne $stay->{participant} && $old->{kind} ne $stay->{kind} or fail('duplicate original seats');
    keys_exact($target,'participant kind') && defined($target->{kind}) && !ref($target->{kind}) && exists($k->{$target->{kind}})
      && ($target->{participant}//'') eq $k->{$target->{kind}}{participant} or fail('invalid initial target');
    $target->{kind} ne $old->{kind} && $target->{kind} ne $stay->{kind} or fail('same or duplicate initial kind');
    scalar_text($s->{operator_request},16000) or fail('invalid operator request');
    my $a=$s->{authority};keys_exact($a,'roster_revision team_revision assignment_revision mode_revision work_mode active_agent lead reviewer workflow_revision') or fail('invalid authority fields');
    for(qw(roster_revision team_revision assignment_revision mode_revision workflow_revision)){integer($a->{$_}) or fail('invalid authority revision')}
    $a->{roster_revision}>0 && $a->{assignment_revision}<=$a->{team_revision} && $a->{mode_revision}<=$a->{team_revision} or fail('inconsistent authority revisions');
    my %active=map {$_=>1} ($old->{participant},$stay->{participant});
    (($a->{lead}//'') eq 'unassigned' && ($a->{reviewer}//'') eq 'unassigned')
      || ($active{$a->{lead}//''} && $active{$a->{reviewer}//''} && $a->{lead} ne $a->{reviewer}) or fail('invalid original roles');
    (($a->{work_mode}//'') eq 'dual' && ($a->{active_agent}//'') eq 'unassigned')
      || (($a->{work_mode}//'') eq 'single' && $active{$a->{active_agent}//''} && $a->{mode_revision}>0) or fail('invalid original work mode');
    keys_exact($s->{admission},'team workflow handoff claims plan lifecycle runtime') or fail('invalid admission evidence');
    for(values %{$s->{admission}}){defined($_) && !ref($_) && /\A[a-f0-9]{64}\z/ or fail('invalid admission digest')}
    defined($s->{phase}) && !ref($s->{phase}) && $s->{phase} =~ /\A(?:requested|preflighted|reserving|reserved|refused|cancelled)\z/ or fail('unsupported journal phase');
    !defined($s->{conflict}) or fail('unsupported journal conflict');
    ref($s->{attempts}) eq 'ARRAY' or fail('invalid journal attempts');
    if(terminal($s)) {
        keys_exact($s->{outcome},'reason reservation_state') && scalar_text($s->{outcome}{reason},4000)
          && defined($s->{outcome}{reservation_state}) && !ref($s->{outcome}{reservation_state})
          && $s->{outcome}{reservation_state} =~ /\A(?:none|unreserved|reserved)\z/ or fail('invalid terminal outcome');
        $s->{outcome}{reservation_state} ne 'reserved' || $s->{phase} eq 'cancelled' or fail('reserved changes may only be cancelled before stop');
    }else{!exists($s->{outcome}) or fail('outcome on unfinished change')}
    if($s->{phase} =~ /\A(?:reserving|reserved)\z/ || terminal($s) && $s->{outcome}{reservation_state} ne 'none'){
        @{$s->{attempts}}==1 or fail('initial reservation requires one attempt');
        my $attempt=$s->{attempts}[0];keys_exact($attempt,'reservation status') or fail('invalid attempt fields');
        my $reserved=$s->{phase} eq 'reserved' || terminal($s) && $s->{outcome}{reservation_state} eq 'reserved';
        ($attempt->{status}//'') eq ($reserved?'reserved':'intent') or fail('invalid attempt status');
        my $x=$attempt->{reservation};
        ref($x) eq 'HASH' && ref($x->{target_tuple}) eq 'HASH' && integer($x->{target_tuple}{incarnation}) or fail('invalid reserved tuple');
        my $n=0+$x->{target_tuple}{incarnation};$n>$old->{incarnation} or fail('invalid reserved incarnation');
        my $want={type=>'reservation',change_id=>$s->{change_id},attempt_id=>"$s->{change_id}/$s->{seat}/$n",attempt_kind=>'initial',
            launch_id=>$s->{launch_id},seat=>$s->{seat},base_revision=>0+$a->{roster_revision},result_revision=>$a->{roster_revision}+1,
            base_tuple=>$old,target_tuple=>{%$target,incarnation=>0+$n}};
        same($x,$want) && ($s->{current_attempt}//'') eq $want->{attempt_id} or fail('reservation intent conflict');
    }else{
        !@{$s->{attempts}} && !defined($s->{current_attempt}) or fail('attempt outside reservation phase');
    }
    return $s;
}
sub immutable {
    my ($s)=@_;return {map {$_=>copy($s->{$_})} qw(schema change_id project_id collaboration source_app launch_id seat original_tuple staying_tuple target operator_request authority admission)};
}
sub terminal {$_[0]{phase} =~ /\A(?:refused|cancelled)\z/}
sub checked_origin {
    my ($store,$s,$origin)=@_;validate($store,$s);validate($store,$origin);
    $origin->{revision}==1 && $origin->{phase} eq 'requested' && same(immutable($origin),immutable($s)) or fail('origin record conflict');
    return $s;
}
sub ordinary_state {
    my ($s,$operation)=@_;scalar_text($operation,100) or fail('invalid mutation operation');
    !$s || terminal($s) or fail("$operation refused: agent change $s->{change_id} is open ($s->{phase})");
    return 1;
}
sub read_current {
    my ($store)=@_;my $p="$store->{collab}/state/agent-change.json";safe_path($store,$p);
    return undef unless -e $p || -l $p;
    locked($store,0);
    my $s=validate($store,decode(read_file($store,$p)));
    my $origin=decode(read_file($store,"$store->{collab}/state/agent-changes/$s->{change_id}/origin.json"));
    return checked_origin($store,$s,$origin);
}
# Shared ordinary-mutation predicate. Later lifecycle/candidate exceptions must be
# explicit phase/attempt-bound routes. Strict quiescence leaves no ordinary task
# progress permission during a change. This predicate alone does not bind an actor.
sub assert_mutation {
    my ($store,$operation)=@_;locked($store,0);
    scalar_text($operation,100) or fail('invalid mutation operation');
    my $s=read_current($store);
    return ordinary_state($s,$operation);
}
sub write_file {
    my ($store,$p,$s)=@_;locked($store,1);safe_path($store,$p);
    !-e $p || -f $p or fail('journal destination is not regular');
    my $raw=$JSON->encode($s);length($raw)<=$MAX or fail('journal exceeds storage limit');
    my ($out,$tmp)=tempfile('.agent-change.XXXXXX',DIR=>dirname($p),UNLINK=>1);
    chmod(0600,$tmp) or fail('cannot protect journal stage');binmode $out;
    print {$out} $raw or fail('cannot write journal stage');
    # CHANGE_SYNC_FILE
    $out->flush && $out->sync or fail('cannot sync journal stage');
    close($out) or fail('cannot close journal stage');
    rename($tmp,$p) or fail('cannot publish journal');
    # CHANGE_SYNC_DIR
    sync_path($store,dirname($p));
}
sub create {
    my ($store,$s)=@_;locked($store,1);validate($store,$s);
    $s->{phase} eq 'requested' && $s->{revision}==1 or fail('new change must start requested at revision one');
    my $old=read_current($store);!$old || terminal($old) or fail('another change is open');
    my $history="$store->{collab}/state/agent-changes";safe_path($store,$history);
    my $dir="$history/$s->{change_id}";safe_path($store,$dir);
    # A crash after origin publication but before current publication burns this id.
    # Keep that orphan evidence; a fresh request uses another id, never silently adopts it.
    !-e $dir or fail('change id already used');
    if($old){
        my $final="$history/$old->{change_id}/final.json";
        if(-e $final || -l $final){same(decode(read_file($store,$final)),$old) or fail('terminal history conflict');sync_path($store,$final);sync_path($store,dirname($final))}
        else{write_file($store,$final,$old)}
    }
    directory($store,$history);directory($store,$dir);
    write_file($store,"$dir/origin.json",$s);
    write_file($store,"$store->{collab}/state/agent-change.json",$s);
    return copy($s);
}
sub _save {
    my ($store,$old,$next)=@_;
    validate($store,$next);
    same(immutable($old),immutable($next)) && $next->{revision}==$old->{revision}+1 or fail('journal authority or revision changed');
    write_file($store,"$store->{collab}/state/agent-change.json",$next);
    return copy($next);
}
sub reconfirm {
    my ($store,$s)=@_;locked($store,1);
    for my $p ("$store->{collab}/state/agent-changes/$s->{change_id}/origin.json","$store->{collab}/state/agent-change.json") {
        sync_path($store,$p);sync_path($store,dirname($p));
    }
}
sub update {
    my ($store,$id,$revision,$next)=@_;locked($store,1);
    my $old=read_current($store) or fail('no current change');
    defined($id) && $id eq $old->{change_id} && integer($revision) && $revision==$old->{revision} or fail('stale journal revision');
    my %edges=(requested=>{preflighted=>1,refused=>1,cancelled=>1},preflighted=>{refused=>1,cancelled=>1});
    ref($next) eq 'HASH' && $edges{$old->{phase}}{$next->{phase}//''} or fail('invalid journal transition');
    return _save($store,$old,$next);
}
sub reserve_intent {
    my ($store,$r)=@_;locked($store,1);
    my $old=read_current($store) or fail('no current change');
    if($old->{phase} eq 'reserving'){
        my $match=MercuryRoster::lookup_change_attempt($r,$store->{kinds},$old->{current_attempt});
        if($match->{state} eq 'unpublished' && same($match->{receipt},$old->{attempts}[0]{reservation})) {
            fail('reservation already exists; use confirm_reservation');
        }
        $match->{state} eq 'unknown' or fail('reservation replay receipt conflict');
        my $want=MercuryRoster::reserve_change_attempt($r,$store->{kinds},{change_id=>$old->{change_id},launch_id=>$old->{launch_id},seat=>$old->{seat},
            %{$old->{target}},attempt_kind=>'initial',expect_revision=>$old->{authority}{roster_revision}});
        same($want->{receipt},$old->{attempts}[0]{reservation}) or fail('reservation replay conflict');
        reconfirm($store,$old);
        return $old;
    }
    $old->{phase} eq 'preflighted' or fail('reservation requires completed preflight');
    same($old->{original_tuple},$r->{seats}{$old->{seat}}) && same($old->{staying_tuple},$r->{seats}{$old->{seat} eq 'left'?'right':'left'}) or fail('reservation active tuple conflict');
    my $result=MercuryRoster::reserve_change_attempt($r,$store->{kinds},{change_id=>$old->{change_id},launch_id=>$old->{launch_id},seat=>$old->{seat},
        %{$old->{target}},attempt_kind=>'initial',expect_revision=>$old->{authority}{roster_revision}});
    my $next=copy($old);$next->{revision}++;$next->{phase}='reserving';$next->{current_attempt}=$result->{receipt}{attempt_id};
    $next->{attempts}=[{reservation=>$result->{receipt},status=>'intent'}];
    return _save($store,$old,$next);
}
sub confirm_reservation {
    my ($store,$r)=@_;locked($store,1);
    my $old=read_current($store) or fail('no current change');
    $old->{phase} =~ /\A(?:reserving|reserved)\z/ or fail('no reservation intent');
    my $match=MercuryRoster::reconcile_change_attempt($r,$store->{kinds},$old->{current_attempt});
    $match->{state} eq 'unpublished' && same($match->{receipt},$old->{attempts}[0]{reservation}) or fail('reservation receipt conflict');
    if($old->{phase} eq 'reserved'){reconfirm($store,$old);return $old}
    my $next=copy($old);$next->{revision}++;$next->{phase}='reserved';$next->{attempts}[0]{status}='reserved';
    return _save($store,$old,$next);
}
# Terminal exits before any process action. Never discard a landed reservation:
# reserving must first reconcile to reserved, whose cancellation retains the burn.
sub finish_before_stop {
    my ($store,$id,$revision,$phase,$reason,$r)=@_;locked($store,1);
    my $old=read_current($store) or fail('no current change');
    defined($id) && $id eq $old->{change_id} && integer($revision) && $revision==$old->{revision} or fail('stale journal revision');
    defined($phase) && !ref($phase) && $phase =~ /\A(?:refused|cancelled)\z/ && scalar_text($reason,4000) or fail('invalid pre-stop outcome');
    my $reservation='none';
    if($old->{phase} =~ /\A(?:reserving|reserved)\z/) {
        my $match=MercuryRoster::lookup_change_attempt($r,$store->{kinds},$old->{current_attempt});
        $r->{launch_id} eq $old->{launch_id} or fail('pre-stop outcome belongs to another launch');
        if($old->{phase} eq 'reserving') {
            if($match->{state} eq 'unpublished' && same($match->{receipt},$old->{attempts}[0]{reservation})) {
                fail('reservation already exists; use confirm_reservation before cancellation');
            }
            $match->{state} eq 'unknown' or fail('cannot finish a conflicting reservation');
            $reservation='unreserved';
        }else{
            $phase eq 'cancelled' && $match->{state} eq 'unpublished' && same($match->{receipt},$old->{attempts}[0]{reservation})
              or fail('reserved cancellation requires its exact current receipt');
            $reservation='reserved';
        }
    }else{
        $old->{phase} =~ /\A(?:requested|preflighted)\z/ or fail('change is not before stop');
    }
    my $next=copy($old);$next->{revision}++;$next->{phase}=$phase;
    $next->{outcome}={reason=>$reason,reservation_state=>$reservation};
    return _save($store,$old,$next);
}
1;
