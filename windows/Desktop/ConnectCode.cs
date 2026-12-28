using System.IO;
using System.Net.Http;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using OurDays.Import;

namespace OurDays.Desktop;

// Connecting this PC with a 12-digit album code, continuing from an older computer's library,
// and the "Nothing was sent" refusal screen (matching the Mac app's words in English and Ukrainian).
public partial class MainWindow
{
    private IAlbumKeys keys = new MemoryAlbumKeys();
    private SendsForPerson? connectedPerson;
    private AlbumLibrary? offeredLibrary;
    private bool codeOffered;
    private bool codeFieldOpen;
    private bool refusedMidSend;
    private ConnectProblemKind? refusedProblem;
    private string? refusedAddress;

    internal Func<CertTrust, AlbumWire>? ConnectTestWire { get; set; }
    internal Func<ConnectProblemKind, bool>? ConfirmNamelessOverride { get; set; }
    internal string? ComputerNameOverride { get; set; }
    internal IAlbumKeys AlbumKeysStore { get => keys; set => keys = value; }
    internal SendsForPerson? ConnectedPerson => connectedPerson;
    internal AlbumLibrary? OfferedLibrary => offeredLibrary;
    internal ConnectProblemKind? RefusedProblem => refusedProblem;
    internal bool CodeOffered => codeOffered;

    private void InitConnectKeys()
    {
        if (demo != null)
        {
            keys = new MemoryAlbumKeys();
            return;
        }
        string? keysDir = stateDirectory != null ? Path.Combine(stateDirectory, "keys") : null;
        keys = OperatingSystem.IsWindows() ? new DpapiAlbumKeys(keysDir, ProtectUserOnly) : new MemoryAlbumKeys();
    }

    private void SetActiveClient(AlbumClient next)
    {
        if (ReferenceEquals(client, next)) return;
        if (!ReferenceEquals(client, plainClient)) client.Dispose();
        client = next;
    }

    private void DisposeConnectClient()
    {
        if (!ReferenceEquals(client, plainClient))
        {
            client.Dispose();
            client = plainClient;
        }
    }

    private void ResetConnectState()
    {
        DisposeConnectClient();
        connectedPerson = null;
        offeredLibrary = null;
        codeOffered = false;
        codeFieldOpen = false;
        refusedProblem = null;
        refusedAddress = null;
        refusedMidSend = false;
        CodeInput.Clear();
        CodeErrorText.Text = "";
        CodeErrorText.Visibility = Visibility.Collapsed;
        NotSentCodeInput.Clear();
        NotSentCodeError.Text = "";
        NotSentCodeError.Visibility = Visibility.Collapsed;
        ConnectionBanner.Visibility = Visibility.Collapsed;
        SameLibraryCard.Visibility = Visibility.Collapsed;
        NotSentPage.Visibility = Visibility.Collapsed;
        Next.Visibility = Visibility.Visible;
    }

    private string CurrentComputerName =>
        ConnectCode.CleanName(ComputerNameOverride ?? Environment.MachineName);

    private string ComputerNameNote()
    {
        string name = CurrentComputerName;
        return string.IsNullOrEmpty(name)
            ? Strings.T(
                "The album also gets the name of this PC. Only administrators see it.",
                "Альбом також отримає назву цього ПК. Її бачать лише адміністратори.")
            : Strings.T(
                $"The album also gets the name of this PC, “{name}”. Only administrators see it.",
                $"Альбом також отримає назву цього ПК: «{name}». Її бачать лише адміністратори.");
    }

    private static string SameLibraryKnownText(AlbumLibrary old)
    {
        string day = LocalDay.Parse(old.Latest) is { } d ? FormatLongDay(d) : (old.Latest ?? "");
        return old.Source switch
        {
            "apple-photos" => Strings.T(
                $"Your Apple Photos are in the album up to {day}.",
                $"Ваші Фото Apple є в альбомі до {day} включно."),
            "windows-folder" or "photo-folder" => Strings.T(
                $"A photo folder of yours is in the album up to {day}.",
                $"Ваша папка з фото є в альбомі до {day} включно."),
            _ => Strings.T(
                $"Your Google Photos are in the album up to {day}.",
                $"Ваші Google Фото є в альбомі до {day} включно.")
        };
    }

