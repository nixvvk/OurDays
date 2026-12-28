namespace OurDays.Import;

public enum SelectionOutcome { Ready, OnlyAlone, NoMatch, Blocked }
public readonly record struct EvaluationEntry(string MemberId, string Rule, bool IsPet = false);

public sealed record Member(string Id, string Name, string[] Aliases, string Kind, string? Group = null)
{
    public static readonly string[] GroupOrder = ["family", "relatives", "friends", "pets"];
    public bool IsPet => string.Equals(EffectiveGroup, "pets", StringComparison.OrdinalIgnoreCase)
        || string.Equals(Kind, "pet", StringComparison.OrdinalIgnoreCase);
    public string EffectiveGroup => Group != null && GroupOrder.Contains(Group, StringComparer.OrdinalIgnoreCase)
        ? Group.ToLowerInvariant()
        : string.Equals(Kind, "pet", StringComparison.OrdinalIgnoreCase) ? "pets" : "family";
    public bool Matches(string label) => Aliases.Append(Name).Contains(label, StringComparer.OrdinalIgnoreCase);
    public override string ToString() => IsPet ? Name + " (pet)" : Name;
}

public sealed record ExactMatchSummary(
    int AlreadyInAlbum,
    int NamesToAdd,
    int LinksOnly,
    int NeedUpload,
    int UnresolvedOrHidden,
    bool Available);

public sealed record SecurePort(int Port);

public sealed record AlbumInfo(
    int Contract,
    string Album,
    Member[] Members,
    int? Photos = null,
    string? Newest = null,
    bool RecordsSenders = false,
    string? AlbumId = null,
    long? Generation = null,
    bool Scans = false,
    int? Update = null,
    string[]? UpdateModes = null,
    long? CatalogRevision = null,
    int? PageSize = null,
    bool BackgroundImport = false,
    bool ProcessingProgress = false,
    bool UnlabelledImport = false,
    bool FaceReader = false,
    bool CreateMembers = false,
    bool MinimumMembers = false,
    int? People = null,
    SecurePort? Secure = null,
    bool FileTime = false,
    bool SuggestMembers = false)
{
    public bool SupportsExactComparison =>
        Update == 1
        && !string.IsNullOrWhiteSpace(AlbumId)
        && Generation != null
        && CatalogRevision != null
        && (PageSize ?? 0) > 0
        && UpdateModes?.Contains("exact", StringComparer.Ordinal) == true;

    public bool CanCheckNames =>
        Update == 1
        && !string.IsNullOrWhiteSpace(AlbumId)
        && Generation != null
        && CatalogRevision != null
        && (PageSize ?? 0) > 0
        && UpdateModes?.Contains("names", StringComparer.Ordinal) == true;

    public bool SupportsCreateMembers =>
        CreateMembers
        && !string.IsNullOrWhiteSpace(AlbumId)
        && Generation != null;

    public DateOnly? SuggestedStartDate(bool hasHistory)
    {
        if (hasHistory || Photos is not > 0 || string.IsNullOrWhiteSpace(Newest)) return null;
        return DateOnly.TryParseExact(Newest, "yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture,
            System.Globalization.DateTimeStyles.None, out var day)
            ? day.AddDays(-30)
            : null;
    }
}
public sealed record Limits(bool Enabled, bool IndexReady, bool KeepsOriginals, long MaxFileBytes, int MaxBatch, string[] Formats);
public sealed record Destination(Uri Address, AlbumInfo Info, Limits Limits);

public sealed record LabelRule(string Label, int Count)
{
    public Member? Include { get; set; }
    public bool WithOthers { get; set; }
    public bool KeepOut { get; set; }
}

