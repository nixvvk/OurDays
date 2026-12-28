using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using OurDays.Import;
using static CheckHelpers;

/// Unit tests for /api/import/look (LookList, SavedSearchMemory, AlbumClient.FindableAsync/LookAtAsync, FamilyLookRunner):
/// - Shared Fixtures/FamilyLook.json size contract
/// - Rule 1: Unticked photos are never sent as small copies again (including across reload & album restore)
/// - Rule 2: Default ON on later imports, OFF on first import, stays as the person left it
/// - Rule 3: No search without a code, and none while the album is still learning
/// - Rule 4: Unresponsive album ends after 3 tries with a sentence and keeps all answers so far
/// - Binary JSON-line + raw JPEG framing, LookScope invalidation, busy/reader/limit/stop handling
static class FamilyLookChecks
{
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    private const string AlbumId = "0123456789abcdef0123456789abcdef";
    private const string ConnId = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
    private const string Code = "234567890123";
    private static readonly Uri BaseAddress = new("http://127.0.0.1:8777/");

    private static readonly Limits DefaultLimits = new(true, true, true, 40_000_000, 100, ["jpeg", "png"]);
    private static readonly Member[] DefaultMembers =
    [
        new("anna", "Anna", [], "person", "family"),
        new("leo", "Leo", [], "person", "family"),
        new("ben", "Ben", [], "person", "family"),
        new("milo", "Milo", [], "pet", "pets")
    ];

