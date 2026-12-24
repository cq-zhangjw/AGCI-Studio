# 65 · CosyVoice3 CLI 验证（cosyvoice.cpp）

## 1. 结论

`cosyvoice.cpp` 的 `cosyvoice-cli` 在本机（i9-13900 + RTX 3080 20G，Windows）**可用**：前端 ONNX 编码、zero-shot 零样本克隆、instruct 指令控制、长文本自动分句、`--speed` 全部跑通，输出音频指标干净（`jump%=0.00`、无削波、无日志残留）。

后端选择结论：**用 Vulkan0，不要用预编译 GGML 的 CUDA**。

| 后端 | 4 类测试结果 | 耗时（同 33 字文本） | 结论 |
| --- | --- | --- | --- |
| CPU | 全部正常 | 39.18 s | 可用，慢 |
| **Vulkan0** | 全部正常 | 首次 15.90 s / 暖缓存 **2.35 s** | **推荐** |
| CUDA（预编译 GGML） | 音频损坏：4.04 s、`rms=223`、无有效语音段 | 1.69 s | 弃用，见 §5 |

## 2. 部署位置（遵循 docs/60 的归置规则）

| 类别 | 位置 | 说明 |
| --- | --- | --- |
| CLI 与依赖 DLL | `cli/cosyvoice-cpp/bin/` | release v0.2.1 `miniaudio-no_icu` 变体 + llama.cpp b12387 的 Vulkan GGML |
| 仓库源码 | `cli/cosyvoice-cpp/`（`bin/` 之外） | `git clone` 的完整源码，仅作参考与文档来源 |
| GGUF 权重 | `models/audio/cosyvoice3-0.5b/CosyVoice3-2512-Q8_0.gguf` | ModelScope `Lourdle/Fun-CosyVoice3-0.5B-2512-GGUF`，900 MB |
| 前端 ONNX | `models/audio/cosyvoice3-0.5b/frontend/{speech_tokenizer_v3.onnx, campplus.onnx}` | 官方 `FunAudioLLM/Fun-CosyVoice3-0.5B-2512`，925 MB + 27 MB |
| 路径登记 | `config.yaml` → `audio.cosyvoice` | 与 `audio.tts` 同级；**只登记，未接入业务代码** |
| 部署取舍 | `cli/cosyvoice-cpp/bin/BUILD_INFO.md` | 来源版本、后端取舍原因、命令行示例 |
| 验证产物 | `outputs/20261224_135751/` | 8 个 wav + 每步日志 + `prompt_speech.gguf` |

## 3. 验证矩阵与实测数据

参考音色取自项目已有配音产物 `outputs/20261221_230148/seg_0001.wav`（16.9 s，24 kHz 单声道），参考文本取自该批 `timeline.json`。

| # | 测试项 | 命令要点 | 结果 |
| --- | --- | --- | --- |
| 1 | 后端自检 | `--list-backends` | Vulkan0（RTX 3080）+ CPU（i9-13900）均加载成功 |
| 2 | 前端 ONNX 编码 | `--frontend-only` + `--prompt-speech-output` | 2.5 s，产出 `prompt_speech.gguf` 272,960 B |
| 3 | zero-shot（CPU） | `--prompt-speech ... --text 33 字` | 39.18 s → 10.96 s 音频，`peak=5277 rms=1002 jump%=0.00` |
| 4 | zero-shot（Vulkan 首次） | 同上 + `--backend Vulkan0` | 15.90 s → 10.08 s，`peak=6303 rms=1065` |
| 5 | zero-shot（Vulkan 暖缓存） | 同参数复跑 | **2.35 s**（首跑含 Vulkan shader 编译） |
| 6 | instruct 指令模式 | `--mode instruct --instruction "轻快活泼带笑意"` | 2.26 s → 5.16 s，`peak=7734 rms=1431` |
| 7 | 长文本自动分句 | 230 字含 5 句 | 8.12 s → 44.60 s 音频，`voice=43.30 s`，无截断 |
| 8 | `--speed 1.2` | 同 33 字 | 8.38 s（默认 10.08 s，缩短 17%），符合预期 |
| 9 | CUDA（预编译 GGML） | `--cuda` | **失败**：4.04 s / `rms=223` / 无有效语音段 |
| 10 | 前端复用 | 后续合成直接 `--prompt-speech` | 正常，跳过 ONNX（端到端 2.35 s 含此路径） |
| 11 | 默认后端（不传 `--backend`） | auto | 自动选 `Vulkan0`，1.91 s → 4.92 s 音频，`peak=5335 rms=984` |

三份可对比产物的指标（`tools/audio_probe.py` 输出）：

```
cosy_zero_shot.wav       10.96s voice=9.60s [1.10-10.70] peak=5277 rms=1002 jump%=0.00 bits=32   # CPU
cosy_zero_shot_vk.wav    10.08s voice=8.80s [1.10- 9.90] peak=6303 rms=1065 jump%=0.00 bits=32   # Vulkan
cosy_zero_shot_cuda.wav   4.04s voice=0.00s [0.00- 0.00]  peak=2260 rms= 223 jump%=0.00 bits=32   # CUDA：坏
```

