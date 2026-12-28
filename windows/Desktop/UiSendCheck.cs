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
using OurDays.Import;

namespace OurDays.Desktop;

/// Verifies Step 12 Part 1 (Sending, Background Handoff, Paused, Finished, Settings, Start over — behind default-OFF switch):
/// - Feature switch remains default-OFF (classic Step 0 opens without --new-ui / OURDAYS_NEW_UI=1)
/// - Uploading phase: Keep this window open shown, CanCloseWindow=false, Stop sending is NOT primary accent button
/// - Background handoff phase: "You can close this window" shown ONLY when CanCloseWindow=true, stages rendered, 200% DPI HC verified
/// - Finished phase: Added + Waiting ("N need a look" + Review N -> /admin/) + Open album + Done
/// - Pause/Stop + Back to review unfreezes Review
/// - Settings: Cancel discards drafts, Done persists SavedSearchMemory.On, Start over confirmation resets to Source
internal static partial class UiSelfCheck
{
    private static async Task<string> VerifySendAndSettingsUiAsync(
        string url, string stateDir, string? shotsDir, string themeTag, List<string> steps)
    {
        // 0. Verify default-OFF switch still opens classic Step 0!
        string defaultOffDir = Path.Combine(stateDir, "step12-default-off-" + themeTag);
        Directory.CreateDirectory(defaultOffDir);
        var classicCheck = new MainWindow(defaultOffDir, () => stateDir, enableNewUi: false);
        classicCheck.Show();
        try
        {
            await WaitUntil(() => classicCheck.IsLoaded && classicCheck.CurrentStep == 0
                && classicCheck.NewEntryHost.Visibility == Visibility.Collapsed,
                "Step 12 Part 1 must keep --new-ui OFF by default");
            steps.Add("step12-default-off-verified");
        }
        finally
        {
            classicCheck.Close();
        }

        // Prepare synthetic Takeout folder (6 unique named photos so upload + background handoff + finished run fast).
        string folder = Path.Combine(stateDir, "step12-takeout-" + themeTag);
        string photosDir = Path.Combine(folder, "Takeout", "Google Photos", "Photos from 2025");
        Directory.CreateDirectory(photosDir);
        for (int i = 1; i <= 6; i++)
        {
            string name = $"family_{i:D2}.jpg";
            WriteGradientTileJpeg(Path.Combine(photosDir, name), 320, 220,
                (byte)(60 + i * 22), (byte)(120 + i * 10), (byte)(170 - i * 12),
                (byte)(210 - i * 10), (byte)(180 - i * 8), (byte)(130 + i * 14));
            File.WriteAllText(Path.Combine(photosDir, name + ".supplemental-metadata.json"),
                JsonSerializer.Serialize(new
                {
                    people = new[] { new { name = i % 2 == 0 ? "Mira" : "Lia" } },
                    photoTakenTime = new { timestamp = (1748900000 + i * 120).ToString() }
                }));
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
            BackgroundImport: true, ProcessingProgress: true,
            UnlabelledImport: true, MinimumMembers: true, People: 1, Secure: new SecurePort(8780));
        var limits = new Limits(true, true, true, 40_000_000, 300, ["jpeg", "png"]);
        WireReply JsonWire(object payload, HttpStatusCode status = HttpStatusCode.OK) =>
            new(JsonSerializer.SerializeToUtf8Bytes(payload, json), status, ConnectCheckCertMark);

        // Part A: Settings (Cancel vs Done) + Full Send (Uploading -> Background Handoff -> Finished) + Start over!
        string runStateDir = Path.Combine(stateDir, "step12-state-" + themeTag);
        Directory.CreateDirectory(runStateDir);
        int uploadedFiles = 0;
        var uploadedIds = new List<string>();
        int queuedTotal = 0;
        int bgStageMode = 0; // 0: processing with added=0, 1: processing with added>0, 2: complete
        var uploadMidpoint = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var releaseUpload = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var bgHandoffSeen = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var bgAddedSeen = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var openedUrls = new List<string>();
        string batchId = "0123456789abcdef0123456789abcdef";

        var window = new MainWindow(runStateDir, () => folder, enableNewUi: true)
        {
            ComputerNameOverride = "FamilyPC",
            SendPollIntervalOverride = TimeSpan.FromMilliseconds(60),
            OpenUrlOverride = openedUrls.Add,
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
                if (path == "/api/import/known")
                    return JsonWire(new { known = Array.Empty<object>() });
                if (path == "/api/import/batches")
                    return JsonWire(new { id = batchId }, HttpStatusCode.Created);
                if (req.Method == HttpMethod.Get && path == $"/api/uploads/batches/{batchId}")
                {
                    object[] files;
                    lock (uploadedIds)
                    {
                        files = uploadedIds.Select((id, idx) => (object)new
                        {
                            id,
                            status = idx < Math.Max(0, uploadedIds.Count - 2) ? "published" : "ready"
                        }).ToArray();
                    }
                    return JsonWire(new { published = bgStageMode >= 2, files });
                }
                if (req.Method == HttpMethod.Post && path == $"/api/uploads/batches/{batchId}/files")
                {
                    string fileId = req.Content != null && req.Content.Headers.TryGetValues("X-Upload-Id", out var vals)
                        ? vals.FirstOrDefault() ?? ""
                        : req.Headers.TryGetValues("X-Upload-Id", out var hvals) ? hvals.FirstOrDefault() ?? "" : "";
                    int n = Interlocked.Increment(ref uploadedFiles);
                    if (n == 3)
                    {
                        uploadMidpoint.TrySetResult();
                        await releaseUpload.Task.WaitAsync(ct);
                    }
                    lock (uploadedIds) { if (!string.IsNullOrEmpty(fileId)) uploadedIds.Add(fileId); }
                    return JsonWire(new { id = fileId }, HttpStatusCode.Accepted);
                }
                if (path == $"/api/import/batches/{batchId}/queue")
                {
                    using var doc = JsonDocument.Parse(await req.Content!.ReadAsStringAsync(ct));
                    queuedTotal = doc.RootElement.GetProperty("photos").GetArrayLength();
                    return JsonWire(new { accepted = queuedTotal }, HttpStatusCode.Accepted);
                }
                if (path == "/api/import/runs/status")
                {
                    using var doc = JsonDocument.Parse(await req.Content!.ReadAsStringAsync(ct));
                    if (doc.RootElement.TryGetProperty("batch", out JsonElement _))
                        return JsonWire(new { accepted = queuedTotal });
                    int waiting = Math.Min(2, queuedTotal);
                    int added = Math.Max(0, queuedTotal - waiting);
                    if (bgStageMode == 0)
                    {
                        bgHandoffSeen.TrySetResult();
                        return JsonWire(new
                        {
                            state = "processing",
                            total = queuedTotal,
                            @checked = queuedTotal,
                            added = 0,
                            alreadyInAlbum = 0,
                            waiting = 0,
                            failed = 0,
                            blocked = 0,
                            processing = new
                            {
                                state = "processing",
                                secondsRemaining = 120,
                                stages = new object[]
                                {
                                    new { module = "documents", done = queuedTotal, total = queuedTotal, active = false, failed = false },
                                    new { module = "nudity", done = queuedTotal, total = queuedTotal, active = false, failed = false },
                                    new { module = "faces", done = Math.Max(1, queuedTotal / 2), total = queuedTotal, active = true, failed = false },
                                    new { module = "series", done = 0, total = queuedTotal, active = false, failed = false },
                                    new { module = "covers", done = 0, total = queuedTotal, active = false, failed = false }
                                }
                            }
                        });
                    }
                    if (bgStageMode == 1)
                    {
                        bgAddedSeen.TrySetResult();
                        return JsonWire(new
                        {
                            state = "processing",
                            total = queuedTotal,
                            @checked = queuedTotal,
                            added,
                            alreadyInAlbum = 0,
                            waiting,
                            failed = 0,
                            blocked = 0,
                            processing = new
                            {
                                state = "processing",
                                secondsRemaining = 60,
                                stages = new object[]
                                {
                                    new { module = "documents", done = queuedTotal, total = queuedTotal, active = false, failed = false },
                                    new { module = "nudity", done = queuedTotal, total = queuedTotal, active = false, failed = false },
                                    new { module = "faces", done = queuedTotal - 1, total = queuedTotal, active = true, failed = false },
                                    new { module = "series", done = 0, total = queuedTotal, active = false, failed = false },
                                    new { module = "covers", done = 0, total = queuedTotal, active = false, failed = false }
                                }
                            }
                        });
                    }
                    return JsonWire(new
                    {
                        state = "complete",
                        total = queuedTotal,
                        @checked = queuedTotal,
                        added,
                        alreadyInAlbum = 0,
                        waiting,
                        failed = 0,
                        blocked = 0,
                        processing = new
                        {
                            state = "complete",
                            stages = new object[]
                            {
                                new { module = "documents", done = queuedTotal, total = queuedTotal, active = false, failed = false },
                                new { module = "nudity", done = queuedTotal, total = queuedTotal, active = false, failed = false },
                                new { module = "faces", done = queuedTotal, total = queuedTotal, active = false, failed = false },
                                new { module = "series", done = queuedTotal, total = queuedTotal, active = false, failed = false },
                                new { module = "covers", done = queuedTotal, total = queuedTotal, active = false, failed = false }
                            }
                        }
                    });
                }
                return JsonWire(new { error = "Not found" }, HttpStatusCode.NotFound);
            }
        };
        window.Show();
        try
        {
            await WaitUntil(() => window.NewEntryHost.Visibility == Visibility.Visible && window.SendView != null && window.SettingsView != null,
                "Step 12 window loaded");
            var entryView = window.EntryView!;
            var entry = window.EntryState!;
            var famView = window.FamilyView!;
            var fam = window.FamilyState!;
            var reviewView = window.ReviewView!;
            var review = window.ReviewState!;
            var sendView = window.SendView!;
            var send = window.SendState!;
            var settingsView = window.SettingsView!;
            var settings = window.SettingsState!;

            await window.ScanInEntryAsync(EntrySourceKind.Takeout, folder);
            await WaitUntil(() => entry.Page == EntryPage.Code, "Step 12 scanned");
            entryView.EntryAddressInput.Text = url;
            entry.EditCode();
            entryView.Sync();
            entryView.EntryCodeInput.Password = ConnectCheckCode;
            await window.ConnectInEntryAsync(allowRetryWhenUnreachable: true);
            await WaitUntil(() => entry.IsConnected && entry.ConnectedPerson?.Id == "lia", "Step 12 connected");
            Click(entryView.PrimaryButton);
            await WaitUntil(() => entry.Page == EntryPage.Family, "Step 12 family");
            fam.Apply(FamilyChoice.Family, ["Lia", "Mira"]);
            famView.Sync();
            Click(famView.ChooseMediaButton);
            await WaitUntil(() => entry.Page == EntryPage.Media && !window.IsBusy, "Step 12 media ready");
            await window.CheckSelectionInMediaAsync();
            await WaitUntil(() => entry.Page == EntryPage.Review && review.Items.Count == 6, "Step 12 review ready");
            await FlushRenderAsync(window);

            // 1. Settings view: Cancel discards edits, Done persists SavedSearchMemory.On, Start over confirmation renders cleanly.
            window.OpenNewSettings(EntryPage.Review, SettingsMode.Main);
            await WaitUntil(() => entry.Page == EntryPage.Settings && ReferenceEquals(window.NewEntryHost.Content, settingsView),
                "Settings opened from Review");
            await FlushRenderAsync(window);
            Check(AutomationProperties.GetHeadingLevel(settingsView.TitleText) == AutomationHeadingLevel.Level1,
                "Settings TitleText must expose HeadingLevel Level1");
            VerifySettingsBounds(settingsView, $"settings-{themeTag}");
            if (themeTag is "light" or "dark")
                await TakeConnectShot(window, shotsDir, $"step12-settings-{themeTag}");

            bool beforeSearch = settings.DraftFamilySearchOn;
            settingsView.FamilySearchToggle.IsChecked = !beforeSearch;
            settingsView.LargeTextToggle.IsChecked = true;
            await FlushRenderAsync(window);
            Click(settingsView.CancelButton);
            await WaitUntil(() => entry.Page == EntryPage.Review && !entry.LargeText,
                "Settings Cancel must discard LargeText and return to Review");

            window.OpenNewSettings(EntryPage.Review, SettingsMode.Main);
            await WaitUntil(() => entry.Page == EntryPage.Settings, "Settings re-opened");
            settingsView.FamilySearchToggle.IsChecked = false;
            Click(settingsView.PrimaryButton); // Done
            await WaitUntil(() => entry.Page == EntryPage.Review, "Settings Done returned to Review");
            var savedAfterSettings = new StateStore(runStateDir).Load(new Uri(url), albumId, secureInfo.Generation);
            Check(savedAfterSettings?.Search?.On == false,
                "Settings Done must persist FamilySearchOn=false to StateStore");

            // Check Start over confirmation sub-view (and Cancel back to Settings -> Cancel back to Review).
            window.OpenNewSettings(EntryPage.Review, SettingsMode.Main);
            await WaitUntil(() => entry.Page == EntryPage.Settings && settings.Mode == SettingsMode.Main, "Settings opened for Start over preview");
            Click(settingsView.OpenStartOverButton);
            await WaitUntil(() => settings.Mode == SettingsMode.StartOverConfirm && settingsView.StartOverConfirmPanel.IsVisible,
                "Start over button opened StartOverConfirm panel");
            await FlushRenderAsync(window);
            VerifySettingsBounds(settingsView, $"restart-{themeTag}");
            if (themeTag == "light")
                await TakeConnectShot(window, shotsDir, "step12-restart-light");
            Click(settingsView.CancelButton);
            await WaitUntil(() => settings.Mode == SettingsMode.Main, "Cancel from StartOverConfirm returned to Main Settings");
            Click(settingsView.CancelButton);
            await WaitUntil(() => entry.Page == EntryPage.Review, "Cancel returned to Review");
            steps.Add("step12-settings-verified");

            // 2. Click Send from Review -> Uploading phase!
            Click(reviewView.SendButton);
            await uploadMidpoint.Task.WaitAsync(TimeSpan.FromSeconds(15));
            await WaitUntil(() => entry.Page == EntryPage.Sending && ReferenceEquals(window.NewEntryHost.Content, sendView)
                && send.Phase == SendPhase.Uploading && sendView.KeepOpenCard.IsVisible && sendView.StopSendingButton.IsVisible,
                "Sending entered Uploading phase with KeepOpenCard and StopSendingButton visible");
            await FlushRenderAsync(window);

            // Card 150 rules: CanCloseWindow MUST be false while uploading, Stop is NOT AccentButtonStyle,
            // and "Your first photos are ready" MUST NOT appear while uploading (BgAdded == 0)!
            Check(!send.CanCloseWindow && !sendView.CanCloseCard.IsVisible,
                "CanCloseWindow and 'You can close this window' must be FALSE/hidden while uploading");
            var accentStyle = sendView.TryFindResource("AccentButtonStyle");
            Check(sendView.StopSendingButton.Style == null || !ReferenceEquals(sendView.StopSendingButton.Style, accentStyle),
                "StopSendingButton must NOT use AccentButtonStyle (Card 150: Stop is not the main button)");
            Check(!send.ShowFirstPhotosReadyCard && !sendView.FirstPhotosCard.IsVisible,
                "FirstPhotosCard must NOT appear while uploading before the album reports added > 0");
            Check(AutomationProperties.GetHeadingLevel(sendView.TitleText) == AutomationHeadingLevel.Level1,
                "Send TitleText must expose HeadingLevel Level1");
            VerifySendBounds(sendView, $"sending-{themeTag}");
            if (themeTag is "light" or "dark")
                await TakeConnectShot(window, shotsDir, $"step12-sending-{themeTag}");
            steps.Add("step12-uploading-verified");

            // 3. Release upload -> Background Handoff phase ("You can close this window" + stages)!
            //    First with added=0 (card MUST stay hidden), then with added>0 (card appears)!
            releaseUpload.TrySetResult();
            await bgHandoffSeen.Task.WaitAsync(TimeSpan.FromSeconds(15));
            await WaitUntil(() => send.Phase == SendPhase.BackgroundHandoff && send.CanCloseWindow
                && sendView.CanCloseCard.IsVisible && sendView.ProcessingStagesPanel.Children.Count > 0
                && sendView.CloseBackgroundButton.IsVisible,
                "Sending transitioned to BackgroundHandoff with CanCloseWindow=true and processing stages");
            await FlushRenderAsync(window);
            Check(!send.ShowFirstPhotosReadyCard && !sendView.BackgroundBrowseCard.IsVisible,
                "BackgroundBrowseCard ('Your first photos are ready') must stay hidden while BgAdded == 0");
            VerifySendBounds(sendView, $"background-{themeTag}");
            if (themeTag == "hc")
                await VerifySend200DpiAsync(window, sendView, shotsDir, steps);
            else
                await TakeConnectShot(window, shotsDir, $"step12-background-{themeTag}");

            bgStageMode = 1;
            await bgAddedSeen.Task.WaitAsync(TimeSpan.FromSeconds(15));
            await WaitUntil(() => send.BgAdded > 0 && sendView.BackgroundBrowseCard.IsVisible,
                "BackgroundBrowseCard must appear once the album actually reports BgAdded > 0");
            steps.Add("step12-background-handoff-verified");

            // 4. Complete background processing -> Finished phase ("Your import is complete" + "2 need a look" + Review 2 + Open album + Done)!
            bgStageMode = 2;
            if (window.FluentSendTask is { } sendTask)
                await sendTask.WaitAsync(TimeSpan.FromSeconds(15));
            await WaitUntil(() => send.Phase == SendPhase.Finished && sendView.FinishedPanel.IsVisible
                && sendView.WaitingCard.IsVisible && sendView.OpenAlbumPrimaryButton.IsVisible && sendView.DoneButton.IsVisible,
                $"Sending completed and displayed Finished view with Added + Waiting cards (phase={send.Phase}, pause='{send.PauseMessage}')");
            await FlushRenderAsync(window);
            Check(send.AddedTotal == 4 && send.WaitingTotal == 2,
                $"Expected 4 added and 2 waiting, got added={send.AddedTotal}, waiting={send.WaitingTotal}");
            VerifySendBounds(sendView, $"finished-{themeTag}");
            if (themeTag is "light" or "dark")
                await TakeConnectShot(window, shotsDir, $"step12-finished-{themeTag}");

            // Verify Review N opens /admin/ and Open album opens album origin.
            Click(sendView.ReviewWaitingButton);
            await WaitUntil(() => openedUrls.Count >= 1, "Review button dispatched OpenUrl");
            Check(openedUrls[^1].EndsWith("/admin/", StringComparison.Ordinal),
                $"Expected Review button to open /admin/, got '{openedUrls.LastOrDefault()}'");
            int beforeOpen = openedUrls.Count;
            Click(sendView.OpenAlbumPrimaryButton);
            await WaitUntil(() => openedUrls.Count > beforeOpen, "Open album button dispatched OpenUrl");
            Check(Uri.TryCreate(openedUrls[^1], UriKind.Absolute, out var openedOrigin) && openedOrigin.AbsolutePath == "/",
                $"Expected Open album button to open album origin, got '{openedUrls[^1]}'");
            steps.Add("step12-finished-verified");

            // 5. Point 2: From Finished, open Settings -> click Change... -> must open Family with library loaded!
            window.OpenNewSettings(EntryPage.Sending, SettingsMode.Main);
            await WaitUntil(() => entry.Page == EntryPage.Settings && settingsView.ChangePeopleButton.IsVisible,
                "Settings opened from Finished page");
            Click(settingsView.ChangePeopleButton);
            await WaitUntil(() => entry.Page == EntryPage.Family && ReferenceEquals(window.NewEntryHost.Content, famView),
                "Change... from Finished Settings must open Family with library still loaded");
            steps.Add("step12-change-from-finished-verified");

            // Return to Source via Start over confirmation to verify clean reset.
            window.OpenNewSettings(EntryPage.Family, SettingsMode.StartOverConfirm);
            await WaitUntil(() => entry.Page == EntryPage.Settings && settings.Mode == SettingsMode.StartOverConfirm,
                "Start over confirmation opened from Family");
            Click(settingsView.PrimaryButton);
            await WaitUntil(() => entry.Page == EntryPage.Source && ReferenceEquals(window.NewEntryHost.Content, entryView),
                "Start over must reset cleanly to EntryPage.Source");
            steps.Add("step12-done-reset-verified");
        }
        finally
        {
            releaseUpload.TrySetResult();
            bgStageMode = 2;
            window.Close();
        }

