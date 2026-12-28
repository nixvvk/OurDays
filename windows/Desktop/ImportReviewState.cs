using OurDays.Import;

namespace OurDays.Desktop;

public enum ReviewItemKind
{
    NamedPhoto,
    SureMatch,
    UnsureMatch,
    Video
}

public sealed record ReviewItem(
    string Id,
    Photo Photo,
    ReviewItemKind Kind,
    bool DefaultTicked)
{
    public bool IsVideo => Kind == ReviewItemKind.Video;
    public bool IsSearchMatch => Kind is ReviewItemKind.SureMatch or ReviewItemKind.UnsureMatch;
}

/// Pure-C# state machine for the Windows Fluent Step 11 unified Review grid and Large view.
/// Kept beside ImportReviewView with zero WPF imports and compile-linked into windows/Checks
/// so one-grid assembly, sure-ticked / unsure-unticked defaults, toggling, large-view navigation,
/// and non-disruptive tail-append from "Review selection now" are verified without a window.
public sealed class ImportReviewState
{
    public const double MinTileWidth = 160;
    public const double MaxTileWidth = 320;
    public const double DefaultTileWidth = 218;

    private readonly List<ReviewItem> items = [];
    private readonly Dictionary<string, int> indexById = new(StringComparer.OrdinalIgnoreCase);
    private readonly HashSet<string> tickedIds = new(StringComparer.OrdinalIgnoreCase);
    private readonly HashSet<string> untickedByUser = new(StringComparer.OrdinalIgnoreCase);
    private readonly HashSet<string> tickedUnsureByUser = new(StringComparer.OrdinalIgnoreCase);

    public IReadOnlyList<ReviewItem> Items => items;
    public string AlbumName { get; private set; } = "";
    public string DatesSummary { get; private set; } = "";
    public double TileWidth { get; set; } = DefaultTileWidth;
    public int? LargeIndex { get; private set; }
    public string? SearchNotice { get; set; }
    public bool LiveSearchRunning { get; private set; }
    public int LiveSearchDone { get; private set; }
    public int LiveSearchTotal { get; private set; }
    public int LiveAddedCount { get; private set; }

    public bool IsLargeOpen => LargeIndex is { } idx && idx >= 0 && idx < items.Count;
    public ReviewItem? CurrentLargeItem => IsLargeOpen ? items[LargeIndex!.Value] : null;

    public int SelectedPhotoCount => items.Count(i => !i.IsVideo && tickedIds.Contains(i.Id));
    public int SelectedVideoCount => items.Count(i => i.IsVideo && tickedIds.Contains(i.Id));
    public int SelectedTotalCount => tickedIds.Count;
    public int UnsureTotalCount => items.Count(i => i.Kind == ReviewItemKind.UnsureMatch);
    public int UnsureRemainingCount => items.Count(i => i.Kind == ReviewItemKind.UnsureMatch && !tickedIds.Contains(i.Id));

    public IReadOnlySet<string> TickedIds => tickedIds;
    public IReadOnlySet<string> UntickedByUser => untickedByUser;
    public IReadOnlySet<string> TickedUnsureByUser => tickedUnsureByUser;

    public bool IsTicked(string id) => tickedIds.Contains(id);

