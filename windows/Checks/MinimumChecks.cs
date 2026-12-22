using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using OurDays.Import;

// "At least two" included people for each photo, with invented files and simulated albums. The table that the Mac shares is
// checked in Program.cs; here are the choices, what is remembered, and what the album is told.
static class MinimumChecks
{
    private static void Check(bool success, string description)
    {
        if (!success) throw new Exception("at least two: " + description);
    }

    private static string Refused(Action action)
    {
        try { action(); }
        catch (ImportProblem problem) { return problem.Message; }
        throw new Exception("at least two: this should have been refused");
    }

    private static async Task<string> Refused(Func<Task> action)
    {
        try { await action(); }
        catch (ImportProblem problem) { return problem.Message; }
        throw new Exception("at least two: this should have been refused");
    }

    // Stands before a simulated album: says whether it can count people after recognition, and remembers how batches were opened.
    private sealed class Rule(HttpMessageHandler album) : DelegatingHandler(album)
    {
        public bool Supported = true;
        public readonly List<int?> Opened = [];

        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken stop)
        {
            string path = request.RequestUri!.AbsolutePath;
            if (path == "/api/import/batches")
            {
                var fields = JsonNode.Parse(await request.Content!.ReadAsStringAsync(stop))!.AsObject();
                Opened.Add(fields.TryGetPropertyValue("minimumMembers", out var minimum) ? minimum!.GetValue<int>() : null);
            }
            var answer = await base.SendAsync(request, stop);
            if (path != "/api/import/info") return answer;
            var info = JsonNode.Parse(await answer.Content.ReadAsStringAsync(stop))!.AsObject();
            foreach (string name in info.Select(p => p.Key).Where(k => k.Equals("minimumMembers", StringComparison.OrdinalIgnoreCase)).ToArray()) info.Remove(name);
            if (Supported) info["minimumMembers"] = true;
            answer.Content = new StringContent(info.ToJsonString(), Encoding.UTF8, "application/json");
            return answer;
        }
    }

    private static readonly Member Ivy = new("ivy", "Ivy", ["Ivy"], "person", "family"), Kit = new("kit", "Kit", ["Kit"], "person", "family"),
        Pip = new("pip", "Pip", ["Pip"], "pet", "pets");

    private static Destination Album(bool unnamed = false, bool minimum = false) => new(new Uri("https://two.home.test/"),
        new AlbumInfo(2, "Paper Coast", [Ivy, Kit, Pip], AlbumId: "alb-two", Generation: 1L, UnlabelledImport: unnamed, MinimumMembers: minimum),
        new Limits(true, true, true, 5_000_000, 100, ["JPEG", "PNG"]));

    private static void Put(string folder, string name, params string[] people)
    {
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, name), "two-" + name);
        File.WriteAllText(Path.Combine(folder, name + ".json"), JsonSerializer.Serialize(new { people = people.Select(p => new { name = p }) }));
    }

    private static string Names(IEnumerable<Photo> photos) => string.Join(" ", photos.Select(p => Path.GetFileNameWithoutExtension(p.Relative)).Order(StringComparer.Ordinal));
    private static string Chosen(Selection s) => Names(s.Library.Photos.Where(p => s.Get(p) != null));

    internal static async Task Run(string parent)
    {
        string root = Path.Combine(parent, "minimum-checks");
        CheckTakeout(Path.Combine(root, "takeout"));
        CheckFolder(Path.Combine(root, "folder"));
        CheckUnnamed(Path.Combine(root, "unnamed"));
        CheckMemory(Path.Combine(root, "memory"));
        await CheckSend(Path.Combine(root, "send"));
        await CheckResume(Path.Combine(root, "resume"));
        await CheckVideos(Path.Combine(root, "videos"));
    }

    private static void CheckTakeout(string folder)
    {
        Put(folder, "both.jpg", "Ivy", "Kit");
        Put(folder, "ivy.jpg", "Ivy");
        Put(folder, "kit.jpg", "Kit", "Stranger");
        Put(folder, "oak.jpg", "Ivy", "Kit", "Oak");
        Put(folder, "pet.jpg", "Ivy", "Pip");
        Put(folder, "stranger.jpg", "Stranger");
        Put(folder, "twice.jpg", "Ivy", "Ivy B");
        var s = new Selection(Library.Scan(folder, takeout: true), Album());
        s.Rules["Ivy"].Include = s.Rules["Ivy B"].Include = Ivy;
        s.Rules["Kit"].Include = Kit;
        s.Rules["Pip"].Include = Pip;
        s.Rules["Oak"].KeepOut = true;
        s.ApplyRules();
        Check(Chosen(s) == "both ivy kit pet twice" && s.SkippedFew == 0, "one person is enough at first, got " + Chosen(s));

        s.SetMinimum(2);
        s.ApplyRules();
        Check(Chosen(s) == "both pet", "two people, or a person and a pet, got " + Chosen(s));
        Check(Names(s.FewPhotos) == "ivy kit twice" && s.SkippedFew == 3 && s.SkippedAlone == 0, "two labels of one person are one person, got " + Names(s.FewPhotos));
        Check(s.Blocked == 1, "Keep out stays first");

        s.SetIncludePets(false);
        s.ApplyRules();
        Check(Chosen(s) == "both", "a pet does not count when pets are not included, got " + Chosen(s));
        s.SetIncludePets(true);

        s.Rules["Ivy"].WithOthers = true;
        s.ApplyRules();
        Check(Chosen(s) == "both pet" && Names(s.AlonePhotos) == "ivy twice" && Names(s.FewPhotos) == "kit", $"each photo is counted under one reason, got {Chosen(s)}, {Names(s.AlonePhotos)}, {Names(s.FewPhotos)}");
        s.Rules["Ivy"].WithOthers = false;

        s.SetMinimum(1);
        s.ApplyRules();
        Check(Chosen(s) == "both ivy kit pet twice" && s.SkippedFew == 0, "back to one person");
    }

    private static Library Folder(string folder, params string[] names)
    {
        Directory.CreateDirectory(folder);
        foreach (string name in names) File.WriteAllText(Path.Combine(folder, name), "two-" + name);
        return Library.Scan(folder, takeout: false);
    }

    private static void CheckFolder(string folder)
    {
        var library = Folder(folder, "a.jpg", "b.jpg", "c.jpg", "d.jpg");
        var s = new Selection(library, Album());
        var day = new DateOnly(2026, 7, 10);
        Check(s.AssignChecked(library.Photos[0], [Ivy], day) == SelectionOutcome.Ready && s.AssignChecked(library.Photos[1], [Ivy, Kit]) == SelectionOutcome.Ready, "tags at one person");

        s.SetMinimum(2);
        s.ReapplyWithOthersToChoices();
        Check(Chosen(s) == "b" && Names(s.FewPhotos) == "a", "a photo with one tag is set aside");
        Check(s.EvaluateManualMembers([Kit]) == SelectionOutcome.NoMatch && s.AssignChecked(library.Photos[2], [Kit]) == SelectionOutcome.NoMatch
            && Names(s.FewPhotos) == "a c", "a new single tag is remembered but not sent");
        Check(s.AssignChecked(library.Photos[2], [Kit, Pip]) == SelectionOutcome.Ready && Chosen(s) == "b c" && Names(s.FewPhotos) == "a", "a second tag sends it");
        s.AssignChecked(library.Photos[3], [Kit]);
        s.Remove(library.Photos[3]);
        Check(Names(s.FewPhotos) == "a", "a removed photo is forgotten");

        s.SetMinimum(1);
        s.ReapplyWithOthersToChoices();
        Check(Chosen(s) == "a b c" && s.DateHint(library.Photos[0]) == "2026-07-10T12:00:00", "the tags and the day come back, got " + Chosen(s));
    }

    private static void CheckUnnamed(string folder)
    {
        var library = Folder(folder, "a.jpg", "b.jpg", "c.jpg");
        var old = new Selection(library, Album(unnamed: true));
        old.SetIncludeUnlabelled(true);
        old.ReapplyWithOthersToChoices();
        old.Remove(library.Photos[2]);
        Check(Chosen(old) == "a b", "photos without names at one person");
        old.SetMinimum(2);
        old.ReapplyWithOthersToChoices();
        Check(!old.AllowsUnlabelled && old.Count == 0 && old.UnlabelledHeldBack == 2 && old.SkippedFew == 0, "an album that cannot count them gets none");
        old.SetMinimum(1);
        old.ReapplyWithOthersToChoices();
        Check(Chosen(old) == "a b" && old.UnlabelledHeldBack == 0, "they come back, except the one taken out, got " + Chosen(old));

        var modern = new Selection(library, Album(unnamed: true, minimum: true));
        modern.SetIncludeUnlabelled(true);
        modern.SetMinimum(2);
        modern.ReapplyWithOthersToChoices();
        Check(modern.AllowsUnlabelled && modern.UnlabelledSelectedCount == 3 && modern.UnlabelledHeldBack == 0, "a newer album counts them itself");
        modern.SetIncludeUnlabelled(false);
        modern.ReapplyWithOthersToChoices();
        Check(modern.Count == 0 && modern.UnlabelledHeldBack == 0, "none without the choice for them");
    }

    private static void CheckMemory(string folder)
    {
        var library = Folder(folder, "a.jpg", "b.jpg", "c.jpg");
        var album = Album(unnamed: true);
        var store = new StateStore(folder + "-state");
        string Version() => JsonDocument.Parse(File.ReadAllText(Directory.GetFiles(folder + "-state", "*.json").Single())).RootElement.EnumerateObject()
            .Single(p => p.Name.Equals("version", StringComparison.OrdinalIgnoreCase)).Value.GetRawText();
        var s = new Selection(library, album);
        s.Assign(library.Photos[0], [Ivy, Kit]);
        s.Assign(library.Photos[1], [Ivy]);
        s.AssignUnlabelled(library.Photos[2]);
        store.Save(s.ExportState());
        Check(Version() == "2", "nothing changes in the file without the rule");
        s.SetMinimum(2);
        s.ReapplyWithOthersToChoices();
        store.Save(s.ExportState());
        Check(Version() == "3", "an older app refuses a file with the rule, it would send too much");

        var back = new Selection(library, album);
        back.RestoreFrom(store.Load(album.Address, "alb-two", 1)!);
        Check(back.Minimum == 2 && Chosen(back) == "a" && Names(back.FewPhotos) == "b" && back.UnlabelledHeldBack == 1, "the rule and what it left out are remembered");
        back.SetMinimum(1);
        back.ReapplyWithOthersToChoices();
        Check(Chosen(back) == "a b c" && back.UnlabelledSelectedCount == 1, "and can still come back, got " + Chosen(back));
        store.Save(back.ExportState());
        Check(Version() == "2", "without the rule older apps can read the file again");
    }

    private static async Task CheckSend(string folder)
    {
        var library = Folder(folder, "a.jpg", "b.jpg", "c.jpg");
        var album = new BackgroundQueueSimulated { UnlabelledImport = true };
        var rule = new Rule(album);
        using var client = new AlbumClient(rule, retryDelay: TimeSpan.Zero);
        var target = await client.Connect("https://two.home.test/");
        Check(target.Info.MinimumMembers, "the album says that it can count");
        var s = new Selection(library, target);
        s.SetMinimum(2);
        s.Assign(library.Photos[0], [Ivy, Kit]);
        s.AssignChecked(library.Photos[1], [Ivy]);
        s.AssignUnlabelled(library.Photos[2]);

        rule.Supported = false;
        string problem = await Refused(() => client.SendWithState(s, "two-key", new StateStore(folder + "-old"), null, default));
        Check(problem.Contains("At least two", StringComparison.Ordinal) && album.TotalUploads == 0 && rule.Opened.Count == 0, "an album that lost the rule gets nothing, got " + problem);

        rule.Supported = true;
        var sent = await client.SendWithState(s, "two-key", new StateStore(folder + "-state"), null, default);
        Check(sent.Summary == new Summary(1, 0, 1, 0) && album.TotalUploads == 2 && rule.Opened.SequenceEqual([2]), $"two of three files, with the rule, got {sent.Summary}");

        var single = new BackgroundQueueSimulated();
        var plain = new Rule(single);
        using var other = new AlbumClient(plain, retryDelay: TimeSpan.Zero);
        var one = new Selection(library, await other.Connect("https://one.home.test/"));
        one.Assign(library.Photos[0], [Ivy]);
        await other.SendWithState(one, "two-key", new StateStore(folder + "-one"), null, default);
        Check(plain.Opened.SequenceEqual([(int?)null]), "no field at one person");
    }

    // The album keeps the rule of a batch from its start, so a photo without names must not go on in a batch with another rule.
    private static async Task CheckResume(string folder)
    {
        var library = Folder(folder, "a.jpg", "b.jpg");
        var album = new BackgroundQueueSimulated { UnlabelledImport = true };
        var rule = new Rule(album);
        var store = new StateStore(folder + "-state");
        using var client = new AlbumClient(rule, retryDelay: TimeSpan.Zero);
        var target = await client.Connect("https://two.home.test/");
        var s = new Selection(library, target);
        s.Assign(library.Photos[0], [Ivy, Kit]);
        s.AssignUnlabelled(library.Photos[1]);
        using (var stop = new CancellationTokenSource())
        {
            try
            {
                await client.SendWithState(s, "two-key", store, new SynchronousProgress<string>(_ => { if (album.TotalUploads > 0) stop.Cancel(); }), stop.Token);
                throw new Exception("at least two: the first send should have stopped");
            }
            catch (OperationCanceledException) { }
        }
        Check(album.FinishCalls == 0 && rule.Opened.SequenceEqual([(int?)null]), "stopped inside a batch without the rule");

        var again = new Selection(library, target);
        again.RestoreFrom(store.Load(target.Address, target.Info.AlbumId, target.Info.Generation)!);
        again.SetMinimum(2);
        again.ReapplyWithOthersToChoices();
        var sent = await client.SendWithState(again, "two-key", store, null, default);
        Check(rule.Opened.SequenceEqual([null, 2]), "the photo without names goes into a new batch with the rule");
        Check(sent.Summary.Added == 1 && sent.Summary.Waiting == 1 && album.RecognizePhotosSeen == 1, $"each photo once, got {sent.Summary}");
    }

    private static async Task CheckVideos(string folder)
    {
        Directory.CreateDirectory(folder);
        File.WriteAllBytes(Path.Combine(folder, "v.mov"), VideoChecks.Clip(7, 50_000));
        var album = new VideoAlbum();
        var rule = new Rule(album);
        var store = new StateStore(folder + "-state");
        using var client = new AlbumClient(rule, retryDelay: TimeSpan.Zero);

        async Task<Selection> Choose(int minimum)
        {
            var target = await client.Connect("https://video.test");
            var offer = await client.AskVideos(target);
            var s = new Selection(Library.Scan(folder, takeout: false, videos: true), AlbumClient.ForVideos(target, offer.Limits!));
            s.SetMinimum(minimum);
            if (s.AllowsUnlabelled) s.AssignUnlabelled(s.Library.Photos.Single());
            return s;
        }
        Task<VideoOutcome> Send(Selection s, CancellationToken stop = default) => client.SendVideos(s, "key", store, null, stop, TimeSpan.Zero);

        album.Unnamed = true;
        using (var stop = new CancellationTokenSource())
        {
            album.OnPiece = n => { if (n == 2) stop.Cancel(); };
            try { await Send(await Choose(1), stop.Token); throw new Exception("at least two: the video should have stopped"); }
            catch (OperationCanceledException) { }
            album.OnPiece = null;
        }
        Check(rule.Opened.SequenceEqual([(int?)null]), "a video without the rule");
        var two = await Choose(2);
        rule.Supported = false;
        Check((await Refused(() => Send(two))).Contains("At least two", StringComparison.Ordinal) && rule.Opened.Count == 1, "no video for an album that lost the rule");
        rule.Supported = true;
        var sent = await Send(two);
        Check(rule.Opened.SequenceEqual([null, 2]) && album.Cancelled == 1 && album.Files.Length == 1, "after a change of the rule the video starts again, once");
        Check(sent.Stopped == null && Directory.GetFiles(folder + "-state").Length == 0, "and nothing is left to remember");
    }
}
