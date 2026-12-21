"""Native owned-process observations; no provider, tmux, workflow or input authority."""
import copy, json, os, signal, shutil, subprocess, sys, tempfile, time
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve();passed=failed=0
DRIVER=r'''
use strict;use warnings;use JSON::PP;use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC alarm);
my $j=JSON::PP->new->utf8->canonical;my $a=$j->decode(do{local $/;<STDIN>});my $out;
eval {
 require "$ARGV[0]/packaging/input-process.pl";
 if($a->{proc_pid_chain}) {
  my $original=\&MercuryInputProcess::bytes;no warnings 'redefine';
  *MercuryInputProcess::bytes=sub {
   return $original->(@_) unless $_[1]=~/\/status\z/;
   return "Name:\tfixture\n" if $a->{proc_pid_chain} eq 'missing';
   return 'NSpid:'."\t".($a->{proc_pid_chain} eq 'double'?"$$\t$$":sprintf('%d',1+$$))."\n";
  };
 }
 if($a->{changing_directory_links}) {
  my $original=\&MercuryInputProcess::meta;my $counter=0;no warnings 'redefine';
  *MercuryInputProcess::meta=sub {my $r=$original->(@_);$r->{links}=100+(++$counter) if $r && ($r->{mode}&0170000)==0040000;return $r};
 }
 if($a->{hidden_pid}) {
  my $original=\&MercuryInputProcess::directory;no warnings 'redefine';
  *MercuryInputProcess::directory=sub {return undef if $_[0] eq '/proc/'.$a->{hidden_pid};return $original->(@_)};
 }
 my $end=clock_gettime(CLOCK_MONOTONIC)+($a->{remaining}//1);
 if($a->{outer_alarm}) {$SIG{ALRM}=sub {die 'outer-process-deadline'};alarm($a->{outer_alarm})}
 if($a->{op} eq 'self') {$out=MercuryInputProcess::sample_self($end);$out->{fixture_pid}=0+$$}
 elsif($a->{op} eq 'sample') {$out=MercuryInputProcess::sample($a->{pid},$end)}
 elsif($a->{op} eq 'absence') {$out=MercuryInputProcess::prove_absence($a->{expected},$end)}
 elsif($a->{op} eq 'repeat') {
  my @before=glob('/proc/'.$$.'/fd/*');my @results;
  for(1..($a->{count}//20)) {push @results,MercuryInputProcess::sample_self($end)}
  my @after=glob('/proc/'.$$.'/fd/*');my $alarm=alarm(0);
  $out={status=>'repeated',results=>\@results,fd_delta=>scalar(@after)-scalar(@before),alarm_left=>$alarm};
 }
 elsif($a->{op} eq 'parse') {$out={status=>'parsed',result=>MercuryInputProcess::parse_stat($a->{raw},$a->{pid})}}
 else {die 'unsupported fixture operation'}
 1;
} or $out={status=>'fixture-error',reason=>"$@"};
print $j->encode($out);
'''
def check(name,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+name,flush=True)
 else:failed+=1;print('FAIL '+name+' '+str(detail)[-700:],flush=True)

