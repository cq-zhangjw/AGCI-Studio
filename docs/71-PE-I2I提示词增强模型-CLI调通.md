# 71 · Qwen-Image-2.1-PE-I2I 提示词增强模型 · llama.cpp CLI 调通

## 1. 结论

`Qwen-Image-2.1-PE-I2I` 是**图像编辑指令的提示词增强 LLM**（Qwen3.5-VL 9B 微调，架构 `qwen35`，混合 Attention + SSM/DeltaNet 循环层），**不是扩散生图模型**。它吃「参考图 + 一条模糊编辑短指令」，输出下游编辑模型可直接执行的结构化 JSON：

```json
{
  "rewritten_prompt": "扩写后的编辑指令",
  "wh_ratio": "目标比例，跟随原图时为空串",
  "ratio_follow": "跟随哪张图，如 <image1>；指定比例时为空串"
}
```

本机（i9-13900 + RTX 3080 20G，Windows，llama.cpp b13844）用 **`llama-cli.exe` 单次子进程（非 server）** 跑通：单图、多图（N≥2，输出 `<image1>/<image2>` 标签）均能拿到完整三字段 JSON。

后端选择结论：**用 Vulkan0；CUDA 后端崩溃，CPU 可兜底但慢**（与 docs/65 的 Vulkan 优先经验一致）。

| 后端 | 结果 | 速度 | 结论 |
| --- | --- | --- | --- |
| CPU（`--device none`） | 加载 + 推理正常，可出完整 JSON | 生成约 6.0 t/s | 兜底，慢 |
| **Vulkan0** | 加载 + 视觉编码 + 推理正常，JSON 完整 | 生成约 86.8 t/s（暖缓存） | **推荐** |
| CUDA0 | 计算图构建阶段 0xC0000005 访问违例，无有效日志 | 启动即崩 | 弃用，见 §5 |

## 2. 模型定性与文件清单

### 2.1 它是什么 / 不是什么

- 是：多模态语言模型（文本 + 视觉），把用户编辑意图扩写成精确指令；**不需要扩散主模型、不需要 VAE**。
- 不是：文生图/图生图扩散模型；`sd-cli` 这条链路不适用，应走 llama.cpp 文本/多模态 CLI。
- 架构：`qwen35`，32 层，大部分为 recurrent/SSM 层；tokenizer（248320 词表、merges、chat template）已**内置进主 GGUF**，无需外部 tokenizer 文件。

### 2.2 本地文件

| 文件 | 大小 | 说明 |
| --- | --- | --- |
| `models/image/Qwen-Image-2.1-PE-I2I/Qwen-Image-2.1-PE-I2I.Q5_K_M.gguf` | 6168.34 MB | 主语言模型（Q5_K_M） |
| `models/image/Qwen-Image-2.1-PE-I2I/Qwen-Image-2.1-PE-I2I.mmproj-bf16.gguf` | 879.01 MB | 视觉投影塔（clip / `qwen3vl_merger`） |
| `models/image/Qwen-Image-2.1-PE-I2I/assets/system_prompt.txt` | 0.02 MB | 官方系统提示词（语言决策、属性解耦、比例判定、JSON 输出规范） |

> 说明：与扩散模型不同，PE-I2I 目录下**没有**也不需要 `llm` 文本编码器与 `vae`；主 GGUF 本身就是 LLM。

## 3. 已验证 CLI 命令（非 server）

工作目录：`cli/llama-b12387-bin-win-cuda-12.4-x64/`

```powershell
$dir = "E:\my_projects\agci-studio\models\image\Qwen-Image-2.1-PE-I2I"

# 关闭 thinking（PowerShell 会吞掉命令行 JSON 引号，走环境变量最稳）
$env:LLAMA_ARG_CHAT_TEMPLATE_KWARGS = '{"enable_thinking": false}'

.\llama-cli.exe `
  -m  "$dir\Qwen-Image-2.1-PE-I2I.Q5_K_M.gguf" `
  --mmproj "$dir\Qwen-Image-2.1-PE-I2I.mmproj-bf16.gguf" `
  --device Vulkan0 `
  --image "<参考图1>" [--image "<参考图2>"] `
  -sysf "$dir\assets\system_prompt.txt" `
  -p "把背景天空改成日落晚霞，人物和潜水服保持不变" `
  -n 1024 --temp 1.0 --top-p 0.95 --top-k 20 -c 12288 --no-warmup
