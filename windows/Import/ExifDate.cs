using System.Buffers.Binary;
using System.Globalization;
using System.Text;

namespace OurDays.Import;

public static class ExifDate
{
    private const int MaxExifPayloadBytes = 4 * 1024 * 1024;
    private const int MaxMetaBoxBytes = 16 * 1024 * 1024;
    private const long MaxNonSeekableScanBytes = 100L * 1024 * 1024;
    private const int MaxBoxesWalked = 4096;

    // Reads EXIF DateTimeOriginal (36867) or DateTimeDigitized (36868) from JPEG APP1, PNG eXIf,
    // WebP RIFF EXIF, or ISO-BMFF (.heic/.heif/.avif) meta Exif items.
    // Returns null if absent, unsupported format, or malformed; never throws on bad image bytes.
    public static DateOnly? Read(string path)
    {
        try
        {
            using var stream = File.OpenRead(path);
            return Read(stream);
        }
        catch
        {
            return null;
        }
    }

    public static DateOnly? Read(Stream stream) => Read(stream, reopen: null);

    internal static DateOnly? Read(Stream stream, Func<Stream>? reopen)
    {
        try
        {
            if (stream == null || !stream.CanRead) return null;
            long? seekOrigin = stream.CanSeek ? stream.Position : null;
            Span<byte> head = stackalloc byte[16];
            int headLen = ReadUpTo(stream, head);
            if (headLen < 12) return null;

            var prefix = head[..headLen];
            if (prefix[0] == 0xFF && prefix[1] == 0xD8)
            {
                var cur = StreamCursor.Create(stream, seekOrigin, prefix, initialOffset: 2);
                return ReadJpegStream(cur);
            }
            if (IsPngSignature(prefix))
            {
                var cur = StreamCursor.Create(stream, seekOrigin, prefix, initialOffset: 8);
                return ReadPngStream(cur);
            }
            if (IsWebpHeader(prefix))
            {
                uint riffSize = BinaryPrimitives.ReadUInt32LittleEndian(prefix.Slice(4, 4));
                var cur = StreamCursor.Create(stream, seekOrigin, prefix, initialOffset: 12);
                return ReadWebpStream(cur, riffSize);
            }
            if (IsFtypHeader(prefix))
            {
                var cur = StreamCursor.Create(stream, seekOrigin, prefix, initialOffset: 0);
                return ReadIsoBmffStream(cur, reopen);
            }
            return null;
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
            if (IsPngSignature(data)) return ReadPng(data);
            if (IsWebpHeader(data)) return ReadWebp(data);
            if (IsFtypHeader(data)) return ReadIsoBmff(data);
            return null;
        }
        catch
        {
            return null;
        }
    }

    private static bool IsPngSignature(ReadOnlySpan<byte> data) =>
        data.Length >= 8
        && data[0] == 0x89 && data[1] == 0x50 && data[2] == 0x4E && data[3] == 0x47
        && data[4] == 0x0D && data[5] == 0x0A && data[6] == 0x1A && data[7] == 0x0A;

    private static bool IsWebpHeader(ReadOnlySpan<byte> data) =>
        data.Length >= 12
        && data[0] == 'R' && data[1] == 'I' && data[2] == 'F' && data[3] == 'F'
        && data[8] == 'W' && data[9] == 'E' && data[10] == 'B' && data[11] == 'P';

    private static bool IsFtypHeader(ReadOnlySpan<byte> data)
    {
        if (data.Length < 12) return false;
        if (data[4] != 'f' || data[5] != 't' || data[6] != 'y' || data[7] != 'p') return false;
        uint size32 = BinaryPrimitives.ReadUInt32BigEndian(data[..4]);
        if (size32 == 0 || size32 >= 16) return true;
        if (size32 == 1)
            return data.Length >= 16 && BinaryPrimitives.ReadUInt64BigEndian(data.Slice(8, 8)) >= 24;
        return false;
    }

    private static bool HasExifHeader(ReadOnlySpan<byte> data) =>
        data.Length >= 6
        && data[0] == 'E' && data[1] == 'x' && data[2] == 'i' && data[3] == 'f'
        && data[4] == 0 && data[5] == 0;

    private static bool HasTiffMagic(ReadOnlySpan<byte> data) =>
        data.Length >= 4
        && ((data[0] == 'M' && data[1] == 'M' && data[2] == 0 && data[3] == 42)
            || (data[0] == 'I' && data[1] == 'I' && data[2] == 42 && data[3] == 0));

