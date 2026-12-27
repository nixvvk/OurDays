import AppKit
import SQLite3
import AlbumCore
import SwiftUI
import UniformTypeIdentifiers

/// Suggest the library in Pictures. Photos names it in the language of the Mac, so look by type and not by name.
/// Never guess which of several libraries is active. The PhotoKit cross-check still runs on connect.
private func chooserText(_ en: String, _ uk: String) -> String {
    Locale.preferredLanguages.first?.hasPrefix("uk") == true ? uk : en
}

enum LibraryChoice {
    static let pictures = FileManager.default.urls(for: .picturesDirectory, in: .userDomainMask).first
        ?? FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Pictures", isDirectory: true)
    static let usual = pictures.appendingPathComponent("Photos Library.photoslibrary", isDirectory: true)

    /// The library with the English name, or the only one in the folder. With several others, the person chooses.
    static func suggestion(in folder: URL = pictures) -> URL {
        let english = folder.appendingPathComponent(usual.lastPathComponent, isDirectory: true)
        let found = ((try? FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)) ?? []).filter(accepts)
        return found.contains { $0.lastPathComponent == english.lastPathComponent } || found.count != 1 ? english : found[0]
    }

    // An extension lookup can produce a dynamic type that greys out real libraries.
    // If Photos has no registered type, leave the panel unfiltered. We still check
    // the selected package, its read-only index and the PhotoKit match.
    static let packageType = UTType("com.apple.photos.library")

    static func accepts(_ url: URL) -> Bool {
        url.isFileURL && (url.host ?? "").isEmpty && url.pathExtension.lowercased() == "photoslibrary"
    }

    static func readable(_ url: URL) -> Bool {
        guard accepts(url) else { return false }
        let path = url.appendingPathComponent("database/Photos.sqlite", isDirectory: false).path
        var db: OpaquePointer?
        defer { if let db { sqlite3_close(db) } }
        guard sqlite3_open_v2(path, &db, SQLITE_OPEN_READONLY, nil) == SQLITE_OK,
              let db, sqlite3_db_readonly(db, "main") == 1 else { return false }
        sqlite3_busy_timeout(db, 1500)
        return sqlite3_exec(db, "PRAGMA query_only=ON; PRAGMA trusted_schema=OFF; PRAGMA schema_version",
                            nil, nil, nil) == SQLITE_OK
    }

    @MainActor static func resolve(suggestion: URL, chosen: URL?, pick: () -> URL?) async throws -> URL? {
        let first = chosen ?? suggestion
        if await Task.detached(operation: { readable(first) }).value { return first }
        try Task.checkCancellation()
        guard chosen == nil else { throw ImportProblem.unavailable }
        guard let manual = pick() else { return nil }
        guard await Task.detached(operation: { readable(manual) }).value else { throw ImportProblem.unavailable }
        return manual
    }

    @MainActor static func browse(from location: URL, needsAccess: Bool = false) -> URL? {
        let panel = NSOpenPanel()
        panel.title = chooserText("Choose your Photos library", "Виберіть медіатеку Фото")
        panel.message = (needsAccess ? chooserText("Please select the library yourself so macOS can grant access. ", "Виберіть медіатеку вручну, щоб macOS надала доступ. ") : "")
            + chooserText("Look for Photos Library in Pictures. In Photos, open Settings → General → Show in Finder. Drag the highlighted library into this window.", "Знайдіть медіатеку в папці «Зображення». У програмі Фото відкрийте Параметри → Загальні → Показати у Finder. Перетягніть виділену медіатеку в це вікно.")
        panel.prompt = chooserText("Choose library", "Вибрати медіатеку")
        panel.directoryURL = location.deletingLastPathComponent()
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.treatsFilePackagesAsDirectories = false
        panel.allowsMultipleSelection = false
        panel.canCreateDirectories = false
        if let type = packageType { panel.allowedContentTypes = [type] }
        guard panel.runModal() == .OK, let url = panel.url, accepts(url) else { return nil }
        return url
    }
}

private final class LibraryControls: ObservableObject {
    @Published var hovering = false
    @Published var help = false
    let suggestion = LibraryChoice.suggestion()
}

struct LibraryChoiceView: View {
    @ObservedObject var model: Wizard
    @StateObject private var controls = LibraryControls()
    private let green = wizardAccent
    var body: some View {
        let file = model.chosenLibrary ?? controls.suggestion
        let folder = file.deletingLastPathComponent()
        let missing = model.chosenLibrary == nil && !FileManager.default.fileExists(atPath: file.path)
        VStack(alignment: .leading, spacing: 15) {
            HStack(spacing: 16) {
                Image(systemName: "photo.on.rectangle.angled")
                    .font(.system(size: 36)).foregroundStyle(green)
                VStack(alignment: .leading, spacing: 4) {
                    if missing {
                        Text(chooserText("Choose your library", "Виберіть медіатеку")).font(.title2.bold())
                        Text(chooserText("Browse or drag the System Photo Library here.", "Виберіть системну медіатеку або перетягніть її сюди."))
                    } else {
                        Text(model.chosenLibrary == nil ? chooserText("Usual location", "Типове розташування") : chooserText("Selected library", "Вибрана медіатека"))
                            .font(.callout.weight(.medium)).foregroundStyle(green)
                        Text(file.deletingPathExtension().lastPathComponent).font(.title2.bold()).lineLimit(1)
                        Text(folder.lastPathComponent + "  ›  " + file.lastPathComponent)
                            .lineLimit(1).truncationMode(.middle).help(file.path)
                    }
                }
                Spacer(minLength: 8)
                Button(chooserText("Browse…", "Вибрати…")) {
                    if let url = LibraryChoice.browse(from: file) { model.chosenLibrary = url }
                }.controlSize(.large)
            }
            Divider()
            Text(chooserText("Click “Use this library” and allow full Photos access. People are read on this Mac. Nothing is uploaded.", "Натисніть «Використати медіатеку» й дозвольте повний доступ до Фото. Люди зчитуються на цьому Mac. Нічого не надсилається."))
                .fixedSize(horizontal: false, vertical: true)
            DisclosureGroup(chooserText("Is your library somewhere else?", "Медіатека в іншій папці?"), isExpanded: $controls.help) {
                Text(chooserText("In Photos, open Settings → General and click Show in Finder. Drag the highlighted library here or choose Browse. If you use several libraries, choose the System Photo Library.", "У програмі Фото відкрийте Параметри → Загальні → Показати у Finder. Перетягніть медіатеку сюди або натисніть «Вибрати». Якщо медіатек кілька, виберіть системну."))
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.top, 5).frame(maxWidth: .infinity, alignment: .leading)
            }
        }
        .padding(22).frame(maxWidth: .infinity, alignment: .leading)
        .background(green.opacity(controls.hovering ? 0.15 : 0.07), in: RoundedRectangle(cornerRadius: 16))
        .overlay(RoundedRectangle(cornerRadius: 16).stroke(green.opacity(controls.hovering ? 1 : 0.15)))
        .dropDestination(for: URL.self) { urls, _ in
            guard urls.count == 1, let url = urls.first, LibraryChoice.accepts(url) else {
                model.message = chooserText("Drop one Photos library here. In Photos, choose Settings → General → Show in Finder.", "Перетягніть сюди одну медіатеку. У Фото виберіть Параметри → Загальні → Показати у Finder.")
                return false
            }
            model.chosenLibrary = url
            return true
        } isTargeted: { controls.hovering = $0 }
    }
}
