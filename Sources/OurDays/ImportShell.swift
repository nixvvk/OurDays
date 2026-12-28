import AlbumCore
import SwiftUI
import Photos

/// Own the transition until the reader has returned. During a scan the existing
/// wizard already points at People, even though its counts are not ready.
@MainActor
final class ImportEntry: ObservableObject {
    enum Page { case library, reading, code, classic }
    enum Input { case photos, folder, archive, takeout }

    @Published var page = Page.library
    @Published var problem: String?
    @Published var authorization: PHAuthorizationStatus = .notDetermined
    var denied: Bool { authorization != .authorized && authorization != .notDetermined }
    var fullAccess: Bool { authorization == .authorized }

    func refreshAccess(_ status: PHAuthorizationStatus = PHPhotoLibrary.authorizationStatus(for: .readWrite)) {
        if denied && status == .authorized { problem = nil }
        authorization = status
    }

    @Published var large = false
    @Published var takeout = false
    @Published var suggestion: URL?
    @Published var recent: HistoryFile?
    var prefersClassic = false
    @Published var advanced = false
    var guided = false
    @Published var submitting = false

    func discover(_ model: Wizard) async {
        let chosen = model.chosenLibrary
        let (file, last) = await Task.detached {
            (chosen ?? LibraryChoice.suggestion(), HistoryFile.recent())
        }.value
        guard !Task.isCancelled, page == .library, chosen == model.chosenLibrary else { return }
        suggestion = file
        recent = last
        await model.greet(file)
    }

    func read(_ input: Input, _ model: Wizard) {
        begin(model, photos: input == .photos) {
            switch input {
            case .photos: await model.connect()
            case .folder: await model.chooseTakeout(photoFolder: true)
            case .archive: await model.chooseTakeout(archives: true)
            case .takeout: await model.chooseTakeout()
            }
        }
    }

    func begin(_ model: Wizard, photos: Bool, operation: @escaping @MainActor () async -> Void) {
        guard page == .library, !model.busy, !model.connecting else { return }
        page = .reading
        problem = nil
        Task {
            await operation()
            finish(model, photos: photos)
        }
    }

    func finish(_ model: Wizard, photos: Bool) {
        // A failed stills scan can still import videos. Keep the existing retry
        // and Videos only controls instead of discarding the selected source.
        if model.source != nil && model.choosingMedia {
            page = .classic
            return
        }
        problem = model.message
        model.message = nil
        guard model.source != nil, model.videoOnly || model.libraryRead != nil else {
            if photos && model.accessDenied { authorization = .denied }
            model.reset()
            model.otherLibrary = true
            page = .library
            return
        }
        if photos { authorization = .authorized }
        // Keep the existing repair and unfinished-import gates ahead of pairing.
        advanced = false
        guided = !model.history.unfinished && (model.videoOnly || (model.issues.isEmpty && !model.plan.paused))
        page = guided ? .code : .classic
    }

    func returningRoute(_ model: Wizard) -> Bool {
        page == .library && !prefersClassic && model.returning && model.stage != .start
    }

    func returningChoices(_ model: Wizard) -> Bool {
        returningRoute(model) && !advanced && !model.looking && model.album != nil &&
            model.code.library == nil && model.issues.isEmpty && !model.history.unfinished
    }

    func back(_ model: Wizard) {
        guard !submitting, !model.connecting else { return }
        guided = false
        model.reset()
        model.otherLibrary = true
        problem = nil
        page = .library
    }

