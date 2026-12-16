using System.Diagnostics;
using System.Text;
using System.Text.Json;
using System.Windows.Forms;
using Photino.NET;

// ============================================================================
// AGCI Studio 本地套壳启动器（Photino.NET）
//
// 时序（对齐已验证的 Photino WebView 时序）：
//   1. STAThread Main 开窗，先加载内嵌等待页；
//   2. 等待页 DOM 就绪后通过 JS 回传 "ready"，C# 收到（5s 兜底）确认 WebView 首帧 /
//      JS bridge 已可用；
//   3. 在后台线程拉起 api-run.exe 并轮询 /api/health；
//   4. 就绪后通过窗口线程 Invoke 导航到前端；失败则在窗口内显示错误页。
// 关闭窗口时连带结束后端进程树。后端地址 / 端口由 appsettings.json 配置。
// 排查：启动步骤与异常堆栈写入 logs/launcher.log，后端输出写入 logs/backend.log。
// ============================================================================

namespace AgciLauncher;

internal static class Program
{
    private static PhotinoWindow _window = null!;
    private static Process? _backend;
    private static LauncherConfig _config = null!;
    private static string _appDir = "";
    private static LauncherLog _log = null!;

    private static readonly CancellationTokenSource Cts = new();
    private static readonly TaskCompletionSource WebReady =
        new(TaskCreationOptions.RunContinuationsAsynchronously);

    [STAThread]
    private static void Main()
    {
        _appDir = AppContext.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar);

        var logDir = Path.Combine(_appDir, "logs");
        Directory.CreateDirectory(logDir);
        _log = new LauncherLog(Path.Combine(logDir, "launcher.log"));

