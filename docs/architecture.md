# ThingPrism 架构

ThingPrism 是 MqttsNet 社区的开源内容运营工作台，仓库为 `mqttsnet/thingprism`。本文约定运行形态、进程分工、数据责任、技术栈和验收方式。

## 运行形态

服务端以 Docker 镜像交付，同一镜像支持两种部署；同一套服务端和前端也打包成桌面应用。Docker 版和桌面版都是**服务端版本**：各自对外提供一个地址（域名或端口），数据和执行都在那里。iOS 和 Android 应用是**手机壳**：连接一台服务端，显示它提供的手机界面，本身没有业务逻辑、不保存数据。

| 形态 | 进程 | 数据 | 适用场景 |
| --- | --- | --- | --- |
| **个人模式** | 一个容器，`thingprism all` 在同一进程中运行 API、调度和执行节点 | SQLite（WAL）+ `/data` 卷 | 个人创作者、本地开发 |
| **团队模式** | `api`（可多副本）、`worker`（同时只有一个在调度）、`runner`（一个或多个，可在远端） | PostgreSQL + `/data` 卷（之后可选 S3） | 团队共享账号与环境 |
| **桌面应用** | Tauri 2 壳 + sidecar：壳启动内置的 `thingprism all`，WebView 加载它提供的界面 | SQLite + 系统应用数据目录 | 不想装 Docker 的个人用户 |
| **手机应用** | Capacitor 8 壳（`apps/mobile`）：连接页选服务端，WebView 打开它的 `/m/` | 不保存数据 | 随身处理日常操作 |

**手机界面**（`apps/phone`）是服务端在 `/m/` 提供的单页应用，App 和手机浏览器用的是同一套：

- Ionic Vue 9（iOS 模式，两个平台都是 iOS 的样子：大标题、分组列表、操作表、侧滑返回，深浅色）。颜色从 `apps/web/src/app/theme.ts` 的设计令牌映射到 Ionic 的颜色变量，背景、分隔线和次要文字用 iOS 系统灰。
- 只调用和网页相同的接口：接口客户端、生成类型和各功能的数据模块直接用网页的（`@/` 指向 `apps/web/src`），手机界面里没有业务逻辑。
- 构建进网页的 `dist/m/`（`pnpm --filter '@thingprism/phone...' build` 先构建网页），随镜像和桌面 sidecar 发布，界面永远和服务端同版本。服务端把 `/m/*` 交给 `m/index.html`（`app.py` 的 `_mount_spa`）。
- 宽度不足 760px 的浏览器打开网页时转到 `/m/` 的对应页面（`apps/web/src/app/phoneApp.ts`，首次初始化、注册和邀请链接除外）；「我的 → 电脑版页面」打开网页，在这个浏览器里记住，直到再打开 `/m/`。
- 手机上只放日常操作：工作台（需要处理的事、今天的队列、公告）、作品（搜索、阅读、新建、改标题和正文、从相机或相册加图）、发布（选平台稿或从正文生成、授权给我的账号、半自动或自动、现在或定时、发布前核对；任务的重试、取消、改时间、待人工确认、远程浏览器）、账号（授权给我的账号：状态、检查登录、在远程浏览器里登录、暂停和恢复）、通知、AI 任务的确认、只读的复盘，以及「我的」（资料、密码、两步验证、登录设备、手机 App、通知偏好、语言、外观、工作区、服务器、退出）。成员和邀请、工作区和系统设置、AI 模型、联网搜索、邮件、发布渠道和开发者应用、代理、执行节点、账号的添加和批量操作、操作记录、安全日志、MCP 令牌、定时任务、排期日历、资料库、平台稿的平台字段、平台管理、诊断、旧版导入和备份留在电脑上。

**手机连接与配对**（`modules/phone`、`core/lan.py`）：

- **扫码配对**：成员在「设置 → 个人 → 手机 App」生成一次性配对码（10 分钟，只存摘要，每人每小时 10 个、每个来源地址 30 个；新码生成时旧的未用码作废），二维码内容是 `thingprism://pair?server=<地址>&code=<配对码>`。App 扫码（或系统相机打开 App、粘贴链接）后在 WebView 里打开 `<地址>/m/pair?code=…`，页面调用 `POST /api/auth/pair` 换取普通的登录会话（Cookie，`auth_sessions.method = pairing`），手机上原来的会话随之结束。配对码由已登录的成员生成，所以不再要求密码和两步验证。同一来源地址 15 分钟内失败 10 次返回 429 `pairing_locked`。生成（`auth.pairing_code_created`）、失败（`auth.pairing_failed`）、登录（`auth.login`，方式「手机扫码配对」）和退出（`auth.session_revoked`）都写安全日志；配对的手机在「登录设备」里标为手机 App，可以单独退出。
- **允许手机连接**：桌面版和源码运行（`Settings.deployment` 不是 `docker`）的服务端只监听 `127.0.0.1`。超级管理员在同一页打开这个开关（`PUT /api/admin/phone-access`，存在 `phone_settings`，默认关闭，端口默认 8736、可改）后，服务进程用 `core/lan.py` 的 `PhoneListener` 在 `0.0.0.0:<端口>` 上另开一个 uvicorn 监听，在自己的线程里服务同一个应用（不跑 lifespan），不用重启；关掉即停，重启后按保存的设置恢复。端口被占用时返回 409 `port_in_use`，不保存。桌面窗口仍然走 `127.0.0.1` 的随机端口。Docker 部署没有这个开关：由端口映射和域名决定。
- **地址**：`GET /api/auth/phone` 列出手机可以用的地址，供成员选择二维码带哪一个：`THINGPRISM_PUBLIC_URL`；监听打开时这台机器的局域网地址（私有 IPv4，`getifaddrs`）和 Tailscale 地址（100.64.0.0/10）加端口；以及打开页面用的地址（不是本机回环时）。都没有时给出原因（Docker 只监听本机，或没有允许手机连接）。局域网和 Tailscale 的 HTTP 地址 ThingPrism 本身不加密（Tailscale 加密整条隧道），端口不要映射到公网。部署方式见[部署与访问](deployment.md)。
- **壳**（`apps/mobile`）：连接页（iOS 风格）有「扫码连接」（`@capacitor/barcode-scanner`）、最近连接的服务器和地址栏（也接受配对链接）。`thingprism://` 链接在 App 启动时由 `App.getLaunchUrl` 读取；App 运行中收到时，Android 的 `MainActivity`、iOS 的 `SceneDelegate` 把它交给连接页（`index.html?link=…`），连接页检查服务端后打开 `/m/pair`。壳只做这些路由，不放业务逻辑。

**桌面应用的进程模型**（`apps/desktop/`）：

