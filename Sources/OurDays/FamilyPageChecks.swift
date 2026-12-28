#if WIZARD_CHECKS
import AlbumCore
import Foundation

extension WizardChecks {
    @MainActor static func checkFamilyPage(_ root: URL) async throws {
        func info(_ members: String, id: String = "one") throws -> AlbumInfo {
            try JSONDecoder().decode(AlbumInfo.self, from: Data(#"{"contract":2,"members":[\#(members)],"album":"Example","albumId":"\#(id)","generation":1,"suggestMembers":true}"#.utf8))
        }
        let (w, edits) = (Wizard(), FamilyChoices())
        let cards = (0..<56).map { Person(id: "c\($0)", name: "Person \($0)") }
        let common = cards[7], rare = cards[55], other = cards[3]
        let pet = Person(id: "p", name: "Sky", pet: true)
        let unnamed = Person(id: "unknown", name: "", unnamed: true)
        w.source = SourceLibrary(package: root.appendingPathComponent("Example.photoslibrary"))
        w.address = "http://127.0.0.1:8770/"
        let empty = try info("")
        try w.history.connect(w.address, album: empty)
        w.album = empty
        w.acceptScan(Catalog(people: cards + [pet, unnamed],
                             shots: [Shot(id: "a", cards: [common.id]), Shot(id: "b", cards: [common.id, other.id])]))
        let sorted = edits.cards(w)
        precondition(sorted.count == 57 && sorted.first == common && sorted[1] == other)
        precondition(FamilyRow.initials("Sky Example") == "SE" && FamilyRow.initials("") == "?")
        precondition(w.policy.included.isEmpty && w.canSuggest)
        edits.includeAll([common, other], in: w)
        precondition(w.requested.isEmpty && edits.next(w) == .group)
        edits.apply(.family, to: [common, other, pet], in: w)
        precondition(w.requested.count == 3 && w.group(for: pet) == "pets" && w.policy.rules[rare.id] == nil)
        edits.apply(.relative, to: [rare], in: w)
        precondition(w.group(for: rare) == "relatives" && edits.blocked(w) != nil)
        precondition(edits.next(w) == .send)
        func submit(_ album: AlbumInfo) {
            w.rememberSubmission(Dictionary(uniqueKeysWithValues: w.requested.map { ($0, w.group(for: $0)) }), to: album)
        }
        submit(empty)
        w.album = nil
        w.album = empty
        precondition(FamilyChoices().next(w) == .refresh)
        w.album = try info("", id: "another")
        w.album = empty
        precondition(w.sentNames.isEmpty && edits.next(w) == .send)
        submit(empty)
        precondition(edits.next(w) == .refresh)
        let approved = try info(#"{"id":"person","name":"Person 7","kind":"person","aliases":["Person 3"]}"#)
        var policy = w.policy
        w.matchCards(in: approved, policy: &policy)
        w.policy = policy
        w.album = approved
        precondition(edits.next(w) == .match(w.unlinked[0].name))
        edits.apply(.later, to: [pet], in: w, individual: true)
        precondition(edits.next(w) == .match(rare.name))
        submit(approved)
        precondition(w.sentNames.count == 1 && w.sentNames[rare] == "relatives" && edits.next(w) == .refresh)
        let complete = try info(#"{"id":"person","name":"Person 7","kind":"person","aliases":["Person 3"]},{"id":"last","name":"Person 55","kind":"person","aliases":[]}"#)
        var finished = w.policy
        w.matchCards(in: complete, policy: &finished)
        let partial = w.policy
        w.policy = finished
        w.album = complete
        precondition(w.unlinked.isEmpty && edits.next(w) == nil)
        w.policy = partial
        w.album = approved
        edits.apply(.family, to: [pet], in: w, individual: true)
        precondition(edits.next(w) == .send)
        precondition(edits.isMatched(common, in: w) && edits.isMatched(other, in: w))
        precondition(w.policy.aliases[other.id] == "person" && w.requested.count == 2)
        precondition(w.group(for: rare) == "relatives")
        edits.apply(.exclude, to: [common], in: w, individual: true)
        precondition(w.policy.conflicts == [common.id, other.id] && edits.blocked(w) != nil)
        precondition(w.plan.ready.isEmpty)
        edits.apply(.family, to: [common, other], in: w)
        precondition(w.policy.blocked.contains(common.id))
        edits.apply(.exclude, to: [other], in: w, individual: true)
        precondition(w.policy.conflicts.isEmpty)
        edits.includeAll(sorted, in: w)
        precondition(w.policy.blocked == [common.id, other.id] && !w.policy.included.contains(unnamed.id))
        precondition(edits.next(w) == .limit)
        w.policy.requestAllUndecided(w.undecided)
        precondition(w.suggestionLimit != nil && edits.next(w) == .limit)
        edits.search = "Person 55"
        precondition(edits.cards(w) == [rare])
        edits.apply(.later, to: cards + [pet], in: w)
        precondition(w.policy.included.isEmpty && w.requested.isEmpty && w.policy.blocked.count == 2)
        edits.apply(.family, to: [rare], in: w, individual: true)
        w.policy.media = .photos
        w.leavePeople()
        await w.checkSelection()
        precondition(w.stage == .preview && !w.guidedCheck && w.videoCheck == nil && !w.maySearchDuringCheck)
        w.source = SourceLibrary(package: root.appendingPathComponent("Other.photoslibrary"))
        precondition(w.sentNames.isEmpty)
        print("Family passed Back, partial, replaced and approved lists, destination changes and Include all hints")
        print("Photo-only check without a code opens preview directly")
        print("Family page passed large list, partial approval, aliases, Keep out and approval limits")
    }
}
#endif
