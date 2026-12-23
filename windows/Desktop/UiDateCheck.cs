using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Media;

namespace OurDays.Desktop;

/// A date field shows its date, or the words of an empty field in the language of the app, and never both.
internal static partial class UiSelfCheck
{
    // Every date field that can be seen now.
    private static void VerifyDateFields(Window window)
    {
        window.UpdateLayout();
        foreach (var field in Descendants<DatePicker>(window).Where(field => field.IsVisible))
        {
            var box = Descendants<DatePickerTextBox>(field).Single();
            // The typed or chosen text is drawn by the box itself. Any TextBlock in it is an addition of the template.
            string[] words = [.. Descendants<TextBlock>(box).Where(text => text.IsVisible && text.Text.Length > 0).Select(text => text.Text)];
            string[] expected = box.Text.Length > 0 ? [] : [Strings.Uk ? "Виберіть дату" : "Select a date"];
            Check((field.SelectedDate != null) == (box.Text.Length > 0), $"'{field.Name}' has the date {field.SelectedDate} and the text '{box.Text}'");
            Check(words.SequenceEqual(expected),
                $"'{field.Name}' with the text '{box.Text}' also shows '{string.Join("', '", words)}', expected '{string.Join("', '", expected)}'");
        }
    }

    // Empty, with a date, and empty again. Leaves the field as it was.
    private static async Task VerifyDateField(DatePicker field, MainWindow window)
    {
        Check(field.IsVisible, $"Expected to see '{field.Name}'");
        var before = field.SelectedDate;
        foreach (DateTime? date in new DateTime?[] { null, new DateTime(2026, 10, 4), null, before })
        {
            field.SelectedDate = date;
            await FlushRenderAsync(window);
            VerifyDateFields(window);
        }
    }

    private static IEnumerable<T> Descendants<T>(DependencyObject root) where T : DependencyObject
    {
        for (int i = 0; i < VisualTreeHelper.GetChildrenCount(root); i++)
        {
            var child = VisualTreeHelper.GetChild(root, i);
            if (child is T match) yield return match;
            foreach (var inner in Descendants<T>(child)) yield return inner;
        }
    }
}
