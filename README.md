# Muse Glimmer 1.5 30B · RTX 5070 12 GB

**冻结时间：2026-12-28 14:47:55 +08:00（Asia/Taipei）** · 实测：2026-12-27 至 12-28 · [冻结清单](freeze/release.json) · [全部压测结果](BENCHMARK.md) · [构建与复测](REPRODUCE.md)

这是一个 Windows 原生的本地推理工程，包含单路按请求分配 KV 的 llama.cpp 补丁、多路启动器、复测脚本和脱敏数据。**在同一台 RTX 5070 上，中文写作与 Python 两题的单路合计吞吐由 29.59 提至 51.70 token/s；重启后为 51.73。** 这两题都使用短输入、XHigh，且自然结束。换成 131,570 token 的新图文，默认档要约 240 秒才能完成。两类负载的选择不同。

> **关于“5070 Q4 特化版”**：这是检索用的俗称，不是主模型量化规格。本轮使用 [ahpah 的 Smart-12GB 混合精度 GGUF](https://huggingface.co/ahpah/Muse-Glimmer-1.5-30B-Uncensored-Smart-12GB-GGUF/tree/6e75f4ce8b4f46f3099f64071ebb69f49ff1dd0f)。默认 Fit 为 3.33 BPW，对照 MaxQ 为 3.46 BPW；两者均包含 IQ4_XS 和更低/更高精度张量，均不是标准 Q4_K_M。明确的 Q4_0 是可选 DFlash-2 **草稿模型权重**。本冻结版使用 Q8_0 K/V，默认 N-gram 不需要草稿模型。见 [Fit 张量统计](evidence/logs/20261228-084559-smax-bound-t6b6-none-d4-all.txt#L1-L12) 和 [MaxQ 张量统计](evidence/logs/20261227-032713-MaxQ-scale.txt)。

## 从用途选入口

| 你要做什么 | 从仓库根目录启动 | 在这台机器上测到了什么 |
|---|---|---|
| 一人写作、编程，偶尔发长文 | `MUSE-SOLO-MAX.cmd` | 短输入四个开放任务 46.72–51.73 TPS；需要编译补丁版 |
| 经常一次读约 128K，之后要生成长回答 | `MUSE-SOLO-MAX.cmd long` | 长图文纯解码 26.08 TPS，含首次读入 1.67 TPS |
| 想先用官方引擎，不编译 | `MUSE-SOLO-MAX.cmd stock` | 中文和代码两题合计 33.31 TPS；长图文 183.73 秒完成 |
| 四个并发会话，多轮图文 | `MUSE-256K-PERF.cmd` | 4 路共享 256K，首批 5.26、相同图文热追问 44.02 TPS，均为总吞吐 |
| 只想核对已记录的数字 | `python -B tools/verify_freeze.py` | 只读本地数据，不下载模型，不启动 GPU |

**不要把 40 路的 436.96 TPS 当成单路速度。** 那是 32K 总池、Low、每路约 206 token 输入、每路固定输出 512 token 的短文本批处理，两轮平均每个请求 11.03 TPS。上述 TPS 包含思考 token，不是可见汉字/秒。详见 [BENCHMARK](BENCHMARK.md)。

## 获取与运行

Git 里是**源码与证据**，不是安装好模型的整机镜像。Windows 11 x64、Git for Windows、Python 3.11+、较新 `curl.exe`、支持 CUDA 13.5 的 NVIDIA 驱动和 `nvidia-smi` 是运行前提。测试机为 i5-14400F（AVX2 / AVX-VNNI）、32 GB DDR4-2400；原生构建针对这类 x64 CPU。Fit 和 Q8 视觉两份权重共约 13.68 GB，建议新目录至少留 25 GiB；另装 MaxQ、草稿及编译器时建议留 40 GiB。用已具备访问权限的账户克隆：

```powershell
git clone --branch freeze-20261228-144755-taipei https://github.com/wikigsroom/glimmer-1.5-5070.git
cd glimmer-1.5-5070
python -B tools/verify_freeze.py
```

**只复算不需要任何第三方 Python 包。** 要实际运行，下面两种安装方式任选一种。建议使用独立 Python 虚拟环境；`Pillow` 用于生成压测图卡。需要代理时在本机设置 `MUSE_PROXY`，Git 和 pip 的代理另由本机配置，切勿提交凭据。首次运行会从 GitHub 和 Hugging Face 获取锁定的文件；不会修改驱动、BIOS、系统分页设置或全局 Python。

```powershell
python -m venv .venv
$env:MUSE_PYTHON = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $env:MUSE_PYTHON -m pip install -r requirements.txt

# A. 官方引擎 + Fit + 视觉投影，不编译
& $env:MUSE_PYTHON -B tools/bootstrap.py
.\MUSE-SOLO-MAX.cmd stock
```

```powershell
# B. 需要 51.70 TPS 对应的按需 KV 路径：使用同一虚拟环境，在仓库根目录执行
& $env:MUSE_PYTHON -B tools/bootstrap.py --build
.\MUSE-SOLO-MAX.cmd --check
.\MUSE-SOLO-MAX.cmd
```

`--build` 会下载按 SHA-256 固定的便携工具链、取 b13581 源码、应用 [七文件补丁](patches/muse-max1.patch)，复用官方同版本 CUDA 插件。详见 [逐步构建与排错](REPRODUCE.md)。`--check` 是本地文件和命令检查，不会加载模型；先准备对应档位的依赖。切换模式请先 `Ctrl+C` 结束旧进程，避免端口或显存冲突。新克隆不要在原有模型目录上做强制覆盖。

## 接口与速度的关键条件

服务只监听本机，看到 `READY` 后使用 OpenAI 兼容地址 `http://127.0.0.1:18080/v1`，模型别名 `muse-local`。USB 机械盘的最终两次冷加载耗时约 232 秒与 253 秒，未计入请求 TPS。

```powershell
$body = @{
  model = 'muse-local'; reasoning_effort = 'xhigh'; max_tokens = 8192
  temperature = 0; cache_prompt = $false; stream = $false
  messages = @(@{role='user'; content='用 Python 实现一个稳定去重函数，补上类型注解和两个断言。'})
} | ConvertTo-Json -Depth 6
$reply = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:18080/v1/chat/completions' `
  -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body))
