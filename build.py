"""Build the public installer and standalone Windows bundle. Requires Python 3.10+."""
import base64,gzip,hashlib,io,os,tarfile,sys
from pathlib import Path
os.chdir(Path(__file__).resolve().parent)
repo='smer4smer4-web/EasyRouter'
base=f'https://raw.githubusercontent.com/{repo}/main'
dest=Path('release')
dest.mkdir(exist_ok=True)
def digest(b):return hashlib.sha256(b).hexdigest()
def source(n):return Path('installer',n).read_text('utf8')
def bundle(edition):
 files={}
 for name in Path('sources.txt').read_text('utf8').splitlines():
  f=Path('src',name)
  assert f.resolve().is_relative_to(Path('src').resolve()) and not f.is_symlink()
  if edition=='compact' and not name.startswith('extras/'):continue
  if edition=='mini' and not name.startswith(('mini/','extras/easyrouter-','awg-openwrt-feed.pem')):continue
  if edition=='full' and name.startswith(('mini/','extras/compact')):continue
  files[name]=f.read_bytes()
 if edition!='compact':
  assert digest(files['awg-openwrt-feed.pem'])=='a71810e45492ceee99df86a72e05c78400d04c3159cc6145a23824cd66e0a239'
 if 'manager.py' in files:files['files/usr/libexec/er16/restore17.py']=files['manager.py']
 files['SHA256SUMS']=''.join(f'{digest(b)}  {n}\n' for n,b in sorted(files.items())).encode()
 data=io.BytesIO()
 with gzip.GzipFile(fileobj=data,mode='wb',mtime=0) as gz:
  with tarfile.open(fileobj=gz,mode='w',format=tarfile.GNU_FORMAT) as t:
   for n,b in sorted(files.items()):
    info=tarfile.TarInfo('EasyRouter/'+n)
    info.size=len(b)
    info.mode=0o755 if b.startswith(b'#!') else 0o644
    t.addfile(info,io.BytesIO(b))
 return data.getvalue()
def assemble(fetch):
 h=source('header.sh')
 for name in ['detect','select','packages','compact','mini','fetch']:
  tag='# INCLUDE '+name.upper()
  assert h.count(tag)==1
  h=h.replace(tag,fetch if name=='fetch' else source(name+'.sh'))
 return h.rstrip()+'\n'
def build():
 fetch='case "$edition" in\n'
 for kind in ['full','mini','compact']:
  b=bundle(kind)
  (dest/(kind+'.tgz')).write_bytes(b)
  fetch+=f' {kind}) expected={digest(b)};;\n'
  print(kind,len(b))
 fetch+=''' *) die "Неизвестный пакет";;
esac
cd "$work"
wget -O app.tgz "BASE/release/$edition.tgz?v=$expected" || die "Не удалось получить пакет с GitHub"
echo "$expected  app.tgz" | sha256sum -c - || die "Ошибка SHA-256. Повторите с актуальным install.sh"'''.replace('BASE',base)
 script=assemble(fetch).encode()
 Path('install.sh').write_bytes(script)
 payload=bundle('all')
 offline=assemble('tail -n +PAYLOADLINE "$0" >"$work/app.tgz"\ncd "$work"\necho "DIGEST  app.tgz" | sha256sum -c - || die "Ошибка SHA-256"')
 offline=offline.replace('PAYLOADLINE',str(offline.count('\n')+1)).replace('DIGEST',digest(payload)).encode()+payload
 ps=source('windows.ps1').replace('PAYLOAD64',base64.b64encode(offline).decode()).replace('DIGEST',digest(offline))
 (dest/'Install-EasyRouter.ps1').write_text(ps,'utf-8-sig',newline='\r\n')
 Path('get').write_text(source('get.sh').replace('@@BASE@@',base),'utf8',newline='\n')
 names=[Path('install.sh'),Path('get')]+[dest/n for n in ('full.tgz','mini.tgz','compact.tgz','Install-EasyRouter.ps1')]
 Path('SHA256SUMS').write_text(''.join(f'{digest(p.read_bytes())}  {p.as_posix()}\n' for p in names),newline='\n')
 cmd='(set -e; f=$(mktemp /tmp/easy.XXXXXX); trap \x27rm -f "$f"\x27 EXIT; wget -O "$f" '+base+'/install.sh; echo "'+digest(script)+'  $f" | sha256sum -c -; sh "$f" ACTION)'
 short='wget -O- '+base+'/get | sh'
 text=source('README.in.md').replace('@@pinned@@',cmd.replace('ACTION','install'))
 for action in ['plan','check','install','verify']:text=text.replace('@@'+action+'@@',short if action=='install' else short+' -s -- '+action)
 Path('README.md').write_text(text,'utf8',newline='\n')
if __name__=='__main__':build()
