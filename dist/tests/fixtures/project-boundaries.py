"""Project checks at filesystem constructors and observers; disposable bindings only."""
import ast, fcntl, json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve();passed=failed=0
def check(name,ok,detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+name,flush=True)
    else:failed+=1;print('FAIL '+name+' -- '+str(detail)[-1000:],flush=True)
ns={'__name__':'fixture_definitions'}
p=ROOT/'tests/fixtures/project-producers.py'
exec(compile(p.read_text().split('\nvariants=')[0],str(p),'exec'),ns)
Fixture=ns['Fixture']
DRIVER=r'''
use strict;use warnings;use JSON::PP;use Fcntl qw(:DEFAULT :flock);
my($app,$c,$id,$route)=@ARGV;my $j=JSON::PP->new->canonical;my $out;
eval {
 for(qw(roster bootstrap agent-change plan-history)){require "$app/packaging/$_.pl"}
 my($s,$h);
 if($route=~/^held-/ || $route eq 'inherited') {
  sysopen($h,"$c/state/team.lock",O_RDWR) or die $!;
  flock($h,$route eq 'held-shared'?LOCK_SH:LOCK_EX) or die $!;
 }
 if($route=~/^open-(shared|exclusive)$/){$s=MercuryChange::open_store($c,$id,{},$1)}
 elsif($route=~/^held-(shared|exclusive)$/){$s=MercuryChange::held_store($c,$id,{},$h,$1)}
 elsif($route eq 'inherited'){$ENV{MERCURY_TEAM_LOCK_FD}=fileno($h);$s=MercuryChange::inherited_store($c,$id,{})}
 elsif($route eq 'inspect'){$out=MercuryPlanHistory::inspect({collab=>$c,id=>$id},'p')}
 elsif($route eq 'assert-start'){$out={started=>MercuryPlanHistory::assert_start({collab=>$c,id=>$id},'p',undef)}}
 elsif($route eq 'history'){$out={text=>MercuryPlanHistory::history({collab=>$c,id=>$id},'p',undef)}}
 else{die 'unknown fixture route'}
 if($s){MercuryChange::read_current($s);$out={status=>'ok',id=>$s->{id}}}
 1;
} or do {print $j->encode({status=>'refused',error=>"$@"});exit 2};
print $j->encode($out);
'''
def change(f,variant):
    c=f.c;ident='fixture';extra={};p=c/'project.md';s=p.read_text()
    if variant=='empty-id':ident=''
    if variant=='empty-env':extra['MERCURY_PROJECT_ID']=''
    if variant=='stale-env':extra['MERCURY_PROJECT_ID']='old'
    if variant=='argument':ident='other'
    if variant=='record':p.write_text(s.replace('project_id: fixture','project_id: other'))
    if variant=='missing-id':p.write_text(s.replace('project_id: fixture\n',''))
    if variant=='duplicate':p.write_text('project_id: fixture\n'+s)
    if variant=='malformed':p.write_text('not a header\n\n')
    if variant=='oversized':p.write_text('project_id: fixture\nx: '+'x'*66000+'\n\n')
    if variant=='format-file':(f.s/'authority-format.json').write_text('{}')
    if variant=='format-directory':(f.s/'authority').mkdir()
    if variant=='format-header':p.write_text(s.replace('record: project\n','record: project\nauthority_format: 2\n'))
    if variant=='alias':c=f.root/'alias';c.symlink_to(f.c,target_is_directory=True)
    return c,ident,extra
def argv(f,route,c,ident):
    if route in ('status','list'):return ['perl',f.app/'packaging/agent-change-cli.pl',c,ident,route,'--json']
    if route=='panel':return ['perl',f.app/'packaging/panel-state.pl',c,ident]
    if route=='observe':return ['perl',f.app/'packaging/input-observation.pl',c,ident,f.app,'l-one']
    if route=='roster':return ['perl',f.app/'packaging/roster-ids.pl',c,'seats']
    return ['perl','-e',DRIVER,f.app,c,ident,route]

