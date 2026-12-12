# AI 助手：平台的 Agent 核心与 MCP 入口

**状态（2026-12-11）**：方案已由维护者确认，按第 8 节分期实现，每期一个或几个 PR 进 `dev`。

本文说明 AI 助手怎样从一个写作侧栏和一张任务表单，变成 ThingPrism 的核心入口：成员在对话里交代一件事，AI 调用工作台自己的能力完成；外部 AI 客户端通过 MCP 接进来，拿到的是同一套能力、同一套权限和确认规则。产品范围见[产品蓝图](product-blueprint.md)，现有 AI 任务与 MCP 的实现见[架构](architecture.md)「AI 任务」「MCP」，取舍依据见[方案评审](design-review.md)第 3 节「第五轮借鉴」。

本文是 [AI 中枢：平台级 AI 能力总体设计](ai-hub.md) 里「能力层、权限与确认、对外 MCP 服务」部分的详细设计。导航与命名、多智能体、技能、外部 MCP 连接、轨迹、钩子和对话的通用交互能力见总体设计，两份文档的分期已合并在总体设计第 16 节。

## 1. 现状

| 部分 | 在哪里 | 做什么 |
| --- | --- | --- |
| 写作助手 | `modules/ai`；编辑器侧栏、「内容 → AI 助手」页 | 模型配置、对话、流式回复、选区改写，结果是建议（Suggestion），采纳前后记 `ai_before`/`ai_accept` 修订 |
| AI 任务 | `modules/agent`；「AI 任务」分组 | 表单发起（目标、模板、确认方式、模型）。26 个工具集中在 `agent/tools.py`（约 1100 行），分查看、修改、发布三级；任务是数据库里的状态机（`agent_tasks`、`agent_steps`），`AgentRunner` 线程领取；发布级每次等成员确认；定时任务；7 个模板 |
| 工具调用 | `integrations/llm/tools.py` | OpenAI `tools` 和 Anthropic `tool_use`，非流式 |
| MCP | `modules/mcp` | 手写的无会话 JSON-RPC（Streamable HTTP，只回 JSON），协议 2025-06-18 / 2025-03-26 / 2024-11-05，只有 `tools` 和 `prompts`；个人访问令牌（`tpk_…`，只读 / 可修改 / 可发布）；拒绝外站 `Origin` |

## 2. 问题

1. **入口分散。** 写作对话、AI 任务、编辑器侧栏是三个地方。AI 任务要先填表单，不是「说一句话」；对话页又不能做写作以外的事。
2. **同一个工具两条执行路径。** 站内走 `service._run_step`（确认、熔断、发布配额），MCP 走 `service.call_tool`（不经确认）。可发布的令牌调用 `publish` 会直接入队，是否先问人全靠客户端自己。能力相同，安全语义不同。
3. **工具难扩展。** 所有工具在一个文件里；参数有 JSON Schema，结果没有（MCP 的 `structuredContent` 没有 `outputSchema`）；风险、角色、确认文案、MCP 注解分散在 `Tool` 字段和 `mcp/service.py` 的映射里。加一个能力要改好几处。
4. **能力覆盖窄。** 没有素材、带图的图文、账号的新增与导入、复盘数据写入、定时任务管理。「新建图文」只能写纯文字建议。
5. **MCP 落后于规范。** 现行规范是 2026-07-28（无状态核心，去掉了 `initialize` 和会话），之前还有 2025-11-25；现在的实现两个都不支持，也没有 `outputSchema`、resources、completion、elicitation；只认个人令牌，客户端「添加连接器」时无法按规范走浏览器授权。另外 2025-06-18 起规范已去掉批量请求，现在却对所有版本都接受。
6. **记录不分来源。** 操作记录里 AI 或 MCP 代做的事和本人在页面上做的一样，只有 AI 任务自己的步骤表知道。
7. **撤销只覆盖建议。** AI 新建的作品、平台稿、改的标签、暂停的账号都没有一键撤销。
8. **规模和体验。** 每次请求都带上全部工具；没有流式输出，对话要等整步完成才看到字。

## 3. 目标与原则

- **一个能力注册表、一条调用路径、多个入口。** 站内对话、定时任务、MCP（以后还可以是命令行或脚本接口）都只是入口，经同一个网关调用同一组能力。不写第二份实现。
- **发布必须由人在 ThingPrism 里确认。** 在平台上生效的动作，确认人必须是登录 ThingPrism 的成员，外部客户端不能替人点「同意」。这一条对 MCP 同样成立。
- **不越权。** 一次调用的有效权限按五层计算，每层只能收紧：角色的权限点 ∩ 工作区已开通的功能 ∩ 数据范围 ∩ 入口授权（令牌或 OAuth）∩ 工作区 AI 策略（第 6.1 节）。
- **可追溯、可撤销。** 每次调用记一条步骤；它引起的操作记录标明「经 AI 助手」或「经 MCP · 客户端名」。修改级能力声明撤销方式；发布级在开始前可以取消，发出后不能撤回，确认卡片上写明。
- **密钥不经过模型。** 能力的参数和结果里不出现 API Key、密码、Cookie、令牌、TOTP 密钥和恢复码。需要填写时，引导成员打开 ThingPrism 的设置页。
- **沿用现有规则。** AI 不直接改文稿，写成建议，采纳时记 `ai_before`/`ai_accept`；工作区范围的数据走 `require_role` 和账号授权；外呼只经 `integrations/`；密钥用 `SecretBox`；不做抓取、反检测和验证码处理（方案评审第 3、9 节）。

