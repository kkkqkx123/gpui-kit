# RK3588 开发板网络配置方式整理

> 采集时间：2026-11-23，2026-11-30 更新 board/board2 的 Buildroot 现状。
> 2026-12-07：c588 已刷自构建 debian+xfce 固件，网络改走 NetworkManager，见 §6。
> c588（5.10/Buildroot）的媒体口静态 IP 持久化与 SSH 免密见 §3.2 与 §5.7。
> SSH 别名与地址（`~/.ssh/config`）：
>
> | 别名 | 上行口 IP | 用途 |
> |---|---|---|
> | `board` | 192.168.80.202（eth0） | en588，6.1/Buildroot（`VERSION=-g78e295a45`） |
> | `board2` | 192.168.80.204（eth0） | en588，6.1/Buildroot（同一镜像） |
> | `c588` | 192.168.80.199（eth0） | c588，5.10/Buildroot，`patches/rk3588-5.10/` 目标板 |
>
> 当前 `board` 与 `board2` 均已刷 6.1/Buildroot（`VERSION=-g78e295a45`），
网络由 `systemd-networkd` 管理，静态入口在 eth0；Ubuntu/NetworkManager
的配置段落仅作历史参考，不再适用于这两块板。

---

## 1. 三种网络配置机制（按优先顺序排查）

### 1.1 netplan（`/etc/netplan/*.yaml`）

- 当前 board / board2 的 6.1/Buildroot 镜像没有 netplan，也没有 NetworkManager；
  静态地址由 `/etc/systemd/network/*.network` 配置。
- 旧 Ubuntu 镜像中静态 IP 由 NetworkManager keyfile 管理，netplan 文件只是
  renderer 声明桩；该机制已随镜像更换失效，以下 NM 段落仅作历史参考。

### 1.2 NetworkManager（仅旧 Ubuntu 镜像，当前已不适用）

- keyfile 位于 `/etc/NetworkManager/system-connections/*.nmconnection`。
- 典型 profile（board2 的 `有线连接 1`）：

  ```ini
  [ipv4]
  address1=192.168.80.204/24,192.168.80.254
  dns=114.114.114.114;202.101.172.35;
  method=manual
  ```

- 新增静态口推荐直接 nmcli：

  ```bash
  nmcli con add type ethernet ifname <IFNAME> con-name <NAME> \
    ipv4.method manual ipv4.addresses <IP>/24 ipv4.never-default yes
  nmcli con mod <NAME> +ipv4.routes "239.0.0.0/8" +ipv4.routes "224.0.0.0/8"
  nmcli con up <NAME>
  ```

  `ipv4.never-default yes` 防止第二网口抢默认路由（媒体口无网关，上行口才设网关）。
  两条 on-link 路由把 ST 2110 组播网段和 PTP 组播段固定到媒体口，避免内核按默认路由
  从上行口发起 IGMP/组播。配置后必须用 `ip route get` 核对出口（见 §3.1）。
- Wi-Fi（`8层保伦办公`）走 DHCP，metric 600，仅作管理兜底，不承载媒体。

### 1.3 ifupdown / systemd-networkd

- 旧 Ubuntu 镜像：`/etc/network/interfaces.d/` 为空；`systemd-networkd` disabled/inactive，由 NM 管理。
- 当前 6.1/Buildroot 板（board、board2）：`systemd-networkd` active，管理口由
  `/etc/systemd/network/10-eth0.network` 管理，媒体口由 `20-eth1.network` 管理；
  没有 netplan / NetworkManager。
- 5.10/Buildroot 板（c588）：不使用 systemd-networkd，两口地址由 `/etc/init.d/S45static-net` 管理。

先按当前固件的运行态判断配置层，不要按板名假设。

## 2. 当前双网口布局（2026-11-23 实测）

