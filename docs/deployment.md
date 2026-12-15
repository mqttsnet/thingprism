# 部署与访问：手机、局域网和外网

ThingPrism 的 Docker 版和桌面版都是**服务端**：作品、账号、发布和数据都在那台机器上。iOS 和 Android 应用只是壳，连接一台服务端，显示它在 `/m/` 提供的手机界面，本身不保存数据、不运行任何业务。所以要让手机用起来，只需要回答一个问题：**手机通过哪个地址访问服务端**。本文给出三种做法：同一局域网直连、Tailscale 组网、Nginx 反向代理加 HTTPS 域名。参见[架构](architecture.md)的「运行形态」。

## 手机怎么连上

在 App 的连接页有两种方式：

1. **扫码配对**（推荐）：在电脑上打开 ThingPrism 的「设置 → 个人 → 手机 App」，选一个手机能访问到的地址，点「生成二维码」，用 App 的「扫码连接」或系统相机扫码。App 记住这台服务器并直接登录，不用在手机上输入地址和密码。二维码 10 分钟内有效，只能用一次；配对的手机出现在「账号安全 → 登录设备」里，标为手机 App，可以单独退出。扫不了码时，把页面上的配对链接发到手机，粘贴进 App 的地址栏。
2. **输入地址，用账号登录**：在地址栏填写服务端的地址（域名、局域网地址或 Tailscale 地址），然后用邮箱和密码登录（开启了两步验证的账号再输入验证码）。

「手机 App」页列出的地址有四种：

| 地址 | 来源 | 适合 |
| --- | --- | --- |
| 对外地址 | `THINGPRISM_PUBLIC_URL` | 任何地方，HTTPS |
| 局域网 | 这台电脑的私有 IPv4 地址加手机端口（桌面版、源码运行，打开「允许手机连接」后） | 和电脑在同一个 Wi-Fi |
| Tailscale | 这台电脑在 100.64.0.0/10 里的地址加手机端口（同上） | 装了 Tailscale 的手机，在哪里都行 |
| 当前地址 | 你在电脑上打开这个页面用的地址（不是 127.0.0.1 时） | 和你的电脑访问方式一样 |

## 安全须知

- **局域网和 Tailscale 的 `http://` 地址，ThingPrism 本身不加密。** 在局域网里，同一网络的人可以看到传输的内容；Tailscale 会加密整条隧道，所以在 Tailscale 里用 HTTP 是安全的。只在信任的网络里打开「允许手机连接」。
- **不要把桌面版或 Docker 的端口直接映射、转发到公网。** 需要在外面用时，走 Tailscale，或者在前面放 Nginx 并配置 HTTPS（下文）。
- 配对码只存摘要，一次有效、10 分钟过期，按用户和来源地址限流；生成、失败和退出都写入安全日志。

## 同一局域网

**桌面版**：超级管理员在「设置 → 个人 → 手机 App」打开「允许手机连接」。服务端会在这台电脑的所有网络上另开一个端口（默认 8736，可以改），不用重启；关掉后端口立刻关闭。桌面窗口仍然走本机的随机端口，不受影响。端口被占用时页面会说明，换一个即可。页面随后列出这台电脑的局域网地址，例如 `http://192.168.1.20:8736`，生成二维码就能扫。

源码直接运行（`thingprism all`）和桌面版一样，也有这个开关。

**Docker**：容器默认只监听本机。在局域网里用时，启动前设置 `THINGPRISM_BIND=0.0.0.0`：

```bash
THINGPRISM_BIND=0.0.0.0 docker compose -f deploy/compose/compose.yaml up -d
```

然后在电脑上用局域网地址打开 ThingPrism（例如 `http://192.168.1.20:8736`），「手机 App」页会把它列为当前地址。Docker 部署没有「允许手机连接」开关：手机能否连接由端口映射和域名决定。

## Tailscale

