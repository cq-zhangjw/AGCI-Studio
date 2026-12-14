# 48 - ERNIE-Image / ERNIE-Image Turbo GGUF 接入

> 状态：已实施 · 日期：2026-12-14

## 1. 概述

在既有 sd.cpp `sd-cli.exe` 共通链路下，接入百度 **ERNIE-Image** SFT 标准版与其 **Turbo（DMD+RL 蒸馏）** 版本，均以 **Q8_0 GGUF** 权重运行。本轮与早期 diffusers 路线（docs/17、docs/20）相互独立：不复活 torch / diffusers 依赖，全部走子进程 GGUF 引擎。

要点：

- 纯文生图模型：不支持参考图 / 编辑 / inpaint / outpaint；宽高须为 16 的倍数。
- 文本编码器为 **Ministral-3-3b**（须 safetensors，引擎不接受 GGUF 编码器）；VAE 复用本地 FLUX.2 VAE，不重复下载。
- 仅下载 Q8 量化文件，未拉取 BF16 / F16 / Q2–Q6 / UD 等其它量化。

## 2. 模型定位与采样参数

| 模型 ID | 版本 | 步数 | CFG | 采样器 | 说明 |
| --- | --- | --- | --- | --- | --- |
| `ernie-image` | ERNIE-Image（SFT） | 50 | 4.0 | euler | 标准版，支持负向提示 |
| `ernie-image-turbo` | ERNIE-Image Turbo（蒸馏） | 8 | 1.0 | euler | 蒸馏快出图，负向提示不生效 |

参数取自 unsloth 模型卡官方推荐（标准版 `guidance_scale=4.0`、`num_inference_steps=50`；Turbo `guidance_scale=1.0`、`num_inference_steps=8`）。两模型均无独立 flow-shift / sigmas，由引擎 FLOW 模式默认调度。

## 3. 组件路径（相对 `models/image/`）

| 组件 | ernie-image | ernie-image-turbo |
| --- | --- | --- |
| Diffusion | `ernie-image/ernie-image-Q8_0.gguf` | `ernie-image-turbo/ernie-image-turbo-Q8_0.gguf` |
| LLM 文本编码器 | `ernie-image/llm/ministral-3-3b.safetensors` | 复用标准版编码器（同上） |
| 视觉塔 mmproj | 无 | 无 |
| VAE | `flux-2/vae/flux2-vae.safetensors`（复用 FLUX.2） | 同上 |
| tokenizer | 无 | 无 |

权重体量（RTX 3080 20G 实测）：DiT Q8 约 8.29GB，Ministral 编码器约 7.34GB，VAE 约 0.16GB；auto-fit 后总显存占用约 **14.99GB**，全部驻留 CUDA0，余量约 5GB。

## 4. 模型来源与获取

### 4.1 标准版（modelscope 优先）

- Diffusion Q8：modelscope 仓库 `unsloth/ERNIE-Image-GGUF`，文件 `ernie-image-Q8_0.gguf`（8,694,907,584 字节）。
- 文本编码器：modelscope 仓库 `Comfy-Org/ERNIE-Image`，文件 `text_encoders/ministral-3-3b.safetensors`（7,717,637,511 字节）；下载落地后位于 `llm/text_encoders/` 子目录，需展平到 `llm/`。
- VAE：`Comfy-Org/ERNIE-Image` 内 `vae/flux2-vae.safetensors` 与本地 FLUX.2 VAE 为同款权重，直接复用本地 `flux-2/vae/flux2-vae.safetensors`。
- 同仓库的 `ernie-image-prompt-enhancer.safetensors`（Prompt Enhancer，6.88GB）sd.cpp 单文件路线不需要，未下载。

### 4.2 Turbo（modelscope 无镜像，hf-mirror 兜底）

- modelscope 全站无 Turbo GGUF 镜像（已探测 `unsloth` / `Comfy-Org` 等候选仓库，仅标准版与原始 safetensors）。
- 兜底经 HF 镜像 `HF_ENDPOINT=https://hf-mirror.com`，从 `unsloth/ERNIE-Image-Turbo-GGUF` 仅取 Q8 文件 `ernie-image-turbo-Q8_0.gguf`（8,694,907,584 字节）；本地与远端字节数逐字节一致，无 `.incomplete` 残留。

下载命令详见 `MODEL_CONFIG.md` 第 6 节。

## 5. 代码落点

### 5.1 后端配置（双写同步）