```

### 3.1 参数说明

| 参数 | 取值 | 说明 |
| --- | --- | --- |
| `-m` | 主 GGUF | 语言模型 |
| `--mmproj` | mmproj GGUF | 视觉投影塔，**必填**（mtmd/llama-cli 要求主模型与 mmproj 同给） |
| `--device` | `Vulkan0` / `none`(CPU) / `CUDA0` | 后端选择；CUDA 崩，见 §5 |
| `--image` | 图片路径，可重复 | 多图依次传入；输出按顺序引用 `<image1>/<image2>` |
| `-sysf` | system_prompt.txt | 官方系统提示词文件；结尾接用户指令 |
| `-p` | 用户编辑指令 | 单条 user 消息；chat template 由 GGUF 内置 |
| `-n` | 1024 | 最大生成长度；关 thinking 后 JSON 通常数百 token 即可 |
| `--temp` / `--top-p` / `--top-k` | 1.0 / 0.95 / 20 | 对齐模型卡采样 |
| `-c` | 12288 | 上下文；系统提示词约数千 token + 图片 token，4096 会超限（实测 5734 token） |
| 环境变量 `LLAMA_ARG_CHAT_TEMPLATE_KWARGS` | `{"enable_thinking": false}` | 关闭思维链；不开 thinking 时长推理会挤占 JSON 额度导致截断 |

### 3.2 关键坑位

- **上下文要够**：系统提示词 + 图片编码后约 5700+ token，`-c 4096` 直接报 `request exceeds the available context size`；给到 `12288` 稳妥。
- **thinking 默认很长**：模型默认 `enable_thinking=True`，思维链可达数千 token，`-n 1024~3000` 都可能在 JSON 前被截断。关闭 thinking 后直接出 JSON，最稳。
- **CLI JSON 传参**：PowerShell 下直接 `--chat-template-kwargs '{"enable_thinking":false}'` 会被吞引号报 parse error；必须走环境变量 `LLAMA_ARG_CHAT_TEMPLATE_KWARGS`。
- **mmproj 参数名**：是 `--mmproj`（不是 `--mm`）。

## 4. 封装脚本与实测

### 4.1 脚本

`tools/pe_i2i_cli.py`：子进程封装，命令构造、环境变量、JSON 提取解析（剥离 think 段与外壳噪声，回退兜底）全部内置。

命令行自测：

```powershell
# 单图
.\.venv\Scripts\python.exe tools\pe_i2i_cli.py `
  --image "outputs\20261230_182329\_input_original.png" `
  -p "把背景天空改成日落晚霞，人物和潜水服保持不变"

# 多图（可重复 --image）
.\.venv\Scripts\python.exe tools\pe_i2i_cli.py `
  --image "<主体图>" --image "<姿势参考图>" `
  -p "将图1的人物改为图2的坐姿，人物主体保持不变"
```

代码内复用：

```python
from tools.pe_i2i_cli import PEI2IEnhancer  # 或后续迁移到 utils/
enh = PEI2IEnhancer(device="Vulkan0")
out = enh.enhance(images=[img1, img2], instruction="...")
# -> {"rewritten_prompt": ..., "wh_ratio": "", "ratio_follow": "<image1>"}
```

### 4.2 实测样例

**单图**（主体：潜水服女性海边；指令：天空改晚霞）：

- `rewritten_prompt`：保留人物五官/肤色/姿态神情/潜水服款式版型颜色细节，仅背景天空与光照改为日落晚霞；
- `wh_ratio`: `""`，`ratio_follow`: `"<image1>"`（单图跟随原图比例）。

**多图**（图1 潜水女性 + 图2 坐姿白模；指令：人物改为图2坐姿）：

- `rewritten_prompt`：用 `<image1>`/`<image2>` 分别指代主体图与姿势图，明确关节角度/四肢位置/重心替换为图2坐姿，面部/发型/服装/配饰/身体比例保留图1；
- `wh_ratio`: `""`，`ratio_follow`: `"<image1>"`（画布为主体图）。

## 5. 问题排查：CUDA 后端崩溃

### 5.1 现象

- 默认（CUDA0）启动后在**计算图构建/张量分配阶段**即 0xC0000005 访问违例，进程退出，日志为空；
- 日志级别开到 verbose，停在 `llama_graph_n_input_tensors` 枚举节点之后、算子分发之前；
- 环境变量 `GGML_CUDA_DISABLE_GRAPHS=1` 无效，`--device Vulkan0` 正常。

### 5.2 根因

该模型是 **Qwen3.5 混合架构（Attention 滑窗 + SSM/DeltaNet 循环层）**。上游 llama.cpp 对该混合架构的 CUDA 后端算子/状态分发存在已知崩溃问题（recurrent state 落设备、checkpoint/图构建路径相关），属上游兼容问题，非本地配置错误。检索到的同类 issue：混合 recurrent 多模态 server 崩溃、hybrid SSM 任意 partial `-ngl` 均 core-dump、Vulkan tensor split 断言等。

### 5.3 处置

- 短期：默认走 **Vulkan0**；需要兜底时 `--device none` 走 CPU。
- 观察上游：待 llama.cpp 完善 qwen35 SSM 层的 CUDA 后端实现后，再切回 CUDA 验证。
- 不建议在当前 build 上尝试部分层 GPU offload（上游反馈混合 SSM 模型任意 `-ngl` 都可能 core-dump）。

## 6. 待办（后端接线，尚未实装）

现有提示词优化链路：`POST /api/prompt/optimize` → `llm_service.optimize(prompt, target_model, layout)` → `PromptOptimizer.optimize()`（纯文本 T2I 优化，走 ninfer）。

PE-I2I 属于**带图的编辑指令增强**，与纯文本 T2I 优化不同，接入时需注意：

1. 配置落到 `config.yaml`（新 CLI 分组：exe / model_dir / model / mmproj / system_prompt / device / 采样与上下文），`utils/paths.py` 增加读取常量与 health_check 条目；
2. 封装从 `tools/pe_i2i_cli.py` 迁移到 `utils/`（与 `guff_util.py` / `sd_cpp_util.py` 同一风格：子进程、临时文件、日志回调、输出解析）；
3. 编辑场景入口传入参考图列表与指令，解析返回三字段；`rewritten_prompt` 交下游编辑模型，`wh_ratio`/`ratio_follow` 用于确定输出比例；
4. 区分 T2I 纯文本优化（ninfer）与 I2I 带图增强（PE-I2I）两条路径，避免混用。
