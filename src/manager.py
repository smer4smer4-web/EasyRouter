import os,sys,json,shutil,re,tempfile,time,subprocess,hashlib,stat
os.umask(0o077)
sys.path.insert(0,'files/usr/libexec/er16')
from vault import *
def out(*a):
 try:return call(*a)
 except Exception:return ''
def hw():
 r=int(re.search(r'MemTotal:\s+(\d+)',read('/proc/meminfo').decode())[1])//1024
 f=shutil.disk_usage('/').free//1048576
 lan=json.loads(out('ubus','call','network.interface.lan','status') or '{}').get('l3_device','')
 w=re.search(r'\bdev (\S+)',out('ip','-4','route','show','default'))
 radios=re.findall(r'wireless\.([^.=]+)=wifi-device',out('uci','show','wireless'))
 mode='Standard' if r>=230 and f>=96 else 'Lite'
 return dict(model=board()[0],arch=os.uname().machine,cores=os.cpu_count(),ram=r,free=f,lan=lan,wan=w[1] if w else '',wifi=', '.join(radios),pkg='apk' if shutil.which('apk') else 'opkg',tier=mode,awg='OK' if shutil.which('awg') and os.path.isfile('/lib/netifd/proto/amneziawg.sh') else 'Проверьте модуль')
def check(h):
 errors=[]
 if h['ram']<110 or h['free']<20:errors.append('Недостаточно памяти для сборки Python')
 if not re.fullmatch('[a-zA-Z0-9_.-]{1,15}',h['lan']) or not h['wan']:errors.append('Не определены LAN/WAN')
 for x in 'uci ubus ucode ip sqlite3 jsonfilter curl base64 flock fw4 nft ping dnsmasq sysupgrade uhttpd'.split():
  if not shutil.which(x):errors.append(x)
 if h['awg']!='OK':errors.append('AmneziaWG')
 if not re.search(r'\bnftset\b',out('dnsmasq','-v')):errors.append('dnsmasq с nftset')
 if out('uci','changes'):errors.append('Есть несохранённые изменения UCI')
 if not out('uci','-q','get','network.wan'):errors.append('Требуется логический интерфейс wan')
 if not out('ubus','list','file'):errors.append('Требуется rpcd file')
 if any(os.path.exists('/tmp/'+x) for x in ['mtu151/current','mtu151/trial','diag15/running','awg11/checking','easyui-awg.txt']):errors.append('Идёт проверка или смена сервера')
 if not os.path.exists('/usr/libexec/awg11/watch'):
  for x in ['network.split_route','network.split_dns1','network.split_dns2','network.awg0','network.split_rule','firewall.split_zone','firewall.split_fwd','dhcp.split_direct','dhcp.split_vpn']:
   if out('uci','-q','get',x):errors.append('Занято '+x)
  if out('ip','route','show','table','100') or 'lookup 100' in out('ip','rule'):errors.append('Таблица 100 занята')
  for n in ['/www/easy/index.html','/usr/libexec/easyui','/etc/easyui/vpn.json','/etc/split/proto','/etc/nftables.d/90-split.nft']:
   if os.path.exists(n):errors.append('Занято '+n)
 return errors
# Embedded into manager.py by build_cudy.py. All changed files go through take()/revert().
def easy_start(page):
 return b'URL=/easy/' in page or bool(re.search(br'<meta http-equiv="refresh" content="0;\s*[Uu][Rr][Ll]=/easy/"\s*/?>',page))
def legacy_luci():
 try:
  entry=json.loads(read('/usr/share/luci/menu.d/easyui.json'))['admin/easyui']
  return (entry['action']=={'type':'view','path':'easyui/redirect'} and
          b"window.location.href = '/easy/';" in read('/www/luci-static/resources/view/easyui/redirect.js'))
 except (OSError,ValueError,TypeError,KeyError):return False
def web_cudy(items):
 index='www/index.html'
 old=read('/'+index)
 if not easy_start(old):
  old=old.replace(b'URL=/cgi-bin/luci/',b'URL=cgi-bin/luci/').replace(b'href="/cgi-bin/luci/"',b'href="cgi-bin/luci/"')
  need(b'URL=cgi-bin/luci/' in old,'Нестандартная стартовая страница')
  old=old.replace(b'cgi-bin/luci/',b'/easy/').replace(b'LuCI - Lua Configuration Interface',b'EasyRouter')
 items[index]=(old,0o644)
 if legacy_luci():return
 # Reuse an existing Cudy link. Other themes get a native menu.d entry.
 theme=out('uci','-q','get','luci.main.mediaurlbase').strip().split('/')[-1]
 if theme in ['bootstrap','bootstrap-dark','bootstrap-light']:
  f='/usr/share/ucode/luci/template/themes/'+theme+'/header.ut'
  if os.path.isfile(f) and b'id="easyrouter-link" href="/easy/"' in read(f):return
 for n in ('usr/share/luci/menu.d/easyrouter-universal.json','www/luci-static/resources/view/easyrouter-universal.js'):
  items[n]=(read('extras/'+os.path.basename(n)),0o644)

