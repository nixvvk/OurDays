import Foundation
import SQLite3

/// Read-only video metadata from Apple's `Photos.sqlite`: which app saved each video and whether Photos recorded any
/// human face in it. Both stay on this Mac and are never sent to the album.
/// Missing tables or columns in another macOS version degrade cleanly instead of stopping video import.
public struct PhotosVideoInfo: Equatable, Sendable {
    /// Uppercased `ZASSET.ZUUID` -> app display name from Photos (`ZIMPORTEDBYDISPLAYNAME` or `ZIMPORTEDBYBUNDLEIDENTIFIER`).
    public let apps: [String: String]
    /// Uppercased `ZASSET.ZUUID`s for which Photos recorded at least one non-pet face in `ZDETECTEDFACE`.
    public let withPeople: Set<String>
    /// True when `ZADDITIONALASSETATTRIBUTES` exposed at least one source-app column in this database.
    public let hasAppColumns: Bool
    /// True when `ZDETECTEDFACE` had the expected join columns in this database.
    public let hasPeopleTable: Bool

    public static let empty = PhotosVideoInfo(apps: [:], withPeople: [], hasAppColumns: false, hasPeopleTable: false)

    /// Uppercased UUID prefix before `/L0/001`, matching `PeopleIndex` and `AppleVideos.checkLibrary`.
    public static func uuidKey(_ sourceID: String) -> String {
        String(sourceID.prefix(while: { $0 != "/" })).uppercased()
    }

    public func app(for sourceID: String) -> String? {
        apps[Self.uuidKey(sourceID)]
    }

    public func hasPerson(in sourceID: String) -> Bool {
        withPeople.contains(Self.uuidKey(sourceID))
    }

