using System.Net;
using System.Net.Http.Headers;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace OurDays.Import;

/// `Refused` is part of `Failed`: files of which the album had this very edit before and can never use it.
public record Summary(int Added, int AlreadyInAlbum, int Waiting, int Failed, int Refused = 0)
{
    public int UnresolvedFailures => Math.Max(0, Failed - Refused);
    internal Summary Plus(Summary next) => new(Added + next.Added, AlreadyInAlbum + next.AlreadyInAlbum,
        Waiting + next.Waiting, Failed + next.Failed, Refused + next.Refused);
}

public sealed record ProcessingStage(string Module, int Done, int Total, bool Active, bool Failed)
{
    public string Label(bool ukrainian = false) => Module switch
    {
        "documents" => ukrainian ? "Документи й знімки екрана" : "Documents and screenshots",
        "nudity" or "privacy" => ukrainian ? "Приватність" : "Privacy",
        "faces" => ukrainian ? "Розпізнавання облич" : "Face recognition",
        "series" => ukrainian ? "Схожі фото" : "Similar photos",
        "covers" => ukrainian ? "Обкладинки подій" : "Event covers",
        "video" => ukrainian ? "Відео" : "Videos",
        _ => Module
    };
}

public sealed record BackgroundRunProgress(
    string State,
    bool HandedOff,
    bool TrackingProcessing,
    int Total,
    int Checked,
    int Added,
    int AlreadyInAlbum,
    int Waiting,
    int Failed,
    int Blocked,
    int? SecondsRemaining,
    IReadOnlyList<ProcessingStage> Stages);

public sealed record NewMemberProposal(string Name, string Kind, string Group, string SourceKey)
{
    public static NewMemberProposal Create(string rawName, string kind, string? group, string libraryScope, string cardKey)
    {
        if (rawName == null || rawName.Any(c => char.IsControl(c) || c is '<' or '>' or ','))
            throw new ImportProblem("Each new member needs a unique name of up to 40 characters without commas or < >.");
        string cleanName = string.Join(' ', rawName.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries));
        if (cleanName.Length == 0 || cleanName.EnumerateRunes().Count() > 40)
            throw new ImportProblem("Each new member needs a unique name of up to 40 characters without commas or < >.");
        if (kind is not ("person" or "pet"))
            throw new ImportProblem("Choose person or pet for each new member.");
        string normalizedGroup = kind == "pet"
            ? (string.IsNullOrWhiteSpace(group) ? "pets" : group.Trim().ToLowerInvariant())
            : (string.IsNullOrWhiteSpace(group) ? "family" : group.Trim().ToLowerInvariant());
        if (kind == "pet" ? normalizedGroup != "pets" : normalizedGroup is not ("family" or "relatives" or "friends"))
            throw new ImportProblem("Choose a valid group for each new member.");
        if (string.IsNullOrWhiteSpace(libraryScope) || string.IsNullOrWhiteSpace(cardKey))
            throw new ImportProblem("Each new member needs a valid source key.");
        string sourceKey = Library.Digest(libraryScope + "\0" + cardKey).ToLowerInvariant();
        return new NewMemberProposal(cleanName, kind, normalizedGroup, sourceKey);
    }
}

public sealed record ExactHashedItem(Choice Choice, string Id, string Sha);
public sealed record ExactPlannedRow(string Id, string[] Members, bool Link);
public sealed record ExactPageApply(string Token, string[] Refs, int PhotoCount, int NamesCount, int LinksCount, ExactHashedItem[] Items, ExactPlannedRow[] Planned);
public sealed record ExactApplyOutcome(int PhotosUpdated, int NamesAdded, int LinksAdded, HashSet<string> MatchedIds, HashSet<string> DisputedIds);
public sealed record ExactCompareResult(
    ExactMatchSummary Summary,
    IReadOnlyList<ExactPageApply> Pages,
    HashSet<string> MatchedIds,
    HashSet<string> DisputedIds,
    IReadOnlyList<SkippedFile> Skipped)
{
    public HashSet<string> SkipUploadIds => [.. MatchedIds, .. DisputedIds];
}
public sealed record ExactSendOutcome(SendOutcome Upload, int NamesAdded, int LinksAdded, int AlreadyMatched, int UnresolvedOrHidden, long UploadedImageBytes);

