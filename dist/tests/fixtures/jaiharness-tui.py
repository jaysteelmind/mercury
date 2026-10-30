"""jaiharness CLI (jaiharness tui, 0.1.0-rc.11) screen grammar for the coordinator.

Fixtures jaiharness-tui-*.ansi are tmux capture-pane -e captures of the real CLI
at 160, 90 and 60 columns, with the workspace path and account name replaced.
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
    return (ROOT / f'tests/fixtures/jaiharness-tui-{name}.ansi').read_text()


IDLE = ['idle-160', 'idle-90', 'idle-60', 'done-160', 'cancelled-90']
WORKING = ['working-160', 'working-90', 'working-60']


def replace_footer(screen, old, new):
    assert old in screen, old
    head, tail = screen.rsplit(old, 1)
    return head + new + tail


class JaiharnessTui(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='mercury-jaiharness-tui-')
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
                        JAIHARNESS_SUBMIT_VERIFY_SECONDS='0', JAIHARNESS_SUBMIT_RETRY_SECONDS='0',
                        JAIHARNESS_SUBMIT_SETTLE_SECONDS='0')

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
if pane_ready_for_auto_input %1 jaiharness submission {expected!r}; then rc=0; else rc=1; fi
printf '%s %s\\n' "$rc" "$PANE_READY_REASON"
''')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(keys, '', 'readiness must never type')
        return p.stdout.split()

    def interruptible(self, screen):
        p, keys = self.run_shell(screen, '''
if pane_shutdown_interruptible %1 jaiharness; then echo yes; else echo no; fi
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
        for name in ['draft-160', 'draft-wrapped-160']:
            with self.subTest(name):
                self.assertEqual(self.ready(fixture(name)), ['1', 'operator-draft'])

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
        for name in IDLE + ['draft-160']:
            with self.subTest(name):
                self.assertEqual(self.interruptible(fixture(name)), 'no')
        for name in WORKING:
            with self.subTest(name):
                self.assertEqual(self.interruptible(fixture(name)), 'yes')

    def test_generated_draft_is_resubmitted(self):
        idle = fixture('idle-90')
        wake = 'Mercury wake: read /home/operator/inbox/1.md'
        drafted = replace_footer(idle, '\x1b[7m \x1b[0m', wake + '\x1b[7m \x1b[0m')
        p, keys = self.run_shell(drafted, '''
if pane_has_generated_prompt_draft %1 jaiharness; then echo draft; fi
if ensure_jaiharness_generated_prompt_submitted %1; then echo submitted; else echo stuck; fi
''', screens_after=[idle])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.split(), ['draft', 'submitted'])
        self.assertEqual(keys.split('\n')[0], 'send-keys -t %1 C-m')

    def test_operator_draft_is_not_generated(self):
        p, keys = self.run_shell(fixture('draft-160'), '''
if pane_has_generated_prompt_draft %1 jaiharness; then echo draft; else echo none; fi
''')
        self.assertEqual(p.stdout.strip(), 'none')
        self.assertEqual(keys, '')

    def test_launch_prompt_delivered_once_when_ready(self):
        live = self.collab / 'state/live'
        prompt = live / 'launch-prompt.jaiharness'
        text = 'MERCURY identity: project_id=test. You are jaiharness in the Mercury collaboration. Read /x/STARTUP.md in full.'
        prompt.write_text(text)
        os.chmod(prompt, 0o600)
        # Not ready yet: nothing typed, prompt kept.
        p, keys = self.run_shell(fixture('working-90'), 'if deliver_jaiharness_launch_prompt %1; then echo rc=0; else echo rc=1; fi')
        self.assertIn('rc=1', p.stdout, p.stderr)
        self.assertEqual(keys, '')
        self.assertTrue(prompt.exists())
        # Ready: typed literally, submitted, then consumed.
        p, keys = self.run_shell(fixture('idle-90'), 'if deliver_jaiharness_launch_prompt %1; then echo rc=0; else echo rc=1; fi',
                                 screens_after=[fixture('idle-90'), fixture('working-90')])
        self.assertIn('rc=0', p.stdout, p.stderr)
        self.assertIn(f'send-keys -t %1 -l {text}', keys)
        self.assertIn('send-keys -t %1 C-m', keys)
        self.assertFalse(prompt.exists())
        self.assertTrue((live / 'launch-prompt.jaiharness.delivered').exists())
        # Second call is a no-op.
        (self.home / 'keys').unlink()
        p, keys = self.run_shell(fixture('idle-90'), 'if deliver_jaiharness_launch_prompt %1; then echo rc=0; else echo rc=1; fi')
        self.assertIn('rc=0', p.stdout)
        self.assertEqual(keys, '')

    def test_no_delivery_before_launch_prompt(self):
        live = self.collab / 'state/live'
        (live / 'launch-prompt.jaiharness').write_text('You are jaiharness in the Mercury collaboration. Read /x/STARTUP.md')
        p, keys = self.run_shell(fixture('idle-90'), '''
if send_prompt_to_agent jaiharness fixture-label "Mercury wake: read /x" fixture-key "" handoff; then echo rc=0; else echo rc=$?; fi
''')
        self.assertIn('rc=2', p.stdout, p.stderr)
        self.assertEqual(keys, '')
        self.assertFalse((live / 'input-jaiharness.lock').exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
