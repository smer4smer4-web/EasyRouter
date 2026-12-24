'use strict';
import { cursor } from 'uci';
import { readfile, writefile, popen, mkdir, rmdir, unlink, access, rename } from 'fs';
const dir='/tmp/ermini-work';
const names=['erawg','er_peer','er_route','er_rule'];
function expect(ok,msg){ if(!ok) die(msg); }
function cmd(command){
 let f=popen(command,'r');
 if(!f)return '';
 let s=trim(f.read('all')||'');f.close();return s;
}
function key(v){
 expect(match(v||'',/^[A-Za-z0-9+\/]{43}=$/) && length(b64dec(v))==32 && b64enc(b64dec(v))==v,'Проверьте ключи в конфигурации');
 return v;
}
function number(v,lo,hi){
 expect(match(v||'',/^[0-9]{1,10}$/) && +v>=lo && +v<=hi,'Параметр вне допустимого диапазона');
 return ''+(+v);
}
function profile(text){
 expect(length(text)<=16384,'Конфигурация больше 16 КиБ');
 let sec='', data={interface:{},peer:{}}, seen={};
 for(let line in split(text,'\n')){
  line=trim(split(line,'#')[0]);
  if(!length(line)||substr(line,0,1)==';')continue;
  if(substr(line,0,1)=='['){
   expect(match(lc(line),/^\[(interface|peer)\]$/),'Допустимы только Interface и Peer');
   sec=lc(substr(line,1,length(line)-2));
   expect(!seen[sec],'Нужен файл с одним сервером');seen[sec]=true;continue;
  }
  let m=match(line,/^([a-zA-Z0-9]+)\s*=\s*(.+)$/);
  expect(length(sec)&&m,'Ошибка формата .conf');
  let k=lc(m[1]);
  expect(data[sec][k]==null,'Параметр задан дважды');
  data[sec][k]=trim(m[2]);
 }
 let a=data.interface,b=data.peer;
 let iface={proto:'amneziawg',private_key:key(a.privatekey),mtu:number(a.mtu||'1420',1280,1500),defaultroute:'0',peerdns:'0'};
 let ips=[];
 for(let item in split(a.address||'',',')){
  let t=split(trim(item),'/');
  if(index(t[0],':')>=0)continue;
  expect(length(iptoarr(t[0]))==4 && length(t)<=2,'Неверный IPv4 интерфейса');
  push(ips,t[0]+'/'+number(t[1]||'32',1,32));
 }
 expect(length(ips)>0,'Требуется IPv4 интерфейса');iface.addresses=ips;
 let extras={contentpaddingaddition:'content_padding_addition',rekeyaftertime:'rekey_after_time',rekeytimeout:'rekey_timeout',rejectaftertime:'reject_after_time',keepalivetimeout:'keepalive_timeout',maxhandshakeattempts:'max_handshake_attempts'};
 for(let k,v in a){
  if(match(k,/^(privatekey|address|mtu|dns)$/))continue;
  if(k=='listenport')iface.listen_port=number(v,0,65535);
  else if(k=='headerprotectionkey')iface.awg_header_protection_key=key(v);
  else if(k=='randomtrailers'||k=='disablecookies'){
   expect(match(lc(v),/^(on|off|true|false|0|1)$/),'Проверьте флаг AWG');
   iface[k=='randomtrailers'?'awg_random_trailers':'awg_disable_cookies']=match(lc(v),/^(on|true|1)$/)?'1':'0';
  } else if(extras[k])iface['awg_'+extras[k]]=number(v,0,4294967295);
  else if(match(k,/^(jc|jmin|jmax|s[1-4])$/))iface['awg_'+k]=number(v,0,65535);
  else if(match(k,/^h[1-4]$/)){
   let h=split(v,'-');expect(length(h)<=2,'Проверьте H1–H4');
   for(let x in h)number(x,0,4294967295);
   iface['awg_'+k]=v;
  } else if(match(k,/^i[1-5]$/)){
   expect(length(v)<=2048 && match(v,/^[a-zA-Z0-9<>: _+.,\/=-]+$/),'Проверьте I1–I5');
   iface['awg_'+k]=v;
  } else die('Файл содержит неподдерживаемый параметр Interface');
 }
 for(let k,v in b)expect(match(k,/^(publickey|presharedkey|allowedips|endpoint|persistentkeepalive)$/),'Неподдерживаемый параметр Peer');
 let ep=match(b.endpoint||'',/^([A-Za-z0-9][A-Za-z0-9.-]{0,252}):([0-9]{1,5})$/);
 expect(ep,'Укажите имя или IPv4 сервера и порт');
 let allowed=map(split(b.allowedips||'',','),x=>trim(x));
 expect(index(allowed,'0.0.0.0/0')>=0 || (index(allowed,'0.0.0.0/1')>=0 && index(allowed,'128.0.0.0/1')>=0),'Нужен профиль для всего IPv4 (AllowedIPs = 0.0.0.0/0)');
 let peer={public_key:key(b.publickey),endpoint_host:ep[1],endpoint_port:number(ep[2],1,65535),route_allowed_ips:'0',allowed_ips:['0.0.0.0/0'],persistent_keepalive:number(b.persistentkeepalive||'25',0,65535)};
 if(b.presharedkey)peer.preshared_key=key(b.presharedkey);
 return {iface,peer};
}
function rules(lan,mode){
 expect(match(lan,/^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,14}$/),'Не удалось определить устройство LAN');
 let iif='iifname "'+lan+'" ';
 return (mode=='geo'?'include "/usr/share/ermini/ru.nft"\n':'')+
 'chain ermini_mark {\n type filter hook prerouting priority mangle + 3; policy accept;\n'+
 ' '+iif+'ip daddr { 0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, 172.16.0.0/12, 192.168.0.0/16, 224.0.0.0/3 } return\n'+
 (mode=='geo'?' '+iif+'ip daddr @ermini_ru return\n':'')+
 ' '+iif+'meta nfproto ipv4 meta mark set meta mark | 0x00400000\n}\n'+
 'chain ermini_guard {\n type filter hook forward priority -5; policy accept;\n'+
 ' '+iif+'meta nfproto ipv6 reject\n '+iif+'meta mark & 0x00400000 != 0 oifname != "erawg" reject\n}\n';
}
function pool(u){
 let active=u.get('network','erawg','er_slot')||'1';
 let first=u.get('network','erawg','er_first')||active;
 let auto=u.get('network','erawg','er_auto')=='1', slots={},list=[];
 if(u.get('network','erawg','er_owner')=='mini'){
  let iface={},peer={};
  for(let k,v in u.get_all('network','erawg')){
   if(substr(k,0,1)!='.' && index(k,'er_')!=0 && k!='disabled')iface[k]=v;
  }
  for(let k,v in u.get_all('network','er_peer'))if(substr(k,0,1)!='.')peer[k]=v;
  peer.persistent_keepalive=u.get('network','erawg','er_keep')||peer.persistent_keepalive||'25';
  slots[active]={iface,peer};
  for(let i=1;i<=5;i++){
   let id=''+i,raw=u.get('network','erawg','er_p'+id);
   if(raw && id!=active)slots[id]=json(raw);
   if(slots[id])push(list,{id,host:slots[id].peer.endpoint_host,port:slots[id].peer.endpoint_port});
  }
 }
 return {slots,active,first,auto,list};
}
function stage(path,op,mode,p,lan,id){
 let u=cursor(path,path+'/delta');
 expect(u.load('network') && u.load('firewall'),'Ошибка загрузки UCI');
 function add(pkg,id,kind,values){
  expect(u.set(pkg,id,kind),'Ошибка секции UCI');
  for(let k,v in values)expect(u.set(pkg,id,k,v),'Ошибка записи UCI');
 }
 let saved=u.get('network','erawg','er_owner')=='mini';
 for(let n in names)expect(saved||!u.get('network',n),'Имя интерфейса или маршрута занято');
 for(let n in ['er_zone','er_fwd'])expect(saved||!u.get('firewall',n),'Конфликт firewall');
 if(!saved && !p)die('Сначала импортируйте профиль');
 let b=pool(u),slots=b.slots,active=b.active,first=b.first,auto=b.auto;
 let was=saved && u.get('network','erawg','disabled')=='0';
 let on=op=='on'||(was && op!='off');
 if(p){
  let driver=readfile('/lib/netifd/proto/amneziawg.sh')||'';
  for(let k,v in p.iface)if(index(k,'awg_')==0)expect(index(driver,k)>=0,'Версия AmneziaWG не поддерживает один из параметров профиля');
  expect(length(b.list)<5,'Уже сохранено пять профилей');
  for(let k,v in slots)expect(v.peer.endpoint_host!=p.peer.endpoint_host || v.peer.endpoint_port!=p.peer.endpoint_port || v.peer.public_key!=p.peer.public_key,'Такой сервер уже добавлен');
  for(let i=1;i<=5;i++)if(!slots[''+i]){slots[''+i]=p;break;}
  if(length(b.list)==1)auto=true;
 }
 if(op=='clear'){
  id=id||active;
  expect(slots[id],'Профиль не найден');
  expect(!was||id!=active,'Сначала переключитесь на другой сервер или выключите обход');
  delete slots[id];
  if(id==active)active=keys(slots)[0];
  if(id==first)first=active;
 }
 if(op=='select'||op=='next'){
  expect(slots[id],'Сервер не найден');
  active=id;
  if(op=='select')first=id;
  else expect(was&&auto,'Резерв отключён');
 }
 if(op=='auto')auto=!auto;
 if(length(keys(slots))<2)auto=false;
 if(op=='on')active=first;
 if(on)expect(u.get('firewall','@defaults[0]','flow_offloading')!='1','Отключите ускорение потока в LuCI для корректной маршрутизации');
 for(let n in names)u.delete('network',n);
 for(let n in ['er_zone','er_fwd'])u.delete('firewall',n);
 if(length(keys(slots))){
  let current=slots[active],iface=current.iface;
  iface.er_owner='mini';iface.disabled=on?'0':'1';iface.er_mode=mode;
  iface.er_slot=active;iface.er_first=first;iface.er_auto=auto?'1':'0';
  iface.er_keep=current.peer.persistent_keepalive;
  if(auto)current.peer.persistent_keepalive='25';
  for(let k,v in slots)if(k!=active)iface['er_p'+k]=sprintf('%J',v);
  add('network','erawg','interface',iface);
  add('network','er_peer','amneziawg_erawg',current.peer);
  add('firewall','er_zone','zone',{name:'ervpn',network:['erawg'],input:'REJECT',output:'ACCEPT',forward:'REJECT',masq:'1',mtu_fix:'1'});
  add('firewall','er_fwd','forwarding',{src:'lan',dest:'ervpn'});
  if(on){
   add('network','er_route','route',{interface:'erawg',target:'0.0.0.0/0',table:'198'});
   add('network','er_rule','rule',{mark:'0x400000/0x400000',lookup:'198',priority:'10198'});
   expect(writefile(path+'/rules',rules(lan,mode))>0,'Не удалось подготовить правила');
  }
 }
 expect(u.commit('network') && u.commit('firewall'),'Ошибка сохранения проекта UCI');
}
const dnspref='/etc/ermini-dns',dnsstate='/tmp/ermini-dns-state',dnsworker='/usr/libexec/ermini-dns';
function dnsrun(arg){
 return system(dnsworker+' '+arg+' </dev/null >/dev/null 2>&1 &')==0;
}
function dnsset(m){
 expect(index(['off','quad9','google','split'],m)>=0,'Неверный режим DNS');
 expect(!access('/tmp/ermini-dns-lock'),'Дождитесь окончания проверки DNS');
 if(m!='off')expect(system(dnsworker+(m=='split'?' split-test':' test')+' >/dev/null 2>&1')==0,'Нужен один стандартный dnsmasq с основными DNS IPv4');
 if(m=='off'){
  if(access(dnspref))expect(unlink(dnspref),'Не удалось отключить резерв');
 }else expect(writefile(dnspref+'.new',m)==length(m)&&rename(dnspref+'.new',dnspref),'Не удалось сохранить режим');
 writefile(dnsstate,'checking');
 expect(dnsrun('reset'),'Ошибка запуска DNS');
 return {ok:true};
}
function status(){
 let u=cursor(),has=u.get('network','erawg','er_owner')=='mini';
 let ts=+cmd("awg show erawg latest-handshakes 2>/dev/null | awk 'NR==1 {print $2}'");
 let bytes=split(cmd("awg show erawg transfer 2>/dev/null | awk 'NR==1 {print $2, $3}'"),' ');
 let b=pool(u);
 return {ok:true,dns:readfile(dnspref)||'off',dnsstate:trim(readfile(dnsstate)||''),has,list:b.list,active:b.active,first:b.first,auto:b.auto,enabled:has && u.get('network','erawg','disabled')=='0',
  mode:u.get('network','erawg','er_mode')||'geo',host:u.get('network','er_peer','endpoint_host')||'',
  age:ts>0?time()-ts:-1,rx:+bytes[0]||0,tx:+bytes[1]||0,
  route:length(cmd('ip -4 route show table 198 2>/dev/null | grep "^default .*dev erawg"'))>0,
  busy:!!access(dir),result:trim(readfile('/tmp/ermini-result')||'')};
}
function failover(s,state,now){
 let recent=filter(state.times||[],t=>now>=t && now-t<3600);
 let good=s.route && s.age>=0 && s.age<=210;
 let bad=good?0:(state.active==s.active?(state.bad||0):0)+1;
 let result={bad,active:s.active,times:recent,last:good?null:state.last};
 if(!s.enabled||!s.auto||good||s.busy||length(s.list)<2||bad<2||length(recent)>=5)return result;
 let ids=map(s.list,x=>x.id),pos=index(ids,state.last||s.active);
 for(let i=1;i<=length(ids);i++){
  let id=ids[(pos+i)%length(ids)];
  if(id!=s.active){result.to=id;result.last=id;result.bad=0;push(recent,now);break;}
 }
 return result;
}
const watch='/tmp/ermini-watch.json';
function tick(){
 if(access(dnspref)||trim(readfile(dnsstate)||'')=='checking')dnsrun('check');
 if(access(dir))return {};
 let u=cursor();
 if(u.get('network','erawg','er_auto')!='1'||u.get('network','erawg','disabled')!='0')return {};
 if(!length(cmd('ip -4 route show default')))return {};

 let s=status(),state={};
 try{state=json(readfile(watch)||'{}');}catch(e){}
 let next=failover(s,state,time());
 writefile(watch,sprintf('%J',next));
 if(next.to)return apply({op:'next',mode:s.mode,id:next.to},true);
 return {};
}
function apply(a,internal){
 let locked=false;
 try{
  if(a.op=='dns')return dnsset(a.id);
  expect((index(['save','clear','on','off','mode','select','auto'],a.op)>=0 || (internal && a.op=='next')) && index(['geo','all'],a.mode)>=0,'Неверный режим');
  let p=a.op=='save'?profile(a.conf||''):null;
  expect(mkdir(dir,0700),'Уже выполняется операция');locked=true;
  expect(mkdir(dir+'/delta',0700),'Нет места в /tmp');
  expect(!length(cmd('uci changes network; uci changes firewall')),'Сохраните изменения LuCI');
  for(let f in ['network','firewall']){
   let raw=readfile('/etc/config/'+f);
   expect(length(raw)&&writefile(dir+'/'+f,raw)==length(raw) && writefile(dir+'/old-'+f,raw)==length(raw),'Не удалось подготовить конфигурацию');
  }
  let lan=cmd("ubus call network.interface.lan status | jsonfilter -e '@.l3_device'");
  stage(dir,a.op,a.mode,p,lan,a.id);
  if(!internal)unlink(watch);
  unlink('/tmp/ermini-result');
  expect(system('/usr/libexec/ermini-apply </dev/null >/dev/null 2>&1 &')==0,'Не удалось запустить применение');
  return {ok:true};
 }catch(e){
  if(locked)system('rm -rf /tmp/ermini-work');
  return {ok:false,error:e.type=='Error'?e.message:'Ошибка проверки профиля или UCI'};
 }
}
return {ermini:{tick:{call:tick},status:{call:status},apply:{args:{op:'',mode:'',conf:'',id:''},call:function(request){return apply(request.args);}}}};
