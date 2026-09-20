# codex — 2026-09-20 — protocol_version: 1: all writes confined to a disposable home.
from pathlib import Path
import os, sys, subprocess, tempfile, shutil, hashlib

source, shell = Path(sys.argv[1]), sys.argv[2]
passed = failed = 0
def check(name, value, detail=''):
    global passed, failed
    print(('PASS ' if value else 'FAIL ')+name, flush=True)
    if value: passed += 1
    else: failed += 1; print(detail[-3000:])
def snap(root):
    return {str(p.relative_to(root)): (p.lstat().st_mode, os.readlink(p) if p.is_symlink() else hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else 'dir')
            for p in root.rglob('*')}
def write(p, data, mode=0o755):
    p.parent.mkdir(parents=True, exist_ok=True); p.write_text(data); p.chmod(mode)

if not (source/'bin/mercury-upgrade').is_file():
    check('portable-helper-shipped',False,'missing bin/mercury-upgrade')
    sys.exit(1)

with tempfile.TemporaryDirectory(prefix='mercury-manual-upgrade-') as temp:
    w=Path(temp); app=w/'app'; home=w/'user'; root=home/'.mercury'; prefix=home/'.local/share/mercury'
    root.mkdir(parents=True); (app/'bin').mkdir(parents=True)
    for n in ('mercury-upgrade', 'mercury-install-state.sh'):
        if (source/'bin'/n).exists(): shutil.copy2(source/'bin'/n, app/'bin'/n)
    write(root/'notes/context', 'keep my project work\n',0o640)
    write(root/'PROTOCOL_VERSION','1\n',0o644); write(root/'STARTUP.md','legacy\n',0o644)
    mode=home/'fixture-mode'
    shims=w/'shims'; shims.mkdir()
    write(shims/'tmux', '#!/bin/sh\necho "no server running" >&2\nexit 1\n')
    # These boundary doubles expose control-flow faults; genuine installer/migrator coverage is
    # exercised separately against the built export, never replaced by these doubles in production.
    write(app/'bin/mercury-migrate', '''#!/bin/bash
set -eu
mode=$(cat "$HOME/fixture-mode" 2>/dev/null || true)
if [ "${2:-}" = --dry-run ]; then
 [ "$mode" != partial ] || { echo 'partial migration journal; rollback first' >&2; exit 2; }
 echo 'SIZE total copy_input_file_bytes=0 copy_input_objects=0 moved_objects=0'
 [ ! -f "$MERCURY_HOME/.mercury-home" ] || echo 'NOTHING to migrate'
 echo 'MIGRATE_DRY_RUN PASS writes=0'; exit
fi
[ "${2:-}" = --confirm ] || exit 2
echo migrate >> "$HOME/calls"
[ "$mode" != migration-fail ] || { mkdir -p "$MERCURY_HOME/.migrate/partial"; exit 73; }
mkdir -p "$MERCURY_HOME/projects/mercury"
if [ -d "$MERCURY_HOME/notes" ]; then mv "$MERCURY_HOME/notes" "$MERCURY_HOME/projects/mercury/"; fi
echo 'layout: 2' > "$MERCURY_HOME/.mercury-home"
echo 'MIGRATE PASS'
''')
    write(app/'bin/mercury-package', '''#!/bin/bash
[ "$1" = compare ] || exit 2
if [ "$(cat "$HOME/fixture-mode" 2>/dev/null || true)" = switch-current ]; then
 n=$(cat "$HOME/compare-count" 2>/dev/null || echo 0); n=$((n+1)); echo "$n" > "$HOME/compare-count"
 if [ "$n" = 2 ]; then
  prefix="$HOME/.local/share/mercury"; cp -R "$prefix/versions/new" "$prefix/versions/other"
  rm "$prefix/current"; ln -s "$prefix/versions/other" "$prefix/current"
 fi
fi
if [ -f "$HOME/.local/share/mercury/current/matching" ]; then echo 'COMPARE result=same'; exit 0; fi
echo 'COMPARE result=different'; exit 1
''')
    write(app/'bin/mercury', '''#!/bin/bash
echo doctor >> "$HOME/calls"
[ "$(cat "$HOME/fixture-mode" 2>/dev/null || true)" != doctor-fail ] || exit 74
echo 'SUMMARY doctor pass=1 warn=0 fail=0'
''')
    write(app/'install.sh', '''#!/bin/bash
set -eu
src=$(cd "$(dirname "$0")" && pwd)
case " $* " in *' --dry-run '*) echo 'INSTALL_DRY_RUN PASS'; exit;; esac
echo install >> "$HOME/calls"
mode=$(cat "$HOME/fixture-mode" 2>/dev/null || true)
[ "$mode" != install-fail ] || exit 75
prefix="$HOME/.local/share/mercury"
if [ "$mode" = deferred ]; then echo pending > "$prefix/pending"; echo 'INSTALL PASS'; exit; fi
mkdir -p "$prefix/versions/new/bin"
cp "$src/bin/mercury" "$src/bin/mercury-migrate" "$prefix/versions/new/bin/"
touch "$prefix/versions/new/matching"
rm -f "$prefix/current"; ln -s "$prefix/versions/new" "$prefix/current"
echo 'INSTALL PASS'
''')
    env=dict(HOME=str(home),USER='fixture',PATH=str(shims)+':/usr/bin:/bin',LANG='C',MERCURY_TELEMETRY_DISABLE='1')
    def run(*args, extra=None):
        p=subprocess.run([shell,str(app/'bin/mercury-upgrade'),*args],env=dict(env,**(extra or {})),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        return p.returncode,p.stdout
    before=snap(home); rc,out=run('--dry-run')
    check('dry-run-zero-writes',rc==0 and snap(home)==before and 'UPGRADE_DRY_RUN PASS' in out,out)
    rc,out=run('--unknown'); check('unknown-argument-zero-writes',rc!=0 and snap(home)==before,out)
    rc,out=run(extra={'MERCURY_AGENT':'codex'}); check('active-agent-zero-writes',rc!=0 and snap(home)==before,out)
    # A live coordinator in a v2 project must be caught even though rows-only migration is a no-op.
    pid=root/'projects/project-a/state/live/mercury-live.pid'; write(pid,str(os.getpid())+'\n',0o600)
    before=snap(home); rc,out=run(); check('live-project-refused-before-install',rc!=0 and snap(home)==before,out)
    shutil.rmtree(root/'projects')
    write(mode,'partial',0o600); before=snap(home); rc,out=run()
    check('partial-migration-zero-writes',rc!=0 and snap(home)==before,out)
    mode.unlink()
    prefix.mkdir(parents=True,exist_ok=True);write(prefix/'pending','foreign intent\n',0o600)
    before=snap(home);rc,out=run();check('pending-update-preserved',rc!=0 and snap(home)==before,out);(prefix/'pending').unlink()
    write(mode,'install-fail',0o600);rc,out=run()
    check('failed-install-never-migrates',rc!=0 and (root/'notes/context').read_text()=='keep my project work\n' and (home/'calls').read_text().splitlines()==['install'],out)
    (home/'calls').unlink();write(mode,'deferred',0o600);rc,out=run()
    check('late-live-defer-never-migrates',rc!=0 and (root/'notes/context').exists() and (home/'calls').read_text().splitlines()==['install'],out)
    (prefix/'pending').unlink();(home/'calls').unlink();mode.unlink()
    rc,out=run();check('install-then-migrate-then-doctor',rc==0 and (home/'calls').read_text().splitlines()==['install','migrate','doctor'] and 'UPGRADE COMPLETE' in out,out)
    check('context-retained', (root/'projects/mercury/notes/context').read_text()=='keep my project work\n' and (root/'projects/mercury/notes/context').stat().st_mode&0o777==0o640)
    before=snap(root);(home/'calls').unlink();rc,out=run()
    check('rerun-skips-install-and-migration',rc==0 and snap(root)==before and (home/'calls').read_text().splitlines()==['doctor'],out)
    recovery=list(prefix.glob('upgrade-*/RECOVERY.txt'))
    check('recovery-kept-outside-projects',bool(recovery) and all('rollback' in p.read_text() for p in recovery))
    write(mode,'switch-current',0o600);(home/'calls').unlink();before=snap(root);rc,out=run()
    check('concurrent-activation-refused',rc!=0 and 'UPGRADE COMPLETE' not in out and snap(root)==before and not (home/'calls').exists(),out)
    (prefix/'current').unlink();os.symlink(prefix/'versions/new',prefix/'current')
    write(mode,'doctor-fail',0o600);rc,out=run();check('doctor-failure-not-success',rc!=0 and 'UPGRADE COMPLETE' not in out,out)
print(f'{passed} passed, {failed} failed')
sys.exit(bool(failed))
