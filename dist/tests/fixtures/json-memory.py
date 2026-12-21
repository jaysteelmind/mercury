"""JSON scanner semantics and isolated process memory regression; no live bindings."""
import base64,hashlib,json,os,random,resource,subprocess,sys,tempfile
from pathlib import Path
sys.dont_write_bytecode=True
ROOT=Path(sys.argv[1]).resolve()
CAP=256*1024*1024
passed=failed=0
def check(name,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+name,flush=True)
 else:failed+=1;print('FAIL '+name+' '+str(detail)[-1200:],flush=True)

# Frozen pre-index scanner: a compatibility oracle, never a production decoder.
REFERENCE = 'sub reference_decode {\n    my ($raw)=@_;\n    my $v=eval{$JSON->max_depth(64)->decode($raw)};\n    !$@ && ref($v) eq \'HASH\' or MercuryChange::fail(\'invalid journal JSON object\');\n    # JSON::PP keeps the last duplicate key. After its grammar validation, scan the\n    # same token stream to reject duplicates, including escaped spellings and nesting.\n    my @stack;\n    while($raw =~ /\\G\\s*("(?:\\\\.|[^"\\\\])*"|[{}\\[\\]:,]|[^{}\\[\\]:,"\\s]+)/gcs){\n        my $t=$1;\n        if($t eq \'{\'){push @stack,{}}\n        elsif($t eq \'[\'){push @stack,undef}\n        elsif($t eq \'}\' || $t eq \']\'){pop @stack}\n        elsif(substr($t,0,1) eq \'"\' && $raw =~ /\\G(?=\\s*:)/gc){\n            my $key=$JSON->decode($t);my $seen=$stack[-1];\n            ref($seen) eq \'HASH\' && !exists($seen->{$key}) or MercuryChange::fail(\'duplicate journal JSON key\');\n            $seen->{$key}=1;\n        }\n    }\n    return $v;\n}\n'
REFERENCE_SHA256 = 'cde9510d63fec5c2a7768f659424dd0c003ed90a9b01ac3854ca5489155ce3c2'

DRIVER=r"""
use strict;use warnings;use JSON::PP ();use MIME::Base64 qw(decode_base64);
use Digest::SHA qw(sha256_hex);use IO::Handle ();
require "$ARGV[0]/packaging/agent-change.pl";
my $JSON=JSON::PP->new->utf8->canonical->pretty;
my $j=JSON::PP->new->utf8->canonical;STDOUT->autoflush(1);
"""+REFERENCE+r"""
sub outcome {
 my ($body)=@_;my ($v,$e);eval {$v=$body->();1} or $e=$@;
 return defined($e)?{error=>"$e"}:{sha256=>sha256_hex($j->encode($v))};
}
if(($ARGV[1]//'') eq 'memory') {
 open(my $limits,'<','/proc/self/limits') or die "JSON_MEMORY_LIMIT_NOT_ESTABLISHED: cannot inspect kernel limit\n";
 my $text=do{local $/;<$limits>};close($limits);
 my ($soft,$hard)=$text=~/^Max address space\s+(\d+)\s+(\d+)\s+bytes\s*$/m;
 defined($soft) && $soft==268435456 && $hard==268435456
  or die "JSON_MEMORY_LIMIT_NOT_ESTABLISHED: unexpected kernel limit\n";
 print $j->encode({event=>'loaded',limit_bytes=>0+$soft,hard_limit_bytes=>0+$hard})."\n";
 open(my $f,'<:raw',$ARGV[3]) or die $!;my $raw=do{local $/;<$f>};close($f);
 my $v=$ARGV[2] eq 'reference'?reference_decode($raw):MercuryChange::decode($raw);
 my $shape=$ARGV[4];my $summary;
 if($shape eq 'long-key') {
  my @keys=keys %$v;@keys==1 && $v->{$keys[0]}==0 or die 'wrong decoded key';
  $summary={key_sha256=>sha256_hex($keys[0]),bytes=>length($keys[0]),value=>0};
 }elsif($shape eq 'numbers' || $shape eq 'objects') {
  my $values=$v->{values};ref($values) eq 'ARRAY' or die 'wrong decoded array';
  for(@$values) {
   if($shape eq 'objects'){ref($_) eq 'HASH' && !keys(%$_) or die 'wrong decoded object'}
   else {defined($_) && !ref($_) && $_==0 or die 'wrong decoded number'}
  }
  $summary={elements=>scalar(@$values),kind=>$shape};
 }else {
  defined($v->{padding}) && !ref($v->{padding}) or die 'wrong decoded string';
  $summary={value_sha256=>sha256_hex($v->{padding}),bytes=>length($v->{padding})};
 }
 print $j->encode({event=>'decoded',summary=>$summary})."\n";
}else {
 print $j->encode({event=>'loaded'})."\n";
 while(my $line=<STDIN>) {
  my $c=$j->decode($line);my $raw=decode_base64($c->{raw});my $hit_equal=1;
  my $reference=outcome(sub {reference_decode($raw)});
  my $direct=outcome(sub {MercuryChange::decode($raw)});
  my $scoped=outcome(sub {MercuryChange::fresh_decode_scope(sub {
   my $first=MercuryChange::decode($raw);my $again=MercuryChange::decode($raw);
   $hit_equal=0 unless $j->encode($first) eq $j->encode($again);return $again;
  })});
  print $j->encode({name=>$c->{name},reference=>$reference,direct=>$direct,scoped=>$scoped,hit_equal=>$hit_equal})."\n";
 }
}
"""

