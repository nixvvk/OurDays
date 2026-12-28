using System.Diagnostics;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Text.Json;
using OurDays.Import;

internal static partial class DesktopUiCheck
{
    // Smallest valid 1x1 JPEG so WPF BitmapImage decodes real thumbnails during the UI walk-through.
    private static readonly byte[] MinimalJpeg =
    [
        0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x10, 0x4A, 0x46, 0x49, 0x46, 0x00, 0x01, 0x01, 0x00, 0x00, 0x01,
        0x00, 0x01, 0x00, 0x00, 0xFF, 0xDB, 0x00, 0x43, 0x00, 0x08, 0x06, 0x06, 0x07, 0x06, 0x05, 0x08,
        0x07, 0x07, 0x07, 0x09, 0x09, 0x08, 0x0A, 0x0C, 0x14, 0x0D, 0x0C, 0x0B, 0x0B, 0x0C, 0x19, 0x12,
        0x13, 0x0F, 0x14, 0x1D, 0x1A, 0x1F, 0x1E, 0x1D, 0x1A, 0x1C, 0x1C, 0x20, 0x24, 0x2E, 0x27, 0x20,
        0x22, 0x2C, 0x23, 0x1C, 0x1C, 0x28, 0x37, 0x29, 0x2C, 0x30, 0x31, 0x34, 0x34, 0x34, 0x1F, 0x27,
        0x39, 0x3D, 0x38, 0x32, 0x3C, 0x2E, 0x33, 0x34, 0x32, 0xFF, 0xC0, 0x00, 0x0B, 0x08, 0x00, 0x01,
        0x00, 0x01, 0x01, 0x01, 0x11, 0x00, 0xFF, 0xC4, 0x00, 0x1F, 0x00, 0x00, 0x01, 0x05, 0x01, 0x01,
        0x01, 0x01, 0x01, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x02, 0x03, 0x04,
        0x05, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B, 0xFF, 0xC4, 0x00, 0xB5, 0x10, 0x00, 0x02, 0x01, 0x03,
        0x03, 0x02, 0x04, 0x03, 0x05, 0x05, 0x04, 0x04, 0x00, 0x00, 0x01, 0x7D, 0x01, 0x02, 0x03, 0x00,
        0x04, 0x11, 0x05, 0x12, 0x21, 0x31, 0x41, 0x06, 0x13, 0x51, 0x61, 0x07, 0x22, 0x71, 0x14, 0x32,
        0x81, 0x91, 0xA1, 0x08, 0x23, 0x42, 0xB1, 0xC1, 0x15, 0x52, 0xD1, 0xF0, 0x24, 0x33, 0x62, 0x72,
        0x82, 0x09, 0x0A, 0x16, 0x17, 0x18, 0x19, 0x1A, 0x25, 0x26, 0x27, 0x28, 0x29, 0x2A, 0x34, 0x35,
        0x36, 0x37, 0x38, 0x39, 0x3A, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48, 0x49, 0x4A, 0x53, 0x54, 0x55,
        0x56, 0x57, 0x58, 0x59, 0x5A, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68, 0x69, 0x6A, 0x73, 0x74, 0x75,
        0x76, 0x77, 0x78, 0x79, 0x7A, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88, 0x89, 0x8A, 0x92, 0x93, 0x94,
        0x95, 0x96, 0x97, 0x98, 0x99, 0x9A, 0xA2, 0xA3, 0xA4, 0xA5, 0xA6, 0xA7, 0xA8, 0xA9, 0xAA, 0xB2,
        0xB3, 0xB4, 0xB5, 0xB6, 0xB7, 0xB8, 0xB9, 0xBA, 0xC2, 0xC3, 0xC4, 0xC5, 0xC6, 0xC7, 0xC8, 0xC9,
        0xCA, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9, 0xDA, 0xE1, 0xE2, 0xE3, 0xE4, 0xE5, 0xE6,
        0xE7, 0xE8, 0xE9, 0xEA, 0xF1, 0xF2, 0xF3, 0xF4, 0xF5, 0xF6, 0xF7, 0xF8, 0xF9, 0xFA, 0xFF, 0xDA,
        0x00, 0x08, 0x01, 0x01, 0x00, 0x00, 0x3F, 0x00, 0xFB, 0xD5, 0xDB, 0x20, 0xA8, 0xF1, 0x7F, 0xFF,
        0xD9
    ];

    private sealed record UiResult(bool Ok, string Mode, string[] Steps, string? Details, string? Error);

