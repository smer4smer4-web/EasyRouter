import os,sys,json,base64,hashlib,time,secrets,sqlite3,re,subprocess,io,tarfile,tempfile,shutil,fcntl
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
os.umask(0o077)
TMP='/tmp/er16/'
LIMIT=32*1024**2
B='/usr/libexec/er16/'
BASE='etc/easyui/vpn.json etc/easyui/primary etc/easyui/diag15/settings.json etc/easyui/mtu/settings.json etc/easyui/stats/settings.json etc/easy/devices.conf etc/split/ip-direct.txt etc/split/ip-vpn.txt etc/split/vpn-domains.txt etc/split/direct-domains.txt etc/split/direct-ips.txt etc/xray-tp/subs.list etc/xray-tp/servers.txt etc/xray-tp/server'.split()
DB='etc/easyui/diag15/diagnostics.db etc/easyui/stats/vpn-stats.db etc/easyui/stats/health.json'.split()
BASE+=['etc/easyui/monitor/prefs.json','etc/easyui/diag15/reserve.json']
DB+=['etc/easyui/monitor/monitor.db','etc/easyui/monitor/events.db']
MTU='etc/easyui/mtu/mtu.db'
def need(q,s='Некорректный архив или запрос'):
 if not q:raise ValueError(s)
def call(*args):return subprocess.check_output(args,stderr=subprocess.DEVNULL,timeout=30).decode().strip()
def read(p):
 with open(p,'rb') as f:return f.read()
def put(p,b,mode=0o600):
 os.makedirs(os.path.dirname(p),exist_ok=True)
 with tempfile.NamedTemporaryFile(dir=os.path.dirname(p),delete=False) as f:
  f.write(b);os.fchmod(f.fileno(),mode);f.flush();os.fsync(f.fileno())
 os.replace(f.name,p)
def board():
 d=json.loads(call('ubus','call','system','board'))
 return [d['model'],d['board_name'],d['release']['version'],d['kernel']]
