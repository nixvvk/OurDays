using System.Windows;
using System.Windows.Automation;
using System.Windows.Automation.Peers;
using System.Windows.Controls;
using System.Windows.Media;
using OurDays.Import;

namespace OurDays.Desktop;

/// Native .NET 10 WPF Fluent view for Step 12 Sending, Background Handoff, Paused, and Finished pages.
/// Keeps StopSendingButton as a non-accent secondary button (Card 150 rule) and shows
/// "You can close this window" only when state.CanCloseWindow is true.
public partial class ImportSendView : UserControl
{
    private const string FluentLightUri = "pack://application:,,,/PresentationFramework.Fluent;component/Themes/Fluent.Light.xaml";
    private const string FluentDarkUri = "pack://application:,,,/PresentationFramework.Fluent;component/Themes/Fluent.Dark.xaml";
    private const string FluentHcUri = "pack://application:,,,/PresentationFramework.Fluent;component/Themes/Fluent.HC.xaml";

    private readonly ImportEntryState entryState;
    private readonly ImportSendState state;
    private string? lastAnnouncement;

    public string BuildLabel { get; set; } = "Our Days";

    public event Action? StopSendingRequested;
    public event Action? CloseBackgroundRequested;
    public event Action? ResumeRequested;
    public event Action? BackToReviewRequested;
    public event Action? OpenAlbumRequested;
    public event Action? ReviewWaitingRequested;
    public event Action? DoneRequested;
    public event Action? OpenSettingsRequested;
    public event Action? StartOverRequested;
    public event Action? UseClassicRequested;

