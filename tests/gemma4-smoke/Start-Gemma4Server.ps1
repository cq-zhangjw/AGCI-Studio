<#
.SYNOPSIS
    Start the Gemma4 llama.cpp OpenAI-compatible server (mmproj mounted by default).

.DESCRIPTION
    Verified with llama.cpp b12387 CUDA 12.4 on RTX 3080 20GB:
      - all layers on GPU, FlashAttention, 8192 ctx, ubatch 2048
      - mmproj-gemma-4-12B-it enables image + audio input on /v1/chat/completions
      - -EnableMtp loads the MTP draft model for draft-mtp speculative decoding (experimental)

.EXAMPLE
    .\Start-Gemma4Server.ps1
    .\Start-Gemma4Server.ps1 -Port 18081
#>
[CmdletBinding()]
param(
    [string]$ModelDir   = 'E:\my_projects\agci-studio\models\llm\gemma-4',
    [string]$LlamaDir   = 'E:\my_projects\agci-studio\cli\llama-b12387-bin-win-cuda-12.4-x64',
    [string]$ModelFile  = 'gemma4-opus48-Q4_K_M.gguf',
    [string]$MmprojFile = 'mmproj-gemma-4-12B-it-Q8_0.gguf',
    [string]$MtpFile    = 'mtp\MTP\gemma-4-12B-it-MTP-Q8_0.gguf',
    [string]$HostAddr   = '127.0.0.1',
    [int]$Port          = 18080,
    [int]$ContextSize   = 8192,
    [int]$UBatch        = 2048,
    [switch]$EnableMtp,
    [switch]$NoMmproj,
    [string]$ExtraArgs  = ''
)

$ErrorActionPreference = 'Stop'
$exe       = Join-Path $LlamaDir 'llama-server.exe'
$modelPath = Join-Path $ModelDir $ModelFile
$mmprojPath = Join-Path $ModelDir $MmprojFile
$mtpPath   = Join-Path $ModelDir $MtpFile

foreach ($p in @($exe, $modelPath)) {
    if (-not (Test-Path $p)) { throw "Required file not found: $p" }
}

$argList = @(
    '-m', $modelPath,
    '-ngl', 'all',
    '-fa', 'on',
    '-c', $ContextSize,
    '-b', $UBatch,
    '-ub', $UBatch,
    '--host', $HostAddr,
    '--port', $Port
)

if (-not $NoMmproj) {
    if (Test-Path $mmprojPath) {
        $argList += @('--mmproj', $mmprojPath)
        Write-Host "[INFO] mmproj mounted: $mmprojPath" -ForegroundColor Cyan
    } else {
        Write-Warning "mmproj not found ($mmprojPath). Text-only mode; image/audio tests will fail."
    }
}

if ($EnableMtp) {
    if (Test-Path $mtpPath) {
        $argList += @('--spec-type', 'draft-mtp', '--spec-draft-model', $mtpPath)
        Write-Host "[INFO] MTP speculative decoding enabled: $mtpPath" -ForegroundColor Cyan
    } else {
        Write-Warning "-EnableMtp set but MTP file not found: $mtpPath"
    }
}

if ($ExtraArgs) { $argList += ($ExtraArgs -split '\s+') | Where-Object { $_ } }

Write-Host "[INFO] $exe $($argList -join ' ')" -ForegroundColor DarkGray
Write-Host "[INFO] URL: http://${HostAddr}:${Port}/health  (Ctrl+C to stop)" -ForegroundColor Green
& $exe @argList
exit $LASTEXITCODE
