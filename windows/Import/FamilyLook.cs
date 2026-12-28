using System.Globalization;
using System.Net;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;

namespace OurDays.Import;

public sealed record LookCopy(byte[] Jpeg, DateOnly? Day, bool Guess);

public sealed record LookFindable(string[] Members, int Left, int? Rule);

public enum LookReplyKind
{
    Answers,
    Busy,
    ReaderFailed,
    Limit,
    Learning
}

public sealed record LookReply(
    LookReplyKind Kind,
    LookAnswer[]? Answers = null,
    int Left = 0,
    double WaitSeconds = 0);

public enum LookEnd
{
    Finished,
    /// Album does not know any requested person well enough yet.
    Learning,
    /// Daily quota reached; retry after RetryAfterUtc.
    Tomorrow,
    /// Face reader failed three times in a row.
    Broken,
    /// Album stopped answering after retries; answers received so far are preserved.
    Silent,
    /// User stopped the search; answers received so far are preserved.
    Stopped
}

public sealed record LookProgress(int All, int Done, int Family, int Unsure, bool Waiting);

public sealed record LookResult(
    LookEnd End,
    HashSet<string> Family,
    HashSet<string> Unsure,
    HashSet<string> Unanswered,
    LookProgress Progress,
    DateTimeOffset? RetryAfterUtc = null,
    int UnreadableCount = 0,
    int UnreadableHeicCount = 0);

public enum LookPictureKind { Copy, Nobody, Later }
public sealed record LookPicture(LookPictureKind Kind, byte[]? Jpeg = null, bool Guess = false)
{
    public static LookPicture Copy(byte[] jpeg, bool guess) => new(LookPictureKind.Copy, jpeg, guess);
    public static readonly LookPicture Nobody = new(LookPictureKind.Nobody);
    public static readonly LookPicture Later = new(LookPictureKind.Later);
}

public sealed partial class AlbumClient
{
    public const int LookMaxCopies = 8;
    public const int LookLongSide = 1600;
    public const int LookMaxBytes = 2_000_000;

    private sealed record FindableWire(string[] Members, int Left, int? Rule = null);
    private sealed record LookWireAnswer(LookAnswer[]? Answers = null, int? Left = null, string? Code = null, double? Wait = null);

    /// Asks GET /api/import/look whom the album knows well enough to search for.
    /// Never hits the network when this computer is not connected with a code.
    public async Task<LookFindable> FindableAsync(Uri address, CancellationToken stop = default)
    {
        if (string.IsNullOrWhiteSpace(ConnectedMember))
            return new LookFindable([], 0, null);
        var url = new Uri(Origin(address.AbsoluteUri), "api/import/look");
        try
        {
            var reply = await Request<FindableWire>(url, null, HttpStatusCode.OK, stop).ConfigureAwait(false);
            return new LookFindable(reply.Members ?? [], reply.Left, reply.Rule);
        }
        catch (StatusProblem sp) when (IsTransientStatus(sp.Code))
        {
            throw new HttpRequestException($"Transient look status {(int)sp.Code}", sp);
        }
        catch (ImportProblem ip) when (IsTransientProblem(ip, stop))
        {
            throw new HttpRequestException(ip.Message, ip);
        }
    }

    /// Sends up to 8 small JPEG copies to POST /api/import/look using the JSON-line + raw JPEG binary contract.
    /// Refuses to send anything unless connected with a code.
    public async Task<LookReply> LookAtAsync(
        Uri address,
        IReadOnlyList<LookCopy> copies,
        LookFor people,
        long generation,
        CancellationToken stop = default)
    {
        if (string.IsNullOrWhiteSpace(ConnectedMember) || string.IsNullOrWhiteSpace(ConnectedAlbumId)
            || copies.Count == 0 || copies.Count > LookMaxCopies)
            throw new ImportProblem("Connect with a code to search photos without names.");

        foreach (var c in copies)
        {
            if (c.Jpeg.Length is 0 or > LookMaxBytes)
                throw new ImportProblem("Small copy size is outside the /api/import/look limit.");
        }

        var headObj = new
        {
            albumId = ConnectedAlbumId,
            generation,
            members = people.Members,
            keepOut = people.KeepOut,
            minimum = people.Minimum,
            pictures = copies.Select(c => new
            {
                bytes = c.Jpeg.Length,
                date = c.Day?.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture),
                guess = c.Guess
            }).ToArray()
        };
        byte[] headBytes = JsonSerializer.SerializeToUtf8Bytes(headObj, Json);
        int totalBytes = headBytes.Length + 1 + copies.Sum(c => c.Jpeg.Length);
        byte[] payload = new byte[totalBytes];
        Buffer.BlockCopy(headBytes, 0, payload, 0, headBytes.Length);
        payload[headBytes.Length] = (byte)'\n';
        int offset = headBytes.Length + 1;
        foreach (var c in copies)
        {
            Buffer.BlockCopy(c.Jpeg, 0, payload, offset, c.Jpeg.Length);
            offset += c.Jpeg.Length;
        }

