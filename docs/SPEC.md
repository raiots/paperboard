# PaperBoard 产品与技术规格

> 状态：Phase 1 项目初始化基线。本文描述目标系统全貌；标注“目标”的能力不代表当前代码已经实现。实现进度以 roadmap、代码与测试为准。

## 1. 项目概述

PaperBoard 是一个运行在单板计算机上的个人信息显示系统（Personal Ambient Display），通过彩色电子墨水屏，以低干扰、低功耗的方式展示用户关心的信息。

更进一步，PaperBoard 的核心设计原则是成为一个**通用的、可编程的实体显示终端**：天气、待办、Beszel 等只是第一批应用。内容投放接口、场景调度和渲染机制必须足够干净，未来任何新玩法都应能由独立 Agent 新增一个 `Provider` 或 `Scene` 实现，而不需要反复修改核心系统。

主要使用场景：

- 查看天气、日期及日程。
- 查看个人待办事项。
- 查看 Homelab 和服务器运行状态。
- 接收 AI Agent 推送的消息及任务进度。
- 展示照片、插画、每日摘录等内容。
- 根据时间和条件自动切换显示内容。

系统应能独立运行、自动更新，并允许其他设备、应用程序和 AI Agent 通过 API 主动控制显示内容。设计目标依次是：稳定与屏幕寿命优先、核心解耦、本地优先、低运维、可扩展。

## 2. 硬件环境

| 项目 | 配置 |
| --- | --- |
| SBC | Radxa ROCK 3C |
| CPU Architecture | ARM64 |
| OS | Linux / Radxa OS（实机为 Debian 12 bookworm） |
| Display | Waveshare 3.6inch e-Paper HAT+ (E) |
| Resolution | 600 × 400 |
| Color | E Ink Spectra 6，六色 |
| Interface | SPI3-M1 CS0 |
| Refresh Time | 约 15 秒 |
| Minimum Refresh Interval | 180 秒，厂商建议 |
| Default Refresh Interval | 15 分钟（900 秒），可配置 |

已实机验证的关键事实：

- 主机：`rock-3c`，内核 `Linux 6.1.84-18-rk2410-nocsf aarch64`。
- 用户：`radxa`，已属于 `gpio`、`spidev`、`docker` 组。
- 设备树 overlay：`rk3568-spi3-m1-cs0-spidev.dtbo`。
- SPI 节点：`/dev/spidev3.0`。
- `RST` / `PWR` / `BUSY` / `DC` 精确映射见 `docs/HARDWARE_ROCK3C.md`。

参考资料：

