import { mkdtemp } from 'fs';
let tmp=mkdtemp('/tmp/ermtest-XXXXXX');
expect(tmp && match(tmp,/^\/tmp\/ermtest-[A-Za-z0-9]{6}$/),'tmp');
try {
 mkdir(tmp+'/delta',0700);
 writefile(tmp+'/network',"config interface 'lan'\n option proto 'static'\n");
 writefile(tmp+'/firewall',"config defaults\n option input 'REJECT'\n");
 let text='[Interface]\nPrivateKey = '+b64enc('01234567890123456789012345678901')+'\nAddress=10.9.0.2/32, fd00::1/128\nDNS=1.1.1.1\nJc=4\nJmin=40\nJmax=80\nS1=0\nS2=0\nH1=1234-2345\nI1=<b 0x112233>\n[Peer]\nPublicKey='+b64enc('11234567890123456789012345678901')+'\nEndpoint=example.com:54321\nAllowedIPs=0.0.0.0/0, ::/0\nPersistentKeepalive=25';
 let p=profile(text);
 expect(p.iface.awg_jc=='4'&&p.peer.endpoint_port=='54321','parse');
 for(let bad in [text+'\nPostUp=echo',text+'\n[Peer]',replace(text,'example.com','bad;name'),replace(text,'0.0.0.0/0','10.0.0.0/8'),replace(text,'54321','65537')]){
  let rejected=false;try{profile(bad);}catch(e){rejected=true;}expect(rejected,'invalid input accepted');
 }
 print('parser OK\n');
 for(let op in ['save','on','mode','off','clear']){
  stage(tmp,op,op=='mode'?'all':'geo',op=='save'?p:null,'br-test');
  let u=cursor(tmp,tmp+'/delta');
  expect(u.get('network','lan','proto')=='static','lan');
  if(op=='clear')expect(!u.get('network','erawg')&&!u.get('firewall','er_zone'),'clear');
  else expect(u.get('network','erawg','awg_i1')=='<b 0x112233>'&&u.get('network','er_peer','public_key')==p.peer.public_key,'profile');
  if(op=='on'||op=='mode'){
   expect(u.get('network','er_rule','lookup')=='198'&&u.get('network','er_route','interface')=='erawg','route');
   let nft=replace(readfile(tmp+'/rules'),'include "/usr/share/ermini/ru.nft"',readfile('ru.nft') || 'set ermini_ru { type ipv4_addr; flags interval; elements = { 192.0.2.0/24 } }');
   writefile(tmp+'/check','table inet ermini_test {\n'+nft+'\n}\n');
   expect(system('nft -c -f '+tmp+'/check')==0,'nft');
  }else expect(!u.get('network','er_rule'),'stale rule');
  print(op,' OK\n');
 }
 for(let n=1;n<=5;n++){
  let conf=replace(text,'example.com','vpn'+n+'.example.com');
  stage(tmp,'save','geo',profile(conf),'br-test');
  let u=cursor(tmp,tmp+'/delta'),b=pool(u);
  expect(length(b.list)==n && b.auto==(n>1),'pool');
  print(n,' profile(s): ',length(readfile(tmp+'/network')),' bytes\n');
 }
 stage(tmp,'on','geo',null,'br-test');
 let d={active:'1',auto:true,enabled:true,route:true,age:250,list:pool(cursor(tmp,tmp+'/delta')).list};
 let st=failover(d,{},1000);
 expect(!st.to,'early switch');
 st=failover(d,st,1060);expect(st.to=='2','switch');
 stage(tmp,'next','geo',null,'br-test',st.to);
 let u=cursor(tmp,tmp+'/delta');
 expect(u.get('network','er_peer','endpoint_host')=='vpn2.example.com'&&u.get('network','erawg','disabled')=='0'&&pool(u).first=='1','standby');
 d.active='2';d.age=30;
 expect(!failover(d,st,1120).to,'healthy');
 stage(tmp,'select','geo',null,'br-test','4');
 stage(tmp,'off','geo',null,'br-test');
 stage(tmp,'on','geo',null,'br-test');
 expect(pool(cursor(tmp,tmp+'/delta')).active=='4','primary');
 for(let i in ['1','2','3','5'])stage(tmp,'clear','geo',null,'br-test',i);
 expect(!pool(cursor(tmp,tmp+'/delta')).auto,'last');
 let bad={active:'1',auto:true,enabled:true,route:false,age:-1,list:d.list};
 let state={};
 for(let i=0;i<20;i++)state=failover(bad,state,2000+60*i);
 expect(length(state.times)==5 && !state.to,'rate limit');
 bad.enabled=false;expect(!failover(bad,state,6200).to,'disabled');
 bad.enabled=true;bad.auto=false;expect(!failover(bad,state,6200).to,'manual');
 print('failover OK\n');
}catch(e){print(e.message,' ',e.stacktrace); system('rm -rf '+tmp);exit(1);}
system('rm -rf '+tmp);
