# ThingPrism 方案评审与优化建议

**状态** 已确认（2026-12-08，第 11 节五项决策全部按建议执行），已回写四份文档 · **日期** 2026-12-08
**实施备注** M0 实现时，模块边界检查改用 `server/tests/test_architecture.py`（AST 扫描），没有引入 import-linter，因为后者不便表达「只能导入对方的 service/schemas」这条规则。
**实施备注（2026-12-08，决策 1 调整）** 维护者要求提前支持桌面三端构建。M0 加入了 `apps/desktop`：Tauri 2 壳以 sidecar 方式运行 PyInstaller 冻结的 `thingprism all`，前端与 Docker 版完全相同，壳内没有业务代码。这样做的额外成本只有构建脚本和一个三系统 CI 工作流。原先担心的签名、公证、更新器和跨系统验收仍然延后到首个桌面正式版，所以「核心功能优先」的结论不变。
**评审对象** 同目录下的 [产品蓝图](product-blueprint.md)、[架构](architecture.md)、[开发交接](claude-handoff.md)、[更新与维护](release-maintenance.md)（从旧工作区原样带入）
**依据** 旧「内容工作台」源码（只读）、`mqttsnet/thinglinks-edge` 的工程约定、RoxyBrowser 公开产品页，以及 2026-12-08 在 npm/PyPI 上查到的版本

确认后，把第 10 节的改动回写到四份文档。在那之前，四份文档保持原样，作为基线。

---

## 0. 结论

**以下决策保持不变。** 它们已在旧系统验证过，方向正确：

- 以作品（Work）和修订（Revision）为核心。已保存的修订不可变。
- 发布快照冻结投稿内容，队列只读快照。
- 提交后结果未知时进入人工核对，**禁止跨通道自动重发**。
- 每个账号同一时间只允许一个操作，请求按签名去重，旧尝试的回调不能覆盖新尝试。
- 编辑器用 Tiptap，文档存为带 `schemaVersion` 的 JSON，导出物都由已保存的文档派生。
- 后端用 Python + FastAPI + Playwright，前端用 Vue 3 + TypeScript + Vite。

**建议调整六件事：**

| # | 调整 | 一句话理由 |
| --- | --- | --- |
| 1 | 首版改为 **Docker/Web 优先**，桌面三端延后 | 四端同时首发时，签名、公证、sidecar 打包和三系统 Playwright 的工作量会压过核心功能 |
| 2 | 定位从「本机单用户工具」改为 **可自托管的团队内容运营平台**，数据模型从第一天带工作区、成员和审计 | 多租户事后补，要改每张表和每个查询 |
| 3 | 拆分 **控制面（API）** 与 **执行节点（Runner）**。浏览器自动化不跑在 API 进程里，Runner 可以部署在成员本机或指定的网络出口 | 隔离崩溃，避免机房 IP 发布的风险，Cookie 留在执行端 |
| 4 | 新增 **平台账号 / 运行环境 / 代理** 三个独立对象（借鉴 RoxyBrowser），取代旧版「账号即浏览器资料目录」 | 换代理、迁移环境、团队共享都需要这一层 |
| 5 | 修正技术栈：TypeScript 锁 **5.9**，引入 **SQLAlchemy + Alembic**，UI 去掉 Flexy 改用 **Naive UI**，本地模型改为对接 **OpenAI 兼容端点** | 见第 5 节。其中 TS 7 问题已实测 |
| 6 | 收紧首版范围：平台站内采集、Swift 首迁、应用内更新、本地模型打包、指纹伪装都**不进首版** | 功能要精，把精力留给创作和分发的主路径 |

---

## 1. 现方案的问题

