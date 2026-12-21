#!/bin/sh
# Менеджер подписок Xray для роутера.
#   sub.sh add ССЫЛКА     - добавить: https://…, happ://crypt…, happ://add/…, v2raytun://…, vless://… (сам всё распознаёт)
#   sub.sh add-file ФАЙЛ  - то же, текст из файла (можно несколько ссылок vless://, trojan:// построчно)
#   sub.sh del ID         - удалить подписку
#   sub.sh update [ID]    - скачать заново (все или одну)
#   sub.sh build          - собрать config.json из сохранённых серверов
#   sub.sh select TAG|auto - выбрать сервер (auto = самый быстрый)
#   sub.sh probe          - проверить пинг всех серверов -> /tmp/xray-probe.list
#   sub.sh list           - JSON для веб-интерфейса
D=${XD:-/etc/xray-tp}
SUBS=$D/subs.list      # id|url|user-agent
SRV=$D/servers.txt     # id<TAB>n<TAB>ссылка
MAP=$D/servers.map     # tag<TAB>port<TAB>id<TAB>тип<TAB>сеть<TAB>адрес<TAB>имя(urlenc)
SEL=$D/server
CFG=$D/config.json
PROBE=/tmp/xray-probe.list
UAS="v2rayN/7.0 Happ/2.0"
export XRAY_LOCATION_ASSET=${XRAY_LOCATION_ASSET:-/usr/share/xray}
[ -f $XRAY_LOCATION_ASSET/geosite.dat ] || XRAY_LOCATION_ASSET=/usr/share/v2ray

log() { logger -t xray-sub "$*"; echo "$*" >&2; }
hwid() {
	[ -s $D/hwid ] || { m=$(cat /sys/class/net/br-lan/address 2>/dev/null | tr -d ':'); echo "router-${m:-ax80}" > $D/hwid; }
	cat $D/hwid
}

# скачать и раскодировать: $1=url $2=user-agent $3=файл результата
fetch() {
	h=$(hwid); out=$3; rm -f $out $out.raw
	for via in proxy direct; do
		if [ $via = proxy ]; then pidof xray >/dev/null || continue; px="--socks5-hostname 127.0.0.1:10810"; else px=""; fi
		curl -s -m 25 $px -A "$2" -H "x-hwid: $h" -H "x-device-os: Linux" -H "x-ver-os: OpenWrt" \
			-H "x-device-model: Router" -o $out.raw "$1" 2>/dev/null && [ -s $out.raw ] && break
	done
	[ -s $out.raw ] || return 1
	if grep -q '://' $out.raw || head -c 1 $out.raw | grep -q '[[{]'; then cp $out.raw $out
	else tr -d ' \r\n\t' < $out.raw | tr '_-' '/+' | awk '{n=length($0)%4; if(n==2)$0=$0"=="; else if(n==3)$0=$0"="; print}' \
		| base64 -d > $out 2>/dev/null
	fi
	rm -f $out.raw
	# Happ отдаёт готовые конфиги Xray в JSON - превращаем их в ссылки
	if ! grep -qE '^(vless|trojan)://' $out && head -c 1 $out | grep -q '[[{]' && command -v hpwnr >/dev/null; then
		( cd /tmp && hpwnr $out uri >/dev/null 2>&1 )
		[ -s ${out%.txt}_uri.txt ] && mv ${out%.txt}_uri.txt $out
	fi
	# только поддерживаемые ссылки, без заглушек 0.0.0.0
	grep -E '^(vless|trojan)://' $out | grep -v '@0\.0\.0\.0:' | tr -d '\r' > $out.ok
	mv $out.ok $out
	[ -s $out ]
}

# ссылка провайдера -> адрес подписки (happ://, v2raytun://, incy:// и обёртки расшифровывает hpwnr)
resolve() {
	in=$(echo "$1" | tr -d ' \r\t' | head -n1)
	case "$in" in
	happ://*|v2raytun://*|incy://*|https://*happ%3A*|https://*happ://*|https://*v2raytun*)
		command -v hpwnr >/dev/null || { echo "Для ссылок happ:// нужен hpwnr - перезапустите setup-xray.sh" >&2; return 1; }
		r=$(hpwnr "$in" 2>/dev/null | grep -Eo '(https?|vless|trojan)://[^[:space:]]+' | head -n1)
		[ -n "$r" ] || { echo "Не удалось расшифровать ссылку" >&2; return 1; }
		echo "$r" ;;
	http://*|https://*) echo "$in" ;;
	*) echo "Это не похоже на ссылку подписки" >&2; return 1 ;;
	esac
}

