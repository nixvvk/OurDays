using System.Buffers.Binary;
using System.IO.Compression;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using OurDays.Import;

static void Check(bool success, string description)
{
    if (!success) throw new Exception(description);
}

var pacific = TimeZoneInfo.FindSystemTimeZoneById(OperatingSystem.IsWindows() ? "Pacific Standard Time" : "America/Los_Angeles");

static async Task Refused(Func<Task> action, string message)
{
    try { await action(); }
    catch (ImportProblem) { return; }
    throw new Exception(message);
}

if (args.Length == 2)
{
    using var real = new AlbumClient();
    var album = await real.Connect($"http://127.0.0.1:{int.Parse(args[0])}");
    Check(album.Info.Album == "Paper Coast", "wrong fixture album");
    var takeout = new Selection(Library.Scan(args[1], true), album);
    takeout.Rules["Iv"].Include = album.Info.Members.Single(m => m.Matches("Iv"));
    takeout.Rules["Kit"].KeepOut = true;
    takeout.ApplyRules();
    takeout.SetTimeZone(pacific);
    Check(takeout.Count == 1 && takeout.Blocked == 1, "joint photo veto");
    var folder = new Selection(Library.Scan(args[1], false), album);
    folder.Assign(folder.Library.Photos.Single(p => p.Relative == "frame-4.png"),
        [album.Info.Members.Single(m => m.Kind == "pet")], new DateOnly(2026, 9, 5));
    foreach (var review in new[] { takeout, folder })
    {
        await real.Compare(review, "test");
        Check(review.Known == 0, "new source has no matching import");
        Check(await real.Send(review, "test", null, default) == new Summary(1, 0, 0, 0), "real upload");
        await real.Compare(review, "test");
        Check(review.Known == 1, "finished import matches in preview");
        Check(await real.Send(review, "test", null, default) == new Summary(0, 1, 0, 0), "repeat import");
    }
    Console.WriteLine("Both sources passed v2 import and replay.");
    return;
}

if (args.Length == 5 && args[0] == "--video-service")
{
    await VideoServiceCheck.Run(int.Parse(args[1]), args[2], args[3], args[4]);
    return;
}

foreach (var url in new[] { "https://album.test", "http://10.2.3.4:8000", "http://172.31.0.1", "http://127.0.0.1:8080/" })
    Check(AlbumClient.Origin(url).Port > 0, "valid origin");
foreach (var url in new[] { "http://album.test", "http://172.32.0.1", "http://8.8.8.8", "http://127.1", "http://2130706433",
    "file:///C:/", "https://user@album.test", "https://album.test/a/..", "https://album.test?q", "https://album.test#fragment" })
    await Refused(() => Task.FromResult(AlbumClient.Origin(url)), "unsafe origin");

var root = Directory.CreateTempSubdirectory("ourdays-check-");
try
{
    int fileSeq = 0;
    void Write(string name, string? contents = null) => File.WriteAllText(Path.Combine(root.FullName, name), contents ?? $"image-{++fileSeq:D4}");
    string valid = """
    {"people":[{"name":"Sky"},{"name":" sky "},null],"photoTakenTime":{"timestamp":"120"},
     "geoData":{"latitude":0,"longitude":0},"geoDataExif":{"latitude":0,"longitude":1}}
    """;
    var prefix = new string('x', 46);
    var pairs = new[] { ("a.jpg", "a.jpg.json"), ("a.png", "a.png.supplemental-metadata.json"),
        ("b(1).jpg", "b.jpg(1).json"), ("b(2).jpg", "b.jpg.supplemental-metadata(2).json"),
        ("c-edited.jpg", "c.jpg.json"), (new string('y', 53) + ".jpg", new string('y', 46) + ".json"),
        ("trêe-🏝️-photo-20260124121312.png", "trêe-🏝️-photo-20260124121312.png.supplemental-metadata"[..46] + ".json") };
    foreach (var (photo, json) in pairs) { Write(photo); Write(json, valid); }
    Write("blocked.jpg");
    Write("blocked.jpg.json", """{"people":[{"name":"Sky"},{"name":"Oak"}]}""");
    Write(prefix + "1.jpg"); Write(prefix + "2.jpg"); Write(prefix + ".json", valid);
    Write("bad.jpg"); Write("bad.jpg.json", "{");
    Write("tied.jpg"); Write("tied.jpg.json", valid); Write("tied.jpg.supplemental-metadata.json", "{}");
    Write("Screenshot 15.png"); Write("Знімок екрана 15.png"); Write("Скриншот 15.png");
    Write(".hidden.png"); Write("movie.mov");
    Directory.CreateDirectory(Path.Combine(root.FullName, "nested"));
    Write("nested/a.jpg");
    if (!OperatingSystem.IsWindows())
    {
        // An unreadable directory makes a Takeout export incomplete. Exercise
        // that case separately, then test automatic selection on a complete export.
        var link = Directory.CreateSymbolicLink(Path.Combine(root.FullName, "loop"), root.FullName);
        try
        {
            var linked = Library.Scan(root.FullName, true);
            Check(linked.IncompleteTakeout && linked.CopiesNotRead == 1, "do not follow a linked directory");
            Check(linked.Photos.Count == pairs.Length + 6, "linked photos are not read twice");
        }
        finally { link.Delete(); }
    }

    var library = Library.Scan(root.FullName, true);
    Photo Find(string relative) => library.Photos.Single(p => p.Relative == relative);
    Check(library.Photos.Count == pairs.Length + 6, "hidden, screenshot and link rules");
    foreach (var pair in pairs)
    {
        var meta = Find(pair.Item1).Data;
        Check(meta.Status == Match.Matched && meta.People.SequenceEqual(["Sky"]) && meta.Location == "0,1" &&
            meta.TakenAt == DateTimeOffset.FromUnixTimeSeconds(120), "sidecar variant " + pair.Item1);
    }
    Check(library.Photos.Count(p => p.Data.Status == Match.Ambiguous) == 3, "ties");
    Check(Find("bad.jpg").Data.Status == Match.Invalid && Find(Path.Combine("nested", "a.jpg")).Data.Status == Match.Missing,
        "do not borrow a different folder's metadata");
    Check(!library.Counts().Contains("Sky") && !library.Counts().Contains("jpg") && !library.Counts().Contains(root.Name), "counts only");

    var handler = new Simulated();
    using var client = new AlbumClient(handler);
    var album = await client.Connect("https://album.test");
    var review = new Selection(library, album);
    Check(review.Count == 0 && handler.Writes == 0, "private by default");
    var first = Find("a.jpg");
    Check(review.DateHint(first) == TimeZoneInfo.ConvertTime(DateTimeOffset.FromUnixTimeSeconds(120), TimeZoneInfo.Local)
        .ToString("yyyy-MM-dd'T'HH:mm:sszzz", System.Globalization.CultureInfo.InvariantCulture), "PC time zone by default");
    review.SetTimeZone(pacific);
    Check(review.DateHint(first) == "1969-12-31T16:02:00-08:00", "previous year in the west");
    var east = TimeZoneInfo.CreateCustomTimeZone("Test East", TimeSpan.FromMinutes(345), "Test East", "Test East");
    var trip = Find("a.png");
    review.SetTimeZone(trip, east);
    Check(review.DateHint(trip) == "1970-01-01T05:47:00+05:45" && review.DateHint(first) == "1969-12-31T16:02:00-08:00"
        && review.Count == 0, "a trip override leaves other photos and selection unchanged");
    review.SetTimeZone(pacific);
    Check(review.DateHint(trip) == review.DateHint(first), "whole import replaces trip choices");
    // Both instants read 01:30 on this coast when daylight saving ends.
    Photo AtHour(int hour) => first with { Data = first.Data with {
        TakenAt = new DateTimeOffset(2026, 11, 1, hour, 30, 0, TimeSpan.Zero) } };
    Check(review.DateHint(AtHour(8)) == "2026-11-01T01:30:00-07:00" &&
        review.DateHint(AtHour(9)) == "2026-11-01T01:30:00-08:00", "offset follows capture instant");
    Check(review.DateHint(Find("bad.jpg")) == null, "no invented date");
    var late = new DateTimeOffset(2026, 12, 31, 23, 50, 0, TimeSpan.Zero);
    Write("newyear.png");
    Write("newyear.png.json", JsonSerializer.Serialize(new { photoTakenTime = new { timestamp = late.ToUnixTimeSeconds() } }));
    var holiday = new Selection(Library.Scan(root.FullName, true), album);
    var midnight = holiday.Library.Photos.Single(p => p.Relative == "newyear.png");
    holiday.SetTimeZone(east);
    Check(holiday.DateHint(midnight) == "2027-01-01T05:35:00+05:45", "next year in the east");
    var member = album.Info.Members.Single();
    review.Rules["Sky"].Include = member;
    review.Rules["Oak"].KeepOut = true;
    review.ApplyRules();
    Check(review.Count == pairs.Length && review.Blocked == 1, "automatic suggestions");
    await Refused(() => { review.Assign(Find("blocked.jpg"), [member]); return Task.CompletedTask; }, "manual bypass");
    var plain = new Selection(Library.Scan(root.FullName, false), album);
    Check(plain.Rules.Count == 0 && plain.Count == 0, "ordinary folder ignores JSON");
    plain.Assign(plain.Library.Photos[0], [member], new DateOnly(2026, 5, 6));
    plain.SetTimeZone(east);
    Check(plain.DateHint(plain.Library.Photos[0]) == "2026-05-06T12:00:00", "keep manual date at noon");
    plain.Remove(plain.Library.Photos[0]);
    Check(plain.Count == 0, "deselect");

    var preview = new Simulated();
    using var checker = new AlbumClient(preview);
    Check(review.Known == null && review.StillToCheck == pairs.Length, "no local answer");
    await Refused(() => checker.Compare(plain, "salt"), "empty selection produced a count");
    Check(plain.Known == null && preview.Writes == 0, "empty selection contacted the album");
    await checker.Compare(review, "salt");
    Check(review.Known == 0 && review.StillToCheck == 0 && preview.Pages.SequenceEqual([pairs.Length]),
        "complete zero only after checking all selected photos");
    preview.KnownReply = ids => new { known = ids.Take(2) };
    await checker.Compare(review, "salt");
    Check(review.Known == 2 && review.StillToCheck == 0, "matched records");
    var other = new Selection(library, await checker.Connect("https://other.invalid"));
    other.Assign(first, [member]);
    Check(other.Known == null && other.StillToCheck == 1, "a different album inherited a count");
    review.Remove(first);
    Check(review.Known == null && review.StillToCheck == pairs.Length - 1, "stale after editing selection");
    review.ApplyRules();
    await checker.Compare(review, "salt");
    preview.KnownReply = _ => throw new HttpRequestException();
    try { await checker.Compare(review, "salt"); throw new Exception("accepted offline check"); }
    catch (HttpRequestException) { }
    Check(review.Known == null && review.StillToCheck == pairs.Length, "offline check retained an old count");

    preview.KnownReply = ids => new { known = new[] { ids[0], ids[0] } };
    await Refused(() => checker.Compare(review, "salt"), "duplicate IDs");
    preview.KnownReply = _ => new { known = new[] { "other" } };
    await Refused(() => checker.Compare(review, "salt"), "unexpected ID");
    preview.KnownReply = _ => new { };
    await Refused(() => checker.Compare(review, "salt"), "missing known array");
    Check(review.Known == null, "malformed response produced a count");
    preview.AlbumName = "Changed";
    int before = preview.Writes;
    await Refused(() => checker.Compare(review, "salt"), "changed destination");
    Check(preview.Writes == before && review.Known == null, "shared IDs with changed album");
    preview.AlbumName = "Demo";

    var large = root.CreateSubdirectory("many");
    for (int i = 0; i < 2001; i++) File.WriteAllText(Path.Combine(large.FullName, $"{i}.jpg"), "image");
    var many = new Selection(Library.Scan(large.FullName, false), album);
    foreach (var photo in many.Library.Photos) many.Assign(photo, [member]);
    int pageStart = preview.Pages.Count;
    preview.KnownReply = ids => ids.Length == 2000 ? new { known = ids.Take(3) } : throw new HttpRequestException();
    try { await checker.Compare(many, "salt"); throw new Exception("accepted partial check"); }
    catch (HttpRequestException) { }
    Check(preview.Pages.Skip(pageStart).SequenceEqual([2000, 1]) && many.Known == null && many.StillToCheck == 2001,
        "failure on second page exposed partial results");
    using var interrupted = new CancellationTokenSource();
    preview.KnownReply = ids => { interrupted.Cancel(); return new { known = ids }; };
    try { await checker.Compare(review, "salt", interrupted.Token); throw new Exception("ignored preview cancellation"); }
    catch (OperationCanceledException) { }
    Check(review.Known == null, "cancelled check produced a count");
    preview.KnownReply = ids => new { known = ids };
    await checker.Compare(many, "salt");
    Check(many.Known == 2001 && many.StillToCheck == 0, "all pages counted");
    Check(preview.Writes == preview.Pages.Count && preview.Uploads == 0 && preview.Batches == 0,
        "preview may only post import metadata");
    large.Delete(true);

    Write("a.jpg.json", "{}");
    before = preview.Writes;
    await Refused(() => checker.Compare(review, "salt"), "stale preview sidecar");
    Check(preview.Writes == before && review.Known == null, "shared IDs despite changed sidecar");
    await Refused(() => client.Send(review, "salt", null, default), "stale preview");
    Check(handler.Writes == 0, "changed selection contacted server");
    Write("a.jpg.json", valid);
    handler.Redirect = true;
    await Refused(() => client.Connect("https://album.test"), "redirect");
    handler.Redirect = false;
    using var cancel = new CancellationTokenSource();
    handler.KnownReply = ids => new { known = ids };
    await client.Compare(review, "salt");
    Check(review.Known == pairs.Length, "complete preview");
    handler.KnownReply = null; // Send must ask again, even if the preview found everything.
    handler.AfterFirst = cancel.Cancel;
    try { await client.Send(review, "salt", null, cancel.Token); throw new Exception("Stop ignored"); }
    catch (OperationCanceledException) { }
    var result = await client.Send(review, "salt", null, default);
    Check(result == new Summary(pairs.Length, 0, 0, 0) && handler.Uploads == pairs.Length &&
        handler.Batches == 4 && handler.Polls >= 4, "bounded batches, polling, stop and resume");

    // Test the two deadlines without waiting for production timeouts.
    var slow = new Simulated { DelayInfo = true };
    using var limited = new AlbumClient(slow, TimeSpan.FromMilliseconds(150), TimeSpan.FromSeconds(1));
    try { await limited.Connect("https://album.test"); throw new Exception("missing control timeout"); }
    catch (ImportProblem p) when (p.Message.Contains("too long to reply")) { }
    slow.DelayInfo = false;
    slow.FirstFileDelay = TimeSpan.FromSeconds(5);
    try { await limited.Send(review, "salt", null, default); throw new Exception("missing upload timeout"); }
    catch (ImportProblem p) when (p.Message.Contains("upload timed out")) { }
    Check(slow.Uploads == 0 && slow.Batches == 1, "failed upload left an open batch");
    slow.FirstFileDelay = TimeSpan.FromMilliseconds(300);
    var resumed = await limited.Send(review, "salt", null, default);
    Check(resumed == result && slow.Uploads == pairs.Length && slow.Batches == 4,
        "slow original uses longer deadline and resumes without an extra batch");
    Console.WriteLine("Windows preview distinguishes zero, matched, stale, malformed, interrupted and offline checks.");
    Console.WriteLine("Separate control and file deadlines, upload timeout and retry passed.");
    Console.WriteLine("Local scan, Takeout time zones, privacy, stale review, batching, stop and resume passed.");

    // P1: atomic per-album state persistence and cross-restart resume (all 6 D3 cases).
    await CheckPersistentResume(root.FullName);
    Console.WriteLine("Persistent per-album state and all six D3 resume cases passed.");

    // P2: resilience (damaged picture, locked file, missing folder, transient network/restart/sleep) + bilingual skip reports.
    await CheckResilience(root.FullName);
    Console.WriteLine("Windows resilience (bad file, file in use, missing folder, disconnect/restart retries) passed.");

    // P3: EXIF capture date reading before send, 30-day start-date suggestion and filtering.
    CheckStartDate(root.FullName);
    Console.WriteLine("Windows start-date EXIF reader, 30-day overlap suggestion and filter passed.");

    // E3: Optional sender selection ("Who is sending these photos?"), persisted per album and sent only when advertised.
    await CheckSender(root.FullName);
    Console.WriteLine("Windows optional sender picker (recordsSenders, persistence, pet rejection, Rather not say) passed.");

    // H5: Album identity & restore generation (4 cases: same album, new album at old address, restored backup, moved address).
    await CheckAlbumIdentity(root.FullName);
    Console.WriteLine("Windows album identity and restore generation (all 4 H5 cases) passed.");

    // I2: Scans of old photos (ignore file dates, send folder year or year unknown, per-subfolder folder names).
    await CheckScansMode(root.FullName);
    Console.WriteLine("Windows scans of old photos (year, year unknown, subfolders, ignored file dates) passed.");

    // W1: Only together with others (shared 20-case table, Takeout + manual folders, persistence, groups).
    await CheckOnlyTogetherAndGroups(root.FullName);
    Console.WriteLine("Windows Only-together rule (shared 20-case table, Takeout, manual folders, legacy state, groups) passed.");

    // W2: Google Takeout ZIP parts (G2 edge cases) and JSON flags (G3 trashed/archived/favorited).
    await CheckTakeoutZipAndFlags(root.FullName);
    Console.WriteLine("Windows Takeout ZIP parts and JSON flags (G2 + G3 edge cases) passed.");

    // W3: Intra-export exact deduplication and cross-PC exact SHA comparison (G4 30-photo bidirectional test).
    await CheckDuplicatesAndResendG4(root.FullName);
    Console.WriteLine("Windows duplicates and cross-PC exact SHA re-send (G4 30-photo bidirectional test) passed.");

    // W4: Takeout with other Google products (Drive, Fit): read only the Google Photos folders, in ZIP parts and extracted folders.
    CheckTakeoutPhotosOnly(root.FullName);
    Console.WriteLine("Windows Takeout reads only Google Photos next to Drive and Fit (ZIP part and extracted folder) passed.");

    // W5: a copy that could not be read may carry a Keep out label (G4), so an incomplete export sends nothing.
    await CheckTakeoutVetoIncomplete(root.FullName);
    Console.WriteLine("Windows Takeout never sends while a copy could not be read (missing part, hidden folder, locked copy, unreadable sidecar) passed.");

    // M1b-W: hidden, archived, and trashed items are skipped by default and never offered or sent.
    await CheckHiddenItemsSkipped(root.FullName);
    Console.WriteLine("Windows hidden-item protection (Takeout trash/archived skipped by default, OS/ZIP hidden flags respected) passed.");

    // W6: HEIC/HEIF (ISO-BMFF), WebP (RIFF), and oversized-APPn JPEG EXIF capture dates + StartDate folder/ZIP filtering.
    CheckHeicWebpAndLargeJpegExif(root.FullName);
    Console.WriteLine("Windows HEIC/HEIF, WebP, and large-APPn JPEG EXIF dates (folder and Takeout ZIP StartDate) passed.");

    // W7: Empty-member album connection (members: []) and "deleted" batch file status in PollBatch/resume.
    await CheckEmptyMemberConnectAndDeletedStatus(root.FullName);
    Console.WriteLine("Windows empty-member album connection and deleted batch status handling passed.");

    // W8: Background import queue (/queue + /runs/status), 5-stage processing progress, recoverHandoff, early close, and blocked/fallback handling.
    await CheckBackgroundQueueAndRecovery(root.FullName);
    Console.WriteLine("Windows background import queue, 5-stage processing progress, durable handoff recovery and blocked/fallback handling passed.");

    // W9: Unlabelled folder & Takeout import (recognize: true) and in-app member creation (POST /api/admin/import/members).
    await CheckUnlabelledImportAndCreateMembers(root.FullName);
    Console.WriteLine("Windows unlabelled folder/Takeout import (recognize: true) and in-app member creation passed.");

    // W10: Windows Dark/Light theme palette contrast, XAML resource hygiene, and #358 handoff follow-ups.
    await CheckWindowsDarkThemeAndHandoffFollowUps(root.FullName);
    Console.WriteLine("Windows Dark/Light theme contrast and background handoff follow-ups passed.");

    await MinimumChecks.Run(root.FullName);
    Console.WriteLine("Windows “At least two” people per photo (rules, memory, resume, videos) passed.");
    await VideoChecks.Run(root.FullName);
    Console.WriteLine("Windows videos: folders, Takeout, pieces, resume, refusals and queue passed.");
    await VideoChoiceChecks.Run(root.FullName);
    Console.WriteLine("Windows “What to import” (photos, videos or both, rules, preview, order) passed.");

    // P4: Real WPF MainWindow walk-through (all 5 steps, mid-import window close, Resume import, second run, Ukrainian).
    if (OperatingSystem.IsWindows())
    {
        await DesktopUiCheck.RunAsync(root.FullName);
        Console.WriteLine("Windows desktop UI walk-through (all 5 steps, mid-import close, resume, repeat, Ukrainian) passed.");
    }
}
finally { root.Delete(true); }

static async Task CheckPersistentResume(string parentRoot)
{
    var stateDir = Path.Combine(parentRoot, "state-store");
    var store = new StateStore(stateDir);
    var albumA = new Uri("https://album-a.test/");
    var albumB = new Uri("https://album-b.test/");
    Check(store.PathFor(albumA) != store.PathFor(albumB), "separate state files per album");
    Check(store.Load(albumA) == null && store.LoadLatestPending() == null, "empty store");

    var seedState = new SavedAlbumState(
        SavedAlbumState.CurrentVersion, albumA.AbsoluteUri, "windows-folder", parentRoot, TimeZoneInfo.Utc.Id,
        [new SavedRule("Sky", "ivy", false)], [new SavedChoice("p1.jpg", ["ivy"], null)], [],
        null, new Dictionary<string, SavedReceipt> { ["old-id"] = new("2026-01-01T00:00:00.000000Z", "confirmed") });
    store.Save(seedState);
    Check(!Directory.EnumerateFiles(stateDir, "*.tmp").Any(), "atomic write leaves no temp files");
    var loaded = store.Load(albumA);
    Check(loaded != null && loaded.Receipts["old-id"].Outcome == "confirmed", "state round-trip");

    File.WriteAllText(store.PathFor(albumB), "{bad json");
    await Refused(() => { store.Load(albumB); return Task.CompletedTask; }, "corrupt state refused");
    File.Delete(store.PathFor(albumB));

    async Task<(string Folder, string StoreDir, ResumeSimulated Server, string[] Ids)> StartInterrupted(
        string name, bool takeout = false)
    {
        var folder = Path.Combine(parentRoot, "p1-" + name);
        var sdir = Path.Combine(parentRoot, "p1-state-" + name);
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "p1.jpg"), "img-1");
        File.WriteAllText(Path.Combine(folder, "p2.jpg"), "img-2");
        File.WriteAllText(Path.Combine(folder, "p3.jpg"), "img-3");
        if (takeout)
        {
            File.WriteAllText(Path.Combine(folder, "p1.jpg.json"), """{"people":[{"name":"Sky"},{"name":"Oak"}]}""");
            File.WriteAllText(Path.Combine(folder, "p2.jpg.json"), """{"people":[{"name":"Sky"}]}""");
            File.WriteAllText(Path.Combine(folder, "p3.jpg.json"), """{"people":[{"name":"Sky"}]}""");
        }
        var server = new ResumeSimulated();
        var st = new StateStore(sdir);
        using var firstClient = new AlbumClient(server);
        var dest = await firstClient.Connect("https://resume.test");
        var lib = Library.Scan(folder, takeout);
        var sel = new Selection(lib, dest);
        var ivy = dest.Info.Members[0];
        if (takeout) { sel.Rules["Sky"].Include = ivy; sel.ApplyRules(); }
        else foreach (var p in lib.Photos) sel.Assign(p, [ivy]);
        // Seed an earlier receipt so we verify history survives every resume case.
        var initial = sel.ExportState() with
        {
            Receipts = new Dictionary<string, SavedReceipt> { ["earlier-photo"] = new("2025-01-01T00:00:00.000000Z", "confirmed") }
        };
        st.Save(initial);

        using var cts = new CancellationTokenSource();
        server.AfterUploads = 1;
        server.OnHitUpload = cts.Cancel;
        try { await firstClient.SendWithState(sel, "win-key", st, null, cts.Token); throw new Exception("interrupt missed"); }
        catch (OperationCanceledException) { }

        var saved = st.Load(dest.Address);
        Check(saved?.Pending != null && saved.Pending.Items.Length == 3,
            name + ": pending batch persisted after interrupt");
        server.OnHitUpload = null;
        return (folder, sdir, server, saved!.Pending!.Items.Select(i => i.Id).ToArray());
    }

    // 1. Nothing changed: new AlbumClient reuses exact same batch & upload IDs without resending p1.
    // Also verify StateStore is written only at batch start and batch end (not after every photo).
    {
        var (folder, sdir, server, ids) = await StartInterrupted("unchanged");
        int writes = 0;
        var st = new StateStore(sdir, protectFile: _ => writes++);
        Check(st.LoadLatestPending()?.Pending != null, "unchanged: LoadLatestPending finds batch");
        using var reopened = new AlbumClient(server);
        var dest = await reopened.Connect("https://resume.test");
        var sel = new Selection(Library.Scan(folder, false), dest);
        sel.RestoreFrom(st.Load(dest.Address)!);
        var outcome = await reopened.SendWithState(sel, "win-key", st, null, default);
        Check(outcome.Summary == new Summary(3, 0, 0, 0) && !outcome.Resume.HasChanges, "unchanged summary");
        Check(server.BatchesCreated == 1 && server.TotalUploads == 3, "unchanged reuses batch and skips received file");
        Check(server.FinishedIds.SetEquals(ids), "unchanged finished exact IDs");
        Check(!OperatingSystem.IsWindows() || writes <= 2, "resumed batch writes state only on batch end");
        var after = st.Load(dest.Address)!;
        Check(after.Pending == null && after.Receipts.ContainsKey("earlier-photo") && after.Receipts.Count == 4,
            "unchanged cleared pending and kept history");
    }

    // 2. Edited file: p2 modified on disk -> left out of old batch, sent in next batch.
    {
        var (folder, sdir, server, ids) = await StartInterrupted("edited");
        File.WriteAllText(Path.Combine(folder, "p2.jpg"), "img-2-edited-version");
        File.SetLastWriteTimeUtc(Path.Combine(folder, "p2.jpg"), DateTime.UtcNow.AddSeconds(5));
        var st = new StateStore(sdir);
        using var reopened = new AlbumClient(server);
        var dest = await reopened.Connect("https://resume.test");
        var sel = new Selection(Library.Scan(folder, false), dest);
        sel.RestoreFrom(st.Load(dest.Address)!);
        var outcome = await reopened.SendWithState(sel, "win-key", st, null, default);
        Check(outcome.Resume.DroppedEdited == 1 && outcome.Resume.Kept == 2, "edited report");
        Check(outcome.Summary == new Summary(3, 0, 0, 0) && server.BatchesCreated == 2, "edited goes into next batch");
        Check(!server.FirstBatchFinishedIds.Contains(ids[1]), "edited omitted from old batch finish");
    }

    // 3. Deleted file: p2 removed from disk -> left out of old batch, p1 and p3 finish.
    {
        var (folder, sdir, server, ids) = await StartInterrupted("deleted");
        File.Delete(Path.Combine(folder, "p2.jpg"));
        var st = new StateStore(sdir);
        using var reopened = new AlbumClient(server);
        var dest = await reopened.Connect("https://resume.test");
        var sel = new Selection(Library.Scan(folder, false), dest);
        sel.RestoreFrom(st.Load(dest.Address)!);
        var outcome = await reopened.SendWithState(sel, "win-key", st, null, default);
        Check(outcome.Resume.DroppedDeleted == 1 && outcome.Resume.Kept == 2, "deleted report");
        Check(outcome.Summary == new Summary(2, 0, 0, 0) && server.BatchesCreated == 1, "deleted finishes remaining");
        Check(!server.FinishedIds.Contains(ids[1]), "deleted omitted from finish");
    }

    // 4. Person removed from choices: p2 unselected -> left out of old batch, p1 and p3 finish.
    {
        var (folder, sdir, server, ids) = await StartInterrupted("removed-choice");
        var st = new StateStore(sdir);
        using var reopened = new AlbumClient(server);
        var dest = await reopened.Connect("https://resume.test");
        var lib = Library.Scan(folder, false);
        var sel = new Selection(lib, dest);
        sel.RestoreFrom(st.Load(dest.Address)!);
        sel.Remove(lib.Photos.Single(p => p.Relative == "p2.jpg"));
        var outcome = await reopened.SendWithState(sel, "win-key", st, null, default);
        Check(outcome.Resume.DroppedChanged == 1 && outcome.Resume.Kept == 2, "choice removed report");
        Check(outcome.Summary == new Summary(2, 0, 0, 0) && !server.FinishedIds.Contains(ids[1]), "unselected omitted");
    }

    // 5. Person now kept out (already received in unfinished batch!): old batch left unfinished, safe photos sent in new batch.
    {
        var (folder, sdir, server, ids) = await StartInterrupted("blocked", takeout: true);
        var st = new StateStore(sdir);
        using var reopened = new AlbumClient(server);
        var dest = await reopened.Connect("https://resume.test");
        var lib = Library.Scan(folder, true);
        var sel = new Selection(lib, dest);
        sel.RestoreFrom(st.Load(dest.Address)!);
        sel.Rules["Oak"].KeepOut = true;
        sel.ApplyRules();
        var outcome = await reopened.SendWithState(sel, "win-key", st, null, default);
        Check(outcome.Resume.DroppedBlocked == 1 && outcome.Resume.BlockedAlreadyReceived == 1, "blocked already received");
        Check(outcome.Resume.Note().Contains("Keep out") && outcome.Resume.Note().Contains("not finished"), "blocked note");
        Check(!server.FinishedBatches.Contains(1.ToString("x32")), "old batch left unfinished when it holds a now-blocked file");
        Check(server.BatchesCreated == 2 && !server.FinishedIds.Contains(ids[0]) && outcome.Summary == new Summary(2, 0, 0, 0),
            "safe photos sent in new batch while blocked photo is never finished");
    }

    // 5b. Similar photo already received in old batch, person corrected before resuming:
    // old batch stays unfinished so the server never marks the old copy known; new batch sends both with corrected members.
    {
        var folder = Path.Combine(parentRoot, "p1-similar-changed");
        var sdir = Path.Combine(parentRoot, "p1-state-similar-changed");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "p1.jpg"), "img-1");
        File.WriteAllText(Path.Combine(folder, "p2.jpg"), "img-2");
        var server = new ResumeSimulated();
        var st = new StateStore(sdir);
        using var firstClient = new AlbumClient(server);
        var dest = await firstClient.Connect("https://resume.test");
        var lib = Library.Scan(folder, false);
        var sel = new Selection(lib, dest);
        var ivy = dest.Info.Members[0];
        var kit = dest.Info.Members[1];
        foreach (var p in lib.Photos) sel.Assign(p, [ivy]);
        st.Save(sel.ExportState());

        // Interrupt after BOTH photos are received, with p2 in status "similar".
        string p2Id = Library.Digest(lib.LibraryId("win-key") + "\np2.jpg");
        server.FileStatusOverrides[p2Id] = "similar";
        using var cts = new CancellationTokenSource();
        server.AfterUploads = 2;
        server.OnHitUpload = cts.Cancel;
        try { await firstClient.SendWithState(sel, "win-key", st, null, cts.Token); throw new Exception("interrupt missed"); }
        catch (OperationCanceledException) { }
        server.OnHitUpload = null;

        // Reopen, correct p2's person to kit, and resume.
        using var reopened = new AlbumClient(server);
        var dest2 = await reopened.Connect("https://resume.test");
        var lib2 = Library.Scan(folder, false);
        var sel2 = new Selection(lib2, dest2);
        sel2.RestoreFrom(st.Load(dest2.Address)!);
        sel2.Assign(lib2.Photos.Single(p => p.Relative == "p2.jpg"), [kit]);
        var outcome = await reopened.SendWithState(sel2, "win-key", st, null, default);

        Check(!server.FinishedBatches.Contains(1.ToString("x32")), "old batch with changed similar file left unfinished");
        Check(server.BatchesCreated == 2 && outcome.Summary == new Summary(2, 0, 0, 0), "both photos finished in new batch");
        Check(server.FinishedMembers.TryGetValue(p2Id, out var members) && members.SequenceEqual(["kit"]),
            "corrected person arrived for similar photo instead of being skipped as known");
    }

    // 7. New photo added to the same folder follows saved rules while earlier manual choices stay intact.
    {
        var folder = Path.Combine(parentRoot, "p1-new-photo");
        var sdir = Path.Combine(parentRoot, "p1-state-new-photo");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "a.jpg"), "img-a");
        File.WriteAllText(Path.Combine(folder, "a.jpg.json"), """{"people":[{"name":"Sky"}]}""");
        File.WriteAllText(Path.Combine(folder, "b.jpg"), "img-b");
        File.WriteAllText(Path.Combine(folder, "b.jpg.json"), """{"people":[{"name":"Sky"}]}""");
        var server = new ResumeSimulated();
        using var client = new AlbumClient(server);
        var dest = await client.Connect("https://resume.test");
        var lib1 = Library.Scan(folder, true);
        var sel1 = new Selection(lib1, dest);
        sel1.Rules["Sky"].Include = dest.Info.Members[0];
        sel1.ApplyRules();
        sel1.Remove(lib1.Photos.Single(p => p.Relative == "a.jpg")); // user manually excluded a.jpg
        var st = new StateStore(sdir);
        st.Save(sel1.ExportState());

        // Later, a new photo c.jpg matching the saved rule is added to the same folder.
        File.WriteAllText(Path.Combine(folder, "c.jpg"), "img-c");
        File.WriteAllText(Path.Combine(folder, "c.jpg.json"), """{"people":[{"name":"Sky"}]}""");
        var lib2 = Library.Scan(folder, true);
        var sel2 = new Selection(lib2, dest);
        sel2.RestoreFrom(st.Load(dest.Address)!);
        Check(sel2.Get(lib2.Photos.Single(p => p.Relative == "a.jpg")) == null, "manual unselect preserved for old photo");
        Check(sel2.Get(lib2.Photos.Single(p => p.Relative == "b.jpg")) != null, "saved selection preserved for old photo");
        Check(sel2.Get(lib2.Photos.Single(p => p.Relative == "c.jpg")) != null, "newly added photo selected by saved rules");
    }

    // 6. All waiting photos gone: old batch not finished, pending cleared, earlier receipts preserved.
    {
        var (folder, sdir, server, _) = await StartInterrupted("all-gone");
        File.Delete(Path.Combine(folder, "p1.jpg"));
        File.Delete(Path.Combine(folder, "p2.jpg"));
        File.Delete(Path.Combine(folder, "p3.jpg"));
        var st = new StateStore(sdir);
        using var reopened = new AlbumClient(server);
        var dest = await reopened.Connect("https://resume.test");
        var sel = new Selection(Library.Scan(folder, false), dest);
        sel.RestoreFrom(st.Load(dest.Address)!);
        var outcome = await reopened.SendWithState(sel, "win-key", st, null, default);
        Check(outcome.Resume.DroppedDeleted == 3 && outcome.Resume.Kept == 0, "all gone report");
        Check(server.FinishCalls == 0 && outcome.Summary == new Summary(0, 0, 0, 0), "no finish on empty batch");
        var after = st.Load(dest.Address)!;
        Check(after.Pending == null && after.Receipts.ContainsKey("earlier-photo"), "history kept when all gone");
    }
}

