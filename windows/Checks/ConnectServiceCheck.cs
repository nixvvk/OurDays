using OurDays.Import;
using static CheckHelpers;

/// Real-album end-to-end driver for windows/check_service.py (--connect-service).
/// Mirrors scripts/check-connect.py for Step 1 + Step 2 using real Windows DPAPI key storage, pinned TLS,
/// GET/POST /api/import/history, sealed background handoff, and continuing on a second PC.
static class ConnectServiceCheck
{
    private sealed class ExitOnHandoff : IProgress<BackgroundRunProgress>
    {
        public void Report(BackgroundRunProgress value)
        {
            if (value.HandedOff) Environment.Exit(73);
        }
    }

    internal static async Task<int> Run(string[] args)
    {
        // args: --connect-service <port> <picturesDir> <keysDir> <command> [extra] [stateDir] [localKey]
        int port = int.Parse(args[1]);
        string picturesDir = args[2];
        string keysDir = args[3];
        string command = args[4];
        string extra = args.Length > 5 ? args[5] : "";
        string stateDir = args.Length > 6 && !string.IsNullOrWhiteSpace(args[6])
            ? args[6]
            : Path.Combine(Path.GetDirectoryName(keysDir)!, "state-" + Path.GetFileName(keysDir));
        string localKey = args.Length > 7 && !string.IsNullOrWhiteSpace(args[7])
            ? args[7]
            : "win-connect-" + Path.GetFileName(keysDir);

        string address = $"http://127.0.0.1:{port}/";
        IAlbumKeys keys = OperatingSystem.IsWindows() ? new DpapiAlbumKeys(keysDir) : new MemoryAlbumKeys();
        var store = new StateStore(stateDir);

        try
        {
            using var plain = new AlbumClient(requestTimeout: TimeSpan.FromSeconds(30),
                uploadTimeout: TimeSpan.FromSeconds(60), retryDelay: TimeSpan.FromMilliseconds(100), maxRetries: 1);

            if (command == "connect")
            {
                var (connected, info) = await plain.ConnectWithCode(address, extra, "FamilyPC", keys);
                using (connected)
                {
                    Check(!string.IsNullOrWhiteSpace(connected.ConnectedMember), "missing connected member");
                    Check(!string.IsNullOrWhiteSpace(info.AlbumId), "missing albumId");
                    Console.WriteLine($"connected {connected.ConnectedMember}");
                }
                return 0;
            }

            if (command == "libraries")
            {
                var (client, dest) = await plain.OpenConnected(address, keys);
                bool owns = !ReferenceEquals(client, plain);
                try
                {
                    var libs = await client.FetchLibraries(dest.Address);
                    Console.WriteLine($"libraries {libs.Length}");
                }
                finally { if (owns) client.Dispose(); }
                return 0;
            }

            if (command is "send" or "send-locked" or "leave" or "goon")
            {
                var (client, dest) = await plain.OpenConnected(address, keys);
                bool owns = !ReferenceEquals(client, plain);
                FileStream? lockedOther = null;
                try
                {
                    int pick = int.Parse(extra);
                    if (command == "send-locked" && OperatingSystem.IsWindows())
                    {
                        string otherFile = Path.Combine(picturesDir, pick == 0 ? "sample-1.png" : "sample-0.png");
                        lockedOther = new FileStream(otherFile, FileMode.Open, FileAccess.ReadWrite, FileShare.None);
                    }
                    var library = Library.Scan(picturesDir, false);
                    var review = new Selection(library, dest);
                    var member = dest.Info.Members.First(m => !m.IsPet);
                    var day = new DateOnly(2025, 2, 1 + pick);
                    string dayText = LocalDay.Format(day);
                    var target = library.Photos.Single(p => p.Relative == $"sample-{pick}.png");
                    review.Assign(target, [member], day);

                    string srcKey = LastImport.SourceKey(library.Source, library.Root);
                    string libId = library.LibraryId(localKey);
                    var existing = store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation);
                    var state = review.ExportState(existing);

                    string? startText = null;
                    if (command == "goon")
                    {
                        var remote = await client.FetchLibraries(dest.Address);
                        var offers = state.Offers(remote, library.Source, libId, srcKey);
                        Check(offers.Length == 1, $"expected 1 library to continue, got {offers.Length}");
                        state = state.GoOnFrom(offers[0], library.Source, libId, srcKey);
                        startText = LocalDay.Format(state.NextStart(srcKey, MediaChoice.Photos, dayText, TimeZoneInfo.Utc));
                    }

                    store.Save(state);
                    var run = LastImportRun.Create(
                        read: dayText,
                        newest: dayText,
                        export: true,
                        start: startText,
                        media: MediaChoice.Photos,
                        sourceKey: srcKey,
                        photosLeftOut: library.HasUnreadableParts,
                        member: client.ConnectedMember,
                        source: library.Source,
                        libraryId: libId,
                        members: [member.Id],
                        minimum: review.Minimum);
                    store.BeginRun(dest.Address, dest.Info.AlbumId, dest.Info.Generation, run, dayText, TimeZoneInfo.Utc);

                    await client.Compare(review, localKey);
                    var outcome = await client.SendWithState(
                        review,
                        localKey,
                        store,
                        progress: null,
                        stop: default,
                        runProgress: command == "leave" ? new ExitOnHandoff() : null,
                        pollInterval: TimeSpan.FromMilliseconds(50));

                    store.FinishRun(
                        dest.Address,
                        dest.Info.AlbumId,
                        dest.Info.Generation,
                        photosLeftOut: outcome.Summary.UnresolvedFailures > 0 || outcome.Skipped.Length > 0,
                        videosLeftOut: false);

                    if (client.ConnectedMember != null && dest.Info.AlbumId != null)
                        await client.DeliverReports(dest.Address, store.ReportsFor(dest.Address, dest.Info.AlbumId));

                    if (command == "goon")
                        Console.WriteLine($"sent {outcome.Summary.Added} from {startText ?? "the beginning"}");
                    else
                        Console.WriteLine($"sent {outcome.Summary.Added} {outcome.Summary.AlreadyInAlbum} {outcome.Summary.Waiting} {outcome.Summary.Failed}");
                }
                finally
                {
                    lockedOther?.Dispose();
                    if (owns) client.Dispose();
                }
                return 0;
            }

            throw new Exception("Unknown connect-service command: " + command);
        }
        catch (ConnectProblem ex)
        {
            Console.WriteLine($"stopped {ex.Kind}");
            return 3;
        }
    }
}