    private static DateOnly? ReadExifOrTiff(ReadOnlySpan<byte> payload) =>
        HasExifHeader(payload) ? ReadTiff(payload[6..]) : ReadTiff(payload);

    private static DateOnly? ReadJpeg(ReadOnlySpan<byte> data)
    {
        int pos = 2;
        while (pos + 4 <= data.Length)
        {
            if (data[pos] != 0xFF) break;
            while (pos < data.Length && data[pos] == 0xFF) pos++;
            if (pos >= data.Length) break;
            byte marker = data[pos++];
            if (marker is 0x00 or 0xD9 or 0xDA) break; // stuffed zero, EOI, or SOS
            if (marker is >= 0xD0 and <= 0xD7 or 0x01) continue;
            if (pos + 2 > data.Length) break;
            int length = BinaryPrimitives.ReadUInt16BigEndian(data.Slice(pos, 2));
            if (length < 2 || pos > data.Length - length) break;
            if (marker == 0xE1 && length >= 8)
            {
                var segment = data.Slice(pos + 2, length - 2);
                if (HasExifHeader(segment))
                {
                    var found = ReadTiff(segment[6..]);
                    if (found != null) return found;
                }
            }
            pos += length;
        }
        return null;
    }

    private static DateOnly? ReadJpegStream(StreamCursor cur)
    {
        Span<byte> lenBuf = stackalloc byte[2];
        Span<byte> exifHdr = stackalloc byte[6];
        for (int segments = 0; segments < MaxBoxesWalked; segments++)
        {
            if (!cur.TryReadByte(out byte b) || b != 0xFF) break;
            while (b == 0xFF)
            {
                if (!cur.TryReadByte(out b)) return null;
            }
            byte marker = b;
            if (marker is 0x00 or 0xD9 or 0xDA) break;
            if (marker is >= 0xD0 and <= 0xD7 or 0x01) continue;
            if (!cur.TryReadExact(lenBuf)) break;
            int length = BinaryPrimitives.ReadUInt16BigEndian(lenBuf);
            if (length < 2) break;
            int payloadLen = length - 2;
            if (marker == 0xE1 && payloadLen >= 6)
            {
                if (!cur.TryReadExact(exifHdr)) break;
                int remaining = payloadLen - 6;
                if (HasExifHeader(exifHdr))
                {
                    byte[] tiff = new byte[remaining];
                    if (!cur.TryReadExact(tiff)) break;
                    var found = ReadTiff(tiff);
                    if (found != null) return found;
                }
                else if (!cur.TrySkip(remaining))
                {
                    break;
                }
            }
            else if (!cur.TrySkip(payloadLen))
            {
                break;
            }
        }
        return null;
    }

    private static DateOnly? ReadPng(ReadOnlySpan<byte> data)
    {
        int pos = 8;
        while (pos <= data.Length - 12)
        {
            uint len = BinaryPrimitives.ReadUInt32BigEndian(data.Slice(pos, 4));
            if (len > (uint)(data.Length - pos - 12)) break;
            int chunkLen = (int)len;
            var type = data.Slice(pos + 4, 4);
            var payload = data.Slice(pos + 8, chunkLen);
            if (type[0] == 'e' && type[1] == 'X' && type[2] == 'I' && type[3] == 'f')
            {
                var found = ReadExifOrTiff(payload);
                if (found != null) return found;
            }
            if (type[0] == 'I' && type[1] == 'E' && type[2] == 'N' && type[3] == 'D') break;
            pos += 12 + chunkLen;
        }
        return null;
    }

    private static DateOnly? ReadPngStream(StreamCursor cur)
    {
        Span<byte> hdr = stackalloc byte[8];
        for (int chunks = 0; chunks < MaxBoxesWalked; chunks++)
        {
            if (!cur.TryReadExact(hdr)) break;
            uint len = BinaryPrimitives.ReadUInt32BigEndian(hdr[..4]);
            if (len > 0x7FFFFFFFu) break;
            if (hdr[4] == 'e' && hdr[5] == 'X' && hdr[6] == 'I' && hdr[7] == 'f')
            {
                if (len > MaxExifPayloadBytes) break;
                byte[] payload = new byte[(int)len];
                if (!cur.TryReadExact(payload)) break;
                var found = ReadExifOrTiff(payload);
                if (found != null) return found;
                if (!cur.TrySkip(4)) break;
            }
            else if (hdr[4] == 'I' && hdr[5] == 'E' && hdr[6] == 'N' && hdr[7] == 'D')
            {
                break;
            }
            else if (!cur.TrySkip((long)len + 4))
            {
                break;
            }
        }
        return null;
    }

