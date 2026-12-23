using System.Text;
using System.Text.Json;
using OurDays.Import;
using static CheckHelpers;

/// Checks the shared Fixtures/LastImport.json table (same 43 cases as Mac) plus real Windows StateStore files.
static class LastImportChecks
{
    private sealed record TableDays(string? Photos, string? Videos);
    private sealed record TableRun(
        string Read,
        string? Newest,
        string? Start,
        string? End,
        bool? Export,
        bool? Finished,
        string Media,
        string[]? LeftOut);
    private sealed record AfterCase(string Id, TableDays Before, TableRun Import, TableDays After);
    private sealed record ProposalCase(string Id, TableDays Days, string Media, string Today, string? Start);
    private sealed record OlderCase(string Id, string[] Known, string? End, bool? Failed, bool? Unfinished, string Today, string? Day);
    private sealed record PeopleCase(string Id, Dictionary<string, string>? Then, Dictionary<string, string> Now, bool Older);
    private sealed record Part<T>(T[] Cases);
    private sealed record Table(Part<AfterCase> After, Part<ProposalCase> Proposal, Part<OlderCase> OlderHistory, Part<PeopleCase> People);

    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    internal static void Run(string parentRoot)
    {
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
                    videosLeftOut: r.LeftOut?.Contains("videos") == true);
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

        CheckHistoryPersistence(parentRoot);
        CheckExportCaptureDay(parentRoot);

        int total = table.After.Cases.Length + table.Proposal.Cases.Length
            + table.OlderHistory.Cases.Length + table.People.Cases.Length;
        Console.WriteLine($"Windows last-import passed: {total} shared cases, older history, stopped/resumed runs, per-source/per-album days, restore and export clock.");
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
