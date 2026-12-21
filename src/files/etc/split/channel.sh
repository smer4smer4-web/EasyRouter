#!/bin/sh
# Каналы до сервера: awg0 (AmneziaWG) и vless (sing-box).
#   channel.sh set auto|awg|vless   — режим (auto: AmneziaWG, при сбое — VLESS)
#   channel.sh on|off               — включить/выключить обход целиком
#   channel.sh check                — проверка и переключение (cron раз в минуту)
#   channel.sh                      — состояние
D=/etc/split
H=/tmp/split-health

mode()   { cat $D/channel 2>/dev/null || echo auto; }
active() { uci -q get network.split_route.interface || echo awg0; }
is_on()  { uci -q get network.split_rule >/dev/null; }
vless_present() { uci -q get network.vless >/dev/null; }

awg_ok() {
	uci -q get network.awg0 >/dev/null || return 1
	[ "$(uci -q get network.awg0.auto)" = 0 ] && return 1
	now=$(date +%s)
	for t in $(awg show awg0 latest-handshakes 2>/dev/null | awk '{print $2}'); do
		[ "$t" -gt 0 ] 2>/dev/null && [ $((now - t)) -lt 200 ] && return 0
	done
	return 1
}
vless_ok() {
	vless_present && pidof sing-box >/dev/null || return 1
	http_proxy=http://127.0.0.1:2080 wget -q -T 6 -O /dev/null http://cp.cloudflare.com/generate_204 2>/dev/null
}
switch_to() {
	[ "$(active)" = "$1" ] && return 0
	for s in split_route split_dns1 split_dns2; do uci set network.$s.interface="$1"; done
	uci commit network
	/etc/init.d/network reload
	logger -t split "канал переключён на $1"
}
check() {
	a=0; v=0
	awg_ok && a=1
	vless_ok && v=1
	echo "CH_VLESS=$v" > $H
	case "$(mode)" in
		awg)   switch_to awg0 ;;
		vless) vless_present && switch_to vless ;;
		*)     if [ $a = 1 ]; then switch_to awg0; elif [ $v = 1 ]; then switch_to vless; fi ;;
	esac
}

case "$1" in
check) check ;;
set)
	case "$2" in auto|awg|vless) ;; *) echo "режим: auto|awg|vless"; exit 1 ;; esac
	echo "$2" > $D/channel
	check ;;
on)
	uci -q delete network.awg0.auto
	uci set network.split_rule=rule
	uci set network.split_rule.mark='0x100'
	uci set network.split_rule.lookup='100'
	uci set network.split_rule.priority='100'
	uci commit network
	/etc/init.d/network reload
	ifup awg0 2>/dev/null ;;
off)
	uci -q delete network.split_rule
	uci commit network
	/etc/init.d/network reload ;;
vars)
	[ -f $H ] || check >/dev/null 2>&1
	CH_VLESS=0; . $H 2>/dev/null
	echo "CH_MODE=$(mode) CH_ACTIVE=$(active) CH_AWG=$(awg_ok && echo 1 || echo 0) CH_VLESS=$CH_VLESS" \
	     "CH_VLESS_PRESENT=$(vless_present && echo 1 || echo 0) CH_ON=$(is_on && echo 1 || echo 0)" ;;
*)
	echo "Обход:      $(is_on && echo включён || echo выключен)"
	echo "Режим:      $(mode)"
	echo "Активный:   $(active)"
	echo "AmneziaWG:  $(awg_ok && echo работает || echo нет связи)"
	echo "VLESS:      $(vless_ok && echo работает || echo нет связи)" ;;
esac
