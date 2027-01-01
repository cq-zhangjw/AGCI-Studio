# Release v1.4.1 — 姿势库布局修复与懒加载兜底

本地运行的 AI 创作工作台（FastAPI 后端 + Vue 3 / TypeScript 前端）。本轮为纯前端补丁：修复姿势迁移模式「姿势库」弹层在套壳内核下卡片塌成竖条、间距边框丢失，以及滚动到底后列表不再续载的问题。

## 下载资产

- 本轮未单独打包桌面包；如需免安装 Windows 包，沿用 `tools/package-release.ps1` 一键打包流程生成。

## 主要修复

### 姿势库布局：grid 改为 flex-wrap
- 网格由 CSS grid 改为 `flex-wrap`，5 列等宽，行列间距双向生效；卡片补回浅边框、圆角与白底。
- 图片按源图 3:4 自然比例撑开，避免旧内核不认 `aspect-ratio` 时高度塌缩被裁切。

### 懒加载：滚动监听双保险
- 抽出分批增量逻辑，滚动距底 200px 内即加载下一批；保留原哨兵 `IntersectionObserver`，两条链路任一触发都会续载，全部 1439 张可滚动浏览到底。

## 运行环境
- Windows x64；WebView2 Runtime（Win11 自带，Win10 需自行安装）。
- 发布包不含 CLI 引擎与模型权重，首次使用在应用内按需一键下载。

## 配套履历文档
- `docs/77-姿势库flex布局修复与懒加载滚动兜底.md`

---

# English

## v1.4.1 — Pose Library Layout Fix and Lazy-Load Fallback

A locally run AI creation workstation (FastAPI backend + Vue 3 / TypeScript frontend). This is a frontend-only patch that fixes the pose-picker panel of the pose-transfer mode: cards collapsed into vertical strips with missing spacing and borders, and the list stopped loading after scrolling to the bottom.

### Assets
- No standalone desktop package this round; use `tools/package-release.ps1` to produce a portable Windows build on demand.

### Fixes

**Pose library: grid → flex-wrap**
- The layout moves from CSS grid to `flex-wrap`: five equal columns with working row and column gaps; cards regain a light border, rounded corners, and white background.
- Images keep their natural 3:4 aspect, so older kernels that ignore `aspect-ratio` no longer collapse and clip the card height.

**Lazy-load: scroll listener as a second safety net**
- Pagination is split into an increment helper that loads the next batch within 200px of the bottom; the original `IntersectionObserver` sentinel is kept, so either path triggers continuation and all 1439 poses can be scrolled through.

### Requirements
- Windows x64; WebView2 Runtime (preinstalled on Windows 11; install separately on Windows 10).
- The package does not bundle CLI engines or model weights; download on demand from the in-app setup flow.