public sealed partial class AlbumClient : IDisposable
{
    private readonly HttpClient http;
    private readonly TimeSpan requestTimeout, uploadTimeout, retryDelay;
    private readonly int maxRetries;
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web)
    {
        RespectRequiredConstructorParameters = true,
        RespectNullableAnnotations = true
    };
    private readonly Dictionary<string, string> unfinished = [];
    private sealed record KnownFiles(string[] Known, string[]? Older = null, RefusedItem[]? Refused = null);
    private sealed record Batch(string Id);
    private sealed record FileState(string Id, string Status);
    private sealed record State(FileState[] Files, bool Published);
    private sealed record Item(Choice Choice, string Id, string? DateHint, string? FileTime = null);
    private sealed record UpdatePreviewRow(int Index, string Status, string[]? Members = null, bool Link = false, string? Ref = null);
    private sealed record UpdatePreviewResponse(string Token, int Lifetime, UpdatePreviewRow[] Results);
    private sealed record UpdateApplyResponse(int Photos = 0, int Names = 0, int Links = 0);
    private sealed record CreateMembersResponse(Member[] Members);
    private sealed record QueueReceipt(int Accepted);
    private sealed record RunProcessingReport(string State, ProcessingStage[] Stages, int? SecondsRemaining = null);
    private sealed record RunStatusReport(
        string State,
        int Total,
        int Checked,
        int Added,
        int AlreadyInAlbum,
        int Waiting,
        int Failed,
        int Blocked = 0,
        int? SecondsRemaining = null,
        RunProcessingReport? Processing = null,
        string[]? FailureCodes = null);
    private sealed class StatusProblem(HttpStatusCode code, string message, string? serverError = null) : Exception(message)
    {
        public HttpStatusCode Code { get; } = code;
        public string? ServerError { get; } = serverError;
    }

    private static string? TryReadAlbumError(byte[] bytes)
    {
        if (bytes.Length == 0) return null;
        try
        {
            using var doc = JsonDocument.Parse(bytes);
            if (doc.RootElement.ValueKind == JsonValueKind.Object
                && doc.RootElement.TryGetProperty("error", out var err)
                && err.ValueKind == JsonValueKind.String)
            {
                var text = err.GetString()?.Trim();
                if (!string.IsNullOrEmpty(text)) return text;
            }
        }
        catch (JsonException) { }
        return null;
    }
    private static ImportProblem Unexpected() => new("Unexpected response from the album. Check its address and import version.");

    public AlbumClient(HttpMessageHandler? testHandler = null, TimeSpan? requestTimeout = null,
        TimeSpan? uploadTimeout = null, TimeSpan? retryDelay = null, int maxRetries = 3)
    {
        this.requestTimeout = requestTimeout ?? TimeSpan.FromMinutes(3);
        this.uploadTimeout = uploadTimeout ?? TimeSpan.FromMinutes(15);
        this.retryDelay = retryDelay ?? TimeSpan.FromSeconds(2);
        this.maxRetries = Math.Max(0, maxRetries);
        http = new HttpClient(testHandler ?? new HttpClientHandler
        {
            AllowAutoRedirect = false,
            UseCookies = false,
            UseProxy = false
        }) { Timeout = Timeout.InfiniteTimeSpan, MaxResponseContentBufferSize = 4 * 1024 * 1024 };
    }

    public void Dispose() => http.Dispose();

    public static Uri Origin(string address)
    {
        string input = address.Trim();
        if (!Uri.TryCreate(input, UriKind.Absolute, out var url) || url.Scheme is not ("http" or "https")
            || url.PathAndQuery != "/" || url.Fragment.Length != 0 || url.UserInfo.Length != 0 || url.Port == 0
            || !Regex.IsMatch(input, @"\Ahttps?://[^/\\@?#\s]+/?\z", RegexOptions.IgnoreCase))
            throw new ImportProblem("Enter the album address with https:// and no path or sign-in details.");
        if (url.Scheme == "https") return url;
        if (IPAddress.TryParse(url.Host, out var ip) && ip.GetAddressBytes() is [var a, var b, _, _]
            && (a is 10 or 127 || (a == 172 && b is >= 16 and <= 31) || (a == 192 && b == 168))
            && input.Split('/')[2].Split(':')[0] == ip.ToString()) return url;
        throw new ImportProblem("HTTP requires a private IPv4 address or loopback. Use HTTPS for a host name.");
    }

    private async Task<T> Request<T>(Uri url, HttpContent? body, HttpStatusCode expected, CancellationToken stop)
    {
        using var request = new HttpRequestMessage(body == null ? HttpMethod.Get : HttpMethod.Post, url) { Content = body };
        // Only original files need the longer window. Stop still cancels either request immediately.
        bool upload = body is StreamContent;
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(stop);
        deadline.CancelAfter(upload ? uploadTimeout : requestTimeout);
        try
        {
            using var response = await http.SendAsync(request, deadline.Token).ConfigureAwait(false);
            if (response.StatusCode != expected)
            {
                if ((int)response.StatusCode is >= 300 and < 400)
                    throw new ImportProblem("The album redirected the request. Enter the final address directly.");
                byte[] errBytes = [];
                try { errBytes = await response.Content.ReadAsByteArrayAsync(deadline.Token).ConfigureAwait(false); }
                catch (Exception ex) when (ex is HttpRequestException or IOException) { }
                var albumError = TryReadAlbumError(errBytes);
                throw new StatusProblem(response.StatusCode,
                    albumError ?? $"The album returned HTTP {(int)response.StatusCode}. Check its address and upload settings.",
                    albumError);
            }
            var bytes = await response.Content.ReadAsByteArrayAsync(deadline.Token).ConfigureAwait(false);
            return JsonSerializer.Deserialize<T>(bytes, Json) ?? throw Unexpected();
        }
        catch (OperationCanceledException) when (!stop.IsCancellationRequested && deadline.IsCancellationRequested)
        {
            throw new ImportProblem(upload
                ? "The photo upload timed out. Check your connection and choose Resume to continue this batch."
                : "The album took too long to reply. Check your connection and try again.");
        }
        catch (JsonException) { throw Unexpected(); }
    }

    private async Task<T> CheckedRequest<T>(Uri url, HttpContent? body, HttpStatusCode expected, CancellationToken stop)
    {
        try { return await Request<T>(url, body, expected, stop).ConfigureAwait(false); }
        catch (StatusProblem problem) { throw new ImportProblem(problem.Message); }
    }

    private static bool IsTransientStatus(HttpStatusCode code) =>
        code is HttpStatusCode.BadGateway or HttpStatusCode.ServiceUnavailable or HttpStatusCode.GatewayTimeout
            or HttpStatusCode.RequestTimeout;

    private static bool IsTransientProblem(Exception ex, CancellationToken stop) =>
        !stop.IsCancellationRequested && ex switch
        {
            HttpRequestException => true,
            TaskCanceledException => true,
            StatusProblem s => IsTransientStatus(s.Code),
            ImportProblem p => p.Message.Contains("timed out", StringComparison.OrdinalIgnoreCase)
                || p.Message.Contains("too long to reply", StringComparison.OrdinalIgnoreCase),
            _ => false
        };

    private async Task<T> WithRetry<T>(
        Func<Task<T>> action, IProgress<string>? progress, CancellationToken stop)
    {
        int attempt = 0;
        while (true)
        {
            try { return await action().ConfigureAwait(false); }
            catch (Exception ex) when (attempt < maxRetries && IsTransientProblem(ex, stop))
            {
                attempt++;
                progress?.Report($"Connection interrupted — retrying ({attempt} of {maxRetries})…");
                var delay = TimeSpan.FromMilliseconds(retryDelay.TotalMilliseconds * (1 << (attempt - 1)));
                if (delay > TimeSpan.FromSeconds(15)) delay = TimeSpan.FromSeconds(15);
                if (delay > TimeSpan.Zero) await Task.Delay(delay, stop).ConfigureAwait(false);
            }
            catch (Exception ex) when (IsTransientProblem(ex, stop))
            {
                throw new ImportProblem("Connection to the album was lost. Check the network and that the album is running, then choose Resume import.");
            }
        }
    }

    private async Task<SkipReason?> TryUploadResilient(
        Uri endpoint, Item item, string libraryRoot, long maxFileBytes, IProgress<string>? progress, CancellationToken stop)
    {
        bool fileRetried = false;
        bool interruptedRetried = false;
        int netAttempt = 0;
        while (true)
        {
            stop.ThrowIfCancellationRequested();
            if (!Directory.Exists(libraryRoot))
                throw new ImportProblem("The chosen photo folder is no longer available. Reconnect the drive or check the folder, then choose Resume import.");
            try
            {
                if (item.Choice.Photo.Bytes > maxFileBytes) return SkipReason.TooLarge;
                if (item.Choice.Photo.Archive is { } zip)
                {
                    if (!File.Exists(zip.ArchivePath)) return SkipReason.Missing;
                }
                else
                {
                    var info = new FileInfo(item.Choice.Photo.PathName);
                    if (!info.Exists) return SkipReason.Missing;
                    if (info.Length > maxFileBytes) return SkipReason.TooLarge;
                }
                await UploadRaw(endpoint, item, stop).ConfigureAwait(false);
                return null;
            }
            catch (StatusProblem problem) when (problem.Code == HttpStatusCode.BadRequest
                && !interruptedRetried
                && problem.ServerError?.Contains("Upload interrupted", StringComparison.OrdinalIgnoreCase) == true)
            {
                interruptedRetried = true;
                progress?.Report("Connection interrupted — retrying (1 of 1)…");
                if (retryDelay > TimeSpan.Zero) await Task.Delay(retryDelay, stop).ConfigureAwait(false);
            }
            catch (Exception ex) when (netAttempt < maxRetries && IsTransientProblem(ex, stop))
            {
                netAttempt++;
                progress?.Report($"Connection interrupted — retrying ({netAttempt} of {maxRetries})…");
                var delay = TimeSpan.FromMilliseconds(retryDelay.TotalMilliseconds * (1 << (netAttempt - 1)));
                if (delay > TimeSpan.FromSeconds(15)) delay = TimeSpan.FromSeconds(15);
                if (delay > TimeSpan.Zero) await Task.Delay(delay, stop).ConfigureAwait(false);
            }
            catch (Exception ex) when (IsTransientProblem(ex, stop))
            {
                throw new ImportProblem("Connection to the album was lost. Check the network and that the album is running, then choose Resume import.");
            }
            catch (StatusProblem problem)
            {
                throw new ImportProblem(problem.Message);
            }
            catch (FileNotFoundException)
            {
                if (!Directory.Exists(libraryRoot))
                    throw new ImportProblem("The chosen photo folder is no longer available. Reconnect the drive or check the folder, then choose Resume import.");
                return SkipReason.Missing;
            }
            catch (DirectoryNotFoundException)
            {
                if (!Directory.Exists(libraryRoot))
                    throw new ImportProblem("The chosen photo folder is no longer available. Reconnect the drive or check the folder, then choose Resume import.");
                return SkipReason.Missing;
            }
            catch (IOException)
            {
                if (!Directory.Exists(libraryRoot))
                    throw new ImportProblem("The chosen photo folder is no longer available. Reconnect the drive or check the folder, then choose Resume import.");
                if (!fileRetried)
                {
                    fileRetried = true;
                    if (retryDelay > TimeSpan.Zero) await Task.Delay(retryDelay, stop).ConfigureAwait(false);
                    continue;
                }
                return SkipReason.FileInUse;
            }
            catch (UnauthorizedAccessException)
            {
                return SkipReason.Unreadable;
            }
            catch (UnreadablePhotoException)
            {
                return SkipReason.Unreadable;
            }
            catch (InvalidDataException)
            {
                return SkipReason.Unreadable;
            }
            catch (ObjectDisposedException)
            {
                stop.ThrowIfCancellationRequested();
                return SkipReason.Unreadable;
            }
            catch (ImportProblem problem) when (problem.Message == Library.Changed().Message)
            {
                if (!Directory.Exists(libraryRoot))
                    throw new ImportProblem("The chosen photo folder is no longer available. Reconnect the drive or check the folder, then choose Resume import.");
                string backing = item.Choice.Photo.Archive?.ArchivePath ?? item.Choice.Photo.PathName;
                return File.Exists(backing) ? SkipReason.Changed : SkipReason.Missing;
            }
        }
    }

    private static StringContent Body(object obj) => new(JsonSerializer.Serialize(obj, Json), Encoding.UTF8, "application/json");

    public async Task<Destination> Connect(string address, CancellationToken stop = default)
    {
        var url = Origin(address);
        var info = await CheckedRequest<AlbumInfo>(new(url, "api/import/info"), null, HttpStatusCode.OK, stop);
        if (info.Contract != 2 || string.IsNullOrWhiteSpace(info.Album) || info.Members == null ||
            (info.AlbumId != null && string.IsNullOrWhiteSpace(info.AlbumId)) ||
            (info.Generation != null && (string.IsNullOrWhiteSpace(info.AlbumId) || info.Generation < 0)) ||
            info.Members.Any(m => m == null || string.IsNullOrWhiteSpace(m.Id) || string.IsNullOrWhiteSpace(m.Name) ||
                m.Kind is not ("pet" or "person")) || info.Members.DistinctBy(m => m.Id, StringComparer.Ordinal).Count() != info.Members.Length)
            throw new ImportProblem("Connect to an Our Days v2 album.");
        var limits = await CheckedRequest<Limits>(new(url, "api/uploads/status"), null, HttpStatusCode.OK, stop);
        if (!limits.Enabled || !limits.IndexReady || !limits.KeepsOriginals || limits.MaxFileBytes <= 0 ||
            limits.MaxBatch <= 0 || limits.Formats.Length == 0)
            throw new ImportProblem("Uploads are unavailable. Check album indexing, original storage and upload settings.");
        return new Destination(url, info, limits);
    }

    // Check import records without creating a batch or opening an original.
    public async Task Compare(Selection review, string localKey, CancellationToken stop = default)
    {
        var (_, _, _, knownCount, _) = await Preflight(review, localKey, null, stop);
        review.Known = knownCount;
    }

    private static bool SameAlbumDestination(Destination current, Destination baseline) =>
        current.Address == baseline.Address
        && current.Info.Contract == baseline.Info.Contract
        && current.Info.Album == baseline.Info.Album
        && current.Info.AlbumId == baseline.Info.AlbumId
        && current.Info.Generation == baseline.Info.Generation
        && current.Info.Scans == baseline.Info.Scans
        && current.Info.RecordsSenders == baseline.Info.RecordsSenders
        && JsonSerializer.Serialize(current.Info.Members) == JsonSerializer.Serialize(baseline.Info.Members)
        && JsonSerializer.Serialize(current.Limits) == JsonSerializer.Serialize(baseline.Limits);

    public Task VerifyDestination(Selection review, CancellationToken stop = default) => VerifyAlbum(review, stop);

    private async Task<Destination> VerifyAlbum(Selection review, CancellationToken stop)
    {
        var current = await Connect(review.Album.Address.AbsoluteUri, stop);
        if (!SameAlbumDestination(current, review.Album))
            throw new ImportProblem("The album or its members changed. Reconnect and review your choices.");
        if (review.UnlabelledSelectedCount > 0 && (!review.Album.Info.UnlabelledImport || !current.Info.UnlabelledImport))
            throw new ImportProblem("Update the album server to import photos without names. No photos sent.");
        if (review.UnlabelledSelectedCount > 0 && review.BatchMinimum != null && !current.Info.MinimumMembers) throw Selection.NeedsMinimum();
        return current;
    }

    // `older` is checked but not skipped. An id here stands for a place in a folder and not for a picture, so a newer
    // file in that place can be another photo: a camera that starts counting again. The album recognises real copies.
    private static (HashSet<string> Known, HashSet<string> Refused) ParseKnownReply(KnownFiles prior, Item[] files)
    {
        var asked = files.Select(f => f.Id).ToHashSet(StringComparer.Ordinal);
        var known = prior.Known.ToHashSet(StringComparer.Ordinal);
        if (known.Count != prior.Known.Length || known.Except(asked).Any()) throw Unexpected();
        if (prior.Older != null)
        {
            var older = prior.Older.ToHashSet(StringComparer.Ordinal);
            if (older.Count != prior.Older.Length || older.Except(asked).Any() || older.Overlaps(known)) throw Unexpected();
        }
        var refused = new HashSet<string>(StringComparer.Ordinal);
        if (prior.Refused != null)
            foreach (var item in prior.Refused)
                if (!asked.Contains(item.Id) || known.Contains(item.Id) || !refused.Add(item.Id)) throw Unexpected();
        return (known, refused);
    }

    private async Task<(int Total, string Key, List<Item> Pending, int Known, int Refused)> Preflight(
        Selection review, string localKey, IProgress<string>? progress, CancellationToken stop,
        HashSet<string>? alreadyFinished = null)
    {
        review.ClearComparison();
        var selected = review.Reviewed();
        var library = review.Library;
        progress?.Report("Checking the folder for changes…");
        await Task.Run(() => library.Recheck(selected, stop), stop);
        var current = await VerifyAlbum(review, stop);
        var url = review.Album.Address;
        var source = library.Source;
        string key = library.LibraryId(localKey);
        var toAsk = selected
            .Select(c => new Item(c, Library.Digest(key + "\n" + c.Photo.Relative), review.DateHint(c.Photo), review.FileTimeHint(c, current.Info.FileTime)))
            .Where(f => alreadyFinished == null || !alreadyFinished.Contains(f.Id))
            .ToArray();
        var pending = new List<Item>();
        int knownCount = 0, refusedCount = 0;
        progress?.Report("Checking for earlier imports…");
        foreach (var files in toAsk.Chunk(2000))
        {
            var photos = files.Select(f => new { id = f.Id, rev = f.Choice.Photo.Revision });
            var prior = await CheckedRequest<KnownFiles>(new(url, "api/import/known"),
                Body(new { source, library = key, photos }), HttpStatusCode.OK, stop);
            var (known, refused) = ParseKnownReply(prior, files);
            knownCount += known.Count;
            refusedCount += refused.Count;
            pending.AddRange(files.Where(f => !known.Contains(f.Id) && !refused.Contains(f.Id)));
        }

        stop.ThrowIfCancellationRequested();
        if (!selected.SequenceEqual(review.Reviewed())) throw Library.Changed();
        return (toAsk.Length, key, pending, knownCount, refusedCount);
    }

    private async Task<State> PollBatch(
        Uri endpoint, IReadOnlyCollection<string> requiredIds, bool allowExtraFiles,
        CancellationToken stop, IProgress<string>? progress = null, bool retry = false)
    {
        var deadline = DateTime.UtcNow.AddMinutes(30);
        while (true)
        {
            var state = retry
                ? await WithRetry(() => Request<State>(endpoint, null, HttpStatusCode.OK, stop), progress, stop).ConfigureAwait(false)
                : await CheckedRequest<State>(endpoint, null, HttpStatusCode.OK, stop).ConfigureAwait(false);
            var ids = state.Files.Select(f => f.Id).ToHashSet(StringComparer.Ordinal);
            bool idsOk = allowExtraFiles ? requiredIds.All(ids.Contains) : ids.SetEquals(requiredIds);
            if (!idsOk) throw Unexpected();
            if (state.Files.Any(f => f.Status is not ("queued" or "processing" or "ready" or "duplicate"
                or "similar" or "document" or "removed" or "error" or "published" or "dismissed" or "deleted"))) throw Unexpected();
            if (state.Files.All(f => f.Status is not ("queued" or "processing"))) return state;
            if (DateTime.UtcNow > deadline) throw new ImportProblem("Checks are taking longer than expected. Retry later.");
            await Task.Delay(750, stop);
        }
    }

    private static Dictionary<string, object?>[] BuildFinishPhotos(IReadOnlyList<Item> items, Selection? review)
    {
        var result = new Dictionary<string, object?>[items.Count];
        for (int idx = 0; idx < items.Count; idx++)
        {
            var i = items[idx];
            var entry = new Dictionary<string, object?>
            {
                ["id"] = i.Id,
                ["members"] = i.Choice.Recognize ? Array.Empty<string>() : i.Choice.Members,
                ["pet"] = false
            };
            if (i.Choice.Recognize)
                entry["recognize"] = true;
            if (review is { Scans: { } scanSettings })
                entry["scans"] = new { year = scanSettings.Year, folder = review.ScanFolderFor(i.Choice.Photo) };
            result[idx] = entry;
        }
        return result;
    }

    private async Task<Summary> FinishBatch(
        Uri url, string batch, IReadOnlyList<Item> items, CancellationToken stop,
        IProgress<string>? progress = null, bool retry = false, Selection? review = null)
    {
        var photos = BuildFinishPhotos(items, review);
        var result = retry
            ? await WithRetry(() => Request<Summary>(new(url, $"api/import/batches/{batch}/finish"),
                Body(new { photos }), HttpStatusCode.OK, stop), progress, stop).ConfigureAwait(false)
            : await CheckedRequest<Summary>(new(url, $"api/import/batches/{batch}/finish"),
                Body(new { photos }), HttpStatusCode.OK, stop).ConfigureAwait(false);
        if (result.Added < 0 || result.AlreadyInAlbum < 0 || result.Waiting < 0 || result.Failed < 0 ||
            (long)result.Added + result.AlreadyInAlbum + result.Waiting + result.Failed != items.Count)
            throw Unexpected();
        return result with { Refused = 0 };
    }

    public async Task<Summary> Send(Selection review, string localKey, IProgress<string>? progress, CancellationToken stop)
    {
        // An optional preview is never authority to skip a transfer. Ask the album again.
        if (review.Library.IncompleteTakeout)
            throw new ImportProblem("Part of this Google Takeout export could not be read. Restore it and scan again. Nothing was sent.");
        await Task.Run(() => review.Library.CheckNothingLost(stop), stop);
        var (count, key, pending, knownCount, refusedCount) = await Preflight(review, localKey, progress, stop);
        var url = review.Album.Address;
        var source = review.Library.Source;
        int done = knownCount + refusedCount;
        var total = new Summary(0, knownCount, 0, refusedCount, refusedCount);
        foreach (var items in pending.Chunk(Math.Min(100, review.Album.Limits.MaxBatch)))
        {
            stop.ThrowIfCancellationRequested();
            string signature = Library.Digest(url.AbsoluteUri + review.BatchMinimum + JsonSerializer.Serialize(items));
            if (!unfinished.TryGetValue(signature, out var batch))
            {
                var created = await CheckedRequest<Batch>(new(url, "api/import/batches"),
                    BatchCreateBody(source, key, review), HttpStatusCode.Created, stop);
                if (!Regex.IsMatch(created.Id, @"\A[a-f0-9]{32}\z")) throw Unexpected();
                batch = unfinished[signature] = created.Id;
            }

            var endpoint = new Uri(url, $"api/uploads/batches/{batch}");
            var state = await CheckedRequest<State>(endpoint, null, HttpStatusCode.OK, stop);
            var received = state.Files.Select(f => f.Id).ToHashSet();
            if (state.Published || received.Except(items.Select(f => f.Id)).Any())
            {
                unfinished.Remove(signature);
                throw new ImportProblem("The current batch has changed. Retry to check the album again.");
            }
            foreach (var item in items)
            {
                stop.ThrowIfCancellationRequested();
                progress?.Report($"Sending photo {++done:N0} of {count:N0}…");
                if (!received.Contains(item.Id)) await Upload(endpoint, item, stop);
            }

            progress?.Report($"Album checking photos · {done:N0} of {count:N0}");
            await PollBatch(endpoint, items.Select(i => i.Id).ToArray(), allowExtraFiles: false, stop);
            var result = await FinishBatch(url, batch, items, stop, review: review);
            unfinished.Remove(signature);
            total = total.Plus(result);
        }
        return total;
    }
}
