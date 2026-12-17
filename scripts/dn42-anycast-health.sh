#!/usr/bin/env bash
set -u

VIP4="172.21.114.254/32"
VIP6="fd64:1031:4cf0:ffff::1/128"
IFACE="dn42-anycast"
PASS_THRESH=2
FAIL_THRESH=2
INTERVAL=2

state="unknown"
ok_cnt=0
fail_cnt=0

announce() {
  ip link show "$IFACE" >/dev/null 2>&1 || ip link add "$IFACE" type dummy
  ip link set "$IFACE" up
  ip addr replace "$VIP4" dev "$IFACE"
  ip addr replace "$VIP6" dev "$IFACE" nodad
  echo "[anycast] ANNOUNCED $VIP4 $VIP6 on $IFACE"
}

withdraw() {
  ip addr del "$VIP4" dev "$IFACE" 2>/dev/null || true
  ip addr del "$VIP6" dev "$IFACE" 2>/dev/null || true
  ip link set "$IFACE" down 2>/dev/null || true
  echo "[anycast] WITHDRAWN $VIP4 $VIP6 from $IFACE"
}

trap 'withdraw; exit 0' SIGTERM SIGINT

withdraw
state="withdrawn"

while true; do
  if curl -fsS --max-time 1.5 http://127.0.0.1:80/healthz 2>/dev/null | grep -qx 'ok'; then
    ok_cnt=$((ok_cnt + 1))
    fail_cnt=0
    if [ "$ok_cnt" -ge "$PASS_THRESH" ] && [ "$state" != "announced" ]; then
      announce
      state="announced"
    fi
  else
    fail_cnt=$((fail_cnt + 1))
    ok_cnt=0
    if [ "$fail_cnt" -ge "$FAIL_THRESH" ] && [ "$state" != "withdrawn" ]; then
      withdraw
      state="withdrawn"
    fi
  fi
  sleep "$INTERVAL"
done
