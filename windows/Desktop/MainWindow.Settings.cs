using OurDays.Import;

namespace OurDays.Desktop;

/// Wires Step 12 Fluent Import Settings (Win-settings) and "Start over with this library?" (Win-restart)
/// into MainWindow behind the default-OFF `--new-ui` / `OURDAYS_NEW_UI=1` switch.
public partial class MainWindow
{
    private ImportSettingsState? settingsState;
    private ImportSettingsView? settingsView;

    internal ImportSettingsState? SettingsState => settingsState;
    internal ImportSettingsView? SettingsView => settingsView;

    private void InitNewSettingsUi()
    {
        if (entryState == null || entryView == null) return;
        settingsState = new ImportSettingsState();
        settingsView = new ImportSettingsView(entryState, settingsState)
        {
            BuildLabel = ImportEntryView.BuildLabel
        };
        settingsView.DoneRequested += OnSettingsDone;
        settingsView.CancelRequested += OnSettingsCancel;
        settingsView.ChangePeopleRequested += OnSettingsChangePeople;
        settingsView.ConfirmStartOverRequested += OnSettingsConfirmStartOver;
    }

    internal void OpenNewSettings(EntryPage returnPage, SettingsMode mode = SettingsMode.Main)
    {
        if (active != null || entryState == null || settingsState == null || settingsView == null) return;
        if (returnPage == EntryPage.Review)
            FlushReviewSaveSync();

        var saved = LoadCurrentSavedAlbum();
        bool hasLibrary = library != null;
        bool canConfigureSearch = selection != null && selection.Album.Info.UnlabelledImport;
        bool searchOn = mediaState?.FamilySearchEnabled ?? (saved?.Search?.On == true);
        bool canChangePeople = selection != null && library != null;

        int included = 0, keptOut = 0;
        if (selection != null)
        {
            foreach (var rule in selection.Rules.Values)
            {
                if (rule.KeepOut) keptOut++;
                else if (rule.Include != null) included++;
            }
        }

        settingsState.Open(
            sourceDisplayName: hasLibrary ? SourceDisplayNameForNewUi() : "",
            hasLoadedLibrary: hasLibrary,
            canConfigureFamilySearch: canConfigureSearch,
            familySearchOn: searchOn,
            canChangePeopleRules: canChangePeople,
            includedPeopleCount: included,
            keptOutPeopleCount: keptOut,
            largeText: entryState.LargeText,
            initialMode: mode);

        if (entryState.OpenSettings(returnPage))
            SyncEntryHostVisibility();
    }

    private void ApplySettingsDraft()
    {
        if (entryState == null || settingsState == null) return;
        settingsState.Commit();
        entryState.LargeText = settingsState.DraftLargeText;

        if (settingsState.CanConfigureFamilySearch && selection != null)
        {
            mediaState?.SetFamilySearchOn(settingsState.DraftFamilySearchOn);
            SaveFamilySearchToggle(settingsState.DraftFamilySearchOn);
        }
    }

    private void OnSettingsDone()
    {
        if (entryState == null || settingsState == null) return;
        ApplySettingsDraft();
        entryState.CloseSettings();
        SyncEntryHostVisibility();
    }

    private void OnSettingsCancel()
    {
        if (entryState == null || settingsState == null) return;
        settingsState.Discard();
        entryState.CloseSettings();
        SyncEntryHostVisibility();
    }

    private void OnSettingsChangePeople()
    {
        if (entryState == null || settingsState == null) return;
        ApplySettingsDraft();
        if (selection != null && library != null)
        {
            entryState.CloseSettings();
            if (entryState.Page != EntryPage.Family)
            {
                // Navigate directly to Family rules while keeping loaded library and album connection.
                while (entryState.Page != EntryPage.Family && entryState.Page != EntryPage.Code && entryState.Page != EntryPage.Source)
                {
                    if (!entryState.GoBack(videosOnly: false)) break;
                }
                if (entryState.Page == EntryPage.Code && entryState.IsConnected)
                    entryState.BeginConnect();
            }
        }
        else
        {
            entryState.CloseSettings();
        }
        SyncEntryHostVisibility();
    }

    private void OnSettingsConfirmStartOver()
    {
        if (active != null) return;
        FlushReviewSaveSync();
        Reset();
    }
}