    private static DateOnly? ReadWebp(ReadOnlySpan<byte> data)
    {
        uint riffSize = BinaryPrimitives.ReadUInt32LittleEndian(data.Slice(4, 4));
        if (riffSize < 4) return null;
        long riffEnd = Math.Min(data.Length, 8L + riffSize);
        long pos = 12;
        while (pos <= riffEnd - 8)
        {
            var fourCc = data.Slice((int)pos, 4);
            uint chunkSize = BinaryPrimitives.ReadUInt32LittleEndian(data.Slice((int)pos + 4, 4));
            long payloadStart = pos + 8;
            if (chunkSize > (ulong)(riffEnd - payloadStart)) break;
            if (fourCc[0] == 'E' && fourCc[1] == 'X' && fourCc[2] == 'I' && fourCc[3] == 'F')
            {
                if (chunkSize <= MaxExifPayloadBytes)
                {
                    var found = ReadExifOrTiff(data.Slice((int)payloadStart, (int)chunkSize));
                    if (found != null) return found;
                }
            }
            pos = payloadStart + chunkSize + (chunkSize & 1);
        }
        return null;
    }

    private static DateOnly? ReadWebpStream(StreamCursor cur, uint riffSize)
    {
        if (riffSize < 4) return null;
        long riffEnd = 8L + riffSize;
        Span<byte> hdr = stackalloc byte[8];
        for (int chunks = 0; chunks < MaxBoxesWalked && cur.Position <= riffEnd - 8; chunks++)
        {
            if (!cur.TryReadExact(hdr)) break;
            uint chunkSize = BinaryPrimitives.ReadUInt32LittleEndian(hdr.Slice(4, 4));
            if (chunkSize > (ulong)(riffEnd - cur.Position)) break;
            long pad = chunkSize & 1;
            if (hdr[0] == 'E' && hdr[1] == 'X' && hdr[2] == 'I' && hdr[3] == 'F')
            {
                if (chunkSize > MaxExifPayloadBytes) break;
                byte[] payload = new byte[(int)chunkSize];
                if (!cur.TryReadExact(payload)) break;
                var found = ReadExifOrTiff(payload);
                if (found != null) return found;
                if (pad > 0 && cur.Position + pad <= riffEnd && !cur.TrySkip(pad)) break;
            }
            else
            {
                long skip = (long)chunkSize + (cur.Position + chunkSize + pad <= riffEnd ? pad : 0);
                if (!cur.TrySkip(skip)) break;
            }
        }
        return null;
    }

    private readonly record struct ExtentRange(ulong Offset, ulong Length);
    private sealed record ExifItemLocation(uint ItemId, int ConstructionMethod, ushort DataReferenceIndex, ExtentRange[] Extents);

    private static bool TryReadBoxHeader(
        ReadOnlySpan<byte> container, int pos,
        out uint type, out int payloadOffset, out int payloadLength, out int nextPos)
    {
        type = 0;
        payloadOffset = 0;
        payloadLength = 0;
        nextPos = 0;
        if (pos < 0 || pos > container.Length - 8) return false;
        uint size32 = BinaryPrimitives.ReadUInt32BigEndian(container.Slice(pos, 4));
        type = BinaryPrimitives.ReadUInt32BigEndian(container.Slice(pos + 4, 4));
        int headerSize = 8;
        long boxSize;
        if (size32 == 1)
        {
            if (pos > container.Length - 16) return false;
            ulong size64 = BinaryPrimitives.ReadUInt64BigEndian(container.Slice(pos + 8, 8));
            if (size64 < 16 || size64 > (ulong)(container.Length - pos)) return false;
            headerSize = 16;
            boxSize = (long)size64;
        }
        else if (size32 == 0)
        {
            boxSize = container.Length - pos;
        }
        else
        {
            if (size32 < 8 || size32 > (uint)(container.Length - pos)) return false;
            boxSize = size32;
        }
        payloadOffset = pos + headerSize;
        payloadLength = (int)(boxSize - headerSize);
        nextPos = pos + (int)boxSize;
        return true;
    }