## 4. 架构

```text
 入口 ────────────────────────────────────────────────────────────────────────────────
  站内「AI 助手」对话        编辑器侧栏（写作）     定时任务          外部 MCP 客户端
  （页面 + 任意页 ⌘J 抽屉）  选区改写、提纲初稿     AgentSchedule     Claude / Cursor / …
        │ REST /agent/threads…     │ REST /ai/…           │ 调度线程          │ POST /mcp    
        ▼                          │                      ▼                  ▼
 ┌────────────────────────────┐    │       ┌─────────────────────────────────────────────┐
 │ 对话循环 agent/loop.py       │    │       │ MCP 适配层 modules/mcp                        │
 │ 模型 ↔ 工具调用、上下文压缩、  │    │       │ 协议协商、PAT / OAuth 2.1、tools·resources·   │
 │ 流式输出、状态机（可重启续跑）  │    │       │ prompts·completion、确认链接（URL elicitation）│
 └─────────────┬──────────────┘    │       └──────────────────────┬──────────────────────┘
               │ invoke(call)      │                              │ invoke(call)
               ▼                   │                              ▼
 ┌──────────────────────────────────────────────────────────────────────────────────────┐
 │ 调用网关 agent/gateway.py（唯一的执行路径）                                              │
 │  ① 找到能力  ② 有效权限：五层收紧（角色 ∩ 已开通功能 ∩ 数据范围 ∩ 入口授权 ∩ AI 策略）     │
 │  ③ 参数校验（Pydantic）  ④ 是否需要确认 → 步骤停在「等你确认」，确认人以自己的身份执行     │
 │  ⑤ 幂等键  ⑥ 预算与熔断  ⑦ 保存点内执行  ⑧ 记步骤 + 操作记录标来源  ⑨ 结构化结果 + 文本 + 链接 │
 └─────────────┬────────────────────────────────────────────────────────────────────────┘
               ▼
 ┌──────────────────────────────────────────────────────────────────────────────────────┐
 │ 能力注册表 agent/capabilities/（按领域分文件）                                           │
 │  content · media · variants · publishing · accounts · research · insights · agent ·  │
 │  system（查找能力）                                                                     │
 │  每个能力：名称、标题、说明、权限点（推出能力组和风险级）、参数与结果模型、确认文案、撤销方式  │
 └─────────────┬────────────────────────────────────────────────────────────────────────┘
               ▼ 只调用各模块的 service：与页面同一套角色、账号授权、操作记录
       modules/<模块>/service.py ──▶ integrations/（llm、web、official）──▶ 外部服务
```

- 能力注册表、网关和对话循环都在 `modules/agent` 里，它只通过其他模块的 `service` 和 `schemas` 做事，符合模块边界测试。`modules/mcp` 只通过 `agent.service` 拿能力和调用网关，自己不定义能力。
- **另一条路径：执行节点上的页面理解。** 网页发布适配器某一步找不到元素（如「找不到标题输入框」）时，可以请视觉模型只做两件事：定位这一个元素，说明为什么要交给人。它不是能力，不进注册表、不经网关，也不出现在 AI 中枢里，由发布适配器那边的方案定义（「AiToEarn 功能调研」会话提出），两边不各写一套。两边共同的约束：步骤顺序、最后那一下「发布」、要不要交给人，都由代码决定；模型不能点发布、同意协议、删除、关注、点赞等按钮，不处理验证码；只截表单区域并打码，只发给国内或自部署的视觉模型；模型由服务端经 `integrations/llm` 调用，执行节点不拿模型密钥。它可以复用模型层（总体设计第 11 节的能力档案和方言表），不复用对话、网关和轨迹。
- 写作侧栏保留现在的实现：它绑定编辑器的选区和位置映射，是专门的写作工具，结果本来就是建议。它可以把超出写作的要求「交给 AI 助手」，带上当前作品打开对话。
- 「内容 → AI 助手」这个写作对话页先并入一级分组「AI 中枢」（总体设计第 13 节），作为「写作对话」保留，旧对话都还在；对话支持流式和附件后，由「写作」智能体取代（总体设计第 12.7 节）。

## 5. 能力注册表与网关

### 5.1 一个能力的定义

能力是一个带元数据的函数，参数和结果都是 Pydantic 模型。注册表从这些元数据同时生成给模型的工具说明、MCP 的 `tools/list`、页面上的工具清单和确认卡片。

