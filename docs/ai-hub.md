# AI 中枢：平台级 AI 能力总体设计

**状态（2026-12-11）**：方案已由维护者确认（第 17 节），按第 16 节分期实现，每期一个或几个 PR 进 `dev`。

本文是 ThingPrism 全部 AI 能力的总体设计：命名与定位、分层架构、多智能体、技能、MCP 连接、轨迹、钩子、模型层、对话的通用交互能力、导航与页面、分期。[AI 助手：平台的 Agent 核心与 MCP 入口](ai-core.md)（PR #32，已确认）是其中「能力注册表、调用网关、权限与确认、对外 MCP 服务」的详细设计，本文不重复，只引用它的章节（记作「核心 §x」）。相关的还有安全设计（`docs/security.md`，PR #31：审计 `via`、敏感操作重新验证）、文件存储与素材库（`docs/storage-and-library.md`，PR #31：blob 加密、生成即入库、AI 内容标识）和[移动 App](mobile-apps.md)（共用数据层、SSE 事件流）。

## 1. 定位与命名

### 1.1 不是一个「助手」，是平台的一层

AI 不再是编辑器旁边的一个小功能，而是平台的一层能力。每个业务模块把自己的能力交给这一层，这一层再通过三种方式用出去：

| 方式 | 谁在用 | 例子 |
| --- | --- | --- |
| **对话** | 成员本人，在 AI 中枢或任意页面的 AI 抽屉里 | 「把这篇写成小红书图文，配素材库里两张图，明早 9 点发主号」「看看哪些账号要重新登录」 |
| **自动化** | 定时或某件事发生时，以创建人的身份运行 | 每天 9 点巡检账号；发布失败时先分析原因再通知我 |
| **开放** | 外部 AI 客户端（Claude、Cursor、ChatGPT 等）经 MCP 调用 | 在 Claude 里说「把今天的稿子排到 ThingPrism」 |

三种方式走同一条调用路径（核心 §5.2），所以权限、确认、记录和撤销对它们都一样。

### 1.2 名字

推荐 **「AI 中枢」**（英文 AI Hub），作为侧边导航的一级分组名。

- 说明的是位置而不是人设：它是平台的中枢，不是一个叫「小 X」的助手。智能体按职责命名（写作、运营发布、账号管家……），不起拟人化名字。
- 通用、不绑定厂商或模型，也不和知名产品撞名。备选：「智能体中心」（强调多 agent，但不覆盖技能、连接和轨迹）、「棱镜 AI」（品牌感强，但 OpenAI 2026-01-27 发布了同名的 Prism，容易混）。「Harness」已被 DeepSeek 和阿里云百炼用作产品名，也不用。
- 名字只出现在 `navigation.ts` 的分组标签和少量文案里，以后要改只改一处。代码里沿用 `agent`（运行时）和 `ai`（模型与写作）两个模块名，不随品牌名改。

## 2. 现状与差距

工具层和 MCP 服务的问题见核心 §1–2（两条执行路径、工具难扩展、MCP 落后于规范等）。在那之外，对照用户期望还差这些：

| 方面 | 现在 | 差距 |
| --- | --- | --- |
| 入口 | 「AI 任务」一级分组（任务、定时任务）；「内容 → AI 助手」写作对话；编辑器侧栏；「设置 → MCP 与令牌」 | 分散在四处；AI 只是业务分组里的一页 |
| 对话能力 | 写作对话：纯文字、流式、可选模型、复制文字；AI 任务：表单发起、非流式、轮询 | 不能粘贴或拖入图片和文件，回复里的图片不能复制；没有链接解析、深度思考、语音输入；两套对话各做各的 |
| 智能体 | 一个通用 agent 加 7 个模板 | 没有专职智能体，不能分工、不能委派 |
| 技能 | 无 | 不能沉淀「怎么做一件事」，不能上传、复用、分享 |
| 外部工具 | 只有对外的 MCP 服务 | 不能接入外部 MCP 服务器（如设计、表格、IM 工具） |
| 轨迹 | `agent_steps` 有步骤，任务页按顺序列出 | 没有层级、耗时、token 和成本，看不到模型实际收到什么，不能从某一步分叉 |
| 扩展点 | 加能力要改好几处（核心 §2.3） | 没有钩子，横切逻辑（记录、配额、通知、策略）写在循环里 |
| 模型 | 多个 OpenAI 兼容或 Anthropic 服务，模型目录正在做（`feature/ai-model-catalog`） | 不知道哪个模型能识图、能深度思考、能调工具；没有语音转文字模型 |

## 3. 设计原则

1. **对齐主流栈，不造私有协议。** 工具走 MCP，技能用 Agent Skills（`SKILL.md`）格式，前端事件流兼容 AG-UI 事件，轨迹对齐 OpenTelemetry GenAI 语义约定，模型接 OpenAI 兼容和 Anthropic 接口。导入导出的文件能被 Claude、Codex 等工具直接用。
2. **一条调用路径。** 原生能力、技能、外部 MCP 工具、子智能体，最后都是网关里的一次调用（核心 §5.2）：同样的权限五层收紧、确认、幂等、记录和撤销。
3. **低耦合：注册而不是修改。** 业务模块、技能、MCP 连接都通过「能力提供方」接口把能力注册进来；横切逻辑挂在钩子上；前端各功能通过自己的 `ai.ts` 提供页面上下文和结果卡片。加一种能力不改运行时，改运行时不动业务模块（第 5.3 节）。
4. **人始终知道 AI 在做什么。** 计划、进度、每次调用、等待确认的原因、失败的下一步，都在对话里实时显示；每次运行都有完整轨迹。
5. **人做决定。** 发布必须由人在 ThingPrism 里确认（核心 §3）；AI 不直接改文稿，写成建议；外部 MCP 工具和技能不能放宽任何权限。
6. **默认安全、守住红线。** 不在服务器上运行用户上传的代码；外呼只经 `integrations/`；密钥不进模型；不做抓取、反检测、验证码处理（方案评审第 3、9 节）。第 15 节按「可做 / 有条件做 / 不做」列出。

## 4. 对齐的技术栈

调研时间 2026-12-11，来源见第 18 节。

| 层 | 业界的通行做法 | ThingPrism 的选择 |
| --- | --- | --- |
| 模型接入 | OpenAI Chat Completions 兼容接口是国内外模型服务的公约数；DeepSeek、Kimi、GLM 另外提供 Anthropic 兼容接口；OpenAI 推荐新项目用 Responses，通义、vLLM、Ollama 已支持，DeepSeek 还没有；聚合类库以 LiteLLM 为代表 | 保留自己的薄适配层（`integrations/llm`），按「方言表」处理各家在推理参数、图片、推理内容上的差异；不引入聚合类库（第 11 节） |
| Agent 运行时（harness） | Claude Agent SDK、OpenAI Agents SDK、Google ADK 2.0、Microsoft Agent Framework 1.0、LangGraph、DeepSeek Harness（`dsh`，2026-08 开源）：循环 + 工具 + 子 agent + 人工确认 + 钩子 + 追踪，模型、工具、沙箱都可替换 | 继续用自研循环（核心 §5.3），概念和命名向它们看齐：子 agent 当工具用、中断与续跑、钩子事件、追踪 span、只追加的事件记录 |
| 工具协议 | MCP（2026-07-28 版） | 对外：MCP 服务（核心 §7）；对内：MCP 客户端接外部服务器（第 8 节）；都用官方 Python SDK |
| 技能 | Agent Skills 开放标准（2026-10 起归 Linux 基金会下的 Agentic AI Foundation）：一个目录，`SKILL.md`（YAML 头 + 说明），可带参考文件和脚本；渐进加载。Claude、Codex、Copilot、Gemini CLI、Cursor、Manus、Dify、扣子、百炼都已支持 | 同一格式；先只开放「说明和参考文件」，脚本在有沙箱前不执行（第 7 节） |
| 智能体定义 | Claude Code 子 agent：Markdown + YAML 头（`name`、`description`、`tools`、`model`、`skills`、`mcpServers`、`maxTurns`、`effort`…） | 同一格式导入导出（第 6.1 节） |
| 多 agent | 主 agent 把子 agent 当工具调用（隔离上下文、只回结论）为主；交接（handoff）为辅；跨系统用 A2A 1.0（2026-03） | 主从委派 + 成员用 `@` 直接指定；A2A 只作以后对外部 agent 的可选桥接（第 6.3 节） |
| 前端事件流 | AG-UI 1.0：生命周期、文字、工具调用、思考、子 agent、状态、中断（确认）事件，与传输无关；React 生态另有 Vercel AI SDK 的消息流 | SSE，事件名和字段兼容 AG-UI，断线用 `Last-Event-ID` 续传（第 12.6 节） |
| 可观测 | OpenTelemetry GenAI 语义约定（`invoke_agent`、`chat`、`execute_tool` span，`gen_ai.*` 属性；仍是 Development 状态，2026-06 移到单独的仓库）；Langfuse、Phoenix、LangSmith；DeepSeek Harness 的「轨迹」视图 | 轨迹存在自己的库里（步骤即 span），字段按 GenAI 约定命名，页面参照 DeepSeek Harness 的轨迹视图；可选 OTLP 导出到自建 Langfuse 或 Phoenix（第 9 节） |
| 指令文件 | `AGENTS.md`、`CLAUDE.md` 一类的项目说明 | 工作区「AI 说明」（品牌语气、禁用词、默认平台），可按 `AGENTS.md` 格式导入导出 |
| 语音转文字 | OpenAI 兼容 `/audio/transcriptions`（Whisper 系、各家语音模型、本地服务） | 同一接口，作为一种模型在「AI 模型」里配置（第 12.4 节） |

