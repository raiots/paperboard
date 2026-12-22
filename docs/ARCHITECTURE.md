# PaperBoard 架构指南

本文解释核心分层、协议边界、调度语义与扩展步骤。若本文与代码冲突，先以 `src/paperboard/contracts.py` 的当前 Protocol 为准，再修正文档。

## 1. 四层架构

### Input 输入层

输入只表达“数据从哪里来”或“用户希望显示什么”：

- YAML / 环境变量配置
- REST API 请求
- Weather、Vikunja、Beszel 等外部服务
- 后续 SQLite 快照与本地文件

输入层不得直接写屏幕。

### Control 控制层

控制层决定“现在应该显示什么、何时可以物理刷新”：

- Automatic / Manual / Temporary 调度状态机
- 优先级、TTL、过期恢复、跨午夜时间段
- 最小刷新间隔节流
- 串行化显示锁与重试退避

控制层是硬件安全的守门人；API 只能提交意图，不能绕过控制层。

### Core 核心层

核心层提供稳定抽象：

- `DataProvider`：获取并规范化外部数据
- `Scene`：把数据渲染成 Pillow frame
- `DisplayDriver`：定义输出设备生命周期
- 注册表：把配置中的名字映射到实现
- 缓存：保留最近成功数据与最近帧哈希

核心层不依赖具体硬件品牌，也不依赖某个具体服务商。

### Output 输出层

输出层只负责“把 frame 送到目的地”：

- `virtual`：在开发机输出预览图或保存 PNG
- `waveshare`：通过 SPI/GPIO 驱动 Spectra 6 面板
- Web Dashboard：消费 API，不属于显示管线锁的一部分

## 2. 核心 Protocol

### DisplayDriver

驱动拥有设备资源生命周期，至少要表达：

- `mode`：输出模式（`virtual` / `waveshare`）
- `size`：逻辑分辨率，当前为 `(600, 400)`
- `initialize()`：显式打开资源，禁止模块 import 时执行
- `display(frame)`：接收一帧 Pillow Image 并完成输出
- `sleep()`：让设备进入低功耗状态
- `close()`：释放资源，可重复调用且不应崩溃

实现要求：

1. 硬件代码只能在 `src/paperboard/drivers/`。
2. 所有底层 SPI/GPIO 细节封装在驱动内部。
3. BUSY 等待必须有超时，不能无限阻塞。
4. 刷新结束必须尝试 sleep，即使中途出错也要执行清理路径。

### DataProvider

Provider 只把外部世界转换成稳定数据：

- `name`：注册与配置使用的唯一名称
- `fetch()`：返回普通 Python/Pydantic 数据；Provider 自身配置在构造时注入
- `health()`：返回最近状态，供 Dashboard 和诊断使用

实现要求：

1. 所有网络请求有超时。
2. 错误转换为 Provider 状态，不随意抛出拖垮调度器。
3. 不知道排版、颜色和硬件。
4. 测试通过 fake transport 或录制 fixture 完成。

### Scene

Scene 只负责渲染：

- `name`：注册与配置使用的唯一名称
- `required_providers`：声明依赖的数据源
- `render(data, size)`：输出 Pillow Image

实现要求：

1. 输入缺失时仍应产生可理解的降级画面。
2. 渲染应是可重复的纯逻辑，便于 golden image 或像素级 smoke test。
3. 长文本必须截断/换行，不得溢出 600×400。
4. 不发起网络请求，不直接访问 SPI/GPIO。

### ContentRequest / ProviderStatus

这两个模型是控制层与扩展层之间的窄数据契约：

- `ContentRequest`：描述一次显示/拉取意图，包括 scene、priority、TTL 和 payload。
- `ProviderStatus`：描述 Provider 名称、健康状态、最近更新时间与简短错误信息。

模型保持小而稳定；新增字段必须考虑向后兼容。

## 3. 调度与抢占语义

### Automatic

Automatic 模式根据 YAML 中的时间段选择 Scene。跨午夜规则：

- `start < end`：同一天内生效。
- `start > end`：从当天 `start` 到次日 `end` 生效。
- `start == end`：视为配置错误，不静默猜测。

