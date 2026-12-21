<#
.SYNOPSIS
    Direct llama-mtmd-cli based image/audio/video test (no server).

.DESCRIPTION
    Verified caveats for b12387 + gemma4:
      * MUST pass --jinja: the built-in specialized Gemma4 C++ template crashes
        after "Using specialized template: Gemma4"; the GGUF Jinja template works.
      * Use -b/-ub 2048: default ubatch 512 caps image tokens and can abort.
      * mtmd-cli does NOT support -st/--single-turn (unlike llama-cli).
      * Video decoding needs ffmpeg.exe + ffprobe.exe (--video-ffmpeg-dir).

    Each modality runs in its own process and the full log is kept under logs\.

.EXAMPLE
    .\Invoke-Gemma4MtmdCli.ps1
    .\Invoke-Gemma4MtmdCli.ps1 -Modalities image,audio
#>
[CmdletBinding()]
param(
    [string]$ModelDir   = 'E:\my_projects\agci-studio\models\llm\gemma-4',
    [string]$LlamaDir   = 'E:\my_projects\agci-studio\cli\llama-b12387-bin-win-cuda-12.4-x64',
    [string]$ModelFile  = 'gemma4-opus48-Q4_K_M.gguf',
    [string]$MmprojFile = 'mmproj-gemma-4-12B-it-Q8_0.gguf',
    [string]$FfmpegDir  = 'F:\2023\ZHANGJW\Company Projects\FRDC\tools3\smart-ratial-gpt\ffmpeg-6.0-full_build\bin',
    [string]$AssetDir   = '',
    [string]$LogDir     = '',
    [string]$ExpectedCode = '7529',
    [ValidateSet('image','audio','video')]
    [string[]]$Modalities = @('image','audio','video'),
    [int]$MaxTokens = 512
)

$ErrorActionPreference = 'Continue'
if (-not $AssetDir) { $AssetDir = Join-Path $PSScriptRoot 'assets' }
if (-not $LogDir)   { $LogDir   = Join-Path $PSScriptRoot 'logs' }
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

$exe       = Join-Path $LlamaDir 'llama-mtmd-cli.exe'
$modelPath = Join-Path $ModelDir $ModelFile
$mmprojPath = Join-Path $ModelDir $MmprojFile
foreach ($p in @($exe, $modelPath, $mmprojPath)) {
    if (-not (Test-Path $p)) { throw "Required file not found: $p" }
}

$common = @(
    '-m', $modelPath,
    '--mmproj', $mmprojPath,
    '-ngl', 'all', '-fa', 'on',
    '-c', '8192', '-b', '2048', '-ub', '2048',
    '-n', $MaxTokens, '--temp', '0',
    '--jinja'
)

$jobs = @{
    image = @{
        file = Join-Path $AssetDir 'code-image.png'
        mediaArgs = @('--image')
        prompt = 'What exact code number is shown in this image? Answer briefly.'
    }
    audio = @{
        file = Join-Path $AssetDir 'code-audio.wav'
        mediaArgs = @('--audio')
        prompt = 'Listen to the audio. What verification code (digits) is spoken? Answer briefly.'
    }
    video = @{
        file = Join-Path $AssetDir 'code-video.mp4'
        mediaArgs = @('--video')
        prompt = 'This is a short video. What code is shown on screen and spoken? Answer briefly.'
        extra = @('--video-ffmpeg-dir', $FfmpegDir, '--video-fps', '1', '--image-max-tokens', '256')
    }
}

$results = @()
foreach ($name in $Modalities) {
    $j = $jobs[$name]
    Write-Host "`n=== mtmd-cli: $name ===" -ForegroundColor Yellow
    if (-not (Test-Path $j.file)) {
        Write-Warning "asset missing: $($j.file) (run New-Gemma4TestAssets.ps1)"
        $results += [pscustomobject]@{ Test = $name; Result = 'SKIP'; Detail = 'asset missing' }
        continue
    }

    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $log = Join-Path $LogDir ("mtmd-{0}-{1}.log" -f $name, $stamp)

    $cliArgs = @($common) + $j.mediaArgs + @($j.file)
    if ($j.extra) { $cliArgs += $j.extra }
    $cliArgs += @('-p', $j.prompt)

    & $exe @cliArgs *>&1 | Out-File -FilePath $log -Encoding utf8
    $code = $LASTEXITCODE
    $text = Get-Content $log -Raw
    $matched = if ($ExpectedCode) { $text -match [regex]::Escape($ExpectedCode) } else { $true }
    $ok = ($code -eq 0) -and $matched

    $results += [pscustomobject]@{
        Test = $name
        Result = if ($ok) { 'PASS' } else { 'FAIL' }
        Detail = "exit=$code codeMatch=$matched log=$log"
    }
    Write-Host ("[{0}] {1} (exit={2})" -f $(if ($ok) { 'PASS' } else { 'FAIL' }), $name, $code) -ForegroundColor $(if ($ok) { 'Green' } else { 'Red' })
}

Write-Host "`n================ SUMMARY ================" -ForegroundColor Yellow
$results | Format-Table -AutoSize
$failed = @($results | Where-Object Result -eq 'FAIL')
if ($failed.Count -gt 0) { exit 1 } else { exit 0 }
