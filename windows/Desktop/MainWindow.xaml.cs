using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using Microsoft.Win32;
using OurDays.Import;

namespace OurDays.Desktop;

public partial class MainWindow : Window
{
    private readonly AlbumClient client;
    private readonly StateStore store;
    private readonly string? stateDirectory;
    private readonly Func<string?>? pickFolder;
    private CancellationTokenSource? active;
    private Library? library;
    private Selection? selection;
    private SavedAlbumState? pendingResume;
    private int step;
    private bool finished, rulesChanged, syncingStartDate, syncingSender, syncingScans, syncingArchived, syncingUnlabelled, handedOffDuringSend;
    private Uri? activeAlbumAddress;
    private ExactCompareResult? exactCompare;
    private string? exactAdminCookie;
    private HashSet<string>? exactMatchedIds;
    private HashSet<string>? exactDisputedIds;
    private bool exactApplied;

    public MainWindow() : this(null, null) { }

    internal MainWindow(string? stateDirectory, Func<string?>? pickFolder, Demo? demo = null)
    {
        this.demo = demo;
        client = demo == null ? new AlbumClient() : new AlbumClient(demo.Network);
        this.stateDirectory = stateDirectory;
        this.pickFolder = pickFolder;
        store = new StateStore(demo?.NoFolder ?? stateDirectory, ProtectUserOnly);
        InitializeComponent();
        Strings.ApplyStaticText(this);
        PrepareDemo();
        Height = Math.Min(Height, SystemParameters.WorkArea.Height);
        Width = Math.Min(Width, SystemParameters.WorkArea.Width);
        Closed += (_, _) => { active?.Cancel(); client.Dispose(); };
        Filter.SelectionChanged += (_, _) => RefreshPhotos();
        ShowStep(0);
    }

    internal int CurrentStep => step;
    internal bool IsFinished => finished;
    internal bool IsBusy => active != null;
    internal Selection? CurrentSelection => selection;
    internal Library? CurrentLibrary => library;
    internal IReadOnlyDictionary<Photo, CheckBox> MarkedPhotos => marked;

    private static bool IsUkrainian => Strings.Uk;

    private static string TextForPreview(string english, string ukrainian) => Strings.T(english, ukrainian);

    private void RefreshResumeBanner()
    {
        pendingResume = store.LoadLatestPending();
        if (pendingResume is { ProcessingOnAlbum: true, Delivery: { } handedOff })
        {
            ResumeBanner.Visibility = Visibility.Visible;
            ResumeTitle.Text = TextForPreview("Album is organizing your last import", "Альбом упорядковує останній імпорт");
            ResumeDetail.Text = TextForPreview(
                $"Album: {pendingResume.Address} · {handedOff.Sent.Length:N0} photos already received by the album.",
                $"Альбом: {pendingResume.Address} · альбом уже отримав фото: {handedOff.Sent.Length:N0}.");
            ResumeSaved.Content = TextForPreview("Check progress", "Перевірити стан");
            DiscardSaved.Content = TextForPreview("Dismiss", "Приховати");
        }
        else if (pendingResume is { HasUnfinishedWork: true })
        {
            int count = pendingResume.Pending?.Items.Length ?? pendingResume.Delivery?.Sent.Length ?? 0;
            ResumeBanner.Visibility = Visibility.Visible;
            ResumeTitle.Text = TextForPreview("Unfinished import found", "Знайдено незавершений імпорт");
            ResumeDetail.Text = TextForPreview(
                $"Album: {pendingResume.Address} · {count:N0} photos waiting in the last batch.",
                $"Альбом: {pendingResume.Address} · очікує фото в останній партії: {count:N0}.");
            ResumeSaved.Content = TextForPreview("Resume import", "Продовжити імпорт");
            DiscardSaved.Content = TextForPreview("Skip saved resume", "Почати інший імпорт");
        }
        else
        {
            ResumeBanner.Visibility = Visibility.Collapsed;
        }
    }

    private void SaveChoices()
    {
        if (selection == null || demo != null) return;
        try
        {
            var existing = store.Load(selection.Album.Address, selection.Album.Info.AlbumId, selection.Album.Info.Generation);
            store.Save(selection.ExportState(existing) with
            {
                Media = wantedMedia,
                LeftOutApps = SavedApps,
                OwnStartDate = hasOwnStartDate ? LocalDay.Format(ownStartDate) : null,
                HasOwnStartDate = hasOwnStartDate
            });
        }
        catch (Exception ex) when (ex is ImportProblem or IOException or UnauthorizedAccessException)
        {
            // Sending surfaces persistence errors directly; avoid interrupting browsing here.
        }
    }

    private static string UncheckedStatus => TextForPreview("Not checked yet", "Ще не перевірено");

    private void ClearExactSession()
    {
        exactCompare = null;
        exactMatchedIds = null;
        exactDisputedIds = null;
        exactApplied = false;
        AdminPasswordBox.Clear();
        if (exactAdminCookie is { } cookie && selection != null)
        {
            exactAdminCookie = null;
            _ = client.SignOutAdmin(selection.Album.Address, cookie);
        }
        else
        {
            exactAdminCookie = null;
        }
    }

    private void ShowComparison()
    {
        var review = selection!;
        string status = review.ExactMatch is { Available: true } exact
            ? TextForPreview(
                $"Already in album (0 bytes)  ·  {exact.AlreadyInAlbum:N0}\nNew names to add  ·  {exact.NamesToAdd:N0}\nExisting photos to link  ·  {exact.LinksOnly:N0}\nPhotos to upload  ·  {exact.NeedUpload:N0}"
                + (exact.UnresolvedOrHidden > 0 ? $"\nNeeds separate review  ·  {exact.UnresolvedOrHidden:N0}" : "")
                + (exactCompare is { Skipped.Count: > 0 } ? $"\nUnreadable or in use during check  ·  {exactCompare.Skipped.Count:N0}" : ""),
                $"Уже в альбомі (0 байт)  ·  {exact.AlreadyInAlbum:N0}\nНових імен додати  ·  {exact.NamesToAdd:N0}\nЗв’язати наявні фото  ·  {exact.LinksOnly:N0}\nНових фото надіслати  ·  {exact.NeedUpload:N0}"
                + (exact.UnresolvedOrHidden > 0 ? $"\nПотребують окремої перевірки  ·  {exact.UnresolvedOrHidden:N0}" : "")
                + (exactCompare is { Skipped.Count: > 0 } ? $"\nНечитабельні або зайняті під час перевірки  ·  {exactCompare.Skipped.Count:N0}" : ""))
            : review.Known is int known
                ? TextForPreview($"Known to this album from this library  ·  {known:N0}\nNo matching import record  ·  {review.Count - known:N0}",
                    $"Альбом уже отримав із цієї медіатеки  ·  {known:N0}\nБез запису про попередній імпорт  ·  {review.Count - known:N0}")
                : UncheckedStatus;
        ComparisonStatus.Text = status + TextForPreview($"\nStill to check  ·  {review.StillToCheck:N0}",
            $"\nЗалишилось перевірити  ·  {review.StillToCheck:N0}");
        string exactNotice = exactApplied
            ? TextForPreview(
                " Links and names have been applied. Press Send to album when ready to upload only the remaining new photos.",
                " Зв’язки й імена застосовано. Натисніть «Надіслати в альбом», коли будете готові завантажити лише нові фото.")
            : review.Album.Info.SupportsExactComparison
                ? ""
                : TextForPreview(
                    " Exact comparison by file checksum is unavailable on this connection, so the exact number of matches before sending is unknown.",
                    " Точне порівняння за контрольною сумою файлу недоступне на цьому з’єднанні, тому точне число збігів до надсилання невідоме.");
        ComparisonNote.Text = TextForPreview(
            "The check sends only the source type, library and photo IDs, and edit times. No pictures are sent. " +
            "Matches include photos held for review. A new PC or a moved folder can miss matches even if the photos are in the album.",
            "Для перевірки надсилаються лише тип джерела, ідентифікатори медіатеки й фото та час змін. Зображення залишаються на ПК. " +
            "Враховуються й фото на розгляді. На новому ПК або після переміщення папки збігів може не бути, навіть якщо фото вже в альбомі.") + exactNotice;
        CheckAlbum.Content = TextForPreview("Check this album", "Перевірити альбом");
        CheckAlbum.IsEnabled = review.Count > 0;
        CheckAlbum.Visibility = review.Known.HasValue ? Visibility.Collapsed : Visibility.Visible;
        if (review.Album.Info.SupportsExactComparison)
        {
            ExactPanel.Visibility = Visibility.Visible;
            ExactHeading.Text = TextForPreview(
                "Already imported on another computer? Compare exact file checksums (administrator sign-in):",
                "Уже імпортували на іншому комп’ютері? Порівняйте контрольні суми файлів (вхід адміністратора):");
            CheckExactButton.Content = TextForPreview("Compare by checksum", "Порівняти за контрольною сумою");
            CheckExactButton.IsEnabled = review.Count > 0;
            bool canApply = exactCompare is { Pages.Count: > 0 } && !exactApplied
                && (exactCompare.Summary.LinksOnly > 0 || exactCompare.Summary.NamesToAdd > 0);
            ApplyExactButton.Visibility = canApply ? Visibility.Visible : Visibility.Collapsed;
            ApplyExactButton.Content = TextForPreview("Apply links and names", "Застосувати зв’язки й імена");
        }
        else
        {
            ExactPanel.Visibility = Visibility.Collapsed;
            ApplyExactButton.Visibility = Visibility.Collapsed;
        }
    }

