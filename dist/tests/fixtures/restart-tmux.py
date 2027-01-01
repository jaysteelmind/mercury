import sys
sys.dont_write_bytecode = True
import activation_fixture as fixture
from activation_fixture import *
import atexit
socket=T/'socket'
atexit.register(shutil.rmtree,T)
atexit.register(lambda:run('/usr/bin/tmux','-S',socket,'kill-server'))
(SHIM/'tmux').write_text(f'#!/bin/sh\nexec /usr/bin/tmux -f /dev/null -S {socket} "$@"\n')
for name in ['agy','claude','codex','symi']:
    f=SHIM/name
    f.write_text('''#!/bin/sh
if [ "$1" = --version ]; then
  if [ "${0##*/}" = symi ]; then echo 2026.12.101; else echo 1.5.29; fi; exit; fi
case " $* " in *" debug prompt-input "*) exit 1 ;; esac
out="$MERCURY_COLLAB/$MERCURY_LAUNCH_ID.$MERCURY_SEAT"
echo "$0 $MERCURY_AGENT $MERCURY_INCARNATION" > "$out"
if [ "$MERCURY_AGENT" = antigravity ]; then
    if [ "$#" = 3 ] && [ "$1" = --dangerously-skip-permissions ] && [ "$2" = -i ] && [ -n "$3" ]; then
        echo YOLO >> "$out"
    fi
fi
"$MERCURY_APP/bin/mercury-workflow" ready >> "$out" 2>&1 && echo READY >> "$out"
case "$MERCURY_AGENT" in
  antigravity)
    rule=──────────────────────────────────────
    printf '\\033[2J\\033[H'
    printf '%s\\n>\\n%s\\n? for shortcuts    auto · Model · high\\n' "$rule" "$rule"
    IFS= read -r wake && echo "$wake" >> "$out" ;;
esac
exec sleep 180
''')
    f.chmod(0o755)
# Symi treats CR in the same input burst as text as a pasted newline.
# A canonical shell read would incorrectly submit it.
(SHIM/'symi').write_text(r'''#!/usr/bin/env python3
import os,sys,subprocess,tty,select
if '--version' in sys.argv:
    print('2026.12.102')
    sys.exit()
e=os.environ
out=open(e['MERCURY_COLLAB']+'/'+e['MERCURY_LAUNCH_ID']+'.'+e['MERCURY_SEAT'],'w',buffering=1)
print(sys.argv[0],'symi',e['MERCURY_INCARNATION'],file=out)
tty.setraw(0)
subprocess.run(['tmux','resize-window','-x','202','-y','52'],check=True)
def edit(fresh):
    for _ in range(100):
        if os.get_terminal_size().columns >= 95: break
        select.select([],[],[],.02)
    assert os.get_terminal_size().columns >= 95
    width=os.get_terminal_size().columns
    rule='─'*width
    def draw(draft):
        rows=[draft[i:i+width] for i in range(0,len(draft),width)] or ['']
        lines=['Welcome to SYMI CLI','New session · Local workspace'] if fresh else []
        print('\033[2J\033[H'+'\r\n'.join(lines+[rule,*rows[-2:],rule,'Model · /repo · '+('context —' if fresh else '~110K / 1M')+' · Ready']),end='',flush=True)
    draw('')
    data=os.read(0,4096)
    while select.select([0],[],[],.04)[0]: data+=os.read(0,4096)
    if b'\r' in data:
        print('FAIL Enter arrived as paste',file=out)
        sys.exit(1)
    draw(data.decode())
    assert os.read(0,4096)==b'\r'
    print(data.decode(),file=out)
    return data.decode()
edit(True)
subprocess.run([e['MERCURY_APP']+'/bin/mercury-workflow','ready'],stdout=out,stderr=out,check=True)
print('READY',file=out)
notice=edit(False)
if notice.endswith(' and follow if current.'):
    import re
    message=open(notice[len('Read '):-len(' and follow if current.')]).read()
    assert 'lead=symi reviewer=codex' in message and 'you (symi) are now the LEAD' in message
    assignment=re.search(r'--expect-assignment ([0-9a-f]{64})',message)[1]
    subprocess.run([e['MERCURY_APP']+'/bin/mercury-workflow','ready','--expect-assignment',assignment],stdout=out,stderr=out,check=True)
    print('ROLE ACK '+assignment,file=out)
os.execlp('sleep','sleep','180')
''')
BASE.update(MERCURY_CLAUDE_BIN=str(SHIM/'claude'),MERCURY_CODEX_BIN=str(SHIM/'codex'),MERCURY_ANTIGRAVITY_BIN=str(SHIM/'agy'),
            MERCURY_LIVE_BIN=str(src/'bin/mercury-live'),MERCURY_LAUNCH_CLAIM_WAIT_SECONDS='6',SHELL='/bin/bash',TERM='xterm')
