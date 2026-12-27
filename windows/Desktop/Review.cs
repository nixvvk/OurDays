using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using OurDays.Import;

namespace OurDays.Desktop;

public partial class MainWindow
{
    private int labelPage, photoPage;
    private const int PageSize = 24;
    private Photo[] visible = [];
    private readonly Dictionary<Photo, CheckBox> marked = [];
    private readonly Dictionary<Photo, TextBlock> dateLabels = [];
    private CancellationTokenSource thumbnails = new();
    private readonly SemaphoreSlim decoders = new(3);

    private static Button ActionButton(string caption, Action action)
    {
        var b = new Button { Content = caption };
        b.Click += (_, _) => action();
        return b;
    }

    private void Navigation(Panel panel, int page, int count, Action<int> go)
    {
        panel.Children.Clear();
        int last = Math.Max(0, (count - 1) / PageSize);
        var prev = ActionButton(Strings.T("Previous", "Назад"), () => { go(page - 1); Scroll.ScrollToTop(); });
        var next = ActionButton(Strings.T("Next page", "Наступна сторінка"), () => { go(page + 1); Scroll.ScrollToTop(); });
        prev.IsEnabled = page > 0;
        next.IsEnabled = page < last;
        panel.Children.Add(prev);
        panel.Children.Add(next);
        panel.Children.Add(new TextBlock { Text = Strings.T($"Page {page + 1} of {last + 1}", $"Сторінка {page + 1} із {last + 1}"), VerticalAlignment = VerticalAlignment.Center,
            Margin = new Thickness(5, 0, 15, 0) });
    }

    private void IncludeAllClick(object sender, RoutedEventArgs e)
    {
        if (selection == null || step != 2) return;
        var roster = selection.MembersByGroup;
        int added = 0;
        foreach (var rule in selection.Rules.Values)
        {
            if (rule.KeepOut || rule.WithOthers || rule.Include != null ||
                !rule.Label.Contains(LabelSearch.Text, StringComparison.OrdinalIgnoreCase)) continue;
            var matches = roster.Where(m => m.Matches(rule.Label)).Take(2).ToArray();
            if (matches.Length != 1 || (matches[0].IsPet && !selection.IncludePets)) continue;
            if (selection.Rules.Values.Any(r => r.WithOthers && r.Include?.Id == matches[0].Id)) continue;
            rule.Include = matches[0];
            added++;
        }
        if (added > 0)
        {
            rulesChanged = true;
            RenderLabels();
            UpdateStartDateNotes();
        }
        Feedback.Text = Strings.T($"Included {added} matching labels. Check any names without a match.",
            $"Додано підписів зі збігом: {added}. Перевірте імена без збігу.");
    }

    private void LabelsChanged(object sender, TextChangedEventArgs e)
    {
        labelPage = 0;
        if (selection != null && step == 2) RenderLabels();
    }

    private sealed record LabelOption(Member? Member, bool WithOthers, bool KeepOut, string Display)
    {
        public override string ToString() => Display;
    }

    private static string GroupDisplayName(string group) => group switch
    {
        "relatives" => Strings.T("Relatives", "Родичі"),
        "friends" => Strings.T("Friends", "Друзі"),
        "pets" => Strings.T("Pets", "Тварини"),
        _ => Strings.T("Family", "Сім’я")
    };

    private void UpdateRuleConflictNote()
    {
        if (selection == null) { RuleConflictNote.Visibility = Visibility.Collapsed; return; }
        var conflicts = selection.ConflictingRuleMembers();
        if (conflicts.Length == 0)
        {
            RuleConflictNote.Text = "";
            RuleConflictNote.Visibility = Visibility.Collapsed;
            if (step == 2) Next.IsEnabled = true;
            return;
        }
        string names = string.Join(", ", conflicts.Select(m => m.Name));
        RuleConflictNote.Text = Strings.T(
            $"Give every label for the same person the same rule before continuing ({names}).",
            $"Виберіть однакове правило для всіх підписів однієї людини перед продовженням ({names}).");
        RuleConflictNote.Visibility = Visibility.Visible;
        if (step == 2) Next.IsEnabled = false;
    }

