import sys
sys.dont_write_bytecode = True
from restart_fixture import *
before=(A/'state/team.json').read_bytes()
# No Claude on PATH. Only a new project can choose a different initial pair.
fresh=mkrecord('fresh','Fresh',T/'repos/fresh')
index=menu_index('fresh')
missing=dict(MERCURY_CLAUDE_BIN='', PATH=f'{SHIM}:/usr/bin:/bin')
assert not shutil.which('claude',path=missing['PATH'])
agy.write_text('#!/bin/sh\necho 1.6.1\n')
for tag,pair,wrong in [('no-claude','claude,codex',missing),('no-codex','antigravity,codex',dict(MERCURY_CODEX_BIN='/missing/codex')),('no-agy','claude,antigravity',dict(MERCURY_ANTIGRAVITY_BIN='/missing/agy'))]:
    p=launch(tag,'--agents',pair,'--select',index,env=wrong)
    check(tag,p.returncode and not p.sk and not (fresh/'state/team.json').exists() and 'launcher' in p.stderr and tag[3:] in p.stderr,p.stderr)
for tag,args in [('duplicate',['--agents','codex,codex']), ('conflict',['--agents','claude,codex','--replace','left','antigravity'])]:
    p=start(tag,*args)
    check(tag,p.returncode and not p.sk and (A/'state/team.json').read_bytes()==before,p.stderr)
p=start('existing-default',**missing)
check('existing Claude team never switches automatically',p.returncode and not p.sk and (A/'state/team.json').read_bytes()==before,p.stderr)
p=launch('fresh-invalid','--select',index,env=dict(missing,MERCURY_ANTIGRAVITY_BIN='/bin/false'))
check('invalid agy leaves project unbound',p.returncode and not p.sk and not (fresh/'state/team.json').exists(),p.stderr)
p=launch('fresh-pair','--select',index,env=missing)
assert_launch(p,'left')
if not p.returncode:
    r=jread(fresh/'state/team.json')
    check('first pair persisted',r['protocol_version']==2 and r['roster']['seats']['left']['participant']=='antigravity')
    assert_launch(launch('fresh-retry','--select',index),'left')
other=mkrecord('other','Other',T/'repos/other')
other_index=menu_index('other')
p=launch('right-first','--agents','claude,antigravity','--select',other_index,env={'MERCURY_CODEX_BIN':'/missing/codex'})
assert_launch(p,'right')
if not p.returncode:
    assert_launch(launch('right-saved','--select',other_index),'right')
p=launch('fresh-contact','--select','0',env=missing)
assert_launch(p,'left')
if not p.returncode:
    d=Path(penv(p,0)['MERCURY_COLLAB'])
    check('first contact persists provisional pair',jread(d/'state/roster.provisional.json')['seats']['left']['participant']=='antigravity')
agy.write_text(f'#!/bin/sh\ntouch "{T}/probed"\necho 1.5.29\n')
for tag,args,reason in [
    ('mixed', ['--replace','left','antigravity','--replace-seat','right','antigravity'], 'once'),
    ('invalid', ['--replace','left','codex'], 'unsupported seat or kind'),
    ('incomplete', ['--replace','left'], 'SEAT KIND')]:
    p=start(tag,*args)
    check(tag,p.returncode==2 and reason in p.stderr.splitlines()[0] and not p.sk and (A/'state/team.json').read_bytes()==before,p.stderr)
p=start('running','--replace-seat','left','antigravity')
check('requires completed shutdown',p.returncode!=0 and not p.sk and (A/'state/team.json').read_bytes()==before,p.stderr)
stop()
def refused(tag,**env):
    state=[A/'state/team.json',A/'state/workflow.json']
    previous=[f.read_bytes() for f in state]
    p=start(tag,'--replace-seat','left','antigravity',**env)
    check(tag,p.returncode!=0 and not p.sk and previous==[f.read_bytes() for f in state],p.stderr)
bad=SHIM/'bad'
bad.write_text('#!/bin/sh\necho 1.5.28\n')
bad.chmod(0o755)
refused('wrong-version',MERCURY_ANTIGRAVITY_BIN=str(bad))
refused('bound-agent',MERCURY_AGENT='codex')
refused('duplicate-permission-flag',MERCURY_ANTIGRAVITY_FLAGS='--dangerously-skip-permissions')
refused('custom-permission-override',MERCURY_ANTIGRAVITY_FLAGS='--dangerously-skip-permissions=false')
path=A/'state/live/shutdown.json'
d=jread(path)
del d['terminated_processes']
path.write_text(json.dumps(d))
refused('missing-stop-evidence')
stop()
for side,default in [('left','claude'),('right','codex')]:
    inactive={'MERCURY_'+default.upper()+'_BIN':str(T/'absent')}
    ledger=A/'state/conversations.tsv'
    previous=ledger.read_bytes()
    p=start('replace'+side,'--replace',side,'antigravity',**inactive)
    if side=='left':
        check('no phantom Claude conversation',previous==ledger.read_bytes())
    assert_launch(p,side)
    check('replacement probes agy',(T/'probed').exists())
    if p.returncode: break
    r=jread(A/'state/team.json')['roster']
    check('launch consistent',r['launch_id']==jread(A/'state/workflow.json')['launch']==penv(p,0)['MERCURY_LAUNCH_ID'])
    check('exact incarnation',str(r['seats'][side]['incarnation'])==penv(p,int(side=='right'))['MERCURY_INCARNATION'])
    p=start('relaunch'+side,**inactive)
    assert_launch(p,side)
    stop()
    p=start('restore'+side,'--replace',side,default)
    check('restore',p.returncode==0 and penv(p,0).get('MERCURY_AGENT')=='claude-code' and penv(p,1).get('MERCURY_AGENT')=='codex',p.stderr)
    stop()
for i,(pair,side) in enumerate([('antigravity,codex','left'),('claude,antigravity','right'),('antigravity,codex','left'),('claude,codex','none')]):
    p=start('pair'+str(i),'--agents',pair)
    check('saved pair '+pair,p.returncode==0,p.stderr)
    if p.returncode: break
    if side!='none': assert_launch(p,side)
    else: check('defaults restored',penv(p,0)['MERCURY_AGENT']=='claude-code' and penv(p,1)['MERCURY_AGENT']=='codex')
    stop()
p=start('nosession','--replace-seat','left','antigravity',MTEST_NS_FAIL='1')
r=jread(A/'state/team.json')['roster']
check('failed tmux creation retains selected roster',p.returncode!=0 and not p.sk and r['seats']['left']['kind']=='antigravity',p.stderr)
p=start('retry')
assert_launch(p,'left')
check('retry uses new incarnation',int(penv(p,0)['MERCURY_INCARNATION'])>r['seats']['left']['incarnation'])
print(fixture.passed,fixture.failed)
sys.exit(int(bool(fixture.failed)))
