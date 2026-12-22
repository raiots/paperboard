# PaperBoard 产品与技术规格

> 状态：Phase 0 基线规格。本文描述目标系统全貌；标注“目标”的能力不代表当前代码已经实现。实现进度以 roadmap 与代码为准。

## 1. 概述

PaperBoard 是一个运行在单板计算机上的**通用、可编程实体显示终端**。它把 6 色电子墨水屏抽象成一条可扩展的内容管线：外部数据由 `Provider` 获取，版面由 `Scene` 渲染，调度器决定何时显示哪个场景，最终由 `DisplayDriver` 输出到虚拟窗口/图片或真实电子墨水屏。

天气、Vikunja 任务、Beszel 监控只是第一批应用。任何新信息源、新版面或新显示设备都应通过插件式边界接入，而不是修改核心调度与驱动代码。

设计目标：

1. **稳定优先**：电子墨水屏寿命与刷新时序比功能数量更重要。
2. **核心解耦**：Input / Control / Core / Output 四层边界清晰。
3. **本地优先**：无公网 CDN、无强制云端账号，离线也能打开 Dashboard。
4. **低运维**：单文件 YAML 配置、直接 `uv` 运行、可先虚拟调试再上屏。
5. **可扩展**：Provider、Scene、DisplayDriver 均有窄接口和注册机制。

## 2. 已验证硬件

目标机与接线以 `docs/HARDWARE_ROCK3C.md` 为唯一权威来源。当前实测摘要：

- 主机：ROCK 3C，`Linux 6.1.84-18-rk2410-nocsf aarch64`，Debian 12 bookworm。
- 用户：`radxa`，已属于 `gpio`、`spidev`、`docker` 组。
- 屏幕：Waveshare 3.6inch e-Paper HAT+ (E)，600×400，E Ink Spectra 6，6 色。
- SPI：`/dev/spidev3.0`，设备树 overlay `rk3568-spi3-m1-cs0-spidev.dtbo`。
- 单次全刷约 15 秒；制造商建议最小刷新间隔 180 秒。
- 默认普通刷新间隔 900 秒（15 分钟），可配置但不得低于硬件安全下限。

## 3. 技术栈

### 后端

- Python 3.12+
- `uv` 管理 Python 环境与锁文件
- FastAPI + uvicorn 提供 REST API 与静态前端
- Pydantic v2 / pydantic-settings 做配置与模型校验
- PyYAML 读取 YAML 配置
- httpx 作为异步 HTTP 客户端
- APScheduler 作为调度器基础
- Pillow 作为渲染与图像处理基础
- SQLite 作为后续持久化存储（当前 Phase 不提前实现）
- Linux 硬件 extra：`spidev`、`gpiod`，只在真实硬件驱动中使用

### 前端

- 无框架 Vanilla HTML5 + CSS3 + Vanilla JavaScript
- Native ES Modules + Native Fetch API
- 不引入 React/Vue/Vite/Tailwind/Bootstrap/Node 构建步骤/CDN 运行时依赖
- 由 FastAPI 直接静态托管，局域网离线可用

### 开发工具

- pytest / pytest-asyncio
- ruff（lint + format）
- ty（首选类型检查；若平台不可用再明确降级 mypy）

## 4. 总体架构

```mermaid
flowchart LR
    subgraph Input[Input 输入层]
        API[REST API / Push Content]
        CFG[YAML + Env Config]
        EXT[External Services<br/>Weather / Vikunja / Beszel]
    end

    subgraph Control[Control 控制层]
        SCH[Scheduler<br/>Automatic / Manual / Temporary]
        PIPE[Serialized Display Pipeline<br/>throttle + dedupe + lock]
    end

    subgraph Core[Core 核心层]
        REG[Provider / Scene Registries]
        PROV[DataProvider Protocol]
        SCENE[Scene Protocol<br/>Pillow Renderer]
        CACHE[Snapshot / Error Cache]
    end

    subgraph Output[Output 输出层]
        VIRT[Virtual Display Driver]
        WAV[Waveshare Spectra 6 Driver]
        WEB[Vanilla Web Dashboard]
    end

    CFG --> SCH
    API --> SCH
    EXT --> PROV
    PROV --> REG
    REG --> SCENE
    SCENE --> PIPE
    CACHE --> SCENE
    SCH --> PIPE
    PIPE --> VIRT
    PIPE --> WAV
    API --> WEB
```

### 分层职责

- **Input**：配置、外部数据、用户/API 推送意图。
- **Control**：调度、抢占、刷新节流、串行化显示管线。
- **Core**：Provider/Scene 协议、注册表、数据规范化、渲染与缓存。
- **Output**：虚拟/真实显示驱动、Web Dashboard。

## 5. Provider 规格