[Tailscale](https://tailscale.com) 把你的设备连成一个加密的私有网络，手机在外面也能像在家一样访问服务端，不用开放公网端口。

1. 在服务端那台机器和手机上都安装 Tailscale，登录同一个账号（tailnet）。
2. **桌面版**：打开「允许手机连接」。「手机 App」页会列出这台电脑的 Tailscale 地址（标为 Tailscale，形如 `http://100.101.102.103:8736`），选它生成二维码。
3. **Docker**：用 `THINGPRISM_BIND=0.0.0.0`（或只绑定 Tailscale 地址：`THINGPRISM_BIND=100.101.102.103`）启动，然后在电脑上用 Tailscale 地址打开 ThingPrism，再生成二维码。容器里看不到宿主机的 Tailscale 地址，所以要用这个地址打开页面，它才会作为当前地址出现。

**想要 HTTPS 和固定的名字**：用 `tailscale serve` 把服务端发布成 `https://<机器名>.<tailnet>.ts.net`（证书由 Tailscale 签发，只有你的 tailnet 能访问）：

```bash
# 桌面版：发布手机端口（先打开「允许手机连接」）；Docker：发布映射出来的 8736
tailscale serve --bg 8736
tailscale serve status        # 显示 https://<机器名>.<tailnet>.ts.net
```

Docker 部署再设置 `THINGPRISM_PUBLIC_URL=https://<机器名>.<tailnet>.ts.net` 和 `THINGPRISM_COOKIE_SECURE=true`，重建容器。「手机 App」页会把它列为对外地址。

## Nginx 反向代理（域名 + HTTPS）

有公网服务器或家里有公网 IP 时，用 Nginx 在前面终止 HTTPS，再转发给 ThingPrism。下面以 `thingprism.example.com` 为例，证书用 Let's Encrypt（certbot）申请。

```nginx
server {
    listen 80;
    server_name thingprism.example.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    http2 on;
    server_name thingprism.example.com;

    ssl_certificate     /etc/letsencrypt/live/thingprism.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/thingprism.example.com/privkey.pem;

    # 素材上传的上限，和 THINGPRISM_MAX_UPLOAD_MB（默认 512）一致。
    client_max_body_size 512m;

    location / {
        proxy_pass http://127.0.0.1:8736;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 300s;
        proxy_send_timeout 300s;
    }
}
```

ThingPrism 这边设置：

```bash
THINGPRISM_PUBLIC_URL=https://thingprism.example.com   # 「手机 App」页的对外地址，第三方登录的回调地址
THINGPRISM_COOKIE_SECURE=true                          # 登录 Cookie 只走 HTTPS
THINGPRISM_FORWARDED_ALLOW_IPS=172.16.0.0/12           # 信任 Nginx 传来的访客地址，见下
```

- **Docker**：把这三行写进 `deploy/compose/compose.yaml` 同目录的 `.env`（或启动前 `export`），端口保持只监听本机（不设 `THINGPRISM_BIND`），`docker compose up -d` 重建容器。Nginx 装在宿主机上时，容器看到的来源是 Docker 网关（通常在 `172.16.0.0/12` 里），所以 `THINGPRISM_FORWARDED_ALLOW_IPS` 填这个网段或网关地址；Nginx 也在容器里时，填它所在的 Docker 网络。不设置的话，安全日志和按地址的登录限流会把所有访客都算成 Nginx 一个地址。
- **桌面版**：打开「允许手机连接」，Nginx 的 `proxy_pass` 指向 `http://127.0.0.1:<手机端口>`。桌面版不读取上面的环境变量：在电脑上通过域名打开一次 ThingPrism，「手机 App」页会把域名列为当前地址，用它生成二维码即可。桌面电脑一般没有公网地址，更常见的做法是上面的 Tailscale。
- 改完后打开 `https://thingprism.example.com/api/health`，看到 `"status": "ok"` 即可。手机 App 里填 `https://thingprism.example.com`，或者扫码。

## 常见问题

- **手机提示连不上**：手机和服务端不在同一个网络；桌面版没有打开「允许手机连接」，或者电脑的防火墙拦住了端口（macOS 第一次打开时会询问是否允许接入，选允许）；Docker 只监听了 127.0.0.1。
- **扫码后提示配对码无效或已过期**：二维码超过 10 分钟或已经用过，在电脑上重新生成。
- **iOS 第一次连接局域网地址时询问「本地网络」权限**：选允许，否则 App 访问不到局域网里的服务端。
