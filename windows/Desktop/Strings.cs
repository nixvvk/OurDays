using System.Globalization;
using System.Windows;
using System.Windows.Controls;

namespace OurDays.Desktop;

internal static class Strings
{
    public static bool Uk => CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "uk";

    public static string T(string en, string uk) => Uk ? uk : en;

    public static string[] StepTitles => Uk
        ? ["Медіатека", "Альбом", "Люди", "Перевірка", "Надсилання"]
        : ["Library", "Album", "People", "Review", "Send"];

    public static string TranslateProblem(string message)
    {
        if (!Uk) return message;
        return message switch
        {
            "Part of this Google Takeout export could not be read. Restore it and scan again. Nothing was sent." =>
                "Частину цього експорту Google Takeout не вдалося прочитати. Відновіть її та скануйте знову. Нічого не надіслано.",
            "Part of this Google Takeout export cannot be read now. Restore the missing parts or access, then scan again. Nothing was sent." =>
                "Частина цього експорту Google Takeout зараз не читається. Відновіть відсутні частини або доступ і скануйте знову. Нічого не надіслано.",
            "Part of this Google Takeout export could not be read. Restore it and scan again before choosing photos." =>
                "Частину цього експорту Google Takeout не вдалося прочитати. Відновіть її та скануйте знову, перш ніж вибирати фото.",
            "Enter the album address with https:// and no path or sign-in details." =>
                "Введіть адресу альбому з https:// без шляху й даних входу.",
            "HTTP requires a private IPv4 address or loopback. Use HTTPS for a host name." =>
                "HTTP дозволено лише для приватної IPv4-адреси або локального комп’ютера. Для доменного імені використовуйте HTTPS.",
            "The album redirected the request. Enter the final address directly." =>
                "Альбом перенаправив запит. Введіть кінцеву адресу напряму.",
            "The photo upload timed out. Check your connection and choose Resume to continue this batch." =>
                "Час завантаження фото вичерпано. Перевірте з’єднання й натисніть «Продовжити імпорт».",
            "The album took too long to reply. Check your connection and try again." =>
                "Альбом надто довго відповідає. Перевірте з’єднання й спробуйте ще раз.",
            "Unexpected response from the album. Check its address and import version." =>
                "Несподівана відповідь від альбому. Перевірте адресу й версію імпорту.",
            "Connect to an Our Days v2 album." =>
                "Під’єднайтеся до альбому Our Days версії 2.",
            "Connect to an Our Days v2 album with at least one family member." =>
                "Під’єднайтеся до альбому Our Days версії 2 з принаймні одним членом сім’ї.",
            "Uploads are unavailable. Check album indexing, original storage and upload settings." =>
                "Завантаження недоступне. Перевірте індексацію альбому, сховище оригіналів і налаштування завантаження.",
            "The album or its members changed. Reconnect and review your choices." =>
                "Альбом або список членів сім’ї змінилися. Під’єднайтеся знову й перевірте вибір.",
            "The current batch has changed. Retry to check the album again." =>
                "Поточна партія змінилася. Повторіть спробу, щоб знову перевірити альбом.",
            "Checks are taking longer than expected. Retry later." =>
                "Перевірка триває довше, ніж очікувалося. Спробуйте продовжити пізніше.",
            "Connection to the album was lost. Check the network and that the album is running, then choose Resume import." =>
                "З’єднання з альбомом перервалося. Перевірте мережу й чи працює альбом, а потім натисніть «Продовжити імпорт».",
            "The chosen photo folder is no longer available. Reconnect the drive or check the folder, then choose Resume import." =>
                "Вибрана папка з фото більше недоступна. Під’єднайте диск або перевірте папку, а потім натисніть «Продовжити імпорт».",
            "Choose a local folder on this PC." =>
                "Виберіть локальну папку на цьому ПК.",
            "Choose an available local folder, outside cloud sync and links." =>
                "Виберіть доступну локальну папку поза хмарною синхронізацією й посиланнями.",
            "This folder is unavailable. Check access and try again." =>
                "Ця папка недоступна. Перевірте права доступу й спробуйте ще раз.",
            "Files or labels changed. Choose the folder again and review the new selection." =>
                "Файли або підписи змінилися. Виберіть папку ще раз і перевірте новий вибір.",
            "This photo is excluded." =>
                "Це фото виключено правилом «Не додавати».",
            "Choose at least one family member or pet." =>
                "Виберіть принаймні одного члена сім’ї або домашнього улюбленця.",
            "Check the selected photos and exclusions again." =>
                "Перевірте вибрані фото й винятки ще раз.",
            "Give every label for the same person the same rule before sending." =>
                "Виберіть однакове правило для всіх підписів однієї людини перед надсиланням.",
            "Saved import state could not be read. Review your choices again." =>
                "Не вдалося прочитати збережений стан імпорту. Перевірте вибір ще раз.",
            "Saved import state has an unsupported version. Review your choices again." =>
                "Збережений стан імпорту має непідтримувану версію. Перевірте вибір ще раз.",
            "Saved import state belongs to a different album address." =>
                "Збережений стан імпорту належить іншій адресі альбому.",
            "The local import key is incomplete." =>
                "Локальний ключ імпорту пошкоджений або неповний.",
            "Enter a four-digit year, or choose Year unknown." =>
                "Введіть чотиризначний рік або виберіть «Рік невідомий».",
            "This album does not support importing scans of old photos yet. Update the album service first." =>
                "Цей альбом ще не підтримує імпорт сканів старих фото. Спочатку оновіть сервіс альбому.",
            "Choose at least one Google Takeout ZIP archive." =>
                "Виберіть принаймні один архів ZIP із Google Takeout.",
            "The archived photo exceeds the safety size limit." =>
                "Фото в архіві перевищує безпечне обмеження розміру.",
            "Could not read this photo from the archive. Check the ZIP file and try again." =>
                "Не вдалося прочитати це фото з архіву. Перевірте файл ZIP і спробуйте ще раз.",
            "The Google Takeout metadata files exceed the 256 MB memory safety limit. Split the export into smaller folders and try again." =>
                "Файли метаданих Google Takeout перевищують безпечне обмеження пам’яті 256 МБ. Розділіть експорт на менші папки й спробуйте ще раз.",
            "Exact comparison by photo checksum requires an HTTPS album connection." =>
                "Точне порівняння за контрольною сумою фото потребує з’єднання HTTPS з альбомом.",
            "Administrator sign-in failed. Check your name and password." =>
                "Не вдалося ввійти як адміністратор. Перевірте ім’я та пароль.",
            "Exact comparison by photo checksum is unavailable on this album connection. The exact number of matches before sending is unknown." =>
                "Точне порівняння за контрольною сумою фото недоступне на цьому з’єднанні. Точне число збігів до надсилання невідоме.",
            "Update the album server to import photos without names. No photos sent." =>
                "Спочатку оновіть сервер альбому для імпорту без імен. Фото не надіслано.",
            "This album cannot apply “At least two” to photos and videos without names. Update the album, or choose “At least one”. Nothing was sent." =>
                "Цей альбом не може застосувати правило «Принаймні дві» до фото й відео без імен. Оновіть альбом або виберіть «Принаймні одна». Нічого не надіслано.",
            "Adding family members requires an HTTPS album connection." =>
                "Додавання членів сім’ї потребує з’єднання HTTPS з альбомом.",
            "This album does not support adding family members from the import app yet." =>
                "Цей альбом ще не підтримує додавання членів сім’ї з програми імпорту.",
            "Enter at least one family member or pet to add." =>
                "Введіть принаймні одного члена сім’ї або улюбленця.",
            "An album can have up to 40 members." =>
                "В альбомі може бути щонайбільше 40 учасників.",
            "Each new member needs a unique name of up to 40 characters without commas or < >." =>
                "Кожен новий учасник потребує унікального імені до 40 символів без ком і < >.",
            "Each new member in one request must be distinct." =>
                "Усі нові учасники в одному запиті мають бути різними.",
            "Only photos without labels can be sent without names." =>
                "Без імен можна надсилати лише фото без підписів.",
            "Photos were added, but some background checks need attention on the album’s admin page." =>
                "Фото додано, але деякі фонові перевірки потребують уваги на сторінці адміністратора альбому.",
            "The album needs attention. Check Imports in the admin activity log before sending again." =>
                "Потрібна увага адміністратора. Перевірте імпорти в журналі дій перед повторним надсиланням.",
            _ when message.StartsWith("The album needs attention. Check Imports in the admin activity log before sending again.", StringComparison.Ordinal) =>
                "Потрібна увага адміністратора. Перевірте імпорти в журналі дій перед повторним надсиланням."
                + message["The album needs attention. Check Imports in the admin activity log before sending again.".Length..],
            "The album’s HTTPS certificate could not be verified." =>
                "Не вдалося перевірити HTTPS-сертифікат альбому.",
            "Connection to the album was lost. Check the network and try the code again." =>
                "З’єднання з альбомом перервалося. Перевірте мережу й спробуйте ввести код ще раз.",
            "The album did not finish checking the code. Try the code again." =>
                "Альбом не встиг перевірити код. Спробуйте ввести код ще раз.",
            "The album changed while connecting. Try again." =>
                "Альбом змінився під час під’єднання. Спробуйте ще раз.",
            _ => message
        };
    }

