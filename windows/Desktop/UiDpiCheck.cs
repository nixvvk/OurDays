using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;

namespace OurDays.Desktop;

/// Verifies Per-Monitor V2 DPI awareness and layout stability across 100% (96 DPI) and 150% (144 DPI).
internal static partial class UiSelfCheck
{
    private const int WmGetMinMaxInfo = 0x0024;
    private const uint WmDpiChanged = 0x02E0;
    private static readonly IntPtr DpiAwarenessContextPerMonitorAwareV2 = new(-4);

    [StructLayout(LayoutKind.Sequential)]
    private struct NativePoint { public int X, Y; }

    [StructLayout(LayoutKind.Sequential)]
    private struct NativeRect
    {
        public int Left, Top, Right, Bottom;
        public int Width => Right - Left;
        public int Height => Bottom - Top;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct NativeMinMaxInfo
    {
        public NativePoint PtReserved, PtMaxSize, PtMaxPosition, PtMinTrackSize, PtMaxTrackSize;
    }

    [DllImport("user32.dll")]
    private static extern IntPtr GetThreadDpiAwarenessContext();

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool AreDpiAwarenessContextsEqual(IntPtr a, IntPtr b);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GetWindowRect(IntPtr hWnd, out NativeRect lpRect);

    [DllImport("user32.dll")]
    private static extern IntPtr SendMessage(IntPtr hWnd, uint msg, IntPtr wParam, ref NativeRect lParam);

    private static async Task<string> VerifyDpiAsync(MainWindow window, List<string> steps)
    {
        IntPtr ctx = GetThreadDpiAwarenessContext();
        Check(AreDpiAwarenessContextsEqual(ctx, DpiAwarenessContextPerMonitorAwareV2),
            "Expected process/thread DPI awareness context to be PerMonitorV2");
        steps.Add("dpi-pmv2-verified");

        var source = PresentationSource.FromVisual(window) as HwndSource
            ?? throw new InvalidOperationException("Expected HwndSource for MainWindow");
        IntPtr hwnd = source.Handle;

        await FlushRenderAsync(window);
        DpiScale dpi100 = VisualTreeHelper.GetDpi(window);
        Check(Math.Abs(dpi100.DpiScaleX - 1.0) < 0.02 && Math.Abs(dpi100.DpiScaleY - 1.0) < 0.02,
            $"Expected initial 100% scale (1.0), got {dpi100.DpiScaleX:F2}x{dpi100.DpiScaleY:F2}");
        Check(GetWindowRect(hwnd, out NativeRect rect100), "GetWindowRect failed at 100%");
        double w100 = window.ActualWidth, h100 = window.ActualHeight;
        double sidebar100 = VerifyStep0Layout(window, "100%");
        steps.Add("dpi-100-verified");

        // Allow 150%-scaled physical window dimensions even on a 1024x768 headless VM display.
        IntPtr ExpandTrackSize(IntPtr h, int msg, IntPtr wp, IntPtr lp, ref bool handled)
        {
            if (msg == WmGetMinMaxInfo)
            {
                var mmi = Marshal.PtrToStructure<NativeMinMaxInfo>(lp);
                mmi.PtMaxTrackSize.X = Math.Max(mmi.PtMaxTrackSize.X, 2400);
                mmi.PtMaxTrackSize.Y = Math.Max(mmi.PtMaxTrackSize.Y, 1600);
                Marshal.StructureToPtr(mmi, lp, false);
            }
            return IntPtr.Zero;
        }

        source.AddHook(ExpandTrackSize);
        try
        {
            var rect150 = new NativeRect
            {
                Left = rect100.Left,
                Top = rect100.Top,
                Right = rect100.Left + (int)Math.Round(rect100.Width * 1.5),
                Bottom = rect100.Top + (int)Math.Round(rect100.Height * 1.5),
            };
            SendMessage(hwnd, WmDpiChanged, new IntPtr((144 << 16) | 144), ref rect150);
            await FlushRenderAsync(window);

            DpiScale dpi150 = VisualTreeHelper.GetDpi(window);
            Check(Math.Abs(dpi150.DpiScaleX - 1.5) < 0.02 && Math.Abs(dpi150.DpiScaleY - 1.5) < 0.02,
                $"Expected 150% scale (1.5) after WM_DPICHANGED, got {dpi150.DpiScaleX:F2}x{dpi150.DpiScaleY:F2}");
            Check(GetWindowRect(hwnd, out NativeRect actualRect150), "GetWindowRect failed at 150%");
            double w150 = window.ActualWidth, h150 = window.ActualHeight;
            Check(Math.Abs(w150 - w100) <= 4.0 && Math.Abs(h150 - h100) <= 4.0,
                $"Window DIP size drifted at 150%: 100%={w100:F1}x{h100:F1}, 150%={w150:F1}x{h150:F1}");
            Check(Math.Abs(actualRect150.Width - rect150.Width) <= 6 && Math.Abs(actualRect150.Height - rect150.Height) <= 6,
                $"Window physical size did not scale 1.5x: expected ~{rect150.Width}x{rect150.Height}, got {actualRect150.Width}x{actualRect150.Height}");
            double sidebar150 = VerifyStep0Layout(window, "150%");
            Check(Math.Abs(sidebar150 - sidebar100) <= 2.0,
                $"Sidebar DIP width drifted at 150%: 100%={sidebar100:F1}, 150%={sidebar150:F1}");

            // Also verify typical 1080p work-area height at 150% scaling (~693 DIPs) keeps action bar in view.
            window.Height = 693;
            await FlushRenderAsync(window);
            VerifyStep0Layout(window, "150%-693h");
            window.Height = h100;
            await FlushRenderAsync(window);
            steps.Add("dpi-150-verified");

            // Return cleanly to 100% (96 DPI).
            var backRect = rect100;
            SendMessage(hwnd, WmDpiChanged, new IntPtr((96 << 16) | 96), ref backRect);
            await FlushRenderAsync(window);
            DpiScale dpiBack = VisualTreeHelper.GetDpi(window);
            Check(Math.Abs(dpiBack.DpiScaleX - 1.0) < 0.02, $"Expected return to 100% scale, got {dpiBack.DpiScaleX:F2}");
            Check(Math.Abs(window.ActualWidth - w100) <= 4.0 && Math.Abs(window.ActualHeight - h100) <= 4.0,
                $"Window DIP size drifted returning to 100%: expected {w100:F1}x{h100:F1}, got {window.ActualWidth:F1}x{window.ActualHeight:F1}");
            VerifyStep0Layout(window, "100%-return");
            steps.Add("dpi-roundtrip-verified");

            return $"PerMonitorV2 OK; 100%={w100:F1}x{h100:F1} DIP ({rect100.Width}x{rect100.Height} px); "
                + $"150%={w150:F1}x{h150:F1} DIP ({actualRect150.Width}x{actualRect150.Height} px, sidebar={sidebar150:F1})";
        }
        finally
        {
            source.RemoveHook(ExpandTrackSize);
        }
    }

