using System.Net;
using System.Text;
using System.Text.Json;
using OurDays.Import;

// Simulated album server for background queue, status polling and in-app member creation.
sealed class BackgroundQueueSimulated : HttpMessageHandler
{
    private sealed class BatchRecord
    {
        public readonly Dictionary<string, string> Files = new(StringComparer.Ordinal);
        public bool Published;
    }

    private sealed class RunRecord
    {
        public readonly List<(string BatchId, List<(string Id, bool Recognize)> Items)> Queued = [];
        public bool Sealed;
        public int StatusPolls;
    }

    private readonly Dictionary<string, BatchRecord> batches = new(StringComparer.Ordinal);
    private readonly Dictionary<string, RunRecord> runs = new(StringComparer.Ordinal);
    private readonly Dictionary<string, string> known = new(StringComparer.Ordinal);
    private readonly Dictionary<string, string> refused = new(StringComparer.Ordinal);

    public string AlbumId { get; set; } = "alb-wave2";
    public long Generation { get; set; } = 3L;
    public int MaxBatch { get; set; } = 100;
    public string AdminCookieName { get; set; } = "album_admin";
    public bool BackgroundImport { get; set; }
    public bool ProcessingProgress { get; set; }
    public bool UnlabelledImport { get; set; }
    public bool FaceReader { get; set; }
    public bool CreateMembers { get; set; }
    public bool DropFirstQueueReplyAfterAccept { get; set; }
    public bool DropFirstSealReplyAfterServerSeal { get; set; }
    public bool SealFirstRunAfterFirstQueue { get; set; }
    public bool RejectSecondQueueWith400KeepReceiving { get; set; }
    public bool SimulateAttentionBlocked { get; set; }
    public bool SimulateProcessingAttention { get; set; }
    public string[]? AttentionFailureCodes { get; set; }
    public Action? OnAfterQueue { get; set; }

    public List<Member> Members { get; set; } =
    [
        new Member("ivy", "Ivy", ["Ivy"], "person", "family"),
        new Member("kit", "Kit", ["Kit"], "person", "family"),
        new Member("pip", "Pip", ["Pip"], "pet", "pets")
    ];

