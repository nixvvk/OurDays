using System.Globalization;
using System.Net;
using System.Net.Http.Headers;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace OurDays.Import;

// What the album says about videos (album/IMPORT.md, "Videos"). FileTime and KeepOut: it knows these fields. An older album refuses them.
public sealed record VideoLimits(int Version, long MaxBytes, int MaxBatch, int ChunkBytes, long FreeBytes, string[] Formats, bool FileTime = false, bool KeepOut = false);

// Without limits the album takes no videos now. Unavailable is its own sentence about the reason, when it gave one.
public sealed record VideoOffer(VideoLimits? Limits, string? Unavailable = null);

// Whom the album must rule out before it adds a video by itself. Others: somebody it may not know.
public sealed record KeptOut(string[] Members, bool Others)
{
    public string Key => string.Join(' ', Members) + (Others ? " +" : "");

    // Nothing when nobody was asked, as in a folder without labels. The album then asks an administrator. Only the name of a
    // label is known, and somebody else can have the name of a member, so a match counts as both.
    public static KeptOut? From(Selection photos)
    {
        var rules = photos.Rules.Values;
        if (!rules.Any(r => r.KeepOut || r.Include != null)) return null;
        var members = photos.Album.Info.Members;
        var found = rules.Where(r => r.KeepOut).Select(r => members.Where(m => m.Matches(r.Label)).ToArray())
            .Where(m => m.Length == 0 || m.Any(one => !one.IsPet)).ToArray();
        return new([.. found.SelectMany(m => m).Where(m => !m.IsPet).Select(m => m.Id).Distinct().Order(StringComparer.Ordinal)], found.Length > 0);
    }
}

public enum VideoStep { Checking, Preparing, Sending, Waiting, Finishing }

// Item of Total videos; Sent of Bytes of this one. Waiting: the connection is lost and the next try comes by itself.
public sealed record VideoProgress(VideoStep Step, int Item, int Total, long Sent = 0, long Bytes = 0);

// Stopped: why no more videos were sent now, for example because the album has no space. The rest waits for the next time.
public sealed record VideoOutcome(Summary Summary, SkippedFile[] Skipped, string? Stopped = null, string? Warning = null);

// A batch holds one video. So a video that needs long checks, or that the album cannot use, holds up no other.
public sealed partial class AlbumClient
{
    private const int LargestPiece = 8 * 1024 * 1024;

    private sealed record VideoInfo(VideoLimits? Video = null, string? VideoUnavailable = null);
    private sealed record RefusedItem(string Id, string Reason);
    private sealed record KnownVideos(string[] Known, string[]? Older = null, RefusedItem[]? Refused = null);
    private sealed record VideoReply(string? Video = null, string? State = null, long? Offset = null, string? Code = null, string? Error = null);
    private sealed record VideoFile(string Id, string Status, string? Code = null);
    private sealed record VideoBatch(VideoFile[] Files);
    private sealed class VideosStopped(string message) : Exception(message);
    private sealed class StartAgain(bool sameClient) : Exception
    {
        public bool SameClient { get; } = sameClient;
    }
    private sealed class SkipVideo(SkipReason reason) : Exception
    {
        public SkipReason Reason { get; } = reason;
    }

    public async Task<VideoOffer> AskVideos(Destination album, CancellationToken stop = default)
    {
        var info = await CheckedRequest<VideoInfo>(new(album.Address, "api/import/info"), null, HttpStatusCode.OK, stop).ConfigureAwait(false);
        return info.Video is { Version: 1, MaxBytes: > 0, ChunkBytes: > 0, MaxBatch: > 0, Formats.Length: > 0 } limits
            ? new(limits) : new(null, info.VideoUnavailable);
    }

    // The album as the choices for videos see it: its limits and formats for videos in the place of those for photos.
    public static Destination ForVideos(Destination album, VideoLimits limits) => album with
    {
        Limits = album.Limits with { MaxFileBytes = limits.MaxBytes, MaxBatch = 1, Formats = [.. limits.Formats.Select(f => f.ToUpperInvariant())] }
    };

