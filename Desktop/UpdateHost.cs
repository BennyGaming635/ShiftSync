using System.Diagnostics;

internal sealed partial class ShiftSyncWindow
{
    private bool applyingUpdate;

    private async Task RequestUpdate(string action)
    {
        if (!installed || applyingUpdate) return;
        try
        {
            if (action == "download-update")
            {
                await EngineRequest("native/update-download", new { });
                Send(new { update_refresh = true });
                return;
            }

            applyingUpdate = true;
            var response = await EngineRequest("native/update-stage", new { });
            var stage = response.GetProperty("stage").GetString()
                ?? throw new InvalidOperationException("The staged update is unavailable.");
            var script = Path.Combine(stage, "Apply-Update.ps1");
            File.Copy(Path.Combine(AppContext.BaseDirectory, "Apply-Update.ps1"), script, true);
            var powershell = Path.Combine(Environment.SystemDirectory, "WindowsPowerShell", "v1.0", "powershell.exe");
            var start = new ProcessStartInfo(powershell)
            {
                UseShellExecute = false,
                CreateNoWindow = true
            };
            foreach (var argument in new[]
            {
                "-NoProfile", "-ExecutionPolicy", "Bypass", "-STA", "-File", script,
                "-Stage", stage, "-Install", Path.TrimEndingDirectorySeparator(AppContext.BaseDirectory),
                "-DesktopPid", Environment.ProcessId.ToString(), "-EnginePid", (engine?.Id ?? 0).ToString()
            })
                start.ArgumentList.Add(argument);
            using var helper = Process.Start(start)
                ?? throw new InvalidOperationException("The update helper could not start.");
            await Quit();
        }
        catch (Exception error)
        {
            applyingUpdate = false;
            Send(new { update_error = error.Message });
        }
    }
}
