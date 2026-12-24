using System.Net;
using System.Net.Http.Headers;
using System.Text.Json;

namespace OurDays.Import;

// Up to which day one person's library is complete in the album, so a new computer goes on where the old one stopped
// (docs/plans/preview-6-people-contract.md, section 4). Only a computer with a code reports and reads it.
// Rules for a new computer live in the `computers` section of Fixtures/LastImport.json.

/// The person of the album for whom this computer sends (display metadata only; never holds any key).
public sealed record SendsForPerson(string Id, string Name);

/// One continuous imported range: `From == null` means from the beginning; `To` is the latest complete day.
public sealed record AlbumLibraryDays(string? From, string To);

/// What the album knows about one library of the connected person (`GET /api/import/history`).
public sealed record AlbumLibrary(
    string Source,
    string Library,
    AlbumLibraryDays? Photos,
    AlbumLibraryDays? Videos,
    string[] Members,
    int Minimum)
{
    public const int OverlapDays = 30;

    /// The library was in use up to this day (latest of photos and videos).
    public string? Latest
    {
        get
        {
            string? p = Photos?.To, v = Videos?.To;
            if (p == null) return v;
            if (v == null) return p;
            return string.CompareOrdinal(p, v) >= 0 ? p : v;
        }
    }

    /// First day of the next import after confirming "Yes, this is the same library".
    public DateOnly? GoesOnFrom => EarlierDay(Latest);

    public static DateOnly? EarlierDay(string? day) =>
        LocalDay.Parse(day) is { } d ? d.AddDays(-OverlapDays) : null;

    public static string? Earlier(string? day) =>
        EarlierDay(day) is { } d ? LocalDay.Format(d) : null;

    /// True when somebody is chosen now (or minimum was lowered) whose older photos were left out on the old computer.
    /// Suggests "Everything" to find those older photos.
    public bool LeavesOut(IEnumerable<string> chosenMembers, int minimum)
    {
        if (Photos == null) return false;
        if (minimum < Minimum) return true;
        var kept = new HashSet<string>(Members ?? [], StringComparer.Ordinal);
        return chosenMembers.Any(m => !kept.Contains(m));
    }

    public bool LeavesOut(Selection selection) =>
        LeavesOut(ChosenMembersOf(selection), selection.Minimum);

    public static string[] ChosenMembersOf(Selection selection)
    {
        var ids = new HashSet<string>(StringComparer.Ordinal);
        foreach (var rule in selection.Rules.Values)
        {
            if (!rule.KeepOut && rule.Include != null)
                ids.Add(rule.Include.Id);
        }
        foreach (var photo in selection.Library.Photos)
        {
            var choice = selection.Get(photo);
            if (choice == null || choice.Recognize) continue;
            foreach (string id in choice.Members)
                if (!string.IsNullOrWhiteSpace(id)) ids.Add(id);
        }
        return [.. ids.Order(StringComparer.Ordinal)];
    }
}

public static class LibraryDaysExtensions
{
    /// Record which person this computer sends for (or clear it when sending without a code).
    public static SavedAlbumState WithSendsFor(this SavedAlbumState state, string? member, AlbumInfo album) =>
        state with
        {
            SendsFor = string.IsNullOrWhiteSpace(member)
                ? null
                : new SendsForPerson(member, album.Members.FirstOrDefault(m => string.Equals(m.Id, member, StringComparison.Ordinal))?.Name ?? member)
        };

    /// True when this computer already has local history for `sourceKey` (or pre-feature receipts).
    public static bool HasOwnHistory(this SavedAlbumState saved, string sourceKey)
    {
        if (saved.Imported != null)
            return saved.Imported.TryGetValue(sourceKey, out var d) && (d.Photos != null || d.Videos != null);
        return saved.Receipts.Count > 0;
    }

    /// Libraries of the same source that this folder may continue: "Is this the same library?"
    /// Empty when this computer has local history of its own, was already asked, is continuing one, or has unfinished work.
    public static AlbumLibrary[] Offers(
        this SavedAlbumState saved,
        IEnumerable<AlbumLibrary> libraries,
        string source,
        string libraryId,
        string sourceKey)
    {
        if (saved.HasUnfinishedWork || saved.HasOwnHistory(sourceKey)) return [];
        if (saved.LibraryAsked?.Contains(sourceKey, StringComparer.Ordinal) == true) return [];
        if (saved.Continued?.ContainsKey(sourceKey) == true) return [];

        return libraries
            .Where(l => string.Equals(l.Source, source, StringComparison.Ordinal)
                && !string.Equals(l.Library, libraryId, StringComparison.Ordinal)
                && l.Latest != null)
            .OrderByDescending(l => l.Latest, StringComparer.Ordinal)
            .ThenBy(l => l.Library, StringComparer.Ordinal)
            .ToArray();
    }

