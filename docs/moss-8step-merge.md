# MOSS-Image-SFT 8 步加速落地（LoRA 离线合并进 GGUF）

日期：2026-12-25 · sd-cli commit `ea209db` · RTX 3080 20G

## 结论

sd.cpp 不能直接挂 DiffSynth 的 MOSS 加速 LoRA（`0 / 524`），但把 LoRA **离线合并进 DiT 权重**后完全可用：

- 合并产物 `models/image/MOSS-Image-SFT-8step-Q8_0.gguf`（5.63GB，Q8_0）
- 8 步 / CFG 1.0 出图 **13.3–14.5 秒**，画质与原生 50 步肉眼无差
- 中文文字渲染正常（「秋日暖阳」书法标题一次成功）
- 已作为 `moss-image-sft-8step` 接入 `config.yaml` 和前端模型列表

## 与原生对比（1024×1024，同 prompt 同 seed）

| 配置 | 步数 | 耗时 | 画质 |
| --- | --- | --- | --- |
| 原生 SFT | 50 | 107.5s | 完整 |
| 原生 SFT | 25 | 56.4s | 与 50 步无差 |
| 原生 SFT | 8 | 13.5s | 糊 |
| **8step 合并版** | 8 | **13.3–14.5s** | 完整，中文正常 |

## 完整复现流程

1. 新建独立环境（不碰项目 `.venv`）：

```powershell
& "D:\Program Files\Python\Python312\python.exe" -m venv .venv_merge
.\.venv_merge\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.\.venv_merge\Scripts\python.exe -m pip install safetensors numpy
```

2. 下载 DiT 分片（`openmoss/MOSS-Image-SFT` 的 `transformer/*`，共 10.16GB）到 `merge_tmp/moss_dit/`。

3. 合并 LoRA：

```powershell
.\.venv_merge\Scripts\python.exe tools\merge_lora_into_dit.py `
  --dit-dir merge_tmp\moss_dit `
  --lora models\image\moss-image-sft\loras\model-8steps-dmd2.safetensors `
  --output merge_tmp\moss_sft_dmd2_merged.safetensors --scale 1.0
```

输出：252 / 252 个模块全部命中，缺失 0，单文件 10.16GB。

4. 转 Q8 GGUF：

```powershell
.\cli\sd_cpp\bin\sd-cli.exe -M convert `
  --diffusion-model merge_tmp\moss_sft_dmd2_merged.safetensors `
  -o models\image\moss-image\MOSS-Image-SFT-8step-Q8_0.gguf --type q8_0
```

463 个张量，44 秒完成，输出 5.63GB。

5. 推理（项目里已配好，等价命令行）：

```powershell
.\cli\sd_cpp\bin\sd-cli.exe -M img_gen `
  --diffusion-model models\image\moss-image\MOSS-Image-SFT-8step-Q8_0.gguf `
  --llm models\image\moss-image\Qwen3.5-9B-Q8_0.gguf `
  --vae models\image\moss-image\vae\diffusion_pytorch_model.safetensors `
  --tokenizer models\image\moss-image\tokenizer\tokenizer.json `
  --prompt-file <utf8_prompt.txt> --steps 8 --cfg-scale 1.0 -W 1024 -H 1024
```

显存占用 13.5GB（TE 8.0 + DiT 5.4 + VAE 0.1），20G 卡无压力。

## 取舍点

- 合并用的是 DMD2 版 LoRA（2048 训练，细节更好）。OPD 版 `model-8steps.safetensors` 已下载但未合并，需要时同法再跑一次即可。
- `--scale 1.0` 是按 PEFT 默认 alpha=rank 取的；若觉得风格偏离原模型，可试 0.8 / 1.2 再合并。
- 保留原始 50 步模型 `moss-image-sft` 不动，新模型是独立条目，随时可回退。

## 可安全舍弃的中间物

| 路径 | 体积 | 说明 |
| --- | --- | --- |
| `.venv_merge/` | ~400MB | 独立环境，做完即可删 |
| `merge_tmp/moss_dit/` | 10.2GB | 原始 DiT 分片 |
| `merge_tmp/moss_sft_dmd2_merged.safetensors` | 10.2GB | 合并后的 bf16 权重 |

保留 `models/image/moss-image/MOSS-Image-SFT-8step-Q8_0.gguf` 就能长期使用。
