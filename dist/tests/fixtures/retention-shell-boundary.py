"""Lifetime descriptors must stay out of shell orchestration; isolated mechanism controls."""
from pathlib import Path
import ast,fcntl,json,os,re,subprocess,sys,tempfile
ROOT=Path(sys.argv[1]).resolve();passed=failed=0
fixture=ROOT/'tests/fixtures/project-producers.py';prefix,marker,_=fixture.read_text().partition('\nvariants=');assert marker
ns={'__name__':'fixture_definitions'};exec(compile(prefix,str(fixture),'exec'),ns);Fixture=ns['Fixture']
def check(label,ok,detail=''):
    global passed,failed
    if ok:passed+=1
    else:failed+=1
    print(('PASS ' if ok else 'FAIL ')+label+(' -- '+str(detail)[-1200:] if not ok else ''),flush=True)

# Load only the lexical tripwire definition, never execute the other fixture corpus.
path=ROOT/'tests/fixtures/project-boundaries.py';tree=ast.parse(path.read_text())
fn=next((n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='retention_shell_edges'),None)
check('retention-shell/tripwire-present',fn is not None)
scope={'re':re,'Path':Path}
if fn:exec(compile(ast.Module(body=[fn],type_ignores=[]),str(path),'exec'),scope)
edges=scope.get('retention_shell_edges',lambda root:[])
check('retention-shell/live-sources-clear',not edges(ROOT),edges(ROOT))
bad=[
 ('bin/new-caller','#!/usr/bin/env bash\nexport MERCURY_TEAM_LIFETIME_FD=9\n'),
 ('bin/new-caller','#!/bin/sh\nexec 9>&"$MERCURY_TEAM_LIFETIME_FD"\n'),
 ('bin/new-caller','#!/usr/bin/env -S bash -e\nprintf "%s" "${MERCURY_TEAM_LIFETIME_FD}"\n'),
 ('packaging/sourced.sh','writer=${MERCURY_TEAM_LIFETIME_FD}\n'),
 ('templates/workspace/generic/helper.sh','env MERCURY_TEAM_LIFETIME_FD=9 bash helper\n'),
 ('bin/new-caller','#!/bin/dash\nprintf "%s" "MERCURY_TEAM_LIFETIME_FD"\n'),
 ('bin/new-caller','#!/bin/zsh\n# MERCURY_TEAM_LIFETIME_FD is also a review edge in comments\n'),
 ('bin/new-caller','#!/bin/ksh\nname=MERCURY_TEAM_LIFETIME_FD\n'),
]
good=[
 ('bin/current-caller','#!/usr/bin/env bash\nfd=${MERCURY_TEAM_LOCK_FD:-}\n'),
 ('packaging/native.pl','#!/usr/bin/env perl\n$ENV{MERCURY_TEAM_LIFETIME_FD}=9;\n'),
 ('packaging/native.py','#!/usr/bin/env python3\nname="MERCURY_TEAM_LIFETIME_FD"\n'),
 ('packaging/contract.md','# MERCURY_TEAM_LIFETIME_FD is reserved, not implemented\n'),
]
for kind,rows in (('catches',bad),('allows',good)):
    for index,(relative,source) in enumerate(rows):
        with tempfile.TemporaryDirectory(prefix='mrs-edge-') as td:
            root=Path(td);target=root/relative;target.parent.mkdir(parents=True);target.write_text(source)
            found=edges(root);check(f'retention-shell/{kind}/{index}',((relative,'lifetime-writer') in found) if kind=='catches' else not found,found)