| # | 问题 | 出处 | 影响 | 建议 |
| --- | --- | --- | --- | --- |
| P1 | 首版要求三桌面 + Docker 同时验收，还要做签名、公证、更新器、Swift 首迁 | 交接 §8、架构「四端并行」、维护全文 | 一个开源项目的首版几乎验收不完，核心功能被交付工程拖住 | Docker 先行，桌面作为后续里程碑（第 2 节） |
| P2 | 单用户、单进程的假设：「本轮仍是本机或单实例模型」「一个 Uvicorn 工作进程 + 一个调度器」 | 蓝图 §5、架构技术栈 | 和团队化、代理、多执行节点冲突，后补要重写数据层 | 每张业务表带 `workspace_id`，每次写入记录操作人。API 无状态，调度与执行分进程（第 4 节） |
| P3 | 浏览器自动化与 API 同进程 | 旧 `Publisher` 线程 + 新方案「同一 Python 服务调度」 | Chromium 卡死或内存暴涨会拖垮 API。部署在云端时，平台看到的是机房 IP | 抽出 Runner，通过拉取与租约协议工作 |
| P4 | 账号与浏览器资料目录 1:1 绑定，没有代理 | 旧 `browser.py` 中每个账号一个 `launch_persistent_context`，全文没有 proxy | 无法给账号配出口 IP，无法迁移或转交环境，也无法团队共享 | 拆出 Account / Environment / Proxy（第 3 节） |
| P5 | 版本表把 TypeScript 7.0.2 列为候选 | 架构「版本候选与锁定」 | **实测**：`vue-tsc 3.4.1` 搭配 `typescript 7.0.2` 启动即崩溃（`ERR_PACKAGE_PATH_NOT_EXPORTED: ./lib/tsc`），搭配 5.9.3 能正常报出类型错误 | 锁 TS 5.9.x，与 thinglinks-edge（`typescript ^5.9.3`）一致，等 Vue 工具链正式支持 TS 7 再升级 |
| P6 | 数据层只写了「SQLite」，没有迁移工具。旧库是单表 `records(kind,id,data JSON)` 加表达式索引 | 旧 `store.py`、架构「数据」 | 关系约束、引用保护、多租户隔离都难以表达，schema 版本靠手写 | 关系表 + SQLAlchemy 2 + Alembic，SQLite 与 PostgreSQL 双目标 |
| P7 | 旧前端用 Flexy 6.1.0 主版模板 | 旧 README、交接 §8「核对再分发许可」 | 商业模板的衍生样式不能放进 Apache-2.0 仓库 | 不带入。用 Naive UI，与 thinglinks-edge 一致 |
| P8 | 随包分发本地模型（llama.cpp + Qwen3-8B，安装脚本只面向 Apple 芯片） | 架构 AI 行、旧 `install-local-ai.py` | 四端 × 架构 × 模型的验证矩阵爆炸 | 只实现 OpenAI 兼容 Chat Completions。Ollama、LM Studio、vLLM、llama.cpp server 都能直接接入 |
| P9 | 研究模块要在四个平台站内检索采集，旧 `search/` + `preview.py` 约 1400 行 | 蓝图「素材与资料」、交接 §5 | 反爬、验证码、服务条款风险高，页面一改就坏，维护最重 | 首版只做手动收藏链接、摘录和来源，加一个可插拔的网页搜索接口 |
| P10 | 要求「保留旧接口的全量状态读取、按页查询…语义」，并把 Swift 首迁列为验收项 | 交接 §1、§8、维护「交付验收」 | 新前端不会调用旧接口，保留线上兼容是负担。旧版实际用户很少（推断） | 保留**行为语义**（分页、Range、幂等），不保留旧路径。旧数据通过 `thingprism import-legacy` 一次性导入 |
| P11 | 草稿恢复依赖浏览器 localStorage | 旧 README、架构「断网编辑」 | 多设备、团队、容器场景下数据丢在某个浏览器里 | 服务端保存可变的草稿头（乐观锁），检查点修订不可变。IndexedDB 只做断网缓冲 |
| P12 | 平台稿（Variant）单独一套修订机制 | 蓝图 §2 | 与 Revision 重复：两套冲突检测、两套保存接口 | 统一为 `Document(kind=master|variant)` + `Revision`，见第 3 节 |
| P13 | 维护方案把桌面更新器、换钥、兼容清单、对照 Cockpit Tools 都放进首版 | 维护全文 | 首版不发桌面，这些都用不上 | 拆成两段：现在只做「服务端镜像发布」，桌面发行留到桌面阶段（第 8 节） |
| P14 | 模型 API Key 明文存在 SQLite | 旧 `assistant/providers.py` | 团队部署有泄露风险 | 用 `THINGPRISM_SECRET_KEY` 做信封加密。代理密码同样处理 |

---

## 2. 产品定位与分期

**定位**：可自托管的 AI 内容运营工作台，覆盖 **创作 → 平台稿 → 账号与环境 → 分发 → 复盘**。发布只是其中一环，账号与环境运营是独立的一级能力。

**一级导航**：创作 ｜ 作品库 ｜ 素材 ｜ 分发 ｜ 账号与环境 ｜ 复盘 ｜ 团队与设置

**运行形态**：

- **个人模式**：`docker compose up` 起一个容器，API、调度和 Runner 同进程，SQLite，本地文件。首次启动创建管理员，默认只监听 `127.0.0.1`。
- **团队模式**：API、调度、Runner 分开部署，PostgreSQL，可选 S3 兼容存储。远程 Runner 主动连接服务端。

### 分期

顺序按「先打通无需账号的创作，再接 AI、平台稿、发布、复盘」。每期都要能在本地 Docker 里演示和验收。

