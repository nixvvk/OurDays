#if DEBUG
import AlbumCore
import SwiftUI
import UniformTypeIdentifiers

/// With --render-sample: the People step as a picture in build/.
@MainActor
private func render(_ wizard: Wizard, _ name: String) {
    guard CommandLine.arguments.contains("--render-sample") else { return }
    let view = NSHostingView(rootView: WizardView(model: wizard).frame(width: 1000, height: 714))
    view.appearance = NSAppearance(named: .aqua)
    view.frame = NSRect(x: 0, y: 0, width: 1000, height: 714)
    view.layoutSubtreeIfNeeded()
    // Two pixels for each point, also on a Mac without a sharp display.
    guard let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: 2000, pixelsHigh: 1428, bitsPerSample: 8, samplesPerPixel: 4,
                                     hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)
    else { exit(3) }
    rep.size = view.bounds.size
    view.cacheDisplay(in: view.bounds, to: rep)
    let output = URL(fileURLWithPath: "build/\(name).png")
    try! FileManager.default.createDirectory(at: output.deletingLastPathComponent(), withIntermediateDirectories: true)
    try! rep.representation(using: .png, properties: [:])!.write(to: output)
}

/// Run with swift run OurDays --verify-demo. No Photos authorization requests.
@MainActor
func verifyDemo(_ wizard: Wizard) async {
    guard wizard.source == nil && wizard.stage == .start else { exit(2) }
    let testRoot = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    let package = testRoot.appendingPathComponent("Тестова медіатека.photoslibrary")
    precondition(LibraryChoice.packageType?.identifier == "com.apple.photos.library" ||
                 LibraryChoice.packageType == nil, "The picker must never filter on a dynamic type")
    let database = package.appendingPathComponent("database")
    let reviewInfo = Data(#"{"contract":2,"members":[],"album":"Example","albumId":"sample","update":1,"updateModes":["names"],"catalogRevision":8,"pageSize":2000,"generation":1}"#.utf8)
    let reviewAlbum = try! JSONDecoder().decode(AlbumInfo.self,from:reviewInfo)
    let login = NSHostingView(rootView:NameReviewSheet(source:SourceLibrary(package:package),history:History(),
                                                       album:reviewAlbum,people:[],shots:[],repeatCheck:.constant(TakeoutRepeat())))
    precondition(login.fittingSize == NSSize(width:610,height:540))
    precondition(NameReviewSheet.checkTitle(offset:0,limit:10,total:0) == nil)
    precondition(NameReviewSheet.checkTitle(offset:10,limit:10,total:11) == previewText("Check 11–11 of 11","Перевірити 11–11 з 11"))

    try! FileManager.default.createDirectory(at: database, withIntermediateDirectories: true)
    if let type = LibraryChoice.packageType {
        let actual = try! package.resourceValues(forKeys: [.contentTypeKey]).contentType
        precondition(actual?.conforms(to: type) == true, "Finder must allow the sample library")
    }
    precondition(!LibraryChoice.readable(package))
    precondition(!LibraryChoice.accepts(database))
    precondition(!LibraryChoice.accepts(URL(string: "https://album.invalid/Sample.photoslibrary")!))
    try! Data().write(to: database.appendingPathComponent("Photos.sqlite"))
    precondition(LibraryChoice.accepts(package) && LibraryChoice.readable(package))
    let file = database.appendingPathComponent("Photos.sqlite")
    try! Data("Not a database".utf8).write(to: file)
    precondition(FileManager.default.isReadableFile(atPath: file.path))
    precondition(!LibraryChoice.readable(package), "A readable path does not prove that SQLite can read it")
    var offered = 0
    let cancelled = try! await LibraryChoice.resolve(suggestion: package, chosen: nil) { offered += 1; return nil }
    precondition(cancelled == nil && offered == 1)
    do {
        _ = try await LibraryChoice.resolve(suggestion: package, chosen: nil) { offered += 1; return package }
        preconditionFailure("An unreadable manual choice must stop")
    } catch { precondition(offered == 2) }
    do {
        _ = try await LibraryChoice.resolve(suggestion: package, chosen: package) { offered += 1; return nil }
        preconditionFailure("A manual choice must never loop")
    } catch { precondition(offered == 2) }
    try! Data().write(to: file)
    let opened = try! await LibraryChoice.resolve(suggestion: package, chosen: nil) { offered += 1; return nil }
    precondition(opened == package && offered == 2)
    // Photos names its library in the language of the Mac.
    precondition(LibraryChoice.suggestion(in: testRoot).lastPathComponent == package.lastPathComponent)
    let second = testRoot.appendingPathComponent("Archive.photoslibrary"), english = testRoot.appendingPathComponent("Photos Library.photoslibrary")
    try! FileManager.default.createDirectory(at: second, withIntermediateDirectories: true)
    precondition(!FileManager.default.fileExists(atPath: LibraryChoice.suggestion(in: testRoot).path), "Never guess between several libraries")
    try! FileManager.default.createDirectory(at: english, withIntermediateDirectories: true)
    precondition(LibraryChoice.suggestion(in: testRoot).lastPathComponent == english.lastPathComponent)
    precondition(LibraryChoice.suggestion(in: testRoot.appendingPathComponent("missing")).lastPathComponent == english.lastPathComponent)
    wizard.chosenLibrary = package
    wizard.reset()
    precondition(wizard.chosenLibrary == package)
    try! FileManager.default.removeItem(at: testRoot)
    wizard.chosenLibrary = nil
    precondition(Stage.start.label == previewText("Library", "Медіатека"))
    precondition(Rule.exclude.label == previewText("Keep out", "Виключити"))
    precondition(Set(Stage.allCases.map(\.label)).count == Stage.allCases.count)
    precondition(Set(Rule.allCases.map(\.label)).count == Rule.allCases.count)
    wizard.sample()
    wizard.selectExamples()
    let catalog = wizard.library, excluded = catalog.people[5]
    wizard.role(excluded).wrappedValue = .exclude
    let old = catalog.people[0], new = catalog.people[6]
    var partial = catalog
    partial.people.removeAll { $0 == old || $0 == excluded }
    wizard.acceptScan(partial)
    precondition(!wizard.allowed && wizard.issues.count == 2 && wizard.message == nil)
    wizard.resolve(wizard.issues.first { $0.rule == .exclude }!, using: nil)
    precondition(!wizard.allowed && wizard.issues.count == 2)
    wizard.resolve(wizard.issues.first { $0.rule == .include }!, using: new)
    precondition(!wizard.allowed && wizard.policy.included.contains(new.id))
    wizard.acceptScan(catalog)
    precondition(wizard.issues.isEmpty && wizard.policy.blocked == [excluded.id])
    let question = exclusionQuestion()
    precondition(question.buttons.first?.keyEquivalent == "\r" && question.buttons.last?.keyEquivalent == "")
    precondition(question.buttons.first?.title == cardText("Go back", "Назад"))
    wizard.role(old).wrappedValue = .exclude
    wizard.policy.minimum = 2
    wizard.policy.aliases[new.id] = "sample-alias"
    var saved = Shot(id: "kept", cards: [new.id])
    saved.revision = Date()
    wizard.history.record(saved, as: .confirmed)
    wizard.acceptScan(partial)
    let candidate = wizard.issues.first { $0.id == excluded.id }!
    wizard.resolve(candidate, using: nil)
    precondition(wizard.policy.blocked == [old.id, excluded.id])
    wizard.reviewed = true
    wizard.resolve(candidate, using: nil, confirmedRemoval: true)
    precondition(wizard.policy.blocked == [old.id] && wizard.issues.count == 1 && !wizard.allowed)
    precondition(wizard.policy.minimum == 2 && wizard.policy.aliases[new.id] == "sample-alias")
    precondition(wizard.history.receipts["kept"]?.result == .confirmed && !wizard.reviewed)
    wizard.resolve(wizard.issues[0], using: nil, confirmedRemoval: true)
    precondition(wizard.allowed && !wizard.reviewed)
    wizard.startExport()
    precondition(!wizard.exporting)
    // Dropping a missing inclusion must not relax the threshold later, even
    // when the user edits another card or pet matching is switched on.
    wizard.reset()
    wizard.sample()
    wizard.role(old).wrappedValue = .include
    wizard.role(new).wrappedValue = .include
    wizard.policy.minimum = 2
    wizard.acceptScan(partial)
    wizard.resolve(wizard.issues[0], using: nil)
    wizard.role(catalog.people[2]).wrappedValue = .exclude
    guard wizard.policy.minimum == 2, wizard.canAdvance, !wizard.allowed else {
        print("Repair changed the two-person rule after editing an exclusion")
        exit(4)
    }
    wizard.source = SourceLibrary(package: package) // no scan or Photos permission
    wizard.policy.includePets = true
    guard wizard.policy.includePets, !wizard.allowed else {
        print("Pet matching bypassed the unresolved minimum")
        exit(5)
    }
    wizard.policy.minimum = 1
    precondition(wizard.allowed)
    wizard.reset()
    precondition(Stage.start.label == previewText("Library", "Медіатека"))
    precondition(Rule.exclude.label == previewText("Keep out", "Виключити"))
    precondition(Set(Stage.allCases.map(\.label)).count == Stage.allCases.count)
    precondition(Set(Rule.allCases.map(\.label)).count == Rule.allCases.count)
    wizard.sample()
    wizard.selectExamples()
    let count = wizard.plan.ready.count
    wizard.role(wizard.library.people[4]).wrappedValue = .exclude
    precondition(wizard.plan.ready.count < count && wizard.allowed)
    let before = wizard.plan.ready.count
    precondition(Stage.steps.count == 4 && !Stage.steps.contains(.result))
    render(wizard, "demo")
    // People leads to Rules. A refresh leads back, and the new card has to be looked at before anything else.
    wizard.leavePeople()
    precondition(wizard.stage == .rules && wizard.reviewed && wizard.canAdvance)
    await wizard.refresh()
    precondition(wizard.stage == .people && !wizard.reviewed)
    precondition(wizard.policy.blocked.count == 1 && wizard.library.people.count == 8)
    wizard.role(wizard.library.people[7]).wrappedValue = .exclude
    precondition(wizard.plan.ready.count < before && wizard.policy.included.count == 4)
    render(wizard, "demo-refreshed")
    wizard.stage = .preview
    wizard.startExport()
    precondition(!wizard.exporting, "A refreshed list must be looked at first")
    wizard.stage = .people
    wizard.leavePeople()
    precondition(wizard.reviewed)
    wizard.stage = .preview
    wizard.startExport()
    precondition(wizard.exporting && wizard.demo)
    for _ in 0..<120 where wizard.exporting { try? await Task.sleep(nanoseconds: 100_000_000) }
    precondition(!wizard.exporting && wizard.report.folder == nil && wizard.report.written == wizard.plan.ready.count)
    wizard.reset()
    precondition(wizard.plan.ready.isEmpty && wizard.stage == .start)
    print("Wizard demo passed with two exclusions, refresh, confirmation, simulated export and reset")
    exit(0)
}
#endif
