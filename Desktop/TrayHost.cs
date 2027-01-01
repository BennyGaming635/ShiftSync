using System.Diagnostics;
using System.Net;
using System.Net.Http.Headers;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text.Json;
using Microsoft.Win32;

internal sealed partial class ShiftSyncWindow
{
    private const string RunPath = @"Software\Microsoft\Windows\CurrentVersion\Run";
    private const string RunName = "Shift Sync";
    private readonly HttpClient engineHttp = new() { Timeout = TimeSpan.FromSeconds(105) };
    private readonly System.Windows.Forms.Timer trayTimer = new() { Interval = 5000 };
    private readonly ToolStripMenuItem lastSync = new("Last successful sync") { Enabled = false };
    private readonly ToolStripMenuItem breakTimer = new("Start break") { Enabled = false };
    private readonly ToolStripMenuItem cancelBreakTimer = new("Discard running timer") { Visible = false };
    private bool timingBreak;
    private bool timerRequestActive;
    private string? notificationReviewShift;
    private readonly ToolStripMenuItem startup = new("Start with Windows");
    private Process? engine;
    private string? dashboardSession;
    private string? dataHome;
    private bool installed, startHidden, exiting, ticking, refreshRequested;
    private DateTime nextRosterCheck, nextStatusCheck;
    private HashSet<string>? seenAlerts;
    private bool signInNeeded;
    private string? savedPortal;
    private readonly ToolStripMenuItem myJobShortcut = new("Open MyJob");

    private void ConfigureTray(EventWaitHandle foreground, EventWaitHandle quitSignal)
    {
        if (!installed) return;
        Icon = System.Drawing.Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        notifications.Icon = Icon;
        notifications.Visible = true;
        var menu = new ContextMenuStrip();
        menu.Items.Add("Open Shift Sync", null, (_, _) => ShowDashboard());
        var revolution = Path.Combine(AppContext.BaseDirectory, "Revolution", "ShiftSync.WinUI.exe");
        if (File.Exists(revolution))
            menu.Items.Add("Open Shift Sync Revolution (Beta)", null, (_, _) =>
                Process.Start(new ProcessStartInfo(revolution) { UseShellExecute = true }));

        menu.Items.Add("Refresh roster", null, (_, _) =>
        {
            refreshRequested = true;
            nextStatusCheck = DateTime.MinValue;
        });
        menu.Items.Add(breakTimer);
        menu.Items.Add(cancelBreakTimer);
        breakTimer.Click += async (_, _) => await ChangeBreakTimer(timingBreak ? "end" : "start");
        cancelBreakTimer.Click += async (_, _) => await ChangeBreakTimer("cancel");
        menu.Items.Add(lastSync);
        menu.Items.Add(myJobShortcut);
        myJobShortcut.Click += async (_, _) => await OpenMyJob(savedPortal, MyJobPage.Roster);
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add(startup);
        startup.Click += (_, _) => SetStartup(!StartsWithWindows());
        menu.Opening += async (_, _) =>
        {
            startup.Checked = StartsWithWindows();
            try
            {
                var info = await EngineRequest("native/status");
                UpdateBreakTimer(info.GetProperty("break_timer"));
            }
            catch { }
        };
        menu.Items.Add("Quit", null, async (_, _) => await Quit());
        notifications.ContextMenuStrip = menu;
        notifications.DoubleClick += (_, _) => ShowDashboard();
        notifications.BalloonTipClicked += async (_, _) =>
        {
            if (notificationReviewShift is { } uid)
            {
                notificationReviewShift = null;
                HidePopup();
                ShowDashboard();
                Send(new { review_shift = uid });
            }
            else if (signInNeeded) await OpenMyJob(savedPortal, MyJobPage.Roster);
            else ShowDashboard();
        };
        trayTimer.Tick += async (_, _) =>
        {
            if (quitSignal.WaitOne(0)) { await Quit(); return; }
            if (foreground.WaitOne(0)) ShowDashboard();
            await TickTray();
        };
        FormClosing += (_, e) =>
        {
            if (!exiting && e.CloseReason == CloseReason.UserClosing && engine is { HasExited: false })
            {
                e.Cancel = true;
                Hide();
            }
        };
        FormClosed += (_, _) =>
        {
            trayTimer.Dispose();
            menu.Dispose();
            engineHttp.Dispose();
            if (engine is { HasExited: false }) engine.Kill();
            engine?.Dispose();
        };
    }

