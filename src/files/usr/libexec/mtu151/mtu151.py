import sys,os,sqlite3,json,re,time,fcntl,hashlib,signal,struct,socket
sys.path.insert(0,'/usr/libexec/diag15')
import diag15 as net
from diag15 import read,obj,put,run,out,now,mono,need,ok,fail
R='/tmp/mtu151/'
D='/etc/easyui/mtu/'
B='/usr/libexec/mtu151/'
W='/tmp/awg11/'
os.umask(0o077)
for folder in (R,D):os.makedirs(folder,exist_ok=True)
db=sqlite3.connect(D+'mtu.db',timeout=3)
db.executescript('''
CREATE TABLE IF NOT EXISTS profiles(k TEXT PRIMARY KEY,id TEXT,wan TEXT,data TEXT);
CREATE TABLE IF NOT EXISTS logs(k TEXT,t INTEGER,action TEXT,data TEXT);
CREATE INDEX IF NOT EXISTS logid ON logs(k,t);
CREATE TABLE IF NOT EXISTS budget(day TEXT PRIMARY KEY,bytes INTEGER);
''')
defaults=dict(mode='auto',margin=16,days=7,watch=300,limit=100,start=3,end=6,zone=600,new=True,smart=True,strategy='balanced',active='suggest',step=40,fine=8,repeat=5,low=1280)
def settings():return {**defaults,**obj(D+'settings.json')}
def stamp():return now()+int(settings()['zone'])*60
def today():return time.strftime('%Y%m%d',time.gmtime(stamp()))
def unlink(p):
 try:os.unlink(p)
 except FileNotFoundError:pass
def lock(name,block=True):
 f=open(name,'a')
 fcntl.flock(f,fcntl.LOCK_EX|(0 if block else fcntl.LOCK_NB))
 return f
def digest(v):return hashlib.sha256(v.encode()).hexdigest()[:20]
def connection():
 dev,gw=net.wan()
 return dev+'-'+digest(str(gw)+'/'+dev)
def catalog():
 d=obj('/etc/easyui/vpn.json')
 return {p['id']:p for p in d['awg'] if re.fullmatch('[a-zA-Z0-9_-]+',p['id'])},d['active'].get('awg')
def profile(i):
 p=catalog()[0][i];w=connection();k=i+':'+digest(p['conf'])+':'+w
 m=re.search(r'(?im)^\s*mtu\s*=\s*(\d+)',p['conf'])
 base=int(m[1]) if m else 1420
 r=db.execute('SELECT data FROM profiles WHERE k=?',(k,)).fetchone()
 return dict(id=i,key=k,wan=w,base=base,mode='auto',explicit=bool(m))| (json.loads(r[0]) if r else {})
def log(p,action,detail=None):
 with db:db.execute('INSERT INTO logs VALUES(?,?,?,?)',(p['key'],now(),action,json.dumps(detail or {})))
def save(p,action=''):
 with db:
  db.execute('INSERT OR REPLACE INTO profiles VALUES(?,?,?,?)',(p['key'],p['id'],p['wan'],json.dumps(p)))
  if action:db.execute('INSERT INTO logs VALUES(?,?,?,?)',(p['key'],now(),action,json.dumps({k:p.get(k) for k in ('value','suggest','mode','result','manual','before','after','error')})))
def target(p):
 if p['mode']=='manual':return p['manual']
 if p['mode']=='original' or settings()['mode']!='auto':return p['base']
 return p.get('value') or p['base']
def linux(d,key='mtu'):return int(read('/sys/class/net/'+d+'/'+key,'0'))
def apply(dev,n):
 need(1280<=n<=1500 and dev in ('awg0','awgopt'),'Недопустимый MTU')
 need(run('ip','link','set','dev',dev,'mtu',str(n))[0]==0 and linux(dev)==n,'MTU не применён')
def identity(i):
 d=catalog();p=d[0].get(i)
 if not p or d[1]!=i or net.proto()!='awg' or not linux('awg0','ifindex'):return False
 pubs=re.findall(r'(?im)^\s*publickey\s*=\s*(\S+)',p['conf'])
 return bool(pubs and pubs[0] in out('awg','show','awg0','peers').split())
def same(g):
 return linux('awg0','ifindex')==g.get('idx') and identity(g['id'])
