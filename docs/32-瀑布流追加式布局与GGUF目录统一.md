# 32 - 瀑布流布局重构（追加式不重排）+ Qwen GGUF 模型目录统一（v1.3.6）

> 状态：已实施 · 日期：2026-10-25

## 1. 瀑布流问题与根因

- **现象**：滚动到底部加载新一组图片时，已加载卡片位置跳走（被重排序），很突兀。
- **根因**：原实现用 CSS `columns: 4`（multi-column）布局。columns 在容器内容变化（追加新卡片、图片加载改变高度）时会对**全部元素重新分配列**，已渲染卡片随之换列/位移。
- **连带 bug**：改造期间曾采用 `display: flex` + `mcol { flex: 1 1 0 }`，在 Edge 下 flex 子项宽度分配异常（computed `flex: 1 1 0px` 但实际宽度 0），卡片全部缩成 ~34px 竖条 → 主页画廊视觉空白（仅左侧一条窄竖线）。

## 2. 修复方案

`frontend/src/views/HomeView.vue`：

- **JS 贪心分列（追加式）**：新增 `columns` computed——按每张图预估高宽比（`params.width/height`）放入当前最矮列。分列是纯函数：前缀输入相同则前 N 张的分列结果不变，滚动追加新组时**已渲染卡片列归属与列内顺序永不改变**，只向后追加。
- **CSS Grid 承载列容器**：`.masonry { display: grid; grid-template-columns: repeat(var(--cols), 1fr) }`（列数由 `colCount` 动态注入，窄屏 2 列 / 桌面 4 列），`.mcol` 为纵向 flex 列。Grid 等分列宽确定可靠，规避了 flex 子项宽度塌陷。
- 卡片、做同款/删除按钮、灯箱索引（按 `filtered.indexOf`）均不受列分布影响。

## 3. Qwen GGUF 模型目录统一

- 移动 `sd_cpp/models/` 下 qwen 系组件 → `models/gguf/`：`qwen_image_2.1-Q8_0.gguf`、`Qwen3VL-8B-Instruct-Q4_K_M.gguf`、`mmproj-Qwen3VL-8B-Instruct-F16.gguf`、`qwen_image_2.1_vae_bf16.safetensors`。
- 引用更新：`utils/sd_cpp_util.py` 默认路径与注释、`utils/qwen_21_gguf_util.py` 默认组件路径、`utils/flux2_gguf_util.py` 错误提示；`docs/26` 模型目录说明。
- `sd_cpp/models/` 仅剩无关的 `ae.safetensors`（保留不动）。

## 4. 验证

- puppeteer（真实 Chromium/Edge 内核）诊断：修复前列宽 `[0,0,0,0]`、卡片 34px；修复后列宽 `[304,304,304,304]`、图片自然尺寸正常、4 列瀑布流 + 卡片信息 + 操作按钮渲染完整。
- 模型路径解析：`QwenImage21Util` / `Flux2KleinUtil` 自动发现均定位 `models/gguf/`。
