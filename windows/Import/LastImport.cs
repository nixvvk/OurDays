using System.Globalization;

namespace OurDays.Import;

// Where the next import begins. Shares the exact rules and Fixtures/LastImport.json table with the Mac app.

/// Local calendar day as "yyyy-MM-dd", never a UTC moment. ISO days compare ordinally.
public static class LocalDay
{
    public static string Format(DateOnly day) => day.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);

    public static string? Format(DateOnly? day) => day is { } d ? Format(d) : null;

    public static string Format(DateTime value, TimeZoneInfo? zone = null)
    {
        var tz = zone ?? TimeZoneInfo.Local;
        var local = value.Kind == DateTimeKind.Utc
            ? TimeZoneInfo.ConvertTimeFromUtc(value, tz)
            : value.Kind == DateTimeKind.Local
                ? TimeZoneInfo.ConvertTime(value, tz)
                : value;
        return DateOnly.FromDateTime(local).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
    }

    public static DateOnly Today(TimeZoneInfo? zone = null) =>
        DateOnly.FromDateTime(TimeZoneInfo.ConvertTimeFromUtc(DateTime.UtcNow, zone ?? TimeZoneInfo.Local));

    public static DateOnly? Parse(string? text) =>
        !string.IsNullOrWhiteSpace(text) && DateOnly.TryParseExact(text, "yyyy-MM-dd",
            CultureInfo.InvariantCulture, DateTimeStyles.None, out var day)
            ? day : null;

    public static string? FromReceiptRevision(string? revision, TimeZoneInfo? zone = null)
    {
        if (string.IsNullOrWhiteSpace(revision)) return null;
        if (!DateTimeOffset.TryParse(revision, CultureInfo.InvariantCulture,
            DateTimeStyles.AssumeUniversal | DateTimeStyles.AdjustToUniversal, out var instant))
            return null;
        var local = TimeZoneInfo.ConvertTime(instant, zone ?? TimeZoneInfo.Local);
        return DateOnly.FromDateTime(local.DateTime).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
    }
}

/// One import run from Start to its end, also across stop/close and Resume import.
public sealed record LastImportRun(
    string? Reach,
    string? Start,
    string? End,
    string Media,
    Dictionary<string, string> Rules,
    string SourceKey = "",
    bool PhotosLeftOut = false,
    bool VideosLeftOut = false,
    string? Member = null,
    string? Source = null,
    string? LibraryId = null,
    string[]? Members = null,
    int Minimum = 1,
    bool Reported = false,
    bool PhotosReported = false)
{
    public static LastImportRun Create(
        string? read,
        string? newest = null,
        bool export = false,
        string? start = null,
        string? end = null,
        string media = MediaChoice.Photos,
        IReadOnlyDictionary<string, string>? rules = null,
        string sourceKey = "",
        bool photosLeftOut = false,
        bool videosLeftOut = false,
        string? member = null,
        string? source = null,
        string? libraryId = null,
        IEnumerable<string>? members = null,
        int minimum = 1)
    {
        // A newest capture day later than the day of reading comes from a camera with a wrong clock and says nothing.
        string? known = null;
        if (!string.IsNullOrWhiteSpace(read))
        {
            if (export)
                known = !string.IsNullOrWhiteSpace(newest) && string.CompareOrdinal(newest, read) <= 0 ? newest : null;
            else
                known = read;
        }
        string? reach = known == null ? null
            : !string.IsNullOrWhiteSpace(end) && string.CompareOrdinal(end, known) < 0 ? end : known;

        var filtered = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        if (rules != null)
        {
            foreach (var (key, value) in rules)
            {
                if (!string.Equals(value, "neutral", StringComparison.OrdinalIgnoreCase))
                    filtered[key] = value;
            }
        }
        string[]? chosen = members == null
            ? null
            : [.. members.Where(m => !string.IsNullOrWhiteSpace(m)).Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal)];
        return new LastImportRun(
            reach, start, end, media, filtered, sourceKey,
            PhotosLeftOut: photosLeftOut, VideosLeftOut: videosLeftOut,
            Member: string.IsNullOrWhiteSpace(member) ? null : member,
            Source: source, LibraryId: libraryId, Members: chosen,
            Minimum: minimum == 2 ? 2 : 1);
    }
}

