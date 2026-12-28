# 冻结清单与证据边界

**记录冻结时间：2026-12-28 14:47:55 +08:00（Asia/Taipei）**

实验窗口：2026-12-27 至 2026-12-28（UTC+8）。标签 `freeze-20261228-144755-taipei` 指向本轮文档、数据和源码快照。冻结时间是证据截止时间，不等于后续提交或上传时间。后续实测应使用新目录和新标签，不覆盖本标签。

[README](README.md) · [BENCHMARK](BENCHMARK.md) · [复现指南](REPRODUCE.md) · [机器可读清单](freeze/release.json)

## 固定的输入与实现

| 项目 | 版本 / 校验来源 |
|---|---|
| Fit、MaxQ | [HF 快照](freeze/assets/snapshot.json)；revision `6e75f4ce8b4f46f3099f64071ebb69f49ff1dd0f`，权重 SHA-256 是各自 `lfs.oid` |
| Q8 视觉、可选 Q4_0 草稿 | [投影](freeze/assets/muse-vision-q8.json) · [DFlash-2](freeze/assets/muse-dflash.json)；ggml-org revision `4d7120d7c9272fb8b6a99856c30d1a551dcbc2aa` |
| 官方 CUDA 引擎与依赖 | [b13581 两个发行包摘要](freeze/assets/runtime.json) |
| 原生改造 | [源码 revision 与 ZIP 摘要](freeze/toolchain/src.json) · [七文件增量补丁](patches/muse-max1.patch) · [应用后的文件哈希](freeze/patched-files.json) |
| 便携构建工具 | [LLVM-MinGW](freeze/toolchain/llvm.json) · [CMake](freeze/toolchain/cmake.json) · [Ninja](freeze/toolchain/ninja.json) |
| 测试二进制 | [本机实际运行的 12 个文件摘要](freeze/tested-binaries.json)，仅作取证对照，不保证其他机器重新链接后字节相同 |

本地交付包的哈希保留在 `local_artifacts_not_published`，用于辨认已有的交付副本，**不是 GitHub Release 下载地址**。源码仓库没有附带 GGUF、EXE、DLL、CUDA 安装包或编译工具本体。运行所需文件使用 [bootstrap](tools/bootstrap.py) 获取；MAX 补丁由 [apply_smax](tools/apply_smax.py) 应用，官方二进制目录不会被补丁覆盖。

## 数据索引

本次共 **11 张表、361 行、81 个去重运行 ID**。不同表有交叠，行粒度可能是一次请求、一次批次或多批汇总，不能把这些行相加当成样本数。完整表原名、行数、SHA-256 见 [tables.json](evidence/tables.json)。

| 表 | 行数 | 对应实验 |
|---|---:|---|
| [scale](evidence/scale.csv) | 27 | 初期 Fit / MaxQ 阶梯、预试与不同设置 |
| [fixed32](evidence/fixed32.csv) | 18 | 固定 32K、总池复测与每路独享对照 |
| [shared32](evidence/shared32.csv) | 13 | 32K 总池，32/40 槽与不等长输入 |
| [speculation](evidence/speculation.csv) | 25 | Low 下的 N-gram / DFlash-2 / 不投机配对 |
| [draft-placement](evidence/draft-placement.csv) | 8 | 4K 下 CPU / GPU 草稿对照，与上一表有重复 |
| [memory](evidence/memory.csv) | 20 | 活跃 KV 位置、闲置 RAM 快照和投机 |
| [context128](evidence/context128.csv) | 58 | 冷启、已驻留新文档、热前缀，每批 122,880 输入 |
| [xhigh](evidence/xhigh.csv) | 18 | 初版 256K 图文，按已完成批次审计 |
| [perf](evidence/perf.csv) | 79 | 新旧配置及判分对照，合计 256 次判分请求 |
| [solo-baselines](evidence/solo-baselines.csv) | 30 | 单槽、短窗口、CPU 与 GPU KV 的历史对照 |
| [solo](evidence/solo.csv) | 65 | MAX、重启和四组参考数据，含真实路由 |

[运行快照](evidence/runs/)保存原运行 ID、按目录时间恢复的 ISO 8601 起始时刻、相关参数和可用的汇总。`recorded_state` 是当时的记录，`ready` / `running` 可能是中断后留下的状态；没有完整汇总的老实验 `summary` 可为空，以相应 CSV 的已完成行及报告限制为准。[日志摘录](evidence/logs/)是设备分配、张量、投机和路由相关行，行首数字是原日志行号。路径改为相对形式、端口占位；不提供个人目录、私网代理、系统备份、生成正文或思考文本。原始完整运行材料在实验机上保留。

## 一致性核对

```powershell
git rev-parse HEAD
git rev-parse 'freeze-20261228-144755-taipei^{commit}'
python -B tools/verify_freeze.py
```

前两项应指向同一提交（切到冻结版本后）。[SHA256SUMS](freeze/SHA256SUMS)覆盖此提交除清单本身以外的版本化文件；哈希按 Git blob 计算，CMD 检出为 CRLF 时在核验中恢复 LF，原始 CSV 和补丁逐字节保留。Git 标签采用附注形式；哈希用于检测变化，不是第三方签名或模型安全认证。离线核验不启动 GPU，硬件复测需要另行执行。

## 与原始工作区的区别

- 仓库采用相对路径，Python 通过 PATH 或 `MUSE_PYTHON` 选择；代理由进程环境设置，没有把本机 SSH 或网络配置带入仓库。
- 保存正式启动器、可复现实验驱动和测试的引擎差异；省去下载缓存、重复编译目录、历史打包程序与系统管理脚本。未引入未获授权的模型镜像或硬件配置修改。
- Fit 是 3.33 BPW 混合精度，不能按 Q4_K_M 作为分母做横向对比。旧的 Q4 KV 和填满上下文路线不属于此次冻结结论。试验性分层设备代码保留供追溯，正式 MAX 未启用该实验开关。
- 第三方版权与许可见 [llama.cpp](notices/LICENSE)、[JSON](notices/licenses/LICENSE-jsonhpp)、[HTTP](notices/vendor/cpp-httplib/LICENSE)、[Wuffs](notices/vendor/wuffs/LICENSE)、[哈希依赖](notices/vendor/hash/)。各外部资产仍服从自己的上游条款。
