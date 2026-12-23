"""Run with reserve.py on PYTHONPATH on OpenWrt. Use an isolated loopback DNS port."""
import tempfile,subprocess,time,socket,struct,os
import reserve as r

def query(port):
 with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
  sock.settimeout(4)
  sock.connect(('127.0.0.1',port))
  sock.send(struct.pack('!HHHHHH',9412,256,1,0,0,0)+b'\x07example\x03com\0\0\1\0\1')
  data=sock.recv(4096)
  return struct.unpack_from('!H',data,6)[0]>0

def main():
 cfg,_=r.config()
 assert r.mode() in ('off','quad9','google')
 dev=r.wan()[0]
 assert dev and r.probe('9.9.9.9',dev)
 with tempfile.TemporaryDirectory() as d:
  f=d+'/reserve.conf'
  conf=d+'/test.conf'
  port=15553
  proc=None
  def stop():
   if proc:
    proc.terminate()
    proc.wait(timeout=5)
  def reload():
   nonlocal proc
   stop()
   proc=subprocess.Popen(['dnsmasq','-k','-C',conf])
   time.sleep(.3)
   assert proc.poll() is None
  def setup(available):
   with open(conf,'w') as fp:
    fp.write('port=15553\nlisten-address=127.0.0.1\nbind-interfaces\nno-resolv\nno-hosts\ncache-size=0\n')
    if available:fp.write('server=1.1.1.1\n')
    if os.path.exists(f):fp.write('conf-file='+f+'\n')
  real_out=r.out
  r.out=lambda *args:'' if args[0]=='logger' else real_out(*args)
  r.R=d+'/'
  r.PREF=d+'/settings'
  r.STATE=d+'/state'
  r.config=lambda:(conf,f)
  r.current=lambda:[f] if os.path.exists(f) else []
  original=r.probe
  def probe(ip,interface):
   if ip in r.PRIMARY:return available and original(ip,interface)
   if ip=='127.0.0.1':return query(port)
   return original(ip,interface)
  r.probe=probe
  r.reload_dns=reload
  try:
   available=False
   setup(available)
   reload()
   assert not query(port)
   assert r.control('set','google')['mode']=='google'
   try:r.control('set','unknown')
   except ValueError:pass
   else:raise AssertionError('invalid mode accepted')
   assert r.decision(False,True,2)==(False,0)
   assert r.decision(True,False,1)==(True,0)
   r.control('set','quad9')
   for expected in [False,False,True]:
    # Include the generated file in the test instance only.
    if expected:
     with open(conf,'a') as fp:fp.write('conf-file='+f+'\n')
    st=r.control('tick')
    assert st['active']==expected and not st.get('error'),st
   assert query(port) and '9.9.9.9@'+dev in r.read(f)
   print('Isolated fallback DNS OK')
   available=True
   assert r.control('tick')['active']
   with open(conf,'w') as fp:fp.write('port=15553\nlisten-address=127.0.0.1\nbind-interfaces\nno-resolv\nno-hosts\nserver=1.1.1.1\n')
   st=r.control('tick')
   assert not st['active'] and not st.get('error') and not os.path.exists(f) and query(port),st
   assert r.control('set','off')['mode']=='off'
   print('Isolated recovery OK')
  finally:stop()
if __name__=='__main__':main()
