#if WIZARD_CHECKS
import AlbumCore
import Foundation
import Photos

extension WizardChecks {
    @MainActor private static func settled(_ entry: ImportEntry) async {
        for _ in 0..<1000 {
            if entry.page != .reading { return }
            await Task.yield()
        }
        preconditionFailure("The entry page did not return")
    }

    @MainActor static func checkImportEntry(_ root: URL) async throws {
        try checkSavedConnection()
        let wizard = Wizard(), entry = ImportEntry()
        for status in [PHAuthorizationStatus.denied, .restricted, .limited] {
            entry.refreshAccess(status)
            precondition(entry.denied && !entry.fullAccess)
            entry.problem = ImportProblem.access.localizedDescription
            entry.refreshAccess(.authorized)
            precondition(entry.fullAccess && !entry.denied && entry.problem == nil)
        }
        entry.refreshAccess(.notDetermined)
        precondition(!entry.denied && !entry.fullAccess)
        let package = root.appendingPathComponent("Example.photoslibrary")
        // The permission prompt may answer after Stop and after the next read.
        var late: CheckedContinuation<PHAuthorizationStatus, Never>?
        entry.begin(wizard, photos: true) {
            await wizard.connect { await withCheckedContinuation { late = $0 } }
        }
        for _ in 0..<1000 where late == nil { await Task.yield() }
        precondition(late != nil)
        wizard.libraryWait.stop()
        await settled(entry)
        precondition(entry.page == .library && !wizard.busy && !entry.denied)
        var count = 0
        for _ in 0..<100 {
            entry.begin(wizard, photos: true) {
                count += 1
                await wizard.connect(permission: { .denied })
            }
        }
        precondition(entry.page == .reading)
        await settled(entry)
        precondition(count == 1 && entry.denied && wizard.message == nil)
        entry.begin(wizard, photos: true) {
            wizard.source = SourceLibrary(package: package)
            wizard.libraryRead = Date()
            wizard.acceptScan(.example())
        }
        await settled(entry)
        late?.resume(returning: .denied)
        await Task.yield()
        precondition(entry.page == .code && !entry.denied && entry.blocked(wizard) != nil)
        precondition(wizard.policy.startDate == nil && wizard.policy.endDate == nil)
        wizard.address = "https://album.example/"
        precondition(entry.blocked(wizard) == nil)
        wizard.code.text = "1234-56"
        precondition(entry.blocked(wizard) != nil)
        entry.connect(wizard)
        precondition(!entry.submitting)
        wizard.code.text = "1234-5678-9012"
        precondition(entry.blocked(wizard) == nil)
        entry.submitting = true
        entry.back(wizard)
        precondition(entry.page == .code && entry.blocked(wizard) != nil)
        entry.submitting = false
        entry.back(wizard)
        precondition(entry.page == .library && wizard.library.shots.isEmpty && wizard.code.text.isEmpty)
    }

    @MainActor private static func checkSavedConnection() throws {
        let w = Wizard(), entry = ImportEntry()
        let info = try ConnectedExample.album()
        let address = "https://album.example/"
        var saved = History()
        try saved.connect(address, album: info)
        saved.send(for: "mia", in: info)
        w.address = address
        w.album = info
        w.history = saved
        func skip(_ typed: Bool = false, submitted: String = address) -> Bool {
            entry.maySkipConfirmation(w, saved: saved, address: submitted, usedCode: typed)
        }
        precondition(skip() && !skip(true) && !skip(submitted: "https://other.example/"))
        w.code.library = try ConnectedExample.library("2025-11-01")
        precondition(!skip())
        w.code.library = nil
        w.history.send(for: "alex", in: info)
        precondition(!skip())
        w.history = saved
        w.refused = .ended
        precondition(!skip())
        w.refused = nil
        for (id, generation) in [("other", 1), ("one", 2)] {
            let data = try JSONSerialization.data(withJSONObject: ["contract": 2, "album": "Test",
                "members": [], "albumId": id, "generation": generation])
            w.album = try JSONDecoder().decode(AlbumInfo.self, from: data)
            precondition(!skip())
        }
        w.album = info
        saved.send(for: nil, in: info)
        precondition(!skip())
        print("Only a verified saved connection without another decision skips Continue")
    }

}
#endif
