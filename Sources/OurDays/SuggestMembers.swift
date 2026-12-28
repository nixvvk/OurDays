import AlbumCore
import SwiftUI

extension Wizard {
    var canSuggest: Bool {
        album?.suggestMembers == true && address.lowercased().hasPrefix("http://") &&
            history.address == address && !history.unfinished
    }

    var suggestionLimit: String? {
        guard let album, canSuggest, !requested.isEmpty else { return nil }
        if album.members.count + requested.count > 40 {
            return previewText("An album can have 40 members. Match names or leave some for later.",
                               "В альбомі може бути 40 учасників. Зіставте імена або залиште частину на потім.")
        }
        let entries = try? policy.memberRequests(for: requested, library: history.library)
        if entries == nil || entries?.contains(where: { $0.group == "friends" }) == true {
            return previewText("Check the groups and names. Each name can have up to 40 characters.",
                               "Перевірте групи й імена. Кожне ім’я може містити до 40 символів.")
        }
        return nil
    }

    func rememberSubmission(_ names: [Person: String], to album: AlbumInfo) {
        submittedAlbum = (album.albumId, album.generation)
        sentNames = names
    }

    func suggestMembers() async {
        guard canSuggest, let album, !connecting, !busy, !exporting, !comparing,
              policy.conflicts.isEmpty, !requested.isEmpty, suggestionLimit == nil else { return }
        connecting = true
        defer { connecting = false }
        do {
            let client = try AlbumClient(address)
            let entries = try policy.memberRequests(for: requested, library: history.library)
            let names = Dictionary(uniqueKeysWithValues: requested.map { ($0, group(for: $0)) })
            try await client.suggest(entries, to: album)
            rememberSubmission(names, to: album)
            message = previewText("List sent. After approval in Admin → Family, click Refresh.",
                                  "Список надіслано. Після схвалення в розділі «Керування → Родина» натисніть «Оновити».")
        } catch {
            message = previewText("Could not send this list. Refresh the album and check for duplicate names or more than 40 members.",
                                  "Не вдалося надіслати список. Оновіть альбом, перевірте повтори імен та обмеження у 40 учасників.")
        }
    }
}

struct SuggestMembers: View {
    @ObservedObject var model: Wizard
    var body: some View {
        if model.canSuggest && !model.unlinked.isEmpty {
            VStack(alignment: .leading) {
                Text(previewText("Send only the names and groups below to the administrator over unencrypted HTTP. This replaces any waiting list. No photos or password are sent.",
                                 "Адміністратор отримає лише імена й групи нижче через незашифрований HTTP. Список замінить попередній. Фото й пароль не надсилаються."))
                if !model.undecided.isEmpty {
                    Button(previewText("Select all undecided names", "Вибрати всі невизначені імена")) {
                        model.policy.requestAllUndecided(model.undecided)
                    }
                }
                if !model.requested.isEmpty {
                    Text(model.requested.map { $0.name + " · " + groupName(model.group(for: $0)) }.joined(separator: ", "))
                    if let reason = model.suggestionLimit { Text(reason).foregroundStyle(wizardWarning) }
                    Button(previewText("Send names for approval", "Надіслати імена на схвалення")) {
                        Task { await model.suggestMembers() }
                    }.disabled(!model.policy.conflicts.isEmpty || model.suggestionLimit != nil)
                }
            }.disabled(model.connecting || model.busy || model.comparing || model.exporting)
        }
    }
}
