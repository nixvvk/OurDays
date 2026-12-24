using System.Globalization;
using System.IO;
using System.Windows;
using OurDays.Import;

namespace OurDays.Desktop;

// Where the next import begins on Windows, matching the Mac app's LastImport rules and wording.
public partial class MainWindow
{
    private DateOnly? libraryReadDay;
    private DateOnly? proposedLastImportStart;
    private DateOnly? otherExportStart;
    private DateOnly? ownStartDate;
    private bool hasOwnStartDate;
    private bool datesChosenByUser;
    private string? albumOverlapHint;

    /// What Send will cover. When the album does not take videos, only photos count.
    private string DatedMedia => VideosOnly ? MediaChoice.Videos : VideosReady ? MediaChoice.Both : MediaChoice.Photos;

    private string? CurrentSourceKey =>
        selection == null ? null : LastImport.SourceKey(selection.Library.Source, selection.Library.Root);

    private SavedAlbumState? LoadCurrentState()
    {
        if (selection == null || demo != null) return null;
        try { return store.Load(selection.Album.Address, selection.Album.Info.AlbumId, selection.Album.Info.Generation); }
        catch (Exception ex) when (ex is ImportProblem or IOException or UnauthorizedAccessException) { return null; }
    }

    private void ResetLastImportState()
    {
        libraryReadDay = null;
        proposedLastImportStart = null;
        otherExportStart = null;
        ownStartDate = null;
        hasOwnStartDate = false;
        datesChosenByUser = false;
        albumOverlapHint = null;
        StartDateHint.Text = "";
        StartDateHint.Visibility = Visibility.Collapsed;
        OtherExportNote.Text = "";
        OtherExportPanel.Visibility = Visibility.Collapsed;
    }

    /// Called after connecting or changing what to import. What the person chose for this import stays.
    private void ProposeStartDate(SavedAlbumState? prior = null, bool allowAlbumOverlap = false)
    {
        if (demo != null || selection == null || selection.Scans != null)
        {
            UpdateStartDateNotes();
            return;
        }
        if (datesChosenByUser)
        {
            UpdateStartDateNotes();
            return;
        }
        var saved = prior ?? LoadCurrentState();
        if (saved?.HasUnfinishedWork == true)
        {
            proposedLastImportStart = null;
            otherExportStart = null;
            albumOverlapHint = null;
            SyncStartDateControls();
            UpdateStartDateNotes(saved);
            return;
        }
        string sourceKey = CurrentSourceKey!;
        DateOnly? proposed = saved?.NextStart(sourceKey, DatedMedia);
        DateOnly? before = selection.StartDate;
        if (proposed is { } day)
        {
            if (!hasOwnStartDate)
            {
                ownStartDate = before;
                hasOwnStartDate = true;
            }
            selection.SetStartDate(day);
            if (before != null && day < before.Value) rulesChanged = true;
            proposedLastImportStart = day;
            otherExportStart = null;
            albumOverlapHint = null;
        }
        else
        {
            proposedLastImportStart = null;
            otherExportStart = saved?.OtherTakeoutDay(sourceKey, DatedMedia);
            if (hasOwnStartDate)
            {
                selection.SetStartDate(ownStartDate);
                if (ownStartDate == null || (before != null && ownStartDate.Value < before.Value)) rulesChanged = true;
                ownStartDate = null;
                hasOwnStartDate = false;
            }
            if (allowAlbumOverlap && selection.StartDate == null)
            {
                bool hasHistory = saved != null && (saved.HasImportedHistory || saved.HasUnfinishedWork);
                if (selection.Album.Info.SuggestedStartDate(hasHistory) is { } overlapDay)
                {
                    selection.SetStartDate(overlapDay);
                    albumOverlapHint = Strings.T(
                        $"This album has photos up to {selection.Album.Info.Newest}. Starting from {overlapDay:yyyy-MM-dd} keeps a 30-day overlap and skips older photos.",
                        $"В альбомі вже є фото до {selection.Album.Info.Newest}. Початок із {overlapDay:yyyy-MM-dd} залишає 30-денне перекриття й пропускає старіші фото.");
                }
                else
                {
                    albumOverlapHint = null;
                }
            }
            else if (selection.StartDate == null)
            {
                albumOverlapHint = null;
            }
        }
        SyncStartDateControls();
        UpdateStartDateNotes(saved);
    }

    private void RecordUserDateChoice(DateOnly? chosen)
    {
        if (selection == null) return;
        datesChosenByUser = true;
        hasOwnStartDate = false;
        ownStartDate = null;
        albumOverlapHint = null;
        selection.SetStartDate(chosen);
        rulesChanged = true;
        UpdateStartDateNotes();
        SaveChoices();
    }

    private void UseOtherExportDateClick(object sender, RoutedEventArgs e)
    {
        if (otherExportStart is not { } day || selection == null) return;
        otherExportStart = null;
        RecordUserDateChoice(day);
        SyncStartDateControls();
    }

    private static string FormatLongDay(DateOnly day) => Strings.T(
        day.ToString("d MMMM yyyy", CultureInfo.GetCultureInfo("en-GB")),
        day.ToString("d MMMM yyyy", CultureInfo.GetCultureInfo("uk-UA")));

