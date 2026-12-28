using System.IO;
using System.Net;
using System.Net.Http;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;
using OurDays.Import;

namespace OurDays.Desktop;

/// Verifies Step 8 Fluent entry pages (Source, FolderConfirm, Denied, Code, Unreachable, Connected/SameLibrary)
/// across Light, Dark, High Contrast, 200% DPI, Larger text, keyboard/screen-reader accessibility, EN + UK,
/// and saves PNG screenshots to --shots-dir for visual review.
internal static partial class UiSelfCheck
{
    private static async Task<string> VerifyEntryUiAsync(
        MainWindow classicWindow, string url, string folder, string stateDir, string? shotsDir, string themeTag, List<string> steps)
    {
        // 1. Default launch without --new-ui MUST keep NewEntryHost collapsed (switch OFF by default).
        Check(!classicWindow.NewUiEnabled && classicWindow.NewEntryHost.Visibility == Visibility.Collapsed,
            "Default launch without --new-ui must stay on classic UI");
        steps.Add("default-switch-off-verified");

        string entryStateDir = Path.Combine(stateDir, "entry-" + themeTag);
        Directory.CreateDirectory(entryStateDir);
        var window = new MainWindow(entryStateDir, () => folder, enableNewUi: true)
        {
            ComputerNameOverride = "FamilyPC"
        };
        try
        {
            window.Show();
            await WaitUntil(() => window.IsLoaded && window.NewEntryHost.Visibility == Visibility.Visible,
                "Fluent entry view loaded");
            var view = window.EntryView ?? throw new InvalidOperationException("Expected EntryView");
            var st = window.EntryState ?? throw new InvalidOperationException("Expected EntryState");
            await FlushRenderAsync(window);

            // 2. Source page (Win-source): verify layout, Fluent controls, accessibility, and capture screenshot.
            Check(st.Page == EntryPage.Source && !view.PrimaryButton.IsEnabled,
                "Source page must start with Continue disabled");
            Check(!view.StatusLine.Text.Contains("Not connected", StringComparison.OrdinalIgnoreCase)
                && !view.StatusLine.Text.Contains("Без під’єднання", StringComparison.OrdinalIgnoreCase),
                $"First page must not show 'Not connected with a code': '{view.StatusLine.Text}'");
            Check(AutomationProperties.GetHeadingLevel(view.TitleText) == AutomationHeadingLevel.Level1,
                "TitleText must expose HeadingLevel Level1 for screen readers");
            Check(!string.IsNullOrWhiteSpace(AutomationProperties.GetName(view.OptionsButton)),
                "OptionsButton must have an accessible Name");
            VerifyEntryBounds(window, view, $"source-{themeTag}");
            steps.Add("entry-source-verified");

            if (themeTag == "hc")
            {
                await VerifyEntry200DpiAsync(window, view, shotsDir, steps);
            }
            else
            {
                await TakeConnectShot(window, shotsDir, $"step8-source-{themeTag}");
            }

            // Larger text option must reflow without clipping.
            st.LargeText = true;
            view.Sync();
            await FlushRenderAsync(window);
            Check(view.FontSize >= 18.5, $"Expected Larger text FontSize >= 18.5, got {view.FontSize}");
            VerifyEntryBounds(window, view, $"source-large-{themeTag}");
            st.LargeText = false;
            view.Sync();
            await FlushRenderAsync(window);
            steps.Add("entry-larger-text-verified");

            // 2b. Reading state: indeterminate progress + non-primary Stop button.
            st.BeginScan(EntrySourceKind.Folder, Path.Combine(stateDir, "Winter walks"));
            st.StatusText = Strings.T("Scanning · 120 photos", "Сканування · 120 фото");
            view.Sync();
            await FlushRenderAsync(window);
            Check(st.Page == EntryPage.Reading
                && view.ReadingPanel.Visibility == Visibility.Visible
                && view.PrimaryButton.Visibility == Visibility.Collapsed
                && view.StopButton.IsVisible,
                "Reading page must show progress and non-primary Stop button");
            VerifyEntryBounds(window, view, $"reading-{themeTag}");
            if (themeTag == "light")
                await TakeConnectShot(window, shotsDir, $"step8-reading-{themeTag}");
            st.FinishScanCancelled();
            view.Sync();
            await FlushRenderAsync(window);
            steps.Add("entry-reading-verified");

            // 3. Unlabelled photo folder -> FolderConfirm (Win-folder) -> checkbox gate -> Code.
            string folderDir = Path.Combine(stateDir, "Winter walks");
            Directory.CreateDirectory(folderDir);
            foreach (string src in Directory.GetFiles(folder, "*.jpg"))
                File.Copy(src, Path.Combine(folderDir, Path.GetFileName(src)), overwrite: true);

            await window.ScanInEntryAsync(EntrySourceKind.Folder, folderDir);
            await FlushRenderAsync(window);
            Check(st.Page == EntryPage.FolderConfirm && !view.PrimaryButton.IsEnabled,
                $"Expected FolderConfirm with disabled primary button, got {st.Page}");
            VerifyEntryBounds(window, view, $"folder-{themeTag}");
            if (themeTag == "light")
                await TakeConnectShot(window, shotsDir, $"step8-folder-{themeTag}");

            view.FolderCheckedBox.IsChecked = true;
            await FlushRenderAsync(window);
            Check(view.PrimaryButton.IsEnabled, "Checking folder confirmation must enable Connect to album…");
            Click(view.PrimaryButton);
            await WaitUntil(() => st.Page == EntryPage.Code, "FolderConfirm advanced to Code");
            await FlushRenderAsync(window);
            steps.Add("entry-folder-confirm-verified");

            // 4. Denied state (Win-denied) preserves folder name and returns to Source on Back (on the left).
            st.FinishScanDenied();
            view.Sync();
            await FlushRenderAsync(window);
            Check(st.Page == EntryPage.Denied && view.PrimaryButton.IsEnabled && view.BackButton.IsVisible,
                "Denied page must show Choose folder… and Back on the left");
            VerifyEntryBounds(window, view, $"denied-{themeTag}");
            if (themeTag == "light")
                await TakeConnectShot(window, shotsDir, $"step8-denied-{themeTag}");
            Click(view.BackButton);
            await WaitUntil(() => st.Page == EntryPage.Source, "Back from Denied returned to Source");
            steps.Add("entry-denied-verified");

            // 5. Code page (Win-code): address & 12-digit validation + Unreachable (Win-error) + Connected/SameLibrary.
            await window.ScanInEntryAsync(EntrySourceKind.Folder, folderDir);
            view.FolderCheckedBox.IsChecked = true;
            Click(view.PrimaryButton);
            await WaitUntil(() => st.Page == EntryPage.Code, "Re-entered Code page");

            view.EntryAddressInput.Text = url;
            view.EntryCodeInput.Password = "1234-56";
            await FlushRenderAsync(window);
            Check(!view.PrimaryButton.IsEnabled, "Partial 12-digit code must disable Connect");
            view.EntryCodeInput.Password = "1234-5678-9012";
            await FlushRenderAsync(window);
            Check(view.PrimaryButton.IsEnabled, "Valid address and 12-digit code must enable Connect");
            VerifyEntryBounds(window, view, $"code-{themeTag}");
            await TakeConnectShot(window, shotsDir, $"step8-code-{themeTag}");
            steps.Add("entry-code-validation-verified");

            // Unreachable error view (Win-error)
            st.FinishConnectUnreachable();
            view.Sync();
            await FlushRenderAsync(window);
            Check(view.UnreachableCard.Visibility == Visibility.Visible
                && !view.PrimaryButton.IsEnabled && view.SecondaryButton.IsEnabled,
                "Unreachable page must show warning card, disabled Match names, and enabled Review locally");
            VerifyEntryBounds(window, view, $"error-{themeTag}");
            if (themeTag == "light")
                await TakeConnectShot(window, shotsDir, $"step8-error-{themeTag}");
            steps.Add("entry-unreachable-verified");

            // Connect with simulated encrypted wire to verify Connected + SameLibrary + handoff to classic Step 3.
            string albumId = "paper-coast-ui";
            var json = new JsonSerializerOptions(JsonSerializerDefaults.Web);
            byte[] secret = ConnectCode.Secret(ConnectCheckCode, albumId, ConnectCheckCertMark);
            var members = new[]
            {
                new Member("mira", "Mira", ["Mira"], "person"),
                new Member("leo", "Leo", ["Leo"], "person")
            };
            var secureInfo = new AlbumInfo(2, "Willow family", members, AlbumId: albumId, Generation: 1765770000123456L,
                RecordsSenders: true, People: 1, Secure: new SecurePort(8780));
            var limits = new Limits(true, true, true, 40_000_000, 300, ["jpeg", "png", "heic", "webp"]);
            object historyReply = new
            {
                member = "mira",
                libraries = new object[]
                {
                    new
                    {
                        source = "windows-folder",
                        library = "old-pc-lib",
                        photos = new { from = (string?)null, to = "2025-12-01" },
                        videos = (object?)null,
                        members = new[] { "mira" },
                        minimum = 1
                    }
                }
            };
            WireReply JsonWire(object payload, HttpStatusCode status = HttpStatusCode.OK) =>
                new(JsonSerializer.SerializeToUtf8Bytes(payload, json), status, ConnectCheckCertMark);

            window.ConnectTestWire = _ => async (req, _) =>
            {
                string path = req.RequestUri!.AbsolutePath;
                if (path == "/api/import/info") return JsonWire(secureInfo);
                if (path == "/api/uploads/status") return JsonWire(limits);
                if (path == "/api/import/history")
                    return req.Method == HttpMethod.Get ? JsonWire(historyReply) : JsonWire(new { });
                if (path == "/api/import/connect")
                {
                    using var doc = JsonDocument.Parse(await req.Content!.ReadAsStringAsync());
                    string hash = doc.RootElement.GetProperty("keyHash").GetString()!;
                    string proof = doc.RootElement.GetProperty("proof").GetString()!;
                    if (!string.Equals(proof, ConnectCode.AppProof(secret, hash), StringComparison.Ordinal))
                        return JsonWire(new { code = "code", error = "Wrong code" }, HttpStatusCode.Forbidden);
                    string albumProof = ConnectCode.Hex(HMACSHA256.HashData(
                        secret, Encoding.UTF8.GetBytes($"album\n{hash}\n{ConnectCheckConnId}\nmira")));
                    return JsonWire(new { connection = ConnectCheckConnId, member = "mira", proof = albumProof }, HttpStatusCode.Created);
                }
                return JsonWire(new { error = "Not found" }, HttpStatusCode.NotFound);
            };

            view.EntryAddressInput.Text = url;
            st.EditCode();
            view.Sync();
            view.EntryCodeInput.Password = ConnectCheckCode;
            await window.ConnectInEntryAsync(allowRetryWhenUnreachable: true);
            await FlushRenderAsync(window);
            Check(st.IsConnected && st.ConnectedPerson?.Id == "mira"
                && view.EntrySameLibraryCard.Visibility == Visibility.Visible
                && !view.PrimaryButton.IsEnabled,
                $"Connected state with offered library must show SameLibrary card and hold Continue (connected={st.IsConnected}, person={st.ConnectedPerson?.Id}, offered={st.OfferedLibrary?.Library}, problem={st.Problem})");
            VerifyEntryBounds(window, view, $"connected-{themeTag}");
            if (themeTag == "light")
                await TakeConnectShot(window, shotsDir, $"step8-connected-{themeTag}");

            Click(view.EntrySameLibraryYesButton);
            await WaitUntil(() => view.EntrySameLibraryCard.Visibility == Visibility.Collapsed, "SameLibrary card answered Yes");
            await FlushRenderAsync(window);
            Check(view.EntrySameLibraryCard.Visibility == Visibility.Collapsed && view.PrimaryButton.IsEnabled,
                "Answering SameLibrary Yes must enable Continue");
            Click(view.PrimaryButton);
            await WaitUntil(() => st.Page == EntryPage.Family && ReferenceEquals(window.NewEntryHost.Content, window.FamilyView),
                "Continue from connected Code advanced to Fluent Family page");
            steps.Add("entry-connected-handoff-verified");

            return $"Step 8 Fluent entry ({themeTag}, {(Strings.Uk ? "UK" : "EN")}) verified";
        }
        finally
        {
            window.Close();
        }
    }

