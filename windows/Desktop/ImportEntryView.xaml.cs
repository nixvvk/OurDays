using System.Reflection;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Automation.Peers;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;

namespace OurDays.Desktop;

/// Official .NET 10 WPF Fluent shell and Step 8 entry pages (Source, Folder check, Access denied,
/// Reading, Connect/Code, and Unreachable error). All state transitions live in ImportEntryState.
public partial class ImportEntryView : UserControl
{
    private const string FluentLightUri = "pack://application:,,,/PresentationFramework.Fluent;component/Themes/Fluent.Light.xaml";
    private const string FluentDarkUri = "pack://application:,,,/PresentationFramework.Fluent;component/Themes/Fluent.Dark.xaml";
    private const string FluentHcUri = "pack://application:,,,/PresentationFramework.Fluent;component/Themes/Fluent.HC.xaml";

    private readonly ImportEntryState state;
    private bool syncingInputs;
    private EntryPage lastAnnouncedPage = EntryPage.Source;
    private string? lastAnnouncedProblem;
    private string? lastAnnouncedAlbum;
    private string computerNameNote = "";
    private string sameLibraryBody = "";
    private string sameLibraryNote = "";

    public ImportEntryView(ImportEntryState state)
    {
        this.state = state;
        InitializeComponent();
        ApplyFluentTheme();
        Sync();
    }

    public ImportEntryState State => state;

    public event Action<EntrySourceKind>? ChooseSourceRequested;
    public event Action? PrimaryActionRequested;
    public event Action? RetryConnectRequested;
    public event Action? ConnectLaterRequested;
    public event Action? BackRequested;
    public event Action? StopRequested;
    public event Action? SameLibraryYesRequested;
    public event Action? SameLibraryNoRequested;
    public event Action? TryDemoRequested;
    public event Action? UseClassicRequested;
    public event Action? ResumeRequested;
    public event Action? DismissResumeRequested;

    internal static string BuildLabel
    {
        get
        {
            var asm = typeof(MainWindow).Assembly;
            string? info = asm.GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion;
            if (!string.IsNullOrWhiteSpace(info))
            {
                int plus = info.IndexOf('+');
                return "Our Days " + (plus > 0 ? info[..plus] : info);
            }
            var ver = asm.GetName().Version;
            return ver != null ? $"Our Days {ver.Major}.{ver.Minor}.{ver.Build}" : "Our Days";
        }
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
    }

    public void SetResumeBanner(bool visible, string title = "", string detail = "", string resumeLabel = "", string dismissLabel = "")
    {
        EntryResumeCard.Visibility = visible ? Visibility.Visible : Visibility.Collapsed;
        EntryResumeTitle.Text = title;
        EntryResumeDetail.Text = detail;
        EntryResumeButton.Content = resumeLabel;
        EntryDismissResumeButton.Content = dismissLabel;
    }

    public void SetContextNotes(string computerNote, string sameLibBody, string sameLibNote)
    {
        computerNameNote = computerNote;
        sameLibraryBody = sameLibBody;
        sameLibraryNote = sameLibNote;
        Sync();
    }

