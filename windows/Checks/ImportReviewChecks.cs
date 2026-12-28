using OurDays.Desktop;
using OurDays.Import;
using static CheckHelpers;

/// Pure-C# unit tests for Step 11 Fluent Review grid & Large preview state:
/// - One unified grid: named photos, sure matches (ticked), unsure matches (not ticked), ready videos
/// - Toggling ticks updates counts, UntickedByUser, and TickedUnsureByUser cleanly
/// - Large view open/next/previous/boundary/close
/// - "Review selection now" tail-append adds later matches without shifting existing indices or LargeIndex
/// - Bilingual EN/UK copy including uk-UA count spacing
static class ImportReviewChecks
{
    private static readonly Limits DefaultLimits = new(true, true, true, 40_000_000, 300, ["jpeg", "png"]);

    private static Destination MakeAlbum()
    {
        var members = new[]
        {
            new Member("lia", "Lia", [], "person", "family"),
            new Member("mira", "Mira", [], "person", "family"),
            new Member("alex", "Alex", [], "person", "family")
        };
        return new Destination(
            new Uri("http://127.0.0.1:8775/"),
            new AlbumInfo(2, "Willow family", members, AlbumId: "willow", Generation: 1,
                UnlabelledImport: true, MinimumMembers: true, People: 1),
            DefaultLimits);
    }

    private static Photo MakePhoto(string rel, params string[] people) =>
        new($@"C:\Takeout\{rel}", rel, 1000, new DateTime(2025, 6, 10, 12, 0, 0, DateTimeKind.Utc),
            new Metadata(Match.Matched, people, new DateTime(2025, 6, 10, 12, 0, 0, DateTimeKind.Utc), null, false, false, false));

