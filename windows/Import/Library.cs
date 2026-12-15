using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

namespace OurDays.Import;

public sealed class ImportProblem(string message) : Exception(message);

public sealed record Photo(string PathName, string Relative, long Bytes, DateTime Modified, Metadata Data, DateOnly? ExifDay = null)
{
    public string Extension => Path.GetExtension(PathName).ToLowerInvariant();
    public string Format => Extension switch { ".jpg" or ".jpeg" => "JPEG", _ => Extension[1..].ToUpperInvariant() };
    public string Revision => Modified.ToString("yyyy-MM-dd'T'HH:mm:ss.ffffff'Z'", CultureInfo.InvariantCulture);

    public FileStream Open()
    {
        var file = new FileInfo(PathName);
        if (!Library.SafePath(file.Directory!) || !file.Exists || !Library.Visible(file)
            || file.Length != Bytes || file.LastWriteTimeUtc != Modified) throw Library.Changed();
        var stream = file.OpenRead();
        if (stream.Length == Bytes && File.GetLastWriteTimeUtc(stream.SafeFileHandle) == Modified) return stream;
        stream.Dispose();
        throw Library.Changed();
    }

    internal bool Same(Photo other) =>
        Bytes == other.Bytes && Modified == other.Modified && Data.Status == other.Data.Status &&
        Data.People.SequenceEqual(other.Data.People) && Data.TakenAt == other.Data.TakenAt && Data.Location == other.Data.Location;
}

public sealed record Library(string Root, bool IsTakeout, IReadOnlyList<Photo> Photos, int Skipped)
{
    public string Source => IsTakeout ? "google-takeout" : "windows-folder";
    public static string Digest(string value) => Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(value)));

    // Keep a random key in the Windows profile. Only opaque, per-library identifiers leave the PC.
    public string LibraryId(string localKey) => Digest(localKey + "\n" + Source + "\n" + Root);
    internal static ImportProblem Changed() => new("Files or labels changed. Choose the folder again and review the new selection.");

    internal static bool IsPhoto(FileInfo file) => file.Extension.ToLowerInvariant() is
        ".jpg" or ".jpeg" or ".png" or ".heic" or ".heif" or ".webp";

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

    public static Library Scan(string path, bool takeout, CancellationToken stop = default, IProgress<int>? progress = null)
    {
        var root = new DirectoryInfo(Path.TrimEndingDirectorySeparator(Path.GetFullPath(path)));
        if (OperatingSystem.IsWindows() && (root.FullName.StartsWith(@"\\", StringComparison.Ordinal) ||
            new DriveInfo(root.Root.FullName).DriveType == DriveType.Network))
            throw new ImportProblem("Choose a local folder on this PC.");
        if (!SafePath(root) || !Visible(root)) throw new ImportProblem("Choose an available local folder, outside cloud sync and links.");
        var pending = new Stack<DirectoryInfo>();
        pending.Push(root);
        var photos = new List<Photo>();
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
                    else if (item is FileInfo file) files.Add(file);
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
        }
        return output.ToString();
    }

    internal void Recheck(IReadOnlyCollection<Choice> chosen, CancellationToken stop)
    {
        var fresh = Scan(Root, IsTakeout, stop).Photos.ToDictionary(p => p.Relative);
        foreach (var choice in chosen)
            if (!fresh.TryGetValue(choice.Photo.Relative, out var current) || !choice.Photo.Same(current)) throw Changed();
    }
}