    public void Sync()
    {
        bool uk = Strings.Uk;
        string T(string en, string ukText) => uk ? ukText : en;

        FontSize = state.LargeText ? 19 : 14;
        TitleText.FontSize = state.LargeText ? 34 : 28;
        StatusLine.Text = state.StepStatusLine(BuildLabel, uk);

        // Options menu labels & accessibility names
        AutomationProperties.SetName(OptionsButton, T("Import options", "Параметри імпорту"));
        OptionsButton.ToolTip = T("Import options", "Параметри імпорту");
        LargerTextMenuItem.Header = state.LargeText ? T("Standard text", "Звичайний текст") : T("Larger text", "Більший текст");
        TryDemoMenuItem.Header = T("Try the demo", "Спробувати демо");
        TryDemoMenuItem.Visibility = state.Page == EntryPage.Source ? Visibility.Visible : Visibility.Collapsed;
        ClassicLayoutMenuItem.Header = T("Use previous layout", "Попередній вигляд");

        SourcePanel.Visibility = state.Page == EntryPage.Source ? Visibility.Visible : Visibility.Collapsed;
        FolderConfirmPanel.Visibility = state.Page == EntryPage.FolderConfirm ? Visibility.Visible : Visibility.Collapsed;
        DeniedPanel.Visibility = state.Page == EntryPage.Denied ? Visibility.Visible : Visibility.Collapsed;
        ReadingPanel.Visibility = state.Page == EntryPage.Reading ? Visibility.Visible : Visibility.Collapsed;
        CodePanel.Visibility = state.Page == EntryPage.Code ? Visibility.Visible : Visibility.Collapsed;

        // Defaults for footer controls
        LeftSecondaryButton.Visibility = Visibility.Collapsed;
        PrimaryButton.Visibility = Visibility.Visible;
        SecondaryButton.Visibility = Visibility.Collapsed;
        StopButton.Visibility = Visibility.Collapsed;
        StopButton.Content = T("Stop", "Зупинити");
        string? blocked = state.BlockedReason(uk);
        GuidanceText.Text = blocked ?? "";
        GuidanceText.Visibility = string.IsNullOrEmpty(blocked) ? Visibility.Collapsed : Visibility.Visible;

        switch (state.Page)
        {
            case EntryPage.Source:
                TitleText.Text = T("Where are your photos?", "Де ваші фото?");
                SubtitleText.Text = T(
                    "Choose a local folder. We’ll read the names first and check the files after you make your choices.",
                    "Виберіть локальну папку. Спершу прочитаємо імена, а файли перевіримо після вашого вибору.");
                SectionHeading.Text = T("Source", "Джерело");
                SectionHeading.Visibility = Visibility.Visible;

                TakeoutCardTitle.Text = "Google Photos Takeout";
                TakeoutCardNote.Text = T(
                    "Select the folder with all ZIP parts or the extracted files and their JSON data.",
                    "Виберіть папку з усіма ZIP-частинами або розпакованими файлами та їхніми JSON-даними.");
                ChooseTakeoutButton.Content = T("Choose folder…", "Вибрати папку…");
                AutomationProperties.SetName(ChooseTakeoutButton, T("Choose Google Photos Takeout folder", "Вибрати папку Google Photos Takeout"));

                FolderCardTitle.Text = T("Photo folder on this PC", "Папка з фото на цьому ПК");
                FolderCardNote.Text = T("Include files in all subfolders.", "Включно з файлами в усіх підпапках.");
                ChooseFolderButton.Content = T("Choose folder…", "Вибрати папку…");
                AutomationProperties.SetName(ChooseFolderButton, T("Choose photo folder on this PC", "Вибрати папку з фото на цьому ПК"));

                SourceProblemCard.Visibility = string.IsNullOrWhiteSpace(state.Problem) ? Visibility.Collapsed : Visibility.Visible;
                SourceProblemText.Text = state.Problem ?? "";

                PrimaryButton.Content = T("Continue", "Далі");
                PrimaryButton.IsEnabled = blocked == null;
                break;

            case EntryPage.FolderConfirm:
                TitleText.Text = T("Check this folder and its subfolders", "Перевірте цю папку та її підпапки");
                SubtitleText.Text = T(
                    "This folder has no people labels. We can’t automatically leave out people you marked Keep out.",
                    "У цій папці немає підписів людей. Ми не зможемо автоматично виключити людей із правила «Не додавати».");
                SectionHeading.Text = T("Photo folder on this PC", "Папка з фото на цьому ПК");
                SectionHeading.Visibility = Visibility.Visible;

                ConfirmFolderName.Text = state.FolderDisplayName;
                ConfirmFolderNote.Text = T(
                    "Move anything private outside this folder before you continue.",
                    "Перемістіть усе приватне з цієї папки, перш ніж продовжити.");
                ChangeFolderButton.Content = T("Change…", "Змінити…");
                FolderCheckTitle.Text = T("I checked the folder and its subfolders", "Я перевірив(ла) цю папку та її підпапки");
                FolderCheckNote.Text = T("Your answer will be saved for this selection.", "Вашу відповідь буде збережено для цього вибору.");
                syncingInputs = true;
                FolderCheckedBox.IsChecked = state.FolderChecked;
                syncingInputs = false;

                PrimaryButton.Content = T("Connect to album…", "Під’єднати альбом…");
                PrimaryButton.IsEnabled = blocked == null;
                SecondaryButton.Content = T("Back", "Назад");
                SecondaryButton.Visibility = Visibility.Visible;
                SecondaryButton.IsEnabled = !state.Busy;
                break;

            case EntryPage.Denied:
                TitleText.Text = T("We can’t read this folder", "Не вдалося прочитати цю папку");
                SubtitleText.Text = T(
                    "Check that the drive is connected and that your Windows account can open the folder.",
                    "Перевірте, чи під’єднано диск і чи ваш обліковий запис Windows може відкрити цю папку.");
                SectionHeading.Text = state.FolderDisplayName;
                SectionHeading.Visibility = string.IsNullOrWhiteSpace(state.FolderDisplayName) ? Visibility.Collapsed : Visibility.Visible;

                DeniedCardTitle.Text = T("Access denied", "Немає доступу");
                DeniedCardNote.Text = string.IsNullOrWhiteSpace(state.Problem)
                    ? T("Choose a readable local copy. Your saved choices will stay here.",
                        "Виберіть доступну локальну копію. Ваші збережені вибори залишаться тут.")
                    : state.Problem!;

                PrimaryButton.Content = T("Choose folder…", "Вибрати папку…");
                PrimaryButton.IsEnabled = true;
                SecondaryButton.Content = T("Back", "Назад");
                SecondaryButton.Visibility = Visibility.Visible;
                SecondaryButton.IsEnabled = true;
                break;

            case EntryPage.Reading:
                TitleText.Text = T("Reading your library", "Читаємо медіатеку");
                SubtitleText.Text = state.FolderDisplayName;
                SectionHeading.Visibility = Visibility.Collapsed;
                ReadingStatusText.Text = string.IsNullOrWhiteSpace(state.StatusText)
                    ? T("Reading this folder…", "Читаємо цю папку…")
                    : state.StatusText;

                PrimaryButton.Visibility = Visibility.Collapsed;
                StopButton.Visibility = Visibility.Visible;
                StopButton.IsEnabled = true;
                break;

            case EntryPage.Code:
                SyncCodePage(uk, T, blocked);
                break;
        }

        AnnounceChanges(uk, T);
    }

