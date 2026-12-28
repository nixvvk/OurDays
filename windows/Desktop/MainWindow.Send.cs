using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Windows;
using OurDays.Import;

namespace OurDays.Desktop;

/// Wires Step 12 Fluent Sending, Background Handoff, Paused, and Finished views into MainWindow
/// behind the default-OFF `--new-ui` / `OURDAYS_NEW_UI=1` switch.
public partial class MainWindow
{
    private ImportSendState? sendState;
    private ImportSendView? sendView;
    private Task? fluentSendTask;

    internal ImportSendState? SendState => sendState;
    internal ImportSendView? SendView => sendView;
    internal Task? FluentSendTask => fluentSendTask;
    internal Action<string>? OpenUrlOverride { get; set; }
    internal TimeSpan? SendPollIntervalOverride { get; set; }

    private void InitNewSendUi()
    {
        if (entryState == null || entryView == null) return;
        sendState = new ImportSendState();
        sendView = new ImportSendView(entryState, sendState)
        {
            BuildLabel = ImportEntryView.BuildLabel
        };
        sendView.StopSendingRequested += OnSendStopRequested;
        sendView.CloseBackgroundRequested += OnSendCloseBackgroundRequested;
        sendView.ResumeRequested += OnSendResumeRequested;
        sendView.BackToReviewRequested += OnSendBackToReviewRequested;
        sendView.OpenAlbumRequested += () => OpenAlbumInBrowser(adminInbox: false);
        sendView.ReviewWaitingRequested += () => OpenAlbumInBrowser(adminInbox: true);
        sendView.DoneRequested += OnSendDoneRequested;
        sendView.OpenSettingsRequested += () => OpenNewSettings(EntryPage.Sending, SettingsMode.Main);
        sendView.StartOverRequested += () => OpenNewSettings(EntryPage.Sending, SettingsMode.StartOverConfirm);
        sendView.UseClassicRequested += OnEntryUseClassic;
    }

    private string SourceDisplayNameForNewUi()
    {
        if (library?.IsTakeout == true || entryState?.SourceKind == EntrySourceKind.Takeout)
            return Strings.T("Google Photos Takeout", "Google Photos Takeout");
        string folderName = entryState?.FolderDisplayName ?? "";
        return string.IsNullOrWhiteSpace(folderName)
            ? Strings.T("Photo folder on this PC", "Папка з фото на цьому ПК")
            : folderName;
    }

    internal void NotifyFluentSendBytesUploaded()
    {
        anythingArrivedInSend = true;
        if (entryState?.Page == EntryPage.Sending && sendState != null && sendView != null)
        {
            if (Dispatcher.CheckAccess())
            {
                sendState.MarkBytesUploaded();
                sendView.Sync();
            }
            else
            {
                Dispatcher.BeginInvoke(() =>
                {
                    if (entryState?.Page == EntryPage.Sending)
                    {
                        sendState?.MarkBytesUploaded();
                        sendView?.Sync();
                    }
                });
            }
        }
    }

    internal void NotifyFluentVideoProgress(VideoProgress p)
    {
        if (entryState?.Page != EntryPage.Sending || sendState == null || sendView == null) return;
        sendState.ApplyVideoProgress(p, IsUkrainian);
        sendView.Sync();
    }

    internal Task StartFluentSendAsync()
    {
        var task = RunFluentSendAsync();
        fluentSendTask = task;
        return task;
    }

