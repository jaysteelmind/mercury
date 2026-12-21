"""Pure strict-roster frontier model, independent folds and accepted-model oracle.

No live state or providers. Prefix roots in tests are independently built; real
callers must obtain fully audited roots/summary from fresh canonical authority.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(sys.argv[1]).resolve()
MODE=os.environ.get('PERL_JSON_PP_USE_B','0')
passed=failed=0
def emit(name,ok,detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+name,flush=True)
    else:failed+=1;print('FAIL '+name+' -- '+str(detail)[-1000:],flush=True)
def enc(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
def sha(x):return hashlib.sha256(x).hexdigest()
def ident(x):return str(x)
COMMON=dict(schema=1,project_id='fixture-project',collaboration_sha256=sha(b'isolated frontier fixture'))
LIMITS=dict(queries=256,pages=2304,bytes=37748736,launches=256,receipts=4096,tail_bytes=2097152)

if not (ROOT/'packaging/roster-frontier.pl').exists():
    emit('module-available',False,'roster-frontier.pl is not implemented')
    print(f'{passed} passed, {failed} failed');sys.exit(1)

PERL=r'''
use strict;use warnings;use JSON::PP ();use Scalar::Util qw(refaddr);use Storable ();
require "$ARGV[0]/packaging/roster-frontier.pl";
my($k,$e)=MercuryRoster::kinds($ARGV[0]);die $e unless $k;
my $j=JSON::PP->new->utf8->canonical;$|=1;
{package FrontierDeadline;use overload '""'=>sub{'owned-deadline'},fallback=>1;}
my $decode=\&MercuryChange::decode;
my $clone=\&Storable::dclone;
while(my $line=<STDIN>) {
 my $x=$j->decode($line);my $a=$x->{args}//{};my($out,$error);my $calls=0;my $sentinel=bless {},'FrontierDeadline';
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
 if($x->{op} eq 'legacy') {print $j->encode({error=>MercuryRoster::validate($a->{roster},$k)}),"\n";next}
 if($x->{op} eq 'verify') {
  for my $domain(qw(launches changes)) {
   for my $proof(values %{$a->{proofs}{$domain}//{}}) {
    for my $field(qw(pages values)) {for(@{$proof->{$field}//[]}) {$_=pack('H*',$_->{hex}) if ref($_) eq 'HASH' && exists($_->{hex})}}
   }
  }
 }
 $a->{kinds}=$k;my $before=$j->encode($a);my $copies=0;
 no warnings 'redefine';local *MercuryChange::decode=sub {$calls++;die $sentinel if $x->{deadline};$decode->(@_)};
 local *Storable::dclone=sub {$copies++;$clone->(@_)};
 eval {$out=$x->{op} eq 'summarize'?MercuryRosterFrontier::summarize($a):MercuryRosterFrontier::verify($a);1} or $error=$@;
 my $result={unchanged=>$j->encode($a) eq $before?JSON::PP::true:JSON::PP::false,decodes=>$calls,copies=>$copies};
 if(defined($error)) {$result->{error}="$error";$result->{same_deadline}=ref($error) && refaddr($error)==refaddr($sentinel)?JSON::PP::true:JSON::PP::false}
 else {$result->{result}=$out}
 print $j->encode($result),"\n";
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
    summary=dict(schema=1,launch_count=lc,receipt_count=rc,change_count=len(changes),binding=copy.deepcopy(roster['binding']),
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

with tempfile.TemporaryDirectory(prefix='mr-frontier-test-') as td:
    env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,PERL_JSON_PP_USE_B=MODE)
    proc=subprocess.Popen(['perl','-e',PERL,str(ROOT)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=env)
    def call(op,args=None,**kwargs):
        proc.stdin.write(json.dumps(dict(op=op,args=args or {},**kwargs))+'\n');proc.stdin.flush()
        line=proc.stdout.readline()
        if not line:raise RuntimeError('Perl probe ended: '+proc.stderr.read())
        return json.loads(line)
    def good(name,args,demand=None):
        out=call('verify',args)
        ok='result' in out and out.get('unchanged')
        if demand is not None:ok=ok and out['result']['demand']==demand
        emit(name,ok,out);return out
    def bad(name,args,why=None,decodes=None):
        out=call('verify',args)
        ok='error' in out and out.get('unchanged') and (why is None or why in out['error'])
        if decodes is not None:ok=ok and out['decodes']==decodes
        emit(name,ok,out);return out
    rosters=call('generate')['rosters'];selected=rosters[::7]+[rosters[-1]]
    saved=[]
    for i,r in enumerate(selected):
        for rc in sorted({0,1 if r['receipts'] else 0,len(r['receipts'])//2,len(r['receipts'])}):
            loc={ident(v):n+1 for n,v in enumerate(r['launches'])}
            lc=max((loc[ident(x['launch_id'])] for x in r['receipts'][:rc]),default=0)
            a,d=arguments(r,lc,rc)
            out=call('summarize',dict(roster=r,launch_cut=lc,receipt_cut=rc))
            emit(f'summary-reference-{i}-{rc}',out.get('result')==reference(r,lc,rc) and out.get('unchanged'),out)
            v=good(f'join-cut-{i}-{rc}',a,d)
            if 'result' in v:
                stats=v['result']['stats'];emit(f'actual-proof-counts-{i}-{rc}',stats['queries']==sum(map(len,d.values())) and stats['pages']==v['decodes'],v)
            saved.append((r,lc,rc,a,d))
    r,lc,rc,a,d=next(x for x in reversed(saved) if x[2]>0 and sum(map(len,x[4].values()))>1)
    good('repeated-call-revalidates',a,d)
    domains=[(dom,key) for dom in ['launches','changes'] for key in a['proofs'][dom]]
    dom,key=domains[0]
    x=copy.deepcopy(a);del x['proofs'][dom][key];bad('missing-proof-never-absence',x,'proof-keys',0)
    x=copy.deepcopy(a);x['proofs'][dom][key]['pages']=[];bad('short-proof-never-absence',x,'short-proof')
    x=copy.deepcopy(a);raw=bytes.fromhex(x['proofs'][dom][key]['pages'][0]['hex']);x['proofs'][dom][key]['pages'][0]['hex']=(raw+b' ').hex();bad('raw-proof-hash',x,'page-hash')
    x=copy.deepcopy(a);x['binding']['collaboration_sha256']='0'*64;bad('proof-collaboration-bound',x,'page-binding')
    x=copy.deepcopy(a);x['proofs'][dom]['unused']=x['proofs'][dom][key];bad('unused-proof-refused',x,'proof-keys',0)
    result=good('budget-reference',a,d)
    if 'result' in result:
        stats=result['result']['stats'];exact=dict(queries=stats['queries'],pages=stats['pages'],bytes=stats['page_bytes']+stats['value_bytes'],
            launches=stats['launches'],receipts=stats['receipts'],tail_bytes=stats['tail_bytes'])
        x=copy.deepcopy(a);x['limits']=exact;good('inclusive-work-limits',x,d)
        for field,value in exact.items():
            if value:
                x=copy.deepcopy(a);x['limits'][field]=value-1;out=bad('budget-'+field,x,'budget-'+field,0)
                emit('budget-before-copy-'+field,out.get('copies')==0,out)
        for value in ['1',True,-1,1.5,None,2147483648]:
            x=copy.deepcopy(a);x['limits']['queries']=value;bad('typed-limit-'+str(value),x,'limits',0)
    out=call('verify',a,deadline=True);emit('exact-deadline-object-propagates',out.get('same_deadline') and out.get('unchanged'),out)
    x=copy.deepcopy(a);x['summary']['junk']='x'*65536;bad('summary-byte-bound-before-grammar',x,'summary-bytes',0)
    x=copy.deepcopy(a);x['summary']['junk']=1;bad('summary-extra-field',x,'summary-fields',0)
    for field in ['launch_count','receipt_count','change_count','previous']:
        x=copy.deepcopy(a);x['summary'][field]=str(x['summary'][field]);bad('typed-summary-'+field,x,'summary',0)
    x=copy.deepcopy(a);x['summary']['since_in_prefix']=1;bad('summary-boolean-is-typed',x,'summary',0)
    # Full cut must retain current tuples even though there are no history reads.
    r=next(r for r in reversed(rosters) if r['receipts'] and r['receipts'][-1]['launch_id']==r['launch_id'])
    full,dd=arguments(r,len(r['launches']),len(r['receipts']));out=good('full-cut-zero-proof',full,dd)
    emit('full-cut-zero-decodes',out.get('decodes')==0,out)
    x=copy.deepcopy(full);x['head']['seats']['right']['incarnation']=int(x['head']['seats']['right']['incarnation'])-1
    bad('current-tuple-survives-full-cut',x)
    x=copy.deepcopy(full);x['summary']['burned']['right']=0;bad('invalid-burn-summary',x,'summary')
    x=copy.deepcopy(full);x['summary']['previous']=0;bad('invalid-previous-summary',x,'summary')
    x=copy.deepcopy(full);x['head']['binding']['since_launch']='unallocated';bad('binding-cannot-change-across-cut',x,'binding')
    x=copy.deepcopy(full);x['head']['known']=[v for v in x['head']['known'] if v['kind']!='antigravity'];bad('prefix-known-obligation',x)
    x=copy.deepcopy(full);x['head']['next_incarnation']['right']=x['summary']['burned']['right'];bad('prefix-burn-counter-bound',x)
    x=copy.deepcopy(full);x['roots']['launches']['count']+=1;bad('root-count-bound-to-summary',x,'root-count',0)
    # A forged summary and head can agree with one another while contradicting
    # the retained final boundary receipt. Check that local relation separately.
    def on_seat(roster,seat):
        out=copy.deepcopy(roster)
        if seat=='left':
            for field in ['seats','next_incarnation']:
                out[field]={'left':out[field]['right'],'right':out[field]['left']}
            for row in out['receipts']:
                row['seat']='left' if row['seat']=='right' else 'right'
                row['attempt_id']=f"{row['change_id']}/{row['seat']}/{row['target_tuple']['incarnation']}"
        return out
    for receipt_type in ['reservation','publication']:
        source=next(r for r in reversed(rosters) if r['receipts'] and r['receipts'][-1]['type']==receipt_type
                    and r['receipts'][-1]['launch_id']==r['launch_id']
                    and all(any(v['participant']==r['receipts'][-1][field]['participant'] for v in r['known'])
                            for field in ['base_tuple','target_tuple']))
        historical=next(r for r in rosters if r['receipts'] and r['receipts'][-1]['type']==receipt_type
                        and r['receipts'][-1]['launch_id']!=r['launch_id'])
        for seat in ['left','right']:
            label=receipt_type+'-'+seat;r=on_seat(source,seat)
            emit('boundary-receipt-source-'+label,call('legacy',dict(roster=r))['error'] is None)
            args,dd=arguments(r,len(r['launches']),len(r['receipts']))
            good('boundary-receipt-valid-'+label,args,dd)
            last=args['summary']['last_receipt']
            opposite=last['target_tuple' if receipt_type=='reservation' else 'base_tuple']
            for corruption in ['swapped','null','scalar-type']:
                x=copy.deepcopy(args)
                if corruption=='null':x['summary']['active'][seat]=None
                else:
                    wrong=copy.deepcopy(opposite if corruption=='swapped' else x['summary']['active'][seat])
                    if corruption=='scalar-type':wrong['incarnation']=str(wrong['incarnation'])
                    x['summary']['active'][seat]=wrong;x['head']['seats'][seat]=copy.deepcopy(wrong)
                    candidate=copy.deepcopy(r);candidate['seats'][seat]=copy.deepcopy(wrong)
                    # Legacy mode0 coerces these head digit strings during its
                    # in-place validation; mode1 preserves their text identity.
                    legacy_valid=corruption=='scalar-type' and MODE=='0'
                    emit('boundary-receipt-legacy-oracle-'+label+'-'+corruption,
                         (call('legacy',dict(roster=candidate))['error'] is None)==legacy_valid)
                bad('boundary-active-'+label+'-'+corruption,x,'summary-boundary-active',0)
            old=on_seat(historical,seat)
            emit('historical-boundary-source-'+label,call('legacy',dict(roster=old))['error'] is None)
            args,dd=arguments(old,len(old['launches']),len(old['receipts']))
            good('historical-receipt-not-boundary-'+label,args,dd)
            # Legacy launch identity uses logical string equality, even when the
            # preserved allocation and receipt use different JSON scalar types.
            nr=copy.deepcopy(r);old_launch=nr['launch_id']
            nr['launches']=[123 if v==old_launch else v for v in nr['launches']];nr['launch_id']=123
            if nr['binding']['since_launch']==old_launch:nr['binding']['since_launch']=123
            for row in nr['receipts']:
                if row['launch_id']==old_launch:row['launch_id']='123'
            emit('numeric-boundary-source-'+label,call('legacy',dict(roster=nr))['error'] is None)
            args,dd=arguments(nr,len(nr['launches']),len(nr['receipts']))
            good('numeric-boundary-valid-'+label,args,dd)
            wrong=copy.deepcopy(args['summary']['last_receipt']['target_tuple' if receipt_type=='reservation' else 'base_tuple'])
            args['summary']['active'][seat]=wrong;args['head']['seats'][seat]=copy.deepcopy(wrong)
            bad('numeric-boundary-active-'+label,args,'summary-boundary-active',0)
    # Cut compatibility: archiving every allocation while old-launch rows remain
    # hot is refused, even if the complete legacy roster remains valid.
    r=rosters[-1];out=call('summarize',dict(roster=r,launch_cut=len(r['launches']),receipt_cut=0))
    emit('incompatible-cut-explicit-refusal','error' in out and 'tail-launch' in out['error'] and out.get('unchanged'),out)
    for name,field,value in [('negative-cut','receipt_cut',-1),('text-cut','launch_cut','0'),('past-end-cut','receipt_cut',99999)]:
        args=dict(roster=r,launch_cut=0,receipt_cut=0);args[field]=value;out=call('summarize',args)
        emit(name,'error' in out and out.get('unchanged'),out)
    # Legacy scalar spellings round-trip in the preserved receipt/binding data.
    r=copy.deepcopy(rosters[1]);r['roster_revision']=str(r['roster_revision'])
    r['binding']['since_roster_revision']=str(r['binding']['since_roster_revision'])
    for seat in ['left','right']:
        r['next_incarnation'][seat]=str(r['next_incarnation'][seat]);r['seats'][seat]['incarnation']=str(r['seats'][seat]['incarnation'])
    for row in r['receipts']:
        for f in ['base_revision','result_revision']:row[f]=str(row[f])
        for f in ['base_tuple','target_tuple']:row[f]['incarnation']=str(row[f]['incarnation'])
    emit('legacy-typed-source-accepted',call('legacy',dict(roster=r))['error'] is None)
    out=call('summarize',dict(roster=r,launch_cut=1,receipt_cut=len(r['receipts'])))
    emit('legacy-flags-preserved',out.get('result')==reference(r,1,len(r['receipts'])) and out.get('unchanged'),out)
    args,dd=arguments(r,1,len(r['receipts']));good('legacy-flags-join',args,dd)
    # Numeric launch identity is allowed by the old model, including string
    # query equivalence; the retained scalar is not rewritten to a JSON string.
    r=copy.deepcopy(rosters[0]);r['launches']=[123];r['launch_id']=123;r['binding']['since_launch']=123
    out=call('summarize',dict(roster=r,launch_cut=1,receipt_cut=0))
    emit('numeric-launch-preserved',out.get('result')==reference(r,1,0) and out.get('unchanged'),out)
    args,dd=arguments(r,1,0);good('numeric-launch-join',args,dd)
    args['head']['launch_id']='123';good('numeric-launch-string-query-equivalence',args,dd)
    for number in [0.1,0.00001]:
        nr=copy.deepcopy(rosters[0]);nr['launches']=[number];nr['launch_id']=number;nr['binding']['since_launch']=number
        legacy=call('legacy',dict(roster=nr));emit('decimal-launch-source-'+str(number),legacy['error'] is None,legacy)
        out=call('summarize',dict(roster=nr,launch_cut=1,receipt_cut=0))
        emit('decimal-launch-summary-'+str(number),out.get('result')==reference(nr,1,0) and out.get('unchanged'),out)
        args,dd=arguments(nr,1,0);good('decimal-launch-join-'+str(number),args,dd)
    # Long identifiers and maximum target incarnation occupy the real151-byte
    # attempt-ID shape while original scalar spellings remain intact.
    r=copy.deepcopy(rosters[1]);cid='c'*128;launch='l'*128;n=9999999999999998
    r['launches']=[launch];r['launch_id']=launch;r['binding']['since_launch']=launch;r['next_incarnation']['right']=n+1
    row=r['receipts'][0];row.update(change_id=cid,launch_id=launch,attempt_id=cid+'/right/'+str(n));row['target_tuple']['incarnation']=n
    emit('maximum-id-source-accepted',len(row['attempt_id'])==151 and call('legacy',dict(roster=r))['error'] is None)
    out=call('summarize',dict(roster=r,launch_cut=1,receipt_cut=1))
    emit('maximum-id-summary-roundtrip',out.get('result')==reference(r,1,1) and out.get('unchanged'),out)
    args,dd=arguments(r,1,1);good('maximum-id-join',args,dd)
    # Named cross-boundary controls, independently generated by the old writer.
    cross=next(r for r in rosters if len(r['launches'])==2 and r['receipts']
               and r['receipts'][-1]['launch_id']==r['launch_id'] and r['receipts'][-1]['attempt_kind']=='retry')
    cut=next(i for i,x in enumerate(cross['receipts']) if x['launch_id']==cross['launch_id'])
    args,dd=arguments(cross,1,cut);good('cross-launch-retry-keeps-first',args,dd)
    published=next(r for r in rosters if r['receipts'] and r['receipts'][-1]['type']=='publication')
    args,dd=arguments(published,len(published['launches']),len(published['receipts'])-1)
    good('publication-cut-keeps-final-reservation',args,dd)
    # Full prefix + a new local extension: reference proofs are built from the
    # untouched valid prefix, even when the proposed tail is invalid globally.
    base=next(r for r in reversed(rosters) if len(r['launches'])>=3 and r['receipts']
              and r['receipts'][-1]['launch_id']==r['launch_id'] and r['receipts'][-1]['type']=='reservation'
              and int(r['receipts'][-1]['target_tuple']['incarnation'])>int(r['seats']['right']['incarnation']))
    prefix=reference(base,len(base['launches']),len(base['receipts']))['summary']
    n=int(base['next_incarnation']['right']);kind='codex' if base['seats']['right']['kind']!='codex' else 'antigravity'
    fresh=dict(type='reservation',change_id='fresh-extension',attempt_id=f'fresh-extension/right/{n}',attempt_kind='initial',
        launch_id=base['launch_id'],seat='right',base_revision=int(base['roster_revision']),result_revision=int(base['roster_revision'])+1,
        base_tuple=copy.deepcopy(base['seats']['right']),target_tuple=dict(participant=kind,kind=kind,incarnation=n))
    extensions=[('valid-new-change',fresh,True)]
    oldid=next(x['change_id'] for x in base['receipts'] if x['change_id']!=prefix['last_change'])
    closed=copy.deepcopy(fresh);closed.update(change_id=oldid,attempt_id=f'{oldid}/right/{n}');extensions.append(('closed-prefix-id',closed,False))
    burned=copy.deepcopy(fresh);burned['target_tuple']['incarnation']=prefix['burned']['right'];burned['attempt_id']=f"fresh-extension/right/{prefix['burned']['right']}"
    extensions.append(('burned-prefix-incarnation',burned,False))
    previous=copy.deepcopy(fresh);previous.update(base_revision=prefix['previous']-1,result_revision=prefix['previous']);extensions.append(('backward-prefix-revision',previous,False))
    initial=copy.deepcopy(fresh);initial.update(change_id=prefix['last_change'],attempt_id=f"{prefix['last_change']}/right/{n}")
    extensions.append(('second-initial-in-prefix-run',initial,False))
    wrong=copy.deepcopy(initial);wrong['attempt_kind']='retry';target=prefix['first_last_change']['target_tuple']['kind'];badkind='codex' if target!='codex' else 'antigravity'
    wrong['target_tuple'].update(kind=badkind,participant=badkind);extensions.append(('wrong-prefix-recovery-target',wrong,False))
    wrongbase=copy.deepcopy(fresh);wrongbase['base_tuple']['incarnation']=int(wrongbase['base_tuple']['incarnation'])-1;extensions.append(('prefix-base-continuity',wrongbase,False))
    publication=copy.deepcopy(base['receipts'][-1]);publication.update(type='publication',base_revision=publication['result_revision'],result_revision=int(publication['result_revision'])+1)
    publication['attempt_kind']='retry' if publication['attempt_kind']!='retry' else 'revert';extensions.append(('pending-publication-mismatch',publication,False))
    for name,row,valid in extensions:
        candidate=copy.deepcopy(base);candidate['receipts'].append(row);candidate['roster_revision']=int(candidate['roster_revision'])+1
        candidate['next_incarnation']['right']=int(candidate['next_incarnation']['right'])+1
        legacy=call('legacy',dict(roster=candidate));emit('legacy-oracle-'+name,(legacy['error'] is None)==valid,legacy)
        args,dd=arguments(candidate,len(base['launches']),len(base['receipts']))
        if valid:good(name,args,dd)
        else:bad(name,args,'prefix-identity-reused' if name=='closed-prefix-id' else None)
    candidate=copy.deepcopy(base);reused=base['launches'][1];candidate['launches'].append(reused);candidate['launch_id']=reused
    candidate['roster_revision']=int(candidate['roster_revision'])+1
    for seat in ['left','right']:
        candidate['seats'][seat]['incarnation']=int(candidate['next_incarnation'][seat]);candidate['next_incarnation'][seat]=int(candidate['next_incarnation'][seat])+1
    emit('legacy-oracle-prefix-launch-reuse',call('legacy',dict(roster=candidate))['error'] is not None)
    args,dd=arguments(candidate,len(base['launches']),len(base['receipts']));bad('prefix-launch-reuse',args,'prefix-identity-reused')
    # Boundary is fixed by the cut; a later moving current launch cannot excuse
    # a receipt from an earlier archived launch whose active tuple is absent.
    candidate=copy.deepcopy(base);oldlaunch=base['launches'][0]
    oldrows=[x for x in base['receipts'] if x['launch_id']==oldlaunch]
    active=copy.deepcopy(oldrows[-1]['target_tuple'] if oldrows[-1]['type']=='publication' else oldrows[-1]['base_tuple'])
    historic=copy.deepcopy(fresh);historic['launch_id']=oldlaunch;historic['base_tuple']=active
    kind='codex' if active['kind']!='codex' else 'antigravity';historic['target_tuple'].update(kind=kind,participant=kind)
    candidate['receipts'].append(historic);candidate['roster_revision']=int(candidate['roster_revision'])+1;candidate['next_incarnation']['right']=n+1
    legacy=call('legacy',dict(roster=candidate));emit('legacy-valid-historical-extension',legacy['error'] is None,legacy)
    args,dd=arguments(candidate,len(base['launches']),len(base['receipts']));bad('incompatible-historical-tail',args,'tail-launch',0)
    # Prefix compatibility obligations cannot be excused by removing a kind's
    # historical known identity merely because the current seats use others.
    source=next(r for r in reversed(rosters) if r['seats']['right']['kind']=='codex'
                and any(v['kind']=='antigravity' for v in r['known']))
    args,dd=arguments(source,len(source['launches']),len(source['receipts']))
    args['head']['known']=[v for v in args['head']['known'] if v['kind']!='antigravity'];bad('cold-known-membership-retained',args,'receipt-tuple',0)
    history_only=copy.deepcopy(rosters[1]);history_only['known'].append(dict(participant='former',kind='codex'))
    history_only['receipts'][0]['base_tuple']['participant']='former'
    history_only['launches'].append('current-again');history_only['launch_id']='current-again';history_only['roster_revision']+=1
    for seat in ['left','right']:
        history_only['seats'][seat]['incarnation']=history_only['next_incarnation'][seat];history_only['next_incarnation'][seat]+=1
    nn=history_only['next_incarnation']['right'];revision=history_only['roster_revision']
    history_only['receipts'].append(dict(type='reservation',change_id='later',attempt_id=f'later/right/{nn}',attempt_kind='initial',
        launch_id='current-again',seat='right',base_revision=revision,result_revision=revision+1,
        base_tuple=copy.deepcopy(history_only['seats']['right']),target_tuple=dict(participant='antigravity',kind='antigravity',incarnation=nn)))
    history_only['roster_revision']+=1;history_only['next_incarnation']['right']+=1
    legacy=call('legacy',dict(roster=history_only));emit('historical-only-known-source-valid',legacy['error'] is None,legacy)
    args,dd=arguments(history_only,len(history_only['launches']),len(history_only['receipts']))
    good('historical-only-known-complete',args,dd)
    args['head']['known']=[v for v in args['head']['known'] if v['participant']!='former'];bad('historical-only-known-obligation',args,'receipt-tuple',0)
    out=call('summarize',dict(roster=base,launch_cut=len(base['launches']),receipt_cut=len(base['receipts'])))
    emit('full-source-projection-coverage',out.get('result')==reference(base,len(base['launches']),len(base['receipts'])) and out.get('unchanged'),out)
    # Fully validated large source can exceed the new summary format bound;
    # this must refuse explicitly, without truncating obligations or source.
    huge=copy.deepcopy(rosters[0]);huge['known']+= [dict(participant=f'person-{i:04d}',kind='codex') for i in range(1200)]
    huge['launches']=[f'old-{i:04d}' for i in range(1200)]+['current'];huge['launch_id']='current';huge['binding']['since_launch']='old-0000'
    huge['roster_revision']=1202;huge['next_incarnation']['right']=1203;huge['receipts']=[]
    for i in range(1200):
        cid=f'change-{i:04d}';nn=i+2
        huge['receipts'].append(dict(type='reservation',change_id=cid,attempt_id=f'{cid}/right/{nn}',attempt_kind='initial',launch_id=f'old-{i:04d}',
            seat='right',base_revision=i+1,result_revision=i+2,base_tuple=dict(participant=f'person-{i:04d}',kind='codex',incarnation=1),
            target_tuple=dict(participant='antigravity',kind='antigravity',incarnation=nn)))
    legacy=call('legacy',dict(roster=huge));emit('large-obligation-source-is-valid',legacy['error'] is None,legacy)
    out=call('summarize',dict(roster=huge,launch_cut=len(huge['launches']),receipt_cut=len(huge['receipts'])))
    emit('summary-builder-does-not-truncate-obligations','summary-bytes' in out.get('error','') and out.get('unchanged'),out)
    # Derive a valid source whose canonical summary occupies the exact byte
    # boundary. Adjust early, non-retained row identities, never pad/forge fields.
    lo,hi=1,len(huge['receipts'])
    while lo<hi:
        mid=(lo+hi+1)//2;trial=copy.deepcopy(huge);trial['receipts']=trial['receipts'][:mid]
        if len(enc(reference(trial,len(trial['launches']),mid)['summary']))<=65536:lo=mid
        else:hi=mid-1
    boundary=copy.deepcopy(huge);boundary['receipts']=boundary['receipts'][:lo]
    delta=65536-len(enc(reference(boundary,len(boundary['launches']),lo)['summary']))
    for i in range(8):
        old=f'person-{i:04d}';add=min(delta,40-len(old));new=old+'x'*add
        next(v for v in boundary['known'] if v['participant']==old)['participant']=new
        boundary['receipts'][i]['base_tuple']['participant']=new;delta-=add
    assert delta==0 and len(enc(reference(boundary,len(boundary['launches']),lo)['summary']))==65536
    legacy=call('legacy',dict(roster=boundary));emit('exact-summary-boundary-source-valid',legacy['error'] is None,legacy)
    out=call('summarize',dict(roster=boundary,launch_cut=len(boundary['launches']),receipt_cut=lo))
    emit('exact-summary-byte-bound-inclusive','result' in out and len(enc(out['result']['summary']))==65536 and out.get('unchanged'),out)
    old='person-0010';next(v for v in boundary['known'] if v['participant']==old)['participant']=old+'z';boundary['receipts'][10]['base_tuple']['participant']=old+'z'
    out=call('summarize',dict(roster=boundary,launch_cut=len(boundary['launches']),receipt_cut=lo))
    emit('one-byte-over-summary-refused','summary-bytes' in out.get('error','') and out.get('unchanged'),out)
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
            legacy=call('legacy',dict(roster=candidate));valid=legacy['error'] is None
            args,dd=arguments(candidate,0,0);out=call('verify',args)
            emit('scalar-full-tail-parity-'+label,('result' in out)==valid and out.get('unchanged'),dict(legacy=legacy,model=out))
            whole=call('summarize',dict(roster=candidate,launch_cut=len(candidate['launches']),receipt_cut=len(candidate['receipts'])))
            emit('scalar-summary-source-parity-'+label,('result' in whole)==valid and whole.get('unchanged'),dict(legacy=legacy,model=whole))
            if not valid:continue
            for rc in sorted({len(candidate['receipts'])//2,len(candidate['receipts'])}):
                loc={ident(v):n+1 for n,v in enumerate(candidate['launches'])}
                lc=max((loc[ident(x['launch_id'])] for x in candidate['receipts'][:rc]),default=0)
                out=call('summarize',dict(roster=candidate,launch_cut=lc,receipt_cut=rc))
                emit(f'scalar-cut-source-types-{label}-{rc}',out.get('result')==reference(candidate,lc,rc) and out.get('unchanged'),out)
                args,dd=arguments(candidate,lc,rc);good(f'scalar-cut-join-{label}-{rc}',args,dd)
    # Input object mutation is checked on every call, including all failures.
    badsource=copy.deepcopy(rosters[0]);badsource['unknown']=1
    out=call('summarize',dict(roster=badsource,launch_cut=0,receipt_cut=0));emit('invalid-legacy-source-refused','source-roster' in out.get('error','') and out.get('unchanged'),out)
    proc.stdin.close();code=proc.wait(timeout=30);stderr=proc.stderr.read()
    emit('probe-clean-exit',code==0 and not stderr,stderr)
print(f'{passed} passed, {failed} failed')
sys.exit(1 if failed else 0)
