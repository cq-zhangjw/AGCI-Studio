# Release v1.5.4 — 抠图透明背景改为标准正方格棋盘预览

本地运行的 AI 创作工作台（FastAPI 后端 + Vue 3 / TypeScript 前端）。本轮纯前端 UI 调整：把抠图结果原来的 45° 斜纹背景换成标准相邻两色正方格棋盘，透明区和主体边缘看得更清楚，视觉上更专业。

## 下载资产

- 本轮未单独打包桌面包；如需免安装 Windows 包，沿用 `tools/package-release.ps1` 一键打包流程生成。
- 发布包不含 CLI 引擎与模型权重，首次使用在应用内按需一键下载。

## 主要改动

### 抠图棋盘格预览
- 主预览区 `.canvas`、前后对比滑块右侧透明区、历史记录缩略图三处背景，由斜纹改为两色正方格交替棋盘（主预览 16px、缩略图 10px）。
- 滑块复用组件 `BeforeAfterSlider` 新增 `checkerboard` 开关，默认关闭；放大、编辑、精修等不透明结果视图不传该开关，保持原纯色底，不受影响。
- 深色主题棋盘为两档半透明白叠加在深底上，相邻方格交替，便于判断抠图边界与残留。

## 改动文件
- `frontend/src/components/BeforeAfterSlider.vue`：新增 `checkerboard` prop 与 `.ba-checker` 棋盘样式。
- `frontend/src/views/KoutuView.vue`：滑块开启棋盘；主预览区、历史缩略图背景改为正方格棋盘。

## 实测情况（RTX 3080 20G，Vulkan）
- 前端 `npm run build`（含 vue-tsc 类型检查）通过；用历史 RGBA 抠图结果在深底合成核对，方格规整、对比适中。

## 运行环境
- Windows x64；WebView2 Runtime（Win11 自带，Win10 需自行安装）。
- 发布包不含 CLI 引擎与模型权重，首次使用在应用内按需一键下载。

---

# English

## v1.5.4 — Cutout Preview Switches to a Standard Checkerboard

A locally run AI creation workstation (FastAPI backend + Vue 3 / TypeScript frontend). This is a frontend-only UI tweak: the cutout result background changes from a 45° diagonal hatch to a standard two-tone checkerboard, making transparent areas and subject edges clearer and more professional.

### Changes

**Checkerboard preview for cutouts**
- The main canvas, the transparent side of the before/after slider, and history thumbnails now use an alternating two-tone checkerboard (16px main, 10px thumb) instead of diagonal hatching.
- The shared `BeforeAfterSlider` component gains a `checkerboard` flag, off by default; upscale, edit and refine views with opaque results keep their original solid background.
- In the dark theme the checkerboard uses two semi-transparent white levels over the dark base, alternating per cell to expose cutout edges and leftovers.

### Files
- `frontend/src/components/BeforeAfterSlider.vue`: new `checkerboard` prop and `.ba-checker` checker style.
- `frontend/src/views/KoutuView.vue`: enable checker on the slider; main canvas and history thumbnails use the checkerboard.

### Test notes (RTX 3080 20G, Vulkan)
- Frontend `npm run build` (with vue-tsc type check) passes; checked against a historical RGBA cutout composited on a dark base — cells are regular with balanced contrast.

### Requirements
- Windows x64; WebView2 Runtime (preinstalled on Windows 11; install separately on Windows 10).
- The package does not bundle CLI engines or model weights; download on demand from the in-app setup flow.
