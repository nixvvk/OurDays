using System.Windows;

namespace OurDays.Desktop;

public partial class App : Application
{
    protected override async void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        if (e.Args.Length > 0 && string.Equals(e.Args[0], "--verify-ui", StringComparison.Ordinal))
        {
            ShutdownMode = ShutdownMode.OnExplicitShutdown;
            int code = await UiSelfCheck.RunAsync(e.Args[1..]);
            Shutdown(code);
            return;
        }
        new MainWindow().Show();
    }
}
