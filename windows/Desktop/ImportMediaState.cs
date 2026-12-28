using System.Globalization;
using OurDays.Import;

namespace OurDays.Desktop;

public enum MediaCheckPhase
{
    None,
    ScanningVideos,
    CheckingVideos,
    CheckingPhotos,
    FamilySearch
}

/// Pure-C# state machine for the Windows Fluent Step 10 Media & Check pages and /api/import/look.
/// Kept beside ImportMediaView with zero WPF imports and compile-linked into windows/Checks
/// so media choices, date/rule summaries, auto video check, family search rules, single progress bar,
/// Stop-keeps-answers, and "Review selection now" are verified without opening a window.
public sealed class ImportMediaState
{
    public Selection? Selection { get; private set; }
    public Library? VideoLibrary { get; private set; }
    public VideoOffer? VideoOffer { get; private set; }

    public string MediaMode { get; private set; } = MediaChoice.Photos;
    public bool HasVideosInSource { get; private set; }
    public bool IncludeLongVideos { get; set; }
    public bool HasUnfinishedWork { get; private set; }
    public bool DatesExpanded { get; set; }
    public bool RulesExpanded { get; set; }
    public string? DateNote { get; set; }
    public DateOnly? OtherExportStart { get; set; }

    // Family search (/api/import/look) state.
    public bool ConnectedWithCode { get; private set; }
    public bool AlbumSupportsLook { get; private set; }
    public bool HasUnnamedPhotos { get; private set; }
    public bool FamilySearchLearning { get; private set; }
    public bool FamilySearchOn { get; private set; }
    public bool FamilySearchWaiting { get; private set; }
    public LookEnd? FamilySearchEnd { get; private set; }
    public DateTimeOffset? FamilySearchRetryAfterUtc { get; private set; }
    public int FamilySearchUnreadableCount { get; private set; }
    public int FamilySearchUnreadableHeicCount { get; private set; }
    public HashSet<string> FamilySearchSureIds { get; } = new(StringComparer.OrdinalIgnoreCase);
    public HashSet<string> FamilySearchUnsureIds { get; } = new(StringComparer.OrdinalIgnoreCase);

    // Active check progress (one single progress bar at a time — never combines overlapping phases).
    public bool IsChecking { get; private set; }
    public MediaCheckPhase CheckPhase { get; private set; } = MediaCheckPhase.None;
    public int CheckDone { get; private set; }
    public int CheckTotal { get; private set; }
    public bool PhotosReadyDuringCheck { get; private set; }
    public string? CheckError { get; set; }
    public bool BackgroundCheckContinuing { get; private set; }

    // Saved check answers that survive Stop and are reused when criteria stay unchanged.
    public int SavedAnswersCount { get; private set; }
    private string? savedCriteriaKey;

    public bool WantsVideos => MediaMode is MediaChoice.Videos or MediaChoice.Both;
    public bool VideosOnly => MediaMode == MediaChoice.Videos;
    public bool VideosSupported =>
        Selection != null
        && VideoOffer?.Limits != null
        && VideoChoice.Allowed(Selection);

    /// True only when connected with a code, album supports /api/import/look, not learning,
    /// not Videos-only, there are eligible unnamed photos, and at least one person is wanted.
    public bool CanOfferFamilySearch =>
        Selection != null
        && ConnectedWithCode
        && AlbumSupportsLook
        && !VideosOnly
        && !HasUnfinishedWork
        && !FamilySearchLearning
        && HasUnnamedPhotos
        && LookFor.From(Selection).Members.Length > 0;

    public bool FamilySearchEnabled => CanOfferFamilySearch && FamilySearchOn;

    public bool ShowFamilySearchLearningNote =>
        Selection != null
        && ConnectedWithCode
        && AlbumSupportsLook
        && !VideosOnly
        && !HasUnfinishedWork
        && FamilySearchLearning
        && HasUnnamedPhotos;

    public bool ShowFamilySearchNeedsCodeNote =>
        Selection != null
        && !ConnectedWithCode
        && AlbumSupportsLook
        && !VideosOnly
        && !HasUnfinishedWork
        && HasUnnamedPhotos;

