#if DEBUG
import AlbumCore
import SwiftUI
import UniformTypeIdentifiers

/// With --render-sample: the People step as a picture in build/.
@MainActor
private func render(_ wizard: Wizard, _ name: String) {
    render(WizardView(model: wizard).frame(width: 1000, height: 714), NSSize(width: 1000, height: 714), name)
}

@MainActor
private func render(_ page: some View, _ size: NSSize, _ name: String) {
    guard CommandLine.arguments.contains("--render-sample") else { return }
    let view = NSHostingView(rootView: page)
    view.appearance = NSAppearance(named: .aqua)
    view.frame = NSRect(origin: .zero, size: size)
    view.layoutSubtreeIfNeeded()
    // Two pixels for each point, also on a Mac without a sharp display.
    guard let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(size.width) * 2, pixelsHigh: Int(size.height) * 2, bitsPerSample: 8, samplesPerPixel: 4,
                                     hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)
    else { exit(3) }
    rep.size = view.bounds.size
    view.cacheDisplay(in: view.bounds, to: rep)
    let output = URL(fileURLWithPath: "build/\(name).png")
    try! FileManager.default.createDirectory(at: output.deletingLastPathComponent(), withIntermediateDirectories: true)
    try! rep.representation(using: .png, properties: [:])!.write(to: output)
}

/// The window of a made-up person whose computer is connected with a code.
@MainActor
private func renderConnected() {
    guard CommandLine.arguments.contains("--render-sample") else { return }
    let base = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: base) }
    let example = try! ConnectedExample(base), album = try! ConnectedExample.album()
    try! example.imported(on: "2025-12-01")
    let history = try! example.store.load()

    let start = Wizard()
    start.greeting = Returning(history)
    render(start, "connected-start")

    // Rules without the parts above the album.
    func page(_ name: String, _ set: (Wizard) -> Void) {
        let wizard = Wizard()
        wizard.source = SourceLibrary(package: example.package)
        wizard.policy.media = .photos
        wizard.address = "http://127.0.0.1:8770/"
        try! wizard.history.connect(wizard.address, album: album)
        wizard.album = album
        wizard.code.offered = true
        wizard.computerName = "Mia’s MacBook"
        set(wizard)
        render(AlbumConnection(model: wizard).padding(28).frame(width: 760, height: 330, alignment: .topLeading)
            .background(Color(nsColor: .textBackgroundColor)).tint(wizardAccent), NSSize(width: 760, height: 330), name)
    }
    page("connected-line") { _ in }
    page("connected-code") {
        $0.code.open = true
        $0.code.text = "4821 0937 5516"
        $0.code.problem = ConnectProblem.code.localizedDescription
    }
    page("connected-library") {
        $0.history.send(for: "mia", in: album)
        $0.code.library = try! ConnectedExample.library("2025-12-01")
    }

    for (problem, name) in [(ConnectProblem.silent, "connected-silent"), (.ended, "connected-ended")] {
        let wizard = try! example.read([example.mia, example.alex], [])
        wizard.computerName = "Mia’s MacBook"
        wizard.stage = .rules
        wizard.refused = problem
        render(wizard, name)
    }

    let shots = (1...12).map { example.shot("new-\($0)", ["mia"], "2025-12-05") }
    func look(_ people: [Person], _ shots: [Shot], _ stage: Stage, _ name: String) {
        let wizard = try! example.read(people, shots)
        wizard.album = album
        wizard.returning = true
        wizard.reviewed = true
        if stage == .people { wizard.newcomers = wizard.history.newPeople(in: wizard.library) }
        wizard.stage = stage
        render(wizard, name)
    }
    look([example.mia, example.alex], shots, .preview, "connected-new")
    look([example.mia, example.alex], [], .preview, "connected-nothing")
    look([example.mia, example.alex, example.taylor], shots, .people, "connected-people")
}

/// An invented photo: two or three plain figures.
@MainActor
private func drawnPhoto(_ id: String) -> NSImage? {
    let number = id.utf8.reduce(7) { ($0 * 31 + Int($1)) % 9973 }
    let picture = RoundedRectangle(cornerRadius: 0).fill(Color(hue: Double(number % 100) / 100, saturation: 0.25, brightness: 0.82)).frame(width: 72, height: 72)
        .overlay { Image(systemName: ["figure.2", "figure.wave", "figure.and.child.holdinghands"][number % 3]).font(.system(size: 30)).foregroundStyle(.white) }
    let renderer = ImageRenderer(content: picture)
    renderer.scale = 2
    return renderer.nsImage
}

