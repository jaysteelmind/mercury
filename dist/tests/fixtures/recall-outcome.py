"""Optional recall failures must not masquerade as prepared task context."""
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
          ((' -- ' + str(detail)[-1200:]) if not good else ''), flush=True)


def field(text, name):
    for line in text.splitlines():
        if line.startswith(name + ': '):
            return line[len(name) + 2:]
    return None


def read(path):
    return path.read_text() if path.is_file() else ''


def setup(td, app, mode):
    f = Fixture(td, app)
    (f.c / 'memory/facts').mkdir(parents=True)
    f.env.update(PERL_JSON_PP_USE_B=mode, MERCURY_DISABLE_LOCAL_PROFILE='1',
                 MERCURY_TELEMETRY_DISABLE='1', MERCURY_MEMORY_RECALL_ON_TASK='1',
                 MERCURY_MEMORY_BIN=str(app / 'bin/mercury-memory'),
                 MERCURY_IDENTITY_LINE='MERCURY fixture identity: exact project',
                 RECALL_TEST_TRACE=str(f.root / 'trace'))
    helper = f.root / 'memory-helper'
    helper.write_text('''#!/bin/sh
printf '%s|%s|%s\\n' "$MERCURY_HOME" "$MERCURY_COLLAB" "$*" >> "$HOME/helper-calls"
printf 'PRIVATE-HELPER-DIAGNOSTIC\\n' >&2
case "$RECALL_TEST_CASE" in
  fail-before) exit 7 ;;
  empty) exit 0 ;;
  missing-path) printf '%s/state/recall/absent.md\\n' "$MERCURY_COLLAB"; exit 0 ;;
esac
mkdir -p "$MERCURY_COLLAB/state/recall"
printf '# Fixture retained packet\\n' > "$MERCURY_COLLAB/state/recall/retained.md"
printf 'helper preamble\\n%s/state/recall/retained.md\\n' "$MERCURY_COLLAB"
[ "$RECALL_TEST_CASE" != fail-after ] || exit 9
exit 0
''')
    helper.chmod(0o700)
    return f, helper


def run(f, body, extra=None, pass_fds=()):
    funcs = f.root / 'functions.sh'
    funcs.write_text((f.app / 'bin/mercury-live').read_text().split('case "${1:-run}"')[0])
    cmd = ['bash', '-c', '. "$1"; LIVE_SELF_DIR="$2/bin"; ' + body,
           'fixture', str(funcs), str(f.app)]
    p = subprocess.Popen(cmd, cwd=f.app, env=f.env | (extra or {}),
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         pass_fds=pass_fds, start_new_session=True)
    timeout = False
    try:
        out, err = p.communicate(timeout=12)
    except subprocess.TimeoutExpired:
        timeout = True
        os.killpg(p.pid, signal.SIGKILL)
        out, err = p.communicate()
    return dict(rc=p.returncode, stdout=out, stderr=err, timed_out=timeout)


