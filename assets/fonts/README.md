# 霞鹜文楷屏幕阅读版

PaperBoard 优先使用 [LXGW WenKai Screen v1.530](https://github.com/lxgw/LxgwWenKai-Screen/releases/tag/v1.530)（SIL OFL 1.1）渲染中英文。字体文件约 25 MiB，反复更新会增加 Git 历史体积，因此本目录忽略 `.ttf`、`.otf` 和 `.ttc` 文件。

在 macOS 的仓库根目录执行以下命令。

```bash
./scripts/install-fonts.sh
./scripts/sync-rock3c.sh --sync-only
```

安装脚本下载 `LXGWWenKaiScreen.ttf` 并校验 SHA-256。已有文件校验通过时可离线重复运行。同步脚本通过 rsync 复制工作目录，包含 Git 忽略的字体。先安装再同步，避免同步时删除目标机上单独安装在本目录的字体。两端重启 PaperBoard 后会优先加载同一份字形，避免系统字体差异影响排版。

未安装时会尝试系统文楷、系统中英文字体和 Pillow 默认字体。缺少中文字体的环境仍可运行测试，但可能无法显示汉字。
