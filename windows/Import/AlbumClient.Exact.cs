using System.Net;

namespace OurDays.Import;

public sealed partial class AlbumClient
{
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
}
