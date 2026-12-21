# Typed ledger adapter over the fixed-layout storage primitive. Disconnected from
# runtime callers. Supplied model observations are not actual process or input proof.
package MercuryInputStore;
use strict;
use warnings;
use File::Basename qw(dirname);
require(dirname(__FILE__).'/input-file-store.pl');
sub fail {die "input-store: $_[0]\n"}
sub same {MercuryInputState::same(@_)}
sub context {MercuryInputFileStore::context($_[0],'ledger')}
sub validate_binding {context($_[0]);MercuryInputFileStore::validate_binding(@_)}
sub with_store {
    my ($outer,$deadline,$code)=@_;
    return MercuryInputFileStore::with_file('ledger',$outer,$deadline,\&MercuryInputState::validate,$code);
}
sub with_existing_store {
    my ($outer,$deadline,$code)=@_;
    return MercuryInputFileStore::with_existing_ledger($outer,$deadline,$code);
}
sub read_current {context($_[0]);MercuryInputFileStore::read_current(@_)}
sub stabilize {context($_[0]);MercuryInputFileStore::stabilize(@_)}
sub publish {context($_[0]);MercuryInputFileStore::publish(@_)}
sub initialize {
    my ($s,$v)=@_;context($s);validate_binding($s,$v);
    !read_current($s) or fail('input-ledger-already-exists');
    my $b={map {$_=>$v->{$_}} qw(project_id collaboration app)};
    my $scopes={map {$_=>$v->{seats}{$_}{scope}} qw(left right)};
    same($v,MercuryInputState::initialize($b,$scopes,$v->{seats}{left}{clock_id})) or fail('invalid-fresh-ledger');
    same(MercuryChange::identity($v->{app}{path}),$v->{app}) or fail('fresh-app-identity-changed');
    return publish($s,undef,$v);
}
sub apply_event {
    my ($s,$seat,$handle,$event)=@_;
    my $r=read_current($s);$r or fail('input-runtime-uninitialized');
    my $next=MercuryInputState::transition($r->{value},$seat,$handle,$event);
    return publish($s,$r->{identity},$next);
}
sub bind_runtime {
    my ($s,$request)=@_;
    my $r=read_current($s);$r or fail('input-runtime-uninitialized');
    my $next=MercuryInputState::bind_runtime($r->{value},$request);
    same(MercuryChange::identity($next->{app}{path}),$next->{app}) or fail('fresh-app-identity-changed');
    return publish($s,$r->{identity},$next);
}
1;
