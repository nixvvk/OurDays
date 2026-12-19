using System.Windows;
using System.Windows.Media;
using Microsoft.Win32;

namespace OurDays.Desktop;

public static class Theme
{
    private static readonly (string Key, string LightHex, string DarkHex)[] Tokens =
    [
        ("PageBg", "#FDFBF5", "#101614"),
        ("SidebarBg", "#163B35", "#14221E"),
        ("SidebarFg", "#FFFFFF", "#F4F7F4"),
        ("SidebarNoteFg", "#C3D7D1", "#B9CEC7"),
        ("SidebarActiveBg", "#36564F", "#26433B"),
        ("SidebarActiveFg", "#FFFFFF", "#F4F7F4"),
        ("Pine", "#163B35", "#EFF3EE"),
        ("Teal", "#086C5D", "#1E7B69"),
        ("PrimaryFg", "#FFFFFF", "#FFFFFF"),
        ("Muted", "#45625F", "#A9BCB5"),
        ("StepLabelFg", "#9E401E", "#E8A178"),
        ("FeedbackFg", "#983411", "#F2A488"),
        ("LineBrush", "#D1DCD6", "#2E3E38"),
        ("ButtonBg", "#FFFFFF", "#1E2B26"),
        ("ButtonFg", "#163B35", "#EFF3EE"),
        ("ButtonBorder", "#300C4940", "#425A51"),
        ("FocusRing", "#B3641C", "#F0C36A"),
        ("InputBg", "#FFFFFF", "#18231F"),
        ("InputBorder", "#88A69D", "#455E55"),
        ("SourceCardBg", "#EEF4ED", "#18231F"),
        ("SummaryPanelBg", "#EDF3EE", "#192420"),
        ("CardPanelBg", "#EAF2ED", "#192420"),
        ("HandoffBg", "#E4F2EE", "#172A25"),
        ("HandoffTitleFg", "#1F564B", "#8FD8C6"),
        ("WarnBg", "#FFF1DF", "#2E2216"),
        ("WarnFg", "#793C1B", "#F3C69F"),
        ("NoticeBg", "#F9EBE1", "#2F1F18"),
        ("NoticeFg", "#883913", "#F4B699"),
        ("PhotoCardBg", "#FFFFFF", "#1A2521"),
        ("PhotoCardSelectedBg", "#DAEDE4", "#243D34"),
        ("PhotoCardSelectedFg", "#163B35", "#EFF3EE"),
        ("ThumbBg", "#F5F5F5", "#22302A"),
        ("DangerStageFg", "#8B0000", "#F49B8E"),
    ];

    private static readonly ResourceKey[] SystemOverrideKeys =
    [
        SystemColors.WindowBrushKey,
        SystemColors.WindowTextBrushKey,
        SystemColors.ControlBrushKey,
        SystemColors.ControlTextBrushKey,
        SystemColors.HighlightBrushKey,
        SystemColors.HighlightTextBrushKey,
        SystemColors.InactiveSelectionHighlightBrushKey,
        SystemColors.InactiveSelectionHighlightTextBrushKey,
    ];

    public static bool IsHighContrast()
    {
        string? env = Environment.GetEnvironmentVariable("OURDAYS_WINDOWS_THEME");
        if (string.Equals(env, "high-contrast", StringComparison.OrdinalIgnoreCase)) return true;
        if (string.Equals(env, "dark", StringComparison.OrdinalIgnoreCase)
            || string.Equals(env, "light", StringComparison.OrdinalIgnoreCase)) return false;
        return SystemParameters.HighContrast;
    }

    public static bool SystemPrefersDark()
    {
        string? env = Environment.GetEnvironmentVariable("OURDAYS_WINDOWS_THEME");
        if (string.Equals(env, "dark", StringComparison.OrdinalIgnoreCase)) return true;
        if (string.Equals(env, "light", StringComparison.OrdinalIgnoreCase)) return false;
        if (IsHighContrast()) return false;
        try
        {
            using var key = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize");
            if (key?.GetValue("AppsUseLightTheme") is int useLight)
                return useLight == 0;
        }
        catch
        {
            // Fall back to Light palette if registry access is unavailable.
        }
        return false;
    }