variants=['ordinary','empty-id','empty-env','stale-env','argument','record','missing-id','duplicate','malformed','oversized','format-file','format-directory','format-header','alias']
for route in ['open-shared','open-exclusive','held-shared','held-exclusive','inherited','status','list','inspect','history','assert-start','panel','observe','roster']:
    for variant in variants:
        if route=='roster' and variant in ('empty-id','argument'):continue
        # The panel has an explicit nonempty ID contract at its display CLI.
        if route=='panel' and variant=='empty-id':continue
        with tempfile.TemporaryDirectory(prefix='mpb-') as td:
            f=Fixture(td);c,ident,extra=change(f,variant);before=f.snapshot()
            p=f.run(argv(f,route,c,ident),extra);label=route+'/'+variant
            good=variant in ('ordinary','empty-id','empty-env') or route=='roster' and variant=='alias'
            try:d=json.loads(p.stdout)
            except Exception:d={}
            if route in ('panel','observe','inspect'):
                unavailable=(d.get('history')=='unavailable' if route=='inspect' else d.get('reason')=='project-identity-or-format-unavailable' if route=='observe' else d.get('attention',{}).get('label')=='PROJECT IDENTITY/FORMAT REFUSAL')
                check(label+'/classification',p.returncode==0 and unavailable!=good,(p.returncode,p.stdout,p.stderr))
                if not good:
                    check(label+'/named',bool(re.search(r'mercury project (identity|format):',json.dumps(d))),d)
                    check(label+'/no-ready-data',not d.get('initialization_complete') and not d.get('plan_history') and not d.get('current'),d)
            else:
                check(label+'/exit',p.returncode==(0 if good else 2),(p.returncode,p.stdout,p.stderr))
                if not good:
                    pattern=r'mercury project (identity|format):'
                    if variant=='alias' and route in ('held-shared','held-exclusive','inherited'):pattern+='|physical directory required'
                    check(label+'/named',bool(re.search(pattern,p.stdout+p.stderr)),p.stdout+p.stderr)
            check(label+'/unchanged',f.snapshot()==before)
            check(label+'/no-input',not f.sent(),f.sent())

for route in ['open-shared','open-exclusive','status','inspect','history','assert-start','observe','panel']:
    with tempfile.TemporaryDirectory(prefix='mpb-') as td:
        f=Fixture(td);shutil.rmtree(f.s);c,ident,extra=change(f,'record');before=f.snapshot()
        p=f.run(argv(f,route,c,ident),extra)
        check('missing-state/'+route+'/no-defaults',before==f.snapshot(),p.stdout+p.stderr)
        check('missing-state/'+route+'/refusal','mercury project identity:' in p.stdout+p.stderr,p.stdout+p.stderr)

for route in ['open-shared','open-exclusive','status']:
    with tempfile.TemporaryDirectory(prefix='mpb-') as td:
        f=Fixture(td);before=f.snapshot()
        with (f.s/'team.lock').open('r+') as h:
            fcntl.flock(h,fcntl.LOCK_EX);start=time.monotonic()
            p=f.run(argv(f,route,f.c,'fixture'),{'MERCURY_PROJECT_ID':'old'})
            check('before-busy-lock/'+route,p.returncode==2 and time.monotonic()-start<1 and 'mercury project identity:' in p.stdout+p.stderr,p.stdout+p.stderr)
        check('before-busy-lock/'+route+'/unchanged',f.snapshot()==before)