        var url = new Uri(Origin(address.AbsoluteUri), "api/import/look");
        using var request = new HttpRequestMessage(HttpMethod.Post, url)
        {
            Content = new ByteArrayContent(payload)
        };
        request.Content.Headers.ContentType = new MediaTypeHeaderValue("application/octet-stream");

        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(stop);
        deadline.CancelAfter(TimeSpan.FromMinutes(5));
        using var response = await http.SendAsync(request, deadline.Token).ConfigureAwait(false);
        byte[] respBytes = await response.Content.ReadAsByteArrayAsync(deadline.Token).ConfigureAwait(false);

        LookWireAnswer? parsed = null;
        try { parsed = JsonSerializer.Deserialize<LookWireAnswer>(respBytes, Json); }
        catch (JsonException) { }
        double wait = Math.Clamp(parsed?.Wait ?? 10.0, 1.0, 90_000.0);

        switch ((int)response.StatusCode, parsed?.Code)
        {
            case (200, _):
                if (parsed?.Answers == null || parsed.Answers.Length != copies.Count || parsed.Left == null
                    || parsed.Answers.Any(a => a is LookAnswer.Nobody or LookAnswer.Failed))
                    throw Unexpected();
                return new LookReply(LookReplyKind.Answers, parsed.Answers, parsed.Left.Value);
            case (409, "learning"):
                return new LookReply(LookReplyKind.Learning);
            case (409, _):
                throw new ImportProblem("The album changed. Connect again.");
            case (503, "busy"):
                return new LookReply(LookReplyKind.Busy, WaitSeconds: wait);
            case (503, "reader"):
                return new LookReply(LookReplyKind.ReaderFailed, WaitSeconds: wait);
            case (429, "limit"):
                return new LookReply(LookReplyKind.Limit, WaitSeconds: wait);
            case (408, _) or (502, _) or (503, _) or (504, _):
                throw new HttpRequestException($"Transient look status {(int)response.StatusCode}");
            default:
                throw Unexpected();
        }
    }
}

/// Runs one resumable /api/import/look pass over unnamed local photos:
/// - Never runs without a code or while the album is learning.
/// - Never sends any unticked photo as a small copy.
/// - Writes every answer immediately to LookList so Stop or Silent preserves all progress.
/// - Ends cleanly as LookEnd.Silent after 3 consecutive unanswered attempts.
public sealed class FamilyLookRunner
{
    public const int MaxSilentTries = 3;
    public const int MaxReaderFailures = 3;

    private readonly AlbumClient client;
    private readonly Destination destination;
    private readonly LookFor people;
    private readonly LookList list;
    private readonly Func<Photo, CancellationToken, Task<LookPicture>> readCopy;
    private readonly Action<LookProgress>? onProgress;
    private readonly Action<Dictionary<string, LookAnswer>>? onNoted;

    public Func<TimeSpan, CancellationToken, Task> Delay { get; set; } = (d, ct) => Task.Delay(d, ct);
    public Func<DateTimeOffset> Now { get; set; } = () => DateTimeOffset.UtcNow;

    private FamilyLookRunner(
        AlbumClient client,
        Destination destination,
        LookFor people,
        LookList list,
        Func<Photo, CancellationToken, Task<LookPicture>> readCopy,
        Action<LookProgress>? onProgress,
        Action<Dictionary<string, LookAnswer>>? onNoted)
    {
        this.client = client;
        this.destination = destination;
        this.people = people;
        this.list = list;
        this.readCopy = readCopy;
        this.onProgress = onProgress;
        this.onNoted = onNoted;
    }