    public async Task<VideoOutcome> SendVideos(
        Selection review, string localKey, StateStore store, IProgress<VideoProgress>? progress = null,
        CancellationToken stop = default, TimeSpan? pollInterval = null, IProgress<BackgroundRunProgress>? runProgress = null)
    {
        var library = review.Library;
        if (!library.VideosOnly) throw new ArgumentException("Scan the folder for videos first.");
        if (library.IncompleteTakeout)
            throw new ImportProblem("Part of this Google Takeout export could not be read. Restore it and scan again. Nothing was sent.");
        if (!Directory.Exists(library.Root)) throw FolderGone();
        var chosen = review.Reviewed();
        progress?.Report(new(VideoStep.Checking, 0, chosen.Length));
        var skipped = await Task.Run(() =>
        {
            library.CheckNothingLost(stop);
            return library.ChangedFiles(chosen, stop);
        }, stop).ConfigureAwait(false);
        if (!Directory.Exists(library.Root)) throw FolderGone();
        // Keep only original approvals. A rescan cannot add a file or replace its labels.
        var excluded = skipped.Select(file => file.Relative).ToHashSet(StringComparer.OrdinalIgnoreCase);
        chosen = chosen.Where(c => !excluded.Contains(c.Photo.Relative)).ToArray();

        var album = await Connect(review.Album.Address.AbsoluteUri, stop).ConfigureAwait(false);
        var offer = await AskVideos(album, stop).ConfigureAwait(false);
        if (offer.Limits is not { } limits)
            throw new ImportProblem(offer.Unavailable ?? "This album does not take videos now. Update it, or send only photos.");
        if (!SameAlbumDestination(album with { Limits = review.Album.Limits }, review.Album))
            throw new ImportProblem("The album or its members changed. Reconnect and review your choices.");
        if (chosen.Any(c => c.Recognize) && !album.Info.UnlabelledImport)
            throw new ImportProblem("Update the album server to import videos without names. No videos sent.");
        if (review.BatchMinimum != null && !album.Info.MinimumMembers && chosen.Any(c => c.Recognize)) throw Selection.NeedsMinimum();

        var sender = new VideoSender(this, album, limits, review, library.LibraryId(localKey), store, progress, pollInterval ?? TimeSpan.FromSeconds(2), stop);
        return await sender.Run(chosen, skipped, runProgress).ConfigureAwait(false);
    }

    // Asks only for what the album had before. Nothing is sent.
    public async Task<VideoPreview> PreviewVideos(
        Selection review, string localKey, StateStore store, IProgress<VideoProgress>? progress = null, CancellationToken stop = default)
    {
        if (review.Count == 0) return new(0, 0, 0, 0, 0);
        var limits = new VideoLimits(1, review.Album.Limits.MaxFileBytes, 1, 1, 0, review.Album.Limits.Formats);
        var sender = new VideoSender(this, review.Album, limits, review, review.Library.LibraryId(localKey), store, progress, TimeSpan.Zero, stop);
        return await sender.Look(review.Reviewed()).ConfigureAwait(false);
    }

    private static ImportProblem FolderGone() =>
        new("The chosen folder is no longer available. Reconnect the drive or check the folder, then try again.");