    /// A folder or export with videos needs no question before videos are inspected.
    public bool NeedsAutoVideoLookup =>
        WantsVideos
        && HasVideosInSource
        && !HasUnfinishedWork
        && (VideoOffer == null || (VideoOffer.Limits != null && VideoLibrary == null));

    /// "Review selection now" is available while a long family search runs and photo rules are ready.
    public bool CanReviewNow =>
        IsChecking
        && CheckPhase == MediaCheckPhase.FamilySearch
        && PhotosReadyDuringCheck;

    public bool IsIndeterminate => CheckTotal <= 0;

    public int StepNumber => IsChecking ? 5 : 4;

    public void Attach(
        Selection selection,
        string preferredMedia,
        bool hasVideosInSource,
        VideoOffer? offer = null,
        Library? videoLibrary = null,
        bool includeLongVideos = false,
        bool hasUnfinishedWork = false)
    {
        ArgumentNullException.ThrowIfNull(selection);
        Selection = selection;
        AlbumSupportsLook = selection.Album.Info.UnlabelledImport && selection.Album.Info.People == 1;
        HasVideosInSource = hasVideosInSource || videoLibrary?.Photos.Count > 0;
        VideoOffer = offer;
        VideoLibrary = videoLibrary;
        IncludeLongVideos = includeLongVideos;
        HasUnfinishedWork = hasUnfinishedWork;

        if (hasUnfinishedWork)
            MediaMode = MediaChoice.Photos;
        else if (selection.Library.Photos.Count == 0 && HasVideosInSource)
            MediaMode = MediaChoice.Videos;
        else if (!HasVideosInSource && preferredMedia != MediaChoice.Videos)
            MediaMode = MediaChoice.Photos;
        else
            MediaMode = preferredMedia is MediaChoice.Photos or MediaChoice.Videos or MediaChoice.Both
                ? preferredMedia
                : MediaChoice.Both;

        InvalidateSavedAnswersIfCriteriaChanged();
    }

    public void ConfigureFamilySearch(
        bool connectedWithCode,
        SavedAlbumState? saved,
        bool hasUnnamedPhotos,
        bool learning = false)
    {
        ConnectedWithCode = connectedWithCode;
        HasUnnamedPhotos = hasUnnamedPhotos;
        FamilySearchLearning = learning;
        FamilySearchOn = connectedWithCode && SavedSearchMemory.EffectiveOn(saved);
        if (!connectedWithCode || learning)
            FamilySearchWaiting = false;
    }

    public void SetFamilySearchLearning(bool learning)
    {
        FamilySearchLearning = learning;
        if (learning)
        {
            FamilySearchEnd = LookEnd.Learning;
            FamilySearchWaiting = false;
        }
        else if (FamilySearchEnd == LookEnd.Learning)
        {
            FamilySearchEnd = null;
        }
    }

    public void SetFamilySearchOn(bool on)
    {
        FamilySearchOn = on;
        if (on && FamilySearchEnd == LookEnd.Stopped)
            FamilySearchEnd = null;
        CheckError = null;
    }

    public void ApplyLookProgress(LookProgress progress)
    {
        FamilySearchWaiting = progress.Waiting;
        UpdateProgress(MediaCheckPhase.FamilySearch, progress.Done, progress.All, photosReady: true);
    }

    public void ApplyLookResult(LookResult result)
    {
        FamilySearchWaiting = false;
        FamilySearchEnd = result.End;
        FamilySearchRetryAfterUtc = result.RetryAfterUtc;
        FamilySearchUnreadableCount = result.UnreadableCount;
        FamilySearchUnreadableHeicCount = result.UnreadableHeicCount;
        FamilySearchSureIds.Clear();
        foreach (string id in result.Family) FamilySearchSureIds.Add(id);
        FamilySearchUnsureIds.Clear();
        foreach (string id in result.Unsure) FamilySearchUnsureIds.Add(id);
        if (result.Progress.Done > SavedAnswersCount)
        {
            SavedAnswersCount = result.Progress.Done;
            savedCriteriaKey = CurrentCriteriaKey();
        }
        if (result.End == LookEnd.Learning)
            FamilySearchLearning = true;
    }

