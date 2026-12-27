using System.Buffers.Binary;
using System.IO.Compression;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using OurDays.Import;

// Finding and sending videos, with invented clips and a simulated album. The rules are in album/IMPORT.md.
static class VideoChecks
{
    private static string done = "nothing";

    private static void Check(bool success, string description)
    {
        if (!success) throw new Exception("videos: " + description);
        done = description;
    }

    private static byte[] Box(string type, params byte[][] parts)
    {
        int size = 8 + parts.Sum(p => p.Length);
        byte[] head = new byte[8];
        BinaryPrimitives.WriteInt32BigEndian(head, size);
        Encoding.Latin1.GetBytes(type).CopyTo(head, 4);
        return [.. head, .. parts.SelectMany(p => p)];
    }

    private static byte[] Number(uint value)
    {
        byte[] bytes = new byte[4];
        BinaryPrimitives.WriteUInt32BigEndian(bytes, value);
        return bytes;
    }

    // A file with the boxes of a video and noise in the place of pictures.
    internal static byte[] Clip(int seed, int noise = 5000, double seconds = 4.5, string? camera = null, bool indexFirst = false, bool mp4 = false)
    {
        byte[] pictures = new byte[noise];
        new Random(seed).NextBytes(pictures);
        byte[] header = Box("mvhd", new byte[12], Number(600), Number((uint)(seconds * 600)), new byte[80]);
        byte[] meta = [];
        if (camera != null)
        {
            byte[] keys = Box("keys", Number(0), Number(2), Box("mdta", Encoding.ASCII.GetBytes("com.example.other")),
                Box("mdta", Encoding.ASCII.GetBytes("com.apple.quicktime.creationdate")));
            byte[] value = Box("data", Number(1), Number(0), Encoding.ASCII.GetBytes(camera));
            byte[] list = Box("ilst", Box("\0\0\0\u0001", Box("data", Number(1), Number(0), Encoding.ASCII.GetBytes("x"))), Box("\0\0\0\u0002", value));
            byte[] boxes = [.. Box("hdlr", new byte[24]), .. keys, .. list];
            meta = mp4 ? Box("udta", Box("meta", Number(0), boxes)) : Box("meta", boxes);
        }
        byte[] index = Box("moov", header, meta), type = Box("ftyp", Encoding.ASCII.GetBytes(mp4 ? "isom" : "qt  "), Number(0)), data = Box("mdat", pictures);
        return indexFirst ? [.. type, .. index, .. data] : [.. type, .. data, .. index];
    }

    internal static async Task Run(string parent)
    {
        string root = Path.Combine(parent, "video-checks");
        CheckMovie();
        CheckFolder(Path.Combine(root, "folder"));
        CheckTakeout(Path.Combine(root, "takeout"));
        CheckSameName(Path.Combine(root, "same-name"));
        CheckOtherFormats(Path.Combine(root, "other-name"));
        await Limited(() => CheckTransfer(Path.Combine(root, "send")), "send");
        await Limited(() => CheckResume(Path.Combine(root, "resume")), "resume");
        await Limited(() => CheckRefusals(Path.Combine(root, "refusals")), "refusals");
        await Limited(() => CheckQueue(Path.Combine(root, "queue")), "queue");
    }

    // A client that asks without end must fail here, not keep the build waiting.
    private static async Task Limited(Func<Task> check, string name)
    {
        try { await Task.Run(check).WaitAsync(TimeSpan.FromMinutes(1)); }
        catch (TimeoutException) { throw new Exception($"videos: {name} did not end, after: {done}"); }
    }

    private static void CheckMovie()
    {
        foreach (bool mp4 in new[] { false, true })
            foreach (bool first in new[] { false, true })
            {
                byte[] clip = Clip(1, camera: "2026-07-04T23:30:00-0500", indexFirst: first, mp4: mp4);
                var facts = Movie.Read(() => new MemoryStream(clip));
                Check(facts == new MovieFacts(4.5, new DateOnly(2026, 7, 4)), $"length and camera day, mp4 {mp4}, index first {first}");
                var packed = Movie.Read(() => new NonSeekableReadStream(clip));
                Check(packed == (first ? facts : new MovieFacts(null, null)), "a packed video is not read to its end for its index");
            }
        Check(Movie.Read(() => new MemoryStream(Clip(1))) == new MovieFacts(4.5, null), "no camera day, so no sure date");
        byte[] whole = Clip(1, camera: "2026-07-04T23:30:00-0500", indexFirst: true);
        for (int cut = 0; cut < 400; cut++) Movie.Read(() => new MemoryStream(whole[..cut]));
        for (int at = 0; at < 400; at++)
        {
            byte[] damaged = [.. whole];
            damaged[at] ^= 0xFF;
            Movie.Read(() => new MemoryStream(damaged));
        }
    }

    private static void Put(string folder, string name, byte[] bytes, int minute = 0)
    {
        string path = Path.Combine(folder, name);
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        File.WriteAllBytes(path, bytes);
        File.SetLastWriteTimeUtc(path, new DateTime(2026, 7, 5, 10, minute, 0, DateTimeKind.Utc));
    }

    private static string[] Names(Library library) => [.. library.Photos.Select(p => p.Relative.Replace('\\', '/')).Order(StringComparer.Ordinal)];