    private void ShowStep(int number)
    {
        if (step == 4 && number != 4) ClearExactSession();
        selection?.ClearComparison();
        step = number;
        Feedback.Text = "";
        Scroll.ScrollToTop();
        thumbnails.Cancel();
        thumbnails.Dispose();
        thumbnails = new();
        Steps.Children.Clear();
        var titles = Strings.StepTitles;
        for (int i = 0; i < titles.Length; i++)
        {
            Pages.Children[i].Visibility = i == step ? Visibility.Visible : Visibility.Collapsed;
            var stepText = new TextBlock
            {
                Text = $"{(i < step || finished ? "✓" : (i + 1).ToString())}    {titles[i]}",
                FontWeight = FontWeights.SemiBold,
                FontSize = 17
            };
            stepText.SetResourceReference(TextBlock.ForegroundProperty, i == step ? "SidebarActiveFg" : "SidebarFg");
            var stepBorder = new Border
            {
                CornerRadius = new CornerRadius(8), Padding = new Thickness(14, 11, 0, 11),
                Margin = new Thickness(10, 4, 10, 4),
                Child = stepText
            };
            if (i == step)
                stepBorder.SetResourceReference(Border.BackgroundProperty, "SidebarActiveBg");
            else
                stepBorder.Background = Brushes.Transparent;
            Steps.Children.Add(stepBorder);
        }
        StepNumber.Text = Strings.T($"STEP {number + 1} OF 5", $"КРОК {number + 1} ІЗ 5");
        Back.Visibility = Restart.Visibility = step == 0 || finished ? Visibility.Collapsed : Visibility.Visible;
        Next.IsEnabled = true;
        switch (step)
        {
            case 0:
                Heading.Text = Strings.T("Where are your photos?", "Де ваші фото?");
                Hint.Text = Strings.T("Choose one source to scan on this computer.", "Виберіть одне джерело для сканування на цьому комп’ютері.");
                Next.Content = Strings.T("Choose folder…", "Вибрати папку…");
                RefreshResumeBanner();
                break;
            case 1:
                Heading.Text = Strings.T($"{library!.Photos.Count:N0} photos found", $"Знайдено фото: {library!.Photos.Count:N0}");
                Hint.Text = Strings.T("This report stays local. You can stop here or connect to a family album.",
                    "Цей звіт залишається на комп’ютері. Тут можна зупинитися або під’єднатися до сімейного альбому.");
                Report.Text = library.Counts(IsUkrainian);
                LocalStatus.Text = TextForPreview("Previous imports", "Попередні імпорти") + "  ·  " + UncheckedStatus;
                bool incomplete = NeedsIncompleteArchiveOptIn(library);
                MissingPartsPanel.Visibility = incomplete ? Visibility.Visible : Visibility.Collapsed;
                if (incomplete)
                {
                    var parts = new List<string>();
                    if (library.MissingParts is { Length: > 0 })
                        parts.Add(Strings.T($"Missing Takeout archive parts: {string.Join(", ", library.MissingParts)}.",
                            $"Бракує частин архіву Takeout: {string.Join(", ", library.MissingParts)}."));
                    if (library.UnreadableParts is { Length: > 0 })
                        parts.Add(Strings.T($"Unreadable Takeout archive parts: {string.Join(", ", library.UnreadableParts)}.",
                            $"Нечитабельні частини архіву Takeout: {string.Join(", ", library.UnreadableParts)}."));
                    if (library.CopiesNotRead > 0)
                        parts.Add(Strings.T($"Folders or files that could not be read: {library.CopiesNotRead}.",
                            $"Папок або файлів, які не вдалося прочитати: {library.CopiesNotRead}."));
                    parts.Add(Strings.T(
                        "A copy we cannot read may name someone you keep out, so nothing can be sent. Download or replace the affected parts, or restore access to those folders and files, then choose the export again.",
                        "Копія, яку не вдалося прочитати, може містити людину, яку ви не додаєте, тому надіслати нічого не можна. Завантажте або замініть пошкоджені частини чи відновіть доступ до цих папок і файлів, а потім виберіть експорт знову."));
                    MissingPartsText.Text = string.Join(" ", parts);
                }
                Samples.Children.Clear();
                foreach (var photo in library.Photos.Where(p => p.Data.Trashed != true && p.Data.Archived != true).Take(5)) Samples.Children.Add(Thumbnail(photo, 94));
                Next.Content = Strings.T("Connect", "Під’єднатися");
                Next.IsEnabled = CanContinueFromAlbumStep();
                break;
            case 2:
                Heading.Text = Strings.T("Who belongs in the album?", "Кого додати до альбому?");
                Hint.Text = Strings.T($"Connected to {selection!.Album.Info.Album} at {selection.Album.Address}",
                    $"Під’єднано до «{selection!.Album.Info.Album}» за адресою {selection.Album.Address}");
                bool labeled = selection.Rules.Count > 0;
                bool hasMembers = selection.Album.Info.Members.Length > 0;
                bool canCreateHere = selection.Album.Info.SupportsCreateMembers && selection.Album.Address.Scheme == "https";
                LabelSearch.Visibility = labeled ? Visibility.Visible : Visibility.Collapsed;
                if (!hasMembers)
                {
                    LabelsNote.Text = canCreateHere
                        ? Strings.T(
                            "This album has no family members or pets yet. Add them above (or include photos without names if available) before selecting photos.",
                            "У цьому альбомі ще немає членів сім’ї чи улюбленців. Додайте їх вище (або увімкніть фото без імен, якщо доступно), перш ніж вибирати фото.")
                        : selection.Album.Info.UnlabelledImport
                            ? Strings.T(
                                "This album has no family members or pets yet. Tick “Include photos without names” above, or add members on the album’s admin page and reconnect.",
                                "У цьому альбомі ще немає членів сім’ї чи улюбленців. Увімкніть «Додати фото без імен» вище або додайте учасників на сторінці адміністратора альбому й під’єднайтеся знову.")
                            : Strings.T(
                                "This album has no family members or pets yet. Add members on the album’s admin page, then reconnect to select and send photos.",
                                "У цьому альбомі ще немає членів сім’ї чи улюбленців. Додайте їх на сторінці адміністратора альбому, а потім під’єднайтеся знову, щоб вибрати й надіслати фото.");
                }
                else
                {
                    LabelsNote.Text = labeled
                        ? Strings.T(
                            "Search Google labels below. Choose an album member to select matching photos. Keep out blocks the entire picture. Changing rules resets manual edits.",
                            "Шукайте підписи Google нижче. Виберіть члена сім’ї, щоб додати відповідні фото. «Не додавати» блокує весь знімок. Зміна правил скидає ручні правки.")
                        : Strings.T(
                            "No usable people labels here. Check the photos yourself and tag the people or pets shown on the next screen.",
                            "Тут немає придатних підписів людей. Перегляньте фото й позначте людей або улюбленців на наступному кроці.");
                    LabelsNote.Text += Strings.T(
                        " Missing or incorrect labels can let someone through. Add missing members in the album settings.",
                        " Відсутні або помилкові підписи можуть пропустити зайві фото. Додайте відсутніх членів сім’ї в налаштуваннях альбому.");
                }
                SyncUnlabelledControls();
                SyncCreateMemberControls();
                RenderLabels();
                RenderMemberRules();
                SyncPetsControl();
                ShowMedia();
                Next.IsEnabled = selection.ConflictingRuleMembers().Length == 0;
                break;
            case 3:
                Heading.Text = Strings.T("Review your photos", "Перевірте вибрані фото");
                Hint.Text = Strings.T("Check pictures, choose who’s in them, then apply. Double-click a picture for a larger preview.",
                    "Позначте фото, виберіть, хто на них, і застосуйте. Подвійний клік відкриває більший перегляд.");
                Next.Content = Strings.T("Review import", "Перевірити імпорт");
                RefreshPhotos();
                break;
            case 4:
                if (selection == null)
                {
                    Heading.Text = finished
                        ? Strings.T("Import complete", "Імпорт завершено")
                        : Strings.T("Checking import progress", "Перевіряємо стан імпорту");
                    Hint.Text = Strings.T("Check held photos on the album’s admin page.", "Перевірте затримані фото на сторінці адміністратора альбому.");
                    OpenAlbum.Visibility = finished && activeAlbumAddress != null ? Visibility.Visible : Visibility.Collapsed;
                    Comparison.Visibility = Notice.Visibility = AloneBanner.Visibility = Visibility.Collapsed;
                    if (finished) BackgroundHandoffPanel.Visibility = Visibility.Collapsed;
                    Next.Content = Strings.T("New import", "Новий імпорт");
                    break;
                }
                var s = selection;
                activeAlbumAddress = s.Album.Address;
                DestinationName.Text = $"{s.Album.Info.Album}  ·  {s.Album.Address}";
                Heading.Text = finished
                    ? Strings.T("Import complete", "Імпорт завершено")
                    : TextForPreview($"{s.Count:N0} photos selected", $"Вибрано фото  ·  {s.Count:N0}");
                Hint.Text = finished
                    ? Strings.T("Check held photos on the album’s admin page.", "Перевірте затримані фото на сторінці адміністратора альбому.")
                    : Strings.T("Check the destination before you share.", "Перевірте адресу призначення перед надсиланням.");
                OpenAlbum.Visibility = finished ? Visibility.Visible : Visibility.Collapsed;
                Comparison.Visibility = Notice.Visibility = finished ? Visibility.Collapsed : Visibility.Visible;
                if (finished)
                {
                    AloneBanner.Visibility = Visibility.Collapsed;
                    BackgroundHandoffPanel.Visibility = Visibility.Collapsed;
                }
                if (!finished)
                {
                    BackgroundHandoffPanel.Visibility = Visibility.Collapsed;
                    ProcessingStagesPanel.Children.Clear();
                    ShowComparison();
                    var items = s.Library.Photos.Where(p => s.Get(p) != null).ToArray();
                    string scanLine = s.Scans is { } sc
                        ? (sc.Year is int sy
                            ? Strings.T($"Scans of old photos · {sy} ({sc.Folder})\n", $"Скани старих фото · {sy} ({sc.Folder})\n")
                            : Strings.T($"Scans of old photos · Year unknown ({sc.Folder})\n", $"Скани старих фото · Рік невідомий ({sc.Folder})\n"))
                        : "";
                    var breakdownLines = s.MembersByGroup
                        .Select(m => (m.Name, count: items.Count(p => s.Get(p)!.Members.Contains(m.Id))))
                        .Where(x => x.count > 0)
                        .Select(x => $"{x.Name}    {x.count:N0}")
                        .ToList();
                    if (s.UnlabelledSelectedCount > 0)
                    {
                        breakdownLines.Add(Strings.T(
                            $"Without names (Sort imports)    {s.UnlabelledSelectedCount:N0}",
                            $"Без імен (сортування)    {s.UnlabelledSelectedCount:N0}"));
                    }
                    Details.Text = scanLine + Strings.T(
                        $"{items.Sum(p => p.Bytes) / 1048576d:N1} MB before duplicate checks\n",
                        $"{items.Sum(p => p.Bytes) / 1048576d:N1} МБ до перевірки дублікатів\n") +
                        string.Join("\n", breakdownLines);
                    AloneStatus.Text = LeftOutReport();
                    AloneBanner.Visibility = AloneStatus.Text.Length > 0 ? Visibility.Visible : Visibility.Collapsed;
                    ShowAloneExamples.Visibility = s.SkippedAlone + s.SkippedFew > 0 ? Visibility.Visible : Visibility.Collapsed;
                    Warning.Text = (s.Album.Address.Scheme == "http"
                        ? Strings.T("HTTP is unencrypted on your network. ", "HTTP передає дані мережею без шифрування. ")
                        : "") +
                        Strings.T(
                            "Send checks selected IDs and revisions, then transfers new original files, embedded metadata, dates, locations and member tags. Each completed batch can appear in the family album. Stop cannot undo completed uploads.",
                            "Надсилання перевіряє вибрані ідентифікатори й версії, а потім передає нові оригінали, вбудовані метадані, дати, координати й позначки людей. Кожна завершена партія одразу з’являється в сімейному альбомі. Зупинка не скасовує вже завершені завантаження.");
                }
                bool hasPending = false;
                try { hasPending = !finished && store.Load(s.Album.Address, s.Album.Info.AlbumId, s.Album.Info.Generation)?.HasUnfinishedWork == true; }
                catch (Exception ex) when (ex is ImportProblem or IOException or UnauthorizedAccessException) { }
                Next.Content = finished ? Strings.T("New import", "Новий імпорт")
                    : hasPending ? TextForPreview("Resume import", "Продовжити імпорт")
                    : Strings.T("Send to album", "Надіслати в альбом");
                ShowVideos();
                break;
        }
        ShowDemo();
    }

