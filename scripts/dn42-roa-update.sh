#!/usr/bin/env bash
set -euo pipefail
mkdir -p /etc/bird/dn42
TMP4=/etc/bird/dn42/roa_dn42.conf.tmp
TMP6=/etc/bird/dn42/roa_dn42_v6.conf.tmp
curl -fsSL --max-time 30 https://dn42.burble.com/roa/dn42_roa_bird2_4.conf -o "$TMP4"
curl -fsSL --max-time 30 https://dn42.burble.com/roa/dn42_roa_bird2_6.conf -o "$TMP6"
grep -q '^route ' "$TMP4"
grep -q '^route ' "$TMP6"
chown bird:bird "$TMP4" "$TMP6"
chmod 644 "$TMP4" "$TMP6"
mv -f "$TMP4" /etc/bird/dn42/roa_dn42.conf
mv -f "$TMP6" /etc/bird/dn42/roa_dn42_v6.conf
if [ -S /run/bird-dn42/bird.ctl ]; then
  /usr/sbin/birdc -s /run/bird-dn42/bird.ctl configure >/dev/null || true
fi
