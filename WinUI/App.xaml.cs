using System.Diagnostics;
using System.IO;
using System.Text.Json;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.Win32;
using Grid = Microsoft.UI.Xaml.Controls.Grid;

namespace ShiftSync.Native;

public partial class App : Microsoft.UI.Xaml.Application
{
    private const string RunKey = @"Software\Microsoft\Windows\CurrentVersion\Run";
    private Window window;
    private WebView2 view;
    private NavigationView navigation;
    private MyJobOverlay myJob;
    private System.Windows.Forms.NotifyIcon tray;
    private System.Windows.Forms.ContextMenuStrip menu;
    private System.Windows.Forms.ToolStripMenuItem lastSync, timer, startup;
    private DispatcherTimer poll;
    private Mutex instance;
    private EventWaitHandle showSignal, quitSignal;
    private bool quitting, updating, polling, timingBreak, signInNeeded;
    private string reminderShift;
    private DateTime nextRosterCheck;
    private HashSet<string> seenChanges;
    private readonly DashboardHost host = new();

    public App() => InitializeComponent();

    protected override async void OnLaunched(LaunchActivatedEventArgs args)
    {
        var arguments = Environment.GetCommandLineArgs();
        instance = new Mutex(true, "LocalShiftSyncDesktop", out var first);
        showSignal = new EventWaitHandle(false, EventResetMode.AutoReset, "LocalShiftSync.Show");
        quitSignal = new EventWaitHandle(false, EventResetMode.AutoReset, "LocalShiftSync.Quit");
        if (!first || arguments.Contains("--quit"))
        {
            if (!first && arguments.Contains("--quit")) quitSignal.Set();
            else if (!first && !arguments.Contains("--background")) showSignal.Set();
            Exit();
            return;
        }

        var grid = new Grid();
        view = new WebView2();
        navigation = new NavigationView
        {
            Content = view, PaneDisplayMode = NavigationViewPaneDisplayMode.Auto,
            IsPaneVisible = false, IsBackButtonVisible = NavigationViewBackButtonVisible.Collapsed,
            OpenPaneLength = 204, CompactPaneLength = 48
        };
        foreach (var (label, tag, icon) in new[] {
            ("Schedule", "roster", Symbol.Calendar), ("Review", "punch", Symbol.View),
            ("Pay", "pay", Symbol.Library), ("Activity", "activity", Symbol.Clock)
        })
            navigation.MenuItems.Add(new NavigationViewItem { Content = label, Tag = tag, Icon = new SymbolIcon(icon) });
        navigation.SelectedItem = navigation.MenuItems[0];
        navigation.ItemInvoked += (_, e) => Send(new
        {
            open_view = e.IsSettingsInvoked ? "settings" : (e.InvokedItemContainer?.Tag as string)
        });

        grid.Children.Add(navigation);
        var message = new TextBlock { Text = "Starting Shift Sync…", Margin = new Thickness(24), TextWrapping = TextWrapping.Wrap };
        grid.Children.Add(message);
        window = new Window { Title = "Shift Sync", Content = grid };
        var iconPath = Path.Combine(AppContext.BaseDirectory, "ShiftSync.ico");
        window.AppWindow.SetIcon(iconPath);
        window.Closed += (_, close) =>
        {
            if (quitting || tray is null) return;
            close.Handled = true;
            window.AppWindow.Hide();
        };
        window.Activate();
        if (arguments.Contains("--background")) window.AppWindow.Hide();
        try
        {
            if (RecoverUpdate()) { await Quit(); return; }
            myJob = new MyJobOverlay(host, grid, navigation);
            myJob.Changed = () => Send(new { synced = true });
            await host.Open(view, Receive);
            CreateTray(iconPath);
            message.Visibility = Visibility.Collapsed;
        }
        catch (Exception error) { message.Text = error.Message; Show(); }
    }