    private static bool NeedsIncompleteArchiveOptIn(Library? lib) => lib is { IncompleteTakeout: true };

    // An incomplete Takeout export can no longer be sent "with the parts I have": a lost copy may carry a Keep out label.
    private bool CanContinueFromAlbumStep() =>
        library != null && library.Photos.Count + library.VideoFiles > 0 && !NeedsIncompleteArchiveOptIn(library);


    private async void NextClick(object sender, RoutedEventArgs args) => await RunStep(checkOnly: false);
    private async void CheckClick(object sender, RoutedEventArgs args) => await RunStep(checkOnly: true);

    private async void CheckExactClick(object sender, RoutedEventArgs args)
    {
        if (active != null || step != 4 || finished || selection == null) return;
        string password = AdminPasswordBox.Password;
        if (string.IsNullOrEmpty(password))
        {
            Feedback.Text = Strings.T(
                "Enter the administrator password to compare by checksum.",
                "Введіть пароль адміністратора для порівняння за контрольною сумою.");
            return;
        }
        using var operation = new CancellationTokenSource();
        active = operation;
        Pages.IsEnabled = false;
        Restart.IsEnabled = Back.IsEnabled = Next.IsEnabled = false;
        Stop.Visibility = Spinner.Visibility = Visibility.Visible;
        var stop = operation.Token;
        try
        {
            var progress = new Progress<string>(text => { if (active == operation) Feedback.Text = Strings.TranslateProgress(text); });
            if (exactAdminCookie is { } priorCookie)
            {
                exactAdminCookie = null;
                await client.SignOutAdmin(selection.Album.Address, priorCookie, stop);
            }
            Feedback.Text = Strings.T("Verifying album identity…", "Перевіряємо альбом…");
            await client.VerifyDestination(selection, stop);
            Feedback.Text = Strings.T("Signing in as administrator…", "Входимо як адміністратор…");
            string cookie = await client.SignInAdmin(selection.Album.Address, AdminNameBox.Text, password, stop);
            AdminPasswordBox.Clear();
            ExactCompareResult compared;
            try
            {
                compared = await client.CompareExactBySha(selection, ProfileKey(), cookie, progress, stop);
            }
            catch
            {
                await client.SignOutAdmin(selection.Album.Address, cookie, CancellationToken.None);
                throw;
            }
            exactAdminCookie = cookie;
            exactCompare = compared;
            exactApplied = false;
            // Always keep matched and disputed IDs as "do not upload" regardless of whether Apply is approved or declined.
            // Approval only decides whether links and names are written to existing album photos.
            exactMatchedIds = new HashSet<string>(compared.MatchedIds, StringComparer.Ordinal);
            exactDisputedIds = new HashSet<string>(compared.DisputedIds, StringComparer.Ordinal);
            Feedback.Text = "";
            ShowComparison();
        }
        catch (Exception ex)
        {
            AdminPasswordBox.Clear();
            Feedback.Text = ex switch
            {
                ImportProblem problem => Strings.TranslateProblem(problem.Message),
                OperationCanceledException when stop.IsCancellationRequested => TextForPreview("Check stopped.", "Перевірку зупинено."),
                HttpRequestException or OperationCanceledException =>
                    Strings.T(
                        "Could not reach the album. Check its address, trusted certificate and network connection, then try again.",
                        "Не вдалося зв’язатися з альбомом. Перевірте адресу, довірений сертифікат і з’єднання з мережею, а потім спробуйте ще раз."),
                _ => Strings.T(
                    "Exact comparison could not be completed. Try again.",
                    "Не вдалося завершити точне порівняння. Спробуйте ще раз.")
            };
        }
        finally
        {
            active = null;
            Pages.IsEnabled = Restart.IsEnabled = Back.IsEnabled = true;
            Next.IsEnabled = true;
            Stop.Visibility = Spinner.Visibility = Visibility.Collapsed;
        }
    }

