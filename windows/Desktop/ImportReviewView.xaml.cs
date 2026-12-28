using System.IO;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Automation.Peers;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using OurDays.Import;

namespace OurDays.Desktop;

/// Native .NET 10 WPF Fluent view for Step 11 (Unified Review grid + Large preview).
/// Appends live matches from "Review selection now" strictly at the tail of PhotoGridPanel
/// without clearing existing tiles or disturbing BodyScroll.VerticalOffset.
public partial class ImportReviewView : UserControl
{
    private const string FluentLightUri = "pack://application:,,,/PresentationFramework.Fluent;component/Themes/Fluent.Light.xaml";
    private const string FluentDarkUri = "pack://application:,,,/PresentationFramework.Fluent;component/Themes/Fluent.Dark.xaml";
    private const string FluentHcUri = "pack://application:,,,/PresentationFramework.Fluent;component/Themes/Fluent.HC.xaml";

    private readonly ImportEntryState entryState;
    private readonly ImportReviewState state;
    private readonly Dictionary<string, TileParts> tilesById = new(StringComparer.OrdinalIgnoreCase);
    private readonly SemaphoreSlim decoders = new(3);
    private CancellationTokenSource thumbCts = new();
    private CancellationTokenSource largeCts = new();
    private bool syncingInputs;
    private string? lastAnnouncement;

    private sealed record TileParts(Border Container, Border ImageHost, CheckBox CheckBox, TextBlock? BadgeText);

    public string BuildLabel { get; set; } = "Our Days";

    public event Action<string, bool>? ItemTickChanged;
    public event Action? SendRequested;
    public event Action? BackRequested;
    public event Action? UseClassicRequested;

    public ImportReviewView(ImportEntryState entryState, ImportReviewState state)
    {
        this.entryState = entryState;
        this.state = state;
        InitializeComponent();
        ApplyFluentTheme();
        Sync();
    }

    public void ApplyFluentTheme()
    {
        bool hc = Theme.IsHighContrast();
        bool dark = !hc && Theme.SystemPrefersDark();
        string uri = hc ? FluentHcUri : dark ? FluentDarkUri : FluentLightUri;

        Resources.MergedDictionaries.Clear();
        Resources.MergedDictionaries.Add(new ResourceDictionary { Source = new Uri(uri, UriKind.Absolute) });

        if (hc)
        {
            Resources["EntryPageBg"] = SystemColors.WindowBrush;
            Resources["EntryCardBg"] = SystemColors.WindowBrush;
            Resources["EntryCardBorder"] = SystemColors.ActiveBorderBrush;
            Resources["EntryFooterBg"] = SystemColors.WindowBrush;
            Resources["EntryDivider"] = SystemColors.ActiveBorderBrush;
            Resources["EntryTextFg"] = SystemColors.WindowTextBrush;
            Resources["EntryMutedFg"] = SystemColors.WindowTextBrush;
            Resources["EntryWarnBg"] = SystemColors.WindowBrush;
            Resources["EntryWarnBorder"] = SystemColors.ActiveBorderBrush;
            Resources["EntryWarnFg"] = SystemColors.WindowTextBrush;
            Resources["ReviewTileBg"] = SystemColors.WindowBrush;
            Resources["ReviewBadgeBg"] = SystemColors.WindowTextBrush;
            Resources["ReviewBadgeFg"] = SystemColors.WindowBrush;
            Resources["ReviewCheckBg"] = SystemColors.WindowBrush;
            return;
        }

        static SolidColorBrush Brush(string hex)
        {
            var b = new SolidColorBrush((Color)ColorConverter.ConvertFromString(hex));
            b.Freeze();
            return b;
        }

        Resources["EntryPageBg"] = Brush(dark ? "#202020" : "#F3F3F3");
        Resources["EntryCardBg"] = Brush(dark ? "#2B2B2B" : "#FFFFFF");
        Resources["EntryCardBorder"] = Brush(dark ? "#3D3D3D" : "#E5E5E5");
        Resources["EntryFooterBg"] = Brush(dark ? "#272727" : "#FBFBFB");
        Resources["EntryDivider"] = Brush(dark ? "#3A3A3A" : "#E5E5E5");
        Resources["EntryTextFg"] = Brush(dark ? "#F5F5F5" : "#1A1A1A");
        Resources["EntryMutedFg"] = Brush(dark ? "#B8B8B8" : "#5A5A5A");
        Resources["EntryWarnBg"] = Brush(dark ? "#3B3116" : "#FFF4CE");
        Resources["EntryWarnBorder"] = Brush(dark ? "#6B5924" : "#E6D39A");
        Resources["EntryWarnFg"] = Brush(dark ? "#F7E1A0" : "#4D3800");
        Resources["ReviewTileBg"] = Brush(dark ? "#2E2E2E" : "#E9E9E9");
        Resources["ReviewBadgeBg"] = Brush("#CC141414");
        Resources["ReviewBadgeFg"] = Brush("#FFFFFF");
        Resources["ReviewCheckBg"] = Brush(dark ? "#D92B2B2B" : "#E6FFFFFF");
    }

