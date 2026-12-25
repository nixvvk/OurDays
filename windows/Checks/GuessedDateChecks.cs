using System.Globalization;
using System.IO.Compression;
using System.Net;
using System.Text;
using System.Text.Json;
using OurDays.Import;
using static CheckHelpers;

// Guessed-date X-File-Time header for unlabelled photos without camera EXIF dates.
static class GuessedDateChecks
{
    private static byte[] MakeJpegWithExif(string exifDate)
    {
        byte[] tiff = new byte[64];
        tiff[0] = (byte)'M'; tiff[1] = (byte)'M';
        void W16(int off, ushort v) { tiff[off] = (byte)(v >> 8); tiff[off + 1] = (byte)v; }
        void W32(int off, uint v) { tiff[off] = (byte)(v >> 24); tiff[off + 1] = (byte)(v >> 16); tiff[off + 2] = (byte)(v >> 8); tiff[off + 3] = (byte)v; }
        W16(2, 42); W32(4, 8);
        W16(8, 1); W16(10, 0x8769); W16(12, 4); W32(14, 1); W32(18, 26); W32(22, 0);
        W16(26, 1); W16(28, 0x9003); W16(30, 2); W32(32, 20); W32(36, 44); W32(40, 0);
        Encoding.ASCII.GetBytes(exifDate + "\0", tiff.AsSpan(44, 20));
        int segLen = 2 + 6 + tiff.Length;
        byte[] jpg = new byte[2 + 2 + segLen + 2];
        jpg[0] = 0xFF; jpg[1] = 0xD8; jpg[2] = 0xFF; jpg[3] = 0xE1;
        jpg[4] = (byte)(segLen >> 8); jpg[5] = (byte)segLen;
        Encoding.ASCII.GetBytes("Exif\0\0", jpg.AsSpan(6, 6));
        tiff.CopyTo(jpg, 12);
        jpg[^2] = 0xFF; jpg[^1] = 0xD9;
        return jpg;
    }

    private static byte[] MakePlainJpeg(byte tag) => [0xFF, 0xD8, 0xFF, 0xFE, 0x00, 0x04, tag, 0x01, 0xFF, 0xD9];

    private sealed class CapturingAlbum(bool advertisesFileTime, bool supportsScans = false) : HttpMessageHandler
    {
        public readonly Dictionary<string, (string? TakenAt, string? FileTime)> HeadersById = new(StringComparer.Ordinal);
        private readonly HashSet<string> received = new(StringComparer.Ordinal);
        private bool published;