Provider 是数据源适配器，不负责排版和硬件输出。

### P0：第一波必须支撑的应用方向

| Provider | 目的 | 关键要求 |
| --- | --- | --- |
| Weather | 天气与短时预报 | 可配置位置/单位；失败时保留最近快照 |
| Vikunja Tasks | 待办任务 | Token 只进 `.env`/环境变量；超时与分页边界清晰 |
| Beszel Monitoring | 设备/服务监控 | 支持多节点摘要；异常状态可被 Scene 使用 |

### P1：增强信息源

- 日历/日程（iCal 或 CalDAV）
- RSS/Atom 摘要
- 自定义 Webhook/JSON 数据
- 本地系统状态（CPU、温度、磁盘、网络）

### P2：扩展信息源

- Home Assistant / MQTT 状态
- 股票、汇率、体育赛事等低频信息
- 用户自定义脚本输出（必须沙箱化并限制超时）
- 图片/相册/二维码等内容源

Provider 通用要求：

1. 有唯一、稳定的 `name`。
2. 网络请求必须有超时、重试边界与错误状态。
3. 输出结构要版本化或至少字段命名稳定。
4. 不直接渲染 Pillow 图像，不访问 SPI/GPIO。
5. 单元测试使用 fake transport/fixture，不打真实外网。

## 6. Scene 规格

Scene 把一个或多个 Provider 的数据渲染为一帧 600×400 图像。

候选 Scene：

- `dashboard`：多卡片总览（时间、天气、任务、监控）。
- `weather`：天气详情与短时趋势。
- `tasks`：Vikunja 优先级任务列表。
- `monitor`：Beszel 节点健康矩阵。
- `message`：临时文本/二维码/通知。
- `image`：预抖动或调色板映射后的图片。

Scene 通用要求：

1. 输入为注入的数据、配置与目标尺寸，输出 Pillow Image。
2. 渲染逻辑可在普通开发机测试，无需硬件。
3. 颜色必须受 Spectra 6 调色板约束；后续驱动负责最终量化。
4. 文字缺失、长文本溢出、Provider 失败都必须有明确降级显示。
5. 禁止在 Scene 中直接访问硬件或执行无边界外部请求。

## 7. 调度模式与抢占语义

### 模式

1. **Automatic**：按 YAML 时间表循环显示 Scene。
2. **Manual**：用户/API 固定某个 Scene，直到显式恢复自动模式。
3. **Temporary**：高优先级临时内容（通知、告警、二维码）抢占当前画面，到期后恢复之前状态。

### 规则

- 数值越大优先级越高；同优先级按最近提交时间排序。
- Temporary content 必须有 TTL/过期时间；过期后恢复 Manual 或 Automatic。
- 跨午夜时间段（如 `22:00-06:00`）必须按次日语义处理。
- 所有物理刷新仍受最小刷新间隔与帧去重约束，抢占不等于绕过硬件安全限制。

### YAML 示例

```yaml
display:
  mode: waveshare
  width: 600
  height: 400
  min_refresh_interval_seconds: 180
  default_refresh_interval_seconds: 900

schedule:
  - name: morning-dashboard
    scene: dashboard
    start: "07:00"
    end: "09:30"
    priority: 10
  - name: work-tasks
    scene: tasks
    start: "09:30"
    end: "18:30"
    priority: 20
  - name: night-monitor
    scene: monitor
    start: "22:00"
    end: "06:30"
    priority: 5
```

## 8. REST API 契约

当前 Phase 0 已实现 `/health`、`/api/v1/status`、`/api/v1/config` 与静态 Dashboard。以下为目标契约，后续 Phase 必须保持语义稳定并补齐版本化错误模型。

### 系统

| Method | Path | 说明 |
| --- | --- | --- |
| GET | `/health` | 进程健康与版本 |
| GET | `/api/v1/status` | 显示模式、分辨率、刷新间隔、活动 Scene、uptime |
| GET | `/api/v1/config` | 脱敏后的有效配置 |

### 目标：内容与场景控制

| Method | Path | 说明 |
| --- | --- | --- |
| GET | `/api/v1/scenes` | 列出已注册 Scene 与状态 |
| POST | `/api/v1/display/scene` | Manual 切换到指定 Scene |
| POST | `/api/v1/display/content` | 推送 Temporary content（TTL、priority、payload） |
| POST | `/api/v1/display/refresh` | 请求刷新；受节流与去重约束 |
| POST | `/api/v1/display/mode` | 在 Automatic / Manual 间恢复或切换 |
| GET | `/api/v1/providers` | Provider 健康、最近更新时间、错误摘要 |

统一原则：

