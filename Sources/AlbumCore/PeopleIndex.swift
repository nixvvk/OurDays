import CoreGraphics
import Foundation
import SQLite3

public enum ImportProblem: LocalizedError {
    case unavailable, unsupported, access, mismatch, changed, noNames, noImage, unsafeFolder, notLocal
    /// One photo or video was edited, hidden or deleted in Photos after it was read. It waits for the next import, the others go on.
    case itemChanged
    /// Somebody of the rules was renamed, merged or removed in Photos.
    case peopleChanged
    public var errorDescription: String? {
        if Locale.preferredLanguages.first?.hasPrefix("uk") == true {
            switch self {
            case .unavailable: return "Не вдалося прочитати медіатеку. Перевірте доступ і закрийте Фото."
            case .unsupported: return "Індекс людей неповний або має непідтримуваний формат."
            case .access: return "Потрібен повний доступ до Фото. Перевірте Системні параметри → Приватність і безпека → Фото."
            case .mismatch: return "Виберіть активну системну медіатеку та дочекайтеся завершення індексації у Фото."
            case .itemChanged: return "Цей файл змінено у Фото. Його можна надіслати наступного разу."
            case .peopleChanged: return "У Фото перейменовано, об’єднано або прибрано людину, яку ви вибрали або виключили. Тому решту не надіслано. Натисніть «Прочитати Фото ще раз»: програма покаже, що змінилося."
            default: break
            }
        }
        switch self {
        case .itemChanged: return "This file was changed in Photos. It can go with the next import."
        case .peopleChanged: return "Somebody you chose or keep out was renamed, merged or removed in Photos, so the rest was not sent. Press “Read Photos again”: the app shows what changed."
        case .unavailable: return "Could not read the selected Photos library. Check access, close Photos and retry."
        case .unsupported: return "This People index is incomplete or has an unsupported layout. Import has stopped."
        case .access: return "Full Photos access is required. Check Privacy & Security → Photos in System Settings, or use the demo."
        case .mismatch:
            return Locale.preferredLanguages.first?.hasPrefix("uk") == true
                ? "Не вдалося зіставити медіатеку з даними про людей. Виберіть системну медіатеку й дочекайтеся завершення обробки у програмі «Фотографії»."
                : "The People index doesn’t match this library closely enough. Choose the System Photo Library and let Photos finish indexing."
        case .changed: return "Your selection or People cards changed. Refresh the library and review the preview again."
        case .noNames: return "No named people found in visible still photos. Name people in Photos, then try again."
        case .notLocal: return "This photo is not on this Mac."
        case .noImage: return "The current image could not be decoded."
        case .unsafeFolder: return "Choose a private destination outside any Photos library."
        }
    }
}

/// PhotoKit provides image access. This optional, unsupported schema bridge
/// reads the People associations for the library explicitly chosen by the user.
public struct PeopleIndex {
    public struct Region: Hashable, Sendable {
        public let x, y, size: Double
        public func crop(width: Int, height: Int) -> CGRect {
            let w = Double(width), h = Double(height)
            let side = size * max(w, h) * 1.3
            let left: Double = x * w - side * 0.5
            let top: Double = (1.0 - y) * h - side * 0.5
            let rect = CGRect(x: left, y: top, width: side, height: side)
            let bounds = CGRect(x: 0.0, y: 0.0, width: w, height: h)
            return rect.integral.intersection(bounds)
        }
    }
    public var groups = Set<String>()
    public var regions = [String: [String: Region]]()
    public var pets = Set<String>()
    public var assets = Set<String>()
    public private(set) var savedNames = [String: String]()
    public var names = [String: String]()
    public var membership = [String: Set<String>]()
    public var unnamed = Set<String>()

    // Keep named positions separate from unnamed preview crops. A second,
    // conflicting observation must never win just because SQLite returned it last.
    private enum Observation: Equatable {
        case single(Region), ambiguous
    }
    private var named = [String: [String: Observation]]()