    func blocked(_ model: Wizard) -> String? {
        if submitting || model.connecting { return previewText("Connecting…", "Під’єднуємося…") }
        if model.code.library != nil && model.connectedPerson != nil {
            return previewText("Choose which library to use.", "Виберіть медіатеку.")
        }
        if model.album != nil { return nil }
        if model.address.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return previewText("Enter the album address.", "Введіть адресу альбому.")
        }
        if (try? AlbumAddress(model.address)) == nil {
            return previewText("Check the album address.", "Перевірте адресу альбому.")
        }
        if !model.code.text.isEmpty && ConnectCode.digits(model.code.text) == nil {
            return previewText("Enter all 12 digits.", "Введіть усі 12 цифр.")
        }
        return nil
    }

    /// Capture the saved destination before connecting. A new code can
    /// replace the sender and is cleared by connectAlbum on success.
    func maySkipConfirmation(_ model: Wizard, saved: History, address: String, usedCode: Bool) -> Bool {
        guard !usedCode, !saved.unfinished, !model.history.unfinished,
              let album = model.album, let sender = saved.sendsFor,
              saved.albumId?.isEmpty == false, saved.generation != nil, saved.matches(album),
              saved.library == model.history.library, model.connectedPerson?.id == sender.id,
              !address.isEmpty, saved.address == address, model.address == address,
              model.history.address == address, model.history.matches(album),
              model.code.library == nil, !model.showsCodeLine, model.code.problem == nil,
              problem == nil, model.refused == nil, model.message == nil else { return false }
        return true
    }

    func connect(_ model: Wizard) {
        guard page == .code, blocked(model) == nil else { return }
        if model.album != nil { page = .classic; return }
        let saved = model.history, address = model.address, usedCode = !model.code.text.isEmpty
        submitting = true
        problem = nil
        model.code.problem = nil
        Task {
            defer { submitting = false }
            if !usedCode { await model.connectAlbum() }
            else { await model.useCode() }
            problem = model.code.problem ?? model.message
            model.message = nil
            if model.refused != nil || (model.album != nil && problem != nil) {
                model.message = problem
                page = .classic
            } else if maySkipConfirmation(model, saved: saved, address: address, usedCode: usedCode) {
                page = .classic
            }
        }
    }
}

struct WizardView: View {
    @ObservedObject var model: Wizard
    @StateObject private var entry = ImportEntry()

    var body: some View {
        let guided = (entry.page == .classic && entry.guided && !entry.advanced) || entry.returningChoices(model)
        if guided && model.stage == .people &&
            !model.busy && !model.choosingMedia && model.issues.isEmpty && model.refused == nil &&
            !model.plainFolder && !model.history.unfinished && model.library.people.contains(where: { !$0.unnamed }) {
            FamilyPage(model: model, entry: entry)
        } else if model.returning && !model.looking && model.showMediaCheck && model.refused == nil {
            MediaPage(model: model, entry: entry)
        } else if guided &&
            !model.busy && !model.choosingMedia && model.refused == nil && !model.history.unfinished &&
            (model.stage == .rules || model.showMediaCheck) {
            MediaPage(model: model, entry: entry)
        } else if entry.page == .classic || model.check != nil || model.looking ||
            (entry.page == .library && (model.stage != .start || model.showsGreeting || model.busy)) {
            ClassicWizardView(model: model, guided: (entry.guided || entry.returningRoute(model) || model.looking) && model.stage != .start, large: entry.large)
                .onAppear { if model.stage == .preview { model.guidedCheck = false } }
                .onChange(of: model.stage) { _, stage in
                    if stage == .start && !entry.prefersClassic {
                        entry.advanced = false
                        entry.guided = false
                        entry.page = .library
                    }
                }
        } else {
            ImportShell(model: model, entry: entry)
                .onAppear { entry.refreshAccess() }
                .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
                    entry.refreshAccess()
                }
                .onChange(of: entry.page) { if entry.page == .library { entry.refreshAccess() } }
                .task(id: model.chosenLibrary) { await entry.discover(model) }
        }
    }
}

struct ImportShell: View {
    @ObservedObject var model: Wizard
    @ObservedObject var entry: ImportEntry

