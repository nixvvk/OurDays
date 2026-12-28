using System.Net;
using System.Text.RegularExpressions;

namespace OurDays.Import;

public sealed partial class AlbumClient
{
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
}
