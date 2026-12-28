import AlbumCore
import SwiftUI
import Photos
import SystemConfiguration
import UniformTypeIdentifiers

enum Stage: String, CaseIterable {
    case start = "Library", people = "People", rules = "Rules"
    case preview = "Preview", result = "Local copies"
    var number: Int { Self.allCases.firstIndex(of: self)! + 1 }
    static let steps = allCases.dropLast()       // the result is no step
}

@MainActor
final class Wizard: ObservableObject {
    @Published var reviewChoices: ReviewChoices?
    @Published var guidedCheck = false
    @Published var stage: Stage = .start {
        didSet {
            if stage != .preview {
                guidedCheck = false
                stopPetSearch()
                stopVideoCheck()
                endSearch()
                clearComparison()
            }
            if stage != .preview && stage != .result { repeatCheck = TakeoutRepeat() }
        }
    }
    @Published var chosenLibrary: URL?
    @Published var library = Catalog(people: [], shots: [])
    @Published var source: SourceLibrary? {
        didSet { if source?.package != oldValue?.package { sentNames = [:] } }
    }
    @Published var sentNames = [Person: String]()
    @Published var takeoutZone = TimeZone.current.identifier
    @Published var readingExport = ""
    private var readingID: UUID?
    var exportTask: Task<TakeoutLibrary, Error>?
    @Published private var selection = Policy()
    var policy: Policy {
        get { selection }
        set {
            // A saved preview cannot authorize recognition on a different album.
            var next = newValue
            next.albumEnforcesMinimum = next.minimum == 2 && (next.includeUnlabelled == true || next.found != nil)
                ? recognitionSupport : nil
            selection = next
            plan = next.plan(library)
        }
    }
    @Published var plan = Plan()
    @Published var examplesOpen = false
    @Published var issues: [CardIssue] = []
    private var expected: [String: Person] = [:]
    private var recognitionSupport: Bool? {
        album?.minimumMembers == true && album?.unlabelledImport == true ? true : nil
    }
    var submittedAlbum: (id: String?, generation: Int?)?
    @Published var album: AlbumInfo? {
        didSet {
            // Refresh temporarily removes the album. Only a verified change
            // of destination invalidates a successful submission.
            if let album, let previous = submittedAlbum,
               album.albumId != previous.id || album.generation != previous.generation {
                sentNames = [:]
                submittedAlbum = nil
            }
            if album == nil { videos = nil; fileVideos = nil }
            clearComparison()
            repeatCheck = TakeoutRepeat()
            if policy.minimum == 2 && (policy.includeUnlabelled == true || policy.found != nil) &&
                policy.albumEnforcesMinimum != recognitionSupport {
                policy = selection
            }
        }
    }
    @Published var connecting = false
    @Published var checkingNames = false
    @Published var skippedCards = [String:Rule]()
    @Published var memberLogin = false
    @Published var memberLoginCancelled = false
    var approvedUnchecked = false
    @Published var repeatCheck = TakeoutRepeat()
    var toSend: [Shot] {
        if history.takeoutSelection != nil { return history.resumable(plan.ready) }
        if returning && showsReview { return reviewCandidates.filter { included(.photo($0)) } }
        if repeatCheck.checked.isEmpty { return reviewedPhotos }
        // Unchecked files require explicit consent. Never expand a known match or dispute.
        return reviewedPhotos.filter { !repeatCheck.matches.contains($0.id) && !repeatCheck.disputed.contains($0.id) }
    }
    var uncheckedFiles: Int {
        guard source?.takeout != nil, history.takeoutSelection == nil else { return 0 }
        return reviewedPhotos.lazy.filter { !self.repeatCheck.checked.contains($0.id) }.count
    }
    @Published var address = "" {
        didSet { if address != oldValue { clearComparison(); repeatCheck = TakeoutRepeat(); code = CodeStep() } }
    }
    @Published private(set) var comparison: LibraryComparison?
    @Published private(set) var comparisonFailed = false
    @Published private(set) var comparing = false
    private var comparisonTask: Task<Void, Never>?

    func clearComparison() {
        comparisonTask?.cancel()
        comparisonTask = nil
        comparing = false
        comparison = nil
        comparisonFailed = false
    }

