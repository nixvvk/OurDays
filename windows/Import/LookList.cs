using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace OurDays.Import;

[JsonConverter(typeof(LookAnswerConverter))]
public enum LookAnswer
{
    Family,
    Unsure,
    No,
    Refused,
    /// Local only: unreadable or no face found; the album was not asked.
    Nobody,
    /// Face reader failed while looking at this copy.
    Failed
}

internal sealed class LookAnswerConverter : JsonConverter<LookAnswer>
{
    public override LookAnswer Read(ref Utf8JsonReader reader, Type typeToConvert, JsonSerializerOptions options) =>
        reader.GetString()?.ToLowerInvariant() switch
        {
            "family" => LookAnswer.Family,
            "unsure" => LookAnswer.Unsure,
            "no" => LookAnswer.No,
            "refused" => LookAnswer.Refused,
            "nobody" => LookAnswer.Nobody,
            "failed" => LookAnswer.Failed,
            var other => throw new JsonException($"Unknown LookAnswer '{other}'")
        };

    public override void Write(Utf8JsonWriter writer, LookAnswer value, JsonSerializerOptions options) =>
        writer.WriteStringValue(value switch
        {
            LookAnswer.Family => "family",
            LookAnswer.Unsure => "unsure",
            LookAnswer.No => "no",
            LookAnswer.Refused => "refused",
            LookAnswer.Nobody => "nobody",
            LookAnswer.Failed => "failed",
            _ => "no"
        });
}

/// For whom the album is asked in /api/import/look. Person IDs only (no pets).
public sealed record LookFor
{
    public string[] Members { get; }
    public string[] KeepOut { get; }
    public int Minimum { get; }

    [JsonConstructor]
    public LookFor(string[] members, string[] keepOut, int minimum)
    {
        Members = members.Where(s => !string.IsNullOrWhiteSpace(s)).Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal).ToArray();
        KeepOut = keepOut.Where(s => !string.IsNullOrWhiteSpace(s)).Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal).ToArray();
        Minimum = minimum == 2 ? 2 : 1;
    }

    public bool Equals(LookFor? other) =>
        other != null
        && Minimum == other.Minimum
        && Members.SequenceEqual(other.Members, StringComparer.Ordinal)
        && KeepOut.SequenceEqual(other.KeepOut, StringComparer.Ordinal);

    public override int GetHashCode()
    {
        var h = new HashCode();
        h.Add(Minimum);
        foreach (string m in Members) h.Add(m, StringComparer.Ordinal);
        foreach (string k in KeepOut) h.Add(k, StringComparer.Ordinal);
        return h.ToHashCode();
    }

    /// Builds the LookFor target from the current Selection rules (person members only, no pets).
    public static LookFor From(Selection selection)
    {
        var personIds = selection.Album.Info.Members
            .Where(m => !m.IsPet)
            .Select(m => m.Id)
            .ToHashSet(StringComparer.Ordinal);

        var wanted = new HashSet<string>(StringComparer.Ordinal);
        var keepOut = new HashSet<string>(StringComparer.Ordinal);

        foreach (var rule in selection.Rules.Values)
        {
            if (rule.KeepOut)
            {
                foreach (var m in selection.Album.Info.Members)
                {
                    if (!m.IsPet && m.Matches(rule.Label))
                        keepOut.Add(m.Id);
                }
            }
            else if (rule.Include != null && personIds.Contains(rule.Include.Id))
            {
                wanted.Add(rule.Include.Id);
            }
        }

        // Plain photo folder without Takeout people labels: ask for all person members in the album.
        if (selection.Rules.Count == 0 && wanted.Count == 0)
        {
            foreach (string id in personIds)
                if (!keepOut.Contains(id)) wanted.Add(id);
        }

        return new LookFor([.. wanted], [.. keepOut], selection.Minimum);
    }
}