    private sealed class VideoSender(
        AlbumClient client, Destination album, VideoLimits limits, Selection review, string libraryId, StateStore store,
        IProgress<VideoProgress>? progress, TimeSpan pollInterval, CancellationToken stop)
    {
        private readonly Uri url = album.Address;
        private readonly string source = review.Library.Source;
        private readonly int? minimum = album.Info.MinimumMembers ? review.BatchMinimum : null;
        private readonly KeptOut? keptOut = limits.KeepOut ? review.KeptOut : null;
        private SavedVideos saved = store.LoadVideos(album, libraryId);
        private VideoProgress at = new(VideoStep.Checking, 0, 0);
        private byte[] buffer = [];

        private void Report(VideoStep step, long sent = 0, long bytes = 0) =>
            progress?.Report(at = at with { Step = step, Sent = sent, Bytes = bytes });

        private void Save(SavedVideos next) => store.SaveVideos(saved = next);

        private void Save(SavedVideo item) =>
            Save(saved with { Transfers = [.. saved.Transfers.Where(t => t.Id != item.Id), item] });

        private void Forget(SavedVideo item, SavedDelivery? delivery = null) =>
            Save(saved with { Transfers = [.. saved.Transfers.Where(t => t.Id != item.Id)], Delivery = delivery ?? saved.Delivery });

        public async Task<VideoOutcome> Run(Choice[] chosen, List<SkippedFile> skipped, IProgress<BackgroundRunProgress>? runProgress)
        {
            var total = new Summary(0, 0, 0, 0);
            string? stopped = null, warning = null;
            at = at with { Total = chosen.Length };
            await ReadRun().ConfigureAwait(false);
            if (saved.Delivery is { Sealed: true })
            {
                (total, warning) = await Follow(null).ConfigureAwait(false);        // not the end: more videos can follow
            }

            var items = Items(chosen);
            var (known, refused) = await Known(items).ConfigureAwait(false);
            await GiveUp(items, known).ConfigureAwait(false);
            for (int n = 0; n < items.Length; n++)
            {
                stop.ThrowIfCancellationRequested();
                var item = items[n];
                at = at with { Item = n + 1 };
                if (saved.Delivery?.Sent.Any(s => s.ChoiceSignature == item.Id && s.Revision == item.Choice.Photo.Revision) == true) continue;
                if (known.Contains(item.Id)) { total = total with { AlreadyInAlbum = total.AlreadyInAlbum + 1 }; continue; }
                if (refused.Contains(item.Id)) { total = total with { Failed = total.Failed + 1, Refused = total.Refused + 1 }; continue; }
                try
                {
                    if (await Deliver(item).ConfigureAwait(false) is { } result) total = total.Plus(result);
                }
                catch (SkipVideo skip) { skipped.Add(new(item.Choice.Photo.Relative, skip.Reason)); }
                catch (VideosStopped reason) { stopped = reason.Message; break; }
            }

            if (saved.Delivery is not { Sent.Length: > 0 }) return new(total, [.. skipped], stopped, warning);
            var (after, late) = await Follow(stopped == null ? runProgress : null, reportOnSeal: stopped == null,
                extraLeftOut: skipped.Count > 0 || total.UnresolvedFailures > 0 || stopped != null).ConfigureAwait(false);
            return new(total.Plus(after), [.. skipped], stopped, late ?? warning);
        }

        private Item[] Items(Choice[] chosen) =>
            [.. chosen.Select(c => new Item(c, Library.Digest(libraryId + "\n" + c.Photo.Relative), review.DateHint(c.Photo)))];

        public async Task<VideoPreview> Look(Choice[] chosen)
        {
            var items = Items(chosen);
            var (known, refused) = await Known(items).ConfigureAwait(false);
            var ready = items.Where(i => !known.Contains(i.Id) && !refused.Contains(i.Id)).Select(i => i.Choice.Photo).ToArray();
            return new(ready.Length, ready.Sum(v => v.Seconds ?? 0), ready.Sum(v => v.Bytes), known.Count, refused.Except(known).Count(), ready.Any(v => v.Seconds == null)) { Items = ready };
        }

        // Ask the album which of these it had before. A newer file in the same place is sent, because it can be another
        // video: a camera that starts counting again. An exact copy costs no upload.
        private async Task<(HashSet<string> Known, HashSet<string> Refused)> Known(Item[] items)
        {
            var known = new HashSet<string>(StringComparer.Ordinal);
            var refused = new HashSet<string>(StringComparer.Ordinal);
            foreach (var part in items.Chunk(2000))
            {
                var photos = part.Select(i => new { id = i.Id, rev = i.Choice.Photo.Revision });
                var reply = await Post<KnownVideos>("api/import/known", new { source, library = libraryId, photos }, HttpStatusCode.OK).ConfigureAwait(false);
                string[] older = reply.Older ?? [], never = [.. (reply.Refused ?? []).Select(r => r.Id)];
                if (reply.Known.Concat(older).Concat(never).Except(part.Select(i => i.Id)).Any()) throw Unexpected();
                known.UnionWith(reply.Known);
                refused.UnionWith(never);
            }
            return (known, refused);
        }

        // A video that was on its way and is no longer chosen, or has changed since: the album can delete its part. The rule for
        // two people and the people to keep out belong to the batch, so after a change of them a video starts again.
        private async Task GiveUp(Item[] items, HashSet<string> known)
        {
            foreach (var old in saved.Transfers)
            {
                if (items.Any(i => i.Id == old.Id && i.Choice.Photo.Revision == old.Revision && i.Choice.Photo.Bytes == old.Bytes)
                    && old.MinimumMembers == minimum && old.KeptOut == keptOut?.Key && !known.Contains(old.Id)) continue;
                if (old is { Batch: { } batch, Video: { } video, Sent: false })
                    await Ask($"api/import/batches/{batch}/videos/{video}/cancel", () => Body(new { })).ConfigureAwait(false);
                Forget(old);
            }
        }

        // What became of the last run. The app can have been closed between an answer of the album and its own note of it.
        private async Task ReadRun()
        {
            if (saved.Delivery is not { Sealed: false } run) return;
            foreach (var item in saved.Transfers.Where(t => t is { Sent: true, Batch: not null }))
                if (await client.LookupQueuedBatchAccepted(url, run.Run, item.Batch!, null, stop).ConfigureAwait(false) == 1) Queued(item);
            if (saved.Delivery is not { Sent.Length: > 0 } delivery) return;
            string? state = await client.ProbeServerRunState(url, delivery.Run, delivery.Sent.Length, album.Info.ProcessingProgress, null, stop).ConfigureAwait(false);
            if (state == null) Save(saved with { Delivery = null });
            else if (state != "receiving") Save(saved with { Delivery = delivery with { Sealed = true } });
        }

        // The album names a video by its client id. The id of the library stays beside it, so it is not sent twice.
        private void Queued(SavedVideo item) =>
            Forget(item, AppendBatchToDelivery(saved.Delivery!, item.Batch!, [(item.Client, item.Revision, item.Id)]));

        private async Task<(Summary Summary, string? Warning)> Follow(
            IProgress<BackgroundRunProgress>? runProgress, bool reportOnSeal = false, bool extraLeftOut = false)
        {
            Report(VideoStep.Finishing);
            return await client.FollowDeliveryCore(url, album.Info.ProcessingProgress, saved.Delivery!, [],
                next => Save(saved with { Delivery = next }), null, runProgress, stop, pollInterval,
                reportOnSeal ? d => client.OnSealed(url, store, d, null, stop, videos: true, extraLeftOut: extraLeftOut) : null).ConfigureAwait(false);
        }

        // The result, or nothing when the album goes on with this video by itself.
        private async Task<Summary?> Deliver(Item item)
        {
            var photo = item.Choice.Photo;
            var video = saved.Transfers.FirstOrDefault(t => t.Id == item.Id);
            using var file = new VideoSource(photo, review.Library.Root, stop);
            if (video == null)
            {
                Report(VideoStep.Preparing, 0, photo.Bytes);
                var (sha, seconds) = await file.Describe().ConfigureAwait(false);
                video = new(item.Id, photo.Revision, photo.Bytes, NewClient(), sha, seconds, MinimumMembers: minimum, KeptOut: keptOut?.Key);
                Save(video);
            }
            for (int attempt = 0; ; attempt++)
            {
                try
                {
                    if (video.Batch == null)
                    {
                        var fields = new Dictionary<string, object?> { ["source"] = source, ["library"] = libraryId, ["media"] = "video" };
                        if (album.Info.RecordsSenders && !string.IsNullOrWhiteSpace(review.SenderId)) fields["sender"] = review.SenderId;
                        if (minimum != null) fields["minimumMembers"] = minimum;
                        if (keptOut != null) fields["keepOut"] = keptOut.Members;
                        if (keptOut is { Others: true }) fields["keepOutOthers"] = true;
                        var batch = await Post<Batch>("api/import/batches", fields, HttpStatusCode.Created).ConfigureAwait(false);
                        if (!Hex(batch.Id)) throw Unexpected();
                        Save(video = video with { Batch = batch.Id });
                    }
                    if (!video.Sent)
                    {
                        video = await Send(item, video, file).ConfigureAwait(false);
                        Save(video = video with { Sent = true });
                    }
                    Report(VideoStep.Finishing, photo.Bytes, photo.Bytes);
                    var result = await Hand(item, video).ConfigureAwait(false);
                    if (result != null) Forget(video);
                    return result;
                }
                catch (StartAgain again) when (attempt < 2)
                {
                    // The transfer expired or its bytes were lost. A new one starts from zero.
                    video = again.SameClient ? video with { Video = null, Sent = false }
                        : video with { Client = NewClient(), Batch = null, Video = null, Sent = false };
                    Save(video);
                }
                catch (StartAgain) { throw new ImportProblem("The album could not keep a video. Check its disk and try again."); }
                catch (SkipVideo skip) when (skip.Reason == SkipReason.TooLarge) { Forget(video); throw; }
            }
        }

        private static string NewClient() => "v-" + Guid.NewGuid().ToString("N");
        private static bool Hex(string? id) => id != null && Regex.IsMatch(id, @"\A[a-f0-9]{32}\z");

        private async Task<SavedVideo> Send(Item item, SavedVideo video, VideoSource file)
        {
            var photo = item.Choice.Photo;
            string path = $"api/import/batches/{video.Batch}/videos";
            var fields = new Dictionary<string, object?>
            {
                ["client"] = video.Client, ["name"] = video.Client + photo.Extension, ["size"] = video.Bytes, ["sha256"] = video.Sha256,
                ["id"] = item.Id, ["rev"] = video.Revision
            };
            if (item.DateHint is { } taken) fields["taken"] = taken;
            // The last change of the file is a guess. In a Takeout it is the time of the export, which says nothing.
            else if (limits.FileTime && !review.Library.IsTakeout && photo.Modified > DateTime.UnixEpoch)
                fields["fileTime"] = new DateTimeOffset(photo.Modified).ToLocalTime().ToString("yyyy-MM-dd'T'HH:mm:sszzz", CultureInfo.InvariantCulture);
            if (photo.Data.Location is { } location) fields["location"] = location;
            if (video.Seconds is { } seconds) fields["seconds"] = seconds;

            async Task<VideoReply> Start()
            {
                var (status, reply) = await Ask(path, () => Body(fields)).ConfigureAwait(false);
                if (status is not (HttpStatusCode.OK or HttpStatusCode.Created)) throw await Refusal(status, reply).ConfigureAwait(false);
                if (!Hex(reply.Video) || reply.State is not ("receiving" or "received")
                    || (reply.State == "receiving" && (reply.Offset is not { } o || o < 0 || o >= video.Bytes))) throw Unexpected();
                return reply;
            }

            var answer = await Start().ConfigureAwait(false);
            Save(video = video with { Video = answer.Video });
            if (answer.State == "received") return video;
            long offset = answer.Offset!.Value;
            int corrections = 0, most = (int)Math.Min(limits.ChunkBytes, LargestPiece);
            if (buffer.Length < most) buffer = new byte[most];
            while (true)
            {
                Report(VideoStep.Sending, offset, video.Bytes);
                int length = (int)Math.Min(most, video.Bytes - offset);
                await file.Read(offset, buffer.AsMemory(0, length)).ConfigureAwait(false);
                long from = offset;
                var (status, reply) = await Ask($"{path}/{video.Video}/bytes", () =>
                {
                    var piece = new ByteArrayContent(buffer, 0, length);
                    piece.Headers.ContentType = new MediaTypeHeaderValue("application/octet-stream");
                    piece.Headers.ContentRange = new ContentRangeHeaderValue(from, from + length - 1, video.Bytes);
                    return piece;
                }).ConfigureAwait(false);
                if (status == HttpStatusCode.Accepted && reply is { State: "received" } && offset + length == video.Bytes) return video;
                if (status == HttpStatusCode.Accepted && reply is { State: "receiving" } && reply.Offset == offset + length && reply.Offset < video.Bytes)
                {
                    offset = reply.Offset.Value;
                    corrections = 0;
                }
                else if (status == HttpStatusCode.Conflict && reply is { Code: "offset", Offset: >= 0 } && reply.Offset <= video.Bytes && ++corrections <= 8)
                {
                    // An answer was lost, or a piece came twice. The album knows where to go on.
                    offset = reply.Offset.Value;
                    if (offset == video.Bytes)
                    {
                        if ((await Start().ConfigureAwait(false)).State != "received") throw Unexpected();
                        return video;
                    }
                }
                else throw status == HttpStatusCode.Accepted ? Unexpected() : await Refusal(status, reply).ConfigureAwait(false);
            }
        }

        // With background import the album finishes by itself, and the next video can start. Otherwise wait for its checks.
        private async Task<Summary?> Hand(Item item, SavedVideo video)
        {
            Item named = item with { Id = video.Client };
            var photos = BuildFinishPhotos([named], null);
            if (album.Info.BackgroundImport)
            {
                if (saved.Delivery == null)
                    Save(saved with { Delivery = new(Guid.NewGuid().ToString("N"), source, libraryId, review.Library.Root, [], []) });
                var receipt = await Post<QueueReceipt>($"api/import/batches/{video.Batch}/queue", new { run = saved.Delivery!.Run, photos }, HttpStatusCode.Accepted, mayBeGone: true).ConfigureAwait(false);
                if (receipt.Accepted != 1) throw Unexpected();
                Queued(video);
                return null;
            }
            while (true)
            {
                var batch = await Patient(() => client.Request<VideoBatch>(new(url, $"api/uploads/batches/{video.Batch}"), null, HttpStatusCode.OK, stop), mayBeGone: true).ConfigureAwait(false);
                if (batch.Files is not [{ } file] || file.Id != video.Client) throw Unexpected();
                if (file.Status == "error" && file.Code is "checksum" or "storage") throw new StartAgain(sameClient: true);
                if (file.Status is "receiving") throw new StartAgain(sameClient: true);
                if (file.Status is not ("received" or "queued" or "processing")) break;
                await Task.Delay(pollInterval, stop).ConfigureAwait(false);
            }
            var result = await Post<Summary>($"api/import/batches/{video.Batch}/finish", new { photos }, HttpStatusCode.OK, mayBeGone: true).ConfigureAwait(false);
            if (new[] { result.Added, result.AlreadyInAlbum, result.Waiting, result.Failed }.Order().ToArray() is not [0, 0, 0, 1]) throw Unexpected();
            return result with { Refused = 0 };
        }

        private async Task<Exception> Refusal(HttpStatusCode status, VideoReply reply)
        {
            if (status == HttpStatusCode.NotFound) return new StartAgain(sameClient: false);
            switch (reply.Code)
            {
                case "changed": return new StartAgain(sameClient: false);
                case "size": return new SkipVideo(SkipReason.TooLarge);
                case "space": return new VideosStopped(reply.Error ?? "The album has no space for more videos. Free some space and try again.");
                case "off":
                    var offer = await client.AskVideos(album, stop).ConfigureAwait(false);
                    return new VideosStopped(offer.Unavailable ?? reply.Error ?? "This album does not take videos now.");
                default: return reply.Error is { Length: > 0 } text ? new ImportProblem(text) : Unexpected();
            }
        }

        private async Task<T> Post<T>(string path, object body, HttpStatusCode expected, bool mayBeGone = false) =>
            await Patient(() => client.Request<T>(new(url, path), Body(body), expected, stop), mayBeGone).ConfigureAwait(false);

        private Task<(HttpStatusCode Status, VideoReply Reply)> Ask(string path, Func<HttpContent> content) =>
            Patient(() => client.Exchange(new(url, path), content(), stop));

        // A long video outlives a lost connection. Wait 5, 10, 20, 40 and then 60 seconds, until it is back or the person stops.
        private async Task<T> Patient<T>(Func<Task<T>> action, bool mayBeGone = false)
        {
            for (int n = 0; ; n++)
            {
                try { return await action().ConfigureAwait(false); }
                catch (StatusProblem problem) when (mayBeGone && problem.Code == HttpStatusCode.NotFound) { throw new StartAgain(sameClient: false); }
                catch (StatusProblem problem) when (!IsTransientStatus(problem.Code)) { throw new ImportProblem(problem.Message); }
                catch (Exception ex) when (IsTransientProblem(ex, stop))
                {
                    var before = at;
                    Report(VideoStep.Waiting, at.Sent, at.Bytes);
                    await Task.Delay(client.retryDelay * Math.Min(30, 2.5 * (1 << Math.Min(n, 4))), stop).ConfigureAwait(false);
                    progress?.Report(at = before);
                }
            }
        }
    }

