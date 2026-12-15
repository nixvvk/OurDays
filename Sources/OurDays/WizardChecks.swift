#if WIZARD_CHECKS
import Foundation
import AlbumCore

// swift run -Xswiftc -DWIZARD_CHECKS OurDays
// Run the actual wizard without launching the window, PhotoKit or a network client.
@main
struct WizardChecks {
    @MainActor static func main() async throws {
        let base = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let input = base.appendingPathComponent("Google Photos")
        try FileManager.default.createDirectory(at: input, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: base) }
        let store = try HistoryFile(package: input, root: base, takeout: true)
        let history = try store.load()
        let wizard = Wizard()
        wizard.store = store
        wizard.history = history
        wizard.needsNaming = false
        let photo = input.appendingPathComponent("first.jpg")
        let copy = input.appendingPathComponent("second.jpg")
        try Data([42]).write(to: photo)
        try Data([42]).write(to: copy)
        let tags = photo.appendingPathExtension("json")
        try Data(#"{"people":[{"name":"Cloud"}]}"#.utf8).write(to: tags)
        try Data(#"{"archived":true}"#.utf8).write(to: copy.appendingPathExtension("json"))
        func scan() throws -> TakeoutLibrary { try TakeoutLibrary.read(.folder(input), history: history) }
        let both = try scan()
        precondition(both.totals.archived == 1 && both.copies == 1)
        let card = both.catalog.people[0].id
        wizard.source = SourceLibrary(package: input, takeout: both)
        wizard.library = both.catalog
        wizard.policy.rules = [card:.include]
        wizard.policy.takeoutKinds = [card:false]
        wizard.stage = .preview
        precondition(wizard.plan.ready.count == 1 && wizard.showArchiveChoice)
        await wizard.includeArchived(false)
        let saved = try store.load()
        precondition(wizard.stage == .preview && wizard.plan.ready.isEmpty && saved.policy.skipArchived == true)
        try Data().write(to: copy)
        let partial = try scan()
        precondition(partial.totals.archived == 0)
        wizard.source = SourceLibrary(package: input, takeout: partial)
        wizard.library = partial.catalog
        wizard.policy = saved.policy
        precondition(!wizard.allowed)
        precondition(wizard.showArchiveChoice, "Saved exclusion hid its own recovery switch")
        await wizard.includeArchived(true)
        precondition(wizard.allowed && wizard.plan.ready.count == 1 && wizard.stage == .preview)
        try Data([42]).write(to: copy)
        try Data(#"{"trashed":true}"#.utf8).write(to: tags)
        let trashed = try scan()
        precondition(trashed.totals.trashed == 1 && trashed.totals.archived == 0)
        print("Wizard archive recovery, merged copies and Trash precedence passed")
    }
}
#endif
