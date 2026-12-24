"""Run with dns.sh and ermini.uc in a temporary directory on OpenWrt."""
import os,subprocess,tempfile,time,socket,struct
from pathlib import Path
src=Path('dns.sh').read_text()
uc=Path('ermini.uc').read_text().split('return {ermini:')[0]
with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
 os.chdir(tmp)
 d=Path('mock.d');d.mkdir()
 src=src.replace('/etc/ermini-dns','./pref').replace('/tmp/ermini-dns-','./state-').replace('/var/etc/dnsmasq.conf.*','./config')
 src=src.replace('/tmp/dnsmasq.cfg*.d','./mock.d').replace(r'^/tmp/dnsmasq\.cfg[0-9a-fA-F]+\.d$',r'^mock\.d$')
 src=src.replace('/etc/init.d/dnsmasq restart','echo restart >>restarts').replace('sleep 10',':').replace('sleep 1',':')
 src=src.replace('probe(){','probe(){\n [ "$1" != "192.0.2.1" ] || return 1\n [ "$1" != 127.0.0.1 ] || return 0')
 assert '/etc/init.d' not in src and '/tmp/dnsmasq' not in src and '/var/etc/' not in src
 Path('dns.sh').write_text(src)
 Path('dns.sh').chmod(0o700)
 uc=uc.replace('/etc/ermini-dns','./pref').replace('/usr/libexec/ermini-dns','./dns.sh').replace('/tmp/ermini-dns-','./state-')
 Path('test.uc').write_text(uc+"""
expect(!apply({op:'dns',id:'invalid'}).ok,'invalid');
expect(dnsset('quad9').ok,'mode');
""")
 def config(ip):
  Path('config').write_text('listen-address=127.0.0.1\nport=15554\nbind-interfaces\nno-resolv\nno-hosts\nconf-dir=mock.d\nserver='+ip+'\n')
 def check(expected):
  subprocess.run(['sh','dns.sh','check'],check=True)
  assert Path('state-state').read_text().strip()==expected
 config('1.1.1.1')
 subprocess.run(['ucode','test.uc'],check=True)
 for _ in range(60):
  if Path('state-state').read_text().strip()=='primary' and not Path('state-lock').exists():break
  time.sleep(.2)
 assert Path('pref').read_text()=='quad9'
 config('192.0.2.1')
 check('backup')
 f=d/'ermini.conf'
 assert '9.9.9.9@' in f.read_text()
 config('1.1.1.1')
 Path('config').write_text(Path('config').read_text().replace('server=1.1.1.1\n',''))
 p=subprocess.Popen(['dnsmasq','-k','-C','config'])
 try:
  time.sleep(.4)
  assert p.poll() is None
  with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
   sock.settimeout(4)
   sock.connect(('127.0.0.1',15554))
   sock.send(struct.pack('!HHHHHH',9212,256,1,0,0,0)+b'\x07example\x03com\0\0\1\0\1')
   assert struct.unpack_from('!H',sock.recv(4096),6)[0]>0
 finally:p.terminate();p.wait()
 config('1.1.1.1')
 check('primary')
 assert not f.exists()
 Path('pref').unlink()
 check('off')
 assert Path('restarts').read_text().splitlines()==['restart','restart']
 print('Mini DNS mode, failover, Quad9 response, recovery, off OK')
