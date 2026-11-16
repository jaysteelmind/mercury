"""symi CLI (symi cli) screen grammar for the coordinator.

Fixtures symi-tui-*.ansi are tmux capture-pane -e captures of the real CLI
(jai 0.1.0-rc.11 at 160, 90 and 60 columns; rc14-* from jai 0.1.0-rc.14 at 95 columns;
s2612-* from symi 2026.12.87 (jai 529f2e8) at 160, 90 and 60 columns, effort-* with the reasoning
effort item ("<model> · High · <cwd> ...") at 120 columns, 2026-11-15),
with the workspace path and account name replaced. rc.11-rc.13 draw two status
rows under the composer (model row, then "<title> · <state>   /work · /session");
rc.14 and symi 2026.12.x draw ONE row ("<model> · <cwd> · <context> · <state>[ · Esc cancel]").
Variants marked synthetic below edit one footer item of a real capture to a
state rendered by packages/client/cli/src/terminal/views.tsx (activity footer).
Only tmux I/O is stubbed; readiness, draft, interrupt and launch delivery run
the production shell functions from bin/mercury-live.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(sys.argv.pop(1)).resolve()
SHELL = os.environ.get('MERCURY_TEST_SHELL', '/bin/bash')


def fixture(name):
    return (ROOT / f'tests/fixtures/symi-tui-{name}.ansi').read_text()


SYMI = [f's2612-{s}-{w}' for s in ('idle', 'cancelled') for w in (160, 90, 60)] + ['s2612-effort-idle-120']
IDLE = ['idle-160', 'idle-90', 'idle-60', 'done-160', 'cancelled-90', 'rc14-idle-95'] + SYMI
SYMI_WORKING = [f's2612-working-{w}' for w in (160, 90, 60)] + ['s2612-effort-working-120']
WORKING = ['working-160', 'working-90', 'working-60'] + SYMI_WORKING
DRAFTS = ['draft-160', 'draft-wrapped-160', 'rc14-draft-95'] + [f's2612-draft-{w}' for w in (160, 90, 60)]


def rc14_working():
    # 2026-11-04 — protocol_version: 1: synthetic rc.14 working footer ("Esc cancel" follows the state inline).
    return replace_footer(fixture('rc14-idle-95'), 'Ready', 'Working…\x1b[0m · \x1b[36mEsc cancel')


def replace_footer(screen, old, new):
    assert old in screen, old
    head, tail = screen.rsplit(old, 1)
    return head + new + tail


class SymiTui(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='mercury-symi-tui-')
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.collab = self.home / '.mercury/projects/test'
        (self.collab / 'state/live').mkdir(parents=True)
        self.functions = self.home / 'functions'
        self.functions.write_text((ROOT / 'bin/mercury-live').read_text().split('case "${1:-run}"')[0])
        self.env = dict(HOME=str(self.home), PATH='/usr/bin:/bin', LANG='C.UTF-8',
                        MERCURY_HOME=str(self.home / '.mercury'), MERCURY_COLLAB=str(self.collab),
                        MERCURY_LIVE_DIR=str(self.collab / 'state/live'),
                        MERCURY_PROJECT_ID='test', MERCURY_SESSION='fixture',
                        MERCURY_WORKFLOW='0', MERCURY_AUDIT='0', MERCURY_FORENSICS='0',
                        MERCURY_TELEMETRY_DISABLE='1', MERCURY_DISABLE_LOCAL_PROFILE='1',
                        SYMI_SUBMIT_VERIFY_SECONDS='0', SYMI_SUBMIT_RETRY_SECONDS='0',
                        SYMI_SUBMIT_SETTLE_SECONDS='0')

    def run_shell(self, screen, body, screens_after=None):
        (self.home / 'screen').write_text(screen)
        # Optional screen sequence: each send-keys advances to the next screen.
        for i, s in enumerate(screens_after or []):
            (self.home / f'screen.{i}').write_text(s)
        setup = r'''
. "$1"
tmux() {
  case "$1" in
    display-message) printf '0\n' ;;
    capture-pane) cat "$HOME/screen" ;;
    send-keys)
      printf '%s\n' "$*" >> "$HOME/keys"
      n=$(cat "$HOME/advance" 2>/dev/null || echo 0)
      if [ -f "$HOME/screen.$n" ]; then cp "$HOME/screen.$n" "$HOME/screen"; echo $((n+1)) > "$HOME/advance"; fi ;;
    *) return 1 ;;
  esac
}
'''
        p = subprocess.run([SHELL, '-c', setup + body, 'fixture', str(self.functions)],
                           env=self.env, capture_output=True, text=True, timeout=30)
        keys = (self.home / 'keys').read_text() if (self.home / 'keys').exists() else ''
        return p, keys

    def ready(self, screen, expected=''):
        p, keys = self.run_shell(screen, f'''
if pane_ready_for_auto_input %1 symi submission {expected!r}; then rc=0; else rc=1; fi
printf '%s %s\\n' "$rc" "$PANE_READY_REASON"
''')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(keys, '', 'readiness must never type')
        return p.stdout.split()

    def interruptible(self, screen):
        p, keys = self.run_shell(screen, '''
if pane_shutdown_interruptible %1 symi; then echo yes; else echo no; fi
''')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(keys, '')
        return p.stdout.strip()

    def test_idle_screens_are_ready(self):
        for name in IDLE:
            with self.subTest(name):
                self.assertEqual(self.ready(fixture(name)), ['0', 'idle'])

    def test_working_screens_are_busy(self):
        for name in WORKING:
            with self.subTest(name):
                self.assertEqual(self.ready(fixture(name)), ['1', 'agent-working'])

    def test_operator_draft_blocks_delivery(self):
        for name in DRAFTS:
            with self.subTest(name):
                self.assertEqual(self.ready(fixture(name)), ['1', 'operator-draft'])

    def test_symi_screens_interrupt_only_while_working(self):
        for name in SYMI_WORKING:
            with self.subTest(name):
                self.assertEqual(self.interruptible(fixture(name)), 'yes')
        for name in SYMI:
            with self.subTest(name):
                self.assertEqual(self.interruptible(fixture(name)), 'no')

    def test_symi_draft_text_is_read_between_the_rules(self):
        for w in (90, 60):
            with self.subTest(w):
                p, keys = self.run_shell(fixture(f's2612-draft-{w}'), 'symi_pane_state %1')
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual(p.stdout.rstrip('\n'), 'idle\tWrite a 300 word essay about rivers.')
                self.assertEqual(keys, '')

    def test_question_takeover_needs_operator(self):
        self.assertEqual(self.ready(fixture('answer-needed-90')), ['1', 'agent-attention'])
        self.assertEqual(self.interruptible(fixture('answer-needed-90')), 'no')

    def test_synthetic_footer_states(self):
        idle = fixture('idle-90')
        cases = {
            # Footer alerts follow the state item in the left group.
            'approval': (replace_footer(idle, 'Ready', 'Ready\x1b[0m · \x1b[33mApproval needed'), 'agent-attention'),
            'questions': (replace_footer(idle, 'Ready', 'Ready\x1b[0m · \x1b[33m1 question(s) · Ctrl+Q answer'), 'agent-attention'),
            'disconnected': (replace_footer(idle, 'Ready', 'Disconnected'), 'agent-disconnected'),
            'cancelling': (replace_footer(fixture('working-90'), 'Working…', 'Esc · Cancelling…'), 'agent-working'),
            'queued': (replace_footer(idle, 'Ready', 'Ready\x1b[0m · \x1b[36m2 queued'), 'unrecognized-screen-text'),
            'read-only': (replace_footer(idle, 'Ready', 'Read-only'), 'unrecognized-screen-text'),
            'history': (replace_footer(idle, '/work · /session', 'Ctrl+L latest'), 'unrecognized-screen-text'),
        }
        for name, (screen, reason) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.ready(screen)[1], reason)

    def test_rc14_one_row_footer_states(self):
        # 2026-11-04 — protocol_version: 1: symi rc.14 merged the model row and the state row into one
        # footer row; alerts and hints follow the state inline (" · "), nothing is right-aligned any more.
        idle = fixture('rc14-idle-95')
        cases = {
            'working': (rc14_working(), 'agent-working'),
            'cancelling': (replace_footer(idle, 'Ready', 'Esc · Cancelling…\x1b[0m · \x1b[36mEsc cancel'), 'agent-working'),
            'cancelled': (replace_footer(idle, 'Ready', 'Esc · Cancelled'), 'idle'),
            'approval': (replace_footer(idle, 'Ready', 'Ready\x1b[0m · \x1b[33mApproval needed'), 'agent-attention'),
            'questions': (replace_footer(idle, 'Ready', 'Ready\x1b[0m · \x1b[33m1 question(s) · Ctrl+Q answer'), 'agent-attention'),
            'disconnected': (replace_footer(idle, 'Ready', 'Disconnected'), 'agent-disconnected'),
            'queued': (replace_footer(idle, 'Ready', 'Ready\x1b[0m · \x1b[36m2 queued'), 'unrecognized-screen-text'),
            'history': (replace_footer(idle, 'Ready', 'Ready\x1b[0m · \x1b[36mCtrl+L latest'), 'unrecognized-screen-text'),
            'subagents': (replace_footer(idle, 'Ready', 'Ready\x1b[0m · 2 agents · /work'), 'unrecognized-screen-text'),
            'parent': (replace_footer(idle, 'Ready', 'Ready\x1b[0m · \x1b[36mCtrl+B parent'), 'unrecognized-screen-text'),
        }
        for name, (screen, reason) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.ready(screen)[1], reason)
        # The model row of rc.11-rc.13 is still accepted when it is present (both composers coexist in the fleet).
        self.assertEqual(self.ready(fixture('idle-90')), ['0', 'idle'])

    def test_rc14_draft_text_is_read_between_the_rules(self):
        p, keys = self.run_shell(fixture('rc14-draft-95'), 'symi_pane_state %1')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.rstrip('\n'), 'idle\tmercury fixture draft: not submitted')
        self.assertEqual(keys, '')

    def test_title_text_cannot_fake_ready(self):
        # The title is free text from the first message; only the state slot counts.
        working = replace_footer(fixture('working-90'), 'Count slowly from 1 to', 'say · Ready')
        self.assertEqual(self.ready(working), ['1', 'agent-working'])

    def test_unknown_screens_fail_closed(self):
        sessions = '\n'.join(['  Session · Idle · hello',
                              '  New conversation in project · /home/operator/project',
                              '  Sessions',
                              '  ↑/↓ select · Enter open · w work · a workspace · s setup · p plugins', ''])
        for name, screen in {'sessions-picker': sessions, 'empty': '\n\n',
                             'no-rules': fixture('idle-90').replace('─', '-')}.items():
            with self.subTest(name):
                self.assertEqual(self.ready(screen)[0], '1')
                self.assertEqual(self.interruptible(screen), 'no')

    def test_escape_only_while_working(self):
        # An idle Esc opens the session picker, so idle panes are never interruptible.
        for name in IDLE + DRAFTS:
            with self.subTest(name):
                self.assertEqual(self.interruptible(fixture(name)), 'no')
        for name in WORKING:
            with self.subTest(name):
                self.assertEqual(self.interruptible(fixture(name)), 'yes')
        self.assertEqual(self.interruptible(rc14_working()), 'yes')

    def test_generated_draft_is_resubmitted(self):
        idle = fixture('idle-90')
        wake = 'Mercury wake: read /home/operator/inbox/1.md'
        drafted = replace_footer(idle, '\x1b[7m \x1b[0m', wake + '\x1b[7m \x1b[0m')
        p, keys = self.run_shell(drafted, '''
if pane_has_generated_prompt_draft %1 symi; then echo draft; fi
if ensure_symi_generated_prompt_submitted %1; then echo submitted; else echo stuck; fi
''', screens_after=[idle])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.split(), ['draft', 'submitted'])
        self.assertEqual(keys.split('\n')[0], 'send-keys -t %1 C-m')

    def test_operator_draft_is_not_generated(self):
        p, keys = self.run_shell(fixture('draft-160'), '''
if pane_has_generated_prompt_draft %1 symi; then echo draft; else echo none; fi
''')
        self.assertEqual(p.stdout.strip(), 'none')
        self.assertEqual(keys, '')

    def test_launch_prompt_delivered_once_when_ready(self):
        live = self.collab / 'state/live'
        prompt = live / 'launch-prompt.symi'
        text = 'MERCURY identity: project_id=test. You are symi in the Mercury collaboration. Read /x/STARTUP.md in full.'
        prompt.write_text(text)
        os.chmod(prompt, 0o600)
        # Not ready yet: nothing typed, prompt kept.
        p, keys = self.run_shell(fixture('working-90'), 'if deliver_symi_launch_prompt %1; then echo rc=0; else echo rc=1; fi')
        self.assertIn('rc=1', p.stdout, p.stderr)
        self.assertEqual(keys, '')
        self.assertTrue(prompt.exists())
        # Ready: typed literally, submitted, then consumed.
        p, keys = self.run_shell(fixture('idle-90'), 'if deliver_symi_launch_prompt %1; then echo rc=0; else echo rc=1; fi',
                                 screens_after=[fixture('idle-90'), fixture('working-90')])
        self.assertIn('rc=0', p.stdout, p.stderr)
        self.assertIn(f'send-keys -t %1 -l {text}', keys)
        self.assertIn('send-keys -t %1 C-m', keys)
        self.assertFalse(prompt.exists())
        self.assertTrue((live / 'launch-prompt.symi.delivered').exists())
        # Second call is a no-op.
        (self.home / 'keys').unlink()
        p, keys = self.run_shell(fixture('idle-90'), 'if deliver_symi_launch_prompt %1; then echo rc=0; else echo rc=1; fi')
        self.assertIn('rc=0', p.stdout)
        self.assertEqual(keys, '')

    def test_launch_prompt_delivered_to_rc14_composer(self):
        # 2026-11-04 — protocol_version: 1: the one-row footer must not wedge the launch prompt.
        live = self.collab / 'state/live'
        prompt = live / 'launch-prompt.symi'
        text = 'MERCURY identity: project_id=test. You are symi in the Mercury collaboration. Read /x/STARTUP.md in full.'
        prompt.write_text(text)
        p, keys = self.run_shell(rc14_working(), 'if deliver_symi_launch_prompt %1; then echo rc=0; else echo rc=1; fi')
        self.assertIn('rc=1', p.stdout, p.stderr)
        self.assertEqual(keys, '')
        self.assertTrue(prompt.exists())
        p, keys = self.run_shell(fixture('rc14-idle-95'), 'if deliver_symi_launch_prompt %1; then echo rc=0; else echo rc=1; fi',
                                 screens_after=[fixture('rc14-idle-95'), rc14_working()])
        self.assertIn('rc=0', p.stdout, p.stderr)
        self.assertIn(f'send-keys -t %1 -l {text}', keys)
        self.assertIn('send-keys -t %1 C-m', keys)
        self.assertFalse(prompt.exists())
        self.assertTrue((live / 'launch-prompt.symi.delivered').exists())

    def test_launch_prompt_refusal_is_logged_once_per_reason(self):
        # 2026-11-04 — protocol_version: 1: a refused launch prompt was an invisible wedge; the watcher now
        # records the gate reason in dispatch.log once per reason (then throttled), and forgets it on delivery.
        live = self.collab / 'state/live'
        prompt = live / 'launch-prompt.symi'
        prompt.write_text('You are symi in the Mercury collaboration. Read /x/STARTUP.md')
        blocked = live / 'launch-prompt.symi.blocked'
        log = live / 'dispatch.log'

        def blocked_lines():
            return [line for line in log.read_text().splitlines() if 'launch-prompt-blocked' in line] if log.exists() else []

        p, keys = self.run_shell(fixture('working-90'), 'deliver_symi_launch_prompt %1 || true; deliver_symi_launch_prompt %1 || true; echo done')
        self.assertIn('done', p.stdout, p.stderr)
        self.assertEqual(keys, '')
        self.assertEqual(len(blocked_lines()), 1, log.read_text() if log.exists() else 'no dispatch.log')
        self.assertIn('launch-prompt-blocked agent=symi reason=agent-working', blocked_lines()[0])
        self.assertTrue(blocked.exists())
        # The same reason stays quiet inside the throttle window; a new reason is logged at once.
        p, keys = self.run_shell(fixture('working-60'), 'deliver_symi_launch_prompt %1 || true; echo done')
        self.assertEqual(len(blocked_lines()), 1)
        p, keys = self.run_shell(fixture('answer-needed-90'), 'deliver_symi_launch_prompt %1 || true; echo done')
        self.assertEqual(len(blocked_lines()), 2)
        self.assertIn('reason=agent-attention', blocked_lines()[1])
        # Chrome drift is named, not hidden: a composer the grammar does not know logs unrecognized-screen-text.
        p, keys = self.run_shell(fixture('idle-90').replace('─', '-'), 'deliver_symi_launch_prompt %1 || true; echo done')
        self.assertEqual(len(blocked_lines()), 3)
        self.assertIn('reason=unrecognized-screen-text', blocked_lines()[2])
        # Delivery clears the throttle record and the prompt is consumed.
        p, keys = self.run_shell(fixture('idle-90'), 'if deliver_symi_launch_prompt %1; then echo rc=0; else echo rc=1; fi',
                                 screens_after=[fixture('idle-90'), fixture('working-90')])
        self.assertIn('rc=0', p.stdout, p.stderr)
        self.assertFalse(blocked.exists())
        self.assertFalse(prompt.exists())
        self.assertEqual(len(blocked_lines()), 3)

    def test_no_delivery_before_launch_prompt(self):
        live = self.collab / 'state/live'
        (live / 'launch-prompt.symi').write_text('You are symi in the Mercury collaboration. Read /x/STARTUP.md')
        p, keys = self.run_shell(fixture('idle-90'), '''
if send_prompt_to_agent symi fixture-label "Mercury wake: read /x" fixture-key "" handoff; then echo rc=0; else echo rc=$?; fi
''')
        self.assertIn('rc=2', p.stdout, p.stderr)
        self.assertEqual(keys, '')
        self.assertFalse((live / 'input-symi.lock').exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
