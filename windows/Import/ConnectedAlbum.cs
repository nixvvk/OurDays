using System.Net;
using System.Net.Http.Headers;
using System.Net.Security;
using System.Net.Sockets;
using System.Security.Authentication;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text.Json;

namespace OurDays.Import;

/// Whose certificate a connection accepts.
public enum TrustKind
{
    /// What Windows trusts already.
    System,
    /// Any certificate, only to read its fingerprint during GET /api/import/info.
    Look,
    /// Only this SHA-256 leaf certificate fingerprint (lowercase hex): no name, no date, no trust list.
    Only
}

public readonly record struct CertTrust(TrustKind Kind, string? Fingerprint = null);

public sealed record WireReply(byte[] Body, HttpStatusCode Status, string? Fingerprint);

public delegate Task<WireReply> AlbumWire(HttpRequestMessage request, CancellationToken stop);

/// How a computer with a key reaches the album (docs/plans/preview-6-people-contract.md, section 1).
/// Never uses plain HTTP to another computer.
public sealed record SafeWay(Uri Base, bool EncryptedPort)
{
    public static SafeWay? TryCreate(AlbumInfo info, Uri address)
    {
        if (info.People != 1) return null;
        if (info.Secure is { } secure)
        {
            if (secure.Port is < 1 or > 65535) return null;
            if (!IPAddress.TryParse(address.Host, out var ip)
                || ip.AddressFamily != AddressFamily.InterNetwork
                || !string.Equals(address.Host, ip.ToString(), StringComparison.Ordinal))
                return null;
            return new SafeWay(new Uri($"https://{ip}:{secure.Port}/"), EncryptedPort: true);
        }
        bool isHttps = address.Scheme.Equals("https", StringComparison.OrdinalIgnoreCase);
        bool isLoopback = string.Equals(address.Host, "127.0.0.1", StringComparison.Ordinal);
        if (!isHttps && !isLoopback) return null;
        return new SafeWay(new Uri(address.GetLeftPart(UriPartial.Authority) + "/"), EncryptedPort: false);
    }
}

public sealed partial class AlbumClient
{
    public string? ConnectedMember { get; private set; }
    public string? ConnectedAlbumId { get; private set; }

    private sealed record ConnectQuestion(string AlbumId, long Generation, string KeyHash, string Proof, string App, string Name);
    private sealed record ConnectAnswer(string Connection, string Member, string Proof);
    private sealed record CodeRefusal(string? Code = null, string? Error = null);

    private sealed class PinState
    {
        private readonly object gate = new();
        private string? seen;
        private bool refused;

        public string? Seen { get { lock (gate) return seen; } }
        public bool Refused { get { lock (gate) return refused; } }

        public bool Validate(CertTrust trust, X509Certificate? certificate, SslPolicyErrors errors)
        {
            if (trust.Kind == TrustKind.System)
                return errors == SslPolicyErrors.None;
            if (certificate == null)
            {
                lock (gate) { seen = null; refused = true; }
                return false;
            }
            string mark = ConnectCode.Hex(SHA256.HashData(certificate.GetRawCertData()));
            bool ok = trust.Kind == TrustKind.Look
                || (trust.Kind == TrustKind.Only && string.Equals(mark, trust.Fingerprint, StringComparison.Ordinal));
            lock (gate) { seen = mark; refused = !ok; }
            return ok;
        }
    }

    internal sealed class PinnedWireClient : IDisposable
    {
        private readonly HttpClient client;
        private readonly PinState pin = new();
        private readonly CertTrust trust;

