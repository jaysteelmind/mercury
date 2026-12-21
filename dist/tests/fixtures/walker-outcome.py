"""Daemon continuation is not a reconcile receipt; all fault hooks are private copies."""
from pathlib import Path
import fcntl, json, os, shutil, signal, subprocess, sys, tempfile

ROOT = Path(sys.argv[1]).resolve()
passed = failed = 0
fixture = ROOT / 'tests/fixtures/project-producers.py'
prefix, marker, _ = fixture.read_text().partition('\nvariants=')
assert marker
ns = {'__name__': 'fixture_definitions'}
exec(compile(prefix, str(fixture), 'exec'), ns)
Fixture = ns['Fixture']


def check(label, good, detail=''):
    global passed, failed
    if good:
        passed += 1
    else:
        failed += 1
    print(('PASS ' if good else 'FAIL ') + label +
          ((' -- ' + str(detail)[-1000:]) if not good else ''), flush=True)


HOOK = r'''
    # Fixture only: both real checks and lock acquisition have completed.
    if ($ENV{WALKER_TEST_TRACE}) {
        my $event=defined($fd)?'enter':'outer';
        open(my $probe,'+<',"$collab/state/team.lock") or die $!;
        my $exclusive_available=flock($probe,LOCK_EX|LOCK_NB)?1:0; close $probe;
        open(my $trace,'>>',$ENV{WALKER_TEST_TRACE}) or die $!;
        print $trace JSON::PP->new->canonical->encode({event=>$event,exclusive_available=>$exclusive_available})."\n";
        close $trace;
        if (($ENV{WALKER_TEST_REFUSE}//'') eq $event) {
            print STDERR "mercury: fixture $event admission refused\n"; exit 2;
        }
    }
'''

# These observers retain the actual logging and label functions. Their output
# lives outside the collaboration; neither substitutes admission or plan logic.
OBSERVERS = r'''
eval "$(declare -f dispatch_log | sed '1s/dispatch_log/original_dispatch_log/')"
dispatch_log() {
  local lock_free=0 plan_free=0
  perl -MFcntl=:flock -e 'open my $f,"+<",$ARGV[0] or exit 2; flock($f,LOCK_EX|LOCK_NB) or exit 3' "$COLLAB/state/team.lock" && lock_free=1
  [ -e "$COLLAB/state/plans/p.lock" ] || plan_free=1
  printf '%s\t%s\t%s\n' "$lock_free" "$plan_free" "$*" >> "$HOME/log-observations"
  original_dispatch_log "$@"
}
m_emit() { printf '%s\t%s\n' "$4" "$*" >> "$HOME/emit-observations"; }
'''


def copy_app(root, mutation=''):
    app = root / 'app'
    for directory in ('bin', 'packaging', 'templates'):
        shutil.copytree(ROOT / directory, app / directory)
    helper = app / 'packaging/bound-exec.pl'
    code = helper.read_text()
    anchor = "    MercuryChange::assert_mutation($store,'ordinary writer');"
    assert code.count(anchor) == 1
    helper.write_text(code.replace(anchor, anchor + HOOK))
    live = app / 'bin/mercury-live'
    code = live.read_text()
    if mutation == 'suppress':
        anchor = '    phase_walker_refusal_log "$id" "$result" "$reason"'
        assert code.count(anchor) == 1
        code = code.replace(anchor, '    : # fixture mutant: lost refusal diagnostic')
    elif mutation == 'success-label':
        anchor = 'capture-failed*|walker-refused*|stale-recipient*) printf blocked ;;'
        assert code.count(anchor) == 1
        code = code.replace(anchor, 'capture-failed*|stale-recipient*) printf blocked ;;')
    live.write_text(code)
    return app


def setup(td, app, mode):
    f = Fixture(td, app)
    (f.s / 'plans/p.state.tsv').unlink()
    (f.s / 'active-plan').write_text('p\n')
    (f.c / 'log').mkdir()
    for actor in ('codex', 'claude-code'):
        (f.c / ('log/handoff.' + actor + '.md')).touch()
    f.env.update(PERL_JSON_PP_USE_B=mode, MERCURY_DISABLE_LOCAL_PROFILE='1',
                 MERCURY_TELEMETRY_DISABLE='1', WALKER_TEST_TRACE=str(f.root / 'trace'),
                 MERCURY_HANDOFF_STABLE_SECONDS='0', MERCURY_HANDOFF_STABLE_TRIES='1',
                 MERCURY_PHASE_WALKER_SECONDS='987')
    return f


