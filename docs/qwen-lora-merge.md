# Qwen-Image-2.1 LoRA 验证与落地记录

日期：2026-12-25 · sd-cli `stable-diffusion.cpp` commit `ea209db` · RTX 3080 20G · Windows

本次验证两支 LoRA：蒸馏加速（DiffSynth）与抠图（zhhxiongmao）。

---

# 第一部分：蒸馏加速 LoRA

## 一、结论

最终落地：**只实装合并 8 步版 `qwen-image-2.1-8step`**。

| 候选 | 采样 1024² | 质量判断 | 最终 |
| --- | --- | --- | --- |
| 原生 20 步（cfg 2.5） | 64.19s | 基线 | 保留不动 |
| 现有 turbo 8 步 GGUF | 23.31s | 可用 | 保留不动 |
| 合并 8 步（base + T2I-8steps） | **11.51s** | 优于原生 20 步 | ✅ 已实装 |
| 合并 3 步（turbo + Turbo-T2I-3steps） | **5.34s** | 写实人像面部发柔，质量不过关 | ❌ 已移除 |

3 步版本速度最快（1080p 10.45s、中文海报文字全对），但写实人物题材的面部与轮廓偏柔，按"质量优先"移除。

## 二、素材来源

LoRA 仓库：`DiffSynth-Studio/Qwen-Image-2.1-TurTurbo`（slug 是 `TurTurbo`，写成 `-Turbo` 会 404）。

- `T2I-8steps.safetensors`，681,699,696 B —— 基于 Qwen-Image-2.1 训练，20 GPU·h
- `Turbo-T2I-3steps.safetensors`，681,699,696 B —— 基于 Qwen-Image-2.1-Turbo 二次蒸馏，2 GPU·h

两者结构相同：456 张量 / 228 模块 / rank 128，PEFT 命名（`lora_A.default.weight` / `lora_B.default.weight`）。

底图取 diffusers 分片（`Qwen/Qwen-Image-2.1` 与 `Qwen/Qwen-Image-2.1-Turbo`），各 9.97GB + 4.26GB，只需 transformer，不需要 text_encoder。

## 三、合并流程

环境隔离：`.venv_merge`（`D:\Program Files\Python\Python312` 建，torch 2.16.0+cpu + safetensors + numpy），项目主 `.venv` 全程未动。

覆盖率：DiT 297 键 vs LoRA 228 模块，`<module>.weight` 全部命中，**missing 0**，无需改键名。

```powershell
# 8 步：base + T2I-8steps
.\.venv_merge\Scripts\python.exe tools\merge_lora_into_dit.py `
  --dit-dir merge_tmp\qwen_dit `
  --lora models\image\qwen-image2.1-turbo\loras\T2I-8steps.safetensors `
  --output merge_tmp\qwen_2.1_8step_merged.safetensors --scale 1.0
# -> merged 228, missing 0, 14.23GB

# 转会 GGUF（297 张量，10s）
.\cli\sd_cpp\bin\sd-cli.exe -M convert --diffusion-model merge_tmp\qwen_2.1_8step_merged.safetensors `
  -o models\image\qwen-image2.1\qwen-image-2.1-8step-Q8_0.gguf --type q8_0
```

合并规则：`W' = W + (B @ A) * scale`，`scale = 1.0`（对应 PEFT 默认 alpha == rank）。

## 四、sd.cpp 直挂能力：Qwen 与 MOSS 不同

同一条 LoRA 不合并、直接 `--lora-model-dir` + prompt 内 `<lora:xxx:1.0>`：

| LoRA | 底图 | 直挂结果 |
| --- | --- | --- |
| `T2I-8steps` | `qwen_image_2.1-Q8_0.gguf` | **448 / 448 applied**，出图可用，14.28s |
| `Turbo-T2I-3steps` | `qwen-image-2.1-turbo-Q8_0.gguf` | 未产出图片（失败） |