- 写操作返回 `202 Accepted` 表示“已接受进入显示队列”，不代表物理屏幕已经刷新。
- 硬件错误使用结构化错误码，不暴露 SPI/GPIO 低层实现细节给前端。
- 配置接口必须脱敏；密钥永不出现在响应中。

## 9. Web Dashboard

目标页面：

1. **Overview**：屏幕预览、当前 Scene、下次刷新、驱动状态。
2. **Scenes**：场景列表、手动切换、临时内容入口。
3. **Providers**：数据源的最近成功/失败状态。
4. **Schedule**：时间表只读视图与模式状态。
5. **Settings**：脱敏配置、安全刷新参数、设备信息。

前端标准：

- 语义化 HTML5，所有交互在 ES module 中绑定。
- CSS Custom Properties 管理色彩、间距、圆角、字体。
- `prefers-color-scheme` 同时支持 light/dark；对比度满足可读性。
- 桌面/移动响应式；600×400 预览保持 3:2。
- 任何外部或用户数据不用 `innerHTML` 拼接。
- 不依赖外网字体、图标、脚本或样式。

## 10. 可靠性、安全与寿命保护

- `waveshare` 模式最小刷新间隔硬限制为 180 秒。
- 默认普通刷新间隔 900 秒，避免频繁全刷。
- 显示管线串行化，使用帧哈希去重相同内容。
- 每次刷新等待 BUSY 并设置超时；完成后进入 sleep。
- Provider 失败时使用最近成功快照，并在状态中暴露错误。
- 网络、渲染、硬件错误彼此隔离，不能导致 FastAPI 进程退出。
- API 暂以局域网信任边界为前提；公网暴露前必须补认证与 TLS 反向代理。
- `.env`、`config.yaml`、SQLite 数据、生成图片与缓存不进入 Git。

## 11. 开发与部署工作流

### 本地 macOS / Linux 开发

```bash
uv sync
uv run pytest -v
uv run ruff check .
uv run ruff format --check .
uv run ty check
uv run paperboard
```

默认使用 `virtual` 显示模式，不要求 SPI/GPIO 或真实屏幕。

### ROCK 3C 直起 `uv` 工作流（Phase 0–6）

```bash
./scripts/sync-rock3c.sh --sync-only
./scripts/sync-rock3c.sh --test
./scripts/sync-rock3c.sh --test --hardware
./scripts/sync-rock3c.sh --run --hardware
```

代码用 `rsync` 同步到 `radxa@100.101.21.24:~/paperboard`；远端直接用 `/home/radxa/.local/bin/uv` 创建环境并运行。`.env` 与 `config.yaml` 是机器本地文件，不随仓库覆盖。

### Phase 7 Docker 工作流（目标）

- 多阶段镜像构建，运行时只包含必要 Python 依赖。
- 硬件设备通过显式 `device`/`cgroup` 映射注入。
- 配置与 SQLite 数据挂载为 volume。
- Docker 是部署增强，不应成为本地开发前提。

## 12. Roadmap

| Phase | 目标 | 出口标准 |
| --- | --- | --- |
| 0 | 文档、项目初始化、FastAPI 基线、护栏测试 | 本规格中的五个基础 commit 全部落地，检查全绿 |
| 1 | 渲染核心与 virtual driver | 可生成确定性的 600×400 frame，帧哈希去重有测试 |
| 2 | Scene/Provider 注册表与调度核心 | Automatic/Manual/Temporary、优先级、TTL、跨午夜均有单测 |
| 3 | P0 Providers 与基础 Scenes | Weather/Vikunja/Beszel 使用 fake network 测试，可虚拟预览 |
| 4 | 内容推送 API 与临时消息 | POST content 可抢占、过期恢复、错误模型稳定 |
| 5 | Dashboard 完整交互 | 移动端/桌面可用，真实浏览器验收无横向溢出 |
| 6 | 持久化、缓存与故障恢复 | SQLite 快照、Provider cache、重启恢复语义有测试 |
| 7 | Docker 化 ROCK 3C 部署 | 镜像可构建，硬件映射与 volume 文档可复现 |
| 8 | 硬化与插件生态 | 认证/反代建议、插件示例、性能与寿命审计完成 |

## 13. MVP Definition of Done

MVP 至少满足：

1. ROCK 3C 上真实 Spectra 6 屏幕能稳定显示一个 dashboard Scene。
2. 默认 15 分钟自动刷新，手动/临时内容受统一节流与串行锁约束。
3. Weather、Vikunja、Beszel 至少各有一个可用 Provider 和基础可视化。
4. Web Dashboard 能查看状态、预览当前帧、手动切换 Scene、推送临时消息。
5. 无硬件开发机上的测试、lint、format、type check 全部通过。
6. 断电/进程重启后配置不丢失，Provider 错误不会导致系统卡死。
7. 所有文档、硬件引脚、运行命令与实际行为一致。
