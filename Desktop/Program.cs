using System.Text.Json;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal sealed partial class ShiftSyncWindow : Form
{
    private string localUrl = "http://127.0.0.1:8765/";
    private readonly WebView2 dashboard = new() { Dock = DockStyle.Fill };
    private readonly WebView2 roster = new() { Dock = DockStyle.Fill };
    private readonly Panel popup = new() { Visible = false, BackColor = Color.White };
    private readonly NotifyIcon notifications = new() { Icon = SystemIcons.Information, Text = "Shift Sync" };
    private bool reading;

    [STAThread]
    private static void Main(string[] args)
    {
        ApplicationConfiguration.Initialize();
        using var instance = new Mutex(true, "LocalShiftSyncDesktop", out bool first);
        using var foreground = new EventWaitHandle(false, EventResetMode.AutoReset, "LocalShiftSync.Show");
        using var quitSignal = new EventWaitHandle(false, EventResetMode.AutoReset, "LocalShiftSync.Quit");
        if (args.Contains("--quit"))
        {
            if (!first) quitSignal.Set();
            return;
        }
        if (!first)
        {
            if (!args.Contains("--background")) foreground.Set();
            return;
        }
        if (RecoverPendingUpdate()) return;
        Application.Run(new ShiftSyncWindow(args, foreground, quitSignal));
    }

    private ShiftSyncWindow(string[] args, EventWaitHandle foreground, EventWaitHandle quitSignal)
    {
        dashboardSession = Environment.GetEnvironmentVariable("SHIFTSYNC_SESSION_TOKEN");
        var smokeTest = args.Contains("--smoke-test");
        installed = File.Exists(Path.Combine(AppContext.BaseDirectory, "engine", "ShiftSyncEngine.exe"));
        startHidden = installed && args.Contains("--background");
        if (startHidden)
        {
            ShowInTaskbar = false;
            WindowState = FormWindowState.Minimized;
        }
        Text = "Shift Sync";
        Size = new Size(1150, 820);
        MinimumSize = new Size(640, 480);
        StartPosition = FormStartPosition.CenterScreen;
        var bar = new FlowLayoutPanel { Dock = DockStyle.Top, Height = 42, Padding = new Padding(8, 4, 8, 4) };
        var close = new Button { Text = "Close", AutoSize = true };
        var sync = new Button { Text = "Import this page", AutoSize = true };
        var address = new Label { AutoSize = true, Padding = new Padding(12, 6, 0, 0) };
        close.Click += (_, _) => HidePopup();
        sync.Click += async (_, _) => await ReadMyJobPage();
        bar.Controls.AddRange(new Control[] { close, sync, address });
        popup.Controls.Add(roster);
        popup.Controls.Add(bar);
        Controls.Add(dashboard);
        Controls.Add(popup);
        ConfigureTray(foreground, quitSignal);
        Resize += (_, _) => PositionPopup();
        FormClosed += (_, _) => notifications.Dispose();
        Shown += async (_, _) =>
        {
            try
            {
                if (installed)
                    await StartEngine(args);
                var data = installed ? Path.Combine(dataHome!, "webview")
                    : Path.Combine(AppContext.BaseDirectory, "..", "webview");
                var environment = await CoreWebView2Environment.CreateAsync(userDataFolder: data);
                await dashboard.EnsureCoreWebView2Async(environment);
                await roster.EnsureCoreWebView2Async(environment);
                dashboard.CoreWebView2.NavigationStarting += (_, e) => e.Cancel = !IsDashboard(e.Uri);
                dashboard.CoreWebView2.AddWebResourceRequestedFilter(localUrl + "*", CoreWebView2WebResourceContext.All);
                dashboard.CoreWebView2.WebResourceRequested += (_, args) =>
                {
                    if (dashboardSession is not null && IsDashboard(args.Request.Uri))
                        args.Request.Headers.SetHeader("X-ShiftSync-Session", dashboardSession);
                };
                dashboard.CoreWebView2.WebMessageReceived += DashboardMessage;
                if (installed)
                    await dashboard.CoreWebView2.AddScriptToExecuteOnDocumentCreatedAsync("window.shiftSyncInstalled = true;");
                dashboard.CoreWebView2.NewWindowRequested += (_, e) =>
                {
                    e.Handled = true;
                    if (IsHttps(e.Uri))
                        System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(e.Uri) { UseShellExecute = true });
                };
                roster.CoreWebView2.Settings.IsWebMessageEnabled = false;
                roster.CoreWebView2.NavigationStarting += (_, e) => e.Cancel = !IsHttps(e.Uri);
                roster.CoreWebView2.SourceChanged += (_, _) => address.Text = roster.Source?.Host ?? "MyJob";
                roster.CoreWebView2.NewWindowRequested += (_, e) =>
                {
                    e.Handled = true;
                    if (IsHttps(e.Uri))
                        roster.CoreWebView2.Navigate(e.Uri);
                };
                if (smokeTest)
                {
                    roster.NavigationCompleted += (_, e) =>
                    {
                        Environment.ExitCode = e.IsSuccess && popup.Visible &&
                            roster.Source?.Host is "login.microsoftonline.com" or "myrestaurant.mcdonalds.com.au" ? 0 : 1;
                        exiting = true;
                        Close();
                    };
                    dashboard.NavigationCompleted += async (_, e) =>
                    {
                        if (e.IsSuccess)
                            await dashboard.ExecuteScriptAsync("window.chrome.webview.postMessage({action:'show',url:'https://myrestaurant.mcdonalds.com.au/'})");
                        else
                        {
                            Environment.ExitCode = 1;
                            exiting = true;
                            Close();
                        }
                    };
                }
                dashboard.Source = new Uri(localUrl);
                if (installed && !smokeTest)
                {
                    if (startHidden) Hide();
                    trayTimer.Start();
                }
            }
            catch (Exception error)
            {
                Environment.ExitCode = 1;
                if (!smokeTest)
                    MessageBox.Show(this, error.Message, "Shift Sync could not start");
                exiting = true;
                Close();
            }
        };
    }

    private static bool IsHttps(string? value) =>
        Uri.TryCreate(value, UriKind.Absolute, out var url) && url.Scheme == "https";

    private static bool IsPortal(string? value) =>
        IsHttps(value) && new Uri(value!) is { UserInfo.Length: 0, Port: 443 } url &&
        url.IdnHost is "myrestaurant.mcdonalds.com.au" or "myrestaurant.mcdonalds.co.nz";

    private static bool IsSignIn(Uri? url) =>
        url is not null && (url.IdnHost == "login.microsoftonline.com" ||
        url.IdnHost == "login.live.com" ||
        (IsPortal(url.AbsoluteUri) && url.AbsolutePath.StartsWith("/GlobalAuthentication/Login", StringComparison.OrdinalIgnoreCase)));

    private bool IsDashboard(string value) =>
        Uri.TryCreate(value, UriKind.Absolute, out var url) &&
        url.Scheme == "http" && url.Host == "127.0.0.1" && url.Port == new Uri(localUrl).Port;

    private async void DashboardMessage(object? sender, CoreWebView2WebMessageReceivedEventArgs e)
    {
        if (!IsDashboard(e.Source))
            return;
        using var message = JsonDocument.Parse(e.WebMessageAsJson);
        var root = message.RootElement;
        if (!root.TryGetProperty("action", out var action))
            return;
        switch (action.GetString())
        {
            case "show":
                var url = root.GetProperty("url").GetString();
                await OpenMyJob(url, MyJobPage.Roster);
                break;
            case "pull":
                if (installed) await RefreshSavedRoster();
                else await ReadRoster(true);
                break;
            case "show-punches":
                await OpenMyJob(root.GetProperty("url").GetString(), MyJobPage.Punches);
                break;
            case "startup":
                if (installed)
                    SetStartup(root.GetProperty("enabled").GetBoolean());
                break;
            case "download-update":
            case "apply-update":
                await RequestUpdate(action.GetString()!);
                break;
            case "open-workbook":
                if (installed)
                    await OpenPayWorkbook();
                break;
            case "startup-status":
                if (installed)
                    Send(new { startup = StartsWithWindows() });
                break;
            case "accepted":
                HidePopup();
                break;
            case "error":
                if (popup.Visible)
                    MessageBox.Show(this, root.GetProperty("text").GetString(), "MyJob roster");
                break;
            case "notify":
                if (root.TryGetProperty("count", out var count) && count.TryGetInt32(out int changes) && changes > 0)
                {
                    notifications.Visible = true;
                    notifications.ShowBalloonTip(5000, "Shift Sync", changes == 1
                        ? "A roster change is ready to review."
                        : $"{changes} roster changes are ready to review.", ToolTipIcon.Info);
                }
                break;
        }
    }

    private int myJobOpenRequest;

    private async Task OpenMyJob(string? url, MyJobPage kind)
    {
        if (!IsPortal(url) || roster.CoreWebView2 is null)
            return;

        int request = ++myJobOpenRequest;
        var portal = new Uri(url!);
        Uri? saved = null;
        if (installed)
        {
            try
            {
                var info = await EngineRequest("native/status");
                var value = info.GetProperty(kind == MyJobPage.Punches ? "punches_page" : "roster_page").GetString();
                if (IsPortal(value)) saved = new Uri(value!);
            }
            catch (Exception)
            {
                // The portal is still usable while the local engine is busy.
            }
        }
        if (request != myJobOpenRequest) return;

        var target = MyJobPages.Destination(portal, saved, roster.Source, kind);
        ShowDashboard();
        PositionPopup();
        popup.Show();
        popup.BringToFront();
        if (roster.Source != target) roster.Source = target;
        roster.Focus();
    }

    private void PositionPopup()
    {
        int margin = ClientSize.Width < 800 ? 12 : 44;
        popup.SetBounds(margin, margin, ClientSize.Width - 2 * margin, ClientSize.Height - 2 * margin);
    }

    private void HidePopup()
    {
        popup.Hide();
        dashboard.Focus();
    }

    private async Task ReadRoster(bool refresh, bool background = false)
    {
        if (reading)
            return;
        reading = true;
        try
        {
            if (!IsPortal(roster.Source?.AbsoluteUri))
            {
                await RosterNeedsAttention("Open MyJob, sign in, and go to My Roster first.", background, IsSignIn(roster.Source));
                return;
            }
            if (refresh)
                await RefreshRoster();
            if (!IsPortal(roster.Source?.AbsoluteUri))
            {
                await RosterNeedsAttention("Open MyJob to sign in again.", background, IsSignIn(roster.Source));
                return;
            }
            const string read = """
                (() => {
                  if (!['myrestaurant.mcdonalds.com.au','myrestaurant.mcdonalds.co.nz'].includes(location.hostname)) return null;
                  const headings = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6')];
                  return headings.some(h => h.getClientRects().length && h.innerText.trim() === 'My Roster')
                    ? document.body.innerText : null;
                })()
                """;
            var source = roster.Source;
            var text = JsonSerializer.Deserialize<string>(await roster.ExecuteScriptAsync(read));
            if (source != roster.Source)
                return;
            if (text is null)
                await RosterNeedsAttention("Go to My Roster before syncing.", background);
            else if (installed)
            {
                await EngineRequest("native/roster", new { roster = text, url = roster.Source!.AbsoluteUri });
                lastSync.Tag = false;
                if (!background) HidePopup();
                Send(new { synced = true });
            }
            else
                Send(new { roster = text, url = roster.Source!.AbsoluteUri });
        }
        catch (Exception error)
        {
            if (!background)
                Send(new { error = error is InvalidOperationException ? error.Message : "MyJob could not refresh. Check the pop-up." });
            if (installed) await RosterNeedsAttention("MyJob could not refresh.", background, IsSignIn(roster.Source));
        }
        finally
        {
            reading = false;
        }
    }

    private const string PunchScript = """
        (() => {
          if (!['myrestaurant.mcdonalds.com.au','myrestaurant.mcdonalds.co.nz'].includes(location.hostname)) return null;
          const table = [...document.querySelectorAll('table')].find(t =>
            [...(t.rows[0]?.cells || [])].map(c => c.innerText.trim().toLowerCase()).join('|') === 'day|rostered|actual');
          if (!table) return null;
          const picker = document.querySelector('#weekStartingDateDP');
          const inputs = picker?.getClientRects().length ? [picker] : [...document.querySelectorAll('input')];
          const dates = [...new Set(inputs.filter(i => i.getClientRects().length)
            .map(i => i.value.trim()).filter(s => /^\d{2}\/\d{2}\/\d{4}$/.test(s)))];
          if (dates.length !== 1) return null;
          return {week: dates[0], rows: [...table.rows].slice(1)
            .map(row => [...row.cells].map(c => c.innerText.trim())).filter(c => c.length === 3)};
        })()
        """;

    private async Task ReadMyJobPage()
    {
        if (reading) return;
        var source = roster.Source;
        if (!IsPortal(source?.AbsoluteUri))
        {
            await RosterNeedsAttention("Sign in and open My Roster or My Time Punches.", false, IsSignIn(source));
            return;
        }
        try
        {
            var kind = MyJobPages.Kind(source);
            if (kind == MyJobPage.Unknown)
            {
                const string heading = """
                    (() => {
                      const headings = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6')];
                      return headings.filter(h => h.getClientRects().length)
                        .map(h => h.innerText.trim()).find(title => title === 'My Roster' || title === 'My Time Punches') || null;
                    })()
                    """;
                var title = JsonSerializer.Deserialize<string>(await roster.ExecuteScriptAsync(heading));
                kind = title == "My Time Punches" ? MyJobPage.Punches :
                    title == "My Roster" ? MyJobPage.Roster : MyJobPage.Unknown;
            }
            if (source != roster.Source) return;
            if (kind == MyJobPage.Punches) await ReadPunches();
            else if (kind == MyJobPage.Roster) await ReadRoster(false);
            else Send(new { error = "Open My Roster or My Time Punches before importing." });
        }
        catch (Exception)
        {
            Send(new { error = "The MyJob page changed. Wait for it to load, then try importing again." });
        }
    }

    private async Task ReadPunches(bool background = false)
    {
        if (reading || !IsPortal(roster.Source?.AbsoluteUri))
            return;
        reading = true;
        try
        {
            var source = roster.Source;
            var result = JsonSerializer.Deserialize<JsonElement>(await roster.ExecuteScriptAsync(PunchScript));
            if (source != roster.Source) return;
            if (result.ValueKind != JsonValueKind.Object)
                throw new InvalidOperationException("Open My Time Punches and wait for the selected week to load.");
            var payload = new { week = result.GetProperty("week").GetString(),
                rows = result.GetProperty("rows").Clone(), url = roster.Source!.AbsoluteUri };
            if (installed)
            {
                await EngineRequest("native/punches", payload);
                if (!background) HidePopup();
                Send(new { punches_synced = true });
            }
            else
                Send(new { punches = payload });
        }
        catch (Exception error)
        {
            if (!background) Send(new { error = error.Message });
        }
        finally { reading = false; }
    }

    private async Task RefreshSavedRoster()
    {
        try
        {
            var info = await EngineRequest("native/status");
            var page = info.GetProperty("roster_page").GetString();
            if (!IsPortal(page) || MyJobPages.Kind(new Uri(page!)) != MyJobPage.Roster || IsSignIn(roster.Source))
            {
                await OpenMyJob(info.GetProperty("portal").GetString(), MyJobPage.Roster);
                return;
            }
            if (roster.Source?.AbsoluteUri == page) await ReadRoster(true);
            else
            {
                await RefreshRoster(page);
                await ReadRoster(false);
            }
        }
        catch { Send(new { error = "MyJob could not refresh. Open the pop-up and check your sign-in." }); }
    }

    private async Task RefreshRoster(string? page = null)
    {
        var completed = new TaskCompletionSource<bool>();
        void Done(object? sender, CoreWebView2NavigationCompletedEventArgs e) =>
            completed.TrySetResult(e.IsSuccess);
        roster.NavigationCompleted += Done;
        try
        {
            if (page is null) roster.Reload();
            else roster.Source = new Uri(page);
            if (!await completed.Task.WaitAsync(TimeSpan.FromSeconds(20)))
                throw new InvalidOperationException();
        }
        finally
        {
            roster.NavigationCompleted -= Done;
        }
    }

    private void Send(object value) =>
        dashboard.CoreWebView2?.PostWebMessageAsJson(JsonSerializer.Serialize(value));
}
