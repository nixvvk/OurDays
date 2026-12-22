import Foundation

extension Transfer {
    struct BatchState: Decodable {
        struct File: Decodable { let id, status: String }
        let files: [File]
    }

    func receivedIDs(_ batchID: String) async throws -> Set<String> {
        let data = try await client.request("uploads/batches/\(batchID)")
        let files = try client.decode(BatchState.self, data).files
        let ids = Set(files.map(\.id))
        guard ids.count == files.count else { throw TransferError.contract }
        return ids
    }

    struct Finish: Encodable {
        struct Photo: Encodable {
            let id: String
            let members: [String]
            let pet: Bool
            let petFound: Bool?
            let recognize: Bool?
        }
        let photos: [Photo]
        let run: String?
        init(_ items: [ImportItem], run: String? = nil) {
            self.run = run
            photos = items.map { .init(id: $0.id, members: $0.members, pet: $0.pet, petFound: $0.petFound, recognize: $0.recognize) }
        }
    }

    private struct Summary: Decodable {
        let added, alreadyInAlbum, waiting, failed: Int
    }

    mutating func complete(_ batch: PendingBatch, _ lookup: [String: Shot]) async throws {
        let accepted = batch.items.filter { batch.received.contains($0.id) }
        var states = try await poll(batch)
        try Task.checkCancellation()
        if accepted.contains(where: { $0.petFound == true }) {
            let current = try await retrying { _ in try await client.info() }
            guard current.petScanReview == true, history.matches(current) else { throw TransferError.petReviewUnavailable }
        }
        let finish = Finish(accepted)
        let body = try JSONEncoder().encode(finish)
        let data = try await retrying { _ in
            try await client.request("import/batches/\(batch.id)/finish", body: body)
        }
        let totals = try client.decode(Summary.self, data)
        let counts = [totals.added, totals.alreadyInAlbum, totals.waiting, totals.failed]
        guard counts.allSatisfy({ (0...accepted.count).contains($0) }), counts.reduce(0, +) == accepted.count
        else { throw TransferError.contract }

        // A tentative match may settle, and a duplicate from an unfinished
        // import may take its place in review, even with no change in count.
        if totals.waiting > 0 {
            states = try await poll(batch, afterFinish: true)
        }

        // A summary is aggregate. When any file failed, verify individual
        // receipts instead of guessing which pictures succeeded.
        let confirmed = totals.failed == 0 ? Set(accepted.map(\.sourceID)) :
            try await retrying { _ in try await client.knownDetails(history.library, source: history.source, accepted).current }
        var unfamiliar = 0
        for item in accepted {
            guard let shot = lookup[item.sourceID], let status = states[item.id] else { throw TransferError.contract }
            let result: History.Result
            switch status {
            case "error": result = .failed
            case "ready", "duplicate", "published", "dismissed", "removed": result = .confirmed
            case "document", "similar": result = totals.waiting == 0 ? .confirmed : .waiting
            default:
                result = .waiting
                unfamiliar += 1
            }
            history.record(shot, as: confirmed.contains(item.sourceID) ? result : .failed)
        }
        progress.added += totals.added
        progress.already += totals.alreadyInAlbum
        progress.waiting += totals.waiting
        progress.failed += totals.failed
        if unfamiliar > 0 {
            progress.issue = "\(unfamiliar) photos have an unfamiliar status and need a parent’s look."
        }
        update(progress)
    }

    private mutating func showChecks(_ count: Int) {
        progress.phase = transferText("Checking photos on the album…", "Перевіряємо фото в альбомі…")
        progress.checking = true
        progress.batchSize = count
        progress.batchDone = 0
        update(progress)
    }

    private mutating func poll(_ batch: PendingBatch, afterFinish: Bool = false) async throws -> [String: String] {
        // The extra receipt read after finish is usually already complete.
        // Avoid flashing a new empty progress bar for the same batch.
        if !afterFinish { showChecks(batch.received.count) }
        var lastAdvance = now()
        while true {
            let data = try await retrying { _ in try await client.request("uploads/batches/\(batch.id)") }
            try Task.checkCancellation()
            let files = try client.decode(BatchState.self, data).files
            var statuses = [String: String]()
            for file in files {
                guard batch.received.contains(file.id), statuses[file.id] == nil else { throw TransferError.contract }
                statuses[file.id] = file.status
            }
            // Only a new high-water mark counts. Repeated replies, a worker
            // restart or a file switching between queued and processing do not.
            let checked = statuses.values.filter { $0 != "queued" && $0 != "processing" }.count
            if !progress.checking {
                if checked == batch.received.count { return statuses }
                showChecks(batch.received.count)
            }
            if checked > progress.batchDone {
                progress.batchDone = checked
                lastAdvance = now()
                update(progress)
            }
            if checked == batch.received.count {
                progress.checking = false
                progress.batchSize = 0
                progress.batchDone = 0
                progress.phase = transferText("Placing photos in events…", "Розподіляємо фото за подіями…")
                update(progress)
                return statuses
            }
            if now() >= lastAdvance.advanced(by: .seconds(600)) {
                throw TransferError.server(transferText(
                    "No additional photos were checked for 10 minutes. Resume to check the saved batch again.",
                    "За 10 хвилин альбом не перевірив жодного нового фото. Продовжте імпорт, щоб знову перевірити збережену партію."))
            }
            try await pause(.seconds(1))
        }
    }
}
