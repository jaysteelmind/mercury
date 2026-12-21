# 2026-12-09 — protocol_version: 1: agentchange S2b R1 — the coordinator through the REAL roster reader.
"""A disposable v2 home and project built with the real commands; `mercury-team roster` is the real reader.
Proves: a renamed alpha/zeta roster that the real reader accepts drives routing; when the authoritative
roster cannot be read (malformed state, never-known seat, missing helper, dangling link, directory) the
coordinator withdraws routing — no participant resolves, no pane is ready, the background owned-draft
cleanup sends no keys — warm (after a good snapshot) and cold; a later valid read restores operation; a
project with no team state at all keeps the implicit default pair. Panes are simulated; nothing else is.
argv: SOURCE_ROOT
"""
import copy, json, subprocess, sys, tempfile
from pathlib import Path

src = Path(sys.argv[1]).resolve()
import os
TEST_BASH = os.environ.get('MERCURY_TEST_OLDBASH') or '/bin/bash'   # the interpreter under test
live = (src / 'bin/mercury-live').read_text().split('case "${1:-run}"', 1)[0]
live = live.replace('set -euo pipefail', '# neutralized for hermetic sourcing', 1)
passed = failed = 0


def check(label, ok, detail=''):
    global passed, failed
    if ok:
        passed += 1; print('PASS ' + label, flush=True)
    else:
        failed += 1; print('FAIL ' + label + ' -- ' + str(detail)[-1500:], flush=True)


SETUP = r'''
set -uo pipefail
source "$MTEST_FUNCTIONS" >/dev/null 2>&1
LIVE_SELF_DIR="$MTEST_BIN"
CURRENT=idle
tmux() {
  case "$1" in
    display-message) printf '0\n';;
    capture-pane)
      case "$CURRENT" in
        idle) printf '❯ \n──────────\n';;
        draft) printf '❯ Mercury wake: read /fixture/inbox.md\n──────────\n';;
      esac;;
    send-keys) printf 'SEND %s\n' "$*"; case "$*" in *' C-u'*) CURRENT=idle;; esac;;
  esac
}
sleep() { :; }
'''

