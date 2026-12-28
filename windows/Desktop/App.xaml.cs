using System.Windows;
using Microsoft.Win32;

namespace OurDays.Desktop;

public partial class App : Application
{
    public App()
    {
        string[] args = Environment.GetCommandLineArgs();
        if (args.Contains("--verify-ui")) UiSelfCheck.SetLanguage(args);
    }

    protected override async void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        Theme.Sync(Resources);
        Resources["DateHint"] = Strings.T("Select a date", "Виберіть дату");
        SystemEvents.UserPreferenceChanged += OnUserPreferenceChanged;
        if (e.Args.Length > 0 && string.Equals(e.Args[0], "--verify-ui", StringComparison.Ordinal))
        {
            ShutdownMode = ShutdownMode.OnExplicitShutdown;
            int code = await UiSelfCheck.RunAsync(e.Args[1..]);
            Shutdown(code);
            return;
        }
        new MainWindow().Show();
    }

    protected override void OnExit(ExitEventArgs e)
    {
        SystemEvents.UserPreferenceChanged -= OnUserPreferenceChanged;
        base.OnExit(e);
    }

    private void OnUserPreferenceChanged(object sender, UserPreferenceChangedEventArgs e)
    {
        if (e.Category is UserPreferenceCategory.General or UserPreferenceCategory.Color
            or UserPreferenceCategory.VisualStyle or UserPreferenceCategory.Accessibility)
            Dispatcher.InvokeAsync(() =>
            {
                Theme.Sync(Resources);
                foreach (Window w in Windows)
                    if (w is MainWindow mw) mw.SyncNewEntryTheme();
            });
    }
}