# обновить одну подписку: $1=id $2=url $3=ua (пусто = подобрать)
update_one() {
	f=/tmp/xsub-$1.txt; ua="$3"
	if [ -n "$ua" ] && fetch "$2" "$ua" $f; then :
	else
		ok=0; for u in $UAS; do fetch "$2" "$u" $f && { ua=$u; ok=1; break; }; done
		[ $ok = 1 ] || { log "подписка $1: не удалось скачать"; return 1; }
	fi
	grep -v "^$1	" $SRV 2>/dev/null > $SRV.t
	awk -v id="$1" '{print id "\t" NR "\t" $0}' $f >> $SRV.t
	mv $SRV.t $SRV
	awk -F'|' -v id="$1" -v ua="$ua" 'BEGIN{OFS="|"} $1==id{$3=ua} {print}' $SUBS > $SUBS.t && mv $SUBS.t $SUBS
	log "подписка $1: $(wc -l < $f) серверов"
	rm -f $f
}

# ---------- сборка конфига ----------
build() {
	[ -s $SRV ] || { log "нет серверов"; return 1; }
	sel=$(cat $SEL 2>/dev/null); [ -n "$sel" ] || sel=auto
	for attempt in 1 2; do
		awk -F'\t' -v noextra=$((attempt - 1)) -v map=$MAP.t -v obf=/tmp/xb-out -v inf=/tmp/xb-in -v ruf=/tmp/xb-rules '
		function hexv(c) { return index("0123456789abcdef", tolower(c)) - 1 }
		function pdec(s,   o, i, c, v) {   # %XX -> символ (только ASCII, остальное оставляем)
			o = ""
			for (i = 1; i <= length(s); i++) {
				c = substr(s, i, 1)
				if (c == "%" && i + 2 <= length(s)) {
					v = hexv(substr(s, i+1, 1)) * 16 + hexv(substr(s, i+2, 1))
					if (v >= 32 && v < 127) { o = o sprintf("%c", v); i += 2; continue }
				}
				if (c == "+" ) c = " "
				o = o c
			}
			return o
		}
		function js(s) { gsub(/\\/, "\\\\", s); gsub(/"/, "\\\"", s); return "\"" s "\"" }
		function alpn(s,   a, n, i, o) { n = split(s, a, ","); o = ""; for (i = 1; i <= n; i++) o = o (i > 1 ? "," : "") js(a[i]); return "[" o "]" }
		BEGIN { k = 0; frag = 0 }
		{
			sid = $1; n = $2; link = $3
			scheme = link; sub(/:\/\/.*/, "", scheme)
			rest = substr(link, length(scheme) + 4)
			name = ""; if (index(rest, "#")) { name = substr(rest, index(rest, "#") + 1); rest = substr(rest, 1, index(rest, "#") - 1) }
			q = ""; if (index(rest, "?")) { q = substr(rest, index(rest, "?") + 1); rest = substr(rest, 1, index(rest, "?") - 1) }
			sub(/\/$/, "", rest)
			at = 0; for (i = length(rest); i > 0; i--) if (substr(rest, i, 1) == "@") { at = i; break }
			if (!at) next
			user = pdec(substr(rest, 1, at - 1)); hp = substr(rest, at + 1)
			port = hp; sub(/.*:/, "", port); host = substr(hp, 1, length(hp) - length(port) - 1)
			gsub(/^\[|\]$/, "", host)
			if (port !~ /^[0-9]+$/ || host == "" || user == "") next
			delete P; m = split(q, kv, "&")
			for (i = 1; i <= m; i++) { e = index(kv[i], "="); if (e) P[substr(kv[i], 1, e - 1)] = pdec(substr(kv[i], e + 1)) }
			net = ("type" in P && P["type"] != "") ? P["type"] : "tcp"
			if (net == "raw") net = "tcp"
			if (net !~ /^(tcp|ws|xhttp|grpc|httpupgrade)$/) next
			sec = ("security" in P) ? P["security"] : (scheme == "trojan" ? "tls" : "none")
			sni = ("sni" in P && P["sni"] != "") ? P["sni"] : (("host" in P && P["host"] != "") ? P["host"] : host)
			fp = ("fp" in P && P["fp"] != "") ? P["fp"] : "chrome"
			k++; tag = (index(toupper(name), "%F0%9F%87%B7%F0%9F%87%BA") ? "x-" : "p-") sid "-" n; pport = 11000 + k   # x- = российский, не для авто
			ss = "{\"network\":" js(net) ",\"security\":" js(sec)
			if (sec == "tls") {
				ss = ss ",\"tlsSettings\":{\"serverName\":" js(sni) ",\"fingerprint\":" js(fp)
				if ("alpn" in P && P["alpn"] != "") ss = ss ",\"alpn\":" alpn(P["alpn"])
				if (P["allowInsecure"] == "1" || P["insecure"] == "1") ss = ss ",\"allowInsecure\":true"
				ss = ss "}"
			} else if (sec == "reality") {
				if (!("pbk" in P)) { k--; next }
				ss = ss ",\"realitySettings\":{\"serverName\":" js(sni) ",\"fingerprint\":" js(fp) ",\"publicKey\":" js(P["pbk"]) \
				     ",\"shortId\":" js(P["sid"]) ",\"spiderX\":" js(("spx" in P) ? P["spx"] : "/") "}"
			}
			path = ("path" in P && P["path"] != "") ? P["path"] : "/"
			hh = ("host" in P) ? P["host"] : ""
			if (net == "ws") ss = ss ",\"wsSettings\":{\"path\":" js(path) (hh != "" ? ",\"host\":" js(hh) : "") "}"
			if (net == "httpupgrade") ss = ss ",\"httpupgradeSettings\":{\"path\":" js(path) (hh != "" ? ",\"host\":" js(hh) : "") "}"
			if (net == "grpc") ss = ss ",\"grpcSettings\":{\"serviceName\":" js(P["serviceName"]) "}"
			if (net == "xhttp") {
				ss = ss ",\"xhttpSettings\":{\"path\":" js(path) ",\"mode\":" js(("mode" in P && P["mode"] != "") ? P["mode"] : "auto")
				if (hh != "") ss = ss ",\"host\":" js(hh)
				if (!noextra && ("extra" in P) && substr(P["extra"], 1, 1) == "{") ss = ss ",\"extra\":" P["extra"]
				ss = ss "}"
			}
			if (("fm" in P) && index(P["fm"], "fragment")) { ss = ss ",\"sockopt\":{\"dialerProxy\":\"frag\"}"; frag = 1 }
			ss = ss "}"
			if (scheme == "vless") {
				flow = ("flow" in P) ? P["flow"] : ""
				ob = "{\"tag\":" js(tag) ",\"protocol\":\"vless\",\"settings\":{\"vnext\":[{\"address\":" js(host) ",\"port\":" port \
				     ",\"users\":[{\"id\":" js(user) ",\"encryption\":\"none\"" (flow != "" ? ",\"flow\":" js(flow) : "") "}]}]},\"streamSettings\":" ss "}"
			} else {
				ob = "{\"tag\":" js(tag) ",\"protocol\":\"trojan\",\"settings\":{\"servers\":[{\"address\":" js(host) ",\"port\":" port \
				     ",\"password\":" js(user) "}]},\"streamSettings\":" ss "}"
			}
			print "    " ob "," > obf
			print "    {\"tag\":\"in-" tag "\",\"listen\":\"127.0.0.1\",\"port\":" pport ",\"protocol\":\"socks\",\"settings\":{\"udp\":false}}," > inf
			print "      {\"inboundTag\":[\"in-" tag "\"],\"outboundTag\":" js(tag) "}," > ruf
			print tag "\t" pport "\t" sid "\t" scheme "\t" net (sec == "reality" ? "+reality" : sec == "tls" ? "+tls" : "") "\t" host "\t" name > map
		}
		END {
			if (frag) print "    {\"tag\":\"frag\",\"protocol\":\"freedom\",\"settings\":{\"fragment\":{\"packets\":\"tlshello\",\"length\":\"10-20\",\"interval\":\"10-20\"}}}," > obf
			if (!k) exit 1
		}' $SRV || { log "в подписках нет поддерживаемых серверов"; rm -f /tmp/xb-* $MAP.t; return 1; }

		# выбранный сервер должен существовать
		if [ "$sel" != auto ] && ! grep -q "^$sel	" $MAP.t; then sel=auto; fi
		if [ "$sel" = auto ]; then final='{ "ruleTag": "final", "network": "tcp,udp", "balancerTag": "auto" }'
		else final="{ \"ruleTag\": \"final\", \"network\": \"tcp,udp\", \"outboundTag\": \"$sel\" }"; fi

		{
		cat <<'EOF'
{
  "log": { "loglevel": "warning", "access": "/tmp/xray-access.log" },
  "inbounds": [
    { "tag": "probe-auto", "listen": "127.0.0.1", "port": 10810, "protocol": "socks", "settings": { "udp": false } },
EOF
		cat /tmp/xb-in
		cat <<'EOF'
    {
      "tag": "tproxy-in", "listen": "0.0.0.0", "port": 12345, "protocol": "dokodemo-door",
      "settings": { "network": "tcp,udp", "followRedirect": true },
      "streamSettings": { "sockopt": { "tproxy": "tproxy" } },
      "sniffing": { "enabled": true, "destOverride": ["http", "tls", "quic"], "routeOnly": false }
    }
  ],
  "outbounds": [
EOF
		cat /tmp/xb-out
		cat <<'EOF'
    { "tag": "direct", "protocol": "freedom" },
    { "tag": "block", "protocol": "blackhole" }
  ],
  "observatory": { "subjectSelector": ["p-"], "probeURL": "https://cp.cloudflare.com/generate_204", "probeInterval": "2m", "enableConcurrency": true },
  "routing": {
    "domainStrategy": "IPIfNonMatch",
    "balancers": [ { "tag": "auto", "selector": ["p-"], "strategy": { "type": "leastPing" } } ],
    "rules": [
      { "inboundTag": ["probe-auto"], "balancerTag": "auto" },
EOF
		cat /tmp/xb-rules
		cat <<EOF
      { "ip": ["geoip:private"], "outboundTag": "direct" },
      { "domain": ["geosite:category-ru", "regexp:\\\\.ru\$", "regexp:\\\\.su\$", "regexp:\\\\.xn--p1ai\$"], "outboundTag": "direct" },
      { "ip": ["geoip:ru"], "outboundTag": "direct" },
      $final
    ]
  }
}
EOF
		} > $D/config.new.json
		rm -f /tmp/xb-*
		if xray run -test -c $D/config.new.json >/tmp/xb-test 2>&1; then
			mv $D/config.new.json $CFG; mv $MAP.t $MAP; echo "$sel" > $SEL
			[ $attempt = 2 ] && log "собрано без доп. параметров xhttp (extra)"
			log "конфиг собран: $(wc -l < $MAP) серверов"
			return 0
		fi
		log "проверка конфига не прошла (попытка $attempt): $(grep -m1 -e 'Failed' -e 'failed' /tmp/xb-test | sed 's/.*\] //' | cut -c1-200)"
	done
	rm -f $D/config.new.json $MAP.t
	return 1
}

