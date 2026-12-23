using System.Buffers.Binary;
using System.Globalization;
using System.Text;

namespace OurDays.Import;

// The moving part of a Live Photo is a short file with the name of its picture, in the same folder. A copy of it can lie
// in an album folder without the picture, so the same name and size count too. Some cameras number photos and videos
// together, so a longer video with the name of a photo is a video of its own.
internal sealed class LivePhotos
{
    private const double MostSeconds = 10;
    private const long MostBytes = 40L * 1024 * 1024;     // when the length cannot be read
    private readonly HashSet<string> stills = new(StringComparer.OrdinalIgnoreCase);
    private readonly HashSet<(string Name, long Bytes)> parts = [], whole = [];
    internal int Count { get; private set; }

    internal void Folder(IEnumerable<string> names)
    {
        stills.Clear();
        foreach (var name in names.Where(Library.IsPhotoName)) stills.Add(Path.GetFileNameWithoutExtension(name));
    }

    internal static bool Short(long bytes, double? seconds) => seconds is { } known ? known <= MostSeconds : bytes <= MostBytes;

    internal bool Holds(string name, long bytes, double? seconds)
    {
        if (!Short(bytes, seconds))
        {
            whole.Add((name.ToUpperInvariant(), bytes));
            return false;
        }
        if (!stills.Contains(Path.GetFileNameWithoutExtension(name))) return false;
        parts.Add((name.ToUpperInvariant(), bytes));
        Count++;
        return true;
    }

    // Another file with the same name and size that is known to be long keeps them all: rather one too many than one lost.
    internal void Drop(List<Photo> videos)
    {
        parts.ExceptWith(whole);
        if (parts.Count > 0)
            Count += videos.RemoveAll(v => parts.Contains((Path.GetFileName(v.Relative).ToUpperInvariant(), v.Bytes)));
    }
}

// Seconds: the length. Day: the day the camera itself wrote with its clock (Apple's creation date). The plain creation
// time of a file has no time zone and is often the time of an export, so it is no sure date and is left to the album.
public sealed record MovieFacts(double? Seconds, DateOnly? Day);

public static class Movie
{
    private const int MostIndexBytes = 32 * 1024 * 1024;
    private static readonly MovieFacts Nothing = new(null, null);

    // The ending of the name tells where the length can be. Most old formats do not say it at their start, and the album finds it.
    public static MovieFacts Read(Func<Stream> open, string name = ".mov", Action? onError = null)
    {
        if (OtherVideo.Old(name) && !SaysLength(name)) return Nothing;
        try
        {
            using var stream = open();
            return Read(stream, name);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or InvalidDataException or NotSupportedException)
        {
            onError?.Invoke();
            return Nothing;
        }
    }

    private static bool SaysLength(string name) => Path.GetExtension(name).ToLowerInvariant() is ".avi" or ".divx" or ".3gp" or ".3g2";

    public static MovieFacts Read(Stream stream, string name) =>
        Path.GetExtension(name).ToLowerInvariant() is ".avi" or ".divx" ? new(AviLength(stream), null)
        : OtherVideo.Old(name) && !SaysLength(name) ? Nothing : Read(stream);

    // Reads the index of the file, never its pictures. In a packed ZIP entry the index is found only when it comes first.
    public static MovieFacts Read(Stream stream)
    {
        Span<byte> head = stackalloc byte[16];
        while (stream.ReadAtLeast(head[..8], 8, throwOnEndOfStream: false) == 8)
        {
            long size = BinaryPrimitives.ReadUInt32BigEndian(head), used = 8;
            string type = Encoding.Latin1.GetString(head.Slice(4, 4));
            if (size == 1)
            {
                if (stream.ReadAtLeast(head.Slice(8, 8), 8, throwOnEndOfStream: false) != 8) return Nothing;
                size = BinaryPrimitives.ReadInt64BigEndian(head[8..]);
                used = 16;
            }
            long body = size - used;
            if (body < 0) return Nothing;        // also a last box without a size
            if (type == "moov")
            {
                if (body > MostIndexBytes) return Nothing;
                byte[] index = new byte[body];
                return stream.ReadAtLeast(index, index.Length, throwOnEndOfStream: false) == index.Length ? Index(index) : Nothing;
            }
            if (stream.CanSeek)
            {
                if (body > stream.Length - stream.Position) return Nothing;
                stream.Seek(body, SeekOrigin.Current);
            }
            else if (type == "mdat" || !Skip(stream, body)) return Nothing;
        }
        return Nothing;
    }

    private static bool Skip(Stream stream, long count)
    {
        if (count > MostIndexBytes) return false;
        byte[] buffer = new byte[16384];
        while (count > 0)
        {
            int read = stream.Read(buffer, 0, (int)Math.Min(count, buffer.Length));
            if (read == 0) return false;
            count -= read;
        }
        return true;
    }