/// Persisted family-search toggle, unticked exclusions, and ticked unsure matches per album.
public sealed record SavedSearchMemory(
    bool? On = null,
    bool Whole = false,
    string[]? Ticked = null,
    string[]? Found = null,
    string[]? Unticked = null)
{
    /// Default ON on every later import (when prior import history exists), OFF on a first import,
    /// and always respects an explicit toggle saved by the user.
    public static bool EffectiveOn(SavedAlbumState? saved) =>
        saved?.Search?.On ?? (saved?.HasImportedHistory == true);

    public static SavedSearchMemory WithToggle(SavedSearchMemory? current, bool on)
    {
        var baseMem = current ?? new SavedSearchMemory();
        return on
            ? baseMem with { On = true }
            : baseMem with { On = false, Ticked = null, Found = null };
    }

    public static SavedSearchMemory WithUnticked(SavedSearchMemory? current, IEnumerable<string> relatives) =>
        SyncUnticked(current, relatives, []) ?? new SavedSearchMemory();

    /// Merges newly unticked photos into Unticked and removes any photos that the user ticked again.
    public static SavedSearchMemory? SyncUnticked(
        SavedSearchMemory? current,
        IEnumerable<string> untickedRelatives,
        IEnumerable<string> tickedRelatives)
    {
        var merged = new HashSet<string>(current?.Unticked ?? [], StringComparer.OrdinalIgnoreCase);
        foreach (string rel in tickedRelatives)
        {
            if (!string.IsNullOrWhiteSpace(rel))
                merged.Remove(rel);
        }
        foreach (string rel in untickedRelatives)
        {
            if (!string.IsNullOrWhiteSpace(rel))
                merged.Add(rel);
        }
        if (current == null && merged.Count == 0)
            return null;
        var baseMem = current ?? new SavedSearchMemory();
        string[]? unticked = merged.Count > 0 ? merged.Order(StringComparer.OrdinalIgnoreCase).ToArray() : null;
        string[]? ticked = baseMem.Ticked?.Where(r => !merged.Contains(r)).ToArray();
        string[]? found = baseMem.Found?.Where(r => !merged.Contains(r)).ToArray();
        return baseMem with
        {
            Unticked = unticked,
            Ticked = ticked is { Length: > 0 } ? ticked : null,
            Found = found is { Length: > 0 } ? found : null
        };
    }

    public static HashSet<string> UntickedSet(SavedAlbumState? saved) =>
        new(saved?.Search?.Unticked ?? [], StringComparer.OrdinalIgnoreCase);
}

/// What a cached /api/import/look answer depends on besides the photo revision.
public sealed record LookScope
{
    public string Album { get; }
    public LookFor People { get; }
    public string[] Known { get; }
    public int? Rule { get; }

    [JsonConstructor]
    public LookScope(string album, LookFor people, string[] known, int? rule = null)
    {
        Album = album;
        People = people;
        Rule = rule;
        var relevant = new HashSet<string>(people.Members.Concat(people.KeepOut), StringComparer.Ordinal);
        Known = known.Where(relevant.Contains).Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal).ToArray();
    }

    public bool Equals(LookScope? other) =>
        other != null
        && string.Equals(Album, other.Album, StringComparison.Ordinal)
        && People.Equals(other.People)
        && Rule == other.Rule
        && Known.SequenceEqual(other.Known, StringComparer.Ordinal);

    public override int GetHashCode()
    {
        var h = new HashCode();
        h.Add(Album, StringComparer.Ordinal);
        h.Add(People);
        h.Add(Rule);
        foreach (string k in Known) h.Add(k, StringComparer.Ordinal);
        return h.ToHashCode();
    }

    [JsonIgnore]
    public string ScopeHash
    {
        get
        {
            string canonical = JsonSerializer.Serialize(new
            {
                album = Album,
                known = Known,
                people = new { keepOut = People.KeepOut, members = People.Members, minimum = People.Minimum },
                rule = Rule
            });
            byte[] hash = SHA256.HashData(Encoding.UTF8.GetBytes(canonical));
            return Convert.ToHexString(hash.AsSpan(0, 8)).ToLowerInvariant();
        }
    }

    /// Whether an answer cached under `old` still holds under this scope.
    /// Newly learned members invalidate "no" and "unsure"; "family" stays valid unless the new member is in KeepOut.
    public bool Keeps(LookAnswer answer, LookScope old)
    {
        if (!string.Equals(Album, old.Album, StringComparison.Ordinal) || !People.Equals(old.People))
            return false;
        if (answer == LookAnswer.Unsure && Rule != old.Rule)
            return false;
        var newlyLearned = Known.Except(old.Known, StringComparer.Ordinal).ToArray();
        if (newlyLearned.Length == 0) return true;
        return answer == LookAnswer.Family && !newlyLearned.Any(m => People.KeepOut.Contains(m, StringComparer.Ordinal));
    }
}

