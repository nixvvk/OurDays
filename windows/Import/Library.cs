using System.Globalization;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

namespace OurDays.Import;

public sealed class ImportProblem(string message) : Exception(message);
public sealed class UnreadablePhotoException(string message, Exception? inner = null) : Exception(message, inner);

internal sealed class ZipArchivePool : IDisposable
{
    private sealed class CachedPart : IDisposable
    {
        public readonly object Gate = new();
        public FileStream Stream;
        public ZipArchive Archive;
        public long Length;
        public DateTime Modified;

        public CachedPart(string path, long length, DateTime modified)
        {
            Length = length;
            Modified = modified;
            Stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            Archive = new ZipArchive(Stream, ZipArchiveMode.Read, leaveOpen: false);
        }

        public void Dispose()
        {
            try { Archive.Dispose(); } catch { }
            try { Stream.Dispose(); } catch { }
        }
    }

    private readonly object poolGate = new();
    private readonly Dictionary<string, CachedPart> parts = new(StringComparer.OrdinalIgnoreCase);
    private bool disposed;

    public FileStream ExtractToTransientFile(ZipLocation zip, long expectedBytes, string extension)
    {
        var archiveFile = new FileInfo(zip.ArchivePath);
        if (!Library.SafePath(archiveFile.Directory!) || !archiveFile.Exists || !Library.Visible(archiveFile)
            || archiveFile.Length != zip.ArchiveBytes || archiveFile.LastWriteTimeUtc != zip.ArchiveModified)
            throw Library.Changed();
        if (expectedBytes <= 0 || expectedBytes > Library.MaxArchivePhotoBytes)
            throw new UnreadablePhotoException("The archived photo exceeds the safety size limit.");

        CachedPart part;
        lock (poolGate)
        {
            if (disposed)
                throw new ObjectDisposedException(nameof(ZipArchivePool));
            if (parts.TryGetValue(zip.ArchivePath, out var existing))
            {
                if (existing.Length != zip.ArchiveBytes || existing.Modified != zip.ArchiveModified)
                {
                    existing.Dispose();
                    parts.Remove(zip.ArchivePath);
                    existing = null;
                }
            }
            if (existing == null)
            {
                try
                {
                    existing = new CachedPart(zip.ArchivePath, zip.ArchiveBytes, zip.ArchiveModified);
                }
                catch (InvalidDataException ex)
                {
                    throw new UnreadablePhotoException("Could not read this photo from the archive.", ex);
                }
                // Let IOException (e.g. antivirus/sharing lock) propagate so AlbumClient retries and reports FileInUse.
                parts[zip.ArchivePath] = existing;
            }
            part = existing;
        }

        string tempPath = Path.Combine(Path.GetTempPath(), $"ourdays-zip-{Guid.NewGuid():N}{extension}");
        FileStream? temp = null;
        try
        {
            lock (part.Gate)
            {
                if (part.Stream.Length != zip.ArchiveBytes
                    || File.GetLastWriteTimeUtc(part.Stream.SafeFileHandle) != zip.ArchiveModified)
                    throw Library.Changed();
                var entry = part.Archive.GetEntry(zip.EntryName);
                if (entry == null || entry.Length != expectedBytes || entry.Crc32 != zip.Crc32)
                    throw new UnreadablePhotoException("Could not read this photo from the archive.");
                // DeleteOnClose ensures zero extracted files remain on disk after preview, upload, or cancellation.
                temp = new FileStream(tempPath, FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None,
                    65536, FileOptions.DeleteOnClose);
                using var entryStream = entry.Open();
                byte[] buffer = new byte[65536];
                long copied = 0;
                int read;
                while ((read = entryStream.Read(buffer, 0, buffer.Length)) > 0)
                {
                    copied += read;
                    if (copied > expectedBytes)
                        throw new UnreadablePhotoException("Could not read this photo from the archive.");
                    temp.Write(buffer, 0, read);
                }
                if (copied != expectedBytes)
                    throw new UnreadablePhotoException("Could not read this photo from the archive.");
            }
            temp.Position = 0;
            return temp;
        }
        catch (Exception ex)
        {
            temp?.Dispose();
            try { if (File.Exists(tempPath)) File.Delete(tempPath); } catch { }
            if (ex is ImportProblem or UnreadablePhotoException) throw;
            throw new UnreadablePhotoException("Could not read this photo from the archive.", ex);
        }
    }

    public void Dispose()
    {
        lock (poolGate)
        {
            disposed = true;
            foreach (var p in parts.Values) p.Dispose();
            parts.Clear();
        }
    }
}

public sealed record ZipLocation(
    string ArchivePath,
    string EntryName,
    long ArchiveBytes,
    DateTime ArchiveModified,
    uint Crc32)
{
    internal ZipArchivePool? Pool { get; init; }

    public bool Equals(ZipLocation? other) =>
        other is not null
        && string.Equals(ArchivePath, other.ArchivePath, StringComparison.Ordinal)
        && string.Equals(EntryName, other.EntryName, StringComparison.Ordinal)
        && ArchiveBytes == other.ArchiveBytes
        && ArchiveModified == other.ArchiveModified
        && Crc32 == other.Crc32;

    public override int GetHashCode() =>
        HashCode.Combine(ArchivePath, EntryName, ArchiveBytes, ArchiveModified, Crc32);
}

public sealed record DuplicateConflict(
    string CanonicalRelative,
    string[] CopyRelatives,
    string Reason);