- 服务端和构建好的前端用 PyInstaller 冻结成一个可执行文件（sidecar），随安装包分发。壳在 `127.0.0.1` 的空闲端口上启动它，数据目录取系统应用数据目录，日志写到系统日志目录的 `server.log`。
- 壳先显示本地启动页，健康检查通过后再让 WebView 打开服务地址。首次运行时直接带上初始化令牌打开设置页，用户不用去找令牌文件。
- sidecar 以 `--exit-on-stdin-close` 启动，壳持有它的标准输入。壳正常退出、崩溃或被强杀时管道关闭，服务端自行优雅退出，不会留下占用数据库的孤儿进程。单实例插件保证同一时间只有一个壳、一个服务端。
- 远端页面（服务地址）不授予任何 Tauri 能力，界面与浏览器访问时完全一致。
- 浏览器自带、WebView 却没有的两件事由壳补上：在新窗口打开的链接（`target="_blank"`、`window.open`）交给系统默认浏览器，`mailto:` 交给邮件应用，指向本机服务的链接留在应用窗口里打开；下载（导出、诊断包、恢复码）保存到系统「下载」文件夹，重名时加 ` (1)`，完成后页面提示保存到了哪里。壳不用 tauri-plugin-shell 或 tauri-plugin-opener（sidecar 用 `std::process` 启动）：它们注入页面的脚本会接管 `target="_blank"` 链接，改用页面没有权限调用的命令打开，结果点了没反应（0.0.7 就是这样）。
- M0 起提供 macOS（Apple silicon、Intel）、Windows、Linux 的**未签名**构建，CI 在三个系统上构建并冒烟测试。代码签名、公证和自动更新在首个桌面正式版之前补齐，见[更新与维护](release-maintenance.md)第二部分。之后可增加只运行执行节点、连接团队服务端的模式。

```text
            ┌──────────── 浏览器 / 桌面 WebView ────────────┐
            │  Vue SPA（同源静态文件，由 API 提供）           │
            └───────────────┬───────────────────────────────┘
                            │ HTTP + SSE（状态推送）
  ┌─────────────────────────▼──────────────────────────┐
  │ api      FastAPI，无状态                           │
  │ worker   到期排期 → 就绪；维护模式；AI 后台任务    │  同一 Python 包、同一镜像
  │          用数据库租约保证同时只有一个在调度       │  不同启动命令
  └─────────────────────────┬──────────────────────────┘
                            │ SQLite（个人）/ PostgreSQL（团队）
  ┌─────────────────────────▼──────────────────────────┐
  │ runner   持有环境资料目录与 Chromium               │  服务器、成员电脑
  │          领取任务 → 调用平台适配器 → 回报尝试      │  或指定网络出口
  │          画面与输入转发（HTTP）供远程接管          │
  └────────────────────────────────────────────────────┘
```

## 进程与协议

- **启动命令**：`thingprism all | api | runner | migrate | import-legacy | openapi`。镜像默认运行 `all`。目前 `api` 和 `all` 启动的是同一个进程（API、调度、超时清扫和「本机」执行节点；`THINGPRISM_EMBEDDED_RUNNER=false` 关掉本机节点），单独的 `worker` 还没有拆出来，所以团队模式现在也是一个服务容器。`runner` 是远端执行节点。`import-legacy` 只读地导入旧版数据目录，`--dry-run` 只报告将导入什么。
- **队列在数据库中**。任务行带 `lease_owner` 和 `lease_expires_at`。PostgreSQL 用 `SELECT … FOR UPDATE SKIP LOCKED` 领取，SQLite 用单写事务领取。方言相关的代码只允许出现在领取这一处。首版不引入 Redis 或 Celery。
- **调度唯一性**：`worker` 启动时争抢数据库中的调度租约并定期续约，拿不到就待命。个人模式中只有一个进程，同样走租约。
- **执行节点协议**（`runner/protocol.py`，HTTP + `tpr_…` Bearer Token）：管理员添加节点时得到一次性显示的 Token → `hello` 上报版本、浏览器、支持的平台和持有的环境 → `next` 长轮询领取任务（只领自己持有环境的账号的任务，按空闲浏览器数量）→ `report` 回报尝试阶段（检测出口、提交中、成功、失败、需要人工、平台验证、登录失效）与回执 → `frame` 上传画面。执行节点主动连接服务端，可以位于 NAT 之后。个人模式的「本机」节点在进程内走同一套接口（`modules/dispatch/embedded.py`）。
- **提交确认**：执行节点在点击平台的发布按钮前先回报「提交中」，服务端确认这次尝试仍然有效（没有被取消、没有更新的尝试）才允许点击。之后的超时、断线或重启都不会自动重发。
- **邮件**（`modules/notifications`、`integrations/mail`）：每个工作区由管理员配置自己的 SMTP 服务器（密码用 `SecretBox` 加密），没有配置就不发任何邮件。邀请邮件和通知都先写入 `outbound_mail` 队列，由服务进程里的 `Mailer` 线程每 5 秒发送一轮，发信在事务之外进行；失败按 1、5、15、60 分钟重试，共 5 次，收件地址被拒绝时不再重试。通知来自操作记录：`audit.subscribe` 在记录事件的同一事务里把需要知道的事（发布失败或待确认、账号登录失效或需要验证、有人加入）写成每个人的通知事件；远端执行节点离线 5 分钟以上每次只提醒一次。一个人的通知等待 `THINGPRISM_NOTIFY_DELAY_SECONDS`（默认 120 秒）后合成一封。管理员收到全部，账号负责人和发布任务的创建人收到自己的；每个人可以在「设置 → 通知」里关掉某一类的邮件或实时提醒。
- **站内通知与公告**（`modules/notifications`）：`notify()` 总是写一条站内通知（`notifications`），满足条件时再写邮件事件；整台服务器的事（发现新版本）由 `notify_superadmins()` 写成没有工作区的通知，在每个工作区都看得到，不发邮件。已读的保留 90 天、未读的 365 天，`Mailer` 每小时清理一次。公告（`announcements`、`announcement_reads`）分工作区公告（管理员，可限定角色或指定成员）和系统公告（超级管理员），按 `starts_at`、`ends_at` 生效，展示为面板、横幅或弹窗。前端只轮询 `GET …/notifications/pulse?after=<游标>`（15 秒，页面在后台时 60 秒，回到前台立即），返回未读数、游标之后的新通知和生效中的公告；新通知在前台时提示，在后台时经 `shared/native` 发系统通知。桌面壳给本机服务的页面（仅 `http://127.0.0.1:<端口>`、仅主窗口）开放发通知和设置图标角标这四个权限，其余一概没有。
- **状态刷新**：前端按需轮询（发布任务每 3 秒，空闲时 15 秒）。之后可改为 SSE 推送。
- **远程接管**：容器和远端执行节点里的 Chromium 没有屏幕。扫码登录、平台验证、人工上架通过画面加输入转发完成：执行节点把 JPEG 截图发给服务端（有人在看时约每秒 4 帧），浏览器每 300 毫秒取一帧；点击、滚轮、按键和文字随下一次帧回执带回执行节点执行。成员只能看到画面，拿不到 Cookie。一次会话最长 30 分钟。

## 作品、修订与发布任务

