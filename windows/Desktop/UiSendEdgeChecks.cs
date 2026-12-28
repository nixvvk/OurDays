using System.Buffers.Binary;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Windows;
using OurDays.Import;

namespace OurDays.Desktop;

/// End-to-end real MainWindow verification for Step 12 Part 1 edge cases requested in review:
/// - Close under "You can close this window" actually closes the window, persists the sealed delivery,
///   and a second MainWindow launch offers Check progress with "Your album" -> real album name (never raw URL).
/// - Stop during videos -> (a) Back to review -> untick one video + tick one more photo -> Send:
///   album gets the newly ticked photo and NEVER gets the unticked video or duplicates;
/// - Stop during videos -> (b) Resume import: sends nothing twice and finishes the remaining video cleanly.
internal static partial class UiSelfCheck
{
    private static byte[] MakeSyntheticMov(int seed, int payloadBytes = 8192, double seconds = 4.5)
    {
        static byte[] Be32(uint v) { var b = new byte[4]; BinaryPrimitives.WriteUInt32BigEndian(b, v); return b; }
        static byte[] Box(string type, params byte[][] parts)
        {
            int size = 8 + parts.Sum(p => p.Length);
            byte[] buf = new byte[size];
            BinaryPrimitives.WriteUInt32BigEndian(buf, (uint)size);
            Encoding.ASCII.GetBytes(type, buf.AsSpan(4, 4));
            int pos = 8;
            foreach (var p in parts) { p.CopyTo(buf, pos); pos += p.Length; }
            return buf;
        }
        byte[] data = new byte[payloadBytes];
        new Random(seed).NextBytes(data);
        byte[] mvhd = Box("mvhd", new byte[12], Be32(600), Be32((uint)(seconds * 600)), new byte[80]);
        byte[] moov = Box("moov", mvhd);
        byte[] ftyp = Box("ftyp", Encoding.ASCII.GetBytes("qt  "), Be32(0));
        byte[] mdat = Box("mdat", data);
        return [.. ftyp, .. mdat, .. moov];
    }

