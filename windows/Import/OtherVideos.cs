namespace OurDays.Import;

// A video in a format that the album does not take. It is only counted: nothing opens or sends it.
public sealed record OtherVideo(string Name, long Bytes, Metadata Data)
{
    // Sent only to an album that names them.
    internal static bool Old(string name) => Path.GetExtension(name).ToLowerInvariant() is
        ".3g2" or ".3gp" or ".asf" or ".avi" or ".divx" or ".dv" or ".m2ts" or ".mkv" or ".mpeg" or ".mpg" or ".mts" or ".webm" or ".wmv";

    internal static bool Is(string name) => Old(name) || Path.GetExtension(name).ToLowerInvariant() is ".flv" or ".ogv" or ".vob";

    // The old formats among those of an album, as endings of a name.
    internal static HashSet<string> Taken(IEnumerable<string>? formats) =>
        new((formats ?? []).Select(f => "." + f.ToLowerInvariant()).Where(Old), StringComparer.OrdinalIgnoreCase);
}

// How many there are, and the names of their formats, for example "AVI, 3GP". One that is left out for another reason is
// not missing, and a copy with the same name and size counts once.
public sealed record OtherFormats(int Count, string Names)
{
    public static OtherFormats Of(IEnumerable<OtherVideo> videos, Func<Metadata, bool> leftOut)
    {
        var all = videos.ToLookup(v => leftOut(v.Data), v => (Name: v.Name.ToUpperInvariant(), v.Bytes));
        var found = all[false].Except(all[true]).ToArray();
        return new(found.Length, string.Join(", ", found.Select(v => Path.GetExtension(v.Name)[1..]).Distinct().Order(StringComparer.Ordinal)));
    }

    // By the choices for this import: the trash, the archive, Keep out, and the start date when Google gives a date.
    public static OtherFormats For(Selection photos, Library videos) => Of(videos.OtherVideos, data =>
        data.Trashed == true || (data.Archived == true && !photos.IncludeArchived)
        || data.People.Any(label => photos.Rules.TryGetValue(label, out var rule) && rule.KeepOut)
        || photos.TooEarly(data));
}
