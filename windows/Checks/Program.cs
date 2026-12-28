using OurDays.Import;
using static CheckHelpers;

if (args.Length == 2)
{
    using var real = new AlbumClient();
    var album = await real.Connect($"http://127.0.0.1:{int.Parse(args[0])}");
    Check(album.Info.Album == "Paper Coast", "wrong fixture album");
    var takeout = new Selection(Library.Scan(args[1], true), album);
    takeout.Rules["Iv"].Include = album.Info.Members.Single(m => m.Matches("Iv"));
    takeout.Rules["Kit"].KeepOut = true;
    takeout.ApplyRules();
    takeout.SetTimeZone(Pacific);
    Check(takeout.Count == 1 && takeout.Blocked == 1, "joint photo veto");
    var folder = new Selection(Library.Scan(args[1], false), album);
    folder.Assign(folder.Library.Photos.Single(p => p.Relative == "frame-4.png"),
        [album.Info.Members.Single(m => m.Kind == "pet")], new DateOnly(2026, 9, 5));
    foreach (var review in new[] { takeout, folder })
    {
        await real.Compare(review, "test");
        Check(review.Known == 0, "new source has no matching import");
        Check(await real.Send(review, "test", null, default) == new Summary(1, 0, 0, 0), "real upload");
        await real.Compare(review, "test");
        Check(review.Known == 1, "finished import matches in preview");
        Check(await real.Send(review, "test", null, default) == new Summary(0, 1, 0, 0), "repeat import");
    }
    Console.WriteLine("Both sources passed v2 import and replay.");
    return;
}

if (args.Length == 5 && args[0] == "--video-service")
{
    await VideoServiceCheck.Run(int.Parse(args[1]), args[2], args[3], args[4]);
    return;
}

if (args.Length is 5 or 6 && args[0] == "--connect-service")
{
    Environment.ExitCode = await ConnectServiceCheck.Run(args);
    return;
}

foreach (var url in new[] { "https://album.test", "http://10.2.3.4:8000", "http://172.31.0.1", "http://127.0.0.1:8080/" })
    Check(AlbumClient.Origin(url).Port > 0, "valid origin");
foreach (var url in new[] { "http://album.test", "http://172.32.0.1", "http://8.8.8.8", "http://127.1", "http://2130706433",
    "file:///C:/", "https://user@album.test", "https://album.test/a/..", "https://album.test?q", "https://album.test#fragment" })
    await Refused(() => Task.FromResult(AlbumClient.Origin(url)), "unsafe origin");

