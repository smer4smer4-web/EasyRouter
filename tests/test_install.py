from pathlib import Path
import tempfile,subprocess,shutil,os,tarfile,re,io,sys
sys.stdout.reconfigure(encoding="utf-8")
here=Path(__file__).resolve().parent
sh=shutil.which('sh') or str(Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/native/git/usr/bin/sh.exe')
env=dict(os.environ,PATH=str(Path(sh).parent)+os.pathsep+os.environ['PATH'])
payload=(here.parent/'release/mini.tgz').read_bytes()
src=(here.parent/'installer/mini.sh').read_text('utf8')
for a in ['/www/','/etc/','/usr/','/root/','/tmp/']:
 src=src.replace(a,'./sandbox'+a)
src=src.replace('"/$','"./sandbox/$')
assert '"/$f' not in src
pre="""
set -eu
umask 077
die(){ echo "$*" >&2;exit 1; }
clean(){ :; }
sleep(){ :; }
chmod(){ test -s "$2"; }
webcheck(){ :; }
checklan(){ :; }
check_awg(){ :; }
has(){ return 0; }
awg_ready(){ return 0; }
free_k(){ echo 5200; }
ucode(){ :; }
nft(){ :; }
fw4(){ :; }
ip(){ :; }
cmp(){ :; }
apk(){ :; }
uhttpd(){ :; }
rpcd(){ :; }
ubus(){ case "$*" in *get_proto_handlers*) echo '"amneziawg"';; *ermini*status*) echo true;; esac; }
jsonfilter(){ cat; }
uci(){ case "$*" in *'show firewall') echo "firewall.lan.name='lan'";; *'get '*) return 1;;esac; }
work=./sandbox/tmp
space=5200;ram=61000;action=install;edition=mini
"""
with tempfile.TemporaryDirectory() as td:
 with tarfile.open(fileobj=io.BytesIO(payload)) as t:t.extractall(td,filter='data')
 d=Path(td)/'EasyRouter'
 for folder in ['www','root','tmp','etc/init.d','etc/nftables.d','etc/crontabs']:
  (d/'sandbox'/folder).mkdir(parents=True)
 index=d/'sandbox/www/index.html'
 sample='<meta content="0; URL=cgi-bin/luci/"><a href="cgi-bin/luci/">LuCI - Lua Configuration Interface</a>'
 index.write_text(sample)
 src=src.replace('./sandbox/etc/init.d/rpcd restart','echo rpcd')
 src=src.replace('[ -x ./sandbox/etc/init.d/cron ]','true').replace('./sandbox/etc/init.d/cron enabled','true').replace('./sandbox/etc/init.d/cron restart','true')
 def run(s,ok=True):
  p=subprocess.run([sh,'-eu'],input=(pre+s+src).encode(),env=env,cwd=d,capture_output=True)
  print(p.stdout.decode(),p.stderr.decode())
  assert (p.returncode==0)==ok
 run('space=650\n',False)
 run('action=mini-check\n')
 assert index.read_text()==sample
 run('')
 assert 'URL=/easy/' in index.read_text()
 assert 'EasyRouter Mini' in (d/'sandbox/www/easy/index.html').read_text('utf8')
 assert (d/'sandbox/usr/share/rpcd/ucode/ermini').read_bytes()==(d/'mini/ermini.uc').read_bytes()
 assert (d/'sandbox/usr/libexec/ermini-dns').read_bytes()==(d/'mini/dns.sh').read_bytes()
 first=next((d/'sandbox/root').glob('easy-mini.*'))
 run('action=mini\n')
 assert (d/'sandbox/etc/crontabs/root').read_text().count('ermini tick')==1
 rollback=src.split('mini_mode=0')[0]
 subprocess.run([sh,'-eu'],input=(pre+rollback+'\nsave=./sandbox/root/'+first.name+'\nmini_restore\n').encode(),env=env,cwd=d,check=True)
 assert index.read_text()==sample and not (d/'sandbox/www/easy/index.html').exists()
 assert not (d/'sandbox/usr/libexec/ermini-dns').exists()
 assert 'ermini tick' not in (d/'sandbox/etc/crontabs/root').read_text()
 print('Mini low flash, check, automatic install, repeat, rollback OK')
