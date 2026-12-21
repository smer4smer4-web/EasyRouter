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

