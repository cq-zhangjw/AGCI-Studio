# 60 · CLI 与模型目录归置

## 1. 背景与目标

此前部分 CLI 引擎与模型权重散落在项目外的绝对路径（`E:/h3-...`、`D:/Program Files/...`、`E:/ninfer-...`、`E:/my_projects/local-acp-agent/...`），打包迁移时容易断链。本次归置把两类资源统一收编到项目内：

- **CLI 可执行文件与运行依赖 DLL** → 根目录 `cli/`
- **模型权重与 ncnn 模型文件** → 根目录 `models/`
- 路径口径统一写在 `config.yaml`；`utils/paths.py` 内置默认值与之保持一致，配置缺失时兜底到新布局。

## 2. 目录布局

```
agci-studio/
├ cli/                              # CLI 引擎（exe + 依赖 dll + 许可证/文档）
│  ├ sd_cpp/bin/                    # sd-cli.exe + ggml/webp/webm/sharpyuv dll
│  ├ qwentts-cpp-win64/             # qwen-tts.exe + ggml/msvcp/vcruntime dll
│  ├ h3/                            # h3-ncnn-vulkan.exe + share/ 许可证
│  ├ realesrgan/                    # realesrgan-ncnn-vulkan.exe + vcomp dll
│  ├ ninfer/engine/                 # ninfer.exe / ninfer-serve / perplexity + ffmpeg/cuda dll
│  └ llama-b12387-bin-win-cuda-12.4-x64/   # llama.cpp 备用发行版
├ models/                           # 模型权重
│  ├ image/                         # 图像模型组件（diffusion / llm / llm_vision / vae / tokenizer）
│  ├ decide/                        # zero-shot 分类探针（llama.cpp Python 绑定）
│  ├ realesrgan/                    # ncnn 超分模型 .param / .bin（与引擎分离）
│  ├ audio/qwen3-tts/               # TTS 扩散模型 + codec gguf
│  ├ llm/                           # 共通 LLM ninfer .ninfer
│  └ video/h3/                      # H3 视频模型（占位，模型按原始发行版结构放置）
├ config.yaml
└ utils/paths.py
```

## 3. CLI 与模型对照（config.yaml 口径）

| 服务 | CLI（`cli/`） | 模型（`models/`） | 配置段 |
| --- | --- | --- | --- |
| 图像 · sd.cpp | `cli/sd_cpp/bin/sd-cli.exe` | `models/image/` | `image.sd-cli` |
| 视频 · H3 | `cli/h3/h3-ncnn-vulkan.exe` | `models/video/h3/` | `video.h3` |
| 音频 · TTS | `cli/qwentts-cpp-win64/qwen-tts.exe`（工作目录同此） | `models/audio/qwen3-tts/` | `audio.tts` |
| 超分 · Real-ESRGAN | `cli/realesrgan/realesrgan-ncnn-vulkan.exe` | `models/realesrgan/` | `upscale.realesrgan` |
| 共通 LLM · ninfer | `cli/ninfer/engine/ninfer.exe` | `models/llm/*.ninfer` | `llm.ninfer` |
| 分类探针 · decide | 进程内 `llama_cpp` 绑定（无外部 exe） | `models/decide/...` | `decide` |

## 4. 路径解析规则（utils/paths.py）

- `exe` / `model_dir`：绝对路径原样使用；相对路径相对项目根解析。
- `model_config` 内的组件路径：相对所属 CLI 的 `model_dir` 解析。
- ninfer 模型文件：绝对路径原样使用；相对路径相对项目根解析（不再拼到引擎目录）。
- realesrgan 引擎与模型分离后，命令行显式追加 `-m <model_dir>` 指定模型目录；Linux 分支二进制回退到 `cli/realesrgan/`。

## 5. 部署放置清单

- `cli/`：随发布包或在目标机准备环境时一并放置；每个 CLI 目录内需保留 exe 与其同目录依赖 DLL。
- `models/`：权重体积较大，默认不随代码仓库分发；按上表目录结构补齐。
- H3 视频模型体积数十 GB，仅提供占位目录 `models/video/h3/`，放置要求见该目录 `README.md`。
- 模型缺失时，对应任务在启动阶段报“模型目录不存在 / 组件缺失”，补齐后重启后端即可，无需改代码。

## 6. 与打包发布的关系

当前 `tools/package-release.ps1` 仅打包后端产物、前端 `dist/`、`config.yaml` 与 `config/`；`cli/` 与 `models/` 默认不进入发布包（模型后续按需补充）。发布到目标机时，需把 `cli/`、`models/` 按本目录布局放到发布包根目录，与 `config.yaml` 中的相对路径对齐。
