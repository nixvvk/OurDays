import AlbumCore
import Foundation

/// The search for the family in photos without names, while the preview is open. The window shows `Wizard.search`.
@MainActor
final class SearchWork {
    /// How the album is reached and how a photo is read. The checks put invented ones here. nil: no album is asked.
    var open: (@Sendable (History, any AlbumKeys) async throws -> AlbumClient)? = { try await AlbumClient.saved($0, keys: $1) }
    var read: @Sendable (SourceLibrary, Shot, Bool, CloudCopies?) async throws -> FamilyLook.Picture = {
        try await $0.look(at: $1, includingArchived: $2, cloud: $3)
    }

    fileprivate var run: UUID?
    fileprivate var task: Task<Void, Never>?
    fileprivate var client: AlbumClient?
    /// Photos without names that this computer has not sent: of the chosen days, and of the whole library.
    fileprivate var days = [Shot](), all = [Shot]()
    fileprivate var answers = [String: LookAnswer](), missed = [String: Int]()

    fileprivate func stop() {
        run = nil
        task?.cancel()
        task = nil
    }
}

extension Wizard {
    /// Only for a computer with a code and photos from Apple Photos. Everybody else sees the choice of always.
    private var canSearch: Bool {
        history.sendsFor != nil && source != nil && source?.takeout == nil && !videoOnly && !history.unfinished && !demo && album?.unlabelledImport == true
    }

    var offersSearchBeforeCheck: Bool {
        canSearch && (history.repeatPhotos || history.search?.on != nil || policy.includeUnlabelled == true)
    }

    var maySearchDuringCheck: Bool {
        canSearch && (policy.includeUnlabelled == true || (history.search?.on ?? history.repeatPhotos))
    }

    /// The album looks only for a computer with a code. Without one the preview says so, instead of leaving the search out without a word.
    var searchNeedsCode: Bool {
        showsCodeLine && album?.unlabelledImport == true && source != nil && source?.takeout == nil && !videoOnly
    }

    func enterCode() {
        stage = .rules
        code.open = true
    }

    /// The preview has opened: does the album know somebody of this import, and is the box on?
    func prepareSearch() {
        endSearch()
        guard canSearch, stage == .preview, let album, let list = store?.looks, let open = searching.open else { return }
        let run = UUID(), work = searching, shots = library.shots, policy = policy, history = history, keys = keys
        let people = policy.lookFor(in: library, album: album), memory = history.search
        let choices = reviewChoices
        work.run = run
        search = FamilySearch(state: .checking)
        work.task = Task {
            // Thousands of photos go through the rules here, so not on the main thread.
            let found = await Task.detached(priority: .userInitiated) { () -> (AlbumClient, Bool, [Shot], [Shot])? in
                guard let client = try? await open(history, keys), client.member != nil,
                      let look = FamilyLook(client: client, album: album, people: people, list: list, read: { _ in .later }, update: { _ in }),
                      let learned = try? await look.learned() else { return nil }
                guard learned else { return (client, false, [], []) }
                let new = history.unsent(shots).filter {
                    policy.found?.contains($0.id) != true && choices?.includes(.photo($0)) != false
                }
                return (client, true, policy.lookable(new, since: memory?.since), policy.lookable(new, whole: true))
            }.value
            guard work.run == run else { return }
            guard let (client, learned, days, all) = found else {
                (search, searchUnanswered) = (nil, true)
                return
            }
            let before = policy.includeUnlabelled == true
            guard learned else {
                search = before ? nil : FamilySearch(state: .learning)
                return
            }
            (work.client, work.days, work.all) = (client, days, all)
            var next = memory ?? SearchMemory()
            if before { next.on = true }
            var settings = self.policy
            settings.includeUnlabelled = nil
            guard keep(next, before ? settings : nil) else { search = nil; return }
            let on = next.on ?? history.repeatPhotos
            search = FamilySearch(state: .off, whole: next.whole, fromCloud: next.cloud == true, inDays: days.count, inLibrary: all.count, replaces: before)
            if on { startSearch() }
        }
    }