/// Up to which day the photos and videos of one source are in one album.
public sealed record ImportDays(
    string? Photos = null,
    string? Videos = null,
    Dictionary<string, string>? Rules = null)
{
    private static string? Moved(string? kept, LastImportRun run)
    {
        if (run.Reach is not { } reach) return kept;
        if (run.Start is { } start && string.CompareOrdinal(start, reach) > 0) return kept;
        if (kept == null) return reach;
        // Days between the kept one and a later start were never imported; the next import has to find them.
        if (run.Start is { } s && string.CompareOrdinal(s, kept) > 0) return kept;
        return string.CompareOrdinal(kept, reach) >= 0 ? kept : reach;
    }

    public ImportDays Finish(LastImportRun run, bool photosLeftOut, bool videosLeftOut, bool videosDone = true)
    {
        string? nextPhotos = Photos;
        Dictionary<string, string>? nextRules = Rules;
        if (run.Media != MediaChoice.Videos)
        {
            if (!photosLeftOut) nextPhotos = Moved(nextPhotos, run);
            nextRules = new Dictionary<string, string>(run.Rules, StringComparer.OrdinalIgnoreCase);
        }
        string? nextVideos = Videos;
        if (run.Media != MediaChoice.Photos && videosDone && !videosLeftOut)
        {
            nextVideos = Moved(nextVideos, run);
        }
        return new ImportDays(nextPhotos, nextVideos, nextRules);
    }

    /// First day of the next import (included), or null when nothing is proposed.
    public string? Start(string media, string today)
    {
        string? day = media switch
        {
            MediaChoice.Photos => Photos,
            MediaChoice.Videos => Videos,
            MediaChoice.Both => Photos != null && Videos != null
                ? (string.CompareOrdinal(Photos, Videos) <= 0 ? Photos : Videos)
                : null,
            _ => null
        };
        return day != null && string.CompareOrdinal(day, today) <= 0 ? day : null;
    }

    /// For a history from before these days were kept: the latest day that its receipts really know.
    public static string? Older(IEnumerable<string> known, bool failed, bool unfinished, string? end, string today)
    {
        if (failed || unfinished) return null;
        string? latest = null;
        foreach (var day in known)
        {
            if (string.CompareOrdinal(day, "1970-01-02") <= 0 || string.CompareOrdinal(day, today) > 0) continue;
            if (latest == null || string.CompareOrdinal(day, latest) > 0) latest = day;
        }
        if (latest == null) return null;
        return !string.IsNullOrWhiteSpace(end) && string.CompareOrdinal(end, latest) < 0 ? end : latest;
    }

    /// True when somebody is allowed more now than at the last import, so older photos need "Everything".
    public bool AllowsMore(IReadOnlyDictionary<string, string> now)
    {
        if (Rules == null) return false;
        static int Rank(string? rule) => rule?.ToLowerInvariant() switch
        {
            "exclude" => 0,
            "withothers" => 2,
            "include" => 3,
            _ => 1
        };
        var prevMap = new Dictionary<string, string>(Rules, StringComparer.OrdinalIgnoreCase);
        var nowMap = new Dictionary<string, string>(now, StringComparer.OrdinalIgnoreCase);
        var keys = new HashSet<string>(prevMap.Keys, StringComparer.OrdinalIgnoreCase);
        keys.UnionWith(nowMap.Keys);
        foreach (var key in keys)
        {
            nowMap.TryGetValue(key, out var cur);
            prevMap.TryGetValue(key, out var prev);
            if (Rank(cur) > Rank(prev)) return true;
        }
        return false;
    }
}

