using System.Windows;
using OurDays.Import;

namespace OurDays.Desktop;

/// How the window looks while it shows the demo. What the demo does is in Demo.cs.
public partial class MainWindow
{
    private readonly Demo? demo;
    internal Demo? CurrentDemo => demo;

    // A second window, so that the first one keeps its folder, album and saved import exactly as they are.
    private void TryDemoClick(object sender, RoutedEventArgs e)
    {
        if (active != null || demo != null) return;
        var window = new MainWindow(null, null, new Demo()) { Title = Strings.T("Our Days · Demo", "Our Days · Демо") };
        if (WindowState == WindowState.Normal)
        {
            window.WindowStartupLocation = WindowStartupLocation.Manual;
            (window.Left, window.Top, window.Width, window.Height) = (Left, Top, ActualWidth, ActualHeight);
        }
        else window.WindowState = WindowState;
        window.Closed += (_, _) => { Show(); Activate(); };
        window.Show();
        Hide();
    }

    private void CloseDemoClick(object sender, RoutedEventArgs e) => Close();

    // The first four people go into the album and Taylor stays out, like "Select sample family" on the Mac.
    private void DemoFamilyClick(object sender, RoutedEventArgs e)
    {
        if (demo == null || selection == null || step != 2) return;
        foreach (var rule in selection.Rules.Values)
        {
            rule.Include = selection.Album.Info.Members.FirstOrDefault(member => member.Matches(rule.Label));
            rule.KeepOut = rule.Label == Demo.KeptOut;
            rule.WithOthers = false;
        }
        rulesChanged = true;
        RenderLabels();
        Feedback.Text = Strings.T("Mia, Alex, Sam and Leo are included. Every photo with Taylor stays out.",
            "Mia, Alex, Sam і Leo додано. Усі фото, на яких є Taylor, не потраплять в альбом.");
    }

    private void PrepareDemo()
    {
        TryDemo.Content = Strings.T("Try the demo", "Спробувати демо");
        TryDemoNote.Text = Strings.T("No album yet? Try the demo with invented photos. Nothing is sent or saved.",
            "Ще немає альбому? Спробуйте демо з вигаданими фото. Нічого не надсилається й не зберігається.");
        if (demo == null) return;
        DemoSign.Visibility = Visibility.Visible;
        DemoTitle.Text = Strings.T("Demo · invented photos and people · nothing is sent or saved",
            "Демо · вигадані фото й люди · нічого не надсилається й не зберігається");
        DemoClose.Content = Strings.T("Close the demo", "Закрити демо");
        DemoFamily.Content = Strings.T("Select sample family", "Вибрати родину з прикладу");
        SidebarTitle.Text = Strings.T("Demo", "Демо");
        SidebarNote.Text = Strings.T("Your own photos, albums and saved imports are not touched.",
            "Ваші фото, альбоми й збережені імпорти залишаються без змін.");
        Address.Text = Demo.Album.Address.AbsoluteUri;
        Address.IsReadOnly = true;
        AlbumAddressHeading.Text = Strings.T("The address of the demo album", "Адреса демоальбому");
        AlbumAddressHint.Text = Strings.T("At home, the computer with your album shows its address, and you paste it here. This one is invented.",
            "Удома адресу показує комп’ютер із вашим альбомом, і ви вставляєте її сюди. Ця адреса вигадана.");
    }

    // After every change of the step: the real page first, then what is different in the demo.
    private void ShowDemo()
    {
        TryDemo.Visibility = TryDemoNote.Visibility = step == 0 && demo == null ? Visibility.Visible : Visibility.Collapsed;
        if (demo == null) return;
        bool labels = selection is { Rules.Count: > 0 };
        DemoFamily.Visibility = step == 2 && labels ? Visibility.Visible : Visibility.Collapsed;
        DemoTip.Text = step switch
        {
            0 => Strings.T("Choose either source. An export has names on its photos, and in a folder you add them yourself.",
                "Виберіть будь-яке джерело. В експорті фото мають імена, а в папці ви додаєте їх самі."),
            1 => Strings.T("This is what the app finds in the invented library.", "Ось що програма знаходить у вигаданій медіатеці."),
            2 => labels
                ? Strings.T("Choose who goes into the album. “Select sample family” does it for you.", "Виберіть, кого додати до альбому. «Вибрати родину з прикладу» зробить це за вас.")
                : Strings.T("A folder has no names. Go on, and tag the photos on the next page.", "У папці немає імен. Перейдіть далі й позначте фото на наступній сторінці."),
            3 => Strings.T("The letters are the first letters of the names: M is Mia. Change what you like.", "Літери на фото є першими літерами імен: M означає Mia. Змінюйте, що хочете."),
            _ => finished
                ? Strings.T("At home, the photos would now be in your album.", "Удома ці фото вже були б у вашому альбомі.")
                : Strings.T("The app only counts what an import would do.", "Програма лише порахує, що зробив би імпорт.")
        };
        switch (step)
        {
            case 0:
                Hint.Text = Strings.T("The demo reads no folder on this computer.", "Демо не читає жодної папки на цьому комп’ютері.");
                Next.Content = Strings.T("Use invented photos", "Узяти вигадані фото");
                break;
            case 2:
                Hint.Text = Strings.T("Connected to the invented album.", "Під’єднано до вигаданого альбому.");
                MediaPanel.Visibility = Visibility.Collapsed;
                break;
            case 4:
                Comparison.Visibility = OpenAlbum.Visibility = Visibility.Collapsed;
                Hint.Text = finished
                    ? Strings.T("No photos were sent and no files were created.", "Фото не надіслано, файлів не створено.")
                    : Strings.T("Check the selection before the simulation.", "Перевірте вибране перед моделюванням.");
                Warning.Text = Strings.T("In a real import, the app now sends the chosen originals with their dates, places and names to your home album. Here nothing leaves this PC.",
                    "Під час справжнього імпорту програма надсилає вибрані оригінали з датами, місцями й іменами до вашого домашнього альбому. Тут нічого не залишає цей ПК.");
                Next.Content = finished ? Strings.T("Close the demo", "Закрити демо") : Strings.T("Run simulation", "Змоделювати");
                if (!finished) break;
                Heading.Text = Strings.T("Simulation complete", "Моделювання завершено");
                Restart.Visibility = Visibility.Visible;
                break;
        }
    }
}