- **图文编辑。** 自动保存写入文稿的草稿头，带 `version` 做乐观锁。另一窗口或设备先保存时返回 409，前端保留双方内容并提示选择。检查点修订不可变，恢复旧修订会创建新的当前修订。浏览器 IndexedDB 只在服务不可达时缓冲，重连后按基础版本校验再写回。
  - 文稿格式是 Tiptap JSON（`schemaVersion` 1）：段落、二三级标题、列表、引用、分隔线、换行和 `figure`（素材 ID + 图注），以及加粗、斜体、删除线、下划线和 http/https/mailto 链接。服务端 `modules/content/document.py` 校验并规范化，未知类型返回 422；导出（`render.py`）、只读视图（`shared/ui/DocView.ts`）和编辑器扩展只处理这里列出的内容。新增节点要四处一起改。
  - 前端在停止输入约 1.2 秒后保存草稿，输入法组字期间不保存。点「保存」、`Ctrl/⌘+S`、离开编辑器和每 10 分钟各记一次修订；内容与当前修订相同则不新建。关闭页面时用 `keepalive` 请求记下修订，同时在本机留一份，下次打开时与服务端对照。
  - 冲突时，用户选择保留哪一边，没选的一边记为 `conflict` 修订。`conflict` 修订只用于找回，不会成为当前修订。
  - 导出针对某个修订：HTML 网页包和 Markdown 是 zip（图片按文中顺序放在 `assets/NN-名称`），纯文本是 `.txt`。
- **AI 协助。** 建议记录发起时的修订和选区。用户先看改动，再决定采纳或丢弃。采纳走与手工编辑相同的保存接口。等待回复期间可以继续编辑；底稿已变化时重新对照差异。
  - 模型是管理员在「设置 → AI 模型」配置的 OpenAI 兼容 Chat Completions 端点（可以多个，一个默认）。没有可用模型时助手只显示原因，手动编辑不受影响。编辑及以上角色使用助手；对话只对发起人可见。
  - 每个模型服务提供「全部模型」（默认：服务列表里的每个模型，服务新增的也会出现）或「指定模型」（管理员逐个选，最多 500 个；可手动输入列表里没有的名称）。服务返回的模型列表存在服务端（`ai_providers.catalog`，迁移 `0017`），编辑时直接显示，超过一天在后台用已保存的密钥重新读取（`refreshAIProviderModels`），读取失败保留旧列表并显示原因；换了地址、协议或密钥而没有新列表时清空。「全部模型」的服务测试连接成功时也会刷新列表。成员在对话、AI 任务和定时任务里用同一个可搜索、按服务分组的模型选择框（`features/ai/components/ModelPicker.vue`）。
  - 生成在服务端的后台线程池里进行（`modules/ai/runner.py`），前端在生成期间轮询对话。每个对话同时只生成一条回复，其他对话不受影响；请求带 `request_id`，网络重试不会重复生成。回复写库前检查状态，停止后的流不会覆盖结果；超过 150 秒没有进展的回复视为中断。
  - 「润色、缩写、改写」针对选区，结果是替换建议；「提纲、初稿」是插入建议。编辑器用 ProseMirror 的位置映射追踪选区：采纳时选区文字与生成时不同（或找不到），先弹出三栏对照，再由用户决定。采纳前后各记一个修订（`ai_before`、`ai_accept`），「撤销采纳」恢复 `ai_before`，同样记为新修订。
- **AI 任务。**（`modules/agent`、`integrations/llm/tools.py`）成员交代一件事，模型用工具调用（OpenAI `tools` 或 Anthropic `tool_use`，非流式）一步步完成。
  - 工具在 `agent/capabilities/`（26 个，另有只给 MCP 的 `get_approval`），每个权限域一个文件。每个工具声明一个权限点（`modules/workspace/permissions.py` 的目录）：哪些角色能用、需要哪个工作区功能、风险级都由权限点推出；工具可以声明比权限点低的风险级（`list_runners`、`web_search` 是查看级，`tag_accounts` 是修改级），不能更高，`test_capabilities.py` 检查这一点。工具只调用其他模块的 `service`，和页面走同一套权限、账号授权和操作记录。按影响分三级：查看（直接执行）；修改（新建作品、生成平台稿、写成建议、保存笔记、检查登录、暂停账号、打标签）；发布（发布、重试、取消、改时间）。发布级每次都停在「等你确认」，由发起人或管理员批准；确认方式选「每个改动都问我」时修改级也要确认。批准的一步以批准人的身份执行。`propose_text` 生成的是与写作助手相同的建议（Suggestion），AI 不直接改文稿。
  - 每个任务是数据库里的状态机（`agent_tasks`，排队、进行中、等你确认、完成、失败、已停止），每一步记在 `agent_steps`，与模型的对话记录存在任务上。服务进程里的 `AgentRunner` 每 5 秒领取任务，全局最多 3 个、每个工作区最多 2 个同时进行；请求模型在事务之外进行，结果写回后再决定下一步，所以重启后从停下的地方继续，超过 5 分钟没有心跳的任务重新排队。追加要求在同一个对话上继续。
  - 熔断：一个任务最多 40 次工具调用、最多发布到 20 个账号，连续 5 次出错就停。工具参数按 JSON Schema 校验，不合法时把原因返回给模型修正。较早的工具结果在发给模型时截短。
  - 轨迹：每次请求模型记为一条 `kind=model` 的步骤（模型、输入/输出/缓存/思考 token、耗时），它产生的文字和工具调用用 `parent_step_id` 指向它；工具调用记执行耗时（等确认的时间不算），任务上记 token 合计（`agent_tasks.usage`）。任务页显示「模型请求 N 次 · 输入 → 输出 token」，步骤列表里不列模型请求。token 按 OpenTelemetry GenAI 的口径统一（`integrations/llm/tools.py` 的 `Usage`）：输入含缓存，输出含思考；OpenAI 兼容协议读 `cached_tokens`（DeepSeek 读 `prompt_cache_hit_tokens`），Anthropic 把缓存读写加回输入。
  - 定时任务（`agent_schedules`：每天、工作日或每周某天的某个时间，按创建人的时区）以创建人的身份新建任务，上一次还没结束就跳过；创建人降为只读或离开后停用。等你确认的操作和定时任务的结果走通知（站内、实时提醒和邮件：「AI 任务等你确认」「定时 AI 任务的结果」）。