repo=T/'repos/alpha'
repo.mkdir(parents=True)
p=run('bash',MERC,'add-project','Alpha',repo)
assert p.returncode==0,p.stderr
A=P/'alpha'
handoff=(A/'HANDOFF.md').read_bytes()
assert b'from: add-project\n' in handoff
sel=menu_index('alpha')
live=A/'state/live'
steps=[[],['--replace','left','antigravity'],[],['--replace-seat','left','claude']]
if '--without-claude' in sys.argv:
    (SHIM/'claude').rename(SHIM/'inactive')
    BASE.pop('MERCURY_CLAUDE_BIN')
    BASE['PATH']=f'{SHIM}:/usr/bin:/bin'
    assert not shutil.which('claude',path=BASE['PATH'])
    steps[1]=[]
if '--pairs' in sys.argv:
    steps=[['--agents',pair] for pair in ('claude,antigravity','antigravity,codex','claude,antigravity','claude,codex')]
if '--symi' in sys.argv:
    steps=[['--agents',pair] for pair in ('symi,antigravity','claude,symi','symi,codex','claude,codex')]
for step,opts in enumerate(steps):
    if step==1 and (SHIM/'inactive').exists():
        (SHIM/'inactive').rename(SHIM/'claude')
    if '--pairs' in sys.argv and step==1:
        # Switch a saved project from the project list after clean shutdown.
        import pty, select, fcntl, termios, struct
        master,slave=pty.openpty()
        fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',32,100,0,0))
        try:
            with subprocess.Popen(['bash',MERC],env=BASE,stdin=slave,stderr=slave,stdout=slave) as proc:
                raw=b''
                try:
                    for token,keys in [(b'Number [',b'\x1b[B'*3+b'\r'),(b'[x] Antigravity',b'\x1b[A'*3+b'\r')]:
                        while token not in raw:
                            assert select.select([master],[],[],25)[0],raw[-900:]
                            raw+=os.read(master,8192)
                        os.write(master,keys)
                    assert b'YOUR PROJECTS' in raw and b'AGENTS   /' not in raw,raw[-900:]
                    proc.wait(timeout=60)
                    p=subprocess.CompletedProcess(proc.args,proc.returncode,stderr=raw.decode(errors='replace'))
                finally:
                    if proc.poll() is None: proc.kill()
        finally:
            os.close(slave)
            os.close(master)
    else:
        p=run('bash',MERC,'--select',sel,*opts)
    print(step,p.returncode,p.stderr[-700:],flush=True)
    assert p.returncode==0
    t=jread(A/'state/team.json')['roster']
    lid=t['launch_id']
    for side in ['left','right']:
        out=A/(lid+'.'+side)
        for _ in range(200):
            if out.exists() and 'READY' in out.read_text(): break
            time.sleep(.1)
        assert out.exists(),run('tmux','list-panes').stdout
        s=out.read_text()
        print(s[:170],flush=True)
        seat=t['seats'][side]
        assert 'READY' in s and f" {seat['participant']} {seat['incarnation']}" in s
        if seat['kind']=='symi':
            note=next(p for p in live.glob('symi-start.*') if lid in p.read_text())
            text=note.read_text()
            assert 'You are symi' in text and 'MERCURY_AGENT=symi' in text and 'mercury skills index' in text
            assert str(note) in s and s.count('Read ')==1,s
            assert str(note) in run('tmux','show-buffer','-b','mercury-symi-alpha').stdout
            assert note.stat().st_mode & 0o077 == 0
        if '--pairs' in sys.argv or '--symi' in sys.argv:
            assert seat['kind']==opts[1].split(',')[int(side=='right')]
        else:
            assert seat['kind']==('codex' if side=='right' else 'antigravity' if step in (1,2) or (step==0 and '--without-claude' in sys.argv) else 'claude')
        assert str(SHIM/('agy' if seat['kind']=='antigravity' else seat['kind'])) in s
        if seat['kind']=='antigravity':
            assert 'YOLO' in s.splitlines(),'Antigravity did not receive YOLO on step '+str(step)
    if step==3: break
    assert (A/'HANDOFF.md').read_bytes()==handoff
    session=(live/'session').read_text().strip()
    panes=run('tmux','list-panes','-F','#{pane_id} #{pane_left} #{pane_top}').stdout.splitlines()
    top=sorted((int(x),i) for i,x,y in map(str.split,panes) if y=='0')
    if '--symi' in sys.argv and step==0:
        env=dict(MERCURY_COLLAB=str(A),MERCURY_LAUNCH_ID=lid,MERCURY_LEFT_PANE=top[0][1],MERCURY_RIGHT_PANE=top[1][1])
        for i,agent in enumerate(('symi','antigravity')):
            token=run('perl',src/'packaging/live-admission.pl',A,'','capture',agent,env=env)
            assert not token.returncode,token.stderr
            pane=top[i][1]
            args=['perl',src/'packaging/live-input.pl',A,'',token.stdout.strip(),agent,pane,'wake','Mercury wake: testing']
            assert run(*args,env=dict(env,MERCURY_LAUNCH_ID='old')).returncode
            run('tmux','copy-mode','-t',pane)
            assert run(*args,env=env).returncode
            run('tmux','send-keys','-t',pane,'-X','cancel')
            wake=run(*args,env=env)
            assert wake.returncode==0,(wake.stderr,run('tmux','capture-pane','-pt',pane).stdout)
            time.sleep(.1)
            assert (A/(lid+('.left','.right')[i])).read_text().splitlines().count(args[-1])==1
            print('PASS guarded wake',agent,flush=True)
    if '--symi' in sys.argv and step==2:
        # Change the actual team while the coordinator is running. No direct key helper.
        left=A/(lid+'.left')
        for _ in range(100):
            if (live/'team-watch-launch').read_text().strip()==lid and (live/'last-team-symi').exists(): break
            time.sleep(.1)
        revision=str(jread(A/'state/team.json')['revision'])
        change=run('perl',TEAM,A,'alpha','set','symi','--expect-revision',revision,'--operator-request','Symi leads and Codex reviews.',env=dict(MERCURY_LAUNCH_ID=lid))
        assert change.returncode==0,change.stderr
        for _ in range(200):
            if 'ROLE ACK ' in left.read_text(): break
            time.sleep(.1)
        receipt=jread(A/'state/workflow.json')['ready'].get('symi','missing')
        assert 'ROLE ACK '+receipt in left.read_text(),(left.read_text()[-300:],(live/'dispatch.log').read_text()[-400:])
        print('PASS coordinator delivered Symi lead assignment and recorded acknowledgement',flush=True)
    p=run(src/'bin/mercury-shutdown' ,'start',A,'alpha',session,top[0][1],top[1][1],live,lid,env=dict(TMUX=f'{socket},1,0',MERCURY_SHUTDOWN_TIMEOUT='12'))
    assert p.returncode==0,p.stderr
    for _ in range(160):
        d=jread(live/'shutdown.json') or {}
        if d.get('launch_id')==lid and d.get('phase') in ['complete','failed','incomplete']: break
        time.sleep(.1)
    print(d.get('phase'),d.get('detail'),flush=True)
    assert d['phase']=='complete',d.get('message')
print('PASS private tmux replacement and restoration')
