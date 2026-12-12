# 消息与通知

**状态** 已实现（2026-12-11），SSE 与手机推送见第 7 节 · **日期** 2026-12-11
**依据** 2026-12-11 的代码（`modules/notifications`、`modules/audit`、`apps/web/src/app`、`apps/desktop`）、[移动 App 方案](mobile-apps.md) 第 4.6 节，以及 `tauri-plugin-notification` 2.x 的源码（`src/desktop.rs`、`src/init-iife.js`）

## 1. 要解决的问题

以前只有邮件：工作区没配邮件服务，成员就收不到任何提醒，只能自己去工作台看「需要处理」。管理员也没有办法向全体成员说一件事（维护时间、规则变化、新功能），超级管理员没有办法向整台服务器的用户说话。桌面版开着也不会在系统里弹出提醒。

这次补齐三件事：

| | 是什么 | 谁发 | 给谁 |
| --- | --- | --- | --- |
| **通知** | 和某个人有关的一件事：发布失败、账号要登录、AI 任务等确认、角色变了 | 系统（来自操作记录和后台任务） | 相关的成员 |
| **公告** | 一段说明，有有效期 | 工作区管理员、超级管理员 | 工作区全体、某个角色以上、指定成员；或这台服务器的所有用户 |
| **渠道** | 通知和公告怎么到达人 | — | 站内（铃铛、通知中心、工作台、横幅、弹窗）、实时提醒（页面里的提示、系统通知）、邮件 |

## 2. 概念

### 2.1 通知（站内信）

- 每条通知属于一个工作区里的一个人，有类别、级别（`info`、`success`、`warning`、`error`）、标题、说明和站内链接，记录已读时间。
- 关于整台服务器的事（例如发现新版本）不属于任何工作区（`workspace_id` 为空），收到的人在每个工作区的通知中心里都能看到，读一次就都算已读。这类通知从 `notify_users()` / `notify_superadmins()` 发出，不发邮件（邮件服务是工作区的）。它的链接可以写成 `/w/-/…`，表示「当前打开的工作区」里的那个页面。
- **站内一定会收到。** 偏好只决定要不要另外打扰你（实时提醒、邮件），不决定通知中心里有没有这条记录。
- 已读的保留 90 天，未读的保留 365 天，`Mailer` 线程每轮顺带清理。

| 类别 | 何时 | 谁收到 | 站内 | 实时提醒 | 邮件 |
| --- | --- | --- | --- | --- | --- |
| 发布失败或结果待确认 | `publish.failed`、`publish.unknown` | 管理员、发布任务创建人、账号负责人 | ✓ | ✓ | ✓ |
| 半自动发布已填好，等你发布 | `publish.ready`（内容已填进平台的发布页） | 管理员、发布任务创建人、账号负责人 | ✓ | ✓ | ✓ |
| 发布成功 | `publish.succeeded` | 发布任务创建人、账号负责人 | ✓ | ✓ | — |
| 账号需要登录或验证 | `account.verification_needed`、`account.login_lost` | 管理员、账号负责人 | ✓ | ✓ | ✓ |
| 执行节点离线 | 离线 5 分钟，每次离线一次 | 管理员 | ✓ | ✓ | ✓ |
| 有人通过邀请加入 | `member.joined` | 管理员 | ✓ | ✓ | ✓ |
| 你的成员身份变化 | `member.role_changed` | 被改角色的人 | ✓ | ✓ | ✓ |
| AI 任务等你确认 | AI 任务要发布或修改 | 任务发起人 | ✓ | ✓ | ✓ |
| 定时 AI 任务的结果 | 定时任务结束 | 任务发起人 | ✓ | ✓ | ✓ |
| 新公告 | 有新的公告 | 公告的对象 | （公告本身） | ✓ | — |
| 发现新版本 | 服务检查到新版本 | 超级管理员 | ✓ | ✓ | — |

发布成功不发邮件：一天几十条成功的邮件只是噪音，站内和实时提醒足够。

### 2.2 公告

- **范围**：工作区公告（`workspace_id` 有值，管理员在「设置 → 公告」发布）和系统公告（`workspace_id` 为空，超级管理员在「设置 → 平台管理 → 系统公告」发布，所有登录用户在任何工作区都能看到）。
- **对象**（只对工作区公告）：全体成员、某个角色及以上、指定成员。指定成员就是「个人公告」：只有这些人看得到。
- **展示方式**：
  - `panel`：只出现在工作台的「公告与提醒」和通知中心的「公告」里；
  - `banner`：另外在每个页面顶部显示横幅，关掉即视为已读；
  - `popup`：另外在打开 ThingPrism 时弹窗，点「知道了」才算已读。适合维护通知、必须知道的规则变化。
