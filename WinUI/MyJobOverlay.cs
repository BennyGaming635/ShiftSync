using System.Text.Json;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;

namespace ShiftSync.Native;

internal sealed class MyJobOverlay
{
    private readonly DashboardHost host;
    private readonly WebView2 dashboard;
    private readonly WebView2 browser = new();
    private readonly Grid panel = new() { Visibility = Visibility.Collapsed };
    private readonly TextBlock status = new() { TextWrapping = TextWrapping.Wrap };
    private bool initialized, importing;

    public MyJobOverlay(DashboardHost host, Grid layout, WebView2 dashboard)
    {
        this.host = host;
        this.dashboard = dashboard;
        panel.RequestedTheme = ElementTheme.Light;
        panel.Background = new Microsoft.UI.Xaml.Media.SolidColorBrush(Microsoft.UI.Colors.White);
        panel.Margin = new Thickness(22);
        panel.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        panel.RowDefinitions.Add(new RowDefinition());
        var toolbar = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 12, Padding = new Thickness(10) };
        var close = new Button { Content = "Close" };
        var import = new Button { Content = "Import this page" };
        close.Click += (_, _) => Hide();
        import.Click += async (_, _) => await Import();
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
            Uri.TryCreate(info.GetProperty(kind == MyJobPage.Punches ? "punches_page" : "roster_page").GetString(),
                UriKind.Absolute, out var saved);
            browser.Source = MyJobPages.Destination(portal, saved, browser.Source, kind);
            status.Text = "";
        }
        catch (Exception error) { status.Text = error.Message; }
    }

    public Action Changed { get; set; }

    private async Task Import()
    {
        if (importing) return;
        importing = true;
        try
        {
            var source = browser.Source;
            if (!Portal(source)) throw new InvalidOperationException("Sign in and open My Roster or My Time Punches.");
            switch (MyJobPages.Kind(source))
            {
                case MyJobPage.Roster:
                    var roster = JsonSerializer.Deserialize<string>(await browser.ExecuteScriptAsync(RosterScript));
                    if (source != browser.Source) return;
                    if (roster is null) throw new InvalidOperationException("Wait for My Roster to load.");
                    await host.Request("native/roster", new { roster, url = source.AbsoluteUri });
                    break;
                case MyJobPage.Punches:
                    var punches = JsonSerializer.Deserialize<JsonElement>(await browser.ExecuteScriptAsync(PunchScript));
                    if (source != browser.Source) return;
                    if (punches.ValueKind != JsonValueKind.Object)
                        throw new InvalidOperationException("Wait for the selected pay week to load.");
                    await host.Request("native/punches", new { week = punches.GetProperty("week").GetString(),
                        rows = punches.GetProperty("rows"), url = source.AbsoluteUri });
                    break;
                default:
                    throw new InvalidOperationException("Open My Roster or My Time Punches before importing.");
            }
            Hide();
            Changed?.Invoke();
        }
        catch (Exception error) { status.Text = error.Message; }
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
