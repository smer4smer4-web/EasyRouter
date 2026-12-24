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
