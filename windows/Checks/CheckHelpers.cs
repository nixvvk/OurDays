using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using OurDays.Import;

// Shared check helpers and simulated album servers.
static class CheckHelpers
{
    internal static readonly TimeZoneInfo Pacific = TimeZoneInfo.FindSystemTimeZoneById(
        OperatingSystem.IsWindows() ? "Pacific Standard Time" : "America/Los_Angeles");

    internal static void Check(bool success, string description)
    {
        if (!success) throw new Exception(description);
    }

    // The report of a scan says the same in both languages: the same lines with the same numbers and names, all translated.
    internal static void CheckCounts(Library library)
    {
        string[] english = library.Counts().TrimEnd().Split(Environment.NewLine), ukrainian = library.Counts(ukrainian: true).TrimEnd().Split(Environment.NewLine);
        Check(english.Length == ukrainian.Length, $"the counts have {english.Length} lines in English and {ukrainian.Length} in Ukrainian");
        foreach (var (line, translated) in english.Zip(ukrainian))
        {
            string[] words = line.Split("   ", 2), other = translated.Split("   ", 2);
            Check(words[1] == other[1] && words[0] != other[0] && other[0].Any(c => c is >= 'А' and <= 'я'), $"the count '{line}' in Ukrainian: '{translated}'");
        }
    }

    internal static async Task Refused(Func<Task> action, string message)
    {
        try { await action(); }
        catch (ImportProblem) { return; }
        throw new Exception(message);
    }
}

sealed class SynchronousProgress<T>(Action<T> handler) : IProgress<T>
{
    public void Report(T value) => handler(value);
}


sealed class NonSeekableReadStream(byte[] data, int maxChunk = 97) : Stream
{
    private int pos;
    public override bool CanRead => true;
    public override bool CanSeek => false;
    public override bool CanWrite => false;
    public override long Length => throw new NotSupportedException();
    public override long Position { get => throw new NotSupportedException(); set => throw new NotSupportedException(); }
    public override void Flush() { }
    public override int Read(byte[] buffer, int offset, int count) => Read(buffer.AsSpan(offset, count));
    public override int Read(Span<byte> buffer)
    {
        if (pos >= data.Length || buffer.Length == 0) return 0;
        int n = Math.Min(Math.Min(buffer.Length, maxChunk), data.Length - pos);
        data.AsSpan(pos, n).CopyTo(buffer);
        pos += n;
        return n;
    }
    public override long Seek(long offset, SeekOrigin origin) => throw new NotSupportedException();
    public override void SetLength(long value) => throw new NotSupportedException();
    public override void Write(byte[] buffer, int offset, int count) => throw new NotSupportedException();
}


sealed class CustomInfoSimulated(AlbumInfo info) : HttpMessageHandler
{
    protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
    {
        object payload = request.RequestUri!.AbsolutePath == "/api/import/info"
            ? info
            : new Limits(true, true, true, 5000, 10, ["JPEG"]);
        return Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new StringContent(JsonSerializer.Serialize(payload), Encoding.UTF8, "application/json")
        });
    }
}


sealed class ExactUpdateSimulated : HttpMessageHandler
{
    private sealed record StoredPhoto(string Target, string Sha, HashSet<string> Members);
    private sealed record PendingToken(long CatalogRevision, List<(string Ref, string Target, string AssetId, string Rev, string Source, string Library, string[] MissingMembers, bool Link)> Items);

