# ThingPrism 更新与维护方案

本方案描述 `mqttsnet/thingprism` 的发版、升级和恢复流程。升级要保护三类数据：正在编辑的内容、已保存的修订、已经入队或投递的任务快照。参见[产品蓝图](product-blueprint.md)和[架构](architecture.md)。

方案分两部分。**第一部分立即适用**，覆盖 Docker 镜像。**第二部分**覆盖 Tauri 桌面安装包：未签名构建现在已经可用，签名、公证和自动更新在首个桌面正式版之前落地。

---

## 第一部分：服务端镜像发布（现在）

### 版本

- 根目录 `VERSION` 文件是产品版本的唯一来源。`make version-sync` 把它同步到根目录、`apps/web`、`apps/desktop`、`e2e` 的 `package.json` 和 `server/pyproject.toml`，CI 检查这几处是否一致。
- Git 标签 `vX.Y.Z` 对应一个固定提交。数据库 schema 版本由 Alembic 的 revision 表示。
- `/api/health` 返回产品版本、提交、schema revision 和执行节点状态。

- `0.0.x` 是预览版本：重新发布会覆盖 `0.0.x`、`0.0` 和 `latest` 标签。从 `0.1.0` 起，已发布的版本标签不可变，CI 拒绝重复发布同一版本。

### 镜像仓库

