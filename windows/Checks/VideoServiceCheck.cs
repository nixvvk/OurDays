using OurDays.Import;

// Real Windows import engine sending Google Takeout photos and videos to the real loopback album.
static class VideoServiceCheck
{
    private const string LocalKey = "windows-video-service-check";

    private static void Check(bool ok, string why)
    {
        if (!ok) throw new Exception("video-service: " + why);
    }

    private static TimeZoneInfo Pacific() =>
        TimeZoneInfo.FindSystemTimeZoneById(OperatingSystem.IsWindows() ? "Pacific Standard Time" : "America/Los_Angeles");

    private static (Selection Photos, VideoChoice Videos) Prepare(string takeoutDir, Destination album, VideoLimits limits)
    {
        var photoLib = Library.Scan(takeoutDir, takeout: true);
        var videoLib = Library.Scan(takeoutDir, takeout: true, videos: true);
        var photos = new Selection(photoLib, album, videoLib);
        photos.Rules["Lia"].Include = album.Info.Members.Single(m => m.Matches("Lia"));
        photos.Rules["Oak"].KeepOut = true;
        photos.ApplyRules();
        photos.SetTimeZone(Pacific());
        Check(photos.Count == 2 && photos.Blocked == 0, $"expected 2 photos and 0 blocked, got {photos.Count} and {photos.Blocked}");

        var videos = VideoChoice.Make(photos, videoLib, limits, longOnes: false);
        Check(videos.Long == 0, $"expected 0 long videos, got {videos.Long}");
        Check(videos.Review.Count == 2 && videos.Review.Blocked == 1,
            $"expected 2 videos and 1 blocked, got {videos.Review.Count} and {videos.Review.Blocked}");
        Check(videoLib.Photos.Where(v => videos.Review.Get(v) != null)
            .All(v => !v.Relative.Contains("kept-out", StringComparison.OrdinalIgnoreCase)),
            "kept-out video must not be selected");
        return (photos, videos);
    }

