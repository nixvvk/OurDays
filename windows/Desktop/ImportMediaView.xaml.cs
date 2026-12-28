using System.Windows;
using System.Windows.Automation;
using System.Windows.Automation.Peers;
using System.Windows.Controls;
using System.Windows.Media;
using OurDays.Import;

namespace OurDays.Desktop;

/// Native .NET 10 WPF Fluent view for Step 10 (Media choices + single-bar Checking progress).
public partial class ImportMediaView : UserControl
{
    private const string FluentLightUri = "pack://application:,,,/PresentationFramework.Fluent;component/Themes/Fluent.Light.xaml";
    private const string FluentDarkUri = "pack://application:,,,/PresentationFramework.Fluent;component/Themes/Fluent.Dark.xaml";
    private const string FluentHcUri = "pack://application:,,,/PresentationFramework.Fluent;component/Themes/Fluent.HC.xaml";

    private static readonly string[] MediaModes = [MediaChoice.Photos, MediaChoice.Videos, MediaChoice.Both];

    private readonly ImportEntryState entryState;
    private readonly ImportMediaState state;
    private bool syncingInputs;
    private string? lastAnnouncement;

    public string BuildLabel { get; set; } = "Our Days";

    public event Action<string>? MediaModeChanged;
    public event Action<DateOnly?>? StartDatePicked;
    public event Action? UseOtherDateRequested;
    public event Action<int>? MinimumPeopleChanged;
    public event Action<bool>? IncludePetsToggled;
    public event Action<bool>? IncludeArchivedToggled;
    public event Action<bool>? LongVideosToggled;
    public event Action<bool>? FamilySearchToggled;
    public event Action? EditPeopleRequested;
    public event Action? CheckSelectionRequested;
    public event Action? StopCheckRequested;
    public event Action? ReviewNowRequested;
    public event Action? BackRequested;
    public event Action? OpenSettingsRequested;
    public event Action? StartOverRequested;
    public event Action? UseClassicRequested;

    public ImportMediaView(ImportEntryState entryState, ImportMediaState state)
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
        StatusLine.Text = entryState.StepStatusLine(BuildLabel, uk, stepOverride: state.StepNumber);

        AutomationProperties.SetName(OptionsButton, T("Import options", "Параметри імпорту"));
        OptionsButton.ToolTip = T("Import options", "Параметри імпорту");
        SettingsMenuItem.Header = T("Import settings…", "Параметри імпорту…");
        SettingsMenuItem.IsEnabled = !state.IsChecking;
        StartOverMenuItem.Header = T("Start over…", "Почати спочатку…");
        StartOverMenuItem.IsEnabled = !state.IsChecking;
        LargerTextMenuItem.Header = entryState.LargeText ? T("Standard text", "Звичайний текст") : T("Larger text", "Більший текст");
        ClassicLayoutMenuItem.Header = T("Use previous layout", "Попередній вигляд");
        ClassicLayoutMenuItem.Visibility = state.IsChecking ? Visibility.Collapsed : Visibility.Visible;
        ClassicSeparator.Visibility = state.IsChecking ? Visibility.Collapsed : Visibility.Visible;

        string sourceLabel = entryState.SourceKind == EntrySourceKind.Takeout
            ? "Google Photos Takeout"
            : T("Photo folder on this PC", "Папка з фото на цьому ПК");
        SectionHeading.Text = sourceLabel;

        SelectionPanel.Visibility = state.IsChecking ? Visibility.Collapsed : Visibility.Visible;
        CheckingPanel.Visibility = state.IsChecking ? Visibility.Visible : Visibility.Collapsed;

        if (state.IsChecking)
        {
            SyncCheckingView(uk, T);
            return;
        }

