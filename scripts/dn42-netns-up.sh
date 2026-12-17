#!/usr/bin/env bash
set -euo pipefail
source /etc/dn42/node.env

ip netns list | awk '{print $1}' | grep -qx dn42 || ip netns add dn42
ip -n dn42 link set lo up

ip netns exec dn42 sysctl -qw net.ipv4.ip_forward=1
ip netns exec dn42 sysctl -qw net.ipv6.conf.all.forwarding=1
ip netns exec dn42 sysctl -qw net.ipv4.conf.all.rp_filter=0
ip netns exec dn42 sysctl -qw net.ipv4.conf.default.rp_filter=0
ip netns exec dn42 sysctl -qw net.ipv6.conf.all.accept_ra=0
ip netns exec dn42 sysctl -qw net.ipv6.conf.default.accept_ra=0

ip -n dn42 link del dn42-lo 2>/dev/null || true
ip -n dn42 link add dn42-lo type dummy
ip -n dn42 addr add "${DN42_LO_V4}" dev dn42-lo
ip -n dn42 addr add "${DN42_LO_V6}" dev dn42-lo nodad
ip -n dn42 link set dn42-lo up
ip -n dn42 link show dn42-anycast >/dev/null 2>&1 || ip -n dn42 link add dn42-anycast type dummy

for conf in /etc/dn42/wireguard/wg-*.conf; do
  [ -e "$conf" ] || continue
  ifname=$(basename "$conf" .conf)
  ip link del "$ifname" 2>/dev/null || true
  ip -n dn42 link del "$ifname" 2>/dev/null || true
  ip link add "$ifname" type wireguard
  wg setconf "$ifname" "$conf"
  ip link set "$ifname" netns dn42
  mtu="${DN42_WG_DEFAULT_MTU:-1420}"
  if [ -n "${DN42_WG_1280_IFACE:-}" ] && [ "$ifname" = "$DN42_WG_1280_IFACE" ]; then
    mtu=1280
  fi
  ip -n dn42 link set "$ifname" mtu "$mtu"
  ip netns exec dn42 sysctl -qw "net.ipv4.conf.${ifname}.rp_filter=0"
  ip netns exec dn42 sysctl -qw "net.ipv6.conf.${ifname}.accept_ra=0"
  ip -n dn42 addr add "${DN42_LL_V6}" dev "$ifname" nodad
  ip -n dn42 link set "$ifname" up
done

for pscript in /etc/dn42/peers.d/*.sh; do
  [ -x "$pscript" ] && "$pscript"
done
exit 0