    internal static async Task Run(int port, string takeoutDir, string stateDir, string mode)
    {
        string address = $"http://127.0.0.1:{port}";
        var store = new StateStore(stateDir);
        var poll = TimeSpan.FromMilliseconds(200);

        if (mode == "resume")
        {
            long stoppedAt = 0, stoppedBytes = 0;
            using (var first = new AlbumClient())
            {
                var album = await first.Connect(address);
                Check(album.Info.Album == "Seaside Family", "wrong fixture album: " + album.Info.Album);
                var offer = await first.AskVideos(album);
                Check(offer.Limits != null, "album did not advertise videos: " + offer.Unavailable);
                Check(offer.Limits!.ChunkBytes == 32 * 1024, $"unexpected test chunk size {offer.Limits.ChunkBytes}");

                var (photos, videos) = Prepare(takeoutDir, album, offer.Limits!);
                var preview = await first.PreviewVideos(videos.Review, LocalKey, store);
                Check(preview is { Ready: 2, Known: 0, Refused: 0 },
                    $"expected 2 ready videos in preview, got ready={preview.Ready} known={preview.Known} refused={preview.Refused}");

                using var cts = new CancellationTokenSource();
                var stopMidVideo = new SynchronousProgress<VideoProgress>(p =>
                {
                    if (p.Step == VideoStep.Sending && p.Sent > 0 && p.Sent < p.Bytes && !cts.IsCancellationRequested)
                    {
                        stoppedAt = p.Sent;
                        stoppedBytes = p.Bytes;
                        cts.Cancel();
                    }
                });

                bool cancelled = false;
                try
                {
                    await new ImportRun(photos, videos.Review, LocalKey, store)
                        .Send(first, null, stopMidVideo, null, cts.Token, pollInterval: poll);
                }
                catch (OperationCanceledException)
                {
                    cancelled = true;
                }
                Check(cancelled && stoppedAt > 0 && stoppedAt < stoppedBytes,
                    $"expected mid-video cancel with 0 < offset < size, got cancelled={cancelled} offset={stoppedAt}/{stoppedBytes}");
                Check(Directory.GetFiles(stateDir, "videos-*.json").Length == 1, "video checkpoint was not persisted on disk");
            }

            // Reopen with a fresh client and verify the interrupted video continues from the saved offset.
            using (var resumed = new AlbumClient())
            {
                var album = await resumed.Connect(address);
                var offer = await resumed.AskVideos(album);
                Check(offer.Limits != null, "album stopped advertising videos before resume");
                var (photos, videos) = Prepare(takeoutDir, album, offer.Limits!);

                long? firstResumedSent = null;
                var watchResume = new SynchronousProgress<VideoProgress>(p =>
                {
                    if (p.Step == VideoStep.Sending && p.Item == 1 && firstResumedSent == null)
                        firstResumedSent = p.Sent;
                });

                var outcome = await new ImportRun(photos, videos.Review, LocalKey, store)
                    .Send(resumed, null, watchResume, null, default, pollInterval: poll);

                Check(firstResumedSent is > 0 && firstResumedSent >= stoppedAt,
                    $"resumed video restarted instead of continuing: stoppedAt={stoppedAt}, firstResumedSent={firstResumedSent}");
                Check(outcome.Photos != null && outcome.Photos.Summary.Waiting == 0 && outcome.Photos.Summary.Failed == 0
                    && outcome.Photos.Summary.Added + outcome.Photos.Summary.AlreadyInAlbum >= 2,
                    $"unexpected resumed photo summary: {outcome.Photos?.Summary}");
                Check(outcome.Videos != null && outcome.Videos.Stopped == null && outcome.Videos.Skipped.Length == 0
                    && outcome.Videos.Summary == new Summary(1, 0, 1, 0),
                    $"expected 1 added and 1 waiting video, got summary={outcome.Videos?.Summary} stopped={outcome.Videos?.Stopped} skipped={outcome.Videos?.Skipped.Length}");
                Check(Directory.GetFiles(stateDir, "videos-*.json").Length == 0, "video checkpoint remained after completion");
            }
            Console.WriteLine($"Windows video import interrupted at {stoppedAt}/{stoppedBytes} bytes and resumed cleanly.");
            return;
        }

        if (mode == "repeat")
        {
            using var second = new AlbumClient();
            var album = await second.Connect(address);
            var offer = await second.AskVideos(album);
            Check(offer.Limits != null, "album did not advertise videos on repeat");
            var (photos, videos) = Prepare(takeoutDir, album, offer.Limits!);

            var preview = await second.PreviewVideos(videos.Review, LocalKey, store);
            Check(preview is { Ready: 0, Known: 2, Refused: 0 },
                $"expected 0 ready and 2 known videos on repeat preview, got ready={preview.Ready} known={preview.Known} refused={preview.Refused}");

            bool sentAnyVideo = false;
            var watchRepeat = new SynchronousProgress<VideoProgress>(p =>
            {
                if (p.Step == VideoStep.Sending) sentAnyVideo = true;
            });

            var outcome = await new ImportRun(photos, videos.Review, LocalKey, store)
                .Send(second, null, watchRepeat, null, default, pollInterval: poll);

            Check(!sentAnyVideo, "second run sent video bytes");
            Check(outcome.Photos?.Summary == new Summary(0, 2, 0, 0), $"unexpected repeat photo summary: {outcome.Photos?.Summary}");
            Check(outcome.Videos != null && outcome.Videos.Stopped == null && outcome.Videos.Skipped.Length == 0
                && outcome.Videos.Summary == new Summary(0, 2, 0, 0),
                $"unexpected repeat video summary: {outcome.Videos?.Summary}");
            Console.WriteLine("Second run sent nothing (2 photos and 2 videos already known).");
            return;
        }

        throw new ArgumentException("Unknown video-service mode: " + mode);
    }
}