    private static async Task VerifyEntry200DpiAsync(MainWindow window, ImportEntryView view, string? shotsDir, List<string> steps)
    {
        var source = PresentationSource.FromVisual(window) as HwndSource
            ?? throw new InvalidOperationException("Expected HwndSource for 200% DPI check");
        IntPtr hwnd = source.Handle;
        Check(GetWindowRect(hwnd, out NativeRect rect100), "GetWindowRect failed for entry 200% check");
        double h100 = window.ActualHeight;

        IntPtr ExpandTrack(IntPtr h, int msg, IntPtr wp, IntPtr lp, ref bool handled)
        {
            if (msg == WmGetMinMaxInfo)
            {
                var mmi = Marshal.PtrToStructure<NativeMinMaxInfo>(lp);
                mmi.PtMaxTrackSize.X = Math.Max(mmi.PtMaxTrackSize.X, 3200);
                mmi.PtMaxTrackSize.Y = Math.Max(mmi.PtMaxTrackSize.Y, 2200);
                Marshal.StructureToPtr(mmi, lp, false);
            }
            return IntPtr.Zero;
        }

        source.AddHook(ExpandTrack);
        try
        {
            var rect200 = new NativeRect
            {
                Left = rect100.Left,
                Top = rect100.Top,
                Right = rect100.Left + rect100.Width * 2,
                Bottom = rect100.Top + rect100.Height * 2,
            };
            SendMessage(hwnd, WmDpiChanged, new IntPtr((192 << 16) | 192), ref rect200);
            await FlushRenderAsync(window);
            DpiScale dpi200 = VisualTreeHelper.GetDpi(window);
            Check(Math.Abs(dpi200.DpiScaleX - 2.0) < 0.02 && Math.Abs(dpi200.DpiScaleY - 2.0) < 0.02,
                $"Expected 200% scale (2.0) after WM_DPICHANGED, got {dpi200.DpiScaleX:F2}x{dpi200.DpiScaleY:F2}");

            // Check typical 1080p work-area height at 200% scaling (~540 DIPs) keeps footer & buttons in view.
            window.Height = 540;
            await FlushRenderAsync(window);
            VerifyEntryBounds(window, view, "source-hc-200");
            await TakeConnectShot(window, shotsDir, "step8-source-hc-200");
            steps.Add("entry-hc-200-verified");

            window.Height = h100;
            var backRect = rect100;
            SendMessage(hwnd, WmDpiChanged, new IntPtr((96 << 16) | 96), ref backRect);
            await FlushRenderAsync(window);
        }
        finally
        {
            source.RemoveHook(ExpandTrack);
        }
    }

