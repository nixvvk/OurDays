import AlbumCore
import SwiftUI

struct FamilyRow: View {
    @ObservedObject var model: Wizard
    @ObservedObject var choices: FamilyChoices
    let card: Person

    static func initials(_ name: String) -> String {
        let letters = name.split(whereSeparator: \.isWhitespace).prefix(2).compactMap(\.first)
        return letters.isEmpty ? "?" : String(letters).uppercased()
    }

    var body: some View {
        let blocked = model.policy.rules[card.id] == .exclude
        let disabledPet = card.pet && !model.policy.includePets
        let count = model.library.counts[card.id] ?? 0
        let initials = Self.initials(card.name)
        HStack(spacing: 12) {
            Toggle(card.name, isOn: Binding(get: { choices.marked.contains(card.id) }, set: { marked in
                if marked { choices.marked.insert(card.id) } else { choices.marked.remove(card.id) }
            })).labelsHidden().toggleStyle(.checkbox).disabled(blocked || disabledPet)
                .accessibilityLabel(previewText("Select \(card.name)", "Вибрати · \(card.name)"))
            if let crop = model.library.crops.example(for: card.id, since: model.policy.startDate),
               model.source?.takeout == nil {
                LocalThumbnail(id: crop.id, region: crop.region, since: nil, side: 38, initials: initials)
                    .id(crop.id + card.id).accessibilityHidden(true)
            } else {
                Text(initials).fontWeight(.medium).frame(width: 38, height: 38)
                    .background(.secondary.opacity(0.13), in: Circle()).accessibilityHidden(true)
            }
            VStack(alignment: .leading, spacing: 3) {
                Text(card.name).fontWeight(.medium)
                if model.newcomers.contains(card.id) {
                    Text(previewText("New since your last visit", "Нова картка з минулого візиту")).foregroundStyle(wizardAccent)
                }
                Text(previewText("\(count.formatted()) photos", "Фото · \(count.formatted())")).foregroundStyle(.secondary)
                if disabledPet {
                    Text(previewText("Turn on My pets in More options.", "Увімкніть «Мої тварини» в інших параметрах."))
                }
                if model.policy.conflicts.contains(card.id) {
                    Text(previewText("Check this rule", "Перевірте правило")).foregroundStyle(wizardWarning)
                }
                if model.policy.aliases[card.id] == nil, let group = model.sentNames[card], model.canSuggest && model.group(for: card) == group {
                    Text(previewText("Awaiting approval", "Очікує схвалення")).foregroundStyle(.secondary)
                }
            }
            Spacer(minLength: 0)
            Menu {
                ForEach(FamilyChoice.allCases.filter { !card.pet || ($0 != .together && $0 != .relative) }, id: \.self) { action in
                    Button(action == .family && card.pet ? groupName("pets") : action.title) {
                        choices.marked.remove(card.id)
                        choices.apply(action, to: [card], in: model, individual: true)
                    }
                }
                if let album = model.album, model.policy.rules[card.id]?.selected == true {
                    Section(previewText("Match to a member", "Зіставити з учасником")) {
                        ForEach(album.choices(for: card)) { member in
                            Button(member.name) { model.chooseMember(member.id, for: card) }
                        }
                    }
                }
            } label: { Text(choices.label(card, in: model)) }
            .fixedSize().disabled(disabledPet)
            .accessibilityLabel(card.name + " · " + choices.label(card, in: model))
        }.padding(.horizontal, 12).padding(.vertical, 10)
    }
}