static async Task CheckResilience(string parentRoot)
{
    // 1a. A file that exceeds the album's size limit before sending is skipped as TooLarge without uploading it.
    {
        var folder = Path.Combine(parentRoot, "p2-too-large");
        var sdir = Path.Combine(parentRoot, "p2-state-too-large");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "a.jpg"), "good-1");
        string bigPath = Path.Combine(folder, "b.jpg");
        File.WriteAllText(bigPath, "small-at-scan");
        File.WriteAllText(Path.Combine(folder, "c.jpg"), "good-2");
        var server = new ResumeSimulated();
        using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5), maxRetries: 2);
        var dest = await client.Connect("https://resilient.test");
        var lib = Library.Scan(folder, false);
        var sel = new Selection(lib, dest);
        foreach (var p in lib.Photos) sel.Assign(p, [dest.Info.Members[0]]);
        // File grows past the album's 5000-byte limit before sending.
        File.WriteAllText(bigPath, new string('x', 5001));
        var outcome = await client.SendWithState(sel, "win-key", new StateStore(sdir), null, default);
        Check(outcome.Summary == new Summary(2, 0, 0, 0) && server.TotalUploads == 2, "oversized file skipped before sending");
        Check(outcome.Skipped.Length == 1 && outcome.Skipped[0].Reason == SkipReason.TooLarge, "too-large skip reason");
        Check(SkippedReport.Format(outcome.Skipped, false).Contains("too large") &&
              SkippedReport.Format(outcome.Skipped, true).Contains("завеликий"), "bilingual too-large report");
    }

    // 1b. HTTP 400 "Upload interrupted" resends once and succeeds.
    {
        var folder = Path.Combine(parentRoot, "p2-interrupted");
        var sdir = Path.Combine(parentRoot, "p2-state-interrupted");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "a.jpg"), "good-1");
        File.WriteAllText(Path.Combine(folder, "b.jpg"), "good-2");
        var server = new ResumeSimulated { InterruptedUploads = 1 };
        using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5), maxRetries: 2);
        var dest = await client.Connect("https://resilient.test");
        var lib = Library.Scan(folder, false);
        var sel = new Selection(lib, dest);
        foreach (var p in lib.Photos) sel.Assign(p, [dest.Info.Members[0]]);
        var outcome = await client.SendWithState(sel, "win-key", new StateStore(sdir), null, default);
        Check(outcome.Summary == new Summary(2, 0, 0, 0) && outcome.Skipped.Length == 0 && server.InterruptedUploads == 0,
            "Upload interrupted 400 resent once and succeeded");
    }

    // 1c. Any other HTTP 400 (such as low disk space) stops the import with the album's own message and keeps the checkpoint.
    {
        var folder = Path.Combine(parentRoot, "p2-low-space");
        var sdir = Path.Combine(parentRoot, "p2-state-low-space");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "a.jpg"), "good-1");
        File.WriteAllText(Path.Combine(folder, "b.jpg"), "triggers-400");
        File.WriteAllText(Path.Combine(folder, "c.jpg"), "good-2");
        var server = new ResumeSimulated
        {
            RejectBody = "triggers-400",
            RejectError = "The server is running low on free space"
        };
        var st = new StateStore(sdir);
        using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5), maxRetries: 2);
        var dest = await client.Connect("https://resilient.test");
        var lib = Library.Scan(folder, false);
        var sel = new Selection(lib, dest);
        foreach (var p in lib.Photos) sel.Assign(p, [dest.Info.Members[0]]);
        try
        {
            await client.SendWithState(sel, "win-key", st, null, default);
            throw new Exception("400 low on free space did not stop import");
        }
        catch (ImportProblem p) when (p.Message == "The server is running low on free space") { }
        Check(server.FinishCalls == 0, "low-space 400 did not finish the batch");
        Check(st.Load(dest.Address)?.Pending != null, "low-space 400 kept checkpoint for Resume");
    }

    // 2. File in use (locked on Windows with FileShare.None; on Unix verify deleted/vanished mid-upload) does not stop batch.
    {
        var folder = Path.Combine(parentRoot, "p2-locked");
        var sdir = Path.Combine(parentRoot, "p2-state-locked");
        Directory.CreateDirectory(folder);
        string p1 = Path.Combine(folder, "a.jpg");
        string p2 = Path.Combine(folder, "b.jpg");
        File.WriteAllText(p1, "good-1");
        File.WriteAllText(p2, "good-2");
        var server = new ResumeSimulated();
        using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5), maxRetries: 2);
        var dest = await client.Connect("https://resilient.test");
        var lib = Library.Scan(folder, false);
        var sel = new Selection(lib, dest);
        foreach (var p in lib.Photos) sel.Assign(p, [dest.Info.Members[0]]);
        if (OperatingSystem.IsWindows())
        {
            using var locker = new FileStream(p1, FileMode.Open, FileAccess.ReadWrite, FileShare.None);
            var outcome = await client.SendWithState(sel, "win-key", new StateStore(sdir), null, default);
            Check(outcome.Summary == new Summary(1, 0, 0, 0), "locked file skipped while other succeeds");
            Check(outcome.Skipped.Length == 1 && outcome.Skipped[0].Reason == SkipReason.FileInUse, "file-in-use reason");
            Check(SkippedReport.Format(outcome.Skipped, false).Contains("file in use") &&
                  SkippedReport.Format(outcome.Skipped, true).Contains("зайнятий"), "bilingual file-in-use report");
        }
        else
        {
            File.Delete(p1);
            var outcome = await client.SendWithState(sel, "win-key", new StateStore(sdir), null, default);
            Check(outcome.Summary == new Summary(1, 0, 0, 0) && outcome.Skipped.Length == 1 &&
                  outcome.Skipped[0].Reason == SkipReason.Missing, "vanished file skipped");
        }
    }

    // 3. Missing root folder stops cleanly with clear next-step guidance.
    {
        var folder = Path.Combine(parentRoot, "p2-missing-root");
        var sdir = Path.Combine(parentRoot, "p2-state-missing-root");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "a.jpg"), "good-1");
        var server = new ResumeSimulated();
        using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5), maxRetries: 1);
        var dest = await client.Connect("https://resilient.test");
        var lib = Library.Scan(folder, false);
        var sel = new Selection(lib, dest);
        sel.Assign(lib.Photos[0], [dest.Info.Members[0]]);
        Directory.Delete(folder, true);
        try
        {
            await client.SendWithState(sel, "win-key", new StateStore(sdir), null, default);
            throw new Exception("missing root folder did not stop");
        }
        catch (ImportProblem p) when (p.Message.Contains("no longer available")) { }
    }

    // 4. Lost connection / album restart (transient HttpRequestException + HTTP 503) retries automatically and finishes cleanly.
    {
        var folder = Path.Combine(parentRoot, "p2-transient");
        var sdir = Path.Combine(parentRoot, "p2-state-transient");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "a.jpg"), "good-1");
        File.WriteAllText(Path.Combine(folder, "b.jpg"), "good-2");
        var server = new ResumeSimulated { TransientDisconnects = 1, Transient503s = 1 };
        using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5), maxRetries: 3);
        var dest = await client.Connect("https://resilient.test");
        var lib = Library.Scan(folder, false);
        var sel = new Selection(lib, dest);
        foreach (var p in lib.Photos) sel.Assign(p, [dest.Info.Members[0]]);
        var outcome = await client.SendWithState(sel, "win-key", new StateStore(sdir), null, default);
        Check(outcome.Summary == new Summary(2, 0, 0, 0) && outcome.Skipped.Length == 0, "transient failures recovered");
        Check(server.TransientDisconnects == 0 && server.Transient503s == 0, "both transient faults exercised");
    }
}

static void CheckStartDate(string parentRoot)
{
    static byte[] MakeTiff(string exifDate, bool bigEndian)
    {
        byte[] tiff = new byte[64];
        tiff[0] = (byte)(bigEndian ? 'M' : 'I');
        tiff[1] = (byte)(bigEndian ? 'M' : 'I');
        void W16(int off, ushort v) { if (bigEndian) { tiff[off] = (byte)(v >> 8); tiff[off + 1] = (byte)v; } else { tiff[off] = (byte)v; tiff[off + 1] = (byte)(v >> 8); } }
        void W32(int off, uint v) { if (bigEndian) { tiff[off] = (byte)(v >> 24); tiff[off + 1] = (byte)(v >> 16); tiff[off + 2] = (byte)(v >> 8); tiff[off + 3] = (byte)v; } else { tiff[off] = (byte)v; tiff[off + 1] = (byte)(v >> 8); tiff[off + 2] = (byte)(v >> 16); tiff[off + 3] = (byte)(v >> 24); } }
        W16(2, 42); W32(4, 8);
        W16(8, 1); W16(10, 0x8769); W16(12, 4); W32(14, 1); W32(18, 26); W32(22, 0);
        W16(26, 1); W16(28, 0x9003); W16(30, 2); W32(32, 20); W32(36, 44); W32(40, 0);
        Encoding.ASCII.GetBytes(exifDate + "\0", tiff.AsSpan(44, 20));
        return tiff;
    }

    static byte[] MakeJpegWithExif(string exifDate, bool bigEndian)
    {
        byte[] tiff = MakeTiff(exifDate, bigEndian);
        int segLen = 2 + 6 + tiff.Length;
        byte[] jpg = new byte[2 + 2 + segLen + 2];
        jpg[0] = 0xFF; jpg[1] = 0xD8; jpg[2] = 0xFF; jpg[3] = 0xE1;
        jpg[4] = (byte)(segLen >> 8); jpg[5] = (byte)segLen;
        Encoding.ASCII.GetBytes("Exif\0\0", jpg.AsSpan(6, 6));
        tiff.CopyTo(jpg, 12);
        jpg[^2] = 0xFF; jpg[^1] = 0xD9;
        return jpg;
    }

    static byte[] MakePngWithExif(string exifDate, bool bigEndian)
    {
        byte[] tiff = MakeTiff(exifDate, bigEndian);
        byte[] png = new byte[8 + 12 + tiff.Length + 12];
        new byte[] { 0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A }.CopyTo(png, 0);
        png[11] = (byte)tiff.Length;
        Encoding.ASCII.GetBytes("eXIf", png.AsSpan(12, 4));
        tiff.CopyTo(png, 16);
        int iend = 8 + 12 + tiff.Length;
        Encoding.ASCII.GetBytes("IEND", png.AsSpan(iend + 4, 4));
        return png;
    }

    Check(ExifDate.ReadBytes(MakeJpegWithExif("2026:07:15 10:20:30", true)) == new DateOnly(2026, 7, 15), "JPEG big-endian EXIF");
    Check(ExifDate.ReadBytes(MakeJpegWithExif("2025:12:01 08:00:00", false)) == new DateOnly(2025, 12, 1), "JPEG little-endian EXIF");
    Check(ExifDate.ReadBytes(MakePngWithExif("2026:08:02 18:45:00", true)) == new DateOnly(2026, 8, 2), "PNG eXIf chunk");
    Check(ExifDate.ReadBytes(Encoding.ASCII.GetBytes("not an image")) == null, "non-image returns null");

    // Short 24-byte EXIF TIFF block where DateTimeOriginal declares 60 bytes (> tiff.Length) must return null, never throw.
    byte[] shortTiff = new byte[24];
    shortTiff[0] = (byte)'M'; shortTiff[1] = (byte)'M';
    shortTiff[2] = 0; shortTiff[3] = 42;
    shortTiff[7] = 8; // IFD0 at 8
    shortTiff[8] = 0; shortTiff[9] = 1; // 1 entry
    shortTiff[10] = 0x90; shortTiff[11] = 0x03; // DateTimeOriginal
    shortTiff[12] = 0; shortTiff[13] = 2; // ASCII
    shortTiff[17] = 60; // items = 60 (> 24)
    shortTiff[21] = 22; // valOff = 22
    byte[] shortJpeg = new byte[2 + 4 + 6 + shortTiff.Length + 2];
    shortJpeg[0] = 0xFF; shortJpeg[1] = 0xD8;
    shortJpeg[2] = 0xFF; shortJpeg[3] = 0xE1;
    int shortSegLen = 2 + 6 + shortTiff.Length;
    shortJpeg[4] = (byte)(shortSegLen >> 8); shortJpeg[5] = (byte)shortSegLen;
    Encoding.ASCII.GetBytes("Exif\0\0", shortJpeg.AsSpan(6, 6));
    shortTiff.CopyTo(shortJpeg, 12);
    shortJpeg[^2] = 0xFF; shortJpeg[^1] = 0xD9;
    Check(ExifDate.ReadBytes(shortJpeg) == null, "short EXIF block returns null without throwing");
    var shortFile = Path.Combine(parentRoot, "short-exif.jpg");
    File.WriteAllBytes(shortFile, shortJpeg);
    Check(ExifDate.Read(shortFile) == null, "ExifDate.Read returns null on short EXIF file");

    var member = new Member("ivy", "Ivy", [], "person");
    var emptyAlbum = new AlbumInfo(2, "Empty", [member], 0, null);
    var populated = new AlbumInfo(2, "Populated", [member], 42, "2026-07-31");
    Check(emptyAlbum.SuggestedStartDate(hasHistory: false) == null, "empty album suggests no start date");
    Check(populated.SuggestedStartDate(hasHistory: false) == new DateOnly(2026, 7, 1), "non-empty album without history suggests 30 days earlier");
    Check(populated.SuggestedStartDate(hasHistory: true) == null, "returning PC with history does not auto-suggest");

    var folder = Path.Combine(parentRoot, "p3-dates");
    Directory.CreateDirectory(folder);
    File.WriteAllBytes(Path.Combine(folder, "old.jpg"), MakeJpegWithExif("2026:06:10 09:00:00", true));
    File.WriteAllBytes(Path.Combine(folder, "new.jpg"), MakeJpegWithExif("2026:07:15 09:00:00", true));
    File.WriteAllText(Path.Combine(folder, "nodate.jpg"), "plain-bytes");
    var lib = Library.Scan(folder, false);
    var dest = new Destination(new Uri("https://dates.test/"), populated, new Limits(true, true, true, 5000, 10, ["JPEG"]));
    var sel = new Selection(lib, dest);
    sel.SetStartDate(populated.SuggestedStartDate(hasHistory: false));
    Check(sel.StartDate == new DateOnly(2026, 7, 1) && sel.BeforeStartDate == 2, "old and undated skipped before start date");
    Check(sel.CanChoose(lib.Photos.Single(p => p.Relative == "new.jpg")), "photo after start date selectable");
    Check(!sel.CanChoose(lib.Photos.Single(p => p.Relative == "old.jpg")), "photo before start date blocked");
    Check(!sel.CanChoose(lib.Photos.Single(p => p.Relative == "nodate.jpg")), "undated photo skipped when start date is active");

    // Start date persists in StateStore and restores cleanly.
    var sdir = Path.Combine(parentRoot, "p3-state");
    var st = new StateStore(sdir);
    sel.Assign(lib.Photos.Single(p => p.Relative == "new.jpg"), [member]);
    st.Save(sel.ExportState());
    var restored = new Selection(lib, dest);
    restored.RestoreFrom(st.Load(dest.Address)!);
    Check(restored.StartDate == new DateOnly(2026, 7, 1) && restored.Count == 1, "start date persisted and restored");
}

static async Task CheckSender(string parentRoot)
{
    var folder = Path.Combine(parentRoot, "e3-sender");
    var sdir = Path.Combine(parentRoot, "e3-state");
    Directory.CreateDirectory(folder);
    File.WriteAllText(Path.Combine(folder, "a.jpg"), "img-a");
    File.WriteAllText(Path.Combine(folder, "b.jpg"), "img-b");
    File.WriteAllText(Path.Combine(folder, "c.jpg"), "img-c");

    // 1. When album does not advertise recordsSenders, no sender is sent.
    {
        var server = new ResumeSimulated { RecordsSenders = false };
        using var client = new AlbumClient(server);
        var dest = await client.Connect("https://no-sender.test");
        Check(!dest.Info.RecordsSenders, "recordsSenders false when omitted/disabled");
        var lib = Library.Scan(folder, false);
        var sel = new Selection(lib, dest);
        sel.SetSender("ivy");
        sel.Assign(lib.Photos.Single(p => p.Relative == "a.jpg"), [dest.Info.Members[0]]);
        await client.SendWithState(sel, "win-key", new StateStore(sdir), null, default);
        Check(server.BatchSenders.Count == 1 && server.BatchSenders[0] == null, "omits sender when album does not record senders");
    }

    // 2. When album advertises recordsSenders: true, person sender is sent, persisted, changeable, and pets are excluded.
    {
        var server = new ResumeSimulated { RecordsSenders = true };
        var st = new StateStore(sdir);
        using var client = new AlbumClient(server);
        var dest = await client.Connect("https://with-sender.test");
        Check(dest.Info.RecordsSenders, "recordsSenders advertised");
        var lib = Library.Scan(folder, false);
        var sel = new Selection(lib, dest);
        Check(sel.PersonSenders.All(m => m.Kind == "person") && sel.PersonSenders.Length == 2, "only people offered as senders");
        // Pet ID cannot be selected as sender.
        sel.SetSender("pip");
        Check(sel.SenderId == null && !sel.SenderChosen, "pet rejected as sender");
        // Choose Ivy -> sent and persisted.
        sel.SetSender("ivy");
        Check(sel.SenderId == "ivy" && sel.SenderChosen, "person selected as sender");
        sel.Assign(lib.Photos.Single(p => p.Relative == "a.jpg"), [dest.Info.Members[0]]);
        await client.SendWithState(sel, "win-key", st, null, default);
        Check(server.BatchSenders.Last() == "ivy", "sender sent on batch create");

        // Reopen: remembered per album.
        var sel2 = new Selection(lib, dest);
        sel2.RestoreFrom(st.Load(dest.Address)!);
        Check(sel2.SenderId == "ivy" && sel2.SenderChosen, "sender remembered across restart");

        // Change to Rather not say (null) -> omits sender and remembers choice.
        sel2.SetSender(null);
        Check(sel2.SenderId == null && sel2.SenderChosen, "Rather not say remembered");
        sel2.Assign(lib.Photos.Single(p => p.Relative == "b.jpg"), [dest.Info.Members[0]]);
        await client.SendWithState(sel2, "win-key", st, null, default);
        Check(server.BatchSenders.Last() == null, "Rather not say omits sender field");

        // Removed member in saved state resets SenderId and SenderChosen.
        var stale = st.Load(dest.Address)! with { SenderId = "gone-member", SenderChosen = true };
        var sel3 = new Selection(lib, dest);
        sel3.RestoreFrom(stale);
        Check(sel3.SenderId == null && !sel3.SenderChosen, "removed sender cleared on restore");
    }
}

static async Task CheckAlbumIdentity(string parentRoot)
{
    var folder = Path.Combine(parentRoot, "h5-photos");
    var sdir = Path.Combine(parentRoot, "h5-state");
    Directory.CreateDirectory(folder);
    File.WriteAllText(Path.Combine(folder, "p1.jpg"), "img-1");
    File.WriteAllText(Path.Combine(folder, "p2.jpg"), "img-2");
    var st = new StateStore(sdir);

    const long gen1 = 1765770000123456L;
    const long gen2 = 1765770000987654L;

    // Case 1: Same album (albumId = alb-1, 16-digit microsecond generation).
    var server1 = new ResumeSimulated { AlbumId = "alb-1", Generation = gen1, RecordsSenders = true };
    using (var c1 = new AlbumClient(server1))
    {
        var dest1 = await c1.Connect("https://old.home.test");
        Check(dest1.Info.Generation == gen1, "H5 case 1 deserializes 64-bit microsecond generation");
        var lib1 = Library.Scan(folder, false);
        var sel1 = new Selection(lib1, dest1);
        sel1.SetSender("ivy");
        foreach (var p in lib1.Photos) sel1.Assign(p, [dest1.Info.Members[0]]);
        var out1 = await c1.SendWithState(sel1, "win-key", st, null, default);
        Check(out1.Summary == new Summary(2, 0, 0, 0), "H5 case 1 initial send");

        var loaded1 = st.Load(dest1.Address, dest1.Info.AlbumId, dest1.Info.Generation);
        Check(loaded1 != null && loaded1.Generation == gen1 && loaded1.Receipts.Count == 2 && loaded1.SenderId == "ivy",
            "H5 case 1 state persisted by albumId with 64-bit generation");
        var sel1b = new Selection(lib1, dest1);
        sel1b.RestoreFrom(loaded1!);
        var out1b = await c1.SendWithState(sel1b, "win-key", st, null, default);
        Check(out1b.Summary == new Summary(0, 2, 0, 0), "H5 case 1 repeat skips confirmed photos");
    }

    // Case 2: New album at the old address (different albumId = alb-2, empty album).
    var server2 = new ResumeSimulated { AlbumId = "alb-2", Generation = gen1 };
    using (var c2 = new AlbumClient(server2))
    {
        var dest2 = await c2.Connect("https://old.home.test");
        Check(st.Load(dest2.Address, dest2.Info.AlbumId, dest2.Info.Generation) == null,
            "H5 case 2: new album at old address does not reuse old album state");
        var lib2 = Library.Scan(folder, false);
        var sel2 = new Selection(lib2, dest2);
        foreach (var p in lib2.Photos) sel2.Assign(p, [dest2.Info.Members[0]]);
        var out2 = await c2.SendWithState(sel2, "win-key", st, null, default);
        Check(out2.Summary == new Summary(2, 0, 0, 0), "H5 case 2: new album receives both photos fresh");
    }

    // Case 3: Older backup restored at old address (same albumId = alb-1, generation bumped to gen2, missing p2).
    var server3 = new ResumeSimulated { AlbumId = "alb-1", Generation = gen2 };
    // Simulate older backup that only kept p1.
    var libScan = Library.Scan(folder, false);
    string p1Id = Library.Digest(libScan.LibraryId("win-key") + "\np1.jpg");
    string p1Rev = libScan.Photos.Single(p => p.Relative == "p1.jpg").Revision;
    server3.SeedKnown(p1Id, p1Rev);
    using (var c3 = new AlbumClient(server3))
    {
        var dest3 = await c3.Connect("https://old.home.test");
        Check(dest3.Info.Generation == gen2, "H5 case 3 deserializes bumped 64-bit generation");
        var loaded3 = st.Load(dest3.Address, dest3.Info.AlbumId, dest3.Info.Generation);
        Check(loaded3 != null && loaded3.Generation == gen2 && loaded3.Receipts.Count == 0 && loaded3.Pending == null && loaded3.SenderId == "ivy",
            "H5 case 3: generation bump clears stale receipts and pending while preserving album choices");
        var sel3 = new Selection(libScan, dest3);
        sel3.RestoreFrom(loaded3!);
        var out3 = await c3.SendWithState(sel3, "win-key", st, null, default);
        Check(out3.Summary == new Summary(1, 1, 0, 0), "H5 case 3: restored album re-receives missing p2 and confirms p1");
    }

    // Case 4: Same album at a new address (same albumId = alb-1, generation = gen2, new URL).
    using (var c4 = new AlbumClient(server3))
    {
        var dest4 = await c4.Connect("https://new-home.test");
        var loaded4 = st.Load(dest4.Address, dest4.Info.AlbumId, dest4.Info.Generation);
        Check(loaded4 != null && loaded4.Generation == gen2 && loaded4.Receipts.Count == 1 && loaded4.SenderId == "ivy"
            && loaded4.Address == "https://new-home.test/",
            "H5 case 4: same album at new address finds saved state by albumId");
        var sel4 = new Selection(libScan, dest4);
        sel4.RestoreFrom(loaded4!);
        Check(sel4.Count == 2, "H5 case 4: saved choices carried across address change");
        var out4 = await c4.SendWithState(sel4, "win-key", st, null, default);
        Check(out4.Summary == new Summary(0, 2, 0, 0), "H5 case 4: same album at new address confirms all photos without re-uploading");
    }

    // Case 5: Interrupted import resumes cleanly under a 16-digit microsecond generation and drops pending on restore.
    var server5 = new ResumeSimulated { AlbumId = "alb-resume", Generation = gen1 };
    using (var c5 = new AlbumClient(server5))
    {
        var dest5 = await c5.Connect("https://resume-gen.home.test");
        var sel5 = new Selection(libScan, dest5);
        foreach (var p in libScan.Photos) sel5.Assign(p, [dest5.Info.Members[0]]);
        using var cts = new CancellationTokenSource();
        server5.AfterUploads = 1;
        server5.OnHitUpload = cts.Cancel;
        try { await c5.SendWithState(sel5, "win-key", st, null, cts.Token); throw new Exception("H5 case 5 interrupt missed"); }
        catch (OperationCanceledException) { }
        server5.OnHitUpload = null;
        server5.AfterUploads = 0;

        var pending = st.Load(dest5.Address, dest5.Info.AlbumId, dest5.Info.Generation);
        Check(pending?.Pending != null && pending.Generation == gen1, "H5 case 5 pending batch persisted with 64-bit generation");
        var sel5b = new Selection(libScan, dest5);
        sel5b.RestoreFrom(pending!);
        var resumed = await c5.SendWithState(sel5b, "win-key", st, null, default);
        Check(resumed.Summary == new Summary(2, 0, 0, 0) && server5.BatchesCreated == 1 && server5.TotalUploads == 2,
            "H5 case 5 resumes same batch under 64-bit generation without re-uploading photo 1");
    }
}

static async Task CheckScansMode(string parentRoot)
{
    var folder = Path.Combine(parentRoot, "SummerScans");
    var sub = Path.Combine(folder, "CoastBox");
    Directory.CreateDirectory(sub);
    File.WriteAllText(Path.Combine(folder, "top.jpg"), "scan-1");
    File.WriteAllText(Path.Combine(folder, "top.jpg.json"), """{"photoTakenTime":{"timestamp":"1780000000"}}""");
    File.WriteAllText(Path.Combine(sub, "sub.jpg"), "scan-2");

    // Case 1: Album without scans:true refuses scan mode.
    var s0 = new ResumeSimulated { SupportsScans = false };
    using (var c0 = new AlbumClient(s0))
    {
        var dest = await c0.Connect("https://old-scans.home.test");
        var lib = Library.Scan(folder, false);
        var sel = new Selection(lib, dest);
        await Refused(() => { sel.SetScans(true, 1975); return Task.CompletedTask; }, "scan mode refused when album lacks scans:true");
    }

    // Case 2: Scans with a single year (1975) ignores file/sidecar dates, omits X-Taken-At, and sends scans on batch & finish.
    var s1 = new ResumeSimulated { SupportsScans = true };
    using (var c1 = new AlbumClient(s1))
    {
        var dest = await c1.Connect("https://scans.home.test");
        var lib = Library.Scan(folder, true);
        var sel = new Selection(lib, dest);
        sel.SetStartDate(new DateOnly(2026, 1, 1));
        sel.SetScans(true, 1975);
        Check(sel.StartDate == null, "scan mode clears start-date filter");
        Check(Selection.SanitizeScanFolder("A:B/C\\D\t1975") == "ABCD1975", "scan folder strips slashes, colons and control chars");
        Check(Selection.SanitizeScanFolder(new string('x', 200)).Length == 160, "scan folder capped at 160 chars");
        foreach (var p in lib.Photos)
        {
            Check(sel.DateHint(p) == null && sel.EffectiveDate(p) == null, "scan mode ignores file and sidecar dates");
            sel.Assign(p, [dest.Info.Members[0]]);
        }
        var res = await c1.Send(sel, "scan-key", null, default);
        Check(res == new Summary(2, 0, 0, 0), "scan mode sends both photos");
        Check(s1.UploadTakenAtHeaders.All(h => h == null), "scan mode omits X-Taken-At header");
        Check(s1.BatchScans.Count == 1 && s1.BatchScans[0] == (1975, "SummerScans"), "batch carries scans year and folder");
        var topId = Library.Digest(lib.LibraryId("scan-key") + "\ntop.jpg");
        var subId = Library.Digest(lib.LibraryId("scan-key") + "\n" + Path.Combine("CoastBox", "sub.jpg"));
        Check(s1.FinishScans[topId] == (1975, "SummerScans"), "root scan carries root folder name");
        Check(s1.FinishScans[subId] == (1975, "CoastBox"), "subfolder scan carries subfolder name");
    }

    // Case 3: Scans with year unknown sends year: null explicitly, and invalid year is rejected.
    var s2 = new ResumeSimulated { SupportsScans = true };
    using (var c2 = new AlbumClient(s2))
    {
        var dest = await c2.Connect("https://scans.home.test");
        var lib = Library.Scan(folder, false);
        var sel = new Selection(lib, dest);
        await Refused(() => { sel.SetScans(true, 99); return Task.CompletedTask; }, "invalid scan year rejected");
        sel.SetScans(true, null);
        foreach (var p in lib.Photos) sel.Assign(p, [dest.Info.Members[0]]);
        var res = await c2.Send(sel, "scan-key-2", null, default);
        Check(res == new Summary(2, 0, 0, 0), "unknown-year scan mode sends both photos");
        Check(s2.BatchScans.Count == 1 && s2.BatchScans[0] == (null, "SummerScans"), "unknown-year batch sends year: null");
        Check(s2.FinishScans.Values.All(v => v.Year == null), "unknown-year finish sends year: null");
    }

    // Case 3: Normal import omits scans completely.
    var s3 = new ResumeSimulated();
    using (var c3 = new AlbumClient(s3))
    {
        var dest = await c3.Connect("https://scans.home.test");
        var lib = Library.Scan(folder, false);
        var sel = new Selection(lib, dest);
        foreach (var p in lib.Photos) sel.Assign(p, [dest.Info.Members[0]]);
        await c3.Send(sel, "normal-key", null, default);
        Check(s3.BatchScans.Count == 1 && s3.BatchScans[0] == null, "normal batch omits scans");
        Check(s3.FinishScans.Count == 0, "normal finish omits scans");
    }
}

