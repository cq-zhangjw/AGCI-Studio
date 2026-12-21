<#
.SYNOPSIS
    Gemma4 (gemma4-opus48 Q4_K_M + mmproj) end-to-end smoke tests for llama.cpp b12387.

.DESCRIPTION
    Verifies, on Windows + CUDA:
      1. llama-cli text generation (model loads and answers)
      2. llama-server boots and /health is ok
      3. OpenAI-compatible chat: text
      4. Image understanding  (generated asset contains code 7529)
      5. Audio understanding  (SAPI speech says 7529)
      6. Video understanding  (ffmpeg frames + extracted audio, same code)

    If -ServerUrl is omitted, a local llama-server is started on -Port and stopped
    when the script finishes. If -ServerUrl is provided, that server is reused.

    Windows PowerShell 5.1+ compatible. All script text is ASCII on purpose.

.EXAMPLE
    .\Invoke-Gemma4SmokeTests.ps1
    .\Invoke-Gemma4SmokeTests.ps1 -ServerUrl http://127.0.0.1:18080
    .\Invoke-Gemma4SmokeTests.ps1 -SkipVideo -KeepServer
#>
[CmdletBinding()]
param(
    [string]$ModelDir   = 'E:\my_projects\agci-studio\models\llm\gemma-4',
    [string]$LlamaDir   = 'E:\my_projects\agci-studio\cli\llama-b12387-bin-win-cuda-12.4-x64',
    [string]$ModelFile  = 'gemma4-opus48-Q4_K_M.gguf',
    [string]$MmprojFile = 'mmproj-gemma-4-12B-it-Q8_0.gguf',
    [string]$FfmpegDir  = 'F:\2023\ZHANGJW\Company Projects\FRDC\tools3\smart-ratial-gpt\ffmpeg-6.0-full_build\bin',

    [string]$ServerUrl  = '',
    [string]$HostAddr   = '127.0.0.1',
    [int]$Port          = 18080,
    [int]$ContextSize   = 8192,
    [int]$UBatch        = 2048,
    [int]$MaxTokens     = 256,

    [string]$AssetDir   = '',
    [string]$LogDir     = '',
    [string]$ExpectedCode = '7529',

    [switch]$SkipCli,
    [switch]$SkipText,
    [switch]$SkipImage,
    [switch]$SkipAudio,
    [switch]$SkipVideo,
    [switch]$KeepServer
)

$ErrorActionPreference = 'Stop'
if (-not $AssetDir) { $AssetDir = Join-Path $PSScriptRoot 'assets' }
if (-not $LogDir)   { $LogDir   = Join-Path $PSScriptRoot 'logs' }
New-Item -ItemType Directory -Force -Path $AssetDir, $LogDir | Out-Null

$script:Results = New-Object System.Collections.ArrayList
function Add-Result([string]$Name, [bool]$Passed, [string]$Detail) {
    [void]$script:Results.Add([pscustomobject]@{
        Test = $Name; Result = $(if ($Passed) { 'PASS' } else { 'FAIL' }); Detail = $Detail
    })
    $color = if ($Passed) { 'Green' } else { 'Red' }
    Write-Host ("[{0}] {1} - {2}" -f $(if ($Passed) { 'PASS' } else { 'FAIL' }), $Name, $Detail) -ForegroundColor $color
}

function Get-Base64([string]$Path) {
    return [Convert]::ToBase64String([IO.File]::ReadAllBytes($Path))
}

function Wait-ServerHealthy([string]$Base, [int]$TimeoutSec = 180) {
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        try {
            $h = Invoke-RestMethod -Uri "$Base/health" -TimeoutSec 5
            if ($h.status -eq 'ok') { return $true }
        } catch { Start-Sleep -Seconds 2 }
    }
    return $false
}

function Send-Chat([object[]]$ContentParts, [int]$MaxTok = $MaxTokens) {
    $body = [ordered]@{
        model       = 'gemma4-smoke'
        temperature = 0
        max_tokens  = $MaxTok
        messages    = @([ordered]@{ role = 'user'; content = $ContentParts })
    } | ConvertTo-Json -Depth 12 -Compress

    return Invoke-RestMethod -Uri "$script:ApiBase/v1/chat/completions" `
        -Method Post -ContentType 'application/json; charset=utf-8' `
        -Body $body -TimeoutSec 600
}

function Test-CodeMatch([string]$Text) {
    if ([string]::IsNullOrWhiteSpace($ExpectedCode)) {
        return -not [string]::IsNullOrWhiteSpace($Text)
    }
    return ($Text -match [regex]::Escape($ExpectedCode))
}

# ---------------------------------------------------------------------------
# 0. Resolve files & assets
# ---------------------------------------------------------------------------
$exeCli    = Join-Path $LlamaDir 'llama-cli.exe'
$exeServer = Join-Path $LlamaDir 'llama-server.exe'
$modelPath = Join-Path $ModelDir $ModelFile
$mmprojPath = Join-Path $ModelDir $MmprojFile

foreach ($p in @($modelPath)) {
    if (-not (Test-Path $p)) { throw "Model not found: $p" }
}

