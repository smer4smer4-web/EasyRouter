import * as fs from 'fs';
let dbfile='/etc/easyui/vpn.json', tmp='/tmp/mtu151/';
let db=json(fs.readfile(dbfile)), active=db.active.awg;
let cmd=ARGV[0], id=ARGV[1], profile, current;
for(let p in db.awg) {
    if(!match(p.id,/^[a-zA-Z0-9_-]+$/)) exit(2);
    if(p.id==id) profile=p;
    if(p.id==active) current=p;
}
if(cmd=='list') {
    for(let p in db.awg) if(p.id!=active) printf('%s\n',p.id);
    exit(0);
}
if(cmd=='active') { if(current) print(active); exit(current?0:1); }
if(!profile) exit(2);
if(cmd=='select') {
    if(active!=ARGV[2]) exit(3);
    db.active.awg=id;
    let data=sprintf('%J',db);
    if(fs.writefile(dbfile+'.new',data)!=length(data) || !fs.rename(dbfile+'.new',dbfile)) exit(4);
    exit(0);
}
let keys={privatekey:'private_key',mtu:'mtu',headerprotectionkey:'awg_header_protection_key',
 contentpaddingaddition:'awg_content_padding_addition',rekeyaftertime:'awg_rekey_after_time',
 rekeytimeout:'awg_rekey_timeout',rejectaftertime:'awg_reject_after_time',keepalivetimeout:'awg_keepalive_timeout',
 maxhandshakeattempts:'awg_max_handshake_attempts',randomtrailers:'awg_random_trailers',disablecookies:'awg_disable_cookies'};
let peers={publickey:'public_key',presharedkey:'preshared_key',persistentkeepalive:'persistent_keepalive'};
let section='', conf='', lines='', addr, flags={}, n=0;
for(let raw in split(profile.conf,'\n')) {
    let line=trim(raw);
    if(!line || match(line,/^[#;]/)) continue;
    if(lc(line)=='[interface]') { section='i'; conf+='[Interface]\n'; continue; }
    if(lc(line)=='[peer]') { section='p'; n++; conf+='[Peer]\n'; lines+='peer\n'; continue; }
    let m=match(line,/^(\w+)\s*=\s*(.+)$/);
    if(!m || !section) exit(5);
    let k=lc(m[1]), val=trim(m[2]), field;
    flags[k]=true;
    if(section=='i') {
        if(k=='dns') continue;
        if(k=='address') {
            for(let a in split(val,',')) {
                if(!addr && match(trim(a),/^[0-9.]+(\/\d+)?$/)) addr=split(trim(a),'/')[0];
                lines+='il addresses '+trim(a)+'\n';
            }
            continue;
        }
        field=match(k,/^(j[c]|jmin|jmax|[sh][1-4]|i[1-5])$/)?'awg_'+k:keys[k];
        if(k=='randomtrailers'||k=='disablecookies') val=match(val,/^(on|true|[1-9]\d*)$/i)?'1':'0';
    } else {
        field=peers[k];
        if(k=='endpoint') {
            let ep=match(val,/^([a-zA-Z0-9_.-]+):(\d+)$/) || match(val,/^\[([a-fA-F0-9:]+)\]:(\d+)$/);
            if(!ep || ep[1]!=profile.server) exit(6);
            lines+='p endpoint_host '+ep[1]+'\np endpoint_port '+ep[2]+'\n';
        } else if(k=='allowedips') {
            for(let a in split(val,',')) lines+='pl allowed_ips '+trim(a)+'\n';
        } else if(k=='persistentkeepalive' && lc(val)=='off') continue;
    }
    if(field) lines+=section+' '+field+' '+val+'\n';
    else if(k!='endpoint' && k!='allowedips') exit(7);
    if(k!='mtu') conf+=m[1]+'='+val+'\n';
}
if(!addr || n!=1 || !flags.privatekey || !flags.publickey || !flags.allowedips || !flags.endpoint) exit(8);
lines+='p route_allowed_ips 0\n';
for(let k,v in {addr,conf,lines}) if(fs.writefile(tmp+k,v)!=length(v)) exit(9);
