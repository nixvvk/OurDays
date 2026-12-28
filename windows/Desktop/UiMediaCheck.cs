using System.IO;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Interop;
using System.Windows.Media;
using OurDays.Import;

namespace OurDays.Desktop;

/// Verifies Step 10 Fluent Media & Check pages (Win-media, Win-check, Win-checking-later):
/// media picker, expandable Dates & People/Rules cards, single progress bar, non-primary Stop
/// keeping choices & saved answers, "Review selection now" while long check runs, and 200% DPI HC.
internal static partial class UiSelfCheck
{
    private static async Task<string> VerifyMediaUiAsync(
        MainWindow classicWindow, string url, string folder, string stateDir, string? shotsDir, string themeTag, List<string> steps)
    {
        classicWindow.Hide();

        string mediaStateDir = Path.Combine(stateDir, "media-" + themeTag);
        Directory.CreateDirectory(mediaStateDir);
        var window = new MainWindow(mediaStateDir, () => folder, enableNewUi: true)
        {
            ComputerNameOverride = "FamilyPC"
        };
        window.Show();
        try
        {
            await WaitUntil(() => window.NewEntryHost.Visibility == Visibility.Visible && window.EntryView != null && window.MediaView != null,
                "Fluent entry and media views loaded");
            var entryView = window.EntryView!;
            var entry = window.EntryState!;
            var famView = window.FamilyView!;
            var fam = window.FamilyState!;
            var mediaView = window.MediaView!;
            var media = window.MediaState!;
            await FlushRenderAsync(window);

            // 1. Scan Takeout, connect to album with 4 members, keep Alex out, advance to Media (Step 4).
            await window.ScanInEntryAsync(EntrySourceKind.Takeout, folder);
            await WaitUntil(() => entry.Page == EntryPage.Code, "Takeout scan advanced to Code");
            entryView.EntryAddressInput.Text = url;
            await window.ConnectInEntryAsync(allowRetryWhenUnreachable: true);
            await WaitUntil(() => entry.IsConnected, "Connected to Willow family album");
            Click(entryView.PrimaryButton);
            await WaitUntil(() => entry.Page == EntryPage.Family, "Entered Fluent Family page");
            fam.Apply(FamilyChoice.Family, ["Lia", "Mira"]);
            fam.Apply(FamilyChoice.Relative, ["Theo"], individual: true);
            fam.Apply(FamilyChoice.KeepOut, ["Alex"], individual: true);
            famView.Sync();
            await FlushRenderAsync(window);
            Click(famView.ChooseMediaButton);
            await WaitUntil(() => entry.Page == EntryPage.Media && ReferenceEquals(window.NewEntryHost.Content, mediaView),
                "Entered Fluent Media page");
            await FlushRenderAsync(window);

            // 2. Verify Step 4 Media cards (Win-media): Back on left, Check selection on right, HeadingLevel1.
            Check(AutomationProperties.GetHeadingLevel(mediaView.TitleText) == AutomationHeadingLevel.Level1,
                "Media TitleText must expose HeadingLevel Level1");
            Check(mediaView.SelectionPanel.Visibility == Visibility.Visible
                && mediaView.CheckingPanel.Visibility == Visibility.Collapsed
                && mediaView.CheckSelectionButton.IsEnabled,
                "Media selection view must be visible with Check selection enabled");
            Check(mediaView.PeopleCardSubtitle.Text.Contains(Strings.Uk ? "Виключено · 1" : "1 kept out", StringComparison.Ordinal),
                $"Unexpected PeopleCardSubtitle: '{mediaView.PeopleCardSubtitle.Text}'");

            // Show Photos and videos mode in the media screenshot matching Win-media.png.
            media.SetMediaMode(MediaChoice.Both);
            mediaView.Sync();
            await FlushRenderAsync(window);
            VerifyMediaBounds(mediaView, $"media-{themeTag}");
            if (themeTag == "hc")
                await VerifyMedia200DpiAsync(window, mediaView, shotsDir, steps);
            else
                await TakeConnectShot(window, shotsDir, $"step10-media-{themeTag}");

            // Expand and collapse Dates and People/Rules cards cleanly.
            Click(mediaView.ChangeDatesButton);
            await WaitUntil(() => mediaView.DatesEditorPanel.Visibility == Visibility.Visible, "Dates editor expanded");
            Click(mediaView.ChangeRulesButton);
            await WaitUntil(() => mediaView.RulesEditorPanel.Visibility == Visibility.Visible, "Rules editor expanded");
            await FlushRenderAsync(window);
            VerifyMediaBounds(mediaView, $"media-expanded-{themeTag}");
            Click(mediaView.ChangeDatesButton);
            Click(mediaView.ChangeRulesButton);
            await WaitUntil(() => mediaView.DatesEditorPanel.Visibility == Visibility.Collapsed
                && mediaView.RulesEditorPanel.Visibility == Visibility.Collapsed, "Editors collapsed");
            steps.Add("media-selection-verified");

            // 3. Checking view (Win-check): single progress bar, non-primary Stop on left, Stop keeps choices.
            var simVideoLimits = new VideoLimits(1, 4_000_000_000L, 50, 4_000_000, 20_000_000_000L, ["mp4", "mov"], true, true);
            media.UpdateVideos(new VideoOffer(simVideoLimits, null), videoLibrary: null);
            media.BeginCheck(MediaCheckPhase.CheckingVideos, total: 2048);
            media.UpdateProgress(MediaCheckPhase.CheckingVideos, 816, 2048);
            mediaView.Sync();
            await FlushRenderAsync(window);
            Check(mediaView.CheckingPanel.Visibility == Visibility.Visible
                && mediaView.StopButton.IsVisible
                && mediaView.ReviewNowButton.Visibility == Visibility.Collapsed
                && !mediaView.CheckProgressBar.IsIndeterminate
                && Math.Abs(mediaView.CheckProgressBar.Value - 816) < 0.5,
                "Checking view must show one determinate progress bar and non-primary Stop");
            VerifyMediaBounds(mediaView, $"check-{themeTag}");
            await TakeConnectShot(window, shotsDir, $"step10-check-{themeTag}");

            Click(mediaView.StopButton);
            await WaitUntil(() => !media.IsChecking && mediaView.SelectionPanel.Visibility == Visibility.Visible,
                "Stop returned to Media selection");
            Check(media.MediaMode == MediaChoice.Both, "Stop must keep MediaMode choice");
            steps.Add("media-check-stop-verified");

            // 4. Long FamilySearch check: "Review selection now" + Stop keeps saved answers + Review handoff.
            media.BeginCheck(MediaCheckPhase.FamilySearch, total: 1264, photosReady: true);
            media.UpdateProgress(MediaCheckPhase.FamilySearch, 816, 1264, photosReady: true);
            mediaView.Sync();
            await FlushRenderAsync(window);
            Check(media.CanReviewNow && mediaView.ReviewNowButton.IsVisible && mediaView.ReviewNowButton.IsEnabled
                && media.SavedAnswersCount == 816,
                "Long FamilySearch check must enable Review selection now and save 816 answers");
            VerifyMediaBounds(mediaView, $"review-now-{themeTag}");
            if (themeTag == "light")
                await TakeConnectShot(window, shotsDir, $"step10-review-now-{themeTag}");

            // Stop keeps the 816 saved answers; re-entering check resumes from 816.
            Click(mediaView.StopButton);
            await WaitUntil(() => !media.IsChecking, "Stopped long FamilySearch");
            Check(media.SavedAnswersCount == 816, $"Stop must keep 816 saved answers, got {media.SavedAnswersCount}");
            media.BeginCheck(MediaCheckPhase.FamilySearch, total: 1264, photosReady: true);
            mediaView.Sync();
            await FlushRenderAsync(window);
            Check(media.CheckDone == 816 && mediaView.ReviewNowButton.IsVisible,
                "Resumed check must reuse 816 saved answers");

            // Clicking "Review selection now" hands off to Review while keeping background search alive.
            Click(mediaView.ReviewNowButton);
            await WaitUntil(() => window.NewEntryHost.Visibility == Visibility.Collapsed && window.CurrentStep == 3,
                "Review selection now opened Step 3 Review");
            Check(media.BackgroundCheckContinuing && media.SavedAnswersCount == 816,
                "Background search and saved answers must remain alive during Review");
            steps.Add("media-review-now-verified");

            return $"Step 10 Fluent media & check ({themeTag}, {(Strings.Uk ? "UK" : "EN")}) verified";
        }
        finally
        {
            window.Close();
        }
    }

