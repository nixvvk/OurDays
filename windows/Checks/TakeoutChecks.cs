using System.IO.Compression;
using System.Text;
using System.Text.Json;
using OurDays.Import;
using static CheckHelpers;

// Google Takeout ZIP parts, JSON flags, Google Photos folder isolation, and incomplete-export veto.
static class TakeoutChecks
{
    internal static async Task CheckTakeoutZipAndFlags(string parentRoot)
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
        CheckCounts(incLib);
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
        CheckCounts(mixLib);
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

        // 3d (videos). One damaged video in a Takeout ZIP counts as UnreadableFiles (not IncompleteTakeout):
        // two good videos arrive, the damaged one is skipped, the kept video day stays, and the photo day is untouched.
        var badVidDir = Path.Combine(parentRoot, "w2-corrupt-video");
        Directory.CreateDirectory(badVidDir);
        string badVidZip = Path.Combine(badVidDir, "takeout-badvideo-001.zip");
        using (var zv = ZipFile.Open(badVidZip, ZipArchiveMode.Create))
        {
            AddZipEntry(zv, "Takeout/Google Photos/Photos from 2025/good-photo.jpg", "good-photo-bytes-000", fixedTime);
            AddZipEntry(zv, "Takeout/Google Photos/Photos from 2025/good-photo.jpg.json",
                """{"people":[{"name":"Sky"}],"photoTakenTime":{"timestamp":"1738756800"}}""");
            var v1 = zv.CreateEntry("Takeout/Google Photos/Photos from 2025/good1.mp4", CompressionLevel.Fastest);
            v1.LastWriteTime = fixedTime;
            using (var s = v1.Open()) s.Write(VideoChecks.Clip(201, noise: 8000, mp4: true, indexFirst: true));
            AddZipEntry(zv, "Takeout/Google Photos/Photos from 2025/good1.mp4.json",
                """{"people":[{"name":"Sky"}],"photoTakenTime":{"timestamp":"1738670400"}}""");
            var badVid = zv.CreateEntry("Takeout/Google Photos/Photos from 2025/corrupt-mid.mp4", CompressionLevel.Optimal);
            badVid.LastWriteTime = fixedTime;
            using (var bw = new StreamWriter(badVid.Open(), new UTF8Encoding(false)))
                bw.Write(string.Concat(Enumerable.Range(0, 150).Select(i => $"vid-chunk-{i:D4}-{(i * 7919) % 997}-")));
            AddZipEntry(zv, "Takeout/Google Photos/Photos from 2025/corrupt-mid.mp4.json",
                """{"people":[{"name":"Sky"}],"photoTakenTime":{"timestamp":"1738670400"}}""");
            var v2 = zv.CreateEntry("Takeout/Google Photos/Photos from 2025/good2.mp4", CompressionLevel.Fastest);
            v2.LastWriteTime = fixedTime;
            using (var s = v2.Open()) s.Write(VideoChecks.Clip(202, noise: 9000, mp4: true, indexFirst: true));
            AddZipEntry(zv, "Takeout/Google Photos/Photos from 2025/good2.mp4.json",
                """{"people":[{"name":"Sky"}],"photoTakenTime":{"timestamp":"1738756800"}}""");
        }
        byte[] rawVidZip = File.ReadAllBytes(badVidZip);
        byte[] vidNameBytes = Encoding.UTF8.GetBytes("corrupt-mid.mp4");
        int vidHdrPos = rawVidZip.AsSpan().IndexOf(vidNameBytes);
        Check(vidHdrPos > 0, "located corrupt-mid.mp4 local header");
        for (int b = vidHdrPos + vidNameBytes.Length + 4; b < vidHdrPos + vidNameBytes.Length + 60 && b < rawVidZip.Length; b++)
            rawVidZip[b] ^= 0xFF;
        File.WriteAllBytes(badVidZip, rawVidZip);

        var badVidLib = Library.Scan(badVidDir, takeout: true, videos: true);
        var badVidPhotoLib = Library.Scan(badVidDir, takeout: true, videos: false);
        Check(!badVidLib.IncompleteTakeout, "one damaged video in a ZIP must not stop the whole Takeout");
        Check(badVidLib.UnreadableFiles == 1 && badVidLib.HasUnreadableParts,
            $"damaged ZIP video must count as UnreadableFiles (got {badVidLib.UnreadableFiles})");
        Check(!badVidPhotoLib.IncompleteTakeout && badVidPhotoLib.UnreadableFiles == 0 && !badVidPhotoLib.HasUnreadableParts,
            "damaged ZIP video must not affect photo scan");

