using System.Globalization;
using System.Text.RegularExpressions;
using OurDays.Import;

namespace OurDays.Desktop;

public enum SendPhase
{
    Uploading,
    BackgroundHandoff,
    Paused,
    Finished,
    HandedOffClosed
}

/// Pure-C# state machine for the Step 12 Fluent Sending, Background Handoff, Paused, and Finished pages.
/// Enforces two strict Card 150 rules:
/// 1. "You can close this window" is shown ONLY when all files have reached the album AND no videos remain to send.
/// 2. Stop is never the primary action (enforced in the view and verified by tests).
public sealed partial class ImportSendState
{
    [GeneratedRegex(@"(?:Sending photo|Resuming batch · photo)\s+([\d,.\s\u00A0]+)\s+of\s+([\d,.\s\u00A0]+)", RegexOptions.IgnoreCase)]
    private static partial Regex PhotoProgressPattern();

    [GeneratedRegex(@"Album checking (?:photos|resumed batch)\s*·\s*([\d,.\s\u00A0]+)\s+of\s+([\d,.\s\u00A0]+)", RegexOptions.IgnoreCase)]
    private static partial Regex AlbumCheckPattern();

    public SendPhase Phase { get; private set; } = SendPhase.Uploading;
    public string AlbumName { get; private set; } = "";
    public string SourceDisplayName { get; private set; } = "";
    public string DatesSummary { get; private set; } = "";
    public int PlannedPhotos { get; private set; }
    public int PlannedVideos { get; private set; }
    public int AlreadyKnownBeforeSend { get; private set; }
    public int TotalPlanned => PlannedPhotos + PlannedVideos;

    public int SentCount { get; private set; }
    public int TotalCount { get; private set; }
    public double ProgressPercent { get; private set; }
    public bool IsIndeterminate { get; private set; } = true;
    public string StatusHeadline { get; private set; } = "";
    public string StatusDetail { get; private set; } = "";
    public string? RetryNotice { get; private set; }
    public bool HasRemainingVideos { get; private set; }
    public bool HandedOff { get; private set; }
    public bool AnyArrivedInAlbum { get; private set; }

    // Background server processing state (only after files have reached the album).
    public bool TrackingProcessing { get; private set; }
    public int BgTotal { get; private set; }
    public int BgChecked { get; private set; }
    public int BgAdded { get; private set; }
    public int BgAlready { get; private set; }
    public int BgWaiting { get; private set; }
    public int BgFailed { get; private set; }
    public int? BgSecondsRemaining { get; private set; }
    public IReadOnlyList<ProcessingStage> Stages { get; private set; } = [];

    // Paused / Finished state.
    public string? PauseMessage { get; private set; }
    public bool IsProcessingOnAlbumResume { get; private set; }
    public bool CanReturnToReview { get; private set; }
    public int AddedPhotos { get; private set; }
    public int AddedVideos { get; private set; }
    public int WaitingPhotos { get; private set; }
    public int WaitingVideos { get; private set; }
    public int AlreadyPhotos { get; private set; }
    public int AlreadyVideos { get; private set; }
    public int FailedPhotos { get; private set; }
    public int FailedVideos { get; private set; }
    public int RefusedPhotos { get; private set; }
    public int RefusedVideos { get; private set; }
    public string? SkippedNote { get; private set; }
    public string? ResumeNote { get; private set; }
    public string? EarlierRunNote { get; private set; }
    public string? Warning { get; private set; }

    public int AddedTotal => AddedPhotos + AddedVideos;
    public int WaitingTotal => WaitingPhotos + WaitingVideos;
    public int AlreadyTotal => AlreadyPhotos + AlreadyVideos;
    public int FailedTotal => FailedPhotos + FailedVideos;
    public int RefusedTotal => RefusedPhotos + RefusedVideos;
    public int AccountedTotal => AddedTotal + WaitingTotal + AlreadyTotal + FailedTotal;

    /// Card 150 rule: "You can close this window" ONLY when all selected files have reached the album
    /// and no videos remain to upload on this PC (or the import is already finished/handed off).
    public bool CanCloseWindow =>
        Phase is SendPhase.Finished or SendPhase.HandedOffClosed
        || (Phase == SendPhase.BackgroundHandoff && HandedOff && !HasRemainingVideos);

