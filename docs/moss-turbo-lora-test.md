# MOSS-Image-SFT 加速 LoRA 实测（DiffSynth TurboLoRA）

日期：2026-12-25 · sd-cli commit `ea209db` · RTX 3080 20G

## 结论

1. 两个加速 LoRA 已下载到 `models/image/moss-image-sft/loras/`，但 **sd-cli 无法应用**：`(0 / 524) LoRA tensors have been applied`，出图与不加 LoRA 完全一致。
2. 试过三种命名都不行：
   - 原始 PEFT 名 `layers.0.proj.ffn_down.lora_A.default.weight` → 0 / 524
   - `lora_down` / `lora_up` 后缀 → 0 / 524
   - sd.cpp 内部键名 `lora.layers.0.proj.ffn_down.weight.lora_down` → 0 / 524
3. 原因是 sd.cpp 目前对 MOSS-Image 的 LoRA 只支持 edit LoRA（PR #2203 引入 `moss-edit-lora` 格式与配套 adapter_config），纯 T2I 加速 LoRA 走不通。
4. 立即可用的替代：**把采样步数从 50 降到 25**，画质肉眼无差，耗时减半。

## 耗时与画质实测（1024×1024，seed 2026，同一 prompt）

| 配置 | 步数 | 耗时 | 画质 |
| --- | --- | --- | --- |
| 原生 50 步 / CFG 3.0 | 50 | 107.47s | 完整锐利 |
| 原生 25 步 / CFG 3.0 | 25 | 56.38s | 与 50 步无肉眼差异 |
| 原生 8 步 / CFG 1.0 | 8 | 13.46s | 糊成一片，不可用 |
| 8 步 + OPD LoRA（未生效） | 8 | 13.25s | 与上一行完全相同 |

## 已下载资产

`models/image/moss-image-sft/loras/`：
- `model-8steps.safetensors`（621MB，OPD 蒸馏）
- `model-8steps-dmd2.safetensors`（1.19GB，DMD2 蒸馏，官方 2048 训练）
- `moss-opd8-sdcpp.safetensors`（转换产物，键名已改成 sd.cpp 风格，仍 0 命中）

转换工具：`tools/convert_lora_keys.py`（`--style sdcpp|peft`）

## 若要真正跑 8 步，三条路

1. **离线 merge 进 GGUF**（推荐，一次性成本）：临时装 torch，用 diffusers 载入 5B DiT（bf16 约 10GB，CPU merge 可行）→ 合并 `B@A * alpha/rank` → 导出 safetensors → `sd-cli -M convert` 转 GGUF Q8。之后项目仍只依赖 sd-cli。
2. **换 ComfyUI / DiffSynth 后端**跑 8 步 LoRA：原生支持 PEFT LoRA，但要在项目外维护一套 Python 环境。
3. **等 sd.cpp 上游支持** T2I 加速 LoRA。

## 待定

- 是否把 `moss-image-sft` 的默认步数从 50 改成 25（`config.yaml` 的 `image.sd-cli.model_config.moss-image-sft.steps`）。
