# 2026-09-23 — protocol_version: 1
"""Inert terminal agent: acts only after an actual submitted Mercury wake."""
import json, os, re, select, shlex, subprocess, sys, termios, time, tty
from pathlib import Path
agent, control_dir = sys.argv[1:]
control = Path(control_dir); control.mkdir(exist_ok=True)
glyph = '❯' if agent == 'claude-code' else '›'
modefile = control/'mode'; seen = ''; draft = ''
old = termios.tcgetattr(0); tty.setraw(0)
def jai_screen(mode):
    # The jaiharness CLI: composer between two pane-wide rules, a model row and the activity footer.
    rule = '─'*max(8, os.get_terminal_size(0).columns-2)
    busy = mode.startswith('busy')
    state = 'Working…' if busy else 'Ready'
    if mode in ['permission', 'busy-permission']: state += ' · Approval needed'
    footer = 'session · '+state+'      /work · '+('Esc cancel' if busy else '/session')
    screen = rule+'\r\n'+draft+'\r\n'+rule+'\r\nlocal-model · /repo      context —\r\n'+footer
    return '$ ' if mode == 'shell' else screen+('\r\n$ ' if mode == 'busy-shell' else '')
def display(mode, reset=True):
    global draft
    if reset: draft = 'Operator draft' if mode in ['draft','busy-draft'] else ''
    if agent == 'jaiharness':
        sys.stdout.write('\x1b[2J\x1b[H'+jai_screen(mode));sys.stdout.flush();return
    tail = '\r\n? for shortcuts' if agent == 'claude-code' else '\r\ngpt-test ready'
    if mode.startswith('busy'): tail = '\r\nWorking (1s · esc to interrupt)'
    if mode == 'busy-permission': tail += '\r\nAllow this command? Yes / No'
    if mode == 'busy-shell': tail += '\r\n$ '
    if mode == 'permission': tail = '\r\nAllow this command? Yes / No'
    border = '\r\n─────────────────' if agent == 'claude-code' and mode != 'shell' else ''
    screen=('$ ' if mode == 'shell' else glyph+' ')+draft+border+tail
    if mode in ['busy-before','busy-placeholder']:
        screen='Working (1s · esc to interrupt)\r\n'+glyph+' '+('\x1b[2mTry a task\x1b[0m' if mode=='busy-placeholder' else '')
    sys.stdout.write('\x1b[2J\x1b[H'+screen+'\x1b[1;3H');sys.stdout.flush()
def command(text, action):
    tail = 4 if action == 'begin' else 5
    match = re.search(r"('[^']+/bin/mercury-shutdown' '"+action+r"'(?: '[^']*'){"+str(tail)+r"})", text)
    if not match: (control/(action+'-error')).write_text('missing '+action+' command');return False
    p = subprocess.run(shlex.split(match[1]), capture_output=True, text=True)
    if p.returncode: (control/(action+'-error')).write_text(p.stderr)
    return p.returncode == 0
try:
    while True:
        mode = modefile.read_text().strip() if modefile.exists() else 'hold'
        if mode != seen: display(mode);seen = mode
        if not select.select([0], [], [], .05)[0]: continue
        data = os.read(0, 4096).decode('utf-8', errors='replace')
        redraw = False
        for char in data:
            # 2026-09-23 — protocol_version: 1: observe the actual interruption key.
            if char == '\x1b':
                with (control/'escapes').open('a') as f: f.write('Esc\n')
                if (control/'after-escape').exists():
                    mode=(control/'after-escape').read_text().strip()
                    modefile.write_text(mode);seen=mode;display(mode)
            elif char == '\x15' and agent != 'jaiharness': draft = ''; redraw = True
            elif char == '\x05': pass
            elif char in '\r\n':
                text=draft;draft=''
                display(mode, reset=False); redraw = False
                with (control/'input').open('a') as f:f.write(text+'\n')
                match = re.search(r'Mercury wake: read (.+?\.md) and follow', text)
                if not match: continue
                prompt = Path(match[1]).read_text()
                (control/'prompt').write_text(prompt)
                if 'Do not update project documentation' in prompt: continue
                if mode == 'silent': continue
                if not command(prompt, 'begin'): continue
                (control/'began').write_text('received and accepted\n')
                sys.stdout.write('\x1b[2J\x1b[H'+(jai_screen('busy') if agent == 'jaiharness' else 'Working (1s · esc to interrupt)'));sys.stdout.flush()
                if mode != 'auto': continue
                request = re.search(r'request_id: ((?:exit|docs)-[^,\s]+)',prompt)[1]
                launch = os.environ['MERCURY_LAUNCH_ID']
                collab = Path(os.environ['MERCURY_COLLAB'])
                note = collab/'notes'/agent/(('documents-' if request.startswith('docs-') else 'shutdown-')+request+'.md');note.parent.mkdir(parents=True,exist_ok=True)
                note.write_text('protocol_version: 1\nauthor: '+agent+'\nrequest_id: '+request+'\nlaunch_id: '+launch+'\n\nSaved project progress only after receiving the submitted request in the agent terminal.\n')
                if request.startswith('docs-'):
                    project_repo=Path(subprocess.check_output(['bash','-c','. "$1"; mercury_project_field "$2" repo_dir',
                        'fixture',str(Path(os.environ['MERCURY_APP'])/'bin/mercury-resolve.sh'),str(collab/'project.md')],text=True).strip())
                    (project_repo/'DOCUMENTATION.md').write_text('Project documentation saved by '+agent+' for '+request+'\n')
                (control/'documents-saved').write_text(str(note))
                command(prompt, 'acknowledge')
            # Echo input like the real terminal so delivery can verify the exact
            # rendered wake before Enter; a hidden in-memory draft is insufficient.
            elif char >= ' ': draft += char; redraw = True
        if redraw: display(mode, reset=False)
finally: termios.tcsetattr(0, termios.TCSANOW, old)