    /// Show "Your first photos are ready" only once something has actually reached the album.
    public bool ShowFirstPhotosReadyCard =>
        AnyArrivedInAlbum || BgAdded > 0 || (HandedOff && BgTotal > 0);

    public bool NeedsAttention =>
        FailedTotal > 0
        || !string.IsNullOrWhiteSpace(SkippedNote)
        || !string.IsNullOrWhiteSpace(Warning);

    public void Clear()
    {
        Phase = SendPhase.Uploading;
        AlbumName = "";
        SourceDisplayName = "";
        DatesSummary = "";
        PlannedPhotos = PlannedVideos = AlreadyKnownBeforeSend = 0;
        SentCount = TotalCount = 0;
        ProgressPercent = 0;
        IsIndeterminate = true;
        StatusHeadline = StatusDetail = "";
        RetryNotice = null;
        HasRemainingVideos = HandedOff = AnyArrivedInAlbum = false;
        TrackingProcessing = false;
        BgTotal = BgChecked = BgAdded = BgAlready = BgWaiting = BgFailed = 0;
        BgSecondsRemaining = null;
        Stages = [];
        PauseMessage = null;
        IsProcessingOnAlbumResume = CanReturnToReview = false;
        AddedPhotos = AddedVideos = WaitingPhotos = WaitingVideos = 0;
        AlreadyPhotos = AlreadyVideos = FailedPhotos = FailedVideos = 0;
        RefusedPhotos = RefusedVideos = 0;
        SkippedNote = ResumeNote = EarlierRunNote = Warning = null;
    }

    public void BeginUpload(
        string albumName,
        string sourceDisplayName,
        string datesSummary,
        int plannedPhotos,
        int plannedVideos,
        int alreadyKnown = 0,
        bool? uk = null)
    {
        Clear();
        AlbumName = albumName;
        SourceDisplayName = sourceDisplayName;
        DatesSummary = datesSummary;
        PlannedPhotos = Math.Max(0, plannedPhotos);
        PlannedVideos = Math.Max(0, plannedVideos);
        AlreadyKnownBeforeSend = Math.Max(0, alreadyKnown);
        TotalCount = TotalPlanned;
        HasRemainingVideos = PlannedVideos > 0;
        Phase = SendPhase.Uploading;
        IsIndeterminate = true;
        StatusHeadline = ImportEntryState.T(uk, "Preparing your import…", "Готуємо імпорт…");
        StatusDetail = SendingDetailText(uk);
    }

    public void BeginFollowBackground(
        string albumName,
        string sourceDisplayName,
        int receivedCount,
        bool? uk = null)
    {
        Clear();
        AlbumName = albumName;
        SourceDisplayName = sourceDisplayName;
        BgTotal = Math.Max(0, receivedCount);
        HasRemainingVideos = false;
        HandedOff = true;
        AnyArrivedInAlbum = receivedCount > 0;
        Phase = SendPhase.BackgroundHandoff;
        IsIndeterminate = true;
        StatusHeadline = ImportEntryState.T(uk, "Checking import progress…", "Перевіряємо стан імпорту…");
    }

    public void MarkBytesUploaded()
    {
        AnyArrivedInAlbum = true;
    }

    public void ApplyProgressText(string rawProgress, bool? uk = null, Func<string, string>? translate = null)
    {
        if (string.IsNullOrWhiteSpace(rawProgress)) return;
        if (Phase is SendPhase.Finished or SendPhase.HandedOffClosed) return;

        string Translate(string text) => translate != null ? translate(text) : TranslateKnownProgress(text, uk);

        if (rawProgress.Contains("Connection interrupted", StringComparison.OrdinalIgnoreCase))
        {
            RetryNotice = Translate(rawProgress);
            return;
        }
        RetryNotice = null;

        var mPhoto = PhotoProgressPattern().Match(rawProgress);
        if (mPhoto.Success && TryParseCount(mPhoto.Groups[1].Value, out int done) && TryParseCount(mPhoto.Groups[2].Value, out int total))
        {
            SentCount = done;
            TotalCount = Math.Max(total, TotalPlanned);
            IsIndeterminate = false;
            ProgressPercent = TotalCount > 0 ? Math.Clamp(100.0 * SentCount / TotalCount, 0, 100) : 0;
            if (done > 0) AnyArrivedInAlbum = true;
            StatusHeadline = SentOfTotalText(SentCount, TotalCount, uk);
            StatusDetail = SendingDetailText(uk);
            return;
        }

        var mCheck = AlbumCheckPattern().Match(rawProgress);
        if (mCheck.Success && TryParseCount(mCheck.Groups[1].Value, out int checkedDone) && TryParseCount(mCheck.Groups[2].Value, out int checkedTotal))
        {
            SentCount = checkedDone;
            TotalCount = Math.Max(checkedTotal, TotalPlanned);
            IsIndeterminate = false;
            ProgressPercent = TotalCount > 0 ? Math.Clamp(100.0 * SentCount / TotalCount, 0, 100) : 0;
            if (checkedDone > 0) AnyArrivedInAlbum = true;
            StatusHeadline = Translate(rawProgress);
            StatusDetail = SendingDetailText(uk);
            return;
        }

        StatusHeadline = Translate(rawProgress);
        StatusDetail = SendingDetailText(uk);
    }

