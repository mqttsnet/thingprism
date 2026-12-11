# ThingPrism 开发交接

## 从哪里开始

**ThingPrism 是正式产品名。新仓库 `mqttsnet/thingprism` 是唯一的开发写入目标。** 开始工作前，核对检出目录和 `git remote get-url origin`。实现、测试、迁移、CI、发布配置和开发文档都提交到新仓库。[ThingPrism 仓库](https://github.com/mqttsnet/thingprism)

旧「内容工作台」位于维护者本机的 `workSpace01/多平台系统/`，只作为行为、平台适配和数据导入的参考。不要修改旧代码。需要运行旧代码或测试导入时，使用临时副本和隔离的数据目录。旧账号的登录资料、API Key 和用户素材留在用户环境里，不进仓库。

**以下文档是依据：**

- [产品蓝图](product-blueprint.md)：产品范围、领域对象、仓库目录、分期验收
- [架构](architecture.md)：运行形态、进程与协议、技术栈、本地验证
- [更新与维护](release-maintenance.md)：镜像发布、升级与恢复
- [方案评审](design-review.md)：各项取舍的依据（2026-12-08 已确认）
- [AI 助手：平台的 Agent 核心与 MCP 入口](ai-core.md)：能力注册表、调用网关、AI 与 MCP 的权限和确认、分期（2026-12-11 已确认）
- [AI 中枢：平台级 AI 能力总体设计](ai-hub.md)：命名与一级分组、多智能体、技能、外部 MCP 连接、轨迹、钩子、模型能力档案、对话的通用交互能力、合并后的分期（2026-12-11 已确认）

蓝图里标为「之后」的方向只作记录，不属于当前验收范围。

## 已确认的决策

| 决策 | 结论 |
| --- | --- |
| 首版交付 | Docker 镜像（个人模式、团队模式）；桌面应用从 M0 起提供 macOS、Windows、Linux 未签名构建，签名、公证和自动更新在首个桌面正式版前补齐 |
| 团队化 | 数据模型从 M0 起带工作区和成员；邀请成员和角色在 M4 上线 |
| 数据库 | SQLite 与 PostgreSQL 双目标 |
| UI 库 | Naive UI，与 thinglinks-edge 一致 |
| 研究模块 | 首版只做手动摘录和可插拔网页搜索，不做平台站内采集 |
| TypeScript | 锁定 5.9，vue-tsc 支持 TS 7 之前不升级 |
| 旧系统 | 通过 `import-legacy` 一次性导入，不保留旧接口路径，不做 Swift 首迁 |

## 开发顺序

按里程碑推进，每期都在本地 Docker 中验收。里程碑内部可以按依赖拆分提交。

### M0 工程骨架

建立 monorepo（`apps/web`、`server`、`contracts`、`deploy`）、开发用 compose、Makefile 和 CI。后端完成配置、数据库会话、Alembic 迁移、UUIDv7、统一错误格式、首个管理员初始化、登录会话与 CSRF、工作区上下文和健康检查。前端完成登录页、工作区外壳、导航和由 OpenAPI 生成的类型。

另建 `apps/desktop`（Tauri 2 壳 + PyInstaller sidecar，见[架构](architecture.md#运行形态)）和 `e2e`（Playwright 浏览器用例，针对正式镜像）。

**验收**：`make dev` 一条命令起全栈；`make check` 全绿；空的 SQLite 和 PostgreSQL 库都能迁移到最新；镜像以非 root 运行，数据写入 `/data`；`make e2e` 在个人模式和团队模式下完成初始化、登录、退出、CSRF 拒绝和容器重建后的数据保留；`make desktop-linux` 构建的安装包能启动内置服务并打开界面，强杀壳后服务端随之退出；Desktop 工作流在三个系统上构建并冒烟通过。

### M1 创作闭环

在 `content` 实现作品、文稿、草稿头和修订的创建、保存、重开和追溯；在 `media` 实现 Blob 与素材的上传、浏览、预览和引用保护；在前端 `editor` 实现蓝图列出的图文编辑工具和导出。

检查中文输入法、撤销后保存、页面切换和后台刷新时的编辑状态。用同一作品的两次编辑、重复保存和双窗口操作验证修订关系与冲突处理。验证上传中断、文件缺失、被修订引用时的删除保护，以及容器重建后的素材可读性。

**状态（2026-12-08）**：已完成。后端新增 `content`（作品、文稿、草稿、修订、导出）和 `media`（Blob、素材、引用）模块及 `0002` 迁移；前端新增「创作」「作品库」「素材」和编辑器。`e2e/tests/works.spec.ts` 在个人模式和团队模式下覆盖：两张图的中文作品经历输入法输入、上传中断、调整图序后撤销、设封面、保存、关闭、重开，三种导出的图序和图注一致；双窗口改同一段识别冲突，并从历史恢复另一边的文字；离线编辑恢复后同步；被引用素材不能删除；容器重建后作品和图片可读。文件缺失时编辑器和预览显示占位提示（手动验证）。

### M2 AI 与资料

助手基于选定的作品、附件、资料或有来源的检索结果工作。资料保存为 Source，AI 的文稿改动形成 Suggestion，用户明确采纳后才写入新的 Revision。验证检索失败、来源重开和模型不可用时的提示。

按会话生成并按请求去重。一个会话生成时，其他请求不受阻塞。模型密钥加密入库，容器通过环境变量或受保护的挂载文件注入 `THINGPRISM_SECRET_KEY`。用合成密钥测试更换服务地址和失败恢复。

**状态（2026-12-09）**：已完成。后端新增 `research`（资料、摘录、联网搜索设置）和 `ai`（模型配置、对话、消息、建议、后台生成）模块及 `0003` 迁移；`core/crypto.py` 加密存储 API Key；`integrations/` 下新增 `llm`（OpenAI 兼容流式接口）、`web`（公网网页读取与 SSRF 防护、SearXNG 和 Brave 搜索）和 `documents`（TXT、Markdown、HTML、PDF、DOCX 取文字）。前端新增编辑器旁的 AI 助手、「AI 助手」「资料」「设置」三个页面。

`e2e/tests/writing-assistant.spec.ts` 和 `writing-sources.spec.ts` 用脚本化的模型和搜索服务（`e2e/tests/mock-services.ts`），在个人模式和团队模式下覆盖：没有模型时提示原因，手动编辑照常；服务地址填错时连接测试和回复都给出原因，管理员在另一个标签页改正地址（合成密钥保留不变）后重试成功；润色建议只在采纳后写入正文，采纳前后各记一个修订，调整图序后恢复采纳前的修订，文字、图序和图片都还原；生成期间改动选中的文字，采纳时弹出三栏对照；另一个对话在生成期间照常回答；基于笔记写初稿，回复标注出处，插入后可以撤销采纳；上传文件和摘录；本机和内网链接被拒绝且不发出请求；读不到的网页保留摘要并在重开、重新读取时说明原因；联网搜索未配置、出错和正常三种情况；容器重建后密钥仍可解密，修订、对话、资料和摘录都在。团队模式通过 `THINGPRISM_SECRET_KEY` 注入服务密钥，个人模式使用数据卷里生成的密钥。

顺带修复：数据库会话改为在响应发出前提交（见[架构 · 数据与安全](architecture.md#数据与安全)）。此前 FastAPI 在响应之后才提交，客户端紧接着读取时可能看到旧数据。

### M3 平台稿

同一作品可以为抖音、快手、小红书和闲鱼准备平台稿。每份平台稿是一个 `kind=variant` 的文稿，记录派生时的母稿修订，有自己的修订历史。按平台和内容类型显示可编辑字段与限制（来自 `capabilities.yaml`）。封面裁切生成衍生素材，不覆盖原图。

**验收**：同一母稿派生两份平台稿，只改其中一份；母稿更新后提示可对照更新，人工修改不被覆盖。

**状态（2026-12-09）**：已完成。后端新增 `platforms` 模块（平台目录 `catalog.py`：字段、字数、图片和话题上限）、`content/variants.py`（派生、检查、跟随母稿、导出）和 `0005` 迁移；前端新增「平台稿」页面、平台稿编辑器（按平台显示字段和限制、封面裁切、与母稿对照）。能力表没有单独做成 `capabilities.yaml`，放在 `catalog.py` 里，和检查逻辑一起测试。

`e2e/tests/writing-variants.spec.ts` 在个人模式和团队模式下覆盖：一篇母稿一次派生三份平台稿；按平台检查标题、正文和图片数；母稿更新后提示，对照母稿的改动、当前和更新后的平台稿，只有点「用母稿更新」才写入；导出发布文案和带编号图片的压缩包；「平台稿」页面列出需要处理的稿件；AI 按平台改写后需要采纳才替换；容器重建后平台稿都在。

### M4 账号、环境与分发

已提前完成的登录部分：Google、GitHub 登录与账号绑定，邮箱验证码注册，超级管理员与用户管理（见[架构](architecture.md)「第三方登录」「用户与注册」，浏览器验收在 `e2e/tests/workspace-sign-in.spec.ts` 和 `workspace-users.spec.ts`）。登录方式在「设置 → 登录方式」，用户与注册在「设置 → 系统」，只有超级管理员看得到。之后可补：用邮箱验证码找回密码、通用 OIDC。

实现成员邀请与角色、平台账号、运行环境、代理检测、执行节点协议、账号租约、远程接管、审计日志，以及发布快照、任务、尝试和排期。把旧系统四个平台的网页适配迁入 `integrations/platforms/`，在 `tools/mock-platforms/` 建立模拟页面并写契约测试。

可能产生外部提交前，先持久化版本、账号、通道和本次尝试的阶段。提交超时、回执丢失或进程中断时，查询已有结果或转为待人工确认，**禁止跨通道自动重发**。用模拟平台断言双击、错序回调、提交前失败、提交后断线和重启恢复后的实际提交次数。保留旧系统的覆盖优先级：通用字段 → 单个视频 → 平台 → 账号。

**验收**：两个模拟账号入队后改母稿，提交内容不变；外部提交次数正确；未授权成员无法使用账号；代理出口变化时有提示。

**状态（2026-12-09）**：已完成，在模拟平台上验证；真实平台账号未验证。

后端新增 `accounts`（平台账号、运行环境、代理与出口检测、执行节点、账号租约、授权、登录与接管会话）、`publishing`（发布快照、批次、任务、尝试、排期、回执）、`dispatch`（执行节点协议的服务端、内置执行节点、超时清扫）和 `audit`（操作记录）模块，`workspace` 增加成员管理和邀请链接，迁移 `0006`。`runner/` 是执行节点：个人模式和团队模式的服务进程里各有一个「本机」节点，其他电脑用 `thingprism runner --server … --token …` 接入。`integrations/browser` 管理每个环境的 Chromium，`integrations/platforms/` 是从旧系统迁来的抖音、快手、小红书、闲鱼网页适配，`tools/mock-platforms/` 是四个平台的模拟页面（`make dev-mock` 在开发环境里使用）。

前端新增「分发」（发布任务、排期日历）和「账号与环境」（平台账号、执行节点、代理）两个分组，设置里的「成员」「操作记录」，邀请加入页和远程画面查看器。平台稿编辑器和作品页可以直接发布；工作台显示需要处理的发布，命令面板可以搜索发布任务和账号。

服务端测试（SQLite 和 PostgreSQL）覆盖：入队后改母稿，快照不变；同一请求重复提交只建一次任务；同一账号同时只做一件事，待核对的账号只挡住它自己；旧尝试的回报被丢弃；可能已提交的尝试不会自动重试；执行节点失联后任务转为人工核对；点击平台的发布按钮前要服务端同意；连续失败暂停账号；平台验证交给人；代理出口变化时提示或阻止；未授权成员不能使用账号；删除账号取消它的队列。`server/tests/test_runner.py` 在真实 Chromium 里对模拟页面跑四个平台的发布流程、登录墙和平台验证，以及登录在关闭页面、重启浏览器和容器重建后保持。

`e2e/tests/zz-publishing.spec.ts` 在个人模式和团队模式下覆盖：添加小红书账号后在远程画面里登录；从平台稿编辑器发布，模拟平台收到的标题、正文和两张图与平台稿一致；平台没有给回执时任务停在「待确认」且不提供重试，由人记为已发布；作品页列出发布记录；管理员生成邀请链接，运营注册加入，授权前看到「未授权给你」，授权后可以使用；操作记录里有加入和授权；容器重建后账号仍是登录状态，再发一次成功。

验证中发现并修复的问题：

- 登录在发布后丢失。很多平台把登录放在会话 Cookie 里，执行节点关掉最后一个页面时 Chromium 会丢弃它们。现在每个浏览器常开一个空白页，会话 Cookie 存进环境目录，下次启动时恢复。
- 新装好的服务里，第一个账号添加后不能马上登录。「本机」节点原来在添加第一个账号时才创建，十秒后才上线。现在服务为每个工作区预先建好，两秒内上线；数据库用部分唯一索引保证每个工作区只有一个。
- 容器重建后所有账号的浏览器都启动失败。Chromium 的配置目录锁记着旧容器的主机名。现在执行节点用自己的文件锁确认没有别的进程在用这个目录，再清掉 Chromium 留下的锁。

没有做的部分：

- 账号级的字段覆盖。一篇作品每个平台一份平台稿，同一份平台稿发给多个账号时内容相同。
- 状态推送。前端目前轮询。
- 官方发布 API 通道。

### M5 复盘与 1.0

复盘区分平台回执、送审状态和人工确认，统计只使用已取得的数据。实现 `import-legacy`、脱敏诊断导出，发布 1.0 镜像。

**验收**：一篇作品发两个账号，显示一篇作品、两条任务；旧库副本导入两次结果一致且不额外入队；用上一版本的数据卷完成升级演练；诊断导出不含 Cookie、密钥和用户文案。

**状态（2026-12-09）**：除 1.0 版本号和镜像外已完成；版本号按约定暂用 0.0.1。

- **复盘**：`insights` 模块只用 ThingPrism 自己的发布记录统计（`GET /insights`，按浏览器所在时区分天）。一篇作品发给多个账号，算一篇作品、多条任务。已发出分三种：平台确认、送审中（回执里提到审核）和成员确认。失败按原因归类，并给出处理建议。每个账号列出任务数、成功数、失败数和最近一次问题。阅读、点赞这类平台数据最初显示「未接入」；现在来自官方接口、导入或手填，见下面「复盘数据回流」。前端新增「复盘」分组，可以选时间范围（7、30、90 天）、平台和账号；每天的发出数用柱状图显示，也能切换成表格。
- **诊断包**：管理员在「设置 → 关于与诊断」导出一个 zip，包含：
  - 版本、运行环境和影响行为的设置
  - 本工作区各表的条数
  - 执行节点和账号的状态统计（不含名称）
  - 近 30 天的发布结果统计
  - 最近的警告和错误（日志里的网址、邮箱、IP、令牌和密钥已去掉）

  服务端测试断言包里没有模型 Key、代理密码、执行节点令牌、账号名、作品标题和正文、回执地址和成员邮箱。
- **旧版导入**：`thingprism import-legacy [旧数据目录] [--dry-run] [--workspace …] [--as 邮箱]`。只以只读方式打开旧版的 `studio.sqlite3` 和 `media/`，各类数据这样处理：
  - **素材**：按文件内容识别类型，放进素材库。
  - **平台账号**：建成未登录状态。
  - **草稿**：变成作品，母稿修订的原因记为「从旧版导入」；再按草稿选过的账号和平台设置建平台稿。
  - **发布记录**：按原来的时间和结果进入发布任务，不会入队。排队和定时中的记为已取消并说明原因；执行中或待核对的记为待确认，由人到平台核对。旧任务没有记下来自哪篇草稿，所以作为单独的发布记录保留，不按同名标题关联作品（见蓝图第 4 节）。

  导入过的记录登记在 `legacy_imports`（迁移 `0007`），再运行只补新的。Cookie 和浏览器资料、AI 对话、模型设置（含明文 Key）都不导入，报告里列出它们的数量。旧版还开着（数据目录的锁被占用）时，会提示先退出。
- **升级演练**：`make upgrade FROM=<旧镜像>`（`scripts/upgrade.sh`）。先用旧镜像通过 API 写入作品、图片、修订和模型 Key，再换成新镜像挂同一个数据卷，检查迁移、备份、内容、文件字节、密钥和新页面。从最初发布的 0.0.1（数据结构 0003）升级到当前版本（0007）已通过。`0.0.1` 这个标签之后被覆盖成了数据结构 0007 的镜像；最初那个版本仍可以按摘要拉取：`make upgrade FROM=mqttsnet/thingprism@sha256:245bc4e38933a916b4400fe3925dd64c7f9bff99eb3a9716c68455b3cbc381c6`。从数据结构相同的镜像升级时不会迁移，也就不检查备份。

`e2e/tests/zz-publishing.spec.ts` 增加了复盘和诊断包下载两步。复盘一步检查：一篇作品、两条任务，平台确认和成员确认各 1，平台数据显示「未接入」。个人模式和团队模式都通过。

验证中发现并修复的问题：

- AVIF、HEIC 图片会被当成 MP4 视频收下，因为它们和 MP4 用同一种文件头。现在按文件头里的品牌识别出来并拒绝。
- 在 1280 像素宽的屏幕上，平台稿编辑器打开 AI 助手后会盖住「保存」「发布」。现在这个宽度下助手占预览那一栏，960 像素以下才浮在页面上。

没有做的部分：

- 1.0 版本号和镜像。
- 平台数据（阅读、点赞等）：第一期已做，见「复盘数据回流」。
- 导入旧版的 AI 对话和模型设置，以及按单个账号、单个视频设置的字段；导入报告里会说明。
- 在 Windows 上检测旧版是否还开着：只在 macOS 和 Linux 上检查锁。

### 账号批量管理（借鉴 RoxyBrowser）

**状态（2026-12-09）**：已完成。取舍见 docs/design-review.md 第 3 节「第二轮借鉴」。

- 后端：`POST /accounts/batch`（`batchAccounts`）和 `POST /proxies/import`（`importProxies`），说明见 docs/architecture.md「账号、环境与代理」。`server/tests/test_account_batch.py` 覆盖每种改动、重复操作不写记录、正在使用的账号被跳过、运营只能暂停和恢复授权给他的账号、不存在的账号、代理去重和权限。
- 前端：`features/accounts/` 新增 `AccountTable.vue`（列表）、`BatchBar.vue`（批量栏）、`ProxyImportDialog.vue`（批量导入），筛选在 `accountFilters.ts`，代理行的解析在 `proxyLines.ts`，卡片和列表共用的按钮与菜单在 `accountActions.ts`。显示方式记在浏览器的 `tp.accounts.view`。
- 浏览器测试：`e2e/tests/zzz-accounts.spec.ts` 覆盖搜索写进链接、两个账号一起加标签、带筛选的链接、全选删除，以及粘贴代理后的预览、检测和删除不可用的。

验证中发现并修复的问题：

- SOCKS5 代理的端口上如果是别的服务，检测会返回 500；执行节点启动浏览器前的检测也会因此出错。SOCKS 库的异常不是 httpx 的异常，原来没有接住。现在算作「代理连接失败」。

### 登录检查和账号详情（借鉴 RoxyBrowser）

**状态（2026-12-09）**：已完成。取舍见 docs/design-review.md 第 3 节「第三轮借鉴」，接口和流程见 docs/architecture.md「账号、环境与代理」。

- 后端：会话种类 `check` 和租约种类 `check`，`platform_accounts.last_checked_at`（迁移 0008），`AccountOut.checking`，批量改动 `check_login`，`GET /accounts/{id}/activity`（`listAccountActivity`）。服务端逻辑在 `accounts/service.py` 的 `claim_check`、`check_finished`、`start_due_checks` 和 `sweep_sessions`，派发顺序在 `dispatch/service.py` 的 `next_task`（成员会话 → 到期发布 → 登录检查）。执行节点的 `_check` 在 `runner/agent.py`，页面判断在适配器的 `login_state` / `check_login`，发布前的检查也用同一个判断。配置项 `login_check_lead_hours`。
- 测试：`server/tests/test_login_checks.py` 覆盖检查结果对账号的影响（失效、恢复、验证暂停、检查失败、仍未登录时保留原因、出口变化）、检查给成员和发布让路、批量检查和运营的权限、发布前自动检查的挑选和不重复、排队过久和执行过久的收回；`test_runner.py` 在真实 Chromium 里对模拟平台做三种结果的检查，并确认检查完浏览器会关掉、没有发出任何内容。
- 前端：`features/accounts/useLoginCheck.ts`（发起检查、等结果、提示），`components/AccountDrawer.vue`（详情面板，链接里的 `?account=`），菜单和批量栏的「检查登录」，卡片和列表上的「检查中」和最近检查时间。操作记录的说明文字抽到 `features/audit/details.ts`，操作记录页和详情面板共用。
- 浏览器测试：`e2e/tests/zzz-accounts.spec.ts` 从账号名称打开详情、从面板检查登录、刷新后面板仍在，批量检查遇到平台验证后暂停，处理后再检查恢复正常。模拟平台的控制函数移到 `e2e/tests/support.ts` 的 `mock`。

**注意**：执行节点协议升到 2，远端执行节点要和服务端一起升级。

### 批量添加账号和导出（借鉴 RoxyBrowser）

**状态（2026-12-09）**：已完成。取舍见 docs/design-review.md 第 3 节「第四轮借鉴」。

- 后端：`POST /accounts/import`（`importAccounts`），`service.import_accounts`；新建账号的公共部分抽成 `_new_account`，名称只有空格时拒绝。`server/tests/test_account_import.py` 覆盖各列写入、列表内重复、同名和同平台 ID 跳过、同名不同平台照常添加、未知平台、代理、节点和非成员负责人逐行跳过、再次粘贴不新增、操作记录、数量上限和权限。
- 前端：`shared/lib/csv.ts`（读表格和 CSV、写 CSV、防公式、GB18030 文件），`shared/lib/download.ts` 的 `saveFile`，`features/accounts/accountLines.ts`（按列或按标题读账号、匹配平台、代理、成员和执行节点）、`accountExport.ts`、`components/AccountImportDialog.vue`；账号页标题栏的「批量添加」、筛选栏和批量栏的「导出」、命令面板的「批量添加平台账号」（`?import=1`）。
- 浏览器测试：`e2e/tests/zzz-accounts.spec.ts` 粘贴表格后预览、只添加新的、跳到需要登录的列表，导出文件的列和内容，导出的文件再导入时全部跳过，最后删掉添加的账号。

### 批量添加账号：模板和逐行检查

**状态（2026-12-11）**：已完成。取舍见 docs/design-review.md 第 3 节「第四轮借鉴」，接口见 docs/architecture.md「账号、环境与代理」的批量操作。

- 后端：`AccountImport.accounts` 的每一项是 `AccountImportRow`（`AccountIn` 加可选的 `row`），`AccountSkip.row` 原样返回；旧的调用不带 `row` 照常工作。没有改表，不需要迁移。`server/tests/test_account_import.py` 覆盖跳过的行带回行号、不带行号的也能用、行号从 1 开始。
- 前端：`features/accounts/accountTemplate.ts`（模板和列说明 `COLUMN_HELP`），`accountLines.ts` 返回出错的格（`field`）、原来的单元格、说明行数和读不到的列，检查科学计数法和超长的值；`accountExport.ts` 的 `problemsCsv`（带「行号」「问题」的有问题的行）；`shared/lib/csv.ts` 的 `parseRows`（按表格的算法数行号）；`components/AccountImportDialog.vue` 改成准备、检查、结果三步。
- 测试：`accountTemplate.test.ts`（除标题外都以 # 开头、只有占位内容、没有登录信息列、原样导入添加 0 行）、`accountLines.test.ts`（出错的格、行号、科学计数法、超长、读不到的列、有问题的行再导入）。浏览器测试 `e2e/tests/zzz-accounts.spec.ts` 下载模板、填两行（一行代理不存在）、只看有问题的行、下载有问题的行、添加好的那行，结果页的行号正确。

### AI 任务和 MCP（借鉴 RoxyBrowser）

**状态（2026-12-09）**：已完成，模型用测试中的模拟服务验证；没有接真实模型跑过。取舍见 docs/design-review.md 第 3 节「第五轮借鉴」，流程见 docs/architecture.md「AI 任务」「MCP」。

- 后端：`integrations/llm/tools.py`（两种协议的非流式工具调用），`modules/agent`（工具 `tools.py`、模板 `templates.py`、状态机 `service.py`、执行线程 `runner.py`、接口 `api.py`），`modules/mcp`（访问令牌和 JSON-RPC），迁移 `0010`。`ai.service` 新增 `agent_model`、`agent_endpoint`、`propose`（把文字写成建议），`content.service` 新增只读的 `variant_review`。通知新增「AI 任务等你确认」「定时 AI 任务的结果」两类。
- 测试：`server/tests/test_agent.py` 覆盖两种协议的往返、参数错误、查看后报告、幂等创建、没有模型、发布等确认并以批准人身份执行、拒绝、发布数量上限、写成建议、未知工具和出错、连续出错和步数上限、停止后追加要求、可见范围和角色、重启恢复、定时计算和跳过；`test_mcp.py` 覆盖令牌只显示一次、撤销和操作记录、认证（无令牌、错令牌、别的工作区、外站 Origin、过期）、完整会话、角色与令牌权限组合、写作类工具留下建议并跟随角色变化。`tests/fakes.py` 的模拟模型可以按脚本调用工具。
- 前端：`features/agent/`：「AI 任务」分组（全部任务、定时任务）、任务详情（步骤、确认卡片、停止、追加要求、报告里的站内链接）、「设置 → MCP 与令牌」（创建令牌、客户端配置、工具清单），工作台「需要处理」的等你确认，「新建 AI 任务」。`renderLight` 支持 `/w/…` 站内链接。
- 浏览器测试：`e2e/tests/zzzz-agent.spec.ts` 覆盖发起任务、先查看再停下等确认、工作台提醒、批准后完成并打开报告里的链接、追加要求取消发布再次确认、定时任务立即运行、只读令牌通过 MCP 只看到查看类工具、撤销后 401，以及容器重建后任务和定时任务还在。`e2e/tests/mock-services.ts` 的模拟模型支持非流式的工具调用。

### AI 助手成为平台核心（分期）

**状态（2026-12-12）**：方案已确认，见 docs/ai-core.md。第 0 期（方案文档）完成。第 1 期分两个 PR：

- **1a（本 PR）**：调用网关、MCP 发布在 ThingPrism 里确认、操作记录标来源。
  - 后端：`core/invocation.py`（`Via`、`acting_via`、`current_via`）；`agent/gateway.py`（`available`、`invoke`、`needs_approval`），站内任务的 `_run_step` 和 MCP 的 `mcp_call` 都经它；`agent/approvals.py` 是只给 MCP 的 `get_approval`；`agent_tasks.source`/`source_ref` 和 `audit_events.via`/`via_label`，迁移 `0021_invocation_source`；`GET /audit?source=member|agent|schedule|mcp`。MCP 的查看级调用不记步骤；修改级和发布级记在「MCP · 令牌名」的当天记录里，发布级等确认，批准时立即执行（`decide` 拿 runner 的 `deps`）。
  - 前端：AI 任务列表和详情认出 MCP 记录（插头图标、不显示模型、不能追加要求）；操作记录页显示「经 …」标签并能按来源筛选；令牌「可发布」的说明改为要在 AI 任务里确认。
  - 测试：`server/tests/test_gateway.py`（工具命名、中文说明、不要密钥字段、发布级有确认文案；站内与 MCP 提供的工具和参数一致；MCP 发布等确认、批准后执行一次、拒绝、别人的令牌查不到；MCP 只记改动；AI 任务的操作记录带来源）。现有 `test_agent.py`、`test_mcp.py`、`zzzz-agent.spec.ts` 未改。
- **1b（待做）**：`agent/tools.py` 按域拆成 `agent/capabilities/`，每个能力声明权限点和结果模型。排在「平台用户与权限」（权限点目录 `modules/workspace/permissions.py`，以及它对 `Tool.feature`、`allowed(ctx)` 的改动）和「半自动发布」（也改 `agent/tools.py`）合并之后，两边已约定不同时改同一个文件。网关里按角色过滤只有 `gateway.available` 一处，接权限点时改这里。

**总体设计（2026-12-11 已确认）**：docs/ai-hub.md 把 AI 做成一级分组「AI 中枢」（对话、智能体、技能、连接、自动化、运行记录、策略与用量），在核心方案之上加了多智能体委派、Agent Skills 格式的技能、外部 MCP 连接、按 DeepSeek Harness 轨迹视图设计的运行记录、`core/hooks.py` 钩子，以及输入框的附件、粘贴、链接解析、深度思考、语音转文字等通用能力。两份方案的分期合并在 ai-hub.md 第 16 节。和其他会话的约定：拆分 `agent/tools.py` 排在「登录与注册」「半自动发布」两个分支合并之后；发布配额（每账号每日上限、最短间隔、不发布时段）只在 `publishing` 做一套，AI 策略引用它；执行节点用视觉模型定位单个元素是发布适配器的另一条路径，不经网关（ai-core.md 第 4 节）；第 17 节的七项决定已按推荐确认，产品蓝图的一级入口表已改成「AI 中枢」，界面结构表在第 2 期上线时再改。

### 海外平台（官方接口）

**状态（2026-12-09）**：已完成，九个平台只在模拟接口上验证；没有用真实开发者应用和账号跑过。取舍见 docs/design-review.md 第 3 节「海外平台走官方接口」，流程见 docs/architecture.md「官方接口通道」。

- 后端：`integrations/official/`（`base.py` 和九个连接器：`meta.py` 里的 Instagram、Threads、Facebook，`x.py`、`linkedin.py`、`tiktok.py`、`youtube.py`、`pinterest.py`、`bluesky.py`），`modules/channels`（开发者应用、对外访问地址、授权、令牌续期、签名图片链接、`worker.py` 的发布线程），迁移 `0011`。平台目录新增九个 `channel=official` 的平台（X 的字数按宽字符算 2）。`publishing.service` 新增 `claim_official`、`official_report`；`accounts.service` 新增 `connected`、`official_dispatchable`，官方接口账号不分配执行节点和代理，不能打开浏览器或检查登录。`AccountOut.official` 区分两类账号。
- 测试：`server/tests/test_official.py` 对每个连接器跑授权、发布和续期，另覆盖 X 的字数、应用密钥只显示提示、回调绑定成员与过期、Instagram 从签名链接取图、Bluesky 应用密码和话题、Facebook 选择主页、提交后无应答等人核对、拒绝直接失败、撤销授权后等重新授权、令牌提前续期、官方接口账号没有浏览器、只有运营及以上能授权。模拟接口在 `tools/mock-platforms/official.py`，开发环境的 mock 服务也挂在 `/official/…`。
- 前端：`features/channels/`：「设置 → 海外平台」（对外访问地址、回调地址、各平台应用、所需权限和开发者后台链接），`PasswordConnectDialog`（Bluesky 应用密码）、`TargetDialog`（选择主页或画板）。平台账号页：添加对话框按「浏览器发布」「官方接口发布」分组并可搜索，官方接口账号显示授权的账号和发布位置，下一步是「授权」或「选择主页」，菜单有重新授权和断开授权，从平台回来时提示结果。
- 浏览器测试：`e2e/tests/zzzzz-overseas.spec.ts` 覆盖管理员接入 X 和 Facebook 应用、填写对外访问地址，X 在模拟授权页允许后回来，Facebook 授权后选主页，Bluesky 用应用密码连接，X 从发布对话框发布、Bluesky 通过接口发布，任务详情显示通过官方接口发布，以及容器重建后授权还在、X 再发一次成功。`compose.e2e.yaml` 用 `THINGPRISM_OFFICIAL_ORIGINS` 指向模拟接口。`zz-publishing.spec.ts` 只数自己账号的任务。
- 上线前要做：用真实开发者应用逐个平台验证授权和发布（各平台审核要求不同：未审核的应用多半只能发仅自己可见的内容），确认接口版本仍有效；部署要有公网 https 地址。

### 复盘数据回流（第一期）

**状态（2026-12-10）**：已完成，只在模拟接口和模拟模型上验证；没有对真实平台读过数据。规则：不抓取平台页面、不做反检测；数值只来自官方接口、成员导入的表格或手填，每个数都标明来源和时间；没有可信来源就显示「未接入」，不估算。设计见 docs/architecture.md「平台数据」。

- 后端：
  - 新模块 `modules/metrics`：
    - `post_metrics`：只追加的观测值，带来源 `official|import|manual` 和操作人。
    - `metric_pulls`：官方读取的排期。
    - 接口：`GET/POST /publish/jobs/{id}/metrics`、`POST /publish/jobs/{id}/metrics/refresh`、`POST /metrics/import`。
  - `publish_jobs` 新增 `post_id`、`post_url`，官方接口发布成功时写入（`runner/protocol.Report.post_id`）。迁移 `0014`。
  - `integrations/official` 新增 `metrics()`：YouTube（`videos.list` 统计）和 Bluesky（公开 AppView）已实现，其他七个平台返回「未接入」（`NotConnected`）。
  - `channels/worker.py` 新增读取线程：发布后 1 小时、1 天、3 天、7 天、30 天读取，并提供「从平台更新」。
  - `insights` 的作品、平台稿、账号和总计带上指标合计、样本量和来源。
  - AI 新增只读工具 `post_metrics`（AI 任务和 MCP 都能用）；模板「周复盘」改为比较平台稿、账号和发布时段，写明样本量和来源，不下因果结论。
  - 操作记录新增「手填平台数据」「导入平台数据」。
- 测试：
  - `server/tests/test_metrics.py`：
    - YouTube 和 Bluesky 读取（隐藏的点赞记为未知，不记为 0），其他平台未接入。
    - 读取节奏（检查点、合并错过的、平台不可用时重试、30 天后停止）；多进程领取不重复；授权失效时保留旧值并说明原因；「从平台更新」5 分钟限一次；没有官方接口的平台不能更新。
    - 手填的来源和操作人，新观测值优先，未来时间和负数被拒。
    - 按链接（带跟踪参数、缺协议）和帖子 ID 匹配；重复导入不重复写入，只写变化的值。
    - 对应多条任务和只按标题找到的行不自动关联；成员选定后记住帖子 ID，但通用的「发布成功」页链接不记。
    - 工作区隔离；只读和编辑角色 403；运营只能写授权给自己的账号。
    - 复盘合计、样本量和来源；AI 工具的分组统计和 MCP 列表。
  - `test_official.py` 的模拟传输支持重复的查询参数。
- 前端：
  - 复盘：「平台数据」卡片显示每项指标的合计、样本量（n/已发出条数）和来源，例如「官方接口 · 2 小时前」「导入 · 12-08」。作品表和账号表增加阅读/播放、点赞、评论三列；作品可以展开，看每个平台稿和每个账号的五项数据。没有数据的显示「未接入」。
  - 页头「导入数据」（`MetricImportDialog.vue`）：粘贴或选 CSV，按标题认列；按平台取整的约数（如「1.2万」）不收。先检查对应的发布，需要选择的行给出候选，再导入。
  - 任务详情「平台数据」（`JobMetricsPanel.vue`）：最新值和来源、官方读取的下次时间和最近的错误、「从平台更新」「手填」和记录。
  - 解析和来源标签有单元测试（`features/insights/metrics.test.ts`）。
- 浏览器测试：`e2e/tests/zzzzzz-metrics.spec.ts`。
  - 先检查复盘五项都是「未接入」。
  - Bluesky 帖子在模拟接口设好数据后「从平台更新」，显示「官方接口 · 刚刚」，阅读仍是「未接入」。
  - 导入小红书表格：一行按链接自动对应，一行只有标题、由人选定，一行找不到；重复导入显示「导入过」。
  - 复盘的合计、来源和作品展开明细正确。
  - 用模板「周复盘」跑 AI 任务（模拟模型），工具结果里有样本量、合计、中位数和来源，报告存为笔记。
  - 容器重建后数据还在。
  - 其他文件的改动：`zz-publishing.spec.ts` 的复盘一步改为检查五项「未接入」；`zzzz-agent.spec.ts` 重建后只数自己的 AI 任务，不算周复盘那一条。
  - `make check`、`make test-pg` 通过；`make e2e` 在个人模式和团队模式下都通过。

没有做的部分：

- 真实平台验证：YouTube 和 Bluesky 的读取只在模拟接口上跑过。YouTube 用的是授权时已有的 `youtube.readonly`；未经 Google 审核的应用上传的视频是私享的，统计仍可读，但没有实测。
- 其他七个海外平台（Instagram、Threads、Facebook、X、LinkedIn、TikTok、Pinterest）的数据接口：多数要另申请读取权限或付费档，第一期都显示「未接入」，可以导入或手填。
- 分享次数和观看时长：YouTube 的这两项在 YouTube Analytics API 里，要另一个授权范围，没有读取。
- 国内平台只支持导入和手填。各平台创作者中心导出表的列名只按常见写法认，没有拿真实导出文件逐个核对过；认不出的列需要用户改标题。
- 导入的帖子 ID 只认 ThingPrism 记下的 ID 或链接里像 ID 的一段。浏览器发布的国内帖子回执里通常没有帖子链接，第一次导入多半要按标题由人选定，选定后才记住 ID。
- 复盘按每条帖子的最新值相加，不按「发布后第 N 天」对齐，所以发得早的帖子数值通常更大。AI 工具和页面都提示了这一点，但没有做对齐的比较。
- 没有导出指标、没有删除或更正已写入的值（只追加；更正就是写一条更新的观测值）。

### 版本更新提醒（借鉴 Cockpit Tools）

**状态（2026-12-11）**：已完成，GitHub Releases 只在测试中模拟；没有对真实 Release 跑过自动检查。服务端从不自己安装更新。设计见 docs/release-maintenance.md「升级」「更新检查与提醒」。

- 后端：`integrations/web/releases.py`（读取 GitHub Releases、语义化版本比较），新模块 `modules/updates`（`update_state` 单行表，迁移 `0015`；`GET /api/updates`、`POST /api/updates/check`、`PUT /api/updates/settings`，只给超级管理员；`checker.py` 的后台线程按周期检查，多进程用条件更新领取；`on_new_release` 让系统通知每个版本只发一次）。`core/health.py` 的中间件给每个响应加 `X-ThingPrism-Version`。设置项 `THINGPRISM_UPDATE_CHECK`、`THINGPRISM_UPDATE_URL`、`THINGPRISM_DEPLOYMENT`（镜像设 `docker`，`make image` 设 `source`，桌面 sidecar 设 `desktop`）。`accounts.service` 新增 `count_remote_runners`。
- 源码更新：`scripts/update-source.sh`（`make update`）只沿发布标签往前走，本地有改动、已经比目标新、或有发布里没有的提交时拒绝；`--native` 用 uv 和 pnpm 重建，`--preview` 包括预览版。
- 测试：`server/tests/test_updates.py` 覆盖版本排序、检查和渠道、跳过此版本、已是最新、失败保留上次结果并说明原因、部署者关闭、只有超级管理员、多进程只检查一次、周期和失败重试、每个版本只通知一次且跳过的不通知、通知出错不影响检查、桌面版按系统和架构挑安装包；`test_system.py` 检查版本响应头；`apps/web/src/app/updates/versions.test.ts` 覆盖前端版本比较和「已从 vA 更新到 vB」。
- 前端：`app/updates/`：侧边栏「有新版本」、「发现新版本」弹窗（发行说明、按部署方式给出更新命令或安装包、数据安全说明、跳过此版本、稍后）、顶部「已更新，刷新页面」和「正在重新连接」横幅、旧页面的按需文件失效时自动刷新一次。「关于与诊断」重做：版本与检查、更新设置、开源仓库和问题反馈、MqttsNet 社区、版权。登录页底部显示版本、仓库和版权。「执行节点」页标出版本和服务端不同的远端节点。
- 国际化：`shared/i18n`（vue-i18n，`zh-CN` 和 `en`，按浏览器语言）是界面翻译的基础，各区域的文字放在旁边的 `messages.ts`。更新相关的界面（弹窗、侧边栏入口、顶部提示、关于与诊断、执行节点的升级提示）都有中英文；服务端返回安装包类型和错误代码，由前端翻译。通知、公告和邮件服务的界面也有中英文（docs/notifications.md 2.4）。发行说明用 `<!-- lang:… -->` 分语言（`docs/releases/X.Y.Z.md` 写亮点），弹窗显示读者语言的部分。其余页面还是中文。
- 和系统通知对接：通知模块合并后，在 `notifications` 里 `updates.on_new_release(...)` 调 `notify_superadmins(session, Category.SYSTEM_UPDATE, …)`；两个分支都用了迁移 0015，后合并的顺延到 0016。
- 还没做：桌面应用内下载并覆盖安装（Tauri updater，需要单独的更新签名密钥、`latest.json` 清单和发版流程改动）；移动端的 `api_level`、`min_app_version`（docs/mobile-apps.md 4.8，和 App 一起做）；没有浏览器测试。

### 模型配置：全部模型、可搜索、编辑时列表还在

**状态（2026-12-11）**：已完成。问题：编辑模型服务时下拉框只剩已选的模型（打开表单时清空了获取到的列表，服务端也不保存），要再点「获取模型」；模型多时不能搜索；不选就只有默认模型，最多选 50 个。

- 后端：`ai_providers` 新增 `all_models`、`catalog`、`catalog_at`、`catalog_error`（迁移 `0017`，已有配置迁移为「指定模型」，行为不变）；新建时不选模型即为「全部模型」；`GET …/ai/providers/{id}/models` 读保存的列表，`POST …/models/refresh` 用已保存的密钥重新读取，失败保留旧列表；新建和修改可以带上表单读到的列表（`catalog`）；指定模型上限 500。只改默认模型时不会把「全部模型」的列表变成指定模型。
- 前端：「设置 → AI 模型」表单分「全部模型 / 指定模型」，指定时用可搜索的穿梭框（虚拟滚动）和手动添加；默认模型可搜索；编辑时立即显示保存的列表，过期时后台刷新；卡片上「全部模型 · N 个」或最多 12 个已选模型。`ModelPicker.vue` 和 `modelChoices.ts` 取代对话侧栏、AI 任务、定时任务里各自的模型下拉框。
- 测试：`server/tests/test_ai.py`（全部与指定、切换后各自保留、改默认不改列表、列表保存与刷新、失败保留、换地址清空、测试连接时刷新、只有管理员能读和刷新）；`modelChoices.test.ts`；`e2e/tests/writing-assistant.spec.ts` 新增「编辑时不点获取模型也能看到全部模型、已选的仍选中」，并用搜索在穿梭框里选模型。

### 平台安全（阶段一）

**状态（2026-12-11）**：已完成。设计和后续阶段见 [docs/security.md](security.md)。

- 两步验证：验证器（TOTP）加 10 个一次性恢复码。密码登录和 Google、GitHub 登录都要过第二步；同一个码只收一次；验证码错 5 次要从密码重新开始。开启时要输入当前密码，开启后其他设备下线；关闭要密码加验证码或恢复码。超级管理员在用户列表重置（对方全部设备下线），服务器上可以用 `thingprism users reset-mfa <邮箱>`。迁移 `0018`。
- 安全日志：实例级 `security_events`，和工作区的操作记录分开。超级管理员在「设置 → 系统 → 安全日志」按类别、只看失败和 IP 筛选；每个人在「设置 → 账号安全」看自己的登录活动。
- 登录防护：同一邮箱 15 分钟内失败 10 次、同一 IP 50 次后返回 429，不存在的邮箱一样计数；`THINGPRISM_FORWARDED_ALLOW_IPS` 配置可信代理。
- 设备：会话记录 IP、浏览器、登录方式和最近活动，可以单独下线或下线其他全部设备。
- 安全响应头和网页 CSP。

没有做的部分（阶段二、三）：强制两步验证和敏感操作重新验证、日志封存和外送、新设备登录提醒、通行密钥、浏览器资料加密。只用测试里按 RFC 6238 算出的验证码验证过，没有在真机验证器上逐个试过；码的格式是各家验证器通用的 SHA-1、6 位、30 秒。

### 发布合规与 AI 内容标识（账号运营第 0 期）

**状态（2026-12-12）**：已完成。第 0 期还有执行节点浏览器加固（WebRTC 不绕过代理、页面不能访问本机和内网、权限一律拒绝、带密码的 SOCKS5 走本地中转），已在 #43 合并。设计见 docs/architecture.md「AI 生成内容标识」「发布前合规检查」「平台适配维护」，取舍见 docs/design-review.md 第 9 节。

- **封面和发布选项**：由固定步骤完成（`integrations/platforms/base.py` 的 `set_cover`、`set_options`，每个平台的 `controls`）。设置后读回核对，页面上没有的选项交给人。模拟页面增加了封面区和选项组（tools/mock-platforms/README.md）。
- **平台规则说明**：`catalog.py` 的 `automation_note`、`semi_recommended`。发布窗口按平台显示，选自动发布时额外提醒。
- **AI 标记**：`works.ai_generated_at`、`ai_cleared_at`、`ai_cleared_by`（迁移 `0020`，按已有的 `ai_accept` 修订补标）。
  - 作品页和平台稿编辑器显示「含 AI 生成内容」；新建的平台稿默认声明。
  - 管理员可以去掉标记（`clearWorkAiLabel`），写入操作记录。
- **合规检查**：`modules/platforms/compliance.py`。没声明 AI 在国内平台是错误，其余是要确认的提醒（`Issue.confirm`）。
  - 接口：`POST /publish/check`（`checkPublish`），`PublishIn.confirmed`，没确认时返回 409 `needs_confirmation`。
  - AI 任务的发布确认卡片列出这些提醒，批准即确认。
- **测试**：
  - `server/tests/test_compliance.py`：每条规则的正反例、声明选项、标记和去掉标记的权限与记录、确认后才入队、没声明不能发。
  - `test_runner.py`：在真实 Chromium 里设封面和选项，页面没有的选项交给人。
  - 浏览器测试 `e2e/tests/zz-publishing.spec.ts` 最后两步：
    - 发布窗口说明原因，勾选确认后才能提交；
    - 管理员去掉标记，操作记录里有这一条。
- **局限**：
  - 合规检查是按文字的规则匹配，会漏判或误判。
  - AI 标记按作品、不按每张图或每段字。
  - 快手、闲鱼没有 AI 声明选项，要在正文写明。
  - 真实平台的选项名称以模拟页面为准，没有对真实页面核对过；平台改版时先改模拟页面，再改 `controls`。

## 旧系统回归依据

下列路径和测试数字只适用于旧工作区。迁移时在新仓库记录实际执行的用例、环境和结果。

| 只读参考 | 接手时核对的行为 |
| --- | --- |
| `content_studio/store.py` | 每账号任务互斥；登录中和待核对的账号保持占用；定时领取走索引；旧尝试的回调不能覆盖新尝试；请求签名去重；重启时把执行中的任务转为待核对 |
| `content_studio/publishing/` | 已有网页适配：抖音和快手视频、小红书视频和图文、闲鱼预填后人工上架 |
| `content_studio/assistant/preview.py` | 画面预览与输入转发、出站请求的公网地址校验，可作为远程接管和 SSRF 防护的参考 |
| `tests/test_publish_queue.py`、`tests/test_state_queries.py`、`tests/test_workspace_refresh.py` | 优先复核队列、索引查询、历史分页和界面刷新。旧版在 macOS 上记录 177 项，其中 166 项通过，11 项因浏览器生命周期超时失败，原因待查 |

复核旧行为时，在临时副本中安装 `requirements-publisher.txt` 和对应的 Chromium，用临时数据目录启动 `python server.py --data-dir <临时目录>`，运行 `python -B -m unittest discover -s tests -v`。分别记录浏览器启动、业务断言和关闭的耗时，以区分业务回归和清理超时。

## 完成条件

用同一版本的 Docker 镜像，在个人模式和团队模式下，从建作品、编辑、选素材，走到平台稿、发布到模拟平台、回执核对和复盘，并完成升级和恢复演练。记录已验证的部分、真实账号的授权条件和仍待验证的环境。模拟平台通过与真实平台通过分开记录。
