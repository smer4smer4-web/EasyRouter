"""Run in a scratch directory with reserve.py, dns.sh and OpenWrt dnsmasq."""
import tempfile,subprocess,socket,struct,time,os,select
from pathlib import Path
import reserve as r

def ask(name):
 s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
 s.settimeout(4)
 s.connect(('127.0.0.1',15749))
 q=b''.join(bytes([len(n)])+n.encode() for n in name.split('.'))
 s.send(struct.pack('!HHHHHH',1771,256,1,0,0,0)+q+b'\0\0\1\0\1')
 return s

def run(data,fn):
 Path('isolated').write_text('port=15749\nbind-interfaces\nlisten-address=127.0.0.1\nno-resolv\nno-hosts\ncache-size=0\nserver=127.0.0.1#15740\nlocal=/lan/\n'+data+'\n')
 p=subprocess.Popen(['dnsmasq','-k','-C','isolated'])
 try:
  time.sleep(.4)
  assert p.poll() is None
  fn()
 finally:
  p.terminate();p.wait()

def verify(data,tests):
 sockets=[]
 try:
  for i in range(3):
   s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
   s.bind(('127.0.0.1',15740+i));sockets.append(s)
  def checks():
   for name,want in tests.items():
    c=ask(name);time.sleep(.12)
    got=[]
    for sock in sockets:
     while select.select([sock],[],[],0)[0]:
      packet=sock.recv(2048)
      if packet[12:].startswith(b''.join(bytes([len(n)])+n.encode() for n in name.split('.'))+bytes([0])):got.append(sockets.index(sock))
    c.close()
    assert set(got)==want,(name,got,want)
  run(data,checks)
 finally:
  for s in sockets:s.close()
def main():
 a=r.rules('eth1','awg0',['127.0.0.1#15741'],['127.0.0.1#15742'],['direct.net','bad\nserver=1.1.1.1'],['test.ru'],'vpn.net')
 assert 'bad' not in a
 cases={'example.ru':{1},'x.xn--p1ai':{1},'example.org':{2},'local.lan':set(),'example.com':{2}}
 verify(a.replace('@eth1','').replace('@awg0',''),dict(cases,**{'x.test.ru':{2},'a.direct.net':{1},'vpn.net':{1}}))
 print('Full routing and local exclusions OK')
 src=Path('dns.sh').read_text()
 src=src[src.index('split_dns(){'):src.index('\ncheck(){')]
 src=src.replace('/sys/class/net/erawg','/sys/class/net/lo')
 assert '/etc/init.d' not in src
 subprocess.run(['sh','-c',"""config(){ d=.; file=mini.test; }
note(){ echo "$1"; }
restart(){ :; }
uci(){ case "$*" in *disabled)echo 0;; *) echo vpn.net;; esac; }
cfg=/dev/null
"""+src+'\nsplit_dns'],check=True)
 data=Path('mini.test').read_text()
 for ip in ['1.1.1.1','8.8.8.8','77.88.8.8','9.9.9.9']:
  data=data.replace(ip+'@erawg','127.0.0.1#15742').replace(ip+'@eth1','127.0.0.1#15741')
 verify(data,cases)
 print('Mini routing OK')
 r.config=lambda *a:('isolated','reserve.test')
 r.current=lambda:['reserve.test'] if Path('reserve.test').exists() else []
 r.R='./'
 r.reload_dns=lambda:None
 r.run=lambda *a:(0,'')
 failed=set()
 r.probe=lambda ip,dev:ip not in failed
 s={}
 for ips,key in [(r.PRIMARY,'vpnBackup'),(('77.88.8.8','77.88.8.1'),'wanBackup')]:
  failed.update(ips)
  for expect in (False,False,True):
   s=r.split_tick(s);assert s[key]==expect,s
  failed.clear()
  for expect in (True,False):
   s=r.split_tick(s);assert s[key]==expect,s
 print('Independent reserve thresholds and recovery OK')
if __name__=='__main__':main()
