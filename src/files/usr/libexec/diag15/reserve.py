"""Temporary extra upstreams for the standard OpenWrt dnsmasq instance."""
import glob, tempfile
from diag15 import (os,sys,json,re,time,fcntl,read,put,obj,out,run,need,ok,fail,
                    dns,public,routedev,wan,D,R,now)

PRIMARY=('1.1.1.1','1.0.0.1')
POOLS={'quad9':('9.9.9.9','149.112.112.112'),'google':('8.8.8.8','8.8.4.4')}
PREF=D+'reserve.json'
STATE=R+'reserve'
NAME='easyrouter-reserve.conf'
TAG='# EasyRouter DNS reserve'
def mode():
 pref=obj(PREF)
 m=pref.get('mode') if isinstance(pref,dict) else None
 return m if m in (*POOLS,'split') else 'off'

def config(split=False):
 files=glob.glob('/var/etc/dnsmasq.conf.*')
 need(len(files)==1,'Нужен один экземпляр dnsmasq')
 lines=read(files[0]).splitlines()
 if not split:need('no-resolv' in lines and sorted(x[7:] for x in lines if x.startswith('server=') and '/' not in x)==sorted(PRIMARY)
      and not any(x.startswith('servers-file=') for x in lines),'Нужны штатные основные DNS 1.1.1.1 и 1.0.0.1')
 dirs=[x[9:] for x in lines if x.startswith('conf-dir=')]
 need(len(dirs)==1 and re.fullmatch(r'/tmp/dnsmasq\.cfg[a-fA-F0-9]+\.d',dirs[0]) and os.path.isdir(dirs[0]) and not os.path.islink(dirs[0]),'Неизвестный каталог dnsmasq')
 return files[0],dirs[0]+'/'+NAME

def current():
 return [f for f in glob.glob('/tmp/dnsmasq.cfg*.d/'+NAME) if not os.path.islink(os.path.dirname(f)) and not os.path.islink(f) and read(f).startswith(TAG+'\n')]

def write(path,data):
 if not data:
  if os.path.exists(path):os.unlink(path)
  return
 with tempfile.NamedTemporaryFile('w',dir=os.path.dirname(path),prefix='.reserve-',delete=False) as f:
  f.write(data+'\n')
 os.replace(f.name,path)

def reload_dns():
 need(run('/etc/init.d/dnsmasq','restart',timeout=14)[0]==0,'Не удалось перезапустить dnsmasq')
 for _ in range(20):
  time.sleep(.3)
  if out('pidof','dnsmasq') and re.search(r'127\.0\.0\.1:53\s',out('netstat','-lnu')):return
 raise ValueError('dnsmasq не открыл порт 53')

def remove():
 files=current()
 if files or os.path.exists(R+'reserve-active'):
  for path in files:write(path,'')
  reload_dns()
  out('logger','-t','easyrouter-dns','WAN DNS reserve removed')
 if os.path.exists(R+'reserve-active'):os.unlink(R+'reserve-active')

def activate(cfg,path,servers,dev):
 need(re.fullmatch(r'[a-zA-Z0-9_.-]{1,15}',dev),'Проверьте WAN')
 data=TAG+'\n'+'\n'.join('server='+s+'@'+dev for s in servers)
 need(not os.path.lexists(path) or path in current(),'Файл DNS занят')
 if read(path)==data:return
 try:
  put(R+'reserve-active',True)
  write(path,data)
  need(run('dnsmasq','--test','-C',cfg)[0]==0,'Ошибка проверки dnsmasq')
  reload_dns()
  need(any(probe('127.0.0.1','') for _ in range(2)),'Нет ответа от локального DNS')
 except Exception:
  remove()
  raise

def probe(ip,dev):
 return any(public(a) for a in dns('example.com',ip,dev)['addr'])

def decision(active,healthy,count):
 count=count+1 if healthy==active else 0
 if count >= (2 if active else 3):return not active,0
 return active,count

# Match public DNS suffixes more specifically than any existing default
# upstream. /#/ would also send queries to the old unbound servers.
SUFFIX='/'.join('*'+x for x in 'abcdefghijklmnopqrstuvwxyz0123456789')
def domain(s):
 return bool(re.fullmatch(r'(?:[a-z0-9_][a-z0-9_-]{0,62}\.)+[a-z][a-z0-9-]{0,62}',s) and len(s)<=253)

def rules(w,v,wanips,vpnips,direct,tunnel,endpoint):
 need(re.fullmatch(r'[\w.-]{1,15}',w) and v in ('awg0','sbtun',''),'Проверьте WAN и VPN')
 groups={'ru':False,'su':False,'xn--p1ai':False,'xn--p1acf':False}
 for names,via in ((direct,False),(tunnel,True),([endpoint],False)):
  for item in names:
   name=item.strip().lower().rstrip('.')
   if domain(name):groups[name]=via
 lines=[TAG,'# split','fast-dns-retry=650,2500']
 def add(name,vpn):
  if vpn and not v:lines.append('local=/'+name+'/');return
  for ip in (vpnips if vpn else wanips):
   lines.append('server=/'+name+'/'+ip+'@'+(v if vpn else w))
 add(SUFFIX,True)
 for name in sorted(groups):add(name,groups[name])
 return '\n'.join(lines)

