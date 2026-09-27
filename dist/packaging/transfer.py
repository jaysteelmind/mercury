#!/usr/bin/env python3
"""Project transfer protocol v1. Project data never uses the application export manifest."""
import argparse
import base64
import contextlib
import ctypes
import fcntl
import getpass
import hashlib
import io
import ipaddress
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import shutil
import socket
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
from urllib.parse import urlsplit

APP = Path(__file__).resolve().parent.parent
FORMAT = 'mercury-project-v1'
GROUP, PORT = '239.255.77.77', 49733
MAX_MANIFEST = 32 * 1024 * 1024
if sys.version_info < (3, 9):
    sys.exit('mercury transfer: Python 3.9 or newer is required')

class TransferError(Exception):
    pass

def fail(message):
    raise TransferError(message)

def clean(value, limit=4096):
    return isinstance(value, str) and 0 < len(value) <= limit and not any(ord(x)<32 or ord(x)==127 for x in value)

def project_id(value):
    if not isinstance(value,str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,39}',value) or value=='mercury':
        fail('select a user project id (the Mercury application travels through mercury update)')
    return value

def dumps(value):
    return json.dumps(value,ensure_ascii=True,sort_keys=True,indent=2)+'\n'

def output(value):
    print(dumps(value),end='')

def command(args, *, env=None, timeout=30, check=True, input=None):
    p=subprocess.run([str(x) for x in args],env=env,text=True,input=input,capture_output=True,timeout=timeout)
    if check and p.returncode:
        fail((p.stderr or p.stdout or 'command failed').strip())
    return p

def env_for(home, collab=None):
    env={k:v for k,v in os.environ.items() if not k.startswith('MERCURY_')}
    env.update(MERCURY_HOME=str(home),MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_FORENSICS='0',MERCURY_TELEMETRY_DISABLE='1')
    if collab:env.update(MERCURY_COLLAB=str(collab),MERCURY_PROJECT_ID=collab.name)
    return env

def validate_record(home, collab, id, missing=False):
    command(['bash','-c','. "$1/bin/mercury-resolve.sh"; mercury_project_validate "$2" "$3" "$4" "$5"',
             'transfer',APP,collab,id,home,'allow-missing-repo' if missing else ''])

def record(path):
    if path.is_symlink() or not path.is_file():fail('missing or linked project record: '+str(path))
    text=path.read_text();header=text.split('\n\n',1)[0];fields={}
    for line in header.splitlines():
        if ': ' not in line:fail('invalid project record')
        key,value=line.split(': ',1)
        if key in fields:fail('duplicate project record field')
        fields[key]=value
    return fields,text

def repo_path(home, value):
    if value.startswith('$HOME/'):value=str(Path.home()/value[6:])
    elif value.startswith('~/'):value=str(Path.home()/value[2:])
    elif value.startswith('$MERCURY_HOME'):value=str(home)+value[len('$MERCURY_HOME'):]
    p=Path(value)
    if not p.is_absolute():fail('repository needs an absolute or home-relative path')
    return p.resolve()

def get_project(home,id):
    project_id(id);collab=home/'projects'/id
    validate_record(home,collab,id)
    fields,text=record(collab/'project.md');repo=repo_path(home,fields['repo_dir'])
    if not repo.is_dir() or repo==home or home in repo.parents or repo in home.parents:
        fail('project repository must be separate from the Mercury home')
    return collab,repo,fields,text

def private_dir(path):
    if path.is_symlink():fail('linked private transfer directory: '+str(path))
    path.mkdir(mode=0o700,parents=True,exist_ok=True)
    if path.stat().st_uid!=os.getuid():fail('transfer directory is owned by another user')
    os.chmod(path,0o700)
    return path

def atomic_json(path, value):
    fd,tmp=tempfile.mkstemp(prefix='.write-',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as f:f.write(dumps(value));f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
        sync_dir(path.parent)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def sync_dir(path):
    fd=os.open(path,os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)

@contextlib.contextmanager
def locked(path, timeout=15):
    fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):fail('unsafe transfer lock')
        end=time.monotonic()+timeout
        while True:
            try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);break
            except BlockingIOError:
                if time.monotonic()>=end:fail('another Mercury operation is running; retry when it finishes')
                time.sleep(.1)
        yield
    finally:os.close(fd)

def instance(home, create=False):
    path=home/'.transfer/instance.json'
    if path.exists():
        if path.is_symlink():fail('linked instance identity')
        value=json.loads(path.read_text())['id']
        if not re.fullmatch('[a-f0-9]{32}',value):fail('invalid Mercury instance identity')
        return value
    if not create:return None
    private_dir(path.parent)
    with locked(path.parent/'instance.lock'):
        if path.exists():return instance(home)
        value=uuid.uuid4().hex;atomic_json(path,{'id':value});return value

def tmux_sessions(home):
    p=command(['tmux','list-sessions','-F','#{session_name}'],check=False)
    if p.returncode:return []
    result=[]
    for name in p.stdout.splitlines():
        q=command(['tmux','show-environment','-t','='+name],check=False)
        if q.returncode:continue
        e=dict(x.split('=',1) for x in q.stdout.splitlines() if '=' in x and not x.startswith('-'))
        c=e.get('MERCURY_COLLAB','')
        if c and Path(c).parent.resolve()==(home/'projects').resolve():result.append((name,e))
    return result

def related_projects(home, repo):
    result=[]
    for d in sorted((home/'projects').iterdir()):
        if d.is_symlink() or not (d/'project.md').is_file():continue
        f,_=record(d/'project.md')
        if f.get('repo_dir') and repo_path(home,f['repo_dir'])==repo:result.append(d)
    return result

def ensure_idle(home, repo):
    related=related_projects(home,repo);paths={str(c) for c in related}
    if any(e.get('MERCURY_COLLAB') in paths for _,e in tmux_sessions(home)):
        fail('project has a live session; use --checkpoint to save and close its writers first')
    for c in related:
        for file in (c/'state/live/mercury-live.pid',c/'state/live/launch.claim/claim'):
            if not file.is_file():continue
            raw=file.read_text();m=re.search(r'^(?:pid: )?(\d+)$',raw,re.M)
            if m:
                try:os.kill(int(m[1]),0)
                except ProcessLookupError:continue
                except PermissionError:pass
                fail('project has an active coordinator or launch: '+c.name)


def checkpoint(home, repo):
    related={str(c) for c in related_projects(home,repo)}
    for name,e in tmux_sessions(home):
        if e.get('MERCURY_COLLAB') not in related:continue
        c=Path(e['MERCURY_COLLAB']);id=c.name
        current_app=Path(e.get('MERCURY_APP',''))
        if not current_app.is_absolute() or not (current_app/'bin/mercury-shutdown').is_file():fail('source session has no supported checkpoint helper')
        sock=command(['tmux','display-message','-p','-t','='+name,'#{socket_path}']).stdout.strip()
        env=env_for(home,c);env['TMUX']=sock+',0,0'
        for key in ('MERCURY_LAUNCH_ID','MERCURY_APP'):env[key]=e.get(key,'')
        panes={}
        session_id=command(['tmux','display-message','-p','-t','='+name,'#{session_id}']).stdout.strip()
        for agent in ('claude-code','codex'):
            option='@mercury_'+('claude' if agent=='claude-code' else 'codex')+'_pane'
            pane=command(['tmux','show-options','-qv','-t',session_id,option]).stdout.strip()
            if not re.fullmatch(r'%[0-9]+',pane):fail('source session predates transfer pane bindings; restart it after updating Mercury')
            panes[agent]=pane
        result=command([current_app/'bin/mercury-shutdown' ,'start',c,id,name,panes['claude-code'],panes['codex'],c/'state/live',e.get('MERCURY_LAUNCH_ID','')],env=env)
        request=json.loads(result.stdout)['request_id'];deadline=time.monotonic()+200
        print('Saving and closing source project '+id+' before transfer...',file=sys.stderr,flush=True)
        while True:
            s=json.loads(command([current_app/'bin/mercury-shutdown','status',c,id,request],env=env).stdout)
            if s['phase']=='complete':break
            if s['phase'] in ('failed','cancelled') or time.monotonic()>deadline:
                fail('source checkpoint did not finish; project retained: '+s.get('message','timeout'))
            time.sleep(1)
    ensure_idle(home,repo)