    private static string SameLibraryOverlapNote(AlbumLibrary old)
    {
        string day = old.GoesOnFrom is { } d ? FormatLongDay(d) : "";
        return Strings.T(
            $"After “Yes”, the import begins on {day}, so that late photos are not missed. Photos that the album has are not sent twice.",
            $"Після «Так» імпорт почнеться з {day}, щоб не пропустити пізніші фото. Фото, які вже є в альбомі, не надсилатимуться двічі.");
    }

    private async Task<(AlbumClient OpenedClient, Destination Target, AlbumLibrary[] RemoteLibraries)> OpenOrConnectAlbumAsync(
        string addressText, string? typedCode, CancellationToken stop)
    {
        if (demo != null)
            return (plainClient, Demo.Album, []);

        var url = AlbumClient.Origin(addressText);
        var first = await plainClient.FetchInfo(url, stop);
        codeOffered = first.People == 1;

        AlbumClient opened;
        Destination target;
        if (typedCode != null)
        {
            var (safe, realInfo) = await plainClient.ConnectWithCode(addressText, typedCode, CurrentComputerName, keys, stop, ConnectTestWire);
            try
            {
                var limits = await safe.FetchLimits(url, stop);
                opened = safe;
                target = new Destination(url, realInfo, limits);
            }
            catch
            {
                safe.Dispose();
                throw;
            }
        }
        else
        {
            (opened, target) = await plainClient.OpenConnected(addressText, keys, stop, ConnectTestWire);
        }

        // First call with the key: a computer that was disconnected hears it here rather than mid-import.
        AlbumLibrary[] remote = [];
        try
        {
            remote = await opened.FetchLibraries(target.Address, stop);
        }
        catch (ConnectProblem)
        {
            if (!ReferenceEquals(opened, plainClient)) opened.Dispose();
            throw;
        }
        catch (OperationCanceledException) when (stop.IsCancellationRequested)
        {
            if (!ReferenceEquals(opened, plainClient)) opened.Dispose();
            throw;
        }
        catch
        {
            // Without history the import simply starts earlier.
        }
        return (opened, target, remote);
    }

    private async Task ConnectAndEnterPeopleAsync(CancellationToken stop, string? typedCode = null)
    {
        if (!CanContinueFromAlbumStep())
        {
            Feedback.Text = Strings.T(
                "Part of this export is missing or cannot be read. Restore it, then choose the export again.",
                "Частина цього експорту відсутня або не читається. Відновіть її, а потім виберіть експорт знову.");
            return;
        }
        Feedback.Text = Strings.T("Reading album settings…", "Зчитуємо налаштування альбому…");
        var (opened, target, remote) = await OpenOrConnectAlbumAsync(Address.Text, typedCode, stop);
        SetActiveClient(opened);
        ApplyConnectedDestination(target, remote, allowAlbumOverlap: true, targetStep: 2);
    }