public sealed record Photo(
    string PathName,
    string Relative,
    long Bytes,
    DateTime Modified,
    Metadata Data,
    DateOnly? ExifDay = null,
    ZipLocation? Archive = null,
    string? Sha256 = null,
    string[]? DuplicateRelatives = null)
{
    public string Extension => Path.GetExtension(Archive?.EntryName ?? PathName).ToLowerInvariant();
    public string Format => Extension switch { ".jpg" or ".jpeg" => "JPEG", _ => Extension[1..].ToUpperInvariant() };
    public string Revision => Modified.ToString("yyyy-MM-dd'T'HH:mm:ss.ffffff'Z'", CultureInfo.InvariantCulture);

    public string ComputeSha256()
    {
        if (!string.IsNullOrEmpty(Sha256)) return Sha256;
        using var stream = Open();
        return Convert.ToHexString(SHA256.HashData(stream)).ToLowerInvariant();
    }

    public FileStream Open()
    {
        if (Archive is { } zip)
            return OpenFromArchive(zip);
        var file = new FileInfo(PathName);
        if (!Library.SafePath(file.Directory!) || !file.Exists || !Library.Visible(file)
            || file.Length != Bytes || file.LastWriteTimeUtc != Modified) throw Library.Changed();
        var stream = file.OpenRead();
        if (stream.Length == Bytes && File.GetLastWriteTimeUtc(stream.SafeFileHandle) == Modified) return stream;
        stream.Dispose();
        throw Library.Changed();
    }

    private FileStream OpenFromArchive(ZipLocation zip)
    {
        if (zip.Pool != null)
            return zip.Pool.ExtractToTransientFile(zip, Bytes, Extension);
        using var oneShot = new ZipArchivePool();
        return oneShot.ExtractToTransientFile(zip, Bytes, Extension);
    }

    internal bool Same(Photo other) =>
        Bytes == other.Bytes && Modified == other.Modified && Data.Status == other.Data.Status &&
        Data.People.SequenceEqual(other.Data.People) && Data.TakenAt == other.Data.TakenAt &&
        Data.Location == other.Data.Location && Data.Trashed == other.Data.Trashed &&
        Data.Archived == other.Data.Archived && Data.Favorited == other.Data.Favorited &&
        Equals(Archive, other.Archive);
}

