using OurDays.Desktop;
using OurDays.Import;
using static CheckHelpers;

/// Pure-C# unit tests for Windows Fluent Step 10 Media & Check state:
/// media picker (Photos / Videos / Both), dates & people summaries, automatic video lookup without asking,
/// single progress bar, Stop preserving choices and saved answers, criteria invalidation,
/// "Review selection now" during long search, and video-unsupported blocking rules.
static class ImportMediaChecks
{
    private static readonly Limits DefaultLimits = new(true, true, true, 40_000_000, 300, ["jpeg", "png"]);
    private static readonly VideoLimits DefaultVideoLimits = new(
        Version: 1, MaxBytes: 4_000_000_000L, MaxBatch: 50, ChunkBytes: 4_000_000,
        FreeBytes: 20_000_000_000L, Formats: ["mp4", "mov"], FileTime: true, KeepOut: true);

    private static Destination MakeAlbum(bool unlabelled = true, bool minimumMembers = true)
    {
        var members = new[]
        {
            new Member("lia", "Lia", [], "person", "family"),
            new Member("mira", "Mira", [], "person", "family"),
            new Member("theo", "Theo", [], "person", "relatives"),
            new Member("alex", "Alex", [], "person", "family")
        };
        return new Destination(
            new Uri("http://127.0.0.1:8770/"),
            new AlbumInfo(2, "Willow family", members, AlbumId: "one", Generation: 1,
                UnlabelledImport: unlabelled, MinimumMembers: minimumMembers),
            DefaultLimits);
    }

    private static Library MakeTakeout(int videoFiles)
    {
        var items = new[]
        {
            new Photo(@"C:\Takeout\p1.jpg", "p1.jpg", 1000, DateTime.UtcNow, new Metadata(Match.Matched, ["Lia"], null, null, false, false, false)),
            new Photo(@"C:\Takeout\p2.jpg", "p2.jpg", 1001, DateTime.UtcNow, new Metadata(Match.Matched, ["Mira"], null, null, false, false, false)),
            new Photo(@"C:\Takeout\p3.jpg", "p3.jpg", 1002, DateTime.UtcNow, new Metadata(Match.Matched, ["Theo"], null, null, false, false, false)),
            new Photo(@"C:\Takeout\p4.jpg", "p4.jpg", 1003, DateTime.UtcNow, new Metadata(Match.Matched, ["Alex"], null, null, false, false, false))
        };
        return new Library(@"C:\Takeout", IsTakeout: true, items, Skipped: 0) { VideoFiles = videoFiles };
    }

