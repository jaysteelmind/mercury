# Delivery provenance is captured before an attempt and retained through queueing
# and retry. A successful check is only an observation: actual input must keep
# the checked store's team lock held through its immediate mutation boundary.
package MercuryDelivery;
use strict;
use warnings;
use File::Basename qw(dirname);
use Cwd qw(abs_path);
use JSON::PP ();
use MIME::Base64 qw(encode_base64url decode_base64url);
require(dirname(__FILE__).'/roster.pl');
require(dirname(__FILE__).'/agent-change.pl');
require(dirname(__FILE__).'/agent-admission.pl');
require(dirname(__FILE__).'/project-format.pl');
my $JSON=JSON::PP->new->utf8->canonical;
sub fail { die "delivery[$_[0]]: $_[1]\n" }
sub optional_record {
    my ($store,$name)=@_;
    my $p="$store->{collab}/state/$name";
    MercuryChange::safe_path($store,$p);
    return undef unless -e $p || -l $p;
    return MercuryChange::decode(MercuryChange::read_file($store,$p));
}
sub recipient {
    my ($participant,$launch)=@_;
    defined($participant) && !ref($participant) && $participant =~ /\A[a-z][a-z0-9-]{0,39}\z/
      or fail(5,'invalid participant');
    defined($launch) && !ref($launch) && ($launch eq '' || $launch =~ /\A[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\z/)
      or fail(5,'invalid coordinator launch');
}
sub roster_seat {
    my ($store,$r,$participant)=@_;
    my $err=MercuryRoster::validate($r,$store->{kinds});!defined($err) or fail(2,"invalid roster: $err");
    my $seat=MercuryRoster::seat_of($r,$participant);defined($seat) or fail(5,'inactive participant');return $seat;
}
# Pure provenance builder shared with actual anchored readers. A supplied object
# is not authority; each caller must obtain and validate its own current bytes.
sub provenance {
    my ($store,$r,$w,$participant,$launch)=@_;recipient($participant,$launch);
    my $seat=roster_seat($store,$r,$participant);my $id=$store->{id};
    if($w){MercuryWorkflowModel::check_state($w,$id,$r)}
    my $mode=exists($r->{binding})?'strict':'legacy';
    if($mode eq 'strict') {
        $w or fail(2,'strict delivery has no workflow authority');
        $launch eq $r->{launch_id} && ($w->{launch}//'') eq $launch
          or fail(5,'coordinator/workflow launch conflict');
    } elsif($w) {
        length($launch) && ($w->{launch}//'') eq $launch or fail(5,'coordinator/workflow launch conflict');
    }
    my $tuple=$r->{seats}{$seat};
    return {schema=>1,project_id=>$id,collaboration=>$store->{identity},mode=>$mode,
        launch=>$launch,seat=>$seat,participant=>$participant,kind=>$tuple->{kind},incarnation=>0+$tuple->{incarnation}};
}
sub context {
    my ($store,$app,$participant,$launch,$inspect)=@_;recipient($participant,$launch);
    # Reject malformed/duplicate raw state before asking the canonical reader.
    optional_record($store,'team.json');
    MercuryChange::read_current($store);
    my ($c,$id)=@{$store}{qw(collab id)};
    # Internal callers with a shorter inherited deadline may supply their owned
    # finite-client runner. The canonical command and all validation stay here.
    !defined($inspect) || ref($inspect) eq 'CODE' or fail(2,'invalid inspection runner');
    $inspect//=\&MercuryAdmission::inspect;
    my $raw=$inspect->($ENV{MERCURY_HOME}//$c,$c,$id,$^X,"$app/packaging/team.pl",$c,$id,'roster-peek','--compact');
    my $r=MercuryChange::decode($raw);delete $r->{implicit};
    roster_seat($store,$r,$participant);
    my $w=optional_record($store,'workflow.json');
    return provenance($store,$r,$w,$participant,$launch);
}
sub encode_token { encode_base64url($JSON->encode($_[0])) }
sub decode_token {
    my ($token)=@_;
    defined($token) && !ref($token) && length($token)>0 && length($token)<=4096 && $token =~ /\A[A-Za-z0-9_-]+\z/
      or fail(5,'missing or invalid delivery provenance');
    my $v=eval{$JSON->max_depth(12)->decode(decode_base64url($token))};
    # The compatibility schema comparison must not stringify the decoded field:
    # check() compares its original JSON types with fresh context after decoding.
    my $schema=ref($v) eq 'HASH' ? $v->{schema} : undef;
    !$@ && ref($v) eq 'HASH' && encode_token($v) eq $token
      && MercuryChange::keys_exact($v,'schema project_id collaboration mode launch seat participant kind incarnation')
      && ($schema//'') eq '1' && !ref($schema) && ($v->{mode}//'') =~ /\A(?:legacy|strict)\z/
      && defined($v->{participant}) && !ref($v->{participant}) && $v->{participant} =~ /\A[a-z][a-z0-9-]{0,39}\z/
      or fail(5,'invalid delivery provenance');
    return $v;
}
sub capture {
    my ($store,$app,$participant,$launch)=@_;
    return encode_token(context($store,$app,$participant,$launch));
}
sub check {
    my ($store,$app,$token,$launch,$inspect)=@_;
    my $wanted=decode_token($token);
    MercuryChange::locked($store,0);
    MercuryChange::assert_mutation($store,'ordinary delivery');
    my $current=context($store,$app,$wanted->{participant},$launch,$inspect);
    MercuryChange::same($wanted,$current) or fail(5,'delivery tuple is no longer current');
    return $current;
}
unless(caller) {
    my ($collab,$id,$verb,$arg)=@ARGV;
    my $rc=0;
    eval {
        @ARGV==4 && ($verb eq 'capture' || $verb eq 'check') or fail(2,'usage: live-admission.pl COLLAB ID capture PARTICIPANT | check TOKEN');
        $id=MercuryProjectFormat::assert_project({collab=>$collab,project_id=>$id});
        my $app=abs_path(dirname(__FILE__).'/..');my ($k,$e)=MercuryRoster::kinds($app);$k or fail(2,$e);
        # A verified inherited EX must retain its open description. Opening SH
        # separately would wait against our own outer lock. Never upgrade SH.
        my $exclusive=MercuryBootstrap::inherited_ex_lock($collab);
        my $store=$exclusive ? MercuryChange::held_store($collab,$id,$k,$exclusive,'exclusive')
                             : MercuryChange::open_store($collab,$id,$k,'shared');
        MercuryProjectFormat::assert_project({collab=>$collab,project_id=>$id});
        my $launch=$ENV{MERCURY_LAUNCH_ID}//'';
        if($verb eq 'capture'){print capture($store,$app,$arg,$launch)."\n"}
        else{check($store,$app,$arg,$launch)}
        1;
    } or do {my $e=$@;$rc=$e =~ /\Adelivery\[([25])\]:/ ? $1 : 2;print STDERR $e};
    exit $rc;
}
1;
