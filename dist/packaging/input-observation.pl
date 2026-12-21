#!/usr/bin/env perl
# Display-only bounded observations. No locks, fsync, creation, repair or input.
# Returned status is never a durable receipt or authority for a later action.
package MercuryInputObservation;
use strict;
use warnings;
use JSON::PP ();
use Digest::SHA qw(sha256_hex);
use Fcntl qw(O_RDONLY);
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC alarm);
use Cwd qw(abs_path);
use File::Basename qw(dirname);
require(dirname(abs_path(__FILE__)).'/input-queue-bridge.pl');
require(dirname(abs_path(__FILE__)).'/project-format.pl');
my $JSON=JSON::PP->new->utf8->canonical;
my @RECORDS=('input-state.json','input-queue-left.json','input-queue-right.json');
sub fail {die "input-observation: $_[0]\n"}
sub now {clock_gettime(CLOCK_MONOTONIC)}
sub same {MercuryInputState::same(@_)}
sub at {MercuryInputFileStore::at(@_)}
sub info {MercuryInputFileStore::info(@_)}
sub named {MercuryInputFileStore::named(@_)}
sub budget {now()<$_[0]{deadline} or fail('observation-deadline')}
sub open_dir {
    my ($s,$name)=@_;budget($s);my $h=MercuryInputFileStore::directory($name);
    push @{$s->{owned}},$h;return $h;
}
sub unavailable {return {status=>'unavailable',reason=>$_[0],message=>$_[1]}}
sub read_record {
    my ($s,$name,$fingerprint_only)=@_;budget($s);
    return at($s->{live},sub {
        my $before=named($name);return undef unless $before;
        MercuryInputFileStore::regular($before,1);
        my $lock=$name;$lock=~s/\.json\z/.lock/;
        MercuryInputFileStore::regular(named($lock),1);
        my $h=MercuryInputFileStore::file($name,O_RDONLY,1);my $begin=info($h);
        same($before,$begin) && $begin->{size}<=524288 or fail('unsafe-or-oversized-record');
        my $raw='';while(1) {
            budget($s);my $n=sysread($h,my $part,8192);defined($n) or fail('record-read-failed');last unless $n;
            $raw.=$part;length($raw)<=524288 or fail('oversized-record');
        }
        my $end=info($h);close($h) or fail('record-close-failed');
        same($begin,$end) && same($end,named($name)) && length($raw)==$begin->{size} or fail('record-changed-during-read');
        my $v;
        unless($fingerprint_only) {
            $v=MercuryChange::decode($raw);
            if($name eq 'input-state.json') {MercuryInputState::validate($v)}
            else {MercuryInputQueueModel::validate($v);$name eq 'input-queue-'.$v->{seat}.'.json' or fail('queue-seat-mismatch')}
            $v->{project_id} eq $s->{binding}{id} && same($v->{collaboration},$s->{binding}{identity}) or fail('record-binding-mismatch');
        }
        budget($s);return {value=>$v,identity=>$end,sha256=>sha256_hex($raw)};
    });
}
sub check_paths {
    my ($s)=@_;my $b=$s->{binding};budget($s);
    same(MercuryChange::identity($b->{collab}),$b->{identity}) or fail('collaboration-changed');
    at($s->{root},sub {
        my $state=MercuryInputFileStore::directory('state');
        MercuryInputFileStore::identity_matches(info($state),info($s->{state})) or fail('state-directory-changed');
        at($state,sub {
            my $live=MercuryInputFileStore::directory('live');
            MercuryInputFileStore::identity_matches(info($live),info($s->{live})) or fail('live-directory-changed');
            close($live) or fail('live-close-failed');
        });
        close($state) or fail('state-close-failed');
    });
    budget($s);
}
sub seat_view {
    my ($ledger,$name,$q,$clock,$binding)=@_;my $s=$ledger->{value}{seats}{$name};my $m=$s->{queue_bootstrap};
    my $v;
    if(!$m || $m->{phase} ne 'initialized') {
        $v={phase=>'unavailable',reason=>'input-unavailable-queue-bootstrap',message=>'Automatic input is unavailable until both queues finish initialization.'};
    }elsif(!$q) {
        $v={phase=>'unavailable',reason=>'initialized-queue-missing',message=>'Automatic input for this pane is paused because queue state is missing. Preserve the collaboration files for recovery.'};
    }elsif($q->{value}{phase} eq 'pending' && $q->{value}{queue_id} eq $m->{queue_id}
        && MercuryInputState::digest($q->{value}) eq $m->{pending_sha256}) {
        $v={phase=>'unavailable',reason=>'input-unavailable-queue-bootstrap',message=>'Automatic input is unavailable until both queues finish initialization.'};
    }else {
        $q->{value}{phase} eq 'ready' && $q->{value}{queue_id} eq $m->{queue_id}
            && same($q->{value}{bootstrap},{map {$_=>$m->{$_}} qw(pending_sha256 ledger_sha256)}) or fail('queue-bootstrap-reconciliation-required');
        # describe is a pure formatter; the records intentionally have no durable flag.
        $v=MercuryInputQueueBridge::describe($ledger,$name,$q,$clock//{id=>'',now=>0});
        if(my $a=$s->{active}) {
            if(my $op=$a->{operation}) {
                $v->{phase}='blocked';$v->{reason}=$op->{stage}=~/\A(?:issued|unknown)\z/?'input-outcome-unknown':'input-operation-reconciliation-required';
                $v->{message}.='; '.$v->{reason}.'. Automatic input is paused.';
            }
        }
        my $out=$s->{active}?$s->{active}{terminal}:$s->{last_outcome};
        if($out && $out->{status} eq 'partial') {
            $v->{phase}='blocked';$v->{reason}='input-partial-draft';
            $v->{message}.='; the previous delivery ended with a partial draft. Submit it if intended, or clear it to continue automatic input.';
        }
    }
    if($s->{scope}{launch_id} ne $binding->{launch_id} || !same($ledger->{value}{app},$binding->{app})) {
        $v->{phase}='unavailable';$v->{reason}='input-runtime-launch-mismatch';
        $v->{message}='Input state belongs to another runtime. Preserve it for launcher reconciliation.';
    }elsif($s->{scope_state} eq 'retired') {
        $v->{phase}='unavailable';$v->{reason}='input-runtime-retired';$v->{message}='Automatic input is unavailable until launcher reconciliation finishes.';
    }
    return $v;
}
sub observe_body {
    my ($s,$clock)=@_;my $b=$s->{binding};
    MercuryInputState::exact($b,'collab id identity app launch_id') && MercuryInputState::id($b->{id})
        && MercuryInputState::plain($b->{launch_id},128) && $b->{launch_id}=~/\Al-[A-Za-z0-9._-]+\z/ or fail('invalid-observation-binding');
    MercuryInputState::physical($b->{identity});MercuryInputState::physical($b->{app});
    $b->{collab} eq $b->{identity}{path} && same(MercuryChange::identity($b->{collab}),$b->{identity})
        && same(MercuryChange::identity($b->{app}{path}),$b->{app}) or fail('observation-binding-changed');
    MercuryInputState::observation_clock($clock) if defined $clock;
    my $uninitialized=unavailable('input-runtime-uninitialized','Auto-input needs a full Mercury relaunch after this update.');
    $s->{root}=open_dir($s,$b->{collab});
    $s->{state}=at($s->{root},sub {named('state')?open_dir($s,'state'):undef});return $uninitialized unless $s->{state};
    $s->{live}=at($s->{state},sub {named('live')?open_dir($s,'live'):undef});return $uninitialized unless $s->{live};
    my %records=map {$_=>read_record($s,$_)} @RECORDS;
    # INPUT_OBSERVATION_FIRST_PASS
    for my $name(@RECORDS) {
        my $first=$records{$name};my $again=read_record($s,$name,1);
        # Bytes and metadata must still match the already validated first pass.
        # Re-parsing full queue payloads adds cost without strengthening that check.
        same($first?{map {$_=>$first->{$_}} qw(identity sha256)}:undef,
             $again?{map {$_=>$again->{$_}} qw(identity sha256)}:undef) or fail('records-changed-during-observation');
    }
    check_paths($s);
    my $ledger=$records{'input-state.json'};
    if(!$ledger) {
        my $retained=at($s->{live},sub {scalar grep {defined named($_)} qw(input-state.lock .input-state.stage input-queue-left.lock input-queue-right.lock .input-queue-left.stage .input-queue-right.stage)});
        return unavailable('input-state-reconciliation-required','Input ledger is missing while input history remains. Preserve the collaboration files for recovery.')
            if $retained || $records{'input-queue-left.json'} || $records{'input-queue-right.json'};
        return $uninitialized;
    }
    my %seats=map {$_=>seat_view($ledger,$_,$records{'input-queue-'.$_.'.json'},$clock,$b)} qw(left right);
    my $complete=!grep {$_->{phase} eq 'unavailable'} values %seats;
    if(!$complete) {
        for my $v(values %seats) {
            next if $v->{phase} eq 'unavailable';$v->{phase}='unavailable';$v->{reason}//='input-unavailable-queue-bootstrap';
            $v->{message}.='; new automatic input is unavailable until both runtime queues are ready.';
        }
    }
    return {status=>'observed',initialization_complete=>$complete?JSON::PP::true:JSON::PP::false,
        observed_revision=>$ledger->{value}{revision},seats=>\%seats};
}
sub observe {
    my ($binding,$requested,$clock)=@_;my $start=now();my $prior=alarm(0);my $prior_end=$prior>0?$start+$prior:undef;
    my $s={binding=>$binding,owned=>[],in_body=>0};my ($out,$error);my $expired=0;
    {
        local $SIG{ALRM}=sub {$expired=1;fail('observation-deadline') if $s->{in_body}};
        eval {
            local $s->{in_body}=1;MercuryInputState::number($requested) or fail('invalid-deadline');
            $s->{deadline}=$requested<$start+1?$requested:$start+1;
            $s->{deadline}=$prior_end if defined($prior_end) && $prior_end<$s->{deadline};
            budget($s);alarm($s->{deadline}-now());
            ref($binding) eq 'HASH' or fail('invalid-observation-binding');
            my $id=MercuryProjectFormat::assert_project({collab=>$binding->{collab},project_id=>$binding->{id}});
            budget($s);$s->{binding}={%$binding,id=>$id};
            if(MercuryInputState::exact($binding,'collab id app_path launch_id')) {
                # INPUT_OBSERVATION_PATH_BINDING
                $s->{binding}={collab=>$binding->{collab},id=>$id,launch_id=>$binding->{launch_id},
                    identity=>MercuryChange::identity($binding->{collab}),app=>MercuryChange::identity($binding->{app_path})};
            }
            $out=observe_body($s,$clock);budget($s);
            MercuryProjectFormat::assert_project({collab=>$s->{binding}{collab},project_id=>$s->{binding}{id}});
            budget($s);alarm(0);1;
        } or $error=$@;
        alarm(0);
        for my $h(reverse @{$s->{owned}}) {close($h) or $error//='input-observation: descriptor-close-failed'}
    }
    $error='input-observation: observation-deadline' if $expired;
    if(defined($prior_end)) {
        my $left=$prior_end-now();
        if($left>0) {alarm($left)}
        elsif(ref($SIG{ALRM}) eq 'CODE') {$SIG{ALRM}->('ALRM')}
        elsif(($SIG{ALRM}//'DEFAULT') ne 'IGNORE') {kill('ALRM',$$) or fail('outer-alarm-delivery-failed')}
    }
    if(defined($error)) {
        $error=~s/[\x00-\x1f\x7f]/ /g;
        my $project=$error =~ /mercury project (?:identity|format):/;
        $out={%{unavailable($project?'project-identity-or-format-unavailable':'input-observation-unavailable',
            $project?'Input status is unavailable for this project identity or format.':
            'Input status is unavailable; retry after the current state change or inspect the retained collaboration files.')},detail=>substr($error,0,240)};
    }
    return {%$out,observation_only=>JSON::PP::true,durable=>JSON::PP::false};
}
unless(caller) {
    my $out;eval {
        @ARGV==4 or fail('usage: input-observation.pl COLLAB ID APP LAUNCH');
        my ($collab,$id,$app,$launch)=@ARGV;
        $out=observe({collab=>$collab,id=>$id,app_path=>$app,launch_id=>$launch},now()+1,undef);1;
    } or do {$out={%{unavailable('input-observation-unavailable','Input status is unavailable for this runtime binding.')},observation_only=>JSON::PP::true,durable=>JSON::PP::false}};
    print $JSON->encode($out)."\n";
}
1;
