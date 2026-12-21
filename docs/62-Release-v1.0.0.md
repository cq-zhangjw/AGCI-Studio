# Release v1.0.0 — AI 工作站首版

本地运行的 AI 创作工作站，覆盖图像 / 视频 / 音频三类创作，附带免环境安装的 Windows 桌面包。

## 下载资产

- `AGCI-Studio-v1.0.0-win-x64.zip`（Windows x64，自包含运行时，解压后双击 `agci-studio.exe`）

## 主要功能

### 图像创作
- 文生图、图像编辑、扩图、超分放大
- 内置 8 个图像模型：Qwen-Image-2.1 / 2.1 Turbo、FLUX.2 Klein 9B、FLUX.3 Klein、MOSS-Image Base / SFT、Z-Image、Z-Image Turbo
- 提示词优化：左侧原文可编辑，支持基于原文的迭代优化；随机提示词按模型族骨架驱动
- 作品分类筛选、模型 / 关键词过滤、历史记录懒加载、收藏收录到主页
- 参数分组折叠、比例与自定义分辨率选择、主页与工作台移动端响应式适配

### 视频创作
- 文生视频、图生视频、运镜、视频放大（H3 / ncnn-vulkan）
- 后台 decide 模型自动归类，高级参数折叠，接入提示词优化

### 音频创作
- 文本朗读、音色设计、音色克隆、本地音色库

### 一键环境配置
- 自动检查对应 CLI 引擎与模型权重是否就位
- 未就位时经内置 `modelscope-hub` SDK 从仓库按需下载，安装阶段与执行日志在弹框内实时可见
- 状态标识：已就绪（绿色）/ 一键配置（蓝色可点击），覆盖图像、视频、音频、超分分组

### 多语言
- 简体中文 / English / 日本語，默认跟随浏览器语言，手动切换后记录偏好

### 桌面打包
- 后端 PyInstaller 打包为 `api-run.exe`，前端静态产物同源挂载，Photino.NET 套壳为 `agci-studio.exe`
- 自包含 .NET 运行时，目标机无需安装 Python / .NET；关闭窗口时连带结束后端进程树

## 运行环境
- Windows x64
- WebView2 Runtime（Win11 自带；Win10 需自行安装）
- 发布包内**不含** CLI 引擎与模型权重，首次使用在应用内按需一键下载

## 已知限制
- 视频动作迁移 / 视频超分、音频小说配音等子能力待后续版本接入
- decide 分类探针、ninfer LLM 为后台组件，暂未在界面暴露配置入口
- CLI 与模型下载依赖网络及 modelscope 仓库可用性

## 打包校验
- 发布目录经后端健康检查冒烟通过（`/api/health = ok`）
- 压缩包 661 个条目，完整性校验通过；已剔除测试运行产生的 `db / outputs / logs` 与本地 `cli / models`

---

# English

## v1.0.0 — AI Studio (First Release)

A locally run AI creation workstation covering image, video, and audio generation, shipped as a self-contained Windows desktop package.

### Assets
- `AGCI-Studio-v1.0.0-win-x64.zip` (Windows x64, self-contained runtime; extract and run `agci-studio.exe`)

### Highlights

**Image creation**
- Text-to-image, image edit, outpainting, and upscale
- 8 built-in image models: Qwen-Image-2.1 / 2.1 Turbo, FLUX.2 Klein 9B, FLUX.3 Klein, MOSS-Image Base / SFT, Z-Image, Z-Image Turbo
- Prompt optimization: editable original prompt with iterative refinement; random prompts driven by a per-model-family skeleton
- Category filtering, model / keyword search, lazy-loaded history, and curated homepage picks
- Collapsible parameter groups, ratio and custom-resolution selection, responsive layout for home and workspaces on mobile

**Video creation**
- Text-to-video, image-to-video, camera motion, and video upscale (H3 / ncnn-vulkan)
- Automatic categorization by the backend decide model; advanced parameters collapsed; prompt optimization integrated

**Audio creation**
- Text-to-speech, voice design, voice clone, and a local voice library

**One-click environment setup**
- Checks whether the required CLI engines and model weights are in place
- When missing, downloads them on demand through the built-in `modelscope-hub` SDK; install stage and execution logs are streamed live in a dialog
- Status badge: Ready (green) / Configure (blue, clickable); covers image, video, audio, and upscale groups

**Localization**
- Simplified Chinese / English / Japanese; follows browser language by default, and remembers a manual override

**Desktop packaging**
- Backend packaged with PyInstaller as `api-run.exe`; frontend static assets served same-origin; wrapped with Photino.NET into `agci-studio.exe`
- Self-contained .NET runtime — no Python / .NET installation required on the target machine; closing the window terminates the backend process tree

### Requirements
- Windows x64
- WebView2 Runtime (preinstalled on Windows 11; install separately on Windows 10)
- The package does **not** bundle CLI engines or model weights; download them on demand from the in-app setup flow on first use

### Known limitations
- Video motion transfer / video upscale and novel-dubbing audio are slated for later releases
- The decide classification probe and ninfer LLM are backend-only components with no exposed setup entry in the UI
- CLI and model downloads depend on network access and repository availability on modelscope

### Packaging verification
- The release directory passed a backend health-check smoke test (`/api/health = ok`)
- The archive contains 661 entries and passed integrity verification; test-generated `db / outputs / logs` and local `cli / models` were excluded