    /// Populates the unified grid from named/selected photos, family search matches (sure ticked, unsure unticked),
    /// and ready videos. Preserves saved unticked omissions and previously ticked unsure matches.
    public void Load(
        string albumName,
        string datesSummary,
        Selection selection,
        IReadOnlySet<string> sureMatchRelatives,
        IReadOnlySet<string> unsureMatchRelatives,
        IReadOnlyList<Photo>? readyVideos = null,
        SavedAlbumState? saved = null,
        bool liveSearchRunning = false,
        int liveSearchDone = 0,
        int liveSearchTotal = 0,
        string? searchNotice = null)
    {
        ArgumentNullException.ThrowIfNull(selection);
        items.Clear();
        indexById.Clear();
        tickedIds.Clear();
        untickedByUser.Clear();
        tickedUnsureByUser.Clear();
        LargeIndex = null;
        LiveAddedCount = 0;

        AlbumName = albumName;
        DatesSummary = datesSummary;
        LiveSearchRunning = liveSearchRunning;
        LiveSearchDone = Math.Max(0, liveSearchDone);
        LiveSearchTotal = Math.Max(0, liveSearchTotal);
        SearchNotice = searchNotice;

        var savedUnticked = SavedSearchMemory.UntickedSet(saved);
        foreach (string rel in selection.UntickedRelatives)
            savedUnticked.Add(rel);
        foreach (string rel in savedUnticked)
            untickedByUser.Add(rel);

        var savedTickedUnsure = new HashSet<string>(saved?.Search?.Ticked ?? [], StringComparer.OrdinalIgnoreCase);

        var photosByRel = selection.Library.Photos.ToDictionary(p => p.Relative, StringComparer.OrdinalIgnoreCase);

        // 1. Named / already-selected photos from Selection (ticked unless user unticked).
        foreach (var photo in selection.Library.Photos)
        {
            if (selection.Get(photo) == null) continue;
            if (sureMatchRelatives.Contains(photo.Relative) || unsureMatchRelatives.Contains(photo.Relative)) continue;
            AddItemInternal(new ReviewItem(photo.Relative, photo, ReviewItemKind.NamedPhoto, DefaultTicked: true),
                ticked: !savedUnticked.Contains(photo.Relative));
        }

        // 2. Sure family matches from /api/import/look (ticked by default unless unticked by user).
        foreach (string rel in sureMatchRelatives.OrderBy(r => r, StringComparer.OrdinalIgnoreCase))
        {
            if (!photosByRel.TryGetValue(rel, out var photo)) continue;
            if (selection.IsBlocked(photo)) continue;
            bool ticked = !savedUnticked.Contains(rel);
            AddItemInternal(new ReviewItem(rel, photo, ReviewItemKind.SureMatch, DefaultTicked: true), ticked);
        }

        // 3. Unsure family matches from /api/import/look (NOT ticked by default unless user explicitly ticked).
        foreach (string rel in unsureMatchRelatives.OrderBy(r => r, StringComparer.OrdinalIgnoreCase))
        {
            if (!photosByRel.TryGetValue(rel, out var photo)) continue;
            if (selection.IsBlocked(photo)) continue;
            bool ticked = !savedUnticked.Contains(rel) && savedTickedUnsure.Contains(rel);
            if (ticked) tickedUnsureByUser.Add(rel);
            AddItemInternal(new ReviewItem(rel, photo, ReviewItemKind.UnsureMatch, DefaultTicked: false), ticked);
        }

        // 4. Ready videos (ticked by default unless unticked).
        if (readyVideos != null)
        {
            foreach (var video in readyVideos)
            {
                string id = VideoKey(video.Relative);
                bool ticked = !savedUnticked.Contains(id);
                AddItemInternal(new ReviewItem(id, video, ReviewItemKind.Video, DefaultTicked: true), ticked);
            }
        }
    }

    public static string VideoKey(string relative) => "video:" + relative;

    private bool AddItemInternal(ReviewItem item, bool ticked)
    {
        if (indexById.ContainsKey(item.Id)) return false;
        indexById[item.Id] = items.Count;
        items.Add(item);
        if (ticked) tickedIds.Add(item.Id);
        return true;
    }