    public void UpdateVideos(VideoOffer? offer, Library? videoLibrary, Selection? updatedSelection = null)
    {
        VideoOffer = offer;
        VideoLibrary = videoLibrary;
        if (updatedSelection != null) Selection = updatedSelection;
        if (videoLibrary?.Photos.Count > 0) HasVideosInSource = true;
    }

    public bool SetMediaMode(string mode)
    {
        if (HasUnfinishedWork || IsChecking) return false;
        if (mode is not (MediaChoice.Photos or MediaChoice.Videos or MediaChoice.Both)) return false;
        if (string.Equals(MediaMode, mode, StringComparison.Ordinal)) return false;
        MediaMode = mode;
        CheckError = null;
        InvalidateSavedAnswersIfCriteriaChanged();
        return true;
    }

    public void NotifyCriteriaChanged()
    {
        CheckError = null;
        InvalidateSavedAnswersIfCriteriaChanged();
    }

    public void BeginCheck(MediaCheckPhase phase, int total = 0, bool photosReady = false)
    {
        InvalidateSavedAnswersIfCriteriaChanged();
        IsChecking = true;
        BackgroundCheckContinuing = false;
        CheckPhase = phase;
        CheckDone = phase == MediaCheckPhase.FamilySearch ? Math.Min(SavedAnswersCount, Math.Max(0, total)) : 0;
        CheckTotal = Math.Max(0, total);
        PhotosReadyDuringCheck = photosReady;
        FamilySearchWaiting = false;
        CheckError = null;
    }

    public void UpdateProgress(MediaCheckPhase phase, int done, int total, bool? photosReady = null)
    {
        if (!IsChecking && !BackgroundCheckContinuing) return;
        CheckPhase = phase;
        CheckTotal = Math.Max(0, total);
        CheckDone = CheckTotal > 0 ? Math.Clamp(done, 0, CheckTotal) : Math.Max(0, done);
        if (photosReady.HasValue) PhotosReadyDuringCheck = photosReady.Value;
        if (phase == MediaCheckPhase.FamilySearch && done > SavedAnswersCount)
        {
            SavedAnswersCount = done;
            savedCriteriaKey = CurrentCriteriaKey();
        }
    }

    /// Stopping a check returns to Media while keeping every user choice and saved check answer.
    public void StopCheck()
    {
        if (!IsChecking) return;
        IsChecking = false;
        BackgroundCheckContinuing = false;
        CheckPhase = MediaCheckPhase.None;
        PhotosReadyDuringCheck = false;
        FamilySearchWaiting = false;
    }

    public void FinishCheck(string? error = null)
    {
        IsChecking = false;
        BackgroundCheckContinuing = false;
        CheckPhase = MediaCheckPhase.None;
        PhotosReadyDuringCheck = false;
        FamilySearchWaiting = false;
        CheckError = error;
    }

    /// Leaves the checking screen for Preview while preserving the live background search and answers.
    public bool ReviewSelectionNow()
    {
        if (!CanReviewNow) return false;
        IsChecking = false;
        BackgroundCheckContinuing = true;
        return true;
    }

    public void Clear()
    {
        Selection = null;
        VideoLibrary = null;
        VideoOffer = null;
        MediaMode = MediaChoice.Photos;
        HasVideosInSource = false;
        IncludeLongVideos = false;
        HasUnfinishedWork = false;
        DatesExpanded = false;
        RulesExpanded = false;
        DateNote = null;
        OtherExportStart = null;
        ConnectedWithCode = false;
        AlbumSupportsLook = false;
        HasUnnamedPhotos = false;
        FamilySearchLearning = false;
        FamilySearchOn = false;
        FamilySearchWaiting = false;
        FamilySearchEnd = null;
        FamilySearchRetryAfterUtc = null;
        FamilySearchUnreadableCount = 0;
        FamilySearchUnreadableHeicCount = 0;
        FamilySearchSureIds.Clear();
        FamilySearchUnsureIds.Clear();
        IsChecking = false;
        BackgroundCheckContinuing = false;
        CheckPhase = MediaCheckPhase.None;
        CheckDone = 0;
        CheckTotal = 0;
        PhotosReadyDuringCheck = false;
        CheckError = null;
        SavedAnswersCount = 0;
        savedCriteriaKey = null;
    }

