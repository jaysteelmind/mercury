# Internal transport primitives. These do not grant input authority, initialize
# a server slot, persist an intent, or settle a durable blocker. Callers must do
# those things under the appropriate ordered locks before using these commands.
package MercuryInput;
use strict;
use warnings;
use JSON::PP ();
use Digest::SHA qw(sha256_hex);
use Encode qw(encode decode FB_CROAK LEAVE_SRC);
use Fcntl qw(F_GETFD F_SETFD FD_CLOEXEC F_GETFL F_SETFL O_NONBLOCK);
use Errno qw(EINTR EAGAIN EWOULDBLOCK);
use POSIX qw(setsid WNOHANG);
use IO::Select;
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC sleep alarm);
my $JSON=JSON::PP->new->utf8->canonical;
my $MAX_EPOCH=2147483647;
sub fail {die "input-transport: $_[0]\n"}
sub exact {
    my ($value,$keys)=@_;
    return ref($value) eq 'HASH' && join(' ',sort keys %$value) eq join(' ',sort split / /,$keys);
}
sub string {
    return defined($_[0]) && !ref($_[0]) && substr($JSON->encode([$_[0]]),0,2) eq '["';
}
sub integer {
    # Never regex/stringify a decoded numeric scalar: JSON::PP's flag-based
    # backend must retain the same type after repeated validation/compilation.
    return defined($_[0]) && !ref($_[0]) && $JSON->encode([$_[0]])=~/\A\[(?:0|[1-9][0-9]*)\]\z/
        && $_[0]>=($_[1]//0) && $_[0]<=($_[2]//$MAX_EPOCH);
}
sub plain {string($_[0]) && length($_[0])>0 && length($_[0])<=($_[1]//400) && $_[0]!~/[\x00-\x1f\x7f]/}
sub process {
    exact($_[0],'pid start') && integer($_[0]{pid},1) && plain($_[0]{start}) or fail('invalid-process');
}
sub validate_scope {
    my ($s)=@_;
    exact($s,'project_id launch_id seat socket server session created window pane process') or fail('invalid-scope');
    plain($s->{project_id},40) && $s->{project_id}=~/\A[a-z0-9][a-z0-9-]*\z/
        && plain($s->{launch_id},128) && $s->{launch_id}=~/\Al-[A-Za-z0-9._-]+\z/
        && ($s->{seat}//'')=~/\A(?:left|right)\z/ or fail('invalid-scope-binding');
    my $p=$s->{socket};
    exact($p,'path device inode') && plain($p->{path},4096) && $p->{path}=~m{\A/}
        && $p->{path}!~m{//|/(?:\.|\.\.)(?:/|$)|/$}
        && integer($p->{device},0,1e16) && integer($p->{inode},1,1e16) or fail('invalid-socket');
    process($s->{server});process($s->{process});
    $s->{server}{pid}!=$s->{process}{pid} or fail('duplicate-process');
    for my $entry (['session','\$'],['window','@'],['pane','%']) {
        my ($key,$prefix)=@$entry;
        string($s->{$key}) && $s->{$key}=~/\A$prefix(?:0|[1-9][0-9]{0,9})\z/ or fail('invalid-target');
    }
    integer($s->{created},1,1e16) or fail('invalid-session-created');
    return $s;
}
sub option_name {validate_scope($_[0]);return '@mercury-input-'.substr(sha256_hex($JSON->encode($_[0])),0,32)}
sub nonce {string($_[0]) && $_[0]=~/\A[a-f0-9]{32}\z/}
sub validate_intent {
    my ($i)=@_;
    exact($i,'epoch nonce action values') && integer($i->{epoch}) && nonce($i->{nonce})
        && string($i->{action}) && ref($i->{values}) eq 'ARRAY' or fail('invalid-intent');
    $i->{epoch}<$MAX_EPOCH or fail('input-epoch-exhausted');
    my $v=$i->{values};
    if($i->{action} eq 'text') {
        @$v==1 && string($v->[0]) && length($v->[0]) or fail('invalid-literal-text');
        # Parser encoding does not protect PTY/TUI control interpretation.
        # Inspect decoded characters so ordinary UTF-8 continuation bytes are
        # not mistaken for C1 controls. Keep the caller's scalar unchanged.
        my $characters=$v->[0];my $bytes;
        eval {
            if(utf8::is_utf8($characters)) {$bytes=encode('UTF-8',$characters,FB_CROAK|LEAVE_SRC)}
            else {$bytes=$characters;$characters=decode('UTF-8',$bytes,FB_CROAK|LEAVE_SRC)}
            1;
        } or fail('invalid-literal-encoding');
        $characters!~/[\x00-\x1f\x7f-\x9f]/ or fail('invalid-literal-text');
        length($bytes)<=65536 or fail('literal-text-too-large');
    }elsif($i->{action} eq 'keys') {
        for(@$v){string($_) or fail('invalid-keys')}
        (@$v==1 && $v->[0]=~/\A(?:C-m|C-u)\z/) || (@$v==2 && $v->[0] eq 'C-e' && $v->[1] eq 'C-u') or fail('invalid-keys');
    }elsif($i->{action} eq 'escape') {@$v==0 or fail('invalid-escape')}
    else {fail('unsupported-action')}
    return $i;
}
sub parse_state {
    my ($raw)=@_;
    string($raw) && $raw=~/\A(0|[1-9][0-9]{0,9}):(idle|prepared|admitted|completed|revoked-none|revoked-admitted|revoked-completed):(-|[a-f0-9]{32})\z/ or fail('invalid-slot-state');
    my ($epoch,$phase,$n)=(0+$1,$2,$3);
    $epoch<=$MAX_EPOCH && (($phase eq 'idle') == ($n eq '-')) or fail('invalid-slot-state');
    return {epoch=>$epoch,phase=>$phase,nonce=>$n};
}
sub outcome {
    my ($i,$raw)=@_;validate_intent($i);
    my $s=eval {parse_state($raw)};
    return {status=>'unknown',reason=>'input-slot-unrecognized'} unless $s;
    if($s->{epoch}==$i->{epoch}+1 && $s->{nonce} eq $i->{nonce}) {
        return {status=>'no-effect',reason=>'acknowledged-revocation'} if $s->{phase} eq 'revoked-none';
        return {status=>'completed',reason=>'tmux-completed-and-fenced'} if $s->{phase} eq 'revoked-completed';
    }
    return {status=>'unknown',reason=>'input-outcome-unknown'};
}
# Fixed three-digit octal escapes preserve bytes without exposing raw payload
# syntax to tmux's parser. Commands/brace grammar are fixed, never caller text.
sub quote {
    my $s=$_[0];$s=encode('UTF-8',$s,FB_CROAK|LEAVE_SRC) if utf8::is_utf8($s);
    return '"'.join('',map {sprintf('\\%03o',$_)} unpack('C*',$s)).'"';
}
sub command_text {my ($command,@args)=@{$_[0]};return join(' ',$command,map {quote($_)} @args)}
sub sequence {join(' ; ',map {command_text($_)} @_)}
sub pane_target {$_[0]{session}.':'.$_[0]{window}.'.'.$_[0]{pane}}
sub request {return {argv=>$_[0],stdin_bytes=>$_[1]}}
sub equal {'#{==:#{'.$_[0].'},'.$_[1].'}'}
sub conjunction {
    my @terms=@_;my $out=pop @terms;
    $out='#{&&:'.(pop @terms).','.$out.'}' while @terms;return $out;
}
sub runtime_guard {
    my ($s)=@_;
    return conjunction(map {equal($_->[0],$_->[1])}
        ['pane_id',$s->{pane}],['window_id',$s->{window}],['session_id',$s->{session}],
        ['pid',sprintf('%d',0+$s->{server}{pid})],['pane_pid',sprintf('%d',0+$s->{process}{pid})],
        ['session_created',sprintf('%.0f',0+$s->{created})]);
}
sub eligible {
    my ($s)=@_;
    my $group='#{||:'.conjunction(equal('session_grouped','0'),equal('session_group_size','')).','.
        conjunction(equal('session_grouped','1'),equal('session_group_size','1')).'}';
    return conjunction(runtime_guard($s),equal('pane_dead','0'),equal('window_linked','0'),$group,
        equal('pane_in_mode','0'),equal('pane_mode',''));
}
sub set_state {my ($s,$value)=@_;return ['set-option','-t',$s->{session},option_name($s),$value]}
sub conditional {
    my ($s,$value,@commands)=@_;
    return ['if-shell','-F','-t',pane_target($s),conjunction(runtime_guard($s),equal(option_name($s),$value)),sequence(@commands),''];
}
sub prepare {
    my ($s,$i)=@_;validate_scope($s);validate_intent($i);my $e=0+$i->{epoch};
    return request(['if-shell','-F','-t',pane_target($s),conjunction(eligible($s),equal(option_name($s),"$e:idle:-")),sequence(set_state($s,"$e:prepared:$i->{nonce}")),''],undef);
}
sub consume {
    my ($s,$i,$buffer_nonce)=@_;validate_scope($s);validate_intent($i);nonce($buffer_nonce) or fail('invalid-buffer-nonce');
    my ($e,$n)=(0+$i->{epoch},$i->{nonce});my $next=$e+1;my $target=pane_target($s);my $action;
    if($i->{action} eq 'text') {
        $action=['send-keys','-l','-t',$target,'--',$i->{values}[0]];
    }else {$action=['send-keys','-t',$target,($i->{action} eq 'escape' ? 'Escape' : @{$i->{values}})]}
    my @yes=(set_state($s,"$e:admitted:$n"),$action,
        conditional($s,"$e:admitted:$n",set_state($s,"$e:completed:$n")),
        conditional($s,"$next:revoked-admitted:$n",set_state($s,"$next:revoked-completed:$n")),
        ['display-message','-p','-t',$target,'ADMITTED']);
    my $no=['display-message','-p','-t',$target,'REFUSED'];
    my $guard=conjunction(eligible($s),equal(option_name($s),"$e:prepared:$n"));
    if($i->{action} eq 'text') {
        my $script=command_text(['if-shell','-F','-t',$target,$guard])." {\n".
            join('',map {command_text($_)."\n"} @yes)."} {\n".command_text($no)."\n}\n";
        length($script)<=384*1024 or fail('compiled-script-too-large');
        return request(['source-file','-t',$target,'-'],$script);
    }
    return request(['if-shell','-F','-t',$target,$guard,sequence(@yes),sequence($no)],undef);
}
sub revoke {
    my ($s,$i)=@_;validate_scope($s);validate_intent($i);my ($e,$n)=(0+$i->{epoch},$i->{nonce});my $next=$e+1;my @cmd;
    for my $pair (['idle','none'],['prepared','none'],['admitted','admitted'],['completed','completed']) {
        push @cmd,';' if @cmd;
        my $old=$pair->[0] eq 'idle' ? "$e:idle:-" : "$e:$pair->[0]:$n";
        push @cmd,@{conditional($s,$old,set_state($s,"$next:revoked-$pair->[1]:$n"))};
    }
    return request([@cmd,';','show-options','-qv','-t',$s->{session},option_name($s)],undef);
}
sub retire {
    my ($s,$i)=@_;validate_scope($s);validate_intent($i);my $next=$i->{epoch}+1;my @cmd;
    for my $phase ('none','completed') {
        push @cmd,';' if @cmd;
        push @cmd,@{conditional($s,"$next:revoked-$phase:$i->{nonce}",set_state($s,"$next:idle:-"))};
    }
    return request(\@cmd,undef);
}
sub qualification {
    my ($e)=@_;
    # Global session and global window defaults are different namespaces.
    exact($e,'version hooks shadows') && ref($e->{hooks}) eq 'ARRAY' && @{$e->{hooks}}==5
        && ref($e->{shadows}) eq 'ARRAY' && @{$e->{shadows}}==4 or fail('invalid-qualification');
    string($e->{version}) && $e->{version} eq '3.5a' or fail('unqualified-tmux-version');
    my %relevant=map {$_=>1} qw(after-set-option after-set-buffer after-paste-buffer after-send-keys after-display-message after-show-options after-delete-buffer after-show-hooks after-queue command-error pane-mode-changed pane-died pane-exited);
    my %known=map {$_=>1} qw(after-bind-key after-capture-pane after-copy-mode after-display-message after-display-panes after-kill-pane after-list-buffers after-list-clients after-list-keys after-list-panes after-list-sessions after-list-windows after-load-buffer after-lock-server after-new-session after-new-window after-paste-buffer after-pipe-pane after-queue after-refresh-client after-rename-session after-rename-window after-resize-pane after-resize-window after-save-buffer after-select-layout after-select-pane after-select-window after-send-keys after-set-buffer after-set-environment after-set-hook after-set-option after-show-environment after-show-messages after-show-options after-split-window after-unbind-key alert-activity alert-bell alert-silence client-active client-attached client-detached client-focus-in client-focus-out client-resized client-session-changed command-error session-closed session-created session-renamed session-window-changed window-linked window-unlinked);
    $known{$_}=1 for qw(pane-died pane-exited pane-focus-in pane-focus-out pane-mode-changed pane-set-clipboard pane-title-changed window-layout-changed window-pane-changed window-renamed window-resized);
    for my $raw (@{$e->{hooks}}) {
        string($raw) && length($raw)<=65536 or fail('invalid-hook-observation');
        for my $line (split /\n/,$raw) {
            $line=~/\A([a-z][a-z0-9-]*)(?:\[[0-9]+\])?(?: (.+))?\z/ or fail('invalid-hook-observation');
            $known{$1} or fail('unknown-hook-observation');
            !$relevant{$1} || !defined($2) or fail('input-hook-unqualified');
        }
    }
    # Exact global-session/global-window/window/pane local reads must all be
    # empty. Session owns the slot; inherited/shadowing values are not receipts.
    for(@{$e->{shadows}}) {string($_) or fail('invalid-shadow-observation');$_ eq '' or fail('input-slot-shadowed')}
    return 1;
}
# Owned, single-threaded helper only: no competing child reaper and no client
# that backgrounds work. Callers reconcile issued failures before further input.
sub run_client {
    my ($a)=@_;
    (exact($a,'argv locks deadline') || exact($a,'argv locks deadline stdin_bytes') ||
      exact($a,'argv locks deadline output_limit') && integer($a->{output_limit},65536,2097152) &&
        ($a->{output_limit}==65536 || $a->{output_limit}==2097152)) && ref($a->{argv}) eq 'ARRAY' && @{$a->{argv}}
        && ref($a->{locks}) eq 'ARRAY' && defined($a->{deadline}) && !ref($a->{deadline})
        && $a->{deadline}=~/\A[0-9]+(?:\.[0-9]+)?\z/ or fail('invalid-client-request');
    for(@{$a->{argv}}){defined($_) && !ref($_) && $_!~/\x00/ or fail('invalid-client-argv')}
    for(@{$a->{locks}}){defined(fileno($_)) or fail('invalid-client-lock')}
    # Compilers produce ASCII scripts. Keep a byte scalar for syswrite; never
    # silently encode a caller's wide characters or stringify numeric input.
    my $stdin=$a->{stdin_bytes};
    if(defined($stdin)) {
        my $size_copy=$stdin; # length must not stringify the scalar whose JSON type is checked.
        !ref($stdin) && length($size_copy)<=384*1024 && string($stdin) && $stdin!~/[^\x00-\x7f]/
            or fail('invalid-client-stdin');
        utf8::downgrade($stdin,1) or fail('invalid-client-stdin');
    }
    $a={%$a,stdin_bytes=>$stdin,output_limit=>$a->{output_limit}//65536};
    my $now=clock_gettime(CLOCK_MONOTONIC);my $prior=alarm(0);
    my $prior_end=$prior>0?$now+$prior:undef;
    my $end=$a->{deadline}<$now+1 ? $a->{deadline} : $now+1;
    $end=$prior_end if defined($prior_end) && $prior_end<$end;
    my $s={end=>$end,cancelled=>'',alarm_pending=>0};my ($out,$error);
    {
        # An enclosing storage/observation handler may throw. Defer it across
        # client supervision AND cleanup, including the pre-setsid fork window.
        local $SIG{TERM}=sub {$s->{cancelled}='TERM'};
        local $SIG{INT}=sub {$s->{cancelled}='INT'};
        local $SIG{ALRM}=sub {$s->{alarm_pending}=1;$s->{cancelled}='ALRM'};
        local $SIG{PIPE}='IGNORE';
        eval {
            if(defined($prior_end)) {
                my $left=$prior_end-clock_gettime(CLOCK_MONOTONIC);
                if($left>0) {alarm($left)}
                else {$s->{alarm_pending}=1;$s->{cancelled}='ALRM'}
            }
            $out=run_client_body($a,$s);1;
        } or $error=$@;
        alarm(0);
        if(defined($s->{pid}) && !defined($s->{rc})) {
            # The direct child is still unreaped, so neither its PID nor the
            # process-group identifier it owns can have been reused.
            kill 'TERM',-$s->{pid};kill 'TERM',$s->{pid};sleep .01;
            kill 'KILL',-$s->{pid};kill 'KILL',$s->{pid};
            while(1) {
                my $done=waitpid($s->{pid},0);
                if($done==$s->{pid}) {$s->{rc}=$?;last}
                next if $done<0 && $! == EINTR;
                $error//="input-transport: client-reap-failed\n";last;
            }
        }
        for my $key(qw(write read input_read input_write)) {
            my $h=delete($s->{$key});next unless defined($h) && defined(fileno($h));
            close($h) or $error//="input-transport: client-pipe-close-failed\n";
        }
    }
    my $left=defined($prior_end)?$prior_end-clock_gettime(CLOCK_MONOTONIC):undef;
    my $deliver=$s->{alarm_pending} || defined($left) && $left<=0;
    if(defined($out) && defined($s->{pid}) && ($s->{cancelled} || $deliver)) {
        $out->{status}='uncertain';$out->{reason}='input-interrupted';
    }
    # Keep the original absolute expiry. Delivery happens only after the client
    # has been reaped and our descriptors closed; a throwing/default handler is
    # then free to unwind the enclosing boundary or terminate this helper.
    alarm($left) if defined($left) && $left>0;
    if($deliver) {
        if(ref($SIG{ALRM}) eq 'CODE') {$SIG{ALRM}->('ALRM')}
        elsif(($SIG{ALRM}//'DEFAULT') ne 'IGNORE') {kill('ALRM',$$) or fail('outer-alarm-delivery-failed')}
    }
    die $error if defined($error);return $out;
}
sub run_client_body {
    my ($a,$s)=@_;my $end=$s->{end};
    return {status=>'not-issued',reason=>'input-deadline',output=>''}
        if $s->{cancelled} || clock_gettime(CLOCK_MONOTONIC)>=$end;
    pipe(my $read,my $write) or return {status=>'not-issued',reason=>'input-pipe-failed',output=>''};
    $s->{read}=$read;$s->{write}=$write;
    if(defined($a->{stdin_bytes})) {
        pipe(my $in,my $out) or return {status=>'not-issued',reason=>'input-pipe-failed',output=>''};
        $s->{input_read}=$in;$s->{input_write}=$out;
        my $flags=fcntl($out,F_GETFL,0);defined($flags) && fcntl($out,F_SETFL,$flags|O_NONBLOCK)
            or fail('input-pipe-nonblocking-failed');
    }
    my $pid=fork();
    if(!defined($pid)){return {status=>'not-issued',reason=>'input-fork-failed',output=>''}}
    $s->{pid}=$pid if $pid;
    if(!$pid) {
        # Do not inherit the parent's flag-only TERM handler across child setup:
        # it could interrupt a wait and let the child reach exec during cleanup.
        $SIG{TERM}=$SIG{INT}=$SIG{ALRM}=$SIG{PIPE}='DEFAULT';
        !$s->{cancelled} or POSIX::_exit(124);
        my $remaining=$end-clock_gettime(CLOCK_MONOTONIC);$remaining>0 or POSIX::_exit(124);
        alarm($remaining);
        setsid()>=0 or POSIX::_exit(127);
        close $read;
        if(defined($s->{input_read})) {
            close($s->{input_write});open STDIN,'<&',$s->{input_read} or POSIX::_exit(127);close($s->{input_read});
        }else {open STDIN,'<','/dev/null' or POSIX::_exit(127)}
        open STDOUT,'>&',$write or POSIX::_exit(127);open STDERR,'>&',$write or POSIX::_exit(127);close $write;
        for my $lock (@{$a->{locks}}) {
            my $flags=fcntl($lock,F_GETFD,0);defined($flags) or POSIX::_exit(127);
            fcntl($lock,F_SETFD,$flags & ~FD_CLOEXEC) or POSIX::_exit(127);
        }
        exec {$a->{argv}[0]} @{$a->{argv}} or POSIX::_exit(127);
    }
    close $write;
    close(delete($s->{input_read})) if defined($s->{input_read});
    my $select=IO::Select->new($read);my ($raw,$eof,$why)=('',0,'input-deadline');
    my $offset=0;my $length=length($a->{stdin_bytes}//'');my $uploaded=!defined($s->{input_write});
    while(!$s->{cancelled} && clock_gettime(CLOCK_MONOTONIC)<$end) {
        if(!$uploaded) {
            if($offset<$length) {
                # Nonblocking bounded writes alternate with output draining.
                my $n=syswrite($s->{input_write},$a->{stdin_bytes},$length-$offset>8192?8192:$length-$offset,$offset);
                if(defined($n) && $n>0) {$offset+=$n}
                elsif(!defined($n) && ($! == EINTR || $! == EAGAIN || $! == EWOULDBLOCK)) {}
                else {$why='input-stdin-failed';last}
            }
            if($offset==$length) {
                my $h=delete($s->{input_write});close($h) or fail('input-stdin-close-failed');$uploaded=1;
            }
        }
        if(!$eof && $select->can_read(.005)) {
            my $n=sysread($read,my $bytes,8192);
            if(!defined($n)) {
                next if $! == EINTR || $! == EAGAIN || $! == EWOULDBLOCK;
                $why='input-pipe-failed';last;
            }
            if(!$n){$eof=1}
            elsif(length($raw)+$n>$a->{output_limit}){$why='input-output-limit';last}
            else {$raw.=$bytes}
        }
        if(!defined($s->{rc})) {
            my $done=waitpid($pid,WNOHANG);
            if($done==$pid) {$s->{rc}=$?}
            elsif($done<0 && $! != EINTR) {fail('client-reap-failed')}
        }
        last if defined($s->{rc}) && $eof;
        sleep .002 if $eof;
    }
    if($s->{cancelled} || !defined($s->{rc}) || !$eof || !$uploaded) {
        $why='input-stdin-incomplete' if defined($s->{rc}) && !$uploaded;
        return {status=>'uncertain',reason=>($s->{cancelled}?'input-interrupted':$why),output=>$raw};
    }
    return {status=>($s->{rc}==0?'ok':'uncertain'),reason=>($s->{rc}==0?'client-completed':'input-client-failed'),output=>$raw};
}
1;
