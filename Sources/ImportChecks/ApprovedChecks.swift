import AlbumCore
import Foundation

/// Photos goes on while a preview is open. Send takes what was approved and is still there, and never more.
func checkApproved() throws {
    let day = Date(timeIntervalSince1970: 1_700_000_000)
    func shot(_ id: String, _ cards: Set<String>) -> Shot {
        var shot = Shot(id: id, cards: cards)
        (shot.date, shot.revision, shot.nameless) = (day, day, cards.isEmpty)
        return shot
    }
    let mia = Person(id: "a", name: "Mia"), alex = Person(id: "b", name: "Alex"), group = Person(id: "g", name: "Unnamed group", unnamed: true)
    var policy = Policy()
    policy.rules = ["a": .include, "b": .exclude]
    policy.found = ["ticked"]
    let approved = [shot("one", ["a"]), shot("two", ["a"]), shot("three", ["a"]), shot("four", ["a"]), shot("ticked", [])]
    let people = [mia, alex]
    precondition(policy.plan(Catalog(people: people, shots: approved)).ready.count == 5)

    // Nothing has changed.
    var now = try ApprovedPhotos(approved, people: people, policy: policy, now: Catalog(people: people, shots: approved))
    precondition(now.shots == approved && now.gone == 0)

    // The usual case: a new photo came from the phone and Photos found a new face. Everything approved goes, the new photo waits.
    let new = shot("new", ["a"])
    now = try ApprovedPhotos(approved, people: people, policy: policy, now: Catalog(people: people + [group], shots: [new] + approved))
    precondition(now.shots == approved && now.gone == 0, "A new photo must not stop the import, and must not go unseen")

    // One was deleted, one was hidden, somebody who is kept out was named on the third, and the fourth was edited.
    var hidden = approved[1], edited = approved[3]
    hidden.hidden = true
    edited.revision = day.addingTimeInterval(60)
    now = try ApprovedPhotos(approved, people: people, policy: policy,
                             now: Catalog(people: people, shots: [hidden, shot("three", ["a", "b"]), edited, approved[4]]))
    precondition(now.shots == [edited, approved[4]] && now.gone == 3, "Keep out counts until the last moment")

    // What the search for pets saw holds for the same edit only.
    var seen = approved[0]
    seen.animal = true
    var again = seen
    again.animal = nil
    now = try ApprovedPhotos([seen], people: people, policy: policy, now: Catalog(people: people, shots: [again]))
    precondition(now.shots == [seen])
    again.revision = day.addingTimeInterval(60)
    now = try ApprovedPhotos([seen], people: people, policy: policy, now: Catalog(people: people, shots: [again]))
    precondition(now.shots == [again])

    // A person of the rules is another one, or is gone. Then the rules may mean somebody else, and nothing goes.
    for other in [[Person(id: "a", name: "Taylor"), alex], [mia], [mia, Person(id: "b", name: "Robin")]] {
        do {
            _ = try ApprovedPhotos(approved, people: people, policy: policy, now: Catalog(people: other, shots: approved))
            preconditionFailure("The rules no longer fit")
        } catch ImportProblem.peopleChanged {}
    }
    print("Send goes on with the approved photos after Photos has changed")
}