restart_if_running() { /etc/init.d/xray-tp running 2>/dev/null && /etc/init.d/xray-tp restart >/dev/null 2>&1; return 0; }

probe() {
	pidof xray >/dev/null || { : > $PROBE; return 0; }
	T=/tmp/xprobe.d; rm -rf $T; mkdir -p $T; i=0
	while IFS='	' read -r tag port rest; do
		( r=$(curl -s -o /dev/null -m 7 -w '%{http_code} %{time_total}' --socks5-hostname 127.0.0.1:$port https://cp.cloudflare.com/generate_204 2>/dev/null)
		  case "$r" in 204\ *) ms=$(echo "$r" | awk '{printf "%d", $2*1000}');; *) ms=-1;; esac
		  echo "$tag $ms" > $T/$tag ) &
		i=$((i + 1)); [ $((i % 12)) = 0 ] && wait
	done < $MAP
	wait
	cat $T/* 2>/dev/null > $PROBE.t; mv $PROBE.t $PROBE; date +%s > $PROBE.ts
	rm -rf $T
}

list() {
	printf '{"ok":true,"sel":"%s","probe_ts":%s,"subs":[' "$(cat $SEL 2>/dev/null || echo auto)" "$(cat $PROBE.ts 2>/dev/null || echo 0)"
	awk -F'|' '{ u=$2; if(u=="manual") u="Свои ссылки"; sub(/^https?:\/\//,"",u); sub(/\/.*/,"",u); gsub(/"/,"",u)
	  printf "%s{\"id\":\"%s\",\"host\":\"%s\",\"ua\":\"%s\"}", (NR>1?",":""), $1, u, $3 }' $SUBS 2>/dev/null
	printf '],"servers":['
	awk -F'\t' 'FILENAME==ARGV[1] { split($0, a, " "); ms[a[1]] = a[2]; next }
	  { n = $7; gsub(/["\\]/, "", n); h = $6; gsub(/["\\]/, "", h)
	    printf "%s{\"tag\":\"%s\",\"sub\":\"%s\",\"type\":\"%s\",\"net\":\"%s\",\"host\":\"%s\",\"name\":\"%s\",\"ms\":%s}", \
	      (c++ ? "," : ""), $1, $3, $4, $5, h, n, ($1 in ms) ? ms[$1] : -2 }' $PROBE $MAP 2>/dev/null
	printf ']}\n'
}

