# ThingPrism

[English](README.md) | **简体中文**

可自托管的 AI 内容运营工作台。在这里撰写和修订图文作品，派生各平台的版本，让每个平台账号在独立的浏览器环境里经绑定的代理运行，安全地发布，然后复盘结果。适合个人创作者和小团队。

> **状态：早期开发（M0 工程骨架）。** 创作闭环在 M1 交付，见[分期](docs/product-blueprint.md#5-分期与验收)。

## 原则

- **以作品和修订为核心。** 已保存的修订不可变。发布时冻结快照，之后的改稿不会影响已排队或已提交的内容。
- **绝不重复发布。** 提交结果未知时转为人工核对，不自动重试，也不换通道重发。
- **账号相互隔离。** 每个平台账号有自己的浏览器环境和代理，同一时间只允许一个操作使用该账号。团队成员可以远程接管画面，但拿不到 Cookie。
- **人在回路中。** 登录、验证和验证码交给人处理。不做指纹伪装、反检测和采集。

## 快速开始（Docker 个人模式）

```bash
make image   # 构建 thingprism:local
make up      # 用 deploy/compose/compose.yaml 启动
```

打开 <http://127.0.0.1:8736>，用初始化令牌创建第一个管理员。查看令牌：

```bash
docker compose -f deploy/compose/compose.yaml exec thingprism cat /data/setup-token
```

## 本地开发

需要 Docker。Node 22/24（含 corepack）和 [uv](https://docs.astral.sh/uv/) 可选；本机没有 uv 时，后端命令在开发容器里执行。

```bash
make dev        # api 热重载 + Vite，访问 http://127.0.0.1:5173（初始化令牌：thingprism-dev）
make check      # 格式、类型、测试、OpenAPI 契约、版本一致性
make test-pg    # 后端测试跑在 PostgreSQL 上
make image && make smoke
```

目录约定与模块规则见 [AGENTS.md](AGENTS.md) 和 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 文档

- [产品蓝图](docs/product-blueprint.md)：范围、领域模型、目录、分期
- [架构](docs/architecture.md)：运行形态、进程、技术栈、本地验证
- [更新与维护](docs/release-maintenance.md)：镜像发布、升级与恢复
- [方案评审](docs/design-review.md)：各项取舍的依据
- [开发交接](docs/claude-handoff.md)：里程碑任务与验收

## 许可

[Apache-2.0](LICENSE)。请只在自己拥有或获得授权的账号上使用 ThingPrism，并遵守各平台的服务条款。