    private void ApplyConnectedDestination(Destination target, AlbumLibrary[] remote, bool allowAlbumOverlap, int targetStep)
    {
        ForgetVideos();
        selection = new Selection(library!, target);
        activeAlbumAddress = target.Address;
        refusedProblem = null;
        refusedAddress = null;
        refusedMidSend = false;

        var prior = demo == null ? store.Load(target.Address, target.Info.AlbumId, target.Info.Generation) : null;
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

        string? member = client.ConnectedMember;
        connectedPerson = string.IsNullOrWhiteSpace(member)
            ? null
            : new SendsForPerson(member, target.Info.Members.FirstOrDefault(m => string.Equals(m.Id, member, StringComparison.Ordinal))?.Name ?? member);

        if (connectedPerson != null)
        {
            codeFieldOpen = false;
            CodeInput.Clear();
            CodeErrorText.Text = "";
            CodeErrorText.Visibility = Visibility.Collapsed;
            NotSentCodeInput.Clear();
            NotSentCodeError.Text = "";
            NotSentCodeError.Visibility = Visibility.Collapsed;
        }

        if (connectedPerson != null && demo == null)
        {
            var stateForOffer = (prior ?? selection.ExportState()).WithSendsFor(member, target.Info);
            string srcKey = LastImport.SourceKey(library!.Source, library.Root);
            string libId = library.LibraryId(ProfileKey());
            offeredLibrary = stateForOffer.Offers(remote, library.Source, libId, srcKey).FirstOrDefault();
        }
        else
        {
            offeredLibrary = null;
        }

        ProposeStartDate(prior, allowAlbumOverlap: allowAlbumOverlap);
        SyncArchivedControls();
        SyncUnlabelledControls();
        SyncCreateMemberControls();
        SyncSenderControls();
        SyncScansControls();
        SaveChoices();
        if (connectedPerson != null && demo == null && target.Info.AlbumId != null)
            _ = DeliverQueuedReportsInBackground(target.Address, target.Info.AlbumId);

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
        ShowStep(targetStep);
    }

    private async Task OpenSavedForResumeAsync(SavedAlbumState saved, CancellationToken stop)
    {
        if (saved.ProcessingOnAlbum)
        {
            var (opened, dest) = await plainClient.OpenSaved(saved, keys, stop, ConnectTestWire);
            SetActiveClient(opened);
            string? m = opened.ConnectedMember;
            connectedPerson = string.IsNullOrWhiteSpace(m)
                ? saved.SendsFor
                : new SendsForPerson(m, dest.Info.Members.FirstOrDefault(x => string.Equals(x.Id, m, StringComparison.Ordinal))?.Name ?? m);
            codeOffered = dest.Info.People == 1;
            activeAlbumAddress = dest.Address;
            activeAlbumName = dest.Info.Album;
            return;
        }

        var (openedClient, target, remote) = await OpenOrConnectAlbumAsync(saved.Address, null, stop);
        SetActiveClient(openedClient);
        var matched = store.Load(target.Address, target.Info.AlbumId, target.Info.Generation);
        ApplyConnectedDestination(target, remote, allowAlbumOverlap: false,
            targetStep: matched?.HasUnfinishedWork == true ? 4 : 2);
    }

    private async Task DeliverQueuedReportsInBackground(Uri address, string? albumId)
    {
        if (demo != null || string.IsNullOrWhiteSpace(albumId) || client.ConnectedMember == null) return;
        try { await client.TryDeliverReports(address, store.ReportsFor(address, albumId)); }
        catch { }
    }

    private void RefreshConnectionPanels()
    {
        if (demo != null || selection == null)
        {
            ConnectionBanner.Visibility = Visibility.Collapsed;
            SameLibraryCard.Visibility = Visibility.Collapsed;
            return;
        }
        var currentState = LoadCurrentState();
        bool unfinishedNameless = currentState?.HasUnfinishedWork == true && connectedPerson == null;
        bool showCode = codeOffered && connectedPerson == null && !unfinishedNameless;
        bool showBanner = connectedPerson != null || showCode;
        ConnectionBanner.Visibility = showBanner ? Visibility.Visible : Visibility.Collapsed;
        if (!showBanner)
        {
            SameLibraryCard.Visibility = Visibility.Collapsed;
            return;
        }

        if (connectedPerson != null)
        {
            ConnectedPersonText.Text = Strings.T($"Sending for {connectedPerson.Name}", $"Від імені: {connectedPerson.Name}");
            ConnectedPersonText.Visibility = Visibility.Visible;
            CodeLinkPanel.Visibility = CodeEntryPanel.Visibility = Visibility.Collapsed;
        }
        else
        {
            ConnectedPersonText.Visibility = Visibility.Collapsed;
            OpenCodeLink.Content = Strings.T("I have a code from the album", "Я маю код від альбому");
            CodeInputLabel.Text = Strings.T("Code from the album (12 digits)", "Код від альбому (12 цифр)");
            UseCodeButton.Content = Strings.T("Use code", "Застосувати код");
            CancelCodeButton.Content = Strings.T("Cancel", "Скасувати");
            CodeNameNote.Text = ComputerNameNote();
            UseCodeButton.IsEnabled = !string.IsNullOrWhiteSpace(CodeInput.Text);
            CodeLinkPanel.Visibility = codeFieldOpen ? Visibility.Collapsed : Visibility.Visible;
            CodeEntryPanel.Visibility = codeFieldOpen ? Visibility.Visible : Visibility.Collapsed;
        }

        if (connectedPerson != null && offeredLibrary is { } old && currentState?.HasUnfinishedWork != true)
        {
            SameLibraryHeading.Text = Strings.T("Is this the same photo library?", "Це та сама медіатека?");
            SameLibraryBody.Text = SameLibraryKnownText(old);
            SameLibraryYesButton.Content = Strings.T("Yes, go on from there", "Так, продовжити звідти");
            SameLibraryNoButton.Content = Strings.T("No, another library", "Ні, це інша медіатека");
            SameLibraryNote.Text = SameLibraryOverlapNote(old);
            SameLibraryCard.Visibility = Visibility.Visible;
        }
        else
        {
            SameLibraryCard.Visibility = Visibility.Collapsed;
        }
    }

