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
            LaunchUpdateHelper(stage, Environment.ProcessId, engine?.Id ?? 0);
            await Quit();
        }
        catch (Exception error)
        {
            applyingUpdate = false;
            Send(new { update_error = error.Message });
        }
    }

    private static void LaunchUpdateHelper(string stage, int desktopPid, int enginePid, bool recover = false)
    {
        var powershell = Path.Combine(Environment.SystemDirectory, "WindowsPowerShell", "v1.0", "powershell.exe");
        var start = new ProcessStartInfo(powershell) { UseShellExecute = false, CreateNoWindow = true };
        foreach (var argument in new[]
        {
            "-NoProfile", "-ExecutionPolicy", "Bypass", "-STA", "-File", Path.Combine(stage, "Apply-Update.ps1"),
            "-Stage", stage, "-Install", Path.TrimEndingDirectorySeparator(AppContext.BaseDirectory),
            "-DesktopPid", desktopPid.ToString(), "-EnginePid", enginePid.ToString()
        })
            start.ArgumentList.Add(argument);
        if (recover) start.ArgumentList.Add("-Recover");
        using var helper = Process.Start(start)
            ?? throw new InvalidOperationException("The update helper could not start.");
    }

    private static bool RecoverPendingUpdate()
    {
        var marker = Path.Combine(AppContext.BaseDirectory, "ShiftSync.update-pending");
        if (!File.Exists(marker)) return false;
        try
        {
            var prefix = Path.GetFullPath(Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ShiftSync", "Data"));
            var stage = Path.GetFullPath(File.ReadAllText(marker));
            if (!string.Equals(Path.GetDirectoryName(stage), prefix, StringComparison.OrdinalIgnoreCase) ||
                !Path.GetFileName(stage).StartsWith("update-", StringComparison.Ordinal) ||
                File.GetAttributes(stage).HasFlag(FileAttributes.ReparsePoint) ||
                !File.Exists(Path.Combine(stage, "Apply-Update.ps1")))
                throw new InvalidOperationException("The saved update recovery folder is missing.");
            LaunchUpdateHelper(stage, Environment.ProcessId, 0, recover: true);
        }
        catch (Exception error)
        {
            MessageBox.Show(error.Message + " Use the latest full installer to repair Shift Sync.", "Update recovery");
        }
        return true;
    }
}