mkdir -p $D; touch $SUBS $PROBE
case "$1" in
add|add-file)
	if [ "$1" = add-file ]; then txt=$(cat "$2" 2>/dev/null); else txt="$2"; fi
	n=1; while grep -q "^s$n|" $SUBS; do n=$((n + 1)); done
	cp $SRV $SRV.bak 2>/dev/null || : > $SRV.bak
	links=$(printf '%s\n' "$txt" | tr -d '\r' | grep -E '^(vless|trojan)://' | grep -v '@0\.0\.0\.0:')
	if [ -n "$links" ]; then
		# свои ссылки - отдельной группой без обновления
		echo "s$n|manual|" >> $SUBS
		printf '%s\n' "$links" | awk -v id="s$n" '{print id "\t" NR "\t" $0}' >> $SRV
		if build; then restart_if_running; echo "s$n"
		else sed -i "/^s$n|/d" $SUBS; mv $SRV.bak $SRV; echo "Xray не принял эти ссылки"; exit 1; fi
		exit 0
	fi
	url=$(resolve "$txt") || exit 1
	echo "$url" | grep -Eq '^https?://[^[:space:]|"]+$' || { echo "Внутри ссылки нет адреса подписки"; exit 1; }
	grep -q "|$url|" $SUBS && { echo "Эта подписка уже добавлена"; exit 1; }
	echo "s$n|$url|" >> $SUBS
	if update_one s$n "$url" "" && build; then restart_if_running; echo "s$n"
	else
		sed -i "/^s$n|/d" $SUBS; mv $SRV.bak $SRV
		echo "Не удалось добавить: подписка не скачалась или Xray не принял её серверы"; exit 1
	fi ;;
