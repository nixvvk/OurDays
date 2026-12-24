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
        Console.WriteLine("Windows library days: GET/POST /api/import/history validation, 401/403 retention, drop rules, sidecar isolation and sealed handoff passed.");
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
        var serverInfo = new AlbumInfo(2, "Our Days", [new("m1", "Maya", [], "person")],
            AlbumId: AlbumId, Generation: 3, BackgroundImport: true, ProcessingProgress: true, People: 1, Secure: new SecurePort(8780));
        using var plain = new AlbumClient(new PlainStub(req =>
            req.RequestUri!.AbsolutePath == "/api/import/info" ? JsonHttp(serverInfo) : JsonHttp(Limits)));

        var (connected, _) = await plain.ConnectWithCode(Address, Code, "PC", keys, default, _ => async (req, _) =>
        {
            if (req.RequestUri!.AbsolutePath == "/api/import/info") return JsonWire(serverInfo);
            using var doc = JsonDocument.Parse(await req.Content!.ReadAsStringAsync());
            string hash = doc.RootElement.GetProperty("keyHash").GetString()!;
            string proof = ConnectCode.Hex(HMACSHA256.HashData(secret, Encoding.UTF8.GetBytes($"album\n{hash}\n{ConnId}\nm1")));
            return JsonWire(new { connection = ConnId, member = "m1", proof }, HttpStatusCode.Created);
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
                sourceKey: srcKey, member: "m1", source: lib.Source, libraryId: libId, members: ["m1"], minimum: 1);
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
}
