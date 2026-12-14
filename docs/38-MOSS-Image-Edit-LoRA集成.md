# 38-MOSS-Image-Edit LoRA 集成

## 背景

用户提供知乎推广截图（2026-10-22 发布）称存在 "MOSS-Image-Edit LoRA"（297MB bf16，作者 chinoll，HuggingFace `chinoll/Moss-Image-Edit`），要求验证可行性，若编辑 OK 则将 moss 加入编辑页模型列表。

## 调研结论（已核验）

- **LoRA 规格**：297MB bf16，rank 64 / alpha 64 / dropout 0，覆盖 DiT 全部 42 层共 252 个 proj 目标（q/k/v/o/ffn_up_gate/ffn_down），adapter format `moss-edit-lora` v1。
- **机制**（参考条件编辑）：参考图经 FLUX.2 VAE 编码为 latent 前缀（t=0、只 attend 自身），目标/文本保留原联合注意并可 attend 参考；参考分支 K/V 预计算一次（KV cache）。文本端走官方 pipeline `encode_prompts`（Qwen chat template + enable_thinking）。
- **能力边界**：擅长颜色/服饰/光照/季节/风格/表情编辑；不承诺增删物体。提示词必须自己描述编辑内容（文本编码器看不到参考图），多图须按编号指明角色（最多 4 张）。
- **实现来源**：作者 Chenkin-x 推理仓库 `moss_edit` 包（独立 diffusers 系推理栈，不依赖 ComfyUI）。本地基座 `models/MOSS-Image-SFT`（OpenMOSS 官方快照）与之完全兼容。

## 集成内容

| 项 | 说明 |
|---|---|
| `utils/moss_edit/` | 作者推理包（components/lora/model/sampling/processing/__init__，绝对导入改相对） |
| `utils/moss_edit_util.py` | `MossImageEditUtil` 懒加载单例：`edit_image(prompt, image_paths, ...)` 对齐项目 util 接口，1~4 张参考图 |
| `backend/app/services/moss_service.py` | 新增 `edit_image(task)`：参考图列表 + 编辑指令 → 编辑出图；复制素材 `_input_original*` 供历史回显 |
| `backend/app/routers/tasks.py` | 编辑白名单 + `execute_task` 分发增加 `moss-image-sft` |
| `frontend/src/views/EditImageView.vue` | `EDIT_MODELS` 增加 `MOSS-Image SFT (Edit)`（首位），默认 30 步 |

## 显存策略（3080 20G）

DiT bf16 ~10.2GB 与 text_encoder ~16.8GB 无法同驻 GPU。每次编辑按
"编码（TE+VAE 上 GPU）→ 释放 → DiT 上 GPU 采样 → VAE decode" 顺序搬运；
DiT+LoRA 权重 CPU 驻留单例，二次编辑仅搬移不重载（约 1.8s）。

## 默认参数

- steps=30、CFG 4.0（作者/ComfyUI PR #17296 推荐）
- shift 沿用 snapshot scheduler 默认 5.0
- 输出尺寸：保持参考图尺寸（长边 ≤1024、16 对齐、不放大）
- 参考图长边 512~1024 不裁剪

## 验证记录

1. **CLI 冒烟**（512×512、20 步）：链路跑通，77.8s。
2. **效果验证**（1024×1024、30 步、CFG 4.0）：
   - 输入：橘白小猫戴蓝色礼帽叼红苹果（白底）
   - 指令："将小猫戴的帽子改为红色，其余内容保持不变"
   - 结果：帽子→红色 ✓，猫咪/苹果保留 ✓，背景随 LoRA 风格自由变化为紫色（编辑型 LoRA 正常现象）
3. **端到端 API**（POST /api/tasks/edit，model=moss-image-sft）：任务 succeeded，
   进度 0→100% 正常上报，elapsed 130.5s（含首次编码组件加载），输出与 `_input_original.png` 正确落盘。

## 已知限制

- text_encoder 编码为 Qwen3.5 混合注意力参考实现（未装 causal_conv1d / flash-linear-attention），编码耗时偏高；可后续安装优化。
- LoRA 不承诺增删物体：需删除/新增物体时建议改用 qwen-image-edit-q4。
- 编辑输出背景等非指令区域可能随参考图风格漂移。