public sealed record ScanSettings(int? Year, string Folder);
public sealed record Choice(Photo Photo, string[] Members, string? FallbackDate, bool Recognize = false);
public sealed class Selection
{
    public Library Library { get; }
    public Destination Album { get; }
    public IReadOnlyDictionary<string, LabelRule> Rules { get; }
    public KeptOut? KeptOut { get; internal set; }     // for videos: what the album hears about people to keep out
    private readonly Dictionary<Photo, Choice> chosen = [];
    private readonly HashSet<Photo> excluded = [];
    private readonly Dictionary<Photo, Choice?> aloneOnly = [];
    private readonly Dictionary<Photo, Choice?> tooFew = [];         // left out by "At least two" and by nothing else
    private readonly HashSet<Photo> removedByUser = [];
    private readonly HashSet<Photo> available;
    private readonly Dictionary<string, bool> memberWithOthers = new(StringComparer.Ordinal);
    private TimeZoneInfo defaultZone = TimeZoneInfo.Local;
    private readonly Dictionary<Photo, TimeZoneInfo> tripZones = [];
    public DateOnly? StartDate { get; private set; }
    public string? SenderId { get; private set; }
    public bool SenderChosen { get; private set; }
    public bool IncludePets { get; set; } = true;
    public bool IncludeArchived { get; private set; } = false;
    public bool IncludeUnlabelled { get; private set; } = false;
    // How many included people a photo needs, 1 or 2. An included pet counts as one of them.
    public int Minimum { get; private set; } = 1;
    // Only the album can count the people in photos without names, after it has recognised them.
    public bool AllowsUnlabelled => Album.Info.UnlabelledImport && (Minimum == 1 || Album.Info.MinimumMembers);
    internal int? BatchMinimum => Minimum == 2 && Album.Info.MinimumMembers ? 2 : null;
    public ScanSettings? Scans { get; private set; }
    public Member[] MembersByGroup => Album.Info.Members
        .Select((m, index) => (m, index, rank: Array.IndexOf(Member.GroupOrder, m.EffectiveGroup)))
        .OrderBy(x => x.rank < 0 ? Member.GroupOrder.Length : x.rank)
        .ThenBy(x => x.index)
        .Select(x => x.m)
        .ToArray();
    public Member[] PersonSenders => MembersByGroup
        .Where(m => !m.IsPet)
        .ToArray();
    public int Count => chosen.Count;
    public int UnlabelledSelectedCount => chosen.Values.Count(c => c.Recognize);
    // This selection belongs to one connected album. No answer is different from zero matches.
    public int? Known { get; internal set; }
    public ExactMatchSummary? ExactMatch { get; internal set; }
    public int StillToCheck => Known.HasValue ? 0 : Count;
    public void ClearComparison() { Known = null; ExactMatch = null; }
    public int Blocked => excluded.Count;
    public int TrashedCount => available.Count(p => p.Data.Trashed == true);
    public int ArchivedCount => available.Count(p => p.Data.Trashed != true && p.Data.Archived == true);
    public int FavoritedCount => available.Count(p => p.Data.Trashed != true && p.Data.Favorited == true);
    public int SkippedAlone => aloneOnly.Count;
    public IReadOnlyList<Photo> AlonePhotos => Library.Photos.Where(aloneOnly.ContainsKey).ToArray();
    public int SkippedFew => tooFew.Values.Count(c => c?.Recognize != true);
    public IReadOnlyList<Photo> FewPhotos => Library.Photos.Where(p => tooFew.TryGetValue(p, out var c) && c?.Recognize != true).ToArray();
    public int UnlabelledHeldBack => tooFew.Values.Count(c => c?.Recognize == true);
    public bool IsAloneOnly(Photo photo) => aloneOnly.ContainsKey(photo);
    public int Unsupported => Library.Photos.Count - available.Count;
    public int BeforeStartDate => StartDate == null ? 0 : available.Count(p => !excluded.Contains(p) && p.Data.Trashed != true && (IncludeArchived || p.Data.Archived != true) && !MatchesStartDate(p));
    // Not chosen, because more than one file of the export could describe it, or because its details cannot be read.
    public int UnclearDetails => !Library.IsTakeout ? 0 : available.Count(p => p.Data.Status is Match.Ambiguous or Match.Invalid
        && !excluded.Contains(p) && p.Data.Trashed != true && (IncludeArchived || p.Data.Archived != true) && MatchesStartDate(p)
        && !chosen.ContainsKey(p) && !aloneOnly.ContainsKey(p));
    public Choice? Get(Photo photo) => chosen.GetValueOrDefault(photo);
    public bool CanChoose(Photo photo) => available.Contains(photo)
        && photo.Data.Trashed != true
        && (IncludeArchived || photo.Data.Archived != true)
        && !excluded.Contains(photo)
        && MatchesStartDate(photo);
    public bool IsBlocked(Photo photo) => excluded.Contains(photo) || photo.Data.Trashed == true || Veto(photo);
    public string DefaultTimeZoneId => defaultZone.Id;

    public void SetIncludeArchived(bool include)
    {
        if (IncludeArchived == include) return;
        ClearComparison();
        IncludeArchived = include;
        if (!include)
        {
            foreach (var photo in chosen.Keys.Where(p => p.Data.Archived == true).ToArray())
                chosen.Remove(photo);
            foreach (var photo in aloneOnly.Keys.Concat(tooFew.Keys).Where(p => p.Data.Archived == true).ToArray())
                LeaveOut(photo);
        }
    }

    public void SetIncludePets(bool include)
    {
        if (IncludePets == include) return;
        ClearComparison();
        IncludePets = include;
    }

    public void SetIncludeUnlabelled(bool include)
    {
        if (include && !Album.Info.UnlabelledImport)
            throw new ImportProblem("Update the album server to import photos without names. No photos sent.");
        if (IncludeUnlabelled == include) return;
        ClearComparison();
        IncludeUnlabelled = include;
        if (!include)
        {
            foreach (var photo in chosen.Where(kv => kv.Value.Recognize).Select(kv => kv.Key).ToArray())
                chosen.Remove(photo);
            foreach (var photo in tooFew.Where(kv => kv.Value?.Recognize == true).Select(kv => kv.Key).ToArray())
                tooFew.Remove(photo);
        }
    }

    // Afterwards the choices have to be made again: ApplyRules, or ReapplyWithOthersToChoices for a folder without labels.
    public void SetMinimum(int people)
    {
        if (people is not (1 or 2)) throw new ArgumentOutOfRangeException(nameof(people));
        if (Minimum == people) return;
        ClearComparison();
        Minimum = people;
    }

    private void LeaveOut(Photo photo)
    {
        chosen.Remove(photo);
        aloneOnly.Remove(photo);
        tooFew.Remove(photo);
    }

    // Send this photo, or keep the choice beside it for the case that the rule changes.
    private SelectionOutcome Place(Photo photo, Choice choice, IReadOnlyList<Member> members)
    {
        LeaveOut(photo);
        var outcome = !choice.Recognize ? EvaluateManualMembers(members)
            : AllowsUnlabelled ? SelectionOutcome.Ready : SelectionOutcome.NoMatch;
        if (outcome == SelectionOutcome.Ready) chosen[photo] = choice;
        else if (outcome == SelectionOutcome.OnlyAlone) aloneOnly[photo] = choice;
        else if (Minimum > 1 && (choice.Recognize || Evaluate(members, 1) == SelectionOutcome.Ready)) tooFew[photo] = choice;
        else return outcome;
        removedByUser.Remove(photo);
        return outcome;
    }

