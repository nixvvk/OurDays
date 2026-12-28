using System.IO;
using System.Net.Http;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using OurDays.Import;

namespace OurDays.Desktop;

// "What to import": photos, videos or both. The words are those of the Mac app, where the choice is the same.
public partial class MainWindow
{
    private const int PhotosOnly = 0, OnlyVideos = 1;
    private static readonly string[] MediaNames = [MediaChoice.Photos, MediaChoice.Videos, MediaChoice.Both];       // in the order of the list
    private Library? videoLibrary;
    private VideoOffer? videoOffer;
    private VideoChoice? videoChoice;
    private VideoPreview? videoPreview;
    private ImportRun? importRun;
    private bool syncingMedia;
    private string wantedMedia = MediaChoice.Both;      // what the person chose for this album, also when the album takes no videos now
    private bool mediaStarted;

    private bool WantsVideos => MediaPicker.SelectedIndex > PhotosOnly;
    private bool VideosOnly => MediaPicker.SelectedIndex == OnlyVideos;
    // The album takes videos, and can keep to the rules for them.
    private bool VideosReady => WantsVideos && videoLibrary != null && videoOffer?.Limits != null && selection != null && VideoChoice.Allowed(selection);
    private bool photosUnfinished;
    private bool PhotosUnfinished()
    {
        try { return selection is { } s && store.Load(s.Album.Address, s.Album.Info.AlbumId, s.Album.Info.Generation)?.HasUnfinishedWork == true; }
        catch (Exception ex) when (ex is ImportProblem or IOException or UnauthorizedAccessException) { return false; }
    }

    private void ForgetVideos()
    {
        videoLibrary?.ReleaseArchives();
        videoLibrary = null;
        videoOffer = null;
        mediaStarted = false;
        SetMedia(PhotosOnly);
        LongVideosCheck.IsChecked = false;
    }

    private void SetMedia(int choice)
    {
        syncingMedia = true;
        MediaPicker.SelectedIndex = choice;
        syncingMedia = false;
        videoChoice = null;
        videoPreview = null;
        importRun = null;
    }

    // On the People step, after connecting.
    private void ShowMedia()
    {
        bool unfinished = photosUnfinished = PhotosUnfinished();
        if (unfinished && WantsVideos) SetMedia(PhotosOnly);
        MediaPicker.IsEnabled = !unfinished;
        UpdateVideoNotes();
        if (!unfinished && !mediaStarted && library is { VideoFiles: > 0 })
            Dispatcher.BeginInvoke(System.Windows.Threading.DispatcherPriority.Background, StartMedia);
    }

    // Once after connecting: the remembered choice, or both. A folder without videos needs no question and no second search.
    private async void StartMedia()
    {
        if (mediaStarted || step != 2 || active != null || library == null || selection == null) return;
        mediaStarted = true;
        bool nothingElse = library.Photos.Count == 0;       // the choice for photos has nothing to offer
        int start = nothingElse ? OnlyVideos : Array.IndexOf(MediaNames, wantedMedia);
        if (start == PhotosOnly || !await FindVideos()) return;
        // Nobody asked for videos here. When the album takes none or the folder has only Live Photo parts, it stays with photos.
        if (nothingElse || (videoLibrary is { Photos.Count: > 0 } && VideoChoice.Allowed(selection))) SetMedia(start);
        UpdateVideoNotes();
        ProposeStartDate();
    }

    private async void MediaPicked(object sender, SelectionChangedEventArgs e)
    {
        if (syncingMedia || selection == null || step != 2 || active != null) return;
        mediaStarted = true;
        SetMedia(MediaPicker.SelectedIndex);
        wantedMedia = MediaNames[MediaPicker.SelectedIndex];
        SaveChoices();
        if (WantsVideos && (videoLibrary == null || videoOffer?.Limits == null) && !await FindVideos()) SetMedia(PhotosOnly);
        UpdateVideoNotes();
        ProposeStartDate();
    }

