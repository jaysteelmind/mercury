# Refusal-only minimum project-format gate, with an explicit selected-identity
# wrapper. No root reading, action admission or migration. Call before default
# creation and again under the authority lock before effects. No new timer.
package MercuryProjectFormat;
use strict;
use warnings;
use File::Basename qw(dirname);
use File::Spec;
use Errno qw(ENOENT);
require(File::Spec->rel2abs(dirname(__FILE__)).'/project-record.pl');

sub fail { die "mercury project format: $_[0]\n" }
sub canonical_collab {
    my $path=eval {MercuryProjectRecord::canonical_directory($_[0])};
    !$@ or fail("collaboration path unavailable: $@");
    return $path;
}
sub inspect {
    my ($path)=@_;my @st=lstat($path);
    return \@st if @st;
    return undef if $! == ENOENT;
    fail('cannot inspect format path');
}
# Accept only the physical context bound at entry. Do not resolve aliases again:
# a subsequently substituted physical component must refuse at the locked check.
sub legacy_record {
    @_==1 && ref($_[0]) eq 'HASH' or fail('invalid format context');
    my $c=$_[0]; my ($collab,$id)=@{$c}{qw(collab project_id)};
    defined($id) && !ref($id) && length($id)>0 && length($id)<=200 && $id !~ /[\x00-\x20\x7f\/]/ or fail('invalid project identity');
    defined($collab) && !ref($collab) && length($collab)<=4096 && $collab =~ m{\A/} && $collab !~ /[\x00-\x1f\x7f]/ or fail('invalid collaboration path');
    my @parts=grep {length} split m{/},$collab;
    @parts && !grep {$_ eq '.' || $_ eq '..'} @parts or fail('invalid collaboration path');
    my $path='';
    for my $part(@parts){
        $path.='/'.$part;
        my $st=inspect($path);return undef unless $st;
        -d _ && !-l _ or fail('linked or invalid collaboration component');
    }
    my $state="$collab/state";
    if(inspect($state)){
        -d _ && !-l _ or fail('linked or invalid state directory');
        for my $name('authority-format.json','authority'){
            !inspect("$state/$name") or fail('legacy access unavailable: project requires a supported authority format');
        }
    }
    my $record=eval {MercuryProjectRecord::read_header("$collab/project.md",1)};
    !$@ or fail("record header unavailable: $@");
    !$record || !exists($record->{fields}{authority_format})
        or fail('legacy access unavailable: project declares an authority format');
    return $record;
}
sub assert_legacy { legacy_record(@_);return 1 }

# Explicit selected-authority check. Both predicates consume one fresh bounded
# header per check. Callers retain the physical context across the lock boundary.
sub assert_project {
    @_==1 && ref($_[0]) eq 'HASH' or fail('invalid project context');
    my $c=$_[0];my $env=$ENV{MERCURY_PROJECT_ID};
    my $id=MercuryProjectRecord::selected_id($c->{collab},$c->{project_id},$env,undef);
    my $record=legacy_record({collab=>$c->{collab},project_id=>$id});
    return MercuryProjectRecord::selected_id($c->{collab},$c->{project_id},$env,$record);
}
unless(caller){
    eval {
        @ARGV>=2 && @ARGV<=3 && $ARGV[0] eq 'project-id' or fail('usage: project-format.pl project-id PHYSICAL_COLLAB [ID]');
        print assert_project({collab=>$ARGV[1],project_id=>$ARGV[2]})."\n";
        1;
    } or do {print STDERR $@;exit 2};
}
1;
