#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")"
test -f /etc/openwrt_release || { echo "Требуется OpenWrt";exit 1; }
sha256sum -c SHA256SUMS >/dev/null || exit 1
mode=${1:-check}
if command -v apk >/dev/null;then pm=apk;else pm=opkg;fi
have(){ if [ "$pm" = apk ];then apk info -e "$1" >/dev/null 2>&1;else opkg status "$1"|grep -q 'Status: .* installed';fi; }
need=""
for p in python3-light python3-sqlite3 python3-openssl python3-cryptography sqlite3-cli curl coreutils-base64 ucode-mod-digest rpcd-mod-file uhttpd-mod-ubus amneziawg-tools kmod-amneziawg luci-proto-amneziawg;do
 have "$p" || need="$need $p"
done
if [ "$mode" = bootstrap ];then
 test "$(id -u)" = 0
 test -z "$(uci changes)"
 test "$(awk '/MemTotal/{print $2}' /proc/meminfo)" -ge 110000
 test "$(df -k /|awk 'END{print $4}')" -ge 65536
 dnsmasq -v|grep -qw nftset || { echo "Требуется поддержка nftset в dnsmasq";exit 1; }
 test -n "$(ubus call network.interface.lan status|jsonfilter -e '@.l3_device')"
 test -n "$(ip -4 route show default)"
 test -x /sbin/fw4
 if [ -n "$need" ];then
  d=$(mktemp -d /root/er16-base.XXXXXX)
  sysupgrade -b "$d/openwrt.tgz"
  tar tzf "$d/openwrt.tgz" >/dev/null
  echo "Копия OpenWrt $d"
  "$pm" update
  if [ "$pm" = apk ];then apk add $need;else opkg install $need;fi
 fi
 mode=install
elif [ -n "$need" ] && [ "$mode" = check ];then echo "Проверьте пакеты$need";fi
if ! python3 -B -c 'import sqlite3,ssl,tarfile,fcntl,ipaddress,hashlib,secrets,shutil,tempfile;from cryptography.hazmat.primitives.ciphers.aead import AESGCM' 2>/dev/null;then
 ubus call system board|jsonfilter -e '@.model' -e '@.release.version' -e '@.kernel';uname -m;grep MemTotal /proc/meminfo;df -k /
 echo "Не хватает компонентов Python. Проверьте зависимости через sh install.sh check";exit 1
fi
if [ "$#" -gt 0 ];then shift;fi
exec python3 -B manager.py "$mode" "$@"
