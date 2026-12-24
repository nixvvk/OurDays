using System.Windows;
using System.Windows.Controls;
using OurDays.Import;

namespace OurDays.Desktop;

// How many included people each photo needs. The words are those of the Mac app.
public partial class MainWindow
{
    private bool syncingMinimum;

    private void SyncMinimumControls()
    {
        syncingMinimum = true;
        try
        {
            MinimumPicker.SelectedIndex = (selection?.Minimum ?? 1) - 1;
            UpdateMinimumNotes();
        }
        finally { syncingMinimum = false; }
    }

    private void MinimumPicked(object sender, SelectionChangedEventArgs e)
    {
        if (syncingMinimum || selection == null || MinimumPicker.SelectedIndex < 0) return;
        selection.SetMinimum(MinimumPicker.SelectedIndex + 1);
        rulesChanged = true;
        if (selection.Rules.Count == 0) selection.ReapplyWithOthersToChoices();
        UpdateMinimumNotes();
        SaveChoices();
    }

    private void UpdateMinimumNotes()
    {
        UpdateVideoNotes();
        bool two = selection?.Minimum == 2;
        MinimumHint.Text = Strings.T(
            "Two different people, or one person and an included pet. This already applies “Only with others” to everyone.",
            "Дві різні людини або одна людина й доданий улюбленець. Це вже застосовує «Тільки разом з іншими» до всіх.");
        MinimumHint.Visibility = two ? Visibility.Visible : Visibility.Collapsed;
        bool unnamed = two && selection!.IncludeUnlabelled;
        MinimumWarning.Text = !unnamed ? "" : selection!.AllowsUnlabelled
            ? Strings.T(
                "The album applies “At least two” to photos without names after recognition. The rest wait in Sort imports.",
                "Альбом застосує «Принаймні дві» до фото без імен після розпізнавання. Решта чекатимуть у розділі «Розібрати імпорт».")
            : Strings.T(
                "This album can’t apply “At least two” to photos without names yet, so they won’t be sent.",
                "Цей альбом поки не підтримує правило «Принаймні дві» для фото без імен, тому їх не буде надіслано.");
        MinimumWarning.Visibility = unnamed ? Visibility.Visible : Visibility.Collapsed;
    }

    // Why the tags that are checked now would not send a photo, or nothing.
    private string TagsProblem(Member[] members) => selection!.EvaluateManualMembers(members) switch
    {
        SelectionOutcome.OnlyAlone => Strings.T(
            "Only one 'Only with others' person is selected — nothing from these photos will be sent unless another family member or pet is also tagged.",
            "Позначено лише одну людину з правилом «Тільки разом з іншими» — із цих фото нічого не буде надіслано, доки поруч не позначено ще когось із родини чи улюбленця."),
        SelectionOutcome.NoMatch when selection.Minimum == 2 => Strings.T(
            "You chose at least two people per photo. These photos will not be sent until someone else is also tagged.",
            "Ви вибрали щонайменше двох людей на фото. Ці фото не буде надіслано, доки не позначено ще когось."),
        _ => ""
    };

    private string LeftOutReport()
    {
        var lines = new List<string>();
        if (selection!.SkippedAlone > 0)
        {
            var names = selection.AloneOnlyMemberNames();
            string who = names.Length > 0 ? $" ({string.Join(", ", names)})" : "";
            lines.Add(Strings.T(
                $"Skipped {selection.SkippedAlone:N0}: only one selected member recognised{who}. Check skipped photos on this PC.",
                $"Пропущено {selection.SkippedAlone:N0}: упізнано лише одного вибраного учасника{who}. Перевірте пропущені фото на цьому ПК."));
        }
        if (selection.SkippedFew > 0)
            lines.Add(Strings.T(
                $"Skipped {selection.SkippedFew:N0}: fewer than two included people.",
                $"Пропущено {selection.SkippedFew:N0}: менше ніж двоє вибраних людей."));
        if (selection.UnlabelledHeldBack > 0)
            lines.Add(Strings.T(
                $"Not sent, without names: {selection.UnlabelledHeldBack:N0}. This album can’t apply “At least two” to them yet.",
                $"Без імен, не надсилаємо: {selection.UnlabelledHeldBack:N0}. Альбом поки не може застосувати до них правило «Принаймні дві»."));
        return string.Join("\n", lines);
    }
}