    private ConnectProblemKind? RefusalFromError(Exception ex)
    {
        if (ex is ConnectProblem problem) return problem.Kind;
        if (ex is HttpRequestException && connectedPerson != null) return ConnectProblemKind.Silent;
        return null;
    }

    internal void ShowNotSent(ConnectProblemKind problem, bool midSend = false)
    {
        refusedProblem = problem;
        refusedMidSend = midSend;
        refusedAddress = selection?.Album.Address.AbsoluteUri ?? activeAlbumAddress?.AbsoluteUri ?? Address.Text.Trim();
        for (int i = 0; i < 5 && i < Pages.Children.Count; i++)
            Pages.Children[i].Visibility = Visibility.Collapsed;
        NotSentPage.Visibility = Visibility.Visible;
        Next.Visibility = Visibility.Collapsed;
        Back.Visibility = Visibility.Collapsed;
        Restart.Visibility = Visibility.Visible;
        Feedback.Text = "";

        Heading.Text = midSend
            ? Strings.T("The import stopped", "Імпорт зупинено")
            : Strings.T("Nothing was sent", "Нічого не надіслано");
        Hint.Text = "";
        NotSentBody.Text = ConnectProblem.MessageFor(problem, IsUkrainian);

        bool needsCode = problem is ConnectProblemKind.Ended or ConnectProblemKind.OtherAlbum or ConnectProblemKind.KeyStore;
        bool showCode = needsCode || codeFieldOpen;
        NotSentCodePanel.Visibility = showCode ? Visibility.Visible : Visibility.Collapsed;
        NotSentCodeInputLabel.Text = Strings.T("Code from the album (12 digits)", "Код від альбому (12 цифр)");
        NotSentUseCodeButton.Content = Strings.T("Use code", "Застосувати код");
        NotSentCodeCancelButton.Content = Strings.T("Cancel", "Скасувати");
        NotSentCodeCancelButton.Visibility = needsCode ? Visibility.Collapsed : Visibility.Visible;
        NotSentCodeNameNote.Text = ComputerNameNote();
        NotSentUseCodeButton.IsEnabled = !string.IsNullOrWhiteSpace(NotSentCodeInput.Text);

        // Safe button FIRST; "Send without a name…" is NEVER the default button.
        NotSentTryAgainButton.Content = Strings.T("Try again", "Спробувати ще раз");
        NotSentTryAgainButton.Visibility = problem == ConnectProblemKind.Ended ? Visibility.Collapsed : Visibility.Visible;
        NotSentTryAgainButton.Style = (Style)FindResource(showCode ? (object)typeof(Button) : "Primary");
        NotSentTryAgainButton.IsDefault = !showCode && problem != ConnectProblemKind.Ended;
        NotSentUseCodeButton.IsDefault = showCode;
        NotSentNewCodeLink.Content = Strings.T("I have a new code", "Я маю новий код");
        NotSentNewCodeLink.Visibility = !showCode ? Visibility.Visible : Visibility.Collapsed;
        NotSentNamelessLink.Content = Strings.T("Send without a name…", "Надсилати без імені…");
        NotSentNamelessLink.IsDefault = false;

        NotSentAddressRow.Visibility = problem == ConnectProblemKind.Silent && !midSend ? Visibility.Visible : Visibility.Collapsed;
        NotSentAddressPrompt.Text = Strings.T("Does the album have a new address?", "Альбом має нову адресу?");
        NotSentChangeAddressLink.Content = Strings.T("Change address", "Змінити адресу");
        Scroll.ScrollToTop();
    }