时段包含开始时间，不含结束时间。可成对指定 `minute_start` 和 `minute_end`，在时段内每小时仅匹配 `minute_start <= 本地分钟 < minute_end`。例如 50 和 60 表示每小时最后 10 分钟。多条规则同时生效时，优先选择 `priority` 较高的已启用场景，同优先级按配置顺序选择。

### Manual

Manual 模式固定一个 Scene，直到用户/API 显式恢复 Automatic。Manual 不意味着立即刷新；它仍进入统一显示队列。

### Temporary

Temporary content 用于通知、告警、二维码等短时内容：

1. 携带 priority 与 TTL。
2. 高优先级临时内容抢占当前画面。
3. TTL 到期后恢复抢占前的 Manual 或 Automatic 状态。
4. 多个临时内容按 priority 与提交时间排序。
5. 任何抢占都不能绕过最小刷新间隔；若必须延迟，API 应反映 queued/deferred 状态。

## 4. 刷新节流与帧哈希

显示管线必须实现以下顺序（防并发 TOCTOU 竞态）：

1. 计算目标 Scene 与输入数据版本。
2. 渲染待显示 frame 并完成量化，计算稳定的帧哈希（可先在锁外执行，避免阻塞锁）。
3. 获取全局显示锁。
4. **在锁内**重新检查：若帧哈希与 `last_frame_hash` 相同，跳过物理刷新并释放锁。
5. **在锁内**检查距 `last_refresh_at` 是否已满足最小刷新间隔；若不足则按策略延迟或合并请求并释放锁。
6. 持有锁执行驱动刷新，等待 BUSY 超时窗口结束，并调用 sleep。
7. **在锁内**原子更新 `last_frame_hash` 与 `last_refresh_at`（或记录失败退避状态），随后释放锁。

这样可以彻底避免 API 并发、调度 tick 与临时内容同时通过间隔检查并连续触发物理刷屏。

## 5. 错误韧性与缓存

- Provider 错误：保留最近成功快照，状态标记 degraded；超过数据最大年龄后可显示明确的 stale 标识。
- Scene 渲染错误：显示受控错误 Scene/错误卡片，不能抛出裸 traceback 到屏幕。
- Driver 错误：记录结构化状态，指数退避重试，API 保持可用。
- 配置错误：启动前 fail fast；硬件安全错误不得被环境变量意外绕过。
- 进程重启：后续 Phase 用 SQLite/文件快照恢复最近状态，避免开机空白。

## 6. 新增 Provider  checklist

1. 在独立模块实现 `DataProvider` Protocol。
2. 定义窄配置模型，密钥只从环境变量或 `.env` 注入。
3. 使用带超时的 httpx/fake-transport 友好客户端。
4. 编写无真实网络的单元测试。
5. 注册到 Provider registry，并在 `config.example.yaml` 添加非敏感示例。
6. 更新 Dashboard/Scene 所需的数据契约文档。

## 7. 新增 Scene checklist

1. 在独立模块实现 `Scene` Protocol。
2. 明确 `required_providers` 与降级行为。
3. 使用 600×400 约束做布局测试，检查长文本溢出。
4. 用 virtual driver 生成预览并人工目检。
5. 注册到 Scene registry，并更新调度示例。

## 8. 新增 DisplayDriver checklist

1. 只在 `src/paperboard/drivers/` 内引入设备依赖。
2. 明确资源打开/关闭、BUSY timeout、sleep 与线程安全语义。
3. 增加无硬件 fake/guardrail 测试。
4. 验证相同帧去重与最小刷新间隔仍由统一管线执行。
5. 在硬件文档中记录实测引脚、设备树、系统版本和排障命令。

## 9. 设计禁区

- 禁止在 API handler 中直接刷屏。
- 禁止为“方便调试”把硬件库 import 到核心模块。
- 禁止用后台线程绕过 scheduler 锁。
- 禁止把密钥写入 YAML 示例、日志或 `/api/v1/config`。
- 禁止为了短期 demo 把 Provider、Scene、Driver 写成一个巨大上帝类。
