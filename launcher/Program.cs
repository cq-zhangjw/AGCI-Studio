using System.Diagnostics;
using System.Text.Json;
using System.Windows.Forms;
using Photino.NET;

// ============================================================================
// AGCI Studio 本地套壳启动器（Photino.NET）
// 职责：先开窗显示启动等待页 -> 拉起后端 api-run.exe -> 健康检查通过后导航到
//       后端前端；窗口关闭后连带结束后端进程树。地址 / 端口由 appsettings.json 配置。
// 排查：启动过程与异常堆栈写入 logs/launcher.log，后端输出写入 logs/backend.log。
// ============================================================================

var appDir = AppContext.BaseDirectory;
var logDir = Path.Combine(appDir, "logs");
Directory.CreateDirectory(logDir);
var log = new LauncherLog(Path.Combine(logDir, "launcher.log"));

Process? backend = null;

try
{
    log.Info("launcher starting");
    var config = LauncherConfig.Load(Path.Combine(appDir, "appsettings.json"));
    log.Info($"config: host={config.Backend.Host} port={config.Backend.Port} timeout={config.Backend.StartupTimeoutSeconds}s");

    var backendExe = Path.Combine(appDir, config.Backend.Exe);
    if (!File.Exists(backendExe))
    {
        log.Error($"backend exe not found: {backendExe}");
        MessageBox.Show($"后端程序未找到：\n{backendExe}", "AI 工作站", MessageBoxButtons.OK, MessageBoxIcon.Error);
        return;
    }

    // 1. 先开窗，避免后端就绪前整页白板；先加载内嵌等待页。
    var window = new PhotinoWindow()
        .SetTitle(config.Window.Title)
        .SetSize(config.Window.Width, config.Window.Height)
        .Center();
    window.LoadRawString(HtmlPages.Loading(config.Window.Title));
    log.Info("window created, splash page shown");

    // 2. 拉起后端进程。
    backend = StartBackend(backendExe, appDir, config.Backend, log);
    log.Info($"backend process started, pid={backend.Id}");

    var baseUrl = $"http://{config.Backend.Host}:{config.Backend.Port}";

    // 3. 等待健康检查；期间窗口仍显示等待页。
    if (!WaitForHealth($"{baseUrl}/api/health", config.Backend.StartupTimeoutSeconds, backend, log))
    {
        log.Error("health check failed: backend exited or timed out");
        var detail = backend.HasExited
            ? $"后端进程已退出（退出码 {backend.ExitCode}）。"
            : $"等待 {config.Backend.StartupTimeoutSeconds} 秒后仍未就绪。";
        window.LoadRawString(HtmlPages.Error(config.Window.Title, detail, "请查看 logs/backend.log 与 logs/launcher.log 后重试。"));
        window.WaitForClose();
        return;
    }

    // 4. 就绪后导航到真实前端。
    log.Info($"health ok, navigating to {baseUrl}/");
    window.Load(baseUrl + "/");
    window.WaitForClose();
    log.Info("window closed, launcher exiting");
}
catch (Exception ex)
{
    log.Fatal("launcher crashed", ex);
    MessageBox.Show($"启动过程中出现未处理异常：\n{ex.Message}\n\n详情见 logs/launcher.log",
        "AI 工作站", MessageBoxButtons.OK, MessageBoxIcon.Error);
}
finally
{
    KillBackendTree(backend, log);
}

// ---------------------------------------------------------------------------
// 后端进程管理
// ---------------------------------------------------------------------------

static Process StartBackend(string exe, string workDir, BackendCfg cfg, LauncherLog log)
{
    var psi = new ProcessStartInfo
    {
        FileName = exe,
        WorkingDirectory = workDir,
        Arguments = $"--host {cfg.Host} --port {cfg.Port}",
        UseShellExecute = false,
        CreateNoWindow = true,
        RedirectStandardOutput = true,
        RedirectStandardError = true,
    };

    var process = new Process { StartInfo = psi, EnableRaisingEvents = true };

    var backendLogPath = Path.Combine(workDir, "logs", "backend.log");
    var logWriter = new StreamWriter(backendLogPath, append: true) { AutoFlush = true };
    process.OutputDataReceived += (_, e) => { if (e.Data != null) logWriter.WriteLine("[out] " + e.Data); };
    process.ErrorDataReceived += (_, e) => { if (e.Data != null) logWriter.WriteLine("[err] " + e.Data); };

    process.Start();
    process.BeginOutputReadLine();
    process.BeginErrorReadLine();
    log.Info($"backend stdout/stderr -> {backendLogPath}");
    return process;
}

static bool WaitForHealth(string healthUrl, int timeoutSeconds, Process backend, LauncherLog log)
{
    using var http = new HttpClient { Timeout = TimeSpan.FromSeconds(3) };
    var deadline = DateTime.UtcNow.AddSeconds(Math.Max(1, timeoutSeconds));
    var attempt = 0;

    while (DateTime.UtcNow < deadline)
    {
        if (backend.HasExited)
        {
            log.Error($"backend exited before health check, exit code={backend.ExitCode}");
            return false;
        }

        attempt++;
        try
        {
            var response = http.GetAsync(healthUrl).GetAwaiter().GetResult();
            if (response.IsSuccessStatusCode)
            {
                log.Info($"health check succeeded on attempt {attempt}");
                return true;
            }

            log.Info($"health attempt {attempt}: HTTP {(int)response.StatusCode}");
        }
        catch (Exception ex)
        {
            // 端口尚未监听 / 连接被拒，继续轮询；仅在第 1、5、10 次记录，避免刷屏。
            if (attempt is 1 or 5 or 10)
            {
                log.Info($"health attempt {attempt} waiting: {ex.GetType().Name}");
            }
        }

        Thread.Sleep(800);
    }

    log.Error("health check timed out");
    return false;
}

