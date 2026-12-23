using System.Text.Json;
using OurDays.Import;

// Videos by the app that they came from: the names, the lines of the preview, and what is sent.
static class VideoAppChecks
{
    private static void Check(bool success, string description)
    {
        if (!success) throw new Exception("videos by app: " + description);
    }

    internal static async Task Run(string folder)
    {
        CheckNames();
        CheckCopies(folder + "-takeout");
        await CheckChoice(folder);
    }

    // The same table as the Mac app.
    private static void CheckNames()
    {
        var start = new DirectoryInfo(AppContext.BaseDirectory);
        while (start != null && !File.Exists(Path.Combine(start.FullName, "Fixtures", "VideoApps.json"))) start = start.Parent;
        Check(start != null, "Fixtures/VideoApps.json is missing");
        using var table = JsonDocument.Parse(File.ReadAllText(Path.Combine(start!.FullName, "Fixtures", "VideoApps.json")));
        var names = table.RootElement.GetProperty("names").EnumerateArray().ToArray();
        Check(names.Length > 10, "the table is short");
        foreach (var item in names)
            Check(VideoApp.Named(item.GetProperty("name").GetString()!) == item.GetProperty("app").GetString(), item.GetProperty("name").GetString()!);
    }

    // Google keeps one film in two folders, once with the name that WhatsApp gave it: one video, and it is from WhatsApp.
    private static void CheckCopies(string folder)
    {
        Directory.CreateDirectory(folder);
        foreach (string name in new[] { "a-copy.mov", "VID-20260101-WA0003.mov" })
        {
            File.WriteAllBytes(Path.Combine(folder, name), VideoChecks.Clip(4, 20_000));
            File.WriteAllText(Path.Combine(folder, name + ".json"), "{}");
        }
        var found = Library.Scan(folder, takeout: true, videos: true).Photos;
        Check(found.Count == 1 && VideoApp.Of(found[0]) == "WhatsApp", $"a copy with the name of an app, got {found.Count}");
    }

    private static async Task CheckChoice(string folder)
    {
        Directory.CreateDirectory(folder);
        void Video(string name, int seed) => File.WriteAllBytes(Path.Combine(folder, name), VideoChecks.Clip(seed, 20_000));
        Video("own.mov", 1);
        Video("VID-20260101-WA0001.mov", 2);
        Video("VID-20260101-WA0002.mov", 3);
        var (album, photoAlbum) = VideoChoiceChecks.Albums(background: false);
        using var client = new AlbumClient(new VideoChoiceChecks.Both(album, photoAlbum), retryDelay: TimeSpan.Zero);
        var store = new StateStore(folder + "-state");
        var target = await client.Connect("https://both.test/");
        var limits = (await client.AskVideos(target)).Limits!;
        var photos = new Selection(Library.Scan(folder, takeout: false), target);
        var library = Library.Scan(folder, takeout: false, videos: true);
        Selection Review() => VideoChoice.Make(photos, library, limits, false).Review;

        var offered = await client.PreviewVideos(Review(), "key", store);
        static string Lines(VideoAppChoice c) => string.Join(", ", c.Lines.Select(l => $"{l.App} {l.Count}"));
        var all = VideoAppChoice.Make(offered, new HashSet<string>());
        Check(all is { LeftOut: 0, Preview.Ready: 3 } && Lines(all) == "WhatsApp 2,  1", $"the lines, got {Lines(all)}");
        var chosen = new HashSet<string> { "WhatsApp" };
        var some = VideoAppChoice.Make(offered, chosen);
        Check(some is { LeftOut: 2, Preview.Ready: 1 } && some.Preview.Bytes == offered.Items.Single(v => v.Relative == "own.mov").Bytes && Lines(some) == Lines(all), "one tick less");

        // An album without a known app has no list, except when it would hide why nothing is left.
        var plain = offered with { Items = [.. offered.Items.Where(v => VideoApp.Of(v) == VideoApp.Unknown)] };
        Check(VideoAppChoice.Make(plain, new HashSet<string>()).Lines.Length == 0, "no list without a known app");
        Check(VideoAppChoice.Make(plain, new HashSet<string> { VideoApp.Unknown }) is { Lines.Length: 1, Preview.Ready: 0 }, "the line that brings them back");

        // Remembered for this album, also after the photos were saved in between.
        store.Save(photos.ExportState() with { LeftOutApps = [.. chosen] });
        store.Save(photos.ExportState(store.Load(target.Address, target.Info.AlbumId, target.Info.Generation)));
        Check(store.Load(target.Address, target.Info.AlbumId, target.Info.Generation)?.LeftOutApps is ["WhatsApp"], "remembered");

        var send = Review();
        VideoAppChoice.Apply(send, chosen);
        var sent = await new ImportRun(null, send, "key", store).Send(client, null, null, null, default, pollInterval: TimeSpan.Zero);
        Check(sent.Videos?.Summary.Added == 1 && album.Files.Length == 1, $"only the other video is sent, got {sent.Videos?.Summary}");
        // A later import with another choice sends the rest.
        var later = await client.PreviewVideos(Review(), "key", store);
        Check(later is { Ready: 2, Known: 1 }, $"nothing is remembered as handled, got {later}");
    }
}
