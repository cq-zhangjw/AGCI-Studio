# 77 · 姿势库布局修复（grid → flex-wrap）与懒加载滚动兜底

## 1. 结论

姿势迁移模式的「姿势库」弹层在套壳内核下出现两个问题：卡片塌成连续白竖条、边框圆角与行列间距丢失；滚动到底后哨兵不再触发，后面的姿势不再加载。本轮把网格布局由 CSS grid 改为 flex-wrap，并给懒加载补上滚动监听兜底。

## 2. 现象

- 5 列网格中卡片之间没有间距、圆角边框不可见，白块上下紧贴连成竖条，仅最右一列观感正常。
- 选择 `all`（全部 1439 张）后，只渲染前面一小批，滚动到底不继续加载。

## 3. 改动

### 3.1 布局：grid → flex-wrap（`EditImageView.vue`）

| 项 | 改动前（grid） | 改动后（flex-wrap） |
| --- | --- | --- |
| 容器 | `display:grid; grid-template-columns:repeat(5,1fr); gap:10px` | `display:flex; flex-wrap:wrap; align-content:flex-start; gap:10px` |
| 卡片宽度 | `1fr` 自适应 | `width:calc((100% - 40px)/5)`，5 列等宽，扣除 4 个列间距 |
| 卡片外观 | `border:0`，仅白底圆角 | `border:1px solid var(--border)`，圆角 10px，白底，`box-sizing:border-box` |
| 图片高度 | `height:100%`（父级高度依赖图片，存在循环） | `height:auto`，按源图 3:4 自然比例撑开，`max-width/max-height:100%` 兜底 |

`aspect-ratio:3/4` 保留作为现代内核约束；旧内核不支持时由图片自然高度兜底，不再出现高度塌缩被 `overflow:hidden` 裁切。

### 3.2 懒加载：滚动监听双保险

- 抽出 `loadMorePoses()`，按 `POSE_PAGE` 分批增量，到达总数后停止。
- 新增 `.pose-grid` 的 `@scroll="onPoseGridScroll"`：滚动距底 200px 内即继续加载下一批。
- 保留原 `IntersectionObserver` 哨兵链路；两条链路任一触发都会续载，避免单条链路在特殊内核下判定不到哨兵而停住。

## 4. 验证

- 无头浏览器复刻：25 张真实缩略图按 5 列等宽排布，卡片间距、圆角、边框正常，每张人物完整无裁切。
- 前端 `npm run build`（含 `vue-tsc` 类型检查）通过，`dist` 产物已更新；后端静态读取 `dist`，无需重启。
- 后端姿势清单 `GET /api/poses` 返回 1439 张，缩略图接口 200。

## 5. 涉及文件

- `frontend/src/views/EditImageView.vue`：姿势库模板滚动绑定、`loadMorePoses / onPoseGridScroll`、flex 布局与卡片样式。
