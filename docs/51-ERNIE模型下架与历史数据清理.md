# 51 - ERNIE-Image / Turbo 下架入口与历史数据清理

> 状态：已实施 · 日期：2026-12-15

## 1. 背景

批量回归测试中，`ernie-image` 与 `ernie-image-turbo` 产出大量纯白白板图（均值 255、方差 0，8.4~32KB），正常产物为 1.8~2.0MB。排查结论：

- 白板与正常任务在引擎日志、采样参数上完全同构：同内部生成尺寸、Euler 采样跑完、VAE 解码成功、保存成功，无 error / warn / NaN，也无任何 NSFW / 拦截 / 拒绝 / 内容策略记录，任务状态均为 succeeded。
- 本地 GGUF 链路不挂云端审核器，基本排除 NSFW 内容审查触发；同配置一好一坏更接近采样 latent 数值塌缩。
- 嫌疑方向为模型 / 引擎适配层：复用 FLUX.2 VAE、文本编码器 Ministral-3-3b 条件注入、Q8_0 量化与该 sd.cpp 引擎的数值适配，以及步数 / guidance 与官方推荐参数的偏差。

短期无法在本项目侧根治，经确认决定：**下架这两个模型的前端 / 后端入口，并清理全部历史记录与产物文件**。

## 2. 入口下架范围

### 2.1 后端配置

- `config.yaml` → `image.sd-cli.model_config`：移除 `ernie-image`、`ernie-image-turbo` 两个模型块。
- `utils/paths.py`：
  - `MODEL_PROMPT_DOCS` 移除两个 ernie 模型族的提示词文档映射；
  - `_DEFAULTS.image.sd-cli.model_config` 移除对应两个兜底块。
- `utils/sd_cpp_util.py`：`KNOWN_MODEL_FILES["diffusion_model"]` 移除两个 ernie 权重文件名候选。

### 2.2 前端

- `components/ModelSelector.vue`：内置兜底候选列表移除两项。
- `views/TextToImageView.vue`：`MODEL_STEP_DEFAULT` / `MODEL_CFG_DEFAULT` 兜底字典移除四项。
- `views/HomeView.vue`：历史记录模型路径归一映射移除 ernie 分支。

> 模型下拉列表以 `/api/models` 后端下发为准；上述前端兜底仅在模型库为空时使用，移除后不再出现 ernie 入口。

## 3. 历史数据清理

停止后端后执行 `tools/drop_ernie.py`，清理范围：

- **任务库**：删除 `params.model` / 顶层 `model` 命中 ernie 的任务记录 **35** 条。
- **作品库**：删除对应批次记录 **35** 个、图片 **35** 张。
- **产物文件**：回收 `db/images` 与 `outputs` 下对应媒体文件及空目录，释放约 **34.43 MB**。

清理后复核：任务库 / 作品库内 ernie 记录均为 **0**；重启后端后 `/api/models` 下发模型为
`qwen-image-2.1`、`qwen-image-2.1-turbo`、`flux-2-klein-9b`、`flux-3-klein`、`moss-image-base`、`moss-image-sft`、`z-image`、`z-image-turbo`，不含 ernie。

## 4. 保留项

- 模型权重目录 `models/image/ernie-image*` 未删除，仅解除入口引用；如需彻底回收磁盘可手动删除该目录。
- `docs/prompts/ernie-image.md` 提示词指南保留留档，已取消映射，不会被提示词优化加载。
- 早期接入履历 `docs/17`、`docs/20`、`docs/48` 作为历史记录保留，未改写。

## 5. 回滚说明

如需重新接入，参照 `docs/48`：在 `config.yaml` 与 `paths.py` 兜底配置中加回两个模型块、补回前端兜底字典与映射，并重新加载对应权重即可。