- **MCP。**（`modules/mcp`）`POST /api/workspaces/{id}/mcp` 是无会话的 Streamable HTTP MCP 服务（JSON 响应），支持 2025-06-18、2025-03-26、2024-11-05 协议的 `initialize`、`ping`、`tools/list`、`tools/call`、`prompts/list`、`prompts/get` 和批量请求；通知返回 202。工具与 AI 任务是同一套，模板作为 prompts。客户端用个人访问令牌（`tpk_…`）认证：令牌只存摘要、创建时显示一次，属于一个成员和一个工作区，能力不超过成员当前的角色，再由令牌的权限（只读、可修改、可发布）限制；可设有效期、随时撤销，记录最后使用时间，创建和撤销写入操作记录。带其他网站 `Origin` 的请求返回 403，网页不能借浏览器调用。写作类工具留下的建议在对话「MCP · 令牌名」里。
- **调用网关。** AI 任务、定时任务和 MCP 的每次工具调用都经 `agent/gateway.py` 的 `invoke`：找工具并按角色、工作区开通的功能和入口授权（令牌档位）过滤、校验参数、判断要不要确认、在保存点里执行，并用 `core/invocation.py` 的 `acting_via` 标明来源，`audit.record` 据此给操作记录写上 `via`（`agent:<任务>`、`schedule:<定时任务>`、`mcp:<令牌>`）和「经 AI 助手 · …」「经 MCP · …」，操作记录页可按来源筛选。MCP 上会改动什么的调用记在「MCP · 令牌名」这条记录里（`agent_tasks.source = mcp`，每个令牌每天一条，没有模型在跑，不能追加要求）；发布类调用在那里等成员确认，批准时立即以批准人的身份执行，客户端用只读工具 `get_approval` 取结果。
- **钩子。**（`core/hooks.py`）进程内的同步钩子总线，`invoke` 在每次执行工具前问 `pre_tool_use`，执行后发 `post_tool_use` / `post_tool_use_failure`（带耗时），三种入口都一样。多个钩子的结论按 deny > ask > allow 合并：`deny` 不执行，把原因告诉模型或 MCP 客户端；`ask` 让这次调用等成员确认（确认卡片带原因），AI 任务里和发布一样停在「等你确认」，经 MCP 时记进当天的「MCP · 令牌名」并返回 `waiting_approval`，查看类调用也一样。批准后执行前再问一次：`deny` 仍然生效，`ask` 视为已确认。钩子出错按 `ask` 处理，观察型钩子出错只记日志，超过 200 毫秒记警告。现在没有内置钩子。
- **资料与检索。** 资料（`modules/research`）有三种：网页链接、上传文件（TXT、Markdown、HTML、PDF、DOCX，最多 20 万字）和笔记。可以摘录段落；有摘录时 AI 只读取摘录。网页读不到时保留搜索摘要或上次的内容，并显示原因。联网搜索可选 SearXNG 或 Brave Search，只发送搜索词，不做平台站内采集。发给模型的资料带编号，回复按编号标注出处。
- **发布快照。** 入队时冻结标题、正文、图序、封面和账号覆盖字段，素材按 blob 哈希引用。执行、重试、人工核对和历史详情都读同一快照。之后的改稿和平台稿调整只影响新建的任务。
- **AI 生成内容标识。** 依据《人工智能生成合成内容标识办法》（2025-09-01 施行）。
  - **自动标记。** 作品里任何一份文稿记下 `ai_accept` 修订，`works.ai_generated_at` 就更新，作品从此带「含 AI 生成内容」标记（迁移 `0020` 按已有修订补标）。
  - **默认声明。** 带标记的作品新建平台稿时，平台支持的话，「作品声明」默认选「内容由 AI 生成」：小红书、抖音由执行节点在发布页勾选，YouTube 发送 `status.containsSyntheticMedia`。
  - **去掉标记。** 只有管理员能去掉（`POST /works/{id}/ai-label/clear`，写入操作记录 `content.ai_label_cleared`）。之后再采纳 AI 建议，标记会重新出现。
- **发布前合规检查。**（`modules/platforms/compliance.py`）和平台规则检查一起，在每次保存平台稿和入队时运行。
  - **检查哪些内容：**
    - 绝对化用语（《广告法》第九条）；
    - 国内平台的站外联系方式：手机号、微信号、QQ、邮箱；
    - 像推广却没有标「广告」（《互联网广告管理办法》第九条）；
    - 带标记的作品没有声明 AI 内容。
  - **AI 没声明时：**
    - 有声明选项的平台，要选「内容由 AI 生成」才能发；
    - 国内没有声明选项的平台（快手、闲鱼），要在正文写明，否则不能发；
    - 海外平台只提醒。
  - **其余项是提醒（`Issue.confirm`）：** 发布窗口先调 `POST /publish/check` 列出原因，成员勾选「我已逐条核对」后才能提交。一份平台稿发到同一平台的多个账号也要这样确认（`same_content_accounts`）。服务端在 `PublishIn.confirmed` 里没看到的提醒返回 409 `needs_confirmation`，确认过的写进 `publish.enqueued` 的操作记录。
  - **AI 任务：** 发布的确认卡片写出这些提醒，批准即确认。
  - **局限：** 这些都是按文字的规则匹配，可能漏判或误判，不能代替法务审核。

## 发布通道与回执

1. 通道由平台决定。海外平台（Instagram、Facebook 主页、Threads、X、LinkedIn、TikTok、YouTube、Pinterest、Bluesky）走官方发布接口，由服务端直接发布；国内平台没有面向个人的发布接口，由执行节点用 Playwright 打开官方发布页，需要登录、验证或最终确认时交给人处理。
2. 每次尝试记录通道、提交阶段和平台回执。提交前的确定失败可以重试。提交请求发出后遇到超时、断线或进程退出，结果未知时进入「待人工确认」，**禁止切换通道自动重发**。通过官方回执或人工核对确认已发布后结束任务；确认平台未受理后才允许重新发起。
3. **风险熔断**：同一账号或代理短时间内连续遇到验证、登录失效或提交失败时，暂停该账号的队列，交给人处理。

**官方接口通道**（`integrations/official`、`modules/channels`）：

- 每个平台一个连接器（`integrations/official/<平台>.py`，共用 `base.py` 的 `Http`、`Connector`）：授权地址、用授权码换令牌、续期、发布。HTTP 状态统一映射：401 是授权失效，429 和其他 4xx 是平台拒绝，5xx 和网络错误在发出发布请求前是暂时不可用、之后是结果未知。
- `modules/channels`：开发者应用（`official_apps`，密钥用 `SecretBox` 加密）、对外访问地址（`channel_settings`）、账号授权（`account_connections`，令牌加密，带有效期、发布位置和续期错误）。授权请求的 `state` 是加密的（工作区、账号、成员、PKCE verifier、回调地址、过期时间），回调 `GET /api/channels/callback` 校验成员和角色后跳回「平台账号」。
- 发布：`channels/worker.py` 的 `OfficialPublisher` 是服务端线程（默认 2 个并发，每 3 秒领取一次），通过 `publishing.claim_official` 领取已授权账号的任务，沿用同一套租约、尝试和阶段；尝试的 `runner_id` 为空。调用平台的发布请求之前报告「提交中」，之后没有应答就进入「待人工确认」。平台明确拒绝、授权失效直接结束（后者把账号设为「未授权」，任务等重新授权）。每 30 分钟续期一次快过期的令牌。
- 图片：Instagram、Threads、TikTok 图文由平台从 `GET /api/channels/media/{token}` 下载，链接用服务密钥签名、一天过期，地址取「对外访问地址」。其他平台由服务端上传（multipart、分片或二进制）。
- 测试：`THINGPRISM_OFFICIAL_ORIGINS`（JSON，平台 → 地址）把某个平台的所有接口主机改到 `{地址}/{主机}`，只用于测试。`tools/mock-platforms/official.py` 是九个平台的模拟接口，`server/tests/test_official.py` 和 `e2e/tests/zzzzz-overseas.spec.ts` 都对着它跑。