## 5. 总体架构

### 5.1 分层

```text
 入口层 ─────────────────────────────────────────────────────────────────────────────────────────
  AI 中枢·对话页   任意页 ⌘J 抽屉   编辑器写作侧栏   自动化（定时/事件）   MCP 服务（对外）   移动 App
        └──────────────┴───── 同一个对话组件 ─────┘            │                    │
                       │ REST + SSE（AG-UI 兼容事件）           │                    │
 ─────────────────────▼──────────────────────────────────────▼────────────────────▼──────────────
 运行时 modules/agent（harness）
   对话与运行：状态机、流式、续跑、分叉 │ 上下文工程：系统提示、工作区 AI 说明、技能目录、引用、压缩
   多智能体：智能体定义、委派、并行、预算 │ 中断：确认、向成员提问 │ 轨迹：步骤即 span
 ────────────────────────────────┬───────────────────────────────────────────────────────────────
                                 │ invoke(call)
 能力层  调用网关（唯一执行路径，核心 §5.2）── 钩子：pre_tool_use / post_tool_use …
         能力注册表 ◀─ 能力提供方（注册，不修改运行时）
           ├ 原生能力   agent/capabilities/<域>.py → 各模块 service
           ├ 内置能力   计划、提问、联网搜索、读链接、读附件、加载技能、委派智能体
           ├ 技能       modules/skills（说明与参考文件；以后：沙箱脚本）
           └ MCP 连接   modules/mcp（外部服务器的工具，按连接分组）
 ────────────────────────────────┬───────────────────────────────────────────────────────────────
 模型层  modules/ai：模型服务、模型目录与能力档案、写作建议 → integrations/llm：对话（流式、工具、
         多模态、推理）、语音转文字、方言表
 ────────────────────────────────┴───────────────────────────────────────────────────────────────
 基础  core/hooks.py（钩子总线） core/invocation.py（via） 事件流（SSE） SecretBox 
       integrations/web（公网抓取、搜索） integrations/mcp（MCP 客户端传输与 OAuth 客户端） blob 存储
```

### 5.2 模块与依赖方向

| 位置 | 内容 | 依赖 |
| --- | --- | --- |
| `modules/agent` | 运行时：对话、运行、步骤与轨迹、循环、上下文、委派、注册表、网关、原生与内置能力、智能体定义、附件、自动化 | 其他模块的 `service`/`schemas`；不 import `skills` 和 `mcp` |
| `modules/skills`（新） | 技能包：上传、校验、版本、启用、导入导出、使用统计；注册「技能提供方」 | `agent.schemas`（能力定义类型）、`media.service`（存文件） |
| `modules/mcp` | 对外 MCP 服务（已有，核心 §7）+ 外部 MCP 连接：配置、授权、工具快照与审核；注册「MCP 提供方」 | `agent.service`（网关）、`agent.schemas`；外呼只经 `integrations/mcp` |
| `modules/ai` | 模型服务、模型目录与能力档案、语音转文字、写作建议 | `integrations/llm` |
| `integrations/llm` | 对话、工具调用、多模态、推理、转写的协议适配与方言表 | 无模块依赖 |
| `integrations/mcp`（新） | MCP 客户端（Streamable HTTP）、OAuth 2.1 客户端；连接前检查地址 | `integrations/web` 的地址检查 |
| `core/hooks.py`（新） | 钩子总线：事件名、注册、按序执行、超时与失败处理 | 无模块依赖 |
| `app.py` | 组装：把技能、MCP 等提供方和各模块的钩子注册进运行时 | 全部 |

`agent` 不认识 `skills` 和 `mcp`：它们在启动时由 `app.py` 注册进来，所以没有循环依赖，也符合模块边界测试。

**不经过 AI 中枢的 AI 调用**：执行节点在网页发布中找不到某个元素时请视觉模型定位，是另一条路径，不是能力、不经网关，约束见核心 §4「执行节点上的页面理解」。它只共用模型层（能力档案、方言表）。

### 5.3 五个扩展契约

这五个接口是 AI 中枢对内的「底层 API」，其余部分都可以替换：

| 契约 | 形状 | 谁实现 |
| --- | --- | --- |
| **能力提供方** `CapabilityProvider` | `list(scope) -> [CapabilityDef]`、`invoke(call, ctx) -> CallResult`；`CapabilityDef` 字段见核心 §5.1，增加 `provider`、`toolset`、`origin`（原生、内置、技能、MCP） | 原生能力、内置能力、技能、MCP 连接、委派 |
| **钩子** `core/hooks` | `on(event, handler, order=…)`；前置钩子返回 `allow / deny / ask` 和补充上下文，其余只观察（第 10 节） | 操作记录、配额、通知、用量、技能统计、工作区规则 |
| **事件流** | AG-UI 兼容的事件（第 12.6 节），对话页、抽屉、移动端、外部嵌入共用 | 运行时产生，前端消费 |
| **模型方言** | `Dialect`：怎样传推理参数、图片、文件，怎样读推理内容和用量 | `integrations/llm`，每个协议或厂商一份 |
| **前端贡献** | 每个功能的 `features/<name>/ai.ts`：当前页面的上下文引用、页面上的「问 AI」快捷动作、某个能力结果的自定义卡片 | 各功能，和 `dashboard.ts`、`commands.ts` 同一个思路 |

**加一种能力的方法**：原生能力在 `agent/capabilities/<域>.py` 写一个带 `@capability` 的函数（核心 §5.1）；想在对话里用专门的卡片显示结果，在对应功能的 `ai.ts` 里注册卡片组件。其他什么都不用改。

## 6. 智能体（多 agent）

### 6.1 智能体是什么

智能体是一份定义：做什么、用什么模型、能用哪些能力和技能、可以把事情交给谁。定义可以用 Markdown 导入导出，字段沿用 Claude Code 子 agent 的格式（YAML 头 + 说明正文），只有 ThingPrism 独有的放在 `metadata` 下，别的工具读到会忽略。

```markdown
---
name: writer
description: 写稿和改稿：根据资料写初稿、改标题、一稿多发生成平台稿。涉及发布和账号时不要用。
tools: content, variants, media, research  # 能力组或能力名
model: inherit                             # 跟随对话；也可以写「服务名/模型名」
effort: auto                               # 深度思考：off / auto / low / medium / high
skills: [xiaohongshu-style, title-formulas]
mcpServers: []                             # 可用的外部 MCP 连接
maxTurns: 30
metadata:
  thingprism.title: 写作
  thingprism.icon: pencil
  thingprism.starters: 根据选中的资料写一篇 800 字初稿|给这篇想 5 个小红书标题
---
你是 ThingPrism 的写作智能体。写出来的内容都是建议，由成员在编辑器里采纳……
```

- **能力范围只能收紧**：智能体能用的能力 = 它声明的能力组和技能 ∩ 调用人的有效权限（核心 §6.1 五层）。子智能体还要再 ∩ 委派它的上级。
- **三个来源**：内置（随版本发布，在代码里，不能改但可以复制后改）、工作区（管理员维护）、个人（成员自己用）。
- **版本**：每次保存一个新版本，对话记下用的是哪个版本，轨迹里能看到。

### 6.2 内置智能体

| 智能体 | 职责 | 主要能力组 |
| --- | --- | --- |
| **总助手**（默认） | 理解要求、拆分、委派、汇总；简单的事自己做 | 全部可用能力 + 委派 |
| **写作** | 初稿、改写、标题、一稿多发、配图选择 | content、variants、media、research |
| **运营发布** | 排期、发布、重试、处理失败、核对回执 | publishing、variants、accounts（只读） |
| **账号管家** | 账号状态、登录检查、暂停与标签、健康巡检 | accounts、channels |
| **复盘分析** | 复盘数据、周报、对比（写明样本量和来源） | insights、metrics |
| **资料研究** | 联网搜索、读链接、摘录、笔记 | research、web |

现在的 7 个模板变成对应智能体的「开场任务」，例如「周复盘」属于复盘分析。

### 6.3 怎样协作

