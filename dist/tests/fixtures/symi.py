"""Exercise Symi launch and persistence using private homes and recording panes."""
import sys
sys.dont_write_bytecode = True
from restart_fixture import *

symi = SHIM/'symi'
def stub(output):
    symi.write_text('#!/bin/sh\n[ "$1" = --version ] || exit 2\necho "'+output+'"\n')
    symi.chmod(0o755)
fresh = mkrecord('garden','Garden',T/'repos/garden')
args = ('--agents','symi,codex','--select',menu_index('garden'))
for tag in ('missing','invalid'):
    if tag=='invalid':
        stub('wrong')
    p=launch(tag,*args,env={'MERCURY_SYMI_BIN':str(symi)})
    check('refuse '+tag,p.returncode and not p.sk and 'symi' in p.stderr.lower() and not (fresh/'state/team.json').exists(),p.stderr)
stub('2026.12.103')
p=launch('fresh-symi',*args,env={'MERCURY_CLAUDE_BIN':'/missing/claude'})
check('first launch',p.returncode==0,p.stderr)
if p.returncode:
    sys.exit(1)
check('saved Symi',jread(fresh/'state/team.json')['roster']['seats']['left']['kind']=='symi')
for i,(pair,seat) in enumerate([('symi,codex',0),('claude,symi',1),('claude,codex',None)]):
    stop()
    p=start('select'+str(i),'--agents',pair)
    check('switch '+pair,p.returncode==0,p.stderr)
    if p.returncode:
        sys.exit(1)
    if seat is not None:
        check('bound '+pair,penv(p,seat)['MERCURY_AGENT']=='symi' and penv(p,seat)['MERCURY_SEAT']==('left','right')[seat])
        check('launch in repo',str(symi) in pane(p,seat) and '--cwd' in pane(p,seat),pane(p,seat))
        p=start('repeat'+str(i))
        check('saved restart '+pair,p.returncode==0 and penv(p,seat)['MERCURY_AGENT']=='symi',p.stderr)
stop()
p=start('replace','--replace','left','symi')
check('replace left',p.returncode==0 and penv(p,0)['MERCURY_AGENT']=='symi',p.stderr)
print(fixture.passed,fixture.failed)
sys.exit(int(bool(fixture.failed)))
