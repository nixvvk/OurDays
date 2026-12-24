using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using OurDays.Import;
using static CheckHelpers;

/// Checks the shared Fixtures/LastImport.json table (same 45 cases as Mac) plus real Windows StateStore files.
static class LastImportChecks
{
    private sealed record TableDays(string? Photos = null, string? Videos = null);
    private sealed record TableRun(
        string Read,
        string? Newest = null,
        string? Start = null,
        string? End = null,
        bool? Export = null,
        bool? Finished = null,
        bool? VideosDone = null,
        string Media = MediaChoice.Photos,
        string[]? LeftOut = null);
    private sealed record AfterCase(string Id, TableDays Before, TableRun Import, TableDays After);
    private sealed record ProposalCase(string Id, TableDays Days, string Media, string Today, string? Start = null);
    private sealed record OlderCase(string Id, string[] Known, string? End = null, bool? Failed = null, bool? Unfinished = null, string Today = "", string? Day = null);
    private sealed record PeopleCase(string Id, Dictionary<string, string>? Then, Dictionary<string, string> Now, bool Older);
    private sealed record TableReport(
        string? Start,
        string Reach,
        bool Photos,
        bool Videos,
        string[] Members,
        int Minimum,
        LibraryReportBefore? Continues = null);
    private sealed record ComputerCase(
        string Id,
        AlbumLibrary[] Kept,
        bool Own,
        string Source,
        string Media,
        string[] Include,
        int Minimum,
        string[] Offers,
        string? Answer,
        string? Start,
        bool Everything,
        string[] LeftOut,
        TableReport Report,
        AlbumLibrary[] After);
    private sealed record Part<T>(T[] Cases, string? Note = null);
    private sealed record Table(Part<AfterCase> After, Part<ProposalCase> Proposal, Part<OlderCase> OlderHistory, Part<PeopleCase> People, Part<ComputerCase> Computers, string? Note = null);

