import AlbumCore
import SwiftUI

struct FamilyPage: View {
    @ObservedObject var model: Wizard
    @ObservedObject var entry: ImportEntry
    @StateObject private var choices = FamilyChoices()

    var body: some View {
        ScrollViewReader { proxy in
            VStack(spacing: 0) {
                HStack {
                    ImportStatus(model: model, step: 3)
                    Spacer()
                    Menu {
                        Button(entry.large ? previewText("Standard text", "Звичайний текст") : previewText("Larger text", "Більший текст")) { entry.large.toggle() }
                        Button(previewText("More options in People", "Інші параметри в розділі «Люди»")) { entry.advanced = true }
                        if model.mediaImport {
                            Button(previewText("Videos only", "Лише відео")) { _ = model.setMedia(.videos) }
                        }
                    } label: { Image(systemName: "ellipsis.circle") }
                    .menuStyle(.borderlessButton).fixedSize().accessibilityLabel(previewText("Family options", "Параметри родини"))
                }.frame(maxWidth: 704).padding(.horizontal, 24).padding(.top, 24)
                ScrollView {
                    VStack(alignment: .leading, spacing: 14) {
                        Text(previewText("Who’s in your family?", "Хто у вашій родині?")).importTitle(entry.large)
                        if model.album?.members.isEmpty == true {
                            Text(previewText("Your album has no people yet.", "В альбомі ще немає людей."))
                        }
                        Text(previewText("Select names to group them together. Keep out skips the whole photo.",
                                         "Виберіть імена, щоб об’єднати їх у групу. «Виключити» пропускає все фото."))
                        let cards = choices.cards(model)
                        controls(cards, proxy: proxy).id("names")
                        if !model.policy.conflicts.isEmpty {
                            Text(previewText("Different rules for one member. Keep out still wins.", "Різні правила для однієї людини. «Виключити» має перевагу."))
                                .foregroundStyle(wizardWarning)
                        }
                        names(cards)
                        if model.album != nil || !model.address.isEmpty {
                            approval.id("approval")
                        }
                        Button(previewText("More options for pets, unnamed faces and sources…", "Інші параметри тварин, облич без імен і джерел…")) {
                            entry.advanced = true
                        }
                    }.frame(maxWidth: 704, alignment: .leading).padding(24).frame(maxWidth: .infinity)
                }
                Divider()
                HStack(spacing: 12) {
                    Button(previewText("Back", "Назад")) {
                        if model.returning { model.reset() } else { entry.page = .code }
                    }.keyboardShortcut(.cancelAction)
                    Spacer(minLength: 0)
                    let reason = choices.blocked(model)
                    if let action = choices.next(model) {
                        Button(action.title) {
                            switch action {
                            case .group, .limit:
                                choices.search = ""
                                proxy.scrollTo("names", anchor: .top)
                            case .send, .refresh: proxy.scrollTo("approval", anchor: .top)
                            case .match(let name):
                                choices.search = name
                                proxy.scrollTo("names", anchor: .top)
                            }
                        }.buttonStyle(.link).fixedSize(horizontal: false, vertical: true)
                    } else {
                        Text(reason ?? previewText("You can change these groups later.", "Групи можна змінити пізніше."))
                        .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                    }
                    Button(model.returning ? previewText("Continue", "Далі") : previewText("Choose media", "Вибрати медіа")) {
                        guard choices.blocked(model) == nil else { return }
                        if model.returning { Task { await model.continueFromPeople() } }
                        else { model.leavePeople() }
                    }.buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction).disabled(reason != nil)
                }.controlSize(.large).frame(maxWidth: 704).padding(.horizontal, 24).padding(.vertical, 16)
            }
        }
        .font(.system(size: entry.large ? 19 : 14))
        .frame(minWidth: 720, minHeight: 520).background(Color(nsColor: .windowBackgroundColor))
        .disabled(model.connecting)
        .alert("Our Days", isPresented: Binding(get: { model.message != nil }, set: { if !$0 { model.message = nil } })) {
            Button("OK") { model.message = nil }
        } message: { Text(model.message ?? "") }
    }

    private func controls(_ cards: [Person], proxy: ScrollViewProxy) -> some View {
        VStack(spacing: 10) {
            HStack {
                TextField(previewText("Find a name", "Знайти ім’я"), text: $choices.search)
                    .textFieldStyle(.roundedBorder).onChange(of: choices.search) { choices.marked.removeAll() }
                if model.canSuggest && !model.unlinked.isEmpty {
                    Button(previewText("Review names ↓", "Переглянути імена ↓")) {
                        proxy.scrollTo("approval", anchor: .top)
                    }
                }
                Button(previewText("Include all", "Додати всіх")) { choices.includeAll(cards, in: model) }
                    .help(previewText("Include undecided names in this list. Keep out stays in force.", "Додати невизначені імена зі списку. Виключення залишаться."))
            }
            HStack {
                let count = choices.marked.count
                Text(previewText("\(count) selected", "Вибрано · \(count)")).monospacedDigit()
                Spacer()
                Picker(previewText("Set selected to", "Для вибраних"), selection: $choices.bulk) {
                    ForEach(FamilyChoice.allCases, id: \.self) { Text($0.title).tag($0) }
                }.fixedSize()
                Button(previewText("Apply", "Застосувати")) {
                    choices.apply(choices.bulk, to: cards.filter { choices.marked.contains($0.id) }, in: model)
                }.disabled(count == 0)
            }
        }
    }

    @ViewBuilder private func names(_ cards: [Person]) -> some View {
        let conflicts = model.policy.conflicts
        let folded = Set(cards.filter { choices.search.isEmpty && !conflicts.contains($0.id) && choices.isMatched($0, in: model) }.map(\.id))
        let visible = cards.filter { !folded.contains($0.id) }
        let source = model.source?.takeout == nil ? "Apple Photos" : "Google Photos Takeout"
        Text(source + (model.chosenDays.isEmpty ? previewText(" · All years", " · Усі роки") : model.chosenDays))
            .bold().padding(.leading, 10)
        if cards.isEmpty { Text(previewText("No matching names.", "Збігів немає.")) }
        if !visible.isEmpty { rows(visible) }
        if !folded.isEmpty {
            DisclosureGroup(isExpanded: $choices.expanded) {
                rows(cards.filter { folded.contains($0.id) })
            } label: {
                let excluded = folded.intersection(model.policy.blocked).count
                Text(previewText("Matched names · \(folded.count)    Kept out · \(excluded)",
                                 "Зіставлено · \(folded.count)    Виключено · \(excluded)"))
            }.padding(12).importCard()
        }
    }

    private func rows(_ cards: [Person]) -> some View {
        LazyVStack(spacing: 0) {
            ForEach(cards) { card in
                FamilyRow(model: model, choices: choices, card: card)
                if card.id != cards.last?.id { Divider().padding(.horizontal, 12) }
            }
        }.importCard()
    }

    private var approval: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text(model.album?.album ?? model.address).bold()
                Spacer()
                Button(previewText("Refresh", "Оновити")) { Task { await model.connectAlbum() } }
            }
            if model.connecting { ProgressView().controlSize(.small) }
            SuggestMembers(model: model)
            if let album = model.album, !model.canSuggest {
                if !model.unlinked.isEmpty {
                    Text(previewText("Match each name to someone in the album or choose a group. New members need administrator approval.",
                                     "Зіставте імена з людьми в альбомі або виберіть групу. Нових учасників має схвалити адміністратор."))
                }
                ForEach(model.unlinked) { card in
                    MemberChoice(model: model, card: card, album: album)
                }
            }
        }.padding(14).importCard()
    }
}
