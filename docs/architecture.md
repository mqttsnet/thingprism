# ThingPrism 架构

ThingPrism 是 MqttsNet 社区的开源 AI 账号中枢，仓库为 `mqttsnet/thingprism`。它把许多 AI 账号放在一处：额度、号池、每个账号自己的代理和独立空间、同时开多个官方工具的窗口，以及给其他应用用的网关。本文描述已经实现的部分：运行形态、进程分工、数据和安全边界、技术栈和验证方式。

## 几条不变的规则

设计里的很多取舍来自下面几条，改动时先看它们：

1. **登录只有一处。** 订阅账号的登录由官方程序或官方网站完成，保存在那台电脑上、这个账号自己的目录里。ThingPrism 不读取、复制、上传或记录其中的令牌和 Cookie。
2. **订阅账号只通过官方工具使用。** 网关只用 API Key，从不使用订阅账号的登录。
3. **代理不会退化成直连。** 账号绑定的代理连不上，或者出口换了国家，启动和请求都会失败并说明原因。
4. **不知道就说不知道。** 额度和用量只来自厂商自己的数字，读不到时显示未知，不显示 0，也不估算。
5. **不改变网站能看到的设备特征。** 不做指纹伪装、反检测、验证码处理、抓取或私有聊天协议。
6. **每个原因都有编号。** 状态、拒绝和错误是带编号和参数的 `Reason`（`core/reasons.py`），界面按编号翻译成中文或英文。

## 运行形态

服务端以 Docker 镜像交付，同一套服务端和前端也打包成桌面应用：

| 形态 | 进程 | 数据 | 适用场景 |
| --- | --- | --- | --- |
| **桌面应用** | Tauri 2 壳和内置的 `thingprism all`，WebView 加载它提供的界面 | SQLite 和系统应用数据目录 | 在自己的电脑上管理账号、启动官方工具 |
| **个人模式** | 一个容器，`thingprism all` | SQLite（WAL）和 `/data` 卷 | 一个人，或只用网关 |
| **团队模式** | 一个容器和 PostgreSQL | PostgreSQL 和 `/data` 卷 | 多人共用一台服务器 |
| **另一台电脑** | `thingprism runner`，主动连接服务端 | 只有账号目录和窗口记录 | 在别的电脑上启动官方工具 |

移动 App（`apps/mobile`）只是客户端：连接上面任意一种服务端，显示它的网页界面（760 px 以下是手机布局 `apps/web/src/app/phone/`），手机上不保存数据。

```text
        浏览器 · 桌面 WebView · 手机 App                 你的其他应用
                   │ HTTP，SSE（/live）                      │ /v1、/mcp，应用密钥
   ┌───────────────▼─────────────────────────────────────────▼───────────┐
   │ thingprism all                                                      │
   │   api        账号、号池、代理、窗口、用量、网关、团队、日志         │
   │   后台线程   读额度、检测代理、看护窗口、统计用量、发邮件、清理     │
   │   内置 runner  服务所在的这台电脑                                   │
   └───────┬───────────────────────────┬─────────────────────────────────┘
           │ SQLite / PostgreSQL       │ 命令与回报（进程内，或 HTTP 长轮询）
           ▼                           ▼
         数据库              runner：官方工具的目录、登录、进程和终端
                                       │ 每个窗口自己的本机中继
                                       ▼
                              账号的代理 ──► AI 厂商
```

**启动命令**（`cli.py`）：`all` 和 `api` 启动同一个服务进程（`THINGPRISM_EMBEDDED_RUNNER=false` 时不带内置 runner）；`runner --join <链接>` 把这台电脑连接到别处的服务端，`runner` 为连接过的所有服务端工作；`migrate`、`backup`、`restore` 见[更新与维护](release-maintenance.md)；`users` 在服务器上列出用户、重置密码、调整平台角色和关闭两步验证；`openapi` 写出接口契约；`relay` 由 runner 自己调用。

**桌面应用的进程**（`apps/desktop/`）：

