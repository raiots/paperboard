<img src="assets/icon.svg" width="64" height="64" alt="">

# PaperBoard

PaperBoard 是一个运行在 ROCK 3C 与 6 色电子墨水屏上的**通用可编程实体显示终端**。天气、Vikunja 任务、Beszel 监控只是第一批应用；系统核心围绕内容接入、场景调度、渲染管线与显示驱动抽象设计，方便持续扩展新的信息源和版面。

当前交付覆盖 Phase 1 的项目初始化基线：FastAPI、配置、无框架 Web Dashboard、ROCK 3C 同步脚本与架构护栏测试；Phase 0 实机六色图片验证仍待执行。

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

- Phase 0：硬件验证——ROCK 3C 成功显示一张六色图片
- Phase 1：项目初始化——uv、FastAPI、配置、测试环境可运行
- Phase 2：显示核心——虚拟驱动、图片处理、PNG 预览
- Phase 3：数据接入——天气、Vikunja、Beszel 正常获取
- Phase 4：场景系统——多场景渲染、调度、临时插播
- Phase 5：REST API——外部程序能够控制显示内容
- Phase 6：Web Dashboard——浏览器可配置、上传、预览
- Phase 7：Docker 部署——ROCK 3C 上独立稳定运行
- Phase 8：个性化——插画、虚拟伙伴、Agent 集成

## 文档索引

- 强制工程约束：`AGENTS.md`
- 完整规格：`docs/SPEC.md`
- 架构指南：`docs/ARCHITECTURE.md`
- ROCK 3C 实测硬件映射：`docs/HARDWARE_ROCK3C.md`