    private void Send(object value) => view.CoreWebView2?.PostWebMessageAsJson(JsonSerializer.Serialize(value));

    private async Task Receive(JsonElement root)
    {
        if (!root.TryGetProperty("action", out var action)) return;
        try
        {
            switch (action.GetString())
            {
                case "navigation-visible":
                    navigation.IsPaneVisible = root.GetProperty("visible").GetBoolean();
                    break;
                case "navigation-selection":
                    var name = root.GetProperty("view").GetString();
                    navigation.SelectedItem = name == "settings" ? navigation.SettingsItem :
                        navigation.MenuItems.OfType<NavigationViewItem>().FirstOrDefault(item => (string)item.Tag == name);
                    break;
                case "show": await myJob.Open(MyJobPage.Roster); break;
                case "show-punches": await myJob.Open(MyJobPage.Punches); break;
                case "pull": await RefreshRoster(); break;
                case "startup": SetStartup(root.GetProperty("enabled").GetBoolean()); break;
                case "startup-status": Send(new { startup = StartsWithWindows() }); break;
                case "open-workbook": await OpenWorkbook(); break;
                case "download-update": await host.Request("native/update-download", new { }); Send(new { update_refresh = true }); break;
                case "apply-update": await ApplyUpdate(); break;
            }
        }
        catch (Exception error)
        {
            if (action.GetString() is "download-update" or "apply-update") Send(new { update_error = error.Message });
            else Send(new { error = error.Message });
        }
    }

    private void CreateTray(string iconPath)
    {
        menu = new System.Windows.Forms.ContextMenuStrip();
        var dispatcher = window.DispatcherQueue;
        menu.Items.Add("Open Shift Sync", null, (_, _) => dispatcher.TryEnqueue(Show));
        menu.Items.Add("Import MyJob roster", null, (_, _) => dispatcher.TryEnqueue(async () => { Show(); await myJob.Open(MyJobPage.Roster); }));
        menu.Items.Add("Import time punches", null, (_, _) => dispatcher.TryEnqueue(async () => { Show(); await myJob.Open(MyJobPage.Punches); }));
        menu.Items.Add("Refresh roster", null, (_, _) => dispatcher.TryEnqueue(async () => await TrayAction(RefreshRoster)));
        timer = new System.Windows.Forms.ToolStripMenuItem("Start break");
        timer.Click += (_, _) => dispatcher.TryEnqueue(async () => await TrayAction(async () =>
        {
            await host.Request("native/break-timer", new { action = timingBreak ? "end" : "start" });
            Send(new { break_timer_updated = true });
            await Poll();
        }));
        menu.Items.Add(timer);
        lastSync = new System.Windows.Forms.ToolStripMenuItem("No successful sync yet") { Enabled = false };
        menu.Items.Add(lastSync);
        menu.Items.Add(new System.Windows.Forms.ToolStripSeparator());
        startup = new System.Windows.Forms.ToolStripMenuItem("Start with Windows") { Checked = StartsWithWindows() };
        startup.Click += (_, _) => dispatcher.TryEnqueue(() => SetStartup(!StartsWithWindows()));
        menu.Items.Add(startup);
        menu.Items.Add("Quit Shift Sync", null, (_, _) => dispatcher.TryEnqueue(async () => await Quit()));
        tray = new System.Windows.Forms.NotifyIcon
        {
            Text = "Shift Sync", Icon = new System.Drawing.Icon(iconPath), ContextMenuStrip = menu, Visible = true
        };
        tray.DoubleClick += (_, _) => dispatcher.TryEnqueue(Show);
        tray.BalloonTipClicked += (_, _) => dispatcher.TryEnqueue(() =>
        {
            Show();
            if (reminderShift is not null) Send(new { review_shift = reminderShift });
        });
        poll = new DispatcherTimer { Interval = TimeSpan.FromSeconds(5) };
        poll.Tick += async (_, _) => await Poll();
        poll.Start();
    }

