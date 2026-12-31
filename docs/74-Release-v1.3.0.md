# Release v1.3.0 — 姿势迁移模式 + PE-I2I 前置增强

本地运行的 AI 创作工作台（FastAPI 后端 + Vue 3 / TypeScript 前端），本轮围绕图像编辑新增「姿势迁移」模式，并补齐 PE-I2I 前置提示词增强、姿势库分组懒加载、参考图安全阈值上调与历史回填收敛。

## 下载资产

- 本轮未单独打包桌面包；如需免安装 Windows 包，沿用 `tools/package-release.ps1` 一键打包流程生成。

## 主要功能

### 图像编辑 · 姿势迁移模式
- 图像编辑工作台新增第三态「姿势迁移」，模型固定 **Qwen-Image-2.1**。
- 双图输入：一张人物主体图 + 一张姿势参考图；姿势参考图可本地上传，或从内置姿势库（1439 张素体线稿）分组点选。
- 默认提示词自动带入，PE 提示词优化默认勾选；历史按 `mode=pose` 隔离，不与单图编辑 / 多图融合串台，两张输入图随批次入库供历史回显。

### PE-I2I 前置提示词增强
- 接入 `Qwen-Image-2.1-PE-I2I`，经 `llama.cpp` CLI 单次子进程调用（非 server、不常驻显存，与扩散模型串行共存）。
- 生成前先把短指令 + 参考图扩写为结构化长提示词再喂扩散模型；增强失败时自动回退原指令，不中断生成。
- 历史记录同时留存原提示词与优化后提示词。

### 姿势库弹层
- 分组下拉筛选：`full_sexy / full_single / pair60 / upper80v2`。
- 分批懒加载：首屏 24 张，`IntersectionObserver` 哨兵滚动到可视区后追加一页；缩略图按文件名主干在 `.jpg/.jpeg/.png/.webp/.bmp` 间兜底匹配。

### 参考图安全阈值上调
- 参考图 / 生成目标长边安全边界 `1536 → 1580`，覆盖文生图、单图编辑、多图融合、姿势迁移、抠图、精修、扩图等全部图像模式。
- 超大参考图先等比缩到边界内，产出后超分并等比中心裁剪还原原尺寸；超分产物不进历史。

### 历史初始不回填首条
- 各模式首次进入页面时，历史异步返回只记录、不自动选中第一条，保留表单自带的默认提示词。
- 生成新结果回流、主页「做同款」带入、外部跳转 query 带入、删除当前历史跳下一组等既有行为保持不变。

## 运行环境
- Windows x64；WebView2 Runtime（Win11 自带，Win10 需自行安装）。
- 发布包不含 CLI 引擎与模型权重，首次使用在应用内按需一键下载。

## 已知限制
- 姿势迁移链路当前没有 OpenPose / ControlNet 姿态控制通道，只能做大类姿态迁移（站→坐等），手部、鞋子等细节可能随素体参考漂移。
- decide 分类探针、ninfer LLM 为后台组件，界面暂未暴露配置入口。

## 配套履历文档
- `docs/67-sd-cpp-LoRA使用探究-CSDN博客.md`
- `docs/69-z-image-turbo-200组女性职业写真批量测试.md`
- `docs/70-z-image-turbo-V2纪实词表-200组女性职业写真重跑.md`
- `docs/71-PE-I2I提示词增强模型-CLI调通.md`
- `docs/72-姿势迁移模式与PE前置增强实装.md`
- `docs/73-图像安全阈值上调与姿势库懒加载历史回填收敛.md`

---

# English

## v1.3.0 — Pose Transfer Mode + PE-I2I Pre-enhancement

A locally run AI creation workstation (FastAPI backend + Vue 3 / TypeScript frontend). This release adds a pose-transfer mode to image editing, together with PE-I2I prompt pre-enhancement, a grouped lazy-loaded pose library, a raised reference-image safety threshold, and a history backfill cleanup.

### Assets
- No standalone desktop package this round; use `tools/package-release.ps1` to produce a portable Windows build on demand.

### Highlights

**Pose transfer mode (image editing)**
- A third mode in the image editing workspace, locked to **Qwen-Image-2.1**.
- Two inputs: a person photo and a pose reference; the pose can be uploaded locally or picked from the built-in library (1439 mannequin sketches) by group.
- Default prompt is filled in and PE optimization is on by default; history is isolated by `mode=pose` and the two inputs are stored per batch for history replay.

**PE-I2I pre-enhancement**
- `Qwen-Image-2.1-PE-I2I` runs through a single-shot `llama.cpp` CLI subprocess (no server, no persistent VRAM, serialized with the diffusion model).
- A short instruction plus reference images are rewritten into a structured long prompt before diffusion; on failure it falls back to the original instruction without aborting.
- Both the original and optimized prompts are retained in history.

**Pose library**
- Group filter: `full_sexy / full_single / pair60 / upper80v2`.
- Lazy batching: 24 on first paint, an IntersectionObserver sentinel appends the next page on scroll; thumbnails resolve by stem across `.jpg/.jpeg/.png/.webp/.bmp`.

**Reference-image safety threshold**
- Long-edge safety boundary `1536 → 1580` across every image mode (T2I, single edit, fusion, pose transfer, cutout, refine, outpaint). Oversized references are downscaled first, then upscaled and center-cropped back to the original size; upscale results are not saved to history.

**No automatic first-history backfill**
- On first entry, returned history is recorded but not auto-selected, keeping the form's default prompt intact. New-result reflux, "use same" from home, query-jump injection, and next/prev navigation after deletion remain unchanged.

### Requirements
- Windows x64; WebView2 Runtime (preinstalled on Windows 11; install separately on Windows 10).
- The package does not bundle CLI engines or model weights; download on demand from the in-app setup flow.

### Known limitations
- The pose-transfer chain has no OpenPose / ControlNet channel; only broad pose transfer (e.g. stand→sit) works, and details such as hands and shoes may drift with the mannequin reference.
- The decide classification probe and ninfer LLM are backend-only components with no exposed setup entry in the UI.