    public void ApplyVideoProgress(VideoProgress p, bool? uk = null)
    {
        if (Phase is SendPhase.Finished or SendPhase.HandedOffClosed) return;

        // Videos are still uploading on this PC — never claim the window can be closed yet.
        HasRemainingVideos = true;
        HandedOff = false;
        Phase = SendPhase.Uploading;

        if (p.Step == VideoStep.Waiting)
        {
            RetryNotice = ImportEntryState.T(uk,
                "Connection interrupted. We’ll continue automatically when it is back.",
                "Зв’язок перервано. Продовжимо автоматично, щойно він відновиться.");
            return;
        }
        RetryNotice = null;

        if (p.Step == VideoStep.Sending && p.Sent > 0)
            AnyArrivedInAlbum = true;

        string which = ImportEntryState.T(uk,
            $"Video {ImportEntryState.FormatCount(p.Item, false)} of {ImportEntryState.FormatCount(p.Total, false)}",
            $"Відео {ImportEntryState.FormatCount(p.Item, true)} із {ImportEntryState.FormatCount(p.Total, true)}");

        if (p.Step == VideoStep.Sending && p.Bytes > 0)
        {
            IsIndeterminate = false;
            ProgressPercent = Math.Clamp(100.0 * p.Sent / p.Bytes, 0, 100);
            StatusHeadline = which + $" · {FormatBytes(p.Sent, uk)} / {FormatBytes(p.Bytes, uk)}";
            StatusDetail = ImportEntryState.T(uk, "Sending videos to your album.", "Надсилаємо відео до вашого альбому.");
        }
        else if (p.Step == VideoStep.Checking)
        {
            IsIndeterminate = true;
            StatusHeadline = ImportEntryState.T(uk, "Checking local videos…", "Перевіряємо локальні відео…");
            StatusDetail = ImportEntryState.T(uk, "Videos go one at a time.", "Відео надсилаються по одному.");
        }
        else if (p.Step == VideoStep.Preparing)
        {
            IsIndeterminate = true;
            StatusHeadline = which + ImportEntryState.T(uk, " · preparing", " · готуємо");
            StatusDetail = ImportEntryState.T(uk, "Videos go one at a time.", "Відео надсилаються по одному.");
        }
        else
        {
            IsIndeterminate = true;
            StatusHeadline = ImportEntryState.T(uk, "The album is checking your videos…", "Альбом перевіряє відео…");
            StatusDetail = ImportEntryState.T(uk, "Keep this window open until all videos finish.", "Не закривайте вікно, доки не завершаться всі відео.");
        }
    }

    public void ApplyBackgroundProgress(BackgroundRunProgress bg)
    {
        if (Phase is SendPhase.Finished or SendPhase.HandedOffClosed) return;
        RetryNotice = null;

        // ImportRun only delivers BackgroundRunProgress on our caller channel once videos are done
        // (or when there are no videos). If we were sending videos, a HandedOff report means videos are done.
        if (bg.HandedOff)
            HasRemainingVideos = false;

        HandedOff = bg.HandedOff;
        TrackingProcessing = bg.TrackingProcessing;
        BgTotal = bg.Total;
        BgChecked = bg.Checked;
        BgAdded = bg.Added;
        BgAlready = bg.AlreadyInAlbum;
        BgWaiting = bg.Waiting;
        BgFailed = bg.Failed;
        BgSecondsRemaining = bg.SecondsRemaining;
        Stages = bg.Stages;
        if (bg.HandedOff && bg.Total > 0)
            AnyArrivedInAlbum = true;

        if (bg.HandedOff && !HasRemainingVideos)
            Phase = SendPhase.BackgroundHandoff;
    }