| 里程碑 | 内容 | 完成的依据 |
| --- | --- | --- |
| **M0 工程骨架** | monorepo、`compose.dev.yaml`、CI（lint / 类型 / 测试 / 镜像）、Alembic、OpenAPI 生成 TS 类型、最小登录（首个管理员）、工作区上下文 | `make dev` 一条命令起全栈，`make check` 全绿，空库能迁移到最新 |
| **M1 创作闭环** | 作品库，编辑器（标题、段落、列表、图片与图注、拖动排序、封面、撤销重做），服务端草稿与修订，双窗口冲突，素材上传与引用保护，导出（带图 HTML 包、Markdown、纯文本） | 带两张图的中文作品经历保存、关闭、重开、导出，顺序和图注一致。两个窗口改同一段能识别冲突，旧文本可找回。容器重建后数据完整 |
| **M2 AI 与资料** | OpenAI 兼容模型配置（密钥加密）、大纲和初稿生成、选区润色 / 缩写 / 改写、建议侧栏（采纳 / 放弃 / 撤销）、资料摘录与来源、对话与附件问答（TXT / MD / PDF / DOCX） | 生成期间改了底稿，建议先对照再采纳。模型不可用时可以继续手工编辑。采纳后产生可追溯的修订 |
| **M3 平台稿** | 平台能力表（字段、字数、图片数、比例），从母稿派生平台稿，AI 提议平台稿，封面裁切（生成衍生素材，不覆盖原图），按平台预览与导出 | 同一母稿出两份平台稿，只改其中一份。母稿更新后提示「可对照更新」，不覆盖人工修改。不发布也能复制或导出使用 |
| **M4 账号、环境与分发** | 成员与角色、平台账号、运行环境、代理（出口 IP 检测）、Runner 与租约、远程接管（画面串流）、发布快照、任务与尝试、排期、四平台适配器（迁旧）、模拟平台契约测试、审计日志 | 用两个模拟账号入队后再改母稿，提交的内容不变。双击、错序回调、提交后断线、重启恢复后，外部提交次数仍为 1。没有授权的成员无法使用该账号 |
| **M5 复盘与 1.0** | 按作品和账号的任务统计、回执与失败原因、`import-legacy`、诊断导出（脱敏）、文档站、1.0 镜像发布 | 一篇作品投两个账号，显示一篇作品、两条任务。旧库导入两次结果一致，且不额外入队 |
| **之后** | Tauri 桌面（内嵌 Runner + 个人模式）、官方 API 通道、Yjs 协同编辑、审批流、指标导入、OIDC、S3 | 按需求触发，见蓝图 §5 的扩展表 |

### 首版明确不做

平台站内搜索与采集、浏览器指纹伪装或反检测、验证码自动处理、多窗口同步操作、图片生成、画布排版、本地模型打包、应用内更新、跨设备实时协同、平台指标抓取。

---

## 3. 领域模型（调整后）

```text
Workspace ─┬─ Membership(User, Role) ── AccountGrant(member → account)
           ├─ Work ─┬─ Document(kind=master) ── Revision*（不可变，parent_id）
           │        └─ Document(kind=variant, platform) ── Revision*
           │                 └─ derived_from_revision_id → 母稿 Revision
           ├─ Asset ── Blob(sha256，不可变)        Source ── Excerpt
           ├─ Suggestion(target_revision, selection, patch, status)
           ├─ PlatformAccount ─1:1─ Environment ─0..1─ Proxy
           │                          └─ runner_id（资料目录在哪个 Runner 上）
           ├─ Job ── PublicationSnapshot（冻结字段 + blob 哈希）
           │    └─ Attempt*（channel, phase, receipt, attempt_no）
           ├─ Lease(account_id) ── holder: job | login | takeover
           └─ AuditEvent（append-only）
```

### 模块划分（后端）

| 模块 | 负责写什么 | 相比原蓝图的变化 |
| --- | --- | --- |
| identity | 用户、会话、API Token、成员与角色 | **新增** |
| workspace | 工作区、偏好、旧 ID 映射 | 不变 |
| content | 作品、Document、Revision、草稿头、冲突检查 | Variant 并入 Document |
| media | Blob、Asset、衍生素材、引用计数与回收 | 改为内容寻址 |
| research | Source、Excerpt、可插拔网页搜索 | 去掉平台站内采集 |
| ai | 模型配置、对话、技能、Suggestion | 不变 |
| accounts | 平台账号、Environment、Proxy、Runner、Lease、授权 | 原 `channels` 扩展并改名 |
| publishing | 快照、排期、Job、Attempt、回执 | 不变 |
| insights | 只读统计 | 不变 |
| audit | 审计事件（谁、何时、用哪个账号和代理、做了什么） | **新增** |

### 从旧系统继承、必须写成测试的规则

| 规则 | 内容 | 旧系统出处 |
| --- | --- | --- |
| R1 账号互斥 | 对账号的任何操作（发布、登录、人工接管）都先取得 Lease。登录中、待核对的状态继续占用 | `FREE_ACCOUNT` 条件、`connecting` 状态 |
| R2 请求去重 | 幂等键 + 内容签名。同键不同签名返回 409，同键同签名返回原结果 | `requests` 表、`add_jobs` |
| R3 尝试号守卫 | 回调携带 `attempt_no`，与当前尝试不符时丢弃 | `dispatch_next` 中的 `callback` |
| R4 未知结果不重发 | 进入 `submitting` 后中断，一律转为 `awaiting_confirmation`，不自动重试、不换通道。重启时把 `running` 转为待核对 | `Store.__init__` 恢复逻辑 |
| R5 快照冻结 | 队列只读快照，素材按 blob 哈希取 | 蓝图 §2 |
| R6 数据隔离 | 所有查询按 `workspace_id` 限定，账号按授权限定 | **新增** |
| R7 引用保护 | 仍被 Revision 或快照引用的 Blob 不回收 | 旧版启动时清理未登记的媒体文件 |