    public bool IsMemberWithOthers(string memberId) => memberWithOthers.GetValueOrDefault(memberId);

    public void SetMemberWithOthers(string memberId, bool withOthers)
    {
        var member = Album.Info.Members.FirstOrDefault(m => string.Equals(m.Id, memberId, StringComparison.Ordinal));
        if (member == null || member.IsPet) return;
        ClearComparison();
        if (withOthers) memberWithOthers[member.Id] = true;
        else memberWithOthers.Remove(member.Id);
    }

    public static SelectionOutcome EvaluateEntries(
        IEnumerable<EvaluationEntry> entries,
        bool detectedPet = false,
        bool includePets = true,
        int minimum = 1)
    {
        var includedHumans = new HashSet<string>(StringComparer.Ordinal);
        var restrictedHumans = new HashSet<string>(StringComparer.Ordinal);
        bool hasPetCard = false;

        foreach (var entry in entries)
        {
            if (string.Equals(entry.Rule, "exclude", StringComparison.OrdinalIgnoreCase))
                return SelectionOutcome.Blocked;
            if (entry.IsPet)
            {
                // Any non-excluded pet card (include, withOthers, or neutral/No rule) counts as one allowed pet.
                hasPetCard = true;
                continue;
            }
            bool isInclude = string.Equals(entry.Rule, "include", StringComparison.OrdinalIgnoreCase);
            bool isWithOthers = string.Equals(entry.Rule, "withOthers", StringComparison.OrdinalIgnoreCase);
            if (!isInclude && !isWithOthers) continue;
            if (string.IsNullOrWhiteSpace(entry.MemberId)) continue;
            if (isWithOthers)
            {
                restrictedHumans.Add(entry.MemberId);
                includedHumans.Remove(entry.MemberId);
            }
            else if (!restrictedHumans.Contains(entry.MemberId))
            {
                includedHumans.Add(entry.MemberId);
            }
        }

        bool hasAllowedPet = includePets && (hasPetCard || detectedPet);
        int humanCount = includedHumans.Count + restrictedHumans.Count;
        int totalQualified = humanCount + (hasAllowedPet ? 1 : 0);
        if (totalQualified == 0) return SelectionOutcome.NoMatch;
        if (includedHumans.Count == 0 && !hasAllowedPet && restrictedHumans.Count == 1)
            return SelectionOutcome.OnlyAlone;
        return totalQualified >= Math.Max(1, minimum)
            ? SelectionOutcome.Ready
            : SelectionOutcome.NoMatch;
    }

    public Member[] ConflictingRuleMembers()
    {
        var rulesByMember = new Dictionary<string, (bool sawInclude, bool sawWithOthers)>(StringComparer.Ordinal);
        foreach (var rule in Rules.Values)
        {
            if (rule.KeepOut || rule.Include == null || rule.Include.IsPet) continue;
            var cur = rulesByMember.GetValueOrDefault(rule.Include.Id);
            if (rule.WithOthers) cur.sawWithOthers = true;
            else cur.sawInclude = true;
            rulesByMember[rule.Include.Id] = cur;
        }
        return MembersByGroup
            .Where(m => rulesByMember.TryGetValue(m.Id, out var c) && c.sawInclude && c.sawWithOthers)
            .ToArray();
    }

    private HashSet<string> EffectiveWithOthersMembers()
    {
        var strict = new HashSet<string>(StringComparer.Ordinal);
        if (Library.IsTakeout)
        {
            foreach (var rule in Rules.Values)
            {
                if (!rule.KeepOut && rule.Include != null && !rule.Include.IsPet && rule.WithOthers)
                    strict.Add(rule.Include.Id);
            }
        }
        else
        {
            foreach (var kv in memberWithOthers)
            {
                if (kv.Value) strict.Add(kv.Key);
            }
        }
        return strict;
    }

    public string[] AloneOnlyMemberNames()
    {
        var strict = EffectiveWithOthersMembers();
        var ids = new HashSet<string>(StringComparer.Ordinal);
        foreach (var (photo, savedChoice) in aloneOnly)
        {
            if (savedChoice != null)
            {
                foreach (var id in savedChoice.Members)
                    if (strict.Contains(id)) ids.Add(id);
            }
            else
            {
                foreach (var label in photo.Data.People)
                {
                    if (Rules.TryGetValue(label, out var r) && !r.KeepOut && r.Include != null && strict.Contains(r.Include.Id))
                        ids.Add(r.Include.Id);
                }
            }
        }
        if (ids.Count == 0)
        {
            foreach (var id in strict) ids.Add(id);
        }
        return MembersByGroup.Where(m => ids.Contains(m.Id)).Select(m => m.Name).ToArray();
    }

    public DateOnly? EffectiveDate(Photo photo)
    {
        if (Scans != null) return null;
        if (photo.ExifDay is { } exif) return exif;
        if (photo.Data.TakenAt is { } instant)
        {
            var local = TimeZoneInfo.ConvertTime(instant, tripZones.GetValueOrDefault(photo, defaultZone));
            return DateOnly.FromDateTime(local.DateTime);
        }
        if (Get(photo)?.FallbackDate is { Length: >= 10 } fallback
            && DateOnly.TryParseExact(fallback[..10], "yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture,
                System.Globalization.DateTimeStyles.None, out var day))
            return day;
        return null;
    }

