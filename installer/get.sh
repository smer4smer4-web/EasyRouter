#!/bin/sh
# The group must be completely received before the shell starts it.
{
 set -eu
 umask 077
 base='@@BASE@@'
 dir=$(mktemp -d /tmp/easy-get.XXXXXX)
 trap 'rm -f "$dir/SHA256SUMS" "$dir/install.sh"; rmdir "$dir"' EXIT
 trap 'exit 1' HUP INT TERM
 cd "$dir"
 wget -O SHA256SUMS "$base/SHA256SUMS?t=$(date +%s)"
 hash=$(awk '$2=="install.sh" {print $1}' SHA256SUMS)
 [ "${#hash}" = 64 ] && echo "$hash" | grep -Eq '^[0-9a-f]+$' || { echo "Invalid EasyRouter manifest" >&2; exit 1; }
 wget -O install.sh "$base/install.sh?v=$hash"
 echo "$hash  install.sh" | sha256sum -c -
 sh ./install.sh "$@"
}
