using System.IO;
using System.Net.Http;
using OurDays.Import;

namespace OurDays.Desktop;

/// "Try the demo": the five steps with an invented family, for somebody who has no album yet. The window is the real one,
/// opened a second time with this object in it. Photos are drawn (DemoPictures.cs), the album is made up here, and the import
/// is only counted. The real import has no way out of that window: every request fails, and nothing is written.
internal sealed class Demo
{
    internal sealed record Scene(string Relative, string Day, Place Place, string InPicture, string? Labels = null,
        bool Archived = false, bool Trashed = false, bool Known = false);

    internal enum Place { Lake, Garden, Snow, Party, Beach, Town }

    // The sample family of the Mac app. The first four are in the album, the others are friends who are not.
    internal static readonly string[] Names = ["Mia", "Alex", "Sam", "Leo", "Jo", "Robin", "Pat", "Taylor"];
    internal const int InAlbum = 4;
    internal const string KeptOut = "Taylor";

    // One letter for each person: M A S L J R P T. Labels are what Google wrote, when that is not everybody in the picture.
    private static readonly Scene[] Scenes =
    [
        new("Winter/snow-01.jpg", "2026-01-17", Place.Snow, "MA"), new("Winter/snow-02.jpg", "2026-01-17", Place.Snow, "SL"),
        new("Winter/snow-03.jpg", "2026-01-17", Place.Snow, "MASL", Known: true), new("Winter/snow-04.jpg", "2026-01-18", Place.Snow, "LT"),
        new("Garden/garden-01.jpg", "2026-04-25", Place.Garden, "A"), new("Garden/garden-02.jpg", "2026-04-25", Place.Garden, "AS"),
        new("Garden/garden-03.jpg", "2026-04-25", Place.Garden, ""), new("Garden/garden-04.jpg", "2026-05-02", Place.Garden, "MJ"),
        new("Birthday/birthday-01.jpg", "2026-06-13", Place.Party, "M"), new("Birthday/birthday-02.jpg", "2026-06-13", Place.Party, "MLJ"),
        new("Birthday/birthday-03.jpg", "2026-06-13", Place.Party, "MT"), new("Birthday/birthday-04.jpg", "2026-06-13", Place.Party, "MASL"),
        new("Birthday/birthday-05.jpg", "2026-06-13", Place.Party, "RP"), new("Birthday/birthday-06.jpg", "2026-06-13", Place.Party, "SL", Labels: ""),
        new("Lake/lake-01.jpg", "2026-07-11", Place.Lake, "L"), new("Lake/lake-02.jpg", "2026-07-11", Place.Lake, "ML", Known: true),
        new("Lake/lake-03.jpg", "2026-07-11", Place.Lake, "ASL"), new("Lake/lake-04.jpg", "2026-07-12", Place.Lake, "", Trashed: true),
        new("Lake/lake-05.jpg", "2026-07-12", Place.Lake, "S"), new("Lake/lake-06.jpg", "2026-07-12", Place.Lake, "MAT"),
        new("Beach/beach-01.jpg", "2026-08-08", Place.Beach, "MASL"), new("Beach/beach-02.jpg", "2026-08-08", Place.Beach, "LP"),
        new("Beach/beach-03.jpg", "2026-08-08", Place.Beach, "M"), new("Beach/beach-04.jpg", "2026-08-09", Place.Beach, "AR", Archived: true),
        new("Town/town-01.jpg", "2026-10-03", Place.Town, "AS"), new("Town/town-02.jpg", "2026-10-03", Place.Town, "J"),
        new("Town/town-03.jpg", "2026-10-03", Place.Town, "ML", Labels: ""), new("Town/town-04.jpg", "2026-10-04", Place.Town, "SL")
    ];

    // The window needs a place for its settings. Nothing is ever written there, so this folder does not come to be.
    internal readonly string NoFolder = Path.Combine(Path.GetTempPath(), "ourdays-demo-" + Guid.NewGuid().ToString("N"));
    internal readonly NoNetwork Network = new();
    private readonly Dictionary<Photo, Scene> scenes = [];

    /// Stands where the network would be. A request is a fault in the demo, so it fails, and the window check counts it.
    internal sealed class NoNetwork : HttpMessageHandler
    {
        internal int Asked;
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken stop)
        {
            Interlocked.Increment(ref Asked);
            throw new HttpRequestException("The demo has no network.");
        }
    }

    /// Names in the order of Names, so that a picture and its labels always agree.
    internal static string[] People(string letters) => [.. Names.Where(name => letters.Contains(name[0]))];
    internal Scene SceneOf(Photo photo) => scenes[photo];

    /// The invented library: with labels, archive and trash like a Google export, or bare photos like a folder.
    internal Library Read(bool takeout)
    {
        scenes.Clear();
        foreach (var (scene, i) in Scenes.Select((scene, i) => (scene, i)))
        {
            if (!takeout && scene.Trashed) continue;
            var day = DateOnly.ParseExact(scene.Day, "yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture);
            var taken = new DateTimeOffset(day.ToDateTime(new TimeOnly(10 + i % 6, 5 * (i % 12))), TimeSpan.Zero);
            var data = takeout
                ? new Metadata(Match.Matched, People(scene.Labels ?? scene.InPicture), taken, null, scene.Trashed, scene.Archived)
                : new Metadata(Match.Folder, []);
            scenes.Add(new Photo(Path.Combine(NoFolder, scene.Relative), scene.Relative, 2_400_000 + i * 97_000L, taken.UtcDateTime, data,
                takeout ? null : day), scene);
        }
        return new Library(NoFolder, takeout, [.. scenes.Keys], 0);
    }

    /// The invented album, with the questions that an up-to-date home album asks. The address belongs to nobody (RFC 2606).
    internal static Destination Album => new(new Uri("https://album.example/"),
        new AlbumInfo(2, Strings.T("Demo album", "Демоальбом"),
            [.. Names.Take(InAlbum).Select(name => new Member("demo-" + name.ToLowerInvariant(), name, [name], "person", "family"))],
            RecordsSenders: true, AlbumId: "demo", Generation: 1, UnlabelledImport: true, FaceReader: true, MinimumMembers: true),
        new Limits(true, true, true, 100 * 1024 * 1024, 100, ["JPEG"]));

    /// Counts what an import would do. The result has the same form as a real one.
    internal async Task<ImportOutcome> Send(Selection review, IProgress<string> progress, CancellationToken stop)
    {
        var chosen = review.Library.Photos.Where(photo => review.Get(photo) != null).ToArray();
        try
        {
            for (int i = 0; i < chosen.Length; i++)
            {
                progress.Report(Strings.T($"Simulating · photo {i + 1:N0} of {chosen.Length:N0}", $"Моделюємо · фото {i + 1:N0} із {chosen.Length:N0}"));
                await Task.Delay(90, stop);
            }
        }
        catch (OperationCanceledException) when (stop.IsCancellationRequested)
        {
            throw new ImportProblem(Strings.T("Simulation stopped. Nothing was sent.", "Моделювання зупинено. Нічого не надіслано."));
        }
        int known = chosen.Count(photo => SceneOf(photo).Known);
        int waiting = chosen.Count(photo => review.Get(photo)!.Recognize);
        return new ImportOutcome(new SendOutcome(new Summary(chosen.Length - known - waiting, known, waiting, 0), ResumeReport.Empty, []), null);
    }
}