    func compareOnly() {
        guard stage == .preview, !comparing, allowed, reviewed,
              let source, let album, address == history.address, !plan.ready.isEmpty else { return }
        let shots = plan.ready, people = library.people, saved = history, keys = keys
        clearComparison()
        comparing = true
        comparisonTask = Task {
            let work = Task.detached(priority: .userInitiated) {
                let client = try await AlbumClient.saved(saved, keys: keys)
                guard saved.matches(album), try await client.info().sameDestination(as: album) else { throw TransferError.changed }
                try Task.checkCancellation()
                _ = try source.verify(selection: shots, people: people, policy: saved.policy, history: saved)
                return try await LibraryComparison.check(shots, history: saved, client: client)
            }
            let result = await withTaskCancellationHandler {
                try? await work.value
            } onCancel: { work.cancel() }
            guard !Task.isCancelled else { return }
            comparison = result
            comparisonFailed = result == nil
            comparing = false
            comparisonTask = nil
        }
    }
    @Published private(set) var restartCount: Int?
    @Published var history = History() {
        didSet {
            if history.library != oldValue.library { sentNames = [:] }
            guard !history.sameTransfer(as: oldValue) else { return }
            restartCount = nil
            guard history.unfinished else { return }
            let saved = history
            Task {
                let count = await Task.detached { RestartReceipts.count(saved) }.value
                if history.sameTransfer(as: saved) { restartCount = count }
            }
        }
    }
    // A person whose computer is connected with a code. See ConnectedComputer.swift and Returning.swift.
    var keys: any AlbumKeys = KeychainKeys()
    var computerName = SCDynamicStoreCopyComputerName(nil, nil) as String? ?? ""
    @Published var code = CodeStep()
    @Published var refused: ConnectProblem?     // see NotSent.swift
    @Published var greeting: Returning?     // what Start knows before anything is read
    @Published var otherLibrary = false
    @Published var returning = false        // this import began with "Look for new photos"
    @Published var looking = false
    @Published var newcomers = Set<String>()
    @Published var search: FamilySearch?    // photos without names, see FamilySearch.swift and SearchWork.swift
    @Published var searchUnanswered = false // the album was asked and gave no usable answer
    let searching = SearchWork()
    var datesChosen = false          // by the person, for this import
    var libraryRead: Date?           // when this library or export was read
    var store: HistoryFile?
    @Published var groupsShown = 0
    @Published var query = ""
    /// Continue on People after the last scan, or the tick for a plain folder. Every new list takes it back, so nobody new slips through.
    @Published var reviewed = false
    /// The photos were not read: the reading failed or was stopped. People then offers the choice of media and another try.
    @Published var choosingMedia = false
    @Published var videoPlace: String?      // where Rules has to scroll
    @Published var videos: VideoPreview?
    var videoScan: Task<(VideoPreview, FileVideos?), Error>?, videoRun: UUID?
    @Published var videoCheck: VideoCheck?
    var fileSource: TakeoutSource?
    var fileVideos: FileVideos?
    @Published var download = false
    @Published var busy = false
    @Published var message: String?
    @Published var sending: TransferProgress?
    var uploadEstimate = UploadEstimate()
    var sendingClips = false
    @Published var sendStopped = false
    @Published var readAgain = false        // Send stopped, because a person of the rules changed in Photos
    @Published var notifyOnFinish = false
    var sendID = UUID()
    var sender: Task<TransferProgress, Error>?
    @Published var report = Report()
    @Published var check: LibraryCheck?
    var checkPackage: URL?
    @Published var availabilityProgress: String?
    var probe: Task<LibraryCheck, Error>?
    @Published var exporting = false
    @Published var refreshed = false
    @Published var scanningPets = false
    @Published var petStatus = ""
    private var petWorker: Task<Catalog, Error>?
    private var petRun: UUID?
    private var worker: Task<Report, Error>?

