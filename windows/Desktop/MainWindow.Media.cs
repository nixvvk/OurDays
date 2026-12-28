using System.IO;
using System.Net.Http;
using System.Windows;
using OurDays.Import;

namespace OurDays.Desktop;

/// Wires the Step 10 Fluent Media & Check pages (ImportMediaView + ImportMediaState) and
/// /api/import/look family search into MainWindow.
/// Kept behind the default-OFF feature switch (`--new-ui` or `OURDAYS_NEW_UI=1`) until Step 12.
public partial class MainWindow
{
    private ImportMediaState? mediaState;
    private ImportMediaView? mediaView;
    private bool autoVideoLookupStarted;
    private bool familyLookProbed;

    internal ImportMediaState? MediaState => mediaState;
    internal ImportMediaView? MediaView => mediaView;
    internal Func<Photo, CancellationToken, Task<LookPicture>>? LookCopyReaderOverride { get; set; }
    internal Func<TimeSpan, CancellationToken, Task>? LookDelayOverride { get; set; }

    private void InitNewMediaUi()
    {
        if (entryState == null || entryView == null) return;
        mediaState = new ImportMediaState();
        mediaView = new ImportMediaView(entryState, mediaState)
        {
            BuildLabel = ImportEntryView.BuildLabel
        };
        mediaView.MediaModeChanged += OnMediaModeChanged;
        mediaView.StartDatePicked += OnMediaStartDatePicked;
        mediaView.UseOtherDateRequested += OnMediaUseOtherDate;
        mediaView.MinimumPeopleChanged += OnMediaMinimumChanged;
        mediaView.IncludePetsToggled += OnMediaIncludePetsToggled;
        mediaView.IncludeArchivedToggled += OnMediaIncludeArchivedToggled;
        mediaView.LongVideosToggled += OnMediaLongVideosToggled;
        mediaView.FamilySearchToggled += OnMediaFamilySearchToggled;
        mediaView.EditPeopleRequested += () =>
        {
            if (entryState.GoBack(videosOnly: false))
                SyncEntryHostVisibility();
        };
        mediaView.CheckSelectionRequested += () => _ = CheckSelectionInMediaAsync();
        mediaView.StopCheckRequested += OnMediaStopCheck;
        mediaView.ReviewNowRequested += OnMediaReviewNow;
        mediaView.BackRequested += () =>
        {
            if (entryState.Busy || mediaState.IsChecking) return;
            if (entryState.GoBack(videosOnly: mediaState.VideosOnly))
                SyncEntryHostVisibility();
        };
        mediaView.OpenSettingsRequested += () => OpenNewSettings(EntryPage.Media, SettingsMode.Main);
        mediaView.StartOverRequested += () => OpenNewSettings(EntryPage.Media, SettingsMode.StartOverConfirm);
        mediaView.UseClassicRequested += OnEntryUseClassic;
    }

    private SavedAlbumState? LoadCurrentSavedAlbum()
    {
        if (selection == null || demo != null) return null;
        try { return store.Load(selection.Album.Address, selection.Album.Info.AlbumId, selection.Album.Info.Generation); }
        catch (Exception ex) when (ex is ImportProblem or IOException or UnauthorizedAccessException) { return null; }
    }

    private HashSet<string> CombinedUnticked(Selection sel, SavedAlbumState? saved)
    {
        var set = SavedSearchMemory.UntickedSet(saved);
        foreach (string rel in sel.UntickedRelatives)
            set.Add(rel);
        return set;
    }

    private void AttachMediaSelection()
    {
        if (mediaState == null || selection == null || library == null) return;
        bool unfinished = PhotosUnfinished();
        mediaState.Attach(
            selection,
            preferredMedia: wantedMedia,
            hasVideosInSource: library.VideoFiles > 0 || videoLibrary?.Photos.Count > 0,
            offer: videoOffer,
            videoLibrary: videoLibrary,
            includeLongVideos: LongVideosCheck.IsChecked == true,
            hasUnfinishedWork: unfinished);
        SyncMediaDateNote();

        var saved = LoadCurrentSavedAlbum();
        var unticked = CombinedUnticked(selection, saved);
        var alreadySent = FamilyLookRunner.AlreadySentRelatives(selection.Library, ProfileKey(), saved);
        bool hasUnnamed = FamilyLookRunner.EligibleUnnamedPhotos(selection, unticked, alreadySent).Length > 0;
        bool connectedWithCode = !string.IsNullOrWhiteSpace(client.ConnectedMember);
        mediaState.ConfigureFamilySearch(connectedWithCode, saved, hasUnnamed, learning: false);
        familyLookProbed = false;
        SyncReviewSearchNotice();

        // A folder or export with videos needs no question before looking at local videos.
        if (mediaState.NeedsAutoVideoLookup && !autoVideoLookupStarted && active == null)
        {
            autoVideoLookupStarted = true;
            _ = AutoLookupVideosInMediaAsync();
        }
        else if (mediaState.CanOfferFamilySearch && !familyLookProbed && active == null)
        {
            familyLookProbed = true;
            _ = ProbeFamilyLookAvailabilityAsync();
        }
    }

