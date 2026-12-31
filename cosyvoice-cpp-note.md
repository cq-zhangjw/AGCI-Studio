# cosyvoice.cpp 实测：Windows 上跑 CosyVoice3，先被 ICU 绊住，又被 CUDA 骗了一次

配图在 `docs/blog-images/` 下，发 CSDN 的时候拖进编辑器就行。

前段时间在做小说配音，缺一个能按角色切音色、还能用一句话压语气的本地 TTS。原来那条 Qwen 的链路做通用朗读没问题，轮到给小说里几个人物分配不同音色时就不够用了，于是把 CosyVoice3 捡起来。

官方是 Python + PyTorch。我这台机器上跑着 3080 20G，别的推理服务已经占着一部分显存，实在不想再为它单独养一套 torch 环境，每次出问题先分不清是 CUDA 版本、torch 版本还是驱动在闹。社区里有人把整条链路重写成 C++/GGML，模型转成 GGUF 之后 900 MB，就是 `Lourdle/cosyvoice.cpp`。下面按我实际排查的顺序记，中间有两处差点被我判成模型坏了。

## 动手前先拆包：900 MB 里装了什么

我没有直接照着 README 装，而是先读了 GGUF 的元数据。它把整条流水线的超参都写在文件头里，比翻论文快：

```text
general.architecture          = cosyvoice3-2512
sample_rate                   = 24000
num_hidden_layers             = 24
num_attention_heads           = 14
num_key_value_heads           = 2       # 14 个 Q 头只配 2 组 KV
rope_theta                    = 1e6
token_mel_ratio               = 2       # 1 个 speech token 对应 2 帧 mel
decoder.estimator.heads       = 16
decoder.estimator.depth       = 22      # flow matching DiT 22 层
decoder.estimator.mel_dim     = 80
decoder.inference_cfg_rate    = 0.7
sampling.top_p / top_k        = 0.8 / 25
istft_params.n_fft / hop_len  = 16 / 4
upsample_rates                = [8, 5, 3]
nb_harmonics                  = 8
tokenizer.model.type          = BPE
```

三段串起来就是这 900 MB：

- LLM 段，24 层、14 头、2 组 KV 的 GQA，rope_theta 取到 1e6，从文本 token 自回归出 speech token。名字里的 0.5B 说的就是这一段。
- DiT 段，22 层 16 头的 flow matching 估计器，把 speech token 还原成 80 维 mel。`inference_cfg_rate=0.7` 说明推理时跑了 classifier-free guidance，`token_mel_ratio=2` 定死了 token 和 mel 帧的比例。
- HiFT 段，`n_fft=16 / hop=4` 的 iSTFT 配 `upsample_rates=[8,5,3]`（乘积 120）的神经源滤波器声码器，8 个谐波，最后出 24 kHz 波形。

868 个张量，Q8_0 之后 943,933,536 字节。0.5B 只是 LLM 那一段的规模，DiT 和 HiFT 的参数另算，三段加起来 8 bit 才是这个体积。

## 一个「音色」只有 273 KB

前端还是 ONNX。speaker embedding 走 campplus，speech tokenizer 单独一套，都由 ONNX Runtime 跑，主模型才是 GGUF。这套前端可以在编码完之后存成一个 `prompt_speech.gguf`，我拆了一下，273 KB，4 个张量：

| 张量 | 形状 | 类型 | 装的是什么 |
| --- | --- | --- | --- |
| `feat` | 80 × 844 | f32 | 参考音频的 mel |
| `embedding` | 192 | f32 | campplus 的说话人嵌入 |
| `tokens` | 422 | i32 | speech tokenizer 的离散 token |
| `text` | 171 | i8 | 参考文本的 token id |

也就是说这套实现里的“音色”就是一个 273 KB 的小文件，跟 900 MB 的主模型完全解耦，复制、缓存、丢进目录当音色库都行。真要做角色配音，一个角色配一个文件就够了。