    public Dictionary<string, string> CurrentPeopleRules()
    {
        var map = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        foreach (var rule in Rules.Values)
        {
            if (rule.KeepOut) map[rule.Label] = "exclude";
            else if (rule.Include != null)
                map[rule.Label] = !rule.Include.IsPet && rule.WithOthers ? "withOthers" : "include";
        }
        return map;
    }

    /// Newest capture day across this export/folder up to `upTo` (ignoring future camera clocks and scans).
    public DateOnly? NewestCaptureDay(DateOnly upTo, Selection? videoReview = null, bool includePhotos = true, bool includeVideos = false)
    {
        if (Scans != null) return null;
        DateOnly? newest = null;
        void Scan(Selection source)
        {
            foreach (var item in source.Library.Photos)
            {
                if (source.EffectiveDate(item) is not { } day || day > upTo) continue;
                if (newest == null || day > newest.Value) newest = day;
            }
        }
        if (includePhotos) Scan(this);
        if (includeVideos && videoReview != null) Scan(videoReview);
        return newest;
    }

    public bool MatchesStartDate(Photo photo) =>
        Scans != null || StartDate == null || (EffectiveDate(photo) is { } day && day >= StartDate.Value);

    // Known to be from before the start date. A file without a date from Google is not.
    internal bool TooEarly(Metadata data) => Scans == null && StartDate is { } start && data.TakenAt is { } taken
        && DateOnly.FromDateTime(TimeZoneInfo.ConvertTime(taken, defaultZone).DateTime) < start;

    public static string SanitizeScanFolder(string? raw)
    {
        if (string.IsNullOrWhiteSpace(raw)) return "Scans";
        var chars = raw.Trim()
            .Where(c => !char.IsControl(c) && c != '/' && c != '\\' && c != ':')
            .ToArray();
        var clean = new string(chars).Trim();
        if (clean.Length > 160) clean = clean[..160].Trim();
        return string.IsNullOrEmpty(clean) ? "Scans" : clean;
    }

    public void SetScans(bool enabled, int? year, string? folder = null)
    {
        ClearComparison();
        if (!enabled)
        {
            Scans = null;
            return;
        }
        if (!Album.Info.Scans)
            throw new ImportProblem("This album does not support importing scans of old photos yet. Update the album service first.");
        if (year is int y && (y < 1800 || y > 2100))
            throw new ImportProblem("Enter a four-digit year, or choose Year unknown.");
        string name = (folder ?? "").Trim();
        if (string.IsNullOrEmpty(name))
        {
            var trimmed = Library.Root.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            name = Path.GetFileName(trimmed);
        }
        Scans = new ScanSettings(year, SanitizeScanFolder(name));
        StartDate = null;
    }

    public string ScanFolderFor(Photo photo)
    {
        if (Scans == null) return "";
        var dir = Path.GetDirectoryName(photo.Relative);
        if (!string.IsNullOrWhiteSpace(dir))
        {
            var trimmed = dir.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            var leaf = Path.GetFileName(trimmed);
            if (!string.IsNullOrWhiteSpace(leaf)) return SanitizeScanFolder(leaf);
        }
        return Scans.Folder;
    }

    public void SetStartDate(DateOnly? date)
    {
        if (StartDate == date) return;
        ClearComparison();
        StartDate = date;
        if (date != null)
        {
            foreach (var photo in chosen.Keys.Where(p => !MatchesStartDate(p)).ToArray())
                chosen.Remove(photo);
        }
    }

    public void SetSender(string? memberId)
    {
        if (string.IsNullOrWhiteSpace(memberId))
        {
            SenderId = null;
            SenderChosen = true;
            return;
        }
        var match = PersonSenders.FirstOrDefault(m => string.Equals(m.Id, memberId, StringComparison.Ordinal));
        SenderId = match?.Id;
        SenderChosen = match != null;
    }

    // The labels of the videos beside these photos, so that they get a rule in the same list.
    private readonly Library? videos;

    public Selection(Library library, Destination album, Library? videos = null)
    {
        this.videos = videos;
        Library = library;
        Album = album;
        available = library.Photos.Where(p => p.Bytes <= album.Limits.MaxFileBytes &&
            album.Limits.Formats.Contains(p.Format, StringComparer.OrdinalIgnoreCase)).ToHashSet();
        Rules = library.Photos.Concat(videos?.Photos ?? []).SelectMany(p => p.Data.People).GroupBy(name => name, StringComparer.OrdinalIgnoreCase)
            .OrderByDescending(g => g.Count()).ThenBy(g => g.Key)
            .ToDictionary(g => g.Key, g => new LabelRule(g.Key, g.Count()), StringComparer.OrdinalIgnoreCase);
    }

    private bool Veto(Photo photo) => photo.Data.People.Any(label => Rules[label].KeepOut);

