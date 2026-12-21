
# MODEL_CONFIG —— sd-cli 图像模型下载与自测命令

## 配置约定

- 配置入口：`config.yaml` → `image.sd-cli`；`model_dir: models/image`，下列命令中的组件路径均相对该目录书写。
- CLI 引擎：`cli/sd_cpp/bin/sd-cli.exe`。
- 封装层参数与 `sd-cli.exe --help` 等价：尺寸 `-W/--width`、`-H/--height`，种子 `--seed/-s`，引导 `--cfg-scale`，采样 `--sampling-method`，flow `--flow-shift`，sigmas `--sigmas`，视觉塔 `--llm_vision`，tokenizer `--tokenizer`。

## 已集成模型

| 模型 ID | 展示名 | 模式 | 说明 |
| --- | --- | --- | --- |
| `qwen-image-2.1` | Qwen-Image-2.1 | 文生图 / 编辑 / 融合 | 标准版 |
| `qwen-image-2.1-turbo` | Qwen-Image-2.1 Turbo | 文生图 | 蒸馏，8 步 / CFG 1.0 |
| `flux-2-klein-9b` | FLUX.2 Klein 9B | 文生图 / 参考图编辑 | 蒸馏，4 步 / CFG 1.0 |
| `flux-3-klein` | FLUX.3 Klein | 文生图 / 参考图编辑 | 16 步 / CFG 1.0，编辑需 mmproj |
| `moss-image-base` | MOSS-Image Base | 仅文生图 | 需独立 tokenizer |
| `moss-image-sft` | MOSS-Image SFT | 仅文生图 | 需独立 tokenizer |
| `z-image` | Z-Image | 仅文生图 | 25 步 / CFG 3.5 |
| `z-image-turbo` | Z-Image Turbo | 仅文生图 | 蒸馏，8 步 / CFG 1.0 |
| `longcat-image` | LongCat-Image | 文生图 | 28 步 / CFG 5.0，中文排版 / 文字渲染强；含视觉塔 mmproj |
| `longcat-image-edit` | LongCat-Image-Edit | 参考图指令编辑 | 28 步 / CFG 4.5；独立扩散权重，复用 T2I 的 LLM / 视觉塔 / VAE |

> 下方各节为原始 CLI 自测命令；模型权重下载方式由使用者后续补充，不随仓库分发。

---

# 1. qwen-image2.1/qwen-image-trubo 2.1

## model download

```
modelscope download unsloth/Qwen-Image-2.1-GGUF qwen-image-2.1-F16.gguf --local_dir qwen-image2.1/
modelscope download unsloth/Qwen3-VL-8B-Instruct-GGUF Qwen3-VL-8B-Instruct-UD-Q6_K_XL.gguf --local_dir qwen-image2.1/llm/
modelscope download unsloth/Qwen3-VL-8B-Instruct-GGUF mmproj-BF16.gguf --local_dir qwen-image2.1/llm_vision/
modelscope download Comfy-Org/Qwen-Image-2.1 vae/qwen_image_2.1_vae_bf16.safetensors --local_dir qwen-image2.1/vae/

# UC
hf download basileleuwa/Qwen-Image-2.1-Uncensored-GGUF qwen-image-2.1-UC-Q8_0.gguf --local-dir qwen-image2.1/
hf download mradermacher/Qwen3-VL-8B-Instruct-abliterated-GGUF Qwen3-VL-8B-Instruct-abliterated.Q6_K.gguf  --local-dir qwen-image2.1/llm/ 
hf download mradermacher/Qwen3-VL-8B-Instruct-abliterated-GGUF Qwen3-VL-8B-Instruct-abliterated.mmproj-Q8_0.gguf --local-dir qwen-image2.1/llm_vision/
```

## test by cli
```
sd-cli --diffusion-model qwen-image2.1/qwen_image_2.1-Q8_0.gguf --llm qwen-image2.1/llm/Qwen3VL-8B-Instruct-Q4_K_M.gguf --llm_vision qwen-image2.1/llm-vision/mmproj-Qwen3VL-8B-Instruct-F16.gguf --vae qwen-image2.1/vae/qwen_image_2.1_vae_bf16.safetensors -p "a cartoon sloth mascot waving, flat vector illustration, bright colours" -H 1024 -W 1024 --steps 20 --cfg-scale 2.5 --sampling-method euler --diffusion-fa -o qwen_image2.1.png

sd-cli --diffusion-model qwen-image2.1/qwen-image-2.1-turbo-Q8_0.gguf --llm qwen-image2.1/llm/Qwen3VL-8B-Instruct-Q4_K_M.gguf --llm_vision qwen-image2.1/llm-vision/mmproj-Qwen3VL-8B-Instruct-F16.gguf --vae qwen-image2.1/vae/qwen_image_2.1_vae_bf16.safetensors -p "a red fox on a mossy rock in the morning mist" -H 1024 -W 1024 --steps 8 --cfg-scale 1.0 --sampling-method euler --flow-shift 3.0 --sigmas 1.0,0.978453,0.95418,0.926626,0.89508,0.845148,0.704534,0.414568,0.0 --seed 0 -o qwen_image-trubo-2.1.png
```


