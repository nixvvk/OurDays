using System.Net;
using System.Text;
using System.Text.Json;
using OurDays.Import;
using static CheckHelpers;

/// Checks shared Fixtures/ImportConnect.json, SafeWay, connect/retry/pin/revocation flows and Windows DPAPI storage.
static class ImportConnectChecks
{
    private sealed record FixtureCase(
        string Id,
        string Code,
        string AlbumId,
        string Fingerprint,
        string Key,
        string KeyHash,
        string Secret,
        string AppProof,
        string Connection,
        string Member,
        string AlbumProof,
        string? AlbumFingerprint = null,
        bool? Accepted = null);

    private sealed record FixtureName(string Computer, string Name);

    private sealed record ConnectFixture(FixtureCase[] Cases, FixtureName[] Names, string[] RefusedNames);

    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    private static string FixturePath()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir != null)
        {
            string candidate = Path.Combine(dir.FullName, "Fixtures", "ImportConnect.json");
            if (File.Exists(candidate)) return candidate;
            dir = dir.Parent;
        }
        throw new Exception("Fixtures/ImportConnect.json not found.");
    }

    internal static async Task Run(string parentRoot)
    {
        CheckFixture();
        CheckCodeParsingAndHidden();
        CheckSafeWay();
        await CheckConnectAndErrors();
        await CheckDpapiStore(parentRoot);
    }

    private static void CheckFixture()
    {
        var fixture = JsonSerializer.Deserialize<ConnectFixture>(File.ReadAllBytes(FixturePath()), Json)
            ?? throw new Exception("Could not read Fixtures/ImportConnect.json.");

        Check(fixture.Cases.Length >= 4, "expected all shared ImportConnect cases");
        foreach (var item in fixture.Cases)
        {
            Check(ConnectCode.Digits(item.Code) == item.Code, $"digits {item.Id}");
            Check(ConnectCode.KeyHash(item.Key) == item.KeyHash, $"keyHash {item.Id}");
            byte[] secret = ConnectCode.Secret(item.Code, item.AlbumId, item.Fingerprint);
            Check(ConnectCode.Hex(secret) == item.Secret, $"secret {item.Id}");
            Check(ConnectCode.AppProof(secret, item.KeyHash) == item.AppProof, $"appProof {item.Id}");
            Check(ConnectCode.IsAlbumProof(item.AlbumProof, secret, item.KeyHash, item.Connection, item.Member),
                $"albumProof {item.Id}");

            if (item.Accepted == false && item.AlbumFingerprint != null)
            {
                // Computer in between: the real album derived its secret with AlbumFingerprint, so neither side accepts the other.
                byte[] albumSecret = ConnectCode.Secret(item.Code, item.AlbumId, item.AlbumFingerprint);
                Check(ConnectCode.AppProof(albumSecret, item.KeyHash) != item.AppProof, $"mitm appProof {item.Id}");
                Check(!ConnectCode.IsAlbumProof(item.AlbumProof, albumSecret, item.KeyHash, item.Connection, item.Member),
                    $"mitm albumProof {item.Id}");
            }
        }

        foreach (var item in fixture.Names)
        {
            string actual = ConnectCode.CleanName(item.Computer);
            Check(actual == item.Name, $"CleanName mismatch: expected '{item.Name}', got '{actual}'");
        }
        foreach (string refused in fixture.RefusedNames)
        {
            string cleaned = ConnectCode.CleanName(refused);
            Check(cleaned != refused, $"refused name was not cleaned: len={refused.Length}");
            Check(cleaned.EnumerateRunes().Count() <= ConnectCode.NameLength, "cleaned name exceeds 60 code points");
        }
    }

    private static void CheckCodeParsingAndHidden()
    {
        Check(ConnectCode.Digits("1234 5678 9012") == "123456789012", "spaced digits");
        Check(ConnectCode.Digits("0000-0000-0007") == "000000000007", "hyphenated leading zeros");
        foreach (string bad in new[] { "", "12345678901", "1234567890123", "12345678901a", "١٢٣٤٥٦٧٨٩٠١٢" })
            Check(ConnectCode.Digits(bad) == null, $"invalid code accepted: {bad}");

        Hidden a = ConnectCode.MakeKey();
        Hidden b = ConnectCode.MakeKey();
        Check(a != b, "random keys collided");
        Check(a.ToString() == "(hidden)", "Hidden.ToString leaked");
        Check($"val={a}" == "val=(hidden)", "Hidden interpolation leaked");
        Check(ConnectCode.KeyHash(a).Length == 64 && ConnectCode.IsHex(ConnectCode.KeyHash(a), 64), "keyHash hex");

        foreach (ConnectProblemKind kind in Enum.GetValues<ConnectProblemKind>())
        {
            string en = ConnectProblem.MessageFor(kind, ukrainian: false);
            string uk = ConnectProblem.MessageFor(kind, ukrainian: true);
            Check(!string.IsNullOrWhiteSpace(en) && !string.IsNullOrWhiteSpace(uk), $"empty message for {kind}");
            Check(uk.Any(c => c is >= 'А' and <= 'я'), $"non-Ukrainian message for {kind}");
        }
    }

    private static readonly string LanHost = string.Join('.', 10, 2, 3, 4);

    private static void CheckSafeWay()
    {
        var members = new[] { new Member("anna", "Anna", [], "person") };
        var withPort = new AlbumInfo(2, "Our Days", members, AlbumId: "alb1", Generation: 1, People: 1, Secure: new SecurePort(8780));
        var withoutPort = new AlbumInfo(2, "Our Days", members, AlbumId: "alb1", Generation: 1, People: 1);
        var oldAlbum = new AlbumInfo(2, "Our Days", members, AlbumId: "alb1", Generation: 1);

        var lan = SafeWay.TryCreate(withPort, new Uri($"http://{LanHost}:8767/"));
        Check(lan != null && lan.EncryptedPort && lan.Base == new Uri($"https://{LanHost}:8780/"), "LAN IPv4 encrypted port");
        Check(SafeWay.TryCreate(withPort, new Uri("https://album.test/")) == null, "hostname must not use self-signed secure port");
        Check(SafeWay.TryCreate(withPort with { Secure = new SecurePort(0) }, new Uri($"http://{LanHost}:8767/")) == null, "port 0 refused");

        var tls = SafeWay.TryCreate(withoutPort, new Uri("https://album.test:8443/"));
        Check(tls != null && !tls.EncryptedPort && tls.Base == new Uri("https://album.test:8443/"), "HTTPS without secure port");
        var local = SafeWay.TryCreate(withoutPort, new Uri("http://127.0.0.1:8767/"));
        Check(local != null && !local.EncryptedPort && local.Base == new Uri("http://127.0.0.1:8767/"), "loopback without secure port");
        Check(SafeWay.TryCreate(withoutPort, new Uri($"http://{LanHost}:8767/")) == null, "plain LAN HTTP without secure port refused");
        Check(SafeWay.TryCreate(oldAlbum, new Uri("https://album.test/")) == null, "no people flag refused");
    }

    private sealed class PlainStub(Func<HttpRequestMessage, HttpResponseMessage> answer) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken) =>
            Task.FromResult(answer(request));
    }

    private static HttpResponseMessage JsonHttp(object payload, HttpStatusCode status = HttpStatusCode.OK) =>
        new(status) { Content = new StringContent(JsonSerializer.Serialize(payload, Json), Encoding.UTF8, "application/json") };

    private static WireReply JsonWire(object payload, HttpStatusCode status = HttpStatusCode.OK, string? fingerprint = null) =>
        new(JsonSerializer.SerializeToUtf8Bytes(payload, Json), status, fingerprint);

    private static async Task<ConnectProblemKind> ExpectConnectProblem(Func<Task> action, string what)
    {
        try { await action(); }
        catch (ConnectProblem ex) { return ex.Kind; }
        throw new Exception($"Expected ConnectProblem ({what})");
    }

    private static async Task CheckConnectAndErrors()
    {
        const string albumId = "0123456789abcdef0123456789abcdef";
        const string certMark = "43a6c6a699b894264a75b91482de8f15e180c8308b3a2e0e97c1a0b801f328f3";
        const string connId = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
        const string code = "123456789012";
        string address = $"http://{LanHost}:8767/";
        var members = new[] { new Member("anna", "Anna", [], "person") };
        var info = new AlbumInfo(2, "Our Days", members, AlbumId: albumId, Generation: 3, People: 1, Secure: new SecurePort(8780));
        var limits = new Limits(true, true, true, 50_000_000, 50, ["JPEG"]);

        // 1) Lost answer (network exception) and transient 503 BOTH preserve Trial so retrying the same code sends the same keyHash.
        var keys = new MemoryAlbumKeys();
        var seenHashes = new List<string>();
        var seenApps = new List<string>();
        int attempt = 0;
        byte[] serverSecret = ConnectCode.Secret(code, albumId, certMark);

        Func<CertTrust, AlbumWire> wireForRetry = trust => async (req, _) =>
        {
            if (req.RequestUri!.AbsolutePath == "/api/import/info")
                return JsonWire(info, HttpStatusCode.OK, certMark);
            Check(trust == new CertTrust(TrustKind.Only, certMark), "connect must pin observed certificate");
            string rawBody = await req.Content!.ReadAsStringAsync();
            using var doc = JsonDocument.Parse(rawBody);
            string hash = doc.RootElement.GetProperty("keyHash").GetString()!;
            string app = doc.RootElement.GetProperty("app").GetString()!;
            string name = doc.RootElement.GetProperty("name").GetString()!;
            string proof = doc.RootElement.GetProperty("proof").GetString()!;
            Check(name == "Family PC", $"unexpected cleaned name: {name}");
            Check(proof == ConnectCode.AppProof(serverSecret, hash), "appProof mismatch");
            seenHashes.Add(hash);
            seenApps.Add(app);
            attempt++;
            if (attempt == 1) throw new HttpRequestException("connection dropped before reply");
            if (attempt == 2) return JsonWire(new { error = "busy" }, HttpStatusCode.ServiceUnavailable);
            string albumProof = ConnectCode.Hex(System.Security.Cryptography.HMACSHA256.HashData(
                serverSecret, Encoding.UTF8.GetBytes($"album\n{hash}\n{connId}\nanna")));
            return JsonWire(new { connection = connId, member = "anna", proof = albumProof }, HttpStatusCode.Created);
        };

        using var plain = new AlbumClient(new PlainStub(req =>
            req.RequestUri!.AbsolutePath == "/api/import/info" ? JsonHttp(info) : JsonHttp(limits)));

        await Refused(() => plain.ConnectWithCode(address, "1234-5678-9012", "  Family PC \n", keys, default, wireForRetry),
            "lost answer must throw");
        Check(keys.Read(albumId)?.Trial != null, "Trial must stay saved when no answer arrived");

        await Refused(() => plain.ConnectWithCode(address, code, "  Family PC \n", keys, default, wireForRetry),
            "503 must throw");
        Check(keys.Read(albumId)?.Trial != null, "Trial must stay saved after 503");

        var (connected, connectedInfo) = await plain.ConnectWithCode(address, code, "  Family PC \n", keys, default, wireForRetry);
        using (connected)
        {
            Check(connectedInfo.AlbumId == albumId && connected.ConnectedMember == "anna", "connected state");
            Check(seenHashes.Count == 3 && seenHashes.Distinct().Count() == 1, "retrying same code must reuse Trial keyHash");
            Check(seenApps.All(a => a == "windows"), "app must be windows");
            var saved = keys.Read(albumId);
            Check(saved?.Connection != null && saved.Trial == null && saved.Connection.Fingerprint == certMark, "final key saved");
            Check(saved!.Places.Contains($"http://{LanHost}:8767"), "address recorded");
        }

        // 2) MITM wrong album proof is refused and never saves fingerprint or key.
        var mitmKeys = new MemoryAlbumKeys();
        var mitmKind = await ExpectConnectProblem(() => plain.ConnectWithCode(address, code, "PC", mitmKeys, default, _ => (req, _) =>
            Task.FromResult(req.RequestUri!.AbsolutePath == "/api/import/info"
                ? JsonWire(info, HttpStatusCode.OK, certMark)
                : JsonWire(new { connection = connId, member = "anna", proof = new string('0', 64) }, HttpStatusCode.Created))),
            "wrong album proof");
        Check(mitmKind == ConnectProblemKind.OtherAlbum && mitmKeys.Read(albumId) == null, "MITM must not save key");

        // 3) Wrong code (403 code:"code") and rate limit (429).
        var wrongKind = await ExpectConnectProblem(() => plain.ConnectWithCode(address, code, "PC", mitmKeys, default, _ => (req, _) =>
            Task.FromResult(req.RequestUri!.AbsolutePath == "/api/import/info"
                ? JsonWire(info, HttpStatusCode.OK, certMark)
                : JsonWire(new { code = "code", error = "bad" }, HttpStatusCode.Forbidden))), "wrong code");
        Check(wrongKind == ConnectProblemKind.Code && mitmKeys.Read(albumId) == null, "wrong code clears trial");

        var rateKind = await ExpectConnectProblem(() => plain.ConnectWithCode(address, code, "PC", mitmKeys, default, _ => (req, _) =>
            Task.FromResult(req.RequestUri!.AbsolutePath == "/api/import/info"
                ? JsonWire(info, HttpStatusCode.OK, certMark)
                : JsonWire(new { error = "wait" }, HttpStatusCode.TooManyRequests))), "rate limit");
        Check(rateKind == ConnectProblemKind.TooMany, "429 maps to TooMany");

        // 4) Connected client sends Bearer key on /api/uploads/status (not /api/import/info) and handles 403 waiting & 401 key.
        bool sawInfoNoAuth = false, sawStatusWithAuth = false;
        var (opened, dest) = await plain.OpenConnected(address, keys, default, trust => (req, _) =>
        {
            Check(trust == new CertTrust(TrustKind.Only, certMark), "open must pin saved fingerprint");
            Check(req.RequestUri!.Scheme == "https" && req.RequestUri.Port == 8780, "must route over encrypted port");
            if (req.RequestUri.AbsolutePath == "/api/import/info")
            {
                sawInfoNoAuth = req.Headers.Authorization == null;
                return Task.FromResult(JsonWire(info, HttpStatusCode.OK, certMark));
            }
            sawStatusWithAuth = req.Headers.Authorization?.Scheme == "Bearer"
                && !string.IsNullOrEmpty(req.Headers.Authorization.Parameter);
            return Task.FromResult(JsonWire(limits, HttpStatusCode.OK, certMark));
        });
        using (opened)
        {
            Check(sawInfoNoAuth && sawStatusWithAuth && dest.Info.AlbumId == albumId, "Bearer scoping on encrypted port");
        }

        // 403 waiting stops and keeps the key.
        var waitKind = await ExpectConnectProblem(() => plain.OpenConnected(address, keys, default, _ => (req, _) =>
            Task.FromResult(req.RequestUri!.AbsolutePath == "/api/import/info"
                ? JsonWire(info, HttpStatusCode.OK, certMark)
                : JsonWire(new { code = "waiting" }, HttpStatusCode.Forbidden))), "waiting after restore");
        Check(waitKind == ConnectProblemKind.Waiting && keys.Read(albumId)?.Connection != null, "waiting keeps key");

        // Another album answering at the same remembered address -> OtherAlbum (never falls back to plain HTTP).
        var otherInfo = info with { AlbumId = "fedcba9876543210fedcba9876543210", People = null, Secure = null };
        using var impostor = new AlbumClient(new PlainStub(req =>
            req.RequestUri!.AbsolutePath == "/api/import/info" ? JsonHttp(otherInfo) : JsonHttp(limits)));
        Check(await ExpectConnectProblem(() => impostor.OpenConnected(address, keys), "other album at address")
            == ConnectProblemKind.OtherAlbum, "impostor album must be refused");

        // 401 key marks ended, forgets key, and refuses plain HTTP on subsequent opens.
        var endedKind = await ExpectConnectProblem(() => plain.OpenConnected(address, keys, default, _ => (req, _) =>
            Task.FromResult(req.RequestUri!.AbsolutePath == "/api/import/info"
                ? JsonWire(info, HttpStatusCode.OK, certMark)
                : JsonWire(new { code = "key" }, HttpStatusCode.Unauthorized))), "revoked key");
        Check(endedKind == ConnectProblemKind.Ended && keys.Read(albumId)?.Connection == null && keys.Read(albumId)?.Ended == true,
            "401 key marks ended and drops key");
        Check(await ExpectConnectProblem(() => plain.OpenConnected(address, keys), "ended stays ended")
            == ConnectProblemKind.Ended, "ended never falls back to plain HTTP");

        // OpenSaved refuses mismatched albumId and never falls back to plain HTTP.
        var savedState = new SavedAlbumState(2, address, null, null, null, [], [], [], null, new(), AlbumId: albumId, Generation: 3);
        Check(await ExpectConnectProblem(() => impostor.OpenSaved(savedState, keys), "saved state albumId mismatch")
            == ConnectProblemKind.OtherAlbum, "OpenSaved checks albumId");

        // SendWithoutName clears key & address binding so plain Preview 5 works again.
        AlbumClient.SendWithoutName(new Uri(address), info, keys);
        Check(keys.Read(albumId) == null && keys.ConnectedAt(new Uri(address)).Length == 0, "SendWithoutName clears binding");
        var (plainAgain, plainDest) = await plain.OpenConnected(address, keys);
        Check(ReferenceEquals(plainAgain, plain) && plainDest.Info.AlbumId == albumId, "plain mode restored after opt-out");
    }

    private static async Task CheckDpapiStore(string parentRoot)
    {
        if (!OperatingSystem.IsWindows()) return;
        string dir = Path.Combine(parentRoot, "dpapi-keys");
        var store = new DpapiAlbumKeys(dir);
        const string albumA = "0123456789abcdef0123456789abcdef";
        const string albumB = "fedcba9876543210fedcba9876543210";
        const string albumC = "11223344556677889900aabbccddeeff";
        const string rawSecret = "aW52ZW50ZWQga2V5IG9uZS4uLi4uLi4uLi4uLi4uLi4";
        const string fp = "43a6c6a699b894264a75b91482de8f15e180c8308b3a2e0e97c1a0b801f328f3";
        const string connId = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
        const string code = "123456789012";
        string placeA = $"http://{LanHost}:8767";
        string placeB = $"http://{LanHost}:8768";
        string placeC = $"http://{LanHost}:8769";
        var entryA = new AlbumKey(
            Connection: new AlbumConnection(new Hidden(rawSecret), fp, connId, "anna"),
            Addresses: [placeA]);
        var entryB = new AlbumKey(
            Connection: new AlbumConnection(new Hidden("b3RoZXIga2V5IGZvciBhbGJ1bSBCLi4uLi4uLi4uLg"), fp, connId, "anna"),
            Addresses: [placeB]);

        store.Write(albumA, entryA);
        var loaded = store.Read(albumA);
        Check(loaded != null && loaded.Connection == entryA.Connection && loaded.Places.SequenceEqual(entryA.Places),
            "DPAPI round-trip mismatch");

        // Single file per album, no separate index, and raw file on disk never contains the plaintext key or fingerprint.
        string[] files = Directory.GetFiles(dir);
        Check(files.Length == 1 && Path.GetFileName(files[0]).StartsWith("key-", StringComparison.OrdinalIgnoreCase)
            && files[0].EndsWith(".json", StringComparison.OrdinalIgnoreCase), "expected single key-*.json file");
        Check(!File.Exists(Path.Combine(dir, "addresses.json")), "no separate addresses.json index");
        string fileA = files[0];
        string asText = File.ReadAllText(fileA, Encoding.UTF8);
        Check(!asText.Contains(rawSecret, StringComparison.Ordinal), "plaintext key found in key file");
        Check(!asText.Contains(fp, StringComparison.Ordinal), "plaintext fingerprint found in key file");
        Check(asText.Contains(albumA, StringComparison.Ordinal) && asText.Contains(placeA, StringComparison.Ordinal),
            "open part must hold albumId and addresses");

        // 1) A write that fails leaves the old file whole and leaves no temporary file behind.
        var replacementA = entryA with { Addresses = [placeA, $"http://{LanHost}:8770"] };
        using (new FileStream(fileA, FileMode.Open, FileAccess.Read, FileShare.Read))
        {
            bool writeFailed = false;
            try { store.Write(albumA, replacementA); }
            catch (ConnectProblem ex) when (ex.Kind == ConnectProblemKind.KeyStore) { writeFailed = true; }
            Check(writeFailed, "locked target must fail write with KeyStore");
        }
        var stillWhole = store.Read(albumA);
        Check(stillWhole != null && stillWhole.Connection == entryA.Connection && stillWhole.Places.SequenceEqual(entryA.Places),
            "failed write must leave old file whole");
        Check(Directory.GetFiles(dir).Length == 1, "failed write must not leave temp files");

        // 2) Damaged DPAPI secret inside intact JSON: Read fails, Addresses still works, Held recovers preserving addresses.
        using (var doc = JsonDocument.Parse(File.ReadAllBytes(fileA)))
        {
            string badEnvelope = JsonSerializer.Serialize(new
            {
                albumId = doc.RootElement.GetProperty("albumId").GetString(),
                addresses = new[] { placeA },
                secret = Convert.ToBase64String(new byte[64])
            }, Json);
            File.WriteAllText(fileA, badEnvelope, Encoding.UTF8);
        }
        bool threwKeyStore = false;
        try { store.Read(albumA); }
        catch (ConnectProblem ex) when (ex.Kind == ConnectProblemKind.KeyStore) { threwKeyStore = true; }
        Check(threwKeyStore, "corrupted DPAPI secret must throw ConnectProblem.KeyStore");
        Check(store.ConnectedAt(new Uri(placeA + "/")).SequenceEqual([albumA]), "open addresses survived damaged secret");
        var recovered = store.Held(albumA);
        Check(recovered.Ended == true && recovered.Places.Contains(placeA), "Held recovered damaged secret");

        // Helper clients for album A (code-capable) and album C (plain).
        var members = new[] { new Member("anna", "Anna", [], "person") };
        var infoA = new AlbumInfo(2, "Album A", members, AlbumId: albumA, Generation: 3, People: 1, Secure: new SecurePort(8780));
        var infoC = new AlbumInfo(2, "Album C", members, AlbumId: albumC, Generation: 1);
        var limits = new Limits(true, true, true, 50_000_000, 50, ["JPEG"]);
        byte[] secretA = ConnectCode.Secret(code, albumA, fp);

        using var plainA = new AlbumClient(new PlainStub(req =>
            req.RequestUri!.AbsolutePath == "/api/import/info" ? JsonHttp(infoA) : JsonHttp(limits)));
        using var plainC = new AlbumClient(new PlainStub(req =>
            req.RequestUri!.AbsolutePath == "/api/import/info" ? JsonHttp(infoC) : JsonHttp(limits)));

        Func<CertTrust, AlbumWire> wrongCodeWire = _ => (req, _) =>
            Task.FromResult(req.RequestUri!.AbsolutePath == "/api/import/info"
                ? JsonWire(infoA, HttpStatusCode.OK, fp)
                : JsonWire(new { code = "code", error = "bad" }, HttpStatusCode.Forbidden));

        Func<CertTrust, AlbumWire> provenCodeWire = _ => async (req, _) =>
        {
            if (req.RequestUri!.AbsolutePath == "/api/import/info")
                return JsonWire(infoA, HttpStatusCode.OK, fp);
            using var body = JsonDocument.Parse(await req.Content!.ReadAsStringAsync());
            string hash = body.RootElement.GetProperty("keyHash").GetString()!;
            string albumProof = ConnectCode.Hex(System.Security.Cryptography.HMACSHA256.HashData(
                secretA, Encoding.UTF8.GetBytes($"album\n{hash}\n{connId}\nanna")));
            return JsonWire(new { connection = connId, member = "anna", proof = albumProof }, HttpStatusCode.Created);
        };

        // 3) Damaged file of album B stops plain sending; wrong code for album A does NOT repair it; proven code for album A DOES.
        store.Write(albumA, null);
        store.Write(albumB, entryB);
        string fileB = Directory.GetFiles(dir, "key-*.json").Single();
        File.WriteAllText(fileB, "{damaged", Encoding.UTF8);

        bool addrFailed = false;
        try { store.Addresses(); }
        catch (ConnectProblem ex) when (ex.Kind == ConnectProblemKind.KeyStore) { addrFailed = true; }
        Check(addrFailed, "damaged file of album B must make Addresses throw KeyStore");
        Check(await ExpectConnectProblem(() => plainA.OpenConnected(placeA + "/", store), "plain stopped by damaged B")
            == ConnectProblemKind.KeyStore, "damaged file of album B must stop plain sending");

        // Wrong code for album A fails and leaves album B's damaged file intact.
        Check(await ExpectConnectProblem(() => plainA.ConnectWithCode(placeA + "/", code, "PC", store, default, wrongCodeWire),
            "wrong code with damaged B") == ConnectProblemKind.Code, "wrong code returns Code");
        Check(File.Exists(fileB), "wrong code must not remove unreadable file of album B");
        Check(await ExpectConnectProblem(() => plainA.OpenConnected(placeA + "/", store), "still stopped after wrong code")
            == ConnectProblemKind.KeyStore, "plain sending must stay stopped after wrong code");

        // Proven code for album A repairs it by removing the unreadable file of album B.
        var (connectedA, _) = await plainA.ConnectWithCode(placeA + "/", code, "PC", store, default, provenCodeWire);
        connectedA.Dispose();
        Check(!File.Exists(fileB), "proven code for album A must remove unreadable file of album B");
        Check(store.Addresses().ContainsKey(albumA) && store.Read(albumA)?.Connection != null,
            "album A saved and Addresses working after proven code");

        // 4) Damaged file of album A itself: wrong code does NOT repair it; proven code DOES.
        File.WriteAllText(fileA, "{damaged-self", Encoding.UTF8);
        Check(await ExpectConnectProblem(() => plainA.ConnectWithCode(placeA + "/", code, "PC", store, default, wrongCodeWire),
            "wrong code with damaged self") == ConnectProblemKind.Code, "wrong code on damaged self returns Code");
        Check(await ExpectConnectProblem(() => plainC.OpenConnected(placeC + "/", store), "plain still stopped by damaged self")
            == ConnectProblemKind.KeyStore, "wrong code must not repair album A's own damaged file");
        var (repairedA, _) = await plainA.ConnectWithCode(placeA + "/", code, "PC", store, default, provenCodeWire);
        repairedA.Dispose();
        Check(store.Addresses().ContainsKey(albumA) && store.Read(albumA)?.Connection != null,
            "proven code must repair album A's own damaged file");

        // 5) "Send without a name" repairs a damaged file of album B too.
        store.Write(albumB, entryB);
        File.WriteAllText(fileB, "{damaged-again", Encoding.UTF8);
        Check(await ExpectConnectProblem(() => plainC.OpenConnected(placeC + "/", store), "plain C stopped by damaged B")
            == ConnectProblemKind.KeyStore, "damaged file of album B must stop plain C");
        AlbumClient.SendWithoutName(new Uri(placeC + "/"), infoC, store);
        Check(!File.Exists(fileB), "SendWithoutName must remove unreadable file of album B");
        var (plainAgain, plainDest) = await plainC.OpenConnected(placeC + "/", store);
        Check(ReferenceEquals(plainAgain, plainC) && plainDest.Info.AlbumId == albumC,
            "plain sending must work again after SendWithoutName");
    }
}
