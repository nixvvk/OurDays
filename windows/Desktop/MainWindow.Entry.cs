using System.IO;
using System.Net.Http;
using System.Windows;
using Microsoft.Win32;
using OurDays.Import;

namespace OurDays.Desktop;

/// Wires the Step 8 Fluent entry pages (ImportEntryView + ImportEntryState) into MainWindow.
/// Kept behind the default-OFF feature switch (`--new-ui` or `OURDAYS_NEW_UI=1`) until Step 12.
public partial class MainWindow
{
    private readonly bool newUiEnabled;
    private ImportEntryState? entryState;
    private ImportEntryView? entryView;

    internal bool NewUiEnabled => newUiEnabled;
    internal ImportEntryState? EntryState => entryState;
    internal ImportEntryView? EntryView => entryView;

    private void InitNewEntryUi()
    {
        if (!newUiEnabled) return;
        entryState = new ImportEntryState();
        entryView = new ImportEntryView(entryState);
        entryView.ChooseSourceRequested += OnEntryChooseSource;
        entryView.PrimaryActionRequested += OnEntryPrimaryAction;
        entryView.RetryConnectRequested += OnEntryRetryConnect;
        entryView.ConnectLaterRequested += OnEntryConnectLater;
        entryView.BackRequested += OnEntryBack;
        entryView.StopRequested += () => active?.Cancel();
        entryView.SameLibraryYesRequested += () => OnEntrySameLibrary(goOn: true);
        entryView.SameLibraryNoRequested += () => OnEntrySameLibrary(goOn: false);
        entryView.TryDemoRequested += () => TryDemoClick(this, new RoutedEventArgs());
        entryView.UseClassicRequested += OnEntryUseClassic;
        entryView.ResumeRequested += () =>
        {
            if (pendingResume is { ProcessingOnAlbum: true } savedBg)
            {
                _ = FollowBackgroundInFluentAsync(savedBg);
                return;
            }
            entryState.SwitchToClassic();
            SyncEntryHostVisibility();
            ResumeSavedClick(this, new RoutedEventArgs());
        };
        entryView.DismissResumeRequested += () =>
        {
            DiscardSavedClick(this, new RoutedEventArgs());
            SyncEntryResumeBanner();
        };
        NewEntryHost.Content = entryView;
        InitNewFamilyUi();
        InitNewMediaUi();
        InitNewReviewUi();
        InitNewSendUi();
        InitNewSettingsUi();
        SyncEntryHostVisibility();
        SyncEntryResumeBanner();
    }

    internal void SyncNewEntryTheme()
    {
        entryView?.ApplyFluentTheme();
        familyView?.ApplyFluentTheme();
        mediaView?.ApplyFluentTheme();
        reviewView?.ApplyFluentTheme();
        sendView?.ApplyFluentTheme();
        settingsView?.ApplyFluentTheme();
    }

    private void SyncEntryHostVisibility()
    {
        if (!newUiEnabled || entryState == null || entryView == null)
        {
            NewEntryHost.Visibility = Visibility.Collapsed;
            return;
        }
        if (entryState.Page == EntryPage.Settings && settingsView != null && demo == null)
        {
            NewEntryHost.Content = settingsView;
            NewEntryHost.Visibility = Visibility.Visible;
            settingsView.Sync();
            return;
        }
        if (entryState.Page == EntryPage.Sending && sendView != null && demo == null)
        {
            NewEntryHost.Content = sendView;
            NewEntryHost.Visibility = Visibility.Visible;
            sendView.Sync();
            return;
        }
        if (entryState.Page == EntryPage.Review && reviewView != null && selection != null && library != null && demo == null)
        {
            if (!ReferenceEquals(NewEntryHost.Content, reviewView))
                AttachReviewGrid();
            NewEntryHost.Content = reviewView;
            NewEntryHost.Visibility = Visibility.Visible;
            reviewView.Sync();
            return;
        }
        if (entryState.Page == EntryPage.Media && mediaView != null && selection != null && library != null && demo == null)
        {
            AttachMediaSelection();
            NewEntryHost.Content = mediaView;
            NewEntryHost.Visibility = Visibility.Visible;
            mediaView.Sync();
            return;
        }
        if (entryState.Page == EntryPage.Family && familyView != null && selection != null && library != null && demo == null)
        {
            AttachFamilySelection();
            NewEntryHost.Content = familyView;
            NewEntryHost.Visibility = Visibility.Visible;
            familyView.Sync();
            return;
        }
        bool showEntry = entryState.Page != EntryPage.Classic && demo == null;
        NewEntryHost.Visibility = showEntry ? Visibility.Visible : Visibility.Collapsed;
        if (showEntry)
        {
            NewEntryHost.Content = entryView;
            string sameBody = offeredLibrary is { } old ? SameLibraryKnownText(old) : "";
            string sameNote = offeredLibrary is { } old2 ? SameLibraryOverlapNote(old2) : "";
            entryView.SetContextNotes(ComputerNameNote(), sameBody, sameNote);
        }
    }