    var demo: Bool { source == nil }
    var shown: [Person] {
        let found = library.people.filter { !$0.unnamed && (query.isEmpty || $0.name.localizedCaseInsensitiveContains(query)) }
        return newcomers.isEmpty ? found : found.filter { newcomers.contains($0.id) } + found.filter { !newcomers.contains($0.id) }
    }
    var plainFolder: Bool { fileSource?.isPhotoFolder == true || source?.takeout?.source.isPhotoFolder == true }
    var includeUnlabelled: Binding<Bool> {
        Binding(get: { self.policy.includeUnlabelled == true },
                set: { self.policy.includeUnlabelled = $0 })
    }
    var wantsUnlabelled: Bool {
        source?.takeout != nil && policy.includeUnlabelled == true
    }
    var acceptsUnlabelled: Bool {
        source?.takeout != nil && policy.allowsRecognition
    }
    var participantCount: Int {
        let people = library.people.filter { !$0.pet && policy.rules[$0.id]?.selected == true }
        let pet = policy.scansPets || (policy.includePets && library.people.contains {
            $0.pet && policy.rules[$0.id]?.selected == true
        })
        return Set(people.map { policy.aliases[$0.id] ?? $0.id }).count + (!demo && pet ? 1 : 0)
    }

    func reviewDestination() {
        expected = history.includedCards ?? [:]
        issues = policy.cardIssues(in: library, previous: expected)
        reviewed = false
        query = ""
        stage = .people
        message = previewText("This album has its own choices. Check the people and pet rules before continuing.",
                              "Цей альбом має власні налаштування. Перевірте правила для людей і тварин.")
    }

    var allowed: Bool {
        if videoOnly { return videoEnabled && !history.unfinished }
        return !scanningPets && (stage != .preview || source?.takeout?.transferIssue(for: policy) == nil)
            && issues.isEmpty && !plan.paused && policy.conflicts.isEmpty && (participantCount >= policy.minimum || acceptsUnlabelled)
    }

    // After repairing an inclusion, let the owner reach Rules to adjust a
    // two-person minimum. Keep the saved threshold in force until then.
    var canAdvance: Bool {
        if choosingMedia { return true }
        if stage == .people {
            return issues.isEmpty && !plan.paused && (participantCount > 0 || wantsUnlabelled)
        }
        return allowed && (stage != .rules || videoOnly || reviewed)
    }

    /// From People to Rules. A plain folder has no people to look at: there a tick in Rules answers instead.
    func leavePeople() {
        guard stage == .people, canAdvance else { return }
        if !plainFolder { reviewed = true }
        stage = .rules
    }

    func reset() {
        guard !busy && !exporting else { return }
        rememberTicks()
        reviewChoices = nil
        accessDenied = false
        library = Catalog(people: [], shots: [])
        choosingMedia = false
        code = CodeStep()
        refused = nil
        returning = false
        otherLibrary = false
        newcomers = []
        videos = nil
        fileSource = nil
        fileVideos = nil
        datesChosen = false
        libraryRead = nil
        source = nil
        store = nil
        expected = [:]
        issues = []
        sending = nil
        sendStopped = false
        readAgain = false
        history = History()
        skippedCards = [:]
        memberLogin = false
        memberLoginCancelled = false
        approvedUnchecked = false
        album = nil
        address = ""
        refreshed = false
        groupsShown = 0
        policy = Policy()
        query = ""
        reviewed = false
        download = false
        report = Report()
        message = nil
        stage = .start
    }

    func role(_ person: Person) -> Binding<Rule> {
        Binding(get: { self.policy.rules[person.id] ?? .neutral }, set: { rule in
            var value = self.policy
            self.skippedCards.removeValue(forKey: person.id)
            value.rules[person.id] = rule
            if rule == .neutral { value.aliases.removeValue(forKey: person.id) }
            self.policy = value
        })
    }

    func sample() {
        reset()
        library = .example()
        policy = Policy()
        stage = .people
    }

    func includeAllShown() {
        var next = policy
        var rules = next.rules
        for person in shown where skippedCards[person.id] == nil {
            guard (rules[person.id] ?? .neutral) == .neutral,
                  !person.pet || next.includePets else { continue }
            rules[person.id] = .include
        }
        guard rules != next.rules else { return }
        next.rules = rules
        policy = next
    }

    func selectExamples() {
        guard demo else { return }
        var p = policy
        for person in library.people.prefix(4) where p.rules[person.id] != .exclude {
            p.rules[person.id] = .include
        }
        policy = p
    }

