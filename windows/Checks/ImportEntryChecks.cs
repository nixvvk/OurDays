using OurDays.Desktop;
using OurDays.Import;
using static CheckHelpers;

/// Pure-C# unit tests for Windows Fluent Step 8 entry state (Source, FolderConfirm, Denied, Code, Error).
static class ImportEntryChecks
{
    internal static void Run()
    {
        // 1. Feature switch is OFF by default and enables via --new-ui or OURDAYS_NEW_UI=1|true.
        Check(!ImportEntryState.IsNewUiEnabled([], _ => null), "New UI must stay OFF by default");
        Check(!ImportEntryState.IsNewUiEnabled(["--uk"], _ => "0"), "OURDAYS_NEW_UI=0 must stay OFF");
        Check(ImportEntryState.IsNewUiEnabled(["--new-ui"], _ => null), "--new-ui must enable new UI");
        Check(ImportEntryState.IsNewUiEnabled([], k => k == ImportEntryState.NewUiEnvVar ? "1" : null), "OURDAYS_NEW_UI=1 must enable new UI");
        Check(ImportEntryState.IsNewUiEnabled([], k => k == ImportEntryState.NewUiEnvVar ? "true" : null), "OURDAYS_NEW_UI=true must enable new UI");

        // 2. Initial Source state blocks Continue until a folder is chosen.
        var state = new ImportEntryState();
        Check(state.Page == EntryPage.Source && state.StepNumber == 1, "Initial state must be Source (Step 1)");
        Check(state.BlockedReason(uk: false) == "Choose a folder to continue.", "EN source blocked text");
        Check(state.BlockedReason(uk: true) == "Виберіть папку, щоб продовжити.", "UK source blocked text");
        Check(state.StepStatusLine("Our Days 0.1.0", uk: false) == "Step 1 of 5 · Our Days 0.1.0",
            $"Unexpected EN status line before connect: {state.StepStatusLine("Our Days 0.1.0", uk: false)}");
        Check(state.StepStatusLine("Our Days 0.1.0", uk: true) == "Крок 1 із 5 · Our Days 0.1.0",
            $"Unexpected UK status line before connect: {state.StepStatusLine("Our Days 0.1.0", uk: true)}");
        Check(!state.BeginScan(EntrySourceKind.Takeout, ""), "Empty folder path must be rejected");
        Check(!state.GoBack(), "GoBack on Source must return false");

        // 3. Unlabelled photo folder routes through FolderConfirm (Win-folder) and requires checkbox.
        Check(state.BeginScan(EntrySourceKind.Folder, @"C:\Users\Family\Winter walks"), "BeginScan folder");
        Check(state.Page == EntryPage.Reading && state.Busy, "Scan enters Reading");
        Check(!state.BeginScan(EntrySourceKind.Takeout, @"C:\Other"), "Double BeginScan while busy must be rejected");
        Check(!state.GoBack(), "GoBack while busy must be blocked");
        state.FinishScanSuccess(photos: 14, videos: 2, hasPeopleLabels: false);
        Check(state.Page == EntryPage.FolderConfirm && !state.Busy && state.Guided, "Unlabelled folder enters FolderConfirm");
        Check(state.FolderDisplayName == "Winter walks", $"Expected folder display name 'Winter walks', got '{state.FolderDisplayName}'");
        Check(state.BlockedReason(uk: false) == "Confirm you checked the folder first.", "Unchecked folder must block Continue");
        Check(state.BlockedReason(uk: true) == "Спочатку підтвердіть, що перевірили папку.", "UK unchecked folder guidance");
        Check(!state.ContinueFromFolderConfirm(), "ContinueFromFolderConfirm must fail when unchecked");
        state.FolderChecked = true;
        Check(state.BlockedReason(uk: false) == null, "Checked folder unblocks Continue");
        Check(state.ContinueFromFolderConfirm() && state.Page == EntryPage.Code && state.StepNumber == 2,
            "Checked folder advances to Code (Step 2)");

        // 4. Back from Code returns to FolderConfirm for checked folder, then Source.
        Check(state.GoBack() && state.Page == EntryPage.FolderConfirm, "Back from Code returns to FolderConfirm");
        Check(state.GoBack() && state.Page == EntryPage.Source, "Back from FolderConfirm returns to Source");

        // 5. Access denied (Win-denied) keeps folder display name and lets user pick another or go Back.
        Check(state.BeginScan(EntrySourceKind.Takeout, @"D:\Exports\Winter export"), "BeginScan takeout");
        state.FinishScanDenied("Access denied");
        Check(state.Page == EntryPage.Denied && !state.Busy && state.FolderDisplayName == "Winter export",
            "Denied scan enters Denied with folder name preserved");
        Check(state.BlockedReason(uk: false) == null, "Denied page allows choosing another folder");
        Check(state.GoBack() && state.Page == EntryPage.Source, "Back from Denied returns to Source");

        // 6. Takeout with people labels goes straight to Code (Step 2); forceClassic goes to Classic.
        Check(state.BeginScan(EntrySourceKind.Takeout, @"D:\Exports\Winter export"), "BeginScan takeout 2");
        state.FinishScanSuccess(photos: 8, videos: 2, hasPeopleLabels: true, forceClassic: true);
        Check(state.Page == EntryPage.Classic && !state.Guided, "forceClassic routes directly to Classic");
        state.ResetToSource();
        Check(state.Page == EntryPage.Source, "ResetToSource returns to Source");

        Check(state.BeginScan(EntrySourceKind.Takeout, @"D:\Exports\Winter export"), "BeginScan takeout 3");
        state.FinishScanSuccess(photos: 8, videos: 2, hasPeopleLabels: true);
        Check(state.Page == EntryPage.Code && state.Guided && state.EditingAddress, "Takeout enters Code");

        // 7. Address & 12-digit code validation (matches Mac ImportEntryChecks).
        Check(state.BlockedReason(uk: false) == "Enter the album address.", "Blank address blocked");
        state.Address = "not a url";
        Check(state.BlockedReason(uk: false) == "Check the album address.", "Malformed address blocked");
        state.Address = "http://public.example";
        Check(state.BlockedReason(uk: false) == "Check the album address.", "Public HTTP address blocked");
        state.Address = "http://127.0.0.1:8770";
        Check(state.BlockedReason(uk: false) == null && state.IsHttpAddress, "Loopback HTTP address allowed");
        state.Address = "https://willow.example";
        Check(state.BlockedReason(uk: false) == null && !state.IsHttpAddress, "HTTPS address allowed with blank code");
        state.CodeText = "1234-56";
        Check(state.BlockedReason(uk: false) == "Enter all 12 digits.", "Partial code blocked");
        Check(state.BlockedReason(uk: true) == "Введіть усі 12 цифр.", "UK partial code blocked");
        Check(!state.BeginConnect(), "BeginConnect must reject partial code");
        state.CodeText = "1234-5678-9012";
        Check(state.BlockedReason(uk: false) == null, "12-digit code allowed");

        // 8. Unreachable album enters Win-error state and allows Try again or Connect later (Review locally).
        Check(state.BeginConnect() && state.Busy, "BeginConnect starts connecting");
        Check(state.BlockedReason(uk: false) == "Connecting…", "Busy shows Connecting…");
        Check(!state.GoBack(), "GoBack blocked while connecting");
        state.FinishConnectUnreachable("Can’t reach the album");
        Check(state.Page == EntryPage.Code && state.Unreachable && !state.Busy && !state.IsConnected, "Unreachable state active");
        Check(state.BlockedReason(uk: false) == "Connect to match names.", "Unreachable guidance text");
        Check(!state.BeginConnect(allowRetryWhenUnreachable: false), "Primary Match names disabled while unreachable");
        Check(state.BeginConnect(allowRetryWhenUnreachable: true) && state.Busy, "Try again retries connection");

        // 9. Connected + Same-library prompt blocks Continue until user answers Yes/No.
        var mira = new SendsForPerson("mira", "Mira");
        var offered = new AlbumLibrary("google-takeout", "old-lib", new AlbumLibraryDays(null, "2025-12-01"), null, ["mira"], 1);
        state.FinishConnectSuccess("Willow family", mira, offered, codeOffered: true);
        Check(state.IsConnected && state.AlbumName == "Willow family" && state.CodeText == "", "Connected clears code text");
        Check(state.StepStatusLine("Our Days 0.1.0", uk: false) == "Step 2 of 5 · Sending for Mira · Our Days 0.1.0",
            "Connected status line shows sender name");
        Check(state.BlockedReason(uk: false) == "Choose which library to use.", "Same-library prompt blocks Continue");
        Check(!state.BeginConnect(), "Continue blocked until same-library answered");
        state.ResolveSameLibrary();
        Check(state.BlockedReason(uk: false) == null, "Resolving same-library unblocks Continue");
        Check(state.BeginConnect() && state.Page == EntryPage.Family && state.StepNumber == 3,
            "Continue from connected Code advances to Family (Step 3)");
        Check(state.GoBack() && state.Page == EntryPage.Code && state.IsConnected,
            "Back from Family returns to connected Code without dropping connection");

        // 10. PrefersClassic ("Use previous layout") persists across ResetToSource.
        var classic = new ImportEntryState();
        classic.SwitchToClassic(rememberPreference: true);
        Check(classic.Page == EntryPage.Classic && classic.PrefersClassic, "SwitchToClassic remembers preference");
        classic.ResetToSource();
        Check(classic.Page == EntryPage.Classic, "ResetToSource stays in Classic when user chose previous layout");
    }
}