```python
@capability(
    name="create_variants",          # 稳定的英文名，MCP 和模型都用它；改名只能新增别名
    title="生成平台稿",                # 中文标题，界面和 MCP 的 title
    permission="variants.write",     # 权限点（第 6.1 节）；能力组和风险级都从它来
    risk=Risk.WRITE,                 # read / write / publish / admin，须与权限点的风险级一致
    summary=lambda t, a: f"为「{work_title(t, a.work_id)}」生成 {len(a.platforms)} 份平台稿",
    undo=undo_created_variants,      # 撤销方式；发布级为 None，确认卡片写「发出后不能撤回」
    examples=["为这篇作品生成小红书和抖音的平台稿"],
)
def create_variants(t: CallContext, a: CreateVariantsIn) -> CreateVariantsOut: ...
```

- **结果模型**给出 MCP 的 `outputSchema` 和 `structuredContent`；同一份结果转成文本给模型，并带上站内链接（`link`）和资源链接（`thingprism://…`）。
- **MCP 注解从风险级推出**：查看级 `readOnlyHint: true`、`idempotentHint: true`；修改级 `destructiveHint: false`（可撤销的改动；删除类为 true）；发布级 `destructiveHint: true`、`openWorldHint: true`；联网搜索、检查登录另标 `openWorldHint: true`。注解只是给客户端的提示，规范也说明不能当作强制，真正的约束是网关。
- **注册表自检**（单元测试）：每个能力都有中文标题、目录里存在的权限点、结果模型，风险级与权限点一致；需要确认的能力都有确认文案；名称不重复且符合 `^[a-z][a-z0-9_]{2,63}$`；参数和结果里没有名为 `api_key`、`password`、`cookie`、`token`、`secret` 的字段。
- 现有 26 个工具原样搬进注册表（名称不变，MCP 客户端不受影响），按领域拆成 `capabilities/content.py`、`publishing.py`、`accounts.py` 等文件。

### 5.2 网关：唯一的执行路径

`gateway.invoke(call)` 是站内对话、定时任务和 MCP 共用的入口，`call` 带上调用人、入口（`app` / `schedule` / `mcp`）、入口授权（令牌档位或 OAuth scope）、所属对话和幂等键。

| 步骤 | 做什么 |
| --- | --- |
| 找能力、算权限 | 能力不存在或权限不够时，返回「没有这个工具，或当前授权不能使用」，不泄露能力是否存在 |
| 校验参数 | Pydantic 校验，错误用中文写清楚哪个参数、为什么，模型可以据此修正 |
| 判断确认 | 发布级和管理级（批量添加账号、换代理等）永远要确认；修改级在「每个改动都问我」或工作区 AI 策略要求时要确认。要确认时这一步停在「等你确认」，不执行 |
| 执行 | 在保存点里调用能力；`via` 上下文变量标明来源，`audit.record` 自动带上；发布配额和连续出错熔断照旧 |
| 记录 | 每次调用都是一条 `agent_steps`：工具、参数、风险级、确认文案、谁批准、结果或错误、撤销信息 |

MCP 上会改动什么的调用（修改级、发布级，包括出错的）记成步骤，挂在一个「MCP · 客户端名」对话下（按令牌或授权、按天归组），所以成员在「AI 助手」里能看到外部 AI 替自己做了什么，确认也在同一处完成。查看级调用不记步骤（客户端常常反复查看，记下来只会淹没改动），令牌的「最近使用」时间照旧更新。

### 5.3 对话循环

- 现有任务状态机保留（排队、进行中、等你确认、完成、失败、已停止），重启后从停下的地方继续。界面上把「任务」改叫「对话」：每次发言就是一次追加要求，不再需要先填表单。
- **流式**：`integrations/llm/tools.py` 增加流式的工具调用（OpenAI 的 `tool_calls` 增量、Anthropic 的 `input_json_delta`），文字每 0.3 秒写一次库，和写作助手一样；前端先沿用轮询，之后换 SSE。
- **上下文**：较早的工具结果已经会截短；再加上超过阈值时把早期轮次总结成一段（总结也是一次模型调用，记在对话上），以及 Anthropic 的提示缓存（`cache_control` 放在系统提示和工具说明上）。
- **能力多了以后**：默认只给模型「常用能力组」加一个 `find_capabilities` 能力，模型需要时按关键词找到并加载其余能力，避免每次带上几十个工具的说明（做法同 Anthropic 的 tool search、GitHub MCP 的 dynamic toolsets）。
- **自研循环，不引入 Agent 框架**：现有循环约 1100 行，已经有数据库状态机、幂等、确认、熔断和中文错误。OpenAI Agents SDK、LangGraph、Pydantic AI 都评估过，它们的确认（human-in-the-loop）和持久化要么依赖自己的存储，要么要换掉现有的模型适配和错误处理，收益抵不上迁移和依赖的成本。借鉴它们的做法（见第 9 节），不引入运行时。

## 6. 权限、确认、记录与撤销

### 6.1 归类与权限：权限点、能力组、五层收紧

平台能力会越来越多，按「最低角色」一刀切不够用。权限按五层计算，每层只能收紧，不能放宽：