cases=[]
def add(name,raw,expected):
 if isinstance(raw,str):raw=raw.encode()
 cases.append(dict(name=name,raw=base64.b64encode(raw).decode(),expected=expected))
add('empty','{}','valid')
add('scalars',r'{"s":"x", "n":null,"t":true,"f":false,"i":123,"nv":1.25,"e":1e-4,"neg":-0.0}', 'valid')
add('same-key-different-object','{"a":{"x":1},"b":{"x":2},"c":[{"x":3},{"x":4}]}','valid')
add('empty-keys','{"":{"":1},"a":[{"":2}]}','valid')
add('long-space','{'+(' '*65536)+'"a":1'+(' '*65536)+'}','valid')
for n in range(17):
 s='\\'*n+'"'+'\\'*n
 raw=json.dumps({s:[s,{s:s},'trailing quote"'], 'other':'ok'},ensure_ascii=True)
 add('slash-parity-'+str(n),raw,'valid')
 dup='{'+json.dumps(s)+':1,'+json.dumps(s)+':2}'
 add('slash-duplicate-'+str(n),dup,'duplicate')
for n in [1,2,7,31,60]:
 raw='{"a":'*n+'0'+'}'*n
 add('depth-'+str(n),raw,'valid')
add('empty-key-duplicate','{"":0,"":1}','duplicate')
for name,raw in [('escaped',r'{"a":1,"\u0061":2}'),('surrogate',r'{"\ud83d\ude00":1,"😀":2}'),('newline',r'{"\n":1,"\u000a":2}'),('slash',r'{"/":1,"\/":2}'),('nested',r'{"a":[{"x":1,"x":2}]}'),('deep',r'{"a":{"b":{"c":0,"c":1}}}')]:
 add('duplicate-'+name,raw,'duplicate')
for name,raw in [('array','[]'),('null','null'),('truncated','{"a":"x'),('trailing','{"a":1} garbage'),('bad-escape',r'{"a":"\z"}'),('colon','{"a" 1}'),('control',b'{"a":"\x01"}'),('utf8',b'{"a":"\xff"}'),('depth','{"a":'*65+'0'+'}'*65)]:
 add('invalid-'+name,raw,'invalid')
