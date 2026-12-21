"""Canonical roster projection and strict frontier: disposable, two-mode oracle tests.
No live schema, archive, process admission or provider is exercised.
"""
import copy,hashlib,json,os,select,signal,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve()
passed=failed=0

def emit(name,ok,detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+name,flush=True)
    else:failed+=1;print('FAIL '+name+' -- '+str(detail)[-1000:],flush=True)
def enc(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
def sha(x):return hashlib.sha256(x).hexdigest()
def ident(x):return str(x)
COMMON=dict(schema=1,project_id='fixture-project',collaboration_sha256=sha(b'isolated canonical fixture'))
LIMITS=dict(queries=256,pages=2304,bytes=37748736,launches=256,receipts=4096,tail_bytes=2097152)

PERL=r'''

use strict;use warnings;use JSON::PP ();use Storable ();use Scalar::Util qw(refaddr);
require "$ARGV[0]/packaging/roster-frontier.pl";
my($k,$e)=MercuryRoster::kinds($ARGV[0]);die $e unless $k;
my $j=JSON::PP->new->utf8->canonical;$|=1;
{package CanonicalDeadline;use overload '""'=>sub{'owned-deadline'},fallback=>1;}
my $decode=\&MercuryChange::decode;my $clone=\&Storable::dclone;my $encode=\&JSON::PP::encode;
while(my $line=<STDIN>) {
 my $x=$j->decode($line);my $a=$x->{args}//{};
 if($x->{op} eq 'available') {print $j->encode({available=>MercuryRosterFrontier->can('project_legacy') && MercuryRosterFrontier->can('verify_canonical')?JSON::PP::true:JSON::PP::false}),"\n";next}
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

 if($x->{op} eq 'legacy') {my $e=MercuryRoster::validate(Storable::dclone($a->{roster}),$k);print $j->encode({valid=>defined($e)?JSON::PP::false:JSON::PP::true,error=>$e}),"\n";next}
 if($x->{op}=~/verify/) {for my $domain(qw(launches changes)) {for my $proof(values %{$a->{proofs}{$domain}//{}}) {
  for my $field(qw(pages values)) {for(@{$proof->{$field}//[]}) {$_=pack('H*',$_->{hex}) if ref($_) eq 'HASH' && exists($_->{hex})}}
 }}}
 my $raw; if($x->{op} eq 'raw-project') {$raw=$a->{raw};$a={roster=>MercuryChange::decode($raw),launch_cut=>$a->{launch_cut},receipt_cut=>0}}
 $a->{kinds}=$k;my $before=$j->encode($a);my($out,$error);my($calls,$copies,$legacy_reads,$encodes)=(0,0,0,0);my $sentinel=bless {},'CanonicalDeadline';
 no warnings 'redefine';local *MercuryChange::decode=sub {$calls++;die $sentinel if $x->{deadline};$decode->(@_)};
 local *Storable::dclone=sub {$copies++;$clone->(@_)};
 local *JSON::PP::encode=sub {$encodes++;$encode->(@_)};
 my $old_version=\&MercuryRosterFrontier::_canonical_perl_version;
 local *MercuryRosterFrontier::_canonical_perl_version=sub {exists($x->{version})?$x->{version}:$old_version->(@_)};
 my $old_types=\&MercuryRosterFrontier::_canonical_arguments;
 local *MercuryRosterFrontier::_canonical_arguments=sub {die 'borrowed-type-gate' if $x->{private_types} && refaddr($_[0])==refaddr($a);$old_types->(@_)};
 my $old_tuple=\&MercuryRosterFrontier::same_tuple;my $old_receipt=\&MercuryRosterFrontier::same_receipt;
 local *MercuryRosterFrontier::same_tuple=sub {$legacy_reads++;die 'legacy-comparison-reached' if $x->{no_legacy};$old_tuple->(@_)};
 local *MercuryRosterFrontier::same_receipt=sub {$legacy_reads++;die 'legacy-comparison-reached' if $x->{no_legacy};$old_receipt->(@_)};
 eval {
  if($x->{op} eq 'project' || $x->{op} eq 'raw-project') {$out=MercuryRosterFrontier::project_legacy($a)}
  elsif($x->{op} eq 'legacy-verify') {$out=MercuryRosterFrontier::verify($a)}
  elsif($x->{op} eq 'legacy-summary') {$out=MercuryRosterFrontier::summarize($a)}
  elsif($x->{op} eq 'extra-argument') {$out=MercuryRosterFrontier::project_legacy($a,1)}
  else {$out=MercuryRosterFrontier::verify_canonical($a)}
  1;
 } or $error=$@;
 my $product_encodes=$encodes;
 my $result={unchanged=>$j->encode($a) eq $before?JSON::PP::true:JSON::PP::false,decodes=>$calls,copies=>$copies,legacy_reads=>$legacy_reads,encodes=>$product_encodes};
 if(defined($error)) {$result->{error}="$error";$result->{same_deadline}=ref($error) && refaddr($error)==refaddr($sentinel)?JSON::PP::true:JSON::PP::false}
 else {$result->{result}=$out}
 $result->{raw}=$raw if defined($raw);print $j->encode($result),"\n";
}

'''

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

def tree(keys,domain):
    binding={**COMMON,'domain':domain};blobs={};items=[]
    for key in sorted(keys):
        value=b'1';blobs[sha(value)]=value;items.append(dict(key=key,value=sha(value),bytes=1))
    def node(height,items):
        raw=enc(dict(binding=binding,height=height,items=items));blobs[sha(raw)]=raw
        return dict(hash=sha(raw),height=height,count=sum(i['count'] for i in items) if height else len(items),
                    first=items[0]['first' if height else 'key'] if items else None,last=items[-1]['last' if height else 'key'] if items else None)
    def groups(xs):
        n=max(1,(len(xs)+31)//32);q,r=divmod(len(xs),n);at=0;out=[]
        for i in range(n):size=q+(i<r);out.append(xs[at:at+size]);at+=size
        return out
    layer=[node(0,g) for g in groups(items)];h=0
    while len(layer)>1:h+=1;layer=[node(h,g) for g in groups(layer)]
    return layer[0],blobs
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
def arguments(r,lc,rc):
    expected=reference(r,lc,rc);s=expected['summary'];tail=dict(launches=copy.deepcopy(r['launches'][lc:]),receipts=copy.deepcopy(r['receipts'][rc:]))
    demand=dict(launches=sorted(map(ident,tail['launches'])),changes=sorted({ident(x['change_id']) for x in tail['receipts'] if x['type']=='reservation'}-{ident(s['last_change'])}))
    roots={};proofs={}
    for name,domain,keys in [('launches','launches',expected['launch_keys']),('changes','first-changes',expected['change_keys'])]:
        roots[name],blobs=tree(keys,domain);proofs[name]={key:proof(roots[name],blobs,key) for key in demand[name]}
    head={k:copy.deepcopy(r[k]) for k in ['roster_revision','seats','known','next_incarnation','launch_id','binding']}
    args=dict(head=head,summary=s,tail=tail,roots=roots,binding=copy.deepcopy(COMMON),proofs=proofs,limits=copy.deepcopy(LIMITS))
    return args,demand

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

class Host:
    def __init__(self,mode,home):
        self.mode=mode
        env=dict(PATH='/usr/bin:/bin',HOME=home,TMPDIR=home,LANG='C.UTF-8',PERL_JSON_PP_USE_B=mode)
        self.proc=subprocess.Popen(['perl','-e',PERL,str(ROOT)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=env,start_new_session=True)
    def call(self,op,args=None,**flags):
        self.proc.stdin.write(json.dumps(dict(op=op,args=args or {},**flags))+'\n');self.proc.stdin.flush()
        ready,_,_=select.select([self.proc.stdout],[],[],30)
        if not ready:raise RuntimeError('canonical fixture child timeout')
        line=self.proc.stdout.readline()
        if not line:raise RuntimeError('canonical fixture child ended: '+self.proc.stderr.read())
        return json.loads(line)
    def close(self):
        self.proc.stdin.close()
        try:self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:os.killpg(self.proc.pid,signal.SIGKILL);self.proc.wait()
        error=self.proc.stderr.read();emit('child-clean-'+self.mode,self.proc.returncode==0 and not error,error)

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

def large_source(base,current,target,string_revision=False):
    r=copy.deepcopy(base);r['known'] += [dict(participant=f'person-{i:04d}',kind='codex') for i in range(1200)]
    r['launches']=[f'old-{i:04d}' for i in range(1200)]+[current];r['launch_id']=current;r['binding']['since_launch']='old-0000'
    if string_revision:r['binding']['since_roster_revision']=str(r['binding']['since_roster_revision'])
    r['roster_revision']=1202;r['next_incarnation']['right']=1203;r['receipts']=[]
    for i in range(1200):
        cid=f'change-{i:04d}';nn=i+2
        r['receipts'].append(dict(type='reservation',change_id=cid,attempt_id=f'{cid}/right/{nn}',attempt_kind='initial',launch_id=f'old-{i:04d}',seat='right',
            base_revision=i+1,result_revision=i+2,base_tuple=dict(participant=f'person-{i:04d}',kind='codex',incarnation=1),
            target_tuple=dict(participant='antigravity',kind='antigravity',incarnation=nn)))
    lo,hi=1,len(r['receipts'])
    while lo<hi:
        mid=(lo+hi+1)//2
        if len(enc(reference(r,len(r['launches']),mid)['summary']))<=target:lo=mid
        else:hi=mid-1
    r['receipts']=r['receipts'][:lo];delta=target-len(enc(reference(r,len(r['launches']),lo)['summary']))
    for i in range(8):
        old=f'person-{i:04d}';add=min(delta,40-len(old));new=old+'x'*add
        next(v for v in r['known'] if v['participant']==old)['participant']=new;r['receipts'][i]['base_tuple']['participant']=new;delta-=add
    assert delta==0
    return r

with tempfile.TemporaryDirectory(prefix='mr-roster-canonical-') as td:
    hosts={mode:Host(mode,td) for mode in ['0','1']}
    try:
        available=all(h.call('available')['available'] for h in hosts.values())
        emit('canonical-entries-available',available)
        if not available:raise SystemExit(1)
        rosters=hosts['0'].call('generate')['rosters'];cases=list(candidates(rosters));full={};witness=None
        for mode,h in hosts.items():
            for label,r in cases:
                valid=h.call('legacy',dict(roster=r))['valid'];lc=len(r['launches']);rc=len(r['receipts'])
                out=h.call('project',dict(roster=r,launch_cut=lc,receipt_cut=rc))
                emit('legacy-source-gate-'+mode+'-'+label,('result' in out)==valid and out.get('unchanged'),out)
                if not valid:continue
                expected=projection(r,lc,rc);full[(mode,label)]=out.get('result')
                emit('full-canonical-projection-'+mode+'-'+label,out.get('result')==expected,out)
                n=canonical_source(r)
                for cut in sorted({0,rc//2,rc}):
                    loc={ident(v):i+1 for i,v in enumerate(n['launches'])}
                    lcut=max((loc[x['launch_id']] for x in n['receipts'][:cut]),default=0)
                    out=h.call('project',dict(roster=r,launch_cut=lcut,receipt_cut=cut));expected=projection(r,lcut,cut)
                    emit(f'cut-projection-{mode}-{label}-{cut}',out.get('result')==expected and out.get('unchanged'),out)
                    args,demand=arguments(n,lcut,cut);answers=[]
                    for reader,other in hosts.items():
                        out=other.call('verify',args,no_legacy=True);answers.append(out.get('result'))
                        emit(f'strict-join-{mode}-{reader}-{label}-{cut}','result' in out and out['result']['demand']==demand
                            and out['decodes']==out['result']['stats']['pages'] and out.get('unchanged') and out['legacy_reads']==0,out)
                    emit(f'read-mode-independent-{mode}-{label}-{cut}',answers[0] is not None and answers[0]==answers[1],answers)
                    if cut==0 and len(n['receipts'])>2 and witness is None:witness=args
                again=h.call('project',dict(roster=n,launch_cut=lc,receipt_cut=rc))
                emit('projection-idempotent-'+mode+'-'+label,again.get('result')==full[(mode,label)] and again.get('unchanged'),again)
            base=rosters[0]
            for value in [9007199254740993,9999999999999997,9999999999999999]:
                r=copy.deepcopy(base);r['roster_revision']=str(value);r['next_incarnation']['right']=str(value)
                out=h.call('project',dict(roster=r,launch_cut=1,receipt_cut=0))
                emit('integer-projection-exact-'+mode+'-'+str(value),out.get('result')==projection(r,1,0) and out.get('unchanged'),out)
            for lexeme,expected,extra,valid,why in [
                ('1.0','1',[],True,None),('1.0','1',['1.0'],True,None),('1.0','1',['1'],False,'source-roster'),
                ('0.00001','1e-05',['0.00001'],True,None),('0.00001','1e-05',['1e-05'],False,'source-roster'),
                ('-0','0',[],True,None),('1e16','10000000000000000',[],True,None),
                ('1e999',None,[],False,'nonfinite-id'),('"Inf"','Inf',[],True,None),
            ]:
                r=copy.deepcopy(base);r['launches']=['NUMERIC_MARKER']+extra;r['launch_id']=extra[-1] if extra else 'NUMERIC_MARKER';r['binding']['since_launch']='NUMERIC_MARKER'
                raw=(' \n'+json.dumps(r,indent=2)+'\n\t').replace('"NUMERIC_MARKER"',lexeme)
                out=h.call('raw-project',dict(raw=raw,launch_cut=len(r['launches'])))
                ok=('result' in out)==valid and out.get('unchanged') and out.get('raw')==raw
                if valid and 'result' in out:ok=ok and out['result']['launch_keys']==sorted([expected]+extra)
                elif not valid:ok=ok and why in out.get('error','')
                emit('raw-logical-identity-'+mode+'-'+lexeme+'-'+str(extra),ok,out)
            for name,current,size,string_revision,new_size,valid in [
                ('grows-past-bound',123,65536,False,65538,False),('grows-to-bound',123,65534,False,65536,True),
                ('shrinks-below-bound','current',65537,True,65535,True),
            ]:
                r=large_source(base,current,size,string_revision);a=dict(roster=r,launch_cut=len(r['launches']),receipt_cut=len(r['receipts']))
                emit('size-source-valid-'+mode+'-'+name,h.call('legacy',dict(roster=r))['valid'])
                out=h.call('project',a);expected=projection(r,a['launch_cut'],a['receipt_cut'])
                emit('target-summary-bound-'+mode+'-'+name,len(enc(expected['summary']))==new_size and ('result' in out)==valid and out.get('unchanged')
                    and (out.get('result')==expected if valid else 'summary-bytes' in out.get('error','')),out.get('error'))
            a=dict(roster=base,launch_cut=1,receipt_cut=0)
            for name,operation,args,why in [
                ('extra-argument','extra-argument',a,'arguments'),('trust-flag','project',{**a,'validated':True},'arguments'),
                ('fraction-cut','project',{**a,'launch_cut':0.5},'cut'),('text-cut','project',{**a,'launch_cut':'1'},'cut'),
                ('beyond-cut','project',{**a,'launch_cut':2},'cut'),
            ]:
                out=h.call(operation,args);emit('project-refusal-'+mode+'-'+name,why in out.get('error','') and out.get('unchanged'),out)
            unbound=copy.deepcopy(base)
            for key in ['binding','launches','launch_id']:del unbound[key]
            out=h.call('project',dict(roster=unbound,launch_cut=0,receipt_cut=0))
            emit('strict-source-required-'+mode,'strict-source' in out.get('error','') and out.get('unchanged'),out)
        common={label for mode,label in full if mode=='0'}&{label for mode,label in full if mode=='1'}
        for label in sorted(common):emit('both-mode-source-byte-agreement-'+label,full[('0',label)] is not None and enc(full[('0',label)])==enc(full[('1',label)]))
        emit('source-profile-difference-is-visible',len(common)==71 and len(full)==215)
        assert witness is not None
        for mode,h in hosts.items():
            # Version injection is confined to this test host's private helper;
            # neither public API accepts a version or interpretation flag.
            project_args=dict(roster=rosters[0],launch_cut=1,receipt_cut=0)
            for operation,args in [('project',project_args),('verify',witness)]:
                for version in [5.034,5.035999]:
                    out=h.call(operation,args,version=version)
                    emit(f'unsupported-profile-before-input-{mode}-{operation}-{version}',
                        'Perl 5.36 or newer required' in out.get('error','') and out.get('unchanged')
                        and out['copies']==out['decodes']==out['encodes']==0,out)
                out=h.call(operation,args,version=5.036)
                emit('minimum-profile-accepted-'+mode+'-'+operation,'result' in out and out.get('unchanged'),out)
            out=h.call('verify',witness,private_types=True)
            emit('type-gate-only-on-private-copy-'+mode,'result' in out and out.get('unchanged') and out['copies']>0,out)
            legacy=copy.deepcopy(witness);legacy['summary']['schema']=1
            out=h.call('legacy-verify',legacy,version=5.034)
            emit('legacy-entry-profile-unchanged-'+mode,'result' in out and out.get('unchanged'),out)
            def bad(name,fn,why=None,preflight=False):
                a=copy.deepcopy(witness);fn(a);out=h.call('verify',a,no_legacy=True)
                emit('canonical-refusal-'+mode+'-'+name,'error' in out and out.get('unchanged') and out['decodes']==0
                    and (why is None or why in out['error']) and (not preflight or out['copies']==0),out)
            for field in ['roster_revision','launch_id']:
                bad('head-'+field,lambda a,f=field:a['head'].__setitem__(f,str(a['head'][f]) if f=='roster_revision' else 123),'canonical')
            bad('head-counter',lambda a:a['head']['next_incarnation'].__setitem__('right','5'),'canonical')
            bad('head-incarnation',lambda a:a['head']['seats']['right'].__setitem__('incarnation','1'),'canonical')
            bad('head-boolean',lambda a:a['head'].__setitem__('roster_revision',True),'canonical')
            bad('head-fraction',lambda a:a['head'].__setitem__('roster_revision',1.5),'canonical')
            bad('binding-revision',lambda a:a['head']['binding'].__setitem__('since_roster_revision','1'),'canonical')
            bad('binding-id',lambda a:a['head']['binding'].__setitem__('since_launch',123),'canonical')
            bad('tail-launch-id',lambda a:a['tail']['launches'].__setitem__(0,123),'canonical')
            for field in ['change_id','launch_id','base_revision','result_revision']:
                bad('receipt-'+field,lambda a,f=field:a['tail']['receipts'][0].__setitem__(f,123 if f.endswith('_id') else str(a['tail']['receipts'][0][f])),'canonical')
            bad('receipt-incarnation',lambda a:a['tail']['receipts'][0]['target_tuple'].__setitem__('incarnation','2'),'canonical')
            bad('schema1',lambda a:a['summary'].__setitem__('schema',1),'summary-schema')
            bad('schema-string',lambda a:a['summary'].__setitem__('schema','2'),'summary-schema')
            bad('summary-boolean',lambda a:a['summary'].__setitem__('since_in_prefix',0),'canonical')
            bad('summary-count',lambda a:a['summary'].__setitem__('launch_count','0'),'canonical')
            bad('trust-flag',lambda a:a.__setitem__('validated',True),'arguments',True)
            bad('row-count',lambda a:a['limits'].__setitem__('receipts',0),'budget-receipts',True)
            bad('byte-count',lambda a:a['limits'].__setitem__('tail_bytes',0),'budget-tail_bytes',True)
            bad('proof-count',lambda a:a['limits'].__setitem__('queries',0),'budget-queries',True)
            bad('summary-bytes',lambda a:a['summary'].__setitem__('junk','x'*65536),'summary-bytes',True)
            out=h.call('legacy-verify',witness);emit('old-entry-refuses-schema2-'+mode,'summary-schema' in out.get('error','') and out.get('unchanged'),out)
            out=h.call('verify',witness,deadline=True);emit('exact-owned-deadline-'+mode,out.get('same_deadline') and out['decodes']==1 and out.get('unchanged'),out)
            # Every call re-reads supplied pages; no successful-call cache survives.
            broken=copy.deepcopy(witness);p=next(iter(broken['proofs']['launches'].values()))['pages'][0];p['hex']='7b7d'
            out=h.call('verify',broken);emit('fresh-proof-after-success-'+mode,'error' in out and out.get('unchanged'),out)
            # Retained canonical values also have strict types, including nested tuples.
            r=canonical_source(rosters[1]);a,_=arguments(r,len(r['launches']),len(r['receipts']))
            for name,fn in [
                ('active',lambda x:x['summary']['active']['right'].__setitem__('incarnation','1')),
                ('receipt',lambda x:x['summary']['last_receipt'].__setitem__('base_revision','1')),
                ('boundary',lambda x:x['summary'].__setitem__('boundary_launch',123)),
                ('first',lambda x:x['summary']['first_last_change'].__setitem__('change_id',123)),
            ]:
                x=copy.deepcopy(a);fn(x);out=h.call('verify',x)
                emit('retained-type-'+mode+'-'+name,'canonical' in out.get('error','') and out.get('unchanged') and out['decodes']==0,out)
            x=copy.deepcopy(a);x['summary']['active']['right']=copy.deepcopy(x['summary']['last_receipt']['target_tuple']);x['head']['seats']['right']=copy.deepcopy(x['summary']['active']['right'])
            target=x['head']['seats']['right'];x['head']['known'].append(dict(participant=target['participant'],kind=target['kind']))
            out=h.call('verify',x);emit('retained-boundary-consistency-'+mode,'summary-boundary-active' in out.get('error','') and out.get('unchanged'),out)
    finally:
        for h in hosts.values():h.close()
print(f'{passed} passed, {failed} failed',flush=True)
sys.exit(1 if failed else 0)