    public void ApplyRules()
    {
        ClearComparison();
        excluded.Clear();
        aloneOnly.Clear();
        tooFew.Clear();
        chosen.Clear();
        var strictMembers = EffectiveWithOthersMembers();
        foreach (var photo in available)
        {
            if (photo.Data.Trashed == true) { excluded.Add(photo); continue; }
            var entries = new List<EvaluationEntry>();
            var matched = new List<Member>();
            foreach (var label in photo.Data.People)
            {
                var rule = Rules[label];
                if (rule.KeepOut)
                {
                    entries.Add(new EvaluationEntry("", "exclude", false));
                    continue;
                }
                if (rule.Include is { } member)
                {
                    bool withOthers = !member.IsPet && (rule.WithOthers || strictMembers.Contains(member.Id));
                    entries.Add(new EvaluationEntry(member.Id, withOthers ? "withOthers" : "include", member.IsPet));
                    if (!member.IsPet || IncludePets) matched.Add(member);
                }
                else if (Album.Info.Members.FirstOrDefault(m => m.IsPet && m.Matches(label)) is { } unruledPet)
                {
                    entries.Add(new EvaluationEntry(unruledPet.Id, "neutral", true));
                }
            }
            var outcome = EvaluateEntries(entries, detectedPet: false, includePets: IncludePets, minimum: Minimum);
            if (outcome == SelectionOutcome.Blocked) { excluded.Add(photo); continue; }
            if (!IncludeArchived && photo.Data.Archived == true) continue;
            if (!MatchesStartDate(photo)) continue;
            if (outcome == SelectionOutcome.OnlyAlone) { aloneOnly[photo] = null; continue; }
            // A Takeout photo with a copy whose labels could not be read is never chosen by rules; nothing is chosen at all
            // while part of the export could not be read (G4: restrictions from every copy before selection).
            if (Library.IncompleteTakeout || (Library.IsTakeout && photo.Data.Status is Match.Ambiguous or Match.Invalid)) continue;
            if (outcome == SelectionOutcome.Ready && matched.Count != 0)
            {
                var ids = matched.Select(m => m.Id).Distinct(StringComparer.Ordinal).Order().ToArray();
                chosen[photo] = new Choice(photo, ids, null);
            }
            else if (IncludeUnlabelled && Album.Info.UnlabelledImport && photo.Data.People.Length == 0 && !removedByUser.Contains(photo))
            {
                Place(photo, new Choice(photo, [], null, Recognize: true), []);
            }
            else if (Minimum > 1 && outcome == SelectionOutcome.NoMatch && matched.Count != 0)
            {
                tooFew[photo] = null;
            }
        }
    }

    public SelectionOutcome EvaluateManualMembers(IEnumerable<Member> members) => Evaluate(members, Minimum);

    /// True when this photo matches the current rules (ignoring whether the user unticked it in Review).
    public bool MatchesCurrentRules(Photo photo)
    {
        if (Library.IncompleteTakeout || !CanChoose(photo) || IsBlocked(photo)) return false;
        if (Library.IsTakeout && photo.Data.Status is Match.Ambiguous or Match.Invalid) return false;
        if (photo.Data.People.Length == 0)
            return IncludeUnlabelled && Album.Info.UnlabelledImport;
        if (Rules.Count == 0) return false;

        var strictMembers = EffectiveWithOthersMembers();
        var entries = new List<EvaluationEntry>(photo.Data.People.Length);
        bool anyIncluded = false;
        foreach (var label in photo.Data.People)
        {
            if (!Rules.TryGetValue(label, out var rule)) continue;
            if (rule.KeepOut)
            {
                entries.Add(new EvaluationEntry("", "exclude", false));
                continue;
            }
            if (rule.Include is { } member)
            {
                bool withOthers = !member.IsPet && (rule.WithOthers || strictMembers.Contains(member.Id));
                entries.Add(new EvaluationEntry(member.Id, withOthers ? "withOthers" : "include", member.IsPet));
                if (!member.IsPet || IncludePets) anyIncluded = true;
            }
            else if (Album.Info.Members.FirstOrDefault(m => m.IsPet && m.Matches(label)) is { } unruledPet)
            {
                entries.Add(new EvaluationEntry(unruledPet.Id, "neutral", true));
            }
        }
        return anyIncluded && EvaluateEntries(entries, detectedPet: false, includePets: IncludePets, minimum: Minimum) == SelectionOutcome.Ready;
    }

    private SelectionOutcome Evaluate(IEnumerable<Member> members, int minimum)
    {
        var strict = EffectiveWithOthersMembers();
        var entries = members.Select(m => new EvaluationEntry(
            m.Id,
            !m.IsPet && strict.Contains(m.Id) ? "withOthers" : "include",
            m.IsPet));
        return EvaluateEntries(entries, detectedPet: false, includePets: IncludePets, minimum: minimum);
    }

    public SelectionOutcome AssignChecked(Photo photo, IEnumerable<Member> members, DateOnly? date = null)
    {
        if (!CanChoose(photo) || Veto(photo)) throw new ImportProblem("This photo is excluded.");
        if (Library.IncompleteTakeout) throw new ImportProblem("Part of this Google Takeout export could not be read. Restore it and scan again before choosing photos.");
        var list = members.ToArray();
        var ids = list.Select(m => m.Id).Distinct(StringComparer.Ordinal).Order().ToArray();
        if (ids.Length == 0 || ids.Any(id => !Album.Info.Members.Any(m => m.Id == id)))
            throw new ImportProblem("Choose at least one family member or pet.");
        ClearComparison();
        var fallback = date?.ToString("yyyy-MM-dd'T12:00:00'", System.Globalization.CultureInfo.InvariantCulture);
        return Place(photo, new Choice(photo, ids, fallback), list);
    }