**平台数据**（`modules/metrics`，复盘里的阅读/播放、点赞、评论、分享、收藏）：

- 数值只有三个来源：官方接口（`official`）、成员导入的表格（`import`）和手填（`manual`），页面和 AI 看到的每个数都带来源和观测时间。不抓取平台页面；没有来源的指标显示「未接入」，不估算，也不当作 0。
- 存储：`post_metrics` 只追加，每行是一条帖子（发布任务）的一项指标在某个时间的观测值，带来源和操作人。「最新值」按（任务, 指标）取观测时间最新的一行。`publish_jobs` 记下帖子在平台上的 ID（`post_id`）和链接（`post_url`），官方接口发布成功时由回执写入；导入时成员选定的 ID 或链接也记在这里。迁移 `0014`。
- 官方读取：连接器的 `metrics()`（`integrations/official/base.py`），其他平台抛 `NotConnected`。YouTube 用 `videos.list?part=statistics`（账号授权里已有的 `youtube.readonly`），给阅读/播放、点赞、评论；Bluesky 用公开的 AppView `app.bsky.feed.getPosts`，不需要令牌，给点赞、评论、分享（转发加引用）和收藏。
- 读取节奏：官方接口发布成功时在 `metric_pulls` 排期，发布后 1 小时、1 天、3 天、7 天、30 天各读一次。错过的检查点合并成一次；平台暂时不可用时 15 分钟后重试；授权失效、帖子找不到等记下原因，等下一个检查点；超过 31 天不再读取。`OfficialPublisher` 的 `official-metrics` 线程每分钟领取到期的读取：条件更新加 10 分钟租约，多个进程不会重复读。同一账号的帖子按平台上限分批（YouTube 50、Bluesky 25）。成员可以在任务详情点「从平台更新」，同一条帖子 5 分钟内只能点一次。
- 导入：`POST /metrics/import`，一次最多 500 行，先用 `dry_run` 匹配，不写入。
  - 按帖子 ID 找任务：等于任务的 `post_id`，或是任务链接里像 ID 的一段。按链接找：去掉跟踪参数后比较。
  - 只在恰好对应一条任务时自动写入。对应到多条、或只能按标题找到的，列出候选，由成员选定后带 `job_id` 再提交。选定后，行里的 ID 或链接记到这条任务上（别的任务没用过时）。
  - 同一观测时间的同一数值不再写入，与最近一次导入相同的数值也不再写入，所以重复导入不会重复记录。
- 手填：任务详情里「手填」（`POST /publish/jobs/{id}/metrics`）。导入、手填和「从平台更新」要运营及以上，并且账号授权给了本人（账号已删除时只有管理员能写）；查看是只读及以上。导入和手填写入操作记录。
- 复盘：`GET /insights` 对期间内已发出的帖子各取最新值相加。每项指标带样本量（有数据的帖子数）、来源和最近的观测时间。作品按平台稿汇总，再列出每个账号的帖子；账号表也汇总。
- AI：只读工具 `post_metrics` 给出每条帖子的最新值（带来源和时间），以及按平台稿、账号、发布时段（凌晨、上午、中午、下午、晚上）分组的样本量、合计和中位数。模板「周复盘」要求每个比较写明样本量和来源，有数据的帖子少于 3 条的分组不比较，只描述差异，不下因果结论。MCP 也能用这个工具。

## 账号、环境与代理

- 每个平台账号默认对应一个运行环境：独立的 Chromium 资料目录，加上语言、时区、视口等启动参数。环境位于某个执行节点上（`/data/environments/<环境 ID>/`）。换执行节点需要重新登录。
- **登录保持**：很多平台把登录放在不带过期时间的会话 Cookie 里，Chromium 在最后一个页面关闭或浏览器退出时会丢掉它们。执行节点因此让每个浏览器始终开着一个空白页，并在每次登录、发布之后和关闭浏览器时把会话 Cookie 存进资料目录（`thingprism-session-cookies.json`，0600），下次启动时放回，效果等同桌面浏览器的「继续上次浏览」。空闲 3 分钟的浏览器会关闭，下次任务再启动。
- 代理绑定到环境后保持不变。每次发布前检测出口 IP 和归属地，结果记录在代理和这次尝试上；出口变化时在账号上提示，可配置为阻止发布，成员确认「这是正常的」后恢复。
- **带用户名密码的 SOCKS5 代理**：Chromium 的 SOCKS5 不支持登录，所以执行节点为这类环境在 127.0.0.1 上起一个本地转发（`integrations/browser/relay.py`），浏览器连本地转发，由它向上游代理登录（RFC 1929）。转发只传域名、不在本机解析，DNS 仍经代理；它随浏览器启动和关闭，拒绝本机和内网目标。出口检测（httpx）本来就支持 SOCKS5 登录，直接连上游。带用户名密码的 HTTP 代理仍由 Playwright 回应代理的 407；Playwright 为此会关掉整个浏览器的 HTTP 缓存，这类环境每次打开页面都重新下载全部脚本和样式（实测），多耗带宽和代理流量，页面也更慢。让本地转发替浏览器向 HTTP 上游认证可以解决，还没做。转发本身只能靠 127.0.0.1 和随机端口限制访问：Chromium 的 SOCKS5 不能登录，转发分不出连进来的是不是自己的浏览器。
- **浏览器不泄漏、不碰本机**：执行节点只设置一个人在自己浏览器上也会设的东西，不改浏览器身份，也不往页面里加脚本。`navigator.webdriver` 保持为真，`server/tests/test_browser.py` 会检查这一点，也会检查代码里没有隐藏自动化痕迹的写法。
  - WebRTC：有代理的环境，启动前在资料目录的偏好设置里写入 `webrtc.ip_handling_policy = disable_non_proxied_udp`（和谷歌的 WebRTC Network Limiter 扩展设置的是同一项），WebRTC 就不会绕过代理直连 STUN 服务器，暴露执行节点的真实地址。没有代理的环境保持 Chromium 的默认值。
  - 本机和内网，按代理在哪里分三种：
    - 代理在别处：所有请求都交给代理，本机和内网地址也一样（Playwright 不让回环地址绕过代理），执行节点所在的机器和网络都访问不到。
    - 带密码的 SOCKS5：所有请求都经本地转发，转发拒绝本机和内网目标，页面连整页跳转到本机地址都做不到。
    - 没有代理，或代理就在本机或内网（成员自己跑的代理客户端）：靠 Chromium 自带的本地网络访问检查，它会挡住公网页面请求或嵌入回环地址和内网地址（127/8、10/8、172.16/12、192.168/16、169.254/16、100.64/10、IPv6 回环和私有地址）。它要请求的权限在无头浏览器里没人能批，一律拒绝；定位、通知、摄像头等权限也一样。这个检查按页面来自哪个地址判断，经代理的页面算的是代理的地址，所以对本地代理：这些地址不走代理（`LOCAL_BYPASS`），直连时由 Chromium 拦下；代理地址用 `--ip-address-space-overrides` 标成公网，否则经它的页面都会被当成本地页面而放行。
    - 还没挡住的：这两种情况下，页面把自己整页跳转到本机或内网地址（脚本改 `location`，或成员在远程接管时点了这样的链接），Chromium 的检查不管。完全挡住要在执行节点上拦截导航，或者让所有流量都经过一个会拒绝本地目标的转发，还没做。
  - 验证：模拟平台的环境自检页 `/selfcheck` 收集 WebRTC 地址、试着访问本机端口、读时区、语言和权限；模拟平台同时应答 STUN 请求并计数。测试分别覆盖本机上的 HTTP 代理和带密码的 SOCKS5 代理，确认 WebRTC 没有向 STUN 发过请求、本机地址访问不到（经转发时连整页跳转也不行）、时区和语言与配置一致、权限都被拒绝。去掉上面任何一项设置，测试都会失败。