    /// Rebuilds the entire grid from scratch (used on initial entry into Review).
    public void RebuildGrid()
    {
        thumbCts.Cancel();
        thumbCts.Dispose();
        thumbCts = new CancellationTokenSource();

        PhotoGridPanel.Children.Clear();
        tilesById.Clear();
        BodyScroll.ScrollToTop();

        AppendTiles(state.Items);
        Sync();
    }

    /// Appends newly arrived items strictly at the end of the grid without clearing existing children
    /// or moving BodyScroll.VerticalOffset.
    public void AppendTiles(IReadOnlyList<ReviewItem> newItems)
    {
        bool uk = Strings.Uk;
        var stop = thumbCts.Token;
        foreach (var item in newItems)
        {
            if (tilesById.ContainsKey(item.Id)) continue;
            var parts = BuildTile(item, uk, stop);
            tilesById[item.Id] = parts;
            PhotoGridPanel.Children.Add(parts.Container);
        }
        SyncHeaderAndFooter();
        if (state.IsLargeOpen)
            SyncLargeMetadata();
    }

    public void Sync()
    {
        bool uk = Strings.Uk;
        string T(string en, string ukText) => uk ? ukText : en;

        FontSize = entryState.LargeText ? 19 : 14;
        TitleText.FontSize = entryState.LargeText ? 34 : 28;
        LargeTitleText.FontSize = entryState.LargeText ? 34 : 28;
        StatusLine.Text = entryState.StepStatusLine(BuildLabel, uk, stepOverride: 5);

        AutomationProperties.SetName(OptionsButton, T("Import options", "Параметри імпорту"));
        OptionsButton.ToolTip = T("Import options", "Параметри імпорту");
        LargerTextMenuItem.Header = entryState.LargeText ? T("Standard text", "Звичайний текст") : T("Larger text", "Більший текст");
        ClassicLayoutMenuItem.Header = T("Use previous layout", "Попередній вигляд");

        syncingInputs = true;
        SizeSlider.Value = Math.Clamp(state.TileWidth, ImportReviewState.MinTileWidth, ImportReviewState.MaxTileWidth);
        AutomationProperties.SetName(SizeSlider, T("Photo size", "Розмір фото"));
        SizeLabel.Text = T("Size", "Розмір");
        syncingInputs = false;

        foreach (var item in state.Items)
            SyncTileVisual(item, uk);

        bool large = state.IsLargeOpen;
        GridModePanel.Visibility = large ? Visibility.Collapsed : Visibility.Visible;
        LargeModePanel.Visibility = large ? Visibility.Visible : Visibility.Collapsed;

        SyncHeaderAndFooter();
        if (large)
            SyncLargeView();
    }