### 账号、环境与代理（借鉴 RoxyBrowser，按本项目裁剪）

RoxyBrowser 把「profile（窗口）」作为隔离边界：每个 profile 有独立的 Cookie、缓存和代理，账号（Account Hub）、项目和标签是另外的对象。团队可以在**不暴露凭据**的前提下共享已登录的窗口，有审计日志，执行和凭据保留在本地。另外它有「风险熔断」：出现验证码或频率异常时自动暂停。

本项目采用其中的结构，不做指纹对抗：

- **PlatformAccount**：平台、平台侧 UID 或昵称、状态（未登录 / 正常 / 需验证 / 停用）、分组与标签、负责人。
- **Environment**：一个独立的 Chromium 用户数据目录，加上启动参数（`zh-CN`、时区、视口）、代理绑定和所在 Runner。默认与账号 1:1。
- **Proxy**：类型（HTTP / HTTPS / SOCKS5）、地址、凭据（加密）、标签、检测结果（出口 IP、归属地、延迟、检测时间）。绑定是**粘性**的，每次启动环境前做一次出口检测。出口 IP 或归属地变化时在账号上提示，可配置为阻止发布。
  - 技术注意：Chromium 不支持带用户名密码的 SOCKS5 代理，Playwright 的 proxy 认证只适用于 HTTP 代理。需要在 Runner 内做本地转发。旧 `preview.py` 已有出站转发和公网地址校验代码，可以参考。
- **Runner**：执行节点，注册后用 Token 主动连接服务端（可以在 NAT 后面），心跳并上报能力（平台、浏览器版本、环境列表）。领取任务时只领自己持有环境的账号。
- **风险熔断**：同一账号或代理在短时间内连续遇到验证、登录失效或提交失败时，自动暂停该账号的队列，交给人处理。
- **团队共享**：授予成员「使用」某账号，成员通过画面串流远程接管该环境，完成扫码、验证或人工上架。**成员拿不到 Cookie**。导出或转交环境只限管理员，并写入审计。

**不做**：Canvas/WebGL 噪声、UA 伪装、指纹库、验证码识别。理由有三：开源仓库承担的合规风险、维护成本无底，以及它与「人在回路中」的产品原则冲突。

**第二轮借鉴（2026-12-09）**：M4 做完后再对照 RoxyBrowser 的窗口列表和代理管理，补上账号多起来以后最常用的操作。

采用：

- **列表视图和筛选**：账号页可以在卡片和列表之间切换，列表一行一个账号，一眼看到状态、谁在用、执行节点、代理和出口、标签、负责人和最近登录。按名称、平台 ID、备注或标签搜索，再按平台、状态、标签、负责人和执行节点筛选。筛选条件写在链接里，可以收藏或发给同事；命令面板搜到账号后直接打开筛好的列表。
- **批量修改**：在列表里勾选账号后，一次暂停或恢复发布、加减标签、换负责人、换代理、换执行节点、授权或删除。正在使用的账号会跳过，并逐个列出原因，不会半途失败。
- **代理批量导入**：一次粘贴多行，支持常见写法（`主机:端口:用户名:密码`、`用户名:密码@主机:端口`、带协议的网址、从表格复制的空格或制表符分隔）。导入前预览每一行的结果，导入后三个一组检测出口，不可用的一键删除。新建代理时也可以把整行粘贴进「主机」，各栏自动填好。
- **共用代理提醒**：修改一个有账号在用的代理的地址或凭据时提醒影响几个账号，因为它们的出口会一起变。
- **下一步按钮**：卡片和列表的主按钮只给当前最该做的一步（登录、处理验证或恢复发布）；做不了时说明原因，比如执行节点离线或账号正在使用。

没有采用：

- **分组作为权限边界**：标签加上批量授权已经能表达「这组账号给谁用」，再加一层分组会多出一套权限规则。
- **回收站**：删除前会确认，并说明会取消哪些发布；发布记录本来就保留。为可恢复的删除再做一套状态，收益不够。
- **转交环境、多窗口同步操作**：前者已经可以用换负责人和授权完成；后者和「人在回路中」、不做批量自动操作平台的原则冲突。
- **执行节点资源上限**：浏览器闲置 3 分钟就会关闭，个人和小团队的用量下还用不上，等有实际需要再加。
- **指纹相关的一切**：同上。

**第三轮借鉴（2026-12-09）**：RoxyBrowser 有「账号巡检」和窗口详情。账号多了以后，最怕的是到了发布时间才发现登录早就失效，所以这一轮补上「提前知道账号还能不能用」和「一个账号的来龙去脉在一处看清」。