    private static DateOnly? ReadIsoBmff(ReadOnlySpan<byte> data)
    {
        int pos = 0;
        for (int boxes = 0; boxes < MaxBoxesWalked && pos < data.Length; boxes++)
        {
            if (!TryReadBoxHeader(data, pos, out uint type, out int payloadOff, out int payloadLen, out int nextPos))
                break;
            pos = nextPos;
            if (type != 0x6D657461u) continue; // "meta"
            var meta = data.Slice(payloadOff, payloadLen);
            if (!TryParseMeta(meta, out var locations, out int idatOff, out int idatLen, out bool hasIdat))
                continue;
            var idat = hasIdat ? meta.Slice(idatOff, idatLen) : ReadOnlySpan<byte>.Empty;
            foreach (var loc in locations)
            {
                DateOnly? found = loc.ConstructionMethod switch
                {
                    0 when loc.DataReferenceIndex == 0 => ReadExifFromSpanSource(data, loc.Extents),
                    1 when hasIdat => ReadExifFromSpanSource(idat, loc.Extents),
                    _ => null
                };
                if (found != null) return found;
            }
        }
        return null;
    }

    private static DateOnly? ReadIsoBmffStream(StreamCursor cur, Func<Stream>? reopen)
    {
        Span<byte> hdr8 = stackalloc byte[8];
        Span<byte> hdr64 = stackalloc byte[8];
        for (int boxes = 0; boxes < MaxBoxesWalked; boxes++)
        {
            if (!cur.TryReadExact(hdr8)) break;
            uint size32 = BinaryPrimitives.ReadUInt32BigEndian(hdr8[..4]);
            uint type = BinaryPrimitives.ReadUInt32BigEndian(hdr8[4..8]);
            long payloadLen;
            bool untilEof = false;
            if (size32 == 1)
            {
                if (!cur.TryReadExact(hdr64)) break;
                ulong size64 = BinaryPrimitives.ReadUInt64BigEndian(hdr64);
                if (size64 < 16 || size64 > long.MaxValue) break;
                payloadLen = (long)size64 - 16;
            }
            else if (size32 == 0)
            {
                if (cur.KnownLength is long totalLen)
                {
                    if (totalLen < cur.Position) break;
                    payloadLen = totalLen - cur.Position;
                }
                else
                {
                    if (type != 0x6D657461u) break;
                    payloadLen = 0;
                    untilEof = true;
                }
            }
            else
            {
                if (size32 < 8) break;
                payloadLen = size32 - 8;
            }

            if (type == 0x6D657461u) // "meta"
            {
                byte[]? metaBuf;
                if (untilEof)
                {
                    metaBuf = cur.ReadRemainingUpTo(MaxMetaBoxBytes);
                    if (metaBuf == null || metaBuf.Length < 8) break;
                }
                else
                {
                    if (payloadLen < 8 || payloadLen > MaxMetaBoxBytes) break;
                    metaBuf = new byte[(int)payloadLen];
                    if (!cur.TryReadExact(metaBuf)) break;
                }

                long afterMeta = cur.Position;
                if (TryParseMeta(metaBuf, out var locations, out int idatOff, out int idatLen, out bool hasIdat))
                {
                    foreach (var loc in locations)
                    {
                        DateOnly? found = loc.ConstructionMethod switch
                        {
                            1 when hasIdat => ReadExifFromSpanSource(metaBuf.AsSpan(idatOff, idatLen), loc.Extents),
                            0 when loc.DataReferenceIndex == 0 => ReadExifFromStreamExtents(cur, reopen, loc.Extents),
                            _ => null
                        };
                        if (found != null) return found;
                    }
                }
                if (untilEof) break;
                if (cur.CanSeek && cur.Position != afterMeta && !cur.TrySeek(afterMeta)) break;
            }
            else if (!cur.TrySkip(payloadLen))
            {
                break;
            }
        }
        return null;
    }

