using System.Globalization;
using OurDays.Import;

namespace OurDays.Desktop;

public enum FamilyChoice
{
    Family,
    Relative,
    Pet,
    Include,
    WithOthers,
    KeepOut,
    LeaveForNow
}

public enum FamilyNextKind
{
    Group,
    Limit,
    Send,
    Refresh,
    Match
}

public sealed record FamilyNextAction(FamilyNextKind Kind, string? Label, string Title);

public sealed record FamilyRowModel(
    string Label,
    int Count,
    string Initials,
    bool Marked,
    bool CanMark,
    bool KeepOut,
    bool Matched,
    string ChoiceLabel,
    bool AwaitingApproval,
    bool HasConflict,
    Member? MatchedMember);

/// Pure-C# state machine for the Windows Fluent Step 9 Family page.
/// Kept beside the view with zero WPF imports and compile-linked into windows/Checks
/// so every rule, bulk edit, 40-member limit, Back-persistence, and partial-approval
/// transition is verified without opening a window.
public sealed class ImportFamilyState
{
    public const int MaxMembers = 40;

    public Selection? Selection { get; private set; }
    public string Search { get; set; } = "";
    public FamilyChoice BulkChoice { get; set; } = FamilyChoice.Family;
    public bool ExpandedMatched { get; set; }
    public bool Busy { get; set; }
    public string? StatusMessage { get; set; }
    public string? ErrorMessage { get; set; }
    public bool HasUnfinishedWork { get; set; }

    private readonly HashSet<string> marked = new(StringComparer.Ordinal);
    private readonly Dictionary<string, string> requestedGroups = new(StringComparer.Ordinal);
    private readonly HashSet<string> undecided = new(StringComparer.Ordinal);
    private readonly Dictionary<string, string> sentNames = new(StringComparer.Ordinal);
    private string? currentSourceKey;
    private string? currentAlbumId;
    private long? currentGeneration;

    public IReadOnlyCollection<string> MarkedLabels => marked;
    public IReadOnlyDictionary<string, string> SentNames => sentNames;
    public int MarkedCount => marked.Count;

    public bool CanSuggest =>
        Selection is { } sel
        && sel.Album.Info.SuggestMembers
        && string.Equals(sel.Album.Address.Scheme, "http", StringComparison.OrdinalIgnoreCase)
        && !string.IsNullOrWhiteSpace(sel.Album.Info.AlbumId)
        && sel.Album.Info.Generation != null
        && !HasUnfinishedWork;

