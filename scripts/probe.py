#!/usr/bin/env python3
"""
本地工具：从 GitHub raw（或本地文件）读取 hosts.json，测试主机能否直连。

用法：
  python probe.py                          # 用默认 GitHub raw 列表，探测全部
  python probe.py --top 30                 # 只测前 30 台（按 score）
  python probe.py --country JP             # 只测日本
  python probe.py --proto tcp              # 只测 tcp（udp 无响应会判失败）
  python probe.py --ip 223.131.48.244      # 测指定 IP
  python probe.py --tries 5                # 每台探测 5 次
  python probe.py --url <自定义 raw URL>    # 指定其他数据源
  python probe.py --file hosts.json        # 用本地文件（离线）

说明：
  - 默认从 GitHub raw 读列表，不访问 VPN Gate 主站（本地多半连不上主站）。
  - 探测只证明 IP:端口 链路可达，不等于 VPN 隧道握手成功。
"""
import argparse
import base64
import concurrent.futures
import json
import os
import socket
import sys
import time
import urllib.request
OWNER = "9thChasingWindGirl"
REPO = "vpngate-direct"
DEFAULT_URL = (
    f"https://raw.githubusercontent.com/{OWNER}/{REPO}/main/hosts.json"
)


API_URL = (
    f"https://api.github.com/repos/{OWNER}/{REPO}/contents/hosts.json"
)


def load(url, path=None, use_api=False):
    if path:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    # 默认直连，避免继承环境中已失效的代理
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    if use_api:
        # 走 GitHub Contents API，base64 解码，绕过 raw CDN 缓存
        req = urllib.request.Request(
            API_URL,
            headers={
                "User-Agent": "VPNGate-Probe/1.0",
                "Accept": "application/vnd.github+json",
            },
        )
        with opener.open(req, timeout=30) as resp:
            meta = json.loads(resp.read().decode("utf-8"))
        return json.loads(
            base64.b64decode(meta["content"]).decode("utf-8")
        )
    req = urllib.request.Request(url, headers={"User-Agent": "VPNGate-Probe/1.0"})
    with opener.open(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def probe(host, tries, timeout=4):
    ip, port, proto = host["ip"], host["port"], host.get("proto", "tcp")
    rtts = []
    for _ in range(tries):
        t = time.time()
        try:
            if proto == "udp":
                # UDP 无连接：必须收到对端响应才算通，超时即判失败
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.settimeout(timeout)
                s.sendto(b"\x00" * 16, (ip, port))
                s.recvfrom(64)
                s.close()
            else:
                s = socket.create_connection((ip, port), timeout=timeout)
                s.close()
        except Exception:
            rtts.append(None)
            continue
        rtts.append(round((time.time() - t) * 1000))
    ok = [r for r in rtts if r is not None]
    return host, f"{len(ok)}/{tries}", ok


def main():
    ap = argparse.ArgumentParser(description="VPN Gate 主机直连探测（列表来自 GitHub）")
    ap.add_argument("--url", default=DEFAULT_URL, help="hosts.json 的 raw URL")
    ap.add_argument("--file", default=None, help="用本地 hosts.json 代替网络读取")
    ap.add_argument("--api", action="store_true", help="走 GitHub Contents API 绕过 raw CDN 缓存")
    ap.add_argument("--top", type=int, default=None, help="只测前 N 台")
    ap.add_argument("--country", default=None, help="按国家短码过滤，如 JP/KR/HK")
    ap.add_argument("--proto", default=None, choices=["tcp", "udp"], help="按协议过滤")
    ap.add_argument("--ip", default=None, help="只测指定 IP")
    ap.add_argument("--tries", type=int, default=3, help="每台探测次数（默认 3）")
    ap.add_argument("--timeout", type=int, default=4, help="TCP 连接超时秒数")
    args = ap.parse_args()

    try:
        data = load(args.url, args.file, args.api)
    except Exception as e:
        print(f"[错误] 读取列表失败：{e}", file=sys.stderr)
        sys.exit(1)

    hosts = data.get("hosts", [])
    print(f"[列表] 来源 {data.get('source', args.file)}")
    print(f"[列表] 生成于 {data.get('generated_at', '?')}，共 {len(hosts)} 台")

    if args.ip:
        hosts = [h for h in hosts if h["ip"] == args.ip]
        if not hosts:
            print(f"[错误] 列表中无 {args.ip}", file=sys.stderr)
            sys.exit(1)
    if args.country:
        hosts = [h for h in hosts if h.get("country") == args.country.upper()]
    if args.proto:
        hosts = [h for h in hosts if h.get("proto", "tcp") == args.proto]
    if args.top:
        hosts = hosts[: args.top]

    print(f"[探测] {len(hosts)} 台 × {args.tries} 次\n")
    print(f"{'IP':<16}{'国':<4}{'端口':>6}{'协议':>5}{'连通':>6}  RTT(ms)")
    print("-" * 74)

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as ex:
        futs = [
            ex.submit(probe, h, args.tries, args.timeout) for h in hosts
        ]
        for f in concurrent.futures.as_completed(futs):
            results.append(f.result())

    results.sort(
        key=lambda x: (int(x[1].split("/")[0]), -x[0].get("score", 0)),
        reverse=True,
    )
    for host, ok, rtts in results:
        shown = [r if r is not None else "x" for r in rtts]
        print(
            f"{host['ip']:<16}{host.get('country',''):<4}"
            f"{host['port']:>6}{host.get('proto',''):>5}{ok:>6}  {shown}"
        )

    good = [x for x in results if x[1].split("/")[0] == x[1].split("/")[1]]
    print(f"\n[结论] 全部连通的节点 {len(good)}/{len(results)}")
    if good:
        best = good[0][0]
        print(
            f"[推荐] {best['ip']}:{best['port']} ({best.get('country','')}, "
            f"{best.get('proto','')})"
        )


if __name__ == "__main__":
    main()