    private static DateOnly? ReadExifFromSpanSource(ReadOnlySpan<byte> source, ExtentRange[] extents)
    {
        if (extents.Length == 1)
        {
            var ext = extents[0];
            if (ext.Offset > (ulong)source.Length) return null;
            ulong len = ext.Length == 0 ? (ulong)source.Length - ext.Offset : ext.Length;
            if (len < 8 || len > MaxExifPayloadBytes || len > (ulong)source.Length - ext.Offset) return null;
            return ReadHeifExifPayload(source.Slice((int)ext.Offset, (int)len));
        }

        ulong total = 0;
        foreach (var ext in extents)
        {
            if (ext.Length == 0 || ext.Offset > (ulong)source.Length || ext.Length > (ulong)source.Length - ext.Offset)
                return null;
            if (ext.Length > (ulong)MaxExifPayloadBytes - total) return null;
            total += ext.Length;
        }
        if (total < 8) return null;
        byte[] buffer = new byte[(int)total];
        int written = 0;
        foreach (var ext in extents)
        {
            source.Slice((int)ext.Offset, (int)ext.Length).CopyTo(buffer.AsSpan(written, (int)ext.Length));
            written += (int)ext.Length;
        }
        return ReadHeifExifPayload(buffer);
    }

    private static DateOnly? ReadExifFromStreamExtents(StreamCursor cur, Func<Stream>? reopen, ExtentRange[] extents)
    {
        ulong total = 0;
        foreach (var ext in extents)
        {
            if (ext.Offset > long.MaxValue) return null;
            ulong len = ext.Length;
            if (len == 0)
            {
                if (extents.Length != 1 || cur.KnownLength is not long knownLen || (ulong)knownLen <= ext.Offset)
                    return null;
                len = (ulong)knownLen - ext.Offset;
            }
            if (len == 0 || len > (ulong)MaxExifPayloadBytes - total) return null;
            if (cur.KnownLength is long totalLen && (ext.Offset > (ulong)totalLen || len > (ulong)totalLen - ext.Offset))
                return null;
            total += len;
        }
        if (total < 8) return null;

        byte[] buffer = new byte[(int)total];
        int written = 0;
        Stream? reopenedStream = null;
        StreamCursor active = cur;
        try
        {
            foreach (var ext in extents)
            {
                long targetOffset = (long)ext.Offset;
                int len = ext.Length == 0 ? (int)total : (int)ext.Length;
                if (active.CanSeek)
                {
                    if (!active.TrySeek(targetOffset)) return null;
                }
                else if (targetOffset >= active.Position)
                {
                    if (!active.TrySkip(targetOffset - active.Position)) return null;
                }
                else
                {
                    if (reopen == null) return null;
                    reopenedStream?.Dispose();
                    reopenedStream = reopen();
                    if (reopenedStream == null || !reopenedStream.CanRead) return null;
                    active = StreamCursor.Create(reopenedStream, reopenedStream.CanSeek ? reopenedStream.Position : null, ReadOnlySpan<byte>.Empty, 0);
                    if (!active.TrySkip(targetOffset)) return null;
                }

                if (!active.TryReadExact(buffer.AsSpan(written, len))) return null;
                written += len;
            }
        }
        finally
        {
            reopenedStream?.Dispose();
        }
        return ReadHeifExifPayload(buffer);
    }

    private static DateOnly? ReadHeifExifPayload(ReadOnlySpan<byte> item)
    {
        if (item.Length < 8) return null;
        if (HasTiffMagic(item)) return ReadTiff(item);
        if (HasExifHeader(item)) return ReadTiff(item[6..]);

        uint tiffOffset = BinaryPrimitives.ReadUInt32BigEndian(item[..4]);
        long start = 4L + tiffOffset;
        if (start > item.Length - 8) return null;
        return ReadExifOrTiff(item[(int)start..]);
    }

    private static bool TryParseMeta(
        ReadOnlySpan<byte> metaPayload,
        out List<ExifItemLocation> locations,
        out int idatOffset,
        out int idatLength,
        out bool hasIdat)
    {
        locations = [];
        idatOffset = 0;
        idatLength = 0;
        hasIdat = false;
        if (metaPayload.Length < 8) return false;

        // Standard HEIF meta is a FullBox (4-byte version/flags with version == 0 before child boxes).
        // Fall back to offset 0 to tolerate unversioned QuickTime-style meta boxes.
        if (metaPayload.Length >= 12 && metaPayload[0] == 0
            && TryParseMetaChildren(metaPayload, 4, out locations, out idatOffset, out idatLength, out hasIdat))
            return true;

        return TryParseMetaChildren(metaPayload, 0, out locations, out idatOffset, out idatLength, out hasIdat);
    }