def xattrs(path):
    if not hasattr(os,'listxattr'):return {}
    try:return {k:base64.b64encode(os.getxattr(path,k,follow_symlinks=False)).decode() for k in os.listxattr(path,follow_symlinks=False)}
    except OSError as e:fail('cannot preserve extended attributes for '+str(path)+': '+str(e))

def sha_file(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()

def inventory(roots,hash_files=True):
    entries={};inodes={}
    for prefix,root in roots.items():
        def walk(path,name):
            if name=='collab/state/live' or name.startswith('collab/state/live/'):return
            st=path.lstat();mode=stat.S_IMODE(st.st_mode)
            safe_member(name)
            if mode>0o777 or st.st_mtime_ns<0:fail('unsupported file metadata: '+str(path))
            entry={'mode':mode,'mtime_ns':st.st_mtime_ns,'xattrs':xattrs(path)}
            if stat.S_ISLNK(st.st_mode):
                entry.update(type='link',target=os.readlink(path))
            elif stat.S_ISDIR(st.st_mode):entry['type']='dir'
            elif stat.S_ISREG(st.st_mode):
                entry.update(type='file',size=st.st_size,sha256=sha_file(path) if hash_files else None)
                inode=(st.st_dev,st.st_ino)
                if st.st_nlink>1 and inode in inodes:entry['hardlink']=inodes[inode]
                else:inodes[inode]=name
            else:fail('unsupported special file in project: '+str(path)+'; stop its writer before exporting')
            entries[name]=entry
            if entry['type']=='dir':
                for child in sorted(path.iterdir()):walk(child,name+'/'+child.name)
        walk(root,prefix)
    source_links({'source_repo':str(roots['repo']),'source_collab':str(roots['collab']),'entries':entries},assign=True)
    return entries


def git_dependencies(repo):
    """No export may depend on Git storage left behind on the source host."""
    for d,dirs,files in os.walk(repo,followlinks=False):
        path=Path(d)
        if '.git' in files:
            f=path/'.git';raw=f.read_text()
            if not raw.startswith('gitdir: '):fail('invalid Git directory pointer: '+str(f))
            target=(path/raw[8:].strip()).resolve()
            if repo not in target.parents:fail('external Git storage (linked worktree): '+str(f)+'; export a self-contained checkout')
        if path.name=='.git' or (repo/'.git') in path.parents:
            if path.name=='worktrees' and (dirs or files):fail('external linked worktree metadata; export a self-contained checkout')
            if any(f.endswith('.promisor') for f in files):fail('partial Git clone has promised objects; make the repository self-contained before export')
            if path.name=='info' and 'alternates' in files and (path/'alternates').read_text().strip():
                fail('external Git object alternates must be made self-contained before export')
            if 'config' in files:
                config=path/'config'
                p=command(['git','config','--no-includes','--file',config,'--get','core.worktree'],check=False)
                if p.returncode not in (0,1):fail('cannot inspect Git configuration: '+str(config))
                if p.returncode==0 and Path(p.stdout.strip()).is_absolute():
                    fail('absolute Git core.worktree binding: '+str(config)+'; use a relative worktree path before export')
                if p.returncode==0:
                    target=(path/p.stdout.strip()).resolve()
                    if target!=repo and repo not in target.parents:fail('external Git core.worktree dependency: '+str(config))
                p=command(['git','config','--no-includes','--file',config,'--get-regexp',r'^(include(if\..*)?\.path|lfs\.storage)$'],check=False)
                if p.returncode==0:fail('Git configuration includes another storage/configuration path: '+str(config)+'; make it self-contained before export')


def export_project(home,id,out,save=False):
    collab,repo,fields,_=get_project(home,id)
    out=Path(out).absolute()
    if out.exists() or out.is_symlink():fail('export destination already exists')
    if any(r==out or r in out.parents for r in (repo,collab)):fail('export must be outside the selected project')
    roots={'repo':repo,'collab':collab}
    if save:
        # Preflight is read-only and does not hash large files or hold the admission
        # lock while agents save. Check again after shutdown for any intervening edits.
        try:git_dependencies(repo);inventory(roots,hash_files=False)
        except (TransferError,OSError) as e:fail('Transfer preflight failed; source sessions were not asked to close: '+str(e))
        checkpoint(home,repo)
    # Existing admission checks share this lock. Already-admitted launchers are detected below.
    with locked(home/'.mercury-home.lock'):
        ensure_idle(home,repo);git_dependencies(repo)
        before=inventory(roots)
        transfer_id=uuid.uuid4().hex
        manifest={'format':FORMAT,'transfer_id':transfer_id,'source_instance':instance(home),'source_host':socket.gethostname(),
                  'project_id':id,'project_name':fields['project_name'],'repo_name':repo.name,'source_repo':str(repo),'source_collab':str(collab),
                  'created':int(time.time()),'entries':before,'excluded':['collab/state/live (machine runtime)']}
        data=dumps(manifest).encode()
        if len(data)>MAX_MANIFEST:fail('project inventory exceeds transfer format limit')
        fd,tmp=tempfile.mkstemp(prefix='.mercury-export-',dir=out.parent);os.close(fd)
        try:
            with tarfile.open(tmp,'w',format=tarfile.PAX_FORMAT) as tf:
                info=tarfile.TarInfo('manifest.json');info.size=len(data);info.mode=0o600;tf.addfile(info,io.BytesIO(data))
                for name,e in before.items():
                    prefix,_,rest=name.partition('/');path=roots[prefix]/rest
                    info=tarfile.TarInfo(name);info.mode=e['mode'];info.mtime=e['mtime_ns']/1e9
                    if e['type']=='dir':info.type=tarfile.DIRTYPE;tf.addfile(info)
                    elif e['type']=='link':info.type=tarfile.SYMTYPE;info.linkname=e['target'];tf.addfile(info)
                    elif 'hardlink' in e:info.type=tarfile.LNKTYPE;info.linkname=e['hardlink'];tf.addfile(info)
                    else:
                        info.size=e['size']
                        with path.open('rb') as f:tf.addfile(info,f)
            if inventory(roots)!=before:fail('project changed during snapshot; export discarded, retry with its writers stopped')
            ensure_idle(home,repo)
            # Re-read every payload hash before publishing a completed export.
            with verified_archive(Path(tmp)):pass
            with open(tmp,'rb') as f:os.fsync(f.fileno())
            os.link(tmp,out);sync_dir(out.parent)
        finally:os.unlink(tmp)
    return {'archive':str(out),'sha256':sha_file(out),'bytes':out.stat().st_size,'transfer_id':transfer_id}


def safe_member(name):
    p=PurePosixPath(name)
    if not clean(name,8192) or p.is_absolute() or any(x in ('','.','..') for x in name.split('/')) or p.parts[0] not in ('repo','collab'):
        fail('unsafe archive path: '+repr(name))


def virtual_resolve(path,links,kinds):
    """Resolve archive symlinks without consulting the receiving filesystem."""
    pending=path.split('/');parts=[];followed=0
    while pending:
        part=pending.pop(0)
        if part in ('','.'):continue
        if part=='..':
            if parts:parts.pop()
            continue
        key='/'+('/'.join(parts+[part]))
        if key in links:
            followed+=1
            if followed>40:fail('cyclic or excessive symlink chain')
            value=links[key]
            if value.startswith('/'):parts=[]
            pending=value.split('/')+pending
        else:
            if kinds.get(key)=='file' and pending:fail('symlink traverses a regular file')
            parts.append(part)
    return '/'+('/'.join(parts))


def bound_path(roots,name):
    prefix,_,rest=name.partition('/')
    return str(PurePosixPath(roots[prefix])/rest)


def python_runtime(entries,name,resolved):
    """Recognize only venv interpreter links; never inspect or execute their targets."""
    p=PurePosixPath(name)
    interpreter=r'python(?:[23](?:\.\d+)*[dt]?)?'
    return (name.startswith('repo/') and p.parent.name=='bin' and
            re.fullmatch(interpreter,p.name) and
            entries.get(str(p.parent.parent/'pyvenv.cfg'),{}).get('type')=='file' and
            resolved.startswith('/') and posixpath.normpath(resolved)==resolved and
            re.fullmatch(interpreter,PurePosixPath(resolved).name))


def python_environments(m):
    return sorted(str(PurePosixPath(n).parent.relative_to('repo')) for n,e in m['entries'].items()
                  if n.startswith('repo/') and n.endswith('/pyvenv.cfg') and e['type']=='file')


def environment_notice(plan):
    environments=plan.get('python_environments',[])
    if not environments:return ''
    return ('Recreate these Python environments before using them on this computer: '+', '.join(environments)+
            '. Their original files and interpreter links were preserved; source paths, Python versions and installed packages may differ here.')


def source_links(m,assign=False):
    roots={'repo':m['source_repo'],'collab':m['source_collab']}
    kinds={bound_path(roots,n):e['type'] for n,e in m['entries'].items()}
    links={bound_path(roots,n):e['target'] for n,e in m['entries'].items() if e['type']=='link'}
    for n,e in m['entries'].items():
        if e['type']!='link':continue
        if not clean(e['target'],8192):fail('invalid symlink: '+n)
        resolved=virtual_resolve(bound_path(roots,n),links,kinds);internal=None
        for prefix,root in roots.items():
            if resolved==root or resolved.startswith(root+'/'):internal=prefix+resolved[len(root):];break
        if internal is not None:
            if internal not in m['entries']:fail('dangling symlink dependency: '+n)
            if 'runtime' in e:fail('invalid runtime link: '+n)
            expected=internal
        else:
            if not python_runtime(m['entries'],n,resolved):
                fail('external symlink dependency: '+bound_path(roots,n)+' -> '+e['target']+'; include it inside the project before exporting')
            direct=posixpath.normpath(posixpath.join(posixpath.dirname(bound_path(roots,n)),e['target']))
            if not e['target'].startswith('/') and not any(direct==r or direct.startswith(r+'/') for r in roots.values()):
                fail('relative external interpreter link cannot retain its meaning: '+n)
            expected=resolved
            if assign:e['runtime']='python'
            elif e.get('runtime')!='python':fail('missing Python runtime link declaration: '+n)
        if assign:e['resolved']=expected
        elif str(PurePosixPath(e['resolved']))!=expected:fail('symlink target does not match its verified destination: '+n)


def link_bindings(m,finals):
    roots={'repo':m['source_repo'],'collab':m['source_collab']};bindings={}
    for n,e in m['entries'].items():
        if e['type']!='link':continue
        absolute=posixpath.normpath(posixpath.join(posixpath.dirname(bound_path(roots,n)),e['target']))
        target=None
        for prefix,root in roots.items():
            if absolute==root or absolute.startswith(root+'/'):target=prefix+absolute[len(root):];break
        if target is None:
            if e.get('runtime')=='python' and e['target'].startswith('/'):
                bindings[n]=e['target'];continue
            fail('symlink depends on paths outside the project: '+n)
        origin=relocated(m,n);mapped=relocated(m,target)
        if not e['target'].startswith('/') and n.split('/')[0]==target.split('/')[0] and origin==n and mapped==target:
            bindings[n]=e['target']  # Preserve link chains, including their future behavior.
        else:bindings[n]=posixpath.relpath(bound_path(finals,mapped),posixpath.dirname(bound_path(finals,origin)))
    kinds={bound_path(finals,relocated(m,n)):e['type'] for n,e in m['entries'].items()}
    links={bound_path(finals,relocated(m,n)):v for n,v in bindings.items()}
    for n in bindings:
        e=m['entries'][n]
        expected=e['resolved'] if e.get('runtime')=='python' else bound_path(finals,relocated(m,str(PurePosixPath(e['resolved']))))
        if virtual_resolve(bound_path(finals,relocated(m,n)),links,kinds)!=expected:
            fail('symlink cannot retain its meaning at this destination: '+n)
    return bindings


@contextlib.contextmanager
def verified_archive(path):
    with tarfile.open(path,'r:*') as tf:
        first=tf.next()
        if not first or first.name!='manifest.json' or not first.isfile() or first.size>MAX_MANIFEST:fail('not a Mercury project archive')
        m=json.load(tf.extractfile(first))
        if not isinstance(m,dict) or m.get('format')!=FORMAT:fail('unsupported project transfer format; update Mercury')
        project_id(m.get('project_id'))
        if not re.fullmatch('[a-f0-9]{32}',m.get('transfer_id','')):fail('invalid transfer id')
        if not all(clean(m.get(k)) for k in ('project_name','repo_name','source_repo','source_collab')):fail('invalid project metadata')
        for key in ('source_repo','source_collab'):
            if not m[key].startswith('/') or posixpath.normpath(m[key])!=m[key]:fail('invalid source path')
        if '/' in m['repo_name'] or m['repo_name'] in ('.','..'):fail('invalid repository folder name')
        entries=m.get('entries');members={}
        if not isinstance(entries,dict) or not all(x in entries for x in ('repo','collab','collab/project.md')):fail('incomplete project archive')
        if entries['collab/project.md'].get('type')!='file' or 'hardlink' in entries['collab/project.md']:
            fail('project record must be an independent regular file')
        for control in ('collab/state','collab/locks','collab/imports'):
            if control in entries and entries[control].get('type')!='dir':fail('project control directory cannot be a link')
        if not clean(m.get('source_host'),255) or (m.get('source_instance') is not None and not re.fullmatch('[a-f0-9]{32}',m['source_instance'])):fail('invalid source identity')
        for name,e in entries.items():
            safe_member(name)
            if not isinstance(e,dict) or e.get('type') not in ('dir','file','link'):fail('invalid archive entry')
            if 'hardlink' in e and e['type']!='file':fail('hardlink declaration on non-file')
            if not isinstance(e.get('mode'),int) or e['mode']<0 or e['mode']>0o777:fail('unsupported special permission bits')
            if not isinstance(e.get('mtime_ns'),int) or e['mtime_ns']<0:fail('invalid timestamp')
            parent=str(PurePosixPath(name).parent)
            if parent!='.' and (parent not in entries or entries[parent].get('type')!='dir'):fail('archive path traverses a non-directory')
            if e['type']=='link':
                target=e.get('target');resolved=e.get('resolved')
                if not clean(target,8192) or not isinstance(resolved,str):fail('invalid symlink')
                if 'runtime' not in e:
                    resolved=str(PurePosixPath(resolved))
                    safe_member(resolved)
                    if resolved not in entries:fail('dangling or external symlink dependency')
                elif e['runtime']!='python':fail('unsupported runtime link')
            elif 'runtime' in e:fail('runtime declaration on non-link')
            if e['type']=='file':
                if not isinstance(e.get('size'),int) or e['size']<0 or not re.fullmatch('[a-f0-9]{64}',e.get('sha256','')):fail('invalid file metadata')
                if 'hardlink' in e:
                    target=entries.get(e['hardlink'],{})
                    if target.get('type')!='file' or 'hardlink' in target or target.get('sha256')!=e['sha256']:fail('invalid hardlink target')
            if not isinstance(e.get('xattrs'),dict):fail('invalid attributes')
            for k,v in e['xattrs'].items():
                if not clean(k):fail('invalid attribute name')
                base64.b64decode(v,validate=True)
        if any(entries[n]['type']!='dir' for n in ('repo','collab')):fail('project roots must be directories')
        source_links(m)
        for member in tf:
            if member.name=='manifest.json' and member is first:continue
            name=member.name
            if name not in entries or name in members:fail('unexpected or duplicate archive member: '+repr(name))
            e=entries[name]
            if e['type']=='dir':ok=member.isdir()
            elif e['type']=='link':ok=member.issym() and member.linkname==e['target']
            elif 'hardlink' in e:ok=member.islnk() and member.linkname==e['hardlink']
            else:
                ok=member.isfile() and member.size==e['size']
                if ok:
                    h=hashlib.sha256()
                    with tf.extractfile(member) as f:
                        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
                    ok=h.hexdigest()==e['sha256']
            if not ok:fail('archive content/hash mismatch: '+name)
            members[name]=member
        if set(members)!=set(entries):fail('archive is missing project files')
        # Reuse Mercury's record schema even for previews. Temporary validation is outside
        # the destination home; no registration, transaction or repository is created.
        raw=tf.extractfile(members['collab/project.md']).read().decode('utf-8')
        with tempfile.TemporaryDirectory(prefix='mercury-record-check-') as tmp:
            check_path=Path(tmp)/'project.md';check_path.write_text(raw)
            fields,_=record(check_path)
            if fields.get('project_id')!=m['project_id'] or fields.get('project_name')!=m['project_name'] or fields.get('state') not in ('ready','active','archived'):
                fail('archive project record does not match manifest')
            header,sep,body=raw.partition('\n\n')
            header=re.sub(r'^repo_dir:.*$',lambda _:'repo_dir: '+m['source_repo'],header,flags=re.M)
            check_path.write_text(header+sep+body)
            validate_record(Path(m['source_collab']).parent.parent,Path(tmp),m['project_id'],missing=True)
        yield tf,m,members


def destination_plan(home,m,id=None,repo=None):
    id=project_id(id or m['project_id'])
    repo=Path(repo).expanduser().absolute() if repo else Path.home()/'projects'/m['repo_name']
    repo=repo.resolve();collab=home/'projects'/id
    if repo==home or home in repo.parents or repo in home.parents:fail('destination repository must be separate from the Mercury home')
    for p in (repo,collab):
        if p.exists() or p.is_symlink():fail('destination already exists; choose another --id/--repo: '+str(p))
    if m['entries']:link_bindings(m,{'repo':str(repo),'collab':str(collab)})
    return {'id':id,'repo':str(repo),'collab':str(collab),'name':m['project_name'],'transfer_id':m['transfer_id'],
            'bytes':sum(e.get('size',0) for e in m['entries'].values()),'source_host':m['source_host'],
            'python_environments':python_environments(m)}


def extract(tf,m,members,repo,collab):
    roots={'repo':repo,'collab':collab}
    def dest(name):
        prefix,_,rest=name.partition('/');return roots[prefix]/rest
    for name,e in m['entries'].items():
        p=dest(name)
        if e['type']=='dir':p.mkdir(mode=0o700,parents=True,exist_ok=True)
    for name,e in m['entries'].items():
        p=dest(name)
        if e['type']=='file' and 'hardlink' not in e:
            h=hashlib.sha256()
            with p.open('xb') as f,tf.extractfile(members[name]) as src:
                for chunk in iter(lambda:src.read(1024*1024),b''):f.write(chunk);h.update(chunk)
                f.flush();os.fsync(f.fileno())
            if h.hexdigest()!=e['sha256']:fail('archive changed during extraction: '+name)
    for name,e in m['entries'].items():
        p=dest(name)
        if 'hardlink' in e:os.link(dest(e['hardlink']),p)
        elif e['type']=='link':
            # File writes are complete. External interpreter links are never followed.
            p.symlink_to(e['target'] if e.get('runtime')=='python' else os.path.relpath(dest(e['resolved']),p.parent))
    return roots


def relocated(m,name):
    archive='collab/imports/transfer-'+m['transfer_id']
    if name=='collab/project.md':return archive+'/project.md'
    for part in ('state','locks'):
        prefix='collab/'+part
        if name==prefix or name.startswith(prefix+'/'):return archive+'/source-'+part+name[len(prefix):]
    return name


def metadata(m,roots):
    for name,e in sorted(m['entries'].items(),key=lambda x:len(x[0]),reverse=True):
        prefix,_,rest=relocated(m,name).partition('/');p=roots[prefix]/rest
        if not p.exists() and not p.is_symlink():continue
        if not p.is_symlink():os.chmod(p,e['mode'])
        os.utime(p,ns=(e['mtime_ns'],e['mtime_ns']),follow_symlinks=False)
        for key,value in e['xattrs'].items():
            if not hasattr(os,'setxattr'):fail('destination cannot preserve extended attributes')
            os.setxattr(p,key,base64.b64decode(value),follow_symlinks=False)


def prepare_import(home,m,plan,repo,collab):
    archive=collab/'imports'/('transfer-'+m['transfer_id']);archive.mkdir(parents=True,exist_ok=False)
    original=(collab/'project.md').read_bytes();(archive/'project.md').write_bytes(original)
    state=collab/'state'
    if state.exists():state.rename(archive/'source-state')
    state.mkdir(mode=0o700)
    for name in ('team.json','registration.json'):
        p=archive/'source-state'/name
        if p.is_file() and not p.is_symlink():
            shutil.copy2(p,state/name)
            if name=='team.json':
                team=json.loads((state/name).read_text());team['project_id']=plan['id']
                (state/name).write_text(dumps(team))
    locks=collab/'locks'
    if locks.exists():locks.rename(archive/'source-locks')
    locks.mkdir(mode=0o700)
    (archive/'manifest.json').write_text(dumps(m))
    (archive/'destination.json').write_text(dumps(plan))
    fields,text=record(collab/'project.md')
    finalrepo=Path(plan['repo']);value=str(finalrepo)
    if Path.home() in finalrepo.parents:value='$HOME/'+str(finalrepo.relative_to(Path.home()))
    changes={'project_id':plan['id'],'repo_dir':value,'state':'ready','created_by':'import','finalized':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())}
    header,sep,body=text.partition('\n\n')
    for k,v in changes.items():
        if re.search('^'+k+':',header,re.M):header=re.sub('^'+k+':.*$',lambda _:k+': '+v,header,flags=re.M)
        else:header+='\n'+k+': '+v
    (collab/'project.md').write_text(header+sep+body+'\n\n## Transferred project\n\nRepository and Mercury history imported from '+m['source_host']+'. Both agents must orient, then the lead asks what is next or whether to resume unfinished work. Imported history is not permission to restart a task.\n')
    notice=environment_notice(plan)
    if notice:
        with (collab/'project.md').open('a') as f:f.write('\n'+notice+'\n')
    (state/'transfer.json').write_text(dumps({'format':FORMAT,'source_instance':m['source_instance'],'transfer_id':m['transfer_id'],'source_project_id':m['project_id'],'resume':'ask','paths':{m['source_repo']:plan['repo'],m['source_collab']:plan['collab']}}))
    # Rebind Git pointer files contained entirely inside the transferred checkout.
    for d,dirs,files in os.walk(repo,followlinks=False):
        if '.git' not in files:continue
        p=Path(d)/'.git';raw=p.read_text()
        old=(Path(m['source_repo'])/p.parent.relative_to(repo)/raw[8:].strip()).resolve()
        try:rel=old.relative_to(m['source_repo'])
        except ValueError:fail('external Git pointer in archive')
        p.write_text('gitdir: '+os.path.relpath(repo/rel,p.parent)+'\n')
    # Absolute/cross-root links need destination bindings, not source/staging paths.
    roots={'repo':repo,'collab':collab};finals={'repo':Path(plan['repo']),'collab':Path(plan['collab'])}
    for name,value in link_bindings(m,{k:str(v) for k,v in finals.items()}).items():
        prefix,_,rest=relocated(m,name).partition('/');p=roots[prefix]/rest
        if not p.is_symlink():continue
        p.unlink();p.symlink_to(value)
    validate_record(home,collab,plan['id'],missing=True)


