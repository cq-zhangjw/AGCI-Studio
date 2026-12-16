using System.Diagnostics;
using System.Text.Json;
using System.Windows.Forms;
using Photino.NET;

// ============================================================================
// AGCI Studio 本地套壳启动器（Photino.NET）
// 职责：拉起后端 api-run.exe -> 等待健康检查通过 -> 打开窗口加载后端前端；
//       窗口关闭后连带结束后端进程树。后端地址 / 端口由 appsettings.json 配置。
// ============================================================================

var appDir = AppContext.BaseDirectory;
var config = LauncherConfig.Load(Path.Combine(appDir, "appsettings.json"));

var backendExe = Path.Combine(appDir, config.Backend.Exe);
if (!File.Exists(backendExe))
{
    MessageBox.Show($"后端程序未找到：\n{backendExe}", "AI 工作站", MessageBoxButtons.OK, MessageBoxIcon.Error);
    return;
}

var backend = StartBackend(backendExe, appDir, config.Backend);

try
{
    var baseUrl = $"http://{config.Backend.Host}:{config.Backend.Port}";

    if (!WaitForHealth($"{baseUrl}/api/health", config.Backend.StartupTimeoutSeconds, backend))
    {
        MessageBox.Show("后端服务启动超时或已退出，请查看 logs/backend.log 后重试。",
            "AI 工作站", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        return;
    }

    var window = new PhotinoWindow()
        .SetTitle(config.Window.Title)
        .SetSize(config.Window.Width, config.Window.Height)
        .Load(baseUrl + "/");

    // 阻塞直到窗口关闭；返回后由 finally 清理后端进程树。
    window.WaitForClose();
}
finally
{
    KillBackendTree(backend);
}

// ---------------------------------------------------------------------------
// 后端进程管理
// ---------------------------------------------------------------------------

static Process StartBackend(string exe, string workDir, BackendCfg cfg)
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

    var logDir = Path.Combine(workDir, "logs");
    Directory.CreateDirectory(logDir);
    var logWriter = new StreamWriter(Path.Combine(logDir, "backend.log"), append: true) { AutoFlush = true };
    process.OutputDataReceived += (_, e) => { if (e.Data != null) logWriter.WriteLine("[out] " + e.Data); };
    process.ErrorDataReceived += (_, e) => { if (e.Data != null) logWriter.WriteLine("[err] " + e.Data); };

    process.Start();
    process.BeginOutputReadLine();
    process.BeginErrorReadLine();
    return process;
}

static bool WaitForHealth(string healthUrl, int timeoutSeconds, Process backend)
{
    using var http = new HttpClient { Timeout = TimeSpan.FromSeconds(3) };
    var deadline = DateTime.UtcNow.AddSeconds(Math.Max(1, timeoutSeconds));
    while (DateTime.UtcNow < deadline)
    {
        if (backend.HasExited)
        {
            return false;
        }

        try
        {
            var response = http.GetAsync(healthUrl).GetAwaiter().GetResult();
            if (response.IsSuccessStatusCode)
            {
                return true;
            }
        }
        catch
        {
            // 端口尚未监听，继续轮询
        }

        Thread.Sleep(800);
    }

    return false;
}

static void KillBackendTree(Process? process)
{
    if (process is null || process.HasExited)
    {
        return;
    }

    try
    {
        // taskkill /T 连带结束后端派生的 CLI 子进程（图像 / 视频 / TTS 等）
        Process.Start("taskkill", $"/PID {process.Id} /T /F")?.WaitForExit(3000);
    }
    catch
    {
        // 忽略 taskkill 失败，退回到进程级 Kill
    }

    try
    {
        if (!process.HasExited)
        {
            process.Kill(entireProcessTree: true);
        }
    }
    catch
    {
        // 进程可能已退出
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