    /// Returns null unless connected with a code matching this album's ID and generation.
    public static FamilyLookRunner? Create(
        AlbumClient client,
        Destination destination,
        LookFor people,
        LookList list,
        Func<Photo, CancellationToken, Task<LookPicture>> readCopy,
        Action<LookProgress>? onProgress = null,
        Action<Dictionary<string, LookAnswer>>? onNoted = null)
    {
        if (string.IsNullOrWhiteSpace(client.ConnectedMember)
            || string.IsNullOrWhiteSpace(destination.Info.AlbumId)
            || destination.Info.Generation == null
            || !string.Equals(client.ConnectedAlbumId, destination.Info.AlbumId, StringComparison.Ordinal)
            || people.Members.Length == 0)
            return null;
        return new FamilyLookRunner(client, destination, people, list, readCopy, onProgress, onNoted);
    }

    /// Selects eligible unnamed photos from the selection, excluding every photo that was unticked,
    /// blocked, trashed, or already has named people labels.
    public static Photo[] EligibleUnnamedPhotos(
        Selection selection,
        IReadOnlySet<string> untickedRelatives,
        IReadOnlySet<string>? alreadySentRelatives = null,
        bool wholeLibrary = false)
    {
        var results = new List<Photo>();
        foreach (var photo in selection.Library.Photos)
        {
            if (photo.Data.People.Length > 0) continue;
            if (photo.Data.Trashed == true) continue;
            if (!selection.IncludeArchived && photo.Data.Archived == true) continue;
            if (selection.IsBlocked(photo)) continue;
            if (untickedRelatives.Contains(photo.Relative)) continue;
            if (alreadySentRelatives != null && alreadySentRelatives.Contains(photo.Relative)) continue;
            if (!wholeLibrary && !selection.CanChoose(photo)) continue;
            results.Add(photo);
        }
        return results
            .OrderByDescending(p => EffectiveDay(p) ?? DateOnly.MinValue)
            .ThenByDescending(p => p.Relative, StringComparer.Ordinal)
            .ToArray();
    }

    public static bool IsHeic(Photo photo) =>
        photo.Extension is ".heic" or ".heif";

    /// Returns the relative paths of photos in `library` that this app has already sent to this album
    /// (matching receipt revision with non-failed outcome, or already sent in an active delivery).
    public static HashSet<string> AlreadySentRelatives(Library library, string localKey, SavedAlbumState? saved)
    {
        var sent = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        if (saved == null) return sent;
        bool hasReceipts = saved.Receipts.Count > 0;
        bool hasDelivery = saved.Delivery?.Sent.Length > 0;
        if (!hasReceipts && !hasDelivery) return sent;

        string key = library.LibraryId(localKey);
        Dictionary<string, string>? deliveryRevs = hasDelivery
            ? saved.Delivery!.Sent.ToDictionary(s => s.Id, s => s.Revision, StringComparer.Ordinal)
            : null;

        foreach (var photo in library.Photos)
        {
            string id = Library.Digest(key + "\n" + photo.Relative);
            if (saved.Receipts.TryGetValue(id, out var receipt)
                && string.Equals(receipt.Revision, photo.Revision, StringComparison.Ordinal)
                && !string.Equals(receipt.Outcome, "failed", StringComparison.OrdinalIgnoreCase))
            {
                sent.Add(photo.Relative);
                continue;
            }
            if (deliveryRevs != null
                && deliveryRevs.TryGetValue(id, out string? sentRev)
                && string.Equals(sentRev, photo.Revision, StringComparison.Ordinal))
            {
                sent.Add(photo.Relative);
            }
        }
        return sent;
    }

    public static DateOnly? EffectiveDay(Photo photo)
    {
        if (photo.Data.TakenAt is { } taken)
            return DateOnly.FromDateTime(taken.ToLocalTime().DateTime);
        return photo.ExifDay;
    }

