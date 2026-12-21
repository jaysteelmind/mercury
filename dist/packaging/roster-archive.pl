# Pure exact-team source evidence and roster prefix indexes. No storage,
# publication, migration permission or restoration of current authority.
package MercuryRosterArchive;
use strict;
use warnings;
use JSON::PP ();
use Storable ();
use Scalar::Util qw(refaddr);
use Digest::SHA ();
use File::Basename qw(dirname);
require(dirname(__FILE__).'/roster-frontier.pl');
require(dirname(__FILE__).'/team-model.pl');
my $J=JSON::PP->new->utf8->canonical;
my $MAX=2147483647;
my $SOURCE_MAX=2097152;
my @DOMAINS=qw(launches reservations publications first-changes active-tuples);
my @FIELDS=qw(source_bytes source_rows entries key_bytes value_bytes comparisons pages objects store_bytes emit_bytes value_reads read_bytes);
our $ACTIVE;
sub fail {die "roster-archive: $_[0]\n"}
sub exact {my($v,$fields)=@_;ref($v) eq 'HASH' && keys(%$v)==scalar(split / /,$fields) && MercuryInput::exact($v,$fields)}
sub integer {my($v)=@_;my $probe=$v;defined($v) && !ref($v) && length($probe)<=10 && MercuryInput::integer($v,0,$MAX)}
sub bounded {my($n)=@_;$n>=0 && $n<=$MAX or fail('profile-range');return $n}
sub sort_bound {my($n)=@_;my($power,$log)=(1,0);while($power<$n){$power*=2;$log++}return bounded($n*$log+$n)}

# A component work envelope, NOT a qualified time/process-memory operating
# profile. Source row bound = launches + receipts + known identities + history.
# Checked refusal on overflow has no retry implication. Owners still supply the
# operation's remaining allowance and treat any failure as terminal.
sub profile {
    MercuryRosterFrontier::_canonical_runtime();
    @_==1 && exact($_[0],'source_bytes source_rows') or fail('profile-arguments');
    my($n,$r)=@{$_[0]}{qw(source_bytes source_rows)};
    integer($n) && integer($r) && $n<=$SOURCE_MAX or fail('profile-range');
    my $entries=bounded(64*($r+1));
    my $wide=bounded(64*$n+1048576);my $keys=bounded(151*$entries);$keys=$wide if $wide>$keys;
    return {schema=>1,source_bytes=>0+$n,source_rows=>bounded(128*$r+8*$r*$r+32*$n+65536),
        entries=>$entries,key_bytes=>$keys,value_bytes=>$wide,comparisons=>bounded(256*sort_bound($r+1)+16*$n+65536),
        pages=>bounded(4*($r+1)+32),objects=>bounded(8*($r+1)+32),store_bytes=>$wide,
        emit_bytes=>bounded(512*$n+16777216),value_reads=>bounded(8*($r+1)+32),read_bytes=>bounded(512*$n+16777216)};
}
sub spend {
    my($c,$f,$n)=@_;$n>=0 && $n<=$c->{limits}{$f}-$c->{stats}{$f} or fail('budget-'.$f);
    $c->{stats}{$f}+=$n;
}
sub capacity {
    my($c,$f,$n)=@_;$n<=$c->{limits}{$f} or fail('budget-'.$f);
    $c->{stats}{$f}=$n if $n>$c->{stats}{$f};
}
sub octets {defined($_[0]) && !ref($_[0]) && !utf8::is_utf8($_[0])}
sub context {
    my($a,$audit)=@_;my $l=$a->{limits};
    exact($l,'schema '.join(' ',@FIELDS)) && integer($l->{schema}) && $l->{schema}==1 or fail('limits');
    integer($l->{$_}) or fail('limits') for @FIELDS;
    my $c={limits=>{%$l},stats=>{map {$_=>0} @FIELDS}};
    for my $raw($a->{raw},$audit?($a->{snapshot}):()) {
        octets($raw) or fail('source-octets');capacity($c,'source_bytes',length($raw));
        length($raw)<=$SOURCE_MAX or fail('source-format-bytes');
    }
    if($audit) {
        ref($a->{objects}) eq 'HASH' or fail('objects');capacity($c,'objects',scalar(keys %{$a->{objects}}));
        my $bytes=0;
        for my $hash(keys %{$a->{objects}}) {
            $hash=~/\A[a-f0-9]{64}\z/ && octets($a->{objects}{$hash}) && length($a->{objects}{$hash})<=16384 or fail('object-bytes');
            $bytes+=length($a->{objects}{$hash});capacity($c,'store_bytes',$bytes);
        }
    }
    return $c;
}

