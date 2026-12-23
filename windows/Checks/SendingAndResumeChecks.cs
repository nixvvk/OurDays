using OurDays.Import;
using static CheckHelpers;

// Sending and resuming: persistent per-album state, resilience retries, and background queue recovery.
static class SendingAndResumeChecks
{
    internal static async Task CheckPersistentResume(string parentRoot)
    {
        var stateDir = Path.Combine(parentRoot, "state-store");
        var store = new StateStore(stateDir);
        var albumA = new Uri("https://album-a.test/");
        var albumB = new Uri("https://album-b.test/");
        Check(store.PathFor(albumA) != store.PathFor(albumB), "separate state files per album");
        Check(store.Load(albumA) == null && store.LoadLatestPending() == null, "empty store");

        var seedState = new SavedAlbumState(
            SavedAlbumState.CurrentVersion, albumA.AbsoluteUri, "windows-folder", parentRoot, TimeZoneInfo.Utc.Id,
            [new SavedRule("Sky", "ivy", false)], [new SavedChoice("p1.jpg", ["ivy"], null)], [],
            null, new Dictionary<string, SavedReceipt> { ["old-id"] = new("2026-01-01T00:00:00.000000Z", "confirmed") });
        store.Save(seedState);
        Check(!Directory.EnumerateFiles(stateDir, "*.tmp").Any(), "atomic write leaves no temp files");
        var loaded = store.Load(albumA);
        Check(loaded != null && loaded.Receipts["old-id"].Outcome == "confirmed", "state round-trip");

        File.WriteAllText(store.PathFor(albumB), "{bad json");
        await Refused(() => { store.Load(albumB); return Task.CompletedTask; }, "corrupt state refused");
        File.Delete(store.PathFor(albumB));

        async Task<(string Folder, string StoreDir, ResumeSimulated Server, string[] Ids)> StartInterrupted(
            string name, bool takeout = false)
        {
            var folder = Path.Combine(parentRoot, "p1-" + name);
            var sdir = Path.Combine(parentRoot, "p1-state-" + name);
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "p1.jpg"), "img-1");
            File.WriteAllText(Path.Combine(folder, "p2.jpg"), "img-2");
            File.WriteAllText(Path.Combine(folder, "p3.jpg"), "img-3");
            if (takeout)
            {
                File.WriteAllText(Path.Combine(folder, "p1.jpg.json"), """{"people":[{"name":"Sky"},{"name":"Oak"}]}""");
                File.WriteAllText(Path.Combine(folder, "p2.jpg.json"), """{"people":[{"name":"Sky"}]}""");
                File.WriteAllText(Path.Combine(folder, "p3.jpg.json"), """{"people":[{"name":"Sky"}]}""");
            }
            var server = new ResumeSimulated();
            var st = new StateStore(sdir);
            using var firstClient = new AlbumClient(server);
            var dest = await firstClient.Connect("https://resume.test");
            var lib = Library.Scan(folder, takeout);
            var sel = new Selection(lib, dest);
            var ivy = dest.Info.Members[0];
            if (takeout) { sel.Rules["Sky"].Include = ivy; sel.ApplyRules(); }
            else foreach (var p in lib.Photos) sel.Assign(p, [ivy]);
            // Seed an earlier receipt so we verify history survives every resume case.
            var initial = sel.ExportState() with
            {
                Receipts = new Dictionary<string, SavedReceipt> { ["earlier-photo"] = new("2025-01-01T00:00:00.000000Z", "confirmed") }
            };
            st.Save(initial);

            using var cts = new CancellationTokenSource();
            server.AfterUploads = 1;
            server.OnHitUpload = cts.Cancel;
            try { await firstClient.SendWithState(sel, "win-key", st, null, cts.Token); throw new Exception("interrupt missed"); }
            catch (OperationCanceledException) { }

