# agci-studio

一套自托管的 AI 创作工作台：**FastAPI 后端 + Vue 3 / TypeScript 前端**。与依赖 PyTorch / Transformers / Diffusers 进程内推理的版本不同，本副本把所有推理都改走 **外部 CLI 子进程**，进程内不引入 `torch / torchvision / transformers / diffusers / accelerate / nunchaku` 等重型运行时；CLI 引擎统一归集到 `cli/`，模型权重统一归集到 `models/`，按 `config.yaml` 路径调用。

> 本项目由原 `qwen-2.1` 工程裁剪而来：前端完全复用，视频创作、音频创作完整保留；图像创作经 sd.cpp `sd-cli.exe` 接入 **Qwen-Image-2.1（标准版 / Turbo）**、**FLUX.2 Klein 9B**、**FLUX.3 Klein**、**MOSS-Image Base / SFT**、**Z-Image / Turbo**、**LongCat-Image**（GGUF）与 **LongCat-Image-Edit**（参考图指令编辑），其中 MOSS、Z-Image 系列仅开放文生图。

---

## 功能概览

| 模块 | 能力 | 推理链路（CLI 子进程） |
| --- | --- | --- |
| 图像 · 文生图 | 文本生成图片 | sd.cpp `sd-cli.exe`（Qwen-Image-2.1 / Turbo、FLUX.2 Klein 9B、FLUX.3 Klein、MOSS-Image Base / SFT、Z-Image / Turbo、LongCat-Image GGUF） |
| 图像 · 编辑 / 多图融合 | 自然语言编辑、多图融合 | sd.cpp `sd-cli.exe`（Qwen-Image-2.1 标准、FLUX.2 Klein 9B、FLUX.3 Klein、LongCat-Image-Edit 参考图编辑；MOSS / Z-Image 不开放编辑） |
| 图像 · 精修 | 图上框选标注 + 描述局部重绘（仅 Qwen-Image-2.1） | sd.cpp `sd-cli.exe`：原图 + 二值遮罩双参考 `precise_edit`，mask 外 `composite` 回贴原图（feather 20），未标注区域零漂移；历史记录可「对比 / 标注」切换，标注框与描述随 `marks.json` 一并复原 |
| 图像 · 扩图 | 按比例 / 方向外扩补全 | sd.cpp `sd-cli.exe` |
| 图像 · 超分放大 | 2x / 3x / 4x 放大 | Real-ESRGAN ncnn-vulkan `realesrgan-ncnn-vulkan.exe`（Vulkan 子进程） |
| 视频 · 文生视频 | 文本描述生成视频 | H3 ncnn-vulkan `h3-ncnn-vulkan.exe`（t2va） |
| 视频 · 图生视频 | 参考图生成视频 | H3 ncnn-vulkan（fl2va） |
| 视频 · 动作迁移 | 参考图 + 参考视频动作迁移 | H3 ncnn-vulkan（ref2va） |
| 音频 · 文本朗读 | 预设音色 / 我的音色朗读 | qwentts.cpp `qwen-tts.exe`（preset） |
| 音频 · 音色设计 | 按描述生成新音色 | qwentts.cpp（design） |
| 音频 · 音色克隆 | 参考音频克隆 | qwentts.cpp（clone） |
| 音频 · 音色库 | 保存 / 复用 / 删除我的音色 | 本地文件型存储 |
| 共通 LLM | 提示词优化、随机提示词、中译英 | ninfer `ninfer.exe`（子进程，不驻留显存） |

任务由单 worker 队列串行执行，SSE 推送实时进度；历史记录、作品库、音色库存于本地文件型存储。

---

## 模型与引擎清单

> 下载方式由使用者后续补充到下表「下载 / 放置位置」列。权重体积较大，**不随仓库分发**；后端在 `backend/app/config.py` 与各 CLI 封装中按固定路径解析。

### 1. 图像 —— sd.cpp `sd-cli.exe` GGUF 模型

