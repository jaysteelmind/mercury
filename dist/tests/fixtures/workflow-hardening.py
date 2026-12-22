# 2026-10-14 — protocol_version: 1
"""Failure-seeking workflow tests. Disposable homes; production commands and functions."""
import hashlib, json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

SRC = Path(sys.argv.pop(1)).resolve()

class WorkflowHardening(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='mercury-handoff-hardening-')
        self.addCleanup(self.tmp.cleanup)
        self.h = Path(self.tmp.name)
        self.env = dict(HOME=str(self.h), PATH='/usr/bin:/bin', LANG='C.UTF-8', SHELL='/bin/bash',
                        MERCURY_AUDIT='0', MERCURY_FORENSICS='0', MERCURY_TELEMETRY_DISABLE='1',
                        MERCURY_DISABLE_LOCAL_PROFILE='1')
        self.must(str(SRC/'bin/mercury-init'), str(self.h/'.mercury'))
        repo = self.h/'repo'; repo.mkdir()
        self.must(str(SRC/'bin/mercury'), 'add-project', 'Probe', str(repo))
        self.c = self.h/'.mercury/projects/probe'
        self.live = self.c/'state/live'; self.live.mkdir(exist_ok=True)
        self.env.update(MERCURY_HOME=str(self.h/'.mercury'), MERCURY_COLLAB=str(self.c),
                        MERCURY_PROJECT_ID='probe', MERCURY_LAUNCH_ID='l-probe', MERCURY_WORKFLOW='1')
        self.team('set', 'codex', '--expect-revision', '0', '--operator-request', 'Codex leads.')
        self.baton('in-progress', 'codex')
        self.good('boot'); self.ready()
        self.good('start','task-one','--operator-request','Implement and review task one.',actor='codex')
        self.functions = self.h/'functions'
        self.functions.write_text((SRC/'bin/mercury-live').read_text().split('case "${1:-run}"')[0])
        for a in ['codex','claude-code']:
            (self.c/'notes'/a).mkdir(exist_ok=True)
            (self.c/'notes'/a/'checkpoint.md').write_text('Saved checkpoint with no remaining file claims.\n')

    def run_cmd(self,*args,extra=None):
        return subprocess.run(args,env={**self.env,**(extra or {})},capture_output=True,text=True,timeout=20)
    def must(self,*args,extra=None):
        p=self.run_cmd(*args,extra=extra); self.assertEqual(p.returncode,0,p.stdout+p.stderr);return p.stdout
    def wf(self,*args,actor=None):
        return self.run_cmd(str(SRC/'bin/mercury-workflow'),*args,extra={'MERCURY_AGENT':actor or ''})
    def good(self,*args,actor=None):
        p=self.wf(*args,actor=actor);self.assertEqual(p.returncode,0,p.stdout+p.stderr);return json.loads(p.stdout)
    def team(self,*args):return json.loads(self.must(str(SRC/'bin/mercury-team'),*args))
    def ready(self):
        self.good('ready',actor='codex');self.good('ready',actor='claude-code')
    def change(self,lead):
        rev=self.team('status')['revision']
        return self.team('set',lead,'--expect-revision',str(rev),'--operator-request','Change lead.')
    def baton(self,status='needs-validation',to='claude-code',task='task-one'):
        self.body=f'protocol_version: 1\ntask_id: {task}\nfrom: codex\nto: {to}\nstatus: {status}\nclaimed_files: none\nupdated: test\n'
        (self.c/'HANDOFF.md').write_text(self.body)
        return self.rid()
    def rid(self):return hashlib.sha256((self.c/'HANDOFF.md').read_bytes()).hexdigest()
    # Synthetic screens keep an inert key endpoint; real token/lock fencing is
    # exercised by agent-change-input-integration.py, not these UI unit cases.
    def shell(self,body,extra=None):
        return self.run_cmd('/bin/bash','-c','. "$1"; LIVE_SELF_DIR="$2"; HANDOFF_STABLE_SECONDS=0; live_input_key() { local pane="$2"; shift 3; local action="$1"; shift; if [ "$action" = text ]; then tmux send-keys -t "$pane" -l "$1"; else tmux send-keys -t "$pane" "$@"; fi; }; '+body,
                            'test',str(self.functions),str(SRC/'bin'),extra=extra)
    def request(self):
        return self.good('review','--expect-request',self.rid(),'--artifact','notes/codex/checkpoint.md',actor='codex')
    def test_suggestion_styles_and_cursor(self):
        gray='\033[38;5;246m'
        for label,text,x,ok in [
            ('gray suggestion',gray+'Try this',2,True),
            ('wrapped gray',gray+'Try this\n  next',2,True),
            ('wrapped dim','\033[2mTry this\n  next',2,True),
            ('reverse cursor','\033[7mT\033[27;2mry this',2,True),
            ('cursor after input',gray+'Try this',10,False),
            ('unknown cursor',gray+'Try this',-1,False),
            ('typed prefix','T'+gray+'ry this',2,False),
            ('typed suffix',gray+'Try \033[0mthis',2,False),
            ('edited continuation',gray+'Try\n\033[0mthis',2,False),
            ('fake footer',gray+'Try\n\033[0m? for shortcuts',2,False),
            ('rgb selector','\033[38;2;100;101;102mtyped',2,False),
            ('background','\033[48;2;20;22;2mtyped',2,False),
            ('palette index','\033[38;5;2mtyped',2,False),
            ('true dim plus color','\033[2;38;2;22;2;0mTry this',2,True),
            ('plain','Try this',2,False),
        ]:
            with self.subTest(label=label):
                (self.h/'screen').write_text('───\n❯ '+text+'\033[0m\n───\n? for shortcuts\n')
                p=self.shell('''pane_accepts_input() { return 0; }
tmux() { case "$1" in capture-pane) cat "$HOME/screen";; display-message) echo "$CURSOR";; esac; }
pane_ready_for_auto_input %fake claude-code handoff''',extra={'CURSOR':f'{x}:1:{4+text.count(chr(10))}'})
                self.assertEqual(p.returncode==0,ok,p.stderr)
    def test_handoff_submission_grace(self):
        self.request()
        p=self.shell(r'''
HANDOFF_AUTO_INPUT=1
team_delivery_gate() { return 0; }
workflow_delivery_gate() { return 0; }
shutdown_active() { return 1; }
pane_looks_busy() { return 1; }
resolve_agent_pane() { echo %fake; }
pane_accepts_input() { return 0; }
live_delivery_check() { return 0; }
reserve_auto_send() { return 0; }
live_input_key() { return 0; }
record_handoff_indicator() { :; }
audit_journal() { :; }
CODEX_SUBMIT_VERIFY_SECONDS=0
submit_text_to_agent() { echo sent; }
ensure_codex_generated_prompt_submitted() { [ "$fail" = 0 ]; }
send() {
 if send_prompt_to_agent codex text test "reconcile:$1:$2" "$1" handoff "$3"; then echo delivered; else echo "rc=$?"; fi
}
fail=1
send first 1 tuple
fail=0
send first 2 tuple
send first 3 tuple
send second 1 tuple
send second 2 other
send second 3 other
date() { if [ "$1" = +%s ]; then echo $(( $(command date +%s) + 605 )); else command date "$@"; fi; }
send second 4 other
''')
        self.assertEqual(p.stdout.splitlines(),['sent','rc=2','sent','delivered','rc=7','sent','delivered','sent','delivered','rc=7','sent','delivered'],p.stderr)

    def test_pending_receipt_skips_reconcile_without_claiming_pickup(self):
        self.request()
        script=r'''
AUTO_HANDOFF=1
BATON_BACKOFF_BASE_SECONDS=0
team_delivery_gate() { return 0; }
shutdown_active() { return 1; }
deliver_or_queue_prompt() { echo retry; }
fp="$(current_fingerprint "$COLLAB/HANDOFF.md")"
tuple="$(live_delivery_capture claude-code)"
id="$(handoff_submission_id claude-code "$fp" "$tuple")"
remember_handoff_submission claude-code "$id"
write_baton_ledger "$fp" claude-code 1 1 0 sent
baton_reconcile_tick
read_baton_ledger
echo "$L_STATE $L_ATTEMPTS"
date() { if [ "$1" = +%s ]; then echo $(( $(command date +%s) + 605 )); else command date "$@"; fi; }
baton_reconcile_tick
read_baton_ledger
echo "$L_STATE $L_ATTEMPTS"
'''
        p=self.shell(script)
        self.assertEqual(p.stdout.splitlines(),['sent 1','retry','sent 2'],p.stderr)
        self.assertNotEqual(self.wf('received','claude-code').returncode,0)

    def test_suggestions_during_shutdown_and_ambiguous_inputs(self):
        for label,text,transport,ok in [
            ('shutdown dim','\033[2mTry this','shutdown',True),
            ('shutdown gray','\033[38;5;246mTry this','shutdown',True),
            ('shutdown draft','My text','shutdown',False),
            ('hyperlink draft','\033]8;;https://example.org\033\\My text\033]8;;\033\\','handoff',False),
            ('redraw','\033[38;5;246mTry this','handoff',False),
            ('cursor moved','\033[38;5;246mTry this','handoff',False),
            ('unknown footer','\033[38;5;246mTry this','handoff',False),
            ('too tall','\033[2mTry\nthis\nand\nthis\ntoo','handoff',False),
        ]:
            with self.subTest(label=label):
                footer='Unrecognized dialog' if label=='unknown footer' else '? for shortcuts'
                (self.h/'screen').write_text('───\n❯ '+text+'\033[0m\n───\n'+footer+'\n')
                for name in ['capture-pane','display-message']: (self.h/name).unlink(missing_ok=True)
                p=self.shell('''pane_accepts_input() { return 0; }
tmux() {
 if [ -f "$HOME/$1" ]; then
   if [ "$1:$CASE" = capture-pane:redraw ]; then echo "Changed"; return; fi
   if [ "$1:$CASE" = "display-message:cursor moved" ]; then echo 3:1:4; return; fi
 fi
 touch "$HOME/$1"
 case "$1" in capture-pane) cat "$HOME/screen";; display-message) echo 2:1:4;; esac
}
pane_ready_for_auto_input %fake claude-code "$TRANSPORT"''',extra={'CASE':label,'TRANSPORT':transport})
                self.assertEqual(p.returncode==0,ok,p.stderr)

    def test_idle_banners_and_operator_drafts(self):
        screens=[('❯\u00a0\n? for shortcuts\n',True),
                 ('❯\u00a0\n───\n  ⏵⏵ bypass permissions on\n  ✔ Update installed · Restart to update\n  new task? /clear to save 254.1k tokens\n',True),
                 ('❯ \n───\n  ⏵⏵ bypass permissions on\n  ✔ Update installed · /restart to apply\n',True),
                 ('❯ keep my draft\n───\n  ✔ Update installed · /restart to apply\n',False),
                 ('❯ \n  ✔ Update installed · /restart to apply\n',False),
                 ('❯ \n───\n  ✔ Update installed · run an unknown command\n',False),
                 ('❯ keep my draft\n✔ Update installed · Restart to update\n',False),
                 ('❯\n  second line of my draft\n',False),
                 ('❯\nUnrecognized permission approval dialog\n',False),
                 ('❯\nWorking (5s · esc to interrupt)\n',False)]
        for screen,allowed in screens:
            with self.subTest(screen=screen):
                (self.h/'screen').write_text(screen)
                p=self.shell('pane_accepts_input() { return 0; }; tmux() { cat "$HOME/screen"; }; pane_ready_for_auto_input "%fake" claude-code handoff')
                self.assertEqual(p.returncode==0,allowed,p.stdout+p.stderr)
    def test_claude_wake_submit_and_modal_races(self):
        # Exercise the delivery path, not just a prefix-matching helper. A dropped
        # Enter must be retried; UI changes must never receive Enter or Ctrl-U.
        setup = r'''pane_accepts_input() { return 0; }
workflow_delivery_gate() {
  if [ "$CASE" = gate-edit ] && [ -s "$HOME/keys" ]; then
    printf '❯ my newly typed draft\n───\n? for shortcuts\n' > "$HOME/screen"
  fi
  return 0
}
team_delivery_gate() { return 0; }
shutdown_active() { return 1; }
resolve_agent_pane() { echo %fake; }
audit_journal() { case " $* " in *" outcome=delivered "*) echo delivered >> "$HOME/audit" ;; esac; return 0; }
tmux() {
  if [ "$1" = capture-pane ]; then cat "$HOME/screen"; return; fi
  [ "$1" = send-keys ] || return 1
  printf '%s\n' "$4" >> "$HOME/keys"
  if [ "$4" = -l ]; then
    printf '❯ %s\n───\n? for shortcuts\n' "$5" > "$HOME/screen"
    case "$CASE" in
      hardwrap) printf '❯ %s\n  %s\n───\n? for shortcuts\n' "${5:0:90}" "${5:90}" > "$HOME/screen" ;;
      multiline) printf '❯ %s\n  ? for shortcuts\n───\n? for shortcuts\n' "$5" > "$HOME/screen" ;;
      modal) printf '✻ Bug report drafted: tool problem\n1 to review · 2 to send · 0 to dismiss\n' >> "$HOME/screen" ;;
      edited) printf '❯ %s plus my own words\n───\n? for shortcuts\n' "$5" > "$HOME/screen" ;;
      stale) printf '❯ Mercury wake: read /other.md and follow it only if still applicable.\n───\n? for shortcuts\n' > "$HOME/screen" ;;
    esac
  elif [ "$4" = C-m ]; then
    if [ "$CASE" = postmodal ]; then printf '1 to review · 2 to send · 0 to dismiss\n' >> "$HOME/screen"; fi
    n=$(cat "$HOME/enters"); n=$((n+1)); echo "$n" > "$HOME/enters"
    if { [ "$CASE" = dropped ] && [ "$n" -ge 2 ]; } || [ "$CASE" = hardwrap ]; then printf 'Working (1s · esc to interrupt)\n' > "$HOME/screen"; fi
  fi
}
if send_prompt_to_agent claude-code payload test key - workflow; then echo delivered; else echo "blocked:$?"; fi
'''
        for case,enters,outcome in [('dropped',2,'delivered'),('stuck',3,'blocked:2'),
                                    ('modal',0,'blocked:2'),('postmodal',1,'blocked:2'),('edited',0,'blocked:2'),('stale',0,'blocked:2'),('hardwrap',1,'delivered'),('multiline',0,'blocked:2'),('gate-edit',0,'blocked:2')]:
            with self.subTest(case=case):
                (self.h/'screen').write_text('❯\n───\n? for shortcuts\n')
                for f in ['keys','audit']: (self.h/f).write_text('')
                (self.h/'enters').write_text('0')
                p=self.shell(setup,extra={'CASE':case})
                self.assertEqual(p.returncode,0,p.stdout+p.stderr)
                self.assertEqual(p.stdout.strip(),outcome,p.stderr)
                self.assertEqual(int((self.h/'enters').read_text()),enters)
                self.assertNotIn('C-u',(self.h/'keys').read_text())
                self.assertEqual(bool((self.h/'audit').read_text()),outcome=='delivered')
                if outcome!='delivered': self.assertIn('❯ ',(self.h/'screen').read_text())

    def test_claude_feedback_is_a_named_blocker(self):
        (self.h/'screen').write_text('❯\n───\n✻ Bug report drafted: tool problem\n1 to review · 2 to send · 0 to dismiss\n')
        p=self.shell('pane_accepts_input() { return 0; }; tmux() { cat "$HOME/screen"; }; pane_busy_reason "%fake" claude-code')
        self.assertEqual(p.stdout.strip(),'claude-feedback-draft')

    def test_routine_wakes_never_reach_input_even_with_legacy_flags(self):
        for transport in ['presence','presence-trigger','peer','default','unknown']:
            with self.subTest(transport=transport):
                p=self.shell('resolve_agent_pane() { echo TOUCHED >&2; echo %fake; }; tmux() { echo TOUCHED >&2; }; '
                             'if send_prompt_to_agent claude-code NOISE test noise - '+transport+'; then echo SENT; else echo "rc:$?"; fi',
                             extra={'MERCURY_WORKFLOW':'0','MERCURY_AUTO_INPUT':'1','MERCURY_PRESENCE_AUTO_INPUT':'1',
                                    'MERCURY_PRESENCE_TRIGGER_AUTO_INPUT':'1','MERCURY_PEER_AUTO_INPUT':'1'})
                self.assertEqual(p.stdout.strip(),'rc:5');self.assertNotIn('TOUCHED',p.stderr)
                queue=self.live/'queued-claude-code.prompts';queue.write_text('-\tnoise\t'+transport+'\tNOISE\n')
                p=self.shell('resolve_agent_pane() { echo TOUCHED >&2; echo %fake; }; flush_agent_queue claude-code',extra={'MERCURY_WORKFLOW':'0'})
                self.assertEqual(p.returncode,0,p.stderr);self.assertFalse(queue.read_text());self.assertNotIn('TOUCHED',p.stderr)
        self.assertFalse(list((self.c/'state/inbox').rglob('*.md')))

    def test_owned_claude_draft_cleanup_is_exact_and_scoped(self):
        wake='Mercury wake: read /test/inbox.md and follow it only if still applicable.'
        setup=r'''pane_accepts_input() { return 0; }
resolve_agent_pane() { echo %fake; }
tmux() {
  if [ "$1" = capture-pane ]; then cat "$HOME/screen"; return; fi
  printf '%s\n' "$*" >> "$HOME/keys"
  if [ "${5:-}" = C-u ]; then printf '❯\n───\n? for shortcuts\n' > "$HOME/screen"; fi
}
'''
        for case in ['owned','edited','foreign-launch','foreign-pane','linked','dialog','untracked','locked']:
            with self.subTest(case=case):
                record=self.live/'claude-wake-draft.json';record.unlink(missing_ok=True)
                self.assertEqual(self.shell('remember_claude_wake %fake "$WAKE" "$(live_delivery_capture claude-code)"',extra={'WAKE':wake}).returncode,0)
                screen='❯ '+wake+'\n───\n? for shortcuts\n'
                if case=='edited': screen=screen.replace(wake,wake+' KEEP MY WORDS')
                if case=='dialog': screen+='Allow this command? Yes / No\n'
                if case=='untracked':record.unlink()
                if case=='linked':
                    other=self.h/'other';other.write_bytes(record.read_bytes());record.unlink();record.symlink_to(other)
                if case=='foreign-pane':
                    d=json.loads(record.read_text());d['pane']='%other';record.write_text(json.dumps(d))
                lock=self.live/'queued-input-claude-code.lock'
                if case=='locked':lock.mkdir()
                (self.h/'screen').write_text(screen);(self.h/'keys').write_text('')
                env={'MERCURY_QUEUE_LOCK_WAIT_SECONDS':'0'}
                if case=='foreign-launch':env['MERCURY_LAUNCH_ID']='l-different'
                p=self.shell(setup+'cleanup_claude_wake; cleanup_claude_wake',extra=env)
                self.assertEqual(p.returncode,0,p.stderr)
                keys=(self.h/'keys').read_text()
                if case=='owned':
                    self.assertEqual(keys.count('C-u'),1);self.assertNotIn(wake,(self.h/'screen').read_text())
                else:self.assertFalse(keys);self.assertEqual((self.h/'screen').read_text(),screen)
                self.assertNotIn('C-m',keys)
                if case=='locked':lock.rmdir()

    def test_only_exact_claude_feedback_dialog_is_dismissed(self):
        footer='✻ Bug report drafted: tool issue\n1 to review · 2 to send · 0 to dismiss\n'
        for case,screen,want in [
            ('exact','❯\n───\n'+footer,True),
            ('owned','❯ Mercury wake: read /owned.md\n───\n'+footer,True),
            ('human','❯ my input\n───\n'+footer,False),
            ('history',footer+'❯\n───\n? for shortcuts\n',False),
            ('unknown','❯\n───\nAllow command?\n1 to review · 2 to send · 0 to dismiss\n',False),
            ('permission','❯\n───\n'+footer+'Allow this command?\n',False)]:
            with self.subTest(case=case):
                (self.h/'screen').write_text(screen);(self.h/'keys').write_text('')
                (self.live/'claude-feedback-dismissed').unlink(missing_ok=True)
                p=self.shell(r'''pane_accepts_input() { return 0; }
tmux() {
 if [ "$1" = capture-pane ]; then cat "$HOME/screen"; return; fi
 printf '%s\n' "$*" >> "$HOME/keys"
 if [ "${4:-}" = -l ] && [ "${5:-}" = 0 ]; then sed '/Bug report drafted:/d;/^1 to review/d' "$HOME/screen" > "$HOME/new-screen"; mv "$HOME/new-screen" "$HOME/screen"; fi
}
if dismiss_claude_feedback claude-code %fake "$OWNED" "$(live_delivery_capture claude-code)"; then echo dismissed; else echo held; fi
''',extra={'OWNED':'Mercury wake: read /owned.md' if case=='owned' else ''})
                self.assertEqual(p.stdout.strip(),'dismissed' if want else 'held',p.stderr)
                keys=(self.h/'keys').read_text()
                self.assertEqual(keys.count('-l 0'),int(want));self.assertNotIn('C-m',keys)
                if not want:self.assertEqual((self.h/'screen').read_text(),screen)
                if case=='owned':self.assertIn('Mercury wake: read /owned.md',(self.h/'screen').read_text())

    def test_handoff_delivery_rechecks_target_and_fingerprint(self):
        self.baton()
        fp=self.shell('current_fingerprint').stdout.strip()
        body='if workflow_delivery_gate handoff handoff:test "$TARGET" "$FP"; then echo 0; else echo "$?"; fi'
        self.assertEqual(self.shell(body,extra={'TARGET':'claude-code','FP':fp}).stdout.strip(),'0')
        self.assertEqual(self.shell(body,extra={'TARGET':'codex','FP':fp}).stdout.strip(),'5')
        with (self.c/'HANDOFF.md').open('a') as f:f.write('# new handoff bytes\n')
        self.assertEqual(self.shell(body,extra={'TARGET':'claude-code','FP':fp}).stdout.strip(),'5')
        fresh=self.shell('current_fingerprint').stdout.strip()
        self.assertEqual(self.shell(body,extra={'TARGET':'claude-code','FP':fresh}).stdout.strip(),'0')
        self.good('ack',self.rid(),actor='claude-code')
        self.assertEqual(self.shell(body,extra={'TARGET':'claude-code','FP':fresh}).stdout.strip(),'5')
        self.good('pause',actor='codex')
        self.assertEqual(self.shell(body,extra={'TARGET':'claude-code','FP':fresh}).stdout.strip(),'2')

    def test_busy_reason_uses_the_actual_readiness_gate(self):
        (self.h/'screen').write_text('❯\u00a0\n─────────\nA new unknown footer\n')
        p=self.shell('pane_accepts_input() { return 0; }; tmux() { cat "$HOME/screen"; }; pane_busy_reason "%fake" claude-code')
        self.assertIn('unrecognized-screen-text',p.stdout);self.assertNotIn('prompt-remainder',p.stdout)
    def test_transport_blocker_visible_and_expires(self):
        queue=self.live/'queued-codex-l-probe.prompts';queue.write_text('-\tkey\thandoff\trequest\n')
        blocked=self.live/'delivery-blocked-codex';blocked.write_text(f'l-probe\t{int(time.time())}\toperator-draft\n')
        self.assertEqual(self.good('status')['transport_blocks'][0]['reason'],'operator-draft')
        p=self.run_cmd('perl',str(SRC/'packaging/panel-state.pl'),str(self.c),'probe','fake','','',str(self.live),'l-probe')
        self.assertEqual(json.loads(p.stdout)['delivery']['label'],'INPUT BLOCKED')
        blocked.write_text('l-probe\t0\toperator-draft\n')
        self.assertEqual(self.good('status')['transport_blocks'],[])
    def test_legacy_unacknowledged_in_progress_is_not_invisible(self):
        self.baton('in-progress','codex');past=time.time()-7200;os.utime(self.c/'HANDOFF.md',(past,past))
        state=self.good('status');self.assertEqual(state['blocker']['code'],'progress-stalled')
        self.assertEqual(state['notice']['agent'],'codex')
    def test_queue_failure_propagates(self):
        p=self.shell('send_prompt_to_agent() { return 2; }; queue_prompt() { return 1; }; if deliver_or_queue_prompt codex test payload - team:1:formed assignment; then exit 0; else exit 1; fi')
        self.assertNotEqual(p.returncode,0)
        self.assertNotIn('queued test',p.stdout)
    def test_queue_filesystem_failure_keeps_pending_work(self):
        queue=self.live/'queued-codex-l-probe.prompts'
        original='-\tteam:old\tassignment\tprior work\n'
        for cap,transport in [('team:new','assignment'),('workflow:new','workflow'),('handoff:new','handoff'),('peer:new','peer')]:
            for failure in ['mv() { return 1; };','live_temp_file() { return 1; };']:
                with self.subTest(cap=cap,failure=failure):
                    queue.write_text(original);(self.h/'events').write_text('')
                    p=self.shell('audit_journal() { echo event >> "$HOME/events"; }; '+failure+
                                 'if queue_prompt codex payload - '+cap+' '+transport+'; then exit 0; else exit 1; fi')
                    self.assertNotEqual(p.returncode,0,p.stdout+p.stderr)
                    self.assertEqual(queue.read_text(),original)
                    self.assertEqual((self.h/'events').read_text(),'')
                    p=self.shell('if acquire_queue_lock codex; then release_queue_lock codex; else exit 1; fi')
                    self.assertEqual(p.returncode,0,p.stderr)
        queue.unlink();queue.mkdir()
        p=self.shell('if queue_prompt codex payload - team:new assignment; then exit 0; else exit 1; fi')
        self.assertNotEqual(p.returncode,0)
        self.assertEqual(list(queue.iterdir()),[])
    def test_explicit_role_change_ignores_background_handoff_switch(self):
        self.shell('poll_team_state')
        self.good('complete',actor='codex')
        self.change('claude-code')
        p=self.shell('deliver_or_queue_prompt() { echo NOTICE-$1-$6; }; poll_team_state',
                     extra={'MERCURY_AUTO_HANDOFF':'0'})
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertIn('NOTICE-codex-assignment',p.stdout)
        self.assertIn('NOTICE-claude-code-assignment',p.stdout)
        self.assertEqual(self.good('status')['task']['status'],'complete')

    def test_role_change_before_first_poll_is_not_bootstrap(self):
        self.good('complete',actor='codex')
        self.change('claude-code')
        p=self.shell('deliver_or_queue_prompt() { echo NOTICE-$1-$6; }; poll_team_state; poll_team_state')
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertIn('NOTICE-codex-assignment',p.stdout)
        self.assertIn('NOTICE-claude-code-assignment',p.stdout)
        self.assertEqual(self.good('status')['task']['status'],'complete')

    def test_first_poll_recovers_only_missing_assignment_acknowledgements(self):
        self.change('claude-code')
        self.good('ready',actor='codex')
        p=self.shell('deliver_or_queue_prompt() { echo NOTICE-$1; }; poll_team_state')
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertNotIn('NOTICE-codex',p.stdout)
        self.assertIn('NOTICE-claude-code',p.stdout)
        self.good('ready',actor='claude-code')
        p=self.shell('deliver_or_queue_prompt() { echo NOTICE-$1; }; poll_team_state',
                     extra={'MERCURY_ASSIGNMENT_RETRY_SECONDS':'0'})
        self.assertNotIn('NOTICE',p.stdout)

    def test_returning_launch_initial_assignment_stays_quiet(self):
        self.change('claude-code')
        self.env['MERCURY_LAUNCH_ID']='l-returning'
        self.good('boot')
        p=self.shell('deliver_or_queue_prompt() { echo NOTICE; }; poll_team_state; poll_team_state')
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertNotIn('NOTICE',p.stdout)
        self.assertEqual(self.good('status')['phase'],'loading')

    def test_missing_notice_timestamp_cannot_hide_unacknowledged_change(self):
        self.shell('poll_team_state')
        self.change('claude-code')
        self.shell('deliver_or_queue_prompt() { :; }; poll_team_state')
        for agent in ['codex','claude-code']:
            (self.live/('last-team-time-'+agent)).unlink()
        p=self.shell('deliver_or_queue_prompt() { echo NOTICE-$1; }; poll_team_state')
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertIn('NOTICE-codex',p.stdout)
        self.assertIn('NOTICE-claude-code',p.stdout)

    def test_missing_assignment_ack_retries_without_resetting_task(self):
        self.shell('poll_team_state')
        self.change('claude-code')
        p=self.shell('deliver_or_queue_prompt() { echo NOTICE; }; poll_team_state')
        self.assertEqual(p.stdout.count('NOTICE'),2)
        self.good('ready',actor='claude-code')
        p=self.shell('deliver_or_queue_prompt() { echo NOTICE-$1; }; poll_team_state; poll_team_state',
                     extra={'MERCURY_ASSIGNMENT_RETRY_SECONDS':'0'})
        self.assertIn('NOTICE-codex',p.stdout);self.assertNotIn('NOTICE-claude-code',p.stdout)
        self.assertEqual(self.good('status')['task']['id'],'task-one')
        self.good('ready',actor='codex')
        p=self.shell('deliver_or_queue_prompt() { echo NOTICE; }; poll_team_state',extra={'MERCURY_ASSIGNMENT_RETRY_SECONDS':'0'})
        self.assertNotIn('NOTICE',p.stdout)
    def test_assignment_aba_invalidates_receipt(self):
        rid=self.baton();self.good('ack',rid,actor='claude-code')
        assignment=self.good('status')['assignment_id']
        original=self.team('status').get('assignment_revision')
        self.change('claude-code');self.change('codex');self.ready()
        self.assertNotEqual(self.wf('ready','--expect-assignment',assignment,actor='codex').returncode,0)
        self.assertGreater(self.team('status')['assignment_revision'],original)
        self.assertNotEqual(self.wf('received','claude-code').returncode,0)
        self.good('ack',rid,actor='claude-code')
        self.assertEqual(self.wf('received','claude-code').returncode,0)
    def test_diagnostics_name_assignment_and_task_mismatch(self):
        self.change('claude-code')
        s=self.good('status');self.assertEqual(s['blocker']['code'],'assignment-unacknowledged')
        self.assertEqual(set(s['blocker']['agents']),{'codex','claude-code'})
        self.ready();self.baton(task='wrong-task')
        self.assertEqual(self.good('status')['blocker']['code'],'task-mismatch')
        p=self.shell('baton_reconcile_tick')
        self.assertIn('task-mismatch',(self.live/'dispatch.log').read_text())
    def test_review_return_and_accept_are_durable(self):
        s=self.request();rid=s['request_id'];self.assertNotEqual(rid,hashlib.sha256(self.body.encode()).hexdigest())
        self.assertEqual(s['delivery']['stage'],'pending');self.assertEqual(s['delivery']['to'],'claude-code')
        self.assertIn('status: needs-validation',(self.c/'HANDOFF.md').read_text())
        self.good('ack',rid,actor='claude-code')
        s=self.good('progress','--expect-request',rid,'--checkpoint','notes/claude-code/checkpoint.md',actor='claude-code')
        self.assertEqual(s['delivery']['stage'],'working')
        s=self.good('return','--expect-request',rid,'--artifact','notes/claude-code/checkpoint.md','--outcome','accepted',actor='claude-code')
        returned=s['request_id'];self.assertEqual(s['delivery']['kind'],'result');self.assertEqual(s['delivery']['to'],'codex')
        self.assertIn('status: ready',(self.c/'HANDOFF.md').read_text())
        self.assertNotEqual(self.wf('ack',rid,actor='claude-code').returncode,0)
        self.assertNotEqual(self.wf('complete',actor='codex').returncode,0)
        self.good('ack',returned,actor='codex')
        s=self.good('accept','--expect-request',returned,'--artifact','notes/codex/checkpoint.md',actor='codex')
        self.assertEqual(s['delivery']['stage'],'accepted');self.assertEqual(s['task']['status'],'complete')
        self.assertEqual(s['delivery']['evidence']['review'],'notes/claude-code/checkpoint.md')
        self.assertEqual(s['delivery']['evidence']['implementation'],'notes/codex/checkpoint.md')
        self.assertEqual(s['delivery']['evidence']['disposition'],'notes/codex/checkpoint.md')
        self.assertIn('status: done',(self.c/'HANDOFF.md').read_text())
        self.assertEqual(self.good('boot')['task']['status'],'complete')
    def test_revision_result_cannot_be_accepted_as_pass(self):
        s=self.request();rid=s['request_id'];self.good('ack',rid,actor='claude-code')
        s=self.good('return','--expect-request',rid,'--artifact','notes/claude-code/checkpoint.md','--outcome','needs-revision',actor='claude-code')
        self.assertIn('status: needs-revision',(self.c/'HANDOFF.md').read_text())
        self.good('ack',s['request_id'],actor='codex')
        self.assertNotEqual(self.wf('accept','--expect-request',s['request_id'],'--artifact','notes/codex/checkpoint.md',actor='codex').returncode,0)
        self.assertEqual(self.request()['delivery']['kind'],'review')
    def test_actor_stale_and_unsafe_artifacts_refused(self):
        old=self.rid();before=(self.c/'HANDOFF.md').read_bytes()
        for actor,rid,artifact in [('claude-code',old,'notes/codex/checkpoint.md'),('codex','0'*64,'notes/codex/checkpoint.md'),('codex',old,'../../outside'),('codex',old,'missing.md')]:
            self.assertNotEqual(self.wf('review','--expect-request',rid,'--artifact',artifact,actor=actor).returncode,0)
            self.assertEqual((self.c/'HANDOFF.md').read_bytes(),before)
        (self.c/'notes/codex/link.md').symlink_to(self.c/'notes/codex/checkpoint.md')
        self.assertNotEqual(self.wf('review','--expect-request',old,'--artifact','notes/codex/link.md',actor='codex').returncode,0)
    def test_transfer_requires_checkpoint_and_released_claims(self):
        self.change('claude-code');self.ready();old=self.rid()
        self.assertNotEqual(self.wf('transfer','--expect-request',old,'--to','codex','--checkpoint','notes/claude-code/checkpoint.md',actor='claude-code').returncode,0)
        locks=self.c/'locks';locks.mkdir(exist_ok=True);lock=locks/'held.lock.md';lock.write_text('owner: codex\nclaims: [file]\n')
        self.assertNotEqual(self.wf('transfer','--expect-request',old,'--to','claude-code','--checkpoint','notes/codex/checkpoint.md',actor='codex').returncode,0)
        lock.unlink()
        s=self.good('transfer','--expect-request',old,'--to','claude-code','--checkpoint','notes/codex/checkpoint.md',actor='codex')
        self.assertEqual(s['delivery']['to'],'claude-code');self.assertEqual(s['delivery']['kind'],'transfer')
        self.assertEqual(s['task']['id'],'task-one');self.assertIn('status: ready',(self.c/'HANDOFF.md').read_text())
    def test_receipt_stall_is_visible_without_recovery_wakes(self):
        s=self.request();rid=s['request_id'];self.good('ack',rid,actor='claude-code')
        # Advance the persisted clock without delaying the test or adding production test hooks.
        path=self.c/'state/workflow.json';state=json.loads(path.read_text());state['delivery']['progress_at']=int(time.time())-7200;path.write_text(json.dumps(state))
        s=self.good('status');self.assertEqual(s['blocker']['code'],'progress-stalled')
        p=self.shell('deliver_or_queue_prompt() { echo RECOVERY; }; workflow_tick; workflow_tick; workflow_tick; workflow_tick',extra={'MERCURY_WORKFLOW_RECOVERY_RETRY_SECONDS':'0'})
        self.assertEqual(p.stdout.count('RECOVERY'),0)
        self.good('progress','--expect-request',rid,'--checkpoint','notes/claude-code/checkpoint.md',actor='claude-code')
        self.assertNotEqual((self.good('status').get('blocker') or {}).get('code'),'progress-stalled')
    def test_unchanged_checkpoint_does_not_fabricate_progress(self):
        s=self.request();rid=s['request_id'];self.good('ack',rid,actor='claude-code')
        self.good('progress','--expect-request',rid,'--checkpoint','notes/claude-code/checkpoint.md',actor='claude-code')
        path=self.c/'state/workflow.json';state=json.loads(path.read_text());state['delivery']['progress_at']=int(time.time())-7200;path.write_text(json.dumps(state))
        self.good('progress','--expect-request',rid,'--checkpoint','notes/claude-code/checkpoint.md',actor='claude-code')
        self.assertEqual(self.good('status')['blocker']['code'],'progress-stalled')
        (self.c/'notes/claude-code/checkpoint.md').write_text('New completed check and next action.\n')
        self.good('progress','--expect-request',rid,'--checkpoint','notes/claude-code/checkpoint.md',actor='claude-code')
        self.assertIsNone(self.good('status')['blocker'])
    def test_projection_recovery_and_conflict_preserve_external_handoff(self):
        s=self.request();path=self.c/'state/workflow.json';state=json.loads(path.read_text())
        after=(self.c/'HANDOFF.md').read_text();before=self.body
        # Replay the actual persisted write-ahead shape at the publication boundary.
        state['projection']={'before':hashlib.sha256(before.encode()).hexdigest(),'body':after,'after':hashlib.sha256(after.encode()).hexdigest()}
        path.write_text(json.dumps(state));(self.c/'HANDOFF.md').write_text(before)
        self.assertEqual(self.good('status')['blocker']['code'],'handoff-publication-pending')
        self.good('sync');self.assertEqual((self.c/'HANDOFF.md').read_text(),after)
        state=json.loads(path.read_text());state['projection']={'before':hashlib.sha256(before.encode()).hexdigest(),'body':after,'after':hashlib.sha256(after.encode()).hexdigest()};path.write_text(json.dumps(state))
        (self.c/'HANDOFF.md').write_text('external change\n')
        self.assertNotEqual(self.wf('sync').returncode,0)
        self.assertEqual((self.c/'HANDOFF.md').read_text(),'external change\n')
        self.assertEqual(self.good('status')['blocker']['code'],'handoff-conflict')
    def test_legacy_done_is_visible_and_never_restarted(self):
        self.baton('done','codex')
        s=self.good('status');self.assertEqual(s['blocker']['code'],'task-completion-unrecorded')
        p=self.shell('deliver_or_queue_prompt() { echo BAD; }; workflow_tick; baton_reconcile_tick')
        self.assertNotIn('BAD',p.stdout)
    def test_initial_loading_stays_quiet(self):
        self.env['MERCURY_LAUNCH_ID']='l-two';self.good('boot')
        p=self.shell('deliver_or_queue_prompt() { echo UNWANTED; }; poll_team_state; poll_team_state; workflow_tick')
        self.assertNotIn('UNWANTED',p.stdout)
    def test_return_retry_is_idempotent(self):
        s=self.request();rid=s['request_id'];self.good('ack',rid,actor='claude-code')
        args=('return','--expect-request',rid,'--artifact','notes/claude-code/checkpoint.md','--outcome','accepted')
        first=self.good(*args,actor='claude-code');again=self.good(*args,actor='claude-code')
        self.assertEqual(first['request_id'],again['request_id']);self.assertEqual(first['sequence'],again['sequence'])
    def test_standby_can_acknowledge_and_transfer_checkpoint_to_solo(self):
        rev=self.team('status')['revision']
        self.team('mode','claude-code','--expect-revision',str(rev),'--operator-request','Claude works alone.')
        self.ready()
        self.assertEqual(self.wf('oriented','codex').returncode,0)
        s=self.good('transfer','--expect-request',self.rid(),'--to','claude-code','--checkpoint','notes/codex/checkpoint.md',actor='codex')
        self.assertEqual(s['notice']['kind'],'ownership')
        self.good('ack',s['request_id'],actor='claude-code')
        s=self.good('accept','--expect-request',s['request_id'],'--artifact','notes/claude-code/checkpoint.md',actor='claude-code')
        self.assertEqual(s['task']['status'],'complete');self.assertEqual(s['delivery']['outcome'],'single-agent')
    def test_legacy_in_progress_can_report_checkpoint_and_stall(self):
        rid=self.baton();self.good('ack',rid,actor='claude-code')
        rid=self.baton('in-progress','claude-code')
        self.good('progress','--expect-request',rid,'--checkpoint','notes/claude-code/checkpoint.md',actor='claude-code')
        path=self.c/'state/workflow.json';state=json.loads(path.read_text());state['delivery']['progress_at']=int(time.time())-7200;path.write_text(json.dumps(state))
        self.assertEqual(self.good('status')['blocker']['code'],'progress-stalled')
    def test_dashboard_reports_shared_workflow_reason(self):
        self.change('claude-code')
        p=self.run_cmd('perl',str(SRC/'packaging/panel-state.pl'),str(self.c),'probe','fake','','',str(self.live),'l-probe')
        self.assertEqual(p.returncode,0,p.stderr)
        panel=json.loads(p.stdout);self.assertEqual(panel['delivery']['label'],'ASSIGNMENT PENDING')
        self.assertIn('codex',panel['delivery']['detail'])
    def test_coordinator_boot_does_not_forget_pending_review(self):
        s=self.request();rid=s['request_id'];self.good('boot')
        self.assertEqual(self.good('status')['request_id'],rid)
        self.assertEqual(self.good('status')['delivery']['stage'],'pending')
        self.assertNotEqual(self.wf('return','--expect-request',rid,'--artifact','notes/claude-code/checkpoint.md','--outcome','accepted',actor='codex').returncode,0)

if __name__=='__main__': unittest.main(verbosity=2)