$imgPath   = Join-Path $AssetDir 'code-image.png'
$wavPath   = Join-Path $AssetDir 'code-audio.wav'
$videoPath = Join-Path $AssetDir 'code-video.mp4'

$assetScript = Join-Path $PSScriptRoot 'New-Gemma4TestAssets.ps1'
if ((-not (Test-Path $imgPath) -or -not (Test-Path $wavPath)) -and (Test-Path $assetScript)) {
    Write-Host '[INFO] Generating missing test assets...' -ForegroundColor Cyan
    & powershell -NoProfile -ExecutionPolicy Bypass -File $assetScript -OutputDir $AssetDir
}

# ---------------------------------------------------------------------------
# 1. llama-cli text smoke test
# ---------------------------------------------------------------------------
if (-not $SkipCli) {
    Write-Host "`n=== [1/5] llama-cli text generation ===" -ForegroundColor Yellow
    $cliLog = Join-Path $LogDir ('cli-{0}.log' -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
    $prompt = 'Reply with exactly one short sentence: what is the capital of China?'
    try {
        & $exeCli -m $modelPath -ngl all -fa on -c 4096 -n 96 --temp 0 -st -p $prompt *>&1 |
            Out-File -FilePath $cliLog -Encoding utf8
        $code = $LASTEXITCODE
        $text = Get-Content $cliLog -Raw
        $ok = ($code -eq 0) -and ($text -match 'Beijing')
        Add-Result 'cli-text' $ok "exit=$code, log=$cliLog"
    } catch {
        Add-Result 'cli-text' $false "$($_.Exception.Message)"
    }
}

# ---------------------------------------------------------------------------
# 2. Start / connect server
# ---------------------------------------------------------------------------
$startedProc = $null
if (-not $ServerUrl) {
    $ServerUrl = "http://${HostAddr}:${Port}"
    Write-Host "`n=== [2/5] Starting llama-server on $ServerUrl ===" -ForegroundColor Yellow

    $outLog = Join-Path $LogDir ('server-{0}.out.log' -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
    $errLog = Join-Path $LogDir ('server-{0}.err.log' -f (Get-Date -Format 'yyyyMMdd-HHmmss'))

    $srvArgs = @(
        '-m', $modelPath, '-ngl', 'all', '-fa', 'on',
        '-c', $ContextSize, '-b', $UBatch, '-ub', $UBatch,
        '--image-max-tokens', '512',
        '--host', $HostAddr, '--port', $Port
    )
    if (Test-Path $mmprojPath) { $srvArgs += @('--mmproj', $mmprojPath) }
    else { Write-Warning "mmproj missing: $mmprojPath (multimodal tests will fail)" }

    $startedProc = Start-Process -FilePath $exeServer -ArgumentList $srvArgs `
        -RedirectStandardOutput $outLog -RedirectStandardError $errLog `
        -PassThru -WindowStyle Hidden
    Write-Host "[INFO] server pid=$($startedProc.Id), waiting for /health ..."
} else {
    Write-Host "`n=== [2/5] Reusing server $ServerUrl ===" -ForegroundColor Yellow
}

$script:ApiBase = $ServerUrl.TrimEnd('/')
$healthy = Wait-ServerHealthy $script:ApiBase
if (-not $healthy) {
    Add-Result 'server-health' $false "not healthy at $script:ApiBase (see $LogDir)"
    if ($startedProc -and -not $KeepServer) { Stop-Process -Id $startedProc.Id -Force -ErrorAction SilentlyContinue }
    Write-Host "`nServer failed to start; aborting API tests." -ForegroundColor Red
    $script:Results | Format-Table -AutoSize
    exit 1
}
Add-Result 'server-health' $true $script:ApiBase

try {
    # -----------------------------------------------------------------------
    # 3. Text chat
    # -----------------------------------------------------------------------
    if (-not $SkipText) {
        Write-Host "`n=== [3/5] Chat text ===" -ForegroundColor Yellow
        try {
            $resp = Send-Chat @(
                [ordered]@{ type = 'text'; text = 'Reply with exactly one short sentence: what is the capital of China?' }
            )
            $content = [string]$resp.choices[0].message.content
            $ok = $content -match 'Beijing'
            Add-Result 'chat-text' $ok ($content -replace '\s+', ' ').Trim().Substring(0, [Math]::Min(160, $content.Trim().Length))
        } catch {
            Add-Result 'chat-text' $false $_.Exception.Message
        }
    }

    # -----------------------------------------------------------------------
    # 4. Image
    # -----------------------------------------------------------------------
    if (-not $SkipImage) {
        Write-Host "`n=== [4/5] Image understanding ===" -ForegroundColor Yellow
        if (-not (Test-Path $imgPath)) {
            Add-Result 'image' $false "asset missing: $imgPath"
        } else {
            try {
                $dataUri = 'data:image/png;base64,' + (Get-Base64 $imgPath)
                $resp = Send-Chat @(
                    [ordered]@{ type = 'text'; text = 'What exact code number is shown in the image? Answer with digits only if possible.' },
                    [ordered]@{ type = 'image_url'; image_url = [ordered]@{ url = $dataUri } }
                )
                $content = [string]$resp.choices[0].message.content
                Add-Result 'image' (Test-CodeMatch $content) ($content -replace '\s+', ' ').Trim()
            } catch {
                Add-Result 'image' $false $_.Exception.Message
            }
        }
    }

    # -----------------------------------------------------------------------
    # 5. Audio
    # -----------------------------------------------------------------------
    if (-not $SkipAudio) {
        Write-Host "`n=== [5a/5] Audio understanding ===" -ForegroundColor Yellow
        if (-not (Test-Path $wavPath)) {
            Add-Result 'audio' $false "asset missing: $wavPath"
        } else {
            try {
                $b64 = Get-Base64 $wavPath
                $resp = Send-Chat @(
                    [ordered]@{ type = 'text'; text = 'Listen to the audio. What verification code (digits) is spoken? Answer briefly.' },
                    [ordered]@{ type = 'input_audio'; input_audio = [ordered]@{ data = $b64; format = 'wav' } }
                )
                $content = [string]$resp.choices[0].message.content
                Add-Result 'audio' (Test-CodeMatch $content) ($content -replace '\s+', ' ').Trim()
            } catch {
                Add-Result 'audio' $false $_.Exception.Message
            }
        }
    }

    # -----------------------------------------------------------------------
    # 6. Video = sampled frames + extracted audio track
    #    (llama-server b12387 has no native video_url part; this exercises the
    #     same vision+audio encoders on temporal frames and the soundtrack)
    # -----------------------------------------------------------------------
    if (-not $SkipVideo) {
        Write-Host "`n=== [5b/5] Video understanding (frames + audio) ===" -ForegroundColor Yellow
        $ffmpeg = Join-Path $FfmpegDir 'ffmpeg.exe'
        if (-not (Test-Path $ffmpeg)) {
            $c = Get-Command ffmpeg.exe -ErrorAction SilentlyContinue
            if ($c) { $ffmpeg = $c.Source }
        }
        if (-not (Test-Path $videoPath)) {
            Add-Result 'video' $false "asset missing: $videoPath"
        } elseif (-not (Test-Path $ffmpeg)) {
            Add-Result 'video' $false 'ffmpeg.exe not found; set -FfmpegDir or install ffmpeg'
        } else {
            $frameDir = Join-Path $AssetDir 'frames'
            New-Item -ItemType Directory -Force -Path $frameDir | Out-Null
            Get-ChildItem $frameDir -Filter *.jpg -ErrorAction SilentlyContinue | Remove-Item -Force
            $videoWav = Join-Path $AssetDir 'video-audio.wav'

            & $ffmpeg -y -hide_banner -loglevel error -i $videoPath `
                -vf 'fps=1,scale=512:-2' -frames:v 4 (Join-Path $frameDir 'frame_%02d.jpg')
            & $ffmpeg -y -hide_banner -loglevel error -i $videoPath `
                -vn -ac 1 -ar 16000 $videoWav

            $frames = Get-ChildItem $frameDir -Filter *.jpg | Sort-Object Name
            if (-not $frames) {
                Add-Result 'video' $false 'ffmpeg produced no frames'
            } else {
                try {
                    $parts = New-Object System.Collections.ArrayList
                    [void]$parts.Add([ordered]@{
                        type = 'text'
                        text = 'These are sampled frames from a short video, in time order. The soundtrack is also provided. What code is shown and spoken? Answer briefly.'
                    })
                    foreach ($fr in $frames) {
                        $uri = 'data:image/jpeg;base64,' + (Get-Base64 $fr.FullName)
                        [void]$parts.Add([ordered]@{ type = 'image_url'; image_url = [ordered]@{ url = $uri } })
                    }
                    if (Test-Path $videoWav) {
                        [void]$parts.Add([ordered]@{
                            type = 'input_audio'
                            input_audio = [ordered]@{ data = (Get-Base64 $videoWav); format = 'wav' }
                        })
                    }
                    $resp = Send-Chat -ContentParts $parts.ToArray() -MaxTok $MaxTokens
                    $content = [string]$resp.choices[0].message.content
                    Add-Result 'video' (Test-CodeMatch $content) ($content -replace '\s+', ' ').Trim()
                } catch {
                    Add-Result 'video' $false $_.Exception.Message
                }
            }
        }
    }
}
finally {
    if ($startedProc -and -not $KeepServer) {
        Write-Host "`n[INFO] Stopping test server pid=$($startedProc.Id)" -ForegroundColor DarkGray
        Stop-Process -Id $startedProc.Id -Force -ErrorAction SilentlyContinue
    }
}

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
Write-Host "`n================ SUMMARY ================" -ForegroundColor Yellow
$script:Results | Format-Table -AutoSize
$summaryPath = Join-Path $LogDir ('summary-{0}.csv' -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
$script:Results | Export-Csv -Path $summaryPath -NoTypeInformation -Encoding UTF8
Write-Host "[INFO] summary saved: $summaryPath"

$failed = @($script:Results | Where-Object Result -eq 'FAIL')
if ($failed.Count -gt 0) { exit 1 } else { exit 0 }
