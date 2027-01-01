# Release v1.4.0 — PE-T2I 文生图提示词增强 + PE-I2I 目录迁移

本地运行的 AI 创作工作台（FastAPI 后端 + Vue 3 / TypeScript 前端）。本轮把纯文本提示词改写模型 `Qwen-Image-2.1-PE-T2I` 接入文生图链路，与已有的 PE-I2I（带参考图编辑增强）配套；PE-I2I 模型目录迁入 `models/llm/`，配置结构一并适配；PE 增强复选框收敛为仅 qwen-image 系列显示。

## 下载资产

- 本轮未单独打包桌面包；如需免安装 Windows 包，沿用 `tools/package-release.ps1` 一键打包流程生成。

## 主要功能

### PE-T2I 文生图前置增强
- 接入 `Qwen-Image-2.1-PE-T2I`，经 `llama.cpp` CLI 单次子进程调用（非 server、不常驻显存，与扩散模型串行共存）。
- 文生图提交后，勾选 PE 时先把短中文词扩写为结构化英文长提示词 + 宽高比，再喂扩散模型；增强失败自动回退原提示词，不中断出图。
- 历史记录同时留存原提示词与优化后提示词，`use_pe` 标记随批次落库。

### PE-I2I 目录迁移与配置适配
- PE-I2I 模型目录由 `models/image/` 迁入 `models/llm/`；配置收敛到 `llm.llama-cli.model_config.pe_i2i / pe_t2i` 嵌套结构，两套 PE 共用同一个 `llama-cli.exe`。
- 路径解析与健康检查同步更新，新增 PE-T2I 模型 / 系统提示词的就位检查。

### PE 增强按模型族收敛
- PE 提示词增强复选框仅在 qwen-image 系列模型下显示；FLUX / LongCat / MOSS 等系列不暴露 PE 开关。
- 后端判定与前端提交双重兜底：非 qwen 模型即使残留勾选态，`use_pe` 也置 false，不会误走 PE 链路。

## 运行环境
- Windows x64；WebView2 Runtime（Win11 自带，Win10 需自行安装）。
- 发布包不含 CLI 引擎与模型权重，首次使用在应用内按需一键下载。

## 已知限制
- PE-T2I 返回的宽高比当前只记录、不自动改写前端出图尺寸；如需「按 PE 建议比例出图」，后续再把 `wh_ratio` 映射回宽高。
- 文生图 PE 为纯文本改写，不携带参考图；带参考图的编辑增强仍走 PE-I2I 链路。
- decide 分类探针、ninfer LLM 为后台组件，界面暂未暴露配置入口。

## 配套履历文档
- `docs/71-PE-I2I提示词增强模型-CLI调通.md`
- `docs/72-姿势迁移模式与PE前置增强实装.md`
- `docs/75-PE-T2I提示词增强集成与PE-I2I目录迁移.md`

---

# English

## v1.4.0 — PE-T2I Text-to-Image Prompt Enhancement + PE-I2I Directory Migration

A locally run AI creation workstation (FastAPI backend + Vue 3 / TypeScript frontend). This release wires the plain-text prompt rewriter `Qwen-Image-2.1-PE-T2I` into the text-to-image pipeline, complementing the existing PE-I2I reference-guided editing enhancer. The PE-I2I model directory moves into `models/llm/`, the config layout is adapted accordingly, and the PE toggle is restricted to the qwen-image model family.

### Assets
- No standalone desktop package this round; use `tools/package-release.ps1` to produce a portable Windows build on demand.

### Highlights

**PE-T2I text-to-image pre-enhancement**
- `Qwen-Image-2.1-PE-T2I` runs through a single-shot `llama.cpp` CLI subprocess (no server, no persistent VRAM, serialized with the diffusion model).
- With PE on, a short brief is rewritten into a structured long English prompt plus aspect ratio before diffusion; on failure it falls back to the original prompt without aborting.
- History keeps both the original and optimized prompts, with the `use_pe` flag stored per batch.

**PE-I2I migration and config adaptation**
- The PE-I2I model directory moves from `models/image/` to `models/llm/`; config is consolidated under `llm.llama-cli.model_config.pe_i2i / pe_t2i`, with both PE variants sharing one `llama-cli.exe`.
- Path resolution and health checks are updated, adding PE-T2I model / system prompt presence checks.

**PE toggle scoped to the qwen-image family**
- The PE prompt-enhancement checkbox appears only for qwen-image models; FLUX / LongCat / MOSS and other families do not expose it.
- Backend and frontend both guard the flag: for non-qwen models `use_pe` is forced to false even if the checkbox state lingers.

### Requirements
- Windows x64; WebView2 Runtime (preinstalled on Windows 11; install separately on Windows 10).
- The package does not bundle CLI engines or model weights; download on demand from the in-app setup flow.

### Known limitations
- The PE-T2I aspect ratio is recorded but does not yet override the frontend output size; a future step can map `wh_ratio` back to width/height.
- T2I PE is text-only and carries no reference image; reference-guided editing still uses PE-I2I.
- The decide classifier and ninfer LLM are background components without a visible settings entry yet.
