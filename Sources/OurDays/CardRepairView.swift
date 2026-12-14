import AppKit
import AlbumCore
import SwiftUI

func cardText(_ en: String, _ uk: String) -> String {
    Locale.preferredLanguages.first?.hasPrefix("uk") == true ? uk : en
}

@MainActor
func exclusionQuestion() -> NSAlert {
    let alert = NSAlert()
    alert.messageText = cardText("Stop keeping this person out?", "Скасувати виключення цієї людини?")
    alert.informativeText = cardText(
        "Photos may have moved their pictures to another card or to an unnamed group. Check those first.",
        "Фото могли перемістити знімки цієї людини до іншої картки або групи без імені. Спершу перевірте їх.")
    let back = alert.addButton(withTitle: cardText("Go back", "Назад"))
    back.keyEquivalent = "\r"
    alert.addButton(withTitle: cardText("Yes, remove this rule", "Так, видалити це правило")).keyEquivalent = ""
    return alert
}

private final class RepairSelection: ObservableObject {
    @Published var replacing: CardIssue?
    @Published var query = ""
}

struct CardRepairView: View {
    @ObservedObject var model: Wizard
    @StateObject private var selection = RepairSelection()

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text(cardText("Review saved choices", "Перевірте збережені налаштування"))
                    .font(.system(size: 28, weight: .medium, design: .serif))
                Spacer()
                Button(cardText("Refresh", "Оновити")) { Task { await model.refresh() } }
            }
            Text(cardText("A card may have been renamed or merged in Photos. Confirm each change before importing. Removing a choice never deletes photos.",
                          "Картку у Фото могли перейменувати або об’єднати. Підтвердьте кожну зміну до імпорту. Видалення вибору не видаляє фото."))
            ScrollView {
                VStack(alignment: .leading) {
                    ForEach(model.issues) { issue in row(issue) }
                    Text(cardText("Still matched", "Інші вибрані картки")).font(.headline)
                    ForEach(model.library.people.filter { model.policy.included.contains($0.id)
                        && !model.issues.map(\.id).contains($0.id) }) { person in
                        Text(label(person))
                    }
                }
            }
        }
        .sheet(item: $selection.replacing) { issue in
            VStack(alignment: .leading) {
                Text(issue.rule == .exclude ? cardText("Choose who to keep out", "Кого виключити")
                                           : cardText("Choose who to include", "Кого додати")).font(.title2)
                TextField(cardText("Search", "Пошук"), text: $selection.query)
                List(model.library.people.filter {
                    model.policy.rules[$0.id, default: .neutral] == .neutral &&
                    (selection.query.isEmpty || label($0).localizedCaseInsensitiveContains(selection.query))
                }) { card in
                    HStack {
                        if let crop = model.library.crops.example(for: card.id, since: model.policy.startDate) {
                            LocalThumbnail(id: crop.id, region: crop.region, since: nil)
                        }
                        Text(label(card))
                        Spacer()
                        Button(issue.rule == .exclude ? cardText("Keep out", "Виключити")
                                                      : cardText("Include", "Додати")) {
                            model.resolve(issue, using: card)
                            selection.replacing = nil
                        }
                    }
                }
                Button(cardText("Cancel", "Скасувати")) { selection.replacing = nil }.keyboardShortcut(.cancelAction)
            }.padding(20).frame(width: 520, height: 440)
        }
    }

    private func label(_ card: Person) -> String {
        card.unnamed ? cardText("Group", "Група") + " …" + card.id.suffix(5) : card.name
    }

    private func row(_ issue: CardIssue) -> some View {
        let veto = issue.rule == .exclude
        let name = issue.before.map(label) ?? model.library.unavailableNames[issue.id]
        return VStack(alignment: .leading, spacing: 8) {
            Text(name ?? cardText("Saved card without a name", "Картка без збереженого імені") + " …" + issue.id.suffix(5))
                .font(.headline)
            Text(veto ? cardText("Keep out · Import paused until you confirm this exclusion.",
                                 "Виключити · Імпорт призупинено до підтвердження.")
                      : cardText("Included · Check the replacement or remove this choice.",
                                 "Додано · Перевірте заміну або видаліть цей вибір."))
            if let current = issue.now {
                Text(cardText("Current card", "Поточна картка") + " · " + label(current))
            } else {
                Text(cardText("Missing from the current People list. You can also fix it in Photos and refresh.",
                              "Картки немає у списку людей. Можна виправити її у Фото й оновити список."))
            }
            HStack {
                if let card = issue.now {
                    Button(cardText("Confirm current card", "Підтвердити картку")) { model.resolve(issue, using: card) }
                }
                if !veto || issue.now == nil {
                    Button(cardText("Replace…", "Замінити…")) { selection.query = ""; selection.replacing = issue }
                }
                if veto && issue.now == nil {
                    Button(cardText("This person is no longer in my photos", "Цієї людини більше немає на моїх фото")) {
                        guard exclusionQuestion().runModal() == .alertSecondButtonReturn else { return }
                        model.resolve(issue, using: nil, confirmedRemoval: true)
                    }
                }
                if !veto {
                    Button(cardText("Remove choice", "Скасувати вибір")) { model.resolve(issue, using: nil) }
                }
            }.disabled(!model.policy.indexAvailable)
        }
        .padding(16).frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.orange.opacity(0.08), in: RoundedRectangle(cornerRadius: 12))
    }
}
