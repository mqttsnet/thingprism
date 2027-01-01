# ThingPrism 发版、升级与维护

本文描述 `mqttsnet/thingprism` 的发版、升级和恢复流程。升级要保护的是：用户和他们的登录方式、工作区和成员、账号与加密保存的密钥、号池、代理、窗口、用量和设置。参见[架构](architecture.md)。

本文分两部分。**第一部分**是发版流程和服务端镜像：一次发版同时发布 Docker 镜像和各平台的桌面安装包，统一挂在同一个 GitHub Release 上。**第二部分**是桌面端：未签名的安装包已随每次发版发布，签名、公证和自动更新在首个桌面正式版之前落地。

---

## 第一部分：发版与服务端镜像

### 版本

- 根目录 `VERSION` 文件是产品版本的唯一来源。`make version-sync` 把它同步到根目录、`apps/web`、`apps/desktop`、`e2e` 的 `package.json` 和 `server/pyproject.toml`，CI 检查这几处是否一致。
- Git 标签 `vX.Y.Z` 对应一个固定提交。数据库 schema 版本由 Alembic 的 revision 表示。
- `/api/health` 返回产品版本、提交、数据库类型和 schema revision。

- **每次发布都用新版本号**：已发布的 `X.Y.Z` 不再覆盖，Release 工作流发现版本已存在就拒绝发布。发布前先改 `VERSION` 并 `make version-sync`。这样镜像标签、`/api/health` 的 `version` 和镜像标签 `org.opencontainers.image.version` 都能区分每一次发布。
- **只从 `main` 发布。** `X.Y` 和 `latest` 只能沿 `main` 的提交历史往前走：它们当前指向的提交必须是新提交的祖先，否则拒绝发布。特性分支的镜像不发到 Docker Hub 的任何标签，也不要在本机手动 `docker push` 这三类标签。

> **为什么。** 两个分叉的分支各自发布镜像时，迁移会同号不同义：用户从一边升级到另一边，数据库就打不开。下面的发布规则、迁移规则和启动检查都是为了不让这种事发生。

### 镜像仓库

