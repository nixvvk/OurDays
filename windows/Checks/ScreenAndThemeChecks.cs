using System.Text;
using OurDays.Import;
using static CheckHelpers;

// Screens and themes: Dark/Light contrast, XAML resource hygiene, and background handoff follow-ups.
static class ScreenAndThemeChecks
{
    internal static async Task CheckWindowsDarkThemeAndHandoffFollowUps(string parentRoot)
    {
        var pollFast = TimeSpan.FromMilliseconds(5);

        // 1. HTTP 400 "Invalid request" fallback in TryEnqueueBatch: server seals Run 1 after batch 1 (MaxBatch=1),
        //    so batch 2 hits 400 on /queue, follows Run 1, preserves Run 1's Added count, and queues batch 2 into Run 2.
        {
            var folder = Path.Combine(parentRoot, "w10-400-fallback");
            var sdir = Path.Combine(parentRoot, "w10-400-fallback-state");
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "a.jpg"), "photo-a");
            File.WriteAllText(Path.Combine(folder, "b.jpg"), "photo-b");

            var server = new BackgroundQueueSimulated
            {
                BackgroundImport = true,
                ProcessingProgress = false,
                MaxBatch = 1,
                SealFirstRunAfterFirstQueue = true
            };
            var store = new StateStore(sdir);
            using var client = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5));
            var dest = await client.Connect("https://fallback-400.home.test/");
            var lib = Library.Scan(folder, takeout: false);
            var sel = new Selection(lib, dest);
            foreach (var p in lib.Photos) sel.Assign(p, [dest.Info.Members[0]]);

            var outcome = await client.SendWithState(sel, "w10-400-key", store, null, default, pollInterval: pollFast);
            Check(outcome.Summary == new Summary(2, 0, 0, 0) && server.RunTokensSeen.Count == 2,
                $"expected 2 added across 2 rotated runs after 400 fallback, got {outcome.Summary}, runs={server.RunTokensSeen.Count}");

            // 1b. HTTP 400 "Invalid request" on /queue while the server run is STILL in "receiving" state
            //     must probe ProbeServerRunState, detect "receiving", and throw ImportProblem immediately instead of polling forever!
            var folderUnsealed = Path.Combine(parentRoot, "w10-400-unsealed");
            var sdirUnsealed = Path.Combine(parentRoot, "w10-400-unsealed-state");
            Directory.CreateDirectory(folderUnsealed);
            File.WriteAllText(Path.Combine(folderUnsealed, "u1.jpg"), "unsealed-1");
            File.WriteAllText(Path.Combine(folderUnsealed, "u2.jpg"), "unsealed-2");
            var unsealed400Server = new BackgroundQueueSimulated
            {
                BackgroundImport = true,
                ProcessingProgress = false,
                MaxBatch = 1,
                RejectSecondQueueWith400KeepReceiving = true
            };
            using var unsealedClient = new AlbumClient(unsealed400Server, retryDelay: TimeSpan.FromMilliseconds(5));
            var unsealedDest = await unsealedClient.Connect("https://unsealed-400.home.test/");
            var unsealedLib = Library.Scan(folderUnsealed, takeout: false);
            var unsealedSel = new Selection(unsealedLib, unsealedDest);
            foreach (var p in unsealedLib.Photos) unsealedSel.Assign(p, [unsealedDest.Info.Members[0]]);
            await Refused(
                () => unsealedClient.SendWithState(unsealedSel, "w10-unsealed-key", new StateStore(sdirUnsealed), null, default, pollInterval: pollFast),
                "400 Invalid request while run is still receiving must throw ImportProblem rather than following unsealed run");
            Check(unsealed400Server.RunTokensSeen.Count == 1,
                $"expected no rotated run when 400 happened on unsealed receiving run, got {unsealed400Server.RunTokensSeen.Count}");

            // 1c. After rotating from sealed Run 1 to Run 2 on 400, if a crash happens BEFORE Run 2 is sealed,
            //     the unsealed checkpoint on disk must NOT carry Run 1's EarlierAdded, so resuming does not double-count!
            var folderCrash = Path.Combine(parentRoot, "w10-400-crash");
            var sdirCrash = Path.Combine(parentRoot, "w10-400-crash-state");
            Directory.CreateDirectory(folderCrash);
            File.WriteAllText(Path.Combine(folderCrash, "r1.jpg"), "rot-crash-1");
            File.WriteAllText(Path.Combine(folderCrash, "r2.jpg"), "rot-crash-2");
            var crashStore = new StateStore(sdirCrash);
            using var crashCts = new CancellationTokenSource();
            var crashServer = new BackgroundQueueSimulated
            {
                BackgroundImport = true,
                ProcessingProgress = false,
                MaxBatch = 1,
                SealFirstRunAfterFirstQueue = true
            };
            crashServer.OnAfterQueue = () =>
            {
                if (crashServer.QueueCalls == 2) crashCts.Cancel();
            };
            using (var crashClient = new AlbumClient(crashServer, retryDelay: TimeSpan.FromMilliseconds(5)))
            {
                var cd = await crashClient.Connect("https://crash-400.home.test/");
                var cl = Library.Scan(folderCrash, takeout: false);
                var cs = new Selection(cl, cd);
                foreach (var p in cl.Photos) cs.Assign(p, [cd.Info.Members[0]]);
                try { await crashClient.SendWithState(cs, "w10-crash-key", crashStore, null, crashCts.Token, pollInterval: pollFast); throw new Exception("missed cancel"); }
                catch (OperationCanceledException) { }
                var midState = crashStore.Load(cd.Address, cd.Info.AlbumId, cd.Info.Generation)!;
                Check(midState.Delivery is { Sealed: false, EarlierAdded: 0 },
                    $"unsealed rotated delivery must keep EarlierAdded=0 on disk before seal, got EarlierAdded={midState.Delivery?.EarlierAdded}");
            }
            crashServer.OnAfterQueue = null;
            using (var resumeClient = new AlbumClient(crashServer, retryDelay: TimeSpan.FromMilliseconds(5)))
            {
                var rd = await resumeClient.Connect("https://crash-400.home.test/");
                var rl = Library.Scan(folderCrash, takeout: false);
                var rs = new Selection(rl, rd);
                foreach (var p in rl.Photos) rs.Assign(p, [rd.Info.Members[0]]);
                var resumedOut = await resumeClient.SendWithState(rs, "w10-crash-key", crashStore, null, default, pollInterval: pollFast);
                long totalCounted = (long)resumedOut.Summary.Added + resumedOut.Summary.AlreadyInAlbum + resumedOut.Summary.Waiting + resumedOut.Summary.Failed;
                Check(totalCounted == 2 && resumedOut.Summary == new Summary(1, 1, 0, 0),
                    $"resuming after crash mid-rotated-run must count exactly 2 photos total without double-counting, got {resumedOut.Summary}");
            }
        }

        // 2. Followed old sealed run preserves outcome.EarlierRun AND hasNewSelection detects choice/revision changes on same IDs.
        {
            var folder = Path.Combine(parentRoot, "w10-choice-change");
            var sdir = Path.Combine(parentRoot, "w10-choice-change-state");
            Directory.CreateDirectory(folder);
            string p1Path = Path.Combine(folder, "c1.jpg");
            File.WriteAllText(p1Path, "orig-bytes");

            var server = new BackgroundQueueSimulated
            {
                BackgroundImport = true,
                ProcessingProgress = false,
                DropFirstSealReplyAfterServerSeal = true
            };
            var store = new StateStore(sdir);
            using (var c1 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5), maxRetries: 0))
            {
                var d1 = await c1.Connect("https://choice-change.home.test/");
                var l1 = Library.Scan(folder, takeout: false);
                var s1 = new Selection(l1, d1);
                s1.Assign(l1.Photos[0], [d1.Info.Members[0]]); // tagged Ivy only
                try { await c1.SendWithState(s1, "w10-cc-key", store, null, default, pollInterval: pollFast); throw new Exception("missed seal drop"); }
                catch (ImportProblem) { }
            }

            // 2a. User changes tag on c1.jpg from [ivy] to [ivy, kit] (same photo ID, new ChoiceSignature):
            //     hasNewSelection is true, so SendWithState continues past FollowDeliveryCore and sets EarlierRun = (1,0,0,0)!
            using (var c2 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
            {
                var d2 = await c2.Connect("https://choice-change.home.test/");
                var l2 = Library.Scan(folder, takeout: false);
                var s2 = new Selection(l2, d2);
                s2.Assign(l2.Photos[0], [d2.Info.Members[0], d2.Info.Members[1]]);
                var outChoice = await c2.SendWithState(s2, "w10-cc-key", store, null, default, pollInterval: pollFast);
                Check(outChoice.EarlierRun == new Summary(1, 0, 0, 0) && outChoice.Summary == new Summary(0, 1, 0, 0),
                    $"expected EarlierRun=(1,0,0,0) and Summary=(0,1,0,0) on choice change, got EarlierRun={outChoice.EarlierRun}, Summary={outChoice.Summary}");
            }

            // 2b. Simulate another sealed run, then edit c1.jpg on disk (same photo ID, newer file Revision) -> re-uploads new bytes!
            server.DropFirstSealReplyAfterServerSeal = true;
            File.WriteAllText(Path.Combine(folder, "c2.jpg"), "second-photo");
            using (var c3 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5), maxRetries: 0))
            {
                var d3 = await c3.Connect("https://choice-change.home.test/");
                var l3 = Library.Scan(folder, takeout: false);
                var s3 = new Selection(l3, d3);
                s3.Assign(l3.Photos.Single(p => p.Relative == "c2.jpg"), [d3.Info.Members[0]]);
                try { await c3.SendWithState(s3, "w10-cc-key", store, null, default, pollInterval: pollFast); throw new Exception("missed seal drop 2"); }
                catch (ImportProblem) { }
            }
            string c2Path = Path.Combine(folder, "c2.jpg");
            File.WriteAllText(c2Path, "second-photo-edited");
            File.SetLastWriteTimeUtc(c2Path, DateTime.UtcNow.AddMinutes(5));
            using (var c4 = new AlbumClient(server, retryDelay: TimeSpan.FromMilliseconds(5)))
            {
                var d4 = await c4.Connect("https://choice-change.home.test/");
                var l4 = Library.Scan(folder, takeout: false);
                var s4 = new Selection(l4, d4);
                s4.Assign(l4.Photos.Single(p => p.Relative == "c2.jpg"), [d4.Info.Members[0]]);
                var outRev = await c4.SendWithState(s4, "w10-cc-key", store, null, default, pollInterval: pollFast);
                Check(outRev.EarlierRun == new Summary(1, 0, 0, 0) && outRev.Summary == new Summary(1, 0, 0, 0),
                    $"expected modified file revision to re-upload (Summary=1,0,0,0) and preserve EarlierRun=(1,0,0,0), got EarlierRun={outRev.EarlierRun}, Summary={outRev.Summary}");
            }
        }

        // 3. Windows Desktop XAML resource hygiene & Light/Dark WCAG AA contrast (>= 4.5:1).
        {
            var dir = new DirectoryInfo(AppContext.BaseDirectory);
            string? desktopDir = null;
            while (dir != null)
            {
                string d1 = Path.Combine(dir.FullName, "Desktop");
                string d2 = Path.Combine(dir.FullName, "windows", "Desktop");
                if (File.Exists(Path.Combine(d1, "Theme.cs"))) { desktopDir = d1; break; }
                if (File.Exists(Path.Combine(d2, "Theme.cs"))) { desktopDir = d2; break; }
                dir = dir.Parent;
            }
            Check(desktopDir != null, "could not locate windows/Desktop directory");

            string mainXaml = File.ReadAllText(Path.Combine(desktopDir!, "MainWindow.xaml"), Encoding.UTF8);
            Check(!System.Text.RegularExpressions.Regex.IsMatch(mainXaml, @"#[0-9A-Fa-f]{3,8}\b"),
                "MainWindow.xaml must use DynamicResource theme brushes with zero hardcoded hex colours");

            string appXaml = File.ReadAllText(Path.Combine(desktopDir!, "App.xaml"), Encoding.UTF8);
            string themeCs = File.ReadAllText(Path.Combine(desktopDir!, "Theme.cs"), Encoding.UTF8);

            var light = new Dictionary<string, string>(StringComparer.Ordinal);
            var dark = new Dictionary<string, string>(StringComparer.Ordinal);
            foreach (System.Text.RegularExpressions.Match m in System.Text.RegularExpressions.Regex.Matches(
                themeCs, @"\(""([A-Za-z0-9]+)"",\s*""(#[0-9A-Fa-f]{6,8})"",\s*""(#[0-9A-Fa-f]{6,8})""\)"))
            {
                light[m.Groups[1].Value] = m.Groups[2].Value;
                dark[m.Groups[1].Value] = m.Groups[3].Value;
            }
            Check(light.Count >= 22, $"expected >= 22 theme tokens in Theme.cs, got {light.Count}");

            foreach (string xaml in new[] { mainXaml, appXaml })
            {
                foreach (System.Text.RegularExpressions.Match dm in System.Text.RegularExpressions.Regex.Matches(
                    xaml, @"\{DynamicResource\s+([A-Za-z0-9]+)\}"))
                {
                    string key = dm.Groups[1].Value;
                    if (key == "DateHint") continue; // Words in the language of the app, not a colour.
                    Check(light.ContainsKey(key) && dark.ContainsKey(key), $"DynamicResource '{key}' missing from Theme.cs");
                }
            }

            static double Luminance(string hex)
            {
                string h = hex.TrimStart('#');
                if (h.Length == 8) h = h[2..]; // strip AARRGGBB alpha for solid pairs
                int r = Convert.ToInt32(h[..2], 16), g = Convert.ToInt32(h[2..4], 16), b = Convert.ToInt32(h[4..6], 16);
                static double Chan(int c) { double s = c / 255.0; return s <= 0.03928 ? s / 12.92 : Math.Pow((s + 0.055) / 1.055, 2.4); }
                return 0.2126 * Chan(r) + 0.7152 * Chan(g) + 0.0722 * Chan(b);
            }
            static double Contrast(string fg, string bg)
            {
                double l1 = Luminance(fg), l2 = Luminance(bg);
                return (Math.Max(l1, l2) + 0.05) / (Math.Min(l1, l2) + 0.05);
            }

            (string Fg, string Bg)[] pairs =
            [
                ("Pine", "PageBg"),
                ("ButtonFg", "ButtonBg"),
                ("Pine", "InputBg"),
                ("Pine", "SourceCardBg"),
                ("Pine", "SummaryPanelBg"),
                ("Pine", "CardPanelBg"),
                ("Pine", "PhotoCardBg"),
                ("PhotoCardSelectedFg", "PhotoCardSelectedBg"),
                ("Muted", "PageBg"),
                ("Muted", "CardPanelBg"),
                ("Muted", "ThumbBg"),
                ("PrimaryFg", "Teal"),
                ("SidebarFg", "SidebarBg"),
                ("SidebarActiveFg", "SidebarActiveBg"),
                ("SidebarNoteFg", "SidebarBg"),
                ("StepLabelFg", "PageBg"),
                ("FeedbackFg", "PageBg"),
                ("HandoffTitleFg", "HandoffBg"),
                ("WarnFg", "WarnBg"),
                ("NoticeFg", "NoticeBg"),
                ("DangerStageFg", "HandoffBg"),
            ];

            foreach (var (paletteName, pal) in new[] { ("Light", light), ("Dark", dark) })
            {
                foreach (var (fg, bg) in pairs)
                {
                    double cr = Contrast(pal[fg], pal[bg]);
                    Check(cr >= 4.5, $"{paletteName} theme contrast {fg} ({pal[fg]}) on {bg} ({pal[bg]}) is {cr:F2}:1 (< 4.5:1)");
                }
            }
        }
    }


}
