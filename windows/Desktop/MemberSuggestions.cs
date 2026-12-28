using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using OurDays.Import;

namespace OurDays.Desktop;

public partial class MainWindow
{
    private readonly Dictionary<string, string> suggestedLabels = new(StringComparer.Ordinal);
    private (string SourceKey, string? AlbumId, long? Generation)? suggestedTarget;

    private static string SuggestionGroupKey(int selectedIndex) => selectedIndex switch
    {
        2 => "pets",
        1 => "relatives",
        _ => "family"
    };

    private void SuggestionPanelExpanded(object sender, RoutedEventArgs e)
    {
        if (selection == null) return;
        var current = selection;
        var album = current.Album;
        var targetKey = (LastImport.SourceKey(current.Library.Source, current.Library.Root), album.Info.AlbumId, album.Info.Generation);
        if (suggestedTarget != targetKey)
        {
            suggestedLabels.Clear();
            suggestedTarget = targetKey;
        }
        SuggestionList.Children.Clear();
        SuggestionList.Children.Add(new TextBlock
        {
            Text = Strings.T("Only checked names and groups go to the administrator over unencrypted HTTP. This replaces any waiting list. No photos or password are sent.",
                "Адміністратор отримає лише позначені імена й групи через незашифрований HTTP. Список замінить попередній. Фото й пароль не надсилаються."),
            TextWrapping = TextWrapping.Wrap
        });
        var rows = new List<(LabelRule Rule, CheckBox Box, ComboBox Group)>();
        foreach (var rule in current.Rules.Values)
        {
            if (rule.KeepOut || rule.Include != null || album.Info.Members.Any(m => m.Matches(rule.Label))) continue;
            var panel = new DockPanel();
            var group = new ComboBox
            {
                ItemsSource = new[] { "family", "relatives", "pets" }.Select(GroupDisplayName).ToArray(),
                SelectedIndex = suggestedLabels.TryGetValue(rule.Label, out var sentGroup)
                    ? sentGroup switch { "pets" => 2, "relatives" => 1, _ => 0 }
                    : 0,
                Width = 180
            };
            AutomationProperties.SetName(group, Strings.T("Group for ", "Група для ") + rule.Label);
            DockPanel.SetDock(group, Dock.Right);
            panel.Children.Add(group);
            var box = new CheckBox
            {
                Content = rule.Label,
                IsChecked = suggestedLabels.ContainsKey(rule.Label),
                VerticalAlignment = VerticalAlignment.Center
            };
            panel.Children.Add(box);
            rows.Add((rule, box, group));
            SuggestionList.Children.Add(panel);
        }
        var actions = new WrapPanel();
        var all = new Button { Content = Strings.T("Select all", "Вибрати всіх") };
        all.Click += (_, _) => { foreach (var row in rows) row.Box.IsChecked = true; };
        var submit = new Button { Content = Strings.T("Send names for approval", "Надіслати імена на схвалення") };
        var refresh = new Button { Content = Strings.T("Refresh members", "Оновити учасників") };
        actions.Children.Add(all);
        actions.Children.Add(submit);
        actions.Children.Add(refresh);
        SuggestionList.Children.Add(actions);
        submit.Click += (_, _) => Run(false);
        refresh.Click += (_, _) => Run(true);

        async void Run(bool reload)
        {
            if (active != null || step != 2 || selection != current) return;
            using var operation = new CancellationTokenSource();
            active = operation;
            Pages.IsEnabled = Restart.IsEnabled = Back.IsEnabled = Next.IsEnabled = false;
            Stop.Visibility = Spinner.Visibility = Visibility.Visible;
            try
            {
                if (!reload)
                {
                    var chosen = rows.Where(r => r.Box.IsChecked == true && !r.Rule.KeepOut && r.Rule.Include == null).ToArray();
                    if (chosen.Length == 0 || chosen.Length + album.Info.Members.Length > 40)
                    {
                        Feedback.Text = Strings.T("Select names. The album can have up to 40 members.",
                            "Виберіть імена. В альбомі може бути до 40 учасників.");
                        return;
                    }
                    var entries = chosen.Select(r => NewMemberProposal.Create(r.Rule.Label,
                        r.Group.SelectedIndex == 2 ? "pet" : "person",
                        SuggestionGroupKey(r.Group.SelectedIndex),
                        current.Library.LibraryId(ProfileKey()), r.Rule.Label)).ToArray();
                    await plainClient.SuggestMembers(album, entries, operation.Token);
                    suggestedTarget = targetKey;
                    suggestedLabels.Clear();
                    foreach (var row in chosen)
                        suggestedLabels[row.Rule.Label] = SuggestionGroupKey(row.Group.SelectedIndex);
                    Feedback.Text = Strings.T("List sent. Refresh members after approval in Admin → Family.",
                        "Список надіслано. Оновіть учасників після схвалення в розділі «Керування → Родина».");
                    return;
                }
                var fresh = await plainClient.Connect(album.Address.AbsoluteUri, operation.Token);
                if (fresh.Info.AlbumId != album.Info.AlbumId || fresh.Info.Generation != album.Info.Generation)
                    throw new ImportProblem("Album changed");
                var saved = store.Load(fresh.Address, fresh.Info.AlbumId, fresh.Info.Generation);
                selection = current.WithUpdatedAlbum(fresh, saved);
                if (suggestedTarget == targetKey)
                {
                    foreach (var rule in selection.Rules.Values.Where(r => !r.KeepOut && r.Include == null))
                    {
                        if (!suggestedLabels.TryGetValue(rule.Label, out var sentGroup)) continue;
                        var row = rows.FirstOrDefault(r => string.Equals(r.Rule.Label, rule.Label, StringComparison.Ordinal));
                        if (row.Box == null || row.Box.IsChecked != true || SuggestionGroupKey(row.Group.SelectedIndex) != sentGroup)
                            continue;
                        var matches = fresh.Info.Members.Where(m => m.Matches(rule.Label)).ToArray();
                        if (matches.Length != 1 || album.Info.Members.Any(m => m.Id == matches[0].Id)) continue;
                        rule.Include = matches[0];
                        suggestedLabels.Remove(rule.Label);
                        rulesChanged = true;
                    }
                }
                SuggestionPanel.IsExpanded = false;
                SyncSenderControls();
                SyncPetsControl();
                BuildTags();
                SaveChoices();
                ShowStep(2);
            }
            catch (Exception)
            {
                Feedback.Text = operation.IsCancellationRequested ? Strings.T("Stopped.", "Зупинено.") :
                    Strings.T("Check the album address and names, then try again.",
                              "Перевірте адресу альбому та імена й повторіть спробу.");
            }
            finally
            {
                active = null;
                Pages.IsEnabled = Restart.IsEnabled = Back.IsEnabled = true;
                Next.IsEnabled = selection?.ConflictingRuleMembers().Length == 0;
                Stop.Visibility = Spinner.Visibility = Visibility.Collapsed;
            }
        }
    }
}