    private readonly Dictionary<string, StoredPhoto> bySha = new(StringComparer.Ordinal);
    private readonly HashSet<string> hiddenShas = new(StringComparer.Ordinal);
    private readonly HashSet<string> disputedShas = new(StringComparer.Ordinal);
    private readonly Dictionary<(string Source, string Library, string AssetId), (string Rev, string Target)> links = new();
    private readonly Dictionary<string, (List<(string Id, string Sha, long Bytes)> Files, bool Published)> batches = new(StringComparer.Ordinal);
    private readonly Dictionary<string, PendingToken> previewTokens = new(StringComparer.Ordinal);
    private readonly Queue<string> tokenOrder = new();
    private readonly Dictionary<string, (int Photos, int Names, int Links)> appliedOps = new(StringComparer.Ordinal);
    private long catalogRev = 10;
    public bool AdvertiseExact { get; set; } = true;
    public bool AdvertiseScans { get; set; }
    public bool AdvertiseRecordsSenders { get; set; }
    public int PageSize { get; set; } = 2000;
    public int MaxBatch { get; set; } = 100;
    public string AdminCookieName { get; set; } = "album_admin";
    public bool ForceBadIndex { get; set; }
    public int TransientDisconnects { get; set; }
    public int TotalUploads { get; private set; }
    public long UploadedImageBytes { get; private set; }

