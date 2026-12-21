"""EasyRouter 1.6.4. Local telemetry only. No outbound traffic."""
import json,os,sys,sqlite3,time,re,subprocess,signal,hashlib,shutil,tempfile,fcntl
os.umask(0o077)
D='/etc/easyui/monitor/'
R='/tmp/er164/'
HW='/usr/libexec/er16/hardware.json'
SERV={'awg11':'Автопереключение','vpn14':'Статистика VPN','mtu151':'Оптимизация MTU','diag15':'Диагностика','er164':'Мониторинг и журнал','dnsmasq':'DNS и DHCP','uhttpd':'Веб-интерфейс','xray-tp':'Xray','sing-box':'sing-box'}
MANAGED=list(SERV)[:4]
CATS='wan vpn dns wifi device mtu system service config site disk cpu backup'.split()
BLOCKS='net internet vpn wifi device traffic hardware issues recent summary quality service stable sensor'.split()
def now():return int(time.time())
def txt(p,default=''):
 try:
  with open(p) as f:return f.read().strip()
 except (OSError,UnicodeError):return default
def obj(p):
 try:return json.loads(txt(p)) or {}
 except ValueError:return {}
def put(p,x):
 with tempfile.NamedTemporaryFile(dir=os.path.dirname(p),mode='w',delete=False) as f:json.dump(x,f,ensure_ascii=False,separators=(',',':'))
 os.replace(f.name,p)
def cmd(*args):
 try:return subprocess.check_output(args,timeout=8,stderr=subprocess.DEVNULL).decode().strip()
 except Exception:return ''
def num(p):return int(txt(p,'0') or 0)
def age(p):
 try:return max(0,now()-int(os.stat(p).st_mtime))
 except OSError:return 999999
def ensure(ok,msg='Проверьте параметры'):
 if not ok:raise ValueError(msg)
def cfg():
 tier=obj(HW).get('tier','Standard')
 lim={'Lite':4,'Standard':16,'Full':64,'Pro':256}.get(tier,16)
 return dict(tier=tier,limit=lim,zone=600,repair=tier in ['Full','Pro'],alerts=CATS,order=BLOCKS,visible=BLOCKS[:9],preset='standard',days=90,warn=180,critical=365,raw=1,minute=7,five=30,hour=365,daily=730)|obj(D+'prefs.json')
def midnight(t,c):return (t+c['zone']*60)//86400*86400-c['zone']*60
def connect(p):
 c=sqlite3.connect(p,timeout=4)
 c.execute('pragma busy_timeout=4000')
 return c
def events():
 e=connect(D+'events.db')
 e.executescript('''CREATE TABLE IF NOT EXISTS log(id INTEGER PRIMARY KEY AUTOINCREMENT,t INTEGER,cat TEXT,lvl INTEGER,title TEXT,note TEXT,ref TEXT,parent INTEGER,seen INTEGER,tag TEXT UNIQUE);
 CREATE INDEX IF NOT EXISTS bytime ON log(t);CREATE INDEX IF NOT EXISTS byparent ON log(parent);
 CREATE TABLE IF NOT EXISTS state(k TEXT PRIMARY KEY,v TEXT);''')
 return e
def event(e,cat,title,note='',lvl=0,ref='',t=0,tag='',parent=0,notify=True):
 t=t or now()
 if tag and e.execute('select 1 from log where tag=?',(tag,)).fetchone():return 0
 seen=int(not notify or cat not in cfg()['alerts'] or (lvl==0 and cat not in ('backup','config','system')))
 cur=e.execute('INSERT OR IGNORE INTO log(t,cat,lvl,title,note,ref,parent,seen,tag) VALUES(?,?,?,?,?,?,?,?,?)',(t,cat,lvl,title,str(note)[:240],ref,parent,seen,tag or None))
 return cur.lastrowid if cur.rowcount else 0
def readstate(e,k):
 r=e.execute('select v from state where k=?',(k,)).fetchone()
 return json.loads(r[0]) if r else None
def state(e,k,v):
 if readstate(e,k)!=v:e.execute('insert or replace into state values(?,?)',(k,json.dumps(v)))
def logone(cat,title,note='',lvl=0,ref=''):
 if not os.path.isdir(D):return
 e=events()
 with e:event(e,cat,title,note,lvl,ref)
 e.close()
def change(e,key,value,cat,title,note='',lvl=0,ref='',parent=0,first=False):
 prev=readstate(e,key)
 if prev==value:return
 state(e,key,value)
 if prev is not None or first:event(e,cat,title,note,lvl,ref,parent=parent)
