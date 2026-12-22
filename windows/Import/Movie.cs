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

    public static MovieFacts Read(Func<Stream> open)
    {
        try
        {
            using var stream = open();
            return Read(stream);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or InvalidDataException or NotSupportedException)
        {
            return Nothing;
        }
    }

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
