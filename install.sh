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
# Values from ubus are data, never shell input or arbitrary URL components.
platform(){
 [ "$distribution" = OpenWrt ] || die "Требуется OpenWrt"
 printf '%s\n' "$release" | grep -Eq '^[0-9]{2,3}\.[0-9]+(\.[0-9]+)?(-[A-Za-z0-9._-]+)?$' || die "Нужна числовая версия OpenWrt 25+"
 [ "${release%%.*}" -ge 25 ] || die "Нужна OpenWrt 25 или новее"
 printf '%s\n' "$target" | grep -Eq '^[a-zA-Z0-9_][a-zA-Z0-9_-]*/[a-zA-Z0-9_][a-zA-Z0-9_-]*$' || die "Неизвестный target/subtarget"
 case "$release$target" in *[!A-Za-z0-9_./-]*) die "Некорректное имя платформы";; esac
}
resources(){
 [ "$ram" -ge 112640 ] || die "Для полной панели нужно 110 МиБ видимой ОЗУ. Доступен отдельный режим compact"
 [ "$space" -ge 24576 ] || die "Для полной панели нужно 24 МиБ. Проверьте compact или extroot"
 if [ "$ram" -lt 235520 ] || [ "$space" -lt 98304 ];then tier=Lite;else tier=Standard;fi
 echo "Профиль $tier. Раздел данных: $space КиБ свободно."
}
known_start(){
 grep -Eq 'URL=/?cgi-bin/luci/|URL=/easy/' "$1" && return 0
 # Legacy Full landing page also links directly to the LuCI overview.
 [ "$edition" = full ] && [ -f /etc/easyui/origin16 ] &&
  grep -Eq '<meta http-equiv="refresh" content="0;[[:space:]]*[Uu][Rr][Ll]=/easy/"[[:space:]]*/?>' "$1"
}
webcheck(){
 [ "$(uci -q get uhttpd.main.home || echo /www)" = /www ] || die "Нестандартный корень uHTTPd"
 [ -x /www/cgi-bin/luci ] && [ -d /usr/share/luci/menu.d ] || die "Нужна LuCI с поддержкой menu.d"
 [ -f /www/index.html ] && [ ! -L /www/index.html ] && known_start /www/index.html || die "Нестандартная стартовая страница сохранена. Проверьте /www/index.html"
 [ ! -L /www/easy ] && [ ! -L /www/easy/index.html ] || die "Ссылка вместо каталога панели"
 for path in /usr/share/luci/menu.d/easyrouter-universal.json /www/luci-static/resources/view/easyrouter-universal.js;do
  [ ! -L "$path" ] && { [ ! -e "$path" ] || grep -q EasyRouter "$path"; } || die "Занято $path"
 done
}
checklan(){
 printf '%s\n' "$lan" | grep -Eq '^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,14}$' || die "Нет активного устройства LAN"
 [ -n "$(ip -4 -o addr show dev "$lan")" ] || die "Требуется IPv4 на LAN"
 [ -n "$(ip -4 route show default)" ] || die "Нет маршрута IPv4"
}


platform
echo "CPU $(uname -m), ядро $(uname -r)"
[ "$(id -u)" = 0 ] || die "Нужен root"

