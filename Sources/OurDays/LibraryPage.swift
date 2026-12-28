import AlbumCore
import SwiftUI

struct LibraryPage: View {
    @ObservedObject var model: Wizard
    @ObservedObject var entry: ImportEntry
    @ObservedObject var wait: LibraryWait

    var body: some View {
        if entry.page == .reading {
            Text(previewText("Reading your library", "Читаємо медіатеку")).importTitle(entry.large)
            HStack {
                ProgressView().controlSize(.small)
                Text(model.readingExport.isEmpty
                     ? previewText("Checking access and reading names on this Mac…", "Перевіряємо доступ і читаємо імена на цьому Mac…")
                     : model.readingExport)
            }.padding(16).importCard()
            if wait.slow {
                Text(previewText("A large library can take a few minutes. Check for a macOS permission request.",
                                 "Велика медіатека може відкриватися кілька хвилин. Перевірте, чи macOS очікує на дозвіл."))
                help
            }
        } else {
            Text(entry.denied ? previewText("Allow access to Apple Photos", "Дозвольте доступ до Фото Apple")
                 : previewText("Choose your library", "Виберіть медіатеку")).importTitle(entry.large)
            if entry.denied {
                help
            } else {
                Text(previewText("Start with all years. You can narrow the dates before sending.",
                                 "Спочатку вибрано всі роки. Перед надсиланням можна обмежити дати."))
                if let problem = entry.problem {
                    Text(problem).foregroundStyle(wizardWarning)
                }
            }
            Text(previewText("Recommended", "Рекомендовано")).bold().padding(.leading, 10).padding(.top, 6)
            let file = model.chosenLibrary ?? entry.suggestion
            ImportRow(icon: entry.denied ? "lock" : "photo.on.rectangle",
                      title: "Apple Photos" + (file.map { "  ·  " + $0.deletingPathExtension().lastPathComponent } ?? ""),
                      note: entry.denied ? previewText("Full Access is unavailable. Check Photos access in Settings.", "Повного доступу немає. Перевірте доступ до Фото в параметрах.")
                        : entry.fullAccess ? previewText("Reads names, photos and videos on this Mac.", "Читає імена, фото й відео на цьому Mac.")
                        : previewText("Needs permission to read names, photos and videos.", "Потрібен дозвіл на читання імен, фото та відео.")) {
                Button(previewText("Change…", "Змінити…")) {
                    if let picked = LibraryChoice.browse(from: file ?? LibraryChoice.usual) { model.chosenLibrary = picked }
                }
            }.importCard()
            .dropDestination(for: URL.self) { urls, _ in
                guard urls.count == 1, let file = urls.first, LibraryChoice.accepts(file) else { return false }
                model.chosenLibrary = file
                return true
            }
            VStack(spacing: 0) {
                ImportRow(icon: "folder", title: previewText("Photo folder", "Папка з фото"),
                          note: previewText("Include files in subfolders.", "Включно з файлами у вкладених папках.")) {
                    Button(previewText("Choose…", "Вибрати…")) { entry.read(.folder, model) }
                        .accessibilityLabel(previewText("Choose photo folder", "Вибрати папку з фото"))
                }
                Divider().padding(.horizontal, 12)
                ImportRow(icon: "archivebox", title: "Google Photos Takeout",
                          note: previewText("Choose ZIP parts or an extracted folder.", "Виберіть ZIP-файли або розпаковану папку.")) {
                    Button(entry.takeout ? previewText("Hide", "Сховати") : previewText("Choose…", "Вибрати…")) { entry.takeout.toggle() }
                        .accessibilityLabel(previewText("Takeout options", "Параметри Takeout"))
                }
                if entry.takeout {
                    VStack(alignment: .leading, spacing: 12) {
                        Text(previewText("A new export starts with fresh choices. Check Keep out again before sending.",
                                         "У новому експорті вибір починається заново. Перевірте виключення перед надсиланням."))
                        Picker(previewText("Time zone without camera time", "Часовий пояс без часу камери"), selection: $model.takeoutZone) {
                            ForEach(TimeZone.knownTimeZoneIdentifiers, id: \.self) { Text($0) }
                        }
                        HStack {
                            Button(previewText("ZIP parts…", "ZIP-файли…")) { entry.read(.archive, model) }
                            Button(previewText("Extracted folder…", "Розпакована папка…")) { entry.read(.takeout, model) }
                        }
                    }.padding(16)
                }
            }.importCard()
            if let recent = entry.recent {
                Button(previewText("Check last import", "Перевірити останній імпорт")) {
                    entry.page = .classic
                    model.checkLastImport(recent)
                }
            }
        }
    }

    private var help: some View {
        Text(previewText("In System Settings → Privacy & Security → Photos, give Our Days Full Access. If the library still won’t open, restart your Mac and try again.",
                         "У Системних параметрах → Приватність і безпека → Фото надайте Our Days повний доступ. Якщо медіатека не відкривається, перезапустіть Mac і спробуйте ще раз."))
    }
}

struct LibraryActions: View {
    @ObservedObject var model: Wizard
    @ObservedObject var entry: ImportEntry
    @ObservedObject var wait: LibraryWait

    var body: some View {
        HStack(spacing: 14) {
            Spacer(minLength: 0)
            if entry.page == .reading {
                Button(previewText("Stop", "Зупинити")) {
                    wait.stop()
                    model.exportTask?.cancel()
                }.keyboardShortcut(.cancelAction)
            } else if entry.denied {
                Button(previewText("Try again", "Спробувати ще раз")) { entry.read(.photos, model) }
                Button(previewText("Open System Settings", "Системні параметри")) {
                    NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Photos")!)
                }.buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction)
            } else {
                if !entry.fullAccess {
                    Text(previewText("Choose Full Access when macOS asks.", "Коли macOS запитає, виберіть повний доступ."))
                        .foregroundStyle(.secondary)
                }
                Button(entry.fullAccess ? previewText("Open library", "Відкрити медіатеку")
                       : previewText("Allow access…", "Дозволити доступ…")) { entry.read(.photos, model) }
                    .buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction)
            }
        }.controlSize(.large)
    }
}
