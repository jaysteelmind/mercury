"""Archive meter maintenance barrier and enclosing decode-cache regressions.
The conservative source census is not a Perl parser or a complete call graph.
"""
from pathlib import Path
import ast,copy,json,os,re,resource,signal,subprocess,sys,tempfile
ROOT=Path(sys.argv[1]).resolve();HERE=Path(__file__).resolve().parent
passed=failed=0
def check(name,ok,detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+name,flush=True)
    else:failed+=1;print('FAIL '+name+' -- '+str(detail)[-1500:],flush=True)
def clean(s):return '\n'.join(x for x in s.splitlines() if not x.lstrip().startswith('#'))
def norm(s):return ''.join(s.split())
def census(s):
    s=clean(s)
    return dict(imports=sorted(norm(x) for x in re.findall(r'(?m)^\s*use\s+[^;]+;',s)),requires=sorted(norm(x) for x in re.findall(r'\brequire\s*[^;]+;',s)),
        captures=sorted(re.findall(r'\\&([A-Za-z_]\w*(?:::\w+)+)',s)),constructors=sorted(re.findall(r'([A-Z]\w*(?:::\w+)*)\s*->\s*new\b',s)),
        calls=sorted(re.findall(r'\b([A-Z]\w*(?:::\w+)+)\s*\(',s)))
def surface(sources,expected):
    errors=[]
    if expected.get('schema')!=1 or set(sources)!=set(expected['files']):return ['inventory']
    for name,source in sources.items():
        code=clean(source);flat=norm(code)
        if re.search(r'\b(?:encode_json|decode_json)\b|->\s*can\b',code):errors.append(name+': alternate JSON/alias API')
        actual=census(source)
        for field,want in expected['files'][name].items():
            if actual[field]!=want:errors.append(name+': changed '+field)
        for block in expected['evals'][name]:
            token=norm(block)
            if flat.count(token)!=1:errors.append(name+': changed approved eval')
            flat=flat.replace(token,'',1)
        # Count lexical tokens before removing whitespace: "return eval" must
        # not collapse into an unrecognizable "returneval" token.
        if len(re.findall(r'\beval\b',code))!=sum(len(re.findall(r'\beval\b',x)) for x in expected['evals'][name]):errors.append(name+': unreviewed eval')
        for fragment in expected['required'].get(name,[]):
            if norm(code).count(norm(fragment))!=1:errors.append(name+': missing uncached route')
    return errors

expected=json.loads((HERE/'roster-archive-meter-surface.json').read_text())
sources={name:(ROOT/'packaging'/name).read_text() for name in expected['files']}
check('meter-call-surface',not surface(sources,expected),surface(sources,expected))
control_sources=dict(sources)
control_sources['roster-archive.pl']=control_sources['roster-archive.pl'].replace('\\&MercuryChange::decode;','\\&MercuryChange::decode_uncached;')
if 'sub decode_uncached' not in control_sources['agent-change.pl']:
    control_sources['agent-change.pl']+='\n'+expected['required']['agent-change.pl'][0]+'\n'
check('surface-control-baseline',not surface(control_sources,expected),surface(control_sources,expected))
faults=[
    ('encode-function','roster-frontier.pl',lambda s:s+'\nsub guard_fault { JSON::PP::encode_json({}) }\n'),
    ('decode-function','team-model.pl',lambda s:s+'\nsub guard_fault { JSON::PP::decode_json("{}") }\n'),
    ('backend','roster-frontier.pl',lambda s:s.replace('use JSON::PP ();','use JSON::XS ();')),
    ('clone-alias','team-model.pl',lambda s:s.replace('use Storable ();','use Storable qw(dclone);')),
    ('captured-encoder','team-model.pl',lambda s:s+'\nmy $unmetered=\\&JSON::PP::encode;\n'),
    ('dynamic-encoder','team-model.pl',lambda s:s+'\nmy $unmetered=JSON::PP->can("encode");\n'),
    ('new-eval','roster-frontier.pl',lambda s:s.replace('sub same {$J->encode($_[0]) eq $J->encode($_[1])}','sub same {eval {$J->encode($_[0]) eq $J->encode($_[1])}}')),
    ('return-eval','roster-frontier.pl',lambda s:s.replace('sub copy {Storable::dclone($_[0])}','sub copy {return eval {Storable::dclone($_[0])}}')),
    ('string-eval','roster-frontier.pl',lambda s:s.replace('sub copy {Storable::dclone($_[0])}',"sub copy {return eval 'Storable::dclone($_[0])'}")),
    ('changed-decoder-eval','agent-change.pl',lambda s:s.replace('eval{$JSON->max_depth(64)->decode($raw)}','eval{$JSON->encode({});$JSON->max_depth(64)->decode($raw)}')),
    ('changed-existing-eval','input-transport.pl',lambda s:s.replace('eval {parse_state($raw)}','eval {$JSON->encode({});parse_state($raw)}')),
    ('require-dependency','team-model.pl',lambda s:s+'\nrequire("unreviewed-codec.pl");\n'),
    ('new-call','roster-archive.pl',lambda s:s+'\nsub guard_fault {MercuryChange::decode_scope(sub {1})}\n'),
    ('cached-route','roster-archive.pl',lambda s:s.replace('\\&MercuryChange::decode_uncached','\\&MercuryChange::decode')),
]
for name,file,change in faults:
    bad=dict(control_sources);bad[file]=change(bad[file]);check('surface-rejects-'+name,bad[file]!=control_sources[file] and bool(surface(bad,expected)))
