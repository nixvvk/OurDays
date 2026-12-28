using System.Globalization;
using System.IO;
using OurDays.Import;

namespace OurDays.Desktop;

public enum EntryPage
{
    Source,
    FolderConfirm,
    Denied,
    Reading,
    Code,
    Family,
    Media,
    Review,
    Sending,
    Settings,
    Classic
}

public enum EntrySourceKind
{
    Takeout,
    Folder
}

/// Pure-C# state machine for the Windows Fluent entry flow (Source, Folder check, Access denied,
/// Reading, and Connect/Code). Kept beside the pages with no WPF dependency so windows/Checks can
/// verify every transition, validation rule, and bilingual string without a window.
public sealed class ImportEntryState
{
    public const string NewUiFlag = "--new-ui";
    public const string NewUiEnvVar = "OURDAYS_NEW_UI";

    public EntryPage Page { get; private set; } = EntryPage.Source;
    public EntryPage SettingsReturnPage { get; private set; } = EntryPage.Source;
    public EntrySourceKind SourceKind { get; private set; } = EntrySourceKind.Takeout;
    public string? FolderPath { get; private set; }
    public bool FolderChecked { get; set; }
    public bool LargeText { get; set; }
    public bool PrefersClassic { get; private set; }
    public bool Guided { get; private set; }
    public bool Busy { get; private set; }
    public string StatusText { get; set; } = "";
    public string? Problem { get; private set; }
    public bool Unreachable { get; private set; }
    public bool EditingAddress { get; set; } = true;
    public bool EnteringCode { get; set; } = true;
    public string Address { get; set; } = "";
    public string CodeText { get; set; } = "";
    public string? AlbumName { get; private set; }
    public bool IsConnected { get; private set; }
    public SendsForPerson? ConnectedPerson { get; private set; }
    public AlbumLibrary? OfferedLibrary { get; private set; }
    public bool CodeOffered { get; private set; }
    public int FoundPhotos { get; private set; }
    public int FoundVideos { get; private set; }

    public string FolderDisplayName
    {
        get
        {
            if (string.IsNullOrWhiteSpace(FolderPath)) return "";
            string trimmed = FolderPath.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            string name = Path.GetFileName(trimmed);
            return string.IsNullOrEmpty(name) ? trimmed : name;
        }
    }

    public bool IsHttpAddress =>
        Address.Trim().StartsWith("http:", StringComparison.OrdinalIgnoreCase);

    public int StepNumber => Page switch
    {
        EntryPage.Code => 2,
        EntryPage.Family => 3,
        EntryPage.Media => 4,
        EntryPage.Review => 5,
        _ => 1
    };

    public static bool IsNewUiEnabled(string[]? args = null, Func<string, string?>? getEnv = null)
    {
        args ??= Environment.GetCommandLineArgs();
        if (args.Any(a => string.Equals(a, NewUiFlag, StringComparison.OrdinalIgnoreCase)))
            return true;
        string? env = (getEnv ?? Environment.GetEnvironmentVariable)(NewUiEnvVar);
        return string.Equals(env, "1", StringComparison.OrdinalIgnoreCase)
            || string.Equals(env, "true", StringComparison.OrdinalIgnoreCase);
    }

    public static bool IsUkrainian(bool? uk = null) =>
        uk ?? CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "uk";

    public static string T(bool? uk, string en, string ukText) =>
        IsUkrainian(uk) ? ukText : en;

    public static string FormatCount(int count, bool? uk = null) =>
        count.ToString("N0", CultureInfo.GetCultureInfo(IsUkrainian(uk) ? "uk-UA" : "en-US"));

    public static bool IsValidOrigin(string? address)
    {
        if (string.IsNullOrWhiteSpace(address)) return false;
        try
        {
            _ = AlbumClient.Origin(address);
            return true;
        }
        catch (ImportProblem)
        {
            return false;
        }
    }

    public string StepStatusLine(string buildLabel, bool? uk = null, int? stepOverride = null)
    {
        int n = stepOverride ?? StepNumber;
        string progress = T(uk, $"Step {n} of 5", $"Крок {n} із 5");
        if (ConnectedPerson is { } person)
        {
            string identity = T(uk, $"Sending for {person.Name}", $"Від імені: {person.Name}");
            return $"{progress} · {identity} · {buildLabel}";
        }
        return $"{progress} · {buildLabel}";
    }