    private static void CheckFolder(string folder)
    {
        Put(folder, "beach.jpg", "picture-1"u8.ToArray());
        Put(folder, "live.jpg", "picture-2"u8.ToArray());
        var before = Library.Scan(folder, false);
        Put(folder, "live.mov", Clip(2));
        Put(folder, "beach/waves.MP4", Clip(3, camera: "2026-07-04T23:30:00-0500", mp4: true));
        Put(folder, "phone.m4v", Clip(4));
        Put(folder, "notes.avi", Clip(5));
        Put(folder, "empty.mov", []);
        var photos = Library.Scan(folder, false);
        Check(!photos.VideosOnly && Names(photos).SequenceEqual(Names(before)), "the scan for photos stays the same");
        var videos = Library.Scan(folder, false, videos: true);
        Check(videos.VideosOnly && videos.Photos.Count == 2 && videos.LivePhotoParts == 1, "two videos and one moving part: " + string.Join(", ", Names(videos)));
        Check(videos.Photos.Single(p => p.Extension == ".m4v").ExifDay == null, "a video without a sure date says so");
        Check(videos.Photos.Single(p => p.Extension == ".mp4").ExifDay == new DateOnly(2026, 7, 4), "the day of the camera");
        Check(videos.EmptyVideos == 1 && photos.EmptyVideos == 0, "an empty video is counted");
        Check(photos.Counts().Contains("Videos in a format that not every album takes   1 (AVI)", StringComparison.Ordinal)
            && videos.Counts().Contains("Videos in a format that the album does not take yet   1 (AVI)", StringComparison.Ordinal), "both reports name the other format");
        Check(videos.Counts().Contains("Videos found   2") && videos.Counts().Contains("Moving parts of Live Photos (not sent)   1"), "counts name videos");
        CheckHelpers.CheckCounts(photos);
        CheckHelpers.CheckCounts(videos);
    }

    private static string Card(string title, params string[] people) => JsonSerializer.Serialize(new
    {
        title,
        photoTakenTime = new { timestamp = "1783209600" },
        geoData = new { latitude = 0.5, longitude = -30.5 },
        people = people.Select(name => new { name })
    });

    private static void CheckTakeout(string folder)
    {
        const string year = "Takeout/Google Photos/Photos from 2026/", album = "Takeout/Google Photos/Summer/";
        (string Name, byte[] Bytes)[] files =
        [
            (year + "clip.mp4", Clip(10)), (year + "clip.mp4.supplemental-metadata.json", Encoding.UTF8.GetBytes(Card("clip.mp4", "Sky"))),
            (album + "clip.mp4", Clip(10)), (album + "clip.mp4.supplemental-metadata.json", Encoding.UTF8.GetBytes(Card("clip.mp4", "Oak"))),
            (year + "live.jpg", "picture"u8.ToArray()), (year + "live.mp4", Clip(11)),
            (album + "live.mp4", Clip(11)),
            (year + "alone.mov", Clip(12))
        ];
        foreach (var (name, bytes) in files) Put(Path.Combine(folder, "open"), name, bytes);
        string zips = Path.Combine(folder, "zips");
        Directory.CreateDirectory(zips);
        for (int part = 0; part < 2; part++)
        {
            using var zip = ZipFile.Open(Path.Combine(zips, $"takeout-20260705T100000Z-{part + 1:000}.zip"), ZipArchiveMode.Create);
            // The video and its card can be in different parts.
            foreach (var (name, bytes) in files.Where((_, i) => i % 2 == part))
            {
                using var entry = zip.CreateEntry(name).Open();
                entry.Write(bytes);
            }
        }
        foreach (string source in new[] { Path.Combine(folder, "open"), zips })
        {
            var library = Library.Scan(source, true, videos: true);
            Check(library.Photos.Count == 2 && library.LivePhotoParts == 2, $"copies and Live Photos in {Path.GetFileName(source)}: {string.Join(", ", Names(library))}, {library.LivePhotoParts}");
            var clip = library.Photos.Single(p => p.Extension == ".mp4");
            Check(clip.Data.People.Order().SequenceEqual(["Oak", "Sky"]) && clip.Data.Location != null
                && clip.Data.TakenAt == DateTimeOffset.FromUnixTimeSeconds(1783209600), "labels of every copy, place and date");
            Check(library.Photos.Single(p => p.Extension == ".mov").Data.TakenAt == null, "no card, no date");
            Check(Library.Scan(source, true).Photos.Count == 1, "the photos of the same export");
        }
    }

    // Videos that the album does not take are counted, never opened, and change nothing for the others.
    private static void CheckOtherFormats(string folder)
    {
        const string year = "Takeout/Google Photos/Photos from 2006/", album = "Takeout/Google Photos/Seaside/";
        byte[] old = "old film"u8.ToArray();
        (string Name, byte[] Bytes)[] files =
        [
            (year + "clip.mp4", Clip(30)),
            (year + "beach.AVI", old), (year + "beach.AVI.json", Encoding.UTF8.GetBytes(Card("beach.AVI", "Sky"))),
            (album + "beach.AVI", old),                        // the same one twice, in a folder without anything else
            (year + "phone.3gp", old),
            (year + "trash.mkv", old), (year + "trash.mkv.json", """{"title":"trash.mkv","trashed":true}"""u8.ToArray()),
            (year + "empty.wmv", [])
        ];
        string open = Path.Combine(folder, "open"), zips = Path.Combine(folder, "zips");
        Directory.CreateDirectory(zips);
        using (var zip = ZipFile.Open(Path.Combine(zips, "takeout-20260705T100000Z-001.zip"), ZipArchiveMode.Create))
            foreach (var (name, bytes) in files)
            {
                Put(open, name, bytes);
                using var entry = zip.CreateEntry(name).Open();
                entry.Write(bytes);
            }
        foreach (string source in new[] { open, zips })
            foreach (bool videos in new[] { false, true })
            {
                var library = Library.Scan(source, true, videos: videos);
                Check(library.Photos.Count == (videos ? 1 : 0) && library.CorruptEntries == 0 && !library.IncompleteTakeout, "the others stay as they are");
                var other = OtherFormats.Of(library.OtherVideos, data => data.Trashed == true);
                Check(other is { Count: 2, Names: "3GP, AVI" }, $"other formats in {Path.GetFileName(source)}: {other.Count} ({other.Names})");
                Check(library.OtherVideos.Any(v => v.Data.People.Contains("Sky")), "the label of such a video");
            }
    }

