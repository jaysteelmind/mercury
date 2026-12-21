#!/usr/bin/env python3
"""Explicit development build. Never invoked by launch, update or package export."""
from pathlib import Path
import argparse,hashlib,json,os,platform,shutil,signal,struct,subprocess,sys

N=Path(__file__).resolve().parent
SOURCE_ROOT=N.parent.parent
MAX_IMAGE=65536
FLAGS=['-std=c11','-O2','-Wall','-Wextra','-Werror','-ffreestanding','-fno-builtin',
       '-fno-stack-protector','-fno-tree-loop-distribute-patterns','-fno-pic','-fno-pie',
       '-fno-asynchronous-unwind-tables','-fno-unwind-tables','-fno-ident',
       '-nostdlib','-nostartfiles','-nodefaultlibs','-static','-no-pie',
       '-Wl,--build-id=none,--no-undefined,-z,noexecstack,-z,separate-code,-e,_start']
SOURCES=['start-linux-x86_64.S','retention-client-core.c','retention-client.c','retention-client-io.c','retention-client.h']

def sha(data):return hashlib.sha256(data).hexdigest()
def inspect_elf(path,max_image=MAX_IMAGE):
    return inspect_elf_bytes(Path(path).read_bytes(),max_image)

def inspect_elf_bytes(data,max_image=MAX_IMAGE):
    """Reject everything outside this deliberately small development profile."""
    if max_image not in (65536,131072):raise ValueError("native image profile")
    if not 64<=len(data)<=max_image:raise ValueError('native image size')
    h=struct.unpack_from('<16sHHIQQQIHHHHHH',data)
    if h[0]!=b'\x7fELF\x02\x01\x01'+b'\0'*9 or h[1:4]!=(2,62,1) or h[7]!=0 or h[8]!=64:raise ValueError('native ELF ABI')
    if h[9]!=56 or not 1<=h[10]<=16 or h[5]<64 or h[5]+h[9]*h[10]>len(data):raise ValueError('native program table')
    loads=[];stack=0;entry=False
    for i in range(h[10]):
        p=struct.unpack_from('<IIQQQQQQ',data,h[5]+i*h[9]);kind,flags,offset,vaddr,_,filesz,memsz,align=p
        if kind not in (0,1,6,0x6474e551,0x6474e552):raise ValueError('runtime program header')
        if offset+filesz>len(data) or flags&~7 or flags&3==3:raise ValueError('native segment flags or bounds')
        if kind==0x6474e551:
            stack+=1
            if flags&1 or filesz or memsz:raise ValueError('executable or nonempty stack header')
        if kind==1:
            if filesz>memsz or memsz>1048576 or vaddr+memsz>1<<64:raise ValueError('native memory bounds')
            if align not in (1,4096) or offset%align!=vaddr%align:raise ValueError('native segment alignment')
            loads.append((vaddr,vaddr+memsz))
            if flags&1 and vaddr<=h[4]<vaddr+filesz:entry=True
    if stack!=1 or not entry or not loads or sum(b-a for a,b in loads)>1048576:raise ValueError('native entry or stack')
    for i,(a,b) in enumerate(sorted(loads)):
        if i and a<sorted(loads)[i-1][1]:raise ValueError('overlapping native segments')
    if h[11]!=64 or not 1<=h[12]<=64 or h[6]<64 or h[6]+64*h[12]>len(data) or not 0<h[13]<h[12]:raise ValueError('native section table')
    sections=[struct.unpack_from('<IIQQQQIIQQ',data,h[6]+64*i) for i in range(h[12])]
    names=sections[h[13]]
    if names[1]!=3 or names[4]+names[5]>len(data):raise ValueError('native section names')
    strings=data[names[4]:names[4]+names[5]];found=[]
    for s in sections:
        if s[0]>=len(strings):raise ValueError('native section name offset')
        stop=strings.find(b'\0',s[0])
        if stop<0:raise ValueError('native section name terminator')
        name=strings[s[0]:stop].decode('ascii');found.append(name)
        if s[1]!=8 and s[4]+s[5]>len(data):raise ValueError('native section bounds')
        if s[1] in (4,6,9,11,14,15,16) or s[2]&0x400 or s[2]&5==5:raise ValueError('runtime section')
        if name.startswith(('.interp','.dynamic','.dynsym','.dynstr','.rel','.plt','.got','.init','.fini','.tdata','.tbss','.eh_frame')):raise ValueError('runtime section name')
        if s[1]==2:
            if s[9]!=24 or s[5]%24:raise ValueError('native symbols')
            for off in range(s[4],s[4]+s[5],24):
                sym=struct.unpack_from('<IBBHQQ',data,off)
                if sym[0] and sym[3]==0:raise ValueError('undefined native symbol')
    return dict(machine=h[2],type=h[1],bytes=len(data),entry=h[4],program_headers=h[10],sections=found,runtime_dependencies=[])