三台板都是双有线千兆：一口上行（80.x 管理网），一口接组播交换机（192.168.70.0/24，交换机
管理 IP 192.168.70.1）。board / board2 的两个口都是 Motorcomm yt6801（PCIe）；c588 的硬件
不同：上行 eth0 是板载 rk_gmac-dwmac（SoC GMAC），媒体口 enP3p49s0 是 PCIe r8168（Realtek）：

| 主机 | 上行口 | 组播口 | 组播口 IP | 配置落点 |
|---|---|---|---|---|
| board（当前 Buildroot） | eth0 | eth1 | 192.168.70.11/24 | `systemd-networkd` `10-eth0.network` + `20-eth1.network`（见 §3.3） |
| board2（当前 Buildroot） | eth0 | eth1 | 192.168.70.12/24 | `systemd-networkd` `10-eth0.network` + `20-eth1.network`（见 §5.8） |
| c588 | eth0 | enP3p49s0 | 192.168.70.13/24 | `/etc/init.d/S45static-net`（见 §3.2） |

注意：

- **接口名与上行口没有固定规律**：旧 Ubuntu 镜像中 board 的上行是 eth1；当前
  Buildroot 镜像中 board/board2 的上行均为 eth0。配置前必须先 `ip -4 addr`
  确认现有地址落在哪个口上，避免把 SSH 上行口配断。
- c588 历史说明：该板曾使用 `board2` 别名和 80.204 地址，现已改为 `c588` / 80.199，
  SSH 密钥为 `~/.ssh/c588`。当前 `board2` 指另一台 en588 板。

## 3. 如何给第二网口配置静态 IP（连接组播交换机）

前提：第二网口已连组播交换机（`ip link` 显示 LOWER_UP），交换机侧 192.168.70.0/24。

### 3.1 NM 板（仅旧 Ubuntu 镜像，当前 board/board2 已不适用）

```bash
# 1. 确认目标口名与现有地址（千万别改到上行口）
ip -4 addr show

# 2. 新建 profile（以 board eth0 = .11 为例）
nmcli con add type ethernet ifname eth0 con-name eth0-mcast \
  ipv4.method manual ipv4.addresses 192.168.70.11/24 ipv4.never-default yes
nmcli con mod eth0-mcast +ipv4.routes "239.0.0.0/8" +ipv4.routes "224.0.0.0/8"
nmcli con up eth0-mcast

# 3. 验证地址、链路与媒体口路由
ip -4 addr show eth0
ping -c 2 -I eth0 192.168.70.1
ip route get 239.100.0.1     # dev 必须是 eth0
ip route get 224.0.1.129     # dev 必须是 eth0
```

### 3.2 c588（5.10/Buildroot）

Buildroot 镜像没有 netplan / NetworkManager，busybox 也没有 ifupdown applet（`/sbin/ifup -a`
报 applet not found）；两口地址全部由启动脚本 `/etc/init.d/S45static-net`（fs-overlay 打进
rootfs）配置。2026-11-23 起该脚本同时管理上行口与组播口，且幂等（`2>/dev/null` 吞重复添加错误）：

```sh
addr=192.168.80.199; gw=192.168.80.254      # 上行口：板载 GMAC（rk_gmac-dwmac），eth0
ip link set eth0 up
ip addr add "$addr/24" dev eth0 2>/dev/null
ip route add default via "$gw" dev eth0 2>/dev/null

maddr=192.168.70.13; mdev=enP3p49s0         # 组播口：PCIe r8168（Realtek）
ip link set "$mdev" up
ip addr add "$maddr/24" dev "$mdev" 2>/dev/null
ip route add 239.0.0.0/8 dev "$mdev" scope link 2>/dev/null
ip route add 224.0.0.0/8 dev "$mdev" scope link 2>/dev/null
```

要点：

