from mtu151 import *
def array():
 ps,a=catalog();w=connection();saved={k:json.loads(v) for k,v in db.execute('SELECT k,data FROM profiles WHERE wan=?',(w,))}
 res={}
 for i,p in ps.items():
  key=i+':'+digest(p['conf'])+':'+w
  if key in saved:v=saved[key]
  else:
   match=re.search(r'(?im)^\s*mtu\s*=\s*(\d+)',p['conf'])
   v=dict(key=key,mode='auto',base=int(match[1]) if match else 1420)
  res[i]={k:v.get(k) for k in ('mode','base','value','result','error','at','suggest','manual')}
  res[i]['effective']=target(v)
 return res
def valid(n):need(type(n)==int and 1280<=n<=1500,'Допустимо от 1280 до 1500')
def edited(o):
 c=settings()
 for key,(low,high) in dict(limit=(10,1000),days=(1,90),start=(0,23),end=(0,23),margin=(0,80),watch=(60,900),step=(16,64),fine=(4,16),repeat=(3,8),low=(1280,1380)).items():
  val=o.get(key,c[key]);need(type(val)==int and low<=val<=high);c[key]=val
 for k,options in dict(mode=['auto','suggest','manual'],strategy=['balanced','safe','fast'],active=['suggest','allow','never']).items():
  if k in o:need(o[k] in options);c[k]=o[k]
 for k in ('new','smart'):c[k]=bool(o.get(k,c[k]))
 need(c['start']!=c['end'] and c['fine']<c['step'])
 put(D+'settings.json',c)
def main():
 method=sys.argv[1]
 if method=='get':
  p=profile(sys.argv[2]);print(target(p));return
 o=json.loads(sys.argv[2]) if len(sys.argv)>2 else {}
 ps,a=catalog();i=o.get('id');g=obj(R+'trial');c=settings()
 if method=='info':
  info=obj(R+'status');trial={k:g[k] for k in ('id','old','new','kind') if k in g}
  if g:trial['left']=max(0,int(g.get('end',g['until'])-mono()))
  return ok(rows=array(),live=linux('awg0'),active=a,settings=c,wan=connection().split('-')[0],queue=len(obj(R+'queue',[])),trial=trial,current=info,spent=spent(),now=now(),guard=abs(mono()-float(read(R+'guard','0')))<12,alert=bool(obj(R+'anomaly')))
 if method=='signal':
  p=profile(a)
  put(R+'anomaly',dict(key=p['key'],at=now()));return ok()
 if method=='detail':
  need(i in ps);p=profile(i)
  rows=[dict(t=t,action=e,**json.loads(d)) for t,e,d in db.execute('SELECT t,action,data FROM logs WHERE k=? ORDER BY t DESC,rowid DESC LIMIT 40',(p['key'],))]
  return ok(profile=p,history=rows)
 if method=='cancel':
  put(R+'stop',1);rollback('cancel');return ok()
 if method=='settings':
  need(not g and not obj(R+'current'),'Дождитесь окончания испытания')
  edited(o);return ok()
 if method=='start':
  need(net.proto()=='awg','Включите AmneziaWG')
  act=o.get('action');n=o.get('value',0)
  if act=='restore':
   need(not g and not obj(R+'current') and not obj(R+'queue',[]),'Дождитесь окончания испытаний')
   for k in ps:
    if k==a:continue
    r=profile(k);r.update(mode='original',result='saved');save(r,'original')
   if a:enqueue([[a,'original',0]])
   return ok()
  if act=='all':
   need(c['mode']!='manual','Автоматика выключена')
   use=net.profiles()
   enqueue([[k,'auto',0] for k in use if profile(k)['mode']=='auto'])
   return ok()
  need(i in ps and act in ['auto','original','manual','temporary','suggest','candidate'],'Проверьте профиль')
  need(not g or i!=g['id'],'Идёт наблюдение')
  if act in ('manual','temporary','candidate'):valid(n)
  if act=='temporary':need(i==a,'Временный режим доступен активному серверу')
  if act=='candidate':need(profile(i).get('suggest')==n and c['mode']=='auto')
  if i!=a and act in ('manual','original'):
   p=profile(i);p['mode']=act
   if act=='manual':p['manual']=n
   p['result']='saved';p['error']='';save(p,act);return ok()
  if i==a and act=='auto' and c['mode']!='auto':act='suggest'
  if i!=a:need(i in net.profiles(),'Профиль исключён или дублирует активный')
  enqueue([[i,act,n]]);return ok()
 raise ValueError('Неизвестная команда')
if __name__=='__main__':
 try:main()
 except Exception as e:
  if sys.argv[1]!='get':fail(str(e) if type(e)==ValueError else 'Не удалось прочитать параметры MTU')
  else:sys.exit(1)
