import AlbumCore
import SwiftUI

/// The line for a code, and the question that follows it on a new computer.
struct CodeStep {
    /// The album at this address takes codes. Its answer is open, so it only decides whether the line is there.
    var offered = false
    var open = false
    var text = ""
    var problem: String?
    /// The library of an older computer that may go on here.
    var library: AlbumLibrary?
}

extension Wizard {
    /// The album has proved who it is, and this computer sends for this person.
    var sendsFor: SendsFor? { history.sendsFor }
    var connectedPerson: SendsFor? { album == nil ? nil : sendsFor }

    /// Without a code nothing else on the page changes. An import that began without a name goes on without one.
    var showsCodeLine: Bool {
        code.offered && connectedPerson == nil && !demo && (!history.unfinished || sendsFor != nil)
    }

    func useCode() async {
        code.problem = nil
        await connectAlbum(code: code.text)
        await goOnAfterRefusal()
    }

    func answerLibrary(goOn: Bool) {
        guard let old = code.library, !history.unfinished else { return }
        var next = history
        if goOn { next.goOn(from: old) } else { next.startNew() }
        do { try store?.save(next) } catch {
            message = previewText("Your settings could not be saved. Check Application Support and try again.", "Не вдалося зберегти налаштування. Перевірте папку Application Support і повторіть спробу.")
            return
        }
        history = next
        code.library = nil
        if goOn { datesChosen = false; proposeDates() }
    }
}

/// A second way on, beside the one button of a page.
struct QuietLink: View {
    let text: String
    let action: () -> Void
    init(_ text: String, action: @escaping () -> Void) { self.text = text; self.action = action }

    var body: some View {
        Button(action: action) { Text(text).underline().foregroundStyle(wizardAccent) }.buttonStyle(.plain)
    }
}

struct CodeLine: View {
    @ObservedObject var model: Wizard

    var body: some View {
        if model.showsCodeLine {
            if model.code.open {
                CodeField(model: model)
            } else {
                QuietLink(previewText("I have a code from the album", "Я маю код від альбому")) { model.code.open = true }
                    .disabled(model.connecting)
            }
        }
    }
}

struct CodeField: View {
    @ObservedObject var model: Wizard
    var cancel = true

    var body: some View {
        HStack {
            TextField(previewText("12 digits", "12 цифр"), text: $model.code.text)
                .textFieldStyle(.roundedBorder).monospacedDigit().frame(width: 190)
                .accessibilityLabel(previewText("Code from the album", "Код від альбому"))
                .onSubmit { if !model.connecting { Task { await model.useCode() } } }
            Button(previewText("Use code", "Застосувати код")) { Task { await model.useCode() } }
                .disabled(model.code.text.trimmingCharacters(in: .whitespaces).isEmpty)
            if cancel {
                QuietLink(previewText("Cancel", "Скасувати")) {
                    model.code.open = false
                    model.code.text = ""
                    model.code.problem = nil
                }
            }
        }.disabled(model.connecting)
        if let problem = model.code.problem {
            Text(problem).foregroundStyle(wizardWarning).fixedSize(horizontal: false, vertical: true)
        }
        Text(Self.nameNote(model.computerName)).font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
    }

    static func nameNote(_ name: String) -> String {
        name.isEmpty
            ? previewText("The album also gets the name of this Mac. Only administrators see it.",
                          "Альбом також отримає назву цього Mac. Її бачать лише адміністратори.")
            : previewText("The album also gets the name of this Mac, “\(name)”. Only administrators see it.",
                          "Альбом також отримає назву цього Mac: «\(name)». Її бачать лише адміністратори.")
    }
}

/// Asked once, right after the code.
struct SameLibrary: View {
    @ObservedObject var model: Wizard

    static func day(_ date: Date?) -> String { date?.formatted(date: .long, time: .omitted) ?? "" }

    var body: some View {
        if let old = model.code.library, model.connectedPerson != nil {
            VStack(alignment: .leading, spacing: 9) {
                Text(previewText("Is this the same photo library?", "Це та сама медіатека?")).font(.headline)
                Text(Self.known(old))
                HStack {
                    Button(previewText("Yes, go on from there", "Так, продовжити звідти")) { model.answerLibrary(goOn: true) }
                        .buttonStyle(.borderedProminent)
                    Button(previewText("No, another library", "Ні, це інша медіатека")) { model.answerLibrary(goOn: false) }
                }
                Text(previewText("After “Yes”, the import begins on \(Self.day(old.goesOnFrom)), so that late photos are not missed. Photos that the album has are not sent twice.",
                                 "Після «Так» імпорт почнеться з \(Self.day(old.goesOnFrom)), щоб не пропустити пізніші фото. Фото, які вже є в альбомі, не надсилатимуться двічі."))
                    .font(.callout).foregroundStyle(.secondary)
            }
            .fixedSize(horizontal: false, vertical: true)
            .padding(14).frame(maxWidth: .infinity, alignment: .leading)
            .overlay(RoundedRectangle(cornerRadius: 12).stroke(wizardAccent.opacity(0.35)))
        }
    }

    static func known(_ old: AlbumLibrary) -> String {
        let day = day(old.latest.flatMap { LocalDay.date($0) })
        switch old.source {
        case "apple-photos": return previewText("Your Apple Photos are in the album up to \(day).", "Ваші Фото Apple є в альбомі до \(day) включно.")
        case "photo-folder": return previewText("A photo folder of yours is in the album up to \(day).", "Ваша папка з фото є в альбомі до \(day) включно.")
        default: return previewText("Your Google Photos are in the album up to \(day).", "Ваші Google Фото є в альбомі до \(day) включно.")
        }
    }
}