static async Task CheckOnlyTogetherAndGroups(string parentRoot)
{
    // 1. Shared 20-case table (Fixtures/OnlyTogether.json if present on main, otherwise the agreed contract copy).
    const string fallbackFixture = """
    {
      "cards": [
        {"id": "a", "member": "sky", "rule": "withOthers"},
        {"id": "a2", "member": "sky", "rule": "withOthers"},
        {"id": "b", "member": "fern", "rule": "include"},
        {"id": "b2", "member": "fern", "rule": "include"},
        {"id": "c", "member": "reed", "rule": "withOthers"},
        {"id": "d", "member": "pine", "rule": "exclude"},
        {"id": "n", "member": "lake", "rule": "neutral"},
        {"id": "pet-neutral", "member": "bud", "rule": "neutral", "pet": true},
        {"id": "p", "member": "pip", "rule": "include", "pet": true}
      ],
      "cases": [
        {"id": "one-restricted", "cards": ["a"], "pet": false, "includePets": false, "one": "onlyAlone", "two": "onlyAlone"},
        {"id": "two-labels-one-member", "cards": ["a", "a2"], "pet": false, "includePets": false, "one": "onlyAlone", "two": "onlyAlone"},
        {"id": "one-included", "cards": ["b"], "pet": false, "includePets": false, "one": "ready", "two": "noMatch"},
        {"id": "two-included-labels-one-member", "cards": ["b", "b2"], "pet": false, "includePets": false, "one": "ready", "two": "noMatch"},
        {"id": "two-selected", "cards": ["a", "b"], "pet": false, "includePets": false, "one": "ready", "two": "ready"},
        {"id": "two-restricted", "cards": ["a", "c"], "pet": false, "includePets": false, "one": "ready", "two": "ready"},
        {"id": "restricted-and-neutral", "cards": ["a", "n"], "pet": false, "includePets": false, "one": "onlyAlone", "two": "onlyAlone"},
        {"id": "none", "cards": ["n"], "pet": false, "includePets": false, "one": "noMatch", "two": "noMatch"},
        {"id": "no-labels", "cards": [], "pet": false, "includePets": false, "one": "noMatch", "two": "noMatch"},
        {"id": "restricted-and-detected-pet", "cards": ["a"], "pet": true, "includePets": true, "one": "ready", "two": "ready"},
        {"id": "pet-disabled", "cards": ["a"], "pet": true, "includePets": false, "one": "onlyAlone", "two": "onlyAlone"},
        {"id": "allowed-pet-only", "cards": [], "pet": true, "includePets": true, "one": "ready", "two": "noMatch"},
        {"id": "pet-card", "cards": ["p"], "pet": false, "includePets": true, "one": "ready", "two": "noMatch"},
        {"id": "pet-card-and-detection", "cards": ["p"], "pet": true, "includePets": true, "one": "ready", "two": "noMatch"},
        {"id": "disabled-pet-card", "cards": ["a", "p"], "pet": false, "includePets": false, "one": "onlyAlone", "two": "onlyAlone"},
        {"id": "restricted-and-unruled-pet", "cards": ["a", "pet-neutral"], "pet": false, "includePets": true, "one": "ready", "two": "ready"},
        {"id": "restricted-and-pet-card", "cards": ["a", "p"], "pet": false, "includePets": true, "one": "ready", "two": "ready"},
        {"id": "included-and-pet", "cards": ["b"], "pet": true, "includePets": true, "one": "ready", "two": "ready"},
        {"id": "blocked", "cards": ["a", "b", "d"], "pet": true, "includePets": true, "one": "blocked", "two": "blocked"},
        {"id": "two-restricted-blocked", "cards": ["a", "c", "d"], "pet": false, "includePets": false, "one": "blocked", "two": "blocked"},
        {"id": "untagged-and-restricted", "cards": ["a", "unknown"], "pet": false, "includePets": false, "one": "onlyAlone", "two": "onlyAlone"}
      ]
    }
    """;

    static string? FindFixture()
    {
        foreach (var start in new[] { Environment.CurrentDirectory, AppContext.BaseDirectory })
        {
            var dir = new DirectoryInfo(start);
            while (dir != null)
            {
                string candidate = Path.Combine(dir.FullName, "Fixtures", "OnlyTogether.json");
                if (File.Exists(candidate)) return candidate;
                dir = dir.Parent;
            }
        }
        return null;
    }

    static string OutcomeCode(SelectionOutcome outcome) => outcome switch
    {
        SelectionOutcome.Ready => "ready",
        SelectionOutcome.OnlyAlone => "onlyAlone",
        SelectionOutcome.Blocked => "blocked",
        _ => "noMatch"
    };

    string fixturePath = FindFixture() ?? "";
    string fixtureJson = !string.IsNullOrEmpty(fixturePath) ? File.ReadAllText(fixturePath) : fallbackFixture;
    using (var doc = JsonDocument.Parse(fixtureJson))
    {
        var cards = new Dictionary<string, EvaluationEntry>(StringComparer.Ordinal);
        foreach (var c in doc.RootElement.GetProperty("cards").EnumerateArray())
        {
            string id = c.GetProperty("id").GetString()!;
            string member = c.GetProperty("member").GetString()!;
            string rule = c.GetProperty("rule").GetString()!;
            bool pet = c.TryGetProperty("pet", out var petProp) && petProp.GetBoolean();
            cards[id] = new EvaluationEntry(member, rule, pet);
        }
        int checkedCases = 0;
        foreach (var row in doc.RootElement.GetProperty("cases").EnumerateArray())
        {
            string caseId = row.GetProperty("id").GetString()!;
            var entries = row.GetProperty("cards").EnumerateArray()
                .Select(x => x.GetString()!)
                .Where(cards.ContainsKey)
                .Select(id => cards[id])
                .ToArray();
            bool pet = row.GetProperty("pet").GetBoolean();
            bool includePets = row.GetProperty("includePets").GetBoolean();
            string expectOne = row.GetProperty("one").GetString()!;
            string expectTwo = row.GetProperty("two").GetString()!;
            string gotOne = OutcomeCode(Selection.EvaluateEntries(entries, pet, includePets, 1));
            string gotTwo = OutcomeCode(Selection.EvaluateEntries(entries, pet, includePets, 2));
            Check(gotOne == expectOne, $"OnlyTogether case '{caseId}' min=1: expected {expectOne}, got {gotOne}");
            Check(gotTwo == expectTwo, $"OnlyTogether case '{caseId}' min=2: expected {expectTwo}, got {gotTwo}");
            checkedCases++;
        }
        Check(checkedCases >= 20, $"expected at least 20 shared OnlyTogether cases, checked {checkedCases}");
    }
    // Explicit check for unruled pet card (neutral pet:true) matching Mac.
    var unruledPetEntries = new[] { new EvaluationEntry("sky", "withOthers", false), new EvaluationEntry("bud", "neutral", true) };
    Check(Selection.EvaluateEntries(unruledPetEntries, false, true, 1) == SelectionOutcome.Ready, "unruled pet card counts as companion at min=1");
    Check(Selection.EvaluateEntries(unruledPetEntries, false, true, 2) == SelectionOutcome.Ready, "unruled pet card counts as companion at min=2");
    Check(Selection.EvaluateEntries(unruledPetEntries, false, false, 1) == SelectionOutcome.OnlyAlone, "unruled pet card does not count when IncludePets is false");

    // 2. People groups: default from kind, explicit group preserved, MembersByGroup ordering, PersonSenders excludes pets.
    var groupedMembers = new[]
    {
        new Member("pip", "Pip", ["Pip"], "pet"),
        new Member("sam", "Sam", ["Sam"], "person", "friends"),
        new Member("nana", "Nana", ["Nana"], "person", "relatives"),
        new Member("sky", "Sky", ["Sky", "SkyAlt"], "person"),
        new Member("fern", "Fern", ["Fern"], "person", "family"),
        new Member("reed", "Reed", ["Reed"], "person", "family"),
    };
    Check(groupedMembers[0].EffectiveGroup == "pets" && groupedMembers[0].IsPet, "pet defaults to pets group");
    Check(groupedMembers[3].EffectiveGroup == "family" && !groupedMembers[3].IsPet, "person defaults to family group");
    Check(groupedMembers[1].EffectiveGroup == "friends" && groupedMembers[2].EffectiveGroup == "relatives", "explicit groups kept");

    var folder = Path.Combine(parentRoot, "w1-takeout");
    Directory.CreateDirectory(folder);
    void WriteTakeout(string name, params string[] people)
    {
        File.WriteAllText(Path.Combine(folder, name), "img:" + name);
        var json = JsonSerializer.Serialize(new
        {
            people = people.Select(p => new { name = p }).ToArray(),
            photoTakenTime = new { timestamp = "1700000000" }
        });
        File.WriteAllText(Path.Combine(folder, name + ".json"), json);
    }
    WriteTakeout("01-sky-alone.jpg", "Sky");
    WriteTakeout("02-sky-two-aliases.jpg", "Sky", "SkyAlt");
    WriteTakeout("03-sky-and-fern.jpg", "Sky", "Fern");
    WriteTakeout("04-sky-and-reed.jpg", "Sky", "Reed");
    WriteTakeout("05-sky-and-pip.jpg", "Sky", "Pip");
    WriteTakeout("06-blocked-pair.jpg", "Sky", "Reed", "Pine");
    WriteTakeout("07-sky-and-stranger.jpg", "Sky", "Stranger");

    var dest = new Destination(
        new Uri("https://w1.home.test/"),
        new AlbumInfo(2, "Cedar Days", groupedMembers, AlbumId: "alb-w1", Generation: 100L),
        new Limits(true, true, true, 5000, 100, ["JPEG", "PNG"]));
    var lib = Library.Scan(folder, true);
    var sel = new Selection(lib, dest);
    Check(sel.MembersByGroup.Select(m => m.Id).SequenceEqual(["sky", "fern", "reed", "nana", "sam", "pip"]),
        "MembersByGroup orders family -> relatives -> friends -> pets");
    Check(sel.PersonSenders.All(m => !m.IsPet) && sel.PersonSenders.Length == 5, "PersonSenders excludes pets");

    var sky = groupedMembers.Single(m => m.Id == "sky");
    var fern = groupedMembers.Single(m => m.Id == "fern");
    var reed = groupedMembers.Single(m => m.Id == "reed");
    var pip = groupedMembers.Single(m => m.Id == "pip");

    sel.Rules["Sky"].Include = sky;
    sel.Rules["Sky"].WithOthers = true;
    sel.Rules["SkyAlt"].Include = sky;
    sel.Rules["SkyAlt"].WithOthers = false; // deliberate conflict with Sky: stricter rule must win & conflict reported!
    sel.Rules["Fern"].Include = fern;
    sel.Rules["Reed"].Include = reed;
    sel.Rules["Reed"].WithOthers = true;
    sel.Rules["Pip"].Include = pip;
    sel.Rules["Pine"].KeepOut = true;
    Check(sel.ConflictingRuleMembers().Select(m => m.Id).SequenceEqual(["sky"]), "conflicting labels for same member reported");

    sel.ApplyRules();
    // Conflicting rules for the same member must block sending/comparing, matching the Mac.
    using (var conflictClient = new AlbumClient(new Simulated()))
        await Refused(() => conflictClient.Compare(sel, "k"), "conflicting rules for the same member block Compare/Send");
    Check(sel.Count == 3, $"Takeout withOthers expected 3 selected (sky+fern, sky+reed, sky+pip), got {sel.Count}");
    Check(sel.Blocked == 1, $"Takeout KeepOut over two withOthers expected 1 blocked, got {sel.Blocked}");
    Check(sel.SkippedAlone == 3, $"Takeout expected 3 alone-only (alone, two aliases, stranger), got {sel.SkippedAlone}");
    Check(sel.AloneOnlyMemberNames().Contains("Sky"), "AloneOnlyMemberNames reports Sky");

    // Disabling pets excludes sky+pip into SkippedAlone.
    sel.IncludePets = false;
    sel.ApplyRules();
    Check(sel.Count == 2 && sel.SkippedAlone == 4, "disabling pets moves sky+pip to SkippedAlone");
    sel.IncludePets = true;
    // Unruled pet label (Pip set to No rule) still counts as a pet companion in Takeout, matching Mac.
    sel.Rules["Pip"].Include = null;
    sel.ApplyRules();
    Check(sel.Count == 3 && sel.SkippedAlone == 3, "unruled pet label still allows Sky + Pip when IncludePets is true");
    sel.Rules["Pip"].Include = pip;
    sel.ApplyRules();

    // 3. Persistence round-trip (v2 for downgrade safety) + legacy v1 JSON without withOthers / withOthersMembers.
    var sdir = Path.Combine(parentRoot, "w1-state");
    var st = new StateStore(sdir);
    sel.Rules["SkyAlt"].WithOthers = true;
    sel.SetIncludePets(false);
    st.Save(sel.ExportState());
    var loaded = st.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation);
    Check(loaded != null && loaded.Version == 2 && SavedAlbumState.CurrentVersion == 2, "new state writes version 2 so older v1 builds refuse it safely");
    Check(loaded!.Rules.Any(r => r.Label == "Sky" && r.WithOthers) && !loaded.IncludePets, "SavedRule persists WithOthers and IncludePets");
    var restored = new Selection(lib, dest);
    restored.RestoreFrom(loaded);
    Check(!restored.IncludePets, "RestoreFrom restores IncludePets=false");
    restored.SetIncludePets(true);
    restored.ApplyRules();
    Check(restored.Rules["Sky"].WithOthers && restored.Count == 3 && restored.SkippedAlone == 3,
        "RestoreFrom preserves withOthers rules and selection counts");
    sel.SetIncludePets(true);
    sel.ApplyRules();

    string legacyJson = """
    {
      "version": 1,
      "address": "https://legacy-w1.home.test/",
      "source": "google-takeout",
      "root": "C:\\Photos",
      "defaultZoneId": "UTC",
      "rules": [{"label": "Sky", "memberId": "sky", "keepOut": false}],
      "choices": [],
      "tripZones": [],
      "pending": null,
      "receipts": {}
    }
    """;
    var legacyUri = new Uri("https://legacy-w1.home.test/");
    Directory.CreateDirectory(sdir);
    File.WriteAllText(st.PathFor(legacyUri), legacyJson);
    var legacyLoaded = st.Load(legacyUri);
    Check(legacyLoaded != null && legacyLoaded.Rules.Length == 1 && !legacyLoaded.Rules[0].WithOthers && legacyLoaded.WithOthersMembers == null,
        "legacy v1 state file without withOthers fields loads cleanly");

    // 4. Manual folder mode runs through the exact same withOthers rule, restores skipped photos when unticked,
    // persists skipped photos across restarts, and NEVER leaks folder memberWithOthers into Takeout!
    var plainFolder = Path.Combine(parentRoot, "w1-folder");
    Directory.CreateDirectory(plainFolder);
    File.WriteAllText(Path.Combine(plainFolder, "f1.jpg"), "img");
    File.WriteAllText(Path.Combine(plainFolder, "f2.jpg"), "img");
    var plainLib = Library.Scan(plainFolder, false);
    var manual = new Selection(plainLib, dest);
    manual.SetMemberWithOthers("sky", true);
    var p1 = plainLib.Photos[0];
    var p2 = plainLib.Photos[1];
    Check(manual.AssignChecked(p1, [sky]) == SelectionOutcome.OnlyAlone, "manual single withOthers member returns OnlyAlone");
    Check(manual.Count == 0 && manual.SkippedAlone == 1 && manual.IsAloneOnly(p1), "manual OnlyAlone not selected and tracked in SkippedAlone");
    Check(manual.AloneOnlyMemberNames().SequenceEqual(["Sky"]), "manual AloneOnlyMemberNames reports Sky from saved choice");

    // Save folder state with skipped photo -> restart -> SkippedAlone count survives AND unticking restores p1!
    var folderStore = new StateStore(Path.Combine(parentRoot, "w1-folder-state"));
    folderStore.Save(manual.ExportState());
    var savedFolderState = folderStore.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!;
    Check(savedFolderState.WithOthersMembers != null && savedFolderState.WithOthersMembers.Contains("sky"), "folder state persists WithOthersMembers");
    Check(savedFolderState.AloneChoices != null && savedFolderState.AloneChoices.Length == 1, "folder state persists skipped AloneChoices");

    var manualReopened = new Selection(plainLib, dest);
    manualReopened.RestoreFrom(savedFolderState);
    Check(manualReopened.Count == 0 && manualReopened.SkippedAlone == 1 && manualReopened.IsAloneOnly(p1),
        "reopened folder import preserves skipped solo photo count");
    manualReopened.SetMemberWithOthers("sky", false);
    manualReopened.ReapplyWithOthersToChoices();
    Check(manualReopened.Count == 1 && manualReopened.SkippedAlone == 0 && manualReopened.Get(p1) != null,
        "unticking Only with others restores previously skipped folder photo");

    // Folder memberWithOthers MUST NOT leak into a Takeout import on the same album!
    var takeoutAfterFolder = new Selection(lib, dest);
    takeoutAfterFolder.RestoreFrom(savedFolderState);
    Check(!takeoutAfterFolder.IsMemberWithOthers("sky"), "folder memberWithOthers does not restore into Takeout");
    takeoutAfterFolder.Rules["Sky"].Include = sky;
    takeoutAfterFolder.Rules["Sky"].WithOthers = false;
    takeoutAfterFolder.ApplyRules();
    Check(takeoutAfterFolder.SkippedAlone == 0 && takeoutAfterFolder.Count >= 2,
        "Takeout Sky with Include rule is not silently skipped by earlier folder memberWithOthers");

    // Verify manual companion + re-apply still works as before.
    Check(manual.AssignChecked(p1, [sky, fern]) == SelectionOutcome.Ready, "manual withOthers + companion selects photo");
    Check(manual.Count == 1 && manual.SkippedAlone == 0, "adding companion clears SkippedAlone");
    Check(manual.AssignChecked(p2, [sky, pip]) == SelectionOutcome.Ready, "manual withOthers + pet selects photo when pets enabled");
    manual.SetMemberWithOthers("fern", false);
    manual.Assign(p2, [reed]);
    manual.SetMemberWithOthers("reed", true);
    manual.ReapplyWithOthersToChoices();
    Check(manual.Count == 1 && manual.SkippedAlone == 1 && manual.IsAloneOnly(p2), "ReapplyWithOthersToChoices drops single withOthers manual choice");
    manual.SetMemberWithOthers("reed", false);
    manual.ReapplyWithOthersToChoices();
    Check(manual.Count == 2 && manual.SkippedAlone == 0, "unticking Reed restores p2 back to chosen");
    await Task.CompletedTask;
}