def arm(p,n,period,kind):
 with lock(R+'triallock'):
  g=obj(R+'trial')
  need(not g or g['id']==p['id'],'Другой тест активен')
  need(identity(p['id']) and profile(p['id'])['key']==p['key'],'Изменилось подключение')
  need(abs(mono()-float(read(R+'guard','0')))<10,'Таймер недоступен')
  g=dict(id=p['id'],key=p['key'],idx=linux('awg0','ifindex'),old=g.get('old',linux('awg0')),new=n,until=mono()+period,kind=kind)
  put(R+'trial',g);apply('awg0',n)
def rollback(reason):
 with lock(R+'triallock'):
  g=obj(R+'trial')
  if not g:return
  if same(g) and linux('awg0')==g['new']:apply('awg0',g['old'])
  log(g,'rollback',dict(reason=reason,value=g['old']))
  unlink(R+'trial')
def guard():
 while True:
  try:
   with open(R+'guard.next','w') as f:f.write(str(mono()))
   os.replace(R+'guard.next',R+'guard')
   g=obj(R+'trial')
   if g:
    if mono()>g['until'] or os.path.exists(R+'stop') or not same(g) or profile(g['id'])['key']!=g['key']:rollback('timeout')
    elif read(W+'state').startswith(('Нет ответа','Проверка резерва','Повтор через','Проверка провайдера')):rollback('connection')
  except Exception:pass
  time.sleep(2)
def spend(count):
 with db:
  db.execute('INSERT OR IGNORE INTO budget VALUES(?,0)',(today(),))
  need(db.execute('UPDATE budget SET bytes=bytes+? WHERE day=? AND bytes+?<=?',(count,today(),count,settings()['limit']*1048576)).rowcount,'Достигнут дневной лимит')
def spent():
 x=db.execute('SELECT bytes FROM budget WHERE day=?',(today(),)).fetchone()
 return x[0] if x else 0
def check(p):
 need(not os.path.exists(R+'stop'),'Отменено')
 need(net.proto()=='awg' and not read(W+'state').startswith(('Нет ответа','Проверка резерва','Повтор через','Проверка провайдера')),'Смена канала или нет связи')
 need(connection()==p['wan'],'Смена провайдера')
def progress(p,label):
 put(R+'status',dict(id=p['id'],step=label,t=now()))
def echo(dev,n,rounds):
 # IPv4 echo with DF, restricted to the same fixed diagnostic hosts.
 hosts=['1.1.1.1','9.9.9.9','8.8.8.8']
 spend((n+200)*2*rounds*3)
 hits=0
 with socket.socket(socket.AF_INET,socket.SOCK_RAW,socket.IPPROTO_ICMP) as s:
  s.setsockopt(socket.SOL_SOCKET,socket.SO_BINDTODEVICE,dev.encode()+b'\0')
  s.setsockopt(socket.IPPROTO_IP,10,2)
  for _ in range(rounds):
   pending={}
   for addr in hosts:
    tag=os.urandom(4);pending[tag]=addr
    msg=b'\x08\0\0\0'+tag+bytes(n-28)
    val=sum(v[0] for v in struct.iter_unpack('!H',msg+b'\0'*(n%2)))
    while val>>16:val=(val&65535)+(val>>16)
    try:s.sendto(msg[:2]+struct.pack('!H',65535-val)+msg[4:],(addr,0))
    except OSError:pass
   end=mono()+1.1
   while pending and mono()<end:
    s.settimeout(max(.01,end-mono()))
    try:b,src=s.recvfrom(2048)
    except OSError:break
    j=(b[0]&15)*4;tag=b[j+4:j+8]
    if b[j]==0 and pending.get(tag)==src[0]:hits+=1;del pending[tag]
 return hits
def transfer(p,dev,ip,repeat=False):
 check(p)
 n=linux(dev);progress(p,'HTTPS ↓ ↑ · '+str(n))
 host='speed.cloudflare.com'
 spend(1350000 if not repeat else 1050000)
 r=dict(mtu=n,ok=False)
 ans=net.dns('example.com','1.1.1.1',dev)
 if not ans['addr']:ans=net.dns('example.com','1.0.0.1',dev)
 r['dns']=ans['code'] if ans['addr'] else 'FAIL'
 a=net.curl(dev,host,ip,'/__down?bytes=524288',524288)
 r.update(down=a.get('down'),code=a.get('code'),ms=a.get('tcp'))
 if not net.webok(a) or a.get('size')!=524288:return r
 check(p)
 u=net.curl(dev,host,ip,'/__up',65536,262144)
 r.update(up=u.get('up'),sent=u.get('code'),ok=net.webok(u) and u.get('code')==200 and ans['code']=='OK')
 if r['ok'] and not repeat:
  check(p)
  small=net.curl(dev,host,ip,'/__down?bytes=65536',65536)
  r['ok']=net.webok(small) and small.get('size')==65536 and net.webok(net.curl(dev,host,ip,'/__up',65536,65536))
 return r
