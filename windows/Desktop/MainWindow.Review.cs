using System.IO;
using System.Windows.Threading;
using OurDays.Import;

namespace OurDays.Desktop;

/// Wires the Step 11 Fluent unified Review grid & Large preview (ImportReviewView + ImportReviewState)
/// into MainWindow, with O(1) tick handling, debounced background state persistence, non-disruptive
/// live tail-append from "Review selection now", and a strict Send rule that stops any running search.
public partial class MainWindow
{
    private ImportReviewState? reviewState;
    private ImportReviewView? reviewView;
    private DispatcherTimer? reviewSaveTimer;
    private bool reviewSaveDirty;
    private OrderedStateSaver? reviewSaver;
    private Task<bool>? lastReviewBackgroundSave;
    private long searchSessionGeneration;

    internal ImportReviewState? ReviewState => reviewState;
    internal ImportReviewView? ReviewView => reviewView;
    internal OrderedStateSaver? ReviewSaver => reviewSaver;
    internal Task<bool>? LastReviewBackgroundSave => lastReviewBackgroundSave;

    private void InitNewReviewUi()
    {
        if (entryState == null || entryView == null) return;
        reviewSaver = new OrderedStateSaver(store.Save);
        reviewState = new ImportReviewState();
        reviewView = new ImportReviewView(entryState, reviewState)
        {
            BuildLabel = ImportEntryView.BuildLabel
        };
        reviewView.ItemTickChanged += OnReviewItemTickChanged;
        reviewView.SendRequested += OnReviewSendRequested;
        reviewView.BackRequested += OnReviewBackRequested;
        reviewView.OpenSettingsRequested += () => OpenNewSettings(EntryPage.Review, SettingsMode.Main);
        reviewView.StartOverRequested += () => OpenNewSettings(EntryPage.Review, SettingsMode.StartOverConfirm);
        reviewView.UseClassicRequested += OnEntryUseClassic;

        reviewSaveTimer = new DispatcherTimer(DispatcherPriority.Background, Dispatcher)
        {
            Interval = TimeSpan.FromMilliseconds(250)
        };
        reviewSaveTimer.Tick += (_, _) =>
        {
            reviewSaveTimer.Stop();
            FlushReviewSaveBackground();
        };
        Closing += (_, _) => FlushReviewSaveSync();
    }

    private void AttachReviewGrid()
    {
        if (reviewState == null || reviewView == null || selection == null) return;
        var saved = LoadCurrentSavedAlbum();
        Photo[]? readyVideos = mediaState?.WantsVideos == true && videoChoice != null
            ? (videoPreview is { Items.Length: > 0 }
                ? videoPreview.Items
                : videoChoice.Review.Library.Photos.Where(p => videoChoice.Review.Get(p) != null || videoChoice.Review.UntickedRelatives.Contains(p.Relative)).ToArray())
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
        if (reviewState == null || selection == null || reviewState.FrozenForSend) return;
        var item = reviewState.TryGetItem(id);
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
            ScheduleReviewSave();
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

        ScheduleReviewSave();
    }

    private void ScheduleReviewSave()
    {
        if (demo != null) return;
        reviewSaveDirty = true;
        reviewSaver?.Supersede();
        reviewSaveTimer?.Stop();
        reviewSaveTimer?.Start();
    }

    private SavedAlbumState? BuildReviewSaveSnapshot()
    {
        if (selection == null || reviewState == null || demo != null) return null;
        try
        {
            var existing = store.Load(selection.Album.Address, selection.Album.Info.AlbumId, selection.Album.Info.Generation);
            var exported = selection.ExportState(existing).WithSendsFor(client.ConnectedMember, selection.Album.Info);

            // Sync video unticks and ticked unsure matches cleanly into SavedSearchMemory.
            var tickedItems = reviewState.TickedIds;
            var untickedItems = reviewState.UntickedByUser;
            var synced = SavedSearchMemory.SyncUnticked(exported.Search, untickedItems, tickedItems) ?? new SavedSearchMemory();
            string[]? tickedUnsure = reviewState.TickedUnsureByUser.Count > 0
                ? reviewState.TickedUnsureByUser.OrderBy(r => r, StringComparer.OrdinalIgnoreCase).ToArray()
                : null;

            return exported with
            {
                Media = wantedMedia,
                LeftOutApps = SavedApps,
                OwnStartDate = hasOwnStartDate ? LocalDay.Format(ownStartDate) : null,
                HasOwnStartDate = hasOwnStartDate,
                Search = synced with { Ticked = tickedUnsure }
            };
        }
        catch (Exception ex) when (ex is ImportProblem or IOException or UnauthorizedAccessException)
        {
            return null;
        }
    }

    internal Task<bool>? FlushReviewSaveBackground()
    {
        reviewSaveTimer?.Stop();
        if (!reviewSaveDirty || reviewSaver == null) return null;
        reviewSaveDirty = false;
        var snapshot = BuildReviewSaveSnapshot();
        if (snapshot == null) return null;
        lastReviewBackgroundSave = reviewSaver.EnqueueBackground(snapshot);
        return lastReviewBackgroundSave;
    }

    internal void FlushReviewSaveSync()
    {
        reviewSaveTimer?.Stop();
        bool dirty = reviewSaveDirty;
        reviewSaveDirty = false;
        reviewSaver?.FlushSync(dirty, BuildReviewSaveSnapshot);
    }

    internal void AppendLiveLookAnswersToReview(Dictionary<string, LookAnswer> noted, long generation)
    {
        if (generation != searchSessionGeneration || mediaState == null || selection == null) return;
        if (reviewState?.FrozenForSend == true) return;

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
        FlushReviewSaveSync();
        if (entryState.GoBack(videosOnly: false))
            SyncEntryHostVisibility();
    }

    /// One clear rule for Send while search still runs:
    /// End the search immediately, keep all answers already saved, freeze the selection so nothing
    /// found afterwards can join the running import, flush saved choices, and hand off cleanly to Send.
    private void OnReviewSendRequested()
    {
        if (entryState == null || reviewState == null || reviewState.SelectedTotalCount == 0) return;

        // 1. Invalidate any in-flight live-search UI callbacks and freeze the selection.
        searchSessionGeneration++;
        reviewState.FreezeForSend();

        // 2. Stop any running background search immediately so `active` is clear before Send starts.
        if (active != null)
        {
            var running = active;
            active = null;
            try { running.Cancel(); } catch (ObjectDisposedException) { }
        }
        mediaState?.FinishCheck();

        // 3. Flush any debounced tick saves synchronously before entering Sending.
        FlushReviewSaveSync();

        // 4. Hand off directly to Step 12 Fluent Sending.
        _ = StartFluentSendAsync();
    }
}