    public static string Initials(string name)
    {
        if (string.IsNullOrWhiteSpace(name)) return "?";
        var parts = name.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries);
        if (parts.Length == 0) return "?";
        if (parts.Length == 1) return char.ToUpper(parts[0][0], CultureInfo.CurrentCulture).ToString();
        return string.Concat(
            char.ToUpper(parts[0][0], CultureInfo.CurrentCulture),
            char.ToUpper(parts[1][0], CultureInfo.CurrentCulture));
    }

    public static string GroupDisplayName(string group, bool? uk = null) => group switch
    {
        "relatives" => ImportEntryState.T(uk, "Relative", "Родич"),
        "friends" => ImportEntryState.T(uk, "Friend", "Друг"),
        "pets" => ImportEntryState.T(uk, "Pet", "Улюбленець"),
        _ => ImportEntryState.T(uk, "Family", "Родина")
    };

    public static string ChoiceTitle(FamilyChoice choice, bool? uk = null) => choice switch
    {
        FamilyChoice.Family => ImportEntryState.T(uk, "Family", "Родина"),
        FamilyChoice.Relative => ImportEntryState.T(uk, "Relative", "Родич"),
        FamilyChoice.Pet => ImportEntryState.T(uk, "Pet", "Улюбленець"),
        FamilyChoice.Include => ImportEntryState.T(uk, "Include", "Додати"),
        FamilyChoice.WithOthers => ImportEntryState.T(uk, "Only together", "Лише з іншими"),
        FamilyChoice.KeepOut => ImportEntryState.T(uk, "Keep out", "Не додавати"),
        _ => ImportEntryState.T(uk, "Leave for now", "Залишити на потім")
    };

    /// Attaches a scanned/connected Selection. Keeps pending submission state when the
    /// source, album ID, and generation are unchanged (e.g. returning via Back or Refresh);
    /// clears submission state whenever source, library, album, or generation changes.
    public void Attach(Selection selection, string sourceKey, bool hasUnfinishedWork = false)
    {
        ArgumentNullException.ThrowIfNull(selection);
        string? albumId = selection.Album.Info.AlbumId;
        long? generation = selection.Album.Info.Generation;
        bool sameDestination =
            string.Equals(currentSourceKey, sourceKey, StringComparison.Ordinal)
            && string.Equals(currentAlbumId, albumId, StringComparison.Ordinal)
            && currentGeneration == generation;

        Selection = selection;
        HasUnfinishedWork = hasUnfinishedWork;

        if (!sameDestination)
        {
            ClearTransientState();
            sentNames.Clear();
            currentSourceKey = sourceKey;
            currentAlbumId = albumId;
            currentGeneration = generation;
            return;
        }

        // Same destination (Back or Refresh): prune resolved/removed labels from working sets,
        // while keeping sentNames intact so Refresh can detect partial approval.
        foreach (string key in marked.ToArray())
        {
            if (!selection.Rules.TryGetValue(key, out var r) || r.KeepOut)
                marked.Remove(key);
        }
        foreach (string key in requestedGroups.Keys.ToArray())
        {
            if (!selection.Rules.TryGetValue(key, out var r) || r.KeepOut || r.Include != null)
                requestedGroups.Remove(key);
        }
        foreach (string key in undecided.ToArray())
        {
            if (!selection.Rules.TryGetValue(key, out var r) || r.KeepOut || r.Include != null)
                undecided.Remove(key);
        }
    }

    public void ClearForNewSource()
    {
        Selection = null;
        currentSourceKey = null;
        currentAlbumId = null;
        currentGeneration = null;
        ClearTransientState();
        sentNames.Clear();
    }

    private void ClearTransientState()
    {
        marked.Clear();
        requestedGroups.Clear();
        undecided.Clear();
        Search = "";
        ExpandedMatched = false;
        StatusMessage = null;
        ErrorMessage = null;
    }

    public void SetSearch(string? text)
    {
        string next = text ?? "";
        if (string.Equals(Search, next, StringComparison.Ordinal)) return;
        Search = next;
        marked.Clear();
    }

    public void SetMarked(string label, bool isMarked)
    {
        if (Selection == null || !Selection.Rules.TryGetValue(label, out var rule)) return;
        if (isMarked)
        {
            if (!rule.KeepOut) marked.Add(label);
        }
        else
        {
            marked.Remove(label);
        }
    }

    public IReadOnlyList<LabelRule> OrderedRules(bool applySearch = true)
    {
        if (Selection == null) return [];
        IEnumerable<LabelRule> items = Selection.Rules.Values;
        if (applySearch && !string.IsNullOrWhiteSpace(Search))
        {
            string q = Search.Trim();
            items = items.Where(r => r.Label.Contains(q, StringComparison.CurrentCultureIgnoreCase));
        }
        return items
            .OrderByDescending(r => r.Count)
            .ThenBy(r => r.Label, StringComparer.CurrentCultureIgnoreCase)
            .ThenBy(r => r.Label, StringComparer.Ordinal)
            .ToArray();
    }

    public HashSet<string> ConflictingLabels()
    {
        var result = new HashSet<string>(StringComparer.Ordinal);
        if (Selection == null) return result;
        var conflictIds = Selection.ConflictingRuleMembers().Select(m => m.Id).ToHashSet(StringComparer.Ordinal);
        if (conflictIds.Count == 0) return result;
        foreach (var rule in Selection.Rules.Values)
        {
            if (!rule.KeepOut && rule.Include != null && conflictIds.Contains(rule.Include.Id))
                result.Add(rule.Label);
        }
        return result;
    }

    public bool IsMatched(LabelRule rule)
    {
        if (Selection == null || rule.Include == null) return false;
        return Selection.Album.Info.Members.Any(m => string.Equals(m.Id, rule.Include.Id, StringComparison.Ordinal));
    }

    public bool IsFolded(LabelRule rule, HashSet<string> conflicts)
    {
        if (Selection == null || !string.IsNullOrWhiteSpace(Search)) return false;
        if (conflicts.Contains(rule.Label)) return false;
        if (IsMatched(rule)) return true;
        return rule.KeepOut && Selection.Album.Info.Members.Any(m => m.Matches(rule.Label));
    }

    public (IReadOnlyList<FamilyRowModel> Visible, IReadOnlyList<FamilyRowModel> Folded) BuildRows(bool? uk = null)
    {
        if (Selection == null) return ([], []);
        var ordered = OrderedRules(applySearch: true);
        var conflicts = ConflictingLabels();
        var visible = new List<FamilyRowModel>();
        var folded = new List<FamilyRowModel>();
        foreach (var rule in ordered)
        {
            bool matched = IsMatched(rule);
            bool conflict = conflicts.Contains(rule.Label);
            bool awaiting = !matched && !rule.KeepOut && CanSuggest
                && requestedGroups.TryGetValue(rule.Label, out var reqGroup)
                && sentNames.TryGetValue(rule.Label, out var sentGroup)
                && string.Equals(reqGroup, sentGroup, StringComparison.Ordinal);

            var row = new FamilyRowModel(
                Label: rule.Label,
                Count: rule.Count,
                Initials: Initials(rule.Label),
                Marked: !rule.KeepOut && marked.Contains(rule.Label),
                CanMark: !rule.KeepOut,
                KeepOut: rule.KeepOut,
                Matched: matched,
                ChoiceLabel: RowLabel(rule, uk),
                AwaitingApproval: awaiting,
                HasConflict: conflict,
                MatchedMember: matched ? rule.Include : null);

            if (IsFolded(rule, conflicts)) folded.Add(row);
            else visible.Add(row);
        }
        return (visible, folded);
    }

    public string RowLabel(LabelRule rule, bool? uk = null)
    {
        if (rule.KeepOut) return ChoiceTitle(FamilyChoice.KeepOut, uk);
        if (rule.WithOthers && (rule.Include != null || requestedGroups.ContainsKey(rule.Label) || undecided.Contains(rule.Label)))
            return ChoiceTitle(FamilyChoice.WithOthers, uk);
        if (rule.Include != null) return rule.Include.Name;
        if (requestedGroups.TryGetValue(rule.Label, out var group)) return GroupDisplayName(group, uk);
        if (undecided.Contains(rule.Label)) return ChoiceTitle(FamilyChoice.Include, uk);
        return ChoiceTitle(FamilyChoice.LeaveForNow, uk);
    }

    public string? RequestedGroup(string label) =>
        requestedGroups.TryGetValue(label, out var g) ? g : null;

    public IReadOnlyList<LabelRule> UnlinkedRules()
    {
        if (Selection == null) return [];
        return OrderedRules(applySearch: false)
            .Where(r => !r.KeepOut && r.Include == null
                && (requestedGroups.ContainsKey(r.Label) || undecided.Contains(r.Label)))
            .ToArray();
    }

    public IReadOnlyList<LabelRule> RequestedRules() =>
        UnlinkedRules().Where(r => requestedGroups.ContainsKey(r.Label)).ToArray();

    public IReadOnlyList<LabelRule> UndecidedRules() =>
        UnlinkedRules().Where(r => undecided.Contains(r.Label) && !requestedGroups.ContainsKey(r.Label)).ToArray();

    public bool Apply(FamilyChoice choice, IEnumerable<string> labels, bool individual = false)
    {
        if (Selection == null || Busy || HasUnfinishedWork) return false;
        bool changed = false;
        foreach (string label in labels)
        {
            if (!Selection.Rules.TryGetValue(label, out var rule)) continue;
            if (!individual && rule.KeepOut) continue;

            if (choice == FamilyChoice.KeepOut)
            {
                rule.KeepOut = true;
                rule.Include = null;
                rule.WithOthers = false;
                requestedGroups.Remove(label);
                undecided.Remove(label);
                marked.Remove(label);
                changed = true;
                continue;
            }

            if (choice == FamilyChoice.LeaveForNow)
            {
                rule.KeepOut = false;
                rule.Include = null;
                rule.WithOthers = false;
                requestedGroups.Remove(label);
                undecided.Remove(label);
                changed = true;
                continue;
            }

            rule.KeepOut = false;
            if (rule.Include == null)
                rule.Include = FindUniqueMemberMatch(label);

            if (choice == FamilyChoice.WithOthers)
            {
                if (rule.Include?.IsPet == true) continue;
                rule.WithOthers = true;
                if (rule.Include != null)
                {
                    requestedGroups.Remove(label);
                    undecided.Remove(label);
                }
                else if (!requestedGroups.ContainsKey(label))
                {
                    undecided.Add(label);
                }
                changed = true;
                continue;
            }

            rule.WithOthers = false;
            if (rule.Include != null)
            {
                requestedGroups.Remove(label);
                undecided.Remove(label);
                changed = true;
                continue;
            }

            if (choice is FamilyChoice.Family or FamilyChoice.Relative or FamilyChoice.Pet)
            {
                requestedGroups[label] = choice switch
                {
                    FamilyChoice.Relative => "relatives",
                    FamilyChoice.Pet => "pets",
                    _ => "family"
                };
                undecided.Remove(label);
                changed = true;
            }
            else if (choice == FamilyChoice.Include)
            {
                requestedGroups.Remove(label);
                undecided.Add(label);
                changed = true;
            }
        }

        if (!individual) marked.Clear();
        if (changed)
        {
            ErrorMessage = null;
            Selection.ClearComparison();
        }
        return changed;
    }

    public bool IncludeAll(IEnumerable<string> visibleLabels)
    {
        if (Selection == null || Busy || HasUnfinishedWork) return false;
        var neutral = visibleLabels
            .Where(l => Selection.Rules.TryGetValue(l, out var r)
                && !r.KeepOut && r.Include == null
                && !requestedGroups.ContainsKey(l) && !undecided.Contains(l))
            .ToArray();
        return Apply(FamilyChoice.Include, neutral, individual: false);
    }

    public bool SelectAllUndecided()
    {
        if (Selection == null || Busy || HasUnfinishedWork) return false;
        var pending = UndecidedRules().Select(r => r.Label).ToArray();
        if (pending.Length == 0) return false;
        foreach (string label in pending)
        {
            requestedGroups[label] = "family";
            undecided.Remove(label);
        }
        ErrorMessage = null;
        return true;
    }

    public bool MatchMember(string label, string memberId)
    {
        if (Selection == null || Busy || HasUnfinishedWork) return false;
        if (!Selection.Rules.TryGetValue(label, out var rule)) return false;
        var member = Selection.Album.Info.Members.FirstOrDefault(m => string.Equals(m.Id, memberId, StringComparison.Ordinal));
        if (member == null) return false;

        rule.KeepOut = false;
        rule.Include = member;
        if (member.IsPet) rule.WithOthers = false;
        requestedGroups.Remove(label);
        undecided.Remove(label);
        marked.Remove(label);
        ErrorMessage = null;
        Selection.ClearComparison();
        return true;
    }

    public bool CanAdvance
    {
        get
        {
            if (Selection == null) return false;
            if (Selection.Rules.Count == 0) return true;
            return Selection.Rules.Values.Any(r => !r.KeepOut && r.Include != null)
                || UnlinkedRules().Count > 0
                || Selection.IncludeUnlabelled;
        }
    }

    public NewMemberProposal[] BuildProposals(string libraryScope)
    {
        var requested = RequestedRules();
        var list = new List<NewMemberProposal>(requested.Count);
        foreach (var rule in requested)
        {
            string group = requestedGroups[rule.Label];
            string kind = group == "pets" ? "pet" : "person";
            list.Add(NewMemberProposal.Create(rule.Label, kind, group, libraryScope, rule.Label));
        }
        return [.. list];
    }

    public void RememberSubmission()
    {
        sentNames.Clear();
        foreach (var rule in RequestedRules())
            sentNames[rule.Label] = requestedGroups[rule.Label];
    }

    /// Matches newly approved album members after a Refresh, restricted strictly to labels
    /// that were submitted and are still requested with the same group (never overriding "Leave for now").
    public bool MatchNewlyApprovedMembers(Member[] previousMembers)
    {
        if (Selection == null) return false;
        var prevIds = previousMembers.Select(m => m.Id).ToHashSet(StringComparer.Ordinal);
        bool changed = false;
        foreach (var rule in Selection.Rules.Values)
        {
            if (rule.KeepOut || rule.Include != null) continue;
            if (!sentNames.TryGetValue(rule.Label, out var sentGroup)
                || !requestedGroups.TryGetValue(rule.Label, out var reqGroup)
                || !string.Equals(sentGroup, reqGroup, StringComparison.Ordinal))
                continue;
            var matches = Selection.Album.Info.Members.Where(m => m.Matches(rule.Label)).ToArray();
            if (matches.Length != 1 || prevIds.Contains(matches[0].Id)) continue;
            rule.Include = matches[0];
            if (matches[0].IsPet) rule.WithOthers = false;
            requestedGroups.Remove(rule.Label);
            undecided.Remove(rule.Label);
            changed = true;
        }
        return changed;
    }

    public string? SuggestionLimitReason(bool? uk = null)
    {
        if (Selection == null || !CanSuggest) return null;
        var requested = RequestedRules();
        if (requested.Count == 0) return null;
        if (Selection.Album.Info.Members.Length + requested.Count > MaxMembers)
        {
            return ImportEntryState.T(uk,
                "An album can have 40 members. Match names or leave some for later.",
                "В альбомі може бути 40 учасників. Зіставте імена або залиште частину на потім.");
        }
        try
        {
            var proposals = BuildProposals("check");
            if (proposals.Any(p => string.Equals(p.Group, "friends", StringComparison.OrdinalIgnoreCase)))
                throw new ImportProblem("Invalid group");
        }
        catch (ImportProblem)
        {
            return ImportEntryState.T(uk,
                "Check the groups and names. Each name can have up to 40 characters.",
                "Перевірте групи й імена. Кожне ім’я може містити до 40 символів.");
        }
        return null;
    }

    public bool HasUnsentRequestedChanges
    {
        get
        {
            if (Selection == null) return false;
            var requested = RequestedRules();
            return requested.Count > 0
                && requested.Any(r => !sentNames.TryGetValue(r.Label, out var g) || g != requestedGroups[r.Label]);
        }
    }

    public FamilyNextAction? NextAction(bool? uk = null)
    {
        if (Selection == null || ConflictingLabels().Count > 0 || !CanAdvance) return null;
        var unlinked = UnlinkedRules();
        if (unlinked.Count == 0) return null;

        if (!CanSuggest)
        {
            string label = unlinked[0].Label;
            return new FamilyNextAction(FamilyNextKind.Match, label,
                ImportEntryState.T(uk, $"Match {label} or leave it for now.", $"Зіставте ім’я «{label}» або залиште на потім."));
        }

        int capacity = MaxMembers - Selection.Album.Info.Members.Length;
        if (unlinked.Count > capacity)
        {
            return new FamilyNextAction(FamilyNextKind.Limit, null,
                ImportEntryState.T(uk,
                    "The album can have 40 members. Match names or leave some for later.",
                    "В альбомі може бути 40 учасників. Зіставте імена або залиште частину на потім."));
        }

        var requested = RequestedRules();
        var pendingUndecided = UndecidedRules();

        if (requested.Count == 0 && pendingUndecided.Count > 0 && Selection.Album.Info.Members.Length == 0)
        {
            return new FamilyNextAction(FamilyNextKind.Group, null,
                ImportEntryState.T(uk, "Choose a group for the names first.", "Спершу виберіть групу для імен."));
        }

        if (requested.Count > 0 && HasUnsentRequestedChanges)
        {
            return new FamilyNextAction(FamilyNextKind.Send, null,
                ImportEntryState.T(uk, "Send the names to the album first.", "Спершу надішліть імена до альбому."));
        }

        if (pendingUndecided.Count > 0)
        {
            string label = pendingUndecided[0].Label;
            return new FamilyNextAction(FamilyNextKind.Match, label,
                ImportEntryState.T(uk, $"Match {label} or leave it for now.", $"Зіставте ім’я «{label}» або залиште на потім."));
        }

        // Partial approval: some previously sent name is now matched while others remain unlinked.
        if (sentNames.Keys.Any(k => Selection.Rules.TryGetValue(k, out var r) && IsMatched(r)))
        {
            string label = unlinked[0].Label;
            return new FamilyNextAction(FamilyNextKind.Match, label,
                ImportEntryState.T(uk, $"Match {label} or leave it for now.", $"Зіставте ім’я «{label}» або залиште на потім."));
        }

        return new FamilyNextAction(FamilyNextKind.Refresh, null,
            ImportEntryState.T(uk,
                "Approve the names in the album, then Refresh.",
                "Схваліть імена в альбомі й натисніть «Оновити»."));
    }

    public string? BlockedReason(bool? uk = null)
    {
        if (Busy) return ImportEntryState.T(uk, "Waiting for the album…", "Очікуємо на альбом…");
        if (ConflictingLabels().Count > 0)
        {
            return ImportEntryState.T(uk,
                "Give cards for the same person one rule.",
                "Виберіть одне правило для карток однієї людини.");
        }
        if (!CanAdvance)
        {
            return ImportEntryState.T(uk, "Include someone to continue.", "Додайте когось, щоб продовжити.");
        }
        return NextAction(uk)?.Title;
    }

    private Member? FindUniqueMemberMatch(string label)
    {
        if (Selection == null) return null;
        var matches = Selection.Album.Info.Members.Where(m => m.Matches(label)).ToArray();
        return matches.Length == 1 ? matches[0] : null;
    }
}
