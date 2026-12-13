using System.Globalization;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace OurDays.Import;

public enum Match { Folder, Matched, Missing, Ambiguous, Invalid }

public sealed record Metadata(Match Status, string[] People, string? TakenAt = null, string? Location = null)
{
    public static Metadata Empty(Match status) => new(status, []);
}

// Match within one directory only. A shortened name may belong to more than one photo.
internal sealed class Takeout
{
    private sealed record Entry(string Name, string? Title, Metadata Data);
    private readonly Dictionary<string, List<Entry>> byName = new(StringComparer.OrdinalIgnoreCase);
    private readonly Dictionary<string, List<Entry>> byTitle = new(StringComparer.OrdinalIgnoreCase);
    private readonly Dictionary<string, int> owners = new(StringComparer.OrdinalIgnoreCase);

    internal Takeout(IEnumerable<FileInfo> files, CancellationToken stop)
    {
        foreach (var file in files)
        {
            stop.ThrowIfCancellationRequested();
            if (Library.IsPhoto(file))
            {
                foreach (var (key, rank) in Variants(file.Name))
                    if (rank < 10) owners[key] = owners.GetValueOrDefault(key) + 1;
            }
            else if (file.Extension.Equals(".json", StringComparison.OrdinalIgnoreCase))
            {
                var entry = Parse(file);
                Add(byName, entry.Name, entry);
                if (entry.Title is { Length: > 0 } title) Add(byTitle, title, entry);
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
        var ranks = new Dictionary<Entry, int>();
        void Consider(List<Entry>? entries, int rank)
        {
            if (entries == null) return;
            foreach (var item in entries)
            {
                int score = rank - (item.Title == name ? 1 : 0);
                ranks[item] = Math.Min(score, ranks.GetValueOrDefault(item, int.MaxValue));
            }
        }
        foreach (var (key, rank) in Variants(name)) Consider(byName.GetValueOrDefault(key), rank);
        Consider(byTitle.GetValueOrDefault(name), 5);
        if (ranks.Count == 0) return Metadata.Empty(Match.Missing);
        int best = ranks.Values.Min();
        var matches = ranks.Where(p => p.Value == best).Select(p => p.Key).ToArray();
        if (matches.Length != 1 || (owners.GetValueOrDefault(matches[0].Name) > 1 && matches[0].Title != name))
            return Metadata.Empty(Match.Ambiguous);
        return matches[0].Data;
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

    private static Entry Parse(FileInfo file)
    {
        var bad = new Entry(file.Name, null, Metadata.Empty(Match.Invalid));
        try
        {
            if (file.Length is <= 0 or > 2_097_152) return bad;
            using var stream = file.OpenRead();
            if (stream.Length != file.Length) return bad;
            using var doc = JsonDocument.Parse(stream);
            var obj = doc.RootElement;
            if (obj.ValueKind != JsonValueKind.Object) return bad;
            var people = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            if (Field(obj, "people") is { ValueKind: JsonValueKind.Array } list)
                foreach (var person in list.EnumerateArray())
                    if (Text(person, "name")?.Trim() is { Length: > 0 } label) people.Add(label);
            string? time = null, location = null;
            var stamp = Field(Field(obj, "photoTakenTime"), "timestamp");
            if (long.TryParse(stamp.ToString(), NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture, out long seconds)
                && seconds is >= -62135596800 and <= 253402300799)
                time = DateTimeOffset.FromUnixTimeSeconds(seconds).UtcDateTime.ToString("s", CultureInfo.InvariantCulture) + "Z";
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
            return new Entry(file.Name, Text(obj, "title"), new Metadata(Match.Matched, people.ToArray(), time, location));
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException or InvalidOperationException)
        {
            return bad;
        }
    }
}
