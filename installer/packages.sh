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