    public string CurrentCriteriaKey()
    {
        if (Selection == null) return "";
        string rules = string.Join(";", Selection.Rules.Values
            .OrderBy(r => r.Label, StringComparer.Ordinal)
            .Select(r => $"{r.Label}:{(r.KeepOut ? "X" : r.Include?.Id ?? "")}:{(r.WithOthers ? "1" : "0")}"));
        return $"{MediaMode}|{Selection.StartDate?.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture) ?? "all"}|{Selection.Minimum}|{Selection.IncludePets}|{Selection.IncludeArchived}|{IncludeLongVideos}|{Selection.IncludeUnlabelled}|{rules}";
    }

    private void InvalidateSavedAnswersIfCriteriaChanged()
    {
        string key = CurrentCriteriaKey();
        if (savedCriteriaKey != null && !string.Equals(savedCriteriaKey, key, StringComparison.Ordinal))
        {
            SavedAnswersCount = 0;
            savedCriteriaKey = null;
            FamilySearchSureIds.Clear();
            FamilySearchUnsureIds.Clear();
            FamilySearchEnd = null;
            FamilySearchRetryAfterUtc = null;
            FamilySearchUnreadableCount = 0;
            FamilySearchUnreadableHeicCount = 0;
        }
    }

    public string? FamilySearchNotice(bool? uk = null)
    {
        bool isUk = ImportEntryState.IsUkrainian(uk);
        var parts = new List<string>();
        if (FamilySearchEnd is { } end && end != LookEnd.Finished)
        {
            string sentence = FamilyLookRunner.EndSentence(end, FamilySearchRetryAfterUtc, isUk);
            if (!string.IsNullOrWhiteSpace(sentence))
            {
                int found = FamilySearchSureIds.Count + FamilySearchUnsureIds.Count;
                if (found > 0 && end is LookEnd.Silent or LookEnd.Broken or LookEnd.Tomorrow or LookEnd.Stopped)
                {
                    string count = ImportEntryState.FormatCount(found, uk);
                    string kept = found == 1
                        ? ImportEntryState.T(uk, "1 match kept so far.", "Збережено 1 збіг.")
                        : ImportEntryState.T(uk, $"{count} matches kept so far.", $"Збережено збігів: {count}.");
                    parts.Add($"{sentence} {kept}");
                }
                else
                {
                    parts.Add(sentence);
                }
            }
        }
        string unreadable = FamilyLookRunner.UnreadableSentence(FamilySearchUnreadableCount, FamilySearchUnreadableHeicCount, isUk);
        if (!string.IsNullOrWhiteSpace(unreadable))
            parts.Add(unreadable);
        return parts.Count > 0 ? string.Join(" ", parts) : null;
    }

    public string MediaChoiceTitle(bool? uk = null) => MediaMode switch
    {
        MediaChoice.Videos => ImportEntryState.T(uk, "Videos only", "Лише відео"),
        MediaChoice.Both => ImportEntryState.T(uk, "Photos and videos", "Фото й відео"),
        _ => ImportEntryState.T(uk, "Photos only", "Лише фото")
    };

    public string DatesTitle(bool? uk = null)
    {
        if (Selection?.StartDate is not { } day)
            return ImportEntryState.T(uk, "All years", "Усі роки");
        string formatted = ImportEntryState.IsUkrainian(uk)
            ? day.ToString("d MMMM yyyy", CultureInfo.GetCultureInfo("uk-UA"))
            : day.ToString("d MMMM yyyy", CultureInfo.GetCultureInfo("en-GB"));
        return ImportEntryState.T(uk, $"From {formatted}", $"Із {formatted}");
    }