    private void RenderMemberRules()
    {
        MemberRulesList.Children.Clear();
        if (selection == null || selection.Rules.Count > 0 || selection.PersonSenders.Length == 0)
        {
            MemberRulesPanel.Visibility = Visibility.Collapsed;
            return;
        }
        MemberRulesPanel.Visibility = Visibility.Visible;
        var people = selection.PersonSenders;
        bool multiGroup = people.Select(m => m.EffectiveGroup).Distinct().Count() > 1;
        string? lastGroup = null;
        foreach (var member in people)
        {
            if (multiGroup && member.EffectiveGroup != lastGroup)
            {
                lastGroup = member.EffectiveGroup;
                var groupHeader = new TextBlock
                {
                    Text = GroupDisplayName(lastGroup) + ":",
                    FontWeight = FontWeights.SemiBold,
                    VerticalAlignment = VerticalAlignment.Center,
                    Margin = new Thickness(0, 4, 8, 6)
                };
                groupHeader.SetResourceReference(TextBlock.ForegroundProperty, "Muted");
                MemberRulesList.Children.Add(groupHeader);
            }
            var box = new CheckBox
            {
                Content = member,
                IsChecked = selection.IsMemberWithOthers(member.Id),
                Margin = new Thickness(0, 4, 15, 6),
                VerticalContentAlignment = VerticalAlignment.Center
            };
            box.Checked += (_, _) => { selection.SetMemberWithOthers(member.Id, true); rulesChanged = true; SaveChoices(); };
            box.Unchecked += (_, _) => { selection.SetMemberWithOthers(member.Id, false); rulesChanged = true; SaveChoices(); };
            MemberRulesList.Children.Add(box);
        }
    }

    private void RenderLabels()
    {
        var review = selection!;
        SuggestionPanel.Header = Strings.T("Suggest new names to the administrator", "Запропонувати нові імена адміністратору");
        SuggestionPanel.Visibility = review.Album.Info.SuggestMembers && review.Album.Address.Scheme == "http" &&
            review.Rules.Count > 0 ? Visibility.Visible : Visibility.Collapsed;
        Labels.Children.Clear();
        PeopleNav.Children.Clear();
        UpdateRuleConflictNote();
        if (review.Rules.Count == 0) return;
        var list = review.Rules.Values.Where(r => r.Label.Contains(LabelSearch.Text, StringComparison.OrdinalIgnoreCase)).ToArray();
        Navigation(PeopleNav, labelPage, list.Length, page => { labelPage = page; RenderLabels(); });
        var roster = review.MembersByGroup;
        bool multiGroup = roster.Select(m => m.EffectiveGroup).Distinct().Count() > 1;
        foreach (var rule in list.Skip(labelPage * PageSize).Take(PageSize))
        {
            var row = new DockPanel { Margin = new Thickness(0, 4, 0, 4) };
            var box = new ComboBox { Width = 290, Padding = new Thickness(7) };
            var options = new List<LabelOption>
            {
                new(null, false, false, Strings.T("No rule", "Без правила")),
                new(null, false, true, Strings.T("Keep out", "Не додавати"))
            };
            foreach (var member in roster)
            {
                string groupSuffix = multiGroup ? $" [{GroupDisplayName(member.EffectiveGroup)}]" : "";
                string matchSuffix = member.Matches(rule.Label) ? Strings.T(" (match)", " (збіг)") : "";
                options.Add(new(member, false, false,
                    Strings.T("Include · ", "Додати · ") + member + groupSuffix + matchSuffix));
                if (!member.IsPet)
                {
                    options.Add(new(member, true, false,
                        Strings.T("Only with others · ", "Тільки разом з іншими · ") + member + groupSuffix));
                }
            }
            foreach (var option in options) box.Items.Add(option);
            int selected = 0;
            if (rule.KeepOut) selected = 1;
            else if (rule.Include != null)
            {
                selected = options.FindIndex(o => string.Equals(o.Member?.Id, rule.Include.Id, StringComparison.Ordinal)
                    && o.WithOthers == (!rule.Include.IsPet && rule.WithOthers));
                if (selected < 0) selected = 0;
            }
            box.SelectedIndex = selected;
            box.SelectionChanged += (_, _) =>
            {
                if (box.SelectedItem is not LabelOption chosenOption) return;
                rule.KeepOut = chosenOption.KeepOut;
                rule.Include = chosenOption.Member;
                rule.WithOthers = chosenOption.WithOthers;
                rulesChanged = true;
                UpdateRuleConflictNote();
                UpdateStartDateNotes();
            };
            System.Windows.Automation.AutomationProperties.SetName(box, rule.Label);
            DockPanel.SetDock(box, Dock.Right);
            row.Children.Add(box);
            row.Children.Add(new TextBlock { Text = $"{rule.Label} · {rule.Count:N0}", VerticalAlignment = VerticalAlignment.Center });
            Labels.Children.Add(row);
        }
    }