def publish(source,destination):
    """Create-only directory publication, including an empty-directory collision."""
    libc=ctypes.CDLL(None,use_errno=True)
    if sys.platform=='darwin' and hasattr(libc,'renamex_np'):
        fn=libc.renamex_np;fn.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_uint];fn.restype=ctypes.c_int
        result=fn(os.fsencode(source),os.fsencode(destination),4)  # RENAME_EXCL
    elif hasattr(libc,'renameat2'):
        fn=libc.renameat2;fn.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint];fn.restype=ctypes.c_int
        result=fn(-100,os.fsencode(source),-100,os.fsencode(destination),1)  # RENAME_NOREPLACE
    else:fail('this platform cannot publish a project without overwriting; transfer retained')
    if result:
        code=ctypes.get_errno();raise OSError(code,os.strerror(code),str(destination))
    sync_dir(destination.parent)


def import_project(home,path,id=None,repo=None,dry=False):
    # Validate the entire archive before even creating scratch/locks on the destination.
    with verified_archive(Path(path)) as (tf,m,members):
        plan=destination_plan(home,m,id,repo)
        if dry:return plan
        finalrepo=Path(plan['repo']);finalcollab=Path(plan['collab'])
        finalrepo.parent.mkdir(parents=True,exist_ok=True)
        size=plan['bytes']
        if shutil.disk_usage(finalrepo.parent).free<size or shutil.disk_usage(home).free<size:fail('insufficient space for verified project staging')
        transfers=private_dir(home/'.transfer');transactions=private_dir(transfers/'imports')
        with locked(home/'.mercury-home.lock'):
            destination_plan(home,m,id,repo)
            token=uuid.uuid4().hex
            tx=private_dir(transactions/token)
            stage_repo=Path(tempfile.mkdtemp(prefix='.mercury-import-',dir=finalrepo.parent))
            stage_collab=Path(tempfile.mkdtemp(prefix='.transfer-',dir=home/'projects'))
            journal={'format':FORMAT,'plan':plan,'stage_repo':str(stage_repo),'stage_collab':str(stage_collab),'phase':'preparing'}
            atomic_json(tx/'journal.json',journal)
            try:
                roots=extract(tf,m,members,stage_repo,stage_collab)
                prepare_import(home,m,plan,stage_repo,stage_collab)
                metadata(m,roots)
                journal['fingerprints']={'repo':tree_fingerprint(stage_repo),'collab':tree_fingerprint(stage_collab)}
                journal['phase']='prepared';atomic_json(tx/'journal.json',journal)
                if finalrepo.exists() or finalcollab.exists():fail('destination appeared during import')
                publish(stage_repo,finalrepo)
                journal['phase']='repo-published';atomic_json(tx/'journal.json',journal)
                publish(stage_collab,finalcollab)
                journal['phase']='complete';atomic_json(tx/'journal.json',journal)
            except BaseException:
                if not finalrepo.exists():
                    shutil.rmtree(stage_repo,ignore_errors=True);shutil.rmtree(stage_collab,ignore_errors=True)
                    journal['phase']='failed';atomic_json(tx/'journal.json',journal)
                else:
                    print('Transfer interrupted; repository retained. Recover with: mercury transfer recover '+token,file=sys.stderr)
                raise
    return {**plan,'result':'imported','resume':'ask'}