    private void SyncHeaderAndFooter()
    {
        bool uk = Strings.Uk;
        string T(string en, string ukText) => uk ? ukText : en;

        TitleText.Text = state.HeadingText(uk);
        SubtitleText.Text = state.SubtitleText(uk);

        string? banner = state.LiveBannerText(uk);
        ReviewBannerText.Text = banner ?? "";
        ReviewBannerCard.Visibility = !string.IsNullOrWhiteSpace(banner) ? Visibility.Visible : Visibility.Collapsed;

        string totalText = ImportEntryState.FormatCount(state.Items.Count, uk);
        GridCountLabel.Text = state.UnsureRemainingCount > 0
            ? T($"All items · {totalText} ({ImportEntryState.FormatCount(state.UnsureRemainingCount, false)} to review)",
                $"Усі матеріали · {totalText} (потребують перегляду: {ImportEntryState.FormatCount(state.UnsureRemainingCount, true)})")
            : T($"All items · {totalText}", $"Усі матеріали · {totalText}");

        EmptyGridText.Text = T(
            "No photos or videos matched your current rules. Go Back to adjust dates or people.",
            "Жодне фото чи відео не відповідає поточним правилам. Поверніться назад, щоб змінити дати або людей.");
        EmptyGridText.Visibility = state.Items.Count == 0 ? Visibility.Visible : Visibility.Collapsed;

        bool large = state.IsLargeOpen;
        BackButton.Content = T("Back", "Назад");
        BackButton.Visibility = large ? Visibility.Collapsed : Visibility.Visible;
        BackButton.IsEnabled = !large;

        if (large)
        {
            GuidanceText.Text = state.LargePositionText(uk);
            GuidanceText.Visibility = Visibility.Visible;
            SendButton.Visibility = Visibility.Collapsed;
            LargeDoneButton.Content = T("Done", "Готово");
            LargeDoneButton.Visibility = Visibility.Visible;
        }
        else
        {
            GuidanceText.Text = state.FooterGuidanceText(uk);
            GuidanceText.Visibility = Visibility.Visible;
            LargeDoneButton.Visibility = Visibility.Collapsed;
            SendButton.Content = state.SendButtonText(uk);
            SendButton.Visibility = Visibility.Visible;
            SendButton.IsEnabled = state.SelectedTotalCount > 0;
        }

        Announce(large ? LargeTitleText.Text : TitleText.Text);
    }