# Internal queue writers remain disconnected until their team/queue lock protocol
# is separately implemented. This lexical edge tripwire is not a Perl interpreter.
def queue_edges(root):
    allowed={
      'MercuryInputFileStore::with_file':{'packaging/input-store.pl','packaging/input-queue-store.pl'},
      'MercuryInputFileStore::with_existing_file':{'packaging/input-queue-store.pl'},
      'MercuryInputFileStore::with_existing_ledger':{'packaging/input-store.pl'},
      'MercuryInputFileStore::open_locked':set(),
      'MercuryInputQueueStore::enqueue':set(),
      'MercuryInputQueueStore::with_queue':set(),
      'MercuryInputQueueStore::with_existing_queue':{'packaging/input-queue-bridge.pl','packaging/input-request.pl','packaging/input-runtime.pl'},
    }
    # A literal module import is an edge even when its caller uses unqualified
    # symbols or dynamic lookup. This remains a conservative lexical tripwire.
    imports={
      'input-file-store.pl':{'packaging/input-store.pl'},
      'input-store.pl':{'packaging/input-boundary.pl','packaging/input-queue-store.pl'},
      'input-queue-store.pl':{'packaging/input-queue-bridge.pl','packaging/input-request.pl'},
      'input-queue-bridge.pl':{'packaging/input-maintenance.pl','packaging/input-runtime.pl','packaging/input-observation.pl'},
    }
    packages={
      'MercuryInputQueueStore':{'packaging/input-queue-store.pl','packaging/input-queue-bridge.pl','packaging/input-request.pl','packaging/input-runtime.pl'},
      'MercuryInputFileStore':{'packaging/input-file-store.pl','packaging/input-store.pl','packaging/input-queue-store.pl','packaging/input-boundary.pl','packaging/input-request.pl','packaging/input-runtime.pl','packaging/input-maintenance.pl','packaging/input-execution.pl','packaging/input-recovery.pl'},
      'MercuryInputStore':{'packaging/input-store.pl','packaging/input-queue-store.pl','packaging/input-boundary.pl','packaging/input-queue-bridge.pl','packaging/input-request.pl','packaging/input-runtime.pl','packaging/input-maintenance.pl','packaging/input-execution.pl','packaging/input-recovery.pl'},
      'MercuryInputQueueBridge':{'packaging/input-queue-bridge.pl','packaging/input-maintenance.pl','packaging/input-runtime.pl','packaging/input-observation.pl'},
    }
    bad=[]
    for directory in ('bin','packaging'):
        for p in (root/directory).rglob('*'):
            if not p.is_file() or '__pycache__' in p.parts:continue
            try:s=p.read_text()
            except UnicodeDecodeError:continue
            for name,paths in allowed.items():
                if name in s and str(p.relative_to(root)) not in paths:bad.append((str(p.relative_to(root)),name))
            for module in re.findall(r'\b(?:require|use|do)\b[^;]*?\b(input-(?:file-store|queue-store|queue-bridge|store)\.pl)\b',s):
                if str(p.relative_to(root)) not in imports[module]:bad.append((str(p.relative_to(root)),'import:'+module))
            for package,paths in packages.items():
                if re.search(r'\b'+package+r'\s*->|[\x27\x22]'+package+r'[\x27\x22]',s) and str(p.relative_to(root)) not in paths:
                    bad.append((str(p.relative_to(root)),'package:'+package))
    return bad
# Reserved future lifetime-writer marker: shell orchestration cannot receive or
# forward this descriptor. This conservative lexical tripwire is not a shell
# interpreter, descriptor-custody proof, or implementation of retained admission.
def retention_shell_edges(root):
    candidates=set(root.glob('*.sh'))
    for directory in ('bin','packaging','templates'):
        if (root/directory).exists():candidates.update((root/directory).rglob('*'))
    bad=[]
    for path in sorted(candidates):
        if not path.is_file() or '__pycache__' in path.parts:continue
        try:source=path.read_text()
        except UnicodeDecodeError:continue
        first=source.split('\n',1)[0]
        shell=path.suffix=='.sh' or re.match(r'^#![^\n]*(?:/|\s)(?:bash|sh|dash|ksh|zsh)(?:\s|$)',first)
        if shell and re.search(r'\bMERCURY_TEAM_LIFETIME_FD\b',source):
            bad.append((str(path.relative_to(root)),'lifetime-writer'))
    return bad
check('retention-shell/no-lifetime-writer-edges',not retention_shell_edges(ROOT),retention_shell_edges(ROOT))
check('queue/no-new-producer-edges',not queue_edges(ROOT),queue_edges(ROOT))
with tempfile.TemporaryDirectory(prefix='mpb-') as td:
    root=Path(td);(root/'bin').mkdir();(root/'packaging').mkdir()
    for name in ['MercuryInputQueueStore::enqueue','MercuryInputFileStore::open_locked','MercuryInputQueueStore::with_queue']:
        (root/'bin/new-producer').write_text(name+'($ctx);\n')
        check('queue/tripwire-catches/'+name,bool(queue_edges(root)))

