using System.IO;
using System.Net;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using OurDays.Import;

namespace OurDays.Desktop;

/// Verifies every connect-by-code, same-library, and "Nothing was sent" UI state in English and Ukrainian,
/// including 150% text size, and saves PNG screenshots (each strictly under 600 KB) when --shots-dir is passed.
internal static partial class UiSelfCheck
{
    private const string ConnectCheckCertMark = "43a6c6a699b894264a75b91482de8f15e180c8308b3a2e0e97c1a0b801f328f3";
    private const string ConnectCheckConnId = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    private const string ConnectCheckConnId2 = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
    private const string ConnectCheckCode = "123456789012";
    private const string ConnectCheckCode2 = "987654321098";

    private static async Task<string> VerifyConnectUiAsync(
        MainWindow window, string url, string plainUrl, string? shotsDir, List<string> steps)
    {
        var json = new JsonSerializerOptions(JsonSerializerDefaults.Web);
        window.ComputerNameOverride = "FamilyPC";

        // 0) Album WITHOUT people:1 -> ConnectionBanner stays Collapsed (nothing new shown).
        window.Google.IsChecked = true;
        Click(window.Next);
        await WaitUntil(() => window.CurrentStep == 1 && !window.IsBusy, "Step 1 scanned");
        window.Address.Text = plainUrl;
        Click(window.Next);
        await WaitUntil(() => window.CurrentStep == 2 && !window.IsBusy, "Connected to plain album");
        await FlushRenderAsync(window);
        Check(!window.CodeOffered && window.ConnectionBanner.Visibility == Visibility.Collapsed,
            "Code UI must stay hidden when album does not advertise people:1");
        if (Strings.Uk)
        {
            Check(window.UnlabelledHint.Text.Contains("Розібрати імпорт", StringComparison.Ordinal)
                && !window.UnlabelledHint.Text.Contains("розділ сортування", StringComparison.Ordinal),
                $"Expected 'Розібрати імпорт' in UK UnlabelledHint, got '{window.UnlabelledHint.Text}'");
        }
        steps.Add("plain-album-unchanged");

        // Go back to Step 1 and connect to album WITH people:1 (no code entered yet).
        Click(window.Back);
        await WaitUntil(() => window.CurrentStep == 1 && !window.IsBusy, "Returned to Step 1");

        // Configure test wire for the encrypted port on 127.0.0.1:8780.
        string albumId = "paper-coast-ui";
        byte[] secret = ConnectCode.Secret(ConnectCheckCode, albumId, ConnectCheckCertMark);
        var members = new[]
        {
            new Member("ivy", "Ivy", ["Iv"], "person"),
            new Member("kit", "Kit", ["Kit"], "person"),
            new Member("pip", "Pip", [], "pet")
        };
        var secureInfo = new AlbumInfo(2, "Paper Coast", members, AlbumId: albumId, Generation: 1765770000123456L,
            RecordsSenders: true, People: 1, Secure: new SecurePort(8780));
        var limits = new Limits(true, true, true, 40_000_000, 300, ["jpeg", "png", "heic", "webp"]);
        object historyReply = new
        {
            member = "ivy",
            libraries = new object[]
            {
                new
                {
                    source = "google-takeout",
                    library = "old-pc-library",
                    photos = new { from = (string?)null, to = "2025-12-01" },
                    videos = (object?)null,
                    members = new[] { "ivy" },
                    minimum = 1
                }
            }
        };

        WireReply JsonWire(object payload, HttpStatusCode status = HttpStatusCode.OK) =>
            new(JsonSerializer.SerializeToUtf8Bytes(payload, json), status, ConnectCheckCertMark);

        window.ConnectTestWire = _ => async (req, _) =>
        {
            string path = req.RequestUri!.AbsolutePath;
            if (path == "/api/import/info") return JsonWire(secureInfo);
            if (path == "/api/uploads/status") return JsonWire(limits);
            if (path == "/api/import/history")
                return req.Method == HttpMethod.Get ? JsonWire(historyReply) : JsonWire(new { });
            if (path == "/api/import/connect")
            {
                using var doc = JsonDocument.Parse(await req.Content!.ReadAsStringAsync());
                string hash = doc.RootElement.GetProperty("keyHash").GetString()!;
                string proof = doc.RootElement.GetProperty("proof").GetString()!;
                if (!string.Equals(proof, ConnectCode.AppProof(secret, hash), StringComparison.Ordinal))
                    return JsonWire(new { code = "code", error = "Wrong code" }, HttpStatusCode.Forbidden);
                string albumProof = ConnectCode.Hex(HMACSHA256.HashData(
                    secret, Encoding.UTF8.GetBytes($"album\n{hash}\n{ConnectCheckConnId}\nivy")));
                return JsonWire(new { connection = ConnectCheckConnId, member = "ivy", proof = albumProof }, HttpStatusCode.Created);
            }
            return JsonWire(new { error = "not found" }, HttpStatusCode.NotFound);
        };

        window.Address.Text = url;
        Click(window.Next);
        await WaitUntil(() => window.CurrentStep == 2 && !window.IsBusy, "Connected to people:1 album");
        await FlushRenderAsync(window);
        Check(window.CodeOffered
            && window.ConnectionBanner.Visibility == Visibility.Visible
            && window.OpenCodeLink.Visibility == Visibility.Visible
            && window.CodeEntryPanel.Visibility == Visibility.Collapsed
            && window.SenderPanel.Visibility == Visibility.Visible,
            "Expected quiet code link and sender picker visible before code entry");
        await TakeConnectShot(window, shotsDir, "01-code-link");
        steps.Add("code-link-shown");

        // 1) Open code field, verify PC-name notice, test wrong code -> inline error shown.
        Click(window.OpenCodeLink);
        await WaitUntil(() => window.CodeEntryPanel.Visibility == Visibility.Visible, "Code field opened");
        await FlushRenderAsync(window);
        Check(window.CodeNameNote.Text.Contains("FamilyPC", StringComparison.Ordinal)
            && !window.UseCodeButton.IsEnabled,
            $"Code field should open with PC-name note and disabled Use code button (note='{window.CodeNameNote.Text}', enabled={window.UseCodeButton.IsEnabled})");
        window.CodeInput.Text = "0000 0000 0000";
        await FlushRenderAsync(window);
        Check(window.UseCodeButton.IsEnabled, "Use code button should enable once digits are typed");
        Click(window.UseCodeButton);
        await WaitUntil(() => !window.IsBusy && window.CodeErrorText.Visibility == Visibility.Visible, "Wrong code inline error");
        await TakeConnectShot(window, shotsDir, "02-code-field-error");
        steps.Add("wrong-code-error");

        // 2) Enter valid 12-digit code -> connected as Ivy, sender picker hidden, "Is this the same photo library?" shown.
        window.CodeInput.Text = "1234 5678 9012";
        Click(window.UseCodeButton);
        await WaitUntil(() => !window.IsBusy && window.ConnectedPerson != null, "Connected with code");
        await FlushRenderAsync(window);
        Check(window.ConnectedPerson?.Id == "ivy"
            && window.ConnectedPersonText.Visibility == Visibility.Visible
            && window.SenderPanel.Visibility == Visibility.Collapsed
            && window.SameLibraryCard.Visibility == Visibility.Visible,
            "Expected Sending for Ivy, hidden SenderPanel, and visible SameLibraryCard");
        await TakeConnectShot(window, shotsDir, "03-connected-same-library");
        steps.Add("connected-same-library");

        // 3) 150% text size on Connected + SameLibraryCard: verify layout, all 5 sidebar steps visible, and capture screenshot.
        var restoreConnectedScale = ApplyTextScale(window, 1.5);
        try
        {
            window.UpdateSidebarFooter();
            await FlushRenderAsync(window);
            Check(window.SameLibraryYesButton.ActualWidth > 0 && window.SameLibraryNoButton.ActualWidth > 0,
                "SameLibrary buttons must render cleanly at 150% text size");
            CheckAllSidebarStepsVisible(window, "150% connected");
            await TakeConnectShot(window, shotsDir, "04-connected-150");
        }
        finally
        {
            restoreConnectedScale();
            window.UpdateSidebarFooter();
            await FlushRenderAsync(window);
        }
        steps.Add("connected-150-verified");

        // 4) Click "Yes, go on from there" -> card hides and StartDate becomes 2025-11-01 (30 days before 2025-12-01).
        Click(window.SameLibraryYesButton);
        await WaitUntil(() => window.SameLibraryCard.Visibility == Visibility.Collapsed, "SameLibrary card answered Yes");
        await FlushRenderAsync(window);
        Check(window.SameLibraryCard.Visibility == Visibility.Collapsed
            && window.CurrentSelection?.StartDate == new DateOnly(2025, 11, 1),
            $"Expected StartDate 2025-11-01 after Yes, got {window.CurrentSelection?.StartDate}");
        steps.Add("same-library-yes");

        // 5) "Nothing was sent" for every ConnectProblemKind + safe-first button verification.
        window.ShowNotSent(ConnectProblemKind.Silent);
        await FlushRenderAsync(window);
        Check(window.NotSentPage.Visibility == Visibility.Visible
            && window.Next.Visibility == Visibility.Collapsed
            && window.NotSentTryAgainButton.Visibility == Visibility.Visible
            && window.NotSentTryAgainButton.IsDefault
            && !window.NotSentNamelessLink.IsDefault
            && window.NotSentAddressRow.Visibility == Visibility.Visible,
            "Silent refusal must show Try again first/default, Nameless not default, and address row");
        await TakeConnectShot(window, shotsDir, "05-refused-silent");

        window.ShowNotSent(ConnectProblemKind.Ended);
        await FlushRenderAsync(window);
        Check(window.NotSentCodePanel.Visibility == Visibility.Visible
            && window.NotSentTryAgainButton.Visibility == Visibility.Collapsed
            && window.NotSentUseCodeButton.IsDefault
            && !window.NotSentNamelessLink.IsDefault,
            "Ended refusal must open code field immediately and never make Nameless default");
        await TakeConnectShot(window, shotsDir, "06-refused-ended");

        // 150% text size on Ended refusal.
        var restoreEndedScale = ApplyTextScale(window, 1.5);
        try
        {
            window.UpdateSidebarFooter();
            await FlushRenderAsync(window);
            Check(window.NotSentUseCodeButton.ActualWidth > 0 && window.NotSentNamelessLink.ActualWidth > 0,
                "Refusal controls must render cleanly at 150% text size");
            CheckAllSidebarStepsVisible(window, "150% refused-ended");
            await TakeConnectShot(window, shotsDir, "07-refused-ended-150");
        }
        finally
        {
            restoreEndedScale();
            window.UpdateSidebarFooter();
            await FlushRenderAsync(window);
        }

        window.ShowNotSent(ConnectProblemKind.Waiting);
        await FlushRenderAsync(window);
        Check(window.NotSentTryAgainButton.Visibility == Visibility.Visible
            && window.NotSentTryAgainButton.IsDefault
            && !window.NotSentNamelessLink.IsDefault,
            "Waiting refusal must make Try again default");
        await TakeConnectShot(window, shotsDir, "08-refused-waiting");

        window.ShowNotSent(ConnectProblemKind.OtherAlbum);
        await FlushRenderAsync(window);
        Check(window.NotSentCodePanel.Visibility == Visibility.Visible && !window.NotSentNamelessLink.IsDefault,
            "OtherAlbum refusal must open code field immediately");
        await TakeConnectShot(window, shotsDir, "09-refused-other-album");

        window.ShowNotSent(ConnectProblemKind.KeyStore);
        await FlushRenderAsync(window);
        Check(window.NotSentCodePanel.Visibility == Visibility.Visible && !window.NotSentNamelessLink.IsDefault,
            "KeyStore refusal must open code field immediately");
        await TakeConnectShot(window, shotsDir, "10-refused-keystore");
        steps.Add("all-refusals-verified");

        // 6) Confirmation dialog for "Send without a name": Go back is FIRST & DEFAULT; Nameless is NOT default.
        var confirmDialog = window.CreateConfirmNamelessDialog(ConnectProblemKind.OtherAlbum, out var goBackBtn, out var confirmBtn);
        confirmDialog.Show();
        try
        {
            await FlushRenderAsync(confirmDialog);
            Check(goBackBtn.IsDefault && goBackBtn.IsCancel && !confirmBtn.IsDefault,
                "Confirmation dialog must make Go back first/default and Send without a name non-default");
            await TakeConnectShot(confirmDialog, shotsDir, "11-nameless-confirm");
        }
        finally
        {
            confirmDialog.Close();
        }
        steps.Add("nameless-dialog-verified");

        // 7) Cancel "Send without a name" keeps key & refusal; confirming clears key and reconnects without a name.
        window.ShowNotSent(ConnectProblemKind.Silent);
        await FlushRenderAsync(window);
        int asked = 0;
        window.ConfirmNamelessOverride = _ => { asked++; return false; };
        Click(window.NotSentNamelessLink);
        await WaitUntil(() => asked == 1, "Declined Send without a name dialog");
        await FlushRenderAsync(window);
        Check(asked == 1 && window.NotSentPage.Visibility == Visibility.Visible && window.AlbumKeysStore.Read(albumId) != null,
            "Declining Send without a name must keep key and stay on NotSentPage");

        window.ConfirmNamelessOverride = _ => { asked++; return true; };
        Click(window.NotSentNamelessLink);
        await WaitUntil(() => !window.IsBusy && window.NotSentPage.Visibility == Visibility.Collapsed && window.CurrentStep == 2,
            "Confirmed Send without a name should reconnect to Step 2");
        Check(asked == 2 && window.ConnectedPerson == null && window.AlbumKeysStore.Read(albumId) == null,
            "Confirmed Send without a name must clear key and reconnect nameless");
        steps.Add("nameless-opt-out-verified");

        return $"connect-ui ok ({(Strings.Uk ? "uk" : "en")})";
    }