    public static string EndSentence(LookEnd end, DateTimeOffset? retryAfterUtc, bool uk) => end switch
    {
        LookEnd.Learning => ImportStateText(uk,
            "Later the album can look for your family in photos without names. It needs more photos with names first.",
            "Згодом альбом зможе шукати вашу родину на фото без імен. Спершу йому потрібно більше фото з іменами."),
        LookEnd.Silent => ImportStateText(uk,
            "The album does not answer. The next import looks at the rest.",
            "Альбом не відповідає. Решту перегляне наступний імпорт."),
        LookEnd.Broken => ImportStateText(uk,
            "The album cannot look at photos at the moment. The next import tries again. If it happens again, ask an administrator to check face recognition.",
            "Альбом зараз не може переглядати фото. Наступний імпорт спробує ще раз. Якщо це повториться, попросіть адміністратора перевірити розпізнавання облич."),
        LookEnd.Tomorrow => FormatTomorrow(retryAfterUtc, uk),
        LookEnd.Stopped => ImportStateText(uk,
            "Search stopped. Your choices and the answers so far are saved.",
            "Пошук зупинено. Ваш вибір і вже отримані відповіді збережено."),
        _ => ""
    };

    private static string FormatTomorrow(DateTimeOffset? retryAfterUtc, bool uk)
    {
        if (retryAfterUtc is not { } at)
            return ImportStateText(uk,
                "That is enough for one day. Try again tomorrow.",
                "На сьогодні досить. Спробуйте знову завтра.");
        var local = at.ToLocalTime();
        var culture = CultureInfo.GetCultureInfo(uk ? "uk-UA" : "en-GB");
        string when = local.ToString("d MMMM, HH:mm", culture);
        return ImportStateText(uk,
            $"That is enough for one day. An import after {when} looks at the rest.",
            $"На сьогодні досить. Решту перегляне імпорт після {when}.");
    }

    public static string UnreadableSentence(int unreadableCount, int unreadableHeicCount, bool uk)
    {
        if (unreadableCount <= 0) return "";
        string count = unreadableCount.ToString("N0", CultureInfo.GetCultureInfo(uk ? "uk-UA" : "en-US"));
        string baseText = unreadableCount == 1
            ? ImportStateText(uk,
                "1 photo could not be opened and was left for later.",
                "1 фото не вдалося відкрити — його залишено на потім.")
            : ImportStateText(uk,
                $"{count} photos could not be opened and were left for later.",
                $"Не вдалося відкрити фото ({count}) — їх залишено на потім.");
        if (unreadableHeicCount <= 0) return baseText;
        return baseText + " " + ImportStateText(uk,
            "Install the HEIF and HEVC extensions from Microsoft Store to read iPhone HEIC photos.",
            "Щоб читати фото HEIC з iPhone, установіть розширення HEIF та HEVC із Microsoft Store.");
    }

    private static string ImportStateText(bool uk, string en, string ukText) => uk ? ukText : en;