def tree_fingerprint(root):
    if root.is_symlink() or not root.is_dir():fail('missing or linked retained transfer directory')
    h=hashlib.sha256()
    for p in [root]+sorted(root.rglob('*')):
        st=p.lstat();kind='link' if p.is_symlink() else 'dir' if p.is_dir() else 'file' if p.is_file() else 'special'
        content=os.readlink(p) if kind=='link' else sha_file(p) if kind=='file' else ''
        h.update(dumps([str(p.relative_to(root)),kind,stat.S_IMODE(st.st_mode),content,xattrs(p)]).encode())
    return h.hexdigest()


def recover(home,token):
    if not re.fullmatch('[a-f0-9]{32}',token):fail('invalid recovery token')
    tx=home/'.transfer/imports'/token;path=tx/'journal.json'
    if path.is_symlink():fail('unsafe recovery journal')
    with locked(home/'.mercury-home.lock'):
        j=json.loads(path.read_text());p=j['plan'];c=Path(p['collab']);r=Path(p['repo']);sc=Path(j['stage_collab']);sr=Path(j['stage_repo'])
        if c!=home/'projects'/project_id(p['id']) or sc.parent!=home/'projects' or not sc.name.startswith('.transfer-') or sr.parent!=r.parent or not sr.name.startswith('.mercury-import-'):fail('invalid recovery paths')
        if j['phase']=='complete':return p
        if j['phase'] not in ('prepared','repo-published'):fail('incomplete staging; original project is retained, make a new import')
        # Never overwrite a newly-created destination; original stages identify the transaction.
        if sr.exists() and r.exists():fail('repository collision during recovery')
        if c.exists():
            if not sc.exists() and not sr.exists() and j.get('fingerprints')=={'repo':tree_fingerprint(r),'collab':tree_fingerprint(c)}:
                j['phase']='complete';atomic_json(path,j);return {**p,'result':'recovered','resume':'ask'}
            fail('project collision during recovery; inspect retained journal')
        if not sc.is_dir() or sc.is_symlink():fail('missing project stage')
        validate_record(home,sc,p['id'],missing=True)
        actual={'repo':tree_fingerprint(sr if sr.exists() else r),'collab':tree_fingerprint(sc)}
        if actual!=j.get('fingerprints'):fail('retained transfer files changed; recovery refuses to overwrite them')
        if sr.exists():publish(sr,r)
        if not r.is_dir():fail('missing repository')
        publish(sc,c);j['phase']='complete';atomic_json(path,j)
        return {**p,'result':'recovered','resume':'ask'}