    private(set) var accessDenied = false
    let libraryWait = LibraryWait()

    private func stoppedReading() {
        if libraryRead == nil {
            source = nil
            store = nil
            history = History()
            stage = .start
        }
        message = previewText("Stopped reading the library. You can try again.", "Читання медіатеки зупинено. Спробуйте ще раз.")
    }

    func connect(checkOnly: Bool = false, permission: @escaping () async -> PHAuthorizationStatus = {
        await PHPhotoLibrary.requestAuthorization(for: .readWrite)
    }) async {
        guard !busy else { return }
        reset()
        checkPackage = nil
        accessDenied = false
        busy = true
        libraryWait.begin()
        defer { libraryWait.finish(); busy = false }
        let status: PHAuthorizationStatus
        do {
            status = try await libraryWait.wait { await permission() }
        } catch { stoppedReading(); return }
        guard status == .authorized else {
            accessDenied = true
            if checkOnly { var r = LibraryCheck(); r.failedCheck = 6; check = r }
            else { message = ImportProblem.access.localizedDescription }
            return
        }
        let url: URL
        do {
            let selected = try await libraryWait.wait { [self] in
                let suggestion = await Task.detached { LibraryChoice.suggestion() }.value
                try Task.checkCancellation()
                return try await LibraryChoice.resolve(suggestion: suggestion, chosen: chosenLibrary) {
                    let manual = LibraryChoice.browse(from: suggestion, needsAccess: true)
                    chosenLibrary = manual
                    return manual
                }
            }
            guard let selected else { return }
            url = selected
        } catch is CancellationError {
            stoppedReading()
            return
        } catch {
            message = Locale.preferredLanguages.first?.hasPrefix("uk") == true
                ? "Не вдалося прочитати медіатеку. У Фото виберіть Параметри → Загальні → Показати у Finder і перетягніть медіатеку сюди."
                : "We couldn’t read this library. Open Photos → Settings → General → Show in Finder, then drag the highlighted library into Our Days."
            return
        }
        if checkOnly {
            checkPackage = url
            do {
                check = try await libraryWait.wait {
                    await Task.detached { LibraryCheck.run(package: url) }.value
                }
            } catch { stoppedReading() }
            return
        }
        await openLibrary(at: url)
    }

    /// The second half of “Use this library”: the settings of this library, then the People page.
    func openLibrary(at url: URL, root: URL? = nil) async {
        do {
            let storage = try HistoryFile(package: url, root: root)
            history = try storage.load()
            store = storage
            address = history.address
            policy = history.policy
            if !history.unfinished { policy.scanForPets = nil }
            expected = history.includedCards ?? [:]
        } catch {
            message = previewText("Could not read the private settings for this library. Check Application Support before continuing.", "Не вдалося прочитати налаштування медіатеки. Перевірте папку Application Support.")
            return
        }
        source = SourceLibrary(package: url)
        proposeDates()
        if history.unfinished { await load(); return }
        busy = false   // openMedia starts nothing while something else runs, and looking for the library is over
        await openMedia()
        if source == nil { choosingMedia = false }
    }

    func setGoogleKind(_ card: String, pet: Bool?) {
        guard let export = source?.takeout, !history.unfinished, !busy, !connecting else { return }
        var selection = policy
        var kinds = selection.takeoutKinds ?? [:]
        kinds[card] = pet
        selection.takeoutKinds = kinds
        selection.forgetMemberChoice(card)
        selection.aliases[card] = nil
        if pet == true && selection.rules[card] == .withOthers { selection.rules[card] = nil }
        library = history.applying(to: selection.typed(export.catalog))
        if expected[card] != nil { expected[card] = library.people.first { $0.id == card } }
        policy = selection
        issues = policy.cardIssues(in: library, previous: expected)
        album = nil
    }

