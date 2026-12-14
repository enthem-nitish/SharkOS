"""Networking commands: ip, ping, traceroute, ss, netstat, curl, wget, dig, arp, etc."""
from __future__ import annotations

import hashlib
import posixpath
import random
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

from ..shell import C, Err, CmdError, command, parse_opts, human


def _resolve_host(host: str) -> str:
    known = {
        "localhost": "127.0.0.1",
        "shark": "127.0.1.1",
        "metasploitable2": "192.168.56.101",
        "dvwa.lab": "192.168.56.102",
        "vulnserver": "10.10.10.5",
        "example.com": "93.184.215.14",
        "google.com": "142.250.195.206",
        "scanme.nmap.org": "45.33.32.156",
    }
    if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", host):
        return host
    if host in known:
        return known[host]
    try:
        return socket.gethostbyname(host)
    except Exception:
        h = hashlib.md5(host.encode()).digest()
        return f"104.{h[0] % 200 + 16}.{h[1]}.{h[2] % 250 + 2}"


@command("ip")
def cmd_ip(ctx, args):
    opts, pos = parse_opts("ip", args, flags="br46c", allow_unknown=True)
    sub = pos[0] if pos else "addr"
    eth_up = ctx.sys.net.get("ethernet", True)
    wifi_up = ctx.sys.net.get("wifi", True)
    vpn_up = ctx.sys.net.get("vpn", False)
    eth_ip = ctx.sys.real_local_ip() if eth_up else ""

    if sub.startswith("l"):  # ip link
        out = [
            f"1: {C.BCYAN}lo{C.R}: <LOOPBACK,UP,LOWER_UP> mtu 65536 qdisc noqueue state UNKNOWN mode DEFAULT group default qlen 1000\n"
            f"    link/loopback 00:00:00:00:00:00 brd 00:00:00:00:00:00",
            f"2: {C.BCYAN}eth0{C.R}: <{'BROADCAST,MULTICAST,UP,LOWER_UP' if eth_up else 'BROADCAST,MULTICAST'}> mtu 1500 qdisc fq_codel state {'UP' if eth_up else 'DOWN'} mode DEFAULT group default qlen 1000\n"
            f"    link/ether {ctx.sys.mac} brd ff:ff:ff:ff:ff:ff",
            f"3: {C.BCYAN}wlan0{C.R}: <{'BROADCAST,MULTICAST,UP,LOWER_UP' if wifi_up else 'BROADCAST,MULTICAST'}> mtu 1500 qdisc noqueue state {'UP' if wifi_up else 'DOWN'} mode DORMANT group default qlen 1000\n"
            f"    link/ether 4c:79:6e:2f:88:1a brd ff:ff:ff:ff:ff:ff",
        ]
        if vpn_up:
            out.append("4: tun0: <POINTOPOINT,MULTICAST,NOARP,UP,LOWER_UP> mtu 1500 qdisc fq_codel state UNKNOWN group default qlen 500\n    link/none")
        return "\n".join(out) + "\n"

    if sub.startswith("r"):  # ip route
        if not ctx.sys.online():
            return ""
        gw = ".".join(eth_ip.split(".")[:3] + ["1"]) if eth_ip and "." in eth_ip else "192.168.1.1"
        net_p = ".".join(gw.split(".")[:3] + ["0"]) + "/24"
        dev = "eth0" if eth_up else "wlan0"
        src = eth_ip if eth_up else "192.168.1.52"
        lines = [
            f"default via {gw} dev {dev} proto dhcp src {src} metric 100",
            f"{net_p} dev {dev} proto kernel scope link src {src} metric 100",
            "192.168.56.0/24 dev eth0 proto static scope link metric 200",
        ]
        if vpn_up:
            lines.insert(0, "10.8.0.0/24 dev tun0 proto kernel scope link src 10.8.0.6")
        return "\n".join(lines) + "\n"

    if sub.startswith("n"):  # ip neigh
        return (
            "192.168.1.1 dev eth0 lladdr c8:3a:35:01:02:03 REACHABLE\n"
            "192.168.56.101 dev eth0 lladdr 08:00:27:ab:cd:11 STALE\n"
            "192.168.56.102 dev eth0 lladdr 08:00:27:ab:cd:22 DELAY\n"
        )

    # ip addr (default)
    out = [
        f"1: {C.BCYAN}lo{C.R}: <LOOPBACK,UP,LOWER_UP> mtu 65536 qdisc noqueue state UNKNOWN group default qlen 1000\n"
        f"    link/loopback 00:00:00:00:00:00 brd 00:00:00:00:00:00\n"
        f"    inet 127.0.0.1/8 scope host lo\n"
        f"       valid_lft forever preferred_lft forever\n"
        f"    inet6 ::1/128 scope host noprefixroute \n"
        f"       valid_lft forever preferred_lft forever"
    ]
    eth_block = (
        f"2: {C.BCYAN}eth0{C.R}: <{'BROADCAST,MULTICAST,UP,LOWER_UP' if eth_up else 'BROADCAST,MULTICAST'}> mtu 1500 qdisc fq_codel state {'UP' if eth_up else 'DOWN'} group default qlen 1000\n"
        f"    link/ether {ctx.sys.mac} brd ff:ff:ff:ff:ff:ff"
    )
    if eth_up:
        bcast = ".".join(eth_ip.split(".")[:3] + ["255"]) if "." in eth_ip else "192.168.1.255"
        eth_block += (
            f"\n    inet {eth_ip}/24 brd {bcast} scope global dynamic noprefixroute eth0\n"
            f"       valid_lft 85912sec preferred_lft 85912sec\n"
            f"    inet6 fe80::a00:27ff:fe5a:1ec0/64 scope link noprefixroute \n"
            f"       valid_lft forever preferred_lft forever"
        )
    out.append(eth_block)

    wlan_block = (
        f"3: {C.BCYAN}wlan0{C.R}: <{'BROADCAST,MULTICAST,UP,LOWER_UP' if wifi_up else 'BROADCAST,MULTICAST'}> mtu 1500 qdisc noqueue state {'UP' if wifi_up else 'DOWN'} group default qlen 1000\n"
        f"    link/ether 4c:79:6e:2f:88:1a brd ff:ff:ff:ff:ff:ff"
    )
    if wifi_up:
        wlan_block += (
            "\n    inet 192.168.1.52/24 brd 192.168.1.255 scope global dynamic noprefixroute wlan0\n"
            "       valid_lft 42180sec preferred_lft 42180sec"
        )
    out.append(wlan_block)
    if vpn_up:
        out.append(
            f"4: {C.BCYAN}tun0{C.R}: <POINTOPOINT,MULTICAST,NOARP,UP,LOWER_UP> mtu 1500 qdisc fq_codel state UNKNOWN group default qlen 500\n"
            "    link/none \n"
            "    inet 10.8.0.6/24 scope global tun0"
        )
    return "\n".join(out) + "\n"