```text
 有效权限 = ① 成员角色的权限点      （角色 = 权限点集合；五个内置角色是预设）
          ∩ ② 工作区已开通的功能     （平台管理员按工作区开关 content / ai / accounts / publishing）
          ∩ ③ 数据范围              （账号授权；以后按标签、分组）
          ∩ ④ 入口授权              （个人令牌或 OAuth 的 scope；站内对话 = 成员本人）
          ∩ ⑤ 工作区 AI 策略         （管理员按角色设「AI / MCP 可以代做哪些权限点」，可对单个成员再收紧）
```

①②③ 是全平台的权限，页面也受它们约束，由「平台用户与权限」一轮定义（`docs/platform-users.md`，与 `modules/workspace/permissions.py` 同在那一轮的 PR 里）：`permissions_of(ctx)` = 角色预设 ∩ 已开通功能的域，路由用 `require_permission(key)`。④⑤ 只对 AI 和 MCP 生效，由本方案定义。实例级角色（`users.platform_role`：超级管理员、平台管理员、平台用户）只有 `platform.*` 权限，不带任何工作区权限。

- **权限点**：`<域>.<动作>`，全平台一份目录，每个带中文名和风险级。例：`content.read`、`content.write`、`variants.write`、`media.write`、`publishing.read`、`publishing.publish`、`publishing.manage`、`accounts.read`、`accounts.use`、`accounts.manage`、`insights.read`、`metrics.write`、`research.write`、`ai.use`、`ai.configure`、`agent.schedule`、`mcp.connect`、`workspace.members`、`workspace.settings`、`audit.read`；实例级用 `platform.*`。
- **一处声明，三处生效**：REST 路由声明它需要的权限点（`require_permission`），能力注册表的每个能力也声明一个权限点；页面、站内 AI、MCP 走同一个判断。架构测试强制每个路由和能力都声明、且在目录里；前端导航改用权限点代替 `minRole`。
- **能力组（toolset）= 权限点的域**：content、media、variants、publishing、accounts、research、insights、agent、workspace。新能力放进已有的域就自动归类；新领域加一个域。每个域属于一个工作区功能（content·variants·media·research → content；ai·agent·mcp → ai；accounts·channels → accounts；publishing·insights·metrics → publishing），所以没开通「分发」的工作区，AI 和 MCP 也看不到发布类能力；没开通「AI」的工作区，AI 助手和 MCP 整个关闭。MCP 客户端可以只要某几组（`/mcp?toolsets=content,publishing`），令牌和 OAuth 授权也可以限定到组；`tools/list` 只列有效权限内的能力。`platform.*`（实例级用户管理等）默认不对 AI 和 MCP 开放。
- **按角色、按成员管控 AI**：「设置 → AI 与 MCP 策略」是一张「角色 × 能力组」的表，每格选「可以 / 需确认 / 不可以」，默认值等于现在的行为（查看可以、修改可以、发布需确认）；成员详情里可以对某个人再收紧（例如某个运营不允许 MCP 发布）。发布级权限点无论怎么设都至少是「需确认」。
- **落地顺序**：平台用户与权限这一轮加工作区功能开通（`WorkspaceContext.features`，AI 工具带 `feature` 并按它过滤）和 `permissions.py`（每个权限点的 key、中文名、域、风险级；`FEATURE_OF_DOMAIN`、`ROLE_PERMISSIONS`、`permissions_of(ctx)`），下一个 PR 把路由和前端 `minRole` 换成权限点并加架构测试。AI 工具由本方案第 1 期换：能力注册表只声明权限点，功能和风险级都从目录推出，`Tool.feature` 随之去掉。

### 6.2 风险级与确认

风险级是权限点的属性，决定默认要不要确认。下表是默认值；第 6.1 节的 AI 策略只能让它更严。

| 风险级 | 例子 | 站内对话 | 定时任务 | MCP |
| --- | --- | --- | --- | --- |
| 查看 `read` | 工作区概况、作品、平台稿、账号、发布任务、复盘、资料、联网搜索 | 直接执行 | 直接执行 | 直接执行 |
| 修改 `write` | 新建作品、写成建议、生成平台稿、保存笔记、检查登录、暂停账号、标签 | 直接执行，可撤销；选「每个改动都问我」时先确认 | 直接执行 | 直接执行，可撤销 |
| 发布 `publish` | 发布、重试、取消、改时间 | **每次确认** | 停在等你确认，发邮件 | **每次在 ThingPrism 里确认** |
| 管理 `admin` | 批量添加账号、换代理或执行节点、账号授权 | 每次确认 | 不允许 | 每次在 ThingPrism 里确认 |
| 密钥 | 模型 API Key、代理密码、开发者应用密钥、Cookie | 不提供能力 | 不提供 | 不提供；需要时给出设置页链接 |

- 确认卡片写清楚要做什么、对谁、什么时候，能不能撤销。批准的一步以批准人的身份执行（现有规则）：批准人自己必须有这个权限点和账号授权。
- 发布级没有「以后不用问」。一次发布可以选多个账号，但每次发布都要人确认（方案评审第五轮）。
- 工作区 AI 策略还可以关掉 MCP。**发布配额只在 `publishing` 模块做一套**：每个账号每天的发布上限、两条之间的最短间隔、不发布的时段，对所有发布生效（页面、AI、MCP、定时任务都一样），在入队时检查。经 AI 或 MCP 的发布可以在同一套配额里按来源设更严的值；AI 策略页只引用和显示它，不另存一份。网关里只保留每个任务自己的预算（最多发布到 20 个账号）。