镜像发布在 Docker Hub：[`mqttsnet/thingprism`](https://hub.docker.com/r/mqttsnet/thingprism)，平台 linux/amd64 和 linux/arm64。`deploy/compose/` 下的两个 compose 文件默认使用 `mqttsnet/thingprism:latest`，生产环境用 `THINGPRISM_IMAGE` 固定到版本或 digest。

镜像由 Release 工作流（`.github/workflows/release.yml`）发布，需要两个仓库 Secret：

| Secret | 内容 |
| --- | --- |
| `DOCKERHUB_USERNAME` | Docker Hub 用户名或组织成员账号 |
| `DOCKERHUB_TOKEN` | Docker Hub 访问令牌（Account settings → Personal access tokens），权限 Read & Write，范围限定到 `mqttsnet/thingprism` |

### 发版流程

一次发版对应一个版本号，用户能装的东西一起验证、一起发布，全部挂在 GitHub Release `vX.Y.Z` 上：

| Release 上的内容 | 来源 |
| --- | --- |
| 发行说明 | 各平台下载表、Docker 镜像（标签、digest、提交、schema revision）、升级方式，以及 GitHub 按合并的 PR 生成的变更列表 |
| macOS 安装包 | `ThingPrism_X.Y.Z_aarch64.dmg`（Apple 芯片）、`ThingPrism_X.Y.Z_x64.dmg`（Intel） |
| Windows 安装包 | `ThingPrism_X.Y.Z_x64-setup.exe`（NSIS，装到当前用户）、`ThingPrism_X.Y.Z_x64_en-US.msi` |
| Linux 安装包 | x64 与 arm64 各一套：`.deb`、`.rpm`、`.AppImage` |
| 没有屏幕的 Linux | `ThingPrism_X.Y.Z_linux-x64.tar.gz`、`ThingPrism_X.Y.Z_linux-arm64.tar.gz`，和取用它们的 `connect.sh`（见下文） |
| `SHA256SUMS.txt` | 以上每个文件的 SHA-256 |
| Docker 镜像 | Docker Hub `mqttsnet/thingprism:X.Y.Z`、`X.Y`、`latest`（linux/amd64、linux/arm64），在发行说明里列出 |

文件名沿用 Tauri 的命名（`产品名_版本_架构`），哪个目标出哪些包由 `scripts/release/desktop-assets.mjs` 统一定义；预发布版本（`X.Y.Z-rc.N`）没有 MSI，WiX 只接受数字的预发布号。

**没有屏幕的电脑。** 两个 `linux-*.tar.gz` 是同一份服务端代码，不带网页，由 Desktop 工作流的 headless 任务用 `deploy/headless/Dockerfile` 在 glibc 2.28 上打包，并在 Debian 10、Ubuntu 20.04、Rocky Linux 8 到最新的系统上各启动一次。`connect.sh` 由 `scripts/release/connect-script.mjs` 在 assets 阶段从模板 `deploy/headless/connect.sh` 生成：填上版本号和这两个文件的 SHA-256，缺一个就不生成。用户运行的那一行由服务器给出，版本就是服务器自己的版本，所以只有发布的构建才给（Release 工作流构建镜像时传 `RELEASED=true`，发布的桌面版同样带标记；自己构建的没有）。`connect.sh` 只从官方地址取：校验值在它里面，换掉脚本就等于换掉校验值。

**发行说明是中英双语的。** Release 工作流写的安装说明、Docker 镜像和升级方式两种语言都有；GitHub 按合并的 PR 生成的变更列表是英文。版本亮点写在 `docs/releases/X.Y.Z.md`，在 release/X.Y.Z 的版本号 PR 里一起提交，工作流把它放在最前面（没有这个文件就只有上面这些）。单独一行的 HTML 注释标出各部分，GitHub 页面上看不到注释，两种语言都显示；ThingPrism 的「发现新版本」只显示读者语言的部分和不分语言的部分，不显示安装说明（它按这台服务的安装方式给出自己的步骤）：

```markdown
<!-- lang:zh-CN -->
## 亮点

- 版本更新提醒：自动检查新版本，按安装方式给出更新步骤
<!-- lang:en -->
## Highlights

- Update reminders: checks for new versions and shows how to update this installation
```

`<!-- lang:<语言标签> -->` 开始一种语言（`zh-CN`、`en`，以后加别的语言照此写），`<!-- lang:* -->` 回到不分语言的部分，`<!-- install -->` 到 `<!-- /install -->` 是安装说明。界面没有的语言按同语种（`zh-TW` 读 `zh-CN`）选，再没有就显示全部。解析在 `integrations/web/releases.py` 的 `split_notes`。

**触发方式（都只认 `main`）：**

- 在 `main` 的提交上推送 `vX.Y.Z` 标签（标签必须等于 `VERSION`）；
- 或在 Actions 页面对 `main` 手动运行 Release 并勾选 **publish**，工作流发布时自己给该提交打 `vX.Y.Z` 标签。

**演练：** 手动运行时不勾选 publish，就是一次完整演练，可以在任何分支上跑，什么都不发布。会阻止发版的问题（不在 `main`、版本已发布等）只报警告。镜像在 amd64 和 arm64 runner 上各自本地构建，不推送 Docker Hub。安装包上传到一个名为 `rehearsal-<运行号>` 的草稿 Release，按 SHA-256 回读后删除。安装包、校验和与发行说明留作这次运行的制品，可以下载试装。改发版流程或打包配置后，先在分支上演练一次再合并。

工作流的各个阶段：

1. **准备（prepare）**：检查来源和版本：提交在 `main` 上，版本没发布过（git 标签和 Docker Hub 上都没有），各处版本号一致，所有迁移都已记入 `released.txt`，`X.Y` 与 `latest` 当前指向的提交是本次提交的祖先。任何一项不满足就停止，后面的阶段都不会开始。
2. **以下四项并行，全部通过才进入发布：**
   - **CI**：在发版提交上重跑完整的 CI 工作流（服务端 SQLite 与 PostgreSQL 测试、前端检查与测试、契约检查、镜像冒烟）。
   - **桌面安装包（desktop）**：调用 Desktop 工作流，在 macOS（Apple 芯片、Intel）、Windows x64、Linux x64 与 arm64 上构建，每个都冒烟：内置服务启动、界面打开、强杀壳后服务端随之退出。Linux 的构建还要通过 WebView 测试：在应用窗口里实际点击新窗口链接、`mailto:` 链接、本机页面链接和下载（见第二部分；Windows 还没跑通，macOS 没有 WebDriver）。然后汇总（assets）：每个目标的安装包必须恰好一个、版本和架构都对、没有多余文件，生成 `SHA256SUMS.txt` 和下载表。
   - **镜像候选（candidate）**：只构建一次前端，打包进多架构镜像（amd64 + arm64），按 digest 推送到 Docker Hub（不带标签），记录 digest。
   - **镜像验证（verify）**：在 amd64 和 arm64 上分别拉取候选 digest，跑冒烟测试（含「运行中备份、恢复到新数据卷」和「库版本不认识时拒绝启动、不写备份」）、浏览器 e2e（SQLite 与 PostgreSQL）和升级演练 `scripts/upgrade-release.sh`：
     - 候选必须原样包含当前 `latest` 的全部迁移文件（在两个镜像里按 SHA-256 比对）；
     - 当前 `latest`，以及 `scripts/upgrade-from.txt` 里每个曾经发布过的镜像，在 SQLite 和 PostgreSQL 上各演练一遍（`scripts/upgrade.sh`，见下文「升级演练」）。Docker Hub 已经删掉的镜像跳过并告警。
3. **发布（release）**，按这个顺序，每一步都回读核对：
   1. 建草稿 Release `vX.Y.Z`，写入发行说明，逐个上传安装包和 `SHA256SUMS.txt`（失败重试）。回读草稿：文件一个不多一个不少，大小和 SHA-256（GitHub 记录的 asset digest）都和构建出来的一致。草稿对用户不可见，这一步失败不影响任何人。
   2. 给已验证的 digest 打上 `X.Y.Z`、`X.Y`、`latest` 标签（预发布版本只打自己的标签），回读每个标签指向的 digest。
   3. 把草稿转为正式发布（正式版标为 Latest，预发布版本标为 Pre-release），这时才创建 git 标签。回读：标签指向发版提交，每个文件都能从公开下载地址取到，公开的 `SHA256SUMS.txt` 与构建出来的一致。
4. **收尾**：把本次发布的 digest 加进 `scripts/upgrade-from.txt`（工作流摘要里给出 digest），以后的每次发布都要能从它升级上来。

**失败与重跑。** 第 3 步之前任何一处失败，什么都没有发布，修好后用新的提交重新发版（版本号还没用掉）。任务没分配到 runner 不是代码问题（多见于 macOS arm64 排队：任务显示 cancelled，一个步骤都没执行，注释写着 not acquired by Runner），不用新提交：等这次运行结束，点「Re-run failed jobs」，只重跑这个任务和后面的 assets、release，已推送的候选镜像和已通过的验证原样保留。第 3 步中途失败时，在 Actions 里「Re-run failed jobs」：发布任务可以重复执行，已有的同版本草稿会删掉重建（发行说明由工作流生成，不要手工预建草稿写说明），已打的镜像标签指向同一 digest，已公开的 Release 只回读不改动。发现错包时撤下 `latest`，用新版本号发修复版。已发布的版本标签和 Release 文件不可变。

**一次发版的操作：**

1. 在 `dev` 上把 `VERSION` 改成没发布过的新版本，`make version-sync`；运行 `make release-migrations` 把本次新增的迁移记进 `released.txt`（见下文「迁移规则」）；一起提交，合并到 `main`。
2. 可选：对 `main` 手动运行 Release，不勾选 publish，先演练一次。
3. 推送标签 `vX.Y.Z`，或对 `main` 运行 Release 并勾选 publish。
4. 等工作流完成，打开 Release 页面核对下载表；把摘要里的 digest 加进 `scripts/upgrade-from.txt`，走 PR 合并。

### 升级

在 compose 文件所在目录执行一条命令，数据原样保留：

```bash
docker compose pull && docker compose up -d
```

然后打开 `/api/health`，`status` 为 `ok` 且 `schema_revision` 等于 `schema_head` 即升级完成。

- **备份**：个人模式（SQLite）下，服务在迁移前自动把数据库备份到数据卷的 `/data/backups/<时间>-<旧 schema>.sqlite3`。没有待执行的迁移就不备份；迁移失败后反复重启也只保留一份（内容没变就不再复制）。团队模式（PostgreSQL）不自动备份，请先用 `pg_dump` 或 `thingprism backup`（见「备份与恢复」）。备份写不进去（磁盘满、文件夹不可写）时不升级：服务说明原因，以退出码 3 停止，数据库没有变。
- **迁移是一个整体。** 所有待执行的迁移在一个事务里完成。中途失败、被强制结束或断电，数据库都和升级前一样：服务输出原因、该怎么做和备份的位置，以退出码 3 停止；原因消除后再启动，会从头执行。旧版本也仍能直接打开它。
- **不支持降级。** 新版本迁移过的数据库，旧镜像读不了。要回到旧版本，换回旧镜像并恢复升级前的备份。
- **兼容承诺**：从 0.1.0 起，任何一个已发布的版本升级到更新的版本都受支持，迁移按顺序补齐。每次发布都会用上一个 `latest` 和 `scripts/upgrade-from.txt` 里的镜像做升级演练。功能和接口在 0.x 期间仍可能调整，数据升级不在此列。

**其他安装方式：**

| 安装方式 | 怎么更新 |
| --- | --- |
| Docker 镜像（`docker run`） | `docker pull mqttsnet/thingprism:latest`，用原来的参数和同一个数据卷重建容器 |
| 从源码构建（`make image && make up`） | 在代码目录执行 `make update`（即 `scripts/update-source.sh`）：取回发布标签，切换到最新的正式版（`TAG=vX.Y.Z` 指定版本，脚本加 `--preview` 包括预览版），重新构建镜像，个人模式正在用这个镜像时直接重启 |
| 源码直接运行（`thingprism all`） | `scripts/update-source.sh --native`：切换版本后 `uv sync` 并重新构建前端，按提示重启 |
| 桌面版 | 下载对应系统的安装包覆盖安装，数据目录不变（见第二部分） |

`update-source.sh` 只沿发布往前走：本地有未提交的改动、检出的提交已经比目标版本新、或分支上有发布里没有的提交时，它停下并说明原因，不切换（那样的库可能有目标版本不认识的迁移）。数据不在代码目录的受版本管理部分：镜像在数据卷里，直接运行时在 `THINGPRISM_DATA_DIR`（默认是运行目录下的 `.data/`，已被 `.gitignore` 忽略）。用下载的源码压缩包运行的，把新版本解压到新目录，再把旧目录的 `.data/` 移过去，或把 `THINGPRISM_DATA_DIR` 指向原来的位置。`make image` 构建的镜像标记为 `THINGPRISM_DEPLOYMENT=source`，更新提示据此给出 `make update`，Release 工作流发布的镜像是 `docker`。

### 备份与恢复

超级管理员在「设置 → 备份」里管理备份：每天自动备份一次，保留 14 天，也可以立即备份、下载（用密码加密）和恢复。页面上的恢复在 SQLite 和 PostgreSQL 上都可以：服务核对备份后以退出码 86 结束，由 Docker 的 `restart: unless-stopped` 或桌面应用重新启动，在打开数据库之前完成恢复；原来的数据留在 `backups/before-restore-<时间>/`（PostgreSQL 是 `before-restore-<时间>.tar.gz`），所有人要重新登录。没有设置自动重启的容器要手动启动。

命令行做同样的备份。`thingprism backup` 把整个安装写进一个 `.tar.gz`，服务不用停（`server/src/thingprism/backup.py`）：

- **包括**：数据库的全部表，从同一时刻的快照读出（SQLite 先用备份 API 复制一份，PostgreSQL 用可重复读的只读事务）；服务在数据目录里生成的服务密钥（`/data/secret-key`）。
- **不包括**：订阅账号的登录。登录由官方程序保存在各台电脑上、每个账号自己的目录里，只有一份；复制出去再各自续期，两边都会退出。换电脑后在「账号」里重新登录一次。通过 `THINGPRISM_SECRET_KEY` 或 `THINGPRISM_SECRET_KEY_FILE` 提供的密钥（和部署配置一起保管）、迁移前的自动备份和日志也不在里面。
- 每张表按行写成中立的格式（UUID 和时间写成文本，JSON 原样保留），不是 SQLite 或 PostgreSQL 的数据库文件，所以两种数据库的备份可以互相恢复，个人模式的数据也能这样搬到团队模式。
- 数据库的结构版本要和执行备份的程序一致，所以用正在运行的那个版本执行（`docker compose exec` 就是）。
- 备份文件含有解开 API Key、代理密码、邮件密码和两步验证密钥所需的一切，权限是 0600，要像数据卷一样保管。默认写在数据卷的 `backups/` 里，数据卷坏了它也一起没了，要复制到别的机器或存储上。

```bash
# 在 compose 文件所在目录：直接写到本机的文件
docker compose exec -T thingprism thingprism backup -o - > thingprism-backup.tar.gz

# 或者写进数据卷，再复制出来
docker compose exec thingprism thingprism backup
docker compose cp thingprism:/data/backups/<文件名> .
```

选项：`-o <文件或文件夹>` 指定位置（`-` 写到标准输出）；`--without-secret-key` 不带生成的密钥（恢复时要把 `THINGPRISM_SECRET_KEY` 设成它）。

`thingprism restore <文件>`（`-` 从标准输入读）把备份恢复到一个**没有数据的安装**：新的数据卷、新建的 PostgreSQL 数据库，或者只启动过、还没初始化的服务。

```bash
docker compose stop thingprism
docker compose run --rm -T thingprism thingprism restore - < thingprism-backup.tar.gz
docker compose up -d
```

- **先停服务。** 服务运行时持有数据目录里的 `server.lock`，恢复会拒绝执行；恢复期间启动的服务会等它结束。Windows 上没有这把锁，桌面版要先退出应用。
- **先核对再动手。** 备份的格式、来自哪个版本、结构版本这个程序认不认识（比它新或来自别的开发分支的备份会被拒绝，并说明用哪个版本恢复）、服务密钥对不对，都在写入任何东西之前检查。
- **读完再替换。** 先按备份时的结构版本建表，载入全部数据，核对每张表的行数，之后才替换：SQLite 写进旁边的新文件，最后改名；PostgreSQL 在一个事务里完成。备份文件不完整（没下载完、被截断）时什么都不改。之后像普通升级一样迁移到当前版本，所以 0.1 起的备份可以直接恢复到更新的版本。
- **已有数据时。** 个人模式（SQLite）加 `--replace`：现有的数据库先挪到 `backups/before-restore-<时间>/`，不删除。PostgreSQL 也一样，现有的数据先备份成 `backups/before-restore-<时间>.tar.gz`，再在一个事务里换掉；只动 ThingPrism 自己的表。
- **回到旧版本。** 加 `--no-upgrade`：数据库停在备份时的结构，给做出它的那个版本用。不加的话恢复之后像平常一样升级到当前版本。
- **恢复后所有人要重新登录**，命令行和页面上都是：备份里的登录会话不带回来，否则之后退出过的会话会重新有效。
- **服务密钥。** 备份带着密钥、部署又没有另外配置时，密钥恢复到 `/data/secret-key`。配置了密钥（环境变量或密钥文件）时，它必须和备份时的一致，否则拒绝恢复并说明原因。确实要换密钥恢复时加 `--ignore-secret-key`：之后 API Key、代理和邮件密码要重新填写，两步验证要重新开启（恢复码仍可用），其他数据不受影响。
- **桌面版。** 退出应用，用安装包里的服务程序执行同样的命令（macOS 是 `ThingPrism.app/Contents/MacOS/thingprism-server`），`THINGPRISM_DATA_DIR` 设为应用的数据目录（见 [apps/desktop/README.md](../apps/desktop/README.md)）。

**设置 → 备份**（超级管理员，`modules/backups`）是同一份备份的页面：

- **每天一份。** 默认开启：服务器时间 03:30，那时没开着就在之后第一次启动时，写到数据目录的 `backups/daily/`，保留 14 天；迁移前的自动备份也列出来，不算在内。写之前先看磁盘有没有数据库三倍大的空间；写完从头读到尾，读得通才算数，之后才删旧的。没成功时页面写明原因。
- **下载的文件是锁着的**：`.tpb`，用下载时设的密码加密（Argon2id、AES-256-GCM），下载和恢复前都要再输一次自己的密码。`thingprism restore` 不认这种文件，在页面上「从文件恢复」。
- **恢复要重启服务。** 页面核对备份后写下 `restore.json`，服务以退出码 86 结束，下次启动时在打开数据库之前恢复（`restarting.py`）。桌面版看到 86 会自己再启动；Docker 靠重启策略（compose 和 README 里的命令都有 `restart: unless-stopped`），没有重启策略或手动运行的，要自己再启动一次。中途被结束会在下次启动时重来，两次都没完成就放回原来的数据。PostgreSQL 的数据在一个事务里换过去，事务里带着这次恢复的记号：看到记号就不再重来，只补上服务密钥，否则旧数据的那份备份会被新数据盖掉。
- PostgreSQL 上页面只备份，恢复用上面的命令。

### 更新检查与提醒

服务端按超级管理员设置的周期（每天、每周或只手动）读取 GitHub Releases（`https://api.github.com/repos/mqttsnet/thingprism/releases`），找出所选渠道（正式版，或包括 `-rc` 的预览版）上最新的版本，和自己的版本比较。服务端从不自己安装更新：不需要也不获取宿主机的 Docker socket，桌面版也不替用户运行安装包。

- **语言**：这些界面按浏览器（桌面版是系统）的语言显示中文或英文，发行说明按上文「发行说明是中英双语的」挑读者语言的部分。
- **在哪里看到**：有新版本时，超级管理员在「设置」入口和「关于」旁边看到一个小点，不弹窗、不占横幅。「设置 → 关于」里有版本、立即检查、发行说明，以及这台服务对应的更新方式：Docker 和源码给出命令，桌面版可以下载并重启更新，或按系统和架构给出安装包。系统通知订阅 `updates.service.on_new_release`，每个更新的版本只通知一次（记在 `update_state.announced_version`），跳过的版本不通知。
- **周期与多进程**：检查结果和设置存在 `update_state` 单行表里。到期的检查由一个进程用条件更新领取（5 分钟租约），团队模式多个进程也只请求一次。新装的服务启动 1 分钟后第一次检查；失败的检查 1 小时后重试，界面显示原因（网络不通、GitHub 限流等），保留上一次的结果。手动检查 10 秒内重复点只返回刚才的结果。
- **请求的内容**：只发一个带 `User-Agent: ThingPrism/<版本>` 的 GET，不带任何安装或用户信息。
- **部署者的开关**：`THINGPRISM_UPDATE_CHECK=false` 完全关闭检查（内网或离线环境），`THINGPRISM_UPDATE_URL` 换成镜像的发行列表（GitHub Releases API 格式）。`THINGPRISM_DEPLOYMENT`（`docker`、`desktop`、`source`）决定给出哪种更新方式，镜像和桌面版自动设置。
- **官方工具的新版本**（`devices/newest.py`）：同一个开关和周期也管 Codex、Claude Code 这些工具。固定的安装命令从哪里装，就问哪里有没有更新的版本：npm registry（`THINGPRISM_NPM_REGISTRY_URL` 可以换成镜像），一天最多一次，加上有人按「重新扫描工具」时。请求里只有包名和 ThingPrism 的版本；只要有一台电脑装了其中一个就问全部，看不出装了哪些。结果只写在「电脑」详情里那个工具旁边，不通知、不计数；说之前先请那台电脑再看一次，免得用户已经自己升级。版本号比不出先后时不下结论。
- **更新之后**：每个 API 响应带 `X-ThingPrism-Version`。已经打开的页面发现服务端版本变了，在顶部提示「刷新页面」，不会用旧页面的代码继续调新接口；服务重启的那几秒显示「正在重新连接」并自动探测；旧页面按需加载的文件在新版本里已不存在时自动刷新一次。新版本第一次打开时提示「已从 vA 更新到 vB」，可以查看更新内容。
- **其他电脑**：配对的电脑和服务端版本不同、协议也不同时连不上，「电脑」页会说明。先升级服务端，再升级那台电脑上的 ThingPrism。

### 启动时的 schema 检查

服务每次启动、迁移之前先核对数据库，任何写入或备份之前就做：

1. 数据库的 revision 必须是本镜像认识的迁移。不认识的（被更新的版本迁移过，或者来自别的分支），服务不启动，只输出一段说明后退出（退出码 3），例如：

   ```text
   Database schema revision '0063' is not part of this build's migration history (head 0052).
   The database (sqlite:////data/thingprism.db) was migrated by a newer build.
   ThingPrism is not starting, to protect your data. Downgrades are not supported. Either:
     - run ThingPrism 0.2.0, commit 1a2b3c4 (the build that last migrated this database); or
     - restore a backup from before that build migrated it: /data/backups/20270110T020000Z-0052.sqlite3 (newest of 2 in /data/backups).
   ```

2. 数据库在 `thingprism_migrations` 表里记着每个 revision 当初执行的是哪个迁移文件、文件的 SHA-256（和 `released.txt` 的算法相同，换行统一按 LF 算），以及是哪个版本记录的。同一个编号在本镜像里是另一个迁移，或者文件名相同但内容不同（「同号不同内容」），同样拒绝启动并说明，不会悄悄当成同一个迁移继续。这张表由迁移程序维护，不属于模型；在它出现之前建的库，第一次由新版本启动时补记。

compose 的 `restart: unless-stopped` 会让被拒绝的容器反复重启，每次都只是输出同一段说明，不写数据、不做备份。按提示换回对应的镜像，或恢复备份即可。

**服务密钥要和数据一起保管。** API Key、代理密码、邮件密码和两步验证密钥用 `THINGPRISM_SECRET_KEY` 加密入库。没有通过环境变量或 `THINGPRISM_SECRET_KEY_FILE` 提供时，服务在 `/data/secret-key` 生成一个，`thingprism backup` 会把它一起备份；通过环境变量或密钥文件提供时，要和部署配置一起保存。只恢复数据而换了服务密钥，已保存的密钥和密码就无法解密，要重新填写。

发现待执行的迁移时，服务在开始接受请求之前依次做：

1. 备份：SQLite 用备份 API 写到 `/data/backups/<时间>-<schema>.sqlite3`；PostgreSQL 由部署者事先用 `pg_dump` 备份。
2. 在一个事务里执行全部 Alembic 迁移（只向前），SQLite 之后检查外键。
3. 记录执行过的迁移和版本，然后才启动。

失败时什么都不留下，输出类似这样的说明，退出码 3：

```text
The database could not be upgraded from schema 0052 to 0060: database or disk is full
The database is as it was before. ThingPrism is not starting. Either:
  - remove the cause, such as a full disk, and start it again; or
  - go on with ThingPrism 0.1.0, commit 3c4c8f5 (the version you had), which still reads it.
A copy from before the upgrade is in /data/backups/20270110T161130Z-0052.sqlite3.
```

**其他电脑上的 ThingPrism 要和服务端一起升级。** 服务端和各台电脑只接受相同的协议版本（`runner/protocol.py` 的 `PROTOCOL`），不同时拒绝连接并说明原因。服务自己所在的电脑由服务进程内置的 runner 管理，随服务一起升级。

### 迁移规则

数据库 schema 只能向前迁移，而且所有人共用一条迁移历史：

- **编号连续，只有一个 head。** 迁移文件按 `0001_…`、`0002_…` 编号，一个编号一个文件。两个分支各自加了迁移、都用了下一个号时，后合并的那个要先把自己的迁移挪到对方之后、重新编号（文件名、`revision`、`down_revision`），再合并。`server/tests/test_migrations.py` 检查单一 head 和连续编号，CI 在每个 PR 上运行。
- **已发布的迁移不可改。** `server/src/thingprism/migrations/released.txt` 列出所有已发布镜像里的迁移文件和 SHA-256。列在里面的文件不能修改、改名或删除，编号也不能挪作他用；要改 schema 就加新的迁移。测试会比对哈希。发布前 `make release-migrations` 把新迁移追加进去并提交；Release 工作流发现有没记入的迁移就拒绝发布，还会和当前 `latest` 镜像里的迁移文件逐个比对。
- **不要用特性分支的镜像去跑真实数据。** 特性分支的迁移编号在合并前还可能变；它建的库会被 `main` 的镜像识别为「另一条线」而拒绝启动。
- **开发中改了已经执行过的迁移，要重建本地库。** 数据库记着迁移文件的 SHA-256，迁移在本地库上执行后再改它，本地服务会按「同号不同内容」拒绝启动：那个库的 schema 是按旧内容建的。删掉开发库重新迁移即可。

### 回退

- 数据兼容时（未执行迁移，或迁移声明了向后兼容），直接换回旧镜像 digest。
- 迁移改变了旧版无法读取的数据时，换回旧镜像并恢复升级前的备份：SQLite 用 `/data/backups/` 里最近的一份替换 `/data/thingprism.db`（连同 `-wal`、`-shm` 一起删掉再复制），PostgreSQL 用 `pg_dump` 的文件恢复到空的数据库，或者用 `thingprism restore --replace --no-upgrade` 恢复自动备份。升级之后写入的数据不在备份里。
- 启动时遇到超出读取能力的 schema，服务拒绝启动，并给出上次迁移它的版本和最新的备份位置（见「启动时的 schema 检查」）。

### 日常迭代

| 变化 | 开发和发布时一起验证 |
| --- | --- |
| 某个厂商的工具或接口变了 | 每个厂商在 `integrations/providers/<id>/` 有自己的目录和测试，改动不影响其他厂商。解析用匿名样本测试，登录和启动用 `server/tests/fake_tools` 里的替身测试。 |
| HTTP 接口或数据库变更 | 提交 OpenAPI 差异、Alembic 迁移，并用上一个稳定版本的数据卷做升级测试。另外维护一个「最早支持直接升级的版本」，每次缩小范围时公开中间升级路径。 |
| Python 运行时变更 | 镜像、`uv.lock` 和桌面 sidecar 一起换，重跑冒烟和升级测试。发行说明单独列出依赖变化。 |
| 用户反馈升级后打不开 | 先看服务日志：启动检查会说明原因和处理办法。「设置 → 关于」显示版本和更新情况；管理员可以在「设置 → 日志」导出诊断包（zip）：版本与运行环境、各表条数、最近的警告和错误。网址、邮箱、IP、令牌和密钥会被去掉（`server/tests/test_diagnostics.py` 断言）。 |

### 检查在什么时候跑

| | 服务端、网页、接口契约、镜像 | 浏览器测试 | 桌面版（五个系统）和手机应用 |
| --- | --- | --- | --- |
| PR 进 `dev` | 跑，十分钟以内，全在 Linux 上 | 不跑 | 不跑 |
| PR 进 `main` | 跑 | 跑 | 改动涉及时跑 |
| 合并后的 `main` | 跑 | 不跑，PR 上刚跑过 | 不跑，PR 上刚跑过 |
| 发版 | 跑 | 跑 | 跑 |

改动桌面外壳、手机应用或安装包时，不必等到进 `main`：在自己的分支上手动跑一次 `gh workflow run desktop.yml --ref <分支>`（或 `mobile.yml`）。浏览器测试在本机跑 `make image && make e2e`。

### 验收演练

| 演练 | 通过条件 |
| --- | --- |
| 升级演练 | `scripts/upgrade.sh <旧镜像> <新镜像> [personal\|team]`，`make upgrade-release` 对 `latest` 和 `scripts/upgrade-from.txt` 里的每个镜像在 SQLite 和 PostgreSQL 上各跑一遍：旧镜像里把人们会留下的东西各做一份（用户和角色、邀请、账号和密钥、号池、代理、网关的应用和请求、连接的电脑、窗口、技能·MCP、设置、用量）；新镜像的迁移中途被强制结束、没有空间备份、被挡住三次，数据库都和原来一样，说明看得懂；之后正常升级，旧版本接口显示过的每个字段逐项比对，密码、两步验证、应用的密钥和电脑的连接都能用，也能写入；最后用升级前的备份回到旧镜像，逐项还在。容器所在的网络连不到外面。升级后本来就会不同的字段写在 `scripts/upgrade_check.py` 的 `MOVES`，迁移有意删掉的表写在 `GONE_TABLES`；新版本多了能保存的东西时，在 `_fill` 里补上 |
| 库来自更新的版本或别的分支 | 服务只输出一段说明并退出（退出码 3），反复重启不写备份（`scripts/smoke.sh`、`server/tests/test_migrations.py`） |
| 容器重建 | 同一数据卷重建后，用户、账号、号池和加密的 API Key 都能用（`e2e/tests/survived.spec.ts`） |
| 备份与恢复 | 运行中的服务备份后恢复到新的安装，每张表的每一行和加密的密钥都能用；SQLite 和 PostgreSQL 之间互相恢复；截断的备份、比程序新的备份、密钥不对、服务还在运行时都拒绝并且不改动数据（`server/tests/test_backup.py`，SQLite 和 PostgreSQL 都跑；镜像里的命令由 `scripts/smoke.sh` 检查） |
| 迁移中断、磁盘不足 | 数据库和升级前一样，服务以退出码 3 停止并说明原因，再次启动能继续（`server/tests/test_migrations.py`、`scripts/upgrade.sh`） |
| 单个厂商出错 | 一个厂商的目录加载失败或接口变了，其他厂商不受影响（`server/tests/test_provider_rules.py`） |

---

## 第二部分：桌面发行

### 现状（M0 起）

- `.github/workflows/desktop.yml` 在 macOS（Apple silicon、Intel）、Windows x64、Linux x64 与 arm64 上构建：先用 `apps/desktop/scripts/build-sidecar.mjs` 把服务端和前端冻结成 sidecar，再用 `tauri build` 出包（dmg、NSIS 与 MSI、deb/rpm/AppImage），最后用 `apps/desktop/scripts/smoke.mjs` 冒烟：内置服务启动、界面打开、首次初始化待完成、强杀壳后服务端随之退出。往 `main` 的 PR 和发版会跑，往 `dev` 的 PR 不跑（见「检查在什么时候跑」）；安装包按发版时的文件名作为工作流制品（`desktop-<目标>`）保留。
- **WebView 测试**（`apps/desktop/scripts/webview.mjs`）：冒烟只证明应用能启动，曾经冒烟全绿，但所有在新窗口打开的链接点了都没反应。所以 Linux（x64、arm64）的构建在冒烟之后，再通过 WebDriver（`tauri-driver` 加 WebKitWebDriver）在首次运行的初始化页上实际点击，要求：页脚的 `target="_blank"` 链接和点击触发的 `window.open()` 各交给系统打开程序恰好一次，应用不开自己的窗口、页面不动；`mailto:` 链接交给系统打开程序；指向本机服务（`http://127.0.0.1:<端口>`）的 `target="_blank"` 链接在应用窗口里打开、不交给系统；从服务端下载的文件保存到「下载」文件夹，同名再下载一次存成 ` (1)`，页面里生成的文件（恢复码那种）也保存到那里，每次页面都收到 `thingprism:download` 事件里的文件名和路径并显示文件名。应用本身不为测试做任何改动：测试只在应用的环境里把系统打开程序换成记录地址的 `xdg-open` 替身，排在 `PATH` 最前（`open` crate 第一个尝试它）；「下载」文件夹（通过 `XDG_CONFIG_HOME` 下的 `user-dirs.dirs` 指定）、WebView 数据和日志都放在临时目录。`tauri-driver` 的版本写在 `desktop.yml` 和 `apps/desktop/linux/Dockerfile` 两处，保持一致。
  - **macOS 不跑**：WKWebView 没有 WebDriver，只有冒烟和安装测试。
  - **Windows 暂时不跑**（PR、`main` 和发版都不跑），只有冒烟和安装测试。第一次在 `windows-2025` runner 上跑时，tauri-driver 让 msedgedriver 自己启动应用，应用和页面都起来了，msedgedriver 却连不上它的 WebView2（`session not created: DevToolsActivePort file doesn't exist`）。脚本改成自己启动应用，用环境变量打开 WebView2 的远程调试（`WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=…`）并给它单独的数据目录（`WEBVIEW2_USER_DATA_FOLDER`），再让 msedgedriver 用 `debuggerAddress` 附加上去（微软 WebView2 WebDriver 文档里的 attach 方式）；系统打开程序换成用 `apps/desktop/scripts/webview-opener.rs` 编译的 `powershell.exe`（`open` crate 在 Windows 上用 PowerShell 打开地址，地址放在 `OPEN_RS_TARGET`）。这条路还没在 runner 上跑通过，所以只在手动运行 Desktop 工作流并勾选 `webview-windows` 时才跑。跑通之后，把 `desktop.yml` 里 WebView test 步骤的 `if:` 改成 Windows 也跑，PR 和发版就都会检查。
  - 在 macOS 和 Windows 上，改动壳处理新窗口、导航或下载的代码时，要在真机上手动点一遍。

  | | 构建冒烟 | 构建的 WebView 测试 | 安装后冒烟（Installers） |
  | --- | --- | --- | --- |
  | macOS（Apple 芯片、Intel） | 有 | 没有（无 WKWebView 的 WebDriver） | dmg |
  | Windows x64 | 有 | 暂时没有（只在手动勾选 `webview-windows` 时跑） | setup.exe、msi |
  | Linux x64、arm64 | 有 | 有（WebKitWebDriver） | deb、rpm、AppImage |

- 每次构建之后，`.github/workflows/installers.yml` 把每个安装包按用户的方式装到干净的机器上再启动（`apps/desktop/scripts/installed.sh`）：dmg 拷进 `/Applications` 并按下载文件过一遍 Gatekeeper，Windows 两种安装包静默安装，deb 和 rpm 在干净的 Ubuntu 24.04、Debian 12、Fedora 42 容器里安装，AppImage 直接运行。冒烟还要求强杀壳之后服务端进程真正退出；服务端在壳消失后最多给关闭流程 15 秒，超时就把各线程调用栈写到数据目录的 `shutdown-timeout.txt` 并直接退出。发版只会带上装得上、启动得了的安装包。要检查已经发布的版本，手动运行 Installers 工作流并填版本号。
- 发版时 Release 工作流调用同一个 Desktop 工作流，把各平台安装包和 `SHA256SUMS.txt` 挂到 GitHub Release 上（见第一部分「发版流程」）。
- 本地用 `make desktop-linux` 在 Docker 中构建 Linux 包，并在干净的 Debian 容器里装好 deb，用 Xvfb 冒烟、截图，再跑 WebView 测试。macOS 和 Windows 需要本机工具链（Rust、uv、Node），命令见 `apps/desktop/README.md`。
- **macOS 签名和公证**。仓库配好下面五个 Apple secrets 后，Desktop 工作流用 Developer ID 给应用签名，由 Tauri 提交公证并装订票据，再对 dmg 签名、公证、装订（`apps/desktop/scripts/macos-signing.sh`）；安装测试随即要求 Gatekeeper 接受下载的 dmg 和应用，票据都已装订。没配时应用只有 ad-hoc 签名，从浏览器下载的副本会被 Gatekeeper 拦下，要到「系统设置 → 隐私与安全性」点「仍要打开」，或在终端执行一次 `xattr -dr com.apple.quarantine /Applications/ThingPrism.app`；这种包安装测试只给警告，**Release 工作流拒绝发布**（`require-signed`），除非运行时勾选 `unsigned-macos`：发布说明随之换成手动放行的步骤。排练不受限。五个 secrets 只配一部分会直接报错，因为签了名但没公证的应用照样被拦。macOS 包启用 hardened runtime，并通过 `apps/desktop/src-tauri/Entitlements.plist` 关闭库校验：单文件 sidecar 启动时解压出的 libpython 与扩展模块和应用分别签名，不关闭会被系统拒绝加载，签名后也要保留这一项。
- Windows 安装包**没有代码签名**，会出现 SmartScreen 提示。
- 应用版本取自 `apps/desktop/package.json`，由 `make version-sync` 与 `VERSION` 保持一致。桌面数据目录与 Docker 的 `/data` 结构相同，迁移和备份规则沿用第一部分。
- 更新提醒和服务端共用第一部分的「更新检查与提醒」：sidecar 设置 `THINGPRISM_DEPLOYMENT=desktop`，「发现新版本」按本机系统和架构给出 Release 上对应的安装包。macOS、Windows 和 Linux AppImage 还能在对话框里点「立即更新」，由应用自己下载、验签、停服务、覆盖安装并重新启动（Tauri updater）；deb、rpm 和应用内更新失败时仍下载安装包覆盖安装。更新包用单独的更新签名密钥签名（和 Developer ID 证书无关），配置见下文「配置更新签名密钥」，做法见「桌面安装与更新」。

### 配置 macOS 签名（仓库管理员操作一次）

前提是加入 Apple Developer Program（个人或组织，每年 99 美元）。证书和密码只存进 GitHub Actions secrets，不进代码、不发给别人。

1. **证书**：在装了 Xcode 的 Mac 上打开 Xcode → Settings → Accounts，登录开发者账号，选中团队后点 Manage Certificates，用「+」新建 **Developer ID Application**。也可以在 developer.apple.com 的 Certificates 页面用 CSR 创建后双击安装。
2. **导出**：打开「钥匙串访问」，在「我的证书」里找到 `Developer ID Application: …`，连同下面的私钥一起导出为 `.p12`，设一个导出密码。
3. **App 专用密码**：在 account.apple.com → 登录与安全 → App 专用密码 生成一个，公证用它登录，不用 Apple ID 本身的密码。
4. **Team ID**：developer.apple.com/account → Membership details 里的 10 位团队 ID。
5. **写入 secrets**：在仓库目录执行下面的命令。`gh secret set` 不带值时会提示输入，值不会留在命令历史里。也可以在 GitHub 仓库的 Settings → Secrets and variables → Actions 页面手动添加。

   ```bash
   base64 -i DeveloperID.p12 | gh secret set APPLE_CERTIFICATE
   gh secret set APPLE_CERTIFICATE_PASSWORD   # .p12 的导出密码
   gh secret set APPLE_ID                     # 开发者账号的 Apple ID 邮箱
   gh secret set APPLE_PASSWORD               # 第 3 步的 App 专用密码
   gh secret set APPLE_TEAM_ID                # 第 4 步的 Team ID
   ```

6. **验证**：在任意分支手动运行一次 Release（不勾 publish）或 Desktop 工作流。两个 macOS 构建日志里出现 `Signing as: Developer ID Application: …` 和 dmg 的 `status: Accepted`，Installed 里两个 dmg 任务通过，说明签名和公证都生效了。之后发版时 Release 会强制检查这一点。

证书过期（5 年）或换团队时，按 1–5 重新生成并覆盖 secrets 即可。

### 配置更新签名密钥（仓库管理员操作一次）

**已于 2026-12-12 配好**：两个 secrets 已写入，公钥已提交，私钥和密码由维护者离线备份。下面的步骤留作换密钥或重建时参考。

已安装的应用只接受用这把密钥签名的更新包：公钥随应用发出（`apps/desktop/src-tauri/tauri.conf.json` 的 `plugins.updater.pubkey`），私钥只存进 GitHub Actions secrets。它和 Apple 证书无关，三个系统共用一把。

1. **生成**：在仓库目录执行下面的命令，按提示设一个密码。私钥写到 `~/.tauri/thingprism-updater.key`，公钥写到同名的 `.key.pub`。

   ```bash
   pnpm --filter @thingprism/desktop tauri signer generate -w ~/.tauri/thingprism-updater.key
   ```

2. **备份私钥和密码**：存进密码管理器或离线介质。**丢了就再也发不出旧版应用接受的更新**，用户只能手动下载安装包，再从那一版起换用新公钥。
3. **写入 secrets**：

   ```bash
   gh secret set TAURI_SIGNING_PRIVATE_KEY < ~/.tauri/thingprism-updater.key
   gh secret set TAURI_SIGNING_PRIVATE_KEY_PASSWORD   # 第 1 步设的密码
   ```

4. **提交公钥**：把 `~/.tauri/thingprism-updater.key.pub` 的内容（一行 base64）填进 `tauri.conf.json` 的 `plugins.updater.pubkey`，走一个 PR 合进 `dev`。公钥可以公开。
5. **验证**：在这个分支上手动运行一次 Release（不勾 publish）。Desktop 里的 Update key 任务显示用仓库的密钥签名，assets 任务的 Update manifests 步骤没有警告，Installed 里 `Linux (x64) AppImage update` 通过。

没配密钥（或 secret 有了但 `pubkey` 还是空的）时，Desktop 工作流为本次运行临时生成一把密钥，本次构建的应用信任它，所以更新包、清单和应用内更新测试照常跑；这种包没有已安装的应用会接受，Release 工作流拒绝发布（`require-signed`），排练只给警告。`pubkey` 为空的本地构建不提供应用内更新，对话框只给安装包。

换密钥：先用旧密钥签发一版信任新公钥的应用，等用户都更新到这一版后再换 secrets。只换 secrets 不改公钥，已安装的应用会拒绝所有新版本。

### 桌面安装与更新

**用户看到的**：「发现新版本」对话框在桌面应用里先问壳能不能应用内更新。能的时候主按钮是「立即更新」，下载时显示进度，下载在壳里进行，关掉对话框也不会中断；下载完成后提示先保存正在编辑的内容（停服务时未保存的输入会丢失），用户点「安装并重新启动」才开始安装。不能应用内更新、或者任何一步失败时，对话框照旧列出本机对应的安装包，失败时写明失败在哪一步（检查、下载、验签、停服务、安装、重启）和原因，当前版本照常运行。

**哪些安装方式支持**（`apps/desktop/src-tauri/src/update.rs`）：

| 安装方式 | 应用内更新 |
| --- | --- |
| macOS `.app` | 支持。要求应用在可写位置：直接从 dmg 里运行、或被系统隔离转移（App Translocation）运行时不提供，提示先拖进「应用程序」。需要权限时系统会弹出管理员密码框。 |
| Windows NSIS（setup.exe）、MSI | 支持，安装程序以被动模式运行，装完自己重新打开应用。 |
| Linux AppImage | 支持，新的 AppImage 直接替换正在运行的文件（失败时还原）。 |
| Linux deb、rpm | 不提供，交给包管理器；Linux 的清单里只有 AppImage，没有通用的 `linux-x86_64` 条目，deb/rpm 装的应用永远拿不到 AppImage。 |
| 公钥为空的构建（本地、Docker 里的 `make desktop-linux`） | 不提供。 |

只有服务端「更新检查」给出的最新版本和 updater 找到的版本一致时才提供应用内更新。updater 读的是 `releases/latest`，预发布版本不会出现在那里，所以预发布只给安装包。

**更新的步骤**：

1. **检查**：updater 先读本机对应的清单 `latest-<系统>-<架构>-<安装方式>.json`，没有再读 `latest.json`，都在 `https://github.com/mqttsnet/thingprism/releases/latest/download/`（`tauri.conf.json` 的 `plugins.updater.endpoints`）。这两个地址已经随应用发出，以后不能改；要暂缓某个平台的更新，在已发布的 Release 上编辑或删掉对应清单即可。
2. **下载与验签**：网络错误最多重试 3 次。下载完用应用内置的公钥验签，签名里的可信注释还必须写着同一个版本号（`requireSignedVersion`），否则拒绝，已下载的内容丢弃。
3. **停服务**：壳关闭 sidecar 的标准输入，服务端按正常关机流程退出（最多等 30 秒），释放数据目录和其中的 SQLite 数据库。没能停下来就不安装，当前版本继续用。
4. **安装**：失败时壳在原端口重新启动服务端，界面照常可用。
5. **重新启动**：新版本启动时服务端照第一部分的规则先备份数据库再迁移，同一份数据目录继续用。

每一步都写进应用日志目录的 `update.log`（macOS `~/Library/Logs/com.mqttsnet.thingprism/`，Windows `%LOCALAPPDATA%\com.mqttsnet.thingprism\logs\`，Linux `~/.local/share/com.mqttsnet.thingprism/logs/`），新版本第一次启动时记下从哪个版本更新而来。`ThingPrism --update`（应用已在运行时也可以）不经确认直接检查、下载并安装，CI 的更新测试用它。

**发版时**（`.github/workflows/desktop.yml`、`release.yml`、`scripts/release/updater-manifest.mjs`）：

- 每个桌面构建都用更新签名密钥给更新包签名：macOS 的 `ThingPrism_<版本>_<架构>.app.tar.gz`，Windows 的 setup.exe 和 msi 本身，Linux 的 AppImage，各带一个 `.sig`。它们和安装包一起作为 `desktop-<目标>` 制品，并且都进 `SHA256SUMS.txt`。
- assets 任务生成 `latest.json`（darwin-aarch64/x86_64、windows-x86_64、linux-x86_64/aarch64，macOS 和 Windows 另有不带安装方式的通用条目，Windows 通用条目指向 setup.exe）和每个更新包各自的清单，再逐个检查：地址指向本版本的 Release，签名就是对应的 `.sig`，用应用信任的公钥对更新包验签通过，签的是这个版本。一个验不过的包会被所有已安装的应用拒绝，所以在这里就停下。
- 清单和安装包一起上草稿、逐字节回读；发布后再按应用的方式读一遍：从 `releases/download/<标签>/` 下载每个清单和它指向的包与签名，正式版还要等 `releases/latest/download/latest.json` 变成这一版。
- **更新测试**：Installers 工作流的 `Linux (x64) AppImage update` 把同一提交构建的 0.0.0 版 AppImage（信任同一把密钥，清单地址改成本机 `http://127.0.0.1:18790`）装进 `~/Applications`，完成首次初始化，再用 `--update` 更新到新构建（`apps/desktop/scripts/updated.sh`、`update-smoke.mjs`）。要求：先停服务后安装，AppImage 文件确实被替换，新版本在同一份数据上启动（不再要求初始化），旧进程和服务端都退出。

**还没做的**：

- macOS 和 Windows 的应用内更新没有在 CI 里实测，只验证了更新包的签名和清单；首次发版后要在真机上从上一版更新一次。
- 第一个带应用内更新的版本只能手动安装，从它的下一版起才能应用内更新。
- 安装前也不列出仍在进行的登录；开着的官方工具窗口在重启后继续运行并会被重新认出。
- Windows 只有 x64，没有区分按用户或按机器安装；含空格和中文的路径、目录锁和文件权限还没有专门验收。
- 没有演练换密钥。约定见上文「配置更新签名密钥」。
- 操作系统分发签名：Windows 安装包还没有代码签名（见「现状」）。
- **桌面专项验收**：三个系统各自验证干净安装、文件选择、子进程回收、双窗口和资料目录重开。下载和外链在 Linux 上已由 WebView 测试自动验证，Windows 和 macOS 上还没有。Windows 验证目录锁、文件权限、含空格和中文的路径。候选制品缺失、签名损坏、架构错误、公开渠道回读失败时，稳定入口仍指向可用版本。

## 第三部分：手机应用

iOS 和 Android 应用（`apps/mobile`）连接用户自己的服务器，显示它的网页界面，本身不保存数据。每次发版由 Release 工作流调用 Mobile 工作流，和桌面安装包一起检查、一起发布：

- **iOS**：`ThingPrism-X.Y.Z-ios-unsigned.ipa`，不签名。用户安装前自行签名（手机上的自签工具、AltStore、Sideloadly 或自己的证书），发布说明里有这一步。
- **Android**：`ThingPrism-X.Y.Z-android.apk`。构建后检查包名、版本和签名，再装到 Android 模拟器上，连接一个替身服务器，确认能打开它的页面，也能切回连接页（`apps/mobile/scripts/android-smoke.sh`）。
- 两个文件和桌面安装包一样列在下载表和 `SHA256SUMS.txt` 里（`scripts/release/desktop-assets.mjs`）。

版本号跟随 `VERSION`：`make version-sync` 写入 iOS 的 `MARKETING_VERSION`（X.Y.Z）和 Android 的 `versionName`；两端的构建号（`CURRENT_PROJECT_VERSION`、`versionCode`）都按 X×1000000 + Y×1000 + Z 计算，所以只会增加。

### 配置 Android 发版密钥（仓库管理员操作一次）

**已于 2026-12-12 配好**：四个 secrets 已写入，keystore 和密码由维护者离线备份。下面的步骤留作换密钥或重建时参考。

没有配置时，APK 用 CI 机器的调试密钥签名。每次构建的签名都不同，用户升级前要先卸载旧版本，发布说明会注明这一点。配置一把固定的发版密钥后，新版本可以直接覆盖安装。密钥只存进 GitHub Actions secrets，不进代码、不发给别人。**一定要另外备份**：密钥丢了，已安装的用户只能卸载重装。

```bash
keytool -genkeypair -v -keystore thingprism-release.keystore -alias thingprism \
  -keyalg RSA -keysize 4096 -validity 10000      # 按提示设置密码，可以填组织信息
base64 -i thingprism-release.keystore | gh secret set ANDROID_KEYSTORE_BASE64
gh secret set ANDROID_KEYSTORE_PASSWORD   # keystore 的密码
gh secret set ANDROID_KEY_ALIAS           # thingprism
gh secret set ANDROID_KEY_PASSWORD        # 密钥的密码（keytool 默认与 keystore 相同）
```

验证：手动运行一次 Mobile 工作流。Android 任务的日志里出现 `Signing with the release key.`，`apksigner` 打印的证书是这把密钥。
