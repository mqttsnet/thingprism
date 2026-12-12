# ThingPrism 移动 App 方案

**状态** 草案，待维护者确认第 10 节的决策；第一版测试包已实现，见「当前实现」 · **日期** 2026-12-11，2026-12-12 补充当前实现
**范围** iOS 与 Android App 的形态、架构、服务端与前端改动、原生能力、上架合规、构建与维护、分期
**依据** 2026-12-11 的代码（`modules/identity`、`modules/media`、`modules/notifications`、`core/security.py`、`apps/web`、`apps/desktop`），以及同日查阅的 App Store 审核指南、Google Play 帮助文档、Capacitor 与 Tauri 插件文档（见文末参考）

---

## 0. 结论

- **移动 App 是客户端**：它连接用户自己的 ThingPrism 服务器，可以是 Docker 版的个人或团队模式，也可以是打开了局域网连接的桌面版。服务端、调度、执行节点和数据都不在手机上。
- **壳用 Capacitor，界面打包在 App 里**：
  - 界面用 Vue 3 写，复用 `apps/web` 的接口客户端、生成类型、查询逻辑、文稿渲染和主题。
  - App 通过 HTTPS 加设备令牌访问服务端 API。
  - 桌面继续用 Tauri。两个壳都只做薄壳，不放业务逻辑。
- **原生能力层**：前端加一层统一的原生能力接口，选素材、拍照、扫码、分享、推送、安全存储都从这里调用。同一个调用在浏览器、桌面、手机上各用最合适的实现；做不到的能力不显示入口，或者退回网页能力。
- **移动端的定位是「随身处理」**：审阅批准、随手采集素材、速记、发布状态和人工处理、通知。重编辑、排期日历、复盘报表和系统设置留在桌面和网页。
- **服务端改动集中在四处**：
  - `identity`：设备令牌、扫码配对、App 内第三方登录、删除账号。
  - `media`：分片续传、缩略图。
  - `notifications`：推送通道。
  - 接口版本协商。
  前端还要做一次数据层与页面的拆分。
- **上架没有硬伤，但几项要提前做进设计**：
  - iOS 审核指南 4.2（不能只是网页壳）、4.8（登录方式）、5.1.1(v)（App 内删除账号）；
  - 隐私说明，以及给审核用的演示服务器；
  - Google Play 新个人账号的封闭测试；
  - 中国大陆 App Store 和国内安卓商店的 APP 备案。

## 当前实现：连接服务器的测试包（2026-12-12）

为了尽快拿到能装到手机上试用的包，先做了 3.1 里的第三种形态：App 打开用户自己服务器上的网页界面。服务端不用改，0.0.4 起的服务器都能连。这一版用于自测和试用，不打算上架。后面按本方案把界面打包进 App 时，`apps/mobile/www` 的连接页和网页里的手机布局都能沿用。

- **App 壳**（`apps/mobile`，Capacitor 8）：
  - 启动后先进连接页。填写在浏览器里打开 ThingPrism 的地址后，App 用原生 HTTP 请求 `GET /api/health` 确认对方是 ThingPrism，这一步不受 CORS 限制，然后打开它。
  - 最近连接的服务器会记住，下次直接进入；连不上时显示重试页。
  - 登录页和「我的」里有「切换服务器」，回到 App 自己的连接页。网页通过 User-Agent 里的 `ThingPrismApp` 判断自己在 App 里，因为 Android 不把原生桥注入远程页面。
- **网页的手机布局**（`apps/web/src/app/phone`，宽度 ≤ 760px）：按 iOS 的习惯重做了外框，手机浏览器访问也用这一套。
  - 外框：半透明导航栏，大标题滚动后收进导航栏；返回按钮显示上级页面名；同一标签下的多个页面用分段控件切换。
  - 底部标签栏：工作台、内容、素材、分发、我的，每个标签记住上次停留的页面。
  - 「我的」用分组列表，汇总其他页面、设置、工作区切换、外观、服务器和退出登录。
  - 新建和确认用操作表，搜索全屏，对话框改成底部弹层。
  - 菜单和按钮按成员角色显示，与桌面一致。viewer、editor、owner 在 375px 宽下逐页检查过：没有横向溢出，宽表格在卡片内横向滚动，编辑器隐藏标签栏。