    public void SeedHiddenSha(string sha) => hiddenShas.Add(sha);
    public void SeedDisputedSha(string sha) => disputedShas.Add(sha);
    public void BumpRevision() => catalogRev++;
    public void EvictAllPreviewTokens() { previewTokens.Clear(); tokenOrder.Clear(); }
    public Action? OnAfterPreview { get; set; }
    public Action? OnAfterApply { get; set; }
    public Action? OnBeforeBatchCreate { get; set; }
    public Action? OnBeforeFileUpload { get; set; }
    public void MutateFirstTargetMembers(string memberToRemove)
    {
        foreach (var s in bySha.Values) s.Members.Remove(memberToRemove);
    }

    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken stop)
    {
        var path = request.RequestUri!.AbsolutePath;
        if (path == "/api/import/info")
        {
            if (AdvertiseExact && request.RequestUri.Scheme == "https")
            {
                return JsonOk(new
                {
                    contract = 2,
                    album = "G4 Album",
                    albumId = "alb-g4",
                    generation = 7L,
                    scans = AdvertiseScans,
                    recordsSenders = AdvertiseRecordsSenders,
                    update = 1,
                    updateModes = new[] { "names", "exact" },
                    catalogRevision = catalogRev,
                    pageSize = PageSize,
                    members = new[]
                    {
                        new { id = "sky", name = "Sky", aliases = new[] { "Sky" }, kind = "person", group = "family" },
                        new { id = "fern", name = "Fern", aliases = new[] { "Fern" }, kind = "person", group = "family" }
                    }
                });
            }
            return JsonOk(new
            {
                contract = 2,
                album = "G4 Album",
                albumId = "alb-g4",
                generation = 7L,
                scans = AdvertiseScans,
                recordsSenders = AdvertiseRecordsSenders,
                members = new[]
                {
                    new { id = "sky", name = "Sky", aliases = new[] { "Sky" }, kind = "person", group = "family" },
                    new { id = "fern", name = "Fern", aliases = new[] { "Fern" }, kind = "person", group = "family" }
                }
            });
        }
        if (path == "/api/uploads/status")
            return JsonOk(new { enabled = true, indexReady = true, keepsOriginals = true, maxFileBytes = 5_000_000L, maxBatch = MaxBatch, formats = new[] { "JPEG", "PNG" } });
        if (path == "/api/admin/login")
        {
            var resp = JsonOk(new { ok = true });
            resp.Headers.Add("Set-Cookie", $"{AdminCookieName}=valid-admin-cookie; Path=/; HttpOnly; SameSite=Strict");
            return resp;
        }
        if (path == "/api/admin/logout")
            return JsonOk(new { ok = true });
        if (path == "/api/admin/import/update/preview")
        {
            if (!request.Headers.TryGetValues("Origin", out var origins) || origins.FirstOrDefault() != request.RequestUri.GetLeftPart(UriPartial.Authority))
                return new HttpResponseMessage(HttpStatusCode.Forbidden);
            if (!request.Headers.TryGetValues("Cookie", out var cookies) || !cookies.Any(c => c.Contains($"{AdminCookieName}=valid-admin-cookie")))
                return new HttpResponseMessage(HttpStatusCode.Unauthorized);
            using var doc = JsonDocument.Parse(await request.Content!.ReadAsStringAsync(stop));
            var root = doc.RootElement;
            long reqRev = root.GetProperty("catalogRevision").GetInt64();
            if (reqRev != catalogRev)
                return new HttpResponseMessage(HttpStatusCode.Conflict);
            string source = root.GetProperty("source").GetString()!;
            string library = root.GetProperty("library").GetString()!;
            var token = "tok-" + Guid.NewGuid().ToString("N")[..12];
            var pending = new PendingToken(reqRev, []);
            var results = new List<object>();
            int idx = 0;
            foreach (var p in root.GetProperty("photos").EnumerateArray())
            {
                int rowIndex = ForceBadIndex ? idx + 1 : idx;
                idx++;
                string id = p.GetProperty("id").GetString()!;
                string rev = p.GetProperty("rev").GetString()!;
                string sha = p.GetProperty("sha").GetString()!;
                var wanted = p.GetProperty("members").EnumerateArray().Select(x => x.GetString()!).ToArray();
                // Real import_update.py drops hidden/purged photos from candidates(), so preview answers 'unverified'.
                if (hiddenShas.Contains(sha))
                {
                    results.Add(new { index = rowIndex, status = "unverified" });
                    continue;
                }
                if (disputedShas.Contains(sha))
                {
                    results.Add(new { index = rowIndex, status = "review" });
                    continue;
                }
                bool hasLink = links.TryGetValue((source, library, id), out var linked);
                bool hasExact = bySha.TryGetValue(sha, out var stored);
                if (!hasLink && !hasExact)
                {
                    results.Add(new { index = rowIndex, status = "unverified" });
                    continue;
                }
                if (hasLink && (!hasExact || linked.Target != stored!.Target || linked.Rev != rev))
                {
                    results.Add(new { index = rowIndex, status = "review" });
                    continue;
                }
                var missing = wanted.Where(m => !stored!.Members.Contains(m)).ToArray();
                if (missing.Length == 0 && hasLink)
                {
                    results.Add(new { index = rowIndex, status = "unchanged" });
                    continue;
                }
                string refCode = "ref-" + rowIndex + "-" + Guid.NewGuid().ToString("N")[..8];
                pending.Items.Add((refCode, stored!.Target, id, rev, source, library, missing, !hasLink));
                results.Add(new { index = rowIndex, status = "add", members = missing, link = !hasLink, @ref = refCode });
            }
            previewTokens[token] = pending;
            tokenOrder.Enqueue(token);
            while (tokenOrder.Count > 16)
                previewTokens.Remove(tokenOrder.Dequeue());
            OnAfterPreview?.Invoke();
            return JsonOk(new { token, lifetime = 1800, results });
        }
        if (path == "/api/admin/import/update/apply")
        {
            if (TransientDisconnects > 0)
            {
                TransientDisconnects--;
                throw new HttpRequestException("Simulated transient disconnect during apply");
            }
            using var doc = JsonDocument.Parse(await request.Content!.ReadAsStringAsync(stop));
            var root = doc.RootElement;
            string op = root.GetProperty("operation").GetString()!;
            if (appliedOps.TryGetValue(op, out var existing))
                return JsonOk(new { photos = existing.Photos, names = existing.Names, links = existing.Links });
            string token = root.GetProperty("token").GetString()!;
            if (!previewTokens.TryGetValue(token, out var pending) || pending.CatalogRevision != catalogRev)
                return new HttpResponseMessage(HttpStatusCode.Conflict);
            var refs = root.GetProperty("refs").EnumerateArray().Select(x => x.GetString()!).ToHashSet(StringComparer.Ordinal);
            int photos = 0, names = 0, linksAdded = 0;
            foreach (var item in pending.Items.Where(i => refs.Contains(i.Ref)))
            {
                photos++;
                var stored = bySha.Values.Single(s => s.Target == item.Target);
                foreach (var m in item.MissingMembers)
                    if (stored.Members.Add(m)) names++;
                if (item.Link)
                {
                    links[(item.Source, item.Library, item.AssetId)] = (item.Rev, item.Target);
                    linksAdded++;
                }
            }
            catalogRev++;
            appliedOps[op] = (photos, names, linksAdded);
            OnAfterApply?.Invoke();
            return JsonOk(new { photos, names, links = linksAdded });
        }
        if (path == "/api/import/known")
        {
            using var doc = JsonDocument.Parse(await request.Content!.ReadAsStringAsync(stop));
            string source = doc.RootElement.GetProperty("source").GetString()!;
            string library = doc.RootElement.GetProperty("library").GetString()!;
            var found = new List<string>();
            foreach (var p in doc.RootElement.GetProperty("photos").EnumerateArray())
            {
                string id = p.GetProperty("id").GetString()!;
                string rev = p.GetProperty("rev").GetString()!;
                if (links.TryGetValue((source, library, id), out var linked) && linked.Rev == rev)
                    found.Add(id);
            }
            return JsonOk(new { known = found });
        }
        if (path == "/api/import/batches")
        {
            OnBeforeBatchCreate?.Invoke();
            stop.ThrowIfCancellationRequested();
            string batchId = Guid.NewGuid().ToString("N");
            batches[batchId] = ([], false);
            return JsonOk(new { id = batchId }, HttpStatusCode.Created);
        }
        if (path.StartsWith("/api/uploads/batches/", StringComparison.Ordinal) && path.EndsWith("/files", StringComparison.Ordinal))
        {
            OnBeforeFileUpload?.Invoke();
            stop.ThrowIfCancellationRequested();
            string batchId = path.Split('/')[4];
            string uploadId = request.Content!.Headers.GetValues("X-Upload-Id").Single();
            byte[] bytes = await request.Content!.ReadAsByteArrayAsync(stop);
            string sha = Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
            batches[batchId].Files.Add((uploadId, sha, bytes.LongLength));
            TotalUploads++;
            UploadedImageBytes += bytes.LongLength;
            return JsonOk(new { id = uploadId }, HttpStatusCode.Accepted);
        }
        if (path.StartsWith("/api/uploads/batches/", StringComparison.Ordinal))
        {
            string batchId = path.Split('/')[4];
            var b = batches[batchId];
            return JsonOk(new { files = b.Files.Select(f => new { id = f.Id, status = "ready" }), published = b.Published });
        }
        if (path.StartsWith("/api/import/batches/", StringComparison.Ordinal) && path.EndsWith("/finish", StringComparison.Ordinal))
        {
            string batchId = path.Split('/')[4];
            var b = batches[batchId];
            using var doc = JsonDocument.Parse(await request.Content!.ReadAsStringAsync(stop));
            int added = 0;
            foreach (var p in doc.RootElement.GetProperty("photos").EnumerateArray())
            {
                string id = p.GetProperty("id").GetString()!;
                var members = p.GetProperty("members").EnumerateArray().Select(x => x.GetString()!).ToHashSet(StringComparer.Ordinal);
                var file = b.Files.Single(f => f.Id == id);
                if (!bySha.ContainsKey(file.Sha) && !hiddenShas.Contains(file.Sha))
                {
                    bySha[file.Sha] = new StoredPhoto("upload-" + id, file.Sha, members);
                    added++;
                }
            }
            batches[batchId] = (b.Files, true);
            catalogRev++;
            return JsonOk(new { added, alreadyInAlbum = b.Files.Count - added, waiting = 0, failed = 0 });
        }
        return new HttpResponseMessage(HttpStatusCode.NotFound);
    }

    private static HttpResponseMessage JsonOk(object obj, HttpStatusCode code = HttpStatusCode.OK) =>
        new(code) { Content = new StringContent(JsonSerializer.Serialize(obj), Encoding.UTF8, "application/json") };
}


