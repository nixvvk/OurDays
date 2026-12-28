import AlbumCore
import Foundation

/// A receipt can later become an addition or a review item. Do not count
/// the receipt a second time in the final outcome.
struct ImportOutcome {
    let progress: TransferProgress
    let stopped: Bool
    let active: Bool
    let hasClips: Bool

    var canClose: Bool { active && progress.handedOff && !hasClips }
    var finished: Bool { !active && !stopped }
    var accounted: Int { progress.resolved }
    var reconciled: Bool { finished && accounted == progress.total }
    var attention: Bool {
        progress.failed > 0 || progress.unavailable > 0 || progress.leftOutOfBatch > 0 ||
            progress.gone > 0 || progress.issue != nil || !reconciled
    }

    var title: String {
        if active { return progress.phase }
        if stopped {
            return progress.handedOff ? previewText("Check the album’s progress", "Перевірте стан імпорту в альбомі") :
                previewText("Your import paused", "Імпорт призупинено")
        }
        if attention { return previewText("Some items need attention", "Деякі матеріали потребують уваги") }
        return previewText("Your import is complete", "Імпорт завершено")
    }

    var summary: String {
        if reconciled && !attention {
            if accounted == 1 { return previewText("One item is done", "Опрацьовано один матеріал") }
            return previewText("All \(accounted.formatted()) items are done", "Опрацьовано всі матеріали · \(accounted.formatted())")
        }
        return previewText("Files confirmed by the album · \(progress.received.formatted())",
                           "Альбом підтвердив файлів · \(progress.received.formatted())")
    }
}

/// Estimate only after two steady intervals in the same upload. Discard
/// samples on a retry, phase change or change of total.
struct UploadEstimate {
    private var start: (time: TimeInterval, count: Int, total: Int)?
    private var rate: Double?
    private(set) var minutes: Int?

    mutating func record(_ progress: TransferProgress, at now: TimeInterval) {
        let done = progress.uploadDone
        guard progress.sendingAhead, !progress.handedOff, !progress.checking,
              progress.retrySeconds == 0, progress.total > done, done >= 0 else {
            self = UploadEstimate()
            return
        }
        guard let sample = start, sample.total == progress.total, done >= sample.count else {
            start = (now, done, progress.total)
            minutes = nil
            rate = nil
            return
        }
        let elapsed = now - sample.time
        guard elapsed >= 8 else { return }
        start = (now, done, progress.total)
        let speed = Double(done - sample.count) / elapsed
        defer { rate = speed }
        guard done - sample.count >= 3, let rate, rate > 0, (0.65...1.5).contains(speed / rate) else {
            minutes = nil
            return
        }
        let estimate = Double(progress.total - done) / ((rate + speed) / 2) / 60
        minutes = estimate <= 1440 ? max(1, Int(ceil(estimate))) : nil
    }
}

#if WIZARD_CHECKS
extension WizardChecks {
    @MainActor static func checkImportOutcome() {
        var p = TransferProgress()
        func outcome(active: Bool = false, clips: Bool = false, stopped: Bool = false) -> ImportOutcome {
            ImportOutcome(progress: p, stopped: stopped, active: active, hasClips: clips)
        }
        p.total = 100
        p.received = 100
        precondition(!outcome(active: true).canClose && !outcome(stopped: true).finished)
        p.handedOff = true
        precondition(outcome(active: true).canClose && !outcome(active: true, clips: true).canClose)
        p.handedOff = false
        p.received = 90
        p.added = 75
        p.already = 10
        p.waiting = 9
        p.unavailable = 3
        p.failed = 3
        precondition(outcome().reconciled && outcome().attention)
        p.total = 101
        precondition(!outcome().reconciled)
        p = TransferProgress()
        p.total = 100
        p.added = 100
        precondition(!outcome().attention)
        p.gone = 1
        precondition(outcome().attention && outcome().accounted == 100)
        p.added = 0
        p.gone = 0
        p.sendingAhead = true
        var estimate = UploadEstimate()
        estimate.record(p, at: 0)
        p.received = 8
        estimate.record(p, at: 8)
        precondition(estimate.minutes == nil)
        p.received = 16
        estimate.record(p, at: 16)
        precondition(estimate.minutes == 2)
        p.retrySeconds = 1
        estimate.record(p, at: 17)
        precondition(estimate.minutes == nil)
        print("Import outcomes, handoff and estimate passed")
    }
}
#endif

/// Only this checkpoint's acknowledgements count. Older library receipts,
/// skipped items and the requested selection say nothing about this upload.
/// Read a projection of the existing Codable checkpoint in memory only.
struct RestartReceipts: Decodable {
    struct Batch: Decodable {
        struct Item: Decodable { let id, sourceID: String }
        let items: [Item]
        let received: Set<String>
    }
    struct Queue: Decodable { let sent: [String: Date] }
    let pending: Batch?
    let delivery: Queue?

    static func count(_ history: History) -> Int? {
        guard history.unfinished,
              let data = try? JSONEncoder().encode(history),
              let saved = try? JSONDecoder().decode(Self.self, from: data) else { return nil }
        var ids = Set(saved.delivery?.sent.keys.map { $0 } ?? [])
        if let batch = saved.pending {
            let acknowledged = batch.items.filter { batch.received.contains($0.id) }
            guard Set(acknowledged.map(\.id)) == batch.received else { return nil }
            ids.formUnion(acknowledged.map(\.sourceID))
        }
        return ids.isEmpty ? nil : ids.count
    }

    static func note(_ count: Int?) -> String {
        if let count {
            return previewText("Files confirmed so far · \(count.formatted()). The album will be asked about any others.",
                               "Уже підтверджено файлів · \(count.formatted()). Про решту запитаємо альбом.")
        }
        return previewText("The album will be asked which files it received before sending continues.",
                           "Перед продовженням надсилання запитаємо альбом, які файли він отримав.")
    }
}