def catalog(home):
    sessions=tmux_sessions(home);live={e.get('MERCURY_COLLAB') for _,e in sessions};projects=[]
    for d in sorted((home/'projects').iterdir()):
        if d.name=='mercury' or d.name.startswith('.') or not (d/'project.md').is_file():continue
        try:c,r,f,_=get_project(home,d.name)
        except TransferError:continue
        if f.get('state') not in ('ready','active','archived'):continue
        projects.append({'id':d.name,'name':f['project_name'],'repo':str(r),'repo_name':r.name,'active':str(c) in live})
    return {'protocol':FORMAT,'instance':instance(home),'name':'mercury-'+socket.gethostname().split('.')[0],'projects':projects}


def parse_offer(data, host, nonce):
    try:
        if len(data)>2048:return None
        p=json.loads(data)
        if p.get('protocol')!='mercury-discovery-v1' or p.get('kind')!='offer' or p.get('nonce')!=nonce:return None
        if not re.fullmatch('[a-f0-9]{32}',p.get('instance','')):return None
        if not re.fullmatch(r'mercury-[A-Za-z0-9][A-Za-z0-9._-]{0,120}',p.get('name','')):return None
        if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}',p.get('user','')):return None
        if not isinstance(p.get('port'),int) or isinstance(p['port'],bool) or not 1<=p['port']<=65535:return None
        ipaddress.IPv4Address(host)
        return {k:p[k] for k in ('instance','name','user','port')}|{'host':host}
    except (ValueError,TypeError,AttributeError):return None


