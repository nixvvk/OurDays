using System.IO.Compression;
using System.Text;
using System.Text.Json;
using OurDays.Import;
using static CheckHelpers;

// Core folder and Takeout scan, preview, send, scans of old photos, and hidden-item protection.
static class FolderChecks
{
    internal static async Task CheckCoreImport(DirectoryInfo root)
    {
        var pacific = Pacific;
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
        CheckCounts(library);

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
    }

    internal static async Task CheckScansMode(string parentRoot)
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


    internal static async Task CheckHiddenItemsSkipped(string parentRoot)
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
            CheckCounts(zipLib);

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

}
