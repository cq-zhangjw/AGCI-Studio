# 36-提示词优化接口长文本与布局JSON容错修复

## 背景

用户粘贴长文本（会议海报描述，约 700+ 字符）走「AI 优化」报错，
怀疑文本太长。排查后实际有两类根因，均非请求体长度：

### 1. LLM context / 输出上限
- `utils/guff_util.py::run_llama_cpp`：context `-c 4096`，长输入 + 长输出易溢出。
- `utils/llm_prompt_optimizer.py::PromptOptimizer`：默认 `max_new_tokens=256`，
  layout 模式 1600，多模块长布局输出被截断。

### 2. 布局 JSON（高密度文字）解析失败
`layout=True`（MOSS 布局 JSON）实测 500，traceback 定位两处：
- **规则复述污染**：LLM 先复述 system 规则再输出 JSON，`_extract_layout_json`
  从第一个 `{` 截取（命中的是规则示例 JSON）→ `json.loads` 解析失败。
- **bbox 坐标非法**：LLM 为复杂布局（6 模块 + 大量文字）输出的 bbox 常
  y 轴颠倒（`[-340,30,-280,-30]`）或越界（`y2=1216 > 608`）→ 校验抛错。

## 修复

### 1. 长度与 context 放宽
- `guff_util.py`：`-c 4096` → `-c 8192`
- `llm_prompt_optimizer.py`：默认 `max_new_tokens` 256 → 512；layout 模式 1600 → 4096
- `backend/app/routers/prompt.py`：`OptimizeRequest.prompt` `max_length` 4000 → 12000

### 2. 布局 JSON 容错（`_extract_layout_json` 重写）
- 遍历全部 `{` 候选，用 `JSONDecoder.raw_decode` 取首个合法 JSON
  （允许尾部额外文本，天然跳过规则复述/尾注）；
- bbox 归一化：坐标颠倒自动交换，越界 clamp 到 896×1216 画布
  （x∈[-448,448]，y∈[-608,608]），仅无面积退化框报错；
- `optimize(layout=True)` 首轮解析失败时降温度（0.5→0.2）重试一次。

## 验证

- 完整长文本（684 字符）API 实测：
  `layout=False` OK（输出 463 字符）；`layout=True` OK（输出 1436 字符布局 JSON）。
- bbox 单测：`[-340,30,-280,-30]` → 交换为 `[-340,-30,-280,30]`；
  `[-448,-240,448,1216]` → y2 clamp 为 608。
- 4 个修改文件 `py_compile` 通过，后端已重启。

## 遗留

布局 JSON 为 LLM 生成，语义质量（框是否合理）未做二次校验；
极端长文（>12000 字符）仍受后端上限约束。
