using System.Text;
using System.Text.Json;

namespace OurDays.Import;

public sealed record SavedRule(string Label, string? MemberId, bool KeepOut, bool WithOthers = false);
public sealed record SavedChoice(string Relative, string[] Members, string? FallbackDate, bool Recognize = false);
public sealed record SavedZone(string Relative, string ZoneId);

public sealed record PendingItem(
    string Id,
    string Relative,
    long Bytes,
    DateTime Modified,
    string[] Members,
    string? DateHint,
    string? Location,
    string[] People,
    bool Recognize = false);

public sealed record PendingBatch(
    string BatchId,
    string Source,
    string LibraryId,
    string Root,
    PendingItem[] Items,
    string[] Acknowledged,
    string[]? AllowedSourceIds = null,
    string[]? SkippedIds = null,
    int? MinimumMembers = null);

public sealed record SavedSentItem(string Id, string Revision, string? ChoiceSignature = null);

public sealed record SavedDelivery(
    string Run,
    string Source,
    string LibraryId,
    string Root,
    string[] Batches,
    SavedSentItem[] Sent,
    bool Sealed = false,
    int EarlierAdded = 0,
    int EarlierAlreadyInAlbum = 0,
    int EarlierWaiting = 0,
    int EarlierFailed = 0,
    int EarlierRefused = 0);

public sealed record SavedReceipt(string Revision, string Outcome);

public sealed record SavedAlbumState(
    int Version,
    string Address,
    string? Source,
    string? Root,
    string? DefaultZoneId,
    SavedRule[] Rules,
    SavedChoice[] Choices,
    SavedZone[] TripZones,
    PendingBatch? Pending,
    Dictionary<string, SavedReceipt> Receipts,
    string[]? KnownFiles = null,
    string? StartDate = null,
    string? SenderId = null,
    bool SenderChosen = false,
    string? AlbumId = null,
    long? Generation = null,
    string[]? WithOthersMembers = null,
    SavedChoice[]? AloneChoices = null,
    bool IncludeArchived = false,
    bool IncludePets = true,
    bool IncludeUnlabelled = false,
    SavedDelivery? Delivery = null,
    int Minimum = 1,
    string? Media = null,
    string[]? LeftOutApps = null,
    Dictionary<string, ImportDays>? Imported = null,
    LastImportRun? ActiveRun = null,
    string? OwnStartDate = null,
    bool HasOwnStartDate = false,
    Dictionary<string, AlbumLibrary>? Continued = null,
    string[]? LibraryAsked = null,
    SendsForPerson? SendsFor = null,
    SavedSearchMemory? Search = null)
{
    public const int CurrentVersion = 2;
    // An app from before "At least two" would not see the rule and would send photos of one person. It refuses version 3.
    public const int MinimumVersion = 3;
    public static int VersionFor(int minimum) => minimum == 2 ? MinimumVersion : CurrentVersion;
    public bool HasUnfinishedWork => Pending != null || Delivery != null;
    public bool ProcessingOnAlbum => Pending == null && Delivery is { Sealed: true, Sent.Length: > 0 };
    public bool HasImportedHistory => Receipts.Count > 0
        || (Imported != null && Imported.Values.Any(d => d.Photos != null || d.Videos != null));
}

public sealed record ResumeReport(
    int Kept,
    int DroppedEdited,
    int DroppedDeleted,
    int DroppedChanged,
    int DroppedBlocked,
    int BlockedAlreadyReceived)
{
    public static readonly ResumeReport Empty = new(0, 0, 0, 0, 0, 0);
    public bool HasChanges => DroppedEdited > 0 || DroppedDeleted > 0 || DroppedChanged > 0 || DroppedBlocked > 0;

    public string Note(bool ukrainian = false)
    {
        if (!HasChanges) return "";
        var parts = new List<string>();
        if (DroppedEdited > 0)
            parts.Add(ukrainian
                ? $"Змінено на ПК (перенесено в наступну партію): {DroppedEdited:N0}"
                : $"Edited on this PC (moved to the next batch): {DroppedEdited:N0}");
        if (DroppedDeleted > 0)
            parts.Add(ukrainian
                ? $"Зникли з папки (пропущено): {DroppedDeleted:N0}"
                : $"Missing from the folder (skipped): {DroppedDeleted:N0}");
        if (DroppedChanged > 0)
            parts.Add(ukrainian
                ? $"Більше не відповідають вибору (пропущено в старій партії): {DroppedChanged:N0}"
                : $"No longer match your choices (left out of the old batch): {DroppedChanged:N0}");
        if (DroppedBlocked > 0)
            parts.Add(ukrainian
                ? $"Позначено «Не додавати» (не надіслано): {DroppedBlocked:N0}"
                : $"Now set to Keep out (not sent): {DroppedBlocked:N0}");
        if (BlockedAlreadyReceived > 0)
            parts.Add(ukrainian
                ? $"Із них уже надійшли в незавершену партію альбому й не були завершені: {BlockedAlreadyReceived:N0}"
                : $"Of those, {BlockedAlreadyReceived:N0} had already reached the album in the unfinished batch and were not finished with it");
        return string.Join("\n", parts);
    }
}