- 组播口不设网关，默认路由只在 eth0；两条 on-link 路由把 239/8、224/8 固定走媒体口。
- `/etc/dhcpcd.conf` 已 `denyinterfaces eth0 eth1 eth2 eth3 enP3p49s0`，DHCP 不抢有线口。
- 板上 busybox `ip` **不支持 `-br`**（会打 usage 报错），看链路用 `ip -o link` / `ip addr show <dev>`。
- 改完脚本直接 `sh /etc/init.d/S45static-net` 生效，不必重启；SSH 未就绪时经 adb 改（§5.7）。
- `patches/c588-5.10/0003-c588-rootfs-network.patch` 已是板上验证过的双口版本，重刷不再回退。

运行期临时配置（调试用，不持久）：

```bash
ip addr add 192.168.70.13/24 dev enP3p49s0
ip route add 239.0.0.0/8 dev enP3p49s0 scope link
ip route add 224.0.0.0/8 dev enP3p49s0 scope link
```

验证：`ping -c 2 -W 2 -I enP3p49s0 192.168.70.1` 通，`ip route get 239.100.0.1` /
`ip route get 224.0.1.129` 的 dev 必须是 enP3p49s0（2026-11-23 实测均通过）。

### 3.3 6.1/Buildroot 板（当前 board 与 board2）

两板均为 6.1/Buildroot，没有 netplan / NetworkManager；`systemd-networkd`
active。管理口由镜像内的 `10-eth0.network` 配置（`board` 为 80.202，
`board2` 需改为 80.204），媒体口通过 adb 写入 `20-eth1.network`：

```ini
# /etc/systemd/network/10-eth0.network（board2）
[Match]
Name=eth0

[Network]
Address=192.168.80.204/24
Gateway=192.168.80.254
DNS=114.114.114.114
DNS=8.8.8.8

# /etc/systemd/network/20-eth1.network（board2；board 用 192.168.70.11/24）
[Match]
Name=eth1

[Network]
Address=192.168.70.12/24

[Route]
Destination=239.0.0.0/8
Scope=link

[Route]
Destination=224.0.0.0/8
Scope=link
```

注意：镜像内 `10-eth0.network` 还含 `DHCP=ipv4`，未接网线时 `eth0`
处于 `no-carrier`，静态地址不会出现在 `ip addr` 中；插线后由 networkd
生效。媒体口配置不设网关，两条 on-link 路由把组播固定在 eth1。

SSH 为 dropbear，公钥放在 `/root/.ssh/authorized_keys`（目录 700、文件
600）；本机使用 `~/.ssh/board`（board）与 `~/.ssh/board2`（board2）私钥。
重刷固件后主机密钥变化时需先清理本地 known_hosts：

```bash
ssh-keygen -R 192.168.80.202
ssh-keygen -R 192.168.80.204
ssh -o ConnectTimeout=20 -o BatchMode=yes board "hostname; ip -4 addr show eth0"
```

无网线时 `eth0` 会是 `NO-CARRIER`，静态地址仍可写入；插网线后由 systemd-networkd 生效。

### 3.4 组播连通性验证（已实测通过）

多网卡下收发 UDP 组播必须显式绑定组播出口，否则内核按默认路由选口，包走不到媒体口：

```python
# 接收端（board2=.12 / c588=.13）
import socket, struct
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("", 5000))
loc = socket.inet_aton("192.168.70.12")          # 本机组播口地址
s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, loc)
s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
             struct.pack("4s4s", socket.inet_aton("239.255.0.1"), loc))

# 发送端（board，当前 Buildroot 媒体口为 eth1）
s.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, b"eth1\x00")
s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton("192.168.70.11"))
s.sendto(b"hello", ("239.255.0.1", 5000))
```

实测结果（239.255.0.1:5000）：board → board2、board → c588 均为 5/5 包收到，0 丢包。
未绑定出口时两端全部超时，这是后续应用开发必须遵守的约束。

## 4. 排查速查