    public string StatusLineWithoutStep(string buildLabel, bool? uk = null)
    {
        if (ConnectedPerson is { } person)
        {
            string identity = T(uk, $"Sending for {person.Name}", $"Від імені: {person.Name}");
            return $"{identity} · {buildLabel}";
        }
        return buildLabel;
    }

    public string SourceSummaryLine(bool? uk = null)
    {
        string name = FolderDisplayName;
        string allYears = T(uk, "All years", "Усі роки");
        return string.IsNullOrEmpty(name) ? allYears : $"{name} · {allYears}";
    }

    public bool BeginScan(EntrySourceKind kind, string? folderPath)
    {
        if (Busy || string.IsNullOrWhiteSpace(folderPath)) return false;
        SourceKind = kind;
        FolderPath = folderPath;
        FolderChecked = false;
        Problem = null;
        Unreachable = false;
        IsConnected = false;
        OfferedLibrary = null;
        Busy = true;
        StatusText = T(null, "Reading this folder…", "Читаємо цю папку…");
        Page = EntryPage.Reading;
        return true;
    }

    public void FinishScanSuccess(int photos, int videos, bool hasPeopleLabels, bool forceClassic = false)
    {
        Busy = false;
        FoundPhotos = photos;
        FoundVideos = videos;
        Problem = null;
        if (forceClassic)
        {
            Guided = false;
            Page = EntryPage.Classic;
            return;
        }
        Guided = true;
        if (SourceKind == EntrySourceKind.Folder && !hasPeopleLabels)
        {
            FolderChecked = false;
            Page = EntryPage.FolderConfirm;
            return;
        }
        Page = EntryPage.Code;
        EditingAddress = string.IsNullOrWhiteSpace(Address);
        EnteringCode = true;
        Unreachable = false;
    }

    public void FinishScanDenied(string? message = null)
    {
        Busy = false;
        Guided = false;
        Problem = message;
        Page = EntryPage.Denied;
    }

    public void FinishScanCancelled()
    {
        Busy = false;
        Problem = null;
        Page = EntryPage.Source;
    }

    public void FinishScanFailed(string message)
    {
        Busy = false;
        Problem = message;
        Page = EntryPage.Source;
    }

    public bool ContinueFromFolderConfirm()
    {
        if (Busy || Page != EntryPage.FolderConfirm || !FolderChecked) return false;
        Page = EntryPage.Code;
        EditingAddress = string.IsNullOrWhiteSpace(Address);
        EnteringCode = true;
        Unreachable = false;
        Problem = null;
        return true;
    }

    public void EditAddress()
    {
        if (Busy) return;
        EditingAddress = true;
        Problem = null;
    }

    public void EditCode()
    {
        if (Busy) return;
        EnteringCode = true;
        Problem = null;
    }

    public string? BlockedReason(bool? uk = null)
    {
        switch (Page)
        {
            case EntryPage.Source:
                return string.IsNullOrWhiteSpace(FolderPath)
                    ? T(uk, "Choose a folder to continue.", "Виберіть папку, щоб продовжити.")
                    : null;
            case EntryPage.FolderConfirm:
                return FolderChecked
                    ? null
                    : T(uk, "Confirm you checked the folder first.", "Спочатку підтвердіть, що перевірили папку.");
            case EntryPage.Reading:
                return T(uk, "Reading this folder…", "Читаємо цю папку…");
            case EntryPage.Denied:
                return null;
            case EntryPage.Code:
                if (Busy)
                    return T(uk, "Connecting…", "Під’єднуємося…");
                if (OfferedLibrary != null && ConnectedPerson != null)
                    return T(uk, "Choose which library to use.", "Виберіть медіатеку.");
                if (IsConnected)
                    return null;
                if (Unreachable && !EditingAddress && !EnteringCode)
                    return T(uk, "Connect to match names.", "Під’єднайтеся, щоб зіставити імена.");
                if (string.IsNullOrWhiteSpace(Address))
                    return T(uk, "Enter the album address.", "Введіть адресу альбому.");
                if (!IsValidOrigin(Address))
                    return T(uk, "Check the album address.", "Перевірте адресу альбому.");
                if (!string.IsNullOrWhiteSpace(CodeText) && ConnectCode.Digits(CodeText) == null)
                    return T(uk, "Enter all 12 digits.", "Введіть усі 12 цифр.");
                return null;
            default:
                return null;
        }
    }

