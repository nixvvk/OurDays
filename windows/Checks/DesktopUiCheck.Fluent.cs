using System.Text;
using System.Text.Json;

internal static partial class DesktopUiCheck
{
    private static async Task RunFluentUiChecksAsync(
        string exePath,
        string parentRoot,
        string photoFolder,
        string peopleAlbumUrl,
        string? shotsDir)
    {
        // 10. Step 8 Fluent entry UI (default-OFF check, Light EN, Dark UK, High Contrast at 200% DPI + screenshots).
        foreach (var (theme, tag, uk) in new[] { ("light", "light", false), ("dark", "dark", true), ("high-contrast", "hc", false) })
        {
            var entryArgs = new List<string>
            {
                "--verify-ui", "--url", peopleAlbumUrl, "--folder", photoFolder,
                "--state-dir", Path.Combine(parentRoot, $"p4-state-entry-{tag}"),
                "--mode", "entry-ui", "--theme-tag", tag
            };
            if (!string.IsNullOrWhiteSpace(shotsDir))
            {
                entryArgs.Add("--shots-dir");
                entryArgs.Add(shotsDir);
            }
            if (uk) entryArgs.Add("--uk");
            var rEntry = RunDesktop(exePath, [.. entryArgs], Path.Combine(parentRoot, $"p4-result-entry-{tag}.json"),
                new Dictionary<string, string> { ["OURDAYS_WINDOWS_THEME"] = theme });
            Assert(rEntry.Ok
                && rEntry.Steps.Contains("default-switch-off-verified")
                && rEntry.Steps.Contains("entry-source-verified")
                && rEntry.Steps.Contains("entry-larger-text-verified")
                && rEntry.Steps.Contains("entry-reading-verified")
                && rEntry.Steps.Contains("entry-folder-confirm-verified")
                && rEntry.Steps.Contains("entry-denied-verified")
                && rEntry.Steps.Contains("entry-code-validation-verified")
                && rEntry.Steps.Contains("entry-unreachable-verified")
                && rEntry.Steps.Contains("entry-connected-handoff-verified"),
                $"P4 run 10 (entry-ui {tag}) failed: {rEntry.Error}");
            if (tag == "hc")
                Assert(rEntry.Steps.Contains("entry-hc-200-verified"), $"Expected entry-hc-200-verified in {tag}");
        }

        // 11. Step 9 Fluent Family UI (empty album, Include all -> Group hint, bulk apply, Send/Back persistence,
        //     Refresh -> folded automatic matches "One new name", Light EN, Dark UK, High Contrast 200% DPI + screenshots).
        string familyFolder = Path.Combine(parentRoot, "Winter export");
        Directory.CreateDirectory(familyFolder);
        int photoIdx = 10;
        foreach (var (personName, count) in new[] { ("Lia", 5), ("Mira", 4), ("Theo", 3), ("Alex", 2), ("Robin", 1) })
        {
            for (int k = 0; k < count; k++)
            {
                string file = $"f_{photoIdx}.jpg";
                byte[] jpeg = [.. MinimalJpeg, (byte)(photoIdx & 0xFF)];
                File.WriteAllBytes(Path.Combine(familyFolder, file), jpeg);
                File.WriteAllText(
                    Path.Combine(familyFolder, $"{file}.json"),
                    JsonSerializer.Serialize(new
                    {
                        people = new[] { new { name = personName } },
                        photoTakenTime = new { timestamp = (1758000000 + photoIdx * 3600).ToString() }
                    }),
                    Encoding.UTF8);
                photoIdx++;
            }
        }

        foreach (var (theme, tag, uk) in new[] { ("light", "light", false), ("dark", "dark", true), ("high-contrast", "hc", false) })
        {
            await using var familyAlbum = new LoopbackAlbumServer
            {
                AlbumName = "Willow family",
                EmptyMembers = true,
                SuggestMembers = true
            };
            var famArgs = new List<string>
            {
                "--verify-ui", "--url", familyAlbum.Url, "--folder", familyFolder,
                "--state-dir", Path.Combine(parentRoot, $"p4-state-family-{tag}"),
                "--mode", "family-ui", "--theme-tag", tag
            };
            if (!string.IsNullOrWhiteSpace(shotsDir))
            {
                famArgs.Add("--shots-dir");
                famArgs.Add(shotsDir);
            }
            if (uk) famArgs.Add("--uk");
            var rFam = RunDesktop(exePath, [.. famArgs], Path.Combine(parentRoot, $"p4-result-family-{tag}.json"),
                new Dictionary<string, string> { ["OURDAYS_WINDOWS_THEME"] = theme });
            Assert(rFam.Ok
                && rFam.Steps.Contains("family-include-all-verified")
                && rFam.Steps.Contains("family-people-verified")
                && rFam.Steps.Contains("family-back-persists-sent-verified")
                && rFam.Steps.Contains("family-matches-folded-verified")
                && rFam.Steps.Contains("family-choose-media-verified"),
                $"P4 run 11 (family-ui {tag}) failed: {rFam.Error}");
            if (tag == "hc")
                Assert(rFam.Steps.Contains("family-hc-200-verified"), $"Expected family-hc-200-verified in {tag}");
        }

        // 12. Step 10+11 Fluent Media, Family Look & Review UI (Light EN, Dark UK, High Contrast 200% DPI + screenshots).
        foreach (var (theme, tag, uk) in new[] { ("light", "light", false), ("dark", "dark", true), ("high-contrast", "hc", false) })
        {
            await using var mediaAlbum = new LoopbackAlbumServer
            {
                AlbumName = "Willow family",
                UnlabelledImport = true,
                People = 1,
                SecurePort = 8780,
                CustomMembers =
                [
                    new { id = "lia", name = "Lia", aliases = Array.Empty<string>(), kind = "person", group = "family" },
                    new { id = "mira", name = "Mira", aliases = Array.Empty<string>(), kind = "person", group = "family" },
                    new { id = "theo", name = "Theo", aliases = Array.Empty<string>(), kind = "person", group = "relatives" },
                    new { id = "alex", name = "Alex", aliases = Array.Empty<string>(), kind = "person", group = "family" }
                ]
            };
            var mediaArgs = new List<string>
            {
                "--verify-ui", "--url", mediaAlbum.Url, "--folder", familyFolder,
                "--state-dir", Path.Combine(parentRoot, $"p4-state-media-{tag}"),
                "--mode", "media-ui", "--theme-tag", tag
            };
            if (!string.IsNullOrWhiteSpace(shotsDir))
            {
                mediaArgs.Add("--shots-dir");
                mediaArgs.Add(shotsDir);
            }
            if (uk) mediaArgs.Add("--uk");
            var rMedia = RunDesktop(exePath, [.. mediaArgs], Path.Combine(parentRoot, $"p4-result-media-{tag}.json"),
                new Dictionary<string, string> { ["OURDAYS_WINDOWS_THEME"] = theme });
            Assert(rMedia.Ok
                && rMedia.Steps.Contains("media-selection-verified")
                && rMedia.Steps.Contains("media-check-stop-verified")
                && rMedia.Steps.Contains("media-review-now-verified")
                && rMedia.Steps.Contains("small-copy-resize-verified")
                && rMedia.Steps.Contains("family-look-learning-verified")
                && rMedia.Steps.Contains("family-look-silent-ui-verified")
                && rMedia.Steps.Contains("review-one-grid-verified")
                && rMedia.Steps.Contains("review-untick-back-forward-verified")
                && rMedia.Steps.Contains("review-large-view-verified"),
                $"P4 run 12 (media-ui {tag}) failed: {rMedia.Error}");
            if (tag == "hc")
                Assert(rMedia.Steps.Contains("media-hc-200-verified") && rMedia.Steps.Contains("review-hc-200-verified"),
                    $"Expected media+review 200% DPI HC verified in {tag}");
            else
                Assert(rMedia.Steps.Contains("family-look-all-endings-verified")
                    && rMedia.Steps.Contains("review-live-append-no-scroll-verified")
                    && rMedia.Steps.Contains("review-send-stops-search-verified"),
                    $"Expected family-look endings, live append, and Send-stops-search verified in {tag}");
            if (tag == "light")
            {
                Assert(rMedia.Steps.Contains("review-20k-scale-verified")
                    && rMedia.Steps.Contains("review-ordered-save-verified"),
                    "Expected review-20k-scale-verified and review-ordered-save-verified in light");
                Console.WriteLine(rMedia.Details);
            }
        }

        // 13. Step 12 Part 1: Fluent Sending, Background Handoff, Finished, Settings, and Start over (behind default-OFF switch).
        foreach (var (theme, tag, uk) in new[] { ("light", "light", false), ("dark", "dark", true), ("high-contrast", "hc", false) })
        {
            var sendArgs = new List<string>
            {
                "--verify-ui", "--url", peopleAlbumUrl, "--folder", familyFolder,
                "--state-dir", Path.Combine(parentRoot, $"p4-state-send-{tag}"),
                "--mode", "send-ui", "--theme-tag", tag
            };
            if (!string.IsNullOrWhiteSpace(shotsDir))
            {
                sendArgs.Add("--shots-dir");
                sendArgs.Add(shotsDir);
            }
            if (uk) sendArgs.Add("--uk");
            var rSend = RunDesktop(exePath, [.. sendArgs], Path.Combine(parentRoot, $"p4-result-send-{tag}.json"),
                new Dictionary<string, string> { ["OURDAYS_WINDOWS_THEME"] = theme });
            Assert(rSend.Ok
                && rSend.Steps.Contains("step12-default-off-verified")
                && rSend.Steps.Contains("step12-settings-verified")
                && rSend.Steps.Contains("step12-uploading-verified")
                && rSend.Steps.Contains("step12-background-handoff-verified")
                && rSend.Steps.Contains("step12-finished-verified")
                && rSend.Steps.Contains("step12-change-from-finished-verified")
                && rSend.Steps.Contains("step12-done-reset-verified"),
                $"P4 run 13 (send-ui {tag}) failed: {rSend.Error}");
            if (tag == "hc")
                Assert(rSend.Steps.Contains("step12-hc-200-verified"), $"Expected step12-hc-200-verified in {tag}");
            if (tag == "light")
                Assert(rSend.Steps.Contains("step12-pause-back-verified")
                    && rSend.Steps.Contains("step12-change-from-paused-verified")
                    && rSend.Steps.Contains("step12-close-and-restart-verified")
                    && rSend.Steps.Contains("step12-video-stop-back-verified")
                    && rSend.Steps.Contains("step12-video-stop-resume-verified"),
                    "Expected all Step 12 Part 1 edge checks verified in light");
        }
    }
}
