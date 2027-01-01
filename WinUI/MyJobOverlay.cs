using System.Text.Json;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;

namespace ShiftSync.Native;

internal sealed class MyJobOverlay
{
    private readonly DashboardHost host;
    private readonly NavigationView dashboard;
    private readonly WebView2 browser = new();
    private readonly Grid panel = new() { Visibility = Visibility.Collapsed };
    private readonly TextBlock status = new() { TextWrapping = TextWrapping.Wrap };
    private bool initialized, importing;

    public MyJobOverlay(DashboardHost host, Grid layout, NavigationView dashboard)
    {
        this.host = host;
        this.dashboard = dashboard;
        void ApplyTheme() => panel.Background = new Microsoft.UI.Xaml.Media.SolidColorBrush(
            panel.ActualTheme == ElementTheme.Dark ? Microsoft.UI.Colors.Black : Microsoft.UI.Colors.White);
        panel.ActualThemeChanged += (_, _) => ApplyTheme();
        ApplyTheme();
        panel.Margin = new Thickness(22);
        panel.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        panel.RowDefinitions.Add(new RowDefinition());
        var toolbar = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 12, Padding = new Thickness(10) };
        var close = new Button { Content = "Close" };
        var import = new Button { Content = "Import this page" };
        close.Click += (_, _) => Hide();
        import.Click += async (_, _) => { await Import(false); };
        toolbar.Children.Add(close);
        toolbar.Children.Add(import);
        toolbar.Children.Add(status);
        Grid.SetRow(browser, 1);
        panel.Children.Add(toolbar);
        panel.Children.Add(browser);
        layout.Children.Add(panel);
    }

    private static bool Portal(Uri value) => value is not null && value.Scheme == "https" && value.Port == 443
        && value.UserInfo.Length == 0 && value.IdnHost is "myrestaurant.mcdonalds.com.au" or "myrestaurant.mcdonalds.co.nz";

    private void Hide()
    {
        panel.Visibility = Visibility.Collapsed;
        dashboard.Visibility = Visibility.Visible;
    }

    public async Task Open(MyJobPage kind)
    {
        dashboard.Visibility = Visibility.Collapsed;
        panel.Visibility = Visibility.Visible;
        status.Text = "Opening MyJob…";
        try
        {
            var info = await host.Request("native/status");
            if (!Uri.TryCreate(info.GetProperty("portal").GetString(), UriKind.Absolute, out var portal) || !Portal(portal))
                throw new InvalidOperationException("The configured MyJob portal is invalid.");
            await EnsureBrowser();
            Uri.TryCreate(info.GetProperty(kind == MyJobPage.Punches ? "punches_page" : "roster_page").GetString(),
                UriKind.Absolute, out var saved);
            browser.Source = MyJobPages.Destination(portal, saved, browser.Source, kind);
            status.Text = "";
        }
        catch (Exception error) { status.Text = error.Message; }
    }

    private async Task EnsureBrowser()
    {
        if (!initialized)
        {
            await browser.EnsureCoreWebView2Async();
            browser.CoreWebView2.Settings.IsWebMessageEnabled = false;
            browser.CoreWebView2.NavigationStarting += (_, e) =>
                e.Cancel = !Uri.TryCreate(e.Uri, UriKind.Absolute, out var target) || target.Scheme != "https";
            browser.CoreWebView2.NewWindowRequested += (_, e) =>
            {
                e.Handled = true;
                if (Uri.TryCreate(e.Uri, UriKind.Absolute, out var target) && target.Scheme == "https")
                    browser.Source = target;
            };
            initialized = true;
        }
    }

    public async Task RefreshSaved(JsonElement status)
    {
        if (panel.Visibility == Visibility.Visible || importing || status.GetProperty("myjob_sign_in").GetBoolean()) return;
        foreach (var (property, kind) in new[] { ("roster_page", MyJobPage.Roster), ("punches_page", MyJobPage.Punches) })
        {
            if (!Uri.TryCreate(status.GetProperty(property).GetString(), UriKind.Absolute, out var page)
                || !Portal(page) || MyJobPages.Kind(page) != kind || panel.Visibility == Visibility.Visible)
                continue;
            await EnsureBrowser();
            if (panel.Visibility == Visibility.Visible) return;
            var completed = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
            void Done(WebView2 _, Microsoft.Web.WebView2.Core.CoreWebView2NavigationCompletedEventArgs result) =>
                completed.TrySetResult(result.IsSuccess);
            browser.NavigationCompleted += Done;
            try
            {
                browser.Source = page;
                if (!await completed.Task.WaitAsync(TimeSpan.FromSeconds(20)) || panel.Visibility == Visibility.Visible)
                    return;
                var loaded = browser.Source;
                if (loaded is not null && (loaded.IdnHost is "login.microsoftonline.com" or "login.live.com" ||
                    (Portal(loaded) && loaded.AbsolutePath.StartsWith("/GlobalAuthentication/Login", StringComparison.OrdinalIgnoreCase))))
                {
                    await host.Request("native/roster-error", new { sign_in = true });
                    return;
                }
                if (loaded != page) return;
                if (!await Import(true)) return;
            }
            finally { browser.NavigationCompleted -= Done; }
        }
    }

    public Action Changed { get; set; }

    private async Task<bool> Import(bool background)
    {
        if (importing) return false;
        importing = true;
        try
        {
            var source = browser.Source;
            if (!Portal(source)) throw new InvalidOperationException("Sign in and open My Roster or My Time Punches.");
            switch (MyJobPages.Kind(source))
            {
                case MyJobPage.Roster:
                    var roster = JsonSerializer.Deserialize<string>(await browser.ExecuteScriptAsync(RosterScript));
                    if (source != browser.Source || (background && panel.Visibility == Visibility.Visible)) return false;
                    if (roster is null) throw new InvalidOperationException("Wait for My Roster to load.");
                    await host.Request("native/roster", new { roster, url = source.AbsoluteUri });
                    break;
                case MyJobPage.Punches:
                    var punches = JsonSerializer.Deserialize<JsonElement>(await browser.ExecuteScriptAsync(PunchScript));
                    if (source != browser.Source || (background && panel.Visibility == Visibility.Visible)) return false;
                    if (punches.ValueKind != JsonValueKind.Object)
                        throw new InvalidOperationException("Wait for the selected pay week to load.");
                    await host.Request("native/punches", new { week = punches.GetProperty("week").GetString(),
                        rows = punches.GetProperty("rows"), url = source.AbsoluteUri });
                    break;
                default:
                    throw new InvalidOperationException("Open My Roster or My Time Punches before importing.");
            }
            if (!background) Hide();
            Changed?.Invoke();
            return true;
        }
        catch (Exception error)
        {
            if (!background) status.Text = error.Message;
            return false;
        }
        finally { importing = false; }
    }

    private const string RosterScript = """
                (() => {
                  if (!['myrestaurant.mcdonalds.com.au','myrestaurant.mcdonalds.co.nz'].includes(location.hostname)) return null;
                  const headings = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6')];
                  return headings.some(h => h.getClientRects().length && h.innerText.trim() === 'My Roster')
                    ? document.body.innerText : null;
                })()
                """;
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
}