    static var build: String {
        let info = Bundle.main.infoDictionary
        guard let version = info?["CFBundleShortVersionString"] as? String,
              let number = info?["CFBundleVersion"] as? String else { return "Our Days · dev" }
        return "Our Days \(version) (\(number))"
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                ImportStatus(model: model, step: entry.page == .code ? 2 : 1)
                Spacer()
                Menu {
                    Button(entry.large ? previewText("Standard text", "Звичайний текст") : previewText("Larger text", "Більший текст")) { entry.large.toggle() }
                    if entry.page == .library {
                        Button(previewText("Try the demo", "Спробувати демо")) { model.sample() }
                        Button(previewText("Library check…", "Перевірити медіатеку…")) {
                            entry.page = .classic
                            Task { await model.connect(checkOnly: true) }
                        }
                        Button(previewText("Use previous layout", "Попередній вигляд")) { entry.prefersClassic = true; entry.page = .classic }
                    }
                } label: { Image(systemName: "ellipsis.circle") }
                .menuStyle(.borderlessButton).fixedSize()
                .accessibilityLabel(previewText("Import options", "Параметри імпорту"))
            }.frame(maxWidth: 704).padding(.horizontal, 24).padding(.top, 24)
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    if entry.page == .code { AlbumPage(model: model, entry: entry) }
                    else { LibraryPage(model: model, entry: entry, wait: model.libraryWait) }
                }
                .frame(maxWidth: 704, alignment: .leading).padding(.horizontal, 24).padding(.vertical, 14).frame(maxWidth: .infinity)
            }
            Divider()
            Group {
                if entry.page == .code { AlbumActions(model: model, entry: entry) }
                else { LibraryActions(model: model, entry: entry, wait: model.libraryWait) }
            }.frame(maxWidth: 704).padding(.horizontal, 24).padding(.vertical, 16)
        }
        .font(.system(size: entry.large ? 19 : 14))
        .frame(minWidth: 720, minHeight: 520)
        .background(Color(nsColor: .windowBackgroundColor))
        .onChange(of: entry.page) {
            switch entry.page {
            case .reading: AccessibilityNotification.Announcement(previewText("Reading your library", "Читаємо медіатеку")).post()
            case .code: AccessibilityNotification.Announcement(previewText("Connect to the album", "Під’єднатися до альбому")).post()
            default: break
            }
        }
        .onChange(of: entry.problem) {
            if let problem = entry.problem { AccessibilityNotification.Announcement(problem).post() }
        }
        .onChange(of: model.album?.album) {
            if let name = model.album?.album {
                AccessibilityNotification.Announcement(previewText("Connected to \(name)", "Під’єднано до «\(name)»")).post()
            }
        }
    }
}

struct ImportRow<Control: View>: View {
    let icon, title, note: String
    @ViewBuilder var control: () -> Control
    var body: some View {
        HStack(spacing: 16) {
            Image(systemName: icon).foregroundStyle(.secondary).frame(width: 24).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 5) {
                Text(title).fontWeight(.medium)
                Text(note).foregroundStyle(.secondary)
            }.fixedSize(horizontal: false, vertical: true).accessibilityElement(children: .combine)
            Spacer(minLength: 0)
            control()
        }.padding(16)
    }
}

extension View {
    func importCard() -> some View {
        background(.primary.opacity(0.045), in: RoundedRectangle(cornerRadius: 12))
    }

    func importTitle(_ large: Bool) -> some View {
        font(.system(size: large ? 32 : 26, weight: .bold)).accessibilityAddTraits(.isHeader)
    }
}

struct ImportStatus: View {
    @ObservedObject var model: Wizard
    var step: Int?

    private var sender: String {
        if let name = model.connectedPerson?.name {
            return previewText("Sending for \(name)", "Від імені: \(name)")
        }
        return previewText("Not connected with a code", "Без під’єднання за кодом")
    }

    var body: some View {
        let n = step ?? (model.looking ? 1 : min(5, model.stage.number + 1))
        let progress = previewText("Step \(n) of 5", "Крок \(n) із 5")
        let identity = n == 1 && model.connectedPerson == nil ? "" : sender + "   ·   "
        VStack(alignment: .leading, spacing: 4) {
            Text(progress + "   ·   " + identity + ImportShell.build)
            if model.returning && n > 1 && model.album != nil && model.refused == nil {
                let labels = [previewText("Library", "Медіатека"), previewText("Album", "Альбом"),
                              previewText("Family", "Родина"), previewText("Media", "Медіа")]
                Text(labels.prefix(n - 1).map { "✓ " + $0 }.joined(separator: "   "))
                    .accessibilityLabel(previewText("Completed steps", "Завершені кроки") + " " + labels.prefix(n - 1).joined(separator: ", "))
            }
        }.foregroundStyle(.secondary)
    }
}