- **构建与发布**：
  - `scripts/build-ios.sh` 生成未签名的 IPA，用户安装前自行签名（自签工具、AltStore、Sideloadly 或自己的证书）。
  - `scripts/build-android.sh` 生成 APK。
  - Mobile 工作流在每个相关 PR 上构建两端；APK 还会在 Android 模拟器上连接一个替身服务器，再切换回连接页。
  - Release 工作流把 IPA 和 APK 一起放进 GitHub Release，见 docs/release-maintenance.md。
- **已知限制**：
  - 界面来自服务器，所以服务器必须在线；Docker 版默认只监听本机，手机在局域网里连接时，服务器要设置 `THINGPRISM_BIND=0.0.0.0`。
  - 登录态用的是网页 Cookie，没有设备令牌；清除 App 数据后要重新登录。
  - iOS 上服务器的页面也能调用壳的插件（保存的服务器列表、原生 HTTP），所以只连接自己信任的服务器。界面打包进 App 后，这个问题随之消失。
  - Android 没有配置发版密钥时用调试密钥签名，每个版本的签名都不同，升级前要先卸载旧版本。
  - 还没有推送、扫码配对、分享进来。Google 不允许在内嵌网页里登录，所以 App 里不显示 Google 登录。
  - 这种网页壳过不了 App Store 审核（4.2），上架要等后续分期。

## 1. 现状与约束

| 现状 | 对移动端的影响 |
| --- | --- |
| 桌面版是 Tauri 壳启动 PyInstaller 冻结的服务端（sidecar），WebView 打开 `127.0.0.1` 上由服务端提供的界面 | iOS 不允许 App 启动子进程，Python 服务端和 Chromium 执行节点也不适合在手机上运行。手机上不放服务端，桌面的 sidecar 模式不能照搬 |
| 前端与 API 同源：`openapi-fetch` 的 `baseUrl: '/'`、`credentials: 'same-origin'`。登录态是 `tp_session` Cookie（HttpOnly、`SameSite=Lax`），修改类请求带 `X-CSRF-Token`（双提交，`core/security.py` 只对带 `tp_session` 的请求校验） | 界面打包进 App 后与服务器不同源：WKWebView 默认拦截第三方 Cookie，`SameSite=Lax` 的 Cookie 也不随跨站 fetch 发送。App 要改用令牌；不带 Cookie 的 Bearer 请求本来就不走 CSRF 校验 |
| `auth_sessions` 存会话令牌的摘要和过期时间，`current_user` 只读 Cookie。MCP 有按工作区、按工具权限的个人令牌 `tpk_`（`access_tokens`），执行节点用 `tpr_` Bearer Token | 设备令牌沿用 `auth_sessions`，补上设备信息即可。不复用 `tpk_`：它绑定单个工作区，权限按工具划分，用途不同 |
| 第三方登录（Google、GitHub）把 state 和 PKCE verifier 封进加密 Cookie `tp_oauth`，回调只认发起登录的同一个浏览器 | App 里要改成系统认证会话，回调交回 App |
| 素材上传是一次 multipart 请求，单文件上限 `max_upload_mb=512`。类型按文件头识别，不收 HEIC、AVIF。服务端没有图片处理库，也没有缩略图 | 手机网络下的大视频要能续传。iPhone 照片默认是 HEIC，要在手机上转成 JPEG。列表要有缩略图，否则流量太大 |
| 通知只发邮件：先进 `outbound_mail` 队列，默认合并 120 秒再发。界面状态靠轮询，发布任务 3 秒一次，空闲时 15 秒一次 | 手机需要推送；轮询费电，架构里计划的 SSE 要先做 |
| 界面按桌面设计：Naive UI，侧栏在窄屏收起，编辑器、日历、复盘表格都面向大屏 | 移动端要有自己的页面，不能把桌面页面缩小了用 |
| 系统可以开放注册（默认关闭），用户不能自助删除账号 | App 里能注册，就必须能在 App 里删除账号（iOS 5.1.1(v)） |

## 2. 形态与定位

### 连接方式