这里有个数字值得记一下：`speech_tokenizer_v3.onnx` 是 969 MB，`campplus.onnx` 27 MB，加起来整整 1 GB，比 GGUF 主模型还大。所以那个复用机制不是想不想用的事。不缓存，每次合成都得先加载 1 GB ONNX 再算两秒多。

## 部署：四样东西，三个地方凑

README 写得很清楚，但第一遍很容易漏，因为东西来自三个不同来源：

| 件 | 从哪来 | 落到哪 |
| --- | --- | --- |
| 可执行文件 | `Lourdle/cosyvoice.cpp` Releases，v0.2.1 | `cosyvoice-cli.exe`、`cosyvoice.dll`、`onnxruntime.dll` |
| GGML 库 | **llama.cpp** 的 release，必须是带 GGML 1.x 的 | `ggml*.dll`、`libomp.dll` |
| 主模型 | ModelScope / HF 上的 `Lourdle/...-GGUF` | `CosyVoice3-2512-Q8_0.gguf` |
| 前端 ONNX | **官方** `FunAudioLLM/Fun-CosyVoice3-0.5B-2512` | `frontend/campplus.onnx`、`frontend/speech_tokenizer_v3.onnx` |

我的布局是两个目录，所有 exe 和 dll 挤在一起，模型单独放：

```text
cosyvoice/
├── bin/                     # exe 和 dll 全放这，GGML 从 exe 所在目录找后端
│   ├── cosyvoice-cli.exe / cosyvoice.dll / onnxruntime.dll
│   ├── ggml.dll / ggml-base.dll / ggml-vulkan.dll / ggml-cpu-*.dll
│   └── libomp.dll / msvcp140.dll / vcruntime140*.dll
└── models/cosyvoice3-0.5b/
    ├── CosyVoice3-2512-Q8_0.gguf
    └── frontend/{campplus.onnx, speech_tokenizer_v3.onnx}
```

v0.2.1 的 Windows x64 有六个变体，`{ffmpeg, miniaudio, no_audio}` 三选一，再乘 `{icu, no_icu}`。我最后用的是 `miniaudio-no_icu`，原因下一节说。

GGML 那一条要盯版本：必须是带 GGML 1.0 的 llama.cpp release。0.x 的库在 Windows 上不至于加载失败，但算子枚举整体挪了位，跑起来不是崩就是出错误音频，比直接缺 DLL 更难查。

## 第一次运行：0xC0000135

`--list-backends` 是它自带的自检命令，打印出来的名字就是 `--backend` 能接受的值。第一次跑，退出码 `-1073741515`：

```text
-1073741515 = 0xC0000135 = STATUS_DLL_NOT_FOUND
```

缺 DLL，但没说缺哪个。Windows 这个报错一向这样。与其一个个试，不如直接读 PE 导入表：

```python
import pefile
pe = pefile.PE(r"bin\cosyvoice.dll")
for entry in pe.DIRECTORY_ENTRY_IMPORT:
    print(entry.dll.decode())
```

除了预料之中的 `ONNXRUNTIME.DLL`、`MSVCP140.dll`、`VCRUNTIME140.dll`，还有两个没见过的：

```text
ICUIN79.DLL
ICUUC79.DLL
```

ICU 79。README 里说 `icu=ON` 变体在 Windows 上已经捆绑了 ICU，但在我这台机器上就是加载不到。这里有个坑：缺 VC++ 运行库时报的也是同一个错，很容易以为是运行库的事。我先把 `msvcp140 / vcruntime140 / vcruntime140_1 / vcomp140` 从另一个部署目录拷过去，再跑，还是 `-1073741515`，才确定问题就在 ICU。

换 `miniaudio-no_icu` 变体，一次过。代价是启动日志里多一行：

```text
text_normalization: unavailable (COSYVOICE_NO_ICU)
```

数字、日期这类文本规范化会退化成照字面读。做中文小说配音，这个损失我认了。为了它在 Windows 上补一套 ICU 79 的 DLL 链，不划算。

## 以为成功了，其实 CUDA 在输出坏音频

