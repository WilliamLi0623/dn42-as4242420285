# DN42 AS4242420285 Multi-Region Backbone

Production-style, multi-region DN42 Autonomous System (`AS4242420285`) spanning Oracle Cloud Infrastructure (San Jose, Tokyo, Osaka) and a Waterloo Homelab Proxmox node — cleanly isolated inside Linux `netns: dn42` with **BIRD 2**, **WireGuard**, **Babel RTT IGP**, **MP-BGP + Extended Next Hop (RFC 8950)**, **RPKI ROA**, **Strict No-Transit**, **BGP Community Traffic Engineering**, **High-Availability Anycast**, and **Prometheus/Grafana Observability**.

---

## Architecture

```mermaid
flowchart LR
    STOR["Sidereal Toronto (AS4242422016)"] -->|eBGP MP-BGP + WG| WAT
    KLA["Kioubit LA (AS4242423914)"] -->|eBGP MP-BGP + WG| SJC
    STYO["Sidereal Tokyo (AS4242422016)"] -->|eBGP MP-BGP + WG| TYO
    KHK["Kioubit HK (AS4242423914)"] -->|eBGP MP-BGP + WG| OSA

    subgraph Backbone["AS4242420285 (netns: dn42, Babel RTT IGP + iBGP Full Mesh)"]
        WAT["wat (Waterloo Homelab)<br/>172.21.114.197/32<br/>fd64:1031:4cf0:5::1/128"] <-->|WG MTU 1280 over Tailscale| SJC["sjc (San Jose OCI)<br/>172.21.114.193/32<br/>fd64:1031:4cf0:1::1/128"]
        SJC <-->|WG over OCI DRG| TYO["tyo (Tokyo OCI)<br/>172.21.114.194/32<br/>fd64:1031:4cf0:2::1/128"]
        SJC <-->|WG over OCI DRG| OSA["osa (Osaka OCI)<br/>172.21.114.195/32<br/>fd64:1031:4cf0:3::1/128"]
        TYO <-->|WG over OCI DRG| OSA
    end
```

### Addressing & PoP Allocation

| PoP | Location | Underlay | Loopback IPv4 | Loopback IPv6 | DN42 Region Community |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `sjc` | San Jose, US | OCI DRG / Public | `172.21.114.193/32` | `fd64:1031:4cf0:1::1/128` | `44` (North America-W) |
| `tyo` | Tokyo, JP | OCI DRG / Public | `172.21.114.194/32` | `fd64:1031:4cf0:2::1/128` | `52` (Asia-E) |
| `osa` | Osaka, JP | OCI DRG / Public | `172.21.114.195/32` | `fd64:1031:4cf0:3::1/128` | `52` (Asia-E) |
| `wat` | Waterloo, CA | Tailscale -> `sjc` | `172.21.114.197/32` | `fd64:1031:4cf0:5::1/128` | `42` (North America-E) |
| **Anycast VIP** | All healthy PoPs | `dn42-anycast` | `172.21.114.254/32` | `fd64:1031:4cf0:ffff::1/128` | Babel closest-RTT |

- **DN42 Allocations**: `AS4242420285`, `172.21.114.192/26`, `fd64:1031:4cf0::/48`.

---

## Key Engineering Features

1. **Strict `netns: dn42` Isolation**
   - Every WireGuard interface, BIRD 2 daemon (`bird-dn42.service`), Anycast HTTP server (`dn42-anycast-http.service`), and health controller (`dn42-anycast-health.service`) runs inside `NetworkNamespacePath=/var/run/netns/dn42`.
   - Zero DN42 routes ever touch the host routing table (`ip route` on host stays untouched, avoiding overlaps with Docker/homelab subnets).
   - Host `bird.service` stays disabled/inactive.

2. **Dynamic IGP (Babel RTT) + Full-Mesh iBGP**
   - WireGuard tunnels inside `netns: dn42` carry only IPv6 link-local addresses (`fe80::/64`); Babel handles both IPv4 (RFC 9229 IPv4-via-IPv6 next-hop) and IPv6 loopback reachability with measured RTT metrics.
   - Multi-hop iBGP runs between all PoP IPv6 loopbacks with `extended next hop on`.

3. **RPKI ROA + Strict No-Transit + BGP Community TE**
   - `dn42-roa-update.timer` atomically refreshes ROA4 and ROA6 tables every 15 minutes from `dn42.burble.com`.
   - `template bgp dnpeers` drops invalid prefixes, AS paths > 64, and non-`ROA_VALID` routes.
   - **Strict No-Transit**: eBGP export filters accept ONLY `is_self_net() && source = RTS_STATIC` (annotated with DN42 region, bandwidth `(64511, 25)`, and WireGuard PFS `(64511, 34)` communities) and reject all third-party routes.
   - **Latency-Aware TE**: `dn42_apply_te_localpref()` adjusts `bgp_local_pref` (`120`/`110`/`100`/`90`) from standard DN42 latency communities `(64511, 1..9)`.