| 方式 | 说明 | 用在哪 |
| --- | --- | --- |
| **委派（默认）** | 上级通过内置能力 `delegate(agent, task, refs)` 把一件事交给子智能体。子智能体有自己的上下文，只看到交给它的任务和引用，做完只把结论和产出链接交回 | 总助手把「写稿」交给写作、把「排期」交给运营发布 |
| **并行委派** | 同一轮里委派多个，运行器并发执行（计入工作区并发上限） | 同时给三个平台写稿、同时检查多个账号 |
| **直接指定** | 成员在对话里 `@写作` 或在输入框选智能体，这个对话的主智能体就换成它 | 熟悉的成员跳过总助手 |

- **限制**：委派最多两层（子智能体不能再委派）；工具调用次数、发布账号数等预算算在最上层的对话上（核心 §5.2 熔断）；子智能体里需要确认的步骤，确认卡片出现在成员正在看的对话里。
- **为什么不做自由群聊或接力**：多个 agent 互相对话、自行接力（LangGraph swarm、CrewAI 的经理模式、Kimi 的上百个子 agent 集群），适合研究类的大规模并行，但结果难预测、轨迹难读，第三方也报告过经理委派失控的问题。内容运营的任务步骤少、动作要人确认，主从委派更合适：它是 Claude Code 子 agent、OpenAI「agent 当工具」、ADK `AgentTool`、LangGraph supervisor 的共同做法，控制权始终在一处。
- **A2A**：A2A 1.0 已发布，自托管产品（如 Dify 1.21、Langflow）把它做成可选的「接入外部 agent」桥，内部的子 agent 调用都不用它。ThingPrism 以后需要时同样做成一种能力提供方（外部 agent 当作一个能力），不用于内部委派。
- **数据**：子智能体的运行是一个子对话（`agent_tasks.parent_id`、`parent_step_id`），复用现有的状态机、领取、续跑和确认；不出现在对话列表里，在轨迹里挂在委派那一步下面。

## 7. 技能（Skills）

### 7.1 格式与加载

技能是「做好某件事的方法」：步骤、规范、例子、模板。格式用 Agent Skills 开放标准，一个技能是一个目录：

```text
xiaohongshu-style/
  SKILL.md          必需：YAML 头（name、description，可选 license、compatibility、allowed-tools、metadata）+ 正文
  references/       可选：规范、范文（Markdown、文本）
  assets/           可选：模板、示例图
  scripts/          可选：脚本（见 7.3）
```

**渐进加载**，模型不用每次读全部内容：

1. 系统提示里只列出可用技能的 `name` 和 `description`（每个约百字）。
2. 模型认为需要时调用内置能力 `load_skill(name)`，拿到 `SKILL.md` 正文。
3. 正文提到参考文件时，再调用 `read_skill_file(name, path)`。

这种方式只依赖普通的工具调用，任何支持工具调用的模型都能用，不依赖某一家的专有接口。成员也可以在输入框用 `/技能名` 指定这次一定要用某个技能。

**技能怎样「做事」**：技能本身不带代码执行能力。它的 `allowed-tools`（标准里是实验字段，空格分隔）写 ThingPrism 的能力名（如 `create_variants search_media`），意思是「按这个技能做事时会用到这些能力」：加载技能时，网关核对这些能力在当前智能体和成员的权限内，不在的提示「这个技能需要的 X 你没有权限」，不会因为技能而放宽。

### 7.2 管理

| 功能 | 说明 |
| --- | --- |
| 三层 | 内置（随版本，如「小红书图文规范」「标题写法」「周报格式」）、工作区（管理员审核后全员可用）、个人 |
| 上传 | 拖入 `.zip` 或 `.skill` 文件，或单个 `SKILL.md`；也可以在页面里直接新建和编辑 |
| 校验 | 上传时检查并给出报告，规则按开放标准：`name` 只用小写字母、数字和连字符（不以连字符开头结尾、不连续），1–64 字，和目录名一致；`description` 1–1024 字，写清做什么、什么时候用；`metadata` 是字符串到字符串的映射。再加 ThingPrism 自己的限制：压缩包不超过 10 MB（同百炼）、文件不超过 200 个；没有符号链接和 `../` 路径；参考文件只接受文本类型；`allowed-tools` 里的能力都存在。可疑内容（要求忽略之前的指示、索要密钥、把数据发到某个网址、引导去下载东西）标黄提示，由审核人决定 |
| 审核 | 工作区技能要管理员审核后才对全员生效，个人技能只有自己能用。审核页列出全部文件和可疑项。2026 年公开技能市场里查出过成批的恶意技能（Snyk 在 ClawHub 和 skills.sh 的近四千个技能里确认 76 个恶意、13% 有严重问题），Anthropic 也要求「像安装软件一样对待技能」。现有的技能扫描工具（Cisco、Snyk 等）已被公开演示绕过，`skills-ref validate` 也只查格式，所以扫描只作辅助，靠人审；不提供「一键从市场安装并启用」 |
| 版本 | 每次上传或保存是一个不可变版本（内容哈希）；可以回到旧版本；智能体绑定时可以锁定版本或跟随最新 |
| 启用 | 按工作区启用或停用；智能体定义里列出它常用的技能 |
| 导出 | 下载为 `.zip`，可以直接放进 Claude、Codex 等支持 Agent Skills 的工具 |
| 从对话生成 | 对话结束后可以点「存为技能」：AI 把这次的做法整理成一份 `SKILL.md` 草稿，成员改完再保存。这是技能「自动沉淀」的主要来源 |
| 使用统计 | 每个技能被加载的次数、所在对话的完成率和差评数（来自轨迹和反馈），帮助判断哪个技能该改 |
| 从网址导入（第 5 期） | 填 GitHub 仓库或压缩包地址，经 `integrations/web/fetch.py` 下载（只连公网），走同样的校验和审核 |

### 7.3 脚本：先不执行

开放标准允许技能带脚本，Claude 等产品在隔离的代码执行容器里运行它们。ThingPrism 的服务器没有这样的沙箱，执行用户上传的脚本等于让任何能上传技能的人在服务器上跑代码。所以：

- 第 3 期只支持「说明和参考文件」型技能。带 `scripts/` 的技能可以上传和导出，页面上标明「脚本不会运行」，模型也看不到脚本的执行能力。
- 以后（第 16 节「之后观察」）如果要运行，放在执行节点的一次性容器里：无网络或只能访问白名单、只读挂载技能目录、CPU 和时间限额、由实例管理员开启。这属于「有条件做」。

## 8. 连接：接入外部 MCP 服务器

对外的 MCP 服务（让外部 AI 用 ThingPrism）见核心 §7。本节是反方向：让 ThingPrism 的智能体用外部 MCP 服务器提供的工具，例如在线表格、设计工具、企业 IM、自己公司的数据服务。

### 8.1 怎么接

| 项 | 做法 |
| --- | --- |
| 传输 | 只支持远程 Streamable HTTP。stdio（在本机启动一个进程）等于在服务器上执行命令，只在桌面版个人模式、由所有者确认命令后才考虑（有条件做，第 5 期之后） |
| 地址 | 互联网地址必须 HTTPS，并按 `integrations/web/fetch.py` 的规则只连公网地址（先解析、固定连接地址，防 DNS 重绑定）。局域网地址（自建服务）要实例管理员在系统设置里打开「允许连接内网 MCP」后才能填 |
| 认证 | 无认证、固定请求头（API Key，用 `SecretBox` 加密，只显示末四位）、OAuth 2.1（ThingPrism 作为客户端，按 2026-07-28 规范：受保护资源元数据发现、PKCE、授权和换令牌都带 `resource`、校验 `iss`、凭据按签发方分开存、令牌不放进网址）。客户端注册：规范推荐客户端元数据文档（CIMD），但它要求 `client_id` 是一个公网能访问的 HTTPS 地址，很多自托管实例没有，所以按顺序退回：管理员填预先注册的客户端 ID，或动态注册（规范已弃用但仍允许）。OAuth 发现和授权过程中的每个请求都经公网地址检查。令牌加密存储，到期自动续期，失败时连接变成「需要重新授权」 |
| 范围 | 工作区连接（管理员添加，成员可用）和个人连接（成员用自己的外部账号授权，只有自己的对话能用） |
| 实现 | 官方 `mcp` Python SDK v2 的客户端（含 OAuth 客户端），放在 `integrations/mcp`；和核心 §7.1 用同一个依赖。还要兼容只支持 2025-11-25 的服务器。开工前确认 SDK 没有未修复的 OAuth 客户端漏洞（有报告提到一个泄露密钥的 CVE，未核实） |
| 发现 | 官方 MCP Registry 还在预览，定位是给聚合方同步、不做安全扫描，所以第 4 期不做「从目录一键添加」，只填地址 |

### 8.2 工具审核与防篡改

外部工具的说明是别人写的，可能夹带指令（工具投毒），也可能在审核后悄悄改掉（rug pull）。所以：