/// Append-only JSONL cache of /api/import/look answers beside the album state file.
/// Stores only photo relative IDs, revision strings, scope hashes, and single-word answers (no images or face prints).
public sealed class LookList(string filePath)
{
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web)
    {
        DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull
    };

    internal sealed record Line(
        string? Id,
        string? Revision,
        LookAnswer? Answer,
        int? Tries,
        string Scope,
        LookScope? Means);

    public sealed class Answers
    {
        internal Dictionary<string, Line> Lines { get; } = new(StringComparer.OrdinalIgnoreCase);
        internal Dictionary<string, LookScope> Scopes { get; } = new(StringComparer.Ordinal);

        private Line? CurrentLine(string id, string revision) =>
            Lines.TryGetValue(id, out var line) && string.Equals(line.Revision, revision, StringComparison.Ordinal)
                ? line : null;

        public int Tries(string id, string revision) =>
            CurrentLine(id, revision) is { Answer: LookAnswer.Failed } line ? (line.Tries ?? 1) : 0;

        /// Returns a cached answer if still valid under `now`, or null if the photo must be asked.
        public LookAnswer? Answer(string id, string revision, LookScope now)
        {
            var line = CurrentLine(id, revision);
            if (line?.Answer is not { } answer) return null;
            return answer switch
            {
                LookAnswer.Nobody or LookAnswer.Refused => answer,
                LookAnswer.Failed => (line.Tries ?? 1) >= 2 ? answer : null,
                LookAnswer.Family or LookAnswer.Unsure or LookAnswer.No =>
                    Scopes.TryGetValue(line.Scope, out var old) && now.Keeps(answer, old) ? answer : null,
                _ => null
            };
        }
    }

    public string FilePath { get; } = filePath;

    public Answers Load()
    {
        var answers = new Answers();
        if (!File.Exists(FilePath)) return answers;

        byte[] bytes;
        try { bytes = File.ReadAllBytes(FilePath); }
        catch (IOException) { return answers; }

        int lineCount = 0;
        bool damaged = false;
        string text = Encoding.UTF8.GetString(bytes);
        foreach (string raw in text.Split('\n'))
        {
            string trimmed = raw.Trim();
            if (trimmed.Length == 0) continue;
            Line? line;
            try { line = JsonSerializer.Deserialize<Line>(trimmed, Json); }
            catch (JsonException) { damaged = true; continue; }
            if (line == null || string.IsNullOrWhiteSpace(line.Scope)) { damaged = true; continue; }
            lineCount++;
            if (line.Means != null) answers.Scopes[line.Scope] = line.Means;
            if (!string.IsNullOrWhiteSpace(line.Id)) answers.Lines[line.Id] = line;
        }

        if (damaged || (bytes.Length > 0 && bytes[^1] != (byte)'\n') || lineCount > 2 * answers.Lines.Count + 100)
            Rewrite(answers);

        return answers;
    }

    public void Add(IEnumerable<(string Id, string Revision, LookAnswer Answer)> items, LookScope scope, Answers answers)
    {
        string scopeHash = scope.ScopeHash;
        var toWrite = new List<Line>();
        if (!answers.Scopes.ContainsKey(scopeHash))
        {
            var scopeLine = new Line(null, null, null, null, scopeHash, scope);
            toWrite.Add(scopeLine);
            answers.Scopes[scopeHash] = scope;
        }
        foreach (var (id, revision, answer) in items)
        {
            int? tries = answer == LookAnswer.Failed ? answers.Tries(id, revision) + 1 : null;
            var line = new Line(id, revision, answer, tries, scopeHash, null);
            toWrite.Add(line);
            answers.Lines[id] = line;
        }
        if (toWrite.Count == 0) return;

        string? dir = Path.GetDirectoryName(FilePath);
        if (!string.IsNullOrWhiteSpace(dir)) Directory.CreateDirectory(dir);
        var sb = new StringBuilder();
        foreach (var line in toWrite)
        {
            sb.Append(JsonSerializer.Serialize(line, Json));
            sb.Append('\n');
        }
        File.AppendAllText(FilePath, sb.ToString(), new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));
    }

    private void Rewrite(Answers answers)
    {
        var usedScopes = answers.Lines.Values.Select(l => l.Scope).ToHashSet(StringComparer.Ordinal);
        var sb = new StringBuilder();
        foreach (var kv in answers.Scopes.Where(k => usedScopes.Contains(k.Key)).OrderBy(k => k.Key, StringComparer.Ordinal))
        {
            sb.Append(JsonSerializer.Serialize(new Line(null, null, null, null, kv.Key, kv.Value), Json));
            sb.Append('\n');
        }
        foreach (var kv in answers.Lines.OrderBy(k => k.Key, StringComparer.Ordinal))
        {
            sb.Append(JsonSerializer.Serialize(kv.Value, Json));
            sb.Append('\n');
        }
        string? dir = Path.GetDirectoryName(FilePath);
        if (!string.IsNullOrWhiteSpace(dir)) Directory.CreateDirectory(dir);
        string temp = FilePath + $".{Guid.NewGuid():N}.tmp";
        File.WriteAllText(temp, sb.ToString(), new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));
        File.Move(temp, FilePath, overwrite: true);
    }
}
