#!/bin/sh
# Какой протокол везёт трафик из LAN:
#   proto.sh                         - текущий: xray | awg | proxy | off
#   proto.sh set xray|awg|proxy|off  - переключить
#   proto.sh xsrv auto|TAG           - сервер Xray (авто или конкретный, см. sub.sh list)
D=/etc/split; CH=$D/channel.sh; F=$D/proto

xray_stop() { /etc/init.d/xray-tp stop >/dev/null 2>&1; /etc/init.d/xray-tp disable >/dev/null 2>&1; return 0; }
get() {
	p=$(cat $F 2>/dev/null)
	case "$p" in xray|awg|proxy|off) echo "$p"; return;; esac
	if /etc/init.d/xray-tp running 2>/dev/null; then echo xray
	elif uci -q get network.split_rule >/dev/null; then
		[ "$(uci -q get network.split_route.interface)" = vless ] && echo proxy || echo awg
	else echo off; fi
}
case "$1" in
""|get) get ;;
set)
	case "$2" in
	xray)  [ -x /etc/init.d/xray-tp ] || { echo "Xray не установлен"; exit 1; }
	       [ -x $CH ] && $CH off >/dev/null 2>&1
	       /etc/init.d/xray-tp enable; /etc/init.d/xray-tp restart >/dev/null 2>&1 ;;
	awg)   [ -x $CH ] || { echo "AmneziaWG не настроен"; exit 1; }
	       xray_stop; $CH set awg >/dev/null 2>&1; $CH on >/dev/null 2>&1 ;;
	proxy) [ -x $CH ] || { echo "Прокси не настроен"; exit 1; }
	       xray_stop; $CH set vless >/dev/null 2>&1; $CH on >/dev/null 2>&1 ;;
	off)   xray_stop; [ -x $CH ] && $CH off >/dev/null 2>&1 ;;
	*)     echo "режим: xray|awg|proxy|off"; exit 1 ;;
	esac
	echo "$2" > $F
	logger -t proto "протокол: $2" ;;
xsrv)
	[ -x /etc/xray-tp/sub.sh ] || { echo "нет sub.sh"; exit 1; }
	/etc/xray-tp/sub.sh select "$2" ;;
*) echo "usage: proto.sh [get|set MODE|xsrv SERVER]"; exit 1 ;;
esac
