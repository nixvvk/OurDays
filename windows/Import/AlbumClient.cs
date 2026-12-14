using System.Net;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace OurDays.Import;

public record Summary(int Added, int AlreadyInAlbum, int Waiting, int Failed)
{
    internal Summary Plus(Summary next) => new(Added + next.Added, AlreadyInAlbum + next.AlreadyInAlbum,
        Waiting + next.Waiting, Failed + next.Failed);
}

public sealed class AlbumClient : IDisposable
{
    private readonly HttpClient http;
    private readonly TimeSpan requestTimeout, uploadTimeout;
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web)
    {
        RespectRequiredConstructorParameters = true,
        RespectNullableAnnotations = true
    };
    private readonly Dictionary<string, string> unfinished = [];
    private sealed record KnownFiles(string[] Known);
    private sealed record Batch(string Id);
    private sealed record FileState(string Id, string Status);
    private sealed record State(FileState[] Files, bool Published);
    private sealed record Item(Choice Choice, string Id, string? DateHint);
    private static ImportProblem Unexpected() => new("Unexpected response from the album. Check its address and import version.");

    public AlbumClient(HttpMessageHandler? testHandler = null, TimeSpan? requestTimeout = null,
        TimeSpan? uploadTimeout = null)
    {
        this.requestTimeout = requestTimeout ?? TimeSpan.FromMinutes(3);
        this.uploadTimeout = uploadTimeout ?? TimeSpan.FromMinutes(15);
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
                throw new ImportProblem($"The album returned HTTP {(int)response.StatusCode}. Check its address and upload settings.");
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

    private static StringContent Body(object obj) => new(JsonSerializer.Serialize(obj, Json), Encoding.UTF8, "application/json");

    public async Task<Destination> Connect(string address, CancellationToken stop = default)
    {
        var url = Origin(address);
        var info = await Request<AlbumInfo>(new(url, "api/import/info"), null, HttpStatusCode.OK, stop);
        if (info.Contract != 2 || string.IsNullOrWhiteSpace(info.Album) || info.Members.Length == 0 ||
            info.Members.Any(m => m == null || string.IsNullOrWhiteSpace(m.Id) || string.IsNullOrWhiteSpace(m.Name) ||
                m.Kind is not ("pet" or "person")) || info.Members.DistinctBy(m => m.Id).Count() != info.Members.Length)
            throw new ImportProblem("Connect to an Our Days v2 album with at least one family member.");
        var limits = await Request<Limits>(new(url, "api/uploads/status"), null, HttpStatusCode.OK, stop);
        if (!limits.Enabled || !limits.IndexReady || !limits.KeepsOriginals || limits.MaxFileBytes <= 0 ||
            limits.MaxBatch <= 0 || limits.Formats.Length == 0)
            throw new ImportProblem("Uploads are unavailable. Check album indexing, original storage and upload settings.");
        return new Destination(url, info, limits);
    }

    // Check import records without creating a batch or opening an original.
    public async Task Compare(Selection review, string localKey, CancellationToken stop = default)
    {
        var (total, _, pending) = await Preflight(review, localKey, null, stop);
        review.Known = total - pending.Count;
    }

    private async Task<(int Total, string Key, List<Item> Pending)> Preflight(
        Selection review, string localKey, IProgress<string>? progress, CancellationToken stop)
    {
        review.ClearComparison();
        var selected = review.Reviewed();
        var library = review.Library;
        progress?.Report("Checking the folder for changes…");
        await Task.Run(() => library.Recheck(selected, stop), stop);
        var current = await Connect(review.Album.Address.AbsoluteUri, stop);
        if (current.Address != review.Album.Address || JsonSerializer.Serialize(current.Info) != JsonSerializer.Serialize(review.Album.Info) ||
            JsonSerializer.Serialize(current.Limits) != JsonSerializer.Serialize(review.Album.Limits))
            throw new ImportProblem("The album or its members changed. Reconnect and review your choices.");
        var url = current.Address;
        var source = library.Source;
        string key = library.LibraryId(localKey);
        var pending = new List<Item>();
        progress?.Report("Checking for earlier imports…");
        foreach (var group in selected.Chunk(2000))
        {
            var files = group.Select(c => new Item(c, Library.Digest(key + "\n" + c.Photo.Relative),
                review.DateHint(c.Photo))).ToArray();
            var photos = files.Select(f => new { id = f.Id, rev = f.Choice.Photo.Revision });
            var prior = await Request<KnownFiles>(new(url, "api/import/known"),
                Body(new { source, library = key, photos }), HttpStatusCode.OK, stop);
            var known = prior.Known.ToHashSet();
            if (known.Count != prior.Known.Length || known.Except(files.Select(f => f.Id)).Any()) throw Unexpected();
            pending.AddRange(files.Where(f => !known.Contains(f.Id)));
        }

        stop.ThrowIfCancellationRequested();
        if (!selected.SequenceEqual(review.Reviewed())) throw Library.Changed();
        return (selected.Length, key, pending);
    }

    public async Task<Summary> Send(Selection review, string localKey, IProgress<string>? progress, CancellationToken stop)
    {
        // An optional preview is never authority to skip a transfer. Ask the album again.
        var (count, key, pending) = await Preflight(review, localKey, progress, stop);
        var url = review.Album.Address;
        var source = review.Library.Source;
        int done = count - pending.Count;
        var total = new Summary(0, done, 0, 0);
        foreach (var items in pending.Chunk(Math.Min(100, review.Album.Limits.MaxBatch)))
        {
            stop.ThrowIfCancellationRequested();
            string signature = Library.Digest(url.AbsoluteUri + JsonSerializer.Serialize(items));
            if (!unfinished.TryGetValue(signature, out var batch))
            {
                var created = await Request<Batch>(new(url, "api/import/batches"), Body(new { source, library = key }),
                    HttpStatusCode.Created, stop);
                if (!Regex.IsMatch(created.Id, @"\A[a-f0-9]{32}\z")) throw Unexpected();
                batch = unfinished[signature] = created.Id;
            }

            var endpoint = new Uri(url, $"api/uploads/batches/{batch}");
            var state = await Request<State>(endpoint, null, HttpStatusCode.OK, stop);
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
            var deadline = DateTime.UtcNow.AddMinutes(30);
            while (true)
            {
                state = await Request<State>(endpoint, null, HttpStatusCode.OK, stop);
                if (!state.Files.Select(f => f.Id).ToHashSet().SetEquals(items.Select(i => i.Id))) throw Unexpected();
                if (state.Files.Any(f => f.Status is not ("queued" or "processing" or "ready" or "duplicate"
                    or "similar" or "document" or "removed" or "error" or "published" or "dismissed"))) throw Unexpected();
                if (state.Files.All(f => f.Status is not ("queued" or "processing"))) break;
                if (DateTime.UtcNow > deadline) throw new ImportProblem("Checks are taking longer than expected. Retry later.");
                await Task.Delay(750, stop);
            }

            var photos = items.Select(i => new { id = i.Id, members = i.Choice.Members, pet = false });
            var result = await Request<Summary>(new(url, $"api/import/batches/{batch}/finish"),
                Body(new { photos }), HttpStatusCode.OK, stop);
            unfinished.Remove(signature);
            if (result.Added < 0 || result.AlreadyInAlbum < 0 || result.Waiting < 0 || result.Failed < 0 ||
                (long)result.Added + result.AlreadyInAlbum + result.Waiting + result.Failed != items.Length)
                throw Unexpected();
            total = total.Plus(result);
        }
        return total;
    }

    private async Task Upload(Uri endpoint, Item item, CancellationToken stop)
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
}