def ro(p,sql,*params):
 if not os.path.isfile(p):return []
 try:
  c=sqlite3.connect('file:'+p+'?mode=ro',uri=True,timeout=.3)
  try:return c.execute(sql,params).fetchall()
  finally:c.close()
 except sqlite3.Error:return []
def importlog(e,profiles,group):
 last=readstate(e,'sync') or now()-86400*7
 names={p['id']:'№ '+str(i+1) for i,p in enumerate(profiles)}
 titles=dict(boot='Загрузка роутера',start='Запуск статистики',auto='Автопереключение VPN',manual='Выбран профиль VPN',primary='Изменён основной профиль',on='VPN включён',off='VPN выключен',slow='Высокая задержка VPN',ok='Сервер снова доступен',handshake='Нет рукопожатия',fail='Сервер не отвечает',quarantine='Карантин профиля',format='Ошибка конфигурации',wan='Нет доступа к провайдеру')
 start=now()
 for p in ['/etc/easyui/stats/vpn-stats.db','/tmp/vpn14/ram.db']:
  for t,k,x,b in ro(p,'select t,k,e,b from events where t>=? order by t',last):
   if x not in titles:continue
   n=names.get(k,'');note=(names.get(b,'Другой профиль')+' → ' if b else '')+n
   lvl=1 if x in ('auto','slow','handshake','fail','quarantine','format','wan') else 0
   issue=readstate(e,'issue-vpn')
   parent=(group or (issue[0] if issue and t>=issue[1]-45 and x in ('auto','ok','handshake','fail') else 0)) if t>=start-45 else 0
   event(e,'system' if x in ('boot','start') else 'vpn',titles[x],note,lvl,k,t,'v'+str(t)+x+k,parent,t>=start-60)
 for t,k,a,d in ro('/etc/easyui/mtu/mtu.db','select t,k,action,data from logs where t>=?',last):
  key=k.split(':')[0];d=json.loads(d);val=d.get('value') or d.get('manual') or d.get('suggest')
  old=(d.get('before') or {}).get('mtu')
  label=dict(confirmed='Подтверждён MTU',observe='Наблюдение за MTU',rollback='Откат MTU',error='Сбой проверки MTU',manual='Ручной MTU',temporary='Испытание MTU',suggest='Рекомендация MTU',original='Исходный MTU',applied='Применён MTU').get(a,'Изменение MTU')
  event(e,'mtu',label,names.get(key,'')+' · '+(str(old)+' → ' if old else '')+str(val or '—'),int(a in ['rollback','error']),key,t,'m'+str(t)+a+key,notify=t>=start-60)
 for p in ['/etc/easyui/diag15/diagnostics.db','/tmp/diag15/ram.db']:
  for t,k,good in ro(p,"select t,kind,good from events where t>=? and kind in ('full','site','speed','fav','route')",last):
   label=dict(full='Полная диагностика',site='Проверка сайта',fav='Избранный сайт',speed='Тест скорости',route='Проверка маршрута')[k]
   if k in ['fav','route'] and good:continue
   event(e,'site' if k in ['site','fav'] else 'wan',label,'Успешно' if good else 'Проверка не пройдена',int(not good),'',t,'d'+str(t)+k,group if t>=start-45 else 0,t>=start-60)
 if start-last>=390:state(e,'sync',start-90)
def serviceinfo():
 try:data=json.loads(cmd('ubus','call','service','list'))
 except ValueError:return {}
 result={}
 for k,name in SERV.items():
  ins=data.get(k,{}).get('instances',{})
  ids=[v.get('pid') for v in ins.values() if v.get('running') and v.get('pid')]
  enabled=any(x[3:]==k and x.startswith('S') for x in os.listdir('/etc/rc.d'))
  p={'awg11':'/tmp/awg11/live14','diag15':'/tmp/diag15/snapshot','mtu151':'/tmp/mtu151/guard','vpn14':'/tmp/vpn14/state','er164':R+'live'}.get(k)
  seconds=age(p) if p else None
  if k=='awg11' and txt('/tmp/awg11/state')!='Туннель отвечает':seconds=None
  if k=='er164' and (not os.path.exists(R+'live') or sys.argv[-1]=='run'):seconds=0
  dc=obj('/etc/easyui/diag15/settings.json')
  periods=[dc.get(a,d) for a,d in [('vpn',15),('wan',60),('dns',300),('route',600)] if dc.get(a,d)]
  if k=='diag15' and not periods:seconds=None
  slow=seconds is not None and seconds>dict(awg11=240,diag15=max(900,min(periods or [0])*2),mtu151=30,vpn14=150,er164=95)[k]
  status=('down' if enabled else 'off') if not ids else 'stale' if slow else 'ok'
  if k=='mtu151' and enabled and len(ids)<2:status='stale'
  ages=[]
  for pid in ids:
   parts=txt('/proc/'+str(pid)+'/stat').split(') ')[-1].split()
   if len(parts)>19:ages.append(int(time.monotonic()-int(parts[19])/os.sysconf('SC_CLK_TCK')))
  result[k]=dict(name=name,status=status,age=seconds,ids=ids,enabled=enabled,uptime=min(ages) if ages else None)
 return result