/// The search for the family in photos without names: the window in every state that a person can meet.
@MainActor
private func renderSearch() {
    guard CommandLine.arguments.contains("--render-sample") else { return }
    let base = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: base); LocalThumbnail.drawn = nil }
    LocalThumbnail.drawn = drawnPhoto
    let example = try! ConnectedExample(base), album = try! ConnectedExample.album()
    try! example.imported(on: "2025-12-01")
    let shots = (1...12).map { example.shot("new-\($0)", ["mia"], "2025-12-05") }
    let perhaps = (1...14).map { "perhaps-\($0)" }
    func draw(_ name: String, small: Bool = false, _ state: FamilySearch.State, _ progress: FamilyLook.Progress = .init(), _ set: (inout FamilySearch) -> Void = { _ in }) {
        let wizard = try! example.read([example.mia, example.alex], shots)
        wizard.album = album
        (wizard.returning, wizard.reviewed, wizard.stage) = (true, true, .preview)
        var search = FamilySearch(state: state, inDays: 1840, inLibrary: 12_640, progress: progress)
        set(&search)
        wizard.search = search
        let size = small ? NSSize(width: 928, height: 678) : NSSize(width: 1000, height: 714)
        render(WizardView(model: wizard).frame(width: size.width, height: size.height), size, "search-" + name)
    }
    func page(_ name: String, _ set: (Wizard) -> Void) {
        let wizard = try! example.read([example.mia, example.alex], shots)
        wizard.album = album
        (wizard.returning, wizard.reviewed, wizard.stage) = (true, true, .preview)
        set(wizard)
        render(WizardView(model: wizard).frame(width: 1000, height: 714), NSSize(width: 1000, height: 714), name)
    }
    page("videos-01-checking") { $0.videoCheck = VideoCheck(done: 120, all: 900) }
    page("videos-02-later") { $0.videoCheck = VideoCheck(failed: true) }
    for again in [false, true] {
        page("stopped-" + (again ? "people" : "resume")) {
            var progress = TransferProgress()
            (progress.total, progress.gone, progress.received, progress.added) = (12, again ? 0 : 2, again ? 0 : 5, again ? 0 : 5)
            ($0.stage, $0.sending, $0.sendStopped, $0.readAgain) = (.result, progress, true, again)
        }
    }
    let part = FamilyLook.Progress(all: 1840, done: 312, family: 41), whole = FamilyLook.Progress(all: 1840, done: 1840, family: 129, unsure: 14)
    draw("01-learning", .learning)
    draw("02-off", .off)
    for small in [false, true] {
        draw("03-looking" + (small ? "-small" : ""), small: small, .looking, part)
        draw("06-perhaps" + (small ? "-small" : ""), small: small, .finished, whole) { $0.unsure = perhaps }
    }
    draw("04-busy", .waiting, part)
    draw("05-nobody", .finished, .init(all: 1840, done: 1840))
    draw("07-opened", .finished, whole) { ($0.unsure, $0.open, $0.chosen) = (perhaps, true, [perhaps[1], perhaps[4]]) }
    var large = FamilySearch(state: .finished, progress: whole)
    (large.unsure, large.chosen) = (perhaps, [perhaps[1]])
    render(FamilyPhoto(search: .constant(large), id: perhaps[1]) { LocalPhoto(id: $0) }, NSSize(width: 880, height: 640), "search-15-large")
    draw("08-icloud", .finished, .init(all: 1840, done: 1817, family: 122, notHere: 23))
    draw("16-from-icloud", .looking, .init(all: 1840, done: 1320, family: 98)) { $0.fromCloud = true }
    draw("09-limit", .tomorrow(Calendar.current.date(from: DateComponents(year: 2026, month: 12, day: 25, hour: 14, minute: 20))!),
         .init(all: 12_640, done: 10_000, family: 731)) { $0.whole = true }
    draw("10-reader", .broken, part)
    draw("11-silent", .silent, part)
    draw("12-replaces", .looking, part) { $0.replaces = true }
    // Why there is no search: the page of a first import, without a code and without an answer.
    for (name, code) in [("13-code", true), ("14-unanswered", false)] {
        let wizard = try! example.read([example.mia, example.alex], shots)
        wizard.album = try! ConnectedExample.album(nameless: true)
        (wizard.reviewed, wizard.stage, wizard.code.offered) = (true, .preview, code)
        if code { wizard.history.send(for: nil, in: album) } else { wizard.searchUnanswered = true }
        render(WizardView(model: wizard).frame(width: 1000, height: 714), NSSize(width: 1000, height: 714), "search-" + name)
    }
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
    renderConnected()
    renderSearch()
    wizard.sample()
    let names = wizard.shown.filter { !$0.pet }
    wizard.role(names[0]).wrappedValue = .exclude
    wizard.role(names[1]).wrappedValue = .withOthers
    wizard.query = "no matching name"
    wizard.includeAllShown()
    precondition(!wizard.policy.included.contains(names[2].id))
    wizard.query = ""
    wizard.includeAllShown()
    precondition(wizard.policy.rules[names[0].id] == .exclude)
    precondition(wizard.policy.rules[names[1].id] == .withOthers)
    precondition(wizard.policy.rules[names[2].id] == .include)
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
