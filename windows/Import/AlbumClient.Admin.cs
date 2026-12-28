using System.Net;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace OurDays.Import;

public sealed partial class AlbumClient
{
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
}