    private void UpdateTagsAloneWarning()
    {
        if (selection == null)
        {
            TagsAloneWarning.Visibility = Visibility.Collapsed;
            return;
        }
        var checkedMembers = Tags.Children.OfType<CheckBox>()
            .Where(b => b.IsChecked == true && b.Content is Member)
            .Select(b => (Member)b.Content)
            .ToArray();
        TagsAloneWarning.Text = checkedMembers.Length > 0 ? TagsProblem(checkedMembers) : "";
        TagsAloneWarning.Visibility = TagsAloneWarning.Text.Length > 0 ? Visibility.Visible : Visibility.Collapsed;
    }

    private void BuildTags()
    {
        Tags.Children.Clear();
        var members = selection!.MembersByGroup;
        bool supportsUnlabelled = selection.AllowsUnlabelled;
        ApplyCheckedButton.IsEnabled = members.Length > 0;
        ApplyUnlabelledButton.Visibility = supportsUnlabelled ? Visibility.Visible : Visibility.Collapsed;
        if (members.Length == 0)
        {
            var emptyHint = new TextBlock
            {
                Text = supportsUnlabelled
                    ? Strings.T(
                        "No family members or pets in this album yet. You can send photos without names for private review, or add members in Admin → Family first.",
                        "У цьому альбомі ще немає членів сім’ї чи улюбленців. Можна надіслати фото без імен на приватний розгляд або спочатку додати учасників у розділі «Родина» сторінки адміністратора.")
                    : Strings.T(
                        "No family members or pets in this album yet. Add them in Admin → Family and reconnect before tagging photos.",
                        "У цьому альбомі ще немає членів сім’ї чи улюбленців. Додайте їх у розділі «Родина» сторінки адміністратора й під’єднайтеся знову, перш ніж позначати фото."),
                Margin = new Thickness(0, 4, 0, 6),
                TextWrapping = TextWrapping.Wrap
            };
            emptyHint.SetResourceReference(TextBlock.ForegroundProperty, "Muted");
            Tags.Children.Add(emptyHint);
            UpdateTagsAloneWarning();
            return;
        }
        bool multiGroup = members.Select(m => m.EffectiveGroup).Distinct().Count() > 1;
        string? lastGroup = null;
        foreach (var member in members)
        {
            if (multiGroup && member.EffectiveGroup != lastGroup)
            {
                lastGroup = member.EffectiveGroup;
                var tagGroupHeader = new TextBlock
                {
                    Text = GroupDisplayName(lastGroup) + ":",
                    FontWeight = FontWeights.SemiBold,
                    VerticalAlignment = VerticalAlignment.Center,
                    Margin = new Thickness(0, 4, 8, 6)
                };
                tagGroupHeader.SetResourceReference(TextBlock.ForegroundProperty, "Muted");
                Tags.Children.Add(tagGroupHeader);
            }
            var box = new CheckBox { Content = member, Margin = new Thickness(0, 4, 15, 6), VerticalContentAlignment = VerticalAlignment.Center };
            box.Checked += (_, _) => UpdateTagsAloneWarning();
            box.Unchecked += (_, _) => UpdateTagsAloneWarning();
            Tags.Children.Add(box);
        }
        UpdateTagsAloneWarning();
    }

    private void SearchClick(object sender, RoutedEventArgs e) => RefreshPhotos();

    private void RefreshPhotos(bool first = true)
    {
        if (selection == null || step != 3) return;
        if (first) photoPage = 0;
        visible = selection.Library.Photos.Where(p => selection.CanChoose(p) &&
            p.Relative.Contains(Search.Text.Trim(), StringComparison.OrdinalIgnoreCase) &&
            (Filter.SelectedIndex == 0 || (selection.Get(p) != null) == (Filter.SelectedIndex == 1))).ToArray();
        photoPage = Math.Min(photoPage, Math.Max(0, (visible.Length - 1) / PageSize));
        RenderCards();
    }