    private static bool TryParseMetaChildren(
        ReadOnlySpan<byte> metaPayload,
        int startOffset,
        out List<ExifItemLocation> locations,
        out int idatOffset,
        out int idatLength,
        out bool hasIdat)
    {
        locations = [];
        idatOffset = 0;
        idatLength = 0;
        hasIdat = false;

        int iinfOff = 0, iinfLen = 0;
        int ilocOff = 0, ilocLen = 0;
        bool sawIinf = false, sawIloc = false;
        int pos = startOffset;
        for (int boxes = 0; boxes < MaxBoxesWalked && pos < metaPayload.Length; boxes++)
        {
            if (!TryReadBoxHeader(metaPayload, pos, out uint type, out int pOff, out int pLen, out int nextPos))
                break;
            pos = nextPos;
            switch (type)
            {
                case 0x69696E66u: // "iinf"
                    iinfOff = pOff;
                    iinfLen = pLen;
                    sawIinf = true;
                    break;
                case 0x696C6F63u: // "iloc"
                    ilocOff = pOff;
                    ilocLen = pLen;
                    sawIloc = true;
                    break;
                case 0x69646174u: // "idat" (plain Box, no version/flags)
                    idatOffset = pOff;
                    idatLength = pLen;
                    hasIdat = true;
                    break;
            }
        }
        if (!sawIinf || !sawIloc) return false;
        var exifIds = ParseExifItemIds(metaPayload.Slice(iinfOff, iinfLen));
        if (exifIds.Count == 0) return false;
        locations = ParseIlocForItems(metaPayload.Slice(ilocOff, ilocLen), exifIds);
        return locations.Count > 0;
    }

    private static List<uint> ParseExifItemIds(ReadOnlySpan<byte> iinf)
    {
        var ids = new List<uint>();
        if (iinf.Length < 6) return ids;
        byte version = iinf[0];
        uint entryCount;
        int pos;
        if (version == 0)
        {
            entryCount = BinaryPrimitives.ReadUInt16BigEndian(iinf.Slice(4, 2));
            pos = 6;
        }
        else
        {
            if (iinf.Length < 8) return ids;
            entryCount = BinaryPrimitives.ReadUInt32BigEndian(iinf.Slice(4, 4));
            pos = 8;
        }

        uint maxEntries = Math.Min(entryCount, (uint)MaxBoxesWalked);
        for (uint i = 0; i < maxEntries && pos < iinf.Length; i++)
        {
            if (!TryReadBoxHeader(iinf, pos, out uint type, out int pOff, out int pLen, out int nextPos))
                break;
            pos = nextPos;
            if (type != 0x696E6665u || pLen < 4) continue; // "infe"
            var infe = iinf.Slice(pOff, pLen);
            byte infeVersion = infe[0];
            if (infeVersion == 2)
            {
                if (infe.Length < 12) continue;
                uint itemId = BinaryPrimitives.ReadUInt16BigEndian(infe.Slice(4, 2));
                uint itemType = BinaryPrimitives.ReadUInt32BigEndian(infe.Slice(8, 4));
                if (itemType == 0x45786966u && !ids.Contains(itemId)) ids.Add(itemId); // "Exif"
            }
            else if (infeVersion == 3)
            {
                if (infe.Length < 14) continue;
                uint itemId = BinaryPrimitives.ReadUInt32BigEndian(infe.Slice(4, 4));
                uint itemType = BinaryPrimitives.ReadUInt32BigEndian(infe.Slice(10, 4));
                if (itemType == 0x45786966u && !ids.Contains(itemId)) ids.Add(itemId); // "Exif"
            }
        }
        return ids;
    }

    private static bool IsValidIlocFieldSize(int size) => size is 0 or 1 or 2 or 4 or 8;

    private static bool TryReadSizedUInt(ReadOnlySpan<byte> data, ref int pos, int size, out ulong value)
    {
        value = 0;
        if (size == 0) return true;
        if (pos > data.Length - size) return false;
        switch (size)
        {
            case 1:
                value = data[pos];
                pos += 1;
                return true;
            case 2:
                value = BinaryPrimitives.ReadUInt16BigEndian(data.Slice(pos, 2));
                pos += 2;
                return true;
            case 4:
                value = BinaryPrimitives.ReadUInt32BigEndian(data.Slice(pos, 4));
                pos += 4;
                return true;
            case 8:
                value = BinaryPrimitives.ReadUInt64BigEndian(data.Slice(pos, 8));
                pos += 8;
                return true;
            default:
                return false;
        }
    }

