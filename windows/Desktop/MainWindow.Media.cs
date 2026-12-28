using System.IO;
using System.Net.Http;
using System.Windows;
using OurDays.Import;

namespace OurDays.Desktop;

/// Wires the Step 10 Fluent Media & Check pages (ImportMediaView + ImportMediaState) into MainWindow.
/// Kept behind the default-OFF feature switch (`--new-ui` or `OURDAYS_NEW_UI=1`) until Step 12.
public partial class MainWindow
{
    private ImportMediaState? mediaState;
    private ImportMediaView? mediaView;
    private bool autoVideoLookupStarted;

    internal ImportMediaState? MediaState => mediaState;
    internal ImportMediaView? MediaView => mediaView;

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
        mediaView.UseClassicRequested += OnEntryUseClassic;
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

        // A folder or export with videos needs no question before looking at local videos.
        if (mediaState.NeedsAutoVideoLookup && !autoVideoLookupStarted && active == null)
        {
            autoVideoLookupStarted = true;
            _ = AutoLookupVideosInMediaAsync();
        }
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
        // Hand off to classic Review (Step 3) while keeping live search state intact.
        entryState.SwitchToClassic(rememberPreference: false);
        SyncEntryHostVisibility();
        ShowStep(3);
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

        // Photo-only check opens Review directly without an unnecessary waiting screen.
        if (!mediaState.WantsVideos)
        {
            entryState.SwitchToClassic(rememberPreference: false);
            SyncEntryHostVisibility();
            ShowStep(3);
            return;
        }

        using var operation = new CancellationTokenSource();
        active = operation;
        var stop = operation.Token;
        mediaState.BeginCheck(MediaCheckPhase.ScanningVideos, total: 0);
        mediaView?.Sync();
        try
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

            mediaState.FinishCheck();
            entryState.SwitchToClassic(rememberPreference: false);
            SyncEntryHostVisibility();
            if (mediaState.VideosOnly)
            {
                ShowStep(4);
                Next.IsEnabled = CanSend();
            }
            else
            {
                ShowStep(3);
            }
        }
        catch (OperationCanceledException) when (stop.IsCancellationRequested)
        {
            mediaState.StopCheck();
            mediaView?.Sync();
        }
        catch (Exception ex) when (ex is ImportProblem or IOException or HttpRequestException)
        {
            string msg = ex is ImportProblem ip ? Strings.TranslateProblem(ip.Message) : ex.Message;
            mediaState.FinishCheck(msg);
            mediaView?.Sync();
        }
        finally
        {
            active = null;
        }
    }
}