    func chooseTakeout(archives: Bool = false, photoFolder: Bool = false) async {
        guard !busy, !exporting else { return }
        let picker = NSOpenPanel()
        picker.canChooseFiles = archives
        picker.canChooseDirectories = !archives
        picker.allowsMultipleSelection = archives
        if archives {
            picker.allowedContentTypes = [.zip]
            picker.message = previewText("Choose every ZIP from one Takeout export. Check the last part is included.",
                                         "Виберіть усі ZIP-файли одного експорту Takeout. Перевірте, чи є остання частина.")
        } else if photoFolder {
            picker.message = previewText("Choose a local folder of photos. Subfolders are included. Nothing is sent yet.",
                                         "Виберіть локальну папку з фото. Вкладені папки теж буде додано. Поки нічого не надсилається.")
        } else {
            picker.message = previewText("Choose one extracted Takeout folder containing photos and their JSON files.",
                                         "Виберіть одну розпаковану папку Takeout із фотографіями та файлами JSON.")
        }
        guard picker.runModal() == .OK, let url = picker.urls.min(by: { $0.lastPathComponent < $1.lastPathComponent }) else { return }
        if archives {
            let count = picker.urls.count
            let alert = NSAlert()
            alert.messageText = previewText("Have you selected every ZIP part?", "Вибрано всі ZIP-файли?")
            alert.informativeText = previewText(
                "Selected: \(count). Compare this with the download list. A missing last part could leave out a Keep out label.",
                "Вибрано файлів: \(count). Звірте зі списком завантажень. В останній частині можуть бути позначки виключених людей.")
            alert.addButton(withTitle: previewText("Cancel", "Скасувати"))
            alert.addButton(withTitle: previewText("All parts selected", "Вибрано всі частини"))
            guard alert.runModal() == .alertSecondButtonReturn else { return }
        }
        reset()
        do {
            let storage = try HistoryFile(package: url, takeout: true, photoFolder: photoFolder)
            history = try storage.load()
            store = storage
            address = history.address
            policy = history.policy
            if !history.unfinished { policy.scanForPets = nil }
            expected = history.includedCards ?? [:]
            if photoFolder {
                policy.includeUnlabelled = true
                takeoutZone = history.takeoutZone ?? TimeZone.current.identifier
            } else if !history.unfinished {
                policy.includeUnlabelled = nil
            }
            let input: TakeoutSource = photoFolder ? .photos(url) : archives ? .archives(picker.urls) : .folder(url)
            fileSource = input
            if history.unfinished { await readExport(input, at: url) }
            else {
                source = SourceLibrary(package: url)
                proposeDates()
                await openMedia()
            }
        } catch { message = error.localizedDescription }
    }

    func readExport(_ input: TakeoutSource, at url: URL) async {
        guard let zone = TimeZone(identifier: takeoutZone) else { return }
        busy = true
        readingExport = input.isPhotoFolder ? previewText("Reading photos…", "Читаємо фото…") : previewText("Reading Takeout…", "Читаємо Takeout…")
        let run = UUID()
        readingID = run
        defer { busy = false; readingExport = ""; exportTask = nil; readingID = nil }
        do {
            try history.selectTakeoutZone(zone)
            let saved = history
            let update: @Sendable (Int,Int) -> Void = { [weak self] done, total in
                Task { @MainActor in
                    guard let self, self.readingID == run else { return }
                    self.readingExport = previewText("Checking copies", "Перевіряємо копії") + " \(done) / \(total)"
                }
            }
            let task = Task.detached(priority: .userInitiated) {
                try TakeoutLibrary.read(input, history: saved, zone: zone, progress: update)
            }
            exportTask = task
            let began = Date()
            let result = try await task.value
            guard !task.isCancelled else { throw CancellationError() }
            source = SourceLibrary(package: url, takeout: result)
            libraryRead = began
            acceptScan(policy.typed(result.catalog))
        } catch let problem as TakeoutIssue {
            policy.indexAvailable = false
            if case .zone = problem, let prior = history.takeoutZone {
                takeoutZone = prior
                message = previewText("This unfinished import uses \(prior). Choose the folder again to resume with that time zone.",
                                      "Часовий пояс незавершеного імпорту — \(prior). Для продовження з цим поясом виберіть папку ще раз.")
            } else if input.isPhotoFolder, case .layout = problem {
                message = TransferError.emptyFolder.localizedDescription
            } else { message = problem.localizedDescription }
        } catch {
            policy.indexAvailable = false
            if !(error is CancellationError) {
                if input.isPhotoFolder {
                    message = (error as? TransferError)?.localizedDescription ?? previewText(
                        "Could not read the folder. Check access and choose it again.",
                        "Не вдалося прочитати папку. Перевірте доступ і виберіть її знову.")
                    return
                }
                if case .archives = input {
                    message = ((error as? TakeoutArchiveIssue) ?? .unavailable).errorDescription
                    return
                }
                message = previewText("Couldn’t read this export. Check the folder, photo sizes and JSON files, then try again.",
                                      "Не вдалося прочитати експорт. Перевірте папку, розміри фото й файли JSON та повторіть спробу.")
            }
        }
    }

