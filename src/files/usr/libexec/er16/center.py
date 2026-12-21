import os,sys,json,time,subprocess,re,shutil,fcntl,sqlite3,tempfile,base64,hashlib
import monitor as m
sys.path.insert(0,'/usr/libexec/diag15')
import diag15 as diag
from vault import need,call,put
C='/etc/easyui/center17.json'
R='/tmp/er17/'
N='/etc/nftables.d/90-split.nft'
B='/usr/libexec/er16/'
LAST='/etc/easyui/last17'
TG='/etc/easyui/telegram17.json'
MODES={'geo':'  ip daddr @split_ru return\n  meta mark set 0x100','list':'  return','vpn':'  meta mark set 0x100','custom':'  return'}
def rewrite(data,mode):
 start='  ip daddr @split_direct_dom return\n'
 need(data.count(start)==1 and mode in MODES,'Неизвестный формат правил')
 a,b=data.split(start)
 need(b.strip().endswith('}') and b.strip()[:-1].strip() in [x.strip() for x in MODES.values()],'Обнаружены сторонние правила')
 return a+start+MODES[mode]+'\n}\n'
DEV='/etc/nftables.d/93-easy17.nft'
def personal(c,mac,domains):
 need(re.fullmatch('(?:[0-9a-f]{2}:){5}[0-9a-f]{2}',mac))
 need(c.get('mode')=='custom','Включите режим «Индивидуально» в маршрутах')
 rules=dict(c.get('devices',{}))
 entry={k:sorted(set(diag.host(h) for h in domains[k])) for k in ('vpn','direct')}
 need(not set(entry['vpn']).intersection(entry['direct']),'Сайт указан в обоих списках')
 if any(entry.values()):rules[mac]=entry
 else:rules.pop(mac,None)
 need(len(rules)<=64 and sum(len(v) for r in rules.values() for v in r.values())<=256)
 sets=[];lines=[];ops=[]
 for device in set(rules)|set(c.get('devices',{})):
  need(re.fullmatch('(?:[0-9a-f]{2}:){5}[0-9a-f]{2}',device))
  for kind in ['direct','vpn']:
   name='er17_'+device.replace(':','')+kind[0]
   if m.cmd('uci','-q','get','dhcp.'+name):ops.append('delete dhcp.'+name)
   hosts=rules.get(device,{}).get(kind,[])
   if not hosts:continue
   sets.append('set '+name+' { type ipv4_addr; flags timeout; timeout 1h; }')
   lines.append('  ether saddr '+device+' ip daddr @'+name+' meta mark set '+('0x0' if kind=='direct' else '0x100')+' return')
   ops+=['set dhcp.'+name+'=ipset','add_list dhcp.'+name+'.name='+name]
   ops+=['add_list dhcp.'+name+'.domain='+diag.host(h) for h in hosts]
 need(not call('uci','changes'),'Сначала сохраните изменения OpenWrt')
 from vault import read
 old=read(DEV) if os.path.isfile(DEV) else None
 dhcp=read('/etc/config/dhcp')
 try:
  if lines:put(DEV,('\n'.join(sets+['chain easy17_override {','  type filter hook prerouting priority mangle + 4; policy accept;','  iifname != "br-lan" return','  ip daddr @split_local return']+lines+['}',''])).encode())
  elif old is not None:os.unlink(DEV)
  call('fw4','check')
  subprocess.run(['uci','batch'],input='\n'.join(ops+['commit dhcp','']),text=True,check=True)
  call('/etc/init.d/firewall','reload');call('/etc/init.d/dnsmasq','restart')
  c['devices']=rules;m.put(C,c)
 except Exception:
  m.cmd('uci','revert','dhcp');put('/etc/config/dhcp',dhcp)
  if old is not None:put(DEV,old)
  elif os.path.isfile(DEV):os.unlink(DEV)
  m.cmd('/etc/init.d/firewall','reload');m.cmd('/etc/init.d/dnsmasq','restart')
  raise ValueError('Не удалось применить правила устройства')
 m.logone('device','Изменены сайты устройства','',0,mac)
def switch(mode,c):
 need(mode=='custom' or not c.get('devices'),'Сначала очистите индивидуальные списки устройств')
 old=open(N).read()
 new=rewrite(old,mode)
 def apply(s):
  put(N,s.encode());call('fw4','check');call('/etc/init.d/firewall','reload')
 try:
  apply(new);c['mode']=mode;m.put(C,c)
 except Exception:
  apply(old);raise ValueError('Не удалось применить режим. Возвращены прежние правила')
 m.logone('config','Изменён режим маршрутизации',mode)
