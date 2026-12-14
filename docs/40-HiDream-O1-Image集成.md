# 40-HiDream-O1-Image 集成

## 概述

集成 `drbaph/HiDream-O1-Image-Dev-2604-FP8`（ModelScope，FP8 混合精度 ~8.8GB）：
文生图 / 单图编辑 / 多图融合三模式接入 ai_image_studio。

| 项 | 值 |
| --- | --- |
| 架构 | 9B Pixel-level Unified Transformer（UiT），像素级输出（无 VAE / 无独立文本编码器） |
| 权重 | FP8（F8_E4M3 ×377 + F32 ×382 敏感层保精度），bf16 推理 ~17.6GB 显存（3080 20G 实测可跑） |
| 推理引擎 | 官方 transformers 推理（`utils/hidream_engine/` 源码副本） |
| 官方配置 | Dev：28 步 / CFG 0.0（负提示无效）/ shift 1.0；调度器：文生图 flash、单图编辑 flow_match、多图融合 flash |
| 分辨率 | 原生仅支持 2048 级（预定义分辨率按宽高比 snap，最大 3104×1312） |
| 速度（2048²） | flash ~1.6s/步、flow_match ~4s/步（无 flash-attn 慢注意力） |

## 集成方式

### transformers>=5 兼容（不改三方库版本）

当前环境 transformers 5.20.2 与官方 4.57 代码的 API 差异，全部在源码副本内 patch：

1. **ROPE**：5.20 `ROPE_INIT_FUNCTIONS` 无 `'default'` 键 → 副本内映射到内联标准线性 rope（`Qwen3VLTextRotaryEmbedding`）；补 `compute_default_rope_parameters`（5.20 `_init_weights` 调用）。
2. **config**：5.20 用 `rope_parameters` 新 API，老 config 的 `rope_theta/rope_scaling` 被忽略 → 加载时从原始 config.json 读回补到 config 对象（`utils/hidream_util.py::_load`）。
3. **meta rope buffer**：5.20 在 meta 阶段初始化 rope buffer 留下 meta → 加载后重建真实 inv_freq（`_fix_rope`）。
4. **create_causal_mask**：5.20 参数改为 `inputs_embeds`（删 `cache_position`）。
5. **flash-attn**：无 FA 环境走慢注意力（pipeline `use_flash_attn=False`）。

### 代码改动

| 文件 | 改动 |
| --- | --- |
| `utils/hidream_engine/` | 官方推理源码副本（ModelScope 拉取 + 上述 patch；inference.py / models/ 等） |
| `utils/hidream_util.py` | 新增：HiDreamUtil 懒加载单例，接口对齐 qwen/flux2 util（text_to_image / edit_image 单图+多图 / unload / 进度回调 + 中途预览图） |
| `backend/app/services/hidream_service.py` | 新增：任务进度接入 + 互斥卸载（进程内大模型，与 diffusers 系互斥） |
| `backend/app/routers/tasks.py` | execute_task 分发（text-to-image / edit）+ 各分支互斥卸载；submit_edit 白名单加 `hidream-o1-image`；文生图面积上限对 HiDream 放宽至 6M（2048²=4.19M 原生尺寸） |
| `backend/app/schemas.py` | TextToImageRequest 模型正则加 `hidream-o1-image` |
| `backend/app/routers/models.py` | /api/models 列表加 HiDream-O1 Image |
| 前端 `ModelSelector.vue` / `EditImageView.vue` / `HomeView.vue` | 文生图/编辑模型列表、主页模型筛选加 HiDream-O1（编辑默认步数 28） |

## 验证记录

三模式 API 级真实测试（2048×2048，8 步冒烟；`/api/tasks/text-to-image` 与 `/api/tasks/edit`）：

| 模式 | 耗时 | 结果 |
| --- | --- | --- |
| 文生图（flash） | ~12.6s | 树下游读书的机器人：构图/材质/光照符合 prompt |
| 单图编辑（flow_match） | ~30s | 机器人变金色 + 添加煤油灯：指令全部生效且原图结构保留 |
| 多图融合（flash） | ~33.6s | 机器人融入日式园林场景：双参考元素融合自然 |

全量 28 步为前端默认（文生图 ~50s、编辑 ~110s）。加载 ~12-27s，VRAM 稳定 17.6GB。

## 使用

- 文生图 / 编辑页模型下拉选 `HiDream-O1 Image`（编辑页含多图融合，与既有入口一致）。
- 尺寸：前端 ≤2048 任意 16 倍数，后端按 HiDream 预定义分辨率 snap（如 16:9 → 2560×1440）。
- 提示词：Dev 无 CFG，负提示无效；编辑指令式描述（改场景/换元素/融合多图）。