    // Some cameras number photos and videos together, so a real video can have the name of a photo.
    private static void CheckSameName(string folder)
    {
        byte[] large = Clip(20, noise: 41 * 1024 * 1024);      // 4.5 seconds, with its index at the end
        (string Name, byte[] Bytes, bool OpenSent, bool PackedSent)[] files =
        [
            ("ten.mov", Clip(21, seconds: 10, indexFirst: true), false, false),
            ("longer.mov", Clip(22, seconds: 10.1, indexFirst: true), true, true),
            ("large.mov", large, false, true),                 // packed, its length cannot be read, so its size decides
            ("small.mov", Clip(23, seconds: 600), true, false) // the same, and it is small
        ];
        const string year = "Takeout/Google Photos/Photos from 2026/", album = "Takeout/Google Photos/Summer/";
        string open = Path.Combine(folder, "open"), zips = Path.Combine(folder, "zips");
        Directory.CreateDirectory(zips);
        using (var zip = ZipFile.Open(Path.Combine(zips, "takeout-20260705T100000Z-001.zip"), ZipArchiveMode.Create))
            foreach (var (name, bytes, _, _) in files)
                foreach (var (path, content) in new[] { (year + Path.ChangeExtension(name, ".jpg"), Encoding.UTF8.GetBytes(name)), (year + name, bytes), (album + name, bytes) })
                {
                    Put(open, path, content);
                    using var entry = zip.CreateEntry(path, CompressionLevel.Fastest).Open();
                    entry.Write(content);
                }
        foreach (bool packed in new[] { false, true })
        {
            string[] wanted = [.. files.Where(f => packed ? f.PackedSent : f.OpenSent).Select(f => f.Name).Order(StringComparer.Ordinal)];
            // As plain folders both places stay in the list; an export joins its copies.
            foreach (bool takeout in packed ? new[] { true } : [false, true])
            {
                var library = Library.Scan(packed ? zips : open, takeout, videos: true);
                string[] found = [.. library.Photos.Select(p => Path.GetFileName(p.Relative.Replace('\\', '/'))).Order(StringComparer.Ordinal)];
                string[] expected = takeout ? wanted : [.. wanted.SelectMany(name => new[] { name, name })];
                Check(found.SequenceEqual(expected) && library.LivePhotoParts == 2 * (files.Length - wanted.Length),
                    $"videos with the name of a photo, packed {packed}, export {takeout}: {string.Join(", ", found)}, {library.LivePhotoParts}");
            }
        }
        // The same name and size, but another, longer video: neither is dropped as a copy of the moving part.
        string other = Path.Combine(folder, "other");
        Put(other, "a/walk.jpg", "picture"u8.ToArray());
        Put(other, "a/walk.mov", Clip(24, seconds: 3));
        Put(other, "b/walk.mov", Clip(25, seconds: 300));
        var kept = Library.Scan(other, false, videos: true);
        Check(Names(kept).SequenceEqual(["b/walk.mov"]) && kept.LivePhotoParts == 1, "a longer video is no copy of a moving part");
    }

    private sealed record Setup(string Folder, StateStore Store, VideoAlbum Server, List<VideoProgress> Seen)
    {
        public AlbumClient Client() => new(Server, retryDelay: TimeSpan.Zero);

        public async Task<Selection> Choose(AlbumClient client, params string[] leaveOut)
        {
            var album = await client.Connect("https://video.test");
            var offer = await client.AskVideos(album);
            var review = new Selection(Library.Scan(Folder, false, videos: true), AlbumClient.ForVideos(album, offer.Limits!));
            foreach (var video in review.Library.Photos.Where(p => !leaveOut.Contains(p.Relative))) review.Assign(video, [album.Info.Members[0]]);
            return review;
        }

        public async Task<VideoOutcome> Send(CancellationToken stop = default, params string[] leaveOut)
        {
            using var client = Client();
            var review = await Choose(client, leaveOut);
            return await client.SendVideos(review, "key", Store, new SynchronousProgress<VideoProgress>(Seen.Add), stop, TimeSpan.Zero);
        }

        public string[] States() => Directory.Exists(Folder + "-state") ? Directory.GetFiles(Folder + "-state") : [];
    }

    private static Setup Start(string folder, int videos = 1, int noise = 50_000)
    {
        for (int n = 0; n < videos; n++) Put(folder, $"v{n}.mov", Clip(100 + n, noise), n);
        return new(folder, new StateStore(folder + "-state"), new VideoAlbum(), []);
    }

    private static async Task<string> Refused(Func<Task> action)
    {
        try { await action(); }
        catch (ImportProblem problem) { return problem.Message; }
        throw new Exception("videos: this should have been refused");
    }