    private void RenderCards()
    {
        var s = selection!;
        Cards.Children.Clear();
        marked.Clear();
        dateLabels.Clear();
        Navigation(PhotoNav, photoPage, visible.Length, page => { photoPage = page; RenderCards(); });
        PhotoNav.Children.Add(ActionButton(Strings.T("Check page", "Позначити сторінку"), () => { foreach (var box in marked.Values) box.IsChecked = true; }));
        PhotoNav.Children.Add(ActionButton(Strings.T("Clear checks", "Зняти позначки"), () => { foreach (var box in marked.Values) box.IsChecked = false; }));
        Tally.Text = Strings.T(
            $"{s.Count:N0} selected in total  ·  {visible.Length:N0} in view  ·  {s.Blocked:N0} blocked  ·  {s.Unsupported:N0} over limits or unsupported" +
            (s.SkippedAlone > 0 ? $"  ·  {s.SkippedAlone:N0} skipped (only one selected member)" : "") +
            (s.SkippedFew > 0 ? $"  ·  {s.SkippedFew:N0} skipped (fewer than two included people)" : "") +
            (s.StartDate != null ? $"  ·  {s.BeforeStartDate:N0} before {s.StartDate:yyyy-MM-dd} or without a date" : ""),
            $"Усього вибрано: {s.Count:N0}  ·  показано: {visible.Length:N0}  ·  заблоковано: {s.Blocked:N0}  ·  поза межами або не підтримується: {s.Unsupported:N0}" +
            (s.SkippedAlone > 0 ? $"  ·  пропущено (упізнано лише одного учасника): {s.SkippedAlone:N0}" : "") +
            (s.SkippedFew > 0 ? $"  ·  пропущено (менше ніж двоє вибраних людей): {s.SkippedFew:N0}" : "") +
            (s.StartDate != null ? $"  ·  раніше за {s.StartDate:yyyy-MM-dd} або без дати: {s.BeforeStartDate:N0}" : ""));
        Next.IsEnabled = s.Count > 0 || VideosReady;
        Feedback.Text = "";
        foreach (var item in Tags.Children.OfType<CheckBox>()) item.IsChecked = false;
        UpdateTagsAloneWarning();
        Date.SelectedDate = null;
        if (visible.Length == 0) Cards.Children.Add(new TextBlock { Text = Strings.T("No photos match this view. Try All available or change your search.", "Жодне фото не відповідає фільтру. Спробуйте «Усі доступні» або змініть пошук.") });
        foreach (var p in visible.Skip(photoPage * PageSize).Take(PageSize))
        {
            var choice = s.Get(p);
            var card = new StackPanel { Width = 155 };
            var thumbnail = Thumbnail(p, 155);
            thumbnail.MouseLeftButtonDown += (_, e) =>
            {
                if (e.ClickCount == 2) Preview(p);
            };
            card.Children.Add(thumbnail);
            string cardFgKey = choice == null ? "Pine" : "PhotoCardSelectedFg";
            var box = new CheckBox
            {
                Content = new TextBlock { Text = System.IO.Path.GetFileName(p.Relative), Width = 126, TextWrapping = TextWrapping.NoWrap,
                    TextTrimming = TextTrimming.CharacterEllipsis }, ToolTip = p.Relative, Margin = new Thickness(4)
            };
            box.SetResourceReference(Control.ForegroundProperty, cardFgKey);
            marked.Add(p, box);
            card.Children.Add(box);
            var names = choice == null
                ? Strings.T("Not selected", "Не вибрано")
                : choice.Recognize
                    ? Strings.T("✓ Without names", "✓ Без імен")
                    : "✓ " + string.Join(", ", s.Album.Info.Members.Where(m => choice.Members.Contains(m.Id)).Select(m => m.Name));
            card.Children.Add(new TextBlock { Text = names, FontSize = 14, Margin = new Thickness(4, 1, 4, 3) });
            if (s.DateHint(p) is { } stamp)
            {
                var label = new TextBlock { FontSize = 13, Margin = new Thickness(4, 0, 4, 5) };
                ShowDate(label, stamp);
                dateLabels.Add(p, label);
                card.Children.Add(label);
            }
            var cardBorder = new Border
            {
                CornerRadius = new CornerRadius(7),
                Child = card,
                Margin = new Thickness(0, 0, 10, 10)
            };
            cardBorder.SetResourceReference(Border.BackgroundProperty, choice == null ? "PhotoCardBg" : "PhotoCardSelectedBg");
            cardBorder.SetResourceReference(System.Windows.Documents.TextElement.ForegroundProperty, cardFgKey);
            Cards.Children.Add(cardBorder);
        }
    }