# 2. Flux2-9b-klien

## model download


## test by cli
```
sd-cli --diffusion-model flux-2/flux-2-klein-9b-Q8_0.gguf --llm flux-2/llm/Qwen3-8B-Q4_K_M.gguf --vae flux-2/vae/flux2-vae.safetensors -p "a red fox on a mossy rock in the morning mist" -H 1024 -W 1024 --steps 4 --cfg-scale 1.0 --sampling-method euler --seed 0 -o flux2-kelin-9b.png
```


# 3. moss-image-base/moss-image-SFT

## model download

```
modelscope download unsloth/MOSS-Image-Base-GGUF MOSS-Image-Base-Q8_0.gguf MOSS-Image-Base-UD-Q6_K_XL.gguf --local_dir models/gguf/moss-image/
hf download unsloth/MOSS-Image-SFT-GGUF MOSS-Image-SFT-Q8_0.gguf --local-dir models/gguf/moss-image/
hf download unsloth/MOSS-Image-Base-FP8 vae/diffusion_pytorch_model.safetensors tokenizer/tokenizer.json --local-dir models/gguf/moss-image/

hf download unsloth/Qwen3.5-9B-GGUF Qwen3.5-9B-Q8_0.gguf --local-dir models/gguf/moss-image/
```

## test by cli

```
# test MOSS-Image-Base
sd-cli --diffusion-model moss-image/MOSS-Image-Base-Q8_0.gguf --llm moss-image/Qwen3.5-9B-Q8_0.gguf --vae moss-image/vae/diffusion_pytorch_model.safetensors --tokenizer moss-image/tokenizer/tokenizer.json --cfg-scale 3.0 --steps 50 -H 1024 -W 1024 -s 42 -p "a storefront sign that says UNSLOTH in bold clean letters, daytime, sharp focus" -o moss.png

# test MOSS-Image-SFT
sd-cli --diffusion-model moss-image/MOSS-Image-SFT-Q8_0.gguf --llm moss-image/Qwen3.5-9B-Q8_0.gguf --vae moss-image/vae/diffusion_pytorch_model.safetensors --tokenizer moss-image/tokenizer/tokenizer.json --cfg-scale 3.0 --steps 50 -H 1024 -W 1024 -s 42 -p "a storefront sign that says UNSLOTH in bold clean letters, daytime, sharp focus" -o moss-SFT.png
```

## 4. z-image/z-image-trubo


## model download

```
modelscope download unsloth/Z-Image-GGUF z-image-Q8_0.gguf --local_dir z-image/
modelscope download unsloth/Z-Image-Turbo-GGUF z-image-turbo-Q8_0.gguf --local_dir z-image/
modelscope download acevsok/ae.safetensors ae.safetensors --local_dir z-image/vae/
modelscope download Qwen/Qwen3-4B-GGUF Qwen3-4B-Q8_0.gguf --local_dir z-image/llm/
```

## test by cli

```
sd-cli --diffusion-model z-image/z-image-turbo-Q8_0.gguf --llm z-image/llm/Qwen3-4B-Q8_0.gguf --vae z-image/vae/ae.safetensors -p "重庆山城夜景，写实照片" --width 1024 --height 1024 --steps 8 --cfg-scale 1.0 -o z_image_trubo_out.png

sd-cli --diffusion-model z-image/z-image-Q8_0.gguf --llm z-image/llm/Qwen3-4B-Q8_0.gguf --vae z-image/vae/ae.safetensors -p "重庆山城夜景，写实照片" --width 1024 --height 1024 --steps 25 --cfg-scale 3.5 -o z_image_out.png

```


# 4.5 longcat-image

## model download

```
modelscope download vantagewithai/LongCat-Image-GGUF comfy/LongCat-Image-Q5_K_M.gguf --local_dir longcat-image/
modelscope download unsloth/Qwen2.5-VL-7B-Instruct-GGUF Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf --local_dir longcat-image/llm/
modelscope download unsloth/Qwen2.5-VL-7B-Instruct-GGUF mmproj-F16.gguf --local_dir longcat-image/llm_vision/
modelscope download meituan-longcat/LongCat-Image-Dev vae/diffusion_pytorch_model.safetensors --local_dir longcat-image/vae/
```

## test by cli

