#!/bin/sh
DIR=/etc/split
NFT=/etc/nftables.d/90-split.nft
T=/tmp/split-ru
log() { logger -t split "$*"; echo "$*"; }

wget -qO $T.raw https://raw.githubusercontent.com/ipverse/rir-ip/master/country/ru/ipv4-aggregated.txt \
 || wget -qO $T.raw https://www.ipdeny.com/ipblocks/data/aggregated/ru-aggregated.zone \
 || { log "не скачался список RU, оставляю старый"; exit 1; }

grep -E '^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+/[0-9]+' $T.raw > $T.lst
[ "$(wc -l < $T.lst)" -gt 1000 ] || { log "список RU подозрительно короткий, пропускаю"; exit 1; }
grep -E '^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+(/[0-9]+)?' $DIR/direct-ips.txt >> $T.lst 2>/dev/null

[ -f $NFT ] && cp $NFT $T.old
{
cat <<'NFTEOF'
set split_local {
  type ipv4_addr; flags interval;
  elements = { 0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16,
               172.16.0.0/12, 192.168.0.0/16, 224.0.0.0/3 }
}
set split_vpn_dom { type ipv4_addr; flags interval; }
set split_direct_dom { type ipv4_addr; flags interval; }
set split_ru {
  type ipv4_addr; flags interval; auto-merge;
  elements = {
NFTEOF
awk 'NR>1{printf ",\n"} {printf "    %s",$1} END{print ""}' $T.lst
cat <<'NFTEOF'
  }
}
chain split_mark {
  type filter hook prerouting priority mangle + 1; policy accept;
  iifname != "br-lan" return
  ip daddr @split_local return
  ip daddr @split_vpn_dom meta mark set 0x100 return
  ip daddr @split_direct_dom return
  ip daddr @split_ru return
  meta mark set 0x100
}
NFTEOF
} > $NFT
if [ -f /etc/easyui/center17.json ]; then
  python3 -B /usr/libexec/er16/center.py regen || { cp "$T.old" "$NFT"; exit 1; }
fi

# домены -> наборы nft через dnsmasq
for kind in vpn direct; do
  uci -q delete dhcp.split_$kind
  doms=$(grep -vE '^\s*(#|$)' $DIR/$kind-domains.txt 2>/dev/null)
  if [ -n "$doms" ]; then
    uci set dhcp.split_$kind=ipset
    uci add_list dhcp.split_$kind.name="split_${kind}_dom"
    for d in $doms; do uci add_list dhcp.split_$kind.domain="$d"; done
  fi
done
uci commit dhcp

if fw4 check >/dev/null 2>&1 && service firewall restart >/dev/null 2>&1 \
   && nft list set inet fw4 split_ru >/dev/null 2>&1; then
  service dnsmasq restart
  log "OK: $(wc -l < $T.lst) подсетей напрямую"
else
  log "ошибка фаервола, откатываю"
  if [ -f $T.old ]; then mv $T.old $NFT; else rm -f $NFT; fi
  service firewall restart
  exit 1
fi