    public void Pause(string message, bool processingOnAlbum, bool canReturnToReview)
    {
        Phase = SendPhase.Paused;
        PauseMessage = message;
        IsProcessingOnAlbumResume = processingOnAlbum;
        CanReturnToReview = canReturnToReview && !processingOnAlbum;
        RetryNotice = null;
    }

    public void FinishHandedOffClosed()
    {
        Phase = SendPhase.HandedOffClosed;
        HandedOff = true;
        HasRemainingVideos = false;
        RetryNotice = null;
    }

    public void FinishWithOutcome(
        ImportOutcome outcome,
        int disputedCount = 0,
        bool? uk = null,
        Func<string, string>? translateProblem = null)
    {
        bool isUk = ImportEntryState.IsUkrainian(uk);
        Phase = SendPhase.Finished;
        HasRemainingVideos = false;
        RetryNotice = null;

        var ps = outcome.Photos?.Summary;
        var vs = outcome.Videos?.Summary;
        AddedPhotos = ps?.Added ?? 0;
        AlreadyPhotos = ps?.AlreadyInAlbum ?? 0;
        WaitingPhotos = ps?.Waiting ?? 0;
        FailedPhotos = ps?.Failed ?? 0;
        RefusedPhotos = ps?.Refused ?? 0;

        AddedVideos = vs?.Added ?? 0;
        AlreadyVideos = vs?.AlreadyInAlbum ?? 0;
        WaitingVideos = vs?.Waiting ?? 0;
        FailedVideos = vs?.Failed ?? 0;
        RefusedVideos = vs?.Refused ?? 0;

        var skipped = new List<SkippedFile>();
        if (outcome.Photos != null) skipped.AddRange(outcome.Photos.Skipped);
        if (outcome.Videos != null) skipped.AddRange(outcome.Videos.Skipped);
        string skippedText = SkippedReport.Format(skipped, isUk);
        if (disputedCount > 0)
        {
            string disp = ImportEntryState.T(uk,
                $"{ImportEntryState.FormatCount(disputedCount, false)} need separate review on the album.",
                $"Потребують окремої перевірки в альбомі: {ImportEntryState.FormatCount(disputedCount, true)}.");
            skippedText = string.IsNullOrEmpty(skippedText) ? disp : skippedText + "\n" + disp;
        }
        SkippedNote = string.IsNullOrEmpty(skippedText) ? null : skippedText;

        string resumeText = outcome.Photos?.Resume.Note(isUk) ?? "";
        ResumeNote = string.IsNullOrEmpty(resumeText) ? null : resumeText;

        if (outcome.Photos?.EarlierRun is { } prev)
        {
            EarlierRunNote = ImportEntryState.T(uk,
                $"Earlier background import finished: {ImportEntryState.FormatCount(prev.Added, false)} added · {ImportEntryState.FormatCount(prev.AlreadyInAlbum, false)} already in album · {ImportEntryState.FormatCount(prev.Waiting, false)} waiting · {ImportEntryState.FormatCount(prev.Failed, false)} failed.",
                $"Попередній фоновий імпорт завершено: додано {ImportEntryState.FormatCount(prev.Added, true)} · уже в альбомі {ImportEntryState.FormatCount(prev.AlreadyInAlbum, true)} · очікує {ImportEntryState.FormatCount(prev.Waiting, true)} · помилок {ImportEntryState.FormatCount(prev.Failed, true)}.");
        }
        else
        {
            EarlierRunNote = null;
        }

        string? rawWarn = outcome.Photos?.Warning ?? outcome.Videos?.Warning ?? outcome.Videos?.Stopped;
        Warning = string.IsNullOrWhiteSpace(rawWarn) ? null : (translateProblem != null ? translateProblem(rawWarn) : rawWarn);
    }