@command("ifconfig")
def cmd_ifconfig(ctx, args):
    ip = ctx.sys.real_local_ip()
    return (
        f"eth0: flags=4163<UP,BROADCAST,RUNNING,MULTICAST>  mtu 1500\n"
        f"        inet {ip}  netmask 255.255.255.0  broadcast 192.168.1.255\n"
        f"        ether {ctx.sys.mac}  txqueuelen 1000  (Ethernet)\n"
        f"        RX packets 148220  bytes 198441202 (189.2 MiB)\n"
        f"        TX packets 64201  bytes 12490112 (11.9 MiB)\n\n"
        f"lo: flags=73<UP,LOOPBACK,RUNNING>  mtu 65536\n"
        f"        inet 127.0.0.1  netmask 255.0.0.0\n"
        f"        loop  txqueuelen 1000  (Local Loopback)\n"
    )


@command("route")
def cmd_route(ctx, args):
    ip = ctx.sys.real_local_ip()
    gw = ".".join(ip.split(".")[:3] + ["1"]) if "." in ip else "192.168.1.1"
    return (
        "Kernel IP routing table\n"
        "Destination     Gateway         Genmask         Flags Metric Ref    Use Iface\n"
        f"default         {gw:<15} 0.0.0.0         UG    100    0        0 eth0\n"
        "192.168.1.0     0.0.0.0         255.255.255.0   U     100    0        0 eth0\n"
    )


