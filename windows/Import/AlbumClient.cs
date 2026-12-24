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
    private sealed record Item(Choice Choice, string Id, string? DateHint);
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

    private static string CookieHeader(string adminCookie) =>
        adminCookie.Contains('=') ? adminCookie : "album_admin=" + adminCookie;

    private async Task<T> AdminRequest<T>(Uri url, HttpContent body, string adminCookie, HttpStatusCode expected, CancellationToken stop)
    {
        using var request = new HttpRequestMessage(HttpMethod.Post, url) { Content = body };
        string origin = url.GetLeftPart(UriPartial.Authority);
        request.Headers.TryAddWithoutValidation("Origin", origin);
        request.Headers.TryAddWithoutValidation("Cookie", CookieHeader(adminCookie));
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(stop);
        deadline.CancelAfter(requestTimeout);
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
                    albumError ?? $"The album returned HTTP {(int)response.StatusCode}. Check your administrator sign-in and try again.",
                    albumError);
            }
            var bytes = await response.Content.ReadAsByteArrayAsync(deadline.Token).ConfigureAwait(false);
            return JsonSerializer.Deserialize<T>(bytes, Json) ?? throw Unexpected();
        }
        catch (OperationCanceledException) when (!stop.IsCancellationRequested && deadline.IsCancellationRequested)
        {
            throw new ImportProblem("The album took too long to reply. Check your connection and try again.");
        }
        catch (JsonException) { throw Unexpected(); }
    }

    public async Task<string> SignInAdmin(Uri address, string? name, string password, CancellationToken stop = default)
    {
        var url = Origin(address.AbsoluteUri);
        if (url.Scheme != "https")
            throw new ImportProblem("Exact comparison by photo checksum requires an HTTPS album connection.");
        object payload = string.IsNullOrWhiteSpace(name)
            ? new { password }
            : new { name = name.Trim(), password };
        using var request = new HttpRequestMessage(HttpMethod.Post, new Uri(url, "api/admin/login")) { Content = Body(payload) };
        request.Headers.TryAddWithoutValidation("Origin", url.GetLeftPart(UriPartial.Authority));
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(stop);
        deadline.CancelAfter(requestTimeout);
        using var response = await http.SendAsync(request, deadline.Token).ConfigureAwait(false);
        if (response.StatusCode != HttpStatusCode.OK)
        {
            byte[] errBytes = [];
            try { errBytes = await response.Content.ReadAsByteArrayAsync(deadline.Token).ConfigureAwait(false); }
            catch (Exception ex) when (ex is HttpRequestException or IOException) { }
            throw new ImportProblem(TryReadAlbumError(errBytes) ?? "Administrator sign-in failed. Check your name and password.");
        }
        if (response.Headers.TryGetValues("Set-Cookie", out var cookies))
        {
            foreach (var raw in cookies)
            {
                var part = raw.Split(';', 2)[0].Trim();
                if (part.StartsWith("album_admin=", StringComparison.Ordinal)
                    || (part.StartsWith("album_admin_", StringComparison.Ordinal) && part.IndexOf('=') > "album_admin_".Length))
                    return part;
            }
        }
        throw Unexpected();
    }

    public async Task SignOutAdmin(Uri address, string adminCookie, CancellationToken stop = default)
    {
        if (string.IsNullOrWhiteSpace(adminCookie)) return;
        try
        {
            var url = Origin(address.AbsoluteUri);
            using var request = new HttpRequestMessage(HttpMethod.Post, new Uri(url, "api/admin/logout")) { Content = Body(new { }) };
            request.Headers.TryAddWithoutValidation("Origin", url.GetLeftPart(UriPartial.Authority));
            request.Headers.TryAddWithoutValidation("Cookie", CookieHeader(adminCookie));
            using var deadline = CancellationTokenSource.CreateLinkedTokenSource(stop);
            deadline.CancelAfter(TimeSpan.FromSeconds(10));
            using var _ = await http.SendAsync(request, deadline.Token).ConfigureAwait(false);
        }
        catch (Exception) { }
    }

    private static void ValidateMemberProposals(Destination album, IReadOnlyList<NewMemberProposal> proposals)
    {
        if (album.Address.Scheme != "https")
            throw new ImportProblem("Adding family members requires an HTTPS album connection.");
        if (!album.Info.SupportsCreateMembers)
            throw new ImportProblem("This album does not support adding family members from the import app yet.");
        if (proposals == null || proposals.Count == 0)
            throw new ImportProblem("Enter at least one family member or pet to add.");
        if (album.Info.Members.Length + proposals.Count > 40)
            throw new ImportProblem("An album can have up to 40 members.");

        var sourceKeys = new HashSet<string>(StringComparer.Ordinal);
        var usedNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var existing in album.Info.Members)
        {
            usedNames.Add(existing.Name.Trim());
            foreach (var alias in existing.Aliases)
            {
                if (!string.IsNullOrWhiteSpace(alias))
                    usedNames.Add(alias.Trim());
            }
        }

        foreach (var p in proposals)
        {
            if (p == null || string.IsNullOrWhiteSpace(p.Name) || p.Name.EnumerateRunes().Count() > 40
                || p.Name.Any(c => char.IsControl(c) || c is '<' or '>' or ',')
                || string.IsNullOrEmpty(p.SourceKey) || !Regex.IsMatch(p.SourceKey, @"\A[a-f0-9]{64}\z")
                || p.Kind is not ("person" or "pet")
                || (p.Kind == "pet" ? p.Group != "pets" : p.Group is not ("family" or "relatives" or "friends")))
                throw new ImportProblem("Each new member needs a unique name of up to 40 characters without commas or < >.");
            if (!sourceKeys.Add(p.SourceKey))
                throw new ImportProblem("Each new member in one request must be distinct.");
            if (!usedNames.Add(p.Name.Trim()))
                throw new ImportProblem("Each new member needs a unique name of up to 40 characters without commas or < >.");
        }
    }

    public async Task<(Destination RefreshedAlbum, Member[] Created)> CreateMembers(
        Destination album, IReadOnlyList<NewMemberProposal> proposals, string adminCookie,
        IProgress<string>? progress = null, CancellationToken stop = default)
    {
        if (string.IsNullOrWhiteSpace(adminCookie))
            throw new ImportProblem("Administrator sign-in failed. Check your name and password.");
        ValidateMemberProposals(album, proposals);
        var url = Origin(album.Address.AbsoluteUri);
        var freshBefore = await Connect(url.AbsoluteUri, stop).ConfigureAwait(false);
        if (!freshBefore.Info.SupportsCreateMembers || !SameAlbumDestination(freshBefore, album))
            throw new ImportProblem("The album or its members changed. Reconnect and review your choices.");

        progress?.Report("Adding family members to the album…");
        var payload = new
        {
            albumId = freshBefore.Info.AlbumId!,
            generation = freshBefore.Info.Generation!.Value,
            members = proposals.Select(p => new
            {
                sourceKey = p.SourceKey,
                name = p.Name,
                kind = p.Kind,
                group = p.Group
            }).ToArray()
        };

        CreateMembersResponse reply;
        try
        {
            reply = await AdminRequest<CreateMembersResponse>(
                new(url, "api/admin/import/members"), Body(payload), adminCookie, HttpStatusCode.OK, stop).ConfigureAwait(false);
        }
        catch (StatusProblem problem) when (problem.Code == HttpStatusCode.Conflict)
        {
            throw new ImportProblem("The album or its members changed. Reconnect and review your choices.");
        }
        catch (StatusProblem problem)
        {
            throw new ImportProblem(problem.Message);
        }

        if (reply.Members == null || reply.Members.Length != proposals.Count
            || reply.Members.Select(m => m.Id).Distinct(StringComparer.Ordinal).Count() != proposals.Count)
            throw Unexpected();

        var refreshed = await Connect(url.AbsoluteUri, stop).ConfigureAwait(false);
        if (refreshed.Info.AlbumId != freshBefore.Info.AlbumId
            || refreshed.Info.Generation != freshBefore.Info.Generation
            || refreshed.Info.Album != freshBefore.Info.Album
            || refreshed.Info.Contract != freshBefore.Info.Contract
            || !refreshed.Info.SupportsCreateMembers)
            throw new ImportProblem("The album or its members changed. Reconnect and review your choices.");

        var refreshedById = refreshed.Info.Members.ToDictionary(m => m.Id, StringComparer.Ordinal);
        var priorIds = freshBefore.Info.Members.Select(m => m.Id).ToHashSet(StringComparer.Ordinal);
        for (int i = 0; i < proposals.Count; i++)
        {
            var created = reply.Members[i];
            var proposed = proposals[i];
            if (string.IsNullOrWhiteSpace(created.Id) || string.IsNullOrWhiteSpace(created.Name)
                || created.Kind != proposed.Kind
                || (!priorIds.Contains(created.Id) && (created.Name != proposed.Name || created.EffectiveGroup != proposed.Group))
                || !refreshedById.ContainsKey(created.Id))
                throw Unexpected();
        }

        return (refreshed, reply.Members);
    }

    public async Task<(Destination RefreshedAlbum, Member[] Created)> CreateMembersWithSignIn(
        Destination album, IReadOnlyList<NewMemberProposal> proposals, string? adminName, string adminPassword,
        IProgress<string>? progress = null, CancellationToken stop = default)
    {
        ValidateMemberProposals(album, proposals);
        string cookie = await SignInAdmin(album.Address, adminName, adminPassword, stop).ConfigureAwait(false);
        try
        {
            return await CreateMembers(album, proposals, cookie, progress, stop).ConfigureAwait(false);
        }
        finally
        {
            await SignOutAdmin(album.Address, cookie, CancellationToken.None).ConfigureAwait(false);
        }
    }

    private (string? Sha, SkipReason? Skip) ComputeShaResilient(Photo photo, string libraryRoot, CancellationToken stop)
    {
        bool fileRetried = false;
        while (true)
        {
            stop.ThrowIfCancellationRequested();
            if (!Directory.Exists(libraryRoot))
                throw new ImportProblem("The chosen photo folder is no longer available. Reconnect the drive or check the folder, then choose Resume import.");
            try
            {
                if (photo.Archive is { } zip && !File.Exists(zip.ArchivePath))
                    return (null, SkipReason.Missing);
                if (photo.Archive == null && !File.Exists(photo.PathName))
                    return (null, SkipReason.Missing);
                return (photo.ComputeSha256(), null);
            }
            catch (FileNotFoundException)
            {
                if (!Directory.Exists(libraryRoot))
                    throw new ImportProblem("The chosen photo folder is no longer available. Reconnect the drive or check the folder, then choose Resume import.");
                return (null, SkipReason.Missing);
            }
            catch (DirectoryNotFoundException)
            {
                if (!Directory.Exists(libraryRoot))
                    throw new ImportProblem("The chosen photo folder is no longer available. Reconnect the drive or check the folder, then choose Resume import.");
                return (null, SkipReason.Missing);
            }
            catch (IOException)
            {
                if (!Directory.Exists(libraryRoot))
                    throw new ImportProblem("The chosen photo folder is no longer available. Reconnect the drive or check the folder, then choose Resume import.");
                if (!fileRetried)
                {
                    fileRetried = true;
                    if (retryDelay > TimeSpan.Zero && stop.WaitHandle.WaitOne(retryDelay))
                        stop.ThrowIfCancellationRequested();
                    continue;
                }
                return (null, SkipReason.FileInUse);
            }
            catch (UnauthorizedAccessException)
            {
                return (null, SkipReason.Unreadable);
            }
            catch (UnreadablePhotoException)
            {
                return (null, SkipReason.Unreadable);
            }
            catch (InvalidDataException)
            {
                return (null, SkipReason.Unreadable);
            }
            catch (ObjectDisposedException)
            {
                stop.ThrowIfCancellationRequested();
                return (null, SkipReason.Unreadable);
            }
        }
    }

    private sealed record PreviewChunkStats(
        ExactPageApply? ApplyPage,
        int AlreadyInAlbum,
        int NamesToAdd,
        int LinksOnly,
        int NeedUpload,
        int Disputed,
        HashSet<string> MatchedIds,
        HashSet<string> DisputedIds);

    private async Task<PreviewChunkStats> PreviewExactChunk(
        Uri url, AlbumInfo info, string source, string key, ExactHashedItem[] chunk,
        string adminCookie, IProgress<string>? progress, CancellationToken stop)
    {
        var photosPayload = chunk.Select(x => new
        {
            id = x.Id,
            rev = x.Choice.Photo.Revision,
            members = x.Choice.Members,
            sha = x.Sha
        }).ToArray();
        var query = new
        {
            albumId = info.AlbumId!,
            generation = info.Generation!.Value,
            catalogRevision = info.CatalogRevision!.Value,
            source,
            library = key,
            photos = photosPayload
        };
        UpdatePreviewResponse reply;
        try
        {
            reply = await WithRetry(
                () => AdminRequest<UpdatePreviewResponse>(new(url, "api/admin/import/update/preview"),
                    Body(query), adminCookie, HttpStatusCode.OK, stop),
                progress, stop).ConfigureAwait(false);
        }
        catch (StatusProblem problem)
        {
            throw new ImportProblem(problem.Message);
        }
        if (reply.Results.Length != chunk.Length || string.IsNullOrWhiteSpace(reply.Token))
            throw Unexpected();

        var pageRefs = new List<string>();
        var plannedRows = new List<ExactPlannedRow>();
        var seenRefs = new HashSet<string>(StringComparer.Ordinal);
        var matchedIds = new HashSet<string>(StringComparer.Ordinal);
        var disputedIds = new HashSet<string>(StringComparer.Ordinal);
        int alreadyInAlbum = 0, namesToAdd = 0, linksOnly = 0, needUpload = 0, disputed = 0;
        int pageNames = 0, pageLinks = 0, pagePhotos = 0;

        for (int i = 0; i < reply.Results.Length; i++)
        {
            var row = reply.Results[i];
            if (row.Index != i) throw Unexpected();
            var item = chunk[i];
            switch (row.Status)
            {
                case "unchanged":
                    if (row.Ref != null) throw Unexpected();
                    alreadyInAlbum++;
                    matchedIds.Add(item.Id);
                    break;
                case "add":
                    if (string.IsNullOrWhiteSpace(row.Ref) || !seenRefs.Add(row.Ref))
                        throw Unexpected();
                    var allowed = item.Choice.Members.ToHashSet(StringComparer.Ordinal);
                    if (row.Members != null && row.Members.Any(m => !allowed.Contains(m)))
                        throw Unexpected();
                    int addedNames = row.Members?.Length ?? 0;
                    if (!row.Link && addedNames == 0)
                        throw Unexpected();
                    alreadyInAlbum++;
                    matchedIds.Add(item.Id);
                    pageRefs.Add(row.Ref);
                    plannedRows.Add(new ExactPlannedRow(
                        item.Id,
                        (row.Members ?? []).OrderBy(m => m, StringComparer.Ordinal).ToArray(),
                        row.Link));
                    pagePhotos++;
                    if (addedNames > 0) { namesToAdd += addedNames; pageNames += addedNames; }
                    if (row.Link) { linksOnly++; pageLinks++; }
                    break;
                case "review":
                    if (row.Ref != null) throw Unexpected();
                    // Disputed album matches are counted separately from AlreadyInAlbum and never silently overwritten.
                    disputed++;
                    disputedIds.Add(item.Id);
                    break;
                case "unverified":
                    if (row.Ref != null) throw Unexpected();
                    needUpload++;
                    break;
                default:
                    throw Unexpected();
            }
        }
        var applyPage = pageRefs.Count > 0
            ? new ExactPageApply(reply.Token, [.. pageRefs], pagePhotos, pageNames, pageLinks, chunk, [.. plannedRows])
            : null;
        return new PreviewChunkStats(applyPage, alreadyInAlbum, namesToAdd, linksOnly, needUpload, disputed, matchedIds, disputedIds);
    }

    public async Task<ExactCompareResult> CompareExactBySha(
        Selection review, string localKey, string adminCookie, IProgress<string>? progress = null, CancellationToken stop = default)
    {
        review.ClearComparison();
        var selected = review.Reviewed();
        var url = review.Album.Address;
        var initial = await Connect(url.AbsoluteUri, stop).ConfigureAwait(false);
        if (url.Scheme != "https" || !initial.Info.SupportsExactComparison)
        {
            review.ExactMatch = new ExactMatchSummary(0, 0, 0, selected.Length, 0, Available: false);
            throw new ImportProblem("Exact comparison by photo checksum is unavailable on this album connection. The exact number of matches before sending is unknown.");
        }
        if (!SameAlbumDestination(initial, review.Album))
            throw new ImportProblem("The album or its members changed. Reconnect and review your choices.");

        var library = review.Library;
        string key = library.LibraryId(localKey);
        string source = library.Source;
        progress?.Report("Computing local photo checksums…");
        var (hashed, skippedDuringHash) = await Task.Run(() =>
        {
            var list = new List<ExactHashedItem>(selected.Length);
            var skipped = new List<SkippedFile>();
            foreach (var choice in selected)
            {
                stop.ThrowIfCancellationRequested();
                var (sha, skip) = ComputeShaResilient(choice.Photo, library.Root, stop);
                if (skip is { } reason || sha == null)
                {
                    skipped.Add(new SkippedFile(choice.Photo.Relative, skip ?? SkipReason.Unreadable));
                    continue;
                }
                string id = Library.Digest(key + "\n" + choice.Photo.Relative);
                list.Add(new ExactHashedItem(choice, id, sha));
            }
            return (list, skipped);
        }, stop).ConfigureAwait(false);

        // Read the catalog revision AFTER hashing, as NameReview.swift does, so long hashing never uses a stale revision.
        var fresh = await Connect(url.AbsoluteUri, stop).ConfigureAwait(false);
        if (!fresh.Info.SupportsExactComparison || !SameAlbumDestination(fresh, review.Album))
            throw new ImportProblem("The album or its members changed. Reconnect and review your choices.");

        int pageSize = Math.Clamp(fresh.Info.PageSize ?? 2000, 1, 2000);
        int alreadyInAlbum = 0, namesToAdd = 0, linksOnly = 0, needUpload = 0, unresolvedOrHidden = 0;
        var pages = new List<ExactPageApply>();
        var matchedIds = new HashSet<string>(StringComparer.Ordinal);
        var disputedIds = new HashSet<string>(StringComparer.Ordinal);

        progress?.Report("Comparing checksums with the album…");
        foreach (var chunk in hashed.Chunk(pageSize))
        {
            stop.ThrowIfCancellationRequested();
            var stats = await PreviewExactChunk(url, fresh.Info, source, key, chunk, adminCookie, progress, stop).ConfigureAwait(false);
            alreadyInAlbum += stats.AlreadyInAlbum;
            namesToAdd += stats.NamesToAdd;
            linksOnly += stats.LinksOnly;
            needUpload += stats.NeedUpload;
            unresolvedOrHidden += stats.Disputed;
            matchedIds.UnionWith(stats.MatchedIds);
            disputedIds.UnionWith(stats.DisputedIds);
            if (stats.ApplyPage != null) pages.Add(stats.ApplyPage);
        }

        var summary = new ExactMatchSummary(alreadyInAlbum, namesToAdd, linksOnly, needUpload, unresolvedOrHidden, Available: true);
        review.ExactMatch = summary;
        review.Known = alreadyInAlbum;
        return new ExactCompareResult(summary, pages, matchedIds, disputedIds, skippedDuringHash);
    }

    public async Task<ExactApplyOutcome> ApplyExactUpdates(
        Selection review, string localKey, string adminCookie, ExactCompareResult compared,
        IProgress<string>? progress = null, CancellationToken stop = default, string? operationSeed = null)
    {
        var url = review.Album.Address;
        var library = review.Library;
        string key = library.LibraryId(localKey);
        string source = library.Source;
        string seed = operationSeed ?? ("win-exact-" + Guid.NewGuid().ToString("N")[..16]);
        int photosUpdated = 0, namesApplied = 0, linksApplied = 0;
        var appliedMatched = new HashSet<string>(compared.MatchedIds, StringComparer.Ordinal);
        var appliedDisputed = new HashSet<string>(compared.DisputedIds, StringComparer.Ordinal);

        for (int p = 0; p < compared.Pages.Count; p++)
        {
            stop.ThrowIfCancellationRequested();
            var page = compared.Pages[p];
            string opId = $"{seed}-p{p + 1}";
            progress?.Report($"Updating album links and names ({p + 1} of {compared.Pages.Count})…");

            var fresh = await Connect(url.AbsoluteUri, stop).ConfigureAwait(false);
            if (!fresh.Info.SupportsExactComparison || !SameAlbumDestination(fresh, review.Album))
                throw new ImportProblem("The album or its members changed. Reconnect and review your choices.");

            // Always re-preview each page (including page 1) against the freshly read catalogRevision so a server's
            // 16-preview eviction or an earlier page's revision bump never fails Apply, and verify the refreshed plan
            // matches the approved per-photo IDs, member additions, and link flags before accepting its new refs.
            var refreshed = await PreviewExactChunk(url, fresh.Info, source, key, page.Items, adminCookie, progress, stop).ConfigureAwait(false);
            if (refreshed.ApplyPage == null
                || !PlansMatch(refreshed.ApplyPage.Planned, page.Planned))
                throw new ImportProblem("The album changed since the preview. Compare again before applying.");
            appliedMatched.UnionWith(refreshed.MatchedIds);
            appliedDisputed.UnionWith(refreshed.DisputedIds);
            string token = refreshed.ApplyPage.Token;
            string[] refs = refreshed.ApplyPage.Refs;

            try
            {
                var applied = await WithRetry(
                    () => AdminRequest<UpdateApplyResponse>(new(url, "api/admin/import/update/apply"),
                        Body(new
                        {
                            albumId = fresh.Info.AlbumId!,
                            generation = fresh.Info.Generation!.Value,
                            operation = opId,
                            token,
                            refs
                        }), adminCookie, HttpStatusCode.OK, stop),
                    progress, stop).ConfigureAwait(false);
                photosUpdated += applied.Photos;
                namesApplied += applied.Names;
                linksApplied += applied.Links;
            }
            catch (StatusProblem problem) when (problem.Code == HttpStatusCode.Conflict)
            {
                throw new ImportProblem("The album changed since the preview. Compare again before applying.");
            }
            catch (StatusProblem problem)
            {
                throw new ImportProblem(problem.Message);
            }
        }

        return new ExactApplyOutcome(photosUpdated, namesApplied, linksApplied, appliedMatched, appliedDisputed);
    }

    private static bool PlansMatch(ExactPlannedRow[] refreshed, ExactPlannedRow[] approved)
    {
        if (refreshed.Length != approved.Length) return false;
        for (int i = 0; i < approved.Length; i++)
        {
            if (!string.Equals(refreshed[i].Id, approved[i].Id, StringComparison.Ordinal)
                || refreshed[i].Link != approved[i].Link
                || !refreshed[i].Members.SequenceEqual(approved[i].Members, StringComparer.Ordinal))
                return false;
        }
        return true;
    }

    public async Task<ExactSendOutcome> SendWithExactMatch(
        Selection review, string localKey, string adminCookie, StateStore store,
        IProgress<string>? progress, CancellationToken stop, string? operationSeed = null,
        Func<ExactMatchSummary, Task<bool>>? approveUpdates = null)
    {
        var compared = await CompareExactBySha(review, localKey, adminCookie, progress, stop).ConfigureAwait(false);
        int namesApplied = 0, linksApplied = 0;
        var matchedIds = new HashSet<string>(compared.MatchedIds, StringComparer.Ordinal);
        var disputedIds = new HashSet<string>(compared.DisputedIds, StringComparer.Ordinal);

        if (compared.Pages.Count > 0)
        {
            if (approveUpdates == null)
                throw new ImportProblem("Explicit administrator approval is required before updating links or names.");
            bool approved = await approveUpdates(compared.Summary).ConfigureAwait(false);
            if (!approved)
                throw new OperationCanceledException(stop);
            var applied = await ApplyExactUpdates(review, localKey, adminCookie, compared, progress, stop, operationSeed).ConfigureAwait(false);
            namesApplied = applied.NamesAdded;
            linksApplied = applied.LinksAdded;
            matchedIds.UnionWith(applied.MatchedIds);
            disputedIds.UnionWith(applied.DisputedIds);
        }

        long uploadedBytes = 0;
        var uploadOutcome = await SendWithStateInternal(review, localKey, store, progress, stop,
            matchedIds, disputedIds, bytes => uploadedBytes += bytes).ConfigureAwait(false);
        return new ExactSendOutcome(
            uploadOutcome,
            namesApplied,
            linksApplied,
            compared.Summary.AlreadyInAlbum,
            compared.Summary.UnresolvedOrHidden,
            uploadedBytes);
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
        await VerifyAlbum(review, stop);
        var url = review.Album.Address;
        var source = library.Source;
        string key = library.LibraryId(localKey);
        var toAsk = selected
            .Select(c => new Item(c, Library.Digest(key + "\n" + c.Photo.Relative), review.DateHint(c.Photo)))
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

    private async Task<bool> TryEnqueueBatch(
        Uri url, string batch, string runToken, IReadOnlyList<Item> items, Selection? review,
        bool allowAlreadySealed, int priorSentCount, IProgress<string>? progress, CancellationToken stop)
    {
        var photos = BuildFinishPhotos(items, review);
        QueueReceipt receipt;
        try
        {
            receipt = await WithRetry(
                () => Request<QueueReceipt>(new(url, $"api/import/batches/{batch}/queue"),
                    Body(new { run = runToken, photos }), HttpStatusCode.Accepted, stop),
                progress, stop).ConfigureAwait(false);
        }
        catch (StatusProblem problem) when (allowAlreadySealed
            && problem.Code == HttpStatusCode.BadRequest
            && string.Equals(problem.ServerError, "Invalid request", StringComparison.OrdinalIgnoreCase))
        {
            string? serverState = await ProbeServerRunState(
                url, runToken, priorSentCount, includeProcessing: false, progress, stop).ConfigureAwait(false);
            if (serverState != null && !string.Equals(serverState, "receiving", StringComparison.Ordinal))
                return false;
            throw new ImportProblem(problem.Message);
        }
        catch (StatusProblem problem)
        {
            throw new ImportProblem(problem.Message);
        }
        if (receipt.Accepted != items.Count)
            throw Unexpected();
        return true;
    }

    private async Task<string?> ProbeServerRunState(
        Uri url, string runToken, int expectedTotal, bool includeProcessing,
        IProgress<string>? progress, CancellationToken stop)
    {
        try
        {
            var query = new Dictionary<string, object> { ["run"] = runToken };
            if (includeProcessing) query["includeProcessing"] = true;
            var report = await WithRetry(
                () => Request<RunStatusReport>(new(url, "api/import/runs/status"), Body(query), HttpStatusCode.OK, stop),
                progress, stop).ConfigureAwait(false);
            ValidateRunReport(report, expectedTotal, includeProcessing);
            return report.State;
        }
        catch (StatusProblem problem) when (problem.Code == HttpStatusCode.NotFound)
        {
            return null;
        }
        catch (StatusProblem problem)
        {
            throw new ImportProblem(problem.Message);
        }
    }

    private async Task<int> LookupQueuedBatchAccepted(
        Uri url, string runToken, string batch, IProgress<string>? progress, CancellationToken stop)
    {
        try
        {
            var reply = await WithRetry(
                () => Request<QueueReceipt>(new(url, "api/import/runs/status"),
                    Body(new { run = runToken, batch }), HttpStatusCode.OK, stop),
                progress, stop).ConfigureAwait(false);
            if (reply.Accepted < 0) throw Unexpected();
            return reply.Accepted;
        }
        catch (StatusProblem problem)
        {
            throw new ImportProblem(problem.Message);
        }
    }

    private static void ValidateRunReport(RunStatusReport report, int expectedTotal, bool includeProcessing)
    {
        if (report.Total != expectedTotal
            || report.Checked < 0 || report.Checked > expectedTotal
            || report.Blocked < 0 || report.Blocked > expectedTotal
            || report.Added < 0 || report.AlreadyInAlbum < 0 || report.Waiting < 0 || report.Failed < 0)
            throw Unexpected();

        long resolved = (long)report.Added + report.AlreadyInAlbum + report.Waiting + report.Failed;
        if (resolved > report.Checked || resolved > expectedTotal)
            throw Unexpected();
        if (report.State is not ("receiving" or "processing" or "complete" or "attention"))
            throw Unexpected();
        if ((report.State == "attention") != (report.Blocked > 0))
            throw Unexpected();
        if (report.State == "complete" && resolved != expectedTotal)
            throw Unexpected();
        if (report.SecondsRemaining is int eta && (eta <= 0 || eta >= 1_000_000_000))
            throw Unexpected();

        if (report.Processing is { } proc)
        {
            if (proc.State is not ("processing" or "complete" or "attention") || proc.Stages == null)
                throw Unexpected();
            if (proc.Stages.Select(s => s.Module).Distinct(StringComparer.Ordinal).Count() != proc.Stages.Length)
                throw Unexpected();
            foreach (var stage in proc.Stages)
            {
                if (stage == null
                    || stage.Module is not ("documents" or "nudity" or "privacy" or "faces" or "series" or "covers" or "video")
                    || stage.Total <= 0 || stage.Done < 0 || stage.Done > stage.Total)
                    throw Unexpected();
            }
            if (proc.State == "complete" && proc.Stages.Any(s => s.Active || s.Failed || s.Done != s.Total))
                throw Unexpected();
            if (proc.SecondsRemaining is int peta && (peta <= 0 || peta >= 1_000_000_000))
                throw Unexpected();
        }
        else if (includeProcessing && report.State == "complete")
        {
            throw Unexpected();
        }
    }

    private async Task CollectDeliveryReceipts(
        Uri url, SavedDelivery delivery, int waitingTotal, Dictionary<string, SavedReceipt> receipts,
        IProgress<string>? progress, CancellationToken stop)
    {
        var sentById = new Dictionary<string, string>(StringComparer.Ordinal);
        foreach (var s in delivery.Sent)
        {
            if (!sentById.TryAdd(s.Id, s.Revision))
                throw Unexpected();
        }
        var seen = new HashSet<string>(StringComparer.Ordinal);
        foreach (var batch in delivery.Batches)
        {
            State settled;
            try
            {
                settled = await WithRetry(
                    () => Request<State>(new(url, $"api/uploads/batches/{batch}"), null, HttpStatusCode.OK, stop),
                    progress, stop).ConfigureAwait(false);
            }
            catch (StatusProblem problem)
            {
                throw new ImportProblem(problem.Message);
            }
            foreach (var file in settled.Files)
            {
                if (file.Status is not ("ready" or "duplicate" or "similar" or "document" or "removed"
                    or "error" or "published" or "dismissed" or "deleted"))
                    throw Unexpected();
                if (!sentById.TryGetValue(file.Id, out var rev) || !seen.Add(file.Id))
                    throw Unexpected();
                string outcome = file.Status switch
                {
                    "error" => "failed",
                    "published" or "duplicate" or "dismissed" or "deleted" or "removed" => "confirmed",
                    "ready" when waitingTotal == 0 => "confirmed",
                    _ => "waiting"
                };
                receipts[file.Id] = new SavedReceipt(rev, outcome);
            }
        }
        if (seen.Count != sentById.Count)
            throw Unexpected();
    }

    private async Task<(Summary Summary, string? Warning)> FollowDeliveryCore(
        Uri url, bool includeProcessing, SavedDelivery delivery, Dictionary<string, SavedReceipt> receipts,
        Action<SavedDelivery?> saveDelivery, IProgress<string>? progress, IProgress<BackgroundRunProgress>? runProgress,
        CancellationToken stop, TimeSpan? pollInterval, Func<SavedDelivery, Task>? onSealed = null)
    {
        if (string.IsNullOrEmpty(delivery.Run) || !Regex.IsMatch(delivery.Run, @"\A[a-f0-9]{32}\z") || delivery.Sent.Length == 0 || delivery.Batches.Length == 0)
            throw Unexpected();

        string runToken = delivery.Run;
        int count = delivery.Sent.Length;
        bool needSeal = !delivery.Sealed;
        var current = delivery;
        var delay = pollInterval ?? TimeSpan.FromSeconds(2);
        RunStatusReport latestReport;
        string? processingWarning = null;

        while (true)
        {
            stop.ThrowIfCancellationRequested();
            var query = new Dictionary<string, object> { ["run"] = runToken };
            if (needSeal) query["seal"] = count;
            if (includeProcessing) query["includeProcessing"] = true;

            try
            {
                latestReport = await WithRetry(
                    () => Request<RunStatusReport>(new(url, "api/import/runs/status"), Body(query), HttpStatusCode.OK, stop),
                    progress, stop).ConfigureAwait(false);
            }
            catch (StatusProblem problem)
            {
                throw new ImportProblem(problem.Message);
            }

            ValidateRunReport(latestReport, count, includeProcessing);
            if (needSeal)
            {
                current = current with { Sealed = true };
                saveDelivery(current);
                needSeal = false;
            }
            if (onSealed != null) { await onSealed(current).ConfigureAwait(false); onSealed = null; }

            bool trackingProc = latestReport.Processing != null;
            var stages = latestReport.Processing?.Stages ?? [];
            int? eta = latestReport.Processing?.SecondsRemaining ?? latestReport.SecondsRemaining;
            var snapshot = new BackgroundRunProgress(
                trackingProc ? latestReport.Processing!.State : latestReport.State,
                HandedOff: true,
                TrackingProcessing: trackingProc,
                Total: count,
                Checked: latestReport.Checked,
                Added: current.EarlierAdded + latestReport.Added,
                AlreadyInAlbum: current.EarlierAlreadyInAlbum + latestReport.AlreadyInAlbum,
                Waiting: current.EarlierWaiting + latestReport.Waiting,
                Failed: current.EarlierFailed + latestReport.Failed,
                Blocked: latestReport.Blocked,
                SecondsRemaining: eta,
                Stages: stages);
            runProgress?.Report(snapshot);

            if (trackingProc)
            {
                var activeStage = stages.FirstOrDefault(s => s.Active) ?? stages.FirstOrDefault(s => s.Done < s.Total);
                string stageSuffix = activeStage != null
                    ? $" · {activeStage.Label(false)} {activeStage.Done:N0}/{activeStage.Total:N0}"
                    : "";
                progress?.Report($"Organizing your photos{stageSuffix}");
            }
            else
            {
                progress?.Report($"The album is processing your photos · {latestReport.Checked:N0} of {count:N0}");
            }

            if (latestReport.State == "attention")
            {
                string codeSuffix = latestReport.FailureCodes is { Length: > 0 } codes
                    ? $" ({string.Join(", ", codes.Where(c => !string.IsNullOrWhiteSpace(c)))})"
                    : "";
                throw new ImportProblem(
                    "The album needs attention. Check Imports in the admin activity log before sending again." + codeSuffix);
            }

            if (latestReport.State == "complete")
            {
                if (!includeProcessing || latestReport.Processing == null || latestReport.Processing.State == "complete")
                    break;
                if (latestReport.Processing.State == "attention")
                {
                    processingWarning = "Photos were added, but some background checks need attention on the album’s admin page.";
                    break;
                }
            }

            if (delay > TimeSpan.Zero)
                await Task.Delay(delay, stop).ConfigureAwait(false);
        }

        await CollectDeliveryReceipts(url, current, latestReport.Waiting, receipts, progress, stop).ConfigureAwait(false);
        saveDelivery(null);
        return (
            new Summary(
                current.EarlierAdded + latestReport.Added,
                current.EarlierAlreadyInAlbum + latestReport.AlreadyInAlbum,
                current.EarlierWaiting + latestReport.Waiting,
                current.EarlierFailed + latestReport.Failed,
                current.EarlierRefused),
            processingWarning);
    }

    public async Task<SendOutcome> FollowDelivery(
        Uri address, StateStore store, IProgress<string>? progress = null,
        IProgress<BackgroundRunProgress>? runProgress = null, CancellationToken stop = default,
        TimeSpan? pollInterval = null)
    {
        var dest = await Connect(address.AbsoluteUri, stop).ConfigureAwait(false);
        if (!dest.Info.BackgroundImport)
            throw new ImportProblem("The album or its members changed. Reconnect and review your choices.");
        var saved = store.Load(dest.Address, dest.Info.AlbumId, dest.Info.Generation);
        if (saved?.Delivery is not { Sealed: true, Sent.Length: > 0 } delivery || saved.Pending != null)
            throw new ImportProblem("Saved import state could not be read. Review your choices again.");
        var receipts = new Dictionary<string, SavedReceipt>(saved.Receipts, StringComparer.Ordinal);
        void SaveDeliveryOnly(SavedDelivery? nextDelivery)
        {
            var updated = saved with
            {
                Delivery = nextDelivery,
                Pending = null,
                Receipts = new Dictionary<string, SavedReceipt>(receipts, StringComparer.Ordinal)
            };
            store.Save(updated);
            saved = updated;
        }
        var (summary, warning) = await FollowDeliveryCore(
            dest.Address, dest.Info.ProcessingProgress, delivery, receipts, SaveDeliveryOnly,
            progress, runProgress, stop, pollInterval, d => OnSealed(dest.Address, store, d, x => saved = x, stop)).ConfigureAwait(false);
        return new SendOutcome(summary, ResumeReport.Empty, [], warning);
    }

    private static HttpContent BatchCreateBody(string src, string libKey, Selection sel)
    {
        var payload = new Dictionary<string, object?>
        {
            ["source"] = src,
            ["library"] = libKey
        };
        if (sel.Album.Info.RecordsSenders && !string.IsNullOrWhiteSpace(sel.SenderId))
            payload["sender"] = sel.SenderId;
        if (sel.Scans is { } scans && sel.Album.Info.Scans)
            payload["scans"] = new { year = scans.Year, folder = scans.Folder };
        if (sel.BatchMinimum is { } minimum) payload["minimumMembers"] = minimum;
        return Body(payload);
    }

    private static (List<Item> Keep, ResumeReport Report) ReconcilePending(
        PendingBatch pending, Selection review, IReadOnlySet<string> receivedByAlbum)
    {
        var freshByRelative = review.Library.Photos.ToDictionary(p => p.Relative, StringComparer.OrdinalIgnoreCase);
        var validMembers = review.Album.Info.Members.Select(m => m.Id).ToHashSet(StringComparer.Ordinal);
        var acknowledged = pending.Acknowledged.ToHashSet(StringComparer.Ordinal);
        var keep = new List<Item>();
        int edited = 0, deleted = 0, changed = 0, blocked = 0, blockedReceived = 0;

        foreach (var item in pending.Items)
        {
            if (!freshByRelative.TryGetValue(item.Relative, out var fresh))
            {
                deleted++;
                continue;
            }
            if (review.IsBlocked(fresh))
            {
                blocked++;
                if (receivedByAlbum.Contains(item.Id) || acknowledged.Contains(item.Id))
                    blockedReceived++;
                continue;
            }
            if (fresh.Bytes != item.Bytes || fresh.Modified != item.Modified
                || !fresh.Data.People.SequenceEqual(item.People) || fresh.Data.Location != item.Location)
            {
                edited++;
                continue;
            }
            var currentChoice = review.Get(fresh);
            if (currentChoice == null
                || currentChoice.Recognize != item.Recognize
                || !currentChoice.Members.SequenceEqual(item.Members)
                || item.Members.Any(id => !validMembers.Contains(id))
                || (item.Recognize && pending.MinimumMembers != review.BatchMinimum)      // a batch keeps the rule it was opened with
                || (item.Recognize && (item.Members.Length != 0 || fresh.Data.People.Length != 0 || !review.Album.Info.UnlabelledImport))
                || review.DateHint(fresh) != item.DateHint)
            {
                changed++;
                continue;
            }
            keep.Add(new Item(currentChoice, item.Id, item.DateHint));
        }

        return (keep, new ResumeReport(keep.Count, edited, deleted, changed, blocked, blockedReceived));
    }

    private static void RecordReceipts(Dictionary<string, SavedReceipt> receipts, IReadOnlyList<Item> items, State settled, int waitingCount = 0)
    {
        var statuses = settled.Files.ToDictionary(f => f.Id, f => f.Status, StringComparer.Ordinal);
        foreach (var item in items)
        {
            string status = statuses.GetValueOrDefault(item.Id, "ready");
            string outcome = status switch
            {
                "similar" or "document" => "waiting",
                "error" => "failed",
                "ready" when item.Choice.Recognize && waitingCount > 0 => "waiting",
                "ready" or "published" or "duplicate" or "dismissed" or "deleted" or "removed" => "confirmed",
                _ => "confirmed"
            };
            receipts[item.Id] = new SavedReceipt(item.Choice.Photo.Revision, outcome);
        }
    }

    private static PendingBatch BuildPending(
        string batchId, string source, string libraryId, string root, IReadOnlyList<Item> items,
        IEnumerable<string> acknowledged, IEnumerable<string>? allowedSourceIds = null, IEnumerable<string>? skippedIds = null, int? minimum = null) =>
        new(
            batchId,
            source,
            libraryId,
            root,
            items.Select(i => new PendingItem(
                i.Id, i.Choice.Photo.Relative, i.Choice.Photo.Bytes, i.Choice.Photo.Modified,
                [.. i.Choice.Members], i.DateHint, i.Choice.Photo.Data.Location, [.. i.Choice.Photo.Data.People], i.Choice.Recognize)).ToArray(),
            acknowledged.Distinct(StringComparer.Ordinal).ToArray(),
            allowedSourceIds?.Distinct(StringComparer.Ordinal).ToArray(),
            skippedIds?.Distinct(StringComparer.Ordinal).ToArray(),
            minimum);

    private static string ChoiceSignature(IEnumerable<string> members, bool recognize, string? dateHint) =>
        string.Join(",", members.OrderBy(m => m, StringComparer.Ordinal)) + "|" + (recognize ? "1" : "0") + "|" + (dateHint ?? "");

    private static SavedDelivery AppendBatchToDelivery(
        SavedDelivery delivery, string batchId, IEnumerable<(string Id, string Revision, string? ChoiceSignature)> acceptedItems)
    {
        var batches = delivery.Batches.Contains(batchId, StringComparer.Ordinal)
            ? delivery.Batches
            : [.. delivery.Batches, batchId];
        var sentById = delivery.Sent.ToDictionary(s => s.Id, s => s.Revision, StringComparer.Ordinal);
        var nextSent = delivery.Sent.ToList();
        foreach (var (id, rev, sig) in acceptedItems)
        {
            if (!sentById.ContainsKey(id))
            {
                sentById[id] = rev;
                nextSent.Add(new SavedSentItem(id, rev, sig));
            }
        }
        return delivery with { Batches = batches, Sent = [.. nextSent] };
    }

    public Task<SendOutcome> SendWithState(
        Selection review, string localKey, StateStore store, IProgress<string>? progress, CancellationToken stop,
        IReadOnlySet<string>? preMatchedIds = null, IReadOnlySet<string>? disputedIds = null, Action<long>? onBytesUploaded = null,
        IProgress<BackgroundRunProgress>? runProgress = null, TimeSpan? pollInterval = null) =>
        SendWithStateInternal(review, localKey, store, progress, stop, preMatchedIds, disputedIds, onBytesUploaded, runProgress, pollInterval);

    private async Task<SendOutcome> SendWithStateInternal(
        Selection review, string localKey, StateStore store, IProgress<string>? progress, CancellationToken stop,
        IReadOnlySet<string>? preMatchedIds, IReadOnlySet<string>? disputedIds, Action<long>? onBytesUploaded,
        IProgress<BackgroundRunProgress>? runProgress = null, TimeSpan? pollInterval = null)
    {
        review.ClearComparison();
        var url = review.Album.Address;
        var source = review.Library.Source;
        string key = review.Library.LibraryId(localKey);
        var saved = store.Load(url, review.Album.Info.AlbumId, review.Album.Info.Generation);
        var receipts = saved != null
            ? new Dictionary<string, SavedReceipt>(saved.Receipts, StringComparer.Ordinal)
            : new Dictionary<string, SavedReceipt>(StringComparer.Ordinal);

        SavedDelivery? activeDelivery = saved?.Delivery is { } savedDel
            && string.Equals(savedDel.Source, source, StringComparison.Ordinal)
            && string.Equals(savedDel.LibraryId, key, StringComparison.Ordinal)
            && string.Equals(savedDel.Root, review.Library.Root, StringComparison.OrdinalIgnoreCase)
            ? savedDel
            : null;

        var total = new Summary(0, 0, 0, 0);
        var resumeReport = ResumeReport.Empty;
        var skippedFiles = new List<SkippedFile>();

        void SaveCheckpoint(PendingBatch? currentPending, SavedDelivery? currentDelivery = null, bool updateDelivery = false)
        {
            var nextDelivery = updateDelivery ? currentDelivery : activeDelivery;
            activeDelivery = nextDelivery;
            var activeRun = saved?.ActiveRun;
            if (activeRun != null && !activeRun.PhotosLeftOut
                && (skippedFiles.Count > 0 || resumeReport.DroppedDeleted > 0 || total.UnresolvedFailures > 0))
                activeRun = activeRun with { PhotosLeftOut = true };
            var exported = review.ExportState(saved) with
            {
                Pending = currentPending,
                Delivery = nextDelivery,
                ActiveRun = activeRun,
                Receipts = new Dictionary<string, SavedReceipt>(receipts, StringComparer.Ordinal)
            };
            store.Save(exported);
            saved = exported;
        }

        string? earlierWarning = null;
        Summary? earlierRunSummary = null;

        // If a previous background run was sealed (or already sealed on the server before a local crash),
        // follow it to completion, clear it, and then continue if the current selection includes new photos.
        if (activeDelivery is { Sent.Length: > 0 } && saved?.Pending == null)
        {
            var destForFollow = await WithRetry(() => VerifyAlbum(review, stop), progress, stop).ConfigureAwait(false);
            if (!destForFollow.Info.BackgroundImport)
                throw new ImportProblem("The album or its members changed. Reconnect and review your choices.");

            if (!activeDelivery.Sealed)
            {
                string? remoteState = await ProbeServerRunState(
                    url, activeDelivery.Run, activeDelivery.Sent.Length, destForFollow.Info.ProcessingProgress,
                    progress, stop).ConfigureAwait(false);
                if (remoteState == null)
                {
                    SaveCheckpoint(null, null, updateDelivery: true);
                }
                else if (remoteState != "receiving")
                {
                    activeDelivery = activeDelivery with { Sealed = true };
                    SaveCheckpoint(null, activeDelivery, updateDelivery: true);
                }
            }

            if (activeDelivery is { Sealed: true, Sent.Length: > 0 } sealedDelivery)
            {
                var (followedSummary, followedWarning) = await FollowDeliveryCore(
                    url, destForFollow.Info.ProcessingProgress, sealedDelivery, receipts,
                    d => SaveCheckpoint(null, d, updateDelivery: true),
                    progress, runProgress, stop, pollInterval).ConfigureAwait(false);

                var oldSentById = sealedDelivery.Sent.ToDictionary(s => s.Id, StringComparer.Ordinal);
                bool hasNewSelection = review.Count > 0 && review.Reviewed()
                    .Select(c => (Choice: c, Id: Library.Digest(key + "\n" + c.Photo.Relative)))
                    .Where(x => (preMatchedIds == null || !preMatchedIds.Contains(x.Id))
                              && (disputedIds == null || !disputedIds.Contains(x.Id)))
                    .Any(x => !oldSentById.TryGetValue(x.Id, out var prev)
                           || !string.Equals(prev.Revision, x.Choice.Photo.Revision, StringComparison.Ordinal)
                           || (prev.ChoiceSignature != null
                               && !string.Equals(prev.ChoiceSignature,
                                   ChoiceSignature(x.Choice.Members, x.Choice.Recognize, review.DateHint(x.Choice.Photo)),
                                   StringComparison.Ordinal)));
                if (!hasNewSelection)
                    return new SendOutcome(followedSummary, ResumeReport.Empty, [], followedWarning);

                earlierRunSummary = followedSummary;
                earlierWarning = followedWarning;
            }
        }

        if (!Directory.Exists(review.Library.Root))
            throw new ImportProblem("The chosen photo folder is no longer available. Reconnect the drive or check the folder, then choose Resume import.");
        if (review.Library.IncompleteTakeout)
            throw new ImportProblem("Part of this Google Takeout export could not be read. Restore it and scan again. Nothing was sent.");
        progress?.Report("Checking the export for missing parts…");
        await Task.Run(() => review.Library.CheckNothingLost(stop), stop);

        var verifiedDest = await WithRetry(() => VerifyAlbum(review, stop), progress, stop).ConfigureAwait(false);
        bool useBackgroundQueue = verifiedDest.Info.BackgroundImport;
        if (activeDelivery != null && !useBackgroundQueue)
            throw new ImportProblem("The album or its members changed. Reconnect and review your choices.");

        var handledInPending = new HashSet<string>(StringComparer.Ordinal);
        bool hadPending = false;
        HashSet<string>? pendingAllowedIds = null;

        void SaveRemainingScope(IReadOnlyCollection<string>? scopeIds)
        {
            if (scopeIds == null)
            {
                SaveCheckpoint(null);
                return;
            }
            var remainingScope = scopeIds.Where(id => !handledInPending.Contains(id)).ToHashSet(StringComparer.Ordinal);
            if (remainingScope.Count == 0 || review.Count == 0)
            {
                SaveCheckpoint(null);
                return;
            }
            var nextItems = review.Reviewed()
                .Select(c => new Item(c, Library.Digest(key + "\n" + c.Photo.Relative), review.DateHint(c.Photo)))
                .Where(i => remainingScope.Contains(i.Id))
                .ToArray();
            if (nextItems.Length == 0)
                SaveCheckpoint(null);
            else
                SaveCheckpoint(BuildPending("", source, key, review.Library.Root, nextItems, [], remainingScope));
        }

        // Durable handoff recovery (recoverHandoff): if a crash or disconnect happened right after POST /queue
        // succeeded on the server before the local checkpoint cleared Pending, reconcile via /api/import/runs/status.
        if (activeDelivery != null && !activeDelivery.Sealed
            && saved?.Pending is { } handoffPending
            && string.Equals(handoffPending.Source, source, StringComparison.Ordinal)
            && string.Equals(handoffPending.LibraryId, key, StringComparison.Ordinal)
            && string.Equals(handoffPending.Root, review.Library.Root, StringComparison.OrdinalIgnoreCase)
            && !string.IsNullOrEmpty(handoffPending.BatchId)
            && handoffPending.Acknowledged.Length > 0
            && handoffPending.Acknowledged.Length + (handoffPending.SkippedIds?.Length ?? 0) == handoffPending.Items.Length)
        {
            int accepted = await LookupQueuedBatchAccepted(url, activeDelivery.Run, handoffPending.BatchId, progress, stop).ConfigureAwait(false);
            if (accepted > 0)
            {
                if (accepted != handoffPending.Acknowledged.Length)
                    throw Unexpected();
                hadPending = true;
                if (handoffPending.AllowedSourceIds != null)
                    pendingAllowedIds = handoffPending.AllowedSourceIds.ToHashSet(StringComparer.Ordinal);
                var ackSet = handoffPending.Acknowledged.ToHashSet(StringComparer.Ordinal);
                var acceptedPairs = handoffPending.Items
                    .Where(i => ackSet.Contains(i.Id))
                    .Select(i => (
                        i.Id,
                        i.Modified.ToString("yyyy-MM-dd'T'HH:mm:ss.ffffff'Z'", System.Globalization.CultureInfo.InvariantCulture),
                        (string?)ChoiceSignature(i.Members, i.Recognize, i.DateHint)));
                var recoveredDelivery = AppendBatchToDelivery(activeDelivery, handoffPending.BatchId, acceptedPairs);
                foreach (var ackId in ackSet)
                    handledInPending.Add(ackId);
                activeDelivery = recoveredDelivery;
                SaveRemainingScope(pendingAllowedIds);
            }
        }

        if (saved?.Pending is { } pending
            && string.Equals(pending.Source, source, StringComparison.Ordinal)
            && string.Equals(pending.LibraryId, key, StringComparison.Ordinal)
            && string.Equals(pending.Root, review.Library.Root, StringComparison.OrdinalIgnoreCase))
        {
            hadPending = true;
            if (pending.AllowedSourceIds != null)
                pendingAllowedIds = pending.AllowedSourceIds.ToHashSet(StringComparer.Ordinal);

            if (!string.IsNullOrEmpty(pending.BatchId))
            {
                var endpoint = new Uri(url, $"api/uploads/batches/{pending.BatchId}");
                State? remote = null;
                try
                {
                    remote = await WithRetry(() => Request<State>(endpoint, null, HttpStatusCode.OK, stop), progress, stop);
                }
                catch (StatusProblem problem) when (problem.Code == HttpStatusCode.NotFound)
                {
                    SaveRemainingScope(pendingAllowedIds);
                }
                catch (StatusProblem problem)
                {
                    throw new ImportProblem(problem.Message);
                }

                if (remote != null)
                {
                    if (remote.Published)
                    {
                        SaveRemainingScope(pendingAllowedIds);
                    }
                    else
                    {
                        var received = remote.Files.Select(f => f.Id).ToHashSet(StringComparer.Ordinal);
                        var (keepItems, report) = ReconcilePending(pending, review, received);
                        resumeReport = report;
                        var keepIds = keepItems.Select(i => i.Id).ToHashSet(StringComparer.Ordinal);
                        bool foreignReceived = received.Except(keepIds).Any();
                        if (keepItems.Count == 0 || foreignReceived)
                        {
                            // Finishing closes the whole batch on the server; if the album already received any file
                            // that no longer fits, leave the old batch unfinished and send all current choices in a new batch.
                            SaveRemainingScope(pendingAllowedIds);
                        }
                        else
                        {
                            // If a legacy pre-upgrade batch already had all its files uploaded before backgroundImport
                            // was enabled (activeDelivery == null), finish it via /finish before switching to /queue.
                            bool queueThisResumedBatch = useBackgroundQueue
                                && (activeDelivery != null || received.Count < keepItems.Count);
                            var readyToFinish = new List<Item>();
                            var batchSkippedIds = new List<string>();
                            int sent = 0;
                            foreach (var item in keepItems)
                            {
                                stop.ThrowIfCancellationRequested();
                                progress?.Report($"Resuming batch · photo {++sent:N0} of {keepItems.Count:N0}…");
                                if (received.Contains(item.Id))
                                {
                                    readyToFinish.Add(item);
                                    continue;
                                }
                                var skip = await TryUploadResilient(endpoint, item, review.Library.Root, review.Album.Limits.MaxFileBytes, progress, stop);
                                if (skip is { } reason)
                                {
                                    skippedFiles.Add(new SkippedFile(item.Choice.Photo.Relative, reason));
                                    batchSkippedIds.Add(item.Id);
                                    handledInPending.Add(item.Id);
                                    continue;
                                }
                                onBytesUploaded?.Invoke(item.Choice.Photo.Bytes);
                                readyToFinish.Add(item);
                            }

                            if (readyToFinish.Count > 0)
                            {
                                if (queueThisResumedBatch)
                                {
                                    activeDelivery ??= new SavedDelivery(
                                        RandomNumberGenerator.GetHexString(32, lowercase: true),
                                        source, key, review.Library.Root, [], []);
                                    var resumedPending = BuildPending(pending.BatchId, source, key, review.Library.Root, keepItems,
                                        readyToFinish.Select(i => i.Id), pendingAllowedIds, batchSkippedIds, pending.MinimumMembers);
                                    SaveCheckpoint(resumedPending, activeDelivery, updateDelivery: true);
                                    if (!await TryEnqueueBatch(url, pending.BatchId, activeDelivery.Run, readyToFinish, review,
                                        allowAlreadySealed: activeDelivery.Sent.Length > 0, activeDelivery.Sent.Length, progress, stop).ConfigureAwait(false))
                                    {
                                        var alreadySealed = activeDelivery with { Sealed = true };
                                        var (priorSum, priorWarn) = await FollowDeliveryCore(
                                            url, verifiedDest.Info.ProcessingProgress, alreadySealed, receipts,
                                            d => SaveCheckpoint(resumedPending, d, updateDelivery: true),
                                            progress, runProgress, stop, pollInterval).ConfigureAwait(false);
                                        earlierWarning ??= priorWarn;
                                        total = total.Plus(priorSum);
                                        activeDelivery = new SavedDelivery(
                                            RandomNumberGenerator.GetHexString(32, lowercase: true),
                                            source, key, review.Library.Root, [], []);
                                        SaveCheckpoint(resumedPending, activeDelivery, updateDelivery: true);
                                        await TryEnqueueBatch(url, pending.BatchId, activeDelivery.Run, readyToFinish, review,
                                            allowAlreadySealed: false, 0, progress, stop).ConfigureAwait(false);
                                    }
                                    activeDelivery = AppendBatchToDelivery(activeDelivery, pending.BatchId,
                                        readyToFinish.Select(i => (
                                            i.Id,
                                            i.Choice.Photo.Revision,
                                            (string?)ChoiceSignature(i.Choice.Members, i.Choice.Recognize, i.DateHint))));
                                    foreach (var item in readyToFinish) handledInPending.Add(item.Id);
                                }
                                else
                                {
                                    progress?.Report($"Album checking resumed batch · {readyToFinish.Count:N0} photos");
                                    var settled = await PollBatch(endpoint, readyToFinish.Select(i => i.Id).ToArray(),
                                        allowExtraFiles: false, stop, progress, retry: true);
                                    var result = await FinishBatch(url, pending.BatchId, readyToFinish, stop, progress, retry: true, review: review);
                                    total = total.Plus(result);
                                    RecordReceipts(receipts, readyToFinish, settled, result.Waiting);
                                    foreach (var item in readyToFinish) handledInPending.Add(item.Id);
                                }
                            }
                            SaveRemainingScope(pendingAllowedIds);
                        }
                    }
                }
            }
        }

        if (activeDelivery != null)
        {
            foreach (var s in activeDelivery.Sent)
                handledInPending.Add(s.Id);
        }

        if (review.Count == 0)
        {
            if (activeDelivery is { Sent.Length: > 0 })
            {
                var queuedOnly = activeDelivery with
                {
                    EarlierAdded = activeDelivery.EarlierAdded + total.Added,
                    EarlierAlreadyInAlbum = activeDelivery.EarlierAlreadyInAlbum + total.AlreadyInAlbum,
                    EarlierWaiting = activeDelivery.EarlierWaiting + total.Waiting,
                    EarlierFailed = activeDelivery.EarlierFailed + total.Failed,
                    EarlierRefused = activeDelivery.EarlierRefused + total.Refused
                };
                var (finalFromPending, warnFromPending) = await FollowDeliveryCore(
                    url, verifiedDest.Info.ProcessingProgress, queuedOnly, receipts,
                    d => SaveCheckpoint(null, d, updateDelivery: true),
                    progress, runProgress, stop, pollInterval).ConfigureAwait(false);
                return new SendOutcome(finalFromPending, resumeReport, [.. skippedFiles], warnFromPending ?? earlierWarning, earlierRunSummary);
            }
            if (hadPending)
            {
                if (saved?.Pending != null || activeDelivery != null)
                    SaveCheckpoint(null, null, updateDelivery: true);
                return new SendOutcome(total, resumeReport, [.. skippedFiles], earlierWarning, earlierRunSummary);
            }
            review.Reviewed(); // preserves standard error when nothing was ever selected
        }

        var selected = review.Reviewed();
        var allSelectedItems = selected
            .Select(c => new Item(c, Library.Digest(key + "\n" + c.Photo.Relative), review.DateHint(c.Photo)))
            .Where(f => !handledInPending.Contains(f.Id))
            .ToArray();
        bool freshExact = preMatchedIds != null || disputedIds != null;
        int preMatchedCount = preMatchedIds == null ? 0 : allSelectedItems.Count(f => preMatchedIds.Contains(f.Id));
        HashSet<string>? allowedIds;
        Item[] toAsk;
        if (freshExact)
        {
            toAsk = allSelectedItems
                .Where(f => (preMatchedIds == null || !preMatchedIds.Contains(f.Id))
                         && (disputedIds == null || !disputedIds.Contains(f.Id)))
                .ToArray();
            // Narrowed send scope (exact matches and/or disputed photos excluded) is checkpointed before any batch
            // is created so restarting and resuming after declined links never widens the send to skipped photos.
            allowedIds = toAsk.Length < allSelectedItems.Length
                ? toAsk.Select(f => f.Id).ToHashSet(StringComparer.Ordinal)
                : null;
        }
        else
        {
            allowedIds = pendingAllowedIds;
            toAsk = allowedIds == null
                ? allSelectedItems
                : allSelectedItems.Where(f => allowedIds.Contains(f.Id)).ToArray();
        }

        if (toAsk.Length == 0)
        {
            total = total.Plus(new Summary(0, preMatchedCount, 0, 0));
            if (activeDelivery is { Sent.Length: > 0 })
            {
                var readyDelivery = activeDelivery with
                {
                    EarlierAdded = activeDelivery.EarlierAdded + total.Added,
                    EarlierAlreadyInAlbum = activeDelivery.EarlierAlreadyInAlbum + total.AlreadyInAlbum,
                    EarlierWaiting = activeDelivery.EarlierWaiting + total.Waiting,
                    EarlierFailed = activeDelivery.EarlierFailed + total.Failed,
                    EarlierRefused = activeDelivery.EarlierRefused + total.Refused
                };
                var (followed, followedWarn) = await FollowDeliveryCore(
                    url, verifiedDest.Info.ProcessingProgress, readyDelivery, receipts,
                    d => SaveCheckpoint(null, d, updateDelivery: true),
                    progress, runProgress, stop, pollInterval).ConfigureAwait(false);
                return new SendOutcome(followed, resumeReport, [.. skippedFiles], followedWarn ?? earlierWarning, earlierRunSummary);
            }
            if (saved?.Pending != null || activeDelivery != null)
                SaveCheckpoint(null, null, updateDelivery: true);
            return new SendOutcome(total, resumeReport, [.. skippedFiles], earlierWarning, earlierRunSummary);
        }

        if (allowedIds != null && (saved?.Pending == null || !string.IsNullOrEmpty(saved.Pending.BatchId) || freshExact))
            SaveCheckpoint(BuildPending("", source, key, review.Library.Root, toAsk, [], allowedIds));

        var remaining = new List<Item>();
        int knownCount = 0, refusedCount = 0;
        progress?.Report("Checking for earlier imports…");
        foreach (var files in toAsk.Chunk(2000))
        {
            var photos = files.Select(f => new { id = f.Id, rev = f.Choice.Photo.Revision });
            var prior = await WithRetry(() => Request<KnownFiles>(new(url, "api/import/known"),
                Body(new { source, library = key, photos }), HttpStatusCode.OK, stop), progress, stop);
            var (known, refused) = ParseKnownReply(prior, files);
            knownCount += known.Count;
            refusedCount += refused.Count;
            remaining.AddRange(files.Where(f => !known.Contains(f.Id) && !refused.Contains(f.Id)));
        }

        int alreadyQueuedCount = activeDelivery?.Sent.Length ?? 0;
        int count = (allowedIds != null && !freshExact ? toAsk.Length : allSelectedItems.Length) + alreadyQueuedCount;
        int done = alreadyQueuedCount + preMatchedCount + knownCount + refusedCount;
        total = total.Plus(new Summary(0, preMatchedCount + knownCount, 0, refusedCount, refusedCount));

        if (remaining.Count == 0)
        {
            if (activeDelivery is { Sent.Length: > 0 })
            {
                var readyDelivery = activeDelivery with
                {
                    EarlierAdded = activeDelivery.EarlierAdded + total.Added,
                    EarlierAlreadyInAlbum = activeDelivery.EarlierAlreadyInAlbum + total.AlreadyInAlbum,
                    EarlierWaiting = activeDelivery.EarlierWaiting + total.Waiting,
                    EarlierFailed = activeDelivery.EarlierFailed + total.Failed,
                    EarlierRefused = activeDelivery.EarlierRefused + total.Refused
                };
                var (followed, followedWarn) = await FollowDeliveryCore(
                    url, verifiedDest.Info.ProcessingProgress, readyDelivery, receipts,
                    d => SaveCheckpoint(null, d, updateDelivery: true),
                    progress, runProgress, stop, pollInterval).ConfigureAwait(false);
                return new SendOutcome(followed, resumeReport, [.. skippedFiles], followedWarn ?? earlierWarning, earlierRunSummary);
            }
            if (saved?.Pending != null || activeDelivery != null)
                SaveCheckpoint(null, null, updateDelivery: true);
            return new SendOutcome(total, resumeReport, [.. skippedFiles], earlierWarning, earlierRunSummary);
        }

        var batches = remaining.Chunk(Math.Min(100, review.Album.Limits.MaxBatch)).ToArray();
        var remainingAllowed = allowedIds != null
            ? remaining.Select(f => f.Id).ToHashSet(StringComparer.Ordinal)
            : null;
        for (int b = 0; b < batches.Length; b++)
        {
            var items = batches[b];
            stop.ThrowIfCancellationRequested();
            var created = await WithRetry(() => Request<Batch>(new(url, "api/import/batches"),
                BatchCreateBody(source, key, review), HttpStatusCode.Created, stop), progress, stop);
            if (!Regex.IsMatch(created.Id, @"\A[a-f0-9]{32}\z")) throw Unexpected();
            string batch = created.Id;
            SaveCheckpoint(BuildPending(batch, source, key, review.Library.Root, items, [], remainingAllowed, minimum: review.BatchMinimum));

            var endpoint = new Uri(url, $"api/uploads/batches/{batch}");
            var readyToFinish = new List<Item>();
            var batchSkippedIds = new List<string>();
            foreach (var item in items)
            {
                stop.ThrowIfCancellationRequested();
                progress?.Report($"Sending photo {++done:N0} of {count:N0}…");
                var skip = await TryUploadResilient(endpoint, item, review.Library.Root, review.Album.Limits.MaxFileBytes, progress, stop);
                if (skip is { } reason)
                {
                    skippedFiles.Add(new SkippedFile(item.Choice.Photo.Relative, reason));
                    batchSkippedIds.Add(item.Id);
                    continue;
                }
                onBytesUploaded?.Invoke(item.Choice.Photo.Bytes);
                readyToFinish.Add(item);
            }

            if (readyToFinish.Count > 0)
            {
                if (useBackgroundQueue)
                {
                    activeDelivery ??= new SavedDelivery(
                        RandomNumberGenerator.GetHexString(32, lowercase: true),
                        source, key, review.Library.Root, [], []);
                    var handoffBatchPending = BuildPending(batch, source, key, review.Library.Root, items,
                        readyToFinish.Select(i => i.Id), remainingAllowed, batchSkippedIds, review.BatchMinimum);
                    SaveCheckpoint(handoffBatchPending, activeDelivery, updateDelivery: true);
                    progress?.Report($"Handing batch {b + 1:N0} of {batches.Length:N0} to the album queue…");
                    if (!await TryEnqueueBatch(url, batch, activeDelivery.Run, readyToFinish, review,
                        allowAlreadySealed: activeDelivery.Sent.Length > 0, activeDelivery.Sent.Length, progress, stop).ConfigureAwait(false))
                    {
                        var alreadySealed = activeDelivery with { Sealed = true };
                        var (priorSum, priorWarn) = await FollowDeliveryCore(
                            url, verifiedDest.Info.ProcessingProgress, alreadySealed, receipts,
                            d => SaveCheckpoint(handoffBatchPending, d, updateDelivery: true),
                            progress, runProgress, stop, pollInterval).ConfigureAwait(false);
                        earlierWarning ??= priorWarn;
                        total = total.Plus(priorSum);
                        activeDelivery = new SavedDelivery(
                            RandomNumberGenerator.GetHexString(32, lowercase: true),
                            source, key, review.Library.Root, [], []);
                        SaveCheckpoint(handoffBatchPending, activeDelivery, updateDelivery: true);
                        await TryEnqueueBatch(url, batch, activeDelivery.Run, readyToFinish, review,
                            allowAlreadySealed: false, 0, progress, stop).ConfigureAwait(false);
                    }
                    activeDelivery = AppendBatchToDelivery(activeDelivery, batch,
                        readyToFinish.Select(i => (
                            i.Id,
                            i.Choice.Photo.Revision,
                            (string?)ChoiceSignature(i.Choice.Members, i.Choice.Recognize, i.DateHint))));
                }
                else
                {
                    progress?.Report($"Album checking photos · {done:N0} of {count:N0}");
                    var settled = await PollBatch(endpoint, readyToFinish.Select(i => i.Id).ToArray(),
                        allowExtraFiles: false, stop, progress, retry: true);
                    var result = await FinishBatch(url, batch, readyToFinish, stop, progress, retry: true, review: review);
                    total = total.Plus(result);
                    RecordReceipts(receipts, readyToFinish, settled, result.Waiting);
                }
            }
            if (remainingAllowed != null)
            {
                foreach (var item in items) remainingAllowed.Remove(item.Id);
                if (b + 1 < batches.Length && remainingAllowed.Count > 0)
                {
                    var upcoming = batches[(b + 1)..].SelectMany(x => x).ToArray();
                    SaveCheckpoint(BuildPending("", source, key, review.Library.Root, upcoming, [], remainingAllowed));
                }
                else
                {
                    SaveCheckpoint(null);
                }
            }
            else
            {
                SaveCheckpoint(null);
            }
        }

        if (activeDelivery is { Sent.Length: > 0 })
        {
            var readyDelivery = activeDelivery with
            {
                EarlierAdded = activeDelivery.EarlierAdded + total.Added,
                EarlierAlreadyInAlbum = activeDelivery.EarlierAlreadyInAlbum + total.AlreadyInAlbum,
                EarlierWaiting = activeDelivery.EarlierWaiting + total.Waiting,
                EarlierFailed = activeDelivery.EarlierFailed + total.Failed,
                EarlierRefused = activeDelivery.EarlierRefused + total.Refused
            };
            var (finalSummary, finalWarning) = await FollowDeliveryCore(
                url, verifiedDest.Info.ProcessingProgress, readyDelivery, receipts,
                d => SaveCheckpoint(null, d, updateDelivery: true),
                progress, runProgress, stop, pollInterval, d => OnSealed(url, store, d, x => saved = x, stop)).ConfigureAwait(false);
            return new SendOutcome(finalSummary, resumeReport, [.. skippedFiles], finalWarning ?? earlierWarning, earlierRunSummary);
        }

        if (activeDelivery != null)
            SaveCheckpoint(null, null, updateDelivery: true);

        return new SendOutcome(total, resumeReport, [.. skippedFiles], earlierWarning, earlierRunSummary);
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

    private async Task UploadRaw(Uri endpoint, Item item, CancellationToken stop)
    {
        var photo = item.Choice.Photo;
        using var content = new StreamContent(photo.Open());
        var headers = content.Headers;
        headers.ContentType = new MediaTypeHeaderValue("application/octet-stream");
        headers.ContentLength = photo.Bytes;
        headers.Add("X-Upload-Id", item.Id);
        headers.Add("X-Source-Id", item.Id);
        headers.Add("X-Source-Rev", photo.Revision);
        headers.Add("X-File-Name", item.Id + photo.Extension);
        if (item.DateHint is string time) headers.Add("X-Taken-At", time);
        if (photo.Data.Location is string location) headers.Add("X-Location", location);
        await Request<Batch>(new(endpoint.AbsoluteUri + "/files"), content, HttpStatusCode.Accepted, stop);
    }

    private async Task Upload(Uri endpoint, Item item, CancellationToken stop)
    {
        try { await UploadRaw(endpoint, item, stop).ConfigureAwait(false); }
        catch (StatusProblem problem) { throw new ImportProblem(problem.Message); }
    }
}