    public static void ClearSystemOverrides(ResourceDictionary resources)
    {
        foreach (var sysKey in SystemOverrideKeys)
            resources.Remove(sysKey);
    }

    public static void Sync(ResourceDictionary resources, bool? forceHighContrast = null)
    {
        if (forceHighContrast ?? IsHighContrast())
        {
            // Under High Contrast, never apply custom palettes or override SystemColors keys;
            // route app token keys straight to the live system brushes so the OS theme wins.
            ClearSystemOverrides(resources);
            resources["PageBg"] = SystemColors.WindowBrush;
            resources["SidebarBg"] = SystemColors.WindowBrush;
            resources["SidebarFg"] = SystemColors.WindowTextBrush;
            resources["SidebarNoteFg"] = SystemColors.WindowTextBrush;
            resources["SidebarActiveBg"] = SystemColors.HighlightBrush;
            resources["SidebarActiveFg"] = SystemColors.HighlightTextBrush;
            resources["Pine"] = SystemColors.WindowTextBrush;
            resources["Teal"] = SystemColors.HighlightBrush;
            resources["PrimaryFg"] = SystemColors.HighlightTextBrush;
            resources["Muted"] = SystemColors.WindowTextBrush;
            resources["StepLabelFg"] = SystemColors.WindowTextBrush;
            resources["FeedbackFg"] = SystemColors.WindowTextBrush;
            resources["LineBrush"] = SystemColors.ActiveBorderBrush;
            resources["ButtonBg"] = SystemColors.ControlBrush;
            resources["ButtonFg"] = SystemColors.ControlTextBrush;
            resources["ButtonBorder"] = SystemColors.ActiveBorderBrush;
            resources["FocusRing"] = SystemColors.HighlightBrush;
            resources["InputBg"] = SystemColors.WindowBrush;
            resources["InputBorder"] = SystemColors.ActiveBorderBrush;
            resources["SourceCardBg"] = SystemColors.WindowBrush;
            resources["SummaryPanelBg"] = SystemColors.WindowBrush;
            resources["CardPanelBg"] = SystemColors.WindowBrush;
            resources["HandoffBg"] = SystemColors.WindowBrush;
            resources["HandoffTitleFg"] = SystemColors.WindowTextBrush;
            resources["WarnBg"] = SystemColors.WindowBrush;
            resources["WarnFg"] = SystemColors.WindowTextBrush;
            resources["NoticeBg"] = SystemColors.WindowBrush;
            resources["NoticeFg"] = SystemColors.WindowTextBrush;
            resources["PhotoCardBg"] = SystemColors.WindowBrush;
            resources["PhotoCardSelectedBg"] = SystemColors.HighlightBrush;
            resources["PhotoCardSelectedFg"] = SystemColors.HighlightTextBrush;
            resources["ThumbBg"] = SystemColors.ControlBrush;
            resources["DangerStageFg"] = SystemColors.WindowTextBrush;
            return;
        }
        Apply(resources, SystemPrefersDark());
    }

    public static void Apply(ResourceDictionary resources, bool dark)
    {
        foreach (var (key, lightHex, darkHex) in Tokens)
        {
            var color = (Color)ColorConverter.ConvertFromString(dark ? darkHex : lightHex);
            var brush = new SolidColorBrush(color);
            brush.Freeze();
            resources[key] = brush;
        }
        // Keep WPF popup / dropdown system colors aligned so ComboBox and DatePicker popups remain legible in Dark mode.
        var inputBg = (SolidColorBrush)resources["InputBg"];
        var pineFg = (SolidColorBrush)resources["Pine"];
        var selectedBg = (SolidColorBrush)resources["PhotoCardSelectedBg"];
        resources[SystemColors.WindowBrushKey] = inputBg;
        resources[SystemColors.WindowTextBrushKey] = pineFg;
        resources[SystemColors.ControlBrushKey] = inputBg;
        resources[SystemColors.ControlTextBrushKey] = pineFg;
        resources[SystemColors.HighlightBrushKey] = selectedBg;
        resources[SystemColors.HighlightTextBrushKey] = pineFg;
        resources[SystemColors.InactiveSelectionHighlightBrushKey] = selectedBg;
        resources[SystemColors.InactiveSelectionHighlightTextBrushKey] = pineFg;
    }
}