    private async void ApplyExactClick(object sender, RoutedEventArgs args)
    {
        if (active != null || step != 4 || finished || selection == null || exactCompare == null || exactApplied || exactAdminCookie == null)
            return;
        var s = exactCompare.Summary;
        string prompt = Strings.T(
            $"Approve updates to photos already in the album?\n\nExisting photos to link: {s.LinksOnly:N0}\nNew names to add: {s.NamesToAdd:N0}\nImage bytes sent in this step: 0\n\nNo new photos are uploaded until you press “Send to album” afterwards.",
            $"Підтвердити оновлення для фото, які вже є в альбомі?\n\nЗв’язати наявні фото: {s.LinksOnly:N0}\nДодати нових імен: {s.NamesToAdd:N0}\nПередано байтів зображень на цьому кроці: 0\n\nНові фото не завантажуються, доки ви окремо не натиснете «Надіслати в альбом».");
        if (MessageBox.Show(this, prompt, "Our Days", MessageBoxButton.YesNo) != MessageBoxResult.Yes)
            return;

        using var operation = new CancellationTokenSource();
        active = operation;
        Pages.IsEnabled = false;
        Restart.IsEnabled = Back.IsEnabled = Next.IsEnabled = false;
        Stop.Visibility = Spinner.Visibility = Visibility.Visible;
        var stop = operation.Token;
        try
        {
            var progress = new Progress<string>(text => { if (active == operation) Feedback.Text = Strings.TranslateProgress(text); });
            var applied = await client.ApplyExactUpdates(selection, ProfileKey(), exactAdminCookie, exactCompare, progress, stop);
            exactMatchedIds ??= new HashSet<string>(StringComparer.Ordinal);
            exactMatchedIds.UnionWith(applied.MatchedIds);
            exactDisputedIds ??= new HashSet<string>(StringComparer.Ordinal);
            exactDisputedIds.UnionWith(applied.DisputedIds);
            exactApplied = true;
            Feedback.Text = Strings.T(
                $"Linked {applied.LinksAdded:N0} photos and added {applied.NamesAdded:N0} names (0 image bytes sent).",
                $"Зв’язано фото: {applied.LinksAdded:N0}, додано імен: {applied.NamesAdded:N0} (передано 0 байтів зображень).");
            ShowComparison();
        }
        catch (Exception ex)
        {
            // Clear the failed proposal so Apply does not repeat a failing path; keep exactMatchedIds/exactDisputedIds
            // so Send to album still skips already-matched and disputed photos.
            exactCompare = null;
            ShowComparison();
            Feedback.Text = ex switch
            {
                ImportProblem problem => Strings.TranslateProblem(problem.Message),
                OperationCanceledException when stop.IsCancellationRequested => TextForPreview("Stopped.", "Зупинено."),
                HttpRequestException or OperationCanceledException =>
                    Strings.T(
                        "Could not reach the album. Check its address, trusted certificate and network connection, then try again.",
                        "Не вдалося зв’язатися з альбомом. Перевірте адресу, довірений сертифікат і з’єднання з мережею, а потім спробуйте ще раз."),
                _ => Strings.T(
                    "Could not apply links and names. Compare again and retry.",
                    "Не вдалося застосувати зв’язки й імена. Порівняйте ще раз і повторіть спробу.")
            };
        }
        finally
        {
            active = null;
            Pages.IsEnabled = Restart.IsEnabled = Back.IsEnabled = true;
            Next.IsEnabled = true;
            Stop.Visibility = Spinner.Visibility = Visibility.Collapsed;
        }
    }

