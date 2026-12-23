using System.IO.Compression;
using System.Text;
using OurDays.Import;

// Old formats go only to an album that names them, and what the app does not know is said and not guessed.
static class OldVideoChecks
{
    private static void Check(bool success, string description)
    {
        if (!success) throw new Exception("old videos: " + description);
    }

    // The start of an AVI: `first` frames in the header of the file, and all of them in the header of the pictures.
    private static byte[] Avi(uint frames, uint? first = null, bool list = true)
    {
        static byte[] Part(string name, params byte[][] body)
        {
            byte[] all = [.. body.SelectMany(b => b)];
            return [.. Encoding.ASCII.GetBytes(name), .. BitConverter.GetBytes(all.Length), .. all];
        }
        static byte[] Numbers(params uint[] values) => [.. values.SelectMany(BitConverter.GetBytes)];
        byte[] head = Part("avih", Numbers(40_000, 0, 0, 0, first ?? frames), new byte[36]);
        byte[] pictures = Part("strh", "vidsMJPG"u8.ToArray(), Numbers(0, 0, 0, 1, 25, 0, frames), new byte[20]);
        byte[] lists = Part("LIST", "hdrl"u8.ToArray(), head, Part("LIST", "strl"u8.ToArray(), pictures));
        return Part("RIFF", "AVI "u8.ToArray(), list ? lists : [], Part("JUNK", [1, 2, 3]), [0], Part("LIST", "movi"u8.ToArray(), Numbers(frames)));
    }

    private static readonly DateTime Changed = new(2005, 7, 5, 10, 0, 0, DateTimeKind.Utc);

    private static void Put(string folder, string name, byte[] bytes)
    {
        string path = Path.Combine(folder, name);
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        File.WriteAllBytes(path, bytes);
        File.SetLastWriteTimeUtc(path, Changed);
    }

    internal static async Task Run(string parent)
    {
        string root = Path.Combine(parent, "old-video-checks"), folder = Path.Combine(root, "folder");
        CheckLength();
        Put(folder, "walk.mov", VideoChecks.Clip(1));
        Put(folder, "beach.avi", Avi(250));
        Put(folder, "beach.jpg", [1]);                          // no Live Photo has an AVI
        Put(folder, "party.AVI", Avi(25 * 700, first: 100));
        Put(folder, "tape.dv", "tape"u8.ToArray());
        Put(folder, "phone.3gp", VideoChecks.Clip(2, indexFirst: true, mp4: true));
        Put(folder, "disc.vob", "disc"u8.ToArray());
        await CheckNewer(root, folder);
        await CheckEarlier(root, folder);
        CheckTakeout(Path.Combine(root, "takeout"));
    }

    private static void CheckLength()
    {
        double? Seconds(byte[] bytes, string name = "a.avi") => Movie.Read(() => new MemoryStream(bytes), name).Seconds;
        Check(Seconds(Avi(250)) == 10 && Seconds(Avi(25 * 700, first: 100)) == 700, "the length of an AVI, also of one over 1 GB");
        Check(Movie.Read(() => new NonSeekableReadStream(Avi(250)), "a.DIVX").Seconds == 10, "in a packed ZIP entry");
        Check(Seconds(Avi(250, list: false)) == null && Seconds(Avi(0)) == null, "an AVI that does not say it");
        Check(Seconds(VideoChecks.Clip(1), "a.3gp") == 4.5 && Seconds(VideoChecks.Clip(1), "a.dv") == null, "3GP is read like MP4, and DV is not");
        byte[] whole = Avi(250);
        for (int cut = 0; cut < whole.Length; cut++) Seconds(whole[..cut]);
        for (int at = 0; at < whole.Length; at++)
        {
            byte[] damaged = [.. whole];
            damaged[at] = 255;
            Seconds(damaged);
        }
    }

    private static async Task<(AlbumClient Client, VideoLimits Limits, Selection Photos, Library Videos)> Open(VideoAlbum album, string folder)
    {
        var client = new AlbumClient(album, retryDelay: TimeSpan.Zero);
        var target = await client.Connect("https://old.test/");
        var limits = (await client.AskVideos(target)).Limits!;
        return (client, limits, new Selection(Library.Scan(folder, takeout: false), target), Library.Scan(folder, takeout: false, videos: true, formats: limits.Formats));
    }

    private static string Names(IEnumerable<Photo> videos) => string.Join(" ", videos.Select(p => p.Relative).Order(StringComparer.OrdinalIgnoreCase));

