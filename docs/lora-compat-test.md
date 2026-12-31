# Qwen-Image-2.1 LoRA 在 sd-cli 上的兼容性实测

日期：2026-12-25 · 环境：`cli/sd_cpp/bin/sd-cli.exe`（commit `ea209db`）· RTX 3080 20G / CUDA

## 结论

1. `sd-cli` 的 LoRA 链路对 **Qwen-Image-2.1 原生 LoRA 完全可用**：`--lora-model-dir` 指定目录，prompt 里写 `<lora:文件名:权重>` 即可，日志会打印 `apply lora at runtime` 与 `N / N LoRA tensors have been applied`。
2. 截图里那批 `krea2-Cc-*`（天魔-身材、风情万种、MJ风格滤镜）**不能用在 Qwen-Image-2.1 上**：实测挂载后 `Only (0 / 768) LoRA tensors have been applied`，768 个权重全部 `unused lora tensor`（`txtfusion.*` 是 Krea-2 的文本融合模块，Qwen-Image 架构里不存在），出图等于不加 LoRA。
3. 想用那批 LoRA，只能换成 Krea-2 底座（本机未部署，comfy 版 bf16 约 64GB），性价比低；同等效果用 Qwen-Image-2.1 生态里的风格/人像 LoRA 替代即可。

## 实测矩阵

| LoRA | 底座 | applied | 出图效果 |
| --- | --- | --- | --- |
| `p_q_image_2.1_5_steps_v0.1_comfyui_bf16` (335MB) | Qwen-Image-2.1 | 672/672 | 5 步即可清晰出图；无 LoRA 时 5 步糊成一团 |
| `Qwen-Image-2.1-Hanfu-Style-lora-st5000` (84MB) | Qwen-Image-2.1 | 448/448 | 同 seed 下构图/风格明显变化 |
| `yejing-shaqun-st8000` (168MB) | Qwen-Image-2.1 | 448/448 | 夜景 + 纱裙造型特征生效 |
| `krea2-Cc-TM-GreatFigure` (229MB) | Krea-2 | 0/768 | 完全不生效 |

## 命令模板

```powershell
.\cli\sd_cpp\bin\sd-cli.exe -M img_gen `
  --diffusion-model models\image\qwen-image2.1\qwen_image_2.1-Q8_0.gguf `
  --llm models\image\qwen-image2.1\llm\Qwen3VL-8B-Instruct-Q4_K_M.gguf `
  --llm_vision models\image\qwen-image2.1\llm_vision\mmproj-Qwen3VL-8B-Instruct-F16.gguf `
  --vae models\image\qwen-image2.1\vae\qwen_image_2.1_vae_bf16.safetensors `
  --lora-model-dir models\image\qwen-image2.1\loras `
  --prompt "描述文本 <lora:文件名:1.0>" `
  --steps 20 --cfg-scale 4.0 -W 1024 -H 1024 -s 888 -o outputs\lora.png
```

参数要点：
- `--lora-model-dir` 目录里的文件名即 `<lora:...>` 里引用的名字，**不带扩展名**。
- 默认 `--lora-apply-mode auto`，Q8 量化模型会自动走 `at_runtime`，实测无精度问题（0.26s 应用完成）。
- 蒸馏类 LoRA（5/6/8 step）用于 `qwen_image_2.1-Q8_0.gguf` 基座可显著降步数；没必要再挂到已有 turbo 模型上。

## 现存资产

`models/image/qwen-image2.1/loras/`：
- `p_q_image_2.1_5_steps_v0.1_comfyui_bf16.safetensors`
- `Qwen-Image-2.1-Hanfu-Style-lora-st5000.safetensors`
- `yejing-shaqun-st8000.safetensors`

测试图与日志：`outputs/_lora_test/`

## 待定

- 是否把 `lora` 字段加进 `config.yaml` 的 `image.sd-cli.model_config`，让前端模型选择里能直接挂 LoRA（需要后端把 `<lora:...>` 拼进 prompt 传入 sd-cli）。
