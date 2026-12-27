import AlbumCore
import SwiftUI

private func cardLabel(_ card: Person) -> String {
    card.unnamed ? previewText("Group …","Група …") + card.id.suffix(5) : card.name
}

extension Wizard {
    var mappingCards: [Person] {
        library.people.filter { (policy.rules[$0.id]?.selected == true || skippedCards[$0.id] != nil)
            && (!$0.pet || policy.includePets) }
    }
    var unlinked: [Person] { selectedCards.filter { policy.aliases[$0.id] == nil } }
    var undecided: [Person] { unlinked.filter { !$0.unnamed && policy.requestedGroup(for: $0) == nil } }
    var requested: [Person] { unlinked.filter { policy.requestedGroup(for: $0) != nil } }
    func group(for card: Person) -> String { policy.requestedGroup(for: card) ?? "" }

    // Preview only changes the local choices. Reuse the ordinary Send and
    // administrator approval flow, including its on-disk consistency checks.
    func requestAllMembers() {
        guard stage == .preview, !busy, !exporting, !comparing, !memberLogin, !history.unfinished,
              !undecided.isEmpty, !unlinked.contains(where: \.unnamed) else { return }
        do {
            guard let album, history.matches(album), history.address == address,
                  history.policy == policy, let store else { throw TransferError.changed }
            var saved = try store.load()
            guard saved.library == history.library, saved.matches(album), saved.address == address,
                  saved.policy == policy, !saved.unfinished else { throw TransferError.changed }
            saved.policy.requestAllUndecided(undecided)
            try store.save(saved)
            history = saved
            policy = saved.policy
            memberLoginCancelled = false
        } catch {
            message = previewText("Could not save your choices. Reconnect in Rules before trying again.",
                                  "Не вдалося зберегти вибір. Під’єднайтеся ще раз у розділі «Правила».")
        }
    }

    // Only included cards get choices. In particular a Keep out rule cannot be
    // removed by changing the destination of an unrelated card.
    func chooseMember(_ choice: String, for card: Person) {
        guard mappingCards.contains(card), let album else { return }
        if choice == "#skip" {
            guard let rule = policy.rules[card.id], rule.selected else { return }
            role(card).wrappedValue = .neutral
            skippedCards[card.id] = rule
        } else {
            guard choice == "#choose" || album.choices(for: card).contains(where: { $0.id == choice }) else { return }
            if let rule = skippedCards[card.id] { role(card).wrappedValue = rule }
            policy.forgetMemberChoice(card.id)
            policy.aliases[card.id] = choice == "#choose" ? nil : choice
        }
        memberLoginCancelled = false
    }

    var memberProblem: String? {
        guard let album, !videoOnly else { return nil }
        if album.unlabelledImport != true && plan.ready.contains(where: policy.recognizeOnAlbum) {
            return TransferError.recognitionUnavailable.localizedDescription
        }
        if plan.petReviews > 0 && album.petScanReview != true {
            return TransferError.petReviewUnavailable.localizedDescription
        }
        let missing = selectedCards.filter { card in
            guard let id = policy.aliases[card.id] else { return false }
            return !album.choices(for: card).contains { $0.id == id }
        }
        if !missing.isEmpty {
            return previewText("Choose a current member for ", "Виберіть наявного учасника для ") + missing.map(\.name).joined(separator: ", ")
        }
        let cards = unlinked
        guard !cards.isEmpty else { return nil }
        let unnamed = cards.filter(\.unnamed)
        if !unnamed.isEmpty {
            return previewText("Link each unnamed group to an existing member or choose Not included — ",
                               "Пов’яжіть кожну групу без імені з учасником або виберіть «Не додавати» — ") +
                unnamed.map(cardLabel).joined(separator: ", ")
        }
        let names = cards.map(\.name).joined(separator: ", ")
        if history.unfinished {
            return previewText("Finish or set aside the previous import before adding ", "Завершіть або відкладіть попередній імпорт, перш ніж додати ") + names
        }
        if canSuggest {
            return previewText("Send names for approval in Rules. After the administrator adds them, click Refresh.",
                               "Надішліть імена на схвалення в правилах. Коли адміністратор їх додасть, натисніть «Оновити».")
        }
        if !undecided.isEmpty {
            return previewText("Choose what to do with these cards — ", "Виберіть дію для цих карток — ") +
                undecided.map(cardLabel).joined(separator: ", ")
        }
        if !address.lowercased().hasPrefix("https://") {
            return previewText("Connect using the album’s HTTPS or HTTPS proxy address to sign in securely and add ",
                               "Під’єднайтеся через HTTPS або HTTPS-проксі альбому, щоб безпечно увійти й додати ") + names
        }
        if !album.canCheckNames || album.createMembers != true {
            return previewText("Update the album server or link to existing members in Rules — ",
                               "Оновіть сервер або зіставте з учасниками в правилах — ") + names
        }
        if album.members.count + cards.count > 40 {
            return previewText("An album can have 40 members. Link or skip \(album.members.count + cards.count - 40) of these cards — ",
                               "В альбомі може бути 40 учасників. Зіставте або пропустіть \(album.members.count + cards.count - 40) карток — ") + names
        }
        var used = Set(album.members.flatMap { [$0.name] + $0.aliases }.map { $0.lowercased() })
        let invalid = cards.filter { card in
            guard let item = try? NewMember(card: card, group: group(for: card), library: history.library) else { return true }
            return !used.insert(item.name.lowercased()).inserted
        }
        guard !invalid.isEmpty else { return nil }
        return previewText("Each new member needs a unique name of up to 40 characters without commas or < >. Link, rename in your library or skip — ",
                           "Потрібні унікальні імена до 40 символів без ком і < >. Зіставте, перейменуйте в бібліотеці або пропустіть — ") + invalid.map(\.name).joined(separator: ", ")
    }