            var saved = st.Load(dest.Address);
            Check(saved?.Pending != null && saved.Pending.Items.Length == 3,
                name + ": pending batch persisted after interrupt");
            server.OnHitUpload = null;
            return (folder, sdir, server, saved!.Pending!.Items.Select(i => i.Id).ToArray());
        }

        // 1. Nothing changed: new AlbumClient reuses exact same batch & upload IDs without resending p1.
        // Also verify StateStore is written only at batch start and batch end (not after every photo).
        {
            var (folder, sdir, server, ids) = await StartInterrupted("unchanged");
            int writes = 0;
            var st = new StateStore(sdir, protectFile: _ => writes++);
            Check(st.LoadLatestPending()?.Pending != null, "unchanged: LoadLatestPending finds batch");
            using var reopened = new AlbumClient(server);
            var dest = await reopened.Connect("https://resume.test");
            var sel = new Selection(Library.Scan(folder, false), dest);
            sel.RestoreFrom(st.Load(dest.Address)!);
            var outcome = await reopened.SendWithState(sel, "win-key", st, null, default);
            Check(outcome.Summary == new Summary(3, 0, 0, 0) && !outcome.Resume.HasChanges, "unchanged summary");
            Check(server.BatchesCreated == 1 && server.TotalUploads == 3, "unchanged reuses batch and skips received file");
            Check(server.FinishedIds.SetEquals(ids), "unchanged finished exact IDs");
            Check(!OperatingSystem.IsWindows() || writes <= 2, "resumed batch writes state only on batch end");
            var after = st.Load(dest.Address)!;
            Check(after.Pending == null && after.Receipts.ContainsKey("earlier-photo") && after.Receipts.Count == 4,
                "unchanged cleared pending and kept history");
        }

        // 2. Edited file: p2 modified on disk -> left out of old batch, sent in next batch.
        {
            var (folder, sdir, server, ids) = await StartInterrupted("edited");
            File.WriteAllText(Path.Combine(folder, "p2.jpg"), "img-2-edited-version");
            File.SetLastWriteTimeUtc(Path.Combine(folder, "p2.jpg"), DateTime.UtcNow.AddSeconds(5));
            var st = new StateStore(sdir);
            using var reopened = new AlbumClient(server);
            var dest = await reopened.Connect("https://resume.test");
            var sel = new Selection(Library.Scan(folder, false), dest);
            sel.RestoreFrom(st.Load(dest.Address)!);
            var outcome = await reopened.SendWithState(sel, "win-key", st, null, default);
            Check(outcome.Resume.DroppedEdited == 1 && outcome.Resume.Kept == 2, "edited report");
            Check(outcome.Summary == new Summary(3, 0, 0, 0) && server.BatchesCreated == 2, "edited goes into next batch");
            Check(!server.FirstBatchFinishedIds.Contains(ids[1]), "edited omitted from old batch finish");
        }

        // 3. Deleted file: p2 removed from disk -> left out of old batch, p1 and p3 finish.
        {
            var (folder, sdir, server, ids) = await StartInterrupted("deleted");
            File.Delete(Path.Combine(folder, "p2.jpg"));
            var st = new StateStore(sdir);
            using var reopened = new AlbumClient(server);
            var dest = await reopened.Connect("https://resume.test");
            var sel = new Selection(Library.Scan(folder, false), dest);
            sel.RestoreFrom(st.Load(dest.Address)!);
            var outcome = await reopened.SendWithState(sel, "win-key", st, null, default);
            Check(outcome.Resume.DroppedDeleted == 1 && outcome.Resume.Kept == 2, "deleted report");
            Check(outcome.Summary == new Summary(2, 0, 0, 0) && server.BatchesCreated == 1, "deleted finishes remaining");
            Check(!server.FinishedIds.Contains(ids[1]), "deleted omitted from finish");
        }

        // 4. Person removed from choices: p2 unselected -> left out of old batch, p1 and p3 finish.
        {
            var (folder, sdir, server, ids) = await StartInterrupted("removed-choice");
            var st = new StateStore(sdir);
            using var reopened = new AlbumClient(server);
            var dest = await reopened.Connect("https://resume.test");
            var lib = Library.Scan(folder, false);
            var sel = new Selection(lib, dest);
            sel.RestoreFrom(st.Load(dest.Address)!);
            sel.Remove(lib.Photos.Single(p => p.Relative == "p2.jpg"));
            var outcome = await reopened.SendWithState(sel, "win-key", st, null, default);
            Check(outcome.Resume.DroppedChanged == 1 && outcome.Resume.Kept == 2, "choice removed report");
            Check(outcome.Summary == new Summary(2, 0, 0, 0) && !server.FinishedIds.Contains(ids[1]), "unselected omitted");
        }

        // 5. Person now kept out (already received in unfinished batch!): old batch left unfinished, safe photos sent in new batch.
        {
            var (folder, sdir, server, ids) = await StartInterrupted("blocked", takeout: true);
            var st = new StateStore(sdir);
            using var reopened = new AlbumClient(server);
            var dest = await reopened.Connect("https://resume.test");
            var lib = Library.Scan(folder, true);
            var sel = new Selection(lib, dest);
            sel.RestoreFrom(st.Load(dest.Address)!);
            sel.Rules["Oak"].KeepOut = true;
            sel.ApplyRules();
            var outcome = await reopened.SendWithState(sel, "win-key", st, null, default);
            Check(outcome.Resume.DroppedBlocked == 1 && outcome.Resume.BlockedAlreadyReceived == 1, "blocked already received");
            Check(outcome.Resume.Note().Contains("Keep out") && outcome.Resume.Note().Contains("not finished"), "blocked note");
            Check(!server.FinishedBatches.Contains(1.ToString("x32")), "old batch left unfinished when it holds a now-blocked file");
            Check(server.BatchesCreated == 2 && !server.FinishedIds.Contains(ids[0]) && outcome.Summary == new Summary(2, 0, 0, 0),
                "safe photos sent in new batch while blocked photo is never finished");
        }

        // 5b. Similar photo already received in old batch, person corrected before resuming:
        // old batch stays unfinished so the server never marks the old copy known; new batch sends both with corrected members.
        {
            var folder = Path.Combine(parentRoot, "p1-similar-changed");
            var sdir = Path.Combine(parentRoot, "p1-state-similar-changed");
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "p1.jpg"), "img-1");
            File.WriteAllText(Path.Combine(folder, "p2.jpg"), "img-2");
            var server = new ResumeSimulated();
            var st = new StateStore(sdir);
            using var firstClient = new AlbumClient(server);
            var dest = await firstClient.Connect("https://resume.test");
            var lib = Library.Scan(folder, false);
            var sel = new Selection(lib, dest);
            var ivy = dest.Info.Members[0];
            var kit = dest.Info.Members[1];
            foreach (var p in lib.Photos) sel.Assign(p, [ivy]);
            st.Save(sel.ExportState());

            // Interrupt after BOTH photos are received, with p2 in status "similar".
            string p2Id = Library.Digest(lib.LibraryId("win-key") + "\np2.jpg");
            server.FileStatusOverrides[p2Id] = "similar";
            using var cts = new CancellationTokenSource();
            server.AfterUploads = 2;
            server.OnHitUpload = cts.Cancel;
            try { await firstClient.SendWithState(sel, "win-key", st, null, cts.Token); throw new Exception("interrupt missed"); }
            catch (OperationCanceledException) { }
            server.OnHitUpload = null;

            // Reopen, correct p2's person to kit, and resume.
            using var reopened = new AlbumClient(server);
            var dest2 = await reopened.Connect("https://resume.test");
            var lib2 = Library.Scan(folder, false);
            var sel2 = new Selection(lib2, dest2);
            sel2.RestoreFrom(st.Load(dest2.Address)!);
            sel2.Assign(lib2.Photos.Single(p => p.Relative == "p2.jpg"), [kit]);
            var outcome = await reopened.SendWithState(sel2, "win-key", st, null, default);

            Check(!server.FinishedBatches.Contains(1.ToString("x32")), "old batch with changed similar file left unfinished");
            Check(server.BatchesCreated == 2 && outcome.Summary == new Summary(2, 0, 0, 0), "both photos finished in new batch");
            Check(server.FinishedMembers.TryGetValue(p2Id, out var members) && members.SequenceEqual(["kit"]),
                "corrected person arrived for similar photo instead of being skipped as known");
        }

        // 7. New photo added to the same folder follows saved rules while earlier manual choices stay intact.
        {
            var folder = Path.Combine(parentRoot, "p1-new-photo");
            var sdir = Path.Combine(parentRoot, "p1-state-new-photo");
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "a.jpg"), "img-a");
            File.WriteAllText(Path.Combine(folder, "a.jpg.json"), """{"people":[{"name":"Sky"}]}""");
            File.WriteAllText(Path.Combine(folder, "b.jpg"), "img-b");
            File.WriteAllText(Path.Combine(folder, "b.jpg.json"), """{"people":[{"name":"Sky"}]}""");
            var server = new ResumeSimulated();
            using var client = new AlbumClient(server);
            var dest = await client.Connect("https://resume.test");
            var lib1 = Library.Scan(folder, true);
            var sel1 = new Selection(lib1, dest);
            sel1.Rules["Sky"].Include = dest.Info.Members[0];
            sel1.ApplyRules();
            sel1.Remove(lib1.Photos.Single(p => p.Relative == "a.jpg")); // user manually excluded a.jpg
            var st = new StateStore(sdir);
            st.Save(sel1.ExportState());

            // Later, a new photo c.jpg matching the saved rule is added to the same folder.
            File.WriteAllText(Path.Combine(folder, "c.jpg"), "img-c");
            File.WriteAllText(Path.Combine(folder, "c.jpg.json"), """{"people":[{"name":"Sky"}]}""");
            var lib2 = Library.Scan(folder, true);
            var sel2 = new Selection(lib2, dest);
            sel2.RestoreFrom(st.Load(dest.Address)!);
            Check(sel2.Get(lib2.Photos.Single(p => p.Relative == "a.jpg")) == null, "manual unselect preserved for old photo");
            Check(sel2.Get(lib2.Photos.Single(p => p.Relative == "b.jpg")) != null, "saved selection preserved for old photo");
            Check(sel2.Get(lib2.Photos.Single(p => p.Relative == "c.jpg")) != null, "newly added photo selected by saved rules");
        }

        // 6. All waiting photos gone: old batch not finished, pending cleared, earlier receipts preserved.
        {
            var (folder, sdir, server, _) = await StartInterrupted("all-gone");
            File.Delete(Path.Combine(folder, "p1.jpg"));
            File.Delete(Path.Combine(folder, "p2.jpg"));
            File.Delete(Path.Combine(folder, "p3.jpg"));
            var st = new StateStore(sdir);
            using var reopened = new AlbumClient(server);
            var dest = await reopened.Connect("https://resume.test");
            var sel = new Selection(Library.Scan(folder, false), dest);
            sel.RestoreFrom(st.Load(dest.Address)!);
            var outcome = await reopened.SendWithState(sel, "win-key", st, null, default);
            Check(outcome.Resume.DroppedDeleted == 3 && outcome.Resume.Kept == 0, "all gone report");
            Check(server.FinishCalls == 0 && outcome.Summary == new Summary(0, 0, 0, 0), "no finish on empty batch");
            var after = st.Load(dest.Address)!;
            Check(after.Pending == null && after.Receipts.ContainsKey("earlier-photo"), "history kept when all gone");
        }
    }


    internal static async Task CheckResilience(string parentRoot)
    {
        // 1a. A file that exceeds the album's size limit before sending is skipped as TooLarge without uploading it.
        {
            var folder = Path.Combine(parentRoot, "p2-too-large");
            var sdir = Path.Combine(parentRoot, "p2-state-too-large");
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "a.jpg"), "good-1");
            string bigPath = Path.Combine(folder, "b.jpg");
            File.WriteAllText(bigPath, "small-at-scan");
            File.WriteAllText(Path.Combine(folder, "c.jpg"), "good-2");
            var server = new ResumeSimulated();
            using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5), maxRetries: 2);
            var dest = await client.Connect("https://resilient.test");
            var lib = Library.Scan(folder, false);
            var sel = new Selection(lib, dest);
            foreach (var p in lib.Photos) sel.Assign(p, [dest.Info.Members[0]]);
            // File grows past the album's 5000-byte limit before sending.
            File.WriteAllText(bigPath, new string('x', 5001));
            var outcome = await client.SendWithState(sel, "win-key", new StateStore(sdir), null, default);
            Check(outcome.Summary == new Summary(2, 0, 0, 0) && server.TotalUploads == 2, "oversized file skipped before sending");
            Check(outcome.Skipped.Length == 1 && outcome.Skipped[0].Reason == SkipReason.TooLarge, "too-large skip reason");
            Check(SkippedReport.Format(outcome.Skipped, false).Contains("too large") &&
                  SkippedReport.Format(outcome.Skipped, true).Contains("завеликий"), "bilingual too-large report");
        }

        // 1b. HTTP 400 "Upload interrupted" resends once and succeeds.
        {
            var folder = Path.Combine(parentRoot, "p2-interrupted");
            var sdir = Path.Combine(parentRoot, "p2-state-interrupted");
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "a.jpg"), "good-1");
            File.WriteAllText(Path.Combine(folder, "b.jpg"), "good-2");
            var server = new ResumeSimulated { InterruptedUploads = 1 };
            using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5), maxRetries: 2);
            var dest = await client.Connect("https://resilient.test");
            var lib = Library.Scan(folder, false);
            var sel = new Selection(lib, dest);
            foreach (var p in lib.Photos) sel.Assign(p, [dest.Info.Members[0]]);
            var outcome = await client.SendWithState(sel, "win-key", new StateStore(sdir), null, default);
            Check(outcome.Summary == new Summary(2, 0, 0, 0) && outcome.Skipped.Length == 0 && server.InterruptedUploads == 0,
                "Upload interrupted 400 resent once and succeeded");
        }

        // 1c. Any other HTTP 400 (such as low disk space) stops the import with the album's own message and keeps the checkpoint.
        {
            var folder = Path.Combine(parentRoot, "p2-low-space");
            var sdir = Path.Combine(parentRoot, "p2-state-low-space");
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "a.jpg"), "good-1");
            File.WriteAllText(Path.Combine(folder, "b.jpg"), "triggers-400");
            File.WriteAllText(Path.Combine(folder, "c.jpg"), "good-2");
            var server = new ResumeSimulated
            {
                RejectBody = "triggers-400",
                RejectError = "The server is running low on free space"
            };
            var st = new StateStore(sdir);
            using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5), maxRetries: 2);
            var dest = await client.Connect("https://resilient.test");
            var lib = Library.Scan(folder, false);
            var sel = new Selection(lib, dest);
            foreach (var p in lib.Photos) sel.Assign(p, [dest.Info.Members[0]]);
            try
            {
                await client.SendWithState(sel, "win-key", st, null, default);
                throw new Exception("400 low on free space did not stop import");
            }
            catch (ImportProblem p) when (p.Message == "The server is running low on free space") { }
            Check(server.FinishCalls == 0, "low-space 400 did not finish the batch");
            Check(st.Load(dest.Address)?.Pending != null, "low-space 400 kept checkpoint for Resume");
        }

        // 2. File in use (locked on Windows with FileShare.None; on Unix verify deleted/vanished mid-upload) does not stop batch.
        {
            var folder = Path.Combine(parentRoot, "p2-locked");
            var sdir = Path.Combine(parentRoot, "p2-state-locked");
            Directory.CreateDirectory(folder);
            string p1 = Path.Combine(folder, "a.jpg");
            string p2 = Path.Combine(folder, "b.jpg");
            File.WriteAllText(p1, "good-1");
            File.WriteAllText(p2, "good-2");
            var server = new ResumeSimulated();
            using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5), maxRetries: 2);
            var dest = await client.Connect("https://resilient.test");
            var lib = Library.Scan(folder, false);
            var sel = new Selection(lib, dest);
            foreach (var p in lib.Photos) sel.Assign(p, [dest.Info.Members[0]]);
            if (OperatingSystem.IsWindows())
            {
                using var locker = new FileStream(p1, FileMode.Open, FileAccess.ReadWrite, FileShare.None);
                var outcome = await client.SendWithState(sel, "win-key", new StateStore(sdir), null, default);
                Check(outcome.Summary == new Summary(1, 0, 0, 0), "locked file skipped while other succeeds");
                Check(outcome.Skipped.Length == 1 && outcome.Skipped[0].Reason == SkipReason.FileInUse, "file-in-use reason");
                Check(SkippedReport.Format(outcome.Skipped, false).Contains("file in use") &&
                      SkippedReport.Format(outcome.Skipped, true).Contains("зайнятий"), "bilingual file-in-use report");
            }
            else
            {
                File.Delete(p1);
                var outcome = await client.SendWithState(sel, "win-key", new StateStore(sdir), null, default);
                Check(outcome.Summary == new Summary(1, 0, 0, 0) && outcome.Skipped.Length == 1 &&
                      outcome.Skipped[0].Reason == SkipReason.Missing, "vanished file skipped");
            }
        }

        // 3. Missing root folder stops cleanly with clear next-step guidance.
        {
            var folder = Path.Combine(parentRoot, "p2-missing-root");
            var sdir = Path.Combine(parentRoot, "p2-state-missing-root");
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "a.jpg"), "good-1");
            var server = new ResumeSimulated();
            using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5), maxRetries: 1);
            var dest = await client.Connect("https://resilient.test");
            var lib = Library.Scan(folder, false);
            var sel = new Selection(lib, dest);
            sel.Assign(lib.Photos[0], [dest.Info.Members[0]]);
            Directory.Delete(folder, true);
            try
            {
                await client.SendWithState(sel, "win-key", new StateStore(sdir), null, default);
                throw new Exception("missing root folder did not stop");
            }
            catch (ImportProblem p) when (p.Message.Contains("no longer available")) { }
        }

        // 4. Lost connection / album restart (transient HttpRequestException + HTTP 503) retries automatically and finishes cleanly.
        {
            var folder = Path.Combine(parentRoot, "p2-transient");
            var sdir = Path.Combine(parentRoot, "p2-state-transient");
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "a.jpg"), "good-1");
            File.WriteAllText(Path.Combine(folder, "b.jpg"), "good-2");
            var server = new ResumeSimulated { TransientDisconnects = 1, Transient503s = 1 };
            using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5), maxRetries: 3);
            var dest = await client.Connect("https://resilient.test");
            var lib = Library.Scan(folder, false);
            var sel = new Selection(lib, dest);
            foreach (var p in lib.Photos) sel.Assign(p, [dest.Info.Members[0]]);
            var outcome = await client.SendWithState(sel, "win-key", new StateStore(sdir), null, default);
            Check(outcome.Summary == new Summary(2, 0, 0, 0) && outcome.Skipped.Length == 0, "transient failures recovered");
            Check(server.TransientDisconnects == 0 && server.Transient503s == 0, "both transient faults exercised");
        }
    }


    internal static async Task CheckBackgroundQueueAndRecovery(string parentRoot)
    {
        var pollFast = TimeSpan.FromMilliseconds(5);

        // 1. Multi-batch background queue (5 photos across 3 batches, MaxBatch=2) with 5-stage processingProgress & diverse receipts.
        {
            var folder = Path.Combine(parentRoot, "w8-bg-multi");
            var sdir = Path.Combine(parentRoot, "w8-bg-multi-state");
            Directory.CreateDirectory(folder);
            for (int i = 1; i <= 5; i++)
                File.WriteAllText(Path.Combine(folder, $"p{i}.jpg"), $"bg-multi-{i}");

            var server = new BackgroundQueueSimulated
            {
                BackgroundImport = true,
                ProcessingProgress = true,
                MaxBatch = 2
            };
            var store = new StateStore(sdir);
            using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
            var dest = await client.Connect("https://bg-multi.home.test/");
            Check(dest.Info.BackgroundImport && dest.Info.ProcessingProgress, "Connect parses backgroundImport and processingProgress");

            var lib = Library.Scan(folder, takeout: false);
            var sel = new Selection(lib, dest);
            var ivy = dest.Info.Members[0];
            foreach (var p in lib.Photos) sel.Assign(p, [ivy]);

            string key = lib.LibraryId("w8-key");
            string id1 = Library.Digest(key + "\np1.jpg");
            string id2 = Library.Digest(key + "\np2.jpg");
            string id3 = Library.Digest(key + "\np3.jpg");
            string id4 = Library.Digest(key + "\np4.jpg");
            string id5 = Library.Digest(key + "\np5.jpg");
            server.SettledFileStatuses[id1] = "published";
            server.SettledFileStatuses[id2] = "published";
            server.SettledFileStatuses[id3] = "deleted";
            server.SettledFileStatuses[id4] = "document";
            server.SettledFileStatuses[id5] = "error";

            var snapshots = new List<BackgroundRunProgress>();
            var outcome = await client.SendWithState(sel, "w8-key", store, null, default,
                runProgress: new SynchronousProgress<BackgroundRunProgress>(snapshots.Add),
                pollInterval: pollFast);

            Check(server.FinishCalls == 0 && server.QueueCalls == 3 && server.BatchesCreated == 3,
                $"expected 3 /queue calls and 0 /finish calls, got queue={server.QueueCalls}, finish={server.FinishCalls}");
            Check(server.RunTokensSeen.Count == 1 && System.Text.RegularExpressions.Regex.IsMatch(server.RunTokensSeen.Single(), @"\A[a-f0-9]{32}\z"),
                "single 32-lowercase-hex run token shared across all 3 batches");
            Check(server.SealCountsSeen.SequenceEqual([5]), $"expected seal=5 sent once, got [{string.Join(",", server.SealCountsSeen)}]");
            Check(outcome.Summary == new Summary(2, 1, 1, 1), $"expected Summary(2,1,1,1), got {outcome.Summary}");
            Check(snapshots.Any(s => s.HandedOff && !s.TrackingProcessing && s.Checked < s.Total), "observed intake check progress snapshot");
            Check(snapshots.Any(s => s.HandedOff && s.TrackingProcessing && s.Stages.Count == 5 && s.SecondsRemaining == 42),
                "observed 5-stage processing progress snapshot with ETA");
            var lastSnap = snapshots.Last();
            Check(lastSnap.TrackingProcessing && lastSnap.Stages.All(s => s.Done == s.Total && !s.Active && !s.Failed),
                "all 5 stages completed on final snapshot");
            Check(lastSnap.Stages.Select(s => s.Label(false)).SequenceEqual(
                ["Documents and screenshots", "Privacy", "Face recognition", "Similar photos", "Event covers"]),
                "English 5-stage labels");
            Check(lastSnap.Stages.Select(s => s.Label(true)).SequenceEqual(
                ["Документи й знімки екрана", "Приватність", "Розпізнавання облич", "Схожі фото", "Обкладинки подій"]),
                "Ukrainian 5-stage labels");

            var saved = store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!;
            Check(saved.Pending == null && saved.Delivery == null && !saved.HasUnfinishedWork, "Delivery and Pending cleared after completion");
            Check(saved.Receipts[id1].Outcome == "confirmed"
                && saved.Receipts[id2].Outcome == "confirmed"
                && saved.Receipts[id3].Outcome == "confirmed"
                && saved.Receipts[id4].Outcome == "waiting"
                && saved.Receipts[id5].Outcome == "failed",
                "per-photo receipts collected accurately after background completion");
        }

        // 2. Crash / lost reply right after server accepted POST /queue (recoverHandoff via {"run", "batch"}).
        {
            var folder = Path.Combine(parentRoot, "w8-lost-handoff");
            var sdir = Path.Combine(parentRoot, "w8-lost-handoff-state");
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "a.jpg"), "handoff-a");
            File.WriteAllText(Path.Combine(folder, "b.jpg"), "handoff-b");

            var server = new BackgroundQueueSimulated
            {
                BackgroundImport = true,
                ProcessingProgress = true,
                DropFirstQueueReplyAfterAccept = true
            };
            var store = new StateStore(sdir);
            using (var c1 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
            {
                var d1 = await c1.Connect("https://lost-handoff.home.test/");
                var l1 = Library.Scan(folder, takeout: false);
                var s1 = new Selection(l1, d1);
                foreach (var p in l1.Photos) s1.Assign(p, [d1.Info.Members[0]]);
                try
                {
                    await c1.SendWithState(s1, "w8-lh-key", store, null, default, pollInterval: pollFast);
                    throw new Exception("expected simulated lost /queue reply cancellation");
                }
                catch (OperationCanceledException) { }
            }

            var crashedState = store.Load(new Uri("https://lost-handoff.home.test/"), server.AlbumId, server.Generation)!;
            Check(crashedState.Pending != null && crashedState.Delivery is { Sealed: false, Sent.Length: 0 },
                "crashed checkpoint retains unsealed Delivery + Pending with acknowledged IDs");
            Check(server.TotalUploads == 2 && server.QueueCalls == 1 && server.BatchesCreated == 1,
                "first run uploaded 2 files and server accepted 1 queue call before lost reply");

            // Reopen and resume: recoverHandoff queries {"run", "batch"}, sees accepted=2, never re-uploads or re-queues!
            using (var c2 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
            {
                var d2 = await c2.Connect("https://lost-handoff.home.test/");
                var l2 = Library.Scan(folder, takeout: false);
                var s2 = new Selection(l2, d2);
                s2.RestoreFrom(store.Load(d2.Address, d2.Info.AlbumId, d2.Info.Generation)!);
                var resumed = await c2.SendWithState(s2, "w8-lh-key", store, null, default, pollInterval: pollFast);
                Check(resumed.Summary == new Summary(2, 0, 0, 0), $"expected Summary(2,0,0,0), got {resumed.Summary}");
                Check(server.BatchLookupCalls == 1 && server.TotalUploads == 2 && server.QueueCalls == 1 && server.BatchesCreated == 1,
                    $"recoverHandoff must not re-upload or create/queue another batch (lookups={server.BatchLookupCalls}, uploads={server.TotalUploads}, queue={server.QueueCalls}, batches={server.BatchesCreated})");
            }
            var finalState = store.Load(new Uri("https://lost-handoff.home.test/"), server.AlbumId, server.Generation)!;
            Check(!finalState.HasUnfinishedWork && finalState.Receipts.Count == 2, "lost handoff recovered and completed cleanly");
        }

        // 3. Crash between Batch 1 and Batch 2 + early close after seal followed via FollowDelivery without rescanning folder.
        {
            var folder = Path.Combine(parentRoot, "w8-two-batch-resume");
            var sdir = Path.Combine(parentRoot, "w8-two-batch-state");
            Directory.CreateDirectory(folder);
            for (int i = 1; i <= 4; i++)
                File.WriteAllText(Path.Combine(folder, $"m{i}.jpg"), $"two-batch-{i}");

            var server = new BackgroundQueueSimulated
            {
                BackgroundImport = true,
                ProcessingProgress = true,
                MaxBatch = 2
            };
            var store = new StateStore(sdir);

            // Interrupt right after Batch 1 is queued (before Batch 2 is created).
            using (var c1 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
            {
                using var cts1 = new CancellationTokenSource();
                server.OnAfterQueue = () => { if (server.QueueCalls == 1) cts1.Cancel(); };
                var d1 = await c1.Connect("https://two-batch.home.test/");
                var l1 = Library.Scan(folder, takeout: false);
                var s1 = new Selection(l1, d1);
                foreach (var p in l1.Photos) s1.Assign(p, [d1.Info.Members[0]]);
                try { await c1.SendWithState(s1, "w8-2b-key", store, null, cts1.Token, pollInterval: pollFast); throw new Exception("missed batch-1 stop"); }
                catch (OperationCanceledException) { }
                server.OnAfterQueue = null;
            }
            var midState = store.Load(new Uri("https://two-batch.home.test/"), server.AlbumId, server.Generation)!;
            Check(midState.Delivery is { Sealed: false, Sent.Length: 2, Batches.Length: 1 } && !midState.ProcessingOnAlbum,
                "mid-run state holds 1 queued batch in unsealed Delivery");

            // Resume, let Batch 2 upload & seal, then simulate user clicking "Finish in background" (early close after seal!).
            using (var c2 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
            {
                using var cts2 = new CancellationTokenSource();
                var d2 = await c2.Connect("https://two-batch.home.test/");
                var l2 = Library.Scan(folder, takeout: false);
                var s2 = new Selection(l2, d2);
                s2.RestoreFrom(store.Load(d2.Address, d2.Info.AlbumId, d2.Info.Generation)!);
                var stopAfterHandoff = new SynchronousProgress<BackgroundRunProgress>(bg =>
                {
                    if (bg.HandedOff) cts2.Cancel();
                });
                try { await c2.SendWithState(s2, "w8-2b-key", store, null, cts2.Token, runProgress: stopAfterHandoff, pollInterval: pollFast); throw new Exception("missed early-close stop"); }
                catch (OperationCanceledException) { }
            }
            var sealedState = store.Load(new Uri("https://two-batch.home.test/"), server.AlbumId, server.Generation)!;
            Check(sealedState.ProcessingOnAlbum && sealedState.Delivery is { Sealed: true, Sent.Length: 4, Batches.Length: 2 },
                "early close after seal leaves ProcessingOnAlbum=true with 4 sealed items");
            Check(server.TotalUploads == 4 && server.QueueCalls == 2 && server.RunTokensSeen.Count == 1,
                "Batch 1 was not re-uploaded and Batch 2 shared the same run token");

            // FollowDelivery completes tracking and receipt collection WITHOUT opening or scanning the photo folder!
            Directory.Delete(folder, recursive: true);
            using (var c3 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
            {
                var followed = await c3.FollowDelivery(new Uri("https://two-batch.home.test/"), store, pollInterval: pollFast);
                Check(followed.Summary == new Summary(4, 0, 0, 0), $"FollowDelivery expected Summary(4,0,0,0), got {followed.Summary}");
            }
            var doneState = store.Load(new Uri("https://two-batch.home.test/"), server.AlbumId, server.Generation)!;
            Check(!doneState.HasUnfinishedWork && doneState.Receipts.Count == 4, "FollowDelivery cleared Delivery and saved all 4 receipts");
        }

        // 4. Blocked batch / attention status reports actionable message (including failureCodes when provided).
        {
            var folder = Path.Combine(parentRoot, "w8-blocked");
            var sdir = Path.Combine(parentRoot, "w8-blocked-state");
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "x.jpg"), "blocked-x");

            var server = new BackgroundQueueSimulated
            {
                BackgroundImport = true,
                ProcessingProgress = false,
                SimulateAttentionBlocked = true,
                AttentionFailureCodes = ["storage_read_only"]
            };
            var store = new StateStore(sdir);
            using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
            var dest = await client.Connect("https://blocked.home.test/");
            var lib = Library.Scan(folder, takeout: false);
            var sel = new Selection(lib, dest);
            sel.Assign(lib.Photos[0], [dest.Info.Members[0]]);

            try
            {
                await client.SendWithState(sel, "w8-blk-key", store, null, default, pollInterval: pollFast);
                throw new Exception("expected attention error on blocked batch");
            }
            catch (ImportProblem problem)
            {
                Check(problem.Message.Contains("needs attention", StringComparison.Ordinal)
                    && problem.Message.Contains("storage_read_only", StringComparison.Ordinal),
                    $"unexpected blocked message: {problem.Message}");
            }
            Check(store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)?.ProcessingOnAlbum == true,
                "sealed Delivery preserved on attention so photos are not blindly re-uploaded");
        }

        // 5. Fallback to synchronous /finish when backgroundImport is false.
        {
            var folder = Path.Combine(parentRoot, "w8-fallback");
            var sdir = Path.Combine(parentRoot, "w8-fallback-state");
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "f1.jpg"), "fallback-1");
            File.WriteAllText(Path.Combine(folder, "f2.jpg"), "fallback-2");

            var server = new BackgroundQueueSimulated { BackgroundImport = false, ProcessingProgress = false };
            var store = new StateStore(sdir);
            using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
            var dest = await client.Connect("https://fallback.home.test/");
            Check(!dest.Info.BackgroundImport, "backgroundImport false");
            var lib = Library.Scan(folder, takeout: false);
            var sel = new Selection(lib, dest);
            foreach (var p in lib.Photos) sel.Assign(p, [dest.Info.Members[0]]);

            var outcome = await client.SendWithState(sel, "w8-fb-key", store, null, default, pollInterval: pollFast);
            Check(outcome.Summary == new Summary(2, 0, 0, 0) && server.FinishCalls == 1 && server.QueueCalls == 0,
                $"expected synchronous /finish fallback (finish={server.FinishCalls}, queue={server.QueueCalls})");
        }

        // 6. Blocker 1: a sealed earlier background run ("Finish in background") is followed and cleared, then the new selection is sent!
        {
            var folder = Path.Combine(parentRoot, "w8-sealed-then-new");
            var sdir = Path.Combine(parentRoot, "w8-sealed-then-new-state");
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "old1.jpg"), "old-1");
            File.WriteAllText(Path.Combine(folder, "old2.jpg"), "old-2");

            var server = new BackgroundQueueSimulated { BackgroundImport = true, ProcessingProgress = true };
            var store = new StateStore(sdir);

            // Run 1: upload and seal old1 + old2, then click "Finish in background" (cancel after handoff).
            using (var c1 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
            {
                var d1 = await c1.Connect("https://sealed-next.home.test/");
                var l1 = Library.Scan(folder, takeout: false);
                var s1 = new Selection(l1, d1);
                foreach (var p in l1.Photos) s1.Assign(p, [d1.Info.Members[0]]);
                using var cts1 = new CancellationTokenSource();
                var stopAfterSeal = new SynchronousProgress<BackgroundRunProgress>(bg => { if (bg.HandedOff) cts1.Cancel(); });
                try { await c1.SendWithState(s1, "w8-sn-key", store, null, cts1.Token, runProgress: stopAfterSeal, pollInterval: pollFast); throw new Exception("missed handoff stop"); }
                catch (OperationCanceledException) { }
            }
            Check(store.Load(new Uri("https://sealed-next.home.test/"), server.AlbumId, server.Generation)?.ProcessingOnAlbum == true,
                "Run 1 left a sealed Delivery on disk");

            // Run 2: user reopens later, adds new1.jpg + new2.jpg (andnew2 disappears during upload -> Skipped!), selects ONLY the new photos, and sends!
            File.WriteAllText(Path.Combine(folder, "new1.jpg"), "new-1");
            File.WriteAllText(Path.Combine(folder, "new2.jpg"), "new-2");
            using (var c2 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
            {
                var d2 = await c2.Connect("https://sealed-next.home.test/");
                var l2 = Library.Scan(folder, takeout: false);
                var s2 = new Selection(l2, d2);
                s2.Assign(l2.Photos.Single(p => p.Relative == "new1.jpg"), [d2.Info.Members[0]]);
                s2.Assign(l2.Photos.Single(p => p.Relative == "new2.jpg"), [d2.Info.Members[0]]);
                File.Delete(Path.Combine(folder, "new2.jpg")); // simulate missing file in new selection so Skipped list is verified too

                var outcome2 = await c2.SendWithState(s2, "w8-sn-key", store, null, default, pollInterval: pollFast);
                Check(outcome2.Summary == new Summary(1, 0, 0, 0),
                    $"new selection after sealed delivery must send new1.jpg and report Summary(1,0,0,0), got {outcome2.Summary}");
                Check(outcome2.Skipped is [{ Relative: "new2.jpg", Reason: SkipReason.Missing }],
                    $"expected new2.jpg in Skipped list, got {outcome2.Skipped.Length}");
            }
            var finalSaved = store.Load(new Uri("https://sealed-next.home.test/"), server.AlbumId, server.Generation)!;
            Check(!finalSaved.HasUnfinishedWork && finalSaved.Receipts.Count == 3 && server.TotalUploads == 3 && server.RunTokensSeen.Count == 2,
                $"expected both runs settled with 3 receipts and 2 run tokens (receipts={finalSaved.Receipts.Count}, uploads={server.TotalUploads}, runs={server.RunTokensSeen.Count})");
        }

        // 7. Item 3: processing failure after all photos are placed records receipts, clears Delivery, returns Warning, and never locks future sends.
        {
            var folder = Path.Combine(parentRoot, "w8-proc-warn");
            var sdir = Path.Combine(parentRoot, "w8-proc-warn-state");
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "p1.jpg"), "proc-1");

            var server = new BackgroundQueueSimulated
            {
                BackgroundImport = true,
                ProcessingProgress = true,
                SimulateProcessingAttention = true
            };
            var store = new StateStore(sdir);
            using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
            var dest = await client.Connect("https://proc-warn.home.test/");
            var lib1 = Library.Scan(folder, takeout: false);
            var sel1 = new Selection(lib1, dest);
            sel1.Assign(lib1.Photos[0], [dest.Info.Members[0]]);

            var outcome1 = await client.SendWithState(sel1, "w8-pw-key", store, null, default, pollInterval: pollFast);
            Check(outcome1.Summary == new Summary(1, 0, 0, 0) && !string.IsNullOrEmpty(outcome1.Warning),
                $"expected placed photo Summary(1,0,0,0) with processing warning, got summary={outcome1.Summary}, warning='{outcome1.Warning}'");
            var after1 = store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation)!;
            Check(!after1.HasUnfinishedWork && after1.Receipts.Count == 1,
                "processing failure after placement must clear Delivery and record receipts");

            // Subsequent send of a new photo succeeds cleanly without repeating old error.
            server.SimulateProcessingAttention = false;
            File.WriteAllText(Path.Combine(folder, "p2.jpg"), "proc-2");
            var lib2 = Library.Scan(folder, takeout: false);
            var sel2 = new Selection(lib2, dest);
            sel2.Assign(lib2.Photos.Single(p => p.Relative == "p2.jpg"), [dest.Info.Members[0]]);
            var outcome2 = await client.SendWithState(sel2, "w8-pw-key", store, null, default, pollInterval: pollFast);
            Check(outcome2.Summary == new Summary(1, 0, 0, 0) && outcome2.Warning == null,
                $"second send after processing warning must succeed cleanly, got {outcome2.Summary}, warning='{outcome2.Warning}'");
        }

        // 8. Item 6: crash between server seal and local Sealed=true treats "already sealed" as sealed on next send + new photo.
        {
            var folder = Path.Combine(parentRoot, "w8-crash-seal");
            var sdir = Path.Combine(parentRoot, "w8-crash-seal-state");
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "s1.jpg"), "seal-1");

            var server = new BackgroundQueueSimulated
            {
                BackgroundImport = true,
                ProcessingProgress = true,
                DropFirstSealReplyAfterServerSeal = true
            };
            var store = new StateStore(sdir);
            using (var c1 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5), maxRetries: 0))
            {
                var d1 = await c1.Connect("https://crash-seal.home.test/");
                var l1 = Library.Scan(folder, takeout: false);
                var s1 = new Selection(l1, d1);
                s1.Assign(l1.Photos[0], [d1.Info.Members[0]]);
                try { await c1.SendWithState(s1, "w8-cs-key", store, null, default, pollInterval: pollFast); throw new Exception("missed simulated seal crash"); }
                catch (ImportProblem) { }
            }
            var midState = store.Load(new Uri("https://crash-seal.home.test/"), server.AlbumId, server.Generation)!;
            Check(midState.Delivery is { Sealed: false, Sent.Length: 1 } && midState.Pending == null,
                "local state has unsealed Delivery after crash between server seal and local Sealed=true");

            // User adds s2.jpg and sends again: Run 1 is recognized as already sealed on server, finished, and s2.jpg is sent in Run 2!
            File.WriteAllText(Path.Combine(folder, "s2.jpg"), "seal-2");
            using (var c2 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
            {
                var d2 = await c2.Connect("https://crash-seal.home.test/");
                var l2 = Library.Scan(folder, takeout: false);
                var s2 = new Selection(l2, d2);
                foreach (var p in l2.Photos) s2.Assign(p, [d2.Info.Members[0]]);
                var outcome2 = await c2.SendWithState(s2, "w8-cs-key", store, null, default, pollInterval: pollFast);
                Check(outcome2.Summary == new Summary(1, 1, 0, 0) && server.RunTokensSeen.Count == 2,
                    $"expected 1 added (s2) + 1 already handled (s1) across 2 runs without Invalid request, got {outcome2.Summary}, runs={server.RunTokensSeen.Count}");
            }
        }

        // 9. Item 4: handoff crash recovery preserves files skipped before the crash instead of marking them handled.
        {
            var folder = Path.Combine(parentRoot, "w8-handoff-skipped");
            var sdir = Path.Combine(parentRoot, "w8-handoff-skipped-state");
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "good.jpg"), "good-bytes");
            File.WriteAllText(Path.Combine(folder, "vanished.jpg"), "vanished-bytes");

            var server = new BackgroundQueueSimulated
            {
                BackgroundImport = true,
                ProcessingProgress = false,
                DropFirstQueueReplyAfterAccept = true
            };
            var store = new StateStore(sdir);
            using (var c1 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5), maxRetries: 0))
            {
                var d1 = await c1.Connect("https://handoff-skip.home.test/");
                var l1 = Library.Scan(folder, takeout: false);
                var s1 = new Selection(l1, d1);
                foreach (var p in l1.Photos) s1.Assign(p, [d1.Info.Members[0]]);
                // Delete vanished.jpg right after scan so it is skipped BEFORE /queue crashes!
                File.Delete(Path.Combine(folder, "vanished.jpg"));
                using var cts1 = new CancellationTokenSource();
                server.OnAfterQueue = () => cts1.Cancel();
                try { await c1.SendWithState(s1, "w8-hs-key", store, null, default, pollInterval: pollFast); throw new Exception("missed dropped /queue"); }
                catch (OperationCanceledException) { }
            }
            server.OnAfterQueue = null;

            // Resume while vanished.jpg is still missing (or check that a restored file is uploaded / missing file is still reported in Skipped).
            // Keep vanished.jpg present during scan and delete again before upload so Skipped list reports it on resume!
            File.WriteAllText(Path.Combine(folder, "vanished.jpg"), "vanished-bytes");
            using (var c2 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
            {
                var d2 = await c2.Connect("https://handoff-skip.home.test/");
                var l2 = Library.Scan(folder, takeout: false);
                var s2 = new Selection(l2, d2);
                foreach (var p in l2.Photos) s2.Assign(p, [d2.Info.Members[0]]);
                File.Delete(Path.Combine(folder, "vanished.jpg"));
                var outcome2 = await c2.SendWithState(s2, "w8-hs-key", store, null, default, pollInterval: pollFast);
                Check(outcome2.Summary == new Summary(1, 0, 0, 0) && server.TotalUploads == 1,
                    $"expected good.jpg added once without re-upload, got {outcome2.Summary}, uploads={server.TotalUploads}");
                Check(outcome2.Skipped is [{ Relative: "vanished.jpg", Reason: SkipReason.Missing }],
                    $"skipped file before crash must not be marked handled and must appear in Skipped, got {outcome2.Skipped.Length}");
            }
        }
    }

}
