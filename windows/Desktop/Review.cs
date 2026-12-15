using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using OurDays.Import;

namespace OurDays.Desktop;

public partial class MainWindow
{
    private int labelPage, photoPage;
    private const int PageSize = 24;
    private Photo[] visible = [];
    private readonly Dictionary<Photo, CheckBox> marked = [];
    private readonly Dictionary<Photo, TextBlock> dateLabels = [];
    private CancellationTokenSource thumbnails = new();
    private readonly SemaphoreSlim decoders = new(3);

    private static Button ActionButton(string caption, Action action)
    {
        var b = new Button { Content = caption };
        b.Click += (_, _) => action();
        return b;
    }

    private void Navigation(Panel panel, int page, int count, Action<int> go)
    {
        panel.Children.Clear();
        int last = Math.Max(0, (count - 1) / PageSize);
        var prev = ActionButton(Strings.T("Previous", "Назад"), () => { go(page - 1); Scroll.ScrollToTop(); });
        var next = ActionButton(Strings.T("Next page", "Наступна сторінка"), () => { go(page + 1); Scroll.ScrollToTop(); });
        prev.IsEnabled = page > 0;
        next.IsEnabled = page < last;
        panel.Children.Add(prev);
        panel.Children.Add(next);
        panel.Children.Add(new TextBlock { Text = Strings.T($"Page {page + 1} of {last + 1}", $"Сторінка {page + 1} із {last + 1}"), VerticalAlignment = VerticalAlignment.Center,
            Margin = new Thickness(5, 0, 15, 0) });
    }

    private void LabelsChanged(object sender, TextChangedEventArgs e)
    {
        labelPage = 0;
        if (selection != null && step == 2) RenderLabels();
    }

    private void RenderLabels()
    {
        var review = selection!;
        Labels.Children.Clear();
        PeopleNav.Children.Clear();
        if (review.Rules.Count == 0) return;
        var list = review.Rules.Values.Where(r => r.Label.Contains(LabelSearch.Text, StringComparison.OrdinalIgnoreCase)).ToArray();
        Navigation(PeopleNav, labelPage, list.Length, page => { labelPage = page; RenderLabels(); });
        foreach (var rule in list.Skip(labelPage * PageSize).Take(PageSize))
        {
            var row = new DockPanel { Margin = new Thickness(0, 4, 0, 4) };
            var box = new ComboBox { Width = 235, Padding = new Thickness(7) };
            box.Items.Add(Strings.T("No rule", "Без правила"));
            box.Items.Add(Strings.T("Keep out", "Не додавати"));
            var roster = review.Album.Info.Members;
            foreach (var member in roster)
                box.Items.Add(Strings.T("Include · ", "Додати · ") + member + (member.Matches(rule.Label) ? Strings.T(" (match)", " (збіг)") : ""));
            box.SelectedIndex = rule.KeepOut ? 1 : rule.Include == null ? 0 : Array.IndexOf(roster, rule.Include) + 2;
            box.SelectionChanged += (_, _) =>
            {
                rule.KeepOut = box.SelectedIndex == 1;
                rule.Include = box.SelectedIndex < 2 ? null : roster[box.SelectedIndex - 2];
                rulesChanged = true;
            };
            System.Windows.Automation.AutomationProperties.SetName(box, rule.Label);
            DockPanel.SetDock(box, Dock.Right);
            row.Children.Add(box);
            row.Children.Add(new TextBlock { Text = $"{rule.Label} · {rule.Count:N0}", VerticalAlignment = VerticalAlignment.Center });
            Labels.Children.Add(row);
        }
    }

    private void BuildTags()
    {
        Tags.Children.Clear();
        foreach (var member in selection!.Album.Info.Members)
            Tags.Children.Add(new CheckBox { Content = member, Margin = new Thickness(0, 4, 15, 6), VerticalContentAlignment = VerticalAlignment.Center });
    }

    private void SearchClick(object sender, RoutedEventArgs e) => RefreshPhotos();

    private void RefreshPhotos(bool first = true)
    {
        if (selection == null || step != 3) return;
        if (first) photoPage = 0;
        visible = selection.Library.Photos.Where(p => selection.CanChoose(p) &&
            p.Relative.Contains(Search.Text.Trim(), StringComparison.OrdinalIgnoreCase) &&
            (Filter.SelectedIndex == 0 || (selection.Get(p) != null) == (Filter.SelectedIndex == 1))).ToArray();
        photoPage = Math.Min(photoPage, Math.Max(0, (visible.Length - 1) / PageSize));
        RenderCards();
    }