def verify_web_cudy():
 need(easy_start(read('/www/index.html')),'Стартовая страница')
 if legacy_luci():return
 f='/usr/share/luci/menu.d/easyrouter-universal.json'
 if os.path.exists(f):
  need('admin/easyrouter' in json.loads(read(f)) and os.path.isfile('/www/luci-static/resources/view/easyrouter-universal.js'),'Меню LuCI')
 else:
  theme=out('uci','-q','get','luci.main.mediaurlbase').strip().split('/')[-1]
  need(theme in ['bootstrap','bootstrap-light','bootstrap-dark'] and b'id="easyrouter-link"' in read('/usr/share/ucode/luci/template/themes/'+theme+'/header.ut'),'Кнопка LuCI')


def bundle(h):
 items={}
 for base,dirs,files in os.walk('files'):
  for f in files:
   n=os.path.relpath(base+'/'+f,'files').replace(os.sep,'/')
   raw=read('files/'+n)
   if raw.startswith(b'#!') or n.endswith(('.nft','.py')):raw=raw.replace(b'br-lan',h['lan'].encode())
   if n=='usr/libexec/easyui' and not os.path.isdir('/sys/module/mt7915e'):
    raw=raw.replace(b"flow_offloading_hw='1'",b"flow_offloading_hw='0'")
    raw=b'\n'.join(b'\t\t: ;;' if b'mt7915e wed_enable' in l else l for l in raw.split(b'\n'))
   if n=='www/easy/index.html':
    if not h['wifi']:
     raw=raw.replace(b'<button class="opt" data-mode="wifi">',b'<button hidden class="opt" data-mode="wifi">')
     raw=raw.replace(b'<button data-go="wifi">',b'<button hidden data-go="wifi">')
     raw=raw.replace(b'const active=prefs.order.filter(k=>',b'const active=prefs.order.filter(k=>k!=="wifi"&&')
    if h['awg']!='OK':raw=raw.replace(b'<h1>VPN</h1>', '<h1>VPN</h1><p class="hint">AmneziaWG недоступен. Установите совместимые пакеты и повторите установку.</p>'.encode())
    raw=raw.replace('сетевой процессор MT7981 (WED и flow offloading)'.encode(),'сетевой процессор при поддержке аппаратного ускорения'.encode())
   if n=='usr/libexec/mtu151/mtu151.py' and not os.path.isfile('/etc/easyui/vpn.json'):
    zone=round((time.mktime(time.localtime())-time.mktime(time.gmtime()))/60)
    raw=raw.replace(b'zone=600',('zone='+str(zone)).encode())
   if n=='usr/libexec/awg11/stats14.uc':raw=raw.replace(b'mb:256',b'mb:8').replace(b'mb:64',b'mb:8').replace(b'64|128|256|512',b'8|16')
   if n=='www/easy/index.html':raw=raw.replace(b'[64,128,256,512]',b'[8,16]')
   items[n]=(raw,0o755 if raw.startswith(b'#!') else 0o644 if n.startswith(('www/','usr/share/')) else 0o600)
 items['usr/libexec/er16/hardware.json']=(json.dumps(h).encode(),0o600)
 path='usr/libexec/er16/paths.json'
 items[path]=(json.dumps(sorted([*items,path])).encode(),0o600)
 return items
def validate(items):
 for n,(b,m) in items.items():
  if n.endswith('.py'):compile(b,n,'exec')
  if n.endswith('.json'):json.loads(b)
  if b.startswith(b'#!/bin/sh'):subprocess.run(['sh','-n'],input=b,check=True)
  if n.endswith('index.html'):need(b'inner16' in b and b'<dialog' not in b)
def take(items,root='/'):
 return {n:(read(root+n),os.stat(root+n).st_mode&0o777) if os.path.isfile(root+n) else (None,0) for n in items}
def writeitems(items,root='/'):
 for n,(b,m) in items.items():
  p=root+n
  need(not os.path.islink(p),'Символическая ссылка '+n)
  if b is None:
   if os.path.isfile(p):os.unlink(p)
  elif not os.path.isfile(p) or read(p)!=b:put(p,b,m)
def storecopy(prev,fresh):
 d=tempfile.mkdtemp(prefix='er16-',dir='/root')+'/'
 for n,(b,m) in prev.items():
  if b is not None:put(d+n,b)
 put(d+'manifest',json.dumps({n:m for n,(b,m) in prev.items()}).encode())
 if fresh:put(d+'fresh',b'1')
 call('sysupgrade','-b',d+'openwrt.tgz')
 call('tar','tzf',d+'openwrt.tgz')
 print('Backup',d)
 return d
