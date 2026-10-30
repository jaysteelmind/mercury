# Audit reader failure regressions.
# Independent phase 1d probes: disposable homes/stores, immutable candidate source.
import os, sys, json, subprocess, tempfile, shutil, time, signal, fcntl, hashlib, base64
from pathlib import Path
P=Path(__file__).resolve().parent; S=Path(sys.argv[1]).resolve(); A=S/'bin/mercury-audit'; W=S/'packaging/audit/store.pl'; I=S/'packaging/audit/index.py'; results=[]
def report(name,safe,**kw):
 d=dict(name=name,safe=bool(safe),**kw);results.append(d);print(json.dumps(d),flush=True)
with tempfile.TemporaryDirectory(prefix='mc1d-') as td:
 T=Path(td); H=T/'home';H.mkdir(mode=0o700); env={'PATH':os.environ['PATH'],'HOME':str(H),'LANG':'C.UTF-8','PYTHONDONTWRITEBYTECODE':'1'}
 def call(args,extra=None,timeout=15,input=None):
  p=subprocess.Popen(list(map(str,args)),env=dict(env,**(extra or {})),stdin=subprocess.PIPE if input else subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True);start=time.monotonic();timed=False
  try:o,e=p.communicate(input=input,timeout=timeout)
  except subprocess.TimeoutExpired:timed=True;os.killpg(p.pid,signal.SIGKILL);o,e=p.communicate()
  return dict(rc=p.returncode,out=o.decode(errors='replace'),err=e.decode(errors='replace'),timeout=timed,elapsed=time.monotonic()-start)
 def audit(st,*args,**kw): return call([A,*args],extra=dict(MERCURY_AUDIT_STORE=str(st)),**kw)
 def clone(n):
  st=T/n;shutil.copytree(base,st);return st
 c=T/'mercury/projects/p';(c/'state/live').mkdir(parents=True)
 (c/'state/live/dispatch.log').write_text(''.join('2026-10-04T10:00:%02d\tedge-dispatched ALPHA-%02d target=jaiharness\n'%(i,i) for i in range(25)))
 base=T/'base'; r=audit(base,'collect','--project',c);assert r['rc']==0,r
 r=audit(base,'index');assert r['rc']==0,r
 r=audit(base,'verify');report('healthy collection/index verify control',r['rc']==0,result=r)
 # Index consistency: changing an earlier event leaves the cached terminal string unchanged.
 st=clone('stale');f=next((st/'events').rglob('*.ndjson'));before=f.read_bytes();rows=[json.loads(l) for l in before.splitlines()];target=next(e for e in rows if e['kind']=='mercury-dispatch');original=target['summary'];replacement=original.replace('ALPHA','OMEGA');assert replacement!=original
 lines=before.splitlines(keepends=True);at=next(i for i,l in enumerate(lines) if json.loads(l)['event_id']==target['event_id']);lines[at]=lines[at].replace(original.encode(),replacement.encode());f.write_bytes(b''.join(lines))
 human=audit(st,'timeline','--kind','mercury-dispatch','--limit','1');raw=audit(st,'query','--kind','mercury-dispatch','--limit','1','--json');reb=audit(st,'index','--rebuild');human2=audit(st,'timeline','--kind','mercury-dispatch','--limit','1');ver=audit(st,'verify')
 report('changed prefix cannot silently disagree between cached and rebuilt reads',all(x['rc']!=0 for x in (human,raw,reb,human2)),human=human,json_result=raw,rebuild=reb,after_rebuild=human2,verify=ver)
 # Real writer fault creates an uncommitted event; a malformed completion must not make it committed.
 st=clone('bad-commit');cap={'source':{'kind':'dispatch-log','identity':'home=/x|stream=y','generation':'1:1:0','coverage':'append-stream','format':None,'parser_version':'t'},'range':[0,3],'raw_b64':'aGkK','events':[{'discriminator':'part=1','ts':None,'home':None,'project_id':None,'task_id':None,'launch_id':None,'session_id':None,'actor':'mercury','role':None,'kind':'mercury-dispatch','labels':{},'summary':'UNCOMMITTED-EVENT','text':'x','links':{},'flags':[]}],'cursor':3}
 fault=call(['perl',W,'commit',st,'-'],extra={'MERCURY_AUDIT_FAULT':'after-events'},input=(json.dumps(cap)+'\n').encode());assert fault['rc']!=0
 r=audit(st,'timeline');report('uncommitted writer tail is hidden control','UNCOMMITTED-EVENT' not in r['out'] and r['rc']==0,result=r)
 seg=next((st/'events').rglob('*.ndjson'));log=next((st/'commits').rglob('*.log'))
 with log.open('ab') as h:h.write((json.dumps({'day_len':seg.stat().st_size})+'\n').encode())
 r=audit(st,'timeline');v=audit(st,'verify');report('invalid completion cannot publish uncommitted tail',r['rc']!=0 and 'UNCOMMITTED-EVENT' not in r['out'],result=r,verify=v)
 # Existing checked index directory is swapped immediately before SQLite's real connect.
 wrapper=T/'sqlite-swap.py';wrapper.write_text('''import os,sys,importlib.util,sqlite3
from pathlib import Path
spec=importlib.util.spec_from_file_location('candidate',sys.argv[1]);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
store=Path(sys.argv[2]);outside=Path(sys.argv[3]);real=m.sqlite3.connect;swapped=False
def connect(path,*a,**kw):
 global swapped
 if not swapped:
  swapped=True;(store/'index').rename(store/'index-held');(store/'index').symlink_to(outside,target_is_directory=True)
 return real(path,*a,**kw)
m.sqlite3.connect=connect
sys.exit(m.main(['--store',str(store),'index']))
''')
 st=clone('swap');outside=T/'outside';outside.mkdir(mode=0o700);r=call(['python3',wrapper,I,st,outside]);written=[(p.name,p.stat().st_size) for p in outside.iterdir()]
 report('SQLite stays within pinned index after directory swap',not written,result=r,outside_files=written)
 st=clone('static-link');shutil.rmtree(st/'index');(st/'index').symlink_to(outside,target_is_directory=True);r=audit(st,'index');report('preexisting index link is refused control',r['rc']!=0,result=r)
 # Status must not hold the shared store lock forever on a FIFO diagnostics cache.
 st=clone('status');r=audit(st,'register','--project',c,'--pid',str(os.getpid()));assert r['rc']==0,r
 cache=c/'state/audit/collector-state.json';backup=cache.read_bytes();cache.unlink();os.mkfifo(cache,0o600)
 p=subprocess.Popen([str(A),'status'],env=dict(env,MERCURY_AUDIT_STORE=str(st)),stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True);time.sleep(1)
 blocked=False
 with (st/'.lock').open('r+') as h:
  try:fcntl.flock(h,fcntl.LOCK_EX|fcntl.LOCK_NB);fcntl.flock(h,fcntl.LOCK_UN)
  except BlockingIOError:blocked=True
 hung=p.poll() is None
 if hung:os.killpg(p.pid,signal.SIGKILL)
 out,err=p.communicate();report('status handles FIFO without hanging or blocking writers',not hung and not blocked,hung_after_seconds=1,hung=hung,exclusive_writer_lock_blocked=blocked,rc=p.returncode,out=out.decode(),err=err.decode())
 cache.unlink();cache.write_bytes(backup);cache.chmod(0o600);r=audit(st,'status');report('normal status returns control',r['rc']==0,result=r)
 # Followed ancestors in diagnostics also bypass the regular leaf's no-symlink check.
 auditdir=c/'state/audit';auditdir.rename(c/'state/audit-held');outside=T/'outside-diagnostics';outside.mkdir(mode=0o700);(outside/'collector-state.json').write_text(json.dumps({'last_pass':'OUTSIDE-STATUS-SENTINEL','streak':0}));auditdir.symlink_to(outside,target_is_directory=True)
 r=audit(st,'status');report('status refuses a linked diagnostic ancestor','OUTSIDE-STATUS-SENTINEL' not in r['out'],result=r)
 auditdir.unlink();(c/'state/audit-held').rename(auditdir)
 # Instrument only read_rel calls to measure actual full-segment I/O, preserving all candidate behavior.
 wrapper=T/'count-reads.py';wrapper.write_text('''import sys,json,importlib.util
spec=importlib.util.spec_from_file_location('candidate',sys.argv[1]);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
real=m.read_rel;stats={'reads':0,'bytes':0}
def read(fd,rel,*a,**kw):
 b=real(fd,rel,*a,**kw)
 if rel.startswith('events/') and b is not None:stats['reads']+=1;stats['bytes']+=len(b)
 return b
m.read_rel=read
if hasattr(m,'open_rel'):
 op=m.open_rel;fo=m.os.fdopen;watched=set()
 def opened(fd,rel,*a,**kw):
  f=op(fd,rel,*a,**kw)
  if rel.startswith('events/') and f is not None:watched.add(f)
  return f
 class Counted:
  def __init__(self,f):self.f=f
  def __enter__(self):return self
  def __exit__(self,*a):return self.f.__exit__(*a)
  def __getattr__(self,n):return getattr(self.f,n)
  def read(self,*a):
   b=self.f.read(*a);stats['reads']+=1;stats['bytes']+=len(b);return b
 def wrapped(fd,*a,**kw):
  f=fo(fd,*a,**kw)
  if fd in watched:watched.remove(fd);return Counted(f)
  return f
 m.open_rel=opened;m.os.fdopen=wrapped
rc=m.main(['--store',sys.argv[2],'query','--kind','mercury-dispatch','--json','--limit',sys.argv[3]])
print(json.dumps(stats),file=sys.stderr);sys.exit(rc)
''')
 st=clone('read-count');r1=call(['python3',wrapper,I,st,'1']);r25=call(['python3',wrapper,I,st,'25']);a=json.loads(r1['err']);b=json.loads(r25['err']);seg=next((st/'events').rglob('*.ndjson'))
 report('JSON result count does not multiply whole-segment reads',a['reads']>0 and b['reads']<=a['reads']+1 and b['bytes']<=a['bytes']+seg.stat().st_size,one=a,twenty_five=b,segment_bytes=seg.stat().st_size,rcs=[r1['rc'],r25['rc']])

 # A torn final completion leaves derivative indexes ahead of the committed view.
 st=clone('torn-record-prefix');log=next((st/'commits').rglob('*.log'));rs=log.read_bytes().splitlines(keepends=True);last=json.loads(rs[-1]);log.write_bytes(b''.join(rs[:-1])+rs[-1].rstrip(b'\n'))
 r=audit(st,'query','--json');v=audit(st,'verify');before=[json.loads(l) for l in next((st/'events').rglob('*.ndjson')).read_bytes().splitlines()];expected=[e for e in before if e['event_id'] not in last['ids']]
 report('torn completion keeps exactly the earlier committed events visible',r['rc']==0 and [json.loads(l) for l in r['out'].splitlines()]==expected and v['rc']!=0,reader=r,verify=v)
 for name,folder in [('id-index','ids'),('source-index','sources')]:
  broken=T/('torn-missing-'+name);shutil.copytree(st,broken)
  # Remove all entries, including those of the still committed prefix.
  for f in (broken/folder).rglob('*.idx'):f.unlink()
  r=audit(broken,'timeline');report('torn completion still requires committed '+name,r['rc']!=0 and not r['out'],reader=r)
 st=clone('spurious-id');fake='0'*64;idx=st/'ids/00.idx'
 with idx.open('ab') as f:f.write((fake+'\n').encode())
 idx.chmod(0o600);r=audit(st,'timeline');report('without a torn completion an extra id-index entry is refused',r['rc']!=0 and not r['out'],reader=r)

 # Recomputed chains do not make a contract-invalid event or missing evidence valid.
 def recanonical(st,mutate):
  seg=next((st/'events').rglob('*.ndjson'));log=next((st/'commits').rglob('*.log'));es=[json.loads(l) for l in seg.read_bytes().splitlines()];mutate(es[0]);key=seg.stem
  canon=lambda x:json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
  inv=json.loads((st/'inventory.json').read_bytes());gen=hashlib.sha256(('maudit-v1 genesis\n%s\n%s'%(inv['store_id'],key)).encode()).hexdigest();prev=gen;lines=[];ends={};end=0
  for e in es:
   e['prev']=prev;e.pop('hash');e['hash']=hashlib.sha256(prev.encode()+b'\n'+canon(e)).hexdigest();prev=e['hash'];line=canon(e)+b'\n';lines.append(line);end+=len(line);ends[e['event_id']]=(end,prev)
  seg.write_bytes(b''.join(lines));rs=[json.loads(l) for l in log.read_bytes().splitlines()];pos=0;prev=gen
  for r in rs:
   r['prev_terminal']=prev
   if r['ids']:pos,prev=ends[r['ids'][-1]]
   r['terminal']=prev;r['day_len']=pos
  log.write_bytes(b''.join(canon(r)+b'\n' for r in rs))
 for name,mut in [('kind',lambda e:e.update(kind='zzzzzzzz-zzzzzzz')),('label',lambda e:e['labels'].update(unknown_label='bad')),('link',lambda e:e['links'].update(unknown_link='0'*64)),('link-target',lambda e:e['links'].update(parent='0'*64))]:
  st=clone('contract-'+name);recanonical(st,mut);v=audit(st,'verify');r=audit(st,'query','--json')
  report('R4 reader rejects recomputed contract-invalid '+name,v['rc']!=0 and r['rc']!=0 and not r['out'],verify=v,reader=r)
 for name,folder in [('raw','raw'),('id-index','ids'),('source-index','sources')]:
  st=clone('missing-'+name);f=next(f for f in (st/folder).rglob('*') if f.is_file());f.unlink();v=audit(st,'verify');r=audit(st,'timeline')
  report('R4 reader rejects missing '+name,v['rc']!=0 and r['rc']!=0 and not r['out'],verify=v,reader=r)
 st=clone('missing-blob');blobcap=json.loads(json.dumps(cap));raw=b'BLOB-CONTENT-'*5000;blobcap['source']['identity']='blob-parity';blobcap['range']=[0,len(raw)];blobcap['cursor']=len(raw);blobcap['raw_b64']=base64.b64encode(raw).decode();blobcap['events'][0]['text']=raw.decode()
 v=call(['perl',W,'commit',st,'-'],input=(json.dumps(blobcap)+'\n').encode());assert v['rc']==0,v
 next((st/'blobs').rglob('*.gz')).unlink();v=audit(st,'verify');r=audit(st,'query','--json')
 report('R4 reader rejects missing blob evidence',v['rc']!=0 and r['rc']!=0 and not r['out'],verify=v,reader=r)

print(str(sum(r['safe'] for r in results))+' passed, '+str(sum(not r['safe'] for r in results))+' failed')
sys.exit(1 if any(not r['safe'] for r in results) else 0)