    /// The person said no: another library. Asked once for this folder.
    public static SavedAlbumState StartNew(this SavedAlbumState saved, string sourceKey)
    {
        if (saved.LibraryAsked?.Contains(sourceKey, StringComparer.Ordinal) == true) return saved;
        string[] asked = [.. (saved.LibraryAsked ?? []), sourceKey];
        return saved with { LibraryAsked = asked };
    }

    /// The person said yes: begin 30 days before the old library's last day and send `continues` in the next report.
    public static SavedAlbumState GoOnFrom(
        this SavedAlbumState saved,
        AlbumLibrary old,
        string source,
        string libraryId,
        string sourceKey)
    {
        if (!saved.Offers([old], source, libraryId, sourceKey).Contains(old))
            return saved;

        var continued = saved.Continued != null
            ? new Dictionary<string, AlbumLibrary>(saved.Continued, StringComparer.Ordinal)
            : new Dictionary<string, AlbumLibrary>(StringComparer.Ordinal);
        continued[sourceKey] = old;

        var imported = saved.Imported != null
            ? new Dictionary<string, ImportDays>(saved.Imported, StringComparer.Ordinal)
            : new Dictionary<string, ImportDays>(StringComparer.Ordinal);
        imported[sourceKey] = new ImportDays(
            Photos: AlbumLibrary.Earlier(old.Photos?.To),
            Videos: AlbumLibrary.Earlier(old.Videos?.To));

        return saved with { Continued = continued, Imported = imported };
    }
}

public sealed record LibraryReportBefore(string Source, string Library);

/// One finished import queued to report to `POST /api/import/history`.
/// Stored in a sidecar `.reports.json` file beside the album state file; never holds a key or secret.
public sealed record LibraryReport(
    string Member,
    string AlbumId,
    long Generation,
    string Source,
    string Library,
    string? Run,
    string? Start,
    string Reach,
    bool Photos,
    bool Videos,
    string[] Members,
    int Minimum,
    LibraryReportBefore? Continues = null)
{
    public bool SameAs(LibraryReport other) =>
        string.Equals(Member, other.Member, StringComparison.Ordinal)
        && string.Equals(AlbumId, other.AlbumId, StringComparison.Ordinal)
        && Generation == other.Generation
        && string.Equals(Source, other.Source, StringComparison.Ordinal)
        && string.Equals(Library, other.Library, StringComparison.Ordinal)
        && string.Equals(Run, other.Run, StringComparison.Ordinal)
        && string.Equals(Start, other.Start, StringComparison.Ordinal)
        && string.Equals(Reach, other.Reach, StringComparison.Ordinal)
        && Photos == other.Photos
        && Videos == other.Videos
        && Minimum == other.Minimum
        && Equals(Continues, other.Continues)
        && Members.SequenceEqual(other.Members, StringComparer.Ordinal);

    /// Request JSON for `POST /api/import/history`: explicit `"start": null`, omitted `run`/`continues` when null,
    /// and local `Member` guard excluded from the request body.
    public byte[] ToRequestBody()
    {
        using var ms = new MemoryStream();
        using (var writer = new Utf8JsonWriter(ms))
        {
            writer.WriteStartObject();
            writer.WriteString("albumId", AlbumId);
            writer.WriteNumber("generation", Generation);
            writer.WriteString("source", Source);
            writer.WriteString("library", Library);
            if (Run != null) writer.WriteString("run", Run);
            if (Start != null) writer.WriteString("start", Start);
            else writer.WriteNull("start");
            writer.WriteString("reach", Reach);
            writer.WriteBoolean("photos", Photos);
            writer.WriteBoolean("videos", Videos);
            writer.WriteStartArray("members");
            foreach (string m in Members) writer.WriteStringValue(m);
            writer.WriteEndArray();
            writer.WriteNumber("minimum", Minimum);
            if (Continues != null)
            {
                writer.WriteStartObject("continues");
                writer.WriteString("source", Continues.Source);
                writer.WriteString("library", Continues.Library);
                writer.WriteEndObject();
            }
            writer.WriteEndObject();
        }
        return ms.ToArray();
    }
}