    // Asks the album first: one that takes no videos needs no search.
    private Task<bool> FindVideos() => WhileBusy(async stop =>
    {
        Feedback.Text = Strings.T("Reading album settings…", "Зчитуємо налаштування альбому…");
        videoOffer = await client.AskVideos(selection!.Album, stop);
        if (videoOffer.Limits == null || videoLibrary != null) return;
        Feedback.Text = Strings.T("Checking local videos…", "Перевіряємо локальні відео…");
        var (root, takeout, formats) = (library!.Root, library.IsTakeout, videoOffer.Limits.Formats);
        var count = new Progress<int>(n => { if (active != null) Feedback.Text = Strings.T($"Scanning · {n:N0} videos", $"Сканування · {n:N0} відео"); });
        var found = await Task.Run(() => Library.Scan(root, takeout, stop, count, videos: true, formats), stop);
        if (found.IncompleteTakeout)
        {
            found.ReleaseArchives();
            throw new ImportProblem("Part of this Google Takeout export could not be read. Restore it and scan again. Nothing was sent.");
        }
        videoLibrary = found;
        selection = selection.WithVideos(found);
        labelPage = 0;
        ShowStep(2);
    });

    private void UpdateVideoNotes()
    {
        VideoOptions.Visibility = WantsVideos ? Visibility.Visible : Visibility.Collapsed;
        bool ready = VideosReady;
        LongVideosCheck.Visibility = ready ? Visibility.Visible : Visibility.Collapsed;
        LongVideosCheck.Content = Strings.T("Include videos longer than 10 minutes", "Додати відео довші за 10 хвилин");
        MediaUnfinished.Text = Strings.T("Finish the photo import before adding videos.", "Завершіть імпорт фото перед додаванням відео.");
        // Not by MediaPicker.IsEnabled: that is also false while the whole page is busy, as it is right after connecting.
        MediaUnfinished.Visibility = photosUnfinished ? Visibility.Visible : Visibility.Collapsed;
        if (step == 2) Next.Content = VideosOnly ? Strings.T("Preview videos", "Переглянути відео") : Strings.T("Review photos", "Переглянути фото");
        SenderLabel.Text = VideosOnly ? Strings.T("Who is sending these videos?", "Хто надсилає ці відео?") : Strings.T("Who is sending these photos?", "Хто надсилає ці фото?");
        AutomationProperties.SetName(SenderPicker, SenderLabel.Text);
        if (!WantsVideos) return;
        if (!ready)
        {
            VideoNote.Text = WhyNoVideos(videoOffer, selection?.Minimum == 2)
                + (VideosOnly ? "" : " " + Strings.T("Until then, only photos can be sent.", "До того часу можна надіслати лише фото."));
            return;
        }
        VideoNote.Text = Strings.T($"Videos found: {videoLibrary!.Photos.Count:N0}. ", $"Знайдено відео: {videoLibrary!.Photos.Count:N0}. ") + (videoLibrary.IsTakeout
            ? Strings.T(
                "The dates and the rules for Google labels below also apply to videos. A video without labels is sent without names.",
                "Період і правила для підписів Google нижче діють і для відео. Відео без підписів надсилається без імен.")
            : Strings.T(
                "The start date below also applies to videos. They are sent without names; tags are only for photos.",
                "Початкова дата нижче діє й для відео. Вони надсилаються без імен; позначки людей — лише для фото."))
            + " " + Strings.T("The album checks videos privately. Review the date range before sharing.",
                "Альбом перевірить відео приватно. Перегляньте період перед надсиланням.")
            + "\n" + (videoOffer?.Limits is { KeepOut: true }
                ? selection!.Minimum > 1
                ? Strings.T("The album can add a video by itself when it is sure of two people of your family in it. The others wait until an administrator names two people in them, in Recognition → People under “Faces in videos”, or adds them by hand in “Videos to check”: choose “Show them”.",
                    "Альбом може сам додати відео, коли впевнено впізнає на ньому двох людей із вашої родини. Решта чекатиме, доки адміністратор не назве на них двох людей: «Розпізнавання» → «Люди», розділ «Обличчя у відео», або не додасть їх вручну в розділі «Відео для перевірки»: натисніть «Показати їх».")
                : Strings.T("The album can add a video by itself when it is sure of somebody of your family in it. The others wait in the album under “Videos to check”. An administrator adds them there.",
                    "Альбом може сам додати відео, коли впевнено впізнає на ньому когось із вашої родини. Решта чекатиме в альбомі в розділі «Відео для перевірки». Їх додає там адміністратор.")
                : selection!.Minimum > 1
                ? Strings.T("These videos wait in the album until an administrator names two people in them, in Recognition → People under “Faces in videos”. An administrator can also add them by hand in “Videos to check”: choose “Show them”.",
                    "Ці відео чекатимуть в альбомі, доки адміністратор не назве на них двох людей: «Розпізнавання» → «Люди», розділ «Обличчя у відео». Адміністратор може й додати їх вручну в розділі «Відео для перевірки»: натисніть «Показати їх».")
                : Strings.T("Videos then wait in the album under “Videos to check”. An administrator adds them there.",
                    "Потім відео чекатимуть в альбомі в розділі «Відео для перевірки». Їх додає там адміністратор."));
    }

