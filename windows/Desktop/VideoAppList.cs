using System.Windows;
using System.Windows.Controls;
using OurDays.Import;

namespace OurDays.Desktop;

// "Where they came from", on the last page: one line for each app, with a tick. The words are those of the Mac app.
public partial class MainWindow
{
    private readonly HashSet<string> leftOutApps = new(StringComparer.Ordinal);     // remembered for each album
    private VideoPreview? offeredVideos;        // with the apps that stay out

    private string[]? SavedApps => leftOutApps.Count == 0 ? null : [.. leftOutApps.Order(StringComparer.Ordinal)];

    private void RememberVideos(SavedAlbumState? saved)
    {
        wantedMedia = MediaChoice.For(saved);
        leftOutApps.Clear();
        leftOutApps.UnionWith(saved?.LeftOutApps ?? []);
    }

    private void ShowVideoApps()
    {
        var choice = VideoAppChoice.Make(offeredVideos!, leftOutApps);
        videoPreview = choice.Preview;
        VideoAppList.Children.Clear();
        VideoAppList.Visibility = choice.Lines.Length > 0 ? Visibility.Visible : Visibility.Collapsed;
        VideoAppList.IsEnabled = importRun == null;
        if (choice.Lines.Length == 0) return;
        VideoAppList.Children.Add(new TextBlock { Text = Strings.T("Where they came from", "Звідки вони"), FontWeight = FontWeights.SemiBold, Margin = new(0, 0, 0, 6) });
        foreach (var line in choice.Lines)
        {
            string name = line.App == VideoApp.Unknown ? Strings.T("App not known", "Програма невідома") : line.App;
            var box = new CheckBox { Content = $"{name} · {line.Count:N0}", IsChecked = !leftOutApps.Contains(line.App), Margin = new(0, 0, 0, 6), Tag = line.App };
            box.Click += VideoAppPicked;
            VideoAppList.Children.Add(box);
        }
        var note = new TextBlock
        {
            Text = Strings.T(
                "Videos without a tick are not sent. A later import can still send them. The app is known by the name of the file, so a renamed video is under “App not known”.",
                "Відео без позначки не надсилаються. Їх можна надіслати під час наступного імпорту. Програму видно з назви файлу, тож перейменоване відео буде в рядку «Програма невідома»."),
            FontSize = 13
        };
        note.SetResourceReference(TextBlock.ForegroundProperty, "Muted");
        VideoAppList.Children.Add(note);
    }

    // A choice of its own: the one of the preview goes on counting what the rules leave out.
    private Selection VideosToSend()
    {
        var send = VideoChoice.Make(selection!, videoLibrary!, videoOffer!.Limits!, LongVideosCheck.IsChecked == true).Review;
        VideoAppChoice.Apply(send, leftOutApps);
        if (newUiEnabled && reviewState != null)
        {
            foreach (var video in send.Library.Photos)
            {
                string key = ImportReviewState.VideoKey(video.Relative);
                if (reviewState.TryGetItem(key) != null && !reviewState.IsTicked(key))
                    send.Remove(video);
            }
        }
        return send;
    }

    private void VideoAppPicked(object sender, RoutedEventArgs e)
    {
        if (active != null || finished || importRun != null || sender is not CheckBox { Tag: string app } box) return;
        if (box.IsChecked == true) leftOutApps.Remove(app);
        else leftOutApps.Add(app);
        SaveChoices();
        ShowVideos();       // builds the list again, so the keyboard has to come back to its line
        VideoAppList.Children.OfType<CheckBox>().First(b => (string)b.Tag == app).Focus();
        Next.IsEnabled = CanSend();
    }
}
