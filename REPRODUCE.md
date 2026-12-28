# 构建、复测与排错

**数据冻结：2026-12-28 14:47:55 +08:00（Asia/Taipei）** · [首页](README.md) · [指标定义与结果](BENCHMARK.md) · [版本锁定](FREEZE.md)

以下示例在 Windows PowerShell、仓库根目录执行。`python` 指向 Python 3.11+，实测 3.12.14。不要给 Python 加 `-O`；复测脚本使用断言核对数据。第一次只想看结论不需要模型。

## 1. 不联网核对数据

```powershell
git describe --tags --always
python -B tools/verify_freeze.py
```

只需要 Python 标准库。校验器读取冻结 CSV、运行 JSON 和选定日志，复算两次单路、四路 48 次配对、128K 各阶段及 40 路汇总，并核对补丁、文件校验清单和文档链接。它不启动模型、不读取私有输入，也不会拿本次复算时间替代原始实测时间。`PASS` 不是“已在当前机器重新跑完所有实验”。

## 2. 准备本地运行环境

Windows 11 x64、支持 AVX2 和 AVX-VNNI 的处理器、RTX 5070、匹配 CUDA 13.5 的驱动、Git for Windows、`curl.exe`（支持 `%header{content-range}`）。执行到需要 GPU 的步骤前先检查 `nvidia-smi`。项目不需要 Docker、WSL 或系统级 CUDA 编译器。空间预算见 [首页](README.md)。

```powershell
python -m venv .venv
$env:MUSE_PYTHON = (Resolve-Path .\.venv\Scripts\python.exe).Path
$py = $env:MUSE_PYTHON
& $py -m pip install -r requirements.txt
# 可选：仅向当前终端提供自己的代理；Git、pip 按各自的配置工作。
# $env:MUSE_PROXY = 'http://proxy.example:7890'
& $py -B tools/bootstrap.py --build
.\MUSE-SOLO-MAX.cmd --check
```

`--build` 才构建默认 MAX。省略时得到官方运行时、Fit 和视觉投影，使用 `stock` 或 `long`。额外加 `--maxq` 获取 MaxQ，加 `--dflash` 获取 DFlash-2 草稿。若上游不可达，不要跳过校验或替换为同名不同版本文件。

### 手动分步（替代 bootstrap）

```powershell
& $py -B tools/setup_cuda.py
& $py -B tools/pull.py --model Fit --workers 4
& $py -B tools/get_mm256.py
# 可选对照：
# & $py -B tools/pull.py --model MaxQ
# & $py -B tools/draft_muse.py fetch

& $py -B tools/prepare_smax.py src llvm cmake ninja
& $py -B tools/apply_smax.py
& $py -B tools/build_smax.py config compile stage
```

1. [下载脚本](tools/pull.py)核对上游清单、分段范围、大小及 SHA-256；不要手动写入假校验回执。已有正确权重会重新验证。官方引擎目录是 `runtime/llama-b13581-cuda13.5/`。
2. [工具链准备](tools/prepare_smax.py)下载至 `native-max/`，固定源码和编译器哈希。[补丁应用](tools/apply_smax.py)核对七个目标文件；若已全部匹配则不重复应用，遇到部分修改则拒绝覆盖。
3. [编译脚本](tools/build_smax.py)使用 LLVM-MinGW、CMake、Ninja，生成 `runtime/muse-max1-b13581/`。`GGML_CUDA=OFF` 表示此处不编译 CUDA 内核；`GGML_BACKEND_DL=ON` 动态装入同一 b13581 官方 `ggml-cuda` 插件，启动时还需保留官方目录中的 CUDA 依赖。构建阶段检查补丁标记、版本、`CUDA0`。不要混装不同版本的 GGML DLL。
4. 新构建不可保证时间戳、链接路径和 PE 文件逐字节相同；以源码、补丁、编译配置和运行验收为准。遇 `stage conflict` 请保留旧版本，换全新工作树重建，不要覆盖正在运行的引擎。

## 3. 运行与诊断

```powershell
.\MUSE-SOLO-MAX.cmd             # 默认，补丁引擎，XHigh，单槽
# 或单独运行以下之一：
# .\MUSE-SOLO-MAX.cmd long     # 官方引擎，GPU KV，CPU 输出头
# .\MUSE-SOLO-MAX.cmd stock    # 官方引擎，CPU KV，4/6 线程
# .\MUSE-256K-PERF.cmd          # 官方引擎，四槽共享 256K，闲置快照
```

