#!/bin/sh
# EasyRouter Universal for OpenWrt 25+
set -eu
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
die(){ printf 'Остановка. %s\n' "$*" >&2; exit 1; }
action=${1:-install}
case "$action" in plan|check|install|verify|rollback|compact|mini|mini-check) ;; *) die "Режимы check, install, verify, rollback, compact, mini, mini-check";; esac
[ -r /etc/openwrt_release ] || die "Требуется OpenWrt"
info=$(ubus call system board)
getval(){ printf '%s\n' "$info"|jsonfilter -e "$1"; }
board=$(getval '@.board_name')
model=$(getval '@.model')
release=$(getval '@.release.version')
target=$(getval '@.release.target')
printf '%s | %s | OpenWrt %s | %s\n' "$model" "$board" "$release" "$target"
distribution=$(getval '@.release.distribution')
# INCLUDE DETECT
platform
echo "CPU $(uname -m), ядро $(uname -r)"
[ "$(id -u)" = 0 ] || die "Нужен root"

free_k(){ df -k "$1" |awk 'END {print $4}'; }
ram=$(awk '/^MemTotal:/{print $2}' /proc/meminfo)
space=$(free_k /)
echo "ОЗУ $((ram/1024)) МиБ. Свободно на разделе данных (/): $((space/1024)) МиБ"
# INCLUDE SELECT
choose
echo "EasyRouter: $edition ($reason)"
[ "$action" != plan ] || exit 0
[ "$(free_k /tmp)" -gt 8192 ] || die "В /tmp нужно 8 МиБ"
work=$(mktemp -d /tmp/easy25.XXXXXX)
clean(){ case "$work" in /tmp/easy25.??????) rm -rf "$work";; esac; }
trap clean EXIT
trap 'exit 1' INT TERM
# INCLUDE FETCH
tar xzf app.tgz
cd EasyRouter
sha256sum -c SHA256SUMS >/dev/null || die "Контрольные суммы не совпали"
# INCLUDE PACKAGES
# INCLUDE COMPACT
# INCLUDE MINI
if [ "$action" = rollback ];then
 printf '%s\n' "${2:-}" | grep -Eq '^/root/(er16-[a-zA-Z0-9_-]{8}/?|easy-compact[.][a-zA-Z0-9]{6})$' || die "Некорректный путь Backup"
 case "${2:-}" in
  /root/easy-compact.??????) [ ! -e /etc/easyui/origin16 ] || die "Установлена полная панель"; [ ! -e /usr/share/rpcd/ucode/ermini ] || die "Установлен Mini"; small=$2; [ -d "$small" ] && [ ! -L "$small" ] || die "Не найдена копия"; restore_small;echo "Веб-файлы восстановлены";exit 0;;
  /root/er16-????????|/root/er16-????????/) ;;
  *) die "Укажите путь Backup";;
 esac
fi
if [ "$action" = verify ] && grep -q 'EasyRouter Compact' /www/easy/index.html 2>/dev/null;then
 grep -q 'URL=/easy/' /www/index.html && test -s /usr/share/luci/menu.d/easyrouter-universal.json && test -s /www/luci-static/resources/view/easyrouter-universal.js || die "Compact повреждён"
 echo "Файлы Compact OK";exit 0
fi
if [ "$action" = rollback ];then
 [ -n "${2:-}" ] || die "Укажите путь к установочной копии /root/er16-..."
 sh install.sh rollback "$2";exit 0
fi
if [ "$action" = verify ];then verify_packages;sh install.sh verify;exit 0;fi
webcheck
if [ "$edition" = compact ];then
 if [ "$action" = check ];then echo "Compact: только состояние, без VPN";exit 0;fi
 compact;exit 0
