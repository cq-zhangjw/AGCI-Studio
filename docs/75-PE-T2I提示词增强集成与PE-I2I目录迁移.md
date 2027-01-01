# 75 · PE-T2I 文生图提示词增强集成 + PE-I2I 目录迁移适配

## 1. 结论

把 `Qwen-Image-2.1-PE-T2I`（纯文本提示词改写模型）接入文生图链路，与已有的 PE-I2I（带参考图编辑增强）配套：

- **PE-T2I**：管**纯文生图**前置——短词 → 结构化英文长提示词 + 宽高比，走 `llama-cli` 单次子进程。
- **PE-I2I**：管**带参考图**的编辑前置（姿势迁移 / 多图融合），沿用 71 / 72 号实装。

同时完成两项收尾：

1. PE-I2I 模型目录从 `models/image/` 迁到 `models/llm/`，后端 `config.yaml` 与路径解析一并适配新的 `llm.llama-cli.model_config` 嵌套结构。
2. PE 复选框**仅在 qwen-image 系列模型**下显示；后台逻辑与 I2I 一致：不勾选走原逻辑，勾选后先做 PE 增强再推理；历史记录同时留存原提示词与优化后提示词。

端到端实测通过：短中文词经 PE-T2I 扩写后喂扩散模型，出图与扩写描述一致；`use_pe / original_prompt / optimized_prompt` 全部落库。

## 2. 模型与目录结构

### 2.1 两套 PE 模型对照

| 项 | PE-I2I（编辑增强） | PE-T2I（文生图增强） |
| --- | --- | --- |
| 模型目录 | `models/llm/Qwen-Image-2.1-PE-I2I/` | `models/llm/qwen-image-2.1-PE-t2i/` |
| 主权重 | `Qwen-Image-2.1-PE-I2I.Q5_K_M.gguf` | `Qwen-Image-2.1-PE-T2I.Q5_K_M.gguf` |
| 视觉塔 mmproj | `Qwen-Image-2.1-PE-I2I.mmproj-bf16.gguf` | **无**（纯文本模型） |
| 系统提示词 | `assets/system_prompt.txt` | `system_prompt.txt`（模型目录根） |
| CLI 输入 | 指令 + 参考图（`--image`） | 仅指令，不带图 |
| 输出 JSON | `rewritten_prompt / wh_ratio / ratio_follow` | `rewritten_prompt / wh_ratio`（无 `ratio_follow`） |

### 2.2 config 新结构

`config.yaml -> llm.llama-cli.model_config` 下分 `pe_i2i`、`pe_t2i` 两段，共用同一个 `llama-cli.exe`：

```yaml
llm:
  llama-cli:
    dir: cli/llama-b12387-bin-win-cuda-12.4-x64
    exe: llama-cli.exe
    model_config:
      pe_i2i:
        model_dir: models/llm/Qwen-Image-2.1-PE-I2I
        model: Qwen-Image-2.1-PE-I2I.Q5_K_M.gguf
        mmproj: Qwen-Image-2.1-PE-I2I.mmproj-bf16.gguf
        system_prompt: assets/system_prompt.txt
        device: Vulkan0
        context: 12288
        max_tokens: 2048
        temperature: 1.0
        top_p: 0.95
        top_k: 20
        timeout: 120
      pe_t2i:
        model_dir: models/llm/qwen-image-2.1-PE-t2i
        model: Qwen-Image-2.1-PE-T2I.Q5_K_M.gguf
        system_prompt: system_prompt.txt
        device: Vulkan0
        context: 8192
        max_tokens: 1024
        temperature: 1.0
        top_p: 0.95
        top_k: 20
        timeout: 120
```

路径解析统一在 `utils/paths.py`：PE 子进程共用 `PE_CLI_DIR / PE_CLI_EXE`，I2I / T2I 各自的模型、系统提示词、采样参数按变体读取；健康检查清单新增 `pe-t2i` 三条（exe / 模型 / 系统提示词）。

## 3. CLI 实测

PE-T2I 命令行（无 `--mmproj`、无 `--image`）：

```
llama-cli.exe -m <T2I gguf> --device Vulkan0 -sysf <system_prompt.txt> \
  -p "一只橘猫坐在窗边晒太阳，温暖午后" -n 1024 --temp 1.0 --top-p 0.95 --top-k 20 \
  -c 8192 --no-warmup --single-turn
```

环境变量 `LLAMA_ARG_CHAT_TEMPLATE_KWARGS={"enable_thinking": false}` 关闭 thinking（PowerShell 会吞命令行 JSON 引号，走环境变量最稳）。

输入短中文词，模型返回单行 JSON：

```json
{
  "rewritten_prompt": "A warm, realistic indoor photograph shows a ginger tabby cat seated on a windowsill beside a sunlit window. …",
  "wh_ratio": "3:2"
}
```

- 描述为英文长段落，覆盖主体、位置、材质、光照与构图；宽高比 `3:2`。
- 退出码 0，`--single-turn` 单轮后自动退出，不卡在交互态；超时由封装 kill 进程并回退原词。

## 4. 前后端改动

### 4.1 后端

