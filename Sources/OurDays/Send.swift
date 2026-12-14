import AlbumCore
import SwiftUI

extension Wizard {
    func send() {
        guard !busy, !exporting, allowed, mapped, needsNaming == false, let source, let store,
              let album, !plan.ready.isEmpty, history.address == address else { return }
        let approved = plan.ready, people = library.people, settings = policy, network = download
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
            guard saved.library == reviewed.library, saved.address == reviewed.address,
                  saved.policy == settings else { throw TransferError.changed }
            try source.verify(selection: approved, people: people, policy: settings, history: reviewed)
            try Task.checkCancellation()
            var session = Transfer(client: client, store: store, history: saved, read: { shot in
                try source.image(shot, network: network)
            }, update: update)
            return try await session.run(approved, expected: album)
        }
        sender = work
        Task {
            defer { exporting = false; sender = nil }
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
            if model.plan[.known] > 0 {
                row(previewText("Skipped using this Mac’s import history", "Пропущено за історією імпорту на цьому Mac"), model.plan[.known])
            }
            row("Waiting for a parent’s look", progress.waiting)
            row("Not on this Mac", progress.unavailable)
            row("Failed", progress.failed)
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