    private void RefreshFamilyLookEligibility()
    {
        if (mediaState == null || selection == null) return;
        var saved = LoadCurrentSavedAlbum();
        var unticked = CombinedUnticked(selection, saved);
        var alreadySent = FamilyLookRunner.AlreadySentRelatives(selection.Library, ProfileKey(), saved);
        bool hasUnnamed = FamilyLookRunner.EligibleUnnamedPhotos(selection, unticked, alreadySent).Length > 0;
        bool connectedWithCode = !string.IsNullOrWhiteSpace(client.ConnectedMember);
        bool currentOn = mediaState.FamilySearchOn;
        mediaState.ConfigureFamilySearch(connectedWithCode, saved, hasUnnamed, learning: mediaState.FamilySearchLearning);
        if (connectedWithCode && saved?.Search?.On == null)
            mediaState.SetFamilySearchOn(currentOn);
    }

    internal void SyncReviewSearchNotice()
    {
        string? notice = mediaState?.FamilySearchNotice();
        ReviewSearchNotice.Text = notice ?? "";
        ReviewSearchNoticeCard.Visibility = !string.IsNullOrWhiteSpace(notice) ? Visibility.Visible : Visibility.Collapsed;
    }

    private void SyncMediaDateNote()
    {
        if (mediaState == null) return;
        mediaState.DateNote = !string.IsNullOrWhiteSpace(StartDateHint.Text) && StartDateHint.Visibility == Visibility.Visible
            ? StartDateHint.Text
            : albumOverlapHint;
        mediaState.OtherExportStart = otherExportStart;
    }

    private void OnMediaModeChanged(string mode)
    {
        if (mediaState == null || selection == null || active != null) return;
        if (!mediaState.SetMediaMode(mode)) return;
        wantedMedia = mode;
        SetMedia(Array.IndexOf(MediaNames, mode));
        SaveChoices();
        ProposeStartDate();
        SyncMediaDateNote();
        mediaView?.Sync();
        if (mediaState.NeedsAutoVideoLookup)
            _ = AutoLookupVideosInMediaAsync();
    }

    private void OnMediaStartDatePicked(DateOnly? day)
    {
        if (mediaState == null || selection == null) return;
        RecordUserDateChoice(day);
        SyncStartDateControls();
        mediaState.NotifyCriteriaChanged();
        RefreshFamilyLookEligibility();
        SyncMediaDateNote();
        mediaView?.Sync();
    }

    private void OnMediaUseOtherDate()
    {
        if (mediaState == null || otherExportStart is not { } day) return;
        otherExportStart = null;
        OnMediaStartDatePicked(day);
    }

    private void OnMediaMinimumChanged(int minimum)
    {
        if (mediaState == null || selection == null) return;
        selection.SetMinimum(minimum);
        rulesChanged = true;
        if (selection.Rules.Count == 0) selection.ReapplyWithOthersToChoices();
        SyncMinimumControls();
        SaveChoices();
        mediaState.NotifyCriteriaChanged();
        mediaView?.Sync();
    }

    private void OnMediaIncludePetsToggled(bool include)
    {
        if (mediaState == null || selection == null) return;
        selection.SetIncludePets(include);
        rulesChanged = true;
        SyncPetsControl();
        SaveChoices();
        mediaState.NotifyCriteriaChanged();
        mediaView?.Sync();
    }

    private void OnMediaIncludeArchivedToggled(bool include)
    {
        if (mediaState == null || selection == null) return;
        selection.SetIncludeArchived(include);
        rulesChanged = true;
        SyncArchivedControls();
        SaveChoices();
        mediaState.NotifyCriteriaChanged();
        RefreshFamilyLookEligibility();
        mediaView?.Sync();
    }