- **时间**：`starts_at` 之前不显示（可以预约），`ends_at` 之后不再显示。「立即结束」就是把 `ends_at` 设为现在。可以置顶。
- **内容**：纯文本，保留换行；可以带一个链接（站内路径，或 `http(s)` 外链，外链在新窗口打开）。不渲染 HTML，公告不能注入脚本。
- 每人的已读记录在 `announcement_reads`。发布人看自己的公告总是已读，不会给自己弹窗或显示横幅。工作区公告的发布、修改、撤回写入操作记录。

### 2.3 渠道偏好

「设置 → 通知」（原「邮件通知」）每个类别两列开关：**实时提醒**、**邮件**。都默认开启，关掉的记在 `notification_preferences.muted_push` 和 `muted`（邮件，沿用原字段）。还没配置邮件服务时，邮件这一列照样可以设置，配置后生效。

同一页顶部是**这台设备**：是否用系统通知提醒、系统权限状态、发一条测试通知。这项存在浏览器本地，因为系统权限本来就按设备授予。

### 2.4 界面语言

铃铛、通知页、工作台的公告面板、弹出的提示和系统通知、公告弹窗和横幅、「设置」里的通知、公告、系统公告、邮件服务都有中英文，文字在 `features/notifications/messages.ts`。侧边栏、设置导航和命令面板里的名字属于外壳，外壳翻译之前还是中文。

- **按代码翻译**：类别名称和说明按类别代码取前端的文字，公告「发给谁」由前端按 `scope`、`min_role`、`user_ids` 拼出来（`texts.ts`）。前端还不认识的新类别显示服务端给的中文名。
- **原样显示**：通知的标题和详情由服务端写入时生成，公告由管理员撰写，都按写下时的文字显示，不翻译。邮件和服务端的错误提示也是中文。
- 接口里仍然有中文的 `CategoryPreference.label`、`description` 和 `AnnouncementAdminOut.audience_label`，给还没有翻译的客户端用；审计日志里的「发给谁」也是这种写法。

## 3. 数据模型（迁移 0019）

```
notifications           id · workspace_id? · user_id · category · level · title · detail · link · ref_id · read_at · created_at
                        索引 (workspace_id, user_id, id)、(workspace_id, user_id, read_at)
announcements           id · workspace_id? · title · body · level · display · min_role? · user_ids? · link · link_label
                        pinned · starts_at · ends_at? · created_by · author_name · updated_at · created_at
announcement_reads      (announcement_id, user_id) · read_at
notification_preferences + muted_push
notification_events     不变：邮件摘要的待发队列，只在工作区启用了邮件且这个人没关邮件时写入
```

`notifications.service.notify()` 是工作区通知唯一的入口：写一条站内通知，满足条件时再写一条邮件摘要事件。调用方（审计订阅、AI 任务、执行节点检查）不关心渠道。整台服务器的通知走 `notify_users()` / `notify_superadmins()`，只写站内通知。

## 4. 接口

工作区内（成员都可以，`require_role(Role.VIEWER)`）：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/workspaces/{id}/notifications` | 分页（`before` 游标），`unread_only`、`category` 过滤，附未读数 |
| POST | `/api/workspaces/{id}/notifications/read` | 标为已读：`ids` 或 `all` |
| DELETE | `/api/workspaces/{id}/notifications/{nid}` | 删除一条 |
| GET | `/api/workspaces/{id}/notifications/pulse?after=` | 轮询用：未读数、`after` 之后的新通知（最多 10 条）、当前有效的公告和已读状态 |
| GET | `/api/workspaces/{id}/announcements` | 我能看到的有效公告（系统 + 本工作区） |
| POST | `/api/workspaces/{id}/announcements/{aid}/read` | 公告标为已读 |

管理：

| 方法 | 路径 | 权限 |
| --- | --- | --- |
| GET、POST | `/api/workspaces/{id}/announcements/manage` | 工作区管理员：全部公告（含预约和已结束）、发布 |
| PUT、DELETE | `/api/workspaces/{id}/announcements/manage/{aid}` | 工作区管理员：修改、撤回 |
| GET、POST | `/api/admin/announcements` | 超级管理员：系统公告 |
| PUT、DELETE | `/api/admin/announcements/{aid}` | 超级管理员 |

## 5. 实时提醒的流程

```
审计事件 / AI 任务 / 节点检查
        │ notify()（同一事务）
        ▼
notifications 表 ──────────────► notification_events ──► Mailer 合成摘要邮件
        │
        │ GET …/notifications/pulse?after=<最新 ID>
        │ 页面在前台 15 秒一次，在后台 60 秒一次；窗口重新获得焦点时立即一次
        ▼
