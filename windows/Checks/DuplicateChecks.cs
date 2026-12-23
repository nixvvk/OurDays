using System.IO.Compression;
using System.Security.Cryptography;
using System.Text;
using OurDays.Import;
using static CheckHelpers;

// Intra-export exact deduplication and cross-PC exact SHA re-send checks (G4).
static class DuplicateChecks
{
    internal static async Task CheckDuplicatesAndResendG4(string parentRoot)
    {
        static void AddZip(ZipArchive archive, string entryPath, string content, DateTimeOffset modified)
        {
            var entry = archive.CreateEntry(entryPath, CompressionLevel.Fastest);
            entry.LastWriteTime = modified;
            using var s = entry.Open();
            byte[] data = Encoding.UTF8.GetBytes(content);
            s.Write(data, 0, data.Length);
        }

        // 1. Intra-export deduplication: aggregate restrictions across copies before selection, report conflicts,
        //    and NEVER merge edited variants by filename when bytes differ.
        var dedupDir = Path.Combine(parentRoot, "w3-dedup");
        Directory.CreateDirectory(dedupDir);
        var t1 = new DateTimeOffset(2025, 5, 10, 12, 0, 0, TimeSpan.Zero);
        using (var z = ZipFile.Open(Path.Combine(dedupDir, "takeout-001.zip"), ZipArchiveMode.Create))
        {
            // Copy 1 in year folder has excluded person Pine; Copy 2 in Album has no labels -> merged & blocked!
            AddZip(z, "Takeout/Google Photos/Photos from 2025/blocked-dup.jpg", "EXACT-BLOCKED-BYTES", t1);
            AddZip(z, "Takeout/Google Photos/Photos from 2025/blocked-dup.jpg.json",
                """{"people":[{"name":"Sky"},{"name":"Pine"}],"photoTakenTime":{"timestamp":"1746878400"}}""", t1);
            AddZip(z, "Takeout/Google Photos/Album Trip/blocked-dup.jpg", "EXACT-BLOCKED-BYTES", t1);
            AddZip(z, "Takeout/Google Photos/Album Trip/blocked-dup.jpg.json",
                """{"people":[{"name":"Sky"}],"photoTakenTime":{"timestamp":"1746878400"}}""", t1);

            // Copy 1 trashed, Copy 2 in Album not trashed -> trashed wins + conflict recorded!
            AddZip(z, "Takeout/Google Photos/Photos from 2025/trash-dup.jpg", "EXACT-TRASH-BYTES", t1);
            AddZip(z, "Takeout/Google Photos/Photos from 2025/trash-dup.jpg.json",
                """{"people":[{"name":"Sky"}],"trashed":true,"photoTakenTime":{"timestamp":"1746878400"}}""", t1);
            AddZip(z, "Takeout/Google Photos/Album Trip/trash-dup.jpg", "EXACT-TRASH-BYTES", t1);

            // Edited variant has different bytes -> NEVER merged by name!
            AddZip(z, "Takeout/Google Photos/Photos from 2025/sunset.jpg", "ORIGINAL-SUNSET-BYTES", t1);
            AddZip(z, "Takeout/Google Photos/Photos from 2025/sunset.jpg.json",
                """{"people":[{"name":"Sky"}],"photoTakenTime":{"timestamp":"1746878400"}}""", t1);
            AddZip(z, "Takeout/Google Photos/Photos from 2025/sunset-edited.jpg", "EDITED-SUNSET-DIFFERENT-BYTES", t1);
        }

        var dedupLib = Library.Scan(dedupDir, takeout: true);
        Check(dedupLib.Photos.Count == 4, $"dedup expected 4 unique photos (2 merged + 2 unmerged edited), got {dedupLib.Photos.Count}");
        Check(dedupLib.DuplicateCount == 2, $"expected 2 duplicates collapsed, got {dedupLib.DuplicateCount}");
        Check(dedupLib.DuplicateConflicts != null && dedupLib.DuplicateConflicts.Length == 2, "expected 2 duplicate conflicts recorded");
        Check(dedupLib.Counts().Contains("Exact duplicates merged   2"), "Counts reports merged duplicates");
        Check(dedupLib.Counts().Contains("Duplicate metadata conflicts"), "Counts reports duplicate conflicts");
        CheckCounts(dedupLib);

        var dedupServer = new ExactUpdateSimulated();
        using var dedupClient = new AlbumClient(dedupServer, retryDelay: TimeSpan.FromMilliseconds(5));
        var dedupAlbum = await dedupClient.Connect("https://g4.home.test/");
        var dedupSel = new Selection(dedupLib, dedupAlbum);
        dedupSel.Rules["Sky"].Include = dedupAlbum.Info.Members.Single(m => m.Id == "sky");
        dedupSel.Rules["Pine"].KeepOut = true;
        dedupSel.ApplyRules();
        Check(dedupSel.Blocked == 2, $"expected 2 blocked (1 KeepOut + 1 trashed), got {dedupSel.Blocked}");
        Check(dedupSel.IsBlocked(dedupLib.Photos.Single(p => p.Relative.EndsWith("blocked-dup.jpg", StringComparison.OrdinalIgnoreCase))),
            "excluded person on year copy blocks album duplicate");
        Check(dedupSel.TrashedCount == 1, "trashed year copy wins over non-trashed album duplicate");
        Check(dedupSel.Count == 2, "only original sunset and edited sunset remain selected (never merged by name)");

        // 2. G4 30-photo bidirectional acceptance test across two clean PCs, different ZIPs, paths, and mtimes!
        async Task RunBidirectional(string tag, bool simulateDisconnect)
        {
            var server = new ExactUpdateSimulated { TransientDisconnects = simulateDisconnect ? 1 : 0 };
            using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
            var url = new Uri("https://g4.home.test/");
            var album = await client.Connect(url.AbsoluteUri);
            Check(album.Info.SupportsExactComparison, $"{tag}: HTTPS album advertises exact comparison");
            var sky = album.Info.Members.Single(m => m.Id == "sky");
            var fern = album.Info.Members.Single(m => m.Id == "fern");

            // Build 30 synthetic photos for PC A in one ZIP structure & timestamp.
            var dirA = Path.Combine(parentRoot, $"g4-{tag}-pcA");
            Directory.CreateDirectory(dirA);
            var timeA = new DateTimeOffset(2024, 3, 1, 10, 0, 0, TimeSpan.Zero);
            using (var za = ZipFile.Open(Path.Combine(dirA, "takeout-a-001.zip"), ZipArchiveMode.Create))
            {
                for (int i = 1; i <= 30; i++)
                {
                    string payload = $"synthetic-photo-bytes-{tag}-{i:D2}-" + new string('A', 64 + i);
                    AddZip(za, $"Takeout/Google Photos/Photos from 2024/IMG_{i:D2}.jpg", payload, timeA);
                    AddZip(za, $"Takeout/Google Photos/Photos from 2024/IMG_{i:D2}.jpg.json",
                        "{\"people\":[{\"name\":\"Sky\"}],\"photoTakenTime\":{\"timestamp\":\"" + (1709287200 + i * 60) + "\"}}", timeA);
                }
            }

            // Step 1: PC A sends all 30 photos.
            var libA = Library.Scan(dirA, takeout: true);
            var selA = new Selection(libA, album);
            selA.Rules["Sky"].Include = sky;
            selA.ApplyRules();
            Check(selA.Count == 30, $"{tag}: PC A selected 30 photos");
            var stateA = new StateStore(Path.Combine(parentRoot, $"g4-{tag}-stateA"));
            var resA = await client.SendWithState(selA, $"key-A-{tag}", stateA, null, default);
            Check(resA.Summary.Added == 30 && server.UploadedImageBytes > 0, $"{tag}: PC A uploaded 30 photos");
            long bytesAfterA = server.UploadedImageBytes;

            // Step 2: Clean PC B has the SAME 30 photos in DIFFERENT ZIPs (split across 2 parts), DIFFERENT paths, DIFFERENT mtimes!
            var dirB = Path.Combine(parentRoot, $"g4-{tag}-pcB");
            Directory.CreateDirectory(dirB);
            var timeB = new DateTimeOffset(2026, 11, 20, 18, 30, 0, TimeSpan.Zero);
            using (var zb1 = ZipFile.Open(Path.Combine(dirB, "takeout-b-001.zip"), ZipArchiveMode.Create))
            using (var zb2 = ZipFile.Open(Path.Combine(dirB, "takeout-b-002.zip"), ZipArchiveMode.Create))
            {
                for (int i = 1; i <= 30; i++)
                {
                    var targetZip = i <= 15 ? zb1 : zb2;
                    string payload = $"synthetic-photo-bytes-{tag}-{i:D2}-" + new string('A', 64 + i);
                    AddZip(targetZip, $"Takeout/Google Photos/Copied Year/RENAMED_{i:D2}.jpg", payload, timeB);
                    AddZip(targetZip, $"Takeout/Google Photos/Copied Year/RENAMED_{i:D2}.jpg.json",
                        "{\"people\":[{\"name\":\"Sky\"}],\"photoTakenTime\":{\"timestamp\":\"" + (1709287200 + i * 60) + "\"}}", timeB);
                }
            }
            var cookie = await client.SignInAdmin(url, "Admin", "secret-pass");
            var libB = Library.Scan(dirB, takeout: true);
            var selB = new Selection(libB, await client.Connect(url.AbsoluteUri));
            selB.Rules["Sky"].Include = sky;
            selB.ApplyRules();
            var stateB = new StateStore(Path.Combine(parentRoot, $"g4-{tag}-stateB"));
            // SendWithExactMatch with approveUpdates == null MUST refuse rather than silently approving updates!
            await Refused(() => client.SendWithExactMatch(selB, $"key-B-noapp-{tag}", cookie, stateB, null, default, approveUpdates: null),
                $"{tag}: SendWithExactMatch without explicit approval callback must refuse");
            var outB = await client.SendWithExactMatch(selB, $"key-B-{tag}", cookie, stateB, null, default,
                operationSeed: $"op-{tag}-step2", approveUpdates: _ => Task.FromResult(true));
            Check(outB.AlreadyMatched == 30, $"{tag}: PC B matched all 30 photos by SHA, got {outB.AlreadyMatched}");
            Check(outB.UploadedImageBytes == 0 && server.UploadedImageBytes == bytesAfterA,
                $"{tag}: PC B sent 0 image bytes for 30 exact matches");
            Check(outB.LinksAdded == 30 && outB.NamesAdded == 0, $"{tag}: PC B linked 30 records with 0 name changes");

            // Step 3: Add a new name (Fern) to 1 existing photo AND add 1 brand-new 31st photo!
            var dirB2 = Path.Combine(parentRoot, $"g4-{tag}-pcB-step3");
            Directory.CreateDirectory(dirB2);
            string newPhotoBytes = $"synthetic-brand-new-31-{tag}-bytes";
            using (var zb3 = ZipFile.Open(Path.Combine(dirB2, "takeout-b3-001.zip"), ZipArchiveMode.Create))
            {
                for (int i = 1; i <= 30; i++)
                {
                    string payload = $"synthetic-photo-bytes-{tag}-{i:D2}-" + new string('A', 64 + i);
                    AddZip(zb3, $"Takeout/Google Photos/Step3/P_{i:D2}.jpg", payload, timeB.AddDays(1));
                    string peopleJson = i == 7
                        ? """[{"name":"Sky"},{"name":"Fern"}]"""
                        : """[{"name":"Sky"}]""";
                    AddZip(zb3, $"Takeout/Google Photos/Step3/P_{i:D2}.jpg.json",
                        "{\"people\":" + peopleJson + ",\"photoTakenTime\":{\"timestamp\":\"" + (1709287200 + i * 60) + "\"}}",
                        timeB.AddDays(1));
                }
                AddZip(zb3, "Takeout/Google Photos/Step3/P_31_NEW.jpg", newPhotoBytes, timeB.AddDays(1));
                AddZip(zb3, "Takeout/Google Photos/Step3/P_31_NEW.jpg.json",
                    """{"people":[{"name":"Sky"}],"photoTakenTime":{"timestamp":"1709299999"}}""", timeB.AddDays(1));
            }
            var libB2 = Library.Scan(dirB2, takeout: true);
            var selB2 = new Selection(libB2, await client.Connect(url.AbsoluteUri));
            selB2.Rules["Sky"].Include = sky;
            selB2.Rules["Fern"].Include = fern;
            selB2.ApplyRules();
            long bytesBeforeStep3 = server.UploadedImageBytes;
            int uploadsBeforeStep3 = server.TotalUploads;
            var outB2 = await client.SendWithExactMatch(selB2, $"key-B2-{tag}", cookie, stateB, null, default,
                operationSeed: $"op-{tag}-step3", approveUpdates: _ => Task.FromResult(true));
            Check(outB2.AlreadyMatched == 30, $"{tag} step 3: 30 existing photos matched");
            Check(outB2.NamesAdded == 1, $"{tag} step 3: exactly 1 new name added, got {outB2.NamesAdded}");
            Check(outB2.Upload.Summary.Added == 1 && server.TotalUploads - uploadsBeforeStep3 == 1,
                $"{tag} step 3: exactly 1 new photo uploaded");
            Check(outB2.UploadedImageBytes == Encoding.UTF8.GetByteCount(newPhotoBytes)
                && server.UploadedImageBytes - bytesBeforeStep3 == Encoding.UTF8.GetByteCount(newPhotoBytes),
                $"{tag} step 3: uploaded exact bytes of only the 1 new photo");

            // Hidden album photo is NEVER disclosed by preview (returns 'unverified', matching import_update.py candidates()),
            // uploads, and is marked duplicate by the album without adding a new photo.
            var hiddenDir = Path.Combine(parentRoot, $"g4-{tag}-hidden");
            Directory.CreateDirectory(hiddenDir);
            string hiddenPayload = $"hidden-secret-photo-{tag}";
            server.SeedHiddenSha(Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(hiddenPayload))).ToLowerInvariant());
            File.WriteAllText(Path.Combine(hiddenDir, "secret.jpg"), hiddenPayload);
            var hiddenLib = Library.Scan(hiddenDir, takeout: false);
            var hiddenSel = new Selection(hiddenLib, await client.Connect(url.AbsoluteUri));
            hiddenSel.Assign(hiddenLib.Photos[0], [sky]);
            var hiddenOut = await client.SendWithExactMatch(hiddenSel, $"key-H-{tag}", cookie, stateB, null, default);
            Check(hiddenOut.AlreadyMatched == 0 && hiddenOut.UnresolvedOrHidden == 0
                && hiddenOut.Upload.Summary.Added == 0 && hiddenOut.Upload.Summary.AlreadyInAlbum == 1,
                $"{tag}: hidden photo is never disclosed in preview and server marks upload as duplicate");