    private static async Task VerifyCloseAndRestartAlbumNameAsync(
        string url, string folder, string stateDir, AlbumInfo secureInfo, Limits limits, byte[] secret, JsonSerializerOptions json)
    {
        string closeDir = Path.Combine(stateDir, "step12-close-restart");
        Directory.CreateDirectory(closeDir);
        WireReply JsonWire(object payload, HttpStatusCode status = HttpStatusCode.OK) =>
            new(JsonSerializer.SerializeToUtf8Bytes(payload, json), status, ConnectCheckCertMark);

        var uploadedIds = new List<string>();
        int queuedTotal = 0;
        bool allowCompleteOnRestart = false;
        var bgSeen = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var infoHoldOnRestart = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var releaseInfoOnRestart = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        bool holdInfo = false;
        string batchId = "aabbccddeeff00112233445566778899";

        Func<CertTrust, AlbumWire> makeWire = _ => async (req, ct) =>
        {
            string path = req.RequestUri!.AbsolutePath;
            if (path == "/api/import/info")
            {
                if (holdInfo)
                {
                    infoHoldOnRestart.TrySetResult();
                    await releaseInfoOnRestart.Task.WaitAsync(ct);
                }
                return JsonWire(secureInfo);
            }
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
            {
                object[] files;
                lock (uploadedIds) files = uploadedIds.Select(id => (object)new { id, status = "published" }).ToArray();
                return JsonWire(new { published = allowCompleteOnRestart, files });
            }
            if (req.Method == HttpMethod.Post && path == $"/api/uploads/batches/{batchId}/files")
            {
                string fileId = req.Content != null && req.Content.Headers.TryGetValues("X-Upload-Id", out var vals)
                    ? vals.FirstOrDefault() ?? "" : "";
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
                if (!allowCompleteOnRestart)
                {
                    bgSeen.TrySetResult();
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
                            secondsRemaining = 90,
                            stages = new object[]
                            {
                                new { module = "documents", done = queuedTotal, total = queuedTotal, active = false, failed = false },
                                new { module = "faces", done = 1, total = queuedTotal, active = true, failed = false }
                            }
                        }
                    });
                }
                return JsonWire(new
                {
                    state = "complete",
                    total = queuedTotal,
                    @checked = queuedTotal,
                    added = queuedTotal,
                    alreadyInAlbum = 0,
                    waiting = 0,
                    failed = 0,
                    blocked = 0,
                    processing = new
                    {
                        state = "complete",
                        stages = new object[]
                        {
                            new { module = "documents", done = queuedTotal, total = queuedTotal, active = false, failed = false },
                            new { module = "faces", done = queuedTotal, total = queuedTotal, active = false, failed = false }
                        }
                    }
                });
            }
            return JsonWire(new { error = "Not found" }, HttpStatusCode.NotFound);
        };

        // Window 1: upload -> BackgroundHandoff -> click Close -> window MUST actually close!
        bool window1Closed = false;
        var win1 = new MainWindow(closeDir, () => folder, enableNewUi: true)
        {
            ComputerNameOverride = "FamilyPC",
            SendPollIntervalOverride = TimeSpan.FromMilliseconds(60),
            ConnectTestWire = makeWire
        };
        win1.Closed += (_, _) => window1Closed = true;
        win1.Show();
        try
        {
            await WaitUntil(() => win1.NewEntryHost.Visibility == Visibility.Visible && win1.SendView != null, "Close-test win1 loaded");
            var entry1 = win1.EntryState!;
            var entryView1 = win1.EntryView!;
            var fam1 = win1.FamilyState!;
            var famView1 = win1.FamilyView!;
            var reviewView1 = win1.ReviewView!;
            var send1 = win1.SendState!;
            var sendView1 = win1.SendView!;

            await win1.ScanInEntryAsync(EntrySourceKind.Takeout, folder);
            await WaitUntil(() => entry1.Page == EntryPage.Code, "Close-test scanned");
            entryView1.EntryAddressInput.Text = url;
            entry1.EditCode();
            entryView1.Sync();
            entryView1.EntryCodeInput.Password = ConnectCheckCode;
            await win1.ConnectInEntryAsync(allowRetryWhenUnreachable: true);
            await WaitUntil(() => entry1.IsConnected, "Close-test connected");
            Click(entryView1.PrimaryButton);
            await WaitUntil(() => entry1.Page == EntryPage.Family, "Close-test family");
            fam1.Apply(FamilyChoice.Family, ["Lia", "Mira"]);
            famView1.Sync();
            Click(famView1.ChooseMediaButton);
            await WaitUntil(() => entry1.Page == EntryPage.Media && !win1.IsBusy, "Close-test media");
            await win1.CheckSelectionInMediaAsync();
            await WaitUntil(() => entry1.Page == EntryPage.Review && win1.ReviewState!.Items.Count == 6, "Close-test review");

            Click(reviewView1.SendButton);
            await bgSeen.Task.WaitAsync(TimeSpan.FromSeconds(15));
            await WaitUntil(() => send1.Phase == SendPhase.BackgroundHandoff && send1.CanCloseWindow && sendView1.CloseBackgroundButton.IsVisible,
                "Close-test entered BackgroundHandoff");

            Click(sendView1.CloseBackgroundButton);
            await WaitUntil(() => window1Closed, "Close button under 'You can close this window' must actually close MainWindow");
            if (win1.FluentSendTask is { } t1) await t1.WaitAsync(TimeSpan.FromSeconds(15));
        }
        finally
        {
            if (!window1Closed) win1.Close();
        }

        // Verify sealed delivery persisted on disk.
        var savedAfterClose = new StateStore(closeDir).LoadLatestPending();
        Check(savedAfterClose is { ProcessingOnAlbum: true, Delivery.Sealed: true },
            "Closing during BackgroundHandoff must keep the sealed delivery saved on disk");

        // Window 2: reopen on the same stateDir -> ResumeBanner visible -> click Check progress ->
        //           before connect: subtitle uses "Your album" (NO raw URL!), after connect: uses "Willow family"!
        holdInfo = true;
        allowCompleteOnRestart = true;
        var win2 = new MainWindow(closeDir, () => folder, enableNewUi: true)
        {
            ComputerNameOverride = "FamilyPC",
            SendPollIntervalOverride = TimeSpan.FromMilliseconds(60),
            ConnectTestWire = makeWire
        };
        win2.Show();
        try
        {
            await WaitUntil(() => win2.NewEntryHost.Visibility == Visibility.Visible && win2.EntryView!.EntryResumeCard.IsVisible,
                "Reopened MainWindow must offer Check progress in EntryResumeCard");
            var send2 = win2.SendState!;
            var sendView2 = win2.SendView!;

            Click(win2.EntryView!.EntryResumeButton);
            await infoHoldOnRestart.Task.WaitAsync(TimeSpan.FromSeconds(15));
            await WaitUntil(() => win2.EntryState!.Page == EntryPage.Sending && send2.Phase == SendPhase.BackgroundHandoff,
                "Check progress entered Fluent BackgroundHandoff");
            await FlushRenderAsync(win2);
            Check(!sendView2.SubtitleText.Text.Contains("http", StringComparison.OrdinalIgnoreCase)
                && sendView2.SubtitleText.Text.Contains("Your album", StringComparison.Ordinal),
                $"Restart subtitle before connect must say 'Your album' rather than URL, got '{sendView2.SubtitleText.Text}'");

            releaseInfoOnRestart.TrySetResult();
            await WaitUntil(() => send2.Phase == SendPhase.Finished && send2.AlbumName == "Willow family",
                $"Restart follow must adopt real album name 'Willow family' and complete (name='{send2.AlbumName}', phase={send2.Phase})");
            Check(sendView2.SubtitleText.Text.Contains("Willow family", StringComparison.Ordinal),
                $"Expected 'Willow family' in Finished subtitle, got '{sendView2.SubtitleText.Text}'");
        }
        finally
        {
            releaseInfoOnRestart.TrySetResult();
            win2.Close();
        }
    }

    private static async Task VerifyStopDuringVideosBackVsResumeAsync(
        string url, string stateDir, AlbumInfo baseInfo, Limits limits, byte[] secret, JsonSerializerOptions json, List<string> steps)
    {
        // Shared fixture: 3 named photos (p1, p2, p3) + 2 short videos (v1.mov, v2.mov).
        string mixedFolder = Path.Combine(stateDir, "step12-video-stop-folder");
        string photosDir = Path.Combine(mixedFolder, "Takeout", "Google Photos", "Photos from 2025");
        Directory.CreateDirectory(photosDir);
        for (int i = 1; i <= 3; i++)
        {
            string name = $"p{i}.jpg";
            WriteGradientTileJpeg(Path.Combine(photosDir, name), 240, 180,
                (byte)(70 + i * 35), (byte)(110 + i * 20), (byte)(160 - i * 20), 210, 180, 140);
            File.WriteAllText(Path.Combine(photosDir, name + ".supplemental-metadata.json"),
                JsonSerializer.Serialize(new
                {
                    people = new[] { new { name = "Lia" } },
                    photoTakenTime = new { timestamp = (1749000000 + i * 60).ToString() }
                }));
        }
        for (int v = 1; v <= 2; v++)
        {
            string vName = $"v{v}.mov";
            File.WriteAllBytes(Path.Combine(photosDir, vName), MakeSyntheticMov(100 + v));
            File.WriteAllText(Path.Combine(photosDir, vName + ".supplemental-metadata.json"),
                JsonSerializer.Serialize(new
                {
                    people = new[] { new { name = "Lia" } },
                    photoTakenTime = new { timestamp = (1749001000 + v * 60).ToString() }
                }));
        }

        // Sub-case (a): Stop during videos -> Back to review -> untick v2.mov & tick p3.jpg -> Send!
        await RunVideoStopCaseAsync(url, mixedFolder, Path.Combine(stateDir, "step12-vid-back"),
            baseInfo, limits, secret, json, goBackAndEdit: true);
        steps.Add("step12-video-stop-back-verified");

        // Sub-case (b): Same stop during videos -> Resume import -> sends nothing twice!
        await RunVideoStopCaseAsync(url, mixedFolder, Path.Combine(stateDir, "step12-vid-resume"),
            baseInfo, limits, secret, json, goBackAndEdit: false);
        steps.Add("step12-video-stop-resume-verified");
    }

    private sealed class MockVideoTransfer
    {
        public required string Batch { get; init; }
        public required string ClientId { get; init; }
        public required string Key { get; init; }
        public required string FileName { get; init; }
        public required long Size { get; init; }
        public long ReceivedBytes { get; set; }
        public bool Received => ReceivedBytes >= Size;
    }

    private static async Task RunVideoStopCaseAsync(
        string url, string folder, string caseStateDir, AlbumInfo baseInfo, Limits limits, byte[] secret, JsonSerializerOptions json, bool goBackAndEdit)
    {
        Directory.CreateDirectory(caseStateDir);
        WireReply JsonWire(object payload, HttpStatusCode status = HttpStatusCode.OK) =>
            new(JsonSerializer.SerializeToUtf8Bytes(payload, json), status, ConnectCheckCertMark);

        var infoNode = JsonSerializer.SerializeToNode(baseInfo, json)!.AsObject();
        infoNode["video"] = JsonNode.Parse("""{"version":1,"maxBytes":4294967296,"maxBatch":20,"chunkBytes":8388608,"freeBytes":9000000000,"formats":["mov","mp4","m4v"],"keepOut":true}""");

        var gate = new object();
        int batchCounter = 0;
        var photoBatches = new Dictionary<string, List<string>>();
        var videoBatches = new HashSet<string>();
        var photoRuns = new Dictionary<string, List<string>>();
        var videoRuns = new Dictionary<string, List<string>>();
        var sealedVideoRuns = new HashSet<string>(StringComparer.Ordinal);
        var videoTransfers = new Dictionary<string, MockVideoTransfer>();
        var knownIds = new HashSet<string>(StringComparer.Ordinal);
        var photoUploadCounts = new Dictionary<string, int>(StringComparer.Ordinal);
        var videoStartedKeys = new List<string>();
        var videoFinishedKeys = new Dictionary<string, int>(StringComparer.Ordinal);
        var video2HoldReached = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        bool holdOnVideo2Once = true;

        var window = new MainWindow(caseStateDir, () => folder, enableNewUi: true)
        {
            ComputerNameOverride = "FamilyPC",
            SendPollIntervalOverride = TimeSpan.FromMilliseconds(50),
            ConnectTestWire = _ => async (req, ct) =>
            {
                string path = req.RequestUri!.AbsolutePath;
                if (path == "/api/import/info") return JsonWire(infoNode);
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
                {
                    using var doc = JsonDocument.Parse(await req.Content!.ReadAsStringAsync(ct));
                    var matched = new List<string>();
                    lock (gate)
                    {
                        foreach (var p in doc.RootElement.GetProperty("photos").EnumerateArray())
                        {
                            string id = p.GetProperty("id").GetString() ?? "";
                            if (knownIds.Contains(id)) matched.Add(id);
                        }
                    }
                    return JsonWire(new { known = matched });
                }
                if (path == "/api/import/batches")
                {
                    using var doc = JsonDocument.Parse(await req.Content!.ReadAsStringAsync(ct));
                    bool isVid = doc.RootElement.TryGetProperty("media", out var m) && m.GetString() == "video";
                    string bid;
                    lock (gate)
                    {
                        bid = (isVid ? "f" : "a") + (++batchCounter).ToString("x31");
                        if (isVid) videoBatches.Add(bid);
                        else photoBatches[bid] = [];
                    }
                    return JsonWire(new { id = bid }, HttpStatusCode.Created);
                }
                if (req.Method == HttpMethod.Get && path.StartsWith("/api/uploads/batches/", StringComparison.Ordinal))
                {
                    string bid = path.Split('/')[4];
                    lock (gate)
                    {
                        if (videoBatches.Contains(bid))
                        {
                            var mine = videoTransfers.Values.Where(t => t.Batch == bid && t.Received).ToArray();
                            return JsonWire(new { published = false, files = mine.Select(t => new { id = t.ClientId, status = "ready" }).ToArray() });
                        }
                        if (photoBatches.TryGetValue(bid, out var ids))
                            return JsonWire(new { published = false, files = ids.Select(id => new { id, status = "published" }).ToArray() });
                    }
                    return JsonWire(new { error = "Batch not found" }, HttpStatusCode.NotFound);
                }
                if (req.Method == HttpMethod.Post && path.StartsWith("/api/uploads/batches/", StringComparison.Ordinal) && path.EndsWith("/files", StringComparison.Ordinal))
                {
                    string bid = path.Split('/')[4];
                    string fileId = req.Content != null && req.Content.Headers.TryGetValues("X-Upload-Id", out var vals)
                        ? vals.FirstOrDefault() ?? "" : "";
                    lock (gate)
                    {
                        photoBatches[bid].Add(fileId);
                        photoUploadCounts[fileId] = photoUploadCounts.GetValueOrDefault(fileId) + 1;
                    }
                    return JsonWire(new { id = fileId }, HttpStatusCode.Accepted);
                }
                if (req.Method == HttpMethod.Post && path.StartsWith("/api/import/batches/", StringComparison.Ordinal) && path.EndsWith("/videos", StringComparison.Ordinal))
                {
                    string bid = path.Split('/')[4];
                    using var doc = JsonDocument.Parse(await req.Content!.ReadAsStringAsync(ct));
                    string clientId = doc.RootElement.GetProperty("client").GetString()!;
                    string key = doc.RootElement.GetProperty("id").GetString()!;
                    long size = doc.RootElement.GetProperty("size").GetInt64();
                    string fileName = doc.RootElement.TryGetProperty("name", out var nEl) ? nEl.GetString() ?? key : key;
                    string vid;
                    long offset;
                    bool alreadyReceived;
                    int statusCode;
                    lock (gate)
                    {
                        var existing = videoTransfers.FirstOrDefault(kv => kv.Value.Batch == bid && kv.Value.ClientId == clientId);
                        if (existing.Value != null)
                        {
                            vid = existing.Key;
                            offset = existing.Value.ReceivedBytes;
                            alreadyReceived = existing.Value.Received;
                            statusCode = 200;
                        }
                        else
                        {
                            vid = Guid.NewGuid().ToString("N");
                            videoStartedKeys.Add(key);
                            videoTransfers[vid] = new MockVideoTransfer { Batch = bid, ClientId = clientId, Key = key, FileName = fileName, Size = size };
                            offset = 0;
                            alreadyReceived = false;
                            statusCode = 201;
                        }
                    }
                    return JsonWire(new { video = vid, state = alreadyReceived ? "received" : "receiving", offset }, (HttpStatusCode)statusCode);
                }
                if (path.EndsWith("/bytes", StringComparison.Ordinal))
                {
                    string[] parts = path.Trim('/').Split('/');
                    string vid = parts[5];
                    byte[] chunk = await req.Content!.ReadAsByteArrayAsync(ct);
                    bool shouldHold = false;
                    lock (gate)
                    {
                        // Hold on the 2nd video upload so v1 is already finished and Stop happens mid-videos!
                        if (holdOnVideo2Once && videoFinishedKeys.Count >= 1)
                        {
                            holdOnVideo2Once = false;
                            shouldHold = true;
                        }
                    }
                    if (shouldHold)
                    {
                        video2HoldReached.TrySetResult();
                        await Task.Delay(15_000, ct);
                    }
                    MockVideoTransfer tr;
                    lock (gate)
                    {
                        tr = videoTransfers[vid];
                        tr.ReceivedBytes += chunk.Length;
                    }
                    return JsonWire(new { state = tr.Received ? "received" : "receiving", offset = tr.ReceivedBytes }, HttpStatusCode.Accepted);
                }
                if (path.EndsWith("/cancel", StringComparison.Ordinal))
                    return JsonWire(new { ok = true });
                if (path.EndsWith("/queue", StringComparison.Ordinal))
                {
                    string bid = path.Split('/')[4];
                    using var doc = JsonDocument.Parse(await req.Content!.ReadAsStringAsync(ct));
                    string run = doc.RootElement.GetProperty("run").GetString()!;
                    int accepted;
                    lock (gate)
                    {
                        if (videoBatches.Contains(bid))
                        {
                            if (!videoRuns.TryGetValue(run, out var list)) videoRuns[run] = list = [];
                            if (!list.Contains(bid)) list.Add(bid);
                            foreach (var t in videoTransfers.Values.Where(t => t.Batch == bid))
                            {
                                knownIds.Add(t.Key);
                                videoFinishedKeys[t.Key] = videoFinishedKeys.GetValueOrDefault(t.Key) + 1;
                            }
                            accepted = 1;
                        }
                        else
                        {
                            var photos = doc.RootElement.GetProperty("photos").EnumerateArray().Select(p => p.GetProperty("id").GetString()!).ToArray();
                            if (!photoRuns.TryGetValue(run, out var list)) photoRuns[run] = list = [];
                            list.AddRange(photos);
                            foreach (string id in photos) knownIds.Add(id);
                            accepted = photos.Length;
                        }
                    }
                    return JsonWire(new { accepted }, HttpStatusCode.Accepted);
                }
                if (path == "/api/import/runs/status")
                {
                    using var doc = JsonDocument.Parse(await req.Content!.ReadAsStringAsync(ct));
                    string run = doc.RootElement.GetProperty("run").GetString()!;
                    if (doc.RootElement.TryGetProperty("batch", out var bEl))
                    {
                        string bid = bEl.GetString()!;
                        int acc;
                        lock (gate) acc = videoBatches.Contains(bid) ? 1 : photoBatches.GetValueOrDefault(bid)?.Count ?? 0;
                        return JsonWire(new { accepted = acc });
                    }
                    lock (gate)
                    {
                        if (videoRuns.TryGetValue(run, out var vbs))
                        {
                            if (doc.RootElement.TryGetProperty("seal", out JsonElement _))
                                sealedVideoRuns.Add(run);
                            int n = vbs.Count;
                            if (!sealedVideoRuns.Contains(run))
                            {
                                return JsonWire(new
                                {
                                    state = "receiving",
                                    total = n,
                                    @checked = 0,
                                    added = 0,
                                    alreadyInAlbum = 0,
                                    waiting = 0,
                                    failed = 0,
                                    blocked = 0
                                });
                            }
                            return JsonWire(new
                            {
                                state = "complete",
                                total = n,
                                @checked = n,
                                added = n,
                                alreadyInAlbum = 0,
                                waiting = 0,
                                failed = 0,
                                blocked = 0,
                                processing = new { state = "complete", stages = new[] { new { module = "video", done = n, total = n, active = false, failed = false } } }
                            });
                        }
                        if (photoRuns.TryGetValue(run, out var pids))
                        {
                            int n = pids.Count;
                            return JsonWire(new
                            {
                                state = "complete",
                                total = n,
                                @checked = n,
                                added = n,
                                alreadyInAlbum = 0,
                                waiting = 0,
                                failed = 0,
                                blocked = 0,
                                processing = new
                                {
                                    state = "complete",
                                    stages = new[]
                                    {
                                        new { module = "documents", done = n, total = n, active = false, failed = false },
                                        new { module = "faces", done = n, total = n, active = false, failed = false }
                                    }
                                }
                            });
                        }
                    }
                    return JsonWire(new { error = "Not found" }, HttpStatusCode.NotFound);
                }
                return JsonWire(new { error = "Not found" }, HttpStatusCode.NotFound);
            }
        };

        window.Show();
        try
        {
            await WaitUntil(() => window.NewEntryHost.Visibility == Visibility.Visible && window.SendView != null, "Video-stop window loaded");
            var entry = window.EntryState!;
            var entryView = window.EntryView!;
            var fam = window.FamilyState!;
            var famView = window.FamilyView!;
            var media = window.MediaState!;
            var review = window.ReviewState!;
            var reviewView = window.ReviewView!;
            var send = window.SendState!;
            var sendView = window.SendView!;

            await window.ScanInEntryAsync(EntrySourceKind.Takeout, folder);
            await WaitUntil(() => entry.Page == EntryPage.Code, "Video-stop scanned");
            entryView.EntryAddressInput.Text = url;
            entry.EditCode();
            entryView.Sync();
            entryView.EntryCodeInput.Password = ConnectCheckCode;
            await window.ConnectInEntryAsync(allowRetryWhenUnreachable: true);
            await WaitUntil(() => entry.IsConnected, "Video-stop connected");
            Click(entryView.PrimaryButton);
            await WaitUntil(() => entry.Page == EntryPage.Family, "Video-stop family");
            fam.Apply(FamilyChoice.Family, ["Lia"]);
            famView.Sync();
            Click(famView.ChooseMediaButton);
            await WaitUntil(() => entry.Page == EntryPage.Media && !window.IsBusy && media.VideosSupported,
                "Video-stop media ready with videos found");
            await window.CheckSelectionInMediaAsync();
            await WaitUntil(() => entry.Page == EntryPage.Review && review.Items.Count == 5 && reviewView.AliveTileCount >= 5,
                $"Video-stop review ready with 3 photos + 2 videos (got {review.Items.Count})");
            await FlushRenderAsync(window);

            // Initially untick p3.jpg so Run 1 sends only p1, p2 + v1, v2.
            var p3Item = review.Items.Single(i => !i.IsVideo && i.Id.EndsWith("p3.jpg", StringComparison.OrdinalIgnoreCase));
            var v2Item = review.Items.Single(i => i.IsVideo && i.Id.EndsWith("v2.mov", StringComparison.OrdinalIgnoreCase));
            reviewView.TryGetAliveCheckBox(p3Item.Id)!.IsChecked = false;
            await WaitUntil(() => !review.IsTicked(p3Item.Id) && review.SelectedPhotoCount == 2 && review.SelectedVideoCount == 2,
                "Video-stop unticked p3 before first Send");

            // First Send: photos upload & hand off, v1 finishes, v2 holds -> Stop sending!
            Click(reviewView.SendButton);
            await video2HoldReached.Task.WaitAsync(TimeSpan.FromSeconds(15));
            await WaitUntil(() => send.Phase == SendPhase.Uploading && sendView.StopSendingButton.IsVisible,
                "Video-stop holding during video 2 upload");
            Click(sendView.StopSendingButton);
            var firstTask = window.FluentSendTask;
            if (firstTask != null) await firstTask.WaitAsync(TimeSpan.FromSeconds(15));
            await WaitUntil(() => send.Phase == SendPhase.Paused, $"Video-stop entered Paused (got {send.Phase})");

            if (goBackAndEdit)
            {
                // (a) Back to review -> untick v2.mov AND tick p3.jpg -> Send!
                Click(sendView.BackToReviewButton);
                await WaitUntil(() => entry.Page == EntryPage.Review && !review.FrozenForSend && review.Items.Count == 5,
                    "Video-stop Back to review restored all 5 items unfrozen");
                await FlushRenderAsync(window);

                reviewView.TryGetAliveCheckBox(v2Item.Id)!.IsChecked = false;
                reviewView.TryGetAliveCheckBox(p3Item.Id)!.IsChecked = true;
                await WaitUntil(() => !review.IsTicked(v2Item.Id) && review.IsTicked(p3Item.Id)
                    && review.SelectedPhotoCount == 3 && review.SelectedVideoCount == 1,
                    "Video-stop unticked v2 and ticked p3");

                int vStartedBeforeSecondSend;
                lock (gate) vStartedBeforeSecondSend = videoStartedKeys.Count;

                Click(reviewView.SendButton);
                await WaitUntil(() => window.FluentSendTask != null && !ReferenceEquals(window.FluentSendTask, firstTask) && entry.Page == EntryPage.Sending,
                    "Video-stop second Send started");
                await window.FluentSendTask!.WaitAsync(TimeSpan.FromSeconds(15));
                await WaitUntil(() => send.Phase == SendPhase.Finished, $"Video-stop second Send finished (phase={send.Phase}, pause='{send.PauseMessage}')");

                lock (gate)
                {
                    Check(photoUploadCounts.Count == 3 && photoUploadCounts.Values.All(c => c == 1),
                        $"Expected all 3 photos (including newly ticked p3) uploaded exactly once, got {photoUploadCounts.Count} distinct / max={photoUploadCounts.Values.DefaultIfEmpty().Max()}");
                    Check(videoFinishedKeys.Count == 1 && videoFinishedKeys.Values.All(c => c == 1),
                        $"Expected only v1 finished (unticked v2 must NOT be sent!), got finished={videoFinishedKeys.Count}");
                    Check(videoStartedKeys.Count == vStartedBeforeSecondSend,
                        $"Second Send must not start any transfer for unticked v2 (before={vStartedBeforeSecondSend}, after={videoStartedKeys.Count})");
                }
            }
            else
            {
                // (b) Resume import -> keeps run, sends nothing twice, finishes v2!
                Click(sendView.ResumeButton);
                await WaitUntil(() => window.FluentSendTask != null && !ReferenceEquals(window.FluentSendTask, firstTask),
                    "Video-stop Resume started");
                await window.FluentSendTask!.WaitAsync(TimeSpan.FromSeconds(15));
                await WaitUntil(() => send.Phase == SendPhase.Finished, $"Video-stop Resume finished (phase={send.Phase}, pause='{send.PauseMessage}')");

                lock (gate)
                {
                    Check(photoUploadCounts.Count == 2 && photoUploadCounts.Values.All(c => c == 1),
                        $"Resume must NOT re-upload any photos (expected 2 photos once each, got {photoUploadCounts.Count} / max={photoUploadCounts.Values.DefaultIfEmpty().Max()})");
                    Check(videoFinishedKeys.Count == 2 && videoFinishedKeys.Values.All(c => c == 1),
                        $"Resume must finish both videos once each with zero duplicates (got {videoFinishedKeys.Count} / max={videoFinishedKeys.Values.DefaultIfEmpty().Max()})");
                }
            }
        }
        finally
        {
            window.Close();
        }
    }
}
