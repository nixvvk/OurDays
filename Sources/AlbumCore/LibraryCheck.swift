import Foundation
import SQLite3

/// Only fixed keys and numeric values can cross the diagnostic boundary.
public struct LibraryCheck: Codable, Sendable {
    public var macOS: [Int]
    public var layout = 0
    public var failedCheck = 0
    public var libraryItems = -1
    public var photos = -1
    public var visibleStills = -1
    public var videos = -1
    public var visibleVideos = -1
    public var hidden = -1
    public var screenshots = -1
    public var livePhotos = -1
    public var bursts = -1
    public var sharedItems = -1
    public var namedCards = -1
    public var namedPhotos = -1
    public var videosWithFaces = -1
    public var namedVideos = -1
    public var unnamedGroups = -1
    public var largestUnnamed: [Int] = []
    public var petCards = -1
    public var cloudOnlyEstimate = -1
    public var seconds = 0.0
    public var checkedStills = -1
    public var notOnMac = -1
    public var availabilityUnknown = -1
    public var availabilitySeconds = -1.0

    public enum Availability { case local, requiresNetwork, unknown }

    public mutating func startAvailability() {
        checkedStills = 0
        notOnMac = 0
        availabilityUnknown = 0
    }

    public mutating func record(_ item: Availability) {
        checkedStills += 1
        switch item {
        case .local: break
        case .requiresNetwork: notOnMac += 1
        case .unknown: availabilityUnknown += 1
        }
    }

    public init() {
        let v = ProcessInfo.processInfo.operatingSystemVersion
        macOS = [v.majorVersion, v.minorVersion, v.patchVersion]
    }

    public var json: Data {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        return (try? encoder.encode(self)) ?? Data()
    }

