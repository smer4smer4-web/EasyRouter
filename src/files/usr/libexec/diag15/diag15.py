import os,sys,time,json,re,socket,struct,ipaddress,sqlite3,subprocess,fcntl,signal
os.umask(0o077)
B='/usr/libexec/diag15/'
R='/tmp/diag15/'
D='/etc/easyui/diag15/'
for folder in [R,D]: os.makedirs(folder,exist_ok=True)
def now():return int(time.time())
def read(path,default=''):
 try:
  with open(path) as f:return f.read().strip()
 except OSError:return default
def obj(path,default=None):
 try:return json.loads(read(path))
 except ValueError:return default if default is not None else {}
def put(path,data):
 tmp=path+'.'+str(os.getpid())
 with open(tmp,'w') as f:json.dump(data,f,ensure_ascii=False,separators=(',',':'))
 os.replace(tmp,path)
def run(*a,timeout=6,stdin=None):
 try:
  p=subprocess.run(a,input=stdin,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=timeout)
  return p.returncode,p.stdout.decode(errors='replace').strip()
 except (OSError,subprocess.TimeoutExpired):return 124,''
def out(*a):return run(*a)[1]
def ok(**v):print(json.dumps(dict(ok=True,**v),ensure_ascii=False,separators=(',',':')))
def fail(msg):print(json.dumps(dict(ok=False,error=msg),ensure_ascii=False))
def need(b,msg='Проверьте параметры'):
 if not b:raise ValueError(msg)
def host(s):
 s=s.lower().strip().rstrip('.')
 need(len(s)<=253 and re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}',s) and not s.endswith(('.internal','.local','.lan','.home','.localhost','.arpa','.onion','.invalid','.test')), 'Укажите публичное доменное имя без пути и порта')
 return s
def public(a):
 try:
  i=ipaddress.IPv4Address(a)
  return i.is_global and not i.is_multicast and not i.is_reserved and not i.is_loopback and not i.is_link_local
 except ValueError:return False
def cfg():
 return dict(dict(wan=60,dns=300,vpn=15,route=600,fav=0,history=1,hints=1,warning=300,targets=['77.88.8.8','8.8.8.8','9.9.9.9'],sites=[]),**obj(D+'settings.json'))
def proto():return read('/etc/split/proto','off')
def mode():
 return dict(awg='awg0',xray='xray',proxy='proxy').get(proto(),'')
def routedev(ip='77.88.8.8'):
 m=re.search(r'\bdev ([\w.-]+)',out('ip','-4','route','get',ip))
 return m[1] if m else ''
def wan():
 m=re.search(r'default (?:via ([0-9.]+) )?dev ([\w.-]+)',out('ip','-4','route','show','default'))
 return (m[2],m[1]) if m and m[2] not in ('awg0','sbtun','lo') else ('',None)
def isp():
 return [x for x in re.findall(r'nameserver ([0-9.]+)',read('/tmp/resolv.conf.d/resolv.conf.auto')) if public(x)][:2]
def mono():return time.monotonic()
def ping(dev,ip,n=1):
 if not dev:return {}
 rc,s=run('ping','-4','-I',dev,'-W','2','-c',str(n),ip,timeout=n+3)
 a=[float(x) for x in re.findall(r'time[=<]([\d.]+)',s)]
 return dict(ip=ip,ms=round(sum(a)/len(a),1) if a else None,rx=len(a),tx=n,jitter=round(sum(abs(u-v) for u,v in zip(a,a[1:]))/(len(a)-1),1) if len(a)>1 else None)