def read(f, name):
    path = f.root / name
    return path.read_text() if path.exists() else ''


def domain(f):
    # The one allowed advisory diagnostic is enumerated, not a whole excluded tree.
    return {k: v for k, v in f.snapshot().items() if k != 'state/live/dispatch.log'}


def run(f, body, extra=None):
    funcs = f.root / 'functions.sh'
    funcs.write_text((f.app / 'bin/mercury-live').read_text().split('case "${1:-run}"')[0])
    cmd = ['bash', '-c', '. "$1"; LIVE_SELF_DIR="$2/bin"; ' + OBSERVERS + body,
           'fixture', str(funcs), str(f.app)]
    p = subprocess.Popen(cmd, cwd=f.app, env=f.env | (extra or {}),
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, start_new_session=True)
    timed_out = False
    try:
        out, err = p.communicate(timeout=12)
    except subprocess.TimeoutExpired:
        timed_out = True
        os.killpg(p.pid, signal.SIGKILL)
        out, err = p.communicate()
    return dict(rc=p.returncode, stdout=out, stderr=err, timed_out=timed_out)


def evidence(f, result):
    traces = [json.loads(x) for x in read(f, 'trace').splitlines()]
    log = f.s / 'live/dispatch.log'
    return dict(**result, trace=traces, log=log.read_text() if log.exists() else '',
                observations=read(f, 'log-observations').splitlines(),
                emits=read(f, 'emit-observations').splitlines())


