# Pure lifecycle authority decisions and bounded read-only record observations.
# This module never takes locks, writes, clears a latch, signals or sends input.
# P2/P3 callers must construct the canonical views under actual ordered locks and
# prove runtime observations. A model decision is not process or lock proof.
package MercuryLifecycle;
use strict;
use warnings;
use JSON::PP ();
use Digest::SHA qw(sha256_hex);
use MIME::Base64 qw(encode_base64url decode_base64url);
use File::Basename qw(dirname);
use Cwd qw(abs_path);
use Fcntl qw(:DEFAULT :mode O_NOFOLLOW O_NONBLOCK);
use Errno qw(ENOENT);
require(dirname(__FILE__).'/roster.pl');
require(dirname(__FILE__).'/agent-change.pl');
my $JSON=JSON::PP->new->utf8->canonical;
my $MAX=2097152;
sub fail {die "lifecycle: $_[0]\n"}
sub exact {MercuryChange::keys_exact(@_)}
sub same {MercuryChange::same(@_)}
sub digest {sha256_hex($JSON->encode($_[0]))}
sub text {defined($_[0]) && !ref($_[0]) && substr($JSON->encode([$_[0]]),0,2) eq '["' && length($_[0])>0 && length($_[0])<=($_[1]//4096) && $_[0]!~/[\x00-\x1f\x7f]/}
sub id {text($_[0],128) && $_[0]=~/\A[A-Za-z0-9][A-Za-z0-9._-]*\z/}
sub hash_ok {defined($_[0]) && !ref($_[0]) && $_[0]=~/\A[a-f0-9]{64}\z/}
sub nonce {defined($_[0]) && !ref($_[0]) && $_[0]=~/\A[a-f0-9]{32}\z/}
# Validate JSON numeric type before any comparison can coerce a string to a number.
sub number {defined($_[0]) && !ref($_[0]) && $JSON->encode([$_[0]])=~/\A\[(?:0|[1-9][0-9]*)(?:\.[0-9]+)?\]\z/ && $_[0]<1e16}
sub integer {number($_[0]) && $_[0]==int($_[0]) && $_[0]>=($_[1]//0)}
sub path_ok {text($_[0]) && $_[0]=~m{\A/} && $_[0]!~m{//|/(?:\.|\.\.)(?:/|$)} && $_[0]!~m{/$}}
sub physical {
 my($v)=@_;exact($v,'path device inode') && path_ok($v->{path}) && integer($v->{device}) && integer($v->{inode},1) or fail('invalid-physical-identity');
}
sub process {
 my($p)=@_;exact($p,'pid start') && integer($p->{pid},1) && text($p->{start},400) or fail('invalid-process-identity');
}
sub process_key {process($_[0]);return sprintf('%d|%s',0+$_[0]{pid},$_[0]{start})}
sub process_list {
 my($v)=@_;ref($v) eq 'ARRAY' && @$v<=4096 or fail('invalid-process-list');my %seen;
 for(@$v){!$seen{process_key($_)}++ or fail('duplicate-process-identity')}
 return \%seen;
}
sub lease {
 my($v,$request)=@_;exact($v,'request_id generation process') && ($v->{request_id}//'') eq $request && integer($v->{generation},1) or fail('invalid-worker-lease');process($v->{process});
}
sub escapes {
 my($v)=@_;exact($v,'left right') or fail('invalid-escape-history');
 for(qw(left right)){my $e=$v->{$_};next unless defined $e;exact($e,'process at intent_id') && number($e->{at}) && nonce($e->{intent_id}) or fail('invalid-escape-history');process($e->{process})}
}
sub runtime {
 my($r,$k)=@_;ref($r) eq 'HASH' or fail('invalid-runtime');
 if(($r->{status}//'') eq 'unavailable'){exact($r,'status reason') && text($r->{reason},400) or fail('invalid-runtime');return}
 exact($r,'status socket server session seats') && ($r->{status}//'') eq 'verified' or fail('invalid-runtime');
 physical($r->{socket});process($r->{server});my $s=$r->{session};
 exact($s,'id created name') && ($s->{id}//'')=~/\A\$[0-9]+\z/ && integer($s->{created},1) && text($s->{name},200) or fail('invalid-session');
 # String keys must use fresh numeric values, never stringify a decoded field.
 exact($r->{seats},'left right') or fail('invalid-runtime-seats');my(%panes,%participants,%kinds);my %processes=(0+$r->{server}{pid}=>1);
 for(qw(left right)){
  my $e=$r->{seats}{$_};exact($e,'tuple pane process availability') && ($e->{pane}//'')=~/\A%[0-9]+\z/ && !$panes{$e->{pane}}++ && ($e->{availability}//'')=~/\A(?:usable|stopping|unavailable)\z/ or fail('invalid-runtime-seat');
  if(defined $e->{process}){process($e->{process});!$processes{0+$e->{process}{pid}}++ or fail('duplicate-runtime-process')}
  if(defined $e->{tuple}) {ref($e->{tuple}) eq 'HASH' && integer($e->{tuple}{incarnation},1) && MercuryChange::_tuple($e->{tuple},$k) or fail('invalid-runtime-tuple');!$participants{$e->{tuple}{participant}}++ && !$kinds{$e->{tuple}{kind}}++ or fail('duplicate-runtime-tuple')}
  $e->{availability} ne 'usable' || defined($e->{tuple}) && defined($e->{process}) or fail('usable-seat-without-proof');
 }
}
sub assignment {
 my($a,$r)=@_;return unless defined $a;
 exact($a,'mode team_revision assignment_revision mode_revision lead active_agent') && ($a->{mode}//'')=~/\A(?:dual|single)\z/ or fail('invalid-assignment');
 for(qw(team_revision assignment_revision mode_revision)){integer($a->{$_}) or fail('invalid-assignment-revision')}
 $a->{assignment_revision}<=$a->{team_revision} && $a->{mode_revision}<=$a->{team_revision} or fail('invalid-assignment-order');
 ($r->{status}//'') eq 'verified' or fail('assignment-without-runtime');
 my %active=map {defined($_->{tuple})?($_->{tuple}{participant}=>1):()} values %{$r->{seats}};
 $active{$a->{lead}//''} or fail('invalid-assignment-lead');
 ($a->{mode} eq 'dual' && ($a->{active_agent}//'') eq 'unassigned') || ($a->{mode} eq 'single' && $a->{mode_revision}>0 && $active{$a->{active_agent}//''}) or fail('invalid-assignment-active');
}
sub attempt_ok { !defined($_[0]) || !ref($_[0]) && $_[0]=~/\A\Q$_[1]\E\/(?:left|right)\/[1-9][0-9]*\z/ }
sub validate_origin {
 my($o,$k)=@_;
 exact($o,'schema record project_id request_id purpose collaboration app launch_id budget runtime assignment prior_escape preemption owned_processes') && integer($o->{schema},1) && $o->{schema}==1 && ($o->{record}//'') eq 'lifecycle-origin' or fail('invalid-origin-fields');
 ($o->{project_id}//'')=~/\A[a-z0-9][a-z0-9-]{0,39}\z/ && id($o->{request_id}) && ($o->{purpose}//'')=~/\A(?:shutdown|documents)\z/ && MercuryRoster::launch_ok($o->{launch_id}) or fail('invalid-origin-binding');
 my $prefix=$o->{purpose} eq 'shutdown'?'exit-':'docs-';index($o->{request_id},$prefix)==0 or fail('invalid-request-purpose');
 physical($o->{collaboration});physical($o->{app});my $b=$o->{budget};
 exact($b,'clock_id started save_until deadline') && text($b->{clock_id},200) or fail('invalid-budget');
 for(qw(started save_until deadline)){number($b->{$_}) or fail('invalid-budget-number')}
 $b->{started}<$b->{save_until} && $b->{save_until}<=$b->{deadline} or fail('invalid-budget-order');
 runtime($o->{runtime},$k);assignment($o->{assignment},$o->{runtime});escapes($o->{prior_escape});process_list($o->{owned_processes});
 if(my $p=$o->{preemption}){
  exact($p,'change_id revision phase attempt clock_id deadline snapshot_sha256 evidence_sha256') && id($p->{change_id}) && integer($p->{revision},1) && id($p->{phase}) && attempt_ok($p->{attempt},$p->{change_id}) && text($p->{clock_id},200) && number($p->{deadline}) && hash_ok($p->{snapshot_sha256}) && hash_ok($p->{evidence_sha256}) or fail('invalid-preemption');
 }elsif(defined $o->{preemption}){fail('invalid-preemption')}
 return $o;
}
sub inbox_path {
 my($o,$seat)=@_;my $t=$o->{runtime}{seats}{$seat}{tuple} or fail('save-assignee-unavailable');
 return 'state/inbox/'.$t->{participant}.'/lifecycle-'.$o->{request_id}.'.md';
}
sub validate_view {
 my($s,$o)=@_;
 exact($s,'schema record request_id origin_digest revision phase saving_disabled began acknowledged worker delivery input last_escape') && integer($s->{schema},1) && $s->{schema}==1 && ($s->{record}//'') eq 'lifecycle-view' or fail('invalid-current-view');
 ($s->{request_id}//'') eq $o->{request_id} && ($s->{origin_digest}//'') eq digest($o) && integer($s->{revision},1) or fail('current-origin-mismatch');
 ($s->{phase}//'')=~/\A(?:preempting|starting|saving|finishing|closing|complete|incomplete|cancelled|failed)\z/ && (!defined($s->{saving_disabled}) || text($s->{saving_disabled},400)) && JSON::PP::is_bool($s->{began}) && JSON::PP::is_bool($s->{acknowledged}) or fail('invalid-current-state');
 lease($s->{worker},$o->{request_id}) if defined $s->{worker};escapes($s->{last_escape});
 if(defined(my $d=$s->{delivery})){
  exact($d,'id seat path sha256 bytes') && nonce($d->{id}) && ($d->{seat}//'')=~/\A(?:left|right)\z/ && hash_ok($d->{sha256}) && integer($d->{bytes},1) && $d->{bytes}<=65536 or fail('invalid-save-delivery');
  $d->{path} eq inbox_path($o,$d->{seat}) or fail('invalid-save-payload-path');
 }
 if(defined(my $i=$s->{input})){
  exact($i,'id seat operation stage') && nonce($i->{id}) && ($i->{seat}//'')=~/\A(?:left|right)\z/ && ($i->{operation}//'')=~/\A(?:save-text|submit|interrupt|finish-interrupt|copy-cancel)\z/ && ($i->{stage}//'')=~/\A(?:prepared|issued|completed|uncertain)\z/ or fail('invalid-input-intent');
 }
 return $s;
}
sub common {
 my($o,$s,$x,$k)=@_;validate_origin($o,$k);validate_view($s,$o);
 exact($x,'collaboration app launch_id clock_id now runtime assignment exit_gate change') && number($x->{now}) or fail('invalid-observation');
 physical($x->{collaboration});physical($x->{app});runtime($x->{runtime},$k);assignment($x->{assignment},$x->{runtime});
 same($x->{collaboration},$o->{collaboration}) && same($x->{app},$o->{app}) && ($x->{launch_id}//'') eq $o->{launch_id} or fail('runtime-binding-changed');
 ($x->{clock_id}//'') eq $o->{budget}{clock_id} && $x->{now}>=$o->{budget}{started} or fail('clock-identity-changed');
 ($x->{exit_gate}//'') eq 'absent' or fail('exit-preemption-blocks');
 same($x->{assignment},$o->{assignment}) or fail('assignment-changed');
 my($p,$c)=($o->{preemption},$x->{change});
 if(defined $p){
  exact($c,'change_id attempt request_id evidence_sha256 stage') && ($c->{change_id}//'') eq $p->{change_id} && same($c->{attempt},$p->{attempt}) && ($c->{request_id}//'') eq $o->{request_id} && ($c->{evidence_sha256}//'') eq $p->{evidence_sha256} && ($c->{stage}//'') eq 'preempted' or fail('preemption-mismatch');
 }else{!defined($c) or fail('unexpected-preemption')}
}
sub assignee {
 my($o)=@_;my $a=$o->{assignment} or fail('save-assignee-unavailable');
 return $a->{mode} eq 'single'?$a->{active_agent}:$a->{lead};
}
sub recipient {
 my($o,$x,$seat)=@_;my($r,$now)=($o->{runtime},$x->{runtime});
 $r->{status} eq 'verified' && $now->{status} eq 'verified' or fail('runtime-unavailable');
 for(qw(socket server session)){same($r->{$_},$now->{$_}) or fail('runtime-identity-changed')}
 my($a,$b)=($r->{seats}{$seat},$now->{seats}{$seat});
 $a->{availability} eq 'usable' && $b->{availability} eq 'usable' or fail('recipient-unavailable');
 for(qw(tuple pane process)){same($a->{$_},$b->{$_}) or fail('recipient-identity-changed')}
 return $a;
}
sub input_scope {
 my($o,$s,$x,$k)=@_;common($o,$s,$x,$k);
 !defined($s->{saving_disabled}) or fail('recovery-only-no-input');
 my $i=$s->{input};defined($i) && $i->{stage} eq 'prepared' or fail('input-intent-consumed');
 my $seat=$i->{seat};my $r=recipient($o,$x,$seat);my $op=$i->{operation};
 $r->{tuple}{kind}=~/\A(?:claude|codex)\z/ or fail('unqualified-screen-set');
 my $until=$o->{budget}{save_until};my $payload;
 if($op eq 'save-text' || $op eq 'submit'){
  $s->{phase} eq 'starting' or fail('save-phase');
  !$s->{began} && !$s->{acknowledged} or fail('save-receipt-already-exists');
  $r->{tuple}{participant} eq assignee($o) or fail('wrong-save-assignee');
  my $d=$s->{delivery};defined($d) && $d->{seat} eq $seat or fail('save-delivery-mismatch');
  $payload='Mercury wake: read '.$o->{collaboration}{path}.'/'.$d->{path}.' and follow it only if still applicable. This was auto-submitted by mercury-live; Operator should not forward or resend it.';
 }elsif($op eq 'interrupt'){$s->{phase} eq 'starting' or fail('interrupt-phase')}
 elsif($op eq 'finish-interrupt'){
  $s->{phase} eq 'finishing' && !$s->{acknowledged} or fail('finish-interrupt-phase');
  $r->{tuple}{participant} eq assignee($o) or fail('wrong-save-assignee');$until=$o->{budget}{deadline};
 }else{$s->{phase}=~/\A(?:starting|finishing)\z/ or fail('copy-cancel-phase');$until=$o->{budget}{deadline} if $s->{phase} eq 'finishing'}
 $x->{now}<$until or fail('save-deadline');
 if($op eq 'interrupt' || $op eq 'finish-interrupt'){
  for my $e($o->{prior_escape}{$seat},$s->{last_escape}{$seat}){
   next unless defined $e && same($e->{process},$r->{process});
   $e->{intent_id} ne $i->{id} or fail('escape-intent-consumed');
   $x->{now}>=$e->{at}+2 or fail('escape-settling');
  }
 }
 return {request_id=>$o->{request_id},origin_digest=>digest($o),revision=>$s->{revision},intent_id=>$i->{id},operation=>$op,seat=>$seat,participant=>$r->{tuple}{participant},pane=>$r->{pane},tuple=>$r->{tuple},process=>$r->{process},phase=>$s->{phase},delivery_digest=>defined($s->{delivery})?digest($s->{delivery}):undef,deadline=>$until,($op eq 'save-text'?(text=>$payload):())};
}
sub capture {encode_base64url($JSON->encode(input_scope(@_)))}
sub check {
 my($token,@args)=@_;
 defined($token) && !ref($token) && length($token)>0 && length($token)<=8192 && $token=~/\A[A-Za-z0-9_-]+\z/ or fail('invalid-token');
 my $v=eval{MercuryChange::decode(decode_base64url($token))};!$@ && encode_base64url($JSON->encode($v)) eq $token or fail('invalid-token');
 my $now=input_scope(@args);same($v,$now) or fail('stale-token');return $now;
}
sub receipt_scope {
 my($o,$s,$x,$binding,$verb,$k)=@_;common($o,$s,$x,$k);
 !defined($s->{saving_disabled}) or fail('recovery-only-no-receipt');
 exact($binding,'participant seat incarnation launch_id') && ($binding->{seat}//'')=~/\A(?:left|right)\z/ or fail('invalid-receipt-binding');
 my $r=recipient($o,$x,$binding->{seat});
 $binding->{participant} eq assignee($o) && $binding->{participant} eq $r->{tuple}{participant} && integer($binding->{incarnation},1) && $binding->{incarnation}==$r->{tuple}{incarnation} && $binding->{launch_id} eq $o->{launch_id} or fail('receipt-binding-mismatch');
 $x->{now}<$o->{budget}{save_until} or fail('save-deadline');
 if($verb eq 'begin'){$s->{phase}=~/\A(?:starting|saving)\z/ && !$s->{acknowledged} or fail('begin-phase')}
 elsif($verb eq 'acknowledge'){$s->{phase} eq 'saving' && $s->{began} && !$s->{acknowledged} or fail('acknowledge-phase')}
 else{fail('unsupported-receipt')}
 return {operation=>$verb,request_id=>$o->{request_id},participant=>$binding->{participant},origin_digest=>digest($o)};
}
sub resume_change {
 my($o,$s,$release,$x,$k)=@_;common($o,$s,$x,$k);
 $o->{purpose} eq 'documents' or fail('exit-never-resumes-change');
 $s->{phase}=~/\A(?:complete|incomplete|cancelled)\z/ or fail('lifecycle-not-terminal');
 my $p=$o->{preemption} or fail('no-preemption-to-release');
 exact($release,'schema record request_id origin_digest change_id attempt clock_id deadline evidence_sha256 decision') && integer($release->{schema},1) && $release->{schema}==1 && ($release->{record}//'') eq 'lifecycle-release' or fail('invalid-release');
 for my $pair([request_id=>$o->{request_id}],[origin_digest=>digest($o)],[change_id=>$p->{change_id}],[attempt=>$p->{attempt}],[clock_id=>$p->{clock_id}],[deadline=>$p->{deadline}],[evidence_sha256=>$p->{evidence_sha256}]){same($release->{$pair->[0]},$pair->[1]) or fail('release-mismatch')}
 ($release->{decision}//'') eq 'resume' or fail('release-waiting');
 $x->{clock_id} eq $p->{clock_id} && $x->{now}<$p->{deadline} or fail('preemption-budget-exhausted');
 return {decision=>'resume',change_id=>$p->{change_id},attempt=>$p->{attempt},deadline=>$p->{deadline}};
}
sub validate_latch {
 my($v)=@_;exact($v,'schema record request_id origin_digest reason owner') && integer($v->{schema},1) && $v->{schema}==1 && ($v->{record}//'') eq 'exit-preemption' && id($v->{request_id}) && $v->{request_id}=~/\Aexit-/ && hash_ok($v->{origin_digest}) && ($v->{reason}//'')=~/\A(?:team-lock-unavailable|lifecycle-lock-unavailable)\z/ or fail('invalid-exit-latch');
 lease($v->{owner},$v->{request_id});return $v;
}
sub file_identity {
 my($v)=@_;exact($v,'device inode mode size sha256') && integer($v->{device}) && integer($v->{inode},1) && integer($v->{mode}) && $v->{mode}<=0777 && !($v->{mode}&0077) && integer($v->{size},1) && $v->{size}<=$MAX && hash_ok($v->{sha256}) or fail('invalid-record-identity');
}
# A1: only the launcher's pre-begin-launch lifecycle/C2 route may use this pure
# decision. It must retain the read identity/outcome and compare-clear under real
# locks; this function neither proves death nor removes a file.
sub boot_reconcile {
 my($o,$read,$p,$k)=@_;my $out;
 eval {
  exact($read,'status value identity') && ($read->{status}//'') eq 'latched' or fail('exit-latch-unavailable');
  file_identity($read->{identity});my $l=$read->{value};
  validate_origin($o,$k);validate_latch($l);
  $o->{purpose} eq 'shutdown' && $l->{request_id} eq $o->{request_id} && $l->{origin_digest} eq digest($o) or fail('latch-origin-mismatch');
  exact($p,'owner stage origin_digest latch_digest latch_identity session processes outcome') && $p->{owner} eq 'launcher-boot' && $p->{stage} eq 'before-begin-launch' && $p->{origin_digest} eq digest($o) && $p->{latch_digest} eq digest($l) or fail('boot-owner-or-identity');
  file_identity($p->{latch_identity});same($p->{latch_identity},$read->{identity}) or fail('exit-latch-file-replaced');
  my $r=$o->{runtime};$r->{status} eq 'verified' or fail('old-runtime-unavailable');
  my $s=$p->{session};exact($s,'server session state') && same($s->{server},$r->{server}) && same($s->{session},$r->{session}) && ($s->{state}//'') eq 'gone' or fail('old-session-not-proved-gone');
  my $v=$p->{outcome};exact($v,'path sha256 request_id origin_digest owned_processes') && $v->{path} eq 'state/shutdown/'.$o->{request_id}.'/outcome.json' && hash_ok($v->{sha256}) && $v->{request_id} eq $o->{request_id} && $v->{origin_digest} eq digest($o) or fail('retained-outcome-unavailable');
  process_list($v->{owned_processes});
  ref($p->{processes}) eq 'ARRAY' && @{$p->{processes}}<=8192 or fail('process-proof-unavailable');my %gone;
  for(@{$p->{processes}}){exact($_,'process state') && ($_->{state}//'') eq 'gone' or fail('old-process-not-proved-gone');!$gone{process_key($_->{process})}++ or fail('duplicate-process-proof')}
  my @required=(@{$o->{owned_processes}},@{$v->{owned_processes}},$l->{owner}{process},map {defined($_->{process})?($_->{process}):()} values %{$r->{seats}});
  for(@required){$gone{process_key($_)} or fail('missing-old-process-proof')}
  $out={decision=>'clear-exact-latch',request_id=>$o->{request_id},latch_digest=>digest($l),expected_identity=>$read->{identity},outcome=>$v->{path}};1;
 } or do {my $e=$@;$e=~s/\s+\z//;fail('exit-preemption-unresolved: '.$e.'; inspect the retained Exit request, recovery outcome and old session/process identities')};
 return $out;
}
# Missing means ENOENT only, including an absent state directory. Permission,
# ENOTDIR, linked/unsafe/partial records and changed file identity are errors.
sub read_owned {
 my($collab,$rel,$optional)=@_;
 path_ok($collab) && (abs_path($collab)//'') eq $collab && -d $collab or fail('invalid-collaboration-path');
 defined($rel) && length($rel)<=512 && $rel=~/\A[A-Za-z0-9_.-]+(?:\/[A-Za-z0-9_.-]+)*\z/ && !grep {$_ eq '.' || $_ eq '..'} split m{/},$rel or fail('invalid-record-path');
 my $p=$collab;my @parts=split m{/},$rel;
 @parts<=8 or fail('record-path-too-deep');
 for my $i(0..$#parts){$p.='/'.$parts[$i];my @s=lstat($p);if(!@s){return undef if $optional && $! == ENOENT;fail('record-path-unavailable')}
  !S_ISLNK($s[2]) && ($i==$#parts || S_ISDIR($s[2])) or fail('linked-or-invalid-record-path');
 }
 sysopen(my $f,$p,O_RDONLY|O_NOFOLLOW|O_NONBLOCK) or fail('record-unreadable');
 my @s=stat($f);@s && S_ISREG($s[2]) && $s[4]==$< && !($s[2]&0077) && $s[7]<=$MAX or fail('unsafe-record');
 my $raw='';while(1){my $n=sysread($f,my $b,8192);defined($n) or fail('record-read-failed');last unless $n;$raw.=$b;length($raw)<=$MAX or fail('oversized-record')}
 my @end=stat($f);close($f) or fail('record-close-failed');my @path=lstat($p);
 @end && @path && S_ISREG($path[2]) && $s[0]==$path[0] && $s[1]==$path[1] && $s[2]==$end[2] && $s[2]==$path[2] && $s[4]==$end[4] && $s[4]==$path[4] && $s[7]==length($raw) && $end[7]==$s[7] && $end[9]==$s[9] && $end[10]==$s[10] or fail('record-changed-during-read');
 my $v=eval{MercuryChange::decode($raw)};!$@ or fail('invalid-record-json');
 return {value=>$v,identity=>{device=>0+$s[0],inode=>0+$s[1],mode=>$s[2]&0777,size=>length($raw),sha256=>sha256_hex($raw)}};
}
sub read_origin {
 my($c,$rel,$k)=@_;my $r=read_owned($c,$rel,0);my $o=validate_origin($r->{value},$k);
 my $kind=$o->{purpose} eq 'shutdown'?'shutdown':'documents';$rel eq "state/$kind/$o->{request_id}/origin.json" or fail('origin-path-mismatch');
 my @s=stat($c);same($o->{collaboration},{path=>$c,device=>0+$s[0],inode=>0+$s[1]}) or fail('origin-collaboration-mismatch');return $r;
}
sub read_exit {
 my($c)=@_;my $r;eval{$r=read_owned($c,'state/live/exit-preemption.json',1);validate_latch($r->{value}) if $r;1} or do {my $e=$@;$e=~s/[\x00-\x1f\x7f]/ /g;return {status=>'damaged',reason=>substr($e,0,240)}};
 return $r?{status=>'latched',%$r}:{status=>'absent'};
}
1;