    /// Only keep a named observation for a requested asset UUID and card ID.
    public static func read(database: URL, namedCards: [String: Set<String>] = [:],
                            savedCards: Set<String> = []) throws -> PeopleIndex {
        var handle: OpaquePointer?
        let status = sqlite3_open_v2(database.path, &handle, SQLITE_OPEN_READONLY, nil)
        defer { if let handle { sqlite3_close(handle) } }
        guard status == SQLITE_OK, let db = handle, sqlite3_db_readonly(db, "main") == 1
        else { throw ImportProblem.unavailable }
        sqlite3_busy_timeout(db, 1500)
        guard sqlite3_exec(db, "PRAGMA query_only=ON; PRAGMA trusted_schema=OFF; BEGIN", nil, nil, nil) == SQLITE_OK
        else { throw ImportProblem.unavailable }

        func rows(_ sql: String, visit: (OpaquePointer) throws -> Void) throws {
            var raw: OpaquePointer?
            guard sqlite3_prepare_v2(db, sql, -1, &raw, nil) == SQLITE_OK, let stmt = raw
            else { throw ImportProblem.unsupported }
            defer { sqlite3_finalize(stmt) }
            while true {
                try Task.checkCancellation()
                let code = sqlite3_step(stmt)
                if code == SQLITE_DONE { return }
                guard code == SQLITE_ROW else { throw ImportProblem.unavailable }
                try visit(stmt)
            }
        }
        func value(_ stmt: OpaquePointer, _ column: Int32) -> String {
            guard let ptr = sqlite3_column_text(stmt, column) else { return "" }
            return String(cString: ptr).trimmingCharacters(in: .whitespacesAndNewlines)
        }
        func position(_ row: OpaquePointer) -> Region? {
            for column in Int32(7)...9 {
                let type = sqlite3_column_type(row, column)
                guard type == SQLITE_FLOAT || type == SQLITE_INTEGER else { return nil }
            }
            let x = sqlite3_column_double(row, 7), y = sqlite3_column_double(row, 8)
            let size = sqlite3_column_double(row, 9)
            guard (0...1).contains(x), (0...1).contains(y), size > 0, size <= 1 else { return nil }
            return Region(x: x, y: y, size: size)
        }
        var columns = Set<String>()
        try rows("PRAGMA table_info(ZDETECTEDFACE)") { columns.insert(value($0, 1)) }
        let keys = [("ZASSETFORFACE", "ZPERSONFORFACE"), ("ZASSET", "ZPERSON")].filter {
            columns.contains($0.0) && columns.contains($0.1)
        }
        guard keys.count == 1, let (asset, person) = keys.first else { throw ImportProblem.unsupported }
        let detection = columns.contains("ZDETECTIONTYPE") ? "f.ZDETECTIONTYPE" : "NULL"
        let region = columns.isSuperset(of: ["ZCENTERX", "ZCENTERY", "ZSIZE"])
            ? "f.ZCENTERX, f.ZCENTERY, f.ZSIZE" : "NULL, NULL, NULL"
        let query = """
        SELECT a.ZUUID, f.\(person), p.Z_PK, p.ZPERSONUUID, p.ZFULLNAME, p.ZDISPLAYNAME, \(detection), \(region)
        FROM ZDETECTEDFACE f JOIN ZASSET a ON a.Z_PK=f.\(asset)
        LEFT JOIN ZPERSON p ON p.Z_PK=f.\(person)
        """
        var result = PeopleIndex()
        try rows("SELECT ZUUID FROM ZASSET") { result.assets.insert(value($0, 0).uppercased()) }
        try rows(query) { row in
            let key = value(row, 0).uppercased()
            guard !key.isEmpty else { throw ImportProblem.unsupported }
            if sqlite3_column_int64(row, 1) > 0 && sqlite3_column_type(row, 2) == SQLITE_NULL {
                throw ImportProblem.unsupported
            }
            let personID = value(row, 3)
            let full = value(row, 4)
            let name = full.isEmpty ? value(row, 5) : full
            if name.isEmpty {
                result.unnamed.insert(key)
                guard !personID.isEmpty else { return }
                result.groups.insert(personID)
                result.membership[key, default: []].insert(personID)
                if [3, 4].contains(sqlite3_column_int(row, 6)) { result.pets.insert(personID) }
                if let region = position(row) {
                    result.regions[key, default: [:]][personID] = region
                }
            } else {
                guard !personID.isEmpty, result.names[personID].map({ $0 == name }) ?? true
                else { throw ImportProblem.unsupported }
                if [3, 4].contains(sqlite3_column_int(row, 6)) { result.pets.insert(personID) }
                result.names[personID] = name
                result.membership[key, default: []].insert(personID)
                if namedCards[key]?.contains(personID) == true, !result.pets.contains(personID) {
                    let observation = position(row).map(Observation.single) ?? .ambiguous
                    let previous = result.named[key]?[personID]
                    result.named[key, default: [:]][personID] =
                        previous == nil || previous == observation ? observation : .ambiguous
                }
            }
        }
        guard result.groups.isDisjoint(with: result.names.keys) else { throw ImportProblem.unsupported }
        // Old app builds had no display labels. A card can still exist in
        // Photos after its last indexed face goes away. Never add it to the
        // available cards, even when its old name can be recovered.
        let missing = savedCards.subtracting(result.names.keys).subtracting(result.groups)
        if !missing.isEmpty {
            var seen = Set<String>()
            try rows("SELECT ZPERSONUUID, ZFULLNAME, ZDISPLAYNAME FROM ZPERSON") { row in
                let id = value(row, 0)
                guard missing.contains(id) else { return }
                let full = value(row, 1)
                let label = full.isEmpty ? value(row, 2) : full
                result.savedNames[id] = seen.insert(id).inserted && !label.isEmpty ? label : nil
            }
        }
        return result
    }

    /// Original Photos coordinates, keyed by approved album member ID. No
    /// thumbnail padding, orientation conversion, encoding or persistence here.
    public func memberPositions(for shot: Shot, policy: Policy, album: AlbumInfo) -> [String: Region] {
        let key = shot.id.prefix(while: { $0 != "/" }).uppercased()
        guard let observations = named[key], membership[key] == shot.cards,
              shot.revision != nil, policy.conflicts.isEmpty, policy.evaluate(shot) == .ready else { return [:] }
        let cards = policy.selectedCards(in: shot)
        let mapped = cards.compactMap { policy.aliases[$0] }
        guard mapped.count == cards.count else { return [:] }
        let memberCounts = Dictionary(grouping: mapped, by: { $0 })
        let regionCounts = Dictionary(grouping: observations.values.compactMap { observation -> Region? in
            guard case let .single(region) = observation else { return nil }
            return region
        }, by: { $0 })
        var result = [String: Region]()
        for card in cards {
            guard !pets.contains(card), !shot.petCards.contains(card),
                  case let .single(region)? = observations[card],
                  let member = policy.aliases[card],
                  album.members.contains(where: { $0.id == member && $0.kind == "person" }),
                  memberCounts[member]?.count == 1, regionCounts[region]?.count == 1 else { continue }
            result[member] = region
        }
        return result
    }
}
