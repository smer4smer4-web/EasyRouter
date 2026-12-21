from control151 import *
def schedule():
 c=settings();tm=time.gmtime(stamp()).tm_hour
 ps,a=catalog()
 if not a or net.proto()!='awg' or not net.wan()[0] or obj(R+'trial') or obj(R+'queue') or obj(R+'current'):return
 if not identity(a) or read(W+'state')!='Туннель отвечает':return
 p=profile(a)
 # Detect a new interface, WAN or policy. Do not override a manual diagnostic test.
 prev=obj(R+'binding');current=[p['key'],linux('awg0','ifindex'),target(p)]
 if not prev or prev!=current:
  if linux('awg0')!=target(p) and 1280<=target(p)<=1500:
   prev15=obj('/tmp/diag15/mtuprev')
   if prev15.get('index')!=str(current[1]) or prev15.get('test')!=linux('awg0'):
    old=linux('awg0');arm(p,target(p),50,'restore')
    if net.webok(net.https('awg0')) and same(obj(R+'trial')):
     unlink(R+'trial');log(p,'applied',dict(value=current[2]))
    else:rollback('apply')
  put(R+'binding',current)
 if c['mode']=='manual' or spent()+4000000>c['limit']*1048576:return
 start,end=c['start'],c['end']
 night=start<=tm<end if start<end else tm>=start or tm<end
 anomaly=obj(R+'anomaly')
 if c['smart'] and anomaly.get('key')==p['key'] and anomaly['at']>(p.get('at') or 0) and p['mode']=='auto' and c['active']!='never':
  if now()-(p.get('at') or 0)>3600:
   enqueue([[a,'auto' if night and c['active']=='allow' and c['mode']=='auto' else 'suggest',0]])
   unlink(R+'anomaly')
  return
 if not night:return
 ranks=net.profiles();info=array()
 if c['active']!='never':ranks=[a]+ranks
 for k in ranks:
  s=info[k]
  if s['mode']!='auto':continue
  if not s.get('at') and not c['new']:continue
  wait=c['days']*86400 if not s.get('error') else 86400
  if now()-(s.get('at') or 0)<wait:continue
  action='auto' if k!=a or c['active']=='allow' and c['mode']=='auto' else 'suggest'
  enqueue([[k,action,0]]);break
if __name__=='__main__':schedule()