- 服务端和前端用 PyInstaller 冻结成一个可执行文件（sidecar）。壳在 `127.0.0.1` 的空闲端口启动它，先显示启动页，健康检查通过后打开服务地址；首次运行直接带上初始化令牌。
- 壳持有 sidecar 的标准输入（`--exit-on-stdin-close`）。壳退出、崩溃或被强杀时管道关闭，服务端自行退出，不会留下占着数据库的进程。
- 页面只得到几项 Tauri 权限：发系统通知、设置图标上的数字、应用内更新的四个命令。没有 shell，没有文件访问。
- 新窗口链接交给系统浏览器，`mailto:` 交给邮件应用，下载保存到「下载」文件夹并告诉页面存到了哪里。

构建、签名、应用内更新和各系统的差别见 [apps/desktop/README.md](../apps/desktop/README.md)。

## 代码怎么分

服务端是一个 Python 包 `server/src/thingprism/`：

| 目录 | 职责 | 可以依赖 |
| --- | --- | --- |
| `core/` | 配置、数据库、迁移、加密、脱敏、原因编号、步骤日志、实时事件 | 谁也不依赖 |
| `integrations/` | 对外的一切：AI 厂商、代理、IP 质量、模型协议、工具设置、邮件、第三方登录、网页请求 | `core` |
| `runner/` | 在用户电脑上做事：账号目录、登录、启动和停止官方工具、终端 | `core`、`integrations` |
| `modules/<名字>/` | 业务：`api.py`、`service.py`、`models.py`、`schemas.py` | 以上全部；其他模块只能通过 `service` 或 `schemas` |

`server/tests/test_architecture.py` 检查这些边界。

| 模块 | 负责 |
| --- | --- |
| `accounts` | 账号、登录流程、额度、两步验证码、冷却 |
| `pools` | 号池、选号规则、换号记录、授权 |
| `instances`、`folders` | 工作窗口、会话历史、文件夹记住的账号 |
| `devices` | 电脑、它们的工具，谁能用哪台电脑（所有对电脑的操作都经过 `devices.service` 的同一个检查） |
| `proxies` | 代理、检测、出口和质量 |
| `gateway`、`mcp` | 给其他应用的模型接口和 MCP，应用密钥，访问令牌 |
| `toolkit` | 技能、MCP 服务器和指令 |
| `usage`、`activity`、`live`、`todo` | 用量统计、正在发生什么、实时事件、待办 |
| `transfer` | 账号的导出和导入文件 |
| `identity`、`workspace`、`admin`、`audit` | 用户和会话、工作区和成员、平台管理、操作记录和安全日志 |
| `notifications`、`logs`、`diagnostics`、`updates` | 通知和邮件、运行日志、诊断包、更新检查 |

前端（`apps/web/src/`）是 Vue 3 单页应用：`app/` 是启动、路由、登录和外框；`features/<名字>/` 一个目录一块功能，`routes.ts`、`search.ts`、`shell.ts`、`messages.ts` 会被自动找到，不需要中央清单；`providers/<id>/` 只放某一家厂商才有的界面；`shared/` 是控件、图标、动效、接口客户端和工具函数。

### 一家厂商不影响另一家

- 服务端每家厂商（每个工具、API 或网站）有自己的目录 `integrations/providers/<id>/`，导出一个 `PROVIDER`。注册表（`registry.py`）自己发现它们；某一家加载失败时只少它一家，其他照常。
- `Provider`（`base.py`）是一组可选的能力：检测、登录、隔离、启动、额度、用量、会话、工具设置。没有的能力是 `None`，界面就不显示。核心代码和页面从不判断「是不是某家」。
- 厂商目录只能引用 `base.py` 和 `common/`，不能互相引用。`test_provider_rules.py` 和 `apps/web/src/providers/registry.test.ts` 检查这一点。
- `vendors.py` 是公司（OpenAI、Claude、Google……）。人按公司认账号：一个账号只加一次，同一公司下的几种用途是它的几个登录（`accounts.identity_id` 相同的行）。

## 账号和登录

