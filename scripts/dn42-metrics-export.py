#!/usr/bin/env python3
import os
import re
import subprocess
import time

POP = os.environ.get("POP_CODE", "unknown")
BIRD_CTL = "/run/bird-dn42/bird.ctl"
OUT_DIR = "/var/lib/prometheus/node-exporter"
OUT_FILE = os.path.join(OUT_DIR, "dn42.prom")
TMP_FILE = os.path.join(OUT_DIR, "dn42.prom.tmp")
INTERVAL = 15


def run(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        return r.stdout
    except Exception:
        return ""


def collect():
    lines = []
    proto_out = run(["/usr/sbin/birdc", "-r", "-s", BIRD_CTL, "show", "protocols", "all"])
    cur_proto = None
    cur_type = None
    cur_afi = None

    bgp_up, bgp_imp, bgp_exp = [], [], []
    for raw in proto_out.splitlines():
        if raw and not raw[0].isspace():
            parts = raw.split()
            if len(parts) >= 5 and parts[1] == "BGP":
                cur_proto = parts[0]
                cur_type = "ebgp" if cur_proto.startswith("peer_") else "ibgp"
                up = 1 if ("Established" in parts[5:]) else 0
                bgp_up.append(f'dn42_bgp_session_up{{pop="{POP}",peer="{cur_proto}",type="{cur_type}"}} {up}')
                cur_afi = None
            else:
                cur_proto = None
                cur_type = None
                cur_afi = None
        elif cur_proto:
            s = raw.strip()
            if s == "Channel ipv4":
                cur_afi = "ipv4"
            elif s == "Channel ipv6":
                cur_afi = "ipv6"
            elif cur_afi and s.startswith("Routes:"):
                m = re.search(r"(\d+)\s+imported,\s+(\d+)\s+exported", s)
                if m:
                    bgp_imp.append(f'dn42_bgp_routes_imported{{pop="{POP}",peer="{cur_proto}",afi="{cur_afi}"}} {m.group(1)}')
                    bgp_exp.append(f'dn42_bgp_routes_exported{{pop="{POP}",peer="{cur_proto}",afi="{cur_afi}"}} {m.group(2)}')

    lines.extend(["# HELP dn42_bgp_session_up BGP session Established state (1=up, 0=down)", "# TYPE dn42_bgp_session_up gauge"] + bgp_up)
    lines.extend(["# HELP dn42_bgp_routes_imported Imported BGP routes per peer and address family", "# TYPE dn42_bgp_routes_imported gauge"] + bgp_imp)
    lines.extend(["# HELP dn42_bgp_routes_exported Exported BGP routes per peer and address family", "# TYPE dn42_bgp_routes_exported gauge"] + bgp_exp)

    rc_out = run(["/usr/sbin/birdc", "-r", "-s", BIRD_CTL, "show", "route", "count"])
    routes_total, nets_total = [], []
    for raw in rc_out.splitlines():
        m = re.match(r"^\s*(\d+)\s+of\s+\d+\s+routes\s+for\s+(\d+)\s+networks\s+in\s+table\s+(\S+)", raw)
        if m:
            routes_total.append(f'dn42_routes_total{{pop="{POP}",table="{m.group(3)}"}} {m.group(1)}')
            nets_total.append(f'dn42_networks_total{{pop="{POP}",table="{m.group(3)}"}} {m.group(2)}')
    lines.extend(["# HELP dn42_routes_total Total routes in BIRD routing tables", "# TYPE dn42_routes_total gauge"] + routes_total)
    lines.extend(["# HELP dn42_networks_total Total unique prefixes in BIRD routing tables", "# TYPE dn42_networks_total gauge"] + nets_total)

    bab_out = run(["/usr/sbin/birdc", "-r", "-s", BIRD_CTL, "show", "babel", "neighbors"])
    bab_rtt, bab_met = [], []
    for raw in bab_out.splitlines():
        parts = raw.split()
        if len(parts) >= 8 and parts[0].startswith("fe80::"):
            nbr, iface, metric, rtt = parts[0], parts[1], parts[2], parts[7]
            try:
                float(rtt)
                int(metric)
            except ValueError:
                continue
            bab_rtt.append(f'dn42_babel_neighbor_rtt_ms{{pop="{POP}",iface="{iface}",neighbor="{nbr}"}} {rtt}')
            bab_met.append(f'dn42_babel_neighbor_metric{{pop="{POP}",iface="{iface}",neighbor="{nbr}"}} {metric}')
    lines.extend(["# HELP dn42_babel_neighbor_rtt_ms Measured Babel RTT to neighbor in milliseconds", "# TYPE dn42_babel_neighbor_rtt_ms gauge"] + bab_rtt)
    lines.extend(["# HELP dn42_babel_neighbor_metric Babel route metric to neighbor", "# TYPE dn42_babel_neighbor_metric gauge"] + bab_met)

    wg_out = run(["/usr/sbin/ip", "netns", "exec", "dn42", "wg", "show", "all", "latest-handshakes"])
    now = int(time.time())
    wg_lines = []
    for raw in wg_out.splitlines():
        parts = raw.split()
        if len(parts) == 3:
            try:
                ts_i = int(parts[2])
            except ValueError:
                continue
            if ts_i > 0:
                wg_lines.append(f'dn42_wg_handshake_age_seconds{{pop="{POP}",iface="{parts[0]}"}} {max(0, now - ts_i)}')
    lines.extend(["# HELP dn42_wg_handshake_age_seconds Seconds since last WireGuard handshake", "# TYPE dn42_wg_handshake_age_seconds gauge"] + wg_lines)

    any_out = run(["/usr/sbin/ip", "-n", "dn42", "addr", "show", "dev", "dn42-anycast"])
    any_up = 1 if "172.21.114.254" in any_out else 0
    lines.extend(["# HELP dn42_anycast_announced Whether local Anycast VIP is announced (1=yes, 0=no)", "# TYPE dn42_anycast_announced gauge", f'dn42_anycast_announced{{pop="{POP}"}} {any_up}'])
    return "\n".join(lines) + "\n"


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    while True:
        try:
            body = collect()
            with open(TMP_FILE, "w", encoding="utf-8") as f:
                f.write(body)
            os.chmod(TMP_FILE, 0o644)
            os.replace(TMP_FILE, OUT_FILE)
        except Exception as exc:
            print(f"metrics error: {exc}", flush=True)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
