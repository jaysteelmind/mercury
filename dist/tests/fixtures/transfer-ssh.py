# 2026-09-27 — protocol_version: 1
"""Project import over SSH (P2) against a real private sshd on loopback.

Every remote session is pinned by its authorized key to a disposable HOME and PATH, so neither side
ever reads the real home. The client uses a PATH ssh wrapper that adds this test's config (keys,
known_hosts, port); the product itself runs plain `ssh`.
"""
import fcntl, gzip, hashlib, json, os, pty, re, select, shutil, signal, socket, stat, struct, subprocess, sys, tempfile, termios, threading, time
from pathlib import Path
src = Path(sys.argv[1]).resolve(); passed = 0
def check(name, ok, detail=''):
    global passed
    assert ok, name + ': ' + str(detail)[-3000:]
    passed += 1; print('PASS ' + name, flush=True)
SSHD = '/usr/sbin/sshd'
if not (os.access(SSHD, os.X_OK) and shutil.which('ssh') and shutil.which('ssh-keygen')):
    print('SKIP transfer-ssh: OpenSSH server/client not available'); print('0 passed, 0 failed'); sys.exit(0)

def tree(root):
    out = {}
    for d, dirs, files in os.walk(root):
        for n in sorted(dirs + files):
            p = Path(d) / n; st = p.lstat(); rel = str(p.relative_to(root))
            out[rel] = os.readlink(p) if stat.S_ISLNK(st.st_mode) else (hashlib.sha256(p.read_bytes()).hexdigest() if stat.S_ISREG(st.st_mode) else 'd')
    return out