static async Task CheckTakeoutZipAndFlags(string parentRoot)
{
    static void AddZipEntry(ZipArchive zip, string entryName, string content, DateTimeOffset? mod = null)
    {
        var entry = zip.CreateEntry(entryName, CompressionLevel.Fastest);
        if (mod is { } m) entry.LastWriteTime = m;
        using var writer = new StreamWriter(entry.Open(), new UTF8Encoding(false));
        writer.Write(content);
    }

    var dir = Path.Combine(parentRoot, "w2-takeout-zips");
    Directory.CreateDirectory(dir);
    string part1 = Path.Combine(dir, "takeout-20260101-001.zip");
    string part2 = Path.Combine(dir, "takeout-20260101-002.zip");

    string longName = "IMG_2024_vacation_very_long_unicode_name_їжак_012345.jpg";
    string truncatedJson = longName[..46] + ".json";
    var fixedTime = new DateTimeOffset(2024, 6, 15, 12, 0, 0, TimeSpan.Zero);

    // Part 1: photo whose JSON lives in Part 2; duplicate filename in Album A; trashed photo; Unicode + truncated photo; midnight photo; unsafe entries.
    using (var z1 = ZipFile.Open(part1, ZipArchiveMode.Create))
    {
        AddZipEntry(z1, "Takeout/Google Photos/Photos from 2024/cross-part.jpg", "cross-bytes", fixedTime);
        AddZipEntry(z1, "Takeout/Google Photos/Album A/shared.jpg", "album-a-bytes", fixedTime);
        AddZipEntry(z1, "Takeout/Google Photos/Album A/shared.jpg.json",
            """{"title":"shared.jpg","people":[{"name":"Sky"}],"archived":true,"favorited":true,"photoTakenTime":{"timestamp":"1718452800"}}""");
        AddZipEntry(z1, "Takeout/Google Photos/Photos from 2024/trashed-one.jpg", "trash-bytes", fixedTime);
        AddZipEntry(z1, "Takeout/Google Photos/Photos from 2024/trashed-one.jpg.json",
            """{"title":"trashed-one.jpg","people":[{"name":"Sky"}],"trashed":true,"archived":false,"favorited":false,"photoTakenTime":{"timestamp":"1718452800"}}""");
        AddZipEntry(z1, "Takeout/Google Photos/Photos from 2024/" + longName, "long-bytes", fixedTime);
        AddZipEntry(z1, "Takeout/Google Photos/Photos from 2024/midnight.jpg", "mid-bytes", fixedTime);
        AddZipEntry(z1, "Takeout/Google Photos/Photos from 2024/midnight.jpg.json",
            """{"title":"midnight.jpg","people":[{"name":"Fern"}],"photoTakenTime":{"timestamp":"1718494200"}}"""); // 2024-06-15T23:30:00Z
        // Traversal, absolute path, drive path, and POSIX symlink entries must all be safely rejected/skipped.
        AddZipEntry(z1, "../escape.jpg", "bad-bytes", fixedTime);
        AddZipEntry(z1, "/etc/abs-escape.jpg", "abs-bytes", fixedTime);
        AddZipEntry(z1, @"C:\win-escape.jpg", "win-bytes", fixedTime);
        var sym = z1.CreateEntry("Takeout/Google Photos/Photos from 2024/link.jpg", CompressionLevel.Fastest);
        sym.ExternalAttributes = unchecked((int)(0xA1FFu << 16)); // POSIX symlink (0xA000)
        using (var sw = new StreamWriter(sym.Open(), new UTF8Encoding(false))) sw.Write("symlink-target");
    }

    // Part 2: JSON for Part 1's cross-part.jpg & truncated Unicode JSON; Album B's shared.jpg with DIFFERENT person; corrupt JSON entry.
    using (var z2 = ZipFile.Open(part2, ZipArchiveMode.Create))
    {
        AddZipEntry(z2, "Takeout/Google Photos/Photos from 2024/cross-part.jpg.supplemental-metadata.json",
            """{"title":"cross-part.jpg","people":[{"name":"Fern"}],"photoTakenTime":{"timestamp":"1718452800"}}""");
        AddZipEntry(z2, "Takeout/Google Photos/Photos from 2024/" + truncatedJson,
            "{\"title\":\"" + longName + "\",\"people\":[{\"name\":\"Sky\"}],\"favorited\":false,\"photoTakenTime\":{\"timestamp\":\"1718452800\"}}");
        AddZipEntry(z2, "Takeout/Google Photos/Album B/shared.jpg", "album-b-bytes", fixedTime);
        AddZipEntry(z2, "Takeout/Google Photos/Album B/shared.jpg.json",
            """{"title":"shared.jpg","people":[{"name":"Reed"}],"photoTakenTime":{"timestamp":"1718452800"}}""");
        AddZipEntry(z2, "Takeout/Google Photos/Photos from 2024/bad-meta.jpg", "bad-meta-bytes", fixedTime);
        AddZipEntry(z2, "Takeout/Google Photos/Photos from 2024/bad-meta.jpg.json", "{not valid json");
    }

    // 1. Scan directory containing complete ZIP parts directly (no extraction required).
    var lib = Library.Scan(dir, takeout: true);
    Check(lib.MissingParts == null, "complete Takeout archive has no missing parts");
    Check(lib.Photos.Count == 7, $"expected 7 ZIP photos (traversal/absolute/symlink skipped), got {lib.Photos.Count}");

    Photo ByEnd(string suffix) => lib.Photos.Single(p => p.Relative.Replace('\\', '/').EndsWith(suffix, StringComparison.OrdinalIgnoreCase));

    // Cross-part pairing in the same logical directory.
    var cross = ByEnd("Photos from 2024/cross-part.jpg");
    Check(cross.Data.Status == Match.Matched && cross.Data.People.SequenceEqual(["Fern"]),
        "cross-part photo paired with JSON in another ZIP part");
    Check(cross.Data.Trashed == null && cross.Data.Archived == null && cross.Data.Favorited == null,
        "absent JSON flags stay null (distinct from false)");

    // Same filename in two different folders never cross-matches.
    var sharedA = ByEnd("Album A/shared.jpg");
    var sharedB = ByEnd("Album B/shared.jpg");
    Check(sharedA.Data.People.SequenceEqual(["Sky"]) && sharedA.Data.Archived == true && sharedA.Data.Favorited == true,
        "Album A shared.jpg keeps its own metadata and archived/favorited flags");
    Check(sharedB.Data.People.SequenceEqual(["Reed"]) && sharedB.Data.Archived == null,
        "Album B shared.jpg keeps its own distinct metadata");

    // Unicode + 46-char truncated JSON + explicit false vs null.
    var uni = ByEnd(longName);
    Check(uni.Data.Status == Match.Matched && uni.Data.People.SequenceEqual(["Sky"]) && uni.Data.Favorited == false && uni.Data.Archived == null,
        "Unicode truncated filename matched and explicit false distinguished from null");

    // Corrupt JSON entry yields Match.Invalid without crashing.
    var badMeta = ByEnd("bad-meta.jpg");
    Check(badMeta.Data.Status == Match.Invalid, "corrupt JSON sidecar yields Match.Invalid");

    // 2. G3 flags in Selection: trashed never selected or assignable; archived skipped by default and opt-in toggleable.
    var members = new[]
    {
        new Member("sky", "Sky", ["Sky"], "person", "family"),
        new Member("fern", "Fern", ["Fern"], "person", "family"),
        new Member("reed", "Reed", ["Reed"], "person", "relatives")
    };
    var server = new ResumeSimulated();
    using var client = new AlbumClient(server);
    var dest = new Destination(
        new Uri("https://w2.home.test/"),
        new AlbumInfo(2, "Zip Demo", members, AlbumId: "alb-w2", Generation: 1L),
        new Limits(true, true, true, 5000, 100, ["JPEG", "PNG"]));
    var sel = new Selection(lib, dest);
    Check(sel.TrashedCount == 1 && sel.ArchivedCount == 1 && sel.FavoritedCount == 1,
        $"flag counts expected 1/1/1, got {sel.TrashedCount}/{sel.ArchivedCount}/{sel.FavoritedCount}");
    var trashedPhoto = ByEnd("trashed-one.jpg");
    Check(trashedPhoto.Data.Trashed == true && trashedPhoto.Data.Archived == false && trashedPhoto.Data.Favorited == false,
        "trashed photo flags parsed accurately");
    Check(!sel.CanChoose(trashedPhoto), "trashed photo cannot be chosen");
    await Refused(() => { sel.Assign(trashedPhoto, [members[0]]); return Task.CompletedTask; }, "manual Assign refuses trashed photo");

    Check(!sel.IncludeArchived, "archived photos skipped by default");
    Check(!sel.CanChoose(sharedA), "archived photo cannot be chosen while IncludeArchived is off");
    await Refused(() => { sel.Assign(sharedA, [members[0]]); return Task.CompletedTask; }, "manual Assign refuses archived photo by default");

    sel.Rules["Sky"].Include = members[0];
    sel.Rules["Fern"].Include = members[1];
    sel.Rules["Reed"].Include = members[2];
    sel.ApplyRules();
    Check(sel.Get(trashedPhoto) == null && sel.IsBlocked(trashedPhoto), "trashed photo excluded by ApplyRules");
    Check(sel.Get(sharedA) == null, "archived photo skipped by default");
    Check(sel.Count == 4, $"expected 4 selected with archived skipped by default, got {sel.Count}");

    sel.SetIncludeArchived(true);
    sel.ApplyRules();
    Check(sel.Get(sharedA) != null && sel.Count == 5, "enabling IncludeArchived includes archived photo");
    sel.SetIncludeArchived(false);
    Check(sel.Get(sharedA) == null && sel.Count == 4, "disabling IncludeArchived removes archived photo");

    // Midnight capture timestamp shifts date cleanly across time zones.
    var midnight = ByEnd("midnight.jpg");
    sel.SetTimeZone(TimeZoneInfo.CreateCustomTimeZone("UTC+2", TimeSpan.FromHours(2), "UTC+2", "UTC+2"));
    Check(sel.EffectiveDate(midnight) == new DateOnly(2024, 6, 16), "midnight UTC photo rolls to next day in UTC+2");
    sel.SetTimeZone(TimeZoneInfo.CreateCustomTimeZone("UTC-2", TimeSpan.FromHours(-2), "UTC-2", "UTC-2"));
    Check(sel.EffectiveDate(midnight) == new DateOnly(2024, 6, 15), "midnight UTC photo stays previous day in UTC-2");

    // 3. Streaming ZIP entry via Open() + SendWithState without leaving unpacked files, and detecting modified ZIP on resume.
    string tempPathUsed;
    using (var stream = cross.Open())
    {
        tempPathUsed = stream.Name;
        using var reader = new StreamReader(stream, Encoding.UTF8, leaveOpen: true);
        Check(reader.ReadToEnd() == "cross-bytes", "ZIP Photo.Open reads exact entry bytes");
    }
    Check(!File.Exists(tempPathUsed), "DeleteOnClose leaves zero unpacked files on disk");

    // Upload ZIP-backed photos through SendWithState (verifying AlbumClient handles Archive-backed photos).
    var sdir = Path.Combine(parentRoot, "w2-state");
    var sendSel = new Selection(lib, await client.Connect("https://w2.home.test/"));
    sendSel.Assign(cross, [sendSel.Album.Info.Members[0]]);
    var outcome = await client.SendWithState(sendSel, "w2-key", new StateStore(sdir), null, default);
    Check(outcome.Summary == new Summary(1, 0, 0, 0) && outcome.Skipped.Length == 0, "ZIP-backed photo uploads cleanly via SendWithState");

    // Modifying the ZIP file on disk before Open()/Recheck() triggers Library.Changed().
    File.AppendAllText(part1, "tamper");
    await Refused(() => { using var _ = cross.Open(); return Task.CompletedTask; }, "modified ZIP archive detected on Open");
    lib.ReleaseArchives();

    // 3b. Missing/corrupt part safety ("never guess"): exact sidecars still match, non-exact truncated/title matches become Ambiguous.
    var incDir = Path.Combine(parentRoot, "w2-incomplete");
    Directory.CreateDirectory(incDir);
    string inc1 = Path.Combine(incDir, "takeout-inc-001.zip");
    string inc3 = Path.Combine(incDir, "takeout-inc-003.zip"); // 002 is missing!
    string inc4 = Path.Combine(incDir, "takeout-inc-004.zip"); // corrupt ZIP part
    string sharedPrefix = new string('x', 46);
    using (var zi1 = ZipFile.Open(inc1, ZipArchiveMode.Create))
    {
        AddZipEntry(zi1, "Takeout/Google Photos/Long/" + sharedPrefix + "xx2.jpg", "two-bytes", fixedTime);
        AddZipEntry(zi1, "Takeout/Google Photos/Long/" + sharedPrefix + ".json",
            """{"people":[{"name":"Fern"}]}""");
        AddZipEntry(zi1, "Takeout/Google Photos/Other/Title.jpg", "title-bytes", fixedTime);
        AddZipEntry(zi1, "Takeout/Google Photos/Other/extra.json",
            """{"title":"Title.jpg","people":[{"name":"Sky"}]}""");
        AddZipEntry(zi1, "Takeout/Google Photos/Other/exact.jpg", "exact-bytes", fixedTime);
        AddZipEntry(zi1, "Takeout/Google Photos/Other/exact.jpg.json",
            """{"people":[{"name":"Sky"}]}""");
    }
    using (var zi3 = ZipFile.Open(inc3, ZipArchiveMode.Create))
    {
        AddZipEntry(zi3, "Takeout/Google Photos/Other/part3.jpg", "p3-bytes", fixedTime);
    }
    File.WriteAllText(inc4, "corrupt-zip-header");
    var incLib = Library.Scan(incDir, takeout: true);
    Check(incLib.MissingParts != null && incLib.MissingParts.SequenceEqual(["takeout-inc-002.zip"]),
        "missing part 002 detected in incomplete export");
    Check(incLib.CorruptEntries >= 1 && incLib.Counts().Contains("takeout-inc-004.zip"),
        "corrupt part filename named in Counts()");
    Check(incLib.Photos.Single(p => p.Relative.EndsWith("xx2.jpg", StringComparison.OrdinalIgnoreCase)).Data.Status == Match.Ambiguous,
        "truncated sidecar becomes Ambiguous when a ZIP part is missing");
    Check(incLib.Photos.Single(p => p.Relative.EndsWith("Title.jpg", StringComparison.OrdinalIgnoreCase)).Data.Status == Match.Ambiguous,
        "title-only match becomes Ambiguous when a ZIP part is missing");
    Check(incLib.Photos.Single(p => p.Relative.EndsWith("exact.jpg", StringComparison.OrdinalIgnoreCase)).Data.Status == Match.Matched,
        "exact primary sidecar still matches when another part is missing");
    incLib.ReleaseArchives();

    // 3c. Folder with takeout-*.zip + stray loose photo + unrelated .zip reads takeout-*.zip and reports loose photo separately.
    var mixDir = Path.Combine(parentRoot, "w2-mixed-downloads");
    Directory.CreateDirectory(mixDir);
    File.WriteAllText(Path.Combine(mixDir, "stray-download.jpg"), "stray-loose-photo");
    using (var zOther = ZipFile.Open(Path.Combine(mixDir, "other-backup.zip"), ZipArchiveMode.Create))
        AddZipEntry(zOther, "Other/unrelated.jpg", "unrelated-bytes", fixedTime);
    using (var zTakeout = ZipFile.Open(Path.Combine(mixDir, "takeout-20260201-001.zip"), ZipArchiveMode.Create))
    {
        AddZipEntry(zTakeout, "Takeout/Google Photos/Photos from 2025/real.jpg", "real-bytes", fixedTime);
        AddZipEntry(zTakeout, "Takeout/Google Photos/Photos from 2025/real.jpg.json", """{"people":[{"name":"Sky"}]}""");
    }
    var mixLib = Library.Scan(mixDir, takeout: true);
    Check(mixLib.Photos.Count == 1 && mixLib.Photos[0].Relative.EndsWith("real.jpg", StringComparison.OrdinalIgnoreCase),
        "takeout-*.zip is read even when a stray loose photo exists, and unrelated other-backup.zip is ignored");
    Check(mixLib.LoosePhotosIgnored == 1 && mixLib.Counts().Contains("Loose photos in folder"),
        "stray loose photo count is reported separately");
    // Sidecar memory cap check.
    await Refused(() => { Library.ScanArchives(mixLib.ArchivePaths!, default, null, mixDir, maxTotalSidecarBytes: 10); return Task.CompletedTask; },
        "sidecar memory cap throws clear ImportProblem");
    mixLib.ReleaseArchives();

    // 3d. One unreadable/corrupt ZIP photo skips with Unreadable and lets good photos finish (including on Resume).
    var badEntryDir = Path.Combine(parentRoot, "w2-corrupt-entry");
    Directory.CreateDirectory(badEntryDir);
    string badEntryZip = Path.Combine(badEntryDir, "takeout-badentry-001.zip");
    using (var zb = ZipFile.Open(badEntryZip, ZipArchiveMode.Create))
    {
        AddZipEntry(zb, "Takeout/Google Photos/Photos from 2025/good1.jpg", "good-one-bytes-111", fixedTime);
        AddZipEntry(zb, "Takeout/Google Photos/Photos from 2025/good1.jpg.json", """{"people":[{"name":"Sky"}]}""");
        var bad = zb.CreateEntry("Takeout/Google Photos/Photos from 2025/corrupt-mid.jpg", CompressionLevel.Optimal);
        bad.LastWriteTime = fixedTime;
        using (var bw = new StreamWriter(bad.Open(), new UTF8Encoding(false)))
            bw.Write(string.Concat(Enumerable.Range(0, 150).Select(i => $"chunk-{i:D4}-{(i * 7919) % 997}-")));
        AddZipEntry(zb, "Takeout/Google Photos/Photos from 2025/corrupt-mid.jpg.json", """{"people":[{"name":"Sky"}]}""");
        AddZipEntry(zb, "Takeout/Google Photos/Photos from 2025/good2.jpg", "good-two-bytes-222", fixedTime);
        AddZipEntry(zb, "Takeout/Google Photos/Photos from 2025/good2.jpg.json", """{"people":[{"name":"Sky"}]}""");
    }
    // Corrupt the compressed stream bytes right after the local header for corrupt-mid.jpg so deflate throws InvalidDataException.
    byte[] rawZip = File.ReadAllBytes(badEntryZip);
    byte[] nameBytes = Encoding.UTF8.GetBytes("corrupt-mid.jpg");
    int hdrPos = rawZip.AsSpan().IndexOf(nameBytes);
    Check(hdrPos > 0, "located corrupt-mid.jpg local header");
    for (int b = hdrPos + nameBytes.Length + 4; b < hdrPos + nameBytes.Length + 60 && b < rawZip.Length; b++)
        rawZip[b] ^= 0xFF;
    File.WriteAllBytes(badEntryZip, rawZip);

    var badLib = Library.Scan(badEntryDir, takeout: true);
    var badServer = new ResumeSimulated();
    using var badClient = new AlbumClient(badServer, retryDelay: TimeSpan.FromMilliseconds(5));
    var badSel = new Selection(badLib, await badClient.Connect("https://w2-bad.home.test/"));
    badSel.Rules["Sky"].Include = badSel.Album.Info.Members[0];
    badSel.ApplyRules();
    Check(badSel.Count == 3, "all 3 ZIP photos initially selected");
    var badState = new StateStore(Path.Combine(parentRoot, "w2-bad-state"));
    var badOut1 = await badClient.SendWithState(badSel, "w2-bad-key", badState, null, default);
    Check(badOut1.Summary.Added == 2, $"expected 2 good photos uploaded past 1 corrupt ZIP entry, got {badOut1.Summary.Added}");
    Check(badOut1.Skipped.Length == 1 && badOut1.Skipped[0].Reason == SkipReason.Unreadable,
        "corrupt ZIP photo skipped with SkipReason.Unreadable instead of stopping import");
    // Resume / second run also skips the corrupt photo without failing.
    var badOut2 = await badClient.SendWithState(badSel, "w2-bad-key", badState, null, default);
    Check(badOut2.Summary.AlreadyInAlbum == 2 && badOut2.Skipped.Length == 1 && badOut2.Skipped[0].Reason == SkipReason.Unreadable,
        "second run / resume continues past unreadable ZIP photo cleanly");
    badLib.ReleaseArchives();

    // 4. Shared 19-row Fixtures/Takeout.json check (reads repo fixture once merged, falls back to agreed contract copy).
    const string fallbackTakeoutFixture = """
    {
      "version": 1,
      "parts": 2,
      "zone": "Europe/Helsinki",
      "counts": {"matched": 12, "ambiguous": 3, "invalid": 1, "missing": 3, "photos": 19, "uniqueBytes": 17},
      "photos": [
        {"part": 1, "path": "Year/Park.jpg", "bytesKey": "green", "expected": {"match": "matched", "people": ["Sky"], "day": "2024-01-02", "favorite": true}},
        {"part": 2, "path": "Other/Park.jpg", "bytesKey": "blue", "expected": {"match": "matched", "people": ["Reed"], "archived": true}},
        {"part": 1, "path": "Other/Park-edited.jpg", "bytesKey": "edited", "expected": {"match": "matched", "people": ["Reed"], "archived": true}},
        {"part": 2, "path": "Year/Snow(1).jpg", "bytesKey": "snow", "expected": {"match": "matched", "people": ["Sky"], "trashed": false}},
        {"part": 1, "path": "Year/Snow(2).jpg", "bytesKey": "snow2", "expected": {"match": "matched", "people": ["Reed"]}},
        {"part": 1, "path": "Year/Snow(3).jpg", "bytesKey": "snow3", "expected": {"match": "matched", "people": ["Sky"]}},
        {"part": 1, "path": "Cliffs/Été 🌱.heic", "bytesKey": "summer", "expected": {"match": "matched", "people": ["Fern"]}},
        {"part": 1, "path": "Long/Sunset-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx😀🌱-day.jpg", "bytesKey": "sunset", "expected": {"match": "matched", "people": ["Sky"]}},
        {"part": 1, "path": "Long/xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx1.jpg", "bytesKey": "one", "expected": {"match": "ambiguous", "people": []}},
        {"part": 1, "path": "Long/xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx2.jpg", "bytesKey": "two", "expected": {"match": "ambiguous", "people": []}},
        {"part": 1, "path": "Other/Title.jpg", "bytesKey": "title", "expected": {"match": "matched", "people": ["Fern"]}},
        {"part": 1, "path": "Other/Choice.jpg", "bytesKey": "amb", "expected": {"match": "ambiguous", "people": []}},
        {"part": 1, "path": "Other/Bad.png", "bytesKey": "bad", "expected": {"match": "invalid", "people": []}},
        {"part": 1, "path": "Other/Discard.jpg", "bytesKey": "trash", "expected": {"match": "matched", "people": ["Sky"], "trashed": true}},
        {"part": 1, "path": "Album/Discard.jpg", "bytesKey": "trash", "expected": {"match": "missing", "people": []}},
        {"part": 1, "path": "Album/Day.jpg", "bytesKey": "green", "expected": {"match": "matched", "people": ["Reed"], "favorite": false, "archived": false}},
        {"part": 1, "path": "Album/Fresh.webp", "bytesKey": "unlabeled", "expected": {"match": "missing", "people": []}},
        {"part": 1, "path": "Year/Pond.jpg", "bytesKey": "pond", "expected": {"match": "matched", "people": ["Sky"]}},
        {"part": 1, "path": "Other/Pond.jpg", "bytesKey": "lake", "expected": {"match": "missing", "people": []}}
      ],
      "sidecars": [
        {"part": 2, "path": "Year/Park.jpg.supplemental-metadata.json", "json": {"people": [{"name": "Sky"}, {"name": "Sky"}], "title": "Park.jpg", "photoTakenTime": {"timestamp": "1704151800"}, "favorited": true}},
        {"part": 1, "path": "Other/Park.jpg.json", "json": {"people": [{"name": "Reed"}], "archived": true}},
        {"part": 1, "path": "Year/Snow.jpg.supplemental-metadata(1).json", "json": {"people": [{"name": "Sky"}], "trashed": false}},
        {"part": 1, "path": "Year/Snow.jpg(2).json", "json": {"people": [{"name": "Reed"}]}},
        {"part": 1, "path": "Year/Snow.jpg(3).supplemental-metadata.json", "json": {"people": [{"name": "Sky"}]}},
        {"part": 2, "path": "Cliffs/Été 🌱.heic.json", "json": {"people": [{"name": "Fern"}]}},
        {"part": 1, "path": "Long/Sunset-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx😀🌱.json", "json": {"people": [{"name": "Sky"}]}},
        {"part": 1, "path": "Long/xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx.json", "json": {"people": [{"name": "Fern"}]}},
        {"part": 1, "path": "Other/extra.json", "json": {"people": [{"name": "Fern"}], "title": "Title.jpg"}},
        {"part": 1, "path": "Other/Choice.jpg.json", "json": {"people": [{"name": "Sky"}]}},
        {"part": 1, "path": "Other/Choice.jpg.supplemental-metadata.json", "json": {"people": [{"name": "Reed"}]}},
        {"part": 2, "path": "Other/Bad.png.json", "raw": "{"},
        {"part": 1, "path": "Other/Discard.jpg.json", "json": {"people": [{"name": "Sky"}], "trashed": true}},
        {"part": 1, "path": "Album/Day.jpg.json", "json": {"people": [{"name": "Reed"}], "favorited": false, "archived": false}},
        {"part": 1, "path": "Year/Pond.jpg.json", "json": {"people": [{"name": "Sky"}], "title": "Pond.jpg"}}
      ]
    }
    """;

    static string? FindTakeoutFixture()
    {
        foreach (var start in new[] { Environment.CurrentDirectory, AppContext.BaseDirectory })
        {
            var cur = new DirectoryInfo(start);
            while (cur != null)
            {
                string candidate = Path.Combine(cur.FullName, "Fixtures", "Takeout.json");
                if (File.Exists(candidate)) return candidate;
                cur = cur.Parent;
            }
        }
        return null;
    }

    string sharedJson = FindTakeoutFixture() is { } fp ? File.ReadAllText(fp) : fallbackTakeoutFixture;
    var sharedDir = Path.Combine(parentRoot, "w2-shared-takeout");
    Directory.CreateDirectory(sharedDir);
    using (var doc = JsonDocument.Parse(sharedJson))
    {
        var rootEl = doc.RootElement;
        int partsCount = rootEl.GetProperty("parts").GetInt32();
        var archives = new Dictionary<int, ZipArchive>();
        try
        {
            for (int partNum = 1; partNum <= partsCount; partNum++)
            {
                string p = Path.Combine(sharedDir, $"takeout-shared-{partNum:000}.zip");
                archives[partNum] = ZipFile.Open(p, ZipArchiveMode.Create);
            }
            foreach (var pEl in rootEl.GetProperty("photos").EnumerateArray())
            {
                int partNum = pEl.GetProperty("part").GetInt32();
                string rel = pEl.GetProperty("path").GetString()!;
                string key = pEl.GetProperty("bytesKey").GetString()!;
                AddZipEntry(archives[partNum], "Takeout/Google Photos/" + rel, "bytes:" + key, fixedTime);
            }
            foreach (var sEl in rootEl.GetProperty("sidecars").EnumerateArray())
            {
                int partNum = sEl.GetProperty("part").GetInt32();
                string rel = sEl.GetProperty("path").GetString()!;
                string body = sEl.TryGetProperty("raw", out var rawEl)
                    ? rawEl.GetString()!
                    : sEl.GetProperty("json").GetRawText();
                AddZipEntry(archives[partNum], "Takeout/Google Photos/" + rel, body, fixedTime);
            }
        }
        finally
        {
            foreach (var a in archives.Values) a.Dispose();
        }

        var sharedLib = Library.Scan(sharedDir, takeout: true);
        var expectedCounts = rootEl.GetProperty("counts");
        var rawPhotos = sharedLib.RawPhotos ?? sharedLib.Photos;
        Check(rawPhotos.Count == expectedCounts.GetProperty("photos").GetInt32(),
            $"shared Takeout expected {expectedCounts.GetProperty("photos").GetInt32()} raw photos, got {rawPhotos.Count}");
        Check(sharedLib.Photos.Count == expectedCounts.GetProperty("uniqueBytes").GetInt32(),
            $"shared Takeout expected {expectedCounts.GetProperty("uniqueBytes").GetInt32()} unique photos, got {sharedLib.Photos.Count}");
        Check(sharedLib.DuplicateCount == rawPhotos.Count - sharedLib.Photos.Count,
            $"shared Takeout duplicate count mismatch: {sharedLib.DuplicateCount}");
        Check(rawPhotos.Count(p => p.Data.Status == Match.Matched) == expectedCounts.GetProperty("matched").GetInt32(),
            "shared Takeout matched count");
        Check(rawPhotos.Count(p => p.Data.Status == Match.Ambiguous) == expectedCounts.GetProperty("ambiguous").GetInt32(),
            "shared Takeout ambiguous count");
        Check(rawPhotos.Count(p => p.Data.Status == Match.Invalid) == expectedCounts.GetProperty("invalid").GetInt32(),
            "shared Takeout invalid count");
        Check(rawPhotos.Count(p => p.Data.Status == Match.Missing) == expectedCounts.GetProperty("missing").GetInt32(),
            "shared Takeout missing count");

        // Verify deduplicated aggregates: Discard stays trashed, Park merges Sky+Reed and keeps favorited=true.
        var dedupDiscard = sharedLib.Photos.Single(p => p.Relative.Replace('\\', '/').EndsWith("Discard.jpg", StringComparison.OrdinalIgnoreCase));
        Check(dedupDiscard.Data.Trashed == true, "deduplicated Discard.jpg preserves trashed=true from year/other copy");
        var dedupPark = sharedLib.Photos.Single(p => p.Relative.Replace('\\', '/').EndsWith("/Year/Park.jpg", StringComparison.OrdinalIgnoreCase));
        Check(dedupPark.Data.People.Order(StringComparer.Ordinal).SequenceEqual(["Reed", "Sky"]) && dedupPark.Data.Favorited == true,
            "deduplicated Year/Park.jpg merges people across exact copies and keeps favorited=true");
        Check(sharedLib.DuplicateConflicts != null && sharedLib.DuplicateConflicts.Length >= 2,
            "deduplicated Takeout fixture reports local metadata conflicts");

        var helsinki = TimeZoneInfo.FindSystemTimeZoneById(OperatingSystem.IsWindows() ? "FLE Standard Time" : "Europe/Helsinki");
        var sharedSel = new Selection(sharedLib, dest);
        sharedSel.SetTimeZone(helsinki);

        foreach (var pEl in rootEl.GetProperty("photos").EnumerateArray())
        {
            string rel = pEl.GetProperty("path").GetString()!;
            var exp = pEl.GetProperty("expected");
            var photo = rawPhotos.Single(p => p.Relative.Replace('\\', '/').EndsWith("/" + rel, StringComparison.OrdinalIgnoreCase));
            string gotMatch = photo.Data.Status.ToString().ToLowerInvariant();
            string wantMatch = exp.GetProperty("match").GetString()!;
            Check(gotMatch == wantMatch, $"shared Takeout {rel}: expected {wantMatch}, got {gotMatch}");
            var wantPeople = exp.GetProperty("people").EnumerateArray().Select(x => x.GetString()!).Order(StringComparer.Ordinal).ToArray();
            var gotPeople = photo.Data.People.Order(StringComparer.Ordinal).ToArray();
            Check(gotPeople.SequenceEqual(wantPeople), $"shared Takeout {rel}: people mismatch");
            if (exp.TryGetProperty("day", out var dayEl))
                Check(sharedSel.EffectiveDate(photo)?.ToString("yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture) == dayEl.GetString(),
                    $"shared Takeout {rel}: day mismatch");
            bool? wantTrash = exp.TryGetProperty("trashed", out var tEl) ? tEl.GetBoolean() : null;
            bool? wantArch = exp.TryGetProperty("archived", out var aEl) ? aEl.GetBoolean() : null;
            bool? wantFav = exp.TryGetProperty("favorite", out var fEl) ? fEl.GetBoolean() : null;
            Check(photo.Data.Trashed == wantTrash, $"shared Takeout {rel}: trashed mismatch");
            Check(photo.Data.Archived == wantArch, $"shared Takeout {rel}: archived mismatch");
            Check(photo.Data.Favorited == wantFav, $"shared Takeout {rel}: favorite mismatch");
        }
        sharedLib.ReleaseArchives();
    }
}

static async Task CheckDuplicatesAndResendG4(string parentRoot)
{
    static void AddZip(ZipArchive archive, string entryPath, string content, DateTimeOffset modified)
    {
        var entry = archive.CreateEntry(entryPath, CompressionLevel.Fastest);
        entry.LastWriteTime = modified;
        using var s = entry.Open();
        byte[] data = Encoding.UTF8.GetBytes(content);
        s.Write(data, 0, data.Length);
    }

    // 1. Intra-export deduplication: aggregate restrictions across copies before selection, report conflicts,
    //    and NEVER merge edited variants by filename when bytes differ.
    var dedupDir = Path.Combine(parentRoot, "w3-dedup");
    Directory.CreateDirectory(dedupDir);
    var t1 = new DateTimeOffset(2025, 5, 10, 12, 0, 0, TimeSpan.Zero);
    using (var z = ZipFile.Open(Path.Combine(dedupDir, "takeout-001.zip"), ZipArchiveMode.Create))
    {
        // Copy 1 in year folder has excluded person Pine; Copy 2 in Album has no labels -> merged & blocked!
        AddZip(z, "Takeout/Google Photos/Photos from 2025/blocked-dup.jpg", "EXACT-BLOCKED-BYTES", t1);
        AddZip(z, "Takeout/Google Photos/Photos from 2025/blocked-dup.jpg.json",
            """{"people":[{"name":"Sky"},{"name":"Pine"}],"photoTakenTime":{"timestamp":"1746878400"}}""", t1);
        AddZip(z, "Takeout/Google Photos/Album Trip/blocked-dup.jpg", "EXACT-BLOCKED-BYTES", t1);
        AddZip(z, "Takeout/Google Photos/Album Trip/blocked-dup.jpg.json",
            """{"people":[{"name":"Sky"}],"photoTakenTime":{"timestamp":"1746878400"}}""", t1);

        // Copy 1 trashed, Copy 2 in Album not trashed -> trashed wins + conflict recorded!
        AddZip(z, "Takeout/Google Photos/Photos from 2025/trash-dup.jpg", "EXACT-TRASH-BYTES", t1);
        AddZip(z, "Takeout/Google Photos/Photos from 2025/trash-dup.jpg.json",
            """{"people":[{"name":"Sky"}],"trashed":true,"photoTakenTime":{"timestamp":"1746878400"}}""", t1);
        AddZip(z, "Takeout/Google Photos/Album Trip/trash-dup.jpg", "EXACT-TRASH-BYTES", t1);

        // Edited variant has different bytes -> NEVER merged by name!
        AddZip(z, "Takeout/Google Photos/Photos from 2025/sunset.jpg", "ORIGINAL-SUNSET-BYTES", t1);
        AddZip(z, "Takeout/Google Photos/Photos from 2025/sunset.jpg.json",
            """{"people":[{"name":"Sky"}],"photoTakenTime":{"timestamp":"1746878400"}}""", t1);
        AddZip(z, "Takeout/Google Photos/Photos from 2025/sunset-edited.jpg", "EDITED-SUNSET-DIFFERENT-BYTES", t1);
    }

    var dedupLib = Library.Scan(dedupDir, takeout: true);
    Check(dedupLib.Photos.Count == 4, $"dedup expected 4 unique photos (2 merged + 2 unmerged edited), got {dedupLib.Photos.Count}");
    Check(dedupLib.DuplicateCount == 2, $"expected 2 duplicates collapsed, got {dedupLib.DuplicateCount}");
    Check(dedupLib.DuplicateConflicts != null && dedupLib.DuplicateConflicts.Length == 2, "expected 2 duplicate conflicts recorded");
    Check(dedupLib.Counts().Contains("Exact duplicates merged   2"), "Counts reports merged duplicates");
    Check(dedupLib.Counts().Contains("Duplicate metadata conflicts"), "Counts reports duplicate conflicts");

    var dedupServer = new ExactUpdateSimulated();
    using var dedupClient = new AlbumClient(dedupServer, retryDelay: TimeSpan.FromMilliseconds(5));
    var dedupAlbum = await dedupClient.Connect("https://g4.home.test/");
    var dedupSel = new Selection(dedupLib, dedupAlbum);
    dedupSel.Rules["Sky"].Include = dedupAlbum.Info.Members.Single(m => m.Id == "sky");
    dedupSel.Rules["Pine"].KeepOut = true;
    dedupSel.ApplyRules();
    Check(dedupSel.Blocked == 2, $"expected 2 blocked (1 KeepOut + 1 trashed), got {dedupSel.Blocked}");
    Check(dedupSel.IsBlocked(dedupLib.Photos.Single(p => p.Relative.EndsWith("blocked-dup.jpg", StringComparison.OrdinalIgnoreCase))),
        "excluded person on year copy blocks album duplicate");
    Check(dedupSel.TrashedCount == 1, "trashed year copy wins over non-trashed album duplicate");
    Check(dedupSel.Count == 2, "only original sunset and edited sunset remain selected (never merged by name)");

    // 2. G4 30-photo bidirectional acceptance test across two clean PCs, different ZIPs, paths, and mtimes!
    async Task RunBidirectional(string tag, bool simulateDisconnect)
    {
        var server = new ExactUpdateSimulated { TransientDisconnects = simulateDisconnect ? 1 : 0 };
        using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
        var url = new Uri("https://g4.home.test/");
        var album = await client.Connect(url.AbsoluteUri);
        Check(album.Info.SupportsExactComparison, $"{tag}: HTTPS album advertises exact comparison");
        var sky = album.Info.Members.Single(m => m.Id == "sky");
        var fern = album.Info.Members.Single(m => m.Id == "fern");

        // Build 30 synthetic photos for PC A in one ZIP structure & timestamp.
        var dirA = Path.Combine(parentRoot, $"g4-{tag}-pcA");
        Directory.CreateDirectory(dirA);
        var timeA = new DateTimeOffset(2024, 3, 1, 10, 0, 0, TimeSpan.Zero);
        using (var za = ZipFile.Open(Path.Combine(dirA, "takeout-a-001.zip"), ZipArchiveMode.Create))
        {
            for (int i = 1; i <= 30; i++)
            {
                string payload = $"synthetic-photo-bytes-{tag}-{i:D2}-" + new string('A', 64 + i);
                AddZip(za, $"Takeout/Google Photos/Photos from 2024/IMG_{i:D2}.jpg", payload, timeA);
                AddZip(za, $"Takeout/Google Photos/Photos from 2024/IMG_{i:D2}.jpg.json",
                    "{\"people\":[{\"name\":\"Sky\"}],\"photoTakenTime\":{\"timestamp\":\"" + (1709287200 + i * 60) + "\"}}", timeA);
            }
        }

        // Step 1: PC A sends all 30 photos.
        var libA = Library.Scan(dirA, takeout: true);
        var selA = new Selection(libA, album);
        selA.Rules["Sky"].Include = sky;
        selA.ApplyRules();
        Check(selA.Count == 30, $"{tag}: PC A selected 30 photos");
        var stateA = new StateStore(Path.Combine(parentRoot, $"g4-{tag}-stateA"));
        var resA = await client.SendWithState(selA, $"key-A-{tag}", stateA, null, default);
        Check(resA.Summary.Added == 30 && server.UploadedImageBytes > 0, $"{tag}: PC A uploaded 30 photos");
        long bytesAfterA = server.UploadedImageBytes;

        // Step 2: Clean PC B has the SAME 30 photos in DIFFERENT ZIPs (split across 2 parts), DIFFERENT paths, DIFFERENT mtimes!
        var dirB = Path.Combine(parentRoot, $"g4-{tag}-pcB");
        Directory.CreateDirectory(dirB);
        var timeB = new DateTimeOffset(2026, 11, 20, 18, 30, 0, TimeSpan.Zero);
        using (var zb1 = ZipFile.Open(Path.Combine(dirB, "takeout-b-001.zip"), ZipArchiveMode.Create))
        using (var zb2 = ZipFile.Open(Path.Combine(dirB, "takeout-b-002.zip"), ZipArchiveMode.Create))
        {
            for (int i = 1; i <= 30; i++)
            {
                var targetZip = i <= 15 ? zb1 : zb2;
                string payload = $"synthetic-photo-bytes-{tag}-{i:D2}-" + new string('A', 64 + i);
                AddZip(targetZip, $"Takeout/Google Photos/Copied Year/RENAMED_{i:D2}.jpg", payload, timeB);
                AddZip(targetZip, $"Takeout/Google Photos/Copied Year/RENAMED_{i:D2}.jpg.json",
                    "{\"people\":[{\"name\":\"Sky\"}],\"photoTakenTime\":{\"timestamp\":\"" + (1709287200 + i * 60) + "\"}}", timeB);
            }
        }
        var cookie = await client.SignInAdmin(url, "Admin", "secret-pass");
        var libB = Library.Scan(dirB, takeout: true);
        var selB = new Selection(libB, await client.Connect(url.AbsoluteUri));
        selB.Rules["Sky"].Include = sky;
        selB.ApplyRules();
        var stateB = new StateStore(Path.Combine(parentRoot, $"g4-{tag}-stateB"));
        // SendWithExactMatch with approveUpdates == null MUST refuse rather than silently approving updates!
        await Refused(() => client.SendWithExactMatch(selB, $"key-B-noapp-{tag}", cookie, stateB, null, default, approveUpdates: null),
            $"{tag}: SendWithExactMatch without explicit approval callback must refuse");
        var outB = await client.SendWithExactMatch(selB, $"key-B-{tag}", cookie, stateB, null, default,
            operationSeed: $"op-{tag}-step2", approveUpdates: _ => Task.FromResult(true));
        Check(outB.AlreadyMatched == 30, $"{tag}: PC B matched all 30 photos by SHA, got {outB.AlreadyMatched}");
        Check(outB.UploadedImageBytes == 0 && server.UploadedImageBytes == bytesAfterA,
            $"{tag}: PC B sent 0 image bytes for 30 exact matches");
        Check(outB.LinksAdded == 30 && outB.NamesAdded == 0, $"{tag}: PC B linked 30 records with 0 name changes");

        // Step 3: Add a new name (Fern) to 1 existing photo AND add 1 brand-new 31st photo!
        var dirB2 = Path.Combine(parentRoot, $"g4-{tag}-pcB-step3");
        Directory.CreateDirectory(dirB2);
        string newPhotoBytes = $"synthetic-brand-new-31-{tag}-bytes";
        using (var zb3 = ZipFile.Open(Path.Combine(dirB2, "takeout-b3-001.zip"), ZipArchiveMode.Create))
        {
            for (int i = 1; i <= 30; i++)
            {
                string payload = $"synthetic-photo-bytes-{tag}-{i:D2}-" + new string('A', 64 + i);
                AddZip(zb3, $"Takeout/Google Photos/Step3/P_{i:D2}.jpg", payload, timeB.AddDays(1));
                string peopleJson = i == 7
                    ? """[{"name":"Sky"},{"name":"Fern"}]"""
                    : """[{"name":"Sky"}]""";
                AddZip(zb3, $"Takeout/Google Photos/Step3/P_{i:D2}.jpg.json",
                    "{\"people\":" + peopleJson + ",\"photoTakenTime\":{\"timestamp\":\"" + (1709287200 + i * 60) + "\"}}",
                    timeB.AddDays(1));
            }
            AddZip(zb3, "Takeout/Google Photos/Step3/P_31_NEW.jpg", newPhotoBytes, timeB.AddDays(1));
            AddZip(zb3, "Takeout/Google Photos/Step3/P_31_NEW.jpg.json",
                """{"people":[{"name":"Sky"}],"photoTakenTime":{"timestamp":"1709299999"}}""", timeB.AddDays(1));
        }
        var libB2 = Library.Scan(dirB2, takeout: true);
        var selB2 = new Selection(libB2, await client.Connect(url.AbsoluteUri));
        selB2.Rules["Sky"].Include = sky;
        selB2.Rules["Fern"].Include = fern;
        selB2.ApplyRules();
        long bytesBeforeStep3 = server.UploadedImageBytes;
        int uploadsBeforeStep3 = server.TotalUploads;
        var outB2 = await client.SendWithExactMatch(selB2, $"key-B2-{tag}", cookie, stateB, null, default,
            operationSeed: $"op-{tag}-step3", approveUpdates: _ => Task.FromResult(true));
        Check(outB2.AlreadyMatched == 30, $"{tag} step 3: 30 existing photos matched");
        Check(outB2.NamesAdded == 1, $"{tag} step 3: exactly 1 new name added, got {outB2.NamesAdded}");
        Check(outB2.Upload.Summary.Added == 1 && server.TotalUploads - uploadsBeforeStep3 == 1,
            $"{tag} step 3: exactly 1 new photo uploaded");
        Check(outB2.UploadedImageBytes == Encoding.UTF8.GetByteCount(newPhotoBytes)
            && server.UploadedImageBytes - bytesBeforeStep3 == Encoding.UTF8.GetByteCount(newPhotoBytes),
            $"{tag} step 3: uploaded exact bytes of only the 1 new photo");

        // Hidden album photo is NEVER disclosed by preview (returns 'unverified', matching import_update.py candidates()),
        // uploads, and is marked duplicate by the album without adding a new photo.
        var hiddenDir = Path.Combine(parentRoot, $"g4-{tag}-hidden");
        Directory.CreateDirectory(hiddenDir);
        string hiddenPayload = $"hidden-secret-photo-{tag}";
        server.SeedHiddenSha(Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(hiddenPayload))).ToLowerInvariant());
        File.WriteAllText(Path.Combine(hiddenDir, "secret.jpg"), hiddenPayload);
        var hiddenLib = Library.Scan(hiddenDir, takeout: false);
        var hiddenSel = new Selection(hiddenLib, await client.Connect(url.AbsoluteUri));
        hiddenSel.Assign(hiddenLib.Photos[0], [sky]);
        var hiddenOut = await client.SendWithExactMatch(hiddenSel, $"key-H-{tag}", cookie, stateB, null, default);
        Check(hiddenOut.AlreadyMatched == 0 && hiddenOut.UnresolvedOrHidden == 0
            && hiddenOut.Upload.Summary.Added == 0 && hiddenOut.Upload.Summary.AlreadyInAlbum == 1,
            $"{tag}: hidden photo is never disclosed in preview and server marks upload as duplicate");

        // Disputed album match returns 'review', uploads 0 bytes, and is counted separately from AlreadyInAlbum!
        var disputedDir = Path.Combine(parentRoot, $"g4-{tag}-disputed");
        Directory.CreateDirectory(disputedDir);
        string disputedPayload = $"disputed-match-photo-{tag}";
        server.SeedDisputedSha(Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(disputedPayload))).ToLowerInvariant());
        File.WriteAllText(Path.Combine(disputedDir, "disputed.jpg"), disputedPayload);
        var disputedLib = Library.Scan(disputedDir, takeout: false);
        var disputedSel = new Selection(disputedLib, await client.Connect(url.AbsoluteUri));
        disputedSel.Assign(disputedLib.Photos[0], [sky]);
        long bytesBeforeDisputed = server.UploadedImageBytes;
        var disputedOut = await client.SendWithExactMatch(disputedSel, $"key-D-{tag}", cookie, stateB, null, default);
        Check(disputedOut.UnresolvedOrHidden == 1 && disputedOut.UploadedImageBytes == 0
            && server.UploadedImageBytes == bytesBeforeDisputed
            && disputedOut.Upload.Summary.AlreadyInAlbum == 0,
            $"{tag}: disputed match uploads 0 bytes and is NOT counted in AlreadyInAlbum");
    }

    await RunBidirectional("win-to-clean", simulateDisconnect: false);
    await RunBidirectional("reverse-with-disconnect", simulateDisconnect: true);

    // 2b. Multi-page apply against realistic catalogRevision bump on apply (PageSize = 2, 5 photos = 3 pages!)
    {
        var mpServer = new ExactUpdateSimulated { PageSize = 2, AdminCookieName = "album_admin_8771_deadbeef" };
        using var mpClient = new AlbumClient(mpServer, retryDelay: TimeSpan.FromMilliseconds(5));
        var mpUrl = new Uri("https://mp.home.test/");
        var mpAlbum = await mpClient.Connect(mpUrl.AbsoluteUri);
        var mpSky = mpAlbum.Info.Members.Single(m => m.Id == "sky");
        var mpFern = mpAlbum.Info.Members.Single(m => m.Id == "fern");

        var mpDirA = Path.Combine(parentRoot, "w3-mp-a");
        var mpDirB = Path.Combine(parentRoot, "w3-mp-b");
        Directory.CreateDirectory(mpDirA);
        Directory.CreateDirectory(mpDirB);
        for (int i = 1; i <= 5; i++)
        {
            string body = $"multi-page-photo-payload-{i}-" + new string('M', 40 + i);
            File.WriteAllText(Path.Combine(mpDirA, $"a-{i}.jpg"), body);
            File.WriteAllText(Path.Combine(mpDirB, $"b-{i}.jpg"), body);
        }
        var mpLibA = Library.Scan(mpDirA, takeout: false);
        var mpSelA = new Selection(mpLibA, mpAlbum);
        foreach (var p in mpLibA.Photos) mpSelA.Assign(p, [mpSky]);
        await mpClient.SendWithState(mpSelA, "mp-key-a", new StateStore(Path.Combine(parentRoot, "w3-mp-state-a")), null, default);
        long bytesAfterMpA = mpServer.UploadedImageBytes;

        var mpCookie = await mpClient.SignInAdmin(mpUrl, "Admin", "pass");
        var mpLibB = Library.Scan(mpDirB, takeout: false);
        var mpSelB = new Selection(mpLibB, await mpClient.Connect(mpUrl.AbsoluteUri));
        foreach (var p in mpLibB.Photos) mpSelB.Assign(p, [mpSky, mpFern]);

        // Preview all 3 pages, verify Send without Apply STILL uploads 0 matched bytes (approval only controls Apply!),
        // then explicitly approve and apply page-by-page (even after >16 preview evictions clear page 1's old token!).
        var compared = await mpClient.CompareExactBySha(mpSelB, "mp-key-b", mpCookie);
        Check(compared.Pages.Count == 3 && compared.Summary.AlreadyInAlbum == 5 && compared.Summary.NamesToAdd == 5,
            $"multi-page preview should produce 3 pages for 5 photos at PageSize=2, got {compared.Pages.Count}");
        var sendWithoutApply = await mpClient.SendWithState(mpSelB, "mp-key-b",
            new StateStore(Path.Combine(parentRoot, "w3-mp-state-noapply")), null, default,
            compared.MatchedIds, compared.DisputedIds);
        Check(mpServer.UploadedImageBytes == bytesAfterMpA && sendWithoutApply.Summary.AlreadyInAlbum == 5,
            "Send without Apply must still upload 0 bytes for matched photos");

        // Evict all earlier preview tokens (>16 previews on the server); ApplyExactUpdates still succeeds on page 1
        // because it always re-previews page 1 against fresh catalogRevision and verifies PlansMatch!
        mpServer.EvictAllPreviewTokens();
        var applied = await mpClient.ApplyExactUpdates(mpSelB, "mp-key-b", mpCookie, compared);
        Check(applied.LinksAdded == 5 && applied.NamesAdded == 5,
            $"multi-page apply after token eviction should link 5 and add 5 names without 409, got links={applied.LinksAdded} names={applied.NamesAdded}");
        var sendAfterApply = await mpClient.SendWithState(mpSelB, "mp-key-b",
            new StateStore(Path.Combine(parentRoot, "w3-mp-state-b")), null, default,
            applied.MatchedIds, applied.DisputedIds);
        Check(mpServer.UploadedImageBytes == bytesAfterMpA && sendAfterApply.Summary.AlreadyInAlbum == 5,
            "multi-page send after apply uploads 0 bytes");

        // Mid-apply 409 race (catalogRevision moves between page 1 re-preview and apply) is rejected cleanly.
        var raceCompared = await mpClient.CompareExactBySha(mpSelB, "mp-key-b-race", mpCookie);
        mpServer.OnAfterPreview = () => mpServer.BumpRevision();
        await Refused(() => mpClient.ApplyExactUpdates(mpSelB, "mp-key-b-race", mpCookie, raceCompared),
            "mid-apply 409 conflict must be refused without reusing stale approval");
        mpServer.OnAfterPreview = null;

        // Simultaneous admin edit between page 1 and page 2 changes page 2's planned members -> ApplyExactUpdates refuses page 2!
        var driftCompared = await mpClient.CompareExactBySha(mpSelB, "mp-key-b-drift", mpCookie);
        mpServer.OnAfterApply = () => mpServer.MutateFirstTargetMembers("fern");
        await Refused(() => mpClient.ApplyExactUpdates(mpSelB, "mp-key-b-drift", mpCookie, driftCompared),
            "concurrent album edit changing page 2 proposal must be refused without applying");
        mpServer.OnAfterApply = null;

        // Bad row index from server is rejected cleanly.
        mpServer.ForceBadIndex = true;
        await Refused(() => mpClient.CompareExactBySha(mpSelB, "mp-key-b-badidx", mpCookie),
            "out-of-order preview row index must be rejected");
        mpServer.ForceBadIndex = false;

        // VerifyAlbum catches Scans or RecordsSenders change while ignoring CatalogRevision.
        var verifySel = new Selection(mpLibB, await mpClient.Connect(mpUrl.AbsoluteUri));
        verifySel.Assign(mpLibB.Photos[0], [mpSky]);
        mpServer.BumpRevision();
        await mpClient.Compare(verifySel, "mp-verify-rev", default); // CatalogRevision bump alone is allowed
        mpServer.AdvertiseScans = true;
        await Refused(() => mpClient.Compare(verifySel, "mp-verify-scans", default),
            "VerifyAlbum must refuse when Scans flag changes");
        mpServer.AdvertiseScans = false;
        mpServer.AdvertiseRecordsSenders = true;
        await Refused(() => mpClient.Compare(verifySel, "mp-verify-senders", default),
            "VerifyAlbum must refuse when RecordsSenders flag changes");
        mpServer.AdvertiseRecordsSenders = false;

        // Unreadable / locked photo during SHA compare is skipped as FileInUse without stopping the remaining photos!
        string lockedPath = Path.Combine(mpDirB, "b-1.jpg");
        using (var exclusiveLock = new FileStream(lockedPath, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
        {
            var partialCompare = await mpClient.CompareExactBySha(mpSelB, "mp-key-b-locked", mpCookie);
            Check(partialCompare.Skipped.Count == 1 && partialCompare.Skipped[0].Reason == SkipReason.FileInUse,
                $"locked photo during SHA compare should be skipped as FileInUse, got {partialCompare.Skipped.Count}");
            Check(partialCompare.Summary.AlreadyInAlbum == 4,
                $"remaining 4 readable photos should still match during SHA compare, got {partialCompare.Summary.AlreadyInAlbum}");
        }
        // 2c. Restart + Resume after declined Apply NEVER widens the send back to the 30 known files!
        // Covers all three interruption points: (i) during pending batch upload, (ii) before a batch exists,
        // and (iii) between two batches (MaxBatch=1).
        {
            var decDirA = Path.Combine(parentRoot, "w3-decline-resume-a");
            var decDirB = Path.Combine(parentRoot, "w3-decline-resume-b");
            Directory.CreateDirectory(decDirA);
            Directory.CreateDirectory(decDirB);
            for (int i = 1; i <= 30; i++)
            {
                string bytes = $"declined-known-{i:D2}-payload";
                File.WriteAllText(Path.Combine(decDirA, $"k-{i:D2}.jpg"), bytes);
                File.WriteAllText(Path.Combine(decDirB, $"copy-{i:D2}.jpg"), bytes);
            }
            string newFile1 = "brand-new-unverified-photo-1";
            File.WriteAllText(Path.Combine(decDirB, "new-1.jpg"), newFile1);

            var decServer = new ExactUpdateSimulated { PageSize = 12 };
            using var seedClient = new AlbumClient(decServer, retryDelay: TimeSpan.FromMilliseconds(5));
            var decAlbum = await seedClient.Connect("https://g4-dec.home.test/");
            var seedLib = Library.Scan(decDirA, takeout: false);
            var seedSel = new Selection(seedLib, decAlbum);
            foreach (var p in seedLib.Photos) seedSel.Assign(p, [decAlbum.Info.Members[0]]);
            await seedClient.SendWithState(seedSel, "dec-seed-key",
                new StateStore(Path.Combine(parentRoot, "w3-dec-seed-state")), null, default);
            Check(decServer.TotalUploads == 30, "declined-resume seed uploaded 30 photos");

            // Case (i): Decline Apply, start Send (1 new photo out of 31), cut connection during batch upload,
            // restart with fresh AlbumClient + StateStore + Selection.RestoreFrom, and resume -> ONLY new-1.jpg sent!
            var stateDir1 = Path.Combine(parentRoot, "w3-dec-state-1");
            var store1 = new StateStore(stateDir1);
            using (var c1 = new AlbumClient(decServer, retryDelay: TimeSpan.FromMilliseconds(5)))
            {
                var a1 = await c1.Connect("https://g4-dec.home.test/");
                var lib1 = Library.Scan(decDirB, takeout: false);
                var sel1 = new Selection(lib1, a1);
                foreach (var p in lib1.Photos) sel1.Assign(p, [a1.Info.Members[0]]);
                store1.Save(sel1.ExportState());

                string ck1 = await c1.SignInAdmin(a1.Address, "admin", "pass");
                var cmp1 = await c1.CompareExactBySha(sel1, "dec-pc2-key-1", ck1);
                await c1.SignOutAdmin(a1.Address, ck1);
                Check(cmp1.Summary.AlreadyInAlbum == 30 && cmp1.Summary.NeedUpload == 1 && cmp1.Pages.Count == 3,
                    "declined-resume (i): 30 matched across 3 pages, 1 new");

                // Person declines Apply (no ApplyExactUpdates call, so server has zero source_id links for pc2).
                // Cut connection during upload of new-1.jpg after the batch is created.
                using var cts1 = new CancellationTokenSource();
                decServer.OnBeforeFileUpload = () => cts1.Cancel();
                bool cut1 = false;
                try
                {
                    await c1.SendWithState(sel1, "dec-pc2-key-1", store1, null, cts1.Token,
                        preMatchedIds: cmp1.MatchedIds, disputedIds: cmp1.DisputedIds);
                }
                catch (OperationCanceledException) { cut1 = true; }
                decServer.OnBeforeFileUpload = null;
                Check(cut1, "declined-resume (i): upload was interrupted mid-batch");
            }

            // Simulate full app restart: brand-new StateStore, AlbumClient, Library.Scan, Selection.RestoreFrom;
            // exactMatchedIds is gone from memory (preMatchedIds: null, disputedIds: null).
            {
                var storeRestart = new StateStore(stateDir1);
                var pending = storeRestart.LoadLatestPending()?.Pending;
                Check(pending != null && !string.IsNullOrEmpty(pending.BatchId) && pending.Items.Length == 1
                    && pending.AllowedSourceIds is { Length: 1 },
                    "declined-resume (i): pending batch persisted with only the 1 allowed source ID");
                int uploadsBefore = decServer.TotalUploads;
                long bytesBefore = decServer.UploadedImageBytes;
                using var c2 = new AlbumClient(decServer, retryDelay: TimeSpan.FromMilliseconds(5));
                var a2 = await c2.Connect("https://g4-dec.home.test/");
                var lib2 = Library.Scan(decDirB, takeout: false);
                var sel2 = new Selection(lib2, a2);
                sel2.RestoreFrom(storeRestart.Load(a2.Address, a2.Info.AlbumId, a2.Info.Generation)!);
                Check(sel2.Count == 31, "declined-resume (i): reopened export still has all 31 photos selected");
                long resumedBytes = 0;
                var resumed = await c2.SendWithState(sel2, "dec-pc2-key-1", storeRestart, null, default,
                    onBytesUploaded: b => resumedBytes += b);
                Check(resumed.Summary.Added == 1, $"declined-resume (i): expected 1 added, got {resumed.Summary.Added}");
                Check(decServer.TotalUploads - uploadsBefore == 1,
                    $"declined-resume (i): resume must upload only 1 file, got {decServer.TotalUploads - uploadsBefore}");
                Check(decServer.UploadedImageBytes - bytesBefore == newFile1.Length && resumedBytes == newFile1.Length,
                    $"declined-resume (i): resume must send exact new file bytes ({newFile1.Length}), got {decServer.UploadedImageBytes - bytesBefore}");
                Check(storeRestart.Load(a2.Address, a2.Info.AlbumId, a2.Info.Generation)!.Pending == null,
                    "declined-resume (i): pending cleared after completion");
            }

            // Case (ii): Decline Apply, cut connection BEFORE any batch exists -> restart & resume sends ONLY new-2.jpg!
            string newFile2 = "brand-new-unverified-photo-2-before-batch";
            File.WriteAllText(Path.Combine(decDirB, "new-2.jpg"), newFile2);
            var stateDir2 = Path.Combine(parentRoot, "w3-dec-state-2");
            var store2 = new StateStore(stateDir2);
            using (var c1 = new AlbumClient(decServer, retryDelay: TimeSpan.FromMilliseconds(5)))
            {
                var a1 = await c1.Connect("https://g4-dec.home.test/");
                var lib1 = Library.Scan(decDirB, takeout: false);
                var sel1 = new Selection(lib1, a1);
                foreach (var p in lib1.Photos) sel1.Assign(p, [a1.Info.Members[0]]);
                store2.Save(sel1.ExportState());

                string ck1 = await c1.SignInAdmin(a1.Address, "admin", "pass");
                var cmp1 = await c1.CompareExactBySha(sel1, "dec-pc2-key-2", ck1);
                await c1.SignOutAdmin(a1.Address, ck1);
                Check(cmp1.Summary.AlreadyInAlbum == 31 && cmp1.Summary.NeedUpload == 1,
                    "declined-resume (ii): 31 matched, 1 new");

                using var cts2 = new CancellationTokenSource();
                decServer.OnBeforeBatchCreate = () => cts2.Cancel();
                bool cut2 = false;
                try
                {
                    await c1.SendWithState(sel1, "dec-pc2-key-2", store2, null, cts2.Token,
                        preMatchedIds: cmp1.MatchedIds, disputedIds: cmp1.DisputedIds);
                }
                catch (OperationCanceledException) { cut2 = true; }
                decServer.OnBeforeBatchCreate = null;
                Check(cut2, "declined-resume (ii): interrupted before batch creation");
            }
            {
                var storeRestart = new StateStore(stateDir2);
                var pending = storeRestart.LoadLatestPending()?.Pending;
                Check(pending != null && pending.BatchId == "" && pending.Items.Length == 1
                    && pending.AllowedSourceIds is { Length: 1 },
                    "declined-resume (ii): pre-batch checkpoint persisted with only the 1 allowed source ID");
                int uploadsBefore = decServer.TotalUploads;
                long bytesBefore = decServer.UploadedImageBytes;
                using var c2 = new AlbumClient(decServer, retryDelay: TimeSpan.FromMilliseconds(5));
                var a2 = await c2.Connect("https://g4-dec.home.test/");
                var lib2 = Library.Scan(decDirB, takeout: false);
                var sel2 = new Selection(lib2, a2);
                sel2.RestoreFrom(storeRestart.Load(a2.Address, a2.Info.AlbumId, a2.Info.Generation)!);
                var resumed = await c2.SendWithState(sel2, "dec-pc2-key-2", storeRestart, null, default);
                Check(resumed.Summary.Added == 1 && decServer.TotalUploads - uploadsBefore == 1
                    && decServer.UploadedImageBytes - bytesBefore == newFile2.Length,
                    $"declined-resume (ii): pre-batch resume must send only new-2.jpg ({newFile2.Length} bytes), got {decServer.TotalUploads - uploadsBefore} uploads");
                Check(storeRestart.Load(a2.Address, a2.Info.AlbumId, a2.Info.Generation)!.Pending == null,
                    "declined-resume (ii): pending cleared after pre-batch resume");
            }

            // Case (iii): Decline Apply with 2 new files and MaxBatch=1 -> batch 1 finishes, cut connection BETWEEN
            // batch 1 and batch 2 -> restart & resume sends ONLY the 2nd new file (0 known files, 0 re-upload of 1st).
            string newFile3 = "brand-new-batch-1-photo";
            string newFile4 = "brand-new-batch-2-photo-between";
            File.WriteAllText(Path.Combine(decDirB, "new-3.jpg"), newFile3);
            File.WriteAllText(Path.Combine(decDirB, "new-4.jpg"), newFile4);
            decServer.MaxBatch = 1;
            var stateDir3 = Path.Combine(parentRoot, "w3-dec-state-3");
            var store3 = new StateStore(stateDir3);
            using (var c1 = new AlbumClient(decServer, retryDelay: TimeSpan.FromMilliseconds(5)))
            {
                var a1 = await c1.Connect("https://g4-dec.home.test/");
                var lib1 = Library.Scan(decDirB, takeout: false);
                var sel1 = new Selection(lib1, a1);
                foreach (var p in lib1.Photos) sel1.Assign(p, [a1.Info.Members[0]]);
                store3.Save(sel1.ExportState());

                string ck1 = await c1.SignInAdmin(a1.Address, "admin", "pass");
                var cmp1 = await c1.CompareExactBySha(sel1, "dec-pc2-key-3", ck1);
                await c1.SignOutAdmin(a1.Address, ck1);
                Check(cmp1.Summary.AlreadyInAlbum == 32 && cmp1.Summary.NeedUpload == 2,
                    "declined-resume (iii): 32 matched, 2 new");

                using var cts3 = new CancellationTokenSource();
                int batchCreates = 0;
                decServer.OnBeforeBatchCreate = () => { if (++batchCreates == 2) cts3.Cancel(); };
                bool cut3 = false;
                try
                {
                    await c1.SendWithState(sel1, "dec-pc2-key-3", store3, null, cts3.Token,
                        preMatchedIds: cmp1.MatchedIds, disputedIds: cmp1.DisputedIds);
                }
                catch (OperationCanceledException) { cut3 = true; }
                decServer.OnBeforeBatchCreate = null;
                Check(cut3, "declined-resume (iii): interrupted between batch 1 and batch 2");
            }
            {
                var storeRestart = new StateStore(stateDir3);
                var pending = storeRestart.LoadLatestPending()?.Pending;
                Check(pending != null && pending.BatchId == "" && pending.Items.Length == 1
                    && pending.AllowedSourceIds is { Length: 1 },
                    "declined-resume (iii): between-batch checkpoint keeps only the remaining 2nd new photo");
                int uploadsBefore = decServer.TotalUploads;
                long bytesBefore = decServer.UploadedImageBytes;
                using var c2 = new AlbumClient(decServer, retryDelay: TimeSpan.FromMilliseconds(5));
                var a2 = await c2.Connect("https://g4-dec.home.test/");
                var lib2 = Library.Scan(decDirB, takeout: false);
                var sel2 = new Selection(lib2, a2);
                sel2.RestoreFrom(storeRestart.Load(a2.Address, a2.Info.AlbumId, a2.Info.Generation)!);
                var resumed = await c2.SendWithState(sel2, "dec-pc2-key-3", storeRestart, null, default);
                Check(resumed.Summary.Added == 1 && decServer.TotalUploads - uploadsBefore == 1
                    && (decServer.UploadedImageBytes - bytesBefore == newFile4.Length
                        || decServer.UploadedImageBytes - bytesBefore == newFile3.Length),
                    $"declined-resume (iii): between-batch resume must upload only 1 remaining new file, got {decServer.TotalUploads - uploadsBefore}");
                Check(storeRestart.Load(a2.Address, a2.Info.AlbumId, a2.Info.Generation)!.Pending == null,
                    "declined-resume (iii): pending cleared after between-batch resume");
            }
        }

        await mpClient.SignOutAdmin(mpUrl, mpCookie);
    }

    // 3. When exact comparison is unavailable (plain HTTP / older server), honestly report unknown matches.
    var httpServer = new ExactUpdateSimulated { AdvertiseExact = false };
    using var httpClient = new AlbumClient(httpServer, retryDelay: TimeSpan.FromMilliseconds(5));
    var httpAlbum = await httpClient.Connect("http://127.0.0.1:8080/");
    Check(!httpAlbum.Info.SupportsExactComparison, "HTTP server does not advertise exact comparison");
    var httpSel = new Selection(dedupLib, httpAlbum);
    httpSel.Assign(dedupLib.Photos.First(p => httpSel.CanChoose(p)), [httpAlbum.Info.Members[0]]);
    await Refused(() => httpClient.CompareExactBySha(httpSel, "k", "cookie"), "exact compare refused when unavailable");
    Check(httpSel.ExactMatch is { Available: false }, "ExactMatch records Available=false when unavailable");

    // 4. Closed archive pool refuses late thumbnail reads AND TryUploadResilient catches ObjectDisposedException cleanly.
    var poolSel = new Selection(dedupLib, await dedupClient.Connect("https://g4.home.test/"));
    poolSel.Assign(dedupLib.Photos.First(p => poolSel.CanChoose(p)), [poolSel.Album.Info.Members[0]]);
    dedupLib.ReleaseArchives();
    bool closedPoolThrew = false;
    try { using var _ = dedupLib.Photos[0].Open(); }
    catch (ObjectDisposedException) { closedPoolThrew = true; }
    Check(closedPoolThrew, "ZipArchivePool refuses reads after ReleaseArchives()");
    var disposedSend = await dedupClient.SendWithState(poolSel, "disposed-key",
        new StateStore(Path.Combine(parentRoot, "w3-disposed-state")), null, default);
    Check(disposedSend.Skipped.Length == 1 && disposedSend.Skipped[0].Reason == SkipReason.Unreadable,
        "TryUploadResilient catches ObjectDisposedException from closed pool without crashing");

    // 5. Locked ZIP part (e.g. antivirus sharing lock) yields SkipReason.FileInUse (retryable), not permanent Unreadable.
    var lockDir = Path.Combine(parentRoot, "w3-locked-zip");
    Directory.CreateDirectory(lockDir);
    string lockZip = Path.Combine(lockDir, "takeout-lock-001.zip");
    using (var zl = ZipFile.Open(lockZip, ZipArchiveMode.Create))
    {
        AddZip(zl, "Takeout/Google Photos/Photos from 2025/locked.jpg", "locked-photo-bytes", t1);
        AddZip(zl, "Takeout/Google Photos/Photos from 2025/locked.jpg.json", """{"people":[{"name":"Sky"}]}""", t1);
    }
    var lockLib = Library.Scan(lockDir, takeout: true);
    var lockServer = new ResumeSimulated();
    using var lockClient = new AlbumClient(lockServer, retryDelay: TimeSpan.FromMilliseconds(5));
    var lockSel = new Selection(lockLib, await lockClient.Connect("https://lock.home.test/"));
    lockSel.Rules["Sky"].Include = lockSel.Album.Info.Members[0];
    lockSel.ApplyRules();
    using (var exclusive = new FileStream(lockZip, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
    {
        var lockOut = await lockClient.SendWithState(lockSel, "lock-key", new StateStore(Path.Combine(parentRoot, "w3-lock-state")), null, default);
        Check(lockOut.Skipped.Length == 1 && lockOut.Skipped[0].Reason == SkipReason.FileInUse,
            $"locked ZIP part should yield SkipReason.FileInUse, got {(lockOut.Skipped.Length == 1 ? lockOut.Skipped[0].Reason.ToString() : "none")}");
    }
    lockLib.ReleaseArchives();

    // 6. Non-Takeout .zip files report "Other .zip files were not opened" BOTH alone AND alongside takeout-*.zip parts!
    var otherZipDir = Path.Combine(parentRoot, "w3-other-zips");
    Directory.CreateDirectory(otherZipDir);
    using (var zo = ZipFile.Open(Path.Combine(otherZipDir, "holiday-backup.zip"), ZipArchiveMode.Create))
        AddZip(zo, "inside.jpg", "bytes", t1);
    var otherLib = Library.Scan(otherZipDir, takeout: true);
    Check(otherLib.OtherZipsIgnored == 1 && otherLib.Counts().Contains("Other .zip files were not opened"),
        "non-Takeout .zip files are not opened and Counts() reports it");

    using (var zt = ZipFile.Open(Path.Combine(otherZipDir, "takeout-mixed-001.zip"), ZipArchiveMode.Create))
        AddZip(zt, "Takeout/Google Photos/Photos from 2025/a.jpg", "takeout-bytes", t1);
    var mixedZipLib = Library.Scan(otherZipDir, takeout: true);
    Check(mixedZipLib.Photos.Count == 1 && mixedZipLib.OtherZipsIgnored == 1
        && mixedZipLib.Counts().Contains("Other .zip files were not opened"),
        "non-Takeout .zip files are also reported when takeout-*.zip parts are found");
    mixedZipLib.ReleaseArchives();
}

static void CheckTakeoutPhotosOnly(string parentRoot)
{
    static void AddEntry(ZipArchive zip, string entryName, string content, DateTimeOffset modified)
    {
        var entry = zip.CreateEntry(entryName, CompressionLevel.Fastest);
        entry.LastWriteTime = modified;
        using var writer = new StreamWriter(entry.Open(), new UTF8Encoding(false));
        writer.Write(content);
    }

    // Marks one entry with an unknown compression method (99) in its local and central headers, so opening it throws.
    static void BreakEntry(string zipPath, string entryName)
    {
        byte[] raw = File.ReadAllBytes(zipPath);
        byte[] name = Encoding.UTF8.GetBytes(entryName);
        int patched = 0;
        int at = raw.AsSpan().IndexOf(name);
        while (at >= 0)
        {
            if (at >= 30 && BitConverter.ToUInt32(raw, at - 30) == 0x04034b50)
            {
                raw[at - 30 + 8] = 99;
                raw[at - 30 + 9] = 0;
                patched++;
            }
            else if (at >= 46 && BitConverter.ToUInt32(raw, at - 46) == 0x02014b50)
            {
                raw[at - 46 + 10] = 99;
                raw[at - 46 + 11] = 0;
                patched++;
            }
            int further = raw.AsSpan(at + 1).IndexOf(name);
            at = further < 0 ? -1 : at + 1 + further;
        }
        Check(patched == 2, $"expected to break the local and central header of {entryName}, patched {patched}");
        File.WriteAllBytes(zipPath, raw);
    }

    static void ExpectPhotosOnly(Library lib, string where)
    {
        var names = lib.Photos.Select(p => p.Relative.Replace('\\', '/')).ToArray();
        Check(names.Length == 2
            && names.Count(n => n.EndsWith("Photos from 2024/a.jpg", StringComparison.Ordinal)) == 1
            && names.Count(n => n.EndsWith("Photos from 2023/b.jpg", StringComparison.Ordinal)) == 1,
            $"{where}: expected only a.jpg and b.jpg from the Google Photos folders, got [{string.Join(", ", names)}]");
        Check(!names.Any(n => n.Contains("Drive/", StringComparison.OrdinalIgnoreCase) || n.Contains("scan.jpg", StringComparison.OrdinalIgnoreCase)),
            $"{where}: a Drive photo is never offered for upload");
        Check(lib.Photos.All(p => !p.Data.People.Contains("Ash")),
            $"{where}: the Drive JSON label never reaches a photo");
        var a = lib.Photos.Single(p => p.Relative.Replace('\\', '/').EndsWith("/a.jpg", StringComparison.Ordinal));
        Check(a.Data.Status == Match.Matched && a.Data.People.SequenceEqual(["Wren"]),
            $"{where}: a.jpg keeps its own sidecar label");
        var b = lib.Photos.Single(p => p.Relative.Replace('\\', '/').EndsWith("/b.jpg", StringComparison.Ordinal));
        Check(b.Data.Status == Match.Matched && b.Data.People.SequenceEqual(["Moss"]),
            $"{where}: title-only sidecar for b.jpg still matches (no Ambiguous downgrade), got {b.Data.Status}");
        Check(lib.CorruptEntries == 0 && lib.UnreadableParts == null && !lib.Counts().Contains("Unreadable archive entries"),
            $"{where}: a broken JSON file of another Google product is not reported as unreadable");
        Check(lib.OtherProductsNotRead == 3 && lib.Counts().Contains("Other Google products not read"),
            $"{where}: expected 3 files of other Google products not read, got {lib.OtherProductsNotRead}");
    }

    var t = new DateTimeOffset(2024, 3, 9, 12, 0, 0, TimeSpan.Zero);
    var entries = new (string Path, string Content)[]
    {
        ("Takeout/Google Photos/Photos from 2024/a.jpg", "w4-photo-a-bytes"),
        ("Takeout/Google Photos/Photos from 2024/a.jpg.json", """{"title":"a.jpg","people":[{"name":"Wren"}]}"""),
        ("Takeout/Google Фото/Photos from 2023/b.jpg", "w4-photo-b-bytes"),
        // Title-only sidecar: a non-exact match that an unreadable part would downgrade to Ambiguous.
        ("Takeout/Google Фото/Photos from 2023/b-meta.json", """{"title":"b.jpg","people":[{"name":"Moss"}]}"""),
        ("Takeout/Drive/scan.jpg", "w4-drive-scan-bytes"),
        ("Takeout/Drive/scan.jpg.json", """{"title":"scan.jpg","people":[{"name":"Ash"}]}"""),
        ("Takeout/Fit/x.json", """{"activity":"walk","steps":[1,2,3]}"""),
        ("Takeout/archive_browser.html", "<html></html>"),
    };

    // 1. One ZIP part with Google Photos, a localized Google Фото folder, Drive and a broken Fit JSON.
    var zipDir = Path.Combine(parentRoot, "w4-takeout-products-zip");
    Directory.CreateDirectory(zipDir);
    string zipPath = Path.Combine(zipDir, "takeout-20260301T000000Z-001.zip");
    using (var z = ZipFile.Open(zipPath, ZipArchiveMode.Create))
        foreach (var (path, content) in entries) AddEntry(z, path, content, t);
    BreakEntry(zipPath, "Takeout/Fit/x.json");
    var zipLib = Library.Scan(zipDir, takeout: true);
    ExpectPhotosOnly(zipLib, "ZIP");
    zipLib.ReleaseArchives();

    // Foreign JSON never counts toward the sidecar memory limit: a limit of exactly the Google Photos JSON bytes is enough.
    long photosJsonBytes = entries
        .Where(e => e.Path.Contains("/Google ", StringComparison.Ordinal) && e.Path.EndsWith(".json", StringComparison.Ordinal))
        .Sum(e => (long)Encoding.UTF8.GetByteCount(e.Content));
    var capLib = Library.ScanArchives([zipPath], default, null, zipDir, maxTotalSidecarBytes: photosJsonBytes);
    ExpectPhotosOnly(capLib, "ZIP at the exact sidecar limit");
    capLib.ReleaseArchives();

    // A ZIP without any Google Photos folder keeps the earlier behaviour and reads everything.
    var plainDir = Path.Combine(parentRoot, "w4-takeout-no-photos-folder");
    Directory.CreateDirectory(plainDir);
    using (var z = ZipFile.Open(Path.Combine(plainDir, "takeout-20260302T000000Z-001.zip"), ZipArchiveMode.Create))
    {
        AddEntry(z, "Takeout/Drive/scan.jpg", "w4-plain-scan-bytes", t);
        AddEntry(z, "Takeout/Drive/scan.jpg.json", """{"title":"scan.jpg","people":[{"name":"Ash"}]}""", t);
    }
    var plainLib = Library.Scan(plainDir, takeout: true);
    Check(plainLib.Photos.Count == 1 && plainLib.Photos[0].Data.People.SequenceEqual(["Ash"]) && plainLib.OtherProductsNotRead == 0,
        "an export without a Google Photos folder is read as before");
    plainLib.ReleaseArchives();

    // 2. The same export extracted to a folder, chosen at the parent of Takeout/ and at Takeout/ itself.
    var folderParent = Path.Combine(parentRoot, "w4-takeout-products-folder");
    foreach (var (path, content) in entries)
    {
        string full = Path.Combine(folderParent, path.Replace('/', Path.DirectorySeparatorChar));
        Directory.CreateDirectory(Path.GetDirectoryName(full)!);
        File.WriteAllText(full, path.EndsWith("Fit/x.json", StringComparison.Ordinal) ? "{not json" : content);
    }
    ExpectPhotosOnly(Library.Scan(folderParent, takeout: true), "folder chosen above Takeout");
    ExpectPhotosOnly(Library.Scan(Path.Combine(folderParent, "Takeout"), takeout: true), "folder chosen at Takeout");
    var photosOnly = Library.Scan(Path.Combine(folderParent, "Takeout", "Google Photos"), takeout: true);
    Check(photosOnly.Photos.Count == 1 && photosOnly.Photos[0].Data.People.SequenceEqual(["Wren"]) && photosOnly.OtherProductsNotRead == 0,
        "choosing the Google Photos folder directly reads it as before");

    // 3. Parts extracted to different places: one straight into the chosen folder, one into its own folder.
    // Both parts' Google Photos are read; only the other product is left out.
    static void WriteW4(string root, string relative, string content)
    {
        string full = Path.Combine(root, relative.Replace('/', Path.DirectorySeparatorChar));
        Directory.CreateDirectory(Path.GetDirectoryName(full)!);
        File.WriteAllText(full, content);
    }
    var split = Path.Combine(parentRoot, "w4-takeout-split");
    WriteW4(split, "Takeout/Google Photos/Photos from 2024/a.jpg", "photo a");
    WriteW4(split, "takeout-20240101T000000Z-002/Takeout/Google Photos/Photos from 2023/c.jpg", "photo c");
    WriteW4(split, "takeout-20240101T000000Z-002/Takeout/Drive/scan.jpg", "drive scan");
    var splitLib = Library.Scan(split, takeout: true);
    var splitNames = splitLib.Photos.Select(p => Path.GetFileName(p.Relative)).OrderBy(n => n, StringComparer.Ordinal).ToArray();
    Check(splitNames.SequenceEqual(["a.jpg", "c.jpg"]) && splitLib.OtherProductsNotRead == 1,
        $"parts extracted to different folders keep every part's Google Photos (got {string.Join(", ", splitNames)}, other {splitLib.OtherProductsNotRead})");

    // 4. A folder only named like Google Photos, without a Takeout parent, never narrows the scan.
    var drive = Path.Combine(parentRoot, "w4-drive-folder", "Drive");
    WriteW4(drive, "Google Photos/old.jpg", "old synced photo");
    WriteW4(drive, "scan.jpg", "drive scan");
    var driveLib = Library.Scan(drive, takeout: true);
    Check(driveLib.Photos.Count == 2 && driveLib.OtherProductsNotRead == 0,
        $"a Google Photos folder without a Takeout parent is read like any other folder (got {driveLib.Photos.Count})");
    var album = Path.Combine(parentRoot, "w4-album-named", "Takeout", "Google Photos");
    WriteW4(album, "Photos from 2022/d.jpg", "photo d");
    WriteW4(album, "Google Photos/e.jpg", "album photo e");
    var albumLib = Library.Scan(album, takeout: true);
    Check(albumLib.Photos.Count == 2 && albumLib.OtherProductsNotRead == 0,
        $"an album named Google Photos inside the chosen Google Photos folder does not hide the year folders (got {albumLib.Photos.Count})");
}

static async Task CheckTakeoutVetoIncomplete(string parentRoot)
{
    // The same picture is in the year folder (Sky and Pine) and in an album folder (Sky only). Pine is Keep out.
    var t = new DateTimeOffset(2025, 5, 10, 12, 0, 0, TimeSpan.Zero);
    const string YearJson = """{"people":[{"name":"Sky"},{"name":"Pine"}],"photoTakenTime":{"timestamp":"1746878400"}}""";
    const string AlbumJson = """{"people":[{"name":"Sky"}],"photoTakenTime":{"timestamp":"1746878400"}}""";
    static void Zip(ZipArchive z, string path, string content, DateTimeOffset when)
    {
        var e = z.CreateEntry(path, CompressionLevel.Fastest);
        e.LastWriteTime = when;
        using var w = e.Open();
        var b = Encoding.UTF8.GetBytes(content);
        w.Write(b, 0, b.Length);
    }
    static void Put(string root, string relative, string content)
    {
        string full = Path.Combine(root, relative.Replace('/', Path.DirectorySeparatorChar));
        Directory.CreateDirectory(Path.GetDirectoryName(full)!);
        File.WriteAllText(full, content);
    }
    var server = new ExactUpdateSimulated();
    using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
    var album = await client.Connect("https://g4.home.test/");
    var sky = album.Info.Members.Single(m => m.Id == "sky");
    async Task ExpectNothingSent(Library lib, string label)
    {
        Check(lib.IncompleteTakeout, $"{label}: the export counts as incomplete");
        var sel = new Selection(lib, album);
        if (sel.Rules.ContainsKey("Sky")) sel.Rules["Sky"].Include = sky;
        if (sel.Rules.ContainsKey("Pine")) sel.Rules["Pine"].KeepOut = true;
        sel.ApplyRules();
        Check(sel.Count == 0, $"{label}: nothing is chosen, got {sel.Count}");
        var photo = lib.Photos.FirstOrDefault(p => sel.CanChoose(p));
        if (photo != null)
            await Refused(() => { sel.AssignChecked(photo, [sky]); return Task.CompletedTask; }, $"{label}: a photo cannot be chosen by hand");
    }

    // 1. ZIP parts: the year copy is in part 002, which is missing.
    var zipDir = Path.Combine(parentRoot, "w5-missing-part");
    Directory.CreateDirectory(zipDir);
    using (var z = ZipFile.Open(Path.Combine(zipDir, "takeout-w5-001.zip"), ZipArchiveMode.Create))
    {
        Zip(z, "Takeout/Google Photos/Album Trip/shared.jpg", "W5-SHARED-BYTES", t);
        Zip(z, "Takeout/Google Photos/Album Trip/shared.jpg.json", AlbumJson, t);
    }
    using (var z = ZipFile.Open(Path.Combine(zipDir, "takeout-w5-003.zip"), ZipArchiveMode.Create))
        Zip(z, "Takeout/Google Photos/Photos from 2024/other.jpg", "W5-OTHER", t);
    var zipLib = Library.Scan(zipDir, takeout: true);
    Check(zipLib.MissingParts is { Length: 1 }, "W5: part 002 is reported missing");
    await ExpectNothingSent(zipLib, "W5 missing part");
    zipLib.ReleaseArchives();

    // 2. Extracted folder: the year folder cannot be seen (hidden here; unreadable or cloud-only counts the same).
    var hidden = Path.Combine(parentRoot, "w5-hidden-year");
    Put(hidden, "Takeout/Google Photos/Photos from 2025/shared.jpg", "W5-SHARED-BYTES");
    Put(hidden, "Takeout/Google Photos/Photos from 2025/shared.jpg.json", YearJson);
    Put(hidden, "Takeout/Google Photos/Album Trip/shared.jpg", "W5-SHARED-BYTES");
    Put(hidden, "Takeout/Google Photos/Album Trip/shared.jpg.json", AlbumJson);
    var yearDir = new DirectoryInfo(Path.Combine(hidden, "Takeout", "Google Photos", "Photos from 2025"));
    // Before hiding: the export is complete and the Keep out label on the year copy blocks the photo.
    var complete = Library.Scan(hidden, takeout: true);
    Check(!complete.IncompleteTakeout && complete.CopiesNotRead == 0, "W5: a complete extracted export is not incomplete");
    var completeSel = new Selection(complete, album);
    completeSel.Rules["Sky"].Include = sky;
    completeSel.Rules["Pine"].KeepOut = true;
    completeSel.ApplyRules();
    Check(completeSel.Count == 0 && completeSel.Blocked == 1, "W5: with every copy read, Keep out on the year copy blocks the album copy");
    if (OperatingSystem.IsWindows())
    {
        yearDir.Attributes |= FileAttributes.Hidden;
        try
        {
            var hiddenLib = Library.Scan(hidden, takeout: true);
            Check(hiddenLib.CopiesNotRead >= 1 && hiddenLib.Counts().Contains("could not be read"), "W5: the hidden year folder is counted as not read");
            await ExpectNothingSent(hiddenLib, "W5 hidden year folder");

            // A folder hidden after the scan stops the send.
            var keepSel = new Selection(complete, album);
            keepSel.Rules["Sky"].Include = sky;
            keepSel.ApplyRules();
            Check(keepSel.Count == 1, "W5: without Keep out the merged photo is chosen");
            await Refused(() => client.SendWithState(keepSel, "w5-key", new StateStore(Path.Combine(parentRoot, "w5-state")), null, default),
                "W5: a copy that became unreadable after the scan stops the send");
        }
        finally { yearDir.Attributes &= ~FileAttributes.Hidden; }

        // 3. A copy that cannot be hashed (held by another program) may be a copy of another photo here.
        var lockedYear = Path.Combine(hidden, "Takeout", "Google Photos", "Photos from 2025", "shared.jpg");
        using (new FileStream(lockedYear, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
        {
            var lockedLib = Library.Scan(hidden, takeout: true);
            Check(lockedLib.CopiesNotRead >= 1, $"W5: a copy that could not be hashed is counted, got {lockedLib.CopiesNotRead}");
            await ExpectNothingSent(lockedLib, "W5 locked copy");
        }
    }

    // 4. A complete export whose year copy has a sidecar that cannot be read: the merged photo is never chosen by rules.
    var badJson = Path.Combine(parentRoot, "w5-bad-sidecar");
    Directory.CreateDirectory(badJson);
    using (var z = ZipFile.Open(Path.Combine(badJson, "takeout-w5b-001.zip"), ZipArchiveMode.Create))
    {
        Zip(z, "Takeout/Google Photos/Photos from 2025/shared.jpg", "W5-SHARED-BYTES", t);
        Zip(z, "Takeout/Google Photos/Photos from 2025/shared.jpg.json", "{ not json", t);
        Zip(z, "Takeout/Google Photos/Album Trip/shared.jpg", "W5-SHARED-BYTES", t);
        Zip(z, "Takeout/Google Photos/Album Trip/shared.jpg.json", AlbumJson, t);
    }
    var badLib = Library.Scan(badJson, takeout: true);
    var merged = badLib.Photos.Single(p => p.Relative.EndsWith("shared.jpg", StringComparison.OrdinalIgnoreCase));
    Check(merged.Data.Status != Match.Matched, $"W5: a merged photo with an unreadable sidecar on a copy is not Matched, got {merged.Data.Status}");
    Check(badLib.DuplicateConflicts?.Any(c => c.Reason.Contains("labels unreadable")) == true, "W5: the unreadable copy is listed as a conflict");
    var badSel = new Selection(badLib, album);
    badSel.Rules["Sky"].Include = sky;
    badSel.ApplyRules();
    Check(badSel.Count == 0, $"W5: the merged photo is not chosen by rules, got {badSel.Count}");
    badLib.ReleaseArchives();
}

static async Task CheckHiddenItemsSkipped(string parentRoot)
{
    var fixedTime = new DateTimeOffset(2025, 5, 10, 12, 0, 0, TimeSpan.Zero);
    static void AddZip(ZipArchive zip, string name, string text, DateTimeOffset time, int externalAttributes = 0)
    {
        var entry = zip.CreateEntry(name);
        entry.LastWriteTime = time;
        if (externalAttributes != 0) entry.ExternalAttributes = externalAttributes;
        using var w = new StreamWriter(entry.Open(), Encoding.UTF8);
        w.Write(text);
    }

    // 1. Takeout ZIP: trashed, archived (including single-copy duplicate), dotfiles, and ZIP Hidden/System entries are never offered or sent.
    var zipDir = Path.Combine(parentRoot, "m1b-takeout-zip");
    Directory.CreateDirectory(zipDir);
    using (var z = ZipFile.Open(Path.Combine(zipDir, "takeout-m1b-001.zip"), ZipArchiveMode.Create))
    {
        AddZip(z, "Takeout/Google Photos/Photos from 2025/visible.jpg", "visible-photo-bytes", fixedTime);
        AddZip(z, "Takeout/Google Photos/Photos from 2025/visible.jpg.json",
            """{"title":"visible.jpg","people":[{"name":"Ivy"}],"photoTakenTime":{"timestamp":"1746878400"}}""", fixedTime);

        AddZip(z, "Takeout/Google Photos/Photos from 2025/in-trash.jpg", "trashed-photo-bytes", fixedTime);
        AddZip(z, "Takeout/Google Photos/Photos from 2025/in-trash.jpg.json",
            """{"title":"in-trash.jpg","people":[{"name":"Ivy"}],"trashed":true,"photoTakenTime":{"timestamp":"1746878400"}}""", fixedTime);

        AddZip(z, "Takeout/Google Photos/Photos from 2025/in-archive.jpg", "archived-photo-bytes", fixedTime);
        AddZip(z, "Takeout/Google Photos/Photos from 2025/in-archive.jpg.json",
            """{"title":"in-archive.jpg","people":[{"name":"Ivy"}],"archived":true,"photoTakenTime":{"timestamp":"1746878400"}}""", fixedTime);

        // Duplicate photo where only one copy carries archived:true (strictest rule must win).
        AddZip(z, "Takeout/Google Photos/Photos from 2025/dup-archived.jpg", "dup-archived-bytes", fixedTime);
        AddZip(z, "Takeout/Google Photos/Photos from 2025/dup-archived.jpg.json",
            """{"title":"dup-archived.jpg","people":[{"name":"Ivy"}],"archived":false,"photoTakenTime":{"timestamp":"1746878400"}}""", fixedTime);
        AddZip(z, "Takeout/Google Photos/Album Private/dup-archived.jpg", "dup-archived-bytes", fixedTime);
        AddZip(z, "Takeout/Google Photos/Album Private/dup-archived.jpg.json",
            """{"title":"dup-archived.jpg","people":[{"name":"Ivy"}],"archived":true,"photoTakenTime":{"timestamp":"1746878400"}}""", fixedTime);

        // Dotfile, dot-folder, ZIP hidden file attribute, and ZIP hidden directory entry.
        AddZip(z, "Takeout/Google Photos/Photos from 2025/.dot-hidden.jpg", "dot-hidden-bytes", fixedTime);
        AddZip(z, "Takeout/Google Photos/.secret/inside-dotdir.jpg", "dot-dir-bytes", fixedTime);
        AddZip(z, "Takeout/Google Photos/Photos from 2025/attr-hidden.jpg", "attr-hidden-bytes", fixedTime, (int)FileAttributes.Hidden);
        AddZip(z, "Takeout/Google Photos/Photos from 2025/attr-hidden.jpg.json",
            """{"title":"attr-hidden.jpg","people":[{"name":"Ivy"}],"photoTakenTime":{"timestamp":"1746878400"}}""", fixedTime);
        var hiddenDirEntry = z.CreateEntry("Takeout/Google Photos/HiddenAlbum/");
        hiddenDirEntry.LastWriteTime = fixedTime;
        hiddenDirEntry.ExternalAttributes = (int)(FileAttributes.Directory | FileAttributes.Hidden);
        AddZip(z, "Takeout/Google Photos/HiddenAlbum/inside-hidden-dir.jpg", "inside-hidden-dir-bytes", fixedTime);
        AddZip(z, "Takeout/Google Photos/HiddenAlbum/inside-hidden-dir.jpg.json",
            """{"title":"inside-hidden-dir.jpg","people":[{"name":"Ivy"}],"photoTakenTime":{"timestamp":"1746878400"}}""", fixedTime);
    }

    var zipLib = Library.Scan(zipDir, takeout: true);
    try
    {
        Check(zipLib.Photos.Count == 4, $"M1b-W: expected 4 non-filesystem-hidden photos (visible, trashed, archived, dup-archived), got {zipLib.Photos.Count}");
        Check(zipLib.Photos.All(p => !p.Relative.Contains("hidden", StringComparison.OrdinalIgnoreCase) && !p.Relative.Contains(".secret", StringComparison.OrdinalIgnoreCase)),
            "M1b-W: dot-hidden and ZIP-hidden entries never enter Library.Photos");
        Check(zipLib.Counts().Contains("Archived (skipped by default)   2"), "M1b-W: Counts reports archived skipped by default");

        var server = new ResumeSimulated { AlbumId = "alb-m1b", Generation = 1L };
        using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
        var dest = await client.Connect("https://m1b.home.test/");
        var ivy = dest.Info.Members.Single(m => m.Id == "ivy");
        var sel = new Selection(zipLib, dest);

        Check(!sel.IncludeArchived, "M1b-W: IncludeArchived defaults to false");
        Check(sel.TrashedCount == 1 && sel.ArchivedCount == 2,
            $"M1b-W: expected TrashedCount=1 and ArchivedCount=2, got {sel.TrashedCount}/{sel.ArchivedCount}");

        var visible = zipLib.Photos.Single(p => p.Relative.EndsWith("visible.jpg", StringComparison.OrdinalIgnoreCase));
        var trashed = zipLib.Photos.Single(p => p.Relative.EndsWith("in-trash.jpg", StringComparison.OrdinalIgnoreCase));
        var archived = zipLib.Photos.Single(p => p.Relative.EndsWith("in-archive.jpg", StringComparison.OrdinalIgnoreCase));
        var dupArchived = zipLib.Photos.Single(p => p.Relative.EndsWith("dup-archived.jpg", StringComparison.OrdinalIgnoreCase));

        Check(sel.CanChoose(visible), "M1b-W: visible photo can be chosen");
        Check(!sel.CanChoose(trashed) && !sel.CanChoose(archived) && !sel.CanChoose(dupArchived),
            "M1b-W: trashed, archived, and duplicate-archived photos cannot be chosen by default");
        await Refused(() => { sel.Assign(trashed, [ivy]); return Task.CompletedTask; }, "M1b-W: manual Assign refuses trashed");
        await Refused(() => { sel.Assign(archived, [ivy]); return Task.CompletedTask; }, "M1b-W: manual Assign refuses archived by default");
        await Refused(() => { sel.Assign(dupArchived, [ivy]); return Task.CompletedTask; }, "M1b-W: manual Assign refuses duplicate-archived by default");

        sel.Rules["Ivy"].Include = ivy;
        sel.ApplyRules();
        Check(sel.Count == 1 && sel.Get(visible) != null, $"M1b-W: ApplyRules selects only visible photo, got {sel.Count}");

        var stateDir = Path.Combine(parentRoot, "m1b-state");
        var stateStore = new StateStore(stateDir);
        var outcome = await client.SendWithState(sel, "m1b-key", stateStore, null, default);
        Check(outcome.Summary.Added == 1 && server.TotalUploads == 1,
            $"M1b-W: SendWithState sends only the 1 visible photo, got added={outcome.Summary.Added}, uploads={server.TotalUploads}");

        // Legacy saved state without includeArchived must restore IncludeArchived=false (never re-enabling archived).
        var legacyDir = Path.Combine(parentRoot, "m1b-legacy-state");
        Directory.CreateDirectory(legacyDir);
        var legacyStore = new StateStore(legacyDir);
        File.WriteAllText(legacyStore.PathFor(dest.Address, "alb-m1b"),
            """{"version":2,"address":"https://m1b.home.test/","source":"google-takeout","root":"x","defaultZoneId":"UTC","rules":[],"choices":[],"tripZones":[],"pending":null,"receipts":{},"albumId":"alb-m1b","generation":1}""");
        var legacy = legacyStore.Load(dest.Address, "alb-m1b", 1L);
        Check(legacy != null && !legacy.IncludeArchived, "M1b-W: legacy saved state without includeArchived defaults to false");
    }
    finally
    {
        zipLib.ReleaseArchives();
    }

    // 2. Plain Windows folder: dotfiles, dot-folders, and Windows Hidden files/folders are never offered or sent.
    var folderDir = Path.Combine(parentRoot, "m1b-plain-folder");
    Directory.CreateDirectory(folderDir);
    Directory.CreateDirectory(Path.Combine(folderDir, ".dotdir"));
    Directory.CreateDirectory(Path.Combine(folderDir, "HiddenFolder"));
    var visiblePath = Path.Combine(folderDir, "visible-local.jpg");
    var hiddenFilePath = Path.Combine(folderDir, "attr-hidden-local.jpg");
    var hiddenDirPhotoPath = Path.Combine(folderDir, "HiddenFolder", "inside-hidden.jpg");
    File.WriteAllText(visiblePath, "visible-local-bytes");
    File.WriteAllText(Path.Combine(folderDir, ".dot-local.jpg"), "dot-local-bytes");
    File.WriteAllText(Path.Combine(folderDir, ".dotdir", "inside-dot.jpg"), "dot-dir-bytes");
    File.WriteAllText(hiddenFilePath, "attr-hidden-bytes");
    File.WriteAllText(hiddenDirPhotoPath, "inside-hidden-bytes");

    var hiddenDirInfo = new DirectoryInfo(Path.Combine(folderDir, "HiddenFolder"));
    if (OperatingSystem.IsWindows())
    {
        File.SetAttributes(hiddenFilePath, File.GetAttributes(hiddenFilePath) | FileAttributes.Hidden);
        hiddenDirInfo.Attributes |= FileAttributes.Hidden;
    }
    try
    {
        var folderLib = Library.Scan(folderDir, takeout: false);
        if (OperatingSystem.IsWindows())
        {
            Check(folderLib.Photos.Count == 1 && folderLib.Photos[0].Relative == "visible-local.jpg",
                $"M1b-W: Windows folder scan skips Hidden file/folder and dotfiles, got {folderLib.Photos.Count}");
            // Marking a previously scanned file as Hidden before opening must refuse to read/send it.
            File.SetAttributes(visiblePath, File.GetAttributes(visiblePath) | FileAttributes.Hidden);
            try
            {
                await Refused(() => { using var _ = folderLib.Photos[0].Open(); return Task.CompletedTask; },
                    "M1b-W: Photo.Open refuses a file marked Hidden after scan");
            }
            finally
            {
                File.SetAttributes(visiblePath, File.GetAttributes(visiblePath) & ~FileAttributes.Hidden);
            }
        }
        else
        {
            Check(folderLib.Photos.All(p => !p.Relative.StartsWith('.') && !p.Relative.Contains(".dotdir")),
                "M1b-W: folder scan skips dot-prefixed hidden files and folders");
        }
    }
    finally
    {
        if (OperatingSystem.IsWindows())
        {
            File.SetAttributes(hiddenFilePath, File.GetAttributes(hiddenFilePath) & ~FileAttributes.Hidden);
            hiddenDirInfo.Attributes &= ~FileAttributes.Hidden;
        }
    }
}

static void CheckHeicWebpAndLargeJpegExif(string parentRoot)
{
    static byte[] MakeExifTiff(string exifDate, bool bigEndian, ushort dateTag = 0x9003)
    {
        byte[] tiff = new byte[64];
        tiff[0] = (byte)(bigEndian ? 'M' : 'I');
        tiff[1] = (byte)(bigEndian ? 'M' : 'I');
        void W16(int off, ushort v)
        {
            if (bigEndian) BinaryPrimitives.WriteUInt16BigEndian(tiff.AsSpan(off, 2), v);
            else BinaryPrimitives.WriteUInt16LittleEndian(tiff.AsSpan(off, 2), v);
        }
        void W32(int off, uint v)
        {
            if (bigEndian) BinaryPrimitives.WriteUInt32BigEndian(tiff.AsSpan(off, 4), v);
            else BinaryPrimitives.WriteUInt32LittleEndian(tiff.AsSpan(off, 4), v);
        }
        W16(2, 42);
        W32(4, 8);
        W16(8, 1);
        W16(10, 0x8769);
        W16(12, 4);
        W32(14, 1);
        W32(18, 26);
        W32(22, 0);
        W16(26, 1);
        W16(28, dateTag);
        W16(30, 2);
        W32(32, 20);
        W32(36, 44);
        W32(40, 0);
        Encoding.ASCII.GetBytes(exifDate + "\0", tiff.AsSpan(44, 20));
        return tiff;
    }

    static byte[] Box(string fourCc, ReadOnlySpan<byte> payload, bool size64 = false, bool sizeToEof = false)
    {
        if (sizeToEof)
        {
            byte[] eofBox = new byte[8 + payload.Length];
            BinaryPrimitives.WriteUInt32BigEndian(eofBox.AsSpan(0, 4), 0);
            Encoding.ASCII.GetBytes(fourCc, eofBox.AsSpan(4, 4));
            payload.CopyTo(eofBox.AsSpan(8));
            return eofBox;
        }
        if (size64)
        {
            byte[] bigBox = new byte[16 + payload.Length];
            BinaryPrimitives.WriteUInt32BigEndian(bigBox.AsSpan(0, 4), 1);
            Encoding.ASCII.GetBytes(fourCc, bigBox.AsSpan(4, 4));
            BinaryPrimitives.WriteUInt64BigEndian(bigBox.AsSpan(8, 8), (ulong)bigBox.Length);
            payload.CopyTo(bigBox.AsSpan(16));
            return bigBox;
        }
        byte[] box = new byte[8 + payload.Length];
        BinaryPrimitives.WriteUInt32BigEndian(box.AsSpan(0, 4), (uint)box.Length);
        Encoding.ASCII.GetBytes(fourCc, box.AsSpan(4, 4));
        payload.CopyTo(box.AsSpan(8));
        return box;
    }

    static byte[] FullBox(string fourCc, byte version, uint flags24, ReadOnlySpan<byte> body, bool sizeToEof = false)
    {
        byte[] payload = new byte[4 + body.Length];
        payload[0] = version;
        payload[1] = (byte)((flags24 >> 16) & 0xFF);
        payload[2] = (byte)((flags24 >> 8) & 0xFF);
        payload[3] = (byte)(flags24 & 0xFF);
        body.CopyTo(payload.AsSpan(4));
        return Box(fourCc, payload, sizeToEof: sizeToEof);
    }

    static byte[] MakeFtyp(string major = "heic", params string[] compat)
    {
        string[] brands = compat.Length > 0 ? compat : ["mif1", "heic"];
        byte[] body = new byte[8 + brands.Length * 4];
        Encoding.ASCII.GetBytes(major, body.AsSpan(0, 4));
        for (int i = 0; i < brands.Length; i++)
            Encoding.ASCII.GetBytes(brands[i], body.AsSpan(8 + i * 4, 4));
        return Box("ftyp", body);
    }

    static byte[] MakeHeifExifItemPayload(byte[] tiff, bool includeExifPrefix)
    {
        if (includeExifPrefix)
        {
            byte[] payload = new byte[4 + 6 + tiff.Length];
            BinaryPrimitives.WriteUInt32BigEndian(payload.AsSpan(0, 4), 6);
            Encoding.ASCII.GetBytes("Exif\0\0", payload.AsSpan(4, 6));
            tiff.CopyTo(payload.AsSpan(10));
            return payload;
        }
        else
        {
            byte[] payload = new byte[4 + tiff.Length];
            BinaryPrimitives.WriteUInt32BigEndian(payload.AsSpan(0, 4), 0);
            tiff.CopyTo(payload.AsSpan(4));
            return payload;
        }
    }

    static byte[] MakeInfe(byte version, uint itemId, string itemType, uint flags = 1)
    {
        if (version == 2)
        {
            byte[] body = new byte[2 + 2 + 4 + 1];
            BinaryPrimitives.WriteUInt16BigEndian(body.AsSpan(0, 2), (ushort)itemId);
            BinaryPrimitives.WriteUInt16BigEndian(body.AsSpan(2, 2), 0);
            Encoding.ASCII.GetBytes(itemType, body.AsSpan(4, 4));
            body[8] = 0;
            return FullBox("infe", 2, flags, body);
        }
        else
        {
            byte[] body = new byte[4 + 2 + 4 + 1];
            BinaryPrimitives.WriteUInt32BigEndian(body.AsSpan(0, 4), itemId);
            BinaryPrimitives.WriteUInt16BigEndian(body.AsSpan(4, 2), 0);
            Encoding.ASCII.GetBytes(itemType, body.AsSpan(6, 4));
            body[10] = 0;
            return FullBox("infe", 3, flags, body);
        }
    }

    static byte[] MakeIinf(byte iinfVersion, params byte[][] infes)
    {
        int countLen = iinfVersion == 0 ? 2 : 4;
        int totalLen = countLen + infes.Sum(b => b.Length);
        byte[] body = new byte[totalLen];
        if (iinfVersion == 0)
            BinaryPrimitives.WriteUInt16BigEndian(body.AsSpan(0, 2), (ushort)infes.Length);
        else
            BinaryPrimitives.WriteUInt32BigEndian(body.AsSpan(0, 4), (uint)infes.Length);
        int pos = countLen;
        foreach (var infe in infes)
        {
            infe.CopyTo(body.AsSpan(pos));
            pos += infe.Length;
        }
        return FullBox("iinf", iinfVersion, 0, body);
    }

    static byte[] MakeIlocSingle(byte version, uint itemId, byte constructionMethod, uint baseOffset, params (uint Offset, uint Length)[] extents)
    {
        using var ms = new MemoryStream();
        // offset_size=4, length_size=4, base_offset_size=4, index_size=(v1/v2 ? 4 : 0)
        ms.WriteByte(0x44);
        ms.WriteByte((byte)(version is 1 or 2 ? 0x44 : 0x40));
        Span<byte> tmp = stackalloc byte[4];
        if (version < 2)
        {
            BinaryPrimitives.WriteUInt16BigEndian(tmp[..2], 1);
            ms.Write(tmp[..2]);
            BinaryPrimitives.WriteUInt16BigEndian(tmp[..2], (ushort)itemId);
            ms.Write(tmp[..2]);
        }
        else
        {
            BinaryPrimitives.WriteUInt32BigEndian(tmp, 1);
            ms.Write(tmp);
            BinaryPrimitives.WriteUInt32BigEndian(tmp, itemId);
            ms.Write(tmp);
        }
        if (version is 1 or 2)
        {
            BinaryPrimitives.WriteUInt16BigEndian(tmp[..2], constructionMethod);
            ms.Write(tmp[..2]);
        }
        BinaryPrimitives.WriteUInt16BigEndian(tmp[..2], 0); // data_reference_index = 0
        ms.Write(tmp[..2]);
        BinaryPrimitives.WriteUInt32BigEndian(tmp, baseOffset);
        ms.Write(tmp);
        BinaryPrimitives.WriteUInt16BigEndian(tmp[..2], (ushort)extents.Length);
        ms.Write(tmp[..2]);
        foreach (var (off, len) in extents)
        {
            if (version is 1 or 2)
            {
                BinaryPrimitives.WriteUInt32BigEndian(tmp, 0); // extent_index
                ms.Write(tmp);
            }
            BinaryPrimitives.WriteUInt32BigEndian(tmp, off);
            ms.Write(tmp);
            BinaryPrimitives.WriteUInt32BigEndian(tmp, len);
            ms.Write(tmp);
        }
        return FullBox("iloc", version, 0, ms.ToArray());
    }

    static byte[] MakeHeicCm0(string exifDate, bool bigEndian, bool includeExifPrefix, int leadingMdatPadding = 128, string brand = "heic")
    {
        byte[] ftyp = MakeFtyp(brand, "mif1", brand);
        byte[] hdlr = FullBox("hdlr", 0, 0, Encoding.ASCII.GetBytes("\0\0\0\0pict\0\0\0\0\0\0\0\0\0\0\0\0\0"));
        byte[] iinf = MakeIinf(0, MakeInfe(2, 1, "hvc1", 0), MakeInfe(2, 2, "Exif", 1));
        byte[] exifPayload = MakeHeifExifItemPayload(MakeExifTiff(exifDate, bigEndian), includeExifPrefix);

        // Compute exact file offset where Exif starts inside mdat after ftyp + meta + mdat-header + leadingMdatPadding.
        byte[] dummyIloc = MakeIlocSingle(0, 2, 0, 0, (0, (uint)exifPayload.Length));
        byte[] dummyMeta = FullBox("meta", 0, 0, [.. hdlr, .. iinf, .. dummyIloc]);
        uint exifFileOffset = (uint)(ftyp.Length + dummyMeta.Length + 8 + leadingMdatPadding);

        byte[] realIloc = MakeIlocSingle(0, 2, 0, 0, (exifFileOffset, (uint)exifPayload.Length));
        byte[] realMeta = FullBox("meta", 0, 0, [.. hdlr, .. iinf, .. realIloc]);
        byte[] mdatBody = new byte[leadingMdatPadding + exifPayload.Length + 32];
        exifPayload.CopyTo(mdatBody.AsSpan(leadingMdatPadding));
        byte[] mdat = Box("mdat", mdatBody);
        return [.. ftyp, .. realMeta, .. mdat];
    }

    static byte[] MakeHeicCm1Idat(string exifDate, bool bigEndian, bool includeExifPrefix, bool unversionedMeta = false, ushort dateTag = 0x9003, string brand = "mif1")
    {
        byte[] ftyp = MakeFtyp(brand, "mif1", "heic", "heix", "msf1", "avif");
        byte[] exifPayload = MakeHeifExifItemPayload(MakeExifTiff(exifDate, bigEndian, dateTag), includeExifPrefix);
        const int idatPrefix = 19;
        byte[] idatBody = new byte[idatPrefix + exifPayload.Length + 8];
        exifPayload.CopyTo(idatBody.AsSpan(idatPrefix));
        byte[] idat = Box("idat", idatBody);
        byte[] iinf = MakeIinf(0, MakeInfe(2, 10, "Exif", 1));
        // Put iloc BEFORE iinf and use base_offset=10 + extent_offset=9 = 19 inside idat.
        byte[] iloc = MakeIlocSingle(1, 10, 1, 10, (9, (uint)exifPayload.Length));
        byte[] children = [.. iloc, .. iinf, .. idat];
        byte[] meta = unversionedMeta ? Box("meta", children) : FullBox("meta", 0, 0, children);
        byte[] mdat = Box("mdat", new byte[64]);
        return [.. ftyp, .. meta, .. mdat];
    }

    static byte[] MakeWebp(string exifDate, bool bigEndian, bool includeExifPrefix, int oddVp8Size)
    {
        byte[] tiff = MakeExifTiff(exifDate, bigEndian);
        byte[] exifPayload = includeExifPrefix ? [.. Encoding.ASCII.GetBytes("Exif\0\0"), .. tiff] : tiff;
        using var ms = new MemoryStream();
        Span<byte> u32 = stackalloc byte[4];
        ms.Write("WEBP"u8);

        // Preceding VP8L chunk with odd byte count -> must be followed by 1 even-padding byte in RIFF.
        ms.Write("VP8L"u8);
        BinaryPrimitives.WriteUInt32LittleEndian(u32, (uint)oddVp8Size);
        ms.Write(u32);
        ms.Write(new byte[oddVp8Size]);
        if ((oddVp8Size & 1) == 1) ms.WriteByte(0);

        // EXIF chunk.
        ms.Write("EXIF"u8);
        BinaryPrimitives.WriteUInt32LittleEndian(u32, (uint)exifPayload.Length);
        ms.Write(u32);
        ms.Write(exifPayload);
        if ((exifPayload.Length & 1) == 1) ms.WriteByte(0);

        byte[] riffBody = ms.ToArray();
        byte[] webp = new byte[8 + riffBody.Length];
        Encoding.ASCII.GetBytes("RIFF", webp.AsSpan(0, 4));
        BinaryPrimitives.WriteUInt32LittleEndian(webp.AsSpan(4, 4), (uint)riffBody.Length);
        riffBody.CopyTo(webp.AsSpan(8));
        return webp;
    }

    static byte[] MakeJpegWithLargeLeadingSegments(string exifDate, bool bigEndian, byte leadingMarker, ReadOnlySpan<byte> segmentHeader, int totalLeadingBytes)
    {
        using var ms = new MemoryStream();
        ms.Write([0xFF, 0xD8]);
        int remaining = totalLeadingBytes;
        int chunkSeq = 0;
        while (remaining > 0)
        {
            int bodyBytes = Math.Min(remaining, 41_000);
            remaining -= bodyBytes;
            chunkSeq++;
            int segLen = 2 + segmentHeader.Length + bodyBytes;
            ms.Write([0xFF, leadingMarker, (byte)(segLen >> 8), (byte)segLen]);
            ms.Write(segmentHeader);
            byte[] filler = new byte[bodyBytes];
            filler[0] = (byte)chunkSeq;
            ms.Write(filler);
        }
        byte[] tiff = MakeExifTiff(exifDate, bigEndian);
        int exifSegLen = 2 + 6 + tiff.Length;
        ms.Write([0xFF, 0xE1, (byte)(exifSegLen >> 8), (byte)exifSegLen]);
        ms.Write("Exif\0\0"u8);
        ms.Write(tiff);
        ms.Write([0xFF, 0xDA, 0x00, 0x08, 0x01, 0x01, 0x00, 0x00, 0x3F, 0x00, 0x00, 0xFF, 0xD9]);
        return ms.ToArray();
    }

    void VerifyAllReaders(string name, byte[] bytes, DateOnly? expected)
    {
        Check(ExifDate.ReadBytes(bytes) == expected, $"{name}: ReadBytes expected {expected}, got {ExifDate.ReadBytes(bytes)}");
        using (var mem = new MemoryStream(bytes, writable: false))
            Check(ExifDate.Read(mem) == expected, $"{name}: Read(MemoryStream) expected {expected}");
        using (var nonSeek = new NonSeekableReadStream(bytes, maxChunk: 97))
            Check(ExifDate.Read(nonSeek) == expected, $"{name}: Read(non-seekable Stream) expected {expected}");
        string filePath = Path.Combine(parentRoot, "w6-" + name.Replace(' ', '-') + ".bin");
        File.WriteAllBytes(filePath, bytes);
        Check(ExifDate.Read(filePath) == expected, $"{name}: Read(path) expected {expected}");
    }

    // 1. Valid ISO-BMFF (.heic/.heif/.avif): construction_method 0 & 1, BE & LE, with & without "Exif\0\0", >64 KB mdat offset, mdat-before-meta, multi-extent.
    VerifyAllReaders("heic-cm0-be-prefix", MakeHeicCm0("2026:07:18 14:22:09", bigEndian: true, includeExifPrefix: true, leadingMdatPadding: 256), new DateOnly(2026, 7, 18));
    VerifyAllReaders("heic-cm0-le-noprefix-75kb", MakeHeicCm0("2026:07:19 08:15:00", bigEndian: false, includeExifPrefix: false, leadingMdatPadding: 76_800), new DateOnly(2026, 7, 19));
    VerifyAllReaders("heic-cm1-idat-be-prefix", MakeHeicCm1Idat("2026:07:20 19:30:00", bigEndian: true, includeExifPrefix: true), new DateOnly(2026, 7, 20));
    VerifyAllReaders("heic-cm1-idat-le-noprefix", MakeHeicCm1Idat("2026:07:21 07:05:00", bigEndian: false, includeExifPrefix: false), new DateOnly(2026, 7, 21));
    VerifyAllReaders("heic-cm1-digitized-unversioned-meta", MakeHeicCm1Idat("2026:07:22 11:11:11", bigEndian: true, includeExifPrefix: true, unversionedMeta: true, dateTag: 0x9004, brand: "avif"), new DateOnly(2026, 7, 22));

    // ISO-BMFF with 64-bit size==1 mdat BEFORE size==0 EOF meta, iinf v1 + infe v3 + iloc v2 (32-bit item_ID) + 2 non-contiguous extents!
    {
        byte[] ftyp = MakeFtyp("heic", "mif1", "heic");
        byte[] fullExif = MakeHeifExifItemPayload(MakeExifTiff("2026:07:26 16:40:00", bigEndian: false), includeExifPrefix: true);
        int split = 18;
        byte[] partA = fullExif[..split];
        byte[] partB = fullExif[split..];
        byte[] mdatBody = new byte[40 + partA.Length + 25 + partB.Length + 16];
        partA.CopyTo(mdatBody.AsSpan(40));
        int partBInMdat = 40 + partA.Length + 25;
        partB.CopyTo(mdatBody.AsSpan(partBInMdat));
        byte[] mdat64 = Box("mdat", mdatBody, size64: true); // 16-byte box header
        uint baseOff = (uint)(ftyp.Length + 16);
        byte[] iinf = MakeIinf(1, MakeInfe(3, 0x0001_0005u, "Exif", flags: 1));
        byte[] iloc = MakeIlocSingle(2, 0x0001_0005u, 0, baseOff, (40u, (uint)partA.Length), ((uint)partBInMdat, (uint)partB.Length));
        byte[] metaEof = FullBox("meta", 0, 0, [.. iinf, .. iloc], sizeToEof: true);
        byte[] mdatFirstHeic = [.. ftyp, .. mdat64, .. metaEof];

        Check(ExifDate.ReadBytes(mdatFirstHeic) == new DateOnly(2026, 7, 26), "heic mdat-before-meta 64-bit box + multi-extent ReadBytes");
        string mdatFirstPath = Path.Combine(parentRoot, "w6-mdat-first.heic");
        File.WriteAllBytes(mdatFirstPath, mdatFirstHeic);
        Check(ExifDate.Read(mdatFirstPath) == new DateOnly(2026, 7, 26), "heic mdat-before-meta 64-bit box + multi-extent Read(path)");
    }

    // 2. Malformed / truncated / overflow ISO-BMFF buffers never throw and return null.
    byte[][] malformedHeics =
    [
        Encoding.ASCII.GetBytes("short"),
        [0, 0, 0, 12, (byte)'f', (byte)'t', (byte)'y', (byte)'p', (byte)'h', (byte)'e', (byte)'i', (byte)'c'], // ftyp size32 < 16
        [0, 0, 0, 1, (byte)'f', (byte)'t', (byte)'y', (byte)'p', 0, 0, 0, 0, 0, 0, 0, 12, 0, 0, 0, 0], // size==1 with size64 < 24
        [0, 0, 0, 1, (byte)'f', (byte)'t', (byte)'y', (byte)'p', 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF], // size64 overflow
        // Valid ftyp + meta whose iloc points past EOF:
        [.. MakeFtyp(), .. FullBox("meta", 0, 0, [.. MakeIinf(0, MakeInfe(2, 1, "Exif")), .. MakeIlocSingle(0, 1, 0, 0x7FFF_0000u, (0x7FFF_0000u, 64))])],
        // Valid ftyp + meta whose iloc uses construction_method=1 without an idat box:
        [.. MakeFtyp(), .. FullBox("meta", 0, 0, [.. MakeIinf(0, MakeInfe(2, 1, "Exif")), .. MakeIlocSingle(1, 1, 1, 0, (0, 64))])],
        // Valid ftyp + meta whose iloc has 64-bit base_offset + extent_offset ulong overflow:
        MakeOverflow64IlocHeic(MakeFtyp(), MakeIinf(0, MakeInfe(2, 1, "Exif"))),
        // Valid ftyp + meta whose Exif payload has out-of-bounds exif_tiff_header_offset:
        MakeBadTiffOffsetHeic(MakeFtyp())
    ];
    for (int i = 0; i < malformedHeics.Length; i++)
        VerifyAllReaders($"malformed-heic-{i}", malformedHeics[i], null);

    static byte[] MakeOverflow64IlocHeic(byte[] ftyp, byte[] iinf)
    {
        byte[] ilocBody = new byte[2 + 2 + 2 + 2 + 2 + 8 + 2 + 8 + 4];
        ilocBody[0] = 0x84; // offset_size=8, length_size=4
        ilocBody[1] = 0x80; // base_offset_size=8, index_size=0
        BinaryPrimitives.WriteUInt16BigEndian(ilocBody.AsSpan(2, 2), 1); // item_count = 1
        BinaryPrimitives.WriteUInt16BigEndian(ilocBody.AsSpan(4, 2), 1); // item_ID = 1
        BinaryPrimitives.WriteUInt16BigEndian(ilocBody.AsSpan(6, 2), 0); // construction_method = 0
        BinaryPrimitives.WriteUInt16BigEndian(ilocBody.AsSpan(8, 2), 0); // data_ref = 0
        BinaryPrimitives.WriteUInt64BigEndian(ilocBody.AsSpan(10, 8), ulong.MaxValue - 5); // base_offset
        BinaryPrimitives.WriteUInt16BigEndian(ilocBody.AsSpan(18, 2), 1); // extent_count = 1
        BinaryPrimitives.WriteUInt64BigEndian(ilocBody.AsSpan(20, 8), 32); // extent_offset -> overflows ulong!
        BinaryPrimitives.WriteUInt32BigEndian(ilocBody.AsSpan(28, 4), 64); // extent_length
        return [.. ftyp, .. FullBox("meta", 1, 0, [.. iinf, .. FullBox("iloc", 1, 0, ilocBody)])];
    }

    static byte[] MakeBadTiffOffsetHeic(byte[] ftyp)
    {
        byte[] badPayload = new byte[32];
        BinaryPrimitives.WriteUInt32BigEndian(badPayload.AsSpan(0, 4), 0x7FFF_FFF0u);
        byte[] idat = Box("idat", badPayload);
        byte[] iinf = MakeIinf(0, MakeInfe(2, 1, "Exif"));
        byte[] iloc = MakeIlocSingle(1, 1, 1, 0, (0, (uint)badPayload.Length));
        return [.. ftyp, .. FullBox("meta", 0, 0, [.. iinf, .. iloc, .. idat])];
    }

    // 3. Valid & malformed WebP (RIFF....WEBP with odd-sized preceding chunk padding, >64 KB preceding chunk, with & without "Exif\0\0").
    VerifyAllReaders("webp-le-noprefix-odd-pad", MakeWebp("2026:07:23 09:45:00", bigEndian: false, includeExifPrefix: false, oddVp8Size: 13), new DateOnly(2026, 7, 23));
    VerifyAllReaders("webp-be-prefix-75kb-odd", MakeWebp("2026:07:24 21:10:00", bigEndian: true, includeExifPrefix: true, oddVp8Size: 76_801), new DateOnly(2026, 7, 24));
    VerifyAllReaders("webp-malformed-riff-size", [.. "RIFF"u8, 2, 0, 0, 0, .. "WEBPEXIF"u8], null);
    VerifyAllReaders("webp-truncated-exif-chunk", [.. "RIFF"u8, 40, 0, 0, 0, .. "WEBPEXIF"u8, 200, 0, 0, 0, 1, 2, 3, 4], null);
    VerifyAllReaders("riff-wave-not-webp", [.. "RIFF"u8, 16, 0, 0, 0, .. "WAVEfmt "u8, 4, 0, 0, 0, 0, 0, 0, 0], null);

    // 4. JPEG with 80+ KB APP2 ICC profile (and 72 KB XMP APP1) before APP1 EXIF.
    byte[] jpeg82kIcc = MakeJpegWithLargeLeadingSegments("2026:07:25 12:34:56", bigEndian: true, 0xE2, "ICC_PROFILE\0\x01\x02"u8, 82_000);
    byte[] jpeg72kXmp = MakeJpegWithLargeLeadingSegments("2026:07:27 17:00:00", bigEndian: false, 0xE1, "http://ns.adobe.com/xap/1.0/\0"u8, 72_000);
    VerifyAllReaders("jpeg-82kb-app2-icc", jpeg82kIcc, new DateOnly(2026, 7, 25));
    VerifyAllReaders("jpeg-72kb-app1-xmp", jpeg72kXmp, new DateOnly(2026, 7, 27));

    // 5. Windows folder scan with auto StartDate active: .heic/.heif/.webp/large-ICC .jpg on/after StartDate MUST be included!
    var member = new Member("ivy", "Ivy", ["Ivy"], "person");
    var albumInfo = new AlbumInfo(2, "Paper Coast", [member], Photos: 42, Newest: "2026-07-31");
    var limits = new Limits(true, true, true, 10_000_000, 50, ["JPEG", "PNG", "HEIC", "HEIF", "WebP"]);
    var dest = new Destination(new Uri("https://heic-dates.home.test/"), albumInfo, limits);
    var startDay = albumInfo.SuggestedStartDate(hasHistory: false);
    Check(startDay == new DateOnly(2026, 7, 1), "expected 2026-07-01 suggested start date");

    var folderDir = Path.Combine(parentRoot, "w6-iphone-folder");
    Directory.CreateDirectory(folderDir);
    File.WriteAllBytes(Path.Combine(folderDir, "IMG_0001.HEIC"), MakeHeicCm0("2026:07:18 14:22:09", bigEndian: true, includeExifPrefix: true, leadingMdatPadding: 75_000));
    File.WriteAllBytes(Path.Combine(folderDir, "IMG_0002.heif"), MakeHeicCm1Idat("2026:07:20 19:30:00", bigEndian: false, includeExifPrefix: false));
    File.WriteAllBytes(Path.Combine(folderDir, "IMG_0003.webp"), MakeWebp("2026:07:23 09:45:00", bigEndian: true, includeExifPrefix: true, oddVp8Size: 70_001));
    File.WriteAllBytes(Path.Combine(folderDir, "IMG_0004.jpg"), jpeg82kIcc);
    File.WriteAllBytes(Path.Combine(folderDir, "IMG_OLD.HEIC"), MakeHeicCm0("2026:05:10 10:00:00", bigEndian: true, includeExifPrefix: true));
    File.WriteAllBytes(Path.Combine(folderDir, "IMG_NODATE.HEIC"), [.. MakeFtyp(), .. Box("mdat", new byte[32])]);

    var folderLib = Library.Scan(folderDir, takeout: false);
    Check(folderLib.Photos.Count == 6, $"expected 6 folder photos, got {folderLib.Photos.Count}");
    var folderSel = new Selection(folderLib, dest);
    folderSel.SetStartDate(startDay);
    Check(folderSel.BeforeStartDate == 2, $"expected 2 photos (old + undated) skipped by StartDate, got {folderSel.BeforeStartDate}");
    foreach (string included in new[] { "IMG_0001.HEIC", "IMG_0002.heif", "IMG_0003.webp", "IMG_0004.jpg" })
    {
        var p = folderLib.Photos.Single(x => x.Relative == included);
        Check(folderSel.CanChoose(p), $"folder StartDate must INCLUDE {included} (ExifDay={p.ExifDay})");
        folderSel.Assign(p, [member]);
    }
    Check(folderSel.Count == 4, $"expected all 4 on/after-StartDate photos selected, got {folderSel.Count}");
    Check(!folderSel.CanChoose(folderLib.Photos.Single(x => x.Relative == "IMG_OLD.HEIC")), "old .HEIC before StartDate skipped");
    Check(!folderSel.CanChoose(folderLib.Photos.Single(x => x.Relative == "IMG_NODATE.HEIC")), "undated .HEIC skipped when StartDate active");

    // 6. Takeout ZIP scan with StartDate active (JSON sidecars have people labels only, no photoTakenTime -> relies on embedded EXIF!).
    var zipDir = Path.Combine(parentRoot, "w6-takeout-heic-zip");
    Directory.CreateDirectory(zipDir);
    var zipStamp = new DateTimeOffset(2026, 8, 1, 12, 0, 0, TimeSpan.Zero);
    static void AddZipBytes(ZipArchive z, string entryPath, byte[] bytes, DateTimeOffset when)
    {
        var e = z.CreateEntry(entryPath, CompressionLevel.Fastest);
        e.LastWriteTime = when;
        using var s = e.Open();
        s.Write(bytes, 0, bytes.Length);
    }
    const string PeopleOnlyJson = """{"people":[{"name":"Ivy"}]}""";
    byte[] peopleJsonBytes = Encoding.UTF8.GetBytes(PeopleOnlyJson);
    using (var z = ZipFile.Open(Path.Combine(zipDir, "takeout-20260801T000000Z-001.zip"), ZipArchiveMode.Create))
    {
        AddZipBytes(z, "Takeout/Google Photos/Photos from 2026/shot1.heic",
            MakeHeicCm0("2026:07:19 08:15:00", bigEndian: false, includeExifPrefix: false, leadingMdatPadding: 76_800), zipStamp);
        AddZipBytes(z, "Takeout/Google Photos/Photos from 2026/shot1.heic.json", peopleJsonBytes, zipStamp);

        AddZipBytes(z, "Takeout/Google Photos/Photos from 2026/shot2.heic",
            MakeHeicCm1Idat("2026:07:20 19:30:00", bigEndian: true, includeExifPrefix: true), zipStamp);
        AddZipBytes(z, "Takeout/Google Photos/Photos from 2026/shot2.heic.json", peopleJsonBytes, zipStamp);

        AddZipBytes(z, "Takeout/Google Photos/Photos from 2026/shot3.webp",
            MakeWebp("2026:07:24 21:10:00", bigEndian: true, includeExifPrefix: true, oddVp8Size: 76_801), zipStamp);
        AddZipBytes(z, "Takeout/Google Photos/Photos from 2026/shot3.webp.json", peopleJsonBytes, zipStamp);

        AddZipBytes(z, "Takeout/Google Photos/Photos from 2026/shot4.jpg", jpeg82kIcc, zipStamp);
        AddZipBytes(z, "Takeout/Google Photos/Photos from 2026/shot4.jpg.json", peopleJsonBytes, zipStamp);

        AddZipBytes(z, "Takeout/Google Photos/Photos from 2025/old.heic",
            MakeHeicCm0("2025:04:12 10:00:00", bigEndian: true, includeExifPrefix: true), zipStamp);
        AddZipBytes(z, "Takeout/Google Photos/Photos from 2025/old.heic.json", peopleJsonBytes, zipStamp);
    }

    var zipLib = Library.Scan(zipDir, takeout: true);
    try
    {
        Check(zipLib.Photos.Count == 5, $"expected 5 Takeout ZIP photos, got {zipLib.Photos.Count}");
        var zipSel = new Selection(zipLib, dest);
        zipSel.SetStartDate(startDay);
        zipSel.Rules["Ivy"].Include = member;
        zipSel.ApplyRules();
        Check(zipSel.Count == 4 && zipSel.BeforeStartDate == 1,
            $"Takeout ZIP StartDate must include all 4 July .heic/.webp/large-.jpg photos (got Count={zipSel.Count}, BeforeStartDate={zipSel.BeforeStartDate})");
    }
    finally
    {
        zipLib.ReleaseArchives();
    }
}

static async Task CheckEmptyMemberConnectAndDeletedStatus(string parentRoot)
{
    // 1. AlbumClient.Connect succeeds when members is empty ([]), while still validating contract, album name, and any present members.
    {
        var server = new ResumeSimulated
        {
            OverrideMembers = [],
            AlbumId = "alb-empty-fresh",
            Generation = 1L,
            RecordsSenders = true,
            SupportsScans = true
        };
        using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
        var dest = await client.Connect("https://fresh.home.test/");
        Check(dest.Info.Members.Length == 0 && dest.Info.Album == "Resume Demo", "Connect succeeds when members: []");

        // Present members with bad fields or duplicate IDs are still rejected.
        foreach (var badInfo in new[]
        {
            new AlbumInfo(1, "Wrong Contract", []),
            new AlbumInfo(2, "   ", []),
            new AlbumInfo(2, "Blank Member Id", [new Member("", "Ivy", [], "person")]),
            new AlbumInfo(2, "Blank Member Name", [new Member("ivy", " ", [], "person")]),
            new AlbumInfo(2, "Bad Member Kind", [new Member("ivy", "Ivy", [], "robot")]),
            new AlbumInfo(2, "Duplicate Member Ids", [new Member("ivy", "Ivy", [], "person"), new Member("ivy", "Ivy 2", [], "pet")])
        })
        {
            var badServer = new CustomInfoSimulated(badInfo);
            using var badClient = new AlbumClient(badServer);
            await Refused(() => badClient.Connect("https://bad.home.test/"), $"Connect must reject invalid info ({badInfo.Album})");
        }

        // Selection handles Members.Length == 0 cleanly without crashing.
        var folder = Path.Combine(parentRoot, "w7-empty-members");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "a.jpg"), "photo-a");
        File.WriteAllText(Path.Combine(folder, "a.jpg.json"), """{"people":[{"name":"Ivy"}]}""");
        File.WriteAllText(Path.Combine(folder, "b.jpg"), "photo-b");
        File.WriteAllText(Path.Combine(folder, "b.jpg.json"), """{"people":[{"name":"Oak"}]}""");
        File.WriteAllText(Path.Combine(folder, "c.jpg"), "photo-c");

        var lib = Library.Scan(folder, takeout: true);
        var sel = new Selection(lib, dest);
        Check(sel.MembersByGroup.Length == 0 && sel.PersonSenders.Length == 0, "empty MembersByGroup and PersonSenders");
        Check(sel.ConflictingRuleMembers().Length == 0 && sel.AloneOnlyMemberNames().Length == 0, "empty conflict/alone helpers");
        sel.SetSender("ivy");
        Check(sel.SenderId == null && !sel.SenderChosen, "unknown sender ignored on empty-member album");
        sel.SetSender(null);
        Check(sel.SenderId == null && sel.SenderChosen, "Rather not say works on empty-member album");
        sel.SetMemberWithOthers("ivy", true);
        Check(!sel.IsMemberWithOthers("ivy"), "SetMemberWithOthers is safe no-op on empty-member album");

        sel.Rules["Oak"].KeepOut = true;
        sel.ApplyRules();
        Check(sel.Count == 0 && sel.Blocked == 1, "Keep out still blocks on empty-member album while Count stays 0");

        var photoC = lib.Photos.Single(p => p.Relative == "c.jpg");
        await Refused(() => { sel.Assign(photoC, []); return Task.CompletedTask; }, "Assign([]) refused");
        await Refused(() => { sel.Assign(photoC, [new Member("ivy", "Ivy", [], "person")]); return Task.CompletedTask; },
            "Assign with non-album member refused");

        // StateStore ExportState / RestoreFrom (even from a prior state that had member references) restores cleanly.
        var sdir = Path.Combine(parentRoot, "w7-empty-state");
        var store = new StateStore(sdir);
        var priorWithStaleMember = sel.ExportState() with
        {
            Rules = [new SavedRule("Ivy", "ivy", false), new SavedRule("Oak", null, true)],
            Choices = [new SavedChoice("c.jpg", ["ivy"], "2026-07-10T12:00:00")],
            SenderId = "ivy",
            SenderChosen = true,
            WithOthersMembers = ["ivy"]
        };
        store.Save(priorWithStaleMember);
        var restored = new Selection(lib, dest);
        restored.RestoreFrom(store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!);
        Check(restored.Count == 0 && restored.Blocked == 1 && restored.SenderId == null && !restored.SenderChosen,
            "RestoreFrom drops stale member choices/rules cleanly when album has 0 members");

        await Refused(() => client.Compare(restored, "w7-key"), "Compare with 0 selected photos refused cleanly");
        await Refused(() => client.SendWithState(restored, "w7-key", store, null, default), "SendWithState with 0 selected photos refused cleanly");
    }

    // 2. PollBatch, Send, SendWithState, and interrupted-batch resume accept "deleted" file status cleanly.
    {
        var folder = Path.Combine(parentRoot, "w7-deleted-status");
        var sdir = Path.Combine(parentRoot, "w7-deleted-state");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "p1.jpg"), "deleted-1");
        File.WriteAllText(Path.Combine(folder, "p2.jpg"), "deleted-2");
        File.WriteAllText(Path.Combine(folder, "p3.jpg"), "deleted-3");

        var server = new ResumeSimulated { AlbumId = "alb-del", Generation = 1L, TallyStatusesOnFinish = true };
        var store = new StateStore(sdir);
        using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
        var dest = await client.Connect("https://deleted.home.test/");
        var lib = Library.Scan(folder, takeout: false);
        var sel = new Selection(lib, dest);
        var ivy = dest.Info.Members[0];
        foreach (var p in lib.Photos) sel.Assign(p, [ivy]);

        string key = lib.LibraryId("w7-key");
        string p1Id = Library.Digest(key + "\np1.jpg");
        string p2Id = Library.Digest(key + "\np2.jpg");
        string p3Id = Library.Digest(key + "\np3.jpg");
        server.FileStatusOverrides[p2Id] = "deleted";
        server.FileStatusOverrides[p3Id] = "removed";

        // Fresh SendWithState with "ready" + "deleted" + "removed".
        var outcome = await client.SendWithState(sel, "w7-key", store, null, default);
        Check(outcome.Summary == new Summary(1, 2, 0, 0),
            $"expected 1 added and 2 alreadyInAlbum (deleted + removed), got {outcome.Summary}");
        var saved = store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!;
        Check(saved.Receipts[p1Id].Outcome == "confirmed"
            && saved.Receipts[p2Id].Outcome == "confirmed"
            && saved.Receipts[p3Id].Outcome == "confirmed",
            "deleted status recorded as confirmed receipt matching removed/duplicate");

        // Direct Send() also accepts "deleted" in PollBatch.
        var directServer = new ResumeSimulated { TallyStatusesOnFinish = true };
        directServer.FileStatusOverrides[p2Id] = "deleted";
        using var directClient = new AlbumClient(directServer, retryDelay: TimeSpan.FromMilliseconds(5));
        var directDest = await directClient.Connect("https://deleted-direct.home.test/");
        var directSel = new Selection(lib, directDest);
        foreach (var p in lib.Photos) directSel.Assign(p, [directDest.Info.Members[0]]);
        var directSummary = await directClient.Send(directSel, "w7-key", null, default);
        Check(directSummary == new Summary(2, 1, 0, 0), $"direct Send with deleted file expected Summary(2,1,0,0), got {directSummary}");

        // Interrupted batch resume where photo 1 settled to "deleted" before reopen.
        var resumeFolder = Path.Combine(parentRoot, "w7-deleted-resume");
        var resumeSdir = Path.Combine(parentRoot, "w7-deleted-resume-state");
        Directory.CreateDirectory(resumeFolder);
        File.WriteAllText(Path.Combine(resumeFolder, "r1.jpg"), "res-1");
        File.WriteAllText(Path.Combine(resumeFolder, "r2.jpg"), "res-2");
        var resumeServer = new ResumeSimulated { AlbumId = "alb-del-res", Generation = 2L, TallyStatusesOnFinish = true };
        var resumeStore = new StateStore(resumeSdir);
        var resumeLib = Library.Scan(resumeFolder, takeout: false);
        string rKey = resumeLib.LibraryId("w7-res-key");
        string r1Id = Library.Digest(rKey + "\nr1.jpg");
        string r2Id = Library.Digest(rKey + "\nr2.jpg");
        resumeServer.FileStatusOverrides[r1Id] = "deleted";

        using (var c1 = new AlbumClient(resumeServer, retryDelay: TimeSpan.FromMilliseconds(5)))
        {
            var d1 = await c1.Connect("https://deleted-resume.home.test/");
            var s1 = new Selection(resumeLib, d1);
            foreach (var p in resumeLib.Photos) s1.Assign(p, [d1.Info.Members[0]]);
            using var cts = new CancellationTokenSource();
            resumeServer.AfterUploads = 1;
            resumeServer.OnHitUpload = cts.Cancel;
            try { await c1.SendWithState(s1, "w7-res-key", resumeStore, null, cts.Token); throw new Exception("interrupt missed"); }
            catch (OperationCanceledException) { }
            resumeServer.OnHitUpload = null;
            resumeServer.AfterUploads = 0;
        }

        using (var c2 = new AlbumClient(resumeServer, retryDelay: TimeSpan.FromMilliseconds(5)))
        {
            var d2 = await c2.Connect("https://deleted-resume.home.test/");
            var s2 = new Selection(Library.Scan(resumeFolder, takeout: false), d2);
            s2.RestoreFrom(resumeStore.Load(d2.Address, d2.Info.AlbumId, d2.Info.Generation)!);
            var resumedOutcome = await c2.SendWithState(s2, "w7-res-key", resumeStore, null, default);
            Check(resumedOutcome.Summary == new Summary(1, 1, 0, 0) && resumeServer.BatchesCreated == 1 && resumeServer.TotalUploads == 2,
                $"resume with already-received deleted file failed: summary={resumedOutcome.Summary}, batches={resumeServer.BatchesCreated}, uploads={resumeServer.TotalUploads}");
            var afterResume = resumeStore.Load(d2.Address, d2.Info.AlbumId, d2.Info.Generation)!;
            Check(afterResume.Pending == null && afterResume.Receipts[r1Id].Outcome == "confirmed" && afterResume.Receipts[r2Id].Outcome == "confirmed",
                "resumed batch with deleted file cleared pending and confirmed receipts");
        }

        // Unknown file status is still rejected by PollBatch.
        var unknownServer = new ResumeSimulated();
        unknownServer.FileStatusOverrides[p1Id] = "bogus-status";
        using var unknownClient = new AlbumClient(unknownServer, retryDelay: TimeSpan.FromMilliseconds(5));
        var unknownDest = await unknownClient.Connect("https://unknown-status.home.test/");
        var unknownSel = new Selection(lib, unknownDest);
        unknownSel.Assign(lib.Photos.Single(p => p.Relative == "p1.jpg"), [unknownDest.Info.Members[0]]);
        await Refused(() => unknownClient.Send(unknownSel, "w7-key", null, default), "PollBatch must reject unknown file status");
    }
}

static async Task CheckBackgroundQueueAndRecovery(string parentRoot)
{
    var pollFast = TimeSpan.FromMilliseconds(5);

    // 1. Multi-batch background queue (5 photos across 3 batches, MaxBatch=2) with 5-stage processingProgress & diverse receipts.
    {
        var folder = Path.Combine(parentRoot, "w8-bg-multi");
        var sdir = Path.Combine(parentRoot, "w8-bg-multi-state");
        Directory.CreateDirectory(folder);
        for (int i = 1; i <= 5; i++)
            File.WriteAllText(Path.Combine(folder, $"p{i}.jpg"), $"bg-multi-{i}");

        var server = new BackgroundQueueSimulated
        {
            BackgroundImport = true,
            ProcessingProgress = true,
            MaxBatch = 2
        };
        var store = new StateStore(sdir);
        using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
        var dest = await client.Connect("https://bg-multi.home.test/");
        Check(dest.Info.BackgroundImport && dest.Info.ProcessingProgress, "Connect parses backgroundImport and processingProgress");

        var lib = Library.Scan(folder, takeout: false);
        var sel = new Selection(lib, dest);
        var ivy = dest.Info.Members[0];
        foreach (var p in lib.Photos) sel.Assign(p, [ivy]);

        string key = lib.LibraryId("w8-key");
        string id1 = Library.Digest(key + "\np1.jpg");
        string id2 = Library.Digest(key + "\np2.jpg");
        string id3 = Library.Digest(key + "\np3.jpg");
        string id4 = Library.Digest(key + "\np4.jpg");
        string id5 = Library.Digest(key + "\np5.jpg");
        server.SettledFileStatuses[id1] = "published";
        server.SettledFileStatuses[id2] = "published";
        server.SettledFileStatuses[id3] = "deleted";
        server.SettledFileStatuses[id4] = "document";
        server.SettledFileStatuses[id5] = "error";

        var snapshots = new List<BackgroundRunProgress>();
        var outcome = await client.SendWithState(sel, "w8-key", store, null, default,
            runProgress: new SynchronousProgress<BackgroundRunProgress>(snapshots.Add),
            pollInterval: pollFast);

        Check(server.FinishCalls == 0 && server.QueueCalls == 3 && server.BatchesCreated == 3,
            $"expected 3 /queue calls and 0 /finish calls, got queue={server.QueueCalls}, finish={server.FinishCalls}");
        Check(server.RunTokensSeen.Count == 1 && System.Text.RegularExpressions.Regex.IsMatch(server.RunTokensSeen.Single(), @"\A[a-f0-9]{32}\z"),
            "single 32-lowercase-hex run token shared across all 3 batches");
        Check(server.SealCountsSeen.SequenceEqual([5]), $"expected seal=5 sent once, got [{string.Join(",", server.SealCountsSeen)}]");
        Check(outcome.Summary == new Summary(2, 1, 1, 1), $"expected Summary(2,1,1,1), got {outcome.Summary}");
        Check(snapshots.Any(s => s.HandedOff && !s.TrackingProcessing && s.Checked < s.Total), "observed intake check progress snapshot");
        Check(snapshots.Any(s => s.HandedOff && s.TrackingProcessing && s.Stages.Count == 5 && s.SecondsRemaining == 42),
            "observed 5-stage processing progress snapshot with ETA");
        var lastSnap = snapshots.Last();
        Check(lastSnap.TrackingProcessing && lastSnap.Stages.All(s => s.Done == s.Total && !s.Active && !s.Failed),
            "all 5 stages completed on final snapshot");
        Check(lastSnap.Stages.Select(s => s.Label(false)).SequenceEqual(
            ["Documents and screenshots", "Privacy", "Face recognition", "Similar photos", "Event covers"]),
            "English 5-stage labels");
        Check(lastSnap.Stages.Select(s => s.Label(true)).SequenceEqual(
            ["Документи й знімки екрана", "Приватність", "Розпізнавання облич", "Схожі фото", "Обкладинки подій"]),
            "Ukrainian 5-stage labels");

        var saved = store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!;
        Check(saved.Pending == null && saved.Delivery == null && !saved.HasUnfinishedWork, "Delivery and Pending cleared after completion");
        Check(saved.Receipts[id1].Outcome == "confirmed"
            && saved.Receipts[id2].Outcome == "confirmed"
            && saved.Receipts[id3].Outcome == "confirmed"
            && saved.Receipts[id4].Outcome == "waiting"
            && saved.Receipts[id5].Outcome == "failed",
            "per-photo receipts collected accurately after background completion");
    }

    // 2. Crash / lost reply right after server accepted POST /queue (recoverHandoff via {"run", "batch"}).
    {
        var folder = Path.Combine(parentRoot, "w8-lost-handoff");
        var sdir = Path.Combine(parentRoot, "w8-lost-handoff-state");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "a.jpg"), "handoff-a");
        File.WriteAllText(Path.Combine(folder, "b.jpg"), "handoff-b");

        var server = new BackgroundQueueSimulated
        {
            BackgroundImport = true,
            ProcessingProgress = true,
            DropFirstQueueReplyAfterAccept = true
        };
        var store = new StateStore(sdir);
        using (var c1 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
        {
            var d1 = await c1.Connect("https://lost-handoff.home.test/");
            var l1 = Library.Scan(folder, takeout: false);
            var s1 = new Selection(l1, d1);
            foreach (var p in l1.Photos) s1.Assign(p, [d1.Info.Members[0]]);
            try
            {
                await c1.SendWithState(s1, "w8-lh-key", store, null, default, pollInterval: pollFast);
                throw new Exception("expected simulated lost /queue reply cancellation");
            }
            catch (OperationCanceledException) { }
        }

        var crashedState = store.Load(new Uri("https://lost-handoff.home.test/"), server.AlbumId, server.Generation)!;
        Check(crashedState.Pending != null && crashedState.Delivery is { Sealed: false, Sent.Length: 0 },
            "crashed checkpoint retains unsealed Delivery + Pending with acknowledged IDs");
        Check(server.TotalUploads == 2 && server.QueueCalls == 1 && server.BatchesCreated == 1,
            "first run uploaded 2 files and server accepted 1 queue call before lost reply");

        // Reopen and resume: recoverHandoff queries {"run", "batch"}, sees accepted=2, never re-uploads or re-queues!
        using (var c2 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
        {
            var d2 = await c2.Connect("https://lost-handoff.home.test/");
            var l2 = Library.Scan(folder, takeout: false);
            var s2 = new Selection(l2, d2);
            s2.RestoreFrom(store.Load(d2.Address, d2.Info.AlbumId, d2.Info.Generation)!);
            var resumed = await c2.SendWithState(s2, "w8-lh-key", store, null, default, pollInterval: pollFast);
            Check(resumed.Summary == new Summary(2, 0, 0, 0), $"expected Summary(2,0,0,0), got {resumed.Summary}");
            Check(server.BatchLookupCalls == 1 && server.TotalUploads == 2 && server.QueueCalls == 1 && server.BatchesCreated == 1,
                $"recoverHandoff must not re-upload or create/queue another batch (lookups={server.BatchLookupCalls}, uploads={server.TotalUploads}, queue={server.QueueCalls}, batches={server.BatchesCreated})");
        }
        var finalState = store.Load(new Uri("https://lost-handoff.home.test/"), server.AlbumId, server.Generation)!;
        Check(!finalState.HasUnfinishedWork && finalState.Receipts.Count == 2, "lost handoff recovered and completed cleanly");
    }

    // 3. Crash between Batch 1 and Batch 2 + early close after seal followed via FollowDelivery without rescanning folder.
    {
        var folder = Path.Combine(parentRoot, "w8-two-batch-resume");
        var sdir = Path.Combine(parentRoot, "w8-two-batch-state");
        Directory.CreateDirectory(folder);
        for (int i = 1; i <= 4; i++)
            File.WriteAllText(Path.Combine(folder, $"m{i}.jpg"), $"two-batch-{i}");

        var server = new BackgroundQueueSimulated
        {
            BackgroundImport = true,
            ProcessingProgress = true,
            MaxBatch = 2
        };
        var store = new StateStore(sdir);

        // Interrupt right after Batch 1 is queued (before Batch 2 is created).
        using (var c1 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
        {
            using var cts1 = new CancellationTokenSource();
            server.OnAfterQueue = () => { if (server.QueueCalls == 1) cts1.Cancel(); };
            var d1 = await c1.Connect("https://two-batch.home.test/");
            var l1 = Library.Scan(folder, takeout: false);
            var s1 = new Selection(l1, d1);
            foreach (var p in l1.Photos) s1.Assign(p, [d1.Info.Members[0]]);
            try { await c1.SendWithState(s1, "w8-2b-key", store, null, cts1.Token, pollInterval: pollFast); throw new Exception("missed batch-1 stop"); }
            catch (OperationCanceledException) { }
            server.OnAfterQueue = null;
        }
        var midState = store.Load(new Uri("https://two-batch.home.test/"), server.AlbumId, server.Generation)!;
        Check(midState.Delivery is { Sealed: false, Sent.Length: 2, Batches.Length: 1 } && !midState.ProcessingOnAlbum,
            "mid-run state holds 1 queued batch in unsealed Delivery");

        // Resume, let Batch 2 upload & seal, then simulate user clicking "Finish in background" (early close after seal!).
        using (var c2 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
        {
            using var cts2 = new CancellationTokenSource();
            var d2 = await c2.Connect("https://two-batch.home.test/");
            var l2 = Library.Scan(folder, takeout: false);
            var s2 = new Selection(l2, d2);
            s2.RestoreFrom(store.Load(d2.Address, d2.Info.AlbumId, d2.Info.Generation)!);
            var stopAfterHandoff = new SynchronousProgress<BackgroundRunProgress>(bg =>
            {
                if (bg.HandedOff) cts2.Cancel();
            });
            try { await c2.SendWithState(s2, "w8-2b-key", store, null, cts2.Token, runProgress: stopAfterHandoff, pollInterval: pollFast); throw new Exception("missed early-close stop"); }
            catch (OperationCanceledException) { }
        }
        var sealedState = store.Load(new Uri("https://two-batch.home.test/"), server.AlbumId, server.Generation)!;
        Check(sealedState.ProcessingOnAlbum && sealedState.Delivery is { Sealed: true, Sent.Length: 4, Batches.Length: 2 },
            "early close after seal leaves ProcessingOnAlbum=true with 4 sealed items");
        Check(server.TotalUploads == 4 && server.QueueCalls == 2 && server.RunTokensSeen.Count == 1,
            "Batch 1 was not re-uploaded and Batch 2 shared the same run token");

        // FollowDelivery completes tracking and receipt collection WITHOUT opening or scanning the photo folder!
        Directory.Delete(folder, recursive: true);
        using (var c3 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
        {
            var followed = await c3.FollowDelivery(new Uri("https://two-batch.home.test/"), store, pollInterval: pollFast);
            Check(followed.Summary == new Summary(4, 0, 0, 0), $"FollowDelivery expected Summary(4,0,0,0), got {followed.Summary}");
        }
        var doneState = store.Load(new Uri("https://two-batch.home.test/"), server.AlbumId, server.Generation)!;
        Check(!doneState.HasUnfinishedWork && doneState.Receipts.Count == 4, "FollowDelivery cleared Delivery and saved all 4 receipts");
    }

    // 4. Blocked batch / attention status reports actionable message (including failureCodes when provided).
    {
        var folder = Path.Combine(parentRoot, "w8-blocked");
        var sdir = Path.Combine(parentRoot, "w8-blocked-state");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "x.jpg"), "blocked-x");

        var server = new BackgroundQueueSimulated
        {
            BackgroundImport = true,
            ProcessingProgress = false,
            SimulateAttentionBlocked = true,
            AttentionFailureCodes = ["storage_read_only"]
        };
        var store = new StateStore(sdir);
        using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
        var dest = await client.Connect("https://blocked.home.test/");
        var lib = Library.Scan(folder, takeout: false);
        var sel = new Selection(lib, dest);
        sel.Assign(lib.Photos[0], [dest.Info.Members[0]]);

        try
        {
            await client.SendWithState(sel, "w8-blk-key", store, null, default, pollInterval: pollFast);
            throw new Exception("expected attention error on blocked batch");
        }
        catch (ImportProblem problem)
        {
            Check(problem.Message.Contains("needs attention", StringComparison.Ordinal)
                && problem.Message.Contains("storage_read_only", StringComparison.Ordinal),
                $"unexpected blocked message: {problem.Message}");
        }
        Check(store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)?.ProcessingOnAlbum == true,
            "sealed Delivery preserved on attention so photos are not blindly re-uploaded");
    }

    // 5. Fallback to synchronous /finish when backgroundImport is false.
    {
        var folder = Path.Combine(parentRoot, "w8-fallback");
        var sdir = Path.Combine(parentRoot, "w8-fallback-state");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "f1.jpg"), "fallback-1");
        File.WriteAllText(Path.Combine(folder, "f2.jpg"), "fallback-2");

        var server = new BackgroundQueueSimulated { BackgroundImport = false, ProcessingProgress = false };
        var store = new StateStore(sdir);
        using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
        var dest = await client.Connect("https://fallback.home.test/");
        Check(!dest.Info.BackgroundImport, "backgroundImport false");
        var lib = Library.Scan(folder, takeout: false);
        var sel = new Selection(lib, dest);
        foreach (var p in lib.Photos) sel.Assign(p, [dest.Info.Members[0]]);

        var outcome = await client.SendWithState(sel, "w8-fb-key", store, null, default, pollInterval: pollFast);
        Check(outcome.Summary == new Summary(2, 0, 0, 0) && server.FinishCalls == 1 && server.QueueCalls == 0,
            $"expected synchronous /finish fallback (finish={server.FinishCalls}, queue={server.QueueCalls})");
    }

    // 6. Blocker 1: a sealed earlier background run ("Finish in background") is followed and cleared, then the new selection is sent!
    {
        var folder = Path.Combine(parentRoot, "w8-sealed-then-new");
        var sdir = Path.Combine(parentRoot, "w8-sealed-then-new-state");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "old1.jpg"), "old-1");
        File.WriteAllText(Path.Combine(folder, "old2.jpg"), "old-2");

        var server = new BackgroundQueueSimulated { BackgroundImport = true, ProcessingProgress = true };
        var store = new StateStore(sdir);

        // Run 1: upload and seal old1 + old2, then click "Finish in background" (cancel after handoff).
        using (var c1 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
        {
            var d1 = await c1.Connect("https://sealed-next.home.test/");
            var l1 = Library.Scan(folder, takeout: false);
            var s1 = new Selection(l1, d1);
            foreach (var p in l1.Photos) s1.Assign(p, [d1.Info.Members[0]]);
            using var cts1 = new CancellationTokenSource();
            var stopAfterSeal = new SynchronousProgress<BackgroundRunProgress>(bg => { if (bg.HandedOff) cts1.Cancel(); });
            try { await c1.SendWithState(s1, "w8-sn-key", store, null, cts1.Token, runProgress: stopAfterSeal, pollInterval: pollFast); throw new Exception("missed handoff stop"); }
            catch (OperationCanceledException) { }
        }
        Check(store.Load(new Uri("https://sealed-next.home.test/"), server.AlbumId, server.Generation)?.ProcessingOnAlbum == true,
            "Run 1 left a sealed Delivery on disk");

        // Run 2: user reopens later, adds new1.jpg + new2.jpg (andnew2 disappears during upload -> Skipped!), selects ONLY the new photos, and sends!
        File.WriteAllText(Path.Combine(folder, "new1.jpg"), "new-1");
        File.WriteAllText(Path.Combine(folder, "new2.jpg"), "new-2");
        using (var c2 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
        {
            var d2 = await c2.Connect("https://sealed-next.home.test/");
            var l2 = Library.Scan(folder, takeout: false);
            var s2 = new Selection(l2, d2);
            s2.Assign(l2.Photos.Single(p => p.Relative == "new1.jpg"), [d2.Info.Members[0]]);
            s2.Assign(l2.Photos.Single(p => p.Relative == "new2.jpg"), [d2.Info.Members[0]]);
            File.Delete(Path.Combine(folder, "new2.jpg")); // simulate missing file in new selection so Skipped list is verified too

            var outcome2 = await c2.SendWithState(s2, "w8-sn-key", store, null, default, pollInterval: pollFast);
            Check(outcome2.Summary == new Summary(1, 0, 0, 0),
                $"new selection after sealed delivery must send new1.jpg and report Summary(1,0,0,0), got {outcome2.Summary}");
            Check(outcome2.Skipped is [{ Relative: "new2.jpg", Reason: SkipReason.Missing }],
                $"expected new2.jpg in Skipped list, got {outcome2.Skipped.Length}");
        }
        var finalSaved = store.Load(new Uri("https://sealed-next.home.test/"), server.AlbumId, server.Generation)!;
        Check(!finalSaved.HasUnfinishedWork && finalSaved.Receipts.Count == 3 && server.TotalUploads == 3 && server.RunTokensSeen.Count == 2,
            $"expected both runs settled with 3 receipts and 2 run tokens (receipts={finalSaved.Receipts.Count}, uploads={server.TotalUploads}, runs={server.RunTokensSeen.Count})");
    }

    // 7. Item 3: processing failure after all photos are placed records receipts, clears Delivery, returns Warning, and never locks future sends.
    {
        var folder = Path.Combine(parentRoot, "w8-proc-warn");
        var sdir = Path.Combine(parentRoot, "w8-proc-warn-state");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "p1.jpg"), "proc-1");

        var server = new BackgroundQueueSimulated
        {
            BackgroundImport = true,
            ProcessingProgress = true,
            SimulateProcessingAttention = true
        };
        var store = new StateStore(sdir);
        using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
        var dest = await client.Connect("https://proc-warn.home.test/");
        var lib1 = Library.Scan(folder, takeout: false);
        var sel1 = new Selection(lib1, dest);
        sel1.Assign(lib1.Photos[0], [dest.Info.Members[0]]);

        var outcome1 = await client.SendWithState(sel1, "w8-pw-key", store, null, default, pollInterval: pollFast);
        Check(outcome1.Summary == new Summary(1, 0, 0, 0) && !string.IsNullOrEmpty(outcome1.Warning),
            $"expected placed photo Summary(1,0,0,0) with processing warning, got summary={outcome1.Summary}, warning='{outcome1.Warning}'");
        var after1 = store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!;
        Check(!after1.HasUnfinishedWork && after1.Receipts.Count == 1,
            "processing failure after placement must clear Delivery and record receipts");

        // Subsequent send of a new photo succeeds cleanly without repeating old error.
        server.SimulateProcessingAttention = false;
        File.WriteAllText(Path.Combine(folder, "p2.jpg"), "proc-2");
        var lib2 = Library.Scan(folder, takeout: false);
        var sel2 = new Selection(lib2, dest);
        sel2.Assign(lib2.Photos.Single(p => p.Relative == "p2.jpg"), [dest.Info.Members[0]]);
        var outcome2 = await client.SendWithState(sel2, "w8-pw-key", store, null, default, pollInterval: pollFast);
        Check(outcome2.Summary == new Summary(1, 0, 0, 0) && outcome2.Warning == null,
            $"second send after processing warning must succeed cleanly, got {outcome2.Summary}, warning='{outcome2.Warning}'");
    }

    // 8. Item 6: crash between server seal and local Sealed=true treats "already sealed" as sealed on next send + new photo.
    {
        var folder = Path.Combine(parentRoot, "w8-crash-seal");
        var sdir = Path.Combine(parentRoot, "w8-crash-seal-state");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "s1.jpg"), "seal-1");

        var server = new BackgroundQueueSimulated
        {
            BackgroundImport = true,
            ProcessingProgress = true,
            DropFirstSealReplyAfterServerSeal = true
        };
        var store = new StateStore(sdir);
        using (var c1 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5), maxRetries: 0))
        {
            var d1 = await c1.Connect("https://crash-seal.home.test/");
            var l1 = Library.Scan(folder, takeout: false);
            var s1 = new Selection(l1, d1);
            s1.Assign(l1.Photos[0], [d1.Info.Members[0]]);
            try { await c1.SendWithState(s1, "w8-cs-key", store, null, default, pollInterval: pollFast); throw new Exception("missed simulated seal crash"); }
            catch (ImportProblem) { }
        }
        var midState = store.Load(new Uri("https://crash-seal.home.test/"), server.AlbumId, server.Generation)!;
        Check(midState.Delivery is { Sealed: false, Sent.Length: 1 } && midState.Pending == null,
            "local state has unsealed Delivery after crash between server seal and local Sealed=true");

        // User adds s2.jpg and sends again: Run 1 is recognized as already sealed on server, finished, and s2.jpg is sent in Run 2!
        File.WriteAllText(Path.Combine(folder, "s2.jpg"), "seal-2");
        using (var c2 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
        {
            var d2 = await c2.Connect("https://crash-seal.home.test/");
            var l2 = Library.Scan(folder, takeout: false);
            var s2 = new Selection(l2, d2);
            foreach (var p in l2.Photos) s2.Assign(p, [d2.Info.Members[0]]);
            var outcome2 = await c2.SendWithState(s2, "w8-cs-key", store, null, default, pollInterval: pollFast);
            Check(outcome2.Summary == new Summary(1, 1, 0, 0) && server.RunTokensSeen.Count == 2,
                $"expected 1 added (s2) + 1 already handled (s1) across 2 runs without Invalid request, got {outcome2.Summary}, runs={server.RunTokensSeen.Count}");
        }
    }

    // 9. Item 4: handoff crash recovery preserves files skipped before the crash instead of marking them handled.
    {
        var folder = Path.Combine(parentRoot, "w8-handoff-skipped");
        var sdir = Path.Combine(parentRoot, "w8-handoff-skipped-state");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "good.jpg"), "good-bytes");
        File.WriteAllText(Path.Combine(folder, "vanished.jpg"), "vanished-bytes");

        var server = new BackgroundQueueSimulated
        {
            BackgroundImport = true,
            ProcessingProgress = false,
            DropFirstQueueReplyAfterAccept = true
        };
        var store = new StateStore(sdir);
        using (var c1 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5), maxRetries: 0))
        {
            var d1 = await c1.Connect("https://handoff-skip.home.test/");
            var l1 = Library.Scan(folder, takeout: false);
            var s1 = new Selection(l1, d1);
            foreach (var p in l1.Photos) s1.Assign(p, [d1.Info.Members[0]]);
            // Delete vanished.jpg right after scan so it is skipped BEFORE /queue crashes!
            File.Delete(Path.Combine(folder, "vanished.jpg"));
            using var cts1 = new CancellationTokenSource();
            server.OnAfterQueue = () => cts1.Cancel();
            try { await c1.SendWithState(s1, "w8-hs-key", store, null, default, pollInterval: pollFast); throw new Exception("missed dropped /queue"); }
            catch (OperationCanceledException) { }
        }
        server.OnAfterQueue = null;

        // Resume while vanished.jpg is still missing (or check that a restored file is uploaded / missing file is still reported in Skipped).
        // Keep vanished.jpg present during scan and delete again before upload so Skipped list reports it on resume!
        File.WriteAllText(Path.Combine(folder, "vanished.jpg"), "vanished-bytes");
        using (var c2 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
        {
            var d2 = await c2.Connect("https://handoff-skip.home.test/");
            var l2 = Library.Scan(folder, takeout: false);
            var s2 = new Selection(l2, d2);
            foreach (var p in l2.Photos) s2.Assign(p, [d2.Info.Members[0]]);
            File.Delete(Path.Combine(folder, "vanished.jpg"));
            var outcome2 = await c2.SendWithState(s2, "w8-hs-key", store, null, default, pollInterval: pollFast);
            Check(outcome2.Summary == new Summary(1, 0, 0, 0) && server.TotalUploads == 1,
                $"expected good.jpg added once without re-upload, got {outcome2.Summary}, uploads={server.TotalUploads}");
            Check(outcome2.Skipped is [{ Relative: "vanished.jpg", Reason: SkipReason.Missing }],
                $"skipped file before crash must not be marked handled and must appear in Skipped, got {outcome2.Skipped.Length}");
        }
    }
}