    public void Assign(Photo photo, IEnumerable<Member> members, DateOnly? date = null) =>
        AssignChecked(photo, members, date);

    public void AssignUnlabelled(Photo photo, DateOnly? date = null)
    {
        if (!Album.Info.UnlabelledImport)
            throw new ImportProblem("Update the album server to import photos without names. No photos sent.");
        if (!CanChoose(photo) || Veto(photo))
            throw new ImportProblem("This photo is excluded.");
        if (Library.IncompleteTakeout)
            throw new ImportProblem("Part of this Google Takeout export could not be read. Restore it and scan again before choosing photos.");
        if (photo.Data.People.Length != 0 || (Library.IsTakeout && photo.Data.Status is Match.Ambiguous or Match.Invalid))
            throw new ImportProblem("Only photos without labels can be sent without names.");
        ClearComparison();
        var fallback = date?.ToString("yyyy-MM-dd'T12:00:00'", System.Globalization.CultureInfo.InvariantCulture);
        Place(photo, new Choice(photo, [], fallback, Recognize: true), []);
    }

    public IReadOnlyCollection<string> UntickedRelatives =>
        removedByUser.Select(p => p.Relative).ToArray();

    public void Remove(Photo photo)
    {
        ClearComparison();
        LeaveOut(photo);
        removedByUser.Add(photo);
    }

    // A Unix timestamp gives the instant but not the time zone where the photo was taken.
    // Keep this choice separate from the original metadata used to detect stale previews.
    public void SetTimeZone(TimeZoneInfo zone)
    {
        defaultZone = zone;
        tripZones.Clear();
    }

    public void SetTimeZone(Photo photo, TimeZoneInfo zone)
    {
        if (CanChoose(photo) && photo.Data.TakenAt != null) tripZones[photo] = zone;
    }

    public string? DateHint(Photo photo)
    {
        if (Scans != null) return null;
        if (photo.Data.TakenAt is not { } instant) return Get(photo)?.FallbackDate;
        var local = TimeZoneInfo.ConvertTime(instant, tripZones.GetValueOrDefault(photo, defaultZone));
        // v2 preserves the wall clock in X-Taken-At. Keep the offset at capture time, including DST.
        return local.ToString("yyyy-MM-dd'T'HH:mm:sszzz", System.Globalization.CultureInfo.InvariantCulture);
    }

    public string? FileTimeHint(Choice choice, bool? albumSupportsFileTime = null)
    {
        if (!(albumSupportsFileTime ?? Album.Info.FileTime)) return null;
        if (Scans != null || !choice.Recognize || choice.FallbackDate != null) return null;
        var photo = choice.Photo;
        if (photo.ExifDay != null) return null;
        if (Library.IsTakeout)
            return photo.Data.TakenAt != null && photo.Data.GuessedDate ? DateHint(photo) : null;
        if (photo.Modified <= DateTime.UnixEpoch) return null;
        var local = TimeZoneInfo.ConvertTime(
            new DateTimeOffset(DateTime.SpecifyKind(photo.Modified, DateTimeKind.Utc)),
            TimeZoneInfo.Local);
        return local.ToString("yyyy-MM-dd'T'HH:mm:sszzz", System.Globalization.CultureInfo.InvariantCulture);
    }

