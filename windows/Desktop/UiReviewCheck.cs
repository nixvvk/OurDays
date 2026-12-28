using System.Diagnostics;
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
/// - One viewport-virtualized grid (named photos, sure matches ticked, unsure unticked)
/// - Unticking a named photo -> Back -> Check selection forward keeps it visible unticked, and re-ticking includes it
/// - Large view on click with Previous/Next/Include/Done
/// - "Review selection now" appending late matches strictly at the tail without moving BodyScroll.VerticalOffset
/// - Send while search still runs cancels the search, keeps prior answers, and freezes the selection
/// - 20,000-item real WPF benchmark (tiles alive, time to open, time of one tick, off-screen tile recycling)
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

    private static async Task<string> VerifyReviewUiAsync(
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

        // Part A: One grid (12 named + 2 sure ticked + 2 unsure unticked = 16 items) + untick/Back/forward + Large view + 200% DPI HC.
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
                && review.Items.Count == 16 && reviewView.AliveTileCount > 0,
                $"Step 11 opened unified Review grid with 16 items (page={entry.Page}, items={review.Items.Count}, alive={reviewView.AliveTileCount})");
            await Task.Delay(250);
            await FlushRenderAsync(window);

            // 1. Verify one grid: 12 named + 2 sure ticked = 14 selected, 2 unsure NOT ticked; UK wording uses "готово".
            Check(AutomationProperties.GetHeadingLevel(reviewView.TitleText) == AutomationHeadingLevel.Level1,
                "Review TitleText must expose HeadingLevel Level1");
            if (Strings.Uk)
                Check(reviewView.TitleText.Text.Contains("14 готово, ще 2 варто переглянути", StringComparison.Ordinal),
                    $"Expected UK heading '14 готово, ще 2 варто переглянути', got '{reviewView.TitleText.Text}'");
            Check(review.Items.Count == 16 && review.SelectedTotalCount == 14 && review.UnsureRemainingCount == 2,
                $"Expected 16 items (14 ticked, 2 unsure unticked), got total={review.Items.Count}, sel={review.SelectedTotalCount}, unsure={review.UnsureRemainingCount}");
            var namedItem = review.Items[0];
            var sureItem = review.Items.First(i => i.Kind == ReviewItemKind.SureMatch);
            var unsureItem = review.Items.First(i => i.Kind == ReviewItemKind.UnsureMatch);
            Check(review.IsTicked(namedItem.Id) && review.IsTicked(sureItem.Id) && !review.IsTicked(unsureItem.Id),
                "Named and sure matches must start ticked; unsure match must start unticked");
            VerifyReviewBounds(reviewView, $"review-grid-{themeTag}");

            if (themeTag == "hc")
                await VerifyReview200DpiAsync(window, reviewView, shotsDir, steps);
            else
                await TakeConnectShot(window, shotsDir, $"step11-review-grid-{themeTag}");

            // 2. Point 2 verification: untick a named photo -> Back to Media -> forward to Review -> photo stays visible & unticked -> tick -> it goes!
            var namedCheck0 = reviewView.TryGetAliveCheckBox(namedItem.Id)!;
            namedCheck0.IsChecked = false;
            await WaitUntil(() => !review.IsTicked(namedItem.Id) && review.SelectedTotalCount == 13,
                "Unticked named photo decremented SelectedTotalCount to 13");
            Click(reviewView.BackButton);
            await WaitUntil(() => entry.Page == EntryPage.Media && ReferenceEquals(window.NewEntryHost.Content, mediaView),
                "Back returned from Review to Media");
            await window.CheckSelectionInMediaAsync();
            await WaitUntil(() => entry.Page == EntryPage.Review && ReferenceEquals(window.NewEntryHost.Content, reviewView)
                && review.Items.Count == 16 && reviewView.TryGetAliveCheckBox(namedItem.Id) != null,
                "Forward from Media back to Review kept all 16 items including unticked named photo");
            await FlushRenderAsync(window);
            Check(review.TryGetItem(namedItem.Id) != null && !review.IsTicked(namedItem.Id) && review.SelectedTotalCount == 13,
                "Unticked named photo must still be in Review grid unticked after Back + forward");
            var returnedCheck = reviewView.TryGetAliveCheckBox(namedItem.Id)!;
            returnedCheck.IsChecked = true;
            await WaitUntil(() => review.IsTicked(namedItem.Id) && review.SelectedTotalCount == 14,
                "Re-ticking unticked named photo restored it to 14 selected");
            steps.Add("review-untick-back-forward-verified");

            // Resize slider updates visible tiles in place without recreating them.
            var firstTileRef = reviewView.TryGetAliveTileAt(0)!;
            reviewView.SizeSlider.Value = 260;
            await FlushRenderAsync(window);
            Check(ReferenceEquals(reviewView.TryGetAliveTileAt(0), firstTileRef)
                && Math.Abs(firstTileRef.Width - 260) < 1.0,
                "Photo size slider must resize visible tiles in place");
            reviewView.SizeSlider.Value = ImportReviewState.DefaultTileWidth;
            await FlushRenderAsync(window);
            steps.Add("review-one-grid-verified");

            // 3. Scroll down to realize the bottom unsure tile, toggle it, and click to open Large view!
            reviewView.BodyScroll.ScrollToEnd();
            await FlushRenderAsync(window);
            await WaitUntil(() => reviewView.TryGetAliveButton(unsureItem.Id) != null, "Scrolled bottom unsure tile realized");
            await FlushRenderAsync(window);
            var unsureButton = reviewView.TryGetAliveButton(unsureItem.Id)!;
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

        string benchNote = "";
        if (themeTag is "light" or "dark")
        {
            // Part B: "Review selection now" tail-append WITHOUT moving BodyScroll.VerticalOffset!
            await VerifyLiveAppendWithoutScrollAsync(url, reviewFolder, stateDir, shotsDir, themeTag, secureInfo, limits, secret, json);
            steps.Add("review-live-append-no-scroll-verified");

            // Part C: Send while search still runs cancels search, keeps prior answers, and freezes selection!
            await VerifySendWhileSearchRunsAsync(url, reviewFolder, stateDir, themeTag, secureInfo, limits, secret, json);
            steps.Add("review-send-stops-search-verified");
        }

        // Part D: Real WPF 20,000-item virtualization benchmark + ordered save across Send check.
        if (themeTag == "light")
        {
            benchNote = await Verify20kScaleBenchmarkAsync(steps);
            steps.Add("review-20k-scale-verified");

            await VerifyOrderedSaveAcrossSendAsync(url, reviewFolder, stateDir, secureInfo, limits, secret, json);
            steps.Add("review-ordered-save-verified");
        }

        return benchNote;
    }

    private static async Task<string> Verify20kScaleBenchmarkAsync(List<string> steps)
    {
        var entry = new ImportEntryState();
        var state = new ImportReviewState();
        var items = new ReviewItem[20_000];
        var baseTime = new DateTime(2025, 6, 1, 12, 0, 0, DateTimeKind.Utc);
        for (int i = 0; i < items.Length; i++)
        {
            var kind = i < 19_800 ? ReviewItemKind.NamedPhoto : i < 19_900 ? ReviewItemKind.SureMatch : ReviewItemKind.UnsureMatch;
            var photo = new Photo($@"C:\Virtual\p_{i:D5}.jpg", $"p_{i:D5}.jpg", 1024, baseTime,
                new Metadata(Match.Matched, [], baseTime, null, false, false, false));
            items[i] = new ReviewItem(photo.Relative, photo, kind, DefaultTicked: kind != ReviewItemKind.UnsureMatch);
        }

        var view = new ImportReviewView(entry, state) { BuildLabel = ImportEntryView.BuildLabel };
        var host = new Window
        {
            Width = 980,
            Height = 680,
            Content = view,
            ShowInTaskbar = false,
            WindowStartupLocation = WindowStartupLocation.Manual,
            Left = 40,
            Top = 40
        };
        host.Show();
        try
        {
            await FlushRenderAsync(host);

            var swOpen = Stopwatch.StartNew();
            state.LoadItems("Willow family", "All years", items);
            view.RebuildGrid();
            await FlushRenderAsync(host);
            swOpen.Stop();

            int aliveTop = view.AliveTileCount;
            Check(aliveTop is > 0 and <= 48,
                $"20,000-item grid must realize only visible viewport tiles (<= 48), got {aliveTop}");

            // Measure single UI tick time on 20,000 items.
            var swTick = Stopwatch.StartNew();
            view.HandleTileTick("p_00000.jpg", false);
            swTick.Stop();
            Check(!state.IsTicked("p_00000.jpg") && state.SelectedPhotoCount == 19_899,
                "20k UI tick must update state and counts immediately");
            Check(swTick.Elapsed.TotalMilliseconds < 100,
                $"Single UI tick on 20,000 items took too long: {swTick.Elapsed.TotalMilliseconds:F2} ms");

            // Scroll deep to row 3,000 and verify off-screen tiles were dropped and replaced cleanly.
            view.BodyScroll.ScrollToVerticalOffset(3000 * 158.0);
            await FlushRenderAsync(host);
            int aliveMid = view.AliveTileCount;
            Check(aliveMid is > 0 and <= 48 && view.TryGetAliveTile("p_00000.jpg") == null,
                $"Scrolling to row 3,000 must drop top tiles and keep alive <= 48, got {aliveMid}");

            string summary = $"20k-bench: aliveTop={aliveTop}, aliveMid={aliveMid}, openMs={swOpen.Elapsed.TotalMilliseconds:F1}, tickMs={swTick.Elapsed.TotalMilliseconds:F3}";
            steps.Add(summary);
            return summary;
        }
        finally
        {
            host.Close();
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

            var checkTask = window.CheckSelectionInMediaAsync();
            await postStarted.Task.WaitAsync(TimeSpan.FromSeconds(15));
            await WaitUntil(() => media.CanReviewNow && mediaView.ReviewNowButton.IsVisible, "Live: Review selection now visible");
            Click(mediaView.ReviewNowButton);
            await WaitUntil(() => entry.Page == EntryPage.Review && ReferenceEquals(window.NewEntryHost.Content, reviewView)
                && review.Items.Count == 12 && review.LiveSearchRunning,
                "Live: Review opened with 12 named photos while search still runs");
            await FlushRenderAsync(window);

            reviewView.BodyScroll.ScrollToVerticalOffset(120);
            await FlushRenderAsync(window);
            double offsetBefore = reviewView.BodyScroll.VerticalOffset;
            Check(offsetBefore > 20, $"Expected scrollable Review grid with offset > 20, got {offsetBefore:F1}");
            var tile3Before = reviewView.TryGetAliveTileAt(3)!;

            releasePost.TrySetResult();
            await checkTask;
            await WaitUntil(() => !review.LiveSearchRunning && review.Items.Count == 16,
                "Live: 4 new matches appended at tail of grid");
            await FlushRenderAsync(window);

            double offsetAfter = reviewView.BodyScroll.VerticalOffset;
            Check(Math.Abs(offsetAfter - offsetBefore) < 0.5,
                $"Live append must NOT move BodyScroll.VerticalOffset (before={offsetBefore:F1}, after={offsetAfter:F1})");
            Check(ReferenceEquals(reviewView.TryGetAliveTileAt(3), tile3Before),
                "Live append must NOT rebuild or shift existing visible tiles");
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

    private static async Task VerifySendWhileSearchRunsAsync(
        string url,
        string reviewFolder,
        string stateDir,
        string themeTag,
        AlbumInfo secureInfo,
        Limits limits,
        byte[] secret,
        JsonSerializerOptions json)
    {
        string sendStateDir = Path.Combine(stateDir, "step11-send-live-" + themeTag);
        Directory.CreateDirectory(sendStateDir);
        WireReply JsonWire(object payload, HttpStatusCode status = HttpStatusCode.OK) =>
            new(JsonSerializer.SerializeToUtf8Bytes(payload, json), status, ConnectCheckCertMark);

        int lookBatch = 0;
        bool batch2Cancelled = false;
        var batch2Started = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);

        var window = new MainWindow(sendStateDir, () => reviewFolder, enableNewUi: true)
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
                    // left = 2 splits the 6 unnamed photos into 3 batches of 2 so batch 1 completes and persists before batch 2 holds!
                    if (req.Method == HttpMethod.Get)
                        return JsonWire(new { members = new[] { "lia", "mira" }, left = 2, rule = 1 });
                    lookBatch++;
                    if (lookBatch == 1)
                        return JsonWire(new { answers = new[] { "family", "no" }, left = 2 });
                    batch2Started.TrySetResult();
                    try { await Task.Delay(10_000, ct); }
                    catch (OperationCanceledException) { batch2Cancelled = true; throw; }
                    return JsonWire(new { answers = new[] { "family", "family" }, left = 2 });
                }
                return JsonWire(new { error = "Not found" }, HttpStatusCode.NotFound);
            }
        };
        window.Show();
        try
        {
            await WaitUntil(() => window.NewEntryHost.Visibility == Visibility.Visible && window.ReviewView != null,
                "Send-while-searching window loaded");
            var entryView = window.EntryView!;
            var entry = window.EntryState!;
            var famView = window.FamilyView!;
            var fam = window.FamilyState!;
            var mediaView = window.MediaView!;
            var media = window.MediaState!;
            var reviewView = window.ReviewView!;
            var review = window.ReviewState!;

            await window.ScanInEntryAsync(EntrySourceKind.Takeout, reviewFolder);
            await WaitUntil(() => entry.Page == EntryPage.Code, "Send-live: scanned");
            entryView.EntryAddressInput.Text = url;
            entry.EditCode();
            entryView.Sync();
            entryView.EntryCodeInput.Password = ConnectCheckCode;
            await window.ConnectInEntryAsync(allowRetryWhenUnreachable: true);
            await WaitUntil(() => entry.IsConnected && entry.ConnectedPerson?.Id == "lia", "Send-live: connected");
            Click(entryView.PrimaryButton);
            await WaitUntil(() => entry.Page == EntryPage.Family, "Send-live: family");
            fam.Apply(FamilyChoice.Family, ["Lia", "Mira"]);
            famView.Sync();
            Click(famView.ChooseMediaButton);
            await WaitUntil(() => entry.Page == EntryPage.Media && media.CanOfferFamilySearch, "Send-live: media");
            mediaView.FamilySearchCheckBox.IsChecked = true;
            await WaitUntil(() => media.FamilySearchEnabled, "Send-live: search enabled");

            var checkTask = window.CheckSelectionInMediaAsync();
            await batch2Started.Task.WaitAsync(TimeSpan.FromSeconds(15));
            await WaitUntil(() => media.CanReviewNow && mediaView.ReviewNowButton.IsVisible, "Send-live: Review now visible");
            Click(mediaView.ReviewNowButton);
            await WaitUntil(() => entry.Page == EntryPage.Review && review.LiveSearchRunning && review.SelectedTotalCount == 13,
                $"Send-live: Review opened with 12 named + 1 batch-1 sure = 13 selected (got {review.SelectedTotalCount})");

            // Click Send while batch 2 is still running!
            int itemsAtSend = review.Items.Count;
            int selectedAtSend = review.SelectedTotalCount;
            Click(reviewView.SendButton);
            await checkTask;
            if (window.FluentSendTask is { } sendTask) await sendTask;
            await WaitUntil(() => entry.Page == EntryPage.Sending && ReferenceEquals(window.NewEntryHost.Content, window.SendView) && !window.IsBusy,
                "Send while searching must cancel search, clear active, and enter Fluent Sending");

            Check(batch2Cancelled && review.FrozenForSend,
                $"Send must cancel running search and freeze selection (cancelled={batch2Cancelled}, frozen={review.FrozenForSend})");

            // Verify a late search callback AFTER Send cannot add anything to the frozen selection.
            window.AppendLiveLookAnswersToReview(
                new Dictionary<string, LookAnswer> { ["Takeout/Google Photos/Photos from 2025/unnamed_04.jpg"] = LookAnswer.Family },
                generation: 0);
            Check(review.Items.Count == itemsAtSend && review.SelectedTotalCount == selectedAtSend,
                "Late search answers after Send must never join the import");

            // Verify batch 1's saved answers stayed persisted in .looks.jsonl!
            string[] lookFiles = Directory.GetFiles(sendStateDir, "*.looks.jsonl");
            Check(lookFiles.Length == 1 && File.ReadAllText(lookFiles[0]).Contains("family", StringComparison.Ordinal),
                "Answers received before Send must stay persisted in .looks.jsonl");
        }
        finally
        {
            window.Close();
        }
    }

    private static async Task VerifyOrderedSaveAcrossSendAsync(
        string url,
        string reviewFolder,
        string stateDir,
        AlbumInfo secureInfo,
        Limits limits,
        byte[] secret,
        JsonSerializerOptions json)
    {
        string orderedDir = Path.Combine(stateDir, "step11-ordered-save");
        Directory.CreateDirectory(orderedDir);
        WireReply JsonWire(object payload, HttpStatusCode status = HttpStatusCode.OK) =>
            new(JsonSerializer.SerializeToUtf8Bytes(payload, json), status, ConnectCheckCertMark);

        var window = new MainWindow(orderedDir, () => reviewFolder, enableNewUi: true)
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
                return JsonWire(new { error = "Not found" }, HttpStatusCode.NotFound);
            }
        };
        using var bgEntered = new ManualResetEventSlim(false);
        using var releaseBg = new ManualResetEventSlim(false);
        window.Show();
        try
        {
            await WaitUntil(() => window.NewEntryHost.Visibility == Visibility.Visible && window.ReviewView != null && window.ReviewSaver != null,
                "Ordered-save window loaded");
            var entryView = window.EntryView!;
            var entry = window.EntryState!;
            var famView = window.FamilyView!;
            var fam = window.FamilyState!;
            var reviewView = window.ReviewView!;
            var review = window.ReviewState!;
            var saver = window.ReviewSaver!;

            await window.ScanInEntryAsync(EntrySourceKind.Takeout, reviewFolder);
            await WaitUntil(() => entry.Page == EntryPage.Code, "Ordered-save: scanned");
            entryView.EntryAddressInput.Text = url;
            entry.EditCode();
            entryView.Sync();
            entryView.EntryCodeInput.Password = ConnectCheckCode;
            await window.ConnectInEntryAsync(allowRetryWhenUnreachable: true);
            await WaitUntil(() => entry.IsConnected && entry.ConnectedPerson?.Id == "lia", "Ordered-save: connected");
            Click(entryView.PrimaryButton);
            await WaitUntil(() => entry.Page == EntryPage.Family, "Ordered-save: family");
            fam.Apply(FamilyChoice.Family, ["Lia", "Mira"]);
            famView.Sync();
            Click(famView.ChooseMediaButton);
            await WaitUntil(() => entry.Page == EntryPage.Media && !window.IsBusy, "Ordered-save: media ready");
            await window.CheckSelectionInMediaAsync();
            await WaitUntil(() => entry.Page == EntryPage.Review && review.Items.Count == 12 && reviewView.AliveTileCount > 0,
                "Ordered-save: Review opened with 12 named photos");
            await FlushRenderAsync(window);

            // Hold the first background save, tick again, click Send, record Delivery, then release the old save.
            saver.BeforeBackgroundWrite = _ =>
            {
                bgEntered.Set();
                releaseBg.Wait(TimeSpan.FromSeconds(15));
            };

            string firstId = review.Items[0].Id;
            string secondId = review.Items[1].Id;
            reviewView.TryGetAliveCheckBox(firstId)!.IsChecked = false;
            await WaitUntil(() => !review.IsTicked(firstId), "Ordered-save: first photo unticked");

            var heldSaveTask = window.FlushReviewSaveBackground()
                ?? throw new InvalidOperationException("Expected background save task after first untick");
            Check(bgEntered.Wait(TimeSpan.FromSeconds(15)), "Held background save must start before second tick");

            // Tick again while the old background save is held, then click Send!
            reviewView.TryGetAliveCheckBox(secondId)!.IsChecked = false;
            await WaitUntil(() => !review.IsTicked(secondId), "Ordered-save: second photo unticked");
            Click(reviewView.SendButton);
            if (window.FluentSendTask is { } orderedSendTask) await orderedSendTask;
            await WaitUntil(() => entry.Page == EntryPage.Sending && ReferenceEquals(window.NewEntryHost.Content, window.SendView),
                "Ordered-save: Send flushed and entered Fluent Sending");

            // Simulate the running delivery being written right after Send starts.
            var stateStore = new StateStore(orderedDir);
            var albumUri = new Uri(url);
            var savedBeforeDelivery = stateStore.Load(albumUri, secureInfo.AlbumId, secureInfo.Generation)
                ?? throw new InvalidOperationException("Expected saved state on disk immediately after Send");
            stateStore.Save(savedBeforeDelivery with
            {
                Delivery = new SavedDelivery("run-ui-ordered-1", "google-takeout", "lib-ui", reviewFolder,
                    ["batch-1"], [new SavedSentItem("item-1", "rev-1")])
            });

            // Release the held old background save — it must drop itself and NOT overwrite disk!
            releaseBg.Set();
            bool oldWrote = await heldSaveTask.WaitAsync(TimeSpan.FromSeconds(15));
            Check(!oldWrote, "Held old background save must drop itself after Send");

            var onDisk = stateStore.Load(albumUri, secureInfo.AlbumId, secureInfo.Generation)
                ?? throw new InvalidOperationException("Expected saved state on disk after releasing old save");
            var unticked = SavedSearchMemory.UntickedSet(onDisk);
            Check(onDisk.Delivery?.Run == "run-ui-ordered-1",
                $"Old background save must not overwrite running delivery (got '{onDisk.Delivery?.Run}')");
            Check(unticked.Contains(firstId) && unticked.Contains(secondId),
                "State on disk must keep both unticks from the newest snapshot");
            Check(!onDisk.Choices.Any(c => string.Equals(c.Relative, firstId, StringComparison.OrdinalIgnoreCase)
                    || string.Equals(c.Relative, secondId, StringComparison.OrdinalIgnoreCase)),
                "Saved choices on disk must exclude both unticked photos");
        }
        finally
        {
            releaseBg.Set();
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