def split_tick(state):
 cfg,path=config(True)
 w=wan()[0]
 need(w,'Нет маршрута WAN')
 proto=read('/etc/split/proto')
 if proto not in ('awg','proxy'):
  remove()
  return dict(mode='split',t=now(),error='Разделение приостановлено до включения AWG или proxy')
 v='sbtun' if proto=='proxy' else 'awg0'
 if not os.path.exists('/sys/class/net/'+v):v=''
 result=dict(mode='split',t=now(),tunnel=v,active=False)
 def pool(key,dev,main,backup):
  live=bool(dev) and any(probe(ip,dev) for ip in main)
  switched=bool(state.get(key+'Backup'))
  use,count=decision(switched,live,state.get(key+'Count',0))
  if use and (not dev or (not switched and not any(probe(ip,dev) for ip in backup))):use=False
  result[key+'Count']=count
  result[key+'Backup']=use
  result[key+'OK']=live
  return backup if use else main
 a=pool('wan',w,('77.88.8.8','77.88.8.1'),POOLS['quad9'])
 b=pool('vpn',v,PRIMARY,POOLS['google'])
 result['healthy']=result['wanOK'] and result['vpnOK']
 result['active']=result['wanBackup'] or result['vpnBackup']
 data=rules(w,v,a,b,read('/etc/split/direct-domains.txt').splitlines(),read('/etc/split/vpn-domains.txt').splitlines(),out('uci','-q','get','network.@amneziawg_awg0[0].endpoint_host'))
 need(not os.path.lexists(path) or path in current(),'Файл DNS занят')
 old=read(path)
 if old!=data:
  try:
   put(R+'reserve-active',True)
   write(path,data)
   need(run('dnsmasq','--test','-C',cfg)[0]==0,'Ошибка конфигурации DNS')
   reload_dns()
  except Exception:
   write(path,old)
   reload_dns()
   raise
 return result

def tick(m,state):
 if m=='split':return split_tick(state)
 cfg,path=config()
 active=path in current()
 # A single responding primary is sufficient. Probe upstream directly, bypassing the LAN cache.
 healthy=any(probe(ip,routedev(ip)) for ip in PRIMARY)
 want,count=decision(active,healthy,state.get('count',0) if state.get('mode')==m and state.get('active')==active else 0)
 if not want:
  if active or os.path.exists(R+'reserve-active'):remove()
 else:
  dev=wan()[0]
  servers=[ip for ip in POOLS[m] if dev and routedev(ip)==dev]
  if not servers:
   remove()
   raise ValueError('Нет прямого маршрута WAN к резерву')
  if not active or any('server='+ip+'@'+dev not in read(path) for ip in servers) or len(read(path).splitlines())!=len(servers)+1:
   if active:remove()
   need(any(probe(ip,dev) for ip in servers),'Резерв не отвечает через WAN')
   activate(cfg,path,servers,dev)
   out('logger','-t','easyrouter-dns','WAN DNS reserve enabled: '+m)
 return dict(mode=m,active=want,count=count,healthy=healthy,t=now())

def status():
 s=obj(STATE)
 m=mode()
 if s.get('mode')!=m:s={}
 return dict(s,mode=m,active=bool(s.get('active')) if m=='split' else bool(current()),stale=m!='off' and abs(now()-s.get('t',0))>65)

def control(op,m=None):
 with open(R+'reserve.lock','a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  if op=='set':
   need(m in ('off','quad9','google','split'),'Неизвестный режим')
   if m=='split':
    config(True)
    need(read('/etc/split/proto') in ('awg','proxy'),'Сначала включите AmneziaWG или туннель proxy')
   elif m!='off':config()
   if m!=mode() or m=='off':
    remove()
    if m=='off':
     if os.path.exists(PREF):os.unlink(PREF)
    else:put(PREF,dict(mode=m))
    put(STATE,dict(mode=m,t=now()))
  elif op=='stop':
   remove()
   put(STATE,{})
  elif op=='tick':
   m=mode()
   if m=='off':remove();return
   try:s=tick(m,obj(STATE))
   except Exception as e:
    if m!='split' and current():remove()
    s=dict(t=now(),mode=m,error=str(e) if isinstance(e,ValueError) else 'Ошибка проверки DNS')
   put(STATE,s)
  return status()

if __name__=='__main__':
 try:
  op=sys.argv[1]
  if op=='dns_status':ok(reserve=status())
  elif op=='dns_mode':ok(reserve=control('set',json.loads(sys.argv[2])['mode']))
  elif op in ('tick','stop'):control(op)
 except Exception as e:fail(str(e) if isinstance(e,ValueError) else 'Ошибка управления резервом DNS')
