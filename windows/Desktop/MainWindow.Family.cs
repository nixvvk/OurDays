using System.IO;
using System.Windows;
using OurDays.Import;

namespace OurDays.Desktop;

/// Wires the Step 9 Fluent Family page (ImportFamilyView + ImportFamilyState) into MainWindow.
/// Kept behind the default-OFF feature switch (`--new-ui` or `OURDAYS_NEW_UI=1`) until Step 12.
public partial class MainWindow
{
    private ImportFamilyState? familyState;
    private ImportFamilyView? familyView;

    internal ImportFamilyState? FamilyState => familyState;
    internal ImportFamilyView? FamilyView => familyView;

    private void InitNewFamilyUi()
    {
        if (entryState == null || entryView == null) return;
        familyState = new ImportFamilyState();
        familyView = new ImportFamilyView(entryState, familyState)
        {
            BuildLabel = ImportEntryView.BuildLabel
        };
        familyView.RulesChanged += () =>
        {
            rulesChanged = true;
            SaveChoices();
        };
        familyView.SendNamesRequested += () => _ = SendFamilyNamesAsync();
        familyView.RefreshAlbumRequested += () => _ = RefreshFamilyAlbumAsync();
        familyView.BackRequested += OnEntryBack;
        familyView.ChooseMediaRequested += OnFamilyChooseMedia;
        familyView.MoreOptionsRequested += OnFamilyMoreOptions;
        familyView.OpenSettingsRequested += () => OpenNewSettings(EntryPage.Family, SettingsMode.Main);
        familyView.StartOverRequested += () => OpenNewSettings(EntryPage.Family, SettingsMode.StartOverConfirm);
        familyView.UseClassicRequested += OnEntryUseClassic;
    }

    private void AttachFamilySelection()
    {
        if (familyState == null || selection == null || library == null) return;
        string sourceKey = LastImport.SourceKey(library.Source, library.Root);
        bool unfinished = LoadCurrentState()?.HasUnfinishedWork == true;
        familyState.Attach(selection, sourceKey, hasUnfinishedWork: unfinished);
        if (selection.Rules.Count > 0 && selection.Count == 0 && selection.UntickedRelatives.Count == 0
            && selection.Rules.Values.Any(r => !r.KeepOut && r.Include != null))
            rulesChanged = true;
    }

    private void OnFamilyMoreOptions()
    {
        if (entryState == null || familyState == null || familyState.Busy || active != null) return;
        entryState.SwitchToClassic(rememberPreference: false);
        SyncEntryHostVisibility();
        if (selection != null)
        {
            BuildTags();
            ShowStep(2);
        }
    }

    private void OnFamilyChooseMedia()
    {
        if (entryState == null || familyState == null || selection == null || familyState.Busy || active != null) return;
        if (familyState.BlockedReason() != null)
        {
            familyView?.Sync();
            return;
        }
        if (rulesChanged || (selection.Rules.Count > 0 && selection.Count == 0 && selection.UntickedRelatives.Count == 0
            && selection.Rules.Values.Any(r => !r.KeepOut && r.Include != null)))
        {
            if (selection.Rules.Count > 0) selection.ApplyRules();
            else selection.ReapplyWithOthersToChoices();
            rulesChanged = false;
        }
        SaveChoices();
        // Advance to Step 4 (Fluent Media & Check page).
        entryState.EnterMedia();
        SyncEntryHostVisibility();
    }

    internal async Task SendFamilyNamesAsync()
    {
        if (familyState == null || selection == null || library == null || active != null || familyState.Busy) return;
        if (!familyState.CanSuggest || familyState.ConflictingLabels().Count > 0 || familyState.SuggestionLimitReason() != null)
        {
            familyView?.Sync();
            return;
        }
        var current = selection;
        NewMemberProposal[] proposals;
        try
        {
            proposals = familyState.BuildProposals(library.LibraryId(ProfileKey()));
        }
        catch (ImportProblem)
        {
            familyState.ErrorMessage = Strings.T(
                "Check the groups and names. Each name can have up to 40 characters.",
                "Перевірте групи й імена. Кожне ім’я може містити до 40 символів.");
            familyView?.Sync();
            return;
        }
        if (proposals.Length == 0) return;

        using var operation = new CancellationTokenSource();
        active = operation;
        familyState.Busy = true;
        familyState.StatusMessage = null;
        familyState.ErrorMessage = null;
        familyView?.Sync();
        try
        {
            await plainClient.SuggestMembers(current.Album, proposals, operation.Token);
            if (selection == current)
            {
                familyState.RememberSubmission();
                familyState.StatusMessage = Strings.T(
                    "List sent. After approval in Admin → Family, click Refresh.",
                    "Список надіслано. Після схвалення в розділі «Керування → Родина» натисніть «Оновити».");
            }
        }
        catch (OperationCanceledException) when (operation.IsCancellationRequested)
        {
            familyState.ErrorMessage = Strings.T("Stopped.", "Зупинено.");
        }
        catch (Exception)
        {
            familyState.ErrorMessage = Strings.T(
                "Could not send this list. Refresh the album and check for duplicate names or more than 40 members.",
                "Не вдалося надіслати список. Оновіть альбом, перевірте повтори імен та обмеження у 40 учасників.");
        }
        finally
        {
            active = null;
            familyState.Busy = false;
            familyView?.Sync();
        }
    }

    internal async Task RefreshFamilyAlbumAsync()
    {
        if (familyState == null || selection == null || library == null || active != null || familyState.Busy) return;
        var current = selection;
        var previousMembers = current.Album.Info.Members;

        using var operation = new CancellationTokenSource();
        active = operation;
        familyState.Busy = true;
        familyState.ErrorMessage = null;
        familyView?.Sync();
        try
        {
            var (opened, fresh, _) = await OpenOrConnectAlbumAsync(current.Album.Address.AbsoluteUri, typedCode: null, operation.Token);
            if (fresh.Info.AlbumId != current.Album.Info.AlbumId || fresh.Info.Generation != current.Album.Info.Generation)
            {
                if (!ReferenceEquals(opened, plainClient)) opened.Dispose();
                throw new ImportProblem("Album changed");
            }
            SetActiveClient(opened);
            var saved = store.Load(fresh.Address, fresh.Info.AlbumId, fresh.Info.Generation);
            selection = current.WithUpdatedAlbum(fresh, saved);
            AttachFamilySelection();
            if (familyState.MatchNewlyApprovedMembers(previousMembers))
                rulesChanged = true;
            SyncSenderControls();
            SyncPetsControl();
            BuildTags();
            SaveChoices();
            familyState.StatusMessage = null;
        }
        catch (OperationCanceledException) when (operation.IsCancellationRequested)
        {
            familyState.ErrorMessage = Strings.T("Stopped.", "Зупинено.");
        }
        catch (Exception ex) when (ex is ImportProblem or IOException or System.Net.Http.HttpRequestException)
        {
            familyState.ErrorMessage = Strings.T(
                "Could not refresh the album. Check the address and try again.",
                "Не вдалося оновити альбом. Перевірте адресу й спробуйте ще раз.");
        }
        finally
        {
            active = null;
            familyState.Busy = false;
            familyView?.Sync();
        }
    }
}
