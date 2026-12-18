using System.Globalization;
using System.IO;
using System.Text.Json;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Automation.Peers;
using System.Windows.Automation.Provider;
using System.Windows.Controls;
using OurDays.Import;

namespace OurDays.Desktop;

internal static class UiSelfCheck
{
    private sealed record CheckResult(bool Ok, string Mode, string[] Steps, string? Details, string? Error);

    public static async Task<int> RunAsync(string[] args)
    {
        var steps = new List<string>();
        string mode = "";
        string? resultFile = null;
        MainWindow? window = null;
        try
        {
            var opts = ParseArgs(args);
            string url = Require(opts, "url");
            string folder = Require(opts, "folder");
            string stateDir = Require(opts, "state-dir");
            mode = Require(opts, "mode");
            resultFile = opts.GetValueOrDefault("result-file");
            if (!IsLoopbackUrl(url))
            {
                const string refused = "UI verification only connects to a loopback address (127.0.0.1, ::1, or localhost).";
                Console.Error.WriteLine(refused);
                WriteResult(resultFile, new CheckResult(false, mode, [], null, refused));
                return 2;
            }
            bool takeout = !opts.TryGetValue("takeout", out var takeoutVal) || !string.Equals(takeoutVal, "false", StringComparison.OrdinalIgnoreCase);
            bool ukrainian = opts.ContainsKey("uk");
            string? keepOutLabel = opts.GetValueOrDefault("keep-out");
            string? tagFile = opts.GetValueOrDefault("tag-file");
            string? tagMember = opts.GetValueOrDefault("tag-member");
            string? tagDate = opts.GetValueOrDefault("tag-date");

            if (ukrainian)
            {
                var uk = new CultureInfo("uk-UA");
                CultureInfo.CurrentUICulture = uk;
                CultureInfo.DefaultThreadCurrentUICulture = uk;
            }
            else
            {
                var en = new CultureInfo("en-US");
                CultureInfo.CurrentUICulture = en;
                CultureInfo.DefaultThreadCurrentUICulture = en;
            }

            window = new MainWindow(stateDir, () => folder);
            window.Show();
            await WaitUntil(() => window.IsLoaded && window.CurrentStep == 0, "MainWindow Step 0 loaded");
            steps.Add("opened-step-0");

            if (ukrainian)
                Check(window.Heading.Text.Contains("Де ваші фото"), $"Expected Ukrainian heading on Step 0, got '{window.Heading.Text}'");
            else
                Check(window.Heading.Text.Contains("Where are your photos"), $"Expected English heading on Step 0, got '{window.Heading.Text}'");

            if (mode == "resume")
            {
                Check(window.ResumeBanner.Visibility == Visibility.Visible, "Expected ResumeBanner visible on reopen");
                steps.Add("resume-banner-visible");
                Click(window.ResumeSaved);
                await WaitUntil(() => window.CurrentStep == 4 && !window.IsBusy, "ResumeSaved reached Step 4");
                steps.Add("resumed-to-step-4");
                string nextLabel = window.Next.Content?.ToString() ?? "";
                Check(nextLabel.Contains("Resume import", StringComparison.Ordinal)
                    || nextLabel.Contains("Продовжити імпорт", StringComparison.Ordinal),
                    $"Expected Resume import button label on Step 4, got '{nextLabel}'");
                Click(window.Next);
                await WaitUntil(() => window.IsFinished && !window.IsBusy, "Resumed import finished", TimeSpan.FromSeconds(60));
                Check(string.IsNullOrEmpty(window.Feedback.Text), $"Unexpected feedback after resume: '{window.Feedback.Text}'");
                steps.Add("resume-finished");
                string details = window.Details.Text;
                window.Close();
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], details, null));
                return 0;
            }

            Check(window.ResumeBanner.Visibility == Visibility.Collapsed,
                $"Expected ResumeBanner collapsed in mode '{mode}'");

            // Step 0 -> Step 1: choose source and scan folder.
            window.Google.IsChecked = takeout;
            window.FolderRadio.IsChecked = !takeout;
            Click(window.Next);
            await WaitUntil(() => window.CurrentStep == 1 && !window.IsBusy, "Step 1 library scan complete");
            var scannedLibrary = window.CurrentLibrary ?? throw new InvalidOperationException("Expected scanned library on Step 1");
            Check(scannedLibrary.Photos.Count > 0, "Expected scanned photos on Step 1");
            Check(!string.IsNullOrWhiteSpace(window.Report.Text), "Expected non-empty scan report on Step 1");
            steps.Add($"step-1-scanned-{scannedLibrary.Photos.Count}");

            // Step 1 -> Step 2: enter address and connect.
            window.Address.Text = url;
            Click(window.Next);
            await WaitUntil(() => window.CurrentStep == 2 && !window.IsBusy, "Step 2 album connected");
            var activeSelection = window.CurrentSelection ?? throw new InvalidOperationException("Expected selection after connecting");
            steps.Add("step-2-connected");
            if (activeSelection.Album.Info.Scans)
            {
                Check(window.ScansPanel.Visibility == Visibility.Visible, "Expected ScansPanel visible when album advertises scans:true");
                steps.Add("step-2-scans-visible");
            }
            else
            {
                Check(window.ScansPanel.Visibility == Visibility.Collapsed, "Expected ScansPanel collapsed when album does not advertise scans");
                Check(window.ScansCheck.IsChecked != true, "Expected ScansCheck unticked when ScansPanel is hidden");
                steps.Add("step-2-scans-hidden");
            }

            // Step 2: map Takeout labels via real ComboBox controls (first run / full run).
            if (mode is "interrupt-after-1" or "full" or "empty-members")
            {
                ConfigurePeopleRules(window, keepOutLabel);
            }
            if (mode == "background-unlabelled")
            {
                Check(window.UnlabelledPanel.Visibility == Visibility.Visible, "Expected UnlabelledPanel visible when unlabelledImport is advertised");
                window.IncludeUnlabelledCheck.IsChecked = true;
                steps.Add("step-2-unlabelled-enabled");
            }
            steps.Add("step-2-rules-configured");

            // Step 2 -> Step 3: review photos.
            Click(window.Next);
            await WaitUntil(() => window.CurrentStep == 3 && !window.IsBusy, "Step 3 review visible");
            Check(window.Cards.Children.Count > 0, "Expected photo cards on Step 3");
            steps.Add($"step-3-cards-{window.Cards.Children.Count}");

            if (mode == "empty-members")
            {
                Check(activeSelection.Album.Info.Members.Length == 0, "Expected 0 album members in empty-members mode");
                Check(activeSelection.Count == 0, "Expected 0 selected photos when album has 0 members");
                Check(!window.ApplyCheckedButton.IsEnabled, "Expected ApplyCheckedButton disabled when album has 0 members");
                Check(!window.Next.IsEnabled, "Expected Next disabled when 0 photos are selected");
                steps.Add("step-3-empty-members-disabled");
                window.Close();
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], window.Tally.Text, null));
                return 0;
            }

            if (mode == "background-unlabelled")
            {
                Check(activeSelection.UnlabelledSelectedCount > 0, "Expected unlabelled photos selected on Step 3");
                Check(window.ApplyUnlabelledButton.Visibility == Visibility.Visible, "Expected ApplyUnlabelledButton visible on Step 3");
                Click(window.Next);
                await WaitUntil(() => window.CurrentStep == 4 && !window.IsBusy, "Step 4 send screen visible for background-unlabelled");
                steps.Add("step-4-visible");
                Click(window.Next);
                await WaitUntil(() => window.IsFinished && !window.IsBusy, "Background unlabelled import finished", TimeSpan.FromSeconds(60));
                Check(string.IsNullOrEmpty(window.Feedback.Text), $"Unexpected feedback after background-unlabelled run: '{window.Feedback.Text}'");
                string details = window.Details.Text;
                steps.Add("background-unlabelled-finished");
                window.Close();
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], details, null));
                return 0;
            }

            // Optional manual tagging on Step 3 (or fallback when no Takeout rules selected anything).
            if (!string.IsNullOrWhiteSpace(tagFile) && !string.IsNullOrWhiteSpace(tagMember))
            {
                ApplyManualTag(window, tagFile, tagMember, tagDate);
                steps.Add($"step-3-tagged-{tagFile}");
            }
            else if (activeSelection.Count == 0 && window.MarkedPhotos.Count > 0)
            {
                var first = window.MarkedPhotos.First();
                first.Value.IsChecked = true;
                var firstTag = window.Tags.Children.OfType<CheckBox>().FirstOrDefault();
                Check(firstTag != null, "Expected at least one member tag checkbox on Step 3");
                firstTag!.IsChecked = true;
                Click(window.ApplyCheckedButton);
                steps.Add("step-3-manual-tagged");
            }

            Check(activeSelection.Count > 0, "Expected at least one selected photo before Step 4");

            // Step 3 -> Step 4: review destination.
            Click(window.Next);
            await WaitUntil(() => window.CurrentStep == 4 && !window.IsBusy, "Step 4 send screen visible");
            steps.Add("step-4-visible");

            // Click "Check this album" on Step 4.
            Click(window.CheckAlbum);
            await WaitUntil(() => !window.IsBusy && window.CheckAlbum.Visibility == Visibility.Collapsed,
                "Step 4 album comparison complete");
            steps.Add("step-4-checked-album");

            if (mode == "second-run")
            {
                int selectedCount = activeSelection.Count;
                Check(activeSelection.Known == selectedCount,
                    $"Expected all {selectedCount} photos known on second run, got {activeSelection.Known?.ToString() ?? "null"}");
                Click(window.Next);
                await WaitUntil(() => window.IsFinished && !window.IsBusy, "Second-run send finished", TimeSpan.FromSeconds(60));
                string details = window.Details.Text;
                Check(details.Contains("0 added", StringComparison.Ordinal) || details.Contains("Додано: 0", StringComparison.Ordinal),
                    $"Expected 0 added on second run, got: {details}");
                steps.Add("second-run-finished-zero-added");
                window.Close();
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], details, null));
                return 0;
            }

            if (mode == "interrupt-after-1")
            {
                Click(window.Next);
                await WaitUntil(
                    () => window.IsFinished
                        || window.Feedback.Text.Contains("2 of", StringComparison.Ordinal)
                        || window.Feedback.Text.Contains("2 із", StringComparison.Ordinal),
                    "Photo 2 sending progress to trigger mid-import close",
                    TimeSpan.FromSeconds(45));
                Check(!window.IsFinished, "Import finished before mid-import window close could happen");
                steps.Add("closing-window-mid-import");
                window.Close();
                // Allow Closed handler cancellation to settle briefly before exiting.
                await Task.Delay(150);
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], "Closed mid-import as requested", null));
                return 0;
            }

            if (mode == "full")
            {
                Click(window.Next);
                await WaitUntil(() => window.IsFinished && !window.IsBusy, "Full import finished", TimeSpan.FromSeconds(60));
                Check(string.IsNullOrEmpty(window.Feedback.Text), $"Unexpected feedback after full run: '{window.Feedback.Text}'");
                string details = window.Details.Text;
                steps.Add("full-finished");
                window.Close();
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], details, null));
                return 0;
            }

            throw new InvalidOperationException($"Unknown --mode '{mode}'.");
        }
        catch (Exception ex)
        {
            try { window?.Close(); } catch { }
            WriteResult(resultFile, new CheckResult(false, mode, [.. steps], null, ex.ToString()));
            Console.Error.WriteLine($"UiSelfCheck failed ({mode}): {ex}");
            return 1;
        }
    }

    private static void ConfigurePeopleRules(MainWindow window, string? keepOutLabel)
    {
        foreach (var child in window.Labels.Children.OfType<DockPanel>())
        {
            var box = child.Children.OfType<ComboBox>().FirstOrDefault();
            if (box == null) continue;
            string label = AutomationProperties.GetName(box);
            if (!string.IsNullOrWhiteSpace(keepOutLabel)
                && string.Equals(label, keepOutLabel, StringComparison.OrdinalIgnoreCase))
            {
                box.SelectedIndex = 1; // Keep out
                continue;
            }
            if (box.SelectedIndex != 0) continue;
            for (int i = 2; i < box.Items.Count; i++)
            {
                string item = box.Items[i]?.ToString() ?? "";
                if (item.Contains("(match)", StringComparison.Ordinal)
                    || item.Contains("(збіг)", StringComparison.Ordinal))
                {
                    box.SelectedIndex = i;
                    break;
                }
            }
        }
    }

    private static void ApplyManualTag(MainWindow window, string fileName, string memberName, string? fallbackDate)
    {
        var photo = window.MarkedPhotos.Keys.FirstOrDefault(
            p => string.Equals(Path.GetFileName(p.Relative), fileName, StringComparison.OrdinalIgnoreCase));
        Check(photo != null, $"Could not find photo '{fileName}' on Step 3");
        window.MarkedPhotos[photo!].IsChecked = true;

        var tagBox = window.Tags.Children.OfType<CheckBox>().FirstOrDefault(
            b => b.Content is Member m && string.Equals(m.Name, memberName, StringComparison.OrdinalIgnoreCase));
        Check(tagBox != null, $"Could not find member checkbox '{memberName}' on Step 3");
        tagBox!.IsChecked = true;

        if (!string.IsNullOrWhiteSpace(fallbackDate))
        {
            var parsed = DateOnly.ParseExact(fallbackDate, "yyyy-MM-dd", CultureInfo.InvariantCulture);
            window.Date.SelectedDate = parsed.ToDateTime(TimeOnly.MinValue);
        }

        Click(window.ApplyCheckedButton);
    }

    private static void Click(Button button)
    {
        Check(button.Visibility == Visibility.Visible && button.IsEnabled,
            $"Button '{button.Name}' ('{button.Content}') is not visible and enabled.");
        var peer = new ButtonAutomationPeer(button);
        if (peer.GetPattern(PatternInterface.Invoke) is IInvokeProvider invoker)
            invoker.Invoke();
        else
            throw new InvalidOperationException($"Button '{button.Name}' does not expose InvokePattern.");
    }

    private static async Task WaitUntil(Func<bool> condition, string description, TimeSpan? timeout = null)
    {
        var limit = DateTime.UtcNow + (timeout ?? TimeSpan.FromSeconds(30));
        while (!condition())
        {
            if (DateTime.UtcNow > limit)
                throw new TimeoutException($"Timed out waiting for: {description}");
            await Task.Delay(25);
        }
    }

    private static void Check(bool ok, string message)
    {
        if (!ok) throw new InvalidOperationException(message);
    }

    private static Dictionary<string, string> ParseArgs(string[] args)
    {
        var map = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        for (int i = 0; i < args.Length; i++)
        {
            string a = args[i];
            if (!a.StartsWith("--", StringComparison.Ordinal)) continue;
            string key = a[2..];
            if (i + 1 < args.Length && !args[i + 1].StartsWith("--", StringComparison.Ordinal))
                map[key] = args[++i];
            else
                map[key] = "true";
        }
        return map;
    }

    private static bool IsLoopbackUrl(string url)
    {
        if (!Uri.TryCreate(url, UriKind.Absolute, out var uri)) return false;
        if (uri.Scheme != Uri.UriSchemeHttp && uri.Scheme != Uri.UriSchemeHttps) return false;
        string host = uri.DnsSafeHost;
        if (string.Equals(host, "localhost", StringComparison.OrdinalIgnoreCase)) return true;
        return System.Net.IPAddress.TryParse(host, out var ip) && System.Net.IPAddress.IsLoopback(ip);
    }

    private static string Require(Dictionary<string, string> opts, string key) =>
        opts.TryGetValue(key, out var val) && !string.IsNullOrWhiteSpace(val)
            ? val
            : throw new ArgumentException($"Missing required option --{key}");

    private static void WriteResult(string? path, CheckResult result)
    {
        if (string.IsNullOrWhiteSpace(path)) return;
        string? dir = Path.GetDirectoryName(path);
        if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
        File.WriteAllText(path, JsonSerializer.Serialize(result, new JsonSerializerOptions(JsonSerializerDefaults.Web) { WriteIndented = true }));
    }
}
