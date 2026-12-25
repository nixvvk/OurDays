using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace OurDays.Import;

public enum Match { Folder, Matched, Missing, Ambiguous, Invalid }

public sealed record Metadata(
    Match Status,
    string[] People,
    DateTimeOffset? TakenAt = null,
    string? Location = null,
    bool? Trashed = null,
    bool? Archived = null,
    bool? Favorited = null,
    bool GuessedDate = false)
{
    public static Metadata Empty(Match status) => new(status, []);
}

internal readonly record struct TakeoutSourceItem(string Name, long Length, Func<Stream> OpenRead);

// Match within one logical directory only. A shortened name may belong to more than one photo.
internal sealed class Takeout
{
    private sealed record Entry(string Name, string? Title, Metadata Data);
    private readonly Dictionary<string, List<Entry>> byName = new(StringComparer.OrdinalIgnoreCase);
    private readonly Dictionary<string, List<Entry>> byTitle = new(StringComparer.OrdinalIgnoreCase);
    private readonly Dictionary<string, int> owners = new(StringComparer.OrdinalIgnoreCase);
    private readonly bool incompleteArchive;

    internal Takeout(IEnumerable<FileInfo> files, CancellationToken stop, Func<string, bool>? video = null)
        : this(files.Select(f => new TakeoutSourceItem(f.Name, f.Length, f.OpenRead)), stop, incompleteArchive: false, video) { }

    // Among videos a photo can own a shortened name too. Such a file then belongs to neither.
    internal Takeout(IEnumerable<TakeoutSourceItem> items, CancellationToken stop, bool incompleteArchive = false, Func<string, bool>? video = null)
    {
        this.incompleteArchive = incompleteArchive;
        foreach (var item in items)
        {
            stop.ThrowIfCancellationRequested();
            string normalizedName = item.Name.Normalize(NormalizationForm.FormC);
            if (Library.IsPhotoName(normalizedName) || video?.Invoke(normalizedName) == true)
            {
                foreach (var (key, rank) in Variants(normalizedName))
                    if (rank < 10) owners[key] = owners.GetValueOrDefault(key) + 1;
            }
            else if (Path.GetExtension(normalizedName).Equals(".json", StringComparison.OrdinalIgnoreCase))
            {
                var entry = Parse(normalizedName, item.Length, item.OpenRead);
                Add(byName, entry.Name, entry);
                if (entry.Title is { Length: > 0 } title) Add(byTitle, title.Normalize(NormalizationForm.FormC), entry);
            }
        }
    }

    private static void Add(Dictionary<string, List<Entry>> index, string key, Entry entry)
    {
        if (!index.TryGetValue(key, out var group)) index[key] = group = [];
        group.Add(entry);
    }

    internal Metadata Find(string name)
    {
        string normalized = name.Normalize(NormalizationForm.FormC);
        var ranks = new Dictionary<Entry, int>();
        void Consider(List<Entry>? entries, int rank)
        {
            if (entries == null) return;
            foreach (var item in entries)
            {
                int score = rank - (string.Equals(item.Title?.Normalize(NormalizationForm.FormC), normalized, StringComparison.OrdinalIgnoreCase) ? 1 : 0);
                ranks[item] = Math.Min(score, ranks.GetValueOrDefault(item, int.MaxValue));
            }
        }
        foreach (var (key, rank) in Variants(normalized)) Consider(byName.GetValueOrDefault(key), rank);
        Consider(byTitle.GetValueOrDefault(normalized), 5);
        if (ranks.Count == 0) return Metadata.Empty(Match.Missing);
        int best = ranks.Values.Min();
        var matches = ranks.Where(p => p.Value == best).Select(p => p.Key).ToArray();
        if (matches.Length != 1)
            return Metadata.Empty(Match.Ambiguous);
        var chosen = matches[0];
        if (incompleteArchive)
        {
            // When any part is missing or unreadable, never guess on non-exact, title-only, or owner-dependent matches.
            bool exactPrimaryName = string.Equals(chosen.Name, normalized + ".json", StringComparison.OrdinalIgnoreCase)
                || string.Equals(chosen.Name, normalized + ".supplemental-metadata.json", StringComparison.OrdinalIgnoreCase);
            bool hasCompetingCandidates = ranks.Count > 1;
            if (!exactPrimaryName || hasCompetingCandidates || owners.GetValueOrDefault(chosen.Name) > 1)
                return Metadata.Empty(Match.Ambiguous);
            return chosen.Data;
        }
        if (owners.GetValueOrDefault(chosen.Name) > 1
            && !string.Equals(chosen.Title?.Normalize(NormalizationForm.FormC), normalized, StringComparison.OrdinalIgnoreCase))
            return Metadata.Empty(Match.Ambiguous);
        return chosen.Data;
    }