- **登录**（`accounts/sign_ins.py`、`runner/signing.py`）：服务端建一个登录流程，由选定的那台电脑运行官方程序。支持哪几种方式由厂商决定：浏览器、复制链接、设备码、API Key、这台电脑上已有的登录。官方程序给出的链接和设备码显示在页面上；贴回来的回调地址先检查，再交给官方程序。
- **账号目录**（`runner/instances/profiles.py`）：每个账号在 `~/.thingprism/a/<8 个字符>/` 有自己的目录，例如 Codex 的 `CODEX_HOME`、Claude Code 的 `CLAUDE_CONFIG_DIR`。登录和设备标识只属于这个账号；历史、技能和设置链接到工具原来的目录，所以换号后接着原来的会话（`providers/common/links.py`）。
- **额度**：由官方程序在那台电脑上报告，后台每 5 到 60 分钟读一次（可设置），记录读取时间；旧数字会标明。
- **API Key** 在保存前先向厂商要一次模型列表。Key 只在填写它的那个地址使用；互联网上的地址必须是 HTTPS。
- **两步验证密钥** 加密保存，只给出当前的 6 位验证码。

## 号池

`pools/policy.py` 是纯计算：输入账号的情况和当前时间，输出用哪个账号和原因，不接触数据库、时钟和厂商。页面、启动、运行中的窗口和网关都通过 `pools.service.pick` 提问，所以答案一致。

- 选号方式：剩余最多、快重置先用、按顺序、轮流。先排除不能用的（停用、要登录、代理有问题、冷却中、低于门槛），主力都不能用时才用备用。
- 额度不够时自动换、先问，或只提醒。换号只依据刚读到的数字；每次换号都写下从谁到谁和原因，可以换回。
- 同一个对话尽量留在同一个账号上，以保留厂商那边的缓存。
- 成员只能用分给自己的号池和自己的号池。网关号池里，一个 Key 可以只对某个模型冷却，其他模型照常使用。

## 工作窗口

服务端决定并记录，电脑执行（`modules/instances` 与 `runner/instances`）：

1. 操作立即把窗口设为「启动中」「换号中」或「停止中」，并发出命令；窗口绑定的账号只在新账号真正打开之后才改变。
2. runner 准备：找到工具（先看用户自己选的路径，再问登录 shell 的 `PATH`）、检查账号目录、启动代理中继、向官方程序确认登录的是谁。准备不影响还开着的窗口。
3. 打开：命令行工具在终端里运行一个写好的脚本，桌面应用带自己的数据目录启动。环境变量取自用户的登录 shell，去掉会指向别的登录的变量，再加上账号目录、代理和时区。
4. 认进程用「进程号 + 启动时间 + 目录」。系统说不清时状态是「未知」，既不当作在运行，也不去结束它。
5. 每个窗口一把锁，每个目录一把锁：点两次不会开两个窗口。

窗口的进程和代理中继独立于 ThingPrism：重启或更新之后，开着的窗口继续运行并被重新认出。

**服务端与电脑之间的协议**（`runner/protocol.py`，版本 `PROTOCOL`，两边必须相同）：电脑主动询问有没有命令（长轮询），对每个命令回答一次或多次，另外报告没人问起的事（窗口关了、会话空闲了、日志）。命令有编号，只做一次；回答重复发送直到送达。远端电脑主动连接，可以在 NAT 之后。内置 runner 走同样的代码，只是不经过 HTTP。

## 代理

- **本机中继**（`integrations/proxies/relay.py`）：官方工具不都会登录代理或使用 SOCKS5，给它们的参数又会出现在进程列表里。所以每个窗口连接本机的一个小进程，真实地址和密码只在它那里。上游支持 HTTP、HTTPS 和 SOCKS5，域名交给代理解析。中继没有通往目标的直连代码，代理坏了只会失败。
- **检测**（`modules/proxies`）：经过中继访问各家官方地址，并询问出口地址（`THINGPRISM_PROXY_CHECK_URL`）。一次失败不算，连续三次才算连不上；从没连上过的一次就算。出口换到同一国家的另一个地址静默接受，换了国家要等人确认。
- **质量**：可以选择评分网站（`integrations/ip_quality/`），只发送 IP 地址，结果总是带着来源。
- 时区和语言默认跟着出口走，也可以为账号单独设置。

## 网关

`POST /v1/chat/completions`、`/v1/responses`、`/v1/messages` 和 `GET /v1/models`，由应用自己的密钥决定工作区、号池、可用模型和每月 Token 上限。