with tempfile.TemporaryDirectory(prefix='mercury-ssh-') as temp:
    t = Path(temp); user = subprocess.run(['id', '-un'], capture_output=True, text=True).stdout.strip()
    tools = t / 'tools'; tools.mkdir()
    for name in ('tmux', 'claude', 'codex'):
        p = tools / name; p.write_text('#!/bin/sh\nexit 97\n'); p.chmod(0o755)
    if os.environ.get('MERCURY_TEST_OLDBASH'): (tools / 'bash').symlink_to(os.environ['MERCURY_TEST_OLDBASH'])
    bash = str(tools / 'bash') if (tools / 'bash').exists() else 'bash'
    homes = {n: t / n for n in ('alice', 'bob', 'empty', 'old', 'noisy', 'many')}
    for h in homes.values(): h.mkdir()
    base = dict(PATH=str(tools) + ':/usr/bin:/bin', SHELL='/bin/bash', LANG='C.UTF-8', TERM='xterm-256color',
                MERCURY_DISABLE_LOCAL_PROFILE='1', MERCURY_TELEMETRY_DISABLE='1', MERCURY_FORENSICS='0', GIT_CONFIG_NOSYSTEM='1',
                GIT_AUTHOR_NAME='T', GIT_AUTHOR_EMAIL='t@example.invalid', GIT_COMMITTER_NAME='T', GIT_COMMITTER_EMAIL='t@example.invalid')
    (t / 'tmp').mkdir()
    def env(who, **extra): return {**base, 'HOME': str(homes[who]), 'MERCURY_HOST_LABEL': who + '-host', 'TMPDIR': str(t / 'tmp'), **extra}
    def mercury(who, *args, extra=None, timeout=120):
        return subprocess.run([bash, str(src / 'bin/mercury'), *args], env=env(who, **(extra or {})), cwd=str(homes[who]),
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
    for who in ('alice', 'bob', 'noisy', 'many'):
        p = mercury(who, 'init', str(homes[who] / '.mercury')); check(who + ' home initialized', p.returncode == 0, p.stderr)
    check('an initialized home carries the import screens and their screen primitives', all((homes['bob'] / '.mercury' / f).is_file() for f in ('bin/mercury-import-ui', 'packaging/menu-screen.pl', 'packaging/transfer.pl')))

    # Remote Mercury is installed where a noninteractive SSH PATH usually cannot see it.
    def install_remote_mercury(home, body=None):
        b = home / '.local/bin'; b.mkdir(parents=True, exist_ok=True); m = b / 'mercury'
        m.write_text(body or ('#!/bin/sh\necho "$HOME $*" >> ' + str(t / 'remote-calls') + '\nexport PATH=' + str(tools) + ':$PATH MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 MERCURY_HOST_LABEL=alice-host\nexec ' + bash + ' ' + str(src / 'bin/mercury') + ' "$@"\n'))
        m.chmod(0o755)
    install_remote_mercury(homes['alice'])
    install_remote_mercury(homes['bob'])  # the 'self' scenario reaches this computer's own Mercury
    install_remote_mercury(homes['old'], '#!/bin/sh\necho "usage: mercury [--help]" >&2\nexit 2\n')
    install_remote_mercury(homes['noisy'])
    install_remote_mercury(homes['many'])
    for rc in ('.zshenv', '.bashrc', '.profile'): (homes['noisy'] / rc).write_text('echo "Welcome to the noisy host"\n')
    end255 = t / 'end255-bin'; end255.mkdir()
    (end255 / 'mercury').write_text('#!/bin/sh\nif [ "$2" = export ]; then "$HOME/.local/bin/mercury" "$@"; exit 255; fi\nexec "$HOME/.local/bin/mercury" "$@"\n'); (end255 / 'mercury').chmod(0o755)
    slowx = t / 'slow-bin'; slowx.mkdir()
    (slowx / 'mercury').write_text('#!/bin/sh\nif [ "$2" = export ]; then sleep 8; fi\nexec "$HOME/.local/bin/mercury" "$@"\n'); (slowx / 'mercury').chmod(0o755)
    gatex = t / 'gate-bin'; gatex.mkdir()   # export waits on a gate while the connection stays healthy
    (gatex / 'mercury').write_text('#!/bin/sh\nif [ "$2" = export ]; then : > %s; while [ ! -e %s ]; do sleep 0.1; done; fi\nexec "$HOME/.local/bin/mercury" "$@"\n' % (t / 'gate-started', t / 'gate-open')); (gatex / 'mercury').chmod(0o755)
    trunc = t / 'trunc-bin'; trunc.mkdir()
    (trunc / 'mercury').write_text('#!/bin/sh\nif [ "$2" = export ]; then "$HOME/.local/bin/mercury" "$@" | head -c 30000; exit 0; fi\nexec "$HOME/.local/bin/mercury" "$@"\n'); (trunc / 'mercury').chmod(0o755)

    # Source projects.
    def git(repo, *a): subprocess.run(['git', '-C', str(repo), *a], env=env('alice'), check=True, capture_output=True)
    projects = {}
    for name in ('Example App', 'Zeta Notes'):
        r = homes['alice'] / 'work' / name.split()[0].lower(); r.mkdir(parents=True)
        git(r, 'init', '-q', '-b', 'main'); (r / 'README.md').write_text(name + '\n'); (r / '.gitignore').write_text('.env\n'); (r / '.env').write_text('S=1\n')
        git(r, 'add', '-A'); git(r, 'commit', '-q', '-m', 'init')
        if name == 'Example App': (r / '.env').write_bytes(b'x' * (3 << 20))   # ignored bulk: not part of the copy
        p = mercury('alice', 'add-project', name, str(r)); assert p.returncode == 0, p.stderr
        projects[name] = r
    ah = homes['alice'] / '.mercury'
    for i in range(1, 19):   # more projects than an 80x24 picker shows at once
        r = homes['many'] / 'work' / ('m%02d' % i); r.mkdir(parents=True)
        subprocess.run(['git', '-C', str(r), 'init', '-q', '-b', 'main'], env=env('many'), check=True, capture_output=True)
        (r / 'README.md').write_text('many %d\n' % i)
        p = mercury('many', 'add-project', 'Many %02d' % i, str(r)); assert p.returncode == 0, p.stderr
    source_before = (tree(projects['Example App']), tree(ah / 'projects'))

    # Private sshd: one key per remote scenario, each pinned to its own HOME/PATH.
    keys = t / 'keys'; keys.mkdir()
    subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', str(keys / 'host')], check=True)
    scen = {'alice': (homes['alice'], '/usr/bin:/bin'), 'self': (homes['bob'], '/usr/bin:/bin'), 'empty': (homes['empty'], '/usr/bin:/bin'),
            'old': (homes['old'], '/usr/bin:/bin'), 'noisy': (homes['noisy'], '/usr/bin:/bin'), 'trunc': (homes['alice'], str(trunc) + ':/usr/bin:/bin'), 'end255': (homes['alice'], str(end255) + ':/usr/bin:/bin'), 'slow': (homes['alice'], str(slowx) + ':/usr/bin:/bin'), 'gate': (homes['alice'], str(gatex) + ':/usr/bin:/bin'), 'many': (homes['many'], '/usr/bin:/bin')}
    auth = []
    for k, (h, path) in scen.items():
        subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', str(keys / k)], check=True)
        auth.append('environment="HOME=%s",environment="PATH=%s" %s' % (h, path, (keys / (k + '.pub')).read_text().strip()))
    subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', str(keys / 'stranger')], check=True)
    (t / 'authorized_keys').write_text('\n'.join(auth) + '\n')
    s = socket.socket(); s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]; s.close()
    s = socket.socket(); s.bind(('127.0.0.1', 0)); port2 = s.getsockname()[1]; s.close()   # requires key AND password
    log = t / 'sshd.log'
    # OpenSSH 9.8+ penalises sources after repeated failed logins; this suite fails many on purpose from
    # 127.0.0.1, so later cases would be refused at connect time. Real use makes one failed key attempt.
    ver = subprocess.run([SSHD, '-V'], capture_output=True, text=True).stderr
    mv = re.search(r'OpenSSH_(\d+)\.(\d+)', ver)
    penalties = ['PerSourcePenalties no'] if mv and (int(mv[1]), int(mv[2])) >= (9, 8) else []
    (t / 'sshd_config').write_text('\n'.join([f'Port {port}', 'ListenAddress 127.0.0.1', f'HostKey {keys / "host"}', f'PidFile {t / "sshd.pid"}',
        f'AuthorizedKeysFile {t / "authorized_keys"}', 'PermitUserEnvironment yes', 'StrictModes no', 'UsePAM no',
        'PasswordAuthentication yes', 'KbdInteractiveAuthentication no', 'LogLevel VERBOSE', 'MaxStartups 50',
        *penalties, f'Port {port2}', f'Match LocalPort {port2}', '  AuthenticationMethods publickey,password']) + '\n')
    subprocess.run([SSHD, '-f', str(t / 'sshd_config'), '-E', str(log)], check=True)
    try:
        for _ in range(100):
            if (t / 'sshd.pid').exists(): break
            time.sleep(0.05)
        cfg = t / 'ssh_config'
        # stranger-box has no accepted key and, unlike the others, allows interactive prompts (BatchMode no),
        # so a password prompt before the username question would be visible to the test.
        cfg.write_text(''.join(f'Host {k}-box\n  HostName 127.0.0.1\n  Port {port}\n  IdentityFile {keys / k}\n' + ('  BatchMode no\n' if k == 'stranger' else '') for k in list(scen) + ['stranger'])
                       + f'Host quiet-box\n  HostName 127.0.0.1\n  Port {port}\n  IdentityFile {keys / "stranger"}\n  BatchMode no\n  LogLevel QUIET\n'
                       + f'Host fresh-box\n  HostName 127.0.0.1\n  Port {port}\n  IdentityFile {keys / "alice"}\n  BatchMode no\n  StrictHostKeyChecking ask\n  UserKnownHostsFile {t / "fresh_known_hosts"}\n'
                       + f'Host changed-box\n  HostName 127.0.0.1\n  Port {port}\n  IdentityFile {keys / "alice"}\n  BatchMode no\n  StrictHostKeyChecking ask\n  UserKnownHostsFile {t / "changed_known_hosts"}\n'
                       + f'Host combo-box\n  HostName 127.0.0.1\n  Port {port2}\n  IdentityFile {keys / "alice"}\n  BatchMode no\n'
                       + f'Host 127.0.0.1\n  IdentityFile {keys / "alice"}\n'
                       + f'Host *\n  IdentitiesOnly yes\n  UserKnownHostsFile {t / "known_hosts"}\n  StrictHostKeyChecking accept-new\n  BatchMode yes\n  LogLevel ERROR\n')
        (tools / 'ssh').write_text('#!/bin/sh\nexec /usr/bin/ssh -F ' + str(cfg) + ' "$@"\n'); (tools / 'ssh').chmod(0o755)
        bh = homes['bob'] / '.mercury'
        def installed(): return sorted(x.name for x in (bh / 'projects').iterdir()), sorted(os.listdir(homes['bob']))
        def accepted(): return log.read_text().count('Accepted publickey')
        def sockets(): return list((t / 'tmp').glob('mercury-ssh.*'))
        sockets_before = set(sockets())

        # ---- list ----
        p = mercury('alice', 'project', 'list', '--json')
        data = json.loads(p.stdout) if p.returncode == 0 else {}
        ids = [x.get('id') for x in data.get('projects', [])]
        check('project list --json describes transferable projects', p.returncode == 0 and data.get('format') == 1 and ids == ['example-app', 'zeta-notes']
              and all(set(x) >= {'id', 'name', 'repo_name', 'kb', 'active'} for x in data['projects']) and data.get('instance'), p.stdout + p.stderr)
        check('project list omits the self record', 'mercury' not in ids)
        ex_row = [x for x in data.get('projects', []) if x.get('id') == 'example-app']
        check('listed size is what will be copied (ignored files excluded)', ex_row and isinstance(ex_row[0]['kb'], int) and ex_row[0]['kb'] < 1024, ex_row)

        # ---- noninteractive import over real SSH, one authentication ----
        before = accepted()
        p = mercury('bob', 'project', 'import', '--from', user + '@alice-box', '--project', 'example-app', '--yes')
        dr = homes['bob'] / 'projects' / 'example'
        check('import over SSH installs the selected project', p.returncode == 0 and (dr / 'README.md').read_text() == 'Example App\n' and (bh / 'projects/example-app/project.md').is_file(), p.stdout + p.stderr)
        check('listing and transfer share one SSH authentication (one password prompt)', accepted() - before == 1, accepted() - before)
        check('ignored files stay behind and are named', not (dr / '.env').exists() and '.env' in p.stdout, p.stdout)
        check('remote Mercury outside the noninteractive PATH is found', 'not found' not in p.stderr)
        check('source untouched by the SSH export', (tree(projects['Example App']), tree(ah / 'projects')) == source_before)
        check('SSH connection sharing is closed and removed afterwards', set(sockets()) == sockets_before, set(sockets()) - sockets_before)
        p = mercury('bob', 'project', 'import', '--from', user + '@127.0.0.1:' + str(port), '--project', 'zeta-notes', '--id', 'zeta-port', '--repo', str(homes['bob'] / 'projects/zeta-port'), '--yes')
        check('explicit host:port target works', p.returncode == 0 and (homes['bob'] / 'projects/zeta-port/README.md').is_file(), p.stdout + p.stderr)

        # ---- failures that must install nothing ----
        def refused(name, args, needle):
            s0 = installed(); p = mercury('bob', 'project', 'import', *args)
            check(name, p.returncode != 0 and installed() == s0 and needle.lower() in (p.stdout + p.stderr).lower(), (p.stdout, p.stderr))
        refused('this computer is refused as a source', ['--from', user + '@self-box', '--project', 'example-app', '--yes'], 'this computer')
        refused('missing remote Mercury is explained', ['--from', user + '@empty-box', '--project', 'x', '--yes'], 'Mercury was not found')
        refused('remote Mercury without transfer support asks for an update', ['--from', user + '@old-box', '--project', 'x', '--yes'], 'update')
        refused('without a terminal a missing key stops before any password prompt', ['--from', user + '@stranger-box', '--project', 'example-app', '--yes'], 'log in with a key')
        refused('text printed by remote login scripts is explained', ['--from', user + '@noisy-box', '--project', 'example-app', '--yes'], 'login scripts')
        refused('unknown project on the source', ['--from', user + '@alice-box', '--project', 'nope', '--yes'], 'no project')
        refused('connection dropped mid-stream installs nothing', ['--from', user + '@trunc-box', '--project', 'zeta-notes', '--id', 'cut', '--repo', str(homes['bob'] / 'projects/cut'), '--yes'], 'nothing was installed')
        refused('no terminal and no --project', ['--from', user + '@alice-box'], '--project')
        refused('no terminal and no --yes', ['--from', user + '@alice-box', '--project', 'zeta-notes', '--id', 'z2', '--repo', str(homes['bob'] / 'projects/z2')], '--yes')

        # ---- interactive: numbered choice, preview, confirmation; typeahead can never answer ----
        ANSI_ANY = re.compile(r'\x1b\[[0-9;?]*[A-Za-z]')
        class Term:
            def __init__(self, *args, extra_env=None, program='bin/mercury', size=(30, 100)):
                self.m, s = pty.openpty(); self.data = b''
                fcntl.ioctl(s, termios.TIOCSWINSZ, struct.pack('HHHH', size[0], size[1], 0, 0))
                self.s = os.dup(s); self.saved = termios.tcgetattr(s)
                def ctty(): os.setsid(); fcntl.ioctl(0, termios.TIOCSCTTY, 0)
                self.p = subprocess.Popen([bash, str(src / program), *args], env=env('bob', **(extra_env or {})), cwd=str(homes['bob']),
                                          stdin=s, stdout=s, stderr=s, preexec_fn=ctty)
                os.close(s)
            # Terminal settings as the program left them (captured in finish(), before the pty closes).
            def restored(self): return getattr(self, 'final', None) == self.saved
            def mark(self): return len(self.data)
            def resize(self, rows, cols): fcntl.ioctl(self.s, termios.TIOCSWINSZ, struct.pack('HHHH', rows, cols, 0, 0))
            def until(self, needle, seconds=60, since=0):
                end = time.monotonic() + seconds
                while time.monotonic() < end:
                    if needle.encode() in self.data[since:]: return self.data[since:].decode(errors='replace')
                    if select.select([self.m], [], [], .05)[0]:
                        try: self.data += os.read(self.m, 65536)
                        except OSError: break
                if needle.encode() in self.data[since:]: return self.data[since:].decode(errors='replace')
                raise AssertionError('missing ' + needle + ': ' + self.data.decode(errors='replace')[-2500:])
            def send(self, b):   # large writes interleave with reads so neither side can block the other
                while b:
                    r, w, _ = select.select([self.m], [self.m], [], 1)
                    if r:
                        try: self.data += os.read(self.m, 65536)
                        except OSError: return
                    if w: b = b[os.write(self.m, b[:4096]):]
            def finish(self):
                # Drain through process exit, not just the first quiet 200 ms: publication can still
                # be working and print its completion later. Keep reading so a full PTY cannot block it.
                deadline = time.monotonic() + 60
                try:
                    while time.monotonic() < deadline:
                        if select.select([self.m], [], [], .2)[0]:
                            try: chunk = os.read(self.m, 65536)
                            except OSError: break
                            if not chunk: break
                            self.data += chunk
                        elif self.p.poll() is not None: break
                    rc = self.p.wait(timeout=max(.001, deadline - time.monotonic()))
                except subprocess.TimeoutExpired:
                    tr = t / 'ui-trace.log'; procs = subprocess.run(['ps', '-eo', 'pid,ppid,stat,args'], capture_output=True, text=True).stdout
                    raise AssertionError('program did not exit; screen tail: ' + ANSI_ANY.sub('', self.data.decode(errors='replace'))[-1500:]
                        + '\nUI trace tail:\n' + (tr.read_text()[-2000:] if tr.exists() else '(none)') + '\nprocesses:\n' + '\n'.join(l for l in procs.splitlines() if str(t) in l or str(src) in l))
                self.final = termios.tcgetattr(self.s); os.close(self.s); os.close(self.m); return rc, self.data.decode(errors='replace')
        LEFT = b'\x1b[D'
        def ui_flow(term, host, project_key, new_id, new_repo, start=0):
            m = start; term.until('IMPORT A PROJECT', since=m)
            m = term.mark(); term.send(b'\r'); term.until('CHOOSE A COMPUTER', since=m); term.until(host, since=m)
            screen = term.data[m:].decode(errors='replace')
            row = [l for l in re.split(r'[\r\n]|\x1b\[[0-9;]*m', screen) if host in l and '. ' in l][-1]
            num = re.search(r'([0-9]+)\. ', row).group(1).encode()
            m = term.mark(); term.send(num + b'\r'); term.until('CHOOSE A PROJECT', since=m)
            m = term.mark(); term.send(project_key + b'\r'); term.until('REVIEW IMPORT', since=m)
            m = term.mark(); term.send(LEFT); time.sleep(0.2); term.send(b'\r'); term.until('Project id [', since=m)
            m = term.mark(); term.send(b'\x15' + new_id.encode() + b'\t\x15' + str(new_repo).encode() + b'\r'); term.until('REVIEW IMPORT', since=m)
            return term.mark()
        def ui_install(term):
            term.send(LEFT); time.sleep(0.2); term.send(LEFT); time.sleep(0.2); term.send(b'\r')

        # Regression: a quiet terminal is not a finished process. This fails with the old finish()
        # even without Mercury, which could lose an otherwise successful import's completion message.
        delayed = t / 'delayed-terminal.sh'
        delayed.write_text('sleep 0.5\nprintf "LATE COMPLETION\\n"\n')
        term = Term(program=str(delayed)); rc, screen = term.finish()
        check('terminal harness retains completion printed after an idle interval', rc == 0 and 'LATE COMPLETION' in screen, (rc, screen))

        term = Term('project', 'import', '--from', user + '@alice-box', '--id', 'picked', '--repo', str(homes['bob'] / 'projects/picked'))
        term.send(b'1\ny\n')                     # typed ahead before any question: must be discarded
        screen = term.until('Project number')
        check('interactive list shows names and ids', 'Example App' in screen and 'zeta-notes' in screen, screen)
        term.send(b'2\n')
        term.send(b'y\ny\n')                     # typed during the download: must not confirm
        screen = term.until('Install')
        check('preview names source, destination and what is not copied', 'Zeta Notes' in screen and str(homes['bob'] / 'projects/picked') in screen and '.env' in screen and 'lossless' not in screen.lower(), screen[-1500:])
        term.send(b'n\n')
        rc, screen = term.finish()
        check('typeahead cannot confirm; an explicit no cancels and installs nothing', rc != 0 and not (bh / 'projects/picked').exists() and not (homes['bob'] / 'projects/picked').exists(), (rc, screen[-800:]))
        term = Term('project', 'import', '--from', user + '@alice-box', '--id', 'picked', '--repo', str(homes['bob'] / 'projects/picked'))
        term.until('Project number'); term.send(b'2\n'); term.until('Install'); term.send(b'y\n')
        rc, screen = term.finish()
        check('interactive choice and confirmation install the chosen project', rc == 0 and (homes['bob'] / 'projects/picked/README.md').read_text() == 'Zeta Notes\n', (rc, screen[-800:]))

        # ---- password fallback: no usable key -> ask the username, then ssh asks the password once ----
        term = Term('project', 'import', '--from', 'stranger-box', '--project', 'example-app', '--yes')
        screen = term.until('Username on')
        check('no usable key asks for the username with a default', '[' + user + ']' in screen.split('Username on')[-1], screen[-400:])
        m = term.mark(); term.send(b'someone-else\n')
        screen = term.until('password:', since=m)
        check('ssh then asks for that account\'s password on the terminal', 'someone-else@' in screen, screen[-400:])
        m = term.mark(); term.send(b'not-the-password\n')
        rc, screen = term.finish()
        check('a rejected password is asked only once and installs nothing', rc != 0 and screen.count('password:') == 1 and 'nothing was installed' in screen and not (bh / 'projects/example-app-from-alice-host').exists() and 'log in' in screen.lower(), screen[-600:])
        check('the username chosen at the prompt is the one used', 'someone-else' in log.read_text())
        term = Term('project', 'import', '--from', user + '@alice-box', '--project', 'zeta-notes', '--id', 'keyed', '--repo', str(homes['bob'] / 'projects/keyed'), '--yes')
        rc, screen = term.finish()
        check('a working key never asks for a username or password', rc == 0 and 'Username on' not in screen and 'password:' not in screen, screen[-600:])

        # ---- a user ssh config with LogLevel QUIET still gets the username/password fallback ----
        term = Term('project', 'import', '--from', 'quiet-box', '--project', 'example-app', '--yes')
        screen = term.until('Username on')
        check('LogLevel QUIET in the user ssh config does not hide the refused key', 'did not complete' in screen, screen[-300:])
        term.send(b'\x03'); term.finish()

        # ---- R1: a server requiring key AND password still reaches the password prompt ----
        term = Term('project', 'import', '--from', user + '@combo-box', '--project', 'example-app', '--yes')
        screen = term.until('Username on')
        check('key+password server: the message does not claim the key was rejected', 'No SSH key is accepted' not in screen and 'did not complete' in screen, screen[-400:])
        m = term.mark(); term.send(b'\n')
        screen = term.until('password:', since=m)
        check('key+password server: after the accepted key, ssh asks the password', 'Partial publickey' in log.read_text(), log.read_text()[-600:])
        m = term.mark(); term.send(b'not-the-password\n')
        rc, screen = term.finish()
        check('key+password server: one rejected password installs nothing', rc != 0 and screen.count('password:') == 1 and 'nothing was installed' in screen, screen[-500:])

        # ---- S1: a lost shared connection is refused, never silently re-authenticated ----
        before = accepted()
        term = Term('project', 'import', '--from', user + '@alice-box', '--id', 'lost', '--repo', str(homes['bob'] / 'projects/lost'))
        term.until('Project number')
        socks = [x / 'cm' for x in sockets()]
        check('S1 fixture found the live shared connection', len(socks) == 1 and socks[0].exists(), socks)
        subprocess.run(['/usr/bin/ssh', '-S', str(socks[0]), '-O', 'exit', 'x'], capture_output=True)
        term.send(b'2\n')
        rc, screen = term.finish()
        check('S1 lost connection is reported and nothing is installed', rc != 0 and 'connection' in screen.lower() and not (bh / 'projects/lost').exists() and not (homes['bob'] / 'projects/lost').exists(), (rc, screen[-800:]))
        check('S1 no second authentication after the connection was lost', accepted() - before == 1, accepted() - before)
        check('S1 connection directory removed after the failure', set(sockets()) == sockets_before, set(sockets()) - sockets_before)

        # ---- S2: one project's unreadable folder never blocks listing or copying the others ----
        ex = projects['Example App']
        (ex / 'private-cache').mkdir(); (ex / 'private-cache' / 'x').write_text('secret')   # not ignored: part of the copy
        (ex / 'private-cache').chmod(0o000)
        try:
            p = mercury('alice', 'project', 'list', '--json')
            data = json.loads(p.stdout) if p.returncode == 0 and p.stdout.startswith('{') else {}
            rows = {x['id']: x for x in data.get('projects', [])}
            check('S2 listing survives an unreadable folder and marks its size unknown', p.returncode == 0 and set(rows) == {'example-app', 'zeta-notes'} and rows['example-app']['kb'] is None and isinstance(rows['zeta-notes']['kb'], int), (p.returncode, p.stdout, p.stderr))
            p = mercury('bob', 'project', 'import', '--from', user + '@alice-box', '--project', 'zeta-notes', '--id', 'healthy', '--repo', str(homes['bob'] / 'projects/healthy'), '--yes')
            check('S2 a healthy project imports while another has an unreadable folder', p.returncode == 0 and (homes['bob'] / 'projects/healthy/README.md').is_file(), p.stdout + p.stderr)
        finally:
            (ex / 'private-cache').chmod(0o755); shutil.rmtree(ex / 'private-cache')
        broken = homes['alice'] / '.mercury/projects'
        broken.chmod(0o000)
        try:
            s0 = installed(); p = mercury('bob', 'project', 'import', '--from', user + '@alice-box', '--project', 'zeta-notes', '--yes')
            check('S2 a listing failure keeps its cause instead of asking for an update', p.returncode != 0 and installed() == s0 and 'update it there' not in p.stderr and 'could not list' in p.stderr, p.stderr)
        finally:
            broken.chmod(0o755)

        # ---- N5: a kept repository is reported even when the remote side ends with status 255 ----
        w = tools / 'perl'
        w.write_text('#!/usr/bin/python3\nimport os,sys\nfrom pathlib import Path\nargs=sys.argv[1:]\nif len(args)>=3 and args[0].endswith("/packaging/transfer.pl") and args[1]=="place" and args[2].endswith("/collab"): os.mkdir(args[3])\nos.execv("/usr/bin/perl",["perl"]+args)\n'); w.chmod(0o755)
        try:
            p = mercury('bob', 'project', 'import', '--from', user + '@end255-box', '--project', 'zeta-notes', '--id', 'n5', '--repo', str(homes['bob'] / 'projects/n5'), '--yes')
            check('N5 kept repository survives a simultaneous remote 255 without contradiction', p.returncode == 4 and 'IMPORT_RETAINED' in p.stdout and 'nothing was installed' not in p.stdout + p.stderr and (homes['bob'] / 'projects/n5/README.md').is_file(), (p.returncode, p.stdout, p.stderr))
        finally:
            w.unlink(); subprocess.run(['rm', '-rf', str(homes['bob'] / 'projects/n5'), str(bh / 'projects/n5')])

        # ---- P3: discovery ----
        def free_port():
            so = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); so.bind(('127.0.0.1', 0)); n = so.getsockname()[1]; so.close(); return n
        pa, pb, pc = free_port(), free_port(), free_port()
        addrs = ','.join('127.0.0.1:%d' % x for x in (pa, pb, pc))
        def responder(who, port, parent=None, **extra):
            e = env(who, MERCURY_DISCOVERY_PORT=str(port), MERCURY_DISCOVERY_SSH_PORT=str(sshd_port), **extra)
            return subprocess.Popen([bash, str(src / 'bin/mercury-transfer'), '__respond', str(parent or os.getpid())], env=e, cwd=str(homes[who]), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        def discover(who='bob', seconds='2'):
            p = mercury(who, 'project', 'discover', '--json', extra={'MERCURY_DISCOVERY_ADDRS': addrs, 'MERCURY_DISCOVERY_SECONDS': seconds})
            try: return p, json.loads(p.stdout)
            except Exception: return p, None
        def wait_reply(port):
            end = time.monotonic() + 10
            while time.monotonic() < end:
                q = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); q.settimeout(0.2)
                q.sendto(b'MERCURY-DISCOVER 1 probe1234'.ljust(512), ('127.0.0.1', port))
                try: q.recvfrom(2048); q.close(); return True
                except OSError: q.close()
            return False
        sshd_port = port
        ra = responder('alice', pa); rb = responder('bob', pb)
        try:
            check('responders answer', wait_reply(pa) and wait_reply(pb))
            p, found = discover()
            rows = found and found.get('computers') or []
            check('discovery finds the other Mercury with the address it replied from', p.returncode == 0 and len(rows) == 1 and rows[0]['ip'] == '127.0.0.1' and rows[0]['user'] == user and rows[0]['host'] == 'alice-host' and rows[0]['ssh_port'] == sshd_port, (p.stdout, p.stderr))
            check('discovery never lists this computer itself', all(r['host'] != 'bob-host' for r in rows))
            check('discovery replies carry no project names', 'example' not in p.stdout.lower() and 'zeta' not in p.stdout.lower())
            # Anti-amplification and strict parsing: short or malformed queries get no reply.
            for payload in (b'MERCURY-DISCOVER 1 x', b'HELLO'.ljust(512), b'\x00' * 600):
                q = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); q.settimeout(0.5); q.sendto(payload, ('127.0.0.1', pa))
                try: q.recvfrom(2048); got = True
                except OSError: got = False
                q.close(); check('no reply to a short or malformed query ' + repr(payload[:12]), not got)
            # One responder per home: a second one waits and takes over when the first ends.
            rc2 = responder('alice', pc)
            time.sleep(1.5)
            q = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); q.settimeout(1.0); q.sendto(b'MERCURY-DISCOVER 1 probe1234'.ljust(512), ('127.0.0.1', pc))
            try: q.recvfrom(2048); got = True
            except OSError: got = False
            q.close(); check('a second responder for the same home stays silent while the first runs', not got)
            ra.terminate(); ra.wait(timeout=10)
            check('the waiting responder takes over', wait_reply(pc))
            rc2.terminate(); rc2.wait(timeout=10)
        finally:
            for r in (ra, rb):
                if r.poll() is None: r.terminate(); r.wait(timeout=10)
        # A responder that starts after the first query is still found (queries repeat within the window).
        rb = responder('bob', pb)
        try:
            # Consume the first datagram on Alice's port before starting her
            # responder. Only an actual retry can now discover her.
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as first_query:
                first_query.bind(('127.0.0.1', pa))
                first_query.settimeout(15)
                proc = subprocess.Popen([bash, str(src / 'bin/mercury'), 'project', 'discover', '--json'], env=env('bob', MERCURY_DISCOVERY_ADDRS=addrs, MERCURY_DISCOVERY_SECONDS='3'), cwd=str(homes['bob']), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                query = first_query.recv(2048)
                check('the first discovery query precedes responder startup', query.startswith(b'MERCURY-DISCOVER 1 '))
            ra = responder('alice', pa)
            out, err = proc.communicate(timeout=30)
            check('a responder starting during discovery is found', any(r['host'] == 'alice-host' for r in json.loads(out)['computers']), out + err)
            # The responder ends with its session (parent) and honours the opt-out.
            holder = subprocess.Popen(['sleep', '60']); ra.terminate(); ra.wait(timeout=10)
            rp = responder('alice', pa, parent=holder.pid)
            check('responder under a live parent answers', wait_reply(pa))
            holder.kill(); holder.wait()
            check('responder exits when its session ends', rp.wait(timeout=15) is not None)
            off = responder('alice', pa, MERCURY_DISCOVERY='off')
            check('MERCURY_DISCOVERY=off makes the responder exit', off.wait(timeout=15) == 0)
            q = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); q.settimeout(0.7); q.sendto(b'MERCURY-DISCOVER 1 probe1234'.ljust(512), ('127.0.0.1', pa))
            try: q.recvfrom(2048); got = True
            except OSError: got = False
            q.close(); check('nothing answers after the opt-out', not got)
            # The coordinator's supervised loop runs the same responder and ends with the coordinator.
            fn = t / 'live-functions'; fn.write_text((src / 'bin/mercury-live').read_text().split('case "${1:-run}"')[0])
            coord = subprocess.Popen([bash, '-c', '. "$1" >/dev/null 2>&1; set +e; LIVE_SELF_DIR="$2"; ( run_discovery_responder ) & sleep 60', 'coord', str(fn), str(src / 'bin')],
                                     env=env('alice', MERCURY_HOME=str(homes['alice'] / '.mercury'), MERCURY_DISCOVERY_PORT=str(pa)), cwd=str(homes['alice']), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            check('coordinator loop answers discovery', wait_reply(pa))
            coord.kill(); coord.wait()
            time.sleep(3)
            q = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); q.settimeout(0.7); q.sendto(b'MERCURY-DISCOVER 1 probe1234'.ljust(512), ('127.0.0.1', pa))
            try: q.recvfrom(2048); got = True
            except OSError: got = False
            q.close(); check('coordinator loop stops answering when the coordinator ends', not got)
            live = (src / 'bin/mercury-live').read_text()
            check('coordinator registers the responder under the opt-out predicate', 'sup_register discovery         "run_discovery_responder"       \'[ "${MERCURY_DISCOVERY:-on}" != off ]\'' in live)
            # Picker: discovered computer -> SSH listing -> project -> confirmation.
            ra = responder('alice', pa)
            assert wait_reply(pa)
            term = Term('project', 'import', extra_env={'MERCURY_DISCOVERY_ADDRS': addrs, 'MERCURY_DISCOVERY_SECONDS': '2'})
            m = ui_flow(term, 'alice-host', b'1', 'found', homes['bob'] / 'projects/found')
            screen = term.data.decode(errors='replace')
            check('Mercury screens show the wordmark, titles and the discovered computer', 'For real engineers that code without limits' in screen and 'CHOOSE A COMPUTER' in screen and 'alice-host' in screen and 'Enter an address' in screen and 'REVIEW IMPORT' in screen, screen[-800:])
            ui_install(term)
            rc, screen = term.finish()
            check('the screens import from the discovered computer over SSH and print the result', rc == 0 and (homes['bob'] / 'projects/found/README.md').read_text() == 'Example App\n' and 'Imported Example App' in screen, (rc, screen[-800:]))

            # 2026-09-28 — protocol_version: 1: Tailscale-first discovery and explicit LAN selection.
            network_log = t / 'network-commands.log'; network_log.write_text('')
            status_file = t / 'tailscale-status.json'
            status_file.write_text(json.dumps({'BackendState': 'Running', 'Self': {'TailscaleIPs': ['127.0.0.9']},
                'Peer': {'alice': {'Online': True, 'Active': False, 'TailscaleIPs': ['127.0.0.1', 'fd7a:115c:a1e0::1']},
                         'self': {'Online': True, 'TailscaleIPs': ['127.0.0.9']},
                         'offline': {'Online': False, 'TailscaleIPs': ['127.0.0.3']}}}))
            ts = tools / 'tailscale'
            ts.write_text('#!/usr/bin/python3\nimport json,os,sys,time\nfrom pathlib import Path\n'
                + f'log=Path({str(network_log)!r}); status=Path({str(status_file)!r})\n'
                + 'with log.open("a") as f:f.write(json.dumps(["tailscale",*sys.argv[1:]])+"\\n")\n'
                + 'mode=os.environ.get("TEST_TAILSCALE_MODE","")\n'
                + 'if mode=="hang": time.sleep(60)\n'
                + 'if mode=="fail": sys.exit(1)\n'
                + 'if mode=="huge": doc=json.loads(status.read_text());doc["padding"]="x"*(5*1024*1024);print(json.dumps(doc));sys.exit(0)\n'
                + 'print(status.read_text())\n'); ts.chmod(0o755)
            ifcfg = tools / 'ifconfig'; ipcmd = tools / 'ip'
            ifconfig_file = t / 'ifconfig.txt'
            ifconfig_file.write_text('en0: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500\n'
                                    '    inet 127.0.0.2 netmask 0xfffffffc broadcast 127.0.0.1\n'
                                    'lo0: flags=8049<UP,LOOPBACK,RUNNING,MULTICAST> mtu 16384\n    inet 127.0.0.1 netmask 0xff000000\n')
            for prog in (ifcfg, ipcmd):
                prog.write_text('#!/usr/bin/python3\nimport json,sys\nfrom pathlib import Path\n'
                    + f'with Path({str(network_log)!r}).open("a") as f:f.write(json.dumps([{prog.name!r},*sys.argv[1:]])+"\\n")\n'
                    + (f'print(Path({str(ifconfig_file)!r}).read_text())\n' if prog==ifcfg else 'print("2: eth0    inet 127.0.0.2/30 brd 127.0.0.1 scope global eth0")\n'))
                prog.chmod(0o755)
            def network_discover(*args, **extra):
                network_log.write_text('')
                p=mercury('bob','project','discover','--json',*args,extra={
                    'MERCURY_DISCOVERY_PORT':str(pa),'MERCURY_DISCOVERY_SECONDS':'0.4',**extra})
                calls=[json.loads(x) for x in network_log.read_text().splitlines()]
                return p, json.loads(p.stdout) if p.returncode==0 else {}, calls
            p, data, calls=network_discover()
            check('installed Tailscale is the default, including online idle peers', p.returncode==0 and data.get('network')=='tailscale'
                  and any(r['host']=='alice-host' for r in data.get('computers',[])) and calls==[['tailscale','status','--json']],(p.stdout,p.stderr,calls))
            # A foreign reply with the right nonce must not enter the Tailscale list or suppress a valid peer.
            query=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);query.bind(('127.0.0.1',0));query.settimeout(.1)
            foreign=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);foreign.bind(('127.0.0.2',0))
            stop=threading.Event()
            def reply_from_both():
                while not stop.is_set():
                    try:payload,client=query.recvfrom(2048)
                    except socket.timeout:continue
                    response={'mercury':'here','v':1,'nonce':payload.decode().split()[2],'instance':'same-fixture',
                              'user':user,'host':'foreign','ssh_port':sshd_port}
                    foreign.sendto(json.dumps(response).encode(),client)
                    time.sleep(.03);response['host']='allowed';query.sendto(json.dumps(response).encode(),client)
            worker=threading.Thread(target=reply_from_both);worker.start()
            try:
                p,data,calls=network_discover(MERCURY_DISCOVERY_PORT=str(query.getsockname()[1]))
                rows=data.get('computers',[])
                check('Tailscale only accepts replies from queried peers before de-duplicating',p.returncode==0 and len(rows)==1
                      and rows[0]['host']=='allowed' and rows[0]['ip']=='127.0.0.1',(p.stdout,p.stderr))
            finally:
                stop.set();worker.join(timeout=3);query.close();foreign.close()
            p,data,calls=network_discover('--network','lan',TEST_TAILSCALE_MODE='fail')
            check('explicit LAN bypasses Tailscale and uses ifconfig broadcasts',p.returncode==0 and data.get('network')=='lan'
                  and any(r['host']=='alice-host' for r in data.get('computers',[])) and calls==[['ifconfig']],(p.stdout,p.stderr,calls))
            p,data,calls=network_discover(TEST_TAILSCALE_MODE='fail')
            check('a failed Tailscale command cannot silently downgrade to LAN',p.returncode!=0 and 'tailscale' in p.stderr.lower()
                  and '--network lan' in p.stderr and calls==[['tailscale','status','--json']],(p.stdout,p.stderr,calls))
            p=mercury('bob','project','discover',extra={'TEST_TAILSCALE_MODE':'fail'})
            check('plain discovery reports the Tailscale failure without a JSON parsing traceback',p.returncode!=0
                  and 'Tailscale' in p.stderr and 'malformed JSON' not in p.stderr,(p.stdout,p.stderr))
            p,data,calls=network_discover(TEST_TAILSCALE_MODE='huge')
            check('oversized Tailscale output is refused without LAN fallback',p.returncode!=0 and 'Tailscale' in p.stderr
                  and calls==[['tailscale','status','--json']],(p.stdout,p.stderr,calls))
            term=Term('project','import',extra_env={'TEST_TAILSCALE_MODE':'fail'})
            term.until('IMPORT A PROJECT'); m=term.mark(); term.send(b'\r'); screen=term.until('unavailable',since=m)
            time.sleep(0.5); ts_calls=[json.loads(x) for x in network_log.read_text().splitlines()]
            term.send(b'\x1b'); time.sleep(0.3); term.send(b'\x1b'); rc,screen2=term.finish()
            # 2026-10-07 — protocol_version: 1: the header can arrive before its diagnostic line.
            # Check the completed capture, not the snapshot returned at the word "unavailable".
            screen = screen2
            check('a failed Tailscale lookup is shown as unavailable and never queries the LAN by itself',rc==3
                  and 'Tailscale' in screen and ['ifconfig'] not in ts_calls and ['ip','-4','-o','addr','show','up'] not in ts_calls,(rc,screen[-600:],ts_calls))
            network_log.write_text('')
            p=mercury('bob','project','import','--from',user+'@alice-box','--project','zeta-notes',
                      '--id','manual-with-tail-down','--repo',str(homes['bob']/'projects/manual-with-tail-down'),'--dry-run',
                      extra={'TEST_TAILSCALE_MODE':'fail'})
            check('an explicit SSH address does not depend on Tailscale discovery',p.returncode==0 and 'IMPORT_DRY_RUN' in p.stdout
                  and network_log.read_text()=='',(p.stdout,p.stderr))
            good_status=status_file.read_text()
            for bad in ['not json',json.dumps({'BackendState':'NeedsLogin','Peer':{}}),json.dumps({'BackendState':'Running','Peer':[]})]:
                status_file.write_text(bad);p,data,calls=network_discover()
                check('unavailable or malformed Tailscale status never queries LAN '+bad[:25],p.returncode!=0 and 'tailscale' in p.stderr.lower()
                      and calls==[['tailscale','status','--json']],(p.stdout,p.stderr,calls))
            for name,self_ip,peers in [
                ('self','127.0.0.1',{'p':{'Online':True,'TailscaleIPs':['127.0.0.1']}}),
                ('offline','127.0.0.9',{'p':{'Online':False,'TailscaleIPs':['127.0.0.1']}}),
                ('malformed','127.0.0.9',{'p':{'Online':True,'TailscaleIPs':['999.0.0.1','127.0.0.1; echo bad']}}),
                ('untyped online flag','127.0.0.9',{'p':{'Online':'true','TailscaleIPs':['127.0.0.1']}})]:
                status_file.write_text(json.dumps({'BackendState':'Running','Self':{'TailscaleIPs':[self_ip]},'Peer':peers}))
                p,data,calls=network_discover()
                check(name+' peers are not queried',p.returncode==0 and data.get('network')=='tailscale'
                      and data.get('computers')==[] and calls==[['tailscale','status','--json']],(p.stdout,p.stderr,calls))
            status_file.write_text(good_status)
            start=time.monotonic();p,data,calls=network_discover(TEST_TAILSCALE_MODE='hang')
            check('a hung tailscale status is bounded without LAN fallback',p.returncode!=0 and time.monotonic()-start<9
                  and 'tailscale' in p.stderr.lower() and calls==[['tailscale','status','--json']],(p.stdout,p.stderr,calls))
            # Hide optional network tools entirely; no host Tailscale installation can leak into these tests.
            no_tail=t/'no-tail'; no_tail.mkdir()
            for folder in (tools,Path('/usr/bin'),Path('/bin')):
                for entry in folder.iterdir():
                    dest=no_tail/entry.name
                    if entry.name not in ('tailscale','ifconfig','ip') and not dest.exists() and not dest.is_symlink() and entry.is_file():dest.symlink_to(entry)
            (no_tail/'ifconfig').symlink_to(ifcfg)
            p,data,calls=network_discover(PATH=str(no_tail))
            check('without Tailscale the automatic path uses ifconfig LAN discovery',p.returncode==0 and data.get('network')=='lan'
                  and any(r['host']=='alice-host' for r in data.get('computers',[])) and calls==[['ifconfig']],(p.stdout,p.stderr,calls))
            p,data,calls=network_discover('--network','tailscale',PATH=str(no_tail))
            check('explicit Tailscale reports a missing command without querying LAN',p.returncode!=0 and 'tailscale' in p.stderr.lower()
                  and calls==[],(p.stdout,p.stderr,calls))
            # U6: the import screens honour an explicit --network over MERCURY_DISCOVERY_NETWORK.
            def ui_net(*args, **extra):
                network_log.write_text('')
                term = Term('project', 'import', *args, extra_env={'MERCURY_DISCOVERY_PORT': str(pa), 'MERCURY_DISCOVERY_SECONDS': '0.4', **extra})
                term.until('IMPORT A PROJECT'); m = term.mark(); term.send(b'\r'); term.until('CHOOSE A COMPUTER', since=m); term.until('alice-host', since=m, seconds=15)
                seg = term.data[m:].decode(errors='replace')
                for _ in range(40):
                    if term.p.poll() is not None: break
                    term.send(b'\x1b'); time.sleep(0.5)
                term.finish(); return seg, [json.loads(x) for x in network_log.read_text().splitlines()]
            seg, calls = ui_net('--network', 'lan', MERCURY_DISCOVERY_NETWORK='tailscale')
            check('U6 import --network lan overrides MERCURY_DISCOVERY_NETWORK=tailscale', 'ON THIS NETWORK' in seg and calls == [['ifconfig']], (seg[-400:], calls))
            seg, calls = ui_net('--network', 'tailscale', MERCURY_DISCOVERY_NETWORK='lan')
            check('U6 import --network tailscale overrides MERCURY_DISCOVERY_NETWORK=lan', 'ON TAILSCALE' in seg and calls == [['tailscale', 'status', '--json']], (seg[-400:], calls))
            seg, calls = ui_net()
            check('U6 without a choice the screens use auto (Tailscale when installed)', 'ON TAILSCALE' in seg and calls == [['tailscale', 'status', '--json']], (seg[-400:], calls))
            seg, calls = ui_net(MERCURY_DISCOVERY_NETWORK='lan')
            check('U6 MERCURY_DISCOVERY_NETWORK still applies without a flag', 'ON THIS NETWORK' in seg and calls == [['ifconfig']], (seg[-400:], calls))
            term = Term('project', 'import', '--network', 'bogus'); rc, screen = term.finish()
            check('U6 an invalid --network is refused before any screen', rc != 0 and 'invalid discovery network' in screen and 'IMPORT A PROJECT' not in screen, (rc, screen[-300:]))
            ifconfig_file.write_text('eth0      Link encap:Ethernet\n          inet addr:127.0.0.2  Bcast:127.0.0.1  Mask:255.255.255.252\n'
                                    '          UP BROADCAST RUNNING MULTICAST  MTU:1500\n')
            p,data,calls=network_discover(PATH=str(no_tail))
            check('legacy Linux ifconfig Bcast output is supported',p.returncode==0 and any(r['host']=='alice-host' for r in data.get('computers',[])),(p.stdout,p.stderr,calls))
            ifconfig_file.write_text('eth0: flags=4098<BROADCAST,MULTICAST> mtu 1500\n    inet 127.0.0.2 netmask 0xfffffffc broadcast 127.0.0.1\n'
                                    'lo0: flags=73<UP,LOOPBACK,BROADCAST> mtu 16384\n    inet 127.0.0.1 broadcast 127.0.0.1\n')
            p,data,calls=network_discover(PATH=str(no_tail))
            check('down and loopback interfaces are not used for LAN discovery',p.returncode!=0 and 'no active LAN' in p.stderr
                  and calls==[['ifconfig']],(p.stdout,p.stderr,calls))
            # Unicast subnet sweep (P4): replies to broadcast queries do not pass a default-deny importer's
            # firewall, so LAN mode also queries each address of a small local subnet directly.
            ifconfig_file.write_text('eth0: flags=4163<UP,BROADCAST,RUNNING,MULTICAST> mtu 1500\n'
                                    '    inet 127.0.0.9 netmask 255.255.255.248 broadcast 127.0.0.1\n')
            p,data,calls=network_discover(PATH=str(no_tail))
            q=set(data.get('queried',[]))
            want={'127.0.0.%d:%d'%(h,pa) for h in (10,11,12,13,14)}
            check('LAN mode queries every other address of the local subnet directly',p.returncode==0 and want<=q
                  and '127.0.0.9:%d'%pa not in q and '127.0.0.8:%d'%pa not in q and '127.0.0.15:%d'%pa not in q,(sorted(q),p.stderr))
            check('LAN mode keeps the broadcast query',p.returncode==0 and '127.0.0.1:%d'%pa in q,sorted(q))
            ifconfig_file.write_text('eth0: flags=4163<UP,BROADCAST,RUNNING,MULTICAST> mtu 1500\n'
                                    '    inet 127.0.5.9 netmask 255.255.0.0 broadcast 127.0.0.1\n')
            p,data,calls=network_discover(PATH=str(no_tail))
            check('subnets larger than /22 are not swept',p.returncode==0 and set(data.get('queried',[]))=={'127.0.0.1:%d'%pa},(data.get('queried'),p.stderr))
            ifconfig_file.write_text('eth0: flags=4163<UP,BROADCAST,RUNNING,MULTICAST> mtu 1500\n'
                                    '    inet 127.0.0.13 netmask 0xfffffffc broadcast 127.0.0.15\n')
            p,data,calls=network_discover(PATH=str(no_tail))
            check('a swept subnet still finds the responder',p.returncode==0 and any(r['host']=='alice-host' for r in data.get('computers',[])) and '127.0.0.14:%d'%pa in data.get('queried',[]),(p.stdout,p.stderr))
            # L1: observe real datagrams on distinct loopback addresses; only .14 answers, and only its second query.
            import collections
            first=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);first.bind(('127.0.0.14',0));lport=first.getsockname()[1]
            listeners={first:'127.0.0.14'}
            for ip in ('127.0.0.12','127.0.0.13','127.0.0.15'):
                so=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);so.bind((ip,lport));listeners[so]=ip
            ifconfig_file.write_text('en0: flags=8863<UP,BROADCAST,RUNNING> mtu 1500\n    inet 127.0.0.13 netmask 0xfffffffc broadcast 127.0.0.15\n')
            counts=collections.Counter(); stop=threading.Event()
            def receive():
                while not stop.is_set():
                    for so in select.select(list(listeners),[],[],0.02)[0]:
                        b,peer=so.recvfrom(2048);ip=listeners[so];counts[ip]+=1
                        if ip=='127.0.0.14' and counts[ip]==2:
                            so.sendto(json.dumps(dict(mercury='here',v=1,nonce=b.split()[2].decode(),instance='peer-instance',user='peer',host='peer-host',ssh_port=22)).encode(),peer)
            th=threading.Thread(target=receive);th.start()
            try: p,data,calls=network_discover(PATH=str(no_tail),MERCURY_DISCOVERY_PORT=str(lport),MERCURY_DISCOVERY_SECONDS='1.7')
            finally:
                stop.set();th.join()
                for so in listeners: so.close()
            check('L1 the sweep really delivers to a unicast-only peer, and retries',p.returncode==0 and any(r['ip']=='127.0.0.14' for r in data.get('computers',[])),(p.stdout,p.stderr))
            check('L1 packet counts: two sweep sends, four broadcast sends, none to own or network address',dict(counts)=={'127.0.0.14':2,'127.0.0.15':4},dict(counts))
            # L2: a malformed (non-contiguous) netmask never becomes a large sweep.
            ifconfig_file.write_text('eth0: flags=4163<UP,BROADCAST,RUNNING,MULTICAST> mtu 1500\n    inet 127.0.0.9 netmask 255.255.0.255 broadcast 127.0.255.9\n')
            p,data,calls=network_discover(PATH=str(no_tail),MERCURY_DISCOVERY_SECONDS='0')
            check('L2 a non-contiguous netmask spanning a large range is not swept',p.returncode==0 and set(data.get('queried',[]))=={'127.0.255.9:%d'%pa},(len(data.get('queried',[])),p.stderr))
            ifconfig_file.write_text('eth0: flags=4163<UP,BROADCAST,RUNNING,MULTICAST> mtu 1500\n    inet 127.0.0.9 netmask 255.255.255.250 broadcast 127.0.0.15\n')
            p,data,calls=network_discover(PATH=str(no_tail),MERCURY_DISCOVERY_SECONDS='0')
            check('L2 a small non-contiguous netmask is not swept either',p.returncode==0 and set(data.get('queried',[]))=={'127.0.0.15:%d'%pa},(sorted(data.get('queried',[])),p.stderr))
            # N6: overlapping interfaces never query any of this computer's own addresses.
            ifconfig_file.write_text('eth0: flags=4163<UP,BROADCAST,RUNNING> mtu 1500\n    inet 127.0.0.9 netmask 255.255.255.248 broadcast 127.0.0.15\n'
                                    'eth1: flags=4163<UP,BROADCAST,RUNNING> mtu 1500\n    inet 127.0.0.10 netmask 255.255.255.248 broadcast 127.0.0.15\n')
            p,data,calls=network_discover(PATH=str(no_tail),MERCURY_DISCOVERY_SECONDS='0')
            q=set(data.get('queried',[]))
            check('N6 no local address is queried across overlapping interfaces',p.returncode==0 and not {'127.0.0.9:%d'%pa,'127.0.0.10:%d'%pa}&q and '127.0.0.11:%d'%pa in q,sorted(q))
            (no_tail/'ifconfig').unlink();(no_tail/'ip').symlink_to(ipcmd)
            p,data,calls=network_discover(PATH=str(no_tail))
            check('ip is used if ifconfig is unavailable',p.returncode==0 and data.get('network')=='lan'
                  and any(r['host']=='alice-host' for r in data.get('computers',[])) and calls==[['ip','-4','-o','addr','show','up']],(p.stdout,p.stderr,calls))
            p,data,calls=network_discover('--network','unknown')
            check('an invalid network selection is refused',p.returncode!=0 and calls==[],(p.stdout,p.stderr,calls))
            term=Term('project','import',extra_env={'MERCURY_DISCOVERY_PORT':str(pa),'MERCURY_DISCOVERY_SECONDS':'0.4'})
            before=accepted()
            ui_flow(term,'alice-host',b'2','tailnet',homes['bob']/'projects/tailnet')
            check('the computer screen labels the Tailscale discovery path','Tailscale' in term.data.decode(errors='replace'),'')
            ui_install(term); rc,screen=term.finish()
            check('Tailscale-discovered peer imports using one SSH authentication',rc==0 and accepted()-before==1
                  and (homes['bob']/'projects/tailnet/README.md').read_text()=='Zeta Notes\n',(rc,screen[-1000:]))
            for prog in (ts,ifcfg,ipcmd):prog.unlink()

            ra.terminate(); ra.wait(timeout=10)
            term = Term('project', 'import', extra_env={'MERCURY_DISCOVERY_ADDRS': addrs, 'MERCURY_DISCOVERY_SECONDS': '1'})
            term.until('IMPORT A PROJECT'); m = term.mark(); term.send(b'\r'); term.until('No open Mercury found', since=m); screen = term.until('49733', since=m, seconds=10)
            check('with nothing found the computer screen explains and offers an address', 'Enter an address' in screen and '49733' in screen, screen[-600:])
            m = term.mark(); term.send(b'm'); term.until('ENTER AN ADDRESS', since=m)
            m = term.mark(); term.send(b'\x1b'); term.until('CHOOSE A COMPUTER', since=m)
            m = term.mark(); term.send(b'\x1b'); term.until('IMPORT A PROJECT', since=m)
            term.send(b'\x1b'); rc, screen = term.finish()
            check('Esc steps back through the screens and leaves without installing', rc == 3 and 'Imported' not in screen, (rc, screen[-400:]))
        finally:
            for r in (ra, rb):
                if r.poll() is None: r.terminate(); r.wait(timeout=10)

        # ---- launcher integration: menu Import -> another Mercury computer | dossier; menu-time responder ----
        noag = t / 'tools-noagents'; noag.mkdir()
        for entry in tools.iterdir():
            if entry.name not in ('claude', 'codex'): (noag / entry.name).symlink_to(entry)
        def silent(port, wait=1.0):
            q = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); q.settimeout(wait); q.sendto(b'MERCURY-DISCOVER 1 probe1234'.ljust(512), ('127.0.0.1', port))
            try: q.recvfrom(2048); got = True
            except OSError: got = False
            q.close(); return not got
        launcher = {'MERCURY_IMPORT_UI_TRACE': str(t / 'ui-trace.log'), 'PATH': str(noag) + ':/usr/bin:/bin', 'MERCURY_DISCOVERY_ADDRS': '127.0.0.1:%d' % pa, 'MERCURY_DISCOVERY_SECONDS': '1', 'MERCURY_DISCOVERY_PORT': str(pb)}
        ra = responder('alice', pa); rdup = None
        try:
            assert wait_reply(pa)
            term = Term(extra_env=launcher)
            term.until('Number [')
            check('the open launcher menu answers discovery', wait_reply(pb))
            rdup = responder('bob', pc); time.sleep(1.5)
            check('a session responder for the same home stays silent while the menu holds discovery', silent(pc))
            m = term.mark(); term.send(b'1\r')
            screen = term.until('From a Claude session dossier', since=m)
            check('menu Import opens the Mercury import screen with both sources', 'IMPORT A PROJECT' in screen and 'From another Mercury computer' in screen, screen[-600:])
            before = accepted()
            ui_flow(term, 'alice-host', b'2', 'zeta', homes['bob'] / 'projects/zeta', start=m)
            fault = noag / 'perl'; fault.write_text('#!/usr/bin/python3\nimport os,sys,time\nargs=sys.argv[1:]\nif len(args)>=2 and args[0].endswith("/packaging/transfer.pl") and args[1]=="place": time.sleep(2)\nos.execv("/usr/bin/perl",["perl"]+args)\n'); fault.chmod(0o755)
            try:
                ui_install(term); term.until('INSTALLING', since=m); time.sleep(0.5); term.send(b'\r\r\r'); m = term.mark()
                screen = term.until('Enter opens it', since=m); time.sleep(2)
            finally: fault.unlink()
            check('D3 keys queued while installing never open the project from the menu', term.p.poll() is None, term.p.poll())
            check('menu import installs over SSH with one authentication and no agent programs', (homes['bob'] / 'projects/zeta/README.md').read_text() == 'Zeta Notes\n' and accepted() - before == 1)
            check('after the import the menu returns focused on the new project with a notice', 'Imported Zeta Notes from' in screen and re.search(r'\u203a\s+[0-9]+\. Zeta Notes|>\s+[0-9]+\. Zeta Notes', re.sub(r'\x1b\[[0-9;?]*[A-Za-z]', '', screen)) is not None, screen[-800:])
            check('the import result notice is drawn in the Mercury accent colour, not as a dimmed hint', b'\x1b[1;38;5;166m  Imported Zeta Notes from' in term.data, term.data[-600:])
            m = term.mark(); term.send(b'1\r'); term.until('IMPORT A PROJECT', since=m)
            m = term.mark(); term.send(b'\r'); term.until('CHOOSE A COMPUTER', since=m)
            m = term.mark(); term.send(b'm'); term.until('ENTER AN ADDRESS', since=m)
            m = term.mark(); term.send(b'\x1b'); term.until('CHOOSE A COMPUTER', since=m)
            m = term.mark(); term.send(b'\x1b'); term.until('IMPORT A PROJECT', since=m)
            m = term.mark(); term.send(b'\x1b'); screen = term.until('START SOMETHING', since=m)   # menu-only text (the import screens also show "Number [")
            check('stepping back out of Import returns to the menu without a failure notice', 'failed' not in screen.lower(), screen[-600:])
            check('the menu still answers discovery after imports and cancellations', wait_reply(pb))
            term.send(b'\x1b'); rc, screen = term.finish()
            check('closing the menu stops its responder', silent(pb, 1.5))
            check('the waiting session responder takes over after the menu closes', wait_reply(pc))
            rdup.terminate(); rdup.wait(timeout=10); rdup = None
            term = Term(extra_env={**launcher, 'MERCURY_DISCOVERY': 'off'})
            term.until('Number [')
            check('MERCURY_DISCOVERY=off keeps the menu silent', silent(pb, 1.5))
            term.send(b'\x1b'); term.finish()
            term = Term(extra_env=launcher)
            term.until('Number ['); m = term.mark(); term.send(b'1\r'); term.until('From a Claude session dossier', since=m)
            m = term.mark(); term.send(b'\x1b[B'); time.sleep(0.2); term.send(b'\r'); rc, screen = term.finish()
            check('the dossier route continues to the existing import launch, not the computer screen', rc != 0 and 'CHOOSE A COMPUTER' not in screen[-3000:], (rc, screen[-800:]))
            check('launching stops the menu responder', silent(pb, 1.5))
            # A launch that keeps running (slow tmux) must already have released discovery to the session.
            slow = t / 'tools-slowtmux'; slow.mkdir()
            for entry in noag.iterdir():
                if entry.name != 'tmux': (slow / entry.name).symlink_to(os.readlink(entry) if entry.is_symlink() else entry)
            (slow / 'tmux').write_text('#!/bin/sh\nsleep 20\nexit 97\n'); (slow / 'tmux').chmod(0o755)
            term = Term(extra_env={**launcher, 'PATH': str(slow) + ':/usr/bin:/bin', 'MERCURY_CLAUDE_BIN': '/bin/true', 'MERCURY_CODEX_BIN': '/bin/true'})
            term.until('Number [')
            check('menu answers before a project is opened', wait_reply(pb))
            term.send(b'3\r'); time.sleep(3)
            check('opening a project stops the menu responder while the launch is still running', term.p.poll() is None and silent(pb, 1.5), term.p.poll())
            term.p.kill(); term.finish()
        finally:
            for r in (ra, rdup):
                if r is not None and r.poll() is None: r.terminate(); r.wait(timeout=10)

        # ---- interactive-import worker (stage A): one connection, one reviewed stage, structured outcomes ----
        class Worker:
            def __init__(self, **extra):
                self.p = subprocess.Popen([bash, str(src / 'bin/mercury-transfer'), '__worker'], env=env('bob', MERCURY_HOME=str(bh), **extra),
                                          cwd=str(homes['bob']), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            def req(self, **kw):
                self.p.stdin.write(json.dumps(kw) + '\n'); self.p.stdin.flush()
                line = self.p.stdout.readline(); assert line, self.p.stderr.read()[-2000:]
                return json.loads(line)
            def close(self):
                self.p.stdin.close(); rc = self.p.wait(timeout=60); self.p.stdout.close(); self.p.stderr.close(); return rc

        # F5: real SSH INSTALL and REPLACE may reuse paths with pre-existing native session logs.
        for operation in ('install', 'replace'):
            pid = 'audit-f5-' + operation; dest_repo = homes['bob'] / 'projects' / pid; dest_collab = bh / 'projects' / pid
            audit_store = t / ('audit-store-' + operation); claude_home = t / ('claude-home-' + operation); external_inbox = t / ('inbox-' + operation)
            (external_inbox / 'codex').mkdir(parents=True)
            bindings = dict(MERCURY_AUDIT_STORE=str(audit_store), CLAUDE_CONFIG_DIR=str(claude_home), MERCURY_INBOX_DIR=str(external_inbox))
            def aud(*args):
                r = mercury('bob', 'audit', *args, extra=bindings); assert r.returncode == 0, (r.stdout, r.stderr); return r
            def tr(path, sid, body):
                d = claude_home / 'projects' / str(path).replace('/', '-').replace('.', '-'); d.mkdir(parents=True, exist_ok=True)
                with (d / (sid + '.jsonl')).open('a') as f: f.write(json.dumps({'type':'user', 'timestamp':'2026-10-06T00:00:00.000Z', 'sessionId':sid, 'cwd':str(path), 'message':{'role':'user', 'content':body}}) + '\n')
            def all_audit_bytes():
                chunks = []
                for area in ('events', 'raw', 'blobs'):
                    for f in (audit_store / area).rglob('*'):
                        if f.is_file(): chunks.append(gzip.decompress(f.read_bytes()) if f.suffix == '.gz' else f.read_bytes())
                return b'\n'.join(chunks)
            if operation == 'replace':
                # A returning project may predate this store, so its native roots were unknown at disable.
                dest_repo.mkdir(); (dest_repo / 'local-only.txt').write_text('synthetic replacement fixture\n')
                r = mercury('bob', 'add-project', pid, str(dest_repo), extra=dict(bindings, MERCURY_AUDIT_STORE=str(t / 'previous-project-store'))); assert r.returncode == 0, r.stderr
            tr(dest_repo, 'older', 'F5-PRIOR-' + operation); aud('disable')
            secrets = ['F5-SSH-SECRET-' + operation + '-' + part for part in ('new', 'append', 'collab', 'inbox')]
            tr(dest_repo, 'off', secrets[0]); tr(dest_repo, 'older', secrets[1]); tr(dest_collab, 'collab-old', secrets[2]); (external_inbox / 'codex/old.md').write_text(secrets[3] + '\n')
            aud('enable')
            w = Worker(**bindings)
            try:
                w.req(op='connect', target=user + '@alice-box'); w.req(op='fetch', project='example-app')
                r = w.req(op='review', id=pid, repo=str(dest_repo)); assert r.get('error') is None, r
                r = w.req(op='install', id=pid, repo=str(dest_repo))
                check('F5 SSH ' + operation + ' completes', r.get('status') == 'installed', r)
            finally: w.close()
            aud('collect', '--project', str(dest_collab)); data = all_audit_bytes()
            check('F5 SSH ' + operation + ' excludes all prior external off content', all(s.encode() not in data for s in secrets))
            tr(dest_repo, 'after', 'F5-SSH-AFTER-' + operation); tr(dest_repo, 'older', 'F5-SSH-APPEND-AFTER-' + operation)
            hint = dest_collab / 'state/audit/collector-state.json'
            if hint.exists(): hint.unlink()
            aud('collect', '--project', str(dest_collab)); data = all_audit_bytes()
            check('F5 SSH ' + operation + ' resumes later external content without recovering excluded bytes', ('F5-SSH-AFTER-' + operation).encode() in data and ('F5-SSH-APPEND-AFTER-' + operation).encode() in data and all(s.encode() not in data for s in secrets))
            aud('verify')
        def calls(): return sum(1 for x in (t / 'remote-calls').read_text().splitlines() if x.startswith(str(homes['alice']) + ' ') and ' project export ' in x + ' ')
        def leftovers(): return [x.name for x in bh.iterdir() if x.name.startswith('.import-')], list((t / 'tmp').glob('mercury-import-ui.*')), list((t / 'tmp').glob('mercury-ssh.*'))
        before_auth, before_exports = accepted(), calls()
        w = Worker()
        r = w.req(op='connect', target=user + '@alice-box')
        check('worker connects once with the key', r.get('status') == 'connected', r)
        r = w.req(op='list')
        check('worker lists projects with sizes to copy', r.get('status') == 'ok' and {x['id'] for x in r['projects']} >= {'example-app', 'zeta-notes'} and all('kb' in x for x in r['projects']), r)
        readme = projects['Example App'] / 'README.md'; original = readme.read_text()
        r = w.req(op='fetch', project='example-app')
        check('worker fetch returns a structured review with a default destination', r.get('op') == 'review' and r.get('id') and r.get('repo') and r.get('source', '').endswith('alice-host') and '.env' in r.get('excluded', []), r)
        readme.write_text('changed after the copy\n')   # the installed bytes must be the reviewed copy
        d1 = homes['bob'] / 'projects' / 'Ui Café one' / 'app'; d2 = homes['bob'] / 'projects' / 'Ui Café two' / 'app'
        r1 = w.req(op='review', id='ui-first', repo=str(d1)); r2 = w.req(op='review', id='ui-second', repo=str(d2))
        check('worker re-reviews destinations with spaces and Unicode', r1.get('error') is None and r2.get('error') is None and r2['repo'] == str(d2) and r2['id'] == 'ui-second', (r1, r2))
        r = w.req(op='install', id='ui-first', repo=str(d1))
        check('worker refuses to install a destination that is not the last reviewed one', r.get('status') == 'error' and 'review' in r.get('message', ''), r)
        r = w.req(op='install', id='ui-second', repo=str(d2))
        rec = (bh / 'projects/ui-second/project.md').read_text() if (bh / 'projects/ui-second/project.md').exists() else ''
        check('worker installs the last reviewed destination and reports it', r.get('status') == 'installed' and r.get('id') == 'ui-second' and r.get('repo') == str(d2), r)
        check('installed files are the reviewed copy, not the later source change', (d2 / 'README.md').read_text() == original)
        check('two reviews leave exactly one provenance note and the final destination', rec.count('## Imported project') == 1 and 'project_id: ui-second' in rec and 'Ui Café two' in rec and not d1.exists() and not (bh / 'projects/ui-first').exists(), rec[-600:])
        check('the whole worker session used one SSH authentication and one export', accepted() - before_auth == 1 and calls() - before_exports == 1, (accepted() - before_auth, calls() - before_exports))
        readme.write_text(original)
        r = w.req(op='fetch', project='zeta-notes'); d3 = homes['bob'] / 'projects' / 'ui-collide'
        r = w.req(op='review', id='ui-collide', repo=str(d3))
        d3.mkdir(mode=0o700)                                   # arrives after review, before install
        r = w.req(op='install', id='ui-collide', repo=str(d3))
        check('a destination that appears after review is kept and nothing is registered', r.get('status') == 'failed' and d3.is_dir() and not list(d3.iterdir()) and not (bh / 'projects/ui-collide').exists(), r)
        r = w.req(op='review', id='ui-kept', repo=str(homes['bob'] / 'projects/ui-kept'))
        fault = tools / 'perl'
        fault.write_text('#!/usr/bin/python3\nimport os,sys\nargs=sys.argv[1:]\nif len(args)>=3 and args[0].endswith("/packaging/transfer.pl") and args[1]=="place" and args[2].endswith("/collab"): os.mkdir(args[3])\nos.execv("/usr/bin/perl",["perl"]+args)\n'); fault.chmod(0o755)
        try: r = w.req(op='install', id='ui-kept', repo=str(homes['bob'] / 'projects/ui-kept'))
        finally: fault.unlink()
        check('a kept repository is reported as retained with its path', r.get('status') == 'retained' and r.get('repo') == str(homes['bob'] / 'projects/ui-kept') and (homes['bob'] / 'projects/ui-kept/README.md').is_file(), r)
        w.req(op='fetch', project='zeta-notes')
        check('closing the worker input ends it and removes the stage, session and connection', w.close() == 0 and leftovers() == ([], [], []), leftovers())
        w = Worker()
        r = w.req(op='connect', target='stranger-box')
        check('without an accepted key the worker asks the caller for a username', r.get('status') == 'need_username' and r.get('default') == user and r.get('host') == 'stranger-box', r)
        r = w.req(op='connect', target='stranger-box', user='someone-else')
        check('a password login without a terminal fails cleanly', r.get('status') == 'error' and 'someone-else' in r.get('message', ''), r)
        w.close()
        check('a failed login leaves nothing behind', leftovers() == ([], [], []), leftovers())
        def masters(): return [l for l in subprocess.run(['ps', '-eo', 'args'], capture_output=True, text=True).stdout.splitlines() if 'ControlPath=' + str(t / 'tmp') in l]
        # R1: a failed review revokes the earlier approval and leaves the staged record pristine.
        fault = tools / 'perl'   # record preparation fails for one id while the flag exists (present from worker start: bash hashes perl)
        fault.write_text('#!/usr/bin/python3\nimport os,sys\nargs=sys.argv[1:]\nif os.path.exists(%r) and "-MJSON::PP" in args and any("Imported project" in a for a in args) and "probe-prep" in args: sys.exit(3)\nos.execv("/usr/bin/perl",["perl"]+args)\n' % str(t / 'prep-fault')); fault.chmod(0o755)
        w = Worker(); w.req(op='connect', target=user + '@alice-box'); w.req(op='fetch', project='example-app')
        good = homes['bob'] / 'projects' / 'probe-good'
        r = w.req(op='review', id='probe-good', repo=str(good)); check('R1 setup: the first review is approved', r.get('error') is None, r)
        r = w.req(op='review', id='probe-bad', repo=str(homes['bob'] / 'projects' / 'bad\nfolder'))
        check('R1 a destination containing control characters is refused at review', r.get('status') == 'error' or r.get('error'), r)
        r = w.req(op='install', id='probe-good', repo=str(good))
        check('R1 after a failed review the earlier approval no longer installs', r.get('status') == 'error' and not good.exists() and not (bh / 'projects/probe-good').exists(), r)
        (t / 'prep-fault').touch()
        try:
            w.req(op='review', id='probe-good', repo=str(good))
            r = w.req(op='review', id='probe-prep', repo=str(homes['bob'] / 'projects/probe-prep'))
        finally: (t / 'prep-fault').unlink()
        check('R1 a record-preparation failure is reported', r.get('status') == 'error' or r.get('error'), r)
        r = w.req(op='install', id='probe-good', repo=str(good))
        check('R1 after a failed preparation the earlier approval no longer installs', r.get('status') == 'error' and not good.exists() and not (bh / 'projects/probe-good').exists(), r)
        w.req(op='review', id='probe-good', repo=str(good)); r = w.req(op='install', id='probe-good', repo=str(good))
        rec = (bh / 'projects/probe-good/project.md').read_text() if r.get('status') == 'installed' else ''
        check('R1 a fresh review then installs a record prepared only for that destination', 'project_id: probe-good' in rec and 'probe-bad' not in rec and 'probe-prep' not in rec and rec.count('## Imported project') == 1, (r, rec[-400:]))
        w.close(); fault.unlink()
        # R2: changing the connection ends the reviewed transfer, whether the new sign-in succeeds or not.
        for target, label in ((user + '@empty-box', 'a successful'), ('stranger-box', 'an unfinished')):
            w = Worker(); w.req(op='connect', target=user + '@alice-box'); w.req(op='fetch', project='example-app')
            d = homes['bob'] / 'projects' / 'probe-switch'
            r = w.req(op='review', id='probe-switch', repo=str(d)); assert r.get('error') is None, r
            w.req(op='connect', target=target)
            r = w.req(op='install', id='probe-switch', repo=str(d))
            check('R2 after %s switch to another computer the old review does not install' % label, r.get('status') == 'error' and not d.exists() and not (bh / 'projects/probe-switch').exists(), r)
            w.close()
        check('R2 switches leave nothing behind', leftovers() == ([], [], []) and not masters(), (leftovers(), masters()))
        # R3: a copy stuck on a healthy connection stops on cancel, owner EOF or TERM, before the source moves on.
        for how in ('cancel', 'eof', 'term'):
            for f in ('gate-started', 'gate-open'): (t / f).unlink(missing_ok=True)
            w = Worker(); r = w.req(op='connect', target=user + '@gate-box'); assert r.get('status') == 'connected', r
            w.p.stdin.write(json.dumps({'op': 'fetch', 'project': 'example-app'}) + '\n'); w.p.stdin.flush()
            for _ in range(200):
                if (t / 'gate-started').exists(): break
                time.sleep(0.1)
            t0 = time.monotonic()
            if how == 'cancel': w.p.stdin.write('{"op":"cancel"}\n'); w.p.stdin.flush()
            elif how == 'eof': w.p.stdin.close()
            else: w.p.send_signal(signal.SIGTERM)
            try: w.p.wait(timeout=8); ended = time.monotonic() - t0
            except subprocess.TimeoutExpired: ended = None
            left = (leftovers(), masters())
            check('R3 %s during a stalled copy ends the worker promptly' % how, ended is not None and ended < 4, ended)
            check('R3 %s during a stalled copy removes stage, session and connection before the source continues' % how, left == (([], [], []), []) and not (t / 'gate-open').exists(), left)
            (t / 'gate-open').touch(); time.sleep(0.5)
            if w.p.poll() is None: w.p.kill(); w.p.wait()
            for fh in (w.p.stdin, w.p.stdout, w.p.stderr):
                try: fh.close()
                except Exception: pass
        # R3: a cancel during publication waits for it and reports the real outcome.
        w = Worker(); w.req(op='connect', target=user + '@alice-box'); w.req(op='fetch', project='zeta-notes')
        d = homes['bob'] / 'projects' / 'probe-late'; w.req(op='review', id='probe-late', repo=str(d))
        fault = tools / 'perl'
        fault.write_text('#!/usr/bin/python3\nimport os,sys,time\nargs=sys.argv[1:]\nif len(args)>=2 and args[0].endswith("/packaging/transfer.pl") and args[1]=="place": time.sleep(2)\nos.execv("/usr/bin/perl",["perl"]+args)\n'); fault.chmod(0o755)
        try:
            w.p.stdin.write(json.dumps({'op': 'install', 'id': 'probe-late', 'repo': str(d)}) + '\n{"op":"cancel"}\n'); w.p.stdin.flush()
            line = w.p.stdout.readline(); rc = w.p.wait(timeout=30)
        finally: fault.unlink()
        r = json.loads(line) if line.strip() else {}
        check('R3 a cancel during publication reports the real outcome (installed)', r.get('status') == 'installed' and (bh / 'projects/probe-late/project.md').is_file() and (d / 'README.md').is_file(), (r, rc))
        for fh in (w.p.stdin, w.p.stdout, w.p.stderr): fh.close()
        check('R3 the worker then ends and leaves nothing behind', leftovers() == ([], [], []) and not masters(), (leftovers(), masters()))
        # R3: owner EOF or TERM during publication never cuts it; the project is complete afterwards.
        for how in ('eof', 'term'):
            w = Worker(); w.req(op='connect', target=user + '@alice-box'); w.req(op='fetch', project='zeta-notes')
            d = homes['bob'] / 'projects' / ('probe-pub-' + how); w.req(op='review', id='probe-pub-' + how, repo=str(d))
            fault = tools / 'perl'; fault.write_text('#!/usr/bin/python3\nimport os,sys,time\nargs=sys.argv[1:]\nif len(args)>=2 and args[0].endswith("/packaging/transfer.pl") and args[1]=="place": time.sleep(2)\nos.execv("/usr/bin/perl",["perl"]+args)\n'); fault.chmod(0o755)
            try:
                w.p.stdin.write(json.dumps({'op': 'install', 'id': 'probe-pub-' + how, 'repo': str(d)}) + '\n'); w.p.stdin.flush(); time.sleep(0.8)
                if how == 'eof': w.p.stdin.close()
                else: w.p.send_signal(signal.SIGTERM)
                w.p.wait(timeout=30)
            finally: fault.unlink()
            for fh in (w.p.stdin, w.p.stdout, w.p.stderr):
                try: fh.close()
                except Exception: pass
            rec = bh / 'projects' / ('probe-pub-' + how) / 'project.md'
            check('R3 %s during publication lets it complete (record and repository placed)' % how, rec.is_file() and (d / 'README.md').is_file(), (rec.exists(), d.exists()))
            check('R3 %s during publication leaves nothing behind' % how, leftovers() == ([], [], []) and not masters(), (leftovers(), masters()))
        # R3a: a sign-in stalled before the SSH banner is cancelled too (no connection exists to close yet).
        srv = socket.socket(); srv.bind(('127.0.0.1', 0)); srv.listen(8); sport = srv.getsockname()[1]; held = []
        def acceptor():
            while True:
                try: c, _ = srv.accept(); held.append(c)
                except OSError: return
        threading.Thread(target=acceptor, daemon=True).start()
        def pending_ssh(): return [l for l in subprocess.run(['ps', '-eo', 'args'], capture_output=True, text=True).stdout.splitlines() if l.startswith(('ssh ', '/usr/bin/ssh ')) and str(sport) in l]
        for how in ('cancel', 'eof', 'term'):
            n0 = len(held); w = Worker()
            w.p.stdin.write(json.dumps({'op': 'connect', 'target': '%s@127.0.0.1:%d' % (user, sport)}) + '\n'); w.p.stdin.flush()
            for _ in range(100):
                if len(held) > n0: break
                time.sleep(0.1)
            time.sleep(0.3); t0 = time.monotonic()
            if how == 'cancel': w.p.stdin.write('{"op":"cancel"}\n'); w.p.stdin.flush()
            elif how == 'eof': w.p.stdin.close()
            else: w.p.send_signal(signal.SIGTERM)
            try: w.p.wait(timeout=8); ended = time.monotonic() - t0
            except subprocess.TimeoutExpired: ended = None
            left = (leftovers(), masters(), pending_ssh())
            check('R3a %s during a sign-in stalled before the banner ends the worker promptly' % how, len(held) > n0 and ended is not None and ended < 2.5, (len(held), ended))
            check('R3a %s during a stalled sign-in leaves no session, stage or ssh behind before the server lets go' % how, left == (([], [], []), [], []), left)
            if w.p.poll() is None: w.p.kill(); w.p.wait()
            for fh in (w.p.stdin, w.p.stdout, w.p.stderr):
                try: fh.close()
                except Exception: pass
        srv.close()
        for c in held: c.close()
        # ---- walkthrough: replacing an installed project (screens only; the scripted CLI still refuses) ----
        P = homes['bob'] / 'projects' / 'rep-a'
        w = Worker(); w.req(op='connect', target=user + '@alice-box'); w.req(op='fetch', project='example-app')
        w.req(op='review', id='rep-a', repo=str(P)); r = w.req(op='install', id='rep-a', repo=str(P)); w.close()
        assert r.get('status') == 'installed', r
        (P / 'local-only.txt').write_text('work that exists only here\n'); (bh / 'projects/rep-a/notes').mkdir(exist_ok=True); (bh / 'projects/rep-a/notes/local.md').write_text('local history\n')
        w = Worker(); w.req(op='connect', target=user + '@alice-box'); w.req(op='fetch', project='example-app')
        r = w.req(op='review', id='rep-a', repo='')
        check('reviewing an installed id proposes replacing it, into its own repository folder, with a warning', r.get('error') is None and (r.get('replace') or {}).get('id') == 'rep-a' and (r.get('replace') or {}).get('repo_deleted') is True and r.get('repo') == str(P) and 'permanently' in (r.get('warning') or ''), r)
        live = bh / 'projects/rep-a/state/live'; live.mkdir(parents=True, exist_ok=True); (live / 'mercury-live.pid').write_text(str(os.getpid()) + '\n')
        r = w.req(op='review', id='rep-a', repo='')
        check('a project with an open session cannot be replaced (the review says why)', 'open' in (r.get('error') or '') and 'session' in (r.get('error') or ''), r)
        r2 = w.req(op='install', id='rep-a', repo=str(P))
        check('install refuses to replace a project with an open session and changes nothing', r2.get('status') == 'error' and (P / 'local-only.txt').is_file() and (bh / 'projects/rep-a/notes/local.md').is_file(), r2)
        (live / 'mercury-live.pid').unlink()
        p = mercury('bob', 'add-project', 'Rep Share', str(P)); assert p.returncode == 0, p.stderr
        r = w.req(op='review', id='rep-a', repo='')
        check('a repository folder shared with another project is never deleted by a replace', r.get('error') and 'rep-share' in r['error'], r)
        p = mercury('bob', 'project', 'delete', 'rep-share', '--confirm'); assert p.returncode == 0, p.stderr
        rec_a = bh / 'projects/rep-a/project.md'; orig_a = rec_a.read_text()
        rec_a.write_text(re.sub(r'^repo_dir:.*$', 'repo_dir: ' + str(homes['bob']), orig_a, flags=re.M))
        r = w.req(op='review', id='rep-a', repo='')
        check('a replace never deletes a folder containing the home folder or the Mercury home', bool(r.get('error')) and ('home folder' in r['error'] or 'Mercury home' in r['error']), r)
        rec_a.write_text(orig_a)
        Q = homes['bob'] / 'projects' / 'rep-a-new'
        r = w.req(op='review', id='rep-a', repo=str(Q))
        check('replacing into a different folder keeps the old repository folder', r.get('error') is None and (r.get('replace') or {}).get('repo_deleted') is False and str(P) in (r.get('warning') or ''), r)
        r = w.req(op='review', id='rep-a', repo='')
        r = w.req(op='install', id='rep-a', repo=str(P))
        rec = (bh / 'projects/rep-a/project.md').read_text() if (bh / 'projects/rep-a/project.md').exists() else ''
        check('replace installs the imported copy and reports it as a replacement', r.get('status') == 'installed' and r.get('replaced') in (True, 1, '1') and 'project_id: rep-a' in rec and (P / 'README.md').is_file(), r)
        check('the replaced repository and history are deleted permanently (no local-only files remain)', not (P / 'local-only.txt').exists() and not (bh / 'projects/rep-a/notes/local.md').exists() and rec.count('## Imported project') == 1)
        w.close(); check('a replace leaves nothing behind', leftovers() == ([], [], []) and not masters(), (leftovers(), masters()))
        p = mercury('bob', 'project', 'import', '--from', user + '@alice-box', '--project', 'example-app', '--id', 'rep-a', '--repo', str(homes['bob'] / 'projects/rep-cli'), '--yes')
        check('the scripted CLI still refuses an installed id (no replace without the screens)', p.returncode != 0 and 'already exists' in p.stderr and not (homes['bob'] / 'projects/rep-cli').exists(), p.stderr[-300:])
        w = Worker(); w.req(op='connect', target=user + '@alice-box'); w.req(op='fetch', project='example-app')
        (homes['bob'] / 'projects' / 'taken-folder').mkdir()
        r = w.req(op='review', id='fresh-id', repo=str(homes['bob'] / 'projects' / 'taken-folder'))
        check('a failed review keeps the requested id and folder and uses screen wording', r.get('id') == 'fresh-id' and r.get('repo') == str(homes['bob'] / 'projects' / 'taken-folder') and '--' not in (r.get('error') or '') and r.get('error'), r)
        w.close()
        # ---- replace review F1-F4: the destructive approval is bound to what was reviewed; one transaction ----
        def fresh_replace(pid, repo, marker='local-only.txt'):
            # a registered local project `pid` at `repo` with local-only work in the repository and history
            repo.mkdir(parents=True, exist_ok=True); (repo / marker).write_text('only here\n')
            p = mercury('bob', 'add-project', pid, str(repo)); assert p.returncode == 0, p.stderr
            d = bh / 'projects' / pid; (d / 'notes').mkdir(exist_ok=True); (d / 'notes/local.md').write_text('local history\n')
            return d
        def review_for(pid, repo_arg=''):
            w = Worker(); w.req(op='connect', target=user + '@alice-box'); w.req(op='fetch', project='example-app')
            return w, w.req(op='review', id=pid, repo=repo_arg)
        # F1: the old folder is replaced by a link to unrelated data after REVIEW -> refused, everything survives.
        lc = homes['bob'] / 'work' / 'link-change'; unrelated = homes['bob'] / 'unrelated-data'
        d = fresh_replace('link-change', lc); unrelated.mkdir(); (unrelated / 'sentinel').write_text('keep\n')
        w, r = review_for('link-change'); assert r.get('error') is None and r['replace']['repo_deleted'], r
        lc.rename(lc.with_name('link-change-original')); lc.symlink_to(unrelated)
        r = w.req(op='install', id='link-change', repo=r['repo'])
        check('F1 a folder retargeted by a link after REVIEW is refused and nothing is deleted', r.get('status') not in ('installed',) and 'nothing was changed' in r.get('message', '') and (unrelated / 'sentinel').is_file() and (lc.with_name('link-change-original') / 'local-only.txt').is_file() and (d / 'notes/local.md').is_file() and lc.is_symlink(), r)
        w.close(); lc.unlink(); lc.with_name('link-change-original').rename(lc)
        # F1: a different folder recreated at the same path after REVIEW (same path, other identity) -> refused.
        w, r = review_for('link-change'); assert r.get('error') is None and r['replace']['repo_deleted'], r
        lc.rename(lc.with_name('link-change-original')); lc.mkdir(); (lc / 'sentinel').write_text('keep\n')
        r = w.req(op='install', id='link-change', repo=r['repo'])
        check('F1 a folder swapped at the same path after REVIEW is refused and nothing is deleted', r.get('status') != 'installed' and 'nothing was changed' in r.get('message', '') and (lc / 'sentinel').is_file() and (lc.with_name('link-change-original') / 'local-only.txt').is_file() and (d / 'notes/local.md').is_file(), r)
        w.close(); shutil.rmtree(lc); lc.with_name('link-change-original').rename(lc)
        # F1: a parent folder retargeted after REVIEW -> refused.
        par = homes['bob'] / 'work2'; rp = par / 'anc' / 'repo'; other_tree = homes['bob'] / 'other-tree'
        d2 = fresh_replace('anc-change', rp); (other_tree / 'anc' / 'repo').mkdir(parents=True); (other_tree / 'anc' / 'repo' / 'sentinel').write_text('keep\n')
        w, r = review_for('anc-change'); assert r.get('error') is None and r['replace']['repo_deleted'], r
        par.rename(homes['bob'] / 'work2-original'); par.symlink_to(other_tree)
        r = w.req(op='install', id='anc-change', repo=r['repo'])
        check('F1 a parent folder retargeted after REVIEW is refused and nothing is deleted', r.get('status') != 'installed' and (other_tree / 'anc/repo/sentinel').is_file() and (homes['bob'] / 'work2-original/anc/repo/local-only.txt').is_file() and (d2 / 'notes/local.md').is_file(), r)
        w.close(); par.unlink(); (homes['bob'] / 'work2-original').rename(par)
        # F1: the record changed after REVIEW (a rename) -> refused.
        w, r = review_for('anc-change'); assert r.get('error') is None, r
        p = mercury('bob', 'project', 'rename', 'anc-change', 'Renamed Meanwhile'); assert p.returncode == 0, p.stderr
        r = w.req(op='install', id='anc-change', repo=r['repo'])
        check('F1 a project record changed after REVIEW is refused and nothing is deleted', r.get('status') != 'installed' and 'nothing was changed' in r.get('message', '') and (rp / 'local-only.txt').is_file() and (d2 / 'notes/local.md').is_file() and 'Renamed Meanwhile' in (d2 / 'project.md').read_text(), r)
        w.close()
        # F3: owners of the folder that cannot be established block the replace (fail closed).
        shared = homes['bob'] / 'work' / 'shared-f3'; d3 = fresh_replace('owner-a', shared)
        p = mercury('bob', 'add-project', 'owner-b', str(shared)); assert p.returncode == 0, p.stderr
        ob = bh / 'projects' / 'owner-b'
        for label, lock, unlock in (('an unreadable record', lambda: (ob / 'project.md').chmod(0), lambda: (ob / 'project.md').chmod(0o644)),
                                    ('an unreadable record folder', lambda: ob.chmod(0), lambda: ob.chmod(0o755))):
            lock()
            try:
                w, r = review_for('owner-a')
                r2 = w.req(op='install', id='owner-a', repo=str(shared)); w.close()
            finally: unlock()
            check('F3 %s of another project blocks the replace and names it' % label, bool(r.get('error')) and 'owner-b' in r['error'] and r2.get('status') != 'installed' and (shared / 'local-only.txt').is_file() and (d3 / 'notes/local.md').is_file(), (r.get('error'), r2))
        orig_b = (ob / 'project.md').read_text(); (ob / 'project.md').write_text(re.sub(r'^repo_dir:.*$', 'repo_dir: relative/not-resolvable', orig_b, flags=re.M))
        w, r = review_for('owner-a'); w.close(); (ob / 'project.md').write_text(orig_b)
        check('F3 an unresolvable repository path of another project blocks the replace', bool(r.get('error')) and 'owner-b' in r['error'] and (shared / 'local-only.txt').is_file(), r.get('error'))
        p = mercury('bob', 'project', 'delete', 'owner-b', '--confirm'); assert p.returncode == 0, p.stderr
        # F2: a registration attempted while the replace is in progress waits or refuses; it never lands mid-way.
        pause = tools / 'perl'
        # The pause is inside the transaction, after its checks and right before the old folder is moved aside.
        pause.write_text('#!/usr/bin/python3\nimport os,sys,time\nargs=sys.argv[1:]\nif os.path.exists(%r) and any(".mercury-replaced-" in a for a in args):\n    open(%r,"w").close(); time.sleep(4)\nos.execv("/usr/bin/perl",["perl"]+args)\n' % (str(t / 'pause-on'), str(t / 'paused'))); pause.chmod(0o755)
        try:
            w, r = review_for('owner-a'); assert r.get('error') is None, r
            (t / 'pause-on').touch()
            w.p.stdin.write(json.dumps({'op': 'install', 'id': 'owner-a', 'repo': str(shared)}) + '\n'); w.p.stdin.flush()
            for _ in range(100):
                if (t / 'paused').exists(): break
                time.sleep(0.1)
            reg = subprocess.Popen([bash, str(src / 'bin/mercury'), 'add-project', 'late-owner', str(shared)], env=env('bob'), cwd=str(homes['bob']), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            time.sleep(1.5); mid = reg.poll(); mid_record = (bh / 'projects/late-owner').exists()
            r = json.loads(w.p.stdout.readline()); reg.wait(timeout=60); w.close()
        finally:
            (t / 'pause-on').unlink(missing_ok=True); (t / 'paused').unlink(missing_ok=True); pause.unlink()
        check('F2 a registration during the replace cannot complete inside it (it waits for, or is refused by, the transaction)', not mid_record and (mid is None or mid != 0), (mid, mid_record, reg.returncode))
        check('F2 the replace completed as one transaction', r.get('status') == 'installed' and (shared / 'README.md').is_file() and not (shared / 'local-only.txt').exists(), r)
        if (bh / 'projects/late-owner').exists(): mercury('bob', 'project', 'delete', 'late-owner', '--confirm')
        # F1 (race): the folder is swapped after the transaction's checks but before its move -> moved back, refused.
        rc_repo = homes['bob'] / 'work' / 'race-a'; drc = fresh_replace('race-a', rc_repo)
        pause.write_text('#!/usr/bin/python3\nimport os,sys,time\nargs=sys.argv[1:]\nif os.path.exists(%r) and any(".mercury-replaced-" in a for a in args):\n    open(%r,"w").close(); time.sleep(4)\nos.execv("/usr/bin/perl",["perl"]+args)\n' % (str(t / 'pause-on'), str(t / 'paused'))); pause.chmod(0o755)
        try:
            w, r = review_for('race-a'); assert r.get('error') is None, r
            (t / 'pause-on').touch()
            w.p.stdin.write(json.dumps({'op': 'install', 'id': 'race-a', 'repo': r['repo']}) + '\n'); w.p.stdin.flush()
            for _ in range(100):
                if (t / 'paused').exists(): break
                time.sleep(0.1)
            rc_repo.rename(rc_repo.with_name('race-a-original')); rc_repo.mkdir(); (rc_repo / 'sentinel').write_text('keep\n')
            r = json.loads(w.p.stdout.readline()); w.close()
        finally:
            (t / 'pause-on').unlink(missing_ok=True); (t / 'paused').unlink(missing_ok=True); pause.unlink()
        check('F1 a folder swapped inside the transaction window is moved back and the replace refused', r.get('status') != 'installed' and 'nothing was changed' in r.get('message', '') and (rc_repo / 'sentinel').is_file() and (rc_repo.with_name('race-a-original') / 'local-only.txt').is_file() and (drc / 'notes/local.md').is_file(), r)
        # F4: failures report what really happened; before commit the previous project is restored.
        d4 = fresh_replace('phase-a', homes['bob'] / 'work' / 'phase-a')
        for label, cond, expect in (('the repository placement', 'args[2].endswith("/repo")', 'restored'), ('the record placement', 'args[2].endswith("/collab")', 'incoming copy is kept at')):
            fault = tools / 'perl'
            fault.write_text('#!/usr/bin/python3\nimport os,sys\nargs=sys.argv[1:]\nif os.path.exists(%r) and len(args)>=3 and args[0].endswith("/packaging/transfer.pl") and args[1]=="place" and %s: sys.exit(1)\nos.execv("/usr/bin/perl",["perl"]+args)\n' % (str(t / 'fault-on'), cond)); fault.chmod(0o755)
            try:
                w, r = review_for('phase-a'); assert r.get('error') is None, r
                (t / 'fault-on').touch(); r = w.req(op='install', id='phase-a', repo=r['repo']); w.close()
            finally: (t / 'fault-on').unlink(missing_ok=True); fault.unlink()
            msg = r.get('message', '')
            check('F4 a failure at %s is reported truthfully (never a bare "nothing was changed")' % label, r.get('status') != 'installed' and expect in msg and (d4 / 'notes/local.md').is_file(), r)
            if expect == 'restored':
                check('F4 before commit the previous project is restored exactly', (homes['bob'] / 'work/phase-a/local-only.txt').is_file() and (d4 / 'notes/local.md').is_file())
            else:
                kept = re.search(r'incoming copy is kept at (\S+?)[;.]?(?:\s|$)', msg)
                check('F4 after a failed record registration the previous project is restored as a pair and the incoming copy kept aside', 'restored unchanged' in msg and (homes['bob'] / 'work/phase-a/local-only.txt').is_file() and kept is not None and (Path(kept.group(1)) / 'README.md').is_file(), msg)
                if kept: shutil.rmtree(kept.group(1), ignore_errors=True)
        # ---- replace review r1: RC1-RC4 ----
        def shim(cond_py, action_py):
            f = tools / 'perl'
            f.write_text('#!/usr/bin/python3\nimport os,sys,time,shutil\nfrom pathlib import Path\nargs=sys.argv[1:]\nif os.path.exists(%r) and (%s):\n%s\nos.execv("/usr/bin/perl",["perl"]+args)\n' % (str(t / 'shim-on'), cond_py, action_py)); f.chmod(0o755)
            return f
        def install_async(w, pid, repo):
            w.p.stdin.write(json.dumps({'op': 'install', 'id': pid, 'repo': repo}) + '\n'); w.p.stdin.flush()
        def wait_flag(name):
            for _ in range(150):
                if (t / name).exists(): return True
                time.sleep(0.1)
            return False
        # RC1: the history is swapped inside the transaction, right before it is moved -> moved back, refused.
        hs_repo = homes['bob'] / 'work' / 'history-swap'; dh = fresh_replace('history-swap', hs_repo)
        f = shim('len(args)>=3 and args[0].endswith("/packaging/transfer.pl") and args[1]=="move" and args[2].rstrip("/").endswith("/projects/history-swap")',
                 '    open(%r,"w").close(); time.sleep(4)' % str(t / 'paused'))
        try:
            w, r = review_for('history-swap'); assert r.get('error') is None, r
            (t / 'shim-on').touch(); install_async(w, 'history-swap', r['repo']); assert wait_flag('paused')
            saved = homes['bob'] / 'saved-history'; dh.rename(saved); shutil.copytree(saved, dh, symlinks=True)
            (dh / 'unreviewed-history').write_text('swap\n'); rec = dh / 'project.md'; rec.write_text(re.sub(r'^project_name:.*$', 'project_name: Swapped', rec.read_text(), flags=re.M))
            r = json.loads(w.p.stdout.readline()); w.close()
        finally: (t / 'shim-on').unlink(missing_ok=True); (t / 'paused').unlink(missing_ok=True); f.unlink()
        check('RC1 a history swapped inside the transaction is never deleted (moved back, refused)', r.get('status') != 'installed' and (dh / 'unreviewed-history').is_file() and (saved / 'notes/local.md').is_file() and (hs_repo / 'local-only.txt').is_file(), r)
        # RC2: record publication fails -> the old history is paired with the OLD repository again; the incoming copy is kept aside.
        rf_repo = homes['bob'] / 'work' / 'record-fail'; drf = fresh_replace('record-fail', rf_repo)
        f = shim('len(args)>=3 and args[0].endswith("/packaging/transfer.pl") and args[1]=="place" and args[2].endswith("/collab")', '    sys.exit(1)')
        try:
            w, r = review_for('record-fail'); assert r.get('error') is None, r
            (t / 'shim-on').touch(); r = w.req(op='install', id='record-fail', repo=r['repo']); w.close()
        finally: (t / 'shim-on').unlink(missing_ok=True); f.unlink()
        msg = r.get('message', ''); kept = re.search(r'incoming copy is kept at (\S+?)[;.]?(?:\s|$)', msg)
        check('RC2 after a failed record publication the restored record resolves to its own old repository', r.get('status') != 'installed' and (drf / 'notes/local.md').is_file() and (rf_repo / 'local-only.txt').is_file() and not (rf_repo / 'README.md').exists(), (r, sorted(p.name for p in rf_repo.iterdir()) if rf_repo.exists() else None))
        check('RC2 the incoming copy is kept aside at the path the message names', kept is not None and (Path(kept.group(1)) / 'README.md').is_file(), msg)
        if kept: shutil.rmtree(kept.group(1), ignore_errors=True)
        # RC3: the original path is occupied when rolling back -> nothing is nested or claimed restored; locations reported.
        ro_repo = homes['bob'] / 'work' / 'restore-occupied'; dro = fresh_replace('restore-occupied', ro_repo)
        f = shim('len(args)>=3 and args[0].endswith("/packaging/transfer.pl") and args[1]=="place" and args[2].endswith("/repo")',
                 '    Path(%r).mkdir(exist_ok=True); Path(%r, "occupant").write_text("x"); sys.exit(1)' % (str(ro_repo), str(ro_repo)))
        try:
            w, r = review_for('restore-occupied'); assert r.get('error') is None, r
            (t / 'shim-on').touch(); r = w.req(op='install', id='restore-occupied', repo=r['repo']); w.close()
        finally: (t / 'shim-on').unlink(missing_ok=True); f.unlink()
        msg = r.get('message', '')
        held = re.findall(r'kept at (\S+?)[;.,]?(?:\s|$)', msg)
        check('RC3 an occupied original path is never treated as restored, and nothing is nested inside it', 'restored unchanged' not in msg and (ro_repo / 'occupant').is_file() and not any(n.startswith('.mercury-replaced') for n in os.listdir(ro_repo)), (msg, os.listdir(ro_repo)))
        check('RC3 the held repository and history are reported where they are, and the history is not registered against the occupant', any((Path(h) / 'local-only.txt').is_file() for h in held) and any((Path(h) / 'notes/local.md').is_file() for h in held) and not (dro / 'project.md').exists(), (msg, held))
        # RC4: a launch admitted by the runtime lock (no PID yet) refuses the replace before anything moves.
        lw_repo = homes['bob'] / 'work' / 'launch-window'; dlw = fresh_replace('launch-window', lw_repo)
        (dlw / 'state/live').mkdir(parents=True, exist_ok=True); lockf = dlw / 'state/live/launch.lock'; lockf.write_text('')
        holder = open(lockf, 'r+'); fcntl.flock(holder, fcntl.LOCK_EX)
        try:
            w, r = review_for('launch-window')
            r2 = w.req(op='install', id='launch-window', repo=r.get('repo') or str(lw_repo)); w.close()
        finally: fcntl.flock(holder, fcntl.LOCK_UN); holder.close()
        check('RC4 a held runtime launch lock refuses the replace and nothing is moved or deleted', r2.get('status') != 'installed' and 'launch' in (r2.get('message', '') + (r.get('error') or '')) and (lw_repo / 'local-only.txt').is_file() and (dlw / 'notes/local.md').is_file() and lockf.is_file(), (r.get('error'), r2))
        # ---- replace review r2: RC5 - deletion never follows a mount inside the replaced project ----
        class NsWorker(Worker):
            # The real worker inside a private (unprivileged) user+mount namespace, optionally with a bind mount.
            def __init__(self, mount_from=None, mount_at=None):
                pre = 'mount --bind "$2" "$3" && ' if mount_from else ''
                self.p = subprocess.Popen(['unshare', '-rm', '--propagation', 'private', 'sh', '-c', pre + 'exec "$0" "$1" __worker', bash, str(src / 'bin/mercury-transfer'), str(mount_from or ''), str(mount_at or '')],
                                          env=env('bob', MERCURY_HOME=str(bh)), cwd=str(homes['bob']), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if subprocess.run(['unshare', '-rm', 'true'], capture_output=True).returncode == 0:
            outside = homes['bob'] / 'outside-project'; outside.mkdir(); (outside / 'keep-external').write_text('not part of any project\n')
            mh_repo = homes['bob'] / 'work' / 'mounted-history'; dmh = fresh_replace('mounted-history', mh_repo); (dmh / 'notes/mounted').mkdir()
            # (a) the mount exists at REVIEW: the review refuses and names it.
            w = NsWorker(outside, dmh / 'notes/mounted'); w.req(op='connect', target=user + '@alice-box'); w.req(op='fetch', project='example-app')
            r = w.req(op='review', id='mounted-history', repo='')
            r2 = w.req(op='install', id='mounted-history', repo=r.get('repo') or str(mh_repo)); w.close()
            check('RC5 mounted content inside the replaced history is refused at REVIEW, and nothing external is touched', 'mount' in (r.get('error') or '') and r2.get('status') != 'installed' and (outside / 'keep-external').is_file() and (mh_repo / 'local-only.txt').is_file(), (r.get('error'), r2))
            # (b) the mount appears after REVIEW (inside the worker's namespace): the transaction refuses it.
            w = NsWorker(); w.req(op='connect', target=user + '@alice-box'); w.req(op='fetch', project='example-app')
            r = w.req(op='review', id='mounted-history', repo=''); assert r.get('error') is None, r
            pid = w.p.pid   # unshare and sh exec into the worker: same process, inside the namespace
            m = subprocess.run(['nsenter', '-t', str(pid), '-U', '-m', '--preserve-credentials', 'mount', '--bind', str(outside), str(dmh / 'notes/mounted')], capture_output=True, text=True)
            assert m.returncode == 0, m.stderr
            r2 = w.req(op='install', id='mounted-history', repo=r['repo']); w.close()
            check('RC5 a mount added after REVIEW refuses the replace before anything is deleted', r2.get('status') != 'installed' and 'mount' in r2.get('message', '') and (outside / 'keep-external').is_file() and (mh_repo / 'local-only.txt').is_file() and (dmh / 'notes/local.md').is_file(), r2)
            # (c) the old repository is mounted content too: never deleted through.
            ext_repo = homes['bob'] / 'outside-repo'; ext_repo.mkdir(); (ext_repo / 'keep-repo').write_text('external\n')
            w = NsWorker(ext_repo, mh_repo); w.req(op='connect', target=user + '@alice-box'); w.req(op='fetch', project='example-app')
            r = w.req(op='review', id='mounted-history', repo=''); w.close()
            check('RC5 a mounted repository folder is refused at REVIEW', 'mount' in (r.get('error') or '') and (ext_repo / 'keep-repo').is_file(), r.get('error'))
            # (d) a mount appears inside the held history after the transaction's checks (during publication):
            #     the final cleanup never deletes through it; the replace is installed and what remains is named.
            f = shim('len(args)>=3 and args[0].endswith("/packaging/transfer.pl") and args[1]=="place" and args[2].endswith("/repo")',
                     '    open(%r,"w").close(); time.sleep(5)' % str(t / 'paused'))
            try:
                w = NsWorker(); w.req(op='connect', target=user + '@alice-box'); w.req(op='fetch', project='example-app')
                r = w.req(op='review', id='mounted-history', repo=''); assert r.get('error') is None, r
                (t / 'shim-on').touch(); install_async(w, 'mounted-history', r['repo']); assert wait_flag('paused')
                held = [x for x in bh.iterdir() if x.name.startswith('.replace-mounted-history.')][0] / 'history' / 'notes' / 'mounted'
                m = subprocess.run(['nsenter', '-t', str(w.p.pid), '-U', '-m', '--preserve-credentials', 'mount', '--bind', str(outside), str(held)], capture_output=True, text=True)
                assert m.returncode == 0, m.stderr
                r2 = json.loads(w.p.stdout.readline()); w.close()
            finally: (t / 'shim-on').unlink(missing_ok=True); (t / 'paused').unlink(missing_ok=True); f.unlink()
            check('RC5 the final cleanup never deletes through a mount that appeared after the checks', r2.get('status') == 'installed' and (outside / 'keep-external').is_file() and 'mount' in r2.get('message', '') and '.replace-mounted-history.' in r2.get('message', ''), r2)
            for x in bh.iterdir():
                if x.name.startswith('.replace-mounted-history.'): shutil.rmtree(x)
            check('RC5 mount tests leave nothing behind', leftovers() == ([], [], []) and not masters(), (leftovers(), masters()))
        else:
            print('SKIP RC5 mount regressions: unprivileged mount namespaces are unavailable on this host')
        # R4: ssh's own reason reaches the caller for a changed host key and a refused connection.
        other = keys / 'otherhost'; subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', str(other)], check=True)
        (t / 'changed_known_hosts').write_text('[127.0.0.1]:%d %s\n' % (port, ' '.join((keys / 'otherhost.pub').read_text().split()[:2])))
        w = Worker(); r = w.req(op='connect', target=user + '@changed-box')
        check('R4 a changed host key is refused with ssh\'s warning in the reply', r.get('status') == 'error' and 'IDENTIFICATION HAS CHANGED' in r.get('detail', '') and 'Host key verification failed' in r.get('detail', ''), r)
        s2 = socket.socket(); s2.bind(('127.0.0.1', 0)); closed = s2.getsockname()[1]; s2.close()
        r = w.req(op='connect', target='%s@127.0.0.1:%d' % (user, closed))
        check('R4 a refused connection carries ssh\'s reason in the reply', r.get('status') == 'error' and 'refused' in r.get('detail', '').lower(), r)
        w.close(); check('R4 failed connections leave nothing behind', leftovers() == ([], [], []) and not masters(), (leftovers(), masters()))

        # ---- streamed discovery: the first answer is usable before the scan ends ----
        ra = responder('alice', pa)
        try:
            assert wait_reply(pa)
            sp = subprocess.Popen([bash, str(src / 'bin/mercury-transfer'), '__discover-stream'], env=env('bob', MERCURY_DISCOVERY_ADDRS='127.0.0.1:%d,127.0.0.1:%d' % (pa, pb), MERCURY_DISCOVERY_SECONDS='2.5'),
                                  cwd=str(homes['bob']), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            t0 = time.monotonic(); first = json.loads(sp.stdout.readline()); t1 = time.monotonic()
            late = responder('noisy', pb)
            rest = [json.loads(x) for x in sp.stdout.read().splitlines()]; sp.wait(timeout=30)
            late.terminate(); late.wait(timeout=10)
            check('the first computer streams out before the scan finishes', first.get('host') == 'alice-host' and t1 - t0 < 2.0 and not first.get('done'), (first, t1 - t0))
            check('a computer that answers later is appended once, then the scan ends with a done line', [x.get('host') for x in rest if x.get('instance')] == ['noisy-host'] and rest[-1].get('done') == 1 and rest[-1].get('found') == 2, rest)
        finally:
            ra.terminate(); ra.wait(timeout=10)

        # ---- import screens (stage B): input safety, ssh terminal hand-off, outcomes ----
        ANSI = re.compile(r'\x1b\[[0-9;?]*[A-Za-z]')
        def plain(b): return ANSI.sub('', b.decode(errors='replace'))
        def ui_manual(term, addr):
            term.until('IMPORT A PROJECT'); m = term.mark(); term.send(b'\r'); term.until('CHOOSE A COMPUTER', since=m)
            m = term.mark(); term.send(b'm'); term.until('Address [', since=m)
            m = term.mark(); term.send(addr.encode() + b'\r'); return m
        def ui_back_out(term):
            # Esc until the screens exit: keys that land during a step change are discarded by design.
            for _ in range(40):
                if term.p.poll() is not None: break
                term.send(b'\x1b'); time.sleep(0.5)
            return term.finish()
        noaddr = {'MERCURY_DISCOVERY_ADDRS': '127.0.0.1:%d' % pc, 'MERCURY_DISCOVERY_SECONDS': '0.3'}
        # D3: keys typed during a (slow) copy are discarded; the review opens on CANCEL; held Enter never installs.
        before = sorted(x.name for x in (bh / 'projects').iterdir())
        term = Term('project', 'import', extra_env=noaddr)
        m = ui_manual(term, user + '@slow-box'); term.until('CHOOSE A PROJECT', since=m)
        m = term.mark(); term.send(b'1\r'); term.until('COPYING', since=m)
        for _ in range(3): term.send(b'\x1b[D\x1b[D\r'); time.sleep(0.3)
        term.until('[ CANCEL ]', since=m, seconds=90); time.sleep(0.5)
        check('D3 the review opens focused on CANCEL even after keys typed during the copy', '› [ CANCEL ]' in plain(term.data[m:]) and '› [ INSTALL ]' not in plain(term.data[m:]), plain(term.data[m:])[-900:])
        check('D3 keys typed during the copy installed nothing', sorted(x.name for x in (bh / 'projects').iterdir()) == before)
        m = term.mark(); term.send(b'\x1b[200~\x1b[D\x1b[D\r\x1b[201~'); time.sleep(0.8)
        check('D3 pasted text containing arrows and Enter is never an action', sorted(x.name for x in (bh / 'projects').iterdir()) == before and term.p.poll() is None and '› [ INSTALL ]' not in plain(term.data[m:]))
        term.send(b'\r'); rc, screen = term.finish()
        check('D3 a held or repeated Enter on the review cancels and installs nothing', rc == 3 and sorted(x.name for x in (bh / 'projects').iterdir()) == before and 'nothing was installed' in screen, (rc, screen[-300:]))
        check('D3 the terminal settings are restored after the screens', term.restored())
        # D3: a terminal too small to show the essentials cannot install.
        term = Term('project', 'import', extra_env=noaddr, size=(10, 60))
        m = ui_manual(term, user + '@alice-box'); term.until('CHOOSE A PROJECT', since=m)
        m = term.mark(); term.send(b'2\r'); term.until('Enlarge the terminal', since=m)
        before = sorted(x.name for x in (bh / 'projects').iterdir())
        term.send(b'\x1b[D'); time.sleep(0.3); term.send(b'\x1b[D'); time.sleep(0.3)
        check('D3 INSTALL cannot be focused when the review does not fit', '› [ INSTALL ]' not in plain(term.data[m:]))
        rc, screen = ui_back_out(term)
        check('D3 a tiny terminal installs nothing', sorted(x.name for x in (bh / 'projects').iterdir()) == before and rc == 3, rc)
        # D3: keys typed while a changed destination is re-reviewed are discarded before the review takes keys.
        fault = tools / 'perl'   # the record rewrite for ui-slowrev takes 2 s (present from UI start: bash hashes perl)
        fault.write_text('#!/usr/bin/python3\nimport os,sys,time\nargs=sys.argv[1:]\nif "-MJSON::PP" in args and any("Imported project" in a for a in args) and "ui-slowrev" in args: time.sleep(2)\nos.execv("/usr/bin/perl",["perl"]+args)\n'); fault.chmod(0o755)
        try:
            term = Term('project', 'import', extra_env=noaddr)
            m = ui_manual(term, user + '@alice-box'); term.until('CHOOSE A PROJECT', since=m)
            m = term.mark(); term.send(b'2\r'); term.until('[ CANCEL ]', since=m)
            m = term.mark(); term.send(LEFT); time.sleep(0.2); term.send(b'\r'); term.until('Project id [', since=m)
            m = term.mark(); term.send(b'\x15ui-slowrev\t\x15' + str(homes['bob'] / 'projects/ui-slowrev').encode() + b'\r'); time.sleep(0.6)
            term.send(LEFT); time.sleep(0.1); term.send(LEFT); time.sleep(0.1); term.send(b'\r')
            term.until('ui-slowrev', since=m); time.sleep(1.5)
            check('D3 keys typed during a re-review never install', term.p.poll() is None and not (bh / 'projects/ui-slowrev').exists(), term.p.poll())
            ui_back_out(term)
        finally: fault.unlink()
        # D4: the first-contact host-key question is asked by ssh on the normal screen, then the screens resume.
        (t / 'fresh_known_hosts').write_text('')
        term = Term('project', 'import', extra_env=noaddr)
        m = ui_manual(term, user + '@fresh-box'); term.until('continue connecting', since=m)
        seg = term.data[m:]
        check('D4 the screens are left before ssh asks the host-key question', seg.rfind(b'\x1b[?1049l') != -1 and seg.rfind(b'\x1b[?1049l') < seg.find(b'continue connecting'), seg[-400:])
        m = term.mark(); term.send(b'yes\n'); term.until('CHOOSE A PROJECT', since=m)
        check('D4 after the answer the screens resume and list the projects', 'Example App' in plain(term.data[m:]))
        rc, screen = ui_back_out(term)
        check('D4 the terminal is restored after a first-contact sign-in', term.restored() and rc == 3, rc)
        # D4: a changed host key is refused by ssh, its warning stays readable, and no password is offered.
        term = Term('project', 'import', extra_env=noaddr)
        m = ui_manual(term, user + '@changed-box'); term.until('Press Enter to return to Mercury', since=m)
        seg = plain(term.data[m:])
        check('D4 a changed host key shows ssh\'s warning and offers no username or password', 'IDENTIFICATION HAS CHANGED' in seg and 'Username' not in seg and 'password:' not in seg, seg[-700:])
        m = term.mark(); term.send(b'\r'); term.until('CHOOSE A COMPUTER', since=m); term.until('could not connect', since=m, seconds=5)
        check('D4 after the failed sign-in the computer screen shows why', 'could not connect' in plain(term.data[m:]).lower(), plain(term.data[m:])[-500:])
        rc, screen = ui_back_out(term); check('D4 terminal restored after a refused sign-in', term.restored())
        # D4: key+password server through the screens: username dialog, then ssh's own password prompt once.
        term = Term('project', 'import', extra_env=noaddr)
        m = ui_manual(term, user + '@combo-box'); term.until('SIGN IN TO', since=m)
        m = term.mark(); term.send(b'\r'); term.until('password:', since=m)
        seg = term.data[m:]
        check('D4 the password is asked by ssh on the normal screen, after the screens were left', seg.rfind(b'\x1b[?1049l') < seg.find(b'password:') and b'SSH sign-in to' in seg, seg[-400:])
        m = term.mark(); term.send(b'wrong\n'); term.until('Press Enter to return to Mercury', since=m)
        check('D4 one rejected password is asked once', plain(term.data[m:]).count('password:') == 0 and 'Sign-in failed' in plain(term.data[m:]))
        m = term.mark(); term.send(b'\r'); term.until('CHOOSE A COMPUTER', since=m); rc, screen = ui_back_out(term)
        check('D4 terminal restored after a password attempt', term.restored())
        # D4: Ctrl+C at ssh's password prompt cancels the import cleanly.
        term = Term('project', 'import', extra_env=noaddr)
        m = ui_manual(term, user + '@combo-box'); term.until('SIGN IN TO', since=m)
        m = term.mark(); term.send(b'\r'); term.until('password:', since=m); time.sleep(0.3)
        t0 = time.monotonic(); term.send(b'\x03'); term.until('Import cancelled', seconds=20); elapsed = time.monotonic() - t0
        rc, screen = term.finish(); time.sleep(1)
        check('D4 Ctrl+C at the ssh password prompt cancels promptly', rc == 3 and elapsed < 4 and 'nothing was installed' in screen, (rc, elapsed, screen[-300:]))
        check('D4 terminal restored and nothing left after Ctrl+C at the password prompt', term.restored() and leftovers() == ([], [], []), leftovers())
        # D5: cancelling during the copy leaves no stage, engine or connection behind.
        term = Term('project', 'import', extra_env=noaddr)
        m = ui_manual(term, user + '@slow-box'); term.until('CHOOSE A PROJECT', since=m)
        m = term.mark(); term.send(b'1\r'); term.until('COPYING', since=m); time.sleep(0.6)
        t0 = time.monotonic(); term.send(b'\x1b'); term.until('Import cancelled', seconds=20); elapsed = time.monotonic() - t0
        rc, screen = term.finish(); time.sleep(1)
        check('D5 Esc during the copy stops it promptly (not after the copy would have ended)', elapsed < 4, elapsed)
        check('D5 Esc during the copy cancels and prints that nothing was installed', rc == 3 and 'Import cancelled; nothing was installed.' in screen, (rc, screen[-300:]))
        check('D5 a cancelled copy leaves no stage, session or connection', leftovers() == ([], [], []), leftovers())
        # D5: a listing failure is a notice on the computer screen, not a crash.
        term = Term('project', 'import', extra_env=noaddr)
        m = ui_manual(term, user + '@old-box'); term.until('update it there', since=m)
        check('D5 a listing failure stays on the computer screen with the reason', 'CHOOSE A COMPUTER' in plain(term.data[m:]))
        ui_back_out(term)
        # D5: a kept repository is reported with its path after the screens close.
        fault = tools / 'perl'
        fault.write_text('#!/usr/bin/python3\nimport os,sys\nargs=sys.argv[1:]\nif len(args)>=3 and args[0].endswith("/packaging/transfer.pl") and args[1]=="place" and args[2].endswith("/collab"): os.mkdir(args[3])\nos.execv("/usr/bin/perl",["perl"]+args)\n'); fault.chmod(0o755)
        try:
            term = Term('project', 'import', extra_env=noaddr)
            m = ui_manual(term, user + '@alice-box'); term.until('CHOOSE A PROJECT', since=m)
            m = term.mark(); term.send(b'2\r'); term.until('REVIEW IMPORT', since=m)
            m = term.mark(); term.send(b'\x1b[D'); time.sleep(0.2); term.send(b'\r'); term.until('Project id [', since=m)
            m = term.mark(); term.send(b'\x15ui-kept2\t\x15' + str(homes['bob'] / 'projects/ui-kept2').encode() + b'\r'); term.until('REVIEW IMPORT', since=m)
            ui_install(term); rc, screen = term.finish()
        finally: fault.unlink()
        check('D5 a kept repository is reported with its exact path after the screens close', rc == 4 and 'Repository copy kept at: ' + str(homes['bob'] / 'projects/ui-kept2') in plain(screen.encode()), (rc, screen[-400:]))

        # ---- walkthrough: no flicker. A key sign-in stays on the Mercury screen; redraws never clear the whole screen.
        term = Term('project', 'import', extra_env=noaddr)
        m0 = ui_manual(term, user + '@alice-box'); term.until('CHOOSE A PROJECT', since=m0)
        seg = term.data[m0:]
        check('a key sign-in never leaves the Mercury screen (no flash of the normal terminal)', b'\x1b[?1049l' not in seg and b'SSH sign-in to' not in seg, plain(seg)[-400:])
        first = term.data.find(b'\x1b[?1049h')
        check('redraws paint over the previous frame instead of clearing the whole screen', term.data.count(b'\x1b[2J', first) <= 1, term.data.count(b'\x1b[2J', first))
        ui_back_out(term)
        # A sign-in stalled before the SSH banner can be left with Esc from the Mercury screen.
        stall = socket.socket(); stall.bind(('127.0.0.1', 0)); stall.listen(4); stalled = []
        threading.Thread(target=lambda: [stalled.append(stall.accept()[0]) for _ in range(4)], daemon=True).start()
        try:
            term = Term('project', 'import', extra_env=noaddr)
            m = ui_manual(term, '%s@127.0.0.1:%d' % (user, stall.getsockname()[1])); term.until('SIGNING IN', since=m)
            time.sleep(0.8); m = term.mark(); term.send(b'\x1b'); term.until('CHOOSE A COMPUTER', since=m, seconds=8)
            check('Esc during a stalled sign-in returns to the computer screen', b'\x1b[?1049l' not in term.data[m:], plain(term.data[m:])[-300:])
            ui_back_out(term)
        finally:
            stall.close()
            for c in stalled: c.close()
        check('a cancelled sign-in leaves nothing behind', leftovers() == ([], [], []) and not masters(), (leftovers(), masters()))

        # Replacing through the screens: the second import of an installed project offers REPLACE with a warning.
        term = Term('project', 'import', extra_env=noaddr); m = ui_manual(term, user + '@many-box'); term.until('CHOOSE A PROJECT', since=m)
        m = term.mark(); term.send(b'3\r'); term.until('[ CANCEL ]', since=m); time.sleep(0.4)
        check('a first import of a project is a plain install', '[ INSTALL ]' in plain(term.data[m:]) and 'already installed' not in plain(term.data[m:]), plain(term.data[m:])[-600:])
        m = term.mark(); ui_install(term); term.until('Imported', since=m, seconds=30); rc, screen = term.finish()
        rp = homes['bob'] / 'projects' / 'm03'; assert rc == 0 and rp.is_dir(), (rc, screen[-300:])
        (rp / 'local-only.txt').write_text('only here\n')
        term = Term('project', 'import', extra_env=noaddr); m = ui_manual(term, user + '@many-box'); term.until('CHOOSE A PROJECT', since=m)
        m = term.mark(); term.send(b'3\r'); term.until('[ CANCEL ]', since=m); time.sleep(0.4); seg = plain(term.data[m:])
        check('importing an installed project again warns and offers REPLACE (focus still on CANCEL)', 'many-03 is already installed here' in seg and '[ REPLACE ]' in seg and '\u203a [ CANCEL ]' in seg and 'permanently' in seg, seg[-700:])
        m = term.mark(); ui_install(term); term.until('Replaced project many-03', since=m, seconds=30); rc, screen = term.finish()
        check('REPLACE installs the new copy and deletes the old one permanently', rc == 0 and (rp / 'README.md').is_file() and not (rp / 'local-only.txt').exists(), (rc, screen[-300:]))

        # ---- stage B revision: U1-U5 ----
        def installed_names(): return sorted(x.name for x in (bh / 'projects').iterdir())
        def own_procs(term):
            # (pid, args) of term's process and its descendants only (N1: a concurrent run of the suite from the
            # same source must never be signalled or counted).
            rows = [l.split(None, 2) for l in subprocess.run(['ps', '-eo', 'pid,ppid,args'], capture_output=True, text=True).stdout.splitlines()[1:]]
            rows = [(int(r[0]), int(r[1]), r[2]) for r in rows if len(r) == 3]
            mine, grew = {term.p.pid}, True
            while grew:
                grew = False
                for pid, ppid, _ in rows:
                    if ppid in mine and pid not in mine: mine.add(pid); grew = True
            return [(pid, args) for pid, _, args in rows if pid in mine]
        def ui_pid(term): return [pid for pid, args in own_procs(term) if str(src / 'bin/mercury-import-ui') in args and 'perl' in args.split()[0]]
        def worker_of(pid):
            rows = [l.split(None, 2) for l in subprocess.run(['ps', '-eo', 'pid,ppid,args'], capture_output=True, text=True).stdout.splitlines()[1:]]
            return [int(r[0]) for r in rows if len(r) == 3 and int(r[1]) == pid and '__worker' in r[2]]
        slow_place = lambda extra='': ('#!/usr/bin/python3\nimport os,sys,time\nargs=sys.argv[1:]\nif len(args)>=2 and args[0].endswith("/packaging/transfer.pl") and args[1]=="place":\n    time.sleep(3)\n' + extra + 'os.execv("/usr/bin/perl",["perl"]+args)\n')
        def to_review(term, host=user + '@alice-box', key=b'2', new_id=None):
            m = ui_manual(term, host); term.until('CHOOSE A PROJECT', since=m)
            m = term.mark(); term.send(key + b'\r'); term.until('[ CANCEL ]', since=m); time.sleep(0.4)
            if new_id:
                m = term.mark(); term.send(LEFT); time.sleep(0.2); term.send(b'\r'); term.until('Project id [', since=m)
                m = term.mark(); term.send(b'\x15' + new_id.encode() + b'\t\x15' + str(homes['bob'] / 'projects' / new_id).encode() + b'\r'); term.until(new_id, since=m); term.until('[ CANCEL ]', since=m); time.sleep(0.4)
        # U1: a bracketed paste split at any byte never acts; a split arrow or UTF-8 character is still one key.
        term = Term('project', 'import', extra_env=noaddr); to_review(term)
        before = installed_names(); P = b'\x1b[200~\x1b[D\x1b[D\r\x1b[201~'
        for k in range(2, len(P)):
            term.send(P[:k]); time.sleep(0.3); term.send(P[k:]); time.sleep(0.3)
        check('U1 a paste split at every opener, payload and terminator byte never installs', term.p.poll() is None and installed_names() == before, (term.p.poll(), installed_names()))
        m = term.mark(); term.send(b'\x1b['); time.sleep(0.3); term.send(b'D'); term.until('› [ CHANGE NAME / FOLDER ]', since=m)
        m = term.mark(); term.send(b'\r'); term.until('Project id [', since=m)
        e = 'é'.encode(); dest = str(homes['bob'] / 'projects' / 'ui-caf').encode()
        m = term.mark(); term.send(b'\x15ui-utf\t\x15' + dest + e[:1]); time.sleep(0.3); term.send(e[1:] + b'\r'); term.until('[ CANCEL ]', since=m)
        check('U1 a UTF-8 character split across reads arrives whole', 'ui-café' in plain(term.data[m:]), plain(term.data[m:])[-500:])
        term.send(b'\x1b[200~' + b'x' * 300000); time.sleep(1)
        check('U1 an unterminated oversized paste neither acts nor stops the screens', term.p.poll() is None and installed_names() == before)
        time.sleep(5); term.send(P[:1]); time.sleep(0.3); term.send(P[1:]); rc, screen = term.finish()
        check('U1 after an abandoned paste, Esc still cancels and nothing was installed', rc == 3 and installed_names() == before, rc)
        # N1: the signal helper only reaches this fixture's own screens; a bystander from the same source survives.
        bystander = Term('project', 'import', extra_env=noaddr); bystander.until('IMPORT A PROJECT')
        # U2: a signal to the screens during publication reports the real, settled outcome.
        for kind, extra, want_rc, want in (('installed', '', 0, 'Imported Zeta Notes'),
                                           ('retained', '    if args[2].endswith("/collab"): os.mkdir(args[3])\n', 4, 'Repository copy kept at')):
            fault = tools / 'perl'; fault.write_text(slow_place(extra)); fault.chmod(0o755)
            try:
                term = Term('project', 'import', extra_env=noaddr); nid = 'ui-sig-' + kind; to_review(term, new_id=nid)
                m = term.mark(); ui_install(term); term.until('INSTALLING', since=m); time.sleep(0.8)
                for pid in ui_pid(term): os.kill(pid, signal.SIGTERM)
                term.until(want, since=m, seconds=30); rc, screen = term.finish()
            finally: fault.unlink()
            check('U2 TERM to the screens during publication reports %s, not a cancellation' % kind, rc == want_rc and want in screen and 'nothing was installed' not in screen, (rc, screen[-400:]))
        check('N1 a concurrent import screen from the same source is never signalled by the helper', bystander.p.poll() is None and bystander.p.pid not in ui_pid(term), bystander.p.poll())
        ui_back_out(bystander)
        # U2: an engine lost during publication is never reported as "nothing was installed".
        fault = tools / 'perl'; fault.write_text(slow_place()); fault.chmod(0o755)
        try:
            term = Term('project', 'import', extra_env=noaddr); to_review(term, new_id='ui-lost')
            m = term.mark(); ui_install(term); term.until('INSTALLING', since=m); time.sleep(0.8)
            for pid in ui_pid(term):
                for wp in worker_of(pid): os.kill(wp, signal.SIGKILL)
            term.until('Import failed', since=m, seconds=30); rc, screen = term.finish(); time.sleep(4)
        finally: fault.unlink()
        check('U2 a lost engine during publication reports an unknown outcome, never "nothing was installed"', rc == 2 and 'nothing was installed' not in screen and 'check' in screen.lower(), (rc, screen[-400:]))
        # U2: the launcher gets the real result (notice and focus) when its import screens are signalled mid-publication.
        fault = noag / 'perl'; fault.write_text(slow_place()); fault.chmod(0o755)
        try:
            term = Term(extra_env={**launcher, **noaddr}); term.until('Number [')
            m = term.mark(); term.send(b'1\r'); term.until('IMPORT A PROJECT', since=m)
            to_review(term, new_id='ui-sig-menu')
            m = term.mark(); ui_install(term); term.until('INSTALLING', since=m); time.sleep(0.8)
            for pid in ui_pid(term): os.kill(pid, signal.SIGTERM)
            screen = term.until('Enter opens it', since=m)
            check('U2 the launcher shows the real import after a signal during publication', 'Imported Zeta Notes' in screen and (bh / 'projects/ui-sig-menu/project.md').is_file(), screen[-400:])
            term.send(b'\x1b'); term.finish()
            # Screens killed outright mid-publication leave no result: the menu must not claim a zero-write.
            term = Term(extra_env={**launcher, **noaddr}); term.until('Number [')
            m = term.mark(); term.send(b'1\r'); term.until('IMPORT A PROJECT', since=m)
            to_review(term, new_id='ui-kill-menu')
            m = term.mark(); ui_install(term); term.until('INSTALLING', since=m); time.sleep(0.8)
            for pid in ui_pid(term): os.kill(pid, signal.SIGKILL)
            term.until('START SOMETHING', since=m); term.until('check the project list', since=m, seconds=10); screen = plain(term.data[m:])
            check('U2 a launcher whose screens died mid-publication says to check, never "nothing was installed"', 'check the project list' in screen and 'nothing was installed' not in screen.split('START SOMETHING')[-1], screen[-500:])
            term.send(b'\x1b'); term.finish(); time.sleep(3)
        finally: fault.unlink()
        # U3: a computer arriving while "Enter an address" (or a typed number) is selected never changes the choice.
        # Scripted responders capture the query and answer only when released: a deterministic late arrival.
        class Held:
            def __init__(self, host):
                self.q = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); self.q.bind(('127.0.0.1', 0)); self.port = self.q.getsockname()[1]
                self.host, self.go, self.stop = host, threading.Event(), False
                threading.Thread(target=self.run, daemon=True).start()
            def run(self):
                self.q.settimeout(0.1); ask = None
                while not self.stop:
                    try: data, addr = self.q.recvfrom(2048); ask = (data.split()[2].decode(), addr)
                    except (OSError, IndexError): pass
                    if ask and self.go.is_set():
                        self.q.sendto(json.dumps({'mercury': 'here', 'v': '1', 'nonce': ask[0], 'instance': 'held-' + self.host, 'user': user, 'host': self.host, 'ssh_port': port}).encode(), ask[1]); ask = None; self.go.clear()
            def close(self): self.stop = True; time.sleep(0.2); self.q.close()
        h1, h2 = Held('alice-host'), Held('late-host')
        live = {'MERCURY_DISCOVERY_ADDRS': '127.0.0.1:%d,127.0.0.1:%d' % (h1.port, h2.port), 'MERCURY_DISCOVERY_SECONDS': '15'}
        def scans(term): return [a for _, a in own_procs(term) if 'discover-stream' in a]
        try:
            term = Term('project', 'import', extra_env=live)
            term.until('IMPORT A PROJECT'); m = term.mark(); term.send(b'\r'); term.until('Looking for open Mercury', since=m)
            m = term.mark(); term.send(b'\x1b[F'); term.until('›  m. Enter an address', since=m); time.sleep(1.8)
            m = term.mark(); h1.go.set(); term.until('alice-host', since=m, seconds=10); time.sleep(0.6)
            check('U3 the manual action stays selected when a computer arrives', '›  1.' not in term.data[m:].decode(errors='replace'), term.data[m:].decode(errors='replace')[-400:])
            m = term.mark(); term.send(b'\r'); term.until('Address [', since=m)
            m = term.mark(); term.send(b'\x1b'); term.until('CHOOSE A COMPUTER', since=m)
            m = term.mark(); term.send(b'1'); term.until('> 1', since=m)
            m = term.mark(); h2.go.set(); term.until('late-host', since=m, seconds=10); time.sleep(0.4)
            m = term.mark(); term.send(b'\r'); term.until('CHOOSE A PROJECT', since=m)
            check('U3 a typed number keeps its computer when another arrives', 'alice-host' in plain(term.data[m:]), plain(term.data[m:])[-300:])
            check('U3 leaving the computer screen stops its scan', not scans(term), scans(term))
            ui_back_out(term)
        finally: h1.close(); h2.close()
        # U4: the source screen takes typed numbers like the menu; 2 opens the dossier route without any network use.
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); probe.bind(('127.0.0.1', 0)); probe.setblocking(False)
        quiet = {'MERCURY_DISCOVERY_ADDRS': '127.0.0.1:%d' % probe.getsockname()[1], 'MERCURY_DISCOVERY_SECONDS': '0.5'}
        term = Term('project', 'import', extra_env=quiet); term.until('IMPORT A PROJECT')
        m = term.mark(); term.send(b'3'); term.until('Choose 1 or 2', since=m)
        m = term.mark(); term.send(b'2'); time.sleep(0.3); term.send(b'\r'); rc, screen = term.finish(); time.sleep(0.5)
        try: probe.recv(2048); asked = True
        except OSError: asked = False
        check('U4 typing 2 chooses the dossier route without searching the network', rc == 5 and 'CHOOSE A COMPUTER' not in screen and not asked, (rc, asked))
        term = Term('project', 'import', extra_env=quiet); term.until('IMPORT A PROJECT')
        m = term.mark(); term.send(b'\x1b[B'); time.sleep(0.2); term.send(b'1'); time.sleep(0.2); term.send(b'\r'); term.until('CHOOSE A COMPUTER', since=m)
        check('U4 a typed 1 overrides the arrow focus', True); ui_back_out(term)
        term = Term('project', 'import', extra_env=quiet); term.until('IMPORT A PROJECT')
        m = term.mark(); term.send(b'\x1b[B'); time.sleep(0.2); term.send(b'\r'); rc, screen = term.finish()
        check('U4 the arrow choice still works', rc == 5, rc)
        probe.close()
        # U5: long lists scroll so the focused row is always visible, also after a resize; Enter takes what is shown.
        term = Term('project', 'import', extra_env=noaddr, size=(24, 80))
        m = ui_manual(term, user + '@many-box'); term.until('CHOOSE A PROJECT', since=m); term.until('Many 01', since=m)
        check('U5 setup: an 80x24 screen cannot show all 18 projects', 'Many 18' not in plain(term.data[m:]))
        m = term.mark(); term.send(b'\x1b[F'); term.until('›  18. Many 18', since=m)
        m = term.mark(); term.send(b'\x1b[H'); term.until('›  1. Many 01', since=m)
        for _ in range(17): term.send(b'\x1b[B'); time.sleep(0.05)
        m2 = term.mark(); term.until('›  18. Many 18', since=m)
        m = term.mark(); term.resize(16, 80); term.until('›  18. Many 18', since=m)
        check('U5 the last project stays visible and focused after moving down and after a resize', True)
        m = term.mark(); term.send(b'\r'); term.until('[ CANCEL ]', since=m)
        check('U5 Enter copies exactly the visible focused project', 'Project      Many 18' in plain(term.data[m:]), plain(term.data[m:])[-300:])
        term.send(b'\x1b'); term.finish()
        term = Term('project', 'import', extra_env=noaddr, size=(12, 80))
        term.until('IMPORT A PROJECT'); m = term.mark(); term.send(b'\r'); term.until('CHOOSE A COMPUTER', since=m); time.sleep(0.8)
        m = term.mark(); term.send(b'\x1b[F'); term.until('›  m. Enter an address', since=m)
        check('U5 on a short terminal the manual-address row scrolls into view', True); ui_back_out(term)
    finally:
        try: os.kill(int((t / 'sshd.pid').read_text()), signal.SIGTERM)
        except Exception: pass
        # A run that stopped early may leave workers or SSH masters of its own private folder; end them.
        subprocess.run(['pkill', '-f', str(t) + '/'], capture_output=True)
print(str(passed) + ' passed, 0 failed')