GGML 我先用的是 llama.cpp `b12387` 的 CUDA 变体，把一个 `ggml-cuda.dll` 加上 `cublas64_12 / cublasLt64_12 / cudart64_12` 拷进去。`--list-backends` 正常认出 CUDA0 和 RTX 3080，合成也快得反常。

然后听了产物。同一段文本、同一个 seed：

| 后端 | 音频时长 | peak | rms |
| --- | --- | --- | --- |
| CPU | 10.96 s | 5277 | 1002 |
| CUDA（预编译 GGML） | **4.04 s** | 2260 | **223** |

rms 从一千掉到两百出头，整段检测不到有效语音区间，听上去像一段带嘶声的噪音。instruct 模式更夸张，25 个字生成出 23 秒噪音。

我先怀疑是自己参数错了，翻回 README 才发现仓库里写着 Issue #15：预编译 GGML 的 CUDA 后端有这个已知问题，**自己从源码编 GGML 才正常**。作者给的兜底方案很省事——直接用 Vulkan，预编译包就能跑。

于是换成 llama.cpp 的 Vulkan 版，同一个 tag `b12387`，保证 GGML 还是 1.x，把 bin 下那 4 个 CUDA dll 删掉：

| 后端 | 首次耗时 | 音频时长 | peak | rms |
| --- | --- | --- | --- | --- |
| Vulkan0 | 15.90 s（首次含 shader 编译） | 10.08 s | 6303 | 1065 |
| Vulkan0 复跑（暖缓存） | **2.35 s** | 10.08 s | 6303 | 1065 |

指标跟 CPU 一个档次，第二次起耗时是 CPU 的十六分之一。同 seed 同文本，产物逐位一致。

有一点容易误判：CPU 版是 10.96 s，Vulkan 版 10.08 s，差了 0.88 s。这不是截断，是两边采样实现不同带来的语速抖动，`jump%=0.00`，有效语音区间也是完整的。判断有没有截断得看尾部静音和 token 有没有完播，光看总时长会自己吓自己。

## 真正跑起来的几条命令

### 编码一次，之后只读缓存

```powershell
# ① 编参考音色，只有换音色的时候才跑
.\cosyvoice-cli.exe --frontend-only `
  --speech-tokenizer ..\models\cosyvoice3-0.5b\frontend\speech_tokenizer_v3.onnx `
  --campplus ..\models\cosyvoice3-0.5b\frontend\campplus.onnx `
  --prompt-audio ref.wav --prompt-text "<参考音频原文>" `
  --prompt-speech-output voices\speaker-a.gguf

# ② 后续合成直接读它，不碰 ONNX
.\cosyvoice-cli.exe --model ..\models\cosyvoice3-0.5b\CosyVoice3-2512-Q8_0.gguf `
  --prompt-speech voices\speaker-a.gguf `
  --text "夜色压在海面上，风把渔火吹得一晃一晃。" `
  --output out.wav --backend Vulkan0 --seed 1234
```

① 跑了 2.5 s，日志里 `prompt_prepare 2506.61 ms`、`model_load 0.00 ms`，说明这一步纯在前端算，主模型压根没加载。② 的日志变成 `prompt_source: prompt-speech`，`prompt_prepare` 只剩 0.67 ms。

缓存会不会引入偏差，我专门验了一次：让 ONNX 和合成在同一个命令里跑完整端到端，总耗时 4.63 s（ONNX 2.29 s + 合成 1.58 s），产物 `cosy_e2e_vk.wav` 和复用路径的 `cosy_vk_warm.wav` 指标完全一样，10.08 s / 6303 / 1065。可以放心缓存。

### instruct：一句话压语气

```powershell
.\cosyvoice-cli.exe --model <gguf> --prompt-speech voices\speaker-a.gguf `
  --text "欢迎使用 CosyVoice 语音合成引擎，这里是一段带情绪的指令控制测试。" `
  --mode instruct --instruction "用轻快活泼、带笑意的语气说，语速稍微快一点" `
  --output instruct.wav
```