    private static MovieFacts Index(ReadOnlySpan<byte> moov)
    {
        double? seconds = null;
        var header = Box(moov, "mvhd");
        if (header.Length >= 20 && header[0] == 0)
            seconds = Length(BinaryPrimitives.ReadUInt32BigEndian(header[12..]), BinaryPrimitives.ReadUInt32BigEndian(header[16..]));
        else if (header.Length >= 32 && header[0] == 1)
            seconds = Length(BinaryPrimitives.ReadUInt32BigEndian(header[20..]), BinaryPrimitives.ReadUInt64BigEndian(header[24..]));
        // A phone writes its facts directly in the index. A file that another program has copied can have them one level deeper.
        return new(seconds, CameraDay(Box(moov, "meta")) ?? CameraDay(Box(Box(moov, "udta"), "meta")));
    }

    // From the lists at the start of an AVI. Its pictures are never read.
    private static double? AviLength(Stream stream)
    {
        byte[] start = new byte[1 << 20];
        ReadOnlySpan<byte> data = start.AsSpan(0, stream.ReadAtLeast(start, start.Length, throwOnEndOfStream: false));
        if (data.Length < 12 || !data.StartsWith("RIFF"u8) || !data[8..].StartsWith("AVI "u8)) return null;
        double frame = 0, longest = 0;
        uint frames = 0;
        // Lists are entered, all other parts are stepped over.
        for (long at = 12; at + 8 <= data.Length;)
        {
            var part = data[(int)at..];
            uint size = BinaryPrimitives.ReadUInt32LittleEndian(part[4..]);
            if (part.StartsWith("LIST"u8))
            {
                if (part.Length < 12 || part[8..].StartsWith("movi"u8)) break;
                at += 12;
                continue;
            }
            uint Number(ReadOnlySpan<byte> body, int offset) => BinaryPrimitives.ReadUInt32LittleEndian(body[offset..]);
            if (size <= part.Length - 8)
            {
                var body = part.Slice(8, (int)size);
                if (part.StartsWith("avih"u8) && size >= 20)
                {
                    frame = Number(body, 0) / 1e6;
                    frames = Math.Max(frames, Number(body, 16));
                }
                else if (part.StartsWith("dmlh"u8) && size >= 4)
                    frames = Math.Max(frames, Number(body, 0));         // over 1 GB, `avih` counts only the first part of the file
                else if (part.StartsWith("strh"u8) && size >= 36 && body.StartsWith("vids"u8) && Number(body, 24) > 0)
                    longest = Math.Max(longest, Number(body, 32) * (double)Number(body, 20) / Number(body, 24));
            }
            at += 8 + (long)size + size % 2;
        }
        double seconds = Math.Max(longest, frame * frames);
        return seconds is > 0 and < 48 * 3600 ? Math.Round(seconds, 3) : null;
    }

    private static double? Length(uint scale, ulong duration)
    {
        if (scale == 0 || duration is 0 or uint.MaxValue or ulong.MaxValue) return null;
        double seconds = duration / (double)scale;
        return seconds < 86400 * 7 ? Math.Round(seconds, 3) : null;
    }

    private static ReadOnlySpan<byte> Box(ReadOnlySpan<byte> data, string type)
    {
        while (data.Length >= 8)
        {
            uint size = BinaryPrimitives.ReadUInt32BigEndian(data);
            if (size < 8 || size > data.Length) return default;
            if (Encoding.Latin1.GetString(data.Slice(4, 4)) == type) return data[8..(int)size];
            data = data[(int)size..];
        }
        return default;
    }

    private static DateOnly? CameraDay(ReadOnlySpan<byte> meta)
    {
        // An MP4 has four bytes of version before the boxes of `meta`. A QuickTime file has none.
        if (meta.Length >= 12 && Encoding.Latin1.GetString(meta.Slice(4, 4)) != "hdlr") meta = meta[4..];
        var keys = Box(meta, "keys");
        var values = Box(meta, "ilst");
        if (keys.Length < 8) return null;
        uint wanted = 0, number = 0;
        for (keys = keys[8..]; keys.Length >= 8;)
        {
            uint size = BinaryPrimitives.ReadUInt32BigEndian(keys);
            if (size < 8 || size > keys.Length) return null;
            number++;
            if (Encoding.UTF8.GetString(keys[8..(int)size]) == "com.apple.quicktime.creationdate") { wanted = number; break; }
            keys = keys[(int)size..];
        }
        while (wanted != 0 && values.Length >= 8)
        {
            uint size = BinaryPrimitives.ReadUInt32BigEndian(values);
            if (size < 8 || size > values.Length) return null;
            if (BinaryPrimitives.ReadUInt32BigEndian(values[4..]) == wanted)
            {
                var data = Box(values[8..(int)size], "data");
                return data.Length >= 18 && DateOnly.TryParseExact(Encoding.ASCII.GetString(data.Slice(8, 10)), "yyyy-MM-dd",
                    CultureInfo.InvariantCulture, DateTimeStyles.None, out var day) ? day : null;
            }
            values = values[(int)size..];
        }
        return null;
    }
}
