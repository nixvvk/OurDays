using System.Net;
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
        Check(await real.Send(review, "test", null, default) == new Summary(1, 0, 0, 0), "real upload");
        Check(await real.Send(review, "test", null, default) == new Summary(0, 1, 0, 0), "repeat import");
    }
    Console.WriteLine("Both sources passed v2 import and replay.");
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
    void Write(string name, string contents = "image") => File.WriteAllText(Path.Combine(root.FullName, name), contents);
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
    if (!OperatingSystem.IsWindows()) Directory.CreateSymbolicLink(Path.Combine(root.FullName, "loop"), root.FullName);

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

    Write("a.jpg.json", "{}");
    await Refused(() => client.Send(review, "salt", null, default), "stale preview");
    Check(handler.Writes == 0, "changed selection contacted server");
    Write("a.jpg.json", valid);
    handler.Redirect = true;
    await Refused(() => client.Connect("https://album.test"), "redirect");
    handler.Redirect = false;
    using var cancel = new CancellationTokenSource();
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
    Console.WriteLine("Separate control and file deadlines, upload timeout and retry passed.");
    Console.WriteLine("Local scan, Takeout time zones, privacy, stale review, batching, stop and resume passed.");
}
finally { root.Delete(true); }

sealed class Simulated : HttpMessageHandler
{
    public int Writes, Uploads, Batches, Polls;
    public Action? AfterFirst;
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
                return Reply(new AlbumInfo(2, "Demo", [new Member("ivy", "Ivy", [], "person")]));
            case "/api/uploads/status": return Reply(new Limits(true, true, true, 500, 2, ["JPEG", "PNG"]));
            case "/api/import/known": return Reply(new { known = Array.Empty<string>() });
            case "/api/import/batches":
                ids.Clear();
                return Reply(new { id = (++Batches).ToString("x32") }, 201);
        }
        if (path.EndsWith("/files"))
        {
            if (Uploads == 0) await Task.Delay(FirstFileDelay, stop);
            var headers = req.Content!.Headers;
            var id = headers.GetValues("X-Upload-Id").Single();
            if (body != "image" || ids.Contains(id) || ids.Count >= 2 ||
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