# Import-only sources contain no qualified queue calls. Parse them without
# executing their runtime require; the conditional use is deliberately false.
def queue_import_probe(relative,source,label=None):
    with tempfile.TemporaryDirectory(prefix='mpb-import-') as td:
        root=Path(td);(root/'bin').mkdir();(root/'packaging').mkdir()
        path=root/relative;path.write_text(source)
        if label:
            result=subprocess.run(['perl','-c',str(path)],env={'PATH':'/usr/bin:/bin','HOME':td,'TMPDIR':td},text=True,capture_output=True,timeout=5)
            check('queue/import-syntax/'+label,result.returncode==0,result.stderr)
        return queue_edges(root)
for module in ['input-file-store.pl','input-store.pl','input-queue-store.pl','input-queue-bridge.pl']:
    for form,source in [('require',f'require "/fixture/{module}";\n'),
                        ('multiline',f'require\n ("/fixture/{module}");\n'),
                        ('use',f"use if 0, '{module}';\n"),
                        ('do',f'do "/fixture/{module}";\n')]:
        for relative in ['bin/new-producer','packaging/new-producer.pl']:
            label=module+'/'+form+'/'+relative
            errors=queue_import_probe(relative,source,label)
            check('queue/import-catches/'+label,(relative,'import:'+module) in errors,errors)
for package in ('MercuryInputQueueStore','MercuryInputFileStore','MercuryInputStore','MercuryInputQueueBridge'):
    for source in (package+'->can("enqueue");',"'"+package+"'->can('enqueue');",'my $package = "'+package+'";'):
        errors=queue_import_probe('packaging/new-producer.pl',source,package+'/'+source)
        check('queue/package-reference-catches/'+source,bool(errors),errors)
errors=queue_import_probe('packaging/evil.pl','do "$RealBin/input-queue-store.pl"; MercuryInputQueueStore->can("enqueue");','review-do-method')
check('queue/review-do-method-control',bool(errors),errors)
errors=queue_import_probe('packaging/evil.pl','package MercuryInputFileStore; require "/fixture/input-file-store.pl"; with_file();','common-package-loader')
check('queue/common-package-loader-control',bool(errors),errors)
for relative,module in [('packaging/input-store.pl','input-file-store.pl'),
                        ('packaging/input-boundary.pl','input-store.pl'),
                        ('packaging/input-queue-store.pl','input-store.pl'),
                        ('packaging/input-queue-bridge.pl','input-queue-store.pl'),
                        ('packaging/input-request.pl','input-queue-store.pl'),
                        ('packaging/input-maintenance.pl','input-queue-bridge.pl'),
                        ('packaging/input-runtime.pl','input-queue-bridge.pl'),
                        ('packaging/input-observation.pl','input-queue-bridge.pl')]:
    check('queue/import-known/'+relative,not queue_import_probe(relative,f'require "/fixture/{module}";\n'))
for relative,module in [('packaging/input-maintenance.pl','input-store.pl'),
                        ('packaging/input-boundary.pl','input-queue-store.pl'),
                        ('packaging/input-request.pl','input-queue-bridge.pl')]:
    errors=queue_import_probe(relative,f'require "/fixture/{module}";\n')
    check('queue/import-allowlist-is-module-specific/'+module,(relative,'import:'+module) in errors,errors)
copy_lines=''.join(f'copy_file "$SOURCE_ROOT/packaging/{module}" "$target/packaging/{module}" || return 1\n'
                   for module in ['input-store.pl','input-queue-store.pl','input-queue-bridge.pl'])
check('queue/import-copy-list-is-not-an-import',not queue_import_probe('bin/mercury-init',copy_lines))
for module in ['input-store.pl','input-queue-store.pl','input-queue-bridge.pl']:
    errors=queue_import_probe('bin/mercury-init',copy_lines+f'require "/fixture/{module}";\n')
    check('queue/import-copy-file-is-not-exempt/'+module,('bin/mercury-init','import:'+module) in errors,errors)

