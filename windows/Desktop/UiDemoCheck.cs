using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace OurDays.Desktop;

/// The window check of "Try the demo": both sources from the first page to the end, with the real buttons.
internal static partial class UiSelfCheck
{
    private static async Task<string> WalkDemo(MainWindow main, List<string> steps, string? pictures)
    {
        Check(main.CurrentDemo == null && main.DemoSign.Visibility == Visibility.Collapsed, "Expected no demo sign in the real window");
        await Photograph(main, pictures, "0-start");
        string withNames = await WalkDemoOnce(main, true, steps, pictures);
        string byHand = await WalkDemoOnce(main, false, steps, pictures);
        return withNames + "\n---\n" + byHand;
    }

    private static async Task<string> WalkDemoOnce(MainWindow main, bool takeout, List<string> steps, string? pictures)
    {
        string kind = takeout ? "export" : "folder";
        Click(main.TryDemo);
        await WaitUntil(() => Application.Current.Windows.OfType<MainWindow>().Any(w => w.CurrentDemo != null && w.IsLoaded), "the demo window");
        var window = Application.Current.Windows.OfType<MainWindow>().Single(w => w.CurrentDemo != null);
        var demo = window.CurrentDemo!;
        try
        {
            Check(!main.IsVisible && window.TryDemo.Visibility == Visibility.Collapsed, "Expected the demo in place of the real window");
            Check(window.ResumeBanner.Visibility == Visibility.Collapsed, "The demo must not show a saved import");
            window.Google.IsChecked = takeout;
            window.FolderRadio.IsChecked = !takeout;
            await Page(window, 0, kind, pictures);

            Click(window.Next);
            await WaitUntil(() => window.CurrentStep == 1 && !window.IsBusy, "the invented library");
            Check(window.CurrentLibrary!.Photos.Count == (takeout ? 28 : 27) && window.CurrentLibrary.IsTakeout == takeout, "Expected the invented photos");
            await WaitUntil(() => Drawn(window.Samples) == 5, "five drawn samples");
            await Page(window, 1, kind, pictures);

            Click(window.Next);
            await WaitUntil(() => window.CurrentStep == 2 && !window.IsBusy, "the invented album");
            Check(window.MediaPanel.Visibility == Visibility.Collapsed, "Expected no question about videos");
            if (takeout)
            {
                Click(window.DemoFamily);
                await WaitUntil(() => window.CurrentSelection!.Rules[Demo.KeptOut].KeepOut, "the sample family");
            }
            else Check(window.DemoFamily.Visibility == Visibility.Collapsed, "A folder has no names to choose from");
            await Page(window, 2, kind, pictures);

            Click(window.Next);
            await WaitUntil(() => window.CurrentStep == 3 && !window.IsBusy, "the review page");
            var review = window.CurrentSelection!;
            if (takeout)
                Check(window.MarkedPhotos.Keys.All(photo => !photo.Data.People.Contains(Demo.KeptOut)), "A photo with the person kept out can be chosen");
            else
            {
                window.MarkedPhotos.First().Value.IsChecked = true;
                window.Tags.Children.OfType<CheckBox>().First().IsChecked = true;
                Click(window.ApplyCheckedButton);
                await WaitUntil(() => review.Count == 1, "one tagged photo");
            }
            await WaitUntil(() => Drawn(window.Cards) >= 6, "drawn photos");
            await Page(window, 3, kind, pictures);

            int chosen = review.Count;
            Check(chosen > 0, "Expected chosen photos");
            Click(window.Next);
            await WaitUntil(() => window.CurrentStep == 4 && !window.IsBusy, "the last page");
            Check(window.Comparison.Visibility == Visibility.Collapsed && window.OpenAlbum.Visibility == Visibility.Collapsed, "There is no album to ask or to open");
            await Page(window, 4, kind, pictures);

            // Stopped once, then to the end.
            if (takeout)
            {
                Click(window.Next);
                await WaitUntil(() => window.IsBusy, "the simulation");
                Click(window.Stop);
                await WaitUntil(() => !window.IsBusy, "the stopped simulation");
                Check(!window.IsFinished && window.Feedback.Text.Length > 0, "Expected words about the stop");
            }
            Click(window.Next);
            await WaitUntil(() => window.IsFinished && !window.IsBusy, "the end of the simulation");
            Check(window.Heading.Text is "Simulation complete" or "Моделювання завершено", $"Expected a simulation, got '{window.Heading.Text}'");
            Check(window.OpenAlbum.Visibility == Visibility.Collapsed, "There is no album to open");
            await Page(window, 5, kind, pictures);
            string told = window.Details.Text;

            // Nothing went out: no request was even tried, and the folder for settings does not exist.
            Check(demo.Network.Asked == 0, $"The demo tried {demo.Network.Asked} requests");
            Check(!Path.Exists(demo.NoFolder), "The demo wrote files");
            Click(window.Next);
            await WaitUntil(() => main.IsVisible && !Application.Current.Windows.OfType<MainWindow>().Any(w => w.CurrentDemo != null), "the real window again");
            Check(!Path.Exists(demo.NoFolder), "The demo wrote files when it closed");
            Check(main.CurrentStep == 0 && main.CurrentLibrary == null && main.CurrentSelection == null, "Expected the real window as it was");
            steps.Add($"demo-{kind}-{chosen}-chosen");
            return told;
        }
        finally
        {
            if (window.IsVisible) window.Close();
        }
    }