看到 `READY` 后在另一终端检查 `Invoke-RestMethod http://127.0.0.1:18080/health`。需要换端口用 `& $py -B tools/start_smax.py max --port 18081`。目录中的 `MUSE-SOLO.cmd`、`MUSE-256K.cmd`、`MUSE-128K.cmd` 只作历史对照；不要误把旧档当作 MAX。使用 Ctrl+C 停止实例。

- 默认 `max` 在服务进程里设置 `MUSE_BOUND_KV=1`，清除实验性的 `MUSE_GPU_GLOBALS`。`--no-kv-offload` 是长请求的原始布局，不代表短请求也在 CPU。看 `MUSE_ROUTE`，不要单看启动时的图分段数。
- 客户端要发正数 `max_tokens`，不应把工具定义、系统消息、历史和图片漏出预算。输入与上限之和超过 32,256 或没有正数上限时默认走全长；生成期间不更换存储。加大上限可能使路由变化，不能为提速强行截短任务。
- 只返回推理片段时检查 `finish_reason` 和预算；`length` 不等于完成。显存紧张时先检查其他 GPU 程序、物理内存和提交余量。系统分页文件不增加显存。脚本不会自动改系统配置。

## 4. 按实验阶段重跑

**先停掉常驻服务。** 以下命令相互独立，一次执行一行。每次实验会加载权重，创建临时回环服务并在 `runs/` 下生成本次目录；这不是冻结的 `evidence/`。USB 硬盘可能需要几分钟。终止、不完整流、上下文截断、缓存口径不符或缺少指定批次时要单独标注。不要把重跑文件并入既有冻结数据。

```powershell
# MAX：正式 24 次，再启动独立进程复测 7 次
& $py -B tools/tune_solo.py --bound --t 6 --tb 6 --plan all --draft 4 --ub 128 --poll 50 --extra
& $py -B tools/tune_solo.py --bound --t 6 --tb 6 --plan full --draft 4 --ub 128 --poll 50
# 官方备选与原长文档布局
& $py -B tools/tune_solo.py --t 4 --tb 6 --plan all --draft 8 --ub 256 --poll 100
& $py -B tools/bench_solo256.py reserve --draft 4 --ub 64

# 256K PERF：4 草稿与同条件无投机
& $py -B tools/bench_perf256.py base --plan all --levels 4 --ngram --draft 4 --revisit --ub 128 --load none
& $py -B tools/quality_perf256.py d4
& $py -B tools/bench_perf256.py base --plan all --levels 4 --revisit --ub 128 --load none
& $py -B tools/quality_perf256.py plain
# 初版图文：同进程分批切换并发
& $py -B tools/mm256_load.py --layout room --slots 4 --levels 4 1 2 --ub 128 --label replay --mixed --doc-tokens 131072 --followups 2 --cap 1536

# 128K 纯文本：每个布局先三对，再重启两次各一对
& $py -B tools/bench128.py 4 --label gpu --pairs 3
& $py -B tools/bench128.py 4 --label gpu --pairs 1 --starts 2 --start-id 2
# 32K 动态池：最后不跟数值的 --mixed 表示不跑混合组
& $py -B tools/shared32_q8.py --slots 40 --short 32 36 38 40 --mixed
& $py -B tools/shared32_q8.py --slots 32 --short 16 24 32 --mixed 16 24 32
# 32K 共享池设备位置对照
& $py -B tools/memory_trials.py gpu --levels 1 4 24 32 --reps 3
& $py -B tools/memory_trials.py host --levels 1 4 24 32 --reps 3
# 4K DFlash（需另备 Q4_0 草稿），及 32K N-gram 配对
& $py -B tools/spec_round.py off --plan short
& $py -B tools/spec_round.py dflash --plan short
& $py -B tools/spec_round.py off --plan scale --ctx 32768 --slots 40 --load none --ub 256
& $py -B tools/spec_round.py ngram-bound --plan scale --ctx 32768 --slots 40 --load none --ub 256
# 最早固定槽位测试；MaxQ 需要对应文件
.\retest.cmd Fit
.\retest.cmd MaxQ
```

MAX 验收关注：`/slots` 仅一个 262,144 槽位、`vision=true`、模板 512/256/512、`cache_n=0`、短 → 长 → 短路由，以及 `stop` 与 `length` 分开计数。`--extra` 会加入新的写作和编程题；重启时不加，以免改变历史工作负载。若要严格复算历史数值，使用 [离线校验器](tools/verify_freeze.py)，不要期待不同驱动、采样或设备状态下获得完全相同的秒数。
