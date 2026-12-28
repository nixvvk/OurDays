namespace OurDays.Desktop;

public enum SettingsMode
{
    Main,
    StartOverConfirm
}

/// Pure-C# state machine for the Step 12 Fluent Import Settings & "Start over with this library?" pages.
/// Holds draft settings until Done is clicked; Cancel discards unsaved edits cleanly.
public sealed class ImportSettingsState
{
    public SettingsMode Mode { get; private set; } = SettingsMode.Main;
    public string SourceDisplayName { get; private set; } = "";
    public bool HasLoadedLibrary { get; private set; }
    public bool CanConfigureFamilySearch { get; private set; }
    public bool CanChangePeopleRules { get; private set; }
    public int IncludedPeopleCount { get; private set; }
    public int KeptOutPeopleCount { get; private set; }

    // Committed values when Settings opened.
    public bool InitialFamilySearchOn { get; private set; }
    public bool InitialLargeText { get; private set; }

    // Live draft values edited by controls before Done / Cancel.
    public bool DraftFamilySearchOn { get; set; }
    public bool DraftLargeText { get; set; }

    public bool HasChanges =>
        (CanConfigureFamilySearch && DraftFamilySearchOn != InitialFamilySearchOn)
        || DraftLargeText != InitialLargeText;

    public void Open(
        string sourceDisplayName,
        bool hasLoadedLibrary,
        bool canConfigureFamilySearch,
        bool familySearchOn,
        bool canChangePeopleRules,
        int includedPeopleCount,
        int keptOutPeopleCount,
        bool largeText,
        SettingsMode initialMode = SettingsMode.Main)
    {
        Mode = initialMode;
        SourceDisplayName = sourceDisplayName;
        HasLoadedLibrary = hasLoadedLibrary;
        CanConfigureFamilySearch = canConfigureFamilySearch;
        CanChangePeopleRules = canChangePeopleRules;
        IncludedPeopleCount = Math.Max(0, includedPeopleCount);
        KeptOutPeopleCount = Math.Max(0, keptOutPeopleCount);
        InitialFamilySearchOn = DraftFamilySearchOn = familySearchOn;
        InitialLargeText = DraftLargeText = largeText;
    }

    public void OpenStartOverConfirm()
    {
        if (!HasLoadedLibrary) return;
        Mode = SettingsMode.StartOverConfirm;
    }

    public bool BackFromStartOverConfirm()
    {
        if (Mode != SettingsMode.StartOverConfirm) return false;
        Mode = SettingsMode.Main;
        return true;
    }

    public void Commit()
    {
        InitialFamilySearchOn = DraftFamilySearchOn;
        InitialLargeText = DraftLargeText;
    }

    public void Discard()
    {
        DraftFamilySearchOn = InitialFamilySearchOn;
        DraftLargeText = InitialLargeText;
        Mode = SettingsMode.Main;
    }

    public string HeadingText(bool? uk = null) => Mode == SettingsMode.StartOverConfirm
        ? ImportEntryState.T(uk, "Start over with this library?", "Почати спочатку з цією медіатекою?")
        : ImportEntryState.T(uk, "Import settings", "Параметри імпорту");

    public string SubtitleText(bool? uk = null) => Mode == SettingsMode.StartOverConfirm
        ? ImportEntryState.T(uk,
            "Return to the first step without losing your work.",
            "Поверніться до першого кроку, не втрачаючи свою роботу.")
        : ImportEntryState.T(uk,
            "These settings apply to future imports from this library.",
            "Ці параметри застосовуються до наступних імпортів із цієї медіатеки.");

    public string PeopleRulesSubtitle(bool? uk = null)
    {
        if (IncludedPeopleCount == 0 && KeptOutPeopleCount == 0)
        {
            return ImportEntryState.T(uk,
                "Keep out still applies to every match.",
                "Правило «Не додавати» діє для кожного збігу.");
        }
        return ImportEntryState.T(uk,
            $"{ImportEntryState.FormatCount(IncludedPeopleCount, false)} included · {ImportEntryState.FormatCount(KeptOutPeopleCount, false)} kept out. Keep out still applies to every match.",
            $"У виборі: {ImportEntryState.FormatCount(IncludedPeopleCount, true)} · виключено: {ImportEntryState.FormatCount(KeptOutPeopleCount, true)}. «Не додавати» діє для кожного збігу.");
    }
}
