using OurDays.Desktop;
using OurDays.Import;
using static CheckHelpers;

/// Pure-C# unit tests for Windows Fluent Step 9 Family state:
/// sorting, initials, Include all -> next real step, bulk apply respecting Keep out,
/// Back persistence of sent names, destination-change clearing, partial/replaced/complete approval,
/// rule conflicts, folded automatic matches, and the 40-member limit.
static class ImportFamilyChecks
{
    private static readonly Limits DefaultLimits = new(true, true, true, 40_000_000, 300, ["jpeg", "png"]);

    private static Destination MakeAlbum(Member[] members, string albumId = "one", long generation = 1, bool suggest = true, string url = "http://127.0.0.1:8770/") =>
        new(new Uri(url), new AlbumInfo(2, "Willow family", members, AlbumId: albumId, Generation: generation, SuggestMembers: suggest), DefaultLimits);

    private static Library MakeLibrary(params (string File, string[] People)[] photos)
    {
        var items = photos.Select((p, i) => new Photo(
            PathName: $@"C:\Takeout\{p.File}",
            Relative: p.File,
            Bytes: 1000 + i,
            Modified: new DateTime(2025, 1, 1, 0, 0, 0, DateTimeKind.Utc),
            Data: new Metadata(Match.Matched, p.People, null, null, false, false, false))).ToArray();
        return new Library(@"C:\Takeout", IsTakeout: true, items, Skipped: 0);
    }