comments={name:'# harmless maintenance comment\n\n'+source for name,source in control_sources.items()}
check('surface-allows-comment-only',not surface(comments,expected),surface(comments,expected))

PERL=r'''
use strict;use warnings;use JSON::PP ();use Storable ();use Scalar::Util qw(refaddr);
require "$ARGV[0]/packaging/roster-archive.pl";
my($k,$e)=MercuryRoster::kinds($ARGV[0]);die $e unless $k;my $j=JSON::PP->new->utf8->canonical;
my $x=$j->decode(do{local $/;<STDIN>});my($a,$b)=@{$x}{qw(build candidate)};
$a->{raw}=pack('H*',$a->{raw}{hex});$a->{kinds}=$k;
$b->{snapshot}=pack('H*',$b->{snapshot}{hex});$_=pack('H*',$_->{hex}) for values %{$b->{objects}};
my $audit={map {$_=>$a->{$_}} qw(binding raw kinds limits)};@{$audit}{qw(manifest snapshot objects)}=@{$b}{qw(manifest snapshot objects)};
my $decode=\&MercuryChange::_decode;my $freeze=\&Storable::freeze;my $thaw=\&Storable::thaw;
my($decoded,$frozen,$thawed)=(0,0,0);my @rows;my $seed='{"caller_cache":1}';
no warnings 'redefine';local *MercuryChange::_decode=sub{$decoded++;$decode->(@_)};
local *Storable::freeze=sub{$frozen++;$freeze->(@_)};local *Storable::thaw=sub{$thawed++;$thaw->(@_)};
my $available=MercuryChange->can('decode_uncached')?JSON::PP::true:JSON::PP::false;
for my $scope(qw(none existing nested)){
 my $body=sub{
  if($scope ne 'none'){
   MercuryChange::decode($seed);MercuryChange::decode($a->{raw});
   MercuryChange::decode($b->{objects}{$_->{hash}}) for values %{$b->{manifest}{roots}};
  }
  my $calls=sub{
   for my $op(qw(build audit build audit)){
    ($decoded,$frozen,$thawed)=(0,0,0);my $result=$op eq 'build'?MercuryRosterArchive::build($a):MercuryRosterArchive::audit($audit);
    push @rows,{scope=>$scope,op=>$op,decoded=>$decoded,frozen=>$frozen,thawed=>$thawed,stats=>$result->{stats},
      digest=>$op eq 'build'?$result->{manifest}{canonical_source_sha256}:$result->{canonical_source_sha256},
      raw_unchanged=>$op eq 'audit' || $result->{snapshot} eq $a->{raw}?JSON::PP::true:JSON::PP::false};
   }
  };
  $scope eq 'nested'?MercuryChange::decode_scope($calls):$calls->();
  if($scope ne 'none'){
   ($decoded,$frozen,$thawed)=(0,0,0);MercuryChange::decode($seed);
   push @rows,{scope=>$scope,op=>'caller-cache',decoded=>$decoded,frozen=>$frozen,thawed=>$thawed};
   my $bad={%$a,limits=>{%{$a->{limits}},emit_bytes=>0}};($decoded,$frozen,$thawed)=(0,0,0);my $error;
   eval{MercuryRosterArchive::build($bad);1} or $error="$@";
   push @rows,{scope=>$scope,op=>'failed-build',error=>$error,decoded=>$decoded,frozen=>$frozen,thawed=>$thawed};
   ($decoded,$frozen,$thawed)=(0,0,0);MercuryChange::decode($seed);
   push @rows,{scope=>$scope,op=>'caller-cache-after-failure',decoded=>$decoded,frozen=>$frozen,thawed=>$thawed};
  }
 };
 $scope eq 'none'?$body->():MercuryChange::fresh_decode_scope($body);
}
my @grammar;my($arity,$identity);
if($available){
 for my $raw('{}','{"a":1,"a":2}','{"x":','[]'){
  my($one,$two,$e1,$e2);eval{$one=MercuryChange::decode($raw);1} or $e1="$@";
  eval{$two=MercuryChange::decode_uncached($raw);1} or $e2="$@";
  push @grammar,{same=>defined($e1)?defined($e2) && $e1 eq $e2:$j->encode($one) eq $j->encode($two)};
 }
 my $before=$decoded;my $error;eval{MercuryChange::decode_uncached('{}',1);1} or $error="$@";
 $arity=defined($error) && $error=~/uncached-decode-arguments/ && $decoded==$before?JSON::PP::true:JSON::PP::false;
 my $sentinel=bless {},'UncachedDeadline';
 {local *MercuryChange::_decode=sub{die $sentinel};eval{MercuryChange::decode_uncached('{}');1};$identity=ref($@) && refaddr($@)==refaddr($sentinel)?JSON::PP::true:JSON::PP::false}
}
print $j->encode({available=>$available,rows=>\@rows,grammar=>\@grammar,arity=>$arity,identity=>$identity}),"\n";
'''