Qwen 架构的 PEFT 键名 sd.cpp 能识别（MOSS 是 `0 / 524` 全丢）。但 8 步直挂比合并版慢 3s（运行时逐层 apply），3 步直挂跑不出图，所以两条都走合并。

## 五、3 步的 sigma 调度（本次唯一必须调参的地方）

3 步用默认 `flow-shift 3` 会发虚、人物轮廓重影。实测三档（1024²，同 prompt 同 seed）：

| sigmas | 结果 | 耗时 |
| --- | --- | --- |
| 默认（无 sigmas） | 发虚，边缘重影 | 5.87s |
| `1.0,0.926626,0.704534,0.0`（取 turbo 8 步前段） | 最干净 | 5.34s |
| `1.0,0.85,0.55,0.0` | 面部略糊 | 5.33s |

8 步不需要 sigmas，`flow_shift 3` 即可。

## 六、耗时与质量

| 配置 | 1024×1024 | 1080×1920 |
| --- | --- | --- |
| 原生 20 步 cfg 2.5 | 64.19s | — |
| turbo 8 步 GGUF | 23.31s | — |
| 合并 8 步 | **11.51s** | 34.91s |
| 合并 3 步 | **5.34s** | 10.45s |

端到端队列：3 步 task `task_a9485fed70534a06` 9.63s / 8 步 task `task_0a3627ced2f54a59` 15.30s，均 succeeded。

质量：合并 8 步的木栈桥栏杆、水面波纹、纸纹、印章细节比原生 20 步更实；中文海报「山野茶会」「秋分 · 限量新茶」全部正确。

## 七、实装结果

`config.yaml` 的 `image.sd-cli.model_config` 在 `qwen-image-2.1-turbo` 之后新增：

```yaml
      # Qwen-Image-2.1 8step（DiffSynth T2I-8steps 蒸馏 LoRA 离线合并进 base）
      qwen-image-2.1-8step:
        label: Qwen-Image-2.1 8step
        diffusion: qwen-image2.1/qwen-image-2.1-8step-Q8_0.gguf
        llm: qwen-image2.1/llm/Qwen3-VL-8B-Instruct-abliterated.Q6_K.gguf
        llm_vision: qwen-image2.1/llm_vision/Qwen3-VL-8B-Instruct-abliterated.mmproj-Q8_0.gguf
        vae: qwen-image2.1/vae/qwen_image_2.1_vae_bf16.safetensors
        steps: 8
        cfg: 1.0
        sampler: euler
        flow_shift: 3
```

3 步的配置块与 `qwen-image-2.1-3step-Q8_0.gguf`（7.59GB）已删除，后端已重启，模型列表回到 12 个：

`qwen-image-2.1`、`qwen-image-2.1-turbo`、`flux-2-klein-9b`、`flux-3-klein`、`moss-image-base`、`moss-image-sft`、`z-image`、`z-image-turbo`、`longcat-image`、`longcat-image-edit`、`qwen-image-2.1-8step`、`moss-image-sft-8step`。

---

# 第二部分：抠图 LoRA（zhhxiongmao/koutu_qwen2.1_v1）

## 八、素材

仓库 `zhhxiongmao/koutu_qwen2.1_v1`，基座 `Qwen/Qwen-Image-2.1`，Apache-2.0，DiffSynth 训练，48 张图 / 5000 步，**无触发词**。

文件按训练步数分档，每档 83,943,888 B：`c1-st1000 / st2000 / st3000 / st4000 / st5000`。

本次下载 `c1-st5000` 与 `c1-st4000` 到 `models/image/qwen-image2.1/loras/`。

结构：448 张量 / 224 模块 / **rank 16**，PEFT 命名。

## 九、验证结果

### 直挂可用

`--lora-model-dir` + `<lora:koutu_qwen2.1_v1_c1-st5000:1.0>`，日志 `(448 / 448) LoRA tensors have been applied` —— 无需合并，比加速 LoRA 那套省事。

