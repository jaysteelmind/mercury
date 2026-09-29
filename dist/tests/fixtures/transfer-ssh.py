# 2026-09-27 — protocol_version: 1
"""Project import over SSH (P2) against a real private sshd on loopback.

Every remote session is pinned by its authorized key to a disposable HOME and PATH, so neither side
ever reads the real home. The client uses a PATH ssh wrapper that adds this test's config (keys,
known_hosts, port); the product itself runs plain `ssh`.
"""
import fcntl, hashlib, json, os, pty, re, select, shutil, signal, socket, stat, subprocess, sys, tempfile, termios, threading, time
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
    homes = {n: t / n for n in ('alice', 'bob', 'empty', 'old', 'noisy')}
    for h in homes.values(): h.mkdir()
    base = dict(PATH=str(tools) + ':/usr/bin:/bin', SHELL='/bin/bash', LANG='C.UTF-8', TERM='xterm-256color',
                MERCURY_DISABLE_LOCAL_PROFILE='1', MERCURY_TELEMETRY_DISABLE='1', MERCURY_FORENSICS='0', GIT_CONFIG_NOSYSTEM='1',
                GIT_AUTHOR_NAME='T', GIT_AUTHOR_EMAIL='t@example.invalid', GIT_COMMITTER_NAME='T', GIT_COMMITTER_EMAIL='t@example.invalid')
    (t / 'tmp').mkdir()
    def env(who, **extra): return {**base, 'HOME': str(homes[who]), 'MERCURY_HOST_LABEL': who + '-host', 'TMPDIR': str(t / 'tmp'), **extra}
    def mercury(who, *args, extra=None, timeout=120):
        return subprocess.run([bash, str(src / 'bin/mercury'), *args], env=env(who, **(extra or {})), cwd=str(homes[who]),
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
    for who in ('alice', 'bob', 'noisy'):
        p = mercury(who, 'init', str(homes[who] / '.mercury')); check(who + ' home initialized', p.returncode == 0, p.stderr)

    # Remote Mercury is installed where a noninteractive SSH PATH usually cannot see it.
    def install_remote_mercury(home, body=None):
        b = home / '.local/bin'; b.mkdir(parents=True, exist_ok=True); m = b / 'mercury'
        m.write_text(body or ('#!/bin/sh\nexport PATH=' + str(tools) + ':$PATH MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 MERCURY_HOST_LABEL=alice-host\nexec ' + bash + ' ' + str(src / 'bin/mercury') + ' "$@"\n'))
        m.chmod(0o755)
    install_remote_mercury(homes['alice'])
    install_remote_mercury(homes['bob'])  # the 'self' scenario reaches this computer's own Mercury
    install_remote_mercury(homes['old'], '#!/bin/sh\necho "usage: mercury [--help]" >&2\nexit 2\n')
    install_remote_mercury(homes['noisy'])
    for rc in ('.zshenv', '.bashrc', '.profile'): (homes['noisy'] / rc).write_text('echo "Welcome to the noisy host"\n')
    end255 = t / 'end255-bin'; end255.mkdir()
    (end255 / 'mercury').write_text('#!/bin/sh\nif [ "$2" = export ]; then "$HOME/.local/bin/mercury" "$@"; exit 255; fi\nexec "$HOME/.local/bin/mercury" "$@"\n'); (end255 / 'mercury').chmod(0o755)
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
    source_before = (tree(projects['Example App']), tree(ah / 'projects'))

    # Private sshd: one key per remote scenario, each pinned to its own HOME/PATH.
    keys = t / 'keys'; keys.mkdir()
    subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', str(keys / 'host')], check=True)
    scen = {'alice': (homes['alice'], '/usr/bin:/bin'), 'self': (homes['bob'], '/usr/bin:/bin'), 'empty': (homes['empty'], '/usr/bin:/bin'),
            'old': (homes['old'], '/usr/bin:/bin'), 'noisy': (homes['noisy'], '/usr/bin:/bin'), 'trunc': (homes['alice'], str(trunc) + ':/usr/bin:/bin'), 'end255': (homes['alice'], str(end255) + ':/usr/bin:/bin')}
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
        class Term:
            def __init__(self, *args, extra_env=None, program='bin/mercury'):
                self.m, s = pty.openpty(); self.data = b''
                def ctty(): os.setsid(); fcntl.ioctl(0, termios.TIOCSCTTY, 0)
                self.p = subprocess.Popen([bash, str(src / program), *args], env=env('bob', **(extra_env or {})), cwd=str(homes['bob']),
                                          stdin=s, stdout=s, stderr=s, preexec_fn=ctty)
                os.close(s)
            def mark(self): return len(self.data)
            def until(self, needle, seconds=60, since=0):
                end = time.monotonic() + seconds
                while time.monotonic() < end:
                    if needle.encode() in self.data[since:]: return self.data[since:].decode(errors='replace')
                    if select.select([self.m], [], [], .05)[0]:
                        try: self.data += os.read(self.m, 65536)
                        except OSError: break
                if needle.encode() in self.data[since:]: return self.data[since:].decode(errors='replace')
                raise AssertionError('missing ' + needle + ': ' + self.data.decode(errors='replace')[-2500:])
            def send(self, b): os.write(self.m, b)
            def finish(self):
                try:
                    while select.select([self.m], [], [], .2)[0]: self.data += os.read(self.m, 65536)
                except OSError: pass
                rc = self.p.wait(timeout=60); os.close(self.m); return rc, self.data.decode(errors='replace')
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
            proc = subprocess.Popen([bash, str(src / 'bin/mercury'), 'project', 'discover', '--json'], env=env('bob', MERCURY_DISCOVERY_ADDRS=addrs, MERCURY_DISCOVERY_SECONDS='3'), cwd=str(homes['bob']), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            time.sleep(0.8); ra = responder('alice', pa)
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
            term = Term('project', 'import', '--id', 'found', '--repo', str(homes['bob'] / 'projects/found'), extra_env={'MERCURY_DISCOVERY_ADDRS': addrs, 'MERCURY_DISCOVERY_SECONDS': '2'})
            screen = term.until('Computer')
            check('picker shows the discovered computer and a manual choice', (user + '@alice-host') in screen and '127.0.0.1' in screen and 'manually' in screen.lower(), screen[-800:])
            term.send(b'1\n'); term.until('Project number'); term.send(b'1\n'); term.until('Install'); term.send(b'y\n')
            rc, screen = term.finish()
            check('picker imports from the discovered computer over SSH', rc == 0 and (homes['bob'] / 'projects/found/README.md').read_text() == 'Example App\n', (rc, screen[-800:]))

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
            rc,screen=term.finish()
            check('a failed Tailscale lookup stops the picker without hidden LAN or manual prompts',rc!=0
                  and 'Tailscale' in screen and 'Enter user@host' not in screen and 'Computer [' not in screen,(rc,screen))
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
            term=Term('project','import','--id','tailnet','--repo',str(homes['bob']/'projects/tailnet'),extra_env={
                'MERCURY_DISCOVERY_PORT':str(pa),'MERCURY_DISCOVERY_SECONDS':'0.4'})
            screen=term.until('Computer');check('picker labels the Tailscale discovery path','Tailscale' in screen,screen)
            before=accepted();term.send(b'1\n');term.until('Project number');term.send(b'2\n');term.until('Install');term.send(b'y\n')
            rc,screen=term.finish()
            check('Tailscale-discovered peer imports using one SSH authentication',rc==0 and accepted()-before==1
                  and (homes['bob']/'projects/tailnet/README.md').read_text()=='Zeta Notes\n',(rc,screen[-1000:]))
            for prog in (ts,ifcfg,ipcmd):prog.unlink()

            ra.terminate(); ra.wait(timeout=10)
            term = Term('project', 'import', extra_env={'MERCURY_DISCOVERY_ADDRS': addrs, 'MERCURY_DISCOVERY_SECONDS': '1'})
            screen = term.until('user@host')
            check('with nothing found the picker explains and offers manual entry', 'no mercury' in screen.lower(), screen[-600:])
            term.send(b'\n'); rc, screen = term.finish()
            check('an empty manual entry cancels', rc != 0 and 'nothing was installed' in screen.lower(), screen[-400:])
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
        launcher = {'PATH': str(noag) + ':/usr/bin:/bin', 'MERCURY_DISCOVERY_ADDRS': '127.0.0.1:%d' % pa, 'MERCURY_DISCOVERY_SECONDS': '1', 'MERCURY_DISCOVERY_PORT': str(pb)}
        ra = responder('alice', pa); rdup = None
        try:
            assert wait_reply(pa)
            term = Term(extra_env=launcher)
            term.until('Number [')
            check('the open launcher menu answers discovery', wait_reply(pb))
            rdup = responder('bob', pc); time.sleep(1.5)
            check('a session responder for the same home stays silent while the menu holds discovery', silent(pc))
            m = term.mark(); term.send(b'1\r')
            screen = term.until('Choice [', since=m)
            check('menu Import offers another Mercury computer and the dossier route', 'another Mercury computer' in screen and 'dossier' in screen.lower(), screen[-600:])
            before = accepted()
            m = term.mark(); term.send(b'1\n'); term.until('Computer [', since=m)
            m = term.mark(); term.send(b'1\n'); term.until('Project number', since=m)
            m = term.mark(); term.send(b'2\n'); term.until('Install', since=m)
            m = term.mark(); term.send(b'y\n'); term.until('Press Enter', since=m)
            check('menu import installs over SSH with one authentication and no agent programs', (homes['bob'] / 'projects/zeta/README.md').read_text() == 'Zeta Notes\n' and accepted() - before == 1)
            m = term.mark(); term.send(b'\n'); screen = term.until('Choose it below', since=m)
            check('after the import the menu returns and lists the new project', 'Zeta Notes' in screen and 'imported' in screen.lower(), screen[-800:])
            m = term.mark(); term.send(b'1\r'); term.until('Choice [', since=m)
            m = term.mark(); term.send(b'1\n'); term.until('Computer [', since=m)
            m = term.mark(); term.send(b'm\n'); term.until('user@host', since=m)
            m = term.mark(); term.send(b'\n'); term.until('Press Enter', since=m)
            m = term.mark(); term.send(b'\n'); screen = term.until('nothing was installed.', since=m)
            screen = term.until('Number [', since=m)
            check('a cancelled import returns to the menu and says nothing was installed', 'nothing was installed' in screen.lower(), screen[-600:])
            m = term.mark(); term.send(b'1\r'); term.until('Choice [', since=m)
            m = term.mark(); term.send(b'\n'); term.until('Number [', since=m)
            check('Enter at the import choice returns to the menu', True)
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
            term.until('Number ['); m = term.mark(); term.send(b'1\r'); term.until('Choice [', since=m)
            m = term.mark(); term.send(b'2\n'); rc, screen = term.finish()
            check('the dossier route continues to the existing import launch, not the network picker', rc != 0 and 'Looking for open Mercury' not in screen[-3000:] and 'Computer [' not in screen[-3000:], (rc, screen[-800:]))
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
    finally:
        try: os.kill(int((t / 'sshd.pid').read_text()), signal.SIGTERM)
        except Exception: pass
print(str(passed) + ' passed, 0 failed')