$reply.choices[0].message.content
$reply.usage
```

示例便于查看完整答案；正式压测用流式响应。XHigh 可能先生成较长的推理过程，输出上限也包含思考。不要为了触发快速路径而截断任务。

### 为什么 256K 服务也能快速处理短请求？

`max` 在**请求开始、槽位已清空**时判断，并且一次只处理一个序列：

```text
已分词输入（模板 + 历史 + 图像） + 正数输出上限 + 512 ≤ 32768
    成立 → 32K 物理 GPU KV，计算图 2 段
    否则 → 完整 256K CPU KV，计算图 314 段
```

例如 `max_tokens=8192` 时，实际输入最多 24,064 token 才进入 GPU 路径。未给输出上限且服务端也无限制时走全长路径。可从日志的 `MUSE_ROUTE kv=cuda32768` 或 `kv=full262144` 判断。模型不重载，逻辑上下文仍为 262,144。**这不是逐 token 迁移、跨会话前缀缓存或把 256K 全放进显卡。** 全长回退也不等于手动 `long` 档，后者需要不同的权重放置。未做 256K 填满测试。

## 仓库地图

| 内容 | 位置 |
|---|---|
| 计时口径、硬件、完整对照、失败案例 | [BENCHMARK.md](BENCHMARK.md) |
| 从源码重建、按阶段重跑、常见问题 | [REPRODUCE.md](REPRODUCE.md) |
| 版本、资产来源、构建输入与校验约定 | [FREEZE.md](FREEZE.md) · [冻结元数据](freeze/release.json) |
| 原始 CSV 的逐表校验值与记录数 | [表索引](evidence/tables.json) · [运行快照](evidence/runs/) · [日志摘录](evidence/logs/) |
| 关键代码 | [请求路由补丁](patches/muse-max1.patch) · [启动器](tools/start_smax.py) · [压测驱动](tools/tune_solo.py) · [离线校验](tools/verify_freeze.py) |

运行生成的 `runs/`、模型、构建目录与缓存均在版本控制之外。仓库只发布脱敏指标、合成工作负载、脚本和补丁，不含用户文档、原始生成内容、SSH 配置或本机代理地址。上游 Uncensored 权重可能产生不安全输出；本项目定位为单机可信环境实验，服务不应裸露到公网。不要自动执行模型生成的代码。

## 来源与范围

基于 [llama.cpp b13581](https://github.com/ggml-org/llama.cpp/tree/50283ac0e2d0eb3ff3b7b12cbf24cb46ffad9abb) 的独立本机实验，非 NVIDIA、Meta 或量化作者的官方性能承诺。上游代码许可见 [notices](notices/LICENSE)；模型、投影、草稿、第三方工具链按各自上游条款获取和使用，仓库没有重新分发这些权重或预编译运行库。版本冻结不代表已做完整回归、质量等价证明或生产 SLA。
