using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using OurDays.Import;

// "What to import": which videos go with the rules of the photos, what the preview says, and photos and videos in one import.
static class VideoChoiceChecks
{
    private static void Check(bool success, string description)
    {
        if (!success) throw new Exception("what to import: " + description);
    }

    // One album from the two simulated ones: videos go to the first, everything else to the second.
    internal sealed class Both(VideoAlbum videos, BackgroundQueueSimulated photos) : HttpMessageHandler
    {
        private readonly HttpMessageInvoker video = new(videos), photo = new(photos);
        private readonly HashSet<string> videoRuns = [];
        public readonly List<string> Order = [];

        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken stop)
        {
            string path = request.RequestUri!.AbsolutePath;
            byte[] body = request.Content == null ? [] : await request.Content.ReadAsByteArrayAsync(stop);
            string text = path.EndsWith("/files", StringComparison.Ordinal) || path.EndsWith("/bytes", StringComparison.Ordinal) ? "" : Encoding.UTF8.GetString(body);
            bool mine = path.Contains("/f000", StringComparison.Ordinal) || (path == "/api/import/batches" && text.Contains("\"media\"", StringComparison.Ordinal));
            if (path.EndsWith("/queue", StringComparison.Ordinal) && mine) videoRuns.Add(JsonDocument.Parse(text).RootElement.GetProperty("run").GetString()!);
            if (path == "/api/import/runs/status") mine = videoRuns.Contains(JsonDocument.Parse(text).RootElement.GetProperty("run").GetString()!);
            string what = path switch
            {
                "/api/import/batches" => "open", "/api/import/runs/status" => "status",
                _ when path.EndsWith("/queue", StringComparison.Ordinal) => "queue",
                _ => ""
            };
            if (what != "") Order.Add((mine ? "video " : "photo ") + what);
            var answer = await (mine ? video : photo).SendAsync(request, stop);
            if (path == "/api/import/info")
            {
                var info = JsonNode.Parse(await answer.Content.ReadAsStringAsync(stop))!.AsObject();
                using var second = new HttpRequestMessage(HttpMethod.Get, request.RequestUri);
                var about = JsonNode.Parse(await (await video.SendAsync(second, stop)).Content.ReadAsStringAsync(stop))!.AsObject();
                foreach (string name in new[] { "video", "videoUnavailable" })
                    if (about[name] is { } value) info[name] = value.DeepClone();
                answer.Content = new StringContent(info.ToJsonString(), Encoding.UTF8, "application/json");
            }
            if (path == "/api/import/known")
            {
                // Both albums keep their own list. The ids of photos and videos never meet.
                using var second = new HttpRequestMessage(HttpMethod.Post, request.RequestUri) { Content = new ByteArrayContent(body) };
                var had = JsonNode.Parse(await answer.Content.ReadAsStringAsync(stop))!.AsObject();
                var also = JsonNode.Parse(await (await video.SendAsync(second, stop)).Content.ReadAsStringAsync(stop))!.AsObject();
                had["known"] = new JsonArray([.. had["known"]!.AsArray().Concat(also["known"]!.AsArray()).Select(n => n!.DeepClone())]);
                had["refused"] = also["refused"]!.DeepClone();
                answer.Content = new StringContent(had.ToJsonString(), Encoding.UTF8, "application/json");
            }
            return answer;
        }
    }

    internal static async Task Run(string parent)
    {
        string root = Path.Combine(parent, "video-choice");
        CheckScan(Path.Combine(root, "scan"));
        await CheckRules(Path.Combine(root, "rules"));
        await CheckKeepOut(Path.Combine(root, "rules"));
        CheckRemembered(Path.Combine(root, "remembered"));
        await CheckPreview(Path.Combine(root, "preview"));
        await CheckOrder(Path.Combine(root, "order"), background: true);
        await CheckOrder(Path.Combine(root, "order-old"), background: false);
        await CheckGoOn(Path.Combine(root, "go-on"));
        await CheckPort(Path.Combine(root, "port"));
        await VideoAppChecks.Run(Path.Combine(root, "apps"));
    }

    private static void Video(string folder, string name, double seconds = 4.5, string? day = null, params string[] people)
    {
        Directory.CreateDirectory(folder);
        File.WriteAllBytes(Path.Combine(folder, name), VideoChecks.Clip(name.GetHashCode(StringComparison.Ordinal), 20_000, seconds, day));
        if (people.Length > 0) File.WriteAllText(Path.Combine(folder, name + ".json"), JsonSerializer.Serialize(new { people = people.Select(p => new { name = p }) }));
    }

    private static string Chosen(Selection s) => string.Join(" ", s.Library.Photos.Where(p => s.Get(p) != null).Select(p => Path.GetFileNameWithoutExtension(p.Relative)).Order(StringComparer.Ordinal));

    private static void CheckScan(string folder)
    {
        Video(folder, "only.mov");
        var found = Library.Scan(folder, takeout: false);
        Check(found.Photos.Count == 0 && found.VideoFiles == 1 && found.Counts().Contains("Video files (you can choose them after connecting)   1", StringComparison.Ordinal), "a folder with videos only is not empty");
        Check(Library.Scan(folder, takeout: false, videos: true) is { VideoFiles: 0 } videos && videos.Photos.Single().Seconds == 4.5, "the length of a video");
    }

    private static void CheckRemembered(string folder)
    {
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "p.jpg"), "photo");
        var album = new Destination(new Uri("https://remembered.test/"), new AlbumInfo(2, "Paper Coast", [], AlbumId: "alb-remembered", Generation: 1), PhotoLimits);
        var store = new StateStore(folder + "-state");
        SavedAlbumState? Saved() => store.Load(album.Address, "alb-remembered", 1);
        var photos = new Selection(Library.Scan(folder, takeout: false), album);
        Check(MediaChoice.For(Saved()) == MediaChoice.Both, "a new import starts with photos and videos");
        store.Save(photos.ExportState());
        Check(Saved() is { Media: null } old && MediaChoice.For(old) == MediaChoice.Photos, "an import from before the choice stays with photos");
        foreach (string media in new[] { MediaChoice.Videos, MediaChoice.Both, MediaChoice.Photos })
        {
            store.Save(photos.ExportState(Saved()) with { Media = media });
            store.Save(photos.ExportState(Saved()));        // as the sending of photos saves it
            Check(MediaChoice.For(Saved()) == media, "remembered: " + media);
        }
        Check(MediaChoice.For(photos.ExportState() with { Media = "sounds" }) == MediaChoice.Photos, "an unknown word is no choice for videos");
    }

    private static readonly Limits PhotoLimits = new(true, true, true, 5_000_000, 100, ["JPEG", "PNG"]);
    private static readonly VideoLimits Movies = new(1, 1_000_000, 20, 7000, 1_000_000_000, ["mov", "mp4"]);

    // The album hears whom to rule out before it adds a video by itself, also somebody who is only in photos.
    private static async Task CheckKeepOut(string folder)
    {
        string export = folder + "-keep-out";
        Video(export, "plain.mov");
        File.WriteAllText(Path.Combine(export, "p.jpg"), "photo");
        File.WriteAllText(Path.Combine(export, "p.jpg.json"), """{"people":[{"name":"Lia"},{"name":"Oak"}]}""");
        var album = new VideoAlbum { Unnamed = true, KeepOut = true };
        using var client = new AlbumClient(album, retryDelay: TimeSpan.Zero);
        var target = await client.Connect("https://choice.test/");
        var limits = (await client.AskVideos(target)).Limits!;
        var videos = Library.Scan(export, takeout: true, videos: true);
        var photos = new Selection(Library.Scan(export, takeout: true), target);
        var store = new StateStore(folder + "-keep-out-state");
        KeptOut? Kept() => VideoChoice.Make(photos, videos, limits, longOnes: false).Review.KeptOut;
        Check(limits.KeepOut && Kept() == null, "nobody was asked");
        photos.Rules["Lia"].Include = target.Info.Members[0];
        Check(Kept() is { Members: [], Others: false }, "nobody is kept out");
        photos.Rules["Lia"].Include = null;
        photos.Rules["Lia"].KeepOut = true;
        Check(Kept() is { Members: ["lia"], Others: true }, "the name of a member can also be somebody else");
        (photos.Rules["Lia"].KeepOut, photos.Rules["Lia"].Include) = (false, target.Info.Members[0]);

        // A video that is on its way starts again after a change: the album knows only the old list for it.
        async Task<VideoOutcome> Send() => await client.SendVideos(VideoChoice.Make(photos, videos, limits, longOnes: false).Review, "key", store, pollInterval: TimeSpan.Zero);
        album.Refuse = ("space", "Full", 1);
        Check((await Send()).Stopped != null && album.Batches == 1 && album.Opened[0].GetProperty("keepOut").GetArrayLength() == 0
            && !album.Opened[0].TryGetProperty("keepOutOthers", out _), "an empty list is sent");
        photos.Rules["Oak"].KeepOut = true;
        var sent = await Send();
        Check(album.Batches == 2 && album.Cancelled == 1 && album.Opened[1].GetProperty("keepOut").GetArrayLength() == 0
            && album.Opened[1].GetProperty("keepOutOthers").GetBoolean(), "somebody the album does not know, only on a photo");
        Check(sent.Summary.Failed == 0 && album.Files.Length == 1, "the video arrives once");

        // A newly labelled clip loses approval even though its bytes have not changed.
        Video(export, "new.mov");
        var approved = VideoChoice.Make(photos, Library.Scan(export, takeout: true, videos: true), limits, longOnes: false).Review;
        File.WriteAllText(Path.Combine(export, "new.mov.json"), """{"people":[{"name":"Oak"}]}""");
        var after = await client.SendVideos(approved, "key", store, pollInterval: TimeSpan.Zero);
        Check(after.Skipped is [{ Relative: "new.mov", Reason: SkipReason.Changed }] && album.Files.Length == 1,
            "a new Keep out label leaves that clip out before upload");
    }

    private static async Task CheckRules(string folder)
    {
        string export = folder + "-takeout";
        Video(export, "plain.mov");
        Video(export, "ivy.mov", people: "Ivy");
        Video(export, "oak.mov", people: ["Ivy", "Oak"]);
        Video(export, "stranger.mov", people: "Stranger");
        Video(export, "long.mov", 601);
        Video(export, "tenminutes.mov", 600);
        File.WriteAllText(Path.Combine(export, "p.jpg"), "photo");
        File.WriteAllText(Path.Combine(export, "p.jpg.json"), """{"people":[{"name":"Ivy"}]}""");
        var album = new Destination(new Uri("https://choice.test/"), new AlbumInfo(2, "Paper Coast", [new Member("ivy", "Ivy", ["Ivy"], "person", "family")],
            AlbumId: "alb-choice", Generation: 1, UnlabelledImport: true), PhotoLimits);
        var videos = Library.Scan(export, takeout: true, videos: true);
        var photos = new Selection(Library.Scan(export, takeout: true), album);
        Check(!photos.Rules.ContainsKey("Oak"), "the photos alone do not know this label");
        photos.Rules["Ivy"].Include = album.Info.Members[0];
        photos.ApplyRules();
        photos = photos.WithVideos(videos);
        Check(photos.Rules.ContainsKey("Oak") && photos.Rules["Ivy"].Include?.Id == "ivy" && photos.Count == 1, "labels of videos join the list, and the choices stay");
        photos.Rules["Oak"].KeepOut = true;

        var choice = VideoChoice.Make(photos, videos, Movies, longOnes: false);
        Check(Chosen(choice.Review) == "ivy plain tenminutes" && choice.Long == 1, "rules, Keep out and ten minutes, got " + Chosen(choice.Review));
        Check(choice.Review.Get(videos.Photos.Single(v => v.Relative == "ivy.mov")) is { Recognize: false, Members: ["ivy"] }
            && choice.Review.Get(videos.Photos.Single(v => v.Relative == "plain.mov")) is { Recognize: true }, "a label gives the name, without one the album checks");
        Check(choice.Review.Blocked == 1 && photos.Count == 1, "the photos are not touched");
        Check(Chosen(VideoChoice.Make(photos, videos, Movies, longOnes: true).Review) == "ivy long plain tenminutes", "long ones when chosen");
        Check(photos.WithUpdatedAlbum(album).Rules.ContainsKey("Oak"), "the labels stay after a new member");

        // No video is left out in silence, and none is called long when its length is not known.
        File.WriteAllText(Path.Combine(export, "broken.mov"), "no film");
        Video(export, "unclear.mov");
        File.WriteAllText(Path.Combine(export, "unclear.mov.json"), "no details");
        File.WriteAllBytes(Path.Combine(export, "empty.mov"), []);
        var more = Library.Scan(export, takeout: true, videos: true);
        choice = VideoChoice.Make(photos, more, Movies, longOnes: false);
        Check(choice is { Long: 1, NoLength: 1 } && choice.Review.UnclearDetails == 1 && more.EmptyVideos == 1 && Chosen(choice.Review) == "ivy plain tenminutes",
            $"each reason is counted, got {choice.Long}, {choice.NoLength}, {choice.Review.UnclearDetails}, {more.EmptyVideos}: {Chosen(choice.Review)}");
        choice = VideoChoice.Make(photos, more, Movies, longOnes: true);
        Check(choice is { Long: 0, NoLength: 0 } && Chosen(choice.Review) == "broken ivy long plain tenminutes", "with the long ones it is sent, and the album looks at it");

        // Of the other formats, only those that nothing else leaves out.
        void Old(string name, string details)
        {
            File.WriteAllText(Path.Combine(export, name), "old film " + name);
            File.WriteAllText(Path.Combine(export, name + ".json"), details);
        }
        Old("kept.avi", """{"people":[{"name":"Oak"}]}""");
        Old("archive.mpg", """{"archived":true}""");
        Old("early.wmv", """{"photoTakenTime":{"timestamp":"1136203200"}}""");
        Old("ivy.3gp", """{"people":[{"name":"Ivy"}]}""");
        more = Library.Scan(export, takeout: true, videos: true);
        string Others() => OtherFormats.For(photos, more) is var other ? $"{other.Count} {other.Names}" : "";
        Check(Others() == "2 3GP, WMV", "Keep out and the archive, got " + Others());
        photos.SetIncludeArchived(true);
        photos.SetStartDate(new DateOnly(2010, 1, 1));
        Check(Others() == "2 3GP, MPG", "the archive is included and one is too early, got " + Others());
        photos.SetIncludeArchived(false);
        photos.SetStartDate(null);

        photos.SetMinimum(2);
        Check(!VideoChoice.Allowed(photos), "an album that cannot count people gets no videos with at least two");
        photos.SetMinimum(1);

        string plain = folder + "-folder";
        Video(plain, "old.mov", day: "2026-01-05T10:00:00+0200");
        Video(plain, "new.mov", day: "2026-07-05T10:00:00+0200");
        Video(plain, "undated.mov");
        var clips = Library.Scan(plain, takeout: false, videos: true);
        var hand = new Selection(Library.Scan(plain, takeout: false), album);
        Check(Chosen(VideoChoice.Make(hand, clips, Movies, false).Review) == "new old undated", "all videos of a folder");
        hand.SetStartDate(new DateOnly(2026, 6, 1));
        var since = VideoChoice.Make(hand, clips, Movies, false).Review;
        Check(Chosen(since) == "new" && since.BeforeStartDate == 2, "since a date, got " + Chosen(since));
        await Task.CompletedTask;
    }

    private sealed record Setup(string Folder, VideoAlbum Videos, BackgroundQueueSimulated Photos, Both Album, StateStore Store)
    {
        public AlbumClient Client() => new(Album, retryDelay: TimeSpan.Zero);

        public async Task<(Selection Photos, Selection Videos)> Choose(AlbumClient client)
        {
            var target = await client.Connect("https://both.test/");
            var offer = await client.AskVideos(target);
            var photos = new Selection(Library.Scan(Folder, takeout: false), target);
            foreach (var photo in photos.Library.Photos) photos.Assign(photo, [target.Info.Members[0]]);
            return (photos, VideoChoice.Make(photos, Library.Scan(Folder, takeout: false, videos: true), offer.Limits!, false).Review);
        }
    }

    private static Setup Start(string folder, bool background)
    {
        Video(folder, "a.mov");
        Video(folder, "b.mov");
        File.WriteAllText(Path.Combine(folder, "p.jpg"), "one");
        File.WriteAllText(Path.Combine(folder, "q.jpg"), "two");
        var (videos, photos) = Albums(background);
        return new(folder, videos, photos, new Both(videos, photos), new StateStore(folder + "-state"));
    }

    internal static (VideoAlbum Videos, BackgroundQueueSimulated Photos) Albums(bool background) =>
        (new() { Background = background, Unnamed = true }, new() { BackgroundImport = background, ProcessingProgress = background, UnlabelledImport = true });

    // The same over a real connection, as the check of the window uses it.
    private static async Task CheckPort(string folder)
    {
        var setup = Start(folder, background: true);
        using var server = new Loopback(setup.Album);
        using var client = new AlbumClient(retryDelay: TimeSpan.Zero);
        var target = await client.Connect(server.Url);
        var offer = await client.AskVideos(target);
        var photos = new Selection(Library.Scan(folder, takeout: false), target);
        photos.Assign(photos.Library.Photos[0], [target.Info.Members[0]]);
        var videos = VideoChoice.Make(photos, Library.Scan(folder, takeout: false, videos: true), offer.Limits!, false).Review;
        var sent = await new ImportRun(photos, videos, "key", setup.Store).Send(client, null, null, null, default, pollInterval: TimeSpan.Zero);
        Check(sent.Photos?.Summary.Added == 1 && sent.Videos?.Summary.Added == 2, $"over a port, got {sent.Photos?.Summary} and {sent.Videos?.Summary}");
    }

    private static async Task CheckPreview(string folder)
    {
        var setup = Start(folder, background: false);
        using var client = setup.Client();
        var (_, videos) = await setup.Choose(client);
        var first = await client.PreviewVideos(videos, "key", setup.Store);
        Check(first is { Ready: 2, Seconds: 9, Known: 0, Refused: 0 } && first.Bytes == videos.Library.Photos.Sum(v => v.Bytes), $"all are new, got {first}");
        Check(setup.Videos.Batches == 0 && setup.Album.Order.Count == 0, "a preview sends nothing");
        await new ImportRun(null, videos, "key", setup.Store).Send(client, null, null, null, default, pollInterval: TimeSpan.Zero);
        Check(setup.Photos.TotalUploads == 0, "videos only sends no photo");
        Check(await client.PreviewVideos(videos, "key", setup.Store) is { Ready: 0, Known: 2, Bytes: 0 }, "the album had them");
    }

    private static async Task CheckOrder(string folder, bool background)
    {
        var setup = Start(folder, background);
        using var client = setup.Client();
        var (photos, videos) = await setup.Choose(client);
        var end = new List<BackgroundRunProgress>();
        bool early = false;
        var progress = new SynchronousProgress<BackgroundRunProgress>(p => { end.Add(p); early |= setup.Videos.Files.Length < 2; });
        var sent = await new ImportRun(photos, videos, "key", setup.Store).Send(client, null, null, progress, default, pollInterval: TimeSpan.Zero);
        Check(sent.Photos?.Summary.Added == 2 && sent.Videos?.Summary.Added == 2 && setup.Photos.TotalUploads == 2, $"both arrive, got {sent.Photos?.Summary} and {sent.Videos?.Summary}");
        int video = setup.Album.Order.IndexOf("video open");
        Check(setup.Album.Order.IndexOf("photo open") == 0 && setup.Album.Order.LastIndexOf("photo open") < video, "photos go first");
        Check(!early, "\"Safe to close\" comes only when everything has arrived");
        if (background) Check(end.Count > 0 && setup.Album.Order.LastIndexOf("photo status") > setup.Album.Order.LastIndexOf("video queue"), "the videos do not wait for the work on the photos: " + string.Join(", ", setup.Album.Order));
        var saved = setup.Store.Load(photos.Album.Address, photos.Album.Info.AlbumId, photos.Album.Info.Generation);
        Check(saved is { HasUnfinishedWork: false } && saved.Receipts.Count == 2, "nothing is left to do");
    }

    // Stopped inside the second part: the next try sends no photo again and still reports them.
    private static async Task CheckGoOn(string folder)
    {
        var setup = Start(folder, background: true);
        using var client = setup.Client();
        var (photos, videos) = await setup.Choose(client);
        var run = new ImportRun(photos, videos, "key", setup.Store);
        using var stop = new CancellationTokenSource();
        setup.Videos.OnPiece = n => { if (n == 2) stop.Cancel(); };
        try { await run.Send(client, null, null, null, stop.Token, pollInterval: TimeSpan.Zero); throw new Exception("what to import: this should have stopped"); }
        catch (OperationCanceledException) { }
        setup.Videos.OnPiece = null;
        Check(setup.Photos.TotalUploads == 2 && setup.Videos.Files.Length == 0, "stopped in the first video");
        var sent = await run.Send(client, null, null, null, default, pollInterval: TimeSpan.Zero);
        Check(setup.Photos.TotalUploads == 2 && setup.Photos.QueueCalls == 1 && sent.Photos?.Summary.Added == 2 && sent.Videos?.Summary.Added == 2, $"goes on with the videos, got {sent.Photos?.Summary} and {sent.Videos?.Summary}");
    }
}