- **连接自建服务器**：手动输入地址；或者在网页的「设置 → 个人 → 手机 App」里扫描配对二维码（见 4.2），不用在手机上输入地址和密码。
- **连接桌面版**：
  - 桌面版加一个「允许手机连接」开关，默认关闭。打开后，服务端在局域网的固定端口上用自签证书提供 HTTPS，配对二维码里带上证书指纹，App 只信任这个指纹（局域网拿不到公网证书）。
  - iOS 第一次连接时会请求「本地网络」权限。
  - 离开局域网后的访问由用户自己用反向代理或组网工具（如 Tailscale）解决，App 不内置内网穿透。
- **多个服务器**：一个 App 可以保存多个服务器，像切换工作区一样切换。

### 手机上做什么

| 场景 | 手机上的功能 |
| --- | --- |
| 工作台 | 「需要处理」和今日概况，与网页的工作台同源（`dashboard.ts` 提供的条目） |
| 审阅与批准 | 阅读作品和平台稿（用同一个 `DocView` 渲染），批准或退回，处理 AI 建议 |
| 采集 | 拍照、录像、从相册或文件选；在其他 App 里「分享到 ThingPrism」，直接进素材库或新建草稿 |
| 速记 | 新建笔记和草稿，修改标题和纯文字段落 |
| 分发 | 发布任务状态、失败重试、「需要人工」和「待确认结果」的处理，远程接管（画面加触控转发，现有协议即可） |
| 账号 | 登录失效和平台验证的提醒。平台扫码登录时，把远程画面里的二维码存进相册，再用平台 App 从相册识别 |
| 通知 | 推送，点开直接进入对应的任务或页面 |

**留在桌面和网页**：完整的图文编辑、排期日历的拖拽、复盘报表、工作区和系统设置（模型、邮件、执行节点、代理）。在手机上，这些页面只给只读视图，或者一个「在电脑上打开」的链接。

## 3. 架构

```text
┌──────────────── 手机 App（Capacitor）────────────────┐
│  移动端界面：Vue 3 + Ionic Vue，打包在 App 内          │
│  app-core：接口客户端、生成类型、查询、DocView、主题     │
│  原生能力层 useNative()：相机/相册/文件、扫码、分享、    │
│  推送、安全存储、生物识别、深链                         │
└───────────────┬───────────────────────────────────────┘
                │ HTTPS + Authorization: Bearer（设备令牌）
                │ SSE（状态推送）
┌───────────────▼───────────────────────────────────────┐
│ ThingPrism 服务端（Docker 个人/团队模式，或桌面版开放局域网）│
│ api · 调度 · 执行节点（发布仍在服务器或电脑上执行）       │
└───────────────┬───────────────────────────────────────┘
                │ 只发「有新通知」和事件 ID，不含内容（可选）
        ┌───────▼────────┐
        │ 推送中转服务     │──▶ APNs / FCM ──▶ 手机
        └────────────────┘
```

### 3.1 壳的选择

| 方案 | 优点 | 问题 |
| --- | --- | --- |
| **Capacitor（建议）** | 专为「Web 前端 + 原生插件」设计。官方插件有相机、推送、分享、文件系统、本地通知、触感、应用生命周期；社区插件覆盖文件选择、扫码、生物识别、分享进来。iOS 和 Android 原生工程可以直接用 Xcode、Android Studio 打开修改，上架流程成熟 | 和桌面是两套壳。但桌面壳的核心工作是管理 sidecar，本来就不能用在手机上，换掉不损失可复用的代码 |
| Tauri 2 移动端 | 和桌面同一套工具链 | 截至 2026-12，官方插件里没有通用相机和远程推送，分享进来、推送都依赖第三方插件；移动端生态还比较新 |
| 壳只加载服务器上的网页（桌面版的做法） | 界面和服务端永远同一版本，改动最少 | 原生能力要授权给远程页面，服务器上的任何 XSS 都能调用原生接口；离线和启动体验差；容易在审核中被判为网页壳（4.2） |

结论：**界面打包进 App**。壳只负责原生能力、深链、推送注册和安全存储，不放业务逻辑，与 `apps/desktop` 的规则相同。

### 3.2 仓库布局

```text
apps/
  web/         现有网页与桌面界面（Naive UI）
  mobile/      Capacitor 工程：src/（移动端页面与路由）、ios/、android/、capacitor.config.ts
  desktop/     Tauri 壳（不变）
packages/
  app-core/    网页和移动端共用：api/（客户端与生成类型）、features/<name>/data（查询、变更、纯函数）、
               native/（原生能力层）、doc/（DocView）、theme/（颜色、圆角、字体）
```