    public static async Task RunAsync(string parentRoot)
    {
        if (!OperatingSystem.IsWindows()) return;

        string desktopProject = FindDesktopProject();
        string exePath = BuildDesktopApp(desktopProject);

        string photoFolder = Path.Combine(parentRoot, "p4-photos");
        Directory.CreateDirectory(photoFolder);
        for (int i = 1; i <= 3; i++)
        {
            string name = $"p{i}.jpg";
            // Vary trailing comment byte slightly so each JPEG has distinct bytes and hash.
            byte[] jpeg = [.. MinimalJpeg, (byte)i];
            File.WriteAllBytes(Path.Combine(photoFolder, name), jpeg);
            File.WriteAllText(
                Path.Combine(photoFolder, $"{name}.json"),
                JsonSerializer.Serialize(new
                {
                    people = new[] { new { name = "Iv" } },
                    photoTakenTime = new { timestamp = (1757000000 + i * 3600).ToString() }
                }),
                Encoding.UTF8);
        }

        // 0. Non-loopback address must be refused immediately with exit code 2.
        var (refusedExit, refusedResult) = RunDesktopWithExit(exePath,
            ["--verify-ui", "--url", "https://album.example.test/", "--folder", photoFolder, "--state-dir", Path.Combine(parentRoot, "p4-state-refused"), "--mode", "full"],
            Path.Combine(parentRoot, "p4-result-refused.json"));
        Assert(refusedExit == 2 && !refusedResult.Ok && (refusedResult.Error?.Contains("loopback", StringComparison.OrdinalIgnoreCase) ?? false),
            $"Expected exit 2 loopback refusal, got exit={refusedExit}, ok={refusedResult.Ok}, error={refusedResult.Error}");

        // English run: walk all 5 steps, close window mid-import after photo 1, reopen & click Resume import, then second run sends 0.
        string stateDir = Path.Combine(parentRoot, "p4-state-en");
        await using (var server = new LoopbackAlbumServer { HoldSecondUpload = true })
        {
            string url = server.Url;

            // 1. Interrupt mid-import by closing MainWindow when photo 2 starts sending.
            var r1 = RunDesktop(exePath,
                ["--verify-ui", "--url", url, "--folder", photoFolder, "--state-dir", stateDir, "--mode", "interrupt-after-1"],
                Path.Combine(parentRoot, "p4-result-1.json"));
            Assert(r1.Ok, $"P4 run 1 (interrupt) failed: {r1.Error}");
            Assert(r1.Steps.Contains("step-2-scans-update") && r1.Steps.Contains("step-2-unlabelled-update"),
                "Explain how to enable both unavailable options");
            Assert(r1.Steps.Contains("step-2-scans-hidden"), "Expected ScansPanel hidden for an album without scans");
            Assert(server.BatchesCreated == 1, $"Expected 1 batch after interrupt, got {server.BatchesCreated}");
            Assert(server.ReceivedInFirstBatch == 1, $"Expected 1 received photo before close, got {server.ReceivedInFirstBatch}");
            Assert(server.PublishedCount == 0, $"Expected 0 published photos before resume, got {server.PublishedCount}");
            var savedBeforeResume = new StateStore(stateDir).Load(new Uri(url), server.AlbumId, server.Generation);
            Assert(savedBeforeResume?.Pending != null && savedBeforeResume.Generation == server.Generation,
                "Expected saved pending batch with 64-bit generation on disk after mid-import close");

            // The demo, in both languages, on a PC that has this unfinished import.
            CheckDemo(exePath, photoFolder, parentRoot, stateDir, server);

            // 2. Reopen a brand-new OurDays.exe process, click "Resume import" on the banner, finish the same batch.
            server.HoldSecondUpload = false;
            var r2 = RunDesktop(exePath,
                ["--verify-ui", "--url", url, "--folder", photoFolder, "--state-dir", stateDir, "--mode", "resume"],
                Path.Combine(parentRoot, "p4-result-2.json"));
            Assert(r2.Ok, $"P4 run 2 (resume) failed: {r2.Error}");
            Assert(server.BatchesCreated == 1, $"Resume should finish the same batch (expected 1 batch, got {server.BatchesCreated})");
            Assert(server.PublishedCount == 3, $"Expected 3 published photos after resume, got {server.PublishedCount}");
            Assert(server.DuplicateUploads == 0, $"Expected photo 1 not to be uploaded twice, got {server.DuplicateUploads} duplicates");
            var savedAfterResume = new StateStore(stateDir).Load(new Uri(url), server.AlbumId, server.Generation);
            Assert(savedAfterResume?.Pending == null, "Expected pending batch cleared after resume finished");

            // 3. Third OurDays.exe process walks all 5 steps again and verifies 0 new photos are sent.
            var r3 = RunDesktop(exePath,
                ["--verify-ui", "--url", url, "--folder", photoFolder, "--state-dir", stateDir, "--mode", "second-run"],
                Path.Combine(parentRoot, "p4-result-3.json"));
            Assert(r3.Ok, $"P4 run 3 (second-run) failed: {r3.Error}");
            Assert(r3.Steps.Contains("step-2-scans-hidden"), "Expected ScansPanel hidden on repeat run for an album without scans");
            Assert(server.BatchesCreated == 1 && server.PublishedCount == 3,
                $"Second run should send nothing again (batches={server.BatchesCreated}, published={server.PublishedCount})");

            // 3b. Last-import date proposal, two-line people-change note, and user override in both languages.
            string liFolder = Path.Combine(parentRoot, "p4-last-import-photos");
            string liState = Path.Combine(parentRoot, "p4-last-import-state");
            Directory.CreateDirectory(liFolder);
            byte[] ivJpeg = [.. MinimalJpeg, 10];
            File.WriteAllBytes(Path.Combine(liFolder, "iv.jpg"), ivJpeg);
            File.WriteAllText(Path.Combine(liFolder, "iv.jpg.json"),
                JsonSerializer.Serialize(new { people = new[] { new { name = "Iv" } }, photoTakenTime = new { timestamp = "1757003600" } }),
                Encoding.UTF8);
            byte[] kitJpeg = [.. MinimalJpeg, 11];
            File.WriteAllBytes(Path.Combine(liFolder, "kit.jpg"), kitJpeg);
            File.WriteAllText(Path.Combine(liFolder, "kit.jpg.json"),
                JsonSerializer.Serialize(new { people = new[] { new { name = "Kit" } }, photoTakenTime = new { timestamp = "1756917200" } }),
                Encoding.UTF8);
            var rLi1 = RunDesktop(exePath,
                ["--verify-ui", "--url", url, "--folder", liFolder, "--state-dir", liState, "--mode", "full", "--keep-out", "Kit"],
                Path.Combine(parentRoot, "p4-result-li-1.json"));
            Assert(rLi1.Ok, $"P4 last-import seed run failed: {rLi1.Error}");
            foreach (string[] lang in new[] { Array.Empty<string>(), ["--uk"] })
            {
                var rLi = RunDesktop(exePath,
                    ["--verify-ui", "--url", url, "--folder", liFolder, "--state-dir", liState, "--mode", "last-import", .. lang],
                    Path.Combine(parentRoot, $"p4-result-li-check-{lang.Length}.json"));
                Assert(rLi.Ok && rLi.Steps.Contains("last-import-proposed")
                    && rLi.Steps.Contains("last-import-more-people-note")
                    && rLi.Steps.Contains("last-import-user-override"),
                    $"P4 last-import window check ({lang.Length}) failed: {rLi.Error}");
            }

            // 3c. A brand-new Takeout folder for the same album offers the other export's day without setting it.
            string liOtherFolder = Path.Combine(parentRoot, "p4-last-import-other");
            Directory.CreateDirectory(liOtherFolder);
            byte[] otherJpeg = [.. MinimalJpeg, 12];
            File.WriteAllBytes(Path.Combine(liOtherFolder, "new.jpg"), otherJpeg);
            File.WriteAllText(Path.Combine(liOtherFolder, "new.jpg.json"),
                JsonSerializer.Serialize(new { people = new[] { new { name = "Iv" } }, photoTakenTime = new { timestamp = "1757090000" } }),
                Encoding.UTF8);
            foreach (string[] lang in new[] { Array.Empty<string>(), ["--uk"] })
            {
                var rOther = RunDesktop(exePath,
                    ["--verify-ui", "--url", url, "--folder", liOtherFolder, "--state-dir", liState, "--mode", "other-export", .. lang],
                    Path.Combine(parentRoot, $"p4-result-other-export-{lang.Length}.json"));
                Assert(rOther.Ok && rOther.Steps.Contains("other-export-offered")
                    && rOther.Steps.Contains("other-export-applied"),
                    $"P4 other-export window check ({lang.Length}) failed: {rOther.Error}");
            }
        }

        // 4. Ukrainian UI full 5-step run against a fresh disposable album that advertises scans:true.
        string ukStateDir = Path.Combine(parentRoot, "p4-state-uk");
        await using (var ukServer = new LoopbackAlbumServer { SupportsScans = true })
        {
            var r4 = RunDesktop(exePath,
                ["--verify-ui", "--url", ukServer.Url, "--folder", photoFolder, "--state-dir", ukStateDir, "--mode", "full", "--uk"],
                Path.Combine(parentRoot, "p4-result-4.json"));
            Assert(r4.Ok, $"P4 run 4 (Ukrainian full) failed: {r4.Error}");
            Assert(r4.Steps.Contains("step-2-unlabelled-update") && !r4.Steps.Contains("step-2-scans-update"),
                "In Ukrainian explain only the unavailable option");
            Assert(r4.Steps.Contains("step-2-scans-visible"), "Expected ScansPanel visible for an album advertising scans:true");
            Assert(ukServer.PublishedCount == 3, $"Expected 3 published photos in Ukrainian run, got {ukServer.PublishedCount}");
        }

        // 5. Freshly installed album with zero members connects cleanly and disables tagging/Send without crashing.
        string emptyStateDir = Path.Combine(parentRoot, "p4-state-empty-members");
        await using (var emptyServer = new LoopbackAlbumServer { EmptyMembers = true })
        {
            var r5 = RunDesktop(exePath,
                ["--verify-ui", "--url", emptyServer.Url, "--folder", photoFolder, "--state-dir", emptyStateDir, "--mode", "empty-members"],
                Path.Combine(parentRoot, "p4-result-5.json"));
            Assert(r5.Ok, $"P4 run 5 (empty-members) failed: {r5.Error}");
            Assert(r5.Steps.Contains("step-3-empty-members-disabled"), "Expected Step 3 disabled tagging/Send check for empty-member album");
            Assert(emptyServer.BatchesCreated == 0, $"Expected 0 batches for empty-member album, got {emptyServer.BatchesCreated}");
        }

        // 6. Plain folder import without names (unlabelledImport + backgroundImport + processingProgress) on an empty-member album.
        string bgStateDir = Path.Combine(parentRoot, "p4-state-bg-unlabelled");
        await using (var bgServer = new LoopbackAlbumServer
        {
            EmptyMembers = true,
            BackgroundImport = true,
            ProcessingProgress = true,
            UnlabelledImport = true
        })
        {
            var r6 = RunDesktop(exePath,
                ["--verify-ui", "--url", bgServer.Url, "--folder", photoFolder, "--state-dir", bgStateDir, "--mode", "background-unlabelled", "--takeout", "false"],
                Path.Combine(parentRoot, "p4-result-6.json"));
            Assert(r6.Ok, $"P4 run 6 (background-unlabelled) failed: {r6.Error}");
            Assert(r6.Steps.Contains("step-2-unlabelled-enabled") && r6.Steps.Contains("background-unlabelled-finished"),
                "Expected background unlabelled steps in P4 run 6");
            Assert(bgServer.QueuedBatches == 1 && bgServer.QueuedRecognizeCount == 3,
                $"Expected 1 queued batch with 3 recognize:true photos, got batches={bgServer.QueuedBatches}, recognize={bgServer.QueuedRecognizeCount}");
        }

        // 7. Dark appearance rendered closed-ComboBox face pixel check + High Contrast startup & runtime toggle check.
        string darkStateDir = Path.Combine(parentRoot, "p4-state-dark");
        await using (var darkServer = new LoopbackAlbumServer { RecordsSenders = true, CreateMembers = true })
        {
            var r7 = RunDesktop(exePath,
                ["--verify-ui", "--url", darkServer.Url, "--folder", photoFolder, "--state-dir", darkStateDir, "--mode", "dark-theme"],
                Path.Combine(parentRoot, "p4-result-7.json"),
                new Dictionary<string, string> { ["OURDAYS_WINDOWS_THEME"] = "dark" });
            Assert(r7.Ok, $"P4 run 7 (dark-theme ComboBox face pixels) failed: {r7.Error}");
            Assert(r7.Steps.Contains("step-2-dark-comboboxes-verified")
                && r7.Steps.Contains("step-3-dark-comboboxes-verified")
                && r7.Steps.Contains("dark-hc-roundtrip-verified"),
                "Expected Step 2 & Step 3 Dark ComboBox rendered-face and High Contrast round-trip steps");

            var r8 = RunDesktop(exePath,
                ["--verify-ui", "--url", darkServer.Url, "--folder", photoFolder, "--state-dir", Path.Combine(parentRoot, "p4-state-hc"), "--mode", "high-contrast"],
                Path.Combine(parentRoot, "p4-result-8.json"),
                new Dictionary<string, string> { ["OURDAYS_WINDOWS_THEME"] = "high-contrast" });
            Assert(r8.Ok && r8.Steps.Contains("hc-startup-verified") && r8.Steps.Contains("hc-runtime-toggle-verified"),
                $"P4 run 8 (high-contrast startup) failed: {r8.Error}");

            var rDpi = RunDesktop(exePath,
                ["--verify-ui", "--url", darkServer.Url, "--folder", photoFolder, "--state-dir", Path.Combine(parentRoot, "p4-state-dpi"), "--mode", "dpi"],
                Path.Combine(parentRoot, "p4-result-dpi.json"));
            Assert(rDpi.Ok && rDpi.Steps.Contains("dpi-pmv2-verified") && rDpi.Steps.Contains("dpi-100-verified")
                && rDpi.Steps.Contains("dpi-150-verified") && rDpi.Steps.Contains("dpi-roundtrip-verified"),
                $"P4 DPI check failed: {rDpi.Error}");
            Console.WriteLine($"  DPI: {rDpi.Details}");
        }

        // 8. "Photos and videos" from a plain folder, in both languages.
        string mixed = Path.Combine(parentRoot, "p4-videos");
        Directory.CreateDirectory(mixed);
        File.WriteAllBytes(Path.Combine(mixed, "p1.jpg"), MinimalJpeg);
        File.WriteAllBytes(Path.Combine(mixed, "v1.mov"), VideoChecks.Clip(41, 30_000));
        File.WriteAllBytes(Path.Combine(mixed, "VID-20260101-WA0001.mov"), VideoChecks.Clip(42, 30_000));      // taken out by its app
        foreach (bool uk in new[] { false, true })
        {
            var (videos, photos) = VideoChoiceChecks.Albums(background: !uk);
            using var server = new Loopback(new VideoChoiceChecks.Both(videos, photos));
            string[] language = uk ? ["--uk"] : [];
            UiResult Walk(string mode, string result) => RunDesktop(exePath,
                ["--verify-ui", "--url", server.Url, "--folder", mixed, "--state-dir", Path.Combine(parentRoot, "p4-state-videos-" + uk), "--mode", mode, "--takeout", "false", .. language],
                Path.Combine(parentRoot, $"p4-result-{result}-{uk}.json"));
            var r9 = Walk("videos", "videos");
            Assert(r9.Ok && r9.Steps.Contains("videos-finished"), $"P4 run 9 (photos and videos) failed: {r9.Error}");
            Assert(r9.Details?.Contains(uk ? "Відео: додано 1" : "Videos: 1 added", StringComparison.Ordinal) == true, $"Expected one video added, got: {r9.Details}");
            Assert(photos.TotalUploads == 1 && videos.Files.Length == 1, "Expected one photo and one video in the album");
            foreach (string expected in new[] { "2", "1" })
            {
                var again = Walk("videos-again", "again-" + expected);
                Assert(again.Ok && again.Details == expected, $"Expected to start with choice {expected}, got: {again.Details} {again.Error}");
            }
        }

        // 9. Connect-by-code, same-library prompt, "Nothing was sent" refusals, and confirmation dialog (EN + UK + 150% text size).
        string? shotsDir = Environment.GetEnvironmentVariable("OURDAYS_UI_SHOTS");
        await using (var plainAlbum = new LoopbackAlbumServer { RecordsSenders = true })
        await using (var peopleAlbum = new LoopbackAlbumServer { RecordsSenders = true, People = 1, SecurePort = 8780 })
        {
            foreach (bool uk in new[] { false, true })
            {
                var args = new List<string>
                {
                    "--verify-ui", "--url", peopleAlbum.Url, "--plain-url", plainAlbum.Url,
                    "--folder", photoFolder, "--state-dir", Path.Combine(parentRoot, "p4-state-connect-" + (uk ? "uk" : "en")),
                    "--mode", "connect-ui"
                };
                if (!string.IsNullOrWhiteSpace(shotsDir))
                {
                    args.Add("--shots-dir");
                    args.Add(shotsDir);
                }
                if (uk) args.Add("--uk");
                var rConn = RunDesktop(exePath, [.. args], Path.Combine(parentRoot, $"p4-result-connect-{(uk ? "uk" : "en")}.json"));
                Assert(rConn.Ok
                    && rConn.Steps.Contains("plain-album-unchanged")
                    && rConn.Steps.Contains("code-link-shown")
                    && rConn.Steps.Contains("wrong-code-error")
                    && rConn.Steps.Contains("connected-same-library")
                    && rConn.Steps.Contains("connected-150-verified")
                    && rConn.Steps.Contains("same-library-yes")
                    && rConn.Steps.Contains("all-refusals-verified")
                    && rConn.Steps.Contains("nameless-dialog-verified")
                    && rConn.Steps.Contains("nameless-opt-out-verified"),
                    $"P4 run 9 (connect-ui {(uk ? "uk" : "en")}) failed: {rConn.Error}");

                // End-to-end mid-send connection ended -> new code -> resume without duplicates + HTTP password warning.
                string[] midArgs = uk
                    ? ["--verify-ui", "--url", peopleAlbum.Url, "--folder", photoFolder, "--state-dir", Path.Combine(parentRoot, "p4-state-mid-uk"), "--mode", "connect-mid-send", "--uk"]
                    : ["--verify-ui", "--url", peopleAlbum.Url, "--folder", photoFolder, "--state-dir", Path.Combine(parentRoot, "p4-state-mid-en"), "--mode", "connect-mid-send"];
                var rMid = RunDesktop(exePath, midArgs, Path.Combine(parentRoot, $"p4-result-mid-{(uk ? "uk" : "en")}.json"));
                Assert(rMid.Ok
                    && rMid.Steps.Contains("http-password-warning-verified")
                    && rMid.Steps.Contains("before-first-nothing-sent")
                    && rMid.Steps.Contains("mid-send-stopped")
                    && rMid.Steps.Contains("mid-send-resumed-no-dups"),
                    $"P4 run 9b (connect-mid-send {(uk ? "uk" : "en")}) failed: {rMid.Error}");
            }

            // "No, another library" across a real app restart (two OurDays.exe processes sharing one state dir & DPAPI key store).
            string noLibState = Path.Combine(parentRoot, "p4-state-no-lib");
            var rNoLib1 = RunDesktop(exePath,
                ["--verify-ui", "--url", peopleAlbum.Url, "--folder", photoFolder, "--state-dir", noLibState, "--mode", "connect-no-library-1"],
                Path.Combine(parentRoot, "p4-result-no-lib-1.json"));
            Assert(rNoLib1.Ok && rNoLib1.Steps.Contains("same-library-no-saved"),
                $"P4 run 9c (connect-no-library-1) failed: {rNoLib1.Error}");

            var rNoLib2 = RunDesktop(exePath,
                ["--verify-ui", "--url", peopleAlbum.Url, "--folder", photoFolder, "--state-dir", noLibState, "--mode", "connect-no-library-2"],
                Path.Combine(parentRoot, "p4-result-no-lib-2.json"));
            Assert(rNoLib2.Ok && rNoLib2.Steps.Contains("same-library-no-persisted"),
                $"P4 run 9d (connect-no-library-2 after restart) failed: {rNoLib2.Error}");

            // 10. Step 8 Fluent entry UI (default-OFF check, Light EN, Dark UK, High Contrast at 200% DPI + screenshots).
            foreach (var (theme, tag, uk) in new[] { ("light", "light", false), ("dark", "dark", true), ("high-contrast", "hc", false) })
            {
                var entryArgs = new List<string>
                {
                    "--verify-ui", "--url", peopleAlbum.Url, "--folder", photoFolder,
                    "--state-dir", Path.Combine(parentRoot, $"p4-state-entry-{tag}"),
                    "--mode", "entry-ui", "--theme-tag", tag
                };
                if (!string.IsNullOrWhiteSpace(shotsDir))
                {
                    entryArgs.Add("--shots-dir");
                    entryArgs.Add(shotsDir);
                }
                if (uk) entryArgs.Add("--uk");
                var rEntry = RunDesktop(exePath, [.. entryArgs], Path.Combine(parentRoot, $"p4-result-entry-{tag}.json"),
                    new Dictionary<string, string> { ["OURDAYS_WINDOWS_THEME"] = theme });
                Assert(rEntry.Ok
                    && rEntry.Steps.Contains("default-switch-off-verified")
                    && rEntry.Steps.Contains("entry-source-verified")
                    && rEntry.Steps.Contains("entry-larger-text-verified")
                    && rEntry.Steps.Contains("entry-reading-verified")
                    && rEntry.Steps.Contains("entry-folder-confirm-verified")
                    && rEntry.Steps.Contains("entry-denied-verified")
                    && rEntry.Steps.Contains("entry-code-validation-verified")
                    && rEntry.Steps.Contains("entry-unreachable-verified")
                    && rEntry.Steps.Contains("entry-connected-handoff-verified"),
                    $"P4 run 10 (entry-ui {tag}) failed: {rEntry.Error}");
                if (tag == "hc")
                    Assert(rEntry.Steps.Contains("entry-hc-200-verified"), $"Expected entry-hc-200-verified in {tag}");
            }

            // 11. Step 9 Fluent Family UI (empty album, Include all -> Group hint, bulk apply, Send/Back persistence,
            //     Refresh -> folded automatic matches "One new name", Light EN, Dark UK, High Contrast 200% DPI + screenshots).
            string familyFolder = Path.Combine(parentRoot, "Winter export");
            Directory.CreateDirectory(familyFolder);
            int photoIdx = 10;
            foreach (var (personName, count) in new[] { ("Lia", 5), ("Mira", 4), ("Theo", 3), ("Alex", 2), ("Robin", 1) })
            {
                for (int k = 0; k < count; k++)
                {
                    string file = $"f_{photoIdx}.jpg";
                    byte[] jpeg = [.. MinimalJpeg, (byte)(photoIdx & 0xFF)];
                    File.WriteAllBytes(Path.Combine(familyFolder, file), jpeg);
                    File.WriteAllText(
                        Path.Combine(familyFolder, $"{file}.json"),
                        JsonSerializer.Serialize(new
                        {
                            people = new[] { new { name = personName } },
                            photoTakenTime = new { timestamp = (1758000000 + photoIdx * 3600).ToString() }
                        }),
                        Encoding.UTF8);
                    photoIdx++;
                }
            }

            foreach (var (theme, tag, uk) in new[] { ("light", "light", false), ("dark", "dark", true), ("high-contrast", "hc", false) })
            {
                await using var familyAlbum = new LoopbackAlbumServer
                {
                    AlbumName = "Willow family",
                    EmptyMembers = true,
                    SuggestMembers = true
                };
                var famArgs = new List<string>
                {
                    "--verify-ui", "--url", familyAlbum.Url, "--folder", familyFolder,
                    "--state-dir", Path.Combine(parentRoot, $"p4-state-family-{tag}"),
                    "--mode", "family-ui", "--theme-tag", tag
                };
                if (!string.IsNullOrWhiteSpace(shotsDir))
                {
                    famArgs.Add("--shots-dir");
                    famArgs.Add(shotsDir);
                }
                if (uk) famArgs.Add("--uk");
                var rFam = RunDesktop(exePath, [.. famArgs], Path.Combine(parentRoot, $"p4-result-family-{tag}.json"),
                    new Dictionary<string, string> { ["OURDAYS_WINDOWS_THEME"] = theme });
                Assert(rFam.Ok
                    && rFam.Steps.Contains("family-include-all-verified")
                    && rFam.Steps.Contains("family-people-verified")
                    && rFam.Steps.Contains("family-back-persists-sent-verified")
                    && rFam.Steps.Contains("family-matches-folded-verified")
                    && rFam.Steps.Contains("family-choose-media-verified"),
                    $"P4 run 11 (family-ui {tag}) failed: {rFam.Error}");
                if (tag == "hc")
                    Assert(rFam.Steps.Contains("family-hc-200-verified"), $"Expected family-hc-200-verified in {tag}");
            }

            // 12. Step 10 Fluent Media & Check UI (Light EN, Dark UK, High Contrast 200% DPI + screenshots).
            foreach (var (theme, tag, uk) in new[] { ("light", "light", false), ("dark", "dark", true), ("high-contrast", "hc", false) })
            {
                await using var mediaAlbum = new LoopbackAlbumServer
                {
                    AlbumName = "Willow family",
                    UnlabelledImport = true,
                    People = 1,
                    SecurePort = 8780,
                    CustomMembers =
                    [
                        new { id = "lia", name = "Lia", aliases = Array.Empty<string>(), kind = "person", group = "family" },
                        new { id = "mira", name = "Mira", aliases = Array.Empty<string>(), kind = "person", group = "family" },
                        new { id = "theo", name = "Theo", aliases = Array.Empty<string>(), kind = "person", group = "relatives" },
                        new { id = "alex", name = "Alex", aliases = Array.Empty<string>(), kind = "person", group = "family" }
                    ]
                };
                var mediaArgs = new List<string>
                {
                    "--verify-ui", "--url", mediaAlbum.Url, "--folder", familyFolder,
                    "--state-dir", Path.Combine(parentRoot, $"p4-state-media-{tag}"),
                    "--mode", "media-ui", "--theme-tag", tag
                };
                if (!string.IsNullOrWhiteSpace(shotsDir))
                {
                    mediaArgs.Add("--shots-dir");
                    mediaArgs.Add(shotsDir);
                }
                if (uk) mediaArgs.Add("--uk");
                var rMedia = RunDesktop(exePath, [.. mediaArgs], Path.Combine(parentRoot, $"p4-result-media-{tag}.json"),
                    new Dictionary<string, string> { ["OURDAYS_WINDOWS_THEME"] = theme });
                Assert(rMedia.Ok
                    && rMedia.Steps.Contains("media-selection-verified")
                    && rMedia.Steps.Contains("media-check-stop-verified")
                    && rMedia.Steps.Contains("media-review-now-verified")
                    && rMedia.Steps.Contains("small-copy-resize-verified")
                    && rMedia.Steps.Contains("family-look-learning-verified")
                    && rMedia.Steps.Contains("family-look-silent-ui-verified")
                    && rMedia.Steps.Contains("review-one-grid-verified")
                    && rMedia.Steps.Contains("review-untick-back-forward-verified")
                    && rMedia.Steps.Contains("review-large-view-verified"),
                    $"P4 run 12 (media-ui {tag}) failed: {rMedia.Error}");
                if (tag == "hc")
                    Assert(rMedia.Steps.Contains("media-hc-200-verified") && rMedia.Steps.Contains("review-hc-200-verified"),
                        $"Expected media+review 200% DPI HC verified in {tag}");
                else
                    Assert(rMedia.Steps.Contains("family-look-all-endings-verified")
                        && rMedia.Steps.Contains("review-live-append-no-scroll-verified")
                        && rMedia.Steps.Contains("review-send-stops-search-verified"),
                        $"Expected family-look endings, live append, and Send-stops-search verified in {tag}");
                if (tag == "light")
                {
                    Assert(rMedia.Steps.Contains("review-20k-scale-verified"), "Expected review-20k-scale-verified in light");
                    Console.WriteLine(rMedia.Details);
                }
            }
        }
    }

