# Release v1.5.2 — 姿势迁移放开 Qwen 系列蒸馏模型

本地运行的 AI 创作工作台（FastAPI 后端 + Vue 3 / TypeScript 前端）。本轮把姿势迁移（双图：人物主体 + 姿势参考）可用模型从单一标准版放开到整个 Qwen-Image 系列：标准版 / Turbo / 8step，并在前后端两侧把姿势迁移的可选模型限定为千问系列。

## 下载资产

- 本轮未单独打包桌面包；如需免安装 Windows 包，沿用 `tools/package-release.ps1` 一键打包流程生成。
- 发布包不含 CLI 引擎与模型权重，首次使用在应用内按需一键下载。

## 主要改动

### 姿势迁移模型放开
- 后端 `_EDITABLE_MODELS` 补入 `qwen-image-2.1-turbo`、`qwen-image-2.1-8step`；新增 `_POSE_MODELS` 白名单，姿势迁移（`mode=pose`）仅放行千问系列。
- 不再把姿势迁移模型硬编码回标准版，改为按前端选择校验；非千问模型走姿势迁移直接返回 400。

### 前端下拉按模式过滤
- 拆分 `QWEN_EDIT_MODELS`（标准版 / Turbo / 8step）与全量编辑模型；`modelOptions` 按当前模式计算：姿势迁移只列千问三项，单图编辑 / 多图融合保留全部可编辑模型。
- 进入姿势迁移时，若当前选中模型不在千问子集，自动回落标准版；各模型默认步数补齐（Turbo / 8step = 8）。

## 实测情况（RTX 3080 20G，Vulkan）

- **Turbo**：8 步采样，双图参考链路正常，姿势有呼应，可用于姿势迁移。
- **8step**：链路跑通，但参考姿势与人物的遵循度偏弱，出图带参考线稿残影；姿势迁移建议优先标准版或 Turbo。

## 改动文件
- `backend/app/routers/tasks.py`：编辑模型白名单 + 姿势迁移千问校验。
- `frontend/src/views/EditImageView.vue`：模型下拉按模式过滤、默认步数补齐。

## 运行环境
- Windows x64；WebView2 Runtime（Win11 自带，Win10 需自行安装）。
- 发布包不含 CLI 引擎与模型权重，首次使用在应用内按需一键下载。

---

# English

## v1.5.2 — Pose Transfer Opens Up to Qwen Distilled Models

A locally run AI creation workstation (FastAPI backend + Vue 3 / TypeScript frontend). Pose transfer (two-image: subject + pose reference) was expanded from the single standard build to the whole Qwen-Image family: standard / Turbo / 8step, with the pose-transfer model list restricted to the Qwen family on both sides.

### Changes

**Pose transfer model expansion**
- Backend `_EDITABLE_MODELS` adds `qwen-image-2.1-turbo` and `qwen-image-2.1-8step`; a new `_POSE_MODELS` whitelist allows only Qwen models for `mode=pose`.
- The pose-transfer model is no longer forced back to the standard build; it is validated against the selection instead, and non-Qwen models return 400 on pose transfer.

**Frontend dropdown filtered by mode**
- Split `QWEN_EDIT_MODELS` (standard / Turbo / 8step) from the full editable model list; `modelOptions` is computed per mode: pose transfer shows only the three Qwen entries, while single-image edit and multi-image fusion keep all editable models.
- Entering pose transfer falls back to the standard build if the current model is not in the Qwen subset; per-model default steps are filled in (Turbo / 8step = 8).

### Test notes (RTX 3080 20G, Vulkan)
- **Turbo**: 8-step sampling, dual-reference pipeline works and the pose is followed reasonably.
- **8step**: pipeline runs, but adherence to the reference pose and subject is weaker, with residual reference line-art in the output; prefer the standard build or Turbo for pose transfer.

### Requirements
- Windows x64; WebView2 Runtime (preinstalled on Windows 11; install separately on Windows 10).
- The package does not bundle CLI engines or model weights; download on demand from the in-app setup flow.