    private static void VerifyEntryBounds(MainWindow window, ImportEntryView view, string tag)
    {
        double w = view.ActualWidth, h = view.ActualHeight;
        Check(w >= 720 && h >= 480, $"Unexpected entry view size at {tag}: {w:F1}x{h:F1}");

        Rect Bounds(FrameworkElement el, string name)
        {
            Check(el.IsVisible && el.ActualWidth > 0 && el.ActualHeight > 0,
                $"Entry control '{name}' not visible or zero-sized at {tag}");
            Point origin = el.TransformToAncestor(view).Transform(new Point(0, 0));
            var r = new Rect(origin, new Size(el.ActualWidth, el.ActualHeight));
            Check(r.Left >= -1 && r.Top >= -1 && r.Right <= w + 1.5 && r.Bottom <= h + 1.5,
                $"Entry control '{name}' clipped outside {w:F1}x{h:F1} at {tag}: {r}");
            return r;
        }

        Bounds(view.StatusLine, "StatusLine");
        Bounds(view.OptionsButton, "OptionsButton");
        Bounds(view.TitleText, "TitleText");
        if (view.BackButton.IsVisible)
        {
            Rect b = Bounds(view.BackButton, "BackButton");
            if (view.PrimaryButton.IsVisible)
            {
                Rect p = Bounds(view.PrimaryButton, "PrimaryButton");
                Check(b.Right < p.Left, $"BackButton must stay on the left of PrimaryButton at {tag}: {b} vs {p}");
            }
        }
        if (view.PrimaryButton.IsVisible) Bounds(view.PrimaryButton, "PrimaryButton");
        if (view.SecondaryButton.IsVisible) Bounds(view.SecondaryButton, "SecondaryButton");
        if (view.StopButton.IsVisible) Bounds(view.StopButton, "StopButton");
        if (view.GuidanceText.IsVisible && !string.IsNullOrEmpty(view.GuidanceText.Text))
        {
            Rect g = Bounds(view.GuidanceText, "GuidanceText");
            FrameworkElement rightNeighbor = view.SecondaryButton.IsVisible ? view.SecondaryButton : view.PrimaryButton;
            if (rightNeighbor.IsVisible)
            {
                Rect r = Bounds(rightNeighbor, rightNeighbor.Name);
                Check(g.Right <= r.Left + 1.0, $"GuidanceText overlapped {rightNeighbor.Name} at {tag}: {g} vs {r}");
            }
        }
    }
}