    private static string FindDesktopProject()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir != null)
        {
            string direct = Path.Combine(dir.FullName, "Desktop", "Desktop.csproj");
            if (File.Exists(direct)) return direct;
            string nested = Path.Combine(dir.FullName, "windows", "Desktop", "Desktop.csproj");
            if (File.Exists(nested)) return nested;
            dir = dir.Parent;
        }
        throw new FileNotFoundException("Could not locate windows/Desktop/Desktop.csproj.");
    }

    private static string BuildDesktopApp(string desktopProject)
    {
        var psi = new ProcessStartInfo("dotnet", $"build \"{desktopProject}\" -c Debug --nologo -v q")
        {
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false
        };
        using var proc = Process.Start(psi) ?? throw new InvalidOperationException("Failed to start dotnet build for Desktop.");
        string stdout = proc.StandardOutput.ReadToEnd();
        string stderr = proc.StandardError.ReadToEnd();
        if (!proc.WaitForExit(180_000) || proc.ExitCode != 0)
            throw new InvalidOperationException($"Building Desktop failed (exit {proc.ExitCode}):\n{stdout}\n{stderr}");

        string projectDir = Path.GetDirectoryName(desktopProject)!;
        string exe = Path.Combine(projectDir, "bin", "Debug", "net10.0-windows", "OurDays.exe");
        if (!File.Exists(exe))
            throw new FileNotFoundException($"Built OurDays.exe not found at {exe}");
        return exe;
    }

    private static UiResult RunDesktop(string exePath, string[] args, string resultFile, Dictionary<string, string>? env = null) =>
        RunDesktopWithExit(exePath, args, resultFile, env).Result;

    private static (int ExitCode, UiResult Result) RunDesktopWithExit(string exePath, string[] args, string resultFile, Dictionary<string, string>? env = null)
    {
        var psi = new ProcessStartInfo(exePath)
        {
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false
        };
        if (env != null)
        {
            foreach (var (k, v) in env)
                psi.Environment[k] = v;
        }
        foreach (string a in args) psi.ArgumentList.Add(a);
        psi.ArgumentList.Add("--result-file");
        psi.ArgumentList.Add(resultFile);

        using var proc = Process.Start(psi) ?? throw new InvalidOperationException("Failed to start OurDays.exe.");
        var stdoutTask = proc.StandardOutput.ReadToEndAsync();
        var stderrTask = proc.StandardError.ReadToEndAsync();
        if (!proc.WaitForExit(90_000))
        {
            try { proc.Kill(entireProcessTree: true); } catch { }
            string modeArg = string.Join(' ', args);
            throw new TimeoutException($"OurDays.exe timed out ({modeArg}).\nstdout: {(stdoutTask.IsCompleted ? stdoutTask.Result : "")}\nstderr: {(stderrTask.IsCompleted ? stderrTask.Result : "")}");
        }
        string stdout = stdoutTask.GetAwaiter().GetResult();
        string stderr = stderrTask.GetAwaiter().GetResult();
        if (File.Exists(resultFile))
        {
            var parsed = JsonSerializer.Deserialize<UiResult>(
                File.ReadAllText(resultFile, Encoding.UTF8),
                new JsonSerializerOptions(JsonSerializerDefaults.Web));
            if (parsed != null)
            {
                if (proc.ExitCode != 0 && parsed.Ok)
                    return (proc.ExitCode, parsed with { Ok = false, Error = $"Non-zero exit {proc.ExitCode}: {stderr}" });
                return (proc.ExitCode, parsed);
            }
        }
        return (proc.ExitCode, new UiResult(false, "", [], null,
            $"OurDays.exe exited {proc.ExitCode} without writing result file.\nstdout: {stdout}\nstderr: {stderr}"));
    }

    private static void Assert(bool condition, string message)
    {
        if (!condition) throw new Exception(message);
    }

    private sealed class LoopbackAlbumServer : IAsyncDisposable
    {
        private readonly TcpListener listener;
        private readonly CancellationTokenSource stop = new();
        private readonly Task acceptLoop;
        private readonly object gate = new();
        private readonly Dictionary<string, BatchState> batches = new(StringComparer.Ordinal);
        private readonly Dictionary<string, string> known = new(StringComparer.Ordinal);
        private int nextBatch, connections;
        public int Connections => Volatile.Read(ref connections);

        private sealed class BatchState
        {
            public List<string> Files { get; } = [];
            public bool Published { get; set; }
        }

        public bool HoldSecondUpload { get; set; }
        public bool SupportsScans { get; set; }
        public bool EmptyMembers { get; set; }
        public bool RecordsSenders { get; set; }
        public bool CreateMembers { get; set; }
        public bool BackgroundImport { get; set; }
        public bool ProcessingProgress { get; set; }
        public bool UnlabelledImport { get; set; }
        public bool SuggestMembers { get; set; }
        public string AlbumName { get; set; } = "Paper Coast";
        public object[]? CustomMembers { get; set; }
        public int? People { get; set; }
        public int? SecurePort { get; set; }
        public int QueuedBatches { get; private set; }
        public int QueuedRecognizeCount { get; private set; }
        private readonly Dictionary<string, (int Total, bool Sealed, int Polls)> runs = new(StringComparer.Ordinal);
        private readonly Dictionary<(string Run, string Batch), int> queuedByBatch = [];
        public string AlbumId { get; } = "paper-coast-ui";
        public long Generation { get; } = 1765770000123456L;
        public int BatchesCreated { get { lock (gate) return batches.Count; } }
        public int ReceivedInFirstBatch { get { lock (gate) return batches.TryGetValue(1.ToString("x32"), out var b) ? b.Files.Count : 0; } }
        public int PublishedCount { get { lock (gate) return known.Count; } }
        public int DuplicateUploads { get; private set; }
        public string Url { get; }

        public LoopbackAlbumServer()
        {
            listener = new TcpListener(IPAddress.Loopback, 0);
            listener.Start();
            int port = ((IPEndPoint)listener.LocalEndpoint).Port;
            Url = $"http://127.0.0.1:{port}/";
            acceptLoop = Task.Run(AcceptLoopAsync);
        }

        private async Task AcceptLoopAsync()
        {
            while (!stop.IsCancellationRequested)
            {
                TcpClient client;
                try { client = await listener.AcceptTcpClientAsync(stop.Token); }
                catch (OperationCanceledException) { break; }
                catch (ObjectDisposedException) { break; }
                Interlocked.Increment(ref connections);
                _ = Task.Run(() => HandleClientAsync(client));
            }
        }

        private async Task HandleClientAsync(TcpClient client)
        {
            using (client)
            {
                try
                {
                    using var stream = client.GetStream();
                    var (method, path, headers, body) = await ReadHttpRequestAsync(stream, stop.Token);
                    if (string.IsNullOrEmpty(method)) return;

                    var (status, reason, payload) = await RouteAsync(method, path, headers, body, stop.Token);
                    byte[] responseBytes = Encoding.UTF8.GetBytes(JsonSerializer.Serialize(payload));
                    string head = $"HTTP/1.1 {status} {reason}\r\nContent-Type: application/json\r\nContent-Length: {responseBytes.Length}\r\nConnection: close\r\n\r\n";
                    byte[] headBytes = Encoding.ASCII.GetBytes(head);
                    await stream.WriteAsync(headBytes, stop.Token);
                    await stream.WriteAsync(responseBytes, stop.Token);
                    await stream.FlushAsync(stop.Token);
                }
                catch (Exception)
                {
                    // Client closed early (expected during mid-import window close).
                }
            }
        }

        private async Task<(int Status, string Reason, object Payload)> RouteAsync(
            string method, string path, Dictionary<string, string> headers, byte[] body, CancellationToken ct)
        {
            if (method == "GET" && path == "/api/import/info")
            {
                object[] members;
                lock (gate)
                {
                    members = CustomMembers ?? (EmptyMembers
                        ? Array.Empty<object>()
                        : new object[]
                        {
                            new { id = "ivy", name = "Ivy", aliases = new[] { "Iv" }, kind = "person" },
                            new { id = "kit", name = "Kit", aliases = new[] { "Kit" }, kind = "person" },
                            new { id = "pip", name = "Pip", aliases = Array.Empty<string>(), kind = "pet" }
                        });
                }
                var info = new Dictionary<string, object?>
                {
                    ["contract"] = 2,
                    ["album"] = AlbumName,
                    ["albumId"] = AlbumId,
                    ["generation"] = Generation,
                    ["members"] = members
                };
                if (SupportsScans) info["scans"] = true;
                if (RecordsSenders) info["recordsSenders"] = true;
                if (CreateMembers) info["createMembers"] = true;
                if (BackgroundImport) info["backgroundImport"] = true;
                if (ProcessingProgress) info["processingProgress"] = true;
                if (UnlabelledImport) info["unlabelledImport"] = true;
                if (SuggestMembers) info["suggestMembers"] = true;
                if (People != null) info["people"] = People.Value;
                if (SecurePort != null) info["secure"] = new { port = SecurePort.Value };
                return (200, "OK", info);
            }
            if (method == "POST" && path == "/api/import/suggestions")
            {
                return (200, "OK", new { ok = true });
            }
            if (method == "POST" && path == "/__test/approve-four")
            {
                lock (gate)
                {
                    CustomMembers =
                    [
                        new { id = "lia", name = "Lia", aliases = Array.Empty<string>(), kind = "person", group = "family" },
                        new { id = "mira", name = "Mira", aliases = Array.Empty<string>(), kind = "person", group = "family" },
                        new { id = "theo", name = "Theo", aliases = Array.Empty<string>(), kind = "person", group = "relatives" },
                        new { id = "alex", name = "Alex", aliases = Array.Empty<string>(), kind = "person", group = "family" }
                    ];
                }
                return (200, "OK", new { ok = true });
            }
            if (method == "GET" && path == "/api/uploads/status")
            {
                return (200, "OK", new
                {
                    enabled = true,
                    indexReady = true,
                    keepsOriginals = true,
                    maxFileBytes = 40_000_000,
                    maxBatch = 300,
                    formats = new[] { "jpeg", "png", "heic", "webp" }
                });
            }
            if (method == "POST" && path == "/api/import/known")
            {
                using var doc = JsonDocument.Parse(body);
                var matched = new List<string>();
                lock (gate)
                {
                    foreach (var p in doc.RootElement.GetProperty("photos").EnumerateArray())
                    {
                        string id = p.GetProperty("id").GetString() ?? "";
                        string rev = p.GetProperty("rev").GetString() ?? "";
                        if (known.TryGetValue(id, out var knownRev) && knownRev == rev)
                            matched.Add(id);
                    }
                }
                return (200, "OK", new { known = matched });
            }
            if (method == "POST" && path == "/api/import/batches")
            {
                string id;
                lock (gate)
                {
                    id = (++nextBatch).ToString("x32");
                    batches[id] = new BatchState();
                }
                return (201, "Created", new { id });
            }
            if (method == "POST" && path.StartsWith("/api/uploads/batches/", StringComparison.Ordinal)
                && path.EndsWith("/files", StringComparison.Ordinal))
            {
                string batchId = path.Split('/')[4];
                string fileId = headers.GetValueOrDefault("x-upload-id", "");
                bool shouldDelay;
                lock (gate)
                {
                    shouldDelay = HoldSecondUpload && batches.TryGetValue(batchId, out var b) && b.Files.Count >= 1;
                }
                if (shouldDelay)
                {
                    // Hold long enough for MainWindow to observe "Sending photo 2 of 3…" and close cleanly.
                    await Task.Delay(5000, ct);
                    return (503, "Service Unavailable", new { error = "held for interrupt check" });
                }
                lock (gate)
                {
                    if (!batches.TryGetValue(batchId, out var batch))
                        return (404, "Not Found", new { error = "batch not found" });
                    if (batch.Files.Contains(fileId)) DuplicateUploads++;
                    else batch.Files.Add(fileId);
                }
                return (202, "Accepted", new { id = fileId });
            }
            if (method == "GET" && path.StartsWith("/api/uploads/batches/", StringComparison.Ordinal))
            {
                string batchId = path.Split('/')[4];
                lock (gate)
                {
                    if (!batches.TryGetValue(batchId, out var batch))
                        return (404, "Not Found", new { error = "batch not found" });
                    return (200, "OK", new
                    {
                        published = batch.Published,
                        files = batch.Files.Select(id => new { id, status = "ready" }).ToArray()
                    });
                }
            }
            if (method == "POST" && path.StartsWith("/api/import/batches/", StringComparison.Ordinal)
                && path.EndsWith("/finish", StringComparison.Ordinal))
            {
                string batchId = path.Split('/')[4];
                using var doc = JsonDocument.Parse(body);
                var photos = doc.RootElement.GetProperty("photos");
                int added = 0, already = 0;
                lock (gate)
                {
                    if (!batches.TryGetValue(batchId, out var batch))
                        return (404, "Not Found", new { error = "batch not found" });
                    batch.Published = true;
                    foreach (var p in photos.EnumerateArray())
                    {
                        string id = p.GetProperty("id").GetString() ?? "";
                        // Track by revision-independent marker matching our test's stable files.
                        if (known.ContainsKey(id)) already++;
                        else
                        {
                            // Record exact revision from the uploaded files by matching via known check on second run.
                            added++;
                        }
                    }
                    // Save every file revision seen during /api/import/known? Even simpler: store latest revision per id.
                    foreach (string id in batch.Files)
                    {
                        if (latestRevs.TryGetValue(id, out var rev))
                            known[id] = rev;
                    }
                }
                return (200, "OK", new { added, alreadyInAlbum = already, waiting = 0, failed = 0 });
            }
            if (method == "POST" && path.StartsWith("/api/import/batches/", StringComparison.Ordinal)
                && path.EndsWith("/queue", StringComparison.Ordinal))
            {
                string batchId = path.Split('/')[4];
                using var doc = JsonDocument.Parse(body);
                string run = doc.RootElement.GetProperty("run").GetString() ?? "";
                var photos = doc.RootElement.GetProperty("photos").EnumerateArray().ToArray();
                lock (gate)
                {
                    if (!batches.TryGetValue(batchId, out var batch))
                        return (404, "Not Found", new { error = "batch not found" });
                    QueuedBatches++;
                    foreach (var p in photos)
                    {
                        if (p.TryGetProperty("recognize", out var rec) && rec.ValueKind == JsonValueKind.True)
                            QueuedRecognizeCount++;
                    }
                    foreach (string id in batch.Files)
                    {
                        if (latestRevs.TryGetValue(id, out var rev))
                            known[id] = rev;
                    }
                    queuedByBatch[(run, batchId)] = photos.Length;
                    var cur = runs.GetValueOrDefault(run, (Total: 0, Sealed: false, Polls: 0));
                    runs[run] = (cur.Total + photos.Length, cur.Sealed, cur.Polls);
                }
                return (202, "Accepted", new { accepted = photos.Length });
            }
            if (method == "POST" && path == "/api/import/runs/status")
            {
                using var doc = JsonDocument.Parse(body);
                string run = doc.RootElement.GetProperty("run").GetString() ?? "";
                if (doc.RootElement.TryGetProperty("batch", out var bEl))
                {
                    string bid = bEl.GetString() ?? "";
                    lock (gate)
                    {
                        return (200, "OK", new { accepted = queuedByBatch.GetValueOrDefault((run, bid), 0) });
                    }
                }
                lock (gate)
                {
                    if (!runs.TryGetValue(run, out var r))
                        return (404, "Not Found", new { error = "Batch not found" });
                    bool sealedNow = r.Sealed || doc.RootElement.TryGetProperty("seal", out _);
                    int polls = r.Polls + 1;
                    runs[run] = (r.Total, sealedNow, polls);
                    bool includeProc = doc.RootElement.TryGetProperty("includeProcessing", out var ip) && ip.ValueKind == JsonValueKind.True;
                    var stages = new object[]
                    {
                        new { module = "documents", done = r.Total, total = r.Total, active = false, failed = false },
                        new { module = "nudity", done = r.Total, total = r.Total, active = false, failed = false },
                        new { module = "faces", done = polls >= 2 ? r.Total : 0, total = r.Total, active = polls < 2, failed = false },
                        new { module = "series", done = polls >= 2 ? r.Total : 0, total = r.Total, active = false, failed = false },
                        new { module = "covers", done = polls >= 2 ? r.Total : 0, total = r.Total, active = false, failed = false }
                    };
                    if (!includeProc)
                    {
                        return (200, "OK", new
                        {
                            state = "complete",
                            total = r.Total,
                            @checked = r.Total,
                            added = 0,
                            alreadyInAlbum = 0,
                            waiting = r.Total,
                            failed = 0,
                            blocked = 0
                        });
                    }
                    return (200, "OK", new
                    {
                        state = "complete",
                        total = r.Total,
                        @checked = r.Total,
                        added = 0,
                        alreadyInAlbum = 0,
                        waiting = r.Total,
                        failed = 0,
                        blocked = 0,
                        processing = new
                        {
                            state = polls >= 2 ? "complete" : "processing",
                            stages,
                            secondsRemaining = polls >= 2 ? (int?)null : 30
                        }
                    });
                }
            }
            return (404, "Not Found", new { error = "not found" });
        }

        private readonly Dictionary<string, string> latestRevs = new(StringComparer.Ordinal);

        private async Task<(string Method, string Path, Dictionary<string, string> Headers, byte[] Body)> ReadHttpRequestAsync(
            NetworkStream stream, CancellationToken ct)
        {
            var buf = new MemoryStream();
            var chunk = new byte[4096];
            int headerEnd = -1;
            while (headerEnd < 0)
            {
                int n = await stream.ReadAsync(chunk, ct);
                if (n == 0) return ("", "", [], []);
                buf.Write(chunk, 0, n);
                headerEnd = FindHeaderEnd(buf.GetBuffer(), (int)buf.Length);
                if (buf.Length > 64 * 1024 && headerEnd < 0)
                    throw new InvalidOperationException("HTTP headers too large");
            }

            byte[] all = buf.ToArray();
            string headerText = Encoding.ASCII.GetString(all, 0, headerEnd);
            string[] lines = headerText.Split("\r\n", StringSplitOptions.None);
            string[] parts = lines[0].Split(' ');
            string method = parts[0];
            string path = parts.Length > 1 ? parts[1].Split('?')[0] : "/";
            var headers = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            for (int i = 1; i < lines.Length; i++)
            {
                int colon = lines[i].IndexOf(':');
                if (colon > 0)
                    headers[lines[i][..colon].Trim()] = lines[i][(colon + 1)..].Trim();
            }

            if (headers.TryGetValue("expect", out var expect) && expect.Contains("100-continue", StringComparison.OrdinalIgnoreCase))
            {
                byte[] cont = Encoding.ASCII.GetBytes("HTTP/1.1 100 Continue\r\n\r\n");
                await stream.WriteAsync(cont, ct);
            }

            int bodyStart = headerEnd + 4;
            int contentLength = headers.TryGetValue("content-length", out var lenStr) && int.TryParse(lenStr, out var len) ? len : 0;
            byte[] body = new byte[contentLength];
            int already = Math.Min(contentLength, all.Length - bodyStart);
            if (already > 0) Buffer.BlockCopy(all, bodyStart, body, 0, already);
            int offset = already;
            while (offset < contentLength)
            {
                int n = await stream.ReadAsync(body.AsMemory(offset, contentLength - offset), ct);
                if (n == 0) throw new EndOfStreamException("Client closed before sending full body");
                offset += n;
            }

            if (headers.TryGetValue("x-upload-id", out var uid) && headers.TryGetValue("x-source-rev", out var rev))
            {
                lock (gate) latestRevs[uid] = rev;
            }

            return (method, path, headers, body);
        }

        private static int FindHeaderEnd(byte[] data, int length)
        {
            for (int i = 0; i <= length - 4; i++)
            {
                if (data[i] == '\r' && data[i + 1] == '\n' && data[i + 2] == '\r' && data[i + 3] == '\n')
                    return i;
            }
            return -1;
        }

        public async ValueTask DisposeAsync()
        {
            stop.Cancel();
            listener.Stop();
            try { await acceptLoop; } catch { }
            stop.Dispose();
        }
    }
}