模型根目录 `models/image/`（`config.yaml` 的 `image.sd-cli.model_dir`），下表组件路径均相对该目录书写；CLI 引擎为 stable-diffusion.cpp 预编译版，二进制位于 `cli/sd_cpp/bin/`（`sd-cli.exe` + `ggml*.dll`）。

#### 模型一览

| 模型 ID | 展示名 | 用途 | 步数 | CFG | 采样器 |
| --- | --- | --- | --- | --- | --- |
| `qwen-image-2.1` | Qwen-Image-2.1 | 文生图 / 编辑 / 多图融合 / 图像精修 | 20 | 2.5 | euler |
| `qwen-image-2.1-turbo` | Qwen-Image-2.1 Turbo | 文生图（蒸馏快出图） | 8 | 1.0 | euler |
| `flux-2-klein-9b` | FLUX.2 Klein 9B | 文生图 / 参考图编辑 | 4 | 1.0 | euler |
| `flux-3-klein` | FLUX.3 Klein | 文生图 / 参考图编辑 | 16 | 1.0 | euler |
| `moss-image-base` | MOSS-Image Base | 仅文生图 | 50 | 3.0 | — |
| `moss-image-sft` | MOSS-Image SFT | 仅文生图 | 50 | 3.0 | — |
| `z-image` | Z-Image | 仅文生图 | 25 | 3.5 | — |
| `z-image-turbo` | Z-Image Turbo | 仅文生图（蒸馏快出图） | 8 | 1.0 | — |
| `longcat-image` | LongCat-Image | 文生图（中文排版 / 文字渲染强） | 28 | 5.0 | euler |
| `longcat-image-edit` | LongCat-Image-Edit | 参考图指令编辑（复用 T2I 编码器 / VAE） | 28 | 4.5 | euler |

#### 组件明细（相对 `models/image/`）

| 模型 | Diffusion | LLM 文本编码器 | VAE | 可选组件 |
| --- | --- | --- | --- | --- |
| qwen-image-2.1 | `qwen-image2.1/qwen_image_2.1-Q8_0.gguf` | `qwen-image2.1/llm/Qwen3VL-8B-Instruct-Q4_K_M.gguf` | `qwen-image2.1/vae/qwen_image_2.1_vae_bf16.safetensors` | 视觉塔 `qwen-image2.1/llm_vision/mmproj-Qwen3VL-8B-Instruct-F16.gguf` |
| qwen-image-2.1-turbo | `qwen-image2.1/qwen-image-2.1-turbo-Q8_0.gguf` | 同上 LLM | 同上 VAE | 同上视觉塔 |
| flux-2-klein-9b | `flux-2/flux-2-klein-9b-Q8_0.gguf` | `flux-2/llm/Qwen3-8B-Q4_K_M.gguf` | `flux-2/vae/flux2-vae.safetensors` | 无视觉塔 |
| flux-3-klein | `flux-3/flux-3-image-klein-Q8_0.gguf` | `flux-3/llm/Qwen3VL-4B-Instruct-Q8_0.gguf` | `flux-3/vae/ae.safetensors` | 视觉塔 `flux-3/llm/mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf` |
| moss-image-base | `moss-image/MOSS-Image-Base-Q8_0.gguf` | `moss-image/Qwen3.5-9B-Q8_0.gguf` | `moss-image/vae/diffusion_pytorch_model.safetensors` | tokenizer `moss-image/tokenizer/tokenizer.json` |
| moss-image-sft | `moss-image/MOSS-Image-SFT-Q8_0.gguf` | 同上 LLM | 同上 VAE | 同上 tokenizer |
| z-image | `z-image/z-image-Q8_0.gguf` | `z-image/llm/Qwen3-4B-Q8_0.gguf` | `z-image/vae/ae.safetensors` | — |
| z-image-turbo | `z-image/z-image-turbo-Q8_0.gguf` | 同上 LLM | 同上 VAE | — |
| longcat-image | `longcat-image/LongCat-Image-Q5_K_M.gguf` | `longcat-image/llm/Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf` | `longcat-image/vae/diffusion_pytorch_model.safetensors` | 视觉塔 `longcat-image/llm_vision/mmproj-F16.gguf` |
| longcat-image-edit | `longcat-image-edit-stduhpf/longcat_edit_bfl_format-Q4_K_M.gguf` | 同 longcat-image LLM | 同 longcat-image VAE | 同 longcat-image 视觉塔 |

