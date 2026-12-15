using System.Buffers.Binary;
using System.Globalization;
using System.Text;

namespace OurDays.Import;

public static class ExifDate
{
    private const int MaxHeaderBytes = 65536;

    // Reads EXIF DateTimeOriginal (36867) or DateTimeDigitized (36868) from JPEG APP1 or PNG eXIf.
    // Returns null if absent, unsupported format, or malformed; never throws on bad image bytes.
    public static DateOnly? Read(string path)
    {
        try
        {
            using var stream = File.OpenRead(path);
            byte[] buffer = new byte[Math.Min(MaxHeaderBytes, (int)Math.Min(stream.Length, MaxHeaderBytes))];
            int total = 0;
            while (total < buffer.Length)
            {
                int n = stream.Read(buffer, total, buffer.Length - total);
                if (n <= 0) break;
                total += n;
            }
            return ReadBytes(buffer.AsSpan(0, total));
        }
        catch
        {
            return null;
        }
    }

    public static DateOnly? ReadBytes(ReadOnlySpan<byte> data)
    {
        try
        {
            if (data.Length < 12) return null;
            if (data[0] == 0xFF && data[1] == 0xD8) return ReadJpeg(data);
            if (data[0] == 0x89 && data[1] == 0x50 && data[2] == 0x4E && data[3] == 0x47
                && data[4] == 0x0D && data[5] == 0x0A && data[6] == 0x1A && data[7] == 0x0A)
                return ReadPng(data);
            return null;
        }
        catch
        {
            return null;
        }
    }

    private static DateOnly? ReadJpeg(ReadOnlySpan<byte> data)
    {
        int pos = 2;
        while (pos + 4 <= data.Length)
        {
            if (data[pos] != 0xFF) break;
            while (pos < data.Length && data[pos] == 0xFF) pos++;
            if (pos >= data.Length) break;
            byte marker = data[pos++];
            if (marker is 0xD9 or 0xDA) break; // EOI or SOS
            if (marker is >= 0xD0 and <= 0xD7 or 0x01) continue;
            if (pos + 2 > data.Length) break;
            int length = BinaryPrimitives.ReadUInt16BigEndian(data.Slice(pos, 2));
            if (length < 2 || pos + length > data.Length) break;
            if (marker == 0xE1 && length >= 8)
            {
                var segment = data.Slice(pos + 2, length - 2);
                if (segment.Length >= 6 && segment[0] == 'E' && segment[1] == 'x' && segment[2] == 'i'
                    && segment[3] == 'f' && segment[4] == 0 && segment[5] == 0)
                {
                    var found = ReadTiff(segment[6..]);
                    if (found != null) return found;
                }
            }
            pos += length;
        }
        return null;
    }

    private static DateOnly? ReadPng(ReadOnlySpan<byte> data)
    {
        int pos = 8;
        while (pos + 12 <= data.Length)
        {
            uint len = BinaryPrimitives.ReadUInt32BigEndian(data.Slice(pos, 4));
            if (len > (uint)(data.Length - pos - 12)) break;
            int chunkLen = (int)len;
            var type = data.Slice(pos + 4, 4);
            var payload = data.Slice(pos + 8, chunkLen);
            if (type[0] == 'e' && type[1] == 'X' && type[2] == 'I' && type[3] == 'f')
            {
                var found = ReadTiff(payload);
                if (found != null) return found;
            }
            if (type[0] == 'I' && type[1] == 'E' && type[2] == 'N' && type[3] == 'D') break;
            pos += 12 + chunkLen;
        }
        return null;
    }

    private static ushort ReadU16(ReadOnlySpan<byte> tiff, int off, bool bigEndian) => bigEndian
        ? BinaryPrimitives.ReadUInt16BigEndian(tiff.Slice(off, 2))
        : BinaryPrimitives.ReadUInt16LittleEndian(tiff.Slice(off, 2));

    private static uint ReadU32(ReadOnlySpan<byte> tiff, int off, bool bigEndian) => bigEndian
        ? BinaryPrimitives.ReadUInt32BigEndian(tiff.Slice(off, 4))
        : BinaryPrimitives.ReadUInt32LittleEndian(tiff.Slice(off, 4));

    private static void ScanIfd(
        ReadOnlySpan<byte> tiff, bool bigEndian, uint offset,
        ref DateOnly? original, ref DateOnly? digitized, ref uint exifOffset)
    {
        if (tiff.Length < 2 || (long)offset > tiff.Length - 2) return;
        int pos = (int)offset;
        int count = ReadU16(tiff, pos, bigEndian);
        pos += 2;
        for (int i = 0; i < count && pos + 12 <= tiff.Length; i++, pos += 12)
        {
            ushort tag = ReadU16(tiff, pos, bigEndian);
            ushort type = ReadU16(tiff, pos + 2, bigEndian);
            uint items = ReadU32(tiff, pos + 4, bigEndian);
            if (tag == 0x8769 && type == 4 && items == 1)
            {
                exifOffset = ReadU32(tiff, pos + 8, bigEndian);
            }
            else if ((tag == 0x9003 || tag == 0x9004) && type == 2 && items >= 10 && items <= 64)
            {
                uint valOff = ReadU32(tiff, pos + 8, bigEndian);
                if ((long)items <= tiff.Length && (long)valOff <= (long)tiff.Length - items)
                {
                    var text = Encoding.ASCII.GetString(tiff.Slice((int)valOff, (int)items)).TrimEnd('\0', ' ');
                    if (ParseExifDay(text) is { } day)
                    {
                        if (tag == 0x9003) original = day;
                        else digitized ??= day;
                    }
                }
            }
        }
    }

    private static DateOnly? ReadTiff(ReadOnlySpan<byte> tiff)
    {
        if (tiff.Length < 8) return null;
        bool bigEndian;
        if (tiff[0] == 'M' && tiff[1] == 'M') bigEndian = true;
        else if (tiff[0] == 'I' && tiff[1] == 'I') bigEndian = false;
        else return null;

        if (ReadU16(tiff, 2, bigEndian) != 42) return null;
        uint ifd0 = ReadU32(tiff, 4, bigEndian);
        DateOnly? original = null, digitized = null;
        uint exifOffset = 0;

        ScanIfd(tiff, bigEndian, ifd0, ref original, ref digitized, ref exifOffset);
        if (exifOffset != 0) ScanIfd(tiff, bigEndian, exifOffset, ref original, ref digitized, ref exifOffset);
        return original ?? digitized;
    }

    private static DateOnly? ParseExifDay(string text)
    {
        if (text.Length < 10) return null;
        string dayPart = text[..10].Replace(':', '-');
        return DateOnly.TryParseExact(dayPart, "yyyy-MM-dd", CultureInfo.InvariantCulture,
            DateTimeStyles.None, out var day) ? day : null;
    }
}
