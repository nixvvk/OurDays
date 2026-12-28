using OurDays.Desktop;
using OurDays.Import;
using static CheckHelpers;

/// Pure-C# unit tests for Step 12 Part 1 (Sending, Background Handoff, Paused, Finished, Settings, Start over):
/// - "You can close this window" (CanCloseWindow) is strictly FALSE while uploading or while videos remain
/// - CanCloseWindow becomes TRUE only once files reach the album and no videos remain
/// - "Your first photos are ready" is hidden at 0 sent and shown once items arrive
/// - Finished counts & cards (Added, Waiting / Review N, Already, Attention/Failed/Skipped/Warning)
/// - Settings draft/Commit/Cancel semantics and Start over confirmation state transitions
/// - Bilingual EN/UK wording and EntryPage transitions
static class ImportSendAndSettingsChecks
{
    internal static void Run()
    {
        CheckSendStateInvariants();
        CheckSettingsStateInvariants();
        CheckEntryPageTransitions();
        Console.WriteLine("Windows Fluent Step 12 Sending, Finished, and Settings state checks passed.");
    }

    private static void CheckSendStateInvariants()
    {
        var s = new ImportSendState();

        // 1. Uploading photos + videos: CanCloseWindow MUST be false, FirstPhotosReady hidden at 0.
        s.BeginUpload("Willow family", "Google Photos Takeout", "All years", plannedPhotos: 10, plannedVideos: 2, alreadyKnown: 3, uk: false);
        Check(s.Phase == SendPhase.Uploading, "BeginUpload starts in Uploading phase");
        Check(!s.CanCloseWindow, "CanCloseWindow must be FALSE while uploading");
        Check(!s.ShowFirstPhotosReadyCard, "First photos ready card must be hidden before any item arrives");
        Check(s.HeadingText(uk: false) == "Sending to Willow family", $"Unexpected EN sending title: '{s.HeadingText(uk: false)}'");
        Check(s.HeadingText(uk: true) == "Надсилання до альбому «Willow family»", $"Unexpected UK sending title: '{s.HeadingText(uk: true)}'");
        Check(s.SubtitleText(uk: false).Contains("3 items already in the album"), $"Expected already-known note in subtitle, got '{s.SubtitleText(uk: false)}'");

        // 2. Photo progress updates counts and progress bar, but neither CanCloseWindow nor FirstPhotosReady is true yet.
        s.ApplyProgressText("Sending photo 4 of 10…", uk: false);
        Check(s.SentCount == 4 && s.TotalCount == 12 && !s.IsIndeterminate && s.ProgressPercent > 30,
            $"Expected determinate progress 4/12, got {s.SentCount}/{s.TotalCount} ({s.ProgressPercent:F1}%)");
        Check(!s.ShowFirstPhotosReadyCard, "First photos ready card must stay FALSE until the album actually reports BgAdded > 0");
        Check(!s.CanCloseWindow, "CanCloseWindow must stay FALSE while photos are uploading");

        // 3. Retry notice sets and clears cleanly.
        s.ApplyProgressText("Connection interrupted — retrying (1 of 3)…", uk: false);
        Check(s.RetryNotice?.Contains("Connection interrupted") == true, "RetryNotice must appear on transient disconnect");
        s.ApplyProgressText("Sending photo 5 of 10…", uk: false);
        Check(s.RetryNotice == null, "RetryNotice must clear once upload resumes");

        // 4. Video progress keeps CanCloseWindow strictly FALSE (even if a photo handoff happened earlier).
        s.ApplyVideoProgress(new VideoProgress(VideoStep.Sending, 1, 2, 12_000_000, 48_000_000), uk: false);
        Check(s.HasRemainingVideos && !s.HandedOff && !s.CanCloseWindow,
            "CanCloseWindow must be FALSE while videos are still uploading");
        Check(Math.Abs(s.ProgressPercent - 25.0) < 0.5 && s.StatusHeadline.Contains("Video 1 of 2"),
            $"Unexpected video progress: {s.StatusHeadline} ({s.ProgressPercent:F1}%)");

        // 5. Background handoff after all files reach the album -> CanCloseWindow becomes TRUE,
        //    and ShowFirstPhotosReadyCard stays FALSE while Added == 0, turning TRUE only once Added > 0!
        var stages = new ProcessingStage[]
        {
            new("documents", 10, 10, Active: false, Failed: false),
            new("faces", 4, 10, Active: true, Failed: false),
            new("series", 0, 10, Active: false, Failed: false)
        };
        s.ApplyBackgroundProgress(new BackgroundRunProgress(
            State: "processing", HandedOff: true, TrackingProcessing: true,
            Total: 10, Checked: 10, Added: 0, AlreadyInAlbum: 0, Waiting: 0, Failed: 0, Blocked: 0,
            SecondsRemaining: 120, Stages: stages));
        Check(s.Phase == SendPhase.BackgroundHandoff && s.CanCloseWindow && !s.HasRemainingVideos,
            "CanCloseWindow must become TRUE once all files have been handed off to the album");
        Check(!s.ShowFirstPhotosReadyCard, "First photos ready card must stay FALSE while BgAdded == 0");

        s.ApplyBackgroundProgress(new BackgroundRunProgress(
            State: "processing", HandedOff: true, TrackingProcessing: true,
            Total: 10, Checked: 10, Added: 6, AlreadyInAlbum: 2, Waiting: 2, Failed: 0, Blocked: 0,
            SecondsRemaining: 120, Stages: stages));
        Check(s.ShowFirstPhotosReadyCard, "First photos ready card becomes TRUE once BgAdded > 0");
        Check(s.HeadingText(uk: false) == "Your files have reached the album",
            $"Unexpected handoff title: '{s.HeadingText(uk: false)}'");
        Check(s.HeadingText(uk: true) == "Ваші файли надійшли до альбому",
            $"Unexpected UK handoff title: '{s.HeadingText(uk: true)}'");
        Check(s.SectionHeadingText(uk: false).Contains("about 2 min left"),
            $"Expected ETA in background section heading, got '{s.SectionHeadingText(uk: false)}'");

        // 6. Pause state.
        s.Pause("Stopped by user.", processingOnAlbum: false, canReturnToReview: true);
        Check(s.Phase == SendPhase.Paused && !s.CanCloseWindow && s.CanReturnToReview && !s.IsProcessingOnAlbumResume,
            "Paused upload must allow Resume and Back to review");

        // 7. Finished clean outcome (photos + videos, some waiting, some already in album).
        var cleanOutcome = new ImportOutcome(
            new SendOutcome(new Summary(Added: 8, AlreadyInAlbum: 2, Waiting: 2, Failed: 0), ResumeReport.Empty, []),
            new VideoOutcome(new Summary(Added: 2, AlreadyInAlbum: 0, Waiting: 1, Failed: 0), []));
        s.FinishWithOutcome(cleanOutcome, uk: false);
        Check(s.Phase == SendPhase.Finished && s.CanCloseWindow && !s.NeedsAttention,
            "Clean Finished outcome must not flag NeedsAttention");
        Check(s.AddedTotal == 10 && s.WaitingTotal == 3 && s.AlreadyTotal == 2 && s.AccountedTotal == 15,
            $"Unexpected finished totals: added={s.AddedTotal}, waiting={s.WaitingTotal}, already={s.AlreadyTotal}");
        Check(s.HeadingText(uk: false) == "Your import is complete" && s.HeadingText(uk: true) == "Імпорт завершено",
            "Clean finished heading mismatch");
        Check(s.ReviewWaitingButtonText(uk: false) == "Review 3" && s.ReviewWaitingButtonText(uk: true) == "Переглянути 3",
            "Review waiting button text mismatch");

        // 8. Finished outcome with failures & skipped files flags NeedsAttention.
        var attentionOutcome = new ImportOutcome(
            new SendOutcome(new Summary(Added: 5, AlreadyInAlbum: 0, Waiting: 0, Failed: 2, Refused: 1),
                ResumeReport.Empty, [new SkippedFile("locked.jpg", SkipReason.FileInUse)], Warning: "Disk nearly full."),
            null);
        s.FinishWithOutcome(attentionOutcome, uk: false);
        Check(s.NeedsAttention && s.HeadingText(uk: false) == "Some items need attention",
            "Failed/skipped/warning outcome must flag NeedsAttention");
        string details = s.AttentionDetailsText(uk: false);
        Check(details.Contains("Could not add 2 items") && details.Contains("refused 1") && details.Contains("Disk nearly full"),
            $"Expected detailed attention note, got '{details}'");

        // 9. BeginFollowBackground without known album name uses "Your album" (not URL) until SetAlbumName is called.
        s.BeginFollowBackground("", "Google Photos Takeout", receivedCount: 12, uk: false);
        Check(s.Phase == SendPhase.BackgroundHandoff && s.CanCloseWindow && !s.ShowFirstPhotosReadyCard,
            "BeginFollowBackground starts in BackgroundHandoff with CanCloseWindow=true and ShowFirstPhotosReadyCard=false");
        Check(s.SubtitleText(uk: false).StartsWith("Your album ·", StringComparison.Ordinal)
            && s.SubtitleText(uk: true).StartsWith("Ваш альбом ·", StringComparison.Ordinal),
            $"Expected friendly fallback before connect, got '{s.SubtitleText(uk: false)}'");
        s.SetAlbumName("Willow family");
        Check(s.SubtitleText(uk: false).StartsWith("Willow family ·", StringComparison.Ordinal),
            $"Expected album name after SetAlbumName, got '{s.SubtitleText(uk: false)}'");
    }