add('duplicate-after-long-value','{\"padding\":'+json.dumps('x'*65536)+',\"a\":1,\"a\":2}', 'duplicate')
add('duplicate-after-escaped-value','{\"padding\":'+json.dumps('\\\"'*8192)+',\"a\":1,\"\\u0061\":2}', 'duplicate')
add('later-sibling-duplicate','{\"a\":{\"x\":1},\"b\":[{\"y\":2},{\"z\":3,\"z\":4}]}', 'duplicate')
add('later-nested-same-key','{\"a\":{\"x\":1},\"b\":[{\"x\":2},{\"x\":3}]}', 'valid')
rng=random.Random(20261213)
alphabet='ab{}[],:"\\\n\t/éΩ😀'
def value(depth):
 if not depth:return rng.choice([None,True,False,0,1,-19,1.5,''.join(rng.choices(alphabet,k=rng.randrange(40)))])
 if rng.randrange(2):return [value(depth-1) for _ in range(rng.randrange(8))]
 return {''.join(rng.choices(alphabet,k=rng.randrange(12))):value(depth-1) for _ in range(rng.randrange(8))}
for n in range(120):add('generated-'+str(n),json.dumps({'value':value(3)},ensure_ascii=bool(n%2)),'valid')


# Generate JSON text directly so duplicate keys survive construction. The
# independent Python pairs hook determines the expected duplicate classification.
def expected(raw):
 def pairs(items):
  seen=set()
  for key,_ in items:
   if key in seen:raise ValueError('duplicate')
   seen.add(key)
  return dict(items)
 try:json.loads(raw,object_pairs_hook=pairs);return 'valid'
 except ValueError as e:
  assert str(e)=='duplicate',e
  return 'duplicate'

hand_count=len(cases)
for seed in [1729,104729,20261213]:
 gen=random.Random(seed)
 def encoded_key(key):return json.dumps(key,ensure_ascii=bool(gen.randrange(2)))
 def value_text(depth):
  kind=gen.randrange(4) if depth else 0
  if kind==0:return json.dumps(gen.choice([None,True,False,-1,0,7,1.25,'', 'a"\\{}[],:é😀', '\\'*gen.randrange(9)+'"']),ensure_ascii=bool(gen.randrange(2)))
  if kind==1:return '['+','.join(value_text(depth-1) for _ in range(gen.randrange(5)))+']'
  pairs=[];keys=[]
  for _ in range(gen.randrange(6)):
   key=gen.choice(['a','plain','', '"', '\\', 'é', '😀', ''.join(gen.choices('abc{}[],:"\\',k=8))])
   keys.append(key);pairs.append(encoded_key(key)+':'+value_text(depth-1))
  if keys and gen.randrange(5)==0:pairs.append(encoded_key(gen.choice(keys))+':'+value_text(depth-1))
  return '{'+','.join(pairs)+'}'
 for n in range(3000):
  raw='{"root":'+value_text(4)+'}'
  add('seed-'+str(seed)+'-'+str(n),raw,expected(raw))

def restricted_child():
 try:
  resource.setrlimit(resource.RLIMIT_AS,(CAP,CAP))
  if resource.getrlimit(resource.RLIMIT_AS)!=(CAP,CAP):raise RuntimeError('readback mismatch')
 except Exception as e:
  os.write(2,('JSON_MEMORY_LIMIT_NOT_ESTABLISHED: '+str(e)+'\n').encode());os._exit(125)

