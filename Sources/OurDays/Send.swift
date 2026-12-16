import AlbumCore
import SwiftUI

extension Wizard {
    func confirmSetAside() {
        guard !exporting, !comparing, !connecting, !busy, history.unfinished, let store else { return }
        let expected = history
        let question = NSAlert()
        question.messageText = previewText("Set aside this unfinished import?", "Відкласти незавершений імпорт?")
        question.informativeText = previewText(
            "This Mac will forget the unfinished batch and keep earlier import history. Files already received stay on the album server. Nothing will be sent or deleted. You can review your selection and start again.",
            "Цей Mac забуде незавершену партію та збереже історію імпорту. Уже отримані файли залишаться на сервері альбому. Нічого не надсилатиметься й не видалятиметься. Ви зможете переглянути вибір і почати знову.")
        question.addButton(withTitle: previewText("Go back", "Назад")).keyEquivalent = "\r"
        question.addButton(withTitle: previewText("Set aside", "Відкласти"))
        guard question.runModal() == .alertSecondButtonReturn else { return }
        do {
            history = try store.setAside(expected)
            clearComparison()
            if stage == .result {
                sending = nil
                sendStopped = false
                needsNaming = nil
                library = history.applying(to: library)
                stage = .people
            }
        } catch { message = error.localizedDescription }
    }

    func confirmSend() {
        let count = uncheckedFiles
        guard count > 0 else { beginApprovedSend(unchecked: false); return }
        let question = NSAlert()
        question.messageText = previewText("Send without finishing the exact check?",
                                           "Надіслати без повної перевірки збігів?")
        question.informativeText = previewText(
            "Files without an exact check: \(count). These could upload again. Go back to check for changes, or continue. Matches and disputes from this check stay out.",
            "Файлів без точної перевірки: \(count). Можливе повторне надсилання. Поверніться й перевірте зміни або продовжте. Збіги й спірні файли з цієї перевірки не надсилатимуться.")
        question.addButton(withTitle: previewText("Go back", "Назад")).keyEquivalent = "\r"
        question.addButton(withTitle: previewText("Send without checking", "Надіслати без перевірки"))
        if question.runModal() == .alertSecondButtonReturn { beginApprovedSend(unchecked: true) }
    }

    func send(allowUnchecked: Bool = false) {
        guard !busy, !exporting, allowed, mapped, needsNaming == false, let source, let store,
              let album, !plan.ready.isEmpty, history.address == address else { return }
        guard !comparing, allowUnchecked || uncheckedFiles == 0 else { return }
        let approved = plan.ready, transferSelection = toSend
        guard !transferSelection.isEmpty else { return }
        guard policy == history.policy else { message = TransferError.changed.localizedDescription; return }
        let people = library.people, settings = policy, network = download
        if source.takeout != nil {
            do { history = try store.beginTakeout(transferSelection, expected: history, album: album) }
            catch { message = error.localizedDescription; return }
        }
        let reviewed = history
        let run = UUID()
        sendID = run
        sending = TransferProgress()
        stage = .result
        exporting = true
        sendStopped = false
        let update: Transfer.Update = { [weak self] value in
            Task { @MainActor in
                guard let self, self.sendID == run, self.exporting else { return }
                self.sending = value
            }
        }
        let work = Task.detached(priority: .utility) {
            let client = try AlbumClient(reviewed.address)
            let saved = try store.load()
            guard saved.library == reviewed.library, saved.address == reviewed.address, saved.matches(album),
                  saved.sender(for: album) == reviewed.sender(for: album),
                  saved.takeoutZone == reviewed.takeoutZone,
                  saved.policy == settings, saved.pending == reviewed.pending,
                  saved.takeoutSelection == reviewed.takeoutSelection else { throw TransferError.changed }
            try source.verify(selection: approved, people: people, policy: settings, history: reviewed)
            try Task.checkCancellation()
            var session = Transfer(client: client, store: store, history: saved, read: { shot in
                try source.image(shot, network: network, includingArchived: settings.includesArchived)
            }, update: update)
            return try await session.run(transferSelection, expected: album)
        }
        sender = work
        Task {
            defer {
                exporting = false
                sender = nil
                if let latest = try? store.load(), latest.library == reviewed.library,
                   latest.address == reviewed.address, latest.matches(album) { history = latest }
            }
            do { sending = try await work.value }
            catch {
                sendStopped = true
                if !(error is CancellationError) { message = error.localizedDescription }
            }
        }
    }
}

struct AlbumResult: View {
    @ObservedObject var model: Wizard
    let progress: TransferProgress

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text(model.exporting ? progress.phase : model.sendStopped ? "Import stopped" : "Import complete")
                .font(.system(size: 30, weight: .medium, design: .serif))
            Text(model.album?.album ?? "")
            if model.exporting {
                ProgressView(value: Double(min(model.plan.ready.count, progress.received + progress.unavailable)),
                             total: Double(max(1, model.plan.ready.count)))
                Text("\(progress.received.formatted()) files received by the album")
            }
            row("Added", progress.added)
            row(previewText("Already handled by the album", "Уже опрацьовано альбомом"), progress.already)
            row("Waiting for a parent’s look", progress.waiting)
            row("Not on this Mac", progress.unavailable)
            row("Failed", progress.failed)
            if progress.leftOutOfBatch > 0 {
                row(previewText("Left out of the old batch", "Пропущено в попередній партії"), progress.leftOutOfBatch)
                if progress.alreadyReceivedOutsideSelection > 0 {
                    row(previewText("Already received by the server", "Уже отримано сервером"), progress.alreadyReceivedOutsideSelection)
                    Text(previewText(
                        "The server already received files outside your current selection. The app left that batch unfinished. Ask the album administrator to check those files.",
                        "Сервер уже отримав файли поза поточним вибором. Програма не завершила ту партію. Попросіть адміністратора альбому перевірити ці файли."))
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            if let issue = progress.issue { Text(issue).fixedSize(horizontal: false, vertical: true) }
            if model.sendStopped { Text("Completed batches stay in the album. Resume rechecks your choices.") }
            if !model.exporting, let destination = try? AlbumAddress(model.history.address) {
                Button("Open album") { NSWorkspace.shared.open(destination.url) }
            }
        }
    }

    private func row(_ label: String, _ count: Int) -> some View {
        HStack { Text(label); Spacer(); Text(count, format: .number).bold().monospacedDigit() }
    }
}

func previewText(_ english: String, _ ukrainian: String) -> String {
    Locale.preferredLanguages.first?.hasPrefix("uk") == true ? ukrainian : english
}