NotificationRelay（外壳里常驻）
  ├─ 首次加载：只记下最新 ID，不回放旧通知
  ├─ 新通知、新公告，且这一类开了实时提醒：
  │    ├─ 窗口在前台 → 顶栏下方右侧的提示（Naive UI notification，不挡铃铛和账户菜单），可点「查看」
  │    └─ 窗口不在前台，且这台设备开了系统通知 → 系统通知
  ├─ 铃铛角标 = 未读通知 + 未读公告；桌面版同时设置 Dock / 任务栏角标
  └─ 未读的弹窗公告 → 依次弹出；未读的横幅公告 → 页面顶部横幅
```

UUIDv7 按时间递增（`core/ids.py` 在同一进程、同一毫秒内也递增），`after` 游标直接比较 ID。两个进程恰好在同一毫秒给同一个人写通知时，其中一条可能不弹提示，但通知中心和未读数不受影响。多个标签页都开着时，系统通知用同一个 `tag`，浏览器只显示一条。

轮询是现阶段的实现。传输层集中在 `features/notifications/realtime.ts`，以后有了 `GET /api/workspaces/{id}/events`（SSE，见第 7 节），只替换这一处。

## 6. 原生能力层与各端

前端的系统能力集中在 `apps/web/src/shared/native/`，业务代码只调用这里，不判断自己跑在哪个壳里：

```ts
systemNotifications.support()      // 'supported' | 'insecure'（HTTP 局域网地址）| 'unsupported'
systemNotifications.permission()   // 'granted' | 'denied' | 'default'
systemNotifications.request()      // 弹出系统授权（浏览器）；桌面版直接返回 granted
systemNotifications.show({ title, body, tag, onClick })
systemNotifications.setBadge(n)    // 桌面版 Dock/任务栏角标；浏览器里安装成 PWA 时用 navigator.setAppBadge
```

| 端 | 系统通知 | 授权 | 点击 | 角标 |
| --- | --- | --- | --- | --- |
| 浏览器（Chrome、Edge、Safari、Firefox） | Web Notifications API | 浏览器询问一次；只在 HTTPS 或 `localhost` 下可用，局域网 HTTP 地址会提示原因 | 回到页面并打开链接 | 仅 PWA |
| 桌面版 macOS | `tauri-plugin-notification` → 通知中心（应用标识 `com.mqttsnet.thingprism`） | 不需要应用内授权；在「系统设置 → 通知 → ThingPrism」里管理横幅、声音、勿扰 | 激活 ThingPrism 窗口 | Dock 数字角标 |
| 桌面版 Windows | 同上 → Windows 通知（Toast），只对安装后的应用生效 | 「设置 → 系统 → 通知」 | 激活窗口 | 不支持 |
| 桌面版 Linux | 同上 → freedesktop 通知（D-Bus） | 桌面环境的通知设置 | 激活窗口 | 部分桌面环境 |
| 手机 App（计划） | 前台：页面内提示；后台：推送 | 系统询问一次 | 深链到对应页面 | 系统角标 |

**桌面壳怎么做到的。** 通知插件给每个页面注入一个 `window.Notification` 的替身，把标准的 Web 通知调用转给系统通知。界面是从本机服务（`http://127.0.0.1:<端口>`）加载的，默认没有任何 Tauri 权限。壳在服务就绪、知道端口之后，用运行时能力（`add_capability`）只给这个地址的主窗口开四个权限：

```
notification:allow-notify
notification:allow-is-permission-granted
notification:allow-request-permission
core:window:allow-set-badge-count
```

不开放文件、命令执行、窗口控制等其他能力。壳里仍然没有业务逻辑：通知内容和时机都由网页决定。

**已知限制。** 桌面版的系统通知点击后只会激活窗口，不能直接跳到对应的任务（插件在桌面只对注册过操作类型的通知回报点击）；进入窗口后铃铛和弹出的提示会指向它。Windows 的开发版用 PowerShell 的名字和图标，安装版才显示 ThingPrism。

## 7. 之后

- **SSE**：`GET /api/workspaces/{id}/events` 推送通知、公告、发布任务状态和 AI 任务进度，替换第 5 节的轮询，也是手机 App 前台更新的基础（[移动 App 方案](mobile-apps.md) 第 4.7 节）。
- **手机推送**：`notify()` 增加推送通道。自托管服务器拿不到 App 的 APNs/FCM 凭据，经 MqttsNet 的中转服务，只传设备令牌、未读数和通知 ID，标题由 App 回到用户自己的服务器取（移动 App 方案第 4.6 节）。偏好里的「实时提醒」在手机上就是推送，不用再加一列。
- **IM 机器人**：企业微信、钉钉、飞书 Webhook 作为工作区级的渠道，按类别订阅。有实际需要再做。
- **桌面通知点击直达**：注册操作类型后用 `onAction` 拿到点击，再跳转到通知的链接。

## 8. 不做

- 营销推送、每日日报。
- 成员之间的私信、评论 @ 提醒（没有评论功能）。
- 公告的富文本和图片：纯文本加一个链接足够说明一件事，也不会被用来注入内容。
