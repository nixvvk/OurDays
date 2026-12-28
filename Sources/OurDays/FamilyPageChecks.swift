#if WIZARD_CHECKS
import AlbumCore
import Foundation

extension WizardChecks {
    @MainActor static func checkFamilyPage(_ root: URL) async throws {
        func info(_ members: String) throws -> AlbumInfo {
            try JSONDecoder().decode(AlbumInfo.self, from: Data(#"{"contract":2,"members":[\#(members)],"album":"Example","albumId":"one","generation":1,"suggestMembers":true}"#.utf8))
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
        edits.apply(.family, to: [common, other, pet], in: w)
        precondition(w.requested.count == 3 && w.group(for: pet) == "pets" && w.policy.rules[rare.id] == nil)
        edits.apply(.relative, to: [rare], in: w)
        precondition(w.group(for: rare) == "relatives" && edits.blocked(w) != nil)
        precondition(edits.next(w) == .send)
        edits.sent = Dictionary(uniqueKeysWithValues: w.requested.map { ($0.id, w.group(for: $0)) })
        precondition(edits.next(w) == .refresh)
        let approved = try info(#"{"id":"person","name":"Person 7","kind":"person","aliases":["Person 3"]}"#)
        var policy = w.policy
        w.matchCards(in: approved, policy: &policy)
        w.policy = policy
        w.album = approved
        precondition(edits.next(w) == .match(w.unlinked[0].name))
        edits.apply(.later, to: [pet], in: w, individual: true)
        precondition(edits.next(w) == .match(rare.name))
        edits.apply(.family, to: [pet], in: w, individual: true)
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
        w.policy.requestAllUndecided(w.undecided)
        precondition(w.suggestionLimit != nil)
        edits.search = "Person 55"
        precondition(edits.cards(w) == [rare])
        edits.apply(.later, to: cards + [pet], in: w)
        precondition(w.policy.included.isEmpty && w.requested.isEmpty && w.policy.blocked.count == 2)
        edits.apply(.family, to: [rare], in: w, individual: true)
        w.policy.media = .photos
        w.leavePeople()
        await w.checkSelection()
        precondition(w.stage == .preview && !w.guidedCheck && w.videoCheck == nil && !w.maySearchDuringCheck)
        print("Photo-only check without a code opens preview directly")
        print("Family page passed large list, partial approval, aliases, Keep out and approval limits")
    }
}
#endif