    private void OnMediaLongVideosToggled(bool include)
    {
        if (mediaState == null) return;
        mediaState.IncludeLongVideos = include;
        LongVideosCheck.IsChecked = include;
        mediaState.NotifyCriteriaChanged();
        SaveChoices();
        mediaView?.Sync();
    }

    private void OnMediaFamilySearchToggled(bool on)
    {
        if (mediaState == null || selection == null) return;
        mediaState.SetFamilySearchOn(on);
        SaveFamilySearchToggle(on);
        mediaView?.Sync();
    }

    private void SaveFamilySearchToggle(bool on)
    {
        if (selection == null || demo != null) return;
        reviewSaver?.SupersedeAndWait();
        try
        {
            var existing = store.Load(selection.Album.Address, selection.Album.Info.AlbumId, selection.Album.Info.Generation);
            var exported = selection.ExportState(existing).WithSendsFor(client.ConnectedMember, selection.Album.Info);
            store.Save(exported with
            {
                Media = wantedMedia,
                LeftOutApps = SavedApps,
                OwnStartDate = hasOwnStartDate ? LocalDay.Format(ownStartDate) : null,
                HasOwnStartDate = hasOwnStartDate,
                Search = SavedSearchMemory.WithToggle(exported.Search, on)
            });
        }
        catch (Exception ex) when (ex is ImportProblem or IOException or UnauthorizedAccessException)
        {
        }
    }

    private void OnMediaStopCheck()
    {
        if (mediaState == null || !mediaState.IsChecking) return;
        active?.Cancel();
        mediaState.StopCheck();
        mediaView?.Sync();
    }

    private void OnMediaReviewNow()
    {
        if (mediaState == null || entryState == null || selection == null) return;
        if (!mediaState.ReviewSelectionNow()) return;
        if (rulesChanged)
        {
            if (selection.Rules.Count > 0) selection.ApplyRules();
            else selection.ReapplyWithOthersToChoices();
            rulesChanged = false;
        }
        SaveChoices();
        // Open Fluent Step 11 Review grid while keeping live search running in the background.
        entryState.EnterReview();
        SyncEntryHostVisibility();
    }

    internal async Task ProbeFamilyLookAvailabilityAsync()
    {
        if (mediaState == null || selection == null || string.IsNullOrWhiteSpace(client.ConnectedMember)) return;
        var lookFor = LookFor.From(selection);
        if (lookFor.Members.Length == 0) return;
        try
        {
            var findable = await client.FindableAsync(selection.Album.Address);
            bool learning = !findable.Members.Any(m => lookFor.Members.Contains(m, StringComparer.Ordinal));
            mediaState.SetFamilySearchLearning(learning);
            mediaView?.Sync();
        }
        catch (Exception ex) when (ex is ImportProblem or HttpRequestException or IOException or TaskCanceledException or ConnectProblem)
        {
            // Leave the card ready; Check selection handles unresponsive albums with 3 retries + sentence.
        }
    }

    internal async Task AutoLookupVideosInMediaAsync()
    {
        if (mediaState == null || selection == null || library == null || active != null) return;
        using var operation = new CancellationTokenSource();
        active = operation;
        var stop = operation.Token;
        try
        {
            videoOffer = await client.AskVideos(selection.Album, stop);
            if (videoOffer.Limits != null && videoLibrary == null)
            {
                var (root, takeout, formats) = (library.Root, library.IsTakeout, videoOffer.Limits.Formats);
                var found = await Task.Run(() => Library.Scan(root, takeout, stop, null, videos: true, formats), stop);
                if (found.IncompleteTakeout)
                {
                    found.ReleaseArchives();
                    throw new ImportProblem("Part of this Google Takeout export could not be read. Restore it and scan again. Nothing was sent.");
                }
                videoLibrary = found;
                selection = selection.WithVideos(found);
            }
            mediaState.UpdateVideos(videoOffer, videoLibrary, selection);
            ProposeStartDate();
            SyncMediaDateNote();
        }
        catch (OperationCanceledException) when (stop.IsCancellationRequested)
        {
            // Stopped cleanly; keep current choices.
        }
        catch (Exception ex) when (ex is ImportProblem or IOException or HttpRequestException)
        {
            mediaState.CheckError = ex is ImportProblem ip ? Strings.TranslateProblem(ip.Message) : ex.Message;
        }
        finally
        {
            active = null;
            mediaView?.Sync();
        }

        if (mediaState.CanOfferFamilySearch && !familyLookProbed && active == null)
        {
            familyLookProbed = true;
            _ = ProbeFamilyLookAvailabilityAsync();
        }
    }

