import AlbumCore
import SwiftUI

struct AlbumPage: View {
    @ObservedObject var model: Wizard
    @ObservedObject var entry: ImportEntry

    var body: some View {
        Text(model.album == nil ? previewText("Connect to the album", "Під’єднатися до альбому")
             : previewText("Connected to the album", "Альбом під’єднано")).importTitle(entry.large)
        Text(previewText("Connecting reads family names and upload limits. No photos or videos are sent.",
                         "Під час під’єднання завантажуються імена родини та обмеження. Фото й відео не надсилаються."))
        Text(model.album?.album ?? previewText("Family album", "Сімейний альбом"))
            .bold().padding(.leading, 10).padding(.top, 6)
        VStack(spacing: 0) {
            ImportRow(icon: "house", title: previewText("Album address", "Адреса альбому"),
                      note: previewText("Check the address before connecting.", "Перевірте адресу перед під’єднанням.")) {
                if model.album == nil {
                    TextField("https://album.local", text: $model.address)
                        .accessibilityLabel(previewText("Album address", "Адреса альбому"))
                        .frame(maxWidth: 280)
                } else {
                    Text(model.address).textSelection(.enabled)
                }
            }
            if model.album == nil {
                Divider().padding(.horizontal, 12)
                ImportRow(icon: "key", title: previewText("Code from the album", "Код від альбому"),
                          note: previewText("Leave blank to use a saved connection or connect without a code.",
                                            "Залиште порожнім для збереженого під’єднання або з’єднання без коду.")) {
                    SecureField(previewText("12 digits", "12 цифр"), text: $model.code.text)
                        .accessibilityLabel(previewText("Album code, 12 digits", "Код альбому, 12 цифр"))
                        .frame(width: 190)
                }
            }
        }.importCard().textFieldStyle(.roundedBorder).disabled(entry.submitting)
        .onChange(of: model.address) { entry.problem = nil }
        .onChange(of: model.code.text) { entry.problem = nil }
        if model.album == nil {
            Text(CodeField.nameNote(model.computerName)).foregroundStyle(.secondary)
            if let problem = entry.problem { Text(problem).foregroundStyle(wizardWarning) }
            if entry.submitting { ProgressView().controlSize(.small) }
        } else {
            SameLibrary(model: model)
            if model.showsCodeLine {
                Button(previewText("I have a code from the album", "Я маю код від альбому")) {
                    model.album = nil
                    model.code = CodeStep()
                }
            }
            if model.connectedPerson == nil && model.address.lowercased().hasPrefix("http:") {
                Text(previewText("HTTP sends files and locations unencrypted on your network.",
                                 "HTTP передає файли та місця зйомки без шифрування.")).foregroundStyle(wizardWarning)
            }
        }
    }
}

struct AlbumActions: View {
    @ObservedObject var model: Wizard
    @ObservedObject var entry: ImportEntry

    var body: some View {
        HStack(spacing: 12) {
            Button(previewText("Back", "Назад")) { entry.back(model) }.keyboardShortcut(.cancelAction)
            if model.album == nil {
                Button(previewText("Connect later", "Під’єднатися пізніше")) {
                    model.code = CodeStep()
                    entry.page = .classic
                }
            }
            Spacer(minLength: 0)
            let reason = entry.blocked(model)
            if let reason { Text(reason).foregroundStyle(.secondary) }
            Button(model.album == nil ? previewText("Connect", "Під’єднатися") : previewText("Continue", "Далі")) {
                entry.connect(model)
            }.buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction).disabled(reason != nil)
        }.controlSize(.large).disabled(entry.submitting || model.connecting)
    }
}