free_k(){ df -k "$1" |awk 'END {print $4}'; }
ram=$(awk '/^MemTotal:/{print $2}' /proc/meminfo)
space=$(free_k /)
echo "ОЗУ $((ram/1024)) МиБ. Свободно на разделе данных (/): $((space/1024)) МиБ"
# All sizes in KiB. Preserve existing editions, including on nearly full devices.
choose(){
 edition=full
 reason='полная панель'
 if [ "$action" = rollback ];then
  case "${2:-}" in
   /root/easy-mini.*) edition=mini;;
   /root/easy-compact.*) edition=compact;;
  esac
  reason='откат'; return
 fi
 case "$action" in
  mini|mini-check) edition=mini;reason='ручной выбор';return;;
  compact) edition=compact;reason='ручной выбор, без VPN';return;;
 esac
 if [ -f /etc/easyui/origin16 ];then reason='обновление полной версии';return;fi
 if [ -f /usr/share/rpcd/ucode/ermini ];then edition=mini;reason='обновление Mini';return;fi
 if grep -q 'EasyRouter Compact' /www/easy/index.html 2>/dev/null;then edition=compact;reason='обновление Compact без VPN';return;fi
 [ "$space" -ge 1024 ] || die "Свободно меньше 1 МиБ. Установка невозможна"
 if [ "$space" -ge 65536 ] && [ "$ram" -ge 112640 ];then
  if [ "$ram" -ge 235520 ] && [ "$space" -ge 98304 ];then reason='полная версия, профиль Standard'
  else reason='полная версия, экономный профиль Lite';fi
  return
 fi
 if [ "$ram" -ge 55296 ];then
  if [ "$space" -ge 3072 ];then edition=mini;reason='AmneziaWG на ucode';return;fi
  ready=1
  for pkg in kmod-amneziawg amneziawg-tools ucode-mod-fs ucode-mod-uci rpcd-mod-ucode uhttpd-mod-ubus;do
   apk info -e "$pkg" >/dev/null 2>&1 || ready=0
  done
  if [ "$ready" = 1 ];then edition=mini;reason='пакеты Mini уже установлены';return;fi
 fi
 edition=compact
 reason='мало ресурсов, только просмотр состояния без VPN'
}

choose
echo "EasyRouter: $edition ($reason)"
[ "$action" != plan ] || exit 0
[ "$(free_k /tmp)" -gt 8192 ] || die "В /tmp нужно 8 МиБ"
work=$(mktemp -d /tmp/easy25.XXXXXX)
clean(){ case "$work" in /tmp/easy25.??????) rm -rf "$work";; esac; }
trap clean EXIT
trap 'exit 1' INT TERM
case "$edition" in
 full) expected=b374f01d2b328b7fe1dc4547c9cce64ef49124c3b7e72a1c2d7092095cd007ef;;
 mini) expected=717d4f6d330046fe520eec1389f6d9b171dd5217437618ad5a9808003519b373;;
 compact) expected=d895095ac0007696cfd5121dc185d3d68a83def7d74857dee04071b17b349c20;;
 *) die "Неизвестный пакет";;
