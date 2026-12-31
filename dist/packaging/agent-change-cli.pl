#!/usr/bin/env perl
# Read-only public surfaces. Mutation is connected only after complete admission.
use strict;
use warnings;
use JSON::PP ();
use Cwd qw(abs_path);
use FindBin qw($RealBin);
require "$RealBin/roster.pl";
require "$RealBin/agent-change.pl";
my ($collab,$id,$cmd,@args)=@ARGV;$cmd//='status';
my $json=JSON::PP->new->utf8->canonical->pretty;
my $as_json=@args==1 && $args[0] eq '--json';
sub fail {die "$_[0]\n"}
my $out;
eval {
    $cmd =~ /\A(?:list|status)\z/ && (!@args || $as_json) or fail('usage: mercury agent list|status [--json]');
    my ($k,$e)=MercuryRoster::kinds(abs_path("$RealBin/.."));$k or fail("agent-kind registry: $e");
    my $store=MercuryChange::open_store($collab,$id,$k,'shared');
    $id=$store->{id};
    if($cmd eq 'status') {
        my $s=MercuryChange::read_current($store);
        $out={project_id=>$id,status=>!$s?'none':MercuryChange::terminal($s)?'terminal':'open',change=>$s};
    }else{
        # Canonical whole-team validation; roster-peek never recovers bootstrap.
        my ($fh,$pid,$raw);local $SIG{ALRM}=sub {kill 'TERM',$pid if $pid;fail('roster observation timed out')};
        eval {
            alarm 3;
            $pid=open($fh,'-|',$^X,"$RealBin/team.pl",$collab,$id,'roster-peek');$pid or fail('cannot read roster');
            $raw='';while(1){my $n=read($fh,my $b,8192);defined($n) or fail('roster read failed');last unless $n;$raw.=$b;length($raw)<=2097152 or fail('roster output too large')}
            close($fh) or fail('roster unavailable');$pid=undef;alarm 0;1;
        } or do{my $err=$@;alarm 0;if($pid){kill 'TERM',$pid;close($fh)}die $err};
        my $r=MercuryChange::decode($raw);
        my %active=map {$r->{seats}{$_}{kind}=>{seat=>$_,participant=>$r->{seats}{$_}{participant}}} qw(left right);
        my %bin=(symi=>$ENV{MERCURY_SYMI_BIN}//'symi',claude=>$ENV{MERCURY_CLAUDE_BIN}//'claude',codex=>$ENV{MERCURY_CODEX_BIN}//'codex',antigravity=>$ENV{MERCURY_ANTIGRAVITY_BIN}//'agy');
        my $ag_support=antigravity_support();
        $out=[];
        for my $kind(sort keys %$k) {
            my $path=executable($bin{$kind}//$k->{$kind}{process});
            if ($kind eq 'symi' && !$path && !length($ENV{MERCURY_SYMI_BIN}//'') && ($ENV{HOME}//'') =~ m{^/}) {
                $path=executable("$ENV{HOME}/.local/share/symi/native/bin/symi");
            }
            push @$out,{kind=>$kind,participant=>$active{$kind}?$active{$kind}{participant}:$k->{$kind}{participant},
                executable=>$path,executable_present=>defined($path)?JSON::PP::true:JSON::PP::false,
                active_seat=>$active{$kind}?$active{$kind}{seat}:undef,
                support_reason=>$kind eq 'symi'?'manual-onboarding':$kind eq 'antigravity'?$ag_support:($kind eq 'claude'||$kind eq 'codex')?'supported-adapter':'unsupported-adapter'};
        }
    }
    1;
} or do {
    my $e=$@||'observation failed';$e =~ s/\s+\z//;
    if($as_json){print $json->encode({project_id=>$id,status=>'invalid',error=>$e})}
    else{print STDERR "mercury agent: $e\n"}
    exit 2;
};
if($as_json){print $json->encode($out)}
elsif($cmd eq 'list') {
    for my $r(@$out){print join("\t",$r->{kind},$r->{participant},$r->{active_seat}//'-',$r->{executable_present}?'installed':'missing',$r->{support_reason})."\n"}
}else{
    my $s=$out->{change};print $s?"$s->{change_id}: $s->{phase} (seat $s->{seat})\n":"No current agent change.\n";
}
sub executable {
    my ($bin)=@_;return undef unless defined($bin) && !ref($bin) && length($bin);
    my @paths=index($bin,'/')>=0?($bin):map {"$_/$bin"} grep {m{\A/}} split /:/,$ENV{PATH}//'',-1;
    for my $p(@paths){next unless -f $p && -x $p;my $real=abs_path($p);return $real if defined $real}
    return undef;
}
sub antigravity_support {
    # The same qualification data used by mercury-live. Presence of a tuple is not
    # proof that the requested configuration or observed screen matches that tuple.
    open(my $f,'<:raw',"$RealBin/../bin/mercury-live") or fail('qualification registry unavailable');
    my $raw=do{local $/;<$f>};close $f;
    my @blocks=$raw =~ /^ANTIGRAVITY_QUALIFIED_TUPLES='\n(.*?)^'[^\n]*\n/gms;
    @blocks==1 or fail('invalid qualification registry');
    my %seen;
    for my $row(split /\n/,$blocks[0]) {
        next if $row eq '';
        $row =~ /\A(?:auto|accept-edits|unlabeled)\t(?:bypass|prompts)\z/ && !$seen{$row}++ or fail('invalid qualified tuple');
    }
    return keys(%seen)?'configuration-check-required':'unqualified-screen-set';
}