CPU 与 Vulkan 时长相差 0.88 s（8%），属于不同采样实现引起的语速自然抖动，不是截断；两者 `rms`/`peak` 同级。

## 4. 两个必须知道的坑

### 4.1 `no_icu` 变体

标准 Windows 包里 `cosyvoice.dll` 链接 `icuin79.dll` / `icuuc79.dll`。本机没有 ICU 79，启动直接 `STATUS_DLL_NOT_FOUND`（0xC0000135）。改用 `miniaudio-no_icu` 包后正常，代价是日志里 `text_normalization: unavailable`（数字/符号归一化关闭），中文分句与合成不受影响。

### 4.2 输出格式是 float32

CLI 写的 wav 是 `wFormatTag=3`（IEEE float32），Python `wave` 模块直接报 `unknown format: 3`。`tools/audio_probe.py` 已扩展为同时支持 PCM16 与 float32（float 统一映射到 ±32767 量程后再算指标）。若以后接入业务代码，需在落盘时转成项目统一的 16 bit PCM。

## 5. CUDA 后端为什么不能用

仓库 README 明确写了 issue #15：预编译 GGML 的 CUDA 后端生成音频有噪音，需自行源码编译 GGML。本机实测复现：同文本同 seed，CUDA 产物 4.04 s、`rms=223`（正常值约 1000），能量整体塌陷，听感即失真。

处理：`bin/` 下已移除 `ggml-cuda.dll` / `cublas64_12.dll` / `cublasLt64_12.dll` / `cudart64_12.dll`，只保留 Vulkan + CPU 两套。实测不传 `--backend` 时 auto 正确选到 `Vulkan0`（日志 `device : Vulkan0 (NVIDIA GeForce RTX 3080)`），不会误选到坏后端。

若确实需要 CUDA：从源码编译 GGML（`-DGGML_CUDA=ON`）后替换 `ggml*.dll`，不要复用 llama.cpp 预编译包里的 CUDA 模块。

## 6. 与现有 Qwen3-TTS 链路的差异

| 维度 | 现有 `qwentts.cpp` | `cosyvoice.cpp` |
| --- | --- | --- |
| 音色来源 | 9 个内置 preset / 文本描述设计 / 参考音频克隆 | 参考音频零样本克隆（`--prompt-audio` + `--prompt-text`）或预编码 `--prompt-speech` |
| 指令控制 | 无 | `instruct` 模式支持自然语言指令（情绪、语速、风格） |
| 流式 | `--stream-by-line` 逐行输出 | 回调式流式（server / interactive） |
| 批量效率 | 一次进程多段 | `prompt_speech` 可复用，单次加载后合成多段需 `--interactive` 或逐次调用 |
| 输出 | 24 kHz 16 bit PCM | 24 kHz float32 |

结论：适合做“指定音色的配音”，与现有 preset/design 模式互补；若要进项目，需补 float32→PCM16 转码与 `--interactive` 批量复用。

## 7. 复现命令

```powershell
# 1. 后端自检
cd cli\cosyvoice-cpp\bin
.\cosyvoice-cli.exe --list-backends

# 2. 前端编码（一次）
.\cosyvoice-cli.exe --frontend-only `
  --speech-tokenizer ..\..\..\models\audio\cosyvoice3-0.5b\frontend\speech_tokenizer_v3.onnx `
  --campplus ..\..\..\models\audio\cosyvoice3-0.5b\frontend\campplus.onnx `
  --prompt-audio ..\..\outputs\20261221_230148\seg_0001.wav `
  --prompt-text "大奉京兆府，监牢。许七安幽幽醒来，嗅到了空气中潮湿的腐臭味，令人轻微的不适，胃酸翻涌。这扑面而来的臭味是怎么回事，" `
  --prompt-speech-output E:\my_projects\agci-studio\outputs\20261224_135751\prompt_speech.gguf

# 3. 合成（Vulkan）
.\cosyvoice-cli.exe --model ..\..\..\models\audio\cosyvoice3-0.5b\CosyVoice3-2512-Q8_0.gguf `
  --prompt-speech E:\my_projects\agci-studio\outputs\20261224_135751\prompt_speech.gguf `
  --text "夜色压在海面上，风把渔火吹得一晃一晃。老陈，今天的船怎么这么晚才靠岸？" `
  --output E:\my_projects\agci-studio\outputs\20261224_135751\cosy_vk.wav `
  --backend Vulkan0 --seed 1234

# 4. 体检
.\.venv\Scripts\python.exe tools\audio_probe.py outputs\20261224_135751
```

## 8. 待办（若要接入业务代码）

1. float32 → 16 bit PCM 转码，与 `novel_service` 的 wav 落盘规则对齐。
2. `--interactive` 常驻进程 + 复用 `prompt_speech`，避免每段都重载 900 MB 模型（当前每段都是冷启动，2.35 s 里有约 1.5 s 是加载）。
3. 音色库化管理（catalog 音色 ↔ 参考音频 / prompt_speech 映射），参考 `voice_service` 的既有做法。