- [Waveshare 官方 Wiki](https://www.waveshare.com/wiki/3.6inch_e-Paper_HAT%2B_%28E%29_Manual)
- [Waveshare 官方 Python 驱动](https://github.com/waveshareteam/e-Paper/tree/master/E-paper_Separate_Program/3.6inch_e-Paper_E/RaspberryPi_JetsonNano/python)
- [ROCK 3C GPIO Pinout](https://docs.radxa.com/rock3/rock3c/hardware-design/hardware-interface)

## 3. 技术栈

| 部分 | 技术选型 |
| --- | --- |
| Language | Python 3.12+ |
| Package Manager | uv |
| Backend | FastAPI |
| HTTP Client | httpx |
| Scheduler | APScheduler |
| Data Validation | Pydantic / pydantic-settings |
| Database | SQLite（后续 Phase 使用） |
| Configuration | YAML + Environment Variables |
| Image Rendering | Pillow |
| Hardware | spidev + libgpiod / Python gpiod v2 |
| Frontend | Vanilla HTML / CSS / JavaScript |
| Deployment | 当前 ROCK 3C 直接 `uv`；Phase 7 Docker Compose |
| Testing | pytest |
| Lint & Format | Ruff |
| Type Checking | ty（首选）或 mypy |

采用轻量化、模块化的单体架构，避免过早引入 Redis、消息队列、微服务集群等基础设施。硬件依赖通过 optional extra 隔离，macOS 与普通 Linux 开发机无需安装 SPI/GPIO 包即可开发。

前端使用 Framework-free Vanilla HTML5 + CSS3 + Vanilla JavaScript + Native ES Modules + Native Fetch API；不使用 React/Vue/Vite/Tailwind/Bootstrap/Node 构建步骤/CDN 运行时依赖。

## 4. 系统架构

```mermaid
flowchart TD
    subgraph Input["Input Layer"]
        A[Weather]
        B[Vikunja]
        C[Beszel]
        D[Custom Content]
    end

    subgraph Control["Control Layer"]
        E[Web Dashboard]
        F[External API]
        G[AI Agents]
    end

    subgraph Core["PaperBoard Core"]
        H[Data Providers]
        I[FastAPI]
        J[Scheduler]
        K[Scene Manager]
        L[(SQLite)]
    end

    subgraph Output["Output Layer"]
        M[Scene Renderer]
        N[Image Processing]
        O[Display Driver]
        P[Virtual Display]
        Q[Physical Display]
    end

    A & B & C & D --> H
    E & F & G --> I
    H & I --> J
    J --> K
    K <--> L
    K --> M --> N --> O
    O --> P & Q
```

各层之间通过明确的数据结构和接口通信，保持低耦合。Input 表达数据来源，Control 表达显示意图和调度决策，Core 提供协议、注册表、状态与缓存，Output 完成渲染后输出。

### 4.1 Providers — 数据采集

Provider 负责从外部服务获取数据，并转换为统一的内部数据模型。每个 Provider 应能独立配置、启用、禁用及测试；不得渲染图像或访问硬件。

### 4.2 Scheduler — 调度器

Scheduler 负责管理：

- 数据采集周期。
- 场景切换。
- 定时任务。
- 临时消息插播。
- 显示优先级。
- 屏幕刷新频率限制。

数据采集频率和屏幕刷新频率必须独立配置。所有显示请求经过统一调度器处理，避免多个任务同时操作硬件。

### 4.3 Scenes — 显示场景

Scene 定义当前屏幕应展示哪些内容。每个 Scene 独立实现，允许后续方便添加新的显示页面；Scene 只依赖注入数据和配置，不直接发起无边界网络请求。

### 4.4 Renderer — 渲染器

Renderer 将场景及数据渲染成标准 RGB 图像，统一处理：

- 字体及中英文排版。
- 图标和图片。
- 布局。
- 图像缩放与裁剪。
- 六色量化。全彩图按面板实测色选墨并可选 Floyd–Steinberg 抖动，已符合六色信号的画面直接保留。驱动、虚拟屏文件、去重与预览响应头 `X-PaperBoard-Frame-Hash` 均使用标准信号帧。网页预览按墨色索引还原实测 RGB，实际观感受环境光影响。
- Dithering 混色。

第一版优先使用 Pillow，后续根据需求扩展 HTML Renderer。

### 4.5 Drivers — 设备驱动

驱动提供统一显示设备抽象层：

```python
class DisplayDriver(Protocol):
    def initialize(self) -> None: ...
    def display(self, image: Image.Image) -> None: ...
    def sleep(self) -> None: ...
    def close(self) -> None: ...
```

目标至少实现两个驱动：

- `VirtualDisplay`：将画面保存为 PNG，用于本地开发和预览。
- `WaveshareDisplay`：控制真实墨水屏。

业务逻辑不得直接依赖具体硬件；`spidev` 与 `gpiod` 只允许出现在 `src/paperboard/drivers/`。

## 5. 功能需求

### 5.1 数据源

| Provider | 功能 | 默认采集周期 | 优先级 |
| --- | --- | ---: | --- |
| Clock | 日期、星期、时间 | 本地获取 | P0 |
| Weather | 天气、温度、降雨等 | 30 min | P0 |
| Vikunja | 待办、截止日期、优先级 | 5 min | P0 |
| Beszel | CPU、RAM、磁盘、在线状态 | 1 min | P0 |
| Custom | 自定义文字、图片 | 主动推送 | P0 |
| Readwise | 每日摘录 | 24 h | P1 |
| Agent | AI Agent 任务状态 | 主动推送 | P1 |
| Calendar | 日历、会议安排 | 15 min | P2 |

优先使用外部服务官方 API，避免直接访问其数据库。

参考：

- [Vikunja API](https://vikunja.io/docs/api-documentation/)
- [Beszel API](https://beszel.dev/guide/rest-api)
- [Open-Meteo](https://open-meteo.com/)

Provider 通用要求：唯一稳定的 `name`；网络请求必须有超时和重试边界；失败时保留最近成功快照；输出字段命名稳定；单元测试使用 fake transport/fixture，不打真实外网。

### 5.2 显示场景

初期支持以下场景：

| Scene | 描述 |
| --- | --- |
| `overview` | 日期、天气、主要待办的综合信息页 |
| `tasks` | Vikunja 待办事项 |
| `infrastructure` | Beszel 设备监控 |
| `photo` | 照片及插画 |
| `message` | 临时文本消息 |
| `custom` | 外部上传的自定义画面 |

后续可以支持：每日摘录、AI Agent 工作进度、今日工作总结、随天气和时间变化的虚拟伙伴、随机艺术作品、纪念日及倒计时。

Scene 通用要求：输入缺失时产生明确降级画面；长文本不得溢出 600×400；颜色受 Spectra 6 调色板约束；可在无硬件环境用 virtual driver 预览和测试。

### 5.3 场景调度

支持三种显示模式：

- **Automatic**：根据预设时间表自动切换。
- **Manual**：用户指定显示某个场景。
- **Temporary**：临时插播指定内容，到期自动恢复。

配置示例：

```yaml
schedule:
  - start: "07:00"
    end: "10:00"
    scene: overview

  - start: "10:00"
    end: "12:00"
    scene: tasks

  - start: "12:00"
    end: "14:00"
    scene: photo

  - start: "14:00"
    end: "18:00"
    scene: infrastructure

  - start: "18:00"
    end: "23:00"
    scene: overview

  - start: "23:00"
    end: "07:00"
    scene: photo
```

调度语义：

- 支持优先级、指定持续时间及自动恢复。
- 数值越大优先级越高；同优先级按最近提交时间排序。
- Temporary content 必须有 TTL/过期时间；过期后恢复 Manual 或 Automatic。
- 跨午夜时间段（如 `23:00-07:00`）按次日语义处理；`start == end` 是配置错误。
- 抢占不绕过最小刷新间隔、串行锁和帧去重。

### 5.4 REST API

系统需要作为独立 Display Service，被其他应用程序和 AI Agent 调用。当前 Phase 1 已实现 `/health`、`/api/v1/status`、`/api/v1/config` 与静态 Dashboard；其余为目标契约。

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | `/api/v1/status` | 系统运行状态 |
| GET | `/api/v1/preview` | 当前画面（有待刷新内容时预览待显示帧），默认使用面板实测色，`?raw=true` 返回标准信号色 PNG |
| GET | `/api/v1/scenes/{scene_name}/preview` | 使用缓存数据预览场景，支持相同的 `raw` 参数，不触发刷屏 |
| GET | `/api/v1/scenes` | 可用场景 |
| GET | `/api/v1/providers` | 数据源状态 |
| GET | `/api/v1/config` | 获取非敏感配置 |
| PUT | `/api/v1/config` | 更新配置 |
| POST | `/api/v1/display` | 显示指定内容 |
| POST | `/api/v1/upload` | 上传图片 |
| POST | `/api/v1/scene` | 切换场景 |
| POST | `/api/v1/resume` | 恢复自动调度 |
| POST | `/api/v1/refresh` | 请求刷新 |
| GET | `/health` | 健康检查 |

预期调用方式：

```json
{
  "type": "message",
  "title": "Experiment Completed",
  "message": "CoROM validation finished.",
  "priority": 80,
  "duration": 1800
}
```

API 应返回请求是否被接受、是否正在等待刷新，以及预计显示时间。写操作返回 `202 Accepted` 只表示进入显示队列，不代表物理屏幕已经刷新。硬件错误使用结构化错误码，不向调用方泄漏低层 SPI/GPIO 细节。

## 6. Web 管理界面

Web Dashboard 用于管理设备，与墨水屏渲染体系相互独立。

### 6.1 页面功能

**Dashboard**

- 当前墨水屏画面预览。
- 当前显示场景。
- 上次刷新时间。
- 下次刷新时间。
- 各数据源连接状态。
- 快速切换场景。

**Content**

- 上传图片。
- 图片裁剪。
- 六色混色效果预览。
- 自定义文本。
- 设置显示时长。
- 内容历史记录。

**Scenes**

- 预览各个场景。
- 启用或禁用场景。
- 配置自动轮播及时间表。

**Settings**

- 配置数据源。
- 配置刷新间隔。
- 配置时区、地理位置。
- 配置显示方向。
- 查看硬件状态及日志。

### 6.2 前端技术规范

采用 Framework-free Frontend：

- HTML5、CSS3、Vanilla JavaScript、Native ES Modules、Native Fetch API。
- 不使用 React、Vue、Angular、Svelte、Tailwind、Bootstrap、Webpack、Vite、Node.js 构建流程或 CDN 运行时依赖。
- 所有静态资源由 FastAPI 直接提供，支持离线访问。
- API 请求统一封装在 `api.js`。
- 组件负责自身 DOM 渲染和事件管理。
- 避免全局变量及全局函数污染。
- 避免 HTML 内联事件处理。
- 用户输入及外部数据不得直接通过 `innerHTML` 注入。
- 简单组件使用普通函数；复杂可复用组件可以使用 Web Components。

目标目录可以随规模演进为：

```text
web/
├── index.html
├── assets/
├── styles/
│   ├── tokens.css
│   ├── base.css
│   ├── layout.css
│   ├── components.css
│   └── pages/
└── scripts/
    ├── main.js
    ├── api.js
    ├── state.js
    ├── router.js
    ├── components/
    ├── pages/
    └── utils/
```

当前 Phase 1 只实现真实需要的 `tokens.css`、`base.css`、`api.js` 与 `main.js`，不创建空占位目录。

### 6.3 CSS 与视觉设计原则

- 使用 CSS Custom Properties 管理颜色、字体、间距、圆角和阴影。
- 使用 Flexbox 和 Grid 布局。
- 使用语义化 class 命名。
- 避免大量内联样式及 `!important`。
- 支持桌面和移动端，支持浅色及深色主题。

Web 管理界面追求简洁、克制、现代，留白充分、信息层级清晰、交互反馈细腻，避免过度渐变/阴影和千篇一律的后台模板风。墨水屏界面追求纸质日历、杂志、桌面摆件的设计感，内容精简、远距离可读，并适当加入插画和情绪价值元素。

## 7. 项目目录结构

目标结构：

```text
paperboard/
├── AGENTS.md
├── README.md
├── pyproject.toml
├── uv.lock
├── Dockerfile
├── compose.yaml
├── config.example.yaml
├── .env.example
├── .gitignore
├── assets/
├── src/paperboard/
│   ├── main.py
│   ├── config.py
│   ├── api/
│   ├── core/
│   ├── models/
│   ├── providers/
│   ├── scheduler/
│   ├── scenes/
│   ├── renderer/
│   ├── drivers/
│   └── storage/
├── web/
├── tests/
│   ├── unit/
│   ├── integration/
│   └── fixtures/
├── scripts/
└── docs/
```

目录结构可根据开发过程合理调整。**不要为尚未实现的功能构建大量空目录及抽象层**；当前仓库只保留已有真实职责的文件。

## 8. 工程规范

完整强制约束见 `AGENTS.md`。核心摘录：

- 每个源代码文件尽量不超过 200 行；函数尽量控制在 40 行以内。
- 每个文件具有明确、单一的职责；文件过长时优先按职责拆分，不做无意义拆分。
- 所有公共 Python 函数具有类型标注。
- 使用英文变量名、函数名、注释及提交信息；项目文档使用中文。
- 遵循 KISS、DRY、YAGNI，避免过度设计和过早抽象。
- 优先使用成熟第三方库及 Python 标准库，不引入无明确用途的依赖。
- 提交 `uv.lock`，用 `pyproject.toml` 统一管理依赖和工具配置。
- 避免在模块导入阶段初始化硬件，避免阻塞 FastAPI async event loop。
- 所有硬件写入操作必须串行执行。
- 未经明确授权，不执行远程推送、强制推送及破坏性 Git 操作。

## 9. 可靠性要求

设备预计长期无人值守运行：

- 外部 API 设置合理超时及重试。
- 单个 Provider 故障不得影响整个系统。
- 外部服务不可用时使用缓存数据，并注明更新时间。
- 相同画面避免重复刷新。
- 屏幕刷新失败后支持恢复。
- 硬件 BUSY 信号等待必须具备超时机制。
- 屏幕刷新完成后进入休眠。
- 重启后恢复配置和调度状态。
- 控制日志、缓存及上传文件的存储占用。
- 持久化必要状态，避免重启后立即重复刷新。
- 敏感信息通过环境变量或专用密钥文件管理，不提交到 Git。

API 暂以局域网信任边界为前提；公网暴露前必须补认证与 TLS 反向代理。

## 10. 部署要求

### Local Development

```bash
uv sync
uv run paperboard
```

默认支持虚拟显示模式，无需连接真实墨水屏。

### 当前 ROCK 3C 直接 `uv` 工作流（过渡期）

```bash
./scripts/sync-rock3c.sh --sync-only
./scripts/sync-rock3c.sh --test
./scripts/sync-rock3c.sh --test --hardware
./scripts/sync-rock3c.sh --run --hardware
```

代码用 `rsync` 同步到 ROCK 3C（默认 `radxa@rock-3c.local:~/paperboard`，可通过 `PAPERBOARD_REMOTE` 覆盖）；远端直接用 `/home/radxa/.local/bin/uv` 创建环境并运行。`.env` 与 `config.yaml` 是机器本地文件，不随仓库覆盖。

### Production（Phase 7 目标）

```bash
docker compose up -d
```

Docker Compose 部署要求：支持 ARM64；支持持久化数据及配置；支持自动重启；按需映射 SPI 和 GPIO 设备；避免 `privileged: true`；提供健康检查；支持通过环境变量切换虚拟及真实设备。

## 11. 开发路线

| Phase | 内容 | 验收标准 |
| --- | --- | --- |
| 0 | 硬件验证 | ROCK 3C 成功显示一张六色图片 |
| 1 | 项目初始化 | uv、FastAPI、配置、测试环境可运行 |
| 2 | 显示核心 | 虚拟驱动、图片处理、PNG 预览 |
| 3 | 数据接入 | 天气、Vikunja、Beszel 正常获取 |
| 4 | 场景系统 | 多场景渲染、调度、临时插播 |
| 5 | REST API | 外部程序能够控制显示内容 |
| 6 | Web Dashboard | 浏览器可配置、上传、预览 |
| 7 | Docker 部署 | ROCK 3C 上独立稳定运行 |
| 8 | 个性化 | 插画、虚拟伙伴、Agent 集成 |

硬件验证和虚拟环境开发可以独立推进。当前交付覆盖 Phase 1 的项目初始化基线，并为 Phase 0 实机验证固定了准确的硬件文档和同步工作流。

## 12. MVP Definition of Done

第一版交付时应当满足：

- [ ] 能够通过 Docker Compose 一键启动。
- [ ] 能够在无硬件环境下完整开发和预览。
- [ ] 能够驱动真实的 Waveshare E6 墨水屏。
- [ ] 能够自动获取天气、待办、服务器状态。
- [ ] 能够通过 Web 页面查看当前显示内容。
- [ ] 能够通过 Web 页面上传和投放图片。
- [ ] 能够通过 REST API 控制显示内容。
- [ ] 能够按照时间自动切换场景。
- [ ] 能够处理临时消息并自动恢复。
- [ ] 网络异常时仍可正常运行。
- [ ] 项目具备基础测试及部署文档。
- [ ] Git 历史具有清晰的原子提交。