sealed class ResumeSimulated : HttpMessageHandler
{
    private sealed class BatchData
    {
        public readonly Dictionary<string, string> Received = new(StringComparer.Ordinal);
        public bool Published;
    }

    private readonly Dictionary<string, BatchData> batches = new(StringComparer.Ordinal);
    private readonly Dictionary<string, string> known = new(StringComparer.Ordinal);
    public int BatchesCreated, TotalUploads, FinishCalls;
    public int AfterUploads;
    public bool RecordsSenders;
    public bool SupportsScans;
    public Member[]? OverrideMembers;
    public bool TallyStatusesOnFinish;
    public string? AlbumId;
    public long? Generation;
    public string? RejectBody;
    public string RejectError = "The server is running low on free space";
    public int InterruptedUploads;
    public int TransientDisconnects, Transient503s;
    public Action? OnHitUpload;
    public readonly List<string?> BatchSenders = [];
    public readonly List<(int? Year, string Folder)?> BatchScans = [];
    public readonly List<string?> UploadTakenAtHeaders = [];
    public readonly Dictionary<string, (int? Year, string Folder)> FinishScans = new(StringComparer.Ordinal);
    public void SeedKnown(string id, string rev) => known[id] = rev;
    public readonly HashSet<string> FinishedIds = new(StringComparer.Ordinal);
    public readonly HashSet<string> FirstBatchFinishedIds = new(StringComparer.Ordinal);
    public readonly HashSet<string> FinishedBatches = new(StringComparer.Ordinal);
    public readonly Dictionary<string, string[]> FinishedMembers = new(StringComparer.Ordinal);
    public readonly Dictionary<string, string> FileStatusOverrides = new(StringComparer.Ordinal);

    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage req, CancellationToken stop)
    {
        stop.ThrowIfCancellationRequested();
        static HttpResponseMessage Reply(object obj, int status = 200) =>
            new((HttpStatusCode)status) { Content = new StringContent(JsonSerializer.Serialize(obj), Encoding.UTF8, "application/json") };
        var path = req.RequestUri!.AbsolutePath;
        string body = req.Content == null ? "" : await req.Content.ReadAsStringAsync(stop);
        if (path.EndsWith("/files"))
        {
            if (TransientDisconnects > 0) { TransientDisconnects--; throw new HttpRequestException("simulated drop"); }
            if (Transient503s > 0) { Transient503s--; return Reply(new { error = "restarting" }, 503); }
        }
        switch (path)
        {
            case "/api/import/info":
                return Reply(new AlbumInfo(2, "Resume Demo", OverrideMembers ?? [
                    new Member("ivy", "Ivy", [], "person"),
                    new Member("kit", "Kit", [], "person"),
                    new Member("pip", "Pip", [], "pet")
                ], RecordsSenders: RecordsSenders, AlbumId: AlbumId, Generation: Generation, Scans: SupportsScans));
            case "/api/uploads/status":
                return Reply(new Limits(true, true, true, 5000, 3, ["JPEG", "PNG"]));
            case "/api/import/known":
                using (var doc = JsonDocument.Parse(body))
                {
                    var matched = new List<string>();
                    foreach (var p in doc.RootElement.GetProperty("photos").EnumerateArray())
                    {
                        string id = p.GetProperty("id").GetString()!;
                        string rev = p.GetProperty("rev").GetString()!;
                        if (known.TryGetValue(id, out var seenRev) && seenRev == rev) matched.Add(id);
                    }
                    return Reply(new { known = matched });
                }
            case "/api/import/batches":
                using (var bdoc = JsonDocument.Parse(body))
                {
                    BatchSenders.Add(bdoc.RootElement.TryGetProperty("sender", out var senderEl)
                        ? senderEl.GetString()
                        : null);
                    if (bdoc.RootElement.TryGetProperty("scans", out var scansEl))
                    {
                        var yrEl = scansEl.GetProperty("year");
                        int? yr = yrEl.ValueKind == JsonValueKind.Null ? null : yrEl.GetInt32();
                        BatchScans.Add((yr, scansEl.GetProperty("folder").GetString()!));
                    }
                    else BatchScans.Add(null);
                }
                string bid = (++BatchesCreated).ToString("x32");
                batches[bid] = new BatchData();
                return Reply(new { id = bid }, 201);
        }

        var parts = path.Split('/', StringSplitOptions.RemoveEmptyEntries);
        string batchId = parts[3];
        if (!batches.TryGetValue(batchId, out var batch)) return Reply(new { error = "Not found" }, 404);

        if (path.EndsWith("/files"))
        {
            if (InterruptedUploads > 0)
            {
                InterruptedUploads--;
                return Reply(new { error = "Upload interrupted. Please send the file again." }, 400);
            }
            if (RejectBody != null && body == RejectBody) return Reply(new { error = RejectError }, 400);
            string id = req.Content!.Headers.GetValues("X-Upload-Id").Single();
            string rev = req.Content.Headers.GetValues("X-Source-Rev").Single();
            UploadTakenAtHeaders.Add(req.Content.Headers.TryGetValues("X-Taken-At", out var takenVals)
                ? takenVals.SingleOrDefault() : null);
            batch.Received[id] = rev;
            TotalUploads++;
            if (AfterUploads > 0 && TotalUploads == AfterUploads) OnHitUpload?.Invoke();
            return Reply(new { id }, 202);
        }
        if (path.EndsWith("/finish"))
        {
            FinishCalls++;
            batch.Published = true;
            FinishedBatches.Add(batchId);
            // Match the real service: once a batch is published, every file received in that batch counts as known.
            foreach (var (recId, recRev) in batch.Received) known[recId] = recRev;
            using var doc = JsonDocument.Parse(body);
            var photoItems = doc.RootElement.GetProperty("photos").EnumerateArray().ToArray();
            foreach (var photoItem in photoItems)
            {
                string id = photoItem.GetProperty("id").GetString()!;
                string[] members = photoItem.GetProperty("members").EnumerateArray().Select(m => m.GetString()!).ToArray();
                FinishedIds.Add(id);
                FinishedMembers[id] = members;
                if (photoItem.TryGetProperty("scans", out var pScans))
                {
                    var yrEl = pScans.GetProperty("year");
                    int? yr = yrEl.ValueKind == JsonValueKind.Null ? null : yrEl.GetInt32();
                    FinishScans[id] = (yr, pScans.GetProperty("folder").GetString()!);
                }
                if (FinishCalls == 1) FirstBatchFinishedIds.Add(id);
            }
            if (TallyStatusesOnFinish)
            {
                int added = 0, already = 0, waiting = 0, failed = 0;
                foreach (var photoItem in photoItems)
                {
                    string id = photoItem.GetProperty("id").GetString()!;
                    switch (FileStatusOverrides.GetValueOrDefault(id, "ready"))
                    {
                        case "deleted" or "removed" or "duplicate" or "dismissed": already++; break;
                        case "similar" or "document": waiting++; break;
                        case "error": failed++; break;
                        default: added++; break;
                    }
                }
                return Reply(new Summary(added, already, waiting, failed));
            }
            return Reply(new Summary(photoItems.Length, 0, 0, 0));
        }
        return Reply(new
        {
            published = batch.Published,
            files = batch.Received.Keys.Select(id => new { id, status = FileStatusOverrides.GetValueOrDefault(id, "ready") })
        });
    }
}