    private void UpdateStartDateNotes(SavedAlbumState? knownState = null)
    {
        if (selection != null && demo == null && selection.Scans == null
            && proposedLastImportStart is { } day && selection.StartDate == day)
        {
            var saved = knownState ?? LoadCurrentState();
            string date = FormatLongDay(day);
            string first = DatedMedia switch
            {
                MediaChoice.Videos => Strings.T(
                    $"Your last import of videos went up to {date}. Videos that the album has are not sent twice. Choose an earlier date if older videos came to this computer later.",
                    $"Минулого разу ви імпортували відео до {date} включно. Відео, які вже є в альбомі, не надсилатимуться двічі. Виберіть ранішу дату, якщо старіші відео з’явилися на цьому комп’ютері пізніше."),
                MediaChoice.Both => Strings.T(
                    $"Your last import went up to {date}. Photos and videos that the album has are not sent twice. Choose an earlier date if older ones came to this computer later.",
                    $"Минулого разу ви імпортували фото й відео до {date} включно. Те, що вже є в альбомі, не надсилатиметься двічі. Виберіть ранішу дату, якщо старіші файли з’явилися на цьому комп’ютері пізніше."),
                _ => Strings.T(
                    $"Your last import went up to {date}. Photos that the album has are not sent twice. Choose an earlier date if older photos came to this computer later.",
                    $"Минулого разу ви імпортували фото до {date} включно. Фото, які вже є в альбомі, не надсилатимуться двічі. Виберіть ранішу дату, якщо старіші фото з’явилися на цьому комп’ютері пізніше.")
            };
            bool morePeople = DatedMedia != MediaChoice.Videos
                && saved != null
                && CurrentSourceKey is { } key
                && (saved.ImportedDaysFor(key).AllowsMore(selection.CurrentPeopleRules())
                    || (saved.Continued != null && saved.Continued.TryGetValue(key, out var cont) && cont.LeavesOut(selection)));
            StartDateHint.Text = morePeople
                ? first + "\n" + Strings.T(
                    "Since then you allowed photos of more people. To add their older photos too, untick the start date to include everything.",
                    "Відтоді ви дозволили фото більшої кількості людей. Щоб додати і їхні старіші фото, зніміть позначку початкової дати, щоб додати всі дати.")
                : first;
            StartDateHint.Visibility = Visibility.Visible;
            OtherExportPanel.Visibility = Visibility.Collapsed;
            return;
        }
        if (!string.IsNullOrEmpty(albumOverlapHint) && selection?.StartDate != null && selection.Scans == null)
        {
            StartDateHint.Text = albumOverlapHint;
            StartDateHint.Visibility = Visibility.Visible;
        }
        else
        {
            StartDateHint.Text = "";
            StartDateHint.Visibility = Visibility.Collapsed;
        }

        if (selection != null && demo == null && selection.Scans == null && !datesChosenByUser
            && otherExportStart is { } otherDay && selection.StartDate != otherDay)
        {
            string otherDate = FormatLongDay(otherDay);
            OtherExportNote.Text = Strings.T(
                $"Another export for this album went up to {otherDate}.",
                $"Інший експорт для цього альбому доходив до {otherDate} включно.");
            UseOtherExportDate.Content = Strings.T("Start there", "Почати звідти");
            OtherExportPanel.Visibility = Visibility.Visible;
        }
        else
        {
            OtherExportNote.Text = "";
            OtherExportPanel.Visibility = Visibility.Collapsed;
        }
    }

    private void BeginLastImportRun(Selection? videosReview)
    {
        if (demo != null || selection == null) return;
        SaveChoices();
        DateOnly readDay = libraryReadDay ?? LocalDay.Today();
        DateOnly? newest = selection.NewestCaptureDay(readDay, videosReview, includePhotos: !VideosOnly, includeVideos: VideosReady);
        var run = LastImportRun.Create(
            read: LocalDay.Format(readDay),
            newest: LocalDay.Format(newest),
            export: true,
            start: LocalDay.Format(selection.StartDate),
            end: null,
            media: DatedMedia,
            rules: selection.CurrentPeopleRules(),
            sourceKey: CurrentSourceKey!,
            photosLeftOut: selection.Library.HasUnreadableParts,
            videosLeftOut: (videosReview?.Library ?? videoLibrary)?.HasUnreadableParts == true,
            member: client.ConnectedMember,
            source: selection.Library.Source,
            libraryId: selection.Library.LibraryId(ProfileKey()),
            members: AlbumLibrary.ChosenMembersOf(selection),
            minimum: selection.Minimum);
        try
        {
            store.BeginRun(selection.Album.Address, selection.Album.Info.AlbumId, selection.Album.Info.Generation, run);
        }
        catch (Exception ex) when (ex is ImportProblem or IOException or UnauthorizedAccessException)
        {
            // Sending surfaces persistence errors directly.
        }
    }

    private void FinishLastImportRun(ImportOutcome sent)
    {
        if (demo != null || selection == null) return;
        bool photosLeftOut = sent.Photos is { } p
            && (p.Summary.UnresolvedFailures > 0 || p.Skipped.Length > 0 || p.Resume.DroppedDeleted > 0);
        bool videosLeftOut = sent.Videos is { } v
            && (v.Summary.UnresolvedFailures > 0 || v.Skipped.Length > 0 || v.Stopped != null);
        // Videos count as finished only when this import actually checked/covered videos (including 0 ready in range).
        bool videosCompleted = VideosReady;
        try
        {
            store.FinishRun(
                selection.Album.Address, selection.Album.Info.AlbumId, selection.Album.Info.Generation,
                photosLeftOut, videosLeftOut, videosCompleted);
            if (client.ConnectedMember != null && selection.Album.Info.AlbumId != null)
                _ = DeliverQueuedReportsInBackground(selection.Album.Address, selection.Album.Info.AlbumId);
        }
        catch (Exception ex) when (ex is ImportProblem or IOException or UnauthorizedAccessException)
        {
            // Keep send result visible even if writing the local day fails.
        }
    }
}