    public ImportSendView(ImportEntryState entryState, ImportSendState state)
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
    }

    public void Sync()
    {
        bool uk = Strings.Uk;
        string T(string en, string ukText) => uk ? ukText : en;

        FontSize = entryState.LargeText ? 19 : 14;
        TitleText.FontSize = entryState.LargeText ? 34 : 28;
        StatusLine.Text = entryState.StatusLineWithoutStep(BuildLabel, uk);
        AutomationProperties.SetName(OptionsButton, T("Import options", "Параметри імпорту"));
        OptionsButton.ToolTip = T("Import options", "Параметри імпорту");

        bool activeSend = state.Phase is SendPhase.Uploading or SendPhase.BackgroundHandoff;
        SettingsMenuItem.Header = T("Import settings…", "Параметри імпорту…");
        SettingsMenuItem.IsEnabled = !activeSend;
        StartOverMenuItem.Header = T("Start over…", "Почати спочатку…");
        StartOverMenuItem.IsEnabled = !activeSend;
        LargerTextMenuItem.Header = entryState.LargeText ? T("Normal text", "Звичайний текст") : T("Larger text", "Більший текст");
        ClassicLayoutMenuItem.Header = T("Use previous layout", "Повернутися до попереднього вигляду");
        ClassicLayoutMenuItem.IsEnabled = !activeSend;
        ClassicLayoutMenuItem.Visibility = Visibility.Visible;
        ClassicSeparator.Visibility = Visibility.Visible;

        TitleText.Text = state.HeadingText(uk);
        SubtitleText.Text = state.SubtitleText(uk);
        SubtitleText.Visibility = string.IsNullOrWhiteSpace(SubtitleText.Text) ? Visibility.Collapsed : Visibility.Visible;
        SectionHeading.Text = state.SectionHeadingText(uk);
        SectionHeading.Visibility = string.IsNullOrWhiteSpace(SectionHeading.Text) ? Visibility.Collapsed : Visibility.Visible;

        UploadingPanel.Visibility = state.Phase == SendPhase.Uploading ? Visibility.Visible : Visibility.Collapsed;
        BackgroundPanel.Visibility = state.Phase == SendPhase.BackgroundHandoff ? Visibility.Visible : Visibility.Collapsed;
        PausedPanel.Visibility = state.Phase == SendPhase.Paused ? Visibility.Visible : Visibility.Collapsed;
        FinishedPanel.Visibility = state.Phase is SendPhase.Finished or SendPhase.HandedOffClosed ? Visibility.Visible : Visibility.Collapsed;

        // Footer reset
        BackToReviewButton.Visibility = Visibility.Collapsed;
        StartOverButton.Visibility = Visibility.Collapsed;
        StopSendingButton.Visibility = Visibility.Collapsed;
        CloseBackgroundButton.Visibility = Visibility.Collapsed;
        ResumeButton.Visibility = Visibility.Collapsed;
        OpenAlbumPrimaryButton.Visibility = Visibility.Collapsed;
        DoneButton.Visibility = Visibility.Collapsed;
        FooterGuidance.Text = "";
        FooterGuidance.Visibility = Visibility.Collapsed;

        switch (state.Phase)
        {
            case SendPhase.Uploading:
                SyncUploading(T);
                break;
            case SendPhase.BackgroundHandoff:
                SyncBackground(T, uk);
                break;
            case SendPhase.Paused:
                SyncPaused(T);
                break;
            case SendPhase.Finished:
            case SendPhase.HandedOffClosed:
                SyncFinished(T, uk);
                break;
        }

        Announce(TitleText.Text);
    }

    private void SyncUploading(Func<string, string, string> T)
    {
        UploadHeadlineText.Text = state.StatusHeadline;
        UploadDetailText.Text = state.StatusDetail;
        UploadProgressBar.IsIndeterminate = state.IsIndeterminate;
        if (!state.IsIndeterminate) UploadProgressBar.Value = state.ProgressPercent;
        AutomationProperties.SetName(UploadProgressBar, UploadHeadlineText.Text);

        UploadRetryText.Text = state.RetryNotice ?? "";
        UploadRetryText.Visibility = string.IsNullOrWhiteSpace(state.RetryNotice) ? Visibility.Collapsed : Visibility.Visible;

        KeepOpenCard.Visibility = Visibility.Visible;
        KeepOpenTitle.Text = T("Keep this window open", "Не закривайте це вікно");
        KeepOpenSubtitle.Text = T(
            "Keep your PC awake and connected until all files reach the album.",
            "Залиште ПК увімкненим і в мережі, доки всі файли не дійдуть до альбому.");

        FirstPhotosCard.Visibility = state.ShowFirstPhotosReadyCard ? Visibility.Visible : Visibility.Collapsed;
        FirstPhotosTitle.Text = T("Your first photos are ready", "Перші фото вже готові");
        FirstPhotosSubtitle.Text = T("You can already browse the album.", "Ви вже можете переглядати альбом.");
        FirstPhotosOpenButton.Content = T("Open album", "Відкрити альбом");

        FooterGuidance.Text = T("You can resume later.", "Можна продовжити пізніше.");
        FooterGuidance.Visibility = Visibility.Visible;
        StopSendingButton.Content = T("Stop sending", "Зупинити надсилання");
        StopSendingButton.Visibility = Visibility.Visible;
    }

    private void SyncBackground(Func<string, string, string> T, bool uk)
    {
        // Only visible when state.CanCloseWindow is true.
        CanCloseCard.Visibility = state.CanCloseWindow ? Visibility.Visible : Visibility.Collapsed;
        CanCloseTitle.Text = T("You can close this window", "Це вікно можна закрити");
        CanCloseSubtitle.Text = T(
            "The album will finish organizing in the background.",
            "Альбом завершить упорядкування у фоновому режимі.");

        ProcessingStagesPanel.Children.Clear();
        if (state.Stages.Count > 0)
        {
            BackgroundStagesCard.Visibility = Visibility.Visible;
            BackgroundStagesSummary.Text = T(
                "Organizing your photos on the album server:",
                "Упорядковуємо ваші фото на сервері альбому:");
            foreach (var stage in state.Stages)
            {
                bool stageDone = stage.Done == stage.Total && !stage.Failed;
                string icon = stage.Failed ? "!" : stageDone ? "✓" : stage.Active ? "●" : "○";
                var row = new DockPanel { Margin = new Thickness(0, 6, 0, 2) };
                var countText = new TextBlock
                {
                    Text = $"{ImportEntryState.FormatCount(stage.Done, uk)} / {ImportEntryState.FormatCount(stage.Total, uk)}",
                    FontWeight = FontWeights.SemiBold,
                    Margin = new Thickness(8, 0, 0, 0)
                };
                countText.SetResourceReference(TextBlock.ForegroundProperty, "EntryTextFg");
                DockPanel.SetDock(countText, Dock.Right);
                row.Children.Add(countText);

                var stageLabel = new TextBlock { Text = $"{icon}  {stage.Label(uk)}", TextWrapping = TextWrapping.Wrap };
                stageLabel.SetResourceReference(TextBlock.ForegroundProperty, stage.Failed ? "EntryWarnFg" : "EntryMutedFg");
                row.Children.Add(stageLabel);
                ProcessingStagesPanel.Children.Add(row);
                ProcessingStagesPanel.Children.Add(new ProgressBar
                {
                    Minimum = 0,
                    Maximum = Math.Max(1, stage.Total),
                    Value = Math.Min(stage.Done, stage.Total),
                    Height = 6,
                    Margin = new Thickness(0, 0, 0, 4)
                });
            }
        }
        else if (state.BgTotal > 0)
        {
            BackgroundStagesCard.Visibility = Visibility.Visible;
            BackgroundStagesSummary.Text = T(
                $"Checked by the album: {ImportEntryState.FormatCount(state.BgChecked, false)} of {ImportEntryState.FormatCount(state.BgTotal, false)}",
                $"Перевірено альбомом: {ImportEntryState.FormatCount(state.BgChecked, true)} із {ImportEntryState.FormatCount(state.BgTotal, true)}");
            ProcessingStagesPanel.Children.Add(new ProgressBar
            {
                Minimum = 0,
                Maximum = Math.Max(1, state.BgTotal),
                Value = Math.Min(state.BgChecked, state.BgTotal),
                Height = 6,
                Margin = new Thickness(0, 2, 0, 2)
            });
        }
        else
        {
            BackgroundStagesCard.Visibility = Visibility.Collapsed;
        }

        BackgroundBrowseCard.Visibility = state.ShowFirstPhotosReadyCard ? Visibility.Visible : Visibility.Collapsed;
        BackgroundBrowseTitle.Text = T("Your first photos are ready", "Перші фото вже готові");
        BackgroundBrowseSubtitle.Text = T("You can browse them while the album finishes.", "Можете переглядати їх, доки альбом завершує роботу.");
        BackgroundOpenAlbumButton.Content = T("Open album", "Відкрити альбом");

        CloseBackgroundButton.Content = T("Close", "Закрити");
        CloseBackgroundButton.Visibility = Visibility.Visible;
    }

    private void SyncPaused(Func<string, string, string> T)
    {
        PausedCardTitle.Text = state.IsProcessingOnAlbumResume
            ? T("Files are on the album server", "Файли вже на сервері альбому")
            : T("Your choices are saved", "Ваш вибір збережено");
        PausedCardSubtitle.Text = state.IsProcessingOnAlbumResume
            ? T("Check progress again without sending more files.", "Перевірте стан імпорту ще раз без повторного надсилання.")
            : T("Earlier batches stay in the album. You can continue where you left off.", "Попередні партії залишаються в альбомі. Можна продовжити з місця зупинки.");

        BackToReviewButton.Content = T("Back to review", "Назад до перегляду");
        BackToReviewButton.Visibility = state.CanReturnToReview ? Visibility.Visible : Visibility.Collapsed;

        StartOverButton.Content = T("Start over", "Почати спочатку");
        StartOverButton.Visibility = Visibility.Visible;

        ResumeButton.Content = state.IsProcessingOnAlbumResume
            ? T("Check progress", "Перевірити стан")
            : T("Resume import", "Продовжити імпорт");
        ResumeButton.Visibility = Visibility.Visible;
    }

    private void SyncFinished(Func<string, string, string> T, bool uk)
    {
        if (state.Phase == SendPhase.HandedOffClosed)
        {
            AddedCard.Visibility = Visibility.Visible;
            AddedCardTitle.Text = T("All selected files reached the album", "Усі вибрані файли надійшли до альбому");
            AddedCardSubtitle.Text = T(
                "You can close Our Days now, or reopen later to check the final counts.",
                "Можна закрити Our Days зараз або відкрити пізніше, щоб перевірити підсумки.");
            WaitingCard.Visibility = Visibility.Collapsed;
            AlreadyCard.Visibility = Visibility.Collapsed;
            AttentionCard.Visibility = Visibility.Collapsed;
        }
        else
        {
            AddedCard.Visibility = Visibility.Visible;
            AddedCardTitle.Text = state.AddedCardTitle(uk);
            AddedCardSubtitle.Text = state.AddedCardSubtitle(uk);

            WaitingCard.Visibility = state.WaitingTotal > 0 ? Visibility.Visible : Visibility.Collapsed;
            if (state.WaitingTotal > 0)
            {
                WaitingCardTitle.Text = state.WaitingCardTitle(uk);
                WaitingCardSubtitle.Text = state.WaitingCardSubtitle(uk);
                ReviewWaitingButton.Content = state.ReviewWaitingButtonText(uk);
            }

            AlreadyCard.Visibility = state.AlreadyTotal > 0 ? Visibility.Visible : Visibility.Collapsed;
            if (state.AlreadyTotal > 0)
            {
                AlreadyCardTitle.Text = state.AlreadyCardTitle(uk);
                AlreadyCardSubtitle.Text = state.AlreadyCardSubtitle(uk);
            }

            string attention = state.AttentionDetailsText(uk);
            AttentionCard.Visibility = string.IsNullOrWhiteSpace(attention) ? Visibility.Collapsed : Visibility.Visible;
            if (!string.IsNullOrWhiteSpace(attention))
            {
                AttentionCardTitle.Text = T("Notes from this import", "Примітки до цього імпорту");
                AttentionCardBody.Text = attention;
            }
        }

        StartOverButton.Content = T("Start over", "Почати спочатку");
        StartOverButton.Visibility = Visibility.Visible;

        OpenAlbumPrimaryButton.Content = T("Open album", "Відкрити альбом");
        OpenAlbumPrimaryButton.Visibility = Visibility.Visible;

        DoneButton.Content = T("Done", "Готово");
        DoneButton.Visibility = Visibility.Visible;
    }

    private void Announce(string text)
    {
        if (string.IsNullOrWhiteSpace(text) || string.Equals(lastAnnouncement, text, StringComparison.Ordinal)) return;
        lastAnnouncement = text;
        LiveAnnouncement.Text = text;
        if (UIElementAutomationPeer.FromElement(LiveAnnouncement) is AutomationPeer peer)
            peer.RaiseAutomationEvent(AutomationEvents.LiveRegionChanged);
    }

    private void OptionsButtonClick(object sender, RoutedEventArgs e)
    {
        OptionsMenu.PlacementTarget = OptionsButton;
        OptionsMenu.IsOpen = true;
    }

    private void OpenSettingsClick(object sender, RoutedEventArgs e) => OpenSettingsRequested?.Invoke();
    private void StartOverClick(object sender, RoutedEventArgs e) => StartOverRequested?.Invoke();

    private void ToggleLargeTextClick(object sender, RoutedEventArgs e)
    {
        entryState.LargeText = !entryState.LargeText;
        Sync();
    }

    private void UseClassicClick(object sender, RoutedEventArgs e) => UseClassicRequested?.Invoke();
    private void StopSendingClick(object sender, RoutedEventArgs e) => StopSendingRequested?.Invoke();
    private void CloseBackgroundClick(object sender, RoutedEventArgs e) => CloseBackgroundRequested?.Invoke();
    private void ResumeClick(object sender, RoutedEventArgs e) => ResumeRequested?.Invoke();
    private void BackToReviewClick(object sender, RoutedEventArgs e) => BackToReviewRequested?.Invoke();
    private void OpenAlbumClick(object sender, RoutedEventArgs e) => OpenAlbumRequested?.Invoke();
    private void ReviewWaitingClick(object sender, RoutedEventArgs e) => ReviewWaitingRequested?.Invoke();
    private void DoneClick(object sender, RoutedEventArgs e) => DoneRequested?.Invoke();
}
