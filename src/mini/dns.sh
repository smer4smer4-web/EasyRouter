#!/bin/sh
# EasyRouter Mini DNS
umask 077
pref=/etc/ermini-dns
state=/tmp/ermini-dns-state
lock=/tmp/ermini-dns-lock
mode(){ cat "$pref" 2>/dev/null || echo off; }
note(){ echo "$1" >"$state"; }
restart(){ /etc/init.d/dnsmasq restart; }
clear_dns(){
 for f in /tmp/dnsmasq.cfg*.d/ermini.conf;do
  [ -f "$f" ] && [ ! -L "$f" ] && grep -qx '# EasyRouter Mini DNS' "$f" || continue
  rm -f "$f" && restart || return 1
 done
}
probe(){
 nslookup -type=A -timeout=2 example.com "$1" 2>/dev/null | awk '/^Name:/{n=1} n && /^Address: [1-9][0-9]*\./{ok=1} END{exit !ok}'
}
config(){
 set -- /var/etc/dnsmasq.conf.*
 [ $# = 1 ] && [ -f "$1" ] || return 1
 cfg=$1
 d=$(sed -n 's/^conf-dir=//p' "$cfg")
 echo "$d" | grep -Eq '^/tmp/dnsmasq\.cfg[0-9a-fA-F]+\.d$' && [ -d "$d" ] && [ ! -L "$d" ] || return 1
 file=$d/ermini.conf
 if [ -e "$file" ] || [ -L "$file" ];then
  [ -f "$file" ] && [ ! -L "$file" ] && grep -qx '# EasyRouter Mini DNS' "$file" || return 1
 fi
 [ "$m" != split ] || return 0
 grep -q '^servers-file=' "$cfg" && return 1
 servers=$(sed -n 's/^server=\([^/].*\)$/\1/p' "$cfg")
 if ! grep -qx no-resolv "$cfg";then
  resolv=$(sed -n 's/^resolv-file=//p' "$cfg")
  [ "$resolv" = /tmp/resolv.conf.d/resolv.conf.auto ] || return 1
  servers="$servers $(awk '$1=="nameserver"{print $2}' "$resolv")"
 fi
 set -f
 set -- $servers
 set +f
 [ $# -gt 0 ] && [ $# -le 4 ] || return 1
 for ip do
  echo "$ip" | grep -Eq '^([0-9]{1,3}\.){3}[0-9]{1,3}$' || return 1
  case "$ip" in 127.*|0.*) return 1;; esac
 done
}
healthy(){ for ip in $servers;do probe "$ip" && return 0;done;return 1; }
reserve(){
 dev=$(ubus call network.interface.wan status | jsonfilter -e '@.l3_device')
 echo "$dev" | grep -Eq '^[a-zA-Z0-9_.-]{1,15}$' || return 1
 case "$dev" in erawg|lo) return 1;; esac
 valid=
 for ip in $pool;do
  case " $servers " in *" $ip "*) continue;; esac
  ip -4 route get "$ip" | awk -v d="$dev" '{for(i=1;i<NF;i++)if($i=="dev"&&$(i+1)==d)ok=1}END{exit !ok}' || continue
  probe "$ip" && valid="$valid $ip"
 done
 [ -n "$valid" ] && [ "$(mode)" = "$m" ] || return 1
 tmp=$(mktemp "$d/.ermini.XXXXXX") || return 1
 { echo '# EasyRouter Mini DNS'; for ip in $valid;do echo "server=$ip@$dev";done; } >"$tmp" && mv "$tmp" "$file" || return 1
 dnsmasq --test -C "$cfg" && restart && sleep 1 && probe 127.0.0.1
}
split_dns(){
 config || { note unsupported;return; }
 dev=$(ubus call network.interface.wan status | jsonfilter -e '@.l3_device')
 echo "$dev" | grep -Eq '^[a-zA-Z0-9_.-]{1,15}$' || { note error;return; }
 [ "$dev" != erawg ] && [ "$dev" != lo ] || { note error;return; }
 if [ "$(uci -q get network.erawg.disabled)" != 0 ];then clear_dns;note waiting;return;fi
 endpoint=$(uci -q get network.er_peer.endpoint_host)
 zones=ru/su/xn--p1ai/xn--p1acf
 if echo "$endpoint" | grep -Eq '^([a-zA-Z0-9_-]+\.)+[a-zA-Z][a-zA-Z0-9-]*$';then zones="$zones/$endpoint";fi
 suffix='*a/*b/*c/*d/*e/*f/*g/*h/*i/*j/*k/*l/*m/*n/*o/*p/*q/*r/*s/*t/*u/*v/*w/*x/*y/*z/*0/*1/*2/*3/*4/*5/*6/*7/*8/*9'
 tmp=$(mktemp "$d/.ermini.XXXXXX") || { note error;return; }
 {
  echo '# EasyRouter Mini DNS'
  echo 'fast-dns-retry=650,2500'
  for ip in 77.88.8.8 9.9.9.9;do echo "server=/$zones/$ip@$dev";done
  if [ -e /sys/class/net/erawg ];then
   for ip in 1.1.1.1 8.8.8.8;do echo "server=/$suffix/$ip@erawg";done
  else echo "local=/$suffix/";fi
 } >"$tmp"
 if cmp "$tmp" "$file" >/dev/null 2>&1;then rm -f "$tmp"
 elif ! mv "$tmp" "$file" || ! dnsmasq --test -C "$cfg" || ! restart;then
  clear_dns;note error;return
 fi
 if [ -e /sys/class/net/erawg ];then note split;else note down;fi
}
check(){
 m=$(mode)
 case "$m" in
  split) split_dns;return;;
  quad9) pool='9.9.9.9 149.112.112.112';;
  google) pool='8.8.8.8 8.8.4.4';;
  *) clear_dns && note off;return;;
 esac
 config || { clear_dns;note unsupported;return; }
 if [ -f "$file" ];then
  dev=$(ubus call network.interface.wan status | jsonfilter -e '@.l3_device')
  if [ -z "$dev" ] || ! grep -Fq "@$dev" "$file";then clear_dns;note error;return;fi
  found=
  for ip in $pool;do grep -Fxq "server=$ip@$dev" "$file" && found=1;done
  if [ -z "$found" ];then clear_dns;note error;return;fi
  if healthy && sleep 10 && healthy;then clear_dns && note primary || note error
  else note backup;fi
  return
 fi
 for n in 1 2 3;do
  [ "$(mode)" = "$m" ] || return
  if healthy;then note primary;return;fi
  note checking
  [ "$n" = 3 ] || sleep 10
 done
 if reserve;then note backup;else clear_dns;note error;fi
}
if [ "$1" = split-test ];then m=split;config;exit $?;fi
if [ "$1" = test ];then config;exit $?;fi
mkdir "$lock" 2>/dev/null || exit 1
trap 'rmdir "$lock"' EXIT
trap 'exit 1' INT TERM
case "$1" in
 stop) clear_dns && note off;;
 reset) clear_dns && check || note error;;
 *) check;;
esac
