"""Shared JSON decoding, ephemeral reuse and compact canonical roster fixtures."""
import copy, fcntl, json, os, subprocess, sys, tempfile
from pathlib import Path
sys.dont_write_bytecode = True
from input_authority import authority_fixture
ROOT = Path(sys.argv[1]).resolve()
passed = failed = 0
DRIVER = r'''
use strict;use warnings;use JSON::PP;use Time::HiRes qw(alarm clock_gettime CLOCK_MONOTONIC);
require "$ARGV[0]/packaging/input-execution.pl";
my $j=JSON::PP->new->utf8->canonical;my $a=$j->decode(do{local $/;<STDIN>});my $out;
eval {
 my $op=$a->{op};my $raw=pack('H*',$a->{hex}//'');my $start=clock_gettime(CLOCK_MONOTONIC);
 local $SIG{ALRM}=sub {die "fixture-deadline\n"};alarm(3);
 if($op eq 'decode') {my $v=MercuryChange::decode($raw);$out={canonical_hex=>unpack('H*',$j->encode($v))}}
 elsif($op eq 'dense') {my $v=MercuryChange::decode($raw);$out={rows=>scalar(@{$v->{history}})}}
 else {
  my $calls=0;my $decode=\&MercuryChange::_decode;
  {no warnings 'redefine';*MercuryChange::_decode=sub {$calls++;return $decode->(@_)}}
  my $expected=$j->encode(MercuryChange::decode($raw));$calls=0;
  my $body=sub {
   my $first=MercuryChange::decode($raw);my $one=$j->encode($first);
   $first->{number}='7';$first->{nested}[0]{value}='changed' if ref($first->{nested}) eq 'ARRAY';
   my $second=MercuryChange::decode($raw);my $two=$j->encode($second);
   die 'cache changes scalar flags or aliases returned values' unless $one eq $expected && $two eq $expected;
   if(exists($second->{flag})) {die 'boolean type changed' unless ref($second->{flag}) eq 'JSON::PP::Boolean'}
   if(exists($second->{number}) && exists($second->{string})) {
    die 'number/string checks changed' unless MercuryInput::integer($second->{number},0,100) && !MercuryInput::string($second->{number}) && MercuryInput::string($second->{string});
   }
   return $two;
  };
  if($op eq 'reuse') {$out={bytes=>MercuryChange::decode_scope($body),calls=>$calls}}
  elsif($op eq 'nested') {MercuryChange::decode_scope(sub {$body->();MercuryChange::decode_scope($body)});$out={calls=>$calls}}
  elsif($op eq 'fresh') {MercuryChange::decode_scope(sub {$body->();MercuryChange::fresh_decode_scope($body);$body->()});$out={calls=>$calls}}
  elsif($op eq 'wide') {utf8::upgrade($raw);MercuryChange::decode_scope($body);$out={calls=>$calls}}
  elsif($op eq 'cleanup') {
   eval {MercuryChange::decode_scope(sub {$body->();die "expected-scope-exit\n"})};die 'scope lost exception' unless $@ eq "expected-scope-exit\n";
   $body->();my $outside=$calls;MercuryChange::decode_scope($body);$out={outside=>$outside,calls=>$calls};
  }elsif($op eq 'fork') {
   MercuryChange::decode_scope(sub {
    $body->();pipe(my $read,my $write) or die $!;my $pid=fork();defined($pid) or die $!;
    if(!$pid) {close($read);$body->();print $write $calls;close($write);POSIX::_exit(0)}
    close($write);my $child=do{local $/;<$read>};close($read);waitpid($pid,0);die 'child failed' if $?;$out={parent=>$calls,child=>0+$child};
   });
  }elsif($op eq 'collision') {
   no warnings 'redefine';local *MercuryChange::sha256_hex=sub {'a'x64};
   MercuryChange::decode_scope(sub {$body->();my $v=MercuryChange::decode('{"different":true}');die 'digest-only reuse' unless $v->{different};$body->()});$out={calls=>$calls};
  }elsif($op eq 'entries' || $op eq 'bytes' || $op eq 'bypass') {
   my $count=$op eq 'entries'?20:$op eq 'bytes'?8:1;my $size=$op eq 'entries'?0:$op eq 'bytes'?800000:4500000;
   alarm(15);my @raw=map {$j->encode({id=>$_,body=>'x'x$size})} 1..$count;
   MercuryChange::decode_scope(sub {MercuryChange::decode($_) for @raw;MercuryChange::decode($raw[0])});$out={calls=>$calls};
  }elsif($op eq 'invalid') {
   MercuryChange::decode_scope(sub {for(1..2) {eval {MercuryChange::decode('{"a":1,"\\u0061":2}')};die 'duplicate cached' unless $@ =~ /duplicate journal JSON key/}});$out={calls=>$calls};
  }elsif($op eq 'contexts') {
   my @v=MercuryChange::decode_scope(sub {return (1,2,3)});my $v=MercuryChange::decode_scope(sub {return wantarray?'list':'scalar'});
   my $ok=0;for my $arg(undef,{},'callback') {eval {MercuryChange::decode_scope($arg)};$ok++ if $@ =~ /invalid-decode-scope/}
   $out={list=>\@v,scalar=>$v,invalid=>$ok};
  }else {die 'unknown operation'}
 }
 $out->{elapsed}=clock_gettime(CLOCK_MONOTONIC)-$start;alarm(0);1;
} or $out={error=>"$@"};alarm(0);print $j->encode($out);
'''

