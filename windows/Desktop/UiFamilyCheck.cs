using System.IO;
using System.Net.Http;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Interop;
using System.Windows.Media;
using OurDays.Import;

namespace OurDays.Desktop;

/// Verifies Step 9 Fluent Family page (empty album, Include all -> Group hint, bulk apply,
/// Send names for approval, Back persistence of sent names, Refresh after admin approval ->
/// folded automatic matches "One new name", Show/Hide, High Contrast 200% DPI, and Choose media handoff).
internal static partial class UiSelfCheck
{
    private static async Task<string> VerifyFamilyUiAsync(
        MainWindow classicWindow, string url, string folder, string stateDir, string? shotsDir, string themeTag, List<string> steps)
    {
        classicWindow.Hide();

        string famStateDir = Path.Combine(stateDir, "family-" + themeTag);
        Directory.CreateDirectory(famStateDir);
        var window = new MainWindow(famStateDir, () => folder, enableNewUi: true)
        {
            ComputerNameOverride = "FamilyPC"
        };
        window.Show();
        try
        {
            await WaitUntil(() => window.NewEntryHost.Visibility == Visibility.Visible && window.EntryView != null && window.FamilyView != null,
                "Fluent entry and family views loaded");
            var entryView = window.EntryView!;
            var entry = window.EntryState!;
            var famView = window.FamilyView!;
            var fam = window.FamilyState!;
            await FlushRenderAsync(window);

            // 1. Scan fictional Takeout export and connect to the empty suggest-capable album.
            await window.ScanInEntryAsync(EntrySourceKind.Takeout, folder);
            await WaitUntil(() => entry.Page == EntryPage.Code, "Takeout scan advanced to Code");
            entryView.EntryAddressInput.Text = url;
            await window.ConnectInEntryAsync(allowRetryWhenUnreachable: true);
            await WaitUntil(() => entry.IsConnected, "Connected to empty Willow family album");
            Click(entryView.PrimaryButton);
            await WaitUntil(() => entry.Page == EntryPage.Family && ReferenceEquals(window.NewEntryHost.Content, famView),
                "Entered Fluent Family page");
            await FlushRenderAsync(window);

            // 2. Verify empty album state, HeadingLevel1, Back on left, and Include all -> Group next action.
            Check(AutomationProperties.GetHeadingLevel(famView.TitleText) == AutomationHeadingLevel.Level1,
                "Family TitleText must expose HeadingLevel Level1");
            Check(!famView.ChooseMediaButton.IsEnabled && famView.VisibleRowsPanel.Children.Count == 5,
                $"Expected 5 visible rows with Choose media disabled, got {famView.VisibleRowsPanel.Children.Count}");
            VerifyFamilyBounds(famView, $"empty-{themeTag}");

            Click(famView.IncludeAllButton);
            await WaitUntil(() => famView.NextActionButton.Visibility == Visibility.Visible,
                "Include all on empty album must show clickable Group next-action link");
            Check(fam.NextAction()?.Kind == FamilyNextKind.Group && !famView.ChooseMediaButton.IsEnabled,
                $"Include all must lead to Group next step, got {fam.NextAction()}");
            steps.Add("family-include-all-verified");

            // 3. Reset neutral and configure Lia/Mira (Family), Theo (Relative), Alex (Keep out), Robin (Leave for now).
            fam.Apply(FamilyChoice.LeaveForNow, ["Lia", "Mira", "Theo", "Alex", "Robin"], individual: true);
            fam.SetMarked("Lia", true);
            fam.SetMarked("Mira", true);
            fam.BulkChoice = FamilyChoice.Family;
            famView.Sync();
            await FlushRenderAsync(window);
            Click(famView.BulkApplyButton);
            await WaitUntil(() => fam.RequestedGroup("Lia") == "family" && fam.RequestedGroup("Mira") == "family",
                "Bulk apply set Lia and Mira to Family");

            fam.Apply(FamilyChoice.Relative, ["Theo"], individual: true);
            fam.Apply(FamilyChoice.KeepOut, ["Alex"], individual: true);
            // Mark Lia & Mira again purely for the visual multi-select state matching Win-people.png, then verify bulk Keep out safety.
            fam.SetMarked("Lia", true);
            fam.SetMarked("Mira", true);
            famView.Sync();
            await FlushRenderAsync(window);
            Check(fam.NextAction()?.Kind == FamilyNextKind.Send && famView.SendNamesButton.IsEnabled,
                "Grouped names must point to Send and enable Send names for approval");
            VerifyFamilyBounds(famView, $"people-{themeTag}");
            if (themeTag == "hc")
                await VerifyFamily200DpiAsync(window, famView, shotsDir, steps);
            else
                await TakeConnectShot(window, shotsDir, $"step9-people-{themeTag}");
            fam.SetMarked("Lia", false);
            fam.SetMarked("Mira", false);
            famView.Sync();
            steps.Add("family-people-verified");

            // 4. Send names for approval -> Send becomes quiet, Refresh becomes primary, single-line Refresh link, Back persistence (#832).
            Click(famView.SendNamesButton);
            await WaitUntil(() => !fam.Busy && fam.SentNames.Count == 3 && fam.NextAction()?.Kind == FamilyNextKind.Refresh,
                "Send names for approval persisted 3 sent names and pointed to Refresh");
            await FlushRenderAsync(window);
            Check(!famView.SendNamesButton.IsEnabled && famView.RefreshAlbumButton.IsEnabled && famView.RefreshAlbumButton.Style != null,
                "After sending list, Send names must become quiet and Refresh must be the main button");
            Check(famView.NextActionText.ActualHeight < 34,
                $"Shorter Refresh link should stay on one line, got height {famView.NextActionText.ActualHeight:F1}");
            VerifyFamilyBounds(famView, $"approval-{themeTag}");
            if (themeTag == "light")
            {
                await TakeConnectShot(window, shotsDir, $"step9-approval-{themeTag}");
                famView.ApprovalCard.BringIntoView();
                await FlushRenderAsync(window);
                await TakeConnectShot(window, shotsDir, $"step9-approval-card-{themeTag}");
                famView.BodyScroll.ScrollToTop();
                await FlushRenderAsync(window);
            }

            // Go Back to Code, then Continue back to Family -> SentNames MUST stay sent!
            Click(famView.BackButton);
            await WaitUntil(() => entry.Page == EntryPage.Code && entry.IsConnected,
                "Back from Family returned to connected Code");
            Click(entryView.PrimaryButton);
            await WaitUntil(() => entry.Page == EntryPage.Family && ReferenceEquals(window.NewEntryHost.Content, famView),
                "Returned to Family from Code");
            await FlushRenderAsync(window);
            Check(fam.SentNames.Count == 3 && fam.NextAction()?.Kind == FamilyNextKind.Refresh,
                $"Sent names must survive Back (count={fam.SentNames.Count}, next={fam.NextAction()})");
            // Editing a submitted group re-enables the action as "Replace pending list"; restoring makes it quiet again.
            fam.Apply(FamilyChoice.Family, ["Theo"], individual: true);
            famView.Sync();
            Check(famView.SendNamesButton.IsEnabled
                && string.Equals(famView.SendNamesButton.Content?.ToString(), Strings.T("Replace pending list", "Замінити список"), StringComparison.Ordinal),
                $"Editing submitted group must show enabled Replace pending list, got '{famView.SendNamesButton.Content}'");
            fam.Apply(FamilyChoice.Relative, ["Theo"], individual: true);
            famView.Sync();
            Check(!famView.SendNamesButton.IsEnabled && famView.RefreshAlbumButton.Style != null,
                "Restoring original group must make Send quiet and Refresh primary again");
            steps.Add("family-back-persists-sent-verified");

            // 5. Simulate admin approving Lia, Mira, Theo, Alex -> Refresh -> folded matches "One new name" (Win-matches).
            using (var http = new HttpClient())
            {
                using var resp = await http.PostAsync(new Uri(new Uri(url), "__test/approve-four"), null);
                Check(resp.IsSuccessStatusCode, $"Failed to trigger test approval: {resp.StatusCode}");
            }
            Click(famView.RefreshAlbumButton);
            await WaitUntil(() => !fam.Busy && famView.FoldedCard.Visibility == Visibility.Visible && famView.ChooseMediaButton.IsEnabled,
                "Refresh matched 4 approved names, folded them, and enabled Choose media");
            await FlushRenderAsync(window);
            Check(famView.VisibleRowsPanel.Children.Count == 1,
                $"Expected only Robin visible above folded card, got {famView.VisibleRowsPanel.Children.Count}");
            VerifyFamilyBounds(famView, $"matches-{themeTag}");
            await TakeConnectShot(window, shotsDir, $"step9-matches-{themeTag}");

            // Expand and collapse folded matches card.
            Click(famView.ShowMatchedButton);
            await WaitUntil(() => famView.FoldedRowsPanel.Visibility == Visibility.Visible && famView.FoldedRowsPanel.Children.Count >= 4,
                "Show expanded folded matched rows");
            await FlushRenderAsync(window);
            VerifyFamilyBounds(famView, $"matches-expanded-{themeTag}");
            Click(famView.ShowMatchedButton);
            await WaitUntil(() => famView.FoldedRowsPanel.Visibility == Visibility.Collapsed,
                "Hide collapsed folded matched rows");
            steps.Add("family-matches-folded-verified");

            // 6. Choose media advances cleanly to Step 4 (Fluent Media page).
            Click(famView.ChooseMediaButton);
            await WaitUntil(() => entry.Page == EntryPage.Media && ReferenceEquals(window.NewEntryHost.Content, window.MediaView),
                "Choose media advanced to Fluent Media page");
            steps.Add("family-choose-media-verified");

            return $"Step 9 Fluent family ({themeTag}, {(Strings.Uk ? "UK" : "EN")}) verified";
        }
        finally
        {
            window.Close();
        }
    }

