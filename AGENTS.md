# PaperBoard Agent 工作守则

本文件是任何后续编码 Agent 在本仓库工作的**强制约束**。目标不是做一个“天气屏”，而是做一个可编程、可扩展、可长期维护的**通用实体显示终端**。

## 1. 项目愿景与核心原则

PaperBoard 运行在单板计算机（当前目标机为 ROCK 3C）与 6 色电子墨水屏（Waveshare 3.6inch e-Paper HAT+ (E)，600×400，E Ink Spectra 6）之上。天气、Vikunja 任务、Beszel 监控只是第一批应用；架构必须让未来 Agent 能够在**不修改核心代码**的前提下新增 `Provider`、`Scene` 或 `DisplayDriver`。

核心原则：KISS、DRY、YAGNI；只为当前真实需求实现代码，不创建空目录、占位模块或“以后可能用到”的脚手架。

## 2. 不可破坏的架构约束

### 2.1 硬件隔离

- `spidev` 与 `gpiod` **只允许**出现在 `src/paperboard/drivers/` 内。
- 业务逻辑、API、调度器、Scene、Provider 禁止在顶层导入硬件库。
- 硬件库禁止在模块 import 时初始化；只能在驱动实例显式初始化时打开 SPI/GPIO 资源。
- macOS 与普通 Linux 开发环境必须能在不安装硬件依赖的情况下运行核心测试。

### 2.2 单线串行显示管线

- 所有物理刷屏必须经过调度器/驱动层的同一把序列化锁，禁止并发直写屏幕。
- `waveshare` 模式下 `min_refresh_interval_seconds >= 180` 是硬安全约束，不允许静默绕过。
- 每次刷新必须等待 `BUSY`（带超时），完成后让面板进入低功耗 sleep。
- 相同帧必须通过帧哈希去重，避免无意义刷新损耗电子墨水屏寿命。
- 任何刷新失败都不能拖垮 API 或调度 loop；必须记录状态并按配置退避。

### 2.3 非阻塞 Web 服务

- FastAPI 的 async event loop 禁止直接执行阻塞 PIL 渲染、SPI/GPIO、网络批量请求或磁盘重 IO。
- 阻塞工作必须放入明确的 worker thread / executor，并有边界清晰的超时与取消策略。
- API 只读取运行状态或提交意图，不直接触碰硬件。

### 2.4 无框架 Vanilla Web 前端

- 前端只使用 HTML5、CSS3、Vanilla JavaScript、Native ES Modules 与 Fetch API。
- 禁止 React/Vue/Svelte/Vite/Webpack/Tailwind/Bootstrap/Node 构建链，禁止运行时 CDN 依赖。
- 样式使用 CSS Custom Properties；必须同时提供 light/dark 主题并响应式适配桌面和移动端。
- 外部或用户数据只能使用 `textContent`、安全的 DOM API 或显式转义；禁止 `innerHTML`。
- 禁止 inline event handler（如 `onclick=`）；事件统一在 ES module 中绑定。
- 前端必须离线可加载（本机 FastAPI 静态服务，不依赖公网资源）。

### 2.5 代码卫生

- `src/` 与 `web/` 下每个源文件 **≤ 200 行**；函数尽量 **≤ 40 行**。
- 公共 Python 函数必须有类型标注；协议边界必须清晰、窄小、可测试。
- 代码、标识符、注释、commit message 使用英文；项目文档使用中文。
- 不为未来 Phase 建空目录、空类或 stub 文件；每个文件必须有当前真实职责。
- 配置中的密钥不得写入 Git；`GET /api/v1/config` 只能输出脱敏配置。

### 2.6 缺陷闭环与防回归铁律（Bug-to-Guardrail）

开发、Review、浏览器验收或 ROCK 3C 实机调试中遇到的每一个真实缺陷，修复时**必须同步沉淀一道可自动执行的防线**，强制确保同类问题不会复发（禁止仅靠口头提醒或文档备注）：

