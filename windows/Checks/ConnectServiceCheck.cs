using OurDays.Import;
using static CheckHelpers;

/// Real-album end-to-end driver for windows/check_service.py (--connect-service).
/// Mirrors scripts/check-connect.py for Step 1 using real Windows DPAPI key storage and pinned TLS.
static class ConnectServiceCheck
{
    internal static async Task<int> Run(string[] args)
    {
        // args: --connect-service <port> <picturesDir> <keysDir> <command> [extra]
        int port = int.Parse(args[1]);
        string picturesDir = args[2];
        string keysDir = args[3];
        string command = args[4];
        string extra = args.Length > 5 ? args[5] : "";

        string address = $"http://127.0.0.1:{port}/";
        IAlbumKeys keys = OperatingSystem.IsWindows() ? new DpapiAlbumKeys(keysDir) : new MemoryAlbumKeys();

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

            if (command == "send")
            {
                var (client, dest) = await plain.OpenConnected(address, keys);
                bool owns = !ReferenceEquals(client, plain);
                try
                {
                    var library = Library.Scan(picturesDir, false);
                    var review = new Selection(library, dest);
                    var member = dest.Info.Members[0];
                    int pick = int.Parse(extra);
                    var target = library.Photos.Single(p => p.Relative == $"sample-{pick}.png");
                    review.Assign(target, [member], new DateOnly(2025, 2, 5));
                    await client.Compare(review, "win-connect");
                    var summary = await client.Send(review, "win-connect", null, default);
                    Console.WriteLine($"sent {summary.Added} {summary.AlreadyInAlbum} {summary.Waiting} {summary.Failed}");
                }
                finally
                {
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