def network_address():
    # Configurable for private test networks and networks with a conflicting multicast allocation.
    group=os.environ.get('MERCURY_DISCOVERY_GROUP',GROUP);port=int(os.environ.get('MERCURY_DISCOVERY_PORT',PORT))
    if not ipaddress.IPv4Address(group).is_multicast or not 1024<=port<=65535:fail('invalid discovery multicast endpoint')
    return group,port


def network_interfaces():
    """Read local interface addresses on Linux/macOS without a shell or extra package."""
    class Addresses(ctypes.Structure):pass
    Addresses._fields_=[('next',ctypes.POINTER(Addresses)),('name',ctypes.c_char_p),('flags',ctypes.c_uint),
                       ('addr',ctypes.c_void_p),('netmask',ctypes.c_void_p),('broadcast',ctypes.c_void_p),('data',ctypes.c_void_p)]
    libc=ctypes.CDLL(None,use_errno=True);head=ctypes.POINTER(Addresses)()
    libc.getifaddrs.argtypes=[ctypes.POINTER(ctypes.POINTER(Addresses))];libc.getifaddrs.restype=ctypes.c_int
    libc.freeifaddrs.argtypes=[ctypes.POINTER(Addresses)]
    def address(ptr):
        if not ptr:return None
        raw=ctypes.string_at(ptr,16)
        family=raw[1] if sys.platform=='darwin' else int.from_bytes(raw[:2],sys.byteorder)
        return socket.inet_ntoa(raw[4:8]) if family==socket.AF_INET else None
    if libc.getifaddrs(ctypes.byref(head)):raise OSError(ctypes.get_errno(),'Cannot read network interfaces')
    rows=[]
    try:
        item=head
        while item:
            a=item.contents;ip=address(a.addr)
            if ip and a.flags&1:
                rows.append({'name':os.fsdecode(a.name),'address':ip,'broadcast':address(a.broadcast) if a.flags&2 else None,
                             'multicast':bool(a.flags&(0x8000 if sys.platform=='darwin' else 0x1000))})
            item=a.next
    finally:libc.freeifaddrs(head)
    return rows


def discovery_interfaces():
    interface=os.environ.get('MERCURY_DISCOVERY_INTERFACE','0.0.0.0');ipaddress.IPv4Address(interface)
    if interface!='0.0.0.0':return [{'name':'selected','address':interface,'broadcast':None,'multicast':True}]
    rows=[r for r in network_interfaces() if not ipaddress.ip_address(r['address']).is_loopback and (r['multicast'] or r['broadcast'])]
    return rows or [{'name':'default','address':'0.0.0.0','broadcast':None,'multicast':True}]


def network_socket(listener=False):
    group,port=network_address();s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM,socket.IPPROTO_UDP)
    try:
        s.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_TTL,1)
        s.setsockopt(socket.SOL_SOCKET,socket.SO_BROADCAST,1)
        if listener:
            s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);s.bind(('',port))
            rows=discovery_interfaces();joined=0;error=None
            for row in rows:
                if not row['multicast']:continue
                try:
                    s.setsockopt(socket.IPPROTO_IP,socket.IP_ADD_MEMBERSHIP,socket.inet_aton(group)+socket.inet_aton(row['address']));joined+=1
                except OSError as e:error=e
            if not joined and not any(r['broadcast'] for r in rows):raise error or OSError('No discovery interface available')
        else:s.bind(('',0))
        s.settimeout(.25);return s
    except BaseException:s.close();raise


def advertise(home,parent_pid=None):
    """One supervised contender per active coordinator. Only one holds the instance lock."""
    if os.environ.get('MERCURY_NETWORK','1')=='0':return
    state=private_dir(home/'.transfer');ident=instance(home,True)
    fd=os.open(state/'advertise.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        while True:
            if parent_pid is not None and os.getppid()!=parent_pid:return
            try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);break
            except BlockingIOError:
                if parent_pid is None:time.sleep(2);return
                time.sleep(.25)
        with network_socket(True) as s:
            name='mercury-'+socket.gethostname().split('.')[0];user=getpass.getuser();last=0;active=False;offers={}
            ssh_port=int(os.environ.get('MERCURY_SSH_PORT','22'))
            while True:
                if parent_pid is not None and os.getppid()!=parent_pid:return
                now=time.monotonic()
                if now-last>1:
                    active=parent_pid is not None or bool(tmux_sessions(home));last=now
                    if not active:return
                try:data,addr=s.recvfrom(2049)
                except socket.timeout:continue
                try:p=json.loads(data)
                except (ValueError,UnicodeError):continue
                if not isinstance(p,dict) or p.get('protocol')!='mercury-discovery-v1' or p.get('kind')!='query' or not re.fullmatch('[a-f0-9]{32}',p.get('nonce','')):continue
                if len(data)>2048 or now-offers.get(addr[0],-100)<.2:continue
                offers={k:v for k,v in offers.items() if now-v<5};offers[addr[0]]=now
                reply={'protocol':'mercury-discovery-v1','kind':'offer','nonce':p['nonce'],'instance':ident,'name':name,'user':user,'port':ssh_port}
                if parse_offer(dumps(reply).encode(),addr[0],p['nonce']):s.sendto(dumps(reply).encode(),addr)
    finally:os.close(fd)


def discover(home,seconds=2):
    if not 0<seconds<=15:fail('discovery duration must be 0..15 seconds')
    nonce=uuid.uuid4().hex;seen={}
    interfaces=discovery_interfaces()
    with network_socket() as s:
        query=dumps({'protocol':'mercury-discovery-v1','kind':'query','nonce':nonce}).encode();end=time.monotonic()+seconds;next_send=0
        while time.monotonic()<end:
            if time.monotonic()>=next_send:
                sent=0;error=None
                for row in interfaces:
                    if row['multicast']:
                        try:
                            s.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_IF,socket.inet_aton(row['address']))
                            s.sendto(query,network_address());sent+=1
                        except OSError as e:error=e
                    if row['broadcast']:
                        try:s.sendto(query,(row['broadcast'],network_address()[1]));sent+=1
                        except OSError as e:error=e
                if not sent:raise error or OSError('No discovery interface available')
                next_send=time.monotonic()+.7
            try:data,addr=s.recvfrom(2049)
            except socket.timeout:continue
            offer=parse_offer(data,addr[0],nonce)
            # A menu advertiser may create the home identity during this first query.
            if offer and offer['instance']!=instance(home):seen[offer['instance']]=offer
    return sorted(seen.values(),key=lambda p:(p['name'],p['host']))


