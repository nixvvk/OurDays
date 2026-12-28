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

    /// Re-evaluate only included cards after a partial approval. The album
    /// resolves unique names and aliases. Unmatched requests stay editable.
    func matchCards(in info: AlbumInfo, policy: inout Policy) {
        var aliases = policy.aliases
        for person in library.people where policy.rules[person.id]?.selected == true {
            aliases[person.id] = info.match(person, previous: aliases[person.id])
        }
        policy.aliases = aliases
    }

    /// `code`: the 12 digits that the person typed. Without them the album is opened the way this computer is connected to it.
    func connectAlbum(code typed: String? = nil) async {
        // Videos only reads no people, so saved rules have no cards here. That pauses photos, and must not stop this.
        guard !demo, !connecting, !busy, videoOnly || (issues.isEmpty && !plan.paused) else { return }
        connecting = true
        if typed == nil { album = nil }
        defer { connecting = false }
        var step = code
        do {
            let open = try AlbumClient(address), first = try await open.info()
            step.offered = first.takesCodes
            code.offered = step.offered
            let (client, info) = if let typed { try await open.connect(code: typed, computer: computerName, info: first, keys: keys) }
                else { try await open.opened(first, keys: keys) }
            // The first question with the key: a computer that was removed hears it here and not in the middle of an import.
            // Otherwise it can wait for the next time, without an answer the import only begins earlier.
            var known = [AlbumLibrary]()
            do { known = try await client.libraries() } catch let problem as ConnectProblem { throw problem } catch {}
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
            next.send(for: client.member, in: info)
            let switched = !history.address.isEmpty && (!history.matches(info)
                || (info.albumId == nil && history.address != next.address))
            if plainFolder { next.policy.includeUnlabelled = true }
            matchCards(in: info, policy: &next.policy)
            try store?.save(next)
            history = next
            if !videoOnly, let export = source?.takeout { library = next.applying(to: next.policy.typed(export.catalog)) }
            let media = policy.media
            policy = next.policy
            if mediaImport { policy.media = media }
            address = next.address
            album = info
            refused = nil
            if client.member != nil { step = CodeStep(offered: step.offered) }
            step.library = history.offers(known).first
            code = step
            if let store { Task.detached(priority: .utility) { try? await client.deliverReports(store) } }
            if switched { datesChosen = false }
            proposeDates()
            if switched && !videoOnly {
                skippedCards = [:]
                reviewDestination()
            }
        } catch {
            if typed == nil {
                refused = refusal(error)
                if refused == nil { message = error.localizedDescription }
            } else { code.problem = error.localizedDescription }
        }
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
            Text(model.videoOnly ? previewText("Family album", "Сімейний альбом")
                 : previewText("Family album · optional", "Сімейний альбом · за бажанням")).font(.headline)
            HStack {
                TextField("https://album.local", text: $model.address)
                    .textFieldStyle(.roundedBorder)
                    .accessibilityLabel(previewText("Home album address", "Адреса домашнього альбому"))
                    .help(previewText("Paste the address printed by the computer running your album.",
                                      "Вставте адресу, яку показав комп’ютер з альбомом."))
                    .onChange(of: model.address) { _, value in
                        if value != model.history.address { model.album = nil }
                    }
                Button(model.connecting ? previewText("Connecting…", "Під’єднуємося…")
                       : model.album == nil ? previewText("Connect", "Під’єднатися") : previewText("Refresh", "Оновити")) {
                    Task { await model.connectAlbum() }
                }
            }.disabled(model.connecting).id("video-connection")
            if model.videoOnly && model.videoStep == .connect {
                Text(model.videoStep.hint).bold().foregroundStyle(wizardWarning)
            }
            if let album = model.album {
                Label(previewText("Connected to \(album.album)", "Під’єднано до «\(album.album)»"), systemImage: "checkmark.circle.fill").bold()
                if let person = model.connectedPerson {
                    Label(previewText("Sending for \(person.name)", "Від імені: \(person.name)"), systemImage: "checkmark.circle.fill").bold()
                    SameLibrary(model: model)
                } else if model.address.hasPrefix("http:") {
                    Label(previewText("HTTP sends files and locations unencrypted on your network.",
                                      "HTTP надсилає файли й місця зйомки мережею без шифрування."), systemImage: "exclamationmark.triangle")
                        .foregroundStyle(wizardWarning)
                }
                if album.recordsSenders == true, model.connectedPerson == nil {
                    Picker(model.videoOnly ? previewText("Who is sending these videos?", "Хто надсилає ці відео?")
                           : previewText("Who is sending these photos?", "Хто надсилає ці фото?"), selection: Binding(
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
                CodeLine(model: model)
                SuggestMembers(model: model)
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
                Text(model.videoOnly
                     ? previewText("Paste the address printed by the computer running your album. Allow Local Network access if asked. Videos can only go to an album.",
                                   "Вставте адресу, яку показав комп’ютер з альбомом. Якщо Mac запитає, дозвольте доступ до локальної мережі. Відео можна надіслати лише до альбому.")
                     : previewText("Paste the address printed by the computer running your album. Connect to match names. Allow Local Network access if asked. Leave this blank for local copies.",
                                   "Вставте адресу, яку показав комп’ютер з альбомом. Під’єднайтеся, щоб зіставити імена. Якщо Mac запитає, дозвольте доступ до локальної мережі. Для локальних копій залиште поле порожнім."))
                CodeLine(model: model)
            }
        }
    }
}
