# 2026-09-24 — protocol_version: 1
"""Inert agent for lifecycle delivery tests; never invokes a model."""
import json, os, re, select, subprocess, sys, tty
from pathlib import Path
a=os.environ['MERCURY_AGENT'];c=Path(os.environ['HOME'])/a;c.mkdir(exist_ok=True)
(c/'env').write_text(json.dumps(dict(os.environ)))
(c/'bootstrap').write_text('\n'.join(sys.argv[1:]))
tty.setraw(0);draft='';mode='';redraw=True
last_width=0
while True:
    width=os.get_terminal_size().columns if a=='symi' else 0
    if width!=last_width: redraw=True;last_width=width
    new=(c/'mode').read_text() if (c/'mode').exists() else 'idle'
    if new!=mode or redraw:
        mode=new;redraw=False
        if mode=='busy':screen='Working (1s · esc to interrupt)'
        elif mode=='feedback':screen='❯ '+draft+'\r\n─────────────────\r\n✻ Bug report drafted: tool issue\r\n1 to review · 2 to send · 0 to dismiss'
        elif mode=='restart-footer':screen='❯ '+draft+'\r\n─────────────────\r\n  ⏵⏵ bypass permissions on\r\n  ✔ Update installed · /restart to apply'
        elif mode=='footer':screen='❯ '+draft+'\r\n─────────────────\r\n  ⏵⏵ bypass permissions on\r\n  ✔ Update installed · Restart to update\r\n  new task? /clear to save 254.1k tokens'
        elif a=='symi':
            fresh=not (c/'inputs').exists()
            header='Welcome to SYMI CLI\r\nNew session · Local workspace\r\n' if fresh else ''
            rows=[draft[i:i+width] for i in range(0,len(draft),width)] or ['']
            if mode=='hidden' and draft:
                (c/'unconfirmed').write_text(draft)
                rows=['']
            rule='─'*width
            screen=header+'\r\n'.join([rule,*rows[-2:],rule,'Model · /repo · '+('context —' if fresh else '~89.6K / 1M')+' · Ready'])
        elif a=='claude-code':screen='❯ '+draft+'\r\n─────────────────\r\n? for shortcuts'
        else:screen='› '+draft+'\r\ngpt-test ready'
        sys.stdout.write('\x1b[2J\x1b[H'+screen);sys.stdout.flush()
    if not select.select([0],[],[],.1)[0]:continue
    for ch in os.read(0,4096).decode('utf-8','replace'):
        if mode=='feedback' and ch=='0':
            (c/'feedback-dismissed').touch(); (c/'mode').write_text('footer'); mode='footer'
        elif ch=='\x15':
            if draft.startswith('Mercury wake:'):(c/'cleared-wake').touch()
            draft=''
        elif ch=='\x05':pass
        elif ch in '\r\n':
            if (c/'drop-enter').exists():
                (c/'drop-enter').unlink(); (c/'dropped-enter').touch(); continue
            if (c/'ignore-enter').exists():continue
            with (c/'inputs').open('a') as f:f.write(draft+'\n')
            m=re.search(r'Mercury wake: read (.+?\.md) and follow',draft) or re.fullmatch(r'Read (.+?\.md) and follow if current\.',draft);draft=''
            if not m:continue
            # A real TUI removes its submitted draft before performing tool work.
            sys.stdout.write('\x1b[2J\x1b[HWorking (1s · esc to interrupt)');sys.stdout.flush()
            text=Path(m[1]).read_text();cmd=None
            if 'mercury workflow ask' in text:cmd=['ask']
            if 'mercury workflow continue' in text:cmd=['continue']
            assignment=re.search(r'mercury workflow ready --expect-assignment ([0-9a-f]{64})',text)
            if assignment and (c/'accept-role').exists():cmd=['ready','--expect-assignment',assignment[1]]
            m=re.search(r'mercury workflow ack ([0-9a-f]{64})',text)
            if m and (c/'accept').exists():cmd=['ack',m[1]]
            if cmd:
                p=subprocess.run([os.environ['MERCURY_APP']+'/bin/mercury-workflow',*cmd],capture_output=True,text=True)
                if p.returncode==0:
                    with (c/'accepted').open('a') as f:f.write(' '.join(cmd)+'\n')
        elif ch>=' ':draft+=ch
    redraw=True