| 现象 | 检查 |
|---|---|
| 改了 `.network` 没生效 | `networkctl status <ifname>` 看 Network File 是否指向目标配置；`systemctl restart systemd-networkd` |
| Buildroot 板插线后无静态 IP | `no-carrier` 时 networkd 不应用地址；确认链路 LOWER_UP |
| SSH 配断（board/board2） | 上行口与媒体口搞反（见 §2 布局表），走 USB adb 修复（§5.8） |
| 首次进板 / SSH 配断（c588） | 走 USB adb 修复（§5.7），Wi-Fi 兜底只适用于 en588 |
| c588 改了 `S45static-net` 又回退 | 重刷固件会用 `patches/c588-5.10/0003` 里的旧版脚本，需同步补丁（§3.2） |
| c588 首连 SSH banner 超时 / 指纹又变 | dropbear `-R` 按需生成主机密钥（低熵时首连很慢）；rootfs 重刷后 `ssh-keygen -R` 清旧条目 |
| 组播收不到但单播通 | 是否设置 `IP_MULTICAST_IF` / `SO_BINDTODEVICE`；交换机 IGMP Snooping 是否放行 |
| MTL 组播走错口 | `ip route get 239.100.0.1` / `ip route get 224.0.1.129` 的 dev 必须是媒体口 |
| 第二口抢默认路由 | `.network` 中不写 `Gateway=`；组播用 `[Route] Scope=link`，不加默认路由 |

## 5. 本次实测命令完整记录（可复制复用）

以下命令均在操作机执行，`<alias>` 换成 `board` / `board2` / `c588`。

### 5.1 接口勘察（配 IP 前必做）

```bash
# 四要素一次看清：地址、链路状态、路由、networkd 状态
ssh <alias> "ip -4 addr show; echo ---links; ip -o link show; echo ---routes; ip route; echo ---networkd; networkctl status eth0 2>/dev/null | head -n 8"

# 判断某口是否接了组播交换机：先临时加地址再 ping（.network 方式见 §3.3）
ssh <alias> "ip link show <IFNAME>"          # LOWER_UP 才有载波

# 确认配置由哪层管理
ssh <alias> "ls /etc/systemd/network/ 2>/dev/null; ls /etc/NetworkManager/system-connections/ 2>/dev/null; command -v netplan"
```

### 5.2 修改静态 IP

6.1/Buildroot 板（board 与 board2）：经 adb 写入 `/etc/systemd/network/*.network`
（内容见 §3.3 / §5.8），无需重启，`systemctl restart systemd-networkd` 即可：

```bash
A=/mnt/d/source/platform-tools/adb.exe
B=$(base64 -w0 /tmp/20-eth1.network)
$A shell "echo '$B' | base64 -d > /etc/systemd/network/20-eth1.network; \
  chmod 644 /etc/systemd/network/20-eth1.network; sync; \
  systemctl restart systemd-networkd"
```

旧 Ubuntu 镜像的 NM 方式（当前已不适用）保留作历史参考：

```bash
ssh <alias> "nmcli con mod <PROFILE> ipv4.addresses <IP>/24 && \
  nmcli con up <PROFILE> && ip route get 239.100.0.1"
```

c588（Buildroot，无 netplan）：编辑 `/etc/init.d/S45static-net`（双口版本见 §3.2）后重跑，
脚本幂等，不必重启：

```bash
ssh c588 "sh /etc/init.d/S45static-net && ip addr show enP3p49s0 | grep inet"
```

SSH 还没配好时经 adb 做同样的事（§5.7）。

改上行口 IP（会掉线，属于持久化修改）：

```bash
# c588 由 80.204 改 80.199 的方式：改 /etc/init.d/S45static-net 的 addr 后重跑（§3.2）；
# NM 板改 keyfile 或直接：
ssh <alias> "nmcli con mod '<PROFILE>' ipv4.addresses <NEW_IP>/24 ipv4.gateway 192.168.80.254 && nmcli con up '<PROFILE>'"
```