    private void SyncCodePage(bool uk, Func<string, string, string> T, string? blocked)
    {
        bool unreachable = state.Unreachable && !state.IsConnected;
        TitleText.Text = state.IsConnected
            ? T("Connected to the album", "Альбом під’єднано")
            : unreachable
                ? T("Connect your album", "Під’єднайте альбом")
                : T("Connect to the album", "Під’єднатися до альбому");
        SubtitleText.Text = state.IsConnected
            ? T("Family names and upload limits are ready. No photos or videos have been sent.",
                "Імена родини та обмеження завантажено. Фото й відео ще не надсилалися.")
            : unreachable
                ? T("Your local scan is saved. No files have been sent.", "Локальне сканування збережено. Файли не надсилалися.")
                : T("Connecting reads family names and upload limits. No photos or videos are sent.",
                    "Під час під’єднання завантажуються імена родини та обмеження. Фото й відео не надсилаються.");
        SectionHeading.Text = unreachable
            ? T("Album", "Альбом")
            : state.AlbumName ?? T("Family album", "Сімейний альбом");
        SectionHeading.Visibility = Visibility.Visible;

        UnreachableCard.Visibility = unreachable ? Visibility.Visible : Visibility.Collapsed;
        UnreachableTitle.Text = T("Can’t reach the album", "Не вдалося зв’язатися з альбомом");
        UnreachableNote.Text = T(
            "Check that the album computer is on and connected to your network.",
            "Перевірте, чи увімкнений комп’ютер з альбомом і чи під’єднаний він до мережі.");
        TryAgainButton.Content = T("Try again", "Спробувати ще раз");
        TryAgainButton.IsEnabled = !state.Busy;

        // Address card
        bool showAddressInput = !state.IsConnected && state.EditingAddress;
        AddressCardTitle.Text = showAddressInput
            ? T("Album address", "Адреса альбому")
            : (string.IsNullOrWhiteSpace(state.Address) ? T("Album address", "Адреса альбому") : state.Address);
        AddressCardNote.Text = state.IsConnected
            ? (state.ConnectedPerson != null
                ? T($"Sending for {state.ConnectedPerson.Name}.", $"Надсилання від імені: {state.ConnectedPerson.Name}.")
                : T("Connected to this album.", "Під’єднано до цього альбому."))
            : unreachable && !string.IsNullOrWhiteSpace(state.AlbumName)
                ? state.AlbumName!
                : T("Check the address before connecting.", "Перевірте адресу перед під’єднанням.");
        EntryAddressInput.Visibility = showAddressInput ? Visibility.Visible : Visibility.Collapsed;
        EntryAddressInput.IsEnabled = !state.Busy;
        AutomationProperties.SetName(EntryAddressInput, T("Album address", "Адреса альбому"));
        EditAddressButton.Content = T("Edit address…", "Змінити адресу…");
        EditAddressButton.Visibility = !state.IsConnected && !showAddressInput ? Visibility.Visible : Visibility.Collapsed;
        EditAddressButton.IsEnabled = !state.Busy;

        syncingInputs = true;
        if (EntryAddressInput.Text != state.Address) EntryAddressInput.Text = state.Address;
        if (EntryCodeInput.Password != state.CodeText) EntryCodeInput.Password = state.CodeText;
        syncingInputs = false;

        // Code card
        CodeInputCard.Visibility = state.IsConnected ? Visibility.Collapsed : Visibility.Visible;
        bool showCodeBox = !state.IsConnected && state.EnteringCode;
        CodeCardTitle.Text = showCodeBox
            ? T("Code from the album", "Код від альбому")
            : T("Have a code from the album?", "Маєте код від альбому?");
        CodeCardNote.Text = showCodeBox
            ? T("Leave blank to use a saved connection or connect without a code.",
                "Залиште порожнім для збереженого під’єднання або з’єднання без коду.")
            : T("You can enter it now and reconnect later.", "Можна ввести його зараз і під’єднатися пізніше.");
        EntryCodeInput.Visibility = showCodeBox ? Visibility.Visible : Visibility.Collapsed;
        EntryCodeInput.IsEnabled = !state.Busy;
        AutomationProperties.SetName(EntryCodeInput, T("Album code, 12 digits", "Код альбому, 12 цифр"));
        EnterCodeButton.Content = T("Enter code…", "Ввести код…");
        EnterCodeButton.Visibility = !state.IsConnected && !showCodeBox ? Visibility.Visible : Visibility.Collapsed;
        EnterCodeButton.IsEnabled = !state.Busy;

        // Source card on unreachable screen (Win-error.png)
        ErrorSourceCard.Visibility = unreachable ? Visibility.Visible : Visibility.Collapsed;
        ErrorSourceTitle.Text = state.SourceKind == EntrySourceKind.Takeout
            ? "Google Photos Takeout"
            : T("Photo folder on this PC", "Папка з фото на цьому ПК");
        ErrorSourceNote.Text = state.SourceSummaryLine(uk);
        ErrorSourceChangeButton.Content = T("Change…", "Змінити…");
        ErrorSourceChangeButton.IsEnabled = !state.Busy;

        EntryComputerNameNote.Text = computerNameNote;
        EntryComputerNameNote.Visibility = !state.IsConnected && !unreachable && !string.IsNullOrWhiteSpace(computerNameNote)
            ? Visibility.Visible : Visibility.Collapsed;

        CodeProblemText.Text = state.Problem ?? "";
        CodeProblemText.Visibility = !unreachable && !string.IsNullOrWhiteSpace(state.Problem)
            ? Visibility.Visible : Visibility.Collapsed;

        ConnectProgress.Visibility = state.Busy ? Visibility.Visible : Visibility.Collapsed;

        // Connected panels
        bool showSameLib = state.IsConnected && state.ConnectedPerson != null && state.OfferedLibrary != null;
        EntrySameLibraryCard.Visibility = showSameLib ? Visibility.Visible : Visibility.Collapsed;
        if (showSameLib)
        {
            EntrySameLibraryHeading.Text = T("Is this the same photo library?", "Це та сама медіатека?");
            EntrySameLibraryBody.Text = sameLibraryBody;
            EntrySameLibraryYesButton.Content = T("Yes, go on from there", "Так, продовжити звідти");
            EntrySameLibraryNoButton.Content = T("No, another library", "Ні, це інша медіатека");
            EntrySameLibraryNote.Text = sameLibraryNote;
        }

        HaveCodeButton.Content = T("I have a code from the album", "Я маю код від альбому");
        HaveCodeButton.Visibility = state.IsConnected && state.ConnectedPerson == null && state.CodeOffered
            ? Visibility.Visible : Visibility.Collapsed;

        EntryHttpWarnText.Text = T(
            "HTTP sends files and locations unencrypted on your network.",
            "HTTP передає файли та місця зйомки без шифрування.");
        EntryHttpWarnCard.Visibility = state.IsConnected && state.ConnectedPerson == null && state.IsHttpAddress
            ? Visibility.Visible : Visibility.Collapsed;

        // Footer buttons
        if (unreachable && !state.EditingAddress && !state.EnteringCode)
        {
            PrimaryButton.Content = T("Match names", "Зіставити імена");
            PrimaryButton.IsEnabled = false;
            SecondaryButton.Content = T("Review locally", "Переглянути локально");
            SecondaryButton.Visibility = Visibility.Visible;
            SecondaryButton.IsEnabled = !state.Busy;
            LeftSecondaryButton.Content = T("Back", "Назад");
            LeftSecondaryButton.Visibility = Visibility.Visible;
            LeftSecondaryButton.IsEnabled = !state.Busy;
        }
        else
        {
            PrimaryButton.Content = state.IsConnected ? T("Continue", "Далі") : T("Connect", "Під’єднатися");
            PrimaryButton.IsEnabled = blocked == null && !state.Busy;
            SecondaryButton.Content = T("Back", "Назад");
            SecondaryButton.Visibility = Visibility.Visible;
            SecondaryButton.IsEnabled = !state.Busy;
            if (!state.IsConnected)
            {
                LeftSecondaryButton.Content = T("Connect later", "Під’єднатися пізніше");
                LeftSecondaryButton.Visibility = Visibility.Visible;
                LeftSecondaryButton.IsEnabled = !state.Busy;
            }
        }
    }