/// Sidecar queue for `POST /api/import/history` reports beside `StateStore`'s album file.
/// Kept separate from `SavedAlbumState` so UI saves never revive a report that was already delivered.
public sealed class LibraryReportStore
{
    public const int MaxReports = 50;
    private readonly string path;
    private readonly Action<string, byte[]> writeAtomic;
    private readonly object gate = new();
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    internal LibraryReportStore(string path, Action<string, byte[]> writeAtomic)
    {
        this.path = path;
        this.writeAtomic = writeAtomic;
    }

    public string FilePath => path;

    public LibraryReport[] Read()
    {
        lock (gate)
        {
            if (!File.Exists(path)) return [];
            try
            {
                return JsonSerializer.Deserialize<LibraryReport[]>(File.ReadAllBytes(path), Json) ?? [];
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException)
            {
                return [];
            }
        }
    }

    public void Save(IReadOnlyList<LibraryReport> reports)
    {
        lock (gate)
        {
            if (reports.Count == 0)
            {
                if (File.Exists(path)) File.Delete(path);
                return;
            }
            var trimmed = reports.Count > MaxReports ? reports.TakeLast(MaxReports).ToArray() : [.. reports];
            writeAtomic(path, JsonSerializer.SerializeToUtf8Bytes(trimmed, Json));
        }
    }

    public void Append(LibraryReport report)
    {
        lock (gate)
        {
            var current = Read();
            Save([.. current, report]);
        }
    }

    public void Remove(LibraryReport report)
    {
        lock (gate)
        {
            var current = Read();
            var rest = current.Where(r => !r.SameAs(report)).ToArray();
            if (rest.Length != current.Length) Save(rest);
        }
    }
}

public sealed partial class StateStore
{
    public LibraryReportStore ReportsFor(Uri address, string? albumId = null)
    {
        string statePath = PathFor(address, albumId);
        string name = "reports-" + Path.GetFileNameWithoutExtension(statePath) + ".json";
        return new(Path.Combine(Path.GetDirectoryName(statePath)!, name), Write);
    }

    internal static LibraryReport? BuildReport(
        SavedAlbumState state,
        LastImportRun run,
        string? runToken,
        bool photosComplete,
        bool videosComplete)
    {
        if (string.IsNullOrWhiteSpace(run.Member)
            || string.IsNullOrWhiteSpace(state.AlbumId)
            || state.Generation == null
            || string.IsNullOrWhiteSpace(run.Reach)
            || string.IsNullOrWhiteSpace(run.Source)
            || string.IsNullOrWhiteSpace(run.LibraryId))
            return null;

        LibraryReportBefore? continues = null;
        if (state.Continued != null
            && state.Continued.TryGetValue(run.SourceKey, out var old)
            && string.Equals(old.Source, run.Source, StringComparison.Ordinal)
            && !string.Equals(old.Library, run.LibraryId, StringComparison.Ordinal))
        {
            continues = new LibraryReportBefore(old.Source, old.Library);
        }

        string[] members = (run.Members ?? [])
            .Where(m => !string.IsNullOrWhiteSpace(m))
            .Distinct(StringComparer.Ordinal)
            .Order(StringComparer.Ordinal)
            .ToArray();

        return new LibraryReport(
            Member: run.Member,
            AlbumId: state.AlbumId,
            Generation: state.Generation.Value,
            Source: run.Source,
            Library: run.LibraryId,
            Run: runToken,
            Start: run.Start,
            Reach: run.Reach,
            Photos: photosComplete,
            Videos: videosComplete,
            Members: members,
            Minimum: run.Minimum == 2 ? 2 : 1,
            Continues: continues);
    }

    internal static Dictionary<string, AlbumLibrary>? DropContinued(SavedAlbumState state, string sourceKey)
    {
        if (state.Continued == null || !state.Continued.ContainsKey(sourceKey)) return state.Continued;
        var next = new Dictionary<string, AlbumLibrary>(state.Continued, StringComparer.Ordinal);
        next.Remove(sourceKey);
        return next.Count > 0 ? next : null;
    }