    /// Appends newly discovered matches from a background "Review selection now" search strictly at the end
    /// of the grid so existing indices, scroll position, and any open Large preview NEVER move.
    public IReadOnlyList<ReviewItem> AppendLiveMatches(
        Selection selection,
        IEnumerable<string> sureRelatives,
        IEnumerable<string> unsureRelatives)
    {
        var photosByRel = selection.Library.Photos.ToDictionary(p => p.Relative, StringComparer.OrdinalIgnoreCase);
        var added = new List<ReviewItem>();

        foreach (string rel in sureRelatives.OrderBy(r => r, StringComparer.OrdinalIgnoreCase))
        {
            if (indexById.ContainsKey(rel) || !photosByRel.TryGetValue(rel, out var photo)) continue;
            if (selection.IsBlocked(photo)) continue;
            bool ticked = !untickedByUser.Contains(rel);
            var item = new ReviewItem(rel, photo, ReviewItemKind.SureMatch, DefaultTicked: true);
            if (AddItemInternal(item, ticked))
            {
                added.Add(item);
                LiveAddedCount++;
            }
        }

        foreach (string rel in unsureRelatives.OrderBy(r => r, StringComparer.OrdinalIgnoreCase))
        {
            if (indexById.ContainsKey(rel) || !photosByRel.TryGetValue(rel, out var photo)) continue;
            if (selection.IsBlocked(photo)) continue;
            bool ticked = !untickedByUser.Contains(rel) && tickedUnsureByUser.Contains(rel);
            var item = new ReviewItem(rel, photo, ReviewItemKind.UnsureMatch, DefaultTicked: false);
            if (AddItemInternal(item, ticked))
            {
                added.Add(item);
                LiveAddedCount++;
            }
        }

        return added;
    }

    public void UpdateLiveSearchStatus(bool running, int done, int total, string? notice = null)
    {
        LiveSearchRunning = running;
        LiveSearchDone = Math.Max(0, done);
        LiveSearchTotal = Math.Max(0, total);
        if (notice != null || !running)
            SearchNotice = notice;
    }

    public bool SetTicked(string id, bool ticked)
    {
        if (!indexById.TryGetValue(id, out int idx)) return false;
        var item = items[idx];
        bool wasTicked = tickedIds.Contains(id);
        if (wasTicked == ticked) return false;

        if (ticked)
        {
            tickedIds.Add(id);
            untickedByUser.Remove(id);
            if (item.Kind == ReviewItemKind.UnsureMatch)
                tickedUnsureByUser.Add(id);
        }
        else
        {
            tickedIds.Remove(id);
            if (item.Kind == ReviewItemKind.UnsureMatch)
                tickedUnsureByUser.Remove(id);
            else
                untickedByUser.Add(id);
        }
        return true;
    }

    public bool ToggleTicked(string id) => SetTicked(id, !IsTicked(id));

    public bool OpenLarge(string id)
    {
        if (!indexById.TryGetValue(id, out int idx)) return false;
        LargeIndex = idx;
        return true;
    }

    public bool MoveLarge(int delta)
    {
        if (!IsLargeOpen) return false;
        int next = LargeIndex!.Value + delta;
        if (next < 0 || next >= items.Count) return false;
        LargeIndex = next;
        return true;
    }

    public void CloseLarge() => LargeIndex = null;

    public void Clear()
    {
        items.Clear();
        indexById.Clear();
        tickedIds.Clear();
        untickedByUser.Clear();
        tickedUnsureByUser.Clear();
        LargeIndex = null;
        AlbumName = "";
        DatesSummary = "";
        SearchNotice = null;
        LiveSearchRunning = false;
        LiveSearchDone = 0;
        LiveSearchTotal = 0;
        LiveAddedCount = 0;
    }

    public string HeadingText(bool? uk = null)
    {
        int selected = SelectedTotalCount;
        int unsure = UnsureRemainingCount;
        string selStr = ImportEntryState.FormatCount(selected, uk);
        if (unsure > 0 && selected > 0)
        {
            string unsStr = ImportEntryState.FormatCount(unsure, uk);
            return ImportEntryState.T(uk,
                $"{selStr} ready, {unsStr} to review",
                $"{selStr} з родиною, ще {unsStr} варто переглянути");
        }
        if (items.Count == 0)
            return ImportEntryState.T(uk, "Nothing to send yet", "Поки що немає що надсилати");
        return ImportEntryState.T(uk, $"Selected · {selStr}", $"Вибрано · {selStr}");
    }

    public string SubtitleText(bool? uk = null)
    {
        string prefix = string.IsNullOrWhiteSpace(AlbumName)
            ? DatesSummary
            : string.IsNullOrWhiteSpace(DatesSummary) ? AlbumName : $"{AlbumName} · {DatesSummary}";
        string hint = ImportEntryState.T(uk,
            "Click a picture to enlarge it. Untick anything you want to leave out.",
            "Натисніть фото, щоб збільшити його. Зніміть позначку з того, що хочете пропустити.");
        return string.IsNullOrWhiteSpace(prefix) ? hint : $"{prefix} · {hint}";
    }