        // Part B (light): Stop -> Paused -> Change... + Back to review, Close closes window + restart album name,
        //                 and Stop during videos -> (a) Back to review + edit ticks vs (b) Resume import!
        if (themeTag == "light")
        {
            await VerifyPauseAndBackToReviewAsync(url, folder, stateDir, secureInfo, limits, secret, json, steps);
            steps.Add("step12-pause-back-verified");

            await VerifyCloseAndRestartAlbumNameAsync(url, folder, stateDir, secureInfo, limits, secret, json);
            steps.Add("step12-close-and-restart-verified");

            await VerifyStopDuringVideosBackVsResumeAsync(url, stateDir, secureInfo, limits, secret, json, steps);
        }

        return $"Step 12 Part 1 ({themeTag}) verified";
    }

    private static async Task VerifyPauseAndBackToReviewAsync(
        string url, string folder, string stateDir, AlbumInfo secureInfo, Limits limits, byte[] secret, JsonSerializerOptions json, List<string> steps)
    {
        string pauseDir = Path.Combine(stateDir, "step12-pause");
        Directory.CreateDirectory(pauseDir);
        WireReply JsonWire(object payload, HttpStatusCode status = HttpStatusCode.OK) =>
            new(JsonSerializer.SerializeToUtf8Bytes(payload, json), status, ConnectCheckCertMark);

        var file1Reached = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        string batchId = "fedcba9876543210fedcba9876543210";

        var window = new MainWindow(pauseDir, () => folder, enableNewUi: true)
        {
            ComputerNameOverride = "FamilyPC",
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
                if (path == "/api/import/known") return JsonWire(new { known = Array.Empty<object>() });
                if (path == "/api/import/batches") return JsonWire(new { id = batchId }, HttpStatusCode.Created);
                if (req.Method == HttpMethod.Get && path == $"/api/uploads/batches/{batchId}")
                    return JsonWire(new { published = false, files = Array.Empty<object>() });
                if (req.Method == HttpMethod.Post && path == $"/api/uploads/batches/{batchId}/files")
                {
                    file1Reached.TrySetResult();
                    await Task.Delay(15_000, ct);
                    return JsonWire(new { id = "held" }, HttpStatusCode.Accepted);
                }
                return JsonWire(new { error = "Not found" }, HttpStatusCode.NotFound);
            }
        };
        window.Show();
        try
        {
            await WaitUntil(() => window.NewEntryHost.Visibility == Visibility.Visible && window.SendView != null, "Pause check loaded");
            var entry = window.EntryState!;
            var entryView = window.EntryView!;
            var fam = window.FamilyState!;
            var famView = window.FamilyView!;
            var review = window.ReviewState!;
            var reviewView = window.ReviewView!;
            var send = window.SendState!;
            var sendView = window.SendView!;

            await window.ScanInEntryAsync(EntrySourceKind.Takeout, folder);
            await WaitUntil(() => entry.Page == EntryPage.Code, "Pause: scanned");
            entryView.EntryAddressInput.Text = url;
            entry.EditCode();
            entryView.Sync();
            entryView.EntryCodeInput.Password = ConnectCheckCode;
            await window.ConnectInEntryAsync(allowRetryWhenUnreachable: true);
            await WaitUntil(() => entry.IsConnected, "Pause: connected");
            Click(entryView.PrimaryButton);
            await WaitUntil(() => entry.Page == EntryPage.Family, "Pause: family");
            fam.Apply(FamilyChoice.Family, ["Lia", "Mira"]);
            famView.Sync();
            Click(famView.ChooseMediaButton);
            await WaitUntil(() => entry.Page == EntryPage.Media && !window.IsBusy, "Pause: media");
            await window.CheckSelectionInMediaAsync();
            await WaitUntil(() => entry.Page == EntryPage.Review && review.Items.Count == 6, "Pause: review");

            Click(reviewView.SendButton);
            await file1Reached.Task.WaitAsync(TimeSpan.FromSeconds(15));
            await WaitUntil(() => send.Phase == SendPhase.Uploading && sendView.StopSendingButton.IsVisible, "Pause: uploading");

            Click(sendView.StopSendingButton);
            if (window.FluentSendTask is { } sendTask) await sendTask.WaitAsync(TimeSpan.FromSeconds(15));
            await WaitUntil(() => send.Phase == SendPhase.Paused && sendView.ResumeButton.IsVisible && sendView.BackToReviewButton.IsVisible,
                "Stop sending must enter Paused phase with Resume import and Back to review");

            // Point 2: From Paused, open Settings -> click Change... -> must open Family!
            window.OpenNewSettings(EntryPage.Sending, SettingsMode.Main);
            await WaitUntil(() => entry.Page == EntryPage.Settings && window.SettingsView!.ChangePeopleButton.IsVisible,
                "Settings opened from Paused page");
            Click(window.SettingsView!.ChangePeopleButton);
            await WaitUntil(() => entry.Page == EntryPage.Family && ReferenceEquals(window.NewEntryHost.Content, famView),
                "Change... from Paused Settings must open Family with library still loaded");
            steps.Add("step12-change-from-paused-verified");

            // Return to Review and confirm Review is unfrozen!
            Click(famView.ChooseMediaButton);
            await WaitUntil(() => entry.Page == EntryPage.Media && !window.IsBusy, "Paused->Family->Media");
            await window.CheckSelectionInMediaAsync();
            await WaitUntil(() => entry.Page == EntryPage.Review && !review.FrozenForSend,
                "Review after Change... from Paused must be unfrozen for a new Send");
        }
        finally
        {
            window.Close();
        }
    }

    private static async Task VerifySend200DpiAsync(MainWindow window, ImportSendView view, string? shotsDir, List<string> steps)
    {
        var source = PresentationSource.FromVisual(window) as HwndSource
            ?? throw new InvalidOperationException("Expected HwndSource for send 200% DPI check");
        IntPtr hwnd = source.Handle;
        Check(GetWindowRect(hwnd, out NativeRect rect100), "GetWindowRect failed for send 200% check");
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
                Bottom = rect100.Top + rect100.Height * 2
            };
            SendMessage(hwnd, WmDpiChanged, new IntPtr((192 << 16) | 192), ref rect200);
            await FlushRenderAsync(window);
            DpiScale dpi200 = VisualTreeHelper.GetDpi(window);
            Check(Math.Abs(dpi200.DpiScaleX - 2.0) < 0.02 && Math.Abs(dpi200.DpiScaleY - 2.0) < 0.02,
                $"Expected 200% scale on Send page, got {dpi200.DpiScaleX:F2}x{dpi200.DpiScaleY:F2}");

            window.Height = 540;
            await FlushRenderAsync(window);
            VerifySendBounds(view, "send-hc-200");
            await TakeConnectShot(window, shotsDir, "step12-background-hc-200");
            steps.Add("step12-hc-200-verified");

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

    private static void VerifySendBounds(ImportSendView view, string tag)
    {
        double w = view.ActualWidth, h = view.ActualHeight;
        Check(w >= 720 && h >= 480, $"Unexpected send view size at {tag}: {w:F1}x{h:F1}");

        Rect Bounds(FrameworkElement el, string name)
        {
            Check(el.IsVisible && el.ActualWidth > 0 && el.ActualHeight > 0,
                $"Send control '{name}' not visible or zero-sized at {tag}");
            Point origin = el.TransformToAncestor(view).Transform(new Point(0, 0));
            var r = new Rect(origin, new Size(el.ActualWidth, el.ActualHeight));
            Check(r.Left >= -1 && r.Top >= -1 && r.Right <= w + 1.5 && r.Bottom <= h + 1.5,
                $"Send control '{name}' clipped outside {w:F1}x{h:F1} at {tag}: {r}");
            return r;
        }

        Bounds(view.StatusLine, "StatusLine");
        Bounds(view.OptionsButton, "OptionsButton");
        Bounds(view.TitleText, "TitleText");
        if (view.StopSendingButton.IsVisible) Bounds(view.StopSendingButton, "StopSendingButton");
        if (view.CloseBackgroundButton.IsVisible) Bounds(view.CloseBackgroundButton, "CloseBackgroundButton");
        if (view.OpenAlbumPrimaryButton.IsVisible) Bounds(view.OpenAlbumPrimaryButton, "OpenAlbumPrimaryButton");
        if (view.DoneButton.IsVisible) Bounds(view.DoneButton, "DoneButton");
    }

    private static void VerifySettingsBounds(ImportSettingsView view, string tag)
    {
        double w = view.ActualWidth, h = view.ActualHeight;
        Check(w >= 720 && h >= 480, $"Unexpected settings view size at {tag}: {w:F1}x{h:F1}");

        Rect Bounds(FrameworkElement el, string name)
        {
            Check(el.IsVisible && el.ActualWidth > 0 && el.ActualHeight > 0,
                $"Settings control '{name}' not visible or zero-sized at {tag}");
            Point origin = el.TransformToAncestor(view).Transform(new Point(0, 0));
            var r = new Rect(origin, new Size(el.ActualWidth, el.ActualHeight));
            Check(r.Left >= -1 && r.Top >= -1 && r.Right <= w + 1.5 && r.Bottom <= h + 1.5,
                $"Settings control '{name}' clipped outside {w:F1}x{h:F1} at {tag}: {r}");
            return r;
        }

        Bounds(view.StatusLine, "StatusLine");
        Bounds(view.TitleText, "TitleText");
        Rect primary = Bounds(view.PrimaryButton, "PrimaryButton");
        Rect cancel = Bounds(view.CancelButton, "CancelButton");
        Check(primary.Right < cancel.Left, $"PrimaryButton must stay left of CancelButton at {tag}: {primary} vs {cancel}");
    }
}
