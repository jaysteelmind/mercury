"""Pure exact-team archive builder/auditor. Disposable source oracles, no storage."""
import copy,hashlib,json,os,resource,select,signal,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve()
passed=failed=0
DOMAINS=['launches','reservations','publications','first-changes','active-tuples']
BINDING=dict(schema=1,project_id='fixture-project',collaboration_sha256=hashlib.sha256(b'isolated archive fixture').hexdigest())
COMMON=BINDING

def emit(name,ok,detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+name,flush=True)
    else:failed+=1;print('FAIL '+name+' -- '+str(detail)[-1000:],flush=True)

def enc(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()

def sha(x):return hashlib.sha256(x).hexdigest()

def ident(x):return str(x)

def reference(roster,lc,rc):
    rows=roster['receipts'][:rc];launches=roster['launches'][:lc]
    active={};burned={'left':0,'right':0};changes={};obligations={};previous=0;last=None
    for x in rows:
        cid=ident(x['change_id']);seat=x['seat'];key=ident(x['launch_id'])+'/'+seat
        for field,candidate in [('base_tuple',False),('target_tuple',x['type']=='reservation')]:
            t=x[field];pair=(t['participant'],t['kind']);obligations[pair]=obligations.get(pair,True) and candidate
        if x['type']=='reservation':
            changes.setdefault(cid,copy.deepcopy(x));burned[seat]=int(x['target_tuple']['incarnation']);last=x['change_id']
            active[key]=copy.deepcopy(x['base_tuple'])
        else:active[key]=copy.deepcopy(x['target_tuple'])
        previous=int(x['result_revision'])
    boundary=launches[-1] if launches else None
    summary=dict(schema=2,launch_count=lc,receipt_count=rc,change_count=len(changes),binding=copy.deepcopy(roster['binding']),
        since_in_prefix=ident(roster['binding']['since_launch']) in {ident(v) for v in launches},boundary_launch=boundary,
        active={seat:active.get(ident(boundary)+'/'+seat) if boundary is not None else None for seat in ['left','right']},
        burned=burned,previous=previous,last_change=last,first_last_change=changes.get(ident(last)) if last is not None else None,
        last_receipt=copy.deepcopy(rows[-1]) if rows else None,
        obligations=[dict(participant=a,kind=b,candidate=v) for (a,b),v in sorted(obligations.items())])
    return dict(summary=summary,launch_keys=sorted(map(ident,launches)),change_keys=sorted(changes))

def canonical_source(source):
    r=copy.deepcopy(source)
    def tup(t):t['incarnation']=int(t['incarnation'])
    r['schema']=1;r['roster_revision']=int(r['roster_revision'])
    r['launch_id']=ident(r['launch_id']);r['launches']=list(map(ident,r['launches']))
    r['binding']['since_launch']=ident(r['binding']['since_launch'])
    r['binding']['since_roster_revision']=int(r['binding']['since_roster_revision'])
    for seat in ['left','right']:tup(r['seats'][seat]);r['next_incarnation'][seat]=int(r['next_incarnation'][seat])
    for row in r['receipts']:
        for field in ['change_id','launch_id']:row[field]=ident(row[field])
        for field in ['base_revision','result_revision']:row[field]=int(row[field])
        tup(row['base_tuple']);tup(row['target_tuple'])
    return r

def projection(r,lc,rc):
    n=canonical_source(r);expected=reference(n,lc,rc)
    expected['head']={k:copy.deepcopy(n[k]) for k in ['roster_revision','seats','known','next_incarnation','launch_id','binding']}
    expected['tail']=dict(launches=copy.deepcopy(n['launches'][lc:]),receipts=copy.deepcopy(n['receipts'][rc:]))
    return expected

def candidates(rosters):
    selected=rosters[::7]+[rosters[-1]]
    # Compare complete legacy semantics and source-preserving cuts across
    # numeric/string flag mixtures, independently in each JSON encoder mode.
    for case,original in enumerate(selected):
        for variant in ['original','head-incarnations','receipt-incarnations','all-incarnations',
                        'alternating-incarnations','receipt-revisions','all-integers','zero-padded-target',
                        'numeric-launches','mixed-launch-types','numeric-changes','mixed-change-types']:
            candidate=copy.deepcopy(original);label=f'{case}-{variant}'
            if variant in ['head-incarnations','all-incarnations','all-integers']:
                for seat in ['left','right']:candidate['seats'][seat]['incarnation']=str(candidate['seats'][seat]['incarnation'])
            if variant=='all-integers':
                candidate['roster_revision']=str(candidate['roster_revision'])
                candidate['binding']['since_roster_revision']=str(candidate['binding']['since_roster_revision'])
                for seat in ['left','right']:candidate['next_incarnation'][seat]=str(candidate['next_incarnation'][seat])
            for index,row in enumerate(candidate['receipts']):
                for n,field in enumerate(['base_tuple','target_tuple']):
                    if variant in ['receipt-incarnations','all-incarnations','all-integers'] or variant=='alternating-incarnations' and (index+n)%2:
                        row[field]['incarnation']=str(row[field]['incarnation'])
                if variant in ['receipt-revisions','all-integers']:
                    for field in ['base_revision','result_revision']:row[field]=str(row[field])
            if variant=='zero-padded-target' and candidate['receipts']:
                candidate['receipts'][0]['target_tuple']['incarnation']='0'+str(candidate['receipts'][0]['target_tuple']['incarnation'])
            if variant in ['numeric-launches','mixed-launch-types']:
                ids={ident(v):i+123 for i,v in enumerate(candidate['launches'])}
                candidate['launches']=[ids[ident(v)] for v in candidate['launches']]
                candidate['launch_id']=ids[ident(candidate['launch_id'])]
                candidate['binding']['since_launch']=ids[ident(candidate['binding']['since_launch'])]
                for index,row in enumerate(candidate['receipts']):
                    value=ids[ident(row['launch_id'])]
                    row['launch_id']=str(value) if variant=='mixed-launch-types' and index%2 else value
            if variant in ['numeric-changes','mixed-change-types']:
                ids={}
                for index,row in enumerate(candidate['receipts']):
                    value=ids.setdefault(ident(row['change_id']),len(ids)+1)
                    row['change_id']=str(value) if variant=='mixed-change-types' and index%2 else value
                    row['attempt_id']=f"{value}/{row['seat']}/{row['target_tuple']['incarnation']}"
            yield label,candidate

def trace(base,n,long_ids=False):
    r=copy.deepcopy(base);r['receipts']=[]
    def launch(i):return (f'l{i:04d}-'+'x'*122) if long_ids else f'l{i:04d}'
    r['launches']=[launch(0)];r['launch_id']=launch(0);r['binding']['since_launch']=launch(0)
    if long_ids:r['next_incarnation']['right']=9007199254740000
    for i in range(n):
        cid=(f'c{i:04d}-'+'y'*122) if long_ids else f'c{i:04d}'
        kind='antigravity' if r['seats']['right']['kind']=='codex' else 'codex';number=r['next_incarnation']['right']
        target=dict(participant=kind,kind=kind,incarnation=number);revision=r['roster_revision']
        row=dict(type='reservation',change_id=cid,attempt_id=f'{cid}/right/{number}',attempt_kind='initial',launch_id=r['launch_id'],seat='right',
            base_revision=revision,result_revision=revision+1,base_tuple=copy.deepcopy(r['seats']['right']),target_tuple=target)
        pub={**copy.deepcopy(row),'type':'publication','base_revision':revision+1,'result_revision':revision+2}
        r['receipts'] += [row,pub];r['roster_revision']+=2;r['seats']['right']=copy.deepcopy(target);r['next_incarnation']['right']+=1
        if not any(x['participant']==kind for x in r['known']):r['known'].append(dict(participant=kind,kind=kind))
        if i<n-1:
            r['launch_id']=launch(i+1);r['launches'].append(r['launch_id']);r['roster_revision']+=1
            for seat in ['left','right']:r['seats'][seat]['incarnation']=r['next_incarnation'][seat];r['next_incarnation'][seat]+=1
    return r

def tree(values,domain,objects,binding=None):
    binding={**(binding or BINDING),'domain':domain};items=[]
    def put(raw):
        if len(raw)>16384:raise ValueError('format object bytes')
        digest=sha(raw);objects[digest]=raw;return digest
    for key,value in sorted(values.items()):items.append(dict(key=key,value=put(value),bytes=len(value)))
    def node(height,items):
        raw=enc(dict(binding=binding,height=height,items=items));digest=put(raw)
        return dict(hash=digest,height=height,count=sum(i['count'] for i in items) if height else len(items),
            first=items[0]['first' if height else 'key'] if items else None,last=items[-1]['last' if height else 'key'] if items else None)
    def groups(xs):
        n=max(1,(len(xs)+31)//32);q,r=divmod(len(xs),n);at=0;result=[]
        for i in range(n):size=q+(i<r);result.append(xs[at:at+size]);at+=size
        return result
    layer=[node(0,g) for g in groups(items)];height=0
    while len(layer)>1:
        height+=1
        if height>8:raise ValueError('format height')
        layer=[node(height,g) for g in groups(layer)]
    return layer[0]

def forest(maps,binding=None):
    objects={};roots={d:tree(maps[d],d,objects,binding) for d in DOMAINS}
    return roots,objects

def proof(root,blobs,key):
    pages=[];values=[];d=root
    while True:
        raw=blobs[d['hash']];pages.append(dict(hex=raw.hex()));n=json.loads(raw)
        if not n['height']:
            row=next((x for x in n['items'] if x['key']==key),None)
            if row:values.append(dict(hex=blobs[row['value']].hex()))
            break
        d=next((x for x in n['items'] if x['first']<=key<=x['last']),None)
        if d is None:break
    return dict(pages=pages,values=values)

PERL=r'''
use strict;use warnings;use JSON::PP ();use Storable ();use Scalar::Util qw(refaddr);
require "$ARGV[0]/packaging/roster-frontier.pl";require "$ARGV[0]/packaging/team-model.pl";
my $available=-f "$ARGV[0]/packaging/roster-archive.pl";require "$ARGV[0]/packaging/roster-archive.pl" if $available;
my($k,$e)=MercuryRoster::kinds($ARGV[0]);die $e unless $k;my $j=JSON::PP->new->utf8->canonical;$|=1;
{package ArchiveDeadline;use overload '""'=>sub{'owned-deadline'},fallback=>1;}
my $decoder=\&MercuryChange::decode;my $uncached=\&MercuryChange::decode_uncached;my $clone=\&Storable::dclone;
while(my $line=<STDIN>){my $x=$j->decode($line);my $a=$x->{args}//{};
 if($x->{op} eq 'available'){print $j->encode({available=>$available?JSON::PP::true:JSON::PP::false}),"\n";next}
 if($x->{op} eq 'generate') {
  my @rs;
  for my $seed(0..3) {
   my $r=MercuryRoster::begin_launch(MercuryRoster::default_roster($k),'launch-start');
   push @rs,Storable::dclone($r);
   for my $i(0..5) {
    my $cid="change-$seed-$i";my $kind=$r->{seats}{right}{kind} eq 'codex'?'antigravity':'codex';
    for my $attempt('initial',($i%2?'retry':())) {
     $r=MercuryRoster::reserve_change_attempt($r,$k,{change_id=>$cid,launch_id=>$r->{launch_id},seat=>'right',kind=>$kind,
       attempt_kind=>$attempt,expect_revision=>$r->{roster_revision}})->{roster};push @rs,Storable::dclone($r);
    }
    if(($i+$seed)%3) {$r=MercuryRoster::publish_change_attempt($r,$k,{attempt_id=>$r->{receipts}[-1]{attempt_id},expect_revision=>$r->{roster_revision}})->{roster};push @rs,Storable::dclone($r)}
    if($i%2==0) {
     $r=MercuryRoster::begin_launch($r,"launch-$seed-$i");push @rs,Storable::dclone($r);
     $r=MercuryRoster::reserve_change_attempt($r,$k,{change_id=>$cid,launch_id=>$r->{launch_id},seat=>'right',kind=>$kind,
       attempt_kind=>'retry',expect_revision=>$r->{roster_revision}})->{roster};push @rs,Storable::dclone($r);
    }
   }
  }
  print $j->encode({rosters=>\@rs}),"\n";next;
 }

 for my $field(qw(raw snapshot)){ $a->{$field}=pack('H*',$a->{$field}{hex}) if ref($a->{$field}) eq 'HASH' && exists $a->{$field}{hex} }
 for my $hash(keys %{$a->{objects}//{}}){$a->{objects}{$hash}=pack('H*',$a->{objects}{$hash}{hex})}
 if($x->{op} eq 'query'){for my $field(qw(pages values)){for(@{$a->{proof}{$field}}){$_=pack('H*',$_->{hex})}}}
 $a->{kinds}=$k if $x->{op} eq 'build' || $x->{op} eq 'audit';my $before=$j->encode($a);my($out,$error);my($decodes,$copies)=(0,0);my $sentinel=bless {},'ArchiveDeadline';
 no warnings 'redefine';local *MercuryChange::decode=sub{$decodes++;die $sentinel if $x->{deadline} && $decodes==$x->{deadline};$decoder->(@_)};
 local *MercuryChange::decode_uncached=sub{$decodes++;die $sentinel if $x->{deadline} && $decodes==$x->{deadline};$uncached->(@_)};
 local *Storable::dclone=sub{$copies++;$clone->(@_)};
 my $version=\&MercuryRosterFrontier::_canonical_perl_version;local *MercuryRosterFrontier::_canonical_perl_version=sub{exists($x->{version})?$x->{version}:$version->(@_)};
 eval{
  if($x->{op} eq 'build'){$out=MercuryRosterArchive::build($a)}
  elsif($x->{op} eq 'audit'){$out=MercuryRosterArchive::audit($a)}
  elsif($x->{op} eq 'profile'){$out=MercuryRosterArchive::profile($a)}
  elsif($x->{op} eq 'query'){$out=MercuryHistoryIndex::verify($a)}
  elsif($x->{op} eq 'oracle'){my $t=MercuryChange::decode($a->{raw});my $v=MercuryTeamModel::normalize($t,$a->{project_id},$k);$out={view=>MercuryTeamModel::view($v->{state},$v->{roster}),projection=>MercuryRosterFrontier::project_legacy({roster=>$t->{roster},kinds=>$k,launch_cut=>$a->{cut}{launches},receipt_cut=>$a->{cut}{receipts}})}}
  else{die 'unknown operation'}1;
 }or $error=$@;
 my $result={unchanged=>$before eq $j->encode($a)?JSON::PP::true:JSON::PP::false,decodes=>$decodes,copies=>$copies};
 if(defined $error){$result->{error}="$error";$result->{same_deadline}=ref($error) && refaddr($error)==refaddr($sentinel)?JSON::PP::true:JSON::PP::false}
 else{if($x->{op} eq 'build'){$out->{snapshot}={hex=>unpack('H*',$out->{snapshot})};$_={hex=>unpack('H*',$_)} for values %{$out->{objects}}}$result->{result}=$out}
 print $j->encode($result),"\n";
}
'''

class Host:
    def __init__(self,mode,home):
        self.mode=mode
        env=dict(PATH='/usr/bin:/bin',HOME=home,TMPDIR=home,LANG='C.UTF-8',PERL_JSON_PP_USE_B=mode)
        self.proc=subprocess.Popen(['perl','-e',PERL,str(ROOT)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=env,start_new_session=True,preexec_fn=lambda:resource.setrlimit(resource.RLIMIT_AS,(536870912,536870912)))
    def call(self,op,args=None,**flags):
        self.proc.stdin.write(json.dumps(dict(op=op,args=args or {},**flags))+'\n');self.proc.stdin.flush()
        ready,_,_=select.select([self.proc.stdout],[],[],30)
        if not ready:raise RuntimeError('archive fixture child timeout')
        line=self.proc.stdout.readline()
        if not line:raise RuntimeError('archive fixture child ended: '+self.proc.stderr.read())
        return json.loads(line)
    def close(self):
        self.proc.stdin.close()
        try:self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:os.killpg(self.proc.pid,signal.SIGKILL);self.proc.wait()
        error=self.proc.stderr.read();emit('child-clean-'+self.mode,self.proc.returncode==0 and not error,error)

def team(r):
    left=r['seats']['left']['participant'];right=r['seats']['right']['participant']
    nondefault=len(r['known'])>2 or r['seats']['left']['kind']!='claude' or r['seats']['right']['kind']!='codex'
    return dict(protocol_version=2 if nondefault else 1,project_id=BINDING['project_id'],revision=3,phase='formed',
        lead=left,reviewer=right,submissions={},scores={},roster=copy.deepcopy(r),
        history=[dict(revision=i,lead=a,reviewer=b,phase='formed',author='operator')
            for i,a,b in [(1,left,right),(2,right,left),(3,left,right)]],
        human_context={'note':'literal café / whitespace','unknown':[True,None,1]})

def raw_team(t):return b' \n'+json.dumps(t,indent=2,ensure_ascii=False).encode()+b'\n\t'
def arguments(h,t,lc,rc):
    raw=raw_team(t);r=t['roster'];rows=len(r['launches'])+len(r['receipts'])+len(r['known'])+len(t['history'])
    limits=h.call('profile',dict(source_bytes=len(raw),source_rows=rows))['result']
    return dict(binding=copy.deepcopy(BINDING),raw=dict(hex=raw.hex()),cut=dict(launches=lc,receipts=rc),limits=limits)
def audit_args(a,b):
    return {**{k:copy.deepcopy(a[k]) for k in ['binding','raw','limits']},
        **{k:copy.deepcopy(b[k]) for k in ['snapshot','manifest','objects']}}
def maps_for(r,lc,rc):
    n=canonical_source(r);maps={d:{} for d in DOMAINS}
    for i,value in enumerate(n['launches'][:lc]):maps['launches'][value]=enc(dict(ordinal=i+1))
    for row in n['receipts'][:rc]:
        aid=row['attempt_id'];key=row['launch_id']+'/'+row['seat']
        if row['type']=='reservation':
            maps['reservations'][aid]=enc(row);maps['first-changes'].setdefault(row['change_id'],enc(row));maps['active-tuples'][key]=enc(row['base_tuple'])
        else:maps['publications'][aid]=enc(row);maps['active-tuples'][key]=enc(row['target_tuple'])
    return maps

with tempfile.TemporaryDirectory(prefix='mr-roster-archive-') as td:
    hosts={mode:Host(mode,td) for mode in ['0','1']}
    try:
        available=all(h.call('available')['available'] for h in hosts.values());emit('archive-entries-available',available)
        if available:
            rosters=hosts['0'].call('generate')['rosters'];common={};saved={}
            slots=[(label,r) for label,r in candidates(rosters) if label.endswith('-original') or label.startswith('12-')]
            slots += [('maximum-keys',trace(rosters[0],40,True)),('multilevel',trace(rosters[0],1025))]
            for mode,h in hosts.items():
                for label,r in slots:
                    t=team(r);raw=raw_team(t);lc=len(r['launches']);rc=len(r['receipts'])
                    oracle=h.call('oracle',dict(raw=dict(hex=raw.hex()),project_id=BINDING['project_id'],cut=dict(launches=lc,receipts=rc)))
                    if 'error' in oracle:
                        a=arguments(h,t,lc,rc);out=h.call('build',a)
                        emit('invalid-source-'+mode+'-'+label,'error' in out and out['unchanged'],out);continue
                    cuts=[rc] if label in ['maximum-keys','multilevel'] else sorted({0,rc//2,rc})
                    for cut in cuts:
                        locations={ident(v):i+1 for i,v in enumerate(r['launches'])}
                        lcut=lc if cut==rc else max((locations[ident(x['launch_id'])] for x in r['receipts'][:cut]),default=0)
                        a=arguments(h,t,lcut,cut);out=h.call('build',a)
                        emit('build-'+mode+'-'+label+'-'+str(cut),'result' in out and out['unchanged'],out)
                        if 'result' not in out:continue
                        b=out['result'];aa=audit_args(a,b);audit=h.call('audit',aa)
                        emit('audit-'+mode+'-'+label+'-'+str(cut),'result' in audit and audit['unchanged'],audit)
                        expected=projection(r,lcut,cut);maps=maps_for(r,lcut,cut);roots,objects=forest(maps)
                        emit('independent-roots-'+mode+'-'+label+'-'+str(cut),b['manifest']['roots']==roots and b['objects']=={k:dict(hex=v.hex()) for k,v in objects.items()})
                        page_count=sum(isinstance(v,dict) and set(v)=={'binding','height','items'} for v in map(json.loads,objects.values()))
                        emit('cumulative-page-accounting-'+mode+'-'+label+'-'+str(cut),b['stats']['pages']==page_count and audit.get('result',{}).get('stats',{}).get('pages')==page_count)
                        emit('cumulative-value-accounting-'+mode+'-'+label+'-'+str(cut),b['stats']['value_reads']==0 and audit.get('result',{}).get('stats',{}).get('value_reads')==sum(map(len,maps.values())))
                        emit('independent-projection-'+mode+'-'+label+'-'+str(cut),b['manifest']['projection']=={k:expected[k] for k in ['head','summary','tail']})
                        complete=projection(r,0,0);digest=sha(enc({k:complete[k] for k in ['head','tail']}))
                        emit('whole-source-and-view-'+mode+'-'+label+'-'+str(cut),b['snapshot']==dict(hex=raw.hex()) and b['manifest']['source']==dict(kind='team-json-v1',sha256=sha(raw),bytes=len(raw))
                            and b['manifest']['canonical_source_sha256']==digest and b['team_view']==oracle['result']['view'] and b['team_view']['assignment_revision']==3)
                        if cut==rc:common[(mode,label)]=b['manifest']
                        if label=='maximum-keys':saved[mode]=(t,a,b,aa,maps,objects)
                for field in ['source_bytes','source_rows']:
                    for value in [-1,'1',True,2147483648]:
                        out=h.call('profile',{**dict(source_bytes=1024,source_rows=12),field:value})
                        emit('profile-type-'+mode+'-'+field+'-'+str(value),'error' in out and out['unchanged'],out)
                overflow=h.call('profile',dict(source_bytes=2147483647,source_rows=2147483647))
                emit('profile-overflow-'+mode,'profile-range' in overflow.get('error','') and overflow['unchanged'],overflow)
                t,a,b,aa,maps,objects=saved[mode]
                for op,good in [('build',a),('audit',aa)]:
                    for name,change in [('old-schema',lambda x:x['limits'].__setitem__('schema',0)),('extra-field',lambda x:x['limits'].__setitem__('unchecked',1)),('missing-field',lambda x:x['limits'].pop('comparisons'))]:
                        bad=copy.deepcopy(good);change(bad);out=h.call(op,bad)
                        emit('exact-limits-'+mode+'-'+op+'-'+name,'limits' in out.get('error','') and out['unchanged'] and out['decodes']==out['copies']==0,out)
                for op,good in [('build',a),('audit',aa)]:
                    first=h.call(op,good);again=h.call(op,good)
                    emit('fresh-meter-'+mode+'-'+op,first==again and first['unchanged'])
                    stats=first['result']['stats'];tight=copy.deepcopy(good);tight['limits']={**stats,'schema':1}
                    exact=h.call(op,tight);emit('inclusive-budget-'+mode+'-'+op,'result' in exact and exact['unchanged'],exact)
                    for field,value in stats.items():
                        if value==0:continue
                        low=copy.deepcopy(tight);low['limits'][field]-=1;out=h.call(op,low)
                        emit('one-short-'+mode+'-'+op+'-'+field,'budget-'+field in out.get('error','') and out['unchanged'],out)
                        zero=copy.deepcopy(tight);zero['limits'][field]=0;out=h.call(op,zero)
                        emit('zero-budget-'+mode+'-'+op+'-'+field,'budget-'+field in out.get('error','') and out['unchanged'],out)
                    low=copy.deepcopy(good);low['limits']['source_bytes']=0;out=h.call(op,low)
                    emit('preflight-before-decode-copy-'+mode+'-'+op,out['decodes']==out['copies']==0 and 'budget-source_bytes' in out.get('error',''),out)
                    out=h.call(op,good,version=5.034)
                    emit('runtime-before-decode-copy-'+mode+'-'+op,out['decodes']==out['copies']==0 and 'canonical-runtime' in out.get('error',''),out)
                for at in [1,2]:
                    out=h.call('audit',aa,deadline=at);emit('exact-deadline-'+mode+'-'+str(at),out.get('same_deadline') and out['unchanged'],out)
                for domain in DOMAINS:
                    keys=sorted(maps[domain])
                    for fault in ['omit','substitute','extra','whitespace']:
                        wrong=copy.deepcopy(maps)
                        if fault=='omit':del wrong[domain][keys[0]]
                        elif fault=='substitute':wrong[domain][keys[0]]=wrong[domain][keys[1]]
                        elif fault=='extra':wrong[domain]['extra-identity']=wrong[domain][keys[0]]
                        else:wrong[domain][keys[0]]+=b' '
                        roots,blobs=forest(wrong);bad=copy.deepcopy(aa);bad['manifest']['roots']=roots;bad['objects']={k:dict(hex=v.hex()) for k,v in blobs.items()}
                        out=h.call('audit',bad);emit('source-coverage-'+mode+'-'+domain+'-'+fault,'source-' in out.get('error','') and out['unchanged'],out)
                    for key in [keys[0],keys[-1],'absent-identity']:
                        q=dict(binding={**BINDING,'domain':domain},root=b['manifest']['roots'][domain],key=key,proof=proof(b['manifest']['roots'][domain],objects,key))
                        out=h.call('query',q);v=out.get('result',{})
                        emit('cold-proof-'+mode+'-'+domain+'-'+key[:12],bool(v.get('found'))==(key in maps[domain]) and (v.get('value','').encode()==maps[domain][key] if key in maps[domain] else v.get('value') is None),out)
                for name,fn,why in [
                    ('raw',lambda x:x.__setitem__('snapshot',dict(hex=(b'\t'+bytes.fromhex(x['snapshot']['hex'])[1:]).hex())),'source-snapshot'),
                    ('revision',lambda x:x['manifest']['projection']['head'].__setitem__('roster_revision',x['manifest']['projection']['head']['roster_revision']+1),'source-projection'),
                    ('digest',lambda x:x['manifest'].__setitem__('canonical_source_sha256','0'*64),'source-canonical'),
                    ('source-kind',lambda x:x['manifest']['source'].__setitem__('kind','roster-json-v1'),'source-snapshot'),
                    ('binding',lambda x:x['manifest']['binding'].__setitem__('project_id','foreign-project'),'expected-binding'),
                    ('missing-root',lambda x:x['objects'].pop(x['manifest']['roots']['launches']['hash']),'missing-page'),
                    ('extra-object',lambda x:x['objects'].__setitem__(sha(b'orphan'),dict(hex=b'orphan'.hex())),'extra-object'),
                ]:
                    bad=copy.deepcopy(aa);fn(bad);out=h.call('audit',bad);emit('audit-fault-'+mode+'-'+name,why in out.get('error','') and out['unchanged'],out)
                badteam=copy.deepcopy(t);badteam['history'][0]['author']='unknown-person';bad=arguments(h,badteam,40,80);out=h.call('build',bad)
                emit('team-history-validation-'+mode,'unknown author' in out.get('error','') and out['unchanged'],out)
                alias=copy.deepcopy(t);alias['assignment_revision']='01';arg=arguments(h,alias,40,80);out=h.call('build',arg)
                oracle=h.call('oracle',dict(raw=arg['raw'],project_id=BINDING['project_id'],cut=arg['cut']))
                emit('legacy-assignment-alias-preserved-'+mode,'result' in out and out['result']['team_view']==oracle['result']['view'] and out['result']['snapshot']==arg['raw'],out)
            labels={label for mode,label in common if mode=='0'}&{label for mode,label in common if mode=='1'}
            for label in labels:emit('both-mode-manifest-'+label,common[('0',label)]==common[('1',label)])
    finally:
        for h in hosts.values():h.close()
print(f'{passed} passed, {failed} failed',flush=True)
raise SystemExit(1 if failed else 0)