    func beginApprovedSend(unchecked: Bool) {
        guard !busy, !exporting, !comparing, allowed, stage == .preview, hasTransfer,
              memberProblem == nil, album != nil, reviewed else { return }
        if mapped { send(allowUnchecked: unchecked); return }
        guard !requested.isEmpty, requested == unlinked else { return }
        approvedUnchecked = unchecked
        memberLogin = true
    }

    func cancelMemberLogin() {
        memberLogin = false
        approvedUnchecked = false
        memberLoginCancelled = true
    }

    func applyMembers(_ created: [Member], cards: [Person], previous: AlbumInfo, latest: AlbumInfo) throws {
        guard let store, previous == album, !cards.isEmpty, cards == requested, cards == unlinked, created.count == cards.count,
              history.matches(latest), history.address == address, history.policy == policy,
              !history.unfinished else { throw TransferError.changed }
        var updated = try store.load()
        guard updated.library == history.library, updated.matches(previous), updated.address == address,
              updated.policy == policy, !updated.unfinished, updated.takeoutZone == history.takeoutZone,
              updated.sender(for: previous) == history.sender(for: previous) else { throw TransferError.changed }
        for (card, member) in zip(cards, created) {
            guard latest.choices(for: card).contains(member) else { throw TransferError.changed }
            updated.policy.aliases[card.id] = member.id
        }
        guard updated.policy.conflicts.isEmpty, updated.policy.plan(library).ready == plan.ready else {
            throw TransferError.changed
        }
        updated.rememberIncluded(in: library)
        try store.save(updated)
        let checked = repeatCheck, selection = toSend
        history = updated
        policy = updated.policy
        album = latest
        repeatCheck = checked
        guard mapped, selection == toSend else { throw TransferError.changed }
    }
}

struct MemberChoice: View {
    @ObservedObject var model: Wizard
    let card: Person
    let album: AlbumInfo
    var body: some View {
        let skip = model.skippedCards[card.id] != nil
        let alias = model.policy.aliases[card.id]
        let choice = Binding(get: { skip ? "#skip" : alias ?? "#choose" },
                             set: { model.chooseMember($0, for: card) })
        VStack(alignment: .leading) {
            HStack {
                if card.unnamed, let crop = model.library.crops.example(for: card.id, since: model.policy.startDate) {
                    LocalThumbnail(id: crop.id, region: crop.region, since: nil)
                        .id(crop.id + card.id)
                }
                Text(cardLabel(card)).lineLimit(2)
                Spacer()
                Picker(cardLabel(card), selection: choice) {
                    Text(previewText("Choose a member", "Виберіть учасника")).tag("#choose")
                    ForEach(["family","relatives","friends","pets"], id: \.self) { group in
                        let choices = album.choices(for: card).filter { $0.displayGroup == group }
                        if !choices.isEmpty {
                            Section(groupName(group)) {
                                ForEach(choices) { member in
                                    Text(previewText("Linked to ", "Пов’язано з ") + member.name).tag(member.id)
                                }
                            }
                        }
                    }
                    Text(previewText("Not included", "Не додавати")).tag("#skip")
                }.labelsHidden().frame(maxWidth: 250)
            }
            if !skip && alias == nil && !card.unnamed {
                HStack {
                    Toggle(model.canSuggest ? previewText("Suggest to administrator", "Запропонувати адміністратору") : previewText("Create new member", "Створити нового учасника"), isOn: Binding(
                        get: { model.policy.requestedGroup(for: card) != nil },
                        set: { enabled in
                            if enabled { model.policy.requestMember(card) }
                            else { model.policy.forgetMemberChoice(card.id) }
                            model.memberLoginCancelled = false
                        })).toggleStyle(.checkbox)
                    if model.policy.requestedGroup(for: card) != nil {
                        Spacer()
                        if card.pet { Text(groupName("pets")) }
                        else {
                            Picker(previewText("Group", "Група"), selection: Binding(
                                get: { model.group(for: card) },
                                set: { model.policy.requestMember(card, group: $0) })) {
                                ForEach(model.canSuggest ? ["family","relatives"] : ["family","relatives","friends"], id: \.self) { Text(groupName($0)).tag($0) }
                            }.frame(maxWidth: 215)
                        }
                    }
                }
            }
            if skip {
                Text(previewText("Other people can still select this photo. Use Keep out in People to exclude it.",
                                 "Фото може потрапити до вибірки через інших людей. Щоб виключити, виберіть «Виключити» у розділі «Люди»."))
            } else if let alias, model.selectedCards.filter({ model.policy.aliases[$0.id] == alias }).count > 1 {
                Text(previewText("These cards count as one member.", "Ці картки враховуються як один учасник."))
            }
        }
    }
}

