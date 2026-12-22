<img src="assets/icon.svg" width="64" height="64" alt="">

# PaperBoard

PaperBoard 是一个运行在 Radxa ROCK 3C 与 6 色电子墨水屏（Waveshare 3.6inch e-Paper HAT+ (E)，600×400，E Ink Spectra 6）上的**通用可编程实体显示终端**。天气、Vikunja 待办、Beszel 监控只是第一批应用；核心围绕数据源、场景渲染、调度管线与显示驱动抽象解耦设计，便于持续扩展新的信息源与画面。

当前已完成 **Phase 0–6** 及桌面常驻化：支持 ROCK 3C 实机 6 色驱动（含 0° / 180° 翻转与 180s 寿命保护）、Open-Meteo 天气 / Vikunja / Beszel 数据接入、纸感主屏（6 色天气插画 + 随天气与昼夜变化的 PaperCat 桌宠）、每小时 50/10 休息提醒与非工作时间全屏吉卜力赛璐璐风插画、SQLite 状态持久化、完整控制 REST API 以及无框架 Vanilla Web Dashboard。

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
# 在本地 .env 中配置 PAPERBOARD_REMOTE=radxa@<your-rock3c-ip>（或命令行传入）
./scripts/sync-rock3c.sh --sync-only
./scripts/sync-rock3c.sh --test
./scripts/sync-rock3c.sh --test --hardware
./scripts/sync-rock3c.sh --run --hardware
```

默认远端目标为 `radxa@rock-3c.local:~/paperboard`（可通过环境变量或 `.env` 中的 `PAPERBOARD_REMOTE` / `PAPERBOARD_REMOTE_DIR` 覆盖）。`.env` 与 `config.yaml` 不会被同步覆盖。

## 项目布局

```text
├── AGENTS.md                 # 后续编码 Agent 的强制工作守则与防回归铁律
├── assets/illustrations/     # 6 色 Spectra 6 休息提醒与休息中全屏插画
├── config.example.yaml       # 配置模板（不含密钥）
├── docs/                     # 产品规格、架构与 ROCK 3C 实测硬件文档
├── scripts/                  # ROCK 3C 同步脚本与 Phase 0 硬件校准卡脚本
├── src/paperboard/           # Python 后端核心（drivers / providers / renderer / scenes / scheduler / storage / api）
├── tests/                    # 单元、API、并发与仓库架构护栏测试
└── web/                      # 无框架 Vanilla HTML/CSS/ES Modules Web Dashboard
```

## 路线图

- [x] **Phase 0**：硬件验证——ROCK 3C 成功点亮 Waveshare 3.6" Spectra 6 六色测试卡
- [x] **Phase 1**：项目初始化——`uv`、FastAPI、分层配置、测试与架构护栏
- [x] **Phase 2**：显示核心——`VirtualDisplay`、Spectra 6 六色量化/抖动、锁内二次去重管线与 PNG 预览
- [x] **Phase 3**：数据接入——`Clock`、Open-Meteo `Weather`、`Vikunja`、`Beszel` 与故障缓存兜底
- [x] **Phase 4**：场景系统——8 个场景（`overview` / `tasks` / `infrastructure` / `break` / `rest` / `message` / `photo` / `custom`）、分钟窗口与跨午夜调度、SQLite 持久化
- [x] **Phase 5**：REST API——外部程序与 AI Agent 内容投放、图片上传与运行时配置
- [x] **Phase 6**：Web Dashboard——四页无框架控制面板、浏览器端 6 色裁剪预览与 0° / 180° 方向设置
- [ ] **Phase 7**：Docker Compose 打包部署
- [ ] **Phase 8**：更多扩展 Provider / 场景与深度 Agent 集成

## 文档索引

- 强制工程约束：`AGENTS.md`
- 完整规格：`docs/SPEC.md`
- 架构指南：`docs/ARCHITECTURE.md`
- ROCK 3C 实测硬件映射：`docs/HARDWARE_ROCK3C.md`