    public string DatesSubtitle(bool? uk = null)
    {
        if (!string.IsNullOrWhiteSpace(DateNote)) return DateNote!;
        if (Selection?.StartDate != null)
            return ImportEntryState.T(uk, "Older items are skipped.", "Старіші матеріали буде пропущено.");
        return Selection?.Library.IsTakeout == true
            ? ImportEntryState.T(uk, "Entire Takeout export", "Увесь експорт Takeout")
            : ImportEntryState.T(uk, "Entire photo folder", "Уся папка з фото");
    }

    public string PeopleRulesSummary(bool? uk = null)
    {
        if (Selection == null) return "";
        if (Selection.Rules.Count == 0)
        {
            return Selection.Minimum == 2
                ? ImportEntryState.T(uk, "No people labels · At least two per photo", "Без підписів людей · Принаймні двоє на фото")
                : ImportEntryState.T(uk, "No people labels", "Без підписів людей");
        }
        int family = 0, relatives = 0, pets = 0, other = 0, keptOut = 0;
        var seenMembers = new HashSet<string>(StringComparer.Ordinal);
        foreach (var rule in Selection.Rules.Values)
        {
            if (rule.KeepOut) { keptOut++; continue; }
            if (rule.Include == null || !seenMembers.Add(rule.Include.Id)) continue;
            switch (rule.Include.EffectiveGroup)
            {
                case "family": family++; break;
                case "relatives": relatives++; break;
                case "pets": pets++; break;
                default: other++; break;
            }
        }

        var parts = new List<string>();
        if (family > 0)
            parts.Add(family == 1
                ? ImportEntryState.T(uk, "1 family member", "Родина · 1")
                : ImportEntryState.T(uk, $"{family} family members", $"Родина · {family}"));
        if (relatives > 0)
            parts.Add(relatives == 1
                ? ImportEntryState.T(uk, "1 relative", "Родичі · 1")
                : ImportEntryState.T(uk, $"{relatives} relatives", $"Родичі · {relatives}"));
        if (pets > 0)
            parts.Add(pets == 1
                ? ImportEntryState.T(uk, "1 pet", "Улюбленці · 1")
                : ImportEntryState.T(uk, $"{pets} pets", $"Улюбленці · {pets}"));
        if (other > 0)
            parts.Add(ImportEntryState.T(uk, $"{other} included", $"Додано · {other}"));
        if (keptOut > 0)
            parts.Add(ImportEntryState.T(uk, $"{keptOut} kept out", $"Виключено · {keptOut}"));
        if (Selection.Minimum == 2)
            parts.Add(ImportEntryState.T(uk, "At least two", "Принаймні двоє"));
        return parts.Count > 0
            ? string.Join(" · ", parts)
            : ImportEntryState.T(uk, "No one included yet", "Поки нікого не додано");
    }

    public string CheckingPageTitle(bool? uk = null) => VideosOnly
        ? ImportEntryState.T(uk, "Checking videos", "Перевіряємо відео")
        : WantsVideos && VideosSupported
            ? ImportEntryState.T(uk, "Checking photos and videos", "Перевіряємо фото й відео")
            : ImportEntryState.T(uk, "Checking photos", "Перевіряємо фото");

    public string CheckingStatusTitle(bool? uk = null)
    {
        if (CheckTotal > 0)
        {
            int done = Math.Min(CheckDone, CheckTotal);
            string doneText = ImportEntryState.FormatCount(done, uk);
            string totalText = ImportEntryState.FormatCount(CheckTotal, uk);
            return ImportEntryState.T(uk,
                $"{doneText} of {totalText} items checked",
                $"Перевірено {doneText} із {totalText}");
        }
        return CheckPhase switch
        {
            MediaCheckPhase.ScanningVideos => ImportEntryState.T(uk, "Checking local videos", "Перевіряємо локальні відео"),
            MediaCheckPhase.CheckingVideos => ImportEntryState.T(uk, "Checking video sizes and availability", "Перевіряємо розміри й доступність відео"),
            MediaCheckPhase.FamilySearch => ImportEntryState.T(uk, "Checking photos without names", "Перевіряємо фото без імен"),
            _ => ImportEntryState.T(uk, "Checking your selection", "Перевіряємо вибір")
        };
    }