    private static void ShowDate(TextBlock label, string stamp)
    {
        label.Text = stamp.Length > 19 ? stamp[..16].Replace('T', ' ') + "\nUTC" + stamp[19..] : stamp[..10];
        label.ToolTip = Strings.T("Used only when the file has no capture date.", "Використовується лише тоді, коли у файлі немає дати зйомки.");
    }

    private void CheckedZoneClick(object sender, RoutedEventArgs e) => ApplyZone(false);
    private void AllZoneClick(object sender, RoutedEventArgs e) => ApplyZone(true);

    private void ApplyZone(bool all)
    {
        if (selection == null || ZonePicker.SelectedItem is not TimeZoneInfo zone) return;
        if (all)
        {
            if (MessageBox.Show(this,
                    Strings.T("Replace all Takeout time zones, including earlier choices on other pages?", "Замінити всі часові пояси Takeout, зокрема попередні вибори на інших сторінках?"),
                    Strings.T("Apply to the whole import", "Застосувати до всього імпорту"), MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes) return;
            selection.SetTimeZone(zone);
        }
        else
        {
            var photos = marked.Where(kv => kv.Value.IsChecked == true && kv.Key.Data.TakenAt != null)
                .Select(kv => kv.Key).ToArray();
            if (photos.Length == 0) { Feedback.Text = Strings.T("Check a photo with a Takeout date first.", "Спочатку позначте фото з датою Takeout."); return; }
            foreach (var photo in photos) selection.SetTimeZone(photo, zone);
        }
        // Leave checkboxes, tags and the optional date field intact.
        foreach (var (photo, label) in dateLabels)
            if (selection.DateHint(photo) is { } stamp) ShowDate(label, stamp);
        Feedback.Text = all
            ? Strings.T("Updated all Takeout times.", "Оновлено час для всіх фото Takeout.")
            : Strings.T("Updated the checked Takeout times.", "Оновлено час для позначених фото Takeout.");
        SaveChoices();
    }

    private void TagClick(object sender, RoutedEventArgs e)
    {
        var members = Tags.Children.OfType<CheckBox>().Where(b => b.IsChecked == true).Select(b => (Member)b.Content).ToArray();
        if (members.Length == 0) { Feedback.Text = Strings.T("Choose who’s in the checked photos.", "Виберіть, хто на позначених фото."); return; }
        DateOnly? date = Date.SelectedDate is DateTime value ? DateOnly.FromDateTime(value) : null;
        int skippedAlone = 0, skippedFew = 0;
        ApplyMarked(p =>
        {
            var outcome = selection!.AssignChecked(p, members, date);
            if (outcome == SelectionOutcome.OnlyAlone) skippedAlone++;
            else if (outcome == SelectionOutcome.NoMatch && selection.Minimum == 2) skippedFew++;
        });
        if (skippedAlone > 0)
        {
            Feedback.Text = Strings.T(
                $"Skipped {skippedAlone:N0}: only one selected 'Only with others' person was tagged. Add another family member or pet to include them.",
                $"Пропущено {skippedAlone:N0}: позначено лише одну людину з правилом «Тільки разом з іншими». Додайте ще когось із родини чи улюбленця.");
        }
        else if (skippedFew > 0)
        {
            Feedback.Text = Strings.T(
                $"Skipped {skippedFew:N0}: you chose at least two people per photo. Tag someone else too, or change the rule on the People page.",
                $"Пропущено {skippedFew:N0}: ви вибрали щонайменше двох людей на фото. Позначте ще когось або змініть правило на сторінці «Люди».");
        }
    }

    private void ShowAloneExamplesClick(object sender, RoutedEventArgs e)
    {
        if (selection == null) return;
        var skipped = selection.AlonePhotos.Concat(selection.FewPhotos).ToArray();
        if (skipped.Length == 0) return;
        var sample = skipped.Take(12).ToArray();
        var panel = new WrapPanel { Margin = new Thickness(14) };
        foreach (var photo in sample)
        {
            var card = new StackPanel { Width = 155, Margin = new Thickness(0, 0, 10, 10) };
            card.Children.Add(Thumbnail(photo, 155));
            card.Children.Add(new TextBlock
            {
                Text = System.IO.Path.GetFileName(photo.Relative),
                ToolTip = photo.Relative,
                FontSize = 13,
                Margin = new Thickness(4, 4, 4, 2),
                TextTrimming = TextTrimming.CharacterEllipsis
            });
            panel.Children.Add(card);
        }
        var view = new Window
        {
            Owner = this,
            Title = Strings.T(
                $"Skipped photos (local preview only · {sample.Length} of {skipped.Length:N0})",
                $"Пропущені фото (лише локальний перегляд · {sample.Length} із {skipped.Length:N0})"),
            Width = Math.Min(820, Width * .85),
            Height = Math.Min(640, Height * .85),
            WindowStartupLocation = WindowStartupLocation.CenterOwner,
            Content = new ScrollViewer { Content = panel, VerticalScrollBarVisibility = ScrollBarVisibility.Auto }
        };
        view.SetResourceReference(Window.BackgroundProperty, "PageBg");
        view.SetResourceReference(Window.ForegroundProperty, "Pine");
        view.ShowDialog();
    }

    private void TagUnlabelledClick(object sender, RoutedEventArgs e)
    {
        if (selection == null || !selection.AllowsUnlabelled) return;
        DateOnly? date = Date.SelectedDate is DateTime value ? DateOnly.FromDateTime(value) : null;
        int skippedLabelled = 0;
        ApplyMarked(p =>
        {
            if (p.Data.People.Length != 0 || (selection.Library.IsTakeout && p.Data.Status is Match.Ambiguous or Match.Invalid))
            {
                skippedLabelled++;
                return;
            }
            selection.AssignUnlabelled(p, date);
        });
        if (skippedLabelled > 0)
        {
            Feedback.Text = Strings.T(
                $"Skipped {skippedLabelled:N0}: photos that already have labels cannot be sent without names.",
                $"Пропущено {skippedLabelled:N0}: фото, які вже мають підписи, не можна надіслати без імен.");
        }
    }

    private void RemoveClick(object sender, RoutedEventArgs e) => ApplyMarked(p => selection!.Remove(p));

    private void ApplyMarked(Action<Photo> apply)
    {
        var items = marked.Where(kv => kv.Value.IsChecked == true).Select(kv => kv.Key).ToArray();
        if (items.Length == 0) { Feedback.Text = Strings.T("Check at least one photo on this page.", "Позначте принаймні одне фото на цій сторінці."); return; }
        foreach (var p in items) apply(p);
        SaveChoices();
        RefreshPhotos(false);
    }

    private void Preview(Photo photo)
    {
        var view = new Window { Owner = this, Title = photo.Relative, Width = Width * .85, Height = Height * .9,
            WindowStartupLocation = WindowStartupLocation.CenterOwner, Background = Brushes.Black };
        view.Content = Thumbnail(photo, Math.Min(view.Width - 35, view.Height - 55));
        view.ShowDialog();
    }

    private Grid Thumbnail(Photo photo, double size)
    {
        var grid = new Grid { Width = size, Height = size * .78 };
        grid.SetResourceReference(Grid.BackgroundProperty, "ThumbBg");
        var placeholder = new TextBlock { Text = Strings.T("Loading…", "Завантаження…"), FontSize = 13, Margin = new Thickness(6),
            VerticalAlignment = VerticalAlignment.Center, TextAlignment = TextAlignment.Center };
        placeholder.SetResourceReference(TextBlock.ForegroundProperty, "Muted");
        grid.Children.Add(placeholder);
        var stop = thumbnails.Token;
        grid.Loaded += async (_, _) =>
        {
            if (grid.Children.Count > 1 || stop.IsCancellationRequested) return;
            try
            {
                await decoders.WaitAsync(stop);
                try
                {
                    if (!grid.IsLoaded) return;
                    var bitmap = await Task.Run<ImageSource>(() =>
                    {
                        if (demo != null) return DemoPictures.Draw(demo.SceneOf(photo));
                        using var stream = photo.Open();
                        var image = new BitmapImage();
                        image.BeginInit();
                        image.CacheOption = BitmapCacheOption.OnLoad;
                        image.DecodePixelWidth = (int)(size * 1.5);
                        image.StreamSource = stream;
                        image.EndInit();
                        image.Freeze();
                        return image;
                    }, stop);
                    if (!grid.IsLoaded || stop.IsCancellationRequested) return;
                    placeholder.Visibility = Visibility.Collapsed;
                    grid.Children.Add(new Image { Source = bitmap, Stretch = Stretch.Uniform });
                }
                finally { decoders.Release(); }
            }
            catch (OperationCanceledException) { }
            catch (ObjectDisposedException) { }
            catch (Exception) { placeholder.Text = Strings.T("Preview unavailable. Check the file or Windows codec.", "Попередній перегляд недоступний. Перевірте файл або кодек Windows."); }
        };
        return grid;
    }
}
