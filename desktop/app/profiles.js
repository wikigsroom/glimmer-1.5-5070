'use strict';
// Loaded locally by the renderer and required by the tray. IDs are persisted in settings.
const presets = {
  max: {
    name:'日常加速（推荐）', legacy:'SOLO MAX', scope:'单路 256K',
    summary:'单人问答、写作和编程，短请求可用 GPU 加速',
    hint:'SOLO MAX 适合单人写作、编程和偶尔读长文。短请求可用 GPU 加速。',
    detail:'文档推荐的单人方案，需定制引擎。使用 32K GPU 缓存需满足：单路空槽、显存可用、max_tokens 为正，且输入词元数 + max_tokens + 512 ≤ 32,768。否则使用 256K CPU 缓存。'
  },
  long: {
    name:'长文处理', legacy:'SOLO LONG', scope:'单路 256K',
    summary:'阅读长文档或生成长回答，为上下文预留显存',
    hint:'适合长文档分析和长回答。将输出层放到 CPU，为长上下文预留显存。',
    detail:'输出层交给 CPU，微批量降到 64，给长文档和长回答留出更多显存。推测解码每次最多预测 4 个词元。'
  },
  stock: {
    name:'原版引擎', legacy:'SOLO STOCK', scope:'单路 256K',
    summary:'使用官方引擎，对比性能或排查兼容性问题',
    hint:'无需编译定制引擎。用官方版本对比性能、排查兼容性问题，不启用短请求加速。',
    detail:'使用官方引擎排查兼容性问题。生成线程 4、批处理线程 6、微批量 256，推测解码每次最多预测 8 个词元。'
  },
  solo: {
    name:'标准单路', legacy:'SOLO', scope:'单路 256K',
    summary:'一次处理一个请求，不复用上次的提示缓存',
    hint:'一次只处理一个请求。使用标准单路配置，将上下文缓存放在系统内存中，不跨请求复用。',
    detail:'使用基础单路参数，上下文缓存在系统内存中，每次请求独立处理。'
  },
  perf: {
    name:'并发加速', legacy:'256K PERF', scope:'四路共享 256K',
    summary:'保留会话缓存，适合多个重复或连续任务',
    hint:'四路共享 256K 上下文。保留空闲会话缓存，适合多组连续问答或重复任务。',
    detail:'固定显存分配，启用推测解码（最多 4 个词元），用至多 4 GiB 内存缓存空闲会话，便于复用相同前缀。'
  },
  '256k': {
    name:'自动分配', legacy:'256K', scope:'四路共享 256K',
    summary:'启动时按可用显存选择常规或节省显存的配置',
    hint:'四路共享 256K 上下文。启动时按空闲显存调整模型在显卡与系统内存中的分配。',
    detail:'启动时可用显存达到 11,000 MiB 用常规配置，10,400 至 10,999 MiB 用省显存配置，更低时不启动。'
  },
  '128k': {
    name:'纯文本并发', legacy:'128K', scope:'四路共享 128K',
    summary:'只处理文字，不加载图像模块',
    hint:'四路共享 128K 上下文。只处理文字，不加载视觉投影，也不接受图片输入。',
    detail:'不加载视觉投影，只处理文字。上下文减半不代表所需显存减半。'
  }
};
if (typeof module !== 'undefined') module.exports=presets;