    private TileParts BuildTile(ReviewItem item, bool uk, CancellationToken stop)
    {
        double w = state.TileWidth;
        double h = Math.Round(w / 1.48);

        var image = new Image
        {
            Stretch = Stretch.UniformToFill,
            HorizontalAlignment = HorizontalAlignment.Center,
            VerticalAlignment = VerticalAlignment.Center
        };
        RenderOptions.SetBitmapScalingMode(image, BitmapScalingMode.Fant);

        var placeholder = new TextBlock
        {
            Text = item.IsVideo ? (uk ? "Відео" : "Video") : "…",
            HorizontalAlignment = HorizontalAlignment.Center,
            VerticalAlignment = VerticalAlignment.Center,
            Foreground = (Brush)Resources["EntryMutedFg"],
            FontWeight = FontWeights.SemiBold
        };

        var imageGrid = new Grid();
        imageGrid.Children.Add(placeholder);
        imageGrid.Children.Add(image);

        var imageHost = new Border
        {
            Background = (Brush)Resources["ReviewTileBg"],
            CornerRadius = new CornerRadius(8),
            ClipToBounds = true,
            Child = imageGrid,
            Opacity = state.IsTicked(item.Id) ? 1.0 : 0.42
        };

        var clickSurface = new Button
        {
            Content = imageHost,
            Padding = new Thickness(0),
            BorderThickness = new Thickness(0),
            Background = Brushes.Transparent,
            HorizontalContentAlignment = HorizontalAlignment.Stretch,
            VerticalContentAlignment = VerticalAlignment.Stretch,
            Cursor = Cursors.Hand
        };
        string openLabel = item.IsVideo
            ? (uk ? $"Переглянути відео · {Path.GetFileName(item.Photo.Relative)}" : $"View video · {Path.GetFileName(item.Photo.Relative)}")
            : (uk ? $"Збільшити фото · {Path.GetFileName(item.Photo.Relative)}" : $"Enlarge photo · {Path.GetFileName(item.Photo.Relative)}");
        AutomationProperties.SetName(clickSurface, openLabel);
        clickSurface.Click += (_, _) =>
        {
            if (state.OpenLarge(item.Id))
            {
                Sync();
                Focus();
            }
        };

        // Top-right tick checkbox overlaid cleanly in a rounded translucent badge
        var tickBox = new CheckBox
        {
            IsChecked = state.IsTicked(item.Id),
            VerticalAlignment = VerticalAlignment.Center,
            HorizontalAlignment = HorizontalAlignment.Center,
            Margin = new Thickness(2, 0, 0, 0)
        };
        string? badge = ImportReviewState.BadgeText(item.Kind, uk);
        string checkLabel = badge != null
            ? (uk ? $"Додати · {badge}" : $"Include · {badge}")
            : item.IsVideo ? (uk ? "Додати це відео" : "Include this video") : (uk ? "Додати це фото" : "Include this photo");
        AutomationProperties.SetName(tickBox, checkLabel);
        tickBox.Checked += (_, e) =>
        {
            e.Handled = true;
            if (!syncingInputs) HandleTileTick(item.Id, true);
        };
        tickBox.Unchecked += (_, e) =>
        {
            e.Handled = true;
            if (!syncingInputs) HandleTileTick(item.Id, false);
        };

        var checkPill = new Border
        {
            Background = (Brush)Resources["ReviewCheckBg"],
            BorderBrush = (Brush)Resources["EntryCardBorder"],
            BorderThickness = new Thickness(1),
            CornerRadius = new CornerRadius(6),
            Padding = new Thickness(4, 3, 2, 3),
            Margin = new Thickness(8),
            HorizontalAlignment = HorizontalAlignment.Right,
            VerticalAlignment = VerticalAlignment.Top,
            Child = tickBox
        };

        var rootGrid = new Grid();
        rootGrid.Children.Add(clickSurface);
        rootGrid.Children.Add(checkPill);

        TextBlock? badgeTextBlock = null;
        if (badge != null)
        {
            badgeTextBlock = new TextBlock
            {
                Text = badge,
                Foreground = (Brush)Resources["ReviewBadgeFg"],
                FontSize = 11.5,
                FontWeight = FontWeights.SemiBold
            };
            var badgePill = new Border
            {
                Background = (Brush)Resources["ReviewBadgeBg"],
                CornerRadius = new CornerRadius(10),
                Padding = new Thickness(8, 3, 8, 3),
                Margin = new Thickness(8),
                HorizontalAlignment = HorizontalAlignment.Left,
                VerticalAlignment = VerticalAlignment.Bottom,
                IsHitTestVisible = false,
                Child = badgeTextBlock
            };
            rootGrid.Children.Add(badgePill);
        }

        var container = new Border
        {
            Width = w,
            Height = h,
            Margin = new Thickness(0, 0, 10, 10),
            CornerRadius = new CornerRadius(8),
            BorderBrush = (Brush)Resources["EntryCardBorder"],
            BorderThickness = new Thickness(1),
            Child = rootGrid,
            Tag = item.Id
        };

        if (!item.IsVideo)
            _ = DecodeThumbnailAsync(item.Photo, image, placeholder, (int)Math.Ceiling(w * 1.5), stop);

        return new TileParts(container, imageHost, tickBox, badgeTextBlock);
    }

    private void SyncTileVisual(ReviewItem item, bool uk)
    {
        if (!tilesById.TryGetValue(item.Id, out var parts)) return;
        bool ticked = state.IsTicked(item.Id);
        parts.ImageHost.Opacity = ticked ? 1.0 : 0.42;
        syncingInputs = true;
        parts.CheckBox.IsChecked = ticked;
        syncingInputs = false;
        if (parts.BadgeText != null)
            parts.BadgeText.Text = ImportReviewState.BadgeText(item.Kind, uk) ?? "";
    }