def loadcopy(d):
 need(re.fullmatch('/root/er16-[a-zA-Z0-9_-]+/',d))
 return {n:(read(d+n) if m else None,m) for n,m in json.loads(read(d+'manifest')).items()}
services=['awg11','vpn14','diag15','mtu151','easydev','er16','er164']
def bootstrap(items,h):
 for key,value in {'easyui/vpn.json':'{"v":1,"awg":[],"proxies":[],"subs":[],"active":{"awg":null,"proxy":null}}','split/proto':'off','split/channel':'awg','split/direct-domains.txt':'','split/vpn-domains.txt':'','split/ip-direct.txt':'','split/ip-vpn.txt':''}.items():
  items['etc/'+key]=(value.encode(),0o600)
 if h['tier']!='Pro':
  lite=h['tier']=='Lite'
  items['etc/easyui/stats/settings.json']=(json.dumps(dict(days=7 if h['tier']!='Full' else 30,mb=8,minutes=15,keep=int(not lite),events=1,traffic=1,latency=1,backup=0)).encode(),0o600)
  items['etc/easyui/mtu/settings.json']=(json.dumps(dict(mode='manual' if lite else 'auto',limit=30,repeat=3)).encode(),0o600)
def newsetup():
 for k,t in [('route','0.0.0.0/0'),('dns1','1.1.1.1/32'),('dns2','1.0.0.1/32')]:
  s='network.split_'+k
  for x in ['=route','.target='+t,'.interface=awg0']+(['.table=100'] if k=='route' else []):call('uci','set',s+x)
 call('uci','commit','network')
 cron='/etc/crontabs/root'
 old=read(cron) if os.path.exists(cron) else b''
 put(cron,old+b'\n# EasyRouter16\n* * * * * /usr/libexec/easydev scan\n* * * * * /etc/split/channel.sh check\n30 5 * * 1 /etc/split/update.sh\n# EndEasyRouter16\n')
 call('fw4','check')
 call('/etc/init.d/firewall','reload')
 call('/etc/init.d/cron','restart')
 for s in services:
  call('/etc/init.d/'+s,'enable')
  if s!='er16':call('/etc/init.d/'+s,'start')
 time.sleep(4)
def verify():
 verify_web_cudy()
 for args in [('status',),('auto_info',),('center17','info','{}'),('er16','info','{}'),('diag15','snapshot','{}'),('mtu151','info','{}')]:
  need(json.loads(call('/usr/libexec/easyui',*args))['ok'],args[0])
 for s in services[:4]+['er164']:call('/etc/init.d/'+s,'running')
 for _ in range(12):
  if os.path.isfile('/tmp/er164/live') and time.time()-os.stat('/tmp/er164/live').st_mtime<60:break
  time.sleep(1)
 else:raise ValueError('Нет данных мониторинга')
 for op in ('live','report'):need(json.loads(call('/usr/libexec/easyui','monitor164',op,'{}'))['ok'])
 need('inner16' in out('curl','-fsS','--max-time','5','http://127.0.0.1/easy/') or 'inner16' in out('curl','-kfsS','--max-time','5','https://127.0.0.1/easy/'),'HTTP')
 print('API, UI, services OK')
def revert(d):
 prev=loadcopy(d)
 fresh=os.path.exists(d+'fresh')
 if fresh:
  for s in services:out('/etc/init.d/'+s,'stop');out('/etc/init.d/'+s,'disable')
  out('uci','revert','network')
 else:
  if 'etc/init.d/er16' in prev and not prev['etc/init.d/er16'][0]:out('/etc/init.d/er16','disable')
  if 'etc/init.d/er164' in prev:
   out('/etc/init.d/er164','stop')
   if not prev['etc/init.d/er164'][0]:out('/etc/init.d/er164','disable')
 writeitems(prev)
 if not fresh and prev.get('etc/init.d/er164',(None,))[0]:out('/etc/init.d/er164','start')
 if fresh:out('/etc/init.d/firewall','reload');out('/etc/init.d/cron','restart')
 print('Restored',d)