    private static string TranslateKnownProgress(string raw, bool? uk)
    {
        if (!ImportEntryState.IsUkrainian(uk)) return raw;
        if (raw.StartsWith("Checking the folder", StringComparison.OrdinalIgnoreCase)) return "Перевіряємо зміни в папці…";
        if (raw.StartsWith("Checking for earlier", StringComparison.OrdinalIgnoreCase)) return "Перевіряємо попередні імпорти…";
        if (raw.StartsWith("Checking the export", StringComparison.OrdinalIgnoreCase)) return "Перевіряємо частини експорту…";
        if (raw.StartsWith("Handing batch", StringComparison.OrdinalIgnoreCase)) return "Передаємо партію в чергу альбому…";
        if (raw.StartsWith("Connection interrupted", StringComparison.OrdinalIgnoreCase)) return "Зв’язок перервано — повторюємо спробу…";
        return raw;
    }

    public string HeadingText(bool? uk = null) => Phase switch
    {
        SendPhase.Uploading => ImportEntryState.T(uk,
            string.IsNullOrWhiteSpace(AlbumName) ? "Sending to your album" : $"Sending to {AlbumName}",
            string.IsNullOrWhiteSpace(AlbumName) ? "Надсилання до альбому" : $"Надсилання до альбому «{AlbumName}»"),
        SendPhase.BackgroundHandoff => ImportEntryState.T(uk,
            "Your files have reached the album",
            "Ваші файли надійшли до альбому"),
        SendPhase.HandedOffClosed => ImportEntryState.T(uk,
            "Files handed off to the album",
            "Файли передано в альбом"),
        SendPhase.Paused => IsProcessingOnAlbumResume
            ? ImportEntryState.T(uk, "Check the album’s progress", "Перевірте стан імпорту в альбомі")
            : ImportEntryState.T(uk, "Your import paused", "Імпорт призупинено"),
        SendPhase.Finished => NeedsAttention
            ? ImportEntryState.T(uk, "Some items need attention", "Деякі матеріали потребують уваги")
            : ImportEntryState.T(uk, "Your import is complete", "Імпорт завершено"),
        _ => ""
    };

    public string SubtitleText(bool? uk = null)
    {
        switch (Phase)
        {
            case SendPhase.Uploading:
            {
                var parts = new List<string>();
                if (!string.IsNullOrWhiteSpace(SourceDisplayName)) parts.Add(SourceDisplayName);
                if (!string.IsNullOrWhiteSpace(DatesSummary)) parts.Add(DatesSummary);
                if (AlreadyKnownBeforeSend > 0)
                {
                    parts.Add(ImportEntryState.T(uk,
                        $"{ImportEntryState.FormatCount(AlreadyKnownBeforeSend, false)} items already in the album",
                        $"Уже в альбомі: {ImportEntryState.FormatCount(AlreadyKnownBeforeSend, true)}"));
                }
                return string.Join(" · ", parts);
            }
            case SendPhase.BackgroundHandoff:
            {
                var parts = new List<string>();
                if (!string.IsNullOrWhiteSpace(AlbumName)) parts.Add(AlbumName);
                if (BgTotal > 0)
                {
                    parts.Add(ImportEntryState.T(uk,
                        $"{ImportEntryState.FormatCount(BgTotal, false)} received",
                        $"Отримано: {ImportEntryState.FormatCount(BgTotal, true)}"));
                }
                if (BgAlready > 0)
                {
                    parts.Add(ImportEntryState.T(uk,
                        $"{ImportEntryState.FormatCount(BgAlready, false)} already in the album",
                        $"Уже в альбомі: {ImportEntryState.FormatCount(BgAlready, true)}"));
                }
                return string.Join(" · ", parts);
            }
            case SendPhase.HandedOffClosed:
                return ImportEntryState.T(uk,
                    "Safe to close — the album will finish organizing in the background.",
                    "Можна закрити програму — альбом завершить упорядкування у фоновому режимі.");
            case SendPhase.Paused:
                return PauseMessage ?? ImportEntryState.T(uk,
                    "Your choices are saved. You can resume where you left off.",
                    "Ваш вибір збережено. Можна продовжити з місця зупинки.");
            case SendPhase.Finished:
            {
                var parts = new List<string>();
                if (!string.IsNullOrWhiteSpace(AlbumName)) parts.Add(AlbumName);
                string countNote = NeedsAttention
                    ? ImportEntryState.T(uk,
                        $"{ImportEntryState.FormatCount(AccountedTotal, false)} items checked",
                        $"Перевірено матеріалів: {ImportEntryState.FormatCount(AccountedTotal, true)}")
                    : ImportEntryState.T(uk,
                        $"All {ImportEntryState.FormatCount(AccountedTotal, false)} items accounted for",
                        $"Усі матеріали ({ImportEntryState.FormatCount(AccountedTotal, true)}) опрацьовано");
                parts.Add(countNote);
                return string.Join(" · ", parts);
            }
            default:
                return "";
        }
    }