check('frozen-reference-integrity',hashlib.sha256(REFERENCE.encode()).hexdigest()==REFERENCE_SHA256)
with tempfile.TemporaryDirectory(prefix='mercury-json-memory-') as td:
 env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'))
 driver=Path(td)/'driver.pl';driver.write_text(DRIVER)
 if '--memory-only' not in sys.argv:
  r=subprocess.run(['perl',str(driver),str(ROOT)],input=''.join(json.dumps(c)+'\n' for c in cases),env=env,capture_output=True,text=True,timeout=180)
  rows=[]
  try:rows=[json.loads(line) for line in r.stdout.splitlines()]
  except ValueError:pass
  loaded=r.returncode==0 and not r.stderr and len(rows)==len(cases)+1 and rows[0]==dict(event='loaded')
  check('differential-module-and-stream',loaded,(r.returncode,r.stderr,len(rows)))
  if loaded:
   outcomes=[]
   for c,row in zip(cases,rows[1:]):
    result=row['reference']
    expected_ok=('sha256' in result if c['expected']=='valid' else result==dict(error='agent change: '+('duplicate journal JSON key' if c['expected']=='duplicate' else 'invalid journal JSON object')+'\n'))
    ok=expected_ok and row['name']==c['name'] and row['direct']==result and row['scoped']==result and row['hit_equal']==1
    outcomes.append((ok,c['name'],row))
   for ok,name,row in outcomes[:hand_count]:check('parity-'+name,ok,row)
   for i,seed in enumerate([1729,104729,20261213]):
    group=outcomes[hand_count+3000*i:hand_count+3000*(i+1)]
    bad=[x for x in group if not x[0]]
    check('randomized-reference-seed-'+str(seed),len(group)==3000 and not bad,bad[:1])
 if '--differential-only' not in sys.argv:
  if not hasattr(resource,'RLIMIT_AS') or not Path('/proc/self/limits').is_file():
   check('JSON_MEMORY_LIMIT_NOT_ESTABLISHED',False,'RLIMIT_AS and kernel limit readback required')
  else:
   size=2097152
   shapes={
    'plain':b'{"padding":"'+b'a'*(size-14)+b'"}',
    'escaped-quote':b'{"padding":"'+b'\\"'*((size-14)//2)+b'"}',
    'backslashes':b'{"padding":"'+b'\\\\'*((size-14)//2)+b'"}',
    'long-key':b'{"'+b'a'*(size-7)+b'":0}',
    'numbers':b'{"values":['+b'0,'*((size-14)//2)+b'0]}',
    'objects':b'{"values":['+b'{},'*((size-15)//3)+b'{}]}',
   }
   for label,raw in shapes.items():
    f=Path(td)/'input.json';f.write_bytes(raw)
    value=json.loads(raw)
    if label=='long-key':
     key=next(iter(value));want=dict(key_sha256=hashlib.sha256(key.encode()).hexdigest(),bytes=len(key),value=0)
    elif label in ['numbers','objects']:want=dict(elements=len(value['values']),kind=label)
    else:want=dict(value_sha256=hashlib.sha256(value['padding'].encode()).hexdigest(),bytes=len(value['padding']))
    # The timeout only stops a hung test. No performance assertion is made.
    r=subprocess.run(['perl',str(driver),str(ROOT),'memory','current',str(f),label],env=env,capture_output=True,text=True,timeout=30,preexec_fn=restricted_child)
    rows=[]
    try:rows=[json.loads(line) for line in r.stdout.splitlines()]
    except ValueError:pass
    ready=dict(event='loaded',limit_bytes=CAP,hard_limit_bytes=CAP)
    check('bounded-memory-'+label,r.returncode==0 and not r.stderr and rows==[ready,dict(event='decoded',summary=want)],(r.returncode,rows,r.stderr))
    if label in ['plain','escaped-quote']:
     r=subprocess.run(['perl',str(driver),str(ROOT),'memory','reference',str(f),label],env=env,capture_output=True,text=True,timeout=30,preexec_fn=restricted_child)
     rows=[]
     try:rows=[json.loads(line) for line in r.stdout.splitlines()]
     except ValueError:pass
     check('old-scanner-memory-control-'+label,r.returncode!=0 and rows==[ready] and 'Out of memory' in r.stderr,(r.returncode,rows,r.stderr))
print(f'{passed} passed; {failed} failed')
raise SystemExit(bool(failed))
