import * as fs from 'fs';
import {sha256} from 'digest';
let R='/tmp/vpn14/',D='/etc/easyui/stats/',W='/tmp/awg11/',DB=D+'vpn-stats.db',t=time(),cmd=ARGV[0],id=ARGV[1]||'';
function text(f){return trim(fs.readfile(f)||'');}
function load(f,def){try{return json(fs.readfile(f));}catch(e){return def;}}
function put(f,o){
 let s=sprintf('%J',o);
 if(fs.writefile(f+'.new',s)!=length(s)||!fs.rename(f+'.new',f))die('save');
}
function shell(s){
 let f=fs.popen(s,'r'),v=f.read('all');
 if(f.close()!=0)die('command failed');
 return trim(v||'');
}
function send(o){o.ok=true;print(sprintf('%J',o));exit(0);}
let cfg=load(D+'settings.json',{days:90,mb:256,minutes:5,keep:1,events:1,traffic:1,latency:1,backup:1});
let db=load('/etc/easyui/vpn.json',{}),pmap={},revs={},active=db.active?.awg||'',primary=text('/etc/easyui/primary');
for(let p in db.awg||[]){
 if(!match(p.id,/^[A-Za-z0-9_-]{1,64}$/))continue;
 pmap[p.id]=p;revs[p.id]=substr(sha256(p.conf),0,16);
}
if(!pmap[active])active='';
if(!pmap[primary])primary='';
let st=load(R+'state',{}),disk=cfg.keep&&!fs.access(R+'fault');
let cols='t INTEGER,k TEXT,v TEXT,g INTEGER,n INTEGER,y INTEGER,m INTEGER,s REAL,lo INTEGER,hi INTEGER,tx INTEGER,rx INTEGER,dn INTEGER,up INTEGER,secs INTEGER,down INTEGER,wan INTEGER,rate INTEGER,rc INTEGER,js REAL,jc INTEGER,lastok INTEGER,lastbad INTEGER';
let schema='CREATE TABLE IF NOT EXISTS samples('+cols+');CREATE INDEX IF NOT EXISTS bytime ON samples(t);CREATE INDEX IF NOT EXISTS bykey ON samples(k,t);CREATE TABLE IF NOT EXISTS events(t INTEGER,k TEXT,v TEXT,e TEXT,b TEXT);CREATE INDEX IF NOT EXISTS byevent ON events(t);';
let ram=R+'ram.db';
function sql(q){
 let prefix='.bail on\n.timeout 1500\n';
 if(!fs.access(ram))prefix+=schema+'\n';
 if(disk)prefix+="ATTACH '"+DB+"' AS h;\n";
 let s=prefix+q+'\n';
 if(fs.writefile(R+'cmd',s)!=length(s))die('tmp');
 return shell('sqlite3 -batch -json '+ram+' <'+R+'cmd 2>'+R+'sqlerr');
}
function rows(q){return json(sql(q)||'[]');}
function view(tab){return '(SELECT * FROM main.'+tab+(disk?' UNION ALL SELECT * FROM h.'+tab:'')+')';}
function size(){return fs.stat(DB)?.size||0;}
function blank(){return {ok:false,error:'Проверьте параметры статистики'};}
if(cmd=='init'){
 sql(schema);
 if(disk){
   fs.writefile(R+'init','.bail on\nPRAGMA auto_vacuum=INCREMENTAL;\n'+schema+'\n');
   shell('sqlite3 '+DB+' <'+R+'init');
 }
 if(!fs.access(W+'health')&&fs.access(D+'health.json')&&cfg.keep)put(W+'health',load(D+'health.json',{}));
 exit(0);
}
if(cmd=='settings'){
 let a=split(id,',');
 if(length(a)!=8||!match(id,/^(7|30|90),(64|128|256|512),(1|5|15)(,[01]){5}$/))die('settings');
 let i=0;
 for(let k in ['days','mb','minutes','keep','events','traffic','latency','backup'])cfg[k]=int(a[i++]);
 put(D+'settings.json',cfg);send({});
}
let sums='sum(n) n,sum(y) y,sum(m) m,sum(s) s,min(lo) lo,max(hi) hi,sum(tx) tx,sum(rx) rx,sum(dn) dn,sum(up) up,sum(secs) secs,sum(down) down,sum(wan) wan,sum(rate) rate,sum(rc) rc,sum(js) js,sum(jc) jc,max(lastok) lastok,max(lastbad) lastbad';
function backup(){
 if(!disk)die('no disk');
 shell("sqlite3 "+DB+" \".backup '"+D+"pending.db'\" && test \"$(sqlite3 "+D+"pending.db 'PRAGMA quick_check')\" = ok");
 if(fs.access(D+'daily.db'))fs.rename(D+'daily.db',D+'previous.db');
 if(!fs.rename(D+'pending.db',D+'daily.db'))die('backup');
}
function flush(force){
 if(!disk){
  sql('DELETE FROM main.samples WHERE t<'+(t-86400)+';DELETE FROM main.events WHERE t<'+(t-86400)+';');
  return;
 }
 if(!force && t-(st.saved||0)<cfg.minutes*60)return;
 sql('BEGIN;INSERT INTO h.samples SELECT * FROM main.samples;DELETE FROM main.samples;INSERT INTO h.events SELECT * FROM main.events;DELETE FROM main.events;COMMIT;');
 st.saved=t;
 if(fs.access(W+'health'))put(D+'health.json',load(W+'health',{}));
 if(t-(st.clean||0)>=3600 || size()>cfg.mb*1048576){
   let q='BEGIN;';
   for(let a in [[1,60,3600],[60,300,86400],[300,1800,604800],[1800,3600,2592000],[3600,86400,cfg.days*86400]]){
     let cut=int((t-a[2])/a[1])*a[1],w='g='+a[0]+' AND t<'+cut;
     q+='INSERT INTO h.samples SELECT (t/'+a[1]+')*'+a[1]+',k,v,'+a[1]+','+sums+' FROM h.samples WHERE '+w+' GROUP BY 1,2,3;DELETE FROM h.samples WHERE '+w+';';
   }
   q+='DELETE FROM h.events WHERE t<'+(t-cfg.days*86400)+';DELETE FROM h.samples WHERE t<'+(t-31536000)+';COMMIT;PRAGMA h.incremental_vacuum(2048);';
   sql(q);
   if(size()>cfg.mb*1048576)sql('DELETE FROM h.samples WHERE rowid IN (SELECT rowid FROM h.samples ORDER BY (g=86400),t LIMIT (SELECT count(*)/8 FROM h.samples));PRAGMA h.incremental_vacuum;');
   st.clean=t;
 }
 if(cfg.backup && t-(st.copy||0)>=86400){backup();st.copy=t;}
}
function current(){
 let parts=[];
 for(let k,v in revs)push(parts,"('"+k+"','"+v+"')");
 return "WITH cur(k,v) AS (VALUES "+(length(parts)?join(',',parts):"('','')")+") ";
}
function rank(){
 let list=rows(current()+'SELECT k,v,'+sums+',sum(CASE WHEN t>='+(t-86400)+' THEN n ELSE 0 END) dayn,sum(CASE WHEN t>='+(t-86400)+' THEN y ELSE 0 END) dayy FROM '+view('samples')+' JOIN cur USING(k,v) WHERE t>='+(t-604800)+' GROUP BY k,v;');
 let out={};
 for(let a in list){
   let x=250.0*(a.y+3)/(a.n+4)+150.0*(a.dayy+3)/(a.dayn+4)+200.0*(a.rx+2)/(a.tx+3)+150.0/(1+(a.m?a.s/a.m:200)/100.0)+100.0/(1+(a.jc?a.js/a.jc:30)/40.0)+50.0*(a.rate?a.rate/(a.rate+150000.0*a.rc):0.4);
   out[a.k]={v:a.v,base:int(x),n:a.n,at:t};
 }
 put(W+'rank14',out);st.ranked=t;
}
if(cmd=='flush'||cmd=='backup'){
 flush(true);
 if(cmd=='backup'){backup();st.copy=t;}
 put(R+'state',st);send({});
}
if(cmd=='clear'){
 if(id!='all'&&!pmap[id])die('profile');
 if(cfg.keep&&!disk)die('fault');
 let where=id=='all'?'':" WHERE k='"+id+"'",q='BEGIN;';
 for(let source in (disk?['main','h']:['main']))for(let tab in ['samples','events'])q+='DELETE FROM '+source+'.'+tab+where+';';
 sql(q+'COMMIT;');rank();put(R+'state',st);send({});
}
if(cmd=='collect'){
 if(t<1767225600 || t<(st.time||0))exit(0);
 if(!st.time&&disk){
   let last=rows('SELECT max(t) t FROM h.samples;')[0].t;
   if(last&&t<last)exit(0);
   st.copy=fs.stat(D+'daily.db')?.mtime||0;
 }
 let insert='',urgent=false,mode=text('/etc/split/proto'),h=load(W+'health',{}).rows||{},hist=st.hist||{},boot=text('/proc/sys/kernel/random/boot_id');
 function log(k,e,b){
   if(!cfg.events)return;
   if(!pmap[k])k='';
   if(!pmap[b])b='';
   insert+="INSERT INTO main.events VALUES("+t+",'"+k+"','"+(revs[k]||'')+"','"+e+"','"+b+"');";
   urgent=true;
 }
 if(st.boot!=boot){
   let same=text(D+'boot')==boot;
   log('',same?'start':'boot','');
   if(disk&&!same)fs.writefile(D+'boot',boot);
   st.boot=boot;
 }
 let on=mode=='awg'&&active&&text('/sys/class/net/awg0/ifindex')!='';
 if(st.mode!=null&&st.mode!=mode)log(active,mode=='awg'?'on':'off','');
 if(st.active!=null&&active!=st.active){
   let auto=split(text(W+'auto14'),' ');
   log(active,auto[1]==active&&t-int(auto[0])<50?'auto':'manual',st.active);
 }
 if(st.primary!=null && primary!=st.primary)log(primary,'primary','');
 let raw=split(text(W+'live14'),' '), dt=t-(st.time||t);
 let sample=length(raw)>=4 && raw[1]==active && t-int(raw[0])<60 && raw[0]!=st.last;
 for(let k,p in pmap){
   let v=revs[k],r=h[k]||{},a=hist[k]||{};
   if(a.v && a.v!=v){log(k,'changed','');a={};}
   let name=sha256(p.name||''),order=p.order||5;
   if(a.name && a.name!=name)log(k,'rename','');
   if(a.order && a.order!=order)log(k,'priority','');
   if(a.v && !!a.skip!=!!p.skip)log(k,p.skip?'skip':'include','');
   a.v=v;a.name=name;a.order=order;a.skip=!!p.skip;hist[k]=a;
   let live=k==active&&mode=='awg', measured=false,ok=false,ms=0,tx=0,rx=0,wan=0,rate=0,secs=0,dn=0,up=0,reason='fail';
   if(live){
     let idx=text('/sys/class/net/awg0/ifindex'),d=int(text('/sys/class/net/awg0/statistics/rx_bytes')),u=int(text('/sys/class/net/awg0/statistics/tx_bytes'));
     if(idx&&st.idx==idx&&st.active==active&&st.mode==mode&&dt>0&&dt<65&&cfg.traffic){dn=max(0,d-st.d);up=max(0,u-st.u);}
     st.d=d;st.u=u;st.idx=idx;
     if(sample){
       st.last=raw[0];measured=true;ok=raw[2]=='ok';ms=int(raw[3]);wan=raw[2]=='wan'?1:0;tx=1;rx=ms>0?1:0;
       reason=raw[2]=='handshake'?'handshake':'fail';
     }
     if(st.active==active&&st.mode==mode&&dt>0&&dt<65&&t-int(st.last||0)<65)secs=dt;
   }else if(r.at&&r.at!=a.at&&substr(r.hash||'',0,16)==v&&t-r.at<90){
     measured=true;ok=!r.fail&&!r.bad;ms=ok?r.ms:0;rx=ok?r.rx:0;tx=ok?3:0;rate=ok&&r.speedAt==r.at?r.rate:0;
     reason=r.bad?'format':r.fail==3?'quarantine':'fail';
   }
   a.at=r.at;
   if(!measured&&!secs&&!dn&&!up)continue;
   if(live&&measured&&ok&&(!a.since||a.status!='ok'||st.active!=k||dt>65))a.since=t;
   if(!live||measured&&!ok)a.since=0;
   if(!cfg.latency)ms=0;
   let jitter=ms>0&&a.ms>0?max(ms-a.ms,a.ms-ms):null;
   if(measured){
     let status=wan?'wan':ok?'ok':reason;
     if(a.status!=status){
       if(!ok||a.status)log(k,status,'');
       a.status=status;
     }
     if(ms>300&&!a.slow)log(k,'slow','');
     a.slow=ms>300;
     if(ms>0)a.ms=ms;
   }
   let n=measured&&!wan?1:0,y=n&&ok?1:0,loss=secs&&a.status!='ok'&&a.status!='wan'?secs:0;
   if(live&&secs){a.down=dn*8.0/secs;a.up=up*8.0/secs;}
   let values=[t,"'"+k+"'","'"+v+"'",1,n,y,ms>0?1:0,ms,ms||'NULL',ms||'NULL',wan?0:tx,wan?0:rx,dn,up,secs,loss,a.status=='wan'?secs:0,rate,rate?1:0,jitter||0,jitter!=null?1:0,y?t:0,n&&!y?t:0];
   insert+='INSERT INTO main.samples VALUES('+join(',',values)+');';
 }
 if(length(insert))sql('BEGIN;'+insert+'COMMIT;');
 st.mode=mode;st.active=active;st.primary=primary;st.hist=hist;st.time=t;
 if(t-(st.ranked||0)>300)rank();
 flush(urgent);put(R+'state',st);exit(0);
}
let span=int(ARGV[2]||86400),start=t-span;
if(span<3600||span>31536000|| (id&&!pmap[id]))die('range');
let filter=id?" AND k='"+id+"'":"",src=view('samples')+' JOIN cur USING(k,v) WHERE t>='+start+filter;
let where=' WHERE t>='+start+(id?" AND (k='"+id+"' OR b='"+id+"' OR k='')":"");
if(cmd=='log'){
 let offset=max(0,int(ARGV[3]||0));
 send({events:rows('SELECT * FROM '+view('events')+where+' ORDER BY t DESC,k,e LIMIT 51 OFFSET '+offset+';')});
}
let all=rows(current()+'SELECT k,'+sums+',max(t) seen FROM '+src+' GROUP BY k;');
let changes=rows("SELECT k,e,count(*) c,max(t) at FROM "+view('events')+where+" GROUP BY k,e;");
let sc=load(W+'rank14',{}),map={};
for(let a in all){
 let p=pmap[a.k],b=sc[a.k];
 a.rank=b?.n&&b.v==revs[a.k]?int((b.base+100.0/(p.order||5))/10):null;
 map[a.k]=a;
}
let meta={now:t,saved:st.saved,last:st.time,copy:st.copy,active,primary,mode:st.mode,bytes:size(),backupBytes:(fs.stat(D+'daily.db')?.size||0)+(fs.stat(D+'previous.db')?.size||0),fault:fs.access(R+'fault'),cfg,changes,map};
if(cmd=='mini'){
 let mini=rows(current()+'SELECT k,(t/7200)*7200 x,round(sum(s)/nullif(sum(m),0)) ms,sum(n) n,sum(y) y FROM '+src+' GROUP BY k,x ORDER BY x;');
 send({map,mini,changes,now:t});
}
if(cmd=='report'){
 let live=st.hist?.[active]||{};
 meta.live={since:live.since,down:live.down,up:live.up};
 meta.recovery=rows(current()+' , w AS (SELECT k,t,n,y,secs,wan,lag(y) OVER (PARTITION BY k ORDER BY t) prev FROM '+src+' AND n>0 AND g<=60), runs AS (SELECT *,sum(CASE WHEN y>0 THEN 1 ELSE 0 END) OVER (PARTITION BY k ORDER BY t) grp FROM w) SELECT k,round(avg(d)) recovery FROM (SELECT k,grp,sum(secs) d,max(t) last FROM runs WHERE y=0 AND secs>0 GROUP BY k,grp HAVING max(t)<(SELECT max(t) FROM w WHERE w.k=runs.k AND y>0)) GROUP BY k;');
 meta.pattern=rows(current()+'SELECT k,cast(t/10800 as integer)%8 slot,count(distinct cast(t/86400 as integer)) days,sum(n-y) fails,sum(n) total FROM '+view('samples')+' JOIN cur USING(k,v) WHERE t>='+(t-604800)+' GROUP BY k,slot HAVING days>=3 AND total>=10 AND fails*5>=total ORDER BY fails DESC LIMIT 10;');
 let step=span<=3600?15:span<=86400?600:span<=604800?3600:span<=2678400?21600:86400;
 meta.step=step;
 meta.series=rows(current()+'SELECT (t/'+step+')*'+step+' x,'+sums+' FROM '+src+(id?'':' AND secs>0')+' GROUP BY x ORDER BY x;');
 meta.events=rows('SELECT * FROM '+view('events')+where+' ORDER BY t DESC,k,e LIMIT 51;');
 if(active){
  let hs=int(shell("awg show awg0 latest-handshakes 2>/dev/null | awk '{if($2>x)x=$2}END{print x+0}'"));
  if(hs)meta.hs=t-hs;
 }
 send(meta);
}
die('action');