    private async Task RunFluentSendAsync()
    {
        if (active != null || entryState == null || sendState == null || sendView == null || selection == null) return;

        int plannedPhotos = VideosOnly ? 0 : selection.Count;
        int plannedVideos = VideosReady && videoPreview is { Ready: > 0 } ? videoPreview.Ready : 0;
        sendState.BeginUpload(
            albumName: selection.Album.Info.Album,
            sourceDisplayName: SourceDisplayNameForNewUi(),
            datesSummary: mediaState?.DatesTitle() ?? "",
            plannedPhotos: plannedPhotos,
            plannedVideos: plannedVideos,
            alreadyKnown: selection.Known ?? 0,
            uk: IsUkrainian);
        entryState.EnterSending();
        SyncEntryHostVisibility();

        using var operation = new CancellationTokenSource();
        active = operation;
        handedOffDuringSend = false;
        anythingArrivedInSend = false;
        var stop = operation.Token;
        try
        {
            var preMatched = exactMatchedIds;
            var disputed = exactDisputedIds;
            int disputedCount = disputed?.Count ?? 0;
            selection.ClearComparison();

            var progress = new Progress<string>(text =>
            {
                if (active == operation && sendState != null && sendView != null)
                {
                    sendState.ApplyProgressText(text, IsUkrainian, Strings.TranslateProgress);
                    sendView.Sync();
                }
            });
            var runProgress = new Progress<BackgroundRunProgress>(bg =>
            {
                if (active == operation && sendState != null && sendView != null)
                {
                    handedOffDuringSend = bg.HandedOff;
                    sendState.ApplyBackgroundProgress(bg);
                    sendView.Sync();
                }
            });

            var sent = await SendChosen(progress, runProgress, preMatched, disputed, stop);
            FinishLastImportRun(sent);
            ClearExactSession();
            finished = true;
            sendState.FinishWithOutcome(sent, disputedCount, IsUkrainian, Strings.TranslateProblem);
            sendView.Sync();
        }
        catch (Exception ex)
        {
            if (ex is OperationCanceledException && stop.IsCancellationRequested && handedOffDuringSend && sendState.CanCloseWindow)
            {
                finished = true;
                sendState.FinishHandedOffClosed();
                sendView.Sync();
                return;
            }
            if (RefusalFromError(ex) is { } refusedKind)
            {
                entryState.SwitchToClassic(rememberPreference: false);
                SyncEntryHostVisibility();
                ShowNotSent(refusedKind, midSend: anythingArrivedInSend);
                return;
            }
            string pauseMsg = ex switch
            {
                ImportProblem problem => Strings.TranslateProblem(problem.Message),
                OperationCanceledException when stop.IsCancellationRequested => Strings.T(
                    "Stopped. Choose Resume import to continue with the same photos. Earlier batches stay in the album.",
                    "Зупинено. Натисніть «Продовжити імпорт», щоб продовжити з тими самими фото. Попередні партії залишаються в альбомі."),
                HttpRequestException or OperationCanceledException => Strings.T(
                    "Could not reach the album. Check its address, trusted certificate and network connection, then choose Resume import.",
                    "Не вдалося зв’язатися з альбомом. Перевірте адресу, довірений сертифікат і з’єднання з мережею, а потім натисніть «Продовжити імпорт»."),
                _ => Strings.T(
                    "Could not read the selected files or local settings. Check permissions and try again.",
                    "Не вдалося прочитати вибрані файли або локальні налаштування. Перевірте права доступу й спробуйте ще раз.")
            };
            sendState.Pause(pauseMsg, processingOnAlbum: false, canReturnToReview: reviewState != null);
            sendView.Sync();
        }
        finally
        {
            active = null;
            handedOffDuringSend = false;
            sendView?.Sync();
        }
    }

