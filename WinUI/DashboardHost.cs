using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Security.Cryptography;
using Microsoft.UI.Xaml.Controls;
using Microsoft.Web.WebView2.Core;

namespace ShiftSync.Native;

internal sealed class DashboardHost
{
    private readonly HttpClient http = new() { Timeout = TimeSpan.FromSeconds(105) };
    private Process engine;
    private Uri origin;
    private string native;

    public async Task Open(WebView2 view, Func<System.Text.Json.JsonElement, Task> receive)
    {
        var directory = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "engine"));
        var executable = Path.Combine(directory, "ShiftSyncEngine.exe");
        if (!File.Exists(executable)) throw new InvalidOperationException("The packaged Shift Sync engine is missing. Run Setup to repair the installation.");
        var listener = new TcpListener(IPAddress.Loopback, 0);
        listener.Start();
        int port = ((IPEndPoint)listener.LocalEndpoint).Port;
        listener.Stop();
        origin = new Uri($"http://127.0.0.1:{port}/");
        string session = Convert.ToHexString(RandomNumberGenerator.GetBytes(32));
        native = Convert.ToHexString(RandomNumberGenerator.GetBytes(32));
        var start = new ProcessStartInfo(executable) { UseShellExecute = false, CreateNoWindow = true };
        start.Environment["SHIFTSYNC_PORT"] = port.ToString();
        start.Environment["SHIFTSYNC_SESSION_TOKEN"] = session;
        start.Environment["SHIFTSYNC_NATIVE_TOKEN"] = native;
        start.Environment["SHIFTSYNC_HOME"] = DataHome();
        engine = Process.Start(start) ?? throw new InvalidOperationException("The local engine did not start.");
        for (int attempt = 0; ; attempt++)
        {
            try { using var response = await http.GetAsync(new Uri(origin, "health")); response.EnsureSuccessStatusCode(); break; }
            catch (HttpRequestException) when (attempt < 30 && !engine.HasExited) { await Task.Delay(200); }
        }
        await view.EnsureCoreWebView2Async();
        var core = view.CoreWebView2;
        core.NavigationStarting += (_, e) => e.Cancel = !Local(e.Uri);
        core.NewWindowRequested += (_, e) => e.Handled = true;
        core.AddWebResourceRequestedFilter(origin.AbsoluteUri + "*", CoreWebView2WebResourceContext.All);
        core.WebResourceRequested += (_, e) =>
        {
            if (Local(e.Request.Uri)) e.Request.Headers.SetHeader("X-ShiftSync-Session", session);
        };
        await core.AddScriptToExecuteOnDocumentCreatedAsync("window.shiftSyncRevolution = true; window.shiftSyncInstalled = true; window.shiftSyncNativeNavigation = true;");
        core.WebMessageReceived += async (_, message) =>
        {
            if (!Local(message.Source)) return;
            using var json = System.Text.Json.JsonDocument.Parse(message.WebMessageAsJson);
            await receive(json.RootElement);
        };
        view.Source = origin;
    }

    internal async Task<System.Text.Json.JsonElement> Request(string path, object body = null)
    {
        using var request = new HttpRequestMessage(body is null ? HttpMethod.Get : HttpMethod.Post, new Uri(origin, path));
        request.Headers.Add("X-ShiftSync-Native", native);
        // The engine reads a bounded body using Content-Length.
        if (body is not null)
            request.Content = new StringContent(System.Text.Json.JsonSerializer.Serialize(body),
                System.Text.Encoding.UTF8, "application/json");
        using var response = await http.SendAsync(request);
        using var document = System.Text.Json.JsonDocument.Parse(await response.Content.ReadAsStringAsync());
        if (!response.IsSuccessStatusCode)
            throw new InvalidOperationException(document.RootElement.TryGetProperty("error", out var error)
                ? error.GetString() : "The local engine did not complete the action.");
        return document.RootElement.Clone();
    }

    internal int EngineId => engine?.Id ?? 0;
    internal static string DataRoot => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ShiftSync", "Data");

    private static string DataHome()
    {
        var preview = Path.Combine(Path.GetDirectoryName(DataRoot), "WinUIPreview");
        if (!Directory.Exists(DataRoot) && Directory.Exists(preview))
            Directory.Move(preview, DataRoot);
        return DataRoot;
    }

    private bool Local(string value) => Uri.TryCreate(value, UriKind.Absolute, out var uri)
        && uri.GetLeftPart(UriPartial.Authority) == origin.GetLeftPart(UriPartial.Authority);

    public async Task Stop()
    {
        if (engine is null || engine.HasExited) return;
        using var request = new HttpRequestMessage(HttpMethod.Post, new Uri(origin, "native/stop"));
        request.Headers.Add("X-ShiftSync-Native", native);
        request.Content = new StringContent("{}", System.Text.Encoding.UTF8, "application/json");
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(5));
        try { using var response = await http.SendAsync(request, timeout.Token); }
        catch (HttpRequestException) { }
        catch (OperationCanceledException) { }
        if (!await Task.Run(() => engine.WaitForExit(5000)))
        {
            engine.Kill();
            await engine.WaitForExitAsync();
        }
        engine.Dispose();
    }
}