    private static async Task VerifyMedia200DpiAsync(MainWindow window, ImportMediaView view, string? shotsDir, List<string> steps)
    {
        var source = PresentationSource.FromVisual(window) as HwndSource
            ?? throw new InvalidOperationException("Expected HwndSource for media 200% DPI check");
        IntPtr hwnd = source.Handle;
        Check(GetWindowRect(hwnd, out NativeRect rect100), "GetWindowRect failed for media 200% check");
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
                $"Expected 200% scale (2.0) on Media page, got {dpi200.DpiScaleX:F2}x{dpi200.DpiScaleY:F2}");

            window.Height = 540;
            await FlushRenderAsync(window);
            VerifyMediaBounds(view, "media-hc-200");
            await TakeConnectShot(window, shotsDir, "step10-media-hc-200");
            steps.Add("media-hc-200-verified");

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

    private static void VerifyMediaBounds(ImportMediaView view, string tag)
    {
        double w = view.ActualWidth, h = view.ActualHeight;
        Check(w >= 720 && h >= 480, $"Unexpected media view size at {tag}: {w:F1}x{h:F1}");

        Rect Bounds(FrameworkElement el, string name)
        {
            Check(el.IsVisible && el.ActualWidth > 0 && el.ActualHeight > 0,
                $"Media control '{name}' not visible or zero-sized at {tag}");
            Point origin = el.TransformToAncestor(view).Transform(new Point(0, 0));
            var r = new Rect(origin, new Size(el.ActualWidth, el.ActualHeight));
            Check(r.Left >= -1 && r.Top >= -1 && r.Right <= w + 1.5 && r.Bottom <= h + 1.5,
                $"Media control '{name}' clipped outside {w:F1}x{h:F1} at {tag}: {r}");
            return r;
        }

        Bounds(view.StatusLine, "StatusLine");
        Bounds(view.OptionsButton, "OptionsButton");
        Bounds(view.TitleText, "TitleText");

        FrameworkElement leftBtn = view.StopButton.IsVisible ? view.StopButton : view.BackButton;
        Rect left = Bounds(leftBtn, leftBtn.Name);
        if (view.CheckSelectionButton.IsVisible)
        {
            Rect right = Bounds(view.CheckSelectionButton, "CheckSelectionButton");
            Check(left.Right < right.Left, $"BackButton must stay left of CheckSelectionButton at {tag}: {left} vs {right}");
        }
        if (view.ReviewNowButton.IsVisible)
        {
            Rect right = Bounds(view.ReviewNowButton, "ReviewNowButton");
            Check(left.Right < right.Left, $"StopButton must stay left of ReviewNowButton at {tag}: {left} vs {right}");
        }
    }
}
