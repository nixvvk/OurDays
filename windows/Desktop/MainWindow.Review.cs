using System.IO;
using OurDays.Import;

namespace OurDays.Desktop;

/// Wires the Step 11 Fluent unified Review grid & Large preview (ImportReviewView + ImportReviewState)
/// into MainWindow, including live tail-append from "Review selection now" without moving scroll.
public partial class MainWindow
{
    private ImportReviewState? reviewState;
    private ImportReviewView? reviewView;

    internal ImportReviewState? ReviewState => reviewState;
    internal ImportReviewView? ReviewView => reviewView;

    private void InitNewReviewUi()
    {
        if (entryState == null || entryView == null) return;
        reviewState = new ImportReviewState();
        reviewView = new ImportReviewView(entryState, reviewState)
        {
            BuildLabel = ImportEntryView.BuildLabel
        };
        reviewView.ItemTickChanged += OnReviewItemTickChanged;
        reviewView.SendRequested += OnReviewSendRequested;
        reviewView.BackRequested += OnReviewBackRequested;
        reviewView.UseClassicRequested += OnEntryUseClassic;
    }

    private void AttachReviewGrid()
    {
        if (reviewState == null || reviewView == null || selection == null) return;
        var saved = LoadCurrentSavedAlbum();
        Photo[]? readyVideos = mediaState?.WantsVideos == true && videoChoice != null
            ? videoChoice.Review.Library.Photos.Where(p => videoChoice.Review.Get(p) != null).ToArray()
            : null;

        IReadOnlySet<string> sureIds = mediaState?.FamilySearchSureIds ?? (IReadOnlySet<string>)new HashSet<string>();
        IReadOnlySet<string> unsureIds = mediaState?.FamilySearchUnsureIds ?? (IReadOnlySet<string>)new HashSet<string>();

        reviewState.Load(
            albumName: selection.Album.Info.Album,
            datesSummary: mediaState?.DatesTitle() ?? "",
            selection: selection,
            sureMatchRelatives: sureIds,
            unsureMatchRelatives: unsureIds,
            readyVideos: readyVideos,
            saved: saved,
            liveSearchRunning: mediaState?.BackgroundCheckContinuing == true,
            liveSearchDone: mediaState?.CheckDone ?? 0,
            liveSearchTotal: mediaState?.CheckTotal ?? 0,
            searchNotice: mediaState?.FamilySearchNotice());

        ApplyReviewTicksToSelection();
        reviewView.RebuildGrid();
    }

    private void ApplyReviewTicksToSelection()
    {
        if (reviewState == null || selection == null) return;
        foreach (var item in reviewState.Items)
        {
            bool ticked = reviewState.IsTicked(item.Id);
            if (item.IsVideo)
            {
                if (videoChoice == null) continue;
                if (!ticked) videoChoice.Review.Remove(item.Photo);
                else if (videoChoice.Review.Get(item.Photo) == null && videoChoice.Review.AllowsUnlabelled)
                    videoChoice.Review.AssignUnlabelled(item.Photo, null);
                continue;
            }
            if (item.IsSearchMatch)
            {
                if (ticked && selection.AllowsUnlabelled)
                    selection.AssignUnlabelled(item.Photo, null);
                else if (!ticked && selection.Get(item.Photo) != null)
                    selection.Remove(item.Photo);
            }
        }
    }