public enum SkipReason
{
    FileInUse,
    Missing,
    Changed,
    Unreadable,
    TooLarge
}

public sealed record SkippedFile(string Relative, SkipReason Reason);

public static class SkippedReport
{
    public static string Format(IReadOnlyList<SkippedFile> skipped, bool ukrainian = false)
    {
        if (skipped.Count == 0) return "";
        var lines = new List<string>();
        foreach (var group in skipped.GroupBy(s => s.Reason).OrderBy(g => g.Key))
        {
            int n = group.Count();
            lines.Add(group.Key switch
            {
                SkipReason.FileInUse => ukrainian
                    ? $"Пропущено (файл зайнятий іншою програмою): {n:N0}. Закрийте інші програми й повторіть імпорт."
                    : $"Skipped (file in use by another program): {n:N0}. Close other programs using these files and run import again.",
                SkipReason.Missing => ukrainian
                    ? $"Пропущено (файл зник із папки під час надсилання): {n:N0}. Перевірте папку й повторіть імпорт."
                    : $"Skipped (file disappeared from the folder during upload): {n:N0}. Check the folder and run import again.",
                SkipReason.Changed => ukrainian
                    ? $"Пропущено (файл змінився під час надсилання): {n:N0}. Повторіть імпорт, щоб надіслати оновлену версію."
                    : $"Skipped (file changed during upload): {n:N0}. Run import again to send the updated version.",
                SkipReason.TooLarge => ukrainian
                    ? $"Пропущено (завеликий файл для альбому): {n:N0}. Зменште розмір файлу або залиште його поза імпортом."
                    : $"Skipped (too large for the album): {n:N0}. Reduce the file size or leave it out.",
                _ => ukrainian
                    ? $"Пропущено (не вдалося прочитати файл): {n:N0}. Перевірте права доступу й повторіть імпорт."
                    : $"Skipped (could not read file): {n:N0}. Check file permissions and run import again."
            });
        }
        return string.Join("\n", lines);
    }
}

public sealed record SendOutcome(Summary Summary, ResumeReport Resume, SkippedFile[] Skipped, string? Warning = null, Summary? EarlierRun = null);

