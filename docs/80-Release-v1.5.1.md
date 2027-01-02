# Release v1.5.1 — 历史缩略图重复渲染修复

本地运行的 AI 创作工作台（FastAPI 后端 + Vue 3 / TypeScript 前端）。本轮为纯前端补丁：修复放大 / 编辑历史记录的缩略图把结果图重复渲染了一份，原本应「原图 | 结果」左右两张，实际显示成三格的问题。

## 下载资产

- 本轮未单独打包桌面包；如需免安装 Windows 包，沿用 `tools/package-release.ps1` 一键打包流程生成。

## 主要修复

### 历史缩略图：双图分支结果图被重复渲染
- `HistoryGallery.vue` 缩略图模板原本分三档：多图素材网格、双图（原图 + 结果）、单图兜底。
- 外层兜底的结果媒体块没有条件包裹，在双图分支内已渲染结果图的情况下又无条件再渲染一份，flex 横排后多出一格，表现为三格缩略图。
- 将外层兜底结果媒体收进 `<template v-else>`，仅在「无原图副本（单图）/ 音频」时渲染；多图网格、双图左右两张、单图三类分支各自只出一份结果媒体。

## 运行环境
- Windows x64；WebView2 Runtime（Win11 自带，Win10 需自行安装）。
- 发布包不含 CLI 引擎与模型权重，首次使用在应用内按需一键下载。

---

# English

## v1.5.1 — History Thumbnail Duplicate Render Fix

A locally run AI creation workstation (FastAPI backend + Vue 3 / TypeScript frontend). This is a frontend-only patch that fixes the history gallery thumbnail: the result image was rendered a second time, so upscale/edit history showed three tiles instead of the expected two-column original | result.

### Assets
- No standalone desktop package this round; use `tools/package-release.ps1` to produce a portable Windows build on demand.

### Fix

**History thumbnail: duplicated result image in the dual-image branch**
- The thumbnail template has three branches: source grid, dual (original + result), and single-image fallback.
- The outer fallback result-media block had no conditional wrapper, so after the dual branch already rendered the result image it rendered one more copy, producing an extra flex column (three tiles).
- The fallback block is now wrapped in `<template v-else>`, rendered only for single-image / audio entries; the source grid, dual two-column, and single-image branches each render the result media exactly once.

### Requirements
- Windows x64; WebView2 Runtime (preinstalled on Windows 11; install separately on Windows 10).
- The package does not bundle CLI engines or model weights; download on demand from the in-app setup flow.