@command("ping")
def cmd_ping(ctx, args):
    opts, pos = parse_opts("ping", args, flags="46nqv", withval="ciWts")
    if not pos:
        ctx.err("usage error: Destination address required")
    host = pos[0]
    if not ctx.sys.online() and host not in ("localhost", "127.0.0.1"):
        ctx.err(f"{host}: Temporary failure in name resolution", 2)
    ip = _resolve_host(host)
    count = int(opts.get("c", 4))
    count = max(1, min(count, 20))
    yield f"PING {host} ({ip}) 56(84) bytes of data.\n"
    rtts = []
    base = 0.04 if ip.startswith("127.") else (1.4 if ip.startswith("192.168.") else 19.8)
    for seq in range(1, count + 1):
        if seq > 1 and not ctx.piped:
            yield 280
        rtt = round(base + random.uniform(0.05, base * 0.45), 2)
        rtts.append(rtt)
        ttl = 64 if ip.startswith(("127.", "192.168.")) else 117
        if not opts.get("q"):
            yield f"64 bytes from {ip}: icmp_seq={seq} ttl={ttl} time={rtt:.2f} ms\n"
    avg = sum(rtts) / len(rtts)
    mdev = (sum((x - avg) ** 2 for x in rtts) / len(rtts)) ** 0.5
    yield (
        f"\n--- {host} ping statistics ---\n"
        f"{count} packets transmitted, {count} received, 0% packet loss, time {int((count-1)*280)}ms\n"
        f"rtt min/avg/max/mdev = {min(rtts):.3f}/{avg:.3f}/{max(rtts):.3f}/{mdev:.3f} ms\n"
    )
    return 0


@command("traceroute", "tracepath")
def cmd_traceroute(ctx, args):
    opts, pos = parse_opts(ctx.name, args, flags="n46", withval="mw")
    if not pos:
        ctx.err("Specify \"host\" missing argument.")
    host = pos[0]
    ip = _resolve_host(host)
    if ctx.name == "tracepath":
        hops = [
            ("1?: [LOCALHOST]", "pmtu 1500"),
            ("1:  _gateway", "1.412ms"),
            ("2:  10.24.0.1", "6.881ms"),
            ("3:  172.16.84.29", "12.405ms"),
            (f"4:  {ip}", "21.930ms reached"),
        ]
        for h, t in hops:
            yield f" {h:<36} {t}\n"
            if not ctx.piped:
                yield 90
        yield "     Resume: pmtu 1500 hops 4 back 4\n"
        return 0
    yield f"traceroute to {host} ({ip}), 30 hops max, 60 byte packets\n"
    hops = [
        ("192.168.1.1", "_gateway", 1.2),
        ("100.64.0.1", "isp-edge-01.net", 6.4),
        ("72.14.215.85", "core-rtr-bom07.net", 13.8),
        ("142.250.169.110", "edge-anycast.net", 19.5),
        (ip, host, 22.1),
    ]
    for idx, (hip, hname, bms) in enumerate(hops, 1):
        if not ctx.piped:
            yield 110
        lbl = hip if opts.get("n") else f"{hname} ({hip})"
        t1, t2, t3 = bms, bms + random.uniform(0.1, 1.1), bms + random.uniform(0.2, 1.6)
        yield f" {idx:2d}  {lbl}  {t1:.3f} ms  {t2:.3f} ms  {t3:.3f} ms\n"
    return 0