    private void ShowDashboard()
    {
        ShowInTaskbar = true;
        Show();
        WindowState = FormWindowState.Normal;
        Activate();
    }

    private async Task Quit()
    {
        exiting = true;
        trayTimer.Stop();
        if (engine is { HasExited: false })
        {
            try
            {
                await EngineRequest("native/stop", new { }).WaitAsync(TimeSpan.FromSeconds(5));
                await engine.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(3));
            }
            catch (Exception)
            {
                if (!engine.HasExited) engine.Kill();
            }
        }
        Close();
    }

    private static bool StartsWithWindows()
    {
        using var key = Registry.CurrentUser.OpenSubKey(RunPath);
        return key?.GetValue(RunName) is string;
    }

    private void SetStartup(bool enabled)
    {
        try
        {
            using var key = Registry.CurrentUser.CreateSubKey(RunPath);
            if (enabled)
                key.SetValue(RunName, $"\"{Application.ExecutablePath}\" --background");
            else
                key.DeleteValue(RunName, throwOnMissingValue: false);
            startup.Checked = enabled;
            Send(new { startup = enabled });
        }
        catch (Exception)
        {
            MessageBox.Show(this, "Windows could not change the startup setting.", "Shift Sync");
            Send(new { startup = StartsWithWindows() });
        }
    }

    private async Task StartEngine(string[] args)
    {
        var homeOverride = Array.IndexOf(args, "--data-dir");
        var standard = homeOverride < 0;
        dataHome = standard
            ? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ShiftSync", "Data")
            : Path.GetFullPath(args[homeOverride + 1]);
        Directory.CreateDirectory(dataHome);
        if (standard) MigrateData(dataHome);

        using var listener = new TcpListener(IPAddress.Loopback, 0);
        listener.Start();
        int port = ((IPEndPoint)listener.LocalEndpoint).Port;
        listener.Stop();
        localUrl = $"http://127.0.0.1:{port}/";
        var token = Convert.ToHexString(RandomNumberGenerator.GetBytes(32));
        engineHttp.BaseAddress = new Uri(localUrl);
        engineHttp.DefaultRequestHeaders.Add("X-ShiftSync-Native", token);
        var start = new ProcessStartInfo(Path.Combine(AppContext.BaseDirectory, "engine", "ShiftSyncEngine.exe"))
        {
            UseShellExecute = false,
            CreateNoWindow = true,
        };
        dashboardSession = Convert.ToHexString(RandomNumberGenerator.GetBytes(32));
        start.Environment["SHIFTSYNC_SESSION_TOKEN"] = dashboardSession;
        start.Environment["SHIFTSYNC_HOME"] = dataHome;
        start.Environment["SHIFTSYNC_PORT"] = port.ToString();
        start.Environment["SHIFTSYNC_NATIVE_TOKEN"] = token;
        engine = Process.Start(start) ?? throw new InvalidOperationException("The local engine did not start.");
        for (var attempt = 0; attempt < 50 && !engine.HasExited; attempt++)
        {
            try
            {
                UpdateTray(await EngineRequest("native/status"));
                return;
            }
            catch (HttpRequestException)
            {
                await Task.Delay(200);
            }
        }
        throw new InvalidOperationException("The local engine could not start. Close Shift Sync and try again.");
    }

    private static void MigrateData(string destination)
    {
        if (File.Exists(Path.Combine(destination, "settings.dpapi"))) return;
        using var key = Registry.CurrentUser.OpenSubKey(@"Software\ShiftSync");
        if (key?.GetValue("LegacyDataPath") is not string source || !Directory.Exists(source))
            return;
        string[] files = ["apple.dpapi", "roster.dpapi", "history.dpapi", "official-holidays.dpapi",
                          "combo-reminders.dpapi", "settings.dpapi"];
        foreach (string file in files)
        {
            var original = Path.Combine(source, file);
            var target = Path.Combine(destination, file);
            if (File.Exists(original) && !File.Exists(target))
                File.Copy(original, target);
        }
    }

    private async Task<JsonElement> EngineRequest(string path, object? body = null)
    {
        using var request = new HttpRequestMessage(body is null ? HttpMethod.Get : HttpMethod.Post, path);
        if (body is not null)
        {
            // The loopback service reads a fixed-size body, so send a known length.
            request.Content = new ByteArrayContent(JsonSerializer.SerializeToUtf8Bytes(body));
            request.Content.Headers.ContentType = new MediaTypeHeaderValue("application/json");
        }
        using var response = await engineHttp.SendAsync(request);
        using var json = JsonDocument.Parse(await response.Content.ReadAsStringAsync());
        if (!response.IsSuccessStatusCode)
            throw new InvalidOperationException(json.RootElement.TryGetProperty("error", out var error)
                ? error.GetString() : "The local engine did not complete the action.");
        return json.RootElement.Clone();
    }

    private async Task OpenPayWorkbook()
    {
        try
        {
            var data = await EngineRequest("native/status");
            var workbook = Path.GetFullPath(data.GetProperty("workbook_path").GetString()!);
            var downloads = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Downloads");
            if (!Path.GetDirectoryName(workbook)!.Equals(downloads, StringComparison.OrdinalIgnoreCase) ||
                !Path.GetExtension(workbook).Equals(".xlsx", StringComparison.OrdinalIgnoreCase) || !File.Exists(workbook))
                throw new InvalidOperationException();
            Process.Start(new ProcessStartInfo(workbook) { UseShellExecute = true });
        }
        catch
        {
            Send(new { error = "Open the tracker from Downloads or check that Excel is installed." });
        }
    }

    private async Task TickTray()
    {
        if (ticking || exiting || DateTime.UtcNow < nextStatusCheck)
            return;
        ticking = true;
        nextStatusCheck = DateTime.UtcNow.AddSeconds(15);
        try
        {
            var info = await EngineRequest("native/status");
            UpdateTray(info);
            var batch = await EngineRequest("native/reminders", new { });
            foreach (var reminder in batch.GetProperty("reminders").EnumerateArray())
            {
                notificationReviewShift = null;
                notifications.ShowBalloonTip(6000, "Combo shift",
                    $"First shift starts at {reminder.GetProperty("starts").GetString()}. " +
                    $"Return after the gap at {reminder.GetProperty("returning").GetString()}.",
                    ToolTipIcon.Info);
            }
            if (batch.TryGetProperty("review", out var review) && review.ValueKind == JsonValueKind.Object)
            {
                notificationReviewShift = review.GetProperty("uid").GetString();
                notifications.ShowBalloonTip(6000, "Review your shift",
                    review.GetProperty("message").GetString()!, ToolTipIcon.Info);
            }
            if ((!refreshRequested && DateTime.UtcNow < nextRosterCheck) || reading)
                return;
            bool manual = refreshRequested;
            if (info.GetProperty("myjob_sign_in").GetBoolean())
            {
                refreshRequested = false;
                nextRosterCheck = DateTime.UtcNow.AddMinutes(info.GetProperty("interval").GetInt32());
                if (manual) await OpenMyJob(savedPortal, MyJobPage.Roster);
                return;
            }
            refreshRequested = false;
            nextRosterCheck = DateTime.UtcNow.AddMinutes(info.GetProperty("interval").GetInt32());
            if (info.GetProperty("feed").GetBoolean())
            {
                if (manual) await EngineRequest("native/pull", new { });
                return;
            }
            if (manual)
            {
                await RefreshSavedRoster();
                return;
            }
            if (popup.Visible) return;
            var page = info.GetProperty("roster_page").GetString();
            if (!IsPortal(page) || MyJobPages.Kind(new Uri(page!)) != MyJobPage.Roster)
                return;
            await RefreshRoster(roster.Source?.AbsoluteUri == page ? null : page);
            if (!popup.Visible) await ReadRoster(false, background: true);
            var punchPage = info.GetProperty("punches_page").GetString();
            if (!popup.Visible && IsPortal(punchPage) && !signInNeeded &&
                MyJobPages.Kind(new Uri(punchPage!)) == MyJobPage.Punches)
            {
                await RefreshRoster(punchPage);
                if (!popup.Visible) await ReadPunches(background: true);
            }
        }
        catch (Exception)
        {
            lastSync.Text = "Sync paused · open Shift Sync";
        }
        finally
        {
            ticking = false;
        }
    }

    private void UpdateTray(JsonElement info)
    {
        UpdateBreakTimer(info.GetProperty("break_timer"));
        savedPortal = info.GetProperty("portal").GetString();
        signInNeeded = info.GetProperty("myjob_sign_in").GetBoolean();
        myJobShortcut.Text = signInNeeded ? "Sign in to MyJob" : "Open MyJob";
        var destination = new Dictionary<string, string>
        {
            ["roster"] = "Roster", ["calendar"] = "Calendar", ["excel"] = "Excel", ["holidays"] = "Holidays"
        };
        var times = info.GetProperty("successes").EnumerateObject()
            .Where(pair => destination.ContainsKey(pair.Name))
            .Select(pair => (Name: destination[pair.Name], Time: pair.Value.GetDateTimeOffset().ToLocalTime()))
            .OrderByDescending(pair => pair.Time).ToList();
        lastSync.Text = times.Count == 0 ? "No successful sync yet"
            : $"Last sync: {times[0].Name} {times[0].Time:g}";
        notifications.Text = lastSync.Text.Length <= 63 ? lastSync.Text : "Shift Sync";
        var changes = info.GetProperty("changes").EnumerateArray().ToList();
        var unread = new HashSet<string>(changes.Select(item => item.GetProperty("id").GetString()!));
        if (seenAlerts is not null && info.GetProperty("alerts").GetBoolean())
        {
            var fresh = changes.Where(item => !seenAlerts.Contains(item.GetProperty("id").GetString()!)).ToList();
            if (fresh.Count != 0)
            {
                notificationReviewShift = null;
                notifications.ShowBalloonTip(5000, "Shift Sync", fresh.Any(item => item.GetProperty("kind").GetString() == "Public holiday")
                    ? "Published holiday dates changed. Open Activity to review your pay estimate."
                    : $"{fresh.Count} roster changes to review.", ToolTipIcon.Info);
            }
        }
        seenAlerts = unread;
    }

    private void UpdateBreakTimer(JsonElement timer)
    {
        timingBreak = timer.GetProperty("active").GetBoolean();
        breakTimer.Enabled = !timerRequestActive && timer.GetProperty("available").GetBoolean();
        cancelBreakTimer.Visible = timingBreak;
        cancelBreakTimer.Enabled = !timerRequestActive;
        breakTimer.Text = timingBreak
            ? $"End break (started {timer.GetProperty("begin").GetDateTimeOffset().ToLocalTime():t})"
            : "Start break";
    }

    private async Task ChangeBreakTimer(string action)
    {
        if (timerRequestActive) return;
        if (action == "cancel" && MessageBox.Show("Discard the running break timer?", "Shift Sync",
                MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes)
            return;
        timerRequestActive = true;
        breakTimer.Enabled = cancelBreakTimer.Enabled = false;
        try
        {
            var timer = await EngineRequest("native/break-timer", new { action });
            timerRequestActive = false;
            UpdateBreakTimer(timer);
            Send(new { break_timer_updated = true });
        }
        catch (Exception error)
        {
            MessageBox.Show(error.Message, "Shift Sync break timer");
        }
        finally
        {
            timerRequestActive = false;
            nextStatusCheck = DateTime.MinValue;
        }
    }

    private async Task RosterNeedsAttention(string message, bool background, bool signIn = false)
    {
        if (!background && !signIn)
        {
            Send(new { error = message });
            return;
        }
        try
        {
            if (installed)
                await EngineRequest("native/roster-error", new { sign_in = signIn });
            if (signIn && lastSync.Tag is not true)
            {
                lastSync.Tag = true;
                signInNeeded = true;
                notificationReviewShift = null;
                notifications.ShowBalloonTip(5000, "MyJob sign-in needed",
                    "Open MyJob to reconnect your roster. Click here to sign in.", ToolTipIcon.Info);
            }
            Send(new { synced = true });
        }
        catch (Exception) { }
    }
}