    // The sign is on every step, with a way out.
    private static async Task Page(MainWindow window, int number, string kind, string? pictures)
    {
        await FlushRenderAsync(window);
        Check(window.DemoSign.IsVisible && window.DemoTitle.Text.StartsWith(Strings.Uk ? "Демо" : "Demo", StringComparison.Ordinal)
            && window.DemoTip.Text.Length > 0 && window.DemoClose.IsVisible, $"Expected the demo sign on page {number}");
        Check(window.Title.Contains(Strings.Uk ? "Демо" : "Demo", StringComparison.Ordinal), "Expected the demo in the title");
        VerifyDateFields(window);
        await Photograph(window, pictures, $"{kind}-{number + 1}");
        if (pictures == null || window.Scroll.ScrollableHeight < 1) return;
        window.Scroll.ScrollToVerticalOffset(330);
        await Task.Delay(300);
        await Photograph(window, pictures, $"{kind}-{number + 1}-below");
    }

    private static int Drawn(Panel panel) => Images(panel).Count(image => image.Source is DrawingImage);

    private static IEnumerable<Image> Images(DependencyObject root)
    {
        for (int i = 0; i < VisualTreeHelper.GetChildrenCount(root); i++)
        {
            var child = VisualTreeHelper.GetChild(root, i);
            if (child is Image image) yield return image;
            foreach (var inner in Images(child)) yield return inner;
        }
    }

    // For a person who wants to see the pages: --pictures FOLDER.
    private static async Task Photograph(Window window, string? folder, string name)
    {
        if (folder == null) return;
        await FlushRenderAsync(window);
        var root = (FrameworkElement)window.Content;
        var picture = new RenderTargetBitmap((int)root.ActualWidth, (int)root.ActualHeight, 96, 96, PixelFormats.Pbgra32);
        var behind = new DrawingVisual();
        using (var d = behind.RenderOpen()) d.DrawRectangle(window.Background, null, new Rect(0, 0, root.ActualWidth, root.ActualHeight));
        picture.Render(behind);
        picture.Render(root);
        var png = new PngBitmapEncoder();
        png.Frames.Add(BitmapFrame.Create(picture));
        Directory.CreateDirectory(folder);
        using var file = File.Create(Path.Combine(folder, $"{(Strings.Uk ? "uk" : "en")}-{name}.png"));
        png.Save(file);
    }
}