public sealed partial class StateStore
{
    private readonly string directory;
    private readonly Action<string>? protectFile;
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web)
    {
        WriteIndented = true,
        RespectRequiredConstructorParameters = true,
        RespectNullableAnnotations = true
    };

    public StateStore(string? directory = null, Action<string>? protectFile = null)
    {
        this.directory = directory ?? Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "OurDays");
        this.protectFile = protectFile;
    }

    public string PathFor(Uri address, string? albumId = null)
    {
        if (!string.IsNullOrWhiteSpace(albumId))
        {
            string idHash = Library.Digest("id:" + albumId.Trim())[..24].ToLowerInvariant();
            return Path.Combine(directory, $"album-id-{idHash}.json");
        }
        string normalized = AlbumClient.Origin(address.AbsoluteUri).AbsoluteUri;
        string hash = Library.Digest(normalized)[..24].ToLowerInvariant();
        return Path.Combine(directory, $"album-{hash}.json");
    }

    public SavedAlbumState? Load(Uri address, string? albumId = null, long? generation = null)
    {
        string normalized = AlbumClient.Origin(address.AbsoluteUri).AbsoluteUri;
        if (!string.IsNullOrWhiteSpace(albumId))
        {
            string idPath = PathFor(address, albumId);
            if (File.Exists(idPath))
            {
                var parsed = ReadFile(idPath, expectedAddress: null, expectedAlbumId: albumId);
                bool genChanged = generation == null || parsed.Generation == null || parsed.Generation != generation;
                return genChanged
                    ? parsed with
                    {
                        Address = normalized,
                        Generation = generation,
                        Pending = null,
                        Delivery = null,
                        Receipts = new Dictionary<string, SavedReceipt>(StringComparer.Ordinal),
                        Imported = null,
                        ActiveRun = null,
                        Continued = null,
                        LibraryAsked = null
                    }
                    : parsed with { Address = normalized };
            }
            // Legacy upgrade: only adopt an address-keyed file if it had no albumId yet,
            // and clear receipts/pending so the album is checked fresh under its new identity.
            string legacyPath = PathFor(address, null);
            if (File.Exists(legacyPath))
            {
                var legacy = ReadFile(legacyPath, expectedAddress: normalized, expectedAlbumId: null);
                if (string.IsNullOrWhiteSpace(legacy.AlbumId))
                {
                    return legacy with
                    {
                        Address = normalized,
                        AlbumId = albumId,
                        Generation = generation,
                        Pending = null,
                        Delivery = null,
                        Receipts = new Dictionary<string, SavedReceipt>(StringComparer.Ordinal),
                        Imported = null,
                        ActiveRun = null,
                        Continued = null,
                        LibraryAsked = null
                    };
                }
            }
            return null;
        }

        string path = PathFor(address, null);
        if (!File.Exists(path)) return null;
        var found = ReadFile(path, expectedAddress: normalized, expectedAlbumId: null);
        return string.IsNullOrWhiteSpace(found.AlbumId) ? found : null;
    }

    public LookList LookListFor(Uri address, string? albumId)
    {
        string statePath = PathFor(address, albumId);
        return new LookList(Path.ChangeExtension(statePath, ".looks.jsonl"));
    }

    public SavedAlbumState? LoadLatestPending()
    {
        if (!Directory.Exists(directory)) return null;
        SavedAlbumState? best = null;
        DateTime bestTime = DateTime.MinValue;
        foreach (string file in Directory.EnumerateFiles(directory, "album-*.json"))
        {
            try
            {
                var state = ReadFile(file, expectedAddress: null, expectedAlbumId: null);
                if (!state.HasUnfinishedWork) continue;
                var stamp = File.GetLastWriteTimeUtc(file);
                if (stamp >= bestTime) { best = state; bestTime = stamp; }
            }
            catch (Exception ex) when (ex is ImportProblem or IOException or UnauthorizedAccessException)
            {
                // Ignore unreadable or unrelated state files when scanning for a pending import.
            }
        }
        return best;
    }

    public void Save(SavedAlbumState state)
    {
        var origin = AlbumClient.Origin(state.Address);
        var normalized = state with { Version = SavedAlbumState.VersionFor(state.Minimum), Address = origin.AbsoluteUri };
        Write(PathFor(origin, normalized.AlbumId), Encoding.UTF8.GetBytes(JsonSerializer.Serialize(normalized, Json)));
    }

    private void Write(string target, byte[] payload)
    {
        Directory.CreateDirectory(directory);
        if (!OperatingSystem.IsWindows())
            File.SetUnixFileMode(directory, UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute);
        else
            protectFile?.Invoke(directory);

        string temp = Path.Combine(directory, $".{Path.GetFileName(target)}.{Guid.NewGuid():N}.tmp");
        try
        {
            using (var stream = new FileStream(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None,
                4096, FileOptions.WriteThrough))
            {
                stream.Write(payload);
                stream.Flush(flushToDisk: true);
            }
            if (!OperatingSystem.IsWindows())
                File.SetUnixFileMode(temp, UnixFileMode.UserRead | UnixFileMode.UserWrite);
            else
                protectFile?.Invoke(temp);
            File.Move(temp, target, overwrite: true);
        }
        catch
        {
            try { if (File.Exists(temp)) File.Delete(temp); } catch { }
            throw;
        }
    }

    public void ClearPending(Uri address, string? albumId = null)
    {
        string path = PathFor(address, albumId);
        if (!File.Exists(path)) return;
        var existing = ReadFile(path, expectedAddress: null, expectedAlbumId: albumId);
        if (existing.Pending == null && existing.Delivery == null && existing.ActiveRun == null) return;
        Save(existing with { Pending = null, Delivery = null, ActiveRun = null });
    }

    private static SavedAlbumState ReadFile(string path, string? expectedAddress, string? expectedAlbumId)
    {
        try
        {
            byte[] bytes = File.ReadAllBytes(path);
            var parsed = JsonSerializer.Deserialize<SavedAlbumState>(bytes, Json)
                ?? throw new ImportProblem("Saved import state could not be read. Review your choices again.");
            if (parsed.Version is not (1 or SavedAlbumState.CurrentVersion or SavedAlbumState.MinimumVersion) || string.IsNullOrWhiteSpace(parsed.Address))
                throw new ImportProblem("Saved import state has an unsupported version. Review your choices again.");
            string actual = AlbumClient.Origin(parsed.Address).AbsoluteUri;
            if (expectedAddress != null && !string.Equals(actual, expectedAddress, StringComparison.OrdinalIgnoreCase))
                throw new ImportProblem("Saved import state belongs to a different album address.");
            if (expectedAlbumId != null && !string.Equals(parsed.AlbumId, expectedAlbumId, StringComparison.Ordinal))
                throw new ImportProblem("Saved import state belongs to a different album.");
            return parsed with { Address = actual };
        }
        catch (JsonException)
        {
            throw new ImportProblem("Saved import state could not be read. Review your choices again.");
        }
    }
}