    public readonly Dictionary<string, string> SettledFileStatuses = new(StringComparer.Ordinal);
    public readonly HashSet<string> PermanentlyUnusableIds = new(StringComparer.Ordinal);
    public readonly HashSet<string> RunTokensSeen = new(StringComparer.Ordinal);
    public readonly List<int> SealCountsSeen = [];
    public readonly List<string> AdminActions = [];
    public int BatchesCreated, TotalUploads, FinishCalls, QueueCalls, BatchLookupCalls, RecognizePhotosSeen, NamedPhotosSeen;
    private bool adminSignedIn;

    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage req, CancellationToken stop)
    {
        stop.ThrowIfCancellationRequested();
        static HttpResponseMessage Reply(object obj, HttpStatusCode code = HttpStatusCode.OK) =>
            new(code) { Content = new StringContent(JsonSerializer.Serialize(obj), Encoding.UTF8, "application/json") };

        string path = req.RequestUri!.AbsolutePath;
        string body = req.Content == null ? "" : await req.Content.ReadAsStringAsync(stop);
        bool isHttps = req.RequestUri.Scheme == "https";

        if (path == "/api/import/info")
        {
            return Reply(new AlbumInfo(
                2,
                "Paper Coast",
                [.. Members],
                RecordsSenders: true,
                AlbumId: AlbumId,
                Generation: Generation,
                Scans: true,
                Update: isHttps ? 1 : null,
                UpdateModes: isHttps ? ["names", "exact"] : null,
                CatalogRevision: isHttps ? 12L : null,
                PageSize: isHttps ? 2000 : null,
                BackgroundImport: BackgroundImport,
                ProcessingProgress: ProcessingProgress,
                UnlabelledImport: UnlabelledImport,
                FaceReader: FaceReader,
                CreateMembers: isHttps && CreateMembers));
        }

        if (path == "/api/uploads/status")
            return Reply(new Limits(true, true, true, 5_000_000, MaxBatch, ["JPEG", "PNG", "HEIC", "HEIF", "WebP"]));

        if (path == "/api/admin/login")
        {
            AdminActions.Add(path);
            using var doc = JsonDocument.Parse(body);
            string pw = doc.RootElement.GetProperty("password").GetString() ?? "";
            if (pw != "fixture-only-pass")
                return Reply(new { error = "Sign-in failed" }, HttpStatusCode.Unauthorized);
            adminSignedIn = true;
            var resp = Reply(new { ok = true });
            resp.Headers.Add("Set-Cookie", "album_admin=wave2-session-token; Path=/api/admin/; HttpOnly; SameSite=Strict");
            return resp;
        }

        if (path == "/api/admin/logout")
        {
            AdminActions.Add(path);
            adminSignedIn = false;
            return Reply(new { ok = true });
        }

        if (path == "/api/admin/import/members")
        {
            AdminActions.Add(path);
            if (!isHttps || !req.Headers.TryGetValues("Origin", out var origins)
                || origins.SingleOrDefault() != req.RequestUri.GetLeftPart(UriPartial.Authority))
                return Reply(new { error = "Invalid request origin" }, HttpStatusCode.Forbidden);
            if (!adminSignedIn || !req.Headers.TryGetValues("Cookie", out var cookies)
                || !cookies.Any(c => c.Contains("album_admin=wave2-session-token", StringComparison.Ordinal)))
                return Reply(new { error = "Sign-in needed" }, HttpStatusCode.Unauthorized);

            // Reject any raw private identifiers or passwords leaking in the body.
            foreach (string forbidden in new[] { "private-lib-scope", "private-card", "fixture-only-pass" })
            {
                if (body.Contains(forbidden, StringComparison.Ordinal))
                    throw new Exception($"Private value '{forbidden}' leaked into /api/admin/import/members");
            }

            using var doc = JsonDocument.Parse(body);
            var root = doc.RootElement;
            var topKeys = root.EnumerateObject().Select(p => p.Name).ToHashSet(StringComparer.Ordinal);
            if (!topKeys.SetEquals(["albumId", "generation", "members"]))
                return Reply(new { error = "Invalid request" }, HttpStatusCode.BadRequest);
            if (root.GetProperty("albumId").GetString() != AlbumId || root.GetProperty("generation").GetInt64() != Generation)
                return Reply(new { refresh = true }, HttpStatusCode.Conflict);

            var returned = new List<Member>();
            foreach (var item in root.GetProperty("members").EnumerateArray())
            {
                var itemKeys = item.EnumerateObject().Select(p => p.Name).ToHashSet(StringComparer.Ordinal);
                if (!itemKeys.SetEquals(["sourceKey", "name", "kind", "group"]))
                    return Reply(new { error = "Invalid member item keys" }, HttpStatusCode.BadRequest);
                string sourceKey = item.GetProperty("sourceKey").GetString()!;
                if (!System.Text.RegularExpressions.Regex.IsMatch(sourceKey, @"\A[a-f0-9]{64}\z"))
                    return Reply(new { error = "Invalid sourceKey" }, HttpStatusCode.BadRequest);
                string name = item.GetProperty("name").GetString()!;
                string kind = item.GetProperty("kind").GetString()!;
                string group = item.GetProperty("group").GetString()!;
                string id = "member-" + Library.Digest(AlbumId + ":" + sourceKey)[..24].ToLowerInvariant();
                var existing = Members.FirstOrDefault(m => m.Id == id);
                if (existing == null)
                {
                    existing = new Member(id, name, [name], kind, group);
                    Members.Add(existing);
                }
                returned.Add(existing);
            }
            return Reply(new { members = returned });
        }

        if (path == "/api/import/known")
        {
            using var doc = JsonDocument.Parse(body);
            var matched = new List<string>();
            var olderMatched = new List<string>();
            var refusedMatched = new List<object>();
            foreach (var p in doc.RootElement.GetProperty("photos").EnumerateArray())
            {
                string id = p.GetProperty("id").GetString()!;
                string rev = p.GetProperty("rev").GetString()!;
                if (known.TryGetValue(id, out var seenRev) && seenRev == rev)
                    matched.Add(id);
                else if (refused.TryGetValue(id, out var refRev) && refRev == rev)
                    refusedMatched.Add(new { id, reason = "format" });
                else if (seenRev != null)
                    olderMatched.Add(id);
            }
            return refusedMatched.Count + olderMatched.Count > 0
                ? Reply(new { known = matched, older = olderMatched, refused = refusedMatched })
                : Reply(new { known = matched });
        }

        if (path == "/api/import/batches")
        {
            string bid = (++BatchesCreated).ToString("x32");
            batches[bid] = new BatchRecord();
            return Reply(new { id = bid }, HttpStatusCode.Created);
        }

        if (path == "/api/import/runs/status")
        {
            if (!BackgroundImport) return Reply(new { error = "Not found" }, HttpStatusCode.NotFound);
            using var doc = JsonDocument.Parse(body);
            var root = doc.RootElement;
            var keys = root.EnumerateObject().Select(p => p.Name).ToHashSet(StringComparer.Ordinal);
            string run = root.GetProperty("run").GetString()!;
            if (!System.Text.RegularExpressions.Regex.IsMatch(run, @"\A[a-f0-9]{32}\z"))
                return Reply(new { error = "Invalid run token" }, HttpStatusCode.BadRequest);

            if (keys.Contains("batch"))
            {
                if (!keys.SetEquals(["run", "batch"]))
                    return Reply(new { error = "Invalid lookup keys" }, HttpStatusCode.BadRequest);
                BatchLookupCalls++;
                string bid = root.GetProperty("batch").GetString()!;
                int accepted = runs.TryGetValue(run, out var rr)
                    ? rr.Queued.FirstOrDefault(q => q.BatchId == bid).Items?.Count ?? 0
                    : 0;
                return Reply(new { accepted });
            }

            if (keys.Except(["run", "seal", "includeProcessing"]).Any())
                return Reply(new { error = "Unexpected status keys" }, HttpStatusCode.BadRequest);
            if (!runs.TryGetValue(run, out var record))
                return Reply(new { error = "Batch not found" }, HttpStatusCode.NotFound);

            int total = record.Queued.Sum(q => q.Items.Count);
            if (root.TryGetProperty("seal", out var sealEl))
            {
                if (sealEl.ValueKind != JsonValueKind.Number || !sealEl.TryGetInt32(out int sealCount) || sealCount != total)
                    return Reply(new { error = "Invalid photo list" }, HttpStatusCode.BadRequest);
                record.Sealed = true;
                SealCountsSeen.Add(sealCount);
                if (DropFirstSealReplyAfterServerSeal)
                {
                    DropFirstSealReplyAfterServerSeal = false;
                    throw new HttpRequestException("Simulated crash after server sealed run before local Sealed=true save");
                }
            }
            bool includeProc = root.TryGetProperty("includeProcessing", out var ipEl) && ipEl.ValueKind == JsonValueKind.True;
            record.StatusPolls++;

            if (SimulateAttentionBlocked)
            {
                return Reply(new
                {
                    state = "attention",
                    total,
                    @checked = total,
                    added = 0,
                    alreadyInAlbum = 0,
                    waiting = 0,
                    failed = 0,
                    blocked = total,
                    failureCodes = AttentionFailureCodes
                });
            }

            if (!record.Sealed)
            {
                return Reply(new
                {
                    state = "receiving",
                    total,
                    @checked = 0,
                    added = 0,
                    alreadyInAlbum = 0,
                    waiting = 0,
                    failed = 0,
                    blocked = 0
                });
            }

            if (record.StatusPolls == 1)
            {
                int partialChecked = Math.Max(0, total - 1);
                return Reply(new
                {
                    state = "processing",
                    total,
                    @checked = partialChecked,
                    added = 0,
                    alreadyInAlbum = 0,
                    waiting = 0,
                    failed = 0,
                    blocked = 0,
                    secondsRemaining = 60
                });
            }

            var (added, already, waiting, failed) = TallyRun(record);
            FinalizeRunKnown(record);
            if (!includeProc)
            {
                return Reply(new
                {
                    state = "complete",
                    total,
                    @checked = total,
                    added,
                    alreadyInAlbum = already,
                    waiting,
                    failed,
                    blocked = 0
                });
            }

            bool procAttention = SimulateProcessingAttention;
            bool procDone = !procAttention && record.StatusPolls >= 3;
            var stages = new object[]
            {
                new { module = "documents", done = total, total, active = false, failed = false },
                new { module = "nudity", done = total, total, active = false, failed = false },
                new { module = "faces", done = procDone ? total : 0, total, active = !procDone && !procAttention, failed = procAttention },
                new { module = "series", done = procDone ? total : 0, total, active = false, failed = false },
                new { module = "covers", done = procDone ? total : 0, total, active = false, failed = false }
            };
            return Reply(new
            {
                state = "complete",
                total,
                @checked = total,
                added,
                alreadyInAlbum = already,
                waiting,
                failed,
                blocked = 0,
                processing = new
                {
                    state = procAttention ? "attention" : procDone ? "complete" : "processing",
                    stages,
                    secondsRemaining = (procDone || procAttention) ? (int?)null : 42
                }
            });
        }

        string[] segs = path.Split('/', StringSplitOptions.RemoveEmptyEntries);
        string batchKey = segs[3];
        if (!batches.TryGetValue(batchKey, out var batchRec))
            return Reply(new { error = "Batch not found" }, HttpStatusCode.NotFound);

        if (path.EndsWith("/files", StringComparison.Ordinal))
        {
            string uid = req.Content!.Headers.GetValues("X-Upload-Id").Single();
            string rev = req.Content.Headers.GetValues("X-Source-Rev").Single();
            batchRec.Files[uid] = rev;
            TotalUploads++;
            return Reply(new { id = uid }, HttpStatusCode.Accepted);
        }

        if (path.EndsWith("/queue", StringComparison.Ordinal))
        {
            if (!BackgroundImport) return Reply(new { error = "Not found" }, HttpStatusCode.NotFound);
            using var doc = JsonDocument.Parse(body);
            var root = doc.RootElement;
            if (!root.EnumerateObject().Select(p => p.Name).ToHashSet(StringComparer.Ordinal).SetEquals(["run", "photos"]))
                return Reply(new { error = "Invalid photo list" }, HttpStatusCode.BadRequest);
            string run = root.GetProperty("run").GetString()!;
            if (!System.Text.RegularExpressions.Regex.IsMatch(run, @"\A[a-f0-9]{32}\z"))
                return Reply(new { error = "Invalid request" }, HttpStatusCode.BadRequest);

            var items = ParseAndValidateChoices(root.GetProperty("photos"), batchRec);
            if (runs.TryGetValue(run, out var existingRun))
            {
                if (existingRun.Queued.Any(q => q.BatchId == batchKey))
                    return Reply(new { accepted = items.Count }, HttpStatusCode.Accepted);
                if (existingRun.Sealed || (RejectSecondQueueWith400KeepReceiving && QueueCalls >= 1))
                    return Reply(new { error = "Invalid request" }, HttpStatusCode.BadRequest);
            }
            QueueCalls++;
            RunTokensSeen.Add(run);
            if (!runs.TryGetValue(run, out var rr))
                runs[run] = rr = new RunRecord();
            rr.Queued.Add((batchKey, items));
            if (SealFirstRunAfterFirstQueue && QueueCalls == 1)
                rr.Sealed = true;

            if (DropFirstQueueReplyAfterAccept)
            {
                DropFirstQueueReplyAfterAccept = false;
                throw new OperationCanceledException("Simulated lost /queue response after server accepted handoff");
            }
            OnAfterQueue?.Invoke();
            return Reply(new { accepted = items.Count }, HttpStatusCode.Accepted);
        }

        if (path.EndsWith("/finish", StringComparison.Ordinal))
        {
            FinishCalls++;
            using var doc = JsonDocument.Parse(body);
            var items = ParseAndValidateChoices(doc.RootElement.GetProperty("photos"), batchRec);
            batchRec.Published = true;
            foreach (var (fid, frev) in batchRec.Files)
            {
                if (SettledFileStatuses.GetValueOrDefault(fid, "published") != "error")
                    known[fid] = frev;
                else if (PermanentlyUnusableIds.Contains(fid))
                    refused[fid] = frev;
            }
            int added = 0, already = 0, waiting = 0, failed = 0;
            foreach (var (fid, recognize) in items)
            {
                string st = SettledFileStatuses.GetValueOrDefault(fid, recognize ? "ready" : "published");
                if (st == "error") failed++;
                else if (st is "deleted" or "removed" or "duplicate" or "dismissed") already++;
                else if (recognize || st is "similar" or "document") waiting++;
                else added++;
            }
            return Reply(new Summary(added, already, waiting, failed));
        }

        return Reply(new
        {
            published = batchRec.Published,
            files = batchRec.Files.Keys.Select(fid => new
            {
                id = fid,
                status = SettledFileStatuses.GetValueOrDefault(fid, RecognizeIds.Contains(fid) ? "ready" : "published")
            }).ToArray()
        });
    }

    private readonly HashSet<string> RecognizeIds = new(StringComparer.Ordinal);

    private List<(string Id, bool Recognize)> ParseAndValidateChoices(JsonElement photosEl, BatchRecord batchRec)
    {
        var list = new List<(string Id, bool Recognize)>();
        var validMemberIds = Members.Select(m => m.Id).ToHashSet(StringComparer.Ordinal);
        foreach (var item in photosEl.EnumerateArray())
        {
            var allowedKeys = item.EnumerateObject().Select(p => p.Name).ToHashSet(StringComparer.Ordinal);
            if (allowedKeys.Except(["id", "members", "pet", "petFound", "scans", "recognize"]).Any())
                throw new Exception("Unexpected key in finish/queue photo item");
            string id = item.GetProperty("id").GetString()!;
            var members = item.GetProperty("members").EnumerateArray().Select(m => m.GetString()!).ToArray();
            bool pet = item.GetProperty("pet").GetBoolean();
            bool recognize = item.TryGetProperty("recognize", out var rEl) && rEl.GetBoolean();
            if (recognize)
            {
                if (!UnlabelledImport || members.Length != 0 || pet)
                    throw new Exception("Invalid recognize:true item");
                RecognizePhotosSeen++;
                RecognizeIds.Add(id);
            }
            else
            {
                if (members.Length == 0 || members.Any(m => !validMemberIds.Contains(m)))
                    throw new Exception("Invalid member assignment in finish/queue photo item");
                NamedPhotosSeen++;
            }
            if (!batchRec.Files.ContainsKey(id))
                throw new Exception("Photo ID was not uploaded to this batch");
            list.Add((id, recognize));
        }
        return list;
    }

    private (int Added, int Already, int Waiting, int Failed) TallyRun(RunRecord record)
    {
        int added = 0, already = 0, waiting = 0, failed = 0;
        foreach (var (_, items) in record.Queued)
        {
            foreach (var (fid, recognize) in items)
            {
                string st = SettledFileStatuses.GetValueOrDefault(fid, recognize ? "ready" : "published");
                if (st == "error") failed++;
                else if (st is "deleted" or "removed" or "duplicate" or "dismissed") already++;
                else if (recognize || st is "similar" or "document") waiting++;
                else added++;
            }
        }
        return (added, already, waiting, failed);
    }

    private void FinalizeRunKnown(RunRecord record)
    {
        foreach (var (bid, _) in record.Queued)
        {
            var b = batches[bid];
            b.Published = true;
            foreach (var (fid, frev) in b.Files)
            {
                if (SettledFileStatuses.GetValueOrDefault(fid, "published") != "error")
                    known[fid] = frev;
                else if (PermanentlyUnusableIds.Contains(fid))
                    refused[fid] = frev;
            }
        }
    }
}

