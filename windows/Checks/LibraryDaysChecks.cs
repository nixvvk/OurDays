using System.Diagnostics;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using OurDays.Import;
using static CheckHelpers;

/// Checks GET/POST /api/import/history validation, 401/403 retention, drop rules, sidecar isolation,
/// person-change guard, non-blocking delivery, and sealed background run handoff reporting.
static class LibraryDaysChecks
{
    private const string AlbumId = "0123456789abcdef0123456789abcdef";
    private const string CertMark = "43a6c6a699b894264a75b91482de8f15e180c8308b3a2e0e97c1a0b801f328f3";
    private const string ConnId = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    private const string Code = "123456789012";
    private static readonly string LanHost = string.Join('.', 10, 2, 3, 4);
    private static readonly string Address = $"http://{LanHost}:8767/";
    private static readonly Uri AddressUri = new(Address);
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);
    private static readonly Member[] Members = [new("anna", "Anna", [], "person"), new("leo", "Leo", [], "person")];
    private static readonly AlbumInfo Info = new(2, "Our Days", Members, AlbumId: AlbumId, Generation: 3, People: 1, Secure: new SecurePort(8780));
    private static readonly Limits Limits = new(true, true, true, 50_000_000, 50, ["JPEG"]);

    private sealed class PlainStub(Func<HttpRequestMessage, HttpResponseMessage> answer) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken) =>
            Task.FromResult(answer(request));
    }

    private static HttpResponseMessage JsonHttp(object payload, HttpStatusCode status = HttpStatusCode.OK) =>
        new(status) { Content = new StringContent(JsonSerializer.Serialize(payload, Json), Encoding.UTF8, "application/json") };

    private static WireReply JsonWire(object payload, HttpStatusCode status = HttpStatusCode.OK) =>
        new(JsonSerializer.SerializeToUtf8Bytes(payload, Json), status, CertMark);

    private static async Task<(AlbumClient Client, MemoryAlbumKeys Keys)> OpenConnectedFor(
        string member, Func<HttpRequestMessage, CancellationToken, Task<WireReply>> historyHandler)
    {
        var keys = new MemoryAlbumKeys();
        byte[] secret = ConnectCode.Secret(Code, AlbumId, CertMark);
        using var plain = new AlbumClient(new PlainStub(req =>
            req.RequestUri!.AbsolutePath == "/api/import/info" ? JsonHttp(Info) : JsonHttp(Limits)));

        Func<CertTrust, AlbumWire> connectWire = _ => async (req, _) =>
        {
            if (req.RequestUri!.AbsolutePath == "/api/import/info") return JsonWire(Info);
            using var doc = JsonDocument.Parse(await req.Content!.ReadAsStringAsync());
            string hash = doc.RootElement.GetProperty("keyHash").GetString()!;
            string proof = ConnectCode.Hex(HMACSHA256.HashData(secret, Encoding.UTF8.GetBytes($"album\n{hash}\n{ConnId}\n{member}")));
            return JsonWire(new { connection = ConnId, member, proof }, HttpStatusCode.Created);
        };
        var (connected, _) = await plain.ConnectWithCode(Address, Code, "PC", keys, default, connectWire);
        connected.Dispose();

        var (client, _) = await plain.OpenConnected(Address, keys, default, _ => async (req, ct) =>
        {
            if (req.RequestUri!.AbsolutePath == "/api/import/info") return JsonWire(Info);
            if (req.RequestUri.AbsolutePath == "/api/uploads/status") return JsonWire(Limits);
            return await historyHandler(req, ct);
        });
        return (client, keys);
    }

    internal static async Task Run(string parentRoot)
    {
        await CheckFetchLibrariesValidation();
        await CheckReportDeliveryAndRetention(parentRoot);
        await CheckSealedRunHandoffReport(parentRoot);
        CheckUnreadableScanHoldsDay(parentRoot);
        Console.WriteLine("Windows library days: GET/POST /api/import/history validation, 401/403 retention, drop rules, sidecar isolation, sealed handoff and unreadable-scan holds passed.");
    }

    private static async Task CheckFetchLibrariesValidation()
    {
        // Without a code: zero HTTP calls, returns empty.
        int plainCalls = 0;
        using (var plain = new AlbumClient(new PlainStub(_ => { plainCalls++; return JsonHttp(Info); })))
        {
            var libs = await plain.FetchLibraries(AddressUri);
            Check(libs.Length == 0 && plainCalls == 0, "FetchLibraries without code must return empty with 0 HTTP calls");
        }

        // Valid response with optional server `last` field ignored cleanly.
        object reply = new
        {
            member = "anna",
            libraries = new object[]
            {
                new
                {
                    source = "google-takeout",
                    library = "old-1",
                    photos = new { from = (string?)null, to = "2026-12-01" },
                    videos = (object?)null,
                    members = new[] { "anna", "leo" },
                    minimum = 1,
                    last = new { at = "2026-12-01T18:20:00Z", added = 3, already = 0, waiting = 0, failed = 0 }
                }
            }
        };
        var (client, _) = await OpenConnectedFor("anna", (_, _) => Task.FromResult(JsonWire(reply)));
        using (client)
        {
            var libs = await client.FetchLibraries(AddressUri);
            Check(libs.Length == 1 && libs[0].Library == "old-1" && libs[0].Latest == "2026-12-01"
                && libs[0].GoesOnFrom == new DateOnly(2026, 11, 1), "valid FetchLibraries");
        }

        // Invalid answers (wrong member, bad ISO date, invalid minimum) must be refused.
        object[] badReplies =
        [
            new { member = "leo", libraries = Array.Empty<object>() },
            new
            {
                member = "anna",
                libraries = new object[]
                {
                    new { source = "google-takeout", library = "bad-date", photos = new { from = (string?)null, to = "2026-02-30" }, videos = (object?)null, members = new[] { "anna" }, minimum = 1 }
                }
            },
            new
            {
                member = "anna",
                libraries = new object[]
                {
                    new { source = "google-takeout", library = "bad-from", photos = new { from = "not-a-day", to = "2026-12-01" }, videos = (object?)null, members = new[] { "anna" }, minimum = 1 }
                }
            },
            new
            {
                member = "anna",
                libraries = new object[]
                {
                    new { source = "google-takeout", library = "bad-min", photos = new { from = (string?)null, to = "2026-12-01" }, videos = (object?)null, members = new[] { "anna" }, minimum = 3 }
                }
            }
        ];
        foreach (var bad in badReplies)
        {
            var (badClient, _) = await OpenConnectedFor("anna", (_, _) => Task.FromResult(JsonWire(bad)));
            using (badClient)
            {
                await Refused(() => badClient.FetchLibraries(AddressUri), "invalid history response must be rejected");
            }
        }
    }

    private static async Task CheckReportDeliveryAndRetention(string parentRoot)
    {
        string dir = Path.Combine(parentRoot, "library-days-delivery");
        var store = new StateStore(dir);
        var reportsStore = store.ReportsFor(AddressUri, AlbumId);
        string srcKey = LastImport.SourceKey("google-takeout", Path.Combine(dir, "export"));

        var baseState = new SavedAlbumState(
            2, Address, "google-takeout", Path.Combine(dir, "export"), TimeZoneInfo.Utc.Id,
            [], [], [], null, new(), AlbumId: AlbumId, Generation: 3);
        store.Save(baseState);

        void QueueImport(string? start, string reach, string? member = "anna", bool photosLeftOut = false)
        {
            var run = LastImportRun.Create(reach, reach, export: true, start: start, media: MediaChoice.Photos,
                sourceKey: srcKey, member: member, source: "google-takeout", libraryId: "lib-1", members: ["anna", "leo"], minimum: 1);
            store.BeginRun(AddressUri, AlbumId, 3, run, "2026-12-23", TimeZoneInfo.Utc);
            store.FinishRun(AddressUri, AlbumId, 3, photosLeftOut: photosLeftOut, videosLeftOut: false);
        }

        // 1) Without a code (member == null): no sidecar file written, zero HTTP calls.
        QueueImport(null, "2026-12-10", member: null);
        Check(!File.Exists(reportsStore.FilePath), "no code must not create .reports.json");

        // 2) Network failure, 503, 429, 401, 403, 403 waiting, 401 key ALL keep queued reports intact!
        QueueImport(null, "2026-12-15");
        QueueImport("2026-12-15", "2026-12-20");
        Check(File.Exists(reportsStore.FilePath) && reportsStore.Read().Length == 2, "two reports queued");

        var sentBodies = new List<string>();
        string? seenBearer = null;
        HttpStatusCode status = HttpStatusCode.ServiceUnavailable;
        object replyObj = new { error = "busy" };
        bool throwNet = true;

        var (client, _) = await OpenConnectedFor("anna", async (req, _) =>
        {
            if (req.Headers.Authorization?.Parameter is { Length: > 0 } token) seenBearer = token;
            if (throwNet) throw new HttpRequestException("offline");
            sentBodies.Add(await req.Content!.ReadAsStringAsync());
            return JsonWire(replyObj, status);
        });
        string rawFile = File.ReadAllText(reportsStore.FilePath, Encoding.UTF8);
        Check(!rawFile.Contains("Bearer", StringComparison.Ordinal),
            "sidecar report file must never contain a Bearer header");

        using (client)
        {
            // Offline -> kept; TryDeliverReports never throws!
            await Refused(() => client.DeliverReports(AddressUri, reportsStore), "offline keeps reports");
            Check(!string.IsNullOrEmpty(seenBearer) && !rawFile.Contains(seenBearer, StringComparison.Ordinal),
                "sidecar report file must never contain the connection key");
            await client.TryDeliverReports(AddressUri, reportsStore);
            Check(reportsStore.Read().Length == 2, "offline must keep queued reports");

            // 503, 429, plain 401, plain 403, 403 waiting, 401 key -> ALL keep queued reports!
            throwNet = false;
            (HttpStatusCode Status, object Payload, string Label)[] keepStatuses =
            [
                (HttpStatusCode.ServiceUnavailable, new { error = "busy" }, "503"),
                (HttpStatusCode.TooManyRequests, new { error = "slow" }, "429"),
                (HttpStatusCode.Unauthorized, new { error = "auth" }, "plain 401"),
                (HttpStatusCode.Forbidden, new { error = "denied" }, "plain 403"),
            ];
            foreach (var item in keepStatuses)
            {
                status = item.Status;
                replyObj = item.Payload;
                await Refused(() => client.DeliverReports(AddressUri, reportsStore), $"{item.Label} must keep reports");
                Check(reportsStore.Read().Length == 2, $"{item.Label} dropped a queued report");
            }
            // 403 waiting throws ConnectProblem.Waiting AND keeps queued reports; TryDeliverReports swallows it without error.
            status = HttpStatusCode.Forbidden;
            replyObj = new { code = "waiting" };
            bool sawWaiting = false;
            try { await client.DeliverReports(AddressUri, reportsStore); }
            catch (ConnectProblem ex) when (ex.Kind == ConnectProblemKind.Waiting) { sawWaiting = true; }
            Check(sawWaiting && reportsStore.Read().Length == 2, "403 waiting must throw Waiting and keep queued reports");
            await client.TryDeliverReports(AddressUri, reportsStore);
            Check(reportsStore.Read().Length == 2, "TryDeliverReports on 403 waiting must keep reports and not throw");

            // Now deliver with 202: both reports arrive oldest-first, and the empty sidecar file is deleted.
            sentBodies.Clear();
            status = HttpStatusCode.Accepted;
            replyObj = new { };
            await client.DeliverReports(AddressUri, reportsStore);
            Check(sentBodies.Count == 2 && !File.Exists(reportsStore.FilePath), "202 must deliver both and delete empty file");
            using (var d0 = JsonDocument.Parse(sentBodies[0]))
            using (var d1 = JsonDocument.Parse(sentBodies[1]))
            {
                Check(d0.RootElement.GetProperty("start").ValueKind == JsonValueKind.Null
                    && d1.RootElement.GetProperty("start").GetString() == "2026-12-15",
                    "reports must be delivered oldest-first with explicit start: null");
            }

            // Saving SavedAlbumState after delivery never revives a delivered report.
            store.Save(baseState);
            Check(!File.Exists(reportsStore.FilePath) && reportsStore.Read().Length == 0,
                "saving SavedAlbumState must not revive delivered reports");

            // 200, 400, 404, 409 all drop the report.
            foreach (var dropCode in new[] { HttpStatusCode.OK, HttpStatusCode.BadRequest, HttpStatusCode.NotFound, HttpStatusCode.Conflict })
            {
                QueueImport(null, "2026-12-21");
                status = dropCode;
                replyObj = new { };
                await client.DeliverReports(AddressUri, reportsStore);
                Check(!File.Exists(reportsStore.FilePath), $"{(int)dropCode} must drop the report");
            }

            // 401 code:"key" throws ConnectProblem.Ended AND keeps the queued report.
            QueueImport(null, "2026-12-22");
            status = HttpStatusCode.Unauthorized;
            replyObj = new { code = "key" };
            bool ended = false;
            try { await client.DeliverReports(AddressUri, reportsStore); }
            catch (ConnectProblem ex) when (ex.Kind == ConnectProblemKind.Ended) { ended = true; }
            Check(ended && reportsStore.Read().Length == 1, "401 key must keep the queued report");
        }

        // 3) Computer changed hands to Leo: Anna's queued report is NOT sent to the album and IS dropped.
        int leoPosts = 0;
        var (leoClient, _) = await OpenConnectedFor("leo", (_, _) => { leoPosts++; return Task.FromResult(JsonWire(new { }, HttpStatusCode.OK)); });
        using (leoClient)
        {
            await leoClient.DeliverReports(AddressUri, reportsStore);
            Check(leoPosts == 0 && !File.Exists(reportsStore.FilePath),
                "report for another person must never be sent when computer changes hands");
        }

        // 4) Sidecar queue caps at 50 entries, keeping the newest 50.
        for (int i = 1; i <= 55; i++)
        {
            reportsStore.Append(new LibraryReport(
                "anna", AlbumId, 3, "google-takeout", "lib-1", null, null, $"2026-11-{(i % 28) + 1:D2}",
                true, false, ["anna"], 1));
        }
        Check(reportsStore.Read().Length == LibraryReportStore.MaxReports, "sidecar must cap at 50 entries");
        reportsStore.Save([]);
        Check(!File.Exists(reportsStore.FilePath), "clearing sidecar deletes file");

        // 5) WithSendsFor stores member display name without any secret.
        var withPerson = baseState.WithSendsFor("anna", Info);
        Check(withPerson.SendsFor == new SendsForPerson("anna", "Anna"), "WithSendsFor sets id and display name");
        Check(withPerson.WithSendsFor(null, Info).SendsFor == null, "WithSendsFor(null) clears person");
    }

    private sealed class CancelOnHandoff(Action onHandoff) : IProgress<BackgroundRunProgress>
    {
        public bool HandedOff { get; private set; }
        public void Report(BackgroundRunProgress value)
        {
            if (value.HandedOff && !HandedOff)
            {
                HandedOff = true;
                onHandoff();
            }
        }
    }

    private static async Task CheckSealedRunHandoffReport(string parentRoot)
    {
        byte[] jpeg = [0xFF, 0xD8, 0xFF, 0xD9];
        string folder = Path.Combine(parentRoot, "sealed-report-photos");
        Directory.CreateDirectory(folder);
        File.WriteAllBytes(Path.Combine(folder, "p1.jpg"), [.. jpeg, 61]);

        var server = new BackgroundQueueSimulated { AlbumId = AlbumId, Generation = 3, BackgroundImport = true, ProcessingProgress = true };
        using var invoker = new HttpMessageInvoker(server);
        var historyPosts = new List<string>();
        int postsBeforeHandoff = -1;

        var keys = new MemoryAlbumKeys();
        byte[] secret = ConnectCode.Secret(Code, AlbumId, CertMark);
        var serverInfo = new AlbumInfo(2, "Our Days", [.. server.Members],
            AlbumId: AlbumId, Generation: 3, BackgroundImport: true, ProcessingProgress: true, People: 1, Secure: new SecurePort(8780));
        using var plain = new AlbumClient(new PlainStub(req =>
            req.RequestUri!.AbsolutePath == "/api/import/info" ? JsonHttp(serverInfo) : JsonHttp(Limits)));

        var (connected, _) = await plain.ConnectWithCode(Address, Code, "PC", keys, default, _ => async (req, _) =>
        {
            if (req.RequestUri!.AbsolutePath == "/api/import/info") return JsonWire(serverInfo);
            using var doc = JsonDocument.Parse(await req.Content!.ReadAsStringAsync());
            string hash = doc.RootElement.GetProperty("keyHash").GetString()!;
            string proof = ConnectCode.Hex(HMACSHA256.HashData(secret, Encoding.UTF8.GetBytes($"album\n{hash}\n{ConnId}\nivy")));
            return JsonWire(new { connection = ConnId, member = "ivy", proof }, HttpStatusCode.Created);
        });
        connected.Dispose();

        var (client, dest) = await plain.OpenConnected(Address, keys, default, _ => async (req, ct) =>
        {
            if (req.RequestUri!.AbsolutePath == "/api/import/info") return JsonWire(serverInfo);
            if (req.RequestUri.AbsolutePath == "/api/import/history")
            {
                historyPosts.Add(await req.Content!.ReadAsStringAsync(ct));
                return JsonWire(new { }, HttpStatusCode.Accepted);
            }
            using var fwd = new HttpRequestMessage(req.Method, new Uri("http://127.0.0.1:8765" + req.RequestUri.PathAndQuery))
            {
                Content = req.Content
            };
            foreach (var h in req.Headers) fwd.Headers.TryAddWithoutValidation(h.Key, h.Value);
            try
            {
                using var resp = await invoker.SendAsync(fwd, ct);
                byte[] bytes = await resp.Content.ReadAsByteArrayAsync(ct);
                return new WireReply(bytes, resp.StatusCode, CertMark);
            }
            finally { fwd.Content = null; }
        });

        using (client)
        {
            var lib = Library.Scan(folder, takeout: false);
            var sel = new Selection(lib, dest);
            sel.Assign(lib.Photos[0], [dest.Info.Members[0]], new DateOnly(2026, 12, 10));
            var store = new StateStore(Path.Combine(parentRoot, "sealed-report-state"));
            string srcKey = LastImport.SourceKey(lib.Source, lib.Root);
            string libId = lib.LibraryId("key-sealed");
            store.Save(sel.ExportState());
            var run = LastImportRun.Create("2026-12-15", "2026-12-10", export: true, media: MediaChoice.Photos,
                sourceKey: srcKey, member: "ivy", source: lib.Source, libraryId: libId, members: ["ivy"], minimum: 1);
            store.BeginRun(dest.Address, dest.Info.AlbumId, dest.Info.Generation, run, "2026-12-15", TimeZoneInfo.Utc);

            using var handoffCts = new CancellationTokenSource();
            var handoff = new CancelOnHandoff(() =>
            {
                postsBeforeHandoff = historyPosts.Count;
                handoffCts.Cancel();
            });
            try
            {
                await client.SendWithState(sel, "key-sealed", store, null, handoffCts.Token,
                    runProgress: handoff, pollInterval: TimeSpan.FromMilliseconds(5));
            }
            catch (OperationCanceledException) when (handoff.HandedOff) { }

            Check(postsBeforeHandoff == 1 && historyPosts.Count == 1,
                $"expected 1 POST /api/import/history BEFORE HandedOff, got {postsBeforeHandoff}/{historyPosts.Count}");
            using (var doc = JsonDocument.Parse(historyPosts[0]))
            {
                var r = doc.RootElement;
                Check(r.TryGetProperty("run", out var runProp) && runProp.GetString()?.Length == 32, "sealed report must carry 32-hex run token");
                Check(r.GetProperty("photos").GetBoolean() && !r.GetProperty("videos").GetBoolean(), "sealed photo report flags");
                Check(r.GetProperty("reach").GetString() == "2026-12-10", "sealed photo report reach");
            }

            // Reopen, FollowDelivery, FinishRun: must NOT send a duplicate report.
            await client.FollowDelivery(dest.Address, store, null, null, CancellationToken.None, TimeSpan.FromMilliseconds(5));
            store.FinishRun(dest.Address, dest.Info.AlbumId, dest.Info.Generation, photosLeftOut: false, videosLeftOut: false);
            await client.DeliverReports(dest.Address, store.ReportsFor(dest.Address, AlbumId));
            Check(historyPosts.Count == 1, $"FinishRun after sealed report must not duplicate, got {historyPosts.Count}");
        }
    }

    private static void RunIcacls(string arguments)
    {
        using var proc = Process.Start(new ProcessStartInfo("icacls.exe", arguments)
        {
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
            CreateNoWindow = true
        }) ?? throw new InvalidOperationException("Failed to start icacls.exe");
        proc.WaitForExit(15_000);
        Check(proc.ExitCode == 0, $"icacls {arguments} failed with {proc.ExitCode}");
    }

    private static void CheckUnreadableScanHoldsDay(string parentRoot)
    {
        if (!OperatingSystem.IsWindows()) return;
        byte[] jpeg = [0xFF, 0xD8, 0xFF, 0xD9];
        const string today = "2026-12-15";
        const string newest = "2026-12-10";
        var utc = TimeZoneInfo.Utc;

        // 1) Locked single photo file vs locked single video file: holds ONLY that kind's day and report flag;
        //    intentionally skipped files (hidden, screenshot, no-EXIF photo) never hold the day.
        {
            string folder = Path.Combine(parentRoot, "unreadable-single-file");
            Directory.CreateDirectory(folder);
            string goodPhoto = Path.Combine(folder, "good.jpg");
            string lockedPhoto = Path.Combine(folder, "locked.jpg");
            string noDatePhoto = Path.Combine(folder, "nodate.png");
            string screenshot = Path.Combine(folder, "Screenshot_2026.png");
            string hiddenPhoto = Path.Combine(folder, "hidden.jpg");
            string clipVideo = Path.Combine(folder, "clip.mov");
            File.WriteAllBytes(goodPhoto, [.. jpeg, 1]);
            File.WriteAllBytes(lockedPhoto, [.. jpeg, 2]);
            File.WriteAllBytes(noDatePhoto, [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]);
            File.WriteAllBytes(screenshot, [.. jpeg, 3]);
            File.WriteAllBytes(hiddenPhoto, [.. jpeg, 4]);
            File.SetAttributes(hiddenPhoto, FileAttributes.Hidden);
            File.WriteAllBytes(clipVideo, VideoChecks.Clip(301, 20_000, 4.0, newest));

            var store = new StateStore(Path.Combine(parentRoot, "unreadable-single-state"));
            var reportsStore = store.ReportsFor(AddressUri, AlbumId);
            string srcKey = LastImport.SourceKey("windows-folder", folder);
            store.Save(new SavedAlbumState(2, Address, "windows-folder", folder, utc.Id,
                [], [], [], null, new(), AlbumId: AlbumId, Generation: 3));

            // Lock single photo: photo scan sees UnreadableFiles == 1, video scan sees 0.
            using (new FileStream(lockedPhoto, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
            {
                var pLib = Library.Scan(folder, takeout: false, videos: false);
                var vLib = Library.Scan(folder, takeout: false, videos: true);
                Check(pLib.UnreadableFiles == 1 && pLib.HasUnreadableParts, "locked photo must set HasUnreadableParts on photo scan");
                Check(vLib.UnreadableFiles == 0 && !vLib.HasUnreadableParts, "locked photo must not affect video scan");

                store.BeginRun(AddressUri, AlbumId, 3, LastImportRun.Create(
                    today, newest, export: true, media: MediaChoice.Both, sourceKey: srcKey,
                    photosLeftOut: pLib.HasUnreadableParts, videosLeftOut: vLib.HasUnreadableParts,
                    member: "anna", source: "windows-folder", libraryId: "lib-single", members: ["anna"], minimum: 1), today, utc);
                store.FinishRun(AddressUri, AlbumId, 3, photosLeftOut: false, videosLeftOut: false, videosCompleted: true);

                var state = store.Load(AddressUri, AlbumId, 3)!;
                Check(state.NextStart(srcKey, MediaChoice.Photos, today, utc) == null, "locked photo must hold local photo day");
                Check(state.NextStart(srcKey, MediaChoice.Videos, today, utc) == new DateOnly(2026, 12, 10), "locked photo must not hold video day");
                var report = reportsStore.Read().Single();
                Check(!report.Photos && report.Videos, "locked photo report must have photos: false, videos: true");
                reportsStore.Save([]);
            }

            // Lock single video: video scan sees UnreadableFiles == 1, photo scan sees 0 -> photo moves, video stays!
            string folderV = Path.Combine(parentRoot, "unreadable-single-video");
            Directory.CreateDirectory(folderV);
            File.WriteAllBytes(Path.Combine(folderV, "good.jpg"), [.. jpeg, 5]);
            string lockedVideo = Path.Combine(folderV, "locked.mov");
            File.WriteAllBytes(lockedVideo, VideoChecks.Clip(302, 20_000, 4.0, newest));
            var storeV = new StateStore(Path.Combine(parentRoot, "unreadable-video-state"));
            var reportsV = storeV.ReportsFor(AddressUri, AlbumId);
            string srcKeyV = LastImport.SourceKey("windows-folder", folderV);
            storeV.Save(new SavedAlbumState(2, Address, "windows-folder", folderV, utc.Id,
                [], [], [], null, new(), AlbumId: AlbumId, Generation: 3));

            using (new FileStream(lockedVideo, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
            {
                var pLib = Library.Scan(folderV, takeout: false, videos: false);
                var vLib = Library.Scan(folderV, takeout: false, videos: true);
                Check(!pLib.HasUnreadableParts && vLib.UnreadableFiles == 1 && vLib.HasUnreadableParts,
                    "locked video must set HasUnreadableParts on video scan only");

                storeV.BeginRun(AddressUri, AlbumId, 3, LastImportRun.Create(
                    today, newest, export: true, media: MediaChoice.Both, sourceKey: srcKeyV,
                    photosLeftOut: pLib.HasUnreadableParts, videosLeftOut: vLib.HasUnreadableParts,
                    member: "anna", source: "windows-folder", libraryId: "lib-v", members: ["anna"], minimum: 1), today, utc);
                storeV.FinishRun(AddressUri, AlbumId, 3, photosLeftOut: false, videosLeftOut: false, videosCompleted: true);

                var state = storeV.Load(AddressUri, AlbumId, 3)!;
                Check(state.NextStart(srcKeyV, MediaChoice.Photos, today, utc) == new DateOnly(2026, 12, 10), "locked video must not hold photo day");
                Check(state.NextStart(srcKeyV, MediaChoice.Videos, today, utc) == null, "locked video must hold local video day");
                var report = reportsV.Read().Single();
                Check(report.Photos && !report.Videos, "locked video report must have photos: true, videos: false");
                reportsV.Save([]);
            }

            // Unlocked complete scan on folder (still containing hidden file, screenshot, and no-date photo): moves photo day!
            var completeP = Library.Scan(folder, takeout: false, videos: false);
            var completeV = Library.Scan(folder, takeout: false, videos: true);
            Check(!completeP.HasUnreadableParts && !completeV.HasUnreadableParts,
                "hidden file, screenshot and no-date photo must not count as unreadable");
            store.BeginRun(AddressUri, AlbumId, 3, LastImportRun.Create(
                today, newest, export: true, media: MediaChoice.Both, sourceKey: srcKey,
                photosLeftOut: completeP.HasUnreadableParts, videosLeftOut: completeV.HasUnreadableParts,
                member: "anna", source: "windows-folder", libraryId: "lib-single", members: ["anna"], minimum: 1), today, utc);
            store.FinishRun(AddressUri, AlbumId, 3, photosLeftOut: false, videosLeftOut: false, videosCompleted: true);
            Check(store.Load(AddressUri, AlbumId, 3)!.NextStart(srcKey, MediaChoice.Photos, today, utc) == new DateOnly(2026, 12, 10),
                "complete scan after unlock must move photo day");
            Check(reportsStore.Read().Single() is { Photos: true, Videos: true },
                "complete scan report must have photos: true, videos: true");
        }

        // 2) Locked subfolder (ACL deny list-directory): holds local day & report; restoring ACL moves it on next scan.
        {
            string folder = Path.Combine(parentRoot, "unreadable-subfolder");
            string lockedSub = Path.Combine(folder, "private-sub");
            Directory.CreateDirectory(lockedSub);
            File.WriteAllBytes(Path.Combine(folder, "top.jpg"), [.. jpeg, 9]);
            File.WriteAllBytes(Path.Combine(lockedSub, "inside.jpg"), [.. jpeg, 10]);

            var store = new StateStore(Path.Combine(parentRoot, "unreadable-sub-state"));
            var reportsStore = store.ReportsFor(AddressUri, AlbumId);
            string srcKey = LastImport.SourceKey("windows-folder", folder);
            store.Save(new SavedAlbumState(2, Address, "windows-folder", folder, utc.Id,
                [], [], [], null, new(), AlbumId: AlbumId, Generation: 3));

            RunIcacls($"\"{lockedSub}\" /deny *S-1-1-0:(RD) /Q");
            try
            {
                var pLib = Library.Scan(folder, takeout: false, videos: false);
                Check(pLib.UnreadableFolders == 1 && pLib.HasUnreadableParts,
                    $"locked subfolder must set UnreadableFolders=1, got {pLib.UnreadableFolders}");
                store.BeginRun(AddressUri, AlbumId, 3, LastImportRun.Create(
                    today, newest, export: true, media: MediaChoice.Photos, sourceKey: srcKey,
                    photosLeftOut: pLib.HasUnreadableParts,
                    member: "anna", source: "windows-folder", libraryId: "lib-sub", members: ["anna"], minimum: 1), today, utc);
                store.FinishRun(AddressUri, AlbumId, 3, photosLeftOut: false, videosLeftOut: false);

                Check(store.Load(AddressUri, AlbumId, 3)!.NextStart(srcKey, MediaChoice.Photos, today, utc) == null,
                    "locked subfolder must hold local photo day");
                Check(!reportsStore.Read().Single().Photos, "locked subfolder report must have photos: false");
                reportsStore.Save([]);
            }
            finally
            {
                RunIcacls($"\"{lockedSub}\" /remove:d *S-1-1-0 /Q");
            }

            var complete = Library.Scan(folder, takeout: false, videos: false);
            Check(!complete.HasUnreadableParts && complete.Photos.Count == 2, "restored subfolder scan must be complete");
            store.BeginRun(AddressUri, AlbumId, 3, LastImportRun.Create(
                today, newest, export: true, media: MediaChoice.Photos, sourceKey: srcKey,
                photosLeftOut: complete.HasUnreadableParts,
                member: "anna", source: "windows-folder", libraryId: "lib-sub", members: ["anna"], minimum: 1), today, utc);
            store.FinishRun(AddressUri, AlbumId, 3, photosLeftOut: false, videosLeftOut: false);
            Check(store.Load(AddressUri, AlbumId, 3)!.NextStart(srcKey, MediaChoice.Photos, today, utc) == new DateOnly(2026, 12, 10),
                "complete scan after subfolder unlock must move photo day");
            Check(reportsStore.Read().Single().Photos, "complete scan after subfolder unlock must report photos: true");
        }
    }
}