        var vidServer = new VideoAlbum();
        using var vidClient = new AlbumClient(vidServer, retryDelay: TimeSpan.FromMilliseconds(5));
        var vidAlbum = await vidClient.Connect("https://w2-bad-video.home.test/");
        var vidOffer = await vidClient.AskVideos(vidAlbum);
        var vidSel = new Selection(badVidLib, AlbumClient.ForVideos(vidAlbum, vidOffer.Limits!));
        vidSel.Rules["Sky"].Include = vidAlbum.Info.Members[0];
        vidSel.ApplyRules();
        Check(vidSel.Count == 3, "all 3 ZIP videos initially selected");

        var vidState = new StateStore(Path.Combine(parentRoot, "w2-bad-video-state"));
        var vidUtc = TimeZoneInfo.Utc;
        var vidToday = new DateOnly(2025, 2, 10);
        string vidSrcKey = LastImport.SourceKey("google-takeout", badVidLib.Root);
        var priorDays = new Dictionary<string, ImportDays> { [vidSrcKey] = new("2025-01-20", "2025-01-20") };
        vidState.Save(new SavedAlbumState(2, vidAlbum.Address.AbsoluteUri, "google-takeout", badVidLib.Root, vidUtc.Id,
            [], [], [], null, new(), AlbumId: vidAlbum.Info.AlbumId, Generation: vidAlbum.Info.Generation, Imported: priorDays));
        string vidMemberId = vidAlbum.Info.Members[0].Id;
        var vidRun = LastImportRun.Create(vidToday, "2025-02-05", export: true, media: MediaChoice.Both, sourceKey: vidSrcKey,
            photosLeftOut: badVidPhotoLib.HasUnreadableParts, videosLeftOut: badVidLib.HasUnreadableParts,
            member: vidMemberId, source: "google-takeout", libraryId: badVidLib.LibraryId("w2-bad-video-key"),
            members: [vidMemberId], minimum: 1);
        vidState.BeginRun(vidAlbum.Address, vidAlbum.Info.AlbumId, vidAlbum.Info.Generation, vidRun, vidToday, vidUtc);
        var vidOut = await vidClient.SendVideos(vidSel, "w2-bad-video-key", vidState, pollInterval: TimeSpan.Zero);
        Check(vidOut.Summary.Added == 2, $"expected 2 good videos uploaded past 1 damaged ZIP video, got {vidOut.Summary.Added}");
        Check(vidOut.Skipped.Length == 1 && vidOut.Skipped[0].Reason == SkipReason.Unreadable,
            "damaged ZIP video skipped with SkipReason.Unreadable instead of stopping import");
        vidState.FinishRun(vidAlbum.Address, vidAlbum.Info.AlbumId, vidAlbum.Info.Generation,
            photosLeftOut: false,
            videosLeftOut: vidOut.Skipped.Length > 0 || vidOut.Summary.UnresolvedFailures > 0 || vidOut.Stopped != null,
            videosCompleted: vidOut.Stopped == null);
        var savedAfter = vidState.Load(vidAlbum.Address, vidAlbum.Info.AlbumId, vidAlbum.Info.Generation)!;
        Check(savedAfter.Imported![vidSrcKey].Videos == "2025-01-20",
            $"kept day for videos must stay at 2025-01-20, got {savedAfter.Imported[vidSrcKey].Videos}");
        Check(savedAfter.Imported[vidSrcKey].Photos == "2025-02-05",
            $"kept day for photos must advance to 2025-02-05 untouched by damaged video, got {savedAfter.Imported[vidSrcKey].Photos}");
        var vidReport = vidState.ReportsFor(vidAlbum.Address, vidAlbum.Info.AlbumId).Read().Single();
        Check(vidReport.Photos && !vidReport.Videos, "report after damaged ZIP video must have photos: true, videos: false");
        badVidLib.ReleaseArchives();
        badVidPhotoLib.ReleaseArchives();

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


    internal static void CheckTakeoutPhotosOnly(string parentRoot)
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
            CheckCounts(lib);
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


    internal static async Task CheckTakeoutVetoIncomplete(string parentRoot)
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
                CheckCounts(hiddenLib);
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

}