    public SavedAlbumState ExportState(SavedAlbumState? existing = null)
    {
        var rules = Rules.Values
            .Where(r => r.KeepOut || r.Include != null)
            .Select(r => new SavedRule(r.Label, r.Include?.Id, r.KeepOut, !r.KeepOut && r.Include != null && !r.Include.IsPet && r.WithOthers))
            .ToArray();
        var withOthersMembers = Library.IsTakeout
            ? existing?.WithOthersMembers
            : memberWithOthers
                .Where(kv => kv.Value)
                .Select(kv => kv.Key)
                .Order(StringComparer.Ordinal)
                .ToArray();
        var choices = Library.Photos
            .Where(chosen.ContainsKey)
            .Select(p => chosen[p])
            .Select(c => new SavedChoice(c.Photo.Relative, [.. c.Members], c.FallbackDate, c.Recognize))
            .ToArray();
        var aloneChoices = Library.Photos
            .Select(p => aloneOnly.GetValueOrDefault(p) ?? tooFew.GetValueOrDefault(p))
            .OfType<Choice>()
            .Select(c => new SavedChoice(c.Photo.Relative, [.. c.Members], c.FallbackDate, c.Recognize))
            .ToArray();
        var zones = tripZones
            .Select(kv => new SavedZone(kv.Key.Relative, kv.Value.Id))
            .OrderBy(z => z.Relative, StringComparer.OrdinalIgnoreCase)
            .ToArray();
        var receipts = existing?.Receipts != null
            ? new Dictionary<string, SavedReceipt>(existing.Receipts, StringComparer.Ordinal)
            : new Dictionary<string, SavedReceipt>(StringComparer.Ordinal);
        var knownFiles = Library.Photos.Select(p => p.Relative).ToArray();
        var activeTicked = chosen.Keys.Concat(aloneOnly.Keys).Concat(tooFew.Keys).Select(p => p.Relative);
        var searchMemory = SavedSearchMemory.SyncUnticked(
            existing?.Search,
            removedByUser.Select(p => p.Relative),
            activeTicked);
        return new SavedAlbumState(
            SavedAlbumState.VersionFor(Minimum),
            Album.Address.AbsoluteUri,
            Library.Source,
            Library.Root,
            defaultZone.Id,
            rules,
            choices,
            zones,
            existing?.Pending,
            receipts,
            knownFiles,
            StartDate?.ToString("yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture),
            SenderId,
            SenderChosen,
            Album.Info.AlbumId,
            Album.Info.Generation,
            withOthersMembers is { Length: > 0 } ? withOthersMembers : null,
            aloneChoices.Length > 0 ? aloneChoices : null,
            IncludeArchived,
            IncludePets,
            IncludeUnlabelled,
            existing?.Delivery,
            Minimum,
            existing?.Media,
            existing?.LeftOutApps,
            existing.FixedImported(),
            existing?.ActiveRun,
            existing?.OwnStartDate,
            existing?.HasOwnStartDate ?? false,
            existing?.Continued,
            existing?.LibraryAsked,
            existing?.SendsFor,
            searchMemory);
    }

    public void RestoreFrom(SavedAlbumState saved)
    {
        ClearComparison();
        removedByUser.Clear();
        IncludeArchived = saved.IncludeArchived;
        IncludePets = saved.IncludePets;
        Minimum = saved.Minimum == 2 ? 2 : 1;
        IncludeUnlabelled = saved.IncludeUnlabelled && Album.Info.UnlabelledImport;
        StartDate = saved.StartDate != null && DateOnly.TryParseExact(saved.StartDate, "yyyy-MM-dd",
            System.Globalization.CultureInfo.InvariantCulture, System.Globalization.DateTimeStyles.None, out var savedStart)
            ? savedStart : null;
        if (saved.SenderId != null)
        {
            var senderMatch = PersonSenders.FirstOrDefault(m => string.Equals(m.Id, saved.SenderId, StringComparison.Ordinal));
            SenderId = senderMatch?.Id;
            SenderChosen = senderMatch != null;
        }
        else
        {
            SenderId = null;
            SenderChosen = saved.SenderChosen;
        }
        var membersById = Album.Info.Members.ToDictionary(m => m.Id, StringComparer.Ordinal);
        memberWithOthers.Clear();
        if (!Library.IsTakeout && saved.WithOthersMembers != null)
        {
            foreach (var id in saved.WithOthersMembers)
            {
                if (membersById.TryGetValue(id, out var m) && !m.IsPet)
                    memberWithOthers[m.Id] = true;
            }
        }
        foreach (var rule in Rules.Values) { rule.KeepOut = false; rule.Include = null; rule.WithOthers = false; }
        foreach (var savedRule in saved.Rules)
        {
            if (!Rules.TryGetValue(savedRule.Label, out var rule)) continue;
            rule.KeepOut = savedRule.KeepOut;
            rule.Include = !savedRule.KeepOut && savedRule.MemberId != null
                && membersById.TryGetValue(savedRule.MemberId, out var member) ? member : null;
            rule.WithOthers = !rule.KeepOut && rule.Include != null && !rule.Include.IsPet && savedRule.WithOthers;
        }
        ApplyRules();

        bool sameLibrary = string.Equals(saved.Source, Library.Source, StringComparison.Ordinal)
            && string.Equals(saved.Root, Library.Root, StringComparison.OrdinalIgnoreCase);
        if (!sameLibrary) return;

        var photosByRelative = Library.Photos.ToDictionary(p => p.Relative, StringComparer.OrdinalIgnoreCase);
        // Keep rule-derived choices for newly added files; replay saved choices for files seen at the last save.
        if (saved.KnownFiles != null)
        {
            var seen = saved.KnownFiles.ToHashSet(StringComparer.OrdinalIgnoreCase);
            foreach (var photo in chosen.Keys.Where(p => seen.Contains(p.Relative)).ToArray())
                chosen.Remove(photo);
            foreach (var photo in tooFew.Where(kv => kv.Value != null && seen.Contains(kv.Key.Relative)).Select(kv => kv.Key).ToArray())
                tooFew.Remove(photo);
        }
        else
        {
            chosen.Clear();
        }
        foreach (var savedChoice in saved.Choices.Concat(saved.AloneChoices ?? []))
        {
            if (!photosByRelative.TryGetValue(savedChoice.Relative, out var photo)) continue;
            if (!CanChoose(photo) || Veto(photo)) continue;
            DateOnly? fallback = savedChoice.FallbackDate != null && savedChoice.FallbackDate.Length >= 10
                && DateOnly.TryParseExact(savedChoice.FallbackDate[..10], "yyyy-MM-dd",
                    System.Globalization.CultureInfo.InvariantCulture,
                    System.Globalization.DateTimeStyles.None, out var parsedDate)
                ? parsedDate : null;
            if (savedChoice.Recognize)
            {
                if (Album.Info.UnlabelledImport
                    && savedChoice.Members.Length == 0
                    && photo.Data.People.Length == 0
                    && !(Library.IsTakeout && photo.Data.Status is Match.Ambiguous or Match.Invalid))
                    AssignUnlabelled(photo, fallback);
                continue;
            }
            var validMembers = savedChoice.Members
                .Where(membersById.ContainsKey)
                .Select(id => membersById[id])
                .ToArray();
            if (validMembers.Length == 0 || validMembers.Length != savedChoice.Members.Length) continue;
            Assign(photo, validMembers, fallback);
        }
        if (saved.Search?.Unticked != null)
        {
            foreach (var rel in saved.Search.Unticked)
            {
                if (photosByRelative.TryGetValue(rel, out var untickedPhoto))
                {
                    chosen.Remove(untickedPhoto);
                    aloneOnly.Remove(untickedPhoto);
                    tooFew.Remove(untickedPhoto);
                    removedByUser.Add(untickedPhoto);
                }
            }
        }
        if (saved.IncludeUnlabelled && saved.KnownFiles != null)
        {
            foreach (var rel in saved.KnownFiles)
            {
                if (photosByRelative.TryGetValue(rel, out var knownPhoto)
                    && knownPhoto.Data.People.Length == 0
                    && CanChoose(knownPhoto)
                    && !Veto(knownPhoto)
                    && !(Library.IsTakeout && knownPhoto.Data.Status is Match.Ambiguous or Match.Invalid)
                    && !chosen.ContainsKey(knownPhoto)
                    && !aloneOnly.ContainsKey(knownPhoto)
                    && !tooFew.ContainsKey(knownPhoto))
                {
                    removedByUser.Add(knownPhoto);
                }
            }
        }

        if (!string.IsNullOrWhiteSpace(saved.DefaultZoneId))
        {
            try { SetTimeZone(TimeZoneInfo.FindSystemTimeZoneById(saved.DefaultZoneId)); }
            catch (TimeZoneNotFoundException) { }
            catch (InvalidTimeZoneException) { }
        }
        foreach (var savedZone in saved.TripZones)
        {
            if (!photosByRelative.TryGetValue(savedZone.Relative, out var photo)) continue;
            try { SetTimeZone(photo, TimeZoneInfo.FindSystemTimeZoneById(savedZone.ZoneId)); }
            catch (TimeZoneNotFoundException) { }
            catch (InvalidTimeZoneException) { }
        }
    }

    public void ReapplyWithOthersToChoices()
    {
        ClearComparison();
        var membersById = Album.Info.Members.ToDictionary(m => m.Id, StringComparer.Ordinal);
        foreach (var (photo, saved) in chosen.Select(kv => (kv.Key, (Choice?)kv.Value))
            .Concat(aloneOnly.Concat(tooFew).Select(kv => (kv.Key, kv.Value))).ToArray())
        {
            if (saved is not { } choice) continue;
            if (!CanChoose(photo) || Veto(photo)
                || (choice.Recognize && (!Album.Info.UnlabelledImport
                    || choice.Members.Length != 0
                    || photo.Data.People.Length != 0
                    || (Library.IsTakeout && photo.Data.Status is Match.Ambiguous or Match.Invalid))))
            {
                LeaveOut(photo);
                continue;
            }
            Place(photo, choice, choice.Members.Where(membersById.ContainsKey).Select(id => membersById[id]).ToArray());
        }
        if (IncludeUnlabelled && Album.Info.UnlabelledImport && !Library.IncompleteTakeout)
        {
            foreach (var photo in available)
            {
                if (!CanChoose(photo) || Veto(photo) || photo.Data.People.Length != 0) continue;
                if (Library.IsTakeout && photo.Data.Status is Match.Ambiguous or Match.Invalid) continue;
                if (!chosen.ContainsKey(photo) && !aloneOnly.ContainsKey(photo) && !tooFew.ContainsKey(photo) && !removedByUser.Contains(photo))
                    Place(photo, new Choice(photo, [], null, Recognize: true), []);
            }
        }
    }

    public Selection WithVideos(Library videos) => Copy(Album, videos, null);

    public Selection WithUpdatedAlbum(Destination updatedAlbum, SavedAlbumState? existingSaved = null) => Copy(updatedAlbum, videos, existingSaved);

    private Selection Copy(Destination updatedAlbum, Library? videos, SavedAlbumState? existingSaved)
    {
        var snapshot = ExportState(existingSaved);
        var activeScans = Scans;
        var next = new Selection(Library, updatedAlbum, videos);
        next.RestoreFrom(snapshot);
        if (activeScans != null && updatedAlbum.Info.Scans)
            next.SetScans(true, activeScans.Year, activeScans.Folder);
        return next;
    }

    internal static ImportProblem NeedsMinimum() =>
        new("This album cannot apply “At least two” to photos and videos without names. Update the album, or choose “At least one”. Nothing was sent.");

    internal Choice[] Reviewed()
    {
        if (ConflictingRuleMembers().Length > 0)
            throw new ImportProblem("Give every label for the same person the same rule before sending.");
        var membersById = Album.Info.Members.ToDictionary(m => m.Id, StringComparer.Ordinal);
        var items = Library.Photos.Where(chosen.ContainsKey).Select(p => chosen[p]).ToArray();
        if (items.Any(c => c.Recognize) && !Album.Info.UnlabelledImport)
            throw new ImportProblem("Update the album server to import photos without names. No photos sent.");
        if (items.Any(c => c.Recognize) && !AllowsUnlabelled) throw NeedsMinimum();
        if (items.Length == 0 || items.Any(c => !CanChoose(c.Photo) || Veto(c.Photo)
            || (c.Recognize
                ? (c.Members.Length != 0 || c.Photo.Data.People.Length != 0
                    || (Library.IsTakeout && c.Photo.Data.Status is Match.Ambiguous or Match.Invalid))
                : (c.Members.Length == 0 || c.Members.Any(id => !membersById.ContainsKey(id))
                    || EvaluateManualMembers(c.Members.Select(id => membersById[id])) != SelectionOutcome.Ready))))
            throw new ImportProblem("Check the selected photos and exclusions again.");
        return items;
    }
}