    private void OpenCodeFieldClick(object sender, RoutedEventArgs e)
    {
        codeFieldOpen = true;
        CodeErrorText.Text = "";
        CodeErrorText.Visibility = Visibility.Collapsed;
        RefreshConnectionPanels();
        CodeInput.Focus();
    }

    private void CancelCodeFieldClick(object sender, RoutedEventArgs e)
    {
        codeFieldOpen = false;
        CodeInput.Clear();
        CodeErrorText.Text = "";
        CodeErrorText.Visibility = Visibility.Collapsed;
        RefreshConnectionPanels();
    }

    private void CodeInputChanged(object sender, TextChangedEventArgs e) =>
        UseCodeButton.IsEnabled = !string.IsNullOrWhiteSpace(CodeInput.Text);

    private void CodeInputKeyDown(object sender, KeyEventArgs e)
    {
        if (e.Key == Key.Enter && UseCodeButton.IsEnabled && active == null) UseCodeClick(sender, e);
    }

    private async void UseCodeClick(object sender, RoutedEventArgs e) =>
        await SubmitCodeAsync(CodeInput.Text, fromNotSent: false);

    private void NotSentOpenCodeClick(object sender, RoutedEventArgs e)
    {
        if (refusedProblem is not { } problem) return;
        codeFieldOpen = true;
        NotSentCodeError.Text = "";
        NotSentCodeError.Visibility = Visibility.Collapsed;
        ShowNotSent(problem, refusedMidSend);
        NotSentCodeInput.Focus();
    }

    private void NotSentCancelCodeClick(object sender, RoutedEventArgs e)
    {
        if (refusedProblem is not { } problem) return;
        codeFieldOpen = false;
        NotSentCodeInput.Clear();
        NotSentCodeError.Text = "";
        NotSentCodeError.Visibility = Visibility.Collapsed;
        ShowNotSent(problem, refusedMidSend);
    }

    private void NotSentCodeInputChanged(object sender, TextChangedEventArgs e) =>
        NotSentUseCodeButton.IsEnabled = !string.IsNullOrWhiteSpace(NotSentCodeInput.Text);

    private void NotSentCodeInputKeyDown(object sender, KeyEventArgs e)
    {
        if (e.Key == Key.Enter && NotSentUseCodeButton.IsEnabled && active == null) NotSentUseCodeClick(sender, e);
    }

    private async void NotSentUseCodeClick(object sender, RoutedEventArgs e) =>
        await SubmitCodeAsync(NotSentCodeInput.Text, fromNotSent: true);

