<#
.SYNOPSIS
  AGCI Studio 一键打包脚本：Python 后端 -> api-run.exe，前端 dist，Photino 套壳 launcher -> agci-studio.exe，
  最终组装到 releases/<yyyyMMdd_HHmmss>/。

.USAGE
  powershell -ExecutionPolicy Bypass -File tools\package-release.ps1
  powershell -ExecutionPolicy Bypass -File tools\package-release.ps1 -SelfContained:$false
  powershell -ExecutionPolicy Bypass -File tools\package-release.ps1 -SkipFrontend

.PARAMETER SkipBackend
  跳过后端 PyInstaller 打包（复用 build/backend-dist 现有产物）。

.PARAMETER SkipFrontend
  跳过前端 npm build（复用 frontend/dist 现有产物）。

.PARAMETER SkipLauncher
  跳过 launcher 发布（复用 build/launcher-dist 现有产物）。

.PARAMETER SelfContained
  launcher 是否自包含 .NET 运行时打包（默认 $true，目标机无需安装 .NET；
  设为 $false 则为框架依赖，目标机需预装 .NET 10 运行时）。

.PARAMETER RuntimeId
  目标运行时标识，默认 win-x64。
#>

[CmdletBinding()]
param(
    [switch]$SkipBackend,
    [switch]$SkipFrontend,
    [switch]$SkipLauncher,
    [bool]$SelfContained = $true,
    [string]$RuntimeId = "win-x64"
)

$ErrorActionPreference = "Stop"

# --------------------------------------------------------------------------- #
# 路径与基础环境
# --------------------------------------------------------------------------- #
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root

$Py       = Join-Path $Root ".venv\Scripts\python.exe"
$Backend  = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"
$BackendDist = Join-Path $Root "build\backend-dist\api-run"
$LauncherDist = Join-Path $Root "build\launcher-dist"
$BuildWork = Join-Path $Root "build\backend-work"

function Fail([string]$Message) {
    Write-Host "[package] ERROR: $Message" -ForegroundColor Red
    exit 1
}

function Assert-NativeExit([string]$Step) {
    if ($LASTEXITCODE -ne 0) { Fail "$Step 失败（exit=$LASTEXITCODE）" }
}

# 执行原生命令：直接用 .NET Process 收集 stdout/stderr，绕开 PowerShell 错误流，
# 避免 pip/npm 的 stderr 提示（notice、警告）被误判为终止错误；仅按退出码判定成败。
function Run-Native([string]$Step, [string]$FilePath, [string]$Arguments, [string]$WorkingDirectory = "") {
    $psi = [System.Diagnostics.ProcessStartInfo]::new()
    $psi.FileName = $FilePath
    $psi.Arguments = $Arguments
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    # 显式指定工作目录：Push-Location 只改 PowerShell Location，不改变量子进程继承的进程目录。
    if ($WorkingDirectory) { $psi.WorkingDirectory = $WorkingDirectory }

    $p = [System.Diagnostics.Process]::Start($psi)
    # 异步读 stderr、同步读 stdout，避免任一缓冲写满导致死锁；不订阅事件以兼容 PowerShell。
    $errTask = $p.StandardError.ReadToEndAsync()
    $outText = $p.StandardOutput.ReadToEnd()
    $errText = $errTask.GetAwaiter().GetResult()
    $p.WaitForExit()

    if ($outText) { Write-Host $outText }
    if ($p.ExitCode -ne 0) {
        if ($errText) { Write-Host $errText }
        Fail "$Step 失败（exit=$($p.ExitCode)）"
    }
    return $p.ExitCode
}

# 定位 .NET SDK：优先用户目录的 .NET 10，其次全局 dotnet。
function Resolve-Dotnet {
    $local = Join-Path $env:USERPROFILE ".dotnet10\dotnet.exe"
    if (Test-Path $local) { return $local }
    $cmd = Get-Command "dotnet" -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    Fail "未找到 dotnet SDK（已检查 $local 与 PATH）"
}

# --------------------------------------------------------------------------- #
# 0. 前置检查
# --------------------------------------------------------------------------- #
Write-Host "[package] 项目根: $Root" -ForegroundColor Cyan

