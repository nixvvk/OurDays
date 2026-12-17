import Foundation

extension Transfer {
    private struct BatchState: Decodable {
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

    private struct Finish: Encodable {
        struct Photo: Encodable {
            let id: String
            let members: [String]
            let pet: Bool
            let petFound: Bool?
        }
        let photos: [Photo]
    }

    private struct Summary: Decodable {
        let added, alreadyInAlbum, waiting, failed: Int
    }

    mutating func complete(_ batch: PendingBatch, _ lookup: [String: Shot]) async throws {
        progress.phase = "Waiting for the album to check photos…"
        update(progress)
        let accepted = batch.items.filter { batch.received.contains($0.id) }
        var states = try await poll(batch)
        try Task.checkCancellation()
        progress.phase = "Placing photos in events…"
        update(progress)
        if accepted.contains(where: { $0.petFound == true }) {
            let current = try await client.info()
            guard current.petScanReview == true, history.matches(current) else { throw TransferError.petReviewUnavailable }
        }
        let finish = Finish(photos: accepted.map {
            .init(id: $0.id, members: $0.members, pet: $0.pet, petFound: $0.petFound)
        })
        let data = try await client.request("import/batches/\(batch.id)/finish", body: JSONEncoder().encode(finish))
        let totals = try client.decode(Summary.self, data)
        let counts = [totals.added, totals.alreadyInAlbum, totals.waiting, totals.failed]
        guard counts.allSatisfy({ (0...accepted.count).contains($0) }), counts.reduce(0, +) == accepted.count
        else { throw TransferError.contract }

        // A tentative match may settle, and a duplicate from an unfinished
        // import may take its place in review, even with no change in count.
        if totals.waiting > 0 {
            states = try await poll(batch)
        }

        // A summary is aggregate. When any file failed, verify individual
        // receipts instead of guessing which pictures succeeded.
        let confirmed = totals.failed == 0 ? Set(accepted.map(\.sourceID)) :
            try await client.known(history.library, source: history.source, accepted)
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

    private func poll(_ batch: PendingBatch) async throws -> [String: String] {
        let deadline = ContinuousClock.now.advanced(by: .seconds(600))
        while ContinuousClock.now < deadline {
            try Task.checkCancellation()
            let data = try await client.request("uploads/batches/\(batch.id)")
            let files = try client.decode(BatchState.self, data).files
            var statuses = [String: String]()
            for file in files {
                guard batch.received.contains(file.id), statuses[file.id] == nil else { throw TransferError.contract }
                statuses[file.id] = file.status
            }
            if statuses.count == batch.received.count &&
                !statuses.values.contains(where: { $0 == "queued" || $0 == "processing" }) {
                return statuses
            }
            try await Task.sleep(nanoseconds: 1_000_000_000)
        }
        throw TransferError.server("The album is still processing this batch. Resume to check again.")
    }
}
