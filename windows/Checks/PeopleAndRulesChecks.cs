using System.Text.Json;
using OurDays.Import;
using static CheckHelpers;

// People rules: optional sender picker, Only-together rules and groups, unlabelled import and member creation.
static class PeopleAndRulesChecks
{
    private sealed class SuggestionServer : HttpMessageHandler
    {
        public int Calls { get; private set; }

        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken stop)
        {
            Calls++;
            Check(request.RequestUri!.AbsolutePath == "/api/import/suggestions", "suggestions route");
            using var json = JsonDocument.Parse(await request.Content!.ReadAsStringAsync(stop));
            var item = json.RootElement.GetProperty("entries")[0];
            Check(item.GetProperty("name").GetString() == "Sky" && item.EnumerateObject().Count() == 3,
                "only name, kind and group belong in a proposal");
            return new HttpResponseMessage(System.Net.HttpStatusCode.OK)
            {
                Content = new StringContent("""{"ok":true}""", System.Text.Encoding.UTF8, "application/json")
            };
        }
    }

    internal static async Task CheckSender(string parentRoot)
    {
        var folder = Path.Combine(parentRoot, "e3-sender");
        var sdir = Path.Combine(parentRoot, "e3-state");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "a.jpg"), "img-a");
        File.WriteAllText(Path.Combine(folder, "b.jpg"), "img-b");
        File.WriteAllText(Path.Combine(folder, "c.jpg"), "img-c");

        // 1. When album does not advertise recordsSenders, no sender is sent.
        {
            var server = new ResumeSimulated { RecordsSenders = false };
            using var client = new AlbumClient(server);
            var dest = await client.Connect("https://no-sender.test");
            Check(!dest.Info.RecordsSenders, "recordsSenders false when omitted/disabled");
            var lib = Library.Scan(folder, false);
            var sel = new Selection(lib, dest);
            sel.SetSender("ivy");
            sel.Assign(lib.Photos.Single(p => p.Relative == "a.jpg"), [dest.Info.Members[0]]);
            await client.SendWithState(sel, "win-key", new StateStore(sdir), null, default);
            Check(server.BatchSenders.Count == 1 && server.BatchSenders[0] == null, "omits sender when album does not record senders");
        }

        // 2. When album advertises recordsSenders: true, person sender is sent, persisted, changeable, and pets are excluded.
        {
            var server = new ResumeSimulated { RecordsSenders = true };
            var st = new StateStore(sdir);
            using var client = new AlbumClient(server);
            var dest = await client.Connect("https://with-sender.test");
            Check(dest.Info.RecordsSenders, "recordsSenders advertised");
            var lib = Library.Scan(folder, false);
            var sel = new Selection(lib, dest);
            Check(sel.PersonSenders.All(m => m.Kind == "person") && sel.PersonSenders.Length == 2, "only people offered as senders");
            // Pet ID cannot be selected as sender.
            sel.SetSender("pip");
            Check(sel.SenderId == null && !sel.SenderChosen, "pet rejected as sender");
            // Choose Ivy -> sent and persisted.
            sel.SetSender("ivy");
            Check(sel.SenderId == "ivy" && sel.SenderChosen, "person selected as sender");
            sel.Assign(lib.Photos.Single(p => p.Relative == "a.jpg"), [dest.Info.Members[0]]);
            await client.SendWithState(sel, "win-key", st, null, default);
            Check(server.BatchSenders.Last() == "ivy", "sender sent on batch create");

            // Reopen: remembered per album.
            var sel2 = new Selection(lib, dest);
            sel2.RestoreFrom(st.Load(dest.Address)!);
            Check(sel2.SenderId == "ivy" && sel2.SenderChosen, "sender remembered across restart");

            // Change to Rather not say (null) -> omits sender and remembers choice.
            sel2.SetSender(null);
            Check(sel2.SenderId == null && sel2.SenderChosen, "Rather not say remembered");
            sel2.Assign(lib.Photos.Single(p => p.Relative == "b.jpg"), [dest.Info.Members[0]]);
            await client.SendWithState(sel2, "win-key", st, null, default);
            Check(server.BatchSenders.Last() == null, "Rather not say omits sender field");

            // Removed member in saved state resets SenderId and SenderChosen.
            var stale = st.Load(dest.Address)! with { SenderId = "gone-member", SenderChosen = true };
            var sel3 = new Selection(lib, dest);
            sel3.RestoreFrom(stale);
            Check(sel3.SenderId == null && !sel3.SenderChosen, "removed sender cleared on restore");
        }
    }


    internal static async Task CheckOnlyTogetherAndGroups(string parentRoot)
    {
        // 1. Shared 20-case table (Fixtures/OnlyTogether.json if present on main, otherwise the agreed contract copy).
        const string fallbackFixture = """
        {
          "cards": [
            {"id": "a", "member": "sky", "rule": "withOthers"},
            {"id": "a2", "member": "sky", "rule": "withOthers"},
            {"id": "b", "member": "fern", "rule": "include"},
            {"id": "b2", "member": "fern", "rule": "include"},
            {"id": "c", "member": "reed", "rule": "withOthers"},
            {"id": "d", "member": "pine", "rule": "exclude"},
            {"id": "n", "member": "lake", "rule": "neutral"},
            {"id": "pet-neutral", "member": "bud", "rule": "neutral", "pet": true},
            {"id": "p", "member": "pip", "rule": "include", "pet": true}
          ],
          "cases": [
            {"id": "one-restricted", "cards": ["a"], "pet": false, "includePets": false, "one": "onlyAlone", "two": "onlyAlone"},
            {"id": "two-labels-one-member", "cards": ["a", "a2"], "pet": false, "includePets": false, "one": "onlyAlone", "two": "onlyAlone"},
            {"id": "one-included", "cards": ["b"], "pet": false, "includePets": false, "one": "ready", "two": "noMatch"},
            {"id": "two-included-labels-one-member", "cards": ["b", "b2"], "pet": false, "includePets": false, "one": "ready", "two": "noMatch"},
            {"id": "two-selected", "cards": ["a", "b"], "pet": false, "includePets": false, "one": "ready", "two": "ready"},
            {"id": "two-restricted", "cards": ["a", "c"], "pet": false, "includePets": false, "one": "ready", "two": "ready"},
            {"id": "restricted-and-neutral", "cards": ["a", "n"], "pet": false, "includePets": false, "one": "onlyAlone", "two": "onlyAlone"},
            {"id": "none", "cards": ["n"], "pet": false, "includePets": false, "one": "noMatch", "two": "noMatch"},
            {"id": "no-labels", "cards": [], "pet": false, "includePets": false, "one": "noMatch", "two": "noMatch"},
            {"id": "restricted-and-detected-pet", "cards": ["a"], "pet": true, "includePets": true, "one": "ready", "two": "ready"},
            {"id": "pet-disabled", "cards": ["a"], "pet": true, "includePets": false, "one": "onlyAlone", "two": "onlyAlone"},
            {"id": "allowed-pet-only", "cards": [], "pet": true, "includePets": true, "one": "ready", "two": "noMatch"},
            {"id": "pet-card", "cards": ["p"], "pet": false, "includePets": true, "one": "ready", "two": "noMatch"},
            {"id": "pet-card-and-detection", "cards": ["p"], "pet": true, "includePets": true, "one": "ready", "two": "noMatch"},
            {"id": "disabled-pet-card", "cards": ["a", "p"], "pet": false, "includePets": false, "one": "onlyAlone", "two": "onlyAlone"},
            {"id": "restricted-and-unruled-pet", "cards": ["a", "pet-neutral"], "pet": false, "includePets": true, "one": "ready", "two": "ready"},
            {"id": "restricted-and-pet-card", "cards": ["a", "p"], "pet": false, "includePets": true, "one": "ready", "two": "ready"},
            {"id": "included-and-pet", "cards": ["b"], "pet": true, "includePets": true, "one": "ready", "two": "ready"},
            {"id": "blocked", "cards": ["a", "b", "d"], "pet": true, "includePets": true, "one": "blocked", "two": "blocked"},
            {"id": "two-restricted-blocked", "cards": ["a", "c", "d"], "pet": false, "includePets": false, "one": "blocked", "two": "blocked"},
            {"id": "untagged-and-restricted", "cards": ["a", "unknown"], "pet": false, "includePets": false, "one": "onlyAlone", "two": "onlyAlone"}
          ]
        }
        """;

        static string? FindFixture()
        {
            foreach (var start in new[] { Environment.CurrentDirectory, AppContext.BaseDirectory })
            {
                var dir = new DirectoryInfo(start);
                while (dir != null)
                {
                    string candidate = Path.Combine(dir.FullName, "Fixtures", "OnlyTogether.json");
                    if (File.Exists(candidate)) return candidate;
                    dir = dir.Parent;
                }
            }
            return null;
        }

        static string OutcomeCode(SelectionOutcome outcome) => outcome switch
        {
            SelectionOutcome.Ready => "ready",
            SelectionOutcome.OnlyAlone => "onlyAlone",
            SelectionOutcome.Blocked => "blocked",
            _ => "noMatch"
        };

        string fixturePath = FindFixture() ?? "";
        string fixtureJson = !string.IsNullOrEmpty(fixturePath) ? File.ReadAllText(fixturePath) : fallbackFixture;
        using (var doc = JsonDocument.Parse(fixtureJson))
        {
            var cards = new Dictionary<string, EvaluationEntry>(StringComparer.Ordinal);
            foreach (var c in doc.RootElement.GetProperty("cards").EnumerateArray())
            {
                string id = c.GetProperty("id").GetString()!;
                string member = c.GetProperty("member").GetString()!;
                string rule = c.GetProperty("rule").GetString()!;
                bool pet = c.TryGetProperty("pet", out var petProp) && petProp.GetBoolean();
                cards[id] = new EvaluationEntry(member, rule, pet);
            }
            int checkedCases = 0;
            foreach (var row in doc.RootElement.GetProperty("cases").EnumerateArray())
            {
                string caseId = row.GetProperty("id").GetString()!;
                var entries = row.GetProperty("cards").EnumerateArray()
                    .Select(x => x.GetString()!)
                    .Where(cards.ContainsKey)
                    .Select(id => cards[id])
                    .ToArray();
                bool pet = row.GetProperty("pet").GetBoolean();
                bool includePets = row.GetProperty("includePets").GetBoolean();
                string expectOne = row.GetProperty("one").GetString()!;
                string expectTwo = row.GetProperty("two").GetString()!;
                string gotOne = OutcomeCode(Selection.EvaluateEntries(entries, pet, includePets, 1));
                string gotTwo = OutcomeCode(Selection.EvaluateEntries(entries, pet, includePets, 2));
                Check(gotOne == expectOne, $"OnlyTogether case '{caseId}' min=1: expected {expectOne}, got {gotOne}");
                Check(gotTwo == expectTwo, $"OnlyTogether case '{caseId}' min=2: expected {expectTwo}, got {gotTwo}");
                checkedCases++;
            }
            Check(checkedCases >= 20, $"expected at least 20 shared OnlyTogether cases, checked {checkedCases}");
        }
        // Explicit check for unruled pet card (neutral pet:true) matching Mac.
        var unruledPetEntries = new[] { new EvaluationEntry("sky", "withOthers", false), new EvaluationEntry("bud", "neutral", true) };
        Check(Selection.EvaluateEntries(unruledPetEntries, false, true, 1) == SelectionOutcome.Ready, "unruled pet card counts as companion at min=1");
        Check(Selection.EvaluateEntries(unruledPetEntries, false, true, 2) == SelectionOutcome.Ready, "unruled pet card counts as companion at min=2");
        Check(Selection.EvaluateEntries(unruledPetEntries, false, false, 1) == SelectionOutcome.OnlyAlone, "unruled pet card does not count when IncludePets is false");

        // 2. People groups: default from kind, explicit group preserved, MembersByGroup ordering, PersonSenders excludes pets.
        var groupedMembers = new[]
        {
            new Member("pip", "Pip", ["Pip"], "pet"),
            new Member("sam", "Sam", ["Sam"], "person", "friends"),
            new Member("nana", "Nana", ["Nana"], "person", "relatives"),
            new Member("sky", "Sky", ["Sky", "SkyAlt"], "person"),
            new Member("fern", "Fern", ["Fern"], "person", "family"),
            new Member("reed", "Reed", ["Reed"], "person", "family"),
        };
        Check(groupedMembers[0].EffectiveGroup == "pets" && groupedMembers[0].IsPet, "pet defaults to pets group");
        Check(groupedMembers[3].EffectiveGroup == "family" && !groupedMembers[3].IsPet, "person defaults to family group");
        Check(groupedMembers[1].EffectiveGroup == "friends" && groupedMembers[2].EffectiveGroup == "relatives", "explicit groups kept");

        var folder = Path.Combine(parentRoot, "w1-takeout");
        Directory.CreateDirectory(folder);
        void WriteTakeout(string name, params string[] people)
        {
            File.WriteAllText(Path.Combine(folder, name), "img:" + name);
            var json = JsonSerializer.Serialize(new
            {
                people = people.Select(p => new { name = p }).ToArray(),
                photoTakenTime = new { timestamp = "1700000000" }
            });
            File.WriteAllText(Path.Combine(folder, name + ".json"), json);
        }
        WriteTakeout("01-sky-alone.jpg", "Sky");
        WriteTakeout("02-sky-two-aliases.jpg", "Sky", "SkyAlt");
        WriteTakeout("03-sky-and-fern.jpg", "Sky", "Fern");
        WriteTakeout("04-sky-and-reed.jpg", "Sky", "Reed");
        WriteTakeout("05-sky-and-pip.jpg", "Sky", "Pip");
        WriteTakeout("06-blocked-pair.jpg", "Sky", "Reed", "Pine");
        WriteTakeout("07-sky-and-stranger.jpg", "Sky", "Stranger");

        var dest = new Destination(
            new Uri("https://w1.home.test/"),
            new AlbumInfo(2, "Cedar Days", groupedMembers, AlbumId: "alb-w1", Generation: 100L),
            new Limits(true, true, true, 5000, 100, ["JPEG", "PNG"]));
        var lib = Library.Scan(folder, true);
        var sel = new Selection(lib, dest);
        Check(sel.MembersByGroup.Select(m => m.Id).SequenceEqual(["sky", "fern", "reed", "nana", "sam", "pip"]),
            "MembersByGroup orders family -> relatives -> friends -> pets");
        Check(sel.PersonSenders.All(m => !m.IsPet) && sel.PersonSenders.Length == 5, "PersonSenders excludes pets");

        var sky = groupedMembers.Single(m => m.Id == "sky");
        var fern = groupedMembers.Single(m => m.Id == "fern");
        var reed = groupedMembers.Single(m => m.Id == "reed");
        var pip = groupedMembers.Single(m => m.Id == "pip");

        sel.Rules["Sky"].Include = sky;
        sel.Rules["Sky"].WithOthers = true;
        sel.Rules["SkyAlt"].Include = sky;
        sel.Rules["SkyAlt"].WithOthers = false; // deliberate conflict with Sky: stricter rule must win & conflict reported!
        sel.Rules["Fern"].Include = fern;
        sel.Rules["Reed"].Include = reed;
        sel.Rules["Reed"].WithOthers = true;
        sel.Rules["Pip"].Include = pip;
        sel.Rules["Pine"].KeepOut = true;
        Check(sel.ConflictingRuleMembers().Select(m => m.Id).SequenceEqual(["sky"]), "conflicting labels for same member reported");

        sel.ApplyRules();
        // Conflicting rules for the same member must block sending/comparing, matching the Mac.
        using (var conflictClient = new AlbumClient(new Simulated()))
            await Refused(() => conflictClient.Compare(sel, "k"), "conflicting rules for the same member block Compare/Send");
        Check(sel.Count == 3, $"Takeout withOthers expected 3 selected (sky+fern, sky+reed, sky+pip), got {sel.Count}");
        Check(sel.Blocked == 1, $"Takeout KeepOut over two withOthers expected 1 blocked, got {sel.Blocked}");
        Check(sel.SkippedAlone == 3, $"Takeout expected 3 alone-only (alone, two aliases, stranger), got {sel.SkippedAlone}");
        Check(sel.AloneOnlyMemberNames().Contains("Sky"), "AloneOnlyMemberNames reports Sky");

        // Disabling pets excludes sky+pip into SkippedAlone.
        sel.IncludePets = false;
        sel.ApplyRules();
        Check(sel.Count == 2 && sel.SkippedAlone == 4, "disabling pets moves sky+pip to SkippedAlone");
        sel.IncludePets = true;
        // Unruled pet label (Pip set to No rule) still counts as a pet companion in Takeout, matching Mac.
        sel.Rules["Pip"].Include = null;
        sel.ApplyRules();
        Check(sel.Count == 3 && sel.SkippedAlone == 3, "unruled pet label still allows Sky + Pip when IncludePets is true");
        sel.Rules["Pip"].Include = pip;
        sel.ApplyRules();

        // 3. Persistence round-trip (v2 for downgrade safety) + legacy v1 JSON without withOthers / withOthersMembers.
        var sdir = Path.Combine(parentRoot, "w1-state");
        var st = new StateStore(sdir);
        sel.Rules["SkyAlt"].WithOthers = true;
        sel.SetIncludePets(false);
        st.Save(sel.ExportState());
        var loaded = st.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation);
        Check(loaded != null && loaded.Version == 2 && SavedAlbumState.CurrentVersion == 2, "new state writes version 2 so older v1 builds refuse it safely");
        Check(loaded!.Rules.Any(r => r.Label == "Sky" && r.WithOthers) && !loaded.IncludePets, "SavedRule persists WithOthers and IncludePets");
        var restored = new Selection(lib, dest);
        restored.RestoreFrom(loaded);
        Check(!restored.IncludePets, "RestoreFrom restores IncludePets=false");
        restored.SetIncludePets(true);
        restored.ApplyRules();
        Check(restored.Rules["Sky"].WithOthers && restored.Count == 3 && restored.SkippedAlone == 3,
            "RestoreFrom preserves withOthers rules and selection counts");
        sel.SetIncludePets(true);
        sel.ApplyRules();

        string legacyJson = """
        {
          "version": 1,
          "address": "https://legacy-w1.home.test/",
          "source": "google-takeout",
          "root": "C:\\Photos",
          "defaultZoneId": "UTC",
          "rules": [{"label": "Sky", "memberId": "sky", "keepOut": false}],
          "choices": [],
          "tripZones": [],
          "pending": null,
          "receipts": {}
        }
        """;
        var legacyUri = new Uri("https://legacy-w1.home.test/");
        Directory.CreateDirectory(sdir);
        File.WriteAllText(st.PathFor(legacyUri), legacyJson);
        var legacyLoaded = st.Load(legacyUri);
        Check(legacyLoaded != null && legacyLoaded.Rules.Length == 1 && !legacyLoaded.Rules[0].WithOthers && legacyLoaded.WithOthersMembers == null,
            "legacy v1 state file without withOthers fields loads cleanly");

        // 4. Manual folder mode runs through the exact same withOthers rule, restores skipped photos when unticked,
        // persists skipped photos across restarts, and NEVER leaks folder memberWithOthers into Takeout!
        var plainFolder = Path.Combine(parentRoot, "w1-folder");
        Directory.CreateDirectory(plainFolder);
        File.WriteAllText(Path.Combine(plainFolder, "f1.jpg"), "img");
        File.WriteAllText(Path.Combine(plainFolder, "f2.jpg"), "img");
        var plainLib = Library.Scan(plainFolder, false);
        var manual = new Selection(plainLib, dest);
        manual.SetMemberWithOthers("sky", true);
        var p1 = plainLib.Photos[0];
        var p2 = plainLib.Photos[1];
        Check(manual.AssignChecked(p1, [sky]) == SelectionOutcome.OnlyAlone, "manual single withOthers member returns OnlyAlone");
        Check(manual.Count == 0 && manual.SkippedAlone == 1 && manual.IsAloneOnly(p1), "manual OnlyAlone not selected and tracked in SkippedAlone");
        Check(manual.AloneOnlyMemberNames().SequenceEqual(["Sky"]), "manual AloneOnlyMemberNames reports Sky from saved choice");

        // Save folder state with skipped photo -> restart -> SkippedAlone count survives AND unticking restores p1!
        var folderStore = new StateStore(Path.Combine(parentRoot, "w1-folder-state"));
        folderStore.Save(manual.ExportState());
        var savedFolderState = folderStore.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!;
        Check(savedFolderState.WithOthersMembers != null && savedFolderState.WithOthersMembers.Contains("sky"), "folder state persists WithOthersMembers");
        Check(savedFolderState.AloneChoices != null && savedFolderState.AloneChoices.Length == 1, "folder state persists skipped AloneChoices");

        var manualReopened = new Selection(plainLib, dest);
        manualReopened.RestoreFrom(savedFolderState);
        Check(manualReopened.Count == 0 && manualReopened.SkippedAlone == 1 && manualReopened.IsAloneOnly(p1),
            "reopened folder import preserves skipped solo photo count");
        manualReopened.SetMemberWithOthers("sky", false);
        manualReopened.ReapplyWithOthersToChoices();
        Check(manualReopened.Count == 1 && manualReopened.SkippedAlone == 0 && manualReopened.Get(p1) != null,
            "unticking Only with others restores previously skipped folder photo");

        // Folder memberWithOthers MUST NOT leak into a Takeout import on the same album!
        var takeoutAfterFolder = new Selection(lib, dest);
        takeoutAfterFolder.RestoreFrom(savedFolderState);
        Check(!takeoutAfterFolder.IsMemberWithOthers("sky"), "folder memberWithOthers does not restore into Takeout");
        takeoutAfterFolder.Rules["Sky"].Include = sky;
        takeoutAfterFolder.Rules["Sky"].WithOthers = false;
        takeoutAfterFolder.ApplyRules();
        Check(takeoutAfterFolder.SkippedAlone == 0 && takeoutAfterFolder.Count >= 2,
            "Takeout Sky with Include rule is not silently skipped by earlier folder memberWithOthers");

        // Verify manual companion + re-apply still works as before.
        Check(manual.AssignChecked(p1, [sky, fern]) == SelectionOutcome.Ready, "manual withOthers + companion selects photo");
        Check(manual.Count == 1 && manual.SkippedAlone == 0, "adding companion clears SkippedAlone");
        Check(manual.AssignChecked(p2, [sky, pip]) == SelectionOutcome.Ready, "manual withOthers + pet selects photo when pets enabled");
        manual.SetMemberWithOthers("fern", false);
        manual.Assign(p2, [reed]);
        manual.SetMemberWithOthers("reed", true);
        manual.ReapplyWithOthersToChoices();
        Check(manual.Count == 1 && manual.SkippedAlone == 1 && manual.IsAloneOnly(p2), "ReapplyWithOthersToChoices drops single withOthers manual choice");
        manual.SetMemberWithOthers("reed", false);
        manual.ReapplyWithOthersToChoices();
        Check(manual.Count == 2 && manual.SkippedAlone == 0, "unticking Reed restores p2 back to chosen");
        await Task.CompletedTask;
    }


    internal static async Task CheckUnlabelledImportAndCreateMembers(string parentRoot)
    {
        var pollFast = TimeSpan.FromMilliseconds(5);

        // 1. Plain folder unlabelled import (recognize: true) on an empty-member album + old-server refusal.
        {
            var folder = Path.Combine(parentRoot, "w9-plain-unlabelled");
            var sdir = Path.Combine(parentRoot, "w9-plain-unlabelled-state");
            Directory.CreateDirectory(Path.Combine(folder, "TripSubfolder"));
            File.WriteAllText(Path.Combine(folder, "u1.jpg"), "unlabelled-1");
            File.WriteAllText(Path.Combine(folder, "TripSubfolder", "u2.jpg"), "unlabelled-2");

            // Server without unlabelledImport refuses SetIncludeUnlabelled and AssignUnlabelled.
            var oldServer = new BackgroundQueueSimulated { Members = [], UnlabelledImport = false };
            using (var oldClient = new AlbumClient(oldServer))
            {
                var oldDest = await oldClient.Connect("https://old-unlabelled.home.test/");
                var oldLib = Library.Scan(folder, takeout: false);
                var oldSel = new Selection(oldLib, oldDest);
                await Refused(() => { oldSel.SetIncludeUnlabelled(true); return Task.CompletedTask; }, "old server refuses SetIncludeUnlabelled");
                await Refused(() => { oldSel.AssignUnlabelled(oldLib.Photos[0]); return Task.CompletedTask; }, "old server refuses AssignUnlabelled");
            }

            // Modern server with members: [], unlabelledImport: true, backgroundImport: true.
            var server = new BackgroundQueueSimulated
            {
                Members = [],
                UnlabelledImport = true,
                BackgroundImport = true,
                ProcessingProgress = true
            };
            var store = new StateStore(sdir);
            using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
            var dest = await client.Connect("https://unlabelled.home.test/");
            Check(dest.Info.Members.Length == 0 && dest.Info.UnlabelledImport, "empty-member album advertises unlabelledImport");

            var lib = Library.Scan(folder, takeout: false);
            var sel = new Selection(lib, dest);
            sel.SetIncludeUnlabelled(true);
            sel.ReapplyWithOthersToChoices();
            Check(sel.Count == 2 && sel.UnlabelledSelectedCount == 2, $"expected 2 unlabelled folder photos selected, got {sel.Count}");

            // StateStore round-trip preserves IncludeUnlabelled and Recognize choices.
            sel.AssignUnlabelled(lib.Photos[0], new DateOnly(2026, 7, 10));
            store.Save(sel.ExportState());
            var restored = new Selection(lib, dest);
            restored.RestoreFrom(store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!);
            Check(restored.IncludeUnlabelled && restored.Count == 2 && restored.UnlabelledSelectedCount == 2
                && restored.DateHint(lib.Photos[0]) == "2026-07-10T12:00:00",
                "RestoreFrom preserves IncludeUnlabelled, Recognize choices, and fallback date");

            // Downgrading server before Send refuses before transferring any bytes.
            server.UnlabelledImport = false;
            await Refused(() => client.SendWithState(restored, "w9-u-key", store, null, default, pollInterval: pollFast),
                "downgraded server without unlabelledImport must refuse before upload");
            Check(server.TotalUploads == 0, "zero bytes sent when unlabelledImport unavailable");

            server.UnlabelledImport = true;
            var outcome = await client.SendWithState(restored, "w9-u-key", store, null, default, pollInterval: pollFast);
            Check(outcome.Summary == new Summary(0, 0, 2, 0) && server.RecognizePhotosSeen == 2,
                $"expected 2 waiting recognize:true photos, got summary={outcome.Summary}, recognize={server.RecognizePhotosSeen}");
            var afterSend = store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!;
            Check(afterSend.Receipts.Count == 2 && afterSend.Receipts.Values.All(r => r.Outcome == "waiting"),
                "held unlabelled photos recorded with waiting receipt");
        }

        // 2. Takeout export with IncludeUnlabelled=true: unlabelled included, named mapped normally, Keep out/trashed/archived/damaged/unruled-person excluded!
        {
            var takeoutDir = Path.Combine(parentRoot, "w9-takeout-unlabelled");
            var sdir = Path.Combine(parentRoot, "w9-takeout-unlabelled-state");
            Directory.CreateDirectory(takeoutDir);
            File.WriteAllText(Path.Combine(takeoutDir, "unlabelled.jpg"), "tk-unlabelled");
            File.WriteAllText(Path.Combine(takeoutDir, "unlabelled.jpg.json"), """{"title":"unlabelled.jpg"}""");
            File.WriteAllText(Path.Combine(takeoutDir, "named.jpg"), "tk-named");
            File.WriteAllText(Path.Combine(takeoutDir, "named.jpg.json"), """{"people":[{"name":"Ivy"}]}""");
            File.WriteAllText(Path.Combine(takeoutDir, "vetoed.jpg"), "tk-vetoed");
            File.WriteAllText(Path.Combine(takeoutDir, "vetoed.jpg.json"), """{"people":[{"name":"Oak"}]}""");
            File.WriteAllText(Path.Combine(takeoutDir, "stranger.jpg"), "tk-stranger");
            File.WriteAllText(Path.Combine(takeoutDir, "stranger.jpg.json"), """{"people":[{"name":"Stranger"}]}""");
            File.WriteAllText(Path.Combine(takeoutDir, "trashed.jpg"), "tk-trashed");
            File.WriteAllText(Path.Combine(takeoutDir, "trashed.jpg.json"), """{"trashed":true}""");
            File.WriteAllText(Path.Combine(takeoutDir, "archived.jpg"), "tk-archived");
            File.WriteAllText(Path.Combine(takeoutDir, "archived.jpg.json"), """{"archived":true}""");
            File.WriteAllText(Path.Combine(takeoutDir, "damaged.jpg"), "tk-damaged");
            File.WriteAllText(Path.Combine(takeoutDir, "damaged.jpg.json"), "{bad json");

            var server = new BackgroundQueueSimulated { UnlabelledImport = true, BackgroundImport = false };
            using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
            var dest = await client.Connect("https://tk-unlabelled.home.test/");
            var lib = Library.Scan(takeoutDir, takeout: true);
            var sel = new Selection(lib, dest);
            sel.SetIncludeUnlabelled(true);
            sel.Rules["Ivy"].Include = dest.Info.Members.Single(m => m.Id == "ivy");
            sel.Rules["Oak"].KeepOut = true;
            sel.ApplyRules();

            Check(sel.Count == 2 && sel.UnlabelledSelectedCount == 1 && sel.Blocked == 2,
                $"expected 2 selected (1 named + 1 unlabelled) and 2 blocked (Oak + trashed), got Count={sel.Count}, Unlabelled={sel.UnlabelledSelectedCount}, Blocked={sel.Blocked}");
            var namedChoice = sel.Get(lib.Photos.Single(p => p.Relative == "named.jpg"))!;
            var unlabelledChoice = sel.Get(lib.Photos.Single(p => p.Relative == "unlabelled.jpg"))!;
            Check(!namedChoice.Recognize && namedChoice.Members.SequenceEqual(["ivy"]), "named Takeout photo uses member ID without recognize:true");
            Check(unlabelledChoice.Recognize && unlabelledChoice.Members.Length == 0, "unlabelled Takeout photo uses recognize:true with empty members");
            Check(sel.Get(lib.Photos.Single(p => p.Relative == "stranger.jpg")) == null, "unruled person photo is not treated as unlabelled");
            Check(sel.Get(lib.Photos.Single(p => p.Relative == "damaged.jpg")) == null, "damaged-sidecar photo is not selected automatically");

            var outcome = await client.SendWithState(sel, "w9-tk-key", new StateStore(sdir), null, default);
            Check(outcome.Summary == new Summary(1, 0, 1, 0) && server.RecognizePhotosSeen == 1 && server.NamedPhotosSeen == 1,
                $"expected 1 added + 1 waiting on mixed named/unlabelled finish, got {outcome.Summary}");
        }

        // 3. In-app family member creation (createMembers / POST /api/admin/import/members) from an empty-member album -> import!
        {
            var folder = Path.Combine(parentRoot, "w9-create-members");
            var sdir = Path.Combine(parentRoot, "w9-create-members-state");
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "sky.jpg"), "photo-sky");
            File.WriteAllText(Path.Combine(folder, "sky.jpg.json"), """{"people":[{"name":"Sky"}]}""");
            File.WriteAllText(Path.Combine(folder, "pebble.jpg"), "photo-pebble");
            File.WriteAllText(Path.Combine(folder, "pebble.jpg.json"), """{"people":[{"name":"Pebble"}]}""");

            var server = new BackgroundQueueSimulated
            {
                Members = [],
                CreateMembers = true,
                BackgroundImport = true,
                ProcessingProgress = true
            };
            using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));

            // Plain HTTP refuses member creation before ever attempting login.
            var httpDest = await client.Connect("http://127.0.0.1:8080/");
            var suggestionServer = new SuggestionServer();
            using var suggestClient = new AlbumClient(suggestionServer);
            var proposed = NewMemberProposal.Create("Sky", "person", "family", "example", "sky");
            await Refused(() => suggestClient.SuggestMembers(httpDest, [proposed], default),
                "No suggestions without capability");
            var offered = httpDest with { Info = httpDest.Info with { SuggestMembers = true } };
            await suggestClient.SuggestMembers(offered, [proposed], default);
            Check(suggestionServer.Calls == 1, "One explicit suggestion without admin login");
            var validProp = NewMemberProposal.Create("Sky", "person", "friends", "private-lib-scope", "private-card-sky");
            await Refused(() => client.CreateMembersWithSignIn(httpDest, [validProp], "admin", "fixture-pass"),
                "CreateMembers must require HTTPS");
            Check(server.AdminActions.Count == 0, "HTTP rejection must not contact /api/admin/login");

            var httpsDest = await client.Connect("https://fresh-family.home.test/");
            Check(httpsDest.Info.Members.Length == 0 && httpsDest.Info.SupportsCreateMembers, "empty HTTPS album supports createMembers");

            // Invalid names / groups / duplicate proposals are rejected locally before /api/admin/login.
            foreach (Action badProposal in new Action[]
            {
                () => NewMemberProposal.Create("   ", "person", "family", "lib", "k1"),
                () => NewMemberProposal.Create(new string('a', 41), "person", "family", "lib", "k2"),
                () => NewMemberProposal.Create("Sky, Kit", "person", "family", "lib", "k3"),
                () => NewMemberProposal.Create("<Sky>", "person", "family", "lib", "k4"),
                () => NewMemberProposal.Create("Sky\nKit", "person", "family", "lib", "k5"),
                () => NewMemberProposal.Create("Sky", "person", "pets", "lib", "k6"),
                () => NewMemberProposal.Create("Pebble", "pet", "family", "lib", "k7")
            })
            {
                await Refused(() => { badProposal(); return Task.CompletedTask; }, "invalid NewMemberProposal must be rejected");
            }
            await Refused(() => client.CreateMembersWithSignIn(httpsDest, [validProp, validProp], "admin", "fixture-pass"),
                "duplicate sourceKey in one request refused before login");
            Check(server.AdminActions.Count == 0, "invalid proposals never touch /api/admin/login");

            var lib = Library.Scan(folder, takeout: true);
            var sel = new Selection(lib, httpsDest);
            sel.SetStartDate(new DateOnly(2020, 1, 1));

            var skyProposal = NewMemberProposal.Create("  Sky  ", "person", "friends", "private-lib-scope", "private-card-sky");
            var petProposal = NewMemberProposal.Create("Pebble", "pet", null, "private-lib-scope", "private-card-pebble");
            Check(skyProposal.Name == "Sky" && skyProposal.Group == "friends" && petProposal.Group == "pets",
                "whitespace normalization and default pet group");

            var (refreshedDest, createdMembers) = await client.CreateMembersWithSignIn(
                httpsDest, [skyProposal, petProposal], "admin", "fixture-only-pass");
            Check(createdMembers.Length == 2 && refreshedDest.Info.Members.Length == 2,
                "2 members created and returned in refreshed Destination");
            Check(server.AdminActions.SequenceEqual(["/api/admin/login", "/api/admin/import/members", "/api/admin/logout"]),
                $"expected login -> import/members -> logout sequence, got [{string.Join(", ", server.AdminActions)}]");

            // Refresh active Selection in-app without rescanning or reconnecting manually, map rules, and import!
            sel = sel.WithUpdatedAlbum(refreshedDest);
            Check(sel.StartDate == new DateOnly(2020, 1, 1) && sel.MembersByGroup.Length == 2,
                "WithUpdatedAlbum preserves settings and exposes newly created members");
            foreach (var m in createdMembers)
                sel.Rules[m.Name].Include = m;
            sel.SetStartDate(null);
            sel.ApplyRules();
            Check(sel.Count == 2, $"expected both photos matched to newly created members, got {sel.Count}");

            var sendOutcome = await client.SendWithState(sel, "w9-cm-key", new StateStore(sdir), null, default, pollInterval: pollFast);
            Check(sendOutcome.Summary == new Summary(2, 0, 0, 0),
                $"import immediately after in-app member creation expected Summary(2,0,0,0), got {sendOutcome.Summary}");
        }

        // 4. Items 2 & 5: removed unlabelled photos stay removed across toggles/restore, and AssignUnlabelled rejects labelled photos!
        {
            var folder = Path.Combine(parentRoot, "w9-removal-and-labels");
            var sdir = Path.Combine(parentRoot, "w9-removal-and-labels-state");
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "keep.jpg"), "keep-u");
            File.WriteAllText(Path.Combine(folder, "drop.jpg"), "drop-u");

            var server = new BackgroundQueueSimulated { UnlabelledImport = true, BackgroundImport = true };
            var store = new StateStore(sdir);
            using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
            var dest = await client.Connect("https://removal.home.test/");
            var lib = Library.Scan(folder, takeout: false);
            var sel = new Selection(lib, dest);
            sel.SetIncludeUnlabelled(true);
            sel.ReapplyWithOthersToChoices();
            Check(sel.Count == 2, "both unlabelled photos initially selected");

            var dropPhoto = lib.Photos.Single(p => p.Relative == "drop.jpg");
            sel.Remove(dropPhoto);
            Check(sel.Count == 1, "drop.jpg removed on review");

            // Toggling pets or member Only-with-others rules and calling ReapplyWithOthersToChoices must NOT re-add drop.jpg!
            sel.SetIncludePets(false);
            sel.ReapplyWithOthersToChoices();
            sel.SetMemberWithOthers("ivy", true);
            sel.ReapplyWithOthersToChoices();
            Check(sel.Count == 1 && sel.Get(dropPhoto) == null, "removed unlabelled photo must not come back after toggles");

            // Persisting and restoring state preserves the removal, while a newly discovered undecided file IS added!
            store.Save(sel.ExportState());
            File.WriteAllText(Path.Combine(folder, "fresh.jpg"), "fresh-u");
            var libWithFresh = Library.Scan(folder, takeout: false);
            var restored = new Selection(libWithFresh, dest);
            restored.RestoreFrom(store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!);
            restored.ReapplyWithOthersToChoices();
            Check(restored.Count == 2
                && restored.Get(libWithFresh.Photos.Single(p => p.Relative == "drop.jpg")) == null
                && restored.Get(libWithFresh.Photos.Single(p => p.Relative == "fresh.jpg")) is { Recognize: true },
                $"expected keep.jpg + fresh.jpg selected and drop.jpg still removed after restore, got Count={restored.Count}");

            // Item 5: AssignUnlabelled rejects photos that carry labels (cannot bypass Only-with-others!).
            var tkDir = Path.Combine(parentRoot, "w9-labelled-reject");
            Directory.CreateDirectory(tkDir);
            File.WriteAllText(Path.Combine(tkDir, "solo.jpg"), "solo-ivy");
            File.WriteAllText(Path.Combine(tkDir, "solo.jpg.json"), """{"people":[{"name":"Ivy"}]}""");
            var tkLib = Library.Scan(tkDir, takeout: true);
            var tkSel = new Selection(tkLib, dest);
            tkSel.Rules["Ivy"].Include = dest.Info.Members.Single(m => m.Id == "ivy");
            tkSel.Rules["Ivy"].WithOthers = true;
            tkSel.ApplyRules();
            Check(tkSel.Count == 0 && tkSel.SkippedAlone == 1, "Only-with-others solo photo skipped");
            await Refused(() => { tkSel.AssignUnlabelled(tkLib.Photos[0]); return Task.CompletedTask; },
                "AssignUnlabelled must reject photos that have labels");
            Check(tkSel.Count == 0, "rejected AssignUnlabelled left photo unselected");
        }
    }

}