- **账号租约**：同一账号同一时间只做一件事（发布、登录或接管），租约随心跳续期，执行节点失联后由清扫任务收回。同一账号连续 3 次发布失败时暂停它的队列。
- **批量操作**：`POST /accounts/batch` 把一个改动（暂停或恢复发布、加减标签、负责人、代理、执行节点、授权、删除）应用到最多 500 个账号。每个账号在自己的保存点里改，一个出错（正在使用、没有授权、已删除）只跳过它，跳过的账号和原因随结果返回；没有变化的账号不写操作记录。暂停和恢复运营成员可以做（只对授权给他的账号），其余要管理员。`POST /proxies/import` 一次保存最多 200 个代理，和已有代理（类型、主机、端口、用户名都相同）重复的跳过。`POST /accounts/import` 一次添加最多 200 个账号（管理员），每个账号在自己的保存点里建，和已有账号同平台同名、同平台同平台 ID，或在列表里重复的跳过，平台、代理、执行节点或负责人不对的也跳过，原因随结果返回。每个账号可以带上它在表格里的行号（`row`），跳过的账号带着同一个行号返回（`AccountSkip.row`），前端据此把服务端的跳过对回原来的行。表格的解析（`features/accounts/accountLines.ts`）、导入模板（`accountTemplate.ts`）和 CSV 导出（`accountExport.ts`）都在前端，服务端只收结构化的账号。导入对话框分三步：准备（下载模板、粘贴、选择或拖入文件）、检查、结果。检查时解析器给出每个有问题的行出错的是哪一格；读不到的列（标题不认识、重复、没有标题却有内容）都列出来，要勾选「忽略这些列」才能添加，导出文件里的状态列和「行号」「问题」两列是有意跳过的，不算；被表格改成科学计数法的平台 ID 和超长的名称、平台 ID、标签、备注都按行拦下。有问题的行和最后没添加的行都能下载成 CSV：前面加「行号」「问题」两列，其余是原来的列，改好后可以直接再导入。行号按表格的算法数，标题行、空行和 # 开头的说明行都算在内。
- **登录检查**：`POST /accounts/{id}/sessions` 的 `kind="check"` 发起一次后台检查（批量是 `check_login` 这个批量改动）。检查是一种浏览器会话，没人观看、不传画面：排队时不占账号租约，执行节点领取时才拿租约（`holder_kind="check"`），所以排在成员会话和到期发布之后；成员要登录或接管时，还在排队的检查让路取消。执行节点先检测代理出口，再打开平台发布页，由适配器的 `check_login` 判断已登录、未登录或平台验证，用 `SessionEnd`（`logged_in`、`challenge`、`exit_ip`、`exit_location`）回报，服务端更新账号状态和 `last_checked_at`，写一条 `account.checked` 操作记录。清扫任务每 15 秒把未来 `login_check_lead_hours`（默认 2）小时内有定时发布、6 小时内没登录或检查过的账号排进检查，每轮最多 10 个；排队超过 30 分钟或开始后 3 分钟没回报的检查会被收回。这些改动让执行节点协议升到 2，旧版执行节点连接时会被拒绝并提示升级。
- **账号动态**：`GET /accounts/{id}/activity` 返回操作记录里和这个账号有关的条目（分页），给管理员和被授权的成员用；工作区的操作记录页仍然只给管理员。
- 不做指纹伪装、反检测和验证码识别。

## 数据与安全


