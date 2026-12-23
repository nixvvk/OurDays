using System.Buffers.Binary;
using System.IO.Compression;
using System.Text;
using OurDays.Import;
using static CheckHelpers;

// Start-date EXIF reading, 30-day overlap filtering, and HEIC/HEIF/WebP/large-APPn JPEG EXIF dates.
static class DateAndExifChecks
{
    internal static void CheckStartDate(string parentRoot)
    {
        static byte[] MakeTiff(string exifDate, bool bigEndian)
        {
            byte[] tiff = new byte[64];
            tiff[0] = (byte)(bigEndian ? 'M' : 'I');
            tiff[1] = (byte)(bigEndian ? 'M' : 'I');
            void W16(int off, ushort v) { if (bigEndian) { tiff[off] = (byte)(v >> 8); tiff[off + 1] = (byte)v; } else { tiff[off] = (byte)v; tiff[off + 1] = (byte)(v >> 8); } }
            void W32(int off, uint v) { if (bigEndian) { tiff[off] = (byte)(v >> 24); tiff[off + 1] = (byte)(v >> 16); tiff[off + 2] = (byte)(v >> 8); tiff[off + 3] = (byte)v; } else { tiff[off] = (byte)v; tiff[off + 1] = (byte)(v >> 8); tiff[off + 2] = (byte)(v >> 16); tiff[off + 3] = (byte)(v >> 24); } }
            W16(2, 42); W32(4, 8);
            W16(8, 1); W16(10, 0x8769); W16(12, 4); W32(14, 1); W32(18, 26); W32(22, 0);
            W16(26, 1); W16(28, 0x9003); W16(30, 2); W32(32, 20); W32(36, 44); W32(40, 0);
            Encoding.ASCII.GetBytes(exifDate + "\0", tiff.AsSpan(44, 20));
            return tiff;
        }

        static byte[] MakeJpegWithExif(string exifDate, bool bigEndian)
        {
            byte[] tiff = MakeTiff(exifDate, bigEndian);
            int segLen = 2 + 6 + tiff.Length;
            byte[] jpg = new byte[2 + 2 + segLen + 2];
            jpg[0] = 0xFF; jpg[1] = 0xD8; jpg[2] = 0xFF; jpg[3] = 0xE1;
            jpg[4] = (byte)(segLen >> 8); jpg[5] = (byte)segLen;
            Encoding.ASCII.GetBytes("Exif\0\0", jpg.AsSpan(6, 6));
            tiff.CopyTo(jpg, 12);
            jpg[^2] = 0xFF; jpg[^1] = 0xD9;
            return jpg;
        }

        static byte[] MakePngWithExif(string exifDate, bool bigEndian)
        {
            byte[] tiff = MakeTiff(exifDate, bigEndian);
            byte[] png = new byte[8 + 12 + tiff.Length + 12];
            new byte[] { 0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A }.CopyTo(png, 0);
            png[11] = (byte)tiff.Length;
            Encoding.ASCII.GetBytes("eXIf", png.AsSpan(12, 4));
            tiff.CopyTo(png, 16);
            int iend = 8 + 12 + tiff.Length;
            Encoding.ASCII.GetBytes("IEND", png.AsSpan(iend + 4, 4));
            return png;
        }

        Check(ExifDate.ReadBytes(MakeJpegWithExif("2026:07:15 10:20:30", true)) == new DateOnly(2026, 7, 15), "JPEG big-endian EXIF");
        Check(ExifDate.ReadBytes(MakeJpegWithExif("2025:12:01 08:00:00", false)) == new DateOnly(2025, 12, 1), "JPEG little-endian EXIF");
        Check(ExifDate.ReadBytes(MakePngWithExif("2026:08:02 18:45:00", true)) == new DateOnly(2026, 8, 2), "PNG eXIf chunk");
        Check(ExifDate.ReadBytes(Encoding.ASCII.GetBytes("not an image")) == null, "non-image returns null");

        // Short 24-byte EXIF TIFF block where DateTimeOriginal declares 60 bytes (> tiff.Length) must return null, never throw.
        byte[] shortTiff = new byte[24];
        shortTiff[0] = (byte)'M'; shortTiff[1] = (byte)'M';
        shortTiff[2] = 0; shortTiff[3] = 42;
        shortTiff[7] = 8; // IFD0 at 8
        shortTiff[8] = 0; shortTiff[9] = 1; // 1 entry
        shortTiff[10] = 0x90; shortTiff[11] = 0x03; // DateTimeOriginal
        shortTiff[12] = 0; shortTiff[13] = 2; // ASCII
        shortTiff[17] = 60; // items = 60 (> 24)
        shortTiff[21] = 22; // valOff = 22
        byte[] shortJpeg = new byte[2 + 4 + 6 + shortTiff.Length + 2];
        shortJpeg[0] = 0xFF; shortJpeg[1] = 0xD8;
        shortJpeg[2] = 0xFF; shortJpeg[3] = 0xE1;
        int shortSegLen = 2 + 6 + shortTiff.Length;
        shortJpeg[4] = (byte)(shortSegLen >> 8); shortJpeg[5] = (byte)shortSegLen;
        Encoding.ASCII.GetBytes("Exif\0\0", shortJpeg.AsSpan(6, 6));
        shortTiff.CopyTo(shortJpeg, 12);
        shortJpeg[^2] = 0xFF; shortJpeg[^1] = 0xD9;
        Check(ExifDate.ReadBytes(shortJpeg) == null, "short EXIF block returns null without throwing");
        var shortFile = Path.Combine(parentRoot, "short-exif.jpg");
        File.WriteAllBytes(shortFile, shortJpeg);
        Check(ExifDate.Read(shortFile) == null, "ExifDate.Read returns null on short EXIF file");

        var member = new Member("ivy", "Ivy", [], "person");
        var emptyAlbum = new AlbumInfo(2, "Empty", [member], 0, null);
        var populated = new AlbumInfo(2, "Populated", [member], 42, "2026-07-31");
        Check(emptyAlbum.SuggestedStartDate(hasHistory: false) == null, "empty album suggests no start date");
        Check(populated.SuggestedStartDate(hasHistory: false) == new DateOnly(2026, 7, 1), "non-empty album without history suggests 30 days earlier");
        Check(populated.SuggestedStartDate(hasHistory: true) == null, "returning PC with history does not auto-suggest");

        var folder = Path.Combine(parentRoot, "p3-dates");
        Directory.CreateDirectory(folder);
        File.WriteAllBytes(Path.Combine(folder, "old.jpg"), MakeJpegWithExif("2026:06:10 09:00:00", true));
        File.WriteAllBytes(Path.Combine(folder, "new.jpg"), MakeJpegWithExif("2026:07:15 09:00:00", true));
        File.WriteAllText(Path.Combine(folder, "nodate.jpg"), "plain-bytes");
        var lib = Library.Scan(folder, false);
        var dest = new Destination(new Uri("https://dates.test/"), populated, new Limits(true, true, true, 5000, 10, ["JPEG"]));
        var sel = new Selection(lib, dest);
        sel.SetStartDate(populated.SuggestedStartDate(hasHistory: false));
        Check(sel.StartDate == new DateOnly(2026, 7, 1) && sel.BeforeStartDate == 2, "old and undated skipped before start date");
        Check(sel.CanChoose(lib.Photos.Single(p => p.Relative == "new.jpg")), "photo after start date selectable");
        Check(!sel.CanChoose(lib.Photos.Single(p => p.Relative == "old.jpg")), "photo before start date blocked");
        Check(!sel.CanChoose(lib.Photos.Single(p => p.Relative == "nodate.jpg")), "undated photo skipped when start date is active");

        // Start date persists in StateStore and restores cleanly.
        var sdir = Path.Combine(parentRoot, "p3-state");
        var st = new StateStore(sdir);
        sel.Assign(lib.Photos.Single(p => p.Relative == "new.jpg"), [member]);
        st.Save(sel.ExportState());
        var restored = new Selection(lib, dest);
        restored.RestoreFrom(st.Load(dest.Address)!);
        Check(restored.StartDate == new DateOnly(2026, 7, 1) && restored.Count == 1, "start date persisted and restored");
    }