    public string SectionHeadingText(bool? uk = null)
    {
        if (Phase == SendPhase.Uploading)
        {
            if (BgSecondsRemaining is int sec && sec > 0)
            {
                int mins = Math.Max(1, (int)Math.Ceiling(sec / 60d));
                return ImportEntryState.T(uk,
                    mins == 1 ? "About 1 minute left" : $"About {ImportEntryState.FormatCount(mins, false)} minutes left",
                    $"Залишилося близько {ImportEntryState.FormatCount(mins, true)} хв");
            }
            return string.IsNullOrWhiteSpace(SourceDisplayName)
                ? ImportEntryState.T(uk, "Sending", "Надсилання")
                : SourceDisplayName;
        }
        if (Phase == SendPhase.BackgroundHandoff)
        {
            string baseLabel = PlannedVideos > 0
                ? ImportEntryState.T(uk, "Organizing photos and videos", "Упорядковуємо фото й відео")
                : ImportEntryState.T(uk, "Organizing photos", "Упорядковуємо фото");
            if (BgSecondsRemaining is int sec && sec > 0)
            {
                int mins = Math.Max(1, (int)Math.Ceiling(sec / 60d));
                return baseLabel + " · " + ImportEntryState.T(uk,
                    mins == 1 ? "about 1 min left" : $"about {ImportEntryState.FormatCount(mins, false)} min left",
                    $"близько {ImportEntryState.FormatCount(mins, true)} хв");
            }
            return baseLabel;
        }
        return SourceDisplayName;
    }

    public string AddedCardTitle(bool? uk = null) => ImportEntryState.T(uk,
        $"{ImportEntryState.FormatCount(AddedTotal, false)} added to the album",
        $"Додано до альбому: {ImportEntryState.FormatCount(AddedTotal, true)}");

    public string AddedCardSubtitle(bool? uk = null)
    {
        if (AddedPhotos > 0 && AddedVideos > 0)
        {
            return ImportEntryState.T(uk,
                $"{ImportEntryState.FormatCount(AddedPhotos, false)} photos and {ImportEntryState.FormatCount(AddedVideos, false)} videos are ready to view.",
                $"Готові до перегляду: {ImportEntryState.FormatCount(AddedPhotos, true)} фото й {ImportEntryState.FormatCount(AddedVideos, true)} відео.");
        }
        if (AddedVideos > 0)
        {
            return ImportEntryState.T(uk,
                AddedVideos == 1 ? "1 video is ready to view." : $"{ImportEntryState.FormatCount(AddedVideos, false)} videos are ready to view.",
                $"Готові до перегляду відео: {ImportEntryState.FormatCount(AddedVideos, true)}.");
        }
        if (AddedPhotos > 0)
        {
            return ImportEntryState.T(uk,
                AddedPhotos == 1 ? "1 photo is ready to view." : $"{ImportEntryState.FormatCount(AddedPhotos, false)} photos are ready to view.",
                $"Готові до перегляду фото: {ImportEntryState.FormatCount(AddedPhotos, true)}.");
        }
        return ImportEntryState.T(uk,
            "No new items needed to be added.",
            "Нових матеріалів для додавання не було.");
    }

    public string WaitingCardTitle(bool? uk = null) => ImportEntryState.T(uk,
        $"{ImportEntryState.FormatCount(WaitingTotal, false)} need a look",
        $"Потребують перегляду: {ImportEntryState.FormatCount(WaitingTotal, true)}");