def clean():
 if os.path.exists(R+'owned'):
  run('ip','link','del','awgopt');unlink(R+'owned')
 for name in ['conf','lines','addr']:unlink(R+name)
def setup(p):
 k=p['id'];need(k in net.profiles(),'Исключён, дубликат или уже активен')
 need(run('ucode',B+'prep.uc','prep',k)[0]==0,'Профиль не поддерживается')
 need(run('ip','link','add','awgopt','type','amneziawg')[0]==0,'Интерфейс занят')
 put(R+'owned',1)
 for args in [('awg','setconf','awgopt',R+'conf'),('ip','addr','add',read(R+'addr')+'/32','dev','awgopt','noprefixroute'),('ip','link','set','awgopt','mtu',str(p['base']),'up')]:
  need(run(*args)[0]==0,'Не удалось запустить профиль')
 need(net.alive('awgopt') if hasattr(net,'alive') else net.ping('awgopt','1.1.1.1',2).get('rx') or net.webok(net.https('awgopt')),'Нет ответа через резерв')
def search(p,isLive,action):
 dev='awg0' if isLive else 'awgopt';c=settings()
 check(p)
 need(1280<=p['base']<=1500,'Исходный MTU вне диапазона')
 if not isLive:setup(p)
 else:need(identity(p['id']),'Активный профиль не совпал')
 start=linux(dev);top=min(start,p['base']);low=min(top,c['low']);tests={}
 ips=net.dns('speed.cloudflare.com')['addr'];need(ips and net.public(ips[0]),'Нет DNS тестового сервера')
 ip=ips[0]
 if isLive:need(net.webok(net.https(dev)),'Нет исходного HTTPS')
 def probe(n,rounds=1):
  check(p);progress(p,'Проверка DF · '+str(n))
  hits=echo(dev,n,rounds);tests[str(n)]=[hits,rounds*3];return hits
 baseline=probe(1200,2);best=top
 if baseline>=4:
  for n in list(range(top,low,-c['step']))+[low]:
   if probe(n)>=2:
    best=n
    while best+c['fine']<top and str(best+c['fine']) not in tests and probe(best+c['fine'])>=2:best+=c['fine']
    break
  else:best=low
  if probe(best,c['repeat'])<max(2,c['repeat']*2):best=max(low,best-c['step'])
 margin=max(0,c['margin']+dict(safe=16,fast=-8,balanced=0)[c['strategy']])
 candidate=max(low,best-margin) if best<top else best
 before=transfer(p,dev,ip)
 if not before['ok'] and best==top and baseline>=4:before=transfer(p,dev,ip)
 p.update(tests=tests,before=before,threshold=best,at=now(),baseline=baseline,after=None,attempts=[],error='')
 if action=='manual':values=[p['manual']]
 elif action=='original':values=[p['base']]
 elif action in ('candidate','temporary'):values=[p['test']]
 else:
  values=([start] if before['ok'] and (best==top or baseline<4) else [])+[candidate,max(low,candidate-c['step']),low]
 if isLive and action=='suggest':
  p.update(suggest=next((x for x in values if x!=start or before['ok']),None),result='suggest');save(p,'suggest');return
 for n in dict.fromkeys(values):
  check(p)
  if n==start and not before['ok']:continue
  if isLive:arm(p,n,100,'test')
  else:apply(dev,n)
  a=before if n==start else transfer(p,dev,ip)
  p['attempts'].append(a)
  if not a['ok']:continue
  b=transfer(p,dev,ip,True)
  if n==start and not b['ok'] and best==top:b=transfer(p,dev,ip,True)
  if not b['ok']:continue
  check(p)
  need(profile(p['id'])['key']==p['key'],'Профиль изменён')
  if n!=start:probe(n,c['repeat'])
  p.update(suggest=n,after=b,result='ready')
  if isLive:
   need(obj(R+'trial').get('new')==n and linux(dev)==n,'Значение откачено')
   if action=='temporary':
    arm(p,n,c['watch'],'temporary');log(p,'temporary',dict(value=n));return
   if n!=start:
    duration=c['watch'];arm(p,n,duration+90,'observe')
    g=obj(R+'trial');g.update(end=mono()+duration,pending=p,action=action,ip=ip,next=mono()+30)
    put(R+'trial',g);log(p,'observe',dict(value=n));return
   unlink(R+'trial')
  confirm(p,action);return
 raise ValueError('Передача не подтверждена')