### 白底分离能力（相对原生）

同 prompt（白底床垫、居中产品图）对比：

| 版本 | 主体与背景分离 | 采样 |
| --- | --- | --- |
| 原生 20 步 | 白物体+白背景几乎融在一起，纹理与轮廓丢 | 50.01s |
| 20 步 + LoRA | 主体清晰、有柔和落地阴影、可抠 | 62.77s |
| **8 步合并 + LoRA** | 与 20 步版接近 | **13.43s** |

背景纯度（四角 60px 采样，RGB 0-255）：

| 图 | 角落均值 | 标准差 |
| --- | --- | --- |
| 8 步 + LoRA 床垫 | 252.5 / 253.6 / 254.1 | 1.6 |
| 8 步 + LoRA 球鞋 | 235.4（略灰但极均匀） | 0.6 |
| 8 步 + LoRA 椅子 | 252.4 / 253.4 / 254.0 | 1.4 |

阈值 240～250 直接切背景，边缘干净。

### 不会强制白底

用"红苹果放在木桌上、午后阳光、温馨厨房"这种纯场景 prompt：LoRA **不强制白底**，场景图照常生成，质量正常。也就是说这支 LoRA 可以在"抠图素材模式"下常开，不影响普通创作。

### 已验证的题材

床垫、白球鞋、白沙发椅三类白底产品图均成功；材质纹理（绗缝、织物、皮革）保留完整。

## 十、局限

- sd.cpp 输出的 PNG 是 RGBA 四通道，但**模型侧的 alpha 不可依赖**：绝大多数情况下 alpha 全 255，只有个别 seed（如 8 步 + LoRA、seed 901）会吐真透明。透明底必须由工程侧后处理生成，见第十三部分。
- 白色/浅色主体在白底上对比度天然偏低，抠图需要带阈值容差；深色主体效果更好。

## 十一、如要实装（未执行，待确认）

可加一个 `qwen-image-2.1-8step-koutu` 条目，仅换 diffusion 不变、通过 LoRA 目录挂载：

- 需要后端支持在 config 里声明 `loras` 并在 prompt 前拼接 `<lora:...:1.0>`（现有多 LoRA 机制已有先例）
- 参考参数：steps 8、cfg 1.0、flow_shift 3，实测 13.4s

---

# 十二、可清理的中间物

| 路径 | 体积 | 说明 |
| --- | --- | --- |
| `merge_tmp\qwen_dit\` | 14.23GB | base DiT 分片（复现 8 步合并用） |
| `merge_tmp\qwen_dit_turbo\` | 14.23GB | turbo DiT 分片（3 步已弃用，可直接删） |
| `merge_tmp\qwen_2.1_8step_merged.safetensors` | 14.23GB | 8 步合并中间产物 |
| `merge_tmp\qwen_turbo_3step_merged.safetensors` | 14.23GB | 3 步合并中间产物（已弃用，可直接删） |
| `models\image\qwen-image2.1-turbo\loras\Turbo-T2I-3steps.safetensors` | 682MB | 3 步 LoRA（已弃用） |
| `.venv_merge\` | — | 合并专用独立环境 |

删除不影响已实装的 `qwen-image-2.1-8step-Q8_0.gguf` 与抠图 LoRA。建议保留 `qwen_dit` + `T2I-8steps.safetensors` 以支持再次调参合并。

## 测试图

`outputs\_qwen_lora\`：`base20.png`、`turbo8.png`、`merged8.png`、`sigA.png`（3 步最优 sigma）、`zh3.png`、`zh8.png`、`koutu_lora.png`、`koutu_base.png`、`koutu8_1~3.png`、`koutu8_scene.png`、`direct8.png`、`direct_lora.png`。


---

---

> 抠图模式的实装记录已独立成篇：docs/66-抠图模式与koutu-LoRA实装.md。