def command(argv,env,cwd=None):
    p=subprocess.Popen([str(a) for a in argv],cwd=cwd,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
    try:out,err=p.communicate(timeout=15)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid,signal.SIGKILL);p.communicate();raise ValueError('native build command timed out')
    if p.returncode:raise ValueError('native build command failed: '+err.decode('utf-8','replace')[:2000])
    return out.decode('utf-8','strict')

def build(output,compiler):
    if platform.system()!='Linux' or platform.machine()!='x86_64':raise ValueError('unsupported native development target')
    output=Path(output).absolute();parent=output.parent.resolve(strict=True);output=parent/output.name
    if output==SOURCE_ROOT or SOURCE_ROOT in output.parents:raise ValueError('native output must be outside the source/installed tree')
    if output.exists() or output.is_symlink():raise ValueError('native output already exists')
    compiler=Path(compiler)
    if not compiler.is_absolute():raise ValueError('compiler path must be absolute')
    compiler=compiler.resolve(strict=True)
    env={'PATH':'/usr/bin:/bin','LANG':'C','LC_ALL':'C','SOURCE_DATE_EPOCH':'0'}
    version=command([compiler,'--version'],env)
    if command([compiler,'-dumpmachine'],env).strip()!='x86_64-linux-gnu':raise ValueError('unsupported compiler target')
    toolchain=[dict(role='compiler',path=str(compiler),sha256=sha(compiler.read_bytes()),version=version)]
    for role in ('cc1','as','ld'):
        name=command([compiler,'-print-prog-name='+role],env).strip()
        tool=Path(name if '/' in name else (shutil.which(name,path=env['PATH']) or '')).resolve(strict=True)
        tool_version=version if role=='cc1' else command([tool,'--version'],env)
        toolchain.append(dict(role=role,path=str(tool),sha256=sha(tool.read_bytes()),version=tool_version))
    nm=Path('/usr/bin/nm').resolve(strict=True)
    toolchain.append(dict(role='nm',path=str(nm),sha256=sha(nm.read_bytes()),version=command([nm,'--version'],env)))
    frozen_sources={name:(N/name).read_bytes() for name in SOURCES}
    source_rows=[dict(path=name,sha256=sha(frozen_sources[name])) for name in SOURCES]
    output.mkdir(mode=0o700)
    records=[]
    for label in ('build-a','build-b'):
        directory=output/label;directory.mkdir(mode=0o700);target=directory/'retention-client'
        for name,data in frozen_sources.items():(directory/name).write_bytes(data)
        command([compiler,*FLAGS,*SOURCES[:-1],'-o',target],env,cwd=directory)
        target.chmod(0o755);elf=inspect_elf(target)
        undefined=command([nm,'-u',target],env)
        if undefined.strip():raise ValueError('undefined native symbols')
        records.append(dict(name=label,sha256=sha(target.read_bytes()),bytes=target.stat().st_size))
    if records[0]['sha256']!=records[1]['sha256']:raise ValueError('native builds differ')
    for row in source_rows:
        if sha((N/row['path']).read_bytes())!=row['sha256']:raise ValueError('native source changed during build')
    for row in toolchain:
        if sha(Path(row['path']).read_bytes())!=row['sha256']:raise ValueError('native tool changed during build')
    shutil.copy2(output/'build-a/retention-client',output/'retention-client')
    record=dict(format='mercury-native-development-v1',target='linux-x86_64',sources=source_rows,
                recipe_sha256=sha(Path(__file__).read_bytes()),flags=FLAGS,toolchain=toolchain,
                builds=records,reproducible=True,elf=elf,undefined_symbols=[],runtime_qualified=False,
                production_entry='unavailable')
    (output/'manifest.json').write_text(json.dumps(record,indent=2)+'\n')
    return record

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',required=True);parser.add_argument('--cc',default='/usr/bin/gcc');args=parser.parse_args()
    try:
        result=build(args.output,args.cc)
        print(json.dumps(dict(output=str(Path(args.output).absolute()),sha256=result['builds'][0]['sha256'],bytes=result['elf']['bytes'],reproducible=True,runtime_qualified=False)))
    except (OSError,ValueError,UnicodeError) as error:
        print('native build refused: '+str(error),file=sys.stderr);raise SystemExit(2)