    private static void CheckAllSidebarStepsVisible(MainWindow window, string label)
    {
        Check(window.Steps.Children.Count == 5, $"Expected 5 sidebar steps at {label}, got {window.Steps.Children.Count}");
        var lastStep = (FrameworkElement)window.Steps.Children[4];
        Point bottom = lastStep.TranslatePoint(new Point(0, lastStep.ActualHeight), window.StepsScroll);
        Check(bottom.Y <= window.StepsScroll.ActualHeight + 2,
            $"Step 5 disappeared from sidebar at {label}: bottom={bottom.Y:0.0} > viewport={window.StepsScroll.ActualHeight:0.0} (footer={window.SidebarFooter.Visibility})");
    }

    /// Real end-to-end window check:
    /// 1) Connected HTTP album shows ExactHttpWarning beside admin password while hiding main HTTP warning.
    /// 2) Refusal on Step 5 BEFORE photo 1 arrives shows "Nothing was sent".
    /// 3) Album ends connection AFTER photo 1 arrives -> shows "The import stopped", new code -> Resume finishes all 3 with 0 duplicates.
    private static async Task<string> VerifyConnectMidSendAsync(MainWindow window, string url, List<string> steps)
    {
        var json = new JsonSerializerOptions(JsonSerializerDefaults.Web);
        window.ComputerNameOverride = "FamilyPC";

        string albumId = "paper-coast-ui";
        byte[] secret1 = ConnectCode.Secret(ConnectCheckCode, albumId, ConnectCheckCertMark);
        byte[] secret2 = ConnectCode.Secret(ConnectCheckCode2, albumId, ConnectCheckCertMark);
        var members = new[]
        {
            new Member("ivy", "Ivy", ["Iv"], "person"),
            new Member("kit", "Kit", ["Kit"], "person"),
            new Member("pip", "Pip", [], "pet")
        };
        var secureInfo = new AlbumInfo(2, "Paper Coast", members, AlbumId: albumId, Generation: 1765770000123456L,
            RecordsSenders: true, Update: 1, UpdateModes: ["exact"], CatalogRevision: 1, PageSize: 2000,
            People: 1, Secure: new SecurePort(8780));
        var limits = new Limits(true, true, true, 40_000_000, 300, ["jpeg", "png", "heic", "webp"]);

        string activeKeyHash = "";
        bool waitingBeforeFirst = true;
        bool endedMidSend = false;
        bool published = false;
        var uploadedIds = new List<string>();
        int duplicateUploads = 0;
        const string batchId = "00000000000000000000000000000001";

        WireReply JsonWire(object payload, HttpStatusCode status = HttpStatusCode.OK) =>
            new(JsonSerializer.SerializeToUtf8Bytes(payload, json), status, ConnectCheckCertMark);

        bool IsAuthorized(HttpRequestMessage req)
        {
            string? token = req.Headers.Authorization?.Parameter;
            if (string.IsNullOrEmpty(token) || string.IsNullOrEmpty(activeKeyHash)) return false;
            return string.Equals(ConnectCode.Hex(SHA256.HashData(Encoding.UTF8.GetBytes(token))), activeKeyHash, StringComparison.Ordinal);
        }

        window.ConnectTestWire = _ => async (req, _) =>
        {
            string path = req.RequestUri!.AbsolutePath;
            if (path == "/api/import/info") return JsonWire(secureInfo);
            if (path == "/api/import/connect")
            {
                using var doc = JsonDocument.Parse(await req.Content!.ReadAsStringAsync());
                string hash = doc.RootElement.GetProperty("keyHash").GetString()!;
                string proof = doc.RootElement.GetProperty("proof").GetString()!;
                if (string.Equals(proof, ConnectCode.AppProof(secret1, hash), StringComparison.Ordinal))
                {
                    activeKeyHash = hash;
                    string albumProof = ConnectCode.Hex(HMACSHA256.HashData(
                        secret1, Encoding.UTF8.GetBytes($"album\n{hash}\n{ConnectCheckConnId}\nivy")));
                    return JsonWire(new { connection = ConnectCheckConnId, member = "ivy", proof = albumProof }, HttpStatusCode.Created);
                }
                if (string.Equals(proof, ConnectCode.AppProof(secret2, hash), StringComparison.Ordinal))
                {
                    activeKeyHash = hash;
                    string albumProof = ConnectCode.Hex(HMACSHA256.HashData(
                        secret2, Encoding.UTF8.GetBytes($"album\n{hash}\n{ConnectCheckConnId2}\nivy")));
                    return JsonWire(new { connection = ConnectCheckConnId2, member = "ivy", proof = albumProof }, HttpStatusCode.Created);
                }
                return JsonWire(new { code = "code", error = "Wrong code" }, HttpStatusCode.Forbidden);
            }
            if (!IsAuthorized(req))
                return JsonWire(new { code = "key", error = "Key ended" }, HttpStatusCode.Unauthorized);
            if (path == "/api/uploads/status") return JsonWire(limits);
            if (path == "/api/import/history")
                return req.Method == HttpMethod.Get
                    ? JsonWire(new { member = "ivy", libraries = Array.Empty<object>() })
                    : JsonWire(new { });
            if (path == "/api/import/known")
                return JsonWire(new { known = Array.Empty<string>() });
            if (path == "/api/import/batches" && req.Method == HttpMethod.Post)
            {
                if (waitingBeforeFirst)
                {
                    waitingBeforeFirst = false;
                    return JsonWire(new { code = "waiting", error = "Waiting for an administrator" }, HttpStatusCode.Forbidden);
                }
                return JsonWire(new { id = batchId }, HttpStatusCode.Created);
            }
            if (path == $"/api/uploads/batches/{batchId}/files" && req.Method == HttpMethod.Post)
            {
                if (uploadedIds.Count == 1 && !endedMidSend)
                {
                    endedMidSend = true;
                    activeKeyHash = "";
                    return JsonWire(new { code = "key", error = "Key ended" }, HttpStatusCode.Unauthorized);
                }
                string fileId = req.Content?.Headers.TryGetValues("X-Upload-Id", out var vals) == true
                    ? vals.First()
                    : req.Headers.GetValues("X-Upload-Id").First();
                if (uploadedIds.Contains(fileId)) duplicateUploads++;
                else uploadedIds.Add(fileId);
                return JsonWire(new { id = fileId }, HttpStatusCode.Accepted);
            }
            if (path == $"/api/uploads/batches/{batchId}" && req.Method == HttpMethod.Get)
            {
                return JsonWire(new
                {
                    published,
                    files = uploadedIds.Select(id => new { id, status = "ready" }).ToArray()
                });
            }
            if (path == $"/api/import/batches/{batchId}/finish" && req.Method == HttpMethod.Post)
            {
                published = true;
                return JsonWire(new { added = uploadedIds.Count, alreadyInAlbum = 0, waiting = 0, failed = 0 });
            }
            return JsonWire(new { error = "not found" }, HttpStatusCode.NotFound);
        };

        // Scan and connect with Code 1.
        window.Google.IsChecked = true;
        Click(window.Next);
        await WaitUntil(() => window.CurrentStep == 1 && !window.IsBusy, "Step 1 scanned");
        window.Address.Text = url;
        Click(window.Next);
        await WaitUntil(() => window.CurrentStep == 2 && !window.IsBusy, "Step 2 connected");
        Click(window.OpenCodeLink);
        await WaitUntil(() => window.CodeEntryPanel.Visibility == Visibility.Visible, "Code field opened");
        window.CodeInput.Text = "1234 5678 9012";
        Click(window.UseCodeButton);
        await WaitUntil(() => !window.IsBusy && window.ConnectedPerson?.Id == "ivy", "Connected with code 1");

        // Configure rule "Iv" -> Ivy and walk to Step 5 (Send).
        window.CurrentSelection!.Rules["Iv"].Include = window.CurrentSelection.Album.Info.Members[0];
        window.CurrentSelection.ApplyRules();
        Click(window.Next);
        await WaitUntil(() => window.CurrentStep == 3 && !window.IsBusy, "Step 3 review");
        Click(window.Next);
        await WaitUntil(() => window.CurrentStep == 4 && !window.IsBusy, "Step 4 send");
        await FlushRenderAsync(window);

        // Verify Item 2: main HTTP warning hidden when connected with code, while ExactHttpWarning warns beside admin password!
        Check(!window.Warning.Text.Contains("HTTP is unencrypted", StringComparison.Ordinal)
            && !window.Warning.Text.Contains("HTTP передає дані", StringComparison.Ordinal),
            $"Main HTTP warning must stay hidden when connected with a code, got '{window.Warning.Text}'");
        string expectedPwdWarning = Strings.T(
            "This password goes through the home network without encryption.",
            "Цей пароль передається домашньою мережею без шифрування.");
        Check(window.ExactPanel.Visibility == Visibility.Visible
            && window.ExactHttpWarning.Visibility == Visibility.Visible
            && window.ExactHttpWarning.Text == expectedPwdWarning,
            $"Expected ExactHttpWarning '{expectedPwdWarning}', got visible={window.ExactHttpWarning.Visibility}, text='{window.ExactHttpWarning.Text}'");
        steps.Add("http-password-warning-verified");

        // Verify Item 1a: refusal on Step 5 BEFORE any photo arrives shows "Nothing was sent".
        Click(window.Next);
        await WaitUntil(() => !window.IsBusy && window.NotSentPage.Visibility == Visibility.Visible, "Refused before first photo");
        string nothingTitle = Strings.T("Nothing was sent", "Нічого не надіслано");
        Check(window.Heading.Text == nothingTitle,
            $"Refusal before photo 1 must say '{nothingTitle}', got '{window.Heading.Text}'");
        steps.Add("before-first-nothing-sent");

        // Try again recovers and returns to Step 2; walk back to Step 5 and send.
        Click(window.NotSentTryAgainButton);
        await WaitUntil(() => !window.IsBusy && window.NotSentPage.Visibility == Visibility.Collapsed && window.CurrentStep == 2,
            "Recovered via Try again");
        Click(window.Next);
        await WaitUntil(() => window.CurrentStep == 3 && !window.IsBusy, "Step 3 after try again");
        Click(window.Next);
        await WaitUntil(() => window.CurrentStep == 4 && !window.IsBusy, "Step 4 after try again");

        // Verify Item 1b + 4a: photo 1 arrives, photo 2 gets 401 key -> "The import stopped" -> Code 2 -> Resume finishes with 0 duplicates.
        Click(window.Next);
        await WaitUntil(() => !window.IsBusy && window.NotSentPage.Visibility == Visibility.Visible, "Ended mid-send after photo 1");
        string stoppedTitle = Strings.T("The import stopped", "Імпорт зупинено");
        Check(window.Heading.Text == stoppedTitle
            && window.NotSentCodePanel.Visibility == Visibility.Visible
            && uploadedIds.Count == 1,
            $"Mid-send refusal must say '{stoppedTitle}' with 1 uploaded photo (got heading='{window.Heading.Text}', uploaded={uploadedIds.Count})");
        steps.Add("mid-send-stopped");

        window.NotSentCodeInput.Text = "9876 5432 1098";
        Click(window.NotSentUseCodeButton);
        await WaitUntil(() => !window.IsBusy && window.NotSentPage.Visibility == Visibility.Collapsed && window.CurrentStep == 4,
            "Reconnected with code 2 straight to Step 4 Resume");
        Click(window.Next);
        await WaitUntil(() => !window.IsBusy && window.IsFinished, "Resumed import finished", TimeSpan.FromSeconds(60));
        Check(published && uploadedIds.Count == 3 && duplicateUploads == 0,
            $"Expected 3 uploaded photos with 0 duplicates (published={published}, uploaded={uploadedIds.Count}, dups={duplicateUploads})");
        steps.Add("mid-send-resumed-no-dups");
        return $"connect-mid-send ok ({(Strings.Uk ? "uk" : "en")})";
    }

