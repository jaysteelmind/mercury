"""Run the production gate against deterministic Darwin ps and lsof transcripts."""
import os, subprocess, sys, tempfile
from pathlib import Path
src = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(prefix='activation-mac-') as tmp:
    root = Path(tmp)
    gate = root/'activation.pl'
    text = (src/'packaging/activation.pl').read_text()
    # No platform override is exposed by the installed launcher.
    text = text.replace("$^O eq 'darwin'", '1').replace("'/bin/ps'", "'ps'").replace("'/usr/sbin/lsof'", "'lsof'")
    gate.write_text(text.replace("'/proc'", "'/nonexistent-proc'"))
    (root/'roster.pl').symlink_to(src/'packaging/roster.pl')
    old = root/'Old Mercury'
    for name in ('bin/mercury', 'bin/mercury-live', 'bin/mercury-audit', 'packaging/audit/collect.pl'):
        script = old/name
        script.parent.mkdir(parents=True, exist_ok=True)
        script.touch()
    collab = root/'Selected Project'
    other = root/'other'
    other.mkdir()
    inst = collab/'state/live/instance.md'
    inst.parent.mkdir(parents=True)
    ps = root/'ps'
    ps.write_text('''#!/bin/sh
case "$*" in
  "-Aww -o uid=,pid=,state=,command=")
    case "$FAIL" in missing) exit 1;; empty) exit 0;; bad) echo unreadable;; esac
    printf ' %s %s S perl activation.pl gate\\n' "$MYUID" "$PPID"
    printf ' %s 456 S %s\\n' "$OWNER" "$COMMAND"
    [ "$FAIL" != partial ] ;;
  "-wwE -p 456 -o command=") printf '%s %s\\n' "$COMMAND" "$DETAIL" ;;
  "-o lstart= -p 456") echo 'Sat Dec 26 12:00:00 2026' ;;
  *) exit 1 ;;
esac
''')
    lsof = root/'lsof'
    lsof.write_text('#!/bin/sh\n[ -n "$WD" ] || exit 1\nprintf "p456\\nfcwd\\nn%s\\n" "$WD"\n')
    for f in (ps,lsof): f.chmod(0o755)
    def case(label, command='sleep 100', refused=False, detail='', owner=os.getuid(), wd='', fail='', meta=''):
        if meta: inst.write_text(meta)
        elif inst.exists(): inst.unlink()
        env=dict(PATH=tmp+':/usr/bin:/bin',MYUID=str(os.getuid()),OWNER=str(owner),COMMAND=command,
                 DETAIL=detail+' SECRET=never-print-this',WD=str(wd),FAIL=fail)
        r=subprocess.run(['perl',str(gate),'gate',str(src),str(collab)],env=env,text=True,capture_output=True,timeout=6)
        assert r.returncode==(2 if refused else 0) and 'never-print-this' not in r.stderr,(label,r.returncode,r.stderr)
        print('PASS macOS',label)
    case('no proc filesystem')
    case('current launcher',f'bash {src}/bin/mercury')
    live=f'/bin/bash {old}/bin/mercury-live run'
    case('older coordinator',live,True,f'MERCURY_COLLAB={collab}')
    case('unknown project',live,True)
    case('different project',live,False,f'MERCURY_COLLAB={other}')
    case('other account',live,owner=os.getuid()+1)
    case('relative script','bash bin/mercury-live run',True,wd=old)
    case('relative unknown cwd','bash bin/mercury-live run',True)
    case('relative script spaces','bash Old Mercury/bin/mercury-live run',True,wd=root)
    case('relative spaced unresolvable','bash Old Mercury/bin/mercury-live run',True)
    spaced = root/'Old  Mercury'
    spaced.symlink_to(old)
    case('repeated spaces',f'bash {spaced}/bin/mercury-live run',True)
    case('versioned perl',f'/usr/bin/perl5.34 {old}/packaging/audit/collect.pl --project {collab}',True)
    case('hidden environment',live,True,detail='unavailable')
    case('live directory',live,False,detail=f'MERCURY_LIVE_DIR={other}/state/live')
    case('data only',f'echo {old}/bin/mercury-live')
    case('shell code',f'bash -c echo {old}/bin/mercury-live')
    case('older collector',f'perl {old}/packaging/audit/collect.pl --project {collab}',True)
    case('other collector',f'perl {old}/packaging/audit/collect.pl --project {other} --observe-only')
    case('all projects',f'bash {old}/bin/mercury-audit collect',True)
    for fail in ('empty','missing','bad','partial'): case(fail+' ps',refused=True,fail=fail)
    meta=f'pid: 456\nstart: Sat Dec 26 12:00:00 2026\napp: {old}/bin\n'
    case('live older metadata',refused=True,meta=meta)
    case('dead metadata',meta=meta.replace('456','12345'))
    case('reused pid',meta=meta.replace('2026','2025'))