- **协议转换**（`integrations/llm/`）：三种协议各自读写同一个中间形状，两两转换不用单独写。应用和厂商用同一种协议时原样转发，只在旁边读取用量和错误。各家的差别写在厂商目录的 `gateway.py`。
- **换下一个账号**（`gateway/routing.py`、`serving.py`）：先按用户给模型排的顺序，再问号池。限流、余额不足或出错时换下一个，但只在应用还没收到任何内容时；请求记录写下走了谁、为什么。
- **谁能连**：默认只有这台电脑；「同一网络」另开一个只有 `/v1` 和 `/mcp` 的端口（端口号加一）；「通过服务器」需要 `THINGPRISM_PUBLIC_URL`。
- 只保存时间、模型、走了谁和 Token 数，不保存对话内容。

`/mcp` 是 MCP 服务（`modules/mcp`）：成员用访问令牌以自己的角色连接，应用用密钥连接且只能查看；工作区公开的 MCP 服务器也在这里提供。

## 把电脑连接到服务端

容器里的服务端没有官方工具，也不会附带它们，所以 OpenAI、Claude 这些账号要登录在自己的电脑上。

1. 「电脑 → 连接电脑」生成一个链接：一次有效，十分钟。服务端只保存连接码的指纹和加密后的应答密钥（`modules/devices/pairing.py`）。
2. 桌面应用或 `thingprism runner --join <链接>` 先显示服务器、工作区和它将能做什么，得到同意后换取自己的令牌（`runner/joining.py`）。这台电脑属于生成链接的人。
3. 每个服务端有自己的目录（`~/.thingprism/s/<编号>/`）和自己的进程（`runner/workers.py`）：一个服务端看不到另一个的窗口。断开时说明哪些账号的登录还留在电脑上；被断开的电脑用新链接可以回到原来的目录。

**没有 HTTPS 时**：不在自己网络里的地址直接拒绝。在自己的网络里不发送令牌，每条消息用从令牌派生的密钥封好（AES-GCM，`core/channel.py`、`devices/sealed_requests.py`）：旁听的人读不到内容，占用了服务器地址的另一台机器也不能给这台电脑下命令。回答只对它的那个请求有效；每次打招呼开始新的一轮，一轮里每个请求只算一次，录下来重发没有用。页面本身若用 HTTP 打开，上面的连接码仍然看得到，所以能用 HTTPS 时请用 HTTPS。

版本不同的电脑会说明该更新哪一边；电脑的时间不准时会提示，它报告的时间换算成服务端的时间。

## 团队

- **订阅账号属于登录它的人**（`accounts.owner_id`），号池、窗口、会话和用量也跟着他。包括所有者和管理员在内，别人在列表、合计、日志、导出和 MCP 里都看不到，只能看到这个人有几个私人账号。`tests/test_privacy.py` 以管理员身份走遍每个页面和每个 MCP 工具来检查这一点。
- **API Key 属于工作区**，由管理员管理。
- **共享**（`modules/sharing`）：API Key 的号池、代理、公司买的席位、技能和 MCP 分给具体的人。个人订阅不能共享。成员看得到分给他的代理的名称和国家，看不到地址和密码。收回后立即停用，绑定它的账号停下并说明原因，不会直连。
- **席位**由拿到它的人登录和使用，名称、到期日和收回归团队。
- **上限**（`usage/limits.py`）：每人每月的 Token 上限，到 80% 和用完时提醒；用完后停止或只提醒，由工作区决定。
- **移出或离开**（`workspace.service.on_member_removed`）：在一个事务里收回密钥、号池、代理、席位、窗口和电脑，任何一处失败就整个不做；还要到厂商后台做的事列给管理员。

## 用量

`usage_records` 每行是模型的一次回答，分输入、缓存读取、缓存写入、输出和思考，来自网关的响应和官方工具自己的会话文件（runner 增量读取，只上报数字、模型、时间和项目文件夹）。

- 每条记录有来源和编号，同一条只算一次；经过自己网关的工具会被两边看到，以网关的为准。
- 归属按当时在运行的窗口判断，会话中途换号会分开计算；说不清的记为「未归属」。
- 没有费用：只统计 Token，不换算价格。

## 实时事件