def check(name, ok, detail=''):
    global passed, failed
    if ok: passed += 1; print('PASS '+name, flush=True)
    else: failed += 1; print('FAIL '+name+' '+str(detail)[-900:], flush=True)

with tempfile.TemporaryDirectory(prefix='mercury-input-cost-') as td:
    h=Path(td);env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'))
    def call(op, raw):
        raw=raw.encode() if isinstance(raw,str) else raw
        r=subprocess.run(['perl','-e',DRIVER,str(ROOT)],input=json.dumps(dict(op=op,hex=raw.hex())),env=env,text=True,capture_output=True,timeout=20)
        return json.loads(r.stdout) if r.returncode==0 else dict(error=r.stderr)
    valid=['{}','{"a":"colon: value", "b": ["x", {"a":1}], "empty":{}}',
           '{"a\\\"b":1,"a\\\\b":2,"é":3,"different":true}',
           '{"number":7,"string":"7","flag":true,"off":false,"none":null,"nested":[{"value":7}]}',
           '{"a" \r\n\t : 1,"arr":[{"a":2},{"a":3}]}',
           '{"a":'+('['*60)+'0'+(']'*60)+'}']
    for n, raw in enumerate(valid):
        r=call('decode',raw);check('decoder-valid-'+str(n),'canonical_hex' in r and json.loads(bytes.fromhex(r['canonical_hex']))==json.loads(raw),r)
    for n, raw in enumerate(['{"a":1,"a":2}','{"a":1,"\\u0061":2}','{"é":1,"\\u00e9":2}',
            '{"a":[{"nested":1,"nested":2}]}','{"a\\\"b":1,"a\\u0022b":2}']):
        r=call('decode',raw);check('decoder-duplicate-'+str(n),'duplicate journal JSON key' in r.get('error',''),r)
    for n, raw in enumerate(['[]','null','{"a":1,}','{"a":NaN}','{"a":01}','{"a" 1}','{"a":1} extra',
            '{"a":'+('['*70)+'0'+(']'*70)+'}',b'{"bad":"\xff"}']):
        r=call('decode',raw);check('decoder-invalid-'+str(n),'invalid journal JSON object' in r.get('error',''),r)
    entry=dict(revision=2,author='operator',action='set',phase='formed',lead='codex',reviewer='claude-code',work_mode='dual',active_agent='unassigned')
    dense=json.dumps(dict(history=[entry]*11000),separators=(',',':'))
    r=call('dense',dense);check('structured-history-decodes-within-original-budget',r.get('rows')==11000,r)
    if '--scanner' not in sys.argv:
        # Different schemas all traverse the same pure decoder before their models.
        for kind in ['team','workflow','input-state','input-queue','agent-change','change-origin','shutdown','exit-preemption','roster-provisional','roster-helper']:
            raw=json.dumps(dict(record=kind,number=7,string='7',flag=True,nested=[dict(value=7)],started=3706280.02447671,deadline=3706290.02447671,negative=-7,zero=0,small=0.00012345,negative_float=-4.125,unicode='é🙂'))
            r=call('reuse',raw);check('cache-hit-miss-types-'+kind,r.get('calls')==1,r)
        raw=valid[3]
        for op, expected in [('nested',dict(calls=1)),('fresh',dict(calls=2)),('wide',dict(calls=2)),('cleanup',dict(outside=3,calls=4)),('fork',dict(parent=1,child=3)),('collision',dict(calls=3)),('entries',dict(calls=21)),('bytes',dict(calls=9)),('bypass',dict(calls=2)),('invalid',dict(calls=2)),('contexts',dict(list=[1,2,3],scalar='scalar',invalid=3))]:
            r=call(op,raw);check('decode-scope-'+op,all(r.get(k)==v for k,v in expected.items()),r)
        c=h/'fixture';(c/'state/live').mkdir(parents=True);authority_fixture(c)
        team=c/'state/team.json';v=json.loads(team.read_text());v['roster']['launches']=[f'l-prior-{i}' for i in range(6000)]+['l-one'];team.write_text(json.dumps(v))
        def roster(*args):return subprocess.run(['perl',str(ROOT/'packaging/team.pl'),str(c),'fixture',*args],env=env,capture_output=True,text=True,timeout=3)
        before={str(f.relative_to(c)):f.read_bytes() for f in c.rglob('*') if f.is_file()}
        old=roster('roster-peek');compact=roster('roster-peek','--compact')
        check('compact-full-roster',old.returncode==compact.returncode==0 and json.loads(old.stdout)==json.loads(compact.stdout) and len(compact.stdout)>65536 and '\n' not in compact.stdout,(old.stderr,compact.stderr))
        check('default-roster-bytes-preserved',roster('roster-peek').stdout==old.stdout)
        check('compact-roster-read-only',before=={str(f.relative_to(c)):f.read_bytes() for f in c.rglob('*') if f.is_file()})
        check('compact-rejected-on-other-command',roster('status','--compact').returncode!=0)
        lock=c/'state/team.lock';lock.touch(mode=0o600)
        with lock.open('r+') as f:
            fcntl.flock(f,fcntl.LOCK_EX);r=roster('roster-peek','--compact');check('compact-peek-does-not-wait-on-team',r.returncode==0,r.stderr)
        (c/'state/roster.provisional.json').write_text('{}');r=roster('roster-peek','--compact')
        check('compact-provisional-refuses-without-repair',r.returncode!=0 and 'pending' in r.stderr and (c/'state/roster.provisional.json').read_text()=='{}',r.stderr)
        (c/'state/roster.provisional.json').unlink();v['roster']['receipts']=[{}];team.write_text(json.dumps(v));r=roster('roster-peek','--compact')
        check('compact-validates-entire-roster',r.returncode!=0 and 'receipt' in r.stderr,r.stderr)
        project=c/'project.md';project.write_text(project.read_text().replace('state: ready','state: provisional'))
        old=roster('roster-peek');compact=roster('roster-peek','--compact')
        check('compact-provisional-format',old.returncode==compact.returncode==0 and json.loads(old.stdout)==json.loads(compact.stdout) and '\n' not in compact.stdout,(old.stderr,compact.stderr))
print(f'{passed} passed; {failed} failed')
raise SystemExit(bool(failed))