    private static async Task VerifyFamily200DpiAsync(MainWindow window, ImportFamilyView view, string? shotsDir, List<string> steps)
    {
        var source = PresentationSource.FromVisual(window) as HwndSource
            ?? throw new InvalidOperationException("Expected HwndSource for family 200% DPI check");
        IntPtr hwnd = source.Handle;
        Check(GetWindowRect(hwnd, out NativeRect rect100), "GetWindowRect failed for family 200% check");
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
                $"Expected 200% scale (2.0) on Family page, got {dpi200.DpiScaleX:F2}x{dpi200.DpiScaleY:F2}");

            window.Height = 540;
            await FlushRenderAsync(window);
            VerifyFamilyBounds(view, "people-hc-200");
            await TakeConnectShot(window, shotsDir, "step9-people-hc-200");
            steps.Add("family-hc-200-verified");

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

    private static void VerifyFamilyBounds(ImportFamilyView view, string tag)
    {
        double w = view.ActualWidth, h = view.ActualHeight;
        Check(w >= 720 && h >= 480, $"Unexpected family view size at {tag}: {w:F1}x{h:F1}");

        Rect Bounds(FrameworkElement el, string name)
        {
            Check(el.IsVisible && el.ActualWidth > 0 && el.ActualHeight > 0,
                $"Family control '{name}' not visible or zero-sized at {tag}");
            Point origin = el.TransformToAncestor(view).Transform(new Point(0, 0));
            var r = new Rect(origin, new Size(el.ActualWidth, el.ActualHeight));
            Check(r.Left >= -1 && r.Top >= -1 && r.Right <= w + 1.5 && r.Bottom <= h + 1.5,
                $"Family control '{name}' clipped outside {w:F1}x{h:F1} at {tag}: {r}");
            return r;
        }

        Bounds(view.StatusLine, "StatusLine");
        Bounds(view.OptionsButton, "OptionsButton");
        Bounds(view.TitleText, "TitleText");
        Rect back = Bounds(view.BackButton, "BackButton");
        Rect choose = Bounds(view.ChooseMediaButton, "ChooseMediaButton");
        Check(back.Right < choose.Left, $"BackButton must stay on the left of ChooseMediaButton at {tag}: {back} vs {choose}");

        if (view.NextActionButton.IsVisible)
        {
            Rect next = Bounds(view.NextActionButton, "NextActionButton");
            Check(back.Right < next.Left && next.Right <= choose.Left + 1.0,
                $"NextActionButton overlapped footer buttons at {tag}: back={back} next={next} choose={choose}");
        }
        else if (view.GuidanceText.IsVisible && !string.IsNullOrEmpty(view.GuidanceText.Text))
        {
            Rect g = Bounds(view.GuidanceText, "GuidanceText");
            Check(back.Right < g.Left && g.Right <= choose.Left + 1.0,
                $"GuidanceText overlapped footer buttons at {tag}: back={back} g={g} choose={choose}");
        }
    }
}