    private void OnReviewItemTickChanged(string id, bool ticked)
    {
        if (reviewState == null || selection == null) return;
        var item = reviewState.Items.FirstOrDefault(i => string.Equals(i.Id, id, StringComparison.OrdinalIgnoreCase));
        if (item == null) return;

        if (item.IsVideo)
        {
            if (videoChoice != null)
            {
                if (ticked && videoChoice.Review.AllowsUnlabelled)
                    videoChoice.Review.AssignUnlabelled(item.Photo, null);
                else if (!ticked)
                    videoChoice.Review.Remove(item.Photo);
            }
            SaveReviewChoices();
            return;
        }

        if (ticked)
        {
            if (item.Kind == ReviewItemKind.NamedPhoto && item.Photo.Data.People.Length > 0)
            {
                var members = item.Photo.Data.People
                    .Select(label => selection.Rules.TryGetValue(label, out var r) && !r.KeepOut ? r.Include : null)
                    .OfType<Member>()
                    .DistinctBy(m => m.Id, StringComparer.Ordinal)
                    .ToArray();
                if (members.Length > 0)
                    selection.Assign(item.Photo, members, null);
                else if (selection.AllowsUnlabelled)
                    selection.AssignUnlabelled(item.Photo, null);
            }
            else if (selection.AllowsUnlabelled)
            {
                selection.AssignUnlabelled(item.Photo, null);
            }
        }
        else
        {
            selection.Remove(item.Photo);
        }

        SaveReviewChoices();
    }

    private void SaveReviewChoices()
    {
        if (selection == null || reviewState == null || demo != null) return;
        try
        {
            var existing = store.Load(selection.Album.Address, selection.Album.Info.AlbumId, selection.Album.Info.Generation);
            var exported = selection.ExportState(existing).WithSendsFor(client.ConnectedMember, selection.Album.Info);

            // Merge ticked unsure matches and video unticks cleanly into SavedSearchMemory.
            var tickedItems = reviewState.Items.Where(i => reviewState.IsTicked(i.Id)).Select(i => i.Id);
            var untickedItems = reviewState.UntickedByUser;
            var synced = SavedSearchMemory.SyncUnticked(exported.Search, untickedItems, tickedItems) ?? new SavedSearchMemory();
            string[]? tickedUnsure = reviewState.TickedUnsureByUser.Count > 0
                ? reviewState.TickedUnsureByUser.OrderBy(r => r, StringComparer.OrdinalIgnoreCase).ToArray()
                : null;

            store.Save(exported with
            {
                Media = wantedMedia,
                LeftOutApps = SavedApps,
                OwnStartDate = hasOwnStartDate ? LocalDay.Format(ownStartDate) : null,
                HasOwnStartDate = hasOwnStartDate,
                Search = synced with { Ticked = tickedUnsure }
            });
        }
        catch (Exception ex) when (ex is ImportProblem or IOException or UnauthorizedAccessException)
        {
        }
    }

    internal void AppendLiveLookAnswersToReview(Dictionary<string, LookAnswer> noted)
    {
        if (mediaState == null || selection == null) return;
        var newSure = new List<string>();
        var newUnsure = new List<string>();
        foreach (var (rel, ans) in noted)
        {
            if (ans == LookAnswer.Family)
            {
                mediaState.FamilySearchSureIds.Add(rel);
                newSure.Add(rel);
            }
            else if (ans == LookAnswer.Unsure)
            {
                mediaState.FamilySearchUnsureIds.Add(rel);
                newUnsure.Add(rel);
            }
        }

        if (entryState?.Page != EntryPage.Review || reviewState == null || reviewView == null) return;
        if (newSure.Count == 0 && newUnsure.Count == 0) return;

        var added = reviewState.AppendLiveMatches(selection, newSure, newUnsure);
        foreach (var item in added)
        {
            if (item.Kind == ReviewItemKind.SureMatch && reviewState.IsTicked(item.Id) && selection.AllowsUnlabelled)
                selection.AssignUnlabelled(item.Photo, null);
        }
        reviewView.AppendTiles(added);
    }

    private void OnReviewBackRequested()
    {
        if (entryState == null) return;
        SaveReviewChoices();
        if (entryState.GoBack(videosOnly: false))
            SyncEntryHostVisibility();
    }

    private void OnReviewSendRequested()
    {
        if (entryState == null || reviewState == null || reviewState.SelectedTotalCount == 0) return;
        SaveReviewChoices();
        // Hand off to Step 4 Sending (replaced by Fluent Sending in Step 12).
        entryState.SwitchToClassic(rememberPreference: false);
        SyncEntryHostVisibility();
        ShowStep(4);
        Next.IsEnabled = CanSend();
    }
}
