# Gemma4 本地模型冒烟测试（llama.cpp b12387 / CUDA 12.4）

测试时间：2026-12-17
硬件：RTX 3080 20GB（驱动 610.88），Windows
结论：**文本、图片、音频、视频（抽帧+音轨）全部测试通过，服务可正常启动。**

---

## 1. 被测文件

| 文件 | 大小 | 说明 |
|---|---|---|
| `models\llm\gemma-4\gemma4-opus48-Q4_K_M.gguf` | 7.38 GB | 主模型，架构 `gemma4`（12B，Q4_K_M），**仅文本权重**，启动日志为 `modalities : text` |
| `models\llm\gemma-4\mtp\MTP\gemma-4-12B-it-MTP-Q8_0.gguf` | 0.47 GB | MTP 投机解码草稿模型，架构 `gemma4-assistant`（`--spec-type draft-mtp`） |
| `models\llm\gemma-4\mmproj-gemma-4-12B-it-Q8_0.gguf` | 0.15 GB | **本次补下载的多模态投影器**，含视觉（`gemma4uv`）+ 音频（`gemma4ua`）编码器，投影维度 3840 |

> 原始下载目录里只有主模型和 MTP，**没有多模态投影器**。图片/音频/视频必须额外加载 mmproj。
> 投影器来源（hf-mirror 镜像）：
> `https://hf-mirror.com/ggml-org/gemma-4-12B-it-GGUF/resolve/main/mmproj-gemma-4-12B-it-Q8_0.gguf`

---

## 2. 实测结果

### 2.1 一键脚本 `Invoke-Gemma4SmokeTests.ps1`

```
cli-text      PASS  exit=0，回答 "The capital of China is Beijing."（Prompt 206 t/s，生成 65.6 t/s）
server-health PASS  http://127.0.0.1:18080/health -> {"status":"ok"}
chat-text     PASS  The capital of China is Beijing.
image         PASS  7529   （正确识别图中验证码、红蓝形状）
audio         PASS  7529   （正确听出 SAPI 合成语音 seven five two nine）
video         PASS  CODE: 7529 gemma4 smoke test（ffmpeg 抽帧 + 音轨一起送入）
```

### 2.2 直接用 `llama-mtmd-cli`（`Invoke-Gemma4MtmdCli.ps1`）

```
image PASS (exit=0)  -> 7529
audio PASS (exit=0)  -> 7529
video PASS (exit=0)  -> The code is 7529.
```

说明：llama.cpp 原生 `--video` 路径在本版本主要是**抽帧视觉理解，不会把视频音轨送入音频编码器**
（模型日志里会说 "no audio"）。因此主脚本的视频用例采用「ffmpeg 抽 4 帧 + 抽取音轨」通过
chat 接口一次送入，覆盖画面和声音；`Invoke-Gemma4MtmdCli.ps1 -Modalities video` 则验证原生抽帧路径。

### 2.3 MTP（可选，实验性）

加 `--spec-type draft-mtp --spec-draft-model <MTP.gguf>` 可正常加载并生成，短测生成速率约
122 t/s（未做系统 benchmark）。首次显存 fit 阶段可能打印
`Gemma4Assistant requires ctx_other to be set (this warning is normal during memory fitting)`，
属官方提示的 fit 过程警告，随后可正常运行。

---

## 3. 脚本清单

所有脚本在 Windows PowerShell 5.1+ 下可直接运行，路径均可用参数覆盖。

| 脚本 | 作用 |
|---|---|
| `New-Gemma4TestAssets.ps1` | 生成确定性测试素材：`assets\code-image.png`、`code-audio.wav`（Windows SAPI 离线合成）、`code-video.mp4`（ffmpeg 合成） |
| `Start-Gemma4Server.ps1` | 启动 OpenAI 兼容 `llama-server`，默认挂载 mmproj、全层 GPU、FA、ubatch 2048；`-EnableMtp` 开启投机解码 |
| `Invoke-Gemma4SmokeTests.ps1` | **主测试脚本**：CLI 文本 → 服务健康检查 → 文本/图片/音频/视频问答，按验证码 `7529` 自动判 PASS/FAIL，输出汇总 CSV 与日志，结束自动清理服务进程 |
| `Invoke-Gemma4MtmdCli.ps1` | 不启动服务，直接用 `llama-mtmd-cli` 分别测 image/audio/video，保留完整日志 |