# Reuse only fixture definitions; never execute its test driver or live paths.
tree=ast.parse((HERE/'roster-archive.py').read_text())
definitions=[n for n in tree.body if isinstance(n,(ast.Import,ast.ImportFrom,ast.FunctionDef,ast.ClassDef,ast.Assign))]
helpers={};exec(compile(ast.Module(body=definitions,type_ignores=[]),'archive-fixture-helpers','exec'),helpers)
helpers['emit']=check
with tempfile.TemporaryDirectory(prefix='mr-archive-meter-') as td:
    host=helpers['Host']('0',td)
    try:
        roster=helpers['trace'](host.call('generate')['rosters'][0],4);team=helpers['team'](roster);args=helpers['arguments'](host,team,4,8)
        candidate=host.call('build',args)['result']
    finally:host.close()
    for mode in ['0','1']:
        env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',PERL_JSON_PP_USE_B=mode)
        child=subprocess.Popen(['perl','-e',PERL,str(ROOT)],env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True,
            preexec_fn=lambda:resource.setrlimit(resource.RLIMIT_AS,(536870912,536870912)))
        try:out,error=child.communicate(json.dumps(dict(build=args,candidate=candidate)),timeout=45)
        except subprocess.TimeoutExpired:os.killpg(child.pid,signal.SIGKILL);child.wait();raise
        check('meter-child-clean-'+mode,child.returncode==0 and not error,error)
        if child.returncode or error:continue
        data=json.loads(out);check('uncached-entry-'+mode,data['available'])
        baseline={}
        for i,row in enumerate(data['rows']):
            label=mode+'-'+row['scope']+'-'+str(i)
            if row['op'].startswith('caller-cache'):check('caller-cache-preserved-'+label,(row['decoded'],row['frozen'],row['thawed'])==(0,0,1),row);continue
            if row['op']=='failed-build':check('budget-failure-preserves-cache-'+label,'budget-emit_bytes' in row.get('error','') and row['frozen']==row['thawed']==0,row);continue
            want=1 if row['op']=='build' else 1+candidate['stats']['pages']
            check('fresh-parser-every-call-'+label,row['decoded']==want,row)
            check('no-hidden-serialization-'+label,row['frozen']==row['thawed']==0,row)
            check('source-result-preserved-'+label,row['raw_unchanged'] and row['digest']==candidate['manifest']['canonical_source_sha256'],row)
            baseline.setdefault(row['op'],row['stats'])
            check('scope-independent-accounting-'+label,row['stats']==baseline[row['op']],row)
        for i,row in enumerate(data['grammar']):check('uncached-shared-grammar-'+mode+'-'+str(i),row['same'],row)
        check('uncached-arity-before-parse-'+mode,data['arity']);check('uncached-exception-identity-'+mode,data['identity'])
print(f'{passed} passed, {failed} failed',flush=True)
raise SystemExit(1 if failed else 0)