采用：

- **登录检查**：在后台打开平台的发布页，只看页面显示的是已登录、未登录还是平台验证，不填写、不发送任何内容，然后按结果更新账号状态：登录失效的转为未登录，遇到验证的转为需要验证并暂停队列，登录正常的恢复正常（验证造成的暂停一并解除）。有代理时先检测出口，出口变了会立刻提醒，不用等到下一次发布。可以从单个账号的菜单、详情面板或列表的批量栏发起，运营成员可以检查授权给他的账号。检查结束后浏览器如果原本没开就关掉，一次检查几十个账号也不会留下一堆浏览器。
- **发布前自动检查**：未来 2 小时内有定时发布的账号，如果 6 小时内没有登录或检查过，会自动检查一次，留出重新登录的时间。提前多久可以用 `THINGPRISM_LOGIN_CHECK_LEAD_HOURS` 调整，设为 0 关闭。
- **检查让路**：检查排在成员要打开的浏览器和到期的发布之后；还在排队的检查遇到成员要登录或接管时自动取消；排队 30 分钟还没轮到、或者开始 3 分钟还没回报的检查会被收回，不会一直占着账号。
- **账号详情面板**：点账号名称打开。集中显示状态和原因、下一步按钮、负责人和标签、最近登录和最近检查、浏览器环境（执行节点、代理、出口、语言时区、窗口）、最近 5 条发布，以及这个账号的动态（登录、检查、改动、出口变化、发布），按时间倒序、可以加载更多。面板写在链接里（`?account=`），可以直接发给同事。动态对管理员和被授权的成员开放，其余成员看不到。

没有采用：

- **定时巡检全部账号**：没有发布安排的账号不需要频繁打开平台页面，频繁访问本身也可能引起平台注意。只在有定时发布前检查，加上手动检查，已经覆盖「发布时发现登录失效」这个问题。
- **检查结果通知（IM）**：邮件通知已经有了（见「邮件与通知」），企业微信、钉钉、飞书等 IM 机器人等有实际需要再加。

**邮件与通知（2026-12-09）**：团队成员不会一直开着 ThingPrism，发布失败、账号掉登录要等到下次打开才知道。所以加上邮件：

- **管理员配置**：每个工作区在「设置 → 邮件服务」里填自己的 SMTP 服务器，内置常用邮箱的预设，提示授权码和端口的对应关系；不保存也能先发测试邮件，失败时显示服务器返回的原因。没配置就不发任何邮件，也不记录待发的通知。
- **邮件邀请**：邀请时填了邮箱就可以直接发邮件，链接仍然只显示一次；邀请列表显示邮件是否送达。邮件里的链接从「站点地址」开始，默认是管理员当前打开的地址。
- **重要通知**：发布失败或结果待确认、账号登录失效或需要验证、远端执行节点离线、有人通过邀请加入。管理员收到全部，账号负责人和发布任务的创建人收到自己的。一个人几分钟内的通知合成一封，一次失败一批不会刷屏。每个人可以在「设置 → 邮件通知」里关掉某一类。
- **不做**：营销邮件、每日日报、站内通知中心。工作台的「需要处理」已经是站内的汇总。

**第四轮借鉴（2026-12-09）**：RoxyBrowser 可以用表格批量导入窗口、把窗口列表导出。账号一多，一个个点「添加账号」很慢，换工作区或交接时也需要一份清单。

采用：

- **批量添加账号**：从表格复制几行粘贴进来，或选择 CSV 文件（UTF-8 或 Excel 在中文 Windows 上存的 GB18030 都可以）。列的顺序是平台、名称、平台 ID、标签、备注、代理、负责人、执行节点，只有平台和名称必填；第一行是标题时按标题认列，不认识的列忽略。添加前逐行预览结果，平台可以写中文名、简称或英文 ID，代理可以写名称或「主机:端口」，负责人写名字或邮箱。没写执行节点和代理的行用对话框里选的默认值。一次最多 200 个，新账号都是未登录状态，添加完可以一键筛出需要登录的账号。
- **重复的不添加**：同平台同名、或同平台同平台 ID 的账号已经存在，或者在这次粘贴里重复，都会跳过并说明，所以同一份表粘贴两次不会多出账号。
- **找不到的代理不放过**：表里写的代理、负责人或执行节点找不到时，这一行不添加并说明原因，而不是悄悄改成直连。本该走代理的账号直连登录，会把真实网络暴露给平台。
- **导出 CSV**：导出当前筛选出的账号，或在列表里勾选后从批量栏导出。前几列和批量添加的列一致，导出的文件可以直接导入另一个工作区；后面几列是状态、出口、最近登录和最近检查。文件带 UTF-8 BOM，Excel 打开不乱码；以 `=`、`+`、`-`、`@` 开头的内容会加上单引号，防止表格把它当公式执行。导出不包含登录信息、Cookie 和代理密码。

没有采用：