var root = Directory.CreateTempSubdirectory("ourdays-check-");
try
{
    await FolderChecks.CheckCoreImport(root);
    Console.WriteLine("Windows preview distinguishes zero, matched, stale, malformed, interrupted and offline checks.");
    Console.WriteLine("Separate control and file deadlines, upload timeout and retry passed.");
    Console.WriteLine("Local scan, Takeout time zones, privacy, stale review, batching, stop and resume passed.");

    // P1: atomic per-album state persistence and cross-restart resume (all 6 D3 cases).
    await SendingAndResumeChecks.CheckPersistentResume(root.FullName);
    Console.WriteLine("Persistent per-album state and all six D3 resume cases passed.");

    // P2: resilience (damaged picture, locked file, missing folder, transient network/restart/sleep) + bilingual skip reports.
    await SendingAndResumeChecks.CheckResilience(root.FullName);
    Console.WriteLine("Windows resilience (bad file, file in use, missing folder, disconnect/restart retries) passed.");

    // P3: EXIF capture date reading before send, 30-day start-date suggestion and filtering.
    DateAndExifChecks.CheckStartDate(root.FullName);
    Console.WriteLine("Windows start-date EXIF reader, 30-day overlap suggestion and filter passed.");

    // E3: Optional sender selection ("Who is sending these photos?"), persisted per album and sent only when advertised.
    await PeopleAndRulesChecks.CheckSender(root.FullName);
    Console.WriteLine("Windows optional sender picker (recordsSenders, persistence, pet rejection, Rather not say) passed.");

    // H5: Album identity & restore generation (4 cases: same album, new album at old address, restored backup, moved address).
    await ConnectionAndSignInChecks.CheckAlbumIdentity(root.FullName);
    Console.WriteLine("Windows album identity and restore generation (all 4 H5 cases) passed.");

    // I2: Scans of old photos (ignore file dates, send folder year or year unknown, per-subfolder folder names).
    await FolderChecks.CheckScansMode(root.FullName);
    Console.WriteLine("Windows scans of old photos (year, year unknown, subfolders, ignored file dates) passed.");

    // W1: Only together with others (shared 20-case table, Takeout + manual folders, persistence, groups).
    await PeopleAndRulesChecks.CheckOnlyTogetherAndGroups(root.FullName);
    Console.WriteLine("Windows Only-together rule (shared 20-case table, Takeout, manual folders, legacy state, groups) passed.");

    // W2: Google Takeout ZIP parts (G2 edge cases) and JSON flags (G3 trashed/archived/favorited).
    await TakeoutChecks.CheckTakeoutZipAndFlags(root.FullName);
    Console.WriteLine("Windows Takeout ZIP parts and JSON flags (G2 + G3 edge cases) passed.");

    // W3: Intra-export exact deduplication and cross-PC exact SHA comparison (G4 30-photo bidirectional test).
    await DuplicateChecks.CheckDuplicatesAndResendG4(root.FullName);
    Console.WriteLine("Windows duplicates and cross-PC exact SHA re-send (G4 30-photo bidirectional test) passed.");

    // W4: Takeout with other Google products (Drive, Fit): read only the Google Photos folders, in ZIP parts and extracted folders.
    TakeoutChecks.CheckTakeoutPhotosOnly(root.FullName);
    Console.WriteLine("Windows Takeout reads only Google Photos next to Drive and Fit (ZIP part and extracted folder) passed.");

    // W5: a copy that could not be read may carry a Keep out label (G4), so an incomplete export sends nothing.
    await TakeoutChecks.CheckTakeoutVetoIncomplete(root.FullName);
    Console.WriteLine("Windows Takeout never sends while a copy could not be read (missing part, hidden folder, locked copy, unreadable sidecar) passed.");

    // M1b-W: hidden, archived, and trashed items are skipped by default and never offered or sent.
    await FolderChecks.CheckHiddenItemsSkipped(root.FullName);
    Console.WriteLine("Windows hidden-item protection (Takeout trash/archived skipped by default, OS/ZIP hidden flags respected) passed.");

    // W6: HEIC/HEIF (ISO-BMFF), WebP (RIFF), and oversized-APPn JPEG EXIF capture dates + StartDate folder/ZIP filtering.
    DateAndExifChecks.CheckHeicWebpAndLargeJpegExif(root.FullName);
    Console.WriteLine("Windows HEIC/HEIF, WebP, and large-APPn JPEG EXIF dates (folder and Takeout ZIP StartDate) passed.");

    // W7: Empty-member album connection (members: []) and "deleted" batch file status in PollBatch/resume.
    await ConnectionAndSignInChecks.CheckEmptyMemberConnectAndDeletedStatus(root.FullName);
    Console.WriteLine("Windows empty-member album connection and deleted batch status handling passed.");

    // W8: Background import queue (/queue + /runs/status), 5-stage processing progress, recoverHandoff, early close, and blocked/fallback handling.
    await SendingAndResumeChecks.CheckBackgroundQueueAndRecovery(root.FullName);
    Console.WriteLine("Windows background import queue, 5-stage processing progress, durable handoff recovery and blocked/fallback handling passed.");

    // W9: Unlabelled folder & Takeout import (recognize: true) and in-app member creation (POST /api/admin/import/members).
    await PeopleAndRulesChecks.CheckUnlabelledImportAndCreateMembers(root.FullName);
    Console.WriteLine("Windows unlabelled folder/Takeout import (recognize: true) and in-app member creation passed.");

    // W10: Windows Dark/Light theme palette contrast, XAML resource hygiene, and #358 handoff follow-ups.
    await ScreenAndThemeChecks.CheckWindowsDarkThemeAndHandoffFollowUps(root.FullName);
    Console.WriteLine("Windows Dark/Light theme contrast and background handoff follow-ups passed.");

    await MinimumChecks.Run(root.FullName);
    Console.WriteLine("Windows “At least two” people per photo (rules, memory, resume, videos) passed.");
    await VideoChecks.Run(root.FullName);
    await OldVideoChecks.Run(root.FullName);
    Console.WriteLine("Windows videos: folders, Takeout, pieces, resume, refusals and queue passed.");
    await VideoChoiceChecks.Run(root.FullName);
    Console.WriteLine("Windows “What to import” (photos, videos or both, rules, preview, order) passed.");
    await LastImportChecks.Run(root.FullName);
    await ImportConnectChecks.Run(root.FullName);
    Console.WriteLine("Windows connect-by-code, certificate pinning, DPAPI key store and revocation checks passed.");
    await LibraryDaysChecks.Run(root.FullName);
    await GuessedDateChecks.Run(root.FullName);
    Console.WriteLine("Windows guessed-date X-File-Time checks passed for Takeout, photo folders, scans and old albums.");
    ImportEntryChecks.Run();
    ImportFamilyChecks.Run();
    ImportMediaChecks.Run();
    ImportReviewChecks.Run();
    ImportSendAndSettingsChecks.Run();
    await FamilyLookChecks.Run(root.FullName);
    Console.WriteLine("Windows Fluent entry state checks (source, folder confirm, access denied, code, offline, same-library) passed.");

    // P4: Real WPF MainWindow walk-through (all 5 steps, mid-import window close, Resume import, second run, Ukrainian).
    if (OperatingSystem.IsWindows())
    {
        await DesktopUiCheck.RunAsync(root.FullName);
        Console.WriteLine("Windows desktop UI walk-through (all 5 steps, mid-import close, resume, repeat, Ukrainian) passed.");
    }
}
finally { root.Delete(true); }
