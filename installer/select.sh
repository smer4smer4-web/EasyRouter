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