    private void AnnounceChanges(bool uk, Func<string, string, string> T)
    {
        string? message = null;
        if (state.Page != lastAnnouncedPage)
        {
            lastAnnouncedPage = state.Page;
            message = state.Page switch
            {
                EntryPage.Reading => T("Reading your library", "Читаємо медіатеку"),
                EntryPage.FolderConfirm => T("Check this folder and its subfolders", "Перевірте цю папку та її підпапки"),
                EntryPage.Denied => T("We can’t read this folder", "Не вдалося прочитати цю папку"),
                EntryPage.Code => T("Connect to the album", "Під’єднатися до альбому"),
                _ => null
            };
        }
        if (state.Problem != lastAnnouncedProblem && !string.IsNullOrWhiteSpace(state.Problem))
        {
            lastAnnouncedProblem = state.Problem;
            message = state.Problem;
        }
        if (state.IsConnected && state.AlbumName != lastAnnouncedAlbum && !string.IsNullOrWhiteSpace(state.AlbumName))
        {
            lastAnnouncedAlbum = state.AlbumName;
            message = T($"Connected to {state.AlbumName}", $"Під’єднано до «{state.AlbumName}»");
        }
        if (message != null)
        {
            LiveAnnouncement.Text = message;
            if (UIElementAutomationPeer.FromElement(LiveAnnouncement) is { } peer)
                peer.RaiseAutomationEvent(AutomationEvents.LiveRegionChanged);
        }
    }