        private static HttpResponseMessage Reply(object body, int code = 200) =>
            new((HttpStatusCode)code) { Content = new StringContent(JsonSerializer.Serialize(body), Encoding.UTF8, "application/json") };

        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken stop)
        {
            string path = request.RequestUri!.AbsolutePath;
            if (path == "/api/import/info")
            {
                var info = new Dictionary<string, object?>
                {
                    ["contract"] = 2,
                    ["album"] = "Guessed Dates",
                    ["members"] = new[] { new { id = "sky", name = "Sky", aliases = new[] { "Sky" }, kind = "person", group = "family" } },
                    ["unlabelledImport"] = true,
                    ["scans"] = supportsScans
                };
                if (advertisesFileTime) info["fileTime"] = true;
                return Reply(info);
            }
            if (path == "/api/uploads/status")
                return Reply(new Limits(true, true, true, 10_000_000, 100, ["JPEG"]));
            if (path == "/api/import/known")
                return Reply(new { known = Array.Empty<string>() });
            if (path == "/api/import/batches")
            {
                received.Clear();
                published = false;
                return Reply(new { id = "0123456789abcdef0123456789abcdef" }, 201);
            }
            if (path.EndsWith("/files", StringComparison.Ordinal))
            {
                var h = request.Content!.Headers;
                string id = h.GetValues("X-Upload-Id").Single();
                string? taken = h.TryGetValues("X-Taken-At", out var tv) ? tv.SingleOrDefault() : null;
                string? fileTime = h.TryGetValues("X-File-Time", out var fv) ? fv.SingleOrDefault() : null;
                _ = await request.Content.ReadAsByteArrayAsync(stop);
                HeadersById[id] = (taken, fileTime);
                received.Add(id);
                return Reply(new { id }, 202);
            }
            if (path.EndsWith("/finish", StringComparison.Ordinal))
            {
                published = true;
                return Reply(new { added = 0, alreadyInAlbum = 0, waiting = received.Count, failed = 0 });
            }
            return Reply(new
            {
                published,
                files = received.Select(id => new { id, status = "ready" }).ToArray()
            });
        }
    }

    internal static async Task Run(string parentRoot)
    {
        string root = Path.Combine(parentRoot, "guessed-dates-checks");
        Directory.CreateDirectory(root);
        await CheckTakeout(root);
        await CheckPhotoFolder(root);
    }

    private static async Task CheckTakeout(string root)
    {
        string dir = Path.Combine(root, "takeout", "Takeout", "Google Photos", "Photos from 2026");
        Directory.CreateDirectory(dir);
        // 1) photoTakenTime == creationTime, no EXIF, nameless -> X-File-Time on new album.
        File.WriteAllBytes(Path.Combine(dir, "guess.jpg"), MakePlainJpeg(1));
        File.WriteAllText(Path.Combine(dir, "guess.jpg.json"),
            """{"title":"guess.jpg","photoTakenTime":{"timestamp":"1777800000"},"creationTime":{"timestamp":"1777800000"}}""");
        // 2) photoTakenTime != creationTime, no EXIF, nameless -> X-Taken-At.
        File.WriteAllBytes(Path.Combine(dir, "real.jpg"), MakePlainJpeg(2));
        File.WriteAllText(Path.Combine(dir, "real.jpg.json"),
            """{"title":"real.jpg","photoTakenTime":{"timestamp":"1704151800"},"creationTime":{"timestamp":"1777800000"}}""");
        // 3) photoTakenTime == creationTime, WITH EXIF, nameless -> X-Taken-At.
        File.WriteAllBytes(Path.Combine(dir, "exif.jpg"), MakeJpegWithExif("2026:05:03 12:00:00"));
        File.WriteAllText(Path.Combine(dir, "exif.jpg.json"),
            """{"title":"exif.jpg","photoTakenTime":{"timestamp":"1777800000"},"creationTime":{"timestamp":"1777800000"}}""");
        // 4) photoTakenTime == creationTime, no EXIF, WITH library label -> X-Taken-At (named photo stays on today's rule).
        File.WriteAllBytes(Path.Combine(dir, "named.jpg"), MakePlainJpeg(4));
        File.WriteAllText(Path.Combine(dir, "named.jpg.json"),
            """{"title":"named.jpg","people":[{"name":"Sky"}],"photoTakenTime":{"timestamp":"1777800000"},"creationTime":{"timestamp":"1777800000"}}""");

        // Also package a Takeout ZIP to verify ZIP scanning sets GuessedDate the same way.
        string zipDir = Path.Combine(root, "takeout-zip");
        Directory.CreateDirectory(zipDir);
        string zipPath = Path.Combine(zipDir, "takeout-20260503T120000Z-001.zip");
        using (var zip = ZipFile.Open(zipPath, ZipArchiveMode.Create))
        {
            foreach (string file in Directory.GetFiles(dir))
            {
                string entryName = "Takeout/Google Photos/Photos from 2026/" + Path.GetFileName(file);
                using var stream = zip.CreateEntry(entryName).Open();
                byte[] bytes = File.ReadAllBytes(file);
                stream.Write(bytes, 0, bytes.Length);
            }
        }

        async Task VerifySource(string sourcePath, bool advertisesFileTime, bool useSendWithState)
        {
            var lib = Library.Scan(sourcePath, takeout: true);
            try
            {
                var album = new CapturingAlbum(advertisesFileTime);
                using var client = new AlbumClient(album, retryDelay: TimeSpan.Zero);
                var dest = await client.Connect("https://guessed.test/");
                var sel = new Selection(lib, dest);
                sel.SetTimeZone(Pacific);
                sel.Rules["Sky"].Include = dest.Info.Members[0];
                sel.SetIncludeUnlabelled(true);
                sel.ApplyRules();
                Check(sel.Count == 4, $"expected 4 Takeout photos, got {sel.Count}");
                string localKey = $"gd-{advertisesFileTime}-{useSendWithState}";
                if (useSendWithState)
                {
                    var store = new StateStore(Path.Combine(root, $"state-{localKey}-{Guid.NewGuid():N}"));
                    await client.SendWithState(sel, localKey, store, null, default);
                }
                else
                {
                    await client.Send(sel, localKey, null, default);
                }

                string IdOf(string fileName)
                {
                    var p = lib.Photos.Single(x => x.Relative.EndsWith(fileName, StringComparison.OrdinalIgnoreCase));
                    return Library.Digest(lib.LibraryId(localKey) + "\n" + p.Relative);
                }

                var g = album.HeadersById[IdOf("guess.jpg")];
                var r = album.HeadersById[IdOf("real.jpg")];
                var e = album.HeadersById[IdOf("exif.jpg")];
                var n = album.HeadersById[IdOf("named.jpg")];

                if (advertisesFileTime)
                {
                    Check(g.FileTime != null && g.FileTime.EndsWith("-07:00", StringComparison.Ordinal) && g.TakenAt == null,
                        $"Takeout guessed date must send X-File-Time only (got fileTime={g.FileTime}, taken={g.TakenAt})");
                }
                else
                {
                    Check(g.TakenAt != null && g.FileTime == null,
                        $"Old album must receive X-Taken-At (got fileTime={g.FileTime}, taken={g.TakenAt})");
                }
                Check(r.TakenAt != null && r.FileTime == null, "Takeout edited date must send X-Taken-At");
                Check(e.TakenAt != null && e.FileTime == null, "Takeout EXIF photo must send X-Taken-At");
                Check(n.TakenAt != null && n.FileTime == null, "Takeout named photo must stay on X-Taken-At");
            }
            finally
            {
                lib.ReleaseArchives();
            }
        }

        await VerifySource(Path.Combine(root, "takeout"), advertisesFileTime: true, useSendWithState: true);
        await VerifySource(Path.Combine(root, "takeout"), advertisesFileTime: false, useSendWithState: false);
        await VerifySource(zipDir, advertisesFileTime: true, useSendWithState: true);
    }

    private static async Task CheckPhotoFolder(string root)
    {
        string folder = Path.Combine(root, "folder");
        Directory.CreateDirectory(folder);
        var savedUtc = new DateTime(2026, 5, 3, 12, 0, 0, DateTimeKind.Utc);
        string guessPath = Path.Combine(folder, "messenger.jpg");
        string manualPath = Path.Combine(folder, "manual-day.jpg");
        string namedPath = Path.Combine(folder, "tagged.jpg");
        string exifPath = Path.Combine(folder, "camera.jpg");
        File.WriteAllBytes(guessPath, MakePlainJpeg(10));
        File.WriteAllBytes(manualPath, MakePlainJpeg(11));
        File.WriteAllBytes(namedPath, MakePlainJpeg(12));
        File.WriteAllBytes(exifPath, MakeJpegWithExif("2025:08:10 09:30:00"));
        foreach (string p in new[] { guessPath, manualPath, namedPath })
            File.SetLastWriteTimeUtc(p, savedUtc);

        string expectedFileTime = TimeZoneInfo.ConvertTime(new DateTimeOffset(savedUtc), TimeZoneInfo.Local)
            .ToString("yyyy-MM-dd'T'HH:mm:sszzz", CultureInfo.InvariantCulture);

        var lib = Library.Scan(folder, takeout: false);
        string IdOf(string localKey, string name) =>
            Library.Digest(lib.LibraryId(localKey) + "\n" + lib.Photos.Single(x => x.Relative == name).Relative);

        // New album: nameless dateless sends mtime as X-File-Time; manual fallback sends X-Taken-At;
        // manually tagged member (!Recognize) and EXIF photo never send X-File-Time.
        {
            var album = new CapturingAlbum(advertisesFileTime: true);
            using var client = new AlbumClient(album, retryDelay: TimeSpan.Zero);
            var dest = await client.Connect("https://folder-modern.test/");
            var sel = new Selection(lib, dest);
            sel.SetIncludeUnlabelled(true);
            sel.ApplyRules();
            sel.AssignUnlabelled(lib.Photos.Single(p => p.Relative == "manual-day.jpg"), new DateOnly(2024, 5, 1));
            sel.Assign(lib.Photos.Single(p => p.Relative == "tagged.jpg"), [dest.Info.Members[0]]);
            var store = new StateStore(Path.Combine(root, "folder-modern-state"));
            await client.SendWithState(sel, "f-modern", store, null, default);

            var g = album.HeadersById[IdOf("f-modern", "messenger.jpg")];
            var m = album.HeadersById[IdOf("f-modern", "manual-day.jpg")];
            var n = album.HeadersById[IdOf("f-modern", "tagged.jpg")];
            var e = album.HeadersById[IdOf("f-modern", "camera.jpg")];
            Check(g.FileTime == expectedFileTime && g.TakenAt == null,
                $"Folder dateless photo must send mtime as X-File-Time (got {g.FileTime}, taken={g.TakenAt})");
            Check(m.TakenAt == "2024-05-01T12:00:00" && m.FileTime == null, "Manual fallback day must send X-Taken-At");
            Check(n.FileTime == null && n.TakenAt == null, "Tagged folder photo must not send X-File-Time");
            Check(e.FileTime == null && e.TakenAt == null, "EXIF folder photo must not send X-File-Time");
        }

        // Old album (no fileTime): dateless folder photo sends neither header.
        {
            var album = new CapturingAlbum(advertisesFileTime: false);
            using var client = new AlbumClient(album, retryDelay: TimeSpan.Zero);
            var dest = await client.Connect("https://folder-legacy.test/");
            var sel = new Selection(lib, dest);
            sel.SetIncludeUnlabelled(true);
            sel.ApplyRules();
            await client.Send(sel, "f-legacy", null, default);
            var g = album.HeadersById[IdOf("f-legacy", "messenger.jpg")];
            Check(g.FileTime == null && g.TakenAt == null, "Old album must not receive X-File-Time");
        }

        // Scans of old photos: file dates are always ignored, even on a fileTime album.
        {
            var album = new CapturingAlbum(advertisesFileTime: true, supportsScans: true);
            using var client = new AlbumClient(album, retryDelay: TimeSpan.Zero);
            var dest = await client.Connect("https://folder-scans.test/");
            var sel = new Selection(lib, dest);
            sel.SetScans(true, 1978, "OldBox");
            sel.SetIncludeUnlabelled(true);
            sel.ApplyRules();
            await client.Send(sel, "f-scans", null, default);
            var g = album.HeadersById[IdOf("f-scans", "messenger.jpg")];
            Check(g.FileTime == null && g.TakenAt == null, "Scan mode must omit both X-File-Time and X-Taken-At");
        }
    }
}