    private async Task RunStep(bool checkOnly)
    {
        if (active != null || (checkOnly && (step != 4 || finished))) return;
        if (finished) { if (demo != null) Close(); else Reset(); return; }
        if (step == 2)
        {
            if (!VideoChoiceMade()) return;
            if (selection!.ConflictingRuleMembers().Length > 0)
            {
                Feedback.Text = Strings.TranslateProblem("Give every label for the same person the same rule before sending.");
                return;
            }
            bool scansMode = selection.Album.Info.Scans && ScansCheck.IsChecked == true;
            if (scansMode)
            {
                int? scanYear = null;
                if (ScansUnknownCheck.IsChecked != true)
                {
                    if (!int.TryParse(ScansYearInput.Text.Trim(), out int parsedYear) || parsedYear < 1800 || parsedYear > 2100)
                    {
                        Feedback.Text = Strings.TranslateProblem("Enter a four-digit year, or choose Year unknown.");
                        return;
                    }
                    scanYear = parsedYear;
                }
                if (selection.Scans == null || selection.Scans.Year != scanYear)
                {
                    selection.SetScans(true, scanYear);
                    SyncStartDateControls();
                    rulesChanged = true;
                }
            }
            else if (selection.Scans != null)
            {
                selection.SetScans(false, null);
                rulesChanged = true;
            }
            if (rulesChanged)
            {
                if (selection.Rules.Count > 0) selection.ApplyRules();
                else selection.ReapplyWithOthersToChoices();
            }
            rulesChanged = false;
            SaveChoices();
            if (VideosOnly) await PreviewImport();
            else ShowStep(3);
            return;
        }
        if (step == 3)
        {
            if (marked.Values.Any(box => box.IsChecked == true))
            {
                Feedback.Text = Strings.T("Apply or clear the checkmarks on this page first.", "Спочатку застосуйте або зніміть позначки на цій сторінці.");
                return;
            }
            SaveChoices();
            if (selection!.Count > 0 || VideosReady) await PreviewImport();
            return;
        }
        string? chosenFolder = null;
        if (step == 0 && demo == null)
        {
            if (pickFolder != null)
            {
                chosenFolder = pickFolder();
                if (string.IsNullOrEmpty(chosenFolder)) return;
            }
            else
            {
                var picker = new OpenFolderDialog { Title = Strings.T("Choose a local photo folder", "Виберіть локальну папку з фото") };
                if (picker.ShowDialog(this) != true) return;
                chosenFolder = picker.FolderName;
            }
        }
        using var operation = new CancellationTokenSource();
        active = operation;
        handedOffDuringSend = false;
        Stop.Content = Strings.T("Stop", "Зупинити");
        Pages.IsEnabled = false;
        Restart.IsEnabled = Back.IsEnabled = Next.IsEnabled = false;
        Stop.Visibility = Spinner.Visibility = Visibility.Visible;
        var stop = operation.Token;
        try
        {
            if (step == 0)
            {
                Feedback.Text = Strings.T("Reading this folder…", "Читаємо цю папку…");
                var path = chosenFolder!;
                bool takeout = Google.IsChecked == true;
                var count = new Progress<int>(n => { if (active == operation) Feedback.Text = Strings.T($"Scanning · {n:N0} photos", $"Сканування · {n:N0} фото"); });
                library?.ReleaseArchives();
                ForgetVideos();
                ResetLastImportState();
                libraryReadDay = LocalDay.Today();
                library = demo?.Read(takeout) ?? await Task.Run(() => Library.Scan(path, takeout, stop, count), stop);
                ShowStep(1);
            }
            else if (step == 1)
            {
                if (!CanContinueFromAlbumStep())
                {
                    Feedback.Text = Strings.T(
                        "Part of this export is missing or cannot be read. Restore it, then choose the export again.",
                        "Частина цього експорту відсутня або не читається. Відновіть її, а потім виберіть експорт знову.");
                    return;
                }
                Feedback.Text = Strings.T("Reading album settings…", "Зчитуємо налаштування альбому…");
                var target = demo != null ? Demo.Album : await client.Connect(Address.Text, stop);
                ForgetVideos();
                selection = new Selection(library!, target);
                activeAlbumAddress = target.Address;
                var prior = store.Load(target.Address, target.Info.AlbumId, target.Info.Generation);
                RememberVideos(prior);
                ownStartDate = LocalDay.Parse(prior?.OwnStartDate);
                hasOwnStartDate = prior?.HasOwnStartDate == true;
                datesChosenByUser = false;
                proposedLastImportStart = null;
                albumOverlapHint = null;
                if (prior != null)
                {
                    selection.RestoreFrom(prior);
                    rulesChanged = false;
                }
                else
                {
                    rulesChanged = true;
                }
                ProposeStartDate(prior, allowAlbumOverlap: true);
                SyncArchivedControls();
                SyncUnlabelledControls();
                SyncCreateMemberControls();
                SyncSenderControls();
                SyncScansControls();
                SaveChoices();
                Filter.SelectedIndex = 0;
                Search.Clear();
                LabelSearch.Clear();
                labelPage = 0;
                Date.SelectedDate = null;
                ZoneTools.IsExpanded = false;
                bool hasDates = library!.IsTakeout && library.Photos.Any(p => p.Data.TakenAt != null);
                ZoneTools.Visibility = hasDates ? Visibility.Visible : Visibility.Collapsed;
                if (hasDates)
                {
                    ZonePicker.ItemsSource = TimeZoneInfo.GetSystemTimeZones();
                    ZonePicker.SelectedValue = selection.DefaultTimeZoneId;
                }
                BuildTags();
                ShowStep(2);
            }
            else if (checkOnly)
            {
                ClearExactSession();
                Feedback.Text = TextForPreview("Checking previous imports…", "Перевіряємо попередні імпорти…");
                await client.Compare(selection!, ProfileKey(), stop);
                Feedback.Text = "";
                ShowComparison();
            }
            else
            {
                var preMatched = exactMatchedIds;
                var disputed = exactDisputedIds;
                int disputedCount = disputed?.Count ?? 0;
                selection!.ClearComparison();
                ShowComparison();
                var progress = new Progress<string>(text => { if (active == operation) Feedback.Text = Strings.TranslateProgress(text); });
                var runProgress = new Progress<BackgroundRunProgress>(bg => { if (active == operation) UpdateBackgroundRunUi(bg); });
                var sent = await SendChosen(progress, runProgress, preMatched, disputed, stop);
                FinishLastImportRun(sent);
                var outcome = sent.Photos ?? new SendOutcome(new(0, 0, 0, 0), ResumeReport.Empty, []);
                ClearExactSession();
                var result = outcome.Summary;
                finished = true;
                ShowStep(4);
                string resumeNote = outcome.Resume.Note(IsUkrainian);
                string skippedNote = SkippedReport.Format(outcome.Skipped, IsUkrainian);
                string disputedNote = disputedCount > 0
                    ? Strings.T($"\n{disputedCount:N0} need separate review on the album", $"\nПотребують окремої перевірки в альбомі: {disputedCount:N0}")
                    : "";
                string earlierNote = outcome.EarlierRun is { } prevRun
                    ? Strings.T(
                        $"\nEarlier background import finished: {prevRun.Added:N0} added · {prevRun.AlreadyInAlbum:N0} already here · {prevRun.Waiting:N0} waiting · {prevRun.Failed:N0} failed",
                        $"\nПопередній фоновий імпорт завершено: додано {prevRun.Added:N0} · уже в альбомі {prevRun.AlreadyInAlbum:N0} · очікує {prevRun.Waiting:N0} · помилок {prevRun.Failed:N0}")
                    : "";
                Details.Text = string.Join("\n\n", new[]
                {
                    sent.Photos == null ? "" : FormatSendDetails(result, disputedNote + earlierNote, resumeNote, skippedNote),
                    sent.Videos == null ? "" : VideoResult(sent.Videos)
                }.Where(part => part != ""));
                string? warning = outcome.Warning ?? sent.Videos?.Warning;
                if (!string.IsNullOrEmpty(warning))
                {
                    string translatedWarning = Strings.TranslateProblem(warning);
                    Warning.Text = translatedWarning;
                    Notice.Visibility = Visibility.Visible;
                    Feedback.Text = translatedWarning;
                }
                else
                {
                    Feedback.Text = "";
                }
            }
        }
        catch (Exception ex)
        {
            if (checkOnly)
            {
                ShowComparison();
                Feedback.Text = stop.IsCancellationRequested
                    ? TextForPreview("Check stopped.", "Перевірку зупинено.")
                    : TextForPreview("Check incomplete. Retry or reconnect and review your selection.",
                        "Перевірку не завершено. Повторіть або під’єднайтеся знову й перевірте вибрані фото.");
                return;
            }
            if (ex is OperationCanceledException && stop.IsCancellationRequested && handedOffDuringSend)
            {
                ShowHandedOffBackgroundCompletion();
                return;
            }
            Feedback.Text = ex switch
            {
                ImportProblem problem => Strings.TranslateProblem(problem.Message),
                OperationCanceledException when stop.IsCancellationRequested => step == 4 ?
                    Strings.T(
                        "Stopped. Choose Resume import to continue with the same photos. Earlier batches may already be visible.",
                        "Зупинено. Натисніть «Продовжити імпорт», щоб продовжити з тими самими фото. Попередні партії вже можуть бути видимі.")
                    : Strings.T("Stopped.", "Зупинено."),
                HttpRequestException or OperationCanceledException =>
                    Strings.T(
                        "Could not reach the album. Check its address, trusted certificate and network connection, then choose Resume import.",
                        "Не вдалося зв’язатися з альбомом. Перевірте адресу, довірений сертифікат і з’єднання з мережею, а потім натисніть «Продовжити імпорт»."),
                _ => Strings.T(
                    "Could not read the selected files or local settings. Check permissions and try again.",
                    "Не вдалося прочитати вибрані файли або локальні налаштування. Перевірте права доступу й спробуйте ще раз.")
            };
            if (step == 4 && demo == null) Next.Content = Strings.T("Resume import", "Продовжити імпорт");
        }
        finally
        {
            active = null;
            handedOffDuringSend = false;
            Stop.Content = Strings.T("Stop", "Зупинити");
            Pages.IsEnabled = Restart.IsEnabled = Back.IsEnabled = true;
            Next.IsEnabled = step != 1 || CanContinueFromAlbumStep();
            Stop.Visibility = Spinner.Visibility = Visibility.Collapsed;
        }
    }

    private static string FormatSendDetails(Summary result, string disputedNote = "", string resumeNote = "", string skippedNote = "") =>
        Strings.T(
            $"{result.Added:N0} added\n{result.AlreadyInAlbum:N0} already handled by this album\n{result.Waiting:N0} waiting for review\n{result.Failed:N0} failed" +
            (result.Failed > 0 ? "\nCheck missing dates or unreadable files before retrying." : ""),
            $"Додано: {result.Added:N0}\nУже є в альбомі або оброблено раніше: {result.AlreadyInAlbum:N0}\nОчікує на розгляд: {result.Waiting:N0}\nНе вдалося додати: {result.Failed:N0}" +
            (result.Failed > 0 ? "\nПеревірте відсутні дати або пошкоджені файли перед повторною спробою." : "")) +
        disputedNote +
        (string.IsNullOrEmpty(resumeNote) ? "" : "\n" + resumeNote) +
        (string.IsNullOrEmpty(skippedNote) ? "" : "\n" + skippedNote);

    private void ShowHandedOffBackgroundCompletion()
    {
        finished = true;
        ShowStep(4);
        Heading.Text = Strings.T("Files handed off to the album", "Файли передано в альбом");
        Hint.Text = Strings.T(
            "Safe to close — the album server will finish organizing in the background.",
            "Можна закрити програму — сервер альбому завершить упорядкування у фоновому режимі.");
        Details.Text = Strings.T(
            "All selected files have been uploaded and queued on the album server.\nYou can close Our Days now, or reopen later to check the final counts.",
            "Усі вибрані файли надіслано й поставлено в чергу на сервері альбому.\nМожна закрити Our Days зараз або відкрити пізніше, щоб перевірити підсумки.");
        Feedback.Text = "";
    }

