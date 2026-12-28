using System.Globalization;
using System.IO;
using System.Text.Json;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Automation.Peers;
using System.Windows.Automation.Provider;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Documents;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using OurDays.Import;

namespace OurDays.Desktop;

internal static partial class UiSelfCheck
{
    private sealed record CheckResult(bool Ok, string Mode, string[] Steps, string? Details, string? Error);

    // Before the window's loop starts. A language set inside an async method ends with it, and then a pressed button
    // answered in the language of the PC while the rest of the window was Ukrainian.
    public static void SetLanguage(string[] args)
    {
        var language = new CultureInfo(args.Contains("--uk") ? "uk-UA" : "en-US");
        CultureInfo.CurrentUICulture = CultureInfo.DefaultThreadCurrentUICulture = language;
        // A date is written as the PC writes it. In a picture that is the way of its language, not of GitHub's PC.
        if (args.Contains("store-pictures")) CultureInfo.CurrentCulture = CultureInfo.DefaultThreadCurrentCulture = language;
    }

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

            window = new MainWindow(stateDir, () => folder);
            window.Show();
            await WaitUntil(() => window.IsLoaded && window.CurrentStep == 0, "MainWindow Step 0 loaded");
            steps.Add("opened-step-0");

            if (mode == "high-contrast")
            {
                var res = Application.Current.Resources;
                CheckHighContrastResources(res);
                steps.Add("hc-startup-verified");
                Theme.Sync(res, forceHighContrast: false);
                Check(res.Contains(SystemColors.WindowBrushKey), "Expected SystemColors override restored after leaving High Contrast");
                Theme.Sync(res, forceHighContrast: true);
                CheckHighContrastResources(res);
                steps.Add("hc-runtime-toggle-verified");
                window.Close();
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], "High Contrast startup and runtime toggle verified", null));
                return 0;
            }

            if (mode == "dpi")
            {
                string dpiDetails = await VerifyDpiAsync(window, steps);
                window.Close();
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], dpiDetails, null));
                return 0;
            }

            if (mode == "connect-ui")
            {
                string plainUrl = Require(opts, "plain-url");
                Check(IsLoopbackUrl(plainUrl), "plain-url must be a loopback address");
                string? shotsDir = opts.GetValueOrDefault("shots-dir");
                string connectDetails = await VerifyConnectUiAsync(window, url, plainUrl, shotsDir, steps);
                window.Close();
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], connectDetails, null));
                return 0;
            }

            if (mode == "entry-ui")
            {
                string? shotsDir = opts.GetValueOrDefault("shots-dir");
                string themeTag = opts.GetValueOrDefault("theme-tag") ?? "light";
                string entryDetails = await VerifyEntryUiAsync(window, url, folder, stateDir, shotsDir, themeTag, steps);
                window.Close();
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], entryDetails, null));
                return 0;
            }

            if (mode == "family-ui")
            {
                string? shotsDir = opts.GetValueOrDefault("shots-dir");
                string themeTag = opts.GetValueOrDefault("theme-tag") ?? "light";
                string familyDetails = await VerifyFamilyUiAsync(window, url, folder, stateDir, shotsDir, themeTag, steps);
                window.Close();
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], familyDetails, null));
                return 0;
            }

            if (mode == "media-ui")
            {
                string? shotsDir = opts.GetValueOrDefault("shots-dir");
                string themeTag = opts.GetValueOrDefault("theme-tag") ?? "light";
                string mediaDetails = await VerifyMediaUiAsync(window, url, folder, stateDir, shotsDir, themeTag, steps);
                window.Close();
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], mediaDetails, null));
                return 0;
            }

            if (mode == "send-ui")
            {
                string? shotsDir = opts.GetValueOrDefault("shots-dir");
                string themeTag = opts.GetValueOrDefault("theme-tag") ?? "light";
                string sendDetails = await VerifySendAndSettingsUiAsync(url, stateDir, shotsDir, themeTag, steps);
                window.Close();
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], sendDetails, null));
                return 0;
            }

            if (mode == "connect-mid-send")
            {
                string midDetails = await VerifyConnectMidSendAsync(window, url, steps);
                window.Close();
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], midDetails, null));
                return 0;
            }

            if (mode is "connect-no-library-1" or "connect-no-library-2")
            {
                string noLibDetails = await VerifyConnectNoLibraryAsync(window, url, firstLaunch: mode == "connect-no-library-1", steps);
                window.Close();
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], noLibDetails, null));
                return 0;
            }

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

            if (mode == "demo")
            {
                string told = await WalkDemo(window, steps, opts.GetValueOrDefault("pictures"));
                window.Close();
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], told, null));
                return 0;
            }

            if (mode == "store-pictures")
            {
                await TakeStorePictures(window, url, Require(opts, "pictures"), LastDay(opts), steps);
                window.Close();
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], null, null));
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
            Check(window.Report.Text == scannedLibrary.Counts(Strings.Uk) && window.Report.Text.Contains("Знайдено") == Strings.Uk,
                "Expected the scan report in the language of the window");
            steps.Add($"step-1-scanned-{scannedLibrary.Photos.Count}");

            // Step 1 -> Step 2: enter address and connect.
            window.Address.Text = url;
            Click(window.Next);
            await WaitUntil(() => window.CurrentStep == 2 && !window.IsBusy, "Step 2 album connected");
            var activeSelection = window.CurrentSelection ?? throw new InvalidOperationException("Expected selection after connecting");
            steps.Add("step-2-connected");
            Check(window.MediaUnfinished.IsVisible == (window.MediaPanel.IsVisible && !window.MediaPicker.IsEnabled),
                $"'{window.MediaUnfinished.Text}' is {(window.MediaUnfinished.IsVisible ? "shown" : "hidden")}, but the choice is {(window.MediaPicker.IsEnabled ? "open" : "locked")}");
            void CheckHint(TextBlock hint, bool supported, string option)
            {
                Check(hint.Visibility == (supported ? Visibility.Collapsed : Visibility.Visible), $"Unexpected {option} update hint");
                if (supported) return;
                Check(hint.Text.StartsWith(Strings.Uk ? "Оновіть альбом" : "Update the album", StringComparison.Ordinal),
                    $"Expected a localized action for {option}");
                steps.Add($"step-2-{option}-update");
            }
            CheckHint(window.ScansUpdateHint, activeSelection.Album.Info.Scans, "scans");
            CheckHint(window.UnlabelledUpdateHint, activeSelection.Album.Info.UnlabelledImport, "unlabelled");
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

            if (mode == "last-import")
            {
                await FlushRenderAsync(window);
                Check(window.UseStartDate.IsChecked == true, "Expected UseStartDate checked from last import");
                Check(activeSelection.StartDate == new DateOnly(2025, 9, 4),
                    $"Expected proposed StartDate 2025-09-04, got {activeSelection.StartDate}");
                VerifyDateFields(window);
                Check(window.StartDateHint.Visibility == Visibility.Visible, "Expected StartDateHint visible");
                string oneLine = window.StartDateHint.Text;
                Check(oneLine.Contains(ukrainian ? "Минулого разу ви імпортували фото до" : "Your last import went up to", StringComparison.Ordinal)
                    && !oneLine.Contains('\n'),
                    $"Expected single-line last-import note, got: '{oneLine}'");
                steps.Add("last-import-proposed");

                // Broadening a person's rule (removing Keep out on Kit) shows the second line immediately.
                var kitRow = window.Labels.Children.OfType<DockPanel>()
                    .FirstOrDefault(d => d.Children.OfType<TextBlock>().Any(tb => tb.Text.StartsWith("Kit", StringComparison.OrdinalIgnoreCase)));
                var kitBox = kitRow?.Children.OfType<ComboBox>().FirstOrDefault()
                    ?? throw new InvalidOperationException("Expected Kit ComboBox on Step 2");
                kitBox.SelectedIndex = 0; // No rule (less restrictive than Keep out)
                await FlushRenderAsync(window);
                string twoLines = window.StartDateHint.Text;
                Check(twoLines.Contains('\n')
                    && twoLines.Contains(ukrainian ? "Відтоді ви дозволили фото більшої кількості людей" : "Since then you allowed photos of more people", StringComparison.Ordinal),
                    $"Expected two-line note after allowing more people, got: '{twoLines}'");
                steps.Add("last-import-more-people-note");

                // Restoring Keep out returns to the single line.
                kitBox.SelectedIndex = 1; // Keep out
                await FlushRenderAsync(window);
                Check(!window.StartDateHint.Text.Contains('\n'), $"Expected second line hidden after restoring Keep out, got: '{window.StartDateHint.Text}'");

                // Unticking UseStartDate clears the filter and note for this import only.
                window.UseStartDate.IsChecked = false;
                await FlushRenderAsync(window);
                Check(activeSelection.StartDate == null && window.StartDateHint.Visibility == Visibility.Collapsed,
                    "Expected StartDate cleared and StartDateHint collapsed after unticking UseStartDate");
                await VerifyDateField(window.StartDatePicker, window);
                steps.Add("last-import-user-override");

                window.Close();
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], oneLine, null));
                return 0;
            }

            if (mode == "other-export")
            {
                await FlushRenderAsync(window);
                Check(window.UseStartDate.IsChecked != true && activeSelection.StartDate == null,
                    $"Expected another Takeout folder NOT to auto-set StartDate, got {activeSelection.StartDate}");
                Check(window.OtherExportPanel.Visibility == Visibility.Visible,
                    "Expected OtherExportPanel visible when another Takeout export for this album has a kept day");
                string offer = window.OtherExportNote.Text;
                Check(offer.Contains(ukrainian ? "Інший експорт для цього альбому доходив до" : "Another export for this album went up to", StringComparison.Ordinal),
                    $"Unexpected OtherExportNote text: '{offer}'");
                string btnText = window.UseOtherExportDate.Content?.ToString() ?? "";
                Check(btnText == (ukrainian ? "Почати звідти" : "Start there"),
                    $"Unexpected UseOtherExportDate button label: '{btnText}'");
                steps.Add("other-export-offered");

                Click(window.UseOtherExportDate);
                await WaitUntil(() => activeSelection.StartDate == new DateOnly(2025, 9, 4),
                    "Start there button applied other export date");
                await FlushRenderAsync(window);
                Check(window.UseStartDate.IsChecked == true && activeSelection.StartDate == new DateOnly(2025, 9, 4),
                    $"Expected Start there to set StartDate 2025-09-04, got {activeSelection.StartDate}");
                Check(window.OtherExportPanel.Visibility == Visibility.Collapsed,
                    "Expected OtherExportPanel hidden after clicking Start there");
                steps.Add("other-export-applied");

                // Leave StartDate cleared so a subsequent language check sees the same clean offer.
                window.UseStartDate.IsChecked = false;
                await FlushRenderAsync(window);
                window.Close();
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], offer, null));
                return 0;
            }

            // Step 2: map Takeout labels via real ComboBox controls (first run / full run).
            if (mode is "interrupt-after-1" or "full" or "empty-members" or "dark-theme")
            {
                ConfigurePeopleRules(window, keepOutLabel);
                var protectedRules = activeSelection.Rules.Values.Where(r => r.KeepOut || r.WithOthers).ToArray();
                var matched = activeSelection.Rules.Values.FirstOrDefault(r => r.Include != null && !r.WithOthers &&
                    !r.KeepOut && r.Include.Matches(r.Label) && !r.Include.IsPet);
                if (matched != null)
                {
                    var before = matched.Include;
                    matched.Include = null;
                    window.LabelSearch.Text = "no matching label here";
                    window.IncludeAllLabels.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                    Check(matched.Include == null, "Include all ignored the filter");
                    window.LabelSearch.Clear();
                    window.IncludeAllLabels.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                    Check(matched.Include == before, "Include all did not restore a matching label");
                    Check(protectedRules.All(r => r.KeepOut || r.WithOthers), "Include all changed a protected rule");
                }
            }
            if (mode == "full")
            {
                window.MinimumPicker.SelectedIndex = 1;
                Check(activeSelection.Minimum == 2 && window.MinimumHint.Visibility == Visibility.Visible, "Expected the rule for two people and its hint");
                window.MinimumPicker.SelectedIndex = 0;
                Check(activeSelection.Minimum == 1 && window.MinimumHint.Visibility == Visibility.Collapsed, "Expected the rule for one person without a hint");
                steps.Add("step-2-minimum-picked");
            }
            if (mode == "dark-theme")
            {
                window.CreateMemberPanel.Visibility = Visibility.Visible;
                window.CreateMemberExpander.IsExpanded = true;
                await FlushRenderAsync(window);
                VerifyDarkComboBoxRenderedFace(window.SenderPicker, "SenderPicker");
                VerifyDarkComboBoxRenderedFace(window.NewMemberGroupPicker, "NewMemberGroupPicker");
                var ruleBox = window.Labels.Children.OfType<DockPanel>()
                    .SelectMany(d => d.Children.OfType<ComboBox>()).FirstOrDefault();
                Check(ruleBox != null, "Expected at least one Takeout rule ComboBox on Step 2");
                VerifyDarkComboBoxRenderedFace(ruleBox!, "TakeoutRuleComboBox");
                steps.Add("step-2-dark-comboboxes-verified");
            }
            if (mode == "background-unlabelled")
            {
                Check(window.UnlabelledPanel.Visibility == Visibility.Visible, "Expected UnlabelledPanel visible when unlabelledImport is advertised");
                window.IncludeUnlabelledCheck.IsChecked = true;
                steps.Add("step-2-unlabelled-enabled");
            }
            steps.Add("step-2-rules-configured");

            if (mode is "videos" or "videos-again")
            {
                string result = mode == "videos" ? await ImportPhotosAndVideos(window, steps) : await ChangeWhatToImport(window, steps);
                window.Close();
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], result, null));
                return 0;
            }

            // Step 2 -> Step 3: review photos.
            Click(window.Next);
            await WaitUntil(() => window.CurrentStep == 3 && !window.IsBusy, "Step 3 review visible");
            Check(window.Cards.Children.Count > 0, "Expected photo cards on Step 3");
            steps.Add($"step-3-cards-{window.Cards.Children.Count}");

            if (mode == "dark-theme")
            {
                window.ZoneTools.Visibility = Visibility.Visible;
                window.ZoneTools.IsExpanded = true;
                await FlushRenderAsync(window);
                VerifyDarkComboBoxRenderedFace(window.Filter, "Filter");
                VerifyDarkComboBoxRenderedFace(window.ZonePicker, "ZonePicker");
                await VerifyDateField(window.Date, window);
                steps.Add("step-3-dark-comboboxes-verified");

                // Also verify entering and leaving High Contrast live while Step 3 has selected cards, active step & ComboBox items.
                var res = Application.Current.Resources;
                Theme.Sync(res, forceHighContrast: true);
                await FlushRenderAsync(window);
                CheckHighContrastResources(res);
                await VerifyLiveHighContrastControlsAsync(window);
                Theme.Sync(res, forceHighContrast: false);
                await FlushRenderAsync(window);
                VerifyDarkComboBoxRenderedFace(window.Filter, "FilterAfterHcToggle");
                steps.Add("dark-hc-roundtrip-verified");
                window.Close();
                WriteResult(resultFile, new CheckResult(true, mode, [.. steps], "Dark ComboBox rendered faces, date field and High Contrast contrast verified", null));
                return 0;
            }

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
            Check(window.VideoPanel.Visibility == Visibility.Collapsed && window.VideoPeopleWarning.Visibility == Visibility.Collapsed,
                "Expected video preview and video people warning hidden when videos are not chosen");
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
            string said = window?.Feedback.Text is { Length: > 0 } words ? $"\nThe window said: {words}" : "";
            try { window?.Close(); } catch { }
            WriteResult(resultFile, new CheckResult(false, mode, [.. steps], null, ex + said));
            Console.Error.WriteLine($"UiSelfCheck failed ({mode}): {ex}");
            return 1;
        }
    }

    // "Photos and videos": the search, direct advance without a confirmation box, one tagged photo, the preview warning and the import itself.
    private static async Task<string> ImportPhotosAndVideos(MainWindow window, List<string> steps)
    {
        await WaitUntil(() => !window.IsBusy && window.LongVideosCheck.Visibility == Visibility.Visible, "videos found without a question");
        Check(window.MediaPicker.SelectedIndex == 2, $"Expected to start with photos and videos, got {window.MediaPicker.SelectedIndex}");
        window.MediaPicker.SelectedIndex = 0;
        Check(window.VideoOptions.Visibility == Visibility.Collapsed, "Expected no questions about videos for photos only");
        window.MediaPicker.SelectedIndex = 2;
        await WaitUntil(() => !window.IsBusy && window.LongVideosCheck.Visibility == Visibility.Visible, "videos chosen again");
        steps.Add("step-2-videos-found");
        Check(MainWindow.WhyNoVideos(new(null), false).Contains("Preview 5", StringComparison.Ordinal), "Expected an older album to be named");
        Check(MainWindow.WhyNoVideos(new(null, "FFmpeg is missing."), true) == "FFmpeg is missing.", "Expected the album’s own reason");
        // Preview opens directly without any video confirmation checkbox.
        Click(window.Next);
        await WaitUntil(() => window.CurrentStep == 3 && !window.IsBusy, "Step 3 review visible for videos");
        window.MarkedPhotos.First().Value.IsChecked = true;
        window.Tags.Children.OfType<CheckBox>().First().IsChecked = true;
        Click(window.ApplyCheckedButton);
        Click(window.Next);
        await WaitUntil(() => window.CurrentStep == 4 && !window.IsBusy, "Step 4 with the video preview");
        Check(window.VideoPanel.Visibility == Visibility.Visible && window.VideoReport.Text.Contains(": 2 ·", StringComparison.Ordinal), $"Expected two videos in the preview, got: {window.VideoReport.Text}");
        Check(window.VideoPeopleWarning.Visibility == Visibility.Visible
            && window.VideoPeopleWarning.Text == MainWindow.VideosGoTo(2, window.AlbumAddsVideos),
            $"Expected video people warning for 2 videos, got: '{window.VideoPeopleWarning.Text}'");
        // Nobody may read that every video waits for a person when the album adds sure ones by itself.
        Check(MainWindow.VideosGoTo(2, true).Contains(Strings.Uk ? "Сам альбом додає" : "by itself", StringComparison.Ordinal)
            && !MainWindow.VideosGoTo(2, false).Contains(Strings.Uk ? "Сам альбом додає" : "by itself", StringComparison.Ordinal),
            "The sentence about videos must follow what the album does");
        var apps = window.VideoAppList.Children.OfType<CheckBox>().ToArray();
        Check(window.VideoAppList.Visibility == Visibility.Visible && apps.Length == 2 && apps.All(a => a.IsChecked == true) && Equals(apps[0].Content, "WhatsApp · 1"), "Expected one line for WhatsApp and one for the rest");
        apps[0].IsChecked = false;
        apps[0].RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Primitives.ButtonBase.ClickEvent));
        await WaitUntil(() => window.VideoReport.Text.Contains(": 1 ·", StringComparison.Ordinal), "one video after WhatsApp is taken out");
        Check(window.VideoPeopleWarning.Visibility == Visibility.Visible
            && window.VideoPeopleWarning.Text == MainWindow.VideosGoTo(1, window.AlbumAddsVideos),
            $"Expected video people warning updated for 1 video, got: '{window.VideoPeopleWarning.Text}'");
        var appsAfter = window.VideoAppList.Children.OfType<CheckBox>().ToArray();
        appsAfter[1].IsChecked = false;
        appsAfter[1].RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Primitives.ButtonBase.ClickEvent));
        await WaitUntil(() => window.VideoReport.Text.Contains(": 0 ·", StringComparison.Ordinal), "zero videos after all apps are taken out");
        Check(window.VideoPeopleWarning.Visibility == Visibility.Collapsed, "Expected video people warning hidden when 0 videos are selected");
        appsAfter = window.VideoAppList.Children.OfType<CheckBox>().ToArray();
        appsAfter[1].IsChecked = true;
        appsAfter[1].RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Primitives.ButtonBase.ClickEvent));
        await WaitUntil(() => window.VideoReport.Text.Contains(": 1 ·", StringComparison.Ordinal), "one video restored after re-ticking app");
        Check(window.VideoPeopleWarning.Visibility == Visibility.Visible
            && window.VideoPeopleWarning.Text == MainWindow.VideosGoTo(1, window.AlbumAddsVideos),
            $"Expected video people warning restored for 1 video, got: '{window.VideoPeopleWarning.Text}'");
        Check(window.VideoAppList.Children.OfType<CheckBox>().First().IsChecked == false && window.Next.IsEnabled, "Expected WhatsApp without its tick");
        steps.Add("step-4-video-preview");
        Click(window.Next);
        await WaitUntil(() => window.IsFinished && !window.IsBusy, "photos and videos imported", TimeSpan.FromSeconds(60));
        Check(window.VideoPeopleWarning.Visibility == Visibility.Collapsed, "Expected video people warning hidden after import finishes");
        Check(string.IsNullOrEmpty(window.Feedback.Text), $"Unexpected feedback after videos: '{window.Feedback.Text}'");
        steps.Add("videos-finished");
        return window.Details.Text;
    }

    // A later start: which choice it begins with, and another one for the next start.
    private static async Task<string> ChangeWhatToImport(MainWindow window, List<string> steps)
    {
        await WaitUntil(() => !window.IsBusy && window.LongVideosCheck.Visibility == Visibility.Visible, "the remembered choice");
        string began = window.MediaPicker.SelectedIndex.ToString(CultureInfo.InvariantCulture);
        steps.Add("began-with-" + began);
        window.MediaPicker.SelectedIndex = 1;
        await WaitUntil(() => !window.IsBusy && window.VideoOptions.Visibility == Visibility.Visible, "videos only");
        return began;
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

    private static async Task FlushRenderAsync(Window window)
    {
        window.UpdateLayout();
        await window.Dispatcher.InvokeAsync(() => { }, DispatcherPriority.Render);
        window.UpdateLayout();
    }

    private static double ContrastRatio(Color a, Color b)
    {
        static double Lum(Color c)
        {
            static double Chan(byte v) { double s = v / 255.0; return s <= 0.03928 ? s / 12.92 : Math.Pow((s + 0.055) / 1.055, 2.4); }
            return 0.2126 * Chan(c.R) + 0.7152 * Chan(c.G) + 0.0722 * Chan(c.B);
        }
        double l1 = Lum(a), l2 = Lum(b);
        return (Math.Max(l1, l2) + 0.05) / (Math.Min(l1, l2) + 0.05);
    }

    private static void CheckHighContrastResources(ResourceDictionary res)
    {
        Check(!res.Contains(SystemColors.WindowBrushKey)
            && !res.Contains(SystemColors.WindowTextBrushKey)
            && !res.Contains(SystemColors.ControlBrushKey)
            && !res.Contains(SystemColors.ControlTextBrushKey)
            && !res.Contains(SystemColors.HighlightBrushKey)
            && !res.Contains(SystemColors.HighlightTextBrushKey)
            && !res.Contains(SystemColors.InactiveSelectionHighlightBrushKey)
            && !res.Contains(SystemColors.InactiveSelectionHighlightTextBrushKey),
            "High Contrast must not override any SystemColors brush keys");
        Check(ReferenceEquals(res["PageBg"], SystemColors.WindowBrush)
            && ReferenceEquals(res["InputBg"], SystemColors.WindowBrush)
            && ReferenceEquals(res["Pine"], SystemColors.WindowTextBrush)
            && ReferenceEquals(res["ButtonBg"], SystemColors.ControlBrush)
            && ReferenceEquals(res["ButtonFg"], SystemColors.ControlTextBrush)
            && ReferenceEquals(res["Teal"], SystemColors.HighlightBrush)
            && ReferenceEquals(res["PrimaryFg"], SystemColors.HighlightTextBrush)
            && ReferenceEquals(res["SidebarActiveBg"], SystemColors.HighlightBrush)
            && ReferenceEquals(res["SidebarActiveFg"], SystemColors.HighlightTextBrush)
            && ReferenceEquals(res["PhotoCardSelectedBg"], SystemColors.HighlightBrush)
            && ReferenceEquals(res["PhotoCardSelectedFg"], SystemColors.HighlightTextBrush),
            "High Contrast must bind semantic app tokens (including HighlightText pairs) to live SystemColors brushes");

        (string FgKey, string BgKey)[] hcPairs =
        [
            ("Pine", "PageBg"),
            ("Pine", "InputBg"),
            ("Pine", "PhotoCardBg"),
            ("ButtonFg", "ButtonBg"),
            ("SidebarFg", "SidebarBg"),
            ("SidebarActiveFg", "SidebarActiveBg"),
            ("PhotoCardSelectedFg", "PhotoCardSelectedBg"),
            ("PrimaryFg", "Teal"),
        ];
        foreach (var (fgKey, bgKey) in hcPairs)
        {
            var fg = ((SolidColorBrush)res[fgKey]).Color;
            var bg = ((SolidColorBrush)res[bgKey]).Color;
            double ratio = ContrastRatio(fg, bg);
            Check(ratio >= 4.5, $"High Contrast token pair ({fgKey} on {bgKey}) contrast {ratio:F2}:1 < 4.5:1");
        }
    }

    private static async Task VerifyLiveHighContrastControlsAsync(MainWindow window)
    {
        // Also test a High Contrast Black cyan-highlight scheme (#1AEBFF highlight, #000000 highlight text, #FFFFFF window text)
        // where white WindowText on cyan Highlight would fail at 1.44:1 unless HighlightText is used on all 3 surfaces!
        var res = Application.Current.Resources;
        var hcCyan = new SolidColorBrush(Color.FromRgb(0x1A, 0xEB, 0xFF)); hcCyan.Freeze();
        var hcBlack = new SolidColorBrush(Colors.Black); hcBlack.Freeze();
        var hcWhite = new SolidColorBrush(Colors.White); hcWhite.Freeze();
        res["PageBg"] = res["SidebarBg"] = res["PhotoCardBg"] = res["InputBg"] = hcBlack;
        res["Pine"] = res["SidebarFg"] = hcWhite;
        res["SidebarActiveBg"] = res["PhotoCardSelectedBg"] = hcCyan;
        res["SidebarActiveFg"] = res["PhotoCardSelectedFg"] = hcBlack;
        await FlushRenderAsync(window);

        // 1. Active sidebar step Border & TextBlock contrast.
        var activeStep = window.Steps.Children.OfType<Border>().ElementAt(window.CurrentStep);
        var activeStepText = (TextBlock)activeStep.Child;
        double stepRatio = ContrastRatio(((SolidColorBrush)activeStepText.Foreground).Color, ((SolidColorBrush)activeStep.Background).Color);
        Check(stepRatio >= 4.5, $"High Contrast active sidebar step contrast {stepRatio:F2}:1 < 4.5:1");

        // 2. Selected photo card Border, TextElement.Foreground, and CheckBox.Foreground contrast.
        var selectedCard = window.Cards.Children.OfType<Border>()
            .FirstOrDefault(b => ReferenceEquals(b.Background, hcCyan));
        Check(selectedCard != null, "Expected at least one selected photo card on Step 3");
        var cardBg = ((SolidColorBrush)selectedCard!.Background).Color;
        var cardTextFg = ((SolidColorBrush)TextElement.GetForeground(selectedCard)).Color;
        var cardCheck = ((StackPanel)selectedCard.Child).Children.OfType<CheckBox>().First();
        var cardCheckFg = ((SolidColorBrush)cardCheck.Foreground).Color;
        Check(ContrastRatio(cardTextFg, cardBg) >= 4.5 && ContrastRatio(cardCheckFg, cardBg) >= 4.5,
            $"High Contrast selected photo card text/checkbox contrast < 4.5:1 (text={ContrastRatio(cardTextFg, cardBg):F2}, check={ContrastRatio(cardCheckFg, cardBg):F2})");

        // 3. Selected ComboBoxItem inside Filter dropdown.
        window.Filter.IsDropDownOpen = true;
        await FlushRenderAsync(window);
        var selectedItem = window.Filter.ItemContainerGenerator.ContainerFromIndex(window.Filter.SelectedIndex) as ComboBoxItem;
        Check(selectedItem != null && selectedItem.IsSelected, "Expected selected ComboBoxItem in Filter");
        var itemBd = FindDescendant<Border>(selectedItem!);
        Check(itemBd != null, "Expected Border inside ComboBoxItem template");
        double itemRatio = ContrastRatio(((SolidColorBrush)selectedItem!.Foreground).Color, ((SolidColorBrush)itemBd!.Background).Color);
        window.Filter.IsDropDownOpen = false;
        Check(itemRatio >= 4.5, $"High Contrast selected ComboBoxItem contrast {itemRatio:F2}:1 < 4.5:1");

        // Restore real system High Contrast bindings after the cyan simulation.
        Theme.Sync(res, forceHighContrast: true);
        await FlushRenderAsync(window);
    }

    private static T? FindDescendant<T>(DependencyObject root) where T : DependencyObject
    {
        int n = VisualTreeHelper.GetChildrenCount(root);
        for (int i = 0; i < n; i++)
        {
            var child = VisualTreeHelper.GetChild(root, i);
            if (child is T match) return match;
            if (FindDescendant<T>(child) is { } nested) return nested;
        }
        return null;
    }

    private static void VerifyDarkComboBoxRenderedFace(ComboBox box, string label)
    {
        box.UpdateLayout();
        int w = (int)Math.Ceiling(box.ActualWidth);
        int h = (int)Math.Ceiling(box.ActualHeight);
        Check(box.IsVisible && w >= 40 && h >= 20, $"Expected '{label}' visible with non-zero bounds, got {w}x{h}");

        // Draw via VisualBrush at (0,0) so non-zero parent panel offsets (e.g. WrapPanel / DockPanel) never clip outside the bitmap!
        var dv = new DrawingVisual();
        using (var dc = dv.RenderOpen())
        {
            dc.DrawRectangle(new VisualBrush(box) { Stretch = Stretch.Fill }, null, new Rect(0, 0, w, h));
        }
        var rtb = new RenderTargetBitmap(w, h, 96, 96, PixelFormats.Pbgra32);
        rtb.Render(dv);
        byte[] pixels = new byte[w * h * 4];
        rtb.CopyPixels(pixels, w * 4, 0);

        // Find the dominant (modal) face colour across the closed ComboBox interior, excluding border & right chevron.
        var counts = new Dictionary<uint, int>();
        int xStart = 4, xEnd = Math.Max(xStart + 4, w - 30);
        int yStart = 4, yEnd = Math.Max(yStart + 4, h - 4);
        for (int y = yStart; y < yEnd; y++)
        {
            for (int x = xStart; x < xEnd; x++)
            {
                int idx = (y * w + x) * 4;
                byte b = pixels[idx], g = pixels[idx + 1], r = pixels[idx + 2], a = pixels[idx + 3];
                if (a < 240) continue;
                uint packed = ((uint)r << 16) | ((uint)g << 8) | b;
                counts[packed] = counts.GetValueOrDefault(packed) + 1;
            }
        }
        Check(counts.Count > 0, $"Rendered '{label}' had no opaque interior pixels");
        uint modal = counts.OrderByDescending(kv => kv.Value).First().Key;
        var faceColor = Color.FromRgb((byte)(modal >> 16), (byte)(modal >> 8), (byte)modal);
        var fgColor = (box.Foreground as SolidColorBrush)?.Color
            ?? throw new InvalidOperationException($"Expected SolidColorBrush Foreground on '{label}'");

        static double Lum(Color c)
        {
            static double Chan(byte v) { double s = v / 255.0; return s <= 0.03928 ? s / 12.92 : Math.Pow((s + 0.055) / 1.055, 2.4); }
            return 0.2126 * Chan(c.R) + 0.7152 * Chan(c.G) + 0.0722 * Chan(c.B);
        }
        double faceLum = Lum(faceColor);
        double contrast = ContrastRatio(faceColor, fgColor);
        Check(faceLum < 0.08 && contrast >= 4.5,
            $"Closed ComboBox '{label}' in Dark mode rendered face #{faceColor.R:X2}{faceColor.G:X2}{faceColor.B:X2} (lum={faceLum:F3}) against fg #{fgColor.R:X2}{fgColor.G:X2}{fgColor.B:X2} (contrast={contrast:F2}:1)");
    }

    private static void WriteResult(string? path, CheckResult result)
    {
        if (string.IsNullOrWhiteSpace(path)) return;
        string? dir = Path.GetDirectoryName(path);
        if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
        File.WriteAllText(path, JsonSerializer.Serialize(result, new JsonSerializerOptions(JsonSerializerDefaults.Web) { WriteIndented = true }));
    }
}