    // What stands between this album and videos. An album before Preview 5 says nothing about videos at all.
    internal static string WhyNoVideos(VideoOffer? offer, bool two) => offer switch
    {
        { Limits: null, Unavailable: { } reason } => reason,
        { Limits: null } => Strings.T("This album does not take videos yet. Update the album to Preview 5, then connect again.",
            "Цей альбом ще не приймає відео. Оновіть альбом до Preview 5, а потім під’єднайтеся знову."),
        { } when two => Strings.T("This album cannot apply “At least two” to videos. Choose “At least one”.",
            "Цей альбом не може застосувати правило «Принаймні дві» до відео. Виберіть «Принаймні одна»."),
        _ => Strings.T("Connect to an album that supports these video rules.", "Під’єднайте альбом із підтримкою цих правил для відео.")
    };

    // Whether the People step may be left. Without videos an album still gets the photos, as on the Mac.
    private bool VideoChoiceMade()
    {
        if (!VideosOnly || VideosReady) return true;
        Feedback.Text = VideoNote.Text;
        VideoNote.BringIntoView();        // it may be scrolled out of sight
        return false;
    }

    // From the choices to the last page. The question to the album names only opaque ids.
    private async Task PreviewImport()
    {
        importRun = null;
        if (!VideosReady) { ShowStep(4); return; }
        await WhileBusy(async stop =>
        {
            Feedback.Text = Strings.T("Checking previous imports…", "Перевіряємо попередні імпорти…");
            videoChoice = VideoChoice.Make(selection!, videoLibrary!, videoOffer!.Limits!, LongVideosCheck.IsChecked == true);
            var waiting = new Progress<VideoProgress>(p => { if (active != null) ShowVideoProgress(p); });
            offeredVideos = videoPreview = await client.PreviewVideos(videoChoice.Review, ProfileKey(), store, waiting, stop);
            ShowStep(4);
        });
        if (step == 4) Next.IsEnabled = CanSend();
    }

    private bool CanSend() => !VideosReady || videoPreview is { Ready: > 0 } || (!VideosOnly && selection!.Count > 0);

    private static string Size(long bytes) => bytes >= 1_000_000_000
        ? Strings.T($"{bytes / 1e9:N1} GB", $"{bytes / 1e9:N1} ГБ") : Strings.T($"{bytes / 1e6:N0} MB", $"{bytes / 1e6:N0} МБ");

    internal bool AlbumAddsVideos => videoOffer?.Limits?.KeepOut == true;

    // Said before anything is sent, so it has to be true for the album at the other end: only a newer one adds videos by itself.
    internal static string VideosGoTo(long count, bool albumAdds) => albumAdds
        ? Strings.T(
            $"All {count:N0} videos go to the album. It adds a video by itself only when it is sure of somebody of your family in it. Your family does not see the others before an administrator adds them.",
            $"До альбому потраплять усі відео ({count:N0}). Сам альбом додає відео, лише коли впевнено впізнає на ньому когось із вашої родини. Решту родина не побачить, доки їх не додасть адміністратор.")
        : Strings.T(
            $"People rules do not apply to videos: all {count:N0} go to the album. Your family does not see them before an administrator adds them there.",
            $"Правила для людей не діють на відео: до альбому потраплять усі {count:N0}. Родина не побачить їх, доки адміністратор не додасть їх.");

