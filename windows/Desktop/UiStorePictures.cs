using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace OurDays.Desktop;

/// The five pictures for the Microsoft Store page, taken by windows/store_pictures.py: the demo with the real buttons,
/// and the rules page of the real window, because the demo has no last import. A picture holds only what this app
/// draws: no title bar, no taskbar and no other window.
internal static partial class UiSelfCheck
{
    // 2560 x 1440 pixels: the Store asks for 1366 x 768 or more, and takes up to 3840 x 2160.
    private const double PictureWidth = 1280, PictureHeight = 720, PictureScale = 2;

    private static async Task TakeStorePictures(MainWindow main, string url, string folder, DateOnly lastDay, List<string> steps)
    {
        Check(!Theme.SystemPrefersDark(), "The Store pictures need the light theme");
        Check(main.ResumeBanner.Visibility == Visibility.Collapsed, "Expected no unfinished import");
        await TakePicture(main, folder, "1-start");

        Click(main.TryDemo);
        await WaitUntil(() => Application.Current.Windows.OfType<MainWindow>().Any(w => w.CurrentDemo != null && w.IsLoaded), "the demo window");
        var demo = Application.Current.Windows.OfType<MainWindow>().Single(w => w.CurrentDemo != null);
        try
        {
            demo.Google.IsChecked = true;
            Click(demo.Next);
            await WaitUntil(() => demo.CurrentStep == 1 && !demo.IsBusy, "the invented library");
            Click(demo.Next);
            await WaitUntil(() => demo.CurrentStep == 2 && !demo.IsBusy, "the invented album");
            Click(demo.DemoFamily);
            await WaitUntil(() => demo.CurrentSelection!.Rules[Demo.KeptOut].KeepOut, "the sample family");
            await TakePicture(demo, folder, "2-people", demo.LabelsNote);

            Click(demo.Next);
            await WaitUntil(() => demo.CurrentStep == 3 && !demo.IsBusy, "the review page");
            await WaitUntil(() => Drawn(demo.Cards) >= 6, "drawn photos");
            await TakePicture(demo, folder, "4-review", demo.Tally);

            Click(demo.Next);
            await WaitUntil(() => demo.CurrentStep == 4 && !demo.IsBusy, "the last page");
            Click(demo.Next);
            await WaitUntil(() => demo.IsFinished && !demo.IsBusy, "the end of the simulation");
            await TakePicture(demo, folder, "5-finished");
            Click(demo.Next);
            await WaitUntil(() => main.IsVisible, "the real window again");
        }
        finally
        {
            if (demo.IsVisible) demo.Close();
        }
        steps.Add("demo-pictures");

        main.Google.IsChecked = true;
        Click(main.Next);
        await WaitUntil(() => main.CurrentStep == 1 && !main.IsBusy, "the scanned folder");
        main.Address.Text = url;
        Click(main.Next);
        await WaitUntil(() => main.CurrentStep == 2 && !main.IsBusy, "the connected album");
        await FlushRenderAsync(main);
        Check(main.UseStartDate.IsChecked == true && main.CurrentSelection!.StartDate == lastDay && main.StartDateHint.IsVisible,
            $"Expected the day of the last import, {lastDay}, got {main.CurrentSelection!.StartDate}");
        await TakePicture(main, folder, "3-rules");
        steps.Add("rules-picture");
    }

    private static async Task TakePicture(MainWindow window, string folder, string name, FrameworkElement? first = null)
    {
        var source = (HwndSource)PresentationSource.FromVisual(window);
        source.AddHook(AllowLargeWindow);
        try
        {
            var root = (FrameworkElement)window.Content;
            await FlushRenderAsync(window);
            window.Width = window.ActualWidth + PictureWidth - root.ActualWidth;
            window.Height = window.ActualHeight + PictureHeight - root.ActualHeight;
            await FlushRenderAsync(window);
            Check(Math.Abs(root.ActualWidth - PictureWidth) < 1 && Math.Abs(root.ActualHeight - PictureHeight) < 1,
                $"Expected a page of {PictureWidth}x{PictureHeight}, got {root.ActualWidth}x{root.ActualHeight}");
            window.Scroll.ScrollToVerticalOffset(first == null ? 0
                : first.TransformToAncestor(window.Pages).Transform(new Point()).Y);
            // Without a focus ring, and after the last moving parts have come to rest.
            System.Windows.Input.Keyboard.ClearFocus();
            await Task.Delay(500);
            await FlushRenderAsync(window);

            var picture = new RenderTargetBitmap((int)(PictureWidth * PictureScale), (int)(PictureHeight * PictureScale),
                96 * PictureScale, 96 * PictureScale, PixelFormats.Pbgra32);
            var behind = new DrawingVisual();
            using (var d = behind.RenderOpen()) d.DrawRectangle(window.Background, null, new Rect(0, 0, PictureWidth, PictureHeight));
            picture.Render(behind);
            picture.Render(root);
            var png = new PngBitmapEncoder();
            // No transparency: some pages show a clear picture on black.
            png.Frames.Add(BitmapFrame.Create(new FormatConvertedBitmap(picture, PixelFormats.Bgr24, null, 0)));
            Directory.CreateDirectory(folder);
            using var file = File.Create(Path.Combine(folder, $"{(Strings.Uk ? "uk" : "en")}-{name}.png"));
            png.Save(file);
        }
        finally
        {
            source.RemoveHook(AllowLargeWindow);
        }
    }

    // GitHub's display is about 1024 x 768, and Windows keeps a window no larger than that without this.
    private static IntPtr AllowLargeWindow(IntPtr handle, int message, IntPtr wide, IntPtr low, ref bool handled)
    {
        if (message != WmGetMinMaxInfo) return IntPtr.Zero;
        var limits = Marshal.PtrToStructure<NativeMinMaxInfo>(low);
        limits.PtMaxTrackSize.X = Math.Max(limits.PtMaxTrackSize.X, 2400);
        limits.PtMaxTrackSize.Y = Math.Max(limits.PtMaxTrackSize.Y, 1600);
        Marshal.StructureToPtr(limits, low, false);
        return IntPtr.Zero;
    }

    private static DateOnly LastDay(Dictionary<string, string> options) =>
        DateOnly.ParseExact(Require(options, "last-day"), "yyyy-MM-dd", CultureInfo.InvariantCulture);
}
