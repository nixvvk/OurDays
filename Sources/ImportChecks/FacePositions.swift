import AlbumCore
import Foundation
import SQLite3

// A card UUID identifies a specific Photos person even when names coincide.
func checkFacePositions(in folder: URL, album: AlbumInfo, suffix: String) throws {
    let url = folder.appendingPathComponent("positions-\(suffix).sqlite")
    var db: OpaquePointer?
    precondition(sqlite3_open(url.path, &db) == SQLITE_OK)
    let sql = """
    CREATE TABLE ZASSET(Z_PK INTEGER PRIMARY KEY,ZUUID);
    CREATE TABLE ZPERSON(Z_PK INTEGER PRIMARY KEY,ZPERSONUUID,ZFULLNAME,ZDISPLAYNAME);
    CREATE TABLE ZDETECTEDFACE(ZASSET\(suffix),ZPERSON\(suffix),ZDETECTIONTYPE,ZCENTERX,ZCENTERY,ZSIZE);
    INSERT INTO ZPERSON VALUES(1,'first','Alex',NULL),(2,'second',NULL,'Alex'),
      (3,'pet','Pip',NULL),(4,'unknown',NULL,NULL);
    INSERT INTO ZASSET VALUES(1,'pair'),(2,'conflict'),(3,'collision'),(4,'missing'),
      (5,'text'),(6,'outside'),(7,'zero'),(8,'mixed'),(9,'unselected');
    INSERT INTO ZDETECTEDFACE VALUES
      (1,1,1,0.2,0.7,0.1),(1,1,1,0.2,0.7,0.1),(1,2,1,0.8,0.4,0.12),
      (2,1,1,0.2,0.7,0.1),(2,1,1,0.4,0.7,0.1),(2,1,1,0.2,0.7,0.1),
      (3,1,1,0.2,0.7,0.1),(3,2,1,0.2,0.7,0.1),
      (4,1,1,NULL,0.7,0.1),(5,1,1,'bad',0.7,0.1),
      (6,1,1,0.2,-0.1,0.1),(7,1,1,0.2,0.7,0),
      (8,1,1,0.2,0.7,0.1),(8,3,3,0.5,0.3,0.1),(8,4,1,0.8,0.4,0.1),
      (9,1,1,0.2,0.7,0.1);
    """
    precondition(sqlite3_exec(db, sql, nil, nil, nil) == SQLITE_OK)
    sqlite3_close(db)
    let original = try Data(contentsOf: url)
    var policy = Policy()
    policy.aliases = ["first":"a", "second":"b", "pet":"p", "unknown":"b"]
    for card in policy.aliases.keys { policy.rules[card] = .include }
    let plain = try PeopleIndex.read(database: url)
    var requests = plain.membership
    requests.removeValue(forKey: "UNSELECTED")
    let index = try PeopleIndex.read(database: url, namedCards: requests)
    let after = try Data(contentsOf: url)
    precondition(original == after && plain.membership == index.membership)
    precondition(index.regions["PAIR"] == nil && index.regions["MIXED"]?["unknown"] != nil)

    func image(_ id: String) -> Shot {
        var shot = Shot(id: id + "/L0/001", cards: index.membership[id.uppercased()]!)
        shot.revision = Date(timeIntervalSince1970: 100)
        shot.petCards = shot.cards.intersection(index.pets)
        return shot
    }
    func positions(_ shot: Shot) -> [String: PeopleIndex.Region] {
        index.memberPositions(for: shot, policy: policy, album: album)
    }
    let pair = image("pair")
    precondition(plain.memberPositions(for: pair, policy: policy, album: album).isEmpty)
    let two = positions(pair)
    precondition(two.count == 2 && two["a"]?.x == 0.2 && two["a"]?.y == 0.7)
    let upright = UprightPosition(photos: two["a"]!)
    precondition(upright.x == 0.2 && abs(upright.y - 0.3) < 1e-10 && upright.size == 0.1)
    precondition(two["a"]?.size == 0.1 && two["b"]?.x == 0.8)
    precondition(Set(positions(image("mixed")).keys) == ["a"])
    for id in ["conflict", "collision", "missing", "text", "outside", "zero", "unselected"] {
        precondition(positions(image(id)).isEmpty)
    }
    for flag in [\Shot.hidden, \Shot.known, \Shot.screenshot, \Shot.needsReview, \Shot.rejected] {
        var skipped = pair
        skipped[keyPath: flag] = true
        precondition(positions(skipped).isEmpty)
    }
    var stale = pair
    stale.cards.remove("second")
    precondition(positions(stale).isEmpty)
    policy.rules["second"] = .exclude
    precondition(positions(pair).isEmpty)
    policy.rules["second"] = .neutral
    precondition(Set(positions(pair).keys) == ["a"])
    policy.rules["second"] = .include
    policy.aliases["second"] = "a"
    precondition(positions(pair).isEmpty)
    policy.aliases["second"] = "p"
    precondition(Set(positions(pair).keys) == ["a"])
    policy.aliases["second"] = nil
    precondition(positions(pair).isEmpty)
}