with tempfile.TemporaryDirectory(prefix='mercury-process-') as td:
 home=Path(td);env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),AGY_CLI_DISABLE_AUTO_UPDATE='true')
 def run(op,root=ROOT,**kw):
  r=subprocess.run(['perl','-e',DRIVER,str(root)],input=json.dumps(dict(op=op,**kw)),env=env,text=True,capture_output=True,timeout=4)
  return json.loads(r.stdout) if r.returncode==0 else dict(status='process-error',code=r.returncode,reason=r.stderr)
 def patch(name,marker,code):
  root=home/('patched-'+name);shutil.copytree(ROOT/'packaging',root/'packaging');p=root/'packaging/input-process.pl';s=p.read_text();assert s.count(marker)==1;p.write_text(s.replace(marker,marker+'\n'+code));return root
 r=run('self');check('process-module-loads',r.get('status')!='fixture-error',r)
 if r.get('status')=='fixture-error':print(f'{passed} passed; {failed} failed');sys.exit(1)
 if sys.platform!='linux':
  check('unsupported-platform-refuses',r.get('status')=='unavailable' and 'platform-unqualified' in r.get('detail',''),r)
  print(f'{passed} passed; {failed} failed');sys.exit(bool(failed))
 check('self-is-actual-calling-helper',r.get('status')=='observed' and r.get('process',{}).get('pid')==r.get('fixture_pid') and r.get('state')=='present',r)
 check('self-clock-and-start-share-domain',r.get('process',{}).get('start','').startswith(r.get('clock',{}).get('id','missing')+':start:'),r)
 check('native-identity-preserves-numeric-types',type(r.get('process',{}).get('pid')) is int and type(r.get('clock',{}).get('now')) in [int,float],r)
 repeated=run('repeat');items=repeated.get('results',[])
 check('owned-helper-repeated-observations-keep-identity-and-resources',len(items)==20 and all(x.get('status')=='observed' and x.get('process')==items[0].get('process') for x in items) and repeated.get('fd_delta')==0 and repeated.get('alarm_left')==0,repeated)
 changed=run('self',changing_directory_links=True)
 check('directory-child-count-is-not-process-identity',changed.get('status')=='observed',changed)
 for chain in ['double','missing','wrong']:
  sample=run('self',proc_pid_chain=chain)
  check('proc-view-pid-namespace-refused-'+chain,sample.get('status')=='unavailable' and 'proc-pid-namespace-mismatch' in sample.get('detail',''),sample)
 if r.get('status')!='observed':print(f'{passed} passed; {failed} failed');sys.exit(1)
 expected=r['process'];dead=run('absence',expected=expected)
 check('completed-helper-is-proved-absent',dead.get('status')=='absent' and dead.get('proof')==dict(state='absent',process=expected),dead)
 child=subprocess.Popen([sys.executable,'-u','-c','import sys;print("ready",flush=True);sys.stdin.read()'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,env=env,text=True)
 try:
  assert child.stdout.readline().strip()=='ready';first=run('sample',pid=child.pid);second=run('sample',pid=child.pid)
  check('real-owned-child-is-observed',first.get('status')=='observed' and first.get('state')=='present' and first.get('process',{}).get('pid')==child.pid,first)
  check('process-start-stable-across-observations',first.get('process')==second.get('process') and second.get('clock',{}).get('now',-1)>=first.get('clock',{}).get('now',0),second)
  if first.get('status')!='observed':print(f'{passed} passed; {failed} failed');sys.exit(1)
  identity=first['process'];r=run('absence',expected=identity)
  check('live-worker-never-proved-absent',r.get('status')=='present' and 'proof' not in r and child.poll() is None,r)
  r=run('absence',expected=identity,hidden_pid=child.pid)
  check('missing-proc-view-with-live-kernel-pid-is-not-absence',r.get('status')=='unavailable' and 'proof' not in r and child.poll() is None,r)
  stale=copy.deepcopy(identity);prefix,ticks=stale['start'].rsplit(':start:',1);stale['start']=prefix+':start:'+str(int(ticks)+1);r=run('absence',expected=stale)
  check('different-exact-start-is-not-the-old-worker',r.get('status')=='absent' and r.get('proof',{}).get('process')==stale and r.get('evidence',{}).get('kind')=='process-replaced',r)
  for field in ['boot','pidns','timens']:
   wrong=copy.deepcopy(identity)
   parts=wrong['start'].split(':');index={'boot':1,'pidns':3,'timens':5}[field];parts[index]='00000000-0000-0000-0000-000000000000' if field=='boot' else str(int(parts[index])+1);wrong['start']=':'.join(parts)
   r=run('absence',expected=wrong);check('foreign-'+field+'-is-not-absence',r.get('status')=='unavailable' and 'proof' not in r and 'clock-domain-changed' in r.get('detail',''),r)
  for bad in [dict(pid=str(child.pid),start=identity['start']),dict(pid=child.pid,start='supplied-worker'),dict(pid=child.pid,start=7),dict(pid=child.pid,start=identity['start'],absent=True)]:
   r=run('absence',expected=bad);check('malformed-identity-cannot-prove-absence',r.get('status')=='unavailable' and 'proof' not in r,r)
  for pid in [-1,0,'1','../self',None,True]:
   r=run('sample',pid=pid);check('invalid-pid-refused',r.get('status')=='unavailable',r)
  r=run('sample',pid=child.pid,remaining=-1);check('expired-budget-does-not-probe',r.get('status')=='unavailable' and 'deadline' in r.get('detail',''),r)
  mut=patch('slow','# INPUT_PROCESS_READ','Time::HiRes::sleep(2);')
  start=time.monotonic();r=run('sample',pid=child.pid,remaining=.08,root=mut)
  check('deadline-interrupts-native-read',r.get('status')=='unavailable' and time.monotonic()-start<.7 and 'deadline' in r.get('detail',''),r)
  start=time.monotonic();repeated=run('repeat',remaining=.08,count=3,root=mut)
  check('timeouts-close-descriptors-and-do-not-refresh-budget',repeated.get('status')=='repeated' and all(x.get('status')=='unavailable' for x in repeated.get('results',[])) and repeated.get('fd_delta')==0 and repeated.get('alarm_left')==0 and time.monotonic()-start<.7,repeated)
  start=time.monotonic();r=run('sample',pid=child.pid,remaining=2,outer_alarm=.06,root=mut)
  check('inherited-alarm-is-not-extended',r.get('status')!='observed' and time.monotonic()-start<.7,r)
  check('observations-do-not-signal-live-worker',child.poll() is None)
  child.stdin.close();child.wait(timeout=3);r=run('absence',expected=identity)
  check('reaped-child-proves-exact-old-worker-absence',r.get('status')=='absent' and r.get('proof')==dict(state='absent',process=identity),r)
 finally:
  if child.poll() is None:child.terminate();child.wait(timeout=3)
 # Unreaped exit remains a visible identity. Never infer absence from zombie state.
 zombie=subprocess.Popen([sys.executable,'-c','import os,sys;sys.stdin.read();os._exit(0)'],stdin=subprocess.PIPE,env=env)
 before=run('sample',pid=zombie.pid)
 zombie.stdin.close()
 until=time.monotonic()+2
 while time.monotonic()<until:
  try:
   if Path('/proc',str(zombie.pid),'stat').read_text().rsplit(')',1)[1].split()[0]=='Z':break
  except FileNotFoundError:break
  time.sleep(.01)
 try:
  r=run('absence',expected=before['process']);check('zombie-is-not-proved-absent',r.get('status') in ['present','unavailable'] and 'proof' not in r,r)
 finally:zombie.wait(timeout=3)
 # The process name may contain parentheses/newlines; only the fixed numeric tail supplies start time.
 raw='123 (odd ) name\nwith (parens)) S '+' '.join(['1']*18+['98765']+['1']*30)+'\n'
 r=run('parse',pid=123,raw=raw);check('stat-parser-handles-real-comm-delimiters',r.get('status')=='parsed' and r.get('result',{}).get('ticks')=='98765',r)
 for raw in ['123 no-parentheses S 1','124 (other) S '+'1 '*60,'123 (name) S '+'1 '*18+'bad '+'1 '*30]:
  r=run('parse',pid=123,raw=raw);check('malformed-stat-refuses',r.get('status')=='fixture-error',r)
 print(f'{passed} passed; {failed} failed')
 sys.exit(bool(failed))