    private async Task SubmitCodeAsync(string rawCode, bool fromNotSent)
    {
        if (active != null || demo != null) return;
        string addressText = !string.IsNullOrWhiteSpace(refusedAddress) ? refusedAddress!
            : selection?.Album.Address.AbsoluteUri ?? Address.Text;
        if (string.IsNullOrWhiteSpace(addressText)) return;

        var errorTarget = fromNotSent ? NotSentCodeError : CodeErrorText;
        errorTarget.Text = "";
        errorTarget.Visibility = Visibility.Collapsed;

        using var operation = new CancellationTokenSource();
        active = operation;
        Pages.IsEnabled = false;
        Restart.IsEnabled = Back.IsEnabled = Next.IsEnabled = false;
        Stop.Visibility = Spinner.Visibility = Visibility.Visible;
        var stop = operation.Token;
        try
        {
            Feedback.Text = Strings.T("Checking the code…", "Перевіряємо код…");
            var (opened, target, remote) = await OpenOrConnectAlbumAsync(addressText, rawCode, stop);
            SetActiveClient(opened);
            if (library != null)
            {
                var matched = store.Load(target.Address, target.Info.AlbumId, target.Info.Generation);
                ApplyConnectedDestination(target, remote, allowAlbumOverlap: !fromNotSent,
                    targetStep: matched?.HasUnfinishedWork == true ? 4 : 2);
            }
            else
            {
                string? m = opened.ConnectedMember;
                connectedPerson = string.IsNullOrWhiteSpace(m)
                    ? null
                    : new SendsForPerson(m, target.Info.Members.FirstOrDefault(x => string.Equals(x.Id, m, StringComparison.Ordinal))?.Name ?? m);
                refusedProblem = null;
                ShowStep(0);
            }
            Feedback.Text = "";
        }
        catch (Exception ex)
        {
            errorTarget.Text = ex switch
            {
                ConnectProblem cp => ConnectProblem.MessageFor(cp.Kind, IsUkrainian),
                ImportProblem ip => Strings.TranslateProblem(ip.Message),
                OperationCanceledException when stop.IsCancellationRequested => Strings.T("Stopped.", "Зупинено."),
                _ => Strings.T(
                    "Could not reach the album. Check its address and network connection, then try again.",
                    "Не вдалося зв’язатися з альбомом. Перевірте адресу й з’єднання з мережею та спробуйте ще раз.")
            };
            errorTarget.Visibility = Visibility.Visible;
            Feedback.Text = "";
        }
        finally
        {
            active = null;
            Pages.IsEnabled = Restart.IsEnabled = Back.IsEnabled = true;
            Next.IsEnabled = step != 1 || CanContinueFromAlbumStep();
            Stop.Visibility = Spinner.Visibility = Visibility.Collapsed;
        }
    }

    private void AnswerSameLibraryYesClick(object sender, RoutedEventArgs e) => AnswerSameLibrary(goOn: true);
    private void AnswerSameLibraryNoClick(object sender, RoutedEventArgs e) => AnswerSameLibrary(goOn: false);

    private void AnswerSameLibrary(bool goOn)
    {
        if (demo != null || selection == null || library == null || offeredLibrary is not { } old) return;
        var current = LoadCurrentState() ?? selection.ExportState();
        if (current.HasUnfinishedWork) return;
        string srcKey = LastImport.SourceKey(library.Source, library.Root);
        string libId = library.LibraryId(ProfileKey());
        var updated = goOn
            ? current.GoOnFrom(old, library.Source, libId, srcKey)
            : current.StartNew(srcKey);
        try
        {
            store.Save(updated);
        }
        catch (Exception ex) when (ex is ImportProblem or IOException or UnauthorizedAccessException)
        {
            Feedback.Text = Strings.T(
                "Could not save your settings. Check local folder permissions and try again.",
                "Не вдалося зберегти налаштування. Перевірте права доступу до локальної папки й спробуйте ще раз.");
            return;
        }
        offeredLibrary = null;
        RefreshConnectionPanels();
        if (goOn)
        {
            datesChosenByUser = false;
            ProposeStartDate(updated, allowAlbumOverlap: false);
            SaveChoices();
        }
    }

