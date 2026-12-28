using System.Windows;
using System.Windows.Automation;
using System.Windows.Automation.Peers;
using System.Windows.Controls;
using System.Windows.Media;
using OurDays.Import;

namespace OurDays.Desktop;

/// Native .NET 10 WPF Fluent view for Step 9 (Family): search, Include all, bulk grouping,
/// automatic matched-names folding, rule conflict warnings, and administrator approval flow.
public partial class ImportFamilyView : UserControl
{
    private const string FluentLightUri = "pack://application:,,,/PresentationFramework.Fluent;component/Themes/Fluent.Light.xaml";
    private const string FluentDarkUri = "pack://application:,,,/PresentationFramework.Fluent;component/Themes/Fluent.Dark.xaml";
    private const string FluentHcUri = "pack://application:,,,/PresentationFramework.Fluent;component/Themes/Fluent.HC.xaml";

    private static readonly FamilyChoice[] AllChoices =
    [
        FamilyChoice.Family,
        FamilyChoice.Relative,
        FamilyChoice.Pet,
        FamilyChoice.Include,
        FamilyChoice.WithOthers,
        FamilyChoice.KeepOut,
        FamilyChoice.LeaveForNow
    ];

    private readonly ImportEntryState entryState;
    private readonly ImportFamilyState state;
    private bool syncingInputs;
    private string? lastAnnouncement;
    private FamilyNextAction? currentNextAction;

    public string BuildLabel { get; set; } = "Our Days";

    public event Action? RulesChanged;
    public event Action? SendNamesRequested;
    public event Action? RefreshAlbumRequested;
    public event Action? ChooseMediaRequested;
    public event Action? BackRequested;
    public event Action? MoreOptionsRequested;
    public event Action? OpenSettingsRequested;
    public event Action? StartOverRequested;
    public event Action? UseClassicRequested;