### 2. 图像超分 —— Real-ESRGAN ncnn-vulkan

CLI 引擎 `cli/realesrgan/realesrgan-ncnn-vulkan.exe`（Vulkan 子进程），ncnn 模型 `.param` / `.bin` 位于 `models/realesrgan/`（引擎与模型已分离）：

| 模型 | 模型基名 | 说明 |
| --- | --- | --- |
| realesrgan-x4plus | `realesrgan-x4plus` | 4x 通用放大（默认） |

### 3. 视频 —— H3 ncnn-vulkan

CLI 引擎位于 `cli/h3/`，模型目录为 `models/video/h3/`（模型按原始发行版子目录结构放置，见 `models/video/h3/README.md`）；t2va（文生视频）/ fl2va（图生视频）/ ref2va（动作迁移）共用同一模型目录。

| 模型 | 说明 |
| --- | --- |
| h3-minimax | 内置 H3 模型（t2va / fl2va / ref2va） |

### 4. 音频 —— Qwen3-TTS（qwentts.cpp）

CLI 引擎 `qwen-tts.exe`（子进程，不驻留显存），模型根目录见 `config.yaml` 的 `audio.tts.model_dir`：

| 用途 | 扩散模型 | Codec |
| --- | --- | --- |
| preset 文本朗读 | `qwen-talker-1.7b-customvoice-Q8_0.gguf` | `qwen-tokenizer-12hz-Q8_0.gguf` |
| design 音色设计 | `qwen-talker-1.7b-voicedesign-Q8_0.gguf` | `qwen-tokenizer-12hz-Q8_0.gguf` |
| clone 音色克隆 | `qwen-talker-1.7b-base-Q8_0.gguf` | `qwen-tokenizer-12hz-Q8_0.gguf` |

### 5. 共通 LLM —— ninfer CLI

用于提示词优化、随机提示词、中译英；`config.yaml` 的 `llm.ninfer` 配置 CLI 目录、可执行文件与模型：

| 项 | 值 |
| --- | --- |
| CLI 目录 | `cli/ninfer`（`engine/` 下为 `ninfer.exe` 及依赖 dll） |
| 可执行文件 | `engine/ninfer.exe` |
| 模型 | `models/llm/Ternary-Bonsai-2-27B-Abliterated-PQ2_0.v3.ninfer` |

### 配置示例

完整路径与模型组件配置见 `config.yaml`（节选）：

```yaml
image:
  sd-cli:
    exe: cli/sd_cpp/bin/sd-cli.exe
    model_dir: models/image
    ref_max_side: 1536   # 参考图安全边界：长边超过则等比缩小后再编辑，完成后超分还原原尺寸
    model_config:
      # ... 各图像模型逐模型独立配置（diffusion / llm / llm_vision / vae / tokenizer / steps / cfg ...）
video:
  h3:
    exe: cli/h3/h3-ncnn-vulkan.exe
    model_dir: models/video/h3
audio:
  tts:
    exe: cli/qwentts-cpp-win64/qwen-tts.exe
    root: cli/qwentts-cpp-win64
    model_dir: models/audio/qwen3-tts
upscale:
  realesrgan:
    exe: cli/realesrgan/realesrgan-ncnn-vulkan.exe
    model_dir: models/realesrgan
llm:
  ninfer:
    dir: cli/ninfer
    exe: engine/ninfer.exe
    model: models/llm/Ternary-Bonsai-2-27B-Abliterated-PQ2_0.v3.ninfer
```