    public string SendButtonText(bool? uk = null)
    {
        int photos = SelectedPhotoCount;
        int videos = SelectedVideoCount;
        if (photos > 0 && videos > 0)
        {
            string total = ImportEntryState.FormatCount(photos + videos, uk);
            return ImportEntryState.T(uk, $"Send {total} items", $"Надіслати {total}");
        }
        if (videos > 0)
        {
            string v = ImportEntryState.FormatCount(videos, uk);
            return videos == 1
                ? ImportEntryState.T(uk, "Send 1 video", "Надіслати 1 відео")
                : ImportEntryState.T(uk, $"Send {v} videos", $"Надіслати {v} відео");
        }
        if (photos == 0)
            return ImportEntryState.T(uk, "Send to album", "Надіслати в альбом");
        string p = ImportEntryState.FormatCount(photos, uk);
        return photos == 1
            ? ImportEntryState.T(uk, "Send 1 photo", "Надіслати 1 фото")
            : ImportEntryState.T(uk, $"Send {p} photos", $"Надіслати {p} фото");
    }

    public string FooterGuidanceText(bool? uk = null)
    {
        int unsure = UnsureRemainingCount;
        if (unsure > 0)
        {
            string u = ImportEntryState.FormatCount(unsure, uk);
            return unsure == 1
                ? ImportEntryState.T(uk, "1 possible match is not ticked.", "1 можливий збіг не позначено.")
                : ImportEntryState.T(uk, $"{u} possible matches are not ticked.", $"Не позначено можливих збігів: {u}.");
        }
        if (SelectedTotalCount == 0)
            return ImportEntryState.T(uk, "Tick at least one item to send.", "Позначте хоча б один матеріал для надсилання.");
        return ImportEntryState.T(uk, "Nothing is sent until you press Send.", "Нічого не надсилається, доки ви не натиснете «Надіслати».");
    }

    public string? LiveBannerText(bool? uk = null)
    {
        if (LiveSearchRunning)
        {
            if (LiveSearchTotal > 0)
            {
                string done = ImportEntryState.FormatCount(Math.Min(LiveSearchDone, LiveSearchTotal), uk);
                string total = ImportEntryState.FormatCount(LiveSearchTotal, uk);
                string added = LiveAddedCount > 0
                    ? ImportEntryState.T(uk,
                        $" · {ImportEntryState.FormatCount(LiveAddedCount, uk)} added to the end of the grid",
                        $" · додано в кінець сітки: {ImportEntryState.FormatCount(LiveAddedCount, uk)}")
                    : "";
                return ImportEntryState.T(uk,
                    $"Still searching photos without names · {done} of {total} checked{added}",
                    $"Пошук фото без імен триває · перевірено {done} із {total}{added}");
            }
            return ImportEntryState.T(uk,
                "Still searching photos without names. New matches appear at the end of the grid.",
                "Пошук фото без імен триває. Нові збіги з’являться в кінці сітки.");
        }
        return SearchNotice;
    }

    public static string? BadgeText(ReviewItemKind kind, bool? uk = null) => kind switch
    {
        ReviewItemKind.SureMatch => ImportEntryState.T(uk, "Family match", "Збіг із родиною"),
        ReviewItemKind.UnsureMatch => ImportEntryState.T(uk, "Possible match", "Можливий збіг"),
        ReviewItemKind.Video => ImportEntryState.T(uk, "Video", "Відео"),
        _ => null
    };

    public string LargePositionText(bool? uk = null)
    {
        if (!IsLargeOpen) return "";
        string pos = ImportEntryState.FormatCount(LargeIndex!.Value + 1, uk);
        string total = ImportEntryState.FormatCount(items.Count, uk);
        string sel = ImportEntryState.FormatCount(SelectedTotalCount, uk);
        return ImportEntryState.T(uk, $"{pos} of {total} · {sel} selected", $"{pos} із {total} · Вибрано {sel}");
    }
}