### 5.3 单播连通性（逐台验证媒体口到交换机）

```bash
ssh board  "ping -c 2 -W 2 -I eth1       192.168.70.1"
ssh board2 "ping -c 2 -W 2 -I eth1       192.168.70.1"
ssh c588   "ping -c 2 -W 2 -I enP3p49s0  192.168.70.1"
```

### 5.4 UDP 组播收发测试（239.255.0.1:5000）

接收端先起、发送端后发。关键点：两端都必须把组播出口绑到 70.x 媒体口。

接收端（board2=.12 / c588=.13，后台跑 12 秒）：

```bash
ssh board2 "python3 -c '
import socket,struct
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
s.bind((\"\",5000))
loc=socket.inet_aton(\"192.168.70.12\")   # c588 用 192.168.70.13
s.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_IF,loc)
s.setsockopt(socket.IPPROTO_IP,socket.IP_ADD_MEMBERSHIP,struct.pack(\"4s4s\",socket.inet_aton(\"239.255.0.1\"),loc))
s.settimeout(12)
try:
    for i in range(5):
        d,a=s.recvfrom(1024); print(\"RECV\",i,a,d.decode())
except socket.timeout: print(\"TIMEOUT\")
' > /tmp/mc_recv.log 2>&1 &"
```

发送端（board，绑 eth0）：

```bash
ssh board "python3 -c \"
import socket
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET,socket.SO_BINDTODEVICE,b'eth0\x00')
s.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_IF,socket.inet_aton('192.168.70.11'))
for i in range(5): s.sendto(('hello-%d'%i).encode(),('239.255.0.1',5000))
print('sent')\""
```

收结果：

```bash
sleep 12; ssh board2 "cat /tmp/mc_recv.log"   # 期望 5 行 RECV；TIMEOUT 即出口没绑对
```

### 5.5 SSH 别名/密钥迁移（c588 �名过程，供将来换板参考）

```bash
# 1. 板上改 IP（见 5.2）后，本地改 ~/.ssh/config 的 Host 行与 HostName
# 2. 密钥同步改名（保留原私钥权限 600）
mv ~/.ssh/board2 ~/.ssh/c588
ssh-keygen -y -f ~/.ssh/c588 > ~/.ssh/c588.pub
sed -i 's|IdentityFile ~/.ssh/board2|IdentityFile ~/.ssh/c588|' ~/.ssh/config
# 3. 验证
ssh -o ConnectTimeout=8 c588 "hostname; ip -4 addr show eth0 | grep inet"
```

> 迁移/改名只动本地文件，板上 `authorized_keys` 需另行部署；若重刷固件或本地缺 `.pub`
> （用 `ssh-keygen -y -f ~/.ssh/c588 > ~/.ssh/c588.pub` 补生成），走 §5.7 用 adb 上板。

### 5.6 板上禁用 conda 自动加载（c588 已配置，同类板可复用）

```bash
ssh <alias> "sed -i '/# >>> conda initialize >>>/,/# <<< conda initialize <<</{ /# >>> conda initialize >>>/!{/# <<< conda initialize <<</!s/^\\([^#]\\)/# \\1/} }' ~/.bashrc"
# 验证：登录 shell PATH 中不应再出现 miniconda
ssh <alias> "bash -lc 'echo PATH=\$PATH; command -v conda || echo conda-未加载'"
```

### 5.7 c588（Buildroot）经 adb 的初始化实录（2026-11-23，重刷后首次进板）

新刷机的 c588 只配了上行口、没有 SSH 公钥，USB adb（Windows adb.exe，WSL2 下直接执行
interop）是唯一入口。设备串号 `1a376f6a5859ec23`；adb 在 Windows D 盘，WSL 路径为
`/d/source/platform-tools/adb.exe`（`ls` 看不到属正常）。

**1. 连接与勘察**

