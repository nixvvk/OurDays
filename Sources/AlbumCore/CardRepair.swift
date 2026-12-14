import Foundation

/// A change is always resolved by the owner. Names and past album matches
/// are display hints only. They are never keys for automatic substitutions.
public struct CardIssue: Identifiable, Equatable, Sendable {
    public let id: String
    public let rule: Rule
    public let before: Person?
    public let now: Person?
}

extension Policy {
    public func cardIssues(in catalog: Catalog, previous: [String: Person]) -> [CardIssue] {
        let current = Dictionary(uniqueKeysWithValues: catalog.people.map { ($0.id, $0) })
        return included.union(blocked).sorted().compactMap { id in
            let before = previous[id], now = current[id]
            guard now == nil || (before != nil && before != now) else { return nil }
            return CardIssue(id: id, rule: rules[id]!, before: before, now: now)
        }
    }

    /// Discard just the stale mapping. Never relax a minimum, copy a name
    /// onto another card, overwrite a rule or silently drop a veto.
    public mutating func resolve(_ issue: CardIssue, using replacement: Person?,
                                 in catalog: Catalog, previous: [String: Person],
                                 confirmedRemoval: Bool = false) -> Bool {
        guard indexAvailable, cardIssues(in: catalog, previous: previous).contains(issue) else { return false }
        if let replacement {
            if issue.rule == .exclude, let current = issue.now, replacement != current { return false }
            guard catalog.people.contains(replacement),
                  replacement.id == issue.id || rules[replacement.id, default: .neutral] == .neutral
            else { return false }
        } else if issue.rule != .include && !(confirmedRemoval && issue.rule == .exclude && issue.now == nil) {
            return false
        }
        rules[issue.id] = nil
        aliases[issue.id] = nil
        if let replacement {
            rules[replacement.id] = issue.rule
            aliases[replacement.id] = nil
        }
        return true
    }
}
