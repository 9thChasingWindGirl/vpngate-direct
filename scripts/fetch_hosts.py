#!/usr/bin/env python3
"""
GitHub Action 用：从 VPN Gate 主站拉取服务器列表，整理成精简 JSON。

产物 hosts.json 提交回仓库，供本地 probe.py 通过 GitHub raw 读取；
同时把每台节点的 .ovpn 配置写入 ovpn/<IP>.ovpn，供 Windows 客户端直接下载导入。
仅使用 Python 标准库。
"""
import base64
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone

MAIN_API = "https://www.vpngate.net/api/iphone/"
MIRRORS = [
    "https://www.vpngate.net/api/iphone/",
    "http://www.vpngate.net/api/iphone/",
    "http://150.40.105.5:32536/api/iphone/",
    "http://203.251.182.70:18326/api/iphone/",
]
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hosts.json")
CONF_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ovpn")


def fetch(url, timeout=40):
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (VPNGate-HostList-Action)"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    if len(data) < 1000:
        raise ValueError(f"响应过短 {len(data)}B")
    text = data.decode("utf-8", errors="replace")
    if "#HostName" not in text and "vpn_servers" not in text:
        raise ValueError("响应不含有效 CSV 表头")
    return text


def parse(text):
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("*")]
    header = None
    hosts = []
    configs = {}
    for line in lines:
        fields = next(__import__("csv").reader([line]))
        if header is None:
            if fields and fields[0].startswith("#"):
                header = [c.lstrip("#").strip() for c in fields]
            continue
        row = dict(zip(header, fields + [""] * (len(header) - len(fields))))
        ip = row.get("IP", "")
        if not ip:
            continue
        # 从 OpenVPN base64 解出真实端口/协议，同时保留完整配置
        port, proto = 443, "tcp"
        cfg = ""
        try:
            cfg = base64.b64decode(
                row.get("OpenVPN_ConfigData_Base64", "")
            ).decode("utf-8", errors="replace")
            m = re.search(r"^remote\s+\S+\s+(\d+)", cfg, re.M)
            p = re.search(r"^proto\s+(\S+)", cfg, re.M)
            if m:
                port = int(m.group(1))
            if p:
                proto = p.group(1)
        except Exception:
            cfg = ""
        if "remote " in cfg:
            configs[ip] = cfg
        try:
            score = int(row.get("Score") or 0)
        except ValueError:
            score = 0
        try:
            ping = int(row.get("Ping") or 0)
        except ValueError:
            ping = 0
        try:
            sessions = int(row.get("NumVpnSessions") or 0)
        except ValueError:
            sessions = 0
        hosts.append(
            {
                "ip": ip,
                "port": port,
                "proto": proto,
                "country": row.get("CountryShort", ""),
                "score": score,
                "ping": ping,
                "sessions": sessions,
                "uptime": row.get("Uptime", ""),
                "operator": row.get("Operator", "")[:60],
                "updated": row.get("LogTimeStamp", ""),
            }
        )
    hosts.sort(key=lambda h: h["score"], reverse=True)
    return hosts, configs


def write_configs(configs, outdir):
    """把每台主机的 .ovpn 配置写成独立文件，客户端可直接导入。"""
    os.makedirs(outdir, exist_ok=True)
    keep = {f"{ip}.ovpn" for ip in configs}
    for name in os.listdir(outdir):
        if name.endswith(".ovpn") and name not in keep:
            os.remove(os.path.join(outdir, name))
    changed = 0
    for ip, cfg in configs.items():
        path = os.path.join(outdir, f"{ip}.ovpn")
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8", newline="") as f:
                if f.read() == cfg:
                    continue
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(cfg)
        changed += 1
    return len(keep), changed


def main():
    text, source = None, None
    errors = []
    for url in MIRRORS:
        try:
            text = fetch(url)
            source = url
            break
        except Exception as e:
            errors.append(f"{url}: {type(e).__name__}: {e}")
            print(f"[跳过] {url} -> {e}", flush=True)
    if text is None:
        print("全部数据源失败:\n" + "\n".join(errors), file=sys.stderr)
        sys.exit(1)

    hosts, configs = parse(text)
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "count": len(hosts),
        "hosts": hosts,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    total, changed = write_configs(configs, CONF_DIR)
    print(f"[完成] 来源 {source}，共 {len(hosts)} 台，写入 {OUT}")
    print(f"[完成] .ovpn 配置 {total} 个（本次更新 {changed}），目录 {CONF_DIR}")


if __name__ == "__main__":
    main()