    private async Task TrayAction(Func<Task> action)
    {
        try { await action(); }
        catch (Exception error) { tray?.ShowBalloonTip(5000, "Shift Sync", error.Message, System.Windows.Forms.ToolTipIcon.Warning); }
    }

    private async Task Poll()
    {
        if (quitSignal.WaitOne(0)) { await Quit(); return; }
        if (showSignal.WaitOne(0)) Show();
        if (polling || quitting) return;
        polling = true;
        try
        {
            var status = await host.Request("native/status");
            var times = status.GetProperty("successes").EnumerateObject().Select(item => item.Value.GetDateTimeOffset()).ToArray();
            lastSync.Text = times.Length == 0 ? "No successful sync yet" : $"Last sync: {times.Max().ToLocalTime():g}";
            tray.Text = "Shift Sync · " + lastSync.Text;
            var clock = status.GetProperty("break_timer");
            timingBreak = clock.TryGetProperty("active", out var active) && active.ValueKind == JsonValueKind.True;
            timer.Text = timingBreak ? "End break" : "Start break";
            timer.Enabled = clock.GetProperty("available").GetBoolean();
            var needsSignIn = status.GetProperty("myjob_sign_in").GetBoolean();
            if (needsSignIn && !signInNeeded)
            {
                reminderShift = null;
                tray.ShowBalloonTip(5000, "Shift Sync", "Sign in to MyJob to resume roster sync.", System.Windows.Forms.ToolTipIcon.Info);
            }
            signInNeeded = needsSignIn;
            var changes = status.GetProperty("changes").EnumerateArray().Select(item => item.GetProperty("id").GetString()).ToHashSet();
            if (seenChanges is not null && status.GetProperty("alerts").GetBoolean())
            {
                var count = changes.Except(seenChanges).Count();
                if (count > 0)
                {
                    reminderShift = null;
                    tray.ShowBalloonTip(5000, "Shift Sync", $"{count} roster changes to review.", System.Windows.Forms.ToolTipIcon.Info);
                }
            }
            seenChanges = changes;
            var batch = await host.Request("native/reminders", new { });
            foreach (var reminder in batch.GetProperty("reminders").EnumerateArray())
            {
                reminderShift = null;
                var text = $"First shift starts at {reminder.GetProperty("starts").GetString()}. " +
                    $"Return after the gap at {reminder.GetProperty("returning").GetString()}.";
                tray.ShowBalloonTip(6000, "Combo shift", text, System.Windows.Forms.ToolTipIcon.Info);
            }
            if (batch.TryGetProperty("review", out var review) && review.ValueKind == JsonValueKind.Object)
            {
                reminderShift = review.GetProperty("uid").GetString();
                tray.ShowBalloonTip(6000, "Review your shift", review.GetProperty("message").GetString(), System.Windows.Forms.ToolTipIcon.Info);
            }
            if (DateTime.UtcNow >= nextRosterCheck)
            {
                nextRosterCheck = DateTime.UtcNow.AddMinutes(status.GetProperty("interval").GetInt32());
                if (!status.GetProperty("feed").GetBoolean()) await myJob.RefreshSaved(status);
            }
        }
        catch (Exception error) { Debug.WriteLine(error.Message); }
        finally { polling = false; }
    }

    private async Task RefreshRoster()
    {
        var status = await host.Request("native/status");
        if (status.GetProperty("feed").GetBoolean())
        {
            await host.Request("native/pull", new { });
            Send(new { synced = true });
        }
        else { Show(); await myJob.Open(MyJobPage.Roster); }
    }

    private static bool StartsWithWindows()
    {
        using var key = Registry.CurrentUser.OpenSubKey(RunKey);
        return key?.GetValue("Shift Sync") is string;
    }

