# Linux server-image observations and finite clients for an owned helper. A pin
# is not launcher ownership, socket/target qualification or input authority.
# Live callers remain disconnected; the issued-operation boundary must provide
# those checks before using this primitive for any external query or action.
package MercuryInputServerImage;
use strict;
use warnings;
use JSON::PP ();
use Fcntl qw(:DEFAULT :mode O_NONBLOCK);
use Scalar::Util qw(refaddr);
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC alarm);
use Cwd qw(abs_path);
use File::Basename qw(dirname);
require(dirname(abs_path(__FILE__)).'/input-process.pl');
my %OPEN;
sub fail {die "input-server-image: $_[0]\n"}
sub now {clock_gettime(CLOCK_MONOTONIC)}
sub budget {now()<$_[0]{deadline} or fail('server-image-deadline')}
sub same {MercuryInputState::same(@_)}
sub copy {MercuryInputState::copy($_[0])}
sub image_identity {
    my ($fh)=@_;my @st=stat($fh);@st && S_ISREG($st[2]) && ($st[4]==0 || $st[4]==$<)
        && ($st[2]&0111) && !($st[2]&0022) or fail('unsafe-server-image');
    # Unlink/rename during a package upgrade changes links/ctime. The running
    # executable descriptor still pins the same inode and image bytes.
    return {device=>0+$st[0],inode=>0+$st[1],mode=>0+$st[2],uid=>0+$st[4],size=>0+$st[7],mtime=>0+$st[9]};
}
sub validate_pin {
    my ($p)=@_;
    MercuryInputState::exact($p,'schema server clock_id image version')
        && MercuryInputState::integer($p->{schema},1,1)
        && MercuryInputState::plain($p->{clock_id},200)
        && MercuryInput::string($p->{version}) && $p->{version} eq '3.5a'
        && MercuryInputState::exact($p->{image},'device inode mode uid size mtime') or fail('invalid-server-image-pin');
    MercuryInputState::process($p->{server});
    for my $key(qw(device inode mode uid size mtime)) {
        MercuryInputState::integer($p->{image}{$key},$key eq 'inode'||$key eq 'size'?1:0,1e16)
            or fail('invalid-server-image-identity');
    }
    S_ISREG($p->{image}{mode}) && ($p->{image}{mode}&0111) && !($p->{image}{mode}&0022)
        or fail('unsafe-server-image-pin');
}
sub server {
    my ($s)=@_;budget($s);
    my $r=MercuryInputProcess::sample($s->{server}{pid},$s->{deadline});
    $r->{status} eq 'observed' && $r->{state} eq 'present' && same($r->{process},$s->{server})
        && $r->{native_state}!~/[ZXx]/ or fail('server-process-unavailable');
    !defined($s->{clock_id}) || $s->{clock_id} eq $r->{clock}{id} or fail('server-clock-changed');
    $s->{clock_id}=$r->{clock}{id};budget($s);return $r;
}
sub check_image {
    my ($s)=@_;server($s);
    same(image_identity($s->{image}),$s->{identity})
        && same(image_identity($s->{proc_path}),$s->{identity}) or fail('server-image-changed');
    budget($s);
}
sub open_image {
    my ($s,$expected)=@_;$^O eq 'linux' or fail('server-image-platform-unqualified');
    MercuryInputState::process($s->{server});server($s);
    # This one kernel-owned magic link is intentional. No caller-selected proc
    # root or executable pathname is opened. Recheck PID/start after opening it.
    $s->{proc_path}='/proc/'.sprintf('%d',0+$s->{server}{pid}).'/exe';
    sysopen(my $fh,$s->{proc_path},O_RDONLY|O_NONBLOCK) or fail('server-image-inaccessible');
    $s->{image}=$fh;
    # SERVER_IMAGE_OPEN
    $s->{identity}=image_identity($fh);
    !defined($expected) || same($s->{identity},$expected) or fail('server-image-identity-mismatch');
    check_image($s);
}
sub invoke {
    my ($s,$arguments,$locks,$stdin)=@_;check_image($s);
    # run_client keeps this exact descriptor through exec. /proc/self refers to
    # the short client, so server exit/PID reuse cannot redirect executable lookup.
    my $path='/proc/self/fd/'.fileno($s->{image});
    my $r=MercuryInput::run_client({argv=>[$path,'-N',@$arguments],stdin_bytes=>$stdin,locks=>[@$locks,$s->{image}],deadline=>$s->{deadline}});
    check_image($s);return $r;
}
sub version {
    my ($s)=@_;my $r=invoke($s,['-V'],[]);
    $r->{status} eq 'ok' && $r->{output} eq "tmux 3.5a\n" or fail('unqualified-server-image-version');
    return '3.5a';
}
sub boundary {
    my ($requested,$body)=@_;my $start=now();my $old_alarm=alarm(0);my $old_end=$old_alarm>0?$start+$old_alarm:undef;
    my $s={owner=>$$,in_body=>0};my ($out,$error);my $expired=0;
    {
        local $SIG{ALRM}=sub {$expired=1;fail('server-image-deadline') if $s->{in_body}};
        eval {
            local $s->{in_body}=1;
            MercuryInputState::number($requested) && ref($body) eq 'CODE' or fail('invalid-server-image-boundary');
            $s->{deadline}=$requested<$start+1?$requested:$start+1;
            $s->{deadline}=$old_end if defined($old_end) && $old_end<$s->{deadline};budget($s);
            alarm($s->{deadline}-now());$out=$body->($s);budget($s);alarm(0);1;
        } or $error=$@;
        alarm(0);
        delete $OPEN{refaddr($s->{token})} if $s->{token};
        if($s->{image} && defined(fileno($s->{image}))) {
            close($s->{image}) or $error//="input-server-image: image-close-failed\n";
        }
    }
    $error='input-server-image: server-image-deadline'.(defined($error)?'; caught: '.$error:'') if $expired;
    if(defined($old_end)) {
        my $remaining=$old_end-now();
        if($remaining>0) {alarm($remaining)}
        elsif(ref($SIG{ALRM}) eq 'CODE') {$SIG{ALRM}->('ALRM')}
        elsif(($SIG{ALRM}//'DEFAULT') ne 'IGNORE') {kill('ALRM',$$) or fail('outer-alarm-delivery-failed')}
    }
    if(defined($error)) {
        $error=~s/[\x00-\x1f\x7f]/ /g;
        $out={status=>'unavailable',reason=>'input-server-image-unavailable',detail=>substr($error,0,240)};
    }
    # The callback can run external commands, so do not label its work read-only.
    # Neither a captured image nor a client result supplies durable authority.
    return {%$out,authority=>'none',durable=>JSON::PP::false};
}
sub capture {
    my ($expected,$end)=@_;
    return boundary($end,sub {
        my ($s)=@_;$s->{server}=copy($expected);open_image($s,undef);my $v=version($s);
        return {status=>'observed',observation_only=>JSON::PP::true,
            pin=>{schema=>1,server=>copy($s->{server}),clock_id=>$s->{clock_id},image=>copy($s->{identity}),version=>$v}};
    });
}
sub with_pin {
    my ($pin,$end,$code)=@_;
    return boundary($end,sub {
        my ($s)=@_;validate_pin($pin);ref($code) eq 'CODE' or fail('invalid-image-callback');
        $s->{server}=copy($pin->{server});$s->{clock_id}=$pin->{clock_id};open_image($s,$pin->{image});version($s);
        my $token={};$s->{token}=$token;$OPEN{refaddr($token)}=$s;
        my $result=$code->($token);check_image($s);return {status=>'ok',result=>$result};
    });
}
sub client {
    my ($token,$socket,$arguments,$locks,$stdin)=@_;
    my $s=ref($token) eq 'HASH'?$OPEN{refaddr($token)}:undef;
    $s && $s->{owner}==$$ or fail('closed-or-foreign-image-context');
    MercuryInputState::plain($socket,4096) && $socket=~m{\A/} && $socket!~m{//|/(?:\.|\.\.)(?:/|$)|/$}
        && ref($arguments) eq 'ARRAY' && @$arguments && @$arguments<=256 && ref($locks) eq 'ARRAY'
        or fail('invalid-image-client-request');
    my $size=0;for(@$arguments) {
        MercuryInput::string($_) && $_!~/\x00/ or fail('invalid-image-client-argument');
        $size+=length($_);$size<=131072 or fail('oversized-image-client-request');
    }
    return invoke($s,['-S',$socket,@$arguments],$locks,$stdin);
}
1;
