const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
const html=fs.readFileSync(__dirname+'/../src/mini/mini.html','utf8');
const els={}, element=()=>({dataset:{},append(){},replaceChildren(){},querySelector(){return {}},classList:{toggle(){}}});
for(const [,id] of html.matchAll(/id="(\w+)"/g))els[id]=element();
const nav=element(),tabs=['home','vpn','routes'].map(tab=>({...element(),dataset:{tab}}));
const state={ok:true,has:false,enabled:false,mode:'geo',result:'',age:-1,tx:0,rx:0};
const c={document:{getElementById:id=>els[id],querySelector:()=>nav,querySelectorAll:()=>tabs,createElement:element},
 location:{hash:'#home'},window:{},setInterval(){},clearInterval(){},setTimeout:f=>f(),scrollTo(){},confirm:()=>true,AbortSignal:{timeout(){}},
 fetch:async(url,{body})=>{
  assert.equal(url,'/ubus');
  const [sid,obj,method,a]=JSON.parse(body).params;
  if(obj!=='session')assert.equal(sid,'test');
  let reply={};
  if(method==='login')reply={ubus_rpc_session:'test'};
  if(method==='board')reply={model:'Mini',release:{version:'25.12'}};
  if(method==='info')reply={memory:{total:66000000}};
  if(method==='status')reply={...state};
  if(method==='apply'){
   assert.equal(obj,'ermini');
   if(a.op==='dns')state.dns=a.id;
   if(a.op==='save'){assert.equal(a.conf,'TEST');state.has=true;state.list=[{id:'1',host:'demo',port:'51820'}];state.active='1';state.first='1'}
   else assert.equal(a.conf,'');
   if(a.op==='on'||a.op==='off')state.enabled=a.op==='on';
   if(a.op==='mode')state.mode=a.mode;
   if(a.op==='clear'){state.has=false;state.list=[];}
   state.result='ok';reply={ok:true};
  }
  return {json:async()=>({result:[0,reply]})};
 }};
vm.createContext(c);
vm.runInContext(html.split('<script>')[1].split('</script>')[0],c);
(async()=>{
 await els.login.onsubmit({preventDefault(){},target:els.login});assert.equal(els.panel.hidden,false);
 for(const m of ['split','quad9','google','off']){
  els.dns.value=m;els.dns.onchange();await els.dnsapply.onclick();assert.equal(state.dns,m);assert.equal(state.has,false);
 }
 els.power.onclick();assert.equal(c.location.hash,'vpn');
 els.conf.value='TEST';await vm.runInContext("act('save')",c);
 assert.equal(els.conf.value,'');assert.equal(state.has,true);
 await vm.runInContext("act('on')",c);assert.equal(els.clear.disabled,true);
 els.mode.value='all';els.mode.onchange();await vm.runInContext("act('mode')",c);assert.equal(state.mode,'all');
 await vm.runInContext("act('off')",c);await vm.runInContext("act('clear')",c);
 assert.equal(state.has,false);els.logout.onclick();assert.equal(els.panel.hidden,true);
 console.log('Mini UI mock: login, profile, on, mode, off, clear, logout OK');
})().catch(e=>{console.error(e);process.exitCode=1});