- **导入 Excel 文件（.xlsx）**：要引入解析库，而从 Excel 复制粘贴或另存为 CSV 已经能用。
- **导出代理**：代理密码加密保存、只显示提示，导出没有密码的代理清单用处不大，带密码导出又会让密码离开系统。
- **导入或导出登录状态（Cookie）**：登录状态只保存在执行节点上账号自己的浏览器资料里，在那个浏览器里登录，不随表格进出（见第 9 节「凭据」）。

### 角色（首版固定五种，不做自定义权限）

| 角色 | 能做什么 |
| --- | --- |
| Owner | 全部，含删除工作区、转让 |
| Admin | 成员、账号、环境、代理、Runner、模型配置 |
| Editor | 创作、素材、AI、平台稿。不能发布（「编辑提交、运营审批」的审批流留到之后） |
| Operator | Editor 的全部权限，加上在已授权账号上发布、登录和接管 |
| Viewer | 只读 |

### 草稿与修订

- **草稿头**（每个 Document 一份，可变）：自动保存写这里，带 `version` 做乐观锁，冲突时返回 409，并保留双方内容。
- **修订**（不可变）：在显式保存、关闭编辑器、采纳 AI 建议前后、派生平台稿、入队发布时自动打检查点，另外按时间节流（例如编辑中每 10 分钟）打一个。
- **IndexedDB**：只在断网或服务不可达时缓冲。重连后按基础版本校验，再写回草稿头。

---

## 4. 部署与进程

```text
            ┌──────────── 浏览器 / 桌面 WebView ────────────┐
            │  Vue SPA（同源静态文件，由 API 提供）           │
            └───────────────┬───────────────────────────────┘
                            │ HTTPS + SSE（状态推送）
  ┌─────────────────────────▼──────────────────────────┐
  │ api      FastAPI，无状态，团队模式可多副本         │
  │ worker   排期到期 → 就绪；维护模式；AI 后台任务    │  同一 Python 包、同一镜像
  │          用数据库租约保证同时只有一个在调度       │  不同启动命令
  └─────────────────────────┬──────────────────────────┘
                            │ 数据库：SQLite（个人）/ PostgreSQL（团队）
  ┌─────────────────────────▼──────────────────────────┐
  │ runner   持有 Environment 资料目录与 Chromium      │  可部署在服务器、
  │          领取 Job → 调用平台适配器 → 回报 Attempt  │  成员电脑或指定出口
  │          画面串流（WebSocket）供远程接管           │
  └────────────────────────────────────────────────────┘
```

- 启动命令：`thingprism api | worker | runner | all | migrate | import-legacy`。个人模式用 `all`。
- **队列放在数据库**，任务行上带 `lease_owner` 和 `lease_expires_at`。PostgreSQL 用 `FOR UPDATE SKIP LOCKED` 领取，SQLite 用单写事务。首版不引入 Redis 或 Celery。
- 状态推送用 **SSE**（任务、租约、草稿冲突）。WebSocket 只用于画面串流。
- Runner 协议从 M4 开始就定义清楚（注册、心跳、领取、回报、串流），个人模式在进程内走同一套接口。之后桌面端可以直接内嵌 Runner。
- **Docker 里扫码登录**：容器内的 Chromium 没有屏幕，依靠 CDP 画面串流加输入转发。旧版 AI 预览已经实现了点击、滚动、拖动和文字输入，可以复用这部分思路。

---

## 5. 技术栈（2026-12-08 查询的最新版本，最终以锁文件为准）

| 层 | 选型 | 版本 | 说明 |
| --- | --- | --- | --- |
| 前端框架 | Vue + Vue Router + Pinia | 3.5.47 / 5.6 / 4.1 | 与 thinglinks-edge 同代 |
| 服务端状态 | TanStack Vue Query | 5.108 | 缓存、重试、失效，代替手写刷新逻辑 |
| UI 组件 | **Naive UI** | 2.45 | 与 thinglinks-edge 一致，TS 友好，有数据表格和表单 |
| 编辑器 | **Tiptap**（`@tiptap/vue-3`） | 3.35 | 只用 MIT 开源扩展，**不用 Pro 扩展**。之后协同编辑走 Yjs |
| 语言与构建 | **TypeScript 5.9.3**、vue-tsc 3.4、Vite 8.4、Vitest | — | **不用 TS 7.0.2**（P5 实测不兼容） |
| API 类型 | openapi-typescript + openapi-fetch | 7.13 | 后端生成 OpenAPI，前端生成类型，CI 检查差异 |
| JS 工程 | pnpm workspace、ESLint flat config、Node 22/24 LTS | — | 与 thinglinks-edge 一致 |
| 后端 | Python **3.13**、uv、FastAPI、Pydantic、Uvicorn | 0.165 / 2.14 / 0.56 | uv 锁依赖，`src/` 布局 |
| 数据访问 | **SQLAlchemy 2.1 + Alembic 1.20** | — | SQLite（WAL）与 PostgreSQL 17+ 双目标，CI 两种都跑 |
| 浏览器自动化 | Playwright Python + Chromium | 1.65.3 | 驱动与浏览器成对锁定 |
| 安全 | argon2-cffi（密码）、cryptography（AES-GCM 信封加密） | — | 密钥来自 `THINGPRISM_SECRET_KEY` 或受保护的挂载文件 |
| 文档解析 | pypdf、python-docx | — | 替代 macOS PDFKit。**避免 AGPL 的 PyMuPDF** |
| 质量工具 | ruff、pyright（或 mypy）、pytest、**import-linter** | — | import-linter 约束模块边界（第 6 节） |
| AI | OpenAI 兼容 Chat Completions（流式） | — | 本地模型通过 Ollama 等兼容端点接入，不随包分发 |
| 交付 | Docker 多阶段构建、Docker Hub、amd64 + arm64 | — | 镜像以非 root 运行，数据放在 `/data` 卷 |
| 桌面（之后） | Tauri 2 | 2.13 | 内嵌 Runner + 个人模式 |