    public bool BeginConnect(bool allowRetryWhenUnreachable = false)
    {
        if (Busy || Page != EntryPage.Code) return false;
        if (IsConnected)
        {
            if (OfferedLibrary != null && ConnectedPerson != null) return false;
            Page = EntryPage.Family;
            return true;
        }
        if (allowRetryWhenUnreachable && Unreachable)
        {
            if (!IsValidOrigin(Address)) return false;
            if (!string.IsNullOrWhiteSpace(CodeText) && ConnectCode.Digits(CodeText) == null) return false;
        }
        else if (BlockedReason() != null)
        {
            return false;
        }
        Busy = true;
        Problem = null;
        Unreachable = false;
        return true;
    }

    public void FinishConnectSuccess(string albumName, SendsForPerson? person, AlbumLibrary? offered, bool codeOffered)
    {
        Busy = false;
        IsConnected = true;
        AlbumName = albumName;
        ConnectedPerson = person;
        OfferedLibrary = offered;
        CodeOffered = codeOffered;
        Unreachable = false;
        Problem = null;
        EditingAddress = false;
        if (person != null)
        {
            CodeText = "";
            EnteringCode = false;
        }
    }

    public void FinishConnectUnreachable(string? message = null)
    {
        Busy = false;
        IsConnected = false;
        Unreachable = true;
        Problem = message;
        EditingAddress = false;
        EnteringCode = false;
    }

    public void FinishConnectError(string message, bool fallbackToClassic = false)
    {
        Busy = false;
        Problem = message;
        Unreachable = false;
        if (fallbackToClassic) Page = EntryPage.Classic;
    }

    public void ResolveSameLibrary()
    {
        OfferedLibrary = null;
    }

    public void OpenCodeEntry()
    {
        if (Busy) return;
        IsConnected = false;
        OfferedLibrary = null;
        Unreachable = false;
        EnteringCode = true;
        Problem = null;
    }

    public void ConnectLater()
    {
        if (Busy) return;
        CodeText = "";
        Problem = null;
        Unreachable = false;
        Page = EntryPage.Classic;
    }

    public void EnterFamily()
    {
        if (Busy) return;
        Page = EntryPage.Family;
    }

    public void EnterMedia()
    {
        if (Busy) return;
        Page = EntryPage.Media;
    }

    public void EnterReview()
    {
        if (Busy) return;
        Page = EntryPage.Review;
    }

    public void EnterSending()
    {
        if (Busy) return;
        Page = EntryPage.Sending;
    }

    public bool OpenSettings(EntryPage returnPage)
    {
        if (Busy) return false;
        SettingsReturnPage = returnPage == EntryPage.Settings ? SettingsReturnPage : returnPage;
        Page = EntryPage.Settings;
        return true;
    }

    public bool CloseSettings()
    {
        if (Page != EntryPage.Settings) return false;
        Page = SettingsReturnPage;
        return true;
    }

    public bool GoBack(bool videosOnly = false)
    {
        if (Busy) return false;
        if (Page == EntryPage.Source) return false;
        if (Page == EntryPage.Review)
        {
            Page = EntryPage.Media;
            return true;
        }
        if (Page == EntryPage.Media)
        {
            Page = videosOnly ? EntryPage.Code : EntryPage.Family;
            return true;
        }
        if (Page == EntryPage.Family)
        {
            Page = EntryPage.Code;
            return true;
        }
        if (Page == EntryPage.Code)
        {
            IsConnected = false;
            OfferedLibrary = null;
            Unreachable = false;
            Problem = null;
            CodeText = "";
            if (SourceKind == EntrySourceKind.Folder && FolderChecked)
            {
                Page = EntryPage.FolderConfirm;
                return true;
            }
            Guided = false;
            Page = EntryPage.Source;
            return true;
        }
        if (Page is EntryPage.FolderConfirm or EntryPage.Denied)
        {
            Problem = null;
            Page = EntryPage.Source;
            return true;
        }
        return false;
    }

    public void SwitchToClassic(bool rememberPreference = false)
    {
        if (Busy) return;
        if (rememberPreference) PrefersClassic = true;
        Page = EntryPage.Classic;
    }

    public void ResetToSource()
    {
        if (Busy) return;
        Guided = false;
        IsConnected = false;
        ConnectedPerson = null;
        OfferedLibrary = null;
        CodeOffered = false;
        Unreachable = false;
        Problem = null;
        CodeText = "";
        FolderChecked = false;
        FoundPhotos = 0;
        FoundVideos = 0;
        Page = PrefersClassic ? EntryPage.Classic : EntryPage.Source;
    }

    public void ClearProblemOnInput()
    {
        if (!Busy) Problem = null;
    }
}