| 文件 | 改动 |
| --- | --- |
| `backend/app/schemas.py` | `TextToImageRequest` 新增 `use_pe: bool = False` |
| `backend/app/routers/tasks.py` | 文生图提交落 `original_prompt / optimized_prompt / use_pe`，与编辑链路字段对齐；`use_pe` 随 payload 透传 |
| `backend/app/services/qwen_service.py` | 新增 `_is_qwen_image()`（前缀 `qwen-image` 判定）；`text_to_image` 分流前插入 PE-T2I 前置；`edit_image` 的 PE-I2I 条件叠加 qwen 系列判定 |
| `utils/pe_i2i_util.py` | 重构为通用变体封装：抽出 `_run()` / `_build_cmd()` / 配置表；保留 `PEI2IEnhancer` 与 `is_configured()` 兼容；新增 `PET2IEnhancer`、`is_t2i_configured()` |
| `utils/paths.py` | 适配 `llm.llama-cli.model_config` 嵌套读取；新增 `PE_T2I_*` 常量与健康检查条目 |

服务层 PE 前置逻辑（两条链路对称）：

- 满足条件（`use_pe=true` 且 qwen-image 系列，文生图无参考图要求、编辑链路还需有参考图）时调用对应增强器；
- 成功：`optimized_prompt = 改写结果`、`prompt = 改写结果`（喂扩散模型），记日志；
- 失败 / 超时 / 无有效改写：`optimized_prompt = ""`，回退原提示词，记 warn，**不中断出图**。

### 4.2 前端

| 文件 | 改动 |
| --- | --- |
| `frontend/src/views/TextToImageView.vue` | 新增 `usePe` 状态与 `isQwenModel` 判定；PE 复选框仅 qwen 系列显示；提交带 `use_pe`；历史 / 做同款回填 `use_pe` |
| `frontend/src/views/EditImageView.vue` | 新增 `isQwenModel` 判定；PE-I2I 复选框条件叠加 qwen 系列（`mode === 'pose' && isQwenModel`） |
| `frontend/src/api/client.ts` | `submitTextToImage` 类型补 `use_pe?: boolean` |
| `frontend/src/i18n/messages.ts` | 复用既有 `edit.usePe` 文案（中 / 英 / 日），无需新增键 |

## 5. 端到端实测

机器：i9-13900 + RTX 3080 20G，Windows，扩散 20 步。

| 任务 ID | 路径 | 模型 | PE | 落库优化词 | 扩散耗时 | 批次产物 |
| --- | --- | --- | --- | --- | --- | --- |
| `task_35a79b786aef4853` | 文生图 | `qwen-image-2.1` | PE-T2I 前置 | 2743 字符英文长词 | 66.56s（扩散 61.31s） | `20270101_090257/output_01.png` |

落库字段核对：

```json
{
  "prompt": "<PE-T2I 扩写后实际喂扩散模型的英文长提示词>",
  "original_prompt": "赛博朋克风夜景，霓虹灯街道，湿润路面",
  "optimized_prompt": "<PE 扩写结果，2743 字符>",
  "use_pe": true,
  "model": "qwen-image-2.1"
}
```

结果样例：`docs/images/pe-t2i-cyberpunk.png`——雨夜赛博朋克街道、霓虹路面倒影、独行人物与中文招牌，与 PE 扩写描述一致。

## 6. 坑位与边界

- **T2I 无视觉塔**：命令不带 `--mmproj`、不带 `--image`；封装按变体决定是否追加 mmproj 与参考图参数。
- **输出字段差异**：T2I 无 `ratio_follow`，`extract_json` 容错缺字段（回退空串），不影响主链路。
- **设备沿用 71 号结论**：PE 走 Vulkan0；CUDA 后端对该 qwen35 SSM 混合架构图构建阶段崩溃，CPU（`--device none`）仅作慢兜底。
- **宽高比暂不回填尺寸**：PE-T2I 返回的 `wh_ratio` 目前只记录、不自动改写前端宽高；输出尺寸仍跟随前端所选比例 / 自定义值。后续如需「按 PE 建议比例出图」，再把 `wh_ratio` 映射回 `width / height`。
- **非 qwen 模型不增强**：FLUX / LongCat / MOSS 等系列即使表单残留勾选态，前端提交与后端判定都会把 `use_pe` 置 false，不会误走 PE 链路。

## 7. 清理

本次自测产生的根目录临时脚本、日志、探测产物（`_*.py`、`_*.json`、`_debug_*`、`*.log`、`resp1.json` 等，均被 `.gitignore` 忽略）已全部删除；`tools/` 下的入库脚本未受影响。

## 8. 涉及文件清单

### 后端 / 工具

| 文件 | 改动 |
| --- | --- |
| `backend/app/routers/tasks.py` | 文生图 payload 落原词 / 优化词 / use_pe，字段透传 |
| `backend/app/schemas.py` | `TextToImageRequest.use_pe` |
| `backend/app/services/qwen_service.py` | qwen 系列判定 + PE-T2I 前置，I2I 条件叠加判定 |
| `utils/pe_i2i_util.py` | 通用变体封装 + `PET2IEnhancer` |
| `utils/paths.py` | 新嵌套配置解析 + PE-T2I 常量 / 健康检查 |
| `config.yaml` | `llm.llama-cli.model_config.pe_i2i / pe_t2i` |

### 前端

| 文件 | 改动 |
| --- | --- |
| `frontend/src/views/TextToImageView.vue` | PE-T2I 复选框、状态、提交与回填 |
| `frontend/src/views/EditImageView.vue` | PE 复选框叠加 qwen 系列判定 |
| `frontend/src/api/client.ts` | t2i 提交类型补 `use_pe` |

### 数据

| 目录 | 内容 |
| --- | --- |
| `models/llm/Qwen-Image-2.1-PE-I2I/` | PE-I2I 权重 + mmproj + 系统提示词（由 `models/image/` 迁入） |
| `models/llm/qwen-image-2.1-PE-t2i/` | PE-T2I 权重 + 系统提示词（无 mmproj） |