public static class LastImport
{
    public static string SourceKey(string source, string root)
    {
        string normalized = string.IsNullOrWhiteSpace(root)
            ? ""
            : Path.GetFullPath(root).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar).ToLowerInvariant();
        return $"{source}\n{normalized}";
    }

    public static ImportDays ImportedDaysFor(this SavedAlbumState saved, string sourceKey, string? today = null, TimeZoneInfo? zone = null)
    {
        if (saved.Imported != null)
            return saved.Imported.TryGetValue(sourceKey, out var kept) ? kept : new ImportDays();
        // Legacy fallback: only for a state from before `Imported` existed, when receipts belong to this exact source and folder.
        if (saved.Source == null || saved.Root == null
            || !string.Equals(SourceKey(saved.Source, saved.Root), sourceKey, StringComparison.Ordinal))
            return new ImportDays();
        string todayText = today ?? LocalDay.Format(LocalDay.Today(zone));
        bool anyFailed = saved.Receipts.Values.Any(r => string.Equals(r.Outcome, "failed", StringComparison.OrdinalIgnoreCase));
        var known = saved.Receipts.Values
            .Where(r => !string.Equals(r.Outcome, "failed", StringComparison.OrdinalIgnoreCase))
            .Select(r => LocalDay.FromReceiptRevision(r.Revision, zone))
            .Where(d => d != null)
            .Select(d => d!);
        string? photosDay = ImportDays.Older(known, anyFailed, saved.HasUnfinishedWork, end: null, today: todayText);
        return new ImportDays(Photos: photosDay);
    }

    /// Preserves kept days when saving state, fixing a pre-feature state's days under its own
    /// `Source` and `Root` before another folder overwrites them.
    public static Dictionary<string, ImportDays> FixedImported(
        this SavedAlbumState? existing, string? today = null, TimeZoneInfo? zone = null)
    {
        if (existing?.Imported != null)
            return new Dictionary<string, ImportDays>(existing.Imported, StringComparer.Ordinal);
        var map = new Dictionary<string, ImportDays>(StringComparer.Ordinal);
        if (existing != null && existing.Source != null && existing.Root != null)
        {
            string oldKey = SourceKey(existing.Source, existing.Root);
            map[oldKey] = existing.ImportedDaysFor(oldKey, today, zone);
        }
        return map;
    }

    public static DateOnly? NextStart(this SavedAlbumState saved, string sourceKey, string media, string? today = null, TimeZoneInfo? zone = null)
    {
        if (saved.HasUnfinishedWork) return null;
        string todayText = today ?? LocalDay.Format(LocalDay.Today(zone));
        return LocalDay.Parse(saved.ImportedDaysFor(sourceKey, todayText, zone).Start(media, todayText));
    }

    /// Latest kept day from another Google Takeout folder for this album (same generation),
    /// when this Takeout folder itself has no kept day for the chosen media.
    public static DateOnly? OtherTakeoutDay(
        this SavedAlbumState saved, string currentSourceKey, string media, string? today = null, TimeZoneInfo? zone = null)
    {
        if (saved.HasUnfinishedWork) return null;
        if (!currentSourceKey.StartsWith("google-takeout\n", StringComparison.Ordinal)) return null;
        string todayText = today ?? LocalDay.Format(LocalDay.Today(zone));
        if (saved.ImportedDaysFor(currentSourceKey, todayText, zone).Start(media, todayText) != null) return null;

        string? best = null;
        void Consider(string? candidate)
        {
            if (candidate != null && (best == null || string.CompareOrdinal(candidate, best) > 0))
                best = candidate;
        }
        if (saved.Imported != null)
        {
            foreach (var (key, days) in saved.Imported)
            {
                if (key == currentSourceKey || !key.StartsWith("google-takeout\n", StringComparison.Ordinal)) continue;
                Consider(days.Start(media, todayText));
            }
        }
        else if (saved.Source == "google-takeout" && saved.Root != null)
        {
            string legacyKey = SourceKey(saved.Source, saved.Root);
            if (legacyKey != currentSourceKey)
                Consider(saved.ImportedDaysFor(legacyKey, todayText, zone).Start(media, todayText));
        }
        return LocalDay.Parse(best);
    }
}

public sealed partial class StateStore
{
    /// Keep what this import covers before anything is sent. A resumed import keeps what it began with.
    public SavedAlbumState? BeginRun(
        Uri address, string? albumId, long? generation, LastImportRun run, string? today = null, TimeZoneInfo? zone = null)
    {
        var current = Load(address, albumId, generation);
        if (current == null) return null;
        if (current.HasUnfinishedWork && current.ActiveRun != null) return current;

        // Freeze pre-run days now so partial receipts from a stopped import never look like an older history.
        var imported = current.FixedImported(today, zone);
        if (!imported.ContainsKey(run.SourceKey))
            imported[run.SourceKey] = new ImportDays();
        var updated = current with { Imported = imported, ActiveRun = run };
        Save(updated);
        return updated;
    }

    /// Record completion of an import run that reached its end without stopping.
    /// `videosCompleted` must be false when only a sealed photo delivery was followed (videos were not sent).
    public SavedAlbumState? FinishRun(
        Uri address, string? albumId, long? generation, bool photosLeftOut, bool videosLeftOut, bool videosCompleted = true)
    {
        var current = Load(address, albumId, generation);
        if (current == null || current.HasUnfinishedWork || current.ActiveRun is not { } run) return current;

        bool totalPhotosLeftOut = photosLeftOut || run.PhotosLeftOut;
        bool totalVideosLeftOut = videosLeftOut || run.VideosLeftOut;
        var imported = current.Imported != null
            ? new Dictionary<string, ImportDays>(current.Imported, StringComparer.Ordinal)
            : new Dictionary<string, ImportDays>(StringComparer.Ordinal);
        var before = imported.TryGetValue(run.SourceKey, out var existing) ? existing : new ImportDays();
        imported[run.SourceKey] = before.Finish(
            run,
            photosLeftOut: totalPhotosLeftOut,
            videosLeftOut: totalVideosLeftOut,
            videosDone: videosCompleted);
        var updated = current with { Imported = imported, ActiveRun = null };
        if (run.Member != null)
            updated = NoteFinishedReport(address, current, updated, run, null, totalPhotosLeftOut, totalVideosLeftOut, videosCompleted);
        Save(updated);
        return updated;
    }
}
