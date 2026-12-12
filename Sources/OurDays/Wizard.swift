import AlbumCore
import SwiftUI
import Photos
import UniformTypeIdentifiers

enum Stage: String, CaseIterable {
    case start = "Library", people = "People", privacy = "Privacy", rules = "Rules"
    case preview = "Preview", result = "Local copies"
    var number: Int { Self.allCases.firstIndex(of: self)! + 1 }
}

@MainActor
final class Wizard: ObservableObject {
    @Published var stage: Stage = .start
    @Published var library = Catalog(people: [], shots: [])
    @Published var source: SourceLibrary?
    @Published var policy = Policy() {
        didSet { plan = policy.plan(library) }
    }
    @Published var plan = Plan()
    @Published var query = ""
    @Published var needsNaming: Bool?
    @Published var download = false
    @Published var busy = false
    @Published var message: String?
    @Published var report = Report()
    @Published var check: LibraryCheck?
    var checkPackage: URL?
    @Published var availabilityProgress: String?
    var probe: Task<LibraryCheck, Error>?
    @Published var exporting = false
    @Published var refreshed = false
    private var worker: Task<Report, Error>?

    var demo: Bool { source == nil }
    var shown: [Person] {
        library.people.filter { query.isEmpty || $0.name.localizedCaseInsensitiveContains(query) }
    }
    var allowed: Bool {
        !plan.paused && !policy.included.isEmpty && policy.included.count >= policy.minimum
    }

    func reset() {
        guard !busy && !exporting else { return }
        library = Catalog(people: [], shots: [])
        source = nil
        refreshed = false
        policy = Policy()
        query = ""
        needsNaming = nil
        download = false
        report = Report()
        message = nil
        stage = .start
    }

    func role(_ person: Person) -> Binding<Rule> {
        Binding(get: { self.policy.rules[person.id] ?? .neutral }, set: { rule in
            var value = self.policy
            value.rules[person.id] = rule
            if value.included.count < 2 { value.minimum = 1 }
            self.policy = value
        })
    }

    func sample() {
        reset()
        library = .example()
        policy = Policy()
        stage = .people
    }

    func selectExamples() {
        guard demo else { return }
        var p = policy
        for person in library.people.prefix(4) where p.rules[person.id] != .exclude {
            p.rules[person.id] = .include
        }
        policy = p
    }

    func connect(checkOnly: Bool = false) async {
        guard !busy else { return }
        reset()
        checkPackage = nil
        busy = true
        defer { busy = false }
        let status = await PHPhotoLibrary.requestAuthorization(for: .readWrite)
        guard status == .authorized else {
            if checkOnly { var r = LibraryCheck(); r.failedCheck = 6; check = r }
            else { message = ImportProblem.access.localizedDescription }
            return
        }
        let panel = NSOpenPanel()
        panel.title = "Choose your System Photo Library"
        panel.message = "Select the active .photoslibrary package so Our Days can read its People index locally."
        panel.prompt = checkOnly ? "Check library" : "Read People"
        panel.directoryURL = FileManager.default.urls(for: .picturesDirectory, in: .userDomainMask).first
        panel.canChooseDirectories = false
        panel.treatsFilePackagesAsDirectories = false
        if let type = UTType(filenameExtension: "photoslibrary") { panel.allowedContentTypes = [type] }
        guard panel.runModal() == .OK, let url = panel.url else { return }
        if checkOnly {
            checkPackage = url
            check = await Task.detached { LibraryCheck.run(package: url) }.value
            return
        }
        source = SourceLibrary(package: url)
        await load()
    }

    func refresh() async {
        busy = true
        defer { busy = false }
        await load()
    }

    private func load() async {
        let adapter = source
        do {
            let catalog = try await Task.detached(priority: .userInitiated) {
                try adapter?.scan() ?? Catalog.example(refreshed: true)
            }.value
            let previous = Set(library.people.filter { policy.rules[$0.id, default: .neutral] != .neutral })
            guard previous.isSubset(of: Set(catalog.people)) else {
                throw ImportProblem.changed
            }
            refreshed = !library.people.isEmpty
            library = catalog
            policy.indexAvailable = true
            needsNaming = nil
            query = ""
            stage = .people
        } catch {
            policy.indexAvailable = false
            message = error.localizedDescription
        }
    }

    func startExport() {
        guard allowed, needsNaming == false, !plan.ready.isEmpty, !exporting else { return }
        let adapter = source
        var destination: URL?
        if adapter != nil {
            let panel = NSOpenPanel()
            panel.title = "Choose a private destination"
            panel.message = "Use a folder outside the Photos library and outside shared or synced folders. Each run creates a new folder."
            panel.prompt = "Prepare local copies"
            panel.canChooseFiles = false
            panel.canChooseDirectories = true
            panel.canCreateDirectories = true
            guard panel.runModal() == .OK, let url = panel.url else { return }
            destination = url
        }
        report = Report()
        stage = .result
        exporting = true
        let people = library.people, shots = plan.ready, settings = policy, network = download
        let update: @Sendable (Report) -> Void = { [weak self] value in
            Task { @MainActor in
                guard let self, self.exporting, value.completed >= self.report.completed else { return }
                self.report = value
            }
        }
        let folder = destination
        let task = Task.detached(priority: .utility) { () throws -> Report in
            if let adapter, let folder {
                return try adapter.prepare(selection: shots, people: people, policy: settings, parent: folder,
                                           download: network, updates: update)
            }
            var value = Report()
            for step in 1...40 {
                try? await Task.sleep(nanoseconds: 65_000_000)
                if Task.isCancelled { value.stopped = true; break }
                value.written = shots.count * step / 40
                update(value)
            }
            return value
        }
        worker = task
        Task {
            defer { exporting = false; worker = nil }
            do { report = try await task.value }
            catch {
                report.stopped = true
                if !(error is CancellationError) {
                    message = "Preparation stopped. " + error.localizedDescription
                    policy.indexAvailable = false
                }
            }
        }
    }

    func stop() { worker?.cancel() }
}