def confirm(p,action):
 if action=='manual':p.update(mode='manual',result='saved')
 elif action=='original':p.update(mode='original',result='saved')
 elif action in ('auto','candidate') and settings()['mode']=='auto':
  p.update(mode='auto',previous=target(p),value=p['suggest'],result='confirmed')
 else:p['result']='suggest'
 save(p,'confirmed' if p['result']!='suggest' else 'suggest')
def observe():
 g=obj(R+'trial')
 if not g or g.get('kind')!='observe' or 'pending' not in g:return
 if mono()<min(g['end'],g['next']):return
 p=g['pending']
 try:
  check(p);need(same(g) and linux('awg0')==g['new'])
  if mono()<g['end']:
   spend(32000);need(net.webok(net.https('awg0')),'HTTPS')
   g['next']=mono()+30
   with lock(R+'triallock'):
    if obj(R+'trial').get('until')==g['until']:put(R+'trial',g)
  else:
   r=transfer(p,'awg0',g['ip'],True)
   with lock(R+'triallock'):
    need(r['ok'] and obj(R+'trial').get('until')==g['until'] and same(g))
    p['after']=r;confirm(p,g['action']);unlink(R+'trial')
 except Exception:rollback('failed')

def execute(k,action,value=0):
 p=profile(k);live=catalog()[1]==k
 if action=='manual':p['manual']=value
 if action=='candidate':p['test']=value
 if action=='temporary':p['test']=value
 try:
  if live:need(not obj(R+'trial'),'Идёт наблюдение')
  with lock(W+'probe15.lock'):
   check(p);need((catalog()[1]==k)==live,'Профиль переключён')
   search(p,live,action)
 except Exception as e:
  if live and obj(R+'trial').get('id')==k:rollback('failed')
  prev=profile(k)
  for key in ['tests','before','after','attempts','baseline','threshold']:
   if key in p:prev[key]=p[key]
  prev.update(error=str(e) if type(e)==ValueError else type(e).__name__,at=now(),result='error')
  save(prev,'error')
 finally:
  if not live:clean()
  unlink(R+'status')
def work():
 clean()
 unlink(R+'current');unlink(R+'status')
 last=0
 while True:
  try:
   observe()
   with lock(R+'q.lock'):
    queue=obj(R+'queue',[])
    if os.path.exists(R+'stop'):
     queue=[];put(R+'queue',[]);rollback('cancel');unlink(R+'stop')
    if queue:
     req=queue.pop(0);put(R+'queue',queue);put(R+'current',req)
    else:req=None
   if req:
    execute(*req);unlink(R+'current');time.sleep(2);continue
   if mono()-last>60 and os.path.exists(B+'schedule.py'):
    last=mono();run('python3','-B',B+'schedule.py',timeout=25)
  except Exception as e:
   put(R+'fault',dict(t=now(),error=type(e).__name__));unlink(R+'current')
  time.sleep(2)
def enqueue(items):
 with lock(R+'q.lock'):
  q=obj(R+'queue',[]);keys={r[0] for r in q}
  if obj(R+'current'):keys.add(obj(R+'current')[0])
  for x in items:
   if x[0] not in keys:q.append(x);keys.add(x[0])
  put(R+'queue',q)
def report():
 q=obj(R+'status');g=obj(R+'trial')
 for n,i in enumerate(catalog()[0],1):
  p=profile(i)
  print(n,p.get('result'),p.get('error'),p.get('threshold'),p.get('suggest'),p.get('value'),p.get('before'),p.get('after'),q.get('step') if q.get('id')==i else '')
 print('left',len(obj(R+'queue',[])),'trial',g.get('new'),int(g.get('end',mono())-mono()),'live',linux('awg0'),'fault',obj(R+'fault'))
if __name__=='__main__':
 {'worker':work,'guard':guard,'report':report}[sys.argv[1]]()
