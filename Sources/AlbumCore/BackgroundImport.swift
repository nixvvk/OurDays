import Foundation

// Only inside the private, per-library checkpoint. Each server batch is still
// limited in size, but the sender may move on before any checks complete.
struct Delivery: Codable, Equatable, Sendable {
    let run: String
    var batches = [String]()
    var videoSources: [String:String]?
    var sent = [String: Date]()
    var sealed = false
    var earlierReceived: Int?
    var added = 0, already = 0, waiting = 0, unavailable = 0, failed = 0
    var refused: Int?
    init() { run = UUID().uuidString.lowercased().replacingOccurrences(of: "-", with: "") }
}

public struct ProcessingStage: Decodable, Equatable, Sendable {
    public let module: String
    public let done, total: Int
    public let active, failed: Bool
}

private struct ProcessingReport: Decodable {
    let state: String
    let stages: [ProcessingStage]
    let secondsRemaining: Int?

    func validate() throws {
        let known = ["documents", "nudity", "faces", "series", "covers", "video"]
        guard ["processing", "complete", "attention"].contains(state),
              Set(stages.map(\.module)).count == stages.count,
              stages.allSatisfy({ known.contains($0.module) && $0.total > 0 && (0...$0.total).contains($0.done) }),
              state != "complete" || stages.allSatisfy({ !$0.active && !$0.failed && $0.done == $0.total }),
              secondsRemaining.map({ $0 > 0 && $0 < 1_000_000_000 }) ?? true
        else { throw TransferError.contract }
    }
}

extension Transfer {
    private struct Receipt: Decodable { let accepted: Int }
    private struct Report: Decodable {
        let state: String
        let total, checked, added, alreadyInAlbum, waiting, failed, blocked: Int
        let secondsRemaining: Int?
        let processing: ProcessingReport?

        func validate(_ count: Int) throws {
            let counts = [added, alreadyInAlbum, waiting, failed]
            guard total == count, (0...count).contains(checked), (0...count).contains(blocked),
                  counts.allSatisfy({ (0...count).contains($0) }), counts.reduce(0,+) <= checked,
                  ["processing", "complete", "attention"].contains(state),
                  (state == "attention") == (blocked > 0),
                  state != "complete" || counts.reduce(0,+) == count else { throw TransferError.contract }
        }
    }

    mutating func handOff(_ batch: PendingBatch) async throws {
        if history.delivery == nil {
            history.delivery = Delivery()
            try store.save(history)
        }
        guard let delivery = history.delivery, !delivery.sealed else { throw TransferError.changed }
        let items = batch.items.filter { batch.received.contains($0.id) }
        let body = try JSONEncoder().encode(Finish(items, run: delivery.run))
        let data = try await retrying { _ in
            try await client.request("import/batches/\(batch.id)/queue", body: body, expected: 202)
        }
        guard try client.decode(Receipt.self, data).accepted == items.count else { throw TransferError.contract }
        remember(batch)
    }

    // A crash between acknowledgement and checkpoint must not queue a second
    // batch, even if the current selection has since changed.
    mutating func recoverHandoff(_ batch: PendingBatch) async throws -> Bool {
        guard let delivery = history.delivery, !batch.received.isEmpty,
              batch.received.count + batch.skipped.count == batch.items.count else { return false }
        struct Lookup: Encodable { let run, batch: String }
        struct Reply: Decodable { let accepted: Int }
        let body = try JSONEncoder().encode(Lookup(run: delivery.run, batch: batch.id))
        let data = try await retrying { _ in try await client.request("import/runs/status", body: body) }
        let accepted = try client.decode(Reply.self, data).accepted
        if accepted == 0 { return false }
        guard accepted == batch.received.count else { throw TransferError.contract }
        remember(batch)
        history.pending = nil
        try store.save(history)
        return true
    }

    private mutating func remember(_ batch: PendingBatch) {
        history.delivery?.batches.append(batch.id)
        for item in batch.items where batch.received.contains(item.id) {
            history.delivery?.sent[item.sourceID] = item.revision
        }
    }