def dns(name,server='127.0.0.1',dev='',kind=1):
 # Bound UDP queries. Never use a user-supplied resolver.
 t=mono();a=[];code='TIMEOUT'
 try:
  with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
   s.settimeout(2.2)
   if dev:s.setsockopt(socket.SOL_SOCKET,socket.SO_BINDTODEVICE,dev.encode()+b'\0')
   s.connect((server,53))
   ident=os.urandom(2)
   q=b''.join(bytes([len(label)])+label.encode('ascii') for label in host(name).split('.'))+b'\0'+struct.pack('!HH',kind,1)
   s.send(ident+struct.pack('!HHHHH',256,1,0,0,0)+q)
   data=s.recv(4096)
   if data[:2]!=ident or data[12:12+len(q)].lower()!=q:raise OSError()
   flags,_,num=struct.unpack_from('!HHH',data,2)
   code={0:'OK',2:'SERVFAIL',3:'NXDOMAIN',5:'REFUSED'}.get(flags&15,'DNS ERROR')
   if flags&512:code='TRUNCATED'
   k=12+len(q)
   for _ in range(num):
    while data[k] and data[k]<64:k+=1+data[k]
    k+=2 if data[k] else 1
    typ,cl,ttl,n=struct.unpack_from('!HHIH',data,k); k+=10
    if typ==kind and cl==1 and n==(4 if kind==1 else 16):a.append(socket.inet_ntop(socket.AF_INET if kind==1 else socket.AF_INET6,data[k:k+n]))
    k+=n
   if code=='OK' and not a:code='NODATA'
 except (OSError,IndexError,struct.error):pass
 return dict(server=server,dev=dev or 'local',code=code,ms=round((mono()-t)*1000,1),addr=a[:8],type='A' if kind==1 else 'AAAA')
def inspectdns(name='example.com',compare=False):
 results=[dns(name),dns(name),dns(name,kind=28)]
 w,_=wan()
 for server in ['1.1.1.1','1.0.0.1']:
  dev=routedev(server)
  if dev:results.append(dns(name,server,dev))
 if compare:
  for server in list(dict.fromkeys(['1.1.1.1','8.8.8.8','9.9.9.9','77.88.8.8']+isp())):
   for dev in [w,'awg0' if mode()=='awg0' else '']:
    if dev:
     for sample in ['example.com','example.org']:
      cancelled();results.append(dict(dns(sample,server,dev),name=sample))
 return dict(results=results,local=bool(results[0]['addr']),dependent=all(routedev(ip)=='awg0' for ip in ['1.1.1.1','1.0.0.1']),daemon=bool(out('pidof','dnsmasq')))
def curl(dev,name,ip,path='/',size=65536,upload=0):
 if not dev or not public(ip):return dict(code=0,error='Нет доступного маршрута')
 if dev in ('xray','proxy'):
  bind=['--socks5','127.0.0.1:'+('10810' if dev=='xray' else '2080')]
 else:bind=['--interface','if!'+dev]
 args=['curl','-q','-4','-s','--proto','=https','--connect-timeout','4','-m','12' if upload or size>65536 else '7','--max-filesize',str(size),'-o','/dev/null','--resolve',name+':443:'+ip,'-w','%{http_code} %{time_connect} %{time_appconnect} %{time_starttransfer} %{time_total} %{size_download} %{speed_download} %{speed_upload}']+bind
 if upload:args+=['--http1.1','--data-binary','@-','-H','Expect:','-H','Content-Type: application/octet-stream']
 rc,v=run(*(args+['https://'+name+path]),timeout=14,stdin=bytes(upload) if upload else None)
 x=v.split()
 if len(x)!=8:return dict(code=0,error='Не выполнено')
 code=int(x[0]);f=[float(j) for j in x[1:]]
 return dict(code=code,rc=rc,tcp=round(f[0]*1000),tls=round(f[1]*1000),first=round(f[2]*1000),total=round(f[3]*1000),size=int(f[4]),down=round(f[5]*8e-6,2),up=round(f[6]*8e-6,2),error={0:'',7:'TCP недоступен',28:'Тайм-аут',35:'Ошибка TLS',60:'Ошибка сертификата',63:'Лимит загрузки',45:'Интерфейс недоступен'}.get(rc,'Ошибка '+str(rc)))