    private static async Task CheckTransfer(string root)
    {
        var plain = Start(Path.Combine(root, "plain"), 2);
        var sent = await plain.Send();
        Check(sent.Summary == new Summary(2, 0, 0, 0) && sent.Skipped.Length == 0 && sent.Stopped == null, "two videos added");
        plain.Server.Arrived(plain.Folder, "v0.mov", "v1.mov");
        Check(plain.Server.Batches == 2 && plain.Server.Pieces > 8 && plain.Server.LargestPiece == VideoAlbum.Chunk, "one batch for each video, in pieces");
        Check(plain.Server.Starts.All(s => s.GetProperty("seconds").GetDouble() == 4.5 && !s.GetRawText().Contains("v0") && !s.GetRawText().Contains("v1")
            && !s.GetRawText().Contains("plain")), "the length is named, the name of the file is not");
        Check(plain.States().Length == 0, "nothing is left to remember");
        Check(plain.Seen[^1] is { Item: 2, Total: 2 } && plain.Seen.Any(p => p is { Step: VideoStep.Sending, Sent: > 0 }), "progress in bytes");
        int pieces = plain.Server.Pieces;
        Check((await plain.Send()).Summary == new Summary(0, 2, 0, 0) && plain.Server.Pieces == pieces, "a second import sends nothing");

        var counter = Start(Path.Combine(root, "counter"));
        Check((await counter.Send()).Summary.Added == 1, "the first video of that name");
        Put(counter.Folder, "v0.mov", Clip(140, 50_000), 1);
        counter.Server.Newer = true;
        Check((await counter.Send()).Summary == new Summary(1, 0, 0, 0) && counter.Server.Batches == 2, "another video under the same name is sent");
        counter.Server.Arrived(counter.Folder, "v0.mov");

        var copy = Start(Path.Combine(root, "copy"));
        copy.Server.HasCopy = true;
        Check((await copy.Send()).Summary.AlreadyInAlbum == 1 && copy.Server.Pieces == 0, "an exact copy costs no upload");

        var broken = Start(Path.Combine(root, "broken"));
        broken.Server.LoseAnswerOf = 3;
        broken.Server.CutPiece = 5;
        Check((await broken.Send()).Summary.Added == 1 && broken.Seen.Any(p => p.Step == VideoStep.Waiting), "a lost answer and a cut piece");
        broken.Server.Arrived(broken.Folder, "v0.mov");

        var last = Start(Path.Combine(root, "last"));
        last.Server.LoseLastAnswer = true;
        Check((await last.Send()).Summary.Added == 1, "the answer to the last piece is lost");

        var outage = Start(Path.Combine(root, "outage"));
        outage.Server.Outage = 12;
        Check((await outage.Send()).Summary.Added == 1, "more failures in a row than photos get");

        var again = Start(Path.Combine(root, "checksum"));
        again.Server.FailChecks = 1;
        Check((await again.Send()).Summary.Added == 1 && again.Server.Batches == 1 && again.Server.Starts.Select(s => s.GetProperty("client").GetString()).Distinct().Count() == 1,
            "bytes that were damaged on the way are sent again under the same client");
        var never = Start(Path.Combine(root, "never"));
        never.Server.FailChecks = 99;
        Check((await Refused(() => never.Send())).Contains("could not keep"), "but not without end");

        var zipped = Start(Path.Combine(root, "zipped"), 0);
        string zips = Path.Combine(root, "zips");
        Directory.CreateDirectory(zips);
        using (var zip = ZipFile.Open(Path.Combine(zips, "takeout-20260705T100000Z-001.zip"), ZipArchiveMode.Create))
        using (var entry = zip.CreateEntry("Takeout/Google Photos/Photos from 2026/clip.mp4").Open()) entry.Write(Clip(150, 50_000));
        using (var client = zipped.Client())
        {
            var album = await client.Connect("https://video.test");
            var review = new Selection(Library.Scan(zips, true, videos: true), AlbumClient.ForVideos(album, (await client.AskVideos(album)).Limits!));
            review.Assign(review.Library.Photos.Single(), [album.Info.Members[0]]);
            Check((await client.SendVideos(review, "key", zipped.Store, pollInterval: TimeSpan.Zero)).Summary.Added == 1
                && zipped.Server.Files.Single().SequenceEqual(Clip(150, 50_000)), "a video from a ZIP part");
        }
    }