    private async void NotSentTryAgainClick(object sender, RoutedEventArgs e)
    {
        if (active != null || demo != null) return;
        string addressText = !string.IsNullOrWhiteSpace(refusedAddress) ? refusedAddress! : Address.Text;
        if (string.IsNullOrWhiteSpace(addressText)) return;

        using var operation = new CancellationTokenSource();
        active = operation;
        Pages.IsEnabled = false;
        Restart.IsEnabled = Back.IsEnabled = Next.IsEnabled = false;
        Stop.Visibility = Spinner.Visibility = Visibility.Visible;
        var stop = operation.Token;
        try
        {
            Feedback.Text = Strings.T("Connecting to the album…", "Під’єднуємося до альбому…");
            var (opened, target, remote) = await OpenOrConnectAlbumAsync(addressText, null, stop);
            SetActiveClient(opened);
            if (library != null)
            {
                var matched = store.Load(target.Address, target.Info.AlbumId, target.Info.Generation);
                ApplyConnectedDestination(target, remote, allowAlbumOverlap: false,
                    targetStep: matched?.HasUnfinishedWork == true ? 4 : 2);
            }
            else
                ShowStep(0);
            Feedback.Text = "";
        }
        catch (Exception ex)
        {
            if (RefusalFromError(ex) is { } kind) ShowNotSent(kind, refusedMidSend);
            else Feedback.Text = ex is ImportProblem ip ? Strings.TranslateProblem(ip.Message) : ex.Message;
        }
        finally
        {
            active = null;
            Pages.IsEnabled = Restart.IsEnabled = Back.IsEnabled = true;
            Next.IsEnabled = step != 1 || CanContinueFromAlbumStep();
            Stop.Visibility = Spinner.Visibility = Visibility.Collapsed;
        }
    }

    private async void NotSentSendWithoutNameClick(object sender, RoutedEventArgs e)
    {
        if (active != null || demo != null || refusedProblem is not { } problem) return;
        string addressText = !string.IsNullOrWhiteSpace(refusedAddress) ? refusedAddress! : Address.Text;
        if (string.IsNullOrWhiteSpace(addressText)) return;

        bool needsConfirm = !addressText.StartsWith("https://", StringComparison.OrdinalIgnoreCase);
        if (needsConfirm)
        {
            bool confirmed = ConfirmNamelessOverride != null
                ? ConfirmNamelessOverride(problem)
                : ShowConfirmNamelessDialog(problem);
            if (!confirmed) return;
        }

        using var operation = new CancellationTokenSource();
        active = operation;
        Pages.IsEnabled = false;
        Restart.IsEnabled = Back.IsEnabled = Next.IsEnabled = false;
        Stop.Visibility = Spinner.Visibility = Visibility.Visible;
        var stop = operation.Token;
        try
        {
            var url = AlbumClient.Origin(addressText);
            var info = await plainClient.FetchInfo(url, stop);
            AlbumClient.SendWithoutName(url, info, keys);
            DisposeConnectClient();
            connectedPerson = null;
            offeredLibrary = null;
            var (opened, target, remote) = await OpenOrConnectAlbumAsync(addressText, null, stop);
            SetActiveClient(opened);
            if (library != null)
                ApplyConnectedDestination(target, remote, allowAlbumOverlap: true, targetStep: 2);
            else
                ShowStep(0);
            Feedback.Text = "";
        }
        catch (Exception ex)
        {
            if (RefusalFromError(ex) is { } kind) ShowNotSent(kind, refusedMidSend);
            else Feedback.Text = ex is ImportProblem ip ? Strings.TranslateProblem(ip.Message)
                : Strings.T(
                    "Could not reach the album. Check its address and network connection, then try again.",
                    "Не вдалося зв’язатися з альбомом. Перевірте адресу й з’єднання з мережею та спробуйте ще раз.");
        }
        finally
        {
            active = null;
            Pages.IsEnabled = Restart.IsEnabled = Back.IsEnabled = true;
            Next.IsEnabled = step != 1 || CanContinueFromAlbumStep();
            Stop.Visibility = Spinner.Visibility = Visibility.Collapsed;
        }
    }

    private void NotSentChangeAddressClick(object sender, RoutedEventArgs e)
    {
        refusedProblem = null;
        codeFieldOpen = false;
        if (library != null) ShowStep(1);
        else ShowStep(0);
    }