    internal static void CheckHeicWebpAndLargeJpegExif(string parentRoot)
    {
        static byte[] MakeExifTiff(string exifDate, bool bigEndian, ushort dateTag = 0x9003)
        {
            byte[] tiff = new byte[64];
            tiff[0] = (byte)(bigEndian ? 'M' : 'I');
            tiff[1] = (byte)(bigEndian ? 'M' : 'I');
            void W16(int off, ushort v)
            {
                if (bigEndian) BinaryPrimitives.WriteUInt16BigEndian(tiff.AsSpan(off, 2), v);
                else BinaryPrimitives.WriteUInt16LittleEndian(tiff.AsSpan(off, 2), v);
            }
            void W32(int off, uint v)
            {
                if (bigEndian) BinaryPrimitives.WriteUInt32BigEndian(tiff.AsSpan(off, 4), v);
                else BinaryPrimitives.WriteUInt32LittleEndian(tiff.AsSpan(off, 4), v);
            }
            W16(2, 42);
            W32(4, 8);
            W16(8, 1);
            W16(10, 0x8769);
            W16(12, 4);
            W32(14, 1);
            W32(18, 26);
            W32(22, 0);
            W16(26, 1);
            W16(28, dateTag);
            W16(30, 2);
            W32(32, 20);
            W32(36, 44);
            W32(40, 0);
            Encoding.ASCII.GetBytes(exifDate + "\0", tiff.AsSpan(44, 20));
            return tiff;
        }

        static byte[] Box(string fourCc, ReadOnlySpan<byte> payload, bool size64 = false, bool sizeToEof = false)
        {
            if (sizeToEof)
            {
                byte[] eofBox = new byte[8 + payload.Length];
                BinaryPrimitives.WriteUInt32BigEndian(eofBox.AsSpan(0, 4), 0);
                Encoding.ASCII.GetBytes(fourCc, eofBox.AsSpan(4, 4));
                payload.CopyTo(eofBox.AsSpan(8));
                return eofBox;
            }
            if (size64)
            {
                byte[] bigBox = new byte[16 + payload.Length];
                BinaryPrimitives.WriteUInt32BigEndian(bigBox.AsSpan(0, 4), 1);
                Encoding.ASCII.GetBytes(fourCc, bigBox.AsSpan(4, 4));
                BinaryPrimitives.WriteUInt64BigEndian(bigBox.AsSpan(8, 8), (ulong)bigBox.Length);
                payload.CopyTo(bigBox.AsSpan(16));
                return bigBox;
            }
            byte[] box = new byte[8 + payload.Length];
            BinaryPrimitives.WriteUInt32BigEndian(box.AsSpan(0, 4), (uint)box.Length);
            Encoding.ASCII.GetBytes(fourCc, box.AsSpan(4, 4));
            payload.CopyTo(box.AsSpan(8));
            return box;
        }

        static byte[] FullBox(string fourCc, byte version, uint flags24, ReadOnlySpan<byte> body, bool sizeToEof = false)
        {
            byte[] payload = new byte[4 + body.Length];
            payload[0] = version;
            payload[1] = (byte)((flags24 >> 16) & 0xFF);
            payload[2] = (byte)((flags24 >> 8) & 0xFF);
            payload[3] = (byte)(flags24 & 0xFF);
            body.CopyTo(payload.AsSpan(4));
            return Box(fourCc, payload, sizeToEof: sizeToEof);
        }

        static byte[] MakeFtyp(string major = "heic", params string[] compat)
        {
            string[] brands = compat.Length > 0 ? compat : ["mif1", "heic"];
            byte[] body = new byte[8 + brands.Length * 4];
            Encoding.ASCII.GetBytes(major, body.AsSpan(0, 4));
            for (int i = 0; i < brands.Length; i++)
                Encoding.ASCII.GetBytes(brands[i], body.AsSpan(8 + i * 4, 4));
            return Box("ftyp", body);
        }

        static byte[] MakeHeifExifItemPayload(byte[] tiff, bool includeExifPrefix)
        {
            if (includeExifPrefix)
            {
                byte[] payload = new byte[4 + 6 + tiff.Length];
                BinaryPrimitives.WriteUInt32BigEndian(payload.AsSpan(0, 4), 6);
                Encoding.ASCII.GetBytes("Exif\0\0", payload.AsSpan(4, 6));
                tiff.CopyTo(payload.AsSpan(10));
                return payload;
            }
            else
            {
                byte[] payload = new byte[4 + tiff.Length];
                BinaryPrimitives.WriteUInt32BigEndian(payload.AsSpan(0, 4), 0);
                tiff.CopyTo(payload.AsSpan(4));
                return payload;
            }
        }

        static byte[] MakeInfe(byte version, uint itemId, string itemType, uint flags = 1)
        {
            if (version == 2)
            {
                byte[] body = new byte[2 + 2 + 4 + 1];
                BinaryPrimitives.WriteUInt16BigEndian(body.AsSpan(0, 2), (ushort)itemId);
                BinaryPrimitives.WriteUInt16BigEndian(body.AsSpan(2, 2), 0);
                Encoding.ASCII.GetBytes(itemType, body.AsSpan(4, 4));
                body[8] = 0;
                return FullBox("infe", 2, flags, body);
            }
            else
            {
                byte[] body = new byte[4 + 2 + 4 + 1];
                BinaryPrimitives.WriteUInt32BigEndian(body.AsSpan(0, 4), itemId);
                BinaryPrimitives.WriteUInt16BigEndian(body.AsSpan(4, 2), 0);
                Encoding.ASCII.GetBytes(itemType, body.AsSpan(6, 4));
                body[10] = 0;
                return FullBox("infe", 3, flags, body);
            }
        }

        static byte[] MakeIinf(byte iinfVersion, params byte[][] infes)
        {
            int countLen = iinfVersion == 0 ? 2 : 4;
            int totalLen = countLen + infes.Sum(b => b.Length);
            byte[] body = new byte[totalLen];
            if (iinfVersion == 0)
                BinaryPrimitives.WriteUInt16BigEndian(body.AsSpan(0, 2), (ushort)infes.Length);
            else
                BinaryPrimitives.WriteUInt32BigEndian(body.AsSpan(0, 4), (uint)infes.Length);
            int pos = countLen;
            foreach (var infe in infes)
            {
                infe.CopyTo(body.AsSpan(pos));
                pos += infe.Length;
            }
            return FullBox("iinf", iinfVersion, 0, body);
        }

        static byte[] MakeIlocSingle(byte version, uint itemId, byte constructionMethod, uint baseOffset, params (uint Offset, uint Length)[] extents)
        {
            using var ms = new MemoryStream();
            // offset_size=4, length_size=4, base_offset_size=4, index_size=(v1/v2 ? 4 : 0)
            ms.WriteByte(0x44);
            ms.WriteByte((byte)(version is 1 or 2 ? 0x44 : 0x40));
            Span<byte> tmp = stackalloc byte[4];
            if (version < 2)
            {
                BinaryPrimitives.WriteUInt16BigEndian(tmp[..2], 1);
                ms.Write(tmp[..2]);
                BinaryPrimitives.WriteUInt16BigEndian(tmp[..2], (ushort)itemId);
                ms.Write(tmp[..2]);
            }
            else
            {
                BinaryPrimitives.WriteUInt32BigEndian(tmp, 1);
                ms.Write(tmp);
                BinaryPrimitives.WriteUInt32BigEndian(tmp, itemId);
                ms.Write(tmp);
            }
            if (version is 1 or 2)
            {
                BinaryPrimitives.WriteUInt16BigEndian(tmp[..2], constructionMethod);
                ms.Write(tmp[..2]);
            }
            BinaryPrimitives.WriteUInt16BigEndian(tmp[..2], 0); // data_reference_index = 0
            ms.Write(tmp[..2]);
            BinaryPrimitives.WriteUInt32BigEndian(tmp, baseOffset);
            ms.Write(tmp);
            BinaryPrimitives.WriteUInt16BigEndian(tmp[..2], (ushort)extents.Length);
            ms.Write(tmp[..2]);
            foreach (var (off, len) in extents)
            {
                if (version is 1 or 2)
                {
                    BinaryPrimitives.WriteUInt32BigEndian(tmp, 0); // extent_index
                    ms.Write(tmp);
                }
                BinaryPrimitives.WriteUInt32BigEndian(tmp, off);
                ms.Write(tmp);
                BinaryPrimitives.WriteUInt32BigEndian(tmp, len);
                ms.Write(tmp);
            }
            return FullBox("iloc", version, 0, ms.ToArray());
        }

        static byte[] MakeHeicCm0(string exifDate, bool bigEndian, bool includeExifPrefix, int leadingMdatPadding = 128, string brand = "heic")
        {
            byte[] ftyp = MakeFtyp(brand, "mif1", brand);
            byte[] hdlr = FullBox("hdlr", 0, 0, Encoding.ASCII.GetBytes("\0\0\0\0pict\0\0\0\0\0\0\0\0\0\0\0\0\0"));
            byte[] iinf = MakeIinf(0, MakeInfe(2, 1, "hvc1", 0), MakeInfe(2, 2, "Exif", 1));
            byte[] exifPayload = MakeHeifExifItemPayload(MakeExifTiff(exifDate, bigEndian), includeExifPrefix);

            // Compute exact file offset where Exif starts inside mdat after ftyp + meta + mdat-header + leadingMdatPadding.
            byte[] dummyIloc = MakeIlocSingle(0, 2, 0, 0, (0, (uint)exifPayload.Length));
            byte[] dummyMeta = FullBox("meta", 0, 0, [.. hdlr, .. iinf, .. dummyIloc]);
            uint exifFileOffset = (uint)(ftyp.Length + dummyMeta.Length + 8 + leadingMdatPadding);

            byte[] realIloc = MakeIlocSingle(0, 2, 0, 0, (exifFileOffset, (uint)exifPayload.Length));
            byte[] realMeta = FullBox("meta", 0, 0, [.. hdlr, .. iinf, .. realIloc]);
            byte[] mdatBody = new byte[leadingMdatPadding + exifPayload.Length + 32];
            exifPayload.CopyTo(mdatBody.AsSpan(leadingMdatPadding));
            byte[] mdat = Box("mdat", mdatBody);
            return [.. ftyp, .. realMeta, .. mdat];
        }

        static byte[] MakeHeicCm1Idat(string exifDate, bool bigEndian, bool includeExifPrefix, bool unversionedMeta = false, ushort dateTag = 0x9003, string brand = "mif1")
        {
            byte[] ftyp = MakeFtyp(brand, "mif1", "heic", "heix", "msf1", "avif");
            byte[] exifPayload = MakeHeifExifItemPayload(MakeExifTiff(exifDate, bigEndian, dateTag), includeExifPrefix);
            const int idatPrefix = 19;
            byte[] idatBody = new byte[idatPrefix + exifPayload.Length + 8];
            exifPayload.CopyTo(idatBody.AsSpan(idatPrefix));
            byte[] idat = Box("idat", idatBody);
            byte[] iinf = MakeIinf(0, MakeInfe(2, 10, "Exif", 1));
            // Put iloc BEFORE iinf and use base_offset=10 + extent_offset=9 = 19 inside idat.
            byte[] iloc = MakeIlocSingle(1, 10, 1, 10, (9, (uint)exifPayload.Length));
            byte[] children = [.. iloc, .. iinf, .. idat];
            byte[] meta = unversionedMeta ? Box("meta", children) : FullBox("meta", 0, 0, children);
            byte[] mdat = Box("mdat", new byte[64]);
            return [.. ftyp, .. meta, .. mdat];
        }

        static byte[] MakeWebp(string exifDate, bool bigEndian, bool includeExifPrefix, int oddVp8Size)
        {
            byte[] tiff = MakeExifTiff(exifDate, bigEndian);
            byte[] exifPayload = includeExifPrefix ? [.. Encoding.ASCII.GetBytes("Exif\0\0"), .. tiff] : tiff;
            using var ms = new MemoryStream();
            Span<byte> u32 = stackalloc byte[4];
            ms.Write("WEBP"u8);

            // Preceding VP8L chunk with odd byte count -> must be followed by 1 even-padding byte in RIFF.
            ms.Write("VP8L"u8);
            BinaryPrimitives.WriteUInt32LittleEndian(u32, (uint)oddVp8Size);
            ms.Write(u32);
            ms.Write(new byte[oddVp8Size]);
            if ((oddVp8Size & 1) == 1) ms.WriteByte(0);

            // EXIF chunk.
            ms.Write("EXIF"u8);
            BinaryPrimitives.WriteUInt32LittleEndian(u32, (uint)exifPayload.Length);
            ms.Write(u32);
            ms.Write(exifPayload);
            if ((exifPayload.Length & 1) == 1) ms.WriteByte(0);

            byte[] riffBody = ms.ToArray();
            byte[] webp = new byte[8 + riffBody.Length];
            Encoding.ASCII.GetBytes("RIFF", webp.AsSpan(0, 4));
            BinaryPrimitives.WriteUInt32LittleEndian(webp.AsSpan(4, 4), (uint)riffBody.Length);
            riffBody.CopyTo(webp.AsSpan(8));
            return webp;
        }

        static byte[] MakeJpegWithLargeLeadingSegments(string exifDate, bool bigEndian, byte leadingMarker, ReadOnlySpan<byte> segmentHeader, int totalLeadingBytes)
        {
            using var ms = new MemoryStream();
            ms.Write([0xFF, 0xD8]);
            int remaining = totalLeadingBytes;
            int chunkSeq = 0;
            while (remaining > 0)
            {
                int bodyBytes = Math.Min(remaining, 41_000);
                remaining -= bodyBytes;
                chunkSeq++;
                int segLen = 2 + segmentHeader.Length + bodyBytes;
                ms.Write([0xFF, leadingMarker, (byte)(segLen >> 8), (byte)segLen]);
                ms.Write(segmentHeader);
                byte[] filler = new byte[bodyBytes];
                filler[0] = (byte)chunkSeq;
                ms.Write(filler);
            }
            byte[] tiff = MakeExifTiff(exifDate, bigEndian);
            int exifSegLen = 2 + 6 + tiff.Length;
            ms.Write([0xFF, 0xE1, (byte)(exifSegLen >> 8), (byte)exifSegLen]);
            ms.Write("Exif\0\0"u8);
            ms.Write(tiff);
            ms.Write([0xFF, 0xDA, 0x00, 0x08, 0x01, 0x01, 0x00, 0x00, 0x3F, 0x00, 0x00, 0xFF, 0xD9]);
            return ms.ToArray();
        }

        void VerifyAllReaders(string name, byte[] bytes, DateOnly? expected)
        {
            Check(ExifDate.ReadBytes(bytes) == expected, $"{name}: ReadBytes expected {expected}, got {ExifDate.ReadBytes(bytes)}");
            using (var mem = new MemoryStream(bytes, writable: false))
                Check(ExifDate.Read(mem) == expected, $"{name}: Read(MemoryStream) expected {expected}");
            using (var nonSeek = new NonSeekableReadStream(bytes, maxChunk: 97))
                Check(ExifDate.Read(nonSeek) == expected, $"{name}: Read(non-seekable Stream) expected {expected}");
            string filePath = Path.Combine(parentRoot, "w6-" + name.Replace(' ', '-') + ".bin");
            File.WriteAllBytes(filePath, bytes);
            Check(ExifDate.Read(filePath) == expected, $"{name}: Read(path) expected {expected}");
        }

        // 1. Valid ISO-BMFF (.heic/.heif/.avif): construction_method 0 & 1, BE & LE, with & without "Exif\0\0", >64 KB mdat offset, mdat-before-meta, multi-extent.
        VerifyAllReaders("heic-cm0-be-prefix", MakeHeicCm0("2026:07:18 14:22:09", bigEndian: true, includeExifPrefix: true, leadingMdatPadding: 256), new DateOnly(2026, 7, 18));
        VerifyAllReaders("heic-cm0-le-noprefix-75kb", MakeHeicCm0("2026:07:19 08:15:00", bigEndian: false, includeExifPrefix: false, leadingMdatPadding: 76_800), new DateOnly(2026, 7, 19));
        VerifyAllReaders("heic-cm1-idat-be-prefix", MakeHeicCm1Idat("2026:07:20 19:30:00", bigEndian: true, includeExifPrefix: true), new DateOnly(2026, 7, 20));
        VerifyAllReaders("heic-cm1-idat-le-noprefix", MakeHeicCm1Idat("2026:07:21 07:05:00", bigEndian: false, includeExifPrefix: false), new DateOnly(2026, 7, 21));
        VerifyAllReaders("heic-cm1-digitized-unversioned-meta", MakeHeicCm1Idat("2026:07:22 11:11:11", bigEndian: true, includeExifPrefix: true, unversionedMeta: true, dateTag: 0x9004, brand: "avif"), new DateOnly(2026, 7, 22));

        // ISO-BMFF with 64-bit size==1 mdat BEFORE size==0 EOF meta, iinf v1 + infe v3 + iloc v2 (32-bit item_ID) + 2 non-contiguous extents!
        {
            byte[] ftyp = MakeFtyp("heic", "mif1", "heic");
            byte[] fullExif = MakeHeifExifItemPayload(MakeExifTiff("2026:07:26 16:40:00", bigEndian: false), includeExifPrefix: true);
            int split = 18;
            byte[] partA = fullExif[..split];
            byte[] partB = fullExif[split..];
            byte[] mdatBody = new byte[40 + partA.Length + 25 + partB.Length + 16];
            partA.CopyTo(mdatBody.AsSpan(40));
            int partBInMdat = 40 + partA.Length + 25;
            partB.CopyTo(mdatBody.AsSpan(partBInMdat));
            byte[] mdat64 = Box("mdat", mdatBody, size64: true); // 16-byte box header
            uint baseOff = (uint)(ftyp.Length + 16);
            byte[] iinf = MakeIinf(1, MakeInfe(3, 0x0001_0005u, "Exif", flags: 1));
            byte[] iloc = MakeIlocSingle(2, 0x0001_0005u, 0, baseOff, (40u, (uint)partA.Length), ((uint)partBInMdat, (uint)partB.Length));
            byte[] metaEof = FullBox("meta", 0, 0, [.. iinf, .. iloc], sizeToEof: true);
            byte[] mdatFirstHeic = [.. ftyp, .. mdat64, .. metaEof];

            Check(ExifDate.ReadBytes(mdatFirstHeic) == new DateOnly(2026, 7, 26), "heic mdat-before-meta 64-bit box + multi-extent ReadBytes");
            string mdatFirstPath = Path.Combine(parentRoot, "w6-mdat-first.heic");
            File.WriteAllBytes(mdatFirstPath, mdatFirstHeic);
            Check(ExifDate.Read(mdatFirstPath) == new DateOnly(2026, 7, 26), "heic mdat-before-meta 64-bit box + multi-extent Read(path)");
        }

        // 2. Malformed / truncated / overflow ISO-BMFF buffers never throw and return null.
        byte[][] malformedHeics =
        [
            Encoding.ASCII.GetBytes("short"),
            [0, 0, 0, 12, (byte)'f', (byte)'t', (byte)'y', (byte)'p', (byte)'h', (byte)'e', (byte)'i', (byte)'c'], // ftyp size32 < 16
            [0, 0, 0, 1, (byte)'f', (byte)'t', (byte)'y', (byte)'p', 0, 0, 0, 0, 0, 0, 0, 12, 0, 0, 0, 0], // size==1 with size64 < 24
            [0, 0, 0, 1, (byte)'f', (byte)'t', (byte)'y', (byte)'p', 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF], // size64 overflow
            // Valid ftyp + meta whose iloc points past EOF:
            [.. MakeFtyp(), .. FullBox("meta", 0, 0, [.. MakeIinf(0, MakeInfe(2, 1, "Exif")), .. MakeIlocSingle(0, 1, 0, 0x7FFF_0000u, (0x7FFF_0000u, 64))])],
            // Valid ftyp + meta whose iloc uses construction_method=1 without an idat box:
            [.. MakeFtyp(), .. FullBox("meta", 0, 0, [.. MakeIinf(0, MakeInfe(2, 1, "Exif")), .. MakeIlocSingle(1, 1, 1, 0, (0, 64))])],
            // Valid ftyp + meta whose iloc has 64-bit base_offset + extent_offset ulong overflow:
            MakeOverflow64IlocHeic(MakeFtyp(), MakeIinf(0, MakeInfe(2, 1, "Exif"))),
            // Valid ftyp + meta whose Exif payload has out-of-bounds exif_tiff_header_offset:
            MakeBadTiffOffsetHeic(MakeFtyp())
        ];
        for (int i = 0; i < malformedHeics.Length; i++)
            VerifyAllReaders($"malformed-heic-{i}", malformedHeics[i], null);

        static byte[] MakeOverflow64IlocHeic(byte[] ftyp, byte[] iinf)
        {
            byte[] ilocBody = new byte[2 + 2 + 2 + 2 + 2 + 8 + 2 + 8 + 4];
            ilocBody[0] = 0x84; // offset_size=8, length_size=4
            ilocBody[1] = 0x80; // base_offset_size=8, index_size=0
            BinaryPrimitives.WriteUInt16BigEndian(ilocBody.AsSpan(2, 2), 1); // item_count = 1
            BinaryPrimitives.WriteUInt16BigEndian(ilocBody.AsSpan(4, 2), 1); // item_ID = 1
            BinaryPrimitives.WriteUInt16BigEndian(ilocBody.AsSpan(6, 2), 0); // construction_method = 0
            BinaryPrimitives.WriteUInt16BigEndian(ilocBody.AsSpan(8, 2), 0); // data_ref = 0
            BinaryPrimitives.WriteUInt64BigEndian(ilocBody.AsSpan(10, 8), ulong.MaxValue - 5); // base_offset
            BinaryPrimitives.WriteUInt16BigEndian(ilocBody.AsSpan(18, 2), 1); // extent_count = 1
            BinaryPrimitives.WriteUInt64BigEndian(ilocBody.AsSpan(20, 8), 32); // extent_offset -> overflows ulong!
            BinaryPrimitives.WriteUInt32BigEndian(ilocBody.AsSpan(28, 4), 64); // extent_length
            return [.. ftyp, .. FullBox("meta", 1, 0, [.. iinf, .. FullBox("iloc", 1, 0, ilocBody)])];
        }

        static byte[] MakeBadTiffOffsetHeic(byte[] ftyp)
        {
            byte[] badPayload = new byte[32];
            BinaryPrimitives.WriteUInt32BigEndian(badPayload.AsSpan(0, 4), 0x7FFF_FFF0u);
            byte[] idat = Box("idat", badPayload);
            byte[] iinf = MakeIinf(0, MakeInfe(2, 1, "Exif"));
            byte[] iloc = MakeIlocSingle(1, 1, 1, 0, (0, (uint)badPayload.Length));
            return [.. ftyp, .. FullBox("meta", 0, 0, [.. iinf, .. iloc, .. idat])];
        }

        // 3. Valid & malformed WebP (RIFF....WEBP with odd-sized preceding chunk padding, >64 KB preceding chunk, with & without "Exif\0\0").
        VerifyAllReaders("webp-le-noprefix-odd-pad", MakeWebp("2026:07:23 09:45:00", bigEndian: false, includeExifPrefix: false, oddVp8Size: 13), new DateOnly(2026, 7, 23));
        VerifyAllReaders("webp-be-prefix-75kb-odd", MakeWebp("2026:07:24 21:10:00", bigEndian: true, includeExifPrefix: true, oddVp8Size: 76_801), new DateOnly(2026, 7, 24));
        VerifyAllReaders("webp-malformed-riff-size", [.. "RIFF"u8, 2, 0, 0, 0, .. "WEBPEXIF"u8], null);
        VerifyAllReaders("webp-truncated-exif-chunk", [.. "RIFF"u8, 40, 0, 0, 0, .. "WEBPEXIF"u8, 200, 0, 0, 0, 1, 2, 3, 4], null);
        VerifyAllReaders("riff-wave-not-webp", [.. "RIFF"u8, 16, 0, 0, 0, .. "WAVEfmt "u8, 4, 0, 0, 0, 0, 0, 0, 0], null);

        // 4. JPEG with 80+ KB APP2 ICC profile (and 72 KB XMP APP1) before APP1 EXIF.
        byte[] jpeg82kIcc = MakeJpegWithLargeLeadingSegments("2026:07:25 12:34:56", bigEndian: true, 0xE2, "ICC_PROFILE\0\x01\x02"u8, 82_000);
        byte[] jpeg72kXmp = MakeJpegWithLargeLeadingSegments("2026:07:27 17:00:00", bigEndian: false, 0xE1, "http://ns.adobe.com/xap/1.0/\0"u8, 72_000);
        VerifyAllReaders("jpeg-82kb-app2-icc", jpeg82kIcc, new DateOnly(2026, 7, 25));
        VerifyAllReaders("jpeg-72kb-app1-xmp", jpeg72kXmp, new DateOnly(2026, 7, 27));

        // 5. Windows folder scan with auto StartDate active: .heic/.heif/.webp/large-ICC .jpg on/after StartDate MUST be included!
        var member = new Member("ivy", "Ivy", ["Ivy"], "person");
        var albumInfo = new AlbumInfo(2, "Paper Coast", [member], Photos: 42, Newest: "2026-07-31");
        var limits = new Limits(true, true, true, 10_000_000, 50, ["JPEG", "PNG", "HEIC", "HEIF", "WebP"]);
        var dest = new Destination(new Uri("https://heic-dates.home.test/"), albumInfo, limits);
        var startDay = albumInfo.SuggestedStartDate(hasHistory: false);
        Check(startDay == new DateOnly(2026, 7, 1), "expected 2026-07-01 suggested start date");

        var folderDir = Path.Combine(parentRoot, "w6-iphone-folder");
        Directory.CreateDirectory(folderDir);
        File.WriteAllBytes(Path.Combine(folderDir, "IMG_0001.HEIC"), MakeHeicCm0("2026:07:18 14:22:09", bigEndian: true, includeExifPrefix: true, leadingMdatPadding: 75_000));
        File.WriteAllBytes(Path.Combine(folderDir, "IMG_0002.heif"), MakeHeicCm1Idat("2026:07:20 19:30:00", bigEndian: false, includeExifPrefix: false));
        File.WriteAllBytes(Path.Combine(folderDir, "IMG_0003.webp"), MakeWebp("2026:07:23 09:45:00", bigEndian: true, includeExifPrefix: true, oddVp8Size: 70_001));
        File.WriteAllBytes(Path.Combine(folderDir, "IMG_0004.jpg"), jpeg82kIcc);
        File.WriteAllBytes(Path.Combine(folderDir, "IMG_OLD.HEIC"), MakeHeicCm0("2026:05:10 10:00:00", bigEndian: true, includeExifPrefix: true));
        File.WriteAllBytes(Path.Combine(folderDir, "IMG_NODATE.HEIC"), [.. MakeFtyp(), .. Box("mdat", new byte[32])]);

        var folderLib = Library.Scan(folderDir, takeout: false);
        Check(folderLib.Photos.Count == 6, $"expected 6 folder photos, got {folderLib.Photos.Count}");
        var folderSel = new Selection(folderLib, dest);
        folderSel.SetStartDate(startDay);
        Check(folderSel.BeforeStartDate == 2, $"expected 2 photos (old + undated) skipped by StartDate, got {folderSel.BeforeStartDate}");
        foreach (string included in new[] { "IMG_0001.HEIC", "IMG_0002.heif", "IMG_0003.webp", "IMG_0004.jpg" })
        {
            var p = folderLib.Photos.Single(x => x.Relative == included);
            Check(folderSel.CanChoose(p), $"folder StartDate must INCLUDE {included} (ExifDay={p.ExifDay})");
            folderSel.Assign(p, [member]);
        }
        Check(folderSel.Count == 4, $"expected all 4 on/after-StartDate photos selected, got {folderSel.Count}");
        Check(!folderSel.CanChoose(folderLib.Photos.Single(x => x.Relative == "IMG_OLD.HEIC")), "old .HEIC before StartDate skipped");
        Check(!folderSel.CanChoose(folderLib.Photos.Single(x => x.Relative == "IMG_NODATE.HEIC")), "undated .HEIC skipped when StartDate active");

        // 6. Takeout ZIP scan with StartDate active (JSON sidecars have people labels only, no photoTakenTime -> relies on embedded EXIF!).
        var zipDir = Path.Combine(parentRoot, "w6-takeout-heic-zip");
        Directory.CreateDirectory(zipDir);
        var zipStamp = new DateTimeOffset(2026, 8, 1, 12, 0, 0, TimeSpan.Zero);
        static void AddZipBytes(ZipArchive z, string entryPath, byte[] bytes, DateTimeOffset when)
        {
            var e = z.CreateEntry(entryPath, CompressionLevel.Fastest);
            e.LastWriteTime = when;
            using var s = e.Open();
            s.Write(bytes, 0, bytes.Length);
        }
        const string PeopleOnlyJson = """{"people":[{"name":"Ivy"}]}""";
        byte[] peopleJsonBytes = Encoding.UTF8.GetBytes(PeopleOnlyJson);
        using (var z = ZipFile.Open(Path.Combine(zipDir, "takeout-20260801T000000Z-001.zip"), ZipArchiveMode.Create))
        {
            AddZipBytes(z, "Takeout/Google Photos/Photos from 2026/shot1.heic",
                MakeHeicCm0("2026:07:19 08:15:00", bigEndian: false, includeExifPrefix: false, leadingMdatPadding: 76_800), zipStamp);
            AddZipBytes(z, "Takeout/Google Photos/Photos from 2026/shot1.heic.json", peopleJsonBytes, zipStamp);

            AddZipBytes(z, "Takeout/Google Photos/Photos from 2026/shot2.heic",
                MakeHeicCm1Idat("2026:07:20 19:30:00", bigEndian: true, includeExifPrefix: true), zipStamp);
            AddZipBytes(z, "Takeout/Google Photos/Photos from 2026/shot2.heic.json", peopleJsonBytes, zipStamp);

            AddZipBytes(z, "Takeout/Google Photos/Photos from 2026/shot3.webp",
                MakeWebp("2026:07:24 21:10:00", bigEndian: true, includeExifPrefix: true, oddVp8Size: 76_801), zipStamp);
            AddZipBytes(z, "Takeout/Google Photos/Photos from 2026/shot3.webp.json", peopleJsonBytes, zipStamp);

            AddZipBytes(z, "Takeout/Google Photos/Photos from 2026/shot4.jpg", jpeg82kIcc, zipStamp);
            AddZipBytes(z, "Takeout/Google Photos/Photos from 2026/shot4.jpg.json", peopleJsonBytes, zipStamp);

            AddZipBytes(z, "Takeout/Google Photos/Photos from 2025/old.heic",
                MakeHeicCm0("2025:04:12 10:00:00", bigEndian: true, includeExifPrefix: true), zipStamp);
            AddZipBytes(z, "Takeout/Google Photos/Photos from 2025/old.heic.json", peopleJsonBytes, zipStamp);
        }

        var zipLib = Library.Scan(zipDir, takeout: true);
        try
        {
            Check(zipLib.Photos.Count == 5, $"expected 5 Takeout ZIP photos, got {zipLib.Photos.Count}");
            var zipSel = new Selection(zipLib, dest);
            zipSel.SetStartDate(startDay);
            zipSel.Rules["Ivy"].Include = member;
            zipSel.ApplyRules();
            Check(zipSel.Count == 4 && zipSel.BeforeStartDate == 1,
                $"Takeout ZIP StartDate must include all 4 July .heic/.webp/large-.jpg photos (got Count={zipSel.Count}, BeforeStartDate={zipSel.BeforeStartDate})");
        }
        finally
        {
            zipLib.ReleaseArchives();
        }
    }

}
