import subprocess,sys
from pathlib import Path
root=Path(sys.argv[1])
rule='─'*64
def ready(screen,kind='symi',mode='startup'):
    return subprocess.run(['perl',root/'packaging/antigravity-screen.pl',kind,mode],input=screen,text=True,capture_output=True).stdout.strip()=='idle auto'
screen=f'Welcome to SYMI CLI\nNew session · Local workspace\n\n{rule}\n\n{rule}\nModel · /repo · context — · Ready\n\n'
assert ready(screen)
for bad in [screen.replace('Ready','Busy'), screen+'Sign in',screen.replace('New session','Sign in\nNew session').replace('workspace','workspace\nConfirm access'),screen.replace('Welcome','Setup'),screen.replace('─\n\n─','─\nmy draft\n─'),screen.replace('─\n\n─','─\n\n\n─'),screen.replace('─','-',1)]:
    assert not ready(bad),bad
assert ready(screen.replace('Welcome','Reply'),'symi','wake')
for f in (root/'tests/fixtures/antigravity').glob('*.txt'):
    result=ready(f.read_text(),'antigravity','wake')
    if 'idle-after-reply' in f.name: assert result
    if f.name.startswith(('draft','busy','trust','signin','exit','slash','transient')): assert not result,f
print('PASS onboarding screen checks')
def owned(rows,text):
    rendered=screen.replace(rule+'\n\n'+rule,rule+'\n'+rows+'\n'+rule)
    return subprocess.run(['perl',root/'packaging/antigravity-screen.pl','symi','startup','',text],input=rendered,text=True,capture_output=True).stdout.strip()=='owned auto'
line='Read and follow /example/path'
assert owned(line,line)
assert owned('Read and follow\n/example/path',line)
assert owned('Read and follow /ex\nample/path',line)
for other in ('',line+' edited','prefix '+line,line+'\n','\n'+line,'follow /example/path'):
    assert not owned(other,line)
print('PASS exact Symi editor confirmation')