    internal SavedAlbumState NoteFinishedReport(
        Uri address,
        SavedAlbumState before,
        SavedAlbumState after,
        LastImportRun run,
        string? runToken,
        bool photosLeftOut,
        bool videosLeftOut,
        bool videosCompleted)
    {
        if (run.Member == null || run.Reported) return after;
        bool photosComplete = !run.PhotosReported && run.Media != MediaChoice.Videos && !photosLeftOut;
        bool videosComplete = run.Media != MediaChoice.Photos && videosCompleted && !videosLeftOut;
        // If photos were already reported when sealed during a "both" run and videos never ran, nothing new remains.
        if (run.PhotosReported && (run.Media == MediaChoice.Photos || !videosCompleted))
            return after with { Continued = DropContinued(after, run.SourceKey) };

        var report = BuildReport(before, run, runToken, photosComplete, videosComplete);
        if (report == null) return after;
        ReportsFor(address, before.AlbumId).Append(report);
        return after with { Continued = DropContinued(after, run.SourceKey) };
    }

    internal SavedAlbumState? NoteSealedReport(
        Uri address,
        string albumId,
        SavedDelivery delivery,
        bool videos,
        bool extraLeftOut = false)
    {
        string path = PathFor(address, albumId);
        if (!File.Exists(path)) return null;
        SavedAlbumState current;
        try { current = ReadFile(path, expectedAddress: null, expectedAlbumId: albumId); }
        catch (Exception ex) when (ex is ImportProblem or IOException or UnauthorizedAccessException) { return null; }

        if (current.ActiveRun is not { } run || string.IsNullOrWhiteSpace(run.Member) || run.Reported)
            return null;
        if (!string.Equals(delivery.Source, run.Source, StringComparison.Ordinal)
            || !string.Equals(delivery.LibraryId, run.LibraryId, StringComparison.Ordinal))
            return null;

        bool earlierUnresolved = delivery.EarlierFailed > delivery.EarlierRefused;
        bool photosComplete;
        bool videosComplete;
        LastImportRun nextRun;

        if (!videos)
        {
            if (run.PhotosReported || run.Media == MediaChoice.Videos) return null;
            photosComplete = !(run.PhotosLeftOut || earlierUnresolved || extraLeftOut);
            videosComplete = false;
            nextRun = run.Media == MediaChoice.Photos
                ? run with { Reported = true, PhotosReported = true }
                : run with { PhotosReported = true };
        }
        else
        {
            if (run.Media == MediaChoice.Photos) return null;
            photosComplete = run.Media == MediaChoice.Both && !run.PhotosReported && !run.PhotosLeftOut;
            videosComplete = !(run.VideosLeftOut || earlierUnresolved || extraLeftOut);
            nextRun = run with { Reported = true, PhotosReported = run.PhotosReported || photosComplete };
        }

        var report = BuildReport(current, run, delivery.Run, photosComplete, videosComplete);
        if (report == null) return null;
        ReportsFor(address, albumId).Append(report);
        var updated = current with
        {
            ActiveRun = nextRun,
            Continued = DropContinued(current, run.SourceKey)
        };
        Save(updated);
        return updated;
    }
}

public sealed partial class AlbumClient
{
    private sealed record HistoryAnswer(string Member, AlbumLibrary[] Libraries);

    /// Read the libraries of the person this computer sends for (`GET /api/import/history`).
    /// Returns empty without making any request when not connected with a code.
    public async Task<AlbumLibrary[]> FetchLibraries(Uri address, CancellationToken stop = default)
    {
        if (string.IsNullOrWhiteSpace(ConnectedMember)) return [];
        var answer = await CheckedRequest<HistoryAnswer>(
            new(address, "api/import/history"), null, HttpStatusCode.OK, stop).ConfigureAwait(false);
        if (answer == null
            || !string.Equals(answer.Member, ConnectedMember, StringComparison.Ordinal)
            || answer.Libraries == null)
            throw Unexpected();

        foreach (var lib in answer.Libraries)
        {
            if (lib == null
                || string.IsNullOrWhiteSpace(lib.Source)
                || string.IsNullOrWhiteSpace(lib.Library)
                || lib.Members == null
                || lib.Minimum is not (1 or 2)
                || !ValidDays(lib.Photos)
                || !ValidDays(lib.Videos))
                throw Unexpected();
        }
        return answer.Libraries;
    }

    private static bool ValidDays(AlbumLibraryDays? days) =>
        days == null || (LocalDay.Parse(days.To) != null && (days.From == null || LocalDay.Parse(days.From) != null));

