using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;

namespace ShiftSync.Native;

public partial class App : Application
{
    private Window window;
    private readonly DashboardHost host = new();

    public App() => InitializeComponent();

    protected override async void OnLaunched(LaunchActivatedEventArgs args)
    {
        var grid = new Grid();
        var view = new WebView2 { Visibility = Visibility.Collapsed };
        var message = new TextBlock { Text = "Starting Shift Sync…", Margin = new Thickness(24), TextWrapping = TextWrapping.Wrap };
        grid.Children.Add(view);
        grid.Children.Add(message);
        window = new Window { Title = "Shift Sync — WinUI preview", Content = grid };
        window.Closed += async (_, _) => await host.Stop();
        window.Activate();
        try
        {
            await host.Open(view);
            view.Visibility = Visibility.Visible;
            message.Visibility = Visibility.Collapsed;
        }
        catch (Exception error) { message.Text = error.Message; }
    }
}