    private void OnPreviewKeyDown(object sender, KeyEventArgs e)
    {
        if (e.Key == Key.Escape)
        {
            if (StopButton.Visibility == Visibility.Visible && StopButton.IsEnabled)
            {
                e.Handled = true;
                StopRequested?.Invoke();
            }
            else if (SecondaryButton.Visibility == Visibility.Visible && SecondaryButton.IsEnabled)
            {
                e.Handled = true;
                SecondaryClick(sender, e);
            }
        }
        else if (e.Key == Key.Enter && PrimaryButton.Visibility == Visibility.Visible && PrimaryButton.IsEnabled)
        {
            // Do not hijack Enter when focus is on another interactive button or menu.
            if (Keyboard.FocusedElement is Button b && !ReferenceEquals(b, PrimaryButton)) return;
            if (Keyboard.FocusedElement is CheckBox) return;
            e.Handled = true;
            PrimaryActionRequested?.Invoke();
        }
    }

    private void OptionsClick(object sender, RoutedEventArgs e)
    {
        if (OptionsButton.ContextMenu is { } menu)
        {
            menu.PlacementTarget = OptionsButton;
            menu.IsOpen = true;
        }
    }

    private void LargerTextClick(object sender, RoutedEventArgs e)
    {
        state.LargeText = !state.LargeText;
        Sync();
    }

