# Release v1.5.0 — Kandinsky ImageSR 2.0 潜空间超分集成

本地运行的 AI 创作工作台（FastAPI 后端 + Vue 3 / TypeScript 前端）。本轮在「图像放大」工作台新增第二个超分引擎：Kandinsky ImageSR 2.0，经 sd.cpp DGL 运行时加载 DiT 权重，在潜空间分 tile 采样做细节增强，与原有 Real-ESRGAN CNN 超分并列可选。

## 下载资产

- 本轮未单独打包桌面包；如需免安装 Windows 包，沿用 `tools/package-release.ps1` 一键打包流程生成。
- 发布包不含 CLI 引擎与模型权重，首次使用在应用内按需一键下载。

## 主要功能

### 新增 Kandinsky ImageSR 超分引擎
- 后端新增 `utils/kandinsky_sr_util.py`：子进程调用含 DGL 运行时的 `sd-cli.exe`（`-M dgl --script *.dgl`），复用模型目录内 dit（GGUF Q8_0）+ FLUX 系 VAE。
- 模型目录 `models/Kandinsky-ImageSR/`：dit 权重 `Kandinsky-ImageSR-2.0-x1-Q8_0.gguf`、VAE `ae.safetensors`、`upscale.dgl` 脚本平铺于此。
- DGL 脚本入参：`dit_path / vae_path / input_path / output_path / upscale_factor / creativity`；命令内所有路径统一 `resolve()` 为绝对路径，避免脚本目录相对解析找不到文件。

### 放大工作台接入
- 前端引擎下拉并列 `Real-ESRGAN 快速超分` / `Kandinsky ImageSR`；按引擎切换可选倍数：
  - Real-ESRGAN：2 / 3 / 4；
  - Kandinsky：1 / 2 / 4。
- Kandinsky 额外暴露「创意强度」（creativity 0~8）选择器，仅切到该引擎时显示；默认 2x、创意强度 4。
- 后端路由按 `payload.engine` 分发，倍数与创意强度入参校验（kandinsky 倍数 1/2/4，creativity 0~8）；历史记录落库引擎、倍数、创意强度与输入/输出尺寸，支持对比回显。
- 进度三阶段（loading / sampling / saving），CLI 日志逐行回灌任务运行日志。

### 与 Real-ESRGAN 的区别
- Real-ESRGAN 为纯 CNN（ncnn-vulkan，秒级，不占显存）；
- Kandinsky ImageSR 为 DiT 潜空间超分，细节恢复更强，单图 2x 在 RTX 3080 20G 上约 8~13s（Vulkan 后端）。

## 改动文件
- `config.yaml`：`upscale.kandinsky` 段（exe / model_dir / script / dit / vae / default_factor / default_creativity）。
- `utils/paths.py`：Kandinsky 常量解析与健康检查条目。
- `utils/kandinsky_sr_util.py`：新建超分封装。
- `backend/app/services/upscale_service.py`：新增 `upscale_image_kandinsky`。
- `backend/app/routers/tasks.py`：`/upscale` 路由引擎校验与分发。
- `backend/app/services/setup_service.py`：超分组纳入 Kandinsky CLI 目录与模型目录（判空追加）。
- `frontend/src/views/UpscaleView.vue`：引擎切换、倍数/创意强度选择器、提交参数。
- `frontend/src/i18n/messages.ts`：中 / 英 / 日三语补 `upscale.creativity`。

## 运行环境
- Windows x64；WebView2 Runtime（Win11 自带，Win10 需自行安装）。
- 推理走 Vulkan；发布包不含 CLI 引擎与模型权重。

## 备注
- `flash-upscale.dgl` 对应 Flash 版权重本地未下载，当前仅标准 4B 链路；后续补权重后再暴露 Flash 选项。
- 项目内旧 `cli/sd_cpp/bin` 构建无 DGL 模式，Kandinsky 链路统一使用全局新构建的 sd-cli。

---

# English

## v1.5.0 — Kandinsky ImageSR 2.0 Latent Upscaler Integration

A locally run AI creation workstation (FastAPI backend + Vue 3 / TypeScript frontend). This round adds a second upscaler to the image-upscale workspace: Kandinsky ImageSR 2.0, a DiT latent upscaler loaded through the sd.cpp DGL runtime, side by side with the existing Real-ESRGAN CNN upscaler.

### Assets
- No standalone desktop package this round; use `tools/package-release.ps1` to produce a portable Windows build on demand.
- The package does not bundle CLI engines or model weights; download on demand from the in-app setup flow.

### Features

**New Kandinsky ImageSR upscaler**
- Backend adds `utils/kandinsky_sr_util.py`: it spawns the DGL-enabled `sd-cli.exe` (`-M dgl --script *.dgl`) and reuses the dit GGUF (Q8_0) plus the FLUX-family VAE from the model directory.
- Model directory `models/Kandinsky-ImageSR/`: dit `Kandinsky-ImageSR-2.0-x1-Q8_0.gguf`, VAE `ae.safetensors`, and the `upscale.dgl` script laid out flat.
- DGL script arguments: `dit_path / vae_path / input_path / output_path / upscale_factor / creativity`; every path is resolved to an absolute path before being passed, so script-relative resolution cannot miss the file.

**Upscale workspace integration**
- The frontend engine dropdown lists `Real-ESRGAN` and `Kandinsky ImageSR`; available scales switch per engine: Real-ESRGAN 2/3/4, Kandinsky 1/2/4.
- Kandinsky exposes a `Creativity` (0~8) selector shown only for that engine; defaults are 2x and creativity 4.
- The backend dispatches by `payload.engine` and validates scale and creativity; history records engine, scale, creativity, and input/output size, supporting side-by-side comparison.
- Three-phase progress (loading / sampling / saving) with CLI logs streamed back into the task log.

**vs. Real-ESRGAN**
- Real-ESRGAN is a pure CNN (ncnn-vulkan, second-scale, no VRAM pressure); Kandinsky is a DiT latent upscaler with stronger detail recovery, about 8~13s per 2x image on an RTX 3080 20G (Vulkan backend).

### Notes
- The Flash variant (`flash-upscale.dgl`) weights are not downloaded locally; only the standard 4B pipeline is wired up for now.
- The legacy bundled `cli/sd_cpp/bin` build has no DGL mode; the Kandinsky pipeline uses the globally installed new sd-cli build.