    // On the last page, before and after the import.
    private void ShowVideos()
    {
        bool show = step == 4 && !finished && VideosReady && videoPreview != null;
        VideoPanel.Visibility = show ? Visibility.Visible : Visibility.Collapsed;
        VideoBar.Visibility = Visibility.Collapsed;
        if (!show)
        {
            VideoPeopleWarning.Text = "";
            VideoPeopleWarning.Visibility = Visibility.Collapsed;
            VideoDetails.Text = "";
            VideoDetails.Visibility = Visibility.Collapsed;
            return;
        }
        ShowVideoApps();
        var (preview, choice, limits) = (videoPreview!, videoChoice!, videoOffer!.Limits!);
        VideoHeading.Text = Strings.T("Video preview", "Перегляд відео");
        string minutes = $"{(int)Math.Ceiling(preview.Seconds / 60):N0}" + (preview.Longer ? "+" : "");
        VideoReport.Text = string.Join("\n",
            Strings.T($"Selected: {preview.Ready:N0} · {minutes} min · {Size(preview.Bytes)}", $"Вибрано: {preview.Ready:N0} · {minutes} хв · {Size(preview.Bytes)}"),
            Strings.T($"Already handled: {preview.Known:N0} · Over 10 minutes: {choice.Long:N0}", $"Уже опрацьовано: {preview.Known:N0} · Понад 10 хвилин: {choice.Long:N0}"));
        if (preview.Ready > 0)
        {
            VideoPeopleWarning.Text = VideosGoTo(preview.Ready, limits.KeepOut);
            VideoPeopleWarning.Visibility = Visibility.Visible;
        }
        else
        {
            VideoPeopleWarning.Text = "";
            VideoPeopleWarning.Visibility = Visibility.Collapsed;
        }
        var lines = new List<string>();
        if (preview.Refused > 0) lines.Add(Strings.T($"Previously refused: {preview.Refused:N0}", $"Раніше відхилено: {preview.Refused:N0}"));
        int early = choice.Review.BeforeStartDate, unusable = choice.Review.Unsupported;
        int unclear = choice.Review.UnclearDetails, empty = choice.Review.Library.EmptyVideos;
        int ruled = choice.Review.Library.Photos.Count - choice.Review.Count - choice.Long - choice.NoLength - early - unusable - unclear;
        if (early > 0) lines.Add(Strings.T($"Before the start date, or without a sure date: {early:N0}", $"До початкової дати або без певної дати: {early:N0}"));
        if (ruled > 0) lines.Add(Strings.T($"Left out by your rules: {ruled:N0}", $"Не додано за вашими правилами: {ruled:N0}"));
        if (offeredVideos!.Ready > preview.Ready)
            lines.Add(Strings.T($"Left out by app: {offeredVideos.Ready - preview.Ready:N0}", $"Не додано через програму: {offeredVideos.Ready - preview.Ready:N0}"));
        if (choice.NoLength > 0) lines.Add(Strings.T($"Length not known: {choice.NoLength:N0}, together {Size(choice.NoLengthBytes)}. To send them, include videos longer than 10 minutes.",
            $"Тривалість невідома: {choice.NoLength:N0}, разом {Size(choice.NoLengthBytes)}. Щоб надіслати їх, додайте відео довші за 10 хвилин."));
        if (unclear > 0) lines.Add(Strings.T($"Videos left out, because Google sent no clear details: {unclear:N0}", $"Відео, які не додано, бо дані про них від Google неоднозначні: {unclear:N0}"));
        if (empty > 0) lines.Add(Strings.T($"Videos left out, because they cannot be read: {empty:N0}", $"Відео, які не додано, бо їх не вдалося прочитати: {empty:N0}"));
        if (OtherFormats.For(selection!, choice.Review.Library) is { Count: > 0 } other)
            lines.Add(Strings.T($"Videos left out, because the album does not take this format yet: {other.Count:N0} ({other.Names})",
                $"Відео, які не додано, бо альбом ще не приймає цього формату: {other.Count:N0} ({other.Names})"));
        if (unusable > 0) lines.Add(Strings.T($"Too large or in another format: {unusable:N0}", $"Завеликі або в іншому форматі: {unusable:N0}"));
        lines.Add(Strings.T($"Available on album: {Size(limits.FreeBytes)}", $"Вільно в альбомі: {Size(limits.FreeBytes)}"));
        if (preview.Bytes > limits.FreeBytes) lines.Add(Strings.T("Space may run out. Try a shorter date range.", "Може забракнути місця. Скоротіть період."));
        lines.Add(VideosOnly
            ? Strings.T("No media sent yet. Videos go one at a time.", "Медіафайли ще не надіслано. Відео надсилаються по одному.")
            : Strings.T("No media sent yet. Photos go first, then videos, one at a time.", "Медіафайли ще не надіслано. Спочатку буде надіслано фото, а тоді відео по одному."));
        VideoDetails.Text = string.Join("\n", lines);
        VideoDetails.Visibility = Visibility.Visible;
        if (!VideosOnly) return;
        Heading.Text = Strings.T($"{preview.Ready:N0} videos selected", $"Вибрано відео  ·  {preview.Ready:N0}");
        Details.Text = "";
        Comparison.Visibility = AloneBanner.Visibility = Visibility.Collapsed;
    }

