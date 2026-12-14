# 33 - Qwen-Image-2.1 Turbo（GGUF）模型集成（v1.3.7）

> 状态：已实施 · 日期：2026-10-26

## 1. 模型与测试命令

- 模型：`models/gguf/qwen-image-2.1-turbo-Q8_0.gguf`（7.3 GB，蒸馏 Turbo 版本）。
- 用户 CLI 实测通过命令（关键差异参数）：

```
sd-cli.exe --diffusion-model qwen-image-2.1-turbo-Q8_0.gguf
  --llm Qwen3VL-8B-Instruct-Q4_K_M.gguf --llm_vision mmproj-Qwen3VL-8B-Instruct-F16.gguf
  --vae qwen_image_2.1_vae_bf16.safetensors
  -H 1024 -W 1024 --steps 8 --cfg-scale 1.0
  --sampling-method euler --sigmas 1.0,0.978453,0.95418,0.926626,0.89508,0.845148,0.704534,0.414568,0.0
```

要点：**固定 8 步 + CFG 1.0 + euler 采样 + 8 步专用 sigmas 序列**（9 个值）。

## 2. 实现

### 2.1 推理封装

- `utils/qwen_21_turbo_gguf_util.py`（新增）：`QwenImage21TurboUtil(QwenImage21Util)`——
  默认 diffusion 指向 turbo GGUF；`default_steps=8`、`default_cfg_scale=1.0`、
  `extra_args` 注入 `--sampling-method euler` 与 `--sigmas <8 步序列>`。
  llm / llm_vision / vae 组件与标准 Qwen-Image-2.1 相同。
- `utils/sd_cpp_util.py`：`KNOWN_MODEL_FILES["diffusion_model"]` 注册
  `qwen-image-2.1-turbo-Q8_0.gguf`，自动发现可用。

### 2.2 后端

- `services/qwen_service.py`：`get_util(model)` 按模型分流（标准 → `QwenImage21Util`，
  turbo → `QwenImage21TurboUtil`，各自缓存单例）；`is_loaded(model)` 支持按模型查询；
  `_steps_for(task)` 对 turbo **强制 8 步**（sigmas 序列绑定，忽略前端传入的步数）；
  text_to_image / edit_image / outpaint 全部走 model-aware util。
- `routers/tasks.py`：edit 提交接口模型白名单加入 `qwen-image-2.1-turbo`；
  执行分发中 turbo 与 qwen 同属 qwen_service 分支（自动互斥卸载其他模型）。
- `routers/models.py`：模型列表新增 `qwen-image-2.1-turbo`（Qwen-Image-2.1 Turbo）。
- `routers/prompt.py`：`VALID_TARGETS` 加入 turbo（提示词优化目标模型）。
- `schemas.py`：`TextToImageRequest.model` 正则白名单加入 turbo。

### 2.3 前端

- `ModelSelector.vue` 默认选项、`TextToImageView.vue`（MODEL_IDS / MODEL_STEP_DEFAULT=8 /
  提示词语言分支）、`EditImageView.vue`（EDIT_MODELS + 步数联动 turbo=8）、
  `HomeView.vue`（MODEL_FILTERS 筛选）均加入 turbo。

## 3. 验证

- 后端 `/api/models` 返回 turbo 条目；util 构造参数（diffusion / steps=8 / cfg=1.0 / euler+sigmas）正确。
- **API 实测**：`POST /api/tasks/text-to-image`（model=qwen-image-2.1-turbo，768×768，8 步）
  → 任务 succeeded，进度 8/8=100%，耗时 **11.36 秒**（含模型加载），输出 768×768 PNG 正常。
- 前端 `npm run build` 通过。

## 4. 说明

- Turbo 步数后端强制 8（sigmas 序列与 8 步绑定，前端步数输入会被服务端覆盖为 8）。
- 单图编辑 / 多图融合 / 文生图共用同一 util 封装（编辑接口白名单与分发已覆盖）。