```
sd-cli --diffusion-model longcat-image/LongCat-Image-Q5_K_M.gguf --llm longcat-image/llm/Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf --llm_vision longcat-image/llm_vision/mmproj-F16.gguf --vae longcat-image/vae/diffusion_pytorch_model.safetensors -p "国潮新春海报：主标题山河锦绣，副标题新春贺岁万象更新" --width 1280 --height 720 --steps 28 --cfg-scale 5.0 -o longcat_design.png
```

# 4.6 longcat-image-edit

## model download

```
# stduhpf bfl_format Q4_K_M（HF 镜像；共用件复用 longcat-image 目录下的 LLM / mmproj / VAE，无需重复下载）
hf-mirror.com/stduhpf/LongCat-Image-Edit-gguf/resolve/main/longcat_edit_bfl_format-Q4_K_M.gguf
```

## test by cli

```
sd-cli --diffusion-model longcat-image-edit-stduhpf/longcat_edit_bfl_format-Q4_K_M.gguf --llm longcat-image/llm/Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf --llm_vision longcat-image/llm_vision/mmproj-F16.gguf --vae longcat-image/vae/diffusion_pytorch_model.safetensors -r <参考图.png> -p "keep the poster composition and colors, change the main title to 龙腾四海" -W 1280 -H 720 --steps 28 --cfg-scale 4.5 --sampling-method euler --flow-shift 3 -o longcat_edit.png
```

# 5. flux3-image-klien

## model download

* ae.safetensors is not same as z-image used.

```
modelscope download unsloth/flux-3-image-klein-GGUF flux-3-image-klein-Q8_0.gguf --local_dir flux-3/
modelscope download unsloth/flux-3-image-klein ae.safetensors --local_dir flux-3/vae/

modelscope download Qwen/Qwen3-VL-4B-Instruct-GGUF Qwen3VL-4B-Instruct-Q8_0.gguf mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf --local_dir flux-3/llm/


```

## Test cli

```
sd-cli --diffusion-model flux-3/flux-3-image-klein-Q8_0.gguf --llm flux-3/llm/Qwen3VL-4B-Instruct-Q8_0.gguf --vae flux-3/vae/ae.safetensors -p "a red fox on a mossy rock in the morning mist" -H 1024 -W 1024 --steps 16 --cfg-scale 1.0 --sampling-method euler --seed 42 -o flux3-image-kelin.png
```


# 6. ernie-image / ernie-image-turbo

> ERNIE-Image 为百度单流 DiT，**纯文生图**（无参考图 / 编辑 / inpaint / outpaint）；宽高须为 16 的倍数。
> 文本编码器为 Ministral-3-3b（须 safetensors，不接受 GGUF 编码器）；VAE 复用本地 FLUX.2 VAE（`flux-2/vae/flux2-vae.safetensors`），无需重复下载。
> 标准版：50 步 / CFG 4.0；Turbo（DMD+RL 蒸馏）：8 步 / CFG 1.0，负向提示不生效。

## model download

```
# 标准版 diffusion（Q8）
modelscope download unsloth/ERNIE-Image-GGUF ernie-image-Q8_0.gguf --local_dir ernie-image/

# 标准版文本编码器（Q8 对应 safetensors；落地后在 llm/text_encoders/ 子目录，需展平到 llm/）
modelscope download Comfy-Org/ERNIE-Image text_encoders/ministral-3-3b.safetensors --local_dir ernie-image/llm/

# Turbo diffusion（Q8）：modelscope 无镜像，经 hf-mirror 兜底下载（仅取 Q8）
HF_ENDPOINT=https://hf-mirror.com hf download unsloth/ERNIE-Image-Turbo-GGUF ernie-image-turbo-Q8_0.gguf --local-dir ernie-image-turbo/
```

## test by cli

```
# 标准版 ERNIE-Image（50 步 / CFG 4.0）
sd-cli --diffusion-model ernie-image/ernie-image-Q8_0.gguf --llm ernie-image/llm/ministral-3-3b.safetensors --vae flux-2/vae/flux2-vae.safetensors -p "a red fox sitting on a mossy rock in the morning mist, realistic photo" -H 1024 -W 1024 --steps 50 --cfg-scale 4.0 --sampling-method euler -o ernie-image.png

# ERNIE-Image Turbo（8 步 / CFG 1.0，复用标准版编码器与 FLUX.2 VAE）
sd-cli --diffusion-model ernie-image-turbo/ernie-image-turbo-Q8_0.gguf --llm ernie-image/llm/ministral-3-3b.safetensors --vae flux-2/vae/flux2-vae.safetensors -p "a red fox sitting on a mossy rock in the morning mist, realistic photo" -H 1024 -W 1024 --steps 8 --cfg-scale 1.0 --sampling-method euler -o ernie-image-turbo.png
```
