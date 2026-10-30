# 2026-09-20 — protocol_version: 1
from pathlib import Path
import os
import subprocess
import sys
import tempfile

source, shell = Path(sys.argv[1]).resolve(), sys.argv[2]
passed = failed = 0

def check(name, ok, detail=''):
    global passed, failed
    print(('PASS ' if ok else 'FAIL ') + name)
    if ok:
        passed += 1
    else:
        failed += 1
        print(detail[-2000:])

with tempfile.TemporaryDirectory(prefix='mercury-memory-scope-') as tmp:
    h = Path(tmp)
    root = h / 'home with spaces'
    collab = root / 'projects/mercury'
    facts = collab / 'memory/facts'
    facts.mkdir(parents=True)
    (facts / 'camera-map.md').write_text('protocol_version: 1\nid: camera-map\nauthor: jaiharness\ndate: 2026-09-20\ntype: decision\ntask_id: preserved\ndescription: camco preservation mapping\n\nDo not lose the camera mapping.\n')
    (root / '.mercury-home').write_text('protocol_version: 1\nlayout: 2\n')
    (root / 'memory').mkdir()
    (root / 'memory/INDEX.jaiharness.md').write_text('No facts yet.\n')
    env = dict(HOME=str(h), PATH='/usr/bin:/bin', MERCURY_HOME=str(root), MERCURY_COLLAB=str(root))
    def run(*args, scope=None, unbound=False):
        e = env.copy()
        if scope is not None:
            e['MERCURY_COLLAB'] = str(scope)
        if unbound:
            e.pop('MERCURY_COLLAB')
        return subprocess.run([shell, str(source / 'bin/mercury-memory'), *args], env=e, text=True, capture_output=True)
    for verb in [('recall', 'camco'), ('recall', '--packet', 'camco'), ('index',), ('verify',), ('prune-state',)]:
        p = run(*verb)
        check('root-refuses-' + '-'.join(verb), p.returncode != 0 and str(collab) in p.stderr and 'MERCURY_COLLAB' in p.stderr and 'No matches.' not in p.stdout, p.stdout+p.stderr)
    check('root-no-generated-state', not (root/'state').exists() and not (root/'memory/ACTIVE.md').exists())
    p = run('recall', 'camco', unbound=True)
    check('home-only-root-refuses', p.returncode != 0 and str(collab) in p.stderr, p.stdout+p.stderr)
    alias = h/'root-alias'
    alias.symlink_to(root, target_is_directory=True)
    p = run('recall', 'camco', scope=alias)
    check('root-alias-refuses', p.returncode != 0 and 'MERCURY_COLLAB' in p.stderr, p.stdout+p.stderr)
    p = run('recall', 'camco', scope=collab)
    check('explicit-migrated-scope-finds-fact', p.returncode == 0 and 'id=camera-map' in p.stdout and f'collab: {collab}' in p.stdout, p.stdout+p.stderr)
    p = run('recall', 'camco', scope=h/'missing')
    check('missing-scope-refuses', p.returncode != 0 and 'No matches.' not in p.stdout, p.stdout+p.stderr)
    legacy = h/'legacy'
    (legacy/'memory').mkdir(parents=True)
    p = run('recall', 'absent', scope=legacy)
    check('real-empty-legacy-scope-explicit', p.returncode == 0 and 'No matches.' in p.stdout and f'collab: {legacy}' in p.stdout, p.stdout+p.stderr)
    p = run('recall', '--packet', 'camco', scope=collab)
    packets = list((collab/'state/recall').glob('*.md'))
    check('packet-states-actual-search-scope', p.returncode == 0 and len(packets) == 1 and f'collab: {collab}' in packets[0].read_text(), p.stdout+p.stderr)
print(f'{passed} passed, {failed} failed')
sys.exit(bool(failed))
