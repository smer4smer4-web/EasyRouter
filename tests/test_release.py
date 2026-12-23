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
 detect=Path('installer/detect.sh').read_text('utf8').replace('/etc/easyui/origin16','./origin16')
 manager=Path('src/manager.py').read_text('utf8')
 def need(ok,msg):
  if not ok:raise ValueError(msg)
 scope=dict(json=json,re=re,need=need,out=lambda *a:'',os=os,read=lambda path:page)
 exec(manager[manager.index('def easy_start'):manager.index('def verify_web_cudy')],scope)
 legacy=b'<meta http-equiv="refresh" content="0; url=/easy/">\n<a href="/cgi-bin/luci/admin/status/overview">OpenWrt</a>'
 def start_ok(edition):
  return subprocess.run([sh],cwd=d,env=env,input=(detect+'\nedition='+edition+'\nknown_start index.html\n').encode()).returncode==0
 (d/'index.html').write_bytes(legacy)
 assert not start_ok('full')
 (d/'origin16').touch()
 assert not start_ok('mini')
 for page,ok in [(legacy,True),(legacy.replace(b'url=',b'URL='),True),(legacy.replace(b'/easy/',b'/easy/other'),False),(b'<p>url=/easy/</p>',False),(b'URL=/cgi-bin/luci/',True)]:
  (d/'index.html').write_bytes(page)
  assert start_ok('full')==ok
  items={}
  try:scope['web_cudy'](items)
  except ValueError:assert not ok
  else:
   assert ok and scope['easy_start'](items['www/index.html'][0])
   if page==legacy:assert items['www/index.html'][0]==legacy
 page=legacy
 files={'/www/index.html':page,'/usr/share/luci/menu.d/easyui.json':b'{"admin/easyui":{"action":{"type":"view","path":"easyui/redirect"}}}', '/www/luci-static/resources/view/easyui/redirect.js':b"window.location.href = '/easy/';"}
 scope['read']=files.__getitem__
 items={}
 scope['web_cudy'](items)
 assert list(items)==['www/index.html'] and scope['legacy_luci']()
 files.pop('/www/luci-static/resources/view/easyui/redirect.js')
 assert not scope['legacy_luci']()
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
    s='set -eu\nwork=$PWD\ndie(){ exit 19; }\nwget(){ test "$3" = "https://raw.githubusercontent.com/smer4smer4-web/EasyRouter/main/release/$edition.tgz?v=$expected" && cp payload "$2"; }\nedition='+edition+'\n'+fetch
    if not shutil.which("sha256sum",path=env["PATH"]):
     helper=Path(wd,'verify.py')
     helper.write_text("import sys,hashlib,pathlib\nlines=sys.stdin if sys.argv[1]=='-' else open(sys.argv[1])\nfor line in lines:\n h,p=line.strip().split('  ',1)\n if hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()!=h:sys.exit(1)\n")
     s='sha256sum(){ "'+Path(sys.executable).as_posix()+'" "'+helper.as_posix()+'" "$2"; }\n'+s
    proc=subprocess.run([sh],input=s.encode(),cwd=wd,env=env,capture_output=True)
    assert proc.returncode==(19 if damage else 0),(edition,proc.stderr[:300])
    if damage:assert not Path(wd,'EasyRouter').exists()
 print('Preservation, downloads and corrupt archives OK')

entry=Path('get').read_text('utf8')
assert 'wget -O- https://raw.githubusercontent.com/smer4smer4-web/EasyRouter/main/get | sh\n' in Path('README.md').read_text('utf8')
subprocess.run([sh,'-n'],input=entry.encode(),env=env,check=True)
with tempfile.TemporaryDirectory() as td:
 d=Path(td)
 mock='echo "\x24{1:-install}" > ../ran\n'
 (d/'installer').write_text(mock,newline='\n')
 (d/'manifest').write_text(sha(mock.encode())+'  install.sh\n',newline='\n')
 pre="""wget(){
 case "$3" in
  */SHA256SUMS?t=*) cp ../manifest "$2";;
  */install.sh?v=*) cp ../installer "$2";;
  *) return 1;;
 esac
}
"""
 if not shutil.which("sha256sum",path=env["PATH"]):
  (d/'verify.py').write_text("import sys,hashlib,pathlib\nh=sys.stdin.read().split()[0]\nsys.exit(hashlib.sha256(pathlib.Path('install.sh').read_bytes()).hexdigest()!=h)\n")
  pre+='sha256sum(){ "'+Path(sys.executable).as_posix()+'" ../verify.py; }\n'
 entry=entry.replace('/tmp/easy-get.', '"$PWD"/easy-get.').replace("trap 'rm -f","trap 'cd ..; rm -f")
 for op in ('install','plan','check','verify','broken','truncated'):
  if op=='broken':(d/'installer').write_text('echo broken > ../ran\n')
  cmd=pre+(entry if op!='truncated' else entry.rsplit('}',1)[0])
  r=subprocess.run([sh,'-s','--']+([] if op=='install' else [op]),cwd=d,input=cmd.encode(),capture_output=True,env=env)
  if op in ('broken','truncated'):
   assert r.returncode and not (d/'ran').exists(),r.stderr
  else:
   assert r.returncode==0 and (d/'ran').read_text().strip()==op,r.stderr
   (d/'ran').unlink()
 print('Stable URL, default install, diagnostics, bad digest and truncation OK')