    internal async Task CheckSelectionInMediaAsync()
    {
        if (mediaState == null || entryState == null || selection == null || library == null || active != null || mediaState.IsChecking) return;
        if (mediaState.BlockedReason() != null)
        {
            mediaView?.Sync();
            return;
        }

        // Sync classic MediaPicker index & long-videos flag so classic Preview/Send share exact state.
        SetMedia(Array.IndexOf(MediaNames, mediaState.MediaMode));
        LongVideosCheck.IsChecked = mediaState.IncludeLongVideos;

        if (rulesChanged)
        {
            if (selection.Rules.Count > 0) selection.ApplyRules();
            else selection.ReapplyWithOthersToChoices();
            rulesChanged = false;
        }
        SaveChoices();

        bool runFamilyLook = mediaState.FamilySearchEnabled;
        // Photo-only check without family search opens Fluent Review directly without an unnecessary waiting screen.
        if (!mediaState.WantsVideos && !runFamilyLook)
        {
            entryState.EnterReview();
            SyncEntryHostVisibility();
            return;
        }

        using var operation = new CancellationTokenSource();
        active = operation;
        var stop = operation.Token;
        mediaState.BeginCheck(
            mediaState.WantsVideos ? MediaCheckPhase.ScanningVideos : MediaCheckPhase.FamilySearch,
            total: 0,
            photosReady: !mediaState.WantsVideos);
        mediaView?.Sync();
        try
        {
            if (mediaState.WantsVideos)
            {
                if (videoOffer == null)
                    videoOffer = await client.AskVideos(selection.Album, stop);

                if (videoOffer.Limits != null && VideoChoice.Allowed(selection))
                {
                    if (videoLibrary == null)
                    {
                        var (root, takeout, formats) = (library.Root, library.IsTakeout, videoOffer.Limits.Formats);
                        var scanProgress = new Progress<int>(n =>
                        {
                            if (active == operation && mediaState.IsChecking)
                            {
                                mediaState.UpdateProgress(MediaCheckPhase.ScanningVideos, n, 0);
                                mediaView?.Sync();
                            }
                        });
                        var found = await Task.Run(() => Library.Scan(root, takeout, stop, scanProgress, videos: true, formats), stop);
                        if (found.IncompleteTakeout)
                        {
                            found.ReleaseArchives();
                            throw new ImportProblem("Part of this Google Takeout export could not be read. Restore it and scan again. Nothing was sent.");
                        }
                        videoLibrary = found;
                        selection = selection.WithVideos(found);
                    }

                    mediaState.UpdateVideos(videoOffer, videoLibrary, selection);
                    videoChoice = VideoChoice.Make(selection, videoLibrary, videoOffer.Limits, mediaState.IncludeLongVideos);
                    int totalVideos = videoChoice.Review.Count;
                    mediaState.UpdateProgress(MediaCheckPhase.CheckingVideos, 0, totalVideos);
                    mediaView?.Sync();

                    var checkProgress = new Progress<VideoProgress>(p =>
                    {
                        if (active == operation && mediaState.IsChecking)
                        {
                            mediaState.UpdateProgress(MediaCheckPhase.CheckingVideos, p.Item, Math.Max(p.Total, totalVideos));
                            mediaView?.Sync();
                        }
                    });
                    offeredVideos = videoPreview = await client.PreviewVideos(videoChoice.Review, ProfileKey(), store, checkProgress, stop);
                }
                else
                {
                    mediaState.UpdateVideos(videoOffer, videoLibrary, selection);
                    if (mediaState.VideosOnly)
                    {
                        mediaState.FinishCheck(mediaState.VideoAvailabilityWarning());
                        mediaView?.Sync();
                        return;
                    }
                }
            }

            if (runFamilyLook)
            {
                long lookGeneration = ++searchSessionGeneration;
                var saved = LoadCurrentSavedAlbum();
                var unticked = CombinedUnticked(selection, saved);
                var alreadySent = FamilyLookRunner.AlreadySentRelatives(selection.Library, ProfileKey(), saved);
                var candidates = FamilyLookRunner.EligibleUnnamedPhotos(selection, unticked, alreadySent);
                var lookFor = LookFor.From(selection);
                var lookList = store.LookListFor(selection.Album.Address, selection.Album.Info.AlbumId);
                var runner = FamilyLookRunner.Create(
                    client,
                    selection.Album,
                    lookFor,
                    lookList,
                    LookCopyReaderOverride ?? SmallCopy.ReadAsync,
                    onProgress: p =>
                    {
                        _ = Dispatcher.BeginInvoke(() =>
                        {
                            if (lookGeneration != searchSessionGeneration || reviewState?.FrozenForSend == true) return;
                            if (active == operation && (mediaState.IsChecking || mediaState.BackgroundCheckContinuing))
                            {
                                mediaState.ApplyLookProgress(p);
                                if (mediaState.IsChecking) mediaView?.Sync();
                                else if (entryState.Page == EntryPage.Review && reviewState != null && reviewView != null)
                                {
                                    reviewState.UpdateLiveSearchStatus(true, p.Done, p.All);
                                    reviewView.AppendTiles([]);
                                }
                            }
                        });
                    },
                    onNoted: noted =>
                    {
                        _ = Dispatcher.BeginInvoke(() =>
                        {
                            if (lookGeneration == searchSessionGeneration && active == operation && reviewState?.FrozenForSend != true)
                                AppendLiveLookAnswersToReview(noted, lookGeneration);
                        });
                    });

                if (runner != null && candidates.Length > 0)
                {
                    if (LookDelayOverride != null) runner.Delay = LookDelayOverride;
                    mediaState.UpdateProgress(MediaCheckPhase.FamilySearch, 0, candidates.Length, photosReady: true);
                    if (mediaState.IsChecking) mediaView?.Sync();

                    var lookResult = await runner.RunAsync(candidates, unticked, stop);

                    // If Send already stopped and froze this search, keep answers already written to LookList
                    // and do NOT mutate selection or Review UI.
                    if (lookGeneration != searchSessionGeneration || reviewState?.FrozenForSend == true)
                        return;

                    mediaState.ApplyLookResult(lookResult);

                    if (mediaState.BackgroundCheckContinuing)
                    {
                        // User already moved to Review via "Review selection now"; append any remaining matches at the tail without moving scroll.
                        mediaState.FinishCheck();
                        if (entryState.Page == EntryPage.Review && reviewState != null && reviewView != null)
                        {
                            var tail = reviewState.AppendLiveMatches(selection, lookResult.Family, lookResult.Unsure);
                            foreach (var item in tail)
                            {
                                if (item.Kind == ReviewItemKind.SureMatch && reviewState.IsTicked(item.Id) && selection.AllowsUnlabelled)
                                    selection.AssignUnlabelled(item.Photo, null);
                            }
                            reviewState.UpdateLiveSearchStatus(false, lookResult.Progress.Done, lookResult.Progress.All, mediaState.FamilySearchNotice());
                            reviewView.AppendTiles(tail);
                        }
                        SyncReviewSearchNotice();
                        return;
                    }

                    // Only explicit user Stop returns to Media. Silent, Broken, Tomorrow, and Learning
                    // proceed on to Review with their sentence and answers so far so named photos are never held up.
                    if (lookResult.End == LookEnd.Stopped)
                    {
                        mediaState.StopCheck();
                        mediaView?.Sync();
                        return;
                    }
                }
            }

            if (reviewState?.FrozenForSend == true) return;

            mediaState.FinishCheck();
            entryState.EnterReview();
            SyncEntryHostVisibility();
            SyncReviewSearchNotice();
        }
        catch (OperationCanceledException) when (stop.IsCancellationRequested)
        {
            if (reviewState?.FrozenForSend != true)
            {
                mediaState.StopCheck();
                mediaView?.Sync();
            }
        }
        catch (Exception ex) when (ex is ImportProblem or IOException or HttpRequestException)
        {
            if (reviewState?.FrozenForSend != true)
            {
                string msg = ex is ImportProblem ip ? Strings.TranslateProblem(ip.Message) : ex.Message;
                mediaState.FinishCheck(msg);
                mediaView?.Sync();
            }
        }
        finally
        {
            if (active == operation)
                active = null;
        }
    }
}