    private void ShowVideoProgress(VideoProgress p)
    {
        string which = Strings.T($"Video {p.Item:N0} of {p.Total:N0}", $"Відео {p.Item:N0} із {p.Total:N0}");
        Feedback.Text = p.Step switch
        {
            VideoStep.Checking => Strings.T("Checking local videos…", "Перевіряємо локальні відео…"),
            VideoStep.Preparing => which + Strings.T(" · preparing", " · готуємо"),
            VideoStep.Sending => which + Strings.T($" · {Size(p.Sent)} of {Size(p.Bytes)}", $" · {Size(p.Sent)} із {Size(p.Bytes)}"),
            VideoStep.Waiting => Strings.T("Connection interrupted. We’ll go on by ourselves when it is back.", "Зв’язок перервано. Продовжимо самі, щойно він відновиться."),
            _ => Strings.T("The album is checking the videos…", "Альбом перевіряє відео…")
        };
        bool sending = p.Step is VideoStep.Sending or VideoStep.Waiting && p.Bytes > 0;
        if (p.Step == VideoStep.Sending && p.Sent > 0) NotifyFluentSendBytesUploaded();
        VideoBar.Visibility = sending ? Visibility.Visible : Visibility.Collapsed;
        if (sending) VideoBar.Value = 100.0 * p.Sent / p.Bytes;
        NotifyFluentVideoProgress(p);
    }

    // Photos, videos or both. The same run goes on after "Resume import", so nothing is sent twice.
    private async Task<ImportOutcome> SendChosen(
        IProgress<string> progress, IProgress<BackgroundRunProgress> runProgress, IReadOnlySet<string>? preMatched, IReadOnlySet<string>? disputed, CancellationToken stop)
    {
        if (demo != null) return await demo.Send(selection!, progress, stop);
        bool videos = VideosReady && videoPreview is { Ready: > 0 };
        VideoAppList.IsEnabled = false;         // a run keeps to what was chosen before it began
        if (importRun == null)
        {
            var rawVideos = videos ? VideosToSend() : null;
            var videosToSend = rawVideos is { Count: > 0 } ? rawVideos : null;
            BeginLastImportRun(videosToSend ?? videoChoice?.Review);
            importRun = new ImportRun(VideosOnly || (videosToSend != null && selection!.Count == 0) ? null : selection, videosToSend, ProfileKey(), store);
        }
        var videoProgress = new Progress<VideoProgress>(p => { if (active != null && !finished) ShowVideoProgress(p); });
        try { return await importRun.Send(client, progress, videoProgress, runProgress, stop, preMatched, disputed, pollInterval: SendPollIntervalOverride, onBytesUploaded: _ => NotifyFluentSendBytesUploaded()); }
        catch (OperationCanceledException) when (videos && stop.IsCancellationRequested && !handedOffDuringSend)
        {
            throw new ImportProblem(Strings.T(
                "Stopped. Choose Resume import to go on. After closing the app, choose the same folder and videos again: the album keeps what it has.",
                "Зупинено. Натисніть «Продовжити імпорт», щоб продовжити. Після закриття програми виберіть ту саму папку й відео знову: альбом зберігає те, що вже отримав."));
        }
    }

