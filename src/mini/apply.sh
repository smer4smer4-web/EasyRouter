#!/bin/sh
set -eu
umask 077
cd /tmp/ermini-work
result=/tmp/ermini-result
nft=/etc/nftables.d/95-ermini.nft
changed=0
put(){
 local temp
 if [ -f "$2" ] && cmp "$1" "$2" >/dev/null 2>&1;then return 0;fi
 temp=$(mktemp "$2.XXXXXX") || return 1
 cp "$1" "$temp" && chmod "$3" "$temp" && mv "$temp" "$2" || { rm -f "$temp";return 1; }
}
restore(){
 put old-network /etc/config/network 600 || return 1
 put old-firewall /etc/config/firewall 600 || return 1
 if [ -f old-rules ];then put old-rules "$nft" 600 || return 1;else rm -f "$nft" || return 1;fi
 /etc/init.d/firewall reload && /etc/init.d/network reload
}
finish(){
 rc=$?
 trap - EXIT INT TERM HUP
 if [ "$rc" = 0 ];then echo ok >"$result"
 elif [ "$changed" = 0 ];then echo conflict >"$result"
 elif restore;then echo reverted >"$result"
 else echo recovery >"$result";exit 1;fi
 cd /
 rm -rf /tmp/ermini-work
 if [ "$rc" = 0 ] && [ "$(cat /etc/ermini-dns 2>/dev/null || true)" = split ];then
  /usr/libexec/ermini-dns check </dev/null >/dev/null 2>&1 &
 fi
 exit "$rc"
}
trap finish EXIT
trap 'exit 1' INT TERM HUP
[ -z "$(uci changes network; uci changes firewall)" ]
cmp old-network /etc/config/network
cmp old-firewall /etc/config/firewall
if [ -f "$nft" ];then cp "$nft" old-rules;fi
if [ -s rules ];then
 ubus call network get_proto_handlers | grep -q '"amneziawg"'
 [ "$(df -k / | awk 'END {print $4}')" -ge 256 ]
fi
changed=1
put firewall /etc/config/firewall 600
if [ -s rules ];then put rules "$nft" 600;else rm -f "$nft";fi
fw4 check
/etc/init.d/firewall reload
put network /etc/config/network 600
/etc/init.d/network reload
if [ -s rules ];then
 for i in 1 2 3 4 5 6 7 8 9 10 11 12;do
  if ip -4 rule show | grep -q 'lookup 198' && ip -4 route show table 198 | grep -q '^default .*dev erawg' && awg show erawg >/dev/null && nft list chain inet fw4 ermini_guard >/dev/null;then
   /etc/init.d/firewall reload
   nft list chain inet fw4 ermini_guard >/dev/null
   exit 0
  fi
  sleep 1
 done
 exit 1
fi