def https(dev):
 return curl(dev,'one.one.one.one','1.1.1.1','/cdn-cgi/trace')
def webok(r):return 200<=r.get('code',0)<400 and r.get('rc') in (0,63)
def network(full=False):
 w,gw=wan();base='/sys/class/net/'+w+'/'
 s=dict(dev=w,carrier=read(base+'carrier'),speed=read(base+'speed'),ip=bool(w and out('ip','-4','addr','show','dev',w)),gateway=bool(gw),tests=[])
 if not w:return dict(s,good=False)
 st=objstr(out('ubus','call','network.interface.wan','status'))
 s['uptime']=st.get('uptime') if st.get('l3_device')==w else None
 if full and gw:s['gw']=ping(w,gw)
 for ip in cfg()['targets']:
  cancelled();s['tests'].append(ping(w,ip,3 if full else 1))
  if not full and s['tests'][-1].get('rx'):break
 if full or not any(a.get('rx') for a in s['tests']):s['https']=https(w)
 s['good']=any(a.get('rx') for a in s['tests']) or webok(s.get('https',{}))
 return s
def objstr(s):
 try:return json.loads(s)
 except ValueError:return {}
def routing():
 return dict(proto=proto(),table='default dev awg0' in out('ip','route','show','table','100'),rule=bool(re.search(r'fwmark 0x100.*lookup 100',out('ip','rule'))),nft=not run('nft','list','chain','inet','fw4','split_mark')[0],clock=now()>1767225600,radios=out('iw','dev').count('type AP'),lan=read('/sys/class/net/br-lan/operstate'),temp=round(int(read('/sys/class/thermal/thermal_zone0/temp','0'))/1000),load=read('/proc/loadavg').split()[0],ram=int(re.search(r'MemAvailable:\s+(\d+)',read('/proc/meminfo'))[1])//1024)
def vpn(which='active',full=True):
 dev=mode() if which=='active' else which
 s=dict(dev=dev or 'off',state=read('/tmp/awg11/state'))
 if not dev or (dev=='xray' and not out('pidof','xray')) or (dev=='proxy' and not out('pidof','sing-box')):return dict(s,off=True)
 if dev=='awg0':
  f='/sys/class/net/awg0/'
  h=out('awg','show',dev,'latest-handshakes').split()
  s.update(link=os.path.exists(f),age=now()-int(h[-1]) if h and h[-1]!='0' else None,rx=int(read(f+'statistics/rx_bytes','0')),tx=int(read(f+'statistics/tx_bytes','0')),mtu=read(f+'mtu'),config=bool(out('uci','-q','get','network.awg0.proto')=='amneziawg' and out('uci','-q','get','network.awg0.private_key') and out('uci','-q','get','network.@amneziawg_awg0[0].public_key')))
  if not full:
   live=read('/tmp/awg11/live14').split()
   if live and now()-int(live[0])<50:return dict(s,good=live[2]=='ok',ms=int(live[3]))
  s['ping']=ping(dev,'1.1.1.1')
  s['dns']=dns('example.com','1.1.1.1',dev)
 s['https']=https(dev);s['good']=webok(s['https'])
 if dev=='awg0':s.update(received=int(read(f+'statistics/rx_bytes','0'))>s['rx'],sent=int(read(f+'statistics/tx_bytes','0'))>s['tx'])
 return s

def mtu():
 # Only fixed public targets, DF echo with total IPv4 datagram length.
 need(mode()=='awg0' and os.path.exists('/sys/class/net/awg0'),'Нужен работающий AmneziaWG')
 top=int(read('/sys/class/net/awg0/mtu'))
 sizes=sorted({n for n in (1200,1280,1320,1360,1380,1400,1420,top) if 1000<=n<=min(1500,top)})
 rows=[]
 with socket.socket(socket.AF_INET,socket.SOCK_RAW,socket.IPPROTO_ICMP) as s:
  s.setsockopt(socket.SOL_SOCKET,socket.SO_BINDTODEVICE,b'awg0\0')
  s.setsockopt(socket.IPPROTO_IP,10,2)
  for size in sizes:
   hits=0
   for addr in ('1.1.1.1','9.9.9.9'):
    cancelled();tag=os.urandom(4)
    msg=b'\x08\0\0\0'+tag+bytes(size-28)
    check=sum(v[0] for v in struct.iter_unpack('!H',msg+b'\0'*(size%2)))
    while check>>16:check=(check&65535)+(check>>16)
    msg=msg[:2]+struct.pack('!H',65535-check)+msg[4:]
    try:
     s.sendto(msg,(addr,0));end=mono()+1.3
     while mono()<end:
      s.settimeout(max(.01,end-mono()))
      buf,src=s.recvfrom(2048);i=(buf[0]&15)*4
      if src[0]==addr and buf[i]==0 and buf[i+4:i+8]==tag:hits+=1;break
    except OSError:pass
   rows.append([size,hits])
 return dict(top=top,rows=rows,index=read('/sys/class/net/awg0/ifindex'))
def adjust(action):
 need(mode()=='awg0' and read('/tmp/awg11/state')=='Туннель отвечает','Туннель не готов')
 idx=read('/sys/class/net/awg0/ifindex')
 old=int(read('/sys/class/net/awg0/mtu','0'))
 if action=='restore':
  record=obj(R+'mtuprev')
  need(idx and record.get('index')==idx and old==record.get('test'),'Параметры туннеля изменились')
  target=record['old']
 else:
  result=obj(R+'result');m=result.get('data',{}).get('mtu',{})
  need(action=='trial' and idx and idx==m.get('index') and now()-result['t']<600 and old==m['top'],'Повторите тест MTU')
  target=max([v for v,n in m['rows'] if n==2 and v>=1280]+[0])
  need(1280<=target<old and m['rows'][-1][1]==0,'Нет подтверждённого кандидата')
  put(R+'mtuprev',dict(index=idx,old=old,test=target))
 need(1280<=target<=1500 and not run('ip','link','set','dev','awg0','mtu',str(target))[0],'MTU не изменён')
 if action=='trial' and not webok(https('awg0')):
  if read('/sys/class/net/awg0/ifindex')==idx:run('ip','link','set','dev','awg0','mtu',str(old))
  raise ValueError('Проверка HTTPS не прошла. Проверьте текущий MTU.')
 return ok(mtu=target)
def small_upload(ip):
 import ssl
 if not public(ip):return None
 try:
  with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as s:
   s.settimeout(8);s.setsockopt(socket.SOL_SOCKET,socket.SO_BINDTODEVICE,b'awg0\0')
   s.setsockopt(socket.IPPROTO_TCP,socket.TCP_MAXSEG,1200)
   s.connect((ip,443))
   with ssl.create_default_context().wrap_socket(s,server_hostname=b'speed.cloudflare.com') as tls:
    data=bytes(262144)
    start=mono()
    tls.sendall(b'POST /__up HTTP/1.1\r\nHost: speed.cloudflare.com\r\nContent-Type: application/octet-stream\r\nContent-Length: 262144\r\nConnection: close\r\n\r\n'+data)
    status=tls.recv(1024)
    if status.startswith(b'HTTP/1.1 200 '):return round(len(data)*8e-6/(mono()-start),2)
 except (OSError,LookupError):pass
def speed(dev,level):
 need(dev,'Нет маршрута')
 size={'quick':524288,'standard':4194304,'extended':8388608}[level]
 a=dns('speed.cloudflare.com')['addr'];need(a and public(a[0]),'Нет публичного адреса тестового узла')
 result=[]
 for i in range(3 if level=='extended' else 1):
  cancelled();down=curl(dev,'speed.cloudflare.com',a[0],'/__down?bytes='+str(size),size)
  cancelled();up=curl(dev,'speed.cloudflare.com',a[0],'/__up',65536,262144) if level!='quick' else {}
  cancelled()
  alt=small_upload(a[0]) if dev=='awg0' and up and not webok(up) else None
  if alt:run('/usr/bin/python3','-B','/usr/libexec/mtu151/control151.py','signal','{}')
  result.append(dict(dev=dev,down=down['down'] if webok(down) and down['size']==size else None,up=up['up'] if webok(up) else None,code=down['code'],send=up.get('code'),ms=down.get('tcp'),small=alt))
 return result
def route(ip,device):
 rules=[('split_ip_direct','direct'),('split_ip_vpn','vpn'),('split_local','direct'),('split_vpn_dom','vpn'),('split_direct_dom','direct'),('split_ru','direct')]
 hits=[k for k,v in rules if run('nft','get','element','inet','fw4',k,'{',ip,'}')[0]==0]
 policy=(obj('/etc/easyui/center17.json') or {}).get('mode','geo')
 base=next((v for k,v in rules if k in hits and (k!='split_ru' or policy=='geo')),'direct' if policy in ('list','custom') else 'vpn')
 return dict(hits=hits,base=base,device=device,expected='direct' if proto()=='off' else device if device!='auto' else base,proto=proto())
def profiles():
 o=objstr(out('ucode','/usr/libexec/awg11/monitor.uc','info'))
 a=o.get('rows',{})
 return sorted([i for i in a if i!=o.get('active') and not any(a[i].get(k) for k in ('skip','dup','bad')) and re.fullmatch('[a-zA-Z0-9_-]+',i)],key=lambda i:-a[i]['score'])
def clean():
 if os.path.exists(R+'created'):
  run('ip','link','del','awgdiag')
 for key in ['created','addr','conf','lines']:
  try:os.unlink(R+key)
  except FileNotFoundError:pass
def reserve(k,name,ip):
 with open('/tmp/awg11/probe15.lock','w') as mutex:
  stop=mono()+26
  while True:
   cancelled()
   try:fcntl.flock(mutex,fcntl.LOCK_EX|fcntl.LOCK_NB);break
   except BlockingIOError:
    if mono()>stop:return dict(error='Автоматика занята')
    time.sleep(.25)
  return isolated(k,name,ip)
def isolated(k,name,ip):
 if k not in profiles() or proto()!='awg':return dict(error='Профиль недоступен для теста')
 if read('/tmp/awg11/checking')==k or read('/tmp/awg11/state')!='Туннель отвечает':return dict(error='Автоматика занята')
 try:
  if run('ucode',B+'prep.uc','prep',k)[0]:return dict(error='Ошибка формата профиля')
  if run('ip','link','add','awgdiag','type','amneziawg')[0]:return dict(error='Нет тестового интерфейса')
  put(R+'created',1)
  if run('awg','setconf','awgdiag',R+'conf')[0] or run('ip','addr','add',read(R+'addr')+'/32','dev','awgdiag','noprefixroute')[0] or run('ip','link','set','awgdiag','mtu',out('/usr/bin/python3','-B','/usr/libexec/mtu151/control151.py','get',k) or '1380','up')[0]:return dict(error='Ошибка подключения')
  ans=curl('awgdiag',name,ip)
  ans['handshake']=any(int(l.split()[-1]) for l in out('awg','show','awgdiag','latest-handshakes').splitlines())
  return ans
 finally:clean()
def site(name,paths,device='auto',ids=None):
 name=host(name)
 need(device in ('auto','vpn','direct') and paths and all(p in ['expected','vpn','direct','best','selected','all'] for p in paths))
 res=dns(name);ans=dict(host=name,dns=res,results=[])
 addresses=res['addr']
 if not addresses or not all(public(a) for a in addresses):return dict(ans,error='Не получен публичный IPv4')
 ip=addresses[0]
 if routedev(ip) in ('br-lan','lo'):return dict(ans,error='Локальный адрес запрещён')
 rt=route(ip,device);ans['route']=rt
 w,_=wan();seen=set()
 for path in paths:
  if path in ('best','all','selected'):
   candidates=profiles()
   if path=='best':candidates=candidates[:5]
   if path=='selected':candidates=[k for k in candidates if k in (ids or [])]
   for i,k in enumerate(candidates):
    cancelled();step('Резерв '+str(i+1)+' из '+str(len(candidates)),i,len(candidates))
    ans['results'].append(dict(via='reserve',key=k,**reserve(k,name,ip)))
    if i+1<len(candidates):time.sleep(1)
   continue
  use=rt['expected'] if path=='expected' else path
  if use in seen:continue
  seen.add(use);cancelled()
  if use=='direct' and 'direct' not in paths:
   ans['results'].append(dict(via=use,error='Прямая проверка не разрешена'));continue
  dev=w if use=='direct' else mode()
  ans['results'].append(dict(via=use,dev=dev,**curl(dev,name,ip)))
 return ans
class Stop(Exception):pass
def cancelled():
 if os.path.exists(R+'running') and os.path.exists(R+'cancel'):raise Stop()
def step(title,i,n):put(R+'progress',dict(label=title,done=i,total=n))
def redacted(value):
 if isinstance(value,list):return [redacted(v) for v in value]
 if isinstance(value,dict):return {k:redacted(v) for k,v in value.items() if k not in ('ip','addr','server','host','key','name','gatewayIP','deviceName')}
 return value
def saveconf(o):
 v=cfg()
 for k,a in dict(wan=[60,120,300,0],dns=[60,300,900,0],route=[300,600,1800,0],vpn=[15,30,60,0],fav=[0,1],history=[0,1],hints=[0,1],warning=[150,200,300,500]).items():
  if k in o:need(o[k] in a);v[k]=int(o[k])
 if 'targets' in o:
  targets=o['targets'];need(1<=len(targets)<=3 and all(x in ['8.8.8.8','9.9.9.9','77.88.8.8','8.8.4.4','149.112.112.112'] for x in targets));v['targets']=targets
 if 'sites' in o:
  need(len(o['sites'])<=25,'До 25 избранных сайтов')
  items=[]
  for s in o['sites']:
   need(s['path'] in ['vpn','direct'] and s['interval'] in [900,1800,3600,10800])
   items.append(dict(name=str(s.get('name',''))[:60],domain=host(s['domain']),path=s['path'],interval=s['interval'],enabled=bool(s['enabled']),notify=bool(s['notify']),record=bool(s['record'])))
  v['sites']=items
 put(D+'settings.json',v)
def conn():
 c=sqlite3.connect(R+'ram.db',timeout=2)
 c.execute('ATTACH DATABASE ? AS h',(D+'diagnostics.db',))
 for src in ['main','h']:
  c.execute('CREATE TABLE IF NOT EXISTS '+src+'.events(t integer,kind text,good integer,ms real,details text)')
  c.execute('CREATE INDEX IF NOT EXISTS '+src+'.evtime ON events(t)')
 return c
def flush(c):
 with c:
  c.execute('INSERT INTO h.events SELECT * FROM main.events')
  c.execute('DELETE FROM main.events')
  c.execute("DELETE FROM h.events WHERE t<? OR (t<? AND kind NOT IN ('wan','speed'))",(now()-90*86400,now()-30*86400))
def record(c,kind,good,ms=None,detail=None):
 if not cfg()['history']:return
 with c:c.execute('INSERT INTO main.events VALUES(?,?,?,?,?)',(now(),kind,int(good),ms,json.dumps(detail or {},ensure_ascii=False)))
def history(kind,days):
 need(days in [1,7,30,90] and kind in ('','wan','dns','vpn','route','site','speed','full','mtu','fav','device'))
 c=conn();start=now()-days*86400
 sql='WITH e AS (SELECT * FROM main.events UNION ALL SELECT * FROM h.events) '
 entries=c.execute(sql+'SELECT * FROM e WHERE t>=? AND (?="" OR kind=?) ORDER BY t DESC LIMIT 100',(start,kind,kind)).fetchall()
 graph=c.execute(sql+"SELECT t/?*? x,count(*),sum(good),round(avg(ms),1) FROM e WHERE t>=? AND kind=? GROUP BY x ORDER BY x",(days*600,days*600,start,kind or 'wan')).fetchall()
 summary=c.execute(sql+"SELECT kind,count(*),sum(good),round(avg(ms),1) FROM e WHERE t>=? GROUP BY kind",(start,)).fetchall()
 return dict(entries=[[t,k,g,m,json.loads(v)] for t,k,g,m,v in entries],graph=graph,summary=summary)

def perform(o):
 task=o['task'];p={}
 if task in ('full','wan','vpn','dns','route'):
  items=['wan','vpn','dns','route'] if task=='full' else [task]
  for i,k in enumerate(items):
   cancelled();step(dict(wan='Провайдер',vpn='Туннель',dns='DNS',route='Правила и ресурсы')[k],i,len(items))
   if k=='wan':p[k]=network(True)
   if k=='vpn':
    dev=o.get('which','active');need(dev in ('active','awg0','proxy','xray'))
    p[k]=vpn(dev)
   if k=='dns':p[k]=inspectdns(host(o.get('host') or 'example.com'),o.get('compare',False))
   if k=='route':p[k]=routing()
 elif task=='site':p['site']=site(o['host'],o['paths'],o.get('device','auto'),o.get('ids'))
 elif task=='reserve':
  k=o['key'];need(k in profiles())
  p['site']=dict(host='one.one.one.one',results=[dict(via='reserve',key=k,**reserve(k,'one.one.one.one','1.1.1.1'))])
 elif task=='mtu':p['mtu']=mtu()
 elif task=='speed':
  paths=o['paths'];need(0<len(paths)<=2 and all(x in ('vpn','direct') for x in paths))
  p['speed']=[]
  for i,path in enumerate(paths):
   step('Измерение скорости',i,len(paths));p['speed']+=speed(mode() if path=='vpn' else wan()[0],o['level'])
 else:raise ValueError('Неизвестный тест')
 return p
def good(k,v):
 if k=='route':return v['lan']=='up' and (v['proto']!='awg' or v['rule'] and v['table'] and v['nft'])
 if k=='dns':return v['local']
 if k=='speed':return all(a['down'] is not None and (a['send'] is None or a['up'] is not None) for a in v)
 if k=='site':return any(webok(a) for a in v['results'])
 if k=='mtu':return any(h for size,h in v['rows'])
 return bool(v.get('good'))
def measure(k,v):
 if k=='wan':return next((r.get('ms') for r in v['tests'] if r.get('rx')),None)
 if k=='dns':return v['results'][0]['ms']
 if k=='vpn':return v.get('ms') or v.get('ping',{}).get('ms')
def store(c,k,v,manual=False):
 data=obj(R+'snapshot')
 if k in ('wan','dns','vpn','route') and (not manual or k!='vpn' or v['dev']==mode()):
  if k!='dns' or not manual:
   data[k]=dict(t=now(),value=v);put(R+'snapshot',data)
 if k=='vpn' and v.get('off'):return
 details=v if k=='speed' else {'manual':manual}
 if k=='wan':details.update(speed=v.get('speed'),uptime=v.get('uptime'))
 if k=='site':details.update(codes=[x.get('code') for x in v['results']][:10])
 if k=='mtu':details.update(rows=v['rows'],top=v['top'])
 if k=='full':details.update(complete=True)
 record(c,k,good(k,v),measure(k,v),details)
def daemon():
 clean()
 c=conn();due={};last=0
 if os.path.exists(R+'running'):
  put(R+'result',dict(error='Проверка прервана перезапуском'));os.unlink(R+'running')
 while True:
  try:
   if os.path.exists(R+'queue'):
    os.replace(R+'queue',R+'running');request=obj(R+'running')
    try:
     data=perform(request)
     cancelled()
     for k,v in data.items():store(c,k,v,True)
     if request['task']=='full':record(c,'full',all(good(k,v) for k,v in data.items()))
     put(R+'result',dict(data=data,t=now(),job=request['job']))
    except Stop:put(R+'result',dict(error='Проверка остановлена',job=request['job']))
    except Exception as e:put(R+'result',dict(error=str(e) if type(e)==ValueError else 'Не удалось выполнить тест',job=request['job']))
    finally:
     os.unlink(R+'running')
    flush(c)
   conf=cfg()
   if os.path.exists(R+'updated'):
    due={};os.unlink(R+'updated')
   if mono()-last>=300:flush(c);last=mono()
   for k in ['vpn','wan','dns','route']:
    if os.path.exists(R+'queue'):break
    if conf[k] and due.get(k,0)<=mono():
     due[k]=mono()+conf[k]
     v={'wan':lambda:network(False),'dns':inspectdns,'route':routing,'vpn':lambda:vpn(full=False)}[k]()
     store(c,k,v)
   if conf['fav']:
    for a in conf['sites']:
     if os.path.exists(R+'queue'):break
     label=a['domain']+'-'+a['path']
     if a['enabled'] and due.get(label,0)<=mono():
      due[label]=mono()+a['interval']
      v=site(a['domain'],[a['path']]);g=good('site',v);prev=obj(R+'favorites')
      prev[label]=dict(good=g,t=now(),notify=not g and a['notify'])
      put(R+'favorites',prev)
      if a['record']:record(c,'fav',g,None,dict(domain=a['domain'],path=a['path']))
      break
  except Exception as e:
   put(R+'warn',dict(at=now(),kind=type(e).__name__))
  time.sleep(1)
def cli():
 act=sys.argv[1]
 if act=='run':return daemon()
 if act=='flush':flush(conn());return ok()
 o=json.loads(sys.argv[2]) if len(sys.argv)>2 else {}
 if act=='snapshot':
  prev=obj(R+'mtuprev')
  return ok(snapshot=obj(R+'snapshot'),settings=cfg(),fav=obj(R+'favorites'),at=now(),warn=obj(R+'warn'),restore=bool(prev and prev['index']==read('/sys/class/net/awg0/ifindex') and str(prev['test'])==read('/sys/class/net/awg0/mtu')))
 if act=='mtu_confirm':
  need(o.get('confirm') is True and not os.path.exists(R+'running'))
  return adjust(o.get('action'))
 if act=='history':return ok(**history(o.get('kind',''),int(o.get('days',1))))
 if act=='save':saveconf(o);put(R+'updated',1);return ok()
 if act=='device':record(conn(),'device',o.get('good') is True);return ok()
 if act=='cancel':
  if os.path.exists(R+'running') or os.path.exists(R+'queue'):put(R+'cancel',1)
  return ok()
 if act=='status':
  return ok(busy=os.path.exists(R+'running') or os.path.exists(R+'queue'),progress=obj(R+'progress'),result=obj(R+'result'))
 if act=='start':
  with open(R+'startlock','w') as f:
   fcntl.flock(f,fcntl.LOCK_EX)
   need(not os.path.exists(R+'running') and not os.path.exists(R+'queue'),'Уже выполняется проверка')
   if os.path.exists(R+'cancel'):os.unlink(R+'cancel')
   need(isinstance(o,dict) and len(sys.argv[2])<=8192)
   o['job']=os.urandom(6).hex();step('Подготовка',0,1);put(R+'queue',o);return ok(job=o['job'])
 raise ValueError('Неизвестное действие')
if __name__=='__main__':
 try:cli()
 except Exception as e:fail(str(e) if type(e)==ValueError else 'Ошибка диагностики')
