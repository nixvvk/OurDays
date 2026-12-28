import AlbumCore
import SwiftUI

// A connected computer that cannot reach its album the safe way sends nothing. This page says why, and what the person can do.
extension Wizard {
    var recoveringImport: Bool { sendStopped || history.unfinished || history.processingOnAlbum }

    /// Why opening the album stopped, if that has a page of its own. Without a code everything is as always.
    func refusal(_ error: Error) -> ConnectProblem? {
        if let problem = error as? ConnectProblem { return problem }
        if case TransferError.connection = error, sendsFor != nil { return .silent }
        return nil
    }

    func tryAgain() async {
        await connectAlbum()
        await goOnAfterRefusal()
    }

    /// "Look for new photos" goes on where it stopped. In every other case the page below is the right one.
    func goOnAfterRefusal() async {
        guard refused == nil, album != nil, returning, stage != .result else { return }
        await goOnLooking {}
    }

    /// Without HTTPS the photos would go through the home network for everybody to read. That is worth one question.
    var namelessNeedsQuestion: Bool { !address.lowercased().hasPrefix("https://") }

    func sendWithoutName(confirmed: () -> Bool) async {
        guard refused != nil, !connecting, !namelessNeedsQuestion || confirmed() else { return }
        connecting = true
        do {
            let open = try AlbumClient(address)
            try open.sendWithoutName(try await open.info(), keys: keys)
            connecting = false
        } catch {
            connecting = false
            message = error.localizedDescription
            return
        }
        await tryAgain()
    }

    static func confirmNameless(_ problem: ConnectProblem?) -> Bool {
        let question = NSAlert()
        question.messageText = previewText("Send without a name?", "Надсилати без імені?")
        let other = problem == .otherAlbum ? previewText("Another album answers at this address. Go on only if you know why, for example after a new installation. ",
                                                         "За цією адресою відповідає інший альбом. Продовжуйте, лише якщо знаєте чому, наприклад після нового встановлення. ") : ""
        question.informativeText = other + previewText(
            "Your photos and videos then go through the home network without encryption, and the album does not know that they are yours. You need a new code to connect this computer again.",
            "Тоді ваші фото й відео передаватимуться домашньою мережею без шифрування, а альбом не знатиме, що вони ваші. Щоб знову під’єднати цей комп’ютер, потрібен буде новий код.")
        question.addButton(withTitle: previewText("Go back", "Назад")).keyEquivalent = "\r"
        question.addButton(withTitle: previewText("Send without a name", "Надсилати без імені"))
        return question.runModal() == .alertSecondButtonReturn
    }
}

struct NotSentPage: View {
    @ObservedObject var model: Wizard
    let problem: ConnectProblem

    /// Only a new code helps, so its field is there at once.
    static func needsCode(_ problem: ConnectProblem) -> Bool { problem == .ended || problem == .otherAlbum }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            PageTitle(model.recoveringImport ? previewText("The import stopped", "Імпорт зупинено") : previewText("Nothing was sent", "Нічого не надіслано"),
                      problem.localizedDescription)
            if model.recoveringImport {
                if let progress = model.sending {
                    Text(previewText("Files confirmed by the album · \(progress.received.formatted())",
                                     "Альбом підтвердив файлів · \(progress.received.formatted())")).bold()
                }
                Text(previewText("Reconnect to the same album to continue this import.",
                                 "Під’єднайтеся до того самого альбому, щоб продовжити імпорт."))
            }
            if Self.needsCode(problem) || model.code.open {
                CodeField(model: model, cancel: !Self.needsCode(problem))
            }
            HStack(spacing: 18) {
                if problem != .ended {
                    Button(previewText("Try again", "Спробувати ще раз")) { Task { await model.tryAgain() } }.controlSize(.large).buttonStyle(.borderedProminent)
                }
                if !Self.needsCode(problem) && !model.code.open {
                    QuietLink(previewText("I have a new code", "Я маю новий код")) { model.code.open = true }
                }
                QuietLink(previewText("Send without a name…", "Надсилати без імені…")) {
                    Task { await model.sendWithoutName(confirmed: { Wizard.confirmNameless(problem) }) }
                }
                if model.connecting { ProgressView().controlSize(.small) }
            }
            if problem == .silent, model.stage != .result {
                HStack(spacing: 6) {
                    Text(previewText("Does the album have a new address?", "Альбом має нову адресу?")).foregroundStyle(wizardMuted)
                    QuietLink(previewText("Change it in Rules", "Змінити її в «Правилах»")) {
                        model.stage = .rules
                        model.refused = nil
                    }
                }
            }
        }.padding(18).importCard().frame(maxWidth: 704).disabled(model.connecting)
    }
}