- `pnpm-workspace.yaml` 加入 `packages/*`。`apps/web/src/shared/api`、`shared/ui/DocView.ts` 和 `app/theme.ts` 的颜色定义移到 `packages/app-core`，网页改为从包里导入，行为不变。
- 每个 `features/<name>` 拆成两层：数据层（`api.ts`、查询、变更、纯函数，放进 `app-core`）和页面层（留在各自的 App 里）。网页的 `routes.ts`、`dashboard.ts`、`commands.ts` 机制保持不变；移动端有自己的一套路由和标签页，`dashboard.ts` 的数据部分两边共用。
- 边界检查（ESLint 的导入规则，与服务端 `test_architecture.py` 对应）：`app-core` 不导入任何界面库（naive-ui、@ionic/vue）和任何壳的包（@capacitor/*、@tauri-apps/*）；功能代码只通过 `useNative()` 调原生能力。
- 生成类型照旧来自 `make openapi`，两个 App 都不手写接口类型。

### 3.3 移动端界面

- **Ionic Vue**：原生的导航栈、iOS 返回手势、平台样式、安全区、下拉刷新、底部标签栏都是现成的。
- **主题**：颜色继续只在一处定义（coral `#FB9678` 用于操作，cyan `#03C9D7` 表示当前位置，浅色和深色两套），由 `app-core/theme` 导出，再映射到 Ionic 的 CSS 变量和 Naive UI 的主题。图标继续用 `@tabler/icons-vue`。
- **底部标签**：工作台、内容、素材、发布、我的（服务器切换、通知、登录设备、删除账号）。
- **文稿**：仍然只有一个 `DocView`。新增 Tiptap 节点或标记时，在同一次改动里同时修改 `document.py`、`render.py`、`DocView` 和编辑器扩展；移动端自动跟上。

## 4. 服务端改动

### 4.1 设备令牌

- 沿用 `auth_sessions`，新增 `kind`（`browser` / `device`）、`device_name`、`platform`、`app_version`、`last_used_at` 列，配套一个按编号新增的迁移。
- `POST /api/auth/token`：
  - 用户名密码或配对码（见 4.2）换取访问令牌 `tpa_…`（1 小时）和刷新令牌 `tpd_…`（30 天，使用后续期）。前缀避开现有的 `tpk_` 和 `tpr_`。
  - 刷新令牌每用一次就换一个新的。已经换掉的旧令牌再次出现时，视为泄露，吊销这台设备的会话。
- `current_user` 同时接受 `Authorization: Bearer tpa_…`。CSRF 中间件只校验带 `tp_session` Cookie 的请求，Bearer 请求不需要改动。
- 「设置 → 个人 → 登录设备」列出浏览器会话和 App 设备，可以逐个退出。停用用户和重置密码时一并吊销，与现有会话的规则一致。
- 令牌在手机上存进 iOS Keychain 和 Android Keystore，不放 localStorage。
- CORS 只对 App 的来源（iOS `capacitor://localhost`，Android `https://localhost`）开放，`allow_credentials=False`，所以跨源请求只能用 Bearer，不会带上 Cookie。

### 4.2 扫码配对

- 网页「设置 → 个人 → 手机 App」生成配对二维码，内容包括：
  - 服务器地址：`THINGPRISM_PUBLIC_URL`，没有设置时取当前请求的地址；
  - 一次性配对码：5 分钟有效，只能用一次，服务端只存摘要；
  - 桌面版局域网模式下的证书指纹。
- App 扫码后调用 `POST /api/auth/pair` 换取设备令牌，写一条操作记录 `device.paired`。
- 配对码和登录一样限流，防止猜测。

### 4.3 App 内登录

- **密码登录**：`POST /api/auth/token`。
- **第三方登录**：
  1. App 用系统认证会话（iOS `ASWebAuthenticationSession`、Android Custom Tabs）打开 `/api/auth/oauth/{provider}/start?client=app`，同时带上 App 生成的 PKCE challenge。
  2. 提供方回调服务器后，服务器跳转到 `thingprism://auth?code=…`。这个 code 只能用一次，60 秒内有效，绑定发起时的 challenge。
  3. App 用 code 和 verifier 换取令牌。
  自托管服务器的域名不固定，没法预先写进 App 用 Universal Links / App Links，所以用自定义 scheme，并靠 PKCE 防止被别的 App 劫持。
- **iOS 4.8**：App 只用本产品自己的账号体系（密码、扫码配对）时，不需要额外的登录方式。要在 iOS 上显示 Google、GitHub 登录，就必须同时提供一个满足隐私要求的登录方式，一般是「通过 Apple 登录」。
  - 建议：iOS 首版不显示第三方登录按钮。
  - 以后需要时，在 `integrations/oauth` 增加 Apple 提供方。

### 4.4 删除账号

- 新增 `DELETE /api/me`，要求重新输入密码，网页和 App 都可以用。
  - 用户是某个工作区唯一的所有者时，要先转让或删除那个工作区。
  - 唯一的超级管理员不能删除自己。
  - 操作记录保留，操作人显示为「已删除的用户」；会话、设备令牌、个人令牌、第三方绑定一并删除。
- App 的「我的」里始终提供删除入口。只有服务器开放了注册，App 才显示注册入口。

### 4.5 素材上传与缩略图

- **分片续传**：
  1. `POST /api/workspaces/{id}/uploads` 声明大小、类型和 sha256；
  2. `PUT …/uploads/{upload_id}/parts/{n}` 每片 8 MB；
  3. `POST …/uploads/{upload_id}/complete` 校验 sha256，然后走现有的入库流程：按文件头识别类型、写临时文件后原子改名、按 sha256 存放。
  未完成的上传 24 小时后清理。网页和桌面也可以改用这套接口。
- **秒传**：同一工作区里已有相同 sha256 的素材时直接引用，不再上传。不跨工作区判断，避免泄露其他工作区有哪些文件。
- **手机端上传前**（由原生能力层统一处理）：
  - HEIC/HEIF 转 JPEG，服务端继续不收 HEIC；
  - 长边超过设定值（默认 4096 像素）时缩小；
  - 默认去掉 EXIF 里的 GPS 位置，可以在设置里保留；
  - 视频不在手机上转码。
- **缩略图**：`GET …/assets/{id}/thumbnail?w=` 由服务端生成并缓存。服务端需要新增图片处理库（Pillow），桌面 sidecar 也会随之变大。
- **后台上传**：App 切到后台后继续上传，需要 iOS 的后台 URLSession 和 Android 的 WorkManager。首版只在前台上传，靠续传接上。

### 4.6 推送

- 现有通知事件（`audit.subscribe` 在同一事务里写入的个人通知）增加推送通道，与邮件并列。「设置 → 通知」已经按类别分别开关邮件和实时提醒（[notifications.md](notifications.md)），手机推送归入实时提醒这一列。
- 自托管服务器拿不到 App 的 APNs/FCM 凭据（凭据属于 App 的发布方），所以推送要经过 MqttsNet 运营的**中转服务**：
  - 服务器只发送「设备推送令牌、未读数、事件 ID」，不含标题和正文。
  - App 的通知扩展（iOS Notification Service Extension，Android 收到消息时）用 App 保存的设备令牌，向用户自己的服务器取标题再显示，中转服务看不到任何内容。
  - 服务器第一次启用推送时向中转服务注册，得到签名密钥，之后每次推送都签名；中转服务按服务器限流。
  - 推送默认关闭，管理员在设置里开启（`THINGPRISM_PUSH_RELAY`）；文档写明发送了什么。
- 不开推送时：App 在前台用 SSE 实时更新，回到前台时拉取未读。Android 以后可以支持 UnifiedPush（用户自建推送服务）。
- 中转服务是独立部署的小服务，不放进 ThingPrism 镜像。

### 4.7 实时更新

- 先实现架构里计划的 SSE：`GET /api/workspaces/{id}/events`，推送发布任务状态、通知和 AI 任务进度。网页同样受益，可以取代现在的轮询。
- 浏览器的 `EventSource` 不能设置请求头。App 改用基于 fetch 的流式读取，带 `Authorization` 请求头。

### 4.8 接口版本与兼容

- `/api/health` 增加两个字段：
  - `api_level`：整数，每次新增接口时加一；
  - `min_app_version`：服务端要求的最低 App 版本。
- App 内置它需要的最低 `api_level`：
  - 服务器太旧时，提示「请把服务器升级到 X 版本」；
  - App 太旧时，提示去商店更新；
  - 只有某个功能需要更高的 `api_level` 时，只隐藏那个功能，其他照常可用。
- CI 增加合约兼容检查：拿 `contracts/openapi.json` 和上一个发布版的合约对比（例如用 oasdiff），删除接口、删除字段、收紧类型都报错。破坏性改动的顺序是：先新增，等 App 跟上，再在之后的版本里删除。

## 5. 原生能力层

位置：`packages/app-core/native`，功能代码通过 `useNative()` 调用。

```ts
interface Native {
  platform: 'web' | 'desktop' | 'ios' | 'android'
  can(feature: NativeFeature): boolean
  pickMedia(options: { kind: 'image' | 'video' | 'any'; multiple?: boolean; sources?: ('camera' | 'library' | 'files')[] }): Promise<PickedFile[]>
  pickFiles(options: { accept: string[]; multiple?: boolean }): Promise<PickedFile[]>
  scanCode(): Promise<string | null>
  share(item: { title?: string; text?: string; url?: string; files?: PickedFile[] }): Promise<void>
  saveToPhotos(image: Blob): Promise<void>
  secureStore: { get(key: string): Promise<string | null>; set(key: string, value: string): Promise<void>; remove(key: string): Promise<void> }
  unlock(reason: string): Promise<boolean> // Face ID、指纹
  haptic(kind: 'success' | 'warning' | 'light'): void
  openExternal(url: string): Promise<void>
  onIncomingShare(handler: (items: SharedItem[]) => void): () => void
  onDeepLink(handler: (url: URL) => void): () => void
}
```

| 能力 | 浏览器 | 桌面（Tauri） | 手机（Capacitor） |
| --- | --- | --- | --- |
| 选素材 | `<input type=file>`、拖放 | 系统文件对话框、拖放 | 弹出「拍照 / 录像 / 相册 / 文件」；Android 用系统照片选择器 |
| 上传前处理 | 不处理 | 不处理 | HEIC 转 JPEG、缩小、去 GPS、计算 sha256 |
| 扫码 | 不提供 | 不提供 | 相机扫码（配对、以后扫作品链接） |
| 分享出去 | Web Share API，不支持时复制链接 | 复制链接 | 系统分享面板 |
| 分享进来 | 不提供 | 不提供 | iOS Share Extension、Android intent filter |
| 安全存储 | 不需要（Cookie 登录） | 不需要（同源 Cookie） | Keychain / Keystore |
| 通知 | 邮件 | 邮件 | 推送 + 深链 |

规则：

- `can()` 为假时，界面不显示入口，而不是点了才报错。
- 权限在第一次用到时才申请，申请前先用一句话说明用途；被拒绝后给出前往系统设置的入口。
- Android 用系统照片选择器，不申请读取全部图片、视频的权限。
- **分享进来**：
  - 文字和链接：新建笔记，或作为「网页链接」资料保存。链接交给服务端的 `integrations/web/fetch.py` 抓取，手机不直接抓取。
  - 图片和视频：放进素材库，可以选择同时新建草稿。
  - 分享扩展里不运行完整界面：文件先写进 App Group 共享目录，再唤起主 App 上传。
- **深链**：形如 `thingprism://w/{workspace}/publishing/{task}`。推送、二维码、分享回执都用这个格式，路由在 `app-core` 里统一解析。
- **离线**（之后做）：离线时的速记先存进本地的加密队列，联网后再提交。冲突沿用现有的草稿头和修订检测。

## 6. 上架与合规

### 6.1 Apple App Store

| 要求 | 做法 |
| --- | --- |
| 4.2 最低功能：不能只是网页壳 | 界面打包在 App 里；首个版本就带相机采集、分享进来、扫码配对和推送 |
| 审核员要能登录试用 | 维护一个演示服务器和审核账号，里面有示例数据，平台接的是模拟平台（`tools/mock-platforms`），并写进审核备注。审核员可能会删掉这个账号，所以要能一键重建 |
| 4.8 登录服务 | iOS 版只提供密码登录和扫码配对；要加 Google、GitHub 登录时，同时加「通过 Apple 登录」（见 4.3） |
| 5.1.1(v) 删除账号 | 在「我的 → 删除账号」里直接完成，不跳到网页，也不要求联系客服（见 4.4） |
| 隐私 | 写清相机、相册、本地网络、通知的用途说明；提供隐私清单（`PrivacyInfo.xcprivacy`）；App 隐私标签如实填写：数据存在用户自己的服务器上，开发者不收集 |
| 出口合规 | 只用系统 HTTPS，`ITSAppUsesNonExemptEncryption` 设为 `NO` |
| 描述与定位 | 说明这是自托管内容工作台的客户端：发布在用户自己的服务器上，通过平台官方接口或用户自己的浏览器环境完成，App 本身不操作任何平台。与产品一致，不出现指纹伪装、过风控之类的说法（方案评审第 3、9 节） |

### 6.2 Google Play

- 个人开发者账号（2023-11-13 之后注册）申请正式发布前，要有至少 12 名测试者连续参加封闭测试满 14 天。以组织身份注册可以免去这一步，但需要邓白氏编码（D-U-N-S）；以 Play 管理中心当时的说明为准。
- 填写数据安全表。目标 API 级别每年要按 Google 的要求提高。
- 使用 Play App Signing；上传密钥只放在 GitHub Actions secrets 里。

### 6.3 中国大陆

- **App Store 中国大陆店面和国内安卓商店都要求 APP 备案**（工信部），备案号要填进 App Store Connect；备案一般需要国内主体。
- **Apple 的合规声明**：Apple 还要求中国大陆在售的 App 在 2027-01-31 前完成合规声明，其中涉及生成式 AI 等受管功能。ThingPrism 的 AI 调用的是用户服务器上配置的模型，但 App 里有 AI 入口，需要如实声明；可能要在中国区版本里先关掉 AI 入口。
- **国内安卓商店**（华为、小米、OPPO、vivo、应用宝）：
  - 资质：APP 备案、软件著作权、隐私政策、个人信息收集清单和第三方 SDK 清单；
  - 上架前的隐私合规检测：同意隐私政策前不能收集任何信息，申请权限前要说明用途；
  - 推送：国内没有 FCM，推送要接各厂商的推送通道，或者只做前台更新。
- 建议先上 App Store 海外区和 Google Play，中国区单独评估。

### 6.4 账号与费用

- Apple Developer Program 每年 99 美元，和 macOS 桌面版的签名、公证共用同一个账号。
- Google Play 开发者账号一次性 25 美元。
- 国内上架要办软著、APP 备案和各商店的开发者认证，多数需要企业资质。

## 7. 构建、发版与维护

- **版本号**：
  - `VERSION` 仍然是唯一来源，`make version-sync` 同步到 `apps/mobile`（iOS 的 `MARKETING_VERSION`，Android 的 `versionName`）。
  - 构建号用 CI 的运行号（iOS 的 `CURRENT_PROJECT_VERSION`，Android 的 `versionCode`），只增不减。
- **CI**（新工作流 `mobile.yml`）：
  - **PR**：
    - 类型检查和单元测试；
    - Playwright 用手机视口测试移动端页面，对接 `e2e/` 的 Docker 服务端和模拟平台；
    - iOS 模拟器和 Android 模拟器上的构建冒烟：启动 App，配对测试服务器，打开工作台。
  - **main 和发版**：
    - iOS 签名后，用 App Store Connect API 密钥上传 TestFlight；
    - Android 生成签名的 AAB，上传 Play 内部测试轨道；
    - 提交审核和正式发布由维护者在两边的后台操作。
  - **密钥**：App Store Connect API 密钥、iOS 分发证书、Android 上传密钥，都只放在 GitHub Actions secrets，由维护者设置。
- **发版顺序**：App 跟随服务端的版本号，但不必每次都发。商店审核要 1–3 天，所以 App 依赖的服务端改动先随镜像发布，App 后发。不用 JS 热更新绕过审核。
- **兼容窗口**：
  - App 支持当前和前两个服务端小版本，靠 `api_level` 保证；
  - 服务端继续支持仍在商店里的 App 版本，靠合约兼容检查保证。
- **写进 `AGENTS.md` 的规则**：
  - 壳里不放业务逻辑；
  - 功能代码只通过 `useNative()` 调原生能力；
  - `app-core` 不导入界面库和壳的包；
  - 改接口先过合约兼容检查。

## 8. 分期

| 里程碑 | 内容 | 完成的依据 |
| --- | --- | --- |
| **P0 服务端与前端准备**（不出 App） | 设备令牌、CORS、扫码配对、删除账号、`api_level`、合约兼容检查、SSE；把共用部分拆进 `packages/app-core`；原生能力层的网页和桌面实现 | 网页功能不变，`make check` 全绿；用 curl 拿到设备令牌后能调用全部接口；配对码过期、重放、被吊销的情况都有测试 |
| **M-A 可用的 App**（TestFlight、Play 内部测试） | Capacitor 工程、扫码配对和密码登录、工作台、作品和平台稿阅读、发布任务与人工处理、素材拍照/相册/文件上传（含 HEIC 转换和续传）、缩略图、删除账号 | 两台真机分别连接 Docker 版和桌面版：拍照上传成功，处理掉一条失败的任务，删除测试账号成功 |
| **M-B 原生体验** | 分享进来、推送（中转服务）、深链、应用锁、远程接管的触控、二维码存相册 | 从相册分享 3 张图，进入一篇新草稿；发布失败后 1 分钟内收到推送，点开直接到那条任务 |
| **M-C 上架** | 演示服务器、隐私清单和标签、商店截图与文案、App Store 与 Google Play 提交 | 两边审核通过 |
| 之后 | 中国区上架、离线速记、带操作按钮的通知、平板布局 | 有需求时 |

P0 的改动对网页和桌面本身也有用：登录设备管理、续传、SSE、删除账号。可以在桌面签名发版之后先做。

## 9. 风险

- **审核以「网页壳」为由拒绝**：界面打包在 App 里，首个版本就带相机、分享、扫码和推送，审核备注里说明这些原生功能。
- **推送中转是新的线上服务**，有运维和隐私成本：默认关闭，不传任何内容；不开时退回前台的 SSE 更新。
- **服务端与 App 版本错位**：靠 `api_level` 和合约兼容检查，功能按级别隐藏，而不是整个 App 不能用。
- **桌面版的局域网连接**：只在用户显式打开开关时才监听局域网，默认仍只监听 `127.0.0.1`；用证书指纹固定和一次性配对码控制谁能连接。
- **维护成本**：两个原生工程、两个商店，每年还有系统大版本和目标 API 级别的升级。壳保持最薄，原生代码只放在插件里；冒烟测试在 CI 里跑，和桌面版一样。
- **平台政策**：产品不做指纹伪装、反检测、验证码识别（方案评审第 3、9 节），App 的描述与之一致。

## 10. 需要维护者确认的决策

1. **壳**：用 Capacitor（建议），还是为了统一工具链用 Tauri 2 移动端。
2. **推送**：由 MqttsNet 运营不含内容的中转服务（建议），还是首版不做远程推送。
3. **首发地区**：App Store 海外区加 Google Play（建议），中国区和国内安卓商店之后单独评估。
4. **iOS 首版的登录方式**：只用密码和扫码配对（建议），还是同时接入 Google、GitHub 和「通过 Apple 登录」。
5. **桌面版「允许手机连接」**：提供，默认关闭（建议）；还是只支持连接 Docker 版。
6. **移动界面库**：Ionic Vue（建议，原生的导航和手势），还是更轻的 Vant。

## 参考

- Apple：[App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/) · [5.1.1(v) 删除账号](https://developer.apple.com/help/app-review/guideline-reference/5-1-1-account-deletion) · [Offering account deletion in your app](https://developer.apple.com/support/offering-account-deletion-in-your-app) · [App Store Connect：App 信息与合规（ICP 备案号）](https://developer.apple.com/help/app-store-connect/reference/app-information/app-and-compliance-information) · [中国大陆合规信息](https://developer.apple.com/help/app-store-connect/manage-compliance-information/view-china-mainland-compliance-information)
- Google Play：[新个人开发者账号的测试要求](https://support.google.com/googleplay/android-developer/answer/14151465)
- Capacitor：[官方插件](https://capacitorjs.com/docs/apis)
- Tauri：[插件列表](https://v2.tauri.app/plugin/) · [移动端插件开发](https://v2.tauri.app/develop/plugins/develop-mobile/)