with tempfile.TemporaryDirectory(prefix='mercury-roster-real-') as td:
    work = Path(td)
    env = dict(HOME=str(work), PATH='/usr/bin:/bin', SHELL='/bin/bash', LANG='C.UTF-8', LC_ALL='C.UTF-8',
               MERCURY_DISABLE_LOCAL_PROFILE='1', MERCURY_TELEMETRY_DISABLE='1', MERCURY_FORENSICS='0',
               MERCURY_CLAUDE_BIN='/bin/true', MERCURY_CODEX_BIN='/bin/true')

    def command(*args):
        p = subprocess.run(['bash', str(src / 'bin/mercury'), *args], env=env, cwd=work,
                           capture_output=True, text=True, timeout=60)
        assert p.returncode == 0, (args, p.stdout, p.stderr)
        return p

    command('init', str(work / '.mercury'))
    repo = work / 'repo'; repo.mkdir()
    command('add-project', 'Roster real', str(repo))
    collab = next(p for p in (work / '.mercury/projects').iterdir() if p.name != 'mercury')
    env.update(MERCURY_HOME=str(work / '.mercury'), MERCURY_COLLAB=str(collab), MERCURY_PROJECT_ID=collab.name)
    command('team', 'begin-launch', '--launch', 'l-fixture', '--expect-roster-revision', '0')
    statefile = collab / 'state/team.json'
    default = json.loads(statefile.read_text())
    renamed = copy.deepcopy(default)
    renamed['protocol_version'] = 2
    for seat, participant in [('left', 'alpha'), ('right', 'zeta')]:
        entry = renamed['roster']['seats'][seat]
        entry['participant'] = participant
        renamed['roster']['known'].append(dict(participant=participant, kind=entry['kind']))
    functions = work / 'functions.sh'; functions.write_text(live)
    live_dir = work / 'live'; live_dir.mkdir()
    emptybin = work / 'emptybin'; emptybin.mkdir()
    env.update(MERCURY_LIVE_DIR=str(live_dir), MERCURY_LAUNCH_ID='l-fixture', MERCURY_LEFT_PANE='%7',
               MERCURY_RIGHT_PANE='%9', MERCURY_WORKFLOW='0', MTEST_FUNCTIONS=str(functions),
               MTEST_BIN=str(src / 'bin'), MTEST_EMPTYBIN=str(emptybin), MTEST_STATE=str(statefile))

    def run(script, state=renamed):
        if statefile.is_symlink() or statefile.is_file():
            statefile.unlink()
        elif statefile.is_dir():
            statefile.rmdir()
        if state is not None:
            statefile.write_text(json.dumps(state))
            command('team', 'roster')   # every starting fixture passes the production reader
        for f in live_dir.iterdir():
            if f.is_file():
                f.unlink()
        p = subprocess.run([TEST_BASH, '-c', SETUP + script], env=env, cwd=work, capture_output=True,
                           text=True, timeout=60)
        return p.stdout + p.stderr

    def lines(out):
        return out.splitlines()

    out = run(r'''
roster_refresh
roster_active_ids_into ids; printf 'ids=%s\n' "$ids"
other_agent alpha
pane_ready_for_auto_input %7 alpha; printf 'ready=%s\n' "$?"''')
    check('RR1-real-reader-renamed-roster-routes', 'ids=zeta alpha' in lines(out) and 'zeta' in lines(out) and 'ready=0' in lines(out), out)

    for name, corrupt in [
        ('malformed-json', "printf '{broken' > \"$MTEST_STATE\""),
        ('never-known-seat', "python3 -c 'import json,sys;p=sys.argv[1];s=json.load(open(p));s[\"roster\"][\"seats\"][\"right\"][\"participant\"]=\"absent\";json.dump(s,open(p,\"w\"))' \"$MTEST_STATE\""),
    ]:
        out = run(r'''
roster_refresh
remember_claude_wake %7 'Mercury wake: read /fixture/inbox.md'
CURRENT=draft
''' + corrupt + r'''
roster_refresh
roster_is_active alpha; printf 'active-alpha=%s\n' "$?"
pane_ready_for_auto_input %7 alpha; printf 'ready=%s\n' "$?"
cleanup_claude_wake
printf 'screen=%s\n' "$CURRENT"''')
        check('RR2-warm-rejection-withdraws-routing-' + name,
              'active-alpha=1' in lines(out) and 'ready=1' in lines(out) and 'screen=draft' in lines(out)
              and 'SEND' not in out, out)

    out = run(r'''
printf '{broken' > "$MTEST_STATE"
roster_refresh
roster_is_active alpha; printf 'active-alpha=%s\n' "$?"
roster_is_active claude-code; printf 'active-default=%s\n' "$?"
pane_ready_for_auto_input %7 claude-code; printf 'ready=%s\n' "$?"''')
    check('RR3-cold-rejection-fails-closed', 'active-alpha=1' in lines(out) and 'active-default=1' in lines(out) and 'ready=1' in lines(out), out)

    for name, invalidate in [
        ('missing-helper', 'LIVE_SELF_DIR="$MTEST_EMPTYBIN"'),
        ('dangling-link', 'rm "$MTEST_STATE"; ln -s nowhere "$MTEST_STATE"'),
        ('directory', 'rm "$MTEST_STATE"; mkdir "$MTEST_STATE"'),
    ]:
        out = run(invalidate + r'''
roster_refresh
roster_is_active claude-code; printf 'active-default=%s\n' "$?"
roster_is_active alpha; printf 'active-alpha=%s\n' "$?"
pane_ready_for_auto_input %7 claude-code; printf 'ready=%s\n' "$?"''')
        check('RR4-unreadable-state-is-not-implicit-' + name,
              'active-default=1' in lines(out) and 'active-alpha=1' in lines(out) and 'ready=1' in lines(out), out)

    out = run(r'''
roster_refresh
cp "$MTEST_STATE" "$MTEST_STATE.good"; printf '{broken' > "$MTEST_STATE"
roster_refresh; roster_is_active alpha; printf 'during=%s\n' "$?"
mv "$MTEST_STATE.good" "$MTEST_STATE"
roster_refresh; roster_is_active alpha; printf 'after=%s\n' "$?"
pane_ready_for_auto_input %7 alpha; printf 'ready=%s\n' "$?"''')
    check('RR5-valid-read-restores-operation', 'during=1' in lines(out) and 'after=0' in lines(out) and 'ready=0' in lines(out), out)

    out = run(r'''
roster_refresh
roster_active_ids_into ids; printf 'ids=%s\n' "$ids"
pane_ready_for_auto_input %7 claude-code; printf 'ready=%s\n' "$?"''', state=None)
    check('RR6-no-team-state-keeps-implicit-default', 'ids=codex claude-code' in lines(out) and 'ready=0' in lines(out), out)

    # R1b: invalidation that cannot be published atomically must still revoke the old snapshot.
    out = run(r"""
roster_refresh
remember_claude_wake %7 'Mercury wake: read /fixture/inbox.md'
CURRENT=draft
printf '{broken' > "$MTEST_STATE"
mktemp() { return 1; }
roster_refresh; printf 'refresh=%s\n' "$?"
unset -f mktemp
roster_is_active alpha; printf 'active-alpha=%s\n' "$?"
cleanup_claude_wake
printf 'screen=%s\n' "$CURRENT"
""")
    check('RR7-invalidation-without-tempfile-still-revokes',
          'active-alpha=1' in lines(out) and 'screen=draft' in lines(out) and 'SEND' not in out, out)
    import os
    if os.geteuid() == 0:
        print('SKIP RR8 (directory permissions do not bind root)', flush=True)
    else:
        out = run(r"""
roster_refresh
remember_claude_wake %7 'Mercury wake: read /fixture/inbox.md'
CURRENT=draft
cp "$MTEST_STATE" "$MTEST_STATE.good"
printf '{broken' > "$MTEST_STATE"
chmod 0500 "$LIVE_DIR"
roster_refresh; printf 'refresh=%s\n' "$?"
roster_is_active alpha; printf 'during=%s\n' "$?"
chmod 0700 "$LIVE_DIR"
cleanup_claude_wake
roster_is_active alpha; printf 'after-restore=%s\n' "$?"
printf 'screen=%s\n' "$CURRENT"
mv "$MTEST_STATE.good" "$MTEST_STATE"; roster_refresh; roster_is_active alpha; printf 'recovered=%s\n' "$?"
""")
        check('RR8-unwritable-live-dir-revokes-and-needs-fresh-read',
              'during=1' in lines(out) and 'after-restore=1' in lines(out) and 'screen=draft' in lines(out)
              and 'SEND' not in out and 'recovered=0' in lines(out), out)

    if os.geteuid() != 0:
        out = run(r"""
roster_refresh
remember_claude_wake %7 'Mercury wake: read /fixture/inbox.md'
CURRENT=draft
cp "$MTEST_STATE" "$MTEST_STATE.good"
printf '{broken' > "$MTEST_STATE"
chmod 0400 "$LIVE_DIR/roster.snapshot"; chmod 0500 "$LIVE_DIR"
roster_refresh
roster_is_active alpha; printf 'during=%s\n' "$?"
chmod 0700 "$LIVE_DIR"
cleanup_claude_wake
printf 'screen=%s\n' "$CURRENT"
mv "$MTEST_STATE.good" "$MTEST_STATE"; roster_refresh; roster_is_active alpha; printf 'recovered=%s\n' "$?"
""")
        check('RR9-readonly-snapshot-made-unreadable-then-recovered',
              'during=1' in lines(out) and 'screen=draft' in lines(out) and 'SEND' not in out and 'recovered=0' in lines(out), out)

    # R1b final branch: every revocation method fails -> the coordinator and all its input workers stop.
    # The script plays the coordinator ($$); a sibling worker loop and the team watcher are its children.
    if os.geteuid() != 0:
        import signal, time
        pidfile = work / 'worker.pid'
        script = SETUP + r"""
roster_refresh
remember_claude_wake %7 'Mercury wake: read /fixture/inbox.md'
CURRENT=draft
( while :; do sleep 0.2; done ) </dev/null >/dev/null 2>&1 & printf '%s\n' "$!" > "$MTEST_PIDFILE"
printf '{broken' > "$MTEST_STATE"
command chmod 0400 "$LIVE_DIR/roster.snapshot"; command chmod 0500 "$LIVE_DIR"
mktemp() { return 1; }; chmod() { return 1; }; rm() { return 1; }
( roster_refresh; [ "$?" -ne 2 ] || roster_input_failure ) &
watcher=$!
wait "$watcher"
sleep 2
cleanup_claude_wake
printf 'SURVIVED screen=%s\n' "$CURRENT"
"""
        for f in live_dir.iterdir():
            if f.is_file():
                f.unlink()
        statefile.write_text(json.dumps(renamed))
        p = subprocess.run([TEST_BASH, '-c', script], env={**env, 'MTEST_PIDFILE': str(pidfile)}, cwd=work,
                           capture_output=True, text=True, timeout=60)
        os.chmod(live_dir, 0o700)
        for f in live_dir.iterdir():
            os.chmod(f, 0o600)
        worker_alive = False
        try:
            wp = int(pidfile.read_text().strip())
            time.sleep(0.3)
            os.kill(wp, 0); worker_alive = True
            os.kill(wp, signal.SIGKILL)
        except (OSError, ValueError):
            pass
        out = p.stdout + p.stderr
        check('RR10-revocation-impossible-stops-coordinator-and-workers',
              p.returncode != 0 and 'SURVIVED' not in out and 'SEND' not in out and not worker_alive
              and 'stopping the coordinator' in out, (p.returncode, worker_alive, out))

    # R1b at coordinator start: a stale snapshot that cannot be removed or revoked blocks the workers.
    if os.geteuid() != 0:
        out = run(r"""
roster_refresh
printf '{broken' > "$MTEST_STATE"
command chmod 0400 "$LIVE_DIR/roster.snapshot"; command chmod 0500 "$LIVE_DIR"
mktemp() { return 1; }; chmod() { return 1; }; rm() { return 1; }
roster_start_fresh; printf 'start=%s\n' "$?"
unset -f mktemp chmod rm
command chmod 0700 "$LIVE_DIR"; command chmod 0600 "$LIVE_DIR/roster.snapshot"
cp "$MTEST_STATE" /dev/null
""")
        check('RR11-start-refuses-when-stale-snapshot-cannot-be-revoked', 'start=1' in lines(out), out)
        out = run(r"""
roster_refresh
roster_start_fresh; printf 'start=%s\n' "$?"
roster_is_active alpha; printf 'active=%s\n' "$?"
""")
        check('RR11-start-reads-fresh-roster', 'start=0' in lines(out) and 'active=0' in lines(out), out)

    # R1b lifecycle with the PRODUCTION supervisor and team watcher: when revocation is impossible the
    # coordinator exits, its workers stop, nothing is restarted and a delayed-input worker never acts.
    # Storage failures are injected (mktemp/chmod/rm fail; read-only snapshot) while LIVE_DIR stays
    # writable, so a surviving worker COULD take the input lock and send keys.
    if os.geteuid() != 0:
        import time
        marks = work / 'marks'
        script = SETUP + r"""
unset -f sleep
roster_refresh
remember_claude_wake %7 'Mercury wake: read /fixture/inbox.md'
CURRENT=draft
SUPERVISOR_INTERVAL=0.3; POLL_SECONDS=0.2; HANDOFF_STALL_SECONDS=999
# Storage failures for the revocation chain, defined before the workers start so they inherit them.
mktemp() { [ -e "$MTEST_MARKS.armed" ] && return 1; command mktemp "$@"; }
chmod() { [ -e "$MTEST_MARKS.armed" ] && return 1; command chmod "$@"; }
rm() { [ -e "$MTEST_MARKS.armed" ] && return 1; command rm "$@"; }
poll_team_state() { :; }; workflow_tick() { :; }
delayed_input_worker() { sleep 2; printf 'worker-acted\n' >> "$MTEST_MARKS"; cleanup_claude_wake >> "$MTEST_MARKS" 2>&1; printf 'screen=%s\n' "$CURRENT" >> "$MTEST_MARKS"; }
sup_register team "watch_team_state" ""
sup_register worker "delayed_input_worker" ""
for i in "${!SUP_LABELS[@]}"; do sup_spawn "$i"; done
printf 'spawned\n' >> "$MTEST_MARKS"
sleep 0.4
printf '{broken' > "$MTEST_STATE"
command chmod 0400 "$LIVE_DIR/roster.snapshot"
: > "$MTEST_MARKS.armed"
shutdown_run() { for p in "${SUP_PIDS[@]}"; do [ -z "$p" ] || kill "$p" 2>/dev/null || true; done; printf 'coordinator-stopped\n' >> "$MTEST_MARKS"; exit 0; }
trap shutdown_run TERM
run_supervisor
"""
        for f in live_dir.iterdir():
            if f.is_file():
                f.unlink()
        statefile.write_text(json.dumps(renamed))
        marks.write_text('')
        proc = subprocess.Popen([TEST_BASH, '-c', script], env={**env, 'MTEST_MARKS': str(marks)}, cwd=work,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
        try:
            out, _ = proc.communicate(timeout=8); rc = proc.returncode
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, 9); out, _ = proc.communicate(); rc = 'timeout'
        time.sleep(2.5)   # the worker would have acted by now if it survived
        try:
            os.killpg(proc.pid, 9)
        except OSError:
            pass
        for f in live_dir.iterdir():
            os.chmod(f, 0o600)
        m = marks.read_text()
        check('RR12-production-supervisor-stops-on-impossible-revocation',
              rc == 0 and 'coordinator-stopped' in m and 'worker-acted' not in m and 'SEND' not in m
              and 'restarting' not in out, (rc, m, out[-800:]))

print('\nroster-live-real: %d passed, %d failed' % (passed, failed))
sys.exit(1 if failed else 0)