    private static async Task CheckResume(string root)
    {
        foreach (bool resume in new[] { false, true })
        {
            var setup = resume ? await Interrupted(Path.Combine(root, "retry-edit"), 3)
                               : Start(Path.Combine(root, "start-edit"), 3);
            using var client = setup.Client();
            var review = await setup.Choose(client);
            Put(setup.Folder, "v0.mov", Clip(170, 60_000), 30);
            File.Delete(Path.Combine(setup.Folder, "v1.mov"));
            Put(setup.Folder, "new.mov", Clip(180, 60_000), 40);
            var outcome = await client.SendVideos(review, "key", setup.Store, pollInterval: TimeSpan.Zero);
            Check(outcome.Summary.Added == 1 && outcome.Stopped == null && setup.Server.Files.Length == 1,
                "only unchanged approved videos go through");
            setup.Server.Arrived(setup.Folder, "v2.mov");
            Check(outcome.Skipped.Length == 2 && outcome.Skipped.Contains(new SkippedFile("v0.mov", SkipReason.Changed))
                && outcome.Skipped.Contains(new SkippedFile("v1.mov", SkipReason.Missing)), "identify each skipped video");
            if (resume) Check(setup.Server.Cancelled == 1, "discard the partial edited video");
        }

        // Closed in the middle of a video.
        var closed = Start(Path.Combine(root, "closed"));
        using (var stop = new CancellationTokenSource())
        {
            closed.Server.OnPiece = n => { if (n == 4) stop.Cancel(); };
            try { await closed.Send(stop.Token); throw new Exception("videos: stop was ignored"); }
            catch (OperationCanceledException) { }
        }
        closed.Server.OnPiece = null;
        Check(closed.States().Length == 1, "the transfer is remembered");
        Check(!File.ReadAllText(closed.States()[0]).Contains("v0.mov"), "without the name of the file");
        long before = closed.Server.BytesTaken;
        Check((await closed.Send()).Summary.Added == 1 && closed.Server.Batches == 1, "it goes on in the same batch");
        Check(before > 0 && closed.Server.BytesTaken <= new FileInfo(Path.Combine(closed.Folder, "v0.mov")).Length + VideoAlbum.Chunk, "and from where it stopped");
        closed.Server.Arrived(closed.Folder, "v0.mov");

        // The album deleted the transfer in the meantime.
        foreach (bool batchToo in new[] { false, true })
        {
            var gone = await Interrupted(Path.Combine(root, "gone" + batchToo), 1);
            gone.Server.Forget(batchToo);
            Check((await gone.Send()).Summary.Added == 1 && gone.Server.Batches == (batchToo ? 2 : 1), "a transfer that is gone starts again");
            gone.Server.Arrived(gone.Folder, "v0.mov");
        }

        var expired = Start(Path.Combine(root, "expired"));
        expired.Server.OnPiece = n => { if (n == 4) expired.Server.Forget(false); };
        Check((await expired.Send()).Summary.Added == 1 && expired.Server.Batches == 2, "also between two pieces");
        expired.Server.Arrived(expired.Folder, "v0.mov");

        // All bytes arrived, the album was not asked to finish, and later deleted the batch.
        var late = Start(Path.Combine(root, "late"));
        using (var stop = new CancellationTokenSource())
        {
            late.Server.OnStatus = stop.Cancel;
            try { await late.Send(stop.Token); } catch (OperationCanceledException) { }
        }
        late.Server.OnStatus = null;
        late.Server.Forget(true);
        Check((await late.Send()).Summary.Added == 1, "a batch that waited too long is sent again");

        // The person takes the video out, or edits it.
        var left = await Interrupted(Path.Combine(root, "left"), 2);
        Check((await left.Send(default, "v0.mov")).Summary.Added == 1 && left.Server.Cancelled == 1, "a video that is no longer chosen is cancelled");
        var edited = await Interrupted(Path.Combine(root, "edited"), 1);
        Put(edited.Folder, "v0.mov", Clip(170, 60_000), 30);
        Check((await edited.Send()).Summary.Added == 1 && edited.Server.Cancelled == 1, "an edited video is sent anew");
        edited.Server.Arrived(edited.Folder, "v0.mov");

        // A damaged note and a restored album start from zero.
        var damaged = await Interrupted(Path.Combine(root, "damaged"), 1);
        File.WriteAllText(damaged.States()[0], "{");
        Check((await damaged.Send()).Summary.Added == 1, "a damaged note loses no video");
        var restored = await Interrupted(Path.Combine(root, "restored"), 1);
        restored.Server.Generation++;
        restored.Server.Forget(true);
        Check((await restored.Send()).Summary.Added == 1, "an album that was restored gets it from the start");
    }

    private static async Task<Setup> Interrupted(string folder, int videos)
    {
        var setup = Start(folder, videos);
        using var stop = new CancellationTokenSource();
        setup.Server.OnPiece = n => { if (n == 3) stop.Cancel(); };
        try { await setup.Send(stop.Token); } catch (OperationCanceledException) { }
        setup.Server.OnPiece = null;
        Check(setup.States().Length == 1, "interrupted");
        return setup;
    }

