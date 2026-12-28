using System.IO;
using System.Net;
using System.Net.Http;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using OurDays.Import;

namespace OurDays.Desktop;

/// Verifies Step 10 Fluent Media & Check pages (Win-media, Win-check, Win-checking-later)
/// and /api/import/look family search UI (SmallCopy resizing, uncoded & learning guards,
/// toggle persistence, "Why this takes time" copy, UK number spacing, and 3-try Silent end).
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

            // 1. Scan Takeout, connect to album with 4 members (no code), keep Alex out, advance to Media (Step 4).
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

            // 2. Verify Step 4 Media cards (Win-media): Back on left, Check selection on right, HeadingLevel1, NO family search toggle without code.
            Check(AutomationProperties.GetHeadingLevel(mediaView.TitleText) == AutomationHeadingLevel.Level1,
                "Media TitleText must expose HeadingLevel Level1");
            Check(mediaView.SelectionPanel.Visibility == Visibility.Visible
                && mediaView.CheckingPanel.Visibility == Visibility.Collapsed
                && mediaView.CheckSelectionButton.IsEnabled,
                "Media selection view must be visible with Check selection enabled");
            Check(mediaView.FamilySearchCheckBox.Visibility != Visibility.Visible,
                "Uncoded connection must never show FamilySearchCheckBox");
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

            // 3. Checking view (Win-check): single progress bar, non-primary Stop on left, UK number spacing, Stop keeps choices.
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
            if (Strings.Uk)
            {
                Check(!mediaView.CheckStatusTitle.Text.Contains(',', StringComparison.Ordinal)
                    && mediaView.CheckStatusTitle.Text.Replace('\u00A0', ' ').Contains("2 048", StringComparison.Ordinal),
                    $"Expected UK space separator in CheckStatusTitle, got '{mediaView.CheckStatusTitle.Text}'");
            }
            VerifyMediaBounds(mediaView, $"check-{themeTag}");
            await TakeConnectShot(window, shotsDir, $"step10-check-{themeTag}");

            Click(mediaView.StopButton);
            await WaitUntil(() => !media.IsChecking && mediaView.SelectionPanel.Visibility == Visibility.Visible,
                "Stop returned to Media selection");
            Check(media.MediaMode == MediaChoice.Both, "Stop must keep MediaMode choice");
            steps.Add("media-check-stop-verified");

            // 4. Long FamilySearch check: "Why this takes time" talks about family comparison (NOT videos!),
            // "Review selection now" enabled + Stop keeps saved answers + Review handoff.
            media.BeginCheck(MediaCheckPhase.FamilySearch, total: 1264, photosReady: true);
            media.UpdateProgress(MediaCheckPhase.FamilySearch, 816, 1264, photosReady: true);
            mediaView.Sync();
            await FlushRenderAsync(window);
            Check(media.CanReviewNow && mediaView.ReviewNowButton.IsVisible && mediaView.ReviewNowButton.IsEnabled
                && media.SavedAnswersCount == 816,
                "Long FamilySearch check must enable Review selection now and save 816 answers");
            Check(mediaView.WhyTimeDetail.Text.Contains(Strings.Uk ? "порівнює кожне фото" : "compares each photo", StringComparison.Ordinal)
                && !mediaView.WhyTimeDetail.Text.Contains(Strings.Uk ? "великих відео" : "large videos", StringComparison.Ordinal),
                $"WhyTimeDetail during FamilySearch must explain comparing photos with family, got '{mediaView.WhyTimeDetail.Text}'");
            VerifyMediaBounds(mediaView, $"review-now-{themeTag}");
            if (themeTag is "light" or "dark")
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

            // Clicking "Review selection now" hands off to Fluent Step 11 Review while keeping background search alive.
            Click(mediaView.ReviewNowButton);
            await WaitUntil(() => entry.Page == EntryPage.Review && ReferenceEquals(window.NewEntryHost.Content, window.ReviewView),
                "Review selection now opened Fluent Step 11 Review");
            Check(media.BackgroundCheckContinuing && media.SavedAnswersCount == 816,
                "Background search and saved answers must remain alive during Review");
            steps.Add("media-review-now-verified");

            // 5. Real end-to-end /api/import/look flow with code, SmallCopy resizing, learning guard, and all endings.
            await VerifyFamilyLookUiAsync(url, stateDir, shotsDir, themeTag, steps);

            // 6. Step 11 Fluent Review grid, Large view, untick-Back-forward, Send-stops-search, and 20k scale benchmark.
            string benchNote = await VerifyReviewUiAsync(url, stateDir, shotsDir, themeTag, steps);

            return $"Step 10+11 Fluent media, family look & review ({themeTag}, {(Strings.Uk ? "UK" : "EN")}) verified"
                + (string.IsNullOrEmpty(benchNote) ? "" : $" [{benchNote}]");
        }
        finally
        {
            window.Close();
        }
    }

    private static void WriteSyntheticJpeg(string path, int width, int height, byte r, byte g, byte b)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        int stride = width * 3;
        byte[] pixels = new byte[stride * height];
        for (int i = 0; i < pixels.Length; i += 3)
        {
            pixels[i] = b;
            pixels[i + 1] = g;
            pixels[i + 2] = r;
        }
        var bmp = BitmapSource.Create(width, height, 96, 96, PixelFormats.Bgr24, null, pixels, stride);
        var enc = new JpegBitmapEncoder { QualityLevel = 80 };
        enc.Frames.Add(BitmapFrame.Create(bmp));
        using var fs = File.Create(path);
        enc.Save(fs);
    }

    private static async Task VerifyFamilyLookUiAsync(
        string url, string stateDir, string? shotsDir, string themeTag, List<string> steps)
    {
        string lookFolder = Path.Combine(stateDir, "look-takeout-" + themeTag);
        string photosDir = Path.Combine(lookFolder, "Takeout", "Google Photos", "Photos from 2025");
        Directory.CreateDirectory(photosDir);

        // 1 large (2400x1200) unnamed JPEG to verify SmallCopy shrinks longest side to <= 1600 px, plus 9 smaller unnamed JPEGs,
        // and 1 named photo for Lia.
        WriteSyntheticJpeg(Path.Combine(photosDir, "named-lia.jpg"), 320, 240, 120, 160, 200);
        File.WriteAllText(Path.Combine(photosDir, "named-lia.jpg.supplemental-metadata.json"),
            """{"people":[{"name":"Lia"}],"photoTakenTime":{"timestamp":"1748779200"}}""");

        WriteSyntheticJpeg(Path.Combine(photosDir, "u01.jpg"), 2400, 1200, 180, 140, 110);
        File.WriteAllText(Path.Combine(photosDir, "u01.jpg.supplemental-metadata.json"),
            """{"people":[],"photoTakenTime":{"timestamp":"1748779300"}}""");
        for (int i = 2; i <= 10; i++)
        {
            string name = $"u{i:D2}.jpg";
            WriteSyntheticJpeg(Path.Combine(photosDir, name), 320, 240, (byte)(100 + i * 10), 130, 150);
            File.WriteAllText(Path.Combine(photosDir, name + ".supplemental-metadata.json"),
                JsonSerializer.Serialize(new { people = Array.Empty<object>(), photoTakenTime = new { timestamp = (1748779300 + i * 60).ToString() } }));
        }

        // Verify SmallCopy shrinks 2400x1200 -> 1600x800 and stays well below 2 MB.
        var bigPhoto = new Photo(
            Path.Combine(photosDir, "u01.jpg"),
            "Takeout/Google Photos/Photos from 2025/u01.jpg",
            new FileInfo(Path.Combine(photosDir, "u01.jpg")).Length,
            File.GetLastWriteTimeUtc(Path.Combine(photosDir, "u01.jpg")),
            new Metadata(Match.Matched, [], new DateTime(2025, 6, 1, 12, 0, 0, DateTimeKind.Utc), null, false, false, false));
        var copy = await SmallCopy.ReadAsync(bigPhoto, CancellationToken.None);
        Check(copy.Kind == LookPictureKind.Copy && copy.Jpeg is { Length: > 0 and <= AlbumClient.LookMaxBytes },
            "SmallCopy must produce a valid JPEG within the 2 MB limit");
        using (var checkMs = new MemoryStream(copy.Jpeg!))
        {
            var dec = BitmapDecoder.Create(checkMs, BitmapCreateOptions.None, BitmapCacheOption.OnLoad);
            Check(dec.Frames[0].PixelWidth == 1600 && dec.Frames[0].PixelHeight == 800,
                $"SmallCopy must resize 2400x1200 to 1600x800, got {dec.Frames[0].PixelWidth}x{dec.Frames[0].PixelHeight}");
        }

        // Verify SmallCopy returns Later on missing/unopenable file (never cached as Nobody)
        // and Nobody on a truly damaged JPEG (never crashes the search).
        string missingPath = Path.Combine(photosDir, "missing-drive.jpg");
        var missingPhoto = new Photo(missingPath, "missing-drive.jpg", 100, DateTime.UtcNow, Metadata.Empty(Match.Folder));
        Check(SmallCopy.Read(missingPhoto, CancellationToken.None).Kind == LookPictureKind.Later,
            "Unopenable/missing photo must return Later, not Nobody");

        string corruptPath = Path.Combine(stateDir, "corrupt-" + themeTag + ".jpg");
        File.WriteAllBytes(corruptPath, [0xFF, 0xD8, 0x00, 0x11, 0x22, 0x33, 0x44]);
        var corruptInfo = new FileInfo(corruptPath);
        var corruptPhoto = new Photo(corruptPath, "corrupt.jpg", corruptInfo.Length, corruptInfo.LastWriteTimeUtc, Metadata.Empty(Match.Folder));
        Check(SmallCopy.Read(corruptPhoto, CancellationToken.None).Kind == LookPictureKind.Nobody,
            "Truly damaged JPEG must return Nobody without throwing");

        // Verify SmallCopy returns Later on an unreadable HEIC (missing Windows HEVC codec).
        string heicPath = Path.Combine(stateDir, "sample-" + themeTag + ".heic");
        File.WriteAllBytes(heicPath, Encoding.ASCII.GetBytes("0000ftypheic00000000mif1heic"));
        var heicInfo = new FileInfo(heicPath);
        var heicPhoto = new Photo(heicPath, "sample.heic", heicInfo.Length, heicInfo.LastWriteTimeUtc, Metadata.Empty(Match.Folder));
        var heicResult = SmallCopy.Read(heicPhoto, CancellationToken.None);
        Check(heicResult.Kind is LookPictureKind.Later or LookPictureKind.Nobody,
            $"SmallCopy must handle HEIC gracefully without throwing, got {heicResult.Kind}");
        steps.Add("small-copy-resize-verified");

        string lookStateDir = Path.Combine(stateDir, "look-state-" + themeTag);
        Directory.CreateDirectory(lookStateDir);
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

        bool albumLearning = true;
        int lookPostCount = 0;

        var window = new MainWindow(lookStateDir, () => lookFolder, enableNewUi: true)
        {
            ComputerNameOverride = "FamilyPC",
            LookDelayOverride = (_, _) => Task.CompletedTask,
            ConnectTestWire = _ => async (req, _) =>
            {
                string path = req.RequestUri!.AbsolutePath;
                if (path == "/api/import/info") return JsonWire(secureInfo);
                if (path == "/api/uploads/status") return JsonWire(limits);
                if (path == "/api/import/history")
                    return req.Method == HttpMethod.Get ? JsonWire(new { member = "lia", libraries = Array.Empty<object>() }) : JsonWire(new { });
                if (path == "/api/import/connect")
                {
                    using var doc = JsonDocument.Parse(await req.Content!.ReadAsStringAsync());
                    string hash = doc.RootElement.GetProperty("keyHash").GetString()!;
                    string albumProof = ConnectCode.Hex(HMACSHA256.HashData(
                        secret, Encoding.UTF8.GetBytes($"album\n{hash}\n{ConnectCheckConnId}\nlia")));
                    return JsonWire(new { connection = ConnectCheckConnId, member = "lia", proof = albumProof }, HttpStatusCode.Created);
                }
                if (path == "/api/import/look")
                {
                    if (req.Method == HttpMethod.Get)
                    {
                        return albumLearning
                            ? JsonWire(new { members = Array.Empty<string>(), left = 500, rule = 1 })
                            : JsonWire(new { members = new[] { "lia", "mira" }, left = 500, rule = 1 });
                    }
                    lookPostCount++;
                    if (lookPostCount == 1)
                    {
                        return JsonWire(new
                        {
                            answers = new[] { "family", "family", "unsure", "no", "no", "no", "no", "no" },
                            left = 492
                        });
                    }
                    throw new HttpRequestException("album silent");
                }
                return JsonWire(new { error = "Not found" }, HttpStatusCode.NotFound);
            }
        };
        window.Show();
        try
        {
            await WaitUntil(() => window.NewEntryHost.Visibility == Visibility.Visible && window.EntryView != null && window.MediaView != null,
                "Look test window loaded");
            var entryView = window.EntryView!;
            var entry = window.EntryState!;
            var famView = window.FamilyView!;
            var fam = window.FamilyState!;
            var mediaView = window.MediaView!;
            var media = window.MediaState!;

            await window.ScanInEntryAsync(EntrySourceKind.Takeout, lookFolder);
            await WaitUntil(() => entry.Page == EntryPage.Code, "Look Takeout scanned");
            entryView.EntryAddressInput.Text = url;
            entry.EditCode();
            entryView.Sync();
            entryView.EntryCodeInput.Password = ConnectCheckCode;
            await window.ConnectInEntryAsync(allowRetryWhenUnreachable: true);
            await WaitUntil(() => entry.IsConnected && entry.ConnectedPerson?.Id == "lia", "Connected with code for Lia");
            Click(entryView.PrimaryButton);
            await WaitUntil(() => entry.Page == EntryPage.Family, "Entered Family page");
            fam.Apply(FamilyChoice.Family, ["Lia"]);
            famView.Sync();
            Click(famView.ChooseMediaButton);
            await WaitUntil(() => entry.Page == EntryPage.Media && ReferenceEquals(window.NewEntryHost.Content, mediaView),
                "Entered Media page with coded connection");

            // 5a. Album still learning -> toggle hidden, calm learning sentence shown!
            await WaitUntil(() => media.FamilySearchLearning && mediaView.FamilySearchCard.Visibility == Visibility.Visible
                && mediaView.FamilySearchCheckBox.Visibility == Visibility.Collapsed,
                "Learning album must hide FamilySearchCheckBox and show learning note");
            await FlushRenderAsync(window);
            VerifyMediaBounds(mediaView, $"look-learning-{themeTag}");
            if (themeTag == "light")
                await TakeConnectShot(window, shotsDir, $"step10-look-learning-{themeTag}");
            steps.Add("family-look-learning-verified");

            // 5b. Album ready -> probe shows FamilySearchCheckBox (default OFF on first import, no stale learning note!), toggle ON persists!
            albumLearning = false;
            await window.ProbeFamilyLookAvailabilityAsync();
            await WaitUntil(() => media.CanOfferFamilySearch && mediaView.FamilySearchCheckBox.Visibility == Visibility.Visible,
                "Ready coded album shows FamilySearchCheckBox");
            Check(!media.FamilySearchOn && mediaView.FamilySearchCheckBox.IsChecked == false
                && mediaView.FamilySearchStatusNote.Visibility == Visibility.Collapsed,
                "First import must default FamilySearchCheckBox OFF with no stale status note");
            mediaView.FamilySearchCheckBox.IsChecked = true;
            await WaitUntil(() => media.FamilySearchOn && media.FamilySearchEnabled, "Toggled FamilySearchCheckBox ON");
            await FlushRenderAsync(window);
            VerifyMediaBounds(mediaView, $"look-media-{themeTag}");
            if (themeTag is "light" or "dark")
                await TakeConnectShot(window, shotsDir, $"step10-look-media-{themeTag}");

            // 5c. Run real Check selection: batch 1 returns 2 family + 1 unsure, batch 2 fails 3 tries ->
            // Silent MUST NOT hold up the import: proceeds ON to Fluent Review with notice banner and kept answers!
            var reviewView = window.ReviewView!;
            await window.CheckSelectionInMediaAsync();
            await WaitUntil(() => !media.IsChecking && media.FamilySearchEnd == LookEnd.Silent
                && entry.Page == EntryPage.Review && ReferenceEquals(window.NewEntryHost.Content, reviewView)
                && reviewView.ReviewBannerCard.Visibility == Visibility.Visible,
                "Silent album must proceed to Fluent Review with status sentence and kept answers");
            Check(lookPostCount == 1 + FamilyLookRunner.MaxSilentTries,
                $"Expected 4 POSTs (1 ok + 3 retries), got {lookPostCount}");
            Check(media.FamilySearchSureIds.Count == 2 && media.FamilySearchUnsureIds.Count == 1,
                $"Silent end must preserve 2 family + 1 unsure, got {media.FamilySearchSureIds.Count}/{media.FamilySearchUnsureIds.Count}");
            Check(reviewView.ReviewBannerText.Text.Contains(
                Strings.Uk ? "Альбом не відповідає. Решту перегляне наступний імпорт." : "The album does not answer. The next import looks at the rest.",
                StringComparison.Ordinal),
                $"Unexpected Silent Review notice: '{reviewView.ReviewBannerText.Text}'");
            await FlushRenderAsync(window);
            if (themeTag is "light" or "dark")
                await TakeConnectShot(window, shotsDir, $"step10-look-silent-{themeTag}");
            steps.Add("family-look-silent-ui-verified");
        }
        finally
        {
            window.Close();
        }

        // 5d. Verify every other ending through real MainWindow.CheckSelectionInMediaAsync():
        // Broken, Tomorrow, Learning (409), and Finished+Later-HEIC all proceed to Review with their sentence;
        // ONLY Stopped returns to Media!
        if (themeTag is "light" or "dark")
        {
            foreach (string ending in new[] { "broken", "tomorrow", "learning", "stopped", "finished-heic" })
                await VerifySingleLookEndingAsync(url, lookFolder, stateDir, themeTag, ending, secureInfo, limits, secret, json);
            steps.Add("family-look-all-endings-verified");
        }
    }

    private static async Task VerifySingleLookEndingAsync(
        string url,
        string lookFolder,
        string stateDir,
        string themeTag,
        string scenario,
        AlbumInfo secureInfo,
        Limits limits,
        byte[] secret,
        JsonSerializerOptions json)
    {
        string caseStateDir = Path.Combine(stateDir, $"look-end-{scenario}-{themeTag}");
        Directory.CreateDirectory(caseStateDir);
        WireReply JsonWire(object payload, HttpStatusCode status = HttpStatusCode.OK) =>
            new(JsonSerializer.SerializeToUtf8Bytes(payload, json), status, ConnectCheckCertMark);

        var stopDuringBatch = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        MainWindow? window = null;
        window = new MainWindow(caseStateDir, () => lookFolder, enableNewUi: true)
        {
            ComputerNameOverride = "FamilyPC",
            LookDelayOverride = (_, _) => Task.CompletedTask,
            LookCopyReaderOverride = scenario == "finished-heic"
                ? (photo, stop) =>
                {
                    if (photo.Relative.EndsWith("u01.jpg", StringComparison.OrdinalIgnoreCase))
                        return Task.FromResult(LookPicture.Later);
                    return SmallCopy.ReadAsync(photo, stop);
                }
                : null,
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
                    {
                        int left = scenario == "broken" ? 2 : scenario == "tomorrow" ? 1 : 500;
                        return JsonWire(new { members = new[] { "lia", "mira" }, left, rule = 1 });
                    }
                    if (scenario == "broken")
                        return JsonWire(new { code = "reader", wait = 2 }, HttpStatusCode.ServiceUnavailable);
                    if (scenario == "tomorrow")
                        return JsonWire(new { code = "limit", wait = 3600 }, HttpStatusCode.TooManyRequests);
                    if (scenario == "learning")
                        return JsonWire(new { code = "learning" }, HttpStatusCode.Conflict);
                    if (scenario == "stopped")
                    {
                        stopDuringBatch.TrySetResult();
                        await Task.Delay(5000, ct);
                    }
                    // finished-heic: answer all sent copies as family
                    byte[] raw = await req.Content!.ReadAsByteArrayAsync(ct);
                    int nl = Array.IndexOf(raw, (byte)'\n');
                    using var doc = JsonDocument.Parse(raw.AsMemory(0, nl));
                    int n = doc.RootElement.GetProperty("pictures").GetArrayLength();
                    return JsonWire(new { answers = Enumerable.Repeat("family", n).ToArray(), left = 500 - n });
                }
                return JsonWire(new { error = "Not found" }, HttpStatusCode.NotFound);
            }
        };
        window.Show();
        try
        {
            await WaitUntil(() => window.NewEntryHost.Visibility == Visibility.Visible && window.EntryView != null && window.MediaView != null,
                $"Ending test {scenario} loaded");
            var entryView = window.EntryView!;
            var entry = window.EntryState!;
            var famView = window.FamilyView!;
            var fam = window.FamilyState!;
            var mediaView = window.MediaView!;
            var media = window.MediaState!;

            await window.ScanInEntryAsync(EntrySourceKind.Takeout, lookFolder);
            await WaitUntil(() => entry.Page == EntryPage.Code, $"{scenario}: scanned");
            entryView.EntryAddressInput.Text = url;
            entry.EditCode();
            entryView.Sync();
            entryView.EntryCodeInput.Password = ConnectCheckCode;
            await window.ConnectInEntryAsync(allowRetryWhenUnreachable: true);
            await WaitUntil(() => entry.IsConnected && entry.ConnectedPerson?.Id == "lia", $"{scenario}: connected");
            Click(entryView.PrimaryButton);
            await WaitUntil(() => entry.Page == EntryPage.Family, $"{scenario}: family");
            fam.Apply(FamilyChoice.Family, ["Lia"]);
            famView.Sync();
            Click(famView.ChooseMediaButton);
            await WaitUntil(() => entry.Page == EntryPage.Media && media.CanOfferFamilySearch, $"{scenario}: media ready");

            mediaView.FamilySearchCheckBox.IsChecked = true;
            await WaitUntil(() => media.FamilySearchEnabled, $"{scenario}: search enabled");

            if (scenario == "stopped")
            {
                var runTask = window.CheckSelectionInMediaAsync();
                await stopDuringBatch.Task;
                await WaitUntil(() => media.IsChecking && mediaView.StopButton.IsVisible, "stopped: Stop button visible");
                Click(mediaView.StopButton);
                await runTask;
                await WaitUntil(() => !media.IsChecking && window.NewEntryHost.Visibility == Visibility.Visible
                    && mediaView.SelectionPanel.Visibility == Visibility.Visible,
                    "Stopped must return to Step 4 Media view");
                return;
            }

            var reviewView = window.ReviewView!;
            await window.CheckSelectionInMediaAsync();
            await WaitUntil(() => !media.IsChecking
                && entry.Page == EntryPage.Review
                && ReferenceEquals(window.NewEntryHost.Content, reviewView)
                && reviewView.ReviewBannerCard.Visibility == Visibility.Visible,
                $"Ending '{scenario}' must proceed to Fluent Review with notice visible");

            LookEnd expectedEnd = scenario switch
            {
                "broken" => LookEnd.Broken,
                "tomorrow" => LookEnd.Tomorrow,
                "learning" => LookEnd.Learning,
                _ => LookEnd.Finished
            };
            Check(media.FamilySearchEnd == expectedEnd, $"Scenario '{scenario}': expected {expectedEnd}, got {media.FamilySearchEnd}");
            if (scenario == "finished-heic")
            {
                Check(media.FamilySearchUnreadableCount == 1 && media.FamilySearchSureIds.Count == 9
                    && reviewView.ReviewBannerText.Text.Contains(Strings.Uk ? "не вдалося відкрити" : "could not be opened", StringComparison.Ordinal),
                    $"finished-heic must report 1 unreadable photo and 9 sure matches, got '{reviewView.ReviewBannerText.Text}'");
            }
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