    private static List<ExifItemLocation> ParseIlocForItems(ReadOnlySpan<byte> iloc, List<uint> targetIds)
    {
        var found = new List<ExifItemLocation>();
        if (iloc.Length < 8) return found;
        byte version = iloc[0];
        if (version > 2) return found;
        int offsetSize = (iloc[4] >> 4) & 0x0F;
        int lengthSize = iloc[4] & 0x0F;
        int baseOffsetSize = (iloc[5] >> 4) & 0x0F;
        int indexSize = version is 1 or 2 ? (iloc[5] & 0x0F) : 0;
        if (!IsValidIlocFieldSize(offsetSize) || !IsValidIlocFieldSize(lengthSize)
            || !IsValidIlocFieldSize(baseOffsetSize) || !IsValidIlocFieldSize(indexSize))
            return found;

        int pos = 6;
        uint itemCount;
        if (version < 2)
        {
            if (pos > iloc.Length - 2) return found;
            itemCount = BinaryPrimitives.ReadUInt16BigEndian(iloc.Slice(pos, 2));
            pos += 2;
        }
        else
        {
            if (pos > iloc.Length - 4) return found;
            itemCount = BinaryPrimitives.ReadUInt32BigEndian(iloc.Slice(pos, 4));
            pos += 4;
        }

        int extentStride = indexSize + offsetSize + lengthSize;
        for (uint i = 0; i < itemCount && pos < iloc.Length; i++)
        {
            uint itemId;
            if (version < 2)
            {
                if (pos > iloc.Length - 2) break;
                itemId = BinaryPrimitives.ReadUInt16BigEndian(iloc.Slice(pos, 2));
                pos += 2;
            }
            else
            {
                if (pos > iloc.Length - 4) break;
                itemId = BinaryPrimitives.ReadUInt32BigEndian(iloc.Slice(pos, 4));
                pos += 4;
            }

            int constructionMethod = 0;
            if (version is 1 or 2)
            {
                if (pos > iloc.Length - 2) break;
                constructionMethod = BinaryPrimitives.ReadUInt16BigEndian(iloc.Slice(pos, 2)) & 0x0F;
                pos += 2;
            }

            if (pos > iloc.Length - 2) break;
            ushort dataReferenceIndex = BinaryPrimitives.ReadUInt16BigEndian(iloc.Slice(pos, 2));
            pos += 2;

            if (!TryReadSizedUInt(iloc, ref pos, baseOffsetSize, out ulong baseOffset)) break;

            if (pos > iloc.Length - 2) break;
            ushort extentCount = BinaryPrimitives.ReadUInt16BigEndian(iloc.Slice(pos, 2));
            pos += 2;

            long extentsByteLen = (long)extentCount * extentStride;
            if (extentsByteLen > iloc.Length - pos) break;

            if (!targetIds.Contains(itemId) || extentCount == 0 || extentCount > 64)
            {
                pos += (int)extentsByteLen;
                continue;
            }

            var extents = new ExtentRange[extentCount];
            ulong totalBytes = 0;
            bool valid = true;
            for (int j = 0; j < extentCount; j++)
            {
                if (indexSize > 0 && !TryReadSizedUInt(iloc, ref pos, indexSize, out _)) { valid = false; break; }
                if (!TryReadSizedUInt(iloc, ref pos, offsetSize, out ulong extOffset)) { valid = false; break; }
                if (!TryReadSizedUInt(iloc, ref pos, lengthSize, out ulong extLength)) { valid = false; break; }
                if (extOffset > ulong.MaxValue - baseOffset || extLength > (ulong)MaxExifPayloadBytes - totalBytes)
                {
                    valid = false;
                }
                else
                {
                    extents[j] = new ExtentRange(baseOffset + extOffset, extLength);
                    totalBytes += extLength;
                }
            }
            if (valid && (totalBytes >= 8 || (extentCount == 1 && extents[0].Length == 0)))
                found.Add(new ExifItemLocation(itemId, constructionMethod, dataReferenceIndex, extents));
        }

        found.Sort((a, b) => targetIds.IndexOf(a.ItemId).CompareTo(targetIds.IndexOf(b.ItemId)));
        return found;
    }

