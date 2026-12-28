using System.Windows;
using System.Windows.Automation;
using System.Windows.Automation.Peers;
using System.Windows.Controls;
using System.Windows.Media;

namespace OurDays.Desktop;

/// Native .NET 10 WPF Fluent view for Step 12 Import Settings (Win-settings) and
/// "Start over with this library?" confirmation (Win-restart).
public partial class ImportSettingsView : UserControl
{
    private const string FluentLightUri = "pack://application:,,,/PresentationFramework.Fluent;component/Themes/Fluent.Light.xaml";
    private const string FluentDarkUri = "pack://application:,,,/PresentationFramework.Fluent;component/Themes/Fluent.Dark.xaml";
    private const string FluentHcUri = "pack://application:,,,/PresentationFramework.Fluent;component/Themes/Fluent.HC.xaml";

    private readonly ImportEntryState entryState;
    private readonly ImportSettingsState state;
    private bool syncingInputs = true;
    private string? lastAnnouncement;

    public string BuildLabel { get; set; } = "Our Days";

    public event Action? DoneRequested;
    public event Action? CancelRequested;
    public event Action? ChangePeopleRequested;
    public event Action? ConfirmStartOverRequested;

    public ImportSettingsView(ImportEntryState entryState, ImportSettingsState state)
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
    }

    public void Sync()
    {
        syncingInputs = true;
        try
        {
            bool uk = Strings.Uk;
            string T(string en, string ukText) => uk ? ukText : en;

            bool large = state.DraftLargeText;
            FontSize = large ? 19 : 14;
            TitleText.FontSize = large ? 34 : 28;
            StatusLine.Text = entryState.StatusLineWithoutStep(BuildLabel, uk);

            TitleText.Text = state.HeadingText(uk);
            SubtitleText.Text = state.SubtitleText(uk);
            SectionHeading.Text = state.SourceDisplayName;
            SectionHeading.Visibility = string.IsNullOrWhiteSpace(state.SourceDisplayName) ? Visibility.Collapsed : Visibility.Visible;

            bool isConfirm = state.Mode == SettingsMode.StartOverConfirm;
            MainSettingsPanel.Visibility = isConfirm ? Visibility.Collapsed : Visibility.Visible;
            StartOverConfirmPanel.Visibility = isConfirm ? Visibility.Visible : Visibility.Collapsed;

            if (!isConfirm)
            {
                FamilySearchCard.Visibility = state.CanConfigureFamilySearch ? Visibility.Visible : Visibility.Collapsed;
                FamilySearchTitle.Text = T("Find my family in photos without names", "Знайти мою родину на фото без імен");
                FamilySearchSubtitle.Text = T(
                    "On by default for later imports. The album checks small previews. Originals wait for Send.",
                    "Увімкнено для наступних імпортів. Альбом перевіряє малі копії, а оригінали чекають на надсилання.");
                FamilySearchToggle.IsChecked = state.DraftFamilySearchOn;
                FamilySearchToggle.Content = state.DraftFamilySearchOn ? T("On", "Увімкнено") : T("Off", "Вимкнено");
                AutomationProperties.SetName(FamilySearchToggle, FamilySearchTitle.Text);

                PeopleRulesCard.Visibility = state.CanChangePeopleRules ? Visibility.Visible : Visibility.Collapsed;
                PeopleRulesTitle.Text = T("People and rules", "Люди та правила");
                PeopleRulesSubtitle.Text = state.PeopleRulesSubtitle(uk);
                ChangePeopleButton.Content = T("Change…", "Змінити…");

                LargeTextTitle.Text = T("Larger text", "Більший текст");
                LargeTextSubtitle.Text = T(
                    "Use larger text across the import window.",
                    "Використовувати більший текст у вікні імпорту.");
                LargeTextToggle.IsChecked = state.DraftLargeText;
                LargeTextToggle.Content = state.DraftLargeText ? T("On", "Увімкнено") : T("Off", "Вимкнено");
                AutomationProperties.SetName(LargeTextToggle, LargeTextTitle.Text);

                StartOverCard.Visibility = state.HasLoadedLibrary ? Visibility.Visible : Visibility.Collapsed;
                StartOverCardTitle.Text = T("Start over with this library", "Почати спочатку з цією медіатекою");
                StartOverCardSubtitle.Text = T(
                    "Return to the first step without losing your saved rules or selections.",
                    "Поверніться до першого кроку, не втрачаючи збережені правила й вибір.");
                OpenStartOverButton.Content = T("Start over…", "Почати спочатку…");

                FooterGuidance.Text = "";
                FooterGuidance.Visibility = Visibility.Collapsed;
                PrimaryButton.Content = T("Done", "Готово");
                CancelButton.Content = T("Cancel", "Скасувати");
            }
            else
            {
                WhatStaysTitle.Text = T("What stays", "Що збережеться");
                WhatStaysSubtitle.Text = T(
                    "Your name matches, rules, dates, answers and photo selections.",
                    "Зіставлення імен, правила, дати, відповіді та вибрані фото.");
                WhatChangesTitle.Text = T("What changes", "Що зміниться");
                WhatChangesSubtitle.Text = T(
                    "We’ll check the library again. Items you kept out stay excluded.",
                    "Ми знову перевіримо медіатеку. Виключені матеріали залишаться поза імпортом.");
                FooterGuidance.Text = T("Already sent files stay in the album.", "Уже надіслані файли залишаються в альбомі.");
                FooterGuidance.Visibility = Visibility.Visible;
                PrimaryButton.Content = T("Start over", "Почати спочатку");
                CancelButton.Content = T("Cancel", "Скасувати");
            }

            Announce(TitleText.Text);
        }
        finally
        {
            syncingInputs = false;
        }
    }

    private void Announce(string text)
    {
        if (string.IsNullOrWhiteSpace(text) || string.Equals(lastAnnouncement, text, StringComparison.Ordinal)) return;
        lastAnnouncement = text;
        LiveAnnouncement.Text = text;
        if (UIElementAutomationPeer.FromElement(LiveAnnouncement) is AutomationPeer peer)
            peer.RaiseAutomationEvent(AutomationEvents.LiveRegionChanged);
    }

    private void FamilySearchToggled(object sender, RoutedEventArgs e)
    {
        if (syncingInputs) return;
        state.DraftFamilySearchOn = FamilySearchToggle.IsChecked == true;
        Sync();
    }

    private void LargeTextToggled(object sender, RoutedEventArgs e)
    {
        if (syncingInputs) return;
        state.DraftLargeText = LargeTextToggle.IsChecked == true;
        Sync();
    }

    private void ChangePeopleClick(object sender, RoutedEventArgs e) => ChangePeopleRequested?.Invoke();

    private void OpenStartOverClick(object sender, RoutedEventArgs e)
    {
        state.OpenStartOverConfirm();
        Sync();
    }

    private void PrimaryButtonClick(object sender, RoutedEventArgs e)
    {
        if (state.Mode == SettingsMode.StartOverConfirm)
            ConfirmStartOverRequested?.Invoke();
        else
            DoneRequested?.Invoke();
    }

    private void CancelButtonClick(object sender, RoutedEventArgs e)
    {
        if (state.Mode == SettingsMode.StartOverConfirm)
        {
            state.BackFromStartOverConfirm();
            Sync();
            return;
        }
        CancelRequested?.Invoke();
    }
}