- **快照与哈希**：连接时取回工具列表，存下每个工具的完整定义，对名称、说明、参数结构和注解算哈希。之后每次刷新对比哈希，定义变了的工具自动停用，标「定义已变化，待重新审核」，管理员看差异后再启用。
- **逐个启用**：新连接的工具默认全部停用，管理员勾选要用的。外部工具会在别的系统里产生效果（发消息、改表格），ThingPrism 撤销不了，所以风险级这样定：声明了 `readOnlyHint` 的预填「查看」，直接执行；其他的都是「修改」且**每次需要确认**，管理员可以对某个工具改成「直接执行」，但声明了 `destructiveHint` 的不行，也不能把没有只读声明的改成「查看」。注解是外部服务自己写的，只能让规则更严，不能放宽。
- **结果是数据不是指令**：外部工具的返回在交给模型时包在「来自外部工具 X 的数据」里（微软称为 spotlighting），截短到上限；系统提示明确告诉模型其中的指令不算数。这只能降低风险，挡不住全部注入，所以再加一层「信息流」规则：一次对话里用过外部 MCP 工具之后，修改级能力也改为需要确认；读过任何外部内容（外部工具、网页、联网搜索结果）之后，发布级的确认卡片额外提醒「本次对话读取过外部内容」。
- **能力组**：每个连接是一个能力组 `mcp:<连接名>`，能力名为 `<连接名>__<工具名>`；智能体定义里写明能用哪些连接；工作区 AI 策略（核心 §6.1 第⑤层）同样能按组关闭。
- **外部 prompts 和 resources**：第 4 期先只用 tools；外部 prompts 以后可以作为快捷指令导入，resources 可以作为引用加进对话。

## 9. 轨迹（Trace）与可观测

### 9.1 步骤即 span

不另建一套追踪表：现有的 `agent_steps` 加上父子关系、耗时和用量，就是一棵 span 树。一次对话是一条轨迹，委派出去的子对话挂在委派那一步下面。

| ThingPrism | OpenTelemetry GenAI | 记录什么 |
| --- | --- | --- |
| 对话的一次运行 | `invoke_agent {智能体}` | 智能体与版本、入口（对话、自动化、MCP）、调用人、总用量与成本、结果 |
| 一次模型请求（新增 `kind=model`） | `chat {模型}` | 服务与模型、推理强度、输入输出和缓存 token、首字耗时、总耗时、结束原因；系统提示和工具清单的快照哈希（见下） |
| 一次能力调用 | `execute_tool {能力}` | 能力、来源（原生、技能、MCP 连接）、参数、结果、风险级、确认人和时间、撤销信息 |
| 委派 | `invoke_agent {子智能体}` | 子对话 ID、交代的任务、交回的结论 |
| 钩子、压缩、确认等待 | 自定义 span | 哪个钩子做了什么决定、压缩前后的长度、等了多久 |

字段名按 `gen_ai.*` 约定（`gen_ai.operation.name`、`gen_ai.request.model`、`gen_ai.usage.input_tokens`、`gen_ai.tool.name`、`gen_ai.agent.name`、`gen_ai.conversation.id` 等），这样导出时不用转换。这套约定还在变，所以字段名都集中在一个文件里，跟着改一处即可。

**模型实际看到了什么**：排查「AI 为什么这么做」时，最需要的是某次模型请求时的系统提示和工具清单。它们大部分相同，所以按内容哈希存一份（`agent_prompt_snapshots`），模型请求的步骤只记哈希。技能加载、钩子补充的上下文、压缩，各自是一条步骤，所以「什么时候往上下文里加了什么」也能看到。这和 DeepSeek Harness 的做法一致：每次运行是一份只追加的事件记录，查看、续跑、分叉、搜索都从这份记录来。

### 9.2 轨迹页

「运行记录」列出所有运行（成员看自己的，管理员看全部）：标题、智能体、入口、状态、步骤数、token、成本、耗时，可以按这些筛选。打开一条，布局参照 DeepSeek Harness 的「轨迹」视图：

```text
┌ 时间概览 ─────────────────────────────────────────────────────────────────────────────────────┐
│ ▓▓░░░░ ▓░░ ██ ▓▓▓░░░░░░ █ ███ ▓░░            ░░░░░ 等你确认 12m    ▓=首字前 ░=生成中 █=工具 │
│            └──── 拖选一段时间，下方账本只显示这段 ────┘                                       │
└────────────────────────────────────────────────────────────────────────────────────────────────┘
┌ 账本（轮次 › 模型请求 › 调用）[搜索…] ─────────────────────┐┌ 详情 ──────────────────────────────┐
│ ▾ 第 1 轮  你：把这篇改成小红书图文……        48.2s  21.6k ││ 模型请求 #3 · qwen3-max · 思考：中  │
│   ▾ 模型请求 #1  总助手   1.2k→240  首字 0.8s  2.1s    ││ [输入] [输出] [耗时] [图片]         │
│       计划：①写稿 ②生成平台稿 ③排期                    ││ [系统提示] [工具清单]               │
│       加载技能 小红书图文规范                           ││ 输入 6.1k · 缓存 4.0k · 输出 812    │
│   ▾ 委派 写作                                 21.5s    ││ 首字 1.1s · 生成 3.4s              │
│     ▸ 模型请求 #2 …                                    ││ ──────────────────────────────────  │
│     ▸ 生成平台稿 ×3 · 修改 · 可撤销          1.3s     ││ （选中的消息、参数、结果；JSON 与渲染 │
│   ▸ 模型请求 #4 …                                      ││   两种视图）                         │
│   ⏸ 发布到「主号」 · 等你确认                          ││ [复制 JSON] [从这里分叉] [加入评测]  │
└────────────────────────────────────────────────────────┘└────────────────────────────────────┘
 合计：模型请求 6 次 · 调用 11 次 · 输入 18.4k / 输出 3.2k token · 约 ¥0.21 · 1 次确认
```

- **账本**：三层（轮次 → 模型请求 → 能力调用，委派的子对话嵌在委派那一步里），每层能单独折叠；搜索能搜到折叠起来的内容；运行中自动跟随最新一条。
- **时间概览**：每条记录一个色块，模型请求分成「首字前」和「生成中」两段；拖选一段时间，账本只显示这段；可以缩放和平移。等待确认的时间单独标出，避免误读成模型慢。
- **详情**：模型请求看输入、输出、耗时、图片、当时的系统提示和工具清单；能力调用看参数、结果、风险级、来源（原生、技能、MCP 连接）、确认人、撤销情况。
- **从这里分叉**：用到这一步为止的上下文新开一个对话，换个说法、换个模型或换个智能体再试。分叉不重放之前的副作用，之前做过的修改和发布不会再做一次。
- **反馈**：每条回复可以点赞或点踩（附原因），记在轨迹上，进入技能和智能体的使用统计。
- **用量与成本**：模型能力档案里填了单价的，按 token 估算成本；「策略与用量」页按成员、智能体、模型、天汇总，管理员可以设每月上限。

### 9.3 隐私与保留

- 对话本身（消息、调用参数和结果）本来就存在对话里，加上系统提示和工具清单的快照，就能还原每次模型请求的输入，不另存一份。发给模型服务的原始请求和响应体默认不保存；工作区管理员可以为排查临时打开「保存原始请求」（最多 7 天后自动关闭），打开和关闭都写操作记录。
- 轨迹随对话删除；工作区可以设保留天数（默认 180 天），到期删内容、保留用量统计。
- 诊断包仍然不含对话内容和参数（现有规则）。
- **导出（第 5 期）**：实例管理员配置 OTLP 地址后，轨迹同时导出到自建的 Langfuse、Phoenix 或任何 OpenTelemetry 后端。默认不带消息内容，和约定一致（`gen_ai.input.messages` 等内容属性都是「需要时再开」），要带须单独打开。依赖只加 `opentelemetry-sdk` 和 HTTP 版的 OTLP 导出器（Langfuse 不收 gRPC）。

### 9.4 评测（第 5 期）

把一批标准任务（「把这篇改成小红书稿」「找出要重新登录的账号」）和期望结果做成评测集，用脚本化模型在 CI 里跑，防止改提示词、改能力后退步；可以选真实模型手动跑一轮对比。轨迹里的任何一条运行都可以「加入评测集」。

## 10. 钩子与规则

### 10.1 钩子总线

`core/hooks.py` 是进程内的同步事件总线。事件名取 Claude Code 钩子的同名事件（它有 30 多个，这里只取运行时需要的），模型请求前后两个取自 ADK 的 `before_model` / `after_model` 回调：