def endpoint(host,user,port):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,252}',host):fail('invalid SSH hostname')
    if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}',user):fail('invalid SSH username')
    if not 1<=port<=65535:fail('invalid SSH port')
    return user+'@'+host


def remote(host,user,port,request):
    address=endpoint(host,user,port)
    # Request fields travel as JSON on stdin, never as remote shell fragments. OpenSSH verifies host keys.
    p=command(['ssh','-p',port,'-o','ConnectTimeout=10',address,
               'exec "$HOME/.local/bin/mercury" transfer rpc'],input=dumps(request),timeout=3600 if request.get('op')=='export' else 30)
    if len(p.stdout)>4*1024*1024:fail('remote catalog exceeds limit')
    value=json.loads(p.stdout)
    if not isinstance(value,dict) or value.get('protocol')!=FORMAT:fail('remote Mercury does not support project transfer v1')
    if value.get('error'):fail(value['error'])
    return value


def source_catalog(home,host,user,port,expected=None):
    cat=remote(host,user,port,{'protocol':FORMAT,'op':'catalog','instance':expected})
    if not re.fullmatch('[a-f0-9]{32}',cat.get('instance','')) or not clean(cat.get('name')) or not isinstance(cat.get('projects'),list):fail('Invalid source Mercury catalog')
    if cat['instance']==instance(home):fail('You connected to this Mercury. Choose the other computer that holds the project.')
    if expected and cat['instance']!=expected:fail('Source Mercury changed; search again before importing')
    return cat


def rpc(home):
    raw=sys.stdin.buffer.read(65537)
    if len(raw)>65536:fail('request too large')
    q=json.loads(raw)
    if not isinstance(q,dict) or q.get('protocol')!=FORMAT:fail('unsupported transfer request')
    op=q.get('op');own=instance(home,True)
    if q.get('instance') and q['instance']!=own:fail('Mercury instance changed; rediscover the source')
    if op=='catalog':return {**catalog(home),'instance':own}
    cache=private_dir(home/'.transfer/exports')
    if op=='export':
        token=uuid.uuid4().hex
        p=cache/(token+'.mercury')
        value=export_project(home,project_id(q.get('id')),p,save=q.get('checkpoint') is True)
        # Remote paths for scp are fixed safe home-relative tokens, independent of names with spaces.
        relative=p.relative_to(Path.home())
        if not re.fullmatch(r'[A-Za-z0-9_./-]+',str(relative)):fail('remote home must use a standard path for SCP transfer')
        return {'protocol':FORMAT,'instance':own,'path':str(relative),'token':token,**value}
    if op=='release':
        token=q.get('token','')
        if not re.fullmatch('[a-f0-9]{32}',token):fail('invalid export token')
        (cache/(token+'.mercury')).unlink(missing_ok=True)
        return {'protocol':FORMAT,'released':token}
    fail('unsupported remote operation')


def pull(home,host,user,port,id,repo=None,newid=None,expected=None,save=False):
    address=endpoint(host,user,port)
    # Authentication and instance validation precede the source checkpoint.
    cat=source_catalog(home,host,user,port,expected)
    entries=cat.get('projects')
    if not isinstance(entries,list) or not any(p.get('id')==id for p in entries if isinstance(p,dict)):fail('source project no longer available')
    selected=next(p for p in entries if p.get('id')==id)
    if not clean(selected.get('repo_name')) or '/' in selected['repo_name']:fail('invalid remote repository name')
    # Destination conflicts should never shut down a source session.
    destination_plan(home,{'project_id':id,'repo_name':selected['repo_name'],'project_name':selected['name'],'transfer_id':'pending','entries':{},'source_host':host},newid,repo)
    snapshot=remote(host,user,port,{'protocol':FORMAT,'op':'export','id':project_id(id),'instance':cat['instance'],'checkpoint':save})
    token=snapshot.get('token','');path=snapshot.get('path','');sha=snapshot.get('sha256','')
    if not re.fullmatch('[a-f0-9]{32}',token) or not re.fullmatch(r'\.mercury/\.transfer/exports/[a-f0-9]{32}\.mercury',path) or Path(path).stem!=token or not re.fullmatch('[a-f0-9]{64}',sha):fail('invalid remote export descriptor')
    try:
        with tempfile.TemporaryDirectory(prefix='mercury-download-') as tmp:
            dest=Path(tmp)/'project.mercury'
            # SCP progress/authentication stay on the terminal; no credentials enter project metadata.
            scp_host='['+host+']' if ':' in host else host
            p=subprocess.run(['scp','-P',str(port),'-o','ConnectTimeout=10',user+'@'+scp_host+':'+path,str(dest)])
            if p.returncode:fail('SCP transfer failed; source snapshot retained for retry: '+path)
            if sha_file(dest)!=sha:fail('download checksum does not match source snapshot')
            with verified_archive(dest) as (_,m,_):
                if m['source_instance']!=cat['instance'] or m['project_id']!=id:fail('download identity mismatch')
            result=import_project(home,dest,newid,repo)
        try:remote(host,user,port,{'protocol':FORMAT,'op':'release','instance':cat['instance'],'token':token})
        except (TransferError,OSError,ValueError,subprocess.TimeoutExpired):print('Import complete; the source export cache could not be removed.',file=sys.stderr)
        return result
    except BaseException:
        print('Source project and completed export remain on '+host+'.',file=sys.stderr)
        raise


def ask(tty,prompt,default=''):
    print(prompt+((' ['+default+']') if default else '')+': ',end='',file=tty,flush=True)
    line=tty.readline()
    if not line:raise KeyboardInterrupt
    value=line.rstrip('\r\n').strip()
    if value.lower() in ('q','cancel'):raise KeyboardInterrupt
    return value or default


class Terminal:
    """Separate descriptors: a terminal cannot be opened as a seekable r+ file."""
    def __enter__(self):
        self.reader=open('/dev/tty','r');self.writer=open('/dev/tty','w');return self
    def __exit__(self,*exc):self.reader.close();self.writer.close()
    def write(self,value):return self.writer.write(value)
    def flush(self):self.writer.flush()
    def readline(self):return self.reader.readline()


def choose_destination(tty,home,manifest):
    while True:
        repo=ask(tty,'Repository destination',str(Path.home()/'projects'/manifest['repo_name']))
        id=ask(tty,'Project id',manifest['project_id'])
        try:return destination_plan(home,manifest,id,repo)
        except TransferError as e:print(str(e)+'\nChoose another destination, or Q to cancel.',file=tty,flush=True)


def local_source(host):
    names={socket.gethostname().lower(),socket.gethostname().split('.')[0].lower(),'localhost'}
    if host.lower() in names or host.lower()=='mercury-'+socket.gethostname().split('.')[0].lower():return True
    local={r['address'] for r in network_interfaces()}
    try:addresses={a[4][0].split('%')[0] for a in socket.getaddrinfo(host,None,type=socket.SOCK_STREAM)}
    except socket.gaierror:return False  # SSH may resolve a configured host alias; instance check still applies.
    return any(ipaddress.ip_address(a).is_loopback or a in local for a in addresses)