with tempfile.TemporaryDirectory(prefix='mercury-walker-outcome-app-') as td:
    root = Path(td)
    app = copy_app(root / 'ordinary')
    for mode in ('0', '1'):
        for case in ('outer', 'enter', 'allowed', 'auto-off', 'no-plan', 'complete',
                     'plan-busy', 'diagnostic-unavailable'):
            label = f'walker/{mode}/{case}'
            with tempfile.TemporaryDirectory(prefix='mercury-walker-outcome-case-') as case_td:
                f = setup(case_td, app, mode)
                body = ''
                extra = {}
                denied = case in ('outer', 'enter', 'plan-busy', 'diagnostic-unavailable')
                if case in ('outer', 'enter'):
                    extra['WALKER_TEST_REFUSE'] = case
                elif case == 'auto-off':
                    extra['MERCURY_AUTO_HANDOFF'] = '0'
                elif case == 'no-plan':
                    (f.s / 'active-plan').unlink()
                elif case == 'complete':
                    (f.s / 'plans/p.state.tsv').write_text('_plan\tcomplete\t1\tp\t1\n')
                elif case == 'plan-busy':
                    (f.s / 'plans/p.lock').mkdir()
                elif case == 'diagnostic-unavailable':
                    body = '''eval "$(declare -f live_temp_file | sed '1s/live_temp_file/original_temp_file/')"
live_temp_file() { [ "$1" != walker-error ] || return 1; original_temp_file "$@"; }
'''
                before = domain(f)
                ev = evidence(f, run(f, body + 'phase_walker_tick; printf "CONTINUED\\n"', extra))
                after = domain(f)
                check(label + '/continued', ev['rc'] == 0 and not ev['timed_out'] and
                      ev['stdout'].endswith('CONTINUED\n'), ev)
                expected = ['outer'] if case == 'outer' else ['outer', 'enter'] if case in ('enter', 'allowed', 'plan-busy') else []
                check(label + '/helper-route', [x['event'] for x in ev['trace']] == expected, ev)
                check(label + '/real-lock-held', all(not x['exclusive_available'] for x in ev['trace']), ev)
                check(label + '/no-native-input', not f.sent(), f.sent())
                if denied:
                    status = 75 if case == 'plan-busy' else 2
                    reason = {'outer': 'fixture outer admission refused', 'enter': 'fixture enter admission refused',
                              'plan-busy': 'plan state busy', 'diagnostic-unavailable': 'diagnostic-file-unavailable'}[case]
                    check(label + '/named-refusal', f'walker-refused plan=p status={status}' in ev['log'] and reason in ev['log'], ev)
                    check(label + '/blocked-label', len(ev['emits']) == 1 and ev['emits'][0].startswith('blocked\t'), ev)
                    differences = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
                    if case == 'plan-busy':
                        # Admission succeeded: roster refresh precedes the plan
                        # lock. Busy is not an untouched outer-operation receipt.
                        check(label + '/prior-cache-effect-only', differences == ['state/live/roster.snapshot'], differences)
                        check(label + '/no-plan-publication', not (f.s / 'plans/p.state.tsv').exists() and not (f.s / 'plans/p.events.log').exists())
                    else:
                        check(label + '/domain-unchanged', after == before, differences)
                    # A pre-existing busy plan lock belongs to somebody else and is preserved.
                    prefix = '1\t0\t' if case == 'plan-busy' else '1\t1\t'
                    check(label + '/log-after-release', len(ev['observations']) == 1 and ev['observations'][0].startswith(prefix), ev)
                elif case == 'allowed':
                    state = (f.s / 'plans/p.state.tsv').read_text()
                    check(label + '/actual-reconcile', 'impl-dispatched' in state and 'plan_id: p\n' in (f.c / 'HANDOFF.md').read_text(), state)
                    check(label + '/no-refusal', 'walker-refused' not in ev['log'] and not ev['emits'], ev)
                else:
                    check(label + '/idle-unchanged', after == before and not ev['log'] and not ev['emits'], ev)
                with (f.s / 'team.lock').open('r+') as lock:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        released = True
                    except BlockingIOError:
                        released = False
                check(label + '/team-released', released)
                print('OBS ' + json.dumps(dict(scenario=label, **ev)), flush=True)

        # Actual watch loop, accelerated only at its sleep boundary. It must
        # survive refusal, coalesce it, reconcile, then report a fresh refusal.
        with tempfile.TemporaryDirectory(prefix='mercury-walker-outcome-loop-') as case_td:
            f = setup(case_td, app, mode)
            body = r'''
cycles=0
sleep() {
  if [ "$1" != "$PHASE_WALKER_SECONDS" ]; then command sleep "$@"; return; fi
  cycles=$((cycles + 1))
  if [ "$cycles" -eq 5 ]; then printf 'LOOP_COMPLETED=4\n'; exit 0; fi
  if [ "$cycles" -eq 4 ]; then cp "$COLLAB/state/plans/p.state.tsv" "$HOME/prior-state"; fi
  case "$cycles" in 3) export WALKER_TEST_REFUSE='' ;; *) export WALKER_TEST_REFUSE=enter ;; esac
}
watch_phase_walker
'''
            ev = evidence(f, run(f, body))
            label = f'walker/{mode}/loop'
            check(label + '/four-ticks-collected', ev['rc'] == 0 and not ev['timed_out'] and ev['stdout'] == 'LOOP_COMPLETED=4\n', ev)
            check(label + '/all-helper-entries', [x['event'] for x in ev['trace']] == ['outer', 'enter'] * 4, ev)
            check(label + '/refusal-coalesced-and-reset', ev['log'].count('walker-refused') == 2 and len(ev['emits']) == 2, ev)
            check(label + '/both-blocked', all(x.startswith('blocked\t') for x in ev['emits']), ev)
            check(label + '/logs-after-release', len(ev['observations']) == 2 and all(x.startswith('1\t1\t') for x in ev['observations']), ev)
            state = (f.s / 'plans/p.state.tsv').read_text() if (f.s / 'plans/p.state.tsv').exists() else ''
            check(label + '/earlier-effects-preserved', 'impl-dispatched' in state and state == read(f, 'prior-state'), state)
            check(label + '/no-native-input', not f.sent(), f.sent())
            check(label + '/no-temp-or-plan-lock', not (f.s / 'plans/p.lock').exists() and sorted(p.name for p in (f.s / 'live').iterdir()) == ['dispatch.log', 'roster.snapshot', 'shutdown.lock'])
            print('OBS ' + json.dumps(dict(scenario=label, **ev)), flush=True)

        for mutation in ('suppress', 'success-label'):
            mutant = copy_app(root / (mode + '-' + mutation), mutation)
            with tempfile.TemporaryDirectory(prefix='mercury-walker-outcome-mutant-') as case_td:
                f = setup(case_td, mutant, mode)
                before = domain(f)
                ev = evidence(f, run(f, 'phase_walker_tick', dict(WALKER_TEST_REFUSE='enter')))
                contract = 'walker-refused plan=p status=2' in ev['log'] and len(ev['emits']) == 1 and ev['emits'][0].startswith('blocked\t')
                label = f'walker/{mode}/mutant-{mutation}'
                check(label + '/rejected', not contract, ev)
                check(label + '/otherwise-valid', ev['rc'] == 0 and not ev['timed_out'] and domain(f) == before and [x['event'] for x in ev['trace']] == ['outer', 'enter'], ev)
                print('OBS ' + json.dumps(dict(scenario=label, **ev)), flush=True)

print(f'Result: {passed} passed, {failed} failed', flush=True)
raise SystemExit(bool(failed))