    private static async Task CheckNewer(string root, string folder)
    {
        var album = new VideoAlbum { Unnamed = true, OldFormats = true };
        var (client, limits, photos, videos) = await Open(album, folder);
        using var open = client;
        Check(limits.FileTime && photos.Library.VideoFiles == 5 && photos.Library.Counts().Contains("not every album takes   5 (3GP, AVI, DV, VOB)", StringComparison.Ordinal),
            "the first report: " + photos.Library.Counts());
        Check(Names(videos.Photos) == "beach.avi party.AVI phone.3gp tape.dv walk.mov" && OtherFormats.For(photos, videos) is { Count: 1, Names: "VOB" },
            "what this album takes, got " + Names(videos.Photos));
        var choice = VideoChoice.Make(photos, videos, limits, longOnes: false);
        Check(Names(videos.Photos.Where(v => choice.Review.Get(v) != null)) == "beach.avi phone.3gp walk.mov" && choice is { Long: 1, NoLength: 1, NoLengthBytes: 4 },
            $"without the long ones, got {choice.Long}, {choice.NoLength}, {choice.NoLengthBytes}");
        choice = VideoChoice.Make(photos, videos, limits, longOnes: true);
        var store = new StateStore(Path.Combine(root, "newer-state"));
        Check(await client.PreviewVideos(choice.Review, "key", store) is { Ready: 5, Longer: true, Seconds: 719 }, "the preview says that it does not know every length");
        var sent = await client.SendVideos(choice.Review, "key", store, pollInterval: TimeSpan.Zero);
        Check(sent.Summary.Added == 5, $"all arrive, got {sent.Summary}");
        album.Arrived(folder, "walk.mov", "beach.avi", "party.AVI", "phone.3gp", "tape.dv");
        foreach (var said in album.Starts)
        {
            string name = said.GetProperty("name").GetString()!;
            Check(!said.TryGetProperty("taken", out _) && said.GetProperty("fileTime").GetDateTimeOffset().UtcDateTime == Changed
                && said.GetProperty("fileTime").GetString()!.Length == 25, "the last change with an offset: " + name);
            Check(said.TryGetProperty("seconds", out _) != name.EndsWith(".dv", StringComparison.Ordinal), "an unknown length is left out: " + name);
        }
    }

    // An album from before gets what it got before.
    private static async Task CheckEarlier(string root, string folder)
    {
        var album = new VideoAlbum { Unnamed = true };
        var (client, limits, photos, videos) = await Open(album, folder);
        using var open = client;
        Check(Names(videos.Photos) == "walk.mov" && OtherFormats.For(photos, videos) is { Count: 5, Names: "3GP, AVI, DV, VOB" }, "the others are only counted");
        var choice = VideoChoice.Make(photos, videos, limits, longOnes: true);
        var sent = await client.SendVideos(choice.Review, "key", new StateStore(Path.Combine(root, "earlier-state")), pollInterval: TimeSpan.Zero);
        Check(sent.Summary.Added == 1 && !album.Starts.Single().TryGetProperty("fileTime", out _), "one video, without the new field");
    }

    // The time of a file in a Takeout is the time of the export, so it is not sent. Labels and the trash work as for MP4.
    private static void CheckTakeout(string folder)
    {
        const string year = "Takeout/Google Photos/Photos from 2005/";
        string zips = Path.Combine(folder, "zips"), open = Path.Combine(folder, "open");
        Directory.CreateDirectory(zips);
        using (var zip = ZipFile.Open(Path.Combine(zips, "takeout-20260705T100000Z-001.zip"), ZipArchiveMode.Create))
            foreach (var (name, bytes) in new (string, byte[])[]
            {
                (year + "beach.avi", Avi(250)), (year + "beach.avi.json", """{"title":"beach.avi","photoTakenTime":{"timestamp":"1120557600"},"people":[{"name":"Sky"}]}"""u8.ToArray()),
                (year + "gone.mkv", "film"u8.ToArray()), (year + "gone.mkv.json", """{"title":"gone.mkv","trashed":true}"""u8.ToArray()), (year + "empty.wmv", [])
            })
            {
                Put(open, name, bytes);
                using var entry = zip.CreateEntry(name).Open();
                entry.Write(bytes);
            }
        foreach (string source in new[] { zips, open })
        {
            var library = Library.Scan(source, takeout: true, videos: true, formats: ["mov", "avi", "mkv", "wmv"]);
            var beach = library.Photos.Single(p => p.Extension == ".avi");
            Check(library.Photos.Count == 2 && library.EmptyVideos == 1 && library.OtherVideos.Count == 0 && !library.IncompleteTakeout, "found in " + Path.GetFileName(source));
            Check(beach is { Seconds: 10, Data.TakenAt: not null } && beach.Data.People.SequenceEqual(["Sky"]), "its details in " + Path.GetFileName(source));
            Check(library.Photos.Single(p => p.Extension == ".mkv").Data.Trashed == true, "the trash in " + Path.GetFileName(source));
            library.ReleaseArchives();
        }
    }
}
