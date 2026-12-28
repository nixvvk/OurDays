import AlbumCore
import SwiftUI

enum FamilyChoice: CaseIterable {
    case family, relative, include, together, exclude, later

    var title: String {
        switch self {
        case .family: groupName("family")
        case .relative: previewText("Relative", "Родич")
        case .include: Rule.include.label
        case .together: Rule.withOthers.label
        case .exclude: Rule.exclude.label
        case .later: previewText("Leave for now", "Залишити на потім")
        }
    }

    var role: Rule {
        switch self {
        case .family, .relative, .include: .include
        case .together: .withOthers
        case .exclude: .exclude
        case .later: .neutral
        }
    }
}

@MainActor
final class FamilyChoices: ObservableObject {
    @Published var marked = Set<String>()
    @Published var bulk = FamilyChoice.family
    @Published var expanded = false
    @Published var search = ""

    func cards(_ model: Wizard) -> [Person] {
        let counts = model.library.counts
        return model.library.people.filter {
            !$0.unnamed && (search.isEmpty || $0.name.localizedCaseInsensitiveContains(search))
        }.sorted { a, b in
            let x = counts[a.id, default: 0], y = counts[b.id, default: 0]
            if x != y { return x > y }
            return a.name == b.name ? a.id < b.id : a.name.localizedStandardCompare(b.name) == .orderedAscending
        }
    }

    /// Checkboxes only mark rows. Rebuild the plan once for the whole edit.
    func apply(_ choice: FamilyChoice, to cards: [Person], in model: Wizard, individual: Bool = false) {
        guard model.stage == .people, !model.history.unfinished, !model.busy, !model.connecting else { return }
        var policy = model.policy
        var rules = policy.rules, aliases = policy.aliases
        var changed = [Person]()
        for card in cards where !card.unnamed && (!card.pet || policy.includePets) {
            if !individual && rules[card.id] == .exclude { continue }
            if card.pet && choice == .together { continue }
            if choice == .later {
                aliases[card.id] = nil
            } else if let album = model.album, aliases[card.id] == nil {
                aliases[card.id] = album.match(card, previous: nil)
            }
            rules[card.id] = choice.role
            model.skippedCards.removeValue(forKey: card.id)
            changed.append(card)
        }
        policy.rules = rules
        policy.aliases = aliases
        for card in changed {
            if choice == .family || choice == .relative {
                policy.requestMember(card, group: card.pet ? "pets" : choice == .family ? "family" : "relatives")
            } else if choice != .together {
                policy.forgetMemberChoice(card.id)
            }
        }
        model.policy = policy
        model.memberLoginCancelled = false
        if !individual { marked.removeAll() }
    }

    func includeAll(_ cards: [Person], in model: Wizard) {
        let neutral = cards.filter { (model.policy.rules[$0.id] ?? .neutral) == .neutral && model.skippedCards[$0.id] == nil }
        apply(.include, to: neutral, in: model)
    }

    func isMatched(_ card: Person, in model: Wizard) -> Bool {
        guard let id = model.policy.aliases[card.id], let album = model.album else { return false }
        return album.choices(for: card).contains { $0.id == id }
    }

    func label(_ card: Person, in model: Wizard) -> String {
        let rule = model.policy.rules[card.id] ?? .neutral
        if rule == .exclude { return Rule.exclude.label }
        if rule == .neutral { return FamilyChoice.later.title }
        if rule == .withOthers { return Rule.withOthers.label }
        if let id = model.policy.aliases[card.id], let name = model.album?.members.first(where: { $0.id == id })?.name { return name }
        if let group = model.policy.requestedGroup(for: card) { return groupName(group) }
        return Rule.include.label
    }

    enum Next: Equatable {
        case group, limit, send, refresh, match(String)
        var title: String {
            switch self {
            case .group: previewText("Choose a group for the names first.", "Спершу виберіть групу для імен.")
            case .limit: previewText("The album can have 40 members. Match names or leave some for later.", "В альбомі може бути 40 учасників. Зіставте імена або залиште частину на потім.")
            case .send: previewText("Send the names to the album first.", "Спершу надішліть імена до альбому.")
            case .refresh: previewText("Approve the names in Admin → Family, then Refresh.", "Схваліть імена в розділі «Керування → Родина», потім натисніть «Оновити».")
            case .match(let name): previewText("Match \(name) or leave it for now.", "Зіставте ім’я «\(name)» або залиште на потім.")
            }
        }
    }

    func next(_ model: Wizard) -> Next? {
        guard model.canSuggest, model.policy.conflicts.isEmpty, model.canAdvance,
              let first = model.unlinked.first else { return nil }
        let sent = model.sentNames
        let capacity = 40 - (model.album?.members.count ?? 0)
        if model.unlinked.count > capacity { return .limit }
        if model.requested.isEmpty && !model.undecided.isEmpty && model.album?.members.isEmpty == true { return .group }
        if model.requested.contains(where: { sent[$0] != model.group(for: $0) }) { return .send }
        if let card = model.undecided.first { return .match(card.name) }
        if sent.keys.contains(where: { model.policy.aliases[$0.id] != nil }) { return .match(first.name) }
        return .refresh
    }

    func blocked(_ model: Wizard) -> String? {
        if model.connecting { return previewText("Waiting for the album…", "Очікуємо на альбом…") }
        if !model.policy.conflicts.isEmpty {
            return previewText("Give cards for the same person one rule.", "Виберіть одне правило для карток однієї людини.")
        }
        if !model.canAdvance { return previewText("Include someone to continue.", "Додайте когось, щоб продовжити.") }
        return next(model)?.title
    }
}