    private static void CheckSettingsStateInvariants()
    {
        var st = new ImportSettingsState();
        st.Open(
            sourceDisplayName: "Google Photos Takeout",
            hasLoadedLibrary: true,
            canConfigureFamilySearch: true,
            familySearchOn: true,
            canChangePeopleRules: true,
            includedPeopleCount: 4,
            keptOutPeopleCount: 1,
            largeText: false);

        Check(st.Mode == SettingsMode.Main && !st.HasChanges, "Settings starts in Main with no unsaved changes");
        Check(st.HeadingText(uk: false) == "Import settings" && st.HeadingText(uk: true) == "Параметри імпорту",
            "Settings title mismatch");
        Check(st.PeopleRulesSubtitle(uk: false).Contains("4 included") && st.PeopleRulesSubtitle(uk: false).Contains("1 kept out"),
            $"Unexpected people rules subtitle: '{st.PeopleRulesSubtitle(uk: false)}'");

        // Draft edits + Cancel (Discard) must not commit.
        st.DraftFamilySearchOn = false;
        st.DraftLargeText = true;
        Check(st.HasChanges, "Draft toggles must mark HasChanges");
        st.Discard();
        Check(st.DraftFamilySearchOn && !st.DraftLargeText && !st.HasChanges,
            "Discard must restore initial values");

        // Draft edits + Commit must persist new initial baseline.
        st.DraftFamilySearchOn = false;
        st.Commit();
        Check(!st.InitialFamilySearchOn && !st.HasChanges, "Commit must update initial values");

        // Start over confirmation sub-mode + back.
        st.OpenStartOverConfirm();
        Check(st.Mode == SettingsMode.StartOverConfirm
            && st.HeadingText(uk: false) == "Start over with this library?"
            && st.HeadingText(uk: true) == "Почати спочатку з цією медіатекою?",
            "Start over confirmation heading mismatch");
        Check(st.BackFromStartOverConfirm() && st.Mode == SettingsMode.Main,
            "BackFromStartOverConfirm must return to Main settings");
    }

