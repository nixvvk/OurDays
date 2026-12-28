using System.Net;
using System.Security.Cryptography;
using System.Text.RegularExpressions;

namespace OurDays.Import;

public sealed partial class AlbumClient
{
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
        PendingBatch pending, Selection review, IReadOnlySet<string> receivedByAlbum, bool albumSupportsFileTime)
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
            keep.Add(new Item(currentChoice, item.Id, item.DateHint, review.FileTimeHint(currentChoice, albumSupportsFileTime)));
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
                .Select(c => new Item(c, Library.Digest(key + "\n" + c.Photo.Relative), review.DateHint(c.Photo), review.FileTimeHint(c, verifiedDest.Info.FileTime)))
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
                        var (keepItems, report) = ReconcilePending(pending, review, received, verifiedDest.Info.FileTime);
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
            .Select(c => new Item(c, Library.Digest(key + "\n" + c.Photo.Relative), review.DateHint(c.Photo), review.FileTimeHint(c, verifiedDest.Info.FileTime)))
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
}
