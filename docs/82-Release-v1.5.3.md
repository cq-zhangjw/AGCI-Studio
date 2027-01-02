# Release v1.5.3 — 图像精修开放 Qwen 系列并接入 PE 提示词增强

本地运行的 AI 创作工作台（FastAPI 后端 + Vue 3 / TypeScript 前端）。本轮把图像精修从单一标准版扩展到整个 Qwen-Image 系列，并在精修链路接入 PE-I2I 提示词增强；附带修复编辑工作台切换模式时上一模式选中图片残留到下一模式的问题。

## 下载资产

- 本轮未单独打包桌面包；如需免安装 Windows 包，沿用 `tools/package-release.ps1` 一键打包流程生成。
- 发布包不含 CLI 引擎与模型权重，首次使用在应用内按需一键下载。

## 主要功能

### 图像精修模型放开
- 精修模型下拉由硬编码标准版改为可选 Qwen-Image 三档：标准版 / Turbo / 8step；默认标准版，Turbo/8step 默认 8 步。
- 后端新增 `_REFINE_MODELS` 白名单校验：精修仅放行千问系列，非千问模型返回 400。

### 精修接入 PE 提示词增强
- 精修视图提示词条新增 PE 复选框（仅千问模型显示），复用姿势迁移的 PE-I2I 链路：先把短指令 + 待修原图扩写成结构化提示词，再喂扩散模型。
- 后端精修单图（`_image_path`）纳入 PE 参考图；精修分支 payload 落库 `use_pe`，历史回看可回填模型与 PE 开关。

### 附带修复
- 编辑工作台切换模式时清空单图主体 / 融合九宫格 / 姿势参考等全部跨模式素材，避免上一模式选中的图片带到下一模式。

## 改动文件
- `backend/app/routers/tasks.py`：精修千问白名单校验；精修 payload 落库 `use_pe`。
- `backend/app/services/qwen_service.py`：PE-I2I 参考图合并精修单图。
- `frontend/src/views/RefineView.vue`：模型下拉、PE 复选框、历史回填。
- `frontend/src/views/EditImageView.vue`：切换模式清空跨模式素材。

## 实测情况（RTX 3080 20G，Vulkan）
- Turbo + PE 精修端到端成功：PE 改写后扩散 8 步出图，约 27s。

## 运行环境
- Windows x64；WebView2 Runtime（Win11 自带，Win10 需自行安装）。
- 发布包不含 CLI 引擎与模型权重，首次使用在应用内按需一键下载。

---

# English

## v1.5.3 — Refine Opens Up to Qwen Family with PE Prompt Enhancement

A locally run AI creation workstation (FastAPI backend + Vue 3 / TypeScript frontend). Image refine now supports the whole Qwen-Image family, with PE-I2I prompt enhancement wired into the refine pipeline; this also fixes cross-mode image leftovers when switching edit modes.

### Features

**Refine model expansion**
- The refine model dropdown now offers three Qwen-Image builds: standard / Turbo / 8step; standard is the default, Turbo/8step default to 8 steps.
- A backend `_REFINE_MODELS` whitelist restricts refine to the Qwen family; non-Qwen models return 400.

**PE prompt enhancement in refine**
- A PE checkbox in the refine prompt bar (shown for Qwen models only) reuses the pose-transfer PE-I2I pipeline: the short instruction plus the base image are rewritten into a structured prompt before diffusion.
- The refine single image (`_image_path`) is passed as the PE reference; refine payload stores `use_pe`, and history restores model and PE toggle.

**Fix**
- Switching edit modes clears all cross-mode source media (single subject / fusion grid / pose reference), so the previous mode's selected image no longer carries over.

### Test notes (RTX 3080 20G, Vulkan)
- Turbo + PE refine end to end succeeded: PE rewrite followed by 8-step diffusion, about 27s.

### Requirements
- Windows x64; WebView2 Runtime (preinstalled on Windows 11; install separately on Windows 10).
- The package does not bundle CLI engines or model weights; download on demand from the in-app setup flow.