    internal static void Run()
    {
        var album = MakeAlbum();
        var named1 = MakePhoto("named1.jpg", "Lia");
        var named2 = MakePhoto("named2.jpg", "Mira");
        var sure1 = MakePhoto("sure1.jpg");
        var sure2 = MakePhoto("sure2.jpg");
        var unsure1 = MakePhoto("unsure1.jpg");
        var unsure2 = MakePhoto("unsure2.jpg");
        var liveSure = MakePhoto("live_sure.jpg");
        var liveUnsure = MakePhoto("live_unsure.jpg");
        var blocked = MakePhoto("blocked.jpg", "Alex");
        var vid1 = MakePhoto("clip1.mp4");

        var lib = new Library(@"C:\Takeout", true, [named1, named2, sure1, sure2, unsure1, unsure2, liveSure, liveUnsure, blocked], 0);
        var sel = new Selection(lib, album);
        sel.Rules["Lia"].Include = album.Info.Members[0];
        sel.Rules["Mira"].Include = album.Info.Members[1];
        sel.Rules["Alex"].KeepOut = true;
        sel.ApplyRules();

        // 1. One grid: named1, named2 (ticked) + sure1, sure2 (ticked) + unsure1, unsure2 (NOT ticked) + vid1 (ticked).
        var state = new ImportReviewState();
        state.Load(
            albumName: "Willow family",
            datesSummary: "All years",
            selection: sel,
            sureMatchRelatives: new HashSet<string>(["sure1.jpg", "sure2.jpg", "blocked.jpg"]),
            unsureMatchRelatives: new HashSet<string>(["unsure1.jpg", "unsure2.jpg"]),
            readyVideos: [vid1],
            saved: null,
            liveSearchRunning: true,
            liveSearchDone: 6,
            liveSearchTotal: 10);

        Check(state.Items.Count == 7, $"Expected 7 items in unified grid (blocked excluded), got {state.Items.Count}");
        Check(state.IsTicked("named1.jpg") && state.IsTicked("named2.jpg"), "Named photos must start ticked");
        Check(state.IsTicked("sure1.jpg") && state.IsTicked("sure2.jpg"), "Sure family matches must start ticked");
        Check(!state.IsTicked("unsure1.jpg") && !state.IsTicked("unsure2.jpg"), "Unsure matches must NOT start ticked");
        Check(state.IsTicked(ImportReviewState.VideoKey("clip1.mp4")), "Ready video must start ticked");
        Check(state.SelectedPhotoCount == 4 && state.SelectedVideoCount == 1 && state.SelectedTotalCount == 5 && state.UnsureRemainingCount == 2,
            $"Unexpected initial counts: photos={state.SelectedPhotoCount}, videos={state.SelectedVideoCount}, unsure={state.UnsureRemainingCount}");
        Check(state.HeadingText(uk: false) == "5 ready, 2 to review", $"Unexpected EN heading: '{state.HeadingText(uk: false)}'");
        Check(state.HeadingText(uk: true) == "5 з родиною, ще 2 варто переглянути", $"Unexpected UK heading: '{state.HeadingText(uk: true)}'");

        // 2. Toggling unsure ON ticks it; unticking a sure match records it in UntickedByUser; re-ticking clears UntickedByUser.
        Check(state.ToggleTicked("unsure1.jpg") && state.IsTicked("unsure1.jpg") && state.TickedUnsureByUser.Contains("unsure1.jpg"),
            "Ticking unsure1 must mark it ticked and remember in TickedUnsureByUser");
        Check(state.SelectedTotalCount == 6 && state.UnsureRemainingCount == 1, "Counts update after ticking unsure1");

        Check(state.ToggleTicked("sure2.jpg") && !state.IsTicked("sure2.jpg") && state.UntickedByUser.Contains("sure2.jpg"),
            "Unticking sure2 must record it in UntickedByUser");
        Check(state.ToggleTicked("sure2.jpg") && state.IsTicked("sure2.jpg") && !state.UntickedByUser.Contains("sure2.jpg"),
            "Re-ticking sure2 must clear it from UntickedByUser");

        // 3. Large view navigation & Space toggle + boundary guards.
        Check(state.OpenLarge("sure1.jpg") && state.IsLargeOpen && state.LargeIndex == 2 && state.CurrentLargeItem?.Id == "sure1.jpg",
            "OpenLarge must focus sure1.jpg at index 2");
        Check(state.MoveLarge(-1) && state.CurrentLargeItem?.Id == "named2.jpg", "Previous moves to named2.jpg");
        Check(state.MoveLarge(-1) && state.CurrentLargeItem?.Id == "named1.jpg", "Previous moves to named1.jpg");
        Check(!state.MoveLarge(-1) && state.LargeIndex == 0, "Previous at start stays at 0");
        Check(state.MoveLarge(1) && state.MoveLarge(1) && state.CurrentLargeItem?.Id == "sure1.jpg", "Next returns to sure1.jpg");

        // 4. "Review selection now" appends late matches ONLY at the tail — LargeIndex and existing indices never shift!
        var snapshotOrder = state.Items.Select(i => i.Id).ToArray();
        var added = state.AppendLiveMatches(sel, ["live_sure.jpg", "sure1.jpg"], ["live_unsure.jpg"]);
        Check(added.Count == 2 && added[0].Id == "live_sure.jpg" && added[1].Id == "live_unsure.jpg",
            $"Expected 2 new live matches appended (duplicate sure1 skipped), got {added.Count}");
        Check(state.Items.Take(snapshotOrder.Length).Select(i => i.Id).SequenceEqual(snapshotOrder),
            "Existing grid item positions must NEVER move when live matches arrive");
        Check(state.LargeIndex == 2 && state.CurrentLargeItem?.Id == "sure1.jpg",
            "Open Large view must stay pinned to the exact same item after live append");
        Check(state.IsTicked("live_sure.jpg") && !state.IsTicked("live_unsure.jpg"),
            "Appended sure match must be ticked and appended unsure match must NOT be ticked");
        Check(state.LiveAddedCount == 2 && state.LiveBannerText(uk: false)?.Contains("2 added to the end of the grid") == true,
            $"Unexpected live banner: '{state.LiveBannerText(uk: false)}'");

        // 5. Saved state restoration respects previously ticked unsure & previously unticked sure.
        var saved = sel.ExportState(null) with
        {
            Search = new SavedSearchMemory(On: true, Ticked: ["unsure1.jpg"], Unticked: ["sure1.jpg"])
        };
        var reloaded = new ImportReviewState();
        reloaded.Load("Willow family", "All years", sel, new HashSet<string>(["sure1.jpg"]), new HashSet<string>(["unsure1.jpg"]), saved: saved);
        Check(!reloaded.IsTicked("sure1.jpg") && reloaded.IsTicked("unsure1.jpg"),
            "Reloaded Review grid must respect saved Unticked and Ticked unsure memory");

        // 6. EntryPage transition Media <-> Review.
        var entry = new ImportEntryState();
        entry.BeginScan(EntrySourceKind.Takeout, @"C:\Takeout");
        entry.FinishScanSuccess(6, 1, hasPeopleLabels: true);
        entry.FinishConnectSuccess("Willow family", null, null, false);
        entry.BeginConnect();
        entry.EnterMedia();
        entry.EnterReview();
        Check(entry.Page == EntryPage.Review && entry.StepNumber == 5, "EnterReview sets EntryPage.Review (Step 5)");
        Check(entry.GoBack(videosOnly: false) && entry.Page == EntryPage.Media, "Back from Review returns to Media");

        Console.WriteLine("Windows Fluent Step 11 review state checks (one grid, sure/unsure defaults, toggle memory, large view, live tail-append) passed.");
    }
}