sealed class Simulated : HttpMessageHandler
{
    public int Writes, Uploads, Batches, Polls;
    public Action? AfterFirst;
    public string AlbumName = "Demo";
    public readonly List<int> Pages = [];
    public Func<string[], object>? KnownReply;
    public bool Redirect;
    public bool DelayInfo;
    public TimeSpan FirstFileDelay;
    private readonly List<string> ids = [];
    private bool processing;

    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage req, CancellationToken stop)
    {
        stop.ThrowIfCancellationRequested();
        static HttpResponseMessage Reply(object obj, int status = 200) =>
            new((HttpStatusCode)status) { Content = new StringContent(JsonSerializer.Serialize(obj), Encoding.UTF8, "application/json") };
        if (Redirect) return Reply(new { }, 307);
        if (req.Method == HttpMethod.Post) Writes++;
        var path = req.RequestUri!.AbsolutePath;
        string body = req.Content == null ? "" : await req.Content.ReadAsStringAsync(stop);
        if (body.Contains("Sky") || body.Contains("Oak") || body.Contains("a.jpg") || body.Contains("salt"))
            throw new Exception("Local information in body");
        switch (path)
        {
            case "/api/import/info":
                if (DelayInfo) await Task.Delay(TimeSpan.FromSeconds(3), stop);
                return Reply(new AlbumInfo(2, AlbumName, [new Member("ivy", "Ivy", [], "person")]));
            case "/api/uploads/status": return Reply(new Limits(true, true, true, 500, 2, ["JPEG", "PNG"]));
            case "/api/import/known":
                using (var doc = JsonDocument.Parse(body))
                {
                    var query = doc.RootElement;
                    var photos = query.GetProperty("photos").EnumerateArray().ToArray();
                    if (req.Method != HttpMethod.Post || query.EnumerateObject().Count() != 3 ||
                        query.GetProperty("source").GetString() is not ("google-takeout" or "windows-folder") ||
                        query.GetProperty("library").GetString()!.Length != 64 ||
                        photos.Any(p => p.EnumerateObject().Count() != 2 || !p.GetProperty("rev").GetString()!.EndsWith('Z')))
                        throw new Exception("wrong preview fields");
                    Pages.Add(photos.Length);
                    var keys = photos.Select(p => p.GetProperty("id").GetString()!).ToArray();
                    if (keys.Any(key => key.Length != 64)) throw new Exception("expected opaque IDs");
                    return Reply(KnownReply?.Invoke(keys) ?? new { known = Array.Empty<string>() });
                }
            case "/api/import/batches":
                ids.Clear();
                return Reply(new { id = (++Batches).ToString("x32") }, 201);
        }
        if (path.EndsWith("/files"))
        {
            if (Uploads == 0) await Task.Delay(FirstFileDelay, stop);
            var headers = req.Content!.Headers;
            var id = headers.GetValues("X-Upload-Id").Single();
            if (!body.StartsWith("image", StringComparison.Ordinal) || ids.Contains(id) || ids.Count >= 2 ||
                headers.GetValues("X-Taken-At").Single() != "1969-12-31T16:02:00-08:00" ||
                !headers.GetValues("X-Source-Rev").Single().EndsWith('Z') ||
                !headers.GetValues("X-File-Name").Single().StartsWith(id + ".") ||
                headers.GetValues("X-Location").Single() != "0,1") throw new Exception("bad upload");
            ids.Add(id);
            processing = true;
            if (++Uploads == 1) AfterFirst?.Invoke();
            return Reply(new { id }, 202);
        }
        if (path.EndsWith("/finish"))
        {
            if (processing) throw new Exception("premature finish");
            return Reply(new Summary(ids.Count, 0, 0, 0));
        }
        Polls++;
        var state = processing ? "processing" : "ready";
        processing = false;
        return Reply(new { published = false, files = ids.Select(id => new { id, status = state }) });
    }
}