    private static double VerifyStep0Layout(MainWindow window, string tag)
    {
        var grid = window.Content as Grid ?? throw new InvalidOperationException($"Expected Grid root at {tag}");
        double clientW = grid.ActualWidth, clientH = grid.ActualHeight;
        Check(clientW >= 740 && clientH >= 480, $"Unexpected client area at {tag}: {clientW:F1}x{clientH:F1}");

        double sidebar = grid.ColumnDefinitions[0].ActualWidth;
        Check(Math.Abs(sidebar - 188.0) <= 2.0, $"Expected 188 DIP sidebar at {tag}, got {sidebar:F1}");

        Rect Bounds(FrameworkElement el, string name)
        {
            Check(el.IsVisible && el.ActualWidth > 0 && el.ActualHeight > 0,
                $"Control '{name}' not visible or zero-sized at {tag}: {el.ActualWidth:F1}x{el.ActualHeight:F1}");
            Point origin = el.TransformToAncestor(grid).Transform(new Point(0, 0));
            var r = new Rect(origin, new Size(el.ActualWidth, el.ActualHeight));
            Check(r.Left >= -1 && r.Top >= -1 && r.Right <= clientW + 1.5 && r.Bottom <= clientH + 1.5,
                $"Control '{name}' clipped outside client {clientW:F1}x{clientH:F1} at {tag}: {r}");
            return r;
        }

        Bounds(window.Heading, "Heading");
        Bounds(window.Hint, "Hint");
        Bounds(window.Google, "Google");
        Bounds(window.FolderRadio, "FolderRadio");
        Rect next = Bounds(window.Next, "Next");
        Rect demo = Bounds(window.TryDemo, "TryDemo");
        Rect note = Bounds(window.TryDemoNote, "TryDemoNote");
        Check(demo.Right <= next.Left + 1.0 && note.Right <= next.Left + 1.0,
            $"Action bar overlap at {tag}: TryDemo={demo}, TryDemoNote={note}, Next={next}");
        return sidebar;
    }
}