1. **优先升级为通用护栏**（`tests/unit/test_repo_guardrails.py` 或全量资产测试）：凡属于一整类约束的问题（如所有 `web/` 静态资源必须带 `Cache-Control: no-cache`、禁止 `.innerHTML` / 外链、硬件库隔离、单文件 `≤ 200` 行），直接写自动扫描整个目录/应用层的护栏测试。
2. **补充最小复现回归单测**（`tests/unit/`）：凡属于逻辑、协议、并发或边界缺陷（如环境变量优先级冲突、BUSY 超时故障断电、旋转状态重启持久化、外部 API 版本兼容），必须补充能复现原 Bug 的最小单元测试。
3. **前置强校验与门禁（Fail-fast）**：凡属于部署或安全风险（如 `waveshare >= 180s` 冷却、`sync-rock3c.sh` 远端防误删、`.python-version` 版本锁定），必须固化为代码/脚本内的显式校验。

所有防回归测试与修复代码必须一并验证通过后再提交；任何时候都**禁止为了快速通过而删除或弱化既有护栏**。

## 3. 扩展契约（简版）

新增模块前先读 `docs/ARCHITECTURE.md` 与 `src/paperboard/contracts.py`。

- 新 `DataProvider`：实现 `DataProvider` Protocol，声明唯一 `name`，把外部数据转换为稳定的普通 Python/Pydantic 数据结构；不得渲染图像、不得访问硬件。
- 新 `Scene`：实现 `Scene` Protocol，只依赖注入的数据与配置渲染 Pillow frame；不得直接发起无边界网络请求、不得访问硬件。
- 新 `DisplayDriver`：实现 `DisplayDriver` Protocol，负责设备生命周期、BUSY 等待、sleep 与线程安全；硬件细节不得泄漏到上层。
- 新模块应通过注册表/配置接入；禁止为了新增一个 Provider 或 Scene 修改 core pipeline。

## 4. 本地验证命令

```bash
uv sync
uv run pytest -v
uv run ruff check .
uv run ruff format --check .
uv run ty check
```

纪律：

- 测试必须能在无硬件、无真实外部网络的机器上通过。
- 外部 HTTP、SPI、GPIO、调度时钟都应通过 fake、fixture 或虚拟驱动隔离。
- 不要为了让测试变绿而删除架构护栏测试；护栏失败优先修正实现。
- 修复任何 Bug 时遵循 §2.6：先用测试/护栏锁住复现条件，再完成修复并随同提交。

## 5. ROCK 3C 同步与运行

当前阶段不使用 Docker。推荐流程：

```bash
./scripts/sync-rock3c.sh --sync-only
./scripts/sync-rock3c.sh --test
./scripts/sync-rock3c.sh --test --hardware
./scripts/sync-rock3c.sh --run --hardware
```

脚本默认同步到 `radxa@rock-3c.local:~/paperboard`，可在环境变量或本机 `.env` 中通过 `PAPERBOARD_REMOTE` 与 `PAPERBOARD_REMOTE_DIR` 覆盖。远端命令会显式加入 `PATH="$HOME/.local/bin:$PATH"` 以找到 `uv`。

## 6. Git 纪律

- 使用小而原子化的 Conventional Commits（如 `docs:`、`chore:`、`feat:`、`test:`、`fix:`）。
- 一个 commit 只承担一个清晰职责；生成物、密钥、本地数据不进入 Git。
- 未经明确授权，禁止 `push`、`force-push`、rewrite history、删除分支或执行其他破坏性 Git 操作。
- 发现 test/lint/type check 失败时先修复再继续，不用“暂时跳过”掩盖问题。

## 7. 关键文档

- `docs/SPEC.md`：产品与技术规格。
- `docs/ARCHITECTURE.md`：分层、协议、调度与扩展流程。
- `docs/HARDWARE_ROCK3C.md`：已实测的 ROCK 3C SPI/GPIO 映射与安全规则。
