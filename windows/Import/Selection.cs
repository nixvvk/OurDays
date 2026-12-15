namespace OurDays.Import;

public sealed record Member(string Id, string Name, string[] Aliases, string Kind)
{
    public bool Matches(string label) => Aliases.Append(Name).Contains(label, StringComparer.OrdinalIgnoreCase);
    public override string ToString() => Kind == "pet" ? Name + " (pet)" : Name;
}

public sealed record AlbumInfo(
    int Contract,
    string Album,
    Member[] Members,
    int? Photos = null,
    string? Newest = null,
    bool RecordsSenders = false,
    string? AlbumId = null,
    long? Generation = null,
    bool Scans = false)
{
    public DateOnly? SuggestedStartDate(bool hasHistory)
    {
        if (hasHistory || Photos is not > 0 || string.IsNullOrWhiteSpace(Newest)) return null;
        return DateOnly.TryParseExact(Newest, "yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture,
            System.Globalization.DateTimeStyles.None, out var day)
            ? day.AddDays(-30)
            : null;
    }
}
public sealed record Limits(bool Enabled, bool IndexReady, bool KeepsOriginals, long MaxFileBytes, int MaxBatch, string[] Formats);
public sealed record Destination(Uri Address, AlbumInfo Info, Limits Limits);

public sealed record LabelRule(string Label, int Count)
{
    public Member? Include { get; set; }
    public bool KeepOut { get; set; }
}

public sealed record ScanSettings(int? Year, string Folder);
public sealed record Choice(Photo Photo, string[] Members, string? FallbackDate);
public sealed class Selection
{
    public Library Library { get; }
    public Destination Album { get; }
    public IReadOnlyDictionary<string, LabelRule> Rules { get; }
    private readonly Dictionary<Photo, Choice> chosen = [];
    private readonly HashSet<Photo> excluded = [];
    private readonly HashSet<Photo> available;
    private TimeZoneInfo defaultZone = TimeZoneInfo.Local;
    private readonly Dictionary<Photo, TimeZoneInfo> tripZones = [];
    public DateOnly? StartDate { get; private set; }
    public string? SenderId { get; private set; }
    public bool SenderChosen { get; private set; }
    public ScanSettings? Scans { get; private set; }
    public Member[] PersonSenders => Album.Info.Members
        .Where(m => string.Equals(m.Kind, "person", StringComparison.OrdinalIgnoreCase))
        .ToArray();
    public int Count => chosen.Count;
    // This selection belongs to one connected album. No answer is different from zero matches.
    public int? Known { get; internal set; }
    public int StillToCheck => Known.HasValue ? 0 : Count;
    public void ClearComparison() => Known = null;
    public int Blocked => excluded.Count;
    public int Unsupported => Library.Photos.Count - available.Count;
    public int BeforeStartDate => StartDate == null ? 0 : available.Count(p => !excluded.Contains(p) && !MatchesStartDate(p));
    public Choice? Get(Photo photo) => chosen.GetValueOrDefault(photo);
    public bool CanChoose(Photo photo) => available.Contains(photo) && !excluded.Contains(photo) && MatchesStartDate(photo);
    public bool IsBlocked(Photo photo) => excluded.Contains(photo) || Veto(photo);
    public string DefaultTimeZoneId => defaultZone.Id;

    public DateOnly? EffectiveDate(Photo photo)
    {
        if (Scans != null) return null;
        if (photo.ExifDay is { } exif) return exif;
        if (photo.Data.TakenAt is { } instant)
        {
            var local = TimeZoneInfo.ConvertTime(instant, tripZones.GetValueOrDefault(photo, defaultZone));
            return DateOnly.FromDateTime(local.DateTime);
        }
        if (Get(photo)?.FallbackDate is { Length: >= 10 } fallback
            && DateOnly.TryParseExact(fallback[..10], "yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture,
                System.Globalization.DateTimeStyles.None, out var day))
            return day;
        return null;
    }

    public bool MatchesStartDate(Photo photo) =>
        Scans != null || StartDate == null || (EffectiveDate(photo) is { } day && day >= StartDate.Value);

    public static string SanitizeScanFolder(string? raw)
    {
        if (string.IsNullOrWhiteSpace(raw)) return "Scans";
        var chars = raw.Trim()
            .Where(c => !char.IsControl(c) && c != '/' && c != '\\' && c != ':')
            .ToArray();
        var clean = new string(chars).Trim();
        if (clean.Length > 160) clean = clean[..160].Trim();
        return string.IsNullOrEmpty(clean) ? "Scans" : clean;
    }

    public void SetScans(bool enabled, int? year, string? folder = null)
    {
        ClearComparison();
        if (!enabled)
        {
            Scans = null;
            return;
        }
        if (!Album.Info.Scans)
            throw new ImportProblem("This album does not support importing scans of old photos yet. Update the album service first.");
        if (year is int y && (y < 1800 || y > 2100))
            throw new ImportProblem("Enter a four-digit year, or choose Year unknown.");
        string name = (folder ?? "").Trim();
        if (string.IsNullOrEmpty(name))
        {
            var trimmed = Library.Root.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            name = Path.GetFileName(trimmed);
        }
        Scans = new ScanSettings(year, SanitizeScanFolder(name));
        StartDate = null;
    }