    public static string TranslateProgress(string message)
    {
        if (!Uk) return message;
        if (message.StartsWith("Connection interrupted — retrying ", StringComparison.Ordinal))
            return "З’єднання перервалося — повторна спроба" + message["Connection interrupted — retrying".Length..].Replace(" of ", " із ");
        if (message.StartsWith("Sending photo ", StringComparison.Ordinal))
            return "Надсилаємо фото " + message["Sending photo ".Length..].Replace(" of ", " із ");
        if (message.StartsWith("Resuming batch · photo ", StringComparison.Ordinal))
            return "Продовжуємо партію · фото " + message["Resuming batch · photo ".Length..].Replace(" of ", " із ");
        if (message.StartsWith("Album checking resumed batch · ", StringComparison.Ordinal))
            return "Альбом перевіряє відновлену партію · " + message["Album checking resumed batch · ".Length..].Replace(" photos", " фото");
        if (message.StartsWith("Album checking photos · ", StringComparison.Ordinal))
            return "Альбом перевіряє фото · " + message["Album checking photos · ".Length..].Replace(" of ", " із ");
        if (message.StartsWith("Handing batch ", StringComparison.Ordinal))
            return "Передаємо партію " + message["Handing batch ".Length..].Replace(" of ", " із ").Replace(" to the album queue…", " у чергу альбому…");
        if (message.StartsWith("The album is processing your photos · ", StringComparison.Ordinal))
            return "Альбом опрацьовує ваші фото · " + message["The album is processing your photos · ".Length..].Replace(" of ", " із ");
        if (message.StartsWith("Organizing your photos", StringComparison.Ordinal))
            return "Упорядковуємо ваші фото" + message["Organizing your photos".Length..]
                .Replace("Documents and screenshots", "Документи й знімки екрана")
                .Replace("Privacy", "Приватність")
                .Replace("Face recognition", "Розпізнавання облич")
                .Replace("Similar photos", "Схожі фото")
                .Replace("Event covers", "Обкладинки подій");
        return message switch
        {
            "Checking the folder for changes…" => "Перевіряємо папку на зміни…",
            "Checking the export for missing parts…" => "Перевіряємо, чи не бракує частин експорту…",
            "Checking for earlier imports…" => "Перевіряємо попередні імпорти…",
            "Computing local photo checksums…" => "Обчислюємо локальні контрольні суми фото…",
            "Comparing checksums with the album…" => "Порівнюємо контрольні суми з альбомом…",
            "Adding family members to the album…" => "Додаємо членів сім’ї в альбом…",
            "The album’s HTTPS certificate could not be verified." =>
                "Не вдалося перевірити HTTPS-сертифікат альбому.",
            "Connection to the album was lost. Check the network and try the code again." =>
                "З’єднання з альбомом перервалося. Перевірте мережу й спробуйте ввести код ще раз.",
            "The album did not finish checking the code. Try the code again." =>
                "Альбом не встиг перевірити код. Спробуйте ввести код ще раз.",
            "The album changed while connecting. Try again." =>
                "Альбом змінився під час під’єднання. Спробуйте ще раз.",
            _ => message
        };
    }