    private static Dictionary<string, int> Variants(string name)
    {
        var keys = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
        void AddKey(string key, int rank)
        {
            key += ".json";
            keys[key] = Math.Min(rank, keys.GetValueOrDefault(key, int.MaxValue));
        }
        static string Cut(string value) => value.Length <= 46 ? value :
            value[..(char.IsHighSurrogate(value[45]) ? 45 : 46)];
        var stem = Path.GetFileNameWithoutExtension(name);
        string number = Regex.Match(stem, @"\(\d+\)$").Value;
        stem = stem[..^number.Length];
        string ext = Path.GetExtension(name);
        foreach (var root in new[] { stem, Regex.Replace(stem, "-edited$", "", RegexOptions.IgnoreCase) }.Distinct())
        {
            int rank = root == stem ? 0 : 10;
            foreach (var (prefix, suffix) in new[] { (root + number + ext, ""), (root + ext, number) })
            foreach (var tag in new[] { "", ".supplemental-metadata" })
            {
                AddKey(prefix + tag + suffix, rank);
                AddKey(Cut(prefix + tag) + suffix, rank + 1);
                AddKey(Cut(prefix + tag + suffix), rank + 2);
                if (suffix.Length > 0) AddKey(prefix + suffix + tag, rank + 1);
            }
        }
        return keys;
    }

    private static JsonElement Field(JsonElement obj, string key) =>
        obj.ValueKind == JsonValueKind.Object && obj.TryGetProperty(key, out var value) ? value : default;

    private static string? Text(JsonElement obj, string key) =>
        Field(obj, key) is { ValueKind: JsonValueKind.String } value ? value.GetString() : null;

    private static bool? Flag(JsonElement obj, string key) => Field(obj, key).ValueKind switch
    {
        JsonValueKind.True => true,
        JsonValueKind.False => false,
        _ => null
    };

    private static Entry Parse(string name, long length, Func<Stream> openRead)
    {
        var bad = new Entry(name, null, Metadata.Empty(Match.Invalid));
        try
        {
            if (length is <= 0 or > 2_097_152) return bad;
            using var stream = openRead();
            using var buffer = new MemoryStream((int)Math.Min(length, 2_097_152));
            byte[] chunk = new byte[16384];
            int total = 0, read;
            while ((read = stream.Read(chunk, 0, chunk.Length)) > 0)
            {
                total += read;
                if (total > 2_097_152) return bad;
                buffer.Write(chunk, 0, read);
            }
            if (total != length) return bad;
            buffer.Position = 0;
            using var doc = JsonDocument.Parse(buffer);
            var obj = doc.RootElement;
            if (obj.ValueKind != JsonValueKind.Object) return bad;
            var people = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            if (Field(obj, "people") is { ValueKind: JsonValueKind.Array } list)
                foreach (var person in list.EnumerateArray())
                    if (Text(person, "name")?.Trim() is { Length: > 0 } label) people.Add(label);
            DateTimeOffset? time = null;
            bool guessedDate = false;
            string? location = null;
            var stamp = Field(Field(obj, "photoTakenTime"), "timestamp");
            if (long.TryParse(stamp.ToString(), NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture, out long seconds)
                && seconds is >= -62135596800 and <= 253402300799)
            {
                time = DateTimeOffset.FromUnixTimeSeconds(seconds);
                var created = Field(Field(obj, "creationTime"), "timestamp");
                if (long.TryParse(created.ToString(), NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture, out long createdSeconds)
                    && createdSeconds == seconds)
                    guessedDate = true;
            }
            foreach (var key in new[] { "geoData", "geoDataExif" })
            {
                var geo = Field(obj, key);
                if (Field(geo, "latitude") is { ValueKind: JsonValueKind.Number } lat && lat.TryGetDouble(out double x)
                    && Field(geo, "longitude") is { ValueKind: JsonValueKind.Number } lon && lon.TryGetDouble(out double y)
                    && Math.Abs(x) <= 90 && Math.Abs(y) <= 180 && (x != 0 || y != 0))
                {
                    location = FormattableString.Invariant($"{x:R},{y:R}");
                    break;
                }
            }
            bool? trashed = Flag(obj, "trashed");
            bool? archived = Flag(obj, "archived");
            bool? favorited = Flag(obj, "favorited");
            return new Entry(name, Text(obj, "title"),
                new Metadata(Match.Matched, people.ToArray(), time, location, trashed, archived, favorited, guessedDate));
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException or InvalidOperationException or InvalidDataException)
        {
            return bad;
        }
    }
}