esac
cd "$work"
wget -O app.tgz "https://raw.githubusercontent.com/smer4smer4-web/EasyRouter/main/release/$edition.tgz?v=$expected" || die "Не удалось получить пакет с GitHub"
echo "$expected  app.tgz" | sha256sum -c - || die "Ошибка SHA-256. Повторите с актуальным install.sh"
tar xzf app.tgz
cd EasyRouter
sha256sum -c SHA256SUMS >/dev/null || die "Контрольные суммы не совпали"
# Included by build_cudy.py. All package choices are made on the target.
has(){ apk info -e "$1" >/dev/null 2>&1; }
nft_ok(){ dnsmasq -v 2>/dev/null |grep -Eq '(^|[[:space:]])nftset([[:space:]]|$)'; }
full_ok(){ has dnsmasq-full && nft_ok; }
awg_ready(){
 required="kmod-amneziawg amneziawg-tools"; [ "${mini_mode:-0}" = 1 ] || required="$required luci-proto-amneziawg"
 for pkg in $required;do has "$pkg" || return 1;done
 command -v awg >/dev/null && [ -f /lib/netifd/proto/amneziawg.sh ]
}
check_awg(){
 awg_ready && awg --version >/dev/null 2>&1 || return 1
 [ -d /sys/module/amneziawg ] || modprobe amneziawg || return 1
 [ -d /sys/module/amneziawg ]
}
verify_packages(){
 full_ok && pidof dnsmasq >/dev/null || die "dnsmasq-full не запущен или нет поддержки nftset"
 awg_ready && [ -d /sys/module/amneziawg ] && awg --version >/dev/null 2>&1 || die "AmneziaWG не готов"
 echo "AmneziaWG и dnsmasq-full с nftset работают"
}
safe_plan(){
 awk -v allow="$2" '/Purging |Removing |Downgrading / {if (allow=="" || $0 !~ ("(Purging|Removing) " allow " ")) bad=1} END{exit bad}' "$1"
}
feed=''
awg_apk(){
 if [ -n "$feed" ];then
  apk --keys-dir "$work/keys" --repository "$feed" "$@"
 else apk "$@";fi
}
plan_awg(){
 awg_ready && return 0
 if has luci-app-amneziawg;then die "Обнаружена конфликтующая luci-app-amneziawg. Пакеты не удалялись";fi
 awgp='kmod-amneziawg amneziawg-tools luci-proto-amneziawg'
 [ "${mini_mode:-0}" != 1 ] || awgp="kmod-amneziawg amneziawg-tools"
 if ! apk add --simulate $awgp >"$work/awg.plan" 2>&1;then
  echo "$release" |grep -Eq '^[0-9]+[.][0-9]+[.][0-9]+$' || die "Для $release требуется подписанный источник AmneziaWG под это ядро"
  echo "Поиск для $target, $(uname -m)"
  mkdir -p "$work/keys"
  cp -L /etc/apk/keys/* "$work/keys/"
  cp awg-openwrt-feed.pem "$work/keys/awg-openwrt-feed.pem"
  feed="https://2grey.github.io/awg-openwrt/$release/$target/packages.adb"
  echo "Проверяю подписанный источник $feed для ядра $(uname -r)"
  awg_apk update || die "Не удалось получить подписанный индекс AmneziaWG"
  awg_apk add --simulate $awgp >"$work/awg.plan" 2>&1 || { cat "$work/awg.plan";die "Нет совместимого комплекта AmneziaWG для $release / $(uname -r)"; }
 fi
 safe_plan "$work/awg.plan" "" || die "Установка AmneziaWG требует удаления других пакетов"
 cat "$work/awg.plan"
}
prepare_dns(){
 full_ok && return 0
 if has dnsmasq-full;then die "Установленная сборка dnsmasq-full не поддерживает nftset";fi
 old=''
 for pkg in dnsmasq dnsmasq-dhcpv6;do if has "$pkg";then old=$pkg;break;fi;done
 [ -n "$old" ] || die "Нестандартная DNS-служба. Автоматическая замена остановлена"
 /etc/init.d/dnsmasq enabled && pidof dnsmasq >/dev/null || die "dnsmasq был отключён. Проверьте конфигурацию DNS"
 [ -f /etc/config/dhcp ] || die "Отсутствует конфигурация DHCP"
 cp -p /etc/config/dhcp "$save/dhcp"
 if [ -f /etc/dnsmasq.conf ];then cp -p /etc/dnsmasq.conf "$save/dnsmasq.conf";fi
 echo "$old" >"$save/old-dns"
 # Trust the signed repository index and its package hashes, never a loose APK.
 cache="$save/fallback"
 mkdir -p "$cache"
 apk --cache-dir "$cache" update || die "Нет подписанного индекса DNS"
 apk --cache-dir "$cache" cache download --upgrade "$old" || die "Не удалось подготовить откат DNS"
 set -- "$cache/$old-"*.apk
 [ -s "$1" ] || die "Нет резервного пакета DNS в кэше"
 apk --cache-dir "$cache" cache download dnsmasq-full || die "Не удалось загрузить dnsmasq-full и зависимости"
 apk --cache-dir "$cache" --no-network add --simulate dnsmasq-full >"$work/dns.plan" 2>&1 || { cat "$work/dns.plan";die "apk не может безопасно заменить dnsmasq"; }
 safe_plan "$work/dns.plan" "$old" || die "План затрагивает посторонние пакеты"
 cat "$work/dns.plan"
}
restore_conf(){
 cp -p "$save/dhcp" /etc/config/dhcp || return 1
 if [ -f "$save/dnsmasq.conf" ];then cp -p "$save/dnsmasq.conf" /etc/dnsmasq.conf || return 1;fi
 /etc/init.d/dnsmasq enable && /etc/init.d/dnsmasq restart || return 1
 sleep 3
 pidof dnsmasq >/dev/null || return 1
 if [ "$resolve" = yes ];then
  nslookup downloads.openwrt.org 127.0.0.1 >/dev/null 2>&1 || { sleep 3;nslookup downloads.openwrt.org 127.0.0.1 >/dev/null 2>&1; } || return 1
 fi
}
rollback_dns(){
 echo "Восстанавливаю DNS из $save"
 if has dnsmasq-full || ! has "$old";then
  if has dnsmasq-full;then
   apk --cache-dir "$cache" --no-network del --simulate dnsmasq-full >"$work/remove.plan" 2>&1 || return 1
   safe_plan "$work/remove.plan" dnsmasq-full || return 1
   apk --cache-dir "$cache" --no-network del dnsmasq-full || return 1
  fi
  apk --cache-dir "$cache" --no-network add "$old" || return 1
 fi
 restore_conf
}
install_dns(){
 full_ok && return 0
 resolve=no
 if nslookup downloads.openwrt.org 127.0.0.1 >/dev/null 2>&1;then resolve=yes;fi
 echo "Устанавливаю dnsmasq-full с предварительной загрузкой пакетов"
 dns_pending=1
 if apk --cache-dir "$cache" --no-network --cache-predownload add dnsmasq-full && full_ok && restore_conf;then
  dns_pending=0;echo "DNS и DHCP проверены";return 0
 fi
 die "Ошибка при замене DNS"
}
finish(){
 rc=$?
 trap - EXIT INT TERM HUP
 if [ "${dns_pending:-0}" = 1 ];then
  if rollback_dns;then echo "Прежний вариант DNS восстановлен";else echo "Откат DNS не завершён. Копии в $save" >&2;fi
  rc=1
 fi
 clean
 exit "$rc"
}
install_all(){
 trap finish EXIT
 trap 'exit 1' INT TERM HUP
 if [ -n "$need" ] || ! awg_ready || ! full_ok;then
  apk update || die "Обновление индексов пакетов завершилось ошибкой"
 fi
 plan_awg
 prepare_dns
 if [ -n "$need" ];then
  apk add --simulate $need >"$work/base.plan" || die "Не удалось подобрать зависимости"
  safe_plan "$work/base.plan" "" || die "Установка зависимостей потребует удаления других пакетов"
  apk add $need || die "Ошибка установки зависимостей"
  case " $need " in *" rpcd-mod-file "*|*" rpcd-mod-iwinfo "*) /etc/init.d/rpcd restart;;esac
  case " $need " in *" uhttpd-mod-ubus "*) /etc/init.d/uhttpd restart;;esac
  sleep 2
 fi
 if ! awg_ready;then
  awg_apk add --simulate $awgp >"$work/awg.plan" && safe_plan "$work/awg.plan" "" || die "Не удалось подтвердить совместимость AmneziaWG"
  awg_apk add $awgp || die "Ошибка установки AmneziaWG"
 fi
 check_awg || die "Не загрузился AmneziaWG. Проверьте соответствие ядру $(uname -r)"
 [ "$(free_k /)" -ge 24576 ] || die "Недостаточно места для панели"
 install_dns
 verify_packages
 sh install.sh install
 verify_packages
 if ! ubus call network get_proto_handlers 2>/dev/null |grep -q amneziawg;then
  echo "Регистрация AmneziaWG. Сеть роутера кратковременно перезапустится."
  /etc/init.d/network restart
  for i in 1 2 3 4 5 6 7 8 9 10;do
   if ubus call network get_proto_handlers 2>/dev/null |grep -q amneziawg && ip -4 route show default |grep -q default;then return 0;fi
   sleep 2
  done
  die "Панель установлена. Проверьте регистрацию AmneziaWG и маршрут WAN."
 fi
}

compact_paths='www/index.html www/easy/index.html usr/share/luci/menu.d/easyrouter-universal.json www/luci-static/resources/view/easyrouter-universal.js'
restore_small(){
 for f in $compact_paths;do
  [ -f "$small/$f" ] || [ -f "$small/$f.absent" ] || return 1
 done
 for f in $compact_paths;do
  if [ -f "$small/$f" ];then cp -p "$small/$f" "/$f" || return 1
  elif [ -f "$small/$f.absent" ];then rm -f "/$f" || return 1
  else return 1;fi
 done
 if [ -f "$small/no-easy" ];then rmdir /www/easy 2>/dev/null || :;fi
}
compact(){
 [ ! -e /etc/easyui/origin16 ] && [ ! -e /usr/libexec/easyui ] || die "Уже установлена полная панель"
 [ ! -e /www/easy ] || grep -q 'EasyRouter Compact' /www/easy/index.html || die "Каталог /www/easy уже используется"
 [ "$space" -ge 1024 ] || die "Нужно 1 МиБ свободного места"
 command -v uhttpd >/dev/null && ubus list session | grep -q session || die "Нужны uHTTPd и rpcd"
 [ -f /usr/lib/uhttpd_ubus.so ] || apk info -e uhttpd-mod-ubus >/dev/null || die "Установите uhttpd-mod-ubus"
 small=$(mktemp -d /root/easy-compact.XXXXXX)
 [ -d /www/easy ] || touch "$small/no-easy"
 for f in $compact_paths;do
  mkdir -p "$small/${f%/*}"
  if [ -f "/$f" ];then cp -p "/$f" "$small/$f";else touch "$small/$f.absent";fi
 done
 echo "Копия веб-файлов $small"
 trap 'restore_small; clean' EXIT
 sed 's@URL=/\{0,1\}cgi-bin/luci/@URL=/easy/@g;s@href="/\{0,1\}cgi-bin/luci/"@href="/easy/"@g;s@LuCI - Lua Configuration Interface@EasyRouter@g' /www/index.html >"$work/index.html"
 for f in $compact_paths;do
  src="extras/${f##*/}"
  case "$f" in www/index.html) src="$work/index.html";; www/easy/index.html) src=extras/compact.html;; esac
  (umask 022; mkdir -p "/${f%/*}")
  tmp=$(mktemp "/$f.new.XXXXXX")
  cp "$src" "$tmp"; chmod 644 "$tmp"; mv "$tmp" "/$f"
 done
 grep -q 'URL=/easy/' /www/index.html && grep -q 'EasyRouter Compact' /www/easy/index.html || die "Проверка Compact не прошла"
 trap clean EXIT
 echo "EasyRouter Compact установлен. Для отката — rollback $small"
}