static async Task CheckUnlabelledImportAndCreateMembers(string parentRoot)
{
    var pollFast = TimeSpan.FromMilliseconds(5);

    // 1. Plain folder unlabelled import (recognize: true) on an empty-member album + old-server refusal.
    {
        var folder = Path.Combine(parentRoot, "w9-plain-unlabelled");
        var sdir = Path.Combine(parentRoot, "w9-plain-unlabelled-state");
        Directory.CreateDirectory(Path.Combine(folder, "TripSubfolder"));
        File.WriteAllText(Path.Combine(folder, "u1.jpg"), "unlabelled-1");
        File.WriteAllText(Path.Combine(folder, "TripSubfolder", "u2.jpg"), "unlabelled-2");

        // Server without unlabelledImport refuses SetIncludeUnlabelled and AssignUnlabelled.
        var oldServer = new BackgroundQueueSimulated { Members = [], UnlabelledImport = false };
        using (var oldClient = new AlbumClient(oldServer))
        {
            var oldDest = await oldClient.Connect("https://old-unlabelled.home.test/");
            var oldLib = Library.Scan(folder, takeout: false);
            var oldSel = new Selection(oldLib, oldDest);
            await Refused(() => { oldSel.SetIncludeUnlabelled(true); return Task.CompletedTask; }, "old server refuses SetIncludeUnlabelled");
            await Refused(() => { oldSel.AssignUnlabelled(oldLib.Photos[0]); return Task.CompletedTask; }, "old server refuses AssignUnlabelled");
        }

        // Modern server with members: [], unlabelledImport: true, backgroundImport: true.
        var server = new BackgroundQueueSimulated
        {
            Members = [],
            UnlabelledImport = true,
            BackgroundImport = true,
            ProcessingProgress = true
        };
        var store = new StateStore(sdir);
        using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
        var dest = await client.Connect("https://unlabelled.home.test/");
        Check(dest.Info.Members.Length == 0 && dest.Info.UnlabelledImport, "empty-member album advertises unlabelledImport");

        var lib = Library.Scan(folder, takeout: false);
        var sel = new Selection(lib, dest);
        sel.SetIncludeUnlabelled(true);
        sel.ReapplyWithOthersToChoices();
        Check(sel.Count == 2 && sel.UnlabelledSelectedCount == 2, $"expected 2 unlabelled folder photos selected, got {sel.Count}");

        // StateStore round-trip preserves IncludeUnlabelled and Recognize choices.
        sel.AssignUnlabelled(lib.Photos[0], new DateOnly(2026, 7, 10));
        store.Save(sel.ExportState());
        var restored = new Selection(lib, dest);
        restored.RestoreFrom(store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!);
        Check(restored.IncludeUnlabelled && restored.Count == 2 && restored.UnlabelledSelectedCount == 2
            && restored.DateHint(lib.Photos[0]) == "2026-07-10T12:00:00",
            "RestoreFrom preserves IncludeUnlabelled, Recognize choices, and fallback date");

        // Downgrading server before Send refuses before transferring any bytes.
        server.UnlabelledImport = false;
        await Refused(() => client.SendWithState(restored, "w9-u-key", store, null, default, pollInterval: pollFast),
            "downgraded server without unlabelledImport must refuse before upload");
        Check(server.TotalUploads == 0, "zero bytes sent when unlabelledImport unavailable");

        server.UnlabelledImport = true;
        var outcome = await client.SendWithState(restored, "w9-u-key", store, null, default, pollInterval: pollFast);
        Check(outcome.Summary == new Summary(0, 0, 2, 0) && server.RecognizePhotosSeen == 2,
            $"expected 2 waiting recognize:true photos, got summary={outcome.Summary}, recognize={server.RecognizePhotosSeen}");
        var afterSend = store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!;
        Check(afterSend.Receipts.Count == 2 && afterSend.Receipts.Values.All(r => r.Outcome == "waiting"),
            "held unlabelled photos recorded with waiting receipt");
    }

    // 2. Takeout export with IncludeUnlabelled=true: unlabelled included, named mapped normally, Keep out/trashed/archived/damaged/unruled-person excluded!
    {
        var takeoutDir = Path.Combine(parentRoot, "w9-takeout-unlabelled");
        var sdir = Path.Combine(parentRoot, "w9-takeout-unlabelled-state");
        Directory.CreateDirectory(takeoutDir);
        File.WriteAllText(Path.Combine(takeoutDir, "unlabelled.jpg"), "tk-unlabelled");
        File.WriteAllText(Path.Combine(takeoutDir, "unlabelled.jpg.json"), """{"title":"unlabelled.jpg"}""");
        File.WriteAllText(Path.Combine(takeoutDir, "named.jpg"), "tk-named");
        File.WriteAllText(Path.Combine(takeoutDir, "named.jpg.json"), """{"people":[{"name":"Ivy"}]}""");
        File.WriteAllText(Path.Combine(takeoutDir, "vetoed.jpg"), "tk-vetoed");
        File.WriteAllText(Path.Combine(takeoutDir, "vetoed.jpg.json"), """{"people":[{"name":"Oak"}]}""");
        File.WriteAllText(Path.Combine(takeoutDir, "stranger.jpg"), "tk-stranger");
        File.WriteAllText(Path.Combine(takeoutDir, "stranger.jpg.json"), """{"people":[{"name":"Stranger"}]}""");
        File.WriteAllText(Path.Combine(takeoutDir, "trashed.jpg"), "tk-trashed");
        File.WriteAllText(Path.Combine(takeoutDir, "trashed.jpg.json"), """{"trashed":true}""");
        File.WriteAllText(Path.Combine(takeoutDir, "archived.jpg"), "tk-archived");
        File.WriteAllText(Path.Combine(takeoutDir, "archived.jpg.json"), """{"archived":true}""");
        File.WriteAllText(Path.Combine(takeoutDir, "damaged.jpg"), "tk-damaged");
        File.WriteAllText(Path.Combine(takeoutDir, "damaged.jpg.json"), "{bad json");

        var server = new BackgroundQueueSimulated { UnlabelledImport = true, BackgroundImport = false };
        using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
        var dest = await client.Connect("https://tk-unlabelled.home.test/");
        var lib = Library.Scan(takeoutDir, takeout: true);
        var sel = new Selection(lib, dest);
        sel.SetIncludeUnlabelled(true);
        sel.Rules["Ivy"].Include = dest.Info.Members.Single(m => m.Id == "ivy");
        sel.Rules["Oak"].KeepOut = true;
        sel.ApplyRules();

        Check(sel.Count == 2 && sel.UnlabelledSelectedCount == 1 && sel.Blocked == 2,
            $"expected 2 selected (1 named + 1 unlabelled) and 2 blocked (Oak + trashed), got Count={sel.Count}, Unlabelled={sel.UnlabelledSelectedCount}, Blocked={sel.Blocked}");
        var namedChoice = sel.Get(lib.Photos.Single(p => p.Relative == "named.jpg"))!;
        var unlabelledChoice = sel.Get(lib.Photos.Single(p => p.Relative == "unlabelled.jpg"))!;
        Check(!namedChoice.Recognize && namedChoice.Members.SequenceEqual(["ivy"]), "named Takeout photo uses member ID without recognize:true");
        Check(unlabelledChoice.Recognize && unlabelledChoice.Members.Length == 0, "unlabelled Takeout photo uses recognize:true with empty members");
        Check(sel.Get(lib.Photos.Single(p => p.Relative == "stranger.jpg")) == null, "unruled person photo is not treated as unlabelled");
        Check(sel.Get(lib.Photos.Single(p => p.Relative == "damaged.jpg")) == null, "damaged-sidecar photo is not selected automatically");

        var outcome = await client.SendWithState(sel, "w9-tk-key", new StateStore(sdir), null, default);
        Check(outcome.Summary == new Summary(1, 0, 1, 0) && server.RecognizePhotosSeen == 1 && server.NamedPhotosSeen == 1,
            $"expected 1 added + 1 waiting on mixed named/unlabelled finish, got {outcome.Summary}");
    }

    // 3. In-app family member creation (createMembers / POST /api/admin/import/members) from an empty-member album -> import!
    {
        var folder = Path.Combine(parentRoot, "w9-create-members");
        var sdir = Path.Combine(parentRoot, "w9-create-members-state");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "sky.jpg"), "photo-sky");
        File.WriteAllText(Path.Combine(folder, "sky.jpg.json"), """{"people":[{"name":"Sky"}]}""");
        File.WriteAllText(Path.Combine(folder, "pebble.jpg"), "photo-pebble");
        File.WriteAllText(Path.Combine(folder, "pebble.jpg.json"), """{"people":[{"name":"Pebble"}]}""");

        var server = new BackgroundQueueSimulated
        {
            Members = [],
            CreateMembers = true,
            BackgroundImport = true,
            ProcessingProgress = true
        };
        using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));

        // Plain HTTP refuses member creation before ever attempting login.
        var httpDest = await client.Connect("http://127.0.0.1:8080/");
        var validProp = NewMemberProposal.Create("Sky", "person", "friends", "private-lib-scope", "private-card-sky");
        await Refused(() => client.CreateMembersWithSignIn(httpDest, [validProp], "admin", "fixture-pass"),
            "CreateMembers must require HTTPS");
        Check(server.AdminActions.Count == 0, "HTTP rejection must not contact /api/admin/login");

        var httpsDest = await client.Connect("https://fresh-family.home.test/");
        Check(httpsDest.Info.Members.Length == 0 && httpsDest.Info.SupportsCreateMembers, "empty HTTPS album supports createMembers");

        // Invalid names / groups / duplicate proposals are rejected locally before /api/admin/login.
        foreach (Action badProposal in new Action[]
        {
            () => NewMemberProposal.Create("   ", "person", "family", "lib", "k1"),
            () => NewMemberProposal.Create(new string('a', 41), "person", "family", "lib", "k2"),
            () => NewMemberProposal.Create("Sky, Kit", "person", "family", "lib", "k3"),
            () => NewMemberProposal.Create("<Sky>", "person", "family", "lib", "k4"),
            () => NewMemberProposal.Create("Sky\nKit", "person", "family", "lib", "k5"),
            () => NewMemberProposal.Create("Sky", "person", "pets", "lib", "k6"),
            () => NewMemberProposal.Create("Pebble", "pet", "family", "lib", "k7")
        })
        {
            await Refused(() => { badProposal(); return Task.CompletedTask; }, "invalid NewMemberProposal must be rejected");
        }
        await Refused(() => client.CreateMembersWithSignIn(httpsDest, [validProp, validProp], "admin", "fixture-pass"),
            "duplicate sourceKey in one request refused before login");
        Check(server.AdminActions.Count == 0, "invalid proposals never touch /api/admin/login");

        var lib = Library.Scan(folder, takeout: true);
        var sel = new Selection(lib, httpsDest);
        sel.SetStartDate(new DateOnly(2020, 1, 1));

        var skyProposal = NewMemberProposal.Create("  Sky  ", "person", "friends", "private-lib-scope", "private-card-sky");
        var petProposal = NewMemberProposal.Create("Pebble", "pet", null, "private-lib-scope", "private-card-pebble");
        Check(skyProposal.Name == "Sky" && skyProposal.Group == "friends" && petProposal.Group == "pets",
            "whitespace normalization and default pet group");

        var (refreshedDest, createdMembers) = await client.CreateMembersWithSignIn(
            httpsDest, [skyProposal, petProposal], "admin", "fixture-only-pass");
        Check(createdMembers.Length == 2 && refreshedDest.Info.Members.Length == 2,
            "2 members created and returned in refreshed Destination");
        Check(server.AdminActions.SequenceEqual(["/api/admin/login", "/api/admin/import/members", "/api/admin/logout"]),
            $"expected login -> import/members -> logout sequence, got [{string.Join(", ", server.AdminActions)}]");

        // Refresh active Selection in-app without rescanning or reconnecting manually, map rules, and import!
        sel = sel.WithUpdatedAlbum(refreshedDest);
        Check(sel.StartDate == new DateOnly(2020, 1, 1) && sel.MembersByGroup.Length == 2,
            "WithUpdatedAlbum preserves settings and exposes newly created members");
        foreach (var m in createdMembers)
            sel.Rules[m.Name].Include = m;
        sel.SetStartDate(null);
        sel.ApplyRules();
        Check(sel.Count == 2, $"expected both photos matched to newly created members, got {sel.Count}");

        var sendOutcome = await client.SendWithState(sel, "w9-cm-key", new StateStore(sdir), null, default, pollInterval: pollFast);
        Check(sendOutcome.Summary == new Summary(2, 0, 0, 0),
            $"import immediately after in-app member creation expected Summary(2,0,0,0), got {sendOutcome.Summary}");
    }

    // 4. Items 2 & 5: removed unlabelled photos stay removed across toggles/restore, and AssignUnlabelled rejects labelled photos!
    {
        var folder = Path.Combine(parentRoot, "w9-removal-and-labels");
        var sdir = Path.Combine(parentRoot, "w9-removal-and-labels-state");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "keep.jpg"), "keep-u");
        File.WriteAllText(Path.Combine(folder, "drop.jpg"), "drop-u");

        var server = new BackgroundQueueSimulated { UnlabelledImport = true, BackgroundImport = true };
        var store = new StateStore(sdir);
        using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
        var dest = await client.Connect("https://removal.home.test/");
        var lib = Library.Scan(folder, takeout: false);
        var sel = new Selection(lib, dest);
        sel.SetIncludeUnlabelled(true);
        sel.ReapplyWithOthersToChoices();
        Check(sel.Count == 2, "both unlabelled photos initially selected");

        var dropPhoto = lib.Photos.Single(p => p.Relative == "drop.jpg");
        sel.Remove(dropPhoto);
        Check(sel.Count == 1, "drop.jpg removed on review");

        // Toggling pets or member Only-with-others rules and calling ReapplyWithOthersToChoices must NOT re-add drop.jpg!
        sel.SetIncludePets(false);
        sel.ReapplyWithOthersToChoices();
        sel.SetMemberWithOthers("ivy", true);
        sel.ReapplyWithOthersToChoices();
        Check(sel.Count == 1 && sel.Get(dropPhoto) == null, "removed unlabelled photo must not come back after toggles");

        // Persisting and restoring state preserves the removal, while a newly discovered undecided file IS added!
        store.Save(sel.ExportState());
        File.WriteAllText(Path.Combine(folder, "fresh.jpg"), "fresh-u");
        var libWithFresh = Library.Scan(folder, takeout: false);
        var restored = new Selection(libWithFresh, dest);
        restored.RestoreFrom(store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!);
        restored.ReapplyWithOthersToChoices();
        Check(restored.Count == 2
            && restored.Get(libWithFresh.Photos.Single(p => p.Relative == "drop.jpg")) == null
            && restored.Get(libWithFresh.Photos.Single(p => p.Relative == "fresh.jpg")) is { Recognize: true },
            $"expected keep.jpg + fresh.jpg selected and drop.jpg still removed after restore, got Count={restored.Count}");

        // Item 5: AssignUnlabelled rejects photos that carry labels (cannot bypass Only-with-others!).
        var tkDir = Path.Combine(parentRoot, "w9-labelled-reject");
        Directory.CreateDirectory(tkDir);
        File.WriteAllText(Path.Combine(tkDir, "solo.jpg"), "solo-ivy");
        File.WriteAllText(Path.Combine(tkDir, "solo.jpg.json"), """{"people":[{"name":"Ivy"}]}""");
        var tkLib = Library.Scan(tkDir, takeout: true);
        var tkSel = new Selection(tkLib, dest);
        tkSel.Rules["Ivy"].Include = dest.Info.Members.Single(m => m.Id == "ivy");
        tkSel.Rules["Ivy"].WithOthers = true;
        tkSel.ApplyRules();
        Check(tkSel.Count == 0 && tkSel.SkippedAlone == 1, "Only-with-others solo photo skipped");
        await Refused(() => { tkSel.AssignUnlabelled(tkLib.Photos[0]); return Task.CompletedTask; },
            "AssignUnlabelled must reject photos that have labels");
        Check(tkSel.Count == 0, "rejected AssignUnlabelled left photo unselected");
    }
}