struct MemberSummary: View {
    @ObservedObject var model: Wizard
    var body: some View {
        if let problem = model.memberProblem {
            Text(problem).foregroundStyle(.orange)
            if !model.canSuggest && !model.undecided.isEmpty && !model.history.unfinished &&
                !model.unlinked.contains(where: \.unnamed) {
                Button(previewText("Create all as new members", "Створити всіх як нових учасників")) {
                    model.requestAllMembers()
                }.disabled(model.comparing || model.busy || model.exporting)
                Text(previewText("Selects the undecided cards. You still review and sign in before sending.",
                                 "Позначає картки без рішення. Перед надсиланням перевірте вибір і ввійдіть."))
                    .font(.caption)
            }
            Button(previewText("Go to Rules", "Перейти до розділу «Правила»")) { model.stage = .rules }
        } else if model.toSend.isEmpty {
            Text(previewText("No photos left to send with this selection.", "За цим вибором немає фото для надсилання."))
            Button(previewText("Review selection", "Перевірити вибір")) { model.stage = .rules }
        } else if !model.unlinked.isEmpty {
            Text(previewText("Sign in once to add these members before sending — ", "Увійдіть один раз, щоб додати учасників перед надсиланням — ") +
                 model.requested.map { $0.name + " · " + groupName(model.group(for: $0)) }.joined(separator: ", "))
            if model.memberLoginCancelled {
                Button(previewText("Sign in and send…", "Увійти й надіслати…")) { model.confirmSend() }
            }
        }
    }
}

@MainActor
private final class MemberForm: ObservableObject {
    @Published var name = ""
    @Published var password = ""
    @Published var notice = ""
    @Published var working = false
}

struct MemberApproval: View {
    @ObservedObject var model: Wizard
    @StateObject private var form = MemberForm()

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text(previewText("Add members and send", "Додати учасників і надіслати")).font(.title2.bold())
            Text(model.address)
            Text(model.requested.map(\.name).joined(separator: ", ")).lineLimit(5)
            Text(previewText("Use the album administrator account. This sign-in ends before the photos are sent.",
                             "Увійдіть як адміністратор альбому. Сеанс закінчиться до надсилання фото."))
            TextField(previewText("Administrator", "Адміністратор"), text: $form.name)
            SecureField(previewText("Password", "Пароль"), text: $form.password)
            if !form.notice.isEmpty { Text(form.notice).foregroundStyle(.orange) }
            HStack {
                Button(previewText("Cancel", "Скасувати")) { form.password = ""; model.cancelMemberLogin() }
                Spacer()
                if form.working { ProgressView().controlSize(.small) }
                Button(previewText("Sign in and send", "Увійти й надіслати")) {
                    form.working = true
                    Task { await authorize() }
                }.disabled(form.name.isEmpty || form.password.isEmpty).buttonStyle(.borderedProminent)
            }
        }.disabled(form.working).padding(28).frame(width: 460).interactiveDismissDisabled()
            .onDisappear { form.password = "" }
    }

    private func authorize() async {
        defer { form.password = ""; form.working = false }
        do {
            guard let album = model.album, model.memberProblem == nil, let store = model.store, let source = model.source,
                  model.allowed, !model.comparing, model.policy == model.history.policy else { throw TransferError.changed }
            let cards = model.requested, saved = try store.load()
            let selection = model.plan.ready, people = model.library.people
            guard !cards.isEmpty, cards == model.unlinked, saved.matches(album), saved.library == model.history.library, !saved.unfinished,
                  saved.address == model.address, saved.policy == model.policy else { throw TransferError.changed }
            let proposed = try saved.policy.memberRequests(for: cards, library: saved.library)
            let session = try NameReview(address: model.address, album: album)
            _ = try await Task.detached {
                try source.verify(selection: selection, people: people, policy: saved.policy, history: saved)
            }.value
            guard model.memberLogin, model.album == album, model.policy == saved.policy,
                  model.unlinked == cards, model.requested == cards else { throw TransferError.changed }
            let latest: AlbumInfo, created: [Member]
            do {
                try await session.login(name: form.name, password: form.password)
                form.password = ""
                (latest, created) = try await session.addMembers(proposed)
            } catch {
                form.password = ""
                await session.close()
                throw error
            }
            await session.close()
            try model.applyMembers(created, cards: cards, previous: album, latest: latest)
            model.memberLogin = false
            model.memberLoginCancelled = false
            model.send(allowUnchecked: model.approvedUnchecked)
        } catch {
            form.notice = previewText("No photos sent. Check the sign-in or cancel and refresh the member list in Rules before retrying.",
                                 "Фото не надіслано. Перевірте дані або скасуйте й оновіть список учасників у правилах.")
        }
    }
}