2.26 s 出了 5.16 s 音频，`rms=1431`。同一个音色中性朗读是 1065，高了约三成，情绪确实体现在波形里，不是只有文本层感觉。这块是我选它做小说配音的主要原因：风格靠自然语言写，不用去记一堆 emotion id。它一共三种模式，除 zero-shot 和 instruct 外还有 cross-lingual，跨语种这条我没测。

### 长文本、语速、默认后端

230 字、5 句连着跑，8.12 s 出 44.60 s 音频，日志里 `voice=43.30 s`，没有截断。长文本它内部自己按句切，不用我先切好再拼。

`--speed 1.2` 把同样一句 10.08 s 压到 8.38 s，缩短 17%，耗时没怎么变。

不传 `--backend` 的时候会自动选到 Vulkan0，日志里打 `device : Vulkan0 (NVIDIA GeForce RTX 3080)`，一句短文本 1.91 s 出 4.92 s。

![四个后端实测耗时](docs/blog-images/cosyvoice-01-backends.png)

![各任务合成耗时与音频时长](docs/blog-images/cosyvoice-02-tasks.png)

## 两个不会写在日志里的坑

**输出是 float32 WAV。** cosyvoice-cli 写出来的 wav 标着 `wFormatTag=3`，IEEE float32，Python 标准库 `wave` 一读就抛 `unknown format: 3`。要量 peak/rms 就得自己解析 RIFF 头。我顺手写了个 `audio_probe.py`，同时支持 PCM16 和 float32，遇 float 先把样本归一到 ±32767 量程再算，这样两种格式的指标才放得到一张表里。

**相对路径多一层少一层都报同一个错。** CLI 必须在 `bin/` 里执行，模型路径要从 `bin/` 往外数。我第一次目录比预期多套了一层，少写一个 `..`，得到 `Failed to load model file`，报错不会告诉你哪段路径错了。建议先用 `--list-backends` 确认目录本身没问题，再往里填模型路径，能省点时间。

## 跟我原来那条 TTS 怎么分工

| 维度 | CosyVoice3 | 原来的 Qwen 链路 |
| --- | --- | --- |
| 主模型 | 0.5B 级 LLM + DiT + HiFT，Q8_0 约 900 MB | 看用哪个模型 |
| 前端依赖 | 两段 ONNX 合计 1 GB，可缓存成 273 KB | 相对轻 |
| 强项 | 零样本克隆 + 自然语言指定风格 | 通用朗读、音色设计 |
| 后端 | Vulkan，CPU 兜底 | CPU / GPU |
| 我用它做什么 | 小说配音，按角色分音色 | 日常朗读 |

小说这个场景它确实合适：每个角色一个 273 KB 的音色文件，句子级合成两秒多，不同角色还能各压一种语气。

## 现在的状态

还没接进业务代码，目前只在配置里登记了路径。要真上线还差三件事：float32 转 PCM16 这一层还没做，现在直接塞进播放链路会出问题；批量合成得用 `--interactive` 常驻进程，不然每段都重载 900 MB，那 1.5 s 的加载绕不过去；音色库也还没按目录管起来。

这个移植项目的完整度出乎我预期：OpenAI 兼容的服务端、带 WebUI、有 `quantize` 和 `cosyvoice-imatrix` 两套量化工具、流式和 DiT KV 缓存都做了，坑也老实写在 README 里。CUDA 那条路看着最快，但拿到的是坏音频，Issue #15 就摆在那儿。

参考：

- cosyvoice.cpp：<https://github.com/Lourdle/cosyvoice.cpp>
- GGUF 模型（ModelScope）：<https://modelscope.cn/models/Lourdle/Fun-CosyVoice3-0.5B-2512-GGUF>
- 官方前端权重：<https://modelscope.cn/models/FunAudioLLM/Fun-CosyVoice3-0.5B-2512>
- GGML 库：<https://github.com/ggml-org/llama.cpp/releases>
- Issue #15（CUDA 噪音）：<https://github.com/Lourdle/cosyvoice.cpp/issues/15>