    public string CheckingStatusDetail(bool? uk = null) => CheckPhase switch
    {
        MediaCheckPhase.FamilySearch when FamilySearchWaiting => ImportEntryState.T(uk,
            "The album is busy right now. Waiting a moment before continuing.",
            "Альбом зараз зайнятий. Зачекаємо хвилинку перед продовженням."),
        MediaCheckPhase.FamilySearch => ImportEntryState.T(uk,
            "Looking for your family in photos without names.",
            "Шукаємо вашу родину на фото без імен."),
        MediaCheckPhase.ScanningVideos or MediaCheckPhase.CheckingVideos => ImportEntryState.T(uk,
            "Checking file sizes, dates and availability.",
            "Перевіряємо розміри файлів, дати й доступність."),
        _ => ImportEntryState.T(uk,
            "Applying your people rules and dates.",
            "Застосовуємо правила для людей і дати.")
    };

    public string WhyTakesTimeDetail(bool? uk = null) => CheckPhase switch
    {
        MediaCheckPhase.FamilySearch => ImportEntryState.T(uk,
            "The album compares each photo without names with your family. Only small copies are sent and none are kept.",
            "Альбом порівнює кожне фото без імен із вашою родиною. Надсилаються лише малі копії, і жодна з них не зберігається."),
        MediaCheckPhase.ScanningVideos or MediaCheckPhase.CheckingVideos => ImportEntryState.T(uk,
            "Reading large videos and compressed files can take several minutes.",
            "Читання великих відео й стиснених файлів може потребувати кількох хвилин."),
        _ => ImportEntryState.T(uk,
            "Reading large folders and compressed exports can take a moment.",
            "Читання великих папок і стиснених експортів може потребувати трохи часу.")
    };

    public string? VideoAvailabilityWarning(bool? uk = null)
    {
        if (!WantsVideos || Selection == null || VideoOffer == null || VideosSupported) return null;
        string why = VideoOffer switch
        {
            { Limits: null, Unavailable: { } reason } => reason,
            { Limits: null } => ImportEntryState.T(uk,
                "This album does not take videos yet. Update the album to Preview 5, then connect again.",
                "Цей альбом ще не приймає відео. Оновіть альбом до Preview 5, а потім під’єднайтеся знову."),
            _ when Selection.Minimum == 2 => ImportEntryState.T(uk,
                "This album cannot apply “At least two” to videos. Choose “At least one”.",
                "Цей альбом не може застосувати правило «Принаймні дві» до відео. Виберіть «Принаймні одна»."),
            _ => ImportEntryState.T(uk,
                "Connect to an album that supports these video rules.",
                "Під’єднайте альбом із підтримкою цих правил для відео.")
        };
        return VideosOnly
            ? why
            : why + " " + ImportEntryState.T(uk, "Until then, only photos can be sent.", "До того часу можна надіслати лише фото.");
    }

    public string? BlockedReason(bool? uk = null)
    {
        if (Selection == null)
            return ImportEntryState.T(uk, "Choose a folder first.", "Спершу виберіть папку.");
        if (Selection.ConflictingRuleMembers().Length > 0)
            return ImportEntryState.T(uk,
                "Check the number of people in People and rules.",
                "Перевірте кількість людей у розділі «Люди й правила».");
        if (VideosOnly)
        {
            if (VideoOffer != null && !VideosSupported)
                return VideoAvailabilityWarning(uk);
            if (!HasVideosInSource && VideoLibrary is { Photos.Count: 0 })
                return ImportEntryState.T(uk, "No videos were found in this folder.", "У цій папці не знайдено відео.");
            return null;
        }
        if (Selection.Rules.Count > 0
            && !Selection.Rules.Values.Any(r => !r.KeepOut && r.Include != null)
            && !Selection.IncludeUnlabelled)
        {
            return ImportEntryState.T(uk,
                "Check the number of people in People and rules.",
                "Перевірте кількість людей у розділі «Люди й правила».");
        }
        return null;
    }
}
