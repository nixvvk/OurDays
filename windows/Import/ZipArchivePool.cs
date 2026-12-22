using System.IO.Compression;
using System.Security.Cryptography;

namespace OurDays.Import;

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

    // Hash an entry as it is unpacked. A video of several gigabytes needs no copy on the disk for this.
    public string Sha256(ZipLocation zip, long expectedBytes, CancellationToken stop)
    {
        using var sha = SHA256.Create();
        using (var output = new CryptoStream(Stream.Null, sha, CryptoStreamMode.Write))
            Read(zip, expectedBytes, () => output, stop);
        return Convert.ToHexString(sha.Hash!).ToLowerInvariant();
    }

    public FileStream ExtractToTransientFile(ZipLocation zip, long expectedBytes, string extension, CancellationToken stop = default)
    {
        string tempPath = Path.Combine(Path.GetTempPath(), $"ourdays-zip-{Guid.NewGuid():N}{extension}");
        FileStream? temp = null;
        try
        {
            // DeleteOnClose ensures zero extracted files remain on disk after preview, upload, or cancellation.
            Read(zip, expectedBytes, () => temp = new FileStream(tempPath, FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None,
                65536, FileOptions.DeleteOnClose), stop);
            temp!.Position = 0;
            return temp;
        }
        catch
        {
            temp?.Dispose();
            try { if (File.Exists(tempPath)) File.Delete(tempPath); } catch { }
            throw;
        }
    }

    private void Read(ZipLocation zip, long expectedBytes, Func<Stream> open, CancellationToken stop)
    {
        var archiveFile = new FileInfo(zip.ArchivePath);
        if (!Library.SafePath(archiveFile.Directory!) || !archiveFile.Exists || !Library.Visible(archiveFile)
            || archiveFile.Length != zip.ArchiveBytes || archiveFile.LastWriteTimeUtc != zip.ArchiveModified)
            throw Library.Changed();
        if (expectedBytes <= 0 || (expectedBytes > Library.MaxArchivePhotoBytes && !Library.IsVideoName(zip.EntryName)))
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
                var output = open();
                using var entryStream = entry.Open();
                byte[] buffer = new byte[65536];
                long copied = 0;
                int read;
                while ((read = entryStream.Read(buffer, 0, buffer.Length)) > 0)
                {
                    stop.ThrowIfCancellationRequested();
                    copied += read;
                    if (copied > expectedBytes)
                        throw new UnreadablePhotoException("Could not read this photo from the archive.");
                    output.Write(buffer, 0, read);
                }
                if (copied != expectedBytes)
                    throw new UnreadablePhotoException("Could not read this photo from the archive.");
            }
        }
        catch (Exception ex) when (ex is not (ImportProblem or UnreadablePhotoException or OperationCanceledException))
        {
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