    public string ScanFolderFor(Photo photo)
    {
        if (Scans == null) return "";
        var dir = Path.GetDirectoryName(photo.Relative);
        if (!string.IsNullOrWhiteSpace(dir))
        {
            var trimmed = dir.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            var leaf = Path.GetFileName(trimmed);
            if (!string.IsNullOrWhiteSpace(leaf)) return SanitizeScanFolder(leaf);
        }
        return Scans.Folder;
    }

    public void SetStartDate(DateOnly? date)
    {
        if (StartDate == date) return;
        ClearComparison();
        StartDate = date;
        if (date != null)
        {
            foreach (var photo in chosen.Keys.Where(p => !MatchesStartDate(p)).ToArray())
                chosen.Remove(photo);
        }
    }

    public void SetSender(string? memberId)
    {
        if (string.IsNullOrWhiteSpace(memberId))
        {
            SenderId = null;
            SenderChosen = true;
            return;
        }
        var match = PersonSenders.FirstOrDefault(m => string.Equals(m.Id, memberId, StringComparison.Ordinal));
        SenderId = match?.Id;
        SenderChosen = match != null;
    }

    public Selection(Library library, Destination album)
    {
        Library = library;
        Album = album;
        available = library.Photos.Where(p => p.Bytes <= album.Limits.MaxFileBytes &&
            album.Limits.Formats.Contains(p.Format, StringComparer.OrdinalIgnoreCase)).ToHashSet();
        Rules = library.Photos.SelectMany(p => p.Data.People).GroupBy(name => name, StringComparer.OrdinalIgnoreCase)
            .OrderByDescending(g => g.Count()).ThenBy(g => g.Key)
            .ToDictionary(g => g.Key, g => new LabelRule(g.Key, g.Count()), StringComparer.OrdinalIgnoreCase);
    }

    private bool Veto(Photo photo) => photo.Data.People.Any(label => Rules[label].KeepOut);

    public void ApplyRules()
    {
        ClearComparison();
        excluded.Clear();
        chosen.Clear();
        foreach (var photo in available)
        {
            if (Veto(photo)) { excluded.Add(photo); continue; }
            if (!MatchesStartDate(photo)) continue;
            var matches = photo.Data.People.Select(label => Rules[label].Include).OfType<Member>().ToArray();
            if (matches.Length != 0) Assign(photo, matches);
        }
    }

    public void Assign(Photo photo, IEnumerable<Member> members, DateOnly? date = null)
    {
        if (!CanChoose(photo) || Veto(photo)) throw new ImportProblem("This photo is excluded.");
        var ids = members.Select(m => m.Id).Distinct().Order().ToArray();
        if (ids.Length == 0 || ids.Any(id => !Album.Info.Members.Any(m => m.Id == id)))
            throw new ImportProblem("Choose at least one family member or pet.");
        ClearComparison();
        chosen[photo] = new Choice(photo, ids, date?.ToString("yyyy-MM-dd'T12:00:00'", System.Globalization.CultureInfo.InvariantCulture));
    }

    public void Remove(Photo photo)
    {
        ClearComparison();
        chosen.Remove(photo);
    }

    // A Unix timestamp gives the instant but not the time zone where the photo was taken.
    // Keep this choice separate from the original metadata used to detect stale previews.
    public void SetTimeZone(TimeZoneInfo zone)
    {
        defaultZone = zone;
        tripZones.Clear();
    }

    public void SetTimeZone(Photo photo, TimeZoneInfo zone)
    {
        if (CanChoose(photo) && photo.Data.TakenAt != null) tripZones[photo] = zone;
    }

    public string? DateHint(Photo photo)
    {
        if (Scans != null) return null;
        if (photo.Data.TakenAt is not { } instant) return Get(photo)?.FallbackDate;
        var local = TimeZoneInfo.ConvertTime(instant, tripZones.GetValueOrDefault(photo, defaultZone));
        // v2 preserves the wall clock in X-Taken-At. Keep the offset at capture time, including DST.
        return local.ToString("yyyy-MM-dd'T'HH:mm:sszzz", System.Globalization.CultureInfo.InvariantCulture);
    }