    internal static void Run()
    {
        // Build a 56-person Takeout library where Person 7 has 2 photos, Person 3 has 1, others have 1 each.
        var photoSpecs = new List<(string, string[])>
        {
            ("p0.jpg", ["Person 7"]),
            ("p1.jpg", ["Person 7", "Person 3"])
        };
        for (int i = 0; i < 56; i++)
        {
            if (i == 7 || i == 3) continue;
            photoSpecs.Add(($"p_{i}.jpg", [$"Person {i}"]));
        }
        photoSpecs.Add(("pet.jpg", ["Sky"]));

        var lib = MakeLibrary([.. photoSpecs]);
        var emptyAlbum = MakeAlbum([]);
        var sel = new Selection(lib, emptyAlbum);
        var state = new ImportFamilyState();
        state.Attach(sel, "src-1");

        // 1. Sorting & Initials
        var ordered = state.OrderedRules();
        Check(ordered.Count == 57 && ordered[0].Label == "Person 7" && ordered[1].Label == "Person 0",
            $"Expected 57 sorted labels starting with Person 7 (count 2), got {ordered.Count} / {ordered[0].Label}");
        Check(ImportFamilyState.Initials("Sky Example") == "SE" && ImportFamilyState.Initials("") == "?",
            "Initials helper must extract 2 uppercase letters or '?'");
        Check(state.CanSuggest && !state.CanAdvance, "Empty album starts with CanSuggest=true, CanAdvance=false");
        Check(state.BlockedReason(uk: false) == "Include someone to continue.", "Initially blocked until someone included");

        // 2. Include all on empty album leads to next real step: Group ("Choose a group for the names first.")
        Check(state.IncludeAll(["Person 7", "Person 3"]), "IncludeAll marks neutral labels");
        Check(state.RequestedRules().Count == 0 && state.UndecidedRules().Count == 2, "IncludeAll leaves labels undecided until grouped");
        var next = state.NextAction(uk: false);
        Check(next?.Kind == FamilyNextKind.Group, $"IncludeAll on empty album must point to Group, got {next}");
        Check(state.BlockedReason(uk: false) == "Choose a group for the names first.", "EN group guidance");
        Check(state.BlockedReason(uk: true) == "Спершу виберіть групу для імен.", "UK group guidance");

        // 3. Grouping requests names -> Send -> RememberSubmission -> Refresh
        Check(state.Apply(FamilyChoice.Family, ["Person 7", "Person 3"]), "Apply Family group");
        Check(state.Apply(FamilyChoice.Pet, ["Sky"], individual: true), "Apply Pet group");
        Check(state.Apply(FamilyChoice.Relative, ["Person 55"], individual: true), "Apply Relative group");
        Check(state.RequestedRules().Count == 4 && state.RequestedGroup("Sky") == "pets" && state.RequestedGroup("Person 55") == "relatives",
            "Requested groups tracked for family/relatives/pets");
        Check(state.NextAction()?.Kind == FamilyNextKind.Send, "Unsent requested names must point to Send");
        Check(state.BlockedReason(uk: false) == "Send the names to the album first.", "EN send guidance");

        state.RememberSubmission();
        Check(state.SentNames.Count == 4 && !state.HasUnsentRequestedChanges && state.NextAction()?.Kind == FamilyNextKind.Refresh,
            "After sending list, Send becomes quiet and NextAction points to Refresh");
        Check(state.NextAction(uk: false)?.Title == "Approve the names in the album, then Refresh.",
            $"Expected shorter single-line Refresh link, got '{state.NextAction(uk: false)?.Title}'");

        // 4. PR #832 regression: Sent names MUST survive Back (re-attaching same source + same albumId + generation)!
        state.Attach(sel, "src-1");
        Check(state.SentNames.Count == 4 && state.NextAction()?.Kind == FamilyNextKind.Refresh,
            "Sent names must stay sent after going Back and returning to Family");
        var (visWaiting, _) = state.BuildRows(uk: false);
        Check(visWaiting.First(r => r.Label == "Person 7").AwaitingApproval, "Sent row shows Awaiting approval");

        // 5. Changing albumId/generation OR changing source MUST clear sentNames!
        var otherAlbumSel = new Selection(lib, MakeAlbum([], albumId: "another"));
        state.Attach(otherAlbumSel, "src-1");
        Check(state.SentNames.Count == 0, "Changing albumId must clear sentNames");
        state.Attach(sel, "src-1");
        Check(state.SentNames.Count == 0, "Returning after destination change starts fresh without stale sentNames");

        // Re-apply and submit on empty album for partial-approval test.
        state.Apply(FamilyChoice.Family, ["Person 7", "Person 3"]);
        state.Apply(FamilyChoice.Pet, ["Sky"], individual: true);
        state.Apply(FamilyChoice.Relative, ["Person 55"], individual: true);
        state.RememberSubmission();
        Check(state.NextAction()?.Kind == FamilyNextKind.Refresh, "Submitted 4 names waiting for approval");

        // 6. Partial approval (admin approves Person 7 with alias Person 3; Sky & Person 55 still waiting).
        var m7 = new Member("m7", "Person 7", ["Person 3"], "person", "family");
        var partialAlbum = MakeAlbum([m7]);
        var partialSel = sel.WithUpdatedAlbum(partialAlbum);
        state.Attach(partialSel, "src-1");
        Check(state.MatchNewlyApprovedMembers(emptyAlbum.Info.Members), "Newly approved member matches Person 7 and alias Person 3");
        Check(partialSel.Rules["Person 7"].Include?.Id == "m7" && partialSel.Rules["Person 3"].Include?.Id == "m7",
            "Both Person 7 and alias Person 3 matched to approved member");
        var partialNext = state.NextAction(uk: false);
        Check(partialNext?.Kind == FamilyNextKind.Match,
            $"Partial approval must point to Match for remaining unlinked name, got {partialNext}");

        // Leave Sky for now and re-send remaining Person 55 -> replaces sentNames -> Refresh.
        state.Apply(FamilyChoice.LeaveForNow, ["Sky"], individual: true);
        Check(state.NextAction()?.Kind == FamilyNextKind.Match && state.NextAction()?.Label == "Person 55",
            "After leaving Sky, partial approval points to Person 55");
        state.RememberSubmission();
        Check(state.SentNames.Count == 1 && state.SentNames["Person 55"] == "relatives" && state.NextAction()?.Kind == FamilyNextKind.Refresh,
            "Re-sending supersedes old list and waits for Refresh");

        // 7. Complete approval -> NextAction becomes null and BlockedReason becomes null (ready for Choose media)!
        var m55 = new Member("m55", "Person 55", [], "person", "relatives");
        var completeAlbum = MakeAlbum([m7, m55]);
        var completeSel = partialSel.WithUpdatedAlbum(completeAlbum);
        state.Attach(completeSel, "src-1");
        Check(state.MatchNewlyApprovedMembers(partialAlbum.Info.Members), "Person 55 matched after complete approval");
        Check(state.UnlinkedRules().Count == 0 && state.NextAction() == null && state.BlockedReason() == null,
            "Full approval unblocks Choose media");

        // Folded matched names (Win-matches): when Search is empty, matched names fold into the automatic-matches card.
        var (visFold, folded) = state.BuildRows(uk: false);
        Check(folded.Count == 3 && folded.All(r => r.Matched) && visFold.All(r => !r.Matched),
            $"Expected 3 folded matched rows (Person 7, Person 3, Person 55), got {folded.Count}");

        // Search disables folding so matched names are still searchable.
        state.SetSearch("Person 55");
        var (visSearch, foldedSearch) = state.BuildRows(uk: false);
        Check(foldedSearch.Count == 0 && visSearch.Count == 1 && visSearch[0].Label == "Person 55",
            "Search must show matching rows directly without folding");
        state.SetSearch("");

        // 8. Rule conflicts (Person 7 Include vs Person 3 WithOthers for same member m7) block Choose media.
        state.Apply(FamilyChoice.WithOthers, ["Person 3"], individual: true);
        Check(state.ConflictingLabels().Count == 2 && state.BlockedReason(uk: false) == "Give cards for the same person one rule.",
            "Conflicting rules for same member must block Choose media");
        // Bulk edit must NEVER overwrite Keep out!
        state.Apply(FamilyChoice.KeepOut, ["Person 7"], individual: true);
        Check(completeSel.Rules["Person 7"].KeepOut && state.ConflictingLabels().Count == 0,
            "Keep out resolves conflict with WithOthers");
        state.Apply(FamilyChoice.Family, ["Person 7", "Person 3"], individual: false);
        Check(completeSel.Rules["Person 7"].KeepOut, "Bulk apply must never overwrite Keep out");

        // 9. Limit of 40: IncludeAll on 57-person library (2 existing members, 54 neutral) exceeds 40 -> NextKind.Limit!
        state.IncludeAll(state.OrderedRules(applySearch: false).Select(r => r.Label));
        Check(completeSel.Rules["Person 7"].KeepOut, "IncludeAll must preserve Keep out");
        Check(state.NextAction()?.Kind == FamilyNextKind.Limit,
            $"Exceeding 40-member limit must point to Limit, got {state.NextAction()}");
        state.SelectAllUndecided();
        Check(state.SuggestionLimitReason(uk: false) != null && state.NextAction()?.Kind == FamilyNextKind.Limit,
            "SelectAllUndecided over 40 members must report SuggestionLimitReason and NextKind.Limit");

        // 10. Changing source clears sentNames.
        state.Attach(new Selection(lib, completeAlbum), "src-2");
        Check(state.SentNames.Count == 0, "Changing source must clear sentNames");

        // 11. od-astra #843 review checks: Refresh MUST NOT undo "Leave for now",
        //     must match submitted labels still requested with same group, keep unapproved pending,
        //     not match a submitted label changed to Leave for now, and use UK "Родина".
        Check(ImportFamilyState.GroupDisplayName("family", uk: true) == "Родина"
            && ImportFamilyState.ChoiceTitle(FamilyChoice.Family, uk: true) == "Родина",
            "UK family group must say 'Родина' to match Mac and Admin");

        var smallLib = MakeLibrary(
            ("a.jpg", ["Mira"]),
            ("b.jpg", ["Robin"]),
            ("c.jpg", ["Theo"]),
            ("d.jpg", ["Sky"]));
        var startEmpty = MakeAlbum([], albumId: "leave-check");
        var smallSel = new Selection(smallLib, startEmpty);
        var leaveState = new ImportFamilyState();
        leaveState.Attach(smallSel, "src-leave");
        // Submit Mira (family), Theo (relatives), Sky (pet); leave Robin as "Leave for now".
        leaveState.Apply(FamilyChoice.Family, ["Mira"], individual: true);
        leaveState.Apply(FamilyChoice.Relative, ["Theo"], individual: true);
        leaveState.Apply(FamilyChoice.Pet, ["Sky"], individual: true);
        leaveState.RememberSubmission();
        // Change Sky to "Leave for now" BEFORE Refresh.
        leaveState.Apply(FamilyChoice.LeaveForNow, ["Sky"], individual: true);

        // Admin adds Mira, Robin (never requested!), AND Sky (withdrawn to Leave for now!); Theo still unapproved.
        var afterAdmin = MakeAlbum([
            new Member("mira", "Mira", [], "person", "family"),
            new Member("robin", "Robin", [], "person", "family"),
            new Member("sky", "Sky", [], "pet", "pets")
        ], albumId: "leave-check");
        var refreshedSel = smallSel.WithUpdatedAlbum(afterAdmin);
        leaveState.Attach(refreshedSel, "src-leave");
        Check(leaveState.MatchNewlyApprovedMembers(startEmpty.Info.Members), "Mira must match on Refresh");
        Check(refreshedSel.Rules["Mira"].Include?.Id == "mira", "Submitted Mira must be matched");
        Check(refreshedSel.Rules["Robin"].Include == null && !refreshedSel.Rules["Robin"].KeepOut,
            "Robin left for now must stay left out even when admin added Robin");
        Check(refreshedSel.Rules["Sky"].Include == null && !refreshedSel.Rules["Sky"].KeepOut,
            "Submitted Sky changed to Leave for now before Refresh must stay left out");
        Check(refreshedSel.Rules["Theo"].Include == null && leaveState.RequestedGroup("Theo") == "relatives",
            "Outstanding Theo request must remain pending");

        Console.WriteLine("Windows Fluent family state checks (Include all, Back persistence, partial/complete approval, Keep out, Leave for now, 40-member limit) passed.");
    }
}