def literal(path,name):
    return next(ast.literal_eval(n.value) for n in ast.parse(path.read_text()).body if isinstance(n,ast.Assign)
                and any(isinstance(t,ast.Name) and t.id==name for t in n.targets))
SETUP=literal(ROOT/'tests/fixtures/input-observation.py','SETUP')
def ready(f):
    (f.c/'app').mkdir()
    p=f.run(['perl','-e',SETUP,f.app],input=json.dumps({'collab':str(f.c)}))
    assert p.returncode==0,p.stdout+p.stderr
def observed(f,extra=None):
    return f.run(['perl',f.app/'packaging/input-observation.pl',f.c,'fixture',f.c/'app','l-fixture'],extra)
for variant in ['ordinary','stale-env','record','format-file','format-directory','format-header']:
    with tempfile.TemporaryDirectory(prefix='mpb-') as td:
        f=Fixture(td);ready(f);c,ident,extra=change(f,variant);before=f.snapshot()
        with (f.s/'team.lock').open('r+') as held:
            fcntl.flock(held,fcntl.LOCK_EX);start=time.monotonic();p=observed(f,extra);elapsed=time.monotonic()-start
        d=json.loads(p.stdout);good=variant=='ordinary'
        check('ready-observer/'+variant+'/state',d.get('status')==('observed' if good else 'unavailable'),d)
        check('ready-observer/'+variant+'/initialized',bool(d.get('initialization_complete'))==good,d)
        check('ready-observer/'+variant+'/no-authority',d.get('observation_only') is True and d.get('durable') is False,d)
        check('ready-observer/'+variant+'/read-only-nonblocking',elapsed<1 and before==f.snapshot(),elapsed)

def patch(f,name,old,new):
    app=f.root/'patched';shutil.copytree(ROOT/'packaging',app/'packaging');shutil.copytree(ROOT/'bin',app/'bin')
    p=app/'packaging'/name;s=p.read_text()
    assert s.count(old)==1,(name,old,s.count(old));p.write_text(s.replace(old,new));f.app=app;return app
def wait_marker(path,proc):
    end=time.monotonic()+3
    while time.monotonic()<end and not path.exists() and proc.poll() is None:time.sleep(.005)
    return path.exists()
for route,name,anchor in [('panel','panel-state.pl','sub seat_info {'),('observe','input-observation.pl','sub observe_body {')]:
    with tempfile.TemporaryDirectory(prefix='mpb-') as td:
        f=Fixture(td);change(f,'format-file');before=f.snapshot()
        patch(f,name,anchor,anchor+"\n die 'unsafe reader reached before project refusal';")
        p=f.run(argv(f,route,f.c,'fixture'))
        check('early-reader/'+route+'/refuses-before-body','mercury project format:' in p.stdout and 'unsafe reader reached' not in p.stdout+p.stderr,p.stdout+p.stderr)
        check('early-reader/'+route+'/unchanged',before==f.snapshot())
