# ThingPrism 产品与仓库蓝图

**产品名** ThingPrism · 可自托管的 AI 内容运营工作台  
**仓库** [mqttsnet/thingprism](https://github.com/mqttsnet/thingprism) · Apache-2.0  
**交付形态** Docker 镜像（个人模式、团队模式两种部署）和桌面应用（Tauri，macOS、Windows、Linux）。桌面应用内置同一套服务端和前端，数据格式相同；M0 起提供未签名构建，签名和自动更新在首个桌面正式版前补齐。

本蓝图约定产品范围、领域对象和仓库目录。技术方案见[架构](architecture.md)，实施顺序见[开发交接](claude-handoff.md)，发版与升级见[更新与维护](release-maintenance.md)。各项取舍的依据见[方案评审](design-review.md)。旧「内容工作台」只作为行为、平台适配和数据导入的参考。

## 1. 用户在这里完成什么

ThingPrism 把一条内容的完整生命周期放在一处：**创作 → 平台稿 → 账号与环境 → 分发 → 复盘**。发布只是其中一环。

举个例子：创作者导入三张照片，记录做陶杯的过程。让 AI 改写选中的一段，在编辑器里调整顺序和配图。然后从同一份母稿派生一篇小红书图文和一段抖音视频脚本。小红书稿交给运营同事，用团队里已登录的账号、经指定代理发出；抖音脚本先导出，配上视频后再排期。创作阶段不需要任何平台账号。

| 一级入口 | 首个公开版本（1.0）要做什么 | 完成的依据 |
| --- | --- | --- |
| **创作** | 新建作品、继续编辑最近的作品；图文编辑器和 AI 侧栏 | 没有平台账号、模型或外网时，也能创建、保存、重开和导出作品 |
| **作品库** | 搜索、筛选、归档；作品详情展示母稿、修订历史、平台稿和关联任务 | 一篇作品的所有派生物和发布记录都能从这里找到 |
| **素材** | 上传、浏览、预览、复用；衍生素材（如裁切后的封面）；资料区保存链接、摘录和来源 | 一个素材可被多篇作品引用；改名或归档不破坏引用；摘录可离线查看并追溯来源 |
| **分发** | 从修订生成平台稿、按账号调整字段、预览、排期、跟踪回执、人工核对 | 改母稿不会改掉已排队或已提交的内容；结果未知的任务重启后只进入核对 |
| **账号与环境** | 平台账号、运行环境、代理、执行节点；登录与远程接管；风险熔断 | 每个账号在独立环境中运行，经绑定的代理出网；成员可以接管画面，但拿不到 Cookie |
| **复盘** | 按作品和账号查看派生稿、投递、回执和失败原因 | 同一作品发给两个账号，显示一篇作品、两条任务；没有可信来源的指标显示「未接入」 |
| **团队与设置** | 成员与角色、账号授权、模型配置、审计日志、诊断导出 | 未授权的成员看不到也用不了该账号；关键操作都有审计记录 |

编辑器内提供 AI 工具和平台稿切换，另保留独立的 AI 对话入口。工作区用于隔离团队或项目的数据；个人模式下只有一个默认工作区。

### 界面结构

侧边导航按内容的流转分组，分组下是具体页面（2026-12-09 的实现）：

| 分组 | 页面 |
| --- | --- |
| 工作台 | 一句话概括今天的状况；「需要处理」汇总发布失败、待确认结果、要登录或验证的账号、离线的执行节点和有问题的平台稿，每项一个处理按钮；接下来的发布按天分组；统计带近 7 天走势；开始使用清单 |
| 内容 | 作品、平台稿、AI 助手 |
| 素材库 | 素材、资料 |
| 分发 | 发布任务、排期日历 |
| 账号与环境 | 平台账号、执行节点、代理 |
| 复盘 | 复盘：按作品和账号看发布结果、失败原因和处理建议 |

上表的「创作」「作品库」合并为「内容」，新建作品从顶部的「新建」菜单进入。「团队与设置」放在侧边栏底部的「设置」里，分三组：个人（外观与账户、邮件通知）、工作区（成员、AI 模型、联网搜索、邮件服务、操作记录）、系统（关于与诊断）。成员只看到自己角色能打开的页面；分组里只剩一个页面时显示为普通入口。

除了导航，还有三个通用入口：「新建」菜单（作品、素材、网页链接、笔记、AI 对话、平台账号）、`Ctrl/⌘ K` 命令面板（跳转页面、执行操作、搜索作品、平台稿、素材、发布任务、资料和账号），以及工作台上按角色显示的待办清单（接入模型、写第一篇作品、添加平台账号等）。

新功能不改外壳：在自己的 `routes.ts` 里声明属于哪个分组或设置组，在 `dashboard.ts` 里提供工作台的「需要处理」条目、统计、待办和卡片，在 `commands.ts` 里提供新建项、命令和搜索。新分组在 `apps/web/src/app/navigation.ts` 里加一行。

### 首版明确不做

平台站内搜索与采集、浏览器指纹伪装或反检测、验证码自动处理、多窗口同步操作、图片生成、画布排版、随包分发本地模型、应用内自动更新、跨设备实时协同编辑、平台指标抓取。遇到平台的登录或验证时，一律交给人处理。

## 2. 领域对象

```text
Workspace ─┬─ Membership(User, Role) ── AccountGrant(成员 → 账号)
           ├─ Work ─┬─ Document(kind=master) ── Revision*（不可变，parent_id）
           │        └─ Document(kind=variant, platform) ── Revision*
           │                 └─ derived_from_revision_id → 母稿 Revision
           ├─ Asset ── Blob(sha256，不可变)        Source ── Excerpt
           ├─ Suggestion(目标修订, 选区, 改动, 状态)
           ├─ PlatformAccount ─1:1─ Environment ─0..1─ Proxy
           │                          └─ runner_id（资料目录所在的执行节点）
           ├─ Job ── PublicationSnapshot（冻结字段 + 素材 blob 哈希）
           │    └─ Attempt*（通道, 阶段, 回执, attempt_no）
           ├─ Lease(account_id) ── 持有者: job | login | takeover
           └─ AuditEvent（只追加）
```

| 对象 · 所属模块 | 生命周期和关系 |
| --- | --- |
| 作品 `Work` · content | 稳定的内容身份：工作区、类型、标题、当前母稿。创建作品无需账号。 |
| 文稿 `Document` · content | 作品下的一份可编辑文稿。`kind=master` 是母稿，`kind=variant` 是某个平台的平台稿，记录派生时引用的母稿修订。母稿更新后，平台稿显示「可对照更新」，由用户决定是否同步，人工修改不会被覆盖。 |
| 草稿头 · content | 每个 Document 一份，可变，带 `version` 乐观锁。自动保存写这里；另一窗口先保存时返回冲突，保留双方内容供对照。 |
| 修订 `Revision` · content | 结构化文档、格式版本、素材引用、作者来源和父修订。**已保存的修订不可变**，恢复历史会产生新修订。检查点时机：显式保存、关闭编辑器、采纳 AI 建议前后、派生平台稿、入队发布，以及编辑中按时间节流。 |
| 素材 `Asset` / `Blob` · media | Blob 按 sha256 寻址，内容不可变；Asset 是用户看到的素材，指向当前 Blob。替换文件会产生新 Blob，旧 Blob 在仍被修订或快照引用时保留。 |
| 资料 `Source` · research | 来源 URL、取得时间、摘录和用户选择的引用范围。 |
| 建议 `Suggestion` · ai | 目标修订、选区和建议内容。采纳走与手工编辑相同的保存接口；目标修订已过期时先对照，避免覆盖用户刚改的文字。 |
| 平台账号 `PlatformAccount` · accounts | 平台、平台侧标识、状态（未登录 / 正常 / 需验证 / 停用）、分组标签、负责人。 |
| 运行环境 `Environment` · accounts | 一个独立的 Chromium 资料目录和启动参数（语言、时区、视口），绑定代理和所在执行节点。默认与账号 1:1。 |
| 代理 `Proxy` · accounts | 类型、地址、加密的凭据、检测结果（出口 IP、归属地、延迟、时间）。绑定到环境后保持不变，每次启动前检测；出口变化时提示，可配置为阻止发布。 |
| 执行节点 `Runner` · accounts | 持有环境并执行浏览器操作的进程。可部署在服务器、成员电脑或指定网络出口，主动连接服务端。 |
| 租约 `Lease` · accounts | 同一账号同一时间只允许一个操作持有。登录中、待核对状态继续占用。 |
| 发布快照 `PublicationSnapshot` · publishing | 入队时从平台稿修订解析出的最终标题、正文、封面、素材顺序和账号覆盖字段，素材按 blob 哈希引用。队列只读快照。 |
| 任务与尝试 `Job` / `Attempt` · publishing | 一条任务是一次面向具体账号的投递意图；尝试记录通道、提交阶段、回执和核对结果。安全重试沿用同一快照；改文案再发必须显式创建新快照和新任务。 |
| 审计事件 `AuditEvent` · audit | 谁、何时、在哪个工作区、用哪个账号和代理、做了什么。只追加。 |

### 编辑格式

编辑器采用 Tiptap 的 Vue 3 集成，文档以带 `schemaVersion` 的 JSON 保存有序节点，自定义图片节点引用 `assetId`。只使用 MIT 开源扩展。服务端负责节点和属性校验。HTML 预览、Markdown/纯文本导出和平台正文都由已保存的文档派生。首版至少交付带图片的离线 HTML 包、Markdown 和纯文本导出。合并编辑器相关改动前，用中文输入法、带图复制粘贴、撤销和旧文档读回样本验证。[Vue 3 集成](https://tiptap.dev/docs/editor/getting-started/install/vue3) · [文档持久化](https://tiptap.dev/docs/editor/core-concepts/persistence)

### 必须写成测试的业务规则

以下规则继承自旧系统，并已经过验证。每条都在 `server/tests/` 中有对应用例。

| 规则 | 内容 |
| --- | --- |
| R1 账号互斥 | 发布、登录、人工接管都要先取得账号租约；登录中和待核对状态保持占用 |
| R2 请求去重 | 幂等键 + 内容签名；同键不同签名返回 409，同键同签名返回原结果 |
| R3 尝试号守卫 | 回调携带 `attempt_no`，与当前尝试不符时丢弃 |
| R4 未知结果不重发 | 进入提交阶段后中断，一律转为待核对，不自动重试、不换通道；重启时把执行中转为待核对 |
| R5 快照冻结 | 队列只读快照，素材按 blob 哈希读取 |
| R6 数据隔离 | 所有查询按工作区限定，账号操作按授权限定 |
| R7 引用保护 | 仍被修订或快照引用的 Blob 不回收 |

### 角色

首版固定五种角色，不做自定义权限。

| 角色 | 权限 |
| --- | --- |
| Owner | 全部，含删除工作区和转让 |
| Admin | 成员、账号、环境、代理、执行节点、模型配置 |
| Editor | 创作、素材、AI、平台稿；不能发布 |
| Operator | Editor 的全部权限，加上在已授权账号上发布、登录和接管 |
| Viewer | 只读 |

## 3. 仓库目录

单仓库。后端是一个模块化的 Python 包，同一镜像通过不同命令启动 API、调度和执行节点。目录随可运行的功能逐步建立。

```text
thingprism/
├─ apps/
│  ├─ web/                          Vue 3 + TypeScript + Vite 工作台
│  │  └─ src/
│  │     ├─ app/                    启动、路由、布局、鉴权守卫、工作区切换
│  │     ├─ features/<feature>/     library editor media research ai variants publishing
│  │     │                          accounts insights team settings
│  │     │                          （每个 feature：pages/ components/ composables/ api.ts store.ts routes.ts）
│  │     └─ shared/                 ui/ api/（generated/）lib/ i18n/
│  └─ desktop/                      Tauri 2 壳；sidecar/ 服务端冻结配置；splash/ 启动页；linux/ Docker 构建
├─ server/                          Python（uv 项目，包名 thingprism）
│  ├─ pyproject.toml  uv.lock
│  ├─ src/thingprism/
│  │  ├─ cli.py                     api | worker | runner | all | migrate | import-legacy
│  │  ├─ app.py                     FastAPI 组装
│  │  ├─ core/                      配置、数据库、ID、错误、鉴权依赖、工作区上下文、加密
│  │  ├─ modules/<module>/          api.py service.py models.py schemas.py
│  │  ├─ runner/                    领取、租约心跳、环境启动、画面串流、熔断
│  │  ├─ integrations/              platforms/<platform>/ browser/ llm/ storage/
│  │  └─ migrations/                Alembic
│  └─ tests/
├─ contracts/                       openapi.json 快照、文档格式与平台能力 schema、示例载荷
├─ e2e/                             端到端用例与匿名样本
├─ tools/mock-platforms/            模拟四平台创作者中心
├─ deploy/
│  ├─ docker/                       Dockerfile
│  └─ compose/                      compose.yaml（个人）compose.team.yaml compose.dev.yaml
├─ scripts/                         版本同步、OpenAPI 生成、发版检查
├─ docs/                            产品、架构、交接、维护、评审；adr/ guides/
├─ .github/workflows/
├─ Makefile  VERSION  package.json  pnpm-workspace.yaml
└─ AGENTS.md  CLAUDE.md  CONTRIBUTING.md  README.md  README.zh-CN.md
```

**文件放置示例。** 图片节点与中文输入交互放 `apps/web/src/features/editor/`；创建修订、采纳建议和冲突检查放 `server/src/thingprism/modules/content/`；生成 AI 建议放 `modules/ai/`，模型厂商调用放 `integrations/llm/`；小红书表单选择器放 `integrations/platforms/xiaohongshu/`；发布快照和结果未知的状态转换放 `modules/publishing/`；租约和代理检测放 `modules/accounts/`。Vue 组件测试跟随组件；两个窗口同时编辑、创建平台稿后排队这类跨边界行为放 `e2e/`。

| 后端模块 | 负责写什么 | 与其他模块如何协作 |
| --- | --- | --- |
| identity | 用户、会话、API Token | 为所有请求提供当前用户 |
| workspace | 工作区、成员与角色、邀请链接、偏好、旧 ID 映射 | 提供归属、角色检查（`require_role`）与配置 |
| content | 作品、文稿、草稿头、修订、冲突检查 | 编辑器、导入和已采纳的 AI 建议都从这里写入；为分发提供确定版本的内容 |
| media | Blob、素材、衍生素材、引用与回收 | 修订和快照通过 ID 和哈希引用 |
| research | 资料、摘录、可插拔网页搜索 | 资料显式引用到作品或 AI 上下文 |
| ai | 模型配置、对话、技能、建议 | 只返回候选内容；用户采纳后才写入 content |
| platforms | 平台目录：每个平台的字段、字数、图片和话题上限 | 平台稿检查和发布前检查都用它 |
| accounts | 平台账号、环境、代理、执行节点、租约、授权、登录与接管会话 | 为分发提供账号租用；凭据只经受控存储读写 |
| publishing | 快照、排期、任务、尝试、回执 | 结果状态由本模块决定 |
| dispatch | 执行节点协议的服务端：领取、回报、画面与输入转发；内置执行节点和超时清扫 | 把任务交给执行节点、把回报交给 publishing 和 accounts，本身不存业务状态 |
| insights | 只读统计 | 按作品、平台稿、任务关联，不修改原数据 |
| audit | 审计事件 | 各模块写入，只追加 |

**模块边界**（由 `server/tests/test_architecture.py` 在每次测试时检查）：模块之间只导入对方的 `service` 和 `schemas`；`integrations/` 不依赖 `modules/`；`runner/` 只通过执行节点协议与服务端交互，不直接写业务表。

## 4. 旧数据导入

旧数据通过 `thingprism import-legacy [旧数据目录] [--dry-run]` 导入（`modules/legacy/`），不保留旧 HTTP 接口路径。分页、媒体 Range 请求、请求去重这些行为语义在新接口中保留。

| 旧系统位置（只读） | 新仓库接收方及导入要求 |
| --- | --- |
| `content_studio/store.py` 的 accounts / assets / drafts | 分给 accounts / media / content。草稿导入为作品和初始修订（原因记为「从旧版导入」），保留素材顺序、封面、商品价格和视频；按平台的覆盖写进对应的平台稿。按单个账号、单个视频的覆盖没有对应的位置，不导入，报告里逐条说明。账号建成未登录状态并配好自己的环境；旧浏览器资料目录（含 Cookie）不导入，首次使用时在远程画面里重新登录。 |
| 同文件的 jobs / requests | 归 publishing。历史任务以旧任务**自己的最终字段**建立快照，保留时间、尝试次数、结果、待核对和人工确认，旧 ID 记在导入登记表 `legacy_imports` 里。旧任务没有记录来自哪篇草稿，保留为独立的发布记录，不按同名标题关联作品。排队和定时中的任务记为已取消并说明原因，不会入队。请求签名只用于旧接口去重，不导入。 |
| `content_studio/publishing/` | 页面细节拆入 `integrations/platforms/`，浏览器进程管理拆入 `integrations/browser/` 和 `runner/`。沿用四个平台已有的行为样本和测试。 |
| `content_studio/assistant/` | 暂不导入。对话、技能和模型配置（含明文 Key）留在旧目录，导入报告列出数量；管理员在「设置 → AI 模型」重新配置。 |
| `frontend/web/compose.js`、`library.js` | 发布表单的行为样本。新编辑器基于文档模型重写；账号差异、价格和发布选项归分发。 |

导入器用只读模式打开旧库，一条查询读出全部记录（同一个快照），不调用旧 `Store` 构造器（它会执行任务恢复和媒体清理），也不写旧目录。旧版还开着时提示先退出。导入过的记录登记在 `legacy_imports`，再次运行只补新增的。`server/tests/test_legacy.py` 在匿名的旧目录上预演一次、导入两次，核对映射稳定、行数和文件引用一致、没有额外入队、旧目录逐字节不变，并覆盖导入后删除账号再运行、素材缺失、不支持的格式、不认识的平台、跨账号覆盖和待核对的回执。

## 5. 分期与验收

每期都在本地 Docker 中演示和验收。验收用例记录在 `e2e/` 和 `docs/guides/`。

| 里程碑 | 内容 | 完成的依据 |
| --- | --- | --- |
| **M0 工程骨架** | monorepo、开发用 compose、CI、Alembic、OpenAPI 生成前端类型、首个管理员登录、工作区上下文、浏览器端到端测试、三端桌面未签名构建 | `make dev` 一条命令起全栈；`make check` 全绿；空库能迁移到最新 |
| **M1 创作闭环** | 作品库、图文编辑器、草稿头与修订、双窗口冲突、素材上传与引用保护、导出 | 带两张图的中文作品经历保存、关闭、重开、导出，顺序和图注一致；两个窗口改同一段能识别冲突；容器重建后数据完整 |
| **M2 AI 与资料** | OpenAI 兼容模型配置、大纲与初稿、选区改写、建议侧栏、资料摘录、对话与附件问答 | 生成期间改了底稿时先对照再采纳；模型不可用时能继续手工编辑；采纳后产生可追溯的修订 |
| **M3 平台稿** | 平台能力表、派生平台稿、AI 提议平台稿、封面裁切、按平台预览与导出 | 同一母稿出两份平台稿，只改其中一份；母稿更新后提示对照，不覆盖人工修改 |
| **M4 账号、环境与分发** | 成员与角色、账号、环境、代理、执行节点、租约、远程接管、快照、任务、排期、四平台适配器、模拟平台、审计 | 入队后改母稿，提交内容不变；双击、错序回调、提交后断线、重启后外部提交次数仍为 1；未授权成员无法使用账号 |
| **M5 复盘与 1.0** | 统计、回执与失败原因、旧数据导入、脱敏诊断导出、1.0 镜像发布 | 一篇作品两个账号显示一篇作品、两条任务；旧库导入两次结果一致 |

| 之后的方向 | 预留的扩展位置 | 何时值得做 |
| --- | --- | --- |
| 桌面正式发行 | 签名、公证、自动更新；桌面端只运行执行节点并连接团队服务端 | M4 执行节点协议稳定、准备公开发布桌面版时 |
| 官方发布 API 通道 | publishing 的通道选择、integrations/platforms | 应用和账号取得官方授权后 |
| 协同编辑 | Tiptap + Yjs，文稿与修订模型不变 | 出现多人同时编辑同一篇的需求后 |
| 审批流 | Editor 提交、Operator 审批 | 团队规模需要后 |
| 模板、品牌样式、画布排版 | editor 的节点与命令、media 衍生素材 | 图文编辑和导出稳定后 |
| AI 风格库、批量平台稿、图片生成 | ai 建议、模型适配器、media 导入 | 质量、成本和采纳率能测量后 |
| 播放、互动、转化指标 | insights 的指标来源与时间粒度 | 平台提供确切授权和数据后 |
| OIDC 登录、S3 存储 | identity、integrations/storage | 团队部署需要后 |