4. **High-Availability Dual-Stack Anycast + Looking Glass**
   - `dn42-anycast-server.py` binds `[::]:80` (`IPV6_V6ONLY=0`) serving `/`, `/json`, `/healthz`, and read-only Looking Glass `/lg`.
   - `dn42-anycast-health.sh` polls `http://127.0.0.1:80/healthz` every 2s; on 2 consecutive failures (or `/run/dn42-anycast/drain`), it removes the VIPs from `dn42-anycast`, triggering automatic Babel failover across regions.
   - Live drills verified:
     - Single-PoP drain (`tyo` -> `osa` in ~9 ms)
     - Dual-PoP drain (`tyo` + `osa` -> `sjc` across the Pacific at ~101–108 ms)
     - Automatic recovery when drain marker is removed.

5. **Prometheus & Grafana Observability**
   - `dn42-metrics-export.py` writes Prometheus textfile metrics to `/var/lib/prometheus/node-exporter/dn42.prom` every 15s (reusing existing `prometheus-node-exporter :9100`, scraped by VictoriaMetrics).
   - Ready-to-import 8-panel dashboard in [monitoring/grafana-dn42-dashboard.json](monitoring/grafana-dn42-dashboard.json) (BGP session health across all 4 eBGP + 12 iBGP links, Anycast VIP state, WG handshake age, Babel RTT, global v4/v6 prefix count, RPKI ROA entries, and No-Transit export audit).

---

## Repository Layout

```text
.
├── bird/
│   ├── bird.conf.template        # BIRD 2.17 config (Babel RTT, iBGP, ROA, No-Transit, TE)
│   └── peer.conf.template        # External eBGP peer snippet
├── monitoring/
│   └── grafana-dn42-dashboard.json
├── scripts/
│   ├── dn42-anycast-health.sh    # 2s health loop + automatic VIP announce/withdraw
│   ├── dn42-anycast-server.py    # Dual-stack HTTP + read-only /lg
│   ├── dn42-metrics-export.py    # Prometheus textfile exporter for BIRD/Babel/WG/Anycast
│   ├── dn42-netns-up.sh          # Idempotent netns & WireGuard setup
│   └── dn42-roa-update.sh        # Atomic ROA4/ROA6 downloader + BIRD reload
├── systemd/
│   ├── bird-dn42.service
│   ├── dn42-anycast-health.service
│   ├── dn42-anycast-http.service
│   ├── dn42-metrics.service
│   ├── dn42-netns.service
│   ├── dn42-roa-update.service
│   └── dn42-roa-update.timer
├── .gitignore
├── inventory.example.json        # Sanitized example topology (replace placeholders locally)
└── LICENSE
```

---

## Quickstart (Per PoP)

1. Install packages on Debian 13+:
   ```bash
   apt-get update && apt-get install -y bird2 wireguard-tools iproute2 curl ca-certificates python3
   systemctl disable --now bird
   ```
2. Copy `scripts/*` to `/usr/local/sbin/` and `/usr/local/bin/`, and `systemd/*` to `/etc/systemd/system/`.
3. Create local secrets/configs (never committed — excluded by `.gitignore`):
   - `/etc/dn42/wireguard/private.key` (`wg genkey`), `wg-*.conf` (`chmod 600`)
   - `/etc/dn42/node.env` (`DN42_LO_V4`, `DN42_LO_V6`, `DN42_LL_V6`)
   - `/etc/dn42/anycast.env` (`POP_CODE`, `POP_REGION`, `NODE_LO_V4`, `NODE_LO_V6`)
   - `/etc/bird/dn42/bird.conf` rendered from `bird/bird.conf.template`
4. Fetch initial ROA tables and enable services:
   ```bash
   /usr/local/sbin/dn42-roa-update.sh
   systemctl daemon-reload
   systemctl enable --now dn42-netns.service dn42-roa-update.timer bird-dn42.service \
     dn42-anycast-http.service dn42-anycast-health.service dn42-metrics.service
   ```
5. Graceful node drain / recovery:
   ```bash
   touch /run/dn42-anycast/drain   # Withdraws Anycast VIPs within ~4s
   rm -f /run/dn42-anycast/drain   # Re-announces VIPs within ~4s
   ```

---

## Security & Public Repository Policy

This repository contains **only** infrastructure templates, automation scripts, systemd units, and sanitized RFC 5737 / placeholder examples (`inventory.example.json`). Private keys, WireGuard tunnel configs, SSH credentials, and real underlay/Tailscale/public endpoint IPs are excluded via `.gitignore`.
