using System.Globalization;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

namespace OurDays.Import;

public sealed class ImportProblem(string message) : Exception(message);
public sealed class UnreadablePhotoException(string message, Exception? inner = null) : Exception(message, inner);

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
    string[]? DuplicateRelatives = null,
    double? Seconds = null)            // the length of a video, when the file says it
{
    public string Extension => Path.GetExtension(Archive?.EntryName ?? PathName).ToLowerInvariant();
    public string Format => Extension switch { ".jpg" or ".jpeg" => "JPEG", _ => Extension[1..].ToUpperInvariant() };
    public string Revision => Modified.ToString("yyyy-MM-dd'T'HH:mm:ss.ffffff'Z'", CultureInfo.InvariantCulture);

    public string ComputeSha256(CancellationToken stop = default)
    {
        if (!string.IsNullOrEmpty(Sha256)) return Sha256;
        if (Archive is { Pool: { } pool } zip && Library.IsMovie(zip.EntryName)) return pool.Sha256(zip, Bytes, stop);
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

    // The videos of a folder or export are a library of their own, in the place of its photos (Scan with videos: true).
    // Labels, dates, copies and exclusions then follow the same rules.
    public bool VideosOnly { get; init; }
    // Moving parts of Live Photos lie beside their picture under the same name. They are never sent.
    public int LivePhotoParts { get; init; }
    // Seen beside the photos in a scan for photos: a folder can hold videos only.
    public int VideoFiles { get; init; }
    // In a scan for videos: files without any bytes. They cannot be sent, and the summary says so.
    public int EmptyVideos { get; init; }
    // Subfolders or wanted files that could not be opened during scan (locked or access denied).
    public int UnreadableFolders { get; init; }
    public int UnreadableFiles { get; init; }
    public bool HasUnreadableParts => IncompleteTakeout || UnreadableFolders > 0 || UnreadableFiles > 0;
    // Videos that the album does not take, so that the summary can say it. A scan for photos does not know the album yet, so
    // there it holds every old format.
    public IReadOnlyList<OtherVideo> OtherVideos { get; init; } = [];
    private string[] OldFormats { get; init; } = [];
    private Dictionary<string, string>? Hashes { get; init; }

    internal const long MaxArchivePhotoBytes = 100 * 1024 * 1024;

    // Set only by CheckNothingLost on its own thread: the scan before a send counts what could not be read, without
    // reading dates or hashing copies again, so a copy briefly held by another program never stops the whole send.
    [ThreadStatic] private static bool countOnly;
    public const long MaxTotalSidecarBytes = 256L * 1024 * 1024;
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

    internal static bool IsVideoName(string name) => Path.GetExtension(name).ToLowerInvariant() is ".mov" or ".mp4" or ".m4v";
    internal static bool IsMovie(string name) => IsVideoName(name) || OtherVideo.Old(name);
    private static Func<string, bool> Wants(bool videos, HashSet<string> old) =>
        !videos ? IsPhotoName : name => IsVideoName(name) || old.Contains(Path.GetExtension(name));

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
        DateOnly? ExifDay,
        double? Seconds = null);

    public static Library ScanArchives(
        IEnumerable<string> zipPaths,
        CancellationToken stop = default,
        IProgress<int>? progress = null,
        string? logicalRoot = null,
        long maxTotalSidecarBytes = MaxTotalSidecarBytes,
        bool videos = false,
        string[]? formats = null) =>
        ScanArchivesCore(zipPaths, stop, progress, logicalRoot, loosePhotosIgnored: 0, maxTotalSidecarBytes: maxTotalSidecarBytes, videos: videos, formats: formats);

    internal static Library ScanArchivesCore(
        IEnumerable<string> zipPaths,
        CancellationToken stop,
        IProgress<int>? progress,
        string? logicalRoot,
        int loosePhotosIgnored,
        long maxTotalSidecarBytes,
        int otherZipCount = 0,
        int foldersNotRead = 0,
        bool videos = false,
        Dictionary<string, string>? hashes = null,
        string[]? formats = null)
    {
        var wanted = Wants(videos, OtherVideo.Taken(formats));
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
        var live = new LivePhotos();
        var unreadableParts = new SortedSet<string>(StringComparer.OrdinalIgnoreCase);
        int skipped = 0, corrupt = 0, filesNotRead = 0, otherProducts = 0, videoFiles = 0, emptyVideos = 0;
        var others = new List<OtherVideo>();
        var othersByDir = new Dictionary<string, List<(string Name, long Bytes)>>(StringComparer.OrdinalIgnoreCase);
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
                        if (wanted(normalized) || IsJsonName(normalized)) otherProducts++;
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

                    bool isPhoto = wanted(name);
                    bool isJson = IsJsonName(name);
                    if (!isPhoto && !isJson && !(videos && IsPhotoName(name)))
                    {
                        if (IsMovie(name)) videoFiles++;
                        if (OtherVideo.Is(name) && entry.Length > 0)
                        {
                            if (!othersByDir.TryGetValue(dir, out var there)) othersByDir[dir] = there = [];
                            there.Add((name, entry.Length));
                        }
                        continue;
                    }

                    if (isPhoto)
                    {
                        if (videos && entry.Length <= 0) emptyVideos++;
                        if (entry.Length <= 0 || (!videos && entry.Length > MaxArchivePhotoBytes)) { skipped++; continue; }
                        if (!seenPhotoPaths.Add(normalized)) { skipped++; continue; }
                        var movie = videos ? Movie.Read(entry.Open, name, () => filesNotRead++) : null;
                        DateOnly? exif = videos ? movie?.Day : null;
                        if (!videos && !countOnly)
                        {
                            try
                            {
                                using var es = entry.Open();
                                exif = ExifDate.Read(es, entry.Open);
                            }
                            catch (Exception ex) when (ex is InvalidDataException or IOException)
                            {
                                filesNotRead++;
                            }
                        }
                        var mod = entry.LastWriteTime.UtcDateTime;
                        var item = new ZipEntryRef(zipFile.FullName, archiveBytes, archiveMod,
                            entry.FullName, normalized, dir, name, entry.Length, mod, entry.Crc32, exif, movie?.Seconds);
                        if (!byDir.TryGetValue(dir, out var list)) byDir[dir] = list = [];
                        list.Add(item);
                    }
                    else
                    {
                        var item = new ZipEntryRef(zipFile.FullName, archiveBytes, archiveMod,
                            entry.FullName, normalized, dir, name, entry.Length, entry.LastWriteTime.UtcDateTime, entry.Crc32, null);
                        if (!byDir.TryGetValue(dir, out var list)) byDir[dir] = list = [];
                        // A photo beside the videos counts only by its name.
                        if (!isJson || entry.Length <= 0 || entry.Length > 2_097_152)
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
        bool HiddenDir(string dirKey) => hiddenDirs.Any(d =>
            dirKey.Equals(d, StringComparison.OrdinalIgnoreCase)
            || dirKey.StartsWith(d + "/", StringComparison.OrdinalIgnoreCase));
        foreach (var (dirKey, names) in othersByDir)
            if (!byDir.ContainsKey(dirKey) && !HiddenDir(dirKey))
                others.AddRange(names.Select(f => new OtherVideo(f.Name, f.Bytes, Metadata.Empty(Match.Missing))));
        foreach (var (dirKey, items) in byDir.OrderBy(kv => kv.Key, StringComparer.OrdinalIgnoreCase))
        {
            stop.ThrowIfCancellationRequested();
            if (HiddenDir(dirKey))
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
            var index = new Takeout(sourceItems, stop, incompleteArchive, videos ? wanted : null);
            if (othersByDir.TryGetValue(dirKey, out var beside))
                others.AddRange(beside.Select(f => new OtherVideo(f.Name, f.Bytes, index.Find(f.Name))));
            live.Folder(videos ? items.Select(it => it.FileName) : []);
            foreach (var it in items)
            {
                stop.ThrowIfCancellationRequested();
                if (!wanted(it.FileName) || (IsVideoName(it.FileName) && live.Holds(it.FileName, it.Length, it.Seconds))) continue;
                var meta = index.Find(it.FileName);
                var zipLoc = new ZipLocation(it.ArchivePath, it.EntryName, it.ArchiveBytes, it.ArchiveModified, it.Crc32) { Pool = pool };
                string relative = it.NormalizedPath.Replace('/', Path.DirectorySeparatorChar);
                photos.Add(new Photo(it.ArchivePath + "::" + it.EntryName, relative, it.Length, it.ModifiedUtc, meta, it.ExifDay, zipLoc, Seconds: it.Seconds));
                if (photos.Count % 100 == 0) progress?.Report(photos.Count);
            }
        }
        live.Drop(photos);
        photos.Sort((a, b) => StringComparer.OrdinalIgnoreCase.Compare(a.Relative, b.Relative));
        var rawCopy = photos.ToArray();
        hashes ??= [];
        var (deduped, dupCount, conflicts, hashFailed) = countOnly ? (photos, 0, Array.Empty<DuplicateConflict>(), 0) : Deduplicate(photos, stop, hashes);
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
            ArchivePool = pool,
            VideosOnly = videos,
            LivePhotoParts = live.Count,
            VideoFiles = videoFiles,
            EmptyVideos = emptyVideos,
            UnreadableFiles = filesNotRead,
            OtherVideos = others,
            OldFormats = formats ?? [],
            Hashes = hashes
        };
    }

    public static Library Scan(string path, bool takeout, CancellationToken stop = default, IProgress<int>? progress = null, bool videos = false,
        string[]? formats = null) => ScanCore(path, takeout, stop, progress, videos, [], formats);

    // Formats: those of the album, for a scan for videos. The others are only counted.
    private static Library ScanCore(string path, bool takeout, CancellationToken stop, IProgress<int>? progress, bool videos, Dictionary<string, string> hashes,
        string[]? formats)
    {
        var wanted = Wants(videos, OtherVideo.Taken(formats));
        if (takeout && File.Exists(path) && path.EndsWith(".zip", StringComparison.OrdinalIgnoreCase))
            return ScanArchives([path], stop, progress, Path.GetDirectoryName(Path.GetFullPath(path)), videos: videos, formats: formats);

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
                            else if (wanted(file.Name) && file.Length > 0) loosePhotoCount++;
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
                return ScanArchivesCore(takeoutZips, stop, progress, root.FullName, loosePhotoCount, MaxTotalSidecarBytes, otherZipCount, probeNotRead, videos, hashes, formats);
        }

        // A chosen Takeout folder (or its parent) can hold other Google products next to Google Photos.
        // When a Google Photos folder is there, walk only it and count the other products' photos and JSON files.
        bool photosScope = takeout && FolderHasPhotosFolder(root);
        int otherProducts = 0;
        var pending = new Stack<(DirectoryInfo Dir, bool InScope)>();
        pending.Push((root, !photosScope));
        var photos = new List<Photo>();
        var live = new LivePhotos();
        int skipped = 0, notRead = 0, foldersNotRead = 0, filesNotRead = 0, videoFiles = 0, emptyVideos = 0;
        var others = new List<OtherVideo>();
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
                            if (!Screenshot(item.Name) && !item.Name.StartsWith('.') && (item is DirectoryInfo || (item is FileInfo f && (wanted(f.Name) || IsJsonName(f.Name))))) notRead++;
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
                if (inScope) { skipped++; notRead++; foldersNotRead++; }
                continue;
            }
            if (!inScope)
            {
                otherProducts += files.Count(f => wanted(f.Name) || IsJsonName(f.Name));
                continue;
            }

            var index = takeout ? new Takeout(files, stop, videos ? wanted : null) : null;
            live.Folder(videos ? files.Select(f => f.Name) : []);
            foreach (var file in files)
            {
                stop.ThrowIfCancellationRequested();
                long fileLength;
                DateTime fileModified;
                try
                {
                    fileLength = file.Length;
                    fileModified = file.LastWriteTimeUtc;
                }
                catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
                {
                    if (wanted(file.Name)) filesNotRead++;
                    continue;
                }
                if (!videos && IsMovie(file.Name) && fileLength > 0) videoFiles++;
                if (videos && wanted(file.Name) && fileLength == 0) emptyVideos++;
                if (OtherVideo.Is(file.Name) && !wanted(file.Name) && fileLength > 0) others.Add(new(file.Name, fileLength, index?.Find(file.Name) ?? Metadata.Empty(Match.Folder)));
                if (!wanted(file.Name) || fileLength == 0) continue;
                var movie = videos ? Movie.Read(file.OpenRead, file.Name, () => filesNotRead++) : null;
                DateOnly? exif = null;
                if (!videos && !countOnly)
                {
                    try
                    {
                        using var s = file.OpenRead();
                        exif = ExifDate.Read(s);
                    }
                    catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
                    {
                        filesNotRead++;
                    }
                }
                if (movie != null && IsVideoName(file.Name) && live.Holds(file.Name, fileLength, movie.Seconds)) continue;
                var meta = index?.Find(file.Name) ?? Metadata.Empty(Match.Folder);
                photos.Add(new Photo(file.FullName, Path.GetRelativePath(root.FullName, file.FullName),
                    fileLength, fileModified, meta, videos ? movie?.Day : exif,
                    Seconds: movie?.Seconds));
                if (photos.Count % 100 == 0) progress?.Report(photos.Count);
            }
        }

        live.Drop(photos);
        photos.Sort((a, b) => StringComparer.OrdinalIgnoreCase.Compare(a.Relative, b.Relative));
        if (takeout)
        {
            var rawCopy = photos.ToArray();
            var (deduped, dupCount, conflicts, hashFailed) = countOnly ? (photos, 0, Array.Empty<DuplicateConflict>(), 0) : Deduplicate(photos, stop, hashes);
            return new Library(root.FullName, takeout, deduped, skipped,
                DuplicateCount: dupCount,
                DuplicateConflicts: conflicts.Length > 0 ? conflicts : null,
                RawPhotos: rawCopy,
                OtherZipsIgnored: otherZipCount,
                OtherProductsNotRead: otherProducts,
                CopiesNotRead: notRead + hashFailed) { VideosOnly = videos, LivePhotoParts = live.Count, VideoFiles = videoFiles, EmptyVideos = emptyVideos, OtherVideos = others, OldFormats = formats ?? [], Hashes = hashes, UnreadableFolders = foldersNotRead, UnreadableFiles = filesNotRead };
        }
        return new Library(root.FullName, takeout, photos, skipped) { VideosOnly = videos, LivePhotoParts = live.Count, VideoFiles = videoFiles, EmptyVideos = emptyVideos, OtherVideos = others, OldFormats = formats ?? [], Hashes = hashes, UnreadableFolders = foldersNotRead, UnreadableFiles = filesNotRead };
    }

    private static bool IsYearFolder(string relative) =>
        Regex.IsMatch(relative.Replace('\\', '/'), @"(?:^|/)Photos from \d{4}/|(?:^|/)Year/", RegexOptions.IgnoreCase);

    internal static (List<Photo> Deduped, int DuplicateCount, DuplicateConflict[] Conflicts, int HashFailed) Deduplicate(
        IReadOnlyList<Photo> photos, CancellationToken stop, Dictionary<string, string>? hashes = null)
    {
        var result = new List<Photo>(photos.Count);
        var conflicts = new List<DuplicateConflict>();
        int duplicateCount = 0, hashFailed = 0;

        // Only hash files that share the exact byte length with at least one other photo. For a video in a ZIP part its
        // checksum has to match too, and a video read once is not read again for the check before a send.
        foreach (var sizeBucket in photos.GroupBy(p => (p.Bytes, IsMovie(p.Extension) ? p.Archive?.Crc32 : null)))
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
                string? key = IsMovie(p.Extension) ? string.Join('|', p.PathName, p.Bytes, p.Modified.Ticks, p.Archive?.Crc32, p.Archive?.ArchiveModified.Ticks) : null;
                try
                {
                    if (key == null || hashes == null || !hashes.TryGetValue(key, out sha!)) sha = p.ComputeSha256(stop);
                    if (key != null && hashes != null) hashes[key] = sha;
                }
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
                var takenCopies = ordered.Where(p => p.Data.TakenAt != null).ToArray();
                var takenAt = takenCopies.FirstOrDefault()?.Data.TakenAt;
                bool guessedDate = takenCopies.Length > 0 && takenCopies.All(p => p.Data.GuessedDate);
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

                var mergedMeta = new Metadata(status, mergedPeople, takenAt, location, trashed, archived, favorited, guessedDate);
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

    public string Counts(bool ukrainian = false)
    {
        string kind = ukrainian ? VideosOnly ? "Відео" : "Фото" : VideosOnly ? "Videos" : "Photos";
        var output = new StringBuilder();
        void Line(string english, string translated, object value) => output.AppendLine($"{(ukrainian ? translated : english)}   {value}");
        Line($"{kind} found", VideosOnly ? "Знайдено відео" : "Знайдено фото", Photos.Count);
        Line("Files or folders skipped", "Пропущено файлів або папок", Skipped);
        if (VideoFiles > 0) Line("Video files (you can choose them after connecting)", "Відеофайли (їх можна вибрати після під’єднання)", VideoFiles);
        if (OtherFormats.Of(OtherVideos, data => data.Trashed == true) is { Count: > 0 } other)
            Line($"Videos in a format that {(VideosOnly ? "the album does not take yet" : "not every album takes")}",
                VideosOnly ? "Відео у форматі, якого альбом ще не приймає" : "Відео у форматі, який приймає не кожен альбом",
                $"{other.Count} ({other.Names})");
        if (LivePhotoParts > 0) Line("Moving parts of Live Photos (not sent)", "Рухомі частини Live Photos (не надсилаються)", LivePhotoParts);
        if (IsTakeout)
        {
            foreach (var (status, translated) in new[]
            {
                (Match.Matched, "Файли даних Google, які підійшли"), (Match.Missing, "Без файлу даних Google"),
                (Match.Ambiguous, "Неоднозначні файли даних Google"), (Match.Invalid, "Нечитабельні файли даних Google")
            })
                Line($"{status} sidecars", translated, Photos.Count(p => p.Data.Status == status));
            Line($"{kind} with labels", $"{kind} з підписами", Photos.Count(p => p.Data.People.Length > 0));
            Line($"{kind} with sidecar dates", $"{kind} з датою від Google", Photos.Count(p => p.Data.TakenAt != null));
            Line($"{kind} with sidecar locations", $"{kind} з місцем від Google", Photos.Count(p => p.Data.Location != null));
            int trashed = Photos.Count(p => p.Data.Trashed == true);
            int archived = Photos.Count(p => p.Data.Archived == true);
            int favorited = Photos.Count(p => p.Data.Favorited == true);
            if (trashed > 0) Line("In trash (not sent)", "У кошику (не надсилаються)", trashed);
            if (archived > 0) Line("Archived (skipped by default)", "В архіві Google Photos (зазвичай пропускаються)", archived);
            if (favorited > 0) Line("Favourites", "Улюблені", favorited);
            if (MissingParts is { Length: > 0 }) Line("Missing archive parts", "Бракує частин архіву", string.Join(", ", MissingParts));
            if (CorruptEntries > 0)
            {
                string partsNote = UnreadableParts is { Length: > 0 } ? $" ({string.Join(", ", UnreadableParts)})" : "";
                Line("Unreadable archive entries", "Нечитабельні файли в архіві", $"{CorruptEntries}{partsNote}");
            }
            if (LoosePhotosIgnored > 0)
                Line("Loose photos in folder (not part of Takeout ZIPs; import separately if needed)",
                    "Окремі фото в папці (не з архівів Takeout; за потреби імпортуйте їх окремо)", LoosePhotosIgnored);
            if (OtherZipsIgnored > 0) Line("Other .zip files were not opened", "Інші файли .zip, яких програма не відкривала", OtherZipsIgnored);
            if (CopiesNotRead > 0)
                Line("Folders or files that could not be read (nothing is sent until they are)",
                    "Папки або файли, які не вдалося прочитати (доки їх не прочитано, нічого не надсилається)", CopiesNotRead);
            if (OtherProductsNotRead > 0)
                Line("Other Google products not read (photos and JSON files outside Google Photos)",
                    "Дані інших продуктів Google, яких програма не читала (фото й файли JSON поза Google Photos)", OtherProductsNotRead);
            if (DuplicateCount > 0) Line("Exact duplicates merged", "Об’єднано точних дублікатів", DuplicateCount);
            if (DuplicateConflicts is { Length: > 0 })
                Line("Duplicate metadata conflicts (strictest rule kept)", "Дублікати з різними даними (діє найсуворіше правило)", DuplicateConflicts.Length);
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
            freshLib = Again(stop);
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

    private Library Again(CancellationToken stop) => ArchivePaths is { Length: > 0 }
        ? ScanArchivesCore(ArchivePaths, stop, null, Root, loosePhotosIgnored: 0, MaxTotalSidecarBytes, videos: VideosOnly, hashes: Hashes, formats: OldFormats)
        : ScanCore(Root, IsTakeout, stop, null, VideosOnly, Hashes ?? [], OldFormats);

    internal void Recheck(IReadOnlyCollection<Choice> chosen, CancellationToken stop)
    {
        if (ChangedFiles(chosen, stop).Count != 0) throw Changed();
    }

    internal List<SkippedFile> ChangedFiles(IReadOnlyCollection<Choice> chosen, CancellationToken stop)
    {
        var freshLib = Again(stop);
        try
        {
            if (freshLib.IncompleteTakeout)
                throw new ImportProblem("Part of this Google Takeout export could not be read. Restore it and scan again. Nothing was sent.");
            var skipped = new List<SkippedFile>();
            var fresh = freshLib.Photos.ToDictionary(p => p.Relative, StringComparer.OrdinalIgnoreCase);
            foreach (var choice in chosen)
            {
                stop.ThrowIfCancellationRequested();
                var photo = choice.Photo;
                if (!fresh.TryGetValue(photo.Relative, out var current))
                    skipped.Add(new(photo.Relative, SkipReason.Missing));
                else if (!photo.Same(current))
                    skipped.Add(new(photo.Relative, SkipReason.Changed));
            }
            return skipped;
        }
        finally
        {
            freshLib.ReleaseArchives();
        }
    }
}