    func refresh() async {
        if let source, let input = source.takeout?.source {
            await readExport(input, at: source.package)
            return
        }
        guard !busy else { return }
        busy = true
        libraryWait.begin()
        defer { libraryWait.finish(); busy = false }
        await load()
    }

    private func load() async {
        let adapter = source, began = Date()
        do {
            let ids = policy.included.union(policy.blocked)
            let catalog = try await libraryWait.wait {
                let worker = Task.detached(priority: .userInitiated) {
                    try adapter?.scan(savedCards: ids) ?? Catalog.example(refreshed: true)
                }
                return try await withTaskCancellationHandler {
                    try await worker.value
                } onCancel: { worker.cancel() }
            }
            libraryRead = began
            acceptScan(catalog)
        } catch is CancellationError {
            stoppedReading()
        } catch {
            policy.indexAvailable = false
            message = error.localizedDescription
        }
    }

    func acceptScan(_ catalog: Catalog) {
        let active = policy.included.union(policy.blocked)
        expected = expected.filter { active.contains($0.key) }
        for card in library.people where active.contains(card.id) && expected[card.id] == nil {
            expected[card.id] = card
        }
        refreshed = !library.people.isEmpty
        library = demo ? catalog : history.applying(to: catalog)
        policy.indexAvailable = true
        issues = policy.cardIssues(in: library, previous: expected)
        reviewed = false
        query = ""
        if returning { newcomers = history.newPeople(in: library) }
        stage = .people
    }

    func resolve(_ issue: CardIssue, using card: Person?, confirmedRemoval: Bool = false) {
        guard !busy, !connecting, stage == .people, issues.contains(issue) else { return }
        var revised = policy
        guard revised.resolve(issue, using: card, in: library, previous: expected, confirmedRemoval: confirmedRemoval) else { return }
        expected[issue.id] = nil
        if let card { expected[card.id] = card }
        policy = revised
        issues = policy.cardIssues(in: library, previous: expected)
        reviewed = false
        refreshed = false
        // New choices must go through the ordinary Rules and Preview steps.
        album = nil
    }

    var showArchiveChoice: Bool {
        guard let export = source?.takeout else { return false }
        return export.hasArchivedFiles || policy.skipArchived != nil
    }

    /// Photos of the chosen days without a name go to the album, which looks for the family in them.
    var sendsNameless: Bool { source != nil && source?.takeout == nil && policy.allowsRecognition && policy.startDate != nil }
    var canChooseNameless: Bool {
        source != nil && source?.takeout == nil && stage == .preview && !busy && !exporting && !scanningPets && !history.unfinished
            && album?.unlabelledImport == true
    }

    func includeNameless(_ include: Bool) {
        guard canChooseNameless else { return }
        let before = policy
        clearComparison()
        policy.includeUnlabelled = include ? true : nil
        var next = history
        next.policy = policy
        do { try store?.save(next); history = next }
        catch {
            policy = before
            message = previewText("Your settings could not be saved. Check Application Support and try again.", "Не вдалося зберегти налаштування. Перевірте папку Application Support і повторіть спробу.")
        }
    }

    func includeArchived(_ include: Bool) async {
        guard source?.takeout != nil, stage == .preview, !busy, !exporting else { return }
        clearComparison()
        policy.skipArchived = !include
        // Archived photos can change the number of previews. Show that
        // new total and require a fresh opt-in before looking at them.
        policy.scanForPets = nil
        stage = .rules
        await preview()
    }