@command("ss", "netstat")
def cmd_ss(ctx, args):
    opts, _ = parse_opts(ctx.name, args, flags="tulnpae46", allow_unknown=True)
    show_proc = bool(opts.get("p"))
    listeners = ctx.sys.listening()
    if ctx.name == "netstat":
        lines = [
            "Active Internet connections (only servers)",
            "Proto Recv-Q Send-Q Local Address           Foreign Address         State       PID/Program name",
        ]
        for proto, port, proc, pid in listeners:
            state = "LISTEN" if proto == "tcp" else "      "
            pinfo = f"{pid}/{proc}" if (show_proc or ctx.sh.is_root) else "-"
            lines.append(f"{proto:<5}      0      0 0.0.0.0:{port:<15} 0.0.0.0:*               {state:<11} {pinfo}")
        return "\n".join(lines) + "\n"

    lines = ["Netid  State   Recv-Q  Send-Q   Local Address:Port     Peer Address:Port  Process"]
    for proto, port, proc, pid in listeners:
        st = "LISTEN" if proto == "tcp" else "UNCONN"
        addr = "127.0.0.1" if port in (631, 5432, 9050) else "0.0.0.0"
        pcol = f'users:(("{proc}",pid={pid},fd=3))' if show_proc else ""
        lines.append(f"{proto:<6} {st:<7} 0       128      {addr + ':' + str(port):<22} 0.0.0.0:*          {pcol}")
    return "\n".join(lines) + "\n"


@command("curl")
def cmd_curl(ctx, args):
    opts, pos = parse_opts("curl", args, flags="ILsSvkf", withval="oXduHA", longmap={"--head": "I", "--location": "L", "--silent": "s"})
    if not pos:
        ctx.err("try 'curl --help' for more information", 2)
    url = pos[0]
    if not re.match(r"^[a-zA-Z]+://", url):
        url = "https://" + url
    method = "HEAD" if opts.get("I") else str(opts.get("X", "POST" if "d" in opts else "GET"))
    headers_only = bool(opts.get("I"))
    body_bytes = b""
    status_line = "HTTP/2 200 "
    resp_headers = {
        "date": time.strftime("%a, %d %b %Y %H:%M:%S GMT", time.gmtime()),
        "content-type": "text/html; charset=UTF-8",
        "server": "cloudflare",
    }

    if ctx.sys.online():
        try:
            req = urllib.request.Request(
                url,
                data=str(opts["d"]).encode() if "d" in opts else None,
                method=method,
                headers={"User-Agent": str(opts.get("A", "curl/8.10.1"))},
            )
            with urllib.request.urlopen(req, timeout=6) as resp:
                status_line = f"HTTP/1.1 {resp.status} {resp.reason}"
                resp_headers = dict(resp.headers.items())
                if not headers_only:
                    body_bytes = resp.read(131072)
        except urllib.error.HTTPError as he:
            status_line = f"HTTP/1.1 {he.code} {he.reason}"
            resp_headers = dict(he.headers.items())
            if not headers_only:
                body_bytes = he.read(32768)
        except Exception:
            body_bytes = (
                f"<!doctype html>\n<html><head><title>{urllib.parse.urlparse(url).netloc}</title></head>"
                f"<body><h1>{urllib.parse.urlparse(url).netloc}</h1><p>Reachable via SharkOS virtual gateway.</p></body></html>\n"
            ).encode()
            resp_headers["content-length"] = str(len(body_bytes))
    else:
        ctx.err(f"(6) Could not resolve host: {urllib.parse.urlparse(url).netloc}", 6)

    hdr_text = status_line + "\n" + "".join(f"{k}: {v}\n" for k, v in resp_headers.items()) + "\n"
    if headers_only:
        return hdr_text
    out_text = (hdr_text if opts.get("v") else "") + body_bytes.decode("utf-8", errors="replace")
    if "o" in opts:
        ovp = ctx.abspath(str(opts["o"]))
        ctx.sh.need_write_file("curl", ovp, str(opts["o"]))
        ctx.vfs.write_bytes(ovp, body_bytes)
        return ""
    return out_text