```bash
A=/d/source/platform-tools/adb.exe
$A version; $A devices -l            # 偶发 WSL vsock 报错：$A kill-server 后重试
$A shell "hostname; uname -r; ip addr show eth0; ip -o link; ip route"
$A shell "cat /etc/init.d/S45static-net; cat /etc/dhcpcd.conf | grep deny"
$A shell "ps | grep -iE 'dropbear|sshd'; ls -la /root/.ssh 2>&1"
```

实测状态：Buildroot 2026-11-23 镜像 / 5.10.226；eth0（板载 GMAC，rk_gmac-dwmac）已由旧版
`S45static-net` 配好 192.168.80.199，但媒体口 enP3p49s0（PCIe r8168）未拉起、无地址，
`/root/.ssh` 不存在。

**2. 媒体口静态 IP 落盘到板上**

板上 busybox 无 heredoc 便利条件，用 base64 单行传输最稳（本地先按 §3.2 改好新脚本）：

```bash
B64=$(base64 -w0 /tmp/S45static-net.new)
$A shell "echo '$B64' | base64 -d > /etc/init.d/S45static-net"
$A shell "chmod 755 /etc/init.d/S45static-net; sync; md5sum /etc/init.d/S45static-net"
# 与本地 md5sum 比对一致后，复跑一次脚本并验证：
$A shell "sh /etc/init.d/S45static-net; ip -4 addr show enP3p49s0 | grep inet"
$A shell "ip route get 239.100.0.1; ip route get 224.0.1.129"
$A shell "ping -c 2 -W 2 -I enP3p49s0 192.168.70.1"   # 交换机管理 IP，通
```

**3. SSH 免密部署（dropbear 板侧 + 本地密钥）**

```bash
ssh-keygen -y -f ~/.ssh/c588 > ~/.ssh/c588.pub        # 私钥已有，补公钥
PUB=$(cat ~/.ssh/c588.pub)
$A shell "mkdir -p /root/.ssh; chmod 700 /root/.ssh; echo '$PUB' >> /root/.ssh/authorized_keys; chmod 600 /root/.ssh/authorized_keys"
$A shell "ls -ld /root /root/.ssh; cat /root/.ssh/authorized_keys"
```

`~/.ssh/config` 的 `Host c588` 段沿用 §5.5（HostName 192.168.80.199，User root，
IdentityFile ~/.ssh/c588，IdentitiesOnly yes，StrictHostKeyChecking accept-new）。

**4. 首连的两个已知坑**

- dropbear 带 `-R`：主机密钥不随镜像提供，**首次连接时才按需生成**，低熵下首连常在
  banner exchange 超时；等十几秒重试即可，密钥落盘 `/etc/dropbear/` 后不再慢。
- 重刷镜像后板上主机密钥变化，本地 known_hosts 会报 `REMOTE HOST IDENTIFICATION HAS CHANGED`：

```bash
ssh-keygen -R 192.168.80.199
ssh -o ConnectTimeout=20 -o BatchMode=yes c588 "whoami; hostname; uname -r"
# 期望直接输出 root / rk3588-buildroot / 5.10.226，BatchMode 证明确实免密
```

验证结果（2026-11-23 实测）：`ssh c588` 免密成功；eth0=192.168.80.199/24 + 默认路由，
enP3p49s0=192.168.70.13/24，239/8、224/8 两条 on-link 均走媒体口。

> 本节改动都在板上 rootfs；固件内的 `S45static-net`（见补丁 0003）已是同款双口版本，重刷不回退。

### 5.8 6.1/Buildroot 板（board 与 board2）经 adb 初始化

两板均刷 6.1/Buildroot（`VERSION=-g78e295a45`），网络层是 `systemd-networkd`，
不是 c588 的 `S45static-net`，也不是 Ubuntu 的 NetworkManager。

**board**（管理口 192.168.80.202）：

