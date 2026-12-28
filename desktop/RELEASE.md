## Windows x64 正式版

1.2.1 补齐了新机器安装所需的辅助脚本、MAX 补丁、校验资料和中文安装入口。[查看本版实机截图与操作手册](https://github.com/wikigsroom/glimmer-1.5-5070/blob/desktop-v1.2.1/desktop/README.md)。

请选择下方 **`MUSE-Desktop-1.2.1-win-x64.zip`**，不是 GitHub 自动生成的 Source code。旁边的 `.sha256` 文件用于核对压缩包。程序未签名，请完整解压到可写目录，勿只移动 EXE。

### 安装或升级

- **新机器**：阅读 `使用说明.txt`，双击根目录 `Setup-MUSE.cmd`。输入 **1** 安装官方引擎并编译「日常加速（推荐）」MAX（需 Git for Windows，建议预留 40 GiB）；输入 **2** 免编译安装，之后在面板选择「原版引擎」或「长文处理」（建议预留 25 GiB）。回车取消，不联网。
- **已有匹配的模型和推理环境**：先从托盘完全退出，备份后仅替换项目根目录下的 `MUSE Desktop` 文件夹，保留模型、引擎、辅助脚本和 `desktop-data`，无需重新下载权重。
- **启动**：双击 `MUSE Desktop\MUSE Desktop.exe`，点击「启动模型」。面板常驻托盘，默认空闲 15 分钟卸载。首次默认选用 MAX，已有设置保持不变。

包内含 Electron、Python、面板、运行脚本、MAX 补丁和安装校验资料。**不含模型、视觉投影、CUDA 推理运行库或驱动**。首次安装从上游获取 Fit 和 Q8 投影（共约 13.68 GB），另下载引擎及所选编译工具。请遵守各自上游条款。参考环境为 Windows 11 x64、AVX2 / AVX-VNNI、RTX 5070 12 GB、32 GB 内存，需要 CUDA 13.5 兼容驱动、`nvidia-smi` 和新版 `curl.exe`。

### 连接及安全

桌面端七种预设在模型启动后监听 **`0.0.0.0`（全部 IPv4 网卡，包含 VPN）**。API **没有身份验证**，请用防火墙限制可信来源，切勿暴露到公网。默认本机基址 `http://127.0.0.1:18080/v1`，模型名 `muse-local`。其他设备请用面板「局域网地址」中的实际 IP。关闭窗口只返回托盘，卸载模型或完全退出才会停止服务。

[选择运行预设与 MAX 快速路径条件](https://github.com/wikigsroom/glimmer-1.5-5070/blob/desktop-v1.2.1/desktop/README.md#如何选择运行预设) · [API 示例与故障排查](https://github.com/wikigsroom/glimmer-1.5-5070/blob/desktop-v1.2.1/desktop/README.md#连接与测试)