if (-not (Test-Path $Py)) { Fail "未找到虚拟环境 Python：$Py（请先创建 .venv 并安装依赖）" }

$Dotnet = Resolve-Dotnet
$env:DOTNET_ROOT = Split-Path -Parent $Dotnet
Write-Host "[package] Python: $Py"
Write-Host "[package] dotnet: $Dotnet"

# --------------------------------------------------------------------------- #
# 1. Python 依赖（requirements.txt）
# --------------------------------------------------------------------------- #
Write-Host "`n[package] ==> 安装/校验 Python 依赖" -ForegroundColor Cyan
$reqReq = Join-Path $Root "requirements.txt"
Run-Native "pip install -r requirements.txt" $Py "-m pip install -r `"$reqReq`""

# PyInstaller 为构建工具，不进入 requirements.txt；缺失则补装。
& $Py -m PyInstaller --version 2>$null
$pyiCode = $LASTEXITCODE
if ($pyiCode -ne 0) {
    Write-Host "[package] 安装 PyInstaller（构建工具）"
    $null = Run-Native "pip install pyinstaller" $Py "-m pip install pyinstaller"
}

# --------------------------------------------------------------------------- #
# 2. 前端构建
# --------------------------------------------------------------------------- #
if (-not $SkipFrontend) {
    Write-Host "`n[package] ==> 构建前端 dist" -ForegroundColor Cyan
    Push-Location $Frontend
    $cmd = $env:ComSpec
    if (-not (Test-Path (Join-Path $Frontend "node_modules"))) {
        $null = Run-Native "npm install" $cmd "/c npm install" $Frontend
    }
    $null = Run-Native "npm run build" $cmd "/c npm run build" $Frontend
    Pop-Location
} else {
    Write-Host "`n[package] ==> 跳过前端构建" -ForegroundColor Yellow
}

# --------------------------------------------------------------------------- #
# 3. 后端 PyInstaller 打包 -> api-run.exe（onedir）
# --------------------------------------------------------------------------- #
if (-not $SkipBackend) {
    Write-Host "`n[package] ==> 打包后端 api-run.exe" -ForegroundColor Cyan
    $spec = Join-Path $Root "tools\api-run.spec"
    $dist = Join-Path $Root "build\backend-dist"
    $null = Run-Native "PyInstaller 打包后端" $Py `
        "-m PyInstaller `"$spec`" --noconfirm --clean --distpath `"$dist`" --workpath `"$BuildWork`""
} else {
    Write-Host "`n[package] ==> 跳过后端打包" -ForegroundColor Yellow
}

if (-not (Test-Path (Join-Path $BackendDist "api-run.exe"))) {
    Fail "后端产物缺失：$BackendDist\api-run.exe"
}

# --------------------------------------------------------------------------- #
# 4. launcher 发布 -> agci-studio.exe
# --------------------------------------------------------------------------- #
if (-not $SkipLauncher) {
    Write-Host "`n[package] ==> 发布 launcher（self-contained=$SelfContained, rid=$RuntimeId）" -ForegroundColor Cyan
    $selfContainedFlag = if ($SelfContained) { "true" } else { "false" }
    $csproj = Join-Path $Root "launcher\AgciLauncher.csproj"
    $null = Run-Native "dotnet publish launcher" $Dotnet `
        "publish `"$csproj`" -c Release -r $RuntimeId --self-contained $selfContainedFlag -o `"$LauncherDist`""
} else {
    Write-Host "`n[package] ==> 跳过 launcher 发布" -ForegroundColor Yellow
}

if (-not (Test-Path (Join-Path $LauncherDist "agci-studio.exe"))) {
    Fail "launcher 产物缺失：$LauncherDist\agci-studio.exe"
}

# --------------------------------------------------------------------------- #
# 5. 组装 releases/<timestamp>/
# --------------------------------------------------------------------------- #
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$Release = Join-Path $Root "releases\$stamp"
New-Item -ItemType Directory -Force -Path $Release | Out-Null
Write-Host "`n[package] ==> 组装发布目录: $Release" -ForegroundColor Cyan