        try
        {
            _config = LauncherConfig.Load(Path.Combine(_appDir, "appsettings.json"));
            _log.Info($"config host={_config.Backend.Host} port={_config.Backend.Port} " +
                      $"timeout={_config.Backend.StartupTimeoutSeconds}s");

            var backendExe = Path.Combine(_appDir, _config.Backend.Exe);
            if (!File.Exists(backendExe))
            {
                _log.Error($"backend exe not found: {backendExe}");
                MessageBox.Show($"后端程序未找到：\n{backendExe}", _config.Window.Title,
                    MessageBoxButtons.OK, MessageBoxIcon.Error);
                return;
            }

            var iconPath = Path.Combine(_appDir, "app.ico");
            var builder = new PhotinoWindow()
                .SetTitle(_config.Window.Title)
                .SetSize(_config.Window.Width, _config.Window.Height)
                .Center()
                .RegisterWebMessageReceivedHandler(OnWebMessage)
                .RegisterWindowCreatedHandler(OnWindowCreated)
                .RegisterWindowClosingHandler(OnWindowClosing);
            if (File.Exists(iconPath))
            {
                builder.SetIconFile(iconPath);
            }

            _window = builder.LoadRawString(HtmlPages.Loading(_config.Window.Title));
            _log.Info("window created, splash shown");

            // 阻塞直到窗口关闭；后台线程负责拉起后端与导航。
            _window.WaitForClose();
            _log.Info("window closed, launcher exiting");
        }
        catch (Exception ex)
        {
            _log.Fatal("launcher crashed", ex);
            try
            {
                MessageBox.Show($"启动过程中出现未处理异常：\n{ex.Message}\n\n详情见 logs/launcher.log",
                    _config?.Window.Title ?? "AI 工作站", MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
            catch
            {
                // 弹窗本身失败时忽略
            }
        }
        finally
        {
            KillBackendTree(_backend);
        }
    }

    // -----------------------------------------------------------------------
    // Photino 生命周期事件
    // -----------------------------------------------------------------------

    private static void OnWindowCreated(object? sender, EventArgs e)
    {
        Task.Run(async () =>
        {
            try
            {
                // 等 WebView 首帧 / JS bridge 就绪；5 秒兜底，避免漏消息卡死启动。
                await Task.WhenAny(WebReady.Task, Task.Delay(5000, Cts.Token)).ConfigureAwait(false);
                _window.Invoke(() => _window.LoadRawString(HtmlPages.Loading(_config.Window.Title)));

                var backendExe = Path.Combine(_appDir, _config.Backend.Exe);
                _backend = StartBackend(backendExe, _appDir, _config.Backend, _log);
                _log.Info($"backend process started, pid={_backend.Id}");

                var baseUrl = $"http://{_config.Backend.Host}:{_config.Backend.Port}";
                var ok = await WaitForHealthAsync(
                    $"{baseUrl}/api/health", _config.Backend.StartupTimeoutSeconds, _backend, Cts.Token, _log)
                    .ConfigureAwait(false);

                if (!ok)
                {
                    var detail = _backend.HasExited
                        ? $"后端进程已退出（退出码 {_backend.ExitCode}）。"
                        : $"等待 {_config.Backend.StartupTimeoutSeconds} 秒后仍未就绪。";
                    _log.Error("health check failed");
                    _window.Invoke(() => _window.LoadRawString(
                        HtmlPages.Error(_config.Window.Title, detail, "请查看 logs/backend.log 与 logs/launcher.log。")));
                    return;
                }

                _log.Info($"health ok, navigating to {baseUrl}/");
                _window.Invoke(() => _window.Load(baseUrl + "/"));
            }
            catch (OperationCanceledException)
            {
                // 窗口关闭，忽略
            }
            catch (Exception ex)
            {
                _log.Fatal("async startup failed", ex);
                try
                {
                    _window.Invoke(() => _window.LoadRawString(
                        HtmlPages.Error(_config.Window.Title, ex.Message, "请查看 logs/launcher.log。")));
                }
                catch
                {
                    // 窗口已关闭时忽略
                }
            }
        });
    }

    private static void OnWebMessage(object? sender, string message)
    {
        // 等待页 DOM + JS bridge 就绪后回传 "ready"。
        if (message == "ready")
        {
            WebReady.TrySetResult();
        }
    }

    private static bool OnWindowClosing(object? sender, EventArgs e)
    {
        Cts.Cancel();
        KillBackendTree(_backend);
        return false; // 允许关闭
    }

    // -----------------------------------------------------------------------
    // 后端进程管理
    // -----------------------------------------------------------------------

    private static Process StartBackend(string exe, string workDir, BackendCfg cfg, LauncherLog log)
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

    private static async Task<bool> WaitForHealthAsync(
        string healthUrl, int timeoutSeconds, Process backend, CancellationToken ct, LauncherLog log)
    {
        using var http = new HttpClient { Timeout = TimeSpan.FromSeconds(3) };
        var deadline = DateTime.UtcNow.AddSeconds(Math.Max(1, timeoutSeconds));
        var attempt = 0;

        while (DateTime.UtcNow < deadline)
        {
            ct.ThrowIfCancellationRequested();

            if (backend.HasExited)
            {
                log.Error($"backend exited before health check, exit code={backend.ExitCode}");
                return false;
            }

            attempt++;
            try
            {
                var response = await http.GetAsync(healthUrl, ct).ConfigureAwait(false);
                if (response.IsSuccessStatusCode)
                {
                    log.Info($"health check succeeded on attempt {attempt}");
                    return true;
                }
            }
            catch (Exception ex)
            {
                // 端口尚未监听 / 连接被拒，继续轮询；仅在第 1、5、10 次记录，避免刷屏。
                if (attempt is 1 or 5 or 10)
                {
                    log.Info($"health attempt {attempt} waiting: {ex.GetType().Name}");
                }
            }

            await Task.Delay(800, ct).ConfigureAwait(false);
        }

        log.Error("health check timed out");
        return false;
    }

    private static void KillBackendTree(Process? process)
    {
        if (process is null || process.HasExited)
        {
            return;
        }

        try
        {
            // taskkill /T 连带结束后端派生的 CLI 子进程（图像 / 视频 / TTS 等）
            Process.Start("taskkill", $"/PID {process.Id} /T /F")?.WaitForExit(3000);
            _log?.Info($"backend tree killed, pid={process.Id}");
        }
        catch (Exception ex)
        {
            _log?.Error($"taskkill failed: {ex.Message}");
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
            _log?.Error($"process.Kill failed: {ex.Message}");
        }
    }

    // -----------------------------------------------------------------------
    // 启动器文件日志
    // -----------------------------------------------------------------------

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

    // -----------------------------------------------------------------------
    // 内嵌页面（等待页 / 错误页）
    // -----------------------------------------------------------------------

    internal static class HtmlPages
    {
        public static string Loading(string title)
        {
            return """
<!doctype html>
<html lang="zh">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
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
  <script>
    // 通知 C#：WebView 与 JS bridge 已就绪，可安全进行后续重载 / 导航。
    window.external.sendMessage('ready');
  </script>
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

    // -----------------------------------------------------------------------
    // 配置模型
    // -----------------------------------------------------------------------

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
}