    private void SyncEntryResumeBanner()
    {
        if (entryView == null) return;
        RefreshResumeBanner();
        bool visible = ResumeBanner.Visibility == Visibility.Visible;
        entryView.SetResumeBanner(
            visible,
            ResumeTitle.Text,
            ResumeDetail.Text,
            ResumeSaved.Content?.ToString() ?? "",
            DiscardSaved.Content?.ToString() ?? "");
    }

    private void ResetNewEntryOnClassicReset()
    {
        if (!newUiEnabled || entryState == null) return;
        familyState?.ClearForNewSource();
        mediaState?.Clear();
        reviewState?.Clear();
        sendState?.Clear();
        autoVideoLookupStarted = false;
        entryState.ResetToSource();
        SyncEntryResumeBanner();
        SyncEntryHostVisibility();
    }

    private void OnEntryUseClassic()
    {
        if (entryState == null || entryState.Busy) return;
        entryState.SwitchToClassic(rememberPreference: true);
        SyncEntryHostVisibility();
    }

    private void OnEntryBack()
    {
        if (entryState == null || entryState.Busy || familyState?.Busy == true) return;
        if (entryState.Page == EntryPage.Code)
            ResetConnectState();
        if (entryState.GoBack())
        {
            if (entryState.Page == EntryPage.Source)
                SyncEntryResumeBanner();
            SyncEntryHostVisibility();
        }
    }

    private void OnEntryConnectLater()
    {
        if (entryState == null || entryState.Busy) return;
        entryState.ConnectLater();
        SyncEntryHostVisibility();
        if (library != null) ShowStep(1);
    }

    private void OnEntrySameLibrary(bool goOn)
    {
        if (entryState == null) return;
        AnswerSameLibrary(goOn);
        entryState.ResolveSameLibrary();
        SyncEntryHostVisibility();
    }

    private async void OnEntryChooseSource(EntrySourceKind kind)
    {
        if (entryState == null || entryState.Busy || active != null) return;
        string? chosen;
        if (pickFolder != null)
        {
            chosen = pickFolder();
        }
        else
        {
            var picker = new OpenFolderDialog
            {
                Title = Strings.T("Choose a local photo folder", "Виберіть локальну папку з фото")
            };
            chosen = picker.ShowDialog(this) == true ? picker.FolderName : null;
        }
        if (string.IsNullOrWhiteSpace(chosen)) return;
        await ScanInEntryAsync(kind, chosen);
    }

    private async void OnEntryPrimaryAction()
    {
        if (entryState == null || entryState.Busy || active != null) return;
        switch (entryState.Page)
        {
            case EntryPage.Source:
                if (!string.IsNullOrWhiteSpace(entryState.FolderPath))
                    await ScanInEntryAsync(entryState.SourceKind, entryState.FolderPath);
                break;
            case EntryPage.FolderConfirm:
                if (entryState.ContinueFromFolderConfirm())
                    SyncEntryHostVisibility();
                break;
            case EntryPage.Denied:
                OnEntryChooseSource(entryState.SourceKind);
                break;
            case EntryPage.Code:
                await ConnectInEntryAsync(allowRetryWhenUnreachable: false);
                break;
        }
    }

    private async void OnEntryRetryConnect()
    {
        if (entryState == null || entryState.Busy || active != null) return;
        await ConnectInEntryAsync(allowRetryWhenUnreachable: true);
    }