with tempfile.TemporaryDirectory(prefix='mercury-recall-outcome-app-') as td:
    app = Path(td) / 'app'
    for directory in ('bin', 'packaging', 'templates'):
        shutil.copytree(ROOT / directory, app / directory)
    gate = app / 'packaging/bound-exec.pl'
    code = gate.read_text()
    anchor = "    MercuryChange::assert_mutation($store,'ordinary writer');"
    assert code.count(anchor) == 1
    gate.write_text(code.replace(anchor, anchor + r'''
    if ($ENV{RECALL_TEST_TRACE}) {
        open(my $trace,'>>',$ENV{RECALL_TEST_TRACE}) or die $!;
        print $trace defined($fd)?"enter\n":"outer\n"; close $trace;
        if (defined($fd) && $ENV{RECALL_TEST_REFUSE}) {
            print STDERR "mercury: fixture inherited recall refused\n"; exit 2;
        }
    }
'''))
    for mode in ('0', '1'):
        for pipefail in ('on', 'off'):
            for case in ('real', 'refused', 'success', 'fail-before', 'fail-after',
                         'empty', 'missing-path', 'disabled', 'pending', 'missing-bin', 'tail-failure'):
                label = f'recall/{mode}/{pipefail}/{case}'
                with tempfile.TemporaryDirectory(prefix='mercury-recall-outcome-case-') as case_td:
                    f, helper = setup(case_td, app, mode)
                    extra = dict(RECALL_TEST_CASE=case)
                    summary = 'fixture summary'
                    expected_status, expected_exit = 'ready', '0'
                    if case not in ('real', 'refused'):
                        extra['MERCURY_MEMORY_BIN'] = str(helper)
                    if case == 'refused':
                        extra['RECALL_TEST_REFUSE'] = '1'
                        expected_status, expected_exit = 'failed', '2'
                    elif case in ('fail-before', 'fail-after', 'tail-failure'):
                        expected_status = 'failed'
                        expected_exit = {'fail-before': '7', 'fail-after': '9', 'tail-failure': '23'}[case]
                    elif case in ('empty', 'missing-path'):
                        expected_status = 'unavailable'
                    elif case == 'disabled':
                        extra['MERCURY_MEMORY_RECALL_ON_TASK'] = '0'
                        expected_status, expected_exit = 'disabled', ''
                    elif case == 'pending':
                        summary = 'summary pending'
                        expected_status, expected_exit = 'summary-pending', ''
                    elif case == 'missing-bin':
                        extra['MERCURY_MEMORY_BIN'] = str(f.root / 'missing-bin')
                        expected_status, expected_exit = 'unavailable', ''
                    body = ('set -o pipefail; ' if pipefail == 'on' else 'set +o pipefail; ')
                    if case == 'tail-failure':
                        body += 'tail() { cat >/dev/null; return 23; }; '
                    body += 'write_task_brief codex claude-code "$RECALL_TEST_SUMMARY" presence 0 fixture:1; printf "CONTINUED\\n"'
                    extra['RECALL_TEST_SUMMARY'] = summary
                    if case == 'refused':
                        with (f.s / 'team.lock').open('r+') as lock:
                            fcntl.flock(lock, fcntl.LOCK_SH)
                            r = run(f, body, extra | dict(MERCURY_TEAM_LOCK_FD=str(lock.fileno())), (lock.fileno(),))
                            with (f.s / 'team.lock').open('r+') as probe:
                                try:
                                    fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
                                    retained = False
                                except BlockingIOError:
                                    retained = True
                            check(label + '/parent-lock-retained', retained)
                        check(label + '/no-fallback', read(f.root / 'trace') == 'enter\n', read(f.root / 'trace'))
                        check(label + '/no-recall-publication', not (f.s / 'recall').exists())
                    else:
                        r = run(f, body, extra)
                    brief = read(f.s / 'current-task.md')
                    packet = field(brief, 'recall_packet')
                    archive = field(brief, 'archive')
                    check(label + '/continued', r['rc'] == 0 and not r['timed_out'] and r['stdout'].endswith('CONTINUED\n'), r)
                    check(label + '/status', field(brief, 'recall_status') == expected_status, brief[:1200])
                    check(label + '/exit-status', field(brief, 'recall_exit_status') == expected_exit, brief[:1200])
                    check(label + '/current-and-archive', bool(archive) and read(Path(archive)) == brief and bool(brief))
                    check(label + '/context-retained', field(brief, 'summary') == summary and field(brief, 'identity') == f.env['MERCURY_IDENTITY_LINE'] and 'ownership: context only;' in brief)
                    check(label + '/no-stderr-in-context', 'PRIVATE-HELPER-DIAGNOSTIC' not in brief + r['stdout'] + r['stderr'])
                    check(label + '/no-native-input', not f.sent(), f.sent())
                    if expected_status == 'ready':
                        check(label + '/packet-required', bool(packet) and Path(packet).is_file() and '\n- ' + packet + '\n' in brief)
                    else:
                        check(label + '/no-packet-reference', packet == '' and '/state/recall/' not in brief, brief)
                    if expected_status in ('failed', 'unavailable'):
                        check(label + '/degradation-visible', 'saved without a recall packet' in brief, brief)
                    if case in ('fail-after', 'tail-failure'):
                        check(label + '/prior-packet-preserved', read(f.s / 'recall/retained.md') == '# Fixture retained packet\n')
                    if case in ('disabled', 'pending', 'missing-bin'):
                        check(label + '/helper-not-run', not read(f.root / 'helper-calls'))
                    elif case not in ('real', 'refused'):
                        check(label + '/one-call-bound-scope', read(f.root / 'helper-calls') == f'{f.home}|{f.c}|recall --packet --limit 8 {summary}\n', read(f.root / 'helper-calls'))
                    print('OBS ' + json.dumps(dict(scenario=label, **r, recall_status=field(brief, 'recall_status'), recall_exit_status=field(brief, 'recall_exit_status'), packet=bool(packet), helper_calls=len(read(f.root / 'helper-calls').splitlines()))), flush=True)

            # Two briefs in the same shell must not reuse a prior packet or status.
            with tempfile.TemporaryDirectory(prefix='mercury-recall-outcome-sequence-') as case_td:
                f, helper = setup(case_td, app, mode)
                body = ('set -o pipefail; ' if pipefail == 'on' else 'set +o pipefail; ') + r'''
export RECALL_TEST_CASE=success
write_task_brief codex claude-code first presence 0 first:1
cp "$COLLAB/state/current-task.md" "$HOME/first-brief"
export RECALL_TEST_CASE=fail-before
write_task_brief codex claude-code second presence 0 second:2
printf 'CONTINUED\n'
'''
                r = run(f, body, dict(MERCURY_MEMORY_BIN=str(helper)))
                first = read(f.root / 'first-brief');second = read(f.s / 'current-task.md')
                label = f'recall/{mode}/{pipefail}/sequence'
                check(label + '/continued', r['rc'] == 0 and not r['timed_out'] and r['stdout'].endswith('CONTINUED\n'), r)
                check(label + '/first-ready', field(first, 'recall_status') == 'ready' and bool(field(first, 'recall_packet')))
                check(label + '/second-failed', field(second, 'recall_status') == 'failed' and field(second, 'recall_exit_status') == '7')
                check(label + '/no-stale-packet', field(second, 'recall_packet') == '' and '/state/recall/' not in second)
                check(label + '/earlier-effects-preserved', read(f.s / 'recall/retained.md') == '# Fixture retained packet\n' and bool(field(first, 'archive')) and read(Path(field(first, 'archive'))) == first)
                print('OBS ' + json.dumps(dict(scenario=label, **r, first_status=field(first, 'recall_status'), second_status=field(second, 'recall_status'))), flush=True)

print(f'Result: {passed} passed, {failed} failed', flush=True)
raise SystemExit(bool(failed))