    public static func run(package: URL) -> Self {
        var result = Self()
        let start = ProcessInfo.processInfo.systemUptime
        let dbURL = package.appendingPathComponent("database/Photos.sqlite")
        var handle: OpaquePointer?
        defer { if let handle { sqlite3_close(handle) } }
        do {
            result.failedCheck = 1
            guard package.pathExtension.lowercased() == "photoslibrary",
                  sqlite3_open_v2(dbURL.path, &handle, SQLITE_OPEN_READONLY, nil) == SQLITE_OK,
                  let db = handle, sqlite3_db_readonly(db,"main") == 1,
                  sqlite3_exec(db, "PRAGMA query_only=ON;PRAGMA trusted_schema=OFF;BEGIN",nil,nil,nil) == SQLITE_OK
            else { throw ImportProblem.unavailable }
            sqlite3_busy_timeout(db, 2000)
            func query(_ sql: String) throws -> [[Int]] {
                var raw: OpaquePointer?
                guard sqlite3_prepare_v2(db, sql, -1, &raw, nil) == SQLITE_OK, let stmt = raw
                else { throw ImportProblem.unsupported }
                defer { sqlite3_finalize(stmt) }
                var answer = [[Int]]()
                while true {
                    let step = sqlite3_step(stmt)
                    if step == SQLITE_DONE { return answer }
                    guard step == SQLITE_ROW else { throw ImportProblem.unavailable }
                    answer.append((0..<sqlite3_column_count(stmt)).map { Int(sqlite3_column_int64(stmt,$0)) })
                }
            }
            func has(_ table: String, _ key: String) throws -> Bool {
                try query("SELECT COUNT(*) FROM pragma_table_info('\(table)') WHERE name='\(key)'")[0][0] == 1
            }
            result.failedCheck = 2
            let modern = try has("ZDETECTEDFACE","ZASSETFORFACE") && has("ZDETECTEDFACE","ZPERSONFORFACE")
            let legacy = try has("ZDETECTEDFACE","ZASSET") && has("ZDETECTEDFACE","ZPERSON")
            guard modern != legacy else { throw ImportProblem.unsupported }
            result.layout = modern ? 2 : 1
            let suffix = modern ? "FORFACE" : ""
            result.failedCheck = 3
            let totals = try query("""
             SELECT COUNT(*), SUM(ZKIND=0), SUM(ZKIND=0 AND ZHIDDEN=0), SUM(ZKIND=1), SUM(ZKIND=1 AND ZHIDDEN=0),
                    SUM(ZHIDDEN=1), SUM(ZKIND=0 AND ZKINDSUBTYPE=10), SUM(ZKIND=0 AND ZKINDSUBTYPE=2),
                    COUNT(DISTINCT NULLIF(ZAVALANCHEUUID,''))
             FROM ZASSET WHERE ZTRASHEDSTATE=0
             """)[0]
            result.libraryItems = totals[0]; result.photos = totals[1]; result.visibleStills = totals[2]
            result.videos = totals[3]; result.visibleVideos = totals[4]; result.hidden = totals[5]
            result.screenshots = totals[6]; result.livePhotos = totals[7]; result.bursts = totals[8]
            if try has("ZASSET","ZLIBRARYSCOPE") {
                result.sharedItems = try query("SELECT COUNT(*) FROM ZASSET WHERE ZTRASHEDSTATE=0 AND ZLIBRARYSCOPE>0")[0][0]
            }
            if try has("ZASSET","ZCLOUDPLACEHOLDERKIND") {
                result.cloudOnlyEstimate = try query("SELECT COUNT(*) FROM ZASSET WHERE ZTRASHEDSTATE=0 AND ZKIND=0 AND ZCLOUDPLACEHOLDERKIND=3")[0][0]
            }
            result.failedCheck = 4
            let join = """
             FROM ZDETECTEDFACE f JOIN ZASSET a ON a.Z_PK=f.ZASSET\(suffix)
             LEFT JOIN ZPERSON p ON p.Z_PK=f.ZPERSON\(suffix)
             WHERE a.ZTRASHEDSTATE=0 AND a.ZHIDDEN=0 AND a.ZKIND=0
             """
            let named = "COALESCE(NULLIF(TRIM(p.ZFULLNAME),''), NULLIF(TRIM(p.ZDISPLAYNAME),'')) IS NOT NULL"
            let pair = try query("SELECT COUNT(DISTINCT p.ZPERSONUUID),COUNT(DISTINCT a.Z_PK) \(join) AND \(named)")[0]
            result.namedCards = pair[0]; result.namedPhotos = pair[1]
            let hasDetectionType = try has("ZDETECTEDFACE","ZDETECTIONTYPE")
            if hasDetectionType {
                result.petCards = try query("SELECT COUNT(DISTINCT p.ZPERSONUUID) \(join) AND \(named) AND f.ZDETECTIONTYPE IN (3,4)")[0][0]
            }
            let videoJoin = """
             FROM ZDETECTEDFACE f JOIN ZASSET a ON a.Z_PK=f.ZASSET\(suffix)
             LEFT JOIN ZPERSON p ON p.Z_PK=f.ZPERSON\(suffix)
             WHERE a.ZTRASHEDSTATE=0 AND a.ZHIDDEN=0 AND a.ZKIND=1
             """
            let humanFace = hasDetectionType ? " AND COALESCE(f.ZDETECTIONTYPE, 1) NOT IN (3, 4)" : ""
            let videoPair = try query("""
             SELECT COUNT(DISTINCT a.Z_PK),
                    COUNT(DISTINCT CASE WHEN \(named) THEN a.Z_PK END)
             \(videoJoin)\(humanFace)
             """)[0]
            result.videosWithFaces = videoPair[0]; result.namedVideos = videoPair[1]
            result.failedCheck = 5
            let sizes = try query("""
                SELECT COUNT(DISTINCT a.Z_PK) \(join) AND NOT (\(named))
                AND NULLIF(p.ZPERSONUUID,'') IS NOT NULL GROUP BY p.ZPERSONUUID ORDER BY 1 DESC
                """)
            result.unnamedGroups = sizes.count
            result.largestUnnamed = sizes.prefix(10).map { $0[0] }
            result.failedCheck = 0
        } catch { /* The stage is the only diagnostic. Never expose the underlying error. */ }
        result.seconds = ((ProcessInfo.processInfo.systemUptime - start)*100).rounded()/100
        return result
    }
}