`GET /api/workspaces/{id}/live`（SSE，`core/live.py`）把工作区里发生的事告诉开着的页面。事件在事务提交之后发出，回滚就不发；跟随表的变化由 `core/live_rows.py` 自动发出。事件只是提示：在内存里保留两分钟，页面可能错过时会收到 `live.again` 并重新读取。每个事件都带着需要的权限，不含密钥和对话内容。

## 数据

- 默认 SQLite（WAL，数据目录里的 `thingprism.db`），`THINGPRISM_DATABASE_URL` 换成 PostgreSQL。每个工作区级的表都有 `workspace_id`，每条查询都按它过滤。ID 是 UUIDv7，时间是带时区的 UTC。
- 会话在路由返回之前提交（`core.db.DB`），所以响应到达时数据已经在库里。
- 迁移只向前，全部待执行的迁移是一个事务，启动前检查数据库是否属于这条历史，SQLite 先备份。见[更新与维护](release-maintenance.md)。

| 数据目录里的内容 | 说明 |
| --- | --- |
| `thingprism.db` | SQLite 数据库 |
| `secret-key` | 自动生成的服务密钥（没有通过环境变量或文件提供时） |
| `backups/` | 迁移前的自动备份和 `thingprism backup` 的文件 |
| `logs/` | 技术日志，每个进程一个文件，JSON 行，7 天、最多 50 MB |
| `.thingprism/`（用户主目录，容器里是 `/data`） | 账号目录 `a/`、桌面窗口数据 `d/`、运行中的窗口 `run/`、连接过的服务端 `s/`；`THINGPRISM_RUNNER_DIR` 可以改 |

## 安全

- **登录**：密码用 Argon2，会话用 Cookie，写操作要带 `X-CSRF-Token`。可选 Google 和 GitHub（授权码加 PKCE，`state` 封在短期 Cookie 里，只读取账号 ID、已验证邮箱和名称）。两步验证支持验证器和一次性恢复码。登录、注册和验证码都有频率限制，安全日志记录登录和平台管理。
- **角色**：工作区角色是所有者、管理员、成员、只读；权限目录在 `modules/workspace/permissions.py`，每条路由检查一项权限，并声明它属于哪个功能（`accounts`、`gateway`），没有开通时返回 `feature_disabled`。平台角色（超级管理员、平台管理员、用户）只管这台服务器：用户、注册方式和各工作区的功能与上限，看不到工作区的内容。
- **电脑**：电脑属于连接它的人，别人只能看到名称。能看、能启动、能管理分别授权，所有操作经过 `devices.service` 的同一个检查。服务自己所在的电脑属于整个工作区。令牌只以摘要保存在服务端，在电脑上放在只有本人能读的文件里；断开、移出成员或改为只读后立即失效。
- **密钥**（`core/crypto.py`）：API Key、代理密码、邮件密码和两步验证密钥各用一个随机数据密钥加密（AES-GCM），数据密钥再由 `THINGPRISM_SECRET_KEY` 派生的密钥加密，并绑定到所在的行。之后只显示结尾几位。
- **脱敏**（`core/redact.py`）：日志、导出、官方程序的输出和意外错误都经过同一处，去掉密钥、令牌、网址参数、邮箱和主目录名。对话内容从不写入日志。
- **用户填写的地址**（`integrations/web/addresses.py`）：模型服务、MCP 服务器、代理和回调地址共用一条规则。链路本地地址和云服务器的元数据地址永远不允许；本机和内网地址由 `THINGPRISM_ALLOW_PRIVATE_ADDRESSES` 决定，默认允许，`compose.team.yaml` 里关闭，因为多人共用的服务器不该让某个工作区探查运营者的内网。域名只解析一次，每个地址都要允许，连接固定到检查过的地址。
- **反向代理**：代理要在 `X-Forwarded-For` 里追加访客地址（不能照抄访客自己发来的），并把 `THINGPRISM_FORWARDED_ALLOW_IPS` 设为代理的地址。没有这样设置时，只对「这台电脑」或「同一网络」开放的网关不会回答代理后面的任何人，MCP 也不提供会改动数据的工具。用 HTTPS 时设置 `THINGPRISM_COOKIE_SECURE=true`。

## 日志