    private void HandleTileTick(string id, bool ticked)
    {
        if (!state.SetTicked(id, ticked)) return;
        ItemTickChanged?.Invoke(id, ticked);
        var item = state.Items.FirstOrDefault(i => string.Equals(i.Id, id, StringComparison.OrdinalIgnoreCase));
        if (item != null) SyncTileVisual(item, Strings.Uk);
        SyncHeaderAndFooter();
        if (state.IsLargeOpen) SyncLargeMetadata();
    }

    private void SyncLargeView()
    {
        SyncLargeMetadata();
        if (state.CurrentLargeItem is not { } item) return;

        largeCts.Cancel();
        largeCts.Dispose();
        largeCts = new CancellationTokenSource();
        var stop = largeCts.Token;

        LargeImage.Source = null;
        if (item.IsVideo)
        {
            LargePlaceholderText.Text = Strings.T(
                $"Video: {Path.GetFileName(item.Photo.Relative)}",
                $"Відео: {Path.GetFileName(item.Photo.Relative)}");
            LargePlaceholderText.Visibility = Visibility.Visible;
            return;
        }

        LargePlaceholderText.Text = Strings.T("Loading photo…", "Завантажуємо фото…");
        LargePlaceholderText.Visibility = Visibility.Visible;
        _ = DecodeLargeAsync(item.Photo, stop);
    }

    private void SyncLargeMetadata()
    {
        if (state.CurrentLargeItem is not { } item) return;
        bool uk = Strings.Uk;
        string T(string en, string ukText) => uk ? ukText : en;

        LargeTitleText.Text = item.IsVideo
            ? T("Include this video?", "Додати це відео?")
            : T("Include this photo?", "Додати це фото?");
        LargeSubtitleText.Text = T(
            "Use ← and → to browse. Press Space to include or remove the current item.",
            "Гортайте стрілками ← і →. Натисніть Пробіл, щоб додати або прибрати поточний матеріал.");

        string? badge = ImportReviewState.BadgeText(item.Kind, uk);
        LargeBadgeText.Text = badge ?? "";
        LargeBadgePill.Visibility = badge != null ? Visibility.Visible : Visibility.Collapsed;

        syncingInputs = true;
        LargeIncludeCheckBox.Content = item.IsVideo
            ? T("Include this video", "Додати це відео")
            : T("Include this photo", "Додати це фото");
        LargeIncludeCheckBox.IsChecked = state.IsTicked(item.Id);
        syncingInputs = false;

        LargePrevButton.Content = T("Previous", "Попереднє");
        LargePrevButton.IsEnabled = state.LargeIndex > 0;
        LargeNextButton.Content = T("Next", "Наступне");
        LargeNextButton.IsEnabled = state.LargeIndex + 1 < state.Items.Count;

        GuidanceText.Text = state.LargePositionText(uk);
    }

    private async Task DecodeThumbnailAsync(Photo photo, Image target, TextBlock placeholder, int decodeWidth, CancellationToken stop)
    {
        try
        {
            await decoders.WaitAsync(stop);
            try
            {
                var bitmap = await Task.Run(() => LoadBitmap(photo, decodeWidth), stop);
                if (stop.IsCancellationRequested || bitmap == null) return;
                target.Source = bitmap;
                placeholder.Visibility = Visibility.Collapsed;
            }
            finally { decoders.Release(); }
        }
        catch (OperationCanceledException) { }
        catch (Exception) { }
    }