    // One call whose refusals have a code to act on.
    private async Task<(HttpStatusCode Status, VideoReply Reply)> Exchange(Uri url, HttpContent body, CancellationToken stop)
    {
        using var request = new HttpRequestMessage(HttpMethod.Post, url) { Content = body };
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(stop);
        deadline.CancelAfter(body is ByteArrayContent and not StringContent ? uploadTimeout : requestTimeout);
        using var response = await http.SendAsync(request, deadline.Token).ConfigureAwait(false);
        if ((int)response.StatusCode is >= 300 and < 400)
            throw new ImportProblem("The album redirected the request. Enter the final address directly.");
        if (IsTransientStatus(response.StatusCode)) throw new StatusProblem(response.StatusCode, "The album is not ready.");
        try
        {
            var reply = JsonSerializer.Deserialize<VideoReply>(await response.Content.ReadAsByteArrayAsync(deadline.Token).ConfigureAwait(false), Json) ?? throw Unexpected();
            if (response.StatusCode == HttpStatusCode.BadRequest && reply is { Code: null, Error: { } text } && text.Contains("Upload interrupted", StringComparison.OrdinalIgnoreCase))
                throw new HttpRequestException(text);
            return (response.StatusCode, reply);
        }
        catch (JsonException) { throw Unexpected(); }
    }

