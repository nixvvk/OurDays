using System.Globalization;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

namespace OurDays.Import;

public sealed class ImportProblem(string message) : Exception(message);

public sealed record ZipLocation(
    string ArchivePath,
    string EntryName,
    long ArchiveBytes,
    DateTime ArchiveModified,
    uint Crc32);

public sealed record Photo(
    string PathName,
    string Relative,
    long Bytes,
    DateTime Modified,
    Metadata Data,
    DateOnly? ExifDay = null,
    ZipLocation? Archive = null)
{
    public string Extension => Path.GetExtension(Archive?.EntryName ?? PathName).ToLowerInvariant();
    public string Format => Extension switch { ".jpg" or ".jpeg" => "JPEG", _ => Extension[1..].ToUpperInvariant() };
    public string Revision => Modified.ToString("yyyy-MM-dd'T'HH:mm:ss.ffffff'Z'", CultureInfo.InvariantCulture);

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
        var archiveFile = new FileInfo(zip.ArchivePath);
        if (!Library.SafePath(archiveFile.Directory!) || !archiveFile.Exists || !Library.Visible(archiveFile)
            || archiveFile.Length != zip.ArchiveBytes || archiveFile.LastWriteTimeUtc != zip.ArchiveModified)
            throw Library.Changed();
        if (Bytes <= 0 || Bytes > Library.MaxArchivePhotoBytes)
            throw new ImportProblem("The archived photo exceeds the safety size limit.");
        string tempPath = Path.Combine(Path.GetTempPath(), $"ourdays-zip-{Guid.NewGuid():N}{Extension}");
        FileStream? temp = null;
        try
        {
            using var archiveStream = archiveFile.OpenRead();
            if (archiveStream.Length != zip.ArchiveBytes
                || File.GetLastWriteTimeUtc(archiveStream.SafeFileHandle) != zip.ArchiveModified)
                throw Library.Changed();
            using var archive = new ZipArchive(archiveStream, ZipArchiveMode.Read, leaveOpen: false);
            var entry = archive.GetEntry(zip.EntryName);
            if (entry == null || entry.Length != Bytes || entry.Crc32 != zip.Crc32)
                throw Library.Changed();
            // DeleteOnClose ensures zero extracted files remain on disk after preview, upload, or cancellation.
            temp = new FileStream(tempPath, FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None,
                65536, FileOptions.DeleteOnClose);
            using (var entryStream = entry.Open())
            {
                byte[] buffer = new byte[65536];
                long copied = 0;
                int read;
                while ((read = entryStream.Read(buffer, 0, buffer.Length)) > 0)
                {
                    copied += read;
                    if (copied > Bytes) throw Library.Changed();
                    temp.Write(buffer, 0, read);
                }
                if (copied != Bytes) throw Library.Changed();
            }
            temp.Position = 0;
            return temp;
        }
        catch (Exception ex)
        {
            temp?.Dispose();
            try { if (File.Exists(tempPath)) File.Delete(tempPath); } catch { }
            if (ex is ImportProblem) throw;
            throw new ImportProblem("Could not read this photo from the archive. Check the ZIP file and try again.");
        }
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
    string[]? ArchivePaths = null)
{
    internal const long MaxArchivePhotoBytes = 100 * 1024 * 1024;
    private const int MaxExifReadBytes = 65536;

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
        string clean = fullName.Replace('\\', '/').TrimStart('/');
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
        string? logicalRoot = null)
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
        int skipped = 0, corrupt = 0;

        // Pass 1: read archive directory listings and group every photo + JSON sidecar by logical directory across all parts.
        var byDir = new Dictionary<string, List<ZipEntryRef>>(StringComparer.OrdinalIgnoreCase);
        var seenPhotoPaths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var jsonCache = new Dictionary<(string archive, string entry), byte[]>();
        foreach (var zipFile in files)
        {
            stop.ThrowIfCancellationRequested();
            try
            {
                long archiveBytes = zipFile.Length;
                DateTime archiveMod = zipFile.LastWriteTimeUtc;
                using var stream = zipFile.OpenRead();
                using var archive = new ZipArchive(stream, ZipArchiveMode.Read, leaveOpen: false);
                foreach (var entry in archive.Entries)
                {
                    stop.ThrowIfCancellationRequested();
                    string? normalized = NormalizeZipEntryPath(entry.FullName);
                    if (normalized == null) { continue; }
                    int slash = normalized.LastIndexOf('/');
                    string dir = slash >= 0 ? normalized[..slash] : "";
                    string name = slash >= 0 ? normalized[(slash + 1)..] : normalized;
                    if (Screenshot(name)) { skipped++; continue; }

                    bool isPhoto = IsPhotoName(name);
                    bool isJson = Path.GetExtension(name).Equals(".json", StringComparison.OrdinalIgnoreCase);
                    if (!isPhoto && !isJson) continue;

                    if (isPhoto)
                    {
                        if (entry.Length <= 0 || entry.Length > MaxArchivePhotoBytes) { skipped++; continue; }
                        if (!seenPhotoPaths.Add(normalized)) { skipped++; continue; }
                        var exif = ReadZipExifDate(entry);
                        var mod = entry.LastWriteTime.UtcDateTime;
                        var item = new ZipEntryRef(zipFile.FullName, archiveBytes, archiveMod,
                            entry.FullName, normalized, dir, name, entry.Length, mod, entry.Crc32, exif);
                        if (!byDir.TryGetValue(dir, out var list)) byDir[dir] = list = [];
                        list.Add(item);
                    }
                    else if (isJson)
                    {
                        if (entry.Length <= 0 || entry.Length > 2_097_152)
                        {
                            // Keep oversized/empty JSON in the index as invalid so its paired photo sees Match.Invalid.
                            var badItem = new ZipEntryRef(zipFile.FullName, archiveBytes, archiveMod,
                                entry.FullName, normalized, dir, name, entry.Length, entry.LastWriteTime.UtcDateTime, entry.Crc32, null);
                            if (!byDir.TryGetValue(dir, out var list)) byDir[dir] = list = [];
                            list.Add(badItem);
                            continue;
                        }
                        try
                        {
                            using var ms = new MemoryStream((int)entry.Length);
                            using var es = entry.Open();
                            es.CopyTo(ms);
                            jsonCache[(zipFile.FullName, entry.FullName)] = ms.ToArray();
                            var item = new ZipEntryRef(zipFile.FullName, archiveBytes, archiveMod,
                                entry.FullName, normalized, dir, name, entry.Length, entry.LastWriteTime.UtcDateTime, entry.Crc32, null);
                            if (!byDir.TryGetValue(dir, out var list)) byDir[dir] = list = [];
                            list.Add(item);
                        }
                        catch (Exception ex) when (ex is InvalidDataException or IOException)
                        {
                            corrupt++;
                            skipped++;
                        }
                    }
                }
            }
            catch (Exception ex) when (ex is InvalidDataException or IOException or UnauthorizedAccessException)
            {
                corrupt++;
                skipped++;
            }
        }

        // Pass 2: match JSON sidecars to photos strictly inside each logical folder (pairing across ZIP parts).
        foreach (var (_, items) in byDir.OrderBy(kv => kv.Key, StringComparer.OrdinalIgnoreCase))
        {
            stop.ThrowIfCancellationRequested();
            var sourceItems = items.Select(it => new TakeoutSourceItem(
                it.FileName,
                it.Length,
                () => jsonCache.TryGetValue((it.ArchivePath, it.EntryName), out var bytes)
                    ? new MemoryStream(bytes, writable: false)
                    : throw new InvalidDataException("Missing cached JSON"))).ToArray();
            var index = new Takeout(sourceItems, stop);
            foreach (var it in items)
            {
                stop.ThrowIfCancellationRequested();
                if (!IsPhotoName(it.FileName)) continue;
                var meta = index.Find(it.FileName);
                var zipLoc = new ZipLocation(it.ArchivePath, it.EntryName, it.ArchiveBytes, it.ArchiveModified, it.Crc32);
                string relative = it.NormalizedPath.Replace('/', Path.DirectorySeparatorChar);
                photos.Add(new Photo(it.ArchivePath + "::" + it.EntryName, relative, it.Length, it.ModifiedUtc, meta, it.ExifDay, zipLoc));
                if (photos.Count % 100 == 0) progress?.Report(photos.Count);
            }
        }
        photos.Sort((a, b) => StringComparer.OrdinalIgnoreCase.Compare(a.Relative, b.Relative));
        return new Library(root, true, photos, skipped,
            missingParts.Length > 0 ? missingParts : null,
            corrupt,
            files.Select(f => f.FullName).ToArray());
    }

    public static Library Scan(string path, bool takeout, CancellationToken stop = default, IProgress<int>? progress = null)
    {
        if (takeout && File.Exists(path) && path.EndsWith(".zip", StringComparison.OrdinalIgnoreCase))
            return ScanArchives([path], stop, progress, Path.GetDirectoryName(Path.GetFullPath(path)));

        var root = new DirectoryInfo(Path.TrimEndingDirectorySeparator(Path.GetFullPath(path)));
        ValidateLocalPath(root);
        var pending = new Stack<DirectoryInfo>();
        pending.Push(root);
        var photos = new List<Photo>();
        var zipFiles = new List<string>();
        int skipped = 0;
        while (pending.TryPop(out var dir))
        {
            stop.ThrowIfCancellationRequested();
            var files = new List<FileInfo>();
            try
            {
                if (!Visible(dir)) { skipped++; continue; }
                foreach (var item in dir.EnumerateFileSystemInfos())
                {
                    stop.ThrowIfCancellationRequested();
                    if (!Visible(item) || Screenshot(item.Name)) { skipped++; continue; }
                    if (item is DirectoryInfo sub) pending.Push(sub);
                    else if (item is FileInfo file)
                    {
                        if (takeout && file.Extension.Equals(".zip", StringComparison.OrdinalIgnoreCase))
                            zipFiles.Add(file.FullName);
                        else
                            files.Add(file);
                    }
                }
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                if (dir == root) throw new ImportProblem("This folder is unavailable. Check access and try again.");
                skipped++;
                continue;
            }

            var index = takeout ? new Takeout(files, stop) : null;
            foreach (var file in files)
            {
                stop.ThrowIfCancellationRequested();
                if (!IsPhoto(file) || file.Length == 0) continue;
                var meta = index?.Find(file.Name) ?? Metadata.Empty(Match.Folder);
                photos.Add(new Photo(file.FullName, Path.GetRelativePath(root.FullName, file.FullName),
                    file.Length, file.LastWriteTimeUtc, meta, ExifDate.Read(file.FullName)));
                if (photos.Count % 100 == 0) progress?.Report(photos.Count);
            }
        }
        if (takeout && photos.Count == 0 && zipFiles.Count > 0)
            return ScanArchives(zipFiles, stop, progress, root.FullName);

        photos.Sort((a, b) => StringComparer.OrdinalIgnoreCase.Compare(a.Relative, b.Relative));
        return new Library(root.FullName, takeout, photos, skipped);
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
            if (archived > 0) output.AppendLine($"Archived   {archived}");
            if (favorited > 0) output.AppendLine($"Favourites   {favorited}");
            if (MissingParts is { Length: > 0 })
                output.AppendLine($"Missing archive parts   {string.Join(", ", MissingParts)}");
            if (CorruptEntries > 0)
                output.AppendLine($"Unreadable archive entries   {CorruptEntries}");
        }
        return output.ToString();
    }

    internal void Recheck(IReadOnlyCollection<Choice> chosen, CancellationToken stop)
    {
        var freshLib = ArchivePaths is { Length: > 0 }
            ? ScanArchives(ArchivePaths, stop, logicalRoot: Root)
            : Scan(Root, IsTakeout, stop);
        var fresh = freshLib.Photos.ToDictionary(p => p.Relative, StringComparer.OrdinalIgnoreCase);
        foreach (var choice in chosen)
            if (!fresh.TryGetValue(choice.Photo.Relative, out var current) || !choice.Photo.Same(current)) throw Changed();
    }
}
