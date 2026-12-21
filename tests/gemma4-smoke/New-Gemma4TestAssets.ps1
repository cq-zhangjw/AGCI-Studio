<#
.SYNOPSIS
    生成 Gemma4 多模态冒烟测试所需的确定性素材（图片 / 语音 / 视频）。

.DESCRIPTION
    所有素材都围绕同一个"验证码 7529"构造，便于人工判断模型是否真的看懂/听懂：
      - code-image.png : 白底，文字 "CODE: 7529"，蓝色圆形 + 红色矩形
      - code-audio.wav : Windows SAPI 离线合成语音 "the code is seven five two nine"
      - code-video.mp4: ffmpeg 把图片循环 + 语音合成 6 秒 mp4（画面 + 音轨）

.PARAMETER OutputDir
    素材输出目录，默认脚本同级 assets 目录。

.PARAMETER FfmpegDir
    ffmpeg.exe 所在目录；视频合成需要。找不到时自动从 PATH 搜索，仍找不到则跳过视频。
#>
[CmdletBinding()]
param(
    [string]$OutputDir = '',
    [string]$FfmpegDir = 'F:\2023\ZHANGJW\Company Projects\FRDC\tools3\smart-ratial-gpt\ffmpeg-6.0-full_build\bin'
)

$ErrorActionPreference = 'Stop'
if ([string]::IsNullOrWhiteSpace($OutputDir)) {
    $OutputDir = Join-Path $PSScriptRoot 'assets'
}
New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null

# ---------------------------------------------------------------------------
# 1) 图片：用 System.Drawing 画带验证码的 PNG
# ---------------------------------------------------------------------------
$imagePath = Join-Path $OutputDir 'code-image.png'
Add-Type -AssemblyName System.Drawing

$bmp = New-Object System.Drawing.Bitmap(640, 360)
$gfx = [System.Drawing.Graphics]::FromImage($bmp)
$gfx.SmoothingMode     = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
$gfx.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
$gfx.Clear([System.Drawing.Color]::White)

# 蓝色圆 + 红色矩形（测试模型对形状/颜色的描述）
$blueBrush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(40, 90, 220))
$redPen    = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(220, 50, 50), 6)
$gfx.FillEllipse($blueBrush, 40, 220, 90, 90)
$gfx.DrawRectangle($redPen, 500, 40, 100, 70)

# 主文字
$fontBig   = New-Object System.Drawing.Font('Arial', 56, [System.Drawing.FontStyle]::Bold)
$fontSmall = New-Object System.Drawing.Font('Arial', 20)
$black     = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::Black)
$gfx.DrawString('CODE: 7529', $fontBig, $black, 60, 110)
$gfx.DrawString('gemma4 smoke test', $fontSmall, $black, 62, 190)

$bmp.Save($imagePath, [System.Drawing.Imaging.ImageFormat]::Png)
$gfx.Dispose(); $bmp.Dispose()
Write-Host "[OK] image -> $imagePath"

# ---------------------------------------------------------------------------
# 2) 音频：Windows 内置 TTS (SAPI) 合成 WAV，无需联网/额外模型
# ---------------------------------------------------------------------------
$audioPath = Join-Path $OutputDir 'code-audio.wav'
try {
    Add-Type -AssemblyName System.Speech
    $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(
        16000,
        [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
        [System.Speech.AudioFormat.AudioChannel]::Mono)
    $synth.SetOutputToWaveFile($audioPath, $fmt)
    $synth.Rate = 0
    $synth.Speak('The verification code is seven five two nine.')
    $synth.Dispose()
    Write-Host "[OK] audio -> $audioPath"
} catch {
    Write-Warning "音频生成失败（System.Speech 不可用？）：$($_.Exception.Message)"
}

# ---------------------------------------------------------------------------
# 3) 视频：图片循环 + 音频合成 mp4
# ---------------------------------------------------------------------------
$videoPath = Join-Path $OutputDir 'code-video.mp4'
$ffmpeg = Join-Path $FfmpegDir 'ffmpeg.exe'
if (-not (Test-Path $ffmpeg)) {
    $cmd = Get-Command ffmpeg.exe -ErrorAction SilentlyContinue
    if ($cmd) { $ffmpeg = $cmd.Source }
}

if ((Test-Path $imagePath) -and (Test-Path $audioPath) -and (Test-Path $ffmpeg)) {
    & $ffmpeg -y -hide_banner -loglevel error `
        -loop 1 -i $imagePath -i $audioPath `
        -c:v libx264 -t 6 -pix_fmt yuv420p -r 24 `
        -c:a aac -b:a 96k -shortest $videoPath
    if ($LASTEXITCODE -eq 0) {
        Write-Host "[OK] video -> $videoPath"
    } else {
        Write-Warning "ffmpeg 合成视频失败，退出码 $LASTEXITCODE"
    }
} else {
    Write-Warning "跳过视频生成：需要图片、音频以及 ffmpeg.exe（当前 ffmpeg=$ffmpeg）"
}

Get-ChildItem $OutputDir | Select-Object Name, Length | Format-Table -AutoSize