### 6.3 MCP 的确认

外部客户端可能是脚本，也可能在用户没看着的时候运行。所以 MCP 上的发布级和需要管理员的调用不在客户端里确认，而是在 ThingPrism 里：

1. 调用到达网关，记成一条「等你确认」的步骤，不执行。
2. 客户端声明支持 URL 模式的 elicitation 时，按 2026-07-28 的多轮请求（MRTR）返回 `resultType: "input_required"`：一个 URL 模式的输入请求，指向 ThingPrism 里这一步的确认页，外加加密的 `requestState`（见第 7.3 节）。不支持时，返回一个普通结果：`status: "waiting_approval"`、确认链接、步骤 ID 和资源链接，文字提示用户去 ThingPrism 确认。
3. 成员在 ThingPrism 登录后批准或拒绝（工作台「需要处理」和邮件也会提醒）。
4. 成员批准时，这一步立即以批准人的身份执行一次（MCP 的对话没有模型在跑，不经过任务线程），结果记在步骤上；拒绝则记下原因。客户端带着 `requestState` 重发同一个请求（或用只读能力 `get_approval` 查询）时，网关找到这一步：已执行就返回结果，已拒绝就返回拒绝原因，还在等就再次返回 `input_required`（或 `status: "waiting"`）。批准只能做一次，重发不会再执行一次。

表单模式的 elicitation 只用于补全参数（「发到哪个账号？」）和修改级的确认，不用于发布：服务端分不清表单是人点的还是客户端自动填的。规范也不允许用表单要密码、API Key 或令牌。确认页不带预先登录的凭据，打开的人必须已登录 ThingPrism，且是这一步的发起人或有权批准的成员（规范对 URL 模式的防钓鱼要求）。

### 6.4 记录

- `audit_events` 增加 `via`（如 `agent:<对话 ID>`、`mcp:<令牌或授权 ID>`、`schedule:<定时任务 ID>`）和 `via_label`（「AI 助手 · 对话标题」「MCP · Claude Desktop」）。网关执行能力时用 `core/invocation.py` 的 `acting_via(Via(kind, ref_id, label))` 设置上下文变量 `CURRENT_VIA`，`audit.record` 用 `current_via()` 读取，所以各模块的记录代码不用改。操作记录页显示「经 AI 助手」并能按来源筛选。
- 新增工作区操作：`agent.approved`、`agent.rejected`、`agent.undone`、`mcp.client_authorized`、`mcp.client_revoked`（OAuth 授权属于工作区，写 `audit_events`）。
- 实例级安全事件（登录、2FA、改密码、会话下线、超级管理员管理用户）在安全设计（`docs/security.md`，PR #31）的 `security_events` 表里。AI 和 MCP 不能执行这些动作，所以那张表没有 `via`。
- 诊断包照旧不含对话内容和参数，只统计步骤数量和结果。

### 6.5 撤销

| 能力 | 撤销方式 | 条件 |
| --- | --- | --- |
| 写成建议 `propose_text` | 丢弃建议；已采纳的用「撤销采纳」恢复 `ai_before` | 现有规则 |
| 新建作品 `create_work` | 归档作品 | 作品之后没有被人改过 |
| 生成平台稿 `create_variants` | 删除这些平台稿 | 平台稿没有新修订、没有发布任务 |
| 保存笔记 `save_note` | 删除笔记 | 笔记没有被引用 |
| 标签、暂停 | 恢复原来的标签和状态 | 之后没有被改过 |
| 检查登录 | 不需要撤销 | — |
| 发布、重试、改时间 | 开始前可以取消 | 已开始或已提交的不能撤回，确认卡片上写明 |

撤销本身也经过网关：它是一条新的步骤，记操作记录，条件不满足时说明原因，不强行覆盖人后来的改动。

## 7. MCP 入口