    public ImportFamilyView(ImportEntryState entryState, ImportFamilyState state)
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
            Resources["EntryErrorFg"] = SystemColors.WindowTextBrush;
            Resources["EntryAvatarBg"] = SystemColors.ControlBrush;
            Resources["EntryLinkFg"] = SystemColors.HotTrackBrush;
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
        Resources["EntryErrorFg"] = Brush(dark ? "#FF99A4" : "#B02A1E");
        Resources["EntryAvatarBg"] = Brush(dark ? "#3B3B3B" : "#EAEAEA");
        Resources["EntryLinkFg"] = Brush(dark ? "#60CDFF" : "#005FB8");
    }

    public void Sync()
    {
        bool uk = Strings.Uk;
        string T(string en, string ukText) => uk ? ukText : en;

        FontSize = entryState.LargeText ? 19 : 14;
        TitleText.FontSize = entryState.LargeText ? 34 : 28;
        StatusLine.Text = entryState.StepStatusLine(BuildLabel, uk, stepOverride: 3);

        AutomationProperties.SetName(OptionsButton, T("Family options", "Параметри родини"));
        OptionsButton.ToolTip = T("Family options", "Параметри родини");
        SettingsMenuItem.Header = T("Import settings…", "Параметри імпорту…");
        SettingsMenuItem.IsEnabled = !state.Busy;
        StartOverMenuItem.Header = T("Start over…", "Почати спочатку…");
        StartOverMenuItem.IsEnabled = !state.Busy;
        LargerTextMenuItem.Header = entryState.LargeText ? T("Standard text", "Звичайний текст") : T("Larger text", "Більший текст");
        MoreOptionsMenuItem.Header = T("More options in People", "Інші параметри в розділі «Люди»");
        ClassicLayoutMenuItem.Header = T("Use previous layout", "Попередній вигляд");

        var sel = state.Selection;
        bool hasLabels = sel != null && sel.Rules.Count > 0;
        var (visible, folded) = state.BuildRows(uk);

        // Header title & subtitle (adapts to Win-matches when one new name needs a decision)
        bool singleNewWithFolded = hasLabels && string.IsNullOrWhiteSpace(state.Search) && visible.Count == 1 && folded.Count > 0;
        if (singleNewWithFolded)
        {
            TitleText.Text = T("One new name", "Одне нове ім’я");
            SubtitleText.Text = T(
                $"Only {visible[0].Label} needs a decision. Your other choices still apply.",
                $"Рішення потрібне лише для «{visible[0].Label}». Інші ваші вибори збережено.");
        }
        else if (!hasLabels)
        {
            TitleText.Text = T("Who’s in your family?", "Хто у вашій родині?");
            SubtitleText.Text = T(
                "This folder has no people labels. You can tag people during review or continue to media options.",
                "У цій папці немає підписів людей. Ви зможете позначити людей під час перегляду або перейти до вибору медіа.");
        }
        else
        {
            TitleText.Text = T("Who’s in your family?", "Хто у вашій родині?");
            string emptyPrefix = sel?.Album.Info.Members.Length == 0
                ? T("Your album has no people yet. ", "В альбомі ще немає людей. ")
                : "";
            SubtitleText.Text = emptyPrefix + T(
                "Select names to group them together. Keep out skips the whole photo.",
                "Виберіть імена, щоб об’єднати їх у групу. «Не додавати» пропускає все фото.");
        }

        string sourceLabel = entryState.SourceKind == EntrySourceKind.Takeout
            ? "Google Photos Takeout"
            : T("Photo folder on this PC", "Папка з фото на цьому ПК");
        SectionHeading.Text = singleNewWithFolded
            ? T($"New in {sourceLabel}", $"Нові в: {sourceLabel}")
            : sourceLabel + T(" · All years", " · Усі роки");

        // Controls bar
        ControlsPanel.Visibility = hasLabels ? Visibility.Visible : Visibility.Collapsed;
        syncingInputs = true;
        if (SearchInput.Text != state.Search) SearchInput.Text = state.Search;
        BulkChoiceCombo.ItemsSource = AllChoices.Select(c => ImportFamilyState.ChoiceTitle(c, uk)).ToArray();
        BulkChoiceCombo.SelectedIndex = Array.IndexOf(AllChoices, state.BulkChoice);
        syncingInputs = false;

        SearchPlaceholder.Text = T("Find a name", "Знайти ім’я");
        SearchPlaceholder.Visibility = string.IsNullOrEmpty(state.Search) ? Visibility.Visible : Visibility.Collapsed;
        AutomationProperties.SetName(SearchInput, T("Find a name", "Знайти ім’я"));
        AutomationProperties.SetName(BulkChoiceCombo, T("Set selected to", "Для вибраних"));

        var unlinked = state.UnlinkedRules();
        ReviewNamesButton.Content = T("Review names ↓", "Переглянути імена ↓");
        ReviewNamesButton.Visibility = state.CanSuggest && unlinked.Count > 0 ? Visibility.Visible : Visibility.Collapsed;
        ReviewNamesButton.IsEnabled = !state.Busy;

        IncludeAllButton.Content = T("Include all", "Додати всіх");
        IncludeAllButton.ToolTip = T(
            "Include undecided names in this list. Keep out stays in force.",
            "Додати невизначені імена зі списку. Виключення залишаться.");
        IncludeAllButton.IsEnabled = !state.Busy && !state.HasUnfinishedWork;

        SelectedCountText.Text = T($"{state.MarkedCount} selected", $"Вибрано · {state.MarkedCount}");
        BulkChoiceCombo.IsEnabled = !state.Busy && !state.HasUnfinishedWork;
        BulkApplyButton.Content = T("Apply", "Застосувати");
        BulkApplyButton.IsEnabled = state.MarkedCount > 0 && !state.Busy && !state.HasUnfinishedWork;

        // Conflict warning
        bool hasConflicts = state.ConflictingLabels().Count > 0;
        ConflictCard.Visibility = hasConflicts ? Visibility.Visible : Visibility.Collapsed;
        ConflictText.Text = T(
            "Different rules for one member. Keep out still wins.",
            "Різні правила для однієї людини. «Не додавати» має перевагу.");

        // No-labels card
        NoLabelsCard.Visibility = !hasLabels ? Visibility.Visible : Visibility.Collapsed;
        if (!hasLabels)
        {
            var members = sel?.Album.Info.Members ?? [];
            NoLabelsTitle.Text = members.Length == 0
                ? T("Your album has no people yet.", "В альбомі ще немає людей.")
                : T($"Album family ({members.Length})", $"Родина в альбомі ({members.Length})");
            NoLabelsDetail.Text = members.Length == 0
                ? T("Add people in Admin → Family, or continue to choose media options.",
                    "Додайте людей у розділі «Керування → Родина» або перейдіть до вибору медіа.")
                : string.Join(", ", members.Select(m => m.Name));
        }

        // Empty search text
        EmptySearchText.Text = T("No matching names.", "Збігів немає.");
        EmptySearchText.Visibility = hasLabels && visible.Count == 0 && folded.Count == 0
            ? Visibility.Visible : Visibility.Collapsed;

        // Visible rows
        RebuildRowList(VisibleRowsPanel, visible, sel, uk, cardStyle: true);

        // Folded matched names card (Win-matches)
        FoldedCard.Visibility = folded.Count > 0 ? Visibility.Visible : Visibility.Collapsed;
        if (folded.Count > 0)
        {
            FoldedTitleText.Text = folded.Count == 1
                ? T("1 name matched automatically", "1 ім’я зіставлено автоматично")
                : T($"{folded.Count} names matched automatically", $"Автоматично зіставлено імен: {folded.Count}");

            var keptOut = folded.Where(r => r.KeepOut).Select(r => r.Label).ToArray();
            if (keptOut.Length == 1)
                FoldedSubtitleText.Text = T($"Includes {keptOut[0]}, who stays out.", $"Включно з «{keptOut[0]}» (не додається).");
            else if (keptOut.Length > 1)
                FoldedSubtitleText.Text = T($"Matched names · {folded.Count}    Kept out · {keptOut.Length}",
                    $"Зіставлено · {folded.Count}    Виключено · {keptOut.Length}");
            else
                FoldedSubtitleText.Text = T("Your other choices still apply.", "Інші ваші вибори збережено.");

            ShowMatchedButton.Content = state.ExpandedMatched ? T("Hide", "Сховати") : T("Show", "Показати");
            FoldedDivider.Visibility = state.ExpandedMatched ? Visibility.Visible : Visibility.Collapsed;
            FoldedRowsPanel.Visibility = state.ExpandedMatched ? Visibility.Visible : Visibility.Collapsed;
            if (state.ExpandedMatched)
                RebuildRowList(FoldedRowsPanel, folded, sel, uk, cardStyle: false);
            else
                FoldedRowsPanel.Children.Clear();
        }
        else
        {
            FoldedRowsPanel.Children.Clear();
        }

        SyncApprovalCard(sel, unlinked, uk, T);

        MoreOptionsButton.Content = T(
            "More options for pets, unnamed faces and sources…",
            "Інші параметри тварин, облич без імен і джерел…");
        MoreOptionsButton.IsEnabled = !state.Busy;

        // Footer: Back always on the left
        BackButton.Content = T("Back", "Назад");
        BackButton.IsEnabled = !state.Busy;

        currentNextAction = state.NextAction(uk);
        string? blocked = state.BlockedReason(uk);
        if (currentNextAction != null)
        {
            NextActionText.Text = currentNextAction.Title;
            NextActionButton.Visibility = Visibility.Visible;
            NextActionButton.IsEnabled = !state.Busy;
            GuidanceText.Visibility = Visibility.Collapsed;
        }
        else
        {
            NextActionButton.Visibility = Visibility.Collapsed;
            GuidanceText.Text = blocked ?? T("You can change these groups later.", "Групи можна змінити пізніше.");
            GuidanceText.Visibility = Visibility.Visible;
        }

        ChooseMediaButton.Content = T("Choose media", "Вибрати медіа");
        ChooseMediaButton.IsEnabled = blocked == null && !state.Busy;

        Announce(state.ErrorMessage ?? state.StatusMessage ?? blocked);
    }

    private void SyncApprovalCard(Selection? sel, IReadOnlyList<LabelRule> unlinked, bool uk, Func<string, string, string> T)
    {
        bool showCard = sel != null && (
            (state.CanSuggest && (unlinked.Count > 0 || state.SentNames.Count > 0))
            || !string.IsNullOrWhiteSpace(state.StatusMessage)
            || !string.IsNullOrWhiteSpace(state.ErrorMessage));
        ApprovalCard.Visibility = showCard ? Visibility.Visible : Visibility.Collapsed;
        if (!showCard || sel == null) return;

        ApprovalAlbumTitle.Text = sel.Album.Info.Album;
        RefreshAlbumButton.Content = T("Refresh", "Оновити");
        RefreshAlbumButton.IsEnabled = !state.Busy;
        ApprovalProgress.Visibility = state.Busy ? Visibility.Visible : Visibility.Collapsed;

        bool suggestable = state.CanSuggest && unlinked.Count > 0;
        ApprovalPrivacyNote.Text = T(
            "Send only the names and groups below to the administrator over unencrypted HTTP. This replaces any waiting list. No photos or password are sent.",
            "Адміністратор отримає лише імена й групи нижче через незашифрований HTTP. Список замінить попередній. Фото й пароль не надсилаються.");
        ApprovalPrivacyNote.Visibility = suggestable ? Visibility.Visible : Visibility.Collapsed;

        var undecided = state.UndecidedRules();
        SelectUndecidedButton.Content = T("Select all undecided names", "Вибрати всі невизначені імена");
        SelectUndecidedButton.Visibility = suggestable && undecided.Count > 0 ? Visibility.Visible : Visibility.Collapsed;
        SelectUndecidedButton.IsEnabled = !state.Busy;

        var requested = state.RequestedRules();
        RequestedListText.Text = string.Join(", ", requested.Select(r =>
            $"{r.Label} · {ImportFamilyState.GroupDisplayName(state.RequestedGroup(r.Label) ?? "family", uk)}"));
        RequestedListText.Visibility = suggestable && requested.Count > 0 ? Visibility.Visible : Visibility.Collapsed;

        string? limitReason = state.SuggestionLimitReason(uk);
        ApprovalLimitText.Text = limitReason ?? "";
        ApprovalLimitText.Visibility = suggestable && !string.IsNullOrEmpty(limitReason)
            ? Visibility.Visible : Visibility.Collapsed;

        bool waitingForRefresh = state.NextAction(uk)?.Kind == FamilyNextKind.Refresh;
        bool needsSend = suggestable && requested.Count > 0 && (state.HasUnsentRequestedChanges || !waitingForRefresh);
        Style? accentStyle = TryFindResource("AccentButtonStyle") as Style;
        RefreshAlbumButton.Style = waitingForRefresh && !state.Busy ? accentStyle : null;

        SendNamesButton.Content = state.SentNames.Count > 0 && needsSend
            ? T("Replace pending list", "Замінити список")
            : T("Send names for approval", "Надіслати імена на схвалення");
        SendNamesButton.Visibility = suggestable && requested.Count > 0 ? Visibility.Visible : Visibility.Collapsed;
        SendNamesButton.Style = needsSend && !state.Busy && state.ConflictingLabels().Count == 0 && string.IsNullOrEmpty(limitReason)
            ? accentStyle : null;
        SendNamesButton.IsEnabled = !state.Busy
            && needsSend
            && state.ConflictingLabels().Count == 0
            && string.IsNullOrEmpty(limitReason);

        string? feedback = state.ErrorMessage ?? state.StatusMessage;
        ApprovalFeedbackText.Text = feedback ?? "";
        ApprovalFeedbackText.Foreground = !string.IsNullOrWhiteSpace(state.ErrorMessage)
            ? (Brush)Resources["EntryErrorFg"]
            : (Brush)Resources["EntryMutedFg"];
        ApprovalFeedbackText.Visibility = !string.IsNullOrWhiteSpace(feedback) ? Visibility.Visible : Visibility.Collapsed;
    }

    private void RebuildRowList(Panel container, IReadOnlyList<FamilyRowModel> rows, Selection? sel, bool uk, bool cardStyle)
    {
        container.Children.Clear();
        var members = sel?.MembersByGroup ?? [];
        for (int i = 0; i < rows.Count; i++)
        {
            var row = rows[i];
            var rowGrid = BuildRowContent(row, members, uk);
            if (cardStyle)
            {
                var card = new Border
                {
                    Background = (Brush)Resources["EntryCardBg"],
                    BorderBrush = (Brush)Resources["EntryCardBorder"],
                    BorderThickness = new Thickness(1),
                    CornerRadius = new CornerRadius(8),
                    Padding = new Thickness(16, 12, 16, 12),
                    Margin = new Thickness(0, 0, 0, 8),
                    Child = rowGrid
                };
                container.Children.Add(card);
            }
            else
            {
                rowGrid.Margin = new Thickness(0, 6, 0, 6);
                container.Children.Add(rowGrid);
                if (i + 1 < rows.Count)
                {
                    container.Children.Add(new Border
                    {
                        Height = 1,
                        Background = (Brush)Resources["EntryDivider"],
                        Margin = new Thickness(0, 4, 0, 4)
                    });
                }
            }
        }
    }

    private Grid BuildRowContent(FamilyRowModel row, Member[] members, bool uk)
    {
        string T(string en, string ukText) => uk ? ukText : en;
        var grid = new Grid();
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

        var check = new CheckBox
        {
            IsChecked = row.Marked,
            IsEnabled = row.CanMark && !state.Busy && !state.HasUnfinishedWork,
            VerticalAlignment = VerticalAlignment.Center,
            Margin = new Thickness(0, 0, 12, 0),
            Tag = row.Label
        };
        AutomationProperties.SetName(check, T($"Select {row.Label}", $"Вибрати · {row.Label}"));
        check.Checked += (_, _) => { state.SetMarked(row.Label, true); Sync(); };
        check.Unchecked += (_, _) => { state.SetMarked(row.Label, false); Sync(); };
        Grid.SetColumn(check, 0);
        grid.Children.Add(check);

        var avatar = new Border
        {
            Width = 36,
            Height = 36,
            CornerRadius = new CornerRadius(18),
            Background = (Brush)Resources["EntryAvatarBg"],
            Margin = new Thickness(0, 0, 12, 0),
            VerticalAlignment = VerticalAlignment.Center,
            Focusable = false,
            IsHitTestVisible = false,
            Child = new TextBlock
            {
                Text = row.Initials,
                FontWeight = FontWeights.SemiBold,
                HorizontalAlignment = HorizontalAlignment.Center,
                VerticalAlignment = VerticalAlignment.Center,
                Foreground = (Brush)Resources["EntryTextFg"]
            }
        };
        Grid.SetColumn(avatar, 1);
        grid.Children.Add(avatar);

        var info = new StackPanel { VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 12, 0) };
        info.Children.Add(new TextBlock
        {
            Text = row.Label,
            FontWeight = FontWeights.SemiBold,
            Foreground = (Brush)Resources["EntryTextFg"],
            TextWrapping = TextWrapping.Wrap
        });
        info.Children.Add(new TextBlock
        {
            Text = row.Count == 1
                ? T("1 photo", "Фото · 1")
                : T($"{ImportEntryState.FormatCount(row.Count, false)} photos",
                    $"Фото · {ImportEntryState.FormatCount(row.Count, true)}"),
            Foreground = (Brush)Resources["EntryMutedFg"],
            Margin = new Thickness(0, 2, 0, 0)
        });
        if (row.HasConflict)
        {
            info.Children.Add(new TextBlock
            {
                Text = T("Check this rule", "Перевірте правило"),
                Foreground = (Brush)Resources["EntryWarnFg"],
                Margin = new Thickness(0, 2, 0, 0)
            });
        }
        else if (row.AwaitingApproval)
        {
            info.Children.Add(new TextBlock
            {
                Text = T("Awaiting approval", "Очікує схвалення"),
                Foreground = (Brush)Resources["EntryMutedFg"],
                Margin = new Thickness(0, 2, 0, 0)
            });
        }
        Grid.SetColumn(info, 2);
        grid.Children.Add(info);

        var choiceBtn = BuildRowChoiceButton(row, members, uk);
        Grid.SetColumn(choiceBtn, 3);
        grid.Children.Add(choiceBtn);
        return grid;
    }

    private Button BuildRowChoiceButton(FamilyRowModel row, Member[] members, bool uk)
    {
        string T(string en, string ukText) => uk ? ukText : en;
        var labelGrid = new Grid { MinWidth = 128 };
        labelGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        labelGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        var text = new TextBlock
        {
            Text = row.ChoiceLabel,
            VerticalAlignment = VerticalAlignment.Center,
            HorizontalAlignment = HorizontalAlignment.Left,
            Margin = new Thickness(0, 0, 12, 0)
        };
        var chevron = new TextBlock
        {
            Text = "▾",
            VerticalAlignment = VerticalAlignment.Center,
            Foreground = (Brush)Resources["EntryMutedFg"],
            Focusable = false,
            IsHitTestVisible = false
        };
        Grid.SetColumn(text, 0);
        Grid.SetColumn(chevron, 1);
        labelGrid.Children.Add(text);
        labelGrid.Children.Add(chevron);

        var menu = new ContextMenu();
        foreach (var choice in AllChoices)
        {
            var item = new MenuItem { Header = ImportFamilyState.ChoiceTitle(choice, uk) };
            var captured = choice;
            item.Click += (_, _) =>
            {
                state.SetMarked(row.Label, false);
                if (state.Apply(captured, [row.Label], individual: true))
                    RulesChanged?.Invoke();
                Sync();
            };
            menu.Items.Add(item);
        }

        if (members.Length > 0)
        {
            menu.Items.Add(new Separator());
            var header = new MenuItem
            {
                Header = T("Match to a member", "Зіставити з учасником"),
                IsEnabled = false
            };
            menu.Items.Add(header);
            foreach (var member in members)
            {
                var item = new MenuItem { Header = member.Name };
                string memberId = member.Id;
                item.Click += (_, _) =>
                {
                    if (state.MatchMember(row.Label, memberId))
                        RulesChanged?.Invoke();
                    Sync();
                };
                menu.Items.Add(item);
            }
        }

        var btn = new Button
        {
            Content = labelGrid,
            MinWidth = 152,
            Padding = new Thickness(12, 6, 10, 6),
            VerticalAlignment = VerticalAlignment.Center,
            IsEnabled = !state.Busy && !state.HasUnfinishedWork,
            ContextMenu = menu,
            Tag = row.Label
        };
        AutomationProperties.SetName(btn, $"{row.Label} · {row.ChoiceLabel}");
        btn.Click += (_, _) =>
        {
            menu.PlacementTarget = btn;
            menu.IsOpen = true;
        };
        return btn;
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
    private void MoreOptionsClick(object sender, RoutedEventArgs e) => MoreOptionsRequested?.Invoke();
    private void UseClassicClick(object sender, RoutedEventArgs e) => UseClassicRequested?.Invoke();

    private void SearchTextChanged(object sender, TextChangedEventArgs e)
    {
        if (syncingInputs) return;
        state.SetSearch(SearchInput.Text);
        Sync();
    }

    private void BulkChoiceChanged(object sender, SelectionChangedEventArgs e)
    {
        if (syncingInputs || BulkChoiceCombo.SelectedIndex < 0 || BulkChoiceCombo.SelectedIndex >= AllChoices.Length) return;
        state.BulkChoice = AllChoices[BulkChoiceCombo.SelectedIndex];
    }

    private void BulkApplyClick(object sender, RoutedEventArgs e)
    {
        var targets = state.OrderedRules(applySearch: true)
            .Select(r => r.Label)
            .Where(l => state.MarkedLabels.Contains(l))
            .ToArray();
        if (targets.Length == 0) return;
        if (state.Apply(state.BulkChoice, targets, individual: false))
            RulesChanged?.Invoke();
        Sync();
    }

    private void IncludeAllClick(object sender, RoutedEventArgs e)
    {
        var visible = state.OrderedRules(applySearch: true).Select(r => r.Label).ToArray();
        if (state.IncludeAll(visible))
            RulesChanged?.Invoke();
        Sync();
    }

    private void ReviewNamesClick(object sender, RoutedEventArgs e) => ScrollToApproval();

    private void ToggleMatchedClick(object sender, RoutedEventArgs e)
    {
        state.ExpandedMatched = !state.ExpandedMatched;
        Sync();
    }

    private void SelectUndecidedClick(object sender, RoutedEventArgs e)
    {
        if (state.SelectAllUndecided())
            RulesChanged?.Invoke();
        Sync();
    }

    private void SendNamesClick(object sender, RoutedEventArgs e) => SendNamesRequested?.Invoke();
    private void RefreshAlbumClick(object sender, RoutedEventArgs e) => RefreshAlbumRequested?.Invoke();
    private void BackClick(object sender, RoutedEventArgs e) => BackRequested?.Invoke();
    private void ChooseMediaClick(object sender, RoutedEventArgs e) => ChooseMediaRequested?.Invoke();

    private void NextActionClick(object sender, RoutedEventArgs e)
    {
        if (currentNextAction == null) return;
        switch (currentNextAction.Kind)
        {
            case FamilyNextKind.Group:
            case FamilyNextKind.Limit:
                state.SetSearch("");
                Sync();
                BodyScroll.ScrollToTop();
                break;
            case FamilyNextKind.Send:
            case FamilyNextKind.Refresh:
                ScrollToApproval();
                break;
            case FamilyNextKind.Match:
                state.SetSearch(currentNextAction.Label ?? "");
                Sync();
                BodyScroll.ScrollToTop();
                break;
        }
    }

    private void ScrollToApproval()
    {
        if (ApprovalCard.Visibility != Visibility.Visible) return;
        ApprovalCard.BringIntoView();
    }
}
