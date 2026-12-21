from pathlib import Path
import sys,tempfile,subprocess,shutil,os,tarfile,hashlib,re,json,io
root=Path(__file__).resolve().parents[1]
os.chdir(root)
sh=shutil.which('sh') or str(Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/native/git/usr/bin/sh.exe')
env=dict(os.environ,PATH=str(Path(sh).parent)+os.pathsep+os.environ['PATH'])
def sha(b):return hashlib.sha256(b).hexdigest()
for line in Path('SHA256SUMS').read_text().splitlines():
 h,n=line.split('  ')
 assert sha(Path(n).read_bytes())==h
script=Path('install.sh').read_text('utf8')
assert sha(script.encode()) in Path('README.md').read_text('utf8')
subprocess.run([sh,'-n'],input=script.encode(),env=env,check=True)
for edition in ('full','mini','compact'):
 p=Path('release',edition+'.tgz')
 assert sha(p.read_bytes()) in script
 with tarfile.open(p) as t:
  files=t.getnames()
  for f in files:
   assert f.startswith('EasyRouter/') and '..' not in f.split('/')
   assert not f.endswith(('.dpapi','.hosts','.key','.db','.conf','vpn.json'))
   if f.endswith('.py'):compile(t.extractfile(f).read(),f,'exec')
  for l in t.extractfile('EasyRouter/SHA256SUMS').read().decode().splitlines():
   digest,name=l.split('  ')
   assert digest==sha(t.extractfile('EasyRouter/'+name).read())
  assert ('EasyRouter/manager.py' in files)==(edition=='full')
  assert ('EasyRouter/mini/ermini.uc' in files)==(edition=='mini')
  assert ('EasyRouter/extras/compact.html' in files)==(edition=='compact')
with tempfile.TemporaryDirectory() as td:
 d=Path(td)
 select=Path('installer/select.sh').read_text('utf8')
 for path in ['/etc/','/usr/','/www/']:select=select.replace(path,'./mock'+path)
 pre='set -eu\ndie(){ exit 19; }\napk(){ return "$missing"; }\naction=install\nmissing=1\n'+select+'\n'
 cases=[(151652,496640,1,'full'),(65536,112640,1,'full'),(15000,113000,1,'mini'),(3072,55296,1,'mini'),(2048,61440,0,'mini'),(2048,61440,1,'compact'),(30000,53000,0,'compact'),(1023,500000,1,'stop')]
 for space,ram,missing,expected in cases:
  proc=subprocess.run([sh],cwd=d,env=env,input=(pre+f'space={space};ram={ram};missing={missing};choose;echo "$edition"\n').encode(),capture_output=True)
  got='stop' if proc.returncode==19 else proc.stdout.decode().strip()
  assert got==expected,(proc.stderr,space,ram,got)
  print(space,ram,got)
 for marker,edition in [('mock/usr/share/rpcd/ucode/ermini','mini'),('mock/etc/easyui/origin16','full'),('mock/www/easy/index.html','compact')]:
  f=d/marker;f.parent.mkdir(parents=True,exist_ok=True);f.write_text('EasyRouter Compact')
  subprocess.run([sh],input=(pre+'space=1200;ram=500000;choose;test "$edition" = '+edition+'\n').encode(),cwd=d,env=env,check=True)
  f.unlink()
 fetch=script[script.index('case "$edition" in'):script.index('# Included by build_cudy.py.')]
 for edition in ('mini','full','compact'):
  for damage in (0,1):
   with tempfile.TemporaryDirectory() as wd:
    src=Path(wd,'payload')
    src.write_bytes(b'bad' if damage else Path('release',edition+'.tgz').read_bytes())
    s='set -eu\nwork=$PWD\ndie(){ exit 19; }\nwget(){ test "$3" = "https://raw.githubusercontent.com/smer4smer4-web/EasyRouter/main/release/$edition.tgz" && cp payload "$2"; }\nedition='+edition+'\n'+fetch
    if not shutil.which("sha256sum",path=env["PATH"]):
     helper=Path(wd,'verify.py')
     helper.write_text("import sys,hashlib,pathlib\nlines=sys.stdin if sys.argv[1]=='-' else open(sys.argv[1])\nfor line in lines:\n h,p=line.strip().split('  ',1)\n if hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()!=h:sys.exit(1)\n")
     s='sha256sum(){ "'+Path(sys.executable).as_posix()+'" "'+helper.as_posix()+'" "$2"; }\n'+s
    proc=subprocess.run([sh],input=s.encode(),cwd=wd,env=env,capture_output=True)
    assert proc.returncode==(19 if damage else 0),(edition,proc.stderr[:300])
    if damage:assert not Path(wd,'EasyRouter').exists()
 print('Preservation, downloads and corrupt archives OK')