    private static void CheckEntryPageTransitions()
    {
        var entry = new ImportEntryState();
        entry.BeginScan(EntrySourceKind.Takeout, @"C:\Takeout");
        entry.FinishScanSuccess(10, 0, hasPeopleLabels: true);
        entry.FinishConnectSuccess("Willow family", new SendsForPerson("mira", "Mira"), null, false);
        entry.BeginConnect();
        entry.EnterMedia();
        entry.EnterReview();
        Check(entry.OpenSettings(EntryPage.Review) && entry.Page == EntryPage.Settings && entry.SettingsReturnPage == EntryPage.Review,
            "OpenSettings from Review must remember Review as return page");
        Check(entry.CloseSettings() && entry.Page == EntryPage.Review,
            "CloseSettings must return to Review");
        entry.EnterSending();
        Check(entry.Page == EntryPage.Sending, "EnterSending must transition to EntryPage.Sending");
        Check(entry.OpenSettings(EntryPage.Sending) && entry.Page == EntryPage.Settings,
            "OpenSettings from Sending must open Settings");
        entry.EnterFamily();
        Check(entry.Page == EntryPage.Family, "EnterFamily from Settings must open Family even when opened from Sending");
        string status = entry.StatusLineWithoutStep("Our Days 0.1.0", uk: false);
        Check(status == "Sending for Mira · Our Days 0.1.0" && !status.Contains("Step "),
            $"StatusLineWithoutStep must omit Step prefix: '{status}'");
    }
}