    internal async Task FollowBackgroundInFluentAsync(SavedAlbumState saved)
    {
        if (active != null || entryState == null || sendState == null || sendView == null) return;
        if (saved.Delivery is not { Sealed: true, Sent.Length: > 0 } delivery) return;

        sendState.BeginFollowBackground(
            albumName: saved.Address,
            sourceDisplayName: saved.Source == "google-takeout"
                ? Strings.T("Google Photos Takeout", "Google Photos Takeout")
                : Strings.T("Photo folder on this PC", "Папка з фото на цьому ПК"),
            receivedCount: delivery.Sent.Length,
            uk: IsUkrainian);
        entryState.EnterSending();
        SyncEntryHostVisibility();

        using var operation = new CancellationTokenSource();
        active = operation;
        handedOffDuringSend = true;
        var stop = operation.Token;
        try
        {
            await OpenSavedForResumeAsync(saved, stop);
            if (activeAlbumAddress == null)
                throw new ImportProblem("Saved import state could not be read. Review your choices again.");
            var progress = new Progress<string>(text =>
            {
                if (active == operation && sendState != null && sendView != null)
                {
                    sendState.ApplyProgressText(text, IsUkrainian, Strings.TranslateProgress);
                    sendView.Sync();
                }
            });
            var runProgress = new Progress<BackgroundRunProgress>(bg =>
            {
                if (active == operation && sendState != null && sendView != null)
                {
                    handedOffDuringSend = bg.HandedOff;
                    sendState.ApplyBackgroundProgress(bg);
                    sendView.Sync();
                }
            });
            var outcome = await client.FollowDelivery(activeAlbumAddress, store, progress, runProgress, stop);
            try
            {
                store.FinishRun(
                    activeAlbumAddress, saved.AlbumId, saved.Generation,
                    photosLeftOut: outcome.Summary.UnresolvedFailures > 0 || outcome.Skipped.Length > 0,
                    videosLeftOut: false,
                    videosCompleted: false);
            }
            catch (Exception ex) when (ex is ImportProblem or IOException or UnauthorizedAccessException) { }
            if (client.ConnectedMember != null && saved.AlbumId != null)
                _ = DeliverQueuedReportsInBackground(activeAlbumAddress, saved.AlbumId);
            finished = true;
            sendState.FinishWithOutcome(new ImportOutcome(outcome, null), 0, IsUkrainian, Strings.TranslateProblem);
            sendView.Sync();
        }
        catch (Exception ex)
        {
            if (ex is OperationCanceledException && stop.IsCancellationRequested && handedOffDuringSend)
            {
                finished = true;
                sendState.FinishHandedOffClosed();
                sendView.Sync();
                return;
            }
            if (RefusalFromError(ex) is { } refusedKind)
            {
                entryState.SwitchToClassic(rememberPreference: false);
                SyncEntryHostVisibility();
                ShowNotSent(refusedKind, midSend: false);
                return;
            }
            string msg = ex is ImportProblem ip
                ? Strings.TranslateProblem(ip.Message)
                : Strings.T("Could not check album progress right now. Try again.", "Зараз не вдалося перевірити стан альбому. Спробуйте ще раз.");
            sendState.Pause(msg, processingOnAlbum: true, canReturnToReview: false);
            sendView.Sync();
        }
        finally
        {
            active = null;
            handedOffDuringSend = false;
            sendView?.Sync();
        }
    }

    private void OnSendStopRequested()
    {
        active?.Cancel();
    }

    private void OnSendCloseBackgroundRequested()
    {
        if (sendState == null || !sendState.CanCloseWindow) return;
        if (active != null)
        {
            active.Cancel();
            return;
        }
        finished = true;
        sendState.FinishHandedOffClosed();
        sendView?.Sync();
    }

    private void OnSendResumeRequested()
    {
        if (active != null || sendState == null) return;
        if (sendState.IsProcessingOnAlbumResume && pendingResume is { ProcessingOnAlbum: true } saved)
        {
            _ = FollowBackgroundInFluentAsync(saved);
            return;
        }
        _ = StartFluentSendAsync();
    }

    private void OnSendBackToReviewRequested()
    {
        if (active != null || entryState == null || reviewState == null) return;
        reviewState.UnfreezeAfterPause();
        entryState.EnterReview();
        SyncEntryHostVisibility();
    }

    private void OnSendDoneRequested()
    {
        if (active != null) return;
        if (demo != null) Close();
        else Reset();
    }

    private void OpenAlbumInBrowser(bool adminInbox)
    {
        Uri? target = selection?.Album.Address ?? activeAlbumAddress;
        if (target == null && !string.IsNullOrWhiteSpace(entryState?.Address))
            Uri.TryCreate(entryState.Address.Trim(), UriKind.Absolute, out target);
        if (target == null) return;
        Uri url = adminInbox ? new Uri(target, "admin/") : target;
        if (OpenUrlOverride != null)
        {
            OpenUrlOverride(url.AbsoluteUri);
            return;
        }
        try
        {
            Process.Start(new ProcessStartInfo(url.AbsoluteUri) { UseShellExecute = true });
        }
        catch (System.ComponentModel.Win32Exception)
        {
        }
    }
}