    private void SetStartup(bool enabled)
    {
        using var key = Registry.CurrentUser.CreateSubKey(RunKey);
        if (enabled) key.SetValue("Shift Sync", $"\"{Environment.ProcessPath}\" --background");
        else key.DeleteValue("Shift Sync", false);
        if (startup is not null) startup.Checked = enabled;
        Send(new { startup = enabled });
    }

    private async Task OpenWorkbook()
    {
        var status = await host.Request("native/status");
        var workbook = Path.GetFullPath(status.GetProperty("workbook_path").GetString());
        var downloads = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Downloads");
        if (!string.Equals(Path.GetDirectoryName(workbook), downloads, StringComparison.OrdinalIgnoreCase) ||
            !string.Equals(Path.GetExtension(workbook), ".xlsx", StringComparison.OrdinalIgnoreCase) || !File.Exists(workbook))
            throw new InvalidOperationException("The Excel tracker could not be found in Downloads.");
        Process.Start(new ProcessStartInfo(workbook) { UseShellExecute = true });
    }

    private async Task ApplyUpdate()
    {
        if (updating) return;
        updating = true;
        try
        {
            var response = await host.Request("native/update-stage", new { });
            var stage = response.GetProperty("stage").GetString();
            File.Copy(Path.Combine(AppContext.BaseDirectory, "Apply-Update.ps1"), Path.Combine(stage, "Apply-Update.ps1"), true);
            LaunchUpdate(stage, host.EngineId, false);
            await Quit();
        }
        finally { updating = false; }
    }

    private static bool RecoverUpdate()
    {
        var marker = Path.Combine(AppContext.BaseDirectory, "ShiftSync.update-pending");
        if (!File.Exists(marker)) return false;
        var stage = Path.GetFullPath(File.ReadAllText(marker));
        if (!string.Equals(Path.GetDirectoryName(stage), DashboardHost.DataRoot, StringComparison.OrdinalIgnoreCase) ||
            !Path.GetFileName(stage).StartsWith("update-", StringComparison.Ordinal) ||
            File.GetAttributes(stage).HasFlag(FileAttributes.ReparsePoint) || !File.Exists(Path.Combine(stage, "Apply-Update.ps1")))
            throw new InvalidOperationException("Update recovery files are missing. Run the full Shift Sync installer.");
        LaunchUpdate(stage, 0, true);
        return true;
    }

    private static void LaunchUpdate(string stage, int enginePid, bool recover)
    {
        var powershell = Path.Combine(Environment.SystemDirectory, "WindowsPowerShell", "v1.0", "powershell.exe");
        var start = new ProcessStartInfo(powershell) { UseShellExecute = false, CreateNoWindow = true };
        foreach (var arg in new[] { "-NoProfile", "-ExecutionPolicy", "Bypass", "-STA", "-File",
            Path.Combine(stage, "Apply-Update.ps1"), "-Stage", stage, "-Install",
            Path.TrimEndingDirectorySeparator(AppContext.BaseDirectory), "-DesktopPid", Environment.ProcessId.ToString(), "-EnginePid", enginePid.ToString() })
            start.ArgumentList.Add(arg);
        if (recover) start.ArgumentList.Add("-Recover");
        using var process = Process.Start(start) ?? throw new InvalidOperationException("Could not open the update helper.");
    }

    private void Show()
    {
        window.AppWindow.Show();
        if (window.AppWindow.Presenter is Microsoft.UI.Windowing.OverlappedPresenter presenter &&
            presenter.State == Microsoft.UI.Windowing.OverlappedPresenterState.Minimized)
            presenter.Restore();
        window.Activate();
    }

    private async Task Quit()
    {
        if (quitting) return;
        quitting = true;
        poll?.Stop();
        if (tray is not null)
        {
            tray.Visible = false;
            var icon = tray.Icon;
            tray.Dispose();
            icon.Dispose();
        }
        menu?.Dispose();
        try { await host.Stop(); }
        finally { window.Close(); Exit(); }
    }
}
