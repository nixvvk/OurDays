using System.Text.RegularExpressions;

namespace OurDays.Import;

// The app that a video came from, so that a family can leave out, for example, everything from WhatsApp. It stays on this
// PC: the album never hears of it.
// WhatsApp names its files itself: "VID-20260101-WA0001.mp4" on a phone and "WhatsApp Video 2026-01-01 at …" on a computer.
// A file that somebody renamed says nothing. The Mac app has the same rule (Fixtures/VideoApps.json).
public static partial class VideoApp
{
    public const string Unknown = "";       // the videos of which nothing says where they came from

    [GeneratedRegex(@"^VID[-_][0-9]{8}[-_]WA[0-9]{4}|(^|[^\p{L}\p{N}])WhatsApp[^\p{L}\p{N}].*[0-9]{4}", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant)]
    private static partial Regex Own();

    public static string? Named(string file) => Own().IsMatch(file) ? "WhatsApp" : null;

    // One copy with the name of an app is enough.
    public static string Of(Photo video) =>
        new[] { video.Relative }.Concat(video.DuplicateRelatives ?? []).Select(p => Named(p[(p.LastIndexOfAny(['/', '\\']) + 1)..])).FirstOrDefault(a => a != null) ?? Unknown;
}

public sealed record VideoAppLine(string App, int Count);

// The preview without the apps that stay out. It needs no new question to the album.
public sealed record VideoAppChoice(VideoPreview Preview, VideoAppLine[] Lines, int LeftOut)
{
    public static VideoAppChoice Make(VideoPreview offered, IReadOnlySet<string> leftOut)
    {
        var byApp = offered.Items.ToLookup(VideoApp.Of);
        // No list when it would tell nothing: no app is known, and none of these videos stays out for its app.
        var lines = byApp.Any(a => a.Key != VideoApp.Unknown || leftOut.Contains(a.Key))
            ? byApp.OrderBy(a => a.Key == VideoApp.Unknown).ThenBy(a => a.Key, StringComparer.Ordinal).Select(a => new VideoAppLine(a.Key, a.Count())).ToArray() : [];
        var sent = offered.Items.Where(v => !leftOut.Contains(VideoApp.Of(v))).ToArray();
        return new(offered with { Ready = sent.Length, Seconds = sent.Sum(v => v.Seconds ?? 0), Bytes = sent.Sum(v => v.Bytes), Longer = sent.Any(v => v.Seconds == null), Items = sent },
            lines, offered.Items.Length - sent.Length);
    }

    // What is sent. Taken out of the choice itself, so that nothing slips past the preview.
    public static void Apply(Selection review, IReadOnlySet<string> leftOut)
    {
        foreach (var video in review.Library.Photos.Where(v => review.Get(v) != null && leftOut.Contains(VideoApp.Of(v))).ToArray()) review.Remove(video);
    }
}