def manual_source(value):
    try:
        parsed=urlsplit('ssh://'+value);host=parsed.hostname;user=parsed.username or getpass.getuser();port=parsed.port or 22
        if not host or parsed.password or parsed.path or parsed.query or parsed.fragment:raise ValueError
        endpoint(host,user,port)
    except ValueError:fail('Enter the other computer\'s address, such as user@server or user@192.168.1.20:22.')
    if local_source(host):fail('That is this computer. Choose the other computer that holds the project.')
    return {'host':host,'user':user,'port':port,'instance':None,'name':host}


def confirm_destination(tty,home,manifest,source):
    try:plan=destination_plan(home,manifest)
    except TransferError as e:
        print(str(e),file=tty);plan=choose_destination(tty,home,manifest)
    while True:
        print(f"\nCOPY PROJECT: {plan['name']}\nCopy from: {source}\nCopy to: mercury-{socket.gethostname().split('.')[0]} (this computer)\nRepository: {plan['repo']}\nMercury history: {plan['collab']}\nSource files stay on the source computer. Active source sessions will save and close.\nDestination agents will read the project and ask what to do next.",file=tty,flush=True)
        answer=ask(tty,'Import project? Y yes / C change destination / B back','b').lower()
        if answer in ('y','yes'):return plan
        if answer=='c':plan=choose_destination(tty,home,manifest)
        elif answer in ('b','n','no'):return None
        else:print('Choose Y to copy, C to change destination, or B to go back.',file=tty)


def choose_project(tty,projects):
    while True:
        for i,item in enumerate(projects,1):
            if not isinstance(item,dict) or not clean(item.get('name')):fail('Invalid project in source catalog')
            project_id(item.get('id'))
            if not clean(item.get('repo_name')) or '/' in item['repo_name']:fail('Invalid source repository name')
            print(f"  {i}. {item['name']}  ({'open; will save before copying' if item.get('active') else 'saved'})",file=tty)
        choice=ask(tty,'Choose project (number or name; B back)')
        if choice.lower()=='b':return None
        if choice.isdigit() and 1<=int(choice)<=len(projects):return projects[int(choice)-1]
        matches=[p for p in projects if choice.casefold() in (p['name'].casefold(),p['id'].casefold())]
        if len(matches)==1:return matches[0]
        print('Choose a project from this list; use its number if names repeat.',file=tty)


def browse(home):
    with Terminal() as tty:
        while True:
            print(f'\nIMPORT A MERCURY PROJECT\nThis computer: mercury-{socket.gethostname().split(".")[0]} (destination)\nCopy a project from another Mercury to this computer.\n\nSearching for source computers...',file=tty,flush=True)
            try:peers=discover(home)
            except OSError as e:print('Discovery unavailable: '+str(e),file=tty);peers=[]
            if peers:
                print('\nCOPY FROM — available source computers',file=tty)
                for i,p in enumerate(peers,1):print(f"  {i}. {p['name']}  —  {p['host']}",file=tty)
            else:
                print('\nNo other Mercury servers found.\nOn the computer holding your project, open updated Mercury and leave its menu or project open.\nBoth computers must share a local network that allows discovery. Across a VPN or another network, use M.',file=tty)
            print('\nR. Search again   M. Connect by address   F. Import saved archive   Q. Cancel',file=tty)
            choice=ask(tty,'Choose source (number or name)' if peers else 'Choose an action')
            if choice.lower()=='r':continue
            try:
                if choice.lower()=='f':
                    path=Path(ask(tty,'Project archive')).expanduser()
                    with verified_archive(path) as (_,m,_):plan=confirm_destination(tty,home,m,'archive '+str(path))
                    if not plan:continue
                    result=import_project(home,path,plan['id'],plan['repo'])
                else:
                    matches=[p for p in peers if choice.casefold()==p['name'].casefold()]
                    if choice.isdigit() and 1<=int(choice)<=len(peers):p=peers[int(choice)-1]
                    elif len(matches)==1:p=matches[0]
                    elif len(matches)>1:
                        print('Several computers have this name. Choose its number.',file=tty);continue
                    else:
                        if choice.isdigit():print('Choose a number from the source list.',file=tty);continue
                        p=manual_source(ask(tty,'Source address (user@hostname or IP; optional :port)') if choice.lower()=='m' else choice)
                    user=p['user'];host=p['host'];port=p['port']
                    print(f"\nConnecting to {p['name']} as {user}...",file=tty,flush=True)
                    cat=source_catalog(home,host,user,port,p['instance']);projects=cat['projects']
                    print(f"\nCopy from: {cat['name']} ({host}), account {user}",file=tty)
                    if not projects:
                        print(f'No projects registered for this account on {cat["name"]}. Choose another source or use M with the account that owns the project.',file=tty);continue
                    item=choose_project(tty,projects)
                    if not item:continue
                    m={'project_id':item['id'],'repo_name':item['repo_name'],'project_name':item['name'],'transfer_id':'pending','entries':{},'source_host':host}
                    plan=confirm_destination(tty,home,m,cat['name'])
                    if not plan:continue
                    result=pull(home,host,user,port,item['id'],plan['repo'],plan['id'],cat['instance'],True)
                print(f"\nImported {plan['name']} to this computer.\nRepository: {plan['repo']}\nMercury history: {plan['collab']}",file=tty,flush=True)
                if environment_notice(result):print(environment_notice(result),file=tty,flush=True)
                print(result['id']);return
            except (TransferError,OSError,ValueError,subprocess.TimeoutExpired) as e:
                print('\nUnable to import: '+str(e)+'\nReview the error above, then retry or choose another project.',file=tty,flush=True)


def main():
    parser=argparse.ArgumentParser(description='Verified Mercury project transfer over SSH')
    parser.add_argument('--home',required=True);sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('catalog');sub.add_parser('rpc');sub.add_parser('browse')
    a=sub.add_parser('advertise');a.add_argument('--parent-pid',type=int)
    d=sub.add_parser('discover');d.add_argument('--seconds',type=float,default=2)
    e=sub.add_parser('export');e.add_argument('id');e.add_argument('--output',required=True);e.add_argument('--checkpoint',action='store_true')
    i=sub.add_parser('import');i.add_argument('archive');i.add_argument('--id');i.add_argument('--repo');i.add_argument('--dry-run',action='store_true')
    r=sub.add_parser('recover');r.add_argument('token')
    p=sub.add_parser('pull');p.add_argument('host');p.add_argument('id');p.add_argument('--user',default=getpass.getuser());p.add_argument('--port',type=int,default=22);p.add_argument('--repo');p.add_argument('--new-id');p.add_argument('--checkpoint',action='store_true')
    args=parser.parse_args();home=Path(args.home).resolve()
    if args.command=='export':output(export_project(home,args.id,args.output,args.checkpoint))
    elif args.command=='import':output(import_project(home,args.archive,args.id,args.repo,args.dry_run))
    elif args.command=='catalog':output(catalog(home))
    elif args.command=='rpc':output(rpc(home))
    elif args.command=='advertise':advertise(home,args.parent_pid)
    elif args.command=='discover':output(discover(home,args.seconds))
    elif args.command=='browse':browse(home)
    elif args.command=='recover':output(recover(home,args.token))
    elif args.command=='pull':output(pull(home,args.host,args.user,args.port,args.id,args.repo,args.new_id,save=args.checkpoint))

if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:print('mercury transfer: cancelled; source retained',file=sys.stderr);sys.exit(130)
    except (TransferError,OSError,ValueError,KeyError,TypeError,AttributeError,tarfile.TarError,subprocess.TimeoutExpired) as e:
        print('mercury transfer: '+str(e),file=sys.stderr);sys.exit(2)
