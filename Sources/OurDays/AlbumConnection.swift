import AlbumCore
import SwiftUI

extension Wizard {
    var selectedCards: [Person] {
        if videoOnly { return [] }
        let ids = policy.included
        return library.people.filter { ids.contains($0.id) && (!$0.pet || policy.includePets) }
    }

    var mapped: Bool {
        guard let album else { return false }
        if videoOnly { return true }
        guard policy.conflicts.isEmpty else { return false }
        return selectedCards.allSatisfy { card in
            album.choices(for: card).contains { $0.id == policy.aliases[card.id] }
        }
    }

    func connectAlbum() async {
        // Videos only reads no people, so saved rules have no cards here. That pauses photos, and must not stop this.
        guard !demo, !connecting, !busy, videoOnly || (issues.isEmpty && !plan.paused) else { return }
        connecting = true
        album = nil
        defer { connecting = false }
        do {
            let client = try AlbumClient(address)
            let info = try await client.info()
            var next = history
            next.policy = policy
            if !videoOnly { next.rememberIncluded(in: library) }
            do {
                try next.connect(client.address.url.absoluteString, album: info)
            } catch {
                message = previewText(
                    "This unfinished import belongs to another album or an earlier backup. Reconnect to the original album, or set aside the unfinished import in Preview.",
                    "Цей незавершений імпорт належить іншому альбому або попередній версії. Під’єднайте початковий альбом або відкладіть імпорт у попередньому перегляді.")
                return
            }
            let switched = !history.address.isEmpty && (!history.matches(info)
                || (info.albumId == nil && history.address != next.address))
            if plainFolder { next.policy.includeUnlabelled = true }
            for person in library.people where next.policy.rules[person.id]?.selected == true {
                next.policy.aliases[person.id] = info.match(person, previous: next.policy.aliases[person.id])
            }
            try store?.save(next)
            history = next
            if !videoOnly, let export = source?.takeout { library = next.applying(to: next.policy.typed(export.catalog)) }
            let media = policy.media
            policy = next.policy
            if mediaImport { policy.media = media }
            address = next.address
            album = info
            if switched && !videoOnly {
                skippedCards = [:]
                reviewDestination()
            }
        } catch { message = error.localizedDescription }
    }
}

func groupName(_ group: String) -> String {
    switch group {
    case "relatives": previewText("Relatives", "Родичі")
    case "friends": previewText("Friends", "Друзі")
    case "pets": previewText("Pets", "Тварини")
    default: previewText("Family", "Родина")
    }
}

struct AlbumConnection: View {
    @ObservedObject var model: Wizard

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Family album · optional").font(.headline)
            HStack {
                TextField("https://album.local", text: $model.address)
                    .textFieldStyle(.roundedBorder)
                    .accessibilityLabel("Home album address")
                    .help("Paste the address printed by the computer running your album.")
                    .onChange(of: model.address) { _, value in
                        if value != model.history.address { model.album = nil }
                    }
                Button(model.connecting ? "Connecting…" : model.album == nil ? "Connect" : "Refresh") {
                    Task { await model.connectAlbum() }
                }
            }.disabled(model.connecting)
            if let album = model.album {
                Label("Connected to \(album.album)", systemImage: "checkmark.circle.fill").bold()
                if model.address.hasPrefix("http:") {
                    Label("HTTP sends files and locations unencrypted on your network.", systemImage: "exclamationmark.triangle")
                        .foregroundStyle(wizardWarning)
                }
                if album.recordsSenders == true {
                    Picker(previewText("Who is sending these photos?", "Хто надсилає ці фото?"), selection: Binding(
                        get: { model.history.sender(for: album) ?? "" },
                        set: { model.history.chooseSender($0, for: album) })) {
                        Text(previewText("Rather not say", "Не вказувати")).tag("")
                        ForEach(album.senderOptions) { member in
                            Text(member.name).tag(member.id)
                        }
                    }
                    Text(previewText("Only administrators see the sender. This applies to new batches.",
                                     "Відправника бачать лише адміністратори. Вибір діє для нових партій."))
                        .font(.callout).foregroundStyle(.secondary)
                }
                ForEach(model.mappingCards) { card in
                    MemberChoice(model: model, card: card, album: album)
                }
                if let problem = model.memberProblem {
                    Text(problem).foregroundStyle(.orange)
                }
                if !model.policy.conflicts.isEmpty {
                    let names = model.library.people.filter { model.policy.conflicts.contains($0.id) }.map(\.name)
                    Text(previewText("In People, give all cards for this member the same rule. Choose Keep out for all to exclude them, or Include for all to share. Check these cards — ",
                                     "У розділі «Люди» застосуйте одне правило до всіх карток цієї людини. Щоб виключити, виберіть «Виключити» для всіх, щоб додати — «Додати» для всіх. Перевірте картки — ") + names.joined(separator: ", "))
                        .foregroundStyle(.orange)
                    Button(previewText("Fix rules in People", "Змінити правила в розділі «Люди»")) { model.stage = .people }
                }
            } else {
                Text("Paste the address printed by the computer running your album. Connect to match names. Allow Local Network access if asked. Leave this blank for local copies.")
            }
        }
    }
}