    /// Real two-process window check for "No, another library":
    /// Launch 1 connects with code and clicks "No, another library".
    /// Launch 2 (fresh OurDays.exe process, same state-dir) opens with the persisted DPAPI key and verifies SameLibraryCard is NOT shown again.
    private static async Task<string> VerifyConnectNoLibraryAsync(MainWindow window, string url, bool firstLaunch, List<string> steps)
    {
        var json = new JsonSerializerOptions(JsonSerializerDefaults.Web);
        window.ComputerNameOverride = "FamilyPC";

        string albumId = "paper-coast-ui";
        byte[] secret = ConnectCode.Secret(ConnectCheckCode, albumId, ConnectCheckCertMark);
        var members = new[]
        {
            new Member("ivy", "Ivy", ["Iv"], "person"),
            new Member("kit", "Kit", ["Kit"], "person"),
            new Member("pip", "Pip", [], "pet")
        };
        var secureInfo = new AlbumInfo(2, "Paper Coast", members, AlbumId: albumId, Generation: 1765770000123456L,
            RecordsSenders: true, People: 1, Secure: new SecurePort(8780));
        var limits = new Limits(true, true, true, 40_000_000, 300, ["jpeg", "png", "heic", "webp"]);
        object historyReply = new
        {
            member = "ivy",
            libraries = new object[]
            {
                new
                {
                    source = "google-takeout",
                    library = "old-pc-library",
                    photos = new { from = (string?)null, to = "2025-12-01" },
                    videos = (object?)null,
                    members = new[] { "ivy" },
                    minimum = 1
                }
            }
        };

        WireReply JsonWire(object payload, HttpStatusCode status = HttpStatusCode.OK) =>
            new(JsonSerializer.SerializeToUtf8Bytes(payload, json), status, ConnectCheckCertMark);

        window.ConnectTestWire = _ => async (req, _) =>
        {
            string path = req.RequestUri!.AbsolutePath;
            if (path == "/api/import/info") return JsonWire(secureInfo);
            if (path == "/api/uploads/status") return JsonWire(limits);
            if (path == "/api/import/history")
                return req.Method == HttpMethod.Get ? JsonWire(historyReply) : JsonWire(new { });
            if (path == "/api/import/connect")
            {
                using var doc = JsonDocument.Parse(await req.Content!.ReadAsStringAsync());
                string hash = doc.RootElement.GetProperty("keyHash").GetString()!;
                string proof = doc.RootElement.GetProperty("proof").GetString()!;
                if (!string.Equals(proof, ConnectCode.AppProof(secret, hash), StringComparison.Ordinal))
                    return JsonWire(new { code = "code", error = "Wrong code" }, HttpStatusCode.Forbidden);
                string albumProof = ConnectCode.Hex(HMACSHA256.HashData(
                    secret, Encoding.UTF8.GetBytes($"album\n{hash}\n{ConnectCheckConnId}\nivy")));
                return JsonWire(new { connection = ConnectCheckConnId, member = "ivy", proof = albumProof }, HttpStatusCode.Created);
            }
            return JsonWire(new { error = "not found" }, HttpStatusCode.NotFound);
        };

        window.Google.IsChecked = true;
        Click(window.Next);
        await WaitUntil(() => window.CurrentStep == 1 && !window.IsBusy, "Step 1 scanned");
        window.Address.Text = url;
        Click(window.Next);
        await WaitUntil(() => window.CurrentStep == 2 && !window.IsBusy, "Step 2 connected");

        if (firstLaunch)
        {
            Click(window.OpenCodeLink);
            await WaitUntil(() => window.CodeEntryPanel.Visibility == Visibility.Visible, "Code field opened");
            window.CodeInput.Text = "1234 5678 9012";
            Click(window.UseCodeButton);
            await WaitUntil(() => !window.IsBusy && window.ConnectedPerson?.Id == "ivy", "Connected with code");
            await FlushRenderAsync(window);
            Check(window.SameLibraryCard.Visibility == Visibility.Visible,
                "First launch must offer 'Is this the same photo library?'");
            Click(window.SameLibraryNoButton);
            await WaitUntil(() => window.SameLibraryCard.Visibility == Visibility.Collapsed,
                "SameLibraryCard collapsed after No");
            Check(window.CurrentSelection?.StartDate == null,
                $"StartDate must stay null after 'No, another library', got {window.CurrentSelection?.StartDate}");
            steps.Add("same-library-no-saved");
            return "connect-no-library-1 ok";
        }

        await FlushRenderAsync(window);
        Check(window.ConnectedPerson?.Id == "ivy",
            $"Second launch must reconnect automatically with saved DPAPI key, got '{window.ConnectedPerson?.Id}'");
        Check(window.SameLibraryCard.Visibility == Visibility.Collapsed,
            "'No, another library' must not ask again after restarting the app");
        Check(window.CurrentSelection?.StartDate == null,
            $"StartDate must stay null after restart, got {window.CurrentSelection?.StartDate}");
        steps.Add("same-library-no-persisted");
        return "connect-no-library-2 ok";
    }

