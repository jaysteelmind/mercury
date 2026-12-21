# Canonical lifecycle seat normalization shared by shutdown and change admission.
package MercuryShutdownModel;
use strict; use warnings;
use JSON::PP ();
my $json=JSON::PP->new->utf8->canonical;
my @SEATS=qw(left right);
sub fail {die "mercury shutdown: $_[0]\n"}
sub validate_seats {
 my($s)=@_;
 my $sv=$s->{schema};defined($sv) && !ref($sv) && $json->encode([$sv]) eq '[2]' or fail('invalid shutdown schema');
 ref($s->{seats}) eq 'HASH' && join(',',sort keys %{$s->{seats}}) eq 'left,right' or fail('invalid shutdown seats');
 my(%pane,%who);my $anonymous=0;
 for my $seat(@SEATS){
  my $e=$s->{seats}{$seat};ref($e) eq 'HASH' or fail('invalid shutdown seat');
  for(keys %$e){/\A(?:participant|pane|pid|incarnation)\z/ or fail('invalid shutdown seat field')}
  if(exists $e->{participant}){
   defined($e->{participant}) && !ref($e->{participant}) && $e->{participant} =~ /\A[a-z][a-z0-9-]{0,39}\z/ && !$who{$e->{participant}}++ or fail('invalid shutdown seat participant');
  } else {$anonymous++}
  defined($e->{pane}) && !ref($e->{pane}) && $e->{pane} =~ /\A%\d+\z/ && !$pane{$e->{pane}}++ or fail('invalid shutdown seat pane');
  for my $n(qw(pid incarnation)){!defined($e->{$n}) || (!ref($e->{$n}) && $e->{$n} =~ /\A\d+\z/) or fail("invalid shutdown seat $n")}
 }
 $anonymous==0 || ($anonymous==2 && ($s->{purpose}//'') eq 'shutdown') or fail('invalid shutdown seat participant');
 return $s;
}
sub normalize_seats {
 my($s,$defaults)=@_;return $s unless keys %$s;
 my @legacy=grep {exists $s->{$_}} qw(claude_pane codex_pane claude_pid codex_pid);
 if(exists $s->{seats} || exists $s->{schema}) {
  !@legacy or fail('invalid shutdown state: legacy and seat fields together');
  return validate_seats($s);
 }
 @legacy or fail('invalid shutdown state: no agent seats');
 # LEGACY reader: pre-roster requests were always recorded for the default pair (registry defaults, not today's
 # roster), with no incarnation. The converted record must satisfy the same seat invariants.
 ref($defaults) eq 'ARRAY' && @$defaults==2 or fail('missing default shutdown participants');
 my($l,$r)=@$defaults;
 my %map=(left=>[$l,'claude_pane','claude_pid'],right=>[$r,'codex_pane','codex_pid']);
 for my $seat(@SEATS){
  my($who,$pk,$ik)=@{$map{$seat}};my $e={participant=>$who,pane=>delete $s->{$pk}};my $pid=delete $s->{$ik};$e->{pid}=$pid if defined $pid;
  $s->{seats}{$seat}=$e;
 }
 $s->{schema}=2;return validate_seats($s);
}
# Admission's existing terminal predicate, on a decoded working copy. Callers
# supply observed bytes and own all IO; completed history does not block input.
sub quiescence {
 my ($s,$id,$collab,$defaults)=@_;normalize_seats($s,$defaults);
 return 'invalid-lifecycle' unless ($s->{protocol_version}//'') eq '1' && ($s->{project_id}//'') eq $id
  && ($s->{collab}//'') eq $collab && MercuryRoster::launch_ok($s->{launch_id})
  && MercuryWorkflowModel::token($s->{request_id}) && ($s->{purpose}//'shutdown') =~ /\A(?:shutdown|documents)\z/;
 return 'unfinished-lifecycle' unless ($s->{phase}//'') =~ /\A(?:complete|incomplete|cancelled)\z/;
 return 'unfinished-lifecycle-processes' if exists($s->{worker_pid}) || exists($s->{worker_token}) || exists($s->{paused});
 return undef;
}
1;