    /// The choice of the person, written down at once. `settings`: when it changes them too. What is saved is what the window then has,
    /// because Send compares the two.
    private func keep(_ memory: SearchMemory, _ settings: Policy? = nil) -> Bool {
        let before = policy
        var next = history
        next.search = memory
        if let settings {
            policy = settings           // knows whether the album applies the rule about two people
            next.policy = policy
        }
        do { try store?.save(next) }
        catch {
            if settings != nil { policy = before }
            message = previewText("Your settings could not be saved. Check Application Support and try again.", "Не вдалося зберегти налаштування. Перевірте папку Application Support і повторіть спробу.")
            return false
        }
        history = next
        return true
    }

    func searchFamily(_ on: Bool) {
        guard search != nil, stage == .preview, !exporting else { return }
        var memory = history.search ?? SearchMemory()
        memory.on = on
        if !on { memory.ticked = nil }
        var settings = policy
        settings.found = nil
        guard keep(memory, on || policy.found == nil ? nil : settings) else { return }
        if on { startSearch(); return }
        searching.stop()
        search?.state = .off
        search?.sure = []
        search?.omittedSure = []
        search?.unsure = []
        search?.chosen = []
        search?.progress = .init()
    }

    func searchWhole(_ whole: Bool) {
        guard search?.isOn == true, search?.whole != whole, stage == .preview, !exporting else { return }
        rememberTicks()
        var memory = history.search ?? SearchMemory()
        memory.whole = whole
        if whole { memory.cloud = nil }         // thousands of downloads need a tick of their own
        guard keep(memory) else { return }
        search?.whole = whole
        search?.fromCloud = memory.cloud == true
        startSearch()
    }

    func searchCloud(_ on: Bool) {
        guard search?.isOn == true, search?.fromCloud != on, stage == .preview, !exporting else { return }
        rememberTicks()
        var memory = history.search ?? SearchMemory()
        memory.cloud = on ? true : nil
        guard keep(memory) else { return }
        search?.fromCloud = on
        startSearch()
    }

    private func startSearch() {
        let work = searching
        work.stop()
        guard var shown = search, let client = work.client, let source, let store, let album else { return }
        let run = UUID(), archived = policy.includesArchived, read = work.read
        let excluded = reviewChoices?.exclusions ?? []
        let shots = (shown.whole ? work.all : work.days).filter { !excluded.contains(.photo($0)) }
        let cloud = shown.fromCloud ? CloudCopies() : nil
        let people = policy.lookFor(in: library, album: album)
        work.run = run
        (work.answers, work.missed) = ([:], [:])
        shown.sure = []
        shown.omittedSure = []
        shown.state = .looking
        shown.progress = .init(all: shots.count)
        (shown.unsure, shown.chosen, shown.open) = ([], [], false)
        search = shown
        // One line of news after the other, in the order in which they came.
        let (news, tell) = AsyncStream.makeStream(of: SearchNews.self)
        guard var look = FamilyLook(client: client, album: album, people: people, list: store.looks,
                                    read: { try await read(source, $0, archived, cloud) }, update: { tell.yield(.progress($0)) }) else { search = nil; return }
        if cloud != nil { look.readers = CloudCopies.atOnce }
        look.noted = { tell.yield(.answers($0)) }
        look.missed = { tell.yield(.missed($0, $1)) }
        let pass = look
        work.task = Task {
            let search = Task.detached(priority: .utility) {
                defer { tell.finish() }
                do {
                    let result = try await pass.pass(shots)
                    tell.yield(.end(result.end, broken: result.error != nil))
                } catch { tell.yield(.end(.finished, broken: true)) }
            }
            await withTaskCancellationHandler {
                for await one in news where work.run == run { hear(one, shots) }
            } onCancel: { search.cancel() }
        }
    }