    private static Action ApplyTextScale(Window window, double factor)
    {
        var saved = new List<(DependencyObject Element, object Original)>();
        void Walk(DependencyObject node)
        {
            object local = node.ReadLocalValue(System.Windows.Documents.TextElement.FontSizeProperty);
            if (local != DependencyProperty.UnsetValue && local is double size)
            {
                saved.Add((node, local));
                node.SetValue(System.Windows.Documents.TextElement.FontSizeProperty, size * factor);
            }
            int count = VisualTreeHelper.GetChildrenCount(node);
            for (int i = 0; i < count; i++)
                Walk(VisualTreeHelper.GetChild(node, i));
        }
        Walk(window);
        return () =>
        {
            for (int i = saved.Count - 1; i >= 0; i--)
                saved[i].Element.SetValue(System.Windows.Documents.TextElement.FontSizeProperty, saved[i].Original);
        };
    }

    private static async Task TakeConnectShot(Window window, string? shotsDir, string name)
    {
        if (string.IsNullOrWhiteSpace(shotsDir)) return;
        await FlushRenderAsync(window);
        System.Windows.Input.Keyboard.ClearFocus();
        await Task.Delay(120);
        await FlushRenderAsync(window);

        var root = (FrameworkElement)window.Content;
        int w = Math.Max(1, (int)Math.Ceiling(root.ActualWidth));
        int h = Math.Max(1, (int)Math.Ceiling(root.ActualHeight));
        var bmp = new RenderTargetBitmap(w, h, 96, 96, PixelFormats.Pbgra32);
        var behind = new DrawingVisual();
        using (var dc = behind.RenderOpen())
            dc.DrawRectangle(window.Background, null, new Rect(0, 0, w, h));
        bmp.Render(behind);
        bmp.Render(root);

        var png = new PngBitmapEncoder();
        png.Frames.Add(BitmapFrame.Create(new FormatConvertedBitmap(bmp, PixelFormats.Bgr24, null, 0)));
        Directory.CreateDirectory(shotsDir);
        string path = Path.Combine(shotsDir, $"{(Strings.Uk ? "uk" : "en")}-{name}.png");
        using (var file = File.Create(path)) png.Save(file);
        long bytes = new FileInfo(path).Length;
        Check(bytes > 0 && bytes < 600 * 1024,
            $"Screenshot {Path.GetFileName(path)} exceeded 600 KB limit: {bytes:N0} bytes");
    }
}