    internal static void Run()
    {
        var lib = MakeTakeout(videoFiles: 3);
        var album = MakeAlbum();
        var sel = new Selection(lib, album);
        sel.Rules["Lia"].Include = album.Info.Members[0];
        sel.Rules["Mira"].Include = album.Info.Members[1];
        sel.Rules["Theo"].Include = album.Info.Members[2];
        sel.Rules["Alex"].KeepOut = true;
        sel.Rules["Alex"].Include = null;

        var state = new ImportMediaState();
        state.Attach(sel, MediaChoice.Both, hasVideosInSource: true);

        // 1. Initial Media state: Both chosen, auto video lookup needs NO question before looking at videos.
        Check(state.StepNumber == 4 && state.MediaMode == MediaChoice.Both && state.WantsVideos && !state.VideosOnly,
            "Initial Media state with videos defaults to Both on Step 4");
        Check(state.NeedsAutoVideoLookup, "Source with videos triggers automatic video lookup without asking a question");
        Check(state.PeopleRulesSummary(uk: false) == "2 family members · 1 relative · 1 kept out",
            $"Unexpected PeopleRulesSummary: '{state.PeopleRulesSummary(uk: false)}'");
        Check(state.DatesTitle(uk: false) == "All years" && state.DatesSubtitle(uk: false) == "Entire Takeout export",
            "Default dates show All years / Entire Takeout export");
        Check(state.BlockedReason(uk: false) == null, "Valid selection is ready for Check selection");

        // 2. Date choice updates title & subtitle; Back from VideosOnly skips Family -> Code.
        sel.SetStartDate(new DateOnly(2025, 11, 1));
        state.NotifyCriteriaChanged();
        Check(state.DatesTitle(uk: false) == "From 1 November 2025", $"Unexpected date title: '{state.DatesTitle(uk: false)}'");
        var entry = new ImportEntryState();
        entry.BeginScan(EntrySourceKind.Takeout, @"C:\Takeout");
        entry.FinishScanSuccess(4, 3, hasPeopleLabels: true);
        entry.FinishConnectSuccess("Willow family", null, null, false);
        entry.BeginConnect(); // -> Family
        entry.EnterMedia();
        Check(entry.Page == EntryPage.Media && entry.StepNumber == 4, "Entry transitions into Media (Step 4)");
        Check(entry.GoBack(videosOnly: true) && entry.Page == EntryPage.Code, "Back from VideosOnly Media skips Family -> Code");
        entry.BeginConnect();
        entry.EnterMedia();
        Check(entry.GoBack(videosOnly: false) && entry.Page == EntryPage.Family, "Back from Photos/Both Media returns to Family");

        // 3. Album without video support: Both still allows checking photos; VideosOnly blocks with explanation.
        var noVideos = new VideoOffer(Limits: null, Unavailable: null);
        state.UpdateVideos(noVideos, videoLibrary: null);
        Check(!state.VideosSupported && state.BlockedReason(uk: false) == null,
            "Both mode stays unblocked when album lacks video support (photos still go)");
        Check(state.VideoAvailabilityWarning(uk: false)?.Contains("Until then, only photos can be sent.") == true,
            "Both mode notes that only photos can be sent");
        Check(state.SetMediaMode(MediaChoice.Videos), "Switch to VideosOnly");
        Check(state.BlockedReason(uk: false) != null, "VideosOnly must block when album does not take videos");

        // Album WITH video support + At least two without album minimumMembers -> VideosOnly blocks.
        var noMinAlbum = MakeAlbum(unlabelled: true, minimumMembers: false);
        var noMinSel = new Selection(lib, noMinAlbum);
        noMinSel.SetMinimum(2);
        var noMinState = new ImportMediaState();
        noMinState.Attach(noMinSel, MediaChoice.Videos, hasVideosInSource: true, offer: new VideoOffer(DefaultVideoLimits, null));
        Check(!noMinState.VideosSupported && noMinState.BlockedReason(uk: false)?.Contains("At least two") == true,
            "VideosOnly with At least two must block when album lacks minimumMembers support");

        // 4. Single progress bar + Stop keeps choices and saved answers + criteria invalidation.
        state.SetMediaMode(MediaChoice.Both);
        state.UpdateVideos(new VideoOffer(DefaultVideoLimits, null), videoLibrary: lib);
        Check(state.VideosSupported && !state.NeedsAutoVideoLookup, "Once video offer & library loaded, auto lookup is complete");

        state.BeginCheck(MediaCheckPhase.CheckingVideos, total: 10);
        Check(state.IsChecking && state.StepNumber == 5 && !state.CanReviewNow,
            "Video check enters Step 5 with Review selection now disabled");
        state.UpdateProgress(MediaCheckPhase.CheckingVideos, 4, 10);
        Check(state.CheckingStatusTitle(uk: false) == "4 of 10 items checked",
            $"Unexpected progress title: '{state.CheckingStatusTitle(uk: false)}'");

        // Transition single bar to FamilySearch with photos ready -> CanReviewNow becomes true, answers saved!
        state.UpdateProgress(MediaCheckPhase.FamilySearch, 8, 12, photosReady: true);
        Check(state.CanReviewNow && state.SavedAnswersCount == 8,
            "FamilySearch with photos ready enables Review selection now and saves 8 answers");

        // Stop keeps ALL choices AND the 8 saved answers!
        state.StopCheck();
        Check(!state.IsChecking && state.StepNumber == 4 && state.SavedAnswersCount == 8 && state.MediaMode == MediaChoice.Both,
            "Stop must return to Step 4 while keeping MediaMode and 8 saved answers");

        // Re-entering check with unchanged criteria resumes from 8 of 12!
        state.BeginCheck(MediaCheckPhase.FamilySearch, total: 12, photosReady: true);
        Check(state.CheckDone == 8 && state.CanReviewNow,
            "Next check with unchanged criteria reuses the 8 saved answers");

        // "Review selection now" leaves checking screen while keeping background search alive!
        Check(state.ReviewSelectionNow() && !state.IsChecking && state.BackgroundCheckContinuing && state.SavedAnswersCount == 8,
            "ReviewSelectionNow leaves checking view while keeping background search and answers alive");

        // Changing criteria invalidates stale saved answers cleanly.
        state.FinishCheck();
        state.SetMediaMode(MediaChoice.Photos);
        Check(state.SavedAnswersCount == 0, "Changing media criteria invalidates stale saved answers");

        // 5. Step 10 polish: UK count formatting ("2 048", never "2,048") & "Why this takes time" during FamilySearch.
        Check(ImportEntryState.FormatCount(2048, uk: false) == "2,048", "EN count formatting");
        string uk2048 = ImportEntryState.FormatCount(2048, uk: true);
        Check(!uk2048.Contains(',') && uk2048.Replace('\u00A0', ' ') == "2 048",
            $"UK count formatting must use space, got '{uk2048}'");
        state.BeginCheck(MediaCheckPhase.CheckingVideos, total: 2048);
        state.UpdateProgress(MediaCheckPhase.CheckingVideos, 816, 2048);
        string ukStatus = state.CheckingStatusTitle(uk: true);
        Check(!ukStatus.Contains(',') && ukStatus.Replace('\u00A0', ' ').Contains("2 048"),
            $"UK CheckingStatusTitle must format 2048 with space, got '{ukStatus}'");
        Check(state.WhyTakesTimeDetail(uk: false).Contains("large videos"),
            "Video checking phase explains reading large videos");
        state.UpdateProgress(MediaCheckPhase.FamilySearch, 10, 50, photosReady: true);
        Check(state.WhyTakesTimeDetail(uk: false).Contains("compares each photo")
            && !state.WhyTakesTimeDetail(uk: false).Contains("large videos"),
            "FamilySearch phase must explain comparing photos with family, not videos");
        Check(state.WhyTakesTimeDetail(uk: true).Contains("порівнює кожне фото")
            && !state.WhyTakesTimeDetail(uk: true).Contains("великих відео"),
            "UK FamilySearch phase must explain comparing photos with family, not videos");
        state.FinishCheck();

        // 6. Family search UI state guards: no search without code, none while learning, default ON on later import, Silent sentence.
        var codedAlbum = MakeAlbum() with { Info = MakeAlbum().Info with { People = 1 } };
        var codedSel = new Selection(lib, codedAlbum);
        codedSel.Rules["Lia"].Include = codedAlbum.Info.Members[0];
        var lookState = new ImportMediaState();
        lookState.Attach(codedSel, MediaChoice.Photos, hasVideosInSource: false);

        // Without code: no toggle offered, quiet code hint shown.
        lookState.ConfigureFamilySearch(connectedWithCode: false, saved: null, hasUnnamedPhotos: true);
        Check(!lookState.CanOfferFamilySearch && !lookState.FamilySearchEnabled && lookState.ShowFamilySearchNeedsCodeNote,
            "Uncoded album must never offer family search toggle");

        // With code, first import -> offered, default OFF.
        lookState.ConfigureFamilySearch(connectedWithCode: true, saved: null, hasUnnamedPhotos: true);
        Check(lookState.CanOfferFamilySearch && !lookState.FamilySearchOn && !lookState.FamilySearchEnabled,
            "First import with code offers family search default OFF");

        // With code, later import -> offered, default ON.
        var laterSaved = codedSel.ExportState(null) with
        {
            Receipts = new Dictionary<string, SavedReceipt>(StringComparer.Ordinal)
            {
                ["earlier-photo"] = new("2025-05-01T12:00:00Z", "added")
            }
        };
        lookState.ConfigureFamilySearch(connectedWithCode: true, saved: laterSaved, hasUnnamedPhotos: true);
        Check(lookState.CanOfferFamilySearch && lookState.FamilySearchOn && lookState.FamilySearchEnabled,
            "Later import with code defaults family search ON");

        // Album still learning -> hides toggle, shows learning note.
        lookState.SetFamilySearchLearning(true);
        Check(!lookState.CanOfferFamilySearch && !lookState.FamilySearchEnabled && lookState.ShowFamilySearchLearningNote,
            "Learning album must hide family search toggle and show learning note");

        // Silent end keeps answers and formats notice sentence; unreadable count & HEIC hint also included.
        lookState.ConfigureFamilySearch(connectedWithCode: true, saved: laterSaved, hasUnnamedPhotos: true, learning: false);
        lookState.ApplyLookResult(new LookResult(LookEnd.Silent, ["u1.jpg", "u2.jpg"], ["u3.jpg"], ["u4.jpg"],
            new LookProgress(4, 3, 2, 1, false), UnreadableCount: 2, UnreadableHeicCount: 1));
        string? silentNotice = lookState.FamilySearchNotice(uk: false);
        Check(silentNotice != null
            && silentNotice.Contains("The album does not answer. The next import looks at the rest.")
            && silentNotice.Contains("3 matches kept so far.")
            && silentNotice.Contains("2 photos could not be opened")
            && silentNotice.Contains("HEIC"),
            $"Unexpected Silent+HEIC notice: '{silentNotice}'");

        // Finished with unreadable photo still reports unreadable sentence.
        lookState.ApplyLookResult(new LookResult(LookEnd.Finished, ["u1.jpg"], [], ["u2.jpg"],
            new LookProgress(2, 1, 1, 0, false), UnreadableCount: 1, UnreadableHeicCount: 0));
        string? unreadOnly = lookState.FamilySearchNotice(uk: false);
        Check(unreadOnly != null && unreadOnly.Contains("1 photo could not be opened") && !unreadOnly.Contains("HEIC"),
            $"Unexpected Finished+unreadable notice: '{unreadOnly}'");

        Console.WriteLine("Windows Fluent media & check state checks (media picker, dates, auto video lookup, single bar, Stop keeps answers, Review now, family look) passed.");
    }
}
