import sys
sys.dont_write_bytecode = True
from restart_fixture import *

stop()
team=A/'state/team.json'
workflow=A/'state/workflow.json'
old=team.read_bytes()
prior=jread(workflow)
injection=T/'trace.so'
p=run('cc','-shared','-fPIC','-o',injection,src/'tests/fixtures/sync-trace.c','-ldl')
assert p.returncode==0,p.stderr
trace=T/'trace'
p=start('barrier','--replace-seat','left','antigravity',LD_PRELOAD=str(injection),
        MTEST_SYNC_TRACE=str(trace),MTEST_FSYNC_FAIL=str(A/'state'))
check('barrier actually injected','injected' in trace.read_text(),p.stderr)
check('no panes on interrupted publication',p.returncode!=0 and not p.sk,p.stderr)
check('old roster remains authoritative',old==team.read_bytes())
bridge=jread(workflow)
check('bridge valid for previous launch',bridge['launch']==prior['launch'] and bridge['revision']==prior['revision']+1)
p=start('barrier-retry','--replace-seat','left','antigravity')
assert_launch(p,'left')
check('exactly one change after retry',len(jread(team)['roster']['receipts'])==2)
print(fixture.passed,fixture.failed)
sys.exit(int(bool(fixture.failed)))