def main():
 cmd=sys.argv[1]
 if cmd=='rollback':return revert(sys.argv[2].rstrip('/')+'/')
 if cmd=='verify':return verify()
 if cmd=='uninstall':return uninstall()
 if cmd=='recover':return recover(sys.argv[2])
 h=hw();errors=check(h)
 print(json.dumps(h,ensure_ascii=False),errors)
 items=bundle(h);validate(items)
 web_cudy(items)
 fresh=not os.path.exists('/usr/libexec/awg11/watch')
 if fresh:bootstrap(items,h)
 if not os.path.exists('/etc/easyui/monitor/prefs.json'):
  tz=int(round((time.mktime(time.localtime())-time.mktime(time.gmtime()))/60))
  items['etc/easyui/monitor/prefs.json']=(json.dumps({'zone':600 if not fresh and os.path.isfile('/etc/easyui/vpn.json') else tz,'limit':4 if h['tier']=='Lite' else 8,'hour':30,'daily':90,'days':14,'warn':30,'critical':60}).encode(),0o600)
 if cmd=='check':return
 if cmd=='test':
  with tempfile.TemporaryDirectory() as d:
   r=d+'/';bootstrap(items,h);prev=take(items,r);writeitems(items,r)
   need(all(read(r+n)==b for n,(b,m) in items.items()))
   writeitems(prev,r);need(prev==take(items,r));print('staging + rollback OK')
  return
 need(cmd=='install' and not errors,'Установка остановлена')
 if not fresh:
  for n in ['etc/nftables.d/90-split.nft','etc/easy/oui.txt']:
   if os.path.isfile('/'+n):items.pop(n)
 prev=take([*items]+(['etc/config/network','etc/crontabs/root'] if fresh else []))
 d=storecopy(prev,fresh)
 try:
  writeitems(items)
  call('fw4','check')
  if fresh:
   newsetup()
   call('/etc/init.d/rpcd','restart')
   time.sleep(2)
  else:
   call('/etc/init.d/er16','enable')
   call('/etc/init.d/er164','enable')
   call('/etc/init.d/er164','restart')
  verify()
  if not os.path.isfile('/etc/easyui/origin16'):put('/etc/easyui/origin16',d.encode())
  if not fresh:put('/etc/easyui/last17',d.encode())
  print('EasyRouter 1.7 OK')
 except BaseException:
  revert(d);raise
def recover(path):
 need(not sys.stdin.isatty(),'Передайте пароль из файла через stdin')
 m,files=unpack(read(path),sys.stdin.readline().rstrip('\r\n'))
 need(m['kind']=='full' and m['board']==board(),'Модель или версия отличаются')
 need(sys.argv[3:] == ['--confirm'],'Требуется --confirm')
 files.pop('system.tgz')
 trusted=bundle(hw())
 for n in files:
  if (n.startswith(('usr/','www/','etc/init.d/')) or n.endswith('.sh')) and not n.endswith('hardware.json'):need(n in trusted and files[n]==trusted[n][0],'Нужен установщик из той же версии')
 files.pop('usr/libexec/er16/hardware.json',None)
 prev=take(files);d=storecopy(prev,False)
 try:
  writeitems({n:(b,trusted[n][1] if n in trusted else prev[n][1] or 0o600) for n,b in files.items()})
  call('fw4','check')
  for cfg in ['network','dhcp','firewall']:call('uci','export',cfg)
 except BaseException:writeitems(prev);raise
 print('Файлы восстановлены. Перезапустите роутер. Предыдущие файлы',d)
def uninstall():
 need(sys.argv[2:]==['--confirm'],'Требуется --confirm')
 d=read('/etc/easyui/origin16').decode()
 prev=loadcopy(d)
 if not os.path.exists(d+'fresh'):
  revert(d);os.unlink('/etc/easyui/origin16')
  print('Восстановлена версия до установки 1.6')
  return
 need(not out('uci','-q','get','network.split_rule') and not out('uci','-q','get','network.awg0') and not out('uci','-q','get','network.vless') and not out('uci','changes'),'Сначала отключите и удалите VPN. Конфигурация сохранена')
 prev.pop('etc/config/network');prev.pop('etc/crontabs/root')
 storecopy(take([*prev,'etc/config/network','etc/crontabs/root','etc/config/dhcp']),False)
 for s in services:out('/etc/init.d/'+s,'stop');out('/etc/init.d/'+s,'disable')
 for k in ['network.split_route','network.split_dns1','network.split_dns2','dhcp.split_direct','dhcp.split_vpn']:out('uci','-q','delete',k)
 for k in ['network','dhcp']:call('uci','commit',k)
 cron='/etc/crontabs/root'
 put(cron,re.sub(b'# EasyRouter16\n.*?# EndEasyRouter16\n',b'',read(cron),flags=re.S))
 writeitems(prev)
 for n in ['/etc/nftables.d/91-split-ips.nft','/etc/nftables.d/92-easy-dev.nft','/etc/easyui/origin16']:
  if os.path.isfile(n):os.unlink(n)
 for s in ['firewall','dnsmasq','cron']:out('/etc/init.d/'+s,'restart')
 print('Компоненты удалены. Общие пакеты и накопленные данные оставлены.')
if __name__=='__main__':main()

