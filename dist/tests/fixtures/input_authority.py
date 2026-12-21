"""Canonical ordinary-request records for isolated native-input fixtures."""
import hashlib
import json

def authority_fixture(collab, launch='l-one', route='handoff'):
    sha = lambda value: hashlib.sha256(value.encode()).hexdigest()
    roster = dict(schema=1, roster_revision=1,
        seats=dict(left=dict(participant='claude-code', kind='claude', incarnation=1),
                   right=dict(participant='codex', kind='codex', incarnation=1)),
        known=[dict(participant='claude-code', kind='claude'), dict(participant='codex', kind='codex')],
        next_incarnation=dict(left=2, right=2), receipts=[], launch_id=launch, launches=[launch],
        binding=dict(mode='strict', since_launch=launch, since_roster_revision=1))
    team = dict(protocol_version=1, project_id='fixture', revision=2, phase='formed', lead='codex',
        reviewer='claude-code', work_mode='dual', active_agent='unassigned', mode_revision=0,
        assignment_revision=2, first_job='', submissions={}, scores={}, history=[], roster=roster)
    if route == 'workflow-ownership': team.update(work_mode='single', active_agent='codex', mode_revision=2)
    if route == 'competition': team.update(phase='submissions', lead='unassigned', reviewer='unassigned')
    assignment = sha('|'.join(str(team[k]) for k in ['work_mode','active_agent','lead','reviewer','mode_revision','assignment_revision']))
    kind = 'transfer' if route == 'workflow-ownership' else 'review'
    status = 'in-progress' if route == 'workflow-continue' else 'ready'
    handoff = f'protocol_version: 1\ntask_id: task-1\nfrom: claude-code\nto: codex\nstatus: {status}\nhandoff_kind: {kind}\nhandoff_sequence: 1\n'
    workflow = dict(protocol_version=1, project_id='fixture', revision=5, sequence=1, launch=launch,
        ready={'claude-code': assignment, 'codex': assignment}, receipts={}, receipt_assignments={},
        asked=1, continued=1, standing_lead='codex',
        task=dict(id='task-1', author='codex', request='fixture task', launch=launch, status='active', resume_policy='ask'))
    if route in ['handoff','workflow-ownership']:
        workflow['delivery'] = dict(id=sha(handoff), kind=kind, stage='pending', to='codex',
            **{'from':'claude-code'}, assignment=assignment, progress_at=1)
        if kind == 'review': workflow['delivery'].update(implementer='claude-code', return_to='claude-code')
    if route == 'assignment': workflow['ready'].pop('codex'); workflow['task'] = None
    if route == 'workflow-ask': workflow.update(task=None, asked=0)
    if route == 'workflow-continue': workflow['continued'] = 0
    identities = {'handoff': dict(task_id='task-1', request_sha256=sha(handoff), delivery_kind='review', sequence=1),
        'workflow-ownership': dict(revision=5, request_sha256=sha(handoff)), 'workflow-ask': dict(revision=5),
        'workflow-continue': dict(revision=5), 'assignment': {}, 'competition': dict(revision=2, phase='submissions')}
    for name, value in [('team',team), ('workflow',workflow)]:
        (collab/'state'/f'{name}.json').write_text(json.dumps(value))
    (collab/'HANDOFF.md').write_text(handoff)
    (collab/'project.md').write_text(f'protocol_version: 1\nrecord: project\nproject_id: fixture\nstate: ready\nrepo_dir: {collab}\n\n# Fixture\n')
    return dict(schema=2, route=route, assignment=assignment, identity=identities[route])