static async Task CheckWindowsDarkThemeAndHandoffFollowUps(string parentRoot)
{
    var pollFast = TimeSpan.FromMilliseconds(5);

    // 1. HTTP 400 "Invalid request" fallback in TryEnqueueBatch: server seals Run 1 after batch 1 (MaxBatch=1),
    //    so batch 2 hits 400 on /queue, follows Run 1, preserves Run 1's Added count, and queues batch 2 into Run 2.
    {
        var folder = Path.Combine(parentRoot, "w10-400-fallback");
        var sdir = Path.Combine(parentRoot, "w10-400-fallback-state");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "a.jpg"), "photo-a");
        File.WriteAllText(Path.Combine(folder, "b.jpg"), "photo-b");

        var server = new BackgroundQueueSimulated
        {
            BackgroundImport = true,
            ProcessingProgress = false,
            MaxBatch = 1,
            SealFirstRunAfterFirstQueue = true
        };
        var store = new StateStore(sdir);
        using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
        var dest = await client.Connect("https://fallback-400.home.test/");
        var lib = Library.Scan(folder, takeout: false);
        var sel = new Selection(lib, dest);
        foreach (var p in lib.Photos) sel.Assign(p, [dest.Info.Members[0]]);

        var outcome = await client.SendWithState(sel, "w10-400-key", store, null, default, pollInterval: pollFast);
        Check(outcome.Summary == new Summary(2, 0, 0, 0) && server.RunTokensSeen.Count == 2,
            $"expected 2 added across 2 rotated runs after 400 fallback, got {outcome.Summary}, runs={server.RunTokensSeen.Count}");

        // 1b. HTTP 400 "Invalid request" on /queue while the server run is STILL in "receiving" state
        //     must probe ProbeServerRunState, detect "receiving", and throw ImportProblem immediately instead of polling forever!
        var folderUnsealed = Path.Combine(parentRoot, "w10-400-unsealed");
        var sdirUnsealed = Path.Combine(parentRoot, "w10-400-unsealed-state");
        Directory.CreateDirectory(folderUnsealed);
        File.WriteAllText(Path.Combine(folderUnsealed, "u1.jpg"), "unsealed-1");
        File.WriteAllText(Path.Combine(folderUnsealed, "u2.jpg"), "unsealed-2");
        var unsealed400Server = new BackgroundQueueSimulated
        {
            BackgroundImport = true,
            ProcessingProgress = false,
            MaxBatch = 1,
            RejectSecondQueueWith400KeepReceiving = true
        };
        using var unsealedClient = new AlbumClient(unsealed400Server, retryDelay: TimeSpan.FromMilliseconds(5));
        var unsealedDest = await unsealedClient.Connect("https://unsealed-400.home.test/");
        var unsealedLib = Library.Scan(folderUnsealed, takeout: false);
        var unsealedSel = new Selection(unsealedLib, unsealedDest);
        foreach (var p in unsealedLib.Photos) unsealedSel.Assign(p, [unsealedDest.Info.Members[0]]);
        await Refused(
            () => unsealedClient.SendWithState(unsealedSel, "w10-unsealed-key", new StateStore(sdirUnsealed), null, default, pollInterval: pollFast),
            "400 Invalid request while run is still receiving must throw ImportProblem rather than following unsealed run");
        Check(unsealed400Server.RunTokensSeen.Count == 1,
            $"expected no rotated run when 400 happened on unsealed receiving run, got {unsealed400Server.RunTokensSeen.Count}");

        // 1c. After rotating from sealed Run 1 to Run 2 on 400, if a crash happens BEFORE Run 2 is sealed,
        //     the unsealed checkpoint on disk must NOT carry Run 1's EarlierAdded, so resuming does not double-count!
        var folderCrash = Path.Combine(parentRoot, "w10-400-crash");
        var sdirCrash = Path.Combine(parentRoot, "w10-400-crash-state");
        Directory.CreateDirectory(folderCrash);
        File.WriteAllText(Path.Combine(folderCrash, "r1.jpg"), "rot-crash-1");
        File.WriteAllText(Path.Combine(folderCrash, "r2.jpg"), "rot-crash-2");
        var crashStore = new StateStore(sdirCrash);
        using var crashCts = new CancellationTokenSource();
        var crashServer = new BackgroundQueueSimulated
        {
            BackgroundImport = true,
            ProcessingProgress = false,
            MaxBatch = 1,
            SealFirstRunAfterFirstQueue = true
        };
        crashServer.OnAfterQueue = () =>
        {
            if (crashServer.QueueCalls == 2) crashCts.Cancel();
        };
        using (var crashClient = new AlbumClient(crashServer, retryDelay: TimeSpan.FromMilliseconds(5)))
        {
            var cd = await crashClient.Connect("https://crash-400.home.test/");
            var cl = Library.Scan(folderCrash, takeout: false);
            var cs = new Selection(cl, cd);
            foreach (var p in cl.Photos) cs.Assign(p, [cd.Info.Members[0]]);
            try { await crashClient.SendWithState(cs, "w10-crash-key", crashStore, null, crashCts.Token, pollInterval: pollFast); throw new Exception("missed cancel"); }
            catch (OperationCanceledException) { }
            var midState = crashStore.Load(cd.Address, cd.Info.AlbumId, cd.Info.Generation)!;
            Check(midState.Delivery is { Sealed: false, EarlierAdded: 0 },
                $"unsealed rotated delivery must keep EarlierAdded=0 on disk before seal, got EarlierAdded={midState.Delivery?.EarlierAdded}");
        }
        crashServer.OnAfterQueue = null;
        using (var resumeClient = new AlbumClient(crashServer, retryDelay: TimeSpan.FromMilliseconds(5)))
        {
            var rd = await resumeClient.Connect("https://crash-400.home.test/");
            var rl = Library.Scan(folderCrash, takeout: false);
            var rs = new Selection(rl, rd);
            foreach (var p in rl.Photos) rs.Assign(p, [rd.Info.Members[0]]);
            var resumedOut = await resumeClient.SendWithState(rs, "w10-crash-key", crashStore, null, default, pollInterval: pollFast);
            long totalCounted = (long)resumedOut.Summary.Added + resumedOut.Summary.AlreadyInAlbum + resumedOut.Summary.Waiting + resumedOut.Summary.Failed;
            Check(totalCounted == 2 && resumedOut.Summary == new Summary(1, 1, 0, 0),
                $"resuming after crash mid-rotated-run must count exactly 2 photos total without double-counting, got {resumedOut.Summary}");
        }
    }

    // 2. Followed old sealed run preserves outcome.EarlierRun AND hasNewSelection detects choice/revision changes on same IDs.
    {
        var folder = Path.Combine(parentRoot, "w10-choice-change");
        var sdir = Path.Combine(parentRoot, "w10-choice-change-state");
        Directory.CreateDirectory(folder);
        string p1Path = Path.Combine(folder, "c1.jpg");
        File.WriteAllText(p1Path, "orig-bytes");

        var server = new BackgroundQueueSimulated
        {
            BackgroundImport = true,
            ProcessingProgress = false,
            DropFirstSealReplyAfterServerSeal = true
        };
        var store = new StateStore(sdir);
        using (var c1 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5), maxRetries: 0))
        {
            var d1 = await c1.Connect("https://choice-change.home.test/");
            var l1 = Library.Scan(folder, takeout: false);
            var s1 = new Selection(l1, d1);
            s1.Assign(l1.Photos[0], [d1.Info.Members[0]]); // tagged Ivy only
            try { await c1.SendWithState(s1, "w10-cc-key", store, null, default, pollInterval: pollFast); throw new Exception("missed seal drop"); }
            catch (ImportProblem) { }
        }

        // 2a. User changes tag on c1.jpg from [ivy] to [ivy, kit] (same photo ID, new ChoiceSignature):
        //     hasNewSelection is true, so SendWithState continues past FollowDeliveryCore and sets EarlierRun = (1,0,0,0)!
        using (var c2 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
        {
            var d2 = await c2.Connect("https://choice-change.home.test/");
            var l2 = Library.Scan(folder, takeout: false);
            var s2 = new Selection(l2, d2);
            s2.Assign(l2.Photos[0], [d2.Info.Members[0], d2.Info.Members[1]]);
            var outChoice = await c2.SendWithState(s2, "w10-cc-key", store, null, default, pollInterval: pollFast);
            Check(outChoice.EarlierRun == new Summary(1, 0, 0, 0) && outChoice.Summary == new Summary(0, 1, 0, 0),
                $"expected EarlierRun=(1,0,0,0) and Summary=(0,1,0,0) on choice change, got EarlierRun={outChoice.EarlierRun}, Summary={outChoice.Summary}");
        }

        // 2b. Simulate another sealed run, then edit c1.jpg on disk (same photo ID, newer file Revision) -> re-uploads new bytes!
        server.DropFirstSealReplyAfterServerSeal = true;
        File.WriteAllText(Path.Combine(folder, "c2.jpg"), "second-photo");
        using (var c3 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5), maxRetries: 0))
        {
            var d3 = await c3.Connect("https://choice-change.home.test/");
            var l3 = Library.Scan(folder, takeout: false);
            var s3 = new Selection(l3, d3);
            s3.Assign(l3.Photos.Single(p => p.Relative == "c2.jpg"), [d3.Info.Members[0]]);
            try { await c3.SendWithState(s3, "w10-cc-key", store, null, default, pollInterval: pollFast); throw new Exception("missed seal drop 2"); }
            catch (ImportProblem) { }
        }
        string c2Path = Path.Combine(folder, "c2.jpg");
        File.WriteAllText(c2Path, "second-photo-edited");
        File.SetLastWriteTimeUtc(c2Path, DateTime.UtcNow.AddMinutes(5));
        using (var c4 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
        {
            var d4 = await c4.Connect("https://choice-change.home.test/");
            var l4 = Library.Scan(folder, takeout: false);
            var s4 = new Selection(l4, d4);
            s4.Assign(l4.Photos.Single(p => p.Relative == "c2.jpg"), [d4.Info.Members[0]]);
            var outRev = await c4.SendWithState(s4, "w10-cc-key", store, null, default, pollInterval: pollFast);
            Check(outRev.EarlierRun == new Summary(1, 0, 0, 0) && outRev.Summary == new Summary(1, 0, 0, 0),
                $"expected modified file revision to re-upload (Summary=1,0,0,0) and preserve EarlierRun=(1,0,0,0), got EarlierRun={outRev.EarlierRun}, Summary={outRev.Summary}");
        }
    }

    // 3. Windows Desktop XAML resource hygiene & Light/Dark WCAG AA contrast (>= 4.5:1).
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        string? desktopDir = null;
        while (dir != null)
        {
            string d1 = Path.Combine(dir.FullName, "Desktop");
            string d2 = Path.Combine(dir.FullName, "windows", "Desktop");
            if (File.Exists(Path.Combine(d1, "Theme.cs"))) { desktopDir = d1; break; }
            if (File.Exists(Path.Combine(d2, "Theme.cs"))) { desktopDir = d2; break; }
            dir = dir.Parent;
        }
        Check(desktopDir != null, "could not locate windows/Desktop directory");

        string mainXaml = File.ReadAllText(Path.Combine(desktopDir!, "MainWindow.xaml"), Encoding.UTF8);
        Check(!System.Text.RegularExpressions.Regex.IsMatch(mainXaml, @"#[0-9A-Fa-f]{3,8}\b"),
            "MainWindow.xaml must use DynamicResource theme brushes with zero hardcoded hex colours");

        string appXaml = File.ReadAllText(Path.Combine(desktopDir!, "App.xaml"), Encoding.UTF8);
        string themeCs = File.ReadAllText(Path.Combine(desktopDir!, "Theme.cs"), Encoding.UTF8);

        var light = new Dictionary<string, string>(StringComparer.Ordinal);
        var dark = new Dictionary<string, string>(StringComparer.Ordinal);
        foreach (System.Text.RegularExpressions.Match m in System.Text.RegularExpressions.Regex.Matches(
            themeCs, @"\(""([A-Za-z0-9]+)"",\s*""(#[0-9A-Fa-f]{6,8})"",\s*""(#[0-9A-Fa-f]{6,8})""\)"))
        {
            light[m.Groups[1].Value] = m.Groups[2].Value;
            dark[m.Groups[1].Value] = m.Groups[3].Value;
        }
        Check(light.Count >= 22, $"expected >= 22 theme tokens in Theme.cs, got {light.Count}");

        foreach (string xaml in new[] { mainXaml, appXaml })
        {
            foreach (System.Text.RegularExpressions.Match dm in System.Text.RegularExpressions.Regex.Matches(
                xaml, @"\{DynamicResource\s+([A-Za-z0-9]+)\}"))
            {
                string key = dm.Groups[1].Value;
                Check(light.ContainsKey(key) && dark.ContainsKey(key), $"DynamicResource '{key}' missing from Theme.cs");
            }
        }

        static double Luminance(string hex)
        {
            string h = hex.TrimStart('#');
            if (h.Length == 8) h = h[2..]; // strip AARRGGBB alpha for solid pairs
            int r = Convert.ToInt32(h[..2], 16), g = Convert.ToInt32(h[2..4], 16), b = Convert.ToInt32(h[4..6], 16);
            static double Chan(int c) { double s = c / 255.0; return s <= 0.03928 ? s / 12.92 : Math.Pow((s + 0.055) / 1.055, 2.4); }
            return 0.2126 * Chan(r) + 0.7152 * Chan(g) + 0.0722 * Chan(b);
        }
        static double Contrast(string fg, string bg)
        {
            double l1 = Luminance(fg), l2 = Luminance(bg);
            return (Math.Max(l1, l2) + 0.05) / (Math.Min(l1, l2) + 0.05);
        }

        (string Fg, string Bg)[] pairs =
        [
            ("Pine", "PageBg"),
            ("ButtonFg", "ButtonBg"),
            ("Pine", "InputBg"),
            ("Pine", "SourceCardBg"),
            ("Pine", "SummaryPanelBg"),
            ("Pine", "CardPanelBg"),
            ("Pine", "PhotoCardBg"),
            ("PhotoCardSelectedFg", "PhotoCardSelectedBg"),
            ("Muted", "PageBg"),
            ("Muted", "CardPanelBg"),
            ("Muted", "ThumbBg"),
            ("PrimaryFg", "Teal"),
            ("SidebarFg", "SidebarBg"),
            ("SidebarActiveFg", "SidebarActiveBg"),
            ("SidebarNoteFg", "SidebarBg"),
            ("StepLabelFg", "PageBg"),
            ("FeedbackFg", "PageBg"),
            ("HandoffTitleFg", "HandoffBg"),
            ("WarnFg", "WarnBg"),
            ("NoticeFg", "NoticeBg"),
            ("DangerStageFg", "HandoffBg"),
        ];

        foreach (var (paletteName, pal) in new[] { ("Light", light), ("Dark", dark) })
        {
            foreach (var (fg, bg) in pairs)
            {
                double cr = Contrast(pal[fg], pal[bg]);
                Check(cr >= 4.5, $"{paletteName} theme contrast {fg} ({pal[fg]}) on {bg} ({pal[bg]}) is {cr:F2}:1 (< 4.5:1)");
            }
        }
    }
}


sealed class SynchronousProgress<T>(Action<T> handler) : IProgress<T>
{
    public void Report(T value) => handler(value);
}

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
            foreach (var p in doc.RootElement.GetProperty("photos").EnumerateArray())
            {
                string id = p.GetProperty("id").GetString()!;
                string rev = p.GetProperty("rev").GetString()!;
                if (known.TryGetValue(id, out var seenRev) && seenRev == rev)
                    matched.Add(id);
            }
            return Reply(new { known = matched });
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
            }
        }
    }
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