    public SavedAlbumState ExportState(SavedAlbumState? existing = null)
    {
        var rules = Rules.Values
            .Where(r => r.KeepOut || r.Include != null)
            .Select(r => new SavedRule(r.Label, r.Include?.Id, r.KeepOut))
            .ToArray();
        var choices = Library.Photos
            .Where(chosen.ContainsKey)
            .Select(p => chosen[p])
            .Select(c => new SavedChoice(c.Photo.Relative, [.. c.Members], c.FallbackDate))
            .ToArray();
        var zones = tripZones
            .Select(kv => new SavedZone(kv.Key.Relative, kv.Value.Id))
            .OrderBy(z => z.Relative, StringComparer.OrdinalIgnoreCase)
            .ToArray();
        var receipts = existing?.Receipts != null
            ? new Dictionary<string, SavedReceipt>(existing.Receipts, StringComparer.Ordinal)
            : new Dictionary<string, SavedReceipt>(StringComparer.Ordinal);
        var knownFiles = Library.Photos.Select(p => p.Relative).ToArray();
        return new SavedAlbumState(
            SavedAlbumState.CurrentVersion,
            Album.Address.AbsoluteUri,
            Library.Source,
            Library.Root,
            defaultZone.Id,
            rules,
            choices,
            zones,
            existing?.Pending,
            receipts,
            knownFiles,
            StartDate?.ToString("yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture),
            SenderId,
            SenderChosen,
            Album.Info.AlbumId,
            Album.Info.Generation);
    }

    public void RestoreFrom(SavedAlbumState saved)
    {
        ClearComparison();
        StartDate = saved.StartDate != null && DateOnly.TryParseExact(saved.StartDate, "yyyy-MM-dd",
            System.Globalization.CultureInfo.InvariantCulture, System.Globalization.DateTimeStyles.None, out var savedStart)
            ? savedStart : null;
        if (saved.SenderId != null)
        {
            var senderMatch = PersonSenders.FirstOrDefault(m => string.Equals(m.Id, saved.SenderId, StringComparison.Ordinal));
            SenderId = senderMatch?.Id;
            SenderChosen = senderMatch != null;
        }
        else
        {
            SenderId = null;
            SenderChosen = saved.SenderChosen;
        }
        var membersById = Album.Info.Members.ToDictionary(m => m.Id, StringComparer.Ordinal);
        foreach (var rule in Rules.Values) { rule.KeepOut = false; rule.Include = null; }
        foreach (var savedRule in saved.Rules)
        {
            if (!Rules.TryGetValue(savedRule.Label, out var rule)) continue;
            rule.KeepOut = savedRule.KeepOut;
            rule.Include = !savedRule.KeepOut && savedRule.MemberId != null
                && membersById.TryGetValue(savedRule.MemberId, out var member) ? member : null;
        }
        ApplyRules();

        bool sameLibrary = string.Equals(saved.Source, Library.Source, StringComparison.Ordinal)
            && string.Equals(saved.Root, Library.Root, StringComparison.OrdinalIgnoreCase);
        if (!sameLibrary) return;

        var photosByRelative = Library.Photos.ToDictionary(p => p.Relative, StringComparer.OrdinalIgnoreCase);
        // Keep rule-derived choices for newly added files; replay saved choices for files seen at the last save.
        if (saved.KnownFiles != null)
        {
            var seen = saved.KnownFiles.ToHashSet(StringComparer.OrdinalIgnoreCase);
            foreach (var photo in chosen.Keys.Where(p => seen.Contains(p.Relative)).ToArray())
                chosen.Remove(photo);
        }
        else
        {
            chosen.Clear();
        }
        foreach (var savedChoice in saved.Choices)
        {
            if (!photosByRelative.TryGetValue(savedChoice.Relative, out var photo)) continue;
            if (!CanChoose(photo) || Veto(photo)) continue;
            var validMembers = savedChoice.Members
                .Where(membersById.ContainsKey)
                .Select(id => membersById[id])
                .ToArray();
            if (validMembers.Length == 0 || validMembers.Length != savedChoice.Members.Length) continue;
            DateOnly? fallback = savedChoice.FallbackDate != null && savedChoice.FallbackDate.Length >= 10
                && DateOnly.TryParseExact(savedChoice.FallbackDate[..10], "yyyy-MM-dd",
                    System.Globalization.CultureInfo.InvariantCulture,
                    System.Globalization.DateTimeStyles.None, out var parsedDate)
                ? parsedDate : null;
            Assign(photo, validMembers, fallback);
        }

        if (!string.IsNullOrWhiteSpace(saved.DefaultZoneId))
        {
            try { SetTimeZone(TimeZoneInfo.FindSystemTimeZoneById(saved.DefaultZoneId)); }
            catch (TimeZoneNotFoundException) { }
            catch (InvalidTimeZoneException) { }
        }
        foreach (var savedZone in saved.TripZones)
        {
            if (!photosByRelative.TryGetValue(savedZone.Relative, out var photo)) continue;
            try { SetTimeZone(photo, TimeZoneInfo.FindSystemTimeZoneById(savedZone.ZoneId)); }
            catch (TimeZoneNotFoundException) { }
            catch (InvalidTimeZoneException) { }
        }
    }

    internal Choice[] Reviewed()
    {
        var items = Library.Photos.Where(chosen.ContainsKey).Select(p => chosen[p]).ToArray();
        if (items.Length == 0 || items.Any(c => !CanChoose(c.Photo) || Veto(c.Photo)))
            throw new ImportProblem("Check the selected photos and exclusions again.");
        return items;
    }
}