    // No photo access is needed from this point. Only signal safe departure
    // after receiving a durable count for the entire transfer.
    public mutating func follow(includeProcessing: Bool = false) async throws -> TransferProgress {
        guard let delivery = history.delivery, !delivery.sent.isEmpty, history.pending == nil,
              client.address.url.absoluteString == history.address else { throw TransferError.changed }
        let count = delivery.sent.count
        if delivery.sealed || delivery.videoSources != nil {
            progress.finishedBeforeQueue = delivery.earlierReceived ?? 0
            progress.added = delivery.added
            progress.waiting = delivery.waiting
            progress.already = delivery.already
            progress.unavailable = delivery.unavailable
            progress.failed = delivery.failed
            progress.refused = delivery.refused ?? 0
        }
        let initial = progress
        progress.received = count + initial.finishedBeforeQueue
        progress.total = max(initial.total, count + initial.resolved)
        var seal = !delivery.sealed
        struct Query: Encodable { let run: String; let seal: Int?; let includeProcessing: Bool? }
        while true {
            let body = try JSONEncoder().encode(Query(run: delivery.run, seal: seal ? count : nil,
                                                           includeProcessing: includeProcessing ? true : nil))
            let data = try await retrying { _ in try await client.request("import/runs/status", body: body) }
            let report = try client.decode(Report.self, data)
            try report.validate(count)
            try report.processing?.validate()
            if includeProcessing && report.state == "complete" && report.processing == nil {
                throw TransferError.contract
            }
            if seal {
                history.delivery?.sealed = true
                history.delivery?.earlierReceived = initial.finishedBeforeQueue
                history.delivery?.added = initial.added
                history.delivery?.waiting = initial.waiting
                history.delivery?.unavailable = initial.unavailable
                history.delivery?.already = initial.already
                history.delivery?.failed = initial.failed
                history.delivery?.refused = initial.refused
                history.takeoutSelection = nil
                try store.save(history)
                try? store.markRecent()
                seal = false
            }
            if history.importRun?.member != nil && history.importRun?.reported != true {
                // The album knows the whole import now and moves the day itself, also when the app is closed from here on.
                try store.note(&history, run: delivery.run, result: initial)
                try store.save(history)
                try? await client.deliverReports(store)
            }
            progress.handedOff = true
            progress.phase = transferText("The album is processing your files", "Альбом опрацьовує ваші файли")
            progress.checking = true
            progress.batchSize = count
            progress.batchDone = report.checked
            progress.trackingProcessing = report.processing != nil
            progress.processingStages = report.processing?.stages ?? []
            progress.secondsRemaining = report.processing?.secondsRemaining ?? report.secondsRemaining
            if progress.trackingProcessing {
                progress.phase = transferText("Organizing your files", "Упорядковуємо ваші файли")
            }
            progress.added = initial.added + report.added
            progress.already = initial.already + report.alreadyInAlbum
            progress.waiting = initial.waiting + report.waiting
            progress.failed = initial.failed + report.failed
            update(progress)
            if report.state == "attention" || report.processing?.state == "attention" {
                throw TransferError.server(transferText(
                    "The album needs attention. Check Imports in the admin activity log before sending again.",
                    "Потрібна увага адміністратора. Перевірте імпорти в журналі дій перед повторним надсиланням."))
            }
            if report.state == "complete" && (!includeProcessing || report.processing?.state == "complete") { break }
            try await pause(.seconds(5))
        }
        try await collectReceipts(delivery)
        let latest = try store.load()
        guard latest.sameTransfer(as: history), latest.library == history.library,
              latest.address == history.address, latest.policy == history.policy else { throw TransferError.changed }
        history.delivery = nil
        try store.save(history)
        progress.checking = false
        progress.batchSize = 0
        progress.batchDone = 0
        progress.secondsRemaining = nil
        update(progress)
        return progress
    }

    // Reconcile individual outcomes only after the server reports completion.
    // These are optional local history reads, never another finish request.
    private mutating func collectReceipts(_ delivery: Delivery) async throws {
        let sources = Dictionary(grouping: delivery.sent.keys, by: { String($0.prefix(while: { $0 != "/" })) })
        var seen = Set<String>()
        for batch in delivery.batches {
            let data = try await retrying { _ in try await client.request("uploads/batches/\(batch)") }
            for file in try client.decode(BatchState.self, data).files {
                if let videos = delivery.videoSources {
                    guard let id = videos[file.id], let revision = delivery.sent[id], seen.insert(id).inserted
                    else { throw TransferError.contract }
                    let result: History.Result
                    switch file.status {
                    case "error": result = .failed
                    case "published", "duplicate", "dismissed", "deleted", "removed": result = .confirmed
                    default: result = .waiting
                    }
                    if history.videoResults == nil { history.videoResults = [:] }
                    history.videoResults?[id] = .init(revision: revision, result: result)
                    continue
                }
                guard let ids = sources[file.id], ids.count == 1, let id = ids.first,
                      let revision = delivery.sent[id], seen.insert(id).inserted else { throw TransferError.contract }
                var shot = Shot(id: id, cards: [])
                shot.revision = revision
                switch file.status {
                case "error": history.record(shot, as: .failed)
                case "published", "duplicate", "dismissed", "deleted", "removed": history.record(shot, as: .confirmed)
                default: history.record(shot, as: .waiting)
                }
            }
        }
        guard seen.count == delivery.sent.count else { throw TransferError.contract }
    }
}