    public async Task<LookResult> RunAsync(
        IReadOnlyList<Photo> candidates,
        IReadOnlySet<string> untickedRelatives,
        CancellationToken stop = default)
    {
        // Defense-in-depth: never read or send any unticked photo even if caller passed it.
        var photos = candidates.Where(p => !untickedRelatives.Contains(p.Relative)).ToArray();
        int total = photos.Length, done = 0, familyCount = 0, unsureCount = 0;

        LookFindable findable;
        try
        {
            findable = await CallWithSilentRetriesAsync(() => client.FindableAsync(destination.Address, stop), stop).ConfigureAwait(false);
        }
        catch (OperationCanceledException) when (stop.IsCancellationRequested)
        {
            return new LookResult(LookEnd.Stopped, [], [], photos.Select(p => p.Relative).ToHashSet(StringComparer.OrdinalIgnoreCase),
                new LookProgress(total, 0, 0, 0, false));
        }
        catch (Exception)
        {
            return new LookResult(LookEnd.Silent, [], [], photos.Select(p => p.Relative).ToHashSet(StringComparer.OrdinalIgnoreCase),
                new LookProgress(total, 0, 0, 0, false));
        }

        if (!findable.Members.Any(m => people.Members.Contains(m, StringComparer.Ordinal)))
        {
            return new LookResult(LookEnd.Learning, [], [], photos.Select(p => p.Relative).ToHashSet(StringComparer.OrdinalIgnoreCase),
                new LookProgress(total, 0, 0, 0, false));
        }

        var scope = new LookScope(destination.Info.AlbumId!, people, findable.Members, findable.Rule);
        var answers = list.Load();
        var open = new List<Photo>();
        var retryAlone = new List<Photo>();
        var cachedBefore = new Dictionary<string, LookAnswer>(StringComparer.OrdinalIgnoreCase);

        void CountAnswer(LookAnswer a)
        {
            done++;
            if (a == LookAnswer.Family) familyCount++;
            else if (a == LookAnswer.Unsure) unsureCount++;
        }

        foreach (var photo in photos)
        {
            if (answers.Answer(photo.Relative, photo.Revision, scope) is { } cached)
            {
                CountAnswer(cached);
                cachedBefore[photo.Relative] = cached;
            }
            else if (answers.Tries(photo.Relative, photo.Revision) > 0)
            {
                retryAlone.Add(photo);
            }
            else
            {
                open.Add(photo);
            }
        }

        if (cachedBefore.Count > 0) onNoted?.Invoke(cachedBefore);
        onProgress?.Invoke(new LookProgress(total, done, familyCount, unsureCount, false));

        void Note(IEnumerable<(Photo Photo, LookAnswer Answer)> found)
        {
            var batch = found.ToArray();
            if (batch.Length == 0) return;
            list.Add(batch.Select(x => (x.Photo.Relative, x.Photo.Revision, x.Answer)), scope, answers);
            var map = new Dictionary<string, LookAnswer>(StringComparer.OrdinalIgnoreCase);
            foreach (var (p, a) in batch)
            {
                CountAnswer(a);
                map[p.Relative] = a;
            }
            onNoted?.Invoke(map);
        }

        var queue = new Stack<(Photo Photo, bool Alone)>();
        for (int i = retryAlone.Count - 1; i >= 0; i--) queue.Push((retryAlone[i], true));
        for (int i = open.Count - 1; i >= 0; i--) queue.Push((open[i], false));

        int left = findable.Left;
        int readerFailures = 0;
        int unreadableCount = 0;
        int unreadableHeicCount = 0;
        bool anyAnswered = false;
        var waiting = new List<(Photo Photo, LookCopy Copy)>();
        var doubtful = new List<Photo>();
        var end = LookEnd.Finished;
        DateTimeOffset? retryAfterUtc = null;

        try
        {
            while (queue.Count > 0 || waiting.Count > 0)
            {
                stop.ThrowIfCancellationRequested();
                bool retryingSame = waiting.Count > 0;
                bool alone = !retryingSame && queue.Peek().Alone;
                int batchCap = alone ? 1 : Math.Max(1, Math.Min(AlbumClient.LookMaxCopies, left > 0 ? left : AlbumClient.LookMaxCopies));

                while (!retryingSame && waiting.Count < batchCap && queue.Count > 0 && queue.Peek().Alone == alone)
                {
                    stop.ThrowIfCancellationRequested();
                    var (photo, _) = queue.Pop();
                    var pic = await readCopy(photo, stop).ConfigureAwait(false);
                    switch (pic.Kind)
                    {
                        case LookPictureKind.Copy when pic.Jpeg is { Length: > 0 }:
                            waiting.Add((photo, new LookCopy(pic.Jpeg, EffectiveDay(photo), pic.Guess)));
                            break;
                        case LookPictureKind.Nobody:
                            Note([(photo, LookAnswer.Nobody)]);
                            onProgress?.Invoke(new LookProgress(total, done, familyCount, unsureCount, false));
                            break;
                        case LookPictureKind.Later:
                            unreadableCount++;
                            if (IsHeic(photo)) unreadableHeicCount++;
                            break;
                    }
                }

                if (waiting.Count == 0) continue;
                stop.ThrowIfCancellationRequested();

                LookReply reply;
                try
                {
                    reply = await CallWithSilentRetriesAsync(
                        () => client.LookAtAsync(destination.Address, waiting.Select(w => w.Copy).ToArray(), people, destination.Info.Generation!.Value, stop),
                        stop).ConfigureAwait(false);
                }
                catch (OperationCanceledException) when (stop.IsCancellationRequested)
                {
                    end = LookEnd.Stopped;
                    break;
                }
                catch (Exception)
                {
                    end = LookEnd.Silent;
                    break;
                }

                switch (reply.Kind)
                {
                    case LookReplyKind.Answers:
                        var combined = doubtful.Select(d => (d, LookAnswer.Failed))
                            .Concat(waiting.Zip(reply.Answers!, (w, a) => (w.Photo, a)));
                        Note(combined);
                        doubtful.Clear();
                        waiting.Clear();
                        readerFailures = 0;
                        anyAnswered = true;
                        left = reply.Left;
                        onProgress?.Invoke(new LookProgress(total, done, familyCount, unsureCount, false));
                        break;

                    case LookReplyKind.ReaderFailed:
                        if (alone) doubtful.Add(waiting[0].Photo);
                        else Note(waiting.Select(w => (w.Photo, LookAnswer.Failed)));
                        waiting.Clear();
                        readerFailures++;
                        if (readerFailures >= MaxReaderFailures)
                        {
                            end = LookEnd.Broken;
                            goto FinishedLoop;
                        }
                        break;

                    case LookReplyKind.Busy:
                        onProgress?.Invoke(new LookProgress(total, done, familyCount, unsureCount, Waiting: true));
                        await Delay(TimeSpan.FromSeconds(reply.WaitSeconds), stop).ConfigureAwait(false);
                        onProgress?.Invoke(new LookProgress(total, done, familyCount, unsureCount, Waiting: false));
                        break;

                    case LookReplyKind.Limit:
                        if (waiting.Count > 1)
                        {
                            try
                            {
                                var refreshed = await client.FindableAsync(destination.Address, stop).ConfigureAwait(false);
                                if (refreshed.Left > 0 && refreshed.Left < waiting.Count)
                                {
                                    for (int i = waiting.Count - 1; i >= refreshed.Left; i--)
                                        queue.Push((waiting[i].Photo, false));
                                    waiting.RemoveRange(refreshed.Left, waiting.Count - refreshed.Left);
                                    left = refreshed.Left;
                                    continue;
                                }
                            }
                            catch (OperationCanceledException) when (stop.IsCancellationRequested) { throw; }
                            catch (Exception) { }
                        }
                        end = LookEnd.Tomorrow;
                        retryAfterUtc = Now().AddSeconds(reply.WaitSeconds);
                        goto FinishedLoop;

                    case LookReplyKind.Learning:
                        end = LookEnd.Learning;
                        goto FinishedLoop;
                }
            }

            if (end == LookEnd.Finished && anyAnswered && doubtful.Count > 0)
                Note(doubtful.Select(d => (d, LookAnswer.Failed)));
        }
        catch (OperationCanceledException) when (stop.IsCancellationRequested)
        {
            end = LookEnd.Stopped;
        }

    FinishedLoop:
        var familySet = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var unsureSet = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var unansweredSet = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var photo in photos)
        {
            var ans = answers.Answer(photo.Relative, photo.Revision, scope);
            if (ans == LookAnswer.Family) familySet.Add(photo.Relative);
            else if (ans == LookAnswer.Unsure) unsureSet.Add(photo.Relative);
            else if (ans is null or LookAnswer.Failed) unansweredSet.Add(photo.Relative);
        }
        var finalProgress = new LookProgress(total, done, familySet.Count, unsureSet.Count, false);
        onProgress?.Invoke(finalProgress);
        return new LookResult(end, familySet, unsureSet, unansweredSet, finalProgress, retryAfterUtc,
            unreadableCount, unreadableHeicCount);
    }

    private async Task<T> CallWithSilentRetriesAsync<T>(Func<Task<T>> call, CancellationToken stop)
    {
        Exception? last = null;
        for (int attempt = 1; attempt <= MaxSilentTries; attempt++)
        {
            stop.ThrowIfCancellationRequested();
            try
            {
                return await call().ConfigureAwait(false);
            }
            catch (OperationCanceledException) when (stop.IsCancellationRequested)
            {
                throw;
            }
            catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException or IOException)
            {
                last = ex;
                if (attempt < MaxSilentTries)
                    await Delay(TimeSpan.FromSeconds(attempt * 2), stop).ConfigureAwait(false);
            }
        }
        throw last ?? new HttpRequestException("Album did not answer.");
    }
}