    private void UpdateBackgroundRunUi(BackgroundRunProgress bg)
    {
        handedOffDuringSend = bg.HandedOff;
        if (!bg.HandedOff) return;

        Stop.Content = Strings.T("Finish in background", "Завершити у фоні");
        Comparison.Visibility = Notice.Visibility = Visibility.Collapsed;
        BackgroundHandoffPanel.Visibility = Visibility.Visible;
        HandoffTitle.Text = Strings.T(
            "Upload complete. Safe to close — the album server will finish organizing in the background.",
            "Надсилання завершено. Програму можна закрити — сервер альбому завершить упорядкування у фоновому режимі.");
        HandoffSubtitle.Text = bg.TrackingProcessing
            ? Strings.T("Organizing your photos on the album server:", "Упорядковуємо ваші фото на сервері альбому:")
            : Strings.T($"Checked by the album: {bg.Checked:N0} of {bg.Total:N0}", $"Перевірено альбомом: {bg.Checked:N0} із {bg.Total:N0}");

        ProcessingStagesPanel.Children.Clear();
        foreach (var stage in bg.Stages)
        {
            bool stageDone = stage.Done == stage.Total && !stage.Failed;
            string icon = stage.Failed ? "!" : stageDone ? "✓" : stage.Active ? "●" : "○";
            var row = new DockPanel { Margin = new Thickness(0, 4, 0, 2) };
            var countText = new TextBlock
            {
                Text = $"{stage.Done:N0} / {stage.Total:N0}",
                FontWeight = FontWeights.SemiBold,
                Margin = new Thickness(8, 0, 0, 0)
            };
            DockPanel.SetDock(countText, Dock.Right);
            row.Children.Add(countText);
            var stageLabel = new TextBlock
            {
                Text = $"{icon}  {stage.Label(IsUkrainian)}"
            };
            stageLabel.SetResourceReference(TextBlock.ForegroundProperty, stage.Failed ? "DangerStageFg" : "Muted");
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

        if (bg.SecondsRemaining is int sec && sec > 0)
        {
            int mins = Math.Max(1, (int)Math.Ceiling(sec / 60d));
            HandoffEta.Text = Strings.T(
                $"Estimated time remaining: about {mins:N0} min",
                $"Орієнтовний час до завершення: близько {mins:N0} хв");
        }
        else
        {
            HandoffEta.Text = "";
        }
    }

    private async void ResumeSavedClick(object sender, RoutedEventArgs args)
    {
        if (active != null || pendingResume is not { HasUnfinishedWork: true } saved) return;
        using var operation = new CancellationTokenSource();
        active = operation;
        handedOffDuringSend = false;
        Stop.Content = Strings.T("Stop", "Зупинити");
        Pages.IsEnabled = false;
        Restart.IsEnabled = Back.IsEnabled = Next.IsEnabled = false;
        Stop.Visibility = Spinner.Visibility = Visibility.Visible;
        var stop = operation.Token;
        try
        {
            if (saved.ProcessingOnAlbum)
            {
                activeAlbumAddress = AlbumClient.Origin(saved.Address);
                DestinationName.Text = activeAlbumAddress.AbsoluteUri;
                Details.Text = "";
                finished = false;
                ShowStep(4);
                var progress = new Progress<string>(text => { if (active == operation) Feedback.Text = Strings.TranslateProgress(text); });
                var runProgress = new Progress<BackgroundRunProgress>(bg => { if (active == operation) UpdateBackgroundRunUi(bg); });
                var outcome = await client.FollowDelivery(activeAlbumAddress, store, progress, runProgress, stop);
                try
                {
                    // FollowDelivery only follows a sealed photo delivery; videos were never completed here.
                    store.FinishRun(
                        activeAlbumAddress, saved.AlbumId, saved.Generation,
                        photosLeftOut: outcome.Summary.UnresolvedFailures > 0 || outcome.Skipped.Length > 0,
                        videosLeftOut: false,
                        videosCompleted: false);
                }
                catch (Exception ex) when (ex is ImportProblem or IOException or UnauthorizedAccessException) { }
                finished = true;
                ShowStep(4);
                Details.Text = FormatSendDetails(outcome.Summary);
                if (!string.IsNullOrEmpty(outcome.Warning))
                {
                    string translatedWarning = Strings.TranslateProblem(outcome.Warning);
                    Warning.Text = translatedWarning;
                    Notice.Visibility = Visibility.Visible;
                    Feedback.Text = translatedWarning;
                }
                else
                {
                    Feedback.Text = "";
                }
                return;
            }

            string savedRoot = saved.Pending?.Root ?? saved.Delivery?.Root ?? saved.Root ?? "";
            string savedSource = saved.Pending?.Source ?? saved.Delivery?.Source ?? saved.Source ?? "windows-folder";
            Feedback.Text = TextForPreview("Reading saved folder…", "Читаємо збережену папку…");
            bool takeout = savedSource == "google-takeout";
            Google.IsChecked = takeout;
            FolderRadio.IsChecked = !takeout;
            library?.ReleaseArchives();
            ForgetVideos();
            ResetLastImportState();
            libraryReadDay = LocalDay.Today();
            library = await Task.Run(() => Library.Scan(savedRoot, takeout, stop), stop);
            Address.Text = saved.Address;
            if (NeedsIncompleteArchiveOptIn(library))
            {
                ShowStep(1);
                Feedback.Text = Strings.T(
                    "Part of this export is missing or cannot be read. Restore it, then resume.",
                    "Частина цього експорту відсутня або не читається. Відновіть її, а потім продовжте.");
                return;
            }
            Feedback.Text = TextForPreview("Connecting to the album…", "Під’єднуємося до альбому…");
            var target = await client.Connect(saved.Address, stop);
            selection = new Selection(library, target);
            activeAlbumAddress = target.Address;
            var matched = store.Load(target.Address, target.Info.AlbumId, target.Info.Generation);
            RememberVideos(matched);
            ownStartDate = LocalDay.Parse(matched?.OwnStartDate);
            hasOwnStartDate = matched?.HasOwnStartDate == true;
            datesChosenByUser = false;
            if (matched != null)
            {
                selection.RestoreFrom(matched);
                rulesChanged = false;
            }
            else
            {
                rulesChanged = true;
            }
            ProposeStartDate(matched, allowAlbumOverlap: false);
            SyncArchivedControls();
            SyncUnlabelledControls();
            SyncCreateMemberControls();
            SyncSenderControls();
            SyncScansControls();
            BuildTags();
            ShowStep(matched?.HasUnfinishedWork == true ? 4 : 2);
        }
        catch (Exception ex)
        {
            if (ex is OperationCanceledException && stop.IsCancellationRequested && handedOffDuringSend)
            {
                ShowHandedOffBackgroundCompletion();
                return;
            }
            Feedback.Text = ex switch
            {
                ImportProblem problem => Strings.TranslateProblem(problem.Message),
                OperationCanceledException when stop.IsCancellationRequested => TextForPreview("Stopped.", "Зупинено."),
                HttpRequestException or OperationCanceledException =>
                    Strings.T(
                        "Could not reach the album. Check its address, trusted certificate and network connection, then try again.",
                        "Не вдалося зв’язатися з альбомом. Перевірте адресу, довірений сертифікат і з’єднання з мережею, а потім спробуйте ще раз."),
                _ => Strings.T(
                    "Could not read the selected files or local settings. Check permissions and try again.",
                    "Не вдалося прочитати вибрані файли або локальні налаштування. Перевірте права доступу й спробуйте ще раз.")
            };
        }
        finally
        {
            active = null;
            handedOffDuringSend = false;
            Stop.Content = Strings.T("Stop", "Зупинити");
            Pages.IsEnabled = Restart.IsEnabled = Back.IsEnabled = true;
            Next.IsEnabled = step != 1 || CanContinueFromAlbumStep();
            Stop.Visibility = Spinner.Visibility = Visibility.Collapsed;
        }
    }

    private void DiscardSavedClick(object sender, RoutedEventArgs args)
    {
        if (pendingResume == null) return;
        try { store.ClearPending(new Uri(pendingResume.Address), pendingResume.AlbumId); }
        catch (Exception ex) when (ex is ImportProblem or IOException or UnauthorizedAccessException) { }
        RefreshResumeBanner();
    }

    private static void ProtectUserOnly(string path)
    {
        if (!OperatingSystem.IsWindows()) return;
        var user = WindowsIdentity.GetCurrent().User;
        if (user == null) return;
        if (Directory.Exists(path))
        {
            var dir = new DirectoryInfo(path);
            var acl = new DirectorySecurity();
            acl.SetAccessRuleProtection(isProtected: true, preserveInheritance: false);
            acl.AddAccessRule(new FileSystemAccessRule(
                user, FileSystemRights.FullControl,
                InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit,
                PropagationFlags.None, AccessControlType.Allow));
            dir.SetAccessControl(acl);
        }
        else if (File.Exists(path))
        {
            var file = new FileInfo(path);
            var acl = new FileSecurity();
            acl.SetAccessRuleProtection(isProtected: true, preserveInheritance: false);
            acl.AddAccessRule(new FileSystemAccessRule(
                user, FileSystemRights.FullControl, AccessControlType.Allow));
            file.SetAccessControl(acl);
        }
    }

    private string ProfileKey()
    {
        if (demo != null) throw new InvalidOperationException("The demo has no key.");
        string dir = stateDirectory ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "OurDays");
        Directory.CreateDirectory(dir);
        ProtectUserOnly(dir);
        string file = Path.Combine(dir, "import.key");
        if (!File.Exists(file))
        {
            using var stream = File.Open(file, FileMode.CreateNew, FileAccess.Write, FileShare.None);
            stream.Write(RandomNumberGenerator.GetBytes(32));
        }
        ProtectUserOnly(file);
        byte[] key = File.ReadAllBytes(file);
        if (key.Length != 32) throw new ImportProblem("The local import key is incomplete.");
        return Convert.ToHexString(key);
    }