    /// Hand over queued reports for this album, oldest first.
    /// Drops a report only on 200, 202, 400, 404, 409 (or when the computer changed hands to another person).
    /// Keeps the report on 401, 403, 5xx, or network errors so nothing is lost while waiting after a restore.
    public async Task DeliverReports(Uri address, LibraryReportStore store, CancellationToken stop = default)
    {
        if (string.IsNullOrWhiteSpace(ConnectedMember) || string.IsNullOrWhiteSpace(ConnectedAlbumId)) return;
        foreach (var report in store.Read())
        {
            if (!string.Equals(report.AlbumId, ConnectedAlbumId, StringComparison.Ordinal)) continue;
            if (string.Equals(report.Member, ConnectedMember, StringComparison.Ordinal))
            {
                using var req = new HttpRequestMessage(HttpMethod.Post, new Uri(address, "api/import/history"))
                {
                    Content = new ByteArrayContent(report.ToRequestBody())
                };
                req.Content.Headers.ContentType = new MediaTypeHeaderValue("application/json");
                using var deadline = CancellationTokenSource.CreateLinkedTokenSource(stop);
                deadline.CancelAfter(requestTimeout);
                HttpResponseMessage response;
                try
                {
                    response = await http.SendAsync(req, HttpCompletionOption.ResponseContentRead, deadline.Token).ConfigureAwait(false);
                }
                catch (ConnectProblem) { throw; }
                catch (OperationCanceledException) when (stop.IsCancellationRequested) { throw; }
                catch (Exception ex) when (ex is HttpRequestException or IOException or OperationCanceledException)
                {
                    throw new ImportProblem("Could not reach the album to report the import.");
                }
                using (response)
                {
                    if (response.StatusCode is not (HttpStatusCode.OK or HttpStatusCode.Accepted
                        or HttpStatusCode.BadRequest or HttpStatusCode.NotFound or HttpStatusCode.Conflict))
                        throw new ImportProblem("The album did not accept the import report yet.");
                }
            }
            store.Remove(report);
        }
    }

    /// Best-effort delivery after an import or when opening the album: never holds up an import or shows an error.
    public async Task TryDeliverReports(Uri address, LibraryReportStore store, CancellationToken stop = default)
    {
        if (string.IsNullOrWhiteSpace(ConnectedMember) || string.IsNullOrWhiteSpace(ConnectedAlbumId)) return;
        if (store.Read().Length == 0) return;
        try { await DeliverReports(address, store, stop).ConfigureAwait(false); }
        catch (Exception ex) when (ex is ConnectProblem or ImportProblem or HttpRequestException or IOException or UnauthorizedAccessException) { }
        catch (OperationCanceledException) when (!stop.IsCancellationRequested) { }
    }

    /// Best-effort delivery for a saved album state: does nothing without queued reports and never throws.
    public static async Task TryDeliverReports(
        SavedAlbumState state,
        LibraryReportStore store,
        IAlbumKeys keys,
        CancellationToken stop = default,
        Func<CertTrust, AlbumWire>? testWire = null)
    {
        if (store.Read().Length == 0) return;
        try
        {
            using var plain = new AlbumClient(requestTimeout: TimeSpan.FromSeconds(15), maxRetries: 0);
            var (client, dest) = await plain.OpenSaved(state, keys, stop, testWire).ConfigureAwait(false);
            bool owns = !ReferenceEquals(client, plain);
            try { await client.DeliverReports(dest.Address, store, stop).ConfigureAwait(false); }
            finally { if (owns) client.Dispose(); }
        }
        catch (Exception ex) when (ex is ConnectProblem or ImportProblem or HttpRequestException or IOException or UnauthorizedAccessException) { }
        catch (OperationCanceledException) when (!stop.IsCancellationRequested) { }
    }

    internal async Task OnSealed(
        Uri address,
        StateStore store,
        SavedDelivery delivery,
        Action<SavedAlbumState>? updateSaved,
        CancellationToken stop,
        bool videos = false,
        bool extraLeftOut = false)
    {
        if (string.IsNullOrWhiteSpace(ConnectedMember) || string.IsNullOrWhiteSpace(ConnectedAlbumId)) return;
        try
        {
            var updated = store.NoteSealedReport(address, ConnectedAlbumId, delivery, videos, extraLeftOut);
            if (updated != null) updateSaved?.Invoke(updated);
            await TryDeliverReports(address, store.ReportsFor(address, ConnectedAlbumId), stop).ConfigureAwait(false);
        }
        catch (Exception ex) when (ex is ConnectProblem or ImportProblem or IOException or UnauthorizedAccessException) { }
        catch (OperationCanceledException) when (!stop.IsCancellationRequested) { }
    }
}