    internal Window CreateConfirmNamelessDialog(ConnectProblemKind problem, out Button goBackButton, out Button confirmButton)
    {
        string other = problem == ConnectProblemKind.OtherAlbum
            ? Strings.T(
                "Another album answers at this address. Go on only if you know why, for example after a new installation. ",
                "За цією адресою відповідає інший альбом. Продовжуйте, лише якщо знаєте чому, наприклад після нового встановлення. ")
            : "";
        string detail = other + Strings.T(
            "Your photos and videos then go through the home network without encryption, and the album does not know that they are yours. You need a new code to connect this computer again.",
            "Тоді ваші фото й відео передаватимуться домашньою мережею без шифрування, а альбом не знатиме, що вони ваші. Щоб знову під’єднати цей комп’ютер, потрібен буде новий код.");

        var dialog = new Window
        {
            Title = "Our Days",
            Width = 520,
            SizeToContent = SizeToContent.Height,
            ResizeMode = ResizeMode.NoResize,
            WindowStartupLocation = WindowStartupLocation.CenterOwner,
            Owner = IsVisible ? this : null,
            FontFamily = FontFamily,
            FontSize = FontSize,
            UseLayoutRounding = true
        };
        dialog.SetResourceReference(BackgroundProperty, "PageBg");
        dialog.SetResourceReference(ForegroundProperty, "Pine");

        var heading = new TextBlock
        {
            Text = Strings.T("Send without a name?", "Надсилати без імені?"),
            FontWeight = FontWeights.Bold,
            FontSize = 20,
            Margin = new Thickness(0, 0, 0, 10)
        };
        var body = new TextBlock
        {
            Text = detail,
            TextWrapping = TextWrapping.Wrap,
            LineHeight = 22,
            Margin = new Thickness(0, 0, 0, 18)
        };

        // Safe option FIRST and DEFAULT; "Send without a name" is never the default.
        var backBtn = new Button
        {
            Content = Strings.T("Go back", "Назад"),
            Style = (Style)FindResource("Primary"),
            IsDefault = true,
            IsCancel = true
        };
        var namelessBtn = new Button
        {
            Content = Strings.T("Send without a name", "Надсилати без імені"),
            Margin = new Thickness(0, 3, 0, 3),
            IsDefault = false
        };
        backBtn.Click += (_, _) => dialog.DialogResult = false;
        namelessBtn.Click += (_, _) => dialog.DialogResult = true;

        var buttons = new WrapPanel { HorizontalAlignment = HorizontalAlignment.Right };
        buttons.Children.Add(backBtn);
        buttons.Children.Add(namelessBtn);

        var root = new StackPanel();
        root.Children.Add(heading);
        root.Children.Add(body);
        root.Children.Add(buttons);
        dialog.Content = new Border
        {
            Padding = new Thickness(24, 20, 24, 20),
            Child = root
        };

        goBackButton = backBtn;
        confirmButton = namelessBtn;
        return dialog;
    }

    private bool ShowConfirmNamelessDialog(ConnectProblemKind problem)
    {
        var dialog = CreateConfirmNamelessDialog(problem, out _, out _);
        return dialog.ShowDialog() == true;
    }

    private void SidebarSizeChanged(object sender, SizeChangedEventArgs e) => UpdateSidebarFooter();

    internal void UpdateSidebarFooter()
    {
        if (Sidebar.ActualHeight <= 0 || Sidebar.ActualWidth <= 0) return;
        double availW = Math.Max(0, Sidebar.ActualWidth);
        SidebarBrand.Measure(new Size(availW, double.PositiveInfinity));
        Steps.Measure(new Size(availW, double.PositiveInfinity));
        double noteW = Math.Max(0, availW - 44);
        SidebarTitle.Measure(new Size(noteW, double.PositiveInfinity));
        SidebarNote.Measure(new Size(noteW, double.PositiveInfinity));
        double footerH = SidebarTitle.DesiredSize.Height + SidebarNote.DesiredSize.Height + 48;
        double needed = SidebarBrand.DesiredSize.Height + Steps.DesiredSize.Height + footerH;
        var want = needed <= Sidebar.ActualHeight ? Visibility.Visible : Visibility.Collapsed;
        if (SidebarFooter.Visibility != want) SidebarFooter.Visibility = want;
    }
}
