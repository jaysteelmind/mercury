# Pure immutable history proof verification. The caller supplies the expected
# binding/root from fresh canonical state; a valid proof grants no action authority.
# No filesystem reads, callbacks, timers, persistent cache or publication.
package MercuryHistoryIndex;
use strict;
use warnings;
use JSON::PP ();
use Digest::SHA qw(sha256_hex);
use File::Basename qw(dirname);
require(dirname(__FILE__).'/agent-change.pl');
require(dirname(__FILE__).'/input-transport.pl');

my $JSON=JSON::PP->new->utf8->canonical;
sub fail { die "history-index: $_[0]\n" }
sub exact { MercuryInput::exact(@_) }
sub integer { MercuryInput::integer(@_) }
sub string { MercuryInput::string($_[0]) }
sub digest { string($_[0]) && $_[0]=~/\A[a-f0-9]{64}\z/ }
sub key {
    string($_[0]) && length($_[0])>=1 && length($_[0])<=151 && $_[0]!~/[^\x21-\x7e]/;
}
sub bytes {
    # Check the cheap bound before encoding a scalar to check its JSON type.
    defined($_[0]) && !ref($_[0]) && !utf8::is_utf8($_[0]) && length($_[0])<=16384 && string($_[0]);
}
sub binding {
    my ($b)=@_;
    exact($b,'schema project_id collaboration_sha256 domain') && integer($b->{schema},1,1)
        && string($b->{project_id}) && $b->{project_id}=~/\A[a-z0-9][a-z0-9-]{0,39}\z/
        && digest($b->{collaboration_sha256}) && string($b->{domain}) && $b->{domain}=~/\A[a-z][a-z0-9-]{0,31}\z/
        or fail('binding');
}
sub descriptor {
    my ($d,$root)=@_;
    exact($d,'hash height count first last') or fail('descriptor-fields');
    digest($d->{hash}) && integer($d->{height},0,8) or fail('descriptor-hash-height');
    my $height=$d->{height};
    my $min=$root ? ($height==0?0:2*16**$height) : 16**($height+1);
    integer($d->{count},$min,32**($height+1)) or fail('descriptor-count');
    if($d->{count}==0) {
        !defined($d->{first}) && !defined($d->{last}) or fail('descriptor-empty-bounds');
    }else {
        key($d->{first}) && key($d->{last}) && $d->{first} le $d->{last} or fail('descriptor-bounds');
    }
}
sub page {
    my ($d,$is_root,$raw,$expected,$stats)=@_;
    descriptor($d,$is_root);
    bytes($raw) or fail('page-bytes');
    $stats->{pages}++;$stats->{page_bytes}+=length($raw);
    sha256_hex($raw) eq $d->{hash} or fail('page-hash');
    # Never hash re-encoded JSON. Do not catch/relabel decoder or owning deadline
    # exceptions here. Shared grammar/depth/duplicate-key rules remain in force.
    my $n=MercuryChange::decode($raw);
    exact($n,'binding height items') or fail('page-fields');
    $JSON->encode($n->{binding}) eq $JSON->encode($expected) or fail('page-binding');
    integer($n->{height},0,8) && $n->{height}==$d->{height} or fail('page-height');
    my $height=$n->{height};my $items=$n->{items};
    my $min=$is_root?($height==0?0:2):16;
    ref($items) eq 'ARRAY' && @$items>=$min && @$items<=32 or fail('page-fanout');
    my ($first,$last,$count)=(undef,undef,0);
    for my $item (@$items) {
        my ($lo,$hi);
        if($height==0) {
            exact($item,'key value bytes') or fail('leaf-fields');
            key($item->{key}) or fail('leaf-key');
            digest($item->{value}) && integer($item->{bytes},0,16384) or fail('leaf-value');
            $lo=$hi=$item->{key};$count++;
        }else {
            descriptor($item,0);
            $item->{height}==$height-1 or fail('child-height');
            ($lo,$hi)=@{$item}{qw(first last)};$count+=$item->{count};
        }
        !defined($last) || $last lt $lo or fail('page-order');
        $first=$lo unless defined $first;$last=$hi;
    }
    $count==$d->{count}
        && (defined($first)?defined($d->{first}) && $first eq $d->{first}:!defined($d->{first}))
        && (defined($last)?defined($d->{last}) && $last eq $d->{last}:!defined($d->{last}))
        or fail('page-descriptor');
    return $n;
}

# verify({binding,root,key,proof=>{pages=>[OCTETS],values=>[OCTETS]}})
# -> {found=>BOOL,value=>OCTETS|undef,stats=>{pages,page_bytes,value_bytes}}.
# A root must already be committed after full tree/source coverage validation.
# This verifies one path, not the global consistency/availability of its siblings.
# Counters describe supplied bytes inspected, not I/O or a per-operation budget.
sub verify {
    @_==1 && exact($_[0],'binding root key proof') or fail('arguments');
    my ($a)=@_;binding($a->{binding});key($a->{key}) or fail('query-key');
    descriptor($a->{root},1);
    my $proof=$a->{proof};
    exact($proof,'pages values') && ref($proof->{pages}) eq 'ARRAY' && @{$proof->{pages}}<=9
        && ref($proof->{values}) eq 'ARRAY' && @{$proof->{values}}<=1 or fail('proof-shape');
    my $stats={pages=>0,page_bytes=>0,value_bytes=>0};
    my ($d,$is_root,$entry)=($a->{root},1,undef);
    while(1) {
        $stats->{pages}<@{$proof->{pages}} or fail('short-proof');
        my $n=page($d,$is_root,$proof->{pages}[$stats->{pages}],$a->{binding},$stats);
        if($n->{height}==0) {
            ($entry)=grep {$_->{key} eq $a->{key}} @{$n->{items}};
            last;
        }
        my ($child)=grep {$_->{first} le $a->{key} && $a->{key} le $_->{last}} @{$n->{items}};
        last unless $child; # Only verified disjoint committed ranges prove a gap.
        ($d,$is_root)=($child,0);
    }
    $stats->{pages}==@{$proof->{pages}} or fail('trailing-proof');
    if(!$entry) {
        @{$proof->{values}}==0 or fail('trailing-proof');
        return {found=>JSON::PP::false,value=>undef,stats=>$stats};
    }
    @{$proof->{values}}==1 or fail('short-value-proof');
    my $value=$proof->{values}[0];
    bytes($value) && length($value)==$entry->{bytes} && sha256_hex($value) eq $entry->{value}
        or fail('value-hash-size');
    $stats->{value_bytes}=length($value);
    return {found=>JSON::PP::true,value=>$value,stats=>$stats};
}
1;