    private static async Task CheckRefusals(string root)
    {
        var old = Start(Path.Combine(root, "old"));
        using (var client = old.Client())
        {
            var review = await old.Choose(client);
            old.Server.Video = false;
            var offer = await client.AskVideos(review.Album);
            Check(offer is { Limits: null, Unavailable: null }, "an older album says nothing about videos");
            old.Server.Unavailable = "Install FFmpeg first.";
            Check((await client.AskVideos(review.Album)).Unavailable == "Install FFmpeg first.", "or says why");
            Check(await Refused(() => client.SendVideos(review, "key", old.Store)) == "Install FFmpeg first." && old.Server.Batches == 0, "and gets no video");
            old.Server.Video = true;
            var photos = new Selection(Library.Scan(old.Folder, false), review.Album);
            try { await client.SendVideos(photos, "key", old.Store); Check(false, "photos went the way of videos"); }
            catch (ArgumentException) { }
        }

        var full = Start(Path.Combine(root, "full"), 2);
        full.Server.Refuse = ("space", "The album has no space.", 4);
        var stopped = await full.Send();
        Check(stopped is { Stopped: "The album has no space.", Summary.Added: 0 } && full.States().Length == 1, "a full disk stops videos and keeps the place");
        Check((await full.Send()).Summary.Added == 2 && full.Server.Batches == 2, "later it goes on");

        var off = Start(Path.Combine(root, "off"));
        off.Server.Refuse = ("off", "Off.", 2);
        off.Server.Unavailable = "FFmpeg is gone.";
        off.Server.HideVideoAfterRefusal = true;
        Check((await off.Send()).Stopped == "FFmpeg is gone.", "switched off in the middle");

        var large = Start(Path.Combine(root, "large"), 2);
        large.Server.Refuse = ("size", "Too large.", 0);
        var result = await large.Send();
        Check(result.Summary.Added == 1 && result.Skipped is [{ Reason: SkipReason.TooLarge }], "a video that is too large is skipped and named");
        Check(large.States().Length == 0, "and not kept");

        var changed = Start(Path.Combine(root, "changed"));
        changed.Server.Refuse = ("changed", "Changed.", 0);
        Check((await changed.Send()).Summary.Added == 1 && changed.Server.Starts.Select(s => s.GetProperty("client").GetString()).Distinct().Count() == 2, "a new client");

        var missing = Start(Path.Combine(root, "missing"), 2);
        missing.Server.OnPiece = n => { if (n == 1) File.Delete(Path.Combine(missing.Folder, "v1.mov")); };
        result = await missing.Send();
        Check(result.Summary.Added == 1 && result.Skipped is [{ Relative: "v1.mov", Reason: SkipReason.Missing }], "a file that is gone is skipped and named");

        var held = Start(Path.Combine(root, "held"), 3);
        held.Server.Results = ["similar", "error", "ready"];
        Check((await held.Send()).Summary == new Summary(1, 0, 1, 1), "held and unusable videos are counted");
        Check((await held.Send()).Summary == new Summary(0, 2, 0, 1, Refused: 1) && held.Server.Batches == 3, "and not sent again");
    }

    private static async Task CheckQueue(string root)
    {
        var queue = Start(Path.Combine(root, "queue"), 2);
        queue.Server.Background = true;
        Check((await queue.Send()).Summary.Added == 2 && queue.Server is { Runs: 1, Sealed: 2 } && queue.States().Length == 0, "one run for both");

        // Closed after the first video was handed over.
        var closed = Start(Path.Combine(root, "closed"), 2);
        closed.Server.Background = true;
        using (var stop = new CancellationTokenSource())
        {
            closed.Server.OnStart = n => { if (n == 2) stop.Cancel(); };
            try { await closed.Send(stop.Token); } catch (OperationCanceledException) { }
        }
        closed.Server.OnStart = null;
        Check((await closed.Send()).Summary.Added == 2 && closed.Server is { Runs: 1, Batches: 2 }, "the first is not sent twice");
        closed.Server.Arrived(closed.Folder, "v0.mov", "v1.mov");

        // The album took the video, but the app was closed before the answer.
        var handed = Start(Path.Combine(root, "handed"));
        handed.Server.Background = true;
        using (var stop = new CancellationTokenSource())
        {
            handed.Server.OnQueue = stop.Cancel;
            try { await handed.Send(stop.Token); } catch (OperationCanceledException) { }
        }
        handed.Server.OnQueue = null;
        Check((await handed.Send()).Summary.Added == 1 && handed.Server is { Batches: 1, Queued: 1 }, "an answer that was missed");

        // The same for the end of the run.
        var end = Start(Path.Combine(root, "end"));
        end.Server.Background = true;
        using (var stop = new CancellationTokenSource())
        {
            end.Server.OnSeal = stop.Cancel;
            try { await end.Send(stop.Token); } catch (OperationCanceledException) { }
        }
        end.Server.OnSeal = null;
        var after = await end.Send();
        Check(after.Summary.Added == 1 && end.Server is { Batches: 1, Runs: 1 } && end.States().Length == 0, "the end of a run that was missed");

        // No space for the second: the first is still followed to its end.
        var full = Start(Path.Combine(root, "full"), 2);
        full.Server.Background = true;
        full.Server.OnStart = n => { if (n == 2) full.Server.Refuse = ("space", "Full.", full.Server.Pieces); };
        var outcome = await full.Send();
        Check(outcome is { Stopped: "Full.", Summary.Added: 1 } && full.States().Length == 1, "the first is reported");
        Check((await full.Send()).Summary is { Added: 1 } && full.Server.Batches == 2, "and the second goes on in a new run");
    }
}

// The album side of the contract, as far as an app can see it.
sealed class VideoAlbum : HttpMessageHandler
{
    internal const int Chunk = 7000;

    private sealed class Transfer
    {
        public string Client = "", Batch = "", Sha = "", Key = "";
        public long Size;
        public readonly MemoryStream Bytes = new();
        public bool Copy;
        public bool Received => Copy || Bytes.Length == Size;
        public string Status = "";
    }

    private readonly Dictionary<string, Transfer> transfers = [];
    private readonly HashSet<string> batches = [], closed = [];
    private readonly HashSet<string> known = [], refused = [];
    private readonly Dictionary<string, List<string>> runs = [];
    private int results;

    public bool Video = true, Background, Unnamed, HasCopy, LoseLastAnswer, HideVideoAfterRefusal, Newer, OldFormats, KeepOut;
    public string? Unavailable;
    public long Generation = 1;
    public int LoseAnswerOf, CutPiece, Outage, FailChecks;
    public (string Code, string Error, int AfterPieces)? Refuse;
    public string[] Results = [];
    public Action<int>? OnPiece, OnStart;
    public Action? OnStatus, OnQueue, OnSeal;
    public int Batches, Pieces, LargestPiece, Cancelled, Sealed, Queued;
    public long BytesTaken;
    public int Runs => runs.Count;
    public readonly List<JsonElement> Starts = [], Opened = [];
    public byte[][] Files => [.. transfers.Values.Where(t => t.Received).Select(t => t.Bytes.ToArray())];