    // The bytes of one video. A video in a ZIP part is unpacked to a temporary file, which goes when this closes.
    private sealed class VideoSource(Photo photo, string root, CancellationToken stop) : IDisposable
    {
        private FileStream? file;

        public void Dispose() => file?.Dispose();

        public async Task<(string Sha256, double? Seconds)> Describe() => await Guard(async () =>
        {
            file ??= await Open().ConfigureAwait(false);
            file.Position = 0;
            double? seconds = Movie.Read(file, photo.Extension).Seconds;
            file.Position = 0;
            string sha = photo.Sha256 ?? Convert.ToHexString(await SHA256.HashDataAsync(file, stop).ConfigureAwait(false)).ToLowerInvariant();
            return (sha, seconds);
        }).ConfigureAwait(false);

        public Task<bool> Read(long offset, Memory<byte> piece) => Guard(async () =>
        {
            file ??= await Open().ConfigureAwait(false);
            file.Position = offset;
            await file.ReadExactlyAsync(piece, stop).ConfigureAwait(false);
            return true;
        });

        private async Task<FileStream> Open()
        {
            if (photo.Archive is not { Pool: { } pool } zip) return photo.Open();
            var disk = new DriveInfo(Path.GetFullPath(Path.GetTempPath()));
            if (disk.AvailableFreeSpace < photo.Bytes + 200_000_000)
                throw new VideosStopped($"This PC needs {(photo.Bytes + 200_000_000) / 1e9:0.0} GB of free space to unpack the next video. Free some space and try again.");
            return await Task.Run(() => pool.ExtractToTransientFile(zip, photo.Bytes, photo.Extension, stop), stop).ConfigureAwait(false);
        }

        // One file that cannot be read is skipped and named. A folder that is gone stops everything.
        private async Task<T> Guard<T>(Func<Task<T>> action)
        {
            for (int n = 0; ; n++)
            {
                try { return await action().ConfigureAwait(false); }
                catch (IOException ex) when (n == 0 && ex is not (FileNotFoundException or DirectoryNotFoundException) && Directory.Exists(root))
                {
                    // Another program can hold the file for a moment.
                    file?.Dispose();
                    file = null;
                    await Task.Delay(1000, stop).ConfigureAwait(false);
                }
                catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or UnreadablePhotoException or InvalidDataException
                    || (ex is ImportProblem && ex.Message == Library.Changed().Message))
                {
                    if (!Directory.Exists(root)) throw FolderGone();
                    bool there = File.Exists(photo.Archive?.ArchivePath ?? photo.PathName);
                    throw new SkipVideo(!there ? SkipReason.Missing : ex switch
                    {
                        ImportProblem => SkipReason.Changed,
                        IOException => SkipReason.FileInUse,
                        _ => SkipReason.Unreadable
                    });
                }
            }
        }
    }
}