- **数据库**：SQLAlchemy 2 + Alembic，SQLite 与 PostgreSQL 双目标，CI 两种都测。所有业务表带 `workspace_id`，写操作记录操作人。ID 使用 UUIDv7。
- **文件**：素材按 sha256 存放在 `/data/blobs/ab/cd/<sha256>`，上传先写临时文件再原子改名，按文件头识别类型（不接受 SVG 和 HTML）。草稿和修订通过 `asset_references` 引用素材，被引用的素材不能删除，只能归档；没有素材再指向的文件在事务提交后清理。执行节点的浏览器资料在 `/data/environments/`。仓库只保存匿名样本。
- **凭据**：模型和搜索服务的 API Key、代理密码、邮件服务密码用 `THINGPRISM_SECRET_KEY` 加密后入库（`core/crypto.py`：HKDF 派生包装密钥，每个值一个随机数据密钥，AES-GCM，附加数据绑定用途和所属记录，密文不能挪作他用）。服务密钥依次取 `THINGPRISM_SECRET_KEY`、`THINGPRISM_SECRET_KEY_FILE` 指向的文件，都没有时在 `/data/secret-key` 生成一次（权限 0600）。至少 16 个字符。更换服务密钥后旧值无法解密，界面提示管理员重新填写。API Key 保存后只显示末四位。Cookie 只留在执行节点磁盘上。用户密码用 argon2 哈希。
- **备份**：`thingprism backup` 在服务运行时把数据库（同一时刻的快照，按行写成与数据库无关的格式）、素材文件、本机执行节点的浏览器环境和生成的服务密钥写进一个归档；`thingprism restore` 只恢复到没有数据的安装，先按备份时的结构版本建表、载入并核对全部内容再替换，然后照常迁移到当前版本（`backup.py`，步骤见[更新与维护](release-maintenance.md)的「备份与恢复」）。服务运行时持有数据目录的 `server.lock`（`core/datalock.py`），恢复拿不到就拒绝执行。
- **事务**：路由通过 `core.db.DB` 取得会话，它以 `scope="function"` 声明，在响应发出前提交。FastAPI 默认在响应发出后才运行依赖的收尾代码，那样客户端可能读到旧数据，或者收到成功而提交实际失败。`test_architecture.py` 检查每个路由。
- **访问控制**：默认需要登录。会话 Cookie 设 `HttpOnly`、`SameSite=Lax`，修改类请求校验 CSRF Token。个人模式默认只监听 `127.0.0.1`；桌面版只有超级管理员打开「允许手机连接」时才在局域网上监听（见「运行形态」）。
- **两步验证**：用户在「设置 → 账号安全」开启验证器（TOTP，`core/totp.py`，标准库实现，按 RFC 6238 测试向量测试）。密钥用服务密钥加密（`user_totp`），每一步的码只收一次（`last_step`）；同时生成 10 个一次性恢复码，只存摘要（`recovery_codes`），更换服务密钥后仍然能用。开启后，密码登录和 Google、GitHub 登录都先只发一个 5 分钟有效、加密的挑战 Cookie（`tp_mfa`，只发往 `/api/auth/`，`modules/identity/mfa.py`），过了第二步（`POST /api/auth/login/mfa`）才建立会话。超级管理员可以在用户列表重置某人的两步验证，服务器上也可以用 `thingprism users reset-mfa <邮箱>`。
- **安全日志与登录防护**：实例级的 `security_events`（`modules/audit`）记录登录、失败、两步验证、设备下线、第三方账号绑定、注册和超级管理员的用户管理，附 IP 和浏览器；和工作区的操作记录分开存。超级管理员在「设置 → 系统 → 安全日志」查看，用户在「账号安全」看自己的。限速直接查这张表：同一邮箱 15 分钟内失败 10 次、同一 IP 50 次返回 429 `login_locked`，同一用户验证码错 5 次返回 `mfa_locked`；不存在的邮箱一样计数。会话记录 IP、浏览器、登录方式和最近活动，用户可以下线某台设备或其他全部设备。请求的客户端信息由 `core/security.py` 的 `ClientMiddleware` 放进上下文，服务层不用传参。客户端地址取自 uvicorn，`THINGPRISM_FORWARDED_ALLOW_IPS` 决定信任哪些代理的 `X-Forwarded-For`。所有响应带 `nosniff`、`Referrer-Policy: same-origin`、`X-Frame-Options: DENY`，网页另带 CSP（脚本只允许同源）。
- **第三方登录**：可选 Google 和 GitHub（含 GitHub Enterprise Server），由部署方用环境变量开启。服务端走授权码流程加 PKCE（`integrations/oauth`、`modules/identity/oauth.py`）：发起时把 state、PKCE verifier、回调地址和登录后的去向封进一个 10 分钟有效、用服务密钥加密的 Cookie（`tp_oauth`，只发往 `/api/auth/oauth/`）；回调只接受与这个浏览器的 Cookie 一致的 state，防止登录 CSRF；登录后的去向只允许本站路径。只读取账号 ID、已验证邮箱和名称，访问令牌用完即弃。第三方账号按「提供方 + 账号 ID」绑定到用户（`user_identities`）；尚未绑定时，用已验证邮箱匹配已有用户并自动绑定，不会因此创建用户。用户在「账号与登录」页绑定或解除，密码始终可用。回调地址取 `THINGPRISM_PUBLIC_URL`，未设置时取请求地址。
- **用户与注册**：平台角色是实例级的（`users.platform_role`：`superadmin`、`admin`、`user`），与工作区角色无关，也不给任何工作区的访问权；用户状态是 `users.status`（`pending`、`active`、`disabled`）。首次初始化的管理员是超级管理员；0021 迁移把原来的 `is_superadmin`、`is_active` 换成这两列。平台管理员（`identity.PlatformAdmin`）审核注册、管理普通用户、注册链接和每个工作区的功能与上限；超级管理员（`identity.SuperAdmin`）另外修改注册方式、新工作区的默认设置并任命管理员。不能停用自己或改自己的平台角色；忘记密码或误降级时用 `thingprism users list|reset-password|set-role` 在服务器上恢复。停用和重置密码都会删除对方的全部会话；待审核和已停用的用户输入正确密码后得到 `account_pending` / `account_disabled`，密码错误时与普通用户一样。注册方式（`system_settings.registration_mode`）有不开放、凭注册链接（`signup_links`：注册码用 `SecretBox` 加密保存、按摘要查找，人数上限和有效期，使用次数原子递增）和开放（可要求审核，用注册链接的人免审核）三种；邮箱验证可关，但注册方式不是「不开放」时要求邮箱验证就必须配置部署方的发信服务（`THINGPRISM_SMTP_*`，`app.state.system_mailer`），可限定邮箱域名。注册和发验证码按来源地址限流（`core/ratelimit.py`，进程内，每小时 10 次注册、20 次验证码）。这个发信服务只发注册验证码、审核通过的通知和超级管理员的测试邮件；邀请和通知走各工作区在「设置 → 邮件服务」里配置的邮箱。两者共用 `integrations/mail`。验证码 6 位、10 分钟有效，只存摘要（`email_codes`）；同一邮箱 60 秒内只发一次、每小时最多 5 次，每个验证码最多试 5 次，发出新码后旧码作废。邮件先发出再记录验证码，发信期间不占数据库写锁，发送失败也不留下可用的码。注册成功后创建用户和一个属于他的工作区（所有者，按 `workspace_defaults` 开通功能）并直接登录；需要审核时只创建待审核的用户，审核通过时再建工作区。第三方账号仍然不会创建用户。
- **功能开通与数据划分**：工作区是数据划分的单位。`workspaces.features` 决定它开通了哪些业务模块（`content`、`ai`、`accounts`、`publishing`，`FEATURE_REQUIRES` 约束依赖），`max_members`、`max_accounts` 是上限（只限制新增）。每个工作区路由器声明 `dependencies=[Depends(requires_feature(Feature.X))]`，没开通时返回 403 `feature_disabled`；`test_workspace_routes_declare_their_feature` 检查每个路由器都声明了。AI 任务和 MCP 的工具带 `feature`，只对开通的工作区可见；定时任务跳过没开通 AI 的工作区。前端按 `apps/web/src/app/workspaceFeatures.ts` 把功能文件夹映射到开通项，隐藏页面、命令和工作台条目，并在路由守卫里把链接送回工作台。权限点目录在 `modules/workspace/permissions.py`（`permissions_of(ctx)`、`require(ctx, key)`、`require_permission(key)`），路由目前仍按最低角色检查，下一步改用权限点。平台管理员只能看到工作区的归属和规模，看不到内容。
- **出站请求**：读取网页资料只允许公网地址，防止 SSRF（`integrations/web/fetch.py`）。先解析域名，所有地址都必须是公网地址（IPv4 映射地址按 IPv4 判断）；连接固定到检查过的地址，Host 和 SNI 仍用原域名，避免 DNS 重绑定。跳转最多 5 次，每次重新检查；正文最多 10 MB。模型和搜索服务的地址由管理员配置，可以在本机或局域网（Ollama、自建 SearXNG）；互联网上的地址必须用 HTTPS。

## 技术栈

版本为 2026-12-08 的查询结果，最终以锁文件为准。

