using System.Globalization;
using System.Windows;
using System.Windows.Media;

namespace OurDays.Desktop;

/// The photos of the demo: drawn shapes in memory, no files. Everybody has a colour and a letter, so that a person who tags
/// photos by hand can see who is in the picture.
internal static class DemoPictures
{
    private const double Width = 400, Height = 312, Ground = 214;

    private static readonly (string Shirt, string Hair)[] Looks =
    [
        ("#C8553D", "#5A3A22"), ("#2F6F8F", "#2B2320"), ("#D9A21B", "#8A5A2B"), ("#3F8F5B", "#C98B3C"),
        ("#7A5AA6", "#1F1B1A"), ("#B5487D", "#A34A28"), ("#4C5B6B", "#9A9A94"), ("#8A6D3B", "#3A2A20")
    ];

    /// Safe on any thread: everything is frozen before it is given away.
    public static ImageSource Draw(Demo.Scene scene)
    {
        var group = new DrawingGroup { ClipGeometry = new RectangleGeometry(new Rect(0, 0, Width, Height)) };
        using (var d = group.Open())
        {
            Background(d, scene.Place);
            var people = Demo.People(scene.InPicture);
            double step = Math.Min(92, 340.0 / Math.Max(1, people.Length)), left = Width / 2 - step * (people.Length - 1) / 2;
            for (int i = 0; i < people.Length; i++) Person(d, people[i], left + i * step, i % 2 * 10);
        }
        var image = new DrawingImage(group);
        image.Freeze();
        return image;
    }

    private static Brush Paint(string colour)
    {
        var brush = new SolidColorBrush((Color)ColorConverter.ConvertFromString(colour));
        brush.Freeze();
        return brush;
    }

    private static void Background(DrawingContext d, Demo.Place place)
    {
        var (sky, ground) = place switch
        {
            Demo.Place.Lake => ("#BFE0EC", "#7FA66A"),
            Demo.Place.Garden => ("#D5EBDD", "#83B271"),
            Demo.Place.Snow => ("#C9D8E6", "#F6F9FB"),
            Demo.Place.Party => ("#F3DFC6", "#B98B62"),
            Demo.Place.Beach => ("#A9DCEB", "#EBD6A4"),
            _ => ("#E3DCE8", "#A6A3A8")
        };
        d.DrawRectangle(Paint(sky), null, new Rect(0, 0, Width, Height));
        switch (place)
        {
            case Demo.Place.Lake:
                Hill(d, "#8DB39B", 90, 150);
                Hill(d, "#6F9C86", 300, 130);
                d.DrawRectangle(Paint("#6FB1CC"), null, new Rect(0, 160, Width, 60));
                break;
            case Demo.Place.Garden:
                foreach (double x in new[] { 45.0, 350 })
                {
                    d.DrawRectangle(Paint("#7A5B3E"), null, new Rect(x - 7, 130, 14, 90));
                    d.DrawEllipse(Paint("#5E9A5A"), null, new Point(x, 105), 52, 50);
                }
                break;
            case Demo.Place.Snow:
                Hill(d, "#E9F0F6", 110, 140);
                Hill(d, "#DCE7F0", 310, 160);
                for (int i = 0; i < 26; i++) d.DrawEllipse(Brushes.White, null, new Point(i * 67 % 400, i * 41 % 200), 3.5, 3.5);
                break;
            case Demo.Place.Party:
                string[] flags = ["#C8553D", "#2F6F8F", "#D9A21B", "#3F8F5B"];
                for (int i = 0; i < 10; i++) Triangle(d, flags[i % 4], 10 + i * 40, 22, 28, 32);
                break;
            case Demo.Place.Beach:
                d.DrawRectangle(Paint("#4FA3C4"), null, new Rect(0, 140, Width, 80));
                Triangle(d, "#F7F3E8", 300, 142, 50, -62);
                break;
            default:
                string[] walls = ["#C99A7B", "#8FA3B5", "#D8C08A", "#A98FA0"];
                for (int i = 0; i < 4; i++)
                {
                    double top = 60 + i * 37 % 60;
                    d.DrawRectangle(Paint(walls[i]), null, new Rect(i * 102, top, 94, 220 - top));
                    for (int w = 0; w < 4; w++) d.DrawRectangle(Paint("#FBF3D9"), null, new Rect(i * 102 + 16 + w % 2 * 38, top + 18 + w / 2 * 40, 22, 26));
                }
                break;
        }
        if (place is not (Demo.Place.Party or Demo.Place.Snow)) d.DrawEllipse(Paint("#FBE08A"), null, new Point(340, 48), 24, 24);
        d.DrawRectangle(Paint(ground), null, new Rect(0, Ground, Width, Height - Ground));
    }

    private static void Hill(DrawingContext d, string colour, double x, double size) =>
        d.DrawEllipse(Paint(colour), null, new Point(x, 215), size, size * .75);

    private static void Triangle(DrawingContext d, string colour, double x, double y, double width, double height)
    {
        var shape = new StreamGeometry();
        using (var g = shape.Open())
        {
            g.BeginFigure(new Point(x, y), true, true);
            g.LineTo(new Point(x + width, y), true, false);
            g.LineTo(new Point(x + width / 2, y + height), true, false);
        }
        shape.Freeze();
        d.DrawGeometry(Paint(colour), null, shape);
    }

    private static void Person(DrawingContext d, string name, double x, double lower)
    {
        var (shirt, hair) = Looks[Array.IndexOf(Demo.Names, name)];
        double head = 142 + lower;
        d.DrawRoundedRectangle(Paint(shirt), null, new Rect(x - 36, head + 34, 72, 150), 26, 26);
        d.DrawEllipse(Paint(hair), null, new Point(x, head - 7), 31, 31);
        d.DrawEllipse(Paint("#F0C9A4"), null, new Point(x, head + 2), 26, 27);
        d.DrawEllipse(Paint("#3A2A20"), null, new Point(x - 9, head), 2.8, 3.4);
        d.DrawEllipse(Paint("#3A2A20"), null, new Point(x + 9, head), 2.8, 3.4);
        d.DrawEllipse(Paint("#B4664A"), null, new Point(x, head + 14), 7, 2.6);
        var letter = new FormattedText(name[..1], CultureInfo.InvariantCulture, FlowDirection.LeftToRight,
            new Typeface(new FontFamily("Segoe UI"), FontStyles.Normal, FontWeights.Bold, FontStretches.Normal), 38, Brushes.White, 1);
        d.DrawText(letter, new Point(x - letter.Width / 2, head + 46));
    }
}
