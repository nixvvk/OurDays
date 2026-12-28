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
using System.Windows.Media.Imaging;
using OurDays.Import;

namespace OurDays.Desktop;

/// Verifies Step 11 Fluent unified Review grid & Large preview:
/// - One grid combining named photos, sure matches (ticked), and unsure matches (unticked)
/// - Large view on click with Previous/Next/Include/Done and keyboard support
/// - "Review selection now" appending late matches strictly at the tail without moving BodyScroll.VerticalOffset
/// - Light EN, Dark UK, and High Contrast 200% DPI screenshots
internal static partial class UiSelfCheck
{
    private static void WriteGradientTileJpeg(string path, int width, int height, byte r1, byte g1, byte b1, byte r2, byte g2, byte b2)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        int stride = width * 3;
        byte[] pixels = new byte[stride * height];
        for (int y = 0; y < height; y++)
        {
            double ty = (double)y / Math.Max(1, height - 1);
            for (int x = 0; x < width; x++)
            {
                double tx = (double)x / Math.Max(1, width - 1);
                double t = (tx * 0.45) + (ty * 0.55);
                int idx = y * stride + x * 3;
                pixels[idx] = (byte)(b1 + (b2 - b1) * t);
                pixels[idx + 1] = (byte)(g1 + (g2 - g1) * t);
                pixels[idx + 2] = (byte)(r1 + (r2 - r1) * t);
            }
        }
        var bmp = BitmapSource.Create(width, height, 96, 96, PixelFormats.Bgr24, null, pixels, stride);
        var enc = new JpegBitmapEncoder { QualityLevel = 84 };
        enc.Frames.Add(BitmapFrame.Create(bmp));
        using var fs = File.Create(path);
        enc.Save(fs);
    }

    private static async Task VerifyReviewUiAsync(
        string url, string stateDir, string? shotsDir, string themeTag, List<string> steps)
    {
        string reviewFolder = Path.Combine(stateDir, "step11-takeout-" + themeTag);
        string photosDir = Path.Combine(reviewFolder, "Takeout", "Google Photos", "Photos from 2025");
        Directory.CreateDirectory(photosDir);

        (byte R1, byte G1, byte B1, byte R2, byte G2, byte B2)[] palettes =
        [
            (72, 130, 185, 224, 178, 120),
            (64, 145, 118, 212, 224, 142),
            (180, 108, 92, 240, 198, 130),
            (92, 108, 172, 192, 148, 210),
            (196, 136, 86, 98, 148, 176),
            (84, 152, 152, 232, 186, 148)
        ];

        // 12 named photos (each unique bytes so Takeout SHA-256 deduplication keeps all 12) + 6 unnamed photos
        for (int i = 1; i <= 12; i++)
        {
            var p = palettes[(i - 1) % palettes.Length];
            string name = $"named_{i:D2}.jpg";
            WriteGradientTileJpeg(Path.Combine(photosDir, name), 480, 320,
                (byte)Math.Clamp(p.R1 + i * 4, 20, 235), (byte)Math.Clamp(p.G1 + i * 2, 20, 235), p.B1,
                p.R2, p.G2, (byte)Math.Clamp(p.B2 - i * 3, 20, 235));
            string who = i % 2 == 0 ? "Mira" : "Lia";
            File.WriteAllText(Path.Combine(photosDir, name + ".supplemental-metadata.json"),
                JsonSerializer.Serialize(new { people = new[] { new { name = who } }, photoTakenTime = new { timestamp = (1748779200 + i * 60).ToString() } }));
        }
        for (int i = 1; i <= 6; i++)
        {
            var p = palettes[(i + 1) % palettes.Length];
            string name = $"unnamed_{i:D2}.jpg";
            WriteGradientTileJpeg(Path.Combine(photosDir, name), 480, 320,
                (byte)Math.Clamp(p.R2 - i * 6, 20, 235), p.G1, (byte)Math.Clamp(p.B2 + i * 5, 20, 235),
                p.R1, (byte)Math.Clamp(p.G2 - i * 4, 20, 235), p.B1);
            File.WriteAllText(Path.Combine(photosDir, name + ".supplemental-metadata.json"),
                JsonSerializer.Serialize(new { people = Array.Empty<object>(), photoTakenTime = new { timestamp = (1748865600 + i * 60).ToString() } }));
        }

        var json = new JsonSerializerOptions(JsonSerializerDefaults.Web);
        string albumId = "paper-coast-ui";
        byte[] secret = ConnectCode.Secret(ConnectCheckCode, albumId, ConnectCheckCertMark);
        var members = new[]
        {
            new Member("lia", "Lia", ["Lia"], "person", "family"),
            new Member("mira", "Mira", ["Mira"], "person", "family")
        };
        var secureInfo = new AlbumInfo(2, "Willow family", members, AlbumId: albumId, Generation: 1765770000123456L,
            UnlabelledImport: true, MinimumMembers: true, People: 1, Secure: new SecurePort(8780));
        var limits = new Limits(true, true, true, 40_000_000, 300, ["jpeg", "png"]);
        WireReply JsonWire(object payload, HttpStatusCode status = HttpStatusCode.OK) =>
            new(JsonSerializer.SerializeToUtf8Bytes(payload, json), status, ConnectCheckCertMark);

        // Part A: Full completed search -> One grid (12 named + 2 sure ticked + 2 unsure unticked = 16 items) + Large view + 200% DPI HC.
        string reviewStateDir = Path.Combine(stateDir, "step11-state-" + themeTag);
        Directory.CreateDirectory(reviewStateDir);
        var window = new MainWindow(reviewStateDir, () => reviewFolder, enableNewUi: true)
        {
            ComputerNameOverride = "FamilyPC",
            LookDelayOverride = (_, _) => Task.CompletedTask,
            ConnectTestWire = _ => async (req, ct) =>
            {
                string path = req.RequestUri!.AbsolutePath;
                if (path == "/api/import/info") return JsonWire(secureInfo);
                if (path == "/api/uploads/status") return JsonWire(limits);
                if (path == "/api/import/history")
                    return req.Method == HttpMethod.Get ? JsonWire(new { member = "lia", libraries = Array.Empty<object>() }) : JsonWire(new { });
                if (path == "/api/import/connect")
                {
                    using var doc = JsonDocument.Parse(await req.Content!.ReadAsStringAsync(ct));
                    string hash = doc.RootElement.GetProperty("keyHash").GetString()!;
                    string albumProof = ConnectCode.Hex(HMACSHA256.HashData(
                        secret, Encoding.UTF8.GetBytes($"album\n{hash}\n{ConnectCheckConnId}\nlia")));
                    return JsonWire(new { connection = ConnectCheckConnId, member = "lia", proof = albumProof }, HttpStatusCode.Created);
                }
                if (path == "/api/import/look")
                {
                    if (req.Method == HttpMethod.Get)
                        return JsonWire(new { members = new[] { "lia", "mira" }, left = 500, rule = 1 });
                    // 6 unnamed photos -> 2 sure ("family"), 2 unsure ("unsure"), 2 "no"
                    return JsonWire(new { answers = new[] { "family", "family", "unsure", "unsure", "no", "no" }, left = 494 });
                }
                return JsonWire(new { error = "Not found" }, HttpStatusCode.NotFound);
            }
        };
        window.Show();
        try
        {
            await WaitUntil(() => window.NewEntryHost.Visibility == Visibility.Visible && window.ReviewView != null,
                "Step 11 window loaded");
            var entryView = window.EntryView!;
            var entry = window.EntryState!;
            var famView = window.FamilyView!;
            var fam = window.FamilyState!;
            var mediaView = window.MediaView!;
            var media = window.MediaState!;
            var reviewView = window.ReviewView!;
            var review = window.ReviewState!;

            await window.ScanInEntryAsync(EntrySourceKind.Takeout, reviewFolder);
            await WaitUntil(() => entry.Page == EntryPage.Code, "Step 11 scanned");
            entryView.EntryAddressInput.Text = url;
            entry.EditCode();
            entryView.Sync();
            entryView.EntryCodeInput.Password = ConnectCheckCode;
            await window.ConnectInEntryAsync(allowRetryWhenUnreachable: true);
            await WaitUntil(() => entry.IsConnected && entry.ConnectedPerson?.Id == "lia", "Step 11 connected with code");
            Click(entryView.PrimaryButton);
            await WaitUntil(() => entry.Page == EntryPage.Family, "Step 11 family");
            fam.Apply(FamilyChoice.Family, ["Lia", "Mira"]);
            famView.Sync();
            Click(famView.ChooseMediaButton);
            await WaitUntil(() => entry.Page == EntryPage.Media && media.CanOfferFamilySearch, "Step 11 media ready");
            mediaView.FamilySearchCheckBox.IsChecked = true;
            await WaitUntil(() => media.FamilySearchEnabled, "Step 11 search enabled");

            await window.CheckSelectionInMediaAsync();
            await WaitUntil(() => entry.Page == EntryPage.Review && ReferenceEquals(window.NewEntryHost.Content, reviewView)
                && reviewView.PhotoGridPanel.Children.Count == 16,
                $"Step 11 opened unified Review grid with 16 items (page={entry.Page}, items={review.Items.Count}, children={reviewView.PhotoGridPanel.Children.Count}, sure={media.FamilySearchSureIds.Count}, unsure={media.FamilySearchUnsureIds.Count})");
            await Task.Delay(250);
            await FlushRenderAsync(window);

            // 1. Verify one grid: 12 named + 2 sure ticked = 14 selected, 2 unsure NOT ticked!
            Check(AutomationProperties.GetHeadingLevel(reviewView.TitleText) == AutomationHeadingLevel.Level1,
                "Review TitleText must expose HeadingLevel Level1");
            Check(review.Items.Count == 16 && review.SelectedTotalCount == 14 && review.UnsureRemainingCount == 2,
                $"Expected 16 items (14 ticked, 2 unsure unticked), got total={review.Items.Count}, sel={review.SelectedTotalCount}, unsure={review.UnsureRemainingCount}");
            var sureItem = review.Items.First(i => i.Kind == ReviewItemKind.SureMatch);
            var unsureItem = review.Items.First(i => i.Kind == ReviewItemKind.UnsureMatch);
            Check(review.IsTicked(sureItem.Id) && !review.IsTicked(unsureItem.Id),
                "Sure match must start ticked and unsure match must start unticked");
            VerifyReviewBounds(reviewView, $"review-grid-{themeTag}");

            if (themeTag == "hc")
                await VerifyReview200DpiAsync(window, reviewView, shotsDir, steps);
            else
                await TakeConnectShot(window, shotsDir, $"step11-review-grid-{themeTag}");

            // Toggle unsure item ON via state/UI and verify count updates cleanly.
            var unsureTile = reviewView.PhotoGridPanel.Children.OfType<Border>()
                .First(b => string.Equals(b.Tag as string, unsureItem.Id, StringComparison.OrdinalIgnoreCase));
            var unsureCheck = FindVisualDescendant<CheckBox>(unsureTile)!;
            unsureCheck.IsChecked = true;
            await WaitUntil(() => review.IsTicked(unsureItem.Id) && review.SelectedTotalCount == 15 && review.UnsureRemainingCount == 1,
                "Ticking unsure tile must update Review counts");
            unsureCheck.IsChecked = false;
            await WaitUntil(() => !review.IsTicked(unsureItem.Id) && review.SelectedTotalCount == 14,
                "Unticking unsure tile restores 14 selected");

            // Resize slider updates tiles in place without recreating them.
            object firstTileRef = reviewView.PhotoGridPanel.Children[0];
            reviewView.SizeSlider.Value = 260;
            await FlushRenderAsync(window);
            Check(ReferenceEquals(reviewView.PhotoGridPanel.Children[0], firstTileRef)
                && Math.Abs(((Border)firstTileRef).Width - 260) < 1.0,
                "Photo size slider must resize tiles in place");
            reviewView.SizeSlider.Value = ImportReviewState.DefaultTileWidth;
            await FlushRenderAsync(window);
            steps.Add("review-one-grid-verified");

            // 2. Large view on click: click unsure tile button -> LargeModePanel opens with image, Previous/Next/Include/Done!
            var unsureButton = FindVisualDescendant<Button>(unsureTile)!;
            Click(unsureButton);
            await WaitUntil(() => review.IsLargeOpen && reviewView.LargeModePanel.Visibility == Visibility.Visible
                && reviewView.GridModePanel.Visibility == Visibility.Collapsed && reviewView.LargeImage.Source != null,
                "Clicking a tile must open Large preview with decoded photo");
            await FlushRenderAsync(window);
            VerifyReviewBounds(reviewView, $"review-large-{themeTag}");
            if (themeTag is "light" or "dark")
                await TakeConnectShot(window, shotsDir, $"step11-review-large-{themeTag}");

            int openedIdx = review.LargeIndex!.Value;
            Click(reviewView.LargePrevButton);
            await WaitUntil(() => review.LargeIndex == openedIdx - 1, "Large Previous moved back one item");
            Click(reviewView.LargeNextButton);
            await WaitUntil(() => review.LargeIndex == openedIdx, "Large Next returned to opened item");
            reviewView.LargeIncludeCheckBox.IsChecked = true;
            await WaitUntil(() => review.IsTicked(unsureItem.Id) && review.SelectedTotalCount == 15,
                "Large Include checkbox ticked unsure photo");
            Click(reviewView.LargeDoneButton);
            await WaitUntil(() => !review.IsLargeOpen && reviewView.GridModePanel.Visibility == Visibility.Visible,
                "Large Done returned to unified Review grid");
            steps.Add("review-large-view-verified");
        }
        finally
        {
            window.Close();
        }

        // Part B: "Review selection now" appends late matches at the tail WITHOUT moving BodyScroll.VerticalOffset!
        if (themeTag is "light" or "dark")
        {
            await VerifyLiveAppendWithoutScrollAsync(url, reviewFolder, stateDir, shotsDir, themeTag, secureInfo, limits, secret, json);
            steps.Add("review-live-append-no-scroll-verified");
        }
    }

    private static async Task VerifyLiveAppendWithoutScrollAsync(
        string url,
        string reviewFolder,
        string stateDir,
        string? shotsDir,
        string themeTag,
        AlbumInfo secureInfo,
        Limits limits,
        byte[] secret,
        JsonSerializerOptions json)
    {
        string liveStateDir = Path.Combine(stateDir, "step11-live-" + themeTag);
        Directory.CreateDirectory(liveStateDir);
        WireReply JsonWire(object payload, HttpStatusCode status = HttpStatusCode.OK) =>
            new(JsonSerializer.SerializeToUtf8Bytes(payload, json), status, ConnectCheckCertMark);

        var postStarted = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var releasePost = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);

        var window = new MainWindow(liveStateDir, () => reviewFolder, enableNewUi: true)
        {
            ComputerNameOverride = "FamilyPC",
            LookDelayOverride = (_, _) => Task.CompletedTask,
            ConnectTestWire = _ => async (req, ct) =>
            {
                string path = req.RequestUri!.AbsolutePath;
                if (path == "/api/import/info") return JsonWire(secureInfo);
                if (path == "/api/uploads/status") return JsonWire(limits);
                if (path == "/api/import/history")
                    return req.Method == HttpMethod.Get ? JsonWire(new { member = "lia", libraries = Array.Empty<object>() }) : JsonWire(new { });
                if (path == "/api/import/connect")
                {
                    using var doc = JsonDocument.Parse(await req.Content!.ReadAsStringAsync(ct));
                    string hash = doc.RootElement.GetProperty("keyHash").GetString()!;
                    string albumProof = ConnectCode.Hex(HMACSHA256.HashData(
                        secret, Encoding.UTF8.GetBytes($"album\n{hash}\n{ConnectCheckConnId}\nlia")));
                    return JsonWire(new { connection = ConnectCheckConnId, member = "lia", proof = albumProof }, HttpStatusCode.Created);
                }
                if (path == "/api/import/look")
                {
                    if (req.Method == HttpMethod.Get)
                        return JsonWire(new { members = new[] { "lia", "mira" }, left = 500, rule = 1 });
                    postStarted.TrySetResult();
                    await releasePost.Task.WaitAsync(ct);
                    return JsonWire(new { answers = new[] { "family", "family", "unsure", "unsure", "no", "no" }, left = 494 });
                }
                return JsonWire(new { error = "Not found" }, HttpStatusCode.NotFound);
            }
        };
        window.Show();
        try
        {
            await WaitUntil(() => window.NewEntryHost.Visibility == Visibility.Visible && window.ReviewView != null,
                "Live append window loaded");
            var entryView = window.EntryView!;
            var entry = window.EntryState!;
            var famView = window.FamilyView!;
            var fam = window.FamilyState!;
            var mediaView = window.MediaView!;
            var media = window.MediaState!;
            var reviewView = window.ReviewView!;
            var review = window.ReviewState!;

            await window.ScanInEntryAsync(EntrySourceKind.Takeout, reviewFolder);
            await WaitUntil(() => entry.Page == EntryPage.Code, "Live: scanned");
            entryView.EntryAddressInput.Text = url;
            entry.EditCode();
            entryView.Sync();
            entryView.EntryCodeInput.Password = ConnectCheckCode;
            await window.ConnectInEntryAsync(allowRetryWhenUnreachable: true);
            await WaitUntil(() => entry.IsConnected && entry.ConnectedPerson?.Id == "lia", "Live: connected");
            Click(entryView.PrimaryButton);
            await WaitUntil(() => entry.Page == EntryPage.Family, "Live: family");
            fam.Apply(FamilyChoice.Family, ["Lia", "Mira"]);
            famView.Sync();
            Click(famView.ChooseMediaButton);
            await WaitUntil(() => entry.Page == EntryPage.Media && media.CanOfferFamilySearch, "Live: media");
            mediaView.FamilySearchCheckBox.IsChecked = true;
            await WaitUntil(() => media.FamilySearchEnabled, "Live: search enabled");

            // Start check -> wait until search is running -> click "Review selection now"!
            var checkTask = window.CheckSelectionInMediaAsync();
            await postStarted.Task;
            await WaitUntil(() => media.CanReviewNow && mediaView.ReviewNowButton.IsVisible, "Live: Review selection now visible");
            Click(mediaView.ReviewNowButton);
            await WaitUntil(() => entry.Page == EntryPage.Review && ReferenceEquals(window.NewEntryHost.Content, reviewView)
                && reviewView.PhotoGridPanel.Children.Count == 12 && review.LiveSearchRunning,
                "Live: Review opened with 12 named photos while search still runs");
            await FlushRenderAsync(window);

            // Scroll down so VerticalOffset > 0 and pin reference to first tile.
            reviewView.BodyScroll.ScrollToVerticalOffset(120);
            await FlushRenderAsync(window);
            double offsetBefore = reviewView.BodyScroll.VerticalOffset;
            Check(offsetBefore > 20, $"Expected scrollable Review grid with offset > 20, got {offsetBefore:F1}");
            object firstTileBefore = reviewView.PhotoGridPanel.Children[0];

            // Release background /api/import/look batch!
            releasePost.TrySetResult();
            await checkTask;
            await WaitUntil(() => !review.LiveSearchRunning && reviewView.PhotoGridPanel.Children.Count == 16,
                "Live: 4 new matches appended at tail of grid");
            await FlushRenderAsync(window);

            double offsetAfter = reviewView.BodyScroll.VerticalOffset;
            Check(Math.Abs(offsetAfter - offsetBefore) < 0.5,
                $"Live append must NOT move BodyScroll.VerticalOffset (before={offsetBefore:F1}, after={offsetAfter:F1})");
            Check(ReferenceEquals(reviewView.PhotoGridPanel.Children[0], firstTileBefore),
                "Live append must NOT rebuild or shift existing tiles");
            Check(review.Items[12].Kind == ReviewItemKind.SureMatch && review.IsTicked(review.Items[12].Id)
                && review.Items[14].Kind == ReviewItemKind.UnsureMatch && !review.IsTicked(review.Items[14].Id),
                "Appended tail items must have sure matches ticked and unsure matches unticked");

            if (themeTag == "light")
                await TakeConnectShot(window, shotsDir, "step11-review-live-tail-light");
        }
        finally
        {
            releasePost.TrySetResult();
            window.Close();
        }
    }

    private static async Task VerifyReview200DpiAsync(MainWindow window, ImportReviewView view, string? shotsDir, List<string> steps)
    {
        var source = PresentationSource.FromVisual(window) as HwndSource
            ?? throw new InvalidOperationException("Expected HwndSource for review 200% DPI check");
        IntPtr hwnd = source.Handle;
        Check(GetWindowRect(hwnd, out NativeRect rect100), "GetWindowRect failed for review 200% check");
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
                $"Expected 200% scale (2.0) on Review page, got {dpi200.DpiScaleX:F2}x{dpi200.DpiScaleY:F2}");

            window.Height = 540;
            await FlushRenderAsync(window);
            VerifyReviewBounds(view, "review-hc-200");
            await TakeConnectShot(window, shotsDir, "step11-review-hc-200");
            steps.Add("review-hc-200-verified");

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

    private static void VerifyReviewBounds(ImportReviewView view, string tag)
    {
        double w = view.ActualWidth, h = view.ActualHeight;
        Check(w >= 720 && h >= 480, $"Unexpected review view size at {tag}: {w:F1}x{h:F1}");

        Rect Bounds(FrameworkElement el, string name)
        {
            Check(el.IsVisible && el.ActualWidth > 0 && el.ActualHeight > 0,
                $"Review control '{name}' not visible or zero-sized at {tag}");
            Point origin = el.TransformToAncestor(view).Transform(new Point(0, 0));
            var r = new Rect(origin, new Size(el.ActualWidth, el.ActualHeight));
            Check(r.Left >= -1 && r.Top >= -1 && r.Right <= w + 1.5 && r.Bottom <= h + 1.5,
                $"Review control '{name}' clipped outside {w:F1}x{h:F1} at {tag}: {r}");
            return r;
        }

        Bounds(view.StatusLine, "StatusLine");
        Bounds(view.OptionsButton, "OptionsButton");

        if (view.LargeModePanel.IsVisible)
        {
            Bounds(view.LargeTitleText, "LargeTitleText");
            Bounds(view.LargeDoneButton, "LargeDoneButton");
            Bounds(view.LargeIncludeCheckBox, "LargeIncludeCheckBox");
            return;
        }

        Bounds(view.TitleText, "TitleText");
        Rect left = Bounds(view.BackButton, "BackButton");
        Rect right = Bounds(view.SendButton, "SendButton");
        Check(left.Right < right.Left, $"BackButton must stay left of SendButton at {tag}: {left} vs {right}");
    }

    private static T? FindVisualDescendant<T>(DependencyObject root) where T : DependencyObject
    {
        int count = VisualTreeHelper.GetChildrenCount(root);
        for (int i = 0; i < count; i++)
        {
            var child = VisualTreeHelper.GetChild(root, i);
            if (child is T match) return match;
            var nested = FindVisualDescendant<T>(child);
            if (nested != null) return nested;
        }
        return null;
    }
}
