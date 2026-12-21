import * as fs from 'fs';
import {sha256} from 'digest';
let dir='/tmp/awg11/', file='/etc/easyui/vpn.json', db=json(fs.readfile(file));
let cmd=ARGV[0], id=ARGV[1], now=time(), active=db.active.awg, primary=trim(fs.readfile('/etc/easyui/primary')||'');
function read(n){return fs.readfile(dir+n)||'';}
function put(path,data){
 let s=sprintf('%J',data);
 if(fs.writefile(path+'.new',s)!=length(s)||!fs.rename(path+'.new',path))die('write failed');
}
function reply(obj){print(sprintf('%J',obj));exit(0);}
function error(msg){reply({ok:false,error:msg});}
let state=json(read('health')||'{}'), rows=state.rows||{}, profiles={}, seen={}, dup={}, ids=[];
let job=json(read('batch')||'{}');
for(let p in db.awg){
 if(!match(p.id,/^[a-zA-Z0-9_-]+$/)) continue;
 profiles[p.id]=p; push(ids,p.id);
 let hash=sha256(p.conf);
 if(rows[p.id]?.hash!=hash) rows[p.id]={hash:hash};
 let pub=match(p.conf,/PublicKey\s*=\s*(\S+)/i), priv=match(p.conf,/PrivateKey\s*=\s*(\S+)/i);
 let token=pub&&priv?sha256(pub[1]+' '+priv[1]):hash;
 if(seen[token]) {
   let old=seen[token];
   if(p.id==active || (old!=active && (p.id==primary || profiles[old].skip))) {dup[old]=true;seen[token]=p.id;}
   else dup[p.id]=true;
 } else seen[token]=p.id;
}
for(let k in rows) if(!profiles[k]) delete rows[k];
function eligible(k){return profiles[k] && !profiles[k].skip && !dup[k] && k!=active;}
function save(){state.rows=rows;put(dir+'health',state);}
let historical={};
try{historical=json(read('rank14')||'{}');}catch(e){}
function score(k){
 let r=rows[k],p=profiles[k];
 if(!r?.at || r.fail || r.bad) return 0;
 let h=historical[k];
 if(h && h.n>=3 && h.v==substr(r.hash,0,16) && now-h.at<900)return int(h.base+100.0/(p.order||5));
 return int(300.0*(r.ok+3)/(r.total+4)+250.0*r.rx/3+200.0/(1+r.ms/100.0)+150*(r.rate?r.rate/(r.rate+150000.0):0.4)+100.0/(p.order||5));
}
if(cmd=='info'){
 let out={};
 for(let k in ids){
   let r=rows[k],p=profiles[k];
   out[k]={at:r.at,ms:r.ms,rx:r.rx,fail:r.fail,bad:r.bad,next:r.next,score:score(k),dup:!!dup[k],skip:!!p.skip,order:p.order||5,note:p.note||'',name:p.name,rate:r.rate};
 }
 reply({ok:true,active,primary,rows:out,now,status:trim(read('state')),checking:trim(read('checking')),history:slice(split(trim(read('events')),'\n'),-8),done:job.done,total:job.total});
}
if(cmd=='edit'){
 let p=profiles[id];
 if(!p)error('Обновите список');
 if((id==primary||id==active)&&ARGV[4]=='1')error('Сначала смените основной или активный профиль');
 let name=trim(ARGV[2]),note=trim(ARGV[3]),rank=int(ARGV[5]);
 if(!length(name)||length(name)>240||length(note)>800||rank<1||rank>9)error('Проверьте название, заметку и приоритет');
 p.name=name;p.note=note;p.skip=ARGV[4]=='1';p.order=rank;
 put(file,db);reply({ok:true});
}
if(cmd=='batch'){
 let q=[];
 for(let k in ids) if(eligible(k) && (id=='all'||id==k))push(q,k);
 if(id=='stop')q=[];
 put(dir+'batch',{q,total:length(q),done:0});reply({ok:true});
}
if(cmd=='valid'){if(eligible(id))print('yes');exit(0);}
if(cmd=='result'){
 if(!profiles[id])exit(1);
 let r=rows[id],kind=ARGV[2];
 r.total=(r.total||0)+1;r.ok=r.ok||0;r.at=now;r.bad=kind=='bad';
 if(kind=='live'){r.ok++;r.fail=0;r.next=0;r.rx=3;r.ms=r.ms||0;}
 else if(kind=='ok'){
   r.ok++;r.fail=0;r.next=0;r.ms=int(ARGV[3]);r.rx=int(ARGV[4]);
   if(ARGV[5]!='-'){r.rate=int(ARGV[5]);r.speedAt=now;}
 }else{
   r.fail=(r.fail||0)+1;
   r.next=now+[60,300,900,1800,3600,10800][min(r.fail-1,5)];
 }
 if(length(job.q) && job.q[0]==id){shift(job.q);job.done++;put(dir+'batch',job);}
 save();exit(0);
}
let ranked=[];
for(let k in ids)if(eligible(k))push(ranked,k);
sort(ranked,(a,b)=>score(b)-score(a) || (profiles[a].order||5)-(profiles[b].order||5));
function select(k){print(k,' ',now-(rows[k].speedAt||0)>21600?'speed':'light','\n');exit(0);}
if(cmd=='rescue'){
 for(let k in ranked) if(!rows[k].bad && (rows[k].next||0)<=now && score(k)>0) select(k);
 for(let k in ranked) if(!rows[k].at) select(k);
 for(let k in ranked) if(!rows[k].bad && (rows[k].next||0)<=now) select(k);
 exit(0);
}
if(cmd=='main'){if(eligible(primary)&&!rows[primary].bad && (rows[primary].next||0)<=now)select(primary);exit(0);}
if(cmd=='next'){
 while(length(job.q) && !eligible(job.q[0])){shift(job.q);job.done++;put(dir+'batch',job);}
 if(length(job.q))select(job.q[0]);
 let best,late=-1;
 for(let i=0;i<length(ranked);i++){
   let k=ranked[i],r=rows[k];
   if(r.bad||k==primary)continue;
   let due=r.fail?r.next:((r.at||0)+(i<5?600:3600));
   if(due<=now && now-due>late){best=k;late=now-due;}
 }
 if(best)select(best);
}