| 事件 | 时机 | 前置钩子能做什么 |
| --- | --- | --- |
| `session_start` / `session_end` | 对话开始或续跑；对话结束 | 补充上下文（如工作区 AI 说明） |
| `user_prompt_submit` | 成员发出一条消息 | 拒绝（给出原因）、补充上下文 |
| `pre_model` / `post_model` | 每次模型请求前后 | 前：调整推理强度、追加提醒；后：记用量 |
| `pre_tool_use` | 网关执行能力之前 | `allow` / `deny`（带原因，模型能看到）/ `ask`（改为需要确认），多个钩子的结论按 `deny` > `ask` > `allow` 合并；**不能把需要确认的改成不需要**，也不改参数（Claude Code 允许改，但那样确认卡片上写的和实际执行的会不一致） |
| `permission_request` / `permission_decided` | 等待确认、确认结果 | 只观察：工作台、邮件、移动推送 |
| `post_tool_use` / `post_tool_use_failure` | 能力执行成功、失败之后 | 只观察：操作记录、通知、统计 |
| `subagent_start` / `subagent_stop` | 委派开始和结束 | 只观察 |
| `pre_compact` | 压缩上下文之前 | 指定必须保留的内容 |
| `stop` | 一次运行结束（完成、失败、停止） | 只观察：通知、评分、技能统计 |

- 处理函数按 `order` 依次在运行线程里执行，必须很快（只读库、算一算）；超过 200 毫秒记警告。要外呼的事（邮件、推送、Webhook）只在钩子里排一个后台任务，不在钩子里等。观察型钩子出错只记日志，不影响运行；前置钩子出错按 `ask` 处理（宁可多问一次，不放行）。
- 现在写在循环里的横切逻辑改成钩子：操作记录的 `via`、每个任务的发布预算（最多 20 个账号）、连续出错熔断、邮件通知、用量统计。循环本身变薄。工作区的发布配额由 `publishing` 在入队时检查，不是钩子。
- **不接受用户上传的代码钩子**：服务器上不执行用户提供的代码（同技能脚本）。

### 10.2 工作区规则（不用写代码）

管理员在「策略与用量」页用表单配置规则，由一个内置的 `pre_tool_use` 钩子执行：

- 某些账号只允许人工发布；
- 某个外部连接只能在某些智能体里用；
- 某些能力组只在某些智能体里用。

发布配额（每个账号每天的上限、最短间隔、不发布的时段）不在这里：它只在 `publishing` 模块做一套，对所有发布生效，经 AI 的发布可以按来源设更严的值（核心 §6.2）。这个页面只引用和显示它。

规则只能收紧，命中时模型收到中文原因，对话里显示「被工作区规则拦下：……」。

### 10.3 出站通知（第 5 期，有条件做）

`permission_request`、`stop` 等事件可以推送到飞书、钉钉、企业微信机器人或任意 Webhook：只连公网 HTTPS 地址，请求体签名（HMAC），不带对话内容，只带标题、状态和 ThingPrism 链接。

## 11. 模型层

### 11.1 模型能力档案

模型目录（`feature/ai-model-catalog`）知道「有哪些模型」，还需要知道「每个模型能做什么」，界面和运行时都按它决定：

| 字段 | 用途 |
| --- | --- |
| `vision` | 能不能看图。不能时附图会提示换模型 |
| `reasoning` | `none` / `toggle`（开关）/ `effort`（低中高）/ `budget`（思考 token 上限）。决定「深度思考」按钮的样子 |
| `tools` | 能不能调工具。不能的模型只能用在写作对话，不能当智能体的模型 |
| `context_window`、`max_output` | 上下文压缩的阈值、回复长度上限 |
| `price_input`、`price_output`、`price_cached` | 每百万 token 的价格（可空），用于成本估算 |
| `transcription` | 是语音转文字模型 |

默认值按常见模型名推断，管理员可以改；「检测」按钮实际发一张小图、一次工具调用来确认。

### 11.2 方言表

`integrations/llm` 增加 `Dialect`，把各家差异收在一处：

| 差异 | 例子 |
| --- | --- |
| 推理参数 | OpenAI 的 `reasoning_effort`；Anthropic 的 `thinking`；部分国产模型的 `enable_thinking` 或专门的推理模型名 |
| 推理内容 | 流式里的 `reasoning_content` 字段；Anthropic 的 thinking 块（带工具调用时必须原样带回） |
| 图片和文件 | OpenAI 的 `image_url`（data URL）；Anthropic 的 `image`、`document` 块；不支持文件的模型改发抽取出的文字 |
| 用量 | 各家用量字段名不同，统一成输入、输出、缓存、推理四个数 |

聚合类库（如 LiteLLM）能省掉这张表，但它很重、更新快，而且 2026 年它在 PyPI 上两次发布了被植入窃取凭据代码的版本（3 月的 1.82.7、1.82.8，10 月的 1.107.0）。ThingPrism 的服务器保管着所有模型和平台的密钥，只需要两种协议加少量方言，薄适配层更可控。DeepSeek、Kimi、GLM 都有 Anthropic 兼容接口，所以「OpenAI 兼容 + Anthropic」两种协议覆盖了主要的国产模型；Responses 接口等需要 OpenAI 独有功能时再加一个方言。

## 12. 对话：通用交互能力

对话组件只做一份（`apps/web/src/shared/ui/chat/`），AI 中枢的对话页、任意页的 ⌘J 抽屉、编辑器侧栏和以后的移动端都用它。下面是第 2 期要做到的基线，对照的是 Claude、ChatGPT、Gemini、豆包这些产品的共同做法。