        SyncSelectionView(uk, T);
    }

    private void SyncSelectionView(bool uk, Func<string, string, string> T)
    {
        var sel = state.Selection;

        TitleText.Text = T("Choose what to check", "Що перевірити");
        SubtitleText.Text = state.FamilySearchEnabled
            ? T("You review the selection before sending the originals.",
                "Перед надсиланням оригіналів ви переглянете вибір.")
            : T("Nothing is sent yet. You review the selection first.",
                "Поки що нічого не надіслано. Спершу ви переглянете вибір.");

        // Card 1: Media choice
        MediaCardTitle.Text = state.MediaChoiceTitle(uk);
        MediaCardSubtitle.Text = state.HasUnfinishedWork
            ? T("Finish the photo import before adding videos.", "Завершіть імпорт фото перед додаванням відео.")
            : T("Choose one or both.", "Виберіть одне або обидва.");

        syncingInputs = true;
        MediaChoiceCombo.ItemsSource = new[]
        {
            T("Photos only", "Лише фото"),
            T("Videos only", "Лише відео"),
            T("Photos and videos", "Фото й відео")
        };
        MediaChoiceCombo.SelectedIndex = Math.Max(0, Array.IndexOf(MediaModes, state.MediaMode));
        MediaChoiceCombo.IsEnabled = !state.HasUnfinishedWork;
        AutomationProperties.SetName(MediaChoiceCombo, T("What to import", "Що імпортувати"));

        VideoDetailsPanel.Visibility = state.WantsVideos ? Visibility.Visible : Visibility.Collapsed;
        LongVideosCheckBox.Content = T("Include videos longer than 10 minutes", "Додати відео довші за 10 хвилин");
        LongVideosCheckBox.IsChecked = state.IncludeLongVideos;
        LongVideosCheckBox.Visibility = state.VideosSupported && !state.HasUnfinishedWork ? Visibility.Visible : Visibility.Collapsed;

        string? videoWarn = state.VideoAvailabilityWarning(uk);
        if (videoWarn != null)
        {
            VideoInfoNote.Text = videoWarn;
        }
        else if (state.VideosSupported)
        {
            int videoCount = state.VideoLibrary?.Photos.Count ?? 0;
            string prefix = videoCount > 0
                ? T($"Videos found: {ImportEntryState.FormatCount(videoCount, false)}. ",
                    $"Знайдено відео: {ImportEntryState.FormatCount(videoCount, true)}. ")
                : "";
            VideoInfoNote.Text = prefix + T(
                "Photo rules don’t filter videos. The album checks videos privately before adding them.",
                "Правила для фото не фільтрують відео. Альбом приватно перевірить відео перед додаванням.");
        }
        else
        {
            VideoInfoNote.Text = T(
                "Videos in this folder will be checked before anything is sent.",
                "Відео в цій папці буде перевірено перед надсиланням.");
        }

        // Card 2: Dates
        DatesCardTitle.Text = state.DatesTitle(uk);
        DatesCardSubtitle.Text = state.DatesSubtitle(uk);
        ChangeDatesButton.Content = state.DatesExpanded ? T("Done", "Готово") : T("Change…", "Змінити…");
        DatesEditorPanel.Visibility = state.DatesExpanded ? Visibility.Visible : Visibility.Collapsed;
        StartDateLabel.Text = T("Start from:", "Почати з:");
        StartDatePicker.SelectedDate = sel?.StartDate is { } d ? d.ToDateTime(TimeOnly.MinValue) : null;
        AllYearsButton.Content = T("All years", "Усі роки");
        AllYearsButton.IsEnabled = sel?.StartDate != null;
        if (state.OtherExportStart is { } otherDay)
        {
            string formatted = uk
                ? otherDay.ToString("d MMMM yyyy", System.Globalization.CultureInfo.GetCultureInfo("uk-UA"))
                : otherDay.ToString("d MMMM yyyy", System.Globalization.CultureInfo.GetCultureInfo("en-GB"));
            UseOtherDateButton.Content = T($"Use {formatted}", $"Взяти {formatted}");
            UseOtherDateButton.Visibility = Visibility.Visible;
        }
        else
        {
            UseOtherDateButton.Visibility = Visibility.Collapsed;
        }

        // Card 3: People and rules
        PeopleRulesCard.Visibility = state.VideosOnly ? Visibility.Collapsed : Visibility.Visible;
        PeopleCardTitle.Text = T("People and rules", "Люди й правила");
        PeopleCardSubtitle.Text = state.PeopleRulesSummary(uk);
        ChangeRulesButton.Content = state.RulesExpanded ? T("Done", "Готово") : T("Change…", "Змінити…");
        RulesEditorPanel.Visibility = state.RulesExpanded ? Visibility.Visible : Visibility.Collapsed;
        MinimumLabel.Text = T("People per photo", "Людей на фото");
        MinimumCombo.ItemsSource = new[]
        {
            T("At least one", "Принаймні одна"),
            T("At least two", "Принаймні дві")
        };
        MinimumCombo.SelectedIndex = Math.Clamp((sel?.Minimum ?? 1) - 1, 0, 1);
        AutomationProperties.SetName(MinimumCombo, MinimumLabel.Text);

        MinimumHintText.Text = T(
            "Two different people, or one person and an included pet. This applies “Only together” to everyone.",
            "Дві різні людини або одна людина й доданий улюбленець. Це застосовує «Лише з іншими» до всіх.");
        MinimumHintText.Visibility = sel?.Minimum == 2 ? Visibility.Visible : Visibility.Collapsed;

        IncludePetsCheckBox.Content = T("Include pets", "Додати улюбленців");
        IncludePetsCheckBox.IsChecked = sel?.IncludePets ?? true;
        IncludeArchivedCheckBox.Content = T("Include archived photos", "Додати архівні фото");
        IncludeArchivedCheckBox.IsChecked = sel?.IncludeArchived ?? false;
        IncludeArchivedCheckBox.Visibility = sel?.Library.IsTakeout == true ? Visibility.Visible : Visibility.Collapsed;
        EditPeopleButton.Content = T("Edit people…", "Змінити людей…");

        // Card 4: Find family in photos without names (/api/import/look)
        if (state.CanOfferFamilySearch)
        {
            FamilySearchCard.Visibility = Visibility.Visible;
            FamilySearchCheckBox.Visibility = Visibility.Visible;
            FamilySearchCheckBox.Content = T("Find family in photos without names", "Знайти родину на фото без імен");
            FamilySearchCheckBox.IsChecked = state.FamilySearchOn;
            FamilySearchTitle.Visibility = Visibility.Collapsed;
            FamilySearchSubtitle.Text = T(
                "The album looks at small copies and keeps none. Only photos that show your family are sent.",
                "Альбом переглядає малі копії й жодної не зберігає. Надсилаються лише фото з вашою родиною.");
            string? searchNotice = state.FamilySearchNotice(uk);
            FamilySearchStatusNote.Text = searchNotice ?? "";
            FamilySearchStatusNote.Visibility = !string.IsNullOrWhiteSpace(searchNotice) ? Visibility.Visible : Visibility.Collapsed;
        }
        else if (state.ShowFamilySearchLearningNote)
        {
            FamilySearchCard.Visibility = Visibility.Visible;
            FamilySearchCheckBox.Visibility = Visibility.Collapsed;
            FamilySearchTitle.Text = T("Photos without names", "Фото без імен");
            FamilySearchTitle.Visibility = Visibility.Visible;
            FamilySearchSubtitle.Text = FamilyLookRunner.EndSentence(LookEnd.Learning, null, uk);
            FamilySearchStatusNote.Visibility = Visibility.Collapsed;
        }
        else if (state.ShowFamilySearchNeedsCodeNote)
        {
            FamilySearchCard.Visibility = Visibility.Visible;
            FamilySearchCheckBox.Visibility = Visibility.Collapsed;
            FamilySearchTitle.Text = T("Photos without names", "Фото без імен");
            FamilySearchTitle.Visibility = Visibility.Visible;
            FamilySearchSubtitle.Text = T(
                "Connect with a code to search photos without names.",
                "Під’єднайтеся за кодом, щоб шукати родину на фото без імен.");
            FamilySearchStatusNote.Visibility = Visibility.Collapsed;
        }
        else
        {
            FamilySearchCard.Visibility = Visibility.Collapsed;
            FamilySearchCheckBox.Visibility = Visibility.Collapsed;
            FamilySearchTitle.Visibility = Visibility.Collapsed;
            FamilySearchStatusNote.Visibility = Visibility.Collapsed;
        }
        syncingInputs = false;

        // Warning card & privacy note
        string? warning = state.CheckError ?? (state.VideosOnly ? videoWarn : null);
        MediaWarningText.Text = warning ?? "";
        MediaWarningCard.Visibility = !string.IsNullOrWhiteSpace(warning) ? Visibility.Visible : Visibility.Collapsed;

        PrivacyNoteText.Text = T(
            "Hidden photos stay out. Review private items yourself before sharing.",
            "Приховані фото пропускаються. Перед надсиланням перевірте приватні матеріали.");
        PrivacyNoteText.Visibility = state.VideosOnly ? Visibility.Collapsed : Visibility.Visible;

        // Footer: Back on left, guidance + Check selection on right
        BackButton.Content = T("Back", "Назад");
        BackButton.Visibility = Visibility.Visible;
        BackButton.IsEnabled = true;
        StopButton.Visibility = Visibility.Collapsed;
        ReviewNowButton.Visibility = Visibility.Collapsed;
        CheckSelectionButton.Visibility = Visibility.Visible;

        string? blocked = state.BlockedReason(uk);
        GuidanceText.Text = blocked ?? T("Your choices are saved.", "Ваш вибір збережено.");
        GuidanceText.Visibility = Visibility.Visible;
        CheckSelectionButton.Content = T("Check selection", "Перевірити вибір");
        CheckSelectionButton.IsEnabled = blocked == null;

        Announce(warning ?? blocked);
    }

    private void SyncCheckingView(bool uk, Func<string, string, string> T)
    {
        TitleText.Text = state.CheckingPageTitle(uk);
        SubtitleText.Text = state.CheckPhase == MediaCheckPhase.FamilySearch
            ? T("Family search is on. The album compares small previews of unnamed photos. No originals sent.",
                "Пошук родини ввімкнено. Альбом порівнює малі копії фото без імен. Оригінали не надсилаються.")
            : state.VideosOnly
                ? T("We check your videos before anything is sent.",
                    "Ми перевіряємо ваші відео перед надсиланням.")
                : state.WantsVideos && state.VideosSupported
                    ? T("We check your photos and videos before anything is sent.",
                        "Ми перевіряємо ваші фото й відео перед надсиланням.")
                    : T("We check your photos before anything is sent.",
                        "Ми перевіряємо ваші фото перед надсиланням.");

        string statusTitle = state.CheckingStatusTitle(uk);
        CheckStatusTitle.Text = statusTitle;
        CheckStatusDetail.Text = state.CheckingStatusDetail(uk);

        CheckProgressBar.IsIndeterminate = state.IsIndeterminate;
        if (!state.IsIndeterminate)
        {
            CheckProgressBar.Maximum = state.CheckTotal;
            CheckProgressBar.Value = Math.Min(state.CheckDone, state.CheckTotal);
        }
        AutomationProperties.SetName(CheckProgressBar, statusTitle);

        WhyTimeTitle.Text = T("Why this takes time", "Чому це потребує часу");
        WhyTimeDetail.Text = state.WhyTakesTimeDetail(uk);
        WhyTimeIcon.Data = Geometry.Parse(state.CheckPhase == MediaCheckPhase.FamilySearch
            ? "M10.5,4 A6.5,6.5 0 1 1 10.49,4 Z M15.5,15.5 L20,20"
            : "M4,5 A2,2 0 0 1 6,3 L18,3 A2,2 0 0 1 20,5 L20,17 A2,2 0 0 1 18,19 L6,19 A2,2 0 0 1 4,17 Z M10,8 L16,11 L10,14 Z");

        bool showSearchNote = state.CheckPhase == MediaCheckPhase.FamilySearch;
        CheckingSearchNote.Text = state.CanReviewNow
            ? T("The search continues while you review. Stop keeps your choices and the album’s saved answers.",
                "Пошук триватиме під час перегляду. Зупинка збереже ваш вибір і вже отримані відповіді альбому.")
            : T("Stop keeps your choices and the album’s saved answers. The next check continues from there.",
                "Після зупинки ваш вибір і збережені відповіді альбому залишаться. Наступна перевірка продовжиться з цього місця.");
        CheckingSearchNote.Visibility = showSearchNote ? Visibility.Visible : Visibility.Collapsed;

        // Footer during check: non-primary Stop on LEFT; Review selection now OR calm note on RIGHT
        BackButton.Visibility = Visibility.Collapsed;
        StopButton.Content = T("Stop", "Зупинити");
        StopButton.Visibility = Visibility.Visible;
        StopButton.IsEnabled = true;
        CheckSelectionButton.Visibility = Visibility.Collapsed;

        if (state.CanReviewNow)
        {
            GuidanceText.Visibility = Visibility.Collapsed;
            ReviewNowButton.Content = T("Review selection now", "Переглянути вибір зараз");
            ReviewNowButton.Visibility = Visibility.Visible;
            ReviewNowButton.IsEnabled = true;
        }
        else
        {
            ReviewNowButton.Visibility = Visibility.Collapsed;
            GuidanceText.Text = T("Stopping keeps your choices.", "Після зупинки ваш вибір збережеться.");
            GuidanceText.Visibility = Visibility.Visible;
        }

        Announce(TitleText.Text);
    }

    private void Announce(string? text)
    {
        if (string.IsNullOrWhiteSpace(text) || string.Equals(text, lastAnnouncement, StringComparison.Ordinal)) return;
        lastAnnouncement = text;
        LiveAnnouncement.Text = text;
        if (UIElementAutomationPeer.FromElement(LiveAnnouncement) is { } peer)
            peer.RaiseAutomationEvent(AutomationEvents.LiveRegionChanged);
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

    private void OpenSettingsClick(object sender, RoutedEventArgs e) => OpenSettingsRequested?.Invoke();
    private void StartOverClick(object sender, RoutedEventArgs e) => StartOverRequested?.Invoke();
    private void UseClassicClick(object sender, RoutedEventArgs e) => UseClassicRequested?.Invoke();

    private void MediaChoiceChanged(object sender, SelectionChangedEventArgs e)
    {
        if (syncingInputs || MediaChoiceCombo.SelectedIndex < 0 || MediaChoiceCombo.SelectedIndex >= MediaModes.Length) return;
        MediaModeChanged?.Invoke(MediaModes[MediaChoiceCombo.SelectedIndex]);
    }

    private void LongVideosChanged(object sender, RoutedEventArgs e)
    {
        if (syncingInputs) return;
        LongVideosToggled?.Invoke(LongVideosCheckBox.IsChecked == true);
    }

    private void FamilySearchChanged(object sender, RoutedEventArgs e)
    {
        if (syncingInputs) return;
        FamilySearchToggled?.Invoke(FamilySearchCheckBox.IsChecked == true);
    }

    private void ToggleDatesClick(object sender, RoutedEventArgs e)
    {
        state.DatesExpanded = !state.DatesExpanded;
        Sync();
    }

    private void StartDateChanged(object? sender, SelectionChangedEventArgs e)
    {
        if (syncingInputs) return;
        DateOnly? picked = StartDatePicker.SelectedDate is { } dt ? DateOnly.FromDateTime(dt) : null;
        StartDatePicked?.Invoke(picked);
    }

    private void ClearDateClick(object sender, RoutedEventArgs e) => StartDatePicked?.Invoke(null);
    private void UseOtherDateClick(object sender, RoutedEventArgs e) => UseOtherDateRequested?.Invoke();

    private void ToggleRulesClick(object sender, RoutedEventArgs e)
    {
        state.RulesExpanded = !state.RulesExpanded;
        Sync();
    }

    private void MinimumChanged(object sender, SelectionChangedEventArgs e)
    {
        if (syncingInputs || MinimumCombo.SelectedIndex < 0) return;
        MinimumPeopleChanged?.Invoke(MinimumCombo.SelectedIndex + 1);
    }

    private void IncludePetsChanged(object sender, RoutedEventArgs e)
    {
        if (syncingInputs) return;
        IncludePetsToggled?.Invoke(IncludePetsCheckBox.IsChecked == true);
    }

    private void IncludeArchivedChanged(object sender, RoutedEventArgs e)
    {
        if (syncingInputs) return;
        IncludeArchivedToggled?.Invoke(IncludeArchivedCheckBox.IsChecked == true);
    }

    private void EditPeopleClick(object sender, RoutedEventArgs e) => EditPeopleRequested?.Invoke();
    private void CheckSelectionClick(object sender, RoutedEventArgs e) => CheckSelectionRequested?.Invoke();
    private void StopClick(object sender, RoutedEventArgs e) => StopCheckRequested?.Invoke();
    private void ReviewNowClick(object sender, RoutedEventArgs e) => ReviewNowRequested?.Invoke();
    private void BackClick(object sender, RoutedEventArgs e) => BackRequested?.Invoke();
}