    func preview() async {
        guard allowed, reviewed else { return }
        do { try loadReview() }
        catch {
            message = previewText("Cannot open saved review choices. Check the library’s files before continuing.",
                                  "Не вдалося відкрити збережений вибір. Перевірте файли медіатеки.")
            return
        }
        keepFound()
        history.policy = policy
        if !videoOnly { history.rememberIncluded(in: library); history.remember(peopleIn: library) }
        history.downloads = download
        do { try store?.save(history) }
        catch { message = previewText("Your settings could not be saved. Check Application Support and try again.", "Не вдалося зберегти налаштування. Перевірте папку Application Support і повторіть спробу."); return }
        newcomers = []
        videos = nil
        fileVideos = nil
        stage = .preview
        checkVideos()
        prepareSearch()
        guard !videoOnly, let source, policy.scansPets, plan.petCandidates > 0 else { return }
        let current = library, settings = policy, network = download
        let run = UUID()
        petRun = run
        scanningPets = true
        petStatus = previewText("Looking for dogs and cats…", "Шукаємо собак і котів…")
        let update: @Sendable (Int, Int) -> Void = { [weak self] done, count in
            Task { @MainActor in
                guard let self, self.petRun == run else { return }
                self.petStatus = previewText("Checking \(done.formatted()) of \(count.formatted()) photos",
                                             "Перевірено \(done.formatted()) з \(count.formatted()) фото")
            }
        }
        let work = Task.detached(priority: .utility) {
            try source.recognizePets(in: current, policy: settings, download: network, update: update)
        }
        petWorker = work
        Task { [weak self] in
            let result = await work.result
            guard let self, self.petRun == run, self.stage == .preview else { return }
            self.stopPetSearch()
            switch result {
            case .success(let catalog):
                self.library = catalog
                self.plan = self.policy.plan(catalog)
            case .failure:
                self.skipPetSearch()
                self.message = previewText("The extra search stopped. Your named selections are ready.",
                                           "Додатковий пошук зупинено. Вибрані фото з іменами готові.")
            }
        }
    }

    private func stopPetSearch() {
        guard petRun != nil else { return }
        petRun = nil
        petWorker?.cancel()
        petWorker = nil
        scanningPets = false
        petStatus = ""
    }

    func skipPetSearch() {
        guard stage == .preview, !exporting, !comparing else { return }
        stopPetSearch()
        clearComparison()
        repeatCheck = TakeoutRepeat()
        policy.scanForPets = nil
        history.policy = policy
        do { try store?.save(history) }
        catch { message = previewText("Could not save your choices. Go back and try again.",
                                      "Не вдалося зберегти вибір. Поверніться й спробуйте ще раз.") }
    }

    func startExport() {
        guard allowed, reviewed, !reviewedPhotos.isEmpty, !exporting else { return }
        let adapter = source
        var destination: URL?
        if adapter != nil {
            let panel = NSOpenPanel()
            panel.title = previewText("Choose a private destination", "Виберіть приватну папку")
            panel.message = previewText("Use a folder outside the Photos library and outside shared or synced folders. Each run creates a new folder.", "Виберіть папку поза медіатекою, спільними й синхронізованими папками. Кожен запуск створює нову папку.")
            panel.prompt = previewText("Prepare local copies", "Підготувати копії")
            panel.canChooseFiles = false
            panel.canChooseDirectories = true
            panel.canCreateDirectories = true
            guard panel.runModal() == .OK, let url = panel.url else { return }
            destination = url
        }
        sending = nil
        report = Report()
        stage = .result
        exporting = true
        let people = library.people, shots = plan.ready, settings = policy, network = download
        let selected = Set(reviewedPhotos.map(\.id))
        let update: @Sendable (Report) -> Void = { [weak self] value in
            Task { @MainActor in
                guard let self, self.exporting, value.completed >= self.report.completed else { return }
                self.report = value
            }
        }
        let folder = destination, saved = history
        let task = Task.detached(priority: .utility) { () throws -> Report in
            if let adapter, let folder {
                return try adapter.prepare(selection: shots, selected: selected, people: people, policy: settings, history: saved, parent: folder,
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
                    message = previewText("Preparation stopped. ", "Підготовку зупинено. ") + error.localizedDescription
                    policy.indexAvailable = false
                }
            }
        }
    }

    func stop() { worker?.cancel(); sender?.cancel() }
}