### 常用命令

```powershell
cd E:\my_projects\agci-studio\tests\gemma4-smoke

# 1) 生成测试素材（首次）
.\New-Gemma4TestAssets.ps1

# 2) 一键全量冒烟（自己起服务、自己关）
.\Invoke-Gemma4SmokeTests.ps1

# 复用已启动的服务
.\Invoke-Gemma4SmokeTests.ps1 -ServerUrl http://127.0.0.1:18080

# 只测多模态 CLI
.\Invoke-Gemma4MtmdCli.ps1

# 只起服务（供 AGCI-Studio / 浏览器 / curl 对接）
.\Start-Gemma4Server.ps1
# 可选：开启 MTP
.\Start-Gemma4Server.ps1 -EnableMtp -Port 18080
```

退出码：全部 PASS 为 `0`，存在 FAIL 为 `1`，可直接接入 CI 或启动器判断。

---

## 4. 关键参数与踩坑记录

1. **必须有 mmproj**：主 GGUF 不含视觉/音频编码器；缺 `--mmproj` 时 `modalities` 只有 text。
2. **mtmd-cli 必须加 `--jinja`**：本版本内置的 Gemma4 C++ 专用模板会在
   `Using specialized template: Gemma4` 之后直接崩溃（退出码 `0xC0000409`）；
   使用模型自带 Jinja chat template 正常。
3. **`-b/-ub` 调到 2048**：默认 ubatch=512 会把图片 token 上限截断到 512 并可能导致中止；
   脚本统一使用 `-b 2048 -ub 2048`。
4. **`llama-cli` 与 `llama-mtmd-cli` 参数差异**：
   - `llama-cli` 用 `-st`（single-turn）跑完即退；
   - `llama-mtmd-cli` **不支持** `-st`，给 `-p` 后单次生成即退出。
5. **服务端多模态消息格式**：
   - 图片：`{ "type": "image_url", "image_url": { "url": "data:image/png;base64,..." } }`
   - 音频：`{ "type": "input_audio", "input_audio": { "data": "<base64>", "format": "wav" } }`
   - 本版本 server **没有** `video_url` 字段，视频走抽帧/抽音轨或 mtmd-cli。
6. **ffmpeg**：视频用例依赖 `ffmpeg.exe` + `ffprobe.exe`，当前使用
   `F:\2023\...\ffmpeg-6.0-full_build\bin`；换机器请传 `-FfmpegDir`，找不到时视频用例记 FAIL/SKIP，不影响其他测试。
7. **素材判分**：默认期望验证码 `7529`（`-ExpectedCode` 可改；置空则只校验非空回答）。
8. 日志与汇总输出在 `logs\`（每次运行带时间戳，含 `summary-*.csv`）。

---

## 5. 手动验证 API 示例

服务启动后（`Start-Gemma4Server.ps1`）：

```powershell
$img = [Convert]::ToBase64String([IO.File]::ReadAllBytes("$PWD\assets\code-image.png"))
$body = @{
  messages = @(@{
    role = 'user'
    content = @(
      @{ type = 'text'; text = '图里的验证码是多少？' },
      @{ type = 'image_url'; image_url = @{ url = "data:image/png;base64,$img" } }
    )
  })
  temperature = 0; max_tokens = 128
} | ConvertTo-Json -Depth 10

Invoke-RestMethod http://127.0.0.1:18080/v1/chat/completions -Method Post `
  -ContentType 'application/json; charset=utf-8' -Body $body
```

---

## 6. 备注

- 模型为社区合并版 `Gemma4 Opus48 Merged Fp16` 的 Q4 量化，chat template 与官方
  `ggml-org/gemma-4-12B-it-GGUF` 的 mmproj 兼容（投影维度一致，实测通过）。
- 若更换为官方其他量化，只需用 `-ModelFile` / `-ModelDir` / `-MmprojFile` 指向新文件。