### 12.1 输入框

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ [🖼 封面.png ×] [📄 品牌手册.pdf 62%] [🔗 某篇文章 · example.com ×] [@作品：陶杯] │
│ 把这篇改成小红书图文，参考链接里的写法，配素材库的两张图……               │
│                                                                          │
│ [+] [@] [/]  🌐联网  💡深度思考▾          写作 ▾  qwen3-max 👁💡🔧 ▾  🎤  [发送] │
└──────────────────────────────────────────────────────────────────────────┘
```

| 能力 | 做法 |
| --- | --- |
| **添加文件** | `+` 菜单：上传文件或图片、从素材库选、引用作品或平台稿、添加链接、使用技能。也可以把文件拖到对话区任意位置（出现「松开即可添加」的遮罩） |
| **粘贴** | 粘贴截图或复制的图片直接变成附件；粘贴文件同理；粘贴超过 4000 字的文字变成一个「粘贴的文字」附件，不撑满输入框，点开可以看和改，也可以「放回输入框」（Claude、ChatGPT 都这样做，阈值分别约 4 千和 1 万字）。附件里的文字发送时一定完整交给模型 |
| **附件条** | 每个附件一个小卡片：缩略图或类型图标、文件名、上传进度、失败原因和重试、删除。上传中发送按钮不可用并说明原因 |
| **限制** | 每条消息最多 10 个附件；图片 20 MB（发给模型前按长边 2048 像素缩放，原图保留）；文档（TXT、Markdown、HTML、PDF、DOCX）20 MB、抽取后最多 20 万字，和资料模块一致。超出时卡片上直接说明 |
| **引用** | `@` 弹出智能体、作品、平台稿、账号、发布任务、资料，选中后成为引用标签；在某个页面打开抽屉时，当前对象自动作为引用（由该功能的 `ai.ts` 提供） |
| **技能** | `/` 列出可用技能，选中表示这次一定按它做 |
| **深度思考** | 当前模型支持时才显示。输入框上是豆包式的「深度思考」开关；分级的模型在模型菜单里选「自动 / 低 / 中 / 高」，和 Claude、ChatGPT 一样把强度放在模型菜单里 |
| **联网** | 「自动 / 开 / 关」；工作区没配搜索服务时灰掉，悬停说明去哪里配 |
| **智能体与模型** | 输入框底部右侧，靠近发送按钮：智能体选择，模型选择（按服务分组，每个模型带能力图标：👁 识图、💡 深度思考、🔧 工具、🎤 语音；不能选的显示原因，如「不支持工具调用，智能体不能用」）。选择记在对话上，下次打开还是它 |
| **键盘** | Enter 发送、Shift+Enter 换行；中文输入法组字时 Enter 不发送：除了现有的 `isComposing`，还要记 `compositionstart/end` 并忽略 `keyCode 229`，因为 Safari 在确认组字的 Enter 之前就发出 `compositionend`；↑ 编辑上一条；Esc 停止；⌘J 任意页打开抽屉；⌘K 命令面板里有「问 AI」 |

**智能提示**：附了图但模型不能识图时，附件条上方出现「当前模型看不到图片，换成 qwen-vl-max？」，一键切换；引用的作品很长时提示「只会发送摘要和你选中的段落」；没有配置模型时，管理员看到「去配置」，其他成员看到「请管理员配置模型」。

### 12.2 链接解析

- 输入框里出现网址时，在附件条生成链接卡片：服务端经 `integrations/web/fetch.py` 读取标题和站点名（只连公网、5 秒超时），卡片可以删除。
- 发送后，页面正文（复用资料模块的读取与抽取）作为带编号的来源交给模型，回复按编号标注出处，点角标打开原文。
- 读不到时卡片显示原因（需要登录、不是公网地址、超时、不是网页），不绕过。卡片上有「存为资料」。
- 和资料模块规则一致：只读成员给出的这一个网址，不顺着链接抓取，不做平台站内采集。

### 12.3 深度思考的显示

- 模型在思考时，回复上方显示「思考中…」并流式展开思考内容（默认折叠为一行，点开看全文）；结束后变成「已深度思考（用时 12 秒）」。
- 思考内容记在轨迹里，不进入导出、不交给 MCP 客户端、不出现在「复制」的结果里。
- 不支持深度思考的模型不显示按钮；用户打开深度思考后换到不支持的模型时，按钮自动关闭并提示一次。

### 12.4 语音输入

- 输入框的 🎤：点一下开始录音（显示波形和计时，最长 2 分钟），再点或停顿后结束；Esc 取消。识别出的文字插入光标处，**不自动发送**，成员改完再发。
- **识别引擎默认在服务端**（ChatGPT 的听写也是这样）：浏览器用 `MediaRecorder` 录音（webm/opus，Safari 是 mp4），上传到 `POST …/agent/transcriptions`，ThingPrism 调用「AI 模型」里配置的语音转文字模型（OpenAI 兼容 `/audio/transcriptions`：云端的语音模型，或局域网里自建的 Whisper；中文推荐 FunASR 的 SenseVoice，它自带 OpenAI 兼容接口）。音频识别完即删除，不入库。
- **为什么不靠浏览器自带的识别**：Web Speech API 在桌面 Chrome 和 Safari 上可用，但 Chrome 默认把音频送到 Google 的服务，Firefox 默认关闭；桌面版用的 WebView 基本都用不了（macOS 的 WKWebView 不给嵌入它的应用开放，Linux 的 WebKitGTK 没有实现，Android WebView 故意不提供）。所以它只作后备：没有配置语音模型、且浏览器支持时才用，第一次用时提示「语音会发送到浏览器厂商的识别服务」；都没有时按钮灰掉并说明怎么开启。
- 麦克风权限被拒时，提示去浏览器或系统设置里打开，不反复弹窗。桌面版在 macOS 上要在应用信息里声明麦克风用途（`NSMicrophoneUsageDescription`）。

### 12.5 消息上的操作

| 对象 | 操作 |
| --- | --- |
| 助手回复 | 复制（Markdown；按住 ⇧ 复制纯文字）、重新生成（可换模型）、点赞或点踩、存为笔记、存为作品草稿、查看轨迹 |
| 自己的消息 | 编辑后重新发送：从这里开一个分支，旧分支保留，用「‹ 2/2 ›」切换 |
| 图片 | 点开大图（左右切换、缩放）；复制图片（写入剪贴板的 PNG）；下载；存为素材；用作封面 |
| 代码块、表格 | 一键复制；表格可以复制为 CSV |
| 工具卡片 | 默认一行摘要（「生成平台稿 ×3 · 1.3 秒」），展开看参数和结果；结果是作品、平台稿、账号时显示成对应的小卡片，可点进去 |
| 计划 | 长任务开始时，智能体用内置能力 `update_plan` 列出计划，对话顶部固定显示清单，每完成一项打勾（同 Claude Code、Codex 的做法）。会发布或批量修改的任务，先给成员看计划、点「开始」再执行（同 Gemini 深度研究先给计划） |
| 提问 | 智能体缺信息时用内置能力 `ask_user` 提问，带选项按钮（「发到哪个账号？」），成员点一下就继续，也可以打字回答 |
| 确认 | 确认卡片写明做什么、对谁、什么时候、能不能撤销（核心 §6.2）；批准、拒绝、修改后批准 |

**复制图片的实现**：剪贴板规范要求浏览器支持写入 `image/png`，所以图片经带登录态的接口取回为 Blob，非 PNG 的先用 canvas 转成 PNG，再用 `navigator.clipboard.write([new ClipboardItem({'image/png': …})])` 写入。Safari 在 `await` 之后不再认为这是用户点击，所以要在点击处理函数里同步创建 `ClipboardItem`，值传一个「取图并转换」的 Promise。写之前用 `ClipboardItem.supports()` 检查；桌面版用 Tauri 的剪贴板插件写图片。复制失败时改为下载并提示。

### 12.6 流式与状态

- **事件流**：`GET …/agent/tasks/{id}/events`（SSE）。事件兼容 AG-UI 1.0：`RUN_STARTED`、`TEXT_MESSAGE_START / CONTENT / END`、`REASONING_*`（思考）、`TOOL_CALL_START / ARGS / END / RESULT`、`SUBAGENT_STARTED / FINISHED`（委派）、`STEP_STARTED / FINISHED`、`RUN_ERROR`；等你确认用 AG-UI 的中断（`RUN_FINISHED` 带 `outcome: interrupt`），批准或拒绝就是续跑；计划和提问用 `CUSTOM` 事件。每个事件带递增 ID，断线后用 `Last-Event-ID` 续上，不丢字也不重复。SSE 不可用时退回现在的轮询。前端只用事件的格式，不引入 CopilotKit 之类的 React 框架。
- **在后台继续**：运行在服务端，关掉页面不会停；回来时从事件流续上。工作台和通知中心显示「进行中」「等你确认」。
- **停止、排队与插话**：运行中可以停止；也可以继续输入，发送时二选一（同 Codex）：「排队」等这轮结束再发，在输入框上方显示待发卡片，可以改或撤回；「插话」在下一次模型请求前加进去（现有的追加要求）。
- **错误**：每个错误都说明原因和下一步（「模型服务超时：重试，或换一个模型」「这个账号需要重新登录：去登录」），并给重试按钮。

### 12.7 数据

- 消息（`agent_steps` 的 `user`、`answer`）增加 `parts`：`text`、`image`、`file`、`link`、`ref`（作品、平台稿、账号等）、`skill`。
- 新表 `agent_attachments`：所属对话、上传人、`blob_sha256`（经 `media` 的存储，按存储设计加密）、文件名、类型、大小、抽取的文字、状态。附件只在所属对话内可见；「存为素材」时按素材库设计入库并记来源 `ai`。
- 写作对话（`ai_conversations`）在第 3 期由「写作」智能体取代：旧对话只读保留，新对话都在 AI 中枢里。编辑器侧栏保留（它绑定选区和位置映射，结果是建议），界面换用同一个对话组件，后端照旧。

## 13. 导航与页面

### 13.1 一级分组「AI 中枢」

放在「工作台」之后、「内容」之前，取代现在的「AI 任务」分组：

| 页面 | 内容 | 谁能看到 |
| --- | --- | --- |
| **对话** | 左侧对话列表（按智能体筛选、搜索、置顶）；中间对话；空白时显示智能体的开场任务和「可以粘贴图片、拖入文件、@ 作品」之类的提示 | 编辑及以上 |
| **智能体** | 内置和自定义智能体卡片；新建、复制、编辑（表单 + Markdown 两种视图）、导入导出、版本；试运行。另有「工作区 AI 说明」一页：品牌语气、禁用词、默认平台和账号习惯，所有智能体都会读到 | 查看：编辑及以上；编辑工作区智能体：管理员 |
| **技能** | 内置、工作区、个人三栏；上传、新建、校验报告、版本、启用、导出、使用统计 | 同上 |
| **连接** | 外部 MCP 连接：添加、授权、工具清单与审核、状态；「对外服务」卡片链接到 MCP 与令牌设置 | 查看：编辑及以上；工作区连接：管理员 |
| **自动化** | 定时任务（现有）；以后加事件触发（发布失败、数据导入后……） | 编辑及以上 |
| **运行记录** | 所有运行与轨迹（第 9 节） | 本人的；管理员看全部 |
| **策略与用量** | AI 与 MCP 策略（核心 §6.1 角色 × 能力组）、工作区规则、用量与成本、每月上限 | 管理员 |

设置里保留：工作区 →「AI 模型」（增加能力档案、语音模型）、个人 →「MCP 与令牌」（对外服务）。「内容 → AI 助手」在写作对话合并后改为跳转到对话页。

### 13.2 AI 出现在每一页

- **⌘J 抽屉**：任意页面右侧滑出同一个对话组件，自动带上当前页面的对象（作品、平台稿、选中的账号、失败的任务）。
- **页面上的「问 AI」**：各功能在自己的 `ai.ts` 里声明快捷动作，例如账号列表选中几个账号后出现「让 AI 检查这些账号」，发布任务失败时出现「让 AI 分析原因」。点了就在抽屉里带着上下文开一个对话。
- **工作台**：「需要处理」里有等你确认的 AI 操作（已有）；增加「进行中的 AI 运行」和「AI 中枢的开始使用清单」（配模型 → 试一次对话 → 建第一个技能 → 设一个定时任务）。

### 13.3 交互提示的统一要求

- **状态总看得见**：运行中显示正在做哪一步（「正在调用：检查登录 3/5」），等待确认时显示等了多久、谁能确认。
- **空状态教人用**：每个空页面说明这里放什么、怎么开始，并给一个可以直接点的例子。
- **危险操作说后果**：确认卡片和删除对话框写明影响范围和能不能撤销。
- **错误给出路**：每个错误带原因、下一步和按钮，不只显示错误码。
- **能力不够就直说**：模型不支持、权限不够、规则拦下，都用一句话说明原因和谁能改。

## 14. 数据与接口概览

| 表 | 模块 | 变化 |
| --- | --- | --- |
| `agent_tasks` | agent | 增加 `agent_key`、`agent_version`、`parent_id`、`parent_step_id`、`entry`（`app`/`schedule`/`mcp`/`trigger`）、`usage`（合计）、`cost` |
| `agent_steps` | agent | 增加 `parent_step_id`、`agent_key`、`parts`、`usage`、`cost`、`duration_ms`、`model`、`provider_name`、`rating`、`rating_note`；`kind` 增加 `model`、`reasoning`、`subagent`、`hook`、`compact` |
| `agent_profiles`（新） | agent | 智能体定义：范围（工作区、个人）、所有人、`key`、版本、定义（JSON，可导出为 Markdown）、启用 |
| `agent_attachments`（新） | agent | 第 12.7 节 |
| `agent_prompt_snapshots`（新） | agent | 系统提示和工具清单，按内容哈希去重（第 9.1 节） |
| `skills`、`skill_versions`（新） | skills | 技能与不可变版本：范围、所有人、名称、说明、清单（文件列表与哈希，文件存 blob）、校验报告、审核状态、启用 |
| `mcp_connections`、`mcp_connection_tools`（新） | mcp | 连接：地址、认证方式、加密的密钥或 OAuth 令牌、范围、状态；工具：定义、哈希、审核过的哈希、启用、风险级 |
| `ai_model_profiles`（新） | ai | 第 11.1 节 |
| `audit_events` | audit | `via`、`via_label`（核心 §6.4） |

接口都在 `/api/workspaces/{id}/…` 下：`agent/profiles`（含导入导出）、`agent/tasks/{id}/events`（SSE）、`agent/tasks/{id}/fork`、`agent/tasks/{id}/trace`、`agent/attachments`、`agent/transcriptions`、`agent/links/preview`、`agent/usage`、`skills`（含上传、版本、导出）、`mcp/connections`（含工具审核、OAuth 回调）。每个接口按现有规则声明角色或权限点，改完跑 `make openapi`。

## 15. 安全与合规：可做、有条件做、不做

| 类别 | 项目 | 原因或条件 |
| --- | --- | --- |
| **可做** | 多智能体、委派、指令型技能、远程 MCP 连接、轨迹、进程内钩子、工作区规则、识图、深度思考、服务端语音转文字、单个公网链接的读取 | 都在 ThingPrism 自己的权限和确认之内，不碰平台规则 |
| **有条件做** | 技能脚本 | 需要执行节点上的隔离容器（无网络或白名单、限时限额），实例管理员开启 |
| | stdio MCP（本机进程） | 只在桌面版个人模式，所有者逐条确认命令 |
| | 内网 MCP 地址 | 实例管理员打开开关 |
| | 浏览器语音识别 | 只在没有配置语音模型时作为后备，首次使用说明数据去向 |
| | 出站 Webhook 与 IM 通知 | 只连公网 HTTPS、签名、不带对话内容 |
| | 从网址导入技能 | 经公网抓取、同样的校验和审核 |
| | 图片生成 | 蓝图「首版不做」；要做需改蓝图，并按《人工智能生成合成内容标识办法》加标识（素材库设计 §11） |
| **不做** | AI 处理登录验证、验证码，伪装指纹，规避风控 | 方案评审第 3、9 节；平台规则 |
| | AI 抓取平台数据、顺着链接批量采集 | 同上；《网络信息内容生态治理规定》 |
| | 自动批准发布、外部工具绕过确认 | 核心 §3 |
| | AI 或技能读写 API Key、密码、Cookie、令牌 | 核心 §3「密钥不经过模型」 |
| | 在服务器上执行用户上传的代码（技能脚本、自定义钩子） | 没有沙箱时等于远程执行代码 |
| | 把用户内容发给模型服务以外的第三方，或用于训练 | 个人信息保护法；只去管理员配置的服务 |

## 16. 分期

核心 §8 的四期保持不变，本文的内容插进去，合成下面的总计划。每期一个或几个 PR 进 `dev`，CI 全绿才合并，迁移向前兼容，现有 MCP 客户端和工具名不变。

| 期 | 内容 | 用户能感到的变化 | 完成的依据 |
| --- | --- | --- | --- |
| **第 0 期 方案** | 本文与核心方案 | 无 | 维护者已确认第 17 节（2026-12-11） |
| **第 1 期 底座** | 核心第 1 期（能力注册表、网关、MCP 发布改为在 ThingPrism 确认、`via`；按核心的约定排在「平台用户与权限」的两个 PR 之后；拆分 `agent/tools.py` 还要等「登录与注册」「半自动发布」两个分支合并）；加上：能力提供方接口、`core/hooks.py` 并把记录、配额、熔断、通知改成钩子；步骤增加父子关系、用量、耗时（从第一天起就有轨迹数据） | 操作记录显示「经 AI 助手」「经 MCP」 | 核心第 1 期的测试；钩子顺序、耗时告警、出错按 `ask` 处理的单元测试；架构测试：`agent` 不 import `skills`、`mcp` |
| **第 2 期 AI 中枢与对话能力** | 一级分组「AI 中枢」；对话页与 ⌘J 抽屉共用一个对话组件；SSE 事件流；输入框（附件、粘贴、拖放、链接解析、`@` 引用、模型与能力图标、深度思考、联网、语音）；消息操作（复制图片、重新生成、编辑分支、反馈）；计划、提问；模型能力档案与方言表；语音转文字模型；核心第 2 期的新能力和撤销 | 能像用主流 AI 产品一样聊：贴图、拖文件、贴链接、语音说、看它思考；说一句话完成到确认那一步 | e2e：脚本化模型（扩展 `mock-services.ts` 支持流式工具调用、推理内容、识图、转写）走完贴图 → 生成平台稿 → 排期 → 确认 → 撤销；粘贴图片和复制图片在 Chromium 下验证；中文输入法组字不发送 |
| **第 3 期 多智能体与技能** | 智能体定义（内置 6 个、自定义、导入导出、版本）；工作区 AI 说明；委派与并行委派；技能（上传、校验、版本、三层、`load_skill`、导出、存为技能、统计）；运行记录与轨迹页 v1；写作对话并入 | 能建自己的智能体和技能；总助手会把事分给写作、运营发布；能看到每一步的轨迹、用量和成本 | 技能校验与恶意样本测试；委派的权限收紧、预算共享、子对话确认冒泡的测试；导出的技能被标准校验工具接受 |
| **第 4 期 连接与开放** | 外部 MCP 连接（HTTP、请求头、OAuth 客户端、工具快照与审核、定义变化自动停用）；核心第 3 期（MCP 新规范、OAuth 2.1 服务端、AI 与 MCP 策略页）；用量与成本页、每月上限 | 能接外部工具；外部 AI 客户端填一个地址就能用 ThingPrism；管理员能管 AI 能做什么、花了多少 | 用 `tools/mock-platforms` 同样的方式提供一个模拟 MCP 服务器，测试连接、OAuth、定义变化、结果注入防护；核心第 3 期的测试 |
| **第 5 期 自动化与治理** | 事件触发的自动化；工作区规则页；出站通知；核心第 4 期（按需加载能力、上下文压缩、提示缓存）；OTLP 导出；评测集；从网址导入技能 | 能「发生某事就让 AI 先处理」；工具变多后不变慢、不选错 | 评测集的脚本化部分进 CI |
| **之后观察** | 技能脚本沙箱、桌面版 stdio MCP、A2A、MCP Apps、个人长期记忆、在官方 MCP Registry 登记 | — | 有实际需要、规范稳定时再评估 |

## 17. 已确认的决定

维护者 2026-12-11 按推荐确认：

1. **名字**：一级分组叫「AI 中枢」（英文 AI Hub），代码里仍用 `agent` 和 `ai` 两个模块名。
2. **写作对话并入**：第 3 期把「内容 → AI 助手」的写作对话并入 AI 中枢的「写作」智能体，旧对话只读保留；编辑器侧栏保留。
3. **技能脚本**：有沙箱之前只支持说明型技能，带脚本的可以上传和导出，但不运行。
4. **外部 MCP 连接**：工作区连接只有管理员能加，成员可以加个人连接；内网地址默认不允许，由实例管理员打开。
5. **语音**：默认用服务端的语音转文字模型，浏览器自带识别只作后备，并提示数据去向。
6. **轨迹内容**：发给模型服务的原始请求体默认不保存（排查时临时打开，最多 7 天），轨迹保留 180 天；OTLP 导出默认关闭。
7. **图片生成**：仍不做（蓝图「首版明确不做」不变）。

## 18. 参考

调研时间 2026-12-11。只借鉴做法，不复制代码；MIT、Apache-2.0 以外许可的项目只看文档。核心方案第 9 节已有的来源（Harness MCP、GitHub MCP、OpenAI Agents SDK 的确认、MCP 规范等）不重复列出。

| 主题 | 来源 | 借鉴了什么 |
| --- | --- | --- |
| 轨迹视图 | [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness)（MIT，2026-08-13 发布）及其[轨迹组件说明](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/client/ui-trajectory/README.md)；[AlphaSignal 介绍](https://alphasignal.ai/news/deepseek-harness-opens-the-agent-framework-it-used-to-benchmark-its-own-models) | 只追加的事件记录；账本三层（轮次、模型请求、调用）；时间概览分首字前和生成中、拖选过滤；详情里的系统提示和工具清单；分叉与续跑 |
| 技能 | [Agent Skills 规范](https://agentskills.io/specification)；[Anthropic 捐赠给 AAIF](https://www.anthropic.com/news/donating-agent-skills-to-the-agentic-ai-foundation)（2026-10-22）；[Anthropic Skills 概览](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)与[版本接口](https://platform.claude.com/docs/en/api/skills/versions)；[Codex 技能](https://developers.openai.com/codex/skills)；[百炼 Skill 管理](https://help.aliyun.com/zh/model-studio/introduction-to-skill) | 格式与命名规则、渐进加载、不可变版本、压缩包上传与审核 |
| 技能安全 | [Snyk ToxicSkills](https://snyk.io/de/blog/toxicskills-malicious-ai-agent-skills-clawhub/)（2026-02）；[CSA 对 ClawHub 供应链的研究](https://labs.cloudsecurityalliance.org/wp-content/uploads/2026/07/CSA_research_note_openclaw_clawhub_supply_chain_risk_20260707-csa-styled.pdf)（2026-07） | 不做一键从市场安装；工作区技能要审核；脚本不执行 |
| 智能体与子 agent | [Claude Code 子 agent](https://code.claude.com/docs/en/sub-agents)、[钩子](https://code.claude.com/docs/en/hooks)、[插件](https://code.claude.com/docs/en/plugins)；[OpenAI Agents SDK handoffs](https://openai.github.io/openai-agents-python/handoffs/)；[ADK 工具确认](https://adk.dev/tools-custom/confirmation/)与 [ADK 2.0](https://adk.dev/2.0/adk-python/)；[Microsoft Agent Framework 1.0](https://devblogs.microsoft.com/agent-framework/microsoft-agent-framework-version-1-0/)；[CrewAI 层级流程](https://docs.crewai.com/en/learn/hierarchical-process) | 定义文件的字段；子 agent 隔离上下文、只回结论；钩子事件名；为什么不用自由群聊 |
| 国内平台 | [Coze Studio](https://github.com/coze-dev/coze-studio)；[扣子 2.0](https://www.geekpark.net/news/359437)；[Dify 版本记录](https://github.com/langgenius/dify/releases)；[百炼 Managed Agent](https://docs.agent.bailian.aliyun.com/zh/managed-agents)；[豆包 快速/专家/任务](https://www.ithome.com/0/963/725.htm) | 智能体 = 模型 + 提示 + 工具 + MCP + 技能；技能草稿、发布、版本；任务模式 |
| 前端事件流 | [AG-UI 事件](https://docs.ag-ui.com/concepts/events)；[Vercel AI SDK 流协议](https://ai-sdk.dev/docs/ai-sdk-ui/stream-protocol)；[A2UI 1.0](https://developers.googleblog.com/en/a2ui-1-0-generative-ui) | 事件名、子 agent 事件、用中断表示等待确认 |
| A2A | [A2A 一周年](https://opensource.googleblog.com/2026/04/a-year-of-open-collaboration-celebrating-the-anniversary-of-a2a.html)；[Langflow A2A](https://docs.langflow.org/a2a-server) | 自托管产品把它做成可选的对外桥接 |
| 导航 | [Microsoft Foundry](https://learn.microsoft.com/azure/foundry/concepts/general-availability)；[LangSmith 平台](https://www.langchain.com/langsmith-platform) | 智能体、技能、工具与连接、运行与追踪、评测这一组一级页面 |
| 对话交互 | [Claude 上传文件](https://support.claude.com/en/articles/8241126-upload-files-to-claude.md)、[模型与思考强度](https://support.claude.com/en/articles/8664678)；[ChatGPT 文件上传](https://help.openai.com/en/articles/8555545-file-uploads-faq)、[版本说明](https://help.openai.com/en/articles/6825453-chatgpt-release-notes)、[听写](https://help.openai.com/en/articles/12168547-voice-dictation-faq)；[Codex 排队与插话](https://developers.openai.com/codex/cli/features)；[Gemini 上传](https://support.google.com/gemini/answer/14903178)与[深度研究](https://support.google.com/gemini/answer/15719111) | 附件、长文本变附件、模型菜单里选思考强度、服务端听写、排队与插话、先看计划 |
| 浏览器实现 | [剪贴板规范](https://w3c.github.io/clipboard-apis/)；[MDN Clipboard.write](https://developer.mozilla.org/en-US/docs/Web/API/Clipboard/write)；[WebKit 的 ClipboardItem 与用户手势](https://bugs.webkit.org/show_bug.cgi?id=222262)；[Chrome 输入法安全的回车提交](https://developer.chrome.com/docs/modern-web-guidance/guides/forms/ime-safe-enter-submit)；[Web Speech 支持情况](https://caniuse.com/speech-recognition)；[WKWebView 不开放语音识别](https://bugs.webkit.org/show_bug.cgi?id=239816)；[FunASR 的 OpenAI 兼容接口](https://github.com/modelscope/FunASR/tree/main/examples/openai_api) | 复制图片、输入法、语音的取舍 |
| 模型接入 | [InfoQ：LiteLLM 供应链攻击](https://infoq.com/news/2026/03/litellm-supply-chain-attack/)（2026-03）；[LiteLLM 10 月安全事件](https://docs.litellm.ai/blog/security-incident-oct-21-2026)；[DeepSeek 接口文档](https://api-docs.deepseek.com/)；[通义的 Responses 兼容](https://www.alibabacloud.com/help/en/model-studio/compatibility-with-openai-responses-api)；[Ollama 的 OpenAI 兼容](https://docs.ollama.com/api/openai-compatibility) | 不引入聚合类库；两种协议加方言 |
| 轨迹字段与导出 | [OpenTelemetry GenAI 约定的新仓库](https://github.com/open-telemetry/semantic-conventions-genai)；[Langfuse 数据模型](https://langfuse.com/docs/observability/data-model)与 [OTel 接入](https://langfuse.com/docs/opentelemetry/get-started)；[Phoenix 自托管](https://arize.com/docs/phoenix/self-hosting)；[OpenAI Agents SDK 追踪](https://openai.github.io/openai-agents-python/tracing/) | span 名称与属性；内容默认不导出；HTTP 版 OTLP |
| MCP 客户端安全 | [MCP 2026-07-28 授权](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization)；[MCP 安全最佳实践](https://modelcontextprotocol.io/specification/2025-11-25/basic/security_best_practices)；[OWASP MCP Top 10](https://owasp.org/www-project-mcp-top-10/)；[MCP Registry](https://modelcontextprotocol.io/registry/about)；[OpenAI 远程 MCP](https://developers.openai.com/api/docs/guides/tools-connectors-mcp) | CIMD 与退回方式、SSRF、工具投毒与定义篡改、外部结果注入、默认需要批准 |
| 钩子 | [OpenAI Agents SDK 生命周期钩子](https://openai.github.io/openai-agents-python/ref/lifecycle/)；[ADK 回调](https://adk.dev/callbacks/types-of-callbacks/)；[LangChain 中间件](https://docs.langchain.com/oss/python/langchain/middleware/custom) | 观察型与拦截型分开、结论的优先级 |
| 命名 | [OpenAI Prism](https://openai.com/index/introducing-prism/)（2026-01-27） | 避开重名 |

**没能核实的**：MCP Python SDK 的 OAuth 客户端 CVE；微软关于定义篡改和间接注入的两篇文档只读到摘要；豆包的上传限制和粘贴行为没有官方说明；Claude 长文本变附件的阈值来自用户测试；AG-UI 1.0 的发布日期只有二手来源；DeepSeek Harness 的轨迹视图里子 agent 是否单独成时间线，文档没写。第 2、3 期开工前再查一次。