    private async Task DecodeLargeAsync(Photo photo, CancellationToken stop)
    {
        try
        {
            var bitmap = await Task.Run(() => LoadBitmap(photo, 1400), stop);
            if (stop.IsCancellationRequested) return;
            if (bitmap != null)
            {
                LargeImage.Source = bitmap;
                LargePlaceholderText.Visibility = Visibility.Collapsed;
            }
            else
            {
                LargePlaceholderText.Text = Strings.T(
                    "Preview unavailable. Check the file or Windows codec.",
                    "Попередній перегляд недоступний. Перевірте файл або кодек Windows.");
                LargePlaceholderText.Visibility = Visibility.Visible;
            }
        }
        catch (OperationCanceledException) { }
        catch (Exception)
        {
            if (!stop.IsCancellationRequested)
            {
                LargePlaceholderText.Text = Strings.T(
                    "Preview unavailable. Check the file or Windows codec.",
                    "Попередній перегляд недоступний. Перевірте файл або кодек Windows.");
                LargePlaceholderText.Visibility = Visibility.Visible;
            }
        }
    }

    private static BitmapSource? LoadBitmap(Photo photo, int maxWidth)
    {
        try
        {
            using var stream = photo.Open();
            var bmp = new BitmapImage();
            bmp.BeginInit();
            bmp.CacheOption = BitmapCacheOption.OnLoad;
            bmp.DecodePixelWidth = Math.Max(160, maxWidth);
            bmp.StreamSource = stream;
            bmp.EndInit();
            bmp.Freeze();
            return bmp;
        }
        catch (Exception)
        {
            return null;
        }
    }

    private void Announce(string? text)
    {
        if (string.IsNullOrWhiteSpace(text) || string.Equals(text, lastAnnouncement, StringComparison.Ordinal)) return;
        lastAnnouncement = text;
        LiveAnnouncement.Text = text;
        if (UIElementAutomationPeer.FromElement(LiveAnnouncement) is { } peer)
            peer.RaiseAutomationEvent(AutomationEvents.LiveRegionChanged);
    }

    private void SizeSliderChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (syncingInputs) return;
        state.TileWidth = Math.Clamp(e.NewValue, ImportReviewState.MinTileWidth, ImportReviewState.MaxTileWidth);
        double w = state.TileWidth;
        double h = Math.Round(w / 1.48);
        foreach (var parts in tilesById.Values)
        {
            parts.Container.Width = w;
            parts.Container.Height = h;
        }
    }

    private void LargeIncludeChanged(object sender, RoutedEventArgs e)
    {
        if (syncingInputs || state.CurrentLargeItem is not { } item) return;
        HandleTileTick(item.Id, LargeIncludeCheckBox.IsChecked == true);
    }

    private void LargePrevClick(object sender, RoutedEventArgs e)
    {
        if (state.MoveLarge(-1)) SyncLargeView();
    }

    private void LargeNextClick(object sender, RoutedEventArgs e)
    {
        if (state.MoveLarge(1)) SyncLargeView();
    }

    private void LargeDoneClick(object sender, RoutedEventArgs e)
    {
        state.CloseLarge();
        Sync();
    }

    private void ViewPreviewKeyDown(object sender, KeyEventArgs e)
    {
        if (!state.IsLargeOpen) return;
        switch (e.Key)
        {
            case Key.Left:
                if (state.MoveLarge(-1)) SyncLargeView();
                e.Handled = true;
                break;
            case Key.Right:
                if (state.MoveLarge(1)) SyncLargeView();
                e.Handled = true;
                break;
            case Key.Space:
                if (state.CurrentLargeItem is { } item)
                    HandleTileTick(item.Id, !state.IsTicked(item.Id));
                e.Handled = true;
                break;
            case Key.Escape:
                state.CloseLarge();
                Sync();
                e.Handled = true;
                break;
        }
    }

    private void OptionsButtonClick(object sender, RoutedEventArgs e)
    {
        OptionsMenu.PlacementTarget = OptionsButton;
        OptionsMenu.IsOpen = true;
    }

    private void ToggleLargeTextClick(object sender, RoutedEventArgs e)
    {
        entryState.LargeText = !entryState.LargeText;
        Sync();
    }

    private void UseClassicClick(object sender, RoutedEventArgs e) => UseClassicRequested?.Invoke();
    private void BackClick(object sender, RoutedEventArgs e) => BackRequested?.Invoke();
    private void SendClick(object sender, RoutedEventArgs e) => SendRequested?.Invoke();
}
