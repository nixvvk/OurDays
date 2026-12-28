#if WIZARD_CHECKS
import Foundation
import AlbumCore
extension WizardChecks {
    @MainActor static func checkReview(_ base: URL) throws {
        typealias Item = ReviewChoices.Item
        let file = base.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: file) }
        let revision = Date(timeIntervalSinceReferenceDate: 750000000.123456)
        let photos = (0..<1200).map { Item(kind: .photo, id: String($0), revision: revision) }
        let clips = (0..<36).map { Item(kind: .video, id: String($0), revision: revision) }
        let all = photos + clips
        func open(_ library: String = "one", _ album: String = "home", _ generation: Int = 1) throws -> ReviewChoices {
            try ReviewChoices(file: file, scope: .init(library: library, album: album, generation: generation))
        }
        var state = try open()
        precondition(Set(all).count == 1236)
        try state.set(photos[0], included: false)
        try state.set(clips[35], included: false)
        var again = try open()
        precondition(all.filter(again.includes).count == 1234)
        precondition(again.includes(clips[0]) && again.includes(photos[35]))
        let edit = Item(kind: .photo, id: "0", revision: revision.addingTimeInterval(1))
        precondition(!again.includes(edit))
        let restored = try open("one","home",2)
        precondition(!restored.includes(photos[0]) && !restored.includes(clips[35]))
        for separate in [try open("two"), try open("one","second")] {
            precondition(all.filter(separate.includes).count == 1236)
        }
        try again.set(photos[0], included: true)
        let eligible = all.filter { $0 != photos[0] }
        let final = try open()
        precondition(eligible.filter(final.includes).count == 1234)
        precondition(!eligible.filter(final.includes).contains(photos[0]))
        let localFile = base.appendingPathComponent(UUID().uuidString)
        let url = "https://album.invalid"
        func connect() throws -> ReviewChoices {
            try ReviewChoices(file: localFile, scope: .init(library: "one", album: "id", generation: 1), address: url)
        }
        for address in ["", url] {
            var local = try ReviewChoices(file: localFile, scope: .init(library: "one", album: address, generation: nil))
            try local.set(photos[0], included: false)
            var connected = try connect()
            precondition(!connected.includes(edit))
            try connected.set(edit, included: true)
            let reopened = try connect()
            precondition(reopened.includes(photos[0]))
        }
        let legacy: [ReviewChoices.Scope: Set<Item>] = [
            .init(library: "one", album: "id", generation: 1): [photos[0]],
            .init(library: "one", album: "id", generation: 2): [photos[1]]
        ]
        try JSONEncoder().encode(legacy).write(to: localFile)
        let migrated = try connect()
        precondition(!migrated.includes(edit) && !migrated.includes(photos[1]))
        let broken = Data("damaged".utf8)
        try broken.write(to: localFile)
        var reset = try connect()
        precondition(reset.reset && reset.includes(edit))
        let backup = try FileManager.default.contentsOfDirectory(at: base, includingPropertiesForKeys: nil)
            .first { $0.lastPathComponent.hasPrefix(localFile.lastPathComponent + ".damaged-") }
        let saved = try Data(contentsOf: backup!)
        precondition(saved == broken)
        try reset.set(edit, included: false)
        let repaired = try connect()
        precondition(!repaired.reset && !repaired.includes(photos[0]))
        let missingFolder = base.appendingPathComponent(UUID().uuidString)
        var unsaved = try ReviewChoices(file: missingFolder.appendingPathComponent("choices"),
                                        scope: .init(library: "one", album: "id", generation: 1))
        do {
            try unsaved.set(edit, included: false)
            preconditionFailure("An unsuccessful write changed the selection")
        } catch { precondition(unsaved.includes(edit)) }
        let display = ReviewDisplay()
        display.large = all.first
        display.move(-1, in: all)
        precondition(display.large == photos.first)
        display.move(1, in: all)
        precondition(display.large == photos[1])
        display.large = all.last
        display.move(1, in: all)
        precondition(display.large == clips.last)
        let w = Wizard()
        let person = Person(id: "mia", name: "Mia")
        let hidden = Person(id: "out", name: "Other")
        var shot = Shot(id: "0", cards: ["mia"])
        shot.revision = revision
        let excluded = Shot(id: "excluded", cards: ["mia", "out"])
        w.policy.rules = ["mia": .include, "out": .exclude]
        w.acceptScan(Catalog(people: [person, hidden], shots: [shot, excluded]))
        w.stage = .preview
        w.reviewChoices = final
        precondition(w.reviewCandidates == [shot])
        w.toggleReview(.photo(shot))
        precondition(w.toSend.isEmpty && !w.hasTransfer && w.reviewCandidates == [shot])
        w.reviewChoices = try open()
        precondition(w.reviewedPhotos.isEmpty)
        w.toggleReview(.photo(excluded))
        w.toggleReview(.photo(excluded))
        precondition(w.toSend.isEmpty)
        w.toggleReview(.photo(shot))
        precondition(w.toSend == [shot] && w.hasTransfer)
        precondition(!w.recoveringImport)
        w.sendStopped = true
        precondition(w.recoveringImport)
        print("1236 items passed reload, changed revision, separate sources, albums, generations and never restoring an ineligible item")
    }
}
#endif