    private static int ReadUpTo(Stream stream, Span<byte> buffer)
    {
        int total = 0;
        while (total < buffer.Length)
        {
            int n = stream.Read(buffer[total..]);
            if (n <= 0) break;
            total += n;
        }
        return total;
    }

    private sealed class StreamCursor
    {
        private readonly Stream stream;
        private readonly long? seekOrigin;
        private readonly byte[] prefix;
        private int prefixPos;
        private long position;
        private byte[]? skipScratch;

        public bool CanSeek => seekOrigin.HasValue;
        public long? KnownLength { get; }
        public long Position => position;

        private StreamCursor(Stream stream, long? seekOrigin, long? knownLength, byte[] prefix, int prefixPos, long position)
        {
            this.stream = stream;
            this.seekOrigin = seekOrigin;
            KnownLength = knownLength;
            this.prefix = prefix;
            this.prefixPos = prefixPos;
            this.position = position;
        }

        public static StreamCursor Create(Stream stream, long? seekOrigin, ReadOnlySpan<byte> bufferedPrefix, int initialOffset)
        {
            if (seekOrigin is long origin && stream.CanSeek)
            {
                long knownLen = Math.Max(0, stream.Length - origin);
                stream.Position = origin + initialOffset;
                return new StreamCursor(stream, origin, knownLen, [], 0, initialOffset);
            }
            return new StreamCursor(stream, null, null, bufferedPrefix.ToArray(), initialOffset, initialOffset);
        }

        public bool TryReadByte(out byte value)
        {
            Span<byte> one = stackalloc byte[1];
            if (TryReadExact(one))
            {
                value = one[0];
                return true;
            }
            value = 0;
            return false;
        }

        public bool TryReadExact(Span<byte> destination)
        {
            int written = 0;
            if (prefixPos < prefix.Length && destination.Length > 0)
            {
                int copy = Math.Min(destination.Length, prefix.Length - prefixPos);
                prefix.AsSpan(prefixPos, copy).CopyTo(destination);
                prefixPos += copy;
                position += copy;
                written += copy;
            }
            while (written < destination.Length)
            {
                if (!CanSeek && position + (destination.Length - written) > MaxNonSeekableScanBytes)
                    return false;
                int n = stream.Read(destination[written..]);
                if (n <= 0) return false;
                written += n;
                position += n;
            }
            return true;
        }

        public bool TrySkip(long count)
        {
            if (count < 0) return false;
            if (count == 0) return true;
            if (seekOrigin is long origin && KnownLength is long knownLen)
            {
                if (count > knownLen - position) return false;
                position += count;
                stream.Position = origin + position;
                return true;
            }

            if (count > MaxNonSeekableScanBytes - position) return false;
            long remaining = count;
            if (prefixPos < prefix.Length)
            {
                int fromPrefix = (int)Math.Min(remaining, prefix.Length - prefixPos);
                prefixPos += fromPrefix;
                position += fromPrefix;
                remaining -= fromPrefix;
            }
            if (remaining > 0)
            {
                skipScratch ??= new byte[16384];
                while (remaining > 0)
                {
                    int chunk = (int)Math.Min(remaining, skipScratch.Length);
                    int n = stream.Read(skipScratch, 0, chunk);
                    if (n <= 0) return false;
                    remaining -= n;
                    position += n;
                }
            }
            return true;
        }

        public bool TrySeek(long targetOffset)
        {
            if (seekOrigin is not long origin || KnownLength is not long knownLen) return false;
            if (targetOffset < 0 || targetOffset > knownLen) return false;
            position = targetOffset;
            stream.Position = origin + targetOffset;
            return true;
        }

        public byte[]? ReadRemainingUpTo(int maxBytes)
        {
            if (!CanSeek && position > MaxNonSeekableScanBytes - maxBytes) return null;
            using var ms = new MemoryStream();
            if (prefixPos < prefix.Length)
            {
                int count = prefix.Length - prefixPos;
                if (count > maxBytes) return null;
                ms.Write(prefix, prefixPos, count);
                prefixPos = prefix.Length;
                position += count;
            }
            skipScratch ??= new byte[16384];
            while (true)
            {
                int n = stream.Read(skipScratch, 0, skipScratch.Length);
                if (n <= 0) break;
                position += n;
                if (ms.Length + n > maxBytes) return null;
                ms.Write(skipScratch, 0, n);
            }
            return ms.ToArray();
        }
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
            if (tag == 0x8769 && (type == 4 || type == 13) && items == 1)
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