    private void RenderCards()
    {
        var s = selection!;
        Cards.Children.Clear();
        marked.Clear();
        dateLabels.Clear();
        Navigation(PhotoNav, photoPage, visible.Length, page => { photoPage = page; RenderCards(); });
        PhotoNav.Children.Add(ActionButton(Strings.T("Check page", "Позначити сторінку"), () => { foreach (var box in marked.Values) box.IsChecked = true; }));
        PhotoNav.Children.Add(ActionButton(Strings.T("Clear checks", "Зняти позначки"), () => { foreach (var box in marked.Values) box.IsChecked = false; }));
        Tally.Text = Strings.T(
            $"{s.Count:N0} selected in total  ·  {visible.Length:N0} in view  ·  {s.Blocked:N0} blocked  ·  {s.Unsupported:N0} over limits or unsupported" +
            (s.StartDate != null ? $"  ·  {s.BeforeStartDate:N0} before {s.StartDate:yyyy-MM-dd} or without a date" : ""),
            $"Усього вибрано: {s.Count:N0}  ·  показано: {visible.Length:N0}  ·  заблоковано: {s.Blocked:N0}  ·  поза межами або не підтримується: {s.Unsupported:N0}" +
            (s.StartDate != null ? $"  ·  раніше за {s.StartDate:yyyy-MM-dd} або без дати: {s.BeforeStartDate:N0}" : ""));
        Next.IsEnabled = s.Count > 0;
        Feedback.Text = "";
        foreach (var item in Tags.Children.OfType<CheckBox>()) item.IsChecked = false;
        Date.SelectedDate = null;
        if (visible.Length == 0) Cards.Children.Add(new TextBlock { Text = Strings.T("No photos match this view. Try All available or change your search.", "Жодне фото не відповідає фільтру. Спробуйте «Усі доступні» або змініть пошук.") });
        foreach (var p in visible.Skip(photoPage * PageSize).Take(PageSize))
        {
            var choice = s.Get(p);
            var card = new StackPanel { Width = 155 };
            var thumbnail = Thumbnail(p, 155);
            thumbnail.MouseLeftButtonDown += (_, e) =>
            {
                if (e.ClickCount == 2) Preview(p);
            };
            card.Children.Add(thumbnail);
            var box = new CheckBox
            {
                Content = new TextBlock { Text = System.IO.Path.GetFileName(p.Relative), Width = 126, TextWrapping = TextWrapping.NoWrap,
                    TextTrimming = TextTrimming.CharacterEllipsis }, ToolTip = p.Relative, Margin = new Thickness(4)
            };
            marked.Add(p, box);
            card.Children.Add(box);
            var names = choice == null ? Strings.T("Not selected", "Не вибрано") : "✓ " + string.Join(", ",
                s.Album.Info.Members.Where(m => choice.Members.Contains(m.Id)).Select(m => m.Name));
            card.Children.Add(new TextBlock { Text = names, FontSize = 14, Margin = new Thickness(4, 1, 4, 3) });
            if (s.DateHint(p) is { } stamp)
            {
                var label = new TextBlock { FontSize = 13, Margin = new Thickness(4, 0, 4, 5) };
                ShowDate(label, stamp);
                dateLabels.Add(p, label);
                card.Children.Add(label);
            }
            Cards.Children.Add(new Border { Background = choice == null ? Brushes.White : new SolidColorBrush(Color.FromRgb(218, 237, 228)),
                CornerRadius = new CornerRadius(7), Child = card, Margin = new Thickness(0, 0, 10, 10) });
        }
    }

    private static void ShowDate(TextBlock label, string stamp)
    {
        label.Text = stamp.Length > 19 ? stamp[..16].Replace('T', ' ') + "\nUTC" + stamp[19..] : stamp[..10];
        label.ToolTip = Strings.T("Used only when the file has no capture date.", "Використовується лише тоді, коли у файлі немає дати зйомки.");
    }

    private void CheckedZoneClick(object sender, RoutedEventArgs e) => ApplyZone(false);
    private void AllZoneClick(object sender, RoutedEventArgs e) => ApplyZone(true);

