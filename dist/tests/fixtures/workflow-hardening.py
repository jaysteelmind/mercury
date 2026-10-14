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
    def shell(self,body,extra=None):
        return self.run_cmd('/bin/bash','-c','. "$1"; LIVE_SELF_DIR="$2"; HANDOFF_STABLE_SECONDS=0; '+body,
                            'test',str(self.functions),str(SRC/'bin'),extra=extra)
    def request(self):
        return self.good('review','--expect-request',self.rid(),'--artifact','notes/codex/checkpoint.md',actor='codex')
    def test_idle_banners_and_operator_drafts(self):
        screens=[('❯\u00a0\n? for shortcuts\n',True),
                 ('❯\u00a0\n───\n  ⏵⏵ bypass permissions on\n  ✔ Update installed · Restart to update\n  new task? /clear to save 254.1k tokens\n',True),
                 ('❯ keep my draft\n✔ Update installed · Restart to update\n',False),
                 ('❯\n  second line of my draft\n',False),
                 ('❯\nUnrecognized permission approval dialog\n',False),
                 ('❯\nWorking (5s · esc to interrupt)\n',False)]
        for screen,allowed in screens:
            with self.subTest(screen=screen):
                (self.h/'screen').write_text(screen)
                p=self.shell('pane_accepts_input() { return 0; }; tmux() { cat "$HOME/screen"; }; pane_ready_for_auto_input "%fake" claude-code handoff')
                self.assertEqual(p.returncode==0,allowed,p.stdout+p.stderr)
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
    def test_receipt_stall_is_visible_and_recovery_bounded(self):
        s=self.request();rid=s['request_id'];self.good('ack',rid,actor='claude-code')
        # Advance the persisted clock without delaying the test or adding production test hooks.
        path=self.c/'state/workflow.json';state=json.loads(path.read_text());state['delivery']['progress_at']=int(time.time())-7200;path.write_text(json.dumps(state))
        s=self.good('status');self.assertEqual(s['blocker']['code'],'progress-stalled')
        p=self.shell('deliver_or_queue_prompt() { echo RECOVERY; }; workflow_tick; workflow_tick; workflow_tick; workflow_tick',extra={'MERCURY_WORKFLOW_RECOVERY_RETRY_SECONDS':'0'})
        self.assertEqual(p.stdout.count('RECOVERY'),3)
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