    private func hear(_ news: SearchNews, _ shots: [Shot]) {
        guard var shown = search else { return }
        switch news {
        case let .progress(progress):
            shown.progress = progress
            if shown.isRunning { shown.state = progress.waits ? .waiting : .looking }
        case let .answers(new):
            searching.answers.merge(new) { $1 }
            let sure = Set(new.filter { $0.value == .family }.keys)
            shown.sure.formUnion(sure)
            shown.omittedSure.formUnion(sure.filter { !included(.init(kind: .photo, id: $0, revision: nil)) })
            let more = Set(new.filter { $0.value == .unsure }.keys)
            if !more.isEmpty {
                shown.unsure += shots.lazy.map(\.id).filter(more.contains)
                shown.chosen.formUnion(more.intersection(history.search?.ticked ?? []).filter { included(.init(kind: .photo, id: $0, revision: nil)) })
            }
        case let .missed(id, before): searching.missed[id] = before
        case let .end(end, broken):
            switch end {
            case _ where broken: shown.state = .silent
            case .finished:
                shown.state = .finished
                // The whole library is done and nothing waits for Send, so Send does not have to write that down.
                if shown.whole, shown.unsure.isEmpty, !searching.answers.values.contains(.family) { _ = keep(remembered(shots, whole: true)) }
            case .learning: shown = FamilySearch(state: .learning)
            case let .tomorrow(date): shown.state = .tomorrow(date)
            case .broken: shown.state = .broken
            }
        }
        if shown != search { search = shown }
    }

    /// Where the next search goes on, after what this one has answered.
    private func remembered(_ shots: [Shot], whole: Bool) -> SearchMemory {
        var memory = history.search ?? SearchMemory()
        memory.began(whole: whole, open: shots.filter { searching.answers[$0.id] == nil }, days: Set(searching.days.map(\.id)), missed: searching.missed)
        return memory
    }

    /// Ticked before, and this search has not come to them yet.
    private var ticksToCome: Set<String> { (history.search?.ticked ?? []).filter { searching.answers[$0] == nil } }

    /// Rules, Start over or another look at the album must not take the ticks away.
    func rememberTicks() {
        guard let shown = search, shown.isOn, !exporting, store != nil else { return }
        var memory = history.search ?? SearchMemory()
        let later = ticksToCome
        let ticked = shown.chosen.union(later)
        memory.ticked = ticked.isEmpty ? nil : ticked
        if memory != history.search { _ = keep(memory) }
    }

    /// The preview was left, or something else was chosen.
    func endSearch() {
        rememberTicks()
        searching.stop()
        searching.client = nil
        (searching.days, searching.all, searching.answers, searching.missed) = ([], [], [:], [:])
        if search != nil { search = nil }
        if searchUnanswered { searchUnanswered = false }
    }

    /// What an earlier import found and could not send goes with the next one, as long as the same people are chosen.
    func keepFound() {
        guard !history.unfinished, let found = policy.found else { return }
        let old = history.policy, same = old.found == found && old.rules == policy.rules && old.minimum == policy.minimum && old.aliases == policy.aliases
        let left = same && history.sendsFor != nil ? found.intersection(history.unsent(library.shots).map(\.id)) : []
        policy.found = left.isEmpty ? nil : left
    }

    /// Send was pressed. What was found so far goes with this import, and the history remembers where the next search goes on.
    /// Returns the photos that were not on this Mac. Throws when this cannot be written down: then nothing is sent.
    func takeFound() throws -> [Shot] {
        guard let shown = search, shown.isOn, !exporting else { endSearch(); return [] }
        let work = searching, shots = shown.whole ? work.all : work.days
        work.stop()
        let family = shown.sure.subtracting(shown.omittedSure).union(shown.chosen).filter {
            included(.init(kind: .photo, id: $0, revision: nil)) &&
                (work.answers[$0] == .family || work.answers[$0] == .unsure)
        }
        let missed = shots.filter { work.answers[$0.id] == nil && work.missed[$0.id] != nil }
        var memory = remembered(shots, whole: shown.whole)
        let later = ticksToCome.intersection(work.all.map(\.id))
        memory.ticked = later.isEmpty ? nil : later         // the others go now
        var settings = policy, next = history
        settings.found = family.isEmpty ? policy.found : family.union(policy.found ?? [])
        policy = settings               // knows whether the album applies the rule about two people
        next.search = memory
        next.policy = policy
        try store?.save(next)
        history = next
        search = nil
        endSearch()
        return missed
    }
}

private enum SearchNews: Sendable {
    case progress(FamilyLook.Progress), answers([String: LookAnswer]), missed(String, Int), end(FamilyLook.End, broken: Bool)
}