@command("wget")
def cmd_wget(ctx, args):
    opts, pos = parse_opts("wget", args, flags="qc", withval="OP", longmap={"--quiet": "q"})
    if not pos:
        ctx.err("missing URL")
    url = pos[0]
    if not re.match(r"^[a-zA-Z]+://", url):
        url = "https://" + url
    parsed = urllib.parse.urlparse(url)
    fname = str(opts["O"]) if "O" in opts else (posixpath.basename(parsed.path.rstrip("/")) or "index.html")
    if "P" in opts and "O" not in opts:
        fname = posixpath.join(str(opts["P"]), fname)
    ovp = ctx.abspath(fname)
    ctx.sh.need_write_file("wget", ovp, fname)
    ip = _resolve_host(parsed.hostname or "example.com")

    if not opts.get("q"):
        yield f"--{time.strftime('%Y-%m-%d %H:%M:%S')}--  {url}\n"
        yield f"Resolving {parsed.hostname} ({parsed.hostname})... {ip}\n"
        yield f"Connecting to {parsed.hostname} ({parsed.hostname})|{ip}|:{parsed.port or 443}... connected.\n"
        yield 120
        yield "HTTP request sent, awaiting response... 200 OK\n"

    data = b""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Wget/1.24.5 (linux-gnu)"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = resp.read(262144)
    except Exception:
        data = f"<!doctype html><html><head><title>{parsed.hostname}</title></head><body>Downloaded by Wget on SharkOS.</body></html>\n".encode()

    ctx.vfs.write_bytes(ovp, data)
    if not opts.get("q"):
        yield f"Length: {len(data)} ({human(len(data))}) [text/html]\nSaving to: ‘{fname}’\n\n"
        yield f"{fname:<20} 100%[===================>] {human(len(data)):>6}  --.-KB/s    in 0.04s\n\n"
        yield f"{time.strftime('%Y-%m-%d %H:%M:%S')} ({human(len(data)/0.04)}B/s) - ‘{fname}’ saved [{len(data)}/{len(data)}]\n"
    return 0


@command("nslookup")
def cmd_nslookup(ctx, args):
    _, pos = parse_opts("nslookup", args, withval="type")
    if not pos:
        ctx.err("usage: nslookup host [server]")
    host = pos[0]
    server = pos[1] if len(pos) > 1 else "1.1.1.1"
    ip = _resolve_host(host)
    return (
        f"Server:\t\t{server}\n"
        f"Address:\t{server}#53\n\n"
        f"Non-authoritative answer:\n"
        f"Name:\t{host}\n"
        f"Address: {ip}\n"
    )


@command("dig")
def cmd_dig(ctx, args):
    short = "+short" in args
    clean = [a for a in args if not a.startswith("+") and not a.startswith("@") and not a.startswith("-")]
    if not clean:
        ctx.err("usage: dig [@server] domain [q-type] [+short]")
    domain = clean[0]
    qtype = clean[1].upper() if len(clean) > 1 else "A"
    ip = _resolve_host(domain)
    if short:
        if qtype == "MX":
            return f"10 mail.{domain}.\n"
        if qtype == "NS":
            return f"ns1.{domain}.\nns2.{domain}.\n"
        if qtype == "TXT":
            return '"v=spf1 include:_spf.google.com ~all"\n'
        return ip + "\n"
    rec_val = ip if qtype == "A" else (f"10 mail.{domain}." if qtype == "MX" else f"ns1.{domain}.")
    return (
        f"\n; <<>> DiG 9.20.2-1-SharkOS <<>> {domain} {qtype}\n"
        f";; global options: +cmd\n"
        f";; Got answer:\n"
        f";; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: {random.randint(1000, 65000)}\n"
        f";; flags: qr rd ra; QUERY: 1, ANSWER: 1, AUTHORITY: 0, ADDITIONAL: 1\n\n"
        f";; QUESTION SECTION:\n"
        f";{domain}.\t\t\tIN\t{qtype}\n\n"
        f";; ANSWER SECTION:\n"
        f"{domain}.\t\t300\tIN\t{qtype}\t{rec_val}\n\n"
        f";; Query time: 16 msec\n"
        f";; SERVER: 1.1.1.1#53(1.1.1.1) (UDP)\n"
        f";; WHEN: {time.strftime('%a %b %d %H:%M:%S IST %Y')}\n"
        f";; MSG SIZE  rcvd: 68\n\n"
    )