规范版本以 2026-12-11 的查询为准：现行是 **2026-07-28**，下一版计划在 2027-03-30，之后每半年一版，弃用的功能至少保留 12 个月。[规范](https://modelcontextprotocol.io/specification/2026-07-28) · [更新记录](https://modelcontextprotocol.io/specification/2026-07-28/changelog) · [路线图](https://modelcontextprotocol.io/development/roadmap)

### 7.1 协议与实现

- **新旧版本并存。** 2026-07-28 是无状态的：没有 `initialize` 和 `ping`，每个请求在 `_meta` 里带协议版本、客户端能力和客户端信息；服务端必须实现 `server/discover`；请求头 `MCP-Protocol-Version`、`Mcp-Method`、`Mcp-Name` 必须和请求体一致。大多数客户端还在用 2025-11-25 / 2025-06-18，所以同一个地址两种都接：请求体是 `initialize` 的按旧版本处理，带 `_meta` 的按新版本无状态处理（规范允许）。批量请求只对 2025-03-26 接受。
- **换用官方 Python SDK v2**（`mcp`，MIT，版本锁在 `<3`）。理由：规范每半年一版，而且 2026-07-28 是不兼容的大改；SDK 通过官方一致性测试，同时服务新旧版本，请求头校验、`server/discover`、MRTR、缓存提示都由它处理。手写的 JSON-RPC 只有 300 行，但要自己追每一版的变化。用法：只用 SDK 的底层服务（`list_tools` / `call_tool` 等回调），能力全部来自第 5 节的注册表，回调里用 `anyio.to_thread` 调网关；每次调用自己开数据库会话，**返回前提交**（和路由的 `DB` 规则一致，架构测试加一条）。SDK 自带的授权服务器不用（文档也不建议新项目用），只用它的令牌校验接口。允许的 Host 和 Origin 取 `THINGPRISM_PUBLIC_URL`，外站 `Origin` 仍然 403。
- **地址**：新增 `/mcp`（工作区在授权时选定、绑在令牌上），原来的 `/api/workspaces/{id}/mcp` 保留，两者是同一个服务。
- **tools/list 随授权变化**（规范允许）：只列有效权限内的能力（第 6.1 节五层），顺序固定，`cacheScope: "private"`。客户端可以用 `?toolsets=content,publishing` 或请求头 `X-MCP-Toolsets` 只要某几组（GitHub MCP 的做法）；`?readonly=1` 只给查看级。
- **结果**：`structuredContent` 按能力的结果模型，带 `outputSchema`；文字版给只读文字的客户端；作品、平台稿、发布任务等带 `resource_link`。参数错误和业务错误用 `isError: true` 返回中文原因，模型可以自己修正；未知工具和格式错误才是协议错误。
- **resources**：`thingprism://works/{id}`（当前修订的 Markdown）、`thingprism://variants/{id}`、`thingprism://jobs/{id}`、`thingprism://accounts/{id}`（不含任何凭据）、`thingprism://platforms`；资源模板和分页。读取同样经过网关和权限判断。
- **prompts**：7 个模板作为 prompts，带参数（作品、账号、日期范围），参数用 completion 补全作品标题和账号名。之后可以按 Skills over MCP 扩展（规范扩展，目前 Beta）。
- **不用的**：sampling、roots、logging 已被规范弃用；tasks 扩展还是 Beta 且 SDK 未实现，第 4 期再看；MCP Apps（在客户端里显示 ThingPrism 的确认卡片和预览）已稳定，列入「之后观察」。

### 7.2 授权：OAuth 2.1，个人令牌继续可用

ThingPrism 已经有用户、会话、CSRF 和工作区，所以自己做授权服务器（规范允许授权服务器和资源服务器在一起），不要求自托管用户另装身份服务。

| 端点 | 内容 |
| --- | --- |
| `/.well-known/oauth-protected-resource/mcp`（及根路径） | RFC 9728 受保护资源元数据：`resource` 是 `THINGPRISM_PUBLIC_URL` + `/mcp`，`authorization_servers` 指向自己，`scopes_supported` 最小集 |
| `/.well-known/oauth-authorization-server` | RFC 8414：`code_challenge_methods_supported: ["S256"]`、`client_id_metadata_document_supported: true`、`authorization_response_iss_parameter_supported: true`、`registration_endpoint` |
| `/oauth/authorize` | 未登录先跳 `/login?redirect=…`（两步登录不受影响）；同意页显示客户端名称和图标（标「未验证」）、回调地址的主机名、要的权限档位，让成员选工作区和能力组 |
| `/oauth/token` | 只支持授权码 + PKCE（S256）和续期；回调地址精确匹配；`resource` 必填并绑定为令牌受众；响应带 `iss`（RFC 9207） |
| `/oauth/register` | 动态注册（RFC 7591）：规范已弃用但至少保留 12 个月，很多客户端还要用，所以保留作后备 |
| `/oauth/revoke` | 撤销；「设置 → MCP 与令牌」里列出「已授权的应用」，成员和管理员都能撤销 |

- **客户端身份**：优先客户端元数据文档（CIMD，`client_id` 是一个 HTTPS 地址）。取这个文档只经 `integrations/web/fetch.py`（只连公网地址，防 SSRF）；校验文档里的 `client_id` 与地址一致、回调地址在列表里；只有 localhost 回调时在同意页提醒。
- **令牌**：访问令牌不透明、1 小时有效；续期令牌每次使用都轮换；都只存摘要（同 `tpk_` 和会话令牌）。授权记录 `mcp_grants`：成员、工作区、客户端、档位、能力组、最后使用时间。授权和撤销写工作区操作记录（`mcp.client_authorized` / `mcp.client_revoked`）。
- **scope**：保持最少，用风险级：`mcp:read`、`mcp:write`、`mcp:publish`、`mcp:admin`，逐级包含。能力组的选择记在授权上，不做成 scope。缺档位时返回 `403 insufficient_scope` 并带齐所需 scope，客户端可以升级授权。
- **同意页的安全**：需要有效会话；安全设计的「敏感操作重新验证」上线后归入它（10 分钟内验证过，否则 `403 reauth_required`，前端验证后重试）；页面禁止被嵌入（`frame-ancestors 'none'`）；提交带 CSRF。
- **个人令牌**：`Bearer tpk_…` 在同一地址继续可用，按前缀区分；三档映射到 `mcp:read` / `mcp:write` / `mcp:publish`，可以加限定能力组。所有 401 都带 `resource_metadata`，支持 OAuth 的客户端能自己发现授权流程。令牌永远不会转发给发布平台。
- **实现**：授权服务器自己写（约几百行），用 `core/security.py` 的摘要和 `core/crypto.py`；Authlib 不覆盖 RFC 8707、RFC 9728 和 CIMD，不为它引入依赖。以后可选「外部身份服务」模式（如 Keycloak），ThingPrism 只做资源服务器。

### 7.3 确认的实现细节

- `requestState` 用 `SecretBox` 加密（用途绑定 `mcp_request_state`），内容是调用人、授权 ID、步骤 ID、参数摘要和过期时间（30 分钟）。服务端只信解密后的内容：调用人、参数摘要对不上就拒绝；批准只能消费一次。
- 每个会改动什么的 MCP 调用都会在「MCP · 客户端名」对话里留一条步骤，所以确认页、工作台「需要处理」和邮件提醒都和站内 AI 共用。

## 8. 分期

每一期都能单独发布：数据迁移向前兼容，MCP 现有客户端和工具名不变。每期一个或几个 PR 进 `dev`，CI 五项全绿才合并。

| 期 | 内容 | 用户能感到的变化 | 完成的依据 |
| --- | --- | --- | --- |
| **第 0 期 方案** | 本文；`architecture.md`、`design-review.md` 的对应段落 | 无 | 维护者确认 |
| **第 1 期 一个注册表、一条路径** | 分两个 PR。**1a**：`agent/gateway.py`，站内任务、定时任务和 MCP 都改走网关；MCP 的发布级调用改为在 ThingPrism 里确认（第 6.3 节，先用 `waiting_approval` 加 `get_approval`，URL 模式的 MRTR 在第 3 期）；操作记录加 `via`、按来源筛选；注册表自检和站内与 MCP 能力一致的测试。**1b**（「平台用户与权限」和「半自动发布」合并后）：`agent/tools.py` 拆成 `agent/capabilities/`，每个能力声明权限点和结果模型，按域归入能力组，`Tool.feature` 和 `min_role` 由权限点推出 | 操作记录显示「经 AI 助手」「经 MCP」；MCP 发布要在 ThingPrism 里点确认 | 现有 `test_agent.py`、`test_mcp.py`、`zzzz-agent.spec.ts` 不改断言仍通过；新增注册表自检、站内与 MCP 能力一致、MCP 发布等确认三组测试 |
| **第 2 期 AI 助手成为核心入口** | 导航一级分组「AI 中枢」（总体设计第 13 节；对话的通用交互能力见总体设计第 12 节）；对话界面（工具卡片、确认卡片、站内链接）；任意页面 ⌘J 抽屉，自动带上当前作品、平台稿、账号或任务；流式输出；新能力：素材查看、带图的图文建议、定时任务管理、撤销修改级步骤 | 说一句「把这篇写成小红书图文，配素材库里的两张图，明早 9 点发主号」就能完成到确认那一步 | 新增 `e2e/tests/zzzzzzz-assistant.spec.ts`：用脚本化模型走完新建图文、生成平台稿、排期、确认、撤销；个人和团队模式都通过 |
| **第 3 期 MCP 跟上最新规范与分级管控** | 权限点目录合并后切换到目录；「设置 → AI 与 MCP 策略」（角色 × 能力组，成员可再收紧）；令牌和 OAuth 授权可限定能力组；MCP 按能力组提供工具（`?toolsets=`）；协议 2026-07-28 与旧版本并存（第 7.1 节，换用官方 Python SDK v2）；`outputSchema`、resources 和资源模板、带参数的 prompts 和 completion、分页、图标、缓存提示；MRTR 的 URL 模式确认；OAuth 2.1 授权（第 7.2 节）；工作区无关的 `/mcp` 地址；个人令牌继续可用 | 管理员能按角色和成员决定 AI 与 MCP 能代做什么；Claude、ChatGPT 等客户端「添加连接器」填一个地址，浏览器里登录、选工作区和能力组、同意，就能用 | 策略测试覆盖「角色 × 能力组 × 入口」的组合、成员收紧、发布级至少需确认；协议测试覆盖每个方法和版本协商；OAuth 测试覆盖发现、客户端注册、PKCE、资源绑定、续期、撤销和越权；e2e 用脚本客户端走完授权和一次调用；官方一致性测试套件（conformance）在 Docker 里跑并进 CI；用 MCP Inspector 和 Claude 各手动连一次并记录 |
| **第 4 期 规模与治理** | 能力组按需加载和 `find_capabilities`；上下文总结和提示缓存；经 AI 发布的配额按来源区分（配额本身在 `publishing`，见第 6.2 节）；需要管理员的能力（复用第 2 项的服务端导入）；表单模式 elicitation 补参数；长任务用 MCP tasks；离线评测集（脚本化模型的标准任务 + 可选的真实模型冒烟） | 工具变多后回答不变慢、不选错 | 评测集在 CI 里跑脚本化部分 |
| **之后观察** | A2A（子 agent 已移入总体设计第 3 期）、MCP Apps（在客户端里显示 ThingPrism 的界面）、在官方 MCP Registry 登记 | — | 规范稳定、有实际需要时再评估 |

**AI 能做到什么程度**：第 2 期结束时，凡是成员在页面上能做、且不涉及密钥的事，都可以在对话里交代：查看与统计、写作（写成建议）、平台稿、素材选择、排期发布（每次确认）、账号的检查、暂停和标签、资料与笔记、定时任务。做不到、也不打算做的：直接改文稿、替人登录平台或处理验证、在平台页面上自由操作（执行节点定位单个元素是另一条路径，见第 4 节）、抓取平台数据、生成图片、自动批准发布。

## 9. 借鉴与取舍

调研时间 2026-12-11。只借鉴做法，不复制代码；Apache-2.0 以外许可的项目（AGPL 等）只看文档。

| 来源 | 借鉴 | 没有采用 |
| --- | --- | --- |
| [Harness MCP 服务](https://developer.harness.io/docs/platform/harness-ai/connect-with-ai/harness-mcp-server/approvals-and-safety) | 能力组配置和只读模式；写操作用 elicitation 确认，客户端不支持时拒绝执行；返回密钥时只给元数据；AI 的权限是「用户权限 ∩ 声明的权限」 | 按风险阈值自动批准（发布级不允许自动批准）。它用十来个通用动词按资源类型分派来覆盖 139 种资源；ThingPrism 能力少，先按工作流做能力，查看类工具多起来后（第 4 期）再考虑合并成按资源类型的 `list` / `get` |
| [Anthropic：给 agent 写工具](https://www.anthropic.com/engineering/writing-tools-for-agents)、[高级工具用法](https://www.anthropic.com/engineering/advanced-tool-use) | 按工作流合并工具、按领域命名、返回名称而不只是 ID、可选的简略或详细结果、默认分页和截短、错误信息说清下一步怎么做；每个能力带示例（`examples`）；工具多时按需加载 | 依赖 Anthropic 专有的 tool search 和程序化调用：模型由管理员配置，多数是 OpenAI 兼容接口，所以自己做 `find_capabilities` |
| [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/human_in_the_loop/) | 每次调用可判断是否需要批准；暂停的运行可以保存、几天后继续，但批准人的身份要校验 | 引入 SDK 运行时：现有数据库状态机已经做到暂停和续跑 |
| [OpenAI Responses 的远程 MCP](https://developers.openai.com/api/docs/guides/tools-connectors-mcp) | `allowed_tools` 限定工具、默认需要批准 | — |
| [GitHub MCP 服务](https://github.com/github/github-mcp-server) | 用参数或请求头选能力组、只读模式；OAuth 和个人令牌并存 | 本地才有的动态能力组（远程服务用 `find_capabilities` 代替） |
| [Linear](https://linear.app/docs/mcp)、[Stripe](https://docs.stripe.com/mcp)、[Cloudflare](https://blog.cloudflare.com/mcp-v2/) | OAuth 给交互客户端，受限的密钥给无人值守的脚本；授权服务器支持 CIMD 和 `iss` | Stripe 停用全权限密钥的做法：ThingPrism 的个人令牌本来就分档、可设有效期 |
| [LangGraph 中断](https://docs.langchain.com/oss/python/langgraph/interrupts)、[Microsoft Agent Framework](https://learn.microsoft.com/en-us/agent-framework/agents/tools/tool-approval) | 中断加持久化检查点 | LangGraph 恢复时整个节点重跑，中断前的副作用会重复；ThingPrism 的步骤在批准前不执行任何副作用 |
| [A2A](https://www.linuxfoundation.org/press/a2a-protocol-surpasses-150-organizations-lands-in-major-cloud-platforms-and-sees-enterprise-production-use-in-first-year) | — | 用于 agent 之间协作；把平台能力开放给外部 AI，MCP 更合适。列入「之后观察」 |
| [Postiz](https://docs.postiz.com/mcp/introduction)、[TryPost](https://github.com/trypostit/trypost) | TryPost 的「agent 和人同规则、同限额、同审批」 | Postiz 的 MCP 发布工具可以直接发出，文档里没有审批步骤；把令牌放在 URL 里 |
| Pydantic AI、FastMCP 4（Apache-2.0） | 延迟工具调用（需要批准时暂停）的思路 | 作为运行时或 MCP 框架引入：前者要换掉现有循环；后者比官方 SDK 重，且我们只需要底层服务 |

**没能核实的**：Harness 文档页面无法直接打开，细节来自搜索摘录；各客户端对 2026-07-28 的支持程度（Claude 说明「正在推出」）。第 3 期开工前再查一次规范和 SDK 版本。