    private sealed class PlainStub(Func<HttpRequestMessage, HttpResponseMessage> answer) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken) =>
            Task.FromResult(answer(request));
    }

    private static HttpResponseMessage JsonHttp(object payload, HttpStatusCode status = HttpStatusCode.OK) =>
        new(status) { Content = new StringContent(JsonSerializer.Serialize(payload, Json), Encoding.UTF8, "application/json") };

    private static WireReply JsonWire(object payload, HttpStatusCode status = HttpStatusCode.OK) =>
        new(JsonSerializer.SerializeToUtf8Bytes(payload, Json), status, null);

    private static AlbumInfo MakeInfo(long generation = 2) =>
        new(2, "Willow family", DefaultMembers, AlbumId: AlbumId, Generation: generation,
            UnlabelledImport: true, MinimumMembers: true, People: 1);

    private static Destination MakeDestination(long generation = 2) =>
        new(BaseAddress, MakeInfo(generation), DefaultLimits);

    private static Photo MakeUnnamedPhoto(string root, string rel, int day = 10, string? content = null)
    {
        string path = Path.Combine(root, rel);
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        byte[] bytes = Encoding.UTF8.GetBytes(content ?? $"photo:{rel}");
        File.WriteAllBytes(path, bytes);
        return new Photo(path, rel, bytes.Length, new DateTime(2025, 6, day, 12, 0, 0, DateTimeKind.Utc),
            new Metadata(Match.Matched, [], new DateTime(2025, 6, day, 12, 0, 0, DateTimeKind.Utc), null, false, false, false));
    }

    private static Photo MakeNamedPhoto(string root, string rel, params string[] people)
    {
        string path = Path.Combine(root, rel);
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        byte[] bytes = Encoding.UTF8.GetBytes($"named:{rel}");
        File.WriteAllBytes(path, bytes);
        return new Photo(path, rel, bytes.Length, new DateTime(2025, 6, 12, 12, 0, 0, DateTimeKind.Utc),
            new Metadata(Match.Matched, people, new DateTime(2025, 6, 12, 12, 0, 0, DateTimeKind.Utc), null, false, false, false));
    }

    private static async Task<(AlbumClient Client, Destination Dest)> ConnectCodedClientAsync(
        Func<HttpRequestMessage, CancellationToken, Task<WireReply>> onLook,
        long generation = 2)
    {
        var info = MakeInfo(generation);
        var keys = new MemoryAlbumKeys();
        byte[] secret = ConnectCode.Secret(Code, AlbumId, "");

        Func<CertTrust, AlbumWire> wire = _ => async (req, ct) =>
        {
            string path = req.RequestUri!.AbsolutePath;
            if (path == "/api/import/info")
                return JsonWire(info);
            if (path == "/api/uploads/status")
                return JsonWire(DefaultLimits);
            if (path == "/api/import/connect")
            {
                string raw = await req.Content!.ReadAsStringAsync(ct);
                using var doc = JsonDocument.Parse(raw);
                string hash = doc.RootElement.GetProperty("keyHash").GetString()!;
                string proof = ConnectCode.Hex(HMACSHA256.HashData(secret, Encoding.UTF8.GetBytes($"album\n{hash}\n{ConnId}\nanna")));
                return JsonWire(new { connection = ConnId, member = "anna", proof }, HttpStatusCode.Created);
            }
            Check(req.Headers.Authorization?.Scheme == "Bearer" && !string.IsNullOrEmpty(req.Headers.Authorization.Parameter),
                $"{path} must carry Bearer computer key");
            return await onLook(req, ct);
        };

        using var plain = new AlbumClient(new PlainStub(req =>
            req.RequestUri!.AbsolutePath == "/api/import/info" ? JsonHttp(info) : JsonHttp(DefaultLimits)));
        var (connected, _) = await plain.ConnectWithCode(BaseAddress.AbsoluteUri, Code, "TestPC", keys, default, wire);
        return (connected, MakeDestination(generation));
    }

    private static (JsonDocument Head, byte[][] Jpegs) ParseBinaryLookPayload(HttpRequestMessage req)
    {
        Check(req.Content?.Headers.ContentType?.MediaType == "application/octet-stream",
            $"Expected application/octet-stream, got {req.Content?.Headers.ContentType?.MediaType}");
        byte[] raw = req.Content!.ReadAsByteArrayAsync().GetAwaiter().GetResult();
        int nl = Array.IndexOf(raw, (byte)'\n');
        Check(nl > 0, "Binary /api/import/look payload must contain JSON head followed by newline");
        var head = JsonDocument.Parse(raw.AsMemory(0, nl));
        var pics = head.RootElement.GetProperty("pictures");
        int offset = nl + 1;
        var jpegs = new byte[pics.GetArrayLength()][];
        for (int i = 0; i < jpegs.Length; i++)
        {
            int len = pics[i].GetProperty("bytes").GetInt32();
            Check(offset + len <= raw.Length, "Truncated JPEG bytes in /api/import/look body");
            jpegs[i] = raw.AsSpan(offset, len).ToArray();
            offset += len;
        }
        Check(offset == raw.Length, $"Trailing bytes after JPEG payload: {raw.Length - offset}");
        return (head, jpegs);
    }

    internal static async Task Run(string parentRoot)
    {
        string dir = Path.Combine(parentRoot, "family-look");
        Directory.CreateDirectory(dir);

        CheckFixtureSizes();
        CheckSearchMemoryDefaultsAndPersistence(dir);
        CheckLookScopeAndCache(dir);
        await CheckNoSearchWithoutCodeAndWhileLearningAsync(dir);
        await CheckUntickedNeverSentAgainAsync(dir);
        CheckRetickedPhotoStaysTicked(dir);
        await CheckLaterUnreadableAndHeicHintAsync(dir);
        CheckAlreadySentSkipped(dir);
        await CheckSilentAlbumEndsAfterThreeTriesKeepingAnswersAsync(dir);
        await CheckBinaryFramingBusyReaderLimitAndStopAsync(dir);

        Console.WriteLine("Windows /api/import/look checks (unticked/reticked, toggle memory, code & learning guards, Later+HEIC, alreadySent, 3-try silent end, framing, cache) passed.");
    }

    private static void CheckFixtureSizes()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        string? fixturePath = null;
        while (dir != null)
        {
            string candidate = Path.Combine(dir.FullName, "Fixtures", "FamilyLook.json");
            if (File.Exists(candidate)) { fixturePath = candidate; break; }
            dir = dir.Parent;
        }
        Check(fixturePath != null, "Fixtures/FamilyLook.json not found");
        using var doc = JsonDocument.Parse(File.ReadAllBytes(fixturePath!));
        var sizes = doc.RootElement.GetProperty("sizes");
        Check(sizes.GetProperty("longSide").GetInt32() == AlbumClient.LookLongSide, "LookLongSide must match fixture");
        Check(sizes.GetProperty("bytes").GetInt32() == AlbumClient.LookMaxBytes, "LookMaxBytes must match fixture");
        Check(sizes.GetProperty("pictures").GetInt32() == AlbumClient.LookMaxCopies, "LookMaxCopies must match fixture");
    }

    private static void CheckSearchMemoryDefaultsAndPersistence(string dir)
    {
        string photosDir = Path.Combine(dir, "mem-photos");
        var lib = new Library(photosDir, true, [MakeNamedPhoto(photosDir, "a.jpg", "Anna")], 0);
        var dest = MakeDestination();
        var sel = new Selection(lib, dest);
        var store = new StateStore(Path.Combine(dir, "mem-state"));

        // First import (no history, no explicit toggle) -> OFF by default.
        Check(!SavedSearchMemory.EffectiveOn(null), "First import with null state defaults search OFF");
        var firstState = sel.ExportState(null);
        Check(!firstState.HasImportedHistory && !SavedSearchMemory.EffectiveOn(firstState),
            "First import without imported history defaults search OFF");

        // Later import (has imported history, no explicit toggle) -> ON by default!
        var withHistory = firstState with
        {
            Receipts = new Dictionary<string, SavedReceipt>(StringComparer.Ordinal)
            {
                ["earlier-photo"] = new("2025-05-01T12:00:00Z", "added")
            }
        };
        store.Save(withHistory);
        var loadedLater = store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation);
        Check(loadedLater?.HasImportedHistory == true && SavedSearchMemory.EffectiveOn(loadedLater),
            "Later import with history must default family search ON");

        // User turns it OFF -> stays OFF on subsequent imports!
        var turnedOff = loadedLater! with { Search = SavedSearchMemory.WithToggle(loadedLater.Search, on: false) };
        store.Save(turnedOff);
        var afterOff = store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation);
        Check(afterOff?.Search?.On == false && !SavedSearchMemory.EffectiveOn(afterOff),
            "Search must stay OFF when the person turned it off");

        // ExportState preserves Search.On == false and merges Unticked cleanly.
        var afterExport = sel.ExportState(afterOff);
        Check(afterExport.Search?.On == false && !SavedSearchMemory.EffectiveOn(afterExport),
            "ExportState must preserve saved search toggle");

        // User turns it back ON -> stays ON, and existing Unticked stays intact!
        var withUnticked = afterExport with { Search = SavedSearchMemory.WithUnticked(afterExport.Search, ["skip.jpg"]) };
        var turnedOn = withUnticked with { Search = SavedSearchMemory.WithToggle(withUnticked.Search, on: true) };
        store.Save(turnedOn);
        var afterOn = store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation);
        Check(SavedSearchMemory.EffectiveOn(afterOn) && SavedSearchMemory.UntickedSet(afterOn).Contains("skip.jpg"),
            "Turning search back ON must persist ON and preserve Unticked exclusions");
    }

    private static void CheckLookScopeAndCache(string dir)
    {
        var people = new LookFor(["anna", "leo"], ["ben"], 1);
        var s1 = new LookScope(AlbumId, people, ["anna"], rule: 1);
        var s2MoreKnown = new LookScope(AlbumId, people, ["anna", "leo"], rule: 1);
        var s3KeepOutKnown = new LookScope(AlbumId, people, ["anna", "ben"], rule: 1);
        var s4NewRule = new LookScope(AlbumId, people, ["anna"], rule: 2);

        // Newly learned wanted person keeps Family, invalidates No and Unsure.
        Check(s2MoreKnown.Keeps(LookAnswer.Family, s1), "Newly learned wanted member keeps Family");
        Check(!s2MoreKnown.Keeps(LookAnswer.No, s1), "Newly learned wanted member invalidates No");
        Check(!s2MoreKnown.Keeps(LookAnswer.Unsure, s1), "Newly learned wanted member invalidates Unsure");

        // Newly learned KeepOut member invalidates Family too!
        Check(!s3KeepOutKnown.Keeps(LookAnswer.Family, s1), "Newly learned KeepOut member must invalidate Family");

        // Changed rule invalidates Unsure only.
        Check(!s4NewRule.Keeps(LookAnswer.Unsure, s1), "Changed rule invalidates Unsure");
        Check(s4NewRule.Keeps(LookAnswer.Family, s1), "Changed rule keeps Family");
        Check(s4NewRule.Keeps(LookAnswer.No, s1), "Changed rule keeps No");

        // Append-only JSONL cache + damaged line compaction + Failed retry count.
        string cachePath = Path.Combine(dir, "cache.looks.jsonl");
        var list = new LookList(cachePath);
        var answers = list.Load();
        list.Add([("p1.jpg", "rev1", LookAnswer.Family), ("p2.jpg", "rev1", LookAnswer.Failed)], s1, answers);
        File.AppendAllText(cachePath, "{damaged-json-line\n");

        var reloaded = list.Load();
        Check(reloaded.Answer("p1.jpg", "rev1", s1) == LookAnswer.Family, "Cached Family survived reload");
        Check(reloaded.Answer("p1.jpg", "rev2", s1) == null, "Changed photo revision invalidates cached answer");
        Check(reloaded.Answer("p2.jpg", "rev1", s1) == null && reloaded.Tries("p2.jpg", "rev1") == 1,
            "First Failed answer retries once alone");
        list.Add([("p2.jpg", "rev1", LookAnswer.Failed)], s1, reloaded);
        Check(reloaded.Answer("p2.jpg", "rev1", s1) == LookAnswer.Failed && reloaded.Tries("p2.jpg", "rev1") == 2,
            "Second Failed answer stops retrying");
        Check(!File.ReadAllText(cachePath).Contains("damaged-json-line"), "Damaged cache line was compacted away");
    }

    private static async Task CheckNoSearchWithoutCodeAndWhileLearningAsync(string dir)
    {
        string photosDir = Path.Combine(dir, "guard-photos");
        var p1 = MakeUnnamedPhoto(photosDir, "u1.jpg");
        var dest = MakeDestination();
        var people = new LookFor(["anna", "leo"], [], 1);
        var list = new LookList(Path.Combine(dir, "guard.looks.jsonl"));

        // 1) No code -> Create returns null, FindableAsync & LookAtAsync NEVER touch network.
        int plainCalls = 0;
        using var uncoded = new AlbumClient(new PlainStub(_ => { plainCalls++; return JsonHttp(new { }); }));
        Check(FamilyLookRunner.Create(uncoded, dest, people, list, (_, _) => Task.FromResult(LookPicture.Nobody)) == null,
            "FamilyLookRunner.Create must return null without a connected code");
        var emptyFindable = await uncoded.FindableAsync(dest.Address);
        Check(emptyFindable.Members.Length == 0 && plainCalls == 0,
            "FindableAsync must not call network without a code");
        await Refused(() => uncoded.LookAtAsync(dest.Address, [new LookCopy([1, 2, 3], null, false)], people, 2),
            "LookAtAsync must refuse without a code");
        Check(plainCalls == 0, "Uncoded client must make zero network calls for /api/import/look");

        // 2) Connected with a code, album still learning (members: [] or only non-wanted "ben") -> 0 POSTs, LookEnd.Learning.
        int postCalls = 0;
        var (codedLearning, codedDest) = await ConnectCodedClientAsync((req, _) =>
        {
            if (req.Method == HttpMethod.Get && req.RequestUri!.AbsolutePath == "/api/import/look")
                return Task.FromResult(JsonWire(new { members = new[] { "ben" }, left = 500, rule = 1 }));
            postCalls++;
            return Task.FromResult(JsonWire(new { answers = new[] { "family" }, left = 499 }));
        });
        using (codedLearning)
        {
            int copyReads = 0;
            var runner = FamilyLookRunner.Create(codedLearning, codedDest, people, list, (_, _) =>
            {
                copyReads++;
                return Task.FromResult(LookPicture.Copy([0xFF, 0xD8, 0xFF, 0xD9], false));
            })!;
            runner.Delay = (_, _) => Task.CompletedTask;
            var result = await runner.RunAsync([p1], new HashSet<string>());
            Check(result.End == LookEnd.Learning && postCalls == 0 && copyReads == 0,
                "Album that has not learned any wanted member must end as Learning with 0 copies read or sent");
            Check(FamilyLookRunner.EndSentence(LookEnd.Learning, null, uk: false).Contains("more photos with names"),
                "Learning EN sentence must explain album needs more named photos");
            Check(FamilyLookRunner.EndSentence(LookEnd.Learning, null, uk: true).Contains("більше фото з іменами"),
                "Learning UK sentence must explain album needs more named photos");
        }
    }

    private static async Task CheckUntickedNeverSentAgainAsync(string dir)
    {
        string photosDir = Path.Combine(dir, "untick-photos");
        var u1 = MakeUnnamedPhoto(photosDir, "u1.jpg", day: 10);
        var u2 = MakeUnnamedPhoto(photosDir, "u2.jpg", day: 11);
        var u3 = MakeUnnamedPhoto(photosDir, "u3.jpg", day: 12);
        var named = MakeNamedPhoto(photosDir, "named.jpg", "Anna");

        var dest = MakeDestination(generation: 2);
        var lib = new Library(photosDir, true, [u1, u2, u3, named], 0);
        var sel = new Selection(lib, dest);
        sel.Rules["Anna"].Include = DefaultMembers[0];
        sel.SetIncludeUnlabelled(true);
        sel.ApplyRules();

        // User unticks u1.jpg!
        sel.Remove(u1);
        var store = new StateStore(Path.Combine(dir, "untick-state"));
        store.Save(sel.ExportState(null));

        // Even after an album backup restore (generation 2 -> 3), Unticked must NEVER be forgotten!
        var afterRestore = store.Load(dest.Address, dest.Info.AlbumId, generation: 3);
        Check(afterRestore != null && SavedSearchMemory.UntickedSet(afterRestore).Contains("u1.jpg"),
            "Unticked photo must persist across reload and album restore");

        var restoredSel = new Selection(lib, MakeDestination(generation: 3));
        restoredSel.RestoreFrom(afterRestore!);
        Check(restoredSel.UntickedRelatives.Contains("u1.jpg"), "RestoreFrom must keep unticked photo excluded");

        var unticked = SavedSearchMemory.UntickedSet(afterRestore);
        var eligible = FamilyLookRunner.EligibleUnnamedPhotos(restoredSel, unticked);
        Check(eligible.Length == 2 && eligible.All(p => p.Relative != "u1.jpg" && p.Relative != "named.jpg"),
            $"Eligible unnamed photos must exclude unticked u1.jpg and named.jpg, got {eligible.Length}");

        // Defense-in-depth: even if u1 is passed directly into RunAsync, readCopy and POST never see u1!
        var readPhotos = new List<string>();
        var (coded, codedDest) = await ConnectCodedClientAsync((req, _) =>
        {
            if (req.Method == HttpMethod.Get)
                return Task.FromResult(JsonWire(new { members = new[] { "anna" }, left = 100, rule = 1 }));
            var (head, jpegs) = ParseBinaryLookPayload(req);
            using (head)
            {
                Check(jpegs.Length == 2, $"Expected only 2 non-unticked photos sent, got {jpegs.Length}");
                foreach (var jpeg in jpegs)
                    Check(!Encoding.UTF8.GetString(jpeg).Contains("u1.jpg"), "Unticked u1.jpg copy must NEVER be sent");
            }
            return Task.FromResult(JsonWire(new { answers = new[] { "family", "no" }, left = 98 }));
        }, generation: 3);
        using (coded)
        {
            var lookFor = LookFor.From(restoredSel);
            Check(!lookFor.Members.Contains("milo") && lookFor.Members.SequenceEqual(["anna"]),
                "LookFor.From must include only person IDs, never pets");
            var runner = FamilyLookRunner.Create(coded, codedDest, lookFor, store.LookListFor(codedDest.Address, codedDest.Info.AlbumId),
                (photo, _) =>
                {
                    readPhotos.Add(photo.Relative);
                    return Task.FromResult(LookPicture.Copy(Encoding.UTF8.GetBytes($"jpeg:{photo.Relative}"), false));
                })!;
            runner.Delay = (_, _) => Task.CompletedTask;
            var res = await runner.RunAsync([u1, u2, u3], unticked);
            Check(!readPhotos.Contains("u1.jpg") && readPhotos.Count == 2 && res.End == LookEnd.Finished,
                "RunAsync must never read or send unticked u1.jpg");
        }
    }

    private static async Task CheckSilentAlbumEndsAfterThreeTriesKeepingAnswersAsync(string dir)
    {
        string photosDir = Path.Combine(dir, "silent-photos");
        var photos = Enumerable.Range(1, 12)
            .Select(i => MakeUnnamedPhoto(photosDir, $"p{i:D2}.jpg", day: i))
            .ToArray();
        var list = new LookList(Path.Combine(dir, "silent.looks.jsonl"));
        var people = new LookFor(["anna", "leo"], [], 1);

        int postCount = 0;
        bool failSecondBatch = true;
        var (coded, codedDest) = await ConnectCodedClientAsync((req, _) =>
        {
            if (req.Method == HttpMethod.Get)
                return Task.FromResult(JsonWire(new { members = new[] { "anna", "leo" }, left = 500, rule = 1 }));
            postCount++;
            var (head, jpegs) = ParseBinaryLookPayload(req);
            using (head)
            {
                if (postCount == 1)
                {
                    Check(jpegs.Length == 8, "First batch should send 8 photos");
                    return Task.FromResult(JsonWire(new
                    {
                        answers = new[] { "family", "family", "unsure", "no", "no", "no", "no", "no" },
                        left = 492
                    }));
                }
                if (failSecondBatch)
                    throw new HttpRequestException("album unreachable");
                Check(jpegs.Length == 4, $"Resume pass must ask only the 4 unanswered photos, got {jpegs.Length}");
                return Task.FromResult(JsonWire(new { answers = new[] { "family", "no", "unsure", "no" }, left = 488 }));
            }
        });

        using (coded)
        {
            var runner = FamilyLookRunner.Create(coded, codedDest, people, list,
                (photo, _) => Task.FromResult(LookPicture.Copy(Encoding.UTF8.GetBytes($"jpg:{photo.Relative}"), false)))!;
            runner.Delay = (_, _) => Task.CompletedTask;

            // Pass 1: batch 1 succeeds (8 answers), batch 2 fails 3 tries -> LookEnd.Silent keeping all 8 answers!
            var pass1 = await runner.RunAsync(photos, new HashSet<string>());
            Check(pass1.End == LookEnd.Silent, $"Expected LookEnd.Silent, got {pass1.End}");
            Check(postCount == 1 + FamilyLookRunner.MaxSilentTries,
                $"Expected 1 successful batch + {FamilyLookRunner.MaxSilentTries} retries = 4 POSTs, got {postCount}");
            Check(pass1.Family.Count == 2 && pass1.Unsure.Count == 1 && pass1.Unanswered.Count == 4,
                $"Silent end must preserve 2 family, 1 unsure, 4 unanswered; got {pass1.Family.Count}/{pass1.Unsure.Count}/{pass1.Unanswered.Count}");
            Check(FamilyLookRunner.EndSentence(pass1.End, null, uk: false) == "The album does not answer. The next import looks at the rest.",
                "Silent EN sentence mismatch");
            Check(FamilyLookRunner.EndSentence(pass1.End, null, uk: true) == "Альбом не відповідає. Решту перегляне наступний імпорт.",
                "Silent UK sentence mismatch");

            // Pass 2: album answers again -> reuses all 8 cached answers and asks ONLY the remaining 4!
            failSecondBatch = false;
            var pass2 = await runner.RunAsync(photos, new HashSet<string>());
            Check(pass2.End == LookEnd.Finished, $"Expected Finished on pass 2, got {pass2.End}");
            Check(postCount == 5, $"Expected exactly 1 additional POST for the 4 remaining photos, got total {postCount}");
            Check(pass2.Family.Count == 3 && pass2.Unsure.Count == 2 && pass2.Unanswered.Count == 0,
                $"Pass 2 must combine cached + new answers (3 family, 2 unsure, 0 unanswered), got {pass2.Family.Count}/{pass2.Unsure.Count}/{pass2.Unanswered.Count}");
        }
    }

    private static async Task CheckBinaryFramingBusyReaderLimitAndStopAsync(string dir)
    {
        string photosDir = Path.Combine(dir, "proto-photos");
        var photos = Enumerable.Range(1, 4)
            .Select(i => MakeUnnamedPhoto(photosDir, $"f{i}.jpg", day: i))
            .ToArray();
        var people = new LookFor(["anna", "leo"], ["ben"], 2);

        // 1) Framing check + 503 busy retry + 429 limit batch shrink + Tomorrow.
        int step = 0;
        bool sawBusyWait = false;
        int findableLeft = 100;
        var (coded, codedDest) = await ConnectCodedClientAsync((req, _) =>
        {
            if (req.Method == HttpMethod.Get)
                return Task.FromResult(JsonWire(new { members = new[] { "anna", "leo" }, left = findableLeft, rule = 3 }));
            step++;
            var (head, jpegs) = ParseBinaryLookPayload(req);
            using (head)
            {
                if (step == 1)
                {
                    Check(head.RootElement.GetProperty("albumId").GetString() == AlbumId, "albumId header mismatch");
                    Check(head.RootElement.GetProperty("generation").GetInt64() == 2, "generation header mismatch");
                    Check(head.RootElement.GetProperty("minimum").GetInt32() == 2, "minimum header mismatch");
                    Check(head.RootElement.GetProperty("keepOut")[0].GetString() == "ben", "keepOut header mismatch");
                    Check(head.RootElement.GetProperty("pictures")[0].GetProperty("date").GetString() == "2025-06-01", "date header mismatch");
                    Check(head.RootElement.GetProperty("pictures")[0].GetProperty("guess").GetBoolean(), "guess header mismatch");
                    return Task.FromResult(JsonWire(new { code = "busy", wait = 2 }, HttpStatusCode.ServiceUnavailable));
                }
                if (step == 2)
                {
                    // Return 429 limit while album still has 2 left -> runner refreshes FindableAsync and shrinks batch to 2!
                    findableLeft = 2;
                    return Task.FromResult(JsonWire(new { code = "limit", wait = 3600 }, HttpStatusCode.TooManyRequests));
                }
                if (step == 3)
                {
                    Check(jpegs.Length == 2, $"Limit shrink must retry with 2 photos, got {jpegs.Length}");
                    findableLeft = 0;
                    return Task.FromResult(JsonWire(new { answers = new[] { "family", "unsure" }, left = 0 }));
                }
                return Task.FromResult(JsonWire(new { code = "limit", wait = 7200 }, HttpStatusCode.TooManyRequests));
            }
        });
        using (coded)
        {
            var list = new LookList(Path.Combine(dir, "proto1.looks.jsonl"));
            var runner = FamilyLookRunner.Create(coded, codedDest, people, list,
                (p, _) => Task.FromResult(LookPicture.Copy(Encoding.UTF8.GetBytes($"img:{p.Relative}"), guess: true)),
                onProgress: prog => { if (prog.Waiting) sawBusyWait = true; })!;
            runner.Delay = (_, _) => Task.CompletedTask;
            var fixedNow = new DateTimeOffset(2025, 6, 15, 10, 0, 0, TimeSpan.Zero);
            runner.Now = () => fixedNow;

            var res = await runner.RunAsync(photos, new HashSet<string>());
            Check(sawBusyWait, "503 busy must report Waiting progress");
            Check(res.End == LookEnd.Tomorrow && res.RetryAfterUtc == fixedNow.AddSeconds(7200),
                $"Expected Tomorrow with RetryAfterUtc, got {res.End}");
            Check(res.Family.Count == 1 && res.Unsure.Count == 1 && res.Unanswered.Count == 2,
                "Shrunk batch answers must be preserved before Tomorrow");
            Check(FamilyLookRunner.EndSentence(res.End, res.RetryAfterUtc, uk: false).Contains("That is enough for one day."),
                "Tomorrow EN sentence mismatch");
        }

        // 2) 503 reader 3 times -> LookEnd.Broken.
        int readerPosts = 0;
        var (codedBroken, brokenDest) = await ConnectCodedClientAsync((req, _) =>
        {
            if (req.Method == HttpMethod.Get)
                return Task.FromResult(JsonWire(new { members = new[] { "anna" }, left = 100, rule = 1 }));
            readerPosts++;
            return Task.FromResult(JsonWire(new { code = "reader", wait = 5 }, HttpStatusCode.ServiceUnavailable));
        });
        using (codedBroken)
        {
            var runner = FamilyLookRunner.Create(codedBroken, brokenDest, new LookFor(["anna"], [], 1),
                new LookList(Path.Combine(dir, "broken.looks.jsonl")),
                (p, _) => Task.FromResult(LookPicture.Copy(Encoding.UTF8.GetBytes($"img:{p.Relative}"), false)))!;
            runner.Delay = (_, _) => Task.CompletedTask;
            var many = Enumerable.Range(1, 24).Select(i => MakeUnnamedPhoto(photosDir, $"r{i:D2}.jpg", day: 1)).ToArray();
            var res = await runner.RunAsync(many, new HashSet<string>());
            Check(res.End == LookEnd.Broken && readerPosts == FamilyLookRunner.MaxReaderFailures,
                $"Expected Broken after 3 reader failures, got {res.End} after {readerPosts} POSTs");
        }

        // 3) User Stop after batch 1 preserves batch 1 answers!
        var cts = new CancellationTokenSource();
        var stopList = new LookList(Path.Combine(dir, "stop.looks.jsonl"));
        var (codedStop, stopDest) = await ConnectCodedClientAsync((req, _) =>
        {
            if (req.Method == HttpMethod.Get)
                return Task.FromResult(JsonWire(new { members = new[] { "anna" }, left = 100, rule = 1 }));
            cts.Cancel();
            return Task.FromResult(JsonWire(new { answers = new[] { "family", "no", "no", "no", "no", "no", "no", "no" }, left = 92 }));
        });
        using (codedStop)
        {
            var ten = Enumerable.Range(1, 10).Select(i => MakeUnnamedPhoto(photosDir, $"s{i:D2}.jpg", day: 1)).ToArray();
            var runner = FamilyLookRunner.Create(codedStop, stopDest, new LookFor(["anna"], [], 1), stopList,
                (p, _) => Task.FromResult(LookPicture.Copy(Encoding.UTF8.GetBytes($"img:{p.Relative}"), false)))!;
            runner.Delay = (_, _) => Task.CompletedTask;
            var res = await runner.RunAsync(ten, new HashSet<string>(), cts.Token);
            Check(res.End == LookEnd.Stopped && res.Family.Count == 1 && res.Unanswered.Count == 2,
                $"Stop after batch 1 must keep 1 family answer and leave 2 unanswered; got {res.End}/{res.Family.Count}/{res.Unanswered.Count}");
        }
    }

    private static void CheckRetickedPhotoStaysTicked(string dir)
    {
        string photosDir = Path.Combine(dir, "retick-photos");
        var named = MakeNamedPhoto(photosDir, "named.jpg", "Anna");
        var unnamed = MakeUnnamedPhoto(photosDir, "unnamed.jpg", day: 12);
        var dest = MakeDestination();
        var lib = new Library(photosDir, true, [named, unnamed], 0);
        var sel = new Selection(lib, dest);
        sel.Rules["Anna"].Include = DefaultMembers[0];
        sel.SetIncludeUnlabelled(true);
        sel.ApplyRules();
        Check(sel.Reviewed().Length == 2, "Both named and unnamed start chosen");

        // Pre-seed another folder's unticked photo to verify it is not wiped.
        var prior = sel.ExportState(null) with
        {
            Search = new SavedSearchMemory(On: true, Unticked: ["other-folder/kept-out.jpg"])
        };

        // 1) Untick both photos and export -> both added to Unticked.
        sel.Remove(named);
        sel.Remove(unnamed);
        var afterUntick = sel.ExportState(prior);
        var unticked1 = SavedSearchMemory.UntickedSet(afterUntick);
        Check(unticked1.Contains("named.jpg") && unticked1.Contains("unnamed.jpg") && unticked1.Contains("other-folder/kept-out.jpg"),
            "Unticked photos must be recorded in SavedSearchMemory.Unticked");

        // 2) Restore into a new Selection, then tick both photos again -> export -> restore!
        var reopened = new Selection(lib, dest);
        reopened.RestoreFrom(afterUntick);
        Check(reopened.Reviewed().Length == 0, "Unticked photos stay out after restore");

        reopened.Assign(named, [DefaultMembers[0]], null);
        reopened.AssignUnlabelled(unnamed, null);
        var afterRetick = reopened.ExportState(afterUntick);
        var unticked2 = SavedSearchMemory.UntickedSet(afterRetick);
        Check(!unticked2.Contains("named.jpg") && !unticked2.Contains("unnamed.jpg"),
            "Re-ticked photos must be removed from SavedSearchMemory.Unticked");
        Check(unticked2.Contains("other-folder/kept-out.jpg"),
            "Unrelated unticked photo from another folder must remain in Unticked");

        // 3) Next start restores both re-ticked photos as chosen!
        var nextStart = new Selection(lib, dest);
        nextStart.RestoreFrom(afterRetick);
        var chosenRels = nextStart.Reviewed().Select(c => c.Photo.Relative).ToHashSet(StringComparer.Ordinal);
        Check(chosenRels.Contains("named.jpg") && chosenRels.Contains("unnamed.jpg"),
            $"Re-ticked photos must remain chosen after restore; got [{string.Join(", ", chosenRels)}]");
    }

    private static async Task CheckLaterUnreadableAndHeicHintAsync(string dir)
    {
        string photosDir = Path.Combine(dir, "later-photos");
        var good = MakeUnnamedPhoto(photosDir, "good.jpg", day: 10);
        var offline = MakeUnnamedPhoto(photosDir, "offline.jpg", day: 11);
        var heic = MakeUnnamedPhoto(photosDir, "iphone.heic", day: 12);
        var list = new LookList(Path.Combine(dir, "later.looks.jsonl"));
        var people = new LookFor(["anna"], [], 1);

        int postCalls = 0;
        var sentCounts = new List<int>();
        var (coded, codedDest) = await ConnectCodedClientAsync((req, _) =>
        {
            if (req.Method == HttpMethod.Get)
                return Task.FromResult(JsonWire(new { members = new[] { "anna" }, left = 100, rule = 1 }));
            postCalls++;
            var (head, jpegs) = ParseBinaryLookPayload(req);
            using (head)
            {
                sentCounts.Add(jpegs.Length);
                string[] answers = Enumerable.Repeat("family", jpegs.Length).ToArray();
                return Task.FromResult(JsonWire(new { answers, left = 100 - jpegs.Length }));
            }
        });

        using (coded)
        {
            bool failUnreadable = true;
            var runner = FamilyLookRunner.Create(coded, codedDest, people, list, (photo, _) =>
            {
                if (failUnreadable && photo.Relative is "offline.jpg" or "iphone.heic")
                    return Task.FromResult(LookPicture.Later);
                return Task.FromResult(LookPicture.Copy(Encoding.UTF8.GetBytes($"jpg:{photo.Relative}"), false));
            })!;
            runner.Delay = (_, _) => Task.CompletedTask;

            // Pass 1: offline.jpg & iphone.heic return Later -> NOT cached as Nobody, reported with HEIC hint!
            var pass1 = await runner.RunAsync([good, offline, heic], new HashSet<string>());
            Check(pass1.End == LookEnd.Finished && pass1.Family.Count == 1
                && pass1.UnreadableCount == 2 && pass1.UnreadableHeicCount == 1
                && pass1.Unanswered.Contains("offline.jpg") && pass1.Unanswered.Contains("iphone.heic"),
                $"Pass 1 Later mismatch: end={pass1.End}, unread={pass1.UnreadableCount}/{pass1.UnreadableHeicCount}");
            string cacheText = File.ReadAllText(list.FilePath);
            Check(cacheText.Contains("good.jpg") && !cacheText.Contains("offline.jpg") && !cacheText.Contains("iphone.heic"),
                "Later photos must NOT be cached in .looks.jsonl");

            string hintEn = FamilyLookRunner.UnreadableSentence(2, 1, uk: false);
            string hintUk = FamilyLookRunner.UnreadableSentence(2, 1, uk: true);
            Check(hintEn.Contains("2 photos could not be opened") && hintEn.Contains("HEIC") && hintEn.Contains("HEVC"),
                $"Unexpected EN HEIC unreadable hint: '{hintEn}'");
            Check(hintUk.Contains("Не вдалося відкрити фото (2)") && hintUk.Contains("HEIC") && hintUk.Contains("HEVC"),
                $"Unexpected UK HEIC unreadable hint: '{hintUk}'");
            string noHeicEn = FamilyLookRunner.UnreadableSentence(1, 0, uk: false);
            Check(noHeicEn.Contains("1 photo could not be opened") && !noHeicEn.Contains("HEIC"),
                $"Non-HEIC hint must not mention HEIC: '{noHeicEn}'");

            // Pass 2: once drive is back / HEVC extension is installed, BOTH are looked at!
            failUnreadable = false;
            var pass2 = await runner.RunAsync([good, offline, heic], new HashSet<string>());
            Check(pass2.End == LookEnd.Finished && postCalls == 2 && sentCounts.SequenceEqual([1, 2])
                && pass2.Family.Count == 3 && pass2.UnreadableCount == 0 && pass2.Unanswered.Count == 0,
                $"Pass 2 must ask the 2 previously-Later photos and finish with 3 family matches");
        }
    }

    private static void CheckAlreadySentSkipped(string dir)
    {
        string photosDir = Path.Combine(dir, "sent-photos");
        var sentConfirmed = MakeUnnamedPhoto(photosDir, "sent1.jpg", day: 10);
        var sentDelivered = MakeUnnamedPhoto(photosDir, "delivered1.jpg", day: 11);
        var failedPrev = MakeUnnamedPhoto(photosDir, "failed1.jpg", day: 12);
        var editedSince = MakeUnnamedPhoto(photosDir, "edited1.jpg", day: 13);
        var fresh = MakeUnnamedPhoto(photosDir, "fresh1.jpg", day: 14);

        var dest = MakeDestination();
        var lib = new Library(photosDir, true, [sentConfirmed, sentDelivered, failedPrev, editedSince, fresh], 0);
        var sel = new Selection(lib, dest);
        const string localKey = "test-profile";
        string libId = lib.LibraryId(localKey);

        var receipts = new Dictionary<string, SavedReceipt>(StringComparer.Ordinal)
        {
            [Library.Digest(libId + "\n" + sentConfirmed.Relative)] = new(sentConfirmed.Revision, "confirmed"),
            [Library.Digest(libId + "\n" + failedPrev.Relative)] = new(failedPrev.Revision, "failed"),
            [Library.Digest(libId + "\n" + editedSince.Relative)] = new("2020-01-01T00:00:00.000000Z", "confirmed")
        };
        var delivery = new SavedDelivery("run-1", lib.Source, libId, lib.Root, ["b1"],
            [new SavedSentItem(Library.Digest(libId + "\n" + sentDelivered.Relative), sentDelivered.Revision)]);
        var saved = sel.ExportState(null) with { Receipts = receipts, Delivery = delivery };

        var alreadySent = FamilyLookRunner.AlreadySentRelatives(lib, localKey, saved);
        Check(alreadySent.Contains("sent1.jpg") && alreadySent.Contains("delivered1.jpg"),
            "Already-sent photos from Receipts and Delivery must be identified");
        Check(!alreadySent.Contains("failed1.jpg") && !alreadySent.Contains("edited1.jpg") && !alreadySent.Contains("fresh1.jpg"),
            "Failed, edited, and fresh photos must not be marked already sent");

        var eligible = FamilyLookRunner.EligibleUnnamedPhotos(sel, new HashSet<string>(), alreadySent);
        var rels = eligible.Select(p => p.Relative).ToHashSet(StringComparer.Ordinal);
        Check(!rels.Contains("sent1.jpg") && !rels.Contains("delivered1.jpg")
            && rels.Contains("failed1.jpg") && rels.Contains("edited1.jpg") && rels.Contains("fresh1.jpg"),
            $"EligibleUnnamedPhotos must skip already-sent photos only; got [{string.Join(", ", rels)}]");
    }
}
