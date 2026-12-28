# MUSE Desktop 1.2.1 · Windows x64

在 Windows 托盘中管理 **Muse Glimmer 1.5 30B**。需要时启动模型，用支持 OpenAI 接口的客户端对话；用完可以卸载模型，保留面板和磁盘上的权重。面板负责管理服务，不是聊天窗口。

**[下载 Windows x64 压缩包](https://github.com/wikigsroom/glimmer-1.5-5070/releases/download/desktop-v1.2.1/MUSE-Desktop-1.2.1-win-x64.zip)** · [SHA-256 校验文件](https://github.com/wikigsroom/glimmer-1.5-5070/releases/download/desktop-v1.2.1/MUSE-Desktop-1.2.1-win-x64.zip.sha256) · [正式版说明](https://github.com/wikigsroom/glimmer-1.5-5070/releases/tag/desktop-v1.2.1) · [完整图文手册](../desktop/README.md)

![MUSE Desktop 1.2.1 模型管理：选择日常加速、设置空闲时间并启动模型](../desktop/screenshots/model.png)

*实机截图使用独立端口 `18081`，全新安装默认 `18080`。截图中的面板尚未加载模型；显存是整张显卡的用量，包含当时正在运行的另一项推理服务。*

> [!WARNING]
> 桌面端启动模型后会监听 **`0.0.0.0`，即所有 IPv4 网卡**，包括 VPN 和虚拟网卡。API 使用明文 HTTP，没有身份验证。请在启动前用防火墙限制可信来源，不要把端口映射到公网。关闭窗口只会返回托盘，**不会停止服务**。

## 第一次使用

参考硬件为 RTX 5070 12 GB、32 GB 内存，CPU 支持 AVX2 / AVX-VNNI。需要 Windows 11 x64、兼容 CUDA 13.5 的 NVIDIA 驱动、`nvidia-smi` 和新版 `curl.exe`。发行包包含面板、Python 和安装脚本；首次安装会联网获取引擎、Fit 主模型与 Q8 视觉投影，后两项合计约 **13.68 GB**。

1. 下载上方 ZIP 和校验文件，按[安装说明](../desktop/README.md#安装与升级)核对 SHA-256。程序未签名。完整解压到可写短路径，例如 `D:\MUSE`。请勿只复制 EXE，也不要选择 GitHub 的 Source code。
2. 阅读[随包说明和许可](../desktop/使用说明.txt)，双击解压根目录的 `Setup-MUSE.cmd`，根据下表输入 `1` 或 `2`。直接回车取消，不联网。
3. 安装成功后，双击 `MUSE Desktop\MUSE Desktop.exe`。在「模型管理」选择与安装方式相符的预设，点击 **启动模型**。冷启动可能需要几分钟。
4. 等到 **已就绪**，点击底栏的 **测试连接**。成功后，把下面的基址和模型名填入客户端。

| 安装选项 | 适合谁 | 在面板中选择 | 建议可用空间 |
| --- | --- | --- | --- |
| **1 · 编译 MAX** | 日常问答、写作、编程；另需 Git for Windows | **日常加速（推荐）** · SOLO MAX | 40 GiB |
| **2 · 官方引擎** | 不想编译，或主要处理长文 | 原版引擎 · SOLO STOCK / 长文处理 · SOLO LONG | 25 GiB |

已有匹配的推理环境？先从托盘「完全退出」，备份后仅替换原项目中的整个 `MUSE Desktop` 文件夹。保留原有辅助脚本、运行库、权重和 `desktop-data`，不用重复下载模型。

## 连接客户端

| 客户端设置 | 填写内容 |
| --- | --- |
| 接口类型 | OpenAI 兼容 · Chat Completions |
| 本机 Base URL | `http://127.0.0.1:18080/v1`，改过端口就复制面板底栏的实际地址 |
| 其他设备 Base URL | 点「局域网地址」，复制双方可互通的网卡地址；不要填 `0.0.0.0` 或 `127.0.0.1` |
| 模型名 | `muse-local` |
| API Key | 服务端不需要；不要填写真实云服务密钥 |

[用 PowerShell 发出第一条请求](../desktop/README.md#连接与测试) · [排查端口、显存和安装问题](../desktop/README.md#常见问题)

## 界面与用法

### 怎么选预设？

单人使用默认选 **日常加速（推荐）**。经常处理接近 128K 的长文，选「长文处理」；多个客户端连续追问，选「并发加速」。需要更换预设时先卸载模型。[七种预设及 MAX 加速条件](../desktop/README.md#如何选择运行预设)

![深色预设菜单：七种中文名称、对应的原名、容量和使用场景](../desktop/screenshots/profiles.png)

### 运行监控

查看最近 60 秒的显存、GPU 利用率、温度和功耗。启动异常时，先看右侧事件日志。导出分享前，请检查本机路径和请求信息。

![运行监控：四项 GPU 曲线、内存余量和事件日志](../desktop/screenshots/monitor.png)

### 系统设置和托盘

卸载模型后可修改并保存 API 端口。「登录时启动」只启动托盘，不加载模型。单击托盘图标恢复面板，右键可启动、卸载、重启或完全退出。默认空闲 15 分钟自动卸载，下一次使用前需手动启动模型。

![系统设置：调整端口、启用登录时启动、窗口置顶或完全退出](../desktop/screenshots/settings.png)

### 关于

在这里核对桌面版本、显卡型号和各预设的参数区别。**四路共享 256K** 表示四个请求共用总容量，不是每路独享 256K。

![关于：MUSE Desktop v1.2.1 和运行预设对照表](../desktop/screenshots/about.png)

## 命令行、性能与复现

本仓库同时保留 2026-12-28 冻结的 RTX 5070 命令行实验。它的命令行启动器仍只监听本机，与桌面端的监听范围不同。基准数据适用于记录中的硬件、任务和参数，并非桌面端的保底速度。

[原始工程说明](../README.md) · [性能实测](../BENCHMARK.md) · [复现步骤](../REPRODUCE.md) · [冻结范围](../FREEZE.md) · [桌面构建与验证](../desktop/README.md#构建及验证)

本项目不是 Meta 官方应用。模型、投影、引擎、工具链和驱动受各自的[上游许可](../desktop/使用说明.txt)约束。
