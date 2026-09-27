"""Source/destination usability and discovery regressions without contacting real peers."""
import contextlib,importlib.util,io,json,os,socket,sys,tempfile
from pathlib import Path
from unittest.mock import patch
sys.dont_write_bytecode=True
app=Path(sys.argv[1]).resolve();spec=importlib.util.spec_from_file_location('transfer',app/'packaging/transfer.py')
t=importlib.util.module_from_spec(spec);spec.loader.exec_module(t);passed=0;failed=0
def test(name,fn):
 global passed,failed
 try:fn();passed+=1;print('PASS '+name,flush=True)
 except Exception as e:failed+=1;print('FAIL '+name+': '+str(e)[-1800:],flush=True)
def require(ok,detail=''):
 assert ok,detail
class Screen:
 def __init__(self,answers):self.answers=iter(answers);self.text=''
 def __enter__(self):return self
 def __exit__(self,*args):pass
 def write(self,value):self.text+=value
 def flush(self):pass
 def readline(self):return next(self.answers,'q')+'\n'

peer={'instance':'a'*32,'name':'mercury-spider','host':'192.0.2.20','user':'alice','port':2222}
cat={'protocol':t.FORMAT,'instance':'a'*32,'name':'mercury-spider','projects':[{'id':'research','name':'Research','repo_name':'research','active':False}]}
with tempfile.TemporaryDirectory(prefix='mercury-picker-regression-') as tmp, patch.dict(os.environ,{'HOME':tmp}):
 home=Path(tmp)/'.mercury';home.mkdir();t.instance(home,True)
 plan={'id':'research','name':'Research','repo':str(Path(tmp)/'projects/research'),'collab':str(home/'projects/research')}
 def browse(answers,peers=None,catalog=None):
  screen=Screen(answers);out=io.StringIO()
  with patch.object(t,'Terminal',return_value=screen),patch.object(t,'discover',return_value=peers or []),patch.object(t.socket,'gethostname',return_value='tradingpi'),patch.object(t,'remote',return_value=catalog or cat) as remote,patch.object(t,'pull',return_value={'id':'research'}) as pull,patch.object(t,'destination_plan',return_value=plan),contextlib.redirect_stdout(out):
   try:t.browse(home)
   except KeyboardInterrupt:pass
  return screen.text,out.getvalue(),remote,pull
 def empty():
  text,_,remote,_=browse(['q'])
  require('This computer: mercury-tradingpi' in text,text)
  require('No other Mercury servers found' in text,text)
  require('Choose an action' in text and 'Server:' not in text,text)
  require(not remote.called,'empty list contacted SSH')
 test('empty discovery clearly labels destination and next actions',empty)
 def normal():
  text,out,remote,pull=browse(['1','1','y'],[peer])
  require(out.strip()=='research',text)
  require('Copy from' in text and 'mercury-spider' in text and 'Copy to' in text and 'mercury-tradingpi' in text,text)
  require('SSH username' not in text and 'SSH port' not in text and 'Repository destination [' not in text,text)
  require(remote.call_args.args[1:3]==('alice',2222),remote.call_args)
  require(pull.called,'did not transfer after confirmation')
 test('discovered server to project to confirmation is three choices',normal)
 def by_name():
  _,out,_,_=browse(['mercury-spider','1','y'],[peer]);require(out.strip()=='research')
 test('displayed server name selects the discovered endpoint',by_name)
 def own_label():
  text,_,remote,_=browse(['mercury-tradingpi','q']);require('this computer' in text.lower() and not remote.called,text)
 test('own discovery label explains direction without SSH',own_label)
 def own_host():
  with patch.object(t.socket,'getaddrinfo',return_value=[(socket.AF_INET,socket.SOCK_STREAM,6,'',('127.0.1.1',22))]):
   text,_,remote,_=browse(['m','server-alias','q']);require('this computer' in text.lower() and not remote.called,text)
 test('loopback hostname refused before authentication',own_host)
 def own_id():
  text,out,_,pull=browse(['1','q'],[peer],{**cat,'instance':t.instance(home)})
  require(not pull.called and not out and 'this Mercury' in text,text)
 test('authenticated local instance refused instead of empty projects',own_id)
 def own_pull():
  with patch.object(t,'remote',return_value={**cat,'instance':t.instance(home)}) as remote:
   try:t.pull(home,'alias','alice',22,'research');raise AssertionError('self pull succeeded')
   except t.TransferError as e:require('this Mercury' in str(e),str(e))
   require(remote.call_count==1,'self pull reached checkpoint/export')
 test('CLI self pull cannot checkpoint or export local projects',own_pull)
 def no_projects():
  text,_,_,pull=browse(['1','q'],[peer],{**cat,'projects':[]})
  require('mercury-spider' in text and 'alice' in text and 'No projects' in text and not pull.called,text)
 test('empty remote catalog identifies source and account',no_projects)
 def duplicate_names():
  text,out,_,_=browse(['mercury-spider','2','Research','y'],[peer,{**peer,'instance':'b'*32,'host':'192.0.2.21'}],{**cat,'instance':'b'*32})
  require('Several computers have this name' in text and out.strip()=='research',text)
 test('duplicate labels require a number and project names remain selectable',duplicate_names)
 def cancelled_copy():
  text,out,_,pull=browse(['1','1','b','q'],[peer]);require(not out and not pull.called,text)
 test('back from confirmation never starts source checkpoint or copying',cancelled_copy)
 def connection_error():
  screen=Screen(['1','q'])
  with patch.object(t,'Terminal',return_value=screen),patch.object(t,'discover',return_value=[peer]),patch.object(t,'remote',side_effect=t.TransferError('Permission denied')):
   try:t.browse(home)
   except KeyboardInterrupt:pass
  require('Permission denied' in screen.text and screen.text.count('Choose source')==2,screen.text)
 test('authentication failure returns to a labelled source picker',connection_error)

 def interfaces():
  rows=[{'name':'lan0','address':'192.0.2.10','broadcast':'192.0.2.255','multicast':True},{'name':'lan1','address':'198.51.100.10','broadcast':'198.51.100.255','multicast':True}]
  class Sock:
   def __init__(self):self.options=[];self.sends=[]
   def setsockopt(self,*args):self.options.append(args)
   def bind(self,*args):pass
   def settimeout(self,*args):pass
   def close(self):pass
   def __enter__(self):return self
   def __exit__(self,*args):pass
   def sendto(self,data,addr):self.sends.append(addr)
   def recvfrom(self,n):clock[0]+=.25;raise socket.timeout()
  listener=Sock();clock=[0];client=Sock()
  with patch.dict(os.environ,{},clear=True),patch.object(t,'network_interfaces',return_value=rows,create=True),patch.object(t.socket,'socket',return_value=listener):
   t.network_socket(True)
  joins=[args[2] for args in listener.options if args[1]==socket.IP_ADD_MEMBERSHIP]
  require(all(socket.inet_aton(r['address']) in b''.join(joins) for r in rows),joins)
  with patch.dict(os.environ,{},clear=True),patch.object(t,'network_interfaces',return_value=rows,create=True),patch.object(t,'network_socket',return_value=client),patch.object(t.time,'monotonic',side_effect=lambda:clock[0]):t.discover(home,.8)
  selected=[args[2] for args in client.options if args[1]==socket.IP_MULTICAST_IF]
  require(all(socket.inet_aton(r['address']) in selected for r in rows),selected)
  require(all((r['broadcast'],t.PORT) in client.sends for r in rows),client.sends)
 test('discovery joins and queries all local interfaces plus local broadcast',interfaces)
 def late_identity():
  fresh=Path(tmp)/'fresh';fresh.mkdir();clock=[0]
  class Sock:
   def __enter__(self):return self
   def __exit__(self,*args):pass
   def setsockopt(self,*args):pass
   def sendto(self,data,addr):self.nonce=json.loads(data)['nonce']
   def recvfrom(self,n):
    clock[0]+=.25
    return json.dumps({'protocol':'mercury-discovery-v1','kind':'offer','nonce':self.nonce,'instance':t.instance(fresh,True),'name':'mercury-local','user':'alice','port':22}).encode(),('127.0.0.1',t.PORT)
  with patch.dict(os.environ,{'MERCURY_DISCOVERY_INTERFACE':'127.0.0.1'}),patch.object(t,'network_socket',return_value=Sock()),patch.object(t.time,'monotonic',side_effect=lambda:clock[0]):
   require(t.discover(fresh,.5)==[],'first discovery listed the just-started local advertiser')
 test('first-time menu discovery excludes its concurrently created local identity',late_identity)
 def manual_options():
  with patch.object(t,'local_source',return_value=False):
   p=t.manual_source('alice@example.test:2200')
  require((p['user'],p['host'],p['port'])==('alice','example.test',2200),p)
 test('advanced address accepts explicit account and port in one field',manual_options)
print(f'TRANSFER PICKER {passed} passed, {failed} failed')
sys.exit(bool(failed))