一次操作是一条 `trace`（`core/trace.py`）：启动窗口、登录、换号、检测代理、带换号的网关请求。每一步有开始、结果、用时和原因，失败时附上能解决它的按钮。事件写进数据库（默认 30 天），不参与操作自己的事务，所以操作失败回滚后记录仍在。界面在「设置 → 日志」，错误提示里的「查看日志」直接打开那一条。

操作记录（`audit`）另外保存谁改了什么，以及是在页面上还是通过 MCP。

## 技术栈

版本以锁文件（`server/uv.lock`、`pnpm-lock.yaml`、`Cargo.lock`）为准。

| 层 | 选型 | 说明 |
| --- | --- | --- |
| 前端 | Vue 3.5、Vue Router 5、Pinia、TanStack Vue Query 5、vue-i18n 11、Naive UI 2.45 | 新页面用 `shared/ui/` 里自己的控件；颜色、圆角和字体只在 `app/theme.ts` 和 `app/styles/` 定义 |
| 前端工程 | TypeScript **5.9**、vue-tsc 3、Vite 8、Vitest、ESLint 10、pnpm、Node 22/24 | vue-tsc 3.4 不能在 TypeScript 7 上运行，typescript-eslint 8 只支持 TS < 6.1 |
| 契约 | openapi-typescript、openapi-fetch | `make openapi` 生成 `contracts/openapi.json`、`contracts/reasons.json` 和前端类型，CI 检查差异 |
| 后端 | Python 3.13、uv、FastAPI、Pydantic 2、Uvicorn、httpx2 | |
| 数据 | SQLAlchemy 2.1、Alembic、SQLite 或 PostgreSQL 17 | |
| 其他 | argon2-cffi、cryptography、psutil（认进程）、tomlkit（改别人的 TOML 时保留注释和顺序） | |
| 桌面 | Tauri 2、PyInstaller | |
| 手机 | Capacitor 8 | |
| 交付 | Docker 多阶段构建，amd64 和 arm64，非 root 运行 | Docker Hub `mqttsnet/thingprism` |

## 本地开发与验证

| 命令 | 做什么 |
| --- | --- |
| `make dev` | 启动 api（热重载）和 web（Vite，代理 `/api`），初始化令牌是 `thingprism-dev` |
| `make check` | 后端 ruff、pyright、pytest；前端 eslint、vue-tsc、vitest；契约和版本一致性 |
| `make test-pg` | 后端测试改用 PostgreSQL 容器 |
| `make image`、`make smoke` | 构建镜像；检查非 root、健康、首次初始化、重启、网关拒绝无密钥的请求、运行中备份并恢复、拒绝不认识的数据库 |
| `make upgrade-release` | 从每个发布过的镜像升级到当前镜像，SQLite 和 PostgreSQL，含中途失败和退回 |
| `make e2e` | 浏览器测试，个人模式和团队模式，最后重建容器再检查 |
| `make desktop-linux` | 在 Docker 里构建 Linux 安装包，装进干净的 Debian，在 Xvfb 下冒烟和 WebView 测试 |

没有安装 uv 或 pnpm 时，命令在开发容器里执行。

**测试从不使用真实账号和真实服务。**

- 官方程序的替身在 `server/tests/fake_tools/`：能登录、保存会话、等待回调、接收粘贴的验证码，也能被要求出错。服务端测试和浏览器测试用的是同一套。
- 浏览器测试（`e2e/`）的网络没有出口。Playwright 容器以 `e2e-runner` 的名字加入，扮演外面的一切：兼容 OpenAI 的 AI 服务、每个用户一个出口的代理、GitHub、邮件服务器和发布列表（`e2e/stand-ins/`）。请求经过了哪个代理、哪把 Key，都由替身记下来核对。
- 每个用例有自己的用户和工作区，互不影响，可以单独运行：`E2E_ARGS="pools gateway" e2e/run.sh thingprism:local personal`。
- 解析厂商文件和响应的代码用匿名样本测试；测试把特征密钥送过日志、错误、导出和官方程序的输出，出现在任何地方都算失败。

**改 AI 厂商。** 厂商的程序或接口变了，只改它自己的目录：先用匿名样本或替身重现，再改解析。新增一家是一个新目录加 `vendors.py` 里的一行，前端只在它有特别的界面时才需要 `apps/web/src/providers/<id>/`。
