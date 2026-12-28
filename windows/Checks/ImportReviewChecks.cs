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
        Check(state.HeadingText(uk: true) == "5 готово, ще 2 варто переглянути", $"Unexpected UK heading: '{state.HeadingText(uk: true)}'");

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

        // 6. Unticked named photo stays in grid (unticked) across Back/forward and restart, and re-ticking sends it!
        sel.Remove(named1);
        var exportedAfterUntick = sel.ExportState(null);
        var reopenedSel = new Selection(lib, album);
        reopenedSel.RestoreFrom(exportedAfterUntick);
        Check(reopenedSel.Get(named1) == null && reopenedSel.MatchesCurrentRules(named1),
            "Unticked named photo must still satisfy MatchesCurrentRules");

        var afterBackForward = new ImportReviewState();
        afterBackForward.Load("Willow family", "All years", reopenedSel, new HashSet<string>(), new HashSet<string>(), saved: exportedAfterUntick);
        Check(afterBackForward.TryGetItem("named1.jpg") != null && !afterBackForward.IsTicked("named1.jpg"),
            "Unticked named photo must remain visible in the grid as unticked");
        Check(afterBackForward.ToggleTicked("named1.jpg") && afterBackForward.IsTicked("named1.jpg"),
            "Unticked named photo can be ticked again in Review");
        reopenedSel.Assign(named1, [album.Info.Members[0]], null);
        var exportedAfterRetick = reopenedSel.ExportState(exportedAfterUntick);
        var finalSel = new Selection(lib, album);
        finalSel.RestoreFrom(exportedAfterRetick);
        Check(finalSel.Get(named1) != null && !SavedSearchMemory.UntickedSet(exportedAfterRetick).Contains("named1.jpg"),
            "Re-ticked named photo must stay chosen and be cleared from Unticked");

        // 7. FreezeForSend stops live additions so nothing found afterwards joins the import.
        state.FreezeForSend();
        Check(state.FrozenForSend && !state.LiveSearchRunning, "FreezeForSend marks state frozen and stops live search flag");
        int countBeforeLate = state.Items.Count;
        var latePhoto = MakePhoto("late_after_send.jpg");
        var lateLib = new Library(@"C:\Takeout", true, [named1, latePhoto], 0);
        var lateSel = new Selection(lateLib, album);
        var lateAdded = state.AppendLiveMatches(lateSel, ["late_after_send.jpg"], []);
        Check(lateAdded.Count == 0 && state.Items.Count == countBeforeLate,
            "Late search results after FreezeForSend must never join the Review selection");

        // 8. 20,000-item O(1) scale check in ImportReviewState.
        var bigItems = new ReviewItem[20_000];
        for (int i = 0; i < bigItems.Length; i++)
        {
            var kind = i < 19_800 ? ReviewItemKind.NamedPhoto : i < 19_900 ? ReviewItemKind.SureMatch : ReviewItemKind.UnsureMatch;
            var p = MakePhoto($"big_{i:D5}.jpg");
            bigItems[i] = new ReviewItem(p.Relative, p, kind, DefaultTicked: kind != ReviewItemKind.UnsureMatch);
        }
        var sw = System.Diagnostics.Stopwatch.StartNew();
        var bigState = new ImportReviewState();
        bigState.LoadItems("Willow family", "All years", bigItems);
        sw.Stop();
        Check(bigState.Items.Count == 20_000 && bigState.SelectedPhotoCount == 19_900 && bigState.UnsureRemainingCount == 100,
            $"20k initial counts mismatch: {bigState.Items.Count}/{bigState.SelectedPhotoCount}/{bigState.UnsureRemainingCount}");
        var swTick = System.Diagnostics.Stopwatch.StartNew();
        Check(bigState.ToggleTicked("big_19950.jpg") && bigState.SelectedPhotoCount == 19_901 && bigState.UnsureRemainingCount == 99,
            "20k O(1) toggle must update counts immediately");
        swTick.Stop();
        Check(swTick.ElapsedMilliseconds < 50, $"20k single tick took too long: {swTick.ElapsedMilliseconds}ms");

        // 9. EntryPage transition Media <-> Review.
        var entry = new ImportEntryState();
        entry.BeginScan(EntrySourceKind.Takeout, @"C:\Takeout");
        entry.FinishScanSuccess(6, 1, hasPeopleLabels: true);
        entry.FinishConnectSuccess("Willow family", null, null, false);
        entry.BeginConnect();
        entry.EnterMedia();
        entry.EnterReview();
        Check(entry.Page == EntryPage.Review && entry.StepNumber == 5, "EnterReview sets EntryPage.Review (Step 5)");
        Check(entry.GoBack(videosOnly: false) && entry.Page == EntryPage.Media, "Back from Review returns to Media");

        // 10. OrderedStateSaver: held old background save cannot overwrite newer tick or running delivery;
        //     FlushSync waits for an in-progress write inside writeLock before Send proceeds.
        CheckOrderedStateSaver(album, lib, named1, named2, blocked);

        Console.WriteLine($"Windows Fluent Step 11 review state checks passed (20k LoadItems={sw.ElapsedMilliseconds}ms, 1 tick={swTick.Elapsed.TotalMilliseconds:F3}ms).");
    }

    private static void CheckOrderedStateSaver(Destination album, Library lib, Photo named1, Photo named2, Photo blocked)
    {
        // Shared rule evaluator check: MatchesCurrentRules matches ApplyRules including KeepOut changes.
        var ruleSel = new Selection(lib, album);
        ruleSel.Rules["Lia"].Include = album.Info.Members[0];
        ruleSel.Rules["Mira"].Include = album.Info.Members[1];
        ruleSel.Rules["Alex"].KeepOut = true;
        ruleSel.ApplyRules();
        Check(ruleSel.MatchesCurrentRules(named1) && ruleSel.MatchesCurrentRules(named2) && !ruleSel.MatchesCurrentRules(blocked),
            "MatchesCurrentRules must agree with ApplyRules for named and blocked photos");
        ruleSel.Remove(named1);
        Check(ruleSel.Get(named1) == null && ruleSel.MatchesCurrentRules(named1),
            "Unticking a named photo must not make MatchesCurrentRules false");
        ruleSel.Rules["Lia"].KeepOut = true;
        ruleSel.ApplyRules();
        Check(!ruleSel.MatchesCurrentRules(named1),
            "Changing a rule to KeepOut must make MatchesCurrentRules return false");

        string dir = Path.Combine(Path.GetTempPath(), "ourdays-ordered-save-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(dir);
        try
        {
            var store = new StateStore(dir);
            var sel = new Selection(lib, album);
            sel.Rules["Lia"].Include = album.Info.Members[0];
            sel.Rules["Mira"].Include = album.Info.Members[1];
            sel.ApplyRules();

            // Case A: Hold background save before writeLock, tick again, Send (FlushSync + Delivery), release old save.
            var saver = new OrderedStateSaver(store.Save);
            using var bgEntered = new ManualResetEventSlim(false);
            using var releaseBg = new ManualResetEventSlim(false);
            saver.BeforeBackgroundWrite = _ =>
            {
                bgEntered.Set();
                releaseBg.Wait(TimeSpan.FromSeconds(10));
            };

            sel.Remove(named1);
            var snap1 = sel.ExportState(null);
            var bg1 = saver.EnqueueBackground(snap1);
            Check(bgEntered.Wait(TimeSpan.FromSeconds(10)), "Background save #1 must enter BeforeBackgroundWrite");

            // Tick again (untick named2) and flush synchronously before Send writes Delivery.
            sel.Remove(named2);
            saver.Supersede();
            bool syncWrote = saver.FlushSync(dirty: true, () => sel.ExportState(store.Load(album.Address, album.Info.AlbumId, album.Info.Generation)));
            Check(syncWrote, "FlushSync must synchronously write the newest snapshot");

            var afterSync = store.Load(album.Address, album.Info.AlbumId, album.Info.Generation)!;
            var delivery = new SavedDelivery("run-ordered-1", lib.Source, "lib-1", lib.Root, ["b1"], [new SavedSentItem("id-1", "rev-1")]);
            store.Save(afterSync with { Delivery = delivery });

            // Release the held old background save — it must drop itself instead of overwriting disk!
            releaseBg.Set();
            Check(bg1.Wait(TimeSpan.FromSeconds(10)) && !bg1.Result,
                "Superseded background save must drop itself and return false");

            var onDisk = store.Load(album.Address, album.Info.AlbumId, album.Info.Generation)!;
            var untickedOnDisk = SavedSearchMemory.UntickedSet(onDisk);
            Check(onDisk.Delivery?.Run == "run-ordered-1",
                $"Old background save must never overwrite running Delivery (got '{onDisk.Delivery?.Run}')");
            Check(untickedOnDisk.Contains("named1.jpg") && untickedOnDisk.Contains("named2.jpg"),
                "State on disk must keep newest ticks (both named1 and named2 unticked)");
            Check(!onDisk.Choices.Any(c => c.Relative is "named1.jpg" or "named2.jpg"),
                "Choices on disk must reflect both unticks");

            // Case B: Background save already inside writeLock — FlushSync must wait for it before returning and writing newest.
            var saver2 = new OrderedStateSaver(store.Save);
            using var inLockEntered = new ManualResetEventSlim(false);
            using var releaseInLock = new ManualResetEventSlim(false);
            bool heldFirst = false;
            saver2.InsideWriteLock = seq =>
            {
                if (!heldFirst && seq == 1)
                {
                    heldFirst = true;
                    inLockEntered.Set();
                    releaseInLock.Wait(TimeSpan.FromSeconds(10));
                }
            };

            sel.Assign(named1, [album.Info.Members[0]], null);
            var oldInFlight = saver2.EnqueueBackground(sel.ExportState(onDisk));
            Check(inLockEntered.Wait(TimeSpan.FromSeconds(10)), "In-flight save must enter writeLock");

            sel.Assign(named2, [album.Info.Members[1]], null);
            var flushTask = Task.Run(() => saver2.FlushSync(dirty: true, () => sel.ExportState(store.Load(album.Address, album.Info.AlbumId, album.Info.Generation))));
            Check(!flushTask.Wait(80), "FlushSync must wait while an earlier save is still writing inside writeLock");

            releaseInLock.Set();
            Check(oldInFlight.Wait(TimeSpan.FromSeconds(10)) && flushTask.Wait(TimeSpan.FromSeconds(10)) && flushTask.Result,
                "FlushSync must finish after in-flight save releases writeLock");

            var finalDisk = store.Load(album.Address, album.Info.AlbumId, album.Info.Generation)!;
            Check(finalDisk.Choices.Any(c => c.Relative == "named1.jpg") && finalDisk.Choices.Any(c => c.Relative == "named2.jpg"),
                "Disk state after FlushSync must contain newest re-ticked state");
            Check(finalDisk.Delivery?.Run == "run-ordered-1",
                "Delivery record must remain preserved across ordered FlushSync");
        }
        finally
        {
            try { Directory.Delete(dir, recursive: true); } catch { }
        }
    }
}