    // Reject any unknown field in Fixtures/LastImport.json so future shared-table fields are never skipped silently.
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web)
    {
        UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow
    };

    internal static async Task Run(string parentRoot)
    {
        bool rejectedUnknown = false;
        try { JsonSerializer.Deserialize<TableRun>("{\"read\":\"2026-12-15\",\"media\":\"photos\",\"unknownField\":true}", Json); }
        catch (JsonException) { rejectedUnknown = true; }
        Check(rejectedUnknown, "Fixtures/LastImport.json decoder must reject unknown fields");

        string fixturePath = FindFixture();
        var table = JsonSerializer.Deserialize<Table>(File.ReadAllBytes(fixturePath), Json)
            ?? throw new InvalidOperationException($"Could not read {fixturePath}");

        foreach (var item in table.After.Cases)
        {
            var r = item.Import;
            var days = new ImportDays(item.Before.Photos, item.Before.Videos);
            if (r.Finished != false)
            {
                var run = LastImportRun.Create(r.Read, r.Newest, r.Export == true, r.Start, r.End, r.Media);
                days = days.Finish(run,
                    photosLeftOut: r.LeftOut?.Contains("photos") == true,
                    videosLeftOut: r.LeftOut?.Contains("videos") == true,
                    videosDone: r.VideosDone != false);
            }
            Check(days.Photos == item.After.Photos && days.Videos == item.After.Videos,
                $"Fixtures/LastImport.json after/{item.Id}: expected ({item.After.Photos}, {item.After.Videos}), got ({days.Photos}, {days.Videos})");
        }

        foreach (var item in table.Proposal.Cases)
        {
            var days = new ImportDays(item.Days.Photos, item.Days.Videos);
            var actual = days.Start(item.Media, item.Today);
            Check(actual == item.Start,
                $"Fixtures/LastImport.json proposal/{item.Id}: expected {item.Start ?? "null"}, got {actual ?? "null"}");
        }

        foreach (var item in table.OlderHistory.Cases)
        {
            var actual = ImportDays.Older(item.Known, item.Failed == true, item.Unfinished == true, item.End, item.Today);
            Check(actual == item.Day,
                $"Fixtures/LastImport.json olderHistory/{item.Id}: expected {item.Day ?? "null"}, got {actual ?? "null"}");
        }

        foreach (var item in table.People.Cases)
        {
            var days = new ImportDays(Rules: item.Then);
            var actual = days.AllowsMore(item.Now);
            Check(actual == item.Older,
                $"Fixtures/LastImport.json people/{item.Id}: expected {item.Older}, got {actual}");
        }

        CheckComputersTable(parentRoot, table.Computers.Cases);
        CheckHistoryPersistence(parentRoot);
        CheckFolderSwitchState(parentRoot);
        CheckOtherTakeoutOffer(parentRoot);
        await CheckSealedDeliveryBeforeVideos(parentRoot);
        await CheckRefusedFilesDontHoldDay(parentRoot);
        CheckExportCaptureDay(parentRoot);

        int total = table.After.Cases.Length + table.Proposal.Cases.Length
            + table.OlderHistory.Cases.Length + table.People.Cases.Length + table.Computers.Cases.Length;
        Console.WriteLine($"Windows last-import passed: {total} shared cases (including {table.Computers.Cases.Length} new-computer cases), older history, stopped/resumed/sealed runs, other-export offer, per-source/per-album days, restore and export clock.");
    }

    private static void CheckComputersTable(string parentRoot, ComputerCase[] cases)
    {
        Check(cases.Length >= 15, $"expected all 15 shared computers cases, got {cases.Length}");
        var utc = TimeZoneInfo.Utc;
        const string today = "2026-12-23";
        const string albumId = "0123456789abcdef0123456789abcdef";
        const string newLibrary = "new";
        var url = new Uri("http://127.0.0.1:8765/");

        foreach (var item in cases)
        {
            string dir = Path.Combine(parentRoot, "computers-" + item.Id);
            var store = new StateStore(dir);
            string rootPath = Path.Combine(dir, "library");
            string srcKey = LastImport.SourceKey(item.Source, rootPath);

            var receipts = new Dictionary<string, SavedReceipt>(StringComparer.Ordinal);
            if (item.Own)
                receipts["own-1"] = new("2026-12-23T01:00:00.000000Z", "confirmed");
            var state = new SavedAlbumState(
                Version: SavedAlbumState.VersionFor(item.Minimum),
                Address: url.AbsoluteUri,
                Source: item.Source,
                Root: rootPath,
                DefaultZoneId: utc.Id,
                Rules: [],
                Choices: [],
                TripZones: [],
                Pending: null,
                Receipts: receipts,
                AlbumId: albumId,
                Generation: 3,
                Minimum: item.Minimum,
                Media: item.Media);

            // Reverse the input order to verify Offers always sorts latest-first, then library id ascending.
            var offers = state.Offers(item.Kept.Reverse(), item.Source, newLibrary, srcKey);
            Check(offers.Select(o => o.Library).SequenceEqual(item.Offers),
                $"computers/{item.Id} offers: expected [{string.Join(",", item.Offers)}], got [{string.Join(",", offers.Select(o => o.Library))}]");

            if (item.Answer != null)
            {
                var chosen = item.Kept.Single(k => k.Library == item.Answer);
                Check(chosen.LeavesOut(item.Include, item.Minimum) == item.Everything,
                    $"computers/{item.Id} everything: expected {item.Everything}");
                state = state.GoOnFrom(chosen, item.Source, newLibrary, srcKey);
                Check(state.Offers(item.Kept, item.Source, newLibrary, srcKey).Length == 0,
                    $"computers/{item.Id} offers must be empty after GoOnFrom");
            }
            else
            {
                Check(!item.Everything, $"computers/{item.Id} unexpected everything without answer");
                if (!item.Own && offers.Length > 0)
                {
                    state = state.StartNew(srcKey);
                    Check(state.Offers(item.Kept, item.Source, newLibrary, srcKey).Length == 0,
                        $"computers/{item.Id} offers must be empty after StartNew");
                }
            }

            if (!item.Own)
            {
                string? actualStart = LocalDay.Format(state.NextStart(srcKey, item.Media, today, utc));
                Check(actualStart == item.Start,
                    $"computers/{item.Id} start: expected {item.Start ?? "null"}, got {actualStart ?? "null"}");
            }

            store.Save(state);
            var run = LastImportRun.Create(
                read: today,
                export: false,
                start: item.Start,
                media: item.Media,
                sourceKey: srcKey,
                member: "anna",
                source: item.Source,
                libraryId: newLibrary,
                members: item.Include,
                minimum: item.Minimum);
            store.BeginRun(url, albumId, 3, run, today, utc);
            store.FinishRun(url, albumId, 3,
                photosLeftOut: item.LeftOut.Contains("photos"),
                videosLeftOut: item.LeftOut.Contains("videos"),
                videosCompleted: true);

            var reports = store.ReportsFor(url, albumId).Read();
            Check(reports.Length == 1, $"computers/{item.Id} expected 1 queued report, got {reports.Length}");
            using var doc = JsonDocument.Parse(reports[0].ToRequestBody());
            var root = doc.RootElement;
            Check(!root.TryGetProperty("member", out _), $"computers/{item.Id} member must not be in request JSON");
            Check(!root.TryGetProperty("run", out _), $"computers/{item.Id} run must be omitted when nothing sent");
            Check(root.GetProperty("albumId").GetString() == albumId, $"computers/{item.Id} albumId");
            Check(root.GetProperty("generation").GetInt64() == 3, $"computers/{item.Id} generation");
            Check(root.GetProperty("source").GetString() == item.Source, $"computers/{item.Id} source");
            Check(root.GetProperty("library").GetString() == newLibrary, $"computers/{item.Id} library");
            Check(root.TryGetProperty("start", out var startProp), $"computers/{item.Id} start property must always be present");
            string? sentStart = startProp.ValueKind == JsonValueKind.Null ? null : startProp.GetString();
            Check(sentStart == item.Report.Start, $"computers/{item.Id} report.start");
            Check(root.GetProperty("reach").GetString() == item.Report.Reach, $"computers/{item.Id} report.reach");
            Check(root.GetProperty("photos").GetBoolean() == item.Report.Photos, $"computers/{item.Id} report.photos");
            Check(root.GetProperty("videos").GetBoolean() == item.Report.Videos, $"computers/{item.Id} report.videos");
            string[] sentMembers = root.GetProperty("members").EnumerateArray().Select(e => e.GetString()!).ToArray();
            Check(sentMembers.SequenceEqual(item.Report.Members), $"computers/{item.Id} report.members");
            Check(root.GetProperty("minimum").GetInt32() == item.Report.Minimum, $"computers/{item.Id} report.minimum");
            bool hasContinues = root.TryGetProperty("continues", out var contProp);
            Check(hasContinues == (item.Report.Continues != null), $"computers/{item.Id} report.continues presence");
            if (item.Report.Continues != null)
            {
                Check(contProp.GetProperty("source").GetString() == item.Report.Continues.Source
                    && contProp.GetProperty("library").GetString() == item.Report.Continues.Library,
                    $"computers/{item.Id} report.continues value");
            }

            var after = store.Load(url, albumId, 3)!;
            Check(after.Continued == null && after.ActiveRun == null,
                $"computers/{item.Id} Continued and ActiveRun must be cleared after FinishRun");
        }
    }

    private static void CheckHistoryPersistence(string parentRoot)
    {
        string dir = Path.Combine(parentRoot, "last-import-state");
        var store = new StateStore(dir);
        var url = new Uri("http://127.0.0.1:8765/");
        string folderA = Path.Combine(parentRoot, "folder-a");
        string folderB = Path.Combine(parentRoot, "folder-b");
        string srcA = LastImport.SourceKey("windows-folder", folderA);
        string srcB = LastImport.SourceKey("windows-folder", folderB);
        string srcTakeoutA = LastImport.SourceKey("google-takeout", folderA);
        const string today = "2026-12-23";
        var utc = TimeZoneInfo.Utc;

        // 1. Older v2 history file on disk (without imported/activeRun/ownStartDate) opens cleanly and derives photo day from receipts.
        var legacy = new SavedAlbumState(
            Version: 2,
            Address: url.AbsoluteUri,
            Source: "windows-folder",
            Root: folderA,
            DefaultZoneId: utc.Id,
            Rules: [],
            Choices: [],
            TripZones: [],
            Pending: null,
            Receipts: new Dictionary<string, SavedReceipt>(StringComparer.Ordinal)
            {
                ["p1"] = new("2026-11-20T10:00:00.000000Z", "confirmed"),
                ["p2"] = new("2026-11-10T10:00:00.000000Z", "waiting")
            },
            AlbumId: "album-one",
            Generation: 1);
        store.Save(legacy);
        var loaded = store.Load(url, "album-one", 1)!;
        Check(LocalDay.Format(loaded.NextStart(srcA, MediaChoice.Photos, today, utc)) == "2026-11-20", "older history photo day");
        Check(loaded.NextStart(srcA, MediaChoice.Both, today, utc) == null, "older history has no video day");
        Check(loaded.NextStart(srcB, MediaChoice.Photos, today, utc) == null, "different folder does not inherit older history");

        // 2. Stopped import leaving receipts behind must not look like an older history.
        var stoppedRun = LastImportRun.Create("2026-12-01", "2026-12-01", export: true, media: MediaChoice.Both, sourceKey: srcA);
        loaded = store.BeginRun(url, "album-one", 1, stoppedRun, today, utc)!;
        var withExtraReceipt = loaded with
        {
            Receipts = new Dictionary<string, SavedReceipt>(loaded.Receipts, StringComparer.Ordinal)
            {
                ["p3"] = new("2026-12-01T10:00:00.000000Z", "confirmed")
            }
        };
        store.Save(withExtraReceipt);
        store.ClearPending(url, "album-one");
        loaded = store.Load(url, "album-one", 1)!;
        Check(loaded.ActiveRun == null, "ClearPending clears ActiveRun");
        Check(LocalDay.Format(loaded.NextStart(srcA, MediaChoice.Photos, today, utc)) == "2026-11-20",
            "stopped run receipts did not advance kept day");

        // 3. Finished photos + failed video -> photos moves, videos stays null; then photos left out + clean video -> both propose earlier.
        var run1 = LastImportRun.Create("2026-12-02", "2026-12-02", export: true, media: MediaChoice.Both,
            rules: new Dictionary<string, string> { ["Iv"] = "include", ["Kit"] = "exclude" }, sourceKey: srcA);
        store.BeginRun(url, "album-one", 1, run1, today, utc);
        store.FinishRun(url, "album-one", 1, photosLeftOut: false, videosLeftOut: true);
        loaded = store.Load(url, "album-one", 1)!;
        Check(LocalDay.Format(loaded.NextStart(srcA, MediaChoice.Photos, today, utc)) == "2026-12-02", "photos advanced");
        Check(loaded.NextStart(srcA, MediaChoice.Videos, today, utc) == null, "failed video did not advance");
        Check(loaded.NextStart(srcA, MediaChoice.Both, today, utc) == null, "both needs video day too");
        Check(!loaded.ImportedDaysFor(srcA, today, utc).AllowsMore(new Dictionary<string, string> { ["Iv"] = "include", ["Kit"] = "exclude" }),
            "same rules do not trigger second line");
        Check(loaded.ImportedDaysFor(srcA, today, utc).AllowsMore(new Dictionary<string, string> { ["Iv"] = "include" }),
            "removing Keep out triggers second line");

        var run2 = LastImportRun.Create("2026-12-05", "2026-12-05", export: true, media: MediaChoice.Both, sourceKey: srcA);
        store.BeginRun(url, "album-one", 1, run2, today, utc);
        store.FinishRun(url, "album-one", 1, photosLeftOut: true, videosLeftOut: false);
        loaded = store.Load(url, "album-one", 1)!;
        Check(LocalDay.Format(loaded.NextStart(srcA, MediaChoice.Photos, today, utc)) == "2026-12-02", "left-out photo keeps earlier day");
        Check(LocalDay.Format(loaded.NextStart(srcA, MediaChoice.Videos, today, utc)) == "2026-12-05", "clean video advanced");
        Check(LocalDay.Format(loaded.NextStart(srcA, MediaChoice.Both, today, utc)) == "2026-12-02", "both takes earlier day");

        // 4. Unfinished import suppresses proposal; resuming keeps original ActiveRun reach; discarding keeps prior day.
        var run3 = LastImportRun.Create("2026-12-06", "2026-12-06", export: true, media: MediaChoice.Photos, sourceKey: srcA);
        loaded = store.BeginRun(url, "album-one", 1, run3, today, utc)!;
        store.Save(loaded with { Pending = new PendingBatch("b1", "windows-folder", "lib", folderA, [], []) });
        loaded = store.Load(url, "album-one", 1)!;
        Check(loaded.NextStart(srcA, MediaChoice.Photos, today, utc) == null, "nothing proposed while unfinished");
        var laterRun = LastImportRun.Create("2026-12-20", "2026-12-20", export: true, media: MediaChoice.Photos, sourceKey: srcA);
        loaded = store.BeginRun(url, "album-one", 1, laterRun, today, utc)!;
        Check(loaded.ActiveRun?.Reach == "2026-12-06", "resumed run keeps original reach");
        store.FinishRun(url, "album-one", 1, photosLeftOut: false, videosLeftOut: false);
        Check(store.Load(url, "album-one", 1)!.ActiveRun != null, "FinishRun does not fire while Pending exists");
        store.ClearPending(url, "album-one");
        loaded = store.Load(url, "album-one", 1)!;
        Check(loaded.ActiveRun == null && LocalDay.Format(loaded.NextStart(srcA, MediaChoice.Photos, today, utc)) == "2026-12-02",
            "discarded import keeps prior day");

        // 5. Different source type or folder has its own days; album restore (generation bump) clears kept days.
        Check(loaded.NextStart(srcTakeoutA, MediaChoice.Photos, today, utc) == null, "takeout source has its own days");
        var restored = store.Load(url, "album-one", generation: 2)!;
        Check(restored.Imported == null && restored.ActiveRun == null, "restore generation bump clears imported days");
        Check(restored.NextStart(srcA, MediaChoice.Photos, today, utc) == null, "restored album proposes nothing");
    }

    private static void CheckFolderSwitchState(string parentRoot)
    {
        var utc = TimeZoneInfo.Utc;
        const string today = "2026-12-23";
        byte[] jpeg = [0xFF, 0xD8, 0xFF, 0xD9];
        string folderA = Path.Combine(parentRoot, "switch-takeout-a");
        string folderB = Path.Combine(parentRoot, "switch-takeout-b");
        Directory.CreateDirectory(folderA);
        Directory.CreateDirectory(folderB);
        byte[] bytesA = [.. jpeg, 31];
        byte[] bytesB = [.. jpeg, 32];
        File.WriteAllBytes(Path.Combine(folderA, "a.jpg"), bytesA);
        File.WriteAllBytes(Path.Combine(folderB, "b.jpg"), bytesB);

        var libA = Library.Scan(folderA, takeout: true);
        var libB = Library.Scan(folderB, takeout: true);
        var url = new Uri("http://127.0.0.1:8765/");
        var dest = new Destination(url,
            new AlbumInfo(2, "Switch", [], AlbumId: "alb-switch", Generation: 1),
            new Limits(true, true, true, 40_000_000, 100, ["JPEG"]));
        var selA = new Selection(libA, dest);
        var selB = new Selection(libB, dest);
        string keyA = LastImport.SourceKey(libA.Source, libA.Root);
        string keyB = LastImport.SourceKey(libB.Source, libB.Root);

        // 1. Folder A imported (with album receipts timestamped today), folder B opened, saved and loaded again:
        //    B proposes nothing, the other-export offer still names A's day, and reopening A still proposes A's day.
        {
            var store = new StateStore(Path.Combine(parentRoot, "switch-modern-state"));
            var seeded = selA.ExportState() with
            {
                Receipts = new Dictionary<string, SavedReceipt>(StringComparer.Ordinal)
                {
                    ["rec-a"] = new("2026-12-23T12:00:00.000000Z", "confirmed")
                }
            };
            store.Save(seeded);
            var runA = LastImportRun.Create(today, "2025-09-04", export: true, media: MediaChoice.Photos, sourceKey: keyA);
            store.BeginRun(url, "alb-switch", 1, runA, today, utc);
            store.FinishRun(url, "alb-switch", 1, photosLeftOut: false, videosLeftOut: false);

            var beforeB = store.Load(url, "alb-switch", 1)!;
            store.Save(selB.ExportState(beforeB));
            var afterB = store.Load(url, "alb-switch", 1)!;
            Check(afterB.Root == libB.Root && afterB.Receipts.ContainsKey("rec-a"),
                "ExportState wrote folder B's Root beside album receipts");
            Check(afterB.NextStart(keyB, MediaChoice.Photos, today, utc) == null,
                "folder B must propose nothing after saving choices beside folder A's receipts");
            Check(afterB.OtherTakeoutDay(keyB, MediaChoice.Photos, today, utc) == new DateOnly(2025, 9, 4),
                "other-export offer on folder B must still name folder A's day");
            Check(afterB.NextStart(keyA, MediaChoice.Photos, today, utc) == new DateOnly(2025, 9, 4),
                "folder A opened again after folder B must still keep its day");
            store.Save(selA.ExportState(afterB));
            var backToA = store.Load(url, "alb-switch", 1)!;
            Check(backToA.NextStart(keyA, MediaChoice.Photos, today, utc) == new DateOnly(2025, 9, 4),
                "folder A keeps its day after saving again");
            Check(backToA.NextStart(keyB, MediaChoice.Photos, today, utc) == null,
                "folder B still proposes nothing after returning to folder A");
        }

        // 2. Old pre-feature state (Imported == null) for folder A: opening & saving folder B fixes A's day
        //    under A's old Source/Root first so B proposes nothing, offer names A, and A keeps its day.
        {
            var store = new StateStore(Path.Combine(parentRoot, "switch-legacy-state"));
            var legacy = new SavedAlbumState(
                Version: 2,
                Address: url.AbsoluteUri,
                Source: libA.Source,
                Root: libA.Root,
                DefaultZoneId: utc.Id,
                Rules: [],
                Choices: [],
                TripZones: [],
                Pending: null,
                Receipts: new Dictionary<string, SavedReceipt>(StringComparer.Ordinal)
                {
                    ["old-a"] = new("2025-11-20T12:00:00.000000Z", "confirmed")
                },
                AlbumId: "alb-switch",
                Generation: 1);
            store.Save(legacy);

            var beforeB = store.Load(url, "alb-switch", 1)!;
            Check(beforeB.Imported == null, "old state begins without Imported");
            store.Save(selB.ExportState(beforeB));
            var afterB = store.Load(url, "alb-switch", 1)!;
            Check(afterB.Imported != null && afterB.Root == libB.Root,
                "ExportState fixes old state's days before overwriting Root with folder B");
            Check(afterB.NextStart(keyB, MediaChoice.Photos, today, utc) == null,
                "folder B must propose nothing after migrating old state without Imported");
            Check(afterB.OtherTakeoutDay(keyB, MediaChoice.Photos, today, utc) == new DateOnly(2025, 11, 20),
                "other-export offer on folder B must name folder A's migrated day");
            Check(afterB.NextStart(keyA, MediaChoice.Photos, today, utc) == new DateOnly(2025, 11, 20),
                "folder A opened again after folder B must still have its migrated day");
        }

        // 3. Old pre-feature state with a failed receipt or unfinished pending batch fixes an empty entry for A.
        foreach (bool withPending in new[] { false, true })
        {
            var store = new StateStore(Path.Combine(parentRoot, withPending ? "switch-legacy-pending" : "switch-legacy-failed"));
            var legacy = new SavedAlbumState(
                Version: 2,
                Address: url.AbsoluteUri,
                Source: libA.Source,
                Root: libA.Root,
                DefaultZoneId: utc.Id,
                Rules: [],
                Choices: [],
                TripZones: [],
                Pending: withPending ? new PendingBatch("b-old", libA.Source, "lib", libA.Root, [], []) : null,
                Receipts: new Dictionary<string, SavedReceipt>(StringComparer.Ordinal)
                {
                    ["ok"] = new("2025-11-20T12:00:00.000000Z", "confirmed"),
                    ["bad"] = new("2025-11-20T12:00:00.000000Z", withPending ? "confirmed" : "failed")
                },
                AlbumId: "alb-switch",
                Generation: 1);
            store.Save(legacy);

            store.Save(selB.ExportState(store.Load(url, "alb-switch", 1)!));
            if (withPending) store.ClearPending(url, "alb-switch");
            var after = store.Load(url, "alb-switch", 1)!;
            Check(after.Imported != null && after.Imported.TryGetValue(keyA, out var fixedA)
                && fixedA.Photos == null && fixedA.Videos == null,
                "unfinished or failed old state fixes an empty entry under folder A");
            Check(after.NextStart(keyA, MediaChoice.Photos, today, utc) == null
                && after.NextStart(keyB, MediaChoice.Photos, today, utc) == null
                && after.OtherTakeoutDay(keyB, MediaChoice.Photos, today, utc) == null,
                "unfinished or failed old state proposes nothing for A or B");
        }
    }

    private static void CheckOtherTakeoutOffer(string parentRoot)
    {
        var utc = TimeZoneInfo.Utc;
        const string today = "2026-12-23";
        string t1 = LastImport.SourceKey("google-takeout", Path.Combine(parentRoot, "takeout-nov"));
        string t2 = LastImport.SourceKey("google-takeout", Path.Combine(parentRoot, "takeout-dec"));
        string tNew = LastImport.SourceKey("google-takeout", Path.Combine(parentRoot, "takeout-jan"));
        string plainNew = LastImport.SourceKey("windows-folder", Path.Combine(parentRoot, "plain-jan"));

        var state = new SavedAlbumState(
            Version: 2,
            Address: "http://127.0.0.1:8765/",
            Source: "google-takeout",
            Root: Path.Combine(parentRoot, "takeout-dec"),
            DefaultZoneId: utc.Id,
            Rules: [],
            Choices: [],
            TripZones: [],
            Pending: null,
            Receipts: [],
            AlbumId: "album-takeout",
            Generation: 1,
            Imported: new Dictionary<string, ImportDays>(StringComparer.Ordinal)
            {
                [t1] = new(Photos: "2026-11-01", Videos: "2026-11-01"),
                [t2] = new(Photos: "2026-12-10", Videos: null)
            });

        // Takes latest day across other Takeout exports for the chosen kind of files.
        Check(state.OtherTakeoutDay(tNew, MediaChoice.Photos, today, utc) == new DateOnly(2026, 12, 10),
            "other Takeout offer picks latest photo day across prior exports");
        Check(state.OtherTakeoutDay(tNew, MediaChoice.Videos, today, utc) == new DateOnly(2026, 11, 1),
            "other Takeout offer picks latest video day across prior exports");
        Check(state.OtherTakeoutDay(tNew, MediaChoice.Both, today, utc) == new DateOnly(2026, 11, 1),
            "other Takeout offer for both requires an export that has both days");
        Check(state.OtherTakeoutDay(t2, MediaChoice.Photos, today, utc) == null,
            "folder with its own photo day does not show other-export offer");
        Check(state.OtherTakeoutDay(plainNew, MediaChoice.Photos, today, utc) == null,
            "plain folder does not get Takeout other-export offer");
    }

    private sealed class CancelOnHandoff(CancellationTokenSource cts) : IProgress<BackgroundRunProgress>
    {
        public bool HandedOff { get; private set; }
        public void Report(BackgroundRunProgress value)
        {
            if (value.HandedOff) { HandedOff = true; cts.Cancel(); }
        }
    }

    private static async Task CheckSealedDeliveryBeforeVideos(string parentRoot)
    {
        var utc = TimeZoneInfo.Utc;
        const string today = "2026-12-15";
        byte[] jpegHeader = [0xFF, 0xD8, 0xFF, 0xD9];

        // Case A: close after photos are sealed and before videos; reopen & follow to end -> photos move, videos stay.
        {
            string folder = Path.Combine(parentRoot, "sealed-clean-photos");
            Directory.CreateDirectory(folder);
            byte[] p1 = [.. jpegHeader, 21];
            File.WriteAllBytes(Path.Combine(folder, "p1.jpg"), p1);
            var server = new BackgroundQueueSimulated { AlbumId = "alb-sealed-a", Generation = 1, BackgroundImport = true, ProcessingProgress = true };
            using var client = new AlbumClient(server, retryDelay: TimeSpan.Zero);
            var dest = await client.Connect("http://127.0.0.1:8765/");
            var lib = Library.Scan(folder, takeout: false);
            var sel = new Selection(lib, dest);
            sel.Assign(lib.Photos[0], [dest.Info.Members[0]], new DateOnly(2026, 12, 10));
            var store = new StateStore(Path.Combine(parentRoot, "sealed-clean-state"));
            string srcKey = LastImport.SourceKey(lib.Source, lib.Root);
            store.Save(sel.ExportState());
            var run = LastImportRun.Create(today, "2026-12-10", export: true, media: MediaChoice.Both, sourceKey: srcKey);
            store.BeginRun(dest.Address, dest.Info.AlbumId, dest.Info.Generation, run, today, utc);

            using var handoffCts = new CancellationTokenSource();
            var handoff = new CancelOnHandoff(handoffCts);
            try
            {
                await client.SendWithState(sel, "key-a", store, null, handoffCts.Token,
                    runProgress: handoff, pollInterval: TimeSpan.FromMilliseconds(5));
            }
            catch (OperationCanceledException) when (handoff.HandedOff) { }

            var mid = store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!;
            Check(mid.ProcessingOnAlbum && mid.ActiveRun is { PhotosLeftOut: false },
                "Case A expected sealed delivery with ActiveRun.PhotosLeftOut == false");
            var followed = await client.FollowDelivery(dest.Address, store, null, null, CancellationToken.None, TimeSpan.FromMilliseconds(5));
            store.FinishRun(dest.Address, dest.Info.AlbumId, dest.Info.Generation,
                photosLeftOut: followed.Summary.UnresolvedFailures > 0 || followed.Skipped.Length > 0,
                videosLeftOut: false,
                videosCompleted: false);
            var done = store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!;
            Check(done.NextStart(srcKey, MediaChoice.Photos, today, utc) == new DateOnly(2026, 12, 10),
                "Case A expected photo day to move after following sealed delivery");
            Check(done.NextStart(srcKey, MediaChoice.Videos, today, utc) == null,
                "Case A expected video day to stay unchanged when videos were not sent");
        }

        // Case B: same, with a photo skipped before sealing -> ActiveRun.PhotosLeftOut persisted -> neither moves.
        {
            string folder = Path.Combine(parentRoot, "sealed-skipped-photos");
            Directory.CreateDirectory(folder);
            byte[] okBytes = [.. jpegHeader, 22];
            byte[] goneBytes = [.. jpegHeader, 23];
            File.WriteAllBytes(Path.Combine(folder, "ok.jpg"), okBytes);
            string gonePath = Path.Combine(folder, "gone.jpg");
            File.WriteAllBytes(gonePath, goneBytes);
            var server = new BackgroundQueueSimulated { AlbumId = "alb-sealed-b", Generation = 1, BackgroundImport = true, ProcessingProgress = true };
            using var client = new AlbumClient(server, retryDelay: TimeSpan.Zero);
            var dest = await client.Connect("http://127.0.0.1:8765/");
            var lib = Library.Scan(folder, takeout: false);
            var sel = new Selection(lib, dest);
            foreach (var photo in lib.Photos) sel.Assign(photo, [dest.Info.Members[0]], new DateOnly(2026, 12, 10));
            var store = new StateStore(Path.Combine(parentRoot, "sealed-skipped-state"));
            string srcKey = LastImport.SourceKey(lib.Source, lib.Root);
            store.Save(sel.ExportState());
            var run = LastImportRun.Create(today, "2026-12-10", export: true, media: MediaChoice.Both, sourceKey: srcKey);
            store.BeginRun(dest.Address, dest.Info.AlbumId, dest.Info.Generation, run, today, utc);

            // Delete gone.jpg right before upload so it is skipped while ok.jpg uploads and seals the delivery.
            File.Delete(gonePath);
            using var handoffCts = new CancellationTokenSource();
            var handoff = new CancelOnHandoff(handoffCts);
            try
            {
                await client.SendWithState(sel, "key-b", store, null, handoffCts.Token,
                    runProgress: handoff, pollInterval: TimeSpan.FromMilliseconds(5));
            }
            catch (OperationCanceledException) when (handoff.HandedOff) { }

            var mid = store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!;
            Check(mid.ProcessingOnAlbum && mid.ActiveRun is { PhotosLeftOut: true },
                "Case B expected skipped photo recorded in ActiveRun.PhotosLeftOut before sealing");
            var followed = await client.FollowDelivery(dest.Address, store, null, null, CancellationToken.None, TimeSpan.FromMilliseconds(5));
            store.FinishRun(dest.Address, dest.Info.AlbumId, dest.Info.Generation,
                photosLeftOut: followed.Summary.UnresolvedFailures > 0 || followed.Skipped.Length > 0,
                videosLeftOut: false,
                videosCompleted: false);
            var done = store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!;
            Check(done.NextStart(srcKey, MediaChoice.Photos, today, utc) == null,
                "Case B expected photo day NOT to move when a photo was skipped before sealing");
            Check(done.NextStart(srcKey, MediaChoice.Videos, today, utc) == null,
                "Case B expected video day NOT to move when videos were not sent");
        }
    }

    private static async Task CheckRefusedFilesDontHoldDay(string parentRoot)
    {
        var utc = TimeZoneInfo.Utc;
        const string today = "2026-12-15";
        byte[] jpegHeader = [0xFF, 0xD8, 0xFF, 0xD9];

        // 1 & 2. Photos: one unusable photo and two good ones.
        //        First import holds the day; second import moves it; background handoff + FollowDelivery keeps EarlierRefused.
        {
            string folder = Path.Combine(parentRoot, "refused-photos");
            Directory.CreateDirectory(folder);
            byte[] badBytes = [.. jpegHeader, 41];
            byte[] good1Bytes = [.. jpegHeader, 42];
            byte[] good2Bytes = [.. jpegHeader, 43];
            File.WriteAllBytes(Path.Combine(folder, "bad.jpg"), badBytes);
            File.WriteAllBytes(Path.Combine(folder, "good1.jpg"), good1Bytes);
            File.WriteAllBytes(Path.Combine(folder, "good2.jpg"), good2Bytes);

            var server = new BackgroundQueueSimulated { AlbumId = "alb-refused-p", Generation = 1, BackgroundImport = true, ProcessingProgress = true };
            using var client = new AlbumClient(server, retryDelay: TimeSpan.Zero);
            var dest = await client.Connect("http://127.0.0.1:8765/");
            var lib = Library.Scan(folder, takeout: false);
            var sel = new Selection(lib, dest);
            foreach (var p in lib.Photos) sel.Assign(p, [dest.Info.Members[0]], new DateOnly(2026, 12, 10));
            string libId = lib.LibraryId("key-refused");
            string badId = Library.Digest(libId + "\n" + lib.Photos.Single(p => p.Relative == "bad.jpg").Relative);
            server.SettledFileStatuses[badId] = "error";
            server.PermanentlyUnusableIds.Add(badId);

            var store = new StateStore(Path.Combine(parentRoot, "refused-photos-state"));
            string srcKey = LastImport.SourceKey(lib.Source, lib.Root);
            store.Save(sel.ExportState());

            // First import: unusable photo fails for the first time -> day stays.
            store.BeginRun(dest.Address, dest.Info.AlbumId, dest.Info.Generation,
                LastImportRun.Create(today, "2026-12-10", export: true, media: MediaChoice.Photos, sourceKey: srcKey), today, utc);
            var out1 = await client.SendWithState(sel, "key-refused", store, null, CancellationToken.None, pollInterval: TimeSpan.FromMilliseconds(5));
            Check(out1.Summary == new Summary(2, 0, 0, 1) && out1.Summary.UnresolvedFailures == 1 && server.TotalUploads == 3,
                $"first import expected Summary(2,0,0,1) with 3 uploads, got {out1.Summary} ({server.TotalUploads} uploads)");
            store.FinishRun(dest.Address, dest.Info.AlbumId, dest.Info.Generation,
                photosLeftOut: out1.Summary.UnresolvedFailures > 0 || out1.Skipped.Length > 0, videosLeftOut: false);
            Check(store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!.NextStart(srcKey, MediaChoice.Photos, today, utc) == null,
                "first import with an unusable photo must hold the photo day");

            // Second import: album reports bad.jpg in /api/import/known refused -> not re-uploaded, day moves.
            store.BeginRun(dest.Address, dest.Info.AlbumId, dest.Info.Generation,
                LastImportRun.Create(today, "2026-12-10", export: true, media: MediaChoice.Photos, sourceKey: srcKey), today, utc);
            var out2 = await client.SendWithState(sel, "key-refused", store, null, CancellationToken.None, pollInterval: TimeSpan.FromMilliseconds(5));
            Check(out2.Summary == new Summary(0, 2, 0, 1, Refused: 1) && out2.Summary.UnresolvedFailures == 0 && server.TotalUploads == 3,
                $"second import expected Summary(0,2,0,1,Refused:1) without re-upload, got {out2.Summary} ({server.TotalUploads} uploads)");
            store.FinishRun(dest.Address, dest.Info.AlbumId, dest.Info.Generation,
                photosLeftOut: out2.Summary.UnresolvedFailures > 0 || out2.Skipped.Length > 0, videosLeftOut: false);
            Check(store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!.NextStart(srcKey, MediaChoice.Photos, today, utc) == new DateOnly(2026, 12, 10),
                "second import must move the photo day when only a previously refused photo failed");

            // Third import: previously refused photo + new good photo, closed after handoff and followed via FollowDelivery -> day moves.
            byte[] good3Bytes = [.. jpegHeader, 44];
            File.WriteAllBytes(Path.Combine(folder, "good3.jpg"), good3Bytes);
            var lib3 = Library.Scan(folder, takeout: false);
            var sel3 = new Selection(lib3, dest);
            foreach (var p in lib3.Photos) sel3.Assign(p, [dest.Info.Members[0]], new DateOnly(2026, 12, 12));
            store.BeginRun(dest.Address, dest.Info.AlbumId, dest.Info.Generation,
                LastImportRun.Create(today, "2026-12-12", export: true, media: MediaChoice.Photos, sourceKey: srcKey), today, utc);
            using var handoffCts = new CancellationTokenSource();
            var handoff = new CancelOnHandoff(handoffCts);
            try
            {
                await client.SendWithState(sel3, "key-refused", store, null, handoffCts.Token,
                    runProgress: handoff, pollInterval: TimeSpan.FromMilliseconds(5));
            }
            catch (OperationCanceledException) when (handoff.HandedOff) { }

            var mid = store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!;
            Check(mid.ProcessingOnAlbum && mid.ActiveRun is { PhotosLeftOut: false } && mid.Delivery is { EarlierRefused: 1 },
                "previously refused photo must persist EarlierRefused without setting ActiveRun.PhotosLeftOut");
            var followed = await client.FollowDelivery(dest.Address, store, null, null, CancellationToken.None, TimeSpan.FromMilliseconds(5));
            Check(followed.Summary == new Summary(1, 2, 0, 1, Refused: 1) && followed.Summary.UnresolvedFailures == 0 && server.TotalUploads == 4,
                $"FollowDelivery expected Summary(1,2,0,1,Refused:1), got {followed.Summary}");
            store.FinishRun(dest.Address, dest.Info.AlbumId, dest.Info.Generation,
                photosLeftOut: followed.Summary.UnresolvedFailures > 0 || followed.Skipped.Length > 0, videosLeftOut: false);
            Check(store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!.NextStart(srcKey, MediaChoice.Photos, today, utc) == new DateOnly(2026, 12, 12),
                "FollowDelivery with only a previously refused failure must move the photo day");
        }

        // A camera that starts counting again: another photo under a name that the album had before is sent, not skipped.
        {
            string folder = Path.Combine(parentRoot, "same-name-photos");
            Directory.CreateDirectory(folder);
            string file = Path.Combine(folder, "DSC_0001.jpg");
            File.WriteAllBytes(file, [.. jpegHeader, 51]);
            File.SetLastWriteTimeUtc(file, new DateTime(2026, 12, 10, 9, 0, 0, DateTimeKind.Utc));

            var server = new BackgroundQueueSimulated { AlbumId = "alb-same-name", Generation = 1, BackgroundImport = true, ProcessingProgress = true };
            using var client = new AlbumClient(server, retryDelay: TimeSpan.Zero);
            var dest = await client.Connect("http://127.0.0.1:8765/");
            var store = new StateStore(Path.Combine(parentRoot, "same-name-state"));
            async Task<Summary> Import()
            {
                var lib = Library.Scan(folder, takeout: false);
                var sel = new Selection(lib, dest);
                foreach (var p in lib.Photos) sel.Assign(p, [dest.Info.Members[0]], new DateOnly(2026, 12, 10));
                return (await client.SendWithState(sel, "key-same-name", store, null, CancellationToken.None, pollInterval: TimeSpan.FromMilliseconds(5))).Summary;
            }

            Check(await Import() == new Summary(1, 0, 0, 0) && server.TotalUploads == 1, "the first DSC_0001 must be sent");
            Check(await Import() == new Summary(0, 1, 0, 0) && server.TotalUploads == 1, "the same DSC_0001 must not be sent again");
            File.WriteAllBytes(file, [.. jpegHeader, 52]);
            File.SetLastWriteTimeUtc(file, new DateTime(2026, 12, 12, 9, 0, 0, DateTimeKind.Utc));
            var another = await Import();
            Check(another == new Summary(1, 0, 0, 0) && server.TotalUploads == 2, $"another photo named DSC_0001 must be sent, got {another} ({server.TotalUploads} uploads)");
        }

        // 3. A photo that failed for another reason (not in refused) still holds the day on the next import.
        {
            string folder = Path.Combine(parentRoot, "transient-error-photos");
            Directory.CreateDirectory(folder);
            byte[] errBytes = [.. jpegHeader, 45];
            byte[] ok1Bytes = [.. jpegHeader, 46];
            byte[] ok2Bytes = [.. jpegHeader, 47];
            File.WriteAllBytes(Path.Combine(folder, "err.jpg"), errBytes);
            File.WriteAllBytes(Path.Combine(folder, "ok1.jpg"), ok1Bytes);
            File.WriteAllBytes(Path.Combine(folder, "ok2.jpg"), ok2Bytes);

            var server = new BackgroundQueueSimulated { AlbumId = "alb-err-p", Generation = 1, BackgroundImport = true, ProcessingProgress = true };
            using var client = new AlbumClient(server, retryDelay: TimeSpan.Zero);
            var dest = await client.Connect("http://127.0.0.1:8765/");
            var lib = Library.Scan(folder, takeout: false);
            var sel = new Selection(lib, dest);
            foreach (var p in lib.Photos) sel.Assign(p, [dest.Info.Members[0]], new DateOnly(2026, 12, 10));
            string errId = Library.Digest(lib.LibraryId("key-err") + "\n" + lib.Photos.Single(p => p.Relative == "err.jpg").Relative);
            server.SettledFileStatuses[errId] = "error"; // not in PermanentlyUnusableIds

            var store = new StateStore(Path.Combine(parentRoot, "transient-error-state"));
            string srcKey = LastImport.SourceKey(lib.Source, lib.Root);
            store.Save(sel.ExportState());

            for (int attempt = 1; attempt <= 2; attempt++)
            {
                store.BeginRun(dest.Address, dest.Info.AlbumId, dest.Info.Generation,
                    LastImportRun.Create(today, "2026-12-10", export: true, media: MediaChoice.Photos, sourceKey: srcKey), today, utc);
                var result = await client.SendWithState(sel, "key-err", store, null, CancellationToken.None, pollInterval: TimeSpan.FromMilliseconds(5));
                Check(result.Summary.Failed == 1 && result.Summary.Refused == 0 && result.Summary.UnresolvedFailures == 1,
                    $"non-refused failure attempt {attempt} expected Failed=1 Refused=0, got {result.Summary}");
                store.FinishRun(dest.Address, dest.Info.AlbumId, dest.Info.Generation,
                    photosLeftOut: result.Summary.UnresolvedFailures > 0 || result.Skipped.Length > 0, videosLeftOut: false);
                Check(store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!.NextStart(srcKey, MediaChoice.Photos, today, utc) == null,
                    $"non-refused failure attempt {attempt} must still hold the photo day");
            }
            Check(server.TotalUploads == 4, $"non-refused photo must be retried on second import, got {server.TotalUploads} uploads");
        }

        // 4. Videos: one unusable video and two good ones -> first import holds video day, second moves it.
        {
            string folder = Path.Combine(parentRoot, "refused-videos");
            Directory.CreateDirectory(folder);
            File.WriteAllBytes(Path.Combine(folder, "bad.mov"), VideoChecks.Clip(201, 20_000, 4.5, "2026-12-10"));
            File.WriteAllBytes(Path.Combine(folder, "good1.mov"), VideoChecks.Clip(202, 20_000, 4.5, "2026-12-10"));
            File.WriteAllBytes(Path.Combine(folder, "good2.mov"), VideoChecks.Clip(203, 20_000, 4.5, "2026-12-10"));

            var server = new VideoAlbum { Background = true, Results = ["error", "ready", "ready"] };
            using var client = new AlbumClient(server, retryDelay: TimeSpan.Zero);
            var album = await client.Connect("http://127.0.0.1:8765/");
            var limits = (await client.AskVideos(album)).Limits!;
            var lib = Library.Scan(folder, takeout: false, videos: true);
            var sel = new Selection(lib, AlbumClient.ForVideos(album, limits));
            foreach (var v in lib.Photos) sel.Assign(v, [album.Info.Members[0]]);

            var store = new StateStore(Path.Combine(parentRoot, "refused-videos-state"));
            string srcKey = LastImport.SourceKey(lib.Source, lib.Root);
            store.Save(sel.ExportState());

            store.BeginRun(album.Address, album.Info.AlbumId, album.Info.Generation,
                LastImportRun.Create(today, "2026-12-10", export: true, media: MediaChoice.Videos, sourceKey: srcKey), today, utc);
            var vOut1 = await client.SendVideos(sel, "key-v", store, pollInterval: TimeSpan.Zero);
            Check(vOut1.Summary == new Summary(2, 0, 0, 1) && vOut1.Summary.UnresolvedFailures == 1,
                $"first video import expected Summary(2,0,0,1), got {vOut1.Summary}");
            store.FinishRun(album.Address, album.Info.AlbumId, album.Info.Generation,
                photosLeftOut: false, videosLeftOut: vOut1.Summary.UnresolvedFailures > 0 || vOut1.Skipped.Length > 0 || vOut1.Stopped != null);
            Check(store.Load(album.Address, album.Info.AlbumId, album.Info.Generation)!.NextStart(srcKey, MediaChoice.Videos, today, utc) == null,
                "first video import with an unusable video must hold the video day");

            store.BeginRun(album.Address, album.Info.AlbumId, album.Info.Generation,
                LastImportRun.Create(today, "2026-12-10", export: true, media: MediaChoice.Videos, sourceKey: srcKey), today, utc);
            var vOut2 = await client.SendVideos(sel, "key-v", store, pollInterval: TimeSpan.Zero);
            Check(vOut2.Summary == new Summary(0, 2, 0, 1, Refused: 1) && vOut2.Summary.UnresolvedFailures == 0 && server.Batches == 3,
                $"second video import expected Summary(0,2,0,1,Refused:1) without resend, got {vOut2.Summary}");
            store.FinishRun(album.Address, album.Info.AlbumId, album.Info.Generation,
                photosLeftOut: false, videosLeftOut: vOut2.Summary.UnresolvedFailures > 0 || vOut2.Skipped.Length > 0 || vOut2.Stopped != null);
            Check(store.Load(album.Address, album.Info.AlbumId, album.Info.Generation)!.NextStart(srcKey, MediaChoice.Videos, today, utc) == new DateOnly(2026, 12, 10),
                "second video import must move the video day when only a previously refused video failed");
        }
    }

    private static void CheckExportCaptureDay(string parentRoot)
    {
        string folder = Path.Combine(parentRoot, "last-import-export");
        Directory.CreateDirectory(folder);
        byte[] minimalJpeg = [0xFF, 0xD8, 0xFF, 0xD9];
        byte tag = 1;
        void Add(string name, DateTimeOffset? taken)
        {
            // Distinct trailing byte so intra-export SHA-256 deduplication treats each fixture as its own photo.
            byte[] bytes = [.. minimalJpeg, tag++];
            File.WriteAllBytes(Path.Combine(folder, name), bytes);
            if (taken is { } t)
            {
                File.WriteAllText(Path.Combine(folder, name + ".json"),
                    JsonSerializer.Serialize(new { photoTakenTime = new { timestamp = t.ToUnixTimeSeconds().ToString() } }),
                    Encoding.UTF8);
            }
        }
        Add("good.jpg", new DateTimeOffset(2026, 12, 10, 12, 0, 0, TimeSpan.Zero));
        Add("future.jpg", new DateTimeOffset(2031, 1, 1, 12, 0, 0, TimeSpan.Zero));
        Add("nodate.jpg", null);

        var lib = Library.Scan(folder, takeout: true);
        var dest = new Destination(new Uri("http://127.0.0.1:8765/"),
            new AlbumInfo(2, "Sample", [], AlbumId: "a1", Generation: 1, Scans: true),
            new Limits(true, true, true, 40_000_000, 100, ["JPEG"]));
        var sel = new Selection(lib, dest);
        sel.SetTimeZone(TimeZoneInfo.Utc);
        Check(sel.NewestCaptureDay(new DateOnly(2026, 12, 15)) == new DateOnly(2026, 12, 10),
            "export ignores future camera clock and takes newest valid capture day");
        Check(sel.NewestCaptureDay(new DateOnly(2026, 12, 9)) == null,
            "export with only dates after read day has no usable day");
        sel.SetScans(true, 1985);
        Check(sel.NewestCaptureDay(new DateOnly(2026, 12, 15)) == null,
            "scans mode ignores file capture dates");
    }

    private static string FindFixture()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir != null)
        {
            string path = Path.Combine(dir.FullName, "Fixtures", "LastImport.json");
            if (File.Exists(path)) return path;
            dir = dir.Parent;
        }
        throw new FileNotFoundException("Could not locate Fixtures/LastImport.json.");
    }
}