public sealed record Library(
    string Root,
    bool IsTakeout,
    IReadOnlyList<Photo> Photos,
    int Skipped,
    string[]? MissingParts = null,
    int CorruptEntries = 0,
    string[]? ArchivePaths = null,
    string[]? UnreadableParts = null,
    int LoosePhotosIgnored = 0,
    int DuplicateCount = 0,
    DuplicateConflict[]? DuplicateConflicts = null,
    IReadOnlyList<Photo>? RawPhotos = null,
    int OtherZipsIgnored = 0,
    int OtherProductsNotRead = 0,
    int CopiesNotRead = 0)
{
    // A Takeout export where some copy could not be read (a missing or unreadable ZIP part, a folder or file that
    // could not be opened, a copy that could not be hashed). Such a copy may carry a Keep out label, so nothing is
    // sent until it is restored and the export is scanned again (G4: restrictions from every copy before selection).
    public bool IncompleteTakeout => IsTakeout
        && ((MissingParts is { Length: > 0 }) || (UnreadableParts is { Length: > 0 }) || CorruptEntries > 0 || CopiesNotRead > 0);

    internal const long MaxArchivePhotoBytes = 100 * 1024 * 1024;

    // Set only by CheckNothingLost on its own thread: the scan before a send counts what could not be read, without
    // reading dates or hashing copies again, so a copy briefly held by another program never stops the whole send.
    [ThreadStatic] private static bool countOnly;
    public const long MaxTotalSidecarBytes = 256L * 1024 * 1024;
    private const int MaxExifReadBytes = 65536;
    internal ZipArchivePool? ArchivePool { get; init; }

    public void ReleaseArchives() => ArchivePool?.Dispose();

    internal static bool IsTakeoutZipName(string name) =>
        name.StartsWith("takeout-", StringComparison.OrdinalIgnoreCase)
        && name.EndsWith(".zip", StringComparison.OrdinalIgnoreCase);

    public string Source => IsTakeout ? "google-takeout" : "windows-folder";
    public static string Digest(string value) => Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(value)));

    // Keep a random key in the Windows profile. Only opaque, per-library identifiers leave the PC.
    public string LibraryId(string localKey) => Digest(localKey + "\n" + Source + "\n" + Root);
    internal static ImportProblem Changed() => new("Files or labels changed. Choose the folder again and review the new selection.");

    internal static bool IsPhotoName(string name) => Path.GetExtension(name).ToLowerInvariant() is
        ".jpg" or ".jpeg" or ".png" or ".heic" or ".heif" or ".webp";

    internal static bool IsPhoto(FileInfo file) => IsPhotoName(file.Name);

    // Also omit cloud placeholders with RECALL_ON_OPEN or RECALL_ON_DATA_ACCESS.
    private const FileAttributes Skip = FileAttributes.Hidden | FileAttributes.System | FileAttributes.Offline |
        FileAttributes.ReparsePoint | (FileAttributes)0x40000 | (FileAttributes)0x400000;
    internal static bool Visible(FileSystemInfo item) => (item.Attributes & Skip) == 0 && !item.Name.StartsWith('.');
    internal static bool SafePath(DirectoryInfo? path)
    {
        // A Windows volume root itself can carry the system flag.
        for (; path?.Parent != null; path = path.Parent)
            if (!path.Exists || (path.Attributes & (Skip & ~FileAttributes.Hidden)) != 0) return false;
        return true;
    }

    // Google Photos folder names inside a Takeout export, the same list the Mac reader uses (TakeoutFolder.folders).
    private static readonly string[] PhotosFolderNames =
        ["google photos", "google foto", "google fotos", "google фото", "гугл фото", "google фотографії"];

    private static string Nfc(string value)
    {
        try { return value.Normalize(NormalizationForm.FormC); }
        catch (ArgumentException) { return value; }
    }

    internal static bool IsPhotosFolderName(string name)
    {
        string normalized = Nfc(name);
        return PhotosFolderNames.Any(f => string.Equals(Nfc(f), normalized, StringComparison.OrdinalIgnoreCase));
    }

    private static bool IsTakeoutFolderName(string name) => string.Equals(name, "Takeout", StringComparison.OrdinalIgnoreCase);

    // A '/'-separated path is in the Google Photos scope when it lies inside Takeout/<Google Photos>/,
    // or inside <Google Photos>/ at the archive root (exports without the Takeout/ prefix).
    internal static bool InPhotosScope(string normalizedPath)
    {
        var parts = normalizedPath.Split('/', StringSplitOptions.RemoveEmptyEntries);
        if (parts.Length >= 3 && IsTakeoutFolderName(parts[0]) && IsPhotosFolderName(parts[1])) return true;
        return parts.Length >= 2 && IsPhotosFolderName(parts[0]);
    }

    private static bool IsJsonName(string name) => Path.GetExtension(name).Equals(".json", StringComparison.OrdinalIgnoreCase);

    // Reads only the entry names of every part. Unreadable parts are reported later by the full scan.
    private static bool ArchivesHavePhotosFolder(IEnumerable<FileInfo> files, CancellationToken stop)
    {
        foreach (var zipFile in files)
        {
            stop.ThrowIfCancellationRequested();
            try
            {
                using var stream = new FileStream(zipFile.FullName, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
                using var archive = new ZipArchive(stream, ZipArchiveMode.Read, leaveOpen: false);
                foreach (var entry in archive.Entries)
                {
                    if (NormalizeZipEntryPath(entry.FullName) is { } path && InPhotosScope(path))
                        return true;
                }
            }
            catch (Exception ex) when (ex is InvalidDataException or IOException or UnauthorizedAccessException)
            {
            }
        }
        return false;
    }

    // True when a folder named Takeout with a Google Photos child lies inside the chosen folder, up to four levels down
    // (for example Downloads/takeout-...-001/Takeout/Google Photos). A folder that is only named like Google Photos,
    // without a Takeout parent, never switches the scope on, and neither does the chosen folder itself.
    private static bool FolderHasPhotosFolder(DirectoryInfo root)
    {
        var pending = new Stack<(DirectoryInfo Dir, int Depth)>();
        pending.Push((root, 0));
        while (pending.TryPop(out var item))
        {
            try
            {
                foreach (var sub in item.Dir.EnumerateDirectories())
                {
                    if (!Visible(sub)) continue;
                    if (IsPhotosScopeFolder(sub)) return true;
                    if (item.Depth < 3) pending.Push((sub, item.Depth + 1));
                }
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
            }
        }
        return false;
    }

    // A Google Photos folder whose parent is named Takeout, at any depth.
    private static bool IsPhotosScopeFolder(DirectoryInfo dir) =>
        IsPhotosFolderName(dir.Name) && dir.Parent is { } parent && IsTakeoutFolderName(parent.Name);

    private static bool Screenshot(string name) =>
        Regex.IsMatch(name, @"^(?:screen[ _-]?shot|screen[ _-]?capture|знімок екрана|скриншот)", RegexOptions.IgnoreCase);

    private static void ValidateLocalPath(DirectoryInfo dir)
    {
        if (OperatingSystem.IsWindows() && (dir.FullName.StartsWith(@"\\", StringComparison.Ordinal) ||
            new DriveInfo(dir.Root.FullName).DriveType == DriveType.Network))
            throw new ImportProblem("Choose a local folder on this PC.");
        if (!SafePath(dir) || !Visible(dir))
            throw new ImportProblem("Choose an available local folder, outside cloud sync and links.");
    }

    private static string? NormalizeZipEntryPath(string fullName)
    {
        if (string.IsNullOrWhiteSpace(fullName)) return null;
        // Reject absolute paths (leading slash, backslash, or drive letter) instead of trimming them.
        if (fullName.StartsWith('/') || fullName.StartsWith('\\') || (fullName.Length >= 2 && fullName[1] == ':'))
            return null;
        string clean = fullName.Replace('\\', '/');
        if (clean.EndsWith('/')) return null; // directory entry
        var parts = clean.Split('/', StringSplitOptions.RemoveEmptyEntries);
        if (parts.Length == 0) return null;
        foreach (var part in parts)
        {
            if (part is "." or ".." || part.StartsWith('.') || part.Contains(':'))
                return null;
        }
        return string.Join('/', parts);
    }

    private static string? NormalizeZipDirPath(string fullName)
    {
        if (string.IsNullOrWhiteSpace(fullName)) return null;
        if (fullName.StartsWith('/') || fullName.StartsWith('\\') || (fullName.Length >= 2 && fullName[1] == ':'))
            return null;
        string clean = fullName.Replace('\\', '/').TrimEnd('/');
        if (clean.Length == 0) return null;
        var parts = clean.Split('/', StringSplitOptions.RemoveEmptyEntries);
        if (parts.Length == 0 || parts.Any(p => p is "." or ".." || p.StartsWith('.') || p.Contains(':')))
            return null;
        return string.Join('/', parts);
    }

    private static bool IsZipSymlink(ZipArchiveEntry entry)
    {
        uint unixMode = (uint)(entry.ExternalAttributes >> 16);
        return (unixMode & 0xF000) == 0xA000;
    }

    private static bool IsZipHidden(ZipArchiveEntry entry) =>
        (entry.ExternalAttributes & (int)(FileAttributes.Hidden | FileAttributes.System)) != 0;

    internal static string[] DetectMissingZipParts(IEnumerable<string> zipPaths)
    {
        var missing = new List<string>();
        var regex = new Regex(@"^(?<prefix>.+-)(?<num>\d+)(?<ext>\.zip)$", RegexOptions.IgnoreCase);
        var groups = new Dictionary<string, (int width, string ext, HashSet<int> nums)>(StringComparer.OrdinalIgnoreCase);
        foreach (var path in zipPaths)
        {
            string name = Path.GetFileName(path);
            var m = regex.Match(name);
            if (!m.Success) continue;
            string prefix = m.Groups["prefix"].Value;
            string numText = m.Groups["num"].Value;
            if (!int.TryParse(numText, NumberStyles.None, CultureInfo.InvariantCulture, out int num) || num <= 0) continue;
            if (!groups.TryGetValue(prefix, out var g))
                groups[prefix] = g = (numText.Length, m.Groups["ext"].Value, []);
            g.nums.Add(num);
        }
        foreach (var (prefix, g) in groups.OrderBy(kv => kv.Key, StringComparer.OrdinalIgnoreCase))
        {
            int max = g.nums.Max();
            for (int i = 1; i <= max; i++)
            {
                if (!g.nums.Contains(i))
                    missing.Add(prefix + i.ToString(CultureInfo.InvariantCulture).PadLeft(g.width, '0') + g.ext);
            }
        }
        return missing.ToArray();
    }

    private static DateOnly? ReadZipExifDate(ZipArchiveEntry entry)
    {
        try
        {
            using var stream = entry.Open();
            byte[] buffer = new byte[(int)Math.Min(entry.Length, MaxExifReadBytes)];
            int total = 0, read;
            while (total < buffer.Length && (read = stream.Read(buffer, total, buffer.Length - total)) > 0)
                total += read;
            return ExifDate.ReadBytes(buffer.AsSpan(0, total));
        }
        catch
        {
            return null;
        }
    }

    private sealed record ZipEntryRef(
        string ArchivePath,
        long ArchiveBytes,
        DateTime ArchiveModified,
        string EntryName,
        string NormalizedPath,
        string LogicalDir,
        string FileName,
        long Length,
        DateTime ModifiedUtc,
        uint Crc32,
        DateOnly? ExifDay);

    public static Library ScanArchives(
        IEnumerable<string> zipPaths,
        CancellationToken stop = default,
        IProgress<int>? progress = null,
        string? logicalRoot = null,
        long maxTotalSidecarBytes = MaxTotalSidecarBytes) =>
        ScanArchivesCore(zipPaths, stop, progress, logicalRoot, loosePhotosIgnored: 0, maxTotalSidecarBytes: maxTotalSidecarBytes, otherZipCount: 0);

    internal static Library ScanArchivesCore(
        IEnumerable<string> zipPaths,
        CancellationToken stop,
        IProgress<int>? progress,
        string? logicalRoot,
        int loosePhotosIgnored,
        long maxTotalSidecarBytes,
        int otherZipCount = 0,
        int foldersNotRead = 0)
    {
        var files = zipPaths
            .Select(p => new FileInfo(Path.GetFullPath(p)))
            .OrderBy(f => f.FullName, StringComparer.OrdinalIgnoreCase)
            .ToArray();
        if (files.Length == 0)
            throw new ImportProblem("Choose at least one Google Takeout ZIP archive.");
        foreach (var f in files)
        {
            if (f.Directory == null) throw new ImportProblem("Choose a local folder on this PC.");
            ValidateLocalPath(f.Directory);
            if (!f.Exists || !Visible(f))
                throw new ImportProblem("This folder is unavailable. Check access and try again.");
        }
        string root = logicalRoot != null
            ? Path.TrimEndingDirectorySeparator(Path.GetFullPath(logicalRoot))
            : files[0].Directory!.FullName;
        var missingParts = DetectMissingZipParts(files.Select(f => f.FullName));
        var photos = new List<Photo>();
        var unreadableParts = new SortedSet<string>(StringComparer.OrdinalIgnoreCase);
        int skipped = 0, corrupt = 0, otherProducts = 0;
        long totalSidecarBytes = 0;
        // Pass 0: when any part holds a Google Photos folder, other Google products (Drive, Fit, …) are left unread.
        bool photosScope = ArchivesHavePhotosFolder(files, stop);

        // Pass 1: read archive directory listings and group every photo + JSON sidecar by logical directory across all parts.
        var byDir = new Dictionary<string, List<ZipEntryRef>>(StringComparer.OrdinalIgnoreCase);
        var hiddenDirs = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var seenPhotoPaths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var jsonCache = new Dictionary<(string archive, string entry), byte[]>();
        foreach (var zipFile in files)
        {
            stop.ThrowIfCancellationRequested();
            try
            {
                long archiveBytes = zipFile.Length;
                DateTime archiveMod = zipFile.LastWriteTimeUtc;
                using var stream = new FileStream(zipFile.FullName, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
                using var archive = new ZipArchive(stream, ZipArchiveMode.Read, leaveOpen: false);
                foreach (var entry in archive.Entries)
                {
                    stop.ThrowIfCancellationRequested();
                    if ((entry.FullName.EndsWith('/') || entry.FullName.EndsWith('\\'))
                        && IsZipHidden(entry)
                        && NormalizeZipDirPath(entry.FullName) is { } hiddenDir)
                    {
                        hiddenDirs.Add(hiddenDir);
                        continue;
                    }
                    string? normalized = NormalizeZipEntryPath(entry.FullName);
                    if (photosScope && normalized != null && !InPhotosScope(normalized))
                    {
                        // Never open, cache or count another product's files toward the sidecar limit or unreadable parts.
                        if (IsPhotoName(normalized) || IsJsonName(normalized)) otherProducts++;
                        continue;
                    }
                    if (IsZipSymlink(entry) || IsZipHidden(entry))
                    {
                        if (!string.IsNullOrEmpty(entry.FullName) && !entry.FullName.EndsWith('/') && !entry.FullName.EndsWith('\\'))
                            skipped++;
                        continue;
                    }
                    if (normalized == null)
                    {
                        if (!string.IsNullOrEmpty(entry.FullName) && !entry.FullName.EndsWith('/') && !entry.FullName.EndsWith('\\'))
                            skipped++;
                        continue;
                    }
                    int slash = normalized.LastIndexOf('/');
                    string dir = slash >= 0 ? normalized[..slash] : "";
                    string name = slash >= 0 ? normalized[(slash + 1)..] : normalized;
                    if (Screenshot(name)) { skipped++; continue; }

                    bool isPhoto = IsPhotoName(name);
                    bool isJson = IsJsonName(name);
                    if (!isPhoto && !isJson) continue;

                    if (isPhoto)
                    {
                        if (entry.Length <= 0 || entry.Length > MaxArchivePhotoBytes) { skipped++; continue; }
                        if (!seenPhotoPaths.Add(normalized)) { skipped++; continue; }
                        var exif = countOnly ? null : ReadZipExifDate(entry);
                        var mod = entry.LastWriteTime.UtcDateTime;
                        var item = new ZipEntryRef(zipFile.FullName, archiveBytes, archiveMod,
                            entry.FullName, normalized, dir, name, entry.Length, mod, entry.Crc32, exif);
                        if (!byDir.TryGetValue(dir, out var list)) byDir[dir] = list = [];
                        list.Add(item);
                    }
                    else if (isJson)
                    {
                        var item = new ZipEntryRef(zipFile.FullName, archiveBytes, archiveMod,
                            entry.FullName, normalized, dir, name, entry.Length, entry.LastWriteTime.UtcDateTime, entry.Crc32, null);
                        if (!byDir.TryGetValue(dir, out var list)) byDir[dir] = list = [];
                        if (entry.Length <= 0 || entry.Length > 2_097_152)
                        {
                            // Keep oversized/empty JSON in the index as invalid so its paired photo sees Match.Invalid.
                            list.Add(item);
                            continue;
                        }
                        if (totalSidecarBytes + entry.Length > maxTotalSidecarBytes)
                            throw new ImportProblem("The Google Takeout metadata files exceed the 256 MB memory safety limit. Split the export into smaller folders and try again.");
                        try
                        {
                            using var ms = new MemoryStream((int)entry.Length);
                            using var es = entry.Open();
                            byte[] chunk = new byte[16384];
                            int read;
                            while ((read = es.Read(chunk, 0, chunk.Length)) > 0)
                            {
                                totalSidecarBytes += read;
                                if (totalSidecarBytes > maxTotalSidecarBytes)
                                    throw new ImportProblem("The Google Takeout metadata files exceed the 256 MB memory safety limit. Split the export into smaller folders and try again.");
                                if (ms.Length + read > 2_097_152)
                                    throw new InvalidDataException("JSON sidecar exceeds 2 MiB.");
                                ms.Write(chunk, 0, read);
                            }
                            jsonCache[(zipFile.FullName, entry.FullName)] = ms.ToArray();
                            list.Add(item);
                        }
                        catch (Exception ex) when (ex is InvalidDataException or IOException)
                        {
                            // Keep the failed sidecar in the index (without cached bytes) so Takeout marks it Invalid rather than dropping it.
                            corrupt++;
                            skipped++;
                            unreadableParts.Add(zipFile.Name);
                            list.Add(item);
                        }
                    }
                }
            }
            catch (Exception ex) when (ex is InvalidDataException or IOException or UnauthorizedAccessException)
            {
                corrupt++;
                skipped++;
                unreadableParts.Add(zipFile.Name);
            }
        }

        // Pass 2: match JSON sidecars to photos strictly inside each logical folder (pairing across ZIP parts).
        bool incompleteArchive = missingParts.Length > 0 || corrupt > 0;
        var pool = new ZipArchivePool();
        foreach (var (dirKey, items) in byDir.OrderBy(kv => kv.Key, StringComparer.OrdinalIgnoreCase))
        {
            stop.ThrowIfCancellationRequested();
            if (hiddenDirs.Count > 0 && hiddenDirs.Any(d =>
                dirKey.Equals(d, StringComparison.OrdinalIgnoreCase)
                || dirKey.StartsWith(d + "/", StringComparison.OrdinalIgnoreCase)))
            {
                skipped += items.Count;
                continue;
            }
            var sourceItems = items.Select(it => new TakeoutSourceItem(
                it.FileName,
                it.Length,
                () => jsonCache.TryGetValue((it.ArchivePath, it.EntryName), out var bytes)
                    ? new MemoryStream(bytes, writable: false)
                    : throw new InvalidDataException("Missing cached JSON"))).ToArray();
            var index = new Takeout(sourceItems, stop, incompleteArchive);
            foreach (var it in items)
            {
                stop.ThrowIfCancellationRequested();
                if (!IsPhotoName(it.FileName)) continue;
                var meta = index.Find(it.FileName);
                var zipLoc = new ZipLocation(it.ArchivePath, it.EntryName, it.ArchiveBytes, it.ArchiveModified, it.Crc32) { Pool = pool };
                string relative = it.NormalizedPath.Replace('/', Path.DirectorySeparatorChar);
                photos.Add(new Photo(it.ArchivePath + "::" + it.EntryName, relative, it.Length, it.ModifiedUtc, meta, it.ExifDay, zipLoc));
                if (photos.Count % 100 == 0) progress?.Report(photos.Count);
            }
        }
        photos.Sort((a, b) => StringComparer.OrdinalIgnoreCase.Compare(a.Relative, b.Relative));
        var rawCopy = photos.ToArray();
        var (deduped, dupCount, conflicts, hashFailed) = countOnly ? (photos, 0, Array.Empty<DuplicateConflict>(), 0) : Deduplicate(photos, stop);
        return new Library(root, true, deduped, skipped,
            missingParts.Length > 0 ? missingParts : null,
            corrupt,
            files.Select(f => f.FullName).ToArray(),
            unreadableParts.Count > 0 ? unreadableParts.ToArray() : null,
            loosePhotosIgnored,
            dupCount,
            conflicts.Length > 0 ? conflicts : null,
            rawCopy,
            OtherZipsIgnored: otherZipCount,
            OtherProductsNotRead: otherProducts,
            CopiesNotRead: foldersNotRead + hashFailed)
        {
            ArchivePool = pool
        };
    }

    public static Library Scan(string path, bool takeout, CancellationToken stop = default, IProgress<int>? progress = null)
    {
        if (takeout && File.Exists(path) && path.EndsWith(".zip", StringComparison.OrdinalIgnoreCase))
            return ScanArchives([path], stop, progress, Path.GetDirectoryName(Path.GetFullPath(path)));

        var root = new DirectoryInfo(Path.TrimEndingDirectorySeparator(Path.GetFullPath(path)));
        ValidateLocalPath(root);

        int otherZipCount = 0;
        if (takeout)
        {
            // Look for takeout-*.zip parts first so a stray loose photo in Downloads never hides the Takeout export,
            // and unrelated non-Takeout .zip files in the same folder are never mixed in.
            var takeoutZips = new List<string>();
            int loosePhotoCount = 0, probeNotRead = 0;
            var probe = new Stack<DirectoryInfo>();
            probe.Push(root);
            while (probe.TryPop(out var dir))
            {
                stop.ThrowIfCancellationRequested();
                try
                {
                    if (!Visible(dir)) continue;
                    foreach (var item in dir.EnumerateFileSystemInfos())
                    {
                        stop.ThrowIfCancellationRequested();
                        if (!Visible(item) || Screenshot(item.Name))
                        {
                            // A hidden or cloud-only Takeout part (or a folder named like one) is a part we cannot read.
                            if (!item.Name.StartsWith('.') && (item is DirectoryInfo
                                    ? item.Name.StartsWith("takeout", StringComparison.OrdinalIgnoreCase)
                                    : IsTakeoutZipName(item.Name)))
                                probeNotRead++;
                            continue;
                        }
                        if (item is DirectoryInfo sub) probe.Push(sub);
                        else if (item is FileInfo file)
                        {
                            if (IsTakeoutZipName(file.Name)) takeoutZips.Add(file.FullName);
                            else if (file.Extension.Equals(".zip", StringComparison.OrdinalIgnoreCase)) otherZipCount++;
                            else if (IsPhoto(file) && file.Length > 0) loosePhotoCount++;
                        }
                    }
                }
                catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
                {
                    if (dir == root) throw new ImportProblem("This folder is unavailable. Check access and try again.");
                    // A folder that cannot be opened may hold a Takeout part.
                    probeNotRead++;
                }
            }
            if (takeoutZips.Count > 0)
                return ScanArchivesCore(takeoutZips, stop, progress, root.FullName, loosePhotoCount, MaxTotalSidecarBytes, otherZipCount, probeNotRead);
        }

        // A chosen Takeout folder (or its parent) can hold other Google products next to Google Photos.
        // When a Google Photos folder is there, walk only it and count the other products' photos and JSON files.
        bool photosScope = takeout && FolderHasPhotosFolder(root);
        int otherProducts = 0;
        var pending = new Stack<(DirectoryInfo Dir, bool InScope)>();
        pending.Push((root, !photosScope));
        var photos = new List<Photo>();
        int skipped = 0, notRead = 0;
        while (pending.TryPop(out var next))
        {
            stop.ThrowIfCancellationRequested();
            var (dir, inScope) = next;
            var files = new List<FileInfo>();
            try
            {
                if (!Visible(dir)) { if (inScope) { skipped++; notRead++; } continue; }
                foreach (var item in dir.EnumerateFileSystemInfos())
                {
                    stop.ThrowIfCancellationRequested();
                    if (!Visible(item) || Screenshot(item.Name))
                    {
                        if (inScope)
                        {
                            skipped++;
                            // A hidden, system or cloud-only folder, photo or JSON file in Takeout may be a copy whose labels we cannot see.
                            // Dot names ("._x.jpg" left by a Mac, ".DS_Store") are never Takeout copies.
                            if (!Screenshot(item.Name) && !item.Name.StartsWith('.') && (item is DirectoryInfo || (item is FileInfo f && (IsPhoto(f) || IsJsonName(f.Name))))) notRead++;
                        }
                        continue;
                    }
                    if (item is DirectoryInfo sub)
                    {
                        pending.Push((sub, inScope || IsPhotosScopeFolder(sub)));
                    }
                    else if (item is FileInfo file) files.Add(file);
                }
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                if (dir == root) throw new ImportProblem("This folder is unavailable. Check access and try again.");
                if (inScope) { skipped++; notRead++; }
                continue;
            }
            if (!inScope)
            {
                otherProducts += files.Count(f => IsPhoto(f) || IsJsonName(f.Name));
                continue;
            }

            var index = takeout ? new Takeout(files, stop) : null;
            foreach (var file in files)
            {
                stop.ThrowIfCancellationRequested();
                if (!IsPhoto(file) || file.Length == 0) continue;
                var meta = index?.Find(file.Name) ?? Metadata.Empty(Match.Folder);
                photos.Add(new Photo(file.FullName, Path.GetRelativePath(root.FullName, file.FullName),
                    file.Length, file.LastWriteTimeUtc, meta, countOnly ? null : ExifDate.Read(file.FullName)));
                if (photos.Count % 100 == 0) progress?.Report(photos.Count);
            }
        }

        photos.Sort((a, b) => StringComparer.OrdinalIgnoreCase.Compare(a.Relative, b.Relative));
        if (takeout)
        {
            var rawCopy = photos.ToArray();
            var (deduped, dupCount, conflicts, hashFailed) = countOnly ? (photos, 0, Array.Empty<DuplicateConflict>(), 0) : Deduplicate(photos, stop);
            return new Library(root.FullName, takeout, deduped, skipped,
                DuplicateCount: dupCount,
                DuplicateConflicts: conflicts.Length > 0 ? conflicts : null,
                RawPhotos: rawCopy,
                OtherZipsIgnored: otherZipCount,
                OtherProductsNotRead: otherProducts,
                CopiesNotRead: notRead + hashFailed);
        }
        return new Library(root.FullName, takeout, photos, skipped);
    }

    private static bool IsYearFolder(string relative) =>
        Regex.IsMatch(relative.Replace('\\', '/'), @"(?:^|/)Photos from \d{4}/|(?:^|/)Year/", RegexOptions.IgnoreCase);

    internal static (List<Photo> Deduped, int DuplicateCount, DuplicateConflict[] Conflicts, int HashFailed) Deduplicate(
        IReadOnlyList<Photo> photos, CancellationToken stop)
    {
        var result = new List<Photo>(photos.Count);
        var conflicts = new List<DuplicateConflict>();
        int duplicateCount = 0, hashFailed = 0;

        // Only hash files that share the exact byte length with at least one other photo.
        foreach (var sizeBucket in photos.GroupBy(p => p.Bytes))
        {
            stop.ThrowIfCancellationRequested();
            var list = sizeBucket.ToList();
            if (list.Count == 1)
            {
                result.Add(list[0]);
                continue;
            }
            var bySha = new Dictionary<string, List<Photo>>(StringComparer.Ordinal);
            foreach (var p in list)
            {
                stop.ThrowIfCancellationRequested();
                string sha;
                try { sha = p.ComputeSha256(); }
                catch (Exception ex) when (ex is ImportProblem or UnreadablePhotoException or InvalidDataException or IOException or UnauthorizedAccessException)
                {
                    // Unreadable copy stays untouched rather than merging blindly. It may be a copy of another photo here
                    // whose labels we then cannot see, so the export counts as incomplete and nothing is sent.
                    result.Add(p);
                    hashFailed++;
                    continue;
                }
                if (!bySha.TryGetValue(sha, out var group)) bySha[sha] = group = [];
                group.Add(p with { Sha256 = sha });
            }
            foreach (var (sha, group) in bySha)
            {
                if (group.Count == 1)
                {
                    result.Add(group[0]);
                    continue;
                }
                duplicateCount += group.Count - 1;
                // Prefer year-folder copy as canonical, then matched sidecar, then deterministic path order.
                var ordered = group
                    .OrderByDescending(p => IsYearFolder(p.Relative))
                    .ThenByDescending(p => p.Data.Status == Match.Matched)
                    .ThenBy(p => p.Relative, StringComparer.OrdinalIgnoreCase)
                    .ToList();
                var primary = ordered[0];
                var mergedPeople = ordered
                    .SelectMany(p => p.Data.People)
                    .Distinct(StringComparer.OrdinalIgnoreCase)
                    .Order(StringComparer.OrdinalIgnoreCase)
                    .ToArray();
                bool? trashed = ordered.Any(p => p.Data.Trashed == true) ? true
                    : ordered.Any(p => p.Data.Trashed == false) ? false : null;
                bool? archived = ordered.Any(p => p.Data.Archived == true) ? true
                    : ordered.Any(p => p.Data.Archived == false) ? false : null;
                bool? favorited = ordered.Any(p => p.Data.Favorited == true) ? true
                    : ordered.Any(p => p.Data.Favorited == false) ? false : null;
                var takenAt = ordered.Select(p => p.Data.TakenAt).FirstOrDefault(t => t != null);
                var location = ordered.Select(p => p.Data.Location).FirstOrDefault(l => !string.IsNullOrWhiteSpace(l));
                var exifDay = ordered.Select(p => p.ExifDay).FirstOrDefault(d => d != null);
                // A copy whose sidecar exists but could not be paired or read may carry other labels: the merged photo is
                // then not Matched, so it is never chosen automatically (a copy with no sidecar at all adds no labels).
                var status = ordered.Any(p => p.Data.Status is Match.Ambiguous or Match.Invalid) ? Match.Ambiguous
                    : ordered.Any(p => p.Data.Status == Match.Matched) ? Match.Matched : primary.Data.Status;

                // Record local metadata conflicts so the user can inspect them on this PC.
                var reasons = new List<string>();
                if (ordered.Any(p => p.Data.Trashed == true) && ordered.Any(p => p.Data.Trashed != true))
                    reasons.Add("trashed");
                var distinctPeopleSets = ordered
                    .Select(p => string.Join("|", p.Data.People.Distinct(StringComparer.OrdinalIgnoreCase).Order(StringComparer.OrdinalIgnoreCase)))
                    .Distinct(StringComparer.OrdinalIgnoreCase)
                    .Count();
                if (distinctPeopleSets > 1)
                    reasons.Add("people");
                var distinctDays = ordered
                    .Where(p => p.Data.TakenAt != null)
                    .Select(p => DateOnly.FromDateTime(p.Data.TakenAt!.Value.UtcDateTime))
                    .Distinct()
                    .Count();
                if (distinctDays > 1)
                    reasons.Add("date");
                if (ordered.Any(p => p.Data.Status is Match.Ambiguous or Match.Invalid))
                    reasons.Add("labels unreadable on a copy");
                if (reasons.Count > 0)
                {
                    conflicts.Add(new DuplicateConflict(
                        primary.Relative,
                        ordered.Select(p => p.Relative).ToArray(),
                        string.Join(", ", reasons)));
                }

                var mergedMeta = new Metadata(status, mergedPeople, takenAt, location, trashed, archived, favorited);
                var otherPaths = ordered.Skip(1).Select(p => p.Relative).ToArray();
                result.Add(primary with
                {
                    Data = mergedMeta,
                    ExifDay = exifDay,
                    Sha256 = sha,
                    DuplicateRelatives = otherPaths
                });
            }
        }
        result.Sort((a, b) => StringComparer.OrdinalIgnoreCase.Compare(a.Relative, b.Relative));
        return (result, duplicateCount, conflicts.ToArray(), hashFailed);
    }

    public string Counts()
    {
        var output = new StringBuilder().AppendLine($"Photos found   {Photos.Count}").AppendLine($"Files or folders skipped   {Skipped}");
        if (IsTakeout)
        {
            foreach (var status in new[] { Match.Matched, Match.Missing, Match.Ambiguous, Match.Invalid })
                output.AppendLine($"{status} sidecars   {Photos.Count(p => p.Data.Status == status)}");
            output.AppendLine($"Photos with labels   {Photos.Count(p => p.Data.People.Length > 0)}");
            output.AppendLine($"Photos with sidecar dates   {Photos.Count(p => p.Data.TakenAt != null)}");
            output.AppendLine($"Photos with sidecar locations   {Photos.Count(p => p.Data.Location != null)}");
            int trashed = Photos.Count(p => p.Data.Trashed == true);
            int archived = Photos.Count(p => p.Data.Archived == true);
            int favorited = Photos.Count(p => p.Data.Favorited == true);
            if (trashed > 0) output.AppendLine($"In trash (not sent)   {trashed}");
            if (archived > 0) output.AppendLine($"Archived (skipped by default)   {archived}");
            if (favorited > 0) output.AppendLine($"Favourites   {favorited}");
            if (MissingParts is { Length: > 0 })
                output.AppendLine($"Missing archive parts   {string.Join(", ", MissingParts)}");
            if (CorruptEntries > 0)
            {
                string partsNote = UnreadableParts is { Length: > 0 } ? $" ({string.Join(", ", UnreadableParts)})" : "";
                output.AppendLine($"Unreadable archive entries   {CorruptEntries}{partsNote}");
            }
            if (LoosePhotosIgnored > 0)
                output.AppendLine($"Loose photos in folder (not part of Takeout ZIPs; import separately if needed)   {LoosePhotosIgnored}");
            if (OtherZipsIgnored > 0)
                output.AppendLine($"Other .zip files were not opened   {OtherZipsIgnored}");
            if (CopiesNotRead > 0)
                output.AppendLine($"Folders or files that could not be read (nothing is sent until they are)   {CopiesNotRead}");
            if (OtherProductsNotRead > 0)
                output.AppendLine($"Other Google products not read (photos and JSON files outside Google Photos)   {OtherProductsNotRead}");
            if (DuplicateCount > 0)
                output.AppendLine($"Exact duplicates merged   {DuplicateCount}");
            if (DuplicateConflicts is { Length: > 0 })
                output.AppendLine($"Duplicate metadata conflicts (strictest rule kept)   {DuplicateConflicts.Length}");
        }
        return output.ToString();
    }

    // Before a send: scan a Takeout export again and stop if a part or a copy went missing or unreadable since the
    // scan, because that copy may carry a Keep out label (G4). An unreadable part is left to the upload, which retries
    // a part held by another program (FileInUse).
    internal void CheckNothingLost(CancellationToken stop)
    {
        if (!IsTakeout) return;
        Library freshLib;
        countOnly = true;
        try
        {
            freshLib = ArchivePaths is { Length: > 0 }
                ? ScanArchives(ArchivePaths, stop, logicalRoot: Root)
                : Scan(Root, IsTakeout, stop);
        }
        finally { countOnly = false; }
        try
        {
            if ((freshLib.MissingParts is { Length: > 0 }) || freshLib.CopiesNotRead > 0)
                throw new ImportProblem("Part of this Google Takeout export cannot be read now. Restore the missing parts or access, then scan again. Nothing was sent.");
        }
        finally
        {
            freshLib.ReleaseArchives();
        }
    }

    internal void Recheck(IReadOnlyCollection<Choice> chosen, CancellationToken stop)
    {
        var freshLib = ArchivePaths is { Length: > 0 }
            ? ScanArchives(ArchivePaths, stop, logicalRoot: Root)
            : Scan(Root, IsTakeout, stop);
        try
        {
            var fresh = freshLib.Photos.ToDictionary(p => p.Relative, StringComparer.OrdinalIgnoreCase);
            foreach (var choice in chosen)
                if (!fresh.TryGetValue(choice.Photo.Relative, out var current) || !choice.Photo.Same(current)) throw Changed();
        }
        finally
        {
            freshLib.ReleaseArchives();
        }
    }
}