1. 镜像内 `/etc/systemd/network/10-eth0.network` 已含 80.202/24、网关与 DNS
   （另有 `DHCP=ipv4`），无需改写；
2. 板侧写入 `/root/.ssh/authorized_keys`，内容为本机公钥 `~/.ssh/board.pub`，
   目录 700、文件 600；
3. 本地 `~/.ssh/config` 的 `Host board` / `IdentityFile ~/.ssh/board` 保持不变；
4. 重刷后清理旧主机密钥：`ssh-keygen -R 192.168.80.202`。

**board2**（管理口 192.168.80.204，媒体口 192.168.70.12）：

1. 改写 `/etc/systemd/network/10-eth0.network` 为 80.204/24 + 网关 + DNS
   （去掉镜像自带的 `DHCP=ipv4`）；
2. 新增 `/etc/systemd/network/20-eth1.network`：70.12/24 + `239/8`、`224/8`
   on-link 路由，不设网关（内容见 §3.3）；
3. 写入 `/root/.ssh/authorized_keys`，内容为本机公钥 `~/.ssh/board2.pub`，
   目录 700、文件 600；
4. 本地 `~/.ssh/config` 的 `Host board2` / `IdentityFile ~/.ssh/board2` 保持不变；
5. 重刷后清理旧主机密钥：`ssh-keygen -R 192.168.80.204`。

所有文件写入后用 base64 单行传输，md5 与本地一致；`sync` 落盘。
本次写入时两板网线未插，`eth0`/`eth1` 均为 `NO-CARRIER`，静态地址尚未出现在
`ip addr`，插线后由 systemd-networkd 生效。验证免密：

```bash
ssh -o ConnectTimeout=20 -o BatchMode=yes board  "whoami; hostname; uname -r"
ssh -o ConnectTimeout=20 -o BatchMode=yes board2 "whoami; hostname; uname -r"
```

## 6. c588 debian+xfce 固件（自构建，2026-12-07 起）

c588 已刷自构建镜像（`output/releases/DEBIAN/update.img`，bullseye arm64 +
xfce4/lightdm，内核仍是 5.10.226，hostname 为 `linaro-alip`）。Buildroot 时代的
`S45static-net` 在此镜像中不存在，网络改由 NetworkManager 管理：

- `NetworkManager` active，`systemd-networkd` inactive；
  `/etc/network/interfaces` 只是空桩。排查时先看 `nmcli con show`。
- SSH 是 openssh-server（不再是 dropbear）；Debian 默认 root 只允许密钥登录，
  做法与原来一样：`authorized_keys`（600）+ 目录（700）。

双口静态配置（已验证，keyfile 持久化，重启不丢）：

```bash
A=/mnt/d/source/platform-tools/adb.exe
$A shell "nmcli con add type ethernet ifname eth0 con-name eth0-up \
  ipv4.method manual ipv4.addresses 192.168.80.199/24 \
  ipv4.gateway 192.168.80.254 ipv4.dns 114.114.114.114"
$A shell "nmcli con add type ethernet ifname enP3p49s0 con-name mcast \
  ipv4.method manual ipv4.addresses 192.168.70.13/24 ipv4.never-default yes"
$A shell "nmcli con mod mcast +ipv4.routes '239.0.0.0/8' +ipv4.routes '224.0.0.0/8'"
$A shell "nmcli con up eth0-up && nmcli con up mcast"
```

要点与 Buildroot 时一致：默认路由只在上行口，媒体口 `never-default` +
两条 on-link 组播路由。验证同样用 `ip route get 239.100.0.1` /
`224.0.1.129` 看 dev 是否为 `enP3p49s0`，再 `ping -I` 两个网关。

SSH 部署与 Buildroot 时相同（adb 传公钥，`ssh-keygen -R` 清旧主机密钥后
`BatchMode` 验证），本地 `Host c588`（80.199）与密钥 `~/.ssh/c588` 保持不变。