def ai():
 s=m.obj(m.R+'live')
 v=[s['cores'][0],s['ram'],s['conn'][0]]
 db=sqlite3.connect('file:'+m.D+'monitor.db?mode=ro',uri=True)
 rows=db.execute('select cpu,ram,conn from samples where t<? and cpu is not null and ram is not null and conn is not null order by t desc limit 2000',(m.now()-60,)).fetchall()
 db.close()
 if len(rows)<25:return dict(count=len(rows),text='Нужно 25 сохранённых замеров. История пополняется каждые пять минут.')
 def median(a):return sorted(a)[len(a)//2]
 mid=[median(a) for a in zip(*rows)]
 scales=[max(lo,median([abs(x-u) for x in a])) for a,u,lo in zip(zip(*rows),mid,[8,4,50])]
 def distance(x):return sum(((u-y)/k)**2 for u,y,k in zip(x,v,scales))
 near=sorted(rows,key=distance)[:7]
 i=max(range(3),key=lambda j:(v[j]-mid[j])/scales[j])
 odd=distance(near[-1])>9 and v[i]-mid[i]>2*scales[i]
 guidance=['Проверьте процессы и график нагрузки CPU.','Проверьте расход памяти службами.','Проверьте активные подключения устройств.']
 return dict(count=len(rows),values=v,baseline=mid,odd=odd,text=guidance[i] if odd else 'Резкого роста нагрузки относительно истории не обнаружено.')
def probe(name):
 name=diag.host(name)
 need(diag.mode() and diag.wan()[0],'Для сравнения нужны интернет и активный VPN')
 a=diag.site(name,['direct','vpn'])
 need(len(a['results'])==2,a.get('error','Проверка недоступна'))
 x,y=a['results']
 a['recommend']=not diag.webok(x) and diag.webok(y)
 a['time']=m.now()
 return a
def worker(c):
 st=m.obj(R+'state');now=m.now()
 if c.get('alerts') and now-st.get('alert',0)>=900:
  a=ai()
  if a.get('odd'):
   m.logone('cpu','Необычная нагрузка',a['text'],1);st['alert']=now
 if c.get('telegram'):
  e=m.events()
  high=e.execute('select coalesce(max(id),0) from log').fetchone()[0]
  low=st.get('cursor',high)
  rows=e.execute('select cat,count(*) from log where lvl>=? and id>? and id<=? group by cat',(c.get('level',1),low,high)).fetchall()
  e.close()
  if rows and now-st.get('sent',0)>=300:
   st['sent']=now
   cfg=m.obj(TG)
   need(re.fullmatch(r'\d+:[\w-]{25,}',cfg['token']) and re.fullmatch(r'-?\d+',str(cfg['chat'])))
   body=json.dumps(dict(chat_id=cfg['chat'],text='EasyRouter · '+', '.join(k+' × '+str(n) for k,n in rows if k in m.CATS)))
   p=subprocess.run(['curl','-q','-fsS','--max-time','10','-K','-'],input='url = "https://api.telegram.org/bot'+cfg['token']+'/sendMessage"\nheader = "Content-Type: application/json"\ndata = '+json.dumps(body,ensure_ascii=False),text=True,capture_output=True)
   st['delivery']=p.returncode==0 and bool(json.loads(p.stdout).get('ok'))
   if st['delivery']:st['cursor']=high
  elif not rows:st['cursor']=high
 m.put(R+'state',st)
 if c.get('learn') in ['ask','auto'] and diag.mode():
  for h in c.get('hosts',[]):
   prev=m.obj(R+h+'.json')
   if now-prev.get('time',0)<900:continue
   try:a=probe(h)
   except Exception:a=dict(time=now,error='Нет результата')
   a['streak']=prev.get('streak',0)+1 if a.get('recommend') else 0
   m.put(R+h+'.json',a)
   if a['streak']==3:m.logone('site','Сайт доступен только через VPN',h,1)
   if a['streak']>=3 and c.get('learn')=='auto' and m.obj(C)==c and m.txt('/tmp/awg11/state')=='Туннель отвечает':
    rules=sum([m.txt('/etc/split/'+k+'-domains.txt').lower().splitlines() for k in ('direct','vpn')],[])
    if not any(h==x or h.endswith('.'+x) or x.endswith('.'+h) for x in rules):
     need(json.loads(call('/usr/libexec/easyui','site_add','vpn',h))['ok'])
     m.logone('site','Добавлено автоматическое правило VPN',h)
   break
def package():
 from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
 b=open(R+'upload','rb').read()
 try:Ed25519PublicKey.from_public_bytes(bytes.fromhex(m.txt(B+'release.pub'))).verify(b[:64],b[64:])
 except Exception:raise ValueError('Подпись пакета недействительна')
 return b[64:]
def update(op,o):
 if op=='rollback':
  d=m.txt(LAST);need(re.fullmatch('/root/er16-[a-zA-Z0-9_-]+/',d) and os.path.isdir(d))
  need(m.obj(C).get('mode','geo')=='geo','Верните исходный режим перед откатом')
  call('python3','-B',B+'restore17.py','rollback',d);os.unlink(LAST);return {}
 with tempfile.TemporaryDirectory(dir=R) as d:
  put(d+'/bundle',package());call('tar','xzf',d+'/bundle','-C',d)
  need(m.txt(d+'/EasyRouter/TARGET')=='openwrt-universal-25','Нужен пакет обновления для EasyRouter Universal 25+')
  script=d+'/EasyRouter/install.sh'
  if op=='install':
   need(o.get('id')==m.txt(R+'verified')==hashlib.sha256(package()).hexdigest(),'Сначала проверьте пакет')
   call('sh',script,'install');return {}
  details=call('sh',script,'check')
  need(details.rstrip().endswith(' []'),'Проверка совместимости не пройдена. '+details[-300:])
  call('sh',script,'test')
  put(R+'verified',hashlib.sha256(package()).hexdigest().encode())
  return dict(id=m.txt(R+'verified'),notes=m.txt(d+'/EasyRouter/RELEASE.txt')[:1400])
def api(op,o):
 c=m.obj(C)
 if op=='info':
  return dict(config=c,tele=os.path.isfile(TG),status=m.obj(R+'state'),free=shutil.disk_usage('/').free//1048576,back=os.path.isdir(m.txt(LAST)),results={h:m.obj(R+h+'.json') for h in c.get('hosts',[])},version='1.7')
 if op=='ai':return ai()
 if op=='probe':return probe(o['host'])
 if op=='personal':personal(c,o['mac'].lower(),o)
 elif op=='mode':switch(o['mode'],c)
 elif op=='save':
  need(o['learn'] in ['off','ask','auto'] and len(o['hosts'])<=20)
  need(not o['telegram'] or os.path.isfile(TG),'Сначала настройте получателя по SSH')
  c.update(learn=o['learn'],hosts=list(dict.fromkeys(diag.host(h) for h in o['hosts'])),telegram=bool(o['telegram']),level=2 if o.get('critical') else 1,alerts=bool(o['alerts']))
  m.put(C,c);m.logone('config','Настройки модулей обновлены')
 elif op=='chunk':
  b=base64.b64decode(o['data'],validate=True);n=int(o['offset'])
  need(0<=n and n+len(b)<=4194304 and (n==0 or os.path.getsize(R+'upload')==n))
  with open(R+'upload','ab' if n else 'wb') as f:f.write(b)
 elif op in ['check','install','rollback']:return update(op,o)
 else:raise ValueError('Неизвестное действие')
 return {}
if __name__=='__main__':
 os.makedirs(R,mode=0o700,exist_ok=True)
 try:
  op=sys.argv[1]
  lock=open(R+('worker' if op=='tick' else 'lock'),'w')
  if op not in ('info','ai','probe'):fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  if op=='tick' and len(sys.argv)==2:worker(m.obj(C))
  elif op=='regen' and len(sys.argv)==2:put(N,rewrite(open(N).read(),m.obj(C).get('mode','geo')).encode())
  else:print(json.dumps(dict(ok=True,**api(op,json.loads(sys.argv[2]))),ensure_ascii=False))
 except Exception as e:
  if sys.argv[1] in ('tick','regen'):
   m.put(R+'fault',[m.now(),type(e).__name__]);sys.exit(1)
  print(json.dumps(dict(ok=False,error=str(e) if type(e)==ValueError else 'Операция не выполнена · '+type(e).__name__)))