**数据库为什么双目标**：个人模式和以后的桌面版需要 SQLite 零配置，团队模式需要 PostgreSQL 的并发写和 `SKIP LOCKED`。SQLAlchemy 能屏蔽大部分差异，方言特有的代码只允许出现在队列领取这一处。如果更想省事，可以只支持 PostgreSQL，代价是个人部署也要多起一个数据库容器（见第 11 节决策 3）。

---

## 6. 仓库目录（调整版）

```text
thingprism/
├─ apps/
│  ├─ web/                          Vue 3 SPA
│  │  └─ src/
│  │     ├─ app/                    启动、路由、布局、鉴权守卫、工作区切换
│  │     ├─ features/               library  editor  media  research  ai  variants
│  │     │                          publishing  accounts  insights  team  settings
│  │     │   └─ <feature>/          pages/ components/ composables/ api.ts store.ts routes.ts
│  │     └─ shared/                 ui/ api/(generated/) lib/ i18n/
│  └─ desktop/                      Tauri 2（桌面阶段再建）
├─ server/                          Python（uv 项目，包名 thingprism）
│  ├─ pyproject.toml  uv.lock
│  ├─ src/thingprism/
│  │  ├─ cli.py                     api | worker | runner | all | migrate | import-legacy
│  │  ├─ app.py                     FastAPI 组装
│  │  ├─ core/                      配置、DB 会话、ID(UUIDv7)、错误、鉴权依赖、租户上下文、加密、事件
│  │  ├─ modules/<name>/            api.py  service.py  models.py  schemas.py  (repo.py)  (events.py)
│  │  ├─ runner/                    领取循环、租约心跳、环境启动、画面串流、熔断
│  │  ├─ integrations/
│  │  │  ├─ platforms/<douyin|kuaishou|xiaohongshu|xianyu>/
│  │  │  │                          adapter.py  selectors.py  capabilities.yaml
│  │  │  ├─ browser/                Playwright 会话、代理转发
│  │  │  ├─ llm/                    OpenAI 兼容客户端
│  │  │  └─ storage/                本地文件、S3（之后）
│  │  ├─ legacy/                    旧库只读导入器
│  │  └─ migrations/                Alembic
│  └─ tests/                        unit/  integration/（SQLite + PG）  adapters/
├─ contracts/                       openapi.json 快照、document.schema.json、
│                                   capabilities.schema.json、示例载荷
├─ e2e/                             Playwright(TS) 端到端用例 + fixtures/（匿名旧库、带图作品）
├─ tools/mock-platforms/            模拟四平台创作者中心（FastAPI），给适配器和 e2e 用
├─ deploy/
│  ├─ docker/Dockerfile             多阶段：web 构建 → Python 运行时 + Chromium
│  └─ compose/                      compose.yaml（个人）  compose.team.yaml  compose.dev.yaml
├─ scripts/                         版本同步、OpenAPI 生成、发版检查
├─ docs/                            四份基线文档 + 本评审；adr/  guides/
├─ .github/workflows/               ci.yml  image.yml  release.yml
├─ Makefile                         dev / check / test / test-pg / e2e / image
├─ package.json  pnpm-workspace.yaml
└─ AGENTS.md  CLAUDE.md  CONTRIBUTING.md  README.md  README.zh-CN.md  NOTICE
```

**相对原蓝图的改动**

- `services/studio/thingprism/` 改为 `server/src/thingprism/`。只有一个服务，少两层嵌套。`src` 布局能避免测试误导入仓库内的源码。
- 原顶层 `tests/` 拆开：后端测试放 `server/tests/`，组件测试跟随组件，跨端用例放 `e2e/`，模拟平台放 `tools/mock-platforms/`。
- `channels` 改名为 `accounts`，同时容纳环境、代理和 Runner。新增 `identity` 和 `audit` 模块。
- `docs/` 加 `adr/`，每个关键决策（例如本文的六项调整）写一篇短 ADR，方便开源贡献者理解来龙去脉。
- 增加 `AGENTS.md` / `CLAUDE.md`，与 thinglinks-edge 的做法一致。