    public void Arrived(string folder, params string[] names)
    {
        foreach (string name in names)
            if (Files.Count(f => f.SequenceEqual(File.ReadAllBytes(Path.Combine(folder, name)))) != 1) throw new Exception("videos: " + name + " did not arrive exactly once");
    }

    public void Forget(bool batchToo)
    {
        transfers.Clear();
        if (batchToo) batches.Clear();
    }

    private static HttpResponseMessage Reply(object body, int code = 200) =>
        new((HttpStatusCode)code) { Content = new StringContent(JsonSerializer.Serialize(body), Encoding.UTF8, "application/json") };

    private HttpResponseMessage? Refusal(int pieces)
    {
        if (Refuse is not { } r || pieces < r.AfterPieces) return null;
        Refuse = null;
        if (HideVideoAfterRefusal) Video = false;
        return Reply(new { error = r.Error, code = r.Code }, 400);
    }

    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken stop)
    {
        string path = request.RequestUri!.AbsolutePath;
        byte[] body = request.Content == null ? [] : await request.Content.ReadAsByteArrayAsync(stop);
        if (path == "/api/import/info")
        {
            var info = JsonSerializer.SerializeToNode(new AlbumInfo(2, "Paper Coast", [new Member("lia", "Lia", ["Lia"], "person", "family")],
                AlbumId: "alb-video", Generation: Generation, BackgroundImport: Background, ProcessingProgress: Background, UnlabelledImport: Unnamed))!.AsObject();
            if (Video) info["video"] = JsonNode.Parse($$"""{"version":1,"maxBytes":4294967296,"maxBatch":20,"chunkBytes":{{Chunk}},"freeBytes":9000000000,"formats":["mov","mp4","m4v"]}""");
            if (Video && OldFormats)
            {
                foreach (string format in new[] { "3gp", "3g2", "avi", "divx", "wmv", "asf", "mpg", "mpeg", "mts", "m2ts", "dv", "mkv", "webm" }) info["video"]!["formats"]!.AsArray().Add(format);
                info["video"]!["fileTime"] = true;
            }
            if (Video && KeepOut) info["video"]!["keepOut"] = true;
            if (!Video && Unavailable != null) info["videoUnavailable"] = Unavailable;
            return Reply(info);
        }
        if (path == "/api/uploads/status") return Reply(new Limits(true, true, true, 5_000_000, 100, ["JPEG", "PNG"]));
        if (path.EndsWith("/bytes", StringComparison.Ordinal)) return TakePiece(request, path.Split('/'), body, stop);

        using var doc = body.Length > 0 ? JsonDocument.Parse(body) : null;
        var json = doc?.RootElement ?? default;
        string[] parts = path.Trim('/').Split('/');
        if (path == "/api/import/known")
        {
            string[] ids = [.. json.GetProperty("photos").EnumerateArray().Select(p => p.GetProperty("id").GetString()!)];
            string[] had = [.. ids.Where(known.Contains)];
            return Reply(new { known = Newer ? [] : had, older = Newer ? had : [], refused = ids.Where(refused.Contains).Select(id => new { id, reason = "unreadable" }) });
        }
        if (path == "/api/import/batches")
        {
            if (json.GetProperty("media").GetString() != "video") return Reply(new { error = "Photos only", code = "kind" }, 400);
            Opened.Add(json.Clone());
            if (!KeepOut && (json.TryGetProperty("keepOut", out _) || json.TryGetProperty("keepOutOthers", out _))) return Reply(new { error = "Invalid batch" }, 400);
            string id = $"f{++Batches:x31}";             // no batch of a photo album beside it has such an id
            batches.Add(id);
            return Reply(new { id }, 201);
        }
        if (path == "/api/import/runs/status") return Status(json, stop);
        string batch = parts[3];
        if (!batches.Contains(batch)) return Reply(new { error = "Batch not found" }, 404);
        var mine = transfers.Where(t => t.Value.Batch == batch).ToArray();
        if (path.StartsWith("/api/uploads/batches/", StringComparison.Ordinal))
        {
            OnStatus?.Invoke();
            stop.ThrowIfCancellationRequested();
            foreach (var (_, t) in mine.Where(t => t.Value.Status == "")) Settle(t);
            return Reply(new { files = mine.Select(t => new { id = t.Value.Client, status = t.Value.Status, code = t.Value.Status == "error" ? FailChecks > 0 ? "checksum" : "unreadable" : null }), published = false });
        }
        switch (parts[^1])
        {
            case "videos": return StartTransfer(json, batch, stop);
            case "cancel":
                Cancelled++;
                transfers.Remove(parts[5]);
                return Reply(new { ok = true });
            case "queue":
                if (mine.Any(t => !t.Value.Received)) return Reply(new { error = "Still receiving" }, 400);
                string run = json.GetProperty("run").GetString()!;
                if (!runs.TryGetValue(run, out var queued)) runs[run] = queued = [];
                if (!queued.Contains(batch)) { queued.Add(batch); Queued++; }
                OnQueue?.Invoke();
                stop.ThrowIfCancellationRequested();
                return Reply(new { accepted = 1 }, 202);
            case "finish":
                var t0 = mine.Single().Value;
                if (json.GetProperty("photos").EnumerateArray().Single().GetProperty("id").GetString() != t0.Client) return Reply(new { error = "Unknown video" }, 400);
                (t0.Status == "error" ? refused : known).Add(t0.Key);
                return Reply(Count([t0]));
            default: return Reply(new { error = "Not found" }, 404);
        }
    }

    private static Summary Count(IReadOnlyCollection<Transfer> of) => new(
        of.Count(t => t.Status == "ready"), of.Count(t => t.Status == "duplicate"), of.Count(t => t.Status == "similar"), of.Count(t => t.Status == "error"));

    private void Settle(Transfer t)
    {
        bool right = t.Copy || Convert.ToHexString(SHA256.HashData(t.Bytes.ToArray())).Equals(t.Sha, StringComparison.OrdinalIgnoreCase);
        t.Status = !right || FailChecks > 0 ? "error" : t.Copy ? "duplicate" : results < Results.Length ? Results[results++] : "ready";
    }

    private HttpResponseMessage StartTransfer(JsonElement json, string batch, CancellationToken stop)
    {
        Starts.Add(json.Clone());
        OnStart?.Invoke(Starts.Count);
        stop.ThrowIfCancellationRequested();
        if (Refusal(Pieces) is { } no) return no;
        string client = json.GetProperty("client").GetString()!;
        var (id, transfer) = transfers.FirstOrDefault(t => t.Value.Batch == batch && t.Value.Client == client);
        if (transfer is { Status: "error" })
        {
            FailChecks--;
            transfers.Remove(id);
            transfer = null;
        }
        int code = transfer == null ? 201 : 200;
        if (transfer == null)
        {
            id = Guid.NewGuid().ToString("N");
            transfers[id] = transfer = new Transfer
            {
                Client = client, Batch = batch, Size = json.GetProperty("size").GetInt64(), Sha = json.GetProperty("sha256").GetString()!,
                Key = json.GetProperty("id").GetString()!, Copy = HasCopy
            };
        }
        return Reply(new { video = id, state = transfer.Received ? "received" : "receiving", offset = transfer.Bytes.Length }, code);
    }

    private HttpResponseMessage TakePiece(HttpRequestMessage request, string[] parts, byte[] piece, CancellationToken stop)
    {
        Pieces++;
        OnPiece?.Invoke(Pieces);
        stop.ThrowIfCancellationRequested();
        if (Outage > 0 && Outage-- > 0) return Reply(new { error = "Busy" }, 503);
        if (Refusal(Pieces) is { } no) return no;
        if (!transfers.TryGetValue(parts[6], out var transfer)) return Reply(new { error = "This transfer has expired.", code = "gone" }, 404);
        if (Pieces == CutPiece) throw new HttpRequestException("cut");
        var range = request.Content!.Headers.ContentRange!;
        LargestPiece = Math.Max(LargestPiece, piece.Length);
        if (piece.Length > Chunk || range.Length != transfer.Size || range.To - range.From + 1 != piece.Length) return Reply(new { error = "Wrong piece" }, 400);
        if (transfer.Received) return Reply(new { state = "received" }, 202);
        if (range.From != transfer.Bytes.Length) return Reply(new { error = "Continue", code = "offset", offset = transfer.Bytes.Length }, 409);
        transfer.Bytes.Write(piece);
        BytesTaken += piece.Length;
        if (Pieces == LoseAnswerOf || (LoseLastAnswer && transfer.Received)) { LoseLastAnswer = false; throw new HttpRequestException("lost"); }
        return Reply(transfer.Received ? new { state = "received", offset = transfer.Size } : new { state = "receiving", offset = transfer.Bytes.Length }, 202);
    }

    private HttpResponseMessage Status(JsonElement json, CancellationToken stop)
    {
        string run = json.GetProperty("run").GetString()!;
        if (json.TryGetProperty("batch", out var one)) return Reply(new { accepted = runs.TryGetValue(run, out var had) && had.Contains(one.GetString()!) ? 1 : 0 });
        if (!runs.TryGetValue(run, out var queued)) return Reply(new { error = "Not found" }, 404);
        if (json.TryGetProperty("seal", out var seal))
        {
            Sealed = seal.GetInt32();
            closed.Add(run);
            OnSeal?.Invoke();
            stop.ThrowIfCancellationRequested();
        }
        var mine = transfers.Values.Where(t => queued.Contains(t.Batch)).ToArray();
        if (!closed.Contains(run)) return Reply(new { state = "receiving", total = queued.Count, @checked = 0, added = 0, alreadyInAlbum = 0, waiting = 0, failed = 0, blocked = 0 });
        // First the stage of the videos, then the result.
        bool done = mine.All(t => t.Status != "");
        foreach (var t in mine.Where(t => t.Status == "")) { Settle(t); (t.Status == "error" ? refused : known).Add(t.Key); }
        var count = Count(done ? mine : []);
        return Reply(new
        {
            state = done ? "complete" : "processing", total = mine.Length, @checked = done ? mine.Length : 0, added = count.Added,
            alreadyInAlbum = count.AlreadyInAlbum, waiting = count.Waiting, failed = count.Failed, blocked = 0,
            processing = new { state = done ? "complete" : "processing", stages = new[] { new { module = "video", total = mine.Length, done = done ? mine.Length : 0, active = !done, failed = false } } }
        });
    }
}
