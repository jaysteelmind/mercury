"""Codex 0.164.0 footer regression, based on the Operator's reported screen.

The fixture retains the reported visible text with a generic project path/title.
SGR dim styling for the placeholder is modeled on tmux capture-pane -e; this is
a reconstruction, not an original byte-for-byte capture from the affected Mac.
Only the finite key endpoint, tmux I/O and task authorization are stubbed; readiness, goal recovery,
inbox creation, queue retry and submission run the production shell functions.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(sys.argv.pop(1)).resolve()
SHELL = os.environ.get('MERCURY_TEST_SHELL', '/bin/bash')
FIXTURE = (ROOT / 'tests/fixtures/codex-footer-0.164.0.ansi').read_text()
# Reconstructed from the reported visible layout; styling is modeled, not an
# original byte-for-byte capture from the affected machine.
AGENTS_FIXTURE = (ROOT / 'tests/fixtures/codex-agents-hint.ansi').read_text()
MODEL = 'us.openai.gpt-6-astra'
MODELS = ['gpt-6-astra', MODEL, 'provider_1.us-west.gpt-6-astra',
          'GPT-6-Astra', 'GpT-6-Astra', 'OpenAI.GPT-6-Astra',
          'Provider_1.US-West.GpT-6-Astra']
WARNING = '⚠ 2 warnings · f2 to view'
HINTS = ['? for shortcuts', '← for agents · ? for shortcuts', '← for agents']


class CodexFooter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='mercury-codex-footer-')
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.collab = self.home / '.mercury/projects/test'
        (self.collab / 'state/live').mkdir(parents=True)
        self.functions = self.home / 'functions'
        self.functions.write_text((ROOT / 'bin/mercury-live').read_text().split('case "${1:-run}"')[0])
        self.env = dict(HOME=str(self.home), PATH='/usr/bin:/bin', LANG='C.UTF-8',
                        MERCURY_HOME=str(self.home / '.mercury'), MERCURY_COLLAB=str(self.collab),
                        MERCURY_PROJECT_ID='test', MERCURY_SESSION='fixture',
                        MERCURY_WORKFLOW='0', MERCURY_AUDIT='0', MERCURY_FORENSICS='0',
                        MERCURY_TELEMETRY_DISABLE='1', MERCURY_DISABLE_LOCAL_PROFILE='1')

    def run_shell(self, screen, body, workflow='0'):
        (self.home / 'screen').write_text(screen)
        setup = r'''
. "$1"
LIVE_SELF_DIR="$2"
# Synthetic UI endpoint; real locked keys are covered by agent-change-input-integration.
live_input_key() { local pane="$2"; shift 3; local action="$1"; shift; if [ "$action" = text ]; then tmux send-keys -t "$pane" -l "$1"; else tmux send-keys -t "$pane" "$@"; fi; }
tmux() {
  case "$1" in
    display-message) printf '0\n' ;;
    capture-pane) cat "$HOME/screen" ;;
    send-keys) printf '%s\n' "$*" >> "$HOME/keys" ;;
    *) return 1 ;;
  esac
}
'''
        p = subprocess.run([SHELL, '-c', setup + body, 'fixture', str(self.functions), str(ROOT/'bin')],
                           env={**self.env, 'MERCURY_WORKFLOW': workflow},
                           capture_output=True, text=True, timeout=20)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p.stdout.strip()

    def gate(self, screen, expected, reason='idle', resume=False, workflow='0', agent='codex'):
        result = self.run_shell(screen, '''
if pane_ready_for_auto_input %fixture ''' + agent + ''' handoff; then ready=yes; else ready=no; fi
printf '%s:%s\n' "$ready" "$PANE_READY_REASON"
if pane_codex_goal_blocked_resume_ready %fixture; then echo resume=yes; else echo resume=no; fi
''', workflow)
        self.assertEqual(result, f'{"yes" if expected else "no"}:{reason}\nresume={"yes" if resume else "no"}')

    def test_each_reported_footer_and_legacy_layout(self):
        for model in MODELS:
            for warning in ['', WARNING, '⚠️ 1 warning · f2 to view', ':warning: 2 warnings · f2 to view']:
                for hint in HINTS:
                    for workflow in ['0', '1']:
                        with self.subTest(model=model, warning=warning, hint=hint, workflow=workflow):
                            self.gate(FIXTURE.replace(MODEL, model).replace(WARNING, warning)
                                      .replace('? for shortcuts', hint), True, workflow=workflow)

    def test_goal_blocked_detected_and_recoverable(self):
        for model in MODELS:
            for warning in ['', WARNING]:
                for hint in HINTS:
                    with self.subTest(model=model, warning=warning, hint=hint):
                        screen = FIXTURE.replace(MODEL, model).replace(WARNING, warning)
                        screen = screen.replace('default ·', 'default · Goal blocked (/goal resume) ·')
                        self.gate(screen.replace('? for shortcuts', hint), False, 'goal-blocked', resume=True)

    def test_upstream_stalled_goal_label_and_nonrecoverable_states(self):
        # Codex rust-v0.164.0 footer.rs maps GoalStatusIndicator::Blocked to
        # "Goal stalled". Paused/usage/budget limits are distinct states.
        for model in MODELS:
            for hint in HINTS:
                idle = AGENTS_FIXTURE.replace('GPT-6-Astra', model).replace(
                    '← for agents · ? for shortcuts', hint)
                with self.subTest(model=model, hint=hint):
                    self.gate(idle.replace('high ·', 'high · Goal stalled (/goal resume) ·'),
                              False, 'goal-blocked', resume=True)
                    for label in ['Goal paused (/goal resume)',
                                  'Goal hit usage limits (/goal resume)',
                                  'Goal unmet (100 tokens)', 'Goal abandoned',
                                  'goal stalled (/goal resume)']:
                        screen = idle.replace('high ·', 'high · ' + label + ' ·')
                        self.assertEqual(self.run_shell(screen,
                            'if pane_codex_goal_blocked_resume_ready %fixture; then echo yes; else echo no; fi'), 'no')

    def test_reported_agents_layout_and_shutdown_probe(self):
        for hint in HINTS:
            for warning in ['', '  ' + WARNING, '  :warning: 1 warning · f2 to view']:
                idle = AGENTS_FIXTURE.replace('← for agents · ? for shortcuts', hint + warning)
                with self.subTest(hint=hint, warning=warning):
                    self.gate(idle, True)
                    self.gate(idle.replace('high ·', 'high · Goal blocked (/goal resume) ·'),
                              False, 'goal-blocked', resume=True)
                    for screen, expected in [(idle, 'ready'),
                                             ('Working (3s · esc to interrupt)\n' + idle, 'busy'),
                                             (idle + '\nUnknown approval dialog\n', 'blocked')]:
                        result = self.run_shell(screen, '''
resolve_agent_pane() { printf '%%fixture\n'; }
shutdown_probe codex
''')
                        self.assertEqual(result, expected)

    def test_agents_hint_requires_prior_codex_footer_and_exact_text(self):
        model = 'GPT-6-Astra high · /repo/example'
        for hint in HINTS[1:]:
            cases = ['›\n' + hint + '\n',
                     '›\n' + hint + '\n' + model + '\n',
                     model + '\n›\n' + hint + '\n',
                     '›\nOther.Model high · /repo\n' + hint + '\n',
                     AGENTS_FIXTURE.replace('← for agents · ? for shortcuts', hint + ' Approve?'),
                     AGENTS_FIXTURE.replace('← for agents · ? for shortcuts', hint + '  ⚠ unknown warning')]
            for screen in cases:
                with self.subTest(screen=screen):
                    self.gate(screen, False, 'unrecognized-screen-text')
                    blocked = screen.replace('high ·', 'high · Goal blocked (/goal resume) ·')
                    self.assertEqual(self.run_shell(blocked, 'if pane_codex_goal_blocked_resume_ready %fixture; then echo yes; else echo no; fi'), 'no')
                    busy = 'Working (3s · esc to interrupt)\n' + screen
                    self.assertEqual(self.run_shell(busy, 'if pane_shutdown_interruptible %fixture codex; then echo yes; else echo no; fi'), 'no')
            claude = AGENTS_FIXTURE.replace('›', '❯').replace('GPT-6-Astra', 'gpt-6-astra')
            self.gate(claude, False, 'unrecognized-screen-text', agent='claude-code')
            for draft in ['my unsent draft', 'Ask Codex to do anything']:
                screen = AGENTS_FIXTURE.replace('\x1b[2mAsk Codex to do anything\x1b[0m', draft)
                self.gate(screen, False, 'operator-draft')
                self.assertEqual(self.run_shell('Working (3s · esc to interrupt)\n' + screen,
                                               'if pane_shutdown_interruptible %fixture codex; then echo yes; else echo no; fi'), 'no')
        # Shutdown must not mistake a familiar hint prefix for an arbitrary dialog.
        screen = 'Working (3s · esc to interrupt)\n' + AGENTS_FIXTURE.replace(
            '← for agents · ? for shortcuts', '? for shortcuts  Approve this command? [y/N]')
        self.assertEqual(self.run_shell(screen, 'if pane_shutdown_interruptible %fixture codex; then echo yes; else echo no; fi'), 'no')

    def test_drafts_dialogs_and_busy_states_stay_blocked(self):
        cases = [
            (FIXTURE.replace('\x1b[2mAsk Codex to do anything\x1b[0m', 'my unsent draft'), 'operator-draft'),
            (FIXTURE.replace('Ask Codex to do anything\x1b[0m', 'Ask Codex to do anything\x1b[0m plus my draft'), 'operator-draft'),
            (FIXTURE.replace('\x1b[2mAsk Codex to do anything\x1b[0m', '')
             .replace('\n\n  ' + MODEL, '\n  another line of my draft\n\n  ' + MODEL), 'unrecognized-screen-text'),
            (FIXTURE + '\nApprove this command? [y/N]\n', 'unrecognized-screen-text'),
            (FIXTURE.replace(WARNING, 'Approve this command? [y/N]'), 'unrecognized-screen-text'),
            (FIXTURE.replace(WARNING, WARNING + ' unknown action'), 'unrecognized-screen-text'),
            (FIXTURE.replace(MODEL, 'not-gpt-model'), 'unrecognized-screen-text'),
            (FIXTURE.replace(MODEL, 'provider/.gpt-6-astra'), 'unrecognized-screen-text'),
            ('Working (3s · esc to interrupt)\n' + FIXTURE, 'agent-working'),
            (FIXTURE + '\nWorking (3s · esc to interrupt)\n', 'unrecognized-screen-text'),
            (FIXTURE.replace('›', '>'), 'no-prompt-glyph'),
            (FIXTURE.replace('›', ''), 'no-prompt-glyph'),
            ('›\n? for shortcuts  ' + WARNING + '\n', 'unrecognized-screen-text'),
            ('›\n? for shortcuts  ' + WARNING + '\n' + MODEL + ' default · /repo\n', 'unrecognized-screen-text'),
        ]
        for model in [MODEL, 'GPT-6-Astra', 'OpenAI.GpT-6-Astra']:
            for screen, reason in cases:
                screen = screen.replace(MODEL, model)
                with self.subTest(model=model, screen=screen):
                    self.gate(screen, False, reason)
                    blocked = screen.replace('default ·', 'default · Goal blocked (/goal resume) ·')
                    self.assertEqual(self.run_shell(blocked, 'if pane_codex_goal_blocked_resume_ready %fixture; then echo yes; else echo no; fi'), 'no')
        # The expansion is Codex-specific; Claude's arbitrary status remains blocked.
        self.gate('❯\n───\n? for shortcuts  ' + WARNING + '\n', False,
                  'unrecognized-screen-text', agent='claude-code')
        self.gate('❯\n? for shortcuts\n', True, agent='claude-code')
        self.gate(FIXTURE.replace('›', '❯'), False, 'unrecognized-screen-text', agent='claude-code')
        trust = (ROOT / 'tests/fixtures/codex-trust-dialog-0.153.4.ansi').read_text()
        self.gate(trust.rstrip() + '\n', False, 'operator-draft')

    def test_casefold_is_limited_to_codex_model_names(self):
        for model in MODELS:
            with self.subTest(model=model):
                screen = FIXTURE.replace(MODEL, model)
                self.gate(screen.replace('warnings', 'WARNINGS'), False, 'unrecognized-screen-text')
                # Only the exact goal status authorizes recovery; do not fold it.
                self.gate(screen.replace('default ·', 'default · goal blocked (/goal resume) ·'), True)
                claude = screen.replace('›', '❯').replace(WARNING, '')
                allowed = model == 'gpt-6-astra'
                self.gate(claude, allowed, 'idle' if allowed else 'unrecognized-screen-text', agent='claude-code')
        for model in ['OpenAI..GPT-6-Astra', '.GPT-6-Astra', 'OpenAI/GPT-6-Astra']:
            with self.subTest(invalid_model=model):
                self.gate(FIXTURE.replace(MODEL, model), False, 'unrecognized-screen-text')

    def test_footer_near_bottom_survives_capture_tail(self):
        # Scrollback volume and NBSP indentation must not hide the current prompt.
        self.gate(('historical output\n' * 100) + FIXTURE.replace('› ', '\u00a0›\u00a0'), True)
        # A prompt more than 40 rows above the bottom is outside the bounded view.
        # Keep this conservative refusal; it is not evidence of the reported Mac history.
        self.gate(FIXTURE + ('\n' * 45), False, 'empty-capture')

    def test_explicit_shutdown_recognizes_work_but_preserves_drafts(self):
        busy = 'Working (3s · esc to interrupt)\n' + FIXTURE
        cases = [
            (busy, True),
            (FIXTURE, False),
            (busy.replace('\x1b[2mAsk Codex to do anything\x1b[0m', 'keep my draft'), False),
            (busy + '\nUnknown approval dialog\n', False),
        ]
        for model in MODELS:
            for screen, allowed in cases:
                with self.subTest(model=model, screen=screen):
                    result = self.run_shell(screen.replace(MODEL, model), 'if pane_shutdown_interruptible %fixture codex; then echo yes; else echo no; fi')
                    self.assertEqual(result, 'yes' if allowed else 'no')

    def test_queued_handoff_delivers_after_unknown_dialog_clears(self):
        screen = AGENTS_FIXTURE.rstrip() + '  ' + WARNING + '\n'
        (self.home / 'idle').write_text(screen)
        body = r'''
workflow_delivery_gate() { return 0; }
team_delivery_gate() { return 0; }
shutdown_active() { return 1; }
resolve_agent_pane() { printf '%%fixture\n'; }
HANDOFF_AUTO_INPUT=1
CODEX_SUBMIT_SETTLE_SECONDS=0
CODEX_SUBMIT_VERIFY_SECONDS=0
deliver_or_queue_prompt codex 'fixture review' 'Read the authorized handoff.' - fixture handoff >/dev/null
test -s "$(queue_file codex)"
test ! -e "$HOME/keys"
cp "$HOME/idle" "$HOME/screen"
flush_agent_queue codex >/dev/null
test ! -s "$(queue_file codex)"
grep -q 'Mercury wake:' "$HOME/keys"
grep -q 'C-m' "$HOME/keys"
echo delivered
'''
        self.assertEqual(self.run_shell(screen + '\nUnknown approval dialog\n', body), 'delivered')

    def test_goal_recovery_submits_resume_before_retrying_handoff(self):
        idle = AGENTS_FIXTURE.replace('GPT-6-Astra', 'OpenAI.GpT-6-Astra').rstrip() + '  ' + WARNING + '\n'
        (self.home / 'idle').write_text(idle)
        body = r'''
workflow_delivery_gate() { return 0; }
team_delivery_gate() { return 0; }
shutdown_active() { return 1; }
resolve_agent_pane() { printf '%%fixture\n'; }
tmux() {
  case "$1" in
    display-message) printf '0\n' ;;
    capture-pane) cat "$HOME/screen" ;;
    send-keys)
      printf '%s\n' "$*" >> "$HOME/keys"
      if [ "$4" = -l ]; then printf '%s\n' "$5" > "$HOME/typed"; fi
      if [ "$4" = C-m ] && [ "$(cat "$HOME/typed")" = '/goal resume' ]; then cp "$HOME/idle" "$HOME/screen"; fi ;;
    *) return 1 ;;
  esac
}
HANDOFF_AUTO_INPUT=1
CODEX_SUBMIT_SETTLE_SECONDS=0
CODEX_SUBMIT_VERIFY_SECONDS=0
deliver_or_queue_prompt codex 'fixture review' 'Read the authorized handoff.' - fixture handoff >/dev/null
test -s "$(queue_file codex)"
grep -q '/goal resume' "$HOME/keys"
if grep -q 'Mercury wake:' "$HOME/keys"; then exit 1; fi
flush_agent_queue codex >/dev/null
test ! -s "$(queue_file codex)"
grep -q 'Mercury wake:' "$HOME/keys"
echo resumed-and-delivered
'''
        screen = idle.replace('high ·', 'high · Goal stalled (/goal resume) ·')
        self.assertEqual(self.run_shell(screen, body), 'resumed-and-delivered')


if __name__ == '__main__':
    unittest.main()