**模块边界规则**（由 import-linter 在 CI 中强制）

1. 模块之间只能导入对方的 `service` 和 `schemas`，不能碰对方的 `models` 或表。
2. `integrations/` 不依赖 `modules/`：适配器只返回平台结果，状态由 publishing 决定。
3. `runner/` 只通过 Runner 协议与服务端交互，不直接写业务表。这样个人模式和远程 Runner 走同一条路径。

---

## 7. 本地 Docker 开发与验证

| 命令 | 做什么 |
| --- | --- |
| `make dev` | `compose.dev.yaml` 起 api（`--reload`，挂载源码）、web（Vite，代理 `/api`）、runner、mock-platforms。`--profile pg` 额外起 PostgreSQL |
| `make check` | ruff + pyright + import-linter + pytest（SQLite），eslint + vue-tsc + vitest，OpenAPI 差异检查 |
| `make test-pg` | 后端集成测试切到 PostgreSQL 容器 |
| `make e2e` | 构建正式镜像，`--profile test` 起全套，用 Playwright 跑创作闭环，以及发往模拟平台的提交次数断言 |
| `make image` | 构建单镜像。用 `deploy/compose/compose.yaml` 和 `/data` 卷验证个人部署、重建、升级迁移 |

模拟平台（`tools/mock-platforms`）记录每次「外部提交」。e2e 断言双击、错序回调、提交后断线、重启恢复等场景下的实际提交次数。这是 R2 到 R4 的主要验收手段，也让不持有真实平台账号的贡献者能跑完整流程。

---

## 8. 发布与维护（分两段）

**现在（服务端）**：

- 单一版本源（`VERSION` 文件，脚本同步到 `package.json` 和 `pyproject.toml`），Git tag `vX.Y.Z`。
- CI 构建多架构镜像推到 Docker Hub，发布说明列出镜像 digest、Python 与 Playwright 版本、Chromium 修订号和 schema 版本。
- Alembic 只向前迁移，迁移前自动备份（SQLite 用备份 API，PostgreSQL 给出 `pg_dump` 指引）。`/healthz` 返回产品版本、schema 版本和 Runner 状态。
- **保留维护模式**：暂停领取新任务，等待在途尝试结束，把结果未知的任务落为待核对，然后才允许迁移。成本低、价值高，直接沿用原方案。
- 诊断导出排除 Cookie、Token、密钥和用户文案。

**桌面阶段**：原 [更新与维护方案](release-maintenance.md) 中的 updater、签名、公证、换钥、兼容清单、Cockpit Tools 对照，届时再落地。

---

## 9. 风险与合规

- **平台条款**：只自动化用户自己的账号。遇到验证码和登录验证时交给人处理。README 写明使用边界。不提供采集和反检测能力。
- **许可证**：仓库 Apache-2.0。不带入 Flexy。Tiptap 只用开源扩展。避免 AGPL 依赖。字体和插画只用 OFL/CC0 等可再分发的资源。Chromium 在构建时由 Playwright 下载。
- **凭据**：模型 Key 和代理密码加密存库。Cookie 只在 Runner 磁盘上，建议加密卷。成员只能「使用」账号，不能导出凭据。
- **服务安全**：默认需要登录。Cookie 会话 + `SameSite=Lax` + CSRF Token。网页抓取、AI 链接读取等出站请求做 SSRF 防护（复用旧 `preview.py` 的公网地址校验思路）。

---

## 10. 确认后回写四份文档的改动

| 文档 | 改动 |
| --- | --- |
| product-blueprint | 定位、一级导航、对象表（新增账号 / 环境 / 代理 / Runner / 成员，Variant 并入 Document）、目录树（第 6 节）、分期与「首版不做」 |
| architecture | 运行形态（个人 / 团队）、进程角色与 Runner 协议、数据库双目标、技术栈与版本表（TS 5.9）、Docker 内远程接管 |
| claude-handoff | 任务顺序改为 M0–M5；验收从「四端」改为「Docker 个人 / 团队两种形态 + 模拟平台」；旧接口兼容改为 `import-legacy`；修正旧工作区路径（实际为 `workSpace01/多平台系统`） |
| release-maintenance | 拆成「服务端镜像发布（现在）」与「桌面发行（桌面阶段）」，后者保留现有内容 |

---

## 11. 需要维护者确认的决策

1. **首版交付形态**：Docker/Web 优先、桌面延后？（建议：是）
2. **团队化的时机**：数据模型从 M0 就带工作区和成员（建议：是），多人邀请与角色在 M4 上线？
3. **数据库**：SQLite + PostgreSQL 双目标（建议），还是只支持 PostgreSQL？
4. **UI 库**：Naive UI，与 thinglinks-edge 保持一致？（建议：是）
5. **研究模块**：首版去掉平台站内采集，只保留手动摘录和网页搜索？（建议：是）