    /// Reads source-app metadata and video face marks for `ids` from a read-only `Photos.sqlite`.
    public static func read(database: URL, ids: [String]) throws -> PhotosVideoInfo {
        let keys = Array(Set(ids.map(uuidKey).filter { !$0.isEmpty })).sorted()
        guard !keys.isEmpty else { return .empty }
        var handle: OpaquePointer?
        let status = sqlite3_open_v2(database.path, &handle, SQLITE_OPEN_READONLY, nil)
        defer { if let handle { sqlite3_close(handle) } }
        guard status == SQLITE_OK, let db = handle, sqlite3_db_readonly(db, "main") == 1
        else { throw ImportProblem.unavailable }
        sqlite3_busy_timeout(db, 1500)
        guard sqlite3_exec(db, "PRAGMA query_only=ON; PRAGMA trusted_schema=OFF; BEGIN", nil, nil, nil) == SQLITE_OK
        else { throw ImportProblem.unavailable }

        func text(_ stmt: OpaquePointer, _ column: Int32) -> String? {
            guard sqlite3_column_type(stmt, column) != SQLITE_NULL,
                  let ptr = sqlite3_column_text(stmt, column) else { return nil }
            return String(cString: ptr)
        }

        func tableColumns(_ table: String) -> Set<String> {
            var stmt: OpaquePointer?
            guard sqlite3_prepare_v2(db, "PRAGMA table_info(\(table))", -1, &stmt, nil) == SQLITE_OK, let stmt
            else { return [] }
            defer { sqlite3_finalize(stmt) }
            var cols = Set<String>()
            while sqlite3_step(stmt) == SQLITE_ROW {
                if let name = text(stmt, 1), !name.isEmpty { cols.insert(name.uppercased()) }
            }
            return cols
        }

        let assetCols = tableColumns("ZASSET")
        guard assetCols.contains("Z_PK"), assetCols.contains("ZUUID") else { return .empty }

        // 1. Source app from ZADDITIONALASSETATTRIBUTES (optional across macOS versions).
        var apps = [String: String]()
        var hasAppColumns = false
        let attrCols = tableColumns("ZADDITIONALASSETATTRIBUTES")
        let hasDisplay = attrCols.contains("ZIMPORTEDBYDISPLAYNAME")
        let hasBundle = attrCols.contains("ZIMPORTEDBYBUNDLEIDENTIFIER")
        let attrJoin: String? = attrCols.contains("ZASSET")
            ? "JOIN ZADDITIONALASSETATTRIBUTES attr ON attr.ZASSET = a.Z_PK"
            : (assetCols.contains("ZADDITIONALATTRIBUTES") && attrCols.contains("Z_PK")
                ? "JOIN ZADDITIONALASSETATTRIBUTES attr ON attr.Z_PK = a.ZADDITIONALATTRIBUTES"
                : nil)
        if let attrJoin, hasDisplay || hasBundle {
            hasAppColumns = true
            let displayExpr = hasDisplay ? "attr.ZIMPORTEDBYDISPLAYNAME" : "NULL"
            let bundleExpr = hasBundle ? "attr.ZIMPORTEDBYBUNDLEIDENTIFIER" : "NULL"
            let sql = "SELECT \(displayExpr), \(bundleExpr) FROM ZASSET a \(attrJoin) WHERE upper(a.ZUUID) = ? LIMIT 1"
            var stmt: OpaquePointer?
            if sqlite3_prepare_v2(db, sql, -1, &stmt, nil) == SQLITE_OK, let stmt {
                defer { sqlite3_finalize(stmt) }
                for key in keys {
                    try Task.checkCancellation()
                    let found: String? = key.withCString { ptr in
                        defer { sqlite3_reset(stmt); sqlite3_clear_bindings(stmt) }
                        guard sqlite3_bind_text(stmt, 1, ptr, -1, nil) == SQLITE_OK,
                              sqlite3_step(stmt) == SQLITE_ROW else { return nil }
                        return VideoApp.fromPhotos(displayName: text(stmt, 0), bundleID: text(stmt, 1))
                    }
                    if let found { apps[key] = found }
                }
            } else {
                hasAppColumns = false
            }
        }

        // 2. Non-pet faces detected by Photos in ZDETECTEDFACE (optional across macOS versions).
        var withPeople = Set<String>()
        var hasPeopleTable = false
        let faceCols = tableColumns("ZDETECTEDFACE")
        let faceJoinCol: String? = faceCols.contains("ZASSETFORFACE") ? "ZASSETFORFACE"
            : (faceCols.contains("ZASSET") ? "ZASSET" : nil)
        if let faceJoinCol {
            let humanFilter = faceCols.contains("ZDETECTIONTYPE")
                ? "AND (f.ZDETECTIONTYPE IS NULL OR f.ZDETECTIONTYPE NOT IN (3, 4))"
                : ""
            let sql = """
            SELECT 1 FROM ZASSET a JOIN ZDETECTEDFACE f ON f.\(faceJoinCol) = a.Z_PK
            WHERE upper(a.ZUUID) = ? \(humanFilter) LIMIT 1
            """
            var stmt: OpaquePointer?
            if sqlite3_prepare_v2(db, sql, -1, &stmt, nil) == SQLITE_OK, let stmt {
                hasPeopleTable = true
                defer { sqlite3_finalize(stmt) }
                for key in keys {
                    try Task.checkCancellation()
                    let matched: Bool = key.withCString { ptr in
                        defer { sqlite3_reset(stmt); sqlite3_clear_bindings(stmt) }
                        return sqlite3_bind_text(stmt, 1, ptr, -1, nil) == SQLITE_OK && sqlite3_step(stmt) == SQLITE_ROW
                    }
                    if matched { withPeople.insert(key) }
                }
            }
        }

        return PhotosVideoInfo(apps: apps, withPeople: withPeople,
                               hasAppColumns: hasAppColumns, hasPeopleTable: hasPeopleTable)
    }
}

public extension Clip {
    /// Applies read-only Apple Photos metadata while keeping any filename fallback when Photos has no source app.
    func applying(_ info: PhotosVideoInfo) -> Clip {
        var copy = self
        if let photosApp = info.app(for: sourceID) { copy.app = photosApp }
        copy.hasPerson = info.hasPerson(in: sourceID)
        return copy
    }
}