def busy():
 return any(os.path.exists('/tmp/'+x) for x in ['awg11/checking','mtu151/trial','mtu151/current','diag15/running','easyui-awg.txt']) or txt('/tmp/awg11/state').startswith(('Подключение','Проверка резерва','Нет ответа'))
def restart(k,auto=False):
 ensure(k in MANAGED)
 with open(R+'repair.lock','a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  e=events()
  with e:
   ensure(not busy(),'Идёт проверка или переключение VPN')
   status=serviceinfo().get(k,{})
   ensure(status.get('enabled') and (not auto or status.get('status') in ['stale','down']),'Служба отключена или уже восстановилась')
   ensure(e.execute("select count(*) from log where cat='service' and title like 'Перезапуск%' and t>?",(now()-1800,)).fetchone()[0]<3,'Лимит перезапусков за 30 минут')
   event(e,'service','Перезапуск службы',SERV[k]+(' · автоматически' if auto else ' · вручную'),1,k)
  rc=subprocess.run(['/etc/init.d/'+k,'restart'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20).returncode
  time.sleep(2)
  with e:event(e,'service','Команда выполнена' if rc==0 else 'Ошибка запуска',SERV[k],int(bool(rc)),k)
  e.close()
  ensure(not rc,'Служба не запустилась')
def counters():
 rows=[]
 for l in txt('/proc/stat').splitlines():
  if not l.startswith('cpu'):break
  a=list(map(int,l.split()[1:9]));rows.append((sum(a),a[3]+a[4],a[5]+a[6]))
 return rows
def cpudiff(a,b):
 return [round(100*(1-(y[1]-x[1])/max(1,y[0]-x[0])),1) if y[0]>x[0] else 0 for x,y in zip(a,b)]
def processes(old,dt):
 totals={};rows=[];page=os.sysconf('SC_PAGE_SIZE')//1024
 for n in os.listdir('/proc'):
  if not n.isdigit():continue
  s=txt('/proc/'+n+'/stat');a=s[s.rfind(')')+2:].split()
  if len(a)<22:continue
  name=s[s.find('(')+1:s.rfind(')')]
  if name.startswith(('python','ucode','sh')):
   args=txt('/proc/'+n+'/cmdline')
   for k in ['er16/monitor','mtu151','diag15','stats14','awg11/watch','easydev']:
    if k in args:name='EasyRouter · '+k.split('/')[-1];break
  tick=int(a[11])+int(a[12]);totals[n]=tick
  rows.append([name,max(0,int(a[21])*page),round(100*max(0,tick-old.get(n,tick))/max(1,dt),1)])
 return totals,sorted(rows,key=lambda a:a[1],reverse=True)[:10],sorted([r for r in rows if r[2]],key=lambda a:a[2],reverse=True)[:8]
def memory():
 m={a:int(b) for a,b in re.findall(r'(\w+):\s+(\d+)',txt('/proc/meminfo'))}
 return [m[k] for k in ('MemTotal','MemAvailable','MemFree','Cached','Buffers')]
def temps():
 out=[]
 for x in os.listdir('/sys/class/thermal') if os.path.isdir('/sys/class/thermal') else []:
  if not x.startswith('thermal_zone'):continue
  p='/sys/class/thermal/'+x+'/'
  if not txt(p+'temp'):continue
  limits=[num(p+f[:-4]+'temp')/1000 for f in os.listdir(p) if f.endswith('_type') and txt(p+f) in ['hot','critical']]
  out.append([txt(p+'type',x),round(num(p+'temp')/1000,1),min(limits) if limits else None])
 return out
def network(w):
 a={}
 for s in txt('/proc/net/dev').splitlines()[2:]:
  k,v=s.split(':',1);v=v.split()
  if k.strip() in (w,'awg0'):a[k.strip()]=(int(v[0]),int(v[8]))
 return a
def delta(old,new,dev):
 return [max(0,b-a) for a,b in zip(old.get(dev,new.get(dev,[0,0])),new.get(dev,[0,0]))]
def space():
 disk=shutil.disk_usage('/');files=[]
 for path,dirs,fs in os.walk('/etc/easyui'):
  for f in fs:
   if f.endswith('.db'):
    try:files.append((f,os.path.getsize(path+'/'+f)))
    except OSError:pass
 return dict(total=disk.total,free=disk.free,files=files)

DAY=86400
fields='t,g,dt,cpu,ram,temp,conn,d,u,vd,vu,w,wok,v,vok,n,nok,wm,vm'
schema='(t INTEGER PRIMARY KEY,g INTEGER,dt REAL,cpu REAL,ram REAL,temp REAL,conn REAL,d INTEGER,u INTEGER,vd INTEGER,vu INTEGER,w REAL,wok REAL,v REAL,vok REAL,n REAL,nok REAL,wm REAL,vm REAL)'
def data():
 c=connect(R+'samples.db')
 c.execute('attach database ? as disk',(D+'monitor.db',))
 for name in ['main.samples','disk.samples']:c.execute('create table if not exists '+name+schema)
 c.execute('create temp view allrows as select * from disk.samples union all select * from main.samples')
 return c
def flush(c,conf,clean=False):
 with c:
  c.execute('insert or replace into disk.samples select * from main.samples')
  c.execute('delete from main.samples')
  if clean:
   for old,g,key in [(0,60,'raw'),(60,300,'minute'),(300,3600,'five'),(3600,DAY,'hour')]:
    offset=conf['zone']*60 if g==DAY else 0
    cut=(now()-conf[key]*DAY+offset)//g*g-offset
    stamp='((t+%d)/%d)*%d-%d'%(offset,g,g,offset)
    if not c.execute('select 1 from disk.samples where g=? and t<? limit 1',(old,cut)).fetchone():continue
    c.execute('create temp table compact as select '+stamp+',?,sum(dt),avg(cpu),avg(ram),avg(temp),max(conn),sum(d),sum(u),sum(vd),sum(vu),sum(w),sum(wok),sum(v),sum(vok),sum(n),sum(nok),avg(wm),avg(vm) from disk.samples where g=? and t<? group by 1',(g,old,cut))
    c.execute('delete from disk.samples where g=? and t<?',(old,cut))
    c.execute('insert or replace into disk.samples select * from compact')
    c.execute('drop table compact')
   c.execute('delete from disk.samples where t<?',(now()-conf['daily']*DAY,))
 if clean:limit(c,'disk',conf['limit']*.8,'samples')
def limit(c,name,mb,table):
 def size():return c.execute('pragma '+name+'.page_count').fetchone()[0]*c.execute('pragma '+name+'.page_size').fetchone()[0]
 if size()<mb*1048576:return
 with c:
  count=c.execute('select count(*) from '+name+'.'+table).fetchone()[0]
  c.execute('delete from '+name+'.'+table+' where rowid in (select rowid from '+name+'.'+table+' order by t limit ?)',(max(1,int(count*(1-.7*mb*1048576/size()))),))
 if shutil.disk_usage(D).free>size()*2:c.execute('vacuum '+name)
def quality(samples):
 ms=[a for a in samples if a is not None and a>0]
 if not samples:return {}
 avg=sum(ms)/len(ms) if ms else None
 jitter=sum(abs(a-b) for a,b in zip(ms,ms[1:]))/(len(ms)-1) if len(ms)>1 else None
 loss=round(100*samples.count(None)/len(samples),1)
 return dict(ms=round(avg,1) if avg else None,jitter=round(jitter,1) if jitter!=None else None,loss=loss,count=len(samples),score=max(0,round(100-max(0,(avg or 0)-40)*.12-(jitter or 0)*.35-loss*2)))
def snapshot(s,t):
 snap=obj('/tmp/diag15/snapshot');prefs=obj('/etc/easyui/diag15/settings.json')
 proto=txt('/etc/split/proto','off')
 val={k:v.get('value',{}) for k,v in snap.items() if k in ['wan','vpn','dns'] and t-v.get('t',0)<max(90,3*prefs.get(k,dict(wan=60,vpn=15,dns=300)[k]))}
 w,v,n=[val.get(k,{}) for k in ['wan','vpn','dns']]
 online=w.get('good');good=v.get('good') if proto!='off' else None
 s.update(wan=w.get('dev') or s['wan'],proto=proto,link=[online,good,n.get('local')],mtu=v.get('mtu'),speed=w.get('speed'),carrier=w.get('carrier'),ip=w.get('ip'),check=[snap.get(k,{}).get('t',0) for k in ['wan','vpn','dns']],latency=[next((a.get('ms') for a in w.get('tests',[]) if a.get('rx')),None),v.get('ms'),next((x.get('ms') for x in n.get('results',[]) if x.get('code')=='OK'),None)])
 s['guard']=txt('/tmp/awg11/state')
 s['retry']=max(0,num('/tmp/awg11/retry')-int(time.monotonic()))
 s['testing']=busy()
def incident(e,key,bad,cat,badtitle,goodtitle,detail='',level=2,parent=0):
 k='issue-'+key;old=readstate(e,k)
 if bad and not old:
  i=event(e,cat,badtitle,detail,level,parent=parent)
  state(e,k,[i,now()]);return i
 if not bad and old:
  cause=e.execute('select parent from log where id=?',(old[0],)).fetchone()
  event(e,cat,goodtitle,'Длительность · '+str(max(0,now()-old[1]))+' с',0,parent=(cause and cause[0]) or old[0])
  state(e,k,None)
 return old[0] if old and bad else 0
def checks(e,s,conf,profs):
 issues=[];group=0;t=now()
 for i,(cat,label) in enumerate([('wan','Интернет'),('vpn','VPN'),('dns','DNS')]):
  val=s['link'][i]
  if val is None:continue
  name=label+' · нет связи'
  idx=incident(e,cat,not val,cat,name,label+' · связь восстановлена',s['guard'] if i==1 else '',2,group)
  if i==0:group=idx
  if not val and (not group or not i):issues.append([2,name,cat])
 for k,v in obj('/tmp/diag15/favorites').items():
  if v.get('notify') and t-v['t']<86400:issues.append([1,'Недоступен избранный сайт','site']);break
 health=obj('/tmp/awg11/health').get('rows',{})
 count=0
 for i,p in enumerate(profs,1):
  r=health.get(p['id'],{})
  if p.get('skip') or p['id']==s['active']:continue
  if r.get('fail') or r.get('bad'):
   count+=1
   if not group:issues.append([1,'Сервер № '+str(i)+' · нет ответа','vpn',p['id']])
  elif r.get('ms',0)>300:issues.append([1,'Сервер № %d · %d мс'%(i,r['ms']),'vpn',p['id']])
 s['failed']=count
 for key,bad,title in [('cpu',s['cores'][0]>90,'Загрузка CPU выше 90%'),('ram',s['ram']>90,'Мало доступной памяти'),('temp',any(lim and val>=lim-10 for _,val,lim in s['sensors']),'Температура близка к порогу оборудования'),('disk',s['space']['free']<max(16*1048576,s['space']['total']*.03),'Мало места на накопителе')]:
  if bad:
   s['since'].setdefault(key,t)
   if t-s['since'][key]<dict(cpu=120,ram=60).get(key,0):continue
   issues.append([1,title,key])
  else:s['since'].pop(key,None)
  incident(e,key,bad,'disk' if key=='disk' else 'cpu',title,'Показатель в норме · '+key,level=1)
 for k,x in s['services'].items():
  status=x['status'];bad=status in ['down','stale'];title=x['name']+' · '+dict(off='выключено',ok='работает',down='остановлено',stale='нет свежих данных')[status]
  change(e,'svc'+k,status,'service',title,lvl=int(bad),ref=k,first=bad)
  x['restarts']=e.execute("select count(*) from log where title like 'Перезапуск%' and ref=? and t>?",(k,t-DAY)).fetchone()[0]
  if bad:
   issues.append([1,title,'service',k]);s['since'].setdefault(k,t)
  else:s['since'].pop(k,None)
 s['issues']=issues
 importlog(e,profs,group)
def inventory(e,s):
 online=set(txt('/tmp/easydev/online').splitlines())
 seen={l.split()[0] for l in txt('/etc/easy/seen').splitlines() if l}
 known=set(readstate(e,'known') or seen)
 for x in list(seen-known)[:30]:event(e,'device','Новое устройство','Откройте список устройств',1,x)
 s.update(clients=len(online),added=len(seen-known))
 if seen:state(e,'known',sorted(seen))
 wifi=[]
 wlan=set()
 for line in cmd('iw','dev').splitlines():
  if line.strip().startswith('Interface '):iface=line.split()[1]
  m=re.search(r'channel (\d+) \((\d+) MHz',line)
  if m and 'iface' in locals():
   users=set(re.findall(r'^Station ([a-fA-F0-9:]{17})',cmd('iw','dev',iface,'station','dump'),re.M))
   wlan.update(users);wifi.append([round(int(m[2])/1000,1),int(m[1]),len(users)])
 s['wifi']=wifi
 s['wireless']=len(wlan);s['clients']=len(wlan|online)
 change(e,'radios',[x[:2] for x in wifi],'wifi','Изменение Wi-Fi','Каналы · '+', '.join(str(x[1]) for x in wifi))
 addr=re.findall(r'inet ([0-9.]+/\d+)',cmd('ip','-4','-o','addr','show','dev',s['wan']))
 change(e,'uplink',hashlib.sha256((s['wan']+str(addr)).encode()).hexdigest(),'wan','Изменился адрес или интерфейс WAN')
 change(e,'archive',txt('/etc/easyui/result16'),'backup','Состояние импорта',txt('/etc/easyui/result16')[:60])
 change(e,'mode',s['proto'],'config','Режим VPN изменён',s['proto'])
 for key,path,title in [('wifi','/etc/config/wireless','Wi-Fi'),('vpn','/etc/easyui/vpn.json','Профили VPN'),('device','/etc/easy/devices.conf','Правила устройств'),('dns','/etc/config/dhcp','DHCP и DNS'),('site','/etc/split/vpn-domains.txt','Сайты VPN'),('direct','/etc/split/direct-domains.txt','Прямые исключения'),('diag','/etc/easyui/diag15/settings.json','Диагностика'),('mtu','/etc/easyui/mtu/settings.json','Настройки MTU'),('stats','/etc/easyui/stats/settings.json','Статистика VPN')]:
  change(e,'hash'+key,hashlib.sha256(txt(path).encode()).hexdigest(),'config','Изменены настройки',title)
def journal(e):
 return dict(count=e.execute('select count(*) from log where seen=0').fetchone()[0],recent=e.execute('select id,t,title,lvl from log order by t desc,id desc limit 4').fetchall())
def interval(conf,hot,over):
 return (60 if over else 30) if not hot or over else dict(Lite=5,Standard=3).get(conf['tier'],2)
def monitor():
 global stop
 stop=False
 def halt(*_):
  global stop
  stop=True
 signal.signal(signal.SIGTERM,halt)
 c=data();e=events();hw=obj(HW);t=now()
 with e:
  change(e,'bootid',txt('/proc/sys/kernel/random/boot_id'),'system','Загрузка роутера','Причина не определена')
  change(e,'version','1.6.4','system','Установлен EasyRouter 1.6.4',first=True)
  event(e,'service','Мониторинг запущен','EasyRouter 1.6.4')
 s=dict(wan=hw['wan'],since={},services={},sensors=[],space=space(),load=[],clients=0,wifi=[],quality=[{},{}])
 prev=counters();net=network(s['wan']);pids={};tick=prev[0][0];last=time.monotonic();slow=client=written=clean=sample=0
 qualitybuf=[[],[]];stamps=[0,0];rates=[];started=last
 tick=0;child=None
 conf=cfg();lastcount=0;time.sleep(1)
 while not stop:
  try:
   t=now();m=time.monotonic();dt=m-last
   hot=age(R+'watch')<12
   if dt<interval(conf,hot,s.get('ram',0)>92 or s.get('cores',[0])[0]>95) and slow and not (hot and not lastcount):
    time.sleep(.5 if hot else 1);continue
   lastcount=hot
   cur=counters();s['cores']=cpudiff(prev,cur);s['irq']=round((cur[0][2]-prev[0][2])*100/max(1,cur[0][0]-prev[0][0]),1);prev=cur
   s['time']=t;s['uptime']=int(m);s['memory']=memory();s['ram']=round(100*(1-s['memory'][1]/s['memory'][0]),1)
   snapshot(s,t);new=network(s['wan'])
   d,u=delta(net,new,s['wan']);vd,vu=delta(net,new,'awg0');last=m;net=new
   if dt>100:d=u=vd=vu=0
   s['rate']=[round(a/dt) for a in (d,u,vd,vu)]
   for i in range(2):
    if s['link'][i]!=None and s['check'][i]!=stamps[i]:
     stamps[i]=s['check'][i];q=qualitybuf[i]
     q.append(s['latency'][i] or 0 if s['link'][i] else None);del q[:-60];s['quality'][i]=quality(q)
   if t-sample>=10:
    sample=t;s['sensors']=temps();s['temp']=max((a[1] for a in s['sensors']),default=None)
    s['conn']=[num('/proc/sys/net/netfilter/nf_conntrack_'+x) for x in ['count','max']]
    s['load']=txt('/proc/loadavg').split()[:3]
    s['freq']=[num('/sys/devices/system/cpu/cpu0/cpufreq/'+x)//1000 for x in ['scaling_cur_freq','cpuinfo_max_freq']]
    pids,s['process'],s['heavy']=processes(pids,cur[0][0]-tick);tick=cur[0][0]
   if t-slow>= (15 if hot else 30) or os.path.exists(R+'refresh'):
    if os.path.exists(R+'refresh'):os.unlink(R+'refresh')
    slow=t;conf=cfg();s['services']=serviceinfo();s['space']=space()
    vpn=obj('/etc/easyui/vpn.json');profs=vpn.get('awg',[]);s['active']=vpn.get('active',{}).get('awg')
    s['number']=next((i for i,p in enumerate(profs,1) if p['id']==s['active']),None)
    s['main']=txt('/etc/easyui/primary');s['profiles']=len(profs)
    with e:
     if t-client>=60:inventory(e,s);client=t
     checks(e,s,conf,profs);s.update(journal(e))
     change(e,'trial',bool(obj('/tmp/mtu151/current')),'mtu','Выполняется подбор MTU' if os.path.exists('/tmp/mtu151/current') else 'Проверка MTU завершена')
    if conf['repair'] and m-started>240 and not busy() and s['ram']<90 and s['space']['free']>16*1048576:
     for k in MANAGED:
      if k in s['since'] and t-s['since'][k]>180 and s['services'][k]['enabled']:
       try:restart(k,True)
       except Exception:pass
       s['since'][k]=t;break
   times=[]
   for val in s['link']:times.extend([dt if val!=None else 0,dt if val else 0])
   if 0<dt<100 and s['space']['free']>8*1048576:
    with c:c.execute('insert or replace into main.samples values ('+','.join(['?']*19)+')',[t,0,dt,s['cores'][0],s['ram'],s['temp'],s['conn'][0],d,u,vd,vu,*times,*s['latency'][:2]])
   if t-written>=300 and s['space']['free']>8*1048576:
    flush(c,conf,t-clean>=3600);written=t
    if t-clean>=3600:
     clean=t
     with e:
      for i,k in enumerate(['days','warn','critical']):e.execute('delete from log where lvl=? and t<?',(i,t-conf[k]*DAY))
     limit(e,'main',conf['limit']*.2,'log')
   s['saved']=written;s['today']=c.execute('select sum(d),sum(u),sum(vd),sum(vu) from allrows where t>=?',(midnight(t,conf),)).fetchone()
   rates.append([t,*s['rate']]);rates=[x for x in rates if t-x[0]<=65];s['rates']=rates
   s['ok']=True;put(R+'live',s)
   if m-tick>=60 and (not child or child.poll()!=None):
    tick=m;opts=obj('/etc/easyui/center17.json')
    if opts.get('alerts') or opts.get('telegram') or opts.get('learn') in ('auto','ask'):
     child=subprocess.Popen(['python3','-B','/usr/libexec/er16/center.py','tick'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
   if os.path.isfile(R+'fault'):os.unlink(R+'fault')
  except Exception as exc:
   tb=exc.__traceback__
   while tb.tb_next:tb=tb.tb_next
   put(R+'fault',[type(exc).__name__,tb.tb_lineno]);time.sleep(3)
 flush(c,cfg());c.close();e.close()
def report(o,conf):
 t=now();span=o.get('span',DAY);ensure(span in [60,300,3600,DAY,7*DAY,30*DAY,'today','yesterday','month'])
 midnight0=midnight(t,conf);start=midnight0 if span=='today' else midnight0-DAY if span=='yesterday' else midnight0-(time.gmtime(t+conf['zone']*60).tm_mday-1)*DAY if span=='month' else t-span
 if span=='yesterday':t=midnight0-1
 c=data();e=events();step=max(1,(t-start)//80)
 scalar='sum(dt),sum(d),sum(u),sum(vd),sum(vu),sum(w),sum(wok),sum(v),sum(vok),sum(n),sum(nok),avg(wm),avg(vm),max(cpu),avg(cpu),max(ram),avg(ram),max(temp),avg(temp),min(temp),max(conn),max(d/dt),max(u/dt),min(t)'
 def query(cols,group='',extra=()):return c.execute('select '+cols+' from allrows where t between ? and ? '+group,(*extra,start,t)).fetchall()
 total=query(scalar)[0]
 rows=query('min(t),avg(cpu),avg(ram),avg(temp),max(conn),sum(d)/sum(dt),sum(u)/sum(dt),sum(vd)/sum(dt),sum(vu)/sum(dt),sum(wok)/nullif(sum(w),0),sum(vok)/nullif(sum(v),0),sum(nok)/nullif(sum(n),0),avg(wm),avg(vm)','group by t/'+str(step)+' order by 1')
 days=query('((t+?)/86400)*86400-?,sum(d),sum(u),sum(vd),sum(vu)','group by 1 order by 1',(conf['zone']*60,conf['zone']*60))
 counts=e.execute('select title,count(*) from log where t between ? and ? group by title order by count(*) desc limit 35',(start,t)).fetchall()
 dur=e.execute("select note from log where t between ? and ? and title='VPN · связь восстановлена'",(start,t)).fetchall()
 c.close();e.close()
 return dict(rows=rows,days=days,total=total,counts=counts,fromTime=start,toTime=t,mttr=[int(re.findall('[0-9]+',x[0])[0]) for x in dur if re.findall('[0-9]+',x[0])])
def api(op,o):
 conf=cfg()
 if op=='report':return report(o,conf)
 if op=='prefs':return dict(prefs=conf)
 if op=='save':
  for k,options in [('alerts',CATS),('visible',BLOCKS),('order',BLOCKS)]:
   if k in o:
    a=o[k];ensure(isinstance(a,list) and len(set(a))==len(a) and set(a)<=set(options) and (k!='order' or len(a)==len(options)));conf[k]=a
  for k,low,hi in [('limit',4,16),('raw',1,7),('minute',1,30),('five',1,180),('hour',1,730),('daily',1,1460),('days',1,730),('warn',1,730),('critical',1,1460),('zone',-720,840)]:
   if k in o:ensure(type(o[k])==int and low<=o[k]<=hi);conf[k]=o[k]
  ensure(conf['raw']<=conf['minute']<=conf['five']<=conf['hour']<=conf['daily'],'Сроки хранения должны идти по возрастанию')
  if 'repair' in o:conf['repair']=bool(o['repair'])
  if 'preset' in o:ensure(o['preset'] in ['compact','standard','full','custom']);conf['preset']=o['preset']
  put(D+'prefs.json',conf);logone('config','Изменены настройки мониторинга','Главная, уведомления или хранение')
  put(R+'refresh',1);return dict(prefs=conf)
 if op=='restart':restart(o['id']);put(R+'refresh',1);return {}
 if op=='services':return dict(services=serviceinfo())
 if op=='integrity':
  result=[]
  for base,ds,fs in os.walk('/etc/easyui'):
   for n in fs:
    if n.endswith('.db'):result.append([n,ro(base+'/'+n,'pragma quick_check')==[('ok',)]])
  ensure(result);ok=all(x[1] for x in result)
  logone('disk','Проверка баз данных','Все базы исправны' if ok else 'Требуется проверка',0 if ok else 2);return dict(result=result)
 e=events()
 if op=='read':
  with e:
   if o.get('id'):e.execute('update log set seen=1 where id=?',(int(o['id']),))
   else:e.execute('update log set seen=1 where seen=0')
  put(R+'refresh',1);return journal(e)
 if op=='events':
  query=['t between ? and ?'];args=[int(o.get('from',0)),int(o.get('to',now()))]
  for k in ['cat','lvl','ref','seen']:
   if k in o and o[k]!='':query.append(k+'=?');args.append(o[k])
  if o.get('text'):
   key=o['text'][:80].lower()
   e.create_function('has',1,lambda s:int(key in s.lower()))
   query.append('has(title||note)')
  if o.get('group'):query.append('(parent=0 or not exists(select 1 from log q where q.id=a.parent))')
  if o.get('id'):
   key=int(o['id']);a=e.execute('select parent,t from log where id=?',(key,)).fetchone()
   ensure(a,'Событие удалено');key=a[0] or key
   query=['(id=? or parent=?)'];args=[key,key]
  rows=e.execute('select id,t,cat,lvl,title,note,ref,parent,seen,(select count(*) from log b where b.parent=a.id) from log a where '+' and '.join(query)+(' order by t,id' if o.get('id') else ' order by t desc,id desc')+' limit 41 offset ?',(*args,max(0,int(o.get('offset',0))))).fetchall()
  return dict(rows=rows,**journal(e))
 raise ValueError('Неизвестный запрос')
if __name__=='__main__':
 for path in [D,R]:os.makedirs(path,exist_ok=True)
 if sys.argv[1]=='run':monitor()
 else:
  try:print(json.dumps(dict(ok=True,**api(sys.argv[1],json.loads(sys.argv[2]))),ensure_ascii=False))
  except Exception as ex:print(json.dumps(dict(ok=False,error=str(ex) if type(ex)==ValueError else 'Мониторинг · '+type(ex).__name__)))