| 层 | 选型 | 说明 |
| --- | --- | --- |
| 前端 | Vue 3.5、Vue Router 5、Pinia、TanStack Vue Query 5、Naive UI 2.45、Tabler Icons、DM Sans（本地打包，不依赖 CDN） | 与 thinglinks-edge 一致；颜色和字体只在 `apps/web/src/app/theme.ts` 定义，支持浅色/深色 |
| 编辑器 | Tiptap 3（`@tiptap/vue-3`） | 只用 MIT 扩展 |
| 前端工程 | TypeScript **5.9**、vue-tsc 3、Vite 8、Vitest、ESLint 10（flat config）、pnpm 10、Node 22/24 LTS | `vue-tsc 3.4.1` 无法在 TypeScript 7.0.2 下运行（已实测），typescript-eslint 8 也只支持 TS < 6.1；工具链正式支持前不升级 |
| API 类型 | openapi-typescript + openapi-fetch | 后端生成 `contracts/openapi.json`，前端生成类型，CI 检查差异 |
| 后端 | Python 3.13、uv、FastAPI、Pydantic 2、Uvicorn、httpx2 | `src/` 布局；出站 HTTP（模型、搜索、网页资料）都用 httpx2 |
| 数据访问 | SQLAlchemy 2.1、Alembic | SQLite + PostgreSQL 17+ |
| 浏览器自动化 | Playwright Python 1.65 + Chromium | 驱动与浏览器成对锁定 |
| 安全 | argon2-cffi、cryptography | |
| 文档解析 | pypdf、python-docx | 避免 AGPL 依赖 |
| 质量工具 | ruff、pyright、pytest；模块边界由 `server/tests/test_architecture.py` 检查 | |
| AI | OpenAI 兼容 Chat Completions（流式） | 本地模型通过 Ollama、LM Studio 等兼容端点接入 |
| 交付 | Docker 多阶段构建，Docker Hub（`mqttsnet/thingprism`），amd64 + arm64 | 非 root 运行，数据在 `/data` |
| 桌面 | Tauri 2.13、PyInstaller 6.22（服务端 sidecar） | 壳只负责启动、单实例和窗口，业务都在服务端与前端 |
| 手机界面 | Ionic Vue 9（iOS 模式）、同一套 Vue Router 5、TanStack Vue Query、Tiptap | `apps/phone`，服务端在 `/m/` 提供；接口和数据模块用网页的 |
| 手机壳 | Capacitor 8、`@capacitor/barcode-scanner` 3.1（Android 8.0 起） | `apps/mobile`，只有连接页和链接路由 |

## 本地开发与验收

| 命令 | 做什么 |
| --- | --- |
| `make dev` | 用 `deploy/compose/compose.dev.yaml` 启动 api（热重载）和 web（Vite，代理 `/api`） |
| `make dev-mock` | 同上，另起 `tools/mock-platforms` 的模拟平台（`deploy/compose/compose.dev.mock.yaml`），账号的登录和发布都打到模拟页面上，状态见 http://127.0.0.1:9100/_mock/state |
| `make check` | 后端：ruff、pyright、pytest（含模块边界测试）；前端：eslint、vue-tsc、vitest；OpenAPI 差异检查；版本一致性 |
| `make test-pg` | 后端测试切到 PostgreSQL 容器 |
| `make image` / `make smoke` | 构建正式镜像；在临时卷上启动并检查非 root、健康检查、SPA、首次初始化和重启 |
| `make e2e` | 用正式镜像分别起个人模式（SQLite）和团队模式（PostgreSQL），在 Playwright 容器里跑浏览器用例，再用同一数据卷重建容器验证持久化。`deploy/compose/compose.e2e.yaml` 在同一网络里加入模拟平台（`mock-platforms`），用例按模拟平台记下的投稿断言提交次数和内容 |
| `make desktop-linux` | 在 Docker 中构建 Linux 桌面安装包（.deb、.rpm），装进干净的 Debian 容器，在 Xvfb 下冒烟测试并截图 |

本机未安装 uv 时，后端命令自动在开发容器中执行。

**每个里程碑都在 Docker 中验收以下场景**（按里程碑逐步启用）：

1. **断网编辑图文**：服务可达、外网不可达时，插入两张本地图片，修改标题、图序和图注，关闭后重开。断开浏览器到服务的连接时，页面提示待同步；重连后核对内容。
2. **建议与修订**：对同一段落生成 AI 建议，分别验证丢弃、采纳、生成期间底稿被修改。恢复采纳前的修订，核对文字、图序和素材引用。自动化验收使用可控的模型响应：`e2e/tests/mock-services.ts` 在 Playwright 容器里提供脚本化的 OpenAI 兼容模型和 SearXNG 接口，ThingPrism 通过网络别名 `e2e-runner` 访问。
3. **冻结投稿内容**：排期后修改原稿并替换图片，再向模拟平台执行发布。核对平台收到的内容、任务详情和历史都与入队时的修订一致。
4. **容器重建**：用同一数据卷重建容器，核对作品、素材、环境、排期和回执。
5. **升级**：从上一个版本的数据卷升级，迁移前自动备份；迁移中断时能恢复。`make upgrade FROM=<旧镜像>`（`scripts/upgrade.sh`）用旧镜像通过接口写入作品、图片、修订和模型 Key，再用新镜像挂同一个数据卷检查。

## 平台适配维护

平台的字段和限制（标题字数、话题数、图片数等）在 `modules/platforms/catalog.py`，平台稿检查和发布快照都用它。每个网页发布的平台还写了 `automation_note`：平台规则对用工具发布怎么说。国内平台的用户协议不允许未经授权的第三方工具，所以都建议半自动（`semi_recommended`）。发布窗口选「怎么发」时会显示这段说明，选自动发布时额外提醒风险更高。网页适配在 `integrations/platforms/`：`base.py` 是通用步骤（等待页面、识别登录墙和验证、填写、等回执），`adapter.py` 定义每个平台的入口地址和「已登录」的判断，`video.py`（抖音、快手）、`xiaohongshu.py`、`xianyu.py` 是各自的发布流程。调度器只理解统一的提交阶段和结果。

封面和发布选项（可见范围、下载权限、作品声明）也是固定步骤：
- **封面。** 在名为「封面」的区域上传，等页面显示「封面已上传」。
- **发布选项。** 每个平台的 `controls` 写着选项组的名字和各选项的文字。
  - 先找到唯一的选项组，选中对应项，再读回是否选上；点发布前再核对一遍。
  - 用 `check()` 选择，已经选上就不再点，避免把默认开着的开关拨掉。
  - 页面上没有某个选项时，不猜，交给人处理（快手没有 AI 声明选项）。

海外平台的连接器按各平台的公开接口文档实现，接口版本写在连接器里（Graph API `v23.0`、LinkedIn `202505` 等）。平台升级接口时改连接器和 `official.py` 里对应的模拟接口，再跑 `test_official.py`。

适配的测试对象是 `tools/mock-platforms/` 中的模拟页面（`server/tests/test_runner.py` 在真实 Chromium 里跑）：每个平台的登录页、发布页、上传中状态、平台验证弹窗和回执，以及无回执、上传失败等模式。真实平台页面变化时，先在模拟页面复现，再改选择器。某个平台页面变化时，可以单独暂停该平台的账号队列，其他平台照常工作。