    private void TryDemoClick(object sender, RoutedEventArgs e) => TryDemoRequested?.Invoke();
    private void ClassicLayoutClick(object sender, RoutedEventArgs e) => UseClassicRequested?.Invoke();
    private void ResumeClick(object sender, RoutedEventArgs e) => ResumeRequested?.Invoke();
    private void DismissResumeClick(object sender, RoutedEventArgs e) => DismissResumeRequested?.Invoke();
    private void ChooseTakeoutClick(object sender, RoutedEventArgs e) => ChooseSourceRequested?.Invoke(EntrySourceKind.Takeout);
    private void ChooseFolderClick(object sender, RoutedEventArgs e) => ChooseSourceRequested?.Invoke(EntrySourceKind.Folder);

    private void FolderCheckedChanged(object sender, RoutedEventArgs e)
    {
        if (syncingInputs) return;
        state.FolderChecked = FolderCheckedBox.IsChecked == true;
        Sync();
    }

    private void AddressTextChanged(object sender, TextChangedEventArgs e)
    {
        if (syncingInputs) return;
        state.Address = EntryAddressInput.Text;
        state.ClearProblemOnInput();
        Sync();
    }

    private void CodePasswordChanged(object sender, RoutedEventArgs e)
    {
        if (syncingInputs) return;
        state.CodeText = EntryCodeInput.Password;
        state.ClearProblemOnInput();
        Sync();
    }

    private void EditAddressClick(object sender, RoutedEventArgs e)
    {
        state.EditAddress();
        Sync();
        EntryAddressInput.Focus();
    }

    private void EnterCodeClick(object sender, RoutedEventArgs e)
    {
        state.EditCode();
        Sync();
        EntryCodeInput.Focus();
    }

    private void TryAgainClick(object sender, RoutedEventArgs e) => RetryConnectRequested?.Invoke();

    private void ChangeSourceFromErrorClick(object sender, RoutedEventArgs e) => BackRequested?.Invoke();

    private void HaveCodeClick(object sender, RoutedEventArgs e)
    {
        state.OpenCodeEntry();
        Sync();
        EntryCodeInput.Focus();
    }

    private void SameLibraryYesClick(object sender, RoutedEventArgs e) => SameLibraryYesRequested?.Invoke();
    private void SameLibraryNoClick(object sender, RoutedEventArgs e) => SameLibraryNoRequested?.Invoke();

    private void PrimaryClick(object sender, RoutedEventArgs e) => PrimaryActionRequested?.Invoke();

    private void SecondaryClick(object sender, RoutedEventArgs e)
    {
        if (state.Page == EntryPage.Code && state.Unreachable && !state.EditingAddress && !state.EnteringCode)
            ConnectLaterRequested?.Invoke();
        else
            BackRequested?.Invoke();
    }

    private void LeftSecondaryClick(object sender, RoutedEventArgs e)
    {
        if (state.Page == EntryPage.Code && state.Unreachable && !state.EditingAddress && !state.EnteringCode)
            BackRequested?.Invoke();
        else
            ConnectLaterRequested?.Invoke();
    }

    private void StopClick(object sender, RoutedEventArgs e) => StopRequested?.Invoke();
}