        public PinnedWireClient(CertTrust trust)
        {
            this.trust = trust;
            var handler = new SocketsHttpHandler
            {
                AllowAutoRedirect = false,
                UseCookies = false,
                UseProxy = false,
                // For Look (one-shot certificate inspection), never reuse a pooled connection so the callback always runs.
                PooledConnectionLifetime = trust.Kind == TrustKind.Look ? TimeSpan.Zero : TimeSpan.FromMinutes(2),
                PooledConnectionIdleTimeout = trust.Kind == TrustKind.Look ? TimeSpan.Zero : TimeSpan.FromSeconds(30),
                SslOptions = new SslClientAuthenticationOptions
                {
                    RemoteCertificateValidationCallback = (_, cert, _, errors) => pin.Validate(trust, cert, errors)
                }
            };
            client = new HttpClient(handler)
            {
                Timeout = Timeout.InfiniteTimeSpan,
                MaxResponseContentBufferSize = 4 * 1024 * 1024
            };
        }

        public async Task<WireReply> SendAsync(HttpRequestMessage request, CancellationToken stop)
        {
            try
            {
                using var response = await client.SendAsync(request, HttpCompletionOption.ResponseContentRead, stop).ConfigureAwait(false);
                if ((int)response.StatusCode is >= 300 and < 400)
                    throw new ImportProblem("The album redirected the request. Enter the final address directly.");
                byte[] body = await response.Content.ReadAsByteArrayAsync(stop).ConfigureAwait(false);
                return new WireReply(body, response.StatusCode, pin.Seen);
            }
            catch (Exception ex) when (pin.Refused && ex is HttpRequestException or AuthenticationException)
            {
                throw new ConnectProblem(ConnectProblemKind.OtherAlbum);
            }
            catch (HttpRequestException ex) when (trust.Kind == TrustKind.System && ex.InnerException is AuthenticationException)
            {
                throw new ImportProblem("The album’s HTTPS certificate could not be verified.");
            }
        }

        public void Dispose() => client.Dispose();
    }