static void KillBackendTree(Process? process, LauncherLog log)
{
    if (process is null || process.HasExited)
    {
        return;
    }

    try
    {
        // taskkill /T 连带结束后端派生的 CLI 子进程（图像 / 视频 / TTS 等）
        Process.Start("taskkill", $"/PID {process.Id} /T /F")?.WaitForExit(3000);
        log.Info($"backend tree killed, pid={process.Id}");
    }
    catch (Exception ex)
    {
        log.Error($"taskkill failed: {ex.Message}");
    }

    try
    {
        if (!process.HasExited)
        {
            process.Kill(entireProcessTree: true);
        }
    }
    catch (Exception ex)
    {
        log.Error($"process.Kill failed: {ex.Message}");
    }
}

// ---------------------------------------------------------------------------
// 启动器文件日志
// ---------------------------------------------------------------------------

internal sealed class LauncherLog
{
    private readonly string _path;
    private readonly object _gate = new();

    public LauncherLog(string path)
    {
        _path = path;
    }

    private void Write(string level, string message, Exception? ex = null)
    {
        var line = $"[{DateTime.Now:yyyy-MM-dd HH:mm:ss.fff}] [{level}] {message}";
        lock (_gate)
        {
            File.AppendAllText(_path, line + Environment.NewLine);
            if (ex != null)
            {
                File.AppendAllText(_path, ex + Environment.NewLine);
            }
        }
    }

    public void Info(string message) => Write("INFO", message);
    public void Error(string message) => Write("ERROR", message);
    public void Fatal(string message, Exception ex) => Write("FATAL", message, ex);
}

// ---------------------------------------------------------------------------
// 内嵌页面（等待页 / 错误页）
// ---------------------------------------------------------------------------

internal static class HtmlPages
{
    public static string Loading(string title)
    {
        return """
<!doctype html>
<html lang="zh">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<style>
  :root { color-scheme: dark; }
  * { margin: 0; box-sizing: border-box; }
  body {
    height: 100vh; display: flex; flex-direction: column;
    align-items: center; justify-content: center; gap: 18px;
    background: #0f1419; color: #e6edf3;
    font-family: "Segoe UI", "Microsoft YaHei", sans-serif;
  }
  .spinner {
    width: 44px; height: 44px; border: 3px solid #30363d;
    border-top-color: #58a6ff; border-radius: 50%;
    animation: spin .9s linear infinite;
  }
  @keyframes spin { to { transform: rotate(360deg); } }
  h1 { font-size: 22px; font-weight: 600; }
  p { font-size: 14px; color: #8b949e; }
</style>
</head>
<body>
  <div class="spinner"></div>
  <h1>__TITLE__</h1>
  <p>正在启动本地服务，请稍候…</p>
</body>
</html>
""".Replace("__TITLE__", WebEncode(title));
    }

    public static string Error(string title, string message, string hint)
    {
        return """
<!doctype html>
<html lang="zh">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<style>
  :root { color-scheme: dark; }
  * { margin: 0; box-sizing: border-box; }
  body {
    height: 100vh; display: flex; flex-direction: column;
    align-items: center; justify-content: center; gap: 14px; padding: 24px;
    background: #0f1419; color: #e6edf3; text-align: center;
    font-family: "Segoe UI", "Microsoft YaHei", sans-serif;
  }
  h1 { font-size: 20px; font-weight: 600; color: #f85149; }
  .msg { font-size: 15px; color: #e6edf3; max-width: 560px; line-height: 1.6; }
  .hint { font-size: 13px; color: #8b949e; }
</style>
</head>
<body>
  <h1>启动失败</h1>
  <div class="msg">__MESSAGE__</div>
  <div class="hint">__HINT__</div>
</body>
</html>
""".Replace("__TITLE__", WebEncode(title))
   .Replace("__MESSAGE__", WebEncode(message))
   .Replace("__HINT__", WebEncode(hint));
    }

    private static string WebEncode(string? s)
    {
        if (string.IsNullOrEmpty(s)) return string.Empty;
        return s.Replace("&", "&amp;").Replace("<", "&lt;").Replace(">", "&gt;")
                .Replace("\"", "&quot;");
    }
}

// ---------------------------------------------------------------------------
// 配置模型
// ---------------------------------------------------------------------------

internal sealed class LauncherConfig
{
    public BackendCfg Backend { get; set; } = new();
    public WindowCfg Window { get; set; } = new();

    public static LauncherConfig Load(string path)
    {
        if (!File.Exists(path))
        {
            return new LauncherConfig();
        }

        var json = File.ReadAllText(path);
        return JsonSerializer.Deserialize<LauncherConfig>(json,
                   new JsonSerializerOptions { PropertyNameCaseInsensitive = true })
               ?? new LauncherConfig();
    }
}

internal sealed class BackendCfg
{
    public string Exe { get; set; } = "api-run.exe";
    public string Host { get; set; } = "127.0.0.1";
    public int Port { get; set; } = 8000;
    public int StartupTimeoutSeconds { get; set; } = 30;
}

internal sealed class WindowCfg
{
    public string Title { get; set; } = "AI 工作站";
    public int Width { get; set; } = 1600;
    public int Height { get; set; } = 1000;
}