# 5.1 后端 onedir（剔除测试运行时自建的 db / outputs / logs）
$excludeBackend = @("db", "outputs", "logs")
Copy-Item (Join-Path $BackendDist "*") -Destination $Release -Recurse -Force
foreach ($ex in $excludeBackend) {
    $exPath = Join-Path $Release $ex
    if (Test-Path $exPath) { Remove-Item $exPath -Recurse -Force }
}

# 5.2 launcher 产物（剔除调试符号 .pdb）
Get-ChildItem $LauncherDist -File |
    Where-Object { $_.Extension -ne ".pdb" } |
    Copy-Item -Destination $Release -Force

# 5.3 前端产物
Copy-Item (Join-Path $Root "frontend\dist") -Destination (Join-Path $Release "frontend\dist") -Recurse -Force

# 5.4 配置（后端模型/链路配置 + 分类字典）
Copy-Item (Join-Path $Root "config.yaml") -Destination $Release -Force
Copy-Item (Join-Path $Root "config") -Destination (Join-Path $Release "config") -Recurse -Force
Copy-Item (Join-Path $Root "launcher\appsettings.json") -Destination $Release -Force

# 5.5 发布说明
$Readme = Join-Path $Release "README.md"
@"
# AGCI Studio 本地发布包

## 目录说明
- ``agci-studio.exe``：桌面套壳启动器（Photino.NET），双击运行。
- ``api-run.exe``：本地后端服务（由启动器自动拉起，无需手动启动）。
- ``frontend/dist/``：前端静态产物，由后端同源挂载。
- ``config.yaml``：后端 CLI / 模型路径配置（模型相关配置后续补充）。
- ``config/categories.json``：作品分类字典。
- ``appsettings.json``：启动器配置（后端地址、端口、窗口尺寸）。
- ``_internal/``：后端运行依赖（PyInstaller），勿单独删除。
- ``logs/backend.log``：后端运行日志（首次运行自动生成）。

## 运行
1. 确保目标 Windows 为 x64；WebView2 Runtime（Win11 自带）。
2. 双击 ``agci-studio.exe``：启动器自动拉起 ``api-run.exe``，等待后端就绪后打开界面。
3. 关闭窗口时，启动器会连带结束后端进程树。

## 配置
- 修改 ``appsettings.json`` 的 ``Backend.Port`` 可更换后端端口；``Backend.Host`` 默认为 127.0.0.1。
- 模型权重、图像/视频/TTS CLI 可执行文件暂未随包发布，后续按 ``config.yaml`` 外置放置。

## 数据
- ``db/``、``outputs/`` 首次运行自动创建，保存作品库、任务履历与生成产物。
"@ | Set-Content $Readme -Encoding utf8

# --------------------------------------------------------------------------- #
# 6. 冒烟测试：在发布目录拉起后端，校验健康检查后清理
# --------------------------------------------------------------------------- #
Write-Host "`n[package] ==> 冒烟测试后端" -ForegroundColor Cyan
$smokePort = 8099
$smoke = Start-Process -FilePath (Join-Path $Release "api-run.exe") `
    -ArgumentList "--host","127.0.0.1","--port",$smokePort `
    -WorkingDirectory $Release -PassThru

$ready = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 1
    if ($smoke.HasExited) { break }
    try {
        $resp = Invoke-RestMethod "http://127.0.0.1:$smokePort/api/health" -TimeoutSec 3
        if ($resp.status -eq "ok") { $ready = $true; break }
    } catch { }
}

if (-not $ready) {
    Stop-Process -Id $smoke.Id -Force -ErrorAction SilentlyContinue
    Fail "冒烟测试失败：后端在发布目录内未通过健康检查"
}
Write-Host "[package] 冒烟测试通过（/api/health = ok）" -ForegroundColor Green

# 清理冒烟进程树
& taskkill /PID $smoke.Id /T /F 2>$null | Out-Null
if (-not $smoke.HasExited) { $smoke.Kill($true) }

# 清理冒烟测试在发布目录内自建的 db / outputs / logs
foreach ($ex in @("db", "outputs", "logs")) {
    $exPath = Join-Path $Release $ex
    if (Test-Path $exPath) { Remove-Item $exPath -Recurse -Force }
}

Write-Host "`n[package] 完成：$Release" -ForegroundColor Green
