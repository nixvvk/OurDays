using System.Diagnostics;
using System.Globalization;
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
    private readonly AlbumClient client = new();
    private readonly StateStore store = new(protectFile: ProtectUserOnly);
    private CancellationTokenSource? active;
    private Library? library;
    private Selection? selection;
    private SavedAlbumState? pendingResume;
    private int step;
    private bool finished, rulesChanged;
    private static readonly string[] Titles = ["Library", "Album", "People", "Review", "Send"];

    public MainWindow()
    {
        InitializeComponent();
        Height = Math.Min(Height, SystemParameters.WorkArea.Height);
        Width = Math.Min(Width, SystemParameters.WorkArea.Width);
        Closed += (_, _) => { active?.Cancel(); client.Dispose(); };
        Filter.SelectionChanged += (_, _) => RefreshPhotos();
        ShowStep(0);
    }

    private static bool IsUkrainian => CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "uk";

    private static string TextForPreview(string english, string ukrainian) => IsUkrainian ? ukrainian : english;

    private void RefreshResumeBanner()
    {
        pendingResume = store.LoadLatestPending();
        if (pendingResume?.Pending is { } pending)
        {
            ResumeBanner.Visibility = Visibility.Visible;
            ResumeTitle.Text = TextForPreview("Unfinished import found", "Знайдено незавершений імпорт");
            ResumeDetail.Text = TextForPreview(
                $"Album: {pendingResume.Address} · {pending.Items.Length:N0} photos waiting in the last batch.",
                $"Альбом: {pendingResume.Address} · очікує фото в останній партії: {pending.Items.Length:N0}.");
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
        if (selection == null) return;
        try
        {
            var existing = store.Load(selection.Album.Address);
            store.Save(selection.ExportState(existing));
        }
        catch (Exception ex) when (ex is ImportProblem or IOException or UnauthorizedAccessException)
        {
            // Sending surfaces persistence errors directly; avoid interrupting browsing here.
        }
    }

    private static string UncheckedStatus => TextForPreview("Not checked yet", "Ще не перевірено");

    private void ShowComparison()
    {
        var review = selection!;
        string status = review.Known is int known
            ? TextForPreview($"Known to this album from this library  ·  {known:N0}\nNo matching import record  ·  {review.Count - known:N0}",
                $"Альбом уже отримав із цієї медіатеки  ·  {known:N0}\nБез запису про попередній імпорт  ·  {review.Count - known:N0}")
            : UncheckedStatus;
        ComparisonStatus.Text = status + TextForPreview($"\nStill to check  ·  {review.StillToCheck:N0}",
            $"\nЗалишилось перевірити  ·  {review.StillToCheck:N0}");
        ComparisonNote.Text = TextForPreview(
            "The check sends only the source type, library and photo IDs, and edit times. No pictures are sent. " +
            "Matches include photos held for review. A new PC or a moved folder can miss matches even if the photos are in the album.",
            "Для перевірки надсилаються лише тип джерела, ідентифікатори медіатеки й фото та час змін. Зображення залишаються на ПК. " +
            "Враховуються й фото на розгляді. На новому ПК або після переміщення папки збігів може не бути, навіть якщо фото вже в альбомі.");
        CheckAlbum.Content = TextForPreview("Check this album", "Перевірити альбом");
        CheckAlbum.Visibility = review.Known.HasValue ? Visibility.Collapsed : Visibility.Visible;
    }

    private void ShowStep(int number)
    {
        selection?.ClearComparison();
        step = number;
        Feedback.Text = "";
        Scroll.ScrollToTop();
        thumbnails.Cancel();
        thumbnails.Dispose();
        thumbnails = new();
        Steps.Children.Clear();
        for (int i = 0; i < Titles.Length; i++)
        {
            Pages.Children[i].Visibility = i == step ? Visibility.Visible : Visibility.Collapsed;
            Steps.Children.Add(new Border
            {
                CornerRadius = new CornerRadius(8), Padding = new Thickness(14, 11, 0, 11),
                Margin = new Thickness(10, 4, 10, 4),
                Background = i == step ? new SolidColorBrush(Color.FromRgb(54, 86, 79)) : Brushes.Transparent,
                Child = new TextBlock { Text = $"{(i < step || finished ? "✓" : (i + 1).ToString())}    {Titles[i]}",
                    FontWeight = FontWeights.SemiBold, FontSize = 17, Foreground = Brushes.White }
            });
        }
        StepNumber.Text = $"STEP {number + 1} OF 5";
        Back.Visibility = Restart.Visibility = step == 0 || finished ? Visibility.Collapsed : Visibility.Visible;
        Next.IsEnabled = true;
        switch (step)
        {
            case 0:
                Heading.Text = "Where are your photos?";
                Hint.Text = "Choose one source to scan on this computer.";
                Next.Content = "Choose folder…";
                RefreshResumeBanner();
                break;
            case 1:
                Heading.Text = $"{library!.Photos.Count:N0} photos found";
                Hint.Text = "This report stays local. You can stop here or connect to a family album.";
                Report.Text = library.Counts();
                LocalStatus.Text = TextForPreview("Previous imports", "Попередні імпорти") + "  ·  " + UncheckedStatus;
                Samples.Children.Clear();
                foreach (var photo in library.Photos.Take(5)) Samples.Children.Add(Thumbnail(photo, 94));
                Next.Content = "Connect";
                Next.IsEnabled = library.Photos.Count > 0;
                break;
            case 2:
                Heading.Text = "Who belongs in the album?";
                Hint.Text = $"Connected to {selection!.Album.Info.Album} at {selection.Album.Address}";
                bool labeled = selection.Rules.Count > 0;
                LabelSearch.Visibility = labeled ? Visibility.Visible : Visibility.Collapsed;
                LabelsNote.Text = labeled
                    ? "Search Google labels below. Choose an album member to select matching photos. Keep out blocks the entire picture. Changing rules resets manual edits."
                    : "No usable people labels here. Check the photos yourself and tag the people or pets shown on the next screen.";
                LabelsNote.Text += " Missing or incorrect labels can let someone through. Add missing members in the album settings.";
                RenderLabels();
                Next.Content = "Review photos";
                break;
            case 3:
                Heading.Text = "Review your photos";
                Hint.Text = "Check pictures, choose who’s in them, then apply. Double-click a picture for a larger preview.";
                Next.Content = "Review import";
                RefreshPhotos();
                break;
            case 4:
                var s = selection!;
                DestinationName.Text = $"{s.Album.Info.Album}  ·  {s.Album.Address}";
                Heading.Text = finished ? "Import complete" : TextForPreview($"{s.Count:N0} photos selected", $"Вибрано фото  ·  {s.Count:N0}");
                Hint.Text = finished ? "Check held photos on the album’s admin page." : "Check the destination before you share.";
                OpenAlbum.Visibility = finished ? Visibility.Visible : Visibility.Collapsed;
                Comparison.Visibility = Notice.Visibility = finished ? Visibility.Collapsed : Visibility.Visible;
                if (!finished)
                {
                    ShowComparison();
                    var items = s.Library.Photos.Where(p => s.Get(p) != null).ToArray();
                    Details.Text = $"{items.Sum(p => p.Bytes) / 1048576d:N1} MB before duplicate checks\n" +
                        string.Join("\n", s.Album.Info.Members.Select(m => (m, count: items.Count(p => s.Get(p)!.Members.Contains(m.Id))))
                            .Where(x => x.count > 0).Select(x => $"{x.m.Name}    {x.count:N0}"));
                    Warning.Text = (s.Album.Address.Scheme == "http" ? "HTTP is unencrypted on your network. " : "") +
                        "Send checks selected IDs and revisions, then transfers new original files, embedded metadata, dates, locations and member tags. Each completed batch can appear in the family album. Stop cannot undo completed uploads.";
                }
                bool hasPending = false;
                try { hasPending = !finished && store.Load(s.Album.Address)?.Pending != null; }
                catch (Exception ex) when (ex is ImportProblem or IOException or UnauthorizedAccessException) { }
                Next.Content = finished ? "New import"
                    : hasPending ? TextForPreview("Resume import", "Продовжити імпорт") : "Send to album";
                break;
        }
    }

    private async void NextClick(object sender, RoutedEventArgs args) => await RunStep(checkOnly: false);
    private async void CheckClick(object sender, RoutedEventArgs args) => await RunStep(checkOnly: true);

    private async Task RunStep(bool checkOnly)
    {
        if (active != null || (checkOnly && (step != 4 || finished))) return;
        if (finished) { Reset(); return; }
        if (step == 2)
        {
            if (rulesChanged) selection!.ApplyRules();
            rulesChanged = false;
            SaveChoices();
            ShowStep(3);
            return;
        }
        if (step == 3)
        {
            if (marked.Values.Any(box => box.IsChecked == true))
            {
                Feedback.Text = "Apply or clear the checkmarks on this page first.";
                return;
            }
            SaveChoices();
            if (selection!.Count > 0) ShowStep(4);
            return;
        }
        var picker = new OpenFolderDialog { Title = "Choose a local photo folder" };
        if (step == 0 && picker.ShowDialog(this) != true) return;
        using var operation = new CancellationTokenSource();
        active = operation;
        Pages.IsEnabled = false;
        Restart.IsEnabled = Back.IsEnabled = Next.IsEnabled = false;
        Stop.Visibility = Spinner.Visibility = Visibility.Visible;
        var stop = operation.Token;
        try
        {
            if (step == 0)
            {
                Feedback.Text = "Reading this folder…";
                var path = picker.FolderName;
                bool takeout = Google.IsChecked == true;
                var count = new Progress<int>(n => { if (active == operation) Feedback.Text = $"Scanning · {n:N0} photos"; });
                library = await Task.Run(() => Library.Scan(path, takeout, stop, count), stop);
                ShowStep(1);
            }
            else if (step == 1)
            {
                Feedback.Text = "Reading album settings…";
                var target = await client.Connect(Address.Text, stop);
                selection = new Selection(library!, target);
                var prior = store.Load(target.Address);
                if (prior != null)
                {
                    selection.RestoreFrom(prior);
                    rulesChanged = false;
                }
                else
                {
                    rulesChanged = true;
                }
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
                Feedback.Text = TextForPreview("Checking previous imports…", "Перевіряємо попередні імпорти…");
                await client.Compare(selection!, ProfileKey(), stop);
                Feedback.Text = "";
                ShowComparison();
            }
            else
            {
                selection!.ClearComparison();
                ShowComparison();
                var progress = new Progress<string>(text => { if (active == operation) Feedback.Text = text; });
                var outcome = await client.SendWithState(selection!, ProfileKey(), store, progress, stop);
                var result = outcome.Summary;
                finished = true;
                ShowStep(4);
                string resumeNote = outcome.Resume.Note(IsUkrainian);
                Details.Text = $"{result.Added:N0} added\n{result.AlreadyInAlbum:N0} already handled by this album\n" +
                    $"{result.Waiting:N0} waiting for review\n{result.Failed:N0} failed" +
                    (result.Failed > 0 ? "\nCheck missing dates or unreadable files before retrying." : "") +
                    (string.IsNullOrEmpty(resumeNote) ? "" : "\n" + resumeNote);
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
            Feedback.Text = ex switch
            {
                ImportProblem problem => problem.Message,
                OperationCanceledException when stop.IsCancellationRequested => step == 4 ?
                    "Stopped. Choose Resume to continue with the same photos. Earlier batches may already be visible." : "Stopped.",
                HttpRequestException or OperationCanceledException =>
                    "Could not reach the album. Check its address, trusted certificate and network connection.",
                _ => "Could not read the selected files or local settings. Check permissions and try again."
            };
            if (step == 4) Next.Content = "Resume";
        }
        finally
        {
            active = null;
            Pages.IsEnabled = Restart.IsEnabled = Back.IsEnabled = true;
            Next.IsEnabled = step != 1 || library!.Photos.Count > 0;
            Stop.Visibility = Spinner.Visibility = Visibility.Collapsed;
        }
    }

    private async void ResumeSavedClick(object sender, RoutedEventArgs args)
    {
        if (active != null || pendingResume?.Pending is not { } pending) return;
        var saved = pendingResume;
        using var operation = new CancellationTokenSource();
        active = operation;
        Pages.IsEnabled = false;
        Restart.IsEnabled = Back.IsEnabled = Next.IsEnabled = false;
        Stop.Visibility = Spinner.Visibility = Visibility.Visible;
        var stop = operation.Token;
        try
        {
            Feedback.Text = TextForPreview("Reading saved folder…", "Читаємо збережену папку…");
            bool takeout = pending.Source == "google-takeout";
            Google.IsChecked = takeout;
            library = await Task.Run(() => Library.Scan(pending.Root, takeout, stop), stop);
            Address.Text = saved.Address;
            Feedback.Text = TextForPreview("Connecting to the album…", "Під’єднуємося до альбому…");
            var target = await client.Connect(saved.Address, stop);
            selection = new Selection(library, target);
            selection.RestoreFrom(saved);
            rulesChanged = false;
            BuildTags();
            ShowStep(4);
        }
        catch (Exception ex)
        {
            Feedback.Text = ex switch
            {
                ImportProblem problem => problem.Message,
                OperationCanceledException when stop.IsCancellationRequested => TextForPreview("Stopped.", "Зупинено."),
                HttpRequestException or OperationCanceledException =>
                    "Could not reach the album. Check its address, trusted certificate and network connection.",
                _ => "Could not read the selected files or local settings. Check permissions and try again."
            };
        }
        finally
        {
            active = null;
            Pages.IsEnabled = Restart.IsEnabled = Back.IsEnabled = true;
            Next.IsEnabled = step != 1 || (library != null && library.Photos.Count > 0);
            Stop.Visibility = Spinner.Visibility = Visibility.Collapsed;
        }
    }

    private void DiscardSavedClick(object sender, RoutedEventArgs args)
    {
        if (pendingResume == null) return;
        try { store.ClearPending(new Uri(pendingResume.Address)); }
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

    private static string ProfileKey()
    {
        string dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "OurDays");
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

    private void Reset()
    {
        finished = false;
        selection = null;
        library = null;
        marked.Clear();
        dateLabels.Clear();
        visible = [];
        foreach (Panel panel in new Panel[] { Samples, Cards, Labels, Tags, PeopleNav, PhotoNav }) panel.Children.Clear();
        LabelSearch.Clear();
        Search.Clear();
        Report.Text = Details.Text = DestinationName.Text = "";
        ShowStep(0);
    }

    private void BackClick(object sender, RoutedEventArgs e)
    {
        if (step == 2 && selection!.Count > 0 && MessageBox.Show(this, "Reconnecting resets this selection. Continue?",
            "Our Days", MessageBoxButton.YesNo) != MessageBoxResult.Yes) return;
        if (step == 1) Reset();
        else ShowStep(step - 1);
    }
    private void RestartClick(object sender, RoutedEventArgs e) => Reset();
    private void StopClick(object sender, RoutedEventArgs e) => active?.Cancel();
    private void CopyCounts(object sender, RoutedEventArgs e)
    {
        try { Clipboard.SetText(Report.Text); Feedback.Text = "Counts copied. No names or file paths included."; }
        catch (System.Runtime.InteropServices.COMException) { Feedback.Text = "Clipboard busy. Try again."; }
    }
    private void OpenClick(object sender, RoutedEventArgs e)
    {
        try { Process.Start(new ProcessStartInfo(selection!.Album.Address.AbsoluteUri) { UseShellExecute = true }); }
        catch (System.ComponentModel.Win32Exception) { Feedback.Text = "Open the address above in your browser."; }
    }
}