INSPECT=r'''
from pathlib import Path
import fcntl,json,os,sys
tag,team,writer,inode,extra=sys.argv[1:];c=Path(os.environ['MERCURY_COLLAB']);wanted=(c/'state/team.lock').stat();seen={};flags={}
for key,number in [('team',int(team)),('writer',int(writer)),('extra',int(extra))]:
    try:
        s=os.fstat(number)
        same=((s.st_dev,s.st_ino)==(wanted.st_dev,wanted.st_ino) if key=='team' else s.st_ino==int(inode) if key=='writer' else s.st_ino==(Path(os.environ['HOME'])/'shell-opened').stat().st_ino)
        seen[key]=same;flags[key]=os.get_inheritable(number) if same else None
    except (OSError,ValueError):seen[key]=False;flags[key]=None
with (c/'state/team.lock').open('r+') as h:
    try:fcntl.flock(h,fcntl.LOCK_EX|fcntl.LOCK_NB);available=True
    except BlockingIOError:available=False
print(json.dumps(dict(kind=tag,seen=seen,inheritable=flags,exclusive_available=available,writer_env='MERCURY_TEAM_LIFETIME_FD' in os.environ)),flush=True)
'''
MUTATOR=r'''
use strict;use warnings;use Fcntl qw(F_GETFD F_SETFD FD_CLOEXEC);use JSON::PP;
my @handles;my @flags;
for my $fd (@ARGV) {
 open(my $h,"<&=$fd") or die "attach: $!";die 'wrong descriptor' unless fileno($h)==$fd;
 defined(fcntl($h,F_SETFD,FD_CLOEXEC)) or die "set: $!";
 push @flags,0+fcntl($h,F_GETFD,0);push @handles,$h;
}
print JSON::PP->new->encode({kind=>'child-flags',flags=>\@flags}),"\n";
'''
SHELL=r'''
set -eu
exec {extra_fd}<"$HOME/shell-opened"
python3 -B "$1" before "$MERCURY_TEAM_LOCK_FD" "$MERCURY_TEAM_LIFETIME_FD" "$3" "$extra_fd"
perl "$2" "$MERCURY_TEAM_LOCK_FD" "$MERCURY_TEAM_LIFETIME_FD" "$extra_fd"
python3 -B "$1" after "$MERCURY_TEAM_LOCK_FD" "$MERCURY_TEAM_LIFETIME_FD" "$3" "$extra_fd"
'''
PERL=r'''
use strict;use warnings;use Fcntl qw(F_GETFD F_SETFD FD_CLOEXEC);use JSON::PP;
my($inspect,$route)=@ARGV;my $fd=$ENV{MERCURY_TEAM_LOCK_FD};open(my $team,"<&=$fd") or die $!;
die 'wrong team descriptor' unless fileno($team)==$fd;
pipe(my $read,my $write) or die $!;
my @defaults=map {0+fcntl($_,F_GETFD,0)} ($read,$write);my $ino=(stat($write))[1];
for my $h ($team,$write) {defined(fcntl($h,F_SETFD,FD_CLOEXEC)) or die $!}
my @protected=map {0+fcntl($_,F_GETFD,0)} ($team,$write);
if($route eq 'intended') {
 for my $h ($team,$write) {defined(fcntl($h,F_SETFD,0)) or die $!}
 $ENV{MERCURY_TEAM_LIFETIME_FD}=fileno($write);
} else {delete @ENV{qw(MERCURY_TEAM_LOCK_FD MERCURY_TEAM_LIFETIME_FD MERCURY_TRANSACTION_FD)}}
$|=1;print JSON::PP->new->encode({kind=>'perl-default',max_system_fd=>$^F,defaults=>\@defaults,protected=>\@protected}),"\n";
my @cmd=('python3','-B',$inspect,'perl-'.$route,fileno($team),fileno($write),$ino,-1);
@cmd=('bash','-c','exec "$@"','_',@cmd) if $route eq 'shell';
exec {$cmd[0]} @cmd;die "exec: $!";
'''

for mode in ('0','1'):
    for route in ('bash-child-fcntl','perl-shell','perl-intended'):
        with tempfile.TemporaryDirectory(prefix='mrs-physical-') as td:
            f=Fixture(td);f.env.update(PERL_JSON_PP_USE_B=mode,MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_TELEMETRY_DISABLE='1')
            inspect=f.root/'inspect.py';inspect.write_text(INSPECT);(f.root/'shell-opened').write_text('fixture\n');before=f.snapshot();r=w=None
            try:
                if route=='bash-child-fcntl':
                    r,w=os.pipe();f.env['MERCURY_TEAM_LIFETIME_FD']=str(w)
                    mutator=f.root/'flags.pl';mutator.write_text(MUTATOR);script=f.root/'shell.sh';script.write_text(SHELL)
                    cmd=['bash',script,inspect,mutator,str(os.fstat(w).st_ino)];extra=dict(pass_fds=(w,))
                else:
                    driver=f.root/'native.pl';driver.write_text(PERL);cmd=['perl',driver,inspect,route.split('-')[1]];extra={}
                result=f.run(['perl',ROOT/'packaging/bound-exec.pl',f.c,'--',*cmd],**extra)
                rows=[json.loads(s) for s in result.stdout.splitlines()];label=mode+'/'+route
                check(label+'/clean',result.returncode==0 and not result.stderr,(result.returncode,result.stdout,result.stderr))
                if route=='bash-child-fcntl':
                    first,child,last=rows
                    expected=dict(team=True,writer=True,extra=True)
                    check(label+'/shell-inherited',first['seen']==expected and first['inheritable']==expected,first)
                    check(label+'/child-set-cloexec',child==dict(kind='child-flags',flags=[1,1,1]),child)
                    check(label+'/parent-unchanged',last['seen']==expected and last['inheritable']==expected,last)
                    check(label+'/shell-still-holds-sh',not first['exclusive_available'] and not last['exclusive_available'])
                else:
                    defaults,observed=rows;intended=route=='perl-intended'
                    check(label+'/default-cloexec',defaults['max_system_fd']==2 and defaults['defaults']==[1,1],defaults)
                    check(label+'/explicit-reapply',defaults['protected']==[1,1],defaults)
                    check(label+'/transfer',observed['seen']==dict(team=intended,writer=intended,extra=False),observed)
                    check(label+'/lock-lifetime',observed['exclusive_available']==(not intended),observed)
                    check(label+'/environment',observed['writer_env']==intended,observed)
                check(label+'/project-unchanged',before==f.snapshot() and not f.sent())
                with (f.s/'team.lock').open('r+') as h:
                    try:fcntl.flock(h,fcntl.LOCK_EX|fcntl.LOCK_NB);available=True
                    except BlockingIOError:available=False
                check(label+'/released',available)
                print('OBS '+json.dumps(dict(scenario=label,returncode=result.returncode,stderr=result.stderr,rows=rows,project_unchanged=before==f.snapshot(),exclusive_available_after=available)),flush=True)
            finally:
                for fd in (r,w):
                    if fd is not None:os.close(fd)
print(f'Retention shell boundary: {passed} passed, {failed} failed');raise SystemExit(bool(failed))
