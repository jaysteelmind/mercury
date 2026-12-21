# Audit boundary failure regressions.
# Independent probes; all data, homes, stores and process groups are synthetic.
import sys,os,json,gzip,subprocess,tempfile,shutil,time,signal,hashlib
from pathlib import Path
P=Path(__file__).resolve().parent;S=Path(sys.argv[1]).resolve();A=S/'bin/mercury-audit';W=S/'packaging/audit/store.pl';LIB=S/'bin/mercury-audit-journal.sh';results=[]
def report(name,safe,**kw):
 d=dict(name=name,safe=bool(safe),**kw);results.append(d);print(json.dumps(d),flush=True)
with tempfile.TemporaryDirectory(prefix='mccp-') as td:
 T=Path(td);H=T/'home';H.mkdir();env={'PATH':os.environ['PATH'],'HOME':str(H),'LANG':'C.UTF-8','PYTHONDONTWRITEBYTECODE':'1'}
 def project(n):
  c=T/'mercury/projects'/n;(c/'state/live').mkdir(parents=True);return c
 def call(args,extra=None,timeout=12):
  p=subprocess.Popen(list(map(str,args)),env=dict(env,**(extra or {})),stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True);start=time.monotonic();timed=False
  try:o,e=p.communicate(timeout=timeout)
  except subprocess.TimeoutExpired:timed=True;os.killpg(p.pid,signal.SIGKILL);o,e=p.communicate()
  return dict(rc=p.returncode,out=o.decode(errors='replace'),err=e.decode(errors='replace'),timeout=timed,elapsed=time.monotonic()-start)
 def collect(c,st,extra=None,args=None):return call([A,'collect','--project',c]+(args or []),dict(MERCURY_AUDIT_STORE=str(st),**(extra or {})))
 def events(st):
  out=[]
  for f in sorted((st/'events').rglob('*.ndjson*')):
   data=gzip.decompress(f.read_bytes()) if f.suffix=='.gz' else f.read_bytes();out.extend(json.loads(l) for l in data.splitlines() if l)
  return out
 def of(st,end):return [e for e in events(st) if e['source']['identity'].endswith(end)]
 def payload(st,e):
  c=e['content']
  if c['complete_inline']:return (c['inline'] or '').encode()
  if not c.get('blob'):return b''
  key=c['blob'][7:];return gzip.decompress((st/'blobs/sha256'/key[:2]/(key+'.gz')).read_bytes())
 def values(st,end):return [payload(st,e).decode(errors='replace') for e in of(st,end) if e['kind']!='gap']
 def journal(c,kind,*args):return call(['bash','-c','. "$1"; shift; audit_journal "$@"','_',LIB,c,kind,*args])

 def aud(st,verb,*args):return call([A,verb,*args],{'MERCURY_AUDIT_STORE':str(st)})
 def reg(c,st):
  r=aud(st,'register','--project',c,'--pid',os.getpid());assert r['rc']==0,r
 def append(f,t):
  with f.open('a') as h:h.write(t)
 def allraw(st):
  data=[]
  for f in st.rglob('*'):
   if f.is_file():
    b=f.read_bytes()
    if f.suffix=='.gz':b=gzip.decompress(b)
    data.append(b)
  return b'\n'.join(data)
 def offvalues(st):return values(st,'stream=state/live/dispatch.log')
 # The unchanged tail does not establish an unchanged earlier prefix.
 c=project('tail-unchanged');st=T/'tail-store';f=c/'state/live/dispatch.log'
 old='time\tON--PREFIX\n'+''.join('time\tFILLER-%04d %s\n'%(i,'x'*60) for i in range(100));f.write_text(old);reg(c,st);assert collect(c,st)['rc']==0
 assert aud(st,'disable')['rc']==0;before=f.stat();new=old.replace('ON--PREFIX','OFF-SECRET');assert len(new)==len(old) and old[-4096:]==new[-4096:];f.write_text(new);assert aud(st,'enable')['rc']==0;append(f,'time\tON-AFTER\n');r=collect(c,st)
 report('unchanged last4KB cannot authorize an off-written earlier prefix',b'OFF-SECRET' not in allraw(st),result=r,same_inode=f.stat().st_ino==before.st_ino,unchanged_last4096=True,bytes=len(old),secret_in_actual_store=b'OFF-SECRET' in allraw(st))
 # A small on-period tail edit does not rewrite the unchanged off-period prefix.
 c=project('later-tail-edit');st=T/'later-tail-store';f=c/'state/live/dispatch.log';reg(c,st);assert aud(st,'disable')['rc']==0
 f.write_text('time\tOFF-UNCHANGED-PREFIX\ntime\tENDING-A\n');assert aud(st,'enable')['rc']==0
 with f.open('r+b') as h:h.seek(-2,2);h.write(b'B')
 r=collect(c,st);report('on-period tail edit does not expose unchanged off-period log prefix',b'OFF-UNCHANGED-PREFIX' not in allraw(st),result=r,contents=offvalues(st))
 append(f,'time\tON-AFTER-CONSERVATIVE-CLOSE\n');r=collect(c,st)
 report('resolved edited-tail exclusion ends and later appends are collected',any('ON-AFTER-CONSERVATIVE-CLOSE' in x for x in offvalues(st)),result=r)
 (c/'state/audit/collector-state.json').unlink();r=collect(c,st)
 report('edited-tail exclusion survives lost hints without exposing its off prefix',b'OFF-UNCHANGED-PREFIX' not in allraw(st),result=r)
 # The enable snapshot precedes its durable switch/marker update; ordinary log writes do not take the store lock.
 mods=T/'pause-mods';mods.mkdir();(mods/'EnablePause.pm').write_text(r'''package EnablePause;use strict;use warnings;
 BEGIN {*CORE::GLOBAL::syswrite=sub (*$;$$) {my($h,$buf,$len,$off)=@_;$len=length($buf) unless defined $len;$off//=0;my$p=readlink('/proc/self/fd/'.fileno($h))//'';
 if($p=~m{/switches[.]ndjson$} && index($buf,'"action":"enable"')>=0) {
  open(my$r,'>',$ENV{PROBE_READY}) or die $!;print {$r} "ready";close $r;
  for(1..1000){last if -e $ENV{PROBE_RELEASE};select undef,undef,undef,.01;} die 'probe release timeout' unless -e $ENV{PROBE_RELEASE};
 }
 return CORE::syswrite($h,$buf,$len,$off);};}1;
''')
 c=project('enable-window');st=T/'enable-window-store';f=c/'state/live/dispatch.log';f.write_text('time\tON-BEFORE\n');reg(c,st);assert aud(st,'disable')['rc']==0;append(f,'time\tOFF-EARLIER\n')
 ready=T/'enable-ready';release=T/'enable-release';e=dict(env,MERCURY_AUDIT_STORE=str(st),PERL5LIB=str(mods),PERL5OPT='-MEnablePause',PROBE_READY=str(ready),PROBE_RELEASE=str(release))
 proc=subprocess.Popen([str(A),'enable'],env=e,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
 try:
  until=time.monotonic()+8
  while not ready.exists() and proc.poll() is None and time.monotonic()<until:time.sleep(.01)
  assert ready.exists(),'enable pause not reached';assert (st/'DISABLED').exists();append(f,'time\tOFF-AFTER-ENABLE-SNAPSHOT\n');release.write_text('go');o,err=proc.communicate(timeout=12);assert proc.returncode==0,(o,err)
 except BaseException:os.killpg(proc.pid,signal.SIGKILL);proc.communicate();raise
 append(f,'time\tON-AFTER\n');r=collect(c,st)
 report('bytes written while DISABLED after enable snapshot remain excluded',b'OFF-AFTER-ENABLE-SNAPSHOT' not in allraw(st),result=r,enable_rc=proc.returncode,disabled_at_append=True,contents=offvalues(st))
 # The known source is temporarily absent at the enable snapshot, then returns with exactly its off version.
 c=project('absent-at-enable');st=T/'absent-store';f=c/'state/live/dispatch.log';f.write_text('time\tON-BEFORE\n');reg(c,st);assert collect(c,st)['rc']==0;assert aud(st,'disable')['rc']==0;append(f,'time\tOFF-TEMPORARILY-ABSENT\n')
 parked=T/'parked-log';f.rename(parked);assert aud(st,'enable')['rc']==0;parked.rename(f);append(f,'time\tON-AFTER\n');r=collect(c,st)
 report('unavailable end boundary does not authorize off data when same file returns',b'OFF-TEMPORARILY-ABSENT' not in allraw(st),result=r,contents=offvalues(st))

 append(f,'time\tON-AFTER-MISSING-CLOSE\n');(c/'state/audit/collector-state.json').unlink();r=collect(c,st)
 report('missing boundary is resolved durably and does not exclude later on bytes',b'OFF-TEMPORARILY-ABSENT' not in allraw(st) and any('ON-AFTER-MISSING-CLOSE' in x for x in offvalues(st)),result=r)

 c=project('absent-note');st=T/'absent-note-store';(c/'notes').mkdir();note=c/'notes/n.md';note.write_text('ON-BEFORE-NOTE\n');reg(c,st);assert collect(c,st)['rc']==0
 assert aud(st,'disable')['rc']==0;note.write_text('OFF-ABSENT-NOTE\n');parked=T/'parked-note';note.rename(parked);assert aud(st,'enable')['rc']==0;parked.rename(note);r=collect(c,st)
 report('a known snapshot absent at enable cannot expose its off version on return',b'OFF-ABSENT-NOTE' not in allraw(st),result=r)
 note.chmod(0o600);(c/'state/audit/collector-state.json').unlink();r=collect(c,st)
 report('missing snapshot exclusion survives metadata changes and lost hints',b'OFF-ABSENT-NOTE' not in allraw(st),result=r)
 note.write_text('ON-NEW-NOTE-VERSION\n');r=collect(c,st)
 report('a new snapshot version after conservative recovery is collected',b'ON-NEW-NOTE-VERSION' in allraw(st),result=r)

 mods=T/'closure-mods';mods.mkdir();(mods/'FailClosure.pm').write_text(r'''package FailClosure;use strict;use warnings;use Errno qw(EIO);
 BEGIN {*CORE::GLOBAL::syswrite=sub (*$;$$) {my($h,$buf,$len,$off)=@_;my$p=readlink('/proc/self/fd/'.fileno($h))//'';
 if($p=~m{/enable-boundaries/}){$!=EIO;return undef} return CORE::syswrite($h,$buf,defined $len?$len:length($buf),$off//0);};}1;''')
 c=project('closure-failure');st=T/'closure-failure-store';f=c/'state/live/dispatch.log';reg(c,st);assert aud(st,'disable')['rc']==0;f.write_text('time\tOFF-CLOSURE-FAILURE\n')
 r=call([A,'enable'],{'MERCURY_AUDIT_STORE':str(st),'PERL5LIB':str(mods),'PERL5OPT':'-MFailClosure'});blocked=collect(c,st)
 report('failed closing-boundary publication leaves collection paused',r['rc']!=0 and (st/'ENABLING').exists() and b'OFF-CLOSURE-FAILURE' not in allraw(st),result=r,collect=blocked)
 r=aud(st,'enable');append(f,'time\tON-AFTER-CLOSURE-RETRY\n');v=collect(c,st)
 report('enable retry repairs its boundary and resumes without leaking off bytes',r['rc']==0 and not (st/'ENABLING').exists() and b'OFF-CLOSURE-FAILURE' not in allraw(st) and any('ON-AFTER-CLOSURE-RETRY' in x for x in offvalues(st)),enable=r,collect=v)
 (mods/'FailEnableCleanup.pm').write_text(r'''package FailEnableCleanup;use strict;use warnings;use Errno qw(EIO);
 BEGIN {*CORE::GLOBAL::unlink=sub (@) {if(grep{$_ eq 'ENABLING'}@_){$!=EIO;return 0}return CORE::unlink(@_);};}1;''')
 c=project('closure-cleanup');st=T/'closure-cleanup-store';f=c/'state/live/dispatch.log';reg(c,st);assert aud(st,'disable')['rc']==0;f.write_text('time\tOFF-CLEANUP\n')
 r=call([A,'enable'],{'MERCURY_AUDIT_STORE':str(st),'PERL5LIB':str(mods),'PERL5OPT':'-MFailEnableCleanup'});assert r['rc']!=0 and (st/'ENABLING').exists(),r
 append(f,'time\tON-AFTER-PUBLISHED-BOUNDARY\n');r=aud(st,'enable');v=collect(c,st)
 report('enable retry reuses its published boundary instead of extending the gap',r['rc']==0 and any('ON-AFTER-PUBLISHED-BOUNDARY' in x for x in offvalues(st)) and b'OFF-CLEANUP' not in allraw(st),enable=r,collect=v)

 # Lost closure metadata must not make the advertised repair command silently do nothing.
 closure=next((st/'enable-boundaries').glob('*.json'));closure.unlink();r=aud(st,'enable');v=collect(c,st)
 report('enable repairs a missing closing boundary even after marker cleanup',r['rc']==0 and v['rc']==0 and b'OFF-CLEANUP' not in allraw(st),enable=r,collect=v)
 closure.write_text('{}\n');closure.chmod(0o600);r=aud(st,'enable');v=collect(c,st)
 report('enable refuses a damaged saved boundary instead of reporting already on',r['rc']!=0 and (st/'ENABLING').exists() and b'OFF-CLEANUP' not in allraw(st),enable=r,collect=v)

 c=project('cancel-failed-enable');st=T/'cancel-enable-store';f=c/'state/live/dispatch.log';reg(c,st);assert aud(st,'disable')['rc']==0;f.write_text('time\tOFF-CANCELLED-ENABLE\n')
 bad=call([A,'enable'],{'MERCURY_AUDIT_STORE':str(st),'PERL5LIB':str(mods),'PERL5OPT':'-MFailClosure'});assert bad['rc']!=0,bad
 assert aud(st,'disable')['rc']==0;append(f,'time\tOFF-SECOND-DISABLE\n');assert aud(st,'enable')['rc']==0;append(f,'time\tON-AFTER-CANCELLED-ENABLE\n');v=collect(c,st)
 report('disable after a failed enable remains recoverable on the next enable',v['rc']==0 and b'OFF-CANCELLED-ENABLE' not in allraw(st) and b'OFF-SECOND-DISABLE' not in allraw(st) and any('ON-AFTER-CANCELLED-ENABLE' in x for x in offvalues(st)),collect=v)

 # Unknown history must not be promoted to on-period backlog merely by late registration.
 st=T/'unknown-store';known=project('known-before-off');reg(known,st);assert aud(st,'disable')['rc']==0
 c=project('new-while-off');(c/'notes').mkdir();(c/'HANDOFF.md').write_text('OFF-NEW-HANDOFF\n');note=c/'notes/n.md';note.write_text('OFF-NEW-NOTE\n');f=c/'state/live/dispatch.log';f.write_text('t\tOFF-NEW-LOG\n')
 assert aud(st,'enable')['rc']==0;append(f,'t\tUNCERTAIN-FIRST-ON\n');r=collect(c,st)
 report('R1 a project first seen after off excludes uncertain existing content',r['rc']==0 and b'OFF-NEW-' not in allraw(st) and any(e['kind']=='gap' and e['labels'].get('gap_reason')=='audit-off' for e in events(st)),result=r)
 append(f,'t\tON-AFTER-FIRST-OBSERVATION\n');note.write_text('ON-NEW-CONTENT-VERSION\n');r=collect(c,st)
 report('R1 later appends and new file versions resume after the first observation',r['rc']==0 and b'ON-AFTER-FIRST-OBSERVATION' in allraw(st) and b'ON-NEW-CONTENT-VERSION' in allraw(st),result=r)
 (c/'state/audit/collector-state.json').unlink();r=collect(c,st)
 report('R1 first-observation exclusions survive lost hints',r['rc']==0 and b'OFF-NEW-' not in allraw(st),result=r)
 c=project('old-unseen-after-off');f=c/'state/live/dispatch.log';f.write_text('t\tUNKNOWN-AGE-HISTORY\n');r=collect(c,st)
 report('R1 unknown-age history after a past off interval is conservatively skipped too',r['rc']==0 and b'UNKNOWN-AGE-HISTORY' not in allraw(st),result=r)
 st=T/'unknown-no-off-store';c=project('unseen-without-off');f=c/'state/live/dispatch.log';f.write_text('t\tON-WITH-NO-OFF-HISTORY\n');r=collect(c,st)
 report('R1 a first project with no off history still collects its backlog',r['rc']==0 and b'ON-WITH-NO-OFF-HISTORY' in allraw(st),result=r)
 st=T/'started-off-store';assert aud(st,'disable')['rc']==0;c=project('started-while-off');f=c/'state/live/dispatch.log';f.write_text('t\tOFF-BEFORE-LAUNCH-MARK\n')
 assert aud(st,'offmark','--project',c,'--action','start','--launch','off-launch')['rc']==0;reg(c,st);append(f,'t\tOFF-AFTER-LAUNCH-MARK\n');assert aud(st,'enable')['rc']==0;append(f,'t\tON-AFTER-ENABLE-STARTED\n');r=collect(c,st)
 report('R2 late off-start mark cannot legitimize earlier unknown off bytes',r['rc']==0 and b'OFF-BEFORE-LAUNCH-MARK' not in allraw(st) and b'OFF-AFTER-LAUNCH-MARK' not in allraw(st) and b'ON-AFTER-ENABLE-STARTED' in allraw(st),result=r)
 # A missing/damaged closing boundary is a visible outage, then durable recovery health.
 for damage in ('missing','damaged'):
  st=T/('observable-'+damage);c=project('observable-'+damage);f=c/'state/live/dispatch.log';f.write_text('t\tON-BEFORE\n');reg(c,st);assert collect(c,st)['rc']==0
  assert aud(st,'disable')['rc']==0;append(f,'t\tOFF-OUTAGE-SECRET\n');assert aud(st,'enable')['rc']==0
  closure=next((st/'enable-boundaries').glob('*.json'));saved=closure.read_bytes()
  if damage=='missing':closure.unlink()
  else:closure.write_text('{}\n')
  r=collect(c,st);rr=collect(c,st);status=aud(st,'status');state=json.loads((c/'state/audit/collector-state.json').read_text())
  report('R3 '+damage+' closure records failed passes and an explicit status warning',r['rc']!=0 and rr['rc']!=0 and state.get('streak',0)>=2 and 'boundary' in state.get('last_error','') and 'incomplete' in status['out'],status=status,state=state)
  # Restore the exact saved metadata, representing successful explicit repair of damaged evidence.
  if damage=='damaged':closure.write_bytes(saved)
  assert aud(st,'enable')['rc']==0;append(f,'t\tON-AFTER-OUTAGE-REPAIR\n');r=collect(c,st)
  health=[e for e in events(st) if e['kind']=='health' and 'recovered' in str(e.get('labels')) and 'boundary' in str(e.get('labels'))]
  report('R3 '+damage+' closure recovery commits health and resumes without off data',r['rc']==0 and health and b'OFF-OUTAGE-SECRET' not in allraw(st) and b'ON-AFTER-OUTAGE-REPAIR' in allraw(st),result=r)

 # r4: first observation belongs at registration, before on-period writes; never use timestamps as proof.
 # All five content classes, with an external inbox and Claude root, share the same boundary.
 def content_paths(c,name):
  (c/'notes').mkdir(exist_ok=True)
  inbox=T/('inbox-'+name);(inbox/'codex').mkdir(parents=True)
  conf=T/('claude-'+name);cd=conf/'projects'/str(c).replace('/','-').replace('.','-');cd.mkdir(parents=True)
  return {'dispatch':c/'state/live/dispatch.log','handoff':c/'HANDOFF.md','note':c/'notes/n.md','inbox':inbox/'codex/w.md','claude':cd/'session.jsonl'},dict(MERCURY_INBOX_DIR=str(inbox),CLAUDE_CONFIG_DIR=str(conf))
 def write_content(paths,tag):
  append(paths['dispatch'],'time\t'+tag+'-dispatch\n')
  for key in ('handoff','note','inbox'):paths[key].write_text(tag+'-'+key+'\n')
  append(paths['claude'],json.dumps({'type':'user','uuid':tag,'timestamp':'2026-10-05T10:00:00.000Z','message':{'role':'user','content':tag+'-claude'}})+'\n')
 def reg_extra(c,st,extra):return call([A,'register','--project',c,'--pid',os.getpid()],dict(MERCURY_AUDIT_STORE=str(st),**extra))
 def marks(c,st,action,launch,env_off=False):return call([A,'offmark','--project',c,'--action',action,'--launch',launch],dict(MERCURY_AUDIT_STORE=str(st),**({'MERCURY_AUDIT':'0'} if env_off else {})))
 def lost(c):
  (c/'state/audit/collector-state.json').unlink(missing_ok=True)
 for preexisting in (False,True):
  name='late-reg-'+str(preexisting).lower();st=T/(name+'-store');assert aud(st,'disable')['rc']==0
  if preexisting:
   c=project(name);paths,extra=content_paths(c,name);write_content(paths,'OFF-LATE-REG')
  assert aud(st,'enable')['rc']==0
  if not preexisting:c=project(name);paths,extra=content_paths(c,name)
  assert reg_extra(c,st,extra)['rc']==0
  before=allraw(st)
  report('F1 registration observes metadata without collecting content '+name,b'OFF-LATE-REG' not in before and not any(e['kind'] not in ('health',) for e in events(st)))
  write_content(paths,'ON-REGISTERED');r=collect(c,st,extra)
  data=allraw(st);report('F1 all five content classes written after registration are collected '+name,r['rc']==0 and all(('ON-REGISTERED-'+k).encode() in data for k in paths) and b'OFF-LATE-REG' not in data,result=r)
  lost(c);r=collect(c,st,extra);data=allraw(st)
  report('F1 registration boundary survives hint loss '+name,r['rc']==0 and all(('ON-REGISTERED-'+k).encode() in data for k in paths) and b'OFF-LATE-REG' not in data,result=r)
 # First discovery cannot distinguish a genuinely new project from one filled while off and registered late.
 c=project('unknown-age-wording');st=T/'wording-store';assert aud(st,'disable')['rc']==0;assert aud(st,'enable')['rc']==0
 f=c/'state/live/dispatch.log';f.write_text('t\tUNKNOWN-AGE-SECRET\n');r=collect(c,st)
 gaps=[e for e in events(st) if e['kind']=='gap' and e['source']['identity'].endswith('stream=state/live/dispatch.log')]
 report('F1 ambiguous first discovery records policy uncertainty, not a false proven-off claim',r['rc']==0 and gaps and all('unknown age at first observation' in e['labels'].get('detail','') and 'pre-disable prefix' not in e['labels'].get('detail','') for e in gaps) and b'UNKNOWN-AGE-SECRET' not in allraw(st),gaps=[e['labels'] for e in gaps])
 # A stop for a launch is never a global enable, for either scoped or legacy records.
 for legacy in (False,True):
  name='after-stop-'+str(legacy).lower();st=T/(name+'-store');assert aud(st,'disable')['rc']==0;c=project(name);paths,extra=content_paths(c,name)
  assert marks(c,st,'start','session')['rc']==0;assert marks(c,st,'stop','session')['rc']==0
  if legacy:
   off=c/'state/audit/off.ndjson';rows=[json.loads(x) for x in off.read_text().splitlines()]
   for row in rows:row.pop('scope',None)
   off.write_text(''.join(json.dumps(x)+'\n' for x in rows))
  write_content(paths,'OFF-AFTER-STOP');assert aud(st,'enable')['rc']==0;r=collect(c,st,extra)
  report('F2 global off dominates a stopped session for all content classes '+name,r['rc']==0 and b'OFF-AFTER-STOP' not in allraw(st),result=r)
  lost(c);write_content(paths,'ON-AFTER-OBSERVATION');r=collect(c,st,extra);data=allraw(st)
  report('F2 exclusions survive hint loss and later on writes resume '+name,r['rc']==0 and b'OFF-AFTER-STOP' not in data and all(('ON-AFTER-OBSERVATION-'+k).encode() in data for k in paths),result=r)
 # Independent intervals compose by union, including an environment-off launch spanning global enable.
 for order in ('launch-first','global-first','two-launches'):
  c=project('overlap-'+order);st=T/('overlap-'+order+'-store');f=c/'state/live/dispatch.log';f.write_text('t\tON-BEFORE-OVERLAP\n');reg(c,st)
  if order=='global-first':assert aud(st,'disable')['rc']==0
  assert marks(c,st,'start','env-one',True)['rc']==0;append(f,'t\tOFF-FIRST-OVERLAP\n')
  if order=='launch-first':assert aud(st,'disable')['rc']==0
  elif order=='two-launches':assert marks(c,st,'start','env-two',True)['rc']==0
  if order=='two-launches':assert marks(c,st,'stop','env-one',True)['rc']==0
  else:assert aud(st,'enable')['rc']==0
  append(f,'t\tOFF-AFTER-INNER-END\n')
  assert marks(c,st,'stop','env-two' if order=='two-launches' else 'env-one',True)['rc']==0
  append(f,'t\tON-AFTER-OVERLAP\n');r=collect(c,st);lost(c);rr=collect(c,st);data=allraw(st)
  report('F2 independent off intervals preserve the union '+order,r['rc']==rr['rc']==0 and b'OFF-FIRST-OVERLAP' not in data and b'OFF-AFTER-INNER-END' not in data and b'ON-BEFORE-OVERLAP' in data and b'ON-AFTER-OVERLAP' in data,result=r)

 # Registration must not claim a boundary if another pass owns it or the writer cannot save it.
 st=T/'register-busy-store';assert aud(st,'disable')['rc']==0;assert aud(st,'enable')['rc']==0;c=project('register-busy')
 ready=T/'reg-ready';release=T/'reg-release';e=dict(env,MERCURY_AUDIT_STORE=str(st),MERCURY_AUDIT_COLLECT_PAUSE='after-progress:'+str(ready)+':'+str(release))
 proc=subprocess.Popen([str(A),'collect','--project',str(c)],env=e,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
 try:
  until=time.monotonic()+8
  while not ready.exists() and proc.poll() is None and time.monotonic()<until:time.sleep(.01)
  assert ready.exists(),'registration lock pause not reached'
  r=aud(st,'register','--project',c,'--pid',os.getpid())
  report('F1 busy registration returns a diagnostic instead of pretending it observed a boundary',r['rc']!=0 and 'retry registration' in r['err'],result=r)
  release.write_text('go');out,err=proc.communicate(timeout=12);assert proc.returncode==0,(out,err)
 except BaseException:os.killpg(proc.pid,signal.SIGKILL);proc.communicate();raise
 reg(c,st);(c/'state/live/dispatch.log').write_text('t\tON-AFTER-REGISTER-RETRY\n');r=collect(c,st)
 report('F1 retry after a busy registration establishes a working boundary',r['rc']==0 and b'ON-AFTER-REGISTER-RETRY' in allraw(st),result=r)
 st=T/'register-failed-store';assert aud(st,'disable')['rc']==0;assert aud(st,'enable')['rc']==0;c=project('register-failed')
 stub=T/'fail-commit.pl';stub.write_text('exit 1 if $ARGV[0] eq "commit"; exec "perl", '+json.dumps(str(W))+', @ARGV;\n')
 r=call([A,'register','--project',c,'--pid',os.getpid()],dict(MERCURY_AUDIT_STORE=str(st),MERCURY_AUDIT_STORE_PL=str(stub)))
 report('F1 a failed metadata commit cannot acknowledge registration observation',r['rc']!=0 and 'retry registration' in r['err'] and not any(e['summary']=='collector off-interval marker' for e in events(st)),result=r)
 reg(c,st);(c/'state/live/dispatch.log').write_text('t\tON-AFTER-FAILED-REGISTER-RETRY\n');r=collect(c,st)
 report('F1 registration retry commits its boundary after a writer failure',r['rc']==0 and b'ON-AFTER-FAILED-REGISTER-RETRY' in allraw(st),result=r)
 # Equal millisecond timestamps must not reorder a real start/stop or alias two launch scopes.
 for ended in (False,True):
  name='same-ms-'+str(ended).lower();c=project(name);st=T/(name+'-store');f=c/'state/live/dispatch.log';f.write_text('t\tON-BEFORE-SAME-MS\n');reg(c,st)
  assert marks(c,st,'start','first',True)['rc']==0;append(f,'t\tOFF-SAME-MS-FIRST\n');assert marks(c,st,'start','second',True)['rc']==0
  append(f,'t\tOFF-SAME-MS-SECOND\n')
  if ended:
   assert marks(c,st,'stop','first',True)['rc']==0;assert marks(c,st,'stop','second',True)['rc']==0
  off=c/'state/audit/off.ndjson';rows=[json.loads(x) for x in off.read_text().splitlines()]
  for row in rows:row['ts']='2026-10-05T11:00:00.000Z'
  off.write_text(''.join(json.dumps(x)+'\n' for x in rows))
  if not ended:assert collect(c,st)['rc']==0 # documented crash recovery at on-period observation
  append(f,'t\tON-AFTER-SAME-MS\n');r=collect(c,st);lost(c);rr=collect(c,st);data=allraw(st)
  report('F2 equal timestamps preserve record order and distinct interval evidence '+name,r['rc']==rr['rc']==0 and b'ON-BEFORE-SAME-MS' in data and b'ON-AFTER-SAME-MS' in data and b'OFF-SAME-MS-' not in data,result=r)

print(str(sum(r['safe'] for r in results))+' passed, '+str(sum(not r['safe'] for r in results))+' failed')
sys.exit(1 if any(not r['safe'] for r in results) else 0)