    public static void ApplyStaticText(MainWindow w)
    {
        if (!Uk) return;
        w.SidebarTitle.Text = "Приватний перегляд";
        w.SidebarNote.Text = "Фото залишаються на цьому ПК, доки ви не натиснете «Надіслати».";
        w.Restart.Content = "Почати спочатку";
        w.Back.Content = "Назад";
        w.Stop.Content = "Зупинити";
        w.Google.Content = "Google Photos Takeout";
        w.GoogleDesc.Text = "Залиште всі частини архіву ZIP в одній папці (або розпакуйте їх разом). Програма читає частини ZIP напряму й поєднує дати, місця, позначки та людей між частинами.";
        w.FolderRadio.Content = "Папка з фото на цьому ПК";
        w.FolderDesc.Text = "Перегляньте фото в папці та підпапках. Виберіть знімки й позначте членів сім’ї чи улюбленців вручну.";
        w.SourceTryHeading.Text = "Спочатку спробуйте невелику папку";
        w.SourceTryNote1.Text = "Тут можна перевірити сканування без під’єднання. Щоб поділитися фото пізніше, знадобиться адреса комп’ютера з домашнім альбомом.";
        w.SourceTryNote2.Text = "Використовуйте локальну копію поза хмарною синхронізацією. Посилання, офлайн-файли, приховані файли й типові знімки екрана пропускаються. Перевірте особисті фото самостійно.";
        w.SourceFormats.Text = "JPEG, PNG, HEIC, HEIF і WebP · Сканувати можна без альбому.";
        w.CopyCountsButton.Content = "Скопіювати лише підсумки";
        w.ScansUpdateHint.Text = "Оновіть альбом, щоб імпортувати скани старих фото.";
        w.ScansCheck.Content = "Це скани старих фото?";
        w.ScansHint.Text = "Ігнорувати дати у файлах і вказати один рік для цієї папки або «Рік невідомий».";
        w.ScansUnknownCheck.Content = "Рік невідомий";
        w.ScansYearLabel.Text = "Рік для цієї папки";
        w.AlbumAddressHeading.Text = "Адреса вашого домашнього альбому";
        w.Address.ToolTip = "Вставте повну адресу разом із портом, якщо він указаний.";
        w.AlbumAddressHint.Text = "Вставте адресу, яку показує комп’ютер із вашим альбомом. Під’єднання лише зчитує імена й обмеження. Фото ще не надсилаються.";
        w.AlbumHttpWarning.Text = "Краще використовувати HTTPS. Локальна адреса HTTP передає фото й координати мережею без шифрування.";
        w.IncludeAllLabels.Content = "Додати всіх";
        w.LabelSearch.ToolTip = "Пошук підписів Google";
        w.SenderLabel.Text = "Хто надсилає ці фото?";
        w.SenderHint.Text = "Видно лише адміністраторам для цього імпорту. Запам’ятовується для цього альбому й змінюється будь-коли.";
        w.UseStartDate.Content = "Лише фото, зняті не раніше";
        w.FilterAllItem.Content = "Усі доступні";
        w.FilterSelectedItem.Content = "Лише вибрані";
        w.FilterUnselectedItem.Content = "Не вибрані";
        w.Search.ToolTip = "Назва файлу або папки";
        w.SearchButton.Content = "Пошук";
        w.MissingDateLabel.Text = "Відсутня дата";
        w.ApplyCheckedButton.Content = "Застосувати до позначених";
        w.ApplyUnlabelledButton.Content = "Надіслати позначені без імен";
        w.RemoveCheckedButton.Content = "Зняти позначені";
        w.MediaLabel.Text = "Що імпортувати";
        w.MediaPhotosItem.Content = "Лише фото";
        w.MediaVideosItem.Content = "Лише відео";
        w.MediaBothItem.Content = "Фото й відео";
        w.MinimumLabel.Text = "Скільки вибраних людей має бути на фото";
        w.MinimumOneItem.Content = "Принаймні одна";
        w.MinimumTwoItem.Content = "Принаймні дві";
        w.UnlabelledUpdateHint.Text = "Оновіть альбом, щоб додати фото без імен.";
        w.IncludeUnlabelledCheck.Content = "Додати фото без імен";
        w.UnlabelledHint.Text = "Альбом перевірить ці фото приватно. Підтверджене ім’я або перевірений збіг обличчя додасть їх до альбому; решта чекатимуть у розділі «Розібрати імпорт».";
        w.CreateMemberExpander.Header = "Додати члена сім’ї або улюбленця в альбом";
        w.GroupFamilyItem.Content = "Сім’я";
        w.GroupRelativesItem.Content = "Родичі";
        w.GroupFriendsItem.Content = "Друзі";
        w.GroupPetsItem.Content = "Тварини";
        w.CreateMemberButton.Content = "Додати учасника";
        w.CreateMemberHint.Text = "Використовує одноразовий вхід адміністратора через HTTPS і виходить до надсилання фото.";
        w.TagsHelp.Text = "Позначки замінюють попередній вибір. Необов’язкова дата підставляється опівдні, лише якщо дати немає ні у файлі, ні в Takeout.";
        w.ZoneTools.Header = "Дати й часові пояси Takeout";
        w.ZoneHelp.Text = "Альбом насамперед бере дату з самого фото. Час із Takeout спершу береться в часовому поясі цього ПК. Для подорожей виберіть місце зйомки.";
        w.ZoneCheckedButton.Content = "Задати пояс для позначених";
        w.ZoneAllButton.Content = "Задати пояс для всіх";
        w.MemberRulesHeading.Text = "Тільки разом з іншими";
        w.MemberRulesHint.Text = "Позначте людей, чиї фото надсилаються лише тоді, коли на них позначено ще когось із родини чи улюбленця.";
        w.ShowAloneExamples.Content = "Показати приклади";
        w.OpenAlbum.Content = "Відкрити альбом";
    }
}