    private static string VideoResult(VideoOutcome sent)
    {
        var s = sent.Summary;
        var lines = new List<string>
        {
            Strings.T($"Videos: {s.Added:N0} added · {s.AlreadyInAlbum:N0} already handled · {s.Waiting:N0} waiting · {s.Failed:N0} failed",
                $"Відео: додано {s.Added:N0} · уже опрацьовано {s.AlreadyInAlbum:N0} · очікує {s.Waiting:N0} · помилок {s.Failed:N0}")
        };
        if (s.Waiting > 0)
            lines.Add(Strings.T("In the album, photos wait in Sort imports and videos below them, in “Videos to check”.",
                "В альбомі фото чекають у розділі «Розібрати імпорт», а відео нижче, у «Відео для перевірки»."));
        foreach (var file in sent.Skipped.Where(f => f.Reason is SkipReason.Changed or SkipReason.Missing))
        {
            var name = System.IO.Path.GetFileName(file.Relative);
            lines.Add(file.Reason == SkipReason.Changed
                ? Strings.T($"Changed since review · skipped {name}", $"Відео змінилося після перегляду · пропущено {name}")
                : Strings.T($"No longer available · skipped {name}", $"Відео більше недоступне · пропущено {name}"));
        }
        var other = sent.Skipped.Where(f => f.Reason is not (SkipReason.Changed or SkipReason.Missing)).ToArray();
        if (other.Length > 0) lines.Add(SkippedReport.Format(other, IsUkrainian));
        if (sent.Stopped is { } stopped) lines.Add(Strings.TranslateProblem(stopped));
        return string.Join("\n", lines);
    }

    // One piece of work with the window locked and Stop shown. False: it was stopped or failed, and Feedback says why.
    private async Task<bool> WhileBusy(Func<CancellationToken, Task> work)
    {
        if (active != null) return false;
        using var operation = new CancellationTokenSource();
        active = operation;
        Pages.IsEnabled = Restart.IsEnabled = Back.IsEnabled = Next.IsEnabled = false;
        Stop.Visibility = Spinner.Visibility = Visibility.Visible;
        try
        {
            await work(operation.Token);
            Feedback.Text = "";
            return true;
        }
        catch (Exception ex)
        {
            if (RefusalFromError(ex) is { } refusedKind)
            {
                ShowNotSent(refusedKind, midSend: false);
                return false;
            }
            Feedback.Text = ex switch
            {
                ImportProblem problem => Strings.TranslateProblem(problem.Message),
                OperationCanceledException when operation.IsCancellationRequested => Strings.T("Stopped.", "Зупинено."),
                HttpRequestException or OperationCanceledException => Strings.T(
                    "Could not reach the album. Check its address, trusted certificate and network connection, then try again.",
                    "Не вдалося зв’язатися з альбомом. Перевірте адресу, довірений сертифікат і з’єднання з мережею, а потім спробуйте ще раз."),
                _ => Strings.T(
                    "Could not read the selected files or local settings. Check permissions and try again.",
                    "Не вдалося прочитати вибрані файли або локальні налаштування. Перевірте права доступу й спробуйте ще раз.")
            };
            return false;
        }
        finally
        {
            active = null;
            Pages.IsEnabled = Restart.IsEnabled = Back.IsEnabled = true;
            Next.IsEnabled = step != 2 || selection?.ConflictingRuleMembers().Length == 0;
            Stop.Visibility = Spinner.Visibility = Visibility.Collapsed;
        }
    }
}
