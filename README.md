<img src="assets/icon.svg" width="64" height="64" alt="">

# PaperBoard

PaperBoard 是一个运行在 ROCK 3C 与 6 色电子墨水屏上的**通用可编程实体显示终端**。天气、Vikunja 任务、Beszel 监控只是第一批应用；系统核心围绕内容接入、场景调度、渲染管线与显示驱动抽象设计，方便持续扩展新的信息源和版面。

当前处于 Phase 0：项目骨架、FastAPI 基线、无框架 Web Dashboard、ROCK 3C 同步脚本与架构护栏测试。

## 快速开始

### 本地开发（无需硬件）

```bash
uv sync
cp config.example.yaml config.yaml  # 可选；不存在时使用安全默认值
uv run paperboard
```

启动后访问 `http://127.0.0.1:8000/`。默认使用 `virtual` 显示模式，不访问 SPI/GPIO。

### 检查与测试

```bash
uv run pytest -v
uv run ruff check .
uv run ruff format --check .
uv run ty check
```

### 同步到 ROCK 3C

```bash
./scripts/sync-rock3c.sh --sync-only
./scripts/sync-rock3c.sh --test
./scripts/sync-rock3c.sh --test --hardware
./scripts/sync-rock3c.sh --run --hardware
```

默认目标为 `radxa@100.101.21.24:~/paperboard`。`.env` 与 `config.yaml` 不会被同步覆盖。

## 项目布局

```text
├── AGENTS.md                 # 后续编码 Agent 的强制工作守则
├── config.example.yaml       # 配置模板（不含密钥）
├── docs/                     # 产品规格、架构与硬件文档
├── scripts/sync-rock3c.sh    # ROCK 3C rsync/uv 工作流
├── src/paperboard/           # Python 后端核心
├── tests/                    # API、配置与架构护栏测试
└── web/                      # 无框架 Vanilla Web Dashboard
```

## 路线图

- Phase 0：文档、项目初始化、基线 API、护栏测试
- Phase 1：渲染核心与 virtual driver
- Phase 2：Scene/Provider 注册表与调度核心
- Phase 3：Weather / Vikunja / Beszel 首批应用
- Phase 4：内容推送 API 与临时消息
- Phase 5：完整 Dashboard 交互
- Phase 6：持久化、缓存与故障恢复
- Phase 7：Docker 化 ROCK 3C 部署
- Phase 8：安全硬化与插件生态

## 文档索引

- 强制工程约束：`AGENTS.md`
- 完整规格：`docs/SPEC.md`
- 架构指南：`docs/ARCHITECTURE.md`
- ROCK 3C 实测硬件映射：`docs/HARDWARE_ROCK3C.md`
