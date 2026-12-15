# 52 - 作品分类 decide 自动判断与分类字典配置化

> 状态：已实施 · 日期：2026-12-15

## 1. 背景与目标

作品分类原先由用户在生成页手动点选，且 14 个分类在前端视图、后端路由白名单、批量脚本等处重复硬编码，新增 / 调整分类需要改多处代码。

本次改为：

1. 生成页不再提供手动选分类的入口；
2. 预览区（结果卡片）保留手动调整分类的下拉；
3. 任务收编（推理完成）后，调用 decide 决策模型按提示词做零样本分类，取置信度最高的分类；
4. 可用分类抽成独立 JSON 配置，前后端展示、下拉、主页筛选、白名单校验均以此为准；
5. 批量测试脚本的分类同样改由 decide 模型判断。

## 2. 分类字典（单一事实源）

文件：`config/categories.json`

结构：`default`（兜底分类 key）+ `categories[]`（`key` / `label` / `desc`）。

- `key`：稳定标识，入库与筛选使用；
- `label`：前端展示名；
- `desc`：交给 decide 模型的候选描述，决定判别粒度。

增删分类只需改这个 JSON，重启后端（或调用 `utils.categories.reload()`）即生效；无需改代码。

后端读取封装：`utils/categories.py`
- `list_meta()` / `keys()` / `label_of(key)` / `default_category()` / `is_valid(key)` / `decide_options()`。

## 3. decide 分类服务

文件：`backend/app/services/decide_service.py`

- 模型：`models/decide/chinese-decision-2b-gguf/chinese-decision-2b-Q8_0.gguf`（CPU 推理，不占显存）；路径在 `config.yaml` → `decide` 段，`utils/paths.py` 提供兜底。
- 机制复刻自 `models/decide/test.py`：读首位置候选字母（A/B/C…）logits，按模型自带校准温度（`decision_config.json`，缺省 1.0749）做 softmax，返回各候选概率与置信度最高项。
- `classify(prompt)` → `{ key, label, confidence, probs[] }`；模型不可用或推理异常时抛出，由上层回退默认分类，不阻断收编。
- 懒加载单例；`is_available()` 仅检查模型文件是否就位（不加载）。

## 4. 后端改动

### 4.1 自动回填（收编时）

`backend/app/task_manager.py`
- 新增 `_IMAGE_TYPES = {"text-to-image", "edit", "outpaint", "upscale"}` 与 `_resolve_category(task)`。
- 图像类任务收编进作品库前，用提示词调 decide 判断分类；失败回退请求原分类（合法时）→ 兜底默认分类。视频 / 音频任务沿用各自分类，不走 decide。
- `_ingest_works` 构造 `params` 时写入最终 `category`。

### 4.2 分类字典接口

`backend/app/routers/common.py`
- `GET /api/categories`：下发 `{ default, categories[] }`，供前端展示与筛选。
- 原有 `CATEGORIES` 白名单改为引用 `categories.keys()`。

### 4.3 白名单统一

- `routers/prompt.py`、`routers/gallery.py`：分类白名单统一改为 `categories.keys()` / `categories.is_valid()`。
- `schemas.py`：`TextToImageRequest.category` 改为 `Optional[str]`，去掉硬编码正则（视频 / 音频请求体仍保留原有校验，不在本次范围）。

### 4.4 路径与健康检查

- `utils/paths.py`：新增 `DECIDE_MODEL_DIR` / `DECIDE_MODEL_FILE` / `DECIDE_CONFIG_FILE`；`health_check()` 增加 decide 模型检查项。
- `config.yaml`：新增 `decide` 段（`model_dir` / `model`）。

## 5. 前端改动

### 5.1 共享分类工具

`frontend/src/utils/categories.ts`：`loadCategories()`（并发去重 + 缓存）、`cachedCategories()`、`labelOf()`、`defaultCategory()`。
`frontend/src/api/client.ts`：新增 `api.categories()`；`types/index.ts` 新增 `CategoryMeta` / `CategoriesResponse`。

### 5.2 生成页（TextToImageView.vue）

- 移除左侧「作品分类」手动按钮组及其本地 `category` 状态、本地硬编码分类表。
- 预览区分类下拉保留，候选项来自共享分类列表；展示名走 `labelOf()`。
- 提交文生图请求不再携带 `category`；分类由后端 decide 回填。
- 随机提示词请求不再传分类引导。

### 5.3 主页（HomeView.vue）

- 分类筛选 chips 由 `/api/categories` 派生；卡片分类标签走 `labelOf()`，不再维护本地映射表。

## 6. 批量测试脚本

`tools/batch_image_test.py`
- 移除本地 `CATEGORY_POOL`；新增 `decide_category(prompt)` 包装 decide 判断（失败回退默认）。
- `run` / `retry`：先生成提示词（女性组本地词库、随机组 LLM 生成），再由 decide 判断分类写入日志与提交体；不再随机抽分类、不再沿用旧分类。

## 7. 验证

- 后端模块导入、`py_compile`、前端 `npm run build` 均通过。
- decide 单测：「雪山湖畔奔跑的金毛犬」→ `animal`（0.614）；「雨夜霓虹悬浮车赛博都市」→ `cyberpunk`（0.579）。
- 端到端：提交一条不带分类的文生图（向日葵花田女性人像），任务 succeeded 后作品库记录自动分类为 `portrait`。

## 8. 回滚说明

- 前端：恢复 TextToImageView 的手动分类按钮组与本地分类表，提交体重新携带 `category`。
- 后端：`task_manager._resolve_category` 改为直接取请求分类；删除 `decide_service` 调用。
- 分类 JSON 与 `utils/categories.py` 可保留；回滚后前端硬编码分类需与 JSON 保持一致。
- decide 模型权重目录 `models/decide/` 未在本次删除，仅解除服务引用。