    public string WaitingCardSubtitle(bool? uk = null)
    {
        if (WaitingPhotos > 0 && WaitingVideos > 0)
        {
            return ImportEntryState.T(uk,
                "Photos wait in Sort imports and videos below them, in “Videos to check”.",
                "Фото чекають у «Розібрати імпорт», а відео нижче — у «Відео для перевірки».");
        }
        if (WaitingVideos > 0)
        {
            return ImportEntryState.T(uk,
                "Videos are private in “Videos to check” until an administrator adds them.",
                "Відео залишаються приватними у «Відео для перевірки», доки адміністратор не додасть їх.");
        }
        return ImportEntryState.T(uk,
            "Held privately in Sort imports until reviewed.",
            "Зберігаються приватно в розділі «Розібрати імпорт» до перегляду.");
    }

    public string ReviewWaitingButtonText(bool? uk = null) => ImportEntryState.T(uk,
        $"Review {ImportEntryState.FormatCount(WaitingTotal, false)}",
        $"Переглянути {ImportEntryState.FormatCount(WaitingTotal, true)}");

    public string AlreadyCardTitle(bool? uk = null) => ImportEntryState.T(uk,
        $"{ImportEntryState.FormatCount(AlreadyTotal, false)} already in the album",
        $"Уже в альбомі: {ImportEntryState.FormatCount(AlreadyTotal, true)}");

    public string AlreadyCardSubtitle(bool? uk = null) => ImportEntryState.T(uk,
        "We skipped these items to avoid duplicates.",
        "Ми пропустили ці файли, щоб уникнути повторів.");

    public string AttentionDetailsText(bool? uk = null)
    {
        var lines = new List<string>();
        if (FailedTotal > 0)
        {
            lines.Add(ImportEntryState.T(uk,
                $"Could not add {ImportEntryState.FormatCount(FailedTotal, false)} items.",
                $"Не вдалося додати матеріалів: {ImportEntryState.FormatCount(FailedTotal, true)}."));
            if (RefusedTotal > 0)
            {
                lines.Add(ImportEntryState.T(uk,
                    $"The album refused {ImportEntryState.FormatCount(RefusedTotal, false)} of these files. Sending the same version again won’t help.",
                    $"Альбом відхилив стільки файлів: {ImportEntryState.FormatCount(RefusedTotal, true)}. Повторне надсилання тієї самої версії не допоможе."));
            }
            else
            {
                lines.Add(ImportEntryState.T(uk,
                    "Check missing dates or unreadable files before trying again.",
                    "Перевірте відсутні дати або пошкоджені файли перед повторною спробою."));
            }
        }
        if (!string.IsNullOrWhiteSpace(SkippedNote)) lines.Add(SkippedNote);
        if (!string.IsNullOrWhiteSpace(ResumeNote)) lines.Add(ResumeNote);
        if (!string.IsNullOrWhiteSpace(EarlierRunNote)) lines.Add(EarlierRunNote);
        if (!string.IsNullOrWhiteSpace(Warning)) lines.Add(Warning);
        return string.Join("\n", lines);
    }

    private string SendingDetailText(bool? uk)
    {
        if (PlannedPhotos > 0 && PlannedVideos > 0)
            return ImportEntryState.T(uk, "Sending photos and videos to your album.", "Надсилаємо фото й відео до вашого альбому.");
        if (PlannedVideos > 0)
            return ImportEntryState.T(uk, "Sending videos to your album.", "Надсилаємо відео до вашого альбому.");
        return ImportEntryState.T(uk, "Sending photos to your album.", "Надсилаємо фото до вашого альбому.");
    }

    private static string SentOfTotalText(int done, int total, bool? uk) => ImportEntryState.T(uk,
        $"{ImportEntryState.FormatCount(done, false)} of {ImportEntryState.FormatCount(total, false)} items sent",
        $"Надіслано {ImportEntryState.FormatCount(done, true)} із {ImportEntryState.FormatCount(total, true)}");

    private static string FormatBytes(long bytes, bool? uk) => bytes >= 1_000_000_000
        ? ImportEntryState.T(uk, $"{bytes / 1e9:N1} GB", $"{bytes / 1e9:N1} ГБ")
        : ImportEntryState.T(uk, $"{bytes / 1e6:N0} MB", $"{bytes / 1e6:N0} МБ");

    private static bool TryParseCount(string raw, out int value)
    {
        string digits = new(raw.Where(char.IsDigit).ToArray());
        return int.TryParse(digits, NumberStyles.None, CultureInfo.InvariantCulture, out value);
    }
}