- `config.yaml` → `image.sd-cli.model_config`：新增 `ernie-image`、`ernie-image-turbo` 两条配置块（`diffusion` / `llm` / `llm_vision: ""` / `vae` / `steps` / `cfg` / `sampler`）。
- `utils/paths.py`：`_DEFAULTS` 内置兜底同步上述两条；`image_components` / `image_model_meta` / `image_sampling` 由配置驱动，无需新增解析逻辑。
- `utils/sd_cpp_util.py`：自动发现兜底清单 `KNOWN_MODEL_FILES` 补入两个 diffusion 文件名与 `ministral-3-3b.safetensors`（VAE 复用的 `flux2-vae.safetensors` 已在列）。

### 5.2 未加入编辑 / 参考图白名单

- `backend/app/routers/tasks.py` 的 `_EDITABLE_MODELS`：**未**加入 ERNIE（纯文生图，编辑请求应被拦截）。
- `backend/app/services/qwen_service.py` 的 `_FLUX_REF_MODELS`：**未**加入 ERNIE（不走参考图全图编辑分支）。
- `schemas.py` 的 `model` 字段为通用正则 `^[a-z0-9][a-z0-9.-]*$`，新模型 ID 符合规范，无需改动。

### 5.3 前端兜底表

- `frontend/src/views/TextToImageView.vue`：`MODEL_STEP_DEFAULT` / `MODEL_CFG_DEFAULT` 补入 ERNIE 标准版与 Turbo 的步数、CFG 默认值。
- `frontend/src/components/ModelSelector.vue`：`DEFAULT_OPTIONS` 补入两个 ERNIE 选项（后端 `/api/models` 下发后覆盖）。
- `frontend/src/views/HomeView.vue`：历史模型名归一化映射补入 `ernie` 分支（含 turbo 判定）。

## 6. CLI 冒烟实测

未接入配置前，先以 `sd-cli.exe` 直跑小图（512×512）验证链路：

| 模型 | 采样步数 | 采样耗时 | VAE 解码 | 总耗时 | 结果 |
| --- | --- | --- | --- | --- | --- |
| ernie-image（冒烟 20 步） | 20 | 16.44s | 0.54s | 18.95s | 出图有效，提示词贴合 |
| ernie-image-turbo | 8 | 5.20s | 0.39s | 7.33s | 出图有效，8 步质量良好 |

关键日志：

- 引擎识别：`Version: Ernie Image`；DiT 图计划 `ernie_image build cached graph cut plan done`。
- 编码器：`ministral3.3b build cached graph cut plan done`；safetensors 加载正常。
- 调度：`running in FLOW mode`、`sampling using Euler method`。
- VAE 复用 FLUX.2 解码器，`latent 1 decoded` 正常，无解码错误。

## 7. 已知局限

- **Prompt Enhancer 未接入**：官方推理可叠加轻量 Prompt Enhancer 扩充简短输入；当前 sd.cpp 单文件路线不加载该编码器，复杂长指令遵循以主模型自身能力为准。
- **Turbo 权重来源受限**：modelscope 暂无 Turbo GGUF 镜像，当前依赖 hf-mirror；若镜像不可用需改从 HF 官方拉取。
- **显存偏紧**：标准版 DiT + 编码器合计约 15GB，20G 卡余量不大；并发或长序列提示词下可能触发 auto-fit offload，速度相应下降。
- **纯文生图**：不开放参考图编辑 / 多图融合 / 扩图；前端编辑页不会列出这两个模型。

## 8. 验证

- 后端导入校验通过：`utils.paths.image_model_configs()` 列出 10 个图像模型，ERNIE 两条组件路径（diffusion / llm / vae）`exists=True`，采样参数分别为 `50 / 4.0 / euler` 与 `8 / 1.0 / euler`。
- 封装层命令拼装：`llm_vision` / `tokenizer` 为空时跳过对应 CLI 参数；`flow_shift` / `sigmas` 缺省不传；与既有模型同一套 `SdCppUtil` 链路，无需新建 util 类。
- CLI 冒烟两组均出图有效（见第 6 节）。

## 9. 文档同步

- `MODEL_CONFIG.md`：已集成模型表补入 ERNIE 两行；第 6 节给出 modelscope / hf-mirror 下载命令与两条 `sd-cli` 自测命令。
- `README.md`：模型一览、组件明细、功能概览枚举补入 ERNIE-Image / Turbo。