# Conservative byte envelope before encoding or cloning. Charge every visited
# node and hash sort up front. UTF-8 is <=4 octets/character and JSON escaping
# <=6 bytes/octet. No encoding or conversion of borrowed values is needed.
sub measure {
    my($c,$v,$depth,$path)=@_;$depth<=64 or fail('measurement-depth');spend($c,'source_rows',1);
    return 4 unless defined $v;
    return 5 if JSON::PP::is_bool($v);
    if(!ref($v)){return bounded(24*length($v)+2)}
    my $kind=ref($v);($kind eq 'HASH' || $kind eq 'ARRAY') or fail('measurement-type');
    my $id=refaddr($v);!$path->{$id} or fail('measurement-cycle');local $path->{$id}=1;
    my $count=$kind eq 'HASH'?scalar(keys %$v):scalar(@$v);
    $count<=$c->{limits}{source_rows}-$c->{stats}{source_rows} or fail('budget-source_rows');
    my $bytes=2+$count;
    if($kind eq 'HASH') {
        spend($c,'comparisons',sort_bound($count));
        for my $key(keys %$v){$bytes=bounded($bytes+24*length($key)+3+measure($c,$v->{$key},$depth+1,$path))}
    }else {for my $item(@$v){$bytes=bounded($bytes+measure($c,$item,$depth+1,$path))}}
    return $bytes;
}
sub run {
    my($c,$code)=@_;!defined($ACTIVE) or fail('nested-operation');local $ACTIVE=$c;
    my $encode=\&JSON::PP::encode;my $clone=\&Storable::dclone;my $decode=\&MercuryChange::decode_uncached;
    my $page_hash=\&MercuryHistoryIndex::sha256_hex;
    no warnings 'redefine';
    local *JSON::PP::encode=sub {my $bound=measure($c,$_[1],0,{});spend($c,'emit_bytes',$bound);return $encode->(@_)};
    local *Storable::dclone=sub {my $bound=measure($c,$_[0],0,{});spend($c,'read_bytes',$bound);return $clone->(@_)};
    local *MercuryChange::decode=sub {spend($c,'read_bytes',length($_[0]));return $decode->(@_)};
    local *MercuryHistoryIndex::sha256_hex=sub {spend($c,'read_bytes',length($_[0]));return $page_hash->(@_)};
    return $code->();
}
sub hash_bytes {my($c,$raw)=@_;spend($c,'read_bytes',length($raw));return Digest::SHA::sha256_hex($raw)}
sub sorted {
    my($c,$map)=@_;my $n=scalar(keys %$map);spend($c,'comparisons',sort_bound($n));
    # Bottom-up merge sort has at most N*ceil(log2 N) comparisons; the added N
    # pays for initialization. Charging precedes the keys/scratch allocations.
    my @a=keys %$map;
    for(my $width=1;$width<$n;$width*=2){
        my @b;
        for(my $start=0;$start<$n;$start+=2*$width){
            my $mid=$start+$width;$mid=$n if $mid>$n;my $end=$mid+$width;$end=$n if $end>$n;
            my($i,$j)=($start,$mid);
            while($i<$mid || $j<$end){push @b,$j>=$end || $i<$mid && $a[$i] le $a[$j]?$a[$i++]:$a[$j++]}
        }
        @a=@b;
    }
    return \@a;
}
sub entry {
    my($c,$key,$value)=@_;spend($c,'entries',1);spend($c,'key_bytes',length($key));spend($c,'value_bytes',length($value));
    MercuryHistoryIndex::key($key) && octets($value) && length($value)<=16384 or fail('entry-format');
}
sub derive {
    my($c,$a,$cut)=@_;
    exact($a->{binding},'schema project_id collaboration_sha256') or fail('expected-binding');
    MercuryHistoryIndex::binding({%{$a->{binding}},domain=>'launches'});
    exact($cut,'launches receipts') && integer($cut->{launches}) && integer($cut->{receipts}) or fail('cut');
    my $t=MercuryChange::decode($a->{raw});
    ref($t) eq 'HASH' && ref($t->{roster}) eq 'HASH' && ref($t->{history}) eq 'ARRAY' or fail('source-team');
    my $r=$t->{roster};ref($r->{$_}) eq 'ARRAY' or fail('source-roster') for qw(launches receipts known);
    my($l,$rc,$k,$h)=(scalar(@{$r->{launches}}),scalar(@{$r->{receipts}}),scalar(@{$r->{known}}),scalar(@{$t->{history}}));
    # Model traversal envelope covers normalizer, two legacy projections and
    # latest classification; retained history membership can scan all known IDs.
    spend($c,'source_rows',16*($l+$rc+$k+$h)+4*$h*$k);
    spend($c,'comparisons',16*sort_bound($l+$rc+$k+$h));
    spend($c,'read_bytes',measure($c,$a->{kinds},0,{}));
    my $team=MercuryTeamModel::normalize($t,$a->{binding}{project_id},$a->{kinds});
    my $view=MercuryTeamModel::view($team->{state},$team->{roster});
    my $all=MercuryRosterFrontier::project_legacy({roster=>$r,kinds=>$a->{kinds},launch_cut=>0,receipt_cut=>0});
    my $part=MercuryRosterFrontier::project_legacy({roster=>$r,kinds=>$a->{kinds},launch_cut=>$cut->{launches},receipt_cut=>$cut->{receipts}});
    my $canonical={head=>$all->{head},tail=>$all->{tail}};
    my $projection={map {$_=>$part->{$_}} qw(head summary tail)};
    my %maps=map {$_=>{}} @DOMAINS;
    my $put=sub {my($domain,$key,$value)=@_;my $raw=$J->encode($value);entry($c,$key,$raw);$maps{$domain}{$key}=$raw};
    for my $i(0..$cut->{launches}-1){$put->('launches',$all->{tail}{launches}[$i],{ordinal=>$i+1})}
    for my $i(0..$cut->{receipts}-1){
        my $x=$all->{tail}{receipts}[$i];my($aid,$cid,$launch,$seat)=@{$x}{qw(attempt_id change_id launch_id seat)};
        if($x->{type} eq 'reservation'){
            $put->('reservations',$aid,$x);$put->('first-changes',$cid,$x) unless exists $maps{'first-changes'}{$cid};
            $put->('active-tuples',"$launch/$seat",$x->{base_tuple});
        }else{$put->('publications',$aid,$x);$put->('active-tuples',"$launch/$seat",$x->{target_tuple})}
    }
    my $latest={state=>'none'};
    if(@{$r->{receipts}}){$latest=MercuryRoster::lookup_change_attempt(Storable::dclone($r),$a->{kinds},$r->{receipts}[-1]{attempt_id});
        $latest->{receipt}=MercuryRosterFrontier::_project_receipt($latest->{receipt}) if $latest->{receipt}}
    return {projection=>$projection,maps=>\%maps,team_view=>$view,latest=>$latest,
        canonical_source_sha256=>hash_bytes($c,$J->encode($canonical))};
}
sub store_object {
    my($c,$objects,$raw)=@_;length($raw)<=16384 or fail('object-bytes');my $hash=hash_bytes($c,$raw);
    if(!exists $objects->{$hash}){
        capacity($c,'objects',1+scalar(keys %$objects));capacity($c,'store_bytes',$c->{stats}{store_bytes}+length($raw));
        $objects->{$hash}=$raw;
    }
    return $hash;
}
sub node {
    my($c,$binding,$objects,$height,$items)=@_;$height<=8 or fail('tree-height');spend($c,'pages',1);
    my $hash=store_object($c,$objects,$J->encode({binding=>$binding,height=>$height,items=>$items}));
    my $count=0;$count+=$height?$_->{count}:1 for @$items;
    return {hash=>$hash,height=>$height,count=>$count,first=>@$items?$items->[0]{$height?'first':'key'}:undef,last=>@$items?$items->[-1]{$height?'last':'key'}:undef};
}
sub level {
    my($c,$binding,$objects,$height,$items)=@_;my $n=@$items;my $groups=$n?int(($n+31)/32):1;
    my $size=int($n/$groups);my $extra=$n%$groups;my($at,@out)=(0);
    for my $i(0..$groups-1){my $take=$size+($i<$extra?1:0);my @group=$take?@$items[$at..$at+$take-1]:();$at+=$take;push @out,node($c,$binding,$objects,$height,\@group)}
    return \@out;
}
sub build {
    MercuryRosterFrontier::_canonical_runtime();
    @_==1 && exact($_[0],'binding raw kinds cut limits') or fail('build-arguments');
    my $a=$_[0];my $c=context($a,0);
    return run($c,sub {
        my $d=derive($c,$a,$a->{cut});my(%roots,%objects);
        for my $domain(@DOMAINS){
            my $values=$d->{maps}{$domain};my @items;
            for my $key(@{sorted($c,$values)}){my $raw=$values->{$key};entry($c,$key,$raw);push @items,{key=>$key,value=>store_object($c,\%objects,$raw),bytes=>length($raw)}}
            my $binding={%{$a->{binding}},domain=>$domain};my $height=0;my $layer=level($c,$binding,\%objects,$height,\@items);
            while(@$layer>1){$layer=level($c,$binding,\%objects,++$height,$layer)}$roots{$domain}=$layer->[0];
        }
        my $manifest={schema=>1,binding=>{%{$a->{binding}}},source=>{kind=>'team-json-v1',sha256=>hash_bytes($c,$a->{raw}),bytes=>length($a->{raw})},
            cut=>{%{$a->{cut}}},projection=>$d->{projection},canonical_source_sha256=>$d->{canonical_source_sha256},roots=>\%roots};
        # Bound final envelope encoding too, even though the API returns values.
        $J->encode($manifest);
        return {manifest=>$manifest,snapshot=>$a->{raw},objects=>\%objects,stats=>$c->{stats},team_view=>$d->{team_view},latest=>$d->{latest}};
    });
}
sub walk {
    my($c,$desc,$root,$binding,$objects,$want,$seen)=@_;MercuryHistoryIndex::descriptor($desc,$root);
    my $hash=$desc->{hash};exists $objects->{$hash} or fail('missing-page');spend($c,'pages',1);
    my $n=MercuryHistoryIndex::page($desc,$root,$objects->{$hash},$binding,{pages=>0,page_bytes=>0});$seen->{$hash}=1;
    for my $item(@{$n->{items}}){
        if($n->{height}){walk($c,$item,0,$binding,$objects,$want,$seen)}
        else{
            my($key,$hash)=@{$item}{qw(key value)};exists $objects->{$hash} or fail('missing-value');my $raw=$objects->{$hash};
            spend($c,'value_reads',1);entry($c,$key,$raw);
            length($raw)==$item->{bytes} && hash_bytes($c,$raw) eq $hash or fail('value-hash-size');
            exists($want->{$key}) or fail('source-keys-'.$binding->{domain});
            spend($c,'read_bytes',length($raw)+length($want->{$key}));$raw eq $want->{$key} or fail('source-value-'.$binding->{domain});
            delete $want->{$key};$seen->{$hash}=1;
        }
    }
}
sub audit {
    MercuryRosterFrontier::_canonical_runtime();
    @_==1 && exact($_[0],'binding raw kinds manifest snapshot objects limits') or fail('audit-arguments');
    my $a=$_[0];my $c=context($a,1);
    return run($c,sub {
        my $m=$a->{manifest};exact($m,'schema binding source cut projection canonical_source_sha256 roots') && integer($m->{schema}) && $m->{schema}==1 or fail('manifest');
        exact($a->{binding},'schema project_id collaboration_sha256') && $J->encode($a->{binding}) eq $J->encode($m->{binding}) or fail('expected-binding');
        my $s=$m->{source};exact($s,'kind sha256 bytes') && ($s->{kind}//'') eq 'team-json-v1' && integer($s->{bytes}) && $s->{bytes}==length($a->{raw}) or fail('source-snapshot');
        spend($c,'read_bytes',length($a->{raw})+length($a->{snapshot}));
        $a->{snapshot} eq $a->{raw} && ($s->{sha256}//'') eq hash_bytes($c,$a->{raw}) or fail('source-snapshot');
        my $d=derive($c,$a,$m->{cut});
        $J->encode($m->{projection}) eq $J->encode($d->{projection}) or fail('source-projection');
        ($m->{canonical_source_sha256}//'') eq $d->{canonical_source_sha256} or fail('source-canonical');
        exact($m->{roots},join(' ',@DOMAINS)) or fail('roots');my(%seen,%counts);
        for my $domain(@DOMAINS){my $want=$d->{maps}{$domain};$counts{$domain}=scalar(keys %$want);
            walk($c,$m->{roots}{$domain},1,{%{$a->{binding}},domain=>$domain},$a->{objects},$want,\%seen);
            !keys(%$want) or fail('source-keys-'.$domain);
        }
        scalar(keys %seen)==scalar(keys %{$a->{objects}}) or fail('extra-object');
        return {counts=>\%counts,stats=>$c->{stats},canonical_source_sha256=>$d->{canonical_source_sha256},team_view=>$d->{team_view},latest=>$d->{latest}};
    });
}
1;