del)
	grep -q "^$2|" $SUBS || { echo "Нет такой подписки"; exit 1; }
	sed -i "/^$2|/d" $SUBS; grep -v "^$2	" $SRV > $SRV.t; mv $SRV.t $SRV
	if [ -s $SRV ]; then build && restart_if_running; else : > $MAP; fi ;;
update)
	ok=0; cp $SRV $SRV.bak 2>/dev/null || : > $SRV.bak
	while IFS='|' read -r id url ua; do
		[ -z "$2" ] || [ "$2" = "$id" ] || continue
		[ "$url" = manual ] && { ok=1; continue; }
		update_one "$id" "$url" "$ua" && ok=1
	done < $SUBS
	[ $ok = 1 ] || exit 1
	if build; then restart_if_running
	else log "новые серверы не подошли - возвращаю прежние"; mv $SRV.bak $SRV; build; exit 1; fi ;;
build) build && restart_if_running ;;
select)
	[ "$2" = auto ] || grep -q "^$2	" $MAP || { echo "Нет такого сервера"; exit 1; }
	echo "$2" > $SEL
	if [ "$2" = auto ]; then r='{ "ruleTag": "final", "network": "tcp,udp", "balancerTag": "auto" }'
	else r="{ \"ruleTag\": \"final\", \"network\": \"tcp,udp\", \"outboundTag\": \"$2\" }"; fi
	sed -i "s#^\( *\){ \"ruleTag\": \"final\".*#\1$r#" $CFG
	restart_if_running ;;
probe) probe ;;
list) list ;;
*) sed -n '2,9p' $0; exit 1 ;;
esac