fi
resources
command -v apk >/dev/null || die "Для полной установки требуется apk"
echo "Архитектура apk: $(apk --print-arch)"
[ -w /www ] && [ -w /etc ] || die "Файловая система недоступна для записи"
[ -z "$(uci changes)" ] || die "Сохраните изменения LuCI"
lan=$(ubus call network.interface.lan status | jsonfilter -e '@.l3_device')
checklan
echo "Устройство LAN: $lan"
if [ -e /etc/easyui/origin16 ];then
 [ -f /usr/libexec/er16/hardware.json ] || die "Неизвестная версия EasyRouter"
 [ "$(jsonfilter -i /usr/libexec/er16/hardware.json -e '@.lan')" = "$lan" ] || die "Изменился LAN. Требуется миграция правил"
fi
uci -q get network.wan >/dev/null || die "Нет интерфейса wan"
[ -n "$(ip -4 route show default)" ] || die "Нет IPv4 маршрута в интернет"
for x in fw4 nft uhttpd dnsmasq rpcd sysupgrade ucode;do command -v "$x" >/dev/null || die "Отсутствует $x";done
fw4 check >/dev/null || die "Проверьте firewall4"
if [ ! -f /etc/easyui/origin16 ];then
 for x in /www/easy /usr/libexec/easyui /usr/libexec/er16 /usr/libexec/awg11 /etc/easyui /etc/easy /etc/split /etc/xray-tp /etc/init.d/xray-tp /etc/nftables.d/90-split.nft /etc/nftables.d/91-split-ips.nft /etc/nftables.d/92-easy-dev.nft /etc/nftables.d/93-easy17.nft;do
  [ ! -e "$x" ] || die "Конфликт с $x"
 done
 for n in network.awg0 network.split_rule network.split_route network.split_dns1 network.split_dns2 firewall.split_zone firewall.split_fwd dhcp.split_direct dhcp.split_vpn;do
  if uci -q get "$n" >/dev/null;then die "Занято $n";fi
 done
 [ -z "$(ip route show table 100 2>/dev/null || true)" ] || die "Таблица 100 занята"
 if ip rule |grep -q 'lookup 100$';then die "Таблица 100 занята";fi
fi
need=''
for p in python3-light python3-sqlite3 python3-openssl python3-cryptography python3-urllib sqlite3-cli curl ca-bundle ucode-mod-digest ucode-mod-fs rpcd-mod-file uhttpd-mod-ubus; do
 if ! apk info -e "$p" >/dev/null 2>&1;then need="$need $p";fi
done
if uci -q show wireless | grep -q '=wifi-device';then
 command -v iwinfo >/dev/null || need="$need iwinfo"
 ubus list iwinfo |grep -q iwinfo || need="$need rpcd-mod-iwinfo"
fi
for p in flock;do command -v "$p" >/dev/null || need="$need $p";done
command -v base64 >/dev/null || need="$need coreutils-base64"
if ! awg_ready;then echo "Подберу AmneziaWG для $release, $target, ядро $(uname -r)";fi
if ! full_ok;then echo "Требуется установка dnsmasq-full с nftset";fi
if [ -n "$need" ] || ! awg_ready || ! full_ok;then
 echo "Подготовка зависимостей $need"
 [ "$space" -ge 65536 ] || die "Для зависимостей нужно 64 МиБ свободного места"
else
 [ "$space" -ge 24576 ] || die "Недостаточно свободного места"
fi
if [ "$action" = check ];then
 echo "Локальные проверки пройдены. Совместимость пакетов проверяется во время установки."
 exit 0
fi
save=$(mktemp -d /root/easy25-backup.XXXXXX)
sysupgrade -b "$save/openwrt.tgz"
tar tzf "$save/openwrt.tgz" >/dev/null
apk info >"$save/packages.txt"
cp -p /etc/apk/world "$save/world"
echo "Резервная копия OpenWrt $save/openwrt.tgz"
install_all
echo "Готово. Адрес панели — /easy/ на этом роутере. Пароль тот же, что в LuCI."
exit 0