    private void SyncScansControls()
    {
        syncingScans = true;
        try
        {
            bool supported = selection != null && selection.Album.Info.Scans;
            if (!supported)
            {
                ScansPanel.Visibility = Visibility.Collapsed;
                ScansCheck.IsChecked = false;
                ScansUnknownCheck.IsChecked = true;
                ScansYearInput.Clear();
                ScansOptions.Visibility = Visibility.Collapsed;
                ScansYearInput.IsEnabled = false;
                StartDatePanel.Visibility = Visibility.Visible;
                selection?.SetScans(false, null);
                return;
            }
            ScansPanel.Visibility = Visibility.Visible;
            bool on = selection!.Scans != null;
            ScansCheck.IsChecked = on;
            ScansUnknownCheck.IsChecked = !on || selection.Scans!.Year == null;
            ScansYearInput.Text = selection.Scans?.Year?.ToString() ?? "";
            ScansOptions.Visibility = on ? Visibility.Visible : Visibility.Collapsed;
            ScansYearInput.IsEnabled = on && ScansUnknownCheck.IsChecked != true;
            StartDatePanel.Visibility = on ? Visibility.Collapsed : Visibility.Visible;
        }
        finally { syncingScans = false; }
    }

    private void ScansToggled(object sender, RoutedEventArgs e)
    {
        if (syncingScans || ScansCheck == null || ScansUnknownCheck == null || ScansOptions == null || ScansYearInput == null) return;
        bool on = ScansCheck.IsChecked == true;
        ScansOptions.Visibility = on ? Visibility.Visible : Visibility.Collapsed;
        ScansYearInput.IsEnabled = on && ScansUnknownCheck.IsChecked != true;
        if (StartDatePanel != null) StartDatePanel.Visibility = on ? Visibility.Collapsed : Visibility.Visible;
        if (selection != null && !on && selection.Scans != null)
        {
            selection.SetScans(false, null);
            rulesChanged = true;
            ProposeStartDate();
        }
    }

    private void SyncSenderControls()
    {
        syncingSender = true;
        try
        {
            SenderPicker.Items.Clear();
            if (selection == null || !selection.Album.Info.RecordsSenders)
            {
                SenderPanel.Visibility = Visibility.Collapsed;
                return;
            }
            var people = selection.PersonSenders;
            SenderPanel.Visibility = people.Length > 0 ? Visibility.Visible : Visibility.Collapsed;
            SenderPicker.Items.Add(Strings.T("Rather not say", "Краще не вказувати"));
            int selectedIndex = 0;
            for (int i = 0; i < people.Length; i++)
            {
                SenderPicker.Items.Add(people[i].Name);
                if (string.Equals(people[i].Id, selection.SenderId, StringComparison.Ordinal))
                    selectedIndex = i + 1;
            }
            SenderPicker.SelectedIndex = selectedIndex;
        }
        finally { syncingSender = false; }
    }

    private void SenderPicked(object? sender, SelectionChangedEventArgs e)
    {
        if (syncingSender || selection == null || !selection.Album.Info.RecordsSenders) return;
        int idx = SenderPicker.SelectedIndex;
        var people = selection.PersonSenders;
        selection.SetSender(idx > 0 && idx <= people.Length ? people[idx - 1].Id : null);
        SaveChoices();
    }

    private void SyncArchivedControls()
    {
        syncingArchived = true;
        try
        {
            if (selection == null || (selection.ArchivedCount == 0 && selection.TrashedCount == 0))
            {
                ArchivedPanel.Visibility = Visibility.Collapsed;
                return;
            }
            ArchivedPanel.Visibility = Visibility.Visible;
            if (selection.ArchivedCount > 0)
            {
                IncludeArchivedCheck.Visibility = Visibility.Visible;
                IncludeArchivedCheck.Content = Strings.T(
                    $"Include archived Google Photos ({selection.ArchivedCount:N0})",
                    $"Додавати фото з архіву Google Photos ({selection.ArchivedCount:N0})");
                IncludeArchivedCheck.IsChecked = selection.IncludeArchived;
            }
            else
            {
                IncludeArchivedCheck.Visibility = Visibility.Collapsed;
            }
            if (selection.TrashedCount > 0)
            {
                TrashedHint.Text = Strings.T(
                    $"{selection.TrashedCount:N0} photos in Google Photos trash are skipped automatically.",
                    $"Фото в кошику Google Photos ({selection.TrashedCount:N0}) пропускаються автоматично.");
                TrashedHint.Visibility = Visibility.Visible;
            }
            else
            {
                TrashedHint.Text = "";
                TrashedHint.Visibility = Visibility.Collapsed;
            }
        }
        finally { syncingArchived = false; }
    }

    private void ArchivedToggled(object sender, RoutedEventArgs e)
    {
        if (syncingArchived || selection == null) return;
        selection.SetIncludeArchived(IncludeArchivedCheck.IsChecked == true);
        rulesChanged = true;
        SaveChoices();
    }

    private bool syncingPets;

    private void SyncPetsControl()
    {
        if (selection == null || !selection.Album.Info.Members.Any(m => m.IsPet))
        {
            IncludePetsCheck.Visibility = Visibility.Collapsed;
            return;
        }
        syncingPets = true;
        try
        {
            IncludePetsCheck.Visibility = Visibility.Visible;
            IncludePetsCheck.Content = Strings.T(
                "Include pets (and count them with “Only with others”)",
                "Додавати улюбленців (і враховувати їх для «Тільки разом з іншими»)");
            IncludePetsCheck.IsChecked = selection.IncludePets;
        }
        finally
        {
            syncingPets = false;
        }
    }

    private void PetsToggled(object sender, RoutedEventArgs e)
    {
        if (syncingPets || selection == null) return;
        selection.SetIncludePets(IncludePetsCheck.IsChecked == true);
        rulesChanged = true;
        if (!selection.Library.IsTakeout) selection.ReapplyWithOthersToChoices();
        SaveChoices();
    }

    private void SyncStartDateControls()
    {
        syncingStartDate = true;
        try
        {
            var start = selection?.StartDate;
            UseStartDate.IsChecked = start != null;
            StartDatePicker.IsEnabled = start != null;
            StartDatePicker.SelectedDate = start is { } d ? d.ToDateTime(TimeOnly.MinValue) : null;
        }
        finally { syncingStartDate = false; }
    }

    private void StartDateToggled(object sender, RoutedEventArgs e) => UpdateStartDate();
    private void StartDatePicked(object? sender, SelectionChangedEventArgs e) => UpdateStartDate();

    private void UpdateStartDate()
    {
        if (syncingStartDate || selection == null) return;
        bool on = UseStartDate.IsChecked == true;
        StartDatePicker.IsEnabled = on;
        DateOnly? chosen = on && StartDatePicker.SelectedDate is DateTime dt ? DateOnly.FromDateTime(dt) : null;
        RecordUserDateChoice(chosen);
    }

    private void SyncUnlabelledControls()
    {
        SyncMinimumControls();
        syncingUnlabelled = true;
        try
        {
            if (selection == null || !selection.Album.Info.UnlabelledImport)
            {
                UnlabelledPanel.Visibility = Visibility.Collapsed;
                IncludeUnlabelledCheck.IsChecked = false;
                UnlabelledFaceWarning.Visibility = Visibility.Collapsed;
                return;
            }
            UnlabelledPanel.Visibility = Visibility.Visible;
            IncludeUnlabelledCheck.IsChecked = selection.IncludeUnlabelled;
            UpdateUnlabelledFaceWarning();
        }
        finally { syncingUnlabelled = false; }
    }

