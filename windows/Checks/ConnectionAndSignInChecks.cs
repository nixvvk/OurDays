using OurDays.Import;
using static CheckHelpers;

// Sign-in and album connection: album identity, restore generation, empty-member connect, and deleted batch status.
static class ConnectionAndSignInChecks
{
    internal static async Task CheckAlbumIdentity(string parentRoot)
    {
        var folder = Path.Combine(parentRoot, "h5-photos");
        var sdir = Path.Combine(parentRoot, "h5-state");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "p1.jpg"), "img-1");
        File.WriteAllText(Path.Combine(folder, "p2.jpg"), "img-2");
        var st = new StateStore(sdir);

        const long gen1 = 1765770000123456L;
        const long gen2 = 1765770000987654L;

        // Case 1: Same album (albumId = alb-1, 16-digit microsecond generation).
        var server1 = new ResumeSimulated { AlbumId = "alb-1", Generation = gen1, RecordsSenders = true };
        using (var c1 = new AlbumClient(server1))
        {
            var dest1 = await c1.Connect("https://old.home.test");
            Check(dest1.Info.Generation == gen1, "H5 case 1 deserializes 64-bit microsecond generation");
            var lib1 = Library.Scan(folder, false);
            var sel1 = new Selection(lib1, dest1);
            sel1.SetSender("ivy");
            foreach (var p in lib1.Photos) sel1.Assign(p, [dest1.Info.Members[0]]);
            var out1 = await c1.SendWithState(sel1, "win-key", st, null, default);
            Check(out1.Summary == new Summary(2, 0, 0, 0), "H5 case 1 initial send");

            var loaded1 = st.Load(dest1.Address, dest1.Info.AlbumId, dest1.Info.Generation);
            Check(loaded1 != null && loaded1.Generation == gen1 && loaded1.Receipts.Count == 2 && loaded1.SenderId == "ivy",
                "H5 case 1 state persisted by albumId with 64-bit generation");
            var sel1b = new Selection(lib1, dest1);
            sel1b.RestoreFrom(loaded1!);
            var out1b = await c1.SendWithState(sel1b, "win-key", st, null, default);
            Check(out1b.Summary == new Summary(0, 2, 0, 0), "H5 case 1 repeat skips confirmed photos");
        }

        // Case 2: New album at the old address (different albumId = alb-2, empty album).
        var server2 = new ResumeSimulated { AlbumId = "alb-2", Generation = gen1 };
        using (var c2 = new AlbumClient(server2))
        {
            var dest2 = await c2.Connect("https://old.home.test");
            Check(st.Load(dest2.Address, dest2.Info.AlbumId, dest2.Info.Generation) == null,
                "H5 case 2: new album at old address does not reuse old album state");
            var lib2 = Library.Scan(folder, false);
            var sel2 = new Selection(lib2, dest2);
            foreach (var p in lib2.Photos) sel2.Assign(p, [dest2.Info.Members[0]]);
            var out2 = await c2.SendWithState(sel2, "win-key", st, null, default);
            Check(out2.Summary == new Summary(2, 0, 0, 0), "H5 case 2: new album receives both photos fresh");
        }

        // Case 3: Older backup restored at old address (same albumId = alb-1, generation bumped to gen2, missing p2).
        var server3 = new ResumeSimulated { AlbumId = "alb-1", Generation = gen2 };
        // Simulate older backup that only kept p1.
        var libScan = Library.Scan(folder, false);
        string p1Id = Library.Digest(libScan.LibraryId("win-key") + "\np1.jpg");
        string p1Rev = libScan.Photos.Single(p => p.Relative == "p1.jpg").Revision;
        server3.SeedKnown(p1Id, p1Rev);
        using (var c3 = new AlbumClient(server3))
        {
            var dest3 = await c3.Connect("https://old.home.test");
            Check(dest3.Info.Generation == gen2, "H5 case 3 deserializes bumped 64-bit generation");
            var loaded3 = st.Load(dest3.Address, dest3.Info.AlbumId, dest3.Info.Generation);
            Check(loaded3 != null && loaded3.Generation == gen2 && loaded3.Receipts.Count == 0 && loaded3.Pending == null && loaded3.SenderId == "ivy",
                "H5 case 3: generation bump clears stale receipts and pending while preserving album choices");
            var sel3 = new Selection(libScan, dest3);
            sel3.RestoreFrom(loaded3!);
            var out3 = await c3.SendWithState(sel3, "win-key", st, null, default);
            Check(out3.Summary == new Summary(1, 1, 0, 0), "H5 case 3: restored album re-receives missing p2 and confirms p1");
        }

        // Case 4: Same album at a new address (same albumId = alb-1, generation = gen2, new URL).
        using (var c4 = new AlbumClient(server3))
        {
            var dest4 = await c4.Connect("https://new-home.test");
            var loaded4 = st.Load(dest4.Address, dest4.Info.AlbumId, dest4.Info.Generation);
            Check(loaded4 != null && loaded4.Generation == gen2 && loaded4.Receipts.Count == 1 && loaded4.SenderId == "ivy"
                && loaded4.Address == "https://new-home.test/",
                "H5 case 4: same album at new address finds saved state by albumId");
            var sel4 = new Selection(libScan, dest4);
            sel4.RestoreFrom(loaded4!);
            Check(sel4.Count == 2, "H5 case 4: saved choices carried across address change");
            var out4 = await c4.SendWithState(sel4, "win-key", st, null, default);
            Check(out4.Summary == new Summary(0, 2, 0, 0), "H5 case 4: same album at new address confirms all photos without re-uploading");
        }

        // Case 5: Interrupted import resumes cleanly under a 16-digit microsecond generation and drops pending on restore.
        var server5 = new ResumeSimulated { AlbumId = "alb-resume", Generation = gen1 };
        using (var c5 = new AlbumClient(server5))
        {
            var dest5 = await c5.Connect("https://resume-gen.home.test");
            var sel5 = new Selection(libScan, dest5);
            foreach (var p in libScan.Photos) sel5.Assign(p, [dest5.Info.Members[0]]);
            using var cts = new CancellationTokenSource();
            server5.AfterUploads = 1;
            server5.OnHitUpload = cts.Cancel;
            try { await c5.SendWithState(sel5, "win-key", st, null, cts.Token); throw new Exception("H5 case 5 interrupt missed"); }
            catch (OperationCanceledException) { }
            server5.OnHitUpload = null;
            server5.AfterUploads = 0;

            var pending = st.Load(dest5.Address, dest5.Info.AlbumId, dest5.Info.Generation);
            Check(pending?.Pending != null && pending.Generation == gen1, "H5 case 5 pending batch persisted with 64-bit generation");
            var sel5b = new Selection(libScan, dest5);
            sel5b.RestoreFrom(pending!);
            var resumed = await c5.SendWithState(sel5b, "win-key", st, null, default);
            Check(resumed.Summary == new Summary(2, 0, 0, 0) && server5.BatchesCreated == 1 && server5.TotalUploads == 2,
                "H5 case 5 resumes same batch under 64-bit generation without re-uploading photo 1");
        }
    }


    internal static async Task CheckEmptyMemberConnectAndDeletedStatus(string parentRoot)
    {
        // 1. AlbumClient.Connect succeeds when members is empty ([]), while still validating contract, album name, and any present members.
        {
            var server = new ResumeSimulated
            {
                OverrideMembers = [],
                AlbumId = "alb-empty-fresh",
                Generation = 1L,
                RecordsSenders = true,
                SupportsScans = true
            };
            using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
            var dest = await client.Connect("https://fresh.home.test/");
            Check(dest.Info.Members.Length == 0 && dest.Info.Album == "Resume Demo", "Connect succeeds when members: []");

            // Present members with bad fields or duplicate IDs are still rejected.
            foreach (var badInfo in new[]
            {
                new AlbumInfo(1, "Wrong Contract", []),
                new AlbumInfo(2, "   ", []),
                new AlbumInfo(2, "Blank Member Id", [new Member("", "Ivy", [], "person")]),
                new AlbumInfo(2, "Blank Member Name", [new Member("ivy", " ", [], "person")]),
                new AlbumInfo(2, "Bad Member Kind", [new Member("ivy", "Ivy", [], "robot")]),
                new AlbumInfo(2, "Duplicate Member Ids", [new Member("ivy", "Ivy", [], "person"), new Member("ivy", "Ivy 2", [], "pet")])
            })
            {
                var badServer = new CustomInfoSimulated(badInfo);
                using var badClient = new AlbumClient(badServer);
                await Refused(() => badClient.Connect("https://bad.home.test/"), $"Connect must reject invalid info ({badInfo.Album})");
            }

            // Selection handles Members.Length == 0 cleanly without crashing.
            var folder = Path.Combine(parentRoot, "w7-empty-members");
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "a.jpg"), "photo-a");
            File.WriteAllText(Path.Combine(folder, "a.jpg.json"), """{"people":[{"name":"Ivy"}]}""");
            File.WriteAllText(Path.Combine(folder, "b.jpg"), "photo-b");
            File.WriteAllText(Path.Combine(folder, "b.jpg.json"), """{"people":[{"name":"Oak"}]}""");
            File.WriteAllText(Path.Combine(folder, "c.jpg"), "photo-c");

            var lib = Library.Scan(folder, takeout: true);
            var sel = new Selection(lib, dest);
            Check(sel.MembersByGroup.Length == 0 && sel.PersonSenders.Length == 0, "empty MembersByGroup and PersonSenders");
            Check(sel.ConflictingRuleMembers().Length == 0 && sel.AloneOnlyMemberNames().Length == 0, "empty conflict/alone helpers");
            sel.SetSender("ivy");
            Check(sel.SenderId == null && !sel.SenderChosen, "unknown sender ignored on empty-member album");
            sel.SetSender(null);
            Check(sel.SenderId == null && sel.SenderChosen, "Rather not say works on empty-member album");
            sel.SetMemberWithOthers("ivy", true);
            Check(!sel.IsMemberWithOthers("ivy"), "SetMemberWithOthers is safe no-op on empty-member album");

            sel.Rules["Oak"].KeepOut = true;
            sel.ApplyRules();
            Check(sel.Count == 0 && sel.Blocked == 1, "Keep out still blocks on empty-member album while Count stays 0");

            var photoC = lib.Photos.Single(p => p.Relative == "c.jpg");
            await Refused(() => { sel.Assign(photoC, []); return Task.CompletedTask; }, "Assign([]) refused");
            await Refused(() => { sel.Assign(photoC, [new Member("ivy", "Ivy", [], "person")]); return Task.CompletedTask; },
                "Assign with non-album member refused");

            // StateStore ExportState / RestoreFrom (even from a prior state that had member references) restores cleanly.
            var sdir = Path.Combine(parentRoot, "w7-empty-state");
            var store = new StateStore(sdir);
            var priorWithStaleMember = sel.ExportState() with
            {
                Rules = [new SavedRule("Ivy", "ivy", false), new SavedRule("Oak", null, true)],
                Choices = [new SavedChoice("c.jpg", ["ivy"], "2026-07-10T12:00:00")],
                SenderId = "ivy",
                SenderChosen = true,
                WithOthersMembers = ["ivy"]
            };
            store.Save(priorWithStaleMember);
            var restored = new Selection(lib, dest);
            restored.RestoreFrom(store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!);
            Check(restored.Count == 0 && restored.Blocked == 1 && restored.SenderId == null && !restored.SenderChosen,
                "RestoreFrom drops stale member choices/rules cleanly when album has 0 members");

            await Refused(() => client.Compare(restored, "w7-key"), "Compare with 0 selected photos refused cleanly");
            await Refused(() => client.SendWithState(restored, "w7-key", store, null, default), "SendWithState with 0 selected photos refused cleanly");
        }

        // 2. PollBatch, Send, SendWithState, and interrupted-batch resume accept "deleted" file status cleanly.
        {
            var folder = Path.Combine(parentRoot, "w7-deleted-status");
            var sdir = Path.Combine(parentRoot, "w7-deleted-state");
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "p1.jpg"), "deleted-1");
            File.WriteAllText(Path.Combine(folder, "p2.jpg"), "deleted-2");
            File.WriteAllText(Path.Combine(folder, "p3.jpg"), "deleted-3");

            var server = new ResumeSimulated { AlbumId = "alb-del", Generation = 1L, TallyStatusesOnFinish = true };
            var store = new StateStore(sdir);
            using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
            var dest = await client.Connect("https://deleted.home.test/");
            var lib = Library.Scan(folder, takeout: false);
            var sel = new Selection(lib, dest);
            var ivy = dest.Info.Members[0];
            foreach (var p in lib.Photos) sel.Assign(p, [ivy]);

            string key = lib.LibraryId("w7-key");
            string p1Id = Library.Digest(key + "\np1.jpg");
            string p2Id = Library.Digest(key + "\np2.jpg");
            string p3Id = Library.Digest(key + "\np3.jpg");
            server.FileStatusOverrides[p2Id] = "deleted";
            server.FileStatusOverrides[p3Id] = "removed";

            // Fresh SendWithState with "ready" + "deleted" + "removed".
            var outcome = await client.SendWithState(sel, "w7-key", store, null, default);
            Check(outcome.Summary == new Summary(1, 2, 0, 0),
                $"expected 1 added and 2 alreadyInAlbum (deleted + removed), got {outcome.Summary}");
            var saved = store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!;
            Check(saved.Receipts[p1Id].Outcome == "confirmed"
                && saved.Receipts[p2Id].Outcome == "confirmed"
                && saved.Receipts[p3Id].Outcome == "confirmed",
                "deleted status recorded as confirmed receipt matching removed/duplicate");

            // Direct Send() also accepts "deleted" in PollBatch.
            var directServer = new ResumeSimulated { TallyStatusesOnFinish = true };
            directServer.FileStatusOverrides[p2Id] = "deleted";
            using var directClient = new AlbumClient(directServer, retryDelay: TimeSpan.FromMilliseconds(5));
            var directDest = await directClient.Connect("https://deleted-direct.home.test/");
            var directSel = new Selection(lib, directDest);
            foreach (var p in lib.Photos) directSel.Assign(p, [directDest.Info.Members[0]]);
            var directSummary = await directClient.Send(directSel, "w7-key", null, default);
            Check(directSummary == new Summary(2, 1, 0, 0), $"direct Send with deleted file expected Summary(2,1,0,0), got {directSummary}");

            // Interrupted batch resume where photo 1 settled to "deleted" before reopen.
            var resumeFolder = Path.Combine(parentRoot, "w7-deleted-resume");
            var resumeSdir = Path.Combine(parentRoot, "w7-deleted-resume-state");
            Directory.CreateDirectory(resumeFolder);
            File.WriteAllText(Path.Combine(resumeFolder, "r1.jpg"), "res-1");
            File.WriteAllText(Path.Combine(resumeFolder, "r2.jpg"), "res-2");
            var resumeServer = new ResumeSimulated { AlbumId = "alb-del-res", Generation = 2L, TallyStatusesOnFinish = true };
            var resumeStore = new StateStore(resumeSdir);
            var resumeLib = Library.Scan(resumeFolder, takeout: false);
            string rKey = resumeLib.LibraryId("w7-res-key");
            string r1Id = Library.Digest(rKey + "\nr1.jpg");
            string r2Id = Library.Digest(rKey + "\nr2.jpg");
            resumeServer.FileStatusOverrides[r1Id] = "deleted";

            using (var c1 = new AlbumClient(resumeServer, retryDelay: TimeSpan.FromMilliseconds(5)))
            {
                var d1 = await c1.Connect("https://deleted-resume.home.test/");
                var s1 = new Selection(resumeLib, d1);
                foreach (var p in resumeLib.Photos) s1.Assign(p, [d1.Info.Members[0]]);
                using var cts = new CancellationTokenSource();
                resumeServer.AfterUploads = 1;
                resumeServer.OnHitUpload = cts.Cancel;
                try { await c1.SendWithState(s1, "w7-res-key", resumeStore, null, cts.Token); throw new Exception("interrupt missed"); }
                catch (OperationCanceledException) { }
                resumeServer.OnHitUpload = null;
                resumeServer.AfterUploads = 0;
            }

            using (var c2 = new AlbumClient(resumeServer, retryDelay: TimeSpan.FromMilliseconds(5)))
            {
                var d2 = await c2.Connect("https://deleted-resume.home.test/");
                var s2 = new Selection(Library.Scan(resumeFolder, takeout: false), d2);
                s2.RestoreFrom(resumeStore.Load(d2.Address, d2.Info.AlbumId, d2.Info.Generation)!);
                var resumedOutcome = await c2.SendWithState(s2, "w7-res-key", resumeStore, null, default);
                Check(resumedOutcome.Summary == new Summary(1, 1, 0, 0) && resumeServer.BatchesCreated == 1 && resumeServer.TotalUploads == 2,
                    $"resume with already-received deleted file failed: summary={resumedOutcome.Summary}, batches={resumeServer.BatchesCreated}, uploads={resumeServer.TotalUploads}");
                var afterResume = resumeStore.Load(d2.Address, d2.Info.AlbumId, d2.Info.Generation)!;
                Check(afterResume.Pending == null && afterResume.Receipts[r1Id].Outcome == "confirmed" && afterResume.Receipts[r2Id].Outcome == "confirmed",
                    "resumed batch with deleted file cleared pending and confirmed receipts");
            }

            // Unknown file status is still rejected by PollBatch.
            var unknownServer = new ResumeSimulated();
            unknownServer.FileStatusOverrides[p1Id] = "bogus-status";
            using var unknownClient = new AlbumClient(unknownServer, retryDelay: TimeSpan.FromMilliseconds(5));
            var unknownDest = await unknownClient.Connect("https://unknown-status.home.test/");
            var unknownSel = new Selection(lib, unknownDest);
            unknownSel.Assign(lib.Photos.Single(p => p.Relative == "p1.jpg"), [unknownDest.Info.Members[0]]);
            await Refused(() => unknownClient.Send(unknownSel, "w7-key", null, default), "PollBatch must reject unknown file status");
        }
    }

}
