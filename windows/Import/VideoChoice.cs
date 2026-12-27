namespace OurDays.Import;

// "What to import", remembered for each album. A new import starts with both. One that was set up before the app knew
// videos stays with photos, so nobody sends videos without having chosen it.
public static class MediaChoice
{
    public const string Photos = "photos", Videos = "videos", Both = "both";
    public static string For(SavedAlbumState? saved) => saved == null ? Both : saved.Media is Videos or Both ? saved.Media : Photos;
}

// The videos to send, chosen by the same dates, labels and exclusions as the photos. Long: over ten minutes, or of a length
// that could not be read, and left out for that.
// NoLength: the file does not say how long it is, or it is packed in a ZIP part so that this cannot be read. Such a video could
// be a long one, so it is sent only together with the long ones.
public sealed record VideoChoice(Selection Review, int Long, int NoLength = 0, long NoLengthBytes = 0)
{
    public const double LongSeconds = 600;

    // Videos without names are the rule, so the album must take them, and count the people in them itself for "At least two".
    public static bool Allowed(Selection photos) => photos.AllowsUnlabelled;

    public static VideoChoice Make(Selection photos, Library videos, VideoLimits limits, bool longOnes)
    {
        var review = new Selection(videos, AlbumClient.ForVideos(photos.Album, limits)) { IncludePets = photos.IncludePets };
        foreach (var rule in review.Rules.Values)
        {
            if (!photos.Rules.TryGetValue(rule.Label, out var given)) continue;
            rule.Include = given.Include;
            rule.WithOthers = given.WithOthers;
            rule.KeepOut = given.KeepOut;
        }
        review.KeptOut = KeptOut.From(photos);          // also those who are only in photos
        review.SetTimeZone(TimeZoneInfo.FindSystemTimeZoneById(photos.DefaultTimeZoneId));
        review.SetIncludeArchived(photos.IncludeArchived);
        review.SetMinimum(photos.Minimum);
        review.SetIncludeUnlabelled(true);
        review.SetStartDate(photos.StartDate);
        if (photos.SenderChosen) review.SetSender(photos.SenderId);
        review.ApplyRules();
        var tooLong = longOnes ? [] : videos.Photos.Where(v => review.Get(v) != null && v.Seconds is not <= LongSeconds).ToArray();
        foreach (var video in tooLong) review.Remove(video);
        var noLength = tooLong.Where(v => v.Seconds == null).ToArray();
        return new(review, tooLong.Length - noLength.Length, noLength.Length, noLength.Sum(v => v.Bytes));
    }
}

// What a send would do. Ready does not hold the videos that the album had before or refused for good. Longer: the length of
// some is not known, so Seconds is too short.
public sealed record VideoPreview(int Ready, double Seconds, long Bytes, int Known, int Refused, bool Longer = false)
{
    public Photo[] Items { get; init; } = [];       // the ones that are ready
}

public sealed record ImportOutcome(SendOutcome? Photos, VideoOutcome? Videos);

// One import of photos, videos or both. Photos go first. When the album finishes them by itself, the videos do not wait for
// that, and its result is read at the end. After a stop or a lost connection, Send goes on with what is left.
public sealed class ImportRun(Selection? photos, Selection? videos, string localKey, StateStore store)
{
    private SendOutcome? photosDone;
    private bool handed;

    private sealed class Handoff(Action then) : IProgress<BackgroundRunProgress>
    {
        public void Report(BackgroundRunProgress value) { if (value.HandedOff) then(); }
    }

    public async Task<ImportOutcome> Send(
        AlbumClient client, IProgress<string>? progress, IProgress<VideoProgress>? videoProgress, IProgress<BackgroundRunProgress>? runProgress,
        CancellationToken stop, IReadOnlySet<string>? preMatched = null, IReadOnlySet<string>? disputed = null, TimeSpan? pollInterval = null,
        Action<long>? onBytesUploaded = null)
    {
        if (photos != null && photosDone == null && !handed)
        {
            if (videos == null)
                photosDone = await client.SendWithState(photos, localKey, store, progress, stop, preMatched, disputed,
                    onBytesUploaded: onBytesUploaded, runProgress: runProgress, pollInterval: pollInterval);
            else
            {
                // An earlier run is followed to its end before new photos go, so only a run of its own may be left to the album.
                bool own = store.Load(photos.Album.Address, photos.Album.Info.AlbumId, photos.Album.Info.Generation)?.Delivery == null;
                using var leave = CancellationTokenSource.CreateLinkedTokenSource(stop);
                try
                {
                    photosDone = await client.SendWithState(photos, localKey, store, progress, leave.Token, preMatched, disputed,
                        onBytesUploaded: onBytesUploaded,
                        runProgress: own ? new Handoff(() => { handed = true; leave.Cancel(); }) : null, pollInterval: pollInterval);
                }
                catch (OperationCanceledException) when (handed && !stop.IsCancellationRequested) { }
            }
        }
        var sent = videos == null ? null : await client.SendVideos(videos, localKey, store, videoProgress, stop, pollInterval, runProgress);
        if (photosDone == null && handed)
            photosDone = await client.FollowDelivery(photos!.Album.Address, store, progress, sent?.Stopped == null ? runProgress : null, stop, pollInterval);
        return new(photosDone, sent);
    }
}