    private void UpdateUnlabelledFaceWarning()
    {
        if (selection != null && selection.Album.Info.UnlabelledImport && selection.IncludeUnlabelled && !selection.Album.Info.FaceReader)
        {
            UnlabelledFaceWarning.Text = Strings.T(
                "Automatic face checks are unavailable on this album. Photos without names will wait for review in Sort imports.",
                "Автоматична перевірка облич у цьому альбомі недоступна. Фото без імен чекатимуть на розгляд у розділі сортування.");
            UnlabelledFaceWarning.Visibility = Visibility.Visible;
        }
        else
        {
            UnlabelledFaceWarning.Text = "";
            UnlabelledFaceWarning.Visibility = Visibility.Collapsed;
        }
    }

    private void UnlabelledToggled(object sender, RoutedEventArgs e)
    {
        if (syncingUnlabelled || selection == null || !selection.Album.Info.UnlabelledImport) return;
        selection.SetIncludeUnlabelled(IncludeUnlabelledCheck.IsChecked == true);
        UpdateUnlabelledFaceWarning();
        UpdateMinimumNotes();
        rulesChanged = true;
        SaveChoices();
    }

    private void SyncCreateMemberControls()
    {
        CreateMemberPasswordBox.Clear();
        if (selection == null || !selection.Album.Info.SupportsCreateMembers || selection.Album.Address.Scheme != "https")
        {
            CreateMemberPanel.Visibility = Visibility.Collapsed;
            return;
        }
        CreateMemberPanel.Visibility = Visibility.Visible;
        CreateMemberExpander.IsExpanded = selection.Album.Info.Members.Length == 0;
    }

    private async void CreateMemberClick(object sender, RoutedEventArgs e)
    {
        if (active != null || step != 2 || selection == null) return;
        string rawName = NewMemberNameBox.Text;
        string password = CreateMemberPasswordBox.Password;
        if (string.IsNullOrWhiteSpace(rawName))
        {
            Feedback.Text = Strings.TranslateProblem("Enter at least one family member or pet to add.");
            return;
        }
        if (string.IsNullOrEmpty(password))
        {
            Feedback.Text = Strings.T(
                "Enter the administrator password to add a member.",
                "Введіть пароль адміністратора, щоб додати учасника.");
            return;
        }
        string group = (NewMemberGroupPicker.SelectedItem as ComboBoxItem)?.Tag as string ?? "family";
        string kind = group == "pets" ? "pet" : "person";

        using var operation = new CancellationTokenSource();
        active = operation;
        Pages.IsEnabled = false;
        Restart.IsEnabled = Back.IsEnabled = Next.IsEnabled = false;
        Stop.Visibility = Spinner.Visibility = Visibility.Visible;
        var stop = operation.Token;
        try
        {
            string libScope = selection.Library.LibraryId(ProfileKey());
            var proposal = NewMemberProposal.Create(rawName, kind, group, libScope, rawName.Trim().ToLowerInvariant());
            var progress = new Progress<string>(text => { if (active == operation) Feedback.Text = Strings.TranslateProgress(text); });
            CreateMemberPasswordBox.Clear();
            var (refreshed, created) = await client.CreateMembersWithSignIn(
                selection.Album, [proposal], CreateMemberAdminNameBox.Text, password, progress, stop);
            var existingSaved = store.Load(refreshed.Address, refreshed.Info.AlbumId, refreshed.Info.Generation);
            selection = selection.WithUpdatedAlbum(refreshed, existingSaved);
            foreach (var added in created)
            {
                foreach (var rule in selection.Rules.Values)
                {
                    if (!rule.KeepOut && rule.Include == null && added.Matches(rule.Label))
                    {
                        rule.Include = added;
                        rulesChanged = true;
                    }
                }
            }
            NewMemberNameBox.Clear();
            SyncSenderControls();
            SyncPetsControl();
            BuildTags();
            SaveChoices();
            ShowStep(2);
            Feedback.Text = Strings.T(
                $"Added {created[0].Name} to {refreshed.Info.Album}.",
                $"Додано «{created[0].Name}» до альбому «{refreshed.Info.Album}».");
        }
        catch (Exception ex)
        {
            CreateMemberPasswordBox.Clear();
            Feedback.Text = ex switch
            {
                ImportProblem problem => Strings.TranslateProblem(problem.Message),
                OperationCanceledException when stop.IsCancellationRequested => TextForPreview("Stopped.", "Зупинено."),
                HttpRequestException or OperationCanceledException =>
                    Strings.T(
                        "Could not reach the album. Check its address, trusted certificate and network connection, then try again.",
                        "Не вдалося зв’язатися з альбомом. Перевірте адресу, довірений сертифікат і з’єднання з мережею, а потім спробуйте ще раз."),
                _ => Strings.T(
                    "Could not add the member. Check your administrator sign-in and try again.",
                    "Не вдалося додати учасника. Перевірте дані адміністратора й спробуйте ще раз.")
            };
        }
        finally
        {
            active = null;
            Pages.IsEnabled = Restart.IsEnabled = Back.IsEnabled = true;
            Next.IsEnabled = selection?.ConflictingRuleMembers().Length == 0;
            Stop.Visibility = Spinner.Visibility = Visibility.Collapsed;
        }
    }

    private void Reset()
    {
        ClearExactSession();
        finished = false;
        handedOffDuringSend = false;
        activeAlbumAddress = null;
        selection = null;
        ForgetVideos();
        ResetLastImportState();
        library?.ReleaseArchives();
        library = null;
        marked.Clear();
        dateLabels.Clear();
        visible = [];
        foreach (Panel panel in new Panel[] { Samples, Cards, Labels, MemberRulesList, Tags, PeopleNav, PhotoNav, ProcessingStagesPanel }) panel.Children.Clear();
        MissingPartsPanel.Visibility = MemberRulesPanel.Visibility = RuleConflictNote.Visibility = TagsAloneWarning.Visibility = AloneBanner.Visibility = ArchivedPanel.Visibility = UnlabelledPanel.Visibility = CreateMemberPanel.Visibility = BackgroundHandoffPanel.Visibility = IncludePetsCheck.Visibility = Visibility.Collapsed;
        NewMemberNameBox.Clear();
        CreateMemberPasswordBox.Clear();
        LabelSearch.Clear();
        Search.Clear();
        syncingScans = true;
        try
        {
            ScansPanel.Visibility = Visibility.Collapsed;
            ScansCheck.IsChecked = false;
            ScansUnknownCheck.IsChecked = true;
            ScansYearInput.Clear();
            ScansOptions.Visibility = Visibility.Collapsed;
            ScansYearInput.IsEnabled = false;
            StartDatePanel.Visibility = Visibility.Visible;
        }
        finally { syncingScans = false; }
        Report.Text = Details.Text = DestinationName.Text = "";
        ShowStep(0);
    }

    private void BackClick(object sender, RoutedEventArgs e)
    {
        if (selection == null) { Reset(); return; }
        if (step == 2 && selection.Count > 0 && MessageBox.Show(this,
            Strings.T("Reconnecting resets this selection. Continue?", "Повторне під’єднання скине цей вибір. Продовжити?"),
            "Our Days", MessageBoxButton.YesNo) != MessageBoxResult.Yes) return;
        if (step == 1) Reset();
        else ShowStep(step == 4 && VideosOnly ? 2 : step - 1);
    }
    private void RestartClick(object sender, RoutedEventArgs e) => Reset();
    private void StopClick(object sender, RoutedEventArgs e) => active?.Cancel();
    private void CopyCounts(object sender, RoutedEventArgs e)
    {
        try { Clipboard.SetText(Report.Text); Feedback.Text = Strings.T("Counts copied. No names or file paths included.", "Підсумки скопійовано. Імена й шляхи до файлів не включено."); }
        catch (System.Runtime.InteropServices.COMException) { Feedback.Text = Strings.T("Clipboard busy. Try again.", "Буфер обміну зайнятий. Спробуйте ще раз."); }
    }
    private void OpenClick(object sender, RoutedEventArgs e)
    {
        var target = selection?.Album.Address ?? activeAlbumAddress;
        if (target == null) return;
        try { Process.Start(new ProcessStartInfo(target.AbsoluteUri) { UseShellExecute = true }); }
        catch (System.ComponentModel.Win32Exception) { Feedback.Text = Strings.T("Open the address above in your browser.", "Відкрийте адресу вище у вашому браузері."); }
    }

    protected override void OnClosed(EventArgs e)
    {
        active?.Cancel();
        ClearExactSession();
        library?.ReleaseArchives();
        base.OnClosed(e);
    }
}
