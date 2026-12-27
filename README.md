# vpngate-direct

从 VPN Gate 主站自动抓取并整理主机列表，托管在 GitHub；本地工具从 GitHub 读取列表，测试哪些主机可以**直连**（不依赖本地能访问主站）。

## 背景

VPN Gate 主站在国内常被墙，本地客户端拉不到最新列表，容易连到已下线节点。本项目把"拉列表"放到 GitHub Actions（境外服务器）执行，列表作为 JSON 托管在仓库里；本地只需访问 GitHub raw 即可拿到最新列表，再逐台实测直连可达性。

## 文件

- `hosts.json` — 自动生成的主机列表（由 Action 每 6 小时更新），包含 IP、真实端口、协议、国家、评分等。
- `ovpn/<IP>.ovpn` — 每台节点的完整 OpenVPN 配置（含 ca/cert/key），可直接导入客户端。
- `scripts/fetch_hosts.py` — Action 用：从主站/镜像拉 CSV，解析 OpenVPN base64 拿到真实端口，输出 `hosts.json`。
- `scripts/probe.py` — 本地用：从 GitHub raw 读取 `hosts.json`，并发探测每台主机的直连连通率与 RTT。
- `.github/workflows/update-hosts.yml` — 每 6 小时自动更新 `hosts.json` 并提交。

## 本地使用

需要 Python 3（仅标准库，无需 pip 安装）。

```bash
# 探测全部主机（默认从 GitHub raw 读列表）
python scripts/probe.py

# 只测前 30 台 / 只测日本 / 只测某 IP
python scripts/probe.py --top 30
python scripts/probe.py --country JP
python scripts/probe.py --proto tcp
python scripts/probe.py --ip 223.131.48.244

# 每台测 5 次，提高可信度
python scripts/probe.py --top 20 --tries 5

# 离线：用本地列表文件
python scripts/probe.py --file hosts.json

# raw CDN 有缓存延迟时，走 Contents API 读最新列表（推荐加此参数）
python scripts/probe.py --api --top 20

# 换数据源（fork 后改成自己的仓库）
python scripts/probe.py --url https://raw.githubusercontent.com/<you>/vpngate-direct/main/hosts.json
```

输出示例：

```
IP              国       端口   协议    连通  RTT(ms)
223.131.48.244  KR     1427   tcp     5/5  [101, 102, 100, 99, 103]
...
[结论] 全部连通的节点 3/45
[推荐] 223.131.48.244:1427 (KR, tcp)
```

## Windows 连接

先用 `probe.py` 找出可直连的 IP（如 `219.100.37.122`），再用仓库里对应的 `ovpn/219.100.37.122.ovpn` 连接：

1. 安装 OpenVPN GUI（openvpn.net 的 Community 版），把 `.ovpn` 复制到 `C:\Program Files\OpenVPN\config\`（需要管理员权限）。
2. 托盘图标右键 → Connect；用户名和密码都填 `vpn`（VPN Gate 公共账号，固定值）。
3. 连不上就换下一个可直连节点，重新跑一次 `probe.py` 确认链路。

注意：VPN Gate 节点只提供 **OpenVPN** 配置，服务端没有开 WireGuard / L2TP/IPsec / IKEv2，所以 **不能用 WireGuard 客户端，也不能用 Windows 内置 VPN**。

## 端口说明

VPN Gate 节点的真实端口写在 CSV 的 OpenVPN base64 配置里（`remote IP 端口` + `proto`）。学术节点多用 443，个人节点多用 1000~2000 的随机高位端口。`fetch_hosts.py` 已自动解出，探测用的就是真实端口。

## 注意事项

- 探测只证明 `IP:端口` 链路可达（TCP connect 或 UDP 收到响应），**不等于 VPN 隧道握手成功**，最终需在客户端实际连接确认。UDP 节点只回显"是否收到任何响应"，超时即判失败，因此 OpenVPN-UDP 节点常被误判为不可达，优先参考 `--proto tcp` 的结果。
- GitHub raw 有 CDN 缓存，Action 更新后 raw 可能延迟几分钟才刷新。加 `--api` 走 Contents API 可立即读到最新列表。
- 列表来自公开的 VPN Gate 志愿者节点，来源不可控，请勿用于敏感账号。
- 在未经批准的跨境 VPN 使用受限地区，请自行判断合规风险。本工具仅用于网络连通性诊断。

## License

MIT