            // Disputed album match returns 'review', uploads 0 bytes, and is counted separately from AlreadyInAlbum!
            var disputedDir = Path.Combine(parentRoot, $"g4-{tag}-disputed");
            Directory.CreateDirectory(disputedDir);
            string disputedPayload = $"disputed-match-photo-{tag}";
            server.SeedDisputedSha(Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(disputedPayload))).ToLowerInvariant());
            File.WriteAllText(Path.Combine(disputedDir, "disputed.jpg"), disputedPayload);
            var disputedLib = Library.Scan(disputedDir, takeout: false);
            var disputedSel = new Selection(disputedLib, await client.Connect(url.AbsoluteUri));
            disputedSel.Assign(disputedLib.Photos[0], [sky]);
            long bytesBeforeDisputed = server.UploadedImageBytes;
            var disputedOut = await client.SendWithExactMatch(disputedSel, $"key-D-{tag}", cookie, stateB, null, default);
            Check(disputedOut.UnresolvedOrHidden == 1 && disputedOut.UploadedImageBytes == 0
                && server.UploadedImageBytes == bytesBeforeDisputed
                && disputedOut.Upload.Summary.AlreadyInAlbum == 0,
                $"{tag}: disputed match uploads 0 bytes and is NOT counted in AlreadyInAlbum");
        }

        await RunBidirectional("win-to-clean", simulateDisconnect: false);
        await RunBidirectional("reverse-with-disconnect", simulateDisconnect: true);

        // 2b. Multi-page apply against realistic catalogRevision bump on apply (PageSize = 2, 5 photos = 3 pages!)
        {
            var mpServer = new ExactUpdateSimulated { PageSize = 2, AdminCookieName = "album_admin_8771_deadbeef" };
            using var mpClient = new AlbumClient(mpServer, retryDelay: TimeSpan.FromMilliseconds(5));
            var mpUrl = new Uri("https://mp.home.test/");
            var mpAlbum = await mpClient.Connect(mpUrl.AbsoluteUri);
            var mpSky = mpAlbum.Info.Members.Single(m => m.Id == "sky");
            var mpFern = mpAlbum.Info.Members.Single(m => m.Id == "fern");

            var mpDirA = Path.Combine(parentRoot, "w3-mp-a");
            var mpDirB = Path.Combine(parentRoot, "w3-mp-b");
            Directory.CreateDirectory(mpDirA);
            Directory.CreateDirectory(mpDirB);
            for (int i = 1; i <= 5; i++)
            {
                string body = $"multi-page-photo-payload-{i}-" + new string('M', 40 + i);
                File.WriteAllText(Path.Combine(mpDirA, $"a-{i}.jpg"), body);
                File.WriteAllText(Path.Combine(mpDirB, $"b-{i}.jpg"), body);
            }
            var mpLibA = Library.Scan(mpDirA, takeout: false);
            var mpSelA = new Selection(mpLibA, mpAlbum);
            foreach (var p in mpLibA.Photos) mpSelA.Assign(p, [mpSky]);
            await mpClient.SendWithState(mpSelA, "mp-key-a", new StateStore(Path.Combine(parentRoot, "w3-mp-state-a")), null, default);
            long bytesAfterMpA = mpServer.UploadedImageBytes;

            var mpCookie = await mpClient.SignInAdmin(mpUrl, "Admin", "pass");
            var mpLibB = Library.Scan(mpDirB, takeout: false);
            var mpSelB = new Selection(mpLibB, await mpClient.Connect(mpUrl.AbsoluteUri));
            foreach (var p in mpLibB.Photos) mpSelB.Assign(p, [mpSky, mpFern]);

            // Preview all 3 pages, verify Send without Apply STILL uploads 0 matched bytes (approval only controls Apply!),
            // then explicitly approve and apply page-by-page (even after >16 preview evictions clear page 1's old token!).
            var compared = await mpClient.CompareExactBySha(mpSelB, "mp-key-b", mpCookie);
            Check(compared.Pages.Count == 3 && compared.Summary.AlreadyInAlbum == 5 && compared.Summary.NamesToAdd == 5,
                $"multi-page preview should produce 3 pages for 5 photos at PageSize=2, got {compared.Pages.Count}");
            var sendWithoutApply = await mpClient.SendWithState(mpSelB, "mp-key-b",
                new StateStore(Path.Combine(parentRoot, "w3-mp-state-noapply")), null, default,
                compared.MatchedIds, compared.DisputedIds);
            Check(mpServer.UploadedImageBytes == bytesAfterMpA && sendWithoutApply.Summary.AlreadyInAlbum == 5,
                "Send without Apply must still upload 0 bytes for matched photos");

            // Evict all earlier preview tokens (>16 previews on the server); ApplyExactUpdates still succeeds on page 1
            // because it always re-previews page 1 against fresh catalogRevision and verifies PlansMatch!
            mpServer.EvictAllPreviewTokens();
            var applied = await mpClient.ApplyExactUpdates(mpSelB, "mp-key-b", mpCookie, compared);
            Check(applied.LinksAdded == 5 && applied.NamesAdded == 5,
                $"multi-page apply after token eviction should link 5 and add 5 names without 409, got links={applied.LinksAdded} names={applied.NamesAdded}");
            var sendAfterApply = await mpClient.SendWithState(mpSelB, "mp-key-b",
                new StateStore(Path.Combine(parentRoot, "w3-mp-state-b")), null, default,
                applied.MatchedIds, applied.DisputedIds);
            Check(mpServer.UploadedImageBytes == bytesAfterMpA && sendAfterApply.Summary.AlreadyInAlbum == 5,
                "multi-page send after apply uploads 0 bytes");

            // Mid-apply 409 race (catalogRevision moves between page 1 re-preview and apply) is rejected cleanly.
            var raceCompared = await mpClient.CompareExactBySha(mpSelB, "mp-key-b-race", mpCookie);
            mpServer.OnAfterPreview = () => mpServer.BumpRevision();
            await Refused(() => mpClient.ApplyExactUpdates(mpSelB, "mp-key-b-race", mpCookie, raceCompared),
                "mid-apply 409 conflict must be refused without reusing stale approval");
            mpServer.OnAfterPreview = null;

            // Simultaneous admin edit between page 1 and page 2 changes page 2's planned members -> ApplyExactUpdates refuses page 2!
            var driftCompared = await mpClient.CompareExactBySha(mpSelB, "mp-key-b-drift", mpCookie);
            mpServer.OnAfterApply = () => mpServer.MutateFirstTargetMembers("fern");
            await Refused(() => mpClient.ApplyExactUpdates(mpSelB, "mp-key-b-drift", mpCookie, driftCompared),
                "concurrent album edit changing page 2 proposal must be refused without applying");
            mpServer.OnAfterApply = null;

            // Bad row index from server is rejected cleanly.
            mpServer.ForceBadIndex = true;
            await Refused(() => mpClient.CompareExactBySha(mpSelB, "mp-key-b-badidx", mpCookie),
                "out-of-order preview row index must be rejected");
            mpServer.ForceBadIndex = false;

            // VerifyAlbum catches Scans or RecordsSenders change while ignoring CatalogRevision.
            var verifySel = new Selection(mpLibB, await mpClient.Connect(mpUrl.AbsoluteUri));
            verifySel.Assign(mpLibB.Photos[0], [mpSky]);
            mpServer.BumpRevision();
            await mpClient.Compare(verifySel, "mp-verify-rev", default); // CatalogRevision bump alone is allowed
            mpServer.AdvertiseScans = true;
            await Refused(() => mpClient.Compare(verifySel, "mp-verify-scans", default),
                "VerifyAlbum must refuse when Scans flag changes");
            mpServer.AdvertiseScans = false;
            mpServer.AdvertiseRecordsSenders = true;
            await Refused(() => mpClient.Compare(verifySel, "mp-verify-senders", default),
                "VerifyAlbum must refuse when RecordsSenders flag changes");
            mpServer.AdvertiseRecordsSenders = false;

            // Unreadable / locked photo during SHA compare is skipped as FileInUse without stopping the remaining photos!
            string lockedPath = Path.Combine(mpDirB, "b-1.jpg");
            using (var exclusiveLock = new FileStream(lockedPath, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
            {
                var partialCompare = await mpClient.CompareExactBySha(mpSelB, "mp-key-b-locked", mpCookie);
                Check(partialCompare.Skipped.Count == 1 && partialCompare.Skipped[0].Reason == SkipReason.FileInUse,
                    $"locked photo during SHA compare should be skipped as FileInUse, got {partialCompare.Skipped.Count}");
                Check(partialCompare.Summary.AlreadyInAlbum == 4,
                    $"remaining 4 readable photos should still match during SHA compare, got {partialCompare.Summary.AlreadyInAlbum}");
            }
            // 2c. Restart + Resume after declined Apply NEVER widens the send back to the 30 known files!
            // Covers all three interruption points: (i) during pending batch upload, (ii) before a batch exists,
            // and (iii) between two batches (MaxBatch=1).
            {
                var decDirA = Path.Combine(parentRoot, "w3-decline-resume-a");
                var decDirB = Path.Combine(parentRoot, "w3-decline-resume-b");
                Directory.CreateDirectory(decDirA);
                Directory.CreateDirectory(decDirB);
                for (int i = 1; i <= 30; i++)
                {
                    string bytes = $"declined-known-{i:D2}-payload";
                    File.WriteAllText(Path.Combine(decDirA, $"k-{i:D2}.jpg"), bytes);
                    File.WriteAllText(Path.Combine(decDirB, $"copy-{i:D2}.jpg"), bytes);
                }
                string newFile1 = "brand-new-unverified-photo-1";
                File.WriteAllText(Path.Combine(decDirB, "new-1.jpg"), newFile1);

                var decServer = new ExactUpdateSimulated { PageSize = 12 };
                using var seedClient = new AlbumClient(decServer, retryDelay: TimeSpan.FromMilliseconds(5));
                var decAlbum = await seedClient.Connect("https://g4-dec.home.test/");
                var seedLib = Library.Scan(decDirA, takeout: false);
                var seedSel = new Selection(seedLib, decAlbum);
                foreach (var p in seedLib.Photos) seedSel.Assign(p, [decAlbum.Info.Members[0]]);
                await seedClient.SendWithState(seedSel, "dec-seed-key",
                    new StateStore(Path.Combine(parentRoot, "w3-dec-seed-state")), null, default);
                Check(decServer.TotalUploads == 30, "declined-resume seed uploaded 30 photos");

                // Case (i): Decline Apply, start Send (1 new photo out of 31), cut connection during batch upload,
                // restart with fresh AlbumClient + StateStore + Selection.RestoreFrom, and resume -> ONLY new-1.jpg sent!
                var stateDir1 = Path.Combine(parentRoot, "w3-dec-state-1");
                var store1 = new StateStore(stateDir1);
                using (var c1 = new AlbumClient(decServer, retryDelay: TimeSpan.FromMilliseconds(5)))
                {
                    var a1 = await c1.Connect("https://g4-dec.home.test/");
                    var lib1 = Library.Scan(decDirB, takeout: false);
                    var sel1 = new Selection(lib1, a1);
                    foreach (var p in lib1.Photos) sel1.Assign(p, [a1.Info.Members[0]]);
                    store1.Save(sel1.ExportState());

                    string ck1 = await c1.SignInAdmin(a1.Address, "admin", "pass");
                    var cmp1 = await c1.CompareExactBySha(sel1, "dec-pc2-key-1", ck1);
                    await c1.SignOutAdmin(a1.Address, ck1);
                    Check(cmp1.Summary.AlreadyInAlbum == 30 && cmp1.Summary.NeedUpload == 1 && cmp1.Pages.Count == 3,
                        "declined-resume (i): 30 matched across 3 pages, 1 new");

                    // Person declines Apply (no ApplyExactUpdates call, so server has zero source_id links for pc2).
                    // Cut connection during upload of new-1.jpg after the batch is created.
                    using var cts1 = new CancellationTokenSource();
                    decServer.OnBeforeFileUpload = () => cts1.Cancel();
                    bool cut1 = false;
                    try
                    {
                        await c1.SendWithState(sel1, "dec-pc2-key-1", store1, null, cts1.Token,
                            preMatchedIds: cmp1.MatchedIds, disputedIds: cmp1.DisputedIds);
                    }
                    catch (OperationCanceledException) { cut1 = true; }
                    decServer.OnBeforeFileUpload = null;
                    Check(cut1, "declined-resume (i): upload was interrupted mid-batch");
                }

                // Simulate full app restart: brand-new StateStore, AlbumClient, Library.Scan, Selection.RestoreFrom;
                // exactMatchedIds is gone from memory (preMatchedIds: null, disputedIds: null).
                {
                    var storeRestart = new StateStore(stateDir1);
                    var pending = storeRestart.LoadLatestPending()?.Pending;
                    Check(pending != null && !string.IsNullOrEmpty(pending.BatchId) && pending.Items.Length == 1
                        && pending.AllowedSourceIds is { Length: 1 },
                        "declined-resume (i): pending batch persisted with only the 1 allowed source ID");
                    int uploadsBefore = decServer.TotalUploads;
                    long bytesBefore = decServer.UploadedImageBytes;
                    using var c2 = new AlbumClient(decServer, retryDelay: TimeSpan.FromMilliseconds(5));
                    var a2 = await c2.Connect("https://g4-dec.home.test/");
                    var lib2 = Library.Scan(decDirB, takeout: false);
                    var sel2 = new Selection(lib2, a2);
                    sel2.RestoreFrom(storeRestart.Load(a2.Address, a2.Info.AlbumId, a2.Info.Generation)!);
                    Check(sel2.Count == 31, "declined-resume (i): reopened export still has all 31 photos selected");
                    long resumedBytes = 0;
                    var resumed = await c2.SendWithState(sel2, "dec-pc2-key-1", storeRestart, null, default,
                        onBytesUploaded: b => resumedBytes += b);
                    Check(resumed.Summary.Added == 1, $"declined-resume (i): expected 1 added, got {resumed.Summary.Added}");
                    Check(decServer.TotalUploads - uploadsBefore == 1,
                        $"declined-resume (i): resume must upload only 1 file, got {decServer.TotalUploads - uploadsBefore}");
                    Check(decServer.UploadedImageBytes - bytesBefore == newFile1.Length && resumedBytes == newFile1.Length,
                        $"declined-resume (i): resume must send exact new file bytes ({newFile1.Length}), got {decServer.UploadedImageBytes - bytesBefore}");
                    Check(storeRestart.Load(a2.Address, a2.Info.AlbumId, a2.Info.Generation)!.Pending == null,
                        "declined-resume (i): pending cleared after completion");
                }

                // Case (ii): Decline Apply, cut connection BEFORE any batch exists -> restart & resume sends ONLY new-2.jpg!
                string newFile2 = "brand-new-unverified-photo-2-before-batch";
                File.WriteAllText(Path.Combine(decDirB, "new-2.jpg"), newFile2);
                var stateDir2 = Path.Combine(parentRoot, "w3-dec-state-2");
                var store2 = new StateStore(stateDir2);
                using (var c1 = new AlbumClient(decServer, retryDelay: TimeSpan.FromMilliseconds(5)))
                {
                    var a1 = await c1.Connect("https://g4-dec.home.test/");
                    var lib1 = Library.Scan(decDirB, takeout: false);
                    var sel1 = new Selection(lib1, a1);
                    foreach (var p in lib1.Photos) sel1.Assign(p, [a1.Info.Members[0]]);
                    store2.Save(sel1.ExportState());

                    string ck1 = await c1.SignInAdmin(a1.Address, "admin", "pass");
                    var cmp1 = await c1.CompareExactBySha(sel1, "dec-pc2-key-2", ck1);
                    await c1.SignOutAdmin(a1.Address, ck1);
                    Check(cmp1.Summary.AlreadyInAlbum == 31 && cmp1.Summary.NeedUpload == 1,
                        "declined-resume (ii): 31 matched, 1 new");

                    using var cts2 = new CancellationTokenSource();
                    decServer.OnBeforeBatchCreate = () => cts2.Cancel();
                    bool cut2 = false;
                    try
                    {
                        await c1.SendWithState(sel1, "dec-pc2-key-2", store2, null, cts2.Token,
                            preMatchedIds: cmp1.MatchedIds, disputedIds: cmp1.DisputedIds);
                    }
                    catch (OperationCanceledException) { cut2 = true; }
                    decServer.OnBeforeBatchCreate = null;
                    Check(cut2, "declined-resume (ii): interrupted before batch creation");
                }
                {
                    var storeRestart = new StateStore(stateDir2);
                    var pending = storeRestart.LoadLatestPending()?.Pending;
                    Check(pending != null && pending.BatchId == "" && pending.Items.Length == 1
                        && pending.AllowedSourceIds is { Length: 1 },
                        "declined-resume (ii): pre-batch checkpoint persisted with only the 1 allowed source ID");
                    int uploadsBefore = decServer.TotalUploads;
                    long bytesBefore = decServer.UploadedImageBytes;
                    using var c2 = new AlbumClient(decServer, retryDelay: TimeSpan.FromMilliseconds(5));
                    var a2 = await c2.Connect("https://g4-dec.home.test/");
                    var lib2 = Library.Scan(decDirB, takeout: false);
                    var sel2 = new Selection(lib2, a2);
                    sel2.RestoreFrom(storeRestart.Load(a2.Address, a2.Info.AlbumId, a2.Info.Generation)!);
                    var resumed = await c2.SendWithState(sel2, "dec-pc2-key-2", storeRestart, null, default);
                    Check(resumed.Summary.Added == 1 && decServer.TotalUploads - uploadsBefore == 1
                        && decServer.UploadedImageBytes - bytesBefore == newFile2.Length,
                        $"declined-resume (ii): pre-batch resume must send only new-2.jpg ({newFile2.Length} bytes), got {decServer.TotalUploads - uploadsBefore} uploads");
                    Check(storeRestart.Load(a2.Address, a2.Info.AlbumId, a2.Info.Generation)!.Pending == null,
                        "declined-resume (ii): pending cleared after pre-batch resume");
                }

                // Case (iii): Decline Apply with 2 new files and MaxBatch=1 -> batch 1 finishes, cut connection BETWEEN
                // batch 1 and batch 2 -> restart & resume sends ONLY the 2nd new file (0 known files, 0 re-upload of 1st).
                string newFile3 = "brand-new-batch-1-photo";
                string newFile4 = "brand-new-batch-2-photo-between";
                File.WriteAllText(Path.Combine(decDirB, "new-3.jpg"), newFile3);
                File.WriteAllText(Path.Combine(decDirB, "new-4.jpg"), newFile4);
                decServer.MaxBatch = 1;
                var stateDir3 = Path.Combine(parentRoot, "w3-dec-state-3");
                var store3 = new StateStore(stateDir3);
                using (var c1 = new AlbumClient(decServer, retryDelay: TimeSpan.FromMilliseconds(5)))
                {
                    var a1 = await c1.Connect("https://g4-dec.home.test/");
                    var lib1 = Library.Scan(decDirB, takeout: false);
                    var sel1 = new Selection(lib1, a1);
                    foreach (var p in lib1.Photos) sel1.Assign(p, [a1.Info.Members[0]]);
                    store3.Save(sel1.ExportState());

                    string ck1 = await c1.SignInAdmin(a1.Address, "admin", "pass");
                    var cmp1 = await c1.CompareExactBySha(sel1, "dec-pc2-key-3", ck1);
                    await c1.SignOutAdmin(a1.Address, ck1);
                    Check(cmp1.Summary.AlreadyInAlbum == 32 && cmp1.Summary.NeedUpload == 2,
                        "declined-resume (iii): 32 matched, 2 new");

                    using var cts3 = new CancellationTokenSource();
                    int batchCreates = 0;
                    decServer.OnBeforeBatchCreate = () => { if (++batchCreates == 2) cts3.Cancel(); };
                    bool cut3 = false;
                    try
                    {
                        await c1.SendWithState(sel1, "dec-pc2-key-3", store3, null, cts3.Token,
                            preMatchedIds: cmp1.MatchedIds, disputedIds: cmp1.DisputedIds);
                    }
                    catch (OperationCanceledException) { cut3 = true; }
                    decServer.OnBeforeBatchCreate = null;
                    Check(cut3, "declined-resume (iii): interrupted between batch 1 and batch 2");
                }
                {
                    var storeRestart = new StateStore(stateDir3);
                    var pending = storeRestart.LoadLatestPending()?.Pending;
                    Check(pending != null && pending.BatchId == "" && pending.Items.Length == 1
                        && pending.AllowedSourceIds is { Length: 1 },
                        "declined-resume (iii): between-batch checkpoint keeps only the remaining 2nd new photo");
                    int uploadsBefore = decServer.TotalUploads;
                    long bytesBefore = decServer.UploadedImageBytes;
                    using var c2 = new AlbumClient(decServer, retryDelay: TimeSpan.FromMilliseconds(5));
                    var a2 = await c2.Connect("https://g4-dec.home.test/");
                    var lib2 = Library.Scan(decDirB, takeout: false);
                    var sel2 = new Selection(lib2, a2);
                    sel2.RestoreFrom(storeRestart.Load(a2.Address, a2.Info.AlbumId, a2.Info.Generation)!);
                    var resumed = await c2.SendWithState(sel2, "dec-pc2-key-3", storeRestart, null, default);
                    Check(resumed.Summary.Added == 1 && decServer.TotalUploads - uploadsBefore == 1
                        && (decServer.UploadedImageBytes - bytesBefore == newFile4.Length
                            || decServer.UploadedImageBytes - bytesBefore == newFile3.Length),
                        $"declined-resume (iii): between-batch resume must upload only 1 remaining new file, got {decServer.TotalUploads - uploadsBefore}");
                    Check(storeRestart.Load(a2.Address, a2.Info.AlbumId, a2.Info.Generation)!.Pending == null,
                        "declined-resume (iii): pending cleared after between-batch resume");
                }
            }

            await mpClient.SignOutAdmin(mpUrl, mpCookie);
        }

        // 3. When exact comparison is unavailable (plain HTTP / older server), honestly report unknown matches.
        var httpServer = new ExactUpdateSimulated { AdvertiseExact = false };
        using var httpClient = new AlbumClient(httpServer, retryDelay: TimeSpan.FromMilliseconds(5));
        var httpAlbum = await httpClient.Connect("http://127.0.0.1:8080/");
        Check(!httpAlbum.Info.SupportsExactComparison, "HTTP server does not advertise exact comparison");
        var httpSel = new Selection(dedupLib, httpAlbum);
        httpSel.Assign(dedupLib.Photos.First(p => httpSel.CanChoose(p)), [httpAlbum.Info.Members[0]]);
        await Refused(() => httpClient.CompareExactBySha(httpSel, "k", "cookie"), "exact compare refused when unavailable");
        Check(httpSel.ExactMatch is { Available: false }, "ExactMatch records Available=false when unavailable");

        // 4. Closed archive pool refuses late thumbnail reads AND TryUploadResilient catches ObjectDisposedException cleanly.
        var poolSel = new Selection(dedupLib, await dedupClient.Connect("https://g4.home.test/"));
        poolSel.Assign(dedupLib.Photos.First(p => poolSel.CanChoose(p)), [poolSel.Album.Info.Members[0]]);
        dedupLib.ReleaseArchives();
        bool closedPoolThrew = false;
        try { using var _ = dedupLib.Photos[0].Open(); }
        catch (ObjectDisposedException) { closedPoolThrew = true; }
        Check(closedPoolThrew, "ZipArchivePool refuses reads after ReleaseArchives()");
        var disposedSend = await dedupClient.SendWithState(poolSel, "disposed-key",
            new StateStore(Path.Combine(parentRoot, "w3-disposed-state")), null, default);
        Check(disposedSend.Skipped.Length == 1 && disposedSend.Skipped[0].Reason == SkipReason.Unreadable,
            "TryUploadResilient catches ObjectDisposedException from closed pool without crashing");

        // 5. Locked ZIP part (e.g. antivirus sharing lock) yields SkipReason.FileInUse (retryable), not permanent Unreadable.
        var lockDir = Path.Combine(parentRoot, "w3-locked-zip");
        Directory.CreateDirectory(lockDir);
        string lockZip = Path.Combine(lockDir, "takeout-lock-001.zip");
        using (var zl = ZipFile.Open(lockZip, ZipArchiveMode.Create))
        {
            AddZip(zl, "Takeout/Google Photos/Photos from 2025/locked.jpg", "locked-photo-bytes", t1);
            AddZip(zl, "Takeout/Google Photos/Photos from 2025/locked.jpg.json", """{"people":[{"name":"Sky"}]}""", t1);
        }
        var lockLib = Library.Scan(lockDir, takeout: true);
        var lockServer = new ResumeSimulated();
        using var lockClient = new AlbumClient(lockServer, retryDelay: TimeSpan.FromMilliseconds(5));
        var lockSel = new Selection(lockLib, await lockClient.Connect("https://lock.home.test/"));
        lockSel.Rules["Sky"].Include = lockSel.Album.Info.Members[0];
        lockSel.ApplyRules();
        using (var exclusive = new FileStream(lockZip, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
        {
            var lockOut = await lockClient.SendWithState(lockSel, "lock-key", new StateStore(Path.Combine(parentRoot, "w3-lock-state")), null, default);
            Check(lockOut.Skipped.Length == 1 && lockOut.Skipped[0].Reason == SkipReason.FileInUse,
                $"locked ZIP part should yield SkipReason.FileInUse, got {(lockOut.Skipped.Length == 1 ? lockOut.Skipped[0].Reason.ToString() : "none")}");
        }
        lockLib.ReleaseArchives();

        // 6. Non-Takeout .zip files report "Other .zip files were not opened" BOTH alone AND alongside takeout-*.zip parts!
        var otherZipDir = Path.Combine(parentRoot, "w3-other-zips");
        Directory.CreateDirectory(otherZipDir);
        using (var zo = ZipFile.Open(Path.Combine(otherZipDir, "holiday-backup.zip"), ZipArchiveMode.Create))
            AddZip(zo, "inside.jpg", "bytes", t1);
        var otherLib = Library.Scan(otherZipDir, takeout: true);
        Check(otherLib.OtherZipsIgnored == 1 && otherLib.Counts().Contains("Other .zip files were not opened"),
            "non-Takeout .zip files are not opened and Counts() reports it");
        CheckCounts(otherLib);

        using (var zt = ZipFile.Open(Path.Combine(otherZipDir, "takeout-mixed-001.zip"), ZipArchiveMode.Create))
            AddZip(zt, "Takeout/Google Photos/Photos from 2025/a.jpg", "takeout-bytes", t1);
        var mixedZipLib = Library.Scan(otherZipDir, takeout: true);
        Check(mixedZipLib.Photos.Count == 1 && mixedZipLib.OtherZipsIgnored == 1
            && mixedZipLib.Counts().Contains("Other .zip files were not opened"),
            "non-Takeout .zip files are also reported when takeout-*.zip parts are found");
        mixedZipLib.ReleaseArchives();
    }

}
