import AlbumCore
import Foundation

func checkTakeout(_ root: URL) throws {
    let source = root.appendingPathComponent("Fixtures/Takeout.json")
    let fixture = try JSONSerialization.jsonObject(with: Data(contentsOf: source)) as! Dict
    let zone = TimeZone(identifier: fixture["zone"] as! String)!
    let photos = fixture["photos"] as! [Dict]
    let paths = photos.map { $0["path"] as! String }
    var entries: [Takeout.Sidecar] = []
    for row in fixture["sidecars"] as! [Dict] {
        let data = try (row["raw"] as? String).map { Data($0.utf8) }
            ?? JSONSerialization.data(withJSONObject: row["json"]!)
        entries.append(.init(path: row["path"] as! String, bytes: data))
    }
    let index = Takeout(paths: paths, sidecars: entries)
    var counts = ["photos": photos.count, "uniqueBytes": Set(photos.map { $0["bytesKey"] as! String }).count]
    for (n, row) in photos.enumerated() {
        let expected = row["expected"] as! Dict
        let actual = index.match(paths[n])
        precondition(actual.match == expected["match"] as? String, "Takeout match at row \(n)")
        precondition(actual.people == expected["people"] as! [String])
        precondition(actual.trashed == expected["trashed"] as? Bool)
        precondition(actual.archived == expected["archived"] as? Bool)
        precondition(actual.favorite == expected["favorite"] as? Bool)
        precondition(actual.day(in: zone) == expected["day"] as? String)
        counts[actual.match, default: 0] += 1
    }
    precondition(counts == fixture["counts"] as! [String:Int])
    let bad = Takeout.Sidecar(path: "a.jpg.json", bytes: Data(repeating: 0, count: 2_097_153))
    precondition(Takeout(paths:["a.jpg"], sidecars:[bad]).match("a.jpg").match == "invalid")
    let duplicate = Takeout(paths: paths, sidecars: entries + [entries[0]])
    precondition(duplicate.match(paths[0]).match == "ambiguous")
    print("Takeout shared fixture, optional flags, local date and ambiguity checks passed")
}
