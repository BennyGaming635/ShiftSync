using Microsoft.UI.Xaml;
using Application = Microsoft.UI.Xaml.Application;
using Grid = Microsoft.UI.Xaml.Controls.Grid;
using Visibility = Microsoft.UI.Xaml.Visibility;
using Microsoft.UI.Xaml.Controls;

namespace ShiftSync.Native;

public partial class App : Application
{
    private Window window;
    private System.Windows.Forms.NotifyIcon tray;
    private bool quitting;
    private readonly DashboardHost host = new();

    public App() => InitializeComponent();

    protected override async void OnLaunched(LaunchActivatedEventArgs args)
    {
        var grid = new Grid();
        var view = new WebView2 { Visibility = Visibility.Collapsed };
        var message = new TextBlock { Text = "Starting Shift Sync Revolution…", Margin = new Thickness(24), TextWrapping = TextWrapping.Wrap };
        grid.Children.Add(view);
        grid.Children.Add(message);
        window = new Window { Title = "Shift Sync Revolution — Beta", Content = grid };
        window.Closed += (_, close) =>
        {
            if (quitting || tray is null) return;
            close.Handled = true;
            window.AppWindow.Hide();
        };
        window.Activate();
        try
        {
            await host.Open(view);
            var myJob = new MyJobOverlay(host, grid, view);
            myJob.Changed = () => view.CoreWebView2.PostWebMessageAsJson("{\"synced\":true}");
            view.CoreWebView2.WebMessageReceived += async (_, messageEvent) =>
            {
                using var json = System.Text.Json.JsonDocument.Parse(messageEvent.WebMessageAsJson);
                if (!json.RootElement.TryGetProperty("action", out var action)) return;
                switch (action.GetString())
                {
                    case "show": await myJob.Open(MyJobPage.Roster); break;
                    case "show-punches": await myJob.Open(MyJobPage.Punches); break;
                    case "pull": await myJob.Open(MyJobPage.Roster); break;
                }
            };
            var menu = new System.Windows.Forms.ContextMenuStrip();
            tray = new System.Windows.Forms.NotifyIcon
            {
                Text = "Shift Sync Revolution", Icon = System.Drawing.SystemIcons.Application,
                ContextMenuStrip = menu, Visible = true
            };
            var dispatcher = window.DispatcherQueue;
            menu.Items.Add("Open Shift Sync", null, (_, _) => dispatcher.TryEnqueue(window.Activate));
            menu.Items.Add("Open MyJob", null, (_, _) => dispatcher.TryEnqueue(async () =>
            {
                window.Activate();
                await myJob.Open(MyJobPage.Roster);
            }));
            menu.Items.Add("Open time punches", null, (_, _) => dispatcher.TryEnqueue(async () =>
            {
                window.Activate();
                await myJob.Open(MyJobPage.Punches);
            }));
            menu.Items.Add("Quit", null, (_, _) => dispatcher.TryEnqueue(async () =>
            {
                quitting = true;
                tray.Dispose();
                menu.Dispose();
                await host.Stop();
                window.Close();
            }));
            tray.DoubleClick += (_, _) => dispatcher.TryEnqueue(window.Activate);
            view.Visibility = Visibility.Visible;
            message.Visibility = Visibility.Collapsed;
        }
        catch (Exception error) { message.Text = error.Message; }
    }
}