**排查缺失模型**：运行脚本逐项检查 CLI 与模型是否就位，缺失项会明确列出路径：

```powershell
.venv\Scripts\python.exe check_paths.py
```

`GET /api/models` 返回的 `paths_check` 字段同样给出各组件的存在性清单。

## 部署

### 1. 后端依赖

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

`requirements.txt` 仅包含 Web 框架、表单解析、图像 Pillow、本地存储与测试框架；**不含** torch / transformers / diffusers 等重型库。

### 2. 前端

```powershell
cd frontend
npm install
npm run build      # 产物输出到 frontend/dist
# 或开发模式（HMR，默认 http://localhost:5173）
npm run dev
```

### 3. 启动后端

```powershell
cd backend
..\.venv\Scripts\python.exe run.py --port 8000
```

后端在单端口同时提供 API 与 `frontend/dist` 静态产物；开发时前端 Vite 直连后端 8000 端口（CORS 已放行 5173）。

### 4. 基本校验

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
# {"status":"ok","version":"0.1.0"}

Invoke-RestMethod http://127.0.0.1:8000/api/models
# -> 模型清单与运行状态
```

---

## 主要接口

| Method | Path | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查 |
| GET | `/api/models` | 模型清单与运行状态 |
| GET | `/api/models/stats` | 推理统计历史 |
| POST | `/api/tasks/text-to-image` | 提交文生图 |
| POST | `/api/tasks/edit` | 提交图像编辑 / 多图融合 / 图像精修（multipart，`mode=refine` + `mask`） |
| POST | `/api/tasks/outpaint` | 提交扩图 |
| POST | `/api/tasks/upscale` | 提交图像超分放大（multipart） |
| POST | `/api/tasks/text-to-video` | 提交文生视频 |
| POST | `/api/tasks/image-to-video` | 提交图生视频（multipart） |
| POST | `/api/tasks/video-motion` | 提交动作迁移（multipart） |
| POST | `/api/tasks/text-to-speech` | 文本朗读 |
| POST | `/api/tasks/voice-design` | 音色设计 |
| POST | `/api/tasks/voice-clone` | 音色克隆（multipart） |
| GET | `/api/tasks` · `/{id}` · `/{id}/events` | 任务列表 / 详情 / SSE 进度 |
| GET | `/api/outputs` · `/{stamp}/{file}` | 产物列表 / 文件访问 |
| POST | `/api/prompt/optimize` · `/random` · `/translate` | LLM 提示词能力 |
| GET/POST/DELETE | `/api/voices` · `/{id}/file` | 我的音色库 |
| GET | `/api/common/ai_image` | 指定提示词 + 宽高 + 模型名同步出图 |
| GET | `/api/common/random_image` | LLM 随机生成提示词后再出图 |
| POST | `/v1/llm` · `/api/common/llm` | OpenAI 兼容多模态问答；默认非流式，`stream:true` 返回 SSE chunk（消息可附图片 base64 data URI / URL / 本地路径） |

---

## 已移除的重型模型 / 链路

以下原进程内模型与对应服务、工具、前端选项已在本副本中移除：

- ERNIE-Image Turbo（INT8）
- Lumina-Image 2.0
- MOSS-Image SFT（含编辑管线）
- FLUX.2 Klein 4B / 进程内 FLUX.2 管线（Klein 9B 已以 GGUF 经 sd.cpp 接入）
- Z-Image Turbo（Nunchaku SVDQuant）
- SANA-Sprint 1.6B
- HiDream-O1 Image
- Ideogram 4（NF4）
- Qwen-Image Q4 / Edit-Q4 等变体（保留标准版与 Turbo GGUF）

视频超分（`/api/tasks/video-upscale`）与小说配音（`/api/tasks/novel-dub`）端点保留为占位（501），待后续接入引擎。