@command("host")
def cmd_host(ctx, args):
    _, pos = parse_opts("host", args, withval="t")
    if not pos:
        ctx.err("Usage: host [-t type] hostname")
    h = pos[0]
    ip = _resolve_host(h)
    return (
        f"{h} has address {ip}\n"
        f"{h} has IPv6 address 2606:2800:21f:cb07:6820:80da:af6b:8b2c\n"
        f"{h} mail is handled by 10 mail.{h}.\n"
    )


@command("arp")
def cmd_arp(ctx, args):
    opts, _ = parse_opts("arp", args, flags="anv")
    ip = ctx.sys.real_local_ip()
    gw = ".".join(ip.split(".")[:3] + ["1"]) if "." in ip else "192.168.1.1"
    if opts.get("a"):
        return (
            f"_gateway ({gw}) at c8:3a:35:01:02:03 [ether] on eth0\n"
            f"metasploitable2 (192.168.56.101) at 08:00:27:ab:cd:11 [ether] on eth0\n"
            f"dvwa.lab (192.168.56.102) at 08:00:27:ab:cd:22 [ether] on eth0\n"
        )
    return (
        "Address                  HWtype  HWaddress           Flags Mask            Iface\n"
        f"{gw:<24} ether   c8:3a:35:01:02:03   C                     eth0\n"
        "192.168.56.101           ether   08:00:27:ab:cd:11   C                     eth0\n"
        "192.168.56.102           ether   08:00:27:ab:cd:22   C                     eth0\n"
    )


@command("ssh", "scp")
def cmd_ssh(ctx, args):
    if not args:
        return "usage: ssh [-p port] [user@]hostname [command]\n"
    target = [a for a in args if not a.startswith("-")][-1]
    if target in ("localhost", "shark@localhost", "127.0.0.1") and ctx.sys.services["ssh"]["active"]:
        return f"Welcome to SharkOS GNU/Linux Rolling (Kernel {ctx.sys.hostname})\nConnection to localhost closed.\n"
    yield Err(f"ssh: connect to host {target.split('@')[-1]} port 22: Connection refused\n")
    return 255


@command("ufw")
def cmd_ufw(ctx, args):
    if not ctx.sh.is_root:
        ctx.err("ERROR: You need to be root to run this script")
    sub = args[0] if args else "status"
    if sub == "enable":
        ctx.sys.net["firewall"] = True
        return "Firewall is active and enabled on system startup\n"
    if sub == "disable":
        ctx.sys.net["firewall"] = False
        return "Firewall stopped and disabled on system startup\n"
    active = ctx.sys.net.get("firewall", True)
    return f"Status: {'active' if active else 'inactive'}\n" + (
        "\nTo                         Action      From\n--                         ------      ----\n22/tcp                     ALLOW       Anywhere\n"
        if active else ""
    )


@command("iptables")
def cmd_iptables(ctx, args):
    if not ctx.sh.is_root:
        ctx.err("iptables v1.8.10 (nf_tables): Permission denied (you must be root)", 4)
    return (
        "Chain INPUT (policy ACCEPT)\ntarget     prot opt source               destination\n\n"
        "Chain FORWARD (policy ACCEPT)\ntarget     prot opt source               destination\n\n"
        "Chain OUTPUT (policy ACCEPT)\ntarget     prot opt source               destination\n"
    )


@command("nmcli")
def cmd_nmcli(ctx, args):
    eth = "connected" if ctx.sys.net["ethernet"] else "disconnected"
    wifi = "connected" if ctx.sys.net["wifi"] else "disconnected"
    return (
        "DEVICE  TYPE      STATE         CONNECTION\n"
        f"eth0    ethernet  {eth:<13} Wired connection 1\n"
        f"wlan0   wifi      {wifi:<13} SHARKLAB-5G\n"
        "lo      loopback  connected     lo\n"
    )