    internal async Task ScanInEntryAsync(EntrySourceKind kind, string folderPath)
    {
        if (entryState == null || !entryState.BeginScan(kind, folderPath)) return;
        Google.IsChecked = kind == EntrySourceKind.Takeout;
        FolderRadio.IsChecked = kind == EntrySourceKind.Folder;
        SyncEntryHostVisibility();

        using var operation = new CancellationTokenSource();
        active = operation;
        var stop = operation.Token;
        try
        {
            var progress = new Progress<int>(n =>
            {
                if (active == operation && entryState != null)
                {
                    entryState.StatusText = Strings.T(
                        $"Scanning · {ImportEntryState.FormatCount(n, false)} photos",
                        $"Сканування · {ImportEntryState.FormatCount(n, true)} фото");
                    entryView?.Sync();
                }
            });
            library?.ReleaseArchives();
            familyState?.ClearForNewSource();
            mediaState?.Clear();
            reviewState?.Clear();
            SyncReviewSearchNotice();
            autoVideoLookupStarted = false;
            familyLookProbed = false;
            ForgetVideos();
            ResetLastImportState();
            libraryReadDay = LocalDay.Today();
            bool takeout = kind == EntrySourceKind.Takeout;
            library = await Task.Run(() => Library.Scan(folderPath, takeout, stop, progress), stop);

            bool hasLabels = library.Photos.Any(p => p.Data.People.Any());
            bool forceClassic = NeedsIncompleteArchiveOptIn(library) || library.Photos.Count + library.VideoFiles == 0;
            if (!string.IsNullOrWhiteSpace(Address.Text) && string.IsNullOrWhiteSpace(entryState.Address))
                entryState.Address = Address.Text;
            entryState.FinishScanSuccess(library.Photos.Count, library.VideoFiles, hasLabels, forceClassic);
            if (forceClassic)
            {
                SyncEntryHostVisibility();
                ShowStep(1);
                return;
            }
            SyncEntryHostVisibility();
        }
        catch (OperationCanceledException) when (stop.IsCancellationRequested)
        {
            entryState.FinishScanCancelled();
            SyncEntryHostVisibility();
        }
        catch (UnauthorizedAccessException)
        {
            entryState.FinishScanDenied();
            SyncEntryHostVisibility();
        }
        catch (Exception ex) when (ex is ImportProblem or IOException)
        {
            string msg = ex is ImportProblem ip ? Strings.TranslateProblem(ip.Message) : ex.Message;
            if (ex is ImportProblem prob && prob.Message.Contains("unavailable", StringComparison.OrdinalIgnoreCase))
                entryState.FinishScanDenied(msg);
            else
                entryState.FinishScanFailed(msg);
            SyncEntryHostVisibility();
        }
        finally
        {
            active = null;
        }
    }

    internal async Task ConnectInEntryAsync(bool allowRetryWhenUnreachable)
    {
        if (entryState == null || library == null) return;
        bool wasConnected = entryState.IsConnected;
        if (!entryState.BeginConnect(allowRetryWhenUnreachable)) return;
        if (wasConnected)
        {
            // Advance to Step 3 (Fluent Family page).
            SyncEntryHostVisibility();
            return;
        }

        Address.Text = entryState.Address.Trim();
        string? typedCode = string.IsNullOrWhiteSpace(entryState.CodeText) ? null : entryState.CodeText.Trim();
        SyncEntryHostVisibility();

        using var operation = new CancellationTokenSource();
        active = operation;
        var stop = operation.Token;
        try
        {
            var (opened, target, remote) = await OpenOrConnectAlbumAsync(Address.Text, typedCode, stop);
            SetActiveClient(opened);
            ApplyConnectedDestination(target, remote, allowAlbumOverlap: true, targetStep: 2);
            entryState.FinishConnectSuccess(target.Info.Album, connectedPerson, offeredLibrary, codeOffered);
            SyncEntryHostVisibility();
        }
        catch (OperationCanceledException) when (stop.IsCancellationRequested)
        {
            entryState.FinishConnectError(Strings.T("Stopped.", "Зупинено."));
            SyncEntryHostVisibility();
        }
        catch (Exception ex)
        {
            if (RefusalFromError(ex) is { } refusedKind)
            {
                entryState.FinishConnectError(Strings.TranslateProblem(ex.Message), fallbackToClassic: true);
                SyncEntryHostVisibility();
                ShowNotSent(refusedKind, midSend: false);
                return;
            }
            if (ex is HttpRequestException or TaskCanceledException)
            {
                entryState.FinishConnectUnreachable();
                SyncEntryHostVisibility();
                return;
            }
            string msg = ex is ImportProblem ip ? Strings.TranslateProblem(ip.Message) : ex.Message;
            entryState.FinishConnectError(msg);
            SyncEntryHostVisibility();
        }
        finally
        {
            active = null;
        }
    }
}