    private sealed class ConnectedHandler(
        AlbumConnection connection,
        string albumId,
        SafeWay way,
        IAlbumKeys keys,
        AlbumWire wire,
        IDisposable? ownedWire) : HttpMessageHandler
    {
        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken stop)
        {
            var uri = request.RequestUri ?? throw Unexpected();
            string path = uri.AbsolutePath;
            if (!path.StartsWith("/api/import/", StringComparison.Ordinal)
                && !path.StartsWith("/api/uploads/", StringComparison.Ordinal))
                throw Unexpected();

            var target = new UriBuilder(way.Base)
            {
                Path = path,
                Query = uri.Query.TrimStart('?')
            }.Uri;

            using var safe = new HttpRequestMessage(request.Method, target) { Content = request.Content };
            foreach (var header in request.Headers)
            {
                if (header.Key.Equals("Authorization", StringComparison.OrdinalIgnoreCase)
                    || header.Key.Equals("Host", StringComparison.OrdinalIgnoreCase))
                    continue;
                safe.Headers.TryAddWithoutValidation(header.Key, header.Value);
            }
            if (!string.Equals(path, "/api/import/info", StringComparison.Ordinal))
                safe.Headers.Authorization = new AuthenticationHeaderValue("Bearer", connection.Key.Text);

            WireReply reply;
            try
            {
                reply = await wire(safe, stop).ConfigureAwait(false);
            }
            finally
            {
                // Caller owns request.Content; detach before safe is disposed.
                safe.Content = null;
            }

            if (reply.Status is HttpStatusCode.Unauthorized or HttpStatusCode.Forbidden)
            {
                CodeRefusal? refusal = null;
                try { refusal = JsonSerializer.Deserialize<CodeRefusal>(reply.Body, Json); }
                catch (JsonException) { }
                switch (reply.Status, refusal?.Code)
                {
                    case (HttpStatusCode.Unauthorized, "key"):
                        var kept = keys.Read(albumId);
                        if (kept != null && kept.Connection == connection)
                            keys.Write(albumId, new AlbumKey(Ended: true, Addresses: [.. kept.Places]));
                        throw new ConnectProblem(ConnectProblemKind.Ended);
                    case (HttpStatusCode.Forbidden, "waiting"):
                        throw new ConnectProblem(ConnectProblemKind.Waiting);
                    case (HttpStatusCode.Forbidden, "encrypted"):
                        throw new ConnectProblem(ConnectProblemKind.Silent);
                }
            }

            var message = new HttpResponseMessage(reply.Status) { Content = new ByteArrayContent(reply.Body) };
            message.Content.Headers.ContentType = new MediaTypeHeaderValue("application/json");
            return message;
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing) ownedWire?.Dispose();
            base.Dispose(disposing);
        }
    }

    private static (AlbumWire Wire, IDisposable? Owned) ResolveWire(CertTrust trust, Func<CertTrust, AlbumWire>? testWire)
    {
        if (testWire != null) return (testWire(trust), null);
        var pinned = new PinnedWireClient(trust);
        return (pinned.SendAsync, pinned);
    }

    private static AlbumInfo ValidateInfo(AlbumInfo? info)
    {
        if (info == null || info.Contract != 2 || string.IsNullOrWhiteSpace(info.Album) || info.Members == null
            || (info.AlbumId != null && string.IsNullOrWhiteSpace(info.AlbumId))
            || (info.Generation != null && (string.IsNullOrWhiteSpace(info.AlbumId) || info.Generation < 0))
            || info.Members.Any(m => m == null || string.IsNullOrWhiteSpace(m.Id) || string.IsNullOrWhiteSpace(m.Name)
                || m.Kind is not ("pet" or "person"))
            || info.Members.DistinctBy(m => m.Id, StringComparer.Ordinal).Count() != info.Members.Length)
            throw new ImportProblem("Connect to an Our Days v2 album.");
        return info;
    }

    private static Limits ValidateLimits(Limits? limits)
    {
        if (limits == null || !limits.Enabled || !limits.IndexReady || !limits.KeepsOriginals
            || limits.MaxFileBytes <= 0 || limits.MaxBatch <= 0 || limits.Formats.Length == 0)
            throw new ImportProblem("Uploads are unavailable. Check album indexing, original storage and upload settings.");
        return limits;
    }

    public async Task<AlbumInfo> FetchInfo(Uri address, CancellationToken stop = default) =>
        ValidateInfo(await CheckedRequest<AlbumInfo>(new(address, "api/import/info"), null, HttpStatusCode.OK, stop).ConfigureAwait(false));

    public async Task<Limits> FetchLimits(Uri address, CancellationToken stop = default) =>
        ValidateLimits(await CheckedRequest<Limits>(new(address, "api/uploads/status"), null, HttpStatusCode.OK, stop).ConfigureAwait(false));

    /// Open an album for one import. Without a saved key or address binding, behaves identically to Preview 5.
    /// When a key exists (or was revoked, damaged, or another album was connected at this address), never falls back to plain HTTP.
    public async Task<(AlbumClient Client, Destination Destination)> OpenConnected(
        string address,
        IAlbumKeys keys,
        CancellationToken stop = default,
        Func<CertTrust, AlbumWire>? testWire = null)
    {
        var url = Origin(address);
        var info = await FetchInfo(url, stop).ConfigureAwait(false);
        return await OpenConnected(url, info, keys, stop, testWire).ConfigureAwait(false);
    }

    private async Task<(AlbumClient Client, Destination Destination)> OpenConnected(
        Uri url,
        AlbumInfo info,
        IAlbumKeys keys,
        CancellationToken stop,
        Func<CertTrust, AlbumWire>? testWire)
    {
        AlbumKey? kept = !string.IsNullOrWhiteSpace(info.AlbumId) ? keys.Read(info.AlbumId) : null;
        if (string.IsNullOrWhiteSpace(info.AlbumId) || kept == null || !kept.Decides)
        {
            if (keys.ConnectedAt(url).Length > 0)
                throw new ConnectProblem(ConnectProblemKind.OtherAlbum);
            var limits = await FetchLimits(url, stop).ConfigureAwait(false);
            return (this, new Destination(url, info, limits));
        }

        if (kept.Connection == null || kept.Ended == true)
            throw new ConnectProblem(ConnectProblemKind.Ended);

        var way = SafeWay.TryCreate(info, url) ?? throw new ConnectProblem(ConnectProblemKind.Silent);
        bool pinned = !string.IsNullOrEmpty(kept.Connection.Fingerprint);
        if (way.EncryptedPort != pinned)
            throw new ConnectProblem(way.EncryptedPort ? ConnectProblemKind.OtherAlbum : ConnectProblemKind.Silent);

        var safe = BuildConnected(kept.Connection, info.AlbumId, way, keys, testWire);
        try
        {
            AlbumInfo real;
            try { real = await safe.FetchInfo(url, stop).ConfigureAwait(false); }
            catch (ConnectProblem) { throw; }
            catch (OperationCanceledException) when (stop.IsCancellationRequested) { throw; }
            catch (Exception ex) when (ex is HttpRequestException or IOException or OperationCanceledException or ImportProblem)
            {
                throw new ConnectProblem(ConnectProblemKind.Silent);
            }

            if (!string.Equals(real.AlbumId, info.AlbumId, StringComparison.Ordinal))
                throw new ConnectProblem(ConnectProblemKind.OtherAlbum);

            string place = AlbumKeysExtensions.Place(url);
            if (!kept.Places.Contains(place, StringComparer.Ordinal))
            {
                string[] updated = [.. kept.Places.TakeLast(7), place];
                keys.Write(info.AlbumId, kept with { Addresses = updated });
            }

            var limits = await safe.FetchLimits(url, stop).ConfigureAwait(false);
            return (safe, new Destination(url, real, limits));
        }
        catch
        {
            safe.Dispose();
            throw;
        }
    }

    /// Reopen a saved album state over its connected safe way (never silently falling back to plain HTTP).
    public async Task<(AlbumClient Client, Destination Destination)> OpenSaved(
        SavedAlbumState state,
        IAlbumKeys keys,
        CancellationToken stop = default,
        Func<CertTrust, AlbumWire>? testWire = null)
    {
        var url = Origin(state.Address);
        bool known = !string.IsNullOrWhiteSpace(state.AlbumId) && keys.Read(state.AlbumId)?.Decides == true;
        if (!known && keys.ConnectedAt(url).Length == 0)
            return (this, await Connect(url.AbsoluteUri, stop).ConfigureAwait(false));

        var info = await FetchInfo(url, stop).ConfigureAwait(false);
        if (!string.Equals(info.AlbumId, state.AlbumId, StringComparison.Ordinal))
            throw new ConnectProblem(ConnectProblemKind.OtherAlbum);
        return await OpenConnected(url, info, keys, stop, testWire).ConfigureAwait(false);
    }

    /// Explicit person choice: forget this album's key and address binding, and send without a name again.
    public static void SendWithoutName(Uri address, AlbumInfo info, IAlbumKeys keys)
    {
        if (!string.IsNullOrWhiteSpace(info.AlbumId))
            keys.Write(info.AlbumId, null);
        keys.Forget(address, exceptAlbumId: info.AlbumId);
    }

    /// Connect this computer with a 12-digit administrator code.
    /// Sends only GET /api/import/info (plain), GET /api/import/info (cert look), and POST /api/import/connect.
    public async Task<(AlbumClient Client, AlbumInfo Info)> ConnectWithCode(
        string address,
        string typedCode,
        string computerName,
        IAlbumKeys keys,
        CancellationToken stop = default,
        Func<CertTrust, AlbumWire>? testWire = null)
    {
        string code = ConnectCode.Digits(typedCode) ?? throw new ConnectProblem(ConnectProblemKind.Code);
        var url = Origin(address);
        var info = await FetchInfo(url, stop).ConfigureAwait(false);
        if (info.People != 1 || string.IsNullOrWhiteSpace(info.AlbumId))
            throw new ConnectProblem(ConnectProblemKind.NotOffered);
        var way = SafeWay.TryCreate(info, url) ?? throw new ConnectProblem(ConnectProblemKind.Silent);

        // Inspect the album's certificate via open GET /api/import/info; identity is proven only by the HMAC proof below.
        var (real, mark) = await LookCertificate(way, testWire, stop).ConfigureAwait(false);
        if (!string.Equals(real.AlbumId, info.AlbumId, StringComparison.Ordinal) || real.Generation == null)
            throw new ConnectProblem(ConnectProblemKind.OtherAlbum);

        byte[] secret = ConnectCode.Secret(code, info.AlbumId, mark);
        try
        {
            AlbumKey? kept = null;
            bool unreadableSelf = false;
            try
            {
                kept = keys.Read(info.AlbumId);
            }
            catch (ConnectProblem ex) when (ex.Kind == ConnectProblemKind.KeyStore)
            {
                unreadableSelf = true;
            }

            Hidden trialKey = ConnectCode.MakeKey();
            if (kept?.Trial is { } before
                && string.Equals(ConnectCode.AppProof(secret, ConnectCode.KeyHash(before.Key.Text)), before.Proof.Text, StringComparison.Ordinal))
            {
                trialKey = before.Key;
            }
            string hash = ConnectCode.KeyHash(trialKey.Text);
            string appProof = ConnectCode.AppProof(secret, hash);
            if (!unreadableSelf)
            {
                kept = (kept ?? new AlbumKey()) with { Trial = new AlbumTrial(trialKey, new Hidden(appProof)) };
                // Save Trial BEFORE sending so a lost answer, timeout, or transient error retries with the same keyHash.
                keys.Write(info.AlbumId, kept);
            }

            var trust = way.EncryptedPort ? new CertTrust(TrustKind.Only, mark) : new CertTrust(TrustKind.System);
            var (wire, owned) = ResolveWire(trust, testWire);
            WireReply reply;
            try
            {
                using var req = new HttpRequestMessage(HttpMethod.Post, new Uri(way.Base, "api/import/connect"))
                {
                    Content = Body(new ConnectQuestion(info.AlbumId, real.Generation.Value, hash, appProof,
                        "windows", ConnectCode.CleanName(computerName)))
                };
                using var deadline = CancellationTokenSource.CreateLinkedTokenSource(stop);
                deadline.CancelAfter(requestTimeout);
                try
                {
                    reply = await wire(req, deadline.Token).ConfigureAwait(false);
                }
                catch (OperationCanceledException) when (stop.IsCancellationRequested)
                {
                    throw; // Keep Trial saved on cancellation.
                }
                catch (Exception ex) when (ex is HttpRequestException or IOException or OperationCanceledException)
                {
                    // No answer came at all (timeout / connection lost): keep Trial saved for retry.
                    throw new ImportProblem("Connection to the album was lost. Check the network and try the code again.");
                }
            }
            finally
            {
                owned?.Dispose();
            }

            if (IsTransientStatus(reply.Status))
                throw new ImportProblem("The album did not finish checking the code. Try the code again.");
            if (reply.Status == HttpStatusCode.TooManyRequests)
                throw new ConnectProblem(ConnectProblemKind.TooMany);

            // Any final answer retires this trial key. Leave an unreadable file untouched until the album proves the code.
            if (!unreadableSelf && kept != null)
            {
                kept = kept with { Trial = null };
                keys.Write(info.AlbumId, kept.Decides ? kept : null);
            }

            if (reply.Status is not (HttpStatusCode.OK or HttpStatusCode.Created))
            {
                CodeRefusal? refusal = null;
                try { refusal = JsonSerializer.Deserialize<CodeRefusal>(reply.Body, Json); }
                catch (JsonException) { }
                if (reply.Status == HttpStatusCode.Conflict)
                    throw new ImportProblem("The album changed while connecting. Try again.");
                if (reply.Status == HttpStatusCode.Forbidden && refusal?.Code == "code")
                    throw new ConnectProblem(ConnectProblemKind.Code);
                if (reply.Status == HttpStatusCode.Forbidden && !string.IsNullOrWhiteSpace(refusal?.Error))
                    throw new ImportProblem(refusal.Error.Length > 500 ? refusal.Error[..500] : refusal.Error);
                throw Unexpected();
            }

            ConnectAnswer? answer;
            try { answer = JsonSerializer.Deserialize<ConnectAnswer>(reply.Body, Json); }
            catch (JsonException) { answer = null; }
            if (answer == null || !ConnectCode.IsHex(answer.Connection, 32) || string.IsNullOrWhiteSpace(answer.Member)
                || !ConnectCode.IsAlbumProof(answer.Proof, secret, hash, answer.Connection, answer.Member))
                throw new ConnectProblem(ConnectProblemKind.OtherAlbum);

            IReadOnlyList<string> priorPlaces = kept?.Places ?? [];
            if (unreadableSelf)
            {
                try
                {
                    if (keys.Addresses().TryGetValue(info.AlbumId, out var existing))
                        priorPlaces = existing;
                }
                catch (ConnectProblem ex) when (ex.Kind == ConnectProblemKind.KeyStore)
                {
                }
            }
            var connection = new AlbumConnection(trialKey, mark, answer.Connection, answer.Member);
            string place = AlbumKeysExtensions.Place(url);
            string[] places = [.. priorPlaces.Where(p => !string.Equals(p, place, StringComparison.Ordinal)).TakeLast(7), place];
            keys.Write(info.AlbumId, new AlbumKey(Connection: connection, Addresses: places));
            keys.Forget(url, exceptAlbumId: info.AlbumId);

            var safe = BuildConnected(connection, info.AlbumId, way, keys, testWire);
            return (safe, real);
        }
        finally
        {
            CryptographicOperations.ZeroMemory(secret);
        }
    }

    private async Task<(AlbumInfo Info, string Fingerprint)> LookCertificate(
        SafeWay way,
        Func<CertTrust, AlbumWire>? testWire,
        CancellationToken stop)
    {
        var trust = way.EncryptedPort ? new CertTrust(TrustKind.Look) : new CertTrust(TrustKind.System);
        var (wire, owned) = ResolveWire(trust, testWire);
        WireReply reply;
        try
        {
            using var req = new HttpRequestMessage(HttpMethod.Get, new Uri(way.Base, "api/import/info"));
            using var deadline = CancellationTokenSource.CreateLinkedTokenSource(stop);
            deadline.CancelAfter(requestTimeout);
            try { reply = await wire(req, deadline.Token).ConfigureAwait(false); }
            catch (ConnectProblem) { throw; }
            catch (OperationCanceledException) when (stop.IsCancellationRequested) { throw; }
            catch (Exception ex) when (ex is HttpRequestException or IOException or OperationCanceledException or ImportProblem)
            {
                throw new ConnectProblem(ConnectProblemKind.Silent);
            }
        }
        finally
        {
            owned?.Dispose();
        }

        if (reply.Status != HttpStatusCode.OK)
            throw new ConnectProblem(ConnectProblemKind.Silent);
        string mark = "";
        if (way.EncryptedPort)
        {
            if (!ConnectCode.IsHex(reply.Fingerprint, 64))
                throw new ConnectProblem(ConnectProblemKind.Silent);
            mark = reply.Fingerprint!;
        }
        AlbumInfo? info;
        try { info = JsonSerializer.Deserialize<AlbumInfo>(reply.Body, Json); }
        catch (JsonException) { throw Unexpected(); }
        return (ValidateInfo(info), mark);
    }

    private AlbumClient BuildConnected(
        AlbumConnection connection,
        string albumId,
        SafeWay way,
        IAlbumKeys keys,
        Func<CertTrust, AlbumWire>? testWire)
    {
        var trust = way.EncryptedPort ? new CertTrust(TrustKind.Only, connection.Fingerprint) : new CertTrust(TrustKind.System);
        var (wire, owned) = ResolveWire(trust, testWire);
        var handler = new ConnectedHandler(connection, albumId, way, keys, wire, owned);
        var client = new AlbumClient(handler, requestTimeout, uploadTimeout, retryDelay, maxRetries)
        {
            ConnectedMember = connection.Member,
            ConnectedAlbumId = albumId
        };
        return client;
    }
}