for route in ['open-shared','open-exclusive','panel','observe']:
    for variant in ['record','format-file']:
        with tempfile.TemporaryDirectory(prefix='mpb-') as td:
            f=Fixture(td);marker=f.root/'arrived';release=f.root/'release'
            if route=='observe':ready(f)
            signal='open(my $barrier,\">\",$ENV{MERCURY_FIXTURE_BARRIER}) or die $!;close($barrier);'
            if route.startswith('open-'):
                anchor='    my $end=time()+3;';patch(f,'agent-change.pl',anchor,anchor+'\n    '+signal)
            else:
                wait='while(!-e $ENV{MERCURY_FIXTURE_RELEASE}) {Time::HiRes::sleep(.005)}'
                name,anchor=('panel-state.pl',' $s->{git}=git_state($s->{repo});') if route=='panel' else ('input-observation.pl','    # INPUT_OBSERVATION_FIRST_PASS')
                patch(f,name,anchor,anchor+'\n'+signal+wait)
            args=argv(f,route,f.c,'fixture') if route!='observe' else ['perl',f.app/'packaging/input-observation.pl',f.c,'fixture',f.c/'app','l-fixture']
            with (f.s/'team.lock').open('r+') as held:
                if route.startswith('open-'):fcntl.flock(held,fcntl.LOCK_EX)
                env=f.env|{'MERCURY_FIXTURE_BARRIER':str(marker),'MERCURY_FIXTURE_RELEASE':str(release)}
                proc=subprocess.Popen(list(map(str,args)),env=env,cwd=f.app,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                arrived=wait_marker(marker,proc);check('race/'+route+'/'+variant+'/reached',arrived)
                change(f,variant);before=f.snapshot();release.touch()
                if route.startswith('open-'):fcntl.flock(held,fcntl.LOCK_UN)
                out,err=proc.communicate(timeout=5)
            check('race/'+route+'/'+variant+'/named','mercury project' in out+err,out+err)
            check('race/'+route+'/'+variant+'/no-extra-effects',before==f.snapshot())
            if route=='panel':
                d=json.loads(out)
                check('race/panel/'+variant+'/discard',d.get('stage')=='UNAVAILABLE' and not d.get('plan_history') and not d.get('workflow') and not d.get('last_input') and all(not x.get('kind') for x in d.get('seats',[])),d)
            elif route=='observe':
                d=json.loads(out);check('race/observe/'+variant+'/discard',d.get('reason')=='project-identity-or-format-unavailable' and not d.get('seats') and not d.get('initialization_complete'),d)
            else:check('race/'+route+'/'+variant+'/exit',proc.returncode==2,out+err)

# Short inherited deadlines include the added header work, not just the old body.
SLOW=r'''
use strict;use warnings;use JSON::PP;use Time::HiRes qw(alarm sleep clock_gettime CLOCK_MONOTONIC);
require "$ARGV[0]/packaging/input-observation.pl";require "$ARGV[0]/packaging/bootstrap.pl";
my($app,$c,$route)=@ARGV;my($out,$h);my $j=JSON::PP->new->canonical;
if($route=~/held|inherited/) {require Fcntl;open($h,'+<',"$c/state/team.lock") or die $!;flock($h,Fcntl::LOCK_EX()) or die $!}
my $original=\&MercuryProjectFormat::assert_project;my $calls=0;my $start=clock_gettime(CLOCK_MONOTONIC);
{no warnings 'redefine';local *MercuryProjectFormat::assert_project=sub {$calls++;sleep .3;$original->(@_)};
 eval {
  local $SIG{ALRM}=sub {die 'fixture original deadline'};alarm(.08);
  if($route eq 'observe'){$out=MercuryInputObservation::observe({collab=>$c,id=>'fixture',app_path=>$app,launch_id=>'l-one'},$start+1,undef)}
  elsif($route eq 'held'){$out=MercuryChange::held_store($c,'fixture',{},$h,'exclusive')}
  elsif($route eq 'inherited'){$ENV{MERCURY_TEAM_LOCK_FD}=fileno($h);$out=MercuryChange::inherited_store($c,'fixture',{})}
  else{$out=MercuryChange::open_store($c,'fixture',{},'exclusive')}
  $out={unexpected_success=>1} if $route ne 'observe';
  alarm(0);1;
 } or do{alarm(0);$out={error=>"$@"}};
}
print $j->encode({calls=>$calls,elapsed=>clock_gettime(CLOCK_MONOTONIC)-$start,result=>$out});
'''
for route in ['open','held','inherited','observe']:
    with tempfile.TemporaryDirectory(prefix='mpb-') as td:
        f=Fixture(td);before=f.snapshot();p=f.run(['perl','-e',SLOW,f.app,f.c,route]);d=json.loads(p.stdout)
        check('deadline/'+route,d.get('calls')==1 and .04<d.get('elapsed',9)<.25 and 'deadline' in json.dumps(d),d)
        check('deadline/'+route+'/unchanged',before==f.snapshot())
        with (f.s/'team.lock').open('r+') as h:
            try:fcntl.flock(h,fcntl.LOCK_EX|fcntl.LOCK_NB);free=True
            except BlockingIOError:free=False
        check('deadline/'+route+'/released',free)

print(f'project boundaries: {passed} passed, {failed} failed')
sys.exit(1 if failed else 0)
