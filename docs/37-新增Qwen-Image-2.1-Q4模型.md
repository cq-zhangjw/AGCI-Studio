# 37-新增 Qwen-Image-2.1 Q4 模型（qwen-image-q4）

## 背景

用户测试通过 `qwen-image-2512-Q4_K_M.gguf`（12.3GB，Q4_K_M 量化），
要求**新增**一个模型选项（非替换 qwen-image-2.1）。新模型 id：`qwen-image-q4`，
显示名：Qwen-Image-2.1 Q4。

## 关键发现：2512 需全新配套组件

单独换 diffusion 后 sd-cli 报错，逐个排查定位到**两处组件不兼容**：

1. **VAE**：`qwen_image_2.1_vae_bf16.safetensors`（2.1 旧版）与 2512 编码器结构不符
   （`encoder.head.2` 形状 128 vs 32）→ 需换 `qwen_image_vae.safetensors`。
2. **LLM**：`Qwen3VL-8B-Instruct-Q4_K_M.gguf` 视觉 encoder 与 2512 不符
   （`text_encoders.llm.visual` 形状 4304 vs 3420）→ 需换
   `Qwen2.5-VL-7B-Instruct-UD-Q4_K_XL.gguf`，且 **2512 无需 mmproj**
   （`llm_vision=None`，不再传 `--llm_vision`）。

## 改动

- `utils/qwen_21_gguf_util.py`：新增 `QwenImageQ4Util` 子类（组件默认
  2512 配套：diffusion/llm/llm_vision=None/vae），`QwenImage21Util`（Q8_0）不受影响。
- `utils/sd_cpp_util.py`：`KNOWN_MODEL_FILES` 补新文件（diffusion/llm/vae）。
- `utils/llm_prompt_optimizer.py`：`TARGET_PREFS` 加 qwen-image-q4（同 qwen 文字渲染偏好）。
- `backend/app/services/qwen_service.py`：`get_util` / `is_loaded` / `unload`
  支持 qwen-image-q4（独立 QwenImageQ4Util 单例）。
- `backend/app/schemas.py`：`TextToImageRequest.model` pattern 加 qwen-image-q4。
- `backend/app/routers/tasks.py`：edit 模型白名单加 qwen-image-q4。
- `backend/app/routers/models.py`：模型列表加 qwen-image-q4（Qwen-Image-2.1 Q4）。
- `backend/app/routers/prompt.py`：`VALID_TARGETS` 加 qwen-image-q4。
- 前端：`ModelSelector` 默认列表加 Qwen-Image-2.1 Q4（文生图）；
  `TextToImageView` 步数默认 20 / MODEL_IDS / 随机提示词中英分支；
  `HomeView` 模型筛选标签与作品分类映射（qwen-image-q4 独立分类）。

## 验证

- 组合直测：`QwenImageQ4Util(vae=qwen_image_vae, llm=Qwen2.5-VL, llm_vision=None)`
  → 512² 4 步成功出图。
- API 冒烟：模型列表含 qwen-image-q4；`POST /api/tasks/text-to-image`
  （model=qwen-image-q4，512²，8 步）约 10 秒 succeeded；qwen-image-2.1（Q8_0）
  默认保持不变。测试产物已清理。

## 影响与遗留

- 文生图新增可选模型 qwen-image-q4；turbo/标准 2.1 不受影响。
- 编辑页新增 Qwen-Image-Edit Q4（`qwen-image-edit-q4`，diffusion=
  `qwen-image-edit-2511-Q4_K_M.gguf`，配套 LLM/VAE 同 2512 文生图），
  单图编辑/多图融合共用，编辑任务 API 冒烟通过（6 步 512² 约 20s）。
- 编辑页 AI 优化 target 白名单与偏好已同步；主页作品分类映射与筛选标签
  均已支持 qwen-image-edit-q4。
