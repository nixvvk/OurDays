using System.IO;
using System.Runtime.InteropServices;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using OurDays.Import;

namespace OurDays.Desktop;

/// Builds stripped small JPEG copies (longest side <= 1600 px, <= 2 MB, zero EXIF/GPS metadata)
/// for POST /api/import/look using native Windows Imaging Component (WPF BitmapDecoder).
/// - Transient I/O, permission, or missing-codec failures return LookPicture.Later (never cached as Nobody).
/// - Damaged/corrupt image files return LookPicture.Nobody so one bad file never ends the search.
internal static class SmallCopy
{
    private static readonly int[] QualitySteps = [82, 70, 58, 45];
    private const int WincodecErrComponentNotFound = unchecked((int)0x88982F50);
    private const int WincodecErrUnsupportedOperation = unchecked((int)0x88982F07);
    private const int WincodecErrComponentInitializeFailure = unchecked((int)0x88982F8B);

    public static Task<LookPicture> ReadAsync(Photo photo, CancellationToken stop) =>
        Task.Run(() => Read(photo, stop), stop);

    public static LookPicture Read(Photo photo, CancellationToken stop)
    {
        stop.ThrowIfCancellationRequested();
        try
        {
            using var stream = photo.Open();
            var decoder = BitmapDecoder.Create(stream, BitmapCreateOptions.PreservePixelFormat, BitmapCacheOption.OnLoad);
            if (decoder.Frames.Count == 0) return LookPicture.Nobody;

            BitmapFrame frame = decoder.Frames[0];
            BitmapSource source = ApplyExifOrientation(frame);

            int width = source.PixelWidth;
            int height = source.PixelHeight;
            if (width <= 0 || height <= 0) return LookPicture.Nobody;

            int longSide = Math.Max(width, height);
            if (longSide > AlbumClient.LookLongSide)
            {
                double scale = (double)AlbumClient.LookLongSide / longSide;
                source = new TransformedBitmap(source, new ScaleTransform(scale, scale));
            }

            // Wrap in a metadata-free BitmapFrame so zero EXIF, GPS, camera or thumbnail metadata ever leaves this PC.
            var cleanFrame = BitmapFrame.Create(source);
            byte[]? encoded = EncodeWithinLimit(cleanFrame, stop);
            if (encoded == null) return LookPicture.Nobody;

            bool guess = photo.ExifDay == null && photo.Data.TakenAt != null && photo.Data.GuessedDate;
            return LookPicture.Copy(encoded, guess);
        }
        catch (OperationCanceledException) when (stop.IsCancellationRequested)
        {
            throw;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or NotSupportedException or ImportProblem)
        {
            // Drive offline, locked file, permissions, or missing Windows codec (e.g. HEVC for HEIC):
            // leave for later and never cache as Nobody.
            return LookPicture.Later;
        }
        catch (COMException com) when (IsMissingCodecError(com, photo))
        {
            return LookPicture.Later;
        }
        catch (Exception ex) when (ex is FileFormatException or InvalidDataException or UnreadablePhotoException
            or COMException or ArgumentException or OverflowException)
        {
            // Truly damaged image file: mark as Nobody so one bad file never aborts the search.
            return LookPicture.Nobody;
        }
    }

    internal static bool IsMissingCodecError(COMException com, Photo photo) =>
        com.HResult == WincodecErrComponentNotFound
        || (FamilyLookRunner.IsHeic(photo)
            && com.HResult is WincodecErrUnsupportedOperation or WincodecErrComponentInitializeFailure);

    private static BitmapSource ApplyExifOrientation(BitmapFrame frame)
    {
        ushort orientation = 1;
        try
        {
            if (frame.Metadata is BitmapMetadata meta && meta.ContainsQuery("/app1/ifd/{ushort=274}"))
            {
                object? raw = meta.GetQuery("/app1/ifd/{ushort=274}");
                if (raw is ushort u) orientation = u;
                else if (raw is int i && i is >= 1 and <= 8) orientation = (ushort)i;
            }
        }
        catch (Exception)
        {
            orientation = 1;
        }

        Transform? transform = orientation switch
        {
            2 => new ScaleTransform(-1, 1),
            3 => new RotateTransform(180),
            4 => new ScaleTransform(1, -1),
            5 => MakeGroup(new RotateTransform(90), new ScaleTransform(-1, 1)),
            6 => new RotateTransform(90),
            7 => MakeGroup(new RotateTransform(270), new ScaleTransform(-1, 1)),
            8 => new RotateTransform(270),
            _ => null
        };
        return transform == null ? frame : new TransformedBitmap(frame, transform);
    }

    private static TransformGroup MakeGroup(params Transform[] parts)
    {
        var g = new TransformGroup();
        foreach (var p in parts) g.Children.Add(p);
        return g;
    }

    private static byte[]? EncodeWithinLimit(BitmapFrame frame, CancellationToken stop)
    {
        foreach (int quality in QualitySteps)
        {
            stop.ThrowIfCancellationRequested();
            using var ms = new MemoryStream();
            var encoder = new JpegBitmapEncoder { QualityLevel = quality };
            encoder.Frames.Add(frame);
            encoder.Save(ms);
            if (ms.Length > 0 && ms.Length <= AlbumClient.LookMaxBytes)
                return ms.ToArray();
        }
        return null;
    }
}
