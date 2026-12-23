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