镜像发布在 Docker Hub：[`mqttsnet/thingprism`](https://hub.docker.com/r/mqttsnet/thingprism)，平台 linux/amd64 和 linux/arm64。`deploy/compose/` 下的两个 compose 文件默认使用 `mqttsnet/thingprism:latest`，生产环境用 `THINGPRISM_IMAGE` 固定到版本或 digest。

发布流程在 `.github/workflows/release.yml`，需要两个仓库 Secret：

| Secret | 内容 |
| --- | --- |
| `DOCKERHUB_USERNAME` | Docker Hub 用户名或组织成员账号 |
| `DOCKERHUB_TOKEN` | Docker Hub 访问令牌（Account settings → Personal access tokens），权限 Read & Write，范围限定到 `mqttsnet/thingprism` |

触发方式：推送 `vX.Y.Z` 标签（标签必须等于 `VERSION`，会同时创建 GitHub Release）；或在 Actions 页面手动运行 Release，发布所选分支上 `VERSION` 的版本，只更新镜像，不建 Release。

### 一次发版

1. **候选构建**：CI 只构建一次前端，打包进多架构镜像（amd64 + arm64），按 digest 推送到 Docker Hub（不带标签），并记录 digest。
2. **候选验证**：在 amd64 和 arm64 上分别拉取候选 digest，跑冒烟测试和浏览器 e2e（SQLite 与 PostgreSQL）。再用 `make upgrade FROM=<上一个已发布的镜像> IMAGE=<候选>` 从它的数据卷升级。全部通过后才继续。
3. **正式发布**：给已验证的 digest 打上 `X.Y.Z`、`X.Y`、`latest` 标签，创建 GitHub Release。发行说明列出镜像 digest、Python 与 Playwright 版本、Chromium 修订号、schema revision、迁移影响和已知问题。
4. **回读**：发布后从公开入口拉取镜像，核对 digest。发现错包时撤下 `latest`，用新版本号发修复版。已发布的版本标签不可变（`0.0.x` 预览版本除外）。

### 升级与维护模式

部署者替换镜像来升级：备份数据卷 → 拉取指定版本或 digest → 重建容器 → 检查健康状态。管理页可以提示有新版本，但不需要也不获取宿主机的 Docker socket。

**服务密钥要和数据一起保管。** 模型和搜索服务的 API Key 用 `THINGPRISM_SECRET_KEY` 加密入库。没有通过环境变量或 `THINGPRISM_SECRET_KEY_FILE` 提供时，服务在 `/data/secret-key` 生成一个，随数据卷备份即可；通过环境变量或密钥文件提供时，要和部署配置一起保存。只恢复数据而换了服务密钥，已保存的 API Key 无法解密，设置页会提示管理员重新填写，作品和资料不受影响。

服务启动时发现待执行的迁移，会先进入**维护模式**：

1. 暂停领取新任务，拦截新的发布请求；已排队和定时的任务保持不变。其他窗口能看到维护状态。
2. 等待在途尝试结束。等待超时仍无法确定平台结果的任务，持久化尝试号、通道和最后阶段，转为待核对。
3. 一致性备份：SQLite 使用备份 API，写到 `/data/backups/<时间>-<schema>.sqlite3`；PostgreSQL 在文档中给出 `pg_dump` 步骤，部署者确认后继续。
4. 执行 Alembic 迁移（只向前）。
5. 健康检查：数据库可读、旧修订和快照引用的 Blob 存在、API 与前端版本一致、浏览器运行时可用。全部通过后才恢复调度。升级前已进入提交阶段且回执未知的任务保持待核对。

团队模式下，旧的 `worker` 释放调度租约后，新实例才能开始调度。

**执行节点要和服务端一起升级。** 服务端和执行节点只接受相同的协议版本（`runner/protocol.py` 的 `PROTOCOL`）。协议升级时，旧版执行节点连接会被拒绝并提示升级，它持有的环境上的任务会等到节点升级后再执行。个人模式的「本机」节点在服务进程内，随镜像一起升级。0.0.1 的登录检查把协议升到了 2。

**登录预览版的数据库。** 2026 年 12 月曾有一版 0.0.1 镜像（修订 9a21c910）只带了第三方登录和注册，它把自己的两个迁移编为 0004、0005，与主线的 0004、0005 同号不同义。主线把它们改为 0012、0013。服务启动迁移时，修订号是 0004 或 0005 且已有 `user_identities` 表的数据库就是那一版建的：先退回 0003，再补上主线的 0004–0011；0012、0013 发现表已存在就跳过（`core/migrate.py` 的 `_adopt_sign_in_preview`，`server/tests/test_system.py` 覆盖两种修订）。

### 从旧版导入

旧版的数据目录在 macOS 上是 `~/Library/Application Support/ContentStudio`；用 `STUDIO_DATA_DIR` 改过位置的，以改过的为准。可以把它导入一个已经建好的工作区。导入只读取旧目录，不会修改它。

1. 先退出旧版。旧版还开着时，导入会提示。
2. 把旧目录只读挂进一次性容器，先预演。个人模式：

   ```bash
   docker compose -f deploy/compose/compose.yaml run --rm \
     -v "$HOME/Library/Application Support/ContentStudio:/import:ro" \
     thingprism thingprism import-legacy /import --dry-run
   ```

   团队模式换成 `compose.team.yaml`。有多个工作区时加 `--workspace <ID>`；要以某个成员的身份导入，加 `--as <邮箱>`，默认用所有者的身份。
3. 去掉 `--dry-run` 再执行一次。报告列出每类数据的导入数和跳过数，以及没有导入的内容和原因。再次运行只补新增的记录。
4. 到「平台账号」里逐个重新登录：登录状态（Cookie）不会导入。到「设置 → AI 模型」重新配置模型。

### 回退

- 数据兼容时（未执行迁移，或迁移声明了向后兼容），直接换回旧镜像 digest。
- 迁移改变了旧版无法读取的数据时，换回旧镜像并恢复升级前的备份。如果新版本已经收到投稿或草稿写入，优先发修复版向前修复；需要回退时，由维护者核对差异后再恢复。
- 启动时遇到超出读取能力的 schema，服务拒绝启动，并给出兼容的版本和恢复入口。

### 日常迭代

| 变化 | 开发和发布时一起验证 |
| --- | --- |
| 某个平台改了表单、权限或 API | 每个适配器维护自己的能力表、模拟页面和契约测试。可以单独暂停受影响的平台通道，其他平台照常工作。已提交的任务保留原通道和回执记录。 |
| HTTP 接口或数据库变更 | 提交 OpenAPI 差异、Alembic 迁移，并用上一个稳定版本的数据卷做升级测试。另外维护一个「最早支持直接升级的版本」，每次缩小范围时公开中间升级路径。 |
| Chromium、Playwright 或 Python 运行时变更 | 驱动和浏览器成对锁定，验证环境隔离、资料目录重开、登录和关闭。发行说明单独列出依赖变化。 |
| 用户反馈升级后打不开或无法投稿 | 「设置 → 关于与诊断」显示版本、数据库、schema 和是否待升级。管理员可以导出诊断包（zip）：版本与运行环境、各表条数、执行节点和账号的状态统计、近 30 天的发布结果和最近的问题、最近的警告和错误日志。日志里的网址、邮箱、IP、令牌和密钥会被去掉；包里没有 Cookie、模型密钥、文案、作品标题、账号名和成员邮箱（`server/tests/test_diagnostics.py` 断言）。 |

### 验收演练

| 演练 | 通过条件 |
| --- | --- |
| 相邻版本升级 | 用上一版本的数据卷升级，作品、修订、素材、环境、任务和回执完整。`make upgrade` 自动检查作品、修订、素材字节和加密的模型 Key；上一版本有任务和回执后，把它们加进 `scripts/upgrade_check.py` |
| 容器重建 | 同一数据卷重建后，以上数据完整，执行节点重新登记环境 |
| 已排期和已发布任务的快照 | 从修订 A 创建任务，之后改为 B 并替换原图。升级后向模拟平台执行，只提交 A 的内容；已完成的任务仍显示 A 和原回执 |
| 升级时有在途任务 | 已点发布但回执丢失的任务，升级后保持待核对，模拟平台的外部提交次数仍为 1 |
| 迁移中断、磁盘不足 | 服务拒绝在不一致状态下调度；能从备份恢复；恢复后逐项核对数据 |
| 依赖或单个平台页面变化 | 失败能定位到对应适配器或运行时，其他平台的账号和队列不受影响 |

---

## 第二部分：桌面发行

### 现状（M0 起）

- `.github/workflows/desktop.yml` 在 macOS（Apple silicon、Intel）、Windows x64、Linux x64 上构建：先用 `apps/desktop/scripts/build-sidecar.mjs` 把服务端和前端冻结成 sidecar，再用 `tauri build` 出包（dmg、NSIS 与 MSI、deb/rpm/AppImage），最后用 `apps/desktop/scripts/smoke.mjs` 冒烟：内置服务启动、界面打开、首次初始化待完成、强杀壳后服务端随之退出。安装包作为工作流制品保留，不发布到 Release。
- 本地用 `make desktop-linux` 在 Docker 中构建 Linux 包，并在干净的 Debian 容器里用 Xvfb 冒烟和截图。macOS 和 Windows 需要本机工具链（Rust、uv、Node），命令见 `apps/desktop/README.md`。
- 安装包**没有代码签名**。macOS 包只做 ad-hoc 签名，首次打开需要在「系统设置 → 隐私与安全性」中放行；Windows 会出现 SmartScreen 提示。macOS 包启用 hardened runtime，并通过 `apps/desktop/src-tauri/Entitlements.plist` 关闭库校验：单文件 sidecar 启动时解压出的 libpython 与扩展模块和应用分别签名，不关闭会被系统拒绝加载。改用 Developer ID 签名和公证时保留这一项。
- 应用版本取自 `apps/desktop/package.json`，由 `make version-sync` 与 `VERSION` 保持一致。桌面数据目录与 Docker 的 `/data` 结构相同，迁移和备份规则沿用第一部分。

以下是首个桌面正式版之前要落地的设计约定。

### 参考项目

客户端体验参考 Cockpit Tools 稳定版 `v1.5.9`，构建与发布流程参考提交 `91381e18f275ca2177691a193f7d8a3712e8a6a7`。

| Cockpit Tools 的实现 | ThingPrism 采用的做法 |
| --- | --- |
| 客户端分别处理检查、提醒、跳过此版本、下载和重启；Linux 按安装形态选择路径。[检查与偏好](https://github.com/jlcodes99/cockpit-tools/blob/v1.5.9/src/App.tsx#L2354-L2406) · [更新交互](https://github.com/jlcodes99/cockpit-tools/blob/v1.5.9/src/components/UpdateNotification.tsx#L265-L405) | 提供手动检查、自动检查开关、发行说明、稍后提醒、下载进度和失败原因。下载完成后由用户选择安装时机，更新窗口显示哪些投稿或登录操作仍在进行。 |
| Tauri 配置内置公钥，先查询对应目标的清单，再尝试通用清单。[更新配置](https://github.com/jlcodes99/cockpit-tools/blob/91381e18f275ca2177691a193f7d8a3712e8a6a7/src-tauri/tauri.conf.json#L120-L125) | 使用 ThingPrism 自有公钥、发布地址和系统/架构映射。已发给客户端的清单地址保持不变；以后改格式时，为仍受支持的客户端提供兼容清单。 |
| 版本从一个入口同步，矩阵任务复用已构建的前端，发布先写草稿，最后汇总清单和校验和。[版本同步](https://github.com/jlcodes99/cockpit-tools/blob/91381e18f275ca2177691a193f7d8a3712e8a6a7/scripts/sync-version.js#L9) · [共享前端](https://github.com/jlcodes99/cockpit-tools/blob/91381e18f275ca2177691a193f7d8a3712e8a6a7/.github/workflows/build-matrix.yml#L216) · [发布工作流](https://github.com/jlcodes99/cockpit-tools/blob/91381e18f275ca2177691a193f7d8a3712e8a6a7/.github/workflows/release.yml#L1114-L1274) | 一个标签同时构建三桌面和 Docker，嵌入同一份前端。CI 读取成品中的版本、提交和前端哈希，检查桌面 sidecar 与镜像包含同一版本的后端。 |
| 公开后检查清单版本、签名字段和制品 URL 是否可达；启动阶段有记录，诊断做脱敏。[公开检查](https://github.com/jlcodes99/cockpit-tools/blob/91381e18f275ca2177691a193f7d8a3712e8a6a7/scripts/release/verify_published_updater_manifests.cjs#L90-L166) · [启动诊断](https://github.com/jlcodes99/cockpit-tools/blob/91381e18f275ca2177691a193f7d8a3712e8a6a7/src-tauri/src/modules/diagnostics.rs#L148) | 发布前下载完整更新包，用受支持的旧客户端信任的公钥验签并实际升级。公开后从用户入口回读。故障报告标明失败发生在检查、下载、验签、停服务、迁移还是重启。 |

### 桌面安装与更新

- **签名**：桌面更新签名与操作系统分发签名分别校验。macOS 验 Developer ID 和公证，Windows 按声明的签名身份验证，Linux 按实际包格式验收。签名私钥只在受保护的发布环境中使用。计划换钥时，先用旧密钥签发信任新公钥的过渡版本，并演练仍停留在旧版的恢复安装路径。[Tauri Updater](https://v2.tauri.app/plugin/updater/)
- **安装形态**：Windows 区分架构和安装范围；macOS 检查应用位于可写位置；Linux 的 AppImage 在支持条件下走应用内更新，deb/rpm 交给包管理器。界面显示实际的安装方式和操作入口。
- **下载与安装分开**：更新可以在后台下载，用户继续编辑。准备安装时，各窗口提示把未保存的内容保存为修订，用户可以保存或延期。之后走第一部分的维护模式流程，等原调度器、浏览器资料和数据目录锁释放后再安装。
- **失败处理**：网络中断允许有限重试；签名错误、目标不符或空间不足时停止安装，保留当前版本。
- **桌面专项验收**：三个系统各自验证干净安装、文件选择、下载、外链、子进程回收、双窗口和资料目录重开。Windows 验证目录锁、文件权限、含空格和中文的路径。候选制品缺失、签名损坏、架构错误、公开渠道回读失败时，稳定入口仍指向可用版本。