    private void ApplyZone(bool all)
    {
        if (selection == null || ZonePicker.SelectedItem is not TimeZoneInfo zone) return;
        if (all)
        {
            if (MessageBox.Show(this,
                    Strings.T("Replace all Takeout time zones, including earlier choices on other pages?", "Замінити всі часові пояси Takeout, зокрема попередні вибори на інших сторінках?"),
                    Strings.T("Apply to the whole import", "Застосувати до всього імпорту"), MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes) return;
            selection.SetTimeZone(zone);
        }
        else
        {
            var photos = marked.Where(kv => kv.Value.IsChecked == true && kv.Key.Data.TakenAt != null)
                .Select(kv => kv.Key).ToArray();
            if (photos.Length == 0) { Feedback.Text = Strings.T("Check a photo with a Takeout date first.", "Спочатку позначте фото з датою Takeout."); return; }
            foreach (var photo in photos) selection.SetTimeZone(photo, zone);
        }
        // Leave checkboxes, tags and the optional date field intact.
        foreach (var (photo, label) in dateLabels)
            if (selection.DateHint(photo) is { } stamp) ShowDate(label, stamp);
        Feedback.Text = all
            ? Strings.T("Updated all Takeout times.", "Оновлено час для всіх фото Takeout.")
            : Strings.T("Updated the checked Takeout times.", "Оновлено час для позначених фото Takeout.");
        SaveChoices();
    }

    private void TagClick(object sender, RoutedEventArgs e)
    {
        var members = Tags.Children.OfType<CheckBox>().Where(b => b.IsChecked == true).Select(b => (Member)b.Content).ToArray();
        if (members.Length == 0) { Feedback.Text = Strings.T("Choose who’s in the checked photos.", "Виберіть, хто на позначених фото."); return; }
        DateOnly? date = Date.SelectedDate is DateTime value ? DateOnly.FromDateTime(value) : null;
        ApplyMarked(p => selection!.Assign(p, members, date));
    }

    private void RemoveClick(object sender, RoutedEventArgs e) => ApplyMarked(p => selection!.Remove(p));

    private void ApplyMarked(Action<Photo> apply)
    {
        var items = marked.Where(kv => kv.Value.IsChecked == true).Select(kv => kv.Key).ToArray();
        if (items.Length == 0) { Feedback.Text = Strings.T("Check at least one photo on this page.", "Позначте принаймні одне фото на цій сторінці."); return; }
        foreach (var p in items) apply(p);
        SaveChoices();
        RefreshPhotos(false);
    }

    private void Preview(Photo photo)
    {
        var view = new Window { Owner = this, Title = photo.Relative, Width = Width * .85, Height = Height * .9,
            WindowStartupLocation = WindowStartupLocation.CenterOwner, Background = Brushes.Black };
        view.Content = Thumbnail(photo, Math.Min(view.Width - 35, view.Height - 55));
        view.ShowDialog();
    }

    private Grid Thumbnail(Photo photo, double size)
    {
        var grid = new Grid { Width = size, Height = size * .78, Background = Brushes.WhiteSmoke };
        var placeholder = new TextBlock { Text = Strings.T("Loading…", "Завантаження…"), FontSize = 13, Margin = new Thickness(6),
            Foreground = Brushes.DarkSlateGray, VerticalAlignment = VerticalAlignment.Center, TextAlignment = TextAlignment.Center };
        grid.Children.Add(placeholder);
        var stop = thumbnails.Token;
        grid.Loaded += async (_, _) =>
        {
            if (grid.Children.Count > 1 || stop.IsCancellationRequested) return;
            try
            {
                await decoders.WaitAsync(stop);
                try
                {
                    if (!grid.IsLoaded) return;
                    var bitmap = await Task.Run(() =>
                    {
                        using var stream = photo.Open();
                        var image = new BitmapImage();
                        image.BeginInit();
                        image.CacheOption = BitmapCacheOption.OnLoad;
                        image.DecodePixelWidth = (int)(size * 1.5);
                        image.StreamSource = stream;
                        image.EndInit();
                        image.Freeze();
                        return image;
                    }, stop);
                    if (!grid.IsLoaded || stop.IsCancellationRequested) return;
                    placeholder.Visibility = Visibility.Collapsed;
                    grid.Children.Add(new Image { Source = bitmap, Stretch = Stretch.Uniform });
                }
                finally { decoders.Release(); }
            }
            catch (OperationCanceledException) { }
            catch (Exception) { placeholder.Text = Strings.T("Preview unavailable. Check the file or Windows codec.", "Попередній перегляд недоступний. Перевірте файл або кодек Windows."); }
        };
        return grid;
    }
}