def info():
 d=json.loads(read(B+'hardware.json'));m=board()
 pairs=[['Модель',m[0]],['OpenWrt',m[2]],['Ядро',m[3]],['Архитектура',d['arch']],['Ядер',d['cores']],['ОЗУ',str(d['ram'])+' МиБ'],['Свободно на диске',str(shutil.disk_usage('/').free//1048576)+' МиБ'],['Пакеты',d['pkg']],['LAN',d['lan']],['WAN при установке',d['wan']],['Радиомодули',d['wifi'] or 'Нет'],['Режим',d['tier']],['AmneziaWG',d['awg']],['SQLite',sqlite3.sqlite_version]]
 if os.path.exists('/etc/easyui/result16'):pairs.append(['Импорт',read('/etc/easyui/result16').decode()])
 if os.path.exists('/etc/easyui/pending16'):pairs.append(['Ожидает запуска','Импорт настроек'])
 return dict(pairs=pairs,model=m[0])
def snapshot(p):
 if not p.endswith('.db'):return read(p)
 with tempfile.TemporaryDirectory(dir=TMP) as t:
  a=sqlite3.connect('file:'+p+'?mode=ro',uri=True);b=sqlite3.connect(t+'/db')
  try:
   a.backup(b);need(b.execute('pragma quick_check').fetchone()==('ok',))
  finally:a.close();b.close()
  return read(t+'/db')
def cipher(password,salt):
 need(12<=len(password)<=128,'Пароль от 12 до 128 символов')
 return AESGCM(hashlib.pbkdf2_hmac('sha256',password.encode(),salt,600000,32))
def seal(raw,password):
 head=b'ER16'+os.urandom(28)
 return head+cipher(password,head[4:20]).encrypt(head[20:],raw,head)
def unseal(blob,password):
 need(blob[:4]==b'ER16')
 try:return cipher(password,blob[4:20]).decrypt(blob[20:32],blob[32:],blob[:32])
 except Exception:raise ValueError('Неверный пароль или архив повреждён')
def allowed(k,h):
 need(k in ['full','project','portable'])
 return BASE+([] if k=='portable' else [MTU])+(DB if h or k=='full' else [])
def fullpaths():
 return json.loads(read(B+'paths.json'))+['etc/config/'+x for x in os.listdir('/etc/config') if re.fullmatch(r'[\w.-]+',x)]+['etc/crontabs/root','etc/nftables.d/91-split-ips.nft','etc/nftables.d/92-easy-dev.nft','etc/nftables.d/93-easy17.nft','etc/easyui/center17.json','etc/sing-box/config.json','etc/xray-tp/config.json','etc/xray-tp/servers.map','etc/xray-tp/hwid','etc/split/channel','etc/split/proto','etc/split/last-proto']
def pack(kind,h,password):
 paths=allowed(kind,h)
 if kind=='full':paths+=fullpaths()
 data=io.BytesIO();total=0
 with tarfile.open(fileobj=data,mode='w:gz',compresslevel=2) as t:
  def add(n,b):
   nonlocal total
   total+=len(b);need(total<=LIMIT,'Архив слишком велик. Отключите историю или используйте SSH')
   a=tarfile.TarInfo(n);a.size=len(b);t.addfile(a,io.BytesIO(b))
  add('meta',json.dumps(dict(kind=kind,history=h,board=board(),at=int(time.time()))).encode())
  for n in sorted(set(paths)):
   p='/'+n
   if os.path.isfile(p) and not os.path.islink(p):
    need(os.path.getsize(p)<=LIMIT-total,'Слишком большой объём данных')
    add(n,snapshot(p))
  if kind=='full':
   with tempfile.TemporaryDirectory(dir=TMP) as d:
    call('sysupgrade','-b',d+'/system.tgz');add('system.tgz',read(d+'/system.tgz'))
 return seal(data.getvalue(),password)
def unpack(blob,password):
 raw=unseal(blob,password);files={};total=0
 with tarfile.open(fileobj=io.BytesIO(raw),mode='r:gz') as t:
  for a in t:
   total+=a.size;need(a.isfile() and a.size>=0 and total<=LIMIT and len(files)<512 and a.name not in files and '..' not in a.name and not a.name.startswith('/'))
   files[a.name]=t.extractfile(a).read()
 meta=json.loads(files.pop('meta'));k=meta['kind']
 names=allowed(k,meta['history'])
 if k=='full':names+=fullpaths()+['system.tgz']
 need(set(files)<=set(names))
 db=json.loads(files['etc/easyui/vpn.json'])
 need(isinstance(db['awg'],list) and all(re.fullmatch('[a-zA-Z0-9_-]+',r['id']) for r in db['awg']))
 for n,b in files.items():
  if n.endswith('.json'):json.loads(b)
  if n.endswith('.db'):
   with tempfile.TemporaryDirectory(dir=TMP) as tmp:
    put(tmp+'/db',b);c=sqlite3.connect(tmp+'/db')
    try:need(c.execute('pragma quick_check').fetchone()==('ok',))
    finally:c.close()
 return meta,files
def restore(files,portable,root='/',apply=None):
 files=files.copy()
 if portable:
  db=json.loads(files['etc/easyui/vpn.json'])
  old=json.loads(read(root+'etc/easyui/vpn.json'))
  for key,field in [('awg','awg'),('proxy','proxies')]:
   i=old['active'].get(key)
   if i:
    prev=next(p for p in old[field] if p['id']==i)
    same=next((p for p in db[field] if p['id']==i),None)
    need(not same or prev==same,'Конфликт активного профиля. Отключите его перед переносом')
    if not same:db[field].append(prev)
   db['active'][key]=i
  files['etc/easyui/vpn.json']=json.dumps(db).encode()
  files.pop('etc/easyui/stats/health.json',None)
  for n in ['etc/easyui/monitor/prefs.json','etc/easyui/stats/settings.json']:files.pop(n,None)
 else:
  new=json.loads(files['etc/easyui/vpn.json']);old=json.loads(read(root+'etc/easyui/vpn.json'))
  need(new['active']==old['active'],'Активный профиль отличается. Используйте переносимую копию')
  for k,field in [('awg','awg'),('proxy','proxies')]:
   i=old['active'].get(k)
   if i:need(next((p for p in old[field] if p['id']==i),None)==next((p for p in new[field] if p['id']==i),None),'Активный профиль изменился. Отключите его перед импортом')
 before={n:snapshot(root+n) if os.path.isfile(root+n) else None for n in files}
 if root=='/':
  dest='/root/er16-restore-'+secrets.token_hex(5)+'/'
  for n,b in before.items():
   if b is not None:put(dest+n,b)
  put(dest+'manifest',json.dumps(list(before)).encode())
 try:
  for n,b in files.items():put(root+n,b)
  for n,b in files.items():need(read(root+n)==b)
  if apply:apply()
 except Exception:
  for n,b in before.items():
   if b is not None:put(root+n,b)
   elif os.path.exists(root+n):os.unlink(root+n)
  if apply:apply()
  raise
def main(op,o):
 if op=='info':return info()
 os.makedirs(TMP,exist_ok=True)
 for name in os.listdir(TMP):
  if re.fullmatch('[a-f0-9]{32}',name) and time.time()-os.stat(TMP+name).st_mtime>1800:os.unlink(TMP+name)
 if op in ['save','begin']:
  token=secrets.token_hex(16)
  data=pack(o['kind'],bool(o['history']),o['pass']) if op=='save' else b''
  put(TMP+token,data)
  if op=='save':
   from monitor import logone
   logone('backup','Создана резервная копия',dict(full='Полная',project='Настройки',portable='Переносимая')[o['kind']])
  return dict(token=token,size=len(data))
 token=o['token'];need(re.fullmatch('[a-f0-9]{32}',token));p=TMP+token
 if op=='read':
  with open(p,'rb') as f:f.seek(o['pos']);return dict(data=base64.b64encode(f.read(24000)).decode())
 if op=='write':
  data=base64.b64decode(o['data'],validate=True)
  need(os.stat(p).st_size==o['pos'] and len(data)<=12000 and o['pos']+len(data)<=LIMIT)
  with open(p,'ab') as f:f.write(data)
  return {}
 if op=='clear':os.unlink(p);return {}
 need(op in ['preview','apply'])
 m,files=unpack(read(p),o['pass']);k=m['kind'];portable=k=='portable'
 same=m['board']==board()
 allowed_here=portable or same and k=='project'
 if op=='preview':
  message={'project':'Настройки','portable':'Перенос','full':'Полная копия'}[k]+' · '+m['board'][0]+' · '+time.strftime('%Y-%m-%d',time.gmtime(m['at']))+'\nПрофилей AmneziaWG — '+str(len(json.loads(files['etc/easyui/vpn.json'])['awg']))+'\nФайлов — '+str(len(files))
  if not allowed_here:message+='\n'+('Восстановление только через SSH на исходной модели и прошивке.' if k=='full' else 'Нужна переносимая копия.')
  else:message+='\nБудут заменены профили, настройки и правила из архива. Для применения потребуется перезапуск. '+('Повторите замеры MTU.' if portable else '')
  from monitor import logone
  logone('backup','Архив проверен','Проверка содержимого пройдена')
  return dict(summary=message,allowed=allowed_here)
 need(allowed_here)
 if any(n.endswith('-domains.txt') and b.strip() for n,b in files.items()):
  need('nftset' in call('dnsmasq','-v').split(),'Для переноса доменных правил нужен dnsmasq с nftset')
 need(shutil.disk_usage('/').free>4*sum(map(len,files.values()))+20*1024**2,'Недостаточно места для восстановления')
 need(not os.path.exists('/etc/easyui/pending16'),'Импорт уже ожидает перезагрузки')
 with open(TMP+'restore.lock','a') as lock,open('/tmp/awg11/mutex','a') as vpn:
  for f in (lock,vpn):fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
  need(not any(os.path.exists('/tmp/'+x) for x in ['mtu151/current','mtu151/trial','diag15/running','awg11/checking']),'Дождитесь окончания проверок')
  put('/etc/easyui/pending16',json.dumps({n:base64.b64encode(b).decode() for n,b in files.items()}|{'portable':portable}).encode())
 os.unlink(p);return dict(summary='Копия проверена и подготовлена. При следующем запуске роутера будет создана копия предыдущих настроек и выполнен импорт. Проверьте раздел «О роутере».')
if __name__=='__main__':
 try:print(json.dumps(dict(ok=True,**main(sys.argv[1],json.loads(sys.argv[2]))),ensure_ascii=False))
 except Exception as e:print(json.dumps(dict(ok=False,error=str(e) if type(e)==ValueError else 'Ошибка обработки архива · '+type(e).__name__)))

