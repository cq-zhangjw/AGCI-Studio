# 47 - FLUX.3 Klein 接入 + Qwen-Image-2.1 CFG 6.0 与 diffusion-fa 开关

> 状态：已实施 · 日期：2026-12-13
>
> **后续更正（2026-12-14）**：实测 CFG 6.0 出现过拟合，`qwen-image-2.1` 标准版 CFG 已回退为 **2.5**（`config.yaml`、`utils/paths.py` 兜底、`qwen_21_gguf_util.py`、前端 `TextToImageView.vue` 与 `README.md` 均已同步）；本文第 3 节所述 6.0 为当时临时取值，保留作履历。


## 1. 概述

本轮在既有 sd-cli 共通链路下完成三件事：

1. 新增 **FLUX.3 Klein（`flux-3-klein`）** 文生图模型，并接入图像编辑模型列表；
2. `qwen-image-2.1` 标准版默认 CFG 由 2.5 调整为 **6.0**；
3. 新增模型级开关 **`diffusion_fa`**，构造命令时追加 sd-cli 无值开关 `--diffusion-fa`；qwen-image-2.1 默认开启。

## 2. FLUX.3 Klein 接入

### 2.1 模型定位

- BFL 官方将 FLUX.3 Image Klein 定位为面向图像编辑的开放权重模型，支持单图编辑、最多 10 张参考图；文本编码器为 Qwen3-VL-4B。
- 本地命令行逐项探测：
  - 不带视觉塔（mmproj）跑 `-r` 参考图：参考图未被有效利用，输出与参考图无关；
  - 带 mmproj 跑 `-r`：日志出现 `preprocess ref[0] ...`、`EDIT mode --- image.cpp`、`encode_first_stage completed`，参考图被采纳，主体姿态 / 构图有保留；
  - 结论：编辑走与 FLUX.2 相同的 **`-r` 参考图全图编辑**分支，编辑需带 mmproj 视觉塔。

### 2.2 组件路径（相对 `models/image/`）

| 组件 | 路径 |
| --- | --- |
| Diffusion | `flux-3/flux-3-image-klein-Q8_0.gguf` |
| LLM 文本编码器 | `flux-3/llm/Qwen3VL-4B-Instruct-Q8_0.gguf` |
| 视觉塔 mmproj | `flux-3/llm/mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf` |
| VAE | `flux-3/vae/ae.safetensors` |

### 2.3 默认采样参数

16 步 / CFG 1.0 / euler（与蒸馏类模型一致，负向提示不生效）。

### 2.4 代码落点

- `config.yaml`：新增 `flux-3-klein` 完整配置块（含 llm_vision mmproj）。
- `utils/paths.py`：兜底配置同步；`image_model_meta` 透出 `diffusion_fa`。
- `utils/sd_cpp_util.py`：`KNOWN_MODEL_FILES` 补入 diffusion / llm / mmproj 文件名。
- `backend/app/routers/tasks.py`：`_EDITABLE_MODELS` 加入 `flux-3-klein`（白名单外模型编辑请求返回 400 `INVALID_PARAM`）。
- `backend/app/services/qwen_service.py`：`_FLUX_REF_MODELS` 纳入 `flux-3-klein`，走参考图全图编辑，不走画圈 / 遮罩局部标注。
- 前端：`EditImageView.vue` 编辑模型列表与默认步数、`ModelSelector.vue` 默认选项、`TextToImageView.vue` 默认参数、`HomeView.vue` 历史模型识别均补入 `flux-3-klein`。

### 2.5 已知局限

当前 sd-cli 版本下参考图保真度偏弱（背景 / 物种改写较强），属模型与 sd.cpp 适配成熟度问题，非接入错误；后续可评估专用 prompt upsampler。

## 3. Qwen-Image-2.1 CFG 6.0

- `config.yaml`：`qwen-image-2.1` 的 `cfg` 由 2.5 改为 **6.0**。
- 封装层兜底默认值与 docstring 同步更新为 6.0（`qwen_21_gguf_util.py`、`sd_cpp_util.py`）；turbo / 其它模型 CFG 不变。
- 前端文生图页 qwen 默认 CFG 初始值同步为 6.0。

## 4. diffusion_fa 模型级开关

### 4.1 语义

- `--diffusion-fa` 在本地 sd-cli 为废弃别名（等价 `--flash-attn off,diffusion=on`），作为无值布尔开关可被解析（仅打印一条 deprecated 警告），不被识别为未知参数。
- 该开关只管 DiT / diffusion 层 attention，不涉及 VAE decode；VAE 慢与本开关无关。

### 4.2 实现链路

- 配置层：`config.yaml` 模型项可写 `diffusion_fa: true/false`；`paths.image_model_meta` 以 `bool(entry.get("diffusion_fa"))` 透出，`image_sampling` 不下发该字段（前端不消费）。
- 封装层：`sd_cpp_util.SdCppUtil.__init__` 新增 `diffusion_fa: bool = False`；`_build_command` 在 `-r` 参考图之后、extra_args 之前，开关为真时追加 `--diffusion-fa`。
- 代理层：`qwen_21_gguf_util.QwenImage21Util.__init__` 接收并 super 透传。
- 服务层：`qwen_service.get_util` 从 meta 取 `diffusion_fa` 传入封装。
- qwen-image-2.1 配置 `diffusion_fa: true`；其余模型缺省为关闭。

## 5. 验证

- 后端 `compileall -q backend utils` 通过；前端 `npm run build`（含 vue-tsc 类型检查）通过。
- qwen 命令构造实测含 `--cfg-scale 6.0` 与 `--diffusion-fa`；真实文生图出图 1024×1024 RGBA 有效。
- FLUX.3 文生图与编辑各实测一张，日志版本标识 `Version: Flux.3 Image Klein`、`running in Flux.3 FLOW mode`；编辑日志出现参考图预处理与 EDIT mode。
- 临时后端实例（端口 8001）已清理；8000 端口旧进程未触碰。

## 6. 文档同步

- `README.md`：模型一览、组件明细表补入 FLUX.3；qwen CFG 改为 6.0；功能概览模型列举同步。
- `MODEL_CONFIG.md`：已集成模型表补入 FLUX.3 行；下载与自测命令见该文件第 5 节。
