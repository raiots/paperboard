# ROCK 3C 硬件参考（已实测）

本文记录 PaperBoard 当前目标机的**实机探测结果**。修改接线、系统镜像或设备树后必须重新核实并更新本文；不要凭 Raspberry Pi 文档猜测 ROCK 3C 引脚。

## 1. 系统环境

- 主机名：`rock-3c`
- 系统：Debian 12 bookworm
- 内核：`Linux 6.1.84-18-rk2410-nocsf aarch64`
- 用户：`radxa`
- 用户组：`gpio`、`spidev`、`docker`
- 当前部署方式：不用 Docker，直接同步源码后用 `uv` 运行
- 远端目录：`radxa@<rock3c-host>:~/paperboard`（默认 `radxa@rock-3c.local:~/paperboard`，可在 `.env` 通过 `PAPERBOARD_REMOTE` 指定）

## 2. 显示模组

- 型号：Waveshare 3.6inch e-Paper HAT+ (E)
- 面板：E Ink Spectra 6
- 分辨率：600×400
- 颜色：黑、白、红、黄、蓝、绿（6 色）
- 单次全刷时间：约 15 秒
- 制造商建议最小刷新间隔：**180 秒**
- PaperBoard 默认普通刷新间隔：**900 秒**

电子墨水屏不是普通 LCD。频繁全刷会缩短寿命并造成明显闪烁；所有刷新策略必须保守。

## 3. SPI 设备与设备树

当前启用 overlay：

```text
/boot/dtbo/rk3568-spi3-m1-cs0-spidev.dtbo
```

用户态 SPI 设备：

```text
/dev/spidev3.0
bus = 3
device = 0
```

40-pin header 上的 SPI 引脚实测映射：

| 物理 Pin | 信号 | gpiochip/line | Rockchip 引脚 | 设备树功能 |
| --- | --- | --- | --- | --- |
| 19 | DIN / MOSI | `gpiochip4` line `19` | `GPIO4_C3` | `SPI3_MOSI_M1` |
| 21 | DOUT / MISO | 未用于本模组 | — | — |
| 23 | CLK / SCLK | `gpiochip4` line `18` | `GPIO4_C2` | `SPI3_CLK_M1` |
| 24 | CS / CE0 | `gpiochip4` line `22` | `GPIO4_C6` | `SPI3_CS0_M1` |

注意：Waveshare e-Paper 通常只需要 MOSI/CLK/CS；不要假设 MISO 可用于读回状态。状态读取使用独立 `BUSY` GPIO。

## 4. 控制 GPIO 实测映射

以下映射来自 ROCK 3C 实机 `gpioinfo`，对应 Waveshare HAT 的 40-pin header 名称：

| HAT 信号 | 物理 Pin | Raspberry Pi BCM 标称 | ROCK 3C GPIO | line | 内核 pin 标签 |
| --- | --- | --- | --- | --- | --- |
| `RST` | 11 | BCM 17 | `gpiochip3` | `1` | `PIN_11` / `GPIO3_A1` |
| `PWR` | 12 | BCM 18 | `gpiochip3` | `3` | `PIN_12` / `GPIO3_A3` |
| `BUSY` | 18 | BCM 24 | `gpiochip3` | `10` | `PIN_18` / `GPIO3_B2` |
| `DC` | 22 | BCM 25 | `gpiochip3` | `17` | `PIN_22` / `GPIO3_C1` |

建议配置默认值：

```yaml
display:
  mode: waveshare
  width: 600
  height: 400
  hardware:
    spi_bus: 3
    spi_device: 0
    rst_chip: gpiochip3
    rst_line: 1
    power_chip: gpiochip3
    power_line: 3
    busy_chip: gpiochip3
    busy_line: 10
    dc_chip: gpiochip3
    dc_line: 17
```

具体字段以 `config.example.yaml` 和 `src/paperboard/config.py` 为准。

## 5. 电源、刷新与寿命安全规则

1. `waveshare` 模式下最小刷新间隔必须 `>= 180` 秒。
2. 默认刷新间隔使用 900 秒；除非有明确理由，不要下调。
3. 所有物理刷新必须串行执行，禁止多线程同时写 SPI。
4. 刷新前后按数据手册执行 reset / power / command / data 时序。
5. 等待 `BUSY` 必须设置超时；超时是硬件错误，不是无限等待理由。
6. 刷新完成后让面板进入 sleep/deep sleep，降低功耗并保护面板。
7. 进程退出、异常或收到停止信号时，尽量关闭 GPIO line request 并释放 SPI fd。
8. 对完全相同帧做哈希去重，避免因调度 tick 重复刷屏。
9. 临时高优先级内容仍受 180 秒硬限制约束；安全规则高于交互即时性。

## 6. libgpiod 版本注意事项

Debian 12 bookworm 系统包通常是 `libgpiod2` 1.6.x（实测系列为 1.6.3），而 Python `gpiod` v2 wheel 使用内核 GPIO character device ABI，不依赖系统 Python 绑定版本完全一致。

实操原则：

- Python 代码使用 `gpiod` v2 API（line request / chip path），不要混用 v1 教程。
- Linux 6.1 内核支持 GPIO cdev；关键前提是用户能访问 `/dev/gpiochip*`。
- `radxa` 已在 `gpio` 组；若权限异常，先检查组是否生效（重新登录或 `id`）。
- 诊断时使用系统 `gpioinfo`/`gpiodetect` 只做只读检查。
- 不要把 Raspberry Pi 的 `RPi.GPIO` 示例照搬到 ROCK 3C。

## 7. 远端 `uv` 工作流

ROCK 3C 已安装用户级 `uv`：`/home/radxa/.local/bin/uv`。非交互 SSH 默认 PATH 可能不包含该目录，因此远端命令必须显式加：

```bash
export PATH="$HOME/.local/bin:$PATH"
```

仓库根目录的 `.python-version` 固定为 `3.12`（对应 `pyproject.toml` 中的 `>=3.12,<3.14`），避免远端 `uv` 自动拉取尚未提供预编译 wheel 的 Python 3.14 而在 ARM64 上触发 `pydantic-core` Rust 编译。

推荐流程：

```bash
# 只同步代码
./scripts/sync-rock3c.sh --sync-only

# 同步并运行无硬件测试
./scripts/sync-rock3c.sh --test

# 同步、安装 Linux hardware extra 并运行测试
./scripts/sync-rock3c.sh --test --hardware

# 同步并前台启动服务（真实硬件模式需远端 config.yaml 明确启用）
./scripts/sync-rock3c.sh --run --hardware
```

脚本默认排除 `.git`、`.venv`、缓存、`data/`、`output/`、`.env` 与 `config.yaml`，避免覆盖机器本地密钥和运行数据。

## 8. 只读排障命令

在 ROCK 3C 上优先使用只读命令确认状态：

```bash
uname -a
id
ls -l /dev/spidev3.0 /dev/gpiochip3 /dev/gpiochip4
gpiodetect
gpioinfo gpiochip3
gpioinfo gpiochip4
sudo cat /proc/device-tree/chosen/overlay* 2>/dev/null || true
```

未经许可不要重启设备、重载 overlay、停止其他服务或修改 `/boot`。若需要改动启动配置，先备份并明确回滚路径。