# EasyRouter Mini. The installer uses only stock ucode and AWG dependencies.
mini_files='www/index.html www/easy/index.html usr/share/luci/menu.d/easyrouter-universal.json www/luci-static/resources/view/easyrouter-universal.js usr/share/rpcd/ucode/ermini usr/share/rpcd/acl.d/ermini.json usr/libexec/ermini-apply usr/libexec/ermini-dns usr/share/ermini/ru.nft'
cronfile=/etc/crontabs/root
job='* * * * * ubus call ermini tick >/dev/null 2>&1 # EasyRouterMini'
mini_cron(){
 [ ! -L "$cronfile" ] || return 1
 if [ "$1" = add ];then
  grep -qF "$job" "$cronfile" 2>/dev/null && return 0
  [ -f "$cronfile" ] || touch "$cronfile" || return 1
  printf '\n%s\n' "$job" >>"$cronfile" || return 1
 else
  [ -f "$cronfile" ] || return 0
  sed -i '/# EasyRouterMini$/d' "$cronfile" || return 1
 fi
 /etc/init.d/cron restart
}
mini_verify(){
 check_awg || die "AmneziaWG недоступен"
 grep -q 'EasyRouter Mini' /www/easy/index.html && grep -q 'URL=/easy/' /www/index.html || die "Проверьте главную страницу"
 [ -x /usr/libexec/ermini-dns ] && [ -x /usr/libexec/ermini-apply ] && [ -s /usr/share/ermini/ru.nft ] || die "Нет компонентов Mini"
 ubus call ermini status | jsonfilter -e '@.ok' | grep -q true || die "Не отвечает ermini"
 ubus call network get_proto_handlers | grep -q '"amneziawg"' || die "Протокол AWG не зарегистрирован"
 fw4 check >/dev/null || die "Проверьте firewall4"
 echo "EasyRouter Mini, rpcd, AWG и firewall4 OK"
}
mini_restore(){
 for f in $mini_files;do
  [ "$f" = usr/libexec/ermini-dns ] && continue
  [ -f "$save/$f" ] || [ -f "$save/$f.absent" ] || return 1
 done
 if [ -x /usr/libexec/ermini-dns ] && grep -q '^# EasyRouter Mini DNS' /usr/libexec/ermini-dns;then
  /usr/libexec/ermini-dns stop || return 1
  if [ ! -f "$save/usr/libexec/ermini-dns" ];then rm -f /etc/ermini-dns /tmp/ermini-dns-state /usr/libexec/ermini-dns;fi
 fi
 for f in $mini_files;do
  if [ -f "$save/$f" ];then cp -p "$save/$f" "/$f" || return 1
  elif [ -f "$save/$f.absent" ];then rm -f "/$f" || return 1;fi
 done
 if [ -f "$save/no-easy" ];then rmdir /www/easy 2>/dev/null || :;fi
 if [ -f "$save/remove-cron" ];then mini_cron del || return 1;fi
 /etc/init.d/rpcd restart
}
mini_finish(){
 rc=$?
 trap - EXIT INT TERM HUP
 if [ "$rc" != 0 ];then
  echo "Ошибка установки Mini. Возвращаю файлы из $save"
  mini_restore || echo "Проверьте резервные файлы в $save"
 fi
 clean
 exit "$rc"
}
mini_install(){
 webcheck
 [ -x /etc/init.d/cron ] && /etc/init.d/cron enabled && [ -d /etc/crontabs ] || die "Включите cron для проверки серверов"
 [ ! -e /etc/easyui/origin16 ] && [ ! -e /usr/libexec/easyui ] || die "Обнаружена полная версия. Переход на Mini поверх неё отключён"
 [ ! -e /tmp/ermini-work ] || die "Дождитесь окончания настройки Mini"
 [ -z "$(uci changes)" ] || die "Сохраните изменения LuCI"
 for x in ucode ubus nft fw4 ip cmp apk uhttpd rpcd;do command -v "$x" >/dev/null || die "Нужен $x";done
 [ "$ram" -ge 55296 ] || die "Mini требует минимум 54 МиБ доступной системе ОЗУ"
 [ "$space" -ge 1024 ] || die "Для Mini нужен 1 МиБ свободной флеш-памяти"
 lan=$(ubus call network.interface.lan status | jsonfilter -e '@.l3_device')
 checklan
 fw4 check >/dev/null || die "Проверьте firewall4"
 [ -d /etc/nftables.d ] || die "Нет каталога nftables.d"
 uci -q show firewall | grep -q "\.name='lan'$" || die "Нужна стандартная зона lan"
 if [ "$(uci -q get firewall.@defaults[0].flow_offloading || true)" = 1 ];then die "Отключите ускорение потока в LuCI для разделения трафика";fi
 [ ! -e /tmp/ermini-dns-lock ] || die "Дождитесь окончания проверки DNS"
 if [ -e /usr/libexec/ermini-dns ];then
  grep -q '^# EasyRouter Mini DNS' /usr/libexec/ermini-dns || die "Занято /usr/libexec/ermini-dns"
 else [ ! -e /etc/ermini-dns ] || die "Занято /etc/ermini-dns";fi
 existing=0
 if [ -e /usr/share/rpcd/ucode/ermini ] && grep -q 'EasyRouter Mini' /www/easy/index.html;then existing=1;fi
 if [ "$existing" = 0 ];then
  for f in /www/easy /usr/share/rpcd/ucode/ermini /usr/share/rpcd/acl.d/ermini.json /usr/libexec/ermini-apply /usr/share/ermini /etc/nftables.d/95-ermini.nft;do
   [ ! -e "$f" ] || die "Занято $f"
  done
  for n in network.erawg network.er_peer network.er_route network.er_rule firewall.er_zone firewall.er_fwd;do
   if uci -q get "$n" >/dev/null;then die "Занято $n";fi
  done
  if uci -q show firewall | grep -q "\.name='ervpn'$";then die "Зона ervpn занята";fi
  [ -z "$(ip -4 route show table 198 2>/dev/null || true)" ] || die "Таблица 198 занята"
  if ip -4 rule show |grep -Eq '(^10198:|lookup 198|fwmark 0x400000)';then die "Конфликт правил маршрутизации";fi
  if ubus list ermini | grep -q ermini;then die "Занято имя ermini";fi
  if uci -q show network | grep -Eq "[.](table|lookup)='198'|[.]priority='10198'|=amneziawg_erawg$";then die "Конфликт настроек маршрутизации";fi
 fi
 for f in $mini_files;do [ ! -L "/$f" ] || die "Ссылка вместо файла $f";done
 need=''
 for pkg in ucode-mod-fs ucode-mod-uci rpcd-mod-ucode uhttpd-mod-ubus;do has "$pkg" || need="$need $pkg";done
 if ! awg_ready || [ -n "$need" ];then
  [ "$space" -ge 3072 ] || die "Для установки зависимостей нужно 3 МиБ свободной флеш-памяти. Можно встроить AWG в образ OpenWrt"
  echo "Проверяю пакеты Mini для $release / $target"
  apk update || die "Нет индекса apk"
  plan_awg
  if ! awg_ready;then need="$need $awgp";fi
  awg_apk add --simulate $need >"$work/mini.plan" || die "Нет совместимых пакетов Mini"
  safe_plan "$work/mini.plan" "" || die "План затрагивает другие пакеты"
  cat "$work/mini.plan"
 fi
 if [ "$action" = check ] || [ "$action" = mini-check ];then echo "Проверка Mini пройдена. Установка не запускалась.";exit 0;fi
 save=$(mktemp -d /root/easy-mini.XXXXXX)
 echo "Backup $save"
 grep -qF "$job" "$cronfile" 2>/dev/null || touch "$save/remove-cron"
 [ -d /www/easy ] || touch "$save/no-easy"
 for f in $mini_files;do
  mkdir -p "$save/${f%/*}"
  if [ -f "/$f" ];then cp -p "/$f" "$save/$f";else touch "$save/$f.absent";fi
 done
 if [ -n "$need" ];then
  awg_apk --cache-predownload add $need || die "Ошибка установки зависимостей Mini"
  case " $need " in *" uhttpd-mod-ubus "*) /etc/init.d/uhttpd restart;;esac
 fi
 check_awg || die "Не загрузился AmneziaWG"
 [ "$(free_k /)" -ge 1024 ] || die "После установки пакетов осталось меньше 1 МиБ"
 if ! ubus call network get_proto_handlers |grep -q '"amneziawg"';then
  echo "Регистрация AmneziaWG. Возможен краткий перерыв связи."
  /etc/init.d/network restart
  sleep 4
 fi
 sed 's@URL=/\{0,1\}cgi-bin/luci/@URL=/easy/@g;s@href="/\{0,1\}cgi-bin/luci/"@href="/easy/"@g;s@LuCI - Lua Configuration Interface@EasyRouter@g' /www/index.html >"$work/index.html"
 sh -n mini/apply.sh
 sh -n mini/dns.sh
 ucode mini/ermini.uc >/dev/null
 trap mini_finish EXIT
 trap 'exit 1' INT TERM HUP
 for f in $mini_files;do
  mode=644
  case "$f" in
   www/index.html) src="$work/index.html";;
   www/easy/index.html) src=mini/mini.html;;
   */ucode/ermini) src=mini/ermini.uc;;
   */acl.d/ermini.json) src=mini/acl.json;;
   */ermini-dns) src=mini/dns.sh;mode=755;;
   */ermini-apply) src=mini/apply.sh;mode=755;;
   */ru.nft) src=mini/ru.nft;;
   *) src="extras/${f##*/}";;
  esac
  (umask 022; mkdir -p "/${f%/*}")
  tmp=$(mktemp "/$f.new.XXXXXX")
  cp "$src" "$tmp"; chmod "$mode" "$tmp"; mv "$tmp" "/$f"
 done
 /etc/init.d/rpcd restart
 sleep 2
 mini_cron add
 mini_verify
 echo "Готово. Откройте адрес роутера, затем VPN и выберите .conf."
}
mini_mode=0
case "$action" in
 rollback)
 case "${2:-}" in
  /root/easy-mini.??????)
   save=$2
   printf '%s\n' "$save" | grep -Eq '^/root/easy-mini[.][a-zA-Z0-9]{6}$' && [ ! -L "$save" ] && [ -d "$save" ] || die "Неверная копия"
   [ ! -e /tmp/ermini-work ] && [ ! -e /etc/easyui/origin16 ] || die "Проверьте состояние панели"
   if uci -q get network.erawg >/dev/null;then die "Сначала выключите VPN и удалите все профили Mini";fi
   mini_restore || die "Ошибка отката Mini"
   echo "Веб-файлы и служба восстановлены";exit 0;;
 esac;;
esac
if [ "$edition" = mini ];then
 mini_mode=1
 echo "Выбран EasyRouter Mini (ucode, AmneziaWG, без Python)"
 if [ "$action" = verify ];then mini_verify;else mini_install;fi
 exit 0
fi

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
